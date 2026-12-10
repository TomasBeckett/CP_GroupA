"""FCIP Dataset & Staging Service.

Handles loading reference data (accounts, customers, devices, merchants),
scoring and integrating uploaded datasets with Random Forest pipelines,
staging uploads registry, and synthetic dummy data generation.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

import numpy as np
import pandas as pd

from backend.aml.random_forest import (
    FEATURES,
    NUMERIC,
    CATEGORICAL,
    compute_risk_level,
    prepare_aml_features,
)
from backend.config.paths import (
    DATASET_DIR,
    STAGING_DIR,
    REGISTRY_PATH,
    SCORED_PATH,
    ACCOUNT_FILE,
    CUSTOMER_FILE,
    DEVICE_FILE,
    MERCHANT_FILE,
)
from backend.services.ml_service import get_model, get_models, load_scored
from backend.services.training_data import (
    HISTORY_FEATURE_COLUMNS,
    compute_batch_history_features,
    fetch_reference_tables_from_db,
)
from backend.utils.db import get_db_cursor

_REF_DATA: Optional[Dict[str, pd.DataFrame]] = None

ALLOWED_LABELS = {"NORMAL", "SUSPICIOUS", "EDGE_CASE", "FRAUD", "AML", "HIGH_RISK", "LOW_RISK"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


def get_ref_data() -> Dict[str, pd.DataFrame]:
    """Loads and caches reference tables: accounts, customers, devices, and merchants."""
    global _REF_DATA
    if _REF_DATA is not None:
        return _REF_DATA

    ref: Dict[str, pd.DataFrame] = {}
    try:
        acc = pd.read_csv(ACCOUNT_FILE, low_memory=False) if ACCOUNT_FILE.exists() else pd.DataFrame()
        cust = pd.read_csv(CUSTOMER_FILE, low_memory=False) if CUSTOMER_FILE.exists() else pd.DataFrame()
        dev = pd.read_csv(DEVICE_FILE, low_memory=False) if DEVICE_FILE.exists() else pd.DataFrame()
        mer = pd.read_csv(MERCHANT_FILE, low_memory=False) if MERCHANT_FILE.exists() else pd.DataFrame()

        for frame, cols in [
            (acc, ["account_id", "customer_id"]),
            (cust, ["customer_id"]),
            (dev, ["device_id"]),
            (mer, ["merchant_id"]),
        ]:
            for col in cols:
                if col in frame.columns:
                    frame[col] = frame[col].astype("string").str.strip()

        ref["accounts"] = acc
        ref["customers"] = cust
        ref["devices"] = dev
        ref["merchants"] = mer
    except Exception as exc:
        print(f"Warning: Gagal memuat tabel referensi FCIP: {exc}")
        ref = {
            "accounts": pd.DataFrame(),
            "customers": pd.DataFrame(),
            "devices": pd.DataFrame(),
            "merchants": pd.DataFrame(),
        }

    _REF_DATA = ref
    return _REF_DATA


def _read_local_registry() -> List[Dict[str, Any]]:
    if not REGISTRY_PATH.exists():
        return []
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def read_registry() -> List[Dict[str, Any]]:
    """Read dataset registry from PostgreSQL upload_batches with local JSON fallback."""
    rows: List[Dict[str, Any]] = []
    seen_ids = set()

    try:
        from backend.config.settings import MYSQL_AVAILABLE

        if MYSQL_AVAILABLE:
            with get_db_cursor(commit=False) as cur:
                cur.execute(
                    """
                    SELECT batch_id, filename, dataset_name, total_rows, status,
                           upload_type, user_id, files_summary, created_at,
                           fraud_status, aml_status, overall_status,
                           received_rows, quarantined_rows, quarantine_summary
                    FROM public.upload_batches
                    ORDER BY created_at DESC
                    LIMIT 100
                    """
                )
                for row in cur.fetchall() or []:
                    batch_id = str(row.get("batch_id") or "")
                    if not batch_id:
                        continue
                    seen_ids.add(batch_id)
                    upload_type = str(row.get("upload_type") or "AML").upper()
                    status = str(row.get("overall_status") or row.get("status") or "COMPLETED").upper()
                    quarantined_cnt = int(row.get("quarantined_rows") or 0)
                    files_raw = row.get("files_summary")
                    total_files = 1
                    if isinstance(files_raw, str) and files_raw.strip().startswith("["):
                        try:
                            total_files = max(1, len(json.loads(files_raw)))
                        except Exception:
                            total_files = 5 if upload_type in {"DUAL", "FRAUD"} else 1
                    elif upload_type in {"DUAL", "FRAUD"}:
                        total_files = 5
                    created_val = row.get("created_at")
                    uploaded_at = created_val.isoformat() if hasattr(created_val, "isoformat") else str(created_val or "")
                    rows.append({
                        "dataset_id": batch_id,
                        "upload_id": batch_id,
                        "dataset_name": row.get("dataset_name") or row.get("filename") or batch_id,
                        "dataset_type": upload_type,
                        "category": upload_type,
                        "filename": row.get("filename") or batch_id,
                        "total_files": total_files,
                        "rows": int(row.get("total_rows") or 0),
                        "accepted_rows": int(row.get("total_rows") or 0),
                        "received_rows": int(row.get("received_rows") or row.get("total_rows") or 0),
                        "quarantined_rows": quarantined_cnt,
                        "quality_summary": row.get("quarantine_summary") or {},
                        "quarantine_filename": f"{batch_id}_quarantine.csv" if quarantined_cnt > 0 else None,
                        "quarantine_url": f"/api/datasets/{batch_id}/quarantine" if quarantined_cnt > 0 else None,
                        "uploaded_at": uploaded_at,
                        "user_id": row.get("user_id") or "Admin",
                        "processing_status": status,
                        "aml_status": str(row.get("aml_status") or status).upper(),
                        "fraud_status": str(row.get("fraud_status") or status).upper(),
                    })
    except Exception:
        pass

    if not os.getenv("VERCEL") or not rows:
        for item in _read_local_registry():
            did = str(item.get("dataset_id") or item.get("upload_id") or "")
            if did and did not in seen_ids:
                seen_ids.add(did)
                rows.append(item)
    return rows


def write_registry(rows: List[Dict[str, Any]]) -> None:
    """Save dataset registry locally when persistent filesystem is available."""
    if os.getenv("VERCEL"):
        return
    STAGING_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")


def persist_scored_upload(new_scored: pd.DataFrame) -> None:
    """Prepend newly scored rows to the local scored-transaction CSV outside ephemeral serverless."""
    if os.getenv("VERCEL"):
        return
    try:
        existing_df = load_scored()
    except FileNotFoundError:
        existing_df = pd.DataFrame()
    if "is_latest" in existing_df.columns:
        existing_df["is_latest"] = False
    if existing_df.empty:
        combined = new_scored.copy()
    else:
        combined = pd.concat([new_scored, existing_df], ignore_index=True)
    combined = combined.drop_duplicates(subset=["transaction_id"], keep="first")
    SCORED_PATH.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(SCORED_PATH, index=False)
    load_scored(force_reload=True)


def update_dataset_registry(dataset_id: str, **updates: Any) -> None:
    """Update fields for a specific dataset ID in PostgreSQL and local registry."""
    try:
        from backend.config.settings import MYSQL_AVAILABLE

        if MYSQL_AVAILABLE and "processing_status" in updates:
            new_status = str(updates["processing_status"]).upper()
            with get_db_cursor(commit=True) as cur:
                cur.execute(
                    """
                    UPDATE public.upload_batches
                    SET status = %s,
                        overall_status = %s,
                        processed_at = COALESCE(processed_at, NOW())
                    WHERE batch_id = %s
                    """,
                    (new_status, new_status, dataset_id),
                )
    except Exception:
        pass

    registry = _read_local_registry()
    for item in registry:
        if item.get("dataset_id") == dataset_id:
            item.update(updates)
            break
    write_registry(registry)


def score_and_integrate_dataset(
    upload_df: pd.DataFrame,
    dataset_id: Optional[str] = None,
    dataset_name: Optional[str] = None,
    persist: bool = True,
    ref_frames: Optional[Dict[str, pd.DataFrame]] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Processes features, predicts risk with Random Forest, and prepends to the scored dataset."""
    model, load_error, aml_model, _ = get_models()
    if model is None and aml_model is None:
        raise ValueError(load_error or "Model Random Forest belum dimuat atau belum siap.")

    upload = upload_df.copy()
    upload.columns = [str(c).strip() for c in upload.columns]

    if "transaction_id" not in upload.columns or upload["transaction_id"].isna().all():
        upload["transaction_id"] = [f"TX-UPLOAD-{uuid.uuid4().hex[:8].upper()}" for _ in range(len(upload))]
    else:
        upload["transaction_id"] = upload["transaction_id"].astype(str).str.strip()

    if "account_id" not in upload.columns:
        upload["account_id"] = "ACC-UNKNOWN"
    else:
        upload["account_id"] = upload["account_id"].astype(str).str.strip()

    if "merchant_id" not in upload.columns:
        upload["merchant_id"] = "MER-DEFAULT"
    else:
        upload["merchant_id"] = upload["merchant_id"].astype(str).str.strip()

    if "device_id" not in upload.columns:
        upload["device_id"] = "DEV-DEFAULT"
    else:
        upload["device_id"] = upload["device_id"].astype(str).str.strip()

    time_col = None
    for candidate in ["value_datetime_utc", "transaction_time", "transaction_timestamp", "created_at"]:
        if candidate in upload.columns:
            time_col = candidate
            break

    if time_col:
        upload["_tx_time"] = pd.to_datetime(upload[time_col], errors="coerce", utc=True).dt.tz_convert(None)
    else:
        upload["_tx_time"] = pd.NaT

    upload["_tx_time"] = upload["_tx_time"].fillna(datetime.now(timezone.utc).replace(tzinfo=None))

    amt_col = None
    for candidate in ["amount_idr", "amount", "amount_original"]:
        if candidate in upload.columns:
            amt_col = candidate
            break

    if amt_col:
        upload["amount_idr"] = pd.to_numeric(upload[amt_col], errors="coerce").fillna(0.0)
    else:
        upload["amount_idr"] = 0.0

    fx_rate = upload["fx_rate_reference"] if "fx_rate_reference" in upload.columns else pd.Series(1.0, index=upload.index)
    upload["fx_rate_reference"] = pd.to_numeric(fx_rate, errors="coerce").fillna(1.0)
    upload["hour"] = upload["_tx_time"].dt.hour.fillna(12).astype(int)
    upload["day_of_week"] = upload["_tx_time"].dt.dayofweek.fillna(0).astype(int)
    upload["log_amount_idr"] = np.log1p(upload["amount_idr"].clip(lower=0))

    already_has_features = all(f in upload.columns for f in FEATURES)
    if model is None and aml_model is not None:
        # AML inference uses transaction-level fields and does not depend on
        # the optional reference tables used by the legacy FCIP model.
        feat_df = None
    elif already_has_features:
        feat_df = upload.copy()
    else:
        supplied = ref_frames or {}
        db_ref = fetch_reference_tables_from_db(upload)
        accounts = supplied.get("account") if supplied.get("account") is not None and not supplied["account"].empty else db_ref.get("accounts", pd.DataFrame())
        customers = supplied.get("customer") if supplied.get("customer") is not None and not supplied["customer"].empty else db_ref.get("customers", pd.DataFrame())
        devices = supplied.get("device") if supplied.get("device") is not None and not supplied["device"].empty else db_ref.get("devices", pd.DataFrame())
        merchants = supplied.get("merchant") if supplied.get("merchant") is not None and not supplied["merchant"].empty else db_ref.get("merchants", pd.DataFrame())

        if accounts.empty or customers.empty or devices.empty or merchants.empty:
            fallback_ref = get_ref_data()
            if accounts.empty:
                accounts = fallback_ref.get("accounts", pd.DataFrame())
            if customers.empty:
                customers = fallback_ref.get("customers", pd.DataFrame())
            if devices.empty:
                devices = fallback_ref.get("devices", pd.DataFrame())
            if merchants.empty:
                merchants = fallback_ref.get("merchants", pd.DataFrame())

        acct_cols = ["account_id", "customer_id", "owner_type", "account_type", "currency", "opened_date"]
        if not accounts.empty and "account_id" in accounts.columns:
            tx = upload.merge(
                accounts[[c for c in acct_cols if c in accounts.columns]].drop_duplicates(subset=["account_id"]),
                on="account_id",
                how="left",
                suffixes=("", "_account"),
            )
        else:
            tx = upload.copy()

        cust_cols = [
            "customer_id", "occupation", "income_band", "nationality",
            "kyc_status", "customer_status", "kyc_completeness_score", "onboarding_date"
        ]
        if not customers.empty and "customer_id" in customers.columns and "customer_id" in tx.columns:
            tx = tx.merge(
                customers[[c for c in cust_cols if c in customers.columns]].drop_duplicates(subset=["customer_id"]),
                on="customer_id",
                how="left",
                suffixes=("", "_customer"),
            )
        if not devices.empty and "device_id" in devices.columns and "device_id" in tx.columns:
            tx = tx.merge(
                devices.drop_duplicates(subset=["device_id"]),
                on="device_id",
                how="left",
                suffixes=("", "_device"),
            )
        if not merchants.empty and "merchant_id" in merchants.columns and "merchant_id" in tx.columns:
            tx = tx.merge(
                merchants.drop_duplicates(subset=["merchant_id"]),
                on="merchant_id",
                how="left",
                suffixes=("", "_merchant"),
            )

        opened = pd.to_datetime(tx.get("opened_date"), errors="coerce")
        onboarding = pd.to_datetime(tx.get("onboarding_date"), errors="coerce")
        first_seen = pd.to_datetime(tx.get("first_seen"), errors="coerce", utc=True).dt.tz_convert(None)
        merchant_onboarded = pd.to_datetime(tx.get("onboarded_date"), errors="coerce")

        tx["account_age_days"] = (tx["_tx_time"] - opened).dt.total_seconds() / 86400.0
        tx["customer_tenure_days"] = (tx["_tx_time"] - onboarding).dt.total_seconds() / 86400.0
        tx["customer_kyc_completeness_score"] = pd.to_numeric(tx.get("kyc_completeness_score"), errors="coerce")
        tx["device_age_days"] = (tx["_tx_time"] - first_seen).dt.total_seconds() / 86400.0
        tx["merchant_age_days"] = (tx["_tx_time"] - merchant_onboarded).dt.total_seconds() / 86400.0
        tx["merchant_outlet_count"] = pd.to_numeric(tx.get("outlet_count"), errors="coerce")
        tx["customer_record_available_at_tx"] = ((onboarding.notna()) & (onboarding <= tx["_tx_time"])).astype(float)
        tx["device_seen_before_tx"] = ((first_seen.notna()) & (first_seen <= tx["_tx_time"])).astype(float)
        tx["merchant_opened_before_tx"] = ((merchant_onboarded.notna()) & (merchant_onboarded <= tx["_tx_time"])).astype(float)

        if not all(h in tx.columns for h in HISTORY_FEATURE_COLUMNS):
            tx = compute_batch_history_features(tx)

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
            "merchant_mcc_description": "mcc_description",
            "merchant_volume_band": "declared_expected_volume_band",
            "merchant_ticket_band": "declared_expected_ticket_band",
            "merchant_operating_hours": "operating_hours_declared",
            "merchant_mcc_flag": "mcc_flag",
        }
        for feat, src in mapping.items():
            if feat not in tx.columns:
                tx[feat] = tx[src] if src in tx.columns else np.nan

        feat_df = tx

    if feat_df is not None:
        for col in NUMERIC:
            feat_df[col] = pd.to_numeric(feat_df.get(col), errors="coerce")
        for col in CATEGORICAL:
            if col in feat_df.columns:
                feat_df[col] = feat_df[col].where(feat_df[col].notna(), np.nan)
            else:
                feat_df[col] = np.nan

    if model is None and aml_model is not None:
        aml_X = prepare_aml_features(upload)
        model_features = getattr(aml_model, "feature_names_in_", None)
        if model_features is not None:
            aml_X = aml_X.reindex(columns=model_features)
        aml_classes = list(aml_model.classes_)
        aml_susp_idx = aml_classes.index(1) if 1 in aml_classes else aml_classes.index(np.int64(1))
        probabilities = aml_model.predict_proba(aml_X)[:, aml_susp_idx]
        decision_threshold = float(getattr(aml_model, "decision_threshold_", 0.5))
    elif model is not None:
        classes = list(model.classes_)
        suspicious_idx = classes.index(1) if 1 in classes else classes.index(np.int64(1))
        probabilities = model.predict_proba(feat_df[FEATURES])[:, suspicious_idx]
        decision_threshold = float(getattr(model, "decision_threshold_", 0.5))
    else:
        raise ValueError("Model AML v3 dan model legacy tidak tersedia.")

    def text_column(column: str, default: str) -> pd.Series:
        values = upload[column] if column in upload.columns else pd.Series(default, index=upload.index)
        return values.fillna(default).astype(str)

    direction_val = text_column("direction", "OUT")
    tx_type_val = text_column("transaction_type", "TRANSFER")
    channel_val = text_column("channel", "MOBILE_APP")
    source_label_val = text_column(
        "scenario_label" if "scenario_label" in upload.columns else "source_label",
        "NEW_UPLOAD",
    )
    pattern_val = text_column("synthetic_pattern", "BATCH_UPLOAD")

    cur_time_iso = datetime.now(timezone.utc).isoformat()
    new_scored = pd.DataFrame({
        "transaction_id": upload["transaction_id"].astype(str),
        "account_id": upload["account_id"].astype(str),
        "customer_id": upload["customer_id"].astype("string") if "customer_id" in upload.columns else pd.Series(pd.NA, index=upload.index, dtype="string"),
        "merchant_id": upload["merchant_id"].astype(str),
        "counterparty_id": upload["counterparty_id"].astype("string") if "counterparty_id" in upload.columns else pd.Series(pd.NA, index=upload.index, dtype="string"),
        "device_id": upload["device_id"].astype("string"),
        "transaction_time": upload["_tx_time"].dt.strftime("%Y-%m-%d %H:%M:%S"),
        "amount_idr": upload["amount_idr"],
        "direction": direction_val,
        "transaction_type": tx_type_val,
        "channel": channel_val,
        "source_label": source_label_val,
        "synthetic_pattern": pattern_val,
        "risk_score": probabilities,
        "risk_percent": np.round(probabilities * 100, 2),
        "risk_level": [compute_risk_level(s) for s in probabilities],
        "prediction": np.where(probabilities >= decision_threshold, "SUSPICIOUS", "NORMAL"),
        "is_edge_case": source_label_val.str.upper().eq("EDGE_CASE"),
        "is_heldout_test_period": False,
        "is_uploaded": True,
        "is_latest": True,
        "dataset_id": dataset_id or uuid.uuid4().hex[:12],
        "dataset_name": dataset_name or "Batch Upload Terkini",
        "uploaded_at": cur_time_iso,
    })

    if persist:
        persist_scored_upload(new_scored)

    susp_mask = new_scored["prediction"] == "SUSPICIOUS"
    stats = {
        "total_rows": int(len(new_scored)),
        "predicted_suspicious": int(susp_mask.sum()),
        "predicted_normal": int((new_scored["prediction"] == "NORMAL").sum()),
        "high_risk": int((new_scored["risk_score"] >= 0.8).sum()),
        "medium_risk": int(((new_scored["risk_score"] >= 0.5) & (new_scored["risk_score"] < 0.8)).sum()),
        "low_risk": int((new_scored["risk_score"] < 0.5).sum()),
        "accounts_with_alerts": int(new_scored.loc[susp_mask, "account_id"].nunique()) if "account_id" in new_scored else int(susp_mask.sum()),
    }
    return new_scored, stats


def process_staged_dataset(dataset_id: str) -> Dict[str, Any]:
    """Retry AML scoring for a previously staged single-file upload."""
    try:
        entry = next((item for item in read_registry() if item.get("dataset_id") == dataset_id), None)
        if entry is None:
            return {"ok": False, "error": "Dataset tidak ditemukan di riwayat upload."}

        filename = entry.get("filename")
        if not isinstance(filename, str) or not filename or Path(filename).name != filename:
            return {"ok": False, "error": "File staging dataset tidak valid."}

        staged_path = STAGING_DIR / filename
        if not staged_path.is_file():
            return {"ok": False, "error": "File staging dataset tidak ditemukan."}

        if staged_path.suffix.lower() == ".csv":
            frame = pd.read_csv(staged_path, low_memory=False)
        elif staged_path.suffix.lower() in {".xlsx", ".xls"}:
            frame = pd.read_excel(staged_path, engine="openpyxl")
        else:
            return {"ok": False, "error": "Format file staging tidak didukung."}

        _, stats = score_and_integrate_dataset(
            frame,
            dataset_id=dataset_id,
            dataset_name=str(entry.get("dataset_name") or "Batch Upload Terkini"),
        )
        return {
            "ok": True,
            "scoring_stats": stats,
        }
    except Exception as exc:
        return {"ok": False, "error": f"Gagal memproses dataset staging: {type(exc).__name__}: {exc}"}


def generate_dummy_batch() -> List[Dict[str, Any]]:
    """Generates synthetic transactions with valid foreign keys for end-to-end testing."""
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    now_iso = datetime.now(timezone.utc).isoformat()

    return [
        {
            'transaction_id': f'TXN-BATCH-{batch_id}-001',
            'source_transaction_reference': f'REF-AML-{batch_id}-001',
            'idempotency_key': f'IDEM-{batch_id}-001',
            'source_system_code': 'PAYMENT_GATEWAY',
            'account_id': 'ACC-000101',
            'entity_id': 'ENT-000101',
            'counterparty_id': 'CP-000101',
            'merchant_id': 'MER-000010',
            'device_id': 'DEV-000010',
            'direction': 'OUT',
            'amount_original': 450000000.0,
            'currency_original': 'IDR',
            'amount_idr': 450000000.0,
            'fx_rate_reference': 1.0,
            'value_datetime_utc': now_iso,
            'business_date': date_str,
            'channel': 'WEB_PORTAL',
            'transaction_type': 'TRANSFER',
            'counterparty_country': 'SG',
            'ip_address': '103.20.10.1',
            'status_from_source': 'SUCCESS',
            'batch_id': f'BATCH-{batch_id}',
            'late_arrival_flag': False,
            'lag_days': 0,
            'created_at': now_iso,
            'synthetic_pattern': 'STRUCTURING',
            'scenario_label': 'SUSPICIOUS'
        },
        {
            'transaction_id': f'TXN-BATCH-{batch_id}-002',
            'source_transaction_reference': f'REF-AML-{batch_id}-002',
            'idempotency_key': f'IDEM-{batch_id}-002',
            'source_system_code': 'WALLET_CORE',
            'account_id': 'ACC-000102',
            'entity_id': 'ENT-000102',
            'counterparty_id': 'CP-000102',
            'merchant_id': 'MER-000011',
            'device_id': 'DEV-000011',
            'direction': 'OUT',
            'amount_original': 250000.0,
            'currency_original': 'IDR',
            'amount_idr': 250000.0,
            'fx_rate_reference': 1.0,
            'value_datetime_utc': now_iso,
            'business_date': date_str,
            'channel': 'MOBILE_APP',
            'transaction_type': 'QRIS',
            'counterparty_country': 'ID',
            'ip_address': '182.253.10.22',
            'status_from_source': 'SUCCESS',
            'batch_id': f'BATCH-{batch_id}',
            'late_arrival_flag': False,
            'lag_days': 0,
            'created_at': now_iso,
            'synthetic_pattern': 'NORMAL_RETAIL',
            'scenario_label': 'NORMAL'
        },
        {
            'transaction_id': f'TXN-BATCH-{batch_id}-003',
            'source_transaction_reference': f'REF-AML-{batch_id}-003',
            'idempotency_key': f'IDEM-{batch_id}-003',
            'source_system_code': 'CARD_SWITCH',
            'account_id': 'ACC-000103',
            'entity_id': 'ENT-000103',
            'counterparty_id': 'CP-000103',
            'merchant_id': 'MER-000012',
            'device_id': 'DEV-000012',
            'direction': 'OUT',
            'amount_original': 95000000.0,
            'currency_original': 'IDR',
            'amount_idr': 95000000.0,
            'fx_rate_reference': 1.0,
            'value_datetime_utc': now_iso,
            'business_date': date_str,
            'channel': 'ATM',
            'transaction_type': 'WITHDRAWAL',
            'counterparty_country': 'ID',
            'ip_address': '10.0.12.5',
            'status_from_source': 'SUCCESS',
            'batch_id': f'BATCH-{batch_id}',
            'late_arrival_flag': False,
            'lag_days': 0,
            'created_at': now_iso,
            'synthetic_pattern': 'RAPID_MOVEMENT',
            'scenario_label': 'SUSPICIOUS'
        }
    ]
