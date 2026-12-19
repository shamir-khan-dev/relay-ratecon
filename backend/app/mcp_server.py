"""Model Context Protocol (MCP) stdio server for Relay.

Exposes Relay's freight rate-confirmation intake, deterministic rule validation,
human-gated approval, and operations/eval telemetry to Claude Code, Claude Desktop,
or any MCP-compatible client over JSON-RPC 2.0 stdio.

Run from backend/:
  ../.venv/Scripts/python -m app.mcp_server
"""

from __future__ import annotations

import json
import sys
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db import init_db, make_engine, make_session_factory
from app.models import Document
from app.services import (
    ApprovalBlockedError,
    DEMO_USER_NAME,
    DEMO_WORKSPACE_ID,
    DocumentStateError,
    UnknownFieldError,
    apply_patch,
    approve_document,
    ensure_demo_workspace,
    evals_latest_payload,
    list_documents_payload,
    operations_payload,
    serialize_document,
)
from app.workflows.freight_rate_confirmation.extractor import extract_fields
from app.workflows.freight_rate_confirmation.rules import (
    RULE_FAMILIES,
    ValidationContext,
    validate_fields,
    validation_summary,
)
from app.workflows.freight_rate_confirmation.schema import FIELD_SPECS, PROMPT_VERSION

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "relay_mcp"
SERVER_VERSION = "0.1.0"


TOOLS: list[dict[str, Any]] = [
    {
        "name": "relay_list_documents",
        "description": "List freight rate-confirmation documents in the workspace, optionally filtered by status or search query.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["all", "needs_review", "ready", "approved", "processing", "failed"],
                    "default": "all",
                },
                "q": {"type": "string", "description": "Search load number, carrier, filename, or city."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
            },
            "additionalProperties": False,
        },
        "annotations": {
            "title": "List Relay Documents",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "relay_get_document",
        "description": "Get full extracted fields (with page quotes and confidence), validation flags, TMS load record, and timeline for one document.",
        "inputSchema": {
            "type": "object",
            "properties": {"document_id": {"type": "string", "description": "Document ID (e.g. doc_...)."}},
            "required": ["document_id"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Get Relay Document",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "relay_validate_rate_confirmation",
        "description": "Statelessly extract 24 fields from raw rate-confirmation text and run all 7 deterministic rule families without writing to the database.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_text": {"type": "string", "description": "Raw or page-marked rate confirmation text."},
                "load_record": {"type": "object", "description": "Optional TMS load record snapshot to compare against."},
            },
            "required": ["document_text"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Validate Rate Confirmation Text",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "relay_patch_document_fields",
        "description": "Update one or more extracted fields on a ready/needs_review document, record an audit event, and re-run deterministic validation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "string"},
                "fields": {"type": "object", "description": "Map of canonical field names to corrected values."},
                "note": {"type": "string", "description": "Audit note explaining why the field was corrected."},
                "actor": {"type": "string", "default": DEMO_USER_NAME},
            },
            "required": ["document_id", "fields"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Patch Document Fields",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": False,
        },
    },
    {
        "name": "relay_approve_document",
        "description": "Approve a document and write one idempotent TMS export. Re-validates all rules first and blocks if any blocking flag remains.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "string"},
                "reviewer_name": {"type": "string", "default": DEMO_USER_NAME},
            },
            "required": ["document_id"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Approve & Export Document",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "relay_get_operations_summary",
        "description": "Get live operations metrics (straight-through rate, median touch time, queue depth, model usage, exports, and audit events).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {
            "title": "Get Operations Summary",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]

RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "relay://schema/fr-ratecon-v1",
        "name": "Freight Rate Confirmation Schema (fr-ratecon-v1)",
        "description": "24 canonical fields, required/critical markers, and 7 deterministic rule families.",
        "mimeType": "application/json",
    },
    {
        "uri": "relay://evals/latest",
        "name": "Latest Eval Run",
        "description": "Most recent persisted eval run metrics, slices, and failure cases.",
        "mimeType": "application/json",
    },
]

PROMPTS: list[dict[str, Any]] = [
    {
        "name": "triage_rate_confirmation",
        "description": "FDE operator SOP for triaging a flagged rate confirmation without bypassing deterministic money or load-record checks.",
        "arguments": [
            {"name": "document_id", "description": "Relay document ID to triage", "required": True},
        ],
    }
]


def _ok_result(payload: Any, summary: str | None = None) -> dict[str, Any]:
    text = summary or json.dumps(payload, indent=2)
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": payload,
        "isError": False,
    }


def _err_result(message: str) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": message}],
        "isError": True,
    }


class RelayMcpServer:
    """In-process and stdio JSON-RPC 2.0 handler for Relay MCP."""

    def __init__(self, session_factory: sessionmaker[Session] | None = None, settings: Settings | None = None):
        self.settings = settings or get_settings()
        if session_factory is None:
            engine = make_engine(self.settings.database_url)
            init_db(engine)
            self.session_factory = make_session_factory(engine)
        else:
            self.session_factory = session_factory

    def _get_doc(self, session: Session, doc_id: str) -> Document | None:
        doc = session.get(Document, doc_id)
        if doc is None or doc.workspace_id != DEMO_WORKSPACE_ID:
            return None
        return doc

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "relay_list_documents":
            with self.session_factory() as session:
                ensure_demo_workspace(session)
                payload = list_documents_payload(
                    session,
                    DEMO_WORKSPACE_ID,
                    status=str(args.get("status") or "all"),
                    q=str(args.get("q") or ""),
                )
                limit = int(args.get("limit") or 25)
                payload["items"] = payload["items"][:limit]
                return _ok_result(payload)

        if name == "relay_get_document":
            doc_id = str(args.get("document_id") or "")
            with self.session_factory() as session:
                doc = self._get_doc(session, doc_id)
                if doc is None:
                    return _err_result(f"Document not found: {doc_id}")
                return _ok_result(serialize_document(session, doc, self.settings))

        if name == "relay_validate_rate_confirmation":
            doc_text = str(args.get("document_text") or "")
            if not doc_text.strip():
                return _err_result("document_text is required.")
            extraction = extract_fields(doc_text, self.settings)
            flags = validate_fields(
                extraction.fields,
                ValidationContext(
                    load_record=args.get("load_record"),
                    source_text=doc_text,
                ),
            )
            payload = {
                "status": "needs_review" if flags else "ready",
                "extractor": {
                    "provider": extraction.provider,
                    "model": extraction.model,
                    "fallback_used": extraction.fallback_used,
                },
                "validation": validation_summary(flags),
                "flags": flags,
                "fields": extraction.fields,
            }
            return _ok_result(payload)

        if name == "relay_patch_document_fields":
            doc_id = str(args.get("document_id") or "")
            fields = args.get("fields")
            if not isinstance(fields, dict):
                return _err_result("fields must be an object.")
            with self.session_factory() as session:
                doc = self._get_doc(session, doc_id)
                if doc is None:
                    return _err_result(f"Document not found: {doc_id}")
                try:
                    apply_patch(
                        session,
                        doc,
                        fields,
                        args.get("note"),
                        str(args.get("actor") or DEMO_USER_NAME),
                        self.settings,
                    )
                except (UnknownFieldError, DocumentStateError) as exc:
                    return _err_result(str(exc))
                return _ok_result(serialize_document(session, doc, self.settings))

        if name == "relay_approve_document":
            doc_id = str(args.get("document_id") or "")
            reviewer = str(args.get("reviewer_name") or DEMO_USER_NAME)
            with self.session_factory() as session:
                doc = self._get_doc(session, doc_id)
                if doc is None:
                    return _err_result(f"Document not found: {doc_id}")
                try:
                    approve_document(session, doc, reviewer, reviewer, self.settings)
                except ApprovalBlockedError as exc:
                    codes = ", ".join(f.get("code", "") for f in exc.flags)
                    return _err_result(
                        f"Approval blocked by deterministic rules ({codes}). "
                        "Inspect the flags and patch the corrected field(s) before approving."
                    )
                except DocumentStateError as exc:
                    return _err_result(str(exc))
                return _ok_result(serialize_document(session, doc, self.settings))

        if name == "relay_get_operations_summary":
            with self.session_factory() as session:
                ensure_demo_workspace(session)
                return _ok_result(operations_payload(session, DEMO_WORKSPACE_ID, self.settings))

        return _err_result(f"Unknown tool: {name}")

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "relay://schema/fr-ratecon-v1":
            schema_doc = {
                "prompt_version": PROMPT_VERSION,
                "rule_families": list(RULE_FAMILIES),
                "fields": [
                    {
                        "name": spec.name,
                        "label": spec.label,
                        "group": spec.group,
                        "kind": spec.kind,
                        "required": spec.required,
                        "critical": spec.critical,
                    }
                    for spec in FIELD_SPECS
                ],
            }
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(schema_doc, indent=2)}]}

        if uri == "relay://evals/latest":
            with self.session_factory() as session:
                payload = evals_latest_payload(session, DEMO_WORKSPACE_ID)
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(payload, indent=2)}]}

        raise KeyError(f"Unknown resource URI: {uri}")

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized" or req_id is None:
            return None

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._call_tool(str(params.get("name") or ""), params.get("arguments") or {})
            elif method == "resources/list":
                result = {"resources": RESOURCES}
            elif method == "resources/read":
                result = self._read_resource(str(params.get("uri") or ""))
            elif method == "prompts/list":
                result = {"prompts": PROMPTS}
            elif method == "prompts/get":
                name = str(params.get("name") or "")
                if name != "triage_rate_confirmation":
                    raise KeyError(f"Unknown prompt: {name}")
                doc_id = str((params.get("arguments") or {}).get("document_id") or "<document_id>")
                result = {
                    "description": PROMPTS[0]["description"],
                    "messages": [
                        {
                            "role": "user",
                            "content": {
                                "type": "text",
                                "text": (
                                    f"Triage Relay document `{doc_id}`:\n"
                                    "1. Call `relay_get_document` to inspect extracted fields, page quotes, flags, and the TMS load record.\n"
                                    "2. Never guess or auto-correct money/carrier mismatches without human confirmation.\n"
                                    "3. Explain any blocking flags (expected vs actual) and recommend the exact field edit + audit note."
                                ),
                            },
                        }
                    ],
                }
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except KeyError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}}
        except Exception as exc:  # noqa: BLE001
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": str(exc)}}


def main() -> None:
    server = RelayMcpServer()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as exc:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}) + "\n")
            sys.stdout.flush()
            continue
        resp = server.handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
