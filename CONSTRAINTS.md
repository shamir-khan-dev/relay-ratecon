# Constraints

Last reviewed: 2026-12-18

## Floor (always enforced)

- No new suppression comments (`@ts-ignore`, `eslint-disable`, `# noqa`, `# type: ignore`) without an explicit reason.
- No unimplemented stubs (`throw new Error("Not implemented")`, empty `catch {}`).
- No skipped or deleted tests without a reason in the commit message.
- No secrets in source (`backend/.env` and `.freebuff/project-id` are never committed).
- Deterministic money math, date order, and TMS load-record checks live in `backend/app/workflows/freight_rate_confirmation/rules.py` and are never delegated to an LLM.
- Human approval (`POST /api/documents/{id}/approve` or `relay_approve_document`) is a hard gate; blocking flags return `409` / `isError: true`.

## Enforced with numbers

| Dimension | Rule | Checked by | Runs at |
| --- | --- | --- | --- |
| Backend tests | Zero failures, offline & deterministic | `cd backend && ../.venv/Scripts/python -m pytest -q` | task end, CI |
| Frontend types | Zero TypeScript errors | `cd frontend && npx tsc --noEmit` | every edit, CI |
| Frontend lint | Zero ESLint errors | `cd frontend && npm run lint` | every edit, CI |
| Frontend build | Production Next.js build succeeds | `cd frontend && npm run build` | task end, CI |
| MCP smoke | `relay_mcp` initializes over stdio JSON-RPC | `python -m app.mcp_server` | task end, CI |
