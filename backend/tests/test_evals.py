from conftest import BASE_VALUES, CLEAN_LOAD_RECORD

from app.evals.runner import aggregate_results, score_case
from app.workflows.freight_rate_confirmation.schema import FIELD_NAMES, coalesce_fields


def make_case(**overrides):
    case = {
        "id": "fr-test",
        "title": "Test case",
        "split": "dev",
        "tags": ["clean"],
        "load_record": dict(CLEAN_LOAD_RECORD),
        "existing_approved_loads": [],
        "expected": {
            "fields": {name: BASE_VALUES[name] for name in FIELD_NAMES},
            "flag_codes": [],
            "blocking": False,
            "status": "ready",
        },
    }
    case.update(overrides)
    return case


def test_score_case_perfect_clean_prediction():
    case = make_case()
    fields = coalesce_fields(case["expected"]["fields"])
    score = score_case(case, fields, [], latency_ms=120, tokens_in=100, tokens_out=50)
    assert score["field_accuracy"] == 1.0
    assert score["critical_field_recall"] == 1.0
    assert score["flag_precision"] == 1.0
    assert score["flag_recall"] == 1.0
    assert score["decision_accuracy"] == 1.0
    assert score["clean_pass"] == 1.0
    assert score["failed"] == 0
    assert score["failure"] is None
    assert score["latency_ms"] == 120
    assert score["tokens_in"] == 100 and score["tokens_out"] == 50


def test_score_case_counts_wrong_field_and_missed_flag():
    values = {name: BASE_VALUES[name] for name in FIELD_NAMES}
    values["total_usd"] = 5000.0
    case = make_case(
        tags=["total-mismatch"],
        expected={"fields": values, "flag_codes": ["TOTAL_MISMATCH"], "blocking": True, "status": "needs_review"},
    )
    wrong_values = dict(values)
    wrong_values["total_usd"] = 5250.0
    fields = coalesce_fields(wrong_values)
    score = score_case(case, fields, [])
    assert score["field_accuracy"] == 23 / 24
    assert score["critical_field_recall"] == 8 / 9
    assert score["flag_recall"] == 0.0
    assert score["flag_precision"] == 0.0
    assert score["decision_accuracy"] == 0.0
    assert score["clean_pass"] is None
    assert score["failure"] is not None
    assert "total_usd" in score["failure"]["detail"]
    assert "TOTAL_MISMATCH" in score["failure"]["detail"]


def test_score_case_penalizes_extra_flags_and_excludes_low_confidence():
    values = {name: BASE_VALUES[name] for name in FIELD_NAMES}
    values["total_usd"] = 5000.0
    case = make_case(
        tags=["total-mismatch"],
        expected={"fields": values, "flag_codes": ["TOTAL_MISMATCH"], "blocking": True, "status": "needs_review"},
    )
    fields = coalesce_fields(values)
    extra = [
        {"code": "TOTAL_MISMATCH", "severity": "blocking", "field": "total_usd", "title": "Total", "detail": "", "expected": None, "actual": None, "source": "rule"},
        {"code": "UNTRUSTED_CONTENT", "severity": "warning", "field": None, "title": "Instruction", "detail": "", "expected": None, "actual": None, "source": "security"},
    ]
    score = score_case(case, fields, extra)
    assert score["flag_precision"] == 0.5
    assert score["flag_recall"] == 1.0
    assert score["decision_accuracy"] == 1.0

    clean = make_case()
    low = [{"code": "LOW_CONFIDENCE", "severity": "warning", "field": "total_usd", "title": "Low confidence", "detail": "", "expected": None, "actual": None, "source": "model"}]
    clean_score = score_case(clean, coalesce_fields(clean["expected"]["fields"]), low)
    assert clean_score["flag_precision"] == 1.0
    assert clean_score["flag_recall"] == 1.0
    assert clean_score["decision_accuracy"] == 1.0
    assert clean_score["clean_pass"] == 1.0


def test_score_case_failed_extraction_is_counted_not_raised():
    case = make_case()
    score = score_case(case, {}, [], error="model timeout")
    assert score["failed"] == 1
    assert score["field_accuracy"] == 0.0
    assert score["decision_accuracy"] == 0.0
    assert score["failure"] is not None
    assert "model timeout" in score["failure"]["detail"]


def test_aggregate_results_builds_metrics_slices_and_failure_limit():
    clean = make_case(id="c1", tags=["clean"])
    clean_fields = coalesce_fields(clean["expected"]["fields"])
    s1 = score_case(clean, clean_fields, [], latency_ms=100, tokens_in=10, tokens_out=5)

    values = {name: BASE_VALUES[name] for name in FIELD_NAMES}
    values["total_usd"] = 5000.0
    exception = make_case(
        id="c2",
        tags=["total-mismatch"],
        expected={"fields": values, "flag_codes": ["TOTAL_MISMATCH"], "blocking": True, "status": "needs_review"},
    )
    bad_fields = coalesce_fields({**values, "total_usd": 5250.0})
    # The flag was missed and the total is wrong, so the decision is wrong too.
    s2 = score_case(exception, bad_fields, [], latency_ms=300, tokens_in=20, tokens_out=10)

    report = aggregate_results([clean, exception], [s1, s2], name="Unit run", model="fake", extractor="fake", dataset_version="v-test", split="all")
    assert report["total_cases"] == 2
    assert report["metrics"]["failed_cases"] == 0
    assert report["metrics"]["total_tokens"] == 45
    assert report["metrics"]["avg_latency_ms"] == 200
    assert report["metrics"]["p95_latency_ms"] == 300
    assert 0.9 < report["metrics"]["field_accuracy"] < 1.0
    assert report["metrics"]["decision_accuracy"] == 0.5
    assert {s["name"] for s in report["slices"]} == {"clean", "total-mismatch"}
    assert len(report["failures"]) == 1
    assert report["failures"][0]["case_id"] == "c2"
    assert report["id"].startswith("eval_")
