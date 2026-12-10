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

from flask import Flask, jsonify, request

from backend.config.paths import FRONTEND_DIR
from backend.routes.auth_routes import auth_bp
from backend.routes.dashboard_routes import dashboard_bp
from backend.routes.dataset_routes import dataset_bp
from backend.routes.predict_routes import predict_bp
from backend.routes.rule_routes import rule_bp

app = Flask(
    __name__,
    template_folder=str(FRONTEND_DIR / "pages"),
    static_folder=str(FRONTEND_DIR),
    static_url_path="/static"
)
app.config["JSON_SORT_KEYS"] = False
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB max payload


@app.errorhandler(413)
def upload_too_large(_error):
    """Handles payload too large errors for uploaded batches."""
    return jsonify({"ok": False, "error": "Ukuran file melebihi batas 50 MB."}), 413


_ALLOWED_CORS_ORIGINS = {
    origin.strip().rstrip("/")
    for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
}


@app.after_request
def add_security_and_cors_headers(response):
    """Sets standard cross-origin and security response headers."""
    origin = (request.headers.get("Origin") or "").strip().rstrip("/")
    if origin:
        is_local_dev = origin.startswith(("http://127.0.0.1:", "http://localhost:", "http://127.0.0.1", "http://localhost"))
        same_host = origin == request.host_url.rstrip("/")
        if same_host or origin in _ALLOWED_CORS_ORIGINS or (not _ALLOWED_CORS_ORIGINS and is_local_dev):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


# Register modular routes
app.register_blueprint(auth_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(dataset_bp)
app.register_blueprint(predict_bp)
app.register_blueprint(rule_bp)


def run_server() -> None:
    """Launch the consolidated FCIP Flask backend server."""
    host = os.environ.get("FCIP_HOST", "127.0.0.1")
    port = int(os.environ.get("FCIP_PORT", "5001"))
    print("=" * 60)
    print(" FINANCIAL CRIME INTELLIGENCE PLATFORM (FCIP) BACKEND")
    print(" Environment: Supabase PostgreSQL + Local JWT")
    print(f" Dashboard URL: http://{host}:{port}/")
    print("=" * 60)
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    run_server()
