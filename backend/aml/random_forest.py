"""FCIP Random Forest & AML Feature Engineering Module.

Defines the feature list, categorical/numerical classifications,
feature pre-processing pipeline, and risk level classification.
"""
from __future__ import annotations

from datetime import timezone
from typing import Any, List
import numpy as np
import pandas as pd

# 46 Features expected by the trained Random Forest pipeline
FEATURES: List[str] = [
    "hour", "day_of_week", "log_amount_idr", "fx_rate_reference",
    "account_age_days", "customer_tenure_days", "customer_kyc_completeness_score",
    "device_age_days", "merchant_age_days", "merchant_outlet_count",
    "prior_tx_count_1h", "prior_tx_count_24h", "prior_amount_idr_1h",
    "prior_amount_idr_24h", "prior_in_amount_idr_24h", "prior_out_amount_idr_24h",
    "minutes_since_previous_tx", "customer_record_available_at_tx",
    "device_seen_before_tx", "merchant_opened_before_tx", "direction",
    "currency_original", "channel", "transaction_type", "counterparty_country",
    "source_system_code", "account_type", "account_currency", "account_owner_type",
    "customer_occupation", "customer_income_band", "customer_nationality",
    "customer_kyc_status", "customer_status", "device_type", "device_os_family",
    "device_app_version", "device_is_emulator_flag", "device_is_rooted_flag",
    "device_specificity_flag", "merchant_mcc", "merchant_mcc_description",
    "merchant_volume_band", "merchant_ticket_band", "merchant_operating_hours",
    "merchant_mcc_flag",
]

NUMERIC: List[str] = FEATURES[:20]
CATEGORICAL: List[str] = FEATURES[20:]

EXCLUDED_AML_COLUMNS: List[str] = [
    "transaction_id", "source_transaction_reference", "idempotency_key",
    "account_id", "entity_id", "counterparty_id", "merchant_id", "device_id",
    "ip_address", "batch_id", "synthetic_pattern", "scenario_label",
    "aml_type", "aml_label", "risk_score", "risk_percent", "risk_level",
    "prediction", "is_uploaded", "is_latest", "dataset_id", "dataset_name",
    "uploaded_at", "is_edge_case", "is_heldout_test_period"
]


def compute_risk_level(score: float) -> str:
    """Classify risk score into 4 discrete risk tiers."""
    if score >= 0.80:
        return "CRITICAL"
    elif score >= 0.60:
        return "HIGH"
    elif score >= 0.30:
        return "MEDIUM"
    return "LOW"


def prepare_aml_features(upload: pd.DataFrame) -> pd.DataFrame:
    """Prepares raw transaction columns into the feature schema required by the AML model."""
    X = upload.drop(columns=[c for c in EXCLUDED_AML_COLUMNS if c in upload.columns], errors="ignore").copy()
    for col in ["value_datetime_utc", "transaction_time", "business_date", "created_at"]:
        if col in X:
            X[col] = pd.to_datetime(X[col], errors="coerce", utc=True)
    time_col = "value_datetime_utc" if "value_datetime_utc" in X else ("transaction_time" if "transaction_time" in X else None)
    if time_col and time_col in X:
        X["transaction_hour"] = X[time_col].dt.hour
        X["transaction_dayofweek"] = X[time_col].dt.dayofweek
        X["transaction_month"] = X[time_col].dt.month
    else:
        now_dt = pd.Timestamp.now(timezone.utc)
        X["transaction_hour"] = now_dt.hour
        X["transaction_dayofweek"] = now_dt.dayofweek
        X["transaction_month"] = now_dt.month

    if "business_date" in X and X["business_date"].notna().any():
        X["business_dayofweek"] = X["business_date"].dt.dayofweek
        X["business_month"] = X["business_date"].dt.month
    else:
        X["business_dayofweek"] = X["transaction_dayofweek"]
        X["business_month"] = X["transaction_month"]

    drop_dt = [c for c in ["value_datetime_utc", "transaction_time", "business_date", "created_at"] if c in X]
    X = X.drop(columns=drop_dt)

    for col in X.select_dtypes(include=["bool"]).columns:
        X[col] = X[col].astype("string")

    required_num = [
        'amount_original', 'amount_idr', 'fx_rate_reference', 'lag_days',
        'transaction_hour', 'transaction_dayofweek', 'transaction_month',
        'business_dayofweek', 'business_month'
    ]
    required_cat = [
        'source_system_code', 'direction', 'currency_original', 'channel',
        'transaction_type', 'counterparty_country', 'status_from_source', 'late_arrival_flag'
    ]

    for c in required_num:
        if c not in X.columns:
            X[c] = np.nan
        else:
            X[c] = pd.to_numeric(X[c], errors="coerce")

    for c in required_cat:
        if c not in X.columns:
            X[c] = np.nan
        else:
            X[c] = X[c].where(X[c].notna(), np.nan).astype("string")

    if X["amount_idr"].isna().all() and "amount_original" in X and X["amount_original"].notna().any():
        X["amount_idr"] = X["amount_original"]
    if X["amount_original"].isna().all() and "amount_idr" in X and X["amount_idr"].notna().any():
        X["amount_original"] = X["amount_idr"]
    if X["fx_rate_reference"].isna().all():
        X["fx_rate_reference"] = 1.0
    if X["lag_days"].isna().all():
        X["lag_days"] = 0

    return X
