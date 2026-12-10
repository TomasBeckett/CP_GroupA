from __future__ import annotations
import os
import shutil
from pathlib import Path

# Base Paths
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

# Frontend & Assets Paths
FRONTEND_DIR = PROJECT_ROOT / "Frontend" if (PROJECT_ROOT / "Frontend").exists() else PROJECT_ROOT / "frontend"
ASSETS_DIR = (
    PROJECT_ROOT / "Assets"
    if (PROJECT_ROOT / "Assets").exists()
    else (PROJECT_ROOT / "assets" if (PROJECT_ROOT / "assets").exists() else FRONTEND_DIR / "assets")
)
PAGES_DIR = FRONTEND_DIR / "pages"

# Database & Dataset Paths
DATABASE_DIR = PROJECT_ROOT / "database"
DATASET_DIR = DATABASE_DIR / "dataset"
CUSTOMER_DIR = DATASET_DIR / "customer"
DEVICE_DIR = DATASET_DIR / "device"
ACCOUNT_DIR = DATASET_DIR / "account"
TRANSACTION_DIR = DATASET_DIR / "transaction"
AML_DIR = DATASET_DIR / "aml"
FRAUD_DIR = DATASET_DIR / "fraud"

# Dynamic Staging Uploads
STAGING_DIR = TRANSACTION_DIR / "staging_uploads"
if not STAGING_DIR.exists() and (PROJECT_ROOT / "data" / "staging_uploads").exists():
    STAGING_DIR = PROJECT_ROOT / "data" / "staging_uploads"
REGISTRY_PATH = STAGING_DIR / "dataset_registry.json"

# Models Directory
MODELS_DIR = BACKEND_DIR / "models"
AML_MODELS_DIR = MODELS_DIR / "aml"
FRAUD_MODELS_DIR = MODELS_DIR / "fraud"

# Fraud Model Paths (V3 Random Forest with legacy fallbacks)
FRAUD_PRIMARY_MODEL_PATH = FRAUD_MODELS_DIR / "fcip_fraud_isolation_forest_pipeline_v3.joblib"
FRAUD_FALLBACK_MODEL_PATH = FRAUD_MODELS_DIR / "fcip_fraud_isolation_forest_pipeline.joblib"
FRAUD_ALT_MODEL_PATH = AML_MODELS_DIR / "fcip_fraud_isolation_forest_pipeline.joblib"
FRAUD_LEGACY_MODEL_PATH = PROJECT_ROOT / "models" / "fcip_fraud_isolation_forest_pipeline.joblib"
if FRAUD_PRIMARY_MODEL_PATH.exists():
    FRAUD_MODEL_PATH = FRAUD_PRIMARY_MODEL_PATH
elif FRAUD_FALLBACK_MODEL_PATH.exists():
    FRAUD_MODEL_PATH = FRAUD_FALLBACK_MODEL_PATH
elif FRAUD_ALT_MODEL_PATH.exists():
    FRAUD_MODEL_PATH = FRAUD_ALT_MODEL_PATH
elif FRAUD_LEGACY_MODEL_PATH.exists():
    FRAUD_MODEL_PATH = FRAUD_LEGACY_MODEL_PATH
else:
    FRAUD_MODEL_PATH = FRAUD_PRIMARY_MODEL_PATH

FRAUD_METRICS_PATH = FRAUD_MODELS_DIR / "fcip_fraud_metrics_v3.json"
if not FRAUD_METRICS_PATH.exists():
    FRAUD_METRICS_PATH = FRAUD_MODELS_DIR / "fcip_fraud_metrics.json"
if not FRAUD_METRICS_PATH.exists():
    FRAUD_METRICS_PATH = AML_MODELS_DIR / "fcip_fraud_metrics.json"
if not FRAUD_METRICS_PATH.exists():
    FRAUD_METRICS_PATH = PROJECT_ROOT / "models" / "fcip_fraud_metrics.json"

# Active AML Model & Scored Transactions Paths (with fallbacks)
PRIMARY_MODEL_PATH = AML_MODELS_DIR / "fcip_aml_random_forest_pipeline_v3.joblib"
PRIMARY_MODEL_FALLBACK_PATH = AML_MODELS_DIR / "fcip_aml_random_forest_pipeline.joblib"
SECONDARY_MODEL_PATH = AML_MODELS_DIR / "aml_random_forest_pipeline.joblib"
LEGACY_MODEL_PATH = PROJECT_ROOT / "models" / "fcip_aml_random_forest_pipeline.joblib"

if PRIMARY_MODEL_PATH.exists():
    MODEL_PATH = PRIMARY_MODEL_PATH
elif PRIMARY_MODEL_FALLBACK_PATH.exists():
    MODEL_PATH = PRIMARY_MODEL_FALLBACK_PATH
elif SECONDARY_MODEL_PATH.exists():
    MODEL_PATH = SECONDARY_MODEL_PATH
elif LEGACY_MODEL_PATH.exists():
    MODEL_PATH = LEGACY_MODEL_PATH
else:
    MODEL_PATH = PRIMARY_MODEL_PATH

METRICS_PATH = AML_MODELS_DIR / "fcip_model_metrics_v3.json"
if not METRICS_PATH.exists():
    METRICS_PATH = AML_MODELS_DIR / "fcip_model_metrics.json"
if not METRICS_PATH.exists():
    METRICS_PATH = AML_MODELS_DIR / "AML_RANDOM_FOREST_METRICS.json"
if not METRICS_PATH.exists():
    METRICS_PATH = PROJECT_ROOT / "models" / "fcip_model_metrics.json"

SCORED_PATH = TRANSACTION_DIR / "fcip_scored_transactions.csv"
if not SCORED_PATH.exists():
    SCORED_PATH = PROJECT_ROOT / "data" / "fcip_scored_transactions.csv"

# Vercel Serverless Functions mount PROJECT_ROOT read-only; redirect writable files to /tmp
if os.getenv("VERCEL"):
    _BUNDLED_REGISTRY_PATH = REGISTRY_PATH
    _BUNDLED_SCORED_PATH = SCORED_PATH
    _TMP_ROOT = Path("/tmp/fcip")
    STAGING_DIR = _TMP_ROOT / "staging_uploads"
    REGISTRY_PATH = STAGING_DIR / "dataset_registry.json"
    SCORED_PATH = _TMP_ROOT / "fcip_scored_transactions.csv"
    try:
        STAGING_DIR.mkdir(parents=True, exist_ok=True)
        if not REGISTRY_PATH.exists() and _BUNDLED_REGISTRY_PATH.exists():
            shutil.copy2(_BUNDLED_REGISTRY_PATH, REGISTRY_PATH)
        if not SCORED_PATH.exists() and _BUNDLED_SCORED_PATH.exists():
            shutil.copy2(_BUNDLED_SCORED_PATH, SCORED_PATH)
    except OSError:
        pass

# Dataset file locations
TX_FILE = TRANSACTION_DIR / "FCIP_Transaction_350000_FK_FIXED.csv"
ACCOUNT_FILE = ACCOUNT_DIR / "FCIP_E04_Account_Wallet_FINAL_15000.csv"
CUSTOMER_FILE = CUSTOMER_DIR / "customer_10000_fcip_synthetic.csv"
DEVICE_FILE = DEVICE_DIR / "FCIP_Device_10000_FINAL.csv"
MERCHANT_FILE = CUSTOMER_DIR / "merchant_2000_fcip_synthetic.csv"

def resolve_dataset_path(filename: str) -> Path | None:
    """Finds a dataset file across category folders with fallback to legacy data dir."""
    search_dirs = [
        TRANSACTION_DIR,
        CUSTOMER_DIR,
        DEVICE_DIR,
        ACCOUNT_DIR,
        AML_DIR,
        FRAUD_DIR,
        STAGING_DIR,
        PROJECT_ROOT / "data",
        PROJECT_ROOT / "data" / "staging_uploads"
    ]
    for d in search_dirs:
        p = d / filename
        if p.exists():
            return p
    return None
