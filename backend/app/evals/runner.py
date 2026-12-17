"""Eval runner for the freight rate-confirmation workflow.

Usage (from backend/):
  ../.venv/Scripts/python -m app.evals.runner --dataset ../evals/dataset.jsonl \
      --provider heuristic --model offline-parser --name "Offline parser baseline" --import-db

  ../.venv/Scripts/python -m app.evals.runner --dataset ../evals/dataset.jsonl \
      --provider freellmapi --model gemini-3.5-flash-lite --limit 40 --concurrency 4 \
      --name "Free model check" --import-db
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.db import init_db, iso_z, make_engine, make_session_factory, utcnow
from app.services import ensure_demo_workspace, persist_eval_run
from app.workflows.freight_rate_confirmation.extractor import (
    ExtractionError,
    extract_fields,
    heuristic_extract,
)
from app.workflows.freight_rate_confirmation.rules import ValidationContext, validate_fields
from app.workflows.freight_rate_confirmation.schema import (
    CRITICAL_FIELDS,
    FIELD_NAMES,
    coalesce_fields,
    field_value,
    normalize_field_value,
)

DEFAULT_DATASET = Path(__file__).resolve().parents[3] / "evals" / "dataset.jsonl"
OFFLINE_PROVIDERS = {"heuristic", "offline", "offline-parser", "offline_parser"}


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def _equal(expected: Any, actual: Any) -> bool:
    if expected is None or actual is None:
        return expected is None and actual is None
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(expected) - float(actual)) < 0.01
    return expected == actual


def _deterministic_codes(flags: list[dict] | None) -> list[str]:
    codes = {flag.get("code") for flag in (flags or []) if flag.get("code")}
    codes.discard("LOW_CONFIDENCE")
    return sorted(codes)


def score_case(
    case: dict,
    fields: dict | None,
    flags: list[dict] | None,
    *,
    latency_ms: int = 0,
    tokens_in: int = 0,
    tokens_out: int = 0,
    error: str | None = None,
) -> dict:
    """Score one case. Missing flag codes and bad fields never raise."""
    expected = case.get("expected") or {}
    expected_fields = expected.get("fields") or {}
    expected_codes = sorted(set(expected.get("flag_codes") or []) - {"LOW_CONFIDENCE"})
    expected_status = expected.get("status") or ("needs_review" if expected_codes or expected.get("blocking") else "ready")
    tags = list(case.get("tags") or [])
    base = {
        "case_id": case.get("id", "unknown"),
        "title": case.get("title", ""),
        "tags": tags,
        "split": case.get("split", "dev"),
        "latency_ms": int(latency_ms),
        "tokens_in": int(tokens_in),
        "tokens_out": int(tokens_out),
        "expected_status": expected_status,
        "expected_codes": expected_codes,
    }

    if error:
        return {
            **base,
            "failed": 1,
            "field_accuracy": 0.0,
            "critical_field_recall": 0.0,
            "flag_precision": 0.0,
            "flag_recall": 0.0,
            "decision_accuracy": 0.0,
            "clean_pass": 0.0 if expected_status == "ready" else None,
            "actual_status": "error",
            "actual_codes": [],
            "failure": {
                "case_id": base["case_id"],
                "title": base["title"],
                "tags": tags,
                "expected": f"{expected_status}; flags={expected_codes or ['none']}",
                "actual": "Extraction failed",
                "detail": f"Extraction error: {error}",
            },
        }

    normalized_fields = coalesce_fields(fields or {})
    wrong_fields: list[tuple[str, Any, Any]] = []
    matches = 0
    for name in FIELD_NAMES:
        expected_value = normalize_field_value(name, expected_fields.get(name))
        actual_value = field_value(normalized_fields, name)
        if _equal(expected_value, actual_value):
            matches += 1
        else:
            wrong_fields.append((name, expected_value, actual_value))

    critical_matches = 0
    for name in CRITICAL_FIELDS:
        expected_value = normalize_field_value(name, expected_fields.get(name))
        actual_value = field_value(normalized_fields, name)
        if _equal(expected_value, actual_value):
            critical_matches += 1

    actual_codes = _deterministic_codes(flags)
    expected_set = set(expected_codes)
    actual_set = set(actual_codes)
    true_positive = len(expected_set & actual_set)
    if not expected_set and not actual_set:
        flag_precision = 1.0
    elif actual_codes:
        flag_precision = true_positive / len(actual_codes)
    else:
        flag_precision = 0.0
    flag_recall = 1.0 if not expected_codes else true_positive / len(expected_codes)

    actual_status = "needs_review" if actual_codes else "ready"
    decision_accuracy = 1.0 if actual_status == expected_status else 0.0
    clean_pass = (1.0 if actual_status == "ready" else 0.0) if expected_status == "ready" else None

    failure = None
    if wrong_fields or expected_set != actual_set or decision_accuracy < 1.0:
        parts: list[str] = []
        if wrong_fields:
            parts.append(
                "fields: "
                + "; ".join(f"{name} expected {expected!r}, got {actual!r}" for name, expected, actual in wrong_fields[:6])
            )
        missing_codes = sorted(expected_set - actual_set)
        extra_codes = sorted(actual_set - expected_set)
        if missing_codes:
            parts.append("missing flags: " + ", ".join(missing_codes))
        if extra_codes:
            parts.append("extra flags: " + ", ".join(extra_codes))
        if decision_accuracy < 1.0:
            parts.append(f"decision: expected {expected_status}, got {actual_status}")
        failure = {
            "case_id": base["case_id"],
            "title": base["title"],
            "tags": tags,
            "expected": f"{expected_status}; flags={expected_codes or ['none']}",
            "actual": f"{actual_status}; flags={actual_codes or ['none']}",
            "detail": " | ".join(parts),
        }

    return {
        **base,
        "failed": 0,
        "field_accuracy": matches / len(FIELD_NAMES),
        "critical_field_recall": critical_matches / len(CRITICAL_FIELDS),
        "flag_precision": flag_precision,
        "flag_recall": flag_recall,
        "decision_accuracy": decision_accuracy,
        "clean_pass": clean_pass,
        "actual_status": actual_status,
        "actual_codes": actual_codes,
        "failure": failure,
    }


def _mean(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return round(sum(present) / len(present), 4)


def bucket_tags(tags: list[str]) -> list[str]:
    """Map free-form case tags to stable eval slices."""
    buckets: set[str] = set()
    for raw in tags or []:
        tag = str(raw).strip().lower().replace("_", "-")
        if "clean" in tag:
            buckets.add("clean")
        if "format" in tag:
            buckets.add("format")
        if "total" in tag and "mismatch" in tag:
            buckets.add("total-mismatch")
        if any(
            word in tag
            for word in (
                "rate-mismatch",
                "equipment-mismatch",
                "carrier-mismatch",
                "pickup-date-mismatch",
                "load-record",
            )
        ):
            buckets.add("load-record")
        if "missing" in tag:
            buckets.add("missing")
        if "date" in tag and "order" in tag:
            buckets.add("date-order")
        if "duplicate" in tag:
            buckets.add("duplicate")
        if any(word in tag for word in ("untrusted", "prompt-injection", "injection")):
            buckets.add("untrusted")
        if "multi" in tag:
            buckets.add("multi-flag")
    return sorted(buckets)


def _group_metrics(cases: list[dict], results: list[dict]) -> dict:
    flag_cases = [result for result in results if result["expected_codes"] or result["actual_codes"]]
    recall_cases = [result for result in results if result["expected_codes"]]
    clean_cases = [result for result in results if result["clean_pass"] is not None]
    return {
        "total": len(results),
        "field_accuracy": _mean([r["field_accuracy"] for r in results]) or 0.0,
        "critical_field_recall": _mean([r["critical_field_recall"] for r in results]) or 0.0,
        "flag_precision": _mean([r["flag_precision"] for r in flag_cases]),
        "flag_recall": _mean([r["flag_recall"] for r in recall_cases]),
        "decision_accuracy": _mean([r["decision_accuracy"] for r in results]) or 0.0,
        "clean_pass_rate": _mean([r["clean_pass"] for r in clean_cases]),
    }


def aggregate_results(
    cases: list[dict],
    results: list[dict],
    *,
    name: str,
    model: str,
    extractor: str,
    dataset_version: str,
    split: str = "all",
    notes: str | None = None,
    run_id: str | None = None,
    created_at: str | None = None,
) -> dict:
    overall = _group_metrics(cases, results)
    latencies = sorted(int(result["latency_ms"]) for result in results)
    avg_latency = int(round(sum(latencies) / len(latencies))) if latencies else 0
    p95_latency = latencies[max(0, math.ceil(0.95 * len(latencies)) - 1)] if latencies else 0
    total_tokens = sum(int(result["tokens_in"]) + int(result["tokens_out"]) for result in results)

    slices: list[dict] = []
    bucket_names = sorted({bucket for case in cases for bucket in bucket_tags(case.get("tags") or [])})
    for bucket in bucket_names:
        bucket_cases = [case for case in cases if bucket in bucket_tags(case.get("tags") or [])]
        bucket_ids = {case.get("id") for case in bucket_cases}
        bucket_results = [result for result in results if result["case_id"] in bucket_ids]
        if not bucket_results:
            continue
        metrics = _group_metrics(bucket_cases, bucket_results)
        slices.append({"name": bucket, **metrics})

    failures = [result["failure"] for result in results if result["failure"]][:12]
    metrics = {
        "field_accuracy": overall["field_accuracy"],
        "critical_field_recall": overall["critical_field_recall"],
        "flag_precision": overall["flag_precision"],
        "flag_recall": overall["flag_recall"],
        "decision_accuracy": overall["decision_accuracy"],
        "clean_pass_rate": overall["clean_pass_rate"],
        "avg_latency_ms": avg_latency,
        "p95_latency_ms": p95_latency,
        "total_tokens": total_tokens,
        "failed_cases": sum(int(result["failed"]) for result in results),
    }
    return {
        "id": run_id or f"eval_{uuid.uuid4().hex[:10]}",
        "name": name,
        "model": model,
        "extractor": extractor,
        "dataset_version": dataset_version,
        "split": split or "all",
        "total_cases": len(cases),
        "created_at": created_at or iso_z(utcnow()),
        "metrics": metrics,
        "slices": slices,
        "failures": failures,
        "notes": notes,
    }


# ---------------------------------------------------------------------------
# Dataset and execution
# ---------------------------------------------------------------------------


def load_dataset(path: Path, split: str | None = None, limit: int | None = None) -> tuple[list[dict], str]:
    cases: list[dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                case = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
            if not isinstance(case, dict) or "id" not in case or "expected" not in case:
                raise ValueError(f"Line {line_number} does not look like an eval case.")
            cases.append(case)
    if split and split != "all":
        cases = [case for case in cases if case.get("split") == split]
    if limit is not None:
        cases = cases[: max(0, limit)]
    version = "unknown"
    meta_path = path.parent / "dataset.meta.json"
    if meta_path.exists():
        try:
            version = json.loads(meta_path.read_text(encoding="utf-8")).get("version") or "unknown"
        except (json.JSONDecodeError, OSError):
            version = "unknown"
    return cases, version


def run_case(case: dict, settings: Settings, provider: str, model: str) -> dict:
    started = time.perf_counter()
    provider = (provider or "heuristic").strip().lower()
    if provider in OFFLINE_PROVIDERS:
        try:
            result = heuristic_extract(case.get("document_text") or "")
            latency_ms = int((time.perf_counter() - started) * 1000)
            context = ValidationContext(
                load_record=case.get("load_record"),
                existing_approved_loads=case.get("existing_approved_loads") or [],
                source_text=case.get("document_text") or "",
            )
            flags = validate_fields(result.fields, context)
            return score_case(
                case,
                result.fields,
                flags,
                latency_ms=latency_ms,
                tokens_in=0,
                tokens_out=0,
            )
        except Exception as exc:  # noqa: BLE001 - one bad case must not stop the run
            latency_ms = int((time.perf_counter() - started) * 1000)
            return score_case(case, {}, [], latency_ms=latency_ms, error=f"{type(exc).__name__}: {exc}")

    eval_settings = settings.model_copy(
        update={
            "llm_provider": provider,
            "llm_model": model,
            "llm_fallback_to_heuristic": False,
        }
    )
    try:
        result = extract_fields(case.get("document_text") or "", eval_settings, allow_fallback=False)
        latency_ms = int((time.perf_counter() - started) * 1000)
        context = ValidationContext(
            load_record=case.get("load_record"),
            existing_approved_loads=case.get("existing_approved_loads") or [],
            source_text=case.get("document_text") or "",
        )
        flags = validate_fields(result.fields, context)
        return score_case(
            case,
            result.fields,
            flags,
            latency_ms=latency_ms,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
        )
    except ExtractionError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return score_case(case, {}, [], latency_ms=latency_ms, error=str(exc))
    except Exception as exc:  # noqa: BLE001
        latency_ms = int((time.perf_counter() - started) * 1000)
        return score_case(case, {}, [], latency_ms=latency_ms, error=f"{type(exc).__name__}: {exc}")


def persist_report(report: dict) -> str:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with factory() as session:
        ensure_demo_workspace(session)
        run = persist_eval_run(session, report)
        session.commit()
        return run.id


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Relay freight rate-confirmation eval set.")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET), help="Path to dataset.jsonl")
    parser.add_argument("--provider", default="heuristic", help="heuristic or freellmapi / OpenAI-compatible provider name")
    parser.add_argument("--model", default="offline-parser", help="Model name (ignored for heuristic mode)")
    parser.add_argument("--name", default=None, help="Human-readable run name")
    parser.add_argument("--split", default=None, help="Optional split filter: dev, holdout")
    parser.add_argument("--limit", type=int, default=None, help="First N cases, deterministically")
    parser.add_argument("--concurrency", type=int, default=4, help="Parallel LLM calls for remote providers")
    parser.add_argument("--import-db", action="store_true", help="Insert the run into the configured database")
    parser.add_argument("--output", default=None, help="Optional path for the JSON report")
    parser.add_argument("--notes", default=None, help="Optional note stored with the run")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"Dataset not found: {dataset_path}", file=sys.stderr)
        return 2
    try:
        cases, version = load_dataset(dataset_path, split=args.split, limit=args.limit)
    except ValueError as exc:
        print(f"Could not load dataset: {exc}", file=sys.stderr)
        return 2
    if not cases:
        print("No cases selected from dataset.", file=sys.stderr)
        return 2

    settings = get_settings()
    provider = args.provider.strip().lower()
    model = args.model
    if provider in OFFLINE_PROVIDERS and args.model == "offline-parser":
        model = args.model

    if provider in OFFLINE_PROVIDERS or args.concurrency <= 1:
        results = [run_case(case, settings, provider, model) for case in cases]
    else:
        workers = max(1, min(args.concurrency, len(cases)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda case: run_case(case, settings, provider, model), cases))

    notes = args.notes
    if args.limit is not None:
        subset = f"Subset: first {len(cases)} case(s) selected deterministically."
        notes = f"{notes} {subset}".strip() if notes else subset
    name = args.name or f"{provider} · {model}"
    report = aggregate_results(
        cases,
        results,
        name=name,
        model=model,
        extractor=provider,
        dataset_version=version,
        split=args.split or "all",
        notes=notes,
    )
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.import_db:
        report["db_id"] = persist_report(report)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
