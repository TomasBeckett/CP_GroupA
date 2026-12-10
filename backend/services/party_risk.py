"""Party-level risk aggregation and transaction graph projections."""
from __future__ import annotations

from typing import Any

import pandas as pd


ANALYSIS_ROW_LIMIT = 100000


def load_latest_scored_transactions(upload_id: str | None = None) -> tuple[pd.DataFrame, str | None, bool]:
    """Load scored rows for the selected or latest completed Supabase batch."""
    from backend.utils.db import get_db_cursor

    with get_db_cursor(commit=False) as cursor:
        if upload_id:
            batch_id = upload_id
        else:
            cursor.execute(
                """
                SELECT batch_id
                FROM public.upload_batches
                WHERE COALESCE(total_rows, 0) > 0
                  AND UPPER(COALESCE(overall_status, status, '')) IN
                      ('COMPLETED', 'PARTIAL', 'PROCESSED')
                ORDER BY created_at DESC
                LIMIT 1
                """
            )
            latest = cursor.fetchone()
            if not latest:
                return pd.DataFrame(), None, False
            batch_id = str(latest["batch_id"])

        cursor.execute(
            """
            SELECT t.transaction_id, t.account_id, a.customer_id, t.merchant_id,
                   t.counterparty_id, t.amount_idr,
                   GREATEST(COALESCE(ap.risk_score, 0), COALESCE(fp.risk_score, 0)) AS risk_score,
                   CASE
                     WHEN UPPER(COALESCE(ap.prediction, '')) = 'SUSPICIOUS'
                       OR UPPER(COALESCE(fp.prediction, '')) = 'SUSPICIOUS'
                     THEN 'SUSPICIOUS'
                     ELSE 'NORMAL'
                   END AS prediction
            FROM public.transactions AS t
            LEFT JOIN public.accounts AS a ON a.account_id = t.account_id
            LEFT JOIN public.aml_predictions AS ap
              ON ap.transaction_id = t.transaction_id
             AND ap.upload_batch_id = t.batch_id
            LEFT JOIN public.fraud_predictions AS fp
              ON fp.transaction_id = t.transaction_id
             AND fp.upload_batch_id = t.batch_id
            WHERE t.batch_id = %s
            ORDER BY t.value_datetime_utc DESC NULLS LAST, t.transaction_id
            LIMIT %s
            """,
            (batch_id, ANALYSIS_ROW_LIMIT + 1),
        )
        rows = [dict(row) for row in cursor.fetchall()]

    truncated = len(rows) > ANALYSIS_ROW_LIMIT
    return pd.DataFrame(rows[:ANALYSIS_ROW_LIMIT]), batch_id, truncated


def _identifier_series(values: pd.Series) -> pd.Series:
    identifiers = values.astype("string").str.strip()
    return identifiers.mask(
        identifiers.str.lower().isin({"", "nan", "none", "null", "<na>"}),
        pd.NA,
    )


def _risk_band(score: float) -> str:
    if score >= 0.8:
        return "CRITICAL"
    if score >= 0.6:
        return "HIGH"
    if score >= 0.3:
        return "MEDIUM"
    return "LOW"


def aggregate_party_risk(
    transactions: pd.DataFrame,
    party_type: str,
    account_customer_map: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Aggregate transaction scores by customer or merchant."""
    frame = transactions.copy().reset_index(drop=True)
    if party_type == "customer":
        if account_customer_map is not None:
            if {"account_id", "customer_id"}.issubset(account_customer_map.columns):
                lookup = account_customer_map[["account_id", "customer_id"]].drop_duplicates(
                    "account_id", keep="first"
                ).rename(columns={"customer_id": "_mapped_customer_id"})
                frame = frame.merge(lookup, on="account_id", how="left")
                if "customer_id" in frame.columns:
                    frame["customer_id"] = _identifier_series(frame["customer_id"])
                    frame["_mapped_customer_id"] = _identifier_series(
                        frame["_mapped_customer_id"]
                    )
                    frame["customer_id"] = frame["customer_id"].fillna(
                        frame["_mapped_customer_id"]
                    )
                    frame = frame.drop(columns="_mapped_customer_id")
                else:
                    frame = frame.rename(columns={"_mapped_customer_id": "customer_id"})
        party_column = "customer_id"
    else:
        party_column = "merchant_id"

    if party_column not in frame.columns:
        return {
            "party_type": party_type,
            "parties": [],
            "party_count": 0,
            "linked_transactions": 0,
            "unlinked_transactions": int(len(frame)),
            "unscored_transactions": 0,
        }

    scores = pd.to_numeric(
        frame["risk_score"] if "risk_score" in frame.columns else pd.Series(index=frame.index, dtype=float),
        errors="coerce",
    )
    unscored = int(scores.isna().sum())
    frame["_risk_score"] = scores
    frame["_amount"] = pd.to_numeric(
        frame["amount_idr"] if "amount_idr" in frame.columns else pd.Series(0, index=frame.index),
        errors="coerce",
    ).fillna(0)
    if "prediction" in frame.columns:
        frame["_flagged"] = frame["prediction"].astype(str).str.upper().eq("SUSPICIOUS")
    else:
        frame["_flagged"] = scores.ge(0.5)

    party_ids = _identifier_series(frame[party_column])
    linked_mask = party_ids.notna() & party_ids.ne("")
    frame = frame.loc[linked_mask & frame["_risk_score"].notna()].copy()
    frame["_party_id"] = party_ids.loc[frame.index]
    grouped = frame.groupby("_party_id", sort=False).agg(
        transaction_count=("_risk_score", "size"),
        flagged_transactions=("_flagged", "sum"),
        mean_risk_score=("_risk_score", "mean"),
        max_risk_score=("_risk_score", "max"),
        total_amount_idr=("_amount", "sum"),
    )
    parties = []
    for party_id, row in grouped.iterrows():
        mean_score = float(row["mean_risk_score"])
        max_score = float(row["max_risk_score"])
        parties.append({
            "party_id": str(party_id),
            "party_type": party_type,
            "transaction_count": int(row["transaction_count"]),
            "flagged_transactions": int(row["flagged_transactions"]),
            "mean_risk_score": round(mean_score, 6),
            "max_risk_score": round(max_score, 6),
            "risk_level": _risk_band(max_score),
            "total_amount_idr": round(float(row["total_amount_idr"]), 2),
        })
    parties.sort(key=lambda party: (party["max_risk_score"], party["transaction_count"]), reverse=True)

    return {
        "party_type": party_type,
        "parties": parties,
        "party_count": len(parties),
        "linked_transactions": int(len(frame)),
        "unlinked_transactions": int((~linked_mask).sum()),
        "unscored_transactions": unscored,
        "risk_basis": "Maximum transaction model score; mean score shown separately.",
    }


def build_transaction_graph(transactions: pd.DataFrame, max_edges: int = 500) -> dict[str, Any]:
    """Build a bounded account-to-counterparty/merchant graph from scored rows."""
    if "account_id" not in transactions.columns:
        return {"nodes": [], "edges": [], "edge_count": 0, "truncated": False}

    frame = transactions.copy()
    if not any(
        column in frame.columns and frame[column].notna().any()
        for column in ("counterparty_id", "merchant_id")
    ):
        return {"nodes": [], "edges": [], "edge_count": 0, "truncated": False}

    frame["_source"] = _identifier_series(frame["account_id"])
    counterparty = (
        _identifier_series(frame["counterparty_id"])
        if "counterparty_id" in frame.columns
        else pd.Series(pd.NA, index=frame.index, dtype="string")
    )
    merchant = (
        _identifier_series(frame["merchant_id"])
        if "merchant_id" in frame.columns
        else pd.Series(pd.NA, index=frame.index, dtype="string")
    )
    use_counterparty = counterparty.notna() & counterparty.ne("")
    frame["_target"] = counterparty.where(use_counterparty, merchant)
    frame["_target_type"] = use_counterparty.map(
        {True: "COUNTERPARTY", False: "MERCHANT"}
    )
    frame = frame[
        frame["_source"].notna() & frame["_source"].ne("")
        & frame["_target"].notna() & frame["_target"].ne("")
    ].copy()
    frame["_risk_score"] = pd.to_numeric(
        frame["risk_score"] if "risk_score" in frame.columns else pd.Series(0, index=frame.index),
        errors="coerce",
    ).fillna(0)
    frame["_amount"] = pd.to_numeric(
        frame["amount_idr"] if "amount_idr" in frame.columns else pd.Series(0, index=frame.index),
        errors="coerce",
    ).fillna(0)
    frame["_flagged"] = (
        frame["prediction"].astype(str).str.upper().eq("SUSPICIOUS")
        if "prediction" in frame.columns
        else frame["_risk_score"].ge(0.5)
    )
    edges_frame = frame.groupby(["_source", "_target_type", "_target"], sort=False).agg(
        transaction_count=("_risk_score", "size"),
        flagged_transactions=("_flagged", "sum"),
        total_amount_idr=("_amount", "sum"),
        max_risk_score=("_risk_score", "max"),
    ).reset_index()
    edges_frame = edges_frame.sort_values(
        ["max_risk_score", "transaction_count"], ascending=[False, False]
    )
    total_edges = len(edges_frame)
    selected_edges = edges_frame.head(max_edges)
    nodes = {
        f"ACCOUNT:{account_id}": {"id": f"ACCOUNT:{account_id}", "type": "ACCOUNT"}
        for account_id in selected_edges["_source"]
    }
    for _, row in selected_edges.iterrows():
        node_id = f"{row['_target_type']}:{row['_target']}"
        nodes[node_id] = {"id": node_id, "type": row["_target_type"]}

    edges = [{
        "source": f"ACCOUNT:{row['_source']}",
        "target": f"{row['_target_type']}:{row['_target']}",
        "transaction_count": int(row["transaction_count"]),
        "flagged_transactions": int(row["flagged_transactions"]),
        "total_amount_idr": round(float(row["total_amount_idr"]), 2),
        "max_risk_score": round(float(row["max_risk_score"]), 6),
    } for _, row in selected_edges.iterrows()]
    return {
        "nodes": list(nodes.values()),
        "edges": edges,
        "edge_count": total_edges,
        "truncated": total_edges > max_edges,
        "relationship_basis": "account_id to counterparty_id or merchant_id",
    }
