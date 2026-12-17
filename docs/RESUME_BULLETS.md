# Resume bullets — Relay

Use the version that fits the resume space. Numbers come from the checked-in eval reports and the local demo run. See `evals/report-offline.json` and `evals/report-auto-run1.json`.

## Primary bullets

- Built **Relay**, a full-stack freight rate-confirmation workbench (**Next.js 15, React 19, FastAPI, SQLAlchemy 2, PostgreSQL 17**) that reads 24 fields from signed PDFs with a free LLM pool, checks 7 rule families with deterministic code, and routes exceptions to a human review queue before an idempotent TMS export.
- Designed a **workflow-pack architecture** that separates LLM extraction from business rules: 11 typed validation flags, page-level source quotes, prompt-injection detection, and a deterministic offline parser fallback that keeps intake working when free model keys are rate-limited.
- Built a **40-case eval harness** (24 dev / 16 holdout) with field accuracy, critical-field recall, flag precision/recall, decision accuracy, clean pass rate, latency, and failure slices; persisted runs feed an in-product Eval lab. Offline baseline: 0.981 field accuracy; live free-pool `auto` (healthy pool): 0.900 field accuracy, 0.871 flag recall, 0.871 flag precision, 1.000 clean pass rate, 4/40 extraction failures, 12.2s average latency.
- Implemented a **human approval gate and idempotent export** with transactionally written audit events, unique `document_id` / `idempotency_key` constraints, read-only approved records, and a closed-loop `TMS-{load_number}` reference.
- Shipped an **operator-focused UI** (intake ledger, side-by-side PDF review, exception cards with expected vs actual values, run timeline, eval lab, operations ledger), including a server-rendered PDF preview with PyMuPDF after the embedded viewer rendered blank.
- **Validated delivery:** 56 backend tests across rules, extraction, API, and evals; frontend lint and production build pass; end-to-end browser flow verified through edit → save → re-check → approve → TMS sync and live sample upload.

## Shorter two-line version

- Built **Relay**, a Next.js + FastAPI + Postgres freight rate-confirmation workbench that extracts 24 fields with a free LLM pool, verifies math and TMS load records with deterministic rules, and gates a human-approved idempotent export; 56 backend tests and frontend build pass.
- Built a 40-case eval harness with persisted runs and failure slices; offline baseline 0.981 field accuracy / 0.806 flag recall; live free-pool `auto` 0.900 field accuracy / 0.871 flag recall / 1.000 clean pass rate (4/40 extraction failures).

## Project entry for a portfolio site

**Relay — Freight rate-confirmation intake, checked before it hits the TMS**
Next.js 15 · React 19 · FastAPI · SQLAlchemy 2 · PostgreSQL 17 · free LLM pool

Signed rate confirmations are messy PDFs with money math and a TMS load record behind them. Relay extracts 24 fields with a free model pool (with an offline parser fallback), checks 7 rule families in deterministic code, sends only exceptions to a human review workbench, and writes one idempotent export after approval. A 40-case eval harness tracks field accuracy, flag precision/recall, clean pass rate, failures, and latency in an in-product Eval lab.

- Case study: `docs/CASE_STUDY.md`
- Demo script: `docs/DEMO_SCRIPT.md`
- Eval reports: `evals/report-offline.json`, `evals/report-auto-run1.json`, `evals/report-auto.json`

## Metrics to refresh before sending

- Re-run `pytest -q` and update the test count if tests change.
- Re-run the live eval with `--import-db` if the free pool has changed; update the exact numbers in `README.md`, `CASE_STUDY.md`, `FAILURE_REPORT.md`, and this file from the fresh report.
- Do not claim customer interviews or pilot results until `docs/DISCOVERY_LOG.md` records them.
