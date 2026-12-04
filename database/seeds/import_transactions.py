
import csv
import os
from pathlib import Path
import time
import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "FCIP_Transaction_350000_FK_FIXED.csv"
BATCH_SIZE = 50000

load_dotenv(ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise SystemExit("DATABASE_URL tidak ditemukan di D:\\TAP\\.env")

def clean(value):
    if value is None:
        return None
    value = value.strip()
    return value if value else None

def to_number(value):
    value = clean(value)
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None

def to_int(value):
    value = clean(value)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None

def prepare(row):
    transaction_id = clean(row.get("transaction_id"))
    if not transaction_id:
        raise ValueError("Ditemukan transaksi tanpa transaction_id")

    # amount_idr dipakai sebagai nilai nominal standar untuk analisis.
    amount = to_number(row.get("amount_idr"))

    return (
        transaction_id,
        clean(row.get("account_id")),  # external_account_id
        clean(row.get("merchant_id")),
        clean(row.get("device_id")),
        clean(row.get("value_datetime_utc")),
        amount,
        clean(row.get("currency_original")),
        clean(row.get("direction")),
        None,
        clean(row.get("channel")),
        clean(row.get("status_from_source")),
        clean(row.get("source_system_code")),
        clean(row.get("scenario_label")),
        clean(row.get("synthetic_pattern")),
        clean(row.get("business_date")),
        clean(row.get("counterparty_id")),
        clean(row.get("entity_id")),
        clean(row.get("source_transaction_reference")),
        clean(row.get("idempotency_key")),
        to_number(row.get("amount_original")),
        clean(row.get("currency_original")),
        to_number(row.get("fx_rate_reference")),
        clean(row.get("counterparty_country")),
        clean(row.get("ip_address")),
        clean(row.get("late_arrival_flag")),
        to_int(row.get("lag_days")),
        clean(row.get("batch_id")),
        clean(row.get("transaction_type")),  # actual_label sementara tidak diisi
        clean(row.get("source_system_code")), # source_name
        Jsonb(dict(row)),
    )

SQL = """
INSERT INTO public.transactions (
    source_transaction_id, external_account_id, merchant_id, device_id,
    transaction_timestamp, amount, currency, direction, transaction_type,
    channel, status_from_source, source_system_code, scenario_label,
    synthetic_pattern, business_date, counterparty_id, entity_id,
    source_transaction_reference, idempotency_key, amount_original,
    currency_original, fx_rate_reference, counterparty_country, ip_address,
    late_arrival_flag, lag_days, batch_id, actual_label, source_name, raw_data
)
VALUES (
    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s
)
ON CONFLICT (source_transaction_id) DO UPDATE SET
    external_account_id = EXCLUDED.external_account_id,
    merchant_id = EXCLUDED.merchant_id,
    device_id = EXCLUDED.device_id,
    transaction_timestamp = EXCLUDED.transaction_timestamp,
    amount = EXCLUDED.amount,
    currency = EXCLUDED.currency,
    direction = EXCLUDED.direction,
    transaction_type = EXCLUDED.transaction_type,
    channel = EXCLUDED.channel,
    status_from_source = EXCLUDED.status_from_source,
    source_system_code = EXCLUDED.source_system_code,
    scenario_label = EXCLUDED.scenario_label,
    synthetic_pattern = EXCLUDED.synthetic_pattern,
    business_date = EXCLUDED.business_date,
    counterparty_id = EXCLUDED.counterparty_id,
    entity_id = EXCLUDED.entity_id,
    source_transaction_reference = EXCLUDED.source_transaction_reference,
    idempotency_key = EXCLUDED.idempotency_key,
    amount_original = EXCLUDED.amount_original,
    currency_original = EXCLUDED.currency_original,
    fx_rate_reference = EXCLUDED.fx_rate_reference,
    counterparty_country = EXCLUDED.counterparty_country,
    ip_address = EXCLUDED.ip_address,
    late_arrival_flag = EXCLUDED.late_arrival_flag,
    lag_days = EXCLUDED.lag_days,
    batch_id = EXCLUDED.batch_id,
    actual_label = EXCLUDED.actual_label,
    source_name = EXCLUDED.source_name,
    raw_data = EXCLUDED.raw_data
"""

def main():
    if not DATA_FILE.exists():
        raise SystemExit(f"File CSV tidak ditemukan: {DATA_FILE}")

    print("Memeriksa koneksi Supabase dan file transaksi...")

    with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
        with DATA_FILE.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)

            required = {
                "transaction_id", "account_id", "merchant_id", "device_id",
                "value_datetime_utc", "amount_idr", "currency_original",
                "direction", "transaction_type", "channel",
                "status_from_source", "source_system_code",
                "scenario_label", "synthetic_pattern", "business_date",
            }
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise SystemExit(
                    "Kolom wajib tidak ditemukan: " + ", ".join(sorted(missing))
                )

            
            total = 0
            batch = []

            with conn.cursor() as cur:
                for row in reader:
                    prepared = prepare(row)
                    batch.append(prepared)

                    if len(batch) >= BATCH_SIZE:
                        cur.executemany(SQL, batch)
                        conn.commit()

                        total += len(batch)
                        print(f"{total:,} transaksi diproses...")
                        batch.clear()

                # Proses sisa baris jika jumlahnya bukan kelipatan batch
                if batch:
                    cur.executemany(SQL, batch)
                    conn.commit()

                    total += len(batch)
                    print(f"{total:,} transaksi diproses...")

            print(f"SELESAI: {total:,} baris sumber diproses.")


        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM public.transactions")
            print(f"Total baris transactions saat ini: {cur.fetchone()[0]:,}")

            cur.execute("""
                SELECT COUNT(DISTINCT source_transaction_id)
                FROM public.transactions
            """)
            print(
                "Jumlah source_transaction_id unik: "
                f"{cur.fetchone()[0]:,}"
            )

    print("Impor selesai. Belum ada prediksi atau alert yang dibuat.")

if __name__ == "__main__":
    main()
