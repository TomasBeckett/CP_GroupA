"""Supabase (PostgreSQL) database connection manager for database/ scripts.

Standalone counterpart to database/db.py using psycopg (v3) or psycopg2.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

supabase_env_path = ROOT / ".env.supabase"
if supabase_env_path.exists():
    load_dotenv(supabase_env_path)

env_path = ROOT / ".env"
if env_path.exists():
    load_dotenv(env_path, override=True)

DATABASE_URL = os.getenv("DATABASE_URL", "")
DB_HOST = os.getenv("DB_HOST", "db.nxwhemafhfvvppxsiqoo.supabase.co")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "postgres")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_SSLMODE = os.getenv("DB_SSLMODE", "require")

_PLACEHOLDER_PW = "[YOUR-DATABASE-PASSWORD]"


def _connect_params(include_db: bool = True) -> Dict[str, Any]:
    if include_db and DATABASE_URL and _PLACEHOLDER_PW not in DATABASE_URL:
        return {"conninfo": DATABASE_URL}

    if not DB_PASSWORD or DB_PASSWORD == _PLACEHOLDER_PW:
        raise ValueError(
            "DB_PASSWORD / DATABASE_URL Supabase belum diisi. "
            "Atur password database di file .env atau .env.supabase."
        )

    return {
        "host": DB_HOST,
        "port": DB_PORT,
        "dbname": DB_NAME if include_db else "postgres",
        "user": DB_USER,
        "password": DB_PASSWORD,
        "sslmode": DB_SSLMODE,
    }


def get_raw_connection(include_db: bool = True) -> Any:
    """Return a raw PostgreSQL connection returning dict rows by default."""
    params = _connect_params(include_db=include_db)

    try:
        import psycopg
        from psycopg.rows import dict_row

        if "conninfo" in params:
            return psycopg.connect(params["conninfo"], row_factory=dict_row, autocommit=False)
        return psycopg.connect(
            host=params["host"],
            port=params["port"],
            dbname=params["dbname"],
            user=params["user"],
            password=params["password"],
            sslmode=params["sslmode"],
            row_factory=dict_row,
            autocommit=False,
        )
    except ImportError:
        import psycopg2
        from psycopg2.extras import RealDictCursor

        if "conninfo" in params:
            conn = psycopg2.connect(params["conninfo"], cursor_factory=RealDictCursor)
        else:
            conn = psycopg2.connect(
                host=params["host"],
                port=params["port"],
                dbname=params["dbname"],
                user=params["user"],
                password=params["password"],
                sslmode=params["sslmode"],
                cursor_factory=RealDictCursor,
            )
        conn.autocommit = False
        return conn


@contextmanager
def get_db_cursor(commit: bool = False) -> Generator[Any, None, None]:
    """Context manager for obtaining a PostgreSQL dict cursor with rollback/commit."""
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
        return [dict(row) for row in cur.fetchall()]


def query_one(sql: str, params: Optional[tuple | list | dict] = None) -> Optional[Dict[str, Any]]:
    """Execute a SELECT query and return the first matching row as a dictionary."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        return dict(row) if row is not None else None


def execute_stmt(sql: str, params: Optional[tuple | list | dict] = None, commit: bool = True) -> int:
    """Execute an INSERT, UPDATE, or DELETE statement and return affected rows."""
    with get_db_cursor(commit=commit) as cur:
        cur.execute(sql, params)
        return cur.rowcount


def check_connection() -> Dict[str, Any]:
    """Check Supabase PostgreSQL connectivity and database existence."""
    try:
        conn = get_raw_connection(include_db=True)
        with conn.cursor() as cur:
            cur.execute("SELECT version() AS ver")
            version = cur.fetchone()["ver"]
            cur.execute("SELECT 1 AS ok FROM pg_database WHERE datname = %s", (DB_NAME,))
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
