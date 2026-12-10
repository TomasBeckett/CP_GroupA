"""FCIP Machine Learning Service.

Manages model loading, in-memory caching of scored datasets,
prediction endpoints, and metrics retrieval.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
import joblib
import numpy as np
import pandas as pd

from backend.aml.random_forest import FEATURES, NUMERIC, compute_risk_level
from backend.config.paths import (
    PRIMARY_MODEL_PATH,
    PRIMARY_MODEL_FALLBACK_PATH,
    SECONDARY_MODEL_PATH,
    LEGACY_MODEL_PATH,
    METRICS_PATH,
    SCORED_PATH,
    FRAUD_MODEL_PATH,
    FRAUD_METRICS_PATH,
)

_MODEL = None
_MODEL_LOAD_ERROR: Optional[str] = None
_AML_MODEL = None
_AML_LOAD_ERROR: Optional[str] = None
_FRAUD_MODEL = None
_FRAUD_LOAD_ERROR: Optional[str] = None

_CACHED_SCORED_DF: Optional[pd.DataFrame] = None
_CACHED_MTIME: float = 0.0


def get_models() -> Tuple[Any, Optional[str], Any, Optional[str]]:
    """Loads and returns the FCIP Random Forest and secondary AML models."""
    global _MODEL, _MODEL_LOAD_ERROR, _AML_MODEL, _AML_LOAD_ERROR

    if _MODEL is None and _MODEL_LOAD_ERROR is None:
        model_file = None
        for cand in [
            PRIMARY_MODEL_PATH,
            PRIMARY_MODEL_FALLBACK_PATH,
            LEGACY_MODEL_PATH,
        ]:
            if cand.exists():
                model_file = cand
                break
        if model_file:
            try:
                _MODEL = joblib.load(model_file)
            except Exception as exc:
                _MODEL_LOAD_ERROR = f"{type(exc).__name__}: {exc}"
        else:
            _MODEL_LOAD_ERROR = "Model file not found"

    if _AML_MODEL is None and _AML_LOAD_ERROR is None:
        aml_cand = next(
            (p for p in (SECONDARY_MODEL_PATH, PRIMARY_MODEL_PATH, LEGACY_MODEL_PATH) if p.exists()),
            PRIMARY_MODEL_PATH,
        )
        if aml_cand.exists():
            try:
                _AML_MODEL = joblib.load(aml_cand)
            except Exception as exc:
                _AML_LOAD_ERROR = f"{type(exc).__name__}: {exc}"
        else:
            _AML_LOAD_ERROR = "AML secondary model not found"

    return _MODEL, _MODEL_LOAD_ERROR, _AML_MODEL, _AML_LOAD_ERROR


def get_model():
    """Convenience accessor for primary model."""
    m, err, _, _ = get_models()
    return m, err


def get_fraud_model() -> Tuple[Any, Optional[str]]:
    """Loads and returns the fraud classification model."""
    global _FRAUD_MODEL, _FRAUD_LOAD_ERROR
    if _FRAUD_MODEL is None and _FRAUD_LOAD_ERROR is None:
        if FRAUD_MODEL_PATH.exists():
            try:
                _FRAUD_MODEL = joblib.load(FRAUD_MODEL_PATH)
            except Exception as exc:
                _FRAUD_LOAD_ERROR = f"{type(exc).__name__}: {exc}"
        else:
            _FRAUD_LOAD_ERROR = "Fraud classification model not found"
    return _FRAUD_MODEL, _FRAUD_LOAD_ERROR


def metrics_data() -> Dict[str, Any]:
    """Retrieve saved model training metrics."""
    if not METRICS_PATH.exists():
        return {}
    try:
        return json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def fraud_metrics_data() -> Dict[str, Any]:
    """Retrieve saved fraud model training metrics."""
    if not FRAUD_METRICS_PATH.exists():
        return {}
    try:
        return json.loads(FRAUD_METRICS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_scored(force_reload: bool = False) -> pd.DataFrame:
    """Load and cache the pre-scored transactions dataset."""
    global _CACHED_SCORED_DF, _CACHED_MTIME
    if not SCORED_PATH.exists():
        raise FileNotFoundError("Skor belum tersedia. File scored transactions tidak ditemukan.")

    try:
        current_mtime = SCORED_PATH.stat().st_mtime
    except OSError:
        current_mtime = 0.0

    if not force_reload and _CACHED_SCORED_DF is not None and _CACHED_MTIME == current_mtime:
        return _CACHED_SCORED_DF

    df = pd.read_csv(SCORED_PATH, low_memory=False)
    for col in ["risk_score", "risk_percent", "amount_idr"]:
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    _CACHED_SCORED_DF = df
    _CACHED_MTIME = current_mtime
    return _CACHED_SCORED_DF


def _score_single_transaction(
    payload: Dict[str, Any],
    model: Any,
    default_model_name: str,
    failure_label: str,
) -> Tuple[Dict[str, Any], int]:
    """Validate a single JSON transaction payload and score it with the given model."""
    if not isinstance(payload, dict):
        return {"ok": False, "error": "Body harus objek JSON"}, 400

    raw_tx = payload.get("transaction", payload)
    if not isinstance(raw_tx, dict):
        return {"ok": False, "error": "Transaction harus objek JSON"}, 400

    transaction = dict(raw_tx)
    threshold_input = payload.get("threshold")
    if threshold_input is None:
        threshold_input = getattr(model, "decision_threshold_", 0.5)

    try:
        threshold = float(threshold_input)
        if not 0 <= threshold <= 1:
            raise ValueError
    except (TypeError, ValueError):
        return {"ok": False, "error": "threshold harus 0-1"}, 400

    # Auto-convert amount_idr to log_amount_idr if user passes monetary value
    if "amount_idr" in transaction:
        try:
            amt = float(transaction.pop("amount_idr"))
            if "log_amount_idr" not in transaction:
                transaction["log_amount_idr"] = np.log1p(max(0.0, amt))
        except (ValueError, TypeError):
            pass

    unknown = sorted(set(transaction) - set(FEATURES))
    if unknown:
        return {"ok": False, "error": "Fitur tidak dikenal", "unknown_features": unknown}, 400

    row: Dict[str, Any] = {}
    features_provided = 0
    boolean_categoricals = {"device_is_emulator_flag", "device_is_rooted_flag"}
    for feature in FEATURES:
        value = transaction.get(feature)
        if feature in NUMERIC and value not in (None, ""):
            try:
                val_float = float(value)
                if not np.isfinite(val_float):
                    raise ValueError
                value = val_float
            except (TypeError, ValueError):
                return {"ok": False, "error": f"{feature} harus angka atau null"}, 400
        elif value == "":
            value = np.nan
        elif feature in boolean_categoricals and value is not None:
            if isinstance(value, bool):
                pass
            elif isinstance(value, (int, float)) and value in (0, 1):
                value = bool(value)
            elif isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
                value = value.strip().lower() in ("true", "1")
        elif feature not in NUMERIC and value is not None and not isinstance(value, str):
            value = str(value)

        if value is not None and not (isinstance(value, float) and np.isnan(value)):
            features_provided += 1
            row[feature] = value
        else:
            row[feature] = np.nan

    try:
        df_row = pd.DataFrame([row], columns=FEATURES)
        if hasattr(model, "predict_risk_scores"):
            score = float(model.predict_risk_scores(df_row)[0])
        else:
            classes = list(model.classes_)
            idx = classes.index(1) if 1 in classes else classes.index(np.int64(1))
            score = float(model.predict_proba(df_row)[0][idx])
    except Exception as exc:
        return {"ok": False, "error": failure_label, "details": str(exc)}, 500

    return {
        "ok": True,
        "model": getattr(model, "model_name", default_model_name),
        "prediction": "SUSPICIOUS" if score >= threshold else "NORMAL",
        "risk_score": round(score, 6),
        "risk_percent": round(score * 100, 2),
        "risk_level": compute_risk_level(score),
        "threshold": round(threshold, 6),
        "features_provided": features_provided,
        "features_missing": len(FEATURES) - features_provided,
    }, 200


def predict_transaction(payload: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
    """Scores a single transaction against the AML Random Forest model."""
    model, load_error = get_model()
    if model is None:
        return {"ok": False, "error": load_error or "Model belum tersedia"}, 503
    return _score_single_transaction(
        payload=payload,
        model=model,
        default_model_name="FCIP_AML_RandomForest",
        failure_label="Prediksi gagal",
    )


def predict_fraud_transaction(payload: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
    """Scores a single transaction against the trained Fraud classification model."""
    model, load_error = get_fraud_model()
    if model is None:
        return {"ok": False, "error": load_error or "Model Fraud belum tersedia"}, 503
    return _score_single_transaction(
        payload=payload,
        model=model,
        default_model_name="FraudRandomForest",
        failure_label="Prediksi fraud gagal",
    )
