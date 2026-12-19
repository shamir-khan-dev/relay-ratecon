"""Domain services: intake, processing, review, approval, and reporting."""

from __future__ import annotations

import hashlib
import re
import statistics
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import iso_z, parse_iso, utcnow
from app.models import AuditEvent, Document, EvalRun, Export, Job, LoadRecord, User, Workspace
from app.workflows.freight_rate_confirmation.extractor import (
    extract_fields,
    extract_text_from_pdf,
)
from app.workflows.freight_rate_confirmation.rules import (
    ValidationContext,
    blocking_flags,
    empty_validation,
    validate_fields,
    validation_summary,
)
from app.workflows.freight_rate_confirmation.schema import (
    FIELD_BY_NAME,
    PROMPT_VERSION,
    coalesce_fields,
    empty_fields,
    field_value,
    normalize_field_value,
    values_from_fields,
)

DEMO_WORKSPACE_ID = "ws_northline"
DEMO_USER_ID = "usr_demo"
DEMO_USER_NAME = "Dana Okafor"
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
LIST_STATUSES = {"all", "needs_review", "ready", "approved", "processing", "failed"}


class DocumentStateError(Exception):
    """The requested transition is not allowed from the document's current state."""


class ApprovalBlockedError(Exception):
    """Blocking validation flags prevent approval."""

    def __init__(self, flags: list[dict]):
        super().__init__("Resolve blocking flags before approval.")
        self.flags = flags


class UnknownFieldError(ValueError):
    """A PATCH tried to update a field outside the workflow schema."""


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def default_extractor(settings: Settings) -> dict:
    return {
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "prompt_version": PROMPT_VERSION,
        "fallback_used": False,
        "note": None,
    }


def ensure_demo_workspace(session: Session) -> tuple[Workspace, User]:
    workspace = session.get(Workspace, DEMO_WORKSPACE_ID)
    if workspace is None:
        workspace = Workspace(
            id=DEMO_WORKSPACE_ID,
            name="Northline Freight",
            slug="northline",
            created_at=utcnow(),
        )
        session.add(workspace)
        # Flush the parent row first: Postgres enforces the user -> workspace FK.
        session.flush()
    user = session.get(User, DEMO_USER_ID)
    if user is None:
        user = User(
            id=DEMO_USER_ID,
            workspace_id=DEMO_WORKSPACE_ID,
            name=DEMO_USER_NAME,
            email="dana@northline.demo",
            role="Operations lead",
            initials="DO",
            created_at=utcnow(),
        )
        session.add(user)
    session.commit()
    return workspace, user


def session_payload(user: User, workspace: Workspace) -> dict:
    return {
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "initials": user.initials,
        },
        "workspace": {"id": workspace.id, "name": workspace.name, "slug": workspace.slug},
        "demo": True,
    }


def add_audit(
    session: Session,
    *,
    workspace_id: str,
    actor: str,
    event_type: str,
    label: str,
    detail: str,
    document_id: str | None = None,
    load_number: str | None = None,
    at=None,
) -> AuditEvent:
    event = AuditEvent(
        id=new_id("evt"),
        workspace_id=workspace_id,
        document_id=document_id,
        load_number=load_number,
        actor=actor,
        type=event_type,
        label=label,
        detail=detail,
        created_at=at or utcnow(),
    )
    session.add(event)
    return event


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def get_load_record(session: Session, workspace_id: str, load_number: str | None) -> LoadRecord | None:
    if not load_number:
        return None
    return session.scalars(
        select(LoadRecord).where(
            LoadRecord.workspace_id == workspace_id,
            LoadRecord.load_number == str(load_number),
        )
    ).first()


def load_record_payload(record: LoadRecord | None) -> dict | None:
    if record is None:
        return None
    return {
        "load_number": record.load_number,
        "broker_name": record.broker_name,
        "carrier_name": record.carrier_name,
        "equipment": record.equipment,
        "pickup_date": record.pickup_date,
        "delivery_date": record.delivery_date,
        "total_usd": record.total_usd,
        "reference_number": record.reference_number,
    }


def other_approved_loads(session: Session, workspace_id: str, load_number: str | None, exclude_document_id: str) -> list[str]:
    if not load_number:
        return []
    rows = session.scalars(
        select(Document.load_number).where(
            Document.workspace_id == workspace_id,
            Document.status == "approved",
            Document.load_number == str(load_number),
            Document.id != exclude_document_id,
        )
    ).all()
    return [row for row in rows if row]


def refresh_validation(session: Session, doc: Document, settings: Settings | None = None) -> list[dict]:
    fields = coalesce_fields(doc.fields or {})
    record = get_load_record(session, doc.workspace_id, field_value(fields, "load_number"))
    existing = other_approved_loads(session, doc.workspace_id, field_value(fields, "load_number"), doc.id)
    flags = validate_fields(
        fields,
        ValidationContext(
            load_record=record,
            existing_approved_loads=existing,
            source_text=doc.source_text,
        ),
    )
    doc.fields = fields
    doc.flags = flags
    doc.validation = validation_summary(flags)
    values = values_from_fields(fields)
    doc.load_number = values.get("load_number")
    doc.carrier_name = values.get("carrier_name")
    doc.pickup_city = values.get("pickup_city")
    doc.pickup_state = values.get("pickup_state")
    doc.delivery_city = values.get("delivery_city")
    doc.delivery_state = values.get("delivery_state")
    total = values.get("total_usd")
    doc.total_usd = float(total) if total is not None else None
    return flags


# ---------------------------------------------------------------------------
# Intake and processing
# ---------------------------------------------------------------------------


def create_document_from_bytes(
    session: Session,
    settings: Settings,
    *,
    workspace_id: str,
    filename: str,
    content_type: str,
    data: bytes,
    source: str = "upload",
    actor: str = DEMO_USER_NAME,
    enforce_sha: bool = True,
    at=None,
) -> tuple[Document, bool]:
    safe_name = Path(filename or "rate-confirmation.pdf").name[:255] or "rate-confirmation.pdf"
    sha = hashlib.sha256(data).hexdigest()
    if enforce_sha:
        existing = session.scalars(
            select(Document).where(Document.workspace_id == workspace_id, Document.sha256 == sha)
        ).first()
        if existing is not None:
            return existing, False

    doc_id = new_id("doc")
    storage_dir = Path(settings.storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    storage_key = f"{doc_id}.pdf"
    (storage_dir / storage_key).write_bytes(data)
    now = at or utcnow()

    doc = Document(
        id=doc_id,
        workspace_id=workspace_id,
        filename=safe_name,
        content_type=content_type or "application/pdf",
        size_bytes=len(data),
        sha256=sha,
        storage_key=storage_key,
        file_bytes=data,
        source=source,
        status="queued",
        source_text=None,
        fields=empty_fields(),
        flags=[],
        validation=empty_validation(),
        extractor=default_extractor(settings),
        tokens_in=0,
        tokens_out=0,
        human_edits=0,
        created_at=now,
        updated_at=now,
    )
    session.add(doc)
    session.flush()
    job = Job(
        id=new_id("job"),
        workspace_id=workspace_id,
        document_id=doc.id,
        kind="process",
        status="queued",
        attempts=0,
        created_at=now,
        updated_at=now,
    )
    session.add(job)
    detail = "Imported from the demo pack" if source == "seed" else f"{safe_name} added to the intake desk"
    add_audit(
        session,
        workspace_id=workspace_id,
        document_id=doc.id,
        actor=actor,
        event_type="received",
        label="Document received",
        detail=detail,
        at=now,
    )
    session.commit()
    return doc, True


def document_bytes(doc: Document, settings: Settings) -> bytes | None:
    """Return the stored PDF bytes, preferring the database copy."""
    if doc.file_bytes:
        return bytes(doc.file_bytes)
    path = Path(settings.storage_dir) / Path(doc.storage_key).name
    if path.exists():
        return path.read_bytes()
    return None


def process_document(session_factory: sessionmaker[Session], settings: Settings, document_id: str) -> None:
    started = time.perf_counter()
    with session_factory() as session:
        doc = session.get(Document, document_id)
        if doc is None:
            return
        job = session.scalars(
            select(Job)
            .where(Job.document_id == document_id, Job.status.in_(["queued", "processing"]))
            .order_by(Job.created_at.desc())
        ).first()
        if job is None:
            job = Job(
                id=new_id("job"),
                workspace_id=doc.workspace_id,
                document_id=doc.id,
                kind="process",
                status="queued",
            )
            session.add(job)
        job.status = "processing"
        job.attempts = (job.attempts or 0) + 1
        job.error = None
        job.updated_at = utcnow()
        doc.status = "processing"
        doc.error = None
        doc.updated_at = utcnow()
        session.commit()

        try:
            pdf_bytes = document_bytes(doc, settings)
            if pdf_bytes is None:
                raise FileNotFoundError("The stored PDF could not be found.")
            text = extract_text_from_pdf(pdf_bytes)
            cleaned_chars = len(re.sub(r"<<<PAGE \d+>>>", "", text).strip())
            if cleaned_chars < 50:
                raise ValueError(
                    "PDF has no readable text layer. Scanned documents need OCR, which is not enabled in this demo."
                )
            doc.source_text = text
            result = extract_fields(text, settings)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            now = utcnow()
            doc.fields = coalesce_fields(result.fields)
            doc.extractor = {
                "provider": result.provider,
                "model": result.model,
                "prompt_version": result.prompt_version,
                "fallback_used": result.fallback_used,
                "note": result.note,
            }
            doc.tokens_in = int(result.tokens_in or 0)
            doc.tokens_out = int(result.tokens_out or 0)
            doc.processing_ms = elapsed_ms
            doc.extraction_completed_at = now
            doc.updated_at = now
            refresh_validation(session, doc, settings)
            doc.status = "needs_review" if doc.flags else "ready"
            job.status = "done"
            job.error = None
            job.updated_at = now
            add_audit(
                session,
                workspace_id=doc.workspace_id,
                document_id=doc.id,
                load_number=doc.load_number,
                actor="Relay",
                event_type="extracted",
                label="Extraction completed",
                detail=f"{result.provider} / {result.model} in {elapsed_ms} ms; {len(doc.flags)} flag(s)",
                at=now,
            )
            session.commit()
        except Exception as exc:  # noqa: BLE001 - failure is persisted on the document
            session.rollback()
            doc = session.get(Document, document_id)
            job = session.scalars(
                select(Job).where(Job.document_id == document_id).order_by(Job.created_at.desc())
            ).first()
            now = utcnow()
            message = (str(exc) or type(exc).__name__)[:500]
            if doc is not None:
                doc.status = "failed"
                doc.error = message
                doc.fields = empty_fields()
                doc.flags = []
                doc.validation = empty_validation()
                doc.processing_ms = int((time.perf_counter() - started) * 1000)
                doc.updated_at = now
                doc.extraction_completed_at = None
                add_audit(
                    session,
                    workspace_id=doc.workspace_id,
                    document_id=doc.id,
                    load_number=doc.load_number,
                    actor="Relay",
                    event_type="failed",
                    label="Processing failed",
                    detail=message[:200],
                    at=now,
                )
            if job is not None:
                job.status = "failed"
                job.error = message
                job.updated_at = now
            session.commit()


def reset_for_reprocess(session: Session, doc: Document, settings: Settings, actor: str) -> Document:
    if doc.status == "approved":
        raise DocumentStateError("Approved documents cannot be reprocessed.")
    now = utcnow()
    doc.status = "queued"
    doc.error = None
    doc.source_text = None
    doc.fields = empty_fields()
    doc.flags = []
    doc.validation = empty_validation()
    doc.extractor = default_extractor(settings)
    doc.load_number = None
    doc.carrier_name = None
    doc.pickup_city = None
    doc.pickup_state = None
    doc.delivery_city = None
    doc.delivery_state = None
    doc.total_usd = None
    doc.processing_ms = None
    doc.tokens_in = 0
    doc.tokens_out = 0
    doc.extraction_completed_at = None
    doc.approved_at = None
    doc.reviewer_name = None
    doc.review_seconds = None
    doc.human_edits = 0
    doc.updated_at = now
    session.add(
        Job(
            id=new_id("job"),
            workspace_id=doc.workspace_id,
            document_id=doc.id,
            kind="process",
            status="queued",
            created_at=now,
            updated_at=now,
        )
    )
    add_audit(
        session,
        workspace_id=doc.workspace_id,
        document_id=doc.id,
        actor=actor,
        event_type="reprocessed",
        label="Reprocessing requested",
        detail=f"Re-extract requested for {doc.filename}",
        at=now,
    )
    session.commit()
    return doc


# ---------------------------------------------------------------------------
# Review and approval
# ---------------------------------------------------------------------------


def _values_equal(old: Any, new: Any) -> bool:
    if old is None or new is None:
        return old is None and new is None
    if isinstance(old, (int, float)) and isinstance(new, (int, float)):
        return abs(float(old) - float(new)) < 0.005
    return old == new


def apply_patch(
    session: Session,
    doc: Document,
    updates: dict[str, Any],
    note: str | None,
    actor: str,
    settings: Settings,
) -> Document:
    if doc.status not in ("ready", "needs_review"):
        raise DocumentStateError(f"Document cannot be edited while {doc.status}.")
    for key in updates:
        if key not in FIELD_BY_NAME:
            raise UnknownFieldError(f"Unknown field: {key}")

    fields = coalesce_fields(doc.fields or {})
    changed: list[str] = []
    for key, raw in updates.items():
        new_value = normalize_field_value(key, raw)
        current = fields[key]
        if _values_equal(current.get("value"), new_value):
            continue
        current["value"] = new_value
        current["edited"] = True
        changed.append(key)
    clean_note = (note or "").strip()[:300]
    if not changed:
        if not clean_note:
            return doc
        now = utcnow()
        doc.updated_at = now
        add_audit(
            session,
            workspace_id=doc.workspace_id,
            document_id=doc.id,
            load_number=doc.load_number,
            actor=actor,
            event_type="noted",
            label="Review note added",
            detail=clean_note,
            at=now,
        )
        session.commit()
        return doc

    doc.fields = fields
    doc.human_edits = (doc.human_edits or 0) + len(changed)
    now = utcnow()
    doc.updated_at = now
    doc.error = None
    refresh_validation(session, doc, settings)
    doc.status = "needs_review" if doc.flags else "ready"
    detail = "Updated " + ", ".join(changed)
    if clean_note:
        detail += f". Note: {clean_note}"
    add_audit(
        session,
        workspace_id=doc.workspace_id,
        document_id=doc.id,
        load_number=doc.load_number,
        actor=actor,
        event_type="edited",
        label="Fields corrected",
        detail=detail,
        at=now,
    )
    session.commit()
    return doc


def approve_document(
    session: Session,
    doc: Document,
    actor: str,
    reviewer_name: str | None,
    settings: Settings,
) -> Document:
    if doc.status == "approved":
        return doc
    if doc.status not in ("ready", "needs_review"):
        raise DocumentStateError("Document is not ready for approval.")
    flags = refresh_validation(session, doc, settings)
    blocking = blocking_flags(flags)
    if blocking:
        doc.status = "needs_review"
        doc.updated_at = utcnow()
        session.commit()
        raise ApprovalBlockedError(blocking)
    if not doc.load_number:
        raise DocumentStateError("Document has no load number.")

    now = utcnow()
    reviewer = (reviewer_name or "").strip() or actor
    export = session.scalars(select(Export).where(Export.document_id == doc.id)).first()
    tms_reference = f"TMS-{doc.load_number}"
    if export is None:
        fields = coalesce_fields(doc.fields or {})
        payload = {
            "document_id": doc.id,
            "load_number": doc.load_number,
            "tms_reference": tms_reference,
            "fields": values_from_fields(fields),
            "approved_by": reviewer,
            "approved_at": iso_z(now),
        }
        export = Export(
            id=new_id("exp"),
            workspace_id=doc.workspace_id,
            document_id=doc.id,
            idempotency_key=f"export:{doc.id}",
            tms_reference=tms_reference,
            payload=payload,
            approved_by=reviewer,
            created_at=now,
        )
        session.add(export)
        session.flush()

    doc.status = "approved"
    doc.approved_at = now
    doc.reviewer_name = reviewer
    doc.updated_at = now
    if doc.extraction_completed_at is not None:
        doc.review_seconds = max(0, int((now - doc.extraction_completed_at).total_seconds()))
    else:
        doc.review_seconds = 0
    add_audit(
        session,
        workspace_id=doc.workspace_id,
        document_id=doc.id,
        load_number=doc.load_number,
        actor=reviewer,
        event_type="approved",
        label="Document approved",
        detail=f"{doc.load_number} approved by {reviewer}",
        at=now,
    )
    add_audit(
        session,
        workspace_id=doc.workspace_id,
        document_id=doc.id,
        load_number=doc.load_number,
        actor=reviewer,
        event_type="exported",
        label="Synced to fake TMS",
        detail=f"{export.tms_reference} created via idempotent export",
        at=now,
    )
    session.commit()
    return doc


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _export_payload(export: Export | None) -> dict | None:
    if export is None:
        return None
    return {
        "id": export.id,
        "tms_reference": export.tms_reference,
        "created_at": iso_z(export.created_at),
        "payload": export.payload,
    }


def _timeline(session: Session, doc: Document, export: Export | None) -> list[dict]:
    status = doc.status
    flags = doc.flags or []
    blocking = sum(1 for f in flags if f.get("severity") == "blocking")
    warnings = sum(1 for f in flags if f.get("severity") == "warning")
    extractor = doc.extractor or {}
    processed = status in ("ready", "needs_review", "approved") and doc.extraction_completed_at is not None

    steps: list[dict] = []
    steps.append(
        {
            "step": "received",
            "label": "Document received",
            "detail": doc.filename,
            "at": iso_z(doc.created_at),
            "state": "done",
        }
    )

    if status == "failed":
        steps.append(
            {
                "step": "extracted",
                "label": "Extraction failed",
                "detail": doc.error or "Extraction failed",
                "at": iso_z(doc.updated_at),
                "state": "failed",
            }
        )
    elif processed:
        steps.append(
            {
                "step": "extracted",
                "label": "Fields extracted",
                "detail": f"{extractor.get('model') or 'model'} · {doc.processing_ms or 0} ms",
                "at": iso_z(doc.extraction_completed_at),
                "state": "done",
            }
        )
    elif status == "processing":
        steps.append(
            {
                "step": "extracted",
                "label": "Extracting fields",
                "detail": "Free model is reading the document.",
                "at": iso_z(doc.updated_at),
                "state": "active",
            }
        )
    else:
        steps.append(
            {
                "step": "extracted",
                "label": "Extract fields",
                "detail": "Waiting for a worker.",
                "at": None,
                "state": "pending",
            }
        )

    if processed:
        steps.append(
            {
                "step": "checked",
                "label": "Rules checked",
                "detail": (
                    "All 7 checks passed"
                    if not flags
                    else f"{len(flags)} flag(s) · {warnings} warning(s), {blocking} blocking"
                ),
                "at": iso_z(doc.extraction_completed_at),
                "state": "done",
            }
        )
    else:
        steps.append(
            {
                "step": "checked",
                "label": "Rules checked",
                "detail": "Deterministic checks run after extraction." if status != "failed" else "Skipped after failure.",
                "at": None,
                "state": "pending",
            }
        )

    if status == "approved":
        steps.append(
            {
                "step": "reviewed",
                "label": "Reviewed and approved",
                "detail": f"Approved by {doc.reviewer_name or 'reviewer'} · {doc.human_edits or 0} field edit(s)",
                "at": iso_z(doc.approved_at),
                "state": "done",
            }
        )
    elif status in ("ready", "needs_review") and (doc.human_edits or 0) > 0:
        steps.append(
            {
                "step": "reviewed",
                "label": "Human review saved",
                "detail": f"{doc.human_edits} field edit(s) recorded",
                "at": iso_z(doc.updated_at),
                "state": "done",
            }
        )
    else:
        steps.append(
            {
                "step": "reviewed",
                "label": "Human review",
                "detail": "Waiting for reviewer approval." if status in ("ready", "needs_review") else "Pending.",
                "at": None,
                "state": "pending",
            }
        )

    steps.append(
        {
            "step": "synced",
            "label": "Synced to fake TMS",
            "detail": f"{export.tms_reference} · idempotent export" if export else "Runs once approval passes.",
            "at": iso_z(export.created_at) if export else None,
            "state": "done" if export else "pending",
        }
    )
    return steps


def serialize_document(session: Session, doc: Document, settings: Settings | None = None) -> dict:
    export = session.scalars(select(Export).where(Export.document_id == doc.id)).first()
    record = get_load_record(session, doc.workspace_id, doc.load_number)
    fields = coalesce_fields(doc.fields or {})
    flags = doc.flags or []
    validation = doc.validation or empty_validation()
    extractor = doc.extractor or (default_extractor(settings) if settings else {})
    extractor_out = {
        "provider": extractor.get("provider", ""),
        "model": extractor.get("model", ""),
        "prompt_version": extractor.get("prompt_version", PROMPT_VERSION),
        "fallback_used": bool(extractor.get("fallback_used", False)),
        "note": extractor.get("note"),
    }
    blocking_count = sum(1 for f in flags if f.get("severity") == "blocking")
    return {
        "id": doc.id,
        "filename": doc.filename,
        "source": doc.source,
        "status": doc.status,
        "created_at": iso_z(doc.created_at),
        "updated_at": iso_z(doc.updated_at),
        "extraction_completed_at": iso_z(doc.extraction_completed_at),
        "approved_at": iso_z(doc.approved_at),
        "reviewer_name": doc.reviewer_name,
        "human_edits": doc.human_edits or 0,
        "review_seconds": doc.review_seconds,
        "processing_ms": doc.processing_ms,
        "tokens_in": doc.tokens_in or 0,
        "tokens_out": doc.tokens_out or 0,
        "error": doc.error,
        "load_number": doc.load_number,
        "carrier_name": doc.carrier_name,
        "total_usd": doc.total_usd,
        "extractor": extractor_out,
        "fields": fields,
        "flags": flags,
        "validation": validation,
        "load_record": load_record_payload(record),
        "export": _export_payload(export),
        "timeline": _timeline(session, doc, export),
        "can_edit": doc.status in ("ready", "needs_review"),
        "can_approve": doc.status in ("ready", "needs_review") and blocking_count == 0,
        "source_text": doc.source_text[:8000] if doc.source_text else None,
    }


def serialize_list_item(doc: Document) -> dict:
    flags = doc.flags or []
    blocking = sum(1 for f in flags if f.get("severity") == "blocking")
    pickup = ", ".join(part for part in (doc.pickup_city, doc.pickup_state) if part)
    delivery = ", ".join(part for part in (doc.delivery_city, doc.delivery_state) if part)
    return {
        "id": doc.id,
        "filename": doc.filename,
        "load_number": doc.load_number,
        "carrier_name": doc.carrier_name,
        "pickup": pickup,
        "delivery": delivery,
        "total_usd": doc.total_usd,
        "status": doc.status,
        "flag_count": len(flags),
        "blocking_count": blocking,
        "top_flag": flags[0].get("title") if flags else None,
        "created_at": iso_z(doc.created_at),
        "updated_at": iso_z(doc.updated_at),
        "approved_at": iso_z(doc.approved_at),
        "human_edits": doc.human_edits or 0,
        "source": doc.source,
    }


def list_documents_payload(session: Session, workspace_id: str, status: str = "all", q: str = "") -> dict:
    docs = session.scalars(
        select(Document).where(Document.workspace_id == workspace_id).order_by(Document.created_at.desc(), Document.id.desc())
    ).all()
    counts = {
        "all": len(docs),
        "needs_review": sum(1 for d in docs if d.status == "needs_review"),
        "ready": sum(1 for d in docs if d.status == "ready"),
        "approved": sum(1 for d in docs if d.status == "approved"),
        "processing": sum(1 for d in docs if d.status in ("queued", "processing")),
        "failed": sum(1 for d in docs if d.status == "failed"),
    }
    selected = docs
    if status == "processing":
        selected = [d for d in selected if d.status in ("queued", "processing")]
    elif status != "all":
        selected = [d for d in selected if d.status == status]
    needle = (q or "").strip().lower()
    if needle:
        selected = [
            d
            for d in selected
            if any(
                needle in (value or "").lower()
                for value in (d.load_number, d.carrier_name, d.filename, d.pickup_city, d.delivery_city)
            )
        ]
    return {"items": [serialize_list_item(d) for d in selected], "counts": counts}


# ---------------------------------------------------------------------------
# Analytics and eval persistence
# ---------------------------------------------------------------------------


def _median_touch_seconds(approved: list[Document]) -> int | None:
    values = [d.review_seconds for d in approved if d.review_seconds is not None]
    if not values:
        return None
    return int(round(statistics.median(values)))


def _straight_through_rate(approved: list[Document]) -> float | None:
    if not approved:
        return None
    clean = sum(1 for d in approved if (d.human_edits or 0) == 0)
    return round(clean / len(approved), 4)


def dashboard_payload(session: Session, workspace_id: str, settings: Settings) -> dict:
    docs = session.scalars(select(Document).where(Document.workspace_id == workspace_id)).all()
    approved = [d for d in docs if d.status == "approved"]
    threshold = utcnow() - timedelta(days=7)
    this_week = sum(1 for d in approved if d.approved_at is not None and d.approved_at >= threshold)
    blocked = sum(len(blocking_flags(d.flags)) for d in docs if d.status != "approved")
    return {
        "stats": {
            "needs_review": sum(1 for d in docs if d.status == "needs_review"),
            "ready_to_approve": sum(1 for d in docs if d.status == "ready"),
            "approved_this_week": this_week,
            "median_touch_seconds": _median_touch_seconds(approved),
            "straight_through_rate": _straight_through_rate(approved),
            "blocked_flags": blocked,
        },
        "provider": {
            "extractor": settings.llm_provider,
            "model": settings.llm_model,
            "fallback_model": settings.fallback_name,
        },
        "generated_at": iso_z(utcnow()),
    }


def operations_payload(session: Session, workspace_id: str, settings: Settings) -> dict:
    docs = session.scalars(select(Document).where(Document.workspace_id == workspace_id)).all()
    approved = [d for d in docs if d.status == "approved"]
    threshold = utcnow() - timedelta(days=7)
    approved_7d = sum(1 for d in approved if d.approved_at is not None and d.approved_at >= threshold)
    processing_values = [d.processing_ms for d in docs if d.processing_ms is not None]
    average_processing = int(round(statistics.mean(processing_values))) if processing_values else 0

    usage: dict[str, dict] = {}
    for doc in docs:
        extractor = doc.extractor or {}
        model = extractor.get("model") or "unknown"
        bucket = usage.setdefault(
            model,
            {"model": model, "documents": 0, "processing_total": 0, "processing_count": 0, "tokens_in": 0, "tokens_out": 0},
        )
        bucket["documents"] += 1
        if doc.processing_ms is not None:
            bucket["processing_total"] += doc.processing_ms
            bucket["processing_count"] += 1
        bucket["tokens_in"] += doc.tokens_in or 0
        bucket["tokens_out"] += doc.tokens_out or 0
    model_usage = [
        {
            "model": bucket["model"],
            "documents": bucket["documents"],
            "avg_processing_ms": int(round(bucket["processing_total"] / bucket["processing_count"]))
            if bucket["processing_count"]
            else 0,
            "tokens_in": bucket["tokens_in"],
            "tokens_out": bucket["tokens_out"],
        }
        for bucket in sorted(usage.values(), key=lambda b: (-b["documents"], b["model"]))
    ]

    doc_load = {doc.id: doc.load_number for doc in docs}
    exports = session.scalars(
        select(Export).where(Export.workspace_id == workspace_id).order_by(Export.created_at.desc()).limit(20)
    ).all()
    events = session.scalars(
        select(AuditEvent).where(AuditEvent.workspace_id == workspace_id).order_by(AuditEvent.created_at.desc()).limit(40)
    ).all()
    jobs = session.scalars(select(Job).where(Job.workspace_id == workspace_id)).all()
    failed_cutoff = utcnow() - timedelta(hours=24)

    return {
        "metrics": {
            "approved_total": len(approved),
            "approved_7d": approved_7d,
            "median_touch_seconds": _median_touch_seconds(approved),
            "straight_through_rate": _straight_through_rate(approved),
            "human_edits_total": sum((d.human_edits or 0) for d in docs),
            "blocked_flags_current": sum(len(blocking_flags(d.flags)) for d in docs if d.status != "approved"),
            "average_processing_ms": average_processing,
        },
        "model_usage": model_usage,
        "exports": [
            {
                "id": export.id,
                "document_id": export.document_id,
                "load_number": doc_load.get(export.document_id) or (export.payload or {}).get("load_number"),
                "tms_reference": export.tms_reference,
                "created_at": iso_z(export.created_at),
                "approved_by": export.approved_by,
            }
            for export in exports
        ],
        "events": [
            {
                "id": event.id,
                "type": event.type,
                "label": event.label,
                "detail": event.detail,
                "actor": event.actor,
                "document_id": event.document_id,
                "load_number": event.load_number,
                "at": iso_z(event.created_at),
            }
            for event in events
        ],
        "routing_policy": {
            "primary": settings.llm_model,
            "fallback": settings.fallback_name,
            "review_gate": "blocking flags require human correction",
            "escalation": "low-confidence critical fields are flagged for review",
        },
        "jobs": {
            "queued": sum(1 for job in jobs if job.status == "queued"),
            "processing": sum(1 for job in jobs if job.status == "processing"),
            "failed_24h": sum(1 for job in jobs if job.status == "failed" and job.updated_at >= failed_cutoff),
        },
    }


def persist_eval_run(session: Session, report: dict) -> EvalRun:
    run_id = report.get("id") or new_id("eval")
    existing = session.get(EvalRun, run_id)
    created_at = parse_iso(report.get("created_at")) or utcnow()
    values = {
        "workspace_id": report.get("workspace_id") or DEMO_WORKSPACE_ID,
        "name": report.get("name") or "Eval run",
        "model": report.get("model") or "unknown",
        "extractor": report.get("extractor") or "unknown",
        "dataset_version": report.get("dataset_version") or "unknown",
        "split": report.get("split") or "all",
        "total_cases": int(report.get("total_cases") or 0),
        "metrics": report.get("metrics") or {},
        "slices": report.get("slices") or [],
        "failures": report.get("failures") or [],
        "notes": report.get("notes"),
        "created_at": created_at,
    }
    if existing is None:
        run = EvalRun(id=run_id, **values)
        session.add(run)
    else:
        run = existing
        for key, value in values.items():
            setattr(run, key, value)
    session.flush()
    return run


def serialize_eval_run(run: EvalRun) -> dict:
    return {
        "id": run.id,
        "name": run.name,
        "model": run.model,
        "extractor": run.extractor,
        "dataset_version": run.dataset_version,
        "split": run.split,
        "total_cases": run.total_cases,
        "created_at": iso_z(run.created_at),
        "metrics": run.metrics or {},
        "slices": run.slices or [],
        "failures": run.failures or [],
        "notes": run.notes,
    }


def serialize_eval_summary(run: EvalRun) -> dict:
    return {
        "id": run.id,
        "name": run.name,
        "model": run.model,
        "extractor": run.extractor,
        "split": run.split,
        "total_cases": run.total_cases,
        "created_at": iso_z(run.created_at),
        "metrics": run.metrics or {},
    }


def evals_latest_payload(session: Session, workspace_id: str) -> dict:
    runs = session.scalars(
        select(EvalRun).where(EvalRun.workspace_id == workspace_id).order_by(EvalRun.created_at.desc(), EvalRun.id.desc())
    ).all()
    return {
        "run": serialize_eval_run(runs[0]) if runs else None,
        "runs": [serialize_eval_summary(run) for run in runs],
    }
