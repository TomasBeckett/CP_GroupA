"""Deterministic, conservative entity resolution for demo records."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any


def _normalized_text(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def _normalized_email(value: Any) -> str:
    return str(value or "").strip().casefold()


def _entity_key(record: dict[str, Any], index: int) -> tuple[str, str, float, str]:
    national_id = _normalized_text(
        record.get("national_id_reference")
        or record.get("national_id")
        or record.get("government_id")
    )
    if national_id:
        return f"national-id:{national_id}", "NATIONAL_ID_EXACT", 1.0, "MATCHED"

    email = _normalized_email(record.get("email"))
    if email:
        return f"email:{email}", "EMAIL_EXACT", 0.98, "MATCHED"

    name = _normalized_text(record.get("full_name") or record.get("name"))
    birth_date = _normalized_text(record.get("date_of_birth") or record.get("dob"))
    phone = re.sub(r"\D", "", str(record.get("phone") or ""))
    if name and birth_date and len(phone) >= 8:
        return f"phone-name-dob:{phone}:{name}:{birth_date}", "PHONE_NAME_DOB_EXACT", 0.93, "MATCHED"

    customer_id = _normalized_text(record.get("customer_id") or record.get("record_id"))
    if customer_id:
        return f"record:{customer_id}", "UNIQUE_RECORD_ID", 1.0, "UNIQUE"

    stable_record = json.dumps(record, sort_keys=True, default=str, ensure_ascii=True)
    digest = hashlib.sha256(stable_record.encode("utf-8")).hexdigest()
    return f"unresolved:{index}:{digest}", "INSUFFICIENT_IDENTIFIERS", 0.0, "UNRESOLVED"


def resolve_entities(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign stable demo entity IDs using exact, explainable identity keys."""
    groups: dict[str, list[tuple[int, dict[str, Any], str, float, str]]] = {}
    for index, record in enumerate(records):
        key, basis, confidence, status = _entity_key(record, index)
        groups.setdefault(key, []).append((index, record, basis, confidence, status))

    resolved: list[dict[str, Any] | None] = [None] * len(records)
    for key, group in groups.items():
        entity_id = f"ENT-DEMO-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16].upper()}"
        group_size = len(group)
        for index, record, basis, confidence, status in group:
            row_status = "MATCHED" if group_size > 1 else status
            resolved[index] = {
                "record_index": index,
                "customer_id": record.get("customer_id") or record.get("record_id"),
                "resolved_entity_id": entity_id,
                "resolution_status": row_status,
                "match_basis": basis,
                "confidence": confidence,
                "entity_size": group_size,
            }

    return [row for row in resolved if row is not None]
