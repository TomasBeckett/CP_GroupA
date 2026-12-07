from __future__ import annotations
import os
from dotenv import load_dotenv
from .paths import PROJECT_ROOT

# Load .env from project root
env_path = PROJECT_ROOT / ".env"
if env_path.exists():
    load_dotenv(env_path)

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
DB_SSL = os.getenv("DB_SSL", "true" if APP_ENV == "production" else "false").strip().lower() in {
    "1", "true", "yes"
}
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "financial_crime")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

SECRET_KEY = os.getenv("SECRET_KEY")
DEVELOPMENT_SECRET_KEY = "fcip-secret-token-key-2026-indonesia"
if APP_ENV == "production":
    if not SECRET_KEY or len(SECRET_KEY) < 32 or SECRET_KEY == DEVELOPMENT_SECRET_KEY:
        raise RuntimeError("Set SECRET_KEY to a random value of at least 32 characters in production.")
    missing_database_settings = [
        key for key in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
        if not os.getenv(key)
    ]
    if missing_database_settings:
        raise RuntimeError(
            "Set production database variables: " + ", ".join(missing_database_settings)
        )
    if DB_HOST.lower() in {"localhost", "127.0.0.1"} or DB_USER.lower() == "root":
        raise RuntimeError("Configure a remote database host and non-root DB_USER in production.")
    if not DB_SSL:
        raise RuntimeError("Enable DB_SSL for production database connections.")
elif not SECRET_KEY:
    SECRET_KEY = DEVELOPMENT_SECRET_KEY

AUTH_MODE = os.getenv("AUTH_MODE", "local_jwt")
MAX_CONTENT_LENGTH = int(os.getenv("FCIP_MAX_UPLOAD_BYTES", str(50 * 1024 * 1024)))

try:
    import pymysql
    MYSQL_AVAILABLE = True
except ImportError:
    try:
        import mysql.connector
        MYSQL_AVAILABLE = True
    except ImportError:
        MYSQL_AVAILABLE = False
