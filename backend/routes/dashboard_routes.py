"""Dashboard and Operational Monitoring Routes.

Handles the root HTML dashboard serving, health checks, summary metrics,
alerts stream, case investigations, and ML model performance metrics.
"""
from __future__ import annotations

import csv
from io import StringIO
from datetime import date, datetime, timezone
from decimal import Decimal
import uuid
from flask import Blueprint, jsonify, request, send_from_directory, render_template, Response
import numpy as np
import pandas as pd

from backend.aml.random_forest import FEATURES, compute_risk_level
from backend.config.paths import (
    ASSETS_DIR,
    FRONTEND_DIR,
    PRIMARY_MODEL_PATH,
    SECONDARY_MODEL_PATH,
    FRAUD_MODEL_PATH,
)
from backend.config.settings import MYSQL_AVAILABLE
from backend.services.dataset_service import read_registry
from backend.services.ml_service import (
    get_models,
    get_fraud_model,
    load_scored,
    metrics_data,
    fraud_metrics_data,
)
from backend.services.auth_service import get_current_user, record_audit_log, require_roles
from backend.utils.db import check_connection, get_db_cursor

dashboard_bp = Blueprint("dashboard_bp", __name__)


@dashboard_bp.get("/")
@dashboard_bp.get("/dashboard")
def dashboard_view():
    """Serves the primary FCIP dashboard overview."""
    return render_template("dashboard.html", active_page="dashboard")

@dashboard_bp.get("/alerts")
def alerts_view():
    return render_template("alert-queue.html", active_page="alerts")

@dashboard_bp.get("/alerts/detail")
def alert_detail_view():
    return render_template("alert-detail.html", active_page="alert-detail")

@dashboard_bp.get("/cases")
def cases_view():
    return render_template("case-management.html", active_page="cases")

@dashboard_bp.get("/rules")
def rules_view():
    return render_template("rule-management.html", active_page="rules")

@dashboard_bp.get("/operations")
@dashboard_bp.get("/data-operations")
def operations_view():
    return render_template("data-operations.html", active_page="operations")

@dashboard_bp.get("/reporting")
def reporting_view():
    return render_template("reporting.html", active_page="reporting")

@dashboard_bp.get("/governance")
def governance_view():
    return render_template("governance.html", active_page="governance")

@dashboard_bp.get("/css/<path:filename>")
def serve_css(filename):
    return send_from_directory(FRONTEND_DIR / "css", filename)

@dashboard_bp.get("/js/<path:filename>")
def serve_js(filename):
    return send_from_directory(FRONTEND_DIR / "js", filename)

@dashboard_bp.get("/assets/<path:filename>")
def serve_assets(filename):
    return send_from_directory(FRONTEND_DIR / "assets", filename)


@dashboard_bp.get("/Assets/<path:filename>")
def serve_root_assets(filename):
    return send_from_directory(ASSETS_DIR, filename)


@dashboard_bp.get("/api/workspace/badges")
def api_workspace_badges():
    """Returns live sidebar badge counts (alert accounts, active cases, pending users)."""
    alert_accounts = 0
    active_cases = 0
    pending_users = 0
    current_usr = get_current_user()
    is_admin = bool(current_usr and str(current_usr.get("role") or "").strip().lower() == "admin")

    if not MYSQL_AVAILABLE:
        return jsonify({
            "ok": True,
            "alert_accounts": 0,
            "active_cases": 0,
            "pending_users": 0,
        })

    try:
        with get_db_cursor(commit=False) as cur:
            cur.execute("SELECT COUNT(DISTINCT account_id) AS cnt FROM alerts WHERE UPPER(priority) = 'CRITICAL'")
            alert_accounts = int((cur.fetchone() or {}).get("cnt") or 0)

            cur.execute(
                "SELECT COUNT(*) AS cnt FROM investigations WHERE UPPER(COALESCE(status, 'OPEN')) NOT IN ('CLOSED', 'REJECTED')"
            )
            active_cases = int((cur.fetchone() or {}).get("cnt") or 0)

            if is_admin:
                cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE LOWER(COALESCE(status, '')) = 'pending'")
                pending_users = int((cur.fetchone() or {}).get("cnt") or 0)

        return jsonify({
            "ok": True,
            "alert_accounts": alert_accounts,
            "active_cases": active_cases,
            "pending_users": pending_users,
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memuat notifikasi workspace: {exc}"}), 500


@dashboard_bp.get("/api/health")
def health():
    """System health check: verifies database, ML model, and dataset connectivity."""
    model, load_err, aml_model, aml_err = get_models()
    fraud_model, fraud_err = get_fraud_model()
    active_model = aml_model if aml_model is not None else model
    if active_model is None:
        return jsonify({"ok": False, "error": aml_err or load_err or "Model belum dilatih."}), 503

    try:
        rows = len(load_scored())
    except Exception:
        rows = 0

    db_status = check_connection() if MYSQL_AVAILABLE else {"ok": False, "error": "Modul db tidak tersedia"}
    model_name = SECONDARY_MODEL_PATH.name if aml_model is not None else PRIMARY_MODEL_PATH.name
    fraud_model_name = FRAUD_MODEL_PATH.name if FRAUD_MODEL_PATH is not None else None

    return jsonify({
        "ok": True,
        "model_type": type(getattr(active_model, "named_steps", {}).get("classifier", active_model)).__name__,
        "model_path": str(model_name),
        "aml_model_path": str(SECONDARY_MODEL_PATH.name),
        "fraud_model_path": str(fraud_model_name) if fraud_model_name else None,
        "feature_count": len(FEATURES),
        "scored_transaction_rows": rows,
        "dataset_connected": rows > 0,
        "database_connected": bool(db_status.get("ok")),
        "database": db_status,
        "models": {
            "aml": active_model is not None,
            "fraud": fraud_model is not None,
        },
        "fraud_model_ready": fraud_model is not None,
        "fraud_model_error": fraud_err,
    })


@dashboard_bp.get("/api/summary")
@dashboard_bp.get("/api/dashboard/summary")
def summary():
    """Aggregates batch-scoped dashboard metrics and actual prediction trends."""
    threshold = request.args.get("threshold", default="0.5")
    alert_type = request.args.get("type", "").strip().upper()
    upload_id = request.args.get("upload_id", "").strip()
    try:
        threshold_val = float(threshold)
        if not 0 <= threshold_val <= 1:
            raise ValueError
    except ValueError:
        return jsonify({"ok": False, "error": "threshold harus 0 sampai 1"}), 400
    if alert_type not in {"", "ALL", "FRAUD", "AML"}:
        return jsonify({"ok": False, "error": "type harus FRAUD, AML, atau ALL"}), 400
    if upload_id.upper() == "ALL":
        upload_id = ""

    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=False) as cur:
                cur.execute("""
                    SELECT
                        COUNT(*) AS total_active,
                        SUM(CASE WHEN UPPER(upload_type) IN ('FRAUD', 'DUAL') THEN 1 ELSE 0 END) AS active_fraud,
                        SUM(CASE WHEN UPPER(upload_type) IN ('AML', 'DUAL') THEN 1 ELSE 0 END) AS active_aml
                    FROM upload_batches
                    WHERE status != 'CLOSED'
                """)
                batch_counts = cur.fetchone() or {}

                if not upload_id and alert_type in ("FRAUD", "AML"):
                    cur.execute(
                        """
                        SELECT batch_id
                        FROM upload_batches
                        WHERE status != 'CLOSED'
                          AND (UPPER(upload_type) = %s OR UPPER(upload_type) = 'DUAL')
                        ORDER BY created_at DESC
                        LIMIT 1
                        """,
                        (alert_type,),
                    )
                    default_batch = cur.fetchone() or {}
                    if default_batch.get("batch_id"):
                        upload_id = str(default_batch["batch_id"])

                transaction_conditions = []
                transaction_params = []
                alert_conditions = []
                alert_params = []
                if alert_type in ("FRAUD", "AML"):
                    alert_conditions.append("(UPPER(alert_type) = %s OR UPPER(detection_type) = %s)")
                    alert_params.extend([alert_type, alert_type])
                if upload_id:
                    transaction_conditions.append("batch_id = %s")
                    transaction_params.append(upload_id)
                    alert_conditions.append("upload_batch_id = %s")
                    alert_params.append(upload_id)

                transaction_where = f"WHERE {' AND '.join(transaction_conditions)}" if transaction_conditions else ""
                alert_where = f"WHERE {' AND '.join(alert_conditions)}" if alert_conditions else ""

                cur.execute(f"SELECT COUNT(*) AS cnt FROM transactions {transaction_where}", transaction_params)
                total_tx = int((cur.fetchone() or {}).get("cnt") or 0)

                cur.execute(f"""
                    SELECT COUNT(*) AS total_alerts,
                        COUNT(DISTINCT account_id) AS accounts_with_alerts,
                        SUM(CASE WHEN UPPER(alert_type) = 'FRAUD' OR UPPER(detection_type) = 'FRAUD' THEN 1 ELSE 0 END) AS fraud_alerts,
                        SUM(CASE WHEN UPPER(alert_type) = 'AML' OR UPPER(detection_type) = 'AML' THEN 1 ELSE 0 END) AS aml_alerts,
                        SUM(CASE WHEN UPPER(alert_type) = 'AML' AND UPPER(status) NOT IN ('CLOSED', 'FALSE POSITIVE') THEN 1 ELSE 0 END) AS aml_open_alerts,
                        SUM(CASE WHEN is_uploaded = TRUE THEN 1 ELSE 0 END) AS uploaded_count
                    FROM alerts
                    {alert_where}
                """, alert_params)
                alert_stats = cur.fetchone() or {}

                prediction_source = {
                    "FRAUD": "SELECT prediction_id, transaction_id, upload_batch_id, prediction, risk_score, created_at FROM fraud_predictions",
                    "AML": "SELECT prediction_id, transaction_id, upload_batch_id, prediction, risk_score, created_at FROM aml_predictions",
                }
                if alert_type in prediction_source:
                    predictions_sql = prediction_source[alert_type]
                else:
                    predictions_sql = (
                        f"{prediction_source['FRAUD']} UNION ALL {prediction_source['AML']}"
                    )

                prediction_conditions = []
                prediction_params = []
                if upload_id:
                    prediction_conditions.append("p.upload_batch_id = %s")
                    prediction_params.append(upload_id)
                prediction_where = f"WHERE {' AND '.join(prediction_conditions)}" if prediction_conditions else ""
                cur.execute(f"""
                    SELECT COUNT(*) AS total_predictions,
                        SUM(CASE WHEN UPPER(p.prediction) = 'SUSPICIOUS' THEN 1 ELSE 0 END) AS pred_susp,
                        SUM(CASE WHEN UPPER(p.prediction) = 'NORMAL' THEN 1 ELSE 0 END) AS pred_norm,
                        SUM(CASE WHEN p.risk_score >= 0.80 THEN 1 ELSE 0 END) AS critical_risk,
                        SUM(CASE WHEN p.risk_score >= 0.60 AND p.risk_score < 0.80 THEN 1 ELSE 0 END) AS high_risk,
                        SUM(CASE WHEN p.risk_score >= 0.30 AND p.risk_score < 0.60 THEN 1 ELSE 0 END) AS medium_risk,
                        SUM(CASE WHEN p.risk_score < 0.30 THEN 1 ELSE 0 END) AS low_risk,
                        SUM(CASE WHEN p.upload_batch_id IS NOT NULL THEN 1 ELSE 0 END) AS uploaded_count,
                        SUM(CASE WHEN p.upload_batch_id IS NOT NULL AND UPPER(p.prediction) = 'SUSPICIOUS' THEN 1 ELSE 0 END) AS uploaded_susp,
                        SUM(CASE WHEN p.upload_batch_id IS NOT NULL AND UPPER(p.prediction) = 'NORMAL' THEN 1 ELSE 0 END) AS uploaded_norm
                    FROM ({predictions_sql}) p
                    {prediction_where}
                """, prediction_params)
                prediction_stats = cur.fetchone() or {}

                if upload_id:
                    cur.execute(f"""
                        SELECT DATE(COALESCE(t.value_datetime_utc, t.created_at, p.created_at)) AS period_date,
                            COUNT(DISTINCT CASE WHEN UPPER(p.prediction) = 'SUSPICIOUS' THEN p.transaction_id END) AS flagged_count,
                            COUNT(DISTINCT p.transaction_id) AS prediction_count
                        FROM ({predictions_sql}) p
                        LEFT JOIN transactions t
                            ON t.transaction_id = p.transaction_id
                        WHERE p.upload_batch_id = %s
                          AND COALESCE(t.value_datetime_utc, t.created_at, p.created_at) IS NOT NULL
                        GROUP BY DATE(COALESCE(t.value_datetime_utc, t.created_at, p.created_at))
                        ORDER BY period_date DESC
                        LIMIT 10
                    """, (upload_id,))
                else:
                    cur.execute(f"""
                        SELECT DATE(COALESCE(t.value_datetime_utc, t.created_at)) AS period_date,
                            COUNT(DISTINCT CASE WHEN UPPER(p.prediction) = 'SUSPICIOUS' THEN p.transaction_id END) AS flagged_count,
                            COUNT(DISTINCT p.transaction_id) AS prediction_count
                        FROM transactions t
                        LEFT JOIN ({predictions_sql}) p
                            ON p.transaction_id = t.transaction_id
                            AND p.upload_batch_id = t.batch_id
                        WHERE COALESCE(t.value_datetime_utc, t.created_at) IS NOT NULL
                        GROUP BY DATE(COALESCE(t.value_datetime_utc, t.created_at))
                        ORDER BY period_date DESC
                        LIMIT 10
                    """)
                trend_rows = cur.fetchall() or []
                trend_points = [
                    {
                        "date": str(row.get("period_date")) if row.get("period_date") else "",
                        "count": int(row.get("flagged_count") or 0),
                        "prediction_count": int(row.get("prediction_count") or 0),
                    }
                    for row in reversed(trend_rows)
                ]

                cur.execute(f"""
                    SELECT COALESCE(NULLIF(synthetic_pattern, ''), 'UNSPECIFIED') AS pattern, COUNT(*) AS count
                    FROM alerts
                    {alert_where}
                    GROUP BY COALESCE(NULLIF(synthetic_pattern, ''), 'UNSPECIFIED')
                    ORDER BY count DESC
                    LIMIT 5
                """, alert_params)
                patterns = cur.fetchall() or []

                if upload_id:
                    cur.execute("SELECT * FROM upload_batches WHERE batch_id = %s LIMIT 1", (upload_id,))
                else:
                    cur.execute("SELECT * FROM upload_batches ORDER BY created_at DESC LIMIT 1")
                latest_batch_row = cur.fetchone()
                latest_upload_data = None
                active_dataset = None
                if latest_batch_row:
                    latest_upload_data = {
                        "dataset_id": latest_batch_row.get("batch_id"),
                        "dataset_name": latest_batch_row.get("dataset_name"),
                        "filename": latest_batch_row.get("filename"),
                        "uploaded_at": str(latest_batch_row.get("created_at")),
                        "total_transactions": int(latest_batch_row.get("total_rows") or 0),
                    }
                    active_dataset = {
                        "upload_id": latest_batch_row.get("batch_id"),
                        "dataset_name": latest_batch_row.get("dataset_name"),
                        "dataset_type": latest_batch_row.get("upload_type") or alert_type or "DUAL",
                        "uploaded_at": str(latest_batch_row.get("created_at")),
                        "total_transactions": int(latest_batch_row.get("total_rows") or 0),
                    }

                total_predictions = int(prediction_stats.get("total_predictions") or 0)
                effective_total_tx = total_tx if total_tx > 0 else (total_predictions if upload_id and total_predictions > 0 else 0)
                crit_risk = int(prediction_stats.get("critical_risk") or 0)
                hi_risk = int(prediction_stats.get("high_risk") or 0)
                med_risk = int(prediction_stats.get("medium_risk") or 0)
                lo_risk = int(prediction_stats.get("low_risk") or 0)
                accts_with_alerts = int(alert_stats.get("accounts_with_alerts") or 0)
                total_active_datasets = int(batch_counts.get("total_active") or 0)
                return jsonify({
                    "ok": True,
                    "empty_state": effective_total_tx == 0,
                    "predictions_available": total_predictions > 0,
                    "dataset_type": alert_type or "ALL",
                    "total_transactions": effective_total_tx,
                    "total_predictions": total_predictions,
                    "predicted_suspicious": int(prediction_stats.get("pred_susp") or 0),
                    "predicted_normal": int(prediction_stats.get("pred_norm") or 0),
                    "total_alerts": int(alert_stats.get("total_alerts") or 0),
                    "total_fraud_alerts": int(alert_stats.get("fraud_alerts") or 0),
                    "total_aml_alerts": int(alert_stats.get("aml_alerts") or 0),
                    "aml_open_alerts": int(alert_stats.get("aml_open_alerts") or 0),
                    "source_suspicious": int(prediction_stats.get("pred_susp") or 0),
                    "source_normal": int(prediction_stats.get("pred_norm") or 0),
                    "edge_cases": 0,
                    "accounts_with_alerts": accts_with_alerts,
                    "accounts_with_fraud_alerts": accts_with_alerts if alert_type == "FRAUD" else 0,
                    "accounts_with_aml_alerts": accts_with_alerts if alert_type == "AML" else 0,
                    "critical_risk": crit_risk,
                    "high_risk": hi_risk,
                    "medium_risk": med_risk,
                    "low_risk": lo_risk,
                    "fraud_high_risk": (crit_risk + hi_risk) if alert_type in ("FRAUD", "", "ALL") else 0,
                    "fraud_medium_risk": med_risk if alert_type in ("FRAUD", "", "ALL") else 0,
                    "fraud_low_risk": lo_risk if alert_type in ("FRAUD", "", "ALL") else 0,
                    "aml_high_risk": (crit_risk + hi_risk) if alert_type in ("AML", "", "ALL") else 0,
                    "aml_medium_risk": med_risk if alert_type in ("AML", "", "ALL") else 0,
                    "aml_low_risk": lo_risk if alert_type in ("AML", "", "ALL") else 0,
                    "threshold": threshold_val,
                    "uploaded_transactions": int(alert_stats.get("uploaded_count") or 0),
                    "uploaded_suspicious": int(prediction_stats.get("uploaded_susp") or 0),
                    "uploaded_normal": int(prediction_stats.get("uploaded_norm") or 0),
                    "patterns": patterns,
                    "trend": trend_points,
                    "latest_upload": latest_upload_data,
                    "active_dataset": active_dataset,
                    "active_datasets_count": total_active_datasets,
                    "total_active_datasets": total_active_datasets,
                    "active_fraud_datasets": int(batch_counts.get("active_fraud") or 0),
                    "active_aml_datasets": int(batch_counts.get("active_aml") or 0),
                    "source": "MySQL (financial_crime)",
                    "warning": "Dataset FCIP sintetis berbasis database lokal MySQL/MariaDB.",
                    "alert_type": alert_type or "ALL",
                    "upload_id": upload_id or None,
                })
        except Exception as exc:
            return jsonify({"ok": False, "error": f"Gagal memuat ringkasan dashboard: {exc}"}), 500

    # Fallback to CSV
    if upload_id:
        return jsonify({"ok": False, "error": "Ringkasan berdasarkan batch memerlukan koneksi database."}), 503
    try:
        df = load_scored()
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 503

    if alert_type in {"FRAUD", "AML"}:
        if "alert_type" not in df.columns:
            return jsonify({"ok": False, "error": "Kolom alert_type tidak tersedia pada dataset lokal."}), 503
        df = df[df["alert_type"].astype(str).str.upper() == alert_type].copy()

    scores = pd.to_numeric(
        df["risk_score"] if "risk_score" in df.columns else pd.Series(0, index=df.index),
        errors="coerce",
    ).fillna(0)
    predictions_available = not df.empty and ("prediction" in df.columns or "risk_score" in df.columns)
    if "prediction" in df.columns:
        predicted_suspicious = df["prediction"].astype(str).str.upper().eq("SUSPICIOUS")
        predicted_normal = df["prediction"].astype(str).str.upper().eq("NORMAL")
    elif "risk_score" in df.columns:
        predicted_suspicious = scores.ge(threshold_val)
        predicted_normal = ~predicted_suspicious
    else:
        predicted_suspicious = pd.Series(False, index=df.index)
        predicted_normal = pd.Series(False, index=df.index)
    critical_count = int(scores.ge(0.80).sum()) if predictions_available else 0
    high_count = int((scores.ge(0.60) & scores.lt(0.80)).sum()) if predictions_available else 0
    medium_count = int((scores.ge(0.30) & scores.lt(0.60)).sum()) if predictions_available else 0
    low_count = int(scores.lt(0.30).sum()) if predictions_available else 0

    latest_upload = None
    registry = read_registry()
    src_susp = int(predicted_suspicious.sum())
    src_norm = int(predicted_normal.sum())
    if registry:
        first = registry[0]
        stats = first.get("scoring_stats", {})
        uploaded_count = int(df.get("is_uploaded", pd.Series(False, index=df.index)).fillna(False).astype(bool).sum())
        latest_upload = {
            "dataset_id": first.get("dataset_id"),
            "dataset_name": first.get("dataset_name"),
            "filename": first.get("filename"),
            "uploaded_at": first.get("uploaded_at"),
            "total_transactions": first.get("rows", stats.get("total_rows", 0)),
            "predicted_suspicious": stats.get("predicted_suspicious", 0),
            "predicted_normal": stats.get("predicted_normal", 0),
            "high_risk": critical_count + high_count,
            "medium_risk": medium_count,
            "low_risk": low_count,
        }
    else:
        uploaded_count = 0

    trend_points = []
    date_column = next(
        (column for column in ("value_datetime_utc", "transaction_time", "business_date", "created_at") if column in df.columns),
        None,
    )
    if date_column and not df.empty:
        trend_frame = pd.DataFrame({
            "period_date": pd.to_datetime(df[date_column], errors="coerce").dt.strftime("%Y-%m-%d"),
            "flagged_count": predicted_suspicious.astype(int),
            "prediction_count": int(predictions_available),
        }).dropna(subset=["period_date"])
        trend_rows = trend_frame.groupby("period_date", as_index=False).sum().sort_values("period_date").tail(10)
        trend_points = [
            {
                "date": str(row["period_date"]),
                "count": int(row["flagged_count"]),
                "prediction_count": int(row["prediction_count"]),
            }
            for _, row in trend_rows.iterrows()
        ]

    patterns = []
    if "synthetic_pattern" in df.columns and predicted_suspicious.any():
        pattern_counts = (
            df.loc[predicted_suspicious, "synthetic_pattern"]
            .fillna("UNSPECIFIED").replace("", "UNSPECIFIED").value_counts().head(5)
        )
        patterns = [{"pattern": str(name), "count": int(count)} for name, count in pattern_counts.items()]

    return jsonify({
        "ok": True,
        "empty_state": df.empty,
        "predictions_available": predictions_available,
        "total_transactions": int(len(df)),
        "total_predictions": len(df) if predictions_available else 0,
        "predicted_suspicious": src_susp,
        "predicted_normal": src_norm,
        "total_alerts": src_susp,
        "total_fraud_alerts": src_susp if alert_type == "FRAUD" else 0,
        "total_aml_alerts": src_susp if alert_type == "AML" else 0,
        "aml_open_alerts": src_susp if alert_type == "AML" else 0,
        "source_suspicious": src_susp,
        "source_normal": src_norm,
        "edge_cases": 0,
        "accounts_with_alerts": int(df.loc[predicted_suspicious, "account_id"].nunique()) if "account_id" in df.columns else 0,
        "critical_risk": critical_count,
        "high_risk": high_count,
        "medium_risk": medium_count,
        "low_risk": low_count,
        "fraud_high_risk": (critical_count + high_count) if alert_type in {"FRAUD", "", "ALL"} else 0,
        "fraud_medium_risk": medium_count if alert_type in {"FRAUD", "", "ALL"} else 0,
        "fraud_low_risk": low_count if alert_type in {"FRAUD", "", "ALL"} else 0,
        "aml_high_risk": (critical_count + high_count) if alert_type in {"AML", "", "ALL"} else 0,
        "aml_medium_risk": medium_count if alert_type in {"AML", "", "ALL"} else 0,
        "aml_low_risk": low_count if alert_type in {"AML", "", "ALL"} else 0,
        "threshold": threshold_val,
        "uploaded_transactions": uploaded_count,
        "uploaded_suspicious": int(predicted_suspicious.sum()),
        "uploaded_normal": int(predicted_normal.sum()),
        "patterns": patterns,
        "trend": trend_points,
        "latest_upload": latest_upload,
        "active_dataset": latest_upload,
        "active_datasets_count": len(registry),
        "total_active_datasets": len(registry),
        "warning": "Data berasal dari dataset lokal.",
        "alert_type": alert_type or "ALL",
        "dataset_type": alert_type or "ALL",
    })


REPORT_TYPES = {"all", "fraud", "aml", "cases"}
REPORT_RISK_LEVELS = {"all", "critical", "high", "medium", "low"}
REPORT_WINDOWS = {"all", "30d", "7d", "current_batch"}


def _parse_reporting_scope():
    scope = {
        "type": request.args.get("type", "all").strip().lower(),
        "risk": request.args.get("risk", "all").strip().lower(),
        "window": request.args.get("window", "all").strip().lower(),
    }
    if scope["type"] not in REPORT_TYPES:
        raise ValueError("Tipe laporan harus all, fraud, aml, atau cases.")
    if scope["risk"] not in REPORT_RISK_LEVELS:
        raise ValueError("Filter risiko tidak valid.")
    if scope["window"] not in REPORT_WINDOWS:
        raise ValueError("Rentang waktu laporan tidak valid.")
    return scope


def _report_risk_condition(score_expression, risk_level):
    conditions = {
        "critical": f"COALESCE({score_expression}, 0) >= 80",
        "high": f"COALESCE({score_expression}, 0) >= 60 AND COALESCE({score_expression}, 0) < 80",
        "medium": f"COALESCE({score_expression}, 0) >= 30 AND COALESCE({score_expression}, 0) < 60",
        "low": f"COALESCE({score_expression}, 0) < 30",
    }
    return conditions.get(risk_level)


def _alert_report_scope(scope, batch_id, alias="al"):
    conditions = []
    params = []
    if scope["type"] == "fraud":
        conditions.append(f"(UPPER({alias}.alert_type) = 'FRAUD' OR UPPER({alias}.detection_type) = 'FRAUD')")
    elif scope["type"] == "aml":
        conditions.append(f"(UPPER({alias}.alert_type) = 'AML' OR UPPER({alias}.detection_type) = 'AML')")
    elif scope["type"] == "cases":
        conditions.append("1=0")

    risk_condition = _report_risk_condition(f"{alias}.risk_score", scope["risk"])
    if risk_condition:
        conditions.append(risk_condition)

    if scope["window"] == "7d":
        conditions.append(f"{alias}.created_at >= NOW() - INTERVAL '7 days'")
    elif scope["window"] == "30d":
        conditions.append(f"{alias}.created_at >= NOW() - INTERVAL '30 days'")
    elif scope["window"] == "current_batch":
        if batch_id:
            conditions.append(f"{alias}.upload_batch_id = %s")
            params.append(batch_id)
        else:
            conditions.append("1=0")
    return conditions, params


def _case_report_scope(scope, batch_id):
    conditions = []
    params = []
    if scope["type"] == "fraud":
        conditions.append(
            "(UPPER(i.case_type) = 'FRAUD' OR UPPER(al.alert_type) = 'FRAUD' OR UPPER(al.detection_type) = 'FRAUD')"
        )
    elif scope["type"] == "aml":
        conditions.append(
            "(UPPER(i.case_type) = 'AML' OR UPPER(al.alert_type) = 'AML' OR UPPER(al.detection_type) = 'AML')"
        )

    case_score = """COALESCE(i.risk_score, CASE UPPER(COALESCE(i.risk, ''))
        WHEN 'CRITICAL' THEN 90 WHEN 'HIGH' THEN 70
        WHEN 'MEDIUM' THEN 45 WHEN 'LOW' THEN 15 ELSE 0 END)"""
    risk_condition = _report_risk_condition(case_score, scope["risk"])
    if risk_condition:
        conditions.append(risk_condition)

    if scope["window"] == "7d":
        conditions.append("i.created_at >= NOW() - INTERVAL '7 days'")
    elif scope["window"] == "30d":
        conditions.append("i.created_at >= NOW() - INTERVAL '30 days'")
    elif scope["window"] == "current_batch":
        if batch_id:
            conditions.append("al.upload_batch_id = %s")
            params.append(batch_id)
        else:
            conditions.append("1=0")
    return conditions, params


def _where_sql(conditions):
    return f"WHERE {' AND '.join(conditions)}" if conditions else ""


@dashboard_bp.get("/api/reporting/stats")
def reporting_stats():
    """Returns live report metrics for the selected type, risk, and time scope."""
    current_usr = get_current_user()
    if current_usr and str(current_usr.get("role") or "").strip().lower() == "analyst":
        return jsonify({"ok": False, "error": "Akses ditolak: role 'analyst' tidak diizinkan mengakses Reporting."}), 403
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia."}), 503

    try:
        scope = _parse_reporting_scope()
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    try:
        with get_db_cursor(commit=False) as cur:
            batch_id = None
            if scope["window"] == "current_batch":
                cur.execute("SELECT batch_id FROM upload_batches ORDER BY created_at DESC LIMIT 1")
                latest_batch = cur.fetchone()
                batch_id = latest_batch.get("batch_id") if latest_batch else None

            alert_conditions, alert_params = _alert_report_scope(scope, batch_id)
            alert_where = _where_sql(alert_conditions)
            fraud_conditions = alert_conditions + [
                "(UPPER(al.alert_type) = 'FRAUD' OR UPPER(al.detection_type) = 'FRAUD')"
            ]
            fraud_where = _where_sql(fraud_conditions)
            aml_conditions = alert_conditions + [
                "(UPPER(al.alert_type) = 'AML' OR UPPER(al.detection_type) = 'AML')"
            ]
            aml_where = _where_sql(aml_conditions)

            case_conditions, case_params = _case_report_scope(scope, batch_id)
            case_where = _where_sql(case_conditions)

            if scope["type"] == "cases":
                cur.execute(f"""
                    SELECT COALESCE(SUM(i.transactions_count), 0) AS total_transactions
                    FROM investigations i
                    LEFT JOIN alerts al ON al.alert_id = i.alert_id
                    {case_where}
                """, case_params)
            elif scope["type"] == "all" and scope["risk"] == "all":
                transaction_conditions = []
                transaction_params = []
                if scope["window"] == "7d":
                    transaction_conditions.append("t.created_at >= NOW() - INTERVAL '7 days'")
                elif scope["window"] == "30d":
                    transaction_conditions.append("t.created_at >= NOW() - INTERVAL '30 days'")
                elif scope["window"] == "current_batch":
                    if batch_id:
                        transaction_conditions.append("t.batch_id = %s")
                        transaction_params.append(batch_id)
                    else:
                        transaction_conditions.append("1=0")
                cur.execute(
                    f"SELECT COUNT(*) AS total_transactions FROM transactions t {_where_sql(transaction_conditions)}",
                    transaction_params,
                )
            else:
                cur.execute(f"""
                    SELECT COUNT(DISTINCT al.transaction_id) AS total_transactions
                    FROM alerts al
                    {alert_where}
                """, alert_params)
            total_transactions = int((cur.fetchone() or {}).get("total_transactions") or 0)

            cur.execute(f"""
                SELECT
                    COUNT(*) AS total_alerts,
                    SUM(CASE WHEN (UPPER(alert_type) = 'FRAUD' OR UPPER(detection_type) = 'FRAUD')
                                  AND UPPER(status) NOT IN ('CLOSED', 'FALSE POSITIVE')
                             THEN 1 ELSE 0 END) AS fraud_open_alerts,
                    SUM(CASE WHEN UPPER(alert_type) = 'FRAUD' OR UPPER(detection_type) = 'FRAUD' THEN 1 ELSE 0 END) AS fraud_alerts,
                    SUM(CASE WHEN UPPER(alert_type) = 'AML' OR UPPER(detection_type) = 'AML' THEN 1 ELSE 0 END) AS aml_alerts
                FROM alerts al
                {alert_where}
            """, alert_params)
            alert_summary = cur.fetchone() or {}
            total_alerts = int(alert_summary.get("total_alerts") or 0)
            fraud_total = int(alert_summary.get("fraud_alerts") or 0)
            aml_total = int(alert_summary.get("aml_alerts") or 0)

            if scope["type"] == "cases":
                cur.execute(f"""
                    SELECT COALESCE(SUM(i.exposure), 0) AS total_risk_exposure
                    FROM investigations i
                    LEFT JOIN alerts al ON al.alert_id = i.alert_id
                    {case_where}
                """, case_params)
            else:
                cur.execute(f"""
                    SELECT COALESCE(SUM(amount_idr), 0) AS total_risk_exposure
                    FROM (
                        SELECT transaction_id, MAX(amount_idr) AS amount_idr
                        FROM alerts al
                        {alert_where}
                        GROUP BY transaction_id
                    ) scoped_alerts
                """, alert_params)
            risk_exposure = float((cur.fetchone() or {}).get("total_risk_exposure") or 0)

            cur.execute(f"""
                SELECT COALESCE(NULLIF(synthetic_pattern, ''), 'UNSPECIFIED') AS pattern, COUNT(*) AS count
                FROM alerts al
                {fraud_where}
                GROUP BY COALESCE(NULLIF(synthetic_pattern, ''), 'UNSPECIFIED')
                ORDER BY count DESC
                LIMIT 10
            """, alert_params)
            fraud_patterns = cur.fetchall() or []

            cur.execute(f"""
                SELECT account_id, SUM(alert_count) AS alert_count,
                    COALESCE(SUM(total_amount), 0) AS total_amount,
                    COALESCE(MAX(max_risk), 0) AS max_risk
                FROM (
                    SELECT account_id, transaction_id, COUNT(*) AS alert_count,
                        MAX(amount_idr) AS total_amount, MAX(risk_score) AS max_risk
                    FROM alerts al
                    {fraud_where}
                    GROUP BY account_id, transaction_id
                ) account_transactions
                GROUP BY account_id
                ORDER BY alert_count DESC, max_risk DESC
                LIMIT 10
            """, alert_params)
            fraud_accounts = cur.fetchall() or []

            cur.execute(f"""
                SELECT
                    SUM(CASE WHEN COALESCE(risk_score, 0) >= 80 THEN 1 ELSE 0 END) AS critical,
                    SUM(CASE WHEN COALESCE(risk_score, 0) >= 60 AND COALESCE(risk_score, 0) < 80 THEN 1 ELSE 0 END) AS high,
                    SUM(CASE WHEN COALESCE(risk_score, 0) >= 30 AND COALESCE(risk_score, 0) < 60 THEN 1 ELSE 0 END) AS medium,
                    SUM(CASE WHEN COALESCE(risk_score, 0) < 30 THEN 1 ELSE 0 END) AS low
                FROM alerts al
                {aml_where}
            """, alert_params)
            aml_tier_row = cur.fetchone() or {}
            aml_tiers = {key: int(aml_tier_row.get(key) or 0) for key in ("critical", "high", "medium", "low")}

            cur.execute(f"""
                SELECT COALESCE(NULLIF(synthetic_pattern, ''), 'UNSPECIFIED') AS pattern, COUNT(*) AS count
                FROM alerts al
                {aml_where}
                GROUP BY COALESCE(NULLIF(synthetic_pattern, ''), 'UNSPECIFIED')
                ORDER BY count DESC
                LIMIT 8
            """, alert_params)
            aml_typologies = cur.fetchall() or []

            cur.execute(f"""
                SELECT COUNT(*) AS total_cases,
                    SUM(CASE WHEN UPPER(i.status) != 'CLOSED' THEN 1 ELSE 0 END) AS active_cases,
                    SUM(CASE WHEN UPPER(i.status) = 'CLOSED' THEN 1 ELSE 0 END) AS closed_cases,
                    SUM(CASE WHEN UPPER(i.disposition) LIKE '%%STR%%'
                              OR UPPER(i.disposition) LIKE '%%SAR%%'
                             THEN 1 ELSE 0 END) AS cases_with_str_sar_disposition
                FROM investigations i
                LEFT JOIN alerts al ON al.alert_id = i.alert_id
                {case_where}
            """, case_params)
            case_summary = cur.fetchone() or {}

        total_cases = int(case_summary.get("total_cases") or 0)
        active_cases = int(case_summary.get("active_cases") or 0)
        closed_cases = int(case_summary.get("closed_cases") or 0)
        # The schema stores an SLA label, not a due date or completion duration.
        sla_rate = "N/A"

        return jsonify({
            "ok": True,
            "scope": {**scope, "batch_id": batch_id},
            "executive": {
                "total_transactions": total_transactions,
                "total_alerts": total_alerts,
                "alert_ratio": round(total_alerts * 100.0 / total_transactions, 2) if total_transactions else 0,
                "total_risk_exposure": risk_exposure,
                "active_cases": active_cases,
                "total_cases": total_cases,
                "sla_compliance_rate": sla_rate,
            },
            "fraud": {
                "total_alerts": fraud_total,
                "open_alerts": int(alert_summary.get("fraud_open_alerts") or 0) if scope["type"] in {"all", "fraud"} else 0,
                "patterns": fraud_patterns,
                "top_accounts": [
                    {
                        **row,
                        "alert_count": int(row.get("alert_count") or 0),
                        "total_amount": float(row.get("total_amount") or 0),
                        "max_risk": float(row.get("max_risk") or 0),
                    }
                    for row in fraud_accounts
                ],
            },
            "aml": {
                "total_alerts": aml_total,
                "str_ready": int(case_summary.get("cases_with_str_sar_disposition") or 0),
                "cases_with_str_sar_disposition": int(case_summary.get("cases_with_str_sar_disposition") or 0),
                "tiers": aml_tiers,
                "typologies": aml_typologies,
            },
            "investigation": {
                "total_cases": total_cases,
                "active_cases": active_cases,
                "closed_cases": closed_cases,
                "sla_compliance_rate": sla_rate,
            },
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memuat statistik laporan: {exc}"}), 500


@dashboard_bp.get("/api/reporting/export")
def export_reporting_csv():
    """Exports alert or case records using the selected report scope."""
    current_usr = get_current_user()
    if current_usr and str(current_usr.get("role") or "").strip().lower() == "analyst":
        return jsonify({"ok": False, "error": "Akses ditolak: role 'analyst' tidak diizinkan mengakses Reporting."}), 403
    try:
        scope = _parse_reporting_scope()
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia."}), 503

    try:
        with get_db_cursor(commit=False) as cur:
            batch_id = None
            if scope["window"] == "current_batch":
                cur.execute("SELECT batch_id FROM upload_batches ORDER BY created_at DESC LIMIT 1")
                latest_batch = cur.fetchone()
                batch_id = latest_batch.get("batch_id") if latest_batch else None

            if scope["type"] == "cases":
                conditions, params = _case_report_scope(scope, batch_id)
                cur.execute(f"""
                    SELECT i.case_id, i.alert_id, i.account_id, i.subject, i.case_type,
                        i.exposure, i.risk AS risk_level, i.risk_score, i.status, i.assignee,
                        i.sla, i.disposition, i.notes, i.created_at, i.updated_at,
                        al.upload_batch_id, al.dataset_name
                    FROM investigations i
                    LEFT JOIN alerts al ON al.alert_id = i.alert_id
                    {_where_sql(conditions)}
                    ORDER BY i.created_at DESC
                """, params)
                columns = [
                    "case_id", "alert_id", "account_id", "subject", "case_type",
                    "exposure", "risk_level", "risk_score", "status", "assignee",
                    "sla", "disposition", "notes", "created_at", "updated_at",
                    "upload_batch_id", "dataset_name",
                ]
            else:
                conditions, params = _alert_report_scope(scope, batch_id)
                cur.execute(f"""
                    SELECT alert_id, transaction_id, account_id, alert_type, priority,
                        risk_score, risk_level, prediction, amount_idr, status, assignee,
                        upload_batch_id, dataset_name, created_at
                    FROM alerts al
                    {_where_sql(conditions)}
                    ORDER BY created_at DESC
                """, params)
                columns = [
                    "alert_id", "transaction_id", "account_id", "alert_type", "priority",
                    "risk_score", "risk_level", "prediction", "amount_idr", "status",
                    "assignee", "upload_batch_id", "dataset_name", "created_at",
                ]
            rows = cur.fetchall() or []
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal mengekspor laporan: {exc}"}), 500

    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(serialize_db_record(rows))
    filename = f"fcip_{scope['type']}_{scope['risk']}_{scope['window']}_report.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@dashboard_bp.get("/api/alerts")
def alerts():
    """Returns alerts stream with options for latest batch or uploaded batches."""
    try:
        threshold = float(request.args.get("threshold", "0.5"))
        limit = int(request.args.get("limit", "1000"))
        batch = request.args.get("batch", "latest").strip().lower()
        if not 0 <= threshold <= 1 or not 1 <= limit <= 5000:
            raise ValueError
    except ValueError:
        return jsonify({"ok": False, "error": "threshold 0-1 dan limit 1-5000"}), 400

    upload_id = request.args.get("upload_id", "").strip()
    alert_type = (request.args.get("type", "") or request.args.get("alert_type", "")).strip().upper()

    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=False) as cur:
                where_clauses = []
                params = []
                if upload_id and upload_id.upper() != "ALL":
                    where_clauses.append("upload_batch_id = %s")
                    params.append(upload_id)
                elif batch == "latest":
                    where_clauses.append("is_latest = TRUE")
                elif batch == "uploaded":
                    where_clauses.append("is_uploaded = TRUE")
                else:
                    where_clauses.append("risk_score >= %s")
                    params.append(threshold * 100.0)

                if alert_type and alert_type != "ALL":
                    where_clauses.append("UPPER(alert_type) = %s")
                    params.append(alert_type)

                where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
                sql = f"""
                    SELECT 
                        alert_id, transaction_id, account_id, alert_type, priority,
                        risk_score, risk_level, prediction, synthetic_pattern, amount_idr,
                        status, assignee, sla, reason, source_label, is_uploaded,
                        is_latest, upload_batch_id, dataset_name, created_at AS transaction_time
                    FROM alerts
                    {where_sql}
                    ORDER BY is_latest DESC, risk_score DESC
                    LIMIT %s
                """
                params.append(limit)
                cur.execute(sql, params)
                db_rows = cur.fetchall()

                if not db_rows and batch in ["latest", "uploaded"]:
                    cur.execute(f"""
                        SELECT 
                            alert_id, transaction_id, account_id, alert_type, priority,
                            risk_score, risk_level, prediction, synthetic_pattern, amount_idr,
                            status, assignee, sla, reason, source_label, is_uploaded,
                            is_latest, upload_batch_id, dataset_name, created_at AS transaction_time
                        FROM alerts
                        ORDER BY risk_score DESC
                        LIMIT %s
                    """, (limit,))
                    db_rows = cur.fetchall()

                if db_rows:
                    cur.execute("SELECT COUNT(*) AS cnt FROM alerts WHERE is_latest = TRUE")
                    lat_cnt = cur.fetchone()["cnt"]
                    cur.execute("SELECT COUNT(*) AS cnt FROM alerts WHERE is_uploaded = TRUE")
                    up_cnt = cur.fetchone()["cnt"]
                    cur.execute("SELECT batch_id, dataset_name FROM upload_batches ORDER BY created_at DESC LIMIT 1")
                    lat_batch = cur.fetchone() or {}

                    for r in db_rows:
                        r["amount_idr"] = float(r["amount_idr"]) if r.get("amount_idr") is not None else 0.0
                        score_raw = float(r["risk_score"]) if r.get("risk_score") is not None else 0.0
                        r["risk_score"] = score_raw / 100.0 if score_raw > 1.0 else score_raw
                        r["risk_percent"] = r["risk_score"] * 100.0
                        if r.get("transaction_time") is not None and hasattr(r["transaction_time"], "strftime"):
                            r["transaction_time"] = r["transaction_time"].strftime("%Y-%m-%d %H:%M:%S")

                    return jsonify({
                        "ok": True,
                        "count": len(db_rows),
                        "threshold": threshold,
                        "batch": batch,
                        "latest_dataset_id": lat_batch.get("batch_id"),
                        "latest_dataset_name": lat_batch.get("dataset_name", "Batch Upload Terkini"),
                        "latest_count": int(lat_cnt),
                        "uploaded_count": int(up_cnt),
                        "alerts": db_rows,
                        "source": "MySQL (financial_crime)",
                    })
        except Exception as exc:
            print(f"MySQL alerts query failed, fallback to CSV: {exc}")

    # Fallback to CSV
    try:
        df = load_scored()
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 503

    is_uploaded = df.get("is_uploaded")
    if is_uploaded is None:
        is_uploaded = ~df["transaction_id"].astype(str).str.match(r"^TXN-\d{9}$")
    else:
        is_uploaded = is_uploaded.fillna(False).astype(bool) | (~df["transaction_id"].astype(str).str.match(r"^TXN-\d{9}$"))

    registry = read_registry()
    latest_id = registry[0].get("dataset_id") if registry else None
    latest_name = registry[0].get("dataset_name") if registry else "Batch Upload Terkini"
    latest_rows_cnt = int(registry[0].get("rows", 10)) if registry else 10

    if "is_latest" not in df.columns:
        df["is_latest"] = False
        up_idx = df[is_uploaded].index[:latest_rows_cnt]
        df.loc[up_idx, "is_latest"] = True
    else:
        df["is_latest"] = df["is_latest"].fillna(False).astype(bool)

    if "risk_level" not in df.columns:
        df["risk_level"] = [compute_risk_level(s) for s in df["risk_score"].fillna(0)]

    if "dataset_name" not in df.columns:
        df["dataset_name"] = None
        df.loc[df["is_latest"], "dataset_name"] = latest_name

    latest_rows = df[df["is_latest"]].copy()
    uploaded_rows = df[is_uploaded].copy()
    uploaded_rows["is_uploaded"] = True

    historical_rows = df[~is_uploaded & df["risk_score"].ge(threshold)].copy()
    historical_rows["is_uploaded"] = False
    historical_rows = historical_rows.sort_values("risk_score", ascending=False)

    if batch == "latest":
        combined = latest_rows if len(latest_rows) else uploaded_rows.head(latest_rows_cnt)
    elif batch == "uploaded":
        combined = uploaded_rows
    else:
        combined = pd.concat([uploaded_rows, historical_rows], ignore_index=True)

    q = combined.head(limit).replace({np.nan: None})
    cols = [
        "transaction_id", "account_id", "merchant_id", "device_id",
        "transaction_time", "amount_idr", "direction", "transaction_type",
        "channel", "source_label", "synthetic_pattern", "risk_score",
        "risk_percent", "risk_level", "prediction", "is_edge_case",
        "is_heldout_test_period", "is_uploaded", "is_latest",
        "dataset_id", "dataset_name"
    ]
    avail_cols = [c for c in cols if c in q.columns]
    rows = q[avail_cols].to_dict(orient="records")
    return jsonify({
        "ok": True,
        "count": len(rows),
        "threshold": threshold,
        "batch": batch,
        "latest_dataset_id": latest_id,
        "latest_dataset_name": latest_name,
        "latest_count": int(len(latest_rows)),
        "uploaded_count": int(len(uploaded_rows)),
        "alerts": rows,
    })


@dashboard_bp.post("/api/cases")
@dashboard_bp.post("/api/cases/create")
@require_roles("admin", "analyst", "investigator", "supervisor")
def create_case_from_alert():
    """Creates one investigation case from the highest-risk matching account alert."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Payload JSON tidak valid."}), 400

    account_id = str(payload.get("account_id") or "").strip()
    upload_id = str(payload.get("upload_id") or "").strip()
    alert_type_filter = str(payload.get("alert_type") or "").strip().upper()
    if not account_id:
        return jsonify({"ok": False, "error": "account_id wajib diisi."}), 400
    if alert_type_filter not in {"", "ALL", "AML", "FRAUD", "FRAUD & AML"}:
        return jsonify({"ok": False, "error": "Tipe alert tidak valid."}), 400
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia."}), 503

    where_clauses = ["al.account_id = %s"]
    params = [account_id]
    if upload_id and upload_id.upper() != "ALL":
        where_clauses.append("al.upload_batch_id = %s")
        params.append(upload_id)
    if alert_type_filter == "FRAUD":
        where_clauses.append("(UPPER(al.alert_type) = 'FRAUD' OR UPPER(al.detection_type) = 'FRAUD')")
    elif alert_type_filter == "AML":
        where_clauses.append("(UPPER(al.alert_type) = 'AML' OR UPPER(al.detection_type) = 'AML')")

    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute(f"""
                SELECT
                    al.alert_id, al.account_id, al.alert_type, al.detection_type,
                    al.risk_score, al.risk_level, al.amount_idr, al.assignee, al.sla,
                    al.reason,
                    COALESCE(NULLIF(c.full_name, ''), al.account_id) AS subject
                FROM alerts al
                LEFT JOIN accounts a ON a.account_id = al.account_id
                LEFT JOIN customers c ON c.customer_id = a.customer_id
                WHERE {" AND ".join(where_clauses)}
                ORDER BY al.risk_score DESC, al.created_at DESC, al.alert_id DESC
                LIMIT 1
                FOR UPDATE OF al
            """, params)
            alert = cur.fetchone()
            if not alert:
                return jsonify({"ok": False, "error": "Tidak ada alert yang cocok untuk akun dan batch ini."}), 404

            cur.execute(
                "SELECT case_id FROM investigations WHERE alert_id = %s LIMIT 1",
                (alert["alert_id"],),
            )
            existing_case = cur.fetchone()
            if existing_case:
                return jsonify({
                    "ok": False,
                    "duplicate": True,
                    "error": "Kasus untuk alert ini sudah pernah dibuat.",
                    "case_id": existing_case["case_id"],
                }), 409

            risk_score = float(alert.get("risk_score") or 0)
            risk = str(alert.get("risk_level") or "").strip().upper()
            if risk not in {"CRITICAL", "HIGH", "MEDIUM", "LOW"}:
                risk = "CRITICAL" if risk_score >= 80 else "HIGH" if risk_score >= 60 else "MEDIUM" if risk_score >= 50 else "LOW"
            case_id = f"CASE-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"
            subject = f"{alert.get('alert_type') or alert.get('detection_type') or 'Alert'} investigation - {alert.get('subject') or account_id} ({account_id})"[:255]
            notes = str(alert.get("reason") or "").strip() or f"Kasus dibuat dari Alert Queue untuk alert {alert['alert_id']}."

            cur.execute("""
                INSERT INTO investigations (
                    case_id, subject, exposure, case_type, transactions_count,
                    entities_count, risk, risk_score, status, assignee, sla,
                    notes, disposition, alert_id, account_id
                ) VALUES (%s, %s, %s, %s, 1, 1, %s, %s, 'OPEN', %s, %s, %s, 'Pending Investigation', %s, %s)
            """, (
                case_id,
                subject,
                float(alert.get("amount_idr") or 0),
                str(alert.get("detection_type") or alert.get("alert_type") or "AML")[:128],
                risk,
                risk_score,
                str(alert.get("assignee") or "Unassigned")[:128],
                str(alert.get("sla") or "24h left")[:64],
                notes[:20000],
                alert["alert_id"],
                account_id,
            ))

        actor = get_current_user() or {}
        record_audit_log(
            actor=str(actor.get("name") or actor.get("sub") or "unknown"),
            event_type="CASE_CREATED",
            target=case_id,
            result=f"Alert {alert['alert_id']}",
        )
        return jsonify({
            "ok": True,
            "case_id": case_id,
            "alert_id": alert["alert_id"],
            "account_id": account_id,
            "status": "OPEN",
        }), 201
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal membuat kasus: {exc}"}), 500


def _normalize_case_record(c: dict) -> dict:
    """Fills optional case columns (detection_type, priority) when absent from legacy schemas."""
    for field in ("exposure", "risk_score"):
        if field in c and c[field] is not None:
            c[field] = float(c[field])
    for field in ("created_at", "updated_at"):
        if field in c and c[field] is not None and hasattr(c[field], "strftime"):
            c[field] = c[field].strftime("%Y-%m-%d %H:%M:%S")
    if not c.get("detection_type"):
        ct = str(c.get("case_type") or "").upper()
        if "FRAUD" in ct and "AML" in ct:
            c["detection_type"] = "FRAUD & AML"
        elif "FRAUD" in ct:
            c["detection_type"] = "FRAUD"
        elif "AML" in ct:
            c["detection_type"] = "AML"
        else:
            c["detection_type"] = c.get("case_type") or "AML"
    if not c.get("priority"):
        c["priority"] = str(c.get("risk") or "MEDIUM").upper()
    return c


@dashboard_bp.get("/api/cases")
def api_cases():
    """Retrieves list of active case investigations."""
    current_usr = get_current_user()
    if current_usr and str(current_usr.get("role") or "").strip().lower() == "analyst":
        return jsonify({"ok": False, "error": "Akses ditolak: role 'analyst' tidak diizinkan mengakses Case Management."}), 403
    if MYSQL_AVAILABLE:
        try:
            with get_db_cursor(commit=False) as cur:
                cur.execute("SELECT * FROM investigations ORDER BY created_at DESC, updated_at DESC, case_id DESC")
                cases = cur.fetchall()
                total_exposure = 0.0
                active_cases = 0
                high_crit = 0
                sla_at_risk = 0
                for c in cases:
                    _normalize_case_record(c)
                    if c.get("exposure") is not None:
                        total_exposure += float(c["exposure"])

                    st = str(c.get("status") or "").upper()
                    if st not in ("CLOSED", "REJECTED"):
                        active_cases += 1
                    r = str(c.get("risk") or "").upper()
                    if r in ("CRITICAL", "HIGH"):
                        high_crit += 1
                    sla_str = str(c.get("sla", "")).lower()
                    if "overdue" in sla_str or "4h" in sla_str or "6h" in sla_str:
                        sla_at_risk += 1

                return jsonify({
                    "ok": True,
                    "cases": cases,
                    "stats": {
                        "active_cases": active_cases,
                        "high_critical_risk": high_crit,
                        "sla_at_risk": sla_at_risk,
                        "total_exposure": total_exposure,
                    },
                })
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500
    return jsonify({"ok": True, "cases": [], "stats": {}})


@dashboard_bp.get("/api/cases/<case_id>")
def api_case_detail(case_id):
    """Returns full investigation case metadata, linked alerts, and recent account transactions."""
    current_usr = get_current_user()
    if current_usr and str(current_usr.get("role") or "").strip().lower() == "analyst":
        return jsonify({"ok": False, "error": "Akses ditolak: role 'analyst' tidak diizinkan mengakses Case Management."}), 403
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database tidak tersedia"}), 503
    try:
        with get_db_cursor(commit=False) as cur:
            cur.execute("""
                SELECT
                    i.*,
                    c.full_name AS customer_name, c.kyc_status, c.occupation,
                    a.account_type, a.currency, a.status AS account_status
                FROM investigations i
                LEFT JOIN accounts a ON i.account_id = a.account_id
                LEFT JOIN customers c ON a.customer_id = c.customer_id
                WHERE i.case_id = %s
                LIMIT 1
            """, (case_id,))
            case_row = cur.fetchone()
            if not case_row:
                return jsonify({"ok": False, "error": f"Kasus {case_id} tidak ditemukan"}), 404

            _normalize_case_record(case_row)

            acct_id = case_row.get("account_id")
            linked_alerts = []
            linked_txs = []
            if acct_id:
                cur.execute("""
                    SELECT alert_id, transaction_id, alert_type, detection_type, priority,
                           risk_score, synthetic_pattern, amount_idr, status, reason,
                           upload_batch_id, created_at
                    FROM alerts
                    WHERE account_id = %s
                    ORDER BY risk_score DESC, created_at DESC
                    LIMIT 30
                """, (acct_id,))
                linked_alerts = cur.fetchall() or []
                for a in linked_alerts:
                    if a.get("amount_idr") is not None:
                        a["amount_idr"] = float(a["amount_idr"])
                    if a.get("risk_score") is not None:
                        a["risk_score"] = float(a["risk_score"])
                    if a.get("created_at") and hasattr(a["created_at"], "strftime"):
                        a["created_at"] = a["created_at"].strftime("%Y-%m-%d %H:%M:%S")

                cur.execute("""
                    SELECT transaction_id, direction, amount_idr, channel, transaction_type,
                           value_datetime_utc, status_from_source
                    FROM transactions
                    WHERE account_id = %s
                    ORDER BY value_datetime_utc DESC
                    LIMIT 20
                """, (acct_id,))
                linked_txs = cur.fetchall() or []
                for t in linked_txs:
                    if t.get("amount_idr") is not None:
                        t["amount_idr"] = float(t["amount_idr"])
                    if t.get("value_datetime_utc") and hasattr(t["value_datetime_utc"], "strftime"):
                        t["value_datetime_utc"] = t["value_datetime_utc"].strftime("%Y-%m-%d %H:%M:%S")

            return jsonify({
                "ok": True,
                "case": case_row,
                "linked_alerts": linked_alerts,
                "related_transactions": linked_txs,
            })
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


def _collect_case_alert_ids(case_row: dict) -> list[str]:
    import json as _json
    alert_ids = []
    if case_row.get("alert_id"):
        alert_ids.append(str(case_row["alert_id"]).strip())
    raw_rel = case_row.get("related_alert_ids")
    if raw_rel:
        try:
            parsed = _json.loads(raw_rel) if isinstance(raw_rel, str) else raw_rel
            if isinstance(parsed, list):
                alert_ids.extend(str(x).strip() for x in parsed if str(x).strip())
        except Exception:
            alert_ids.extend(x.strip() for x in str(raw_rel).split(",") if x.strip())
    return list(dict.fromkeys(a for a in alert_ids if a))


def _map_case_status_to_alert_status(case_status: str, disposition: str | None) -> str | None:
    st = str(case_status or "").upper()
    disp = str(disposition or "").strip().lower()
    if st == "CLOSED":
        return "FALSE POSITIVE" if disp == "false positive" else "CLOSED"
    if st == "ESCALATED":
        return "ESCALATED"
    if st in {"IN PROGRESS", "PENDING REVIEW"}:
        return "UNDER INVESTIGATION"
    return None


@dashboard_bp.get("/api/cases/investigators")
@require_roles("admin", "investigator", "supervisor", "auditor")
def api_case_investigators():
    """Returns all active investigator users from the database for case assignment."""
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": True, "investigators": []})
    try:
        with get_db_cursor(commit=False) as cur:
            cur.execute("""
                SELECT user_id, name, email, role, status
                FROM users
                WHERE LOWER(COALESCE(role, '')) LIKE '%investigator%'
                  AND LOWER(COALESCE(status, 'active')) IN ('active', 'approved')
                ORDER BY name ASC
            """)
            rows = cur.fetchall() or []
            investigators = [
                {
                    "id": r.get("user_id"),
                    "name": r.get("name"),
                    "email": r.get("email"),
                    "role": r.get("role"),
                    "status": r.get("status"),
                }
                for r in rows
                if r.get("name")
            ]
        return jsonify({"ok": True, "investigators": investigators})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memuat daftar investigator: {exc}"}), 500


@dashboard_bp.post("/api/cases/<case_id>/update")
@require_roles("admin", "investigator", "supervisor")
def update_case(case_id):
    """Updates editable investigation fields for an existing case."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Payload JSON tidak valid."}), 400
    allowed_statuses = {"OPEN", "IN PROGRESS", "PENDING REVIEW", "ESCALATED", "CLOSED"}
    status = str(payload.get("status", "")).strip().upper() if "status" in payload else None
    if status is not None and status not in allowed_statuses:
        return jsonify({"ok": False, "error": "Status kasus tidak valid."}), 400

    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia."}), 503

    actor = get_current_user() or {}
    actor_name = str(actor.get("name") or actor.get("full_name") or actor.get("email") or actor.get("sub") or "").strip()
    actor_user_id = str(actor.get("user_id") or actor.get("sub") or "").strip()
    actor_role = str(actor.get("role") or "").strip().lower()
    is_privileged = actor_role in {"admin", "supervisor"}
    assign_to_current_user = bool(payload.get("assign_to_current_user"))
    expected_updated_at = str(payload.get("expected_updated_at") or "").strip()
    force_takeover = bool(payload.get("force_takeover"))
    new_priority = str(payload.get("priority", "")).strip().upper() if "priority" in payload else None
    if new_priority is not None and new_priority not in {"CRITICAL", "HIGH", "MEDIUM", "LOW"}:
        return jsonify({"ok": False, "error": "Prioritas kasus tidak valid."}), 400

    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                SELECT *
                FROM investigations
                WHERE case_id = %s
                FOR UPDATE
                """,
                (case_id,),
            )
            case = cur.fetchone()
            if not case:
                return jsonify({"ok": False, "error": "Kasus tidak ditemukan."}), 404

            raw_upd = case.get("updated_at")
            db_updated_str = (
                raw_upd.strftime("%Y-%m-%d %H:%M:%S")
                if hasattr(raw_upd, "strftime")
                else str(raw_upd or "").strip()
            )
            existing_assignee = str(case.get("assignee") or "").strip()
            existing_status = str(case.get("status") or "OPEN").strip().upper()

            if existing_status == "ESCALATED" and not is_privileged:
                return jsonify({
                    "ok": False,
                    "error": "Akses ditolak: Kasus berstatus ESCALATED hanya dapat diubah oleh Admin atau Supervisor.",
                }), 403

            if expected_updated_at and db_updated_str and expected_updated_at != db_updated_str:
                return jsonify({
                    "ok": False,
                    "conflict": True,
                    "conflict_type": "stale_data",
                    "current_updated_at": db_updated_str,
                    "current_assignee": existing_assignee or "Unassigned",
                    "error": (
                        f"Konflik perubahan: Kasus ini baru saja diperbarui oleh "
                        f"{existing_assignee or 'pengguna lain'} pada {db_updated_str}. "
                        f"Data terbaru dimuat ulang agar perubahan tidak bertabrakan."
                    ),
                }), 409

            if (
                assign_to_current_user
                and actor_name
                and existing_assignee
                and existing_assignee.lower() not in {"", "unassigned", "none", "null"}
                and existing_assignee.lower() != actor_name.lower()
                and existing_status != "CLOSED"
                and not (is_privileged and (force_takeover or existing_status == "ESCALATED"))
            ):
                return jsonify({
                    "ok": False,
                    "conflict": True,
                    "conflict_type": "assignee_conflict",
                    "current_assignee": existing_assignee,
                    "can_takeover": is_privileged,
                    "error": (
                        f"Konflik penugasan: Kasus ini sedang ditangani oleh '{existing_assignee}'. "
                        f"Agar tidak bertabrakan, perubahan diblokir."
                    ),
                }), 409

            status = status or existing_status
            disposition = (
                str(payload.get("disposition", "")).strip()[:64] or None
                if "disposition" in payload else case.get("disposition")
            )
            if status == "CLOSED" and str(disposition or "").strip().lower() in {"", "pending investigation", "under review"}:
                return jsonify({
                    "ok": False,
                    "error": "Konflik status & disposisi: Kasus berstatus CLOSED wajib memilih disposisi akhir."
                }), 400
            if status == "OPEN" and str(disposition or "").strip() in {"SAR/STR Filed", "Confirmed Crime", "False Positive", "No Action"}:
                return jsonify({
                    "ok": False,
                    "error": "Konflik status & disposisi: Disposisi akhir tidak boleh berstatus OPEN."
                }), 400

            explicit_assignee_provided = "assignee" in payload
            if is_privileged and explicit_assignee_provided:
                raw_target_assignee = str(payload.get("assignee") or "").strip()[:128]
                assignee = raw_target_assignee if raw_target_assignee else "Unassigned"
            elif assign_to_current_user and actor_name:
                assignee = actor_name
            elif explicit_assignee_provided:
                req_assignee = str(payload.get("assignee") or "").strip()[:128]
                if (
                    req_assignee
                    and req_assignee.lower() not in {existing_assignee.lower(), actor_name.lower()}
                ):
                    return jsonify({
                        "ok": False,
                        "error": "Akses ditolak: Hanya Admin dan Supervisor yang dapat menugaskan ulang penyelidik.",
                    }), 403
                assignee = req_assignee or actor_name or case.get("assignee")
            else:
                assignee = case.get("assignee")

            linked_alerts_updated = 0
            should_sync_alerts = (
                (assign_to_current_user and actor_name)
                or (is_privileged and explicit_assignee_provided)
            )
            if should_sync_alerts:
                alert_ids = _collect_case_alert_ids(case)
                acct_id = str(case.get("account_id") or "").strip()
                where_parts = []
                where_params = []
                if alert_ids:
                    ph = ",".join(["%s"] * len(alert_ids))
                    where_parts.append(f"alert_id IN ({ph})")
                    where_params.extend(alert_ids)
                if acct_id:
                    where_parts.append("account_id = %s")
                    where_params.append(acct_id)

                if where_parts:
                    target_assignee_val = assignee or "Unassigned"
                    is_unassigned_target = target_assignee_val.lower() in {"", "unassigned", "none", "null"}
                    set_clauses = ["assignee = %s"]
                    set_params = ["Unassigned" if is_unassigned_target else target_assignee_val]

                    if is_unassigned_target:
                        set_clauses.append("user_id = NULL")
                    elif is_privileged and explicit_assignee_provided:
                        cur.execute(
                            "SELECT user_id FROM users WHERE LOWER(TRIM(name)) = LOWER(%s) LIMIT 1",
                            (target_assignee_val,),
                        )
                        matched_user = cur.fetchone()
                        if matched_user and matched_user.get("user_id"):
                            set_clauses.append("user_id = %s")
                            set_params.append(matched_user["user_id"])
                        else:
                            set_clauses.append("user_id = NULL")
                    elif actor_user_id:
                        set_clauses.append("user_id = %s")
                        set_params.append(actor_user_id)

                    synced_alert_status = _map_case_status_to_alert_status(status, disposition)
                    if synced_alert_status:
                        set_clauses.append("status = %s")
                        set_params.append(synced_alert_status)
                    elif is_unassigned_target and status == "OPEN":
                        set_clauses.append("status = 'OPEN'")

                    cur.execute(
                        f"UPDATE alerts SET {', '.join(set_clauses)} WHERE ({' OR '.join(where_parts)})",
                        set_params + where_params,
                    )
                    linked_alerts_updated = int(cur.rowcount or 0)

            notes = (
                str(payload.get("notes", "")).strip()[:20000] or None
                if "notes" in payload else case.get("notes")
            )

            if new_priority:
                if "priority" in case:
                    cur.execute("""
                        UPDATE investigations
                        SET status = %s, assignee = %s, disposition = %s, notes = %s, priority = %s, risk = %s
                        WHERE case_id = %s
                    """, (status, assignee or "Unassigned", disposition, notes, new_priority, new_priority, case_id))
                else:
                    cur.execute("""
                        UPDATE investigations
                        SET status = %s, assignee = %s, disposition = %s, notes = %s, risk = %s
                        WHERE case_id = %s
                    """, (status, assignee or "Unassigned", disposition, notes, new_priority, case_id))
            else:
                cur.execute("""
                    UPDATE investigations
                    SET status = %s, assignee = %s, disposition = %s, notes = %s
                    WHERE case_id = %s
                """, (status, assignee or "Unassigned", disposition, notes, case_id))

        record_audit_log(
            actor=actor_name or "unknown",
            event_type="CASE_UPDATED",
            target=case_id,
        )
        return jsonify({
            "ok": True,
            "case_id": case_id,
            "status": status,
            "assignee": assignee or "Unassigned",
            "linked_alerts_updated": linked_alerts_updated,
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memperbarui kasus: {exc}"}), 500


@dashboard_bp.post("/api/cases/<case_id>/release")
@require_roles("admin", "investigator", "supervisor")
def release_case(case_id):
    """Releases an active assigned case and linked alerts back to Unassigned."""
    payload = request.get_json(silent=True) or {}
    reason = str(payload.get("reason") or "").strip()
    expected_updated_at = str(payload.get("expected_updated_at") or "").strip()

    if len(reason) < 5:
        return jsonify({"ok": False, "error": "Alasan pelepasan kasus wajib diisi minimal 5 karakter."}), 400
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia."}), 503

    actor = get_current_user() or {}
    actor_name = str(actor.get("name") or actor.get("full_name") or actor.get("email") or actor.get("sub") or "").strip()
    actor_role = str(actor.get("role") or "").strip().lower()
    if not actor_name:
        return jsonify({"ok": False, "error": "Sesi login tidak ditemukan."}), 401

    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                SELECT *
                FROM investigations
                WHERE case_id = %s
                FOR UPDATE
                """,
                (case_id,),
            )
            case = cur.fetchone()
            if not case:
                return jsonify({"ok": False, "error": "Kasus tidak ditemukan."}), 404

            raw_upd = case.get("updated_at")
            db_updated_str = (
                raw_upd.strftime("%Y-%m-%d %H:%M:%S")
                if hasattr(raw_upd, "strftime")
                else str(raw_upd or "").strip()
            )
            existing_assignee = str(case.get("assignee") or "").strip()
            existing_status = str(case.get("status") or "OPEN").strip().upper()

            if existing_status == "ESCALATED" and actor_role not in {"admin", "supervisor"}:
                return jsonify({
                    "ok": False,
                    "error": "Akses ditolak: Kasus berstatus ESCALATED hanya dapat dilepas oleh Admin atau Supervisor.",
                }), 403

            if expected_updated_at and db_updated_str and expected_updated_at != db_updated_str:
                return jsonify({
                    "ok": False,
                    "conflict": True,
                    "conflict_type": "stale_data",
                    "error": f"Konflik pembaruan: Kasus baru saja diubah pada {db_updated_str}. Muat ulang sebelum melepas kasus.",
                }), 409

            if existing_status == "CLOSED":
                return jsonify({"ok": False, "error": "Kasus yang sudah CLOSED tidak dapat dilepas ke antrean."}), 400
            if not existing_assignee or existing_assignee.lower() in {"unassigned", "none", "null", ""}:
                return jsonify({"ok": False, "error": "Kasus ini sudah berstatus Unassigned."}), 400

            is_privileged = actor_role in {"admin", "supervisor"}
            if existing_assignee.lower() != actor_name.lower() and not is_privileged:
                return jsonify({
                    "ok": False,
                    "error": f"Akses ditolak: Hanya '{existing_assignee}' atau Supervisor/Admin yang dapat melepas kasus ini."
                }), 403

            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            release_log = f"[RELEASED {stamp} oleh {actor_name} (sebelumnya: {existing_assignee})]: {reason}"
            existing_notes = str(case.get("notes") or "").strip()
            combined_notes = (existing_notes + "\n" + release_log).strip() if existing_notes else release_log

            cur.execute("""
                UPDATE investigations
                SET assignee = 'Unassigned', status = 'OPEN', disposition = 'Pending Investigation', notes = %s
                WHERE case_id = %s
            """, (combined_notes[:20000], case_id))

            linked_alerts_released = 0
            alert_ids = _collect_case_alert_ids(case)
            acct_id = str(case.get("account_id") or "").strip()
            where_parts = []
            where_params = []
            if alert_ids:
                ph = ",".join(["%s"] * len(alert_ids))
                where_parts.append(f"alert_id IN ({ph})")
                where_params.extend(alert_ids)
            if acct_id:
                where_parts.append("account_id = %s")
                where_params.append(acct_id)

            if where_parts:
                cur.execute(
                    f"""
                    UPDATE alerts
                    SET assignee = 'Unassigned',
                        user_id = NULL,
                        status = CASE WHEN UPPER(status) = 'UNDER INVESTIGATION' THEN 'OPEN' ELSE status END
                    WHERE ({' OR '.join(where_parts)})
                    """,
                    where_params,
                )
                linked_alerts_released = int(cur.rowcount or 0)

        record_audit_log(
            actor=actor_name,
            event_type="CASE_RELEASED",
            target=case_id,
        )
        return jsonify({
            "ok": True,
            "case_id": case_id,
            "status": "OPEN",
            "assignee": "Unassigned",
            "linked_alerts_released": linked_alerts_released,
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal melepas kasus: {exc}"}), 500


@dashboard_bp.post("/api/alerts/<alert_id>/status")
@require_roles("admin", "analyst", "investigator", "supervisor")
def update_alert_status(alert_id):
    """Updates an alert status and optionally assigns it to an investigator."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Payload JSON tidak valid."}), 400
    status = str(payload.get("status", "")).strip().upper()
    allowed_statuses = {"OPEN", "UNDER INVESTIGATION", "ESCALATED", "CLOSED", "FALSE POSITIVE"}
    if status not in allowed_statuses:
        return jsonify({"ok": False, "error": "Status alert tidak valid."}), 400
    assignee = payload.get("assignee")
    assignee = str(assignee).strip()[:128] if assignee is not None else None
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia."}), 503

    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute("SELECT alert_id FROM alerts WHERE alert_id = %s", (alert_id,))
            if not cur.fetchone():
                return jsonify({"ok": False, "error": "Alert tidak ditemukan."}), 404
            if assignee is None:
                cur.execute("UPDATE alerts SET status = %s WHERE alert_id = %s", (status, alert_id))
            else:
                cur.execute(
                    "UPDATE alerts SET status = %s, assignee = %s WHERE alert_id = %s",
                    (status, assignee or "Unassigned", alert_id),
                )

        actor = get_current_user() or {}
        record_audit_log(
            actor=str(actor.get("name") or actor.get("sub") or "unknown"),
            event_type=f"ALERT_{status.replace(' ', '_')}",
            target=alert_id[:128],
            result=status[:64],
        )
        return jsonify({"ok": True, "alert_id": alert_id, "status": status})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memperbarui status alert: {exc}"}), 500


@dashboard_bp.get("/api/model-metrics")
def model_metrics():
    """Returns training evaluation metrics (F1, Precision, Recall, AUC)."""
    data = metrics_data()
    if not data:
        return jsonify({"ok": False, "error": "Metrik belum tersedia. Jalankan training."}), 503
    return jsonify({"ok": True, "metrics": data})


@dashboard_bp.get("/api/fraud-metrics")
def fraud_metrics():
    """Returns Fraud Isolation Forest training evaluation metrics."""
    data = fraud_metrics_data()
    if not data:
        return jsonify({"ok": False, "error": "Metrik Fraud belum tersedia. Jalankan training."}), 503
    return jsonify({"ok": True, "metrics": data})


def serialize_db_record(obj):
    """Recursively converts Decimal and datetime objects to JSON serializable formats."""
    if isinstance(obj, dict):
        return {k: serialize_db_record(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [serialize_db_record(x) for x in obj]
    elif isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, datetime):
        return obj.strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(obj, date):
        return obj.strftime("%Y-%m-%d")
    return obj


def _build_critical_accounts_payload(args, max_limit=500):
    """Shared critical accounts query builder for JSON API and CSV export."""
    upload_id = (args.get("upload_id") or "").strip()
    type_filter = (args.get("type") or "").strip().upper()
    priority_filter = (args.get("priority") or "CRITICAL").strip().upper()
    status_filter = (args.get("status") or "").strip().upper()
    analyst_filter = (args.get("analyst") or "").strip()
    search_query = (args.get("search") or "").strip().lower()

    if priority_filter not in {"ALL", "CRITICAL", "HIGH", "MEDIUM", "LOW"}:
        return {"ok": False, "error": "priority harus ALL, CRITICAL, HIGH, MEDIUM, atau LOW."}, 400

    try:
        page = max(0, int(args.get("page", 0)))
        limit = min(max_limit, max(1, int(args.get("limit", 25))))
    except (ValueError, TypeError):
        page = 0
        limit = 25

    offset = page * limit

    with get_db_cursor(commit=False) as cur:
            # 1. Fetch users mapping for investigator name resolution
            cur.execute("SELECT user_id, name FROM users")
            users_map = {u["user_id"]: u["name"] for u in cur.fetchall()}
            users_map_by_name = {name.lower(): name for name in users_map.values()}
            user_ids_by_name = {}
            for user_id, name in users_map.items():
                user_ids_by_name.setdefault(name.lower(), []).append(user_id)

            # 2. Build WHERE clauses
            where_clauses = ["1=1"]
            params = []

            if priority_filter != "ALL":
                where_clauses.append("UPPER(al.priority) = %s")
                params.append(priority_filter)

            if upload_id and upload_id != "ALL":
                where_clauses.append("al.upload_batch_id = %s")
                params.append(upload_id)

            # If search query given, match account_id or customer full_name
            if search_query:
                cur.execute("""
                    SELECT DISTINCT a.account_id 
                    FROM accounts a 
                    LEFT JOIN customers c ON a.customer_id = c.customer_id 
                    WHERE LOWER(a.account_id) LIKE %s OR LOWER(c.full_name) LIKE %s
                """, (f"%{search_query}%", f"%{search_query}%"))
                matched_accs = [r["account_id"] for r in cur.fetchall()]
                if matched_accs:
                    ph = ",".join(["%s"] * len(matched_accs))
                    where_clauses.append(f"(al.account_id IN ({ph}) OR LOWER(al.account_id) LIKE %s)")
                    params.extend(matched_accs)
                    params.append(f"%{search_query}%")
                else:
                    where_clauses.append("LOWER(al.account_id) LIKE %s")
                    params.append(f"%{search_query}%")

            # 3. Build HAVING clauses for aggregate filters (type, status, analyst)
            has_status_filter = bool(status_filter and status_filter != "ALL")
            has_analyst_filter = bool(analyst_filter and analyst_filter != "ALL" and analyst_filter.lower() != "anyone")
            needs_latest_grouping = has_status_filter or has_analyst_filter

            having_clauses = []
            if type_filter == "FRAUD":
                if needs_latest_grouping:
                    having_clauses.append("MAX(CASE WHEN UPPER(al.alert_type) = 'FRAUD' OR al.detection_type = 'FRAUD' THEN 1 ELSE 0 END) = 1")
                else:
                    having_clauses.append("MAX(CASE WHEN UPPER(al.alert_type) = 'FRAUD' THEN 1 ELSE 0 END) = 1")
            elif type_filter == "AML":
                if needs_latest_grouping:
                    having_clauses.append("MAX(CASE WHEN UPPER(al.alert_type) = 'AML' OR (al.detection_type = 'AML' OR (al.detection_type IS NULL AND UPPER(al.alert_type) != 'FRAUD')) THEN 1 ELSE 0 END) = 1")
                else:
                    having_clauses.append("MAX(CASE WHEN UPPER(al.alert_type) != 'FRAUD' THEN 1 ELSE 0 END) = 1")

            latest_status_expr = "(ARRAY_AGG(al.status ORDER BY al.created_at DESC, al.alert_id DESC))[1]"
            latest_assignee_expr = "(ARRAY_AGG(COALESCE(NULLIF(al.assignee, ''), 'Unassigned') ORDER BY al.created_at DESC, al.alert_id DESC))[1]"
            latest_user_id_expr = "(ARRAY_AGG(COALESCE(NULLIF(al.user_id, ''), 'NONE') ORDER BY al.created_at DESC, al.alert_id DESC))[1]"
            latest_batch_expr = "(ARRAY_AGG(COALESCE(NULLIF(al.upload_batch_id, ''), '') ORDER BY al.created_at DESC, al.alert_id DESC))[1]"

            if has_status_filter:
                having_clauses.append(f"UPPER({latest_status_expr}) = %s")
                params.append(status_filter)

            if has_analyst_filter:
                latest_assignee = f"LOWER({latest_assignee_expr})"
                latest_user_id = latest_user_id_expr
                normalized_analyst = analyst_filter.lower()
                if normalized_analyst == "unassigned":
                    analyst_clause = f"{latest_assignee} IN ('unassigned', 'none', 'null', '')"
                    known_user_ids = list(users_map)
                    if known_user_ids:
                        placeholders = ",".join(["%s"] * len(known_user_ids))
                        analyst_clause += f" AND {latest_user_id} NOT IN ({placeholders})"
                        params.extend(known_user_ids)
                    having_clauses.append(f"({analyst_clause})")
                else:
                    analyst_matches = [f"{latest_assignee} = %s"]
                    params.append(normalized_analyst)
                    mapped_user_ids = user_ids_by_name.get(normalized_analyst, [])
                    if mapped_user_ids:
                        placeholders = ",".join(["%s"] * len(mapped_user_ids))
                        analyst_matches.append(
                            f"({latest_assignee} IN ('unassigned', 'none', 'null', '') "
                            f"AND {latest_user_id} IN ({placeholders}))"
                        )
                        params.extend(mapped_user_ids)
                    having_clauses.append(f"({' OR '.join(analyst_matches)})")

            where_sql = " AND ".join(where_clauses)
            having_sql = ("HAVING " + " AND ".join(having_clauses)) if having_clauses else ""

            # 4. Count total matching accounts (use covering-index fast path when status/analyst filters are inactive)
            if needs_latest_grouping:
                count_status_expr = f", {latest_status_expr} AS status" if has_status_filter else ""
                count_sql = f"""
                    SELECT COUNT(*) AS total_accounts FROM (
                        SELECT al.account_id{count_status_expr}
                        FROM alerts al
                        WHERE {where_sql}
                        GROUP BY al.account_id
                        {having_sql}
                    ) sub
                """
            else:
                count_sql = f"""
                    SELECT COUNT(*) AS total_accounts FROM (
                        SELECT al.account_id
                        FROM alerts al
                        WHERE {where_sql}
                        GROUP BY al.account_id
                        {having_sql}
                    ) sub
                """
            cur.execute(count_sql, params)
            total_count = cur.fetchone()["total_accounts"]

            # 5. Query paginated accounts
            if needs_latest_grouping:
                query_sql = f"""
                    SELECT 
                        al.account_id,
                        CASE 
                            WHEN MAX(CASE WHEN UPPER(al.alert_type) = 'FRAUD' OR al.detection_type = 'FRAUD' THEN 1 ELSE 0 END) = 1 
                             AND MAX(CASE WHEN UPPER(al.alert_type) = 'AML' OR (al.detection_type = 'AML' OR (al.detection_type IS NULL AND UPPER(al.alert_type) != 'FRAUD')) THEN 1 ELSE 0 END) = 1 THEN 'FRAUD & AML'
                            WHEN MAX(CASE WHEN UPPER(al.alert_type) = 'FRAUD' OR al.detection_type = 'FRAUD' THEN 1 ELSE 0 END) = 1 THEN 'FRAUD'
                            ELSE 'AML'
                        END AS alert_type,
                        CASE MAX(CASE UPPER(al.priority)
                            WHEN 'CRITICAL' THEN 4
                            WHEN 'HIGH' THEN 3
                            WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1
                            ELSE 0
                        END)
                            WHEN 4 THEN 'CRITICAL'
                            WHEN 3 THEN 'HIGH'
                            WHEN 2 THEN 'MEDIUM'
                            WHEN 1 THEN 'LOW'
                            ELSE 'UNKNOWN'
                        END AS priority,
                        COUNT(DISTINCT al.alert_id) AS total_alerts,
                        COUNT(DISTINCT CASE WHEN UPPER(al.priority) = 'CRITICAL' THEN al.alert_id END) AS total_critical_alerts,
                        ROUND(MAX(al.risk_score), 1) AS highest_risk_score,
                        {latest_status_expr} AS status,
                        {latest_assignee_expr} AS raw_assignee,
                        {latest_user_id_expr} AS raw_user_id,
                        MAX(al.created_at) AS latest_created_at,
                        {latest_batch_expr} AS upload_batch_id
                    FROM alerts al
                    WHERE {where_sql}
                    GROUP BY al.account_id
                    {having_sql}
                    ORDER BY highest_risk_score DESC, total_alerts DESC, latest_created_at DESC
                    LIMIT %s OFFSET %s
                """
            else:
                query_sql = f"""
                    SELECT 
                        al.account_id,
                        CASE 
                            WHEN MAX(CASE WHEN UPPER(al.alert_type) = 'FRAUD' THEN 1 ELSE 0 END) = 1 
                             AND MAX(CASE WHEN UPPER(al.alert_type) != 'FRAUD' THEN 1 ELSE 0 END) = 1 THEN 'FRAUD & AML'
                            WHEN MAX(CASE WHEN UPPER(al.alert_type) = 'FRAUD' THEN 1 ELSE 0 END) = 1 THEN 'FRAUD'
                            ELSE 'AML'
                        END AS alert_type,
                        CASE MAX(CASE UPPER(al.priority)
                            WHEN 'CRITICAL' THEN 4
                            WHEN 'HIGH' THEN 3
                            WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1
                            ELSE 0
                        END)
                            WHEN 4 THEN 'CRITICAL'
                            WHEN 3 THEN 'HIGH'
                            WHEN 2 THEN 'MEDIUM'
                            WHEN 1 THEN 'LOW'
                            ELSE 'UNKNOWN'
                        END AS priority,
                        COUNT(*) AS total_alerts,
                        SUM(CASE WHEN UPPER(al.priority) = 'CRITICAL' THEN 1 ELSE 0 END) AS total_critical_alerts,
                        ROUND(MAX(al.risk_score), 1) AS highest_risk_score
                    FROM alerts al
                    WHERE {where_sql}
                    GROUP BY al.account_id
                    {having_sql}
                    ORDER BY highest_risk_score DESC, total_alerts DESC, al.account_id ASC
                    LIMIT %s OFFSET %s
                """
            page_params = list(params) + [limit, offset]
            cur.execute(query_sql, page_params)
            rows = cur.fetchall() or []

            # 6. Fetch customer names, latest alert metadata, and distinct transaction amounts for the page rows
            if rows:
                acc_ids = [r["account_id"] for r in rows]
                ph = ",".join(["%s"] * len(acc_ids))

                meta_map = {}
                if not needs_latest_grouping:
                    meta_clauses = [f"account_id IN ({ph})"]
                    meta_params = list(acc_ids)
                    if priority_filter != "ALL":
                        meta_clauses.append("UPPER(priority) = %s")
                        meta_params.append(priority_filter)
                    if upload_id and upload_id != "ALL":
                        meta_clauses.append("upload_batch_id = %s")
                        meta_params.append(upload_id)
                    meta_where = " AND ".join(meta_clauses)
                    cur.execute(f"""
                        SELECT
                            account_id,
                            (ARRAY_AGG(status ORDER BY created_at DESC, alert_id DESC))[1] AS status,
                            (ARRAY_AGG(COALESCE(NULLIF(assignee, ''), 'Unassigned') ORDER BY created_at DESC, alert_id DESC))[1] AS raw_assignee,
                            (ARRAY_AGG(COALESCE(NULLIF(user_id, ''), 'NONE') ORDER BY created_at DESC, alert_id DESC))[1] AS raw_user_id,
                            MAX(created_at) AS latest_created_at,
                            (ARRAY_AGG(COALESCE(NULLIF(upload_batch_id, ''), '') ORDER BY created_at DESC, alert_id DESC))[1] AS upload_batch_id
                        FROM alerts
                        WHERE {meta_where}
                        GROUP BY account_id
                    """, meta_params)
                    meta_map = {m_row["account_id"]: m_row for m_row in (cur.fetchall() or [])}

                # Customer names
                cur.execute(f"""
                    SELECT a.account_id, COALESCE(NULLIF(c.full_name, ''), NULLIF(c.customer_id, ''), NULLIF(a.customer_id, ''), '—') AS customer_name
                    FROM accounts a
                    LEFT JOIN customers c ON a.customer_id = c.customer_id
                    WHERE a.account_id IN ({ph})
                """, acc_ids)
                cust_map = {c_row["account_id"]: c_row["customer_name"] for c_row in cur.fetchall()}

                # Distinct transaction amounts (avoids duplicate counting)
                amt_priority_filter = "AND UPPER(priority) = %s" if priority_filter != "ALL" else ""
                amt_batch_filter = "AND upload_batch_id = %s" if (upload_id and upload_id != "ALL") else ""
                amt_params = list(acc_ids)
                if priority_filter != "ALL":
                    amt_params.append(priority_filter)
                if upload_id and upload_id != "ALL":
                    amt_params.append(upload_id)
                cur.execute(f"""
                    SELECT account_id, COALESCE(SUM(amount_idr), 0) AS total_amount
                    FROM (
                        SELECT DISTINCT account_id, transaction_id, amount_idr
                        FROM alerts
                        WHERE account_id IN ({ph})
                          {amt_priority_filter}
                          {amt_batch_filter}
                    ) dtx
                    GROUP BY account_id
                """, amt_params)
                amt_map = {a_row["account_id"]: float(a_row["total_amount"]) for a_row in cur.fetchall()}

                # Combine & resolve Analyst names
                for r in rows:
                    acc_id = r["account_id"]
                    meta = meta_map.get(acc_id)
                    if meta:
                        r["status"] = meta.get("status") or "OPEN"
                        r["raw_assignee"] = meta.get("raw_assignee") or "Unassigned"
                        r["raw_user_id"] = meta.get("raw_user_id") or "NONE"
                        r["latest_created_at"] = meta.get("latest_created_at")
                        r["upload_batch_id"] = meta.get("upload_batch_id") or ""

                    r["total_alerts"] = int(r.get("total_alerts") or 0)
                    r["total_critical_alerts"] = int(r.get("total_critical_alerts") or 0)
                    r["customer_name"] = cust_map.get(acc_id, "—")
                    r["total_amount_idr"] = amt_map.get(acc_id, 0.0)

                    # Analyst resolution
                    raw_asg = (r.get("raw_assignee") or "").strip()
                    raw_uid = (r.get("raw_user_id") or "").strip()
                    if raw_asg and raw_asg.lower() not in ("unassigned", "none", "null"):
                        r["analyst"] = users_map_by_name.get(raw_asg.lower(), raw_asg)
                    elif raw_uid and raw_uid in users_map:
                        r["analyst"] = users_map[raw_uid]
                    else:
                        r["analyst"] = "Unassigned"

                    if r.get("highest_risk_score") is not None:
                        r["highest_risk_score"] = float(r["highest_risk_score"])
                    if r.get("latest_created_at") and hasattr(r["latest_created_at"], "strftime"):
                        r["latest_created_at"] = r["latest_created_at"].strftime("%Y-%m-%d %H:%M:%S")

            total_pages = max(1, (total_count + limit - 1) // limit)
            return {
                "ok": True,
                "total_accounts": int(total_count),
                "page": page,
                "limit": limit,
                "page_size": limit,
                "total_pages": int(total_pages),
                "dataset_type": type_filter or "ALL",
                "effective_detection_type": type_filter or "ALL",
                "accounts": rows,
            }, 200


@dashboard_bp.get("/api/alerts/critical-accounts")
@dashboard_bp.get("/api/alerts/accounts")
def critical_accounts():
    """Aggregates accounts with alerts, optionally filtered by priority."""
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia"}), 503
    try:
        payload, status_code = _build_critical_accounts_payload(request.args, max_limit=500)
        return jsonify(payload), status_code
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memuat incoming alert accounts: {exc}"}), 500


@dashboard_bp.get("/api/alerts/critical-accounts/export")
def export_critical_accounts():
    """Exports Incoming Alert Records matching active filters as CSV."""
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia"}), 503
    try:
        export_args = dict(request.args)
        export_args["page"] = "0"
        export_args["limit"] = "5000"
        payload, status_code = _build_critical_accounts_payload(export_args, max_limit=5000)
        if status_code != 200 or not payload.get("ok"):
            return jsonify(payload), status_code

        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(["No", "Account ID", "Customer", "Alert Type", "Priority", "Total Alerts", "Highest Risk Score", "Total Transaction Amount", "Status", "Analyst"])
        for idx, a in enumerate(payload.get("accounts", []), 1):
            writer.writerow([
                idx,
                a.get("account_id", ""),
                a.get("customer_name", ""),
                a.get("alert_type", ""),
                a.get("priority", ""),
                a.get("total_alerts", 0),
                a.get("highest_risk_score", 0.0),
                a.get("total_amount_idr", 0.0),
                a.get("status", "OPEN"),
                a.get("analyst", "Unassigned"),
            ])
        det = (request.args.get("type") or request.args.get("dataset_type") or "ALL").strip().lower()
        return Response(
            buf.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename=FCIP_Incoming_Alerts_{det}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"},
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


_ID_MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def _parse_tx_datetime(val):
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.replace(tzinfo=None) if val.tzinfo else val
    try:
        parsed = pd.to_datetime(val, errors="coerce")
        if pd.isna(parsed):
            return None
        dt = parsed.to_pydatetime()
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except Exception:
        return None


def _build_adaptive_pattern_periods(cur, account_id: str, alerts_list: list, requested_granularity: str = "auto"):
    """Builds time-series IN/OUT flow buckets adapted to the account's actual transaction timespan."""
    req = (requested_granularity or "auto").strip().lower()
    if req not in {"auto", "hour", "day", "month"}:
        req = "auto"

    cur.execute("""
        SELECT transaction_id, value_datetime_utc, direction, amount_idr
        FROM transactions
        WHERE account_id = %s AND value_datetime_utc IS NOT NULL
        ORDER BY value_datetime_utc ASC
    """, (account_id,))
    raw_rows = cur.fetchall() or []

    parsed_rows = []
    for row in raw_rows:
        dt = _parse_tx_datetime(row.get("value_datetime_utc"))
        if dt is None:
            continue
        parsed_rows.append({
            "tx_id": str(row.get("transaction_id") or ""),
            "dt": dt,
            "direction": str(row.get("direction") or "OUT").strip().upper(),
            "amount": float(row.get("amount_idr") or 0.0),
        })

    if not parsed_rows:
        return [], {
            "granularity": "empty",
            "requested_granularity": req,
            "granularity_label": "Belum ada data waktu transaksi",
        }

    min_dt = parsed_rows[0]["dt"]
    max_dt = parsed_rows[-1]["dt"]
    span_seconds = max(0.0, (max_dt - min_dt).total_seconds())
    span_hours = span_seconds / 3600.0
    span_days = span_seconds / 86400.0
    distinct_days = len({r["dt"].date() for r in parsed_rows})

    if req == "auto":
        if span_hours <= 3.0 and span_seconds >= 60.0 and distinct_days == 1:
            effective = "minute"
        elif span_days <= 2.0 or distinct_days <= 2:
            effective = "hour"
        elif span_days <= 31.0 or distinct_days <= 31:
            effective = "day"
        else:
            effective = "month"
    elif req == "hour":
        effective = "minute" if (span_hours <= 3.0 and span_seconds >= 60.0 and distinct_days == 1) else "hour"
    else:
        effective = req

    alert_tx_ids = {str(a.get("transaction_id") or "") for a in alerts_list if a.get("transaction_id")}
    buckets = {}

    for r in parsed_rows:
        dt = r["dt"]
        if effective == "minute":
            slot_min = (dt.minute // 5) * 5
            b_dt = dt.replace(minute=slot_min, second=0, microsecond=0)
            key = b_dt.strftime("%Y-%m-%d %H:%M")
            label = b_dt.strftime("%H:%M")
            full_label = f"{b_dt.strftime('%d')} {_ID_MONTHS[b_dt.month]} {b_dt.year} {b_dt.strftime('%H:%M')}"
        elif effective == "hour":
            b_dt = dt.replace(minute=0, second=0, microsecond=0)
            key = b_dt.strftime("%Y-%m-%d %H:00")
            label = b_dt.strftime("%H:00") if distinct_days == 1 else f"{b_dt.strftime('%d/%m')} {b_dt.strftime('%H:00')}"
            full_label = f"{b_dt.strftime('%d')} {_ID_MONTHS[b_dt.month]} {b_dt.year} {b_dt.strftime('%H:00')}"
        elif effective == "day":
            b_dt = dt.replace(hour=0, minute=0, second=0, microsecond=0)
            key = b_dt.strftime("%Y-%m-%d")
            label = f"{b_dt.strftime('%d')} {_ID_MONTHS[b_dt.month]}"
            full_label = f"{b_dt.strftime('%d')} {_ID_MONTHS[b_dt.month]} {b_dt.year}"
        else:
            b_dt = dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            key = b_dt.strftime("%Y-%m")
            label = f"{_ID_MONTHS[b_dt.month]} {str(b_dt.year)[-2:]}"
            full_label = f"{_ID_MONTHS[b_dt.month]} {b_dt.year}"

        if key not in buckets:
            buckets[key] = {
                "period": label,
                "full_period": full_label,
                "in_amount": 0.0,
                "out_amount": 0.0,
                "normal_count": 0,
                "suspicious_count": 0,
                "tx_count": 0,
            }
        b = buckets[key]
        if r["direction"] == "IN":
            b["in_amount"] += r["amount"]
        else:
            b["out_amount"] += r["amount"]
        b["tx_count"] += 1
        if r["tx_id"] in alert_tx_ids:
            b["suspicious_count"] += 1
        else:
            b["normal_count"] += 1

    ordered = [buckets[k] for k in sorted(buckets.keys())]
    max_bars = 14 if effective in {"minute", "hour", "day"} else 12
    truncated = len(ordered) > max_bars
    if truncated:
        ordered = ordered[-max_bars:]

    for item in ordered:
        item["in_amount"] = round(item["in_amount"], 2)
        item["out_amount"] = round(item["out_amount"], 2)

    prefix = "Otomatis · " if req == "auto" else "Manual · "
    date_ref = f"{min_dt.strftime('%d')} {_ID_MONTHS[min_dt.month]} {min_dt.year}"
    if effective == "minute":
        g_label = f"{prefix}Per 5 Menit ({date_ref})"
    elif effective == "hour":
        g_label = f"{prefix}Per Jam ({len(ordered)} slot)" + (f" · {date_ref}" if distinct_days == 1 else "")
    elif effective == "day":
        g_label = f"{prefix}Per Tanggal ({len(ordered)} hari" + (" terakhir)" if truncated else ")")
    else:
        g_label = f"{prefix}Per Bulan ({len(ordered)} bulan" + (" terakhir)" if truncated else ")")

    return ordered, {
        "granularity": effective,
        "requested_granularity": req,
        "granularity_label": g_label,
    }


@dashboard_bp.get("/api/accounts/<account_id>/detail")
def api_account_detail(account_id):
    """Returns detailed profile, alerts, patterns, and transactions for an account."""
    if not MYSQL_AVAILABLE:
        return jsonify({"ok": False, "error": "Database MySQL tidak tersedia"}), 503
    try:
        type_filter = (request.args.get("type") or "").strip().upper()
        upload_id = (request.args.get("upload_id") or "").strip()
        granularity = (request.args.get("granularity") or "auto").strip().lower()

        with get_db_cursor(commit=False) as cur:
            cur.execute("""
                SELECT 
                    a.account_id, a.customer_id, a.account_type, a.owner_type, a.currency, a.status,
                    a.balance_snapshot, a.opened_date, a.last_transaction_datetime,
                    c.full_name AS customer_name, c.kyc_status, c.kyc_completeness_score,
                    c.nationality, c.occupation, c.income_band,
                    c.customer_status AS customer_risk
                FROM accounts a
                LEFT JOIN customers c ON a.customer_id = c.customer_id
                WHERE a.account_id = %s
            """, (account_id,))
            acct = cur.fetchone()

            if not acct:
                cur.execute("SELECT entity_id FROM transactions WHERE account_id = %s LIMIT 1", (account_id,))
                t_row = cur.fetchone()
                cust_id = (
                    t_row["entity_id"]
                    if t_row and t_row.get("entity_id")
                    else f"CUST-{account_id[-4:]}"
                )
                acct = {
                    "account_id": account_id,
                    "customer_id": cust_id,
                    "customer_name": f"Nasabah {account_id}",
                    "account_type": "Tabungan Bisnis (Digital Wallet)",
                    "currency": "IDR",
                    "status": "Active",
                    "balance_snapshot": 150000000.00,
                    "opened_date": "2024-01-15",
                    "customer_risk": "MEDIUM"
                }

            alert_where = ["account_id = %s"]
            alert_params = [account_id]
            if type_filter == "FRAUD":
                alert_where.append("(alert_type = 'FRAUD' OR detection_type = 'FRAUD')")
            elif type_filter == "AML":
                alert_where.append("(alert_type != 'FRAUD' AND (detection_type IS NULL OR detection_type != 'FRAUD'))")
            if upload_id and upload_id.upper() != "ALL":
                alert_where.append("upload_batch_id = %s")
                alert_params.append(upload_id)

            cur.execute(f"""
                SELECT 
                    alert_id, transaction_id, alert_type, detection_type, priority, risk_score, risk_level,
                    prediction, synthetic_pattern, amount_idr, status, assignee, sla,
                    reason, created_at, upload_batch_id
                FROM alerts
                WHERE {" AND ".join(alert_where)}
                ORDER BY risk_score DESC, created_at DESC
            """, alert_params)
            alerts_list = cur.fetchall() or []

            corr_where = ["account_id = %s"]
            corr_params = [account_id]
            if upload_id and upload_id.upper() != "ALL":
                corr_where.append("upload_batch_id = %s")
                corr_params.append(upload_id)
            cur.execute(f"""
                SELECT
                    alert_id, transaction_id, alert_type, detection_type, priority, risk_score,
                    synthetic_pattern, amount_idr, reason, created_at
                FROM alerts
                WHERE {" AND ".join(corr_where)}
                ORDER BY risk_score DESC, created_at DESC
            """, corr_params)
            all_corr_alerts = cur.fetchall() or []

            def _summarize_pipeline(rows):
                if not rows:
                    return {
                        "total_alerts": 0,
                        "highest_risk_score": 0.0,
                        "priority": "NONE",
                        "total_amount_idr": 0.0,
                        "patterns": [],
                        "latest_reason": "",
                    }
                tx_amts = {}
                pats = []
                seen_pats = set()
                prio_rank = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
                best_prio = "LOW"
                best_rank = 0
                max_s = 0.0
                for row in rows:
                    s = float(row.get("risk_score") or 0.0)
                    if s <= 1.0:
                        s *= 100.0
                    if s > max_s:
                        max_s = s
                    p = str(row.get("priority") or "MEDIUM").upper()
                    pr = prio_rank.get(p, 1)
                    if pr > best_rank:
                        best_rank = pr
                        best_prio = p
                    tid = row.get("transaction_id")
                    amt = float(row.get("amount_idr") or 0.0)
                    if tid:
                        tx_amts[tid] = max(tx_amts.get(tid, 0.0), amt)
                    pat = str(row.get("synthetic_pattern") or "").strip()
                    if pat and pat not in seen_pats:
                        seen_pats.add(pat)
                        pats.append(pat)
                return {
                    "total_alerts": len(rows),
                    "highest_risk_score": round(max_s, 1),
                    "priority": best_prio,
                    "total_amount_idr": round(sum(tx_amts.values()), 2),
                    "patterns": pats[:5],
                    "latest_reason": str(rows[0].get("reason") or ""),
                }

            fraud_corr_rows = [
                r for r in all_corr_alerts
                if str(r.get("alert_type") or "").upper() == "FRAUD" or str(r.get("detection_type") or "").upper() == "FRAUD"
            ]
            aml_corr_rows = [
                r for r in all_corr_alerts
                if str(r.get("alert_type") or "").upper() != "FRAUD" and str(r.get("detection_type") or "").upper() != "FRAUD"
            ]
            fraud_tx_ids = {r.get("transaction_id") for r in fraud_corr_rows if r.get("transaction_id")}
            aml_tx_ids = {r.get("transaction_id") for r in aml_corr_rows if r.get("transaction_id")}
            cross_pipeline = {
                "active_context": type_filter if type_filter in ("FRAUD", "AML") else "ALL",
                "has_fraud": len(fraud_corr_rows) > 0,
                "has_aml": len(aml_corr_rows) > 0,
                "has_cross_pipeline": len(fraud_corr_rows) > 0 and len(aml_corr_rows) > 0,
                "correlated_tx_count": len(fraud_tx_ids & aml_tx_ids),
                "fraud": _summarize_pipeline(fraud_corr_rows),
                "aml": _summarize_pipeline(aml_corr_rows),
            }

            tx_where = ["t.account_id = %s"]
            tx_params = [account_id]
            if upload_id and upload_id.upper() != "ALL":
                tx_where.append("t.batch_id = %s")
                tx_params.append(upload_id)

            if type_filter == "AML":
                pred_expr = "COALESCE(ap.prediction, 'NORMAL')"
                score_expr = "COALESCE(ap.risk_score, 0) * 100"
            elif type_filter == "FRAUD":
                pred_expr = "COALESCE(fp.prediction, 'NORMAL')"
                score_expr = "COALESCE(fp.risk_score, 0) * 100"
            else:
                pred_expr = "CASE WHEN fp.prediction = 'SUSPICIOUS' OR ap.prediction = 'SUSPICIOUS' THEN 'SUSPICIOUS' ELSE COALESCE(fp.prediction, ap.prediction, 'NORMAL') END"
                score_expr = "GREATEST(COALESCE(fp.risk_score, 0), COALESCE(ap.risk_score, 0)) * 100"

            cur.execute(f"""
                SELECT 
                    t.transaction_id, t.direction, t.amount_idr, t.currency_original,
                    t.channel, t.transaction_type, t.value_datetime_utc, t.status_from_source,
                    t.synthetic_pattern, t.scenario_label,
                    {pred_expr} AS prediction,
                    {score_expr} AS risk_score,
                    COALESCE(fp.prediction, 'NORMAL') AS fraud_prediction,
                    COALESCE(fp.risk_score, 0) * 100 AS fraud_risk_score,
                    COALESCE(ap.prediction, 'NORMAL') AS aml_prediction,
                    COALESCE(ap.risk_score, 0) * 100 AS aml_risk_score
                FROM transactions t
                LEFT JOIN fraud_predictions fp ON t.transaction_id = fp.transaction_id
                LEFT JOIN aml_predictions ap ON t.transaction_id = ap.transaction_id
                WHERE {" AND ".join(tx_where)}
                ORDER BY t.value_datetime_utc DESC
                LIMIT 50
            """, tx_params)
            tx_list = cur.fetchall() or []

            cur.execute("""
                SELECT 
                    COUNT(*) AS total_tx,
                    COALESCE(SUM(amount_idr), 0) AS total_amount,
                    COALESCE(SUM(CASE WHEN direction = 'IN' THEN amount_idr ELSE 0 END), 0) AS total_in_amount,
                    COALESCE(SUM(CASE WHEN direction = 'OUT' THEN amount_idr ELSE 0 END), 0) AS total_out_amount,
                    COALESCE(SUM(CASE WHEN direction = 'IN' THEN 1 ELSE 0 END), 0) AS in_count,
                    COALESCE(SUM(CASE WHEN direction = 'OUT' THEN 1 ELSE 0 END), 0) AS out_count
                FROM transactions
                WHERE account_id = %s
            """, (account_id,))
            tx_agg = cur.fetchone() or {}

            total_susp_amt = sum(float(a.get("amount_idr") or 0) for a in alerts_list)
            max_risk = max([float(a.get("risk_score") or 0) for a in alerts_list] + [0.0])
            risk_level = "CRITICAL" if max_risk >= 80 else "HIGH" if max_risk >= 60 else "MEDIUM" if max_risk >= 50 else "LOW"

            channels = {}
            for t in tx_list:
                ch = t.get("channel") or "ONLINE"
                channels[ch] = channels.get(ch, 0) + 1

            periods, pattern_meta = _build_adaptive_pattern_periods(cur, account_id, alerts_list, granularity)

            recommendations = []
            if max_risk >= 80:
                recommendations.append({
                    "type": "CRITICAL",
                    "title": "Verifikasi Identitas Ulang (EDD) & Pemblokiran Transaksi Keluar",
                    "action": "Lakukan Enhanced Due Diligence (EDD), bekukan transaksi keluar sementara, dan persiapkan berkas STR/SAR ke PPATK.",
                    "warning": "Terdeteksi anomali volume tinggi atau pola structuring/smurfing mendekati batas threshold regulasi."
                })
            elif max_risk >= 50:
                recommendations.append({
                    "type": "WARNING",
                    "title": "Pengawasan Berkala & Konfirmasi Transaksi",
                    "action": "Hubungi nasabah untuk klarifikasi sumber dana dan tujuan transfer tidak lazim.",
                    "warning": "Transaksi menunjukkan pola frekuensi cepat atau anomali perangkat yang memerlukan konfirmasi."
                })
            else:
                recommendations.append({
                    "type": "NORMAL",
                    "title": "Pemantauan Rutin (Standard Monitoring)",
                    "action": "Pertahankan pemantauan berkala tanpa perlu intervensi operasional langsung.",
                    "warning": "Aktivitas transaksi masih dalam batas volatilitas wajar profil risiko nasabah."
                })

            risk_management = {
                "risk_score": max_risk,
                "risk_level": risk_level,
                "risk_drivers": [
                    "Skor anomali model ML terdeteksi signifikan",
                    "Perbedaan nominal transaksi dibanding riwayat historis",
                    f"Aktivitas channel {list(channels.keys())[0] if channels else 'DIGITAL'} berfrekuensi tinggi"
                ],
                "handling_status": "Under Review" if max_risk >= 50 else "Monitored" if max_risk >= 30 else "Normal",
                "priority": "P1 - Critical" if max_risk >= 80 else "P2 - High" if max_risk >= 60 else "P3 - Medium",
                "next_action": "Eskalasi ke Supervisor Investigasi" if max_risk >= 70 else "Lengkapi Checklist Analisis Kasus"
            }

            for a in alerts_list:
                if a.get("created_at") and hasattr(a["created_at"], "strftime"):
                    a["created_at"] = a["created_at"].strftime("%Y-%m-%d %H:%M:%S")
                if "amount_idr" in a and a["amount_idr"] is not None:
                    a["amount_idr"] = float(a["amount_idr"])
                if "risk_score" in a and a["risk_score"] is not None:
                    a["risk_score"] = float(a["risk_score"])

            for t in tx_list:
                if t.get("value_datetime_utc") and hasattr(t["value_datetime_utc"], "strftime"):
                    t["value_datetime_utc"] = t["value_datetime_utc"].strftime("%Y-%m-%d %H:%M:%S")
                if "amount_idr" in t and t["amount_idr"] is not None:
                    t["amount_idr"] = float(t["amount_idr"])

            cur.execute("""
                SELECT *
                FROM investigations
                WHERE account_id = %s
                ORDER BY created_at DESC, updated_at DESC
            """, (account_id,))
            existing_cases = [_normalize_case_record(ec) for ec in (cur.fetchall() or [])]
            active_case = None
            for ec in existing_cases:
                if not active_case and str(ec.get("status") or "").upper() not in ("CLOSED", "REJECTED"):
                    active_case = ec

            return jsonify(serialize_db_record({
                "ok": True,
                "account": {
                    "account_id": acct.get("account_id"),
                    "customer_id": acct.get("customer_id"),
                    "customer_name": acct.get("customer_name") or f"Nasabah {acct.get('account_id')}",
                    "account_type": acct.get("account_type") or "Tabungan Bisnis (Digital Wallet)",
                    "owner_type": acct.get("owner_type") or "individu",
                    "currency": acct.get("currency") or "IDR",
                    "status": acct.get("status") or "Active",
                    "balance_snapshot": float(acct.get("balance_snapshot") or 0),
                    "opened_date": str(acct.get("opened_date") or "—"),
                    "kyc_status": acct.get("kyc_status") or "VERIFIED",
                    "kyc_completeness_score": float(acct.get("kyc_completeness_score") or 0) if acct.get("kyc_completeness_score") is not None else None,
                    "nationality": acct.get("nationality") or "ID",
                    "occupation": acct.get("occupation") or "—",
                    "income_band": acct.get("income_band") or "—",
                    "customer_risk": acct.get("customer_risk") or "ACTIVE",
                    "total_transactions": int(tx_agg.get("total_tx") or len(tx_list)),
                    "total_alerts": len(alerts_list),
                    "total_amount": float(tx_agg.get("total_amount") or 0),
                    "total_suspicious_amount": total_susp_amt,
                    "risk_level": risk_level,
                    "risk_score": max_risk
                },
                "cross_pipeline": cross_pipeline,
                "existing_cases": existing_cases,
                "active_case": active_case,
                "pattern_analysis": {
                    "periods": periods,
                    "granularity": pattern_meta["granularity"],
                    "requested_granularity": pattern_meta["requested_granularity"],
                    "granularity_label": pattern_meta["granularity_label"],
                    "channels": channels,
                    "in_count": int(tx_agg.get("in_count") or 0),
                    "out_count": int(tx_agg.get("out_count") or 0),
                    "total_in_amount": float(tx_agg.get("total_in_amount") or 0),
                    "total_out_amount": float(tx_agg.get("total_out_amount") or 0),
                    "normal_count": max(0, int(tx_agg.get("total_tx") or len(tx_list)) - len(alerts_list)),
                    "suspicious_count": len(alerts_list)
                },
                "recommendations": recommendations,
                "risk_management": risk_management,
                "related_transactions": tx_list[:50],
                "alerts": alerts_list,
            }))
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memuat detail akun: {exc}"}), 500

