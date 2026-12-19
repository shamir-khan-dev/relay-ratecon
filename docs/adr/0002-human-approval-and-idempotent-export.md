# ADR 0002 — Human approval gate and idempotent TMS export

- Status: accepted
- Date: 2026-12-17

## Context

A model read can be wrong even when the JSON is valid. In freight billing, a wrong total or carrier can cause a payment dispute. The demo also needs to show a safe write path to a system of record, without pretending to integrate with a real TMS.

## Decision

- Any flag moves a document to `needs_review`.
- Blocking flags prevent approval; warnings do not.
- Only a human action (`POST /api/documents/{id}/approve`) can approve a document.
- Approval re-runs validation, writes an audit event, creates one `Export` row in the same transaction, and marks the document `approved` and read-only.
- The export adapter is fake: it writes a deterministic payload and a reference such as `TMS-RC-1043`.
- Duplicate exports are prevented twice: `exports.document_id` is unique, and `exports.idempotency_key` is unique with value `export:{document_id}`.
- Repeated approval attempts on an approved document are idempotent and return `200` with the existing `Export` record; `PATCH` or `reprocess` on an approved document returns `409`.

## Consequences

- The UI can show a closed loop: approved, TMS reference, reviewer, edit count, and timeline.
- The fake adapter is a seam. Replacing it with a real TMS means implementing the same idempotency contract around the external call.
- Because approval is one transaction locally, the demo does not cover distributed failure between approval and a remote TMS. A real integration needs an outbox and retry worker.
