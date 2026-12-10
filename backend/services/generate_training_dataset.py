"""Generate a deterministic, labeled synthetic dataset for model smoke training.

Run via: python -m backend.services.generate_training_dataset
"""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.config.paths import (
    ACCOUNT_FILE,
    CUSTOMER_FILE,
    DEVICE_FILE,
    MERCHANT_FILE,
    TRANSACTION_DIR,
)


SEED = 20261208
TOTAL_ROWS = 100_000
SUSPICIOUS_COUNTS = {
    "P02_STRUCTURING": 1_800,
    "P03_RAPID_FUND_MOVEMENT": 1_500,
    "P04_SUDDEN_SPIKE": 1_200,
    "P05_DORMANT_REACTIVATION": 600,
    "P06_HIGH_VELOCITY": 1_800,
    "P09_MANY_TO_ONE": 1_000,
    "P10_UNUSUAL_SETTLEMENT": 1_000,
    "P11_CIRCULAR_PATTERN": 1_600,
}
BASE_NORMAL_ROWS = 88_900
START_TIME = pd.Timestamp("2026-01-01T00:00:00Z")
END_TIME = pd.Timestamp("2026-09-19T23:59:59Z")
FX_RATES = {"IDR": 1.0, "USD": 16_000.0, "SGD": 12_000.0, "MYR": 3_500.0, "EUR": 17_500.0}
COUNTRIES = ["ID", "SG", "MY", "US", "GB", "AE"]


def _read_reference(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Dataset referensi tidak ditemukan: {path}")
    return pd.read_csv(path, low_memory=False)


def _utc_dates(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, errors="coerce", utc=True)


def generate_training_dataset() -> Path:
    rng = np.random.default_rng(SEED)
    accounts = _read_reference(ACCOUNT_FILE)
    customers = _read_reference(CUSTOMER_FILE)
    devices = _read_reference(DEVICE_FILE)
    merchants = _read_reference(MERCHANT_FILE)

    account_dates = _utc_dates(accounts["opened_date"])
    account_cutoff = pd.Timestamp("2025-07-01T00:00:00Z")
    eligible_customer_ids = set(
        customers.loc[
            _utc_dates(customers["onboarding_date"]) <= account_cutoff,
            "customer_id",
        ].astype(str)
    )
    eligible_accounts = accounts.loc[account_dates <= account_cutoff].copy()
    eligible_accounts = eligible_accounts[
        eligible_accounts["customer_id"].astype(str).isin(eligible_customer_ids)
    ].reset_index(drop=True)
    devices = devices.loc[
        _utc_dates(devices["first_seen"]) <= account_cutoff
    ].reset_index(drop=True)
    merchants = merchants.loc[
        _utc_dates(merchants["onboarded_date"]) <= account_cutoff
    ].reset_index(drop=True)
    customers = customers.set_index("customer_id", drop=False)

    if min(len(eligible_accounts), len(devices), len(merchants)) == 0:
        raise ValueError("Referensi eligible sebelum 2025-07-01 tidak cukup")

    accounts_by_id = eligible_accounts.set_index("account_id", drop=False)
    account_ids = eligible_accounts["account_id"].astype(str).to_numpy()
    dormant_count = SUSPICIOUS_COUNTS["P05_DORMANT_REACTIVATION"]
    if len(account_ids) <= dormant_count:
        raise ValueError("Jumlah akun tidak cukup untuk membuat pola dormant")
    dormant_accounts = set(
        rng.choice(account_ids, size=dormant_count, replace=False).tolist()
    )
    active_account_ids = np.array(
        [account_id for account_id in account_ids if account_id not in dormant_accounts],
        dtype=object,
    )

    device_ids = devices["device_id"].astype(str).to_numpy()
    merchant_ids = merchants["merchant_id"].astype(str).to_numpy()
    customer_by_id = customers
    rows: list[dict[str, object]] = []

    start_ns = START_TIME.value
    end_ns = END_TIME.value

    def random_time(end_offset_minutes: int = 0) -> pd.Timestamp:
        latest_ns = end_ns - end_offset_minutes * 60 * 1_000_000_000
        return pd.Timestamp(int(rng.integers(start_ns, latest_ns)), tz="UTC")

    def add_transaction(
        tx_time: pd.Timestamp,
        pattern: str,
        *,
        account_id: str | None = None,
        amount_idr: float | None = None,
        direction: str | None = None,
        currency: str | None = None,
        transaction_type: str | None = None,
        country: str | None = None,
        counterparty_id: str | None = None,
        channel: str | None = None,
    ) -> None:
        if account_id is None:
            account_id = str(rng.choice(active_account_ids))
        account = accounts_by_id.loc[account_id]
        customer_id = str(account["customer_id"])
        customer = customer_by_id.loc[customer_id]
        if isinstance(customer, pd.DataFrame):
            customer = customer.iloc[0]
        device_id = str(rng.choice(device_ids))
        merchant_id = str(rng.choice(merchant_ids))

        if amount_idr is None:
            amount_idr = float(np.clip(rng.lognormal(np.log(450_000), 1.15), 5_000, 30_000_000))
            if rng.random() < 0.025:
                amount_idr = float(rng.uniform(10_000_000, 60_000_000))
        amount_idr = round(float(amount_idr), 2)

        raw_account_currency = account.get("currency")
        account_currency = (
            str(raw_account_currency).upper()
            if pd.notna(raw_account_currency)
            else "IDR"
        )
        if account_currency not in FX_RATES:
            account_currency = "IDR"
        if currency is None:
            currency = account_currency if rng.random() < 0.94 else "IDR"
        if pattern == "P10_UNUSUAL_SETTLEMENT" and currency == account_currency:
            currency = next(value for value in FX_RATES if value != account_currency)
        if currency not in FX_RATES:
            currency = "IDR"
        fx_rate = FX_RATES[currency]
        direction = direction or str(rng.choice(["IN", "OUT"], p=[0.35, 0.65]))
        transaction_type = transaction_type or str(
            rng.choice(["TRANSFER", "PAYMENT", "CARD_PURCHASE", "CASH_WITHDRAWAL"])
        )
        country = country or str(rng.choice(COUNTRIES, p=[0.93, 0.025, 0.02, 0.01, 0.01, 0.005]))
        channel = channel or str(
            rng.choice(["MOBILE_APP", "WEB_PORTAL", "API", "POS"], p=[0.54, 0.22, 0.14, 0.10])
        )
        tx_number = len(rows) + 1
        created_at = tx_time + pd.Timedelta(minutes=int(rng.integers(0, 6)))
        raw_entity_id = customer.get("resolved_entity_id")
        entity_id = (
            str(raw_entity_id)
            if pd.notna(raw_entity_id)
            else f"ENT-{customer_id}"
        )

        rows.append({
            "transaction_id": f"SYN-TX-{tx_number:09d}",
            "source_transaction_reference": f"SYN-REF-{tx_number:09d}",
            "idempotency_key": f"SYN-IDEM-{tx_number:09d}",
            "source_system_code": str(rng.choice(["WALLET_CORE", "PAYMENT_GATEWAY", "MERCHANT_PLATFORM"])),
            "account_id": account_id,
            "entity_id": entity_id,
            "counterparty_id": counterparty_id or f"CP-SYN-{int(rng.integers(1, 50_001)):06d}",
            "merchant_id": merchant_id,
            "device_id": device_id,
            "direction": direction,
            "amount_original": round(amount_idr / fx_rate, 2),
            "currency_original": currency,
            "amount_idr": amount_idr,
            "fx_rate_reference": fx_rate,
            "value_datetime_utc": tx_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "business_date": tx_time.strftime("%Y-%m-%d"),
            "channel": channel,
            "transaction_type": transaction_type,
            "counterparty_country": country,
            "ip_address": f"192.0.2.{int(rng.integers(1, 255))}",
            "status_from_source": "SUCCESS",
            "batch_id": f"SYN-{tx_time.strftime('%Y%m%d')}",
            "late_arrival_flag": "False",
            "lag_days": 0,
            "created_at": created_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "synthetic_pattern": pattern,
            "scenario_label": "NORMAL" if pattern == "NORMAL" else "SUSPICIOUS",
        })

    for _ in range(BASE_NORMAL_ROWS):
        add_transaction(random_time(), "NORMAL")

    def add_group(
        pattern: str,
        group_count: int,
        group_size: int,
        minutes_apart: int,
        amounts: tuple[float, float],
        direction_cycle: tuple[str, ...],
        *,
        transaction_type: str = "TRANSFER",
        country: str = "ID",
    ) -> None:
        accounts_for_groups = rng.choice(
            active_account_ids, size=group_count, replace=False
        )
        for account_id in accounts_for_groups:
            base_time = random_time(minutes_apart * (group_size - 1))
            base_amount = float(rng.uniform(*amounts))
            for position in range(group_size):
                add_transaction(
                    base_time + pd.Timedelta(minutes=minutes_apart * position),
                    pattern,
                    account_id=str(account_id),
                    amount_idr=base_amount * float(rng.uniform(0.94, 1.06)),
                    direction=direction_cycle[position % len(direction_cycle)],
                    transaction_type=transaction_type,
                    country=country,
                )

    add_group("P02_STRUCTURING", 600, 3, 10, (9_000_000, 9_900_000), ("OUT",))
    add_group(
        "P03_RAPID_FUND_MOVEMENT", 750, 2, 12,
        (15_000_000, 100_000_000), ("IN", "OUT"),
    )

    for _ in range(SUSPICIOUS_COUNTS["P04_SUDDEN_SPIKE"]):
        add_transaction(
            random_time(),
            "P04_SUDDEN_SPIKE",
            amount_idr=float(rng.uniform(100_000_000, 1_500_000_000)),
            direction="OUT",
            transaction_type="TRANSFER",
        )

    dormant_ids = rng.choice(
        np.array(sorted(dormant_accounts), dtype=object),
        size=dormant_count,
        replace=False,
    )
    for account_id in dormant_ids:
        suspicious_time = random_time()
        previous_time = suspicious_time - pd.Timedelta(days=int(rng.integers(45, 181)))
        add_transaction(
            previous_time,
            "NORMAL",
            account_id=str(account_id),
            amount_idr=float(rng.uniform(100_000, 900_000)),
            direction="OUT",
        )
        add_transaction(
            suspicious_time,
            "P05_DORMANT_REACTIVATION",
            account_id=str(account_id),
            amount_idr=float(rng.uniform(5_000_000, 45_000_000)),
            direction="OUT",
            transaction_type="TRANSFER",
        )

    add_group("P06_HIGH_VELOCITY", 300, 6, 6, (500_000, 8_000_000), ("OUT",))

    for _ in range(SUSPICIOUS_COUNTS["P09_MANY_TO_ONE"]):
        add_transaction(
            random_time(),
            "P09_MANY_TO_ONE",
            amount_idr=float(rng.uniform(5_000_000, 35_000_000)),
            direction="IN",
            country=str(rng.choice(["SG", "MY", "US"])),
            transaction_type="TRANSFER",
            counterparty_id="CP-SYN-MANY-TO-ONE",
            channel="API",
        )

    for _ in range(SUSPICIOUS_COUNTS["P10_UNUSUAL_SETTLEMENT"]):
        add_transaction(
            random_time(),
            "P10_UNUSUAL_SETTLEMENT",
            amount_idr=float(rng.uniform(5_000_000, 150_000_000)),
            direction=str(rng.choice(["IN", "OUT"])),
            currency=str(rng.choice(["USD", "SGD", "MYR", "EUR"])),
            transaction_type="SETTLEMENT",
            country=str(rng.choice(["SG", "MY", "US", "GB"])),
        )

    add_group(
        "P11_CIRCULAR_PATTERN", 400, 4, 45,
        (1_000_000, 20_000_000), ("OUT", "IN"),
    )

    dataset = pd.DataFrame(rows)
    if len(dataset) != TOTAL_ROWS:
        raise RuntimeError(f"Jumlah baris salah: expected {TOTAL_ROWS}, got {len(dataset)}")
    if dataset["transaction_id"].duplicated().any():
        raise RuntimeError("transaction_id duplikat ditemukan")
    if not dataset["account_id"].isin(eligible_accounts["account_id"]).all():
        raise RuntimeError("account_id tidak cocok dengan dataset referensi")
    if not dataset["device_id"].isin(devices["device_id"]).all():
        raise RuntimeError("device_id tidak cocok dengan dataset referensi")
    if not dataset["merchant_id"].isin(merchants["merchant_id"]).all():
        raise RuntimeError("merchant_id tidak cocok dengan dataset referensi")

    dataset["_sort_time"] = pd.to_datetime(dataset["value_datetime_utc"], utc=True)
    dataset = dataset.sort_values(
        ["_sort_time", "transaction_id"], kind="mergesort"
    ).drop(columns="_sort_time")
    label_counts = dataset["scenario_label"].value_counts().to_dict()
    if label_counts != {"NORMAL": 89_500, "SUSPICIOUS": 10_500}:
        raise RuntimeError(f"Distribusi label salah: {label_counts}")

    TRANSACTION_DIR.mkdir(parents=True, exist_ok=True)
    output_path = TRANSACTION_DIR / "FCIP_Transaction_SYNTHETIC_100000.csv"
    dataset.to_csv(output_path, index=False)
    print(f"Dataset sintetis tersimpan: {output_path}")
    print(f"Rows: {len(dataset):,}; labels: {label_counts}; seed: {SEED}")
    print(f"Patterns: {dataset['synthetic_pattern'].value_counts().to_dict()}")
    return output_path


if __name__ == "__main__":
    generate_training_dataset()
