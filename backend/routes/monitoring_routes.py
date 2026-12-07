"""Entity resolution, screening, and transaction graph API routes."""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict

from flask import Blueprint, jsonify, request

from backend.services.auth_service import get_current_user, record_audit_log, require_roles
from backend.services.ml_service import load_scored
from backend.services.monitoring_service import build_transaction_graph, find_entity_matches, screen_name
from backend.utils.db import get_db_cursor

monitoring_bp = Blueprint("monitoring_bp", __name__)

READ_ROLES = ("admin", "analyst", "investigator", "supervisor", "auditor")
WRITE_ROLES = ("admin", "supervisor")


@monitoring_bp.get("/api/monitoring/rules")
@require_roles(*READ_ROLES)
def list_monitoring_rules():
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """SELECT rule_id, rule_name, description, category, condition_type,
                      threshold_value, parameters_json, score_boost, enabled, updated_at
               FROM monitoring_rules ORDER BY category, rule_id"""
        )
        rows = cur.fetchall() or []
    for row in rows:
        for field in ("threshold_value", "score_boost"):
            if row.get(field) is not None:
                row[field] = float(row[field])
        row["enabled"] = int(row.get("enabled") or 0)
        if row.get("updated_at") is not None:
            row["updated_at"] = str(row["updated_at"])
    return jsonify({"ok": True, "rules": rows})


@monitoring_bp.put("/api/monitoring/rules/<rule_id>")
@require_roles(*WRITE_ROLES)
def update_monitoring_rule(rule_id: str):
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not body:
        return jsonify({"ok": False, "error": "Body harus berisi enabled dan/atau threshold_value."}), 400
    if "enabled" not in body and "threshold_value" not in body:
        if "parameters_json" not in body:
            return jsonify({"ok": False, "error": "Body harus berisi enabled, threshold_value, atau parameters_json."}), 400

    updates = []
    params = []
    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            return jsonify({"ok": False, "error": "enabled harus boolean."}), 400
        updates.append("enabled = %s")
        params.append(int(body["enabled"]))
    if "threshold_value" in body:
        try:
            threshold = float(body["threshold_value"])
            if threshold < 0 or threshold > 1_000_000_000_000_000:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "threshold_value harus angka antara 0 dan 1e15."}), 400
        updates.append("threshold_value = %s")
        params.append(threshold)
    if "parameters_json" in body:
        parameters = body["parameters_json"]
        if isinstance(parameters, str):
            try:
                parameters = json.loads(parameters)
            except json.JSONDecodeError:
                return jsonify({"ok": False, "error": "parameters_json harus berupa JSON object yang valid."}), 400
        if not isinstance(parameters, dict):
            return jsonify({"ok": False, "error": "parameters_json harus berupa JSON object."}), 400
        if len(json.dumps(parameters, ensure_ascii=False)) > 4000:
            return jsonify({"ok": False, "error": "parameters_json maksimal 4000 karakter."}), 400
        updates.append("parameters_json = %s")
        params.append(json.dumps(parameters, ensure_ascii=False))

    updates.append("updated_by = %s")
    user = get_current_user() or {}
    actor = str(user.get("name") or user.get("email") or user.get("sub") or "unknown")
    params.extend([actor, rule_id])
    with get_db_cursor(commit=True) as cur:
        affected = cur.execute(
            f"UPDATE monitoring_rules SET {', '.join(updates)} WHERE rule_id = %s",
            tuple(params),
        )
        if not affected:
            cur.execute("SELECT rule_id FROM monitoring_rules WHERE rule_id = %s", (rule_id,))
            affected = bool(cur.fetchone())
    if not affected:
        return jsonify({"ok": False, "error": "Aturan monitoring tidak ditemukan."}), 404

    record_audit_log(actor, "MONITORING_RULE_UPDATED", rule_id)
    return jsonify({"ok": True, "rule_id": rule_id})


@monitoring_bp.get("/api/monitoring/entity-risk")
@require_roles(*READ_ROLES)
def entity_risk_summary():
    entity_type = (request.args.get("entity_type") or "customer").strip().lower()
    limit_value = request.args.get("limit", "100")
    try:
        limit = int(limit_value)
        if entity_type not in {"customer", "merchant", "account"} or not 1 <= limit <= 500:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({
            "ok": False,
            "error": "entity_type harus customer, merchant, atau account; limit harus 1-500.",
        }), 400

    if entity_type == "customer":
        identity = "c.customer_id"
        label = "COALESCE(c.full_name, c.customer_id)"
        joins = "LEFT JOIN accounts a ON a.account_id = t.account_id LEFT JOIN customers c ON c.customer_id = a.customer_id"
        where = "c.customer_id IS NOT NULL"
    elif entity_type == "merchant":
        identity = "t.merchant_id"
        label = "COALESCE(m.merchant_name, t.merchant_id)"
        joins = "LEFT JOIN merchants m ON m.merchant_id = t.merchant_id"
        where = "t.merchant_id IS NOT NULL AND t.merchant_id <> ''"
    else:
        identity = "t.account_id"
        label = "t.account_id"
        joins = ""
        where = "t.account_id IS NOT NULL AND t.account_id <> ''"

    risk = "GREATEST(COALESCE(ap.risk_score, 0), COALESCE(fp.risk_score, 0))"
    query = f"""
        SELECT {identity} AS entity_id, {label} AS entity_name,
               COUNT(DISTINCT t.transaction_id) AS transaction_count,
               COUNT(DISTINCT CASE
                   WHEN ap.prediction = 'SUSPICIOUS' OR fp.prediction = 'SUSPICIOUS'
                   THEN t.transaction_id END) AS suspicious_count,
               COALESCE(SUM(t.amount_idr), 0) AS total_amount_idr,
               COALESCE(AVG({risk}), 0) AS average_risk_score,
               COALESCE(MAX({risk}), 0) AS maximum_risk_score
        FROM transactions t
        {joins}
        LEFT JOIN aml_predictions ap
          ON ap.transaction_id = t.transaction_id AND ap.upload_batch_id = t.batch_id
        LEFT JOIN fraud_predictions fp
          ON fp.transaction_id = t.transaction_id AND fp.upload_batch_id = t.batch_id
        WHERE {where}
          AND (ap.prediction IS NOT NULL OR fp.prediction IS NOT NULL)
        GROUP BY {identity}, {label}
        ORDER BY maximum_risk_score DESC, suspicious_count DESC, transaction_count DESC
        LIMIT %s
    """
    with get_db_cursor(commit=False) as cur:
        cur.execute(query, (limit,))
        rows = cur.fetchall() or []
    for row in rows:
        for key in ("total_amount_idr", "average_risk_score", "maximum_risk_score"):
            row[key] = float(row.get(key) or 0)
        for key in ("transaction_count", "suspicious_count"):
            row[key] = int(row.get(key) or 0)
    return jsonify({"ok": True, "entity_type": entity_type, "entities": rows})


@monitoring_bp.get("/api/monitoring/status")
@require_roles(*READ_ROLES)
def monitoring_status():
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """SELECT batch_id, dataset_name, total_rows, aml_status, fraud_status,
                      overall_status, created_at, processed_at
               FROM upload_batches ORDER BY created_at DESC LIMIT 10"""
        )
        batches = cur.fetchall() or []
        cur.execute(
            """SELECT COUNT(*) AS total_rules,
                      SUM(CASE WHEN enabled = 1 THEN 1 ELSE 0 END) AS active_rules
               FROM monitoring_rules"""
        )
        rule_counts = cur.fetchone() or {}

    for batch in batches:
        batch["total_rows"] = int(batch.get("total_rows") or 0)
        for field in ("created_at", "processed_at"):
            if batch.get(field) is not None:
                batch[field] = str(batch[field])
    return jsonify({
        "ok": True,
        "recent_batches": batches,
        "rules": {
            "total": int(rule_counts.get("total_rules") or 0),
            "active": int(rule_counts.get("active_rules") or 0),
        },
    })


def _screening_entries() -> list[Dict[str, Any]]:
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """SELECT screening_id, entity_name, aliases_json, category, source, reference_url
               FROM screening_entities ORDER BY entity_name"""
        )
        rows = cur.fetchall() or []
    entries = []
    for row in rows:
        aliases = json.loads(row.get("aliases_json") or "[]")
        entries.append({
            "entity_id": row["screening_id"],
            "name": row["entity_name"],
            "aliases": aliases,
            "category": row["category"],
            "source": row.get("source"),
            "reference_url": row.get("reference_url"),
        })
    return entries


@monitoring_bp.post("/api/entities/resolve")
@require_roles(*READ_ROLES)
def resolve_entities():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("incoming"), dict):
        return jsonify({"ok": False, "error": "incoming harus berupa objek JSON."}), 400
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or any(not isinstance(item, dict) for item in candidates):
        return jsonify({"ok": False, "error": "candidates harus berupa array objek."}), 400
    if len(candidates) > 1000:
        return jsonify({"ok": False, "error": "Maksimal 1000 kandidat per permintaan."}), 413
    try:
        threshold = float(body.get("threshold", 0.85))
        if not 0.0 <= threshold <= 1.0:
            raise ValueError
        matches = find_entity_matches(body["incoming"], candidates, threshold)
    except (TypeError, ValueError) as exc:
        return jsonify({"ok": False, "error": str(exc) or "threshold harus bernilai 0-1."}), 400
    return jsonify({"ok": True, "matches": matches, "auto_merged": False})


@monitoring_bp.get("/api/screening/entities")
@require_roles(*READ_ROLES)
def list_screening_entities():
    return jsonify({"ok": True, "entities": _screening_entries()})


@monitoring_bp.post("/api/screening/entities")
@require_roles(*WRITE_ROLES)
def create_screening_entity():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "Body harus objek JSON."}), 400
    name = body.get("name")
    category = body.get("category")
    if not isinstance(name, str) or not isinstance(category, str):
        return jsonify({"ok": False, "error": "name dan category harus berupa string."}), 400
    name = name.strip()
    category = category.strip().upper()
    if not name or len(name) > 255:
        return jsonify({"ok": False, "error": "name wajib diisi dan maksimal 255 karakter."}), 400
    if category not in {"SANCTIONS", "PEP"}:
        return jsonify({"ok": False, "error": "category harus SANCTIONS atau PEP."}), 400
    aliases = body.get("aliases") or []
    if not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
        return jsonify({"ok": False, "error": "aliases harus berupa array string."}), 400
    if len(aliases) > 50 or any(len(alias) > 255 for alias in aliases):
        return jsonify({"ok": False, "error": "Maksimal 50 alias dan 255 karakter per alias."}), 400
    source = body.get("source") or ""
    reference_url = body.get("reference_url") or ""
    if not isinstance(source, str) or len(source.strip()) > 255:
        return jsonify({"ok": False, "error": "source harus berupa string maksimal 255 karakter."}), 400
    if not isinstance(reference_url, str) or len(reference_url.strip()) > 1024:
        return jsonify({"ok": False, "error": "reference_url harus berupa string maksimal 1024 karakter."}), 400
    source = source.strip()
    reference_url = reference_url.strip()
    user = get_current_user() or {}
    screening_id = uuid.uuid4().hex
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """INSERT INTO screening_entities
               (screening_id, entity_name, aliases_json, category, source, reference_url, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (
                screening_id,
                name,
                json.dumps(aliases, ensure_ascii=False),
                category,
                source or None,
                reference_url or None,
                str(user.get("sub") or user.get("email") or "unknown"),
            ),
        )
    record_audit_log(
        str(user.get("name") or user.get("email") or user.get("sub") or "unknown"),
        "SCREENING_ENTITY_CREATED",
        screening_id,
    )
    return jsonify({
        "ok": True,
        "entity": {
            "entity_id": screening_id,
            "name": name,
            "aliases": aliases,
            "category": category,
            "source": source or None,
            "reference_url": reference_url or None,
        },
    }), 201


@monitoring_bp.put("/api/screening/entities/<screening_id>")
@require_roles(*WRITE_ROLES)
def update_screening_entity(screening_id: str):
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "Body harus objek JSON."}), 400
    name = body.get("name")
    category = body.get("category")
    if not isinstance(name, str) or not isinstance(category, str):
        return jsonify({"ok": False, "error": "name dan category harus berupa string."}), 400
    name = name.strip()
    category = category.strip().upper()
    aliases = body.get("aliases") or []
    if not name or len(name) > 255:
        return jsonify({"ok": False, "error": "name wajib diisi dan maksimal 255 karakter."}), 400
    if category not in {"SANCTIONS", "PEP"}:
        return jsonify({"ok": False, "error": "category harus SANCTIONS atau PEP."}), 400
    if not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
        return jsonify({"ok": False, "error": "aliases harus berupa array string."}), 400
    if len(aliases) > 50 or any(len(alias) > 255 for alias in aliases):
        return jsonify({"ok": False, "error": "Maksimal 50 alias dan 255 karakter per alias."}), 400
    source = body.get("source") or ""
    reference_url = body.get("reference_url") or ""
    if not isinstance(source, str) or len(source.strip()) > 255:
        return jsonify({"ok": False, "error": "source harus berupa string maksimal 255 karakter."}), 400
    if not isinstance(reference_url, str) or len(reference_url.strip()) > 1024:
        return jsonify({"ok": False, "error": "reference_url harus berupa string maksimal 1024 karakter."}), 400
    source = source.strip()
    reference_url = reference_url.strip()
    with get_db_cursor(commit=True) as cur:
        affected = cur.execute(
            """UPDATE screening_entities
               SET entity_name = %s, aliases_json = %s, category = %s,
                   source = %s, reference_url = %s
               WHERE screening_id = %s""",
            (
                name,
                json.dumps(aliases, ensure_ascii=False),
                category,
                source or None,
                reference_url or None,
                screening_id,
            ),
        )
        if not affected:
            cur.execute(
                "SELECT screening_id FROM screening_entities WHERE screening_id = %s",
                (screening_id,),
            )
            affected = bool(cur.fetchone())
    if not affected:
        return jsonify({"ok": False, "error": "Entitas screening tidak ditemukan."}), 404
    user = get_current_user() or {}
    record_audit_log(
        str(user.get("name") or user.get("email") or user.get("sub") or "unknown"),
        "SCREENING_ENTITY_UPDATED",
        screening_id,
    )
    return jsonify({"ok": True, "entity_id": screening_id})


@monitoring_bp.delete("/api/screening/entities/<screening_id>")
@require_roles(*WRITE_ROLES)
def delete_screening_entity(screening_id: str):
    with get_db_cursor(commit=True) as cur:
        affected = cur.execute(
            "DELETE FROM screening_entities WHERE screening_id = %s",
            (screening_id,),
        )
    if not affected:
        return jsonify({"ok": False, "error": "Entitas screening tidak ditemukan."}), 404
    user = get_current_user() or {}
    record_audit_log(
        str(user.get("name") or user.get("email") or user.get("sub") or "unknown"),
        "SCREENING_ENTITY_DELETED",
        screening_id,
    )
    return jsonify({"ok": True, "deleted": screening_id})


@monitoring_bp.post("/api/screening/check")
@require_roles(*READ_ROLES)
def check_screening():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("name"), str) or not body["name"].strip():
        return jsonify({"ok": False, "error": "name wajib diisi."}), 400
    try:
        threshold = float(body.get("threshold", 0.85))
        if not 0.0 <= threshold <= 1.0:
            raise ValueError
        matches = screen_name(body["name"], _screening_entries(), threshold)
    except (TypeError, ValueError) as exc:
        return jsonify({"ok": False, "error": str(exc) or "threshold harus bernilai 0-1."}), 400
    return jsonify({"ok": True, "matches": matches, "review_required": bool(matches)})


@monitoring_bp.post("/api/monitoring/graph")
@require_roles(*READ_ROLES)
def transaction_graph():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "Body harus objek JSON."}), 400
    if "latest" in body and not isinstance(body["latest"], bool):
        return jsonify({"ok": False, "error": "latest harus bernilai boolean."}), 400
    if body.get("latest") and body.get("dataset_id"):
        return jsonify({"ok": False, "error": "Pilih latest atau dataset_id, bukan keduanya."}), 400

    dataset_id = None
    source_transaction_count = None
    if body.get("latest") or body.get("dataset_id"):
        try:
            scored = load_scored()
        except FileNotFoundError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 404
        if "dataset_id" not in scored.columns or scored.empty:
            return jsonify({"ok": False, "error": "Belum ada dataset hasil scoring."}), 404
        if body.get("latest"):
            latest = scored[scored["is_latest"].astype(str).str.lower().isin({"true", "1"})] if "is_latest" in scored else scored
            dataset_id = str(latest["dataset_id"].iloc[0]) if not latest.empty else str(scored["dataset_id"].iloc[0])
        else:
            dataset_id = str(body["dataset_id"])
        selected = scored[scored["dataset_id"].astype(str) == dataset_id]
        if selected.empty:
            return jsonify({"ok": False, "error": "Dataset hasil scoring tidak ditemukan."}), 404
        source_transaction_count = len(selected)
        transactions = selected.head(5000).to_dict(orient="records")
    elif isinstance(body.get("transactions"), list):
        transactions = body["transactions"]
    else:
        return jsonify({"ok": False, "error": "Kirim transactions atau dataset_id/latest."}), 400
    if len(transactions) > 5000:
        return jsonify({"ok": False, "error": "Maksimal 5000 transaksi per graph."}), 413
    if any(not isinstance(tx, dict) for tx in transactions):
        return jsonify({"ok": False, "error": "Setiap transaksi harus berupa objek."}), 400
    graph = build_transaction_graph(transactions)
    graph["dataset_id"] = dataset_id
    graph["source_transaction_count"] = source_transaction_count or len(transactions)
    graph["truncated"] = graph["source_transaction_count"] > len(transactions)
    return jsonify({"ok": True, "graph": graph})
