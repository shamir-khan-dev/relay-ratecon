from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from conftest import add_load_record, make_pdf, rate_text, upload_text

from app.config import Settings
from app.main import create_app
from app.models import Document
from app.security import SlidingWindowLimiter, client_ip


def _request(peer: str, forwarded: str | None = None) -> Request:
    headers = [] if forwarded is None else [(b"x-forwarded-for", forwarded.encode())]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 12345)})


def test_rate_limiter_sweeps_expired_keys_and_allows_reuse():
    now = [0.0]
    limiter = SlidingWindowLimiter(1, 60, clock=lambda: now[0])
    assert limiter.check("client-a")[0] is True
    assert limiter.check("client-a")[0] is False
    now[0] = 61.0
    assert limiter.check("client-b")[0] is True
    assert "client-a" not in limiter._events
    assert limiter.check("client-a")[0] is True


def test_client_ip_uses_rightmost_public_forwarded_address_behind_proxy():
    # Spoofed leftmost values are ignored; the edge-added public address wins.
    req = _request("127.0.0.1", "198.51.100.7, 8.8.8.8")
    assert client_ip(req) == "8.8.8.8"
    # Private proxy hops are skipped, and IPv6 works too.
    assert client_ip(_request("10.0.0.5", "8.8.4.4, 10.0.0.1")) == "8.8.4.4"
    assert client_ip(_request("127.0.0.1", "2001:4860:4860::8888")) == "2001:4860:4860::8888"
    # Direct public peers cannot spoof forwarded headers.
    assert client_ip(_request("93.184.216.34", "8.8.8.8")) == "93.184.216.34"
    # Garbage headers fall back to the proxy peer.
    assert client_ip(_request("10.0.0.5", "not-an-ip")) == "10.0.0.5"


def test_rate_limit_isolates_forwarded_clients_behind_local_proxy(tmp_path):
    app = create_app(_settings(tmp_path, rate_limit_auth_per_minute=1))
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 50000)) as client:
        first = {"X-Forwarded-For": "8.8.8.8"}
        assert client.post("/api/auth/demo", headers=first).status_code == 200
        assert client.post("/api/auth/demo", headers=first).status_code == 429
        other = {"X-Forwarded-For": "1.1.1.1"}
        assert client.post("/api/auth/demo", headers=other).status_code == 200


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
