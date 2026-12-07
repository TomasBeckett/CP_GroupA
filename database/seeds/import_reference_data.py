from __future__ import annotations
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
BATCH_SIZE = 500

load_dotenv(ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise SystemExit("DATABASE_URL belum diatur. Isi file D:\\TAP\\.env terlebih dahulu.")

def clean(value):
    if value is None:
        return None
    value = value.strip()
    return value if value else None

def number(value, cast):
    value = clean(value)
    if value is None:
        return None
    try:
        return cast(float(value)) if cast is int else cast(value)
    except (ValueError, TypeError):
        return None

def batches(reader, size=BATCH_SIZE):
    batch = []
    for row in reader:
        batch.append(row)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch

def import_csv(conn, filename, label, prepare, sql, conflict_key):
    import csv
    path = DATA_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {path}")
    total = 0
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for batch in batches(reader):
            rows = [prepare(row) for row in batch]
            with conn.cursor() as cur:
                cur.executemany(sql, rows)
            conn.commit()
            total += len(rows)
            print(f"{label}: {total:,} baris diproses...")
    print(f"SELESAI {label}: {total:,} baris diproses (upsert key: {conflict_key}).")

def import_customers(conn):
    sql = """
    INSERT INTO public.customers
      (customer_id, source_customer_id, full_name, kyc_status,
       kyc_completeness_score, customer_status, source_system, raw_data)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
    ON CONFLICT (customer_id) DO UPDATE SET
      source_customer_id=EXCLUDED.source_customer_id, full_name=EXCLUDED.full_name,
      kyc_status=EXCLUDED.kyc_status,
      kyc_completeness_score=EXCLUDED.kyc_completeness_score,
      customer_status=EXCLUDED.customer_status,
      source_system=EXCLUDED.source_system, raw_data=EXCLUDED.raw_data
    """
    def prep(r):
        return (clean(r.get("customer_id")), clean(r.get("source_customer_id")),
                clean(r.get("full_name")), clean(r.get("kyc_status")),
                number(r.get("kyc_completeness_score"), float),
                clean(r.get("customer_status")), clean(r.get("source_system")),
                Jsonb(dict(r)))
    import_csv(conn, "customer_10000_fcip_synthetic.csv", "customers", prep, sql, "customer_id")

def import_devices(conn):
    sql = """
    INSERT INTO public.devices
      (device_id, device_type, os_family, app_version, first_seen, last_seen,
       is_emulator_flag, is_rooted_flag, specificity_flag, source_system, raw_data)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON CONFLICT (device_id) DO UPDATE SET
      device_type=EXCLUDED.device_type, os_family=EXCLUDED.os_family,
      app_version=EXCLUDED.app_version, first_seen=EXCLUDED.first_seen,
      last_seen=EXCLUDED.last_seen, is_emulator_flag=EXCLUDED.is_emulator_flag,
      is_rooted_flag=EXCLUDED.is_rooted_flag,
      specificity_flag=EXCLUDED.specificity_flag,
      source_system=EXCLUDED.source_system, raw_data=EXCLUDED.raw_data
    """
    def prep(r):
        return (clean(r.get("device_id")), clean(r.get("device_type")),
                clean(r.get("os_family")), clean(r.get("app_version")),
                clean(r.get("first_seen")), clean(r.get("last_seen")),
                clean(r.get("is_emulator_flag")), clean(r.get("is_rooted_flag")),
                clean(r.get("specificity_flag")), clean(r.get("source_system")),
                Jsonb(dict(r)))
    import_csv(conn, "FCIP_Device_10000_FINAL.csv", "devices", prep, sql, "device_id")

def import_merchants(conn):
    sql = """
    INSERT INTO public.merchants
      (merchant_id, business_customer_id, merchant_name, mcc, mcc_description,
       status, onboarded_date, outlet_count, source_system, mcc_flag, raw_data)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON CONFLICT (merchant_id) DO UPDATE SET
      business_customer_id=EXCLUDED.business_customer_id,
      merchant_name=EXCLUDED.merchant_name, mcc=EXCLUDED.mcc,
      mcc_description=EXCLUDED.mcc_description, status=EXCLUDED.status,
      onboarded_date=EXCLUDED.onboarded_date, outlet_count=EXCLUDED.outlet_count,
      source_system=EXCLUDED.source_system, mcc_flag=EXCLUDED.mcc_flag,
      raw_data=EXCLUDED.raw_data
    """
    def prep(r):
        return (clean(r.get("merchant_id")), clean(r.get("business_customer_id")),
                clean(r.get("merchant_name")), clean(r.get("mcc")),
                clean(r.get("mcc_description")), clean(r.get("status")),
                clean(r.get("onboarded_date")), number(r.get("outlet_count"), int),
                clean(r.get("source_system")), clean(r.get("mcc_flag")),
                Jsonb(dict(r)))
    import_csv(conn, "merchant_2000_fcip_synthetic.csv", "merchants", prep, sql, "merchant_id")

def import_accounts(conn):
    sql = """
    INSERT INTO public.accounts
      (external_account_id, source_account_id, account_type, customer_id,
       currency, status, opened_date, raw_data)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
    ON CONFLICT (external_account_id) DO UPDATE SET
      source_account_id=EXCLUDED.source_account_id,
      account_type=EXCLUDED.account_type, customer_id=EXCLUDED.customer_id,
      currency=EXCLUDED.currency, status=EXCLUDED.status,
      opened_date=EXCLUDED.opened_date, raw_data=EXCLUDED.raw_data
    """
    def prep(r):
        source_id = clean(r.get("account_id"))
        return (source_id, clean(r.get("source_account_id")),
                clean(r.get("account_type")), clean(r.get("customer_id")),
                clean(r.get("currency")), clean(r.get("status")),
                clean(r.get("opened_date")), Jsonb(dict(r)))
    import_csv(conn, "FCIP_E04_Account_Wallet_FINAL_15000.csv", "accounts",
               prep, sql, "external_account_id")

def main():
    print("Menguji koneksi Supabase PostgreSQL...")
    with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), current_user")
            db, user = cur.fetchone()
        print(f"Koneksi berhasil. Database={db}; user={user}")
        print("Impor referensi berjalan dalam batch 500 baris.")
        import_customers(conn)
        import_devices(conn)
        import_merchants(conn)
        import_accounts(conn)
        with conn.cursor() as cur:
            for table in ("customers", "devices", "merchants", "accounts"):
                cur.execute(f"SELECT COUNT(*) FROM public.{table}")
                print(f"Jumlah saat ini di {table}: {cur.fetchone()[0]:,}")
    print("Selesai. Script ini tidak mengimpor transaksi, predictions, atau alerts.")

if __name__ == "__main__":
    main()
