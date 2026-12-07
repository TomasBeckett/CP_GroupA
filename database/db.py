"""Local MySQL/MariaDB database connection manager for Financial Crime Platform."""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

import pymysql
import pymysql.cursors
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "financial_crime")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_SSL = os.getenv("DB_SSL", "false").strip().lower() in {"1", "true", "yes"}


def get_raw_connection(include_db: bool = True) -> pymysql.Connection:
    """Return a raw PyMySQL connection."""
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME if include_db else None,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        ssl_verify_cert=DB_SSL,
        ssl_verify_identity=DB_SSL,
    )


@contextmanager
def get_db_cursor(commit: bool = False) -> Generator[pymysql.cursors.DictCursor, None, None]:
    """Context manager for obtaining a database cursor with automatic rollback/commit."""
    conn = get_raw_connection(include_db=True)
    try:
        with conn.cursor() as cur:
            yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query_all(sql: str, params: Optional[tuple | list | dict] = None) -> List[Dict[str, Any]]:
    """Execute a SELECT query and return all matching rows as dictionaries."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def query_one(sql: str, params: Optional[tuple | list | dict] = None) -> Optional[Dict[str, Any]]:
    """Execute a SELECT query and return the first matching row as a dictionary."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def execute_stmt(sql: str, params: Optional[tuple | list | dict] = None, commit: bool = True) -> int:
    """Execute an INSERT, UPDATE, or DELETE statement and return affected rows."""
    with get_db_cursor(commit=commit) as cur:
        affected = cur.execute(sql, params)
        return affected


def check_connection() -> Dict[str, Any]:
    """Check MySQL connectivity and database existence."""
    try:
        conn = get_raw_connection(include_db=False)
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION() AS ver")
            version = cur.fetchone()["ver"]
            cur.execute("SHOW DATABASES LIKE %s", (DB_NAME,))
            db_exists = bool(cur.fetchone())
        conn.close()
        return {
            "ok": True,
            "host": DB_HOST,
            "port": DB_PORT,
            "database": DB_NAME,
            "user": DB_USER,
            "server_version": version,
            "db_exists": db_exists,
        }
    except Exception as exc:
        return {
            "ok": False,
            "host": DB_HOST,
            "port": DB_PORT,
            "database": DB_NAME,
            "user": DB_USER,
            "error": str(exc),
        }
