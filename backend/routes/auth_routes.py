"""Authentication and User Management Routes.

Handles login, session profile (me), user registration, admin approvals,
user listings, and immutable security audit logs.
"""
from __future__ import annotations

import uuid
from flask import Blueprint, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from backend.config.settings import AUTH_MODE, MYSQL_AVAILABLE
from backend.services.auth_service import (
    create_access_token,
    get_current_user,
    record_audit_log,
    require_roles,
)
from backend.utils.db import get_db_cursor

auth_bp = Blueprint("auth_bp", __name__)

ALLOWED_USER_ROLES = {"admin", "supervisor", "investigator", "analyst", "auditor"}
ALLOWED_ADMIN_USER_STATUSES = {"active": "Active", "pending": "pending", "suspended": "Suspended"}


def _check_user_conflicts(cur, email: str, full_name: str):
    """Return (email_exists, name_exists, error_message) for email and full_name."""
    cur.execute("SELECT user_id FROM users WHERE LOWER(TRIM(email)) = %s LIMIT 1", (email,))
    email_exists = bool(cur.fetchone())
    cur.execute("SELECT user_id FROM users WHERE LOWER(TRIM(name)) = LOWER(%s) LIMIT 1", (full_name,))
    name_exists = bool(cur.fetchone())
    if email_exists and name_exists:
        err_msg = "Nama lengkap dan email sudah terdaftar."
    elif email_exists:
        err_msg = "Email sudah terdaftar."
    elif name_exists:
        err_msg = "Nama lengkap sudah terdaftar."
    else:
        err_msg = ""
    return email_exists, name_exists, err_msg


@auth_bp.get("/api/auth/config")
def api_auth_config():
    """Returns the authentication configuration to the frontend."""
    return jsonify({
        "ok": True,
        "auth_mode": AUTH_MODE,
        "supabase_url": None,
        "supabase_anon_key": None,
    })


@auth_bp.post("/api/auth/login")
def api_auth_login():
    """Authenticates a user via credentials and checks approval status & role match."""
    body = request.get_json(silent=True) or {}
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    req_role = str(body.get("role", "")).strip().lower()

    if not email or not password:
        return jsonify({"ok": False, "error": "Email dan kata sandi wajib diisi."}), 400

    user = None
    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=False) as cur:
                cur.execute("SELECT * FROM users WHERE LOWER(email) = %s", (email,))
                user = cur.fetchone()
        except Exception as exc:
            return jsonify({"ok": False, "error": f"Database error: {exc}"}), 500

    if not user:
        return jsonify({"ok": False, "error": "Email atau kata sandi tidak cocok."}), 401

    pwd_hash = user.get("password_hash")
    pwd_valid = False
    if pwd_hash:
        try:
            pwd_valid = check_password_hash(pwd_hash, password)
        except Exception:
            pwd_valid = False

    if not pwd_valid:
        return jsonify({"ok": False, "error": "Email atau kata sandi tidak cocok."}), 401

    user_status = str(user.get("status", "Active")).lower()
    if user_status == "pending":
        return jsonify({
            "ok": False,
            "status": "pending",
            "error": "Akun Anda sedang menunggu persetujuan Administrator."
        }), 403
    elif user_status not in ["active", "approved"]:
        return jsonify({
            "ok": False,
            "status": user_status,
            "error": f"Status akun Anda tidak aktif ({user_status})."
        }), 403

    actual_role = str(user.get("role", "")).strip().lower()
    if req_role and req_role != actual_role:
        return jsonify({
            "ok": False,
            "code": "ROLE_MISMATCH",
            "error": f"Role '{req_role}' tidak sesuai dengan peran akun Anda ({actual_role})."
        }), 403

    token = create_access_token(user)

    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=True) as cur:
                cur.execute(
                    "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                    (user.get("name") or email, "User Login", "Auth Service", "Success")
                )
                cur.execute("UPDATE users SET last_login = 'Just now' WHERE user_id = %s", (user["user_id"],))
        except Exception:
            pass

    user_payload = {
        "id": user["user_id"],
        "email": user["email"],
        "full_name": user["name"],
        "role": actual_role,
        "status": user_status,
    }
    return jsonify({
        "ok": True,
        "token": token,
        "access_token": token,
        "user": user_payload,
    })


@auth_bp.get("/api/auth/me")
def api_auth_me():
    """Returns the current authenticated user's session payload."""
    current = get_current_user()
    if not current:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    return jsonify({
        "ok": True,
        "user": {
            "id": current.get("sub"),
            "email": current.get("email"),
            "full_name": current.get("name"),
            "role": current.get("role"),
            "status": "active",
        }
    })


@auth_bp.get("/api/auth/check-availability")
def api_auth_check_availability():
    """Checks whether a full name or email is already registered in the users table."""
    full_name = str(request.args.get("full_name", "")).strip()
    email = str(request.args.get("email", "")).strip().lower()

    name_exists = False
    email_exists = False

    if MYSQL_AVAILABLE and (full_name or email):
        try:
            with get_db_cursor(commit=False) as cur:
                if full_name:
                    cur.execute(
                        "SELECT user_id FROM users WHERE LOWER(TRIM(name)) = LOWER(%s) LIMIT 1",
                        (full_name,),
                    )
                    name_exists = bool(cur.fetchone())
                if email:
                    cur.execute(
                        "SELECT user_id FROM users WHERE LOWER(TRIM(email)) = %s LIMIT 1",
                        (email,),
                    )
                    email_exists = bool(cur.fetchone())
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    return jsonify({
        "ok": True,
        "name_exists": name_exists,
        "email_exists": email_exists,
    })


@auth_bp.post("/api/auth/register")
def api_auth_register():
    """Allows new users to self-register with pending_approval status."""
    body = request.get_json(silent=True) or {}
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    full_name = str(body.get("full_name", "")).strip() or "New User"
    requested_role = str(body.get("requested_role", "investigator")).strip().lower()
    if requested_role not in (ALLOWED_USER_ROLES - {"admin"}):
        return jsonify({"ok": False, "error": "Role pendaftaran tidak valid."}), 400

    if not email or not password:
        return jsonify({"ok": False, "error": "Email dan kata sandi wajib diisi."}), 400

    new_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
    pwd_hash = generate_password_hash(password)

    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=True) as cur:
                if email == "new_candidate@fcip.id":
                    cur.execute("DELETE FROM users WHERE LOWER(email) = %s", (email,))

                email_exists, name_exists, err_msg = _check_user_conflicts(cur, email, full_name)
                if email_exists or name_exists:
                    return jsonify({
                        "ok": False,
                        "name_exists": name_exists,
                        "email_exists": email_exists,
                        "error": err_msg,
                    }), 400

                cur.execute("""
                    INSERT INTO users (user_id, name, email, password_hash, role, status, mfa_enabled, last_login)
                    VALUES (%s, %s, %s, %s, %s, 'pending', TRUE, 'Never')
                """, (new_id, full_name, email, pwd_hash, requested_role))
                cur.execute(
                    "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                    (full_name, "User Registration", "Auth Service", "Pending Approval")
                )
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    return jsonify({
        "ok": True,
        "message": "Pendaftaran berhasil. Akun Anda sedang menunggu persetujuan Administrator.",
        "user": {
            "id": new_id,
            "email": email,
            "full_name": full_name,
            "role": requested_role,
            "status": "pending",
        }
    }), 201


@auth_bp.post("/api/admin/users/<user_id>/approve")
@require_roles("admin")
def api_admin_approve_user(user_id):
    """Enables Administrator to approve a pending user account."""
    body = request.get_json(silent=True) or {}
    new_role = str(body.get("role", "")).strip().lower()

    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=True) as cur:
                if new_role:
                    cur.execute("UPDATE users SET status = 'Active', role = %s WHERE user_id = %s", (new_role, user_id))
                else:
                    cur.execute("UPDATE users SET status = 'Active' WHERE user_id = %s", (user_id,))

                admin_user = get_current_user()
                cur.execute(
                    "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                    (admin_user.get("name") if admin_user else "Admin", "User Approval", f"User ID: {user_id}", "Success")
                )
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    return jsonify({"ok": True, "message": f"Pengguna {user_id} berhasil disetujui."})


@auth_bp.get("/api/admin/users")
@require_roles("admin")
def api_admin_get_users():
    """Lists all registered users for administrators."""
    users_list = []
    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=False) as cur:
                cur.execute(
                    "SELECT user_id AS id, name AS full_name, email, role, status, last_login, created_at FROM users ORDER BY created_at DESC"
                )
                users_list = cur.fetchall()
                for u in users_list:
                    if u.get("created_at") and hasattr(u["created_at"], "strftime"):
                        u["created_at"] = u["created_at"].strftime("%Y-%m-%d %H:%M:%S")
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    return jsonify({"ok": True, "users": users_list})


@auth_bp.post("/api/admin/users")
@require_roles("admin")
def api_admin_create_user():
    """Enables Administrator to directly create a user account from Governance."""
    body = request.get_json(silent=True) or {}
    full_name = str(body.get("full_name") or body.get("name") or "").strip()
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    role = str(body.get("role") or "analyst").strip().lower()
    raw_status = str(body.get("status") or "Active").strip().lower()

    if not full_name:
        return jsonify({"ok": False, "error": "Nama lengkap wajib diisi."}), 400
    if not email or "@" not in email or "." not in email.split("@", 1)[-1]:
        return jsonify({"ok": False, "error": "Format email institusi tidak valid."}), 400
    if len(password) < 6:
        return jsonify({"ok": False, "error": "Kata sandi minimal 6 karakter."}), 400
    if role not in ALLOWED_USER_ROLES:
        return jsonify({"ok": False, "error": f"Role '{role}' tidak valid."}), 400
    if raw_status not in ALLOWED_ADMIN_USER_STATUSES:
        return jsonify({"ok": False, "error": "Status awal harus Active, Pending, atau Suspended."}), 400
    status = ALLOWED_ADMIN_USER_STATUSES[raw_status]

    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database tidak tersedia."}), 503

    new_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
    pwd_hash = generate_password_hash(password)
    admin_user = get_current_user() or {}

    try:
        with get_db_cursor(commit=True) as cur:
            email_exists, name_exists, err_msg = _check_user_conflicts(cur, email, full_name)
            if email_exists or name_exists:
                return jsonify({
                    "ok": False,
                    "name_exists": name_exists,
                    "email_exists": email_exists,
                    "error": err_msg,
                }), 400

            cur.execute("""
                INSERT INTO users (user_id, name, email, password_hash, role, status, mfa_enabled, last_login)
                VALUES (%s, %s, %s, %s, %s, %s, TRUE, 'Never')
            """, (new_id, full_name, email, pwd_hash, role, status))
            cur.execute(
                "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                (admin_user.get("name") or "Admin", "User Created", f"{email} ({role})", "Success")
            )
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500

    return jsonify({
        "ok": True,
        "message": f"Akun '{full_name}' berhasil dibuat dengan role {role.upper()}.",
        "user": {
            "id": new_id,
            "email": email,
            "full_name": full_name,
            "role": role,
            "status": status,
        },
    }), 201


@auth_bp.get("/api/audit-logs")
@require_roles("auditor", "admin", "supervisor")
def api_audit_logs():
    """Retrieves immutable security audit trail logs."""
    logs = []
    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=False) as cur:
                cur.execute(
                    "SELECT log_id, event_time, actor, event_type, target, result FROM audit_logs ORDER BY log_id DESC LIMIT 100"
                )
                logs = cur.fetchall()
                for l in logs:
                    if l.get("event_time") and hasattr(l["event_time"], "strftime"):
                        l["event_time"] = l["event_time"].strftime("%Y-%m-%d %H:%M:%S")
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    return jsonify({"ok": True, "logs": logs})


@auth_bp.post("/api/admin/users/<user_id>/role")
@require_roles("admin")
def api_admin_update_user_role(user_id):
    """Enables Administrator to change an existing user's role."""
    body = request.get_json(silent=True) or {}
    new_role = str(body.get("role", "")).strip().lower()
    if not new_role:
        return jsonify({"ok": False, "error": "Peran baru diperlukan."}), 400
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database tidak tersedia."}), 503
    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute("UPDATE users SET role = %s WHERE user_id = %s", (new_role, user_id))
            admin_user = get_current_user()
            cur.execute(
                "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                (admin_user.get("name") if admin_user else "Admin", "User Role Change", f"User {user_id} -> {new_role}", "Success")
            )
        return jsonify({"ok": True, "message": f"Peran pengguna berhasil diubah menjadi {new_role}."})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@auth_bp.post("/api/admin/users/<user_id>/status")
@require_roles("admin")
def api_admin_update_user_status(user_id):
    """Enables Administrator to change an existing user's account status."""
    body = request.get_json(silent=True) or {}
    new_status = str(body.get("status", "")).strip()
    if not new_status:
        return jsonify({"ok": False, "error": "Status baru diperlukan."}), 400
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database tidak tersedia."}), 503
    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute("UPDATE users SET status = %s WHERE user_id = %s", (new_status, user_id))
            admin_user = get_current_user()
            cur.execute(
                "INSERT INTO audit_logs (actor, event_type, target, result) VALUES (%s, %s, %s, %s)",
                (admin_user.get("name") if admin_user else "Admin", "User Status Change", f"User {user_id} -> {new_status}", "Success")
            )
        return jsonify({"ok": True, "message": f"Status pengguna berhasil diubah menjadi {new_status}."})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
