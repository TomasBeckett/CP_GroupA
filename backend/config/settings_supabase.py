"""Supabase (PostgreSQL) configuration settings for FCIP Backend."""
from __future__ import annotations

import os
from dotenv import load_dotenv
from .paths import PROJECT_ROOT

# Load .env.supabase as defaults, then allow gitignored .env to override secrets
supabase_env_path = PROJECT_ROOT / ".env.supabase"
if supabase_env_path.exists():
    load_dotenv(supabase_env_path)

env_path = PROJECT_ROOT / ".env"
if env_path.exists():
    load_dotenv(env_path, override=True)

DATABASE_URL = os.getenv("DATABASE_URL", "")
DB_HOST = os.getenv("DB_HOST", "db.nxwhemafhfvvppxsiqoo.supabase.co")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "postgres")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_SSLMODE = os.getenv("DB_SSLMODE", "require")

SECRET_KEY = os.getenv("SECRET_KEY", "fcip-secret-token-key-2026-indonesia")
AUTH_MODE = os.getenv("AUTH_MODE", "local_jwt")
MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(50 * 1024 * 1024)))

try:
    import psycopg  # noqa: F401
    POSTGRES_AVAILABLE = True
except ImportError:
    try:
        import psycopg2  # noqa: F401
        POSTGRES_AVAILABLE = True
    except ImportError:
        POSTGRES_AVAILABLE = False
