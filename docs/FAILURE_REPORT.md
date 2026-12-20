# Failure report — live free-pool evals

## Summary

The live eval runs the 40-case dataset with `--provider freellmapi` and the offline parser fallback disabled, so model failures count as failures. FreeLLMAPI fronts free models with tight provider quotas. Results depend heavily on whether the pool is healthy when the run starts.

Two `auto` runs told different stories. A later run of the production configuration (pinned primary model, healthy pool) passed all 40 cases:

| Run | Report | Failed cases | Field accuracy | Flag precision / recall | Clean pass | Avg latency | p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Run 1 — `auto`, healthy pool | `evals/report-auto-run1.json` | 4 / 40 | 0.900 | 0.871 / 0.871 | 1.000 | 12.2 s | 45.5 s |
| Run 2 — `auto`, pool rate-limited | `evals/report-auto.json` | 20 / 40 | 0.500 | 0.387 / 0.387 | 0.889 | 47.2 s | 88.1 s |
| Run 3 — pinned `gemini-3.5-flash-lite`, healthy pool (production config) | `evals/report-live.json` | 0 / 40 | 1.000 | 1.000 / 1.000 | 1.000 | 4.9 s | 5.9 s |

Run 1 was taken while the pool was healthy. On the 36 cases that extracted, deterministic rule scoring was perfect: all 9 clean cases passed, and flag precision and recall were 100% on those cases. Run 2 happened after repeated eval, probe, and seed calls had exhausted several free keys. It is the more important failure signal because it shows what happens when `auto` is used as the primary path.

Run 3 (`evals/report-live.json`, 2026-12-20) is the fresh production-config run: pinned primary `gemini-3.5-flash-lite` with `auto` only as a fallback and the offline fallback disabled for scoring. It passed all 40 cases with no failures. Treat it as one sample on synthetic data: free-pool health still varies by time of day.

## Run 1 failures

| Case | Scenario | Failure | Detail |
| --- | --- | --- | --- |
| `fr-015` | Rate mismatch on load record | Extraction failed | `Free model call failed (ReadTimeout).` |
| `fr-018` | Rate mismatch on short-haul load | Extraction failed | `Model returned invalid JSON after one repair attempt.` |
| `fr-025` | Carrier mismatch: Harbor Haulers | Extraction failed | `Model returned invalid JSON after one repair attempt.` |
| `fr-030` | Missing weight | Extraction failed | `Model returned invalid JSON after one repair attempt.` |

All four failed at extraction, before validation. I replayed the four cases with fresh `auto` calls. All four returned complete 24-key JSON objects from `gemini-flash-lite-latest` or `gemini-robotics-er-2-preview`, and the parser accepted them. The failure was transient model output, not a field mapping bug.

## Fixes made after Run 1

- **Fresh retry after repair.** The extractor tries: original call → repair with the bad output → fresh generation. If all three fail, the error is `Model returned invalid JSON after repair and retry.`
- **Tolerant parser.** `parse_extraction_json` retries a candidate after removing trailing commas before closing braces/brackets.
- **Longer timeout.** `LLM_TIMEOUT_SECONDS` default and local `.env` are now 60s (was 45s).
- **Tests added.** Unit tests cover a repair failure followed by a successful fresh retry, and trailing-comma JSON.
- **Fallback contract unchanged.** The upload pipeline keeps the offline parser fallback for availability; eval runs keep `llm_fallback_to_heuristic=False` so model failures stay visible.

## Run 2 — what happened on the degraded pool

Run 2 used the retry fixes above and `--model auto --concurrency 3`. It produced 20 failed cases:

- Metrics: field accuracy 0.500, critical-field recall 0.500, flag precision 0.387, flag recall 0.387, decision accuracy 0.500, clean pass rate 0.889, average latency 47.2s, p95 88.1s, total tokens 87,597.
- The report stores the first 12 failures: 9 `Model returned invalid JSON after repair and retry.` and 3 `Free model call failed (ReadTimeout).`
- A probe of individual models at the same time showed `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, and `gemini-flash-lite` returning valid 24-key JSON in 3–7s, while `gpt-oss-20b` returned 429 and `auto` timed out at 20s. The free pool was partially healthy; the `auto` router was choosing slow or exhausted routes.

### Root causes

1. **`auto` is not a stable primary.** It routes each request independently across free providers. Once several keys hit provider limits, it keeps selecting slow or rate-limited routes, and requests queue behind them.
2. **Retries amplify pressure.** Up to three calls per case made the rate-limited window worse. Retries help transient malformed output but cannot fix a pool with no healthy route.
3. **Tight free quotas.** Repeated seed, probe, and eval calls consumed the same free keys. The project's zero-cost constraint means there is no paid overflow route.
4. **No per-case progress or wall-clock cap.** The runner reports only at the end, so a degraded run is hard to distinguish from a slow run until it finishes.

### What changed in the production configuration

- **Use the pinned primary as the production model.** `LLM_MODEL=gemini-3.5-flash-lite`; the extractor tries the primary first and uses `auto` only as a fallback. `auto` is no longer the default path.
- **Keep the offline parser fallback for uploads.** A paused key cannot block intake; the document records `offline-parser` when the fallback answers.
- **Keep eval honest.** Eval runs still disable the offline parser fallback and store the process exit and report files.
- **Keep the primary path testable.** `docs/RUNBOOK.md` has separate commands for the pinned-primary run (`evals/report-live.json`) and the `auto` stress run. `evals/report-live.json` is the fresh healthy-pool production-config run used for the headline live figures in `README.md` and `docs/CASE_STUDY.md`; `evals/report-auto-run1.json` and `evals/report-auto.json` are kept as comparison and failure evidence.

## Residual risks

- **Free-pool variability.** Any eval on free keys can differ by time of day. Reports store run timestamps, notes, failures, and the actual model recorded per document; treat a single live run as a sample, not a guarantee.
- **Latency tail.** Even a healthy route can take 30–45s under load. The UI polls while a document is processing, and the upload path falls back when a call fails; a production pilot should use a pinned model with a capacity plan.
- **Synthetic data.** The dataset is generated from the rule spec. It proves the pipeline and regression behavior, not accuracy on real carrier layouts. Real, consented, de-identified rate confirmations are required before making production accuracy claims.
- **Repair cost.** A malformed first response can cost up to three calls. In production, track retry rate and send systematically malformed layouts to a stronger model or an OCR path.
- **No OCR.** Scanned PDFs fail at text extraction by design. Real freight paperwork includes scans, so OCR is the next input-layer investment.
- **FreeLLMAPI availability.** If the local server is down, uploads fall back to the offline parser, but live evals fail until the server is back. A preflight `/v1/models` check before evals would make this explicit.
