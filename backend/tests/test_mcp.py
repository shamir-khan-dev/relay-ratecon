import json
from conftest import add_load_record, rate_text, upload_text

from app.config import Settings
from app.mcp_server import RelayMcpServer


def test_mcp_stdio_bootstrap_creates_sqlite_directory(tmp_path):
    db_file = tmp_path / "missing" / "nested" / "mcp.db"
    server = RelayMcpServer(
        settings=Settings(
            database_url=f"sqlite:///{db_file.as_posix()}",
            llm_provider="heuristic",
            llm_model="offline-parser",
            llm_fallback_model="offline-parser",
            session_secret="test-session-secret",
        )
    )
    res = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "ci"}},
        }
    )
    assert res["result"]["serverInfo"]["name"] == "relay_mcp"
    assert db_file.exists()


def _make_server(app) -> RelayMcpServer:
    return RelayMcpServer(
        session_factory=app.state.session_factory,
        settings=app.state.settings,
    )


def test_mcp_initialize_and_capabilities(app):
    server = _make_server(app)
    res = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test"}},
        }
    )
    assert res["id"] == 1
    result = res["result"]
    assert result["serverInfo"]["name"] == "relay_mcp"
    assert result["serverInfo"]["version"] == "0.1.0"
    assert "tools" in result["capabilities"]
    assert "resources" in result["capabilities"]
    assert "prompts" in result["capabilities"]


def test_mcp_tools_list_and_workflow_execution(app, authed):
    add_load_record(app, total_usd=5000.0, load_number="RC-1043", carrier_name="Silverline Transport", equipment="53' Reefer", pickup_date="2026-12-19", delivery_date="2026-12-21", reference_number="PO-77131")
    doc_id = upload_text(
        authed,
        rate_text(
            load_number="RC-1043",
            reference_number="PO-77131",
            carrier_name="Silverline Transport",
            equipment="53' Reefer",
            pickup_date="2026-12-19",
            delivery_date="2026-12-21",
            linehaul_usd=4200.0,
            fuel_surcharge_usd=650.0,
            accessorials_usd=150.0,
            total_usd=5250.0,
        ),
        "RC-1043.pdf",
    ).json()["id"]

    server = _make_server(app)
    tools_res = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = {t["name"] for t in tools_res["result"]["tools"]}
    assert names == {
        "relay_list_documents",
        "relay_get_document",
        "relay_validate_rate_confirmation",
        "relay_patch_document_fields",
        "relay_approve_document",
        "relay_get_operations_summary",
    }

    # 1. List documents
    listed = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "relay_list_documents", "arguments": {"status": "needs_review"}},
        }
    )["result"]
    assert not listed.get("isError")
    assert listed["structuredContent"]["counts"]["needs_review"] == 1

    # 2. Get document
    detail = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "relay_get_document", "arguments": {"document_id": doc_id}},
        }
    )["result"]
    assert detail["structuredContent"]["load_number"] == "RC-1043"

    # 3. Approve while blocked -> must fail with isError=True
    blocked = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "relay_approve_document", "arguments": {"document_id": doc_id}},
        }
    )["result"]
    assert blocked["isError"] is True
    assert "TOTAL_MISMATCH" in blocked["content"][0]["text"]

    # 4. Patch total_usd -> 5000.0, then approve -> succeeds
    patched = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "relay_patch_document_fields",
                "arguments": {
                    "document_id": doc_id,
                    "fields": {"total_usd": 5000.0},
                    "note": "Verified via MCP triage",
                },
            },
        }
    )["result"]
    assert not patched.get("isError")
    assert patched["structuredContent"]["status"] == "ready"

    approved = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "relay_approve_document", "arguments": {"document_id": doc_id}},
        }
    )["result"]
    assert not approved.get("isError")
    assert approved["structuredContent"]["export"]["tms_reference"] == "TMS-RC-1043"

    # 5. Stateless pre-check tool
    checked = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "relay_validate_rate_confirmation",
                "arguments": {"document_text": rate_text()},
            },
        }
    )["result"]
    assert not checked.get("isError")
    assert checked["structuredContent"]["status"] == "needs_review"  # MISSING_LOAD_RECORD warning

    # 6. Operations summary
    ops = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "relay_get_operations_summary", "arguments": {}},
        }
    )["result"]
    assert ops["structuredContent"]["metrics"]["approved_total"] == 1


def test_mcp_resources_and_prompts(app):
    server = _make_server(app)
    res_list = server.handle_request({"jsonrpc": "2.0", "id": 10, "method": "resources/list", "params": {}})
    uris = {r["uri"] for r in res_list["result"]["resources"]}
    assert uris == {"relay://schema/fr-ratecon-v1", "relay://evals/latest"}

    schema_read = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "resources/read",
            "params": {"uri": "relay://schema/fr-ratecon-v1"},
        }
    )
    schema_data = json.loads(schema_read["result"]["contents"][0]["text"])
    assert len(schema_data["fields"]) == 24

    prompts_list = server.handle_request({"jsonrpc": "2.0", "id": 12, "method": "prompts/list", "params": {}})
    assert any(p["name"] == "triage_rate_confirmation" for p in prompts_list["result"]["prompts"])

    prompt_get = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 13,
            "method": "prompts/get",
            "params": {"name": "triage_rate_confirmation", "arguments": {"document_id": "doc_123"}},
        }
    )
    assert "doc_123" in prompt_get["result"]["messages"][0]["content"]["text"]
