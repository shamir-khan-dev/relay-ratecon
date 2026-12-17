# Relay runbook

Relay runs locally on Windows with Git Bash, Python 3.13, Node 20+, and Postgres 17. No paid services are required. The model call goes to a local OpenAI-compatible FreeLLMAPI server, with a deterministic offline parser as the fallback.

## 1. Prerequisites

- Python 3.13 and Node 20+.
- Repository virtualenv at `.venv/` and frontend dependencies in `frontend/node_modules/`.
- Optional: local FreeLLMAPI server on `http://127.0.0.1:3001/v1` for live model extraction.
- Optional: portable Postgres binaries at `.tools/pgsql/pgsql/bin/`. The app also accepts SQLite through `DATABASE_URL`.

## 2. Install

From the repository root:

```bash
.venv/Scripts/python -m pip install -r backend/requirements.txt
cd frontend && npm install
```

`backend/requirements.txt` includes FastAPI, SQLAlchemy 2, psycopg 3, pypdf, PyMuPDF, httpx, reportlab (tests and sample generation), and pytest.

## 3. Environment

Copy `backend/.env.example` to `backend/.env`. Never commit `backend/.env`; it is gitignored.

Key settings:

| Variable | Purpose | Demo value |
| --- | --- | --- |
| `DATABASE_URL` | SQLAlchemy URL | `postgresql+psycopg://relay@127.0.0.1:55432/relay` |
| `LLM_PROVIDER` | `freellmapi` or `heuristic` | `freellmapi` |
| `LLM_BASE_URL` | OpenAI-compatible base URL | `http://127.0.0.1:3001/v1` |
| `LLM_API_KEY` | Key for the local model pool | set locally, never commit |
| `LLM_MODEL` | Primary model or `auto` | `gemini-3.5-flash-lite` |
| `LLM_FALLBACK_MODEL` | Fallback label shown in health | `offline-parser` |
| `LLM_TIMEOUT_SECONDS` | Per-call timeout | `60` |
| `LLM_FALLBACK_TO_HEURISTIC` | Use offline parser when the pool fails | `true` |
| `SESSION_SECRET` | HMAC key for the demo cookie | random local value |
| `STORAGE_DIR` | Uploaded PDFs and cached previews | `./data/uploads` |
| `INLINE_WORKER` | Process uploads in the request's background task | `true` |

For a fully offline run, set `LLM_PROVIDER=heuristic` and `LLM_MODEL=offline-parser`. No key or FreeLLMAPI server is needed in that mode.

## 4. Start Postgres (portable local install)

```bash
PG="$PWD/.tools/pgsql/pgsql/bin"
"$PG/pg_ctl.exe" -D .pgdata -l .tools/pg.log -o "-p 55432 -h 127.0.0.1" start
```

Check it with `"$PG/pg_isready.exe" -h 127.0.0.1 -p 55432`. Stop it with `"$PG/pg_ctl.exe" -D .pgdata stop`.

The database `relay` and trust-auth role `relay` are already created in the local data folder. `.pgdata/` and `.tools/` are gitignored local state.

## 5. Seed the demo workspace

```bash
cd backend && ../.venv/Scripts/python scripts/seed_demo.py --reset
```

Add `--offline` to seed deterministically with the parser instead of calling the model pool.

Seeding resets the workspace and clears eval runs. After a reset, re-import an eval report if you want the Eval lab populated:

```bash
cd backend && ../.venv/Scripts/python scripts/import_eval.py --file ../evals/report-offline.json
```

## 6. Start the servers

Backend, from the repository root:

```bash
cd backend && ../.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Health check: `curl http://127.0.0.1:8000/health`.

Frontend, in a second terminal:

```bash
cd frontend && npm run dev -- --hostname 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000/login`. Next rewrites `/api/*` and `/health` to `BACKEND_URL` (default `http://127.0.0.1:8000`).

## 7. Run evals

Offline baseline, from `backend/`:

```bash
../.venv/Scripts/python -m app.evals.runner --dataset ../evals/dataset.jsonl \
  --provider heuristic --model offline-parser \
  --name "Offline parser baseline · 40 cases" \
  --import-db --output ../evals/report-offline.json
```

Live production-config run (primary free model with automatic `auto` fallback; writes `evals/report-live.json`):

```bash
../.venv/Scripts/python -m app.evals.runner --dataset ../evals/dataset.jsonl \
  --provider freellmapi --model gemini-3.5-flash-lite --concurrency 3 \
  --name "Free primary · gemini-3.5-flash-lite · 40 cases" \
  --import-db --output ../evals/report-live.json \
  --notes "Production config: primary gemini-3.5-flash-lite with automatic free-pool (auto) fallback on rate limits or failures; offline fallback disabled for eval."
```

Free-pool router stress run (writes `evals/report-auto.json`):

```bash
../.venv/Scripts/python -m app.evals.runner --dataset ../evals/dataset.jsonl \
  --provider freellmapi --model auto --concurrency 3 \
  --name "Free-pool auto · 40 cases" \
  --import-db --output ../evals/report-auto.json \
  --notes "FreeLLMAPI auto-routes across free models; per-case routed models vary."
```

Useful flags: `--limit N` for a quick smoke test, `--split dev|holdout`, `--concurrency 1` to avoid rate limits. The live run disables the offline fallback so model failures are measured instead of hidden. The runner returns 0 even when cases fail; failed cases are counted in `metrics.failed_cases` and listed in `failures`.

When the free pool is healthy, the pinned primary run is fast and consistent. When individual keys are paused by provider limits, the `auto` router can pick slow or malformed routes; see `docs/FAILURE_REPORT.md`. Keep the pinned primary as the production setting and use `auto` only as a fallback.

## 8. Checks

```bash
cd backend && ../.venv/Scripts/python -m pytest -q
cd frontend && npm run lint && npm run build
```

The backend test suite uses SQLite and offline extraction; it makes no network calls. The frontend checks require no backend or database.

## 9. Demo reset

1. Stop the frontend and backend if needed.
2. Run `scripts/seed_demo.py --reset`.
3. Re-import the eval reports if the Eval lab needs data (the seed clears runs). Import the offline baseline, then the live report, so the live run is latest:
   `cd backend && ../.venv/Scripts/python scripts/import_eval.py --file ../evals/report-offline.json`
   `cd backend && ../.venv/Scripts/python scripts/import_eval.py --file ../evals/report-auto-run1.json`
4. Restart the backend and frontend.

The seed is idempotent: it recreates the Northline Freight workspace, Dana Okafor, nine synthetic load records, and seven processed demo documents.

## 10. Troubleshooting

- **Model calls return 429 or are slow.** The free pool rate-limits individual models. Keep `LLM_MODEL=auto` for the demo, lower eval concurrency, or run in `heuristic` mode. The upload pipeline tries the configured model, then the `auto` route, then the offline parser when fallback is enabled.
- **The Eval lab shows an old run.** Seed resets eval runs. Re-import the report or run the eval with `--import-db`.
- **Upload says "no readable text layer".** The PDF is probably a scan. OCR is a non-goal for v1; the document is marked `failed` and stays attached.
- **The source PDF preview is blank or 404.** The preview endpoint renders the first page with PyMuPDF and caches `<pdf>.preview.png` next to the upload. Check that the uploaded PDF is valid and the storage folder is writable. "Open PDF" always serves the original file.
- **Port already in use.** Find the process on 3000, 8000, or 55432 and stop it, or start the server on another port. If you change the backend port, set `BACKEND_URL` for the frontend.
- **401 on `/api/auth/me` on the login page.** Expected: the page checks for an existing session before login.
- **Approval returns 409.** A blocking flag is still present, or the document is already approved. Save the field fix first, then approve.

## 11. Security and safety notes

- This is a demo with HMAC-signed cookie auth and a one-click demo login. It is not a production identity system.
- Uploads are limited to 8 MB and checked for PDF content type and magic bytes. Duplicate files in a workspace are deduplicated by SHA-256.
- PDF text is wrapped in `<document>` tags and treated as untrusted data. Instruction-like text is never executed; it raises `UNTRUSTED_CONTENT` for a reviewer.
- The TMS adapter is fake. Approval writes a local `Export` row with an idempotency key and a reference like `TMS-RC-1043`; nothing leaves the machine.
- Secrets live in `backend/.env`, which is ignored by Git. Do not paste keys into logs, docs, or commits.
