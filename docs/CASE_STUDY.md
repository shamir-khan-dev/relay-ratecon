# Relay — case study

## One-line summary

Relay turns signed freight rate confirmations into checked, human-approved records and one idempotent TMS export. A free LLM reads the document; deterministic code checks the money and the load record; a person makes the call.

## Why this problem

Forward Deployed Engineers own ambiguous customer deployments from discovery to production. The best portfolio proof is not another chat app; it is a workflow with messy inputs, real money, a system of record, and a human who has to trust the result.

Freight rate confirmations fit that bar:

- **Messy input.** Carrier rate cons arrive as PDFs with different layouts, labels, date formats, and money formats.
- **Real money math.** Linehaul, fuel, and accessorials must add up to the printed total. A $250 difference matters.
- **A system of record.** The total, carrier, equipment, and pickup date must agree with the TMS load record.
- **Safety and trust.** A person needs to see the source quote, the discrepancy, and the expected value before approving.
- **A measurable loop.** Extraction accuracy, flag precision/recall, clean pass rate, and reviewer edits can all be tracked.

All companies, people, loads, and PDFs in this project are synthetic. No real customer data was used.

## Scope

I chose a narrow v1 with a complete loop:

1. Demo login into a workspace.
2. Upload a rate-confirmation PDF or use a sample.
3. Extract 24 fields with page quotes using a free model pool.
4. Run deterministic rules against the math, dates, load record, duplicates, and prompt-injection patterns.
5. Review the source PDF next to the extracted fields and flags.
6. Edit and save to re-run the checks; approve only when blocking flags are clear.
7. Write one idempotent export to a fake TMS and record the audit trail.
8. Measure the workflow with a fixed 40-case eval set and show the latest run in the product.

Explicit non-goals for v1: real TMS integration, real email intake, OCR for scanned PDFs, multi-page preview paging, production auth, billing, signup, and multi-agent chat.

## Constraints

- **Zero paid services.** Models run through a local FreeLLMAPI server with free models. The app also works fully offline with a deterministic parser.
- **Free models are unreliable.** Pinned models rate-limit quickly; the `auto` router may pick different free models per request; malformed JSON and timeouts happen.
- **Local-first deployment.** Next.js + FastAPI + Postgres 17, with portable local Postgres and SQLite for the test suite.
- **Small dependency set.** No component library, no state manager, no provider SDK, no auth SaaS.
- **FDE signal over feature count.** Every feature should support the story: read, check, review, approve, export, measure.

## Architecture

```mermaid
flowchart TD
    UI[Next.js App Router] -->|relative /api calls| API[FastAPI]
    API --> DB[(Postgres)]
    API --> BG[Background processing]
    BG --> PDF[PDF text + page markers]
    PDF --> EXT[Extractor]
    EXT --> POOL[FreeLLMAPI: configured model -> auto]
    POOL -->|valid JSON| NORM[Schema normalization]
    POOL -->|failure / timeout| FALL[Offline parser]
    NORM --> RULES[Deterministic rule pack]
    FALL --> RULES
    RULES --> DOC[Document: ready / needs_review / failed]
    DOC --> UI
    UI -->|edit + save| API
    UI -->|approve| API
    API -->|re-validate + export once| TMS[Fake TMS adapter + audit log]
    EVAL[40-case dataset + runner] --> RUN[(EvalRun)]
    RUN --> UI
```

### Backend

- `backend/app/main.py` — FastAPI app, auth guard, document upload/detail/patch/approve/reprocess/file/preview, dashboard, evals, operations.
- `backend/app/services.py` — document pipeline, patching, approval, idempotent export, audit events, payload builders.
- `backend/app/models.py` — workspace-scoped SQLAlchemy models: `Workspace`, `User`, `LoadRecord`, `Document`, `Export`, `AuditEvent`, `EvalRun`, `Job`.
- `backend/app/workflows/freight_rate_confirmation/` — the packaged workflow: schema, prompt, extractor, rules.
- `backend/app/evals/runner.py` — scoring, slices, CLI, database import.

### Workflow details

- **24 fields in 3 groups**: Parties & load (6), Shipment (13), Rate & terms (5). Nine are critical.
- **Schema normalization**: MC numbers become digits only, money and weight become numbers, dates become ISO, states become 2-letter uppercase, times become 24-hour.
- **Prompt**: the model extracts only, never calculates or corrects values, returns page quotes, and sees the document inside `<document>` tags as untrusted data.
- **Extraction resilience**: a configured model call, then a repair with the bad output, then a fresh generation; on HTTP/timeout failure the next candidate (`auto`) is tried; then the offline parser if fallback is enabled. The actual model that answered is stored per document.
- **Rule pack (`fr-ratecon-v1`)**: 11 codes across 7 families. Deterministic checks throw typed flags with expected/actual values; no LLM decides the math.
- **Approval**: re-runs validation, rejects blocking flags with 409, writes an audit event and one export in the same transaction, and returns the read-only approved document.
- **Export idempotency**: `exports.document_id` is unique, `exports.idempotency_key` is unique (`export:{doc_id}`), and the TMS reference is `TMS-{load_number}`.

### Frontend

- **Editorial operations desk** in warm paper, ink, rust, and deep green. Local fonts: Newsreader, Instrument Sans, JetBrains Mono. No generic dashboard cards, neon, gradients, or purple.
- **`/login`** — demo workspace entry with a specimen rate con.
- **`/`** — intake desk: headline counts, needs-review / ready / approved / median-touch stats, status tabs, search, polling, and an upload modal with two samples.
- **`/documents/[id]`** — original PDF preview, load-record snapshot, flag cards with expected vs actual, grouped field editor with confidence and source quotes, sticky reviewer action bar, closed-loop success state, and run timeline.
- **`/evals`** — latest run metrics, failure review, slices, and run history.
- **`/operations`** — routing policy, queue counts, model usage, TMS exports, and audit event stream.

### PDF preview fix

The first review screen used an `<iframe>` for the PDF, which rendered as a dark blank panel in the embedded Chromium preview. I added `GET /api/documents/{id}/preview.png` using PyMuPDF to render the first page at 1.6× and cache it next to the stored PDF. The workbench now shows a reliable page image and keeps the "Open PDF" link for the full file.

## Data pack

- `samples/` contains 9 synthetic PDFs and `samples/manifest.json` with matching TMS load records.
- `samples/generate_samples.py` builds the PDFs deterministically with ReportLab; `frontend/public/samples/` has the two upload samples.
- The demo seed creates Northline Freight, Dana Okafor, 9 load records, and 7 processed documents: 2 approved, 1 ready, 4 needing review. The seed can call the free model pool or run deterministically with `--offline`; in the earlier live seed, RC-1041 used the offline parser fallback after a rate-limited model call.

## Eval design

- **40 cases**, 24 dev / 16 holdout, generated by `evals/generate_dataset.py`.
- **Coverage**: clean, format variation (dates, money, MC prefixes, labels, missing optional fields), total mismatch, rate/equipment/carrier/pickup-date mismatch, missing fields, date order, duplicate load, missing load record, prompt injection, and multi-flag cases.
- **Scoring**: field accuracy over all 24 fields, critical-field recall over 9 fields, flag precision and recall over deterministic flags (`LOW_CONFIDENCE` excluded), decision accuracy (`ready` vs `needs_review`), clean pass rate, latency, token use, and failed cases.
- **Slices**: computed from case tags so regressions can be located by failure type.
- **Runner honesty**: live runs disable the offline fallback, so a model failure is a failed case, not a hidden pass. The offline parser runs as its own baseline.

## Results

| Metric | Offline parser baseline | Live free primary (production config) | Live free-pool (`auto`, earlier healthy pool) |
| --- | ---: | ---: | ---: |
| Field accuracy | 0.981 | 1.000 | 0.900 |
| Critical-field recall | 0.961 | 1.000 | 0.900 |
| Flag precision | 0.671 | 1.000 | 0.871 |
| Flag recall | 0.806 | 1.000 | 0.871 |
| Decision accuracy | 0.900 | 1.000 | 0.900 |
| Clean pass rate | 0.556 | 1.000 | 1.000 |
| Failed cases | 0 / 40 | 0 / 40 | 4 / 40 |
| Avg latency | offline | 4.9 s | 12.2 s |
| p95 latency | offline | 5.9 s | 45.5 s |

The fresh live run (`evals/report-live.json`, 2026-12-20) uses the production configuration: pinned primary `gemini-3.5-flash-lite` with `auto` only as a fallback and the offline fallback disabled for scoring. It passed all 40 cases with every metric at 1.000, 0 failures, 4.9s average and 5.9s p95 latency. It is one sample on a synthetic dataset built from the rule spec, not proof of real-world accuracy.

An earlier free-pool `auto` run (`evals/report-auto-run1.json`) while the pool was healthy had 4 extraction failures and 12.2s average latency. A later `auto` stress run (`evals/report-auto.json`) during a rate-limited window failed 20 of 40 cases and averaged 47.2s, which is why the production setting is the pinned primary free model with `auto` only as a fallback. That failure mode, the retry and timeout changes, and the residual risk are documented in `docs/FAILURE_REPORT.md`.

The offline run shows why deterministic rules alone are not enough: the parser gets most fields right but produces weak clean pass rate and flag precision. The live run shows the model path's field accuracy and clean pass rate, with failures and latency exposed rather than hidden.

## Failure analysis summary

The first live eval run finished with 4 failed cases out of 40: one `ReadTimeout` and three invalid-JSON responses after one repair attempt. A follow-up probe on the same four cases parsed cleanly on fresh calls, which pointed to transient free-pool behavior rather than a schema bug. Fixes:

1. Added a fresh-generation retry after the repair attempt fails.
2. Added a tolerant parser pass that removes trailing commas before closing braces/brackets.
3. Increased the per-call timeout from 45s to 60s.
4. Kept the offline parser fallback enabled in the upload pipeline, while eval runs keep fallback disabled.

Full details, including the second live run, are in `docs/FAILURE_REPORT.md`.

## What I would do next

1. **Talk to freight ops people.** The LinkedIn discovery post is live (`docs/DISCOVERY_LOG.md`). Five interviews with dispatchers, carrier billing staff, and brokerage ops leads would validate which fields and flags matter and what a review screen must show to earn trust.
2. **Replace synthetic evals with real data.** Collect consented, de-identified rate confirmations, label them with an operator, and report per-layout slices. Track reviewer edits per approval as a production quality signal.
3. **Add OCR for scanned PDFs.** Many real rate cons are scans or phone photos. A text-layer check already fails cleanly, so OCR can slot in before extraction.
4. **Make the TMS adapter real.** Put an outbox and retry worker behind the existing idempotency key, and add contract tests against the target TMS API.
5. **Harden deployment.** Real auth, workspace invites, encrypted storage, rate limits, and observability (structured logs, metrics, traces) before any pilot.
6. **Improve the review workbench.** Multi-page preview, field-level diff history, keyboard-first review, and bulk approval for clean documents.

## Mapping to the FDE role

| FDE responsibility | Evidence in Relay |
| --- | --- |
| Own technical delivery from prototype to production-shaped system | Full-stack app with auth, uploads, background processing, review, export, evals, and ops view |
| Build full-stack systems that deliver customer value | Next.js + FastAPI + Postgres workflow with a clear before/after for an operations desk |
| Understand customer needs and guide adoption | Discovery log, 3-minute demo script, operator-focused review screen with source quotes and expected values |
| Scope, sequence, and remove blockers | Explicit v1 non-goals, workflow pack seam, free-pool fallback so the demo never depends on one key |
| Make trade-offs between scope, speed, and quality | Deterministic rules for money, LLM only for reading; single-page preview; fake TMS behind an idempotent contract |
| Codify working patterns into playbooks and building blocks | Versioned workflow pack, runner CLI, ADRs, runbook, data generator, contract |
| Share field feedback that improves models and product | Eval failures, slices, model routing notes, and a failure report with concrete next fixes |
| Communicate clearly and stay calm under pressure | Failure report and retry/fallback design; no hidden failures in eval scoring |

## Links

- Live demo: `http://127.0.0.1:3000/login` when the local servers are running.
- Discovery post: `https://www.linkedin.com/feed/update/urn:li:share:7539227046246334464/`
- Eval reports: `evals/report-offline.json`, `evals/report-live.json`, `evals/report-auto-run1.json`, `evals/report-auto.json`
- Runbook: `docs/RUNBOOK.md`
- Demo script: `docs/DEMO_SCRIPT.md`
- Failure report: `docs/FAILURE_REPORT.md`
- Resume bullets: `docs/RESUME_BULLETS.md`
- ADRs: `docs/adr/`
