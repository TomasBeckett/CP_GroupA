"""Shared Relational Dataset Loader & History Feature Engineering for FCIP Training Pipelines."""
from __future__ import annotations

from pathlib import Path
from typing import Optional
import numpy as np
import pandas as pd

from backend.config.paths import (
    ACCOUNT_FILE,
    CUSTOMER_FILE,
    DEVICE_FILE,
    MERCHANT_FILE,
    TX_FILE,
    resolve_dataset_path,
)

SYNTHETIC_TRAINING_FILE = "FCIP_Fraud_Synthetic_Training.csv"


def get_training_transaction_path() -> Path:
    """Prefer the original transaction benchmark, then the generated fallback."""
    original_path = resolve_dataset_path("FCIP_Transaction_350000_FK_FIXED.csv")
    if original_path is not None:
        return original_path
    synthetic_path = resolve_dataset_path(SYNTHETIC_TRAINING_FILE)
    return synthetic_path or TX_FILE


def days_between(later: pd.Series, earlier: pd.Series) -> pd.Series:
    """Compute fractional days elapsed between two datetime Series."""
    return (later - earlier).dt.total_seconds() / 86400.0


def add_history_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute strictly prior transaction history features per account."""
    df = df.sort_values(["_tx_time", "transaction_id"], kind="mergesort").copy()
    n = len(df)
    results = {
        k: np.full(n, np.nan, dtype=float)
        for k in [
            "prior_tx_count_1h", "prior_tx_count_24h", "prior_amount_idr_1h",
            "prior_amount_idr_24h", "prior_in_amount_idr_24h", "prior_out_amount_idr_24h",
            "minutes_since_previous_tx",
        ]
    }
    positions = pd.Series(np.arange(n), index=df.index)
    for _, idx in df.groupby("account_id", sort=False, dropna=False).groups.items():
        pos = positions.loc[idx].to_numpy(dtype=int)
        times = df.loc[idx, "_tx_time"].astype("int64").to_numpy() / 1e9
        amounts = pd.to_numeric(df.loc[idx, "amount_idr"], errors="coerce").fillna(0).to_numpy(dtype=float)
        directions = df.loc[idx, "direction"].astype(str).str.upper().to_numpy()
        prefix_all = np.concatenate(([0.0], np.cumsum(amounts)))
        prefix_in = np.concatenate(([0.0], np.cumsum(np.where(directions == "IN", amounts, 0.0))))
        prefix_out = np.concatenate(([0.0], np.cumsum(np.where(directions == "OUT", amounts, 0.0))))
        for j, t in enumerate(times):
            left1 = int(np.searchsorted(times, t - 3600, side="left"))
            left24 = int(np.searchsorted(times, t - 86400, side="left"))
            results["prior_tx_count_1h"][pos[j]] = max(0, j - left1)
            results["prior_tx_count_24h"][pos[j]] = max(0, j - left24)
            results["prior_amount_idr_1h"][pos[j]] = prefix_all[j] - prefix_all[left1]
            results["prior_amount_idr_24h"][pos[j]] = prefix_all[j] - prefix_all[left24]
            results["prior_in_amount_idr_24h"][pos[j]] = prefix_in[j] - prefix_in[left24]
            results["prior_out_amount_idr_24h"][pos[j]] = prefix_out[j] - prefix_out[left24]
            if j > 0:
                results["minutes_since_previous_tx"][pos[j]] = max(0.0, (t - times[j - 1]) / 60.0)
    for col, vals in results.items():
        df[col] = vals
    return df


def load_and_enrich_data(max_rows: Optional[int] = None) -> pd.DataFrame:
    """Load relational datasets and construct the 46-feature training matrix."""
    print("Membaca dataset transaksi dan referensi...")
    tx_path = get_training_transaction_path()
    acc_path = resolve_dataset_path("FCIP_E04_Account_Wallet_FINAL_15000.csv") or ACCOUNT_FILE
    cust_path = resolve_dataset_path("customer_10000_fcip_synthetic.csv") or CUSTOMER_FILE
    dev_path = resolve_dataset_path("FCIP_Device_10000_FINAL.csv") or DEVICE_FILE
    mer_path = resolve_dataset_path("merchant_2000_fcip_synthetic.csv") or MERCHANT_FILE

    missing = [str(p) for p in (tx_path, acc_path, cust_path, dev_path, mer_path) if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Dataset training tidak lengkap / tidak ditemukan: " + ", ".join(missing)
        )

    tx = pd.read_csv(tx_path, nrows=max_rows, low_memory=False)
    accounts = pd.read_csv(acc_path, low_memory=False)
    customers = pd.read_csv(cust_path, low_memory=False)
    devices = pd.read_csv(dev_path, low_memory=False)
    merchants = pd.read_csv(mer_path, low_memory=False)

    for frame, cols in [
        (tx, ["account_id", "device_id", "merchant_id"]),
        (accounts, ["account_id", "customer_id"]),
        (customers, ["customer_id"]),
        (devices, ["device_id"]),
        (merchants, ["merchant_id"]),
    ]:
        for col in cols:
            if col in frame.columns:
                frame[col] = frame[col].astype("string").str.strip()

    tx["_tx_time"] = pd.to_datetime(tx["value_datetime_utc"], errors="coerce", utc=True).dt.tz_convert(None)
    tx["amount_idr"] = pd.to_numeric(tx["amount_idr"], errors="coerce").fillna(0.0)
    tx["fx_rate_reference"] = pd.to_numeric(tx["fx_rate_reference"], errors="coerce").fillna(1.0)
    tx["hour"] = tx["_tx_time"].dt.hour
    tx["day_of_week"] = tx["_tx_time"].dt.dayofweek
    tx["log_amount_idr"] = np.log1p(tx["amount_idr"].clip(lower=0))

    acct_cols = ["account_id", "customer_id", "owner_type", "account_type", "currency", "opened_date"]
    tx = tx.merge(accounts[[c for c in acct_cols if c in accounts.columns]], on="account_id", how="left")
    cust_cols = ["customer_id", "occupation", "income_band", "nationality", "kyc_status", "customer_status", "kyc_completeness_score", "onboarding_date"]
    tx = tx.merge(customers[[c for c in cust_cols if c in customers.columns]], on="customer_id", how="left")
    tx = tx.merge(devices, on="device_id", how="left", suffixes=("", "_device"))
    tx = tx.merge(merchants, on="merchant_id", how="left", suffixes=("", "_merchant"))

    opened = pd.to_datetime(tx.get("opened_date"), errors="coerce")
    onboarding = pd.to_datetime(tx.get("onboarding_date"), errors="coerce")
    first_seen = pd.to_datetime(tx.get("first_seen"), errors="coerce")
    merchant_onboarded = pd.to_datetime(tx.get("onboarded_date"), errors="coerce")

    tx["account_age_days"] = days_between(tx["_tx_time"], opened)
    tx["customer_tenure_days"] = days_between(tx["_tx_time"], onboarding)
    tx["customer_kyc_completeness_score"] = pd.to_numeric(tx.get("kyc_completeness_score"), errors="coerce")
    tx["device_age_days"] = days_between(tx["_tx_time"], first_seen)
    tx["merchant_age_days"] = days_between(tx["_tx_time"], merchant_onboarded)
    tx["merchant_outlet_count"] = pd.to_numeric(tx.get("outlet_count"), errors="coerce")
    tx["customer_record_available_at_tx"] = ((onboarding.notna()) & (onboarding <= tx["_tx_time"])).astype(float)
    tx["device_seen_before_tx"] = ((first_seen.notna()) & (first_seen <= tx["_tx_time"])).astype(float)
    tx["merchant_opened_before_tx"] = ((merchant_onboarded.notna()) & (merchant_onboarded <= tx["_tx_time"])).astype(float)

    tx = add_history_features(tx)

    mapping = {
        "direction": "direction", "currency_original": "currency_original", "channel": "channel",
        "transaction_type": "transaction_type", "counterparty_country": "counterparty_country",
        "source_system_code": "source_system_code", "account_type": "account_type",
        "account_currency": "currency", "account_owner_type": "owner_type",
        "customer_occupation": "occupation", "customer_income_band": "income_band",
        "customer_nationality": "nationality", "customer_kyc_status": "kyc_status",
        "customer_status": "customer_status", "device_type": "device_type",
        "device_os_family": "os_family", "device_app_version": "app_version",
        "device_is_emulator_flag": "is_emulator_flag", "device_is_rooted_flag": "is_rooted_flag",
        "device_specificity_flag": "specificity_flag", "merchant_mcc": "mcc",
        "merchant_mcc_description": "mcc_description", "merchant_volume_band": "declared_expected_volume_band",
        "merchant_ticket_band": "declared_expected_ticket_band", "merchant_operating_hours": "operating_hours_declared",
        "merchant_mcc_flag": "mcc_flag",
    }
    for feature, source in mapping.items():
        tx[feature] = tx[source] if source in tx.columns else np.nan

    return tx
