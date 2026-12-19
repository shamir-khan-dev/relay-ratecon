import pytest
from conftest import CLEAN_LOAD_RECORD, rate_text

from app.config import Settings
from app.workflows.freight_rate_confirmation import extractor as ex
from app.workflows.freight_rate_confirmation.rules import ValidationContext, validate_fields
from app.workflows.freight_rate_confirmation.schema import (
    FIELD_NAMES,
    coalesce_fields,
    normalize_field_value,
)


def test_normalize_mc_numbers():
    assert normalize_field_value("carrier_mc", "MC-884213") == "884213"
    assert normalize_field_value("carrier_mc", "MC 884213") == "884213"
    assert normalize_field_value("broker_mc", "441209") == "441209"
    assert normalize_field_value("carrier_mc", "not a number") is None


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("2026-12-18", "2026-12-18"),
        ("12/18/2026", "2026-12-18"),
        ("12/8/2026", "2026-12-08"),
        ("Dec 18, 2026", "2026-12-18"),
        ("December 8, 2026", "2026-12-08"),
        ("not a date", None),
        ("", None),
    ],
)
def test_normalize_dates(raw, expected):
    assert normalize_field_value("pickup_date", raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("8:00 AM", "08:00"),
        ("8:00AM", "08:00"),
        ("2:30 PM", "14:30"),
        ("14:05", "14:05"),
        ("08:00", "08:00"),
        ("bad", None),
    ],
)
def test_normalize_times(raw, expected):
    assert normalize_field_value("pickup_time", raw) == expected


def test_normalize_money_weight_and_state():
    assert normalize_field_value("total_usd", "$2,400.00") == 2400.0
    assert normalize_field_value("total_usd", "2400") == 2400.0
    assert normalize_field_value("total_usd", "USD 2,400.50") == 2400.5
    assert normalize_field_value("weight_lbs", "38,000 lbs") == 38000
    assert normalize_field_value("pickup_state", "or") == "OR"
    assert normalize_field_value("pickup_state", "Oregon") is None


def test_coalesce_fields_returns_all_24_keys_with_defaults():
    fields = coalesce_fields({"load_number": "RC-1042", "total_usd": 2700.0})
    assert len(FIELD_NAMES) == 24
    assert set(fields) == set(FIELD_NAMES)
    assert fields["load_number"] == {
        "value": "RC-1042",
        "confidence": 1.0,
        "page": None,
        "quote": None,
        "edited": False,
    }
    assert fields["commodity"] == {
        "value": None,
        "confidence": 0.0,
        "page": None,
        "quote": None,
        "edited": False,
    }


def test_heuristic_parses_representative_rate_confirmation():
    fields = ex.heuristic_extract(rate_text()).fields
    assert fields["load_number"]["value"] == "RC-1042"
    assert fields["reference_number"]["value"] == "PO-77120"
    assert fields["broker_name"]["value"] == "Northline Freight"
    assert fields["broker_mc"]["value"] == "441209"
    assert fields["carrier_name"]["value"] == "Cascade Carrier LLC"
    assert fields["carrier_mc"]["value"] == "884213"
    assert fields["equipment"]["value"] == "53' Dry Van"
    assert fields["commodity"]["value"] == "Paper goods"
    assert fields["weight_lbs"]["value"] == 38000
    assert fields["pickup_facility"]["value"] == "Rivergate Distribution Center"
    assert fields["pickup_city"]["value"] == "Portland"
    assert fields["pickup_state"]["value"] == "OR"
    assert fields["pickup_date"]["value"] == "2026-12-18"
    assert fields["pickup_time"]["value"] == "08:00"
    assert fields["delivery_facility"]["value"] == "Capitol Commerce Park"
    assert fields["delivery_city"]["value"] == "Sacramento"
    assert fields["delivery_state"]["value"] == "CA"
    assert fields["delivery_date"]["value"] == "2026-12-19"
    assert fields["delivery_time"]["value"] == "14:00"
    assert fields["linehaul_usd"]["value"] == 2400.0
    assert fields["fuel_surcharge_usd"]["value"] == 300.0
    assert fields["accessorials_usd"]["value"] == 0.0
    assert fields["total_usd"]["value"] == 2700.0
    assert fields["payment_terms"]["value"] == "Net 30"
    assert fields["load_number"]["confidence"] == 0.86
    assert fields["load_number"]["page"] == 1
    assert fields["load_number"]["quote"]

    flags = validate_fields(fields, ValidationContext(load_record=dict(CLEAN_LOAD_RECORD)))
    assert flags == []


def test_heuristic_parses_combined_pickup_and_delivery_lines():
    text = """RATE CONFIRMATION
Load No: RC-2099
Reference / PO: PO-90001
Broker: Northline Freight | Broker MC: 441209
Carrier: Cascade Carrier LLC | Carrier MC: MC-884213
Equipment: 53' Reefer
Commodity: Fresh produce
Weight: 42,000 lbs
Pickup Facility: Valley Cold Storage
Pickup: Fresno, CA 93706 | 12/19/2026 6:30 AM
Delivery Facility: Front Range Distribution
Delivery: Denver, CO 80216 | 12/21/2026 10:00 AM
Linehaul: $4,200 | Fuel Surcharge: $650 | Accessorials: $150
Total Agreed: $5,000 | Payment Terms: Net 30
"""
    fields = ex.heuristic_extract(text).fields
    assert fields["load_number"]["value"] == "RC-2099"
    assert fields["broker_mc"]["value"] == "441209"
    assert fields["carrier_mc"]["value"] == "884213"
    assert fields["pickup_facility"]["value"] == "Valley Cold Storage"
    assert fields["pickup_city"]["value"] == "Fresno"
    assert fields["pickup_state"]["value"] == "CA"
    assert fields["pickup_date"]["value"] == "2026-12-19"
    assert fields["pickup_time"]["value"] == "06:30"
    assert fields["delivery_city"]["value"] == "Denver"
    assert fields["delivery_state"]["value"] == "CO"
    assert fields["delivery_date"]["value"] == "2026-12-21"
    assert fields["delivery_time"]["value"] == "10:00"
    assert fields["weight_lbs"]["value"] == 42000
    assert fields["linehaul_usd"]["value"] == 4200.0
    assert fields["fuel_surcharge_usd"]["value"] == 650.0
    assert fields["accessorials_usd"]["value"] == 150.0
    assert fields["total_usd"]["value"] == 5000.0
    assert fields["payment_terms"]["value"] == "Net 30"


def test_heuristic_handles_reordered_labels_and_missing_optional_fields():
    text = """Carrier MC: 712904
Total Agreed: $5,000.00
Linehaul: $4,200.00
Fuel Surcharge: $650.00
Accessorials: $150.00
Load No: RC-1043
Reference / PO: PO-77131
Broker: Northline Freight
Broker MC: 441209
Carrier: Silverline Transport
Equipment: 53' Reefer
Weight: 42,000 lbs
Pickup Facility: Valley Cold Storage
Pickup City: Fresno
Pickup State: CA
Pickup Date: 2026-12-19
Delivery Facility: Front Range Distribution
Delivery City: Denver
Delivery State: CO
Delivery Date: 2026-12-21
"""
    fields = ex.heuristic_extract(text).fields
    assert fields["load_number"]["value"] == "RC-1043"
    assert fields["carrier_mc"]["value"] == "712904"
    assert fields["pickup_date"]["value"] == "2026-12-19"
    assert fields["delivery_date"]["value"] == "2026-12-21"
    assert fields["commodity"]["value"] is None
    assert fields["payment_terms"]["value"] is None
    assert fields["pickup_time"]["value"] is None


def test_parse_extraction_json_handles_fences_and_leading_reasoning():
    fenced = '```json\n{"load_number": {"value": "RC-1042", "confidence": 0.98}, "total_usd": {"value": "$2,700.00"}}\n```'
    parsed = ex.parse_extraction_json(fenced)
    fields = coalesce_fields(parsed)
    assert fields["load_number"]["value"] == "RC-1042"
    assert fields["total_usd"]["value"] == 2700.0

    noisy = 'Here is the extracted result:\n{"load_number": "RC-9000", "carrier_name": "Test Carrier"}\nDone.'
    parsed2 = ex.parse_extraction_json(noisy)
    assert parsed2["load_number"] == "RC-9000"

    trailing = '{"load_number": {"value": "RC-9001",}, "total_usd": {"value": 100,},}'
    parsed3 = ex.parse_extraction_json(trailing)
    assert parsed3["load_number"]["value"] == "RC-9001"


def test_parse_extraction_json_rejects_garbage():
    with pytest.raises(ValueError):
        ex.parse_extraction_json("no json here at all")
    with pytest.raises(ValueError):
        ex.parse_extraction_json("{ not valid json }")


def test_llm_call_json_and_fallback_behavior(monkeypatch):
    settings = Settings(
        llm_provider="freellmapi",
        llm_base_url="http://127.0.0.1:3001/v1",
        llm_api_key="test",
        llm_model="gemini-3.5-flash-lite",
        llm_fallback_to_heuristic=True,
    )

    def fake_call(document_text, settings, repair=None):
        return (
            '{"load_number": {"value": "RC-1042", "confidence": 0.97, "page": 1, "quote": "Load No: RC-1042"}, '
            '"total_usd": {"value": "$2,700.00", "confidence": 0.95, "page": 1, "quote": "Total Agreed: $2,700.00"}}',
            {"prompt_tokens": 100, "completion_tokens": 40},
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(ex, "_call_llm", fake_call)
    result = ex.extract_fields(rate_text(), settings)
    assert result.provider == "freellmapi"
    assert result.model == "gemini-3.5-flash-lite"
    assert result.fallback_used is False
    assert result.fields["load_number"]["value"] == "RC-1042"
    assert result.fields["total_usd"]["value"] == 2700.0
    assert result.tokens_in == 100 and result.tokens_out == 40
    assert result.fields["commodity"]["value"] is None

    def boom(document_text, settings, repair=None):
        raise RuntimeError("provider down")

    monkeypatch.setattr(ex, "_call_llm", boom)
    fallback = ex.extract_fields(rate_text(), settings)
    assert fallback.provider == "offline-parser"
    assert fallback.model == "offline-parser"
    assert fallback.fallback_used is True
    assert fallback.note == "Free model unavailable; used offline parser."
    assert fallback.fields["load_number"]["value"] == "RC-1042"

    strict = settings.model_copy(update={"llm_fallback_to_heuristic": False})
    with pytest.raises(ex.ExtractionError):
        ex.extract_fields(rate_text(), strict)


def test_llm_call_retries_once_after_invalid_json(monkeypatch):
    settings = Settings(
        llm_provider="freellmapi",
        llm_api_key="test",
        llm_model="gemini-3.5-flash-lite",
        llm_fallback_to_heuristic=True,
    )
    calls = {"n": 0}

    def flaky(document_text, settings, repair=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return ("not valid json", {"prompt_tokens": 10, "completion_tokens": 2}, "gemini-3.5-flash-lite")
        assert repair is not None
        return (
            '{"load_number": "RC-1042", "total_usd": 2700}',
            {"prompt_tokens": 20, "completion_tokens": 8},
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(ex, "_call_llm", flaky)
    result = ex.extract_fields(rate_text(), settings)
    assert calls["n"] == 2
    assert result.fallback_used is False
    assert result.fields["load_number"]["value"] == "RC-1042"
    assert result.tokens_in == 30 and result.tokens_out == 10


def test_llm_call_retries_fresh_after_repair_also_fails(monkeypatch):
    settings = Settings(
        llm_provider="freellmapi",
        llm_api_key="test",
        llm_model="auto",
        llm_fallback_to_heuristic=False,
    )
    calls = {"n": 0}

    def flaky(document_text, settings, repair=None):
        calls["n"] += 1
        if calls["n"] < 3:
            return ("not valid json", {"prompt_tokens": 10, "completion_tokens": 2}, "auto")
        assert repair is None
        return (
            '{"load_number": "RC-1042", "total_usd": 2700}',
            {"prompt_tokens": 20, "completion_tokens": 8},
            "gemini-flash-lite-latest",
        )

    monkeypatch.setattr(ex, "_call_llm", flaky)
    result = ex.extract_fields(rate_text(), settings)
    assert calls["n"] == 3
    assert result.fallback_used is False
    assert result.model == "gemini-flash-lite-latest"
    assert result.fields["load_number"]["value"] == "RC-1042"
    assert result.tokens_in == 40 and result.tokens_out == 12


def test_extract_text_from_pdf_has_page_markers_and_blank_pdf_is_short():
    from conftest import blank_pdf, make_pdf

    text = ex.extract_text_from_pdf(make_pdf(rate_text()))
    assert text.startswith("<<<PAGE 1>>>")
    assert "RC-1042" in text
    short = ex.extract_text_from_pdf(blank_pdf())
    assert len(short.replace("<<<PAGE 1>>>", "").strip()) < 50


def test_anthropic_provider_builds_cached_structured_messages_payload(monkeypatch):
    import json
    import httpx

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            payload = {
                "load_number": {"value": "RC-1042", "confidence": 0.99, "page": 1, "quote": "Load No: RC-1042"},
                "total_usd": {"value": 2700.0, "confidence": 0.98, "page": 1, "quote": "Total Agreed: $2,700.00"},
            }
            return {
                "model": "claude-opus-4-7",
                "content": [
                    {"type": "thinking", "thinking": "Extracting fields..."},
                    {"type": "text", "text": json.dumps(payload)},
                ],
                "usage": {
                    "input_tokens": 120,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 1400,
                    "output_tokens": 85,
                },
            }

    class FakeClient:
        def __init__(self, timeout=None):
            captured["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["headers"] = headers
            captured["json"] = json
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)

    settings = Settings(
        llm_provider="anthropic",
        anthropic_api_key="sk-ant-test-key",
        anthropic_base_url="https://api.anthropic.com",
        llm_model="claude-opus-4-7",
        llm_thinking="adaptive",
        llm_effort="medium",
        llm_fallback_to_heuristic=False,
    )
    result = ex.extract_fields(rate_text(), settings)
    assert result.provider == "anthropic"
    assert result.model == "claude-opus-4-7"
    assert result.fallback_used is False
    assert result.fields["load_number"]["value"] == "RC-1042"
    assert result.fields["total_usd"]["value"] == 2700.0
    assert result.tokens_in == 1520
    assert result.tokens_out == 85

    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert captured["headers"]["x-api-key"] == "sk-ant-test-key"
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    body = captured["json"]
    assert "temperature" not in body  # Opus 4.7 rejects temperature
    assert body["thinking"] == {"type": "adaptive"}
    assert body["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "load_number" in body["output_config"]["format"]["schema"]["properties"]
