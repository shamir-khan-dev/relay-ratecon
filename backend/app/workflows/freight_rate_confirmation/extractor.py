"""Free LLM extraction with a deterministic offline parser fallback."""

from __future__ import annotations

import io
import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx
from pypdf import PdfReader

from app.config import Settings
from app.workflows.freight_rate_confirmation.prompt import (
    EXTRACTION_JSON_SCHEMA,
    build_anthropic_system_blocks,
    build_anthropic_user_content,
    build_messages,
)
from app.workflows.freight_rate_confirmation.schema import (
    FIELD_NAMES,
    PROMPT_VERSION,
    clean_text,
    coalesce_fields,
    empty_fields,
    make_field,
    normalize_field_value,
)


class ExtractionError(RuntimeError):
    """Raised when extraction cannot produce normalized fields."""


@dataclass
class ExtractionResult:
    fields: dict[str, dict]
    provider: str
    model: str
    prompt_version: str = PROMPT_VERSION
    fallback_used: bool = False
    note: str | None = None
    latency_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0


# ---------------------------------------------------------------------------
# PDF text
# ---------------------------------------------------------------------------


def extract_text_from_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    parts: list[str] = []
    for number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        parts.append(f"<<<PAGE {number}>>>\n{text}")
    return "\n".join(parts).strip()


# ---------------------------------------------------------------------------
# Remote OpenAI-compatible model call
# ---------------------------------------------------------------------------


def _call_llm(document_text: str, settings: Settings, repair: str | None = None) -> tuple[str, dict, str]:
    messages = build_messages(document_text)
    if repair is not None:
        messages = messages + [
            {"role": "assistant", "content": repair},
            {
                "role": "user",
                "content": "That was not valid JSON. Return only the JSON object with all 24 keys and no markdown.",
            },
        ]
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    payload = {
        "model": settings.llm_model,
        "temperature": 0,
        "max_tokens": 2400,
        "messages": messages,
    }
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
        response = client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
    choice = (data.get("choices") or [{}])[0]
    content = (choice.get("message") or {}).get("content") or ""
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    usage = data.get("usage") or {}
    tokens = {
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
    }
    returned_model = str(data.get("model") or settings.llm_model)
    return str(content), tokens, returned_model


def _call_anthropic(document_text: str, settings: Settings, repair: str | None = None) -> tuple[str, dict, str]:
    api_key = settings.anthropic_api_key or settings.llm_api_key
    if not api_key:
        raise RuntimeError("Anthropic API key is not configured.")
    model = settings.llm_model or "claude-opus-4-7"
    if model in ("gemini-3.5-flash-lite", "offline-parser", "auto"):
        model = "claude-opus-4-7"

    messages: list[dict[str, Any]] = [{"role": "user", "content": build_anthropic_user_content(document_text)}]
    if repair is not None:
        messages.extend(
            [
                {"role": "assistant", "content": repair},
                {
                    "role": "user",
                    "content": "That was not valid JSON. Return only the JSON object with all 24 keys.",
                },
            ]
        )

    thinking_enabled = (settings.llm_thinking or "").strip().lower() == "adaptive"
    output_config: dict[str, Any] = {
        "format": {"type": "json_schema", "schema": EXTRACTION_JSON_SCHEMA},
    }
    if settings.llm_effort:
        output_config["effort"] = settings.llm_effort

    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": 16000 if thinking_enabled else 4096,
        "system": build_anthropic_system_blocks(),
        "messages": messages,
        "output_config": output_config,
    }
    if thinking_enabled:
        payload["thinking"] = {"type": "adaptive"}
    elif "claude-opus-4-7" not in model:
        payload["temperature"] = 0

    headers = {
        "content-type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    url = settings.anthropic_base_url.rstrip("/") + "/v1/messages"
    with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
        response = client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()

    text_parts = [
        block.get("text", "")
        for block in (data.get("content") or [])
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    content = "\n".join(part for part in text_parts if part).strip()
    usage = data.get("usage") or {}
    prompt_tokens = (
        int(usage.get("input_tokens") or 0)
        + int(usage.get("cache_creation_input_tokens") or 0)
        + int(usage.get("cache_read_input_tokens") or 0)
    )
    tokens = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": int(usage.get("output_tokens") or 0),
    }
    returned_model = str(data.get("model") or model)
    return content, tokens, returned_model


def parse_extraction_json(content: str) -> dict:
    """Find and decode the JSON object in a model response."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Model returned an empty response.")
    text = content.strip().lstrip("\ufeff")
    decoder = json.JSONDecoder()

    def try_parse(candidate: str) -> dict | None:
        for text_candidate in (candidate, re.sub(r",\s*([}\]])", r"\1", candidate)):
            try:
                parsed = json.loads(text_candidate)
            except (json.JSONDecodeError, TypeError):
                continue
            return parsed if isinstance(parsed, dict) else None
        return None

    direct = try_parse(text)
    if direct is not None:
        return direct

    for match in re.finditer(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE):
        parsed = try_parse(match.group(1).strip())
        if parsed is not None:
            return parsed

    # Scan possible object starts. Prefer objects that look like field payloads.
    candidates: list[dict] = []
    for match in re.finditer(r"\{", text):
        try:
            parsed, _ = decoder.raw_decode(text[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            if "fields" in parsed and isinstance(parsed["fields"], dict):
                parsed = parsed["fields"]
            candidates.append(parsed)
            if any(key in parsed for key in FIELD_NAMES):
                return parsed
    if candidates:
        return candidates[0]
    raise ValueError("Model response did not contain a valid JSON object.")


def _fields_from_parsed(parsed: dict) -> dict[str, dict]:
    raw_map = parsed.get("fields") if isinstance(parsed.get("fields"), dict) else parsed
    if not isinstance(raw_map, dict) or not any(key in FIELD_NAMES for key in raw_map):
        raise ValueError("Model JSON did not contain any recognized fields.")
    return coalesce_fields(raw_map)


def extract_fields(
    document_text: str,
    settings: Settings,
    allow_fallback: bool | None = None,
) -> ExtractionResult:
    """Extract fields with the configured provider.

    ``heuristic`` is an explicit offline mode for tests and seeding. For the LLM
    provider, failures fall back to the offline parser only when enabled.
    """
    provider_name = (settings.llm_provider or "heuristic").strip().lower()
    started = time.perf_counter()

    if provider_name in {"heuristic", "offline", "offline-parser", "offline_parser"}:
        result = heuristic_extract(document_text)
        result.provider = "heuristic"
        result.model = settings.llm_model or "offline-parser"
        result.latency_ms = int((time.perf_counter() - started) * 1000)
        return result

    fallback_allowed = settings.llm_fallback_to_heuristic if allow_fallback is None else allow_fallback
    tokens_in = 0
    tokens_out = 0
    failure_note = "Model extraction failed."
    # Free pools rate-limit individual models. Try the configured model first,
    # then let FreeLLMAPI's "auto" router pick another healthy free model.
    is_anthropic = provider_name == "anthropic"
    call_fn = _call_anthropic if is_anthropic else _call_llm
    candidates: list[tuple[Settings, bool]] = [(settings, False)]
    if not is_anthropic and (settings.llm_model or "").strip().lower() != "auto":
        candidates.append((settings.model_copy(update={"llm_model": "auto"}), True))
    last_exc: Exception | None = None
    for candidate_settings, used_fallback_route in candidates:
        try:
            raw, usage, returned_model = call_fn(document_text, candidate_settings)
            tokens_in += usage["prompt_tokens"]
            tokens_out += usage["completion_tokens"]
            fields: dict[str, dict] | None = None
            last_parse_error: ValueError | None = None
            # Free-pool models occasionally return malformed or empty JSON.
            # Try one repair with the bad output, then one fresh generation.
            for attempt in range(3):
                try:
                    fields = _fields_from_parsed(parse_extraction_json(raw))
                    break
                except ValueError as exc:
                    last_parse_error = exc
                    if attempt == 2:
                        break
                    if attempt == 0 and raw.strip():
                        raw, usage2, returned_model2 = call_fn(document_text, candidate_settings, repair=raw)
                    else:
                        raw, usage2, returned_model2 = call_fn(document_text, candidate_settings)
                    tokens_in += usage2["prompt_tokens"]
                    tokens_out += usage2["completion_tokens"]
                    returned_model = returned_model2 or returned_model
            if fields is None:
                raise ExtractionError("Model returned invalid JSON after repair and retry.") from last_parse_error
            note = None
            if used_fallback_route:
                note = f"Primary model {settings.llm_model} was unavailable; routed through the free pool (auto)."
            return ExtractionResult(
                fields=fields,
                provider=settings.llm_provider,
                model=returned_model or candidate_settings.llm_model,
                prompt_version=PROMPT_VERSION,
                fallback_used=False,
                note=note,
                latency_ms=int((time.perf_counter() - started) * 1000),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
        except Exception as exc:  # noqa: BLE001 - provider errors must never leak keys or break intake
            last_exc = exc
            if isinstance(exc, ExtractionError):
                failure_note = str(exc)
            else:
                failure_note = f"Free model call failed ({type(exc).__name__})."
            continue
    if not fallback_allowed:
        raise ExtractionError(failure_note) from last_exc
    fallback = heuristic_extract(document_text)
    return ExtractionResult(
        fields=fallback.fields,
        provider="offline-parser",
        model="offline-parser",
        prompt_version=PROMPT_VERSION,
        fallback_used=True,
        note="Free model unavailable; used offline parser.",
        latency_ms=int((time.perf_counter() - started) * 1000),
        tokens_in=tokens_in,
        tokens_out=tokens_out,
    )


# ---------------------------------------------------------------------------
# Offline parser fallback
# ---------------------------------------------------------------------------

_PAGE_RE = re.compile(r"<<<PAGE (\d+)>>>")
_DATE_PATTERN = (
    r"(\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s*\d{4})"
)
_TIME_PATTERN = r"(\d{1,2}:\d{2}\s*(?:AM|PM)?|\d{1,2}\s*(?:AM|PM))"


def _page_offsets(text: str) -> list[tuple[int, int]]:
    matches = list(_PAGE_RE.finditer(text))
    if not matches:
        return [(1, 0)]
    result = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        result.append((int(match.group(1)), match.start()))
    return result


def _page_at(text: str, position: int) -> int:
    page = 1
    for number, offset in _page_offsets(text):
        if offset <= position:
            page = number
        else:
            break
    return page


def _quote_at(text: str, position: int) -> str:
    start = text.rfind("\n", 0, position) + 1
    end = text.find("\n", position)
    if end == -1:
        end = len(text)
    line = text[start:end]
    line = _PAGE_RE.sub("", line).strip(" \t\r|;•-")
    return clean_text(line)[:200]


def _stop_pattern(stops: list[str] | None) -> str:
    if not stops:
        return ""
    joined = "|".join(stops)
    return rf"|\b(?:{joined})\b\s*[:#]"


def _grab(text: str, label_pattern: str, stops: list[str] | None = None) -> dict | None:
    stop = _stop_pattern(stops)
    pattern = rf"(?:^|[\n|;•])[ \t]*(?:{label_pattern})\s*[:#]\s*(.+?)(?=\s*(?:\||;|\n|$){stop})"
    match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
    if not match:
        return None
    raw = clean_text(match.group(1)).strip(" |;")
    if not raw:
        return None
    return {"raw": raw, "pos": match.start(), "quote": _quote_at(text, match.start())}


def _grab_line(text: str, label_pattern: str) -> dict | None:
    pattern = rf"(?:^|\n)[ \t]*(?:{label_pattern})\s*[:#]\s*([^\n]+)"
    match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
    if not match:
        return None
    return {"raw": match.group(1).strip(), "pos": match.start(), "quote": _quote_at(text, match.start() + 1)}


_INLINE_LABEL_RE = re.compile(
    r"(?<=\S)[ \t]+(?=(?:Load\s+No\.?|Reference(?:\s*/\s*PO)?|Issued|Broker(?:\s+MC)?|Carrier(?:\s+MC)?|"
    r"Equipment|Commodity|Weight|Pickup(?:\s+Facility|\s+Date|\s+Time)?|Delivery(?:\s+Facility|\s+Date|\s+Time)?|"
    r"Linehaul|Fuel\s+Surcharge|Accessorials?|Total\s+Agreed|Payment\s+Terms)\s*:)",
    flags=re.IGNORECASE,
)


def _split_inline_labels(text: str) -> str:
    """PDF text layers often join two labeled fields on one line."""
    return _INLINE_LABEL_RE.sub("\n", text)


def heuristic_extract(document_text: str) -> ExtractionResult:
    text = _split_inline_labels(document_text or "")
    fields = empty_fields()

    def put(name: str, value: Any, position: int, quote: str | None = None, confidence: float = 0.86) -> None:
        if value is None:
            return
        normalized = normalize_field_value(name, value)
        if normalized is None:
            return
        fields[name] = make_field(
            name,
            normalized,
            confidence,
            _page_at(text, position),
            (quote or _quote_at(text, position))[:200],
        )

    def grab_field(name: str, label_pattern: str, stops: list[str] | None = None) -> None:
        found = _grab(text, label_pattern, stops)
        if found:
            put(name, found["raw"], found["pos"], found["quote"])

    # Parties and load identifiers
    grab_field("load_number", r"Load\s*(?:No\.?|Number|#|ID)", [r"Reference", r"Broker", r"Carrier"])
    grab_field("reference_number", r"Reference\s*/\s*PO|Reference|Ref\.?|PO\s*(?:Number|No\.?|#)|Customer\s+Ref(?:erence)?", [r"Load\s*(?:No|Number|#)", r"Broker", r"Carrier"])
    grab_field("broker_name", r"Broker(?:\s+Legal\s+Name)?", [r"Broker\s+MC", r"Carrier", r"Equipment", r"Commodity", r"Weight", r"Pickup", r"Delivery"])
    grab_field("broker_mc", r"Broker\s*MC(?:\s*(?:No\.?|#))?", [r"Carrier", r"Broker", r"Equipment"])
    grab_field("carrier_name", r"Carrier(?:\s+Legal\s+Name)?", [r"Carrier\s+MC", r"Broker", r"Equipment", r"Commodity", r"Weight", r"Pickup", r"Delivery"])
    grab_field("carrier_mc", r"Carrier\s*MC(?:\s*(?:No\.?|#))?", [r"Broker", r"Equipment", r"Commodity", r"Pickup"])

    # Shipment
    grab_field("equipment", r"Equipment(?:\s+Type)?|Trailer\s+Type", [r"Commodity", r"Weight", r"Temperature", r"Pickup", r"Delivery"])
    grab_field("commodity", r"Commodity|Freight(?:\s+Description)?", [r"Weight", r"Pieces", r"Pallets", r"Equipment", r"Pickup", r"Delivery", r"Special"])
    weight_found = _grab(text, r"Weight(?:\s*\(lbs\))?|Gross\s+Weight", [r"Pieces", r"Pallets", r"Equipment", r"Pickup", r"Delivery"])
    if weight_found:
        number_match = re.search(r"[\d,]+(?:\.\d+)?", weight_found["raw"])
        if number_match:
            put("weight_lbs", number_match.group(0), weight_found["pos"], weight_found["quote"])

    # Facilities
    grab_field("pickup_facility", r"Pickup\s+Facility|Pickup\s+Location|Shipper|Origin\s+Facility|Pickup\s+Address", [r"Pickup", r"Origin", r"Delivery", r"Commodity", r"Weight", r"Special"])
    grab_field("delivery_facility", r"Delivery\s+Facility|Delivery\s+Location|Consignee|Destination\s+Facility|Delivery\s+Address", [r"Delivery", r"Destination", r"Pickup", r"Special", r"Payment"])

    # Pickup / delivery city, state, date, time: explicit labels first, then a combined block.
    for prefix, block_labels in (("pickup", r"Pickup|Origin"), ("delivery", r"Delivery|Destination")):
        block = _grab_line(text, block_labels)
        block_pos = block["pos"] if block else 0
        block_quote = block["quote"] if block else None
        explicit = {
            "city": _grab(text, rf"{prefix.title()}\s+City|(?:Origin|Destination)\s+City"),
            "state": _grab(text, rf"{prefix.title()}\s+State|(?:Origin|Destination)\s+State"),
            "date": _grab(text, rf"{prefix.title()}\s+Date|(?:Origin|Destination)\s+Date"),
            "time": _grab(text, rf"{prefix.title()}\s+Time|(?:Origin|Destination)\s+Time"),
        }
        block_raw = block["raw"] if block else ""
        block_pos = block["pos"] if block else block_pos

        if explicit["city"]:
            put(f"{prefix}_city", explicit["city"]["raw"], explicit["city"]["pos"], explicit["city"]["quote"])
        elif block:
            city_match = re.search(r"([A-Za-z][A-Za-z .'-]*?),\s*([A-Za-z]{2})\b", block_raw)
            if city_match:
                put(f"{prefix}_city", city_match.group(1), block_pos, block_quote)
        if explicit["state"]:
            put(f"{prefix}_state", explicit["state"]["raw"], explicit["state"]["pos"], explicit["state"]["quote"])
        elif block:
            city_match = re.search(r"([A-Za-z][A-Za-z .'-]*?),\s*([A-Za-z]{2})\b", block_raw)
            if city_match:
                put(f"{prefix}_state", city_match.group(2), block_pos, block_quote)
        if explicit["date"]:
            put(f"{prefix}_date", explicit["date"]["raw"], explicit["date"]["pos"], explicit["date"]["quote"])
        elif block:
            date_match = re.search(_DATE_PATTERN, block_raw, flags=re.IGNORECASE)
            if date_match:
                put(f"{prefix}_date", date_match.group(1), block_pos, block_quote)
        if explicit["time"]:
            put(f"{prefix}_time", explicit["time"]["raw"], explicit["time"]["pos"], explicit["time"]["quote"])
        elif block:
            time_match = re.search(_TIME_PATTERN, block_raw, flags=re.IGNORECASE)
            if time_match:
                put(f"{prefix}_time", time_match.group(1), block_pos, block_quote)

    # Rate fields
    rate_stops = [r"Fuel\s+Surcharge", r"Accessorials?", r"Total(?:\s+Agreed|\s+Rate|\s+Carrier\s+Pay)?", r"Payment\s+Terms", r"Terms", r"Special"]
    grab_field("linehaul_usd", r"Linehaul(?:\s+Rate|\s+Amount)?|Line\s+Haul(?:\s+Rate|\s+Amount)?", rate_stops)
    grab_field("fuel_surcharge_usd", r"Fuel\s+Surcharge|Fuel(?:\s+Charge)?", [r"Accessorials?", r"Total(?:\s+Agreed|\s+Rate|\s+Carrier\s+Pay)?", r"Payment\s+Terms", r"Terms"])
    grab_field("accessorials_usd", r"Accessorials?|Other\s+Charges?", [r"Total(?:\s+Agreed|\s+Rate|\s+Carrier\s+Pay)?", r"Payment\s+Terms", r"Terms"])
    grab_field("total_usd", r"Total\s+Agreed|Total\s+Rate|Total\s+Carrier\s+Pay|All-in\s+Total|Total\s+Amount|Total", [r"Payment\s+Terms", r"Terms", r"Detention", r"Lumper", r"Quick\s+Pay"])
    grab_field("payment_terms", r"Payment\s+Terms|Terms", [r"Detention", r"Lumper", r"Quick\s+Pay", r"Special\s+Instructions", r"RATE\s+CONFIRMATION"])

    # A doc may omit an optional numeric field. Keep those as null.
    return ExtractionResult(
        fields=fields,
        provider="offline-parser",
        model="offline-parser",
        prompt_version=PROMPT_VERSION,
        fallback_used=False,
        note=None,
        latency_ms=0,
        tokens_in=0,
        tokens_out=0,
    )
