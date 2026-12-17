# ADR 0001 — Workflow pack plus deterministic checks

- Status: accepted
- Date: 2026-12-17

## Context

Freight rate confirmations are semi-structured PDFs. The data that matters is mostly money, dates, carrier identity, and load numbers. A language model is useful for reading labels and messy layouts, but it is the wrong component to decide whether linehaul + fuel + accessorials equals the printed total or whether the carrier matches the TMS load record. Those decisions need to be repeatable, explainable, and testable.

The project also needs to show how an FDE would package a vertical workflow instead of building a one-off prompt.

## Decision

Keep the workflow in `backend/app/workflows/freight_rate_confirmation/` with explicit files for schema, prompt, extractor, and rules.

- The schema owns 24 canonical fields, their types, required/optional status, and 9 critical fields.
- The prompt asks the model to extract only, never calculate or correct values, and to return page quotes.
- The extractor normalizes values and records the actual model that answered.
- `rules.py` owns every calculation and comparison. It emits typed flags with a code, severity, field, expected value, actual value, and source.
- The eval harness scores fields and deterministic flags separately.

## Consequences

- Money math and load-record comparisons have unit tests and do not depend on model mood.
- The model can be swapped without rewriting business rules.
- Some failures still come from bad extraction, so the extractor records confidence and the rules add `MISSING_FIELD` and `LOW_CONFIDENCE` flags.
- The rule pack is versioned as `fr-ratecon-v1`; adding a rule requires updating the dataset and eval report.
