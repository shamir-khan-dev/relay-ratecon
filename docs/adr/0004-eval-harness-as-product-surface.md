# ADR 0004 — Evals as a product surface

- Status: accepted
- Date: 2026-12-17

## Context

The FDE role is measured by eval-driven feedback that changes product and model roadmaps. A one-off notebook or a hand-written accuracy claim would not show that loop. The project needs a fixed dataset, a repeatable runner, persisted runs, and a UI where an operations lead and an engineer can inspect the same result.

## Decision

- Keep a synthetic dataset of 40 cases in `evals/dataset.jsonl` with 24 dev and 16 holdout cases, generated deterministically by `evals/generate_dataset.py`.
- Every case includes the source text, expected 24 fields, load record, existing approved loads, expected deterministic flag codes, and tags.
- `backend/app/evals/runner.py` scores fields, critical-field recall, flag precision and recall, decision accuracy, clean pass rate, latency, token use, and failures. It groups results into slices by tag.
- Persist runs in `eval_runs` with `--import-db` and render the latest run, run history, failures, and slices on `/evals`.
- Keep deterministic rule flags separate from `LOW_CONFIDENCE`, which depends on model confidence.
- Report both the offline parser baseline and the live free-pool run; never overwrite one with the other.

## Consequences

- A model or prompt change can be compared on a fixed set in one command.
- The dataset is synthetic and built from the same rule spec, so it is a regression suite, not proof of real-world accuracy.
- The next eval iteration needs real, consented, de-identified rate confirmations and labels from freight ops staff.
- Free-pool routing means the live run is not a single-model benchmark; the report notes that per-case routed models vary.
