# ADR 0003 — Free model pool with an offline parser fallback

- Status: accepted
- Date: 2026-12-17

## Context

The project must run at zero marginal cost. The local FreeLLMAPI server exposes an OpenAI-compatible `/chat/completions` endpoint backed by free models. Pinned free models rate-limit quickly, and some routed models occasionally return malformed JSON or take longer than a normal request.

A demo that dies when a free key pauses is not useful, and an eval that hides model failures behind a fallback is not honest.

## Decision

- Use the OpenAI-compatible HTTP API rather than a provider SDK, configured by `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`.
- In the upload pipeline, try the configured model first, then the `auto` route when the configured model is not already `auto`, then the deterministic offline parser if `LLM_FALLBACK_TO_HEURISTIC=true`.
- Record the actual returned model in `extractor.model` so the UI and operations view show what answered.
- On invalid JSON, try one repair with the bad output, then one fresh generation. On timeout or HTTP failure, move to the next candidate.
- Set the per-call timeout to 60 seconds so a slow routed model can finish, and expose `LLM_TIMEOUT_SECONDS` for tuning.
- In the eval runner, set `llm_fallback_to_heuristic=False` so model failures count as failures. The offline parser is evaluated separately as its own baseline.

## Consequences

- The demo keeps working when free keys are exhausted, with a visible "offline parser" model label and a note.
- Latency is variable on the free pool and is reported as average and p95 in evals.
- The offline parser handles the synthetic layouts and common label variants, but it is not a production parser for arbitrary rate confirmations.
- Swapping to a paid or self-hosted model requires no code change, only environment variables.
