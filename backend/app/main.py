"""Relay FastAPI application."""

from __future__ import annotations

import os
import unicodedata
from pathlib import Path
from typing import Iterator
from urllib.parse import quote

from fastapi import BackgroundTasks, Body, Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
import pymupdf
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from app.auth import SESSION_COOKIE, SESSION_TTL_SECONDS, sign_session, verify_session
from app.config import Settings, get_settings
from app.db import init_db, make_engine, make_session_factory
from app.models import Document, User, Workspace
from app.services import (
    ApprovalBlockedError,
    DocumentStateError,
    LIST_STATUSES,
    MAX_UPLOAD_BYTES,
    UnknownFieldError,
    approve_document,
    apply_patch,
    create_document_from_bytes,
    dashboard_payload,
    ensure_demo_workspace,
    evals_latest_payload,
    list_documents_payload,
    operations_payload,
    process_document,
    reset_for_reprocess,
    serialize_document,
    session_payload,
)

VERSION = "0.1.0"


class DocumentPatch(BaseModel):
    fields: dict = Field(default_factory=dict)
    note: str | None = None


class ApproveRequest(BaseModel):
    reviewer_name: str | None = None


def _get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _inline_pdf_disposition(filename: str) -> str:
    cleaned = filename.replace('"', "").replace("\\", "").replace("\r", "").replace("\n", "").strip()
    cleaned = cleaned or "rate-confirmation.pdf"
    ascii_name = unicodedata.normalize("NFKD", cleaned).encode("ascii", "ignore").decode("ascii").strip()
    ascii_name = ascii_name or "rate-confirmation.pdf"
    return f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(cleaned, safe='')}"


def _current_user(
    request: Request,
    session: Session = Depends(_get_session),
) -> User:
    settings: Settings = request.app.state.settings
    user_id = verify_session(request.cookies.get(SESSION_COOKIE), settings.session_secret)
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


def _get_doc_or_404(session: Session, user: User, doc_id: str) -> Document:
    doc = session.get(Document, doc_id)
    if doc is None or doc.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    init_db(engine)
    Path(settings.storage_dir).mkdir(parents=True, exist_ok=True)
    with session_factory() as session:
        ensure_demo_workspace(session)

    app = FastAPI(title="Relay API", version=VERSION)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "extractor": settings.llm_provider,
            "model": settings.llm_model,
            "fallback_model": settings.fallback_name,
            "database": settings.database_kind,
            "version": VERSION,
        }

    @app.post("/api/auth/demo")
    def auth_demo(response: Response, session: Session = Depends(_get_session)) -> dict:
        workspace, user = ensure_demo_workspace(session)
        token = sign_session(user.id, settings.session_secret)
        response.set_cookie(
            key=SESSION_COOKIE,
            value=token,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=settings.app_env == "production",
            path="/",
        )
        return session_payload(user, workspace)

    @app.post("/api/auth/logout")
    def auth_logout(response: Response) -> dict:
        response.delete_cookie(key=SESSION_COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/auth/me")
    def auth_me(user: User = Depends(_current_user), session: Session = Depends(_get_session)) -> dict:
        workspace = session.get(Workspace, user.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=401, detail="Not authenticated")
        return session_payload(user, workspace)

    # ------------------------------------------------------------------
    # Authenticated
    # ------------------------------------------------------------------

    @app.get("/api/dashboard")
    def dashboard(
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        return dashboard_payload(session, user.workspace_id, settings)

    @app.get("/api/documents")
    def list_documents(
        status: str = Query(default="all"),
        q: str = Query(default=""),
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        if status not in LIST_STATUSES:
            raise HTTPException(status_code=400, detail="Unknown status filter.")
        return list_documents_payload(session, user.workspace_id, status=status, q=q)

    @app.post("/api/documents", status_code=202)
    async def upload_document(
        request: Request,
        response: Response,
        background_tasks: BackgroundTasks,
        file: UploadFile = File(...),
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="PDF is too large. Maximum size is 8 MB.")
        filename = Path(file.filename or "rate-confirmation.pdf").name
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files are accepted.")
        content_type = (file.content_type or "").lower().split(";")[0].strip()
        if content_type not in ("application/pdf", "application/octet-stream", ""):
            raise HTTPException(status_code=400, detail="Only PDF files are accepted.")
        if data[:5] != b"%PDF-":
            raise HTTPException(status_code=400, detail="File is not a valid PDF.")

        doc, created = create_document_from_bytes(
            session,
            settings,
            workspace_id=user.workspace_id,
            filename=filename,
            content_type="application/pdf",
            data=data,
            source="upload",
            actor=user.name,
            enforce_sha=True,
        )
        if created and settings.inline_worker:
            background_tasks.add_task(process_document, request.app.state.session_factory, settings, doc.id)
        response.status_code = 202 if created else 200
        return serialize_document(session, doc, settings)

    @app.get("/api/documents/{doc_id}")
    def get_document(
        doc_id: str,
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        doc = _get_doc_or_404(session, user, doc_id)
        return serialize_document(session, doc, settings)

    @app.patch("/api/documents/{doc_id}")
    def patch_document(
        doc_id: str,
        body: DocumentPatch,
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        doc = _get_doc_or_404(session, user, doc_id)
        try:
            apply_patch(session, doc, body.fields or {}, body.note, user.name, settings)
        except UnknownFieldError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except DocumentStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return serialize_document(session, doc, settings)

    @app.post("/api/documents/{doc_id}/approve")
    def approve(
        doc_id: str,
        body: ApproveRequest | None = Body(default=None),
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ):
        doc = _get_doc_or_404(session, user, doc_id)
        reviewer = body.reviewer_name if body else None
        try:
            approve_document(session, doc, user.name, reviewer, settings)
        except ApprovalBlockedError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": "Resolve blocking flags before approval.", "flags": exc.flags},
            )
        except DocumentStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return serialize_document(session, doc, settings)

    @app.post("/api/documents/{doc_id}/reprocess", status_code=202)
    def reprocess(
        doc_id: str,
        request: Request,
        response: Response,
        background_tasks: BackgroundTasks,
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        doc = _get_doc_or_404(session, user, doc_id)
        try:
            reset_for_reprocess(session, doc, settings, user.name)
        except DocumentStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if settings.inline_worker:
            background_tasks.add_task(process_document, request.app.state.session_factory, settings, doc.id)
        response.status_code = 202
        return serialize_document(session, doc, settings)

    @app.get("/api/documents/{doc_id}/file")
    def get_document_file(
        doc_id: str,
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> FileResponse:
        doc = _get_doc_or_404(session, user, doc_id)
        path = Path(settings.storage_dir) / doc.storage_key
        if not path.exists():
            raise HTTPException(status_code=404, detail="Document file not found")
        return FileResponse(
            path,
            media_type="application/pdf",
            headers={"Content-Disposition": _inline_pdf_disposition(doc.filename)},
        )

    @app.get("/api/documents/{doc_id}/preview.png")
    def get_document_preview(
        doc_id: str,
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> Response:
        doc = _get_doc_or_404(session, user, doc_id)
        path = Path(settings.storage_dir) / doc.storage_key
        if not path.exists():
            raise HTTPException(status_code=404, detail="Document file not found")
        cache = path.with_name(path.name + ".preview.png")
        try:
            if not cache.exists() or cache.stat().st_mtime < path.stat().st_mtime:
                with pymupdf.open(path) as pdf:
                    if pdf.page_count < 1:
                        raise ValueError("PDF has no pages")
                    page = pdf.load_page(0)
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6), alpha=False)
                    cache.write_bytes(pix.tobytes("png"))
            return Response(
                content=cache.read_bytes(),
                media_type="image/png",
                headers={"Cache-Control": "private, max-age=3600"},
            )
        except Exception as exc:  # noqa: BLE001 - a bad PDF must not break the review page
            raise HTTPException(status_code=404, detail="Preview not available") from exc

    @app.get("/api/evals/latest")
    def evals_latest(
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        return evals_latest_payload(session, user.workspace_id)

    @app.get("/api/operations")
    def operations(
        user: User = Depends(_current_user),
        session: Session = Depends(_get_session),
    ) -> dict:
        return operations_payload(session, user.workspace_id, settings)

    return app


# Uvicorn uses `app.main:app`. Tests set RELAY_SKIP_APP_BOOTSTRAP=1 before import
# so importing create_app never touches a real database or storage folder.
if os.environ.get("RELAY_SKIP_APP_BOOTSTRAP") != "1":
    app = create_app()
