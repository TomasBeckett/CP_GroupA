from __future__ import annotations
import os
import secrets
from dotenv import load_dotenv
from .paths import PROJECT_ROOT

# Load .env.supabase as defaults, then allow gitignored .env (and Vercel env vars) to override
supabase_env_path = PROJECT_ROOT / ".env.supabase"
if supabase_env_path.exists():
    load_dotenv(supabase_env_path, override=False)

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

_INSECURE_DEFAULT_SECRET = "fcip-secret-token-key-2026-indonesia"
_raw_secret = os.getenv("SECRET_KEY", "").strip()
if not _raw_secret or _raw_secret == _INSECURE_DEFAULT_SECRET:
    if os.getenv("FCIP_ENV", "").strip().lower() == "production" or os.getenv("VERCEL"):
        raise RuntimeError("SECRET_KEY environment variable must be configured with a strong secret in production.")
    SECRET_KEY = secrets.token_hex(32)
else:
    SECRET_KEY = _raw_secret

AUTH_MODE = os.getenv("AUTH_MODE", "local_jwt")
MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(50 * 1024 * 1024)))  # 50 MB

try:
    import psycopg  # noqa: F401
    POSTGRES_AVAILABLE = True
except ImportError:
    try:
        import psycopg2  # noqa: F401
        POSTGRES_AVAILABLE = True
    except ImportError:
        POSTGRES_AVAILABLE = False

# Kept as compatibility alias for existing route checks and unit test mocks
MYSQL_AVAILABLE = POSTGRES_AVAILABLE
