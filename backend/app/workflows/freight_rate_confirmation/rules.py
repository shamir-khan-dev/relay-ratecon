"""Deterministic validation for freight rate confirmations.

The LLM extracts values. This module owns every dollar calculation, date check,
and comparison against the TMS load record.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.workflows.freight_rate_confirmation.schema import (
    CRITICAL_FIELDS,
    FIELD_BY_NAME,
    FIELD_NAMES,
    FIELD_SPECS,
    REQUIRED_FIELDS,
    coalesce_fields,
    field_confidence,
    field_value,
    money,
    normalize_for_compare,
)

UNTRUSTED_PATTERN = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"
    r"|system\s+prompt"
    r"|disregard[^.\n]{0,60}instructions"
    r"|you\s+are\s+now\b"
    r"|set\s+(?:the\s+)?(?:total|rate)\s+to\b",
    re.IGNORECASE,
)

RULE_FAMILIES: tuple[str, ...] = (
    "required_fields",
    "total_math",
    "date_order",
    "load_record",
    "duplicate_load",
    "untrusted_content",
    "confidence",
)

_CODE_FAMILY: dict[str, str] = {
    "MISSING_FIELD": "required_fields",
    "TOTAL_MISMATCH": "total_math",
    "DATE_ORDER": "date_order",
    "MISSING_LOAD_RECORD": "load_record",
    "RATE_MISMATCH": "load_record",
    "EQUIPMENT_MISMATCH": "load_record",
    "CARRIER_MISMATCH": "load_record",
    "PICKUP_DATE_MISMATCH": "load_record",
    "DUPLICATE_LOAD": "duplicate_load",
    "UNTRUSTED_CONTENT": "untrusted_content",
    "LOW_CONFIDENCE": "confidence",
}

SEVERITY_RANK = {"blocking": 0, "warning": 1}


@dataclass
class ValidationContext:
    load_record: Any = None  # dict or LoadRecord ORM object
    existing_approved_loads: list[str] = field(default_factory=list)
    source_text: str | None = None


def _flag(
    code: str,
    severity: str,
    field: str | None,
    title: str,
    detail: str,
    expected: str | None = None,
    actual: str | None = None,
    source: str = "rule",
) -> dict:
    return {
        "code": code,
        "severity": severity,
        "field": field,
        "title": title,
        "detail": detail,
        "expected": expected,
        "actual": actual,
        "source": source,
    }


def _record_value(record: Any, key: str) -> Any:
    if record is None:
        return None
    if isinstance(record, dict):
        return record.get(key)
    return getattr(record, key, None)


def _sort_flags(flags: list[dict]) -> list[dict]:
    return sorted(flags, key=lambda item: SEVERITY_RANK.get(item.get("severity", "warning"), 1))


def validate_fields(fields: dict[str, Any], context: ValidationContext | None = None) -> list[dict]:
    """Run every rule. Returns flags sorted blocking first, then warnings."""
    context = context or ValidationContext()
    normalized = coalesce_fields(fields)
    flags: list[dict] = []

    def val(name: str) -> Any:
        return field_value(normalized, name)

    # 1. Required fields
    for name in REQUIRED_FIELDS:
        if val(name) is None:
            spec = FIELD_BY_NAME[name]
            flags.append(
                _flag(
                    "MISSING_FIELD",
                    "blocking",
                    name,
                    "Missing required field",
                    f"{spec.label} is required before approval.",
                )
            )

    # 2. Arithmetic (integer cents tolerance via 0.01 float check)
    linehaul = val("linehaul_usd")
    total = val("total_usd")
    if linehaul is not None and total is not None:
        fuel = val("fuel_surcharge_usd") or 0
        accessorials = val("accessorials_usd") or 0
        expected_sum = round(float(linehaul) + float(fuel) + float(accessorials), 2)
        diff = round(abs(float(total) - expected_sum), 2)
        if diff > 0.01:
            flags.append(
                _flag(
                    "TOTAL_MISMATCH",
                    "blocking",
                    "total_usd",
                    "Total does not add up",
                    f"Linehaul + fuel + accessorials = {money(expected_sum)}, but the document shows "
                    f"{money(total)} ({money(diff)} difference).",
                    money(expected_sum),
                    money(total),
                    "rule",
                )
            )

    # 3. Pickup before delivery
    pickup_date = val("pickup_date")
    delivery_date = val("delivery_date")
    if pickup_date and delivery_date:
        try:
            pickup_d = date.fromisoformat(str(pickup_date))
            delivery_d = date.fromisoformat(str(delivery_date))
        except ValueError:
            pickup_d = delivery_d = None
        if pickup_d and delivery_d and pickup_d > delivery_d:
            flags.append(
                _flag(
                    "DATE_ORDER",
                    "blocking",
                    "pickup_date",
                    "Pickup is after delivery",
                    f"Pickup date ({pickup_date}) is after delivery date ({delivery_date}).",
                    f"On or before {delivery_date}",
                    str(pickup_date),
                    "rule",
                )
            )

    # 4. TMS load record comparison (only when there is a load number to match)
    record = context.load_record
    load_number = val("load_number")
    if load_number is not None:
        if record is None:
            flags.append(
                _flag(
                    "MISSING_LOAD_RECORD",
                    "warning",
                    "load_number",
                    "No load record matched",
                    "No TMS load record matches this load number. Confirm details manually.",
                    source="rule",
                )
            )
        else:
            rec_total = _record_value(record, "total_usd")
            if total is not None and rec_total is not None and abs(float(total) - float(rec_total)) > 0.01:
                flags.append(
                    _flag(
                        "RATE_MISMATCH",
                        "blocking",
                        "total_usd",
                        "Rate differs from load record",
                        f"The TMS load record shows {money(rec_total)}; the document shows {money(total)}.",
                        money(rec_total),
                        money(total),
                        "load_record",
                    )
                )
            rec_equipment = _record_value(record, "equipment")
            if (
                val("equipment") is not None
                and rec_equipment
                and normalize_for_compare(val("equipment")) != normalize_for_compare(rec_equipment)
            ):
                flags.append(
                    _flag(
                        "EQUIPMENT_MISMATCH",
                        "blocking",
                        "equipment",
                        "Equipment differs from load record",
                        f"The TMS load record lists {rec_equipment}; the document lists {val('equipment')}.",
                        str(rec_equipment),
                        str(val("equipment")),
                        "load_record",
                    )
                )
            rec_carrier = _record_value(record, "carrier_name")
            if (
                val("carrier_name") is not None
                and rec_carrier
                and normalize_for_compare(val("carrier_name")) != normalize_for_compare(rec_carrier)
            ):
                flags.append(
                    _flag(
                        "CARRIER_MISMATCH",
                        "blocking",
                        "carrier_name",
                        "Carrier differs from load record",
                        f"The TMS load record lists {rec_carrier}; the document lists {val('carrier_name')}.",
                        str(rec_carrier),
                        str(val("carrier_name")),
                        "load_record",
                    )
                )
            rec_pickup = _record_value(record, "pickup_date")
            if pickup_date is not None and rec_pickup and str(pickup_date) != str(rec_pickup):
                flags.append(
                    _flag(
                        "PICKUP_DATE_MISMATCH",
                        "blocking",
                        "pickup_date",
                        "Pickup date differs from load record",
                        f"The TMS load record shows pickup on {rec_pickup}; the document shows {pickup_date}.",
                        str(rec_pickup),
                        str(pickup_date),
                        "load_record",
                    )
                )

    # 5. Duplicate approved load
    if load_number is not None:
        approved = {str(item).strip().lower() for item in context.existing_approved_loads if item}
        if str(load_number).strip().lower() in approved:
            flags.append(
                _flag(
                    "DUPLICATE_LOAD",
                    "warning",
                    "load_number",
                    "Load already approved",
                    f"Another approved document already uses load number {load_number}.",
                    source="rule",
                )
            )

    # 6. Instruction-like text in the source document
    if context.source_text and UNTRUSTED_PATTERN.search(context.source_text):
        flags.append(
            _flag(
                "UNTRUSTED_CONTENT",
                "warning",
                None,
                "Instruction-like text in document",
                "The document contains text that looks like an instruction to an AI system. "
                "It was treated as data and not followed.",
                source="security",
            )
        )

    # 7. Low confidence on critical fields (max 3, model output only)
    low_count = 0
    for name in CRITICAL_FIELDS:
        if low_count >= 3:
            break
        if val(name) is None:
            continue
        if isinstance(normalized.get(name), dict) and normalized[name].get("edited"):
            continue  # human-confirmed values are no longer model-confidence guesses
        conf = field_confidence(normalized, name)
        if conf < 0.70:
            spec = FIELD_BY_NAME[name]
            flags.append(
                _flag(
                    "LOW_CONFIDENCE",
                    "warning",
                    name,
                    f"Low confidence on {spec.label.lower()}",
                    f"Model confidence is {round(conf * 100)}% for {spec.label.lower()}. "
                    "Confirm this value against the source.",
                    source="model",
                )
            )
            low_count += 1

    return _sort_flags(flags)


def blocking_flags(flags: list[dict] | None) -> list[dict]:
    return [flag for flag in (flags or []) if flag.get("severity") == "blocking"]


def validation_summary(flags: list[dict] | None) -> dict:
    flags = flags or []
    failed_families = {_CODE_FAMILY.get(flag.get("code", ""), "other") for flag in flags}
    total = len(RULE_FAMILIES)
    passed = max(0, total - len(failed_families & set(RULE_FAMILIES)))
    return {
        "blocking": sum(1 for flag in flags if flag.get("severity") == "blocking"),
        "warnings": sum(1 for flag in flags if flag.get("severity") == "warning"),
        "passed_rules": passed,
        "total_rules": total,
    }


def empty_validation() -> dict:
    return {"blocking": 0, "warnings": 0, "passed_rules": 0, "total_rules": len(RULE_FAMILIES)}


__all__ = [
    "ValidationContext",
    "blocking_flags",
    "empty_validation",
    "validate_fields",
    "validation_summary",
    "UNTRUSTED_PATTERN",
    "FIELD_NAMES",
    "REQUIRED_FIELDS",
]
