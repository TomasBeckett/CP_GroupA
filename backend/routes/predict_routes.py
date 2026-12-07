"""Real-Time Prediction Routes.

Handles scoring requests for single transaction records against the
FCIP Random Forest inference pipeline.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request
from backend.services.auth_service import require_roles
from backend.services.ml_service import predict_transaction, predict_fraud_transaction

predict_bp = Blueprint("predict_bp", __name__)

PREDICTION_ROLES = ("admin", "supervisor", "investigator", "analyst", "auditor")


@predict_bp.post("/api/predict")
@require_roles(*PREDICTION_ROLES)
def predict_one():
    """Scores a single transaction against the FCIP AML Random Forest pipeline."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Body harus objek JSON"}), 400

    result, status_code = predict_transaction(payload)
    return jsonify(result), status_code


@predict_bp.post("/api/predict/fraud")
@require_roles(*PREDICTION_ROLES)
def predict_one_fraud():
    """Scores a single transaction against the FCIP Fraud Isolation Forest pipeline."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Body harus objek JSON"}), 400

    result, status_code = predict_fraud_transaction(payload)
    return jsonify(result), status_code
