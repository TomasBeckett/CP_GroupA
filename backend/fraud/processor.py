"""FCIP Fraud Detection Relational Processing Engine.

Handles multi-dataset uploads (Customer, Account, Device, Merchant, Transaction),
validates foreign key constraints, engineers 46 relational features, executes
Fraud Random Forest pipeline and heuristic rules, records predictions and alerts in MariaDB.
"""
from __future__ import annotations

import time
import uuid
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
import pymysql

from backend.config.paths import (
    PROJECT_ROOT as ROOT,
    FRAUD_MODEL_PATH,
)
from backend.fraud.isolation_forest import FraudIsolationForest

MODEL_PATH = FRAUD_MODEL_PATH

from backend.fraud.detector import FraudDetector
from backend.utils.db import get_raw_connection

REQUIRED_COLUMNS = {
    "account": ["account_id", "customer_id"],
    "customer": ["customer_id"],
    "device": ["device_id"],
    "merchant": ["merchant_id"],
    "transaction": ["transaction_id", "account_id"],
}

FRAUD_FEATURES = [
    "hour", "day_of_week", "log_amount_idr", "fx_rate_reference",
    "account_age_days", "customer_tenure_days", "customer_kyc_completeness_score",
    "device_age_days", "merchant_age_days", "merchant_outlet_count",
    "prior_tx_count_1h", "prior_tx_count_24h", "prior_amount_idr_1h",
    "prior_amount_idr_24h", "prior_in_amount_idr_24h", "prior_out_amount_idr_24h",
    "minutes_since_previous_tx", "customer_record_available_at_tx",
    "device_seen_before_tx", "merchant_opened_before_tx",
    "direction", "currency_original", "channel", "transaction_type",
    "counterparty_country", "source_system_code", "account_type",
    "account_currency", "account_owner_type", "customer_occupation",
    "customer_income_band", "customer_nationality", "customer_kyc_status",
    "customer_status", "device_type", "device_os_family", "device_app_version",
    "device_is_emulator_flag", "device_is_rooted_flag", "device_specificity_flag",
    "merchant_mcc", "merchant_mcc_description", "merchant_volume_band",
    "merchant_ticket_band", "merchant_operating_hours", "merchant_mcc_flag"
]


def identify_dataset_type(columns: List[str]) -> str:
    """Identify dataset category from its column headers.
    
    Categories: customer, account, device, merchant, transaction.
    Uses column presence, combinations, and negative checks for robust detection.
    """
    cols = {str(c).strip().lower() for c in columns}
    
    # 1. Transaction (highest priority if transaction_id is present or transaction attributes)
    if "transaction_id" in cols:
        return "transaction"
    if "account_id" in cols and any(c in cols for c in ["amount_idr", "amount_original", "amount", "value_datetime_utc", "transaction_time", "channel", "transaction_type"]):
        return "transaction"
    
    # 2. Account / Wallet
    if "account_id" in cols and "customer_id" in cols and "amount_idr" not in cols and "amount" not in cols:
        return "account"
    
    # 3. Customer
    if "customer_id" in cols and "account_id" not in cols and "transaction_id" not in cols:
        return "customer"
    if "customer_id" in cols and any(c in cols for c in ["full_name", "kyc_status", "date_of_birth", "income_band", "occupation", "nationality", "customer_status"]):
        return "customer"
    
    # 4. Device
    if "device_id" in cols and "account_id" not in cols and "transaction_id" not in cols and "customer_id" not in cols:
        return "device"
    
    # 5. Merchant
    if "merchant_id" in cols and "account_id" not in cols and "transaction_id" not in cols and "customer_id" not in cols:
        return "merchant"
    
    # Secondary fallbacks
    if "device_id" in cols:
        return "device"
    if "merchant_id" in cols:
        return "merchant"
    if "account_id" in cols:
        return "account"
    if "customer_id" in cols:
        return "customer"
        
    return "unknown"


def fetch_latest_aml_transactions(aml_batch_id: Optional[str] = None, limit: int = 50000) -> Tuple[pd.DataFrame, Optional[str], Optional[str]]:
    """Fetch transactions from the latest or specified active AML transaction dataset in MariaDB.
    
    Returns:
        (df_transactions, source_aml_batch_id, source_aml_dataset_name)
    """
    conn = get_raw_connection(include_db=True)
    try:
        with conn.cursor() as cur:
            target_batch_id = aml_batch_id
            target_dataset_name = None
            if not target_batch_id:
                # Find the latest AML batch with status != 'CLOSED'
                cur.execute("""
                    SELECT batch_id, dataset_name FROM upload_batches 
                    WHERE upload_type = 'AML' AND status != 'CLOSED'
                    ORDER BY created_at DESC LIMIT 1
                """)
                row = cur.fetchone()
                if row:
                    target_batch_id = row["batch_id"]
                    target_dataset_name = row.get("dataset_name")

            if not target_batch_id:
                # Fallback to any latest AML batch
                cur.execute("""
                    SELECT batch_id, dataset_name FROM upload_batches 
                    WHERE upload_type = 'AML'
                    ORDER BY created_at DESC LIMIT 1
                """)
                row = cur.fetchone()
                if row:
                    target_batch_id = row["batch_id"]
                    target_dataset_name = row.get("dataset_name")

            if target_batch_id:
                if not target_dataset_name:
                    cur.execute("SELECT dataset_name FROM upload_batches WHERE batch_id = %s", (target_batch_id,))
                    b_row = cur.fetchone()
                    if b_row:
                        target_dataset_name = b_row.get("dataset_name")

                cur.execute("""
                    SELECT 
                        transaction_id, account_id, merchant_id, device_id, direction,
                        amount_idr, amount_original, fx_rate_reference, value_datetime_utc,
                        channel, transaction_type, counterparty_country, source_system_code,
                        synthetic_pattern, scenario_label, batch_id
                    FROM transactions 
                    WHERE batch_id = %s
                    LIMIT %s
                """, (target_batch_id, limit))
                rows = cur.fetchall()
                if rows:
                    df = pd.DataFrame(rows)
                    return df, target_batch_id, target_dataset_name

            # Fallback if specific batch transactions aren't found: fetch latest 5000 from transactions table
            cur.execute("""
                SELECT 
                    transaction_id, account_id, merchant_id, device_id, direction,
                    amount_idr, amount_original, fx_rate_reference, value_datetime_utc,
                    channel, transaction_type, counterparty_country, source_system_code,
                    synthetic_pattern, scenario_label, batch_id
                FROM transactions 
                ORDER BY created_at DESC
                LIMIT 5000
            """)
            rows = cur.fetchall()
            if rows:
                return pd.DataFrame(rows), target_batch_id or "TRANSACTIONS-LATEST", target_dataset_name or "Latest AML Transactions"

            return pd.DataFrame(), None, None
    finally:
        conn.close()


def validate_single_frame(df: pd.DataFrame, dataset_type: str) -> Dict[str, Any]:
    """Validate format, required columns, and non-empty IDs for a given dataset."""
    errors = []
    warnings = []
    cols = [str(c).strip() for c in df.columns]
    df.columns = cols
    lower_map = {c.lower(): c for c in cols}

    req = REQUIRED_COLUMNS.get(dataset_type, [])
    for r in req:
        if r not in lower_map:
            # Check aliases (e.g. amount -> amount_idr, transaction_time -> value_datetime_utc)
            if r == "amount_idr" and ("amount_original" in lower_map or "amount" in lower_map):
                continue
            if r == "value_datetime_utc" and ("transaction_time" in lower_map or "created_at" in lower_map):
                continue
            errors.append(f"Kolom wajib '{r}' tidak ditemukan dalam dataset {dataset_type}.")

    row_count = len(df)
    if row_count == 0:
        errors.append(f"Dataset {dataset_type} kosong.")

    # Check primary key nulls & duplicates
    pk_col = f"{dataset_type}_id"
    if pk_col in lower_map:
        actual_col = lower_map[pk_col]
        str_vals = df[actual_col].astype(str).str.strip()
        null_mask = df[actual_col].isna() | str_vals.isin(["", "nan", "None", "null", "NULL"])
        null_count = int(null_mask.sum())
        if null_count > 0:
            errors.append(f"Terdapat {null_count} baris dengan {actual_col} kosong (null / empty).")

        dup_count = int(df[actual_col].duplicated().sum())
        if dup_count > 0:
            errors.append(f"Terdapat {dup_count} baris duplicate primary key pada {actual_col}.")

    # If transaction: check datetime and amount validity
    if dataset_type == "transaction":
        time_col = (
            lower_map.get("value_datetime_utc")
            or lower_map.get("transaction_time")
            or lower_map.get("created_at")
            or lower_map.get("time")
        )
        if time_col:
            dt = pd.to_datetime(df[time_col], errors="coerce", utc=True)
            invalid_dt = int(dt.isna().sum())
            if invalid_dt > 0:
                errors.append(f"Terdapat {invalid_dt} baris tanggal transaksi tidak valid pada '{time_col}'.")
        else:
            errors.append("Dataset transaksi harus memiliki kolom tanggal transaksi (value_datetime_utc / transaction_time / created_at / time).")

        amt_col = lower_map.get("amount_idr") or lower_map.get("amount") or lower_map.get("amount_original")
        if amt_col:
            amt = pd.to_numeric(df[amt_col], errors="coerce")
            invalid_amt = int((~np.isfinite(amt)).sum())
            if invalid_amt > 0:
                errors.append(f"Terdapat {invalid_amt} baris nominal tidak valid pada '{amt_col}'.")
            negative_amt = int((amt < 0).sum())
            if negative_amt > 0:
                errors.append(f"Terdapat {negative_amt} baris nominal negatif pada '{amt_col}'.")
            zero_amt = int((amt == 0).sum())
            if zero_amt > 0:
                warnings.append(f"Terdapat {zero_amt} baris dengan nominal nol pada '{amt_col}'.")
        else:
            errors.append("Dataset transaksi harus memiliki kolom nominal (amount_idr / amount).")

    foreign_keys = {
        "transaction": ["account_id"],
        "account": ["customer_id"],
    }.get(dataset_type, [])
    for column in foreign_keys:
        actual_col = lower_map.get(column)
        if actual_col:
            values = df[actual_col].astype(str).str.strip()
            missing = df[actual_col].isna() | values.str.lower().isin(["", "nan", "none", "null"])
            missing_count = int(missing.sum())
            if missing_count:
                errors.append(f"Terdapat {missing_count} baris dengan foreign key '{actual_col}' kosong.")

    return {
        "ok": len(errors) == 0,
        "dataset_type": dataset_type,
        "row_count": row_count,
        "columns": cols,
        "errors": errors,
        "warnings": warnings,
    }


def validate_frame_relations(frames: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """Validate foreign-key relationships when both sides are part of the upload."""
    normalized = {}
    for dataset_type, frame in frames.items():
        copy = frame.copy()
        copy.columns = [str(column).strip().lower() for column in copy.columns]
        normalized[dataset_type.lower()] = copy

    relationships = [
        ("account", "customer_id", "customer", "customer_id", "customer_to_account"),
        ("transaction", "account_id", "account", "account_id", "account_to_transaction"),
        ("transaction", "device_id", "device", "device_id", "transaction_to_device"),
        ("transaction", "merchant_id", "merchant", "merchant_id", "transaction_to_merchant"),
    ]
    checks = []
    ui_relationships = {}
    for source_type, source_column, target_type, target_column, ui_key in relationships:
        source = normalized.get(source_type)
        target = normalized.get(target_type)
        if source is None or target is None or source_column not in source or target_column not in target:
            if source is not None:
                ui_relationships[ui_key] = {
                    "status": "WARNING",
                    "message": f"File {target_type} tidak disertakan; referensi akan dicari saat scoring.",
                }
            continue

        source_values = source[source_column].dropna().astype(str).str.strip()
        source_values = source_values[~source_values.str.lower().isin(["", "nan", "none", "null"])]
        target_values = target[target_column].dropna().astype(str).str.strip()
        target_values = target_values[~target_values.str.lower().isin(["", "nan", "none", "null"])]
        target_ids = set(target_values)
        unmatched = source_values[~source_values.isin(target_ids)]
        check = {
            "relationship": f"{source_type}.{source_column} -> {target_type}.{target_column}",
            "checked_rows": int(len(source_values)),
            "unmatched_count": int(len(unmatched)),
            "unmatched_examples": unmatched.drop_duplicates().head(5).tolist(),
        }
        checks.append(check)
        ui_relationships[ui_key] = {
            "status": "ERROR" if len(unmatched) else "OK",
            "message": (
                f"{len(unmatched)} ID tidak ditemukan di file {target_type}."
                if len(unmatched)
                else f"{len(source_values)} ID divalidasi terhadap file {target_type}."
            ),
        }

    overall_valid = all(check["unmatched_count"] == 0 for check in checks)
    return {
        "overall_valid": overall_valid,
        "status": ("VALIDATED" if overall_valid else "INVALID") if checks else "NOT_CHECKED",
        "checks": checks,
        **ui_relationships,
    }


def _fill_reference_features(tx: pd.DataFrame) -> pd.DataFrame:
    """Map joined reference columns onto the feature names used during training."""
    feature_sources = {
        "account_currency": "currency",
        "account_owner_type": "owner_type",
        "customer_occupation": "occupation",
        "customer_income_band": "income_band",
        "customer_nationality": "nationality",
        "customer_kyc_status": "kyc_status",
        "customer_status": "customer_status",
        "device_os_family": "os_family",
        "device_app_version": "app_version",
        "device_is_emulator_flag": "is_emulator_flag",
        "device_is_rooted_flag": "is_rooted_flag",
        "device_specificity_flag": "specificity_flag",
        "merchant_mcc": "mcc",
        "merchant_mcc_description": "mcc_description",
        "merchant_volume_band": "declared_expected_volume_band",
        "merchant_ticket_band": "declared_expected_ticket_band",
        "merchant_operating_hours": "operating_hours_declared",
        "merchant_mcc_flag": "mcc_flag",
    }
    for feature, source in feature_sources.items():
        if source in tx.columns:
            if feature in tx.columns:
                tx[feature] = tx[feature].where(tx[feature].notna(), tx[source])
            else:
                tx[feature] = tx[source]

    date_sources = {
        "account_age_days": ("opened_date", None),
        "customer_tenure_days": ("onboarding_date", "customer_record_available_at_tx"),
        "device_age_days": ("first_seen", "device_seen_before_tx"),
        "merchant_age_days": ("onboarded_date", "merchant_opened_before_tx"),
    }
    for feature, (source, available_feature) in date_sources.items():
        if source not in tx.columns:
            continue
        reference_time = pd.to_datetime(tx[source], errors="coerce", utc=True).dt.tz_convert(None)
        age_days = (tx["_tx_time"] - reference_time).dt.total_seconds() / 86400.0
        if feature in tx.columns:
            tx[feature] = tx[feature].where(tx[feature].notna(), age_days)
        else:
            tx[feature] = age_days
        if available_feature:
            available = (reference_time.notna() & (reference_time <= tx["_tx_time"])).astype(float)
            if available_feature in tx.columns:
                tx[available_feature] = tx[available_feature].where(tx[available_feature].notna(), available)
            else:
                tx[available_feature] = available

    if "kyc_completeness_score" in tx.columns:
        source = pd.to_numeric(tx["kyc_completeness_score"], errors="coerce")
        if "customer_kyc_completeness_score" in tx.columns:
            tx["customer_kyc_completeness_score"] = tx["customer_kyc_completeness_score"].where(
                tx["customer_kyc_completeness_score"].notna(), source
            )
        else:
            tx["customer_kyc_completeness_score"] = source

    return tx


def _db_value_or_none(value: Any) -> Any:
    try:
        return None if pd.isna(value) else value
    except (TypeError, ValueError):
        return value


def _db_datetime_or_none(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None

    parsed = pd.to_datetime(value, errors="coerce", utc=True)
    if pd.isna(parsed):
        raise ValueError(f"Invalid datetime value: {value!r}")
    return parsed.tz_convert(None).to_pydatetime()


def validate_relational_integrity(frames: Dict[str, pd.DataFrame], aml_batch_id: Optional[str] = None) -> Dict[str, Any]:
    """Check referential integrity across uploaded datasets (Customer, Account, Device, Merchant, Transaction)."""
    errors = []
    warnings = []
    summary = {}
    details = {}

    conn = get_raw_connection(include_db=True)
    try:
        with conn.cursor() as cur:
            # 1. Accounts -> Customers
            if "account" in frames and not frames["account"].empty:
                acc_df = frames["account"]
                acc_cust_ids = set(acc_df["customer_id"].dropna().astype(str).str.strip())
                known_cust = set()
                if "customer" in frames and not frames["customer"].empty:
                    known_cust.update(frames["customer"]["customer_id"].dropna().astype(str).str.strip())
                # Query DB for remainder
                cur.execute("SELECT customer_id FROM customers")
                db_cust = {r["customer_id"] for r in cur.fetchall()}
                known_cust.update(db_cust)

                missing_cust = acc_cust_ids - known_cust
                if missing_cust:
                    errors.append(f"Relasi Customer → Account gagal: {len(missing_cust)} customer_id pada Accounts tidak ditemukan di Customer master (contoh: {list(missing_cust)[:3]}).")
                    details["missing_customer_ids"] = list(missing_cust)[:5]
                summary["customer_to_account_ok"] = len(missing_cust) == 0

            # 2. Transactions -> Accounts, Devices, Merchants
            tx_df = frames.get("transaction")
            if tx_df is None or tx_df.empty:
                tx_df, _, _ = fetch_latest_aml_transactions(aml_batch_id, limit=50000)

            if tx_df is not None and not tx_df.empty:
                # Accounts FK
                if "account_id" in tx_df.columns:
                    tx_acc_ids = set(tx_df["account_id"].dropna().astype(str).str.strip())
                    known_acc = set()
                    if "account" in frames and not frames["account"].empty:
                        known_acc.update(frames["account"]["account_id"].dropna().astype(str).str.strip())
                    cur.execute("SELECT account_id FROM accounts")
                    known_acc.update({r["account_id"] for r in cur.fetchall()})

                    missing_acc = tx_acc_ids - known_acc
                    if missing_acc:
                        errors.append(f"Relasi Account → Transaction gagal: {len(missing_acc)} account_id pada transaksi tidak ditemukan di Accounts master (contoh: {list(missing_acc)[:3]}).")
                        details["missing_account_ids"] = list(missing_acc)[:5]
                    summary["account_to_transaction_ok"] = len(missing_acc) == 0

                # Devices FK
                if "device_id" in tx_df.columns:
                    valid_devs = tx_df["device_id"].dropna().astype(str).str.strip()
                    valid_devs = valid_devs[~valid_devs.isin(["", "None", "nan", "DEV-DEFAULT"])]
                    if not valid_devs.empty:
                        tx_dev_ids = set(valid_devs)
                        known_dev = set()
                        if "device" in frames and not frames["device"].empty:
                            known_dev.update(frames["device"]["device_id"].dropna().astype(str).str.strip())
                        cur.execute("SELECT device_id FROM devices")
                        known_dev.update({r["device_id"] for r in cur.fetchall()})

                        missing_dev = tx_dev_ids - known_dev
                        if missing_dev:
                            if "device" in frames:
                                errors.append(f"Relasi Transaction → Device gagal: {len(missing_dev)} device_id pada transaksi tidak ditemukan di Devices master (contoh: {list(missing_dev)[:3]}).")
                            else:
                                warnings.append(f"{len(missing_dev)} device_id pada transaksi belum terdaftar di Devices master.")
                            details["missing_device_ids"] = list(missing_dev)[:5]
                        summary["transaction_to_device_ok"] = len(missing_dev) == 0
                    else:
                        summary["transaction_to_device_ok"] = True

                # Merchants FK
                if "merchant_id" in tx_df.columns:
                    valid_mers = tx_df["merchant_id"].dropna().astype(str).str.strip()
                    valid_mers = valid_mers[~valid_mers.isin(["", "None", "nan", "MER-DEFAULT"])]
                    if not valid_mers.empty:
                        tx_mer_ids = set(valid_mers)
                        known_mer = set()
                        if "merchant" in frames and not frames["merchant"].empty:
                            known_mer.update(frames["merchant"]["merchant_id"].dropna().astype(str).str.strip())
                        cur.execute("SELECT merchant_id FROM merchants")
                        known_mer.update({r["merchant_id"] for r in cur.fetchall()})

                        missing_mer = tx_mer_ids - known_mer
                        if missing_mer:
                            if "merchant" in frames:
                                errors.append(f"Relasi Transaction → Merchant gagal: {len(missing_mer)} merchant_id pada transaksi tidak ditemukan di Merchants master (contoh: {list(missing_mer)[:3]}).")
                            else:
                                warnings.append(f"{len(missing_mer)} merchant_id pada transaksi belum terdaftar di Merchants master.")
                            details["missing_merchant_ids"] = list(missing_mer)[:5]
                        summary["transaction_to_merchant_ok"] = len(missing_mer) == 0
                    else:
                        summary["transaction_to_merchant_ok"] = True
    finally:
        conn.close()

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "summary": summary,
        "details": details
    }


def compute_risk_level(score: float) -> str:
    if score >= 0.80:
        return "CRITICAL"
    elif score >= 0.60:
        return "HIGH"
    elif score >= 0.30:
        return "MEDIUM"
    return "LOW"


def priority_from_level(level: str) -> str:
    lvl = level.upper()
    if lvl == "CRITICAL": return "Critical"
    if lvl == "HIGH": return "High"
    if lvl == "MEDIUM": return "Medium"
    return "Low"


def execute_fraud_pipeline(
    frames: Dict[str, pd.DataFrame],
    user_id: Optional[str] = None,
    batch_id: Optional[str] = None,
    dataset_name: str = "Fraud Dataset Batch",
    threshold: float = 0.50,
    aml_batch_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute end-to-end relational enrichment, feature engineering, ML prediction, and Alert creation.
    
    Transactions are automatically drawn from the newly uploaded AML transaction dataset in MariaDB,
    while reference entities (Customer, Account/Wallet, Device, Merchant) are ingested and joined.
    """
    t0 = time.time()
    batch_id = batch_id or f"FRD-BATCH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

    frames = {name.lower(): frame.copy() for name, frame in frames.items()}
    for frame in frames.values():
        frame.columns = [str(column).strip().lower() for column in frame.columns]

    source_aml_id = aml_batch_id
    source_aml_name = None

    tx_df = frames.get("transaction")
    if tx_df is None:
        # Automatically pull transactions from the active/latest AML transaction dataset
        tx_df, source_aml_id, source_aml_name = fetch_latest_aml_transactions(aml_batch_id)

    if tx_df is None:
        return {
            "ok": False,
            "error": "Dataset transaksi AML tidak ditemukan di database. Silakan unggah dataset transaksi pada modul AML terlebih dahulu."
        }

    tx_df = tx_df.copy()
    tx_df.columns = [str(column).strip().lower() for column in tx_df.columns]
    validation = validate_single_frame(tx_df, "transaction")
    if not validation["ok"]:
        return {
            "ok": False,
            "error": "Dataset transaksi tidak valid.",
            "details": validation["errors"],
        }

    tx = tx_df.copy()

    # Standardize column names
    col_map = {
        "amount": "amount_idr",
        "amount_original": "amount_idr",
        "transaction_time": "value_datetime_utc",
        "created_at": "value_datetime_utc",
        "time": "value_datetime_utc",
    }
    for old_col, new_col in col_map.items():
        if new_col not in tx.columns and old_col in tx.columns:
            tx[new_col] = tx[old_col]

    tx["transaction_id"] = tx["transaction_id"].astype(str).str.strip()
    tx["account_id"] = tx["account_id"].astype(str).str.strip()
    tx["amount_idr"] = pd.to_numeric(tx["amount_idr"], errors="coerce").fillna(0.0)

    # Date parsing
    if "value_datetime_utc" in tx.columns and tx["value_datetime_utc"].notna().any():
        parsed_dt = pd.to_datetime(tx["value_datetime_utc"], errors="coerce", utc=True)
        tx["_tx_time"] = parsed_dt.dt.tz_convert(None) if hasattr(parsed_dt, "dt") else parsed_dt
    elif "transaction_time" in tx.columns and tx["transaction_time"].notna().any():
        parsed_dt = pd.to_datetime(tx["transaction_time"], errors="coerce", utc=True)
        tx["_tx_time"] = parsed_dt.dt.tz_convert(None) if hasattr(parsed_dt, "dt") else parsed_dt
    else:
        tx["_tx_time"] = pd.Series([pd.Timestamp.now()] * len(tx), index=tx.index)

    now_dt = pd.Timestamp.now()
    tx["_tx_time"] = pd.to_datetime(tx["_tx_time"], errors="coerce").fillna(now_dt)
    tx["value_datetime_utc"] = tx["_tx_time"].dt.strftime("%Y-%m-%d %H:%M:%S")
    if "direction" not in tx.columns:
        tx["direction"] = "OUT"
    else:
        tx["direction"] = tx["direction"].fillna("OUT")
    tx["_source_order"] = np.arange(len(tx))
    from backend.services.training_data import add_history_features

    tx = add_history_features(tx)
    tx = tx.sort_values("_source_order", kind="mergesort").drop(columns=["_source_order"])

    conn = get_raw_connection(include_db=True)
    try:
        with conn.cursor() as cur:
            # 1. Upsert uploaded reference tables if provided
            if "customer" in frames and not frames["customer"].empty:
                c_df = frames["customer"].copy()
                for col in ["customer_id", "full_name", "kyc_status", "occupation", "income_band", "nationality", "customer_status", "onboarding_date"]:
                    if col not in c_df.columns: c_df[col] = None

                def _safe_cust_score(val):
                    try:
                        if val is None or pd.isna(val):
                            return 90.0
                        return float(val)
                    except (ValueError, TypeError):
                        return 90.0

                cust_rows = [(str(r.get("customer_id")), str(r.get("full_name") or ""), str(r.get("occupation") or ""),
                              str(r.get("income_band") or ""), str(r.get("nationality") or "ID"), str(r.get("kyc_status") or "VERIFIED"),
                              _safe_cust_score(r.get("kyc_completeness_score")), str(r.get("customer_status") or "ACTIVE"),
                              _db_datetime_or_none(r.get("onboarding_date")))
                             for r in c_df.to_dict(orient="records")]
                cur.executemany("""
                    INSERT INTO customers (customer_id, full_name, occupation, income_band, nationality, kyc_status, kyc_completeness_score, customer_status, onboarding_date)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE full_name=VALUES(full_name), occupation=VALUES(occupation), kyc_status=VALUES(kyc_status), onboarding_date=VALUES(onboarding_date)
                """, cust_rows)

            if "account" in frames and not frames["account"].empty:
                a_df = frames["account"].copy()
                for col in ["account_id", "customer_id", "account_type", "currency", "owner_type", "status", "opened_date"]:
                    if col not in a_df.columns: a_df[col] = None
                acc_rows = [(str(r.get("account_id")), str(r.get("customer_id") or ""), str(r.get("owner_type") or "individu"),
                              str(r.get("account_type") or "wallet"), str(r.get("currency") or "IDR"), str(r.get("status") or "active"),
                              _db_datetime_or_none(r.get("opened_date")))
                             for r in a_df.to_dict(orient="records")]
                cur.executemany("""
                    INSERT INTO accounts (account_id, customer_id, owner_type, account_type, currency, status, opened_date)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE status=VALUES(status), opened_date=VALUES(opened_date)
                """, acc_rows)

            if "device" in frames and not frames["device"].empty:
                d_df = frames["device"].copy()
                for col in ["device_id", "device_type", "os_family", "app_version", "first_seen", "is_emulator_flag", "is_rooted_flag", "specificity_flag"]:
                    if col not in d_df.columns: d_df[col] = None
                dev_rows = [(str(r.get("device_id")), str(r.get("device_type") or "MOBILE_PHONE"), str(r.get("os_family") or "ANDROID"),
                             str(r.get("app_version") or "4.2.0"), _db_datetime_or_none(r.get("first_seen")),
                             1 if str(r.get("is_emulator_flag")).lower() in ("true","1") else 0,
                             1 if str(r.get("is_rooted_flag")).lower() in ("true","1") else 0, str(r.get("specificity_flag") or "HIGH_SPECIFICITY"))
                            for r in d_df.to_dict(orient="records")]
                cur.executemany("""
                    INSERT INTO devices (device_id, device_type, os_family, app_version, first_seen, is_emulator_flag, is_rooted_flag, specificity_flag)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE app_version=VALUES(app_version), first_seen=VALUES(first_seen)
                """, dev_rows)

            if "merchant" in frames and not frames["merchant"].empty:
                m_df = frames["merchant"].copy()
                for col in [
                    "merchant_id", "merchant_name", "mcc", "mcc_description", "status", "outlet_count",
                    "declared_expected_volume_band", "declared_expected_ticket_band", "onboarded_date",
                    "operating_hours_declared", "mcc_flag",
                ]:
                    if col not in m_df.columns: m_df[col] = None

                def _safe_mcc(val):
                    try:
                        if val is None or pd.isna(val):
                            return 5411
                        return int(float(val))
                    except (ValueError, TypeError):
                        return 5411

                def _safe_outlet(val):
                    try:
                        if val is None or pd.isna(val):
                            return 1
                        return int(float(val))
                    except (ValueError, TypeError):
                        return 1

                mer_rows = [(str(r.get("merchant_id")), str(r.get("merchant_name") or ""), _safe_mcc(r.get("mcc")),
                             str(r.get("mcc_description") or "Retail"), str(r.get("status") or "ACTIVE"), _safe_outlet(r.get("outlet_count")),
                             _db_value_or_none(r.get("declared_expected_volume_band")),
                             _db_value_or_none(r.get("declared_expected_ticket_band")),
                             _db_datetime_or_none(r.get("onboarded_date")),
                             _db_value_or_none(r.get("operating_hours_declared")),
                             _db_value_or_none(r.get("mcc_flag")))
                            for r in m_df.to_dict(orient="records")]
                cur.executemany("""
                    INSERT INTO merchants (
                        merchant_id, merchant_name, mcc, mcc_description, status, outlet_count,
                        declared_expected_volume_band, declared_expected_ticket_band, onboarded_date,
                        operating_hours_declared, mcc_flag
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE status=VALUES(status), mcc=VALUES(mcc), mcc_description=VALUES(mcc_description),
                        declared_expected_volume_band=VALUES(declared_expected_volume_band),
                        declared_expected_ticket_band=VALUES(declared_expected_ticket_band),
                        onboarded_date=VALUES(onboarded_date), operating_hours_declared=VALUES(operating_hours_declared),
                        mcc_flag=VALUES(mcc_flag), outlet_count=VALUES(outlet_count)
                """, mer_rows)

            # 2. Fetch reference data for transactions from DB if not in uploaded frames
            acc_needed = list(set(tx["account_id"].dropna()))
            accounts_db = pd.DataFrame()
            if acc_needed:
                placeholders = ','.join(['%s'] * len(acc_needed[:5000]))
                cur.execute(f"SELECT account_id, customer_id, owner_type, account_type, currency, opened_date FROM accounts WHERE account_id IN ({placeholders})", acc_needed[:5000])
                accounts_db = pd.DataFrame(cur.fetchall())

            # Fallback join references
            if "account" in frames and not frames["account"].empty:
                acc_ref = frames["account"]
            else:
                acc_ref = accounts_db

            cust_needed = list(set(acc_ref["customer_id"].dropna())) if not acc_ref.empty and "customer_id" in acc_ref.columns else []
            customers_db = pd.DataFrame()
            if cust_needed:
                placeholders = ','.join(['%s'] * len(cust_needed[:5000]))
                cur.execute(f"SELECT customer_id, occupation, income_band, nationality, kyc_status, customer_status, kyc_completeness_score, onboarding_date FROM customers WHERE customer_id IN ({placeholders})", cust_needed[:5000])
                customers_db = pd.DataFrame(cur.fetchall())

            cust_ref = frames.get("customer") if ("customer" in frames and not frames["customer"].empty) else customers_db

            device_needed = list(set(tx["device_id"].dropna())) if "device_id" in tx.columns else []
            devices_db = pd.DataFrame()
            if device_needed and ("device" not in frames or frames["device"].empty):
                placeholders = ','.join(['%s'] * len(device_needed[:5000]))
                cur.execute(
                    f"SELECT device_id, device_type, os_family, app_version, first_seen, is_emulator_flag, is_rooted_flag, specificity_flag FROM devices WHERE device_id IN ({placeholders})",
                    device_needed[:5000],
                )
                devices_db = pd.DataFrame(cur.fetchall())
            device_ref = frames.get("device") if ("device" in frames and not frames["device"].empty) else devices_db

            merchant_needed = list(set(tx["merchant_id"].dropna())) if "merchant_id" in tx.columns else []
            merchants_db = pd.DataFrame()
            if merchant_needed and ("merchant" not in frames or frames["merchant"].empty):
                placeholders = ','.join(['%s'] * len(merchant_needed[:5000]))
                cur.execute(
                    f"SELECT merchant_id, mcc, mcc_description, declared_expected_volume_band, declared_expected_ticket_band, onboarded_date, outlet_count, operating_hours_declared, mcc_flag FROM merchants WHERE merchant_id IN ({placeholders})",
                    merchant_needed[:5000],
                )
                merchants_db = pd.DataFrame(cur.fetchall())
            merchant_ref = frames.get("merchant") if ("merchant" in frames and not frames["merchant"].empty) else merchants_db

            # 3. Relational feature engineering
            if not acc_ref.empty:
                tx = tx.merge(acc_ref, on="account_id", how="left", suffixes=("", "_acc"))
            if not cust_ref.empty and "customer_id" in tx.columns:
                tx = tx.merge(cust_ref, on="customer_id", how="left", suffixes=("", "_cust"))

            # Devices
            if not device_ref.empty and "device_id" in tx.columns:
                tx = tx.merge(device_ref, on="device_id", how="left", suffixes=("", "_dev"))

            # Merchants
            if not merchant_ref.empty and "merchant_id" in tx.columns:
                tx = tx.merge(merchant_ref, on="merchant_id", how="left", suffixes=("", "_merch"))

            def _get_num_series(df, col, default):
                if col in df.columns:
                    s = pd.to_numeric(df[col], errors="coerce")
                else:
                    s = pd.Series([np.nan] * len(df), index=df.index, dtype=float)
                if isinstance(default, pd.Series):
                    return s.fillna(default)
                return s.fillna(default)

            tx = _fill_reference_features(tx)
            tx["hour"] = tx["_tx_time"].dt.hour
            tx["day_of_week"] = tx["_tx_time"].dt.dayofweek
            tx["log_amount_idr"] = np.log1p(tx["amount_idr"].clip(lower=0))
            tx["fx_rate_reference"] = _get_num_series(tx, "fx_rate_reference", 1.0)
            tx["account_age_days"] = _get_num_series(tx, "account_age_days", 180.0)
            tx["customer_tenure_days"] = _get_num_series(tx, "customer_tenure_days", 365.0)
            tx["customer_kyc_completeness_score"] = _get_num_series(tx, "kyc_completeness_score", 95.0)
            tx["device_age_days"] = _get_num_series(tx, "device_age_days", 90.0)
            tx["merchant_age_days"] = _get_num_series(tx, "merchant_age_days", 120.0)
            tx["merchant_outlet_count"] = _get_num_series(tx, "outlet_count", 1.0)
            tx["prior_tx_count_1h"] = _get_num_series(tx, "prior_tx_count_1h", 0.0)
            tx["prior_tx_count_24h"] = _get_num_series(tx, "prior_tx_count_24h", 0.0)
            tx["prior_amount_idr_1h"] = _get_num_series(tx, "prior_amount_idr_1h", 0.0)
            tx["prior_amount_idr_24h"] = _get_num_series(tx, "prior_amount_idr_24h", 0.0)
            tx["prior_in_amount_idr_24h"] = _get_num_series(tx, "prior_in_amount_idr_24h", 0.0)
            tx["prior_out_amount_idr_24h"] = _get_num_series(tx, "prior_out_amount_idr_24h", 0.0)
            tx["minutes_since_previous_tx"] = _get_num_series(tx, "minutes_since_previous_tx", 0.0)

            # Default categoricals
            defaults = {
                "direction": "OUT", "currency_original": "IDR", "channel": "MOBILE_APP",
                "transaction_type": "TRANSFER", "counterparty_country": "ID", "source_system_code": "PAYMENT_GATEWAY",
                "account_type": "wallet", "account_currency": "IDR", "account_owner_type": "individu",
                "customer_occupation": "Employee", "customer_income_band": "10-25M", "customer_nationality": "ID",
                "customer_kyc_status": "VERIFIED", "customer_status": "ACTIVE", "device_type": "MOBILE_PHONE",
                "device_os_family": "ANDROID", "device_app_version": "4.2.0", "device_is_emulator_flag": "False",
                "device_is_rooted_flag": "False", "device_specificity_flag": "HIGH_SPECIFICITY",
                "merchant_mcc": 5411, "merchant_mcc_description": "Grocery Stores", "merchant_volume_band": "100K-500K",
                "merchant_ticket_band": "250K-1M", "merchant_operating_hours": "09:00-18:00", "merchant_mcc_flag": "VALID",
                "customer_record_available_at_tx": 0.0, "device_seen_before_tx": 0.0, "merchant_opened_before_tx": 0.0,
            }
            for col, default_val in defaults.items():
                if col not in tx.columns:
                    tx[col] = default_val
                else:
                    tx[col] = tx[col].fillna(default_val)

            # Ensure all 46 features exist in dataframe with correct types
            from backend.aml.random_forest import NUMERIC, CATEGORICAL
            for col in NUMERIC:
                if col not in tx.columns:
                    tx[col] = 0.0
                tx[col] = pd.to_numeric(tx[col], errors="coerce").fillna(0.0).astype(float)

            for col in CATEGORICAL:
                if col not in tx.columns:
                    tx[col] = "UNKNOWN"
                tx[col] = tx[col].fillna("UNKNOWN").astype(str)

            # 4. Load Fraud ML Pipeline
            if not MODEL_PATH.exists():
                return {"ok": False, "error": f"Model Fraud ML tidak ditemukan di {MODEL_PATH}."}

            cur.execute(
                """SELECT rule_id, rule_name, condition_type, threshold_value,
                          parameters_json, score_boost
                   FROM monitoring_rules WHERE enabled = 1"""
            )
            configured_rules = cur.fetchall() or []

            model = joblib.load(MODEL_PATH)
            scores_matrix = model.predict_proba(tx[FRAUD_FEATURES])
            classes = list(model.classes_)
            susp_idx = classes.index(1) if 1 in classes else classes.index(np.int64(1))
            ml_scores = scores_matrix[:, susp_idx]

            # 5. Evaluate Rules Engine & Compute Final Risk
            tx_records = tx.to_dict(orient="records")
            final_scores = []
            final_predictions = []
            final_risk_levels = []
            rules_triggered_list = []
            alert_reasons = []

            for row_dict, ml_score in zip(tx_records, ml_scores):
                rules, rule_score = FraudDetector.evaluate_configured_rules(row_dict, configured_rules)
                # Combine ML probability and rules
                score = max(float(ml_score), float(rule_score))
                level = compute_risk_level(score)
                is_suspicious = (score >= threshold) or (len(rules) > 0)
                pred = "SUSPICIOUS" if is_suspicious else "NORMAL"

                final_scores.append(score)
                final_predictions.append(pred)
                final_risk_levels.append(level)
                rules_triggered_list.append("; ".join(rules) if rules else "NONE")

                reason = ""
                if rules:
                    reason = f"Aturan Fraud Terpicu: {'; '.join(rules)}. Skor risiko ML: {score*100:.1f}%."
                else:
                    reason = f"Prediksi model Fraud Isolation Forest ({score*100:.1f}% skor risiko anomali)."
                alert_reasons.append(reason)

            tx["risk_score"] = final_scores
            tx["prediction"] = final_predictions
            tx["risk_level"] = final_risk_levels

            # 6. Database Insertion
            def _counterparty_id_or_none(value: Any) -> Optional[str]:
                if value is None or pd.isna(value):
                    return None
                counterparty_id = str(value).strip()
                if counterparty_id.lower() in {"", "nan", "none", "null"}:
                    return None
                return counterparty_id

            counterparties_by_id = {}
            for row in tx_records:
                counterparty_id = _counterparty_id_or_none(row.get("counterparty_id"))
                if counterparty_id is None:
                    continue
                country = row.get("counterparty_country")
                if country is None or pd.isna(country) or str(country).strip().lower() in {"", "nan", "none", "null"}:
                    country = "ID"
                else:
                    country = str(country).strip()
                counterparties_by_id.setdefault(
                    counterparty_id,
                    (counterparty_id, country, f"Counterparty {counterparty_id}", "LOW"),
                )

            if counterparties_by_id:
                cur.executemany("""
                    INSERT INTO counterparties (counterparty_id, counterparty_country, counterparty_name, risk_level)
                    VALUES (%s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE counterparty_id=VALUES(counterparty_id)
                """, list(counterparties_by_id.values()))

            # Insert Transactions
            tx_insert_rows = []
            for r in tx_records:
                tx_insert_rows.append((
                    str(r.get("transaction_id")),
                    str(r.get("account_id")),
                    _counterparty_id_or_none(r.get("counterparty_id")),
                    _db_value_or_none(r.get("merchant_id")),
                    _db_value_or_none(r.get("device_id")),
                    str(r.get("direction") or "OUT"),
                    float(r.get("amount_idr") or 0.0),
                    float(r.get("fx_rate_reference") or 1.0),
                    str(r.get("value_datetime_utc")),
                    str(r.get("channel") or "MOBILE_APP"),
                    str(r.get("transaction_type") or "TRANSFER"),
                    str(r.get("counterparty_country") or "ID"),
                    batch_id
                ))
            cur.executemany("""
                INSERT INTO transactions (
                    transaction_id, account_id, counterparty_id, merchant_id, device_id,
                    direction, amount_idr, fx_rate_reference,
                    value_datetime_utc, channel, transaction_type, counterparty_country, batch_id
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    counterparty_id=VALUES(counterparty_id),
                    merchant_id=VALUES(merchant_id),
                    device_id=VALUES(device_id),
                    amount_idr=VALUES(amount_idr),
                    batch_id=VALUES(batch_id)
            """, tx_insert_rows)

            # Insert Fraud Predictions (batch-scoped ID so multi-batch uploads never overwrite batch linkage)
            pred_insert_rows = []
            for r, score, pred, lvl, rules_str in zip(tx_records, final_scores, final_predictions, final_risk_levels, rules_triggered_list):
                tx_id = str(r.get("transaction_id"))
                pid = f"FRD-{batch_id[-12:]}-{uuid.uuid5(uuid.NAMESPACE_URL, tx_id).hex[:20]}"
                pred_insert_rows.append((
                    pid, tx_id, batch_id, pred,
                    float(score), float(score), user_id, lvl, rules_str, "Fraud-IF-1.0"
                ))
            cur.executemany("""
                INSERT INTO fraud_predictions (
                    prediction_id, transaction_id, upload_batch_id, prediction,
                    anomaly_score, risk_score, user_id, risk_level, rules_triggered, model_version
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    upload_batch_id=VALUES(upload_batch_id),
                    anomaly_score=VALUES(anomaly_score),
                    risk_score=VALUES(risk_score),
                    prediction=VALUES(prediction),
                    risk_level=VALUES(risk_level),
                    rules_triggered=VALUES(rules_triggered),
                    user_id=VALUES(user_id),
                    model_version=VALUES(model_version)
            """, pred_insert_rows)

            # Reset previous latest alerts for fraud
            cur.execute("UPDATE alerts SET is_latest = 0 WHERE alert_type = 'FRAUD' AND is_latest = 1")

            # Insert Alerts for flagged transactions
            alert_rows = []
            alerts_created = 0
            for r, score, pred, lvl, reason in zip(tx_records, final_scores, final_predictions, final_risk_levels, alert_reasons):
                if pred == "SUSPICIOUS" or score >= threshold:
                    aid = f"FRD-{batch_id}-{r.get('transaction_id')}"
                    priority = priority_from_level(lvl)
                    pattern = str(r.get("synthetic_pattern") or "FRAUD_SUSPICIOUS")
                    alert_rows.append((
                        aid, str(r.get("transaction_id")), str(r.get("account_id")),
                        "FRAUD", priority, float(score * 100.0), lvl, pred, pattern,
                        float(r.get("amount_idr") or 0.0), "OPEN", "Unassigned", "2h 15m",
                        reason, 1, 1, batch_id, dataset_name, user_id, "FRAUD"
                    ))
                    alerts_created += 1

            if alert_rows:
                cur.executemany("""
                    INSERT INTO alerts (
                        alert_id, transaction_id, account_id, alert_type, priority,
                        risk_score, risk_level, prediction, synthetic_pattern, amount_idr,
                        status, assignee, sla, reason, is_uploaded, is_latest,
                        upload_batch_id, dataset_name, user_id, detection_type
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE 
                        risk_score=VALUES(risk_score), 
                        risk_level=VALUES(risk_level), 
                        priority=VALUES(priority), 
                        upload_batch_id=VALUES(upload_batch_id), 
                        dataset_name=VALUES(dataset_name),
                        is_latest=1
                """, alert_rows)

            # Record in upload_batches
            total_tx = len(tx)
            susp_count = sum(1 for p in final_predictions if p == "SUSPICIOUS")
            norm_count = total_tx - susp_count
            crit_count = sum(1 for l in final_risk_levels if l == "CRITICAL")
            high_count = sum(1 for l in final_risk_levels if l == "HIGH")
            med_count = sum(1 for l in final_risk_levels if l == "MEDIUM")
            low_count = sum(1 for l in final_risk_levels if l == "LOW")

            files_summary_dict = {k: len(v) for k, v in frames.items() if k != "transaction"}
            if source_aml_id:
                files_summary_dict["source_aml_batch"] = source_aml_id
            if source_aml_name:
                files_summary_dict["source_aml_dataset"] = source_aml_name
            files_summary_json = json.dumps(files_summary_dict)

            source_label_summary = f"Fraud ML (transaksi dari AML {source_aml_name or source_aml_id or 'Terkini'}): {susp_count} alerts ({crit_count} Critical, {high_count} High)"

            cur.execute("""
                INSERT INTO upload_batches (
                    batch_id, filename, dataset_name, total_rows, predicted_suspicious,
                    predicted_normal, high_risk, medium_risk, low_risk, source_label_summary,
                    status, upload_type, user_id, files_summary, processed_at,
                    fraud_status, overall_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'PROCESSED', 'FRAUD', %s, %s, NOW(), 'COMPLETED', 'COMPLETED')
                ON DUPLICATE KEY UPDATE
                    status='PROCESSED',
                    total_rows=VALUES(total_rows),
                    fraud_status='COMPLETED',
                    overall_status='COMPLETED'
            """, (
                batch_id, f"{batch_id}.zip", dataset_name, total_tx, susp_count,
                norm_count, high_count + crit_count, med_count, low_count,
                source_label_summary,
                user_id, files_summary_json
            ))

            conn.commit()

        elapsed = round(time.time() - t0, 3)
        return {
            "ok": True,
            "batch_id": batch_id,
            "dataset_name": dataset_name,
            "source_aml_batch_id": source_aml_id,
            "source_aml_dataset_name": source_aml_name or "AML Dataset Terkini",
            "total_transactions": total_tx,
            "fraud_alerts_created": alerts_created,
            "predicted_suspicious": susp_count,
            "predicted_normal": norm_count,
            "risk_breakdown": {
                "critical": crit_count,
                "high": high_count,
                "medium": med_count,
                "low": low_count
            },
            "elapsed_seconds": elapsed,
            "sample_transactions": [
                {
                    "transaction_id": str(r.get("transaction_id")),
                    "account_id": str(r.get("account_id")),
                    "amount_idr": float(r.get("amount_idr") or 0.0),
                    "channel": str(r.get("channel") or "MOBILE_APP"),
                    "fraud_score": float(round(score, 4)),
                    "risk_level": lvl,
                    "prediction": pred,
                    "rules_triggered": rules,
                }
                for r, score, lvl, pred, rules in list(zip(
                    tx_records,
                    final_scores,
                    final_risk_levels,
                    final_predictions,
                    rules_triggered_list,
                ))[:15]
            ],
            "sample_alerts": [
                {
                    "alert_id": f"FRD-{r.get('transaction_id')}",
                    "transaction_id": str(r.get("transaction_id")),
                    "account_id": str(r.get("account_id")),
                    "amount_idr": float(r.get("amount_idr") or 0.0),
                    "channel": str(r.get("channel") or "MOBILE_APP"),
                    "risk_score": float(round(score * 100.0, 1)),
                    "fraud_score": float(round(score, 4)),
                    "risk_level": lvl,
                    "prediction": pred,
                    "reason": reason,
                    "rules_triggered": str(r.get("synthetic_pattern") or "FRAUD_ANOMALY")
                }
                for r, score, pred, lvl, reason in [
                    item for item in zip(tx_records, final_scores, final_predictions, final_risk_levels, alert_reasons)
                    if item[2] == "SUSPICIOUS" or item[1] >= threshold
                ][:15]
            ]
        }
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": f"Gagal memproses batch Fraud: {type(exc).__name__}: {exc}"}
    finally:
        conn.close()
