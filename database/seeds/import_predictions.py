
import csv
import time
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "data" / "fcip_scored_transactions.csv"
BATCH_SIZE = 50000
MODEL_NAME = "RandomForest"

load_dotenv(ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL tidak ditemukan di file .env")

SQL = """
INSERT INTO public.model_predictions (
    source_transaction_id,
    model_name,
    model_version,
    prediction_label,
    risk_score,
    threshold,
    prediction_source
)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (source_transaction_id, model_name)
DO UPDATE SET
    prediction_label = EXCLUDED.prediction_label,
    risk_score = EXCLUDED.risk_score,
    prediction_source = EXCLUDED.prediction_source,
    created_at = NOW();
"""

def convert(row):
    transaction_id = row["transaction_id"].strip()
    prediction = row["prediction"].strip().upper()

    if not transaction_id:
        raise ValueError("Ditemukan transaction_id kosong")

    if prediction not in {"NORMAL", "SUSPICIOUS"}:
        raise ValueError(
            f"Label prediksi tidak dikenal: {prediction}"
        )

    risk_score = float(row["risk_score"])

    if not 0 <= risk_score <= 1:
        raise ValueError(
            f"risk_score di luar rentang 0-1: {risk_score}"
        )

    return (
        transaction_id,
        MODEL_NAME,
        None,           # Versi model belum ditetapkan
        prediction,
        risk_score,
        None,           # Threshold tidak diasumsikan
        "BATCH",
    )

def save_batch(batch):
    while True:
        try:
            with psycopg.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:
                    cur.executemany(SQL, batch)
            return
        except psycopg.OperationalError as exc:
            print(f"Koneksi terputus: {exc}")
            print("Mencoba ulang batch dalam 5 detik...")
            time.sleep(5)

def main():
    if not CSV_PATH.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {CSV_PATH}")

    total = 0
    batch = []

    with CSV_PATH.open(
        "r", newline="", encoding="utf-8-sig"
    ) as file:
        reader = csv.DictReader(file)

        required = {
            "transaction_id", "prediction", "risk_score"
        }
        missing = required - set(reader.fieldnames or [])

        if missing:
            raise ValueError(
                f"Kolom CSV tidak ditemukan: {sorted(missing)}"
            )

        for row in reader:
            batch.append(convert(row))

            if len(batch) >= BATCH_SIZE:
                save_batch(batch)
                total += len(batch)
                print(f"{total:,} baris diproses...")
                batch.clear()

        if batch:
            save_batch(batch)
            total += len(batch)

    print(f"SELESAI: {total:,} baris CSV diproses.")

if __name__ == "__main__":
    main()
