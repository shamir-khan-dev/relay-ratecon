"""Optional standalone worker for deployments with INLINE_WORKER=false."""

from __future__ import annotations

import time

from sqlalchemy import select

from app.config import get_settings
from app.db import init_db, make_engine, make_session_factory
from app.models import Job
from app.services import ensure_demo_workspace, process_document


def main() -> None:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with factory() as session:
        ensure_demo_workspace(session)
    print(f"Relay worker ready (provider={settings.llm_provider}, model={settings.llm_model})")
    try:
        while True:
            with factory() as session:
                job = session.scalars(
                    select(Job).where(Job.status == "queued").order_by(Job.created_at.asc())
                ).first()
                document_id = job.document_id if job else None
            if not document_id:
                time.sleep(1.0)
                continue
            process_document(factory, settings, document_id)
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("Relay worker stopped.")


if __name__ == "__main__":
    main()
