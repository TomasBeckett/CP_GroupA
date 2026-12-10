"""Generate a harder, multi-target synthetic training dataset.

The behavioral_v3 Fraud target is a simulation assumption: rapid fund-movement
transactions plus rooted-device burst transactions, not observed fraud labels.
Run via: python -m backend.services.generate_realistic_training_dataset
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.config.paths import DEVICE_FILE, TRANSACTION_DIR


SEED = 20261209
INPUT_NAME = "FCIP_Transaction_SYNTHETIC_100000.csv"
OUTPUT_NAME = "FCIP_Transaction_SYNTHETIC_REALISTIC_100000.csv"
OUTPUT_V3_NAME = "FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv"
FX_RATES = {"IDR": 1.0, "USD": 16_000.0, "SGD": 12_000.0, "MYR": 3_500.0, "EUR": 17_500.0}


def _set_idr_amount(frame: pd.DataFrame, indices, values) -> None:
    values = np.asarray(values, dtype=float)
    frame.loc[indices, "amount_idr"] = values
    fx_rates = frame.loc[indices, "fx_rate_reference"].to_numpy(dtype=float)
    frame.loc[indices, "amount_original"] = np.round(values / fx_rates, 2)


def _assign_behavioral_fraud_labels(
    frame: pd.DataFrame,
    rapid_movement: np.ndarray,
    burst_normal: np.ndarray,
    group_count: int,
    rooted_device_ids: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    if len(rapid_movement) != 1_500:
        raise ValueError(
            "Dataset sumber harus memiliki 1.500 transaksi rapid fund movement"
        )
    compromised_group_count = 84
    if group_count < compromised_group_count:
        raise ValueError("Tidak cukup grup burst untuk membentuk skenario Fraud v3")
    if len(rooted_device_ids) < compromised_group_count:
        raise ValueError(
            "Tidak cukup perangkat rooted untuk membentuk skenario Fraud v3"
        )

    compromised_groups = np.sort(
        rng.choice(
            np.arange(group_count),
            size=compromised_group_count,
            replace=False,
        )
    )
    compromised_devices = rng.choice(
        rooted_device_ids, size=compromised_group_count, replace=False
    )
    compromised_transactions = []
    for device_index, group_number in enumerate(compromised_groups):
        selected = burst_normal[group_number * 6:(group_number + 1) * 6]
        if len(selected) != 6:
            raise ValueError("Setiap grup burst harus memiliki enam transaksi")
        fraud_rows = selected if device_index < 83 else selected[:2]
        frame.loc[fraud_rows, "device_id"] = compromised_devices[device_index]
        frame.loc[fraud_rows, "synthetic_pattern"] = "FRAUD_COMPROMISED_DEVICE"
        compromised_transactions.extend(fraud_rows.tolist())

    fraud_positive = np.concatenate(
        [rapid_movement, np.asarray(compromised_transactions, dtype=int)]
    )
    if len(fraud_positive) != 2_000 or len(np.unique(fraud_positive)) != 2_000:
        raise RuntimeError("Distribusi label Fraud v3 tidak sesuai target")
    frame["fraud_label"] = "NORMAL"
    frame.loc[fraud_positive, "fraud_label"] = "SUSPICIOUS"
    return fraud_positive


def generate_realistic_training_dataset(
    output_name: str = OUTPUT_V3_NAME,
    fraud_label_mode: str = "behavioral_v3",
) -> Path:
    if fraud_label_mode not in {"v2", "behavioral_v3"}:
        raise ValueError(f"Mode label Fraud tidak dikenal: {fraud_label_mode}")
    source_path = TRANSACTION_DIR / INPUT_NAME
    if not source_path.exists():
        raise FileNotFoundError(
            f"Dataset dasar tidak ditemukan: {source_path}. "
            "Buat terlebih dahulu dengan "
            "`python -m backend.services.generate_training_dataset`."
        )

    rng = np.random.default_rng(SEED)
    frame = pd.read_csv(source_path, low_memory=False)
    base_pattern = frame["synthetic_pattern"].copy()
    if len(frame) != 100_000:
        raise ValueError(f"Dataset dasar harus 100.000 baris; ditemukan {len(frame)}")
    frame["scenario_label"] = frame["scenario_label"].astype(str).str.upper()
    normal_indices = frame.index[frame["scenario_label"] == "NORMAL"].to_numpy()
    suspicious_indices = frame.index[frame["scenario_label"] == "SUSPICIOUS"].to_numpy()
    if len(normal_indices) != 89_500 or len(suspicious_indices) != 10_500:
        raise ValueError("Distribusi label dataset dasar berubah; generator v2 perlu ditinjau")

    tx_times = pd.to_datetime(frame["value_datetime_utc"], utc=True)
    test_start = tx_times.quantile(0.85)
    recent = (tx_times >= test_start).to_numpy()
    recent_normal = normal_indices[recent[normal_indices]]
    earlier_normal = normal_indices[~recent[normal_indices]]
    recent_suspicious = suspicious_indices[recent[suspicious_indices]]
    earlier_suspicious = suspicious_indices[~recent[suspicious_indices]]

    normal_hard_count = int(round(0.12 * len(earlier_normal))) + int(round(0.24 * len(recent_normal)))
    normal_hard = np.concatenate([
        rng.choice(earlier_normal, size=int(round(0.12 * len(earlier_normal))), replace=False),
        rng.choice(recent_normal, size=int(round(0.24 * len(recent_normal))), replace=False),
    ])
    suspicious_hard = np.concatenate([
        rng.choice(earlier_suspicious, size=int(round(0.25 * len(earlier_suspicious))), replace=False),
        rng.choice(recent_suspicious, size=int(round(0.50 * len(recent_suspicious))), replace=False),
    ])
    if len(normal_hard) != normal_hard_count:
        raise RuntimeError("Jumlah hard negative tidak sesuai")

    frame.loc[normal_hard, "synthetic_pattern"] = "LEGITIMATE_RISK_LIKE_ACTIVITY"
    frame.loc[suspicious_hard, "synthetic_pattern"] = "SUSPICIOUS_HARD_CASE"

    hard_normal_parts = np.array_split(rng.permutation(normal_hard), 3)
    high_value_normal, cross_border_normal, burst_normal = hard_normal_parts

    high_values = rng.uniform(5_000_000, 80_000_000, size=len(high_value_normal))
    _set_idr_amount(frame, high_value_normal, high_values)

    foreign_currencies = rng.choice(["USD", "SGD", "MYR", "EUR"], size=len(cross_border_normal))
    foreign_rates = np.array([FX_RATES[currency] for currency in foreign_currencies])
    foreign_values = rng.uniform(500_000, 25_000_000, size=len(cross_border_normal))
    frame.loc[cross_border_normal, "currency_original"] = foreign_currencies
    frame.loc[cross_border_normal, "fx_rate_reference"] = foreign_rates
    _set_idr_amount(frame, cross_border_normal, foreign_values)
    frame.loc[cross_border_normal, "counterparty_country"] = rng.choice(
        ["SG", "MY", "US", "GB"], size=len(cross_border_normal)
    )

    hard_to_detect_suspicious = []
    for hard_indices, ratio in [
        (earlier_suspicious, 0.25),
        (recent_suspicious, 0.50),
    ]:
        count = int(round(ratio * len(hard_indices)))
        hard_to_detect_suspicious.extend(
            rng.choice(hard_indices, size=count, replace=False).tolist()
        )
    soft_amounts = rng.uniform(200_000, 5_000_000, size=len(hard_to_detect_suspicious))
    frame.loc[hard_to_detect_suspicious, "currency_original"] = "IDR"
    frame.loc[hard_to_detect_suspicious, "fx_rate_reference"] = 1.0
    _set_idr_amount(frame, hard_to_detect_suspicious, soft_amounts)
    frame.loc[hard_to_detect_suspicious, "counterparty_country"] = "ID"
    frame.loc[hard_to_detect_suspicious, "channel"] = rng.choice(
        ["MOBILE_APP", "WEB_PORTAL"], size=len(hard_to_detect_suspicious)
    )
    frame.loc[hard_to_detect_suspicious, "transaction_type"] = rng.choice(
        ["TRANSFER", "PAYMENT"], size=len(hard_to_detect_suspicious)
    )

    burst_count = (len(burst_normal) // 6) * 6
    burst_normal = burst_normal[:burst_count]
    account_ids = frame.loc[normal_indices, "account_id"].drop_duplicates().to_numpy()
    group_count = burst_count // 6
    burst_accounts = rng.choice(account_ids, size=group_count, replace=False)
    start_ns = pd.Timestamp("2026-01-02T00:00:00Z").value
    end_ns = pd.Timestamp("2026-09-19T23:00:00Z").value
    for group_number, account_id in enumerate(burst_accounts):
        selected = burst_normal[group_number * 6:(group_number + 1) * 6]
        base_ns = int(rng.integers(start_ns, end_ns))
        times = [
            pd.Timestamp(base_ns + offset * 5 * 60 * 1_000_000_000, tz="UTC")
            for offset in range(6)
        ]
        frame.loc[selected, "account_id"] = account_id
        frame.loc[selected, "value_datetime_utc"] = [t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in times]
        frame.loc[selected, "business_date"] = [t.strftime("%Y-%m-%d") for t in times]
        frame.loc[selected, "created_at"] = [
            (t + pd.Timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
            for t in times
        ]
        frame.loc[selected, "batch_id"] = [f"SYN-REAL-{t.strftime('%Y%m%d')}" for t in times]
        frame.loc[selected, "direction"] = ["OUT", "OUT", "IN", "OUT", "IN", "OUT"]
        frame.loc[selected, "transaction_type"] = "TRANSFER"
        frame.loc[selected, "channel"] = rng.choice(
            ["MOBILE_APP", "API", "WEB_PORTAL"], size=6
        )
        values = rng.uniform(100_000, 8_000_000, size=6)
        frame.loc[selected, "currency_original"] = "IDR"
        frame.loc[selected, "fx_rate_reference"] = 1.0
        _set_idr_amount(frame, selected, values)

    frame["scenario_label"] = frame["scenario_label"].astype(str).str.upper()
    noise_count = 300
    noisy_normal = rng.choice(normal_indices, size=noise_count, replace=False)
    noisy_suspicious = rng.choice(suspicious_indices, size=noise_count, replace=False)
    frame.loc[noisy_normal, "scenario_label"] = "SUSPICIOUS"
    frame.loc[noisy_suspicious, "scenario_label"] = "NORMAL"
    frame.loc[noisy_normal, "synthetic_pattern"] = "AMBIGUOUS_LABEL_NORMAL_TO_SUSPICIOUS"
    frame.loc[noisy_suspicious, "synthetic_pattern"] = "AMBIGUOUS_LABEL_SUSPICIOUS_TO_NORMAL"

    frame["fraud_label"] = "NORMAL"
    if fraud_label_mode == "v2":
        aml_positive_after_noise = frame.index[
            frame["scenario_label"] == "SUSPICIOUS"
        ].to_numpy()
        fraud_from_aml = rng.choice(
            aml_positive_after_noise, size=1_500, replace=False
        )
        fraud_from_normal_behavior = rng.choice(normal_hard, size=500, replace=False)
        fraud_positive = np.concatenate(
            [fraud_from_aml, fraud_from_normal_behavior]
        )
    else:
        rapid_movement = frame.index[
            base_pattern == "P03_RAPID_FUND_MOVEMENT"
        ].to_numpy()
        device_reference = pd.read_csv(DEVICE_FILE, low_memory=False)
        rooted_mask = (
            device_reference["is_rooted_flag"]
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(["true", "1", "yes"])
        )
        rooted_device_ids = (
            device_reference.loc[rooted_mask, "device_id"]
            .astype(str)
            .to_numpy()
        )
        fraud_positive = _assign_behavioral_fraud_labels(
            frame,
            rapid_movement,
            burst_normal,
            group_count,
            rooted_device_ids,
            rng,
        )

    if fraud_label_mode == "v2":
        frame.loc[fraud_positive, "fraud_label"] = "SUSPICIOUS"
        frame.loc[
            fraud_from_normal_behavior, "synthetic_pattern"
        ] = "FRAUD_LIKE_LEGITIMATE_BEHAVIOR"

    frame["_sort_time"] = pd.to_datetime(frame["value_datetime_utc"], utc=True)
    frame = frame.sort_values(
        ["_sort_time", "transaction_id"], kind="mergesort"
    ).drop(columns="_sort_time").reset_index(drop=True)

    aml_counts = frame["scenario_label"].value_counts().to_dict()
    fraud_counts = frame["fraud_label"].value_counts().to_dict()
    if aml_counts != {"NORMAL": 89_500, "SUSPICIOUS": 10_500}:
        raise RuntimeError(f"Distribusi AML v2 salah: {aml_counts}")
    if fraud_counts != {"NORMAL": 98_000, "SUSPICIOUS": 2_000}:
        raise RuntimeError(f"Distribusi fraud v2 salah: {fraud_counts}")

    output_path = TRANSACTION_DIR / output_name
    frame.to_csv(output_path, index=False)
    print(f"Dataset realistis sintetis tersimpan: {output_path}")
    print(f"Rows: {len(frame):,}; AML labels: {aml_counts}; fraud labels: {fraud_counts}; seed: {SEED}")
    print(
        f"Hard normal rows: {len(normal_hard):,}; "
        f"hard suspicious rows: {len(suspicious_hard):,}; "
        f"label swaps: {noise_count:,} per direction"
    )
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate realistic synthetic training data"
    )
    parser.add_argument(
        "--fraud-label-mode", choices=["v2", "behavioral_v3"], default="behavioral_v3"
    )
    parser.add_argument("--output-name")
    args = parser.parse_args()
    generate_realistic_training_dataset(
        output_name=args.output_name
        or (
            OUTPUT_V3_NAME
            if args.fraud_label_mode == "behavioral_v3"
            else OUTPUT_NAME
        ),
        fraud_label_mode=args.fraud_label_mode,
    )
