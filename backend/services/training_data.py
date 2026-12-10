"""Shared Relational Dataset Loader & History Feature Engineering for FCIP Training Pipelines."""
from __future__ import annotations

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
        group = df.loc[idx]
        valid_time = group["_tx_time"].notna().to_numpy()
        if not valid_time.any():
            continue
        pos = positions.loc[idx].to_numpy(dtype=int)[valid_time]
        times = (
            group["_tx_time"].to_numpy(dtype="datetime64[ns]")[valid_time]
            .astype(np.int64)
            / 1e9
        )
        amounts = pd.to_numeric(group["amount_idr"], errors="coerce").fillna(0).to_numpy(dtype=float)[valid_time]
        directions = group["direction"].astype(str).str.upper().to_numpy()[valid_time]
        row_numbers = np.arange(len(times))
        left1 = np.searchsorted(times, times - 3600, side="left")
        left24 = np.searchsorted(times, times - 86400, side="left")
        prefix_all = np.concatenate(([0.0], np.cumsum(amounts)))
        prefix_in = np.concatenate(([0.0], np.cumsum(np.where(directions == "IN", amounts, 0.0))))
        prefix_out = np.concatenate(([0.0], np.cumsum(np.where(directions == "OUT", amounts, 0.0))))
        results["prior_tx_count_1h"][pos] = np.maximum(0, row_numbers - left1)
        results["prior_tx_count_24h"][pos] = np.maximum(0, row_numbers - left24)
        results["prior_amount_idr_1h"][pos] = prefix_all[row_numbers] - prefix_all[left1]
        results["prior_amount_idr_24h"][pos] = prefix_all[row_numbers] - prefix_all[left24]
        results["prior_in_amount_idr_24h"][pos] = prefix_in[row_numbers] - prefix_in[left24]
        results["prior_out_amount_idr_24h"][pos] = prefix_out[row_numbers] - prefix_out[left24]
        if len(times) > 1:
            results["minutes_since_previous_tx"][pos[1:]] = np.maximum(
                0.0, np.diff(times) / 60.0
            )
    for col, vals in results.items():
        df[col] = vals
    return df


HISTORY_FEATURE_COLUMNS = [
    "prior_tx_count_1h",
    "prior_tx_count_24h",
    "prior_amount_idr_1h",
    "prior_amount_idr_24h",
    "prior_in_amount_idr_24h",
    "prior_out_amount_idr_24h",
    "minutes_since_previous_tx",
]


def compute_batch_history_features(
    tx_df: pd.DataFrame,
    cur: Any = None,
) -> pd.DataFrame:
    """Compute prior_* features for an upload batch using DB transaction history plus batch context."""
    result = tx_df.copy()
    if result.empty:
        for col in HISTORY_FEATURE_COLUMNS:
            result[col] = np.nan
        return result

    if "_tx_time" not in result.columns:
        for candidate in ("value_datetime_utc", "transaction_time", "transaction_timestamp", "created_at"):
            if candidate in result.columns:
                result["_tx_time"] = pd.to_datetime(result[candidate], errors="coerce", utc=True).dt.tz_convert(None)
                break
        if "_tx_time" not in result.columns:
            result["_tx_time"] = pd.Timestamp.utcnow().tz_localize(None)

    result["_batch_pos"] = np.arange(len(result))
    result["_is_current_batch"] = True

    hist_frames: list[pd.DataFrame] = []
    valid_times = result["_tx_time"].dropna()
    account_ids = (
        result["account_id"].dropna().astype(str).str.strip().unique().tolist()
        if "account_id" in result.columns
        else []
    )
    account_ids = [aid for aid in account_ids if aid and aid not in {"nan", "None", "ACC-UNKNOWN"}]

    if account_ids and not valid_times.empty:
        min_time = (valid_times.min() - pd.Timedelta(hours=24)).to_pydatetime()
        max_time = valid_times.max().to_pydatetime()
        current_tx_ids = (
            set(result["transaction_id"].dropna().astype(str).str.strip())
            if "transaction_id" in result.columns
            else set()
        )

        def _query_history(cursor) -> list[dict]:
            rows_out: list[dict] = []
            for start in range(0, len(account_ids), 1000):
                chunk = account_ids[start : start + 1000]
                placeholders = ",".join(["%s"] * len(chunk))
                cursor.execute(
                    f"""
                    SELECT transaction_id, account_id, amount_idr, direction, value_datetime_utc
                    FROM public.transactions
                    WHERE account_id IN ({placeholders})
                      AND value_datetime_utc >= %s
                      AND value_datetime_utc <= %s
                    """,
                    (*chunk, min_time, max_time),
                )
                rows_out.extend(cursor.fetchall() or [])
            return rows_out

        db_rows: list[dict] = []
        try:
            if cur is not None:
                db_rows = _query_history(cur)
            else:
                from backend.config.settings import MYSQL_AVAILABLE
                from backend.utils.db import get_db_cursor

                if MYSQL_AVAILABLE:
                    with get_db_cursor(commit=False) as db_cur:
                        db_rows = _query_history(db_cur)
        except Exception:
            db_rows = []

        if db_rows:
            hist_df = pd.DataFrame(db_rows)
            if "transaction_id" in hist_df.columns and current_tx_ids:
                hist_df = hist_df[
                    ~hist_df["transaction_id"].astype(str).str.strip().isin(current_tx_ids)
                ].copy()
            if not hist_df.empty:
                hist_df["_tx_time"] = pd.to_datetime(
                    hist_df["value_datetime_utc"], errors="coerce", utc=True
                ).dt.tz_convert(None)
                hist_df["amount_idr"] = pd.to_numeric(hist_df.get("amount_idr"), errors="coerce").fillna(0.0)
                hist_df["direction"] = hist_df.get("direction", "OUT").fillna("OUT").astype(str)
                hist_df["_is_current_batch"] = False
                hist_df["_batch_pos"] = -1
                hist_frames.append(hist_df)

    base_cols = ["transaction_id", "account_id", "amount_idr", "direction", "_tx_time", "_is_current_batch", "_batch_pos"]
    current_work = pd.DataFrame(index=result.index)
    current_work["transaction_id"] = result["transaction_id"].astype(str) if "transaction_id" in result.columns else [f"ROW-{i}" for i in range(len(result))]
    current_work["account_id"] = result["account_id"].astype(str) if "account_id" in result.columns else "ACC-UNKNOWN"
    current_work["amount_idr"] = pd.to_numeric(result.get("amount_idr"), errors="coerce").fillna(0.0)
    current_work["direction"] = result["direction"].fillna("OUT").astype(str) if "direction" in result.columns else "OUT"
    current_work["_tx_time"] = result["_tx_time"]
    current_work["_is_current_batch"] = True
    current_work["_batch_pos"] = result["_batch_pos"]

    if hist_frames:
        combined = pd.concat([*hist_frames, current_work], ignore_index=True, sort=False)[base_cols]
    else:
        combined = current_work[base_cols].copy()

    enriched = add_history_features(combined)
    current_only = enriched[enriched["_is_current_batch"]].sort_values("_batch_pos")
    for col in HISTORY_FEATURE_COLUMNS:
        result[col] = current_only[col].to_numpy()

    return result.drop(columns=["_batch_pos", "_is_current_batch"], errors="ignore")


def fetch_reference_tables_from_db(
    tx_df: pd.DataFrame,
    cur: Any = None,
) -> Dict[str, pd.DataFrame]:
    """Fetch matching accounts, customers, devices, and merchants from PostgreSQL."""
    empty = {
        "accounts": pd.DataFrame(),
        "customers": pd.DataFrame(),
        "devices": pd.DataFrame(),
        "merchants": pd.DataFrame(),
    }
    if tx_df.empty:
        return empty

    def _collect_ids(col: str) -> list[str]:
        if col not in tx_df.columns:
            return []
        vals = tx_df[col].dropna().astype(str).str.strip().unique().tolist()
        return [v for v in vals if v and v not in {"nan", "None", "ACC-UNKNOWN", "DEV-DEFAULT", "MER-DEFAULT"}]

    acc_ids = _collect_ids("account_id")
    dev_ids = _collect_ids("device_id")
    mer_ids = _collect_ids("merchant_id")

    def _run_queries(cursor) -> Dict[str, pd.DataFrame]:
        from backend.utils.db import fetch_rows_by_ids

        acc_rows = fetch_rows_by_ids(
            cursor,
            "SELECT account_id, customer_id, owner_type, account_type, currency, opened_date FROM public.accounts WHERE account_id IN ({placeholders})",
            acc_ids,
        )
        acc_df = pd.DataFrame(acc_rows)
        cust_ids = (
            [c for c in acc_df["customer_id"].dropna().astype(str).str.strip().unique().tolist() if c and c not in {"nan", "None"}]
            if not acc_df.empty and "customer_id" in acc_df.columns
            else []
        )
        cust_rows = fetch_rows_by_ids(
            cursor,
            "SELECT customer_id, occupation, income_band, nationality, kyc_status, customer_status, kyc_completeness_score, onboarding_date FROM public.customers WHERE customer_id IN ({placeholders})",
            cust_ids,
        )
        dev_rows = fetch_rows_by_ids(
            cursor,
            "SELECT device_id, device_type, os_family, app_version, first_seen, is_emulator_flag, is_rooted_flag, specificity_flag FROM public.devices WHERE device_id IN ({placeholders})",
            dev_ids,
        )
        mer_rows = fetch_rows_by_ids(
            cursor,
            "SELECT merchant_id, mcc, mcc_description, declared_expected_volume_band, declared_expected_ticket_band, onboarded_date, outlet_count, operating_hours_declared, mcc_flag FROM public.merchants WHERE merchant_id IN ({placeholders})",
            mer_ids,
        )
        return {
            "accounts": acc_df,
            "customers": pd.DataFrame(cust_rows),
            "devices": pd.DataFrame(dev_rows),
            "merchants": pd.DataFrame(mer_rows),
        }

    try:
        if cur is not None:
            return _run_queries(cur)
        from backend.config.settings import MYSQL_AVAILABLE
        from backend.utils.db import get_db_cursor

        if MYSQL_AVAILABLE:
            with get_db_cursor(commit=False) as db_cur:
                return _run_queries(db_cur)
    except Exception:
        pass
    return empty


def load_and_enrich_data(
    max_rows: Optional[int] = None,
    dataset_name: Optional[str] = None,
) -> pd.DataFrame:
    """Load relational datasets and construct the 46-feature training matrix."""
    print("Membaca dataset transaksi dan referensi...")
    if dataset_name:
        tx_path = resolve_dataset_path(dataset_name)
        if tx_path is None:
            raise FileNotFoundError(f"Dataset transaksi tidak ditemukan: {dataset_name}")
    else:
        tx_path = (
            resolve_dataset_path("FCIP_Transaction_350000_FK_FIXED.csv")
            or resolve_dataset_path("FCIP_Transaction_SYNTHETIC_100000.csv")
            or TX_FILE
        )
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

    tx.attrs["dataset_source"] = tx_path.name
    return tx
