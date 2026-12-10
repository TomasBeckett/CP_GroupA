"""Synthetic-only watchlist screening and score monitoring helpers."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

import numpy as np
import pandas as pd


DEMO_WATCHLIST: list[dict[str, Any]] = [
    {
        "watchlist_id": "SYN-PEP-001",
        "name": "DEMO PERSON ALPHA",
        "entity_type": "PERSON",
        "categories": ["PEP"],
        "source": "SYNTHETIC DEMO DATA",
    },
    {
        "watchlist_id": "SYN-SAN-002",
        "name": "SAMPLE ENTITY BETA",
        "entity_type": "ORGANIZATION",
        "categories": ["SANCTIONS"],
        "source": "SYNTHETIC DEMO DATA",
    },
    {
        "watchlist_id": "SYN-PEP-003",
        "name": "TEST OFFICIAL GAMMA",
        "entity_type": "PERSON",
        "categories": ["PEP", "RELATIVE_OR_ASSOCIATE"],
        "source": "SYNTHETIC DEMO DATA",
    },
]


def _normalize_name(value: Any) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", normalized.casefold()).strip()


def screen_demo_name(name: str, threshold: float = 0.78) -> dict[str, Any]:
    """Compare a party name only against the built-in synthetic demo list."""
    normalized_name = _normalize_name(name)
    if not normalized_name:
        raise ValueError("name wajib diisi.")

    candidates = []
    for item in DEMO_WATCHLIST:
        score = SequenceMatcher(None, normalized_name, _normalize_name(item["name"])).ratio()
        if score >= threshold:
            candidates.append({
                **item,
                "match_score": round(score, 4),
                "match_type": "EXACT" if score == 1 else "FUZZY_REVIEW",
            })
    candidates.sort(key=lambda item: item["match_score"], reverse=True)
    return {
        "query_name": name,
        "demo_only": True,
        "source": "SYNTHETIC DEMO DATA",
        "human_review_required": bool(candidates),
        "matches": candidates,
    }


def summarize_score_distribution(transactions: pd.DataFrame) -> dict[str, Any]:
    """Summarize current score availability without claiming outcome validation."""
    scores = pd.to_numeric(
        transactions["risk_score"] if "risk_score" in transactions.columns else pd.Series(dtype=float),
        errors="coerce",
    ).dropna()
    scores = scores[np.isfinite(scores)]
    bins = [
        {"range": "0.00-0.20", "count": int(scores.lt(0.2).sum())},
        {"range": "0.20-0.40", "count": int((scores.ge(0.2) & scores.lt(0.4)).sum())},
        {"range": "0.40-0.60", "count": int((scores.ge(0.4) & scores.lt(0.6)).sum())},
        {"range": "0.60-0.80", "count": int((scores.ge(0.6) & scores.lt(0.8)).sum())},
        {"range": "0.80-1.00", "count": int(scores.ge(0.8).sum())},
    ]
    return {
        "scored_rows": int(len(scores)),
        "mean_score": round(float(scores.mean()), 6) if not scores.empty else None,
        "median_score": round(float(scores.median()), 6) if not scores.empty else None,
        "high_risk_rows": int(scores.ge(0.8).sum()),
        "score_distribution": bins,
        "monitoring_scope": "CURRENT_DATASET_SCORE_DISTRIBUTION",
        "drift_status": "NOT_ASSESSED",
        "outcome_validation": "UNAVAILABLE",
    }
