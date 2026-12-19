#!/usr/bin/env python
"""Seed the Northline Freight demo workspace from samples/manifest.json."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from sqlalchemy import delete, select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import init_db, make_engine, make_session_factory, utcnow  # noqa: E402
from app.models import AuditEvent, Document, EvalRun, Export, Job, LoadRecord  # noqa: E402
from app.services import (  # noqa: E402
    DEMO_USER_NAME,
    DEMO_WORKSPACE_ID,
    apply_patch,
    approve_document,
    create_document_from_bytes,
    ensure_demo_workspace,
    new_id,
    process_document,
)
from app.workflows.freight_rate_confirmation.rules import blocking_flags  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed the Relay demo workspace.")
    parser.add_argument("--reset", action="store_true", help="Delete existing demo docs/exports/events/evals and rebuild.")
    parser.add_argument("--offline", action="store_true", help="Use the deterministic offline parser instead of the free LLM.")
    parser.add_argument("--provider", default="auto", choices=["auto", "offline"], help="auto uses LLM_PROVIDER from env.")
    return parser.parse_args(argv)


def clear_workspace(session) -> list[str]:
    keys = [
        row
        for row in session.scalars(select(Document.storage_key).where(Document.workspace_id == DEMO_WORKSPACE_ID)).all()
    ]
    session.execute(delete(Export).where(Export.workspace_id == DEMO_WORKSPACE_ID))
    session.execute(delete(AuditEvent).where(AuditEvent.workspace_id == DEMO_WORKSPACE_ID))
    session.execute(delete(Job).where(Job.workspace_id == DEMO_WORKSPACE_ID))
    session.execute(delete(Document).where(Document.workspace_id == DEMO_WORKSPACE_ID))
    session.execute(delete(LoadRecord).where(LoadRecord.workspace_id == DEMO_WORKSPACE_ID))
    session.execute(delete(EvalRun).where(EvalRun.workspace_id == DEMO_WORKSPACE_ID))
    session.commit()
    return keys


def backdate_history(session, doc: Document, role: str, now) -> None:
    created = now - timedelta(days=2)
    extracted = created + timedelta(seconds=8)
    approved = now - timedelta(days=1)
    doc.created_at = created
    doc.extraction_completed_at = extracted
    doc.approved_at = approved
    doc.updated_at = approved
    doc.review_seconds = 22 if role == "history_clean" else 64
    export = session.scalars(select(Export).where(Export.document_id == doc.id)).first()
    if export is not None:
        export.created_at = approved
    for event in session.scalars(select(AuditEvent).where(AuditEvent.document_id == doc.id)).all():
        if event.type == "received":
            event.created_at = created
        elif event.type == "extracted":
            event.created_at = extracted
        elif event.type == "edited":
            event.created_at = approved - timedelta(seconds=30)
        elif event.type in ("approved", "exported"):
            event.created_at = approved
    for job in session.scalars(select(Job).where(Job.document_id == doc.id)).all():
        job.created_at = created
        job.updated_at = extracted
    # Caller commits; refreshing here would reload the old timestamps and drop these edits.


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    manifest_path = REPO / "samples" / "manifest.json"
    if not manifest_path.exists():
        print(f"Sample manifest not found: {manifest_path}", file=sys.stderr)
        print("Run samples/generate_samples.py first.", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    samples = manifest.get("samples") or []
    load_records = manifest.get("load_records") or []
    samples_dir = manifest_path.parent

    base_settings = get_settings()
    if args.offline or args.provider == "offline":
        settings = base_settings.model_copy(update={"llm_provider": "heuristic", "llm_model": "offline-parser"})
    else:
        settings = base_settings

    engine = make_engine(settings.database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with factory() as session:
        ensure_demo_workspace(session)
        existing_docs = session.scalars(select(Document).where(Document.workspace_id == DEMO_WORKSPACE_ID)).all()
        if existing_docs and not args.reset:
            counts: dict[str, int] = {}
            for doc in existing_docs:
                counts[doc.status] = counts.get(doc.status, 0) + 1
            print(
                json.dumps(
                    {"seeded": False, "reason": "workspace already has documents; pass --reset to rebuild", "counts": counts}
                )
            )
            return 0
        storage_keys = clear_workspace(session) if (existing_docs or args.reset) else []
        for key in storage_keys:
            path = Path(settings.storage_dir) / key
            for candidate in (path, path.with_name(path.name + ".preview.png")):
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass

        now = utcnow()
        records_by_load: dict[str, float] = {}
        for record in load_records:
            existing = session.scalars(
                select(LoadRecord).where(
                    LoadRecord.workspace_id == DEMO_WORKSPACE_ID,
                    LoadRecord.load_number == record["load_number"],
                )
            ).first()
            values = {
                "broker_name": record.get("broker_name"),
                "carrier_name": record["carrier_name"],
                "equipment": record["equipment"],
                "pickup_date": record["pickup_date"],
                "delivery_date": record["delivery_date"],
                "total_usd": float(record["total_usd"]),
                "reference_number": record.get("reference_number"),
            }
            if existing is None:
                session.add(
                    LoadRecord(
                        id=new_id("load"),
                        workspace_id=DEMO_WORKSPACE_ID,
                        load_number=record["load_number"],
                        created_at=now,
                        **values,
                    )
                )
            else:
                for key, value in values.items():
                    setattr(existing, key, value)
            records_by_load[record["load_number"]] = float(record["total_usd"])
        session.commit()

        seeded_docs: list[dict] = []
        for sample in samples:
            role = sample.get("role", "")
            if role.startswith("upload_"):
                continue
            pdf_path = samples_dir / sample["file"]
            if not pdf_path.exists():
                print(f"WARNING: sample PDF missing: {pdf_path}", file=sys.stderr)
                continue
            with factory() as session:
                doc, _ = create_document_from_bytes(
                    session,
                    settings,
                    workspace_id=DEMO_WORKSPACE_ID,
                    filename=sample["file"],
                    content_type="application/pdf",
                    data=pdf_path.read_bytes(),
                    source="seed",
                    actor=DEMO_USER_NAME,
                    enforce_sha=False,
                )
                doc_id = doc.id
                load_number = sample.get("load_number") or sample.get("expected_load_number")
            process_document(factory, settings, doc_id)

            with factory() as session:
                doc = session.get(Document, doc_id)
                warnings: list[str] = []
                expected_total = records_by_load.get(load_number or "")

                if role == "history_corrected":
                    current_total = (doc.fields or {}).get("total_usd", {}).get("value")
                    if expected_total is not None and current_total != expected_total:
                        apply_patch(
                            session,
                            doc,
                            {"total_usd": expected_total},
                            "Corrected total against the signed load record.",
                            DEMO_USER_NAME,
                            settings,
                        )
                        session.refresh(doc)
                    elif expected_total is not None:
                        warnings.append("extraction already matched the corrected total; no edit was recorded")

                if role in ("history_clean", "history_corrected"):
                    if doc.status == "approved":
                        pass
                    elif doc.status in ("ready", "needs_review") and not blocking_flags(doc.flags):
                        approve_document(session, doc, DEMO_USER_NAME, DEMO_USER_NAME, settings)
                        session.refresh(doc)
                    else:
                        codes = [flag["code"] for flag in doc.flags or []]
                        warnings.append(f"history document was not approved; status={doc.status}, flags={codes}")
                    if doc.status == "approved":
                        backdate_history(session, doc, role, now)
                session.commit()
                final = session.get(Document, doc_id)
                seeded_docs.append(
                    {
                        "id": final.id,
                        "load_number": final.load_number,
                        "role": role,
                        "status": final.status,
                        "flags": [flag["code"] for flag in final.flags or []],
                        "human_edits": final.human_edits,
                        "model": (final.extractor or {}).get("model"),
                        "warnings": warnings,
                    }
                )
                for warning in warnings:
                    print(f"WARNING [{sample.get('file')}]: {warning}", file=sys.stderr)

        with factory() as session:
            docs = session.scalars(select(Document).where(Document.workspace_id == DEMO_WORKSPACE_ID)).all()
            counts: dict[str, int] = {}
            for doc in docs:
                counts[doc.status] = counts.get(doc.status, 0) + 1
            summary = {
                "seeded": True,
                "provider": settings.llm_provider,
                "model": settings.llm_model,
                "counts": counts,
                "documents": seeded_docs,
            }
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
