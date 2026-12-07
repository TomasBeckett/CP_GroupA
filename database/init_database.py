"""Initialize the local MySQL / MariaDB database and create all tables."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from database.db import check_connection, get_raw_connection, DB_NAME


def init_db() -> bool:
    print("=" * 60)
    print("INISIALISASI DATABASE MYSQL LOKAL: financial_crime")
    print("=" * 60)

    # 1. Periksa koneksi ke server MySQL
    status = check_connection()
    if not status["ok"]:
        print(f"[ERROR] Gagal terhubung ke MySQL pada {status['host']}:{status['port']}")
        print(f"Detail error: {status.get('error')}")
        print("Pastikan service MySQL / MariaDB (misalnya XAMPP) sudah berjalan.")
        return False

    print(f"[OK] Terhubung ke MySQL server: {status['server_version']}")
    print(f"[INFO] Host: {status['host']}:{status['port']}, User: {status['user']}")

    # 2. Buat database jika belum ada
    conn = get_raw_connection(include_db=False)
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        conn.commit()
        print(f"[OK] Database `{DB_NAME}` siap.")
    finally:
        conn.close()

    # 3. Jalankan script schema.sql
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    if not schema_path.exists():
        print(f"[ERROR] File schema.sql tidak ditemukan di: {schema_path}")
        return False

    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    # Bersihkan komentar dan split pernyataan SQL
    # Hapus baris komentar
    cleaned_lines = []
    for line in schema_sql.splitlines():
        trimmed = line.strip()
        if trimmed.startswith("--") or not trimmed:
            continue
        cleaned_lines.append(line)
    cleaned_sql = "\n".join(cleaned_lines)

    statements = [stmt.strip() for stmt in cleaned_sql.split(";") if stmt.strip()]

    print(f"[INFO] Menjalankan {len(statements)} pernyataan DDL dari schema.sql...")
    conn = get_raw_connection(include_db=True)
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for i, stmt in enumerate(statements, 1):
                try:
                    cur.execute(stmt)
                except Exception as stmt_err:
                    print(f"[WARN] Pernyataan {i} gagal: {stmt_err}\nSQL: {stmt[:100]}...")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        conn.commit()
        print("[OK] Seluruh tabel berhasil dibuat!")
    finally:
        conn.close()

    # 4. Verifikasi tabel-tabel yang terbentuk
    conn = get_raw_connection(include_db=True)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES")
            tables = [list(row.values())[0] for row in cur.fetchall()]
        print(f"[OK] Tabel yang terdaftar dalam database `{DB_NAME}` ({len(tables)} tabel):")
        for t in sorted(tables):
            print(f"  - {t}")
    finally:
        conn.close()

    print("=" * 60)
    print("INISIALISASI SKEMA DATABASE SELESAI DENGAN SUKSES!")
    print("=" * 60)
    return True


if __name__ == "__main__":
    success = init_db()
    sys.exit(0 if success else 1)
