"""Vercel entrypoint for the FCIP Flask application."""
from __future__ import annotations

import os
from pathlib import Path
import shutil

if os.getenv("VERCEL") == "1":
    os.environ.setdefault("APP_ENV", "production")
    os.environ.setdefault("FCIP_DATA_DIR", "/tmp/fcip")
    os.environ.setdefault("FCIP_MAX_UPLOAD_BYTES", "4000000")

from backend.config.paths import PROJECT_ROOT, SCORED_PATH

if os.getenv("VERCEL") == "1":
    initial_scored_path = PROJECT_ROOT / "data" / "fcip_scored_transactions.csv"
    if not SCORED_PATH.exists() and initial_scored_path.exists():
        SCORED_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(initial_scored_path, SCORED_PATH)

from backend.app import app
