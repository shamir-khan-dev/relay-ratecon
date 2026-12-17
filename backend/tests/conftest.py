import io
import os
import uuid

os.environ.setdefault("RELAY_SKIP_APP_BOOTSTRAP", "1")
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.config import Settings
from app.db import utcnow
from app.main import create_app
from app.models import LoadRecord, Workspace

BASE_VALUES = {
    "load_number": "RC-1042",
    "reference_number": "PO-77120",
    "broker_name": "Northline Freight",
    "broker_mc": "441209",
    "carrier_name": "Cascade Carrier LLC",
    "carrier_mc": "884213",
    "equipment": "53' Dry Van",
    "commodity": "Paper goods",
    "weight_lbs": 38000,
    "pickup_facility": "Rivergate Distribution Center",
    "pickup_city": "Portland",
    "pickup_state": "OR",
    "pickup_date": "2026-12-18",
    "pickup_time": "08:00",
    "delivery_facility": "Capitol Commerce Park",
    "delivery_city": "Sacramento",
    "delivery_state": "CA",
    "delivery_date": "2026-12-19",
    "delivery_time": "14:00",
    "linehaul_usd": 2400.0,
    "fuel_surcharge_usd": 300.0,
    "accessorials_usd": 0.0,
    "total_usd": 2700.0,
    "payment_terms": "Net 30",
}

CLEAN_LOAD_RECORD = {
    "load_number": "RC-1042",
    "broker_name": "Northline Freight",
    "carrier_name": "Cascade Carrier LLC",
    "equipment": "53' Dry Van",
    "pickup_date": "2026-12-18",
    "delivery_date": "2026-12-19",
    "total_usd": 2700.0,
    "reference_number": "PO-77120",
}


def rate_values(**overrides):
    values = dict(BASE_VALUES)
    values.update(overrides)
    return values


def rate_text(extra_lines=None, **overrides):
    v = rate_values(**overrides)
    lines = ["RATE CONFIRMATION"]
    pairs = [
        ("Load No", "load_number"),
        ("Reference / PO", "reference_number"),
        ("Broker", "broker_name"),
        ("Broker MC", "broker_mc"),
        ("Carrier", "carrier_name"),
        ("Carrier MC", "carrier_mc"),
        ("Equipment", "equipment"),
        ("Commodity", "commodity"),
        ("Pickup Facility", "pickup_facility"),
        ("Pickup City", "pickup_city"),
        ("Pickup State", "pickup_state"),
        ("Pickup Date", "pickup_date"),
        ("Pickup Time", "pickup_time"),
        ("Delivery Facility", "delivery_facility"),
        ("Delivery City", "delivery_city"),
        ("Delivery State", "delivery_state"),
        ("Delivery Date", "delivery_date"),
        ("Delivery Time", "delivery_time"),
        ("Payment Terms", "payment_terms"),
    ]
    for label, key in pairs:
        value = v.get(key)
        if value not in (None, ""):
            lines.append(f"{label}: {value}")
    lines.append(f"Weight: {int(v['weight_lbs']):,} lbs")
    lines.append(f"Linehaul: ${v['linehaul_usd']:,.2f}")
    if v.get("fuel_surcharge_usd") is not None:
        lines.append(f"Fuel Surcharge: ${v['fuel_surcharge_usd']:,.2f}")
    if v.get("accessorials_usd") is not None:
        lines.append(f"Accessorials: ${v['accessorials_usd']:,.2f}")
    lines.append(f"Total Agreed: ${v['total_usd']:,.2f}")
    for extra in extra_lines or []:
        lines.append(extra)
    return "\n".join(lines)


def make_pdf(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    y = 760
    c.setFont("Helvetica", 9)
    for line in text.splitlines():
        if y < 50:
            c.showPage()
            c.setFont("Helvetica", 9)
            y = 760
        c.drawString(48, y, line)
        y -= 14
    c.save()
    return buf.getvalue()


def blank_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture
def settings(tmp_path):
    return Settings(
        database_url=f"sqlite:///{(tmp_path / 'relay-test.db').as_posix()}",
        storage_dir=str(tmp_path / "uploads"),
        llm_provider="heuristic",
        llm_model="offline-parser",
        llm_fallback_model="offline-parser",
        llm_api_key="",
        llm_fallback_to_heuristic=True,
        session_secret="test-session-secret",
        app_env="test",
        inline_worker=True,
        frontend_origin="http://127.0.0.1:3000",
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def authed(client):
    res = client.post("/api/auth/demo")
    assert res.status_code == 200, res.text
    return client


def add_load_record(app, **overrides):
    values = dict(CLEAN_LOAD_RECORD)
    values.update(overrides)
    with app.state.session_factory() as session:
        record = LoadRecord(
            id="load_" + uuid.uuid4().hex[:10],
            workspace_id="ws_northline",
            load_number=values["load_number"],
            broker_name=values["broker_name"],
            carrier_name=values["carrier_name"],
            equipment=values["equipment"],
            pickup_date=values["pickup_date"],
            delivery_date=values["delivery_date"],
            total_usd=values["total_usd"],
            reference_number=values["reference_number"],
            created_at=utcnow(),
        )
        session.add(record)
        session.commit()
        return record.id


def upload_text(client, text, filename="rate.pdf"):
    return client.post(
        "/api/documents",
        files={"file": (filename, make_pdf(text), "application/pdf")},
    )


def get_doc(client, doc_id):
    res = client.get(f"/api/documents/{doc_id}")
    assert res.status_code == 200, res.text
    return res.json()


def make_other_workspace_doc(app, filename="other.pdf"):
    from app.services import create_document_from_bytes

    pdf = make_pdf(rate_text())
    with app.state.session_factory() as session:
        workspace = Workspace(id="ws_other", name="Other Freight", slug="other", created_at=utcnow())
        session.add(workspace)
        session.commit()
        doc, _ = create_document_from_bytes(
            session,
            app.state.settings,
            workspace_id="ws_other",
            filename=filename,
            content_type="application/pdf",
            data=pdf,
            source="upload",
            actor="Other User",
            enforce_sha=False,
        )
        session.commit()
        return doc.id
