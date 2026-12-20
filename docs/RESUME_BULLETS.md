# Resume bullets — Relay

Use the version that fits the resume space. Numbers come from the checked-in eval reports and the local demo run. See `evals/report-offline.json` and `evals/report-live.json`.

## Primary bullets

- Built **Relay**, a full-stack freight rate-confirmation workbench (**Next.js 15, React 19, FastAPI, SQLAlchemy 2, PostgreSQL 17**) that extracts 24 fields with page quotes via a **Claude Messages API** adapter (prompt caching + JSON-schema structured outputs) or a zero-cost local model pool, checks 7 deterministic rule families, and gates an idempotent TMS export.
- Delivered **Model Context Protocol (MCP) & Agent Skill** artifacts: a stdio JSON-RPC 2.0 `relay_mcp` server (6 annotated tools, 2 resources, 1 triage prompt) and a `relay-ratecon-triage` skill enforcing human-in-the-loop approval on blocking money/carrier mismatches.
- Built a **40-case eval harness** (24 dev / 16 holdout) with field accuracy, critical-field recall, flag precision/recall, decision accuracy, clean pass rate, latency, and failure slices; persisted runs feed an in-product Eval lab. Offline baseline: 0.981 field accuracy; live production config (pinned free primary `gemini-3.5-flash-lite`, 40 cases): 1.000 field accuracy, 1.000 flag precision and recall, 1.000 clean pass rate, 0/40 failures, 4.9s average and 5.9s p95 latency; an earlier unpinned `auto` router stress run failed 20/40 when the free pool was rate-limited.
- Implemented a **human approval gate and idempotent export** with transactionally re-validated rules, audit events, unique `document_id` / `idempotency_key` constraints, read-only approved records, and a closed-loop `TMS-{load_number}` reference.
- Shipped an **operator-focused UI** (intake ledger, side-by-side PDF review, exception cards with expected vs actual values, run timeline, eval lab, operations ledger) plus Docker Compose and GitHub Actions CI.
- **Validated delivery:** 75 backend tests across rules, Claude/free-pool extraction, API, MCP server, security hardening, and evals; frontend TypeScript, lint, production build, and dependency audits pass.

## Shorter two-line version

- Built **Relay**, a Next.js + FastAPI + Postgres freight rate-confirmation workbench that extracts 24 fields with a free LLM pool, verifies math and TMS load records with deterministic rules, and gates a human-approved idempotent export; 75 backend tests and frontend build pass.
- Built a 40-case eval harness with persisted runs and failure slices; offline baseline 0.981 field accuracy / 0.806 flag recall; live production config 1.000 field accuracy / 1.000 flag recall / 1.000 clean pass rate (0/40 failures).

## Project entry for a portfolio site

**Relay — Freight rate-confirmation intake, checked before it hits the TMS**
Next.js 15 · React 19 · FastAPI · SQLAlchemy 2 · PostgreSQL 17 · free LLM pool

Signed rate confirmations are messy PDFs with money math and a TMS load record behind them. Relay extracts 24 fields with a free model pool (with an offline parser fallback), checks 7 rule families in deterministic code, sends only exceptions to a human review workbench, and writes one idempotent export after approval. A 40-case eval harness tracks field accuracy, flag precision/recall, clean pass rate, failures, and latency in an in-product Eval lab.

- Case study: `docs/CASE_STUDY.md`
- Demo script: `docs/DEMO_SCRIPT.md`
- Eval reports: `evals/report-offline.json`, `evals/report-live.json`, `evals/report-auto-run1.json`, `evals/report-auto.json`

## Metrics to refresh before sending

- Re-run `pytest -q` and update the test count if tests change.
- Re-run the live eval with `--import-db` if the free pool has changed; update the exact numbers in `README.md`, `CASE_STUDY.md`, `FAILURE_REPORT.md`, and this file from the fresh report.
- Do not claim customer interviews or pilot results until `docs/DISCOVERY_LOG.md` records them.
