"""Supabase (PostgreSQL) database connection manager for FCIP Backend."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Dict, Generator, List, Optional

from backend.config.settings import (
    DATABASE_URL,
    DB_HOST,
    DB_NAME,
    DB_PASSWORD,
    DB_PORT,
    DB_SSLMODE,
    DB_USER,
)

_PLACEHOLDER_PW = "[YOUR-DATABASE-PASSWORD]"


def _connect_params(include_db: bool = True) -> Dict[str, Any]:
    """Build PostgreSQL connection parameters from environment settings."""
    if include_db and DATABASE_URL and _PLACEHOLDER_PW not in DATABASE_URL:
        return {"conninfo": DATABASE_URL}

    if not DB_PASSWORD or DB_PASSWORD == _PLACEHOLDER_PW:
        raise ValueError(
            "DB_PASSWORD / DATABASE_URL Supabase belum diisi. "
            "Atur password database di environment variable (Vercel / .env)."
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
    """Context manager for obtaining a PostgreSQL dict cursor with automatic rollback/commit."""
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


def bulk_upsert(
    cur: Any,
    sql_prefix: str,
    num_cols: int,
    rows: List[tuple],
    sql_suffix: str = "",
    chunk_size: int = 500,
    key_index: Optional[int] = 0,
) -> None:
    """Execute multi-row INSERT/UPSERT batches to minimize remote DB round-trips."""
    if not rows:
        return

    if key_index is not None:
        deduped: Dict[Any, tuple] = {}
        for row in rows:
            deduped[row[key_index]] = row
        rows = list(deduped.values())

    # Stay well below PostgreSQL's 65,535 bind-parameter limit per statement
    safe_chunk = max(1, min(chunk_size, 30000 // max(1, num_cols)))
    row_placeholder = "(" + ",".join(["%s"] * num_cols) + ")"
    for start in range(0, len(rows), safe_chunk):
        chunk = rows[start : start + safe_chunk]
        values_sql = ",".join([row_placeholder] * len(chunk))
        flat_params = [val for row in chunk for val in row]
        cur.execute(f"{sql_prefix} VALUES {values_sql} {sql_suffix}".strip(), flat_params)


def fetch_rows_by_ids(
    cur: Any,
    sql_template: str,
    ids: List[Any],
    chunk_size: int = 2000,
) -> List[Dict[str, Any]]:
    """Fetch rows in chunks where sql_template contains a single {placeholders} marker."""
    if not ids:
        return []
    results: List[Dict[str, Any]] = []
    for start in range(0, len(ids), chunk_size):
        chunk = ids[start : start + chunk_size]
        placeholders = ",".join(["%s"] * len(chunk))
        cur.execute(sql_template.format(placeholders=placeholders), chunk)
        results.extend(cur.fetchall())
    return results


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
