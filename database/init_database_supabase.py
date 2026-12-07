"""Verify Supabase PostgreSQL connectivity and initialize schema_supabase.sql."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from database.db_supabase import check_connection, get_raw_connection


def init_supabase_db(apply_schema: bool = True) -> bool:
    print("=" * 60)
    print("KONEKSI & INISIALISASI SUPABASE (POSTGRESQL)")
    print("=" * 60)

    status = check_connection()
    if not status["ok"]:
        print(f"[ERROR] Gagal terhubung ke Supabase pada {status['host']}:{status['port']}")
        print(f"Detail error: {status.get('error')}")
        print("Pastikan password di .env / .env.supabase sudah benar dan psycopg sudah terpasang.")
        return False

    print(f"[OK] Terhubung ke PostgreSQL: {status['server_version']}")
    print(f"[INFO] Host: {status['host']}:{status['port']}, DB: {status['database']}, User: {status['user']}")

    if apply_schema:
        schema_path = Path(__file__).resolve().parent / "schema_supabase.sql"
        if not schema_path.exists():
            print(f"[ERROR] File schema_supabase.sql tidak ditemukan di: {schema_path}")
            return False

        schema_sql = schema_path.read_text(encoding="utf-8")
        print(f"[INFO] Menjalankan {schema_path.name}...")
        conn = get_raw_connection(include_db=True)
        try:
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(schema_sql)
            print("[OK] Seluruh tabel, indeks, trigger, dan seed berhasil diterapkan!")
        except Exception as exc:
            print(f"[ERROR] Gagal menjalankan schema_supabase.sql: {exc}")
            return False
        finally:
            conn.close()

    conn = get_raw_connection(include_db=True)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
            )
            tables = [row["tablename"] for row in cur.fetchall()]
        print(f"[OK] Tabel terdaftar pada schema `public` ({len(tables)} tabel):")
        for table_name in tables:
            print(f"  - {table_name}")
    finally:
        conn.close()

    print("=" * 60)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test Supabase connection and optionally apply schema_supabase.sql.")
    parser.add_argument("--check-only", action="store_true", help="Hanya cek koneksi dan daftar tabel tanpa menjalankan schema.")
    args = parser.parse_args()

    ok = init_supabase_db(apply_schema=not args.check_only)
    sys.exit(0 if ok else 1)
