"""Persisted monitoring rule administration and evaluation APIs."""
from __future__ import annotations

import json

from flask import Blueprint, jsonify, request

from backend.services.auth_service import require_roles
from backend.services.monitoring_rules import (
    evaluate_monitoring_rules,
    validate_rule_payload,
)
from backend.utils.db import get_db_cursor

rule_bp = Blueprint("rule_bp", __name__)
EDITOR_ROLES = ("admin", "analyst", "supervisor")
READER_ROLES = (*EDITOR_ROLES, "investigator", "auditor")


def _database_unavailable():
    return jsonify({
        "ok": False,
        "error": "Monitoring rules Supabase tidak dapat diakses.",
        "migration": "Pastikan database/migrations/002_monitoring_rules.sql sudah dijalankan.",
    }), 503


@rule_bp.get("/api/rules")
@require_roles(*READER_ROLES)
def list_rules():
    try:
        with get_db_cursor(commit=False) as cursor:
            cursor.execute(
                """
                SELECT rule_id, name, description, category, condition_json,
                       active, trigger_count, created_at, updated_at
                FROM public.monitoring_rules
                ORDER BY created_at DESC, rule_id
                """
            )
            rules = [dict(row) for row in cursor.fetchall()]
    except Exception:
        return _database_unavailable()
    return jsonify({"ok": True, "rules": rules})


@rule_bp.post("/api/rules")
@require_roles(*EDITOR_ROLES)
def create_rule():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Body harus berupa objek JSON."}), 400
    try:
        rule = validate_rule_payload(payload)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    try:
        with get_db_cursor(commit=True) as cursor:
            cursor.execute(
                """
                INSERT INTO public.monitoring_rules
                    (rule_id, name, description, category, condition_json, active)
                VALUES (%s, %s, %s, %s, %s::jsonb, %s)
                ON CONFLICT (rule_id) DO NOTHING
                RETURNING rule_id
                """,
                (
                    rule["rule_id"],
                    rule["name"],
                    rule["description"],
                    rule["category"],
                    json.dumps(rule["condition"]),
                    rule["active"],
                ),
            )
            inserted = cursor.fetchone()
    except Exception:
        return _database_unavailable()
    if not inserted:
        return jsonify({"ok": False, "error": "rule_id sudah digunakan."}), 409
    return jsonify({"ok": True, "rule": rule}), 201


@rule_bp.post("/api/rules/<rule_id>/active")
@require_roles(*EDITOR_ROLES)
def set_rule_active(rule_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("active"), bool):
        return jsonify({"ok": False, "error": "active harus berupa boolean."}), 400
    try:
        with get_db_cursor(commit=True) as cursor:
            cursor.execute(
                """
                UPDATE public.monitoring_rules
                SET active = %s, updated_at = NOW()
                WHERE rule_id = %s
                RETURNING rule_id, active
                """,
                (payload["active"], rule_id),
            )
            updated = cursor.fetchone()
    except Exception:
        return _database_unavailable()
    if not updated:
        return jsonify({"ok": False, "error": "Rule tidak ditemukan."}), 404
    return jsonify({"ok": True, "rule": dict(updated)})


@rule_bp.post("/api/rules/evaluate")
@require_roles(*READER_ROLES)
def evaluate_rules():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("transaction"), dict):
        return jsonify({"ok": False, "error": "transaction harus berupa objek JSON."}), 400
    try:
        with get_db_cursor(commit=True) as cursor:
            cursor.execute(
                """
                SELECT rule_id, name, category, condition_json, active
                FROM public.monitoring_rules
                WHERE active = TRUE
                """
            )
            rules = [dict(row) for row in cursor.fetchall()]
            matches = evaluate_monitoring_rules(payload["transaction"], rules)
            for match in matches:
                cursor.execute(
                    """
                    UPDATE public.monitoring_rules
                    SET trigger_count = trigger_count + 1, updated_at = NOW()
                    WHERE rule_id = %s
                    """,
                    (match["rule_id"],),
                )
    except Exception:
        return _database_unavailable()
    return jsonify({
        "ok": True,
        "demo_only": True,
        "evaluated_rules": len(rules),
        "matched_rules": matches,
        "human_review_required": bool(matches),
    })
