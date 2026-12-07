"""Generate a reproducible synthetic transaction benchmark for Fraud training."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from backend.config.paths import (
    ACCOUNT_FILE,
    CUSTOMER_FILE,
    DEVICE_FILE,
    FRAUD_DIR,
    MERCHANT_FILE,
)

OUTPUT_FILE = "FCIP_Fraud_Synthetic_Training.csv"
START_TIME = pd.Timestamp("2026-07-01 00:00:00")
END_TIME = pd.Timestamp("2026-12-06 23:59:59")


def _read_references() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    accounts = pd.read_csv(ACCOUNT_FILE, low_memory=False)
    customers = pd.read_csv(CUSTOMER_FILE, low_memory=False)
    devices = pd.read_csv(DEVICE_FILE, low_memory=False)
    merchants = pd.read_csv(MERCHANT_FILE, low_memory=False)

    customer_columns = [
        "customer_id",
        "resolved_entity_id",
        "onboarding_date",
    ]
    account_rows = accounts.merge(
        customers[customer_columns],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    account_rows["opened_date"] = pd.to_datetime(account_rows["opened_date"], errors="coerce")
    account_rows["onboarding_date"] = pd.to_datetime(account_rows["onboarding_date"], errors="coerce")
    eligible_accounts = account_rows.loc[
        (account_rows["opened_date"] <= START_TIME)
        & (account_rows["onboarding_date"] <= START_TIME)
    ].reset_index(drop=True)

    devices["first_seen"] = pd.to_datetime(devices["first_seen"], errors="coerce")
    merchants["onboarded_date"] = pd.to_datetime(merchants["onboarded_date"], errors="coerce")
    eligible_devices = devices.loc[devices["first_seen"] <= START_TIME].reset_index(drop=True)
    new_device_pool = devices.loc[
        (devices["first_seen"] > START_TIME)
        & (devices["first_seen"] <= END_TIME)
    ].reset_index(drop=True)
    eligible_merchants = merchants.loc[merchants["onboarded_date"] <= START_TIME].reset_index(drop=True)

    if eligible_accounts.empty or eligible_devices.empty or eligible_merchants.empty or new_device_pool.empty:
        raise ValueError("Data referensi tidak memiliki cukup akun, perangkat, atau merchant untuk benchmark.")
    return eligible_accounts, eligible_devices, new_device_pool, eligible_merchants


def generate_synthetic_fraud_dataset(rows: int = 100_000, seed: int = 42) -> pd.DataFrame:
    """Create known-pattern transactions and labels for a synthetic-only benchmark."""
    if rows < 1_000:
        raise ValueError("Jumlah baris minimal 1.000 agar tiap skenario dapat terwakili.")

    rng = np.random.default_rng(seed)
    accounts, devices, new_devices, merchants = _read_references()
    suspicious_count = max(1, int(round(rows * 0.05)))
    suspicious_indices = rng.choice(rows, suspicious_count, replace=False)
    rng.shuffle(suspicious_indices)

    rapid_count = (suspicious_count // 5 // 5) * 5
    category_counts = {
        "RAPID_MOVEMENT": rapid_count,
        "LARGE_VALUE_TRANSFER": int(suspicious_count * 0.25),
        "RISKY_DEVICE": int(suspicious_count * 0.15),
        "CROSS_BORDER_TRANSFER": int(suspicious_count * 0.15),
        "NEW_DEVICE_TRANSFER": int(suspicious_count * 0.15),
    }
    category_counts["OFF_HOURS_TRANSFER"] = suspicious_count - sum(category_counts.values())

    pattern_indices: dict[str, np.ndarray] = {}
    offset = 0
    for pattern, count in category_counts.items():
        pattern_indices[pattern] = suspicious_indices[offset:offset + count]
        offset += count

    account_order = rng.permutation(len(accounts))
    account_weights = 1.0 / np.arange(1, len(accounts) + 1, dtype=float) ** 0.65
    account_weights /= account_weights.sum()
    account_positions = account_order[rng.choice(len(accounts), size=rows, p=account_weights)]
    device_positions = rng.integers(0, len(devices), size=rows)
    merchant_positions = rng.integers(0, len(merchants), size=rows)

    rapid_indices = pattern_indices["RAPID_MOVEMENT"]
    for group in rapid_indices.reshape(-1, 5):
        account_positions[group] = rng.integers(0, len(accounts))

    selected_accounts = accounts.iloc[account_positions].reset_index(drop=True)
    selected_devices = devices.iloc[device_positions].reset_index(drop=True)
    selected_merchants = merchants.iloc[merchant_positions].reset_index(drop=True)

    start_seconds = int(START_TIME.timestamp())
    end_seconds = int(END_TIME.timestamp())
    tx_times = np.asarray(pd.to_datetime(
        rng.integers(start_seconds, end_seconds + 1, size=rows),
        unit="s",
        utc=True,
    ).tz_localize(None), dtype="datetime64[ns]")

    if len(rapid_indices):
        for group in rapid_indices.reshape(-1, 5):
            cluster_start = rng.integers(start_seconds, end_seconds - 5 * 60)
            tx_times[group] = pd.to_datetime(
                cluster_start + np.arange(5) * 60,
                unit="s",
            )

    patterns = np.full(rows, "NORMAL_ACTIVITY", dtype=object)
    labels = np.full(rows, "NORMAL", dtype=object)
    for pattern, indices in pattern_indices.items():
        patterns[indices] = pattern
        labels[indices] = "SUSPICIOUS"

    business_owner = selected_accounts["owner_type"].astype(str).str.lower().ne("individu").to_numpy()
    amounts = rng.lognormal(mean=12.2, sigma=1.0, size=rows)
    amounts *= np.where(business_owner, 2.5, 1.0)
    amounts = np.clip(amounts, 5_000, 25_000_000)

    direction = rng.choice(["OUT", "IN"], size=rows, p=[0.82, 0.18])
    transaction_type = rng.choice(
        ["PAYMENT", "TRANSFER", "QRIS", "WITHDRAWAL", "POS_PURCHASE"],
        size=rows,
        p=[0.28, 0.30, 0.22, 0.08, 0.12],
    )
    channel = rng.choice(
        ["MOBILE_APP", "WEB_PORTAL", "POS", "ATM", "PARTNER_API"],
        size=rows,
        p=[0.52, 0.20, 0.15, 0.08, 0.05],
    )
    country = rng.choice(["ID", "SG", "MY", "TH"], size=rows, p=[0.975, 0.012, 0.009, 0.004])
    currency = rng.choice(["IDR", "USD", "SGD"], size=rows, p=[0.985, 0.010, 0.005])
    fx_rates = np.select(
        [currency == "USD", currency == "SGD"],
        [16_000.0, 12_000.0],
        default=1.0,
    )

    for pattern, low, high in [
        ("RAPID_MOVEMENT", 1_000_000, 35_000_000),
        ("LARGE_VALUE_TRANSFER", 25_000_000, 450_000_000),
        ("RISKY_DEVICE", 5_000_000, 100_000_000),
        ("CROSS_BORDER_TRANSFER", 10_000_000, 180_000_000),
        ("NEW_DEVICE_TRANSFER", 8_000_000, 150_000_000),
        ("OFF_HOURS_TRANSFER", 5_000_000, 100_000_000),
    ]:
        indices = pattern_indices[pattern]
        if len(indices):
            amounts[indices] = np.exp(rng.uniform(np.log(low), np.log(high), size=len(indices)))
            direction[indices] = "OUT"
            transaction_type[indices] = "TRANSFER"

    risky_indices = pattern_indices["RISKY_DEVICE"]
    if len(risky_indices):
        flags = devices["is_emulator_flag"].astype(str).str.lower().isin({"true", "1", "yes"})
        flags |= devices["is_rooted_flag"].astype(str).str.lower().isin({"true", "1", "yes"})
        risky_pool = np.flatnonzero(flags.to_numpy())
        if not len(risky_pool):
            raise ValueError("Tidak ditemukan perangkat emulator/root untuk skenario RISKY_DEVICE.")
        chosen = rng.choice(risky_pool, size=len(risky_indices), replace=True)
        device_positions[risky_indices] = chosen
        selected_devices.iloc[risky_indices] = devices.iloc[chosen].to_numpy()

    cross_border_indices = pattern_indices["CROSS_BORDER_TRANSFER"]
    if len(cross_border_indices):
        country[cross_border_indices] = rng.choice(
            ["AE", "GB", "US", "TH"],
            size=len(cross_border_indices),
        )
        currency[cross_border_indices] = rng.choice(
            ["USD", "SGD"],
            size=len(cross_border_indices),
        )
        fx_rates[cross_border_indices] = np.where(currency[cross_border_indices] == "USD", 16_000.0, 12_000.0)

    new_device_indices = pattern_indices["NEW_DEVICE_TRANSFER"]
    if len(new_device_indices):
        known_device_count = len(new_device_indices) // 2
        known_device_indices = new_device_indices[:known_device_count]
        if known_device_count:
            chosen = rng.integers(0, len(new_devices), size=known_device_count)
            new_device_rows = new_devices.iloc[chosen].reset_index(drop=True)
            selected_devices.iloc[known_device_indices] = new_device_rows.to_numpy()
            tx_times[known_device_indices] = new_device_rows["first_seen"].to_numpy() - np.timedelta64(1, "m")

        unseen_device_indices = new_device_indices[known_device_count:]
        if len(unseen_device_indices):
            unseen_start = max(int(pd.Timestamp("2026-11-05").timestamp()), start_seconds)
            tx_times[unseen_device_indices] = pd.to_datetime(
                rng.integers(unseen_start, end_seconds + 1, size=len(unseen_device_indices)),
                unit="s",
            ).to_numpy()
            device_column = selected_devices.columns.get_loc("device_id")
            selected_devices.iloc[unseen_device_indices, device_column] = [
                f"DEV-SYN-NEW-{index:06d}" for index in range(len(unseen_device_indices))
            ]

    off_hours_indices = pattern_indices["OFF_HOURS_TRANSFER"]
    if len(off_hours_indices):
        day_starts = pd.DatetimeIndex(tx_times[off_hours_indices]).normalize()
        tx_times[off_hours_indices] = (day_starts + pd.to_timedelta(
            rng.integers(1, 5, size=len(off_hours_indices)),
            unit="h",
        ) + pd.to_timedelta(rng.integers(0, 60, size=len(off_hours_indices)), unit="m")
        ).to_numpy()

    amount_original = amounts / fx_rates
    created_at = tx_times + pd.to_timedelta(rng.integers(0, 7_200, size=rows), unit="s")
    transaction_ids = np.array([f"SYN-FRD-{i:09d}" for i in range(1, rows + 1)])
    reference_ids = np.array([f"SYN-REF-{i:09d}" for i in range(1, rows + 1)])
    batch_ids = np.full(rows, "SYN-FRAUD-BENCHMARK", dtype=object)

    return pd.DataFrame({
        "transaction_id": transaction_ids,
        "source_transaction_reference": reference_ids,
        "idempotency_key": reference_ids,
        "source_system_code": selected_accounts["source_system"].astype(str).str.upper().to_numpy(),
        "account_id": selected_accounts["account_id"].astype(str).to_numpy(),
        "entity_id": selected_accounts["resolved_entity_id"].fillna("ENT-UNKNOWN").astype(str).to_numpy(),
        "counterparty_id": [f"CP-{value:06d}" for value in rng.integers(1, max(2, rows // 2), size=rows)],
        "merchant_id": selected_merchants["merchant_id"].astype(str).to_numpy(),
        "device_id": selected_devices["device_id"].astype(str).to_numpy(),
        "direction": direction,
        "amount_original": np.round(amount_original, 2),
        "currency_original": currency,
        "amount_idr": np.round(amounts, 2),
        "fx_rate_reference": fx_rates,
        "value_datetime_utc": pd.DatetimeIndex(tx_times).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "business_date": pd.DatetimeIndex(tx_times).strftime("%Y-%m-%d"),
        "channel": channel,
        "transaction_type": transaction_type,
        "counterparty_country": country,
        "ip_address": [f"203.0.113.{value}" for value in rng.integers(1, 255, size=rows)],
        "status_from_source": "SUCCESS",
        "batch_id": batch_ids,
        "late_arrival_flag": False,
        "lag_days": 0,
        "created_at": created_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "synthetic_pattern": patterns,
        "scenario_label": labels,
    })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=FRAUD_DIR / OUTPUT_FILE)
    args = parser.parse_args()

    frame = generate_synthetic_fraud_dataset(rows=args.rows, seed=args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output, index=False)
    print(f"Dataset sintetis tersimpan: {args.output}")
    print(f"Baris: {len(frame):,}; label: {frame['scenario_label'].value_counts().to_dict()}")
    print(f"Pola: {frame['synthetic_pattern'].value_counts().to_dict()}")


if __name__ == "__main__":
    main()
