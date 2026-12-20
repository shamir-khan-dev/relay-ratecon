# Relay

**Freight rate-confirmation intake, checked before it hits the TMS.**

Relay is a full-stack, portfolio-grade deployment of a freight operations workflow. An operations coordinator uploads a signed carrier rate confirmation PDF. A free LLM extracts 24 fields with page quotes. Deterministic code checks the math and the TMS load record. A human fixes any exception, approves, and one idempotent export goes to a fake TMS adapter. Every run is measured against a fixed eval set and every action lands in an audit trail.

Built as a Forward Deployed Engineer (FDE) portfolio project: discovery, scoping, LLM extraction, deterministic validation, human-in-the-loop review, an eval loop, and an operations view in one working system.

## What is in the box

- **Next.js 15 + React 19 + Tailwind v4** operations desk: `/login`, `/` intake ledger, `/documents/[id]` side-by-side review workbench, `/evals` eval lab, `/operations` run ledger.
- **FastAPI + SQLAlchemy 2 + Postgres 17**: workspace-scoped documents, load records, exports, audit events, eval runs, and a demo login with an HMAC cookie.
- **Freight workflow pack**: 24 canonical fields, a versioned prompt (`fr-ratecon-v1`), 11 rule codes across 7 rule families, and a deterministic offline parser fallback.
- **Free model path**: local FreeLLMAPI at `http://127.0.0.1:3001/v1`, primary model `gemini-3.5-flash-lite`, automatic fallback to the free `auto` router, then the offline parser. No paid keys, no Ollama requirement.
- **Data pack**: 9 synthetic rate-confirmation PDFs, 9 matching TMS load records, and 2 one-click upload samples.
- **Eval pack**: 40 synthetic cases (24 dev / 16 holdout), a repeatable CLI runner, persisted runs, and four reports: offline baseline, fresh production-config live run, earlier healthy-pool `auto` run, and later stress run.
- **Docs**: case study, runbook, demo script, failure report, resume bullets, discovery log, and 6 ADRs.

## Architecture

```mermaid
flowchart LR
    U[Operations lead] -->|PDF upload| F[Next.js desk]
    F -->|/api proxy| B[FastAPI]
    B --> S[(Postgres / SQLite in tests)]
    B --> W[Background worker]
    W --> T[PDF text layer + page markers]
    T --> E[Extractor: free LLM pool -> auto -> offline parser]
    E --> V[Deterministic rules + TMS load record]
    V --> R{Flags?}
    R -->|clean| Q[Ready to approve]
    R -->|warning / blocking| H[Needs review]
    H -->|human edit + save| V
    Q -->|human approve| X[Idempotent fake TMS export]
    H -->|human resolve + approve| X
    X --> A[(Audit events + Export)]
    D[40-case eval set] --> EV[Eval runner]
    EV --> A2[(EvalRun)]
    EV --> F
```

### Request flow

1. **Upload** — validate extension, MIME, magic bytes, and 8 MB limit. Deduplicate by SHA-256 inside the workspace.
2. **Read** — extract the PDF text layer with page markers. Scanned PDFs fail cleanly because OCR is out of scope for v1.
3. **Extract** — call the free model pool with a strict JSON prompt. The document text is untrusted data in `<document>` tags. On invalid JSON, try a repair and a fresh generation; on rate limit or timeout, try the `auto` route; if the pool is still down, use the offline parser when fallback is enabled.
4. **Check** — deterministic rules in `backend/app/workflows/freight_rate_confirmation/rules.py` check required fields, arithmetic, date order, load record, duplicates, untrusted text, and low confidence. The model never does the money math.
5. **Review** — a person sees the original PDF page next to extracted fields, page quotes, flags, and the TMS snapshot. Saving an edit re-runs all checks. Blocking flags stop approval; warnings do not.
6. **Approve and sync** — approval re-validates, writes an audit event and one `Export` row in the same transaction, and makes the document read-only. The export is idempotent: `document_id` is unique, `idempotency_key` is `export:{doc_id}`, and the fake TMS reference is `TMS-{load_number}`.
7. **Measure** — the eval runner scores fields, flags, decisions, latency, and failures against fixed cases; `/evals` and `/operations` show the latest run and live desk metrics.

## Rule pack (`fr-ratecon-v1`)

| Code | Severity | What it checks |
| --- | --- | --- |
| `MISSING_FIELD` | blocking | One flag per missing required field |
| `TOTAL_MISMATCH` | blocking | `linehaul + fuel + accessorials == total` within $0.01 |
| `DATE_ORDER` | blocking | Pickup date is not after delivery date |
| `MISSING_LOAD_RECORD` | warning | No TMS load record matches the load number |
| `RATE_MISMATCH` | blocking | Total differs from the TMS load record |
| `EQUIPMENT_MISMATCH` | blocking | Equipment differs from the load record |
| `CARRIER_MISMATCH` | blocking | Carrier name differs from the load record |
| `PICKUP_DATE_MISMATCH` | blocking | Pickup date differs from the load record |
| `DUPLICATE_LOAD` | warning | Another approved document has the same load number |
| `UNTRUSTED_CONTENT` | warning | Source text contains instruction-like phrasing; treated as data, never followed |
| `LOW_CONFIDENCE` | warning | A critical field was extracted with confidence below 0.70 (max 3 flags, excluded from eval flag metrics) |

The 9 critical fields are `load_number`, `reference_number`, `carrier_name`, `carrier_mc`, `equipment`, `pickup_date`, `delivery_date`, `linehaul_usd`, and `total_usd`.

## Eval results

Dataset: `fr-evals-v1`, 40 synthetic cases, 24 dev / 16 holdout. Reports: `evals/report-offline.json` (offline baseline), `evals/report-live.json` (fresh production-config run: pinned primary `gemini-3.5-flash-lite`, 2026-12-20), `evals/report-auto-run1.json` (earlier free-pool `auto` run while healthy), and `evals/report-auto.json` (later free-pool `auto` stress run).

| Metric | Offline parser baseline | Live free primary (production config) | Live free-pool (`auto`, earlier healthy pool) |
| --- | ---: | ---: | ---: |
| Field accuracy (24 fields) | 0.981 | 1.000 | 0.900 |
| Critical-field recall (9 fields) | 0.961 | 1.000 | 0.900 |
| Flag precision | 0.671 | 1.000 | 0.871 |
| Flag recall | 0.806 | 1.000 | 0.871 |
| Decision accuracy | 0.900 | 1.000 | 0.900 |
| Clean pass rate | 0.556 | 1.000 | 1.000 |
| Failed cases | 0 / 40 | 0 / 40 | 4 / 40 |
| Avg latency | offline | 4.9 s | 12.2 s |
| p95 latency | offline | 5.9 s | 45.5 s |

How to read this:

- The offline parser is precise on fields but weak on clean pass rate and flag precision; it shows why deterministic rules and evals matter.
- This is a live run of the production config with fallback disabled, so model failures count as failures. The production upload path keeps fallback enabled so a paused free key does not break intake.
- The fresh run (`evals/report-live.json`) used the pinned primary `gemini-3.5-flash-lite` with `auto` only as a fallback and passed all 40 cases: 1.000 field accuracy, flag precision/recall, decision accuracy, and clean pass rate, 0 failures, 4.9s average and 5.9s p95 latency. It is one sample on a synthetic dataset built from the rule spec, not proof of real-world accuracy.
- An earlier free-pool `auto` run while the pool was healthy (`evals/report-auto-run1.json`) had 4 extraction failures and 12.2s average latency. A later `auto` stress run during a rate-limited window (`evals/report-auto.json`) produced 20 failed cases (field accuracy 0.50, average 47.2s) even with retries, so `auto` is not stable enough to be the primary path. Both `auto` reports are kept in `evals/`, and `docs/FAILURE_REPORT.md` explains what changed.
- The dataset is synthetic and built from the rule spec. It is a regression suite, not proof of real-world accuracy. Real, consented, de-identified rate confirmations are the next eval step.
- FreeLLMAPI `auto` routes across healthy free models, so per-case routed models vary; the report says so.

See `docs/FAILURE_REPORT.md` for the live failures, root causes, and fixes.

## Demo workspace

Seed the demo to get Northline Freight with user Dana Okafor (Operations lead) and seven processed documents:

| Load | Scenario | Expected state |
| --- | --- | --- |
| RC-1040 | Clean | Approved |
| RC-1041 | Corrected total | Approved after 1 edit (seeded from the free model pool, or the offline parser with `--offline`) |
| RC-1042 | Clean | Ready to approve |
| RC-1043 | Printed total $5,250 vs line items $5,000 | Needs review: `TOTAL_MISMATCH` + `RATE_MISMATCH` |
| RC-1044 | Document total differs from load record | Needs review: `RATE_MISMATCH` |
| RC-1045 | Carrier differs from load record | Needs review: `CARRIER_MISMATCH` |
| RC-1046 | Instruction-like note in the PDF | Needs review: `UNTRUSTED_CONTENT` |

Two upload samples are in `frontend/public/samples/` for the upload modal: `RC-1047_upload_clean.pdf` (clean) and `RC-1048_upload_exception.pdf` (total mismatch). All companies, people, loads, and PDFs are synthetic.

### The 3-minute demo

1. Open `http://127.0.0.1:3000/login` and click **Enter demo workspace**.
2. Open **RC-1043**, read the two blocking flags, change **Total agreed** from `5250` to `5000`, click **Save changes**, then **Approve & sync**. Confirm `All checks passed`, read-only **Approved** state, and **TMS reference TMS-RC-1043**.
3. Return to **Intake desk** and upload the **Clean rate confirmation** sample (RC-1047) to see live processing.
4. Open **Eval lab** for the latest run, slices, and failures.
5. Open **Operations** for straight-through rate, median touch time, model usage, exports, and audit events.

Full script with timestamps: `docs/DEMO_SCRIPT.md`.

## Quick start

```bash
# 1. Install
.venv/Scripts/python -m pip install -r backend/requirements.txt
cd frontend && npm install && cd ..

# 2. Configure
cp backend/.env.example backend/.env   # set LLM_API_KEY and SESSION_SECRET locally

# 3. Start Postgres (portable local install in .tools/)
PG="$PWD/.tools/pgsql/pgsql/bin"
"$PG/pg_ctl.exe" -D .pgdata -l .tools/pg.log -o "-p 55432 -h 127.0.0.1" start

# 4. Seed the demo workspace
cd backend && ../.venv/Scripts/python scripts/seed_demo.py --reset && cd ..

# 5. Backend (terminal 1)
cd backend && ../.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 6. Frontend (terminal 2)
cd frontend && npm run dev -- --hostname 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000/login`. For offline mode, set `LLM_PROVIDER=heuristic` and `LLM_MODEL=offline-parser` in `backend/.env`; no FreeLLMAPI server or key is needed. For SQLite instead of Postgres, set `DATABASE_URL=sqlite:///./data/relay.db`.

Full setup, eval commands, reset steps, and troubleshooting: `docs/RUNBOOK.md`.

## Run online (free Render blueprint)

`render.yaml` defines a free three-service stack: FastAPI API, Next.js web service, and Postgres. Push the repo to GitHub and create a Render Blueprint from the repo root.

- The public demo runs the deterministic offline parser (`LLM_PROVIDER=heuristic`) because the local FreeLLMAPI server is not reachable from the cloud. Set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` to use Claude instead.
- `backend/scripts/render_start.sh` resets and seeds the synthetic demo workspace on boot, then imports the offline and live eval reports.
- Free Render web services sleep after 15 minutes without traffic. Free Render Postgres expires 30 days after creation. For a long-lived resume link, use a free Neon/Supabase Postgres URL or upgrade the database before expiry.
- Uploaded PDF bytes are stored in Postgres, so file previews survive restarts even when the web service disk is ephemeral.
- `APP_ENV=production` requires a random `SESSION_SECRET` of at least 32 characters and an HTTPS `FRONTEND_ORIGIN`. Render generates the secret in `render.yaml`.

## Project layout

```text
backend/
  app/
    main.py                 FastAPI routes and auth guard
    services.py             pipeline, validation, approval, exports, payloads
    models.py               Workspace, User, LoadRecord, Document, Export, AuditEvent, EvalRun, Job
    auth.py                 HMAC-signed demo session cookie
    security.py             production config guard and per-IP rate limiter
    worker.py               background processing entry point
    workflows/freight_rate_confirmation/
      schema.py             24 fields, normalization, confidence
      prompt.py             extraction prompt and untrusted-document wrapper
      extractor.py          free LLM call, repair/retry, offline parser fallback
      rules.py              deterministic validation and flag copy
    evals/runner.py         scoring, slices, CLI, DB import
  scripts/                  seed_demo.py, import_eval.py
  tests/                    75 tests (rules, extractor, API, MCP, security, evals)
frontend/
  src/app/                  login, intake desk, review workbench, eval lab, operations
  src/components/           app shell, upload dialog, badges, UI primitives
  src/lib/                  API client, field schema, formatting
  public/samples/           one-click upload samples
samples/                    9 synthetic PDFs + manifest.json + generator
evals/                      dataset.jsonl, dataset.meta.json, generator, reports, README
docs/                       CONTRACT.md, CASE_STUDY.md, RUNBOOK.md, DEMO_SCRIPT.md,
                            FAILURE_REPORT.md, RESUME_BULLETS.md, DISCOVERY_LOG.md, adr/
render.yaml                 free Render blueprint (API + web + Postgres)
AGENTS.md / CLAUDE.md      repo rules, commands, and boundaries for coding agents
.claude/skills/             auto-skill router and relay-ratecon-triage SOP
```

## Checks

```bash
cd backend && ../.venv/Scripts/python -m pytest -q
cd frontend && npm run lint && npm run build
```

The backend suite uses SQLite and offline extraction. It makes no network calls. Last local run: 75 passed, 1 third-party deprecation warning (`starlette.testclient`).

## Design decisions

- **LLM reads, code decides.** Money, dates, carrier identity, and load-record comparisons are deterministic and unit-tested. See `docs/adr/0001-workflow-pack-and-deterministic-rules.md`.
- **Human approval is a hard gate.** Blocking flags stop approval; approved documents are read-only; exports are idempotent. See `docs/adr/0002-human-approval-and-idempotent-export.md`.
- **Free models with an honest fallback.** The pipeline tries the configured model, then the `auto` route, then the offline parser. Eval runs disable fallback so failures are visible. See `docs/adr/0003-free-model-pool-with-offline-fallback.md`.
- **Evals are a product surface.** Fixed dataset, repeatable runner, persisted runs, and a UI that shows slices and failures. See `docs/adr/0004-eval-harness-as-product-surface.md`.
- **The source PDF always renders.** A server-rendered first-page PNG avoids blank embedded PDF viewers. See `docs/adr/0005-server-rendered-pdf-preview.md`.

## Security and scope

- **Demo authentication only:** one-click login sets an HMAC-signed, HTTP-only, `SameSite=Lax` cookie (`Secure` in production). Any visitor enters the shared synthetic demo workspace. This is a public sandbox, not a multi-user identity system.
- **Production guard:** `APP_ENV=production` refuses to start with a default or short `SESSION_SECRET`, requires an HTTPS `FRONTEND_ORIGIN`, disables `/docs` and `/openapi.json`, and adds HSTS.
- **Request hardening:** security headers (`nosniff`, `DENY` framing, referrer policy, permissions policy), `no-store` on API responses, cross-site write Origin checks, and in-memory per-IP limits for login, uploads, and API calls.
- **Uploads:** capped at 8 MB, checked for PDF content type and magic bytes, scoped to a workspace, and deduplicated by SHA-256. PDF bytes are stored in Postgres with an optional local cache. Preview rendering caps the page size.
- **Audit identity:** approvals take the reviewer name from the signed session, not from the request body.
- **Prompt injection:** PDF text is wrapped in `<document>` tags and treated as untrusted data. Instruction-like text raises `UNTRUSTED_CONTENT`; money math is deterministic code.
- **Secrets:** stay in `backend/.env` or host environment variables. The frontend has no secrets. Only `.env.example` is committed.
- **Verified dependency checks:** `npm audit --audit-level=high` reports 0 vulnerabilities after overriding PostCSS to 8.5.35; `pip check` reports no broken requirements.
- **Limits:** single-instance in-memory rate limiter; demo login is not real auth; the TMS adapter is fake; all data is synthetic. Non-goals for v1: real TMS connector, real email inbox, OCR for scans, multi-page preview paging, billing, signup, real auth.

## Outreach and next steps

- Discovery post published on LinkedIn: `https://www.linkedin.com/feed/update/urn:li:share:7539227046246334464/`. Gmail contact scopes were unavailable and the mailbox had no freight contacts, so no cold emails were sent. Details: `docs/DISCOVERY_LOG.md`.
- Next: 5 freight-ops interviews, real de-identified rate confirmations for the eval set, OCR for scanned PDFs, multi-page preview, a real TMS adapter behind an outbox, and a long-lived hosted database and real auth.

## More docs

- `docs/CASE_STUDY.md` — problem, scope, architecture, results, and what I would do next.
- `docs/FAILURE_REPORT.md` — live eval failures, root causes, fixes, and residual risk.
- `docs/RESUME_BULLETS.md` — resume-ready bullets with measured numbers.
- `docs/DEMO_SCRIPT.md` — 3-minute walkthrough.
- `docs/RUNBOOK.md` — setup, evals, reset, troubleshooting.
- `docs/DISCOVERY_LOG.md` — outreach record.
- `docs/adr/` — architecture decision records.
- `docs/CONTRACT.md` — build contract and API/UI/data spec.
- `docs/AUTO_SKILL_LOG.md` — Auto Skill pass history: area, skill used, check result.
- `AGENTS.md` — commands, layout, boundaries, and conventions for coding agents (imported by `CLAUDE.md`).
