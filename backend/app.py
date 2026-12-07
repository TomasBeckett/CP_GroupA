"""FCIP (Financial Crime Intelligence Platform) Modular Backend Application.

Main Flask entry point integrating authentication, dashboard operations,
dataset integration, and machine learning scoring services.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from flask import Flask, jsonify

from backend.config.paths import FRONTEND_DIR
from backend.config.settings import MAX_CONTENT_LENGTH
from backend.routes.auth_routes import auth_bp
from backend.routes.dashboard_routes import dashboard_bp
from backend.routes.dataset_routes import dataset_bp
from backend.routes.monitoring_routes import monitoring_bp
from backend.routes.predict_routes import predict_bp

app = Flask(
    __name__,
    template_folder=str(FRONTEND_DIR / "pages"),
    static_folder=str(FRONTEND_DIR),
    static_url_path="/static"
)
app.config["JSON_SORT_KEYS"] = False
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH


@app.errorhandler(413)
def upload_too_large(_error):
    """Handles payload too large errors for uploaded batches."""
    limit_mb = max(1, (MAX_CONTENT_LENGTH + 1024 * 1024 - 1) // (1024 * 1024))
    return jsonify({"ok": False, "error": f"Ukuran file melebihi batas {limit_mb} MB."}), 413


@app.after_request
def add_security_and_cors_headers(response):
    """Sets standard cross-origin and security response headers."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    return response


# Register modular routes
app.register_blueprint(auth_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(dataset_bp)
app.register_blueprint(monitoring_bp)
app.register_blueprint(predict_bp)


def run_server() -> None:
    """Launch the consolidated FCIP Flask backend server."""
    host = os.environ.get("FCIP_HOST", "127.0.0.1")
    port = int(os.environ.get("FCIP_PORT", "5001"))
    print("=" * 60)
    print(" FINANCIAL CRIME INTELLIGENCE PLATFORM (FCIP) BACKEND")
    print(" Environment: Local MariaDB (financial_crime) + Local JWT")
    print(f" Dashboard URL: http://{host}:{port}/")
    print("=" * 60)
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    run_server()
