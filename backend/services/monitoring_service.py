"""Entity resolution, watchlist screening, and transaction graph helpers."""
from __future__ import annotations

from difflib import SequenceMatcher
import re
import unicodedata
from typing import Any, Dict, Iterable, List

import pandas as pd


def _present(value: Any) -> bool:
    if value is None:
        return False
    try:
        if bool(pd.isna(value)):
            return False
    except (TypeError, ValueError):
        pass
    return bool(str(value).strip())

def normalize_name(value: Any) -> str:
    """Normalize names for deterministic comparison without changing source values."""
    text = unicodedata.normalize("NFKD", str(value if _present(value) else ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def _name_values(record: Dict[str, Any]) -> List[str]:
    values = [record.get("name") or record.get("full_name") or record.get("entity_name")]
    aliases = record.get("aliases") or []
    if isinstance(aliases, str):
        aliases = [aliases]
    if isinstance(aliases, list):
        values.extend(aliases)
    return [normalized for value in values if (normalized := normalize_name(value))]


def _similarity(left: str, right: str) -> float:
    if left == right:
        return 1.0
    direct = SequenceMatcher(None, left, right).ratio()
    token = SequenceMatcher(None, " ".join(sorted(left.split())), " ".join(sorted(right.split()))).ratio()
    return max(direct, token)


def find_entity_matches(
    incoming: Dict[str, Any],
    candidates: Iterable[Dict[str, Any]],
    threshold: float = 0.85,
) -> List[Dict[str, Any]]:
    """Return possible entity matches for human review; never merge records automatically."""
    incoming_names = _name_values(incoming)
    if not incoming_names:
        raise ValueError("Nama entitas wajib diisi.")

    matches = []
    for candidate in candidates:
        candidate_names = _name_values(candidate)
        if not candidate_names:
            continue
        score = max(_similarity(left, right) for left in incoming_names for right in candidate_names)
        if score >= threshold:
            matches.append({
                "entity_id": candidate.get("entity_id") or candidate.get("customer_id") or candidate.get("id"),
                "name": candidate.get("name") or candidate.get("full_name") or candidate.get("entity_name"),
                "score": round(score, 4),
                "category": candidate.get("category"),
                "source": candidate.get("source"),
                "reference_url": candidate.get("reference_url"),
                "review_required": True,
            })
    return sorted(matches, key=lambda match: (-match["score"], str(match["entity_id"] or "")))


def screen_name(name: str, entries: Iterable[Dict[str, Any]], threshold: float = 0.85) -> List[Dict[str, Any]]:
    """Match a submitted name against the configured sanctions/PEP list."""
    return find_entity_matches({"name": name}, entries, threshold)


def build_transaction_graph(transactions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a bounded account/device/counterparty graph from supplied transactions."""
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: Dict[tuple[str, str, str], Dict[str, Any]] = {}

    def add_node(kind: str, identifier: Any) -> str | None:
        if not _present(identifier):
            return None
        value = str(identifier).strip()
        if not value:
            return None
        node_id = f"{kind}:{value}"
        nodes.setdefault(node_id, {
            "id": node_id,
            "type": kind,
            "label": value,
            "degree": 0,
            "transaction_count": 0,
        })
        return node_id

    def add_edge(source: str | None, target: str | None, kind: str, tx: Dict[str, Any]) -> None:
        if not source or not target:
            return
        key = (source, target, kind)
        edge = edges.setdefault(key, {
            "source": source,
            "target": target,
            "type": kind,
            "transaction_count": 0,
            "amount_idr": 0.0,
        })
        edge["transaction_count"] += 1
        try:
            amount = tx.get("amount_idr")
            edge["amount_idr"] += max(0.0, float(amount if _present(amount) else 0))
        except (TypeError, ValueError):
            pass

    for tx in transactions:
        account = add_node("account", tx.get("account_id"))
        counterparty_id = tx.get("counterparty_id")
        counterparty_name = tx.get("counterparty_name")
        counterparty = add_node(
            "counterparty",
            counterparty_id if _present(counterparty_id) else counterparty_name,
        )
        device = add_node("device", tx.get("device_id"))
        add_edge(account, counterparty, "TRANSACTED_WITH", tx)
        add_edge(account, device, "USED_DEVICE", tx)
        for node_id in {account, counterparty, device} - {None}:
            nodes[node_id]["transaction_count"] += 1

    for edge in edges.values():
        nodes[edge["source"]]["degree"] += 1
        nodes[edge["target"]]["degree"] += 1

    for node in nodes.values():
        if node["type"] == "device":
            node["shared_by_accounts"] = sum(
                1 for edge in edges.values()
                if edge["type"] == "USED_DEVICE" and edge["target"] == node["id"]
            )

    return {
        "transaction_count": len(transactions),
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
    }
