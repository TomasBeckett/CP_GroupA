"""Validation and evaluation for the persisted demo monitoring-rule DSL."""
from __future__ import annotations

import math
import re
from typing import Any


RULE_FIELDS = {
    "amount_idr": "number",
    "risk_score": "number",
    "transaction_hour": "number",
    "counterparty_country": "text",
    "transaction_type": "text",
    "direction": "text",
}
RULE_OPERATORS = {"eq", "gte", "lte", "between", "contains"}
RULE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")


def validate_rule_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate a rule definition without allowing executable expressions."""
    rule_id = str(payload.get("rule_id") or "").strip()
    name = str(payload.get("name") or "").strip()
    category = str(payload.get("category") or "").strip()
    condition = payload.get("condition")
    if not RULE_ID_PATTERN.fullmatch(rule_id):
        raise ValueError("rule_id harus 3-64 karakter alfanumerik, tanda '-' atau '_'.")
    if not name or len(name) > 128:
        raise ValueError("name wajib diisi dan maksimal 128 karakter.")
    if not category or len(category) > 64:
        raise ValueError("category wajib diisi dan maksimal 64 karakter.")
    active = payload.get("active", True)
    if not isinstance(active, bool):
        raise ValueError("active harus berupa boolean.")
    if not isinstance(condition, dict):
        raise ValueError("condition harus berupa objek.")

    field = condition.get("field")
    operator = condition.get("operator")
    value = condition.get("value")
    if field not in RULE_FIELDS:
        raise ValueError(f"field harus salah satu dari: {', '.join(sorted(RULE_FIELDS))}.")
    if operator not in RULE_OPERATORS:
        raise ValueError(f"operator harus salah satu dari: {', '.join(sorted(RULE_OPERATORS))}.")
    if operator == "between":
        if RULE_FIELDS[field] != "number" or not isinstance(value, list) or len(value) != 2:
            raise ValueError("between hanya menerima dua batas angka.")
        try:
            lower, upper = (float(item) for item in value)
        except (TypeError, ValueError):
            raise ValueError("Nilai between harus berupa angka.")
        if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
            raise ValueError("Rentang between tidak valid.")
        value = [lower, upper]
    elif RULE_FIELDS[field] == "number":
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError("value harus berupa angka untuk field ini.")
        if not math.isfinite(value):
            raise ValueError("value harus berupa angka terbatas.")
    else:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("value harus berupa teks yang tidak kosong.")
        value = value.strip()
        if operator in {"gte", "lte", "between"}:
            raise ValueError(f"operator {operator} tidak didukung untuk field teks.")
    if operator == "contains" and RULE_FIELDS[field] != "text":
        raise ValueError("contains hanya didukung untuk field teks.")

    return {
        "rule_id": rule_id,
        "name": name,
        "description": str(payload.get("description") or "").strip()[:2000],
        "category": category,
        "condition": {"field": field, "operator": operator, "value": value},
        "active": active,
    }


def evaluate_monitoring_rules(
    transaction: dict[str, Any],
    rules: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Evaluate validated persisted rules against one transaction record."""
    matches = []
    for rule in rules:
        if not rule.get("active", True):
            continue
        condition = rule.get("condition_json") or rule.get("condition") or {}
        field = condition["field"]
        operator = condition["operator"]
        expected = condition["value"]
        actual = transaction.get(field)
        if actual is None or actual == "":
            continue

        if RULE_FIELDS[field] == "number":
            try:
                actual_value = float(actual)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(actual_value):
                continue
            expected_value = [float(item) for item in expected] if operator == "between" else float(expected)
            is_match = (
                actual_value == expected_value if operator == "eq"
                else actual_value >= expected_value if operator == "gte"
                else actual_value <= expected_value if operator == "lte"
                else expected_value[0] <= actual_value <= expected_value[1]
            )
        else:
            actual_value = str(actual).casefold()
            expected_value = str(expected).casefold()
            is_match = (
                actual_value == expected_value if operator == "eq"
                else expected_value in actual_value
            )
        if is_match:
            matches.append({
                "rule_id": rule["rule_id"],
                "name": rule["name"],
                "category": rule["category"],
                "condition": condition,
            })
    return matches
