from __future__ import annotations

import base64
from functools import wraps
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional

from flask import jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from backend.config.settings import SECRET_KEY
from backend.utils.db import get_db_cursor


def create_access_token(user_data: dict, expires_in_seconds: int = 86400) -> str:
    """Create a signed JWT-like access token using HMAC-SHA256."""
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    now = int(time.time())
    payload_data = {
        "sub": str(user_data.get("user_id")),
        "email": user_data.get("email"),
        "role": str(user_data.get("role", "")).lower(),
        "name": user_data.get("name"),
        "exp": now + expires_in_seconds,
        "iat": now,
    }
    payload = base64.urlsafe_b64encode(json.dumps(payload_data).encode()).decode().rstrip("=")
    signature = base64.urlsafe_b64encode(
        hmac.new(SECRET_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")
    return f"{header}.{payload}.{signature}"


def decode_access_token(token: str) -> dict | None:
    """Decode and verify the signature of an access token."""
    try:
        parts = token.strip().split(".")
        if len(parts) != 3:
            return None
        header, payload, signature = parts
        expected_sig = base64.urlsafe_b64encode(
            hmac.new(SECRET_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
        ).decode().rstrip("=")
        if not hmac.compare_digest(signature, expected_sig):
            return None
        pad = len(payload) % 4
        if pad:
            payload += "=" * (4 - pad)
        data = json.loads(base64.urlsafe_b64decode(payload).decode())
        if data.get("exp", 0) < time.time():
            return None
        return data
    except Exception:
        return None


def get_current_user() -> Optional[Dict[str, Any]]:
    """Retrieve the current user payload from the Authorization Bearer header."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header.split(" ", 1)[1].strip()
    return decode_access_token(token)


def require_roles(*allowed_roles: str):
    """Decorator to enforce RBAC permissions on endpoints."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({"ok": False, "error": "Token otentikasi diperlukan."}), 401
            user_role = str(user.get("role", "")).lower()
            allowed = [r.lower() for r in allowed_roles]
            if user_role not in allowed:
                return jsonify({"ok": False, "error": f"Akses ditolak untuk role '{user_role}'."}), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def record_audit_log(actor: str, event_type: str, target: str, result: str = "Success") -> None:
    """Record an immutable system audit trail entry in MariaDB."""
    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                (actor, event_type, target, result)
            )
    except Exception as exc:
        print(f"Warning: Failed to record audit log: {exc}")
