from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import add_load_record, make_pdf, rate_text, upload_text

from app.config import Settings
from app.main import create_app
from app.models import Document


def _settings(tmp_path, **overrides):
    values = {
        "database_url": f"sqlite:///{(tmp_path / 'relay-secure.db').as_posix()}",
        "storage_dir": str(tmp_path / "uploads"),
        "llm_provider": "heuristic",
        "llm_model": "offline-parser",
        "llm_fallback_model": "offline-parser",
        "llm_api_key": "",
        "llm_fallback_to_heuristic": True,
        "session_secret": "s" * 48,
        "app_env": "production",
        "inline_worker": True,
        "frontend_origin": "https://relay.example",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_rejects_default_or_short_session_secret(tmp_path):
    for secret in ("dev-only-change-me", "too-short", "change-me"):
        with pytest.raises(RuntimeError):
            create_app(_settings(tmp_path, session_secret=secret))


def test_production_rejects_plain_http_frontend_origin(tmp_path):
    with pytest.raises(RuntimeError):
        create_app(_settings(tmp_path, frontend_origin="http://relay.example"))


def test_production_sets_security_headers_secure_cookie_and_hides_docs(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url="https://testserver") as client:
        login = client.post("/api/auth/demo")
        assert login.status_code == 200
        cookie = login.headers["set-cookie"].lower()
        assert "secure" in cookie
        assert "httponly" in cookie
        assert "samesite=lax" in cookie

        health = client.get("/health")
        assert health.status_code == 200
        assert health.headers["x-content-type-options"] == "nosniff"
        assert health.headers["x-frame-options"] == "DENY"
        assert health.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "camera=()" in health.headers["permissions-policy"]
        assert "strict-transport-security" in health.headers

        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.headers["cache-control"] == "no-store"

        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_cross_site_origin_rejected_for_writes(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url="https://testserver") as client:
        bad = client.post("/api/auth/demo", headers={"Origin": "https://evil.example"})
        assert bad.status_code == 403
        assert bad.json()["detail"] == "Origin not allowed."

        good = client.post("/api/auth/demo", headers={"Origin": "https://relay.example"})
        assert good.status_code == 200


def test_auth_rate_limit_returns_429(tmp_path):
    app = create_app(_settings(tmp_path, rate_limit_auth_per_minute=2))
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post("/api/auth/demo").status_code == 200
        assert client.post("/api/auth/demo").status_code == 200
        blocked = client.post("/api/auth/demo")
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) >= 1


def test_upload_rate_limit_returns_429(tmp_path):
    app = create_app(_settings(tmp_path, rate_limit_upload_per_hour=1))
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post("/api/auth/demo").status_code == 200
        add_load_record(app)
        first = client.post(
            "/api/documents",
            files={"file": ("one.pdf", make_pdf(rate_text()), "application/pdf")},
        )
        assert first.status_code == 202
        second = client.post(
            "/api/documents",
            files={"file": ("two.pdf", make_pdf(rate_text()), "application/pdf")},
        )
        assert second.status_code == 429


def test_approve_uses_authenticated_reviewer_name(app, authed):
    add_load_record(app)
    doc_id = upload_text(authed, rate_text(), "clean.pdf").json()["id"]
    res = authed.post(
        f"/api/documents/{doc_id}/approve",
        json={"reviewer_name": "Mallory"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["reviewer_name"] == "Dana Okafor"
    assert body["export"]["payload"]["approved_by"] == "Dana Okafor"


def test_file_and_preview_work_without_disk_copy(app, authed):
    add_load_record(app)
    doc_id = upload_text(authed, rate_text(), "clean.pdf").json()["id"]
    with app.state.session_factory() as session:
        doc = session.get(Document, doc_id)
        path = Path(app.state.settings.storage_dir) / doc.storage_key
        path.unlink()
        assert not path.exists()

    file_res = authed.get(f"/api/documents/{doc_id}/file")
    assert file_res.status_code == 200
    assert file_res.content.startswith(b"%PDF-")

    preview = authed.get(f"/api/documents/{doc_id}/preview.png")
    assert preview.status_code == 200
    assert preview.content.startswith(b"\x89PNG\r\n\x1a\n")
