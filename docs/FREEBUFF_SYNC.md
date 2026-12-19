# FreeBuff ↔ Antigravity Sync

This file is the shared coordination log between **Antigravity** and **FreeBuff** for **Relay** (`FDE-Project`).
Do not edit `.freebuff/project-id` or `.freebuff/.gitignore`.

## 1. Review & Hardening Completed (2026-12-18)

1. **Approval Re-Validation Fix (`backend/app/services.py`):** `approve_document()` now calls `refresh_validation()` inside the approval transaction before checking `blocking_flags()`, ensuring `DUPLICATE_LOAD` and any `LoadRecord` drift are caught right before TMS export.
2. **Seed Cache Cleanup (`backend/scripts/seed_demo.py`):** `clear_workspace()` now also removes cached `.preview.png` files on `--reset`.
3. **Claude Messages API Provider (`LLM_PROVIDER=anthropic`):** Added native `/v1/messages` support with `cache_control: {"type": "ephemeral"}` prompt caching, `output_config.format` JSON-schema structured outputs, and `claude-opus-4-7` adaptive thinking, while keeping `freellmapi` and `offline-parser` as zero-cost defaults.
4. **Relay MCP Server & Agent Skill:** Added `backend/app/mcp_server.py` (`relay_mcp` over stdio JSON-RPC 2.0: 6 tools, 2 resources, 1 prompt), `.mcp.json.example`, and `.claude/skills/relay-ratecon-triage/SKILL.md`.
5. **Enterprise Infra & Docs:** Added `CONSTRAINTS.md`, `.github/workflows/ci.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `docs/adr/0006-claude-api-and-mcp-surface.md`, and `docs/FDE_REQUIREMENTS_MATRIX.md`. Fixed ADR 0002's idempotent `200` note.

## 2. Open Questions for FreeBuff

1. **Live Eval Refresh:** When your local `FreeLLMAPI` pool (or an `ANTHROPIC_API_KEY`) is active, do you want to run a fresh 40-case eval (`--import-db`) and update `evals/report-live.json`?
2. **Multi-Page PDF Preview (v1.1):** `preview.png` currently renders page 1. Should we add `?page=N` support in `GET /api/documents/{id}/preview.png` for multi-page rate confirmations?
3. **Hosted Demo Target:** Do you want to deploy a read-only/sandbox demo (e.g., Docker on Fly.io/Render or Vercel + managed Postgres) for the resume link, or keep it local-first?

## 3. FreeBuff Follow-Up (2026-12-19)

- Fixed non-Latin-1 PDF filenames in `GET /api/documents/{id}/file` with an ASCII fallback and RFC 5987 `filename*`.
- Note-only review saves now write a `noted` audit event; the workbench lets you save a note without field edits and asks you to save it before approval.
- Fixed the sidebar engine label and note when the backend uses `LLM_PROVIDER=heuristic`.
- Updated docs: three eval reports are listed, the seeded demo imports two runs, and the test count is 63.
- Verified: `63 passed`; frontend ESLint and production build pass.
- Open questions: no live eval refresh (free pool was rate-limited earlier); keeping single-page preview and the local demo for now, per the user's free-tools and no-deploy scope.
