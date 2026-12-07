"""Import FCIP dataset (Customers, Devices, Merchants, Accounts, Counterparties, Transactions, ML Predictions, Alerts) into local MySQL / MariaDB."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from database.db import get_raw_connection, DB_NAME, query_one

DATA_DIR = ROOT / "database" / "dataset"
MODELS_DIR = ROOT / "backend" / "models"
STAGING_DIR = DATA_DIR / "transaction" / "staging_uploads"


def clean_str(val: Any) -> Optional[str]:
    if val is None or pd.isna(val):
        return None
    s = str(val).strip()
    return s if s and s.lower() != "nan" else None


def clean_num(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    try:
        f = float(val)
        return f if np.isfinite(f) else None
    except (ValueError, TypeError):
        return None


def clean_int(val: Any) -> Optional[int]:
    n = clean_num(val)
    return int(n) if n is not None else None


def clean_dt(val: Any) -> Optional[str]:
    s = clean_str(val)
    if not s:
        return None
    try:
        dt = pd.to_datetime(s, errors="coerce")
        if pd.isna(dt):
            return None
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def import_customers(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM customers")
        if cur.fetchone()["c"] >= 10000:
            print("[SKIP] Customers sudah lengkap (10.000 baris).")
            return 10000

    path = DATA_DIR / "customer_10000_fcip_synthetic.csv"
    if not path.exists():
        path = ROOT / "customer_10000_fcip_synthetic.csv"
    if not path.exists():
        print(f"[SKIP] Customer CSV tidak ditemukan di: {path}")
        return 0

    print(f"\n[1/10] Mengimpor CUSTOMERS dari {path.name}...")
    t0 = time.time()
    df = pd.read_csv(path, low_memory=False)
    sql = """
    INSERT INTO customers (
        customer_id, source_customer_id, full_name, aliases, date_of_birth,
        place_of_birth, gender, nationality, national_id_reference, occupation,
        income_band, registered_address, phone, email, onboarding_date,
        kyc_status, kyc_completeness_score, customer_status, resolved_entity_id,
        source_system, ingested_at, record_version, synthetic_pattern, scenario_label
    ) VALUES (
        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
    ) ON DUPLICATE KEY UPDATE
        full_name=VALUES(full_name), customer_status=VALUES(customer_status)
    """
    batch = []
    total = 0
    with conn.cursor() as cur:
        for r in df.itertuples(index=False):
            batch.append((
                clean_str(r[0]), clean_str(r[1]), clean_str(r[2]), clean_str(r[3]),
                clean_str(r[4]), clean_str(r[5]), clean_str(r[6]), clean_str(r[7]),
                clean_str(r[8]), clean_str(r[9]), clean_str(r[10]), clean_str(r[11]),
                clean_str(r[12]), clean_str(r[13]), clean_dt(r[14]), clean_str(r[15]),
                clean_num(r[16]), clean_str(r[17]), clean_str(r[18]), clean_str(r[19]),
                clean_dt(r[20]), clean_int(r[21]) or 1, clean_str(r[22]), clean_str(r[23])
            ))
            if len(batch) >= 2000:
                cur.executemany(sql, batch)
                conn.commit()
                total += len(batch)
                batch = []
        if batch:
            cur.executemany(sql, batch)
            conn.commit()
            total += len(batch)
    print(f"  -> Selesai: {total:,} pelanggan diimpor dalam {time.time() - t0:.2f}s.")
    return total


def import_devices(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM devices")
        if cur.fetchone()["c"] >= 10000:
            print("[SKIP] Devices sudah lengkap (10.000 baris).")
            return 10000

    path = DATA_DIR / "FCIP_Device_10000_FINAL.csv"
    if not path.exists():
        path = ROOT / "FCIP_Device_10000_FINAL.csv"
    if not path.exists():
        print(f"[SKIP] Device CSV tidak ditemukan di: {path}")
        return 0

    print(f"\n[2/10] Mengimpor DEVICES dari {path.name}...")
    t0 = time.time()
    df = pd.read_csv(path, low_memory=False)
    sql = """
    INSERT INTO devices (
        device_id, device_type, os_family, app_version, first_seen,
        last_seen, is_emulator_flag, is_rooted_flag, specificity_flag, source_system
    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE device_type=VALUES(device_type)
    """
    batch = []
    total = 0
    with conn.cursor() as cur:
        for r in df.itertuples(index=False):
            batch.append((
                clean_str(r[0]), clean_str(r[1]), clean_str(r[2]), clean_str(r[3]),
                clean_dt(r[4]), clean_dt(r[5]), 1 if bool(r[6]) else 0,
                1 if bool(r[7]) else 0, clean_str(r[8]), clean_str(r[9])
            ))
            if len(batch) >= 2000:
                cur.executemany(sql, batch)
                conn.commit()
                total += len(batch)
                batch = []
        if batch:
            cur.executemany(sql, batch)
            conn.commit()
            total += len(batch)
    print(f"  -> Selesai: {total:,} perangkat diimpor dalam {time.time() - t0:.2f}s.")
    return total


def import_merchants(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM merchants")
        if cur.fetchone()["c"] >= 2000:
            print("[SKIP] Merchants sudah lengkap (2.000 baris).")
            return 2000

    path = DATA_DIR / "merchant_2000_fcip_synthetic.csv"
    if not path.exists():
        path = ROOT / "merchant_2000_fcip_synthetic.csv"
    if not path.exists():
        print(f"[SKIP] Merchant CSV tidak ditemukan di: {path}")
        return 0

    print(f"\n[3/10] Mengimpor MERCHANTS dari {path.name}...")
    t0 = time.time()
    df = pd.read_csv(path, low_memory=False)
    sql = """
    INSERT INTO merchants (
        merchant_id, business_customer_id, merchant_name, mcc, mcc_description,
        declared_expected_volume_band, declared_expected_ticket_band, onboarded_date,
        status, settlement_account_id, operating_hours_declared, outlet_count,
        source_system, mcc_flag
    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE merchant_name=VALUES(merchant_name)
    """
    batch = []
    total = 0
    with conn.cursor() as cur:
        for r in df.itertuples(index=False):
            batch.append((
                clean_str(r[0]), clean_str(r[1]), clean_str(r[2]), clean_int(r[3]),
                clean_str(r[4]), clean_str(r[5]), clean_str(r[6]), clean_dt(r[7]),
                clean_str(r[8]), clean_str(r[9]), clean_str(r[10]),
                clean_int(r[11]) or 1, clean_str(r[12]), clean_str(r[13])
            ))
            if len(batch) >= 1000:
                cur.executemany(sql, batch)
                conn.commit()
                total += len(batch)
                batch = []
        if batch:
            cur.executemany(sql, batch)
            conn.commit()
            total += len(batch)
    print(f"  -> Selesai: {total:,} merchant diimpor dalam {time.time() - t0:.2f}s.")
    return total


def import_accounts(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM accounts")
        if cur.fetchone()["c"] >= 15000:
            print("[SKIP] Accounts sudah lengkap (15.000 baris).")
            return 15000

    path = DATA_DIR / "FCIP_E04_Account_Wallet_FINAL_15000.csv"
    if not path.exists():
        path = ROOT / "FCIP_E04_Account_Wallet_FINAL_15000.csv"
    if not path.exists():
        print(f"[SKIP] Account CSV tidak ditemukan di: {path}")
        return 0

    print(f"\n[4/10] Mengimpor ACCOUNTS dari {path.name}...")
    t0 = time.time()
    df = pd.read_csv(path, low_memory=False)
    sql = """
    INSERT INTO accounts (
        account_id, source_account_id, customer_id, owner_type, account_type,
        currency, opened_date, closed_date, status, balance_snapshot,
        balance_snapshot_at, last_transaction_datetime, source_system
    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE status=VALUES(status)
    """
    batch = []
    total = 0
    with conn.cursor() as cur:
        for r in df.itertuples(index=False):
            batch.append((
                clean_str(r[0]), clean_str(r[1]), clean_str(r[2]), clean_str(r[3]),
                clean_str(r[4]), clean_str(r[5]) or "IDR", clean_dt(r[6]), clean_dt(r[7]),
                clean_str(r[8]), clean_num(r[9]) or 0.0, clean_dt(r[10]), clean_dt(r[11]),
                clean_str(r[12])
            ))
            if len(batch) >= 2000:
                cur.executemany(sql, batch)
                conn.commit()
                total += len(batch)
                batch = []
        if batch:
            cur.executemany(sql, batch)
            conn.commit()
            total += len(batch)
    print(f"  -> Selesai: {total:,} akun diimpor dalam {time.time() - t0:.2f}s.")
    return total


def import_counterparties(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM counterparties")
        if cur.fetchone()["c"] >= 20000:
            print("[SKIP] Counterparties sudah lengkap (20.000 baris).")
            return 20000

    path = DATA_DIR / "FCIP_Transaction_350000_FK_FIXED.csv"
    if not path.exists():
        path = ROOT / "FCIP_Transaction_350000_FK_FIXED.csv"
    if not path.exists():
        print(f"[SKIP] Transaksi CSV tidak ditemukan di: {path}")
        return 0

    print(f"\n[5/10] Ekstraksi dan Impor COUNTERPARTIES...")
    t0 = time.time()
    df = pd.read_csv(path, usecols=["counterparty_id", "counterparty_country"], low_memory=False)
    cps = df.dropna(subset=["counterparty_id"]).drop_duplicates(subset=["counterparty_id"])
    sql = """
    INSERT INTO counterparties (counterparty_id, counterparty_country, counterparty_name, risk_level)
    VALUES (%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE counterparty_country=VALUES(counterparty_country)
    """
    batch = []
    total = 0
    with conn.cursor() as cur:
        for r in cps.itertuples(index=False):
            cid = clean_str(r[0])
            country = clean_str(r[1]) or "ID"
            name = f"Counterparty {cid}"
            batch.append((cid, country, name, "LOW"))
            if len(batch) >= 2000:
                cur.executemany(sql, batch)
                conn.commit()
                total += len(batch)
                batch = []
        if batch:
            cur.executemany(sql, batch)
            conn.commit()
            total += len(batch)
    print(f"  -> Selesai: {total:,} counterparty diimpor dalam {time.time() - t0:.2f}s.")
    return total


def import_transactions(conn, limit: Optional[int] = None) -> int:
    path = DATA_DIR / "FCIP_Transaction_350000_FK_FIXED.csv"
    if not path.exists():
        path = ROOT / "FCIP_Transaction_350000_FK_FIXED.csv"
    if not path.exists():
        print(f"[SKIP] Transaksi CSV tidak ditemukan di: {path}")
        return 0

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM transactions")
        existing_count = cur.fetchone()["c"]

    target_total = limit or 350000
    if existing_count >= target_total:
        print(f"\n[6/10] TRANSAKSI sudah lengkap ({existing_count:,} baris). Melewati impor transaksi.")
        return existing_count

    print(f"\n[6/10] Melanjutkan impor TRANSAKSI ({existing_count:,} baris sudah ada, target: {target_total:,})...")
    t0 = time.time()

    sql = """
    INSERT INTO transactions (
        transaction_id, source_transaction_reference, idempotency_key, source_system_code,
        account_id, entity_id, counterparty_id, merchant_id, device_id, direction,
        amount_original, currency_original, amount_idr, fx_rate_reference,
        value_datetime_utc, business_date, channel, transaction_type, counterparty_country,
        ip_address, status_from_source, batch_id, late_arrival_flag, lag_days,
        synthetic_pattern, scenario_label, created_at
    ) VALUES (
        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
    ) ON DUPLICATE KEY UPDATE amount_idr=VALUES(amount_idr)
    """

    chunk_size = 10000
    total = existing_count
    skip_rows = existing_count

    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        cur.execute("SET UNIQUE_CHECKS = 0")
        reader = pd.read_csv(path, skiprows=range(1, skip_rows + 1) if skip_rows > 0 else None, chunksize=chunk_size, low_memory=False)
        for chunk in reader:
            batch = []
            for r in chunk.itertuples(index=False):
                tx_id = clean_str(r[0])
                if not tx_id:
                    continue
                batch.append((
                    tx_id, clean_str(r[1]), clean_str(r[2]), clean_str(r[3]),
                    clean_str(r[4]), clean_str(r[5]), clean_str(r[6]), clean_str(r[7]),
                    clean_str(r[8]), clean_str(r[9]), clean_num(r[10]), clean_str(r[11]),
                    clean_num(r[12]) or 0.0, clean_num(r[13]) or 1.0, clean_dt(r[14]),
                    clean_str(r[15]), clean_str(r[16]), clean_str(r[17]), clean_str(r[18]),
                    clean_str(r[19]), clean_str(r[20]), clean_str(r[21]),
                    1 if bool(r[22]) else 0, clean_int(r[23]) or 0, clean_str(r[25]),
                    clean_str(r[26]), clean_dt(r[24])
                ))
            if batch:
                cur.executemany(sql, batch)
                conn.commit()
                total += len(batch)
                print(f"  ... {total:,} / {target_total:,} transaksi ({total/target_total*100:.1f}%)...")
            if limit and total >= limit:
                break
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        cur.execute("SET UNIQUE_CHECKS = 1")
    print(f"  -> Selesai: {total:,} transaksi berhasil diimpor dalam {time.time() - t0:.2f} detik.")
    return total


def import_model_versions(conn) -> int:
    print("\n[7/10] Mendaftarkan MODEL_VERSIONS...")
    sql = """
    INSERT INTO model_versions (model_id, model_name, model_type, version, file_path, metrics_json, is_active)
    VALUES (%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE model_name=VALUES(model_name), metrics_json=VALUES(metrics_json)
    """
    aml_metrics = {}
    aml_metrics_path = MODELS_DIR / "aml" / "fcip_model_metrics.json"
    if not aml_metrics_path.exists():
        aml_metrics_path = MODELS_DIR / "aml" / "AML_RANDOM_FOREST_METRICS.json"
    if aml_metrics_path.exists():
        try:
            aml_metrics = json.loads(aml_metrics_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    fraud_metrics = {}
    fraud_metrics_path = MODELS_DIR / "fraud" / "fcip_fraud_metrics.json"
    if fraud_metrics_path.exists():
        try:
            fraud_metrics = json.loads(fraud_metrics_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    rows = [
        ("AML_RF_V1", "Random Forest AML Pipeline", "RANDOM_FOREST_AML", "1.0", "backend/models/aml/aml_random_forest_pipeline.joblib", json.dumps(aml_metrics), 1),
        ("FRAUD_IF_V1", "Isolation Forest Fraud Detection", "ISOLATION_FOREST_FRAUD", "1.0", "backend/models/fraud/fcip_fraud_isolation_forest_pipeline.joblib", json.dumps(fraud_metrics), 1),
    ]
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
        conn.commit()
    print(f"  -> Selesai: {len(rows)} versi model terdaftar.")
    return len(rows)


def import_upload_batches(conn) -> int:
    print("\n[8/10] Mengimpor UPLOAD_BATCHES...")
    registry_file = STAGING_DIR / "dataset_registry.json"
    batches = []
    if registry_file.exists():
        try:
            batches = json.loads(registry_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    sql = """
    INSERT INTO upload_batches (
        batch_id, filename, dataset_name, total_rows, predicted_suspicious,
        predicted_normal, high_risk, medium_risk, low_risk, source_label_summary, status
    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE total_rows=VALUES(total_rows), dataset_name=VALUES(dataset_name)
    """
    rows = []
    for b in batches:
        stats = b.get("scoring_stats") or {}
        rows.append((
            clean_str(b.get("dataset_id")), clean_str(b.get("filename")), clean_str(b.get("dataset_name")),
            clean_int(b.get("rows")) or clean_int(stats.get("total_rows")) or 0,
            clean_int(stats.get("predicted_suspicious")) or 0, clean_int(stats.get("predicted_normal")) or 0,
            clean_int(stats.get("high_risk")) or 0, clean_int(stats.get("medium_risk")) or 0,
            clean_int(stats.get("low_risk")) or 0, clean_str(b.get("label_summary")),
            clean_str(b.get("status")) or "VALIDATED"
        ))
    if not rows:
        rows.append(("BATCH-BASELINE-350K", "FCIP_Transaction_350000_FK_FIXED.csv", "FCIP Full Portfolio 350k", 350000, 24, 349976, 12, 10, 2, "SUSPICIOUS: 20000, NORMAL: 330000", "VALIDATED"))

    with conn.cursor() as cur:
        cur.executemany(sql, rows)
        conn.commit()
    print(f"  -> Selesai: {len(rows)} upload batches tersimpan.")
    return len(rows)


def import_predictions_and_alerts(conn) -> int:
    print("\n[9/10] Mengimpor ML PREDICTIONS & ALERTS...")
    scored_file = DATA_DIR / "fcip_scored_transactions.csv"
    if not scored_file.exists():
        print(f"[SKIP] fcip_scored_transactions.csv tidak ditemukan.")
        return 0

    t0 = time.time()
    df = pd.read_csv(scored_file, low_memory=False)
    print(f"  Membaca {len(df):,} baris hasil scoring...")

    aml_sql = """
    INSERT INTO aml_predictions (prediction_id, transaction_id, upload_batch_id, prediction, risk_score, risk_level, model_version)
    VALUES (%s,%s,%s,%s,%s,%s,'1.0')
    ON DUPLICATE KEY UPDATE risk_score=VALUES(risk_score), risk_level=VALUES(risk_level)
    """

    fraud_sql = """
    INSERT INTO fraud_predictions (prediction_id, transaction_id, upload_batch_id, prediction, anomaly_score, risk_score, model_version)
    VALUES (%s,%s,%s,%s,%s,%s,'1.0')
    ON DUPLICATE KEY UPDATE risk_score=VALUES(risk_score)
    """

    alert_sql = """
    INSERT INTO alerts (
        alert_id, transaction_id, account_id, alert_type, priority, risk_score,
        risk_level, prediction, synthetic_pattern, amount_idr, status, assignee,
        sla, reason, source_label, is_uploaded, is_latest, upload_batch_id, dataset_name
    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE risk_score=VALUES(risk_score), is_latest=VALUES(is_latest)
    """

    with conn.cursor() as cur:
        cur.execute("SELECT transaction_id FROM transactions LIMIT 500000")
        existing_tx = {r["transaction_id"] for r in cur.fetchall()}

    valid_df = df[df["transaction_id"].astype(str).isin(existing_tx)].copy()
    print(f"  Baris valid yang cocok dengan tabel transactions: {len(valid_df):,}")

    aml_rows = []
    fraud_rows = []
    alert_rows = []

    for r in valid_df.itertuples(index=False):
        tx_id = clean_str(r[0])
        acct_id = clean_str(r[1])
        amount = clean_num(r[5]) or 0.0
        pattern = clean_str(r[10]) or clean_str(r[7]) or "AML_ALERT"
        score = clean_num(r[11]) or 0.0
        score_pct = clean_num(r[12]) or (score * 100.0)
        r_level = clean_str(r[13]) or ("CRITICAL" if score_pct >= 80 else "HIGH" if score_pct >= 60 else "MEDIUM" if score_pct >= 30 else "LOW")
        pred = clean_str(r[14]) or "NORMAL"
        is_up = 1 if bool(r[17]) else 0
        is_lat = 1 if bool(r[18]) else 0
        batch_id = clean_str(r[19])
        dataset_name = clean_str(r[20])
        src_lbl = clean_str(r[9]) or "—"
        priority = "Critical" if r_level == "CRITICAL" else "High" if r_level == "HIGH" else "Medium" if r_level == "MEDIUM" else "Low"

        aml_rows.append((f"AML-PRED-{tx_id}", tx_id, batch_id, pred, score, r_level))
        fraud_rows.append((f"FRD-PRED-{tx_id}", tx_id, batch_id, pred, -score, score))

        if pred == "SUSPICIOUS" or is_lat or is_up or score_pct >= 50:
            alert_id = f"ALR-{tx_id}"
            reason = f"Prediksi AML {score_pct:.2f}% [{r_level}]. Label: {src_lbl}."
            alert_rows.append((
                alert_id, tx_id, acct_id, "AML", priority, round(score_pct, 2),
                r_level, pred, pattern, amount, "OPEN", "Unassigned", "2h 15m",
                reason, src_lbl, is_up, is_lat, batch_id, dataset_name
            ))

    with conn.cursor() as cur:
        for i in range(0, len(aml_rows), 2500):
            cur.executemany(aml_sql, aml_rows[i:i+2500])
            cur.executemany(fraud_sql, fraud_rows[i:i+2500])
            conn.commit()

        if alert_rows:
            for i in range(0, len(alert_rows), 1000):
                cur.executemany(alert_sql, alert_rows[i:i+1000])
                conn.commit()

    print(f"  -> Selesai: {len(aml_rows):,} AML predictions, {len(fraud_rows):,} Fraud predictions, dan {len(alert_rows):,} alerts diimpor dalam {time.time() - t0:.2f} detik.")
    return len(alert_rows)


def import_operational_metadata(conn) -> None:
    print("\n[10/10] Mengimpor OPERASIONAL: INVESTIGATIONS (CASES), USERS, AUDIT LOGS...")
    user_sql = """
    INSERT INTO users (user_id, name, email, role, status, mfa_enabled, last_login)
    VALUES (%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE name=VALUES(name), role=VALUES(role)
    """
    users = [
        ("USR-0001", "Andi Saputra", "andi.saputra@nusantarapay.co.id", "Lead Investigator", "Active", 1, "10 minutes ago"),
        ("USR-0002", "Ratna Dewi", "ratna.dewi@nusantarapay.co.id", "MLRO", "Active", 1, "2 hours ago"),
        ("USR-0003", "Budi Santoso", "budi.santoso@nusantarapay.co.id", "Senior Investigator", "Active", 1, "1 day ago"),
        ("USR-0004", "Faisal Rahman", "faisal.rahman@nusantarapay.co.id", "Investigator", "Inactive", 1, "5 days ago"),
        ("USR-0005", "Taufik Hidayat", "taufik.hidayat@nusantarapay.co.id", "Analyst", "Active", 1, "3 hours ago"),
    ]

    case_sql = """
    INSERT INTO investigations (case_id, subject, exposure, case_type, transactions_count, entities_count, risk, status, assignee, sla)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON DUPLICATE KEY UPDATE status=VALUES(status)
    """
    cases = [
        ("CASE-2026-0042", "Hendra Wijaya", 824000000.0, "Structuring / Layering", 47, 6, "CRITICAL", "OPEN", "Andi Saputra", "6h 20m left"),
        ("CASE-2026-0051", "PT Cakra Niaga", 560000000.0, "Trade-based ML", 32, 4, "CRITICAL", "ESCALATED", "Dina Permata", "Overdue 2h"),
        ("CASE-2026-0048", "Siti Rahma", 185000000.0, "Rapid Cash-out", 28, 3, "HIGH", "IN PROGRESS", "Andi Saputra", "18h 45m left"),
        ("CASE-2026-0047", "Budi Santoso", 94000000.0, "Account Takeover", 12, 2, "HIGH", "IN PROGRESS", "Rizky Pratama", "1d 4h left"),
        ("CASE-2026-0046", "Dewi Lestari", 310000000.0, "Sanctions Screening", 8, 1, "CRITICAL", "PENDING REVIEW", "Dina Permata", "4h 10m left"),
        ("CASE-2026-0045", "Ahmad Pratama", 62500000.0, "Mule Network", 19, 5, "MEDIUM", "OPEN", "Unassigned", "2d 6h left"),
        ("CASE-2026-0044", "PT Surya Mandiri", 240000000.0, "Unusual Transfers", 21, 4, "MEDIUM", "IN PROGRESS", "Maya Putri", "2d 12h left"),
        ("CASE-2026-0043", "Fajar Nugraha", 19500000.0, "High-Frequency Deposits", 14, 1, "LOW", "CLOSED", "Rizky Pratama", "Resolved in SLA"),
    ]

    audit_sql = """
    INSERT INTO audit_logs (actor, event_type, target, result)
    VALUES (%s,%s,%s,%s)
    """
    audits = [
        ("Andi Saputra (demo)", "System Initialization", "financial_crime database", "Success"),
        ("Andi Saputra (demo)", "Model Pipeline Deployment", "aml_random_forest_pipeline.joblib", "Success"),
        ("System", "Dataset Import", "FCIP_Transaction_350000_FK_FIXED.csv", "Success"),
    ]

    with conn.cursor() as cur:
        cur.executemany(user_sql, users)
        cur.executemany(case_sql, cases)
        cur.executemany(audit_sql, audits)
        conn.commit()
    print("  -> Selesai: Users, Cases, dan Audit logs berhasil disimpan.")


def main():
    parser = argparse.ArgumentParser(description="Import FCIP data into local MySQL database.")
    parser.add_argument("--tx-limit", type=int, default=None, help="Limit number of transactions to import (default: all)")
    args = parser.parse_args()

    print("=" * 70)
    print("MIGRASI DATA FCIP KE MYSQL LOKAL: financial_crime")
    print("=" * 70)

    conn = get_raw_connection(include_db=True)
    try:
        t_start = time.time()
        import_customers(conn)
        import_devices(conn)
        import_merchants(conn)
        import_accounts(conn)
        import_counterparties(conn)
        import_transactions(conn, limit=args.tx_limit)
        import_model_versions(conn)
        import_upload_batches(conn)
        import_predictions_and_alerts(conn)
        import_operational_metadata(conn)

        with conn.cursor() as cur:
            print("\n" + "=" * 70)
            print("RINGKASAN DATA DATABASE financial_crime:")
            print("=" * 70)
            cur.execute("SHOW TABLES")
            tables = [list(r.values())[0] for r in cur.fetchall()]
            for t in sorted(tables):
                cur.execute(f"SELECT COUNT(*) AS c FROM `{t}`")
                count = cur.fetchone()["c"]
                print(f"  * {t:<22}: {count:>10,} baris")
            print("=" * 70)
            print(f"SELURUH DATA SELESAI DIIMPOR DALAM {time.time() - t_start:.2f} DETIK!")
            print("=" * 70)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
