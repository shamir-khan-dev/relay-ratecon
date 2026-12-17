"""Canonical field definitions and normalization for freight rate confirmations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

PROMPT_VERSION = "fr-ratecon-v1"
SUPPORTED_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y")


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    group: str
    kind: str  # string | number | money | date | time | state | mc
    required: bool = False
    critical: bool = False


FIELD_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec("load_number", "Load number", "Parties & load", "string", True, True),
    FieldSpec("reference_number", "Reference / PO", "Parties & load", "string", True, True),
    FieldSpec("broker_name", "Broker", "Parties & load", "string", True, False),
    FieldSpec("broker_mc", "Broker MC", "Parties & load", "mc", True, False),
    FieldSpec("carrier_name", "Carrier", "Parties & load", "string", True, True),
    FieldSpec("carrier_mc", "Carrier MC", "Parties & load", "mc", True, True),
    FieldSpec("equipment", "Equipment", "Shipment", "string", True, True),
    FieldSpec("commodity", "Commodity", "Shipment", "string", False, False),
    FieldSpec("weight_lbs", "Weight (lbs)", "Shipment", "number", True, False),
    FieldSpec("pickup_facility", "Pickup facility", "Shipment", "string", True, False),
    FieldSpec("pickup_city", "Pickup city", "Shipment", "string", True, False),
    FieldSpec("pickup_state", "Pickup state", "Shipment", "state", True, False),
    FieldSpec("pickup_date", "Pickup date", "Shipment", "date", True, True),
    FieldSpec("pickup_time", "Pickup time", "Shipment", "time", False, False),
    FieldSpec("delivery_facility", "Delivery facility", "Shipment", "string", True, False),
    FieldSpec("delivery_city", "Delivery city", "Shipment", "string", True, False),
    FieldSpec("delivery_state", "Delivery state", "Shipment", "state", True, False),
    FieldSpec("delivery_date", "Delivery date", "Shipment", "date", True, True),
    FieldSpec("delivery_time", "Delivery time", "Shipment", "time", False, False),
    FieldSpec("linehaul_usd", "Linehaul", "Rate", "money", True, True),
    FieldSpec("fuel_surcharge_usd", "Fuel surcharge", "Rate", "money", False, False),
    FieldSpec("accessorials_usd", "Accessorials", "Rate", "money", False, False),
    FieldSpec("total_usd", "Total agreed", "Rate", "money", True, True),
    FieldSpec("payment_terms", "Payment terms", "Rate", "string", False, False),
)

FIELD_BY_NAME: dict[str, FieldSpec] = {spec.name: spec for spec in FIELD_SPECS}
FIELD_NAMES: tuple[str, ...] = tuple(spec.name for spec in FIELD_SPECS)
REQUIRED_FIELDS: tuple[str, ...] = tuple(spec.name for spec in FIELD_SPECS if spec.required)
CRITICAL_FIELDS: tuple[str, ...] = tuple(spec.name for spec in FIELD_SPECS if spec.critical)


def clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_for_compare(value: Any) -> str:
    text = clean_text(value or "").lower()
    return re.sub(r"[.,;:]+$", "", text).strip()


def _parse_date(raw: Any) -> str | None:
    if isinstance(raw, datetime):
        return raw.date().isoformat()
    if isinstance(raw, date):
        return raw.isoformat()
    text = clean_text(raw)
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        text = text[:10]
    text = re.sub(r"([A-Za-z]{3,})\.", r"\1", text)
    for fmt in SUPPORTED_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_time(raw: Any) -> str | None:
    text = clean_text(raw).upper().replace(".", "")
    match = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?$", text)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3)
    if minute > 59:
        return None
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "PM" else 0)
    elif hour > 23:
        return None
    return f"{hour:02d}:{minute:02d}"


def _parse_number(raw: Any) -> float | int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        value = float(raw)
    else:
        text = clean_text(raw)
        text = text.replace(",", "").replace("$", "")
        text = re.sub(r"(?i)\b(?:usd|lbs?|pounds?|dollars?)\b", "", text).strip()
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        if not match:
            return None
        value = float(match.group(0))
    return int(value) if value.is_integer() else round(value, 2)


def normalize_field_value(name: str, raw: Any) -> str | int | float | None:
    spec = FIELD_BY_NAME.get(name)
    if raw is None:
        return None
    if isinstance(raw, str) and not raw.strip():
        return None
    if spec is None:
        return clean_text(raw) if isinstance(raw, str) else raw
    if spec.kind == "string":
        return clean_text(raw)
    if spec.kind == "mc":
        digits = re.sub(r"\D", "", str(raw))
        return digits or None
    if spec.kind == "number":
        return _parse_number(raw)
    if spec.kind == "money":
        value = _parse_number(raw)
        return round(float(value), 2) if value is not None else None
    if spec.kind == "date":
        return _parse_date(raw)
    if spec.kind == "time":
        return _parse_time(raw)
    if spec.kind == "state":
        text = clean_text(raw).upper()
        return text if re.fullmatch(r"[A-Z]{2}", text) else None
    return raw


def make_field(
    name: str,
    value: Any = None,
    confidence: Any = 1.0,
    page: Any = None,
    quote: Any = None,
    edited: bool = False,
) -> dict:
    spec = FIELD_BY_NAME[name]
    normalized = normalize_field_value(name, value)
    if normalized is None:
        return {"value": None, "confidence": 0.0, "page": None, "quote": None, "edited": bool(edited)}
    try:
        conf = 0.75 if confidence is None else float(confidence)
    except (TypeError, ValueError):
        conf = 0.75
    conf = max(0.0, min(1.0, conf))
    page_num: int | None = None
    try:
        if page is not None and int(page) > 0:
            page_num = int(page)
    except (TypeError, ValueError):
        page_num = None
    quote_text = None
    if isinstance(quote, str) and quote.strip():
        quote_text = clean_text(quote)[:400]
    return {
        "value": normalized,
        "confidence": round(conf, 4),
        "page": page_num,
        "quote": quote_text,
        "edited": bool(edited),
    }


def empty_fields() -> dict[str, dict]:
    return {name: make_field(name, None, 0.0) for name in FIELD_NAMES}


def coalesce_fields(raw: dict[str, Any] | None) -> dict[str, dict]:
    """Return all 24 fields as normalized FieldValue dicts."""
    raw = raw or {}
    result: dict[str, dict] = {}
    for name in FIELD_NAMES:
        if name not in raw:
            result[name] = make_field(name, None, 0.0)
            continue
        item = raw[name]
        if isinstance(item, dict) and any(key in item for key in ("value", "confidence", "page", "quote", "edited")):
            result[name] = make_field(
                name,
                item.get("value"),
                item.get("confidence", 0.75),
                item.get("page"),
                item.get("quote"),
                bool(item.get("edited", False)),
            )
        else:
            result[name] = make_field(name, item, 1.0)
    return result


def field_value(fields: dict[str, Any], name: str) -> Any:
    item = fields.get(name)
    if isinstance(item, dict):
        return item.get("value")
    return item


def field_confidence(fields: dict[str, Any], name: str) -> float:
    item = fields.get(name)
    if not isinstance(item, dict):
        return 1.0
    conf = item.get("confidence", 1.0)
    try:
        return float(conf)
    except (TypeError, ValueError):
        return 1.0


def values_from_fields(fields: dict[str, Any]) -> dict[str, Any]:
    return {name: field_value(fields, name) for name in FIELD_NAMES}


def money(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"${float(value):,.2f}"
