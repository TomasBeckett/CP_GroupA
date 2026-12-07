from __future__ import annotations
import os
from dotenv import load_dotenv
from .paths import PROJECT_ROOT

# Load .env from project root
env_path = PROJECT_ROOT / ".env"
if env_path.exists():
    load_dotenv(env_path)

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "financial_crime")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

SECRET_KEY = os.getenv("SECRET_KEY", "fcip-secret-token-key-2026-indonesia")
AUTH_MODE = os.getenv("AUTH_MODE", "local_jwt")
MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 50 MB

try:
    import pymysql
    MYSQL_AVAILABLE = True
except ImportError:
    try:
        import mysql.connector
        MYSQL_AVAILABLE = True
    except ImportError:
        MYSQL_AVAILABLE = False
