"""FCIP AML Random Forest Training Pipeline.

Trains a regularized, anti-overfitting Supervised Random Forest Classifier
on relational transaction features for AML compliance and typology detection.
Run via: python -m backend.aml.train
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import warnings

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import joblib
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)

from backend.aml.random_forest import FEATURES
from backend.config.paths import AML_MODELS_DIR, PROJECT_ROOT as CONFIG_ROOT
from backend.services.model_training import (
    chronological_split,
    make_random_forest_pipeline,
    select_f1_threshold,
)
from backend.services.training_data import load_and_enrich_data

DEFAULT_DATASET_NAME = "FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv"
DEFAULT_ARTIFACT_SUFFIX = "_v3"


def make_pipeline():
    """Create the shared regularized Random Forest pipeline."""
    return make_random_forest_pipeline()


def train_aml_model(
    max_rows: int | None = 100000,
    dataset_name: str | None = DEFAULT_DATASET_NAME,
    artifact_suffix: str = DEFAULT_ARTIFACT_SUFFIX,
):
    """Train the AML Random Forest model and persist artifacts to backend/models/aml/."""
    t_start = time.time()
    AML_MODELS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("MEMULAI PELATIHAN MODEL AML RANDOM FOREST (SUPERVISED REGULARIZED)")
    print("=" * 70)

    df = load_and_enrich_data(max_rows=max_rows, dataset_name=dataset_name)
    print(f"Total baris dimuat: {len(df):,}")
    dataset_source = str(df.attrs.get("dataset_source", "unknown"))
    print(f"Sumber data: {dataset_source}")

    labelled = df[df["scenario_label"].astype(str).str.upper().isin(["NORMAL", "SUSPICIOUS"])].copy()
    labelled["target"] = (labelled["scenario_label"].astype(str).str.upper() == "SUSPICIOUS").astype(int)
    labelled = labelled.sort_values(["_tx_time", "transaction_id"], kind="mergesort").reset_index(drop=True)

    train, validation, test = chronological_split(labelled)
    print(f"Train baris: {len(train):,} ({str(train['_tx_time'].min())} s/d {str(train['_tx_time'].max())})")
    print(f"Validation baris: {len(validation):,} ({str(validation['_tx_time'].min())} s/d {str(validation['_tx_time'].max())})")
    print(f"Test baris:  {len(test):,} ({str(test['_tx_time'].min())} s/d {str(test['_tx_time'].max())})")
    print(f"Distribusi label train: NORMAL={int((train['target']==0).sum())}, SUSPICIOUS={int((train['target']==1).sum())}")
    print(f"Distribusi label validation: NORMAL={int((validation['target']==0).sum())}, SUSPICIOUS={int((validation['target']==1).sum())}")
    print(f"Distribusi label test:  NORMAL={int((test['target']==0).sum())}, SUSPICIOUS={int((test['target']==1).sum())}")

    X_train, y_train = train[FEATURES], train["target"]
    X_validation, y_validation = validation[FEATURES], validation["target"]
    X_test, y_test = test[FEATURES], test["target"]

    print("\nMelatih Pipeline Random Forest...")
    t_fit = time.time()
    model = make_pipeline()
    model.fit(X_train, y_train)
    print(f"Pelatihan selesai dalam {time.time() - t_fit:.2f} detik.")

    prob_validation = model.predict_proba(X_validation)[:, 1]
    threshold = select_f1_threshold(y_validation, prob_validation)
    model.decision_threshold_ = threshold

    prob_train = model.predict_proba(X_train)[:, 1]
    pred_train = (prob_train >= threshold).astype(int)
    auc_train = float(roc_auc_score(y_train, prob_train))
    f1_train = float(f1_score(y_train, pred_train, zero_division=0))

    prob_test = model.predict_proba(X_test)[:, 1]
    pred_test = (prob_test >= threshold).astype(int)
    auc_test = float(roc_auc_score(y_test, prob_test))
    pr_auc_test = float(average_precision_score(y_test, prob_test))
    f1_test = float(f1_score(y_test, pred_test, zero_division=0))
    validation_pred = (prob_validation >= threshold).astype(int)
    validation_f1 = float(f1_score(y_validation, validation_pred, zero_division=0))

    cm = confusion_matrix(y_test, pred_test, labels=[0, 1])
    report = classification_report(
        y_test, pred_test, labels=[0, 1], target_names=["NORMAL", "SUSPICIOUS"], output_dict=True, zero_division=0
    )

    overfitting_gap = abs(auc_train - auc_test)
    print("\nHASIL EVALUASI AML RANDOM FOREST:")
    print(f"- Threshold terpilih dari validation: {threshold:.4f} (validation F1: {validation_f1:.4f})")
    print(f"- Train ROC-AUC: {auc_train:.4f} | Test ROC-AUC: {auc_test:.4f} (Gap: {overfitting_gap:.4f})")
    print(f"- Precision NORMAL: {report['NORMAL']['precision']:.4f} | Recall NORMAL: {report['NORMAL']['recall']:.4f}")
    print(f"- Precision SUSPICIOUS: {report['SUSPICIOUS']['precision']:.4f} | Recall SUSPICIOUS: {report['SUSPICIOUS']['recall']:.4f}")

    metrics = {
        "model_name": "FCIP_AML_RandomForest",
        "algorithm": "RandomForestClassifier",
        "parameters": {
            "n_estimators": 150,
            "max_depth": 10,
            "min_samples_split": 10,
            "min_samples_leaf": 4,
            "class_weight": "balanced",
            "random_state": 42,
        },
        "feature_count": len(FEATURES),
        "dataset_source": dataset_source,
        "artifact_suffix": artifact_suffix,
        "split_method": "Chronological 70% train / 15% validation / 15% test",
        "train_rows": len(train),
        "validation_rows": len(validation),
        "test_rows": len(test),
        "decision_threshold": round(threshold, 6),
        "validation_f1_suspicious": round(validation_f1, 4),
        "train_roc_auc": round(auc_train, 4),
        "train_f1": round(f1_train, 4),
        "test_roc_auc": round(auc_test, 4),
        "test_pr_auc": round(pr_auc_test, 4),
        "test_f1_suspicious": round(f1_test, 4),
        "overfitting_generalization_gap": round(overfitting_gap, 4),
        "precision_normal": round(report["NORMAL"]["precision"], 4),
        "recall_normal": round(report["NORMAL"]["recall"], 4),
        "f1_normal": round(report["NORMAL"]["f1-score"], 4),
        "precision_suspicious": round(report["SUSPICIOUS"]["precision"], 4),
        "recall_suspicious": round(report["SUSPICIOUS"]["recall"], 4),
        "f1_suspicious": round(report["SUSPICIOUS"]["f1-score"], 4),
        "confusion_matrix": cm.tolist(),
        "classification_report": report,
    }

    p_primary = AML_MODELS_DIR / f"fcip_aml_random_forest_pipeline{artifact_suffix}.joblib"
    joblib.dump(model, p_primary)
    print(f"\nModel tersimpan di:\n- {p_primary}")

    m_primary = AML_MODELS_DIR / f"fcip_model_metrics{artifact_suffix}.json"
    m_json = json.dumps(metrics, indent=2)
    m_primary.write_text(m_json, encoding="utf-8")
    (AML_MODELS_DIR / f"AML_RANDOM_FOREST_METRICS{artifact_suffix.upper()}.json").write_text(
        m_json, encoding="utf-8"
    )
    print(f"\nMetrik tersimpan di:\n- {m_primary}")

    data_note = (
        "Dataset sintetis; metrik test hanya mengukur konsistensi terhadap pola "
        "yang dibangun dan bukan bukti performa pada transaksi dunia nyata."
        if "SYNTHETIC" in dataset_source.upper()
        else "Metrik test tidak menggantikan pemantauan performa pada data produksi."
    )
    report_version = artifact_suffix.strip("_").upper() or "V1 BASELINE"
    report_md = f"""# Laporan Evaluasi Model AML (Random Forest)
Versi: **{report_version}**

## 1. Ringkasan Eksekutif
Model AML (*Anti-Money Laundering*) menggunakan **Supervised Random Forest Classifier**. Data dibagi secara kronologis; threshold dipilih pada validation set dan hasil final dilaporkan pada test set yang tidak digunakan saat pemilihan threshold.

**Sumber dataset:** `{dataset_source}`

**Catatan:** {data_note}

## 2. Spesifikasi Model & Hyperparameter
- **Algoritma:** `sklearn.ensemble.RandomForestClassifier`
- **Fitur Input:** 46 Fitur Relasional (20 Fitur Numerik & 26 Fitur Kategorikal)
- **Estimators:** 150 trees
- **Max Depth:** 10
- **Min Samples Leaf:** 4
- **Min Samples Split:** 10
- **Class Weight:** `balanced`
- **Pemisahan Data:** 70% *Train* / 15% *Validation* / 15% *Test*
- **Threshold keputusan:** {threshold:.4f} (dipilih dari validation untuk memaksimalkan F1 SUSPICIOUS)

## 3. Evaluasi Validation dan Generalisasi
| Metrik Evaluasi | Data Latih (Train) | Data Uji (Test) | Selisih (Gap) | Status Generalisasi |
|---|---:|---:|---:|:---:|
| **ROC-AUC** | **{auc_train:.4f}** | **{auc_test:.4f}** | **{overfitting_gap:.4f}** | - |
| **F1-Score (SUSPICIOUS)** | **{f1_train:.4f}** | **{f1_test:.4f}** | **{abs(f1_train - f1_test):.4f}** | - |

F1 SUSPICIOUS pada validation set: **{validation_f1:.4f}**.

## 4. Evaluasi Kinerja per Kelas (Held-out Test)
| Kelas Transaksi | Precision | Recall | F1-Score | Support (Baris Uji) |
|---|---:|---:|---:|---:|
| **NORMAL** | **{report['NORMAL']['precision']:.4f}** | **{report['NORMAL']['recall']:.4f}** | **{report['NORMAL']['f1-score']:.4f}** | {int(report['NORMAL']['support']):,} |
| **SUSPICIOUS** | **{report['SUSPICIOUS']['precision']:.4f}** | **{report['SUSPICIOUS']['recall']:.4f}** | **{report['SUSPICIOUS']['f1-score']:.4f}** | {int(report['SUSPICIOUS']['support']):,} |
| **Akurasi Global** | - | - | **{report['accuracy']:.4f}** | {len(test):,} |

## 5. Confusion Matrix (Held-out Test)
| Aktual / Prediksi | Prediksi NORMAL | Prediksi SUSPICIOUS |
|---|---:|---:|
| **Aktual NORMAL** | {cm[0][0]:,} | {cm[0][1]:,} |
| **Aktual SUSPICIOUS** | {cm[1][0]:,} | {cm[1][1]:,} |
"""
    report_name = f"AML_RANDOM_FOREST_REPORT{artifact_suffix.upper()}.md"
    report_path = CONFIG_ROOT / "docs" / "documentation" / report_name
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_md, encoding="utf-8")
    print(f"Laporan evaluasi tersimpan di:\n- {report_path}")
    print(f"\nSeluruh proses selesai dalam {time.time() - t_start:.2f} detik.")
    return metrics


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=FutureWarning)
    parser = argparse.ArgumentParser(description="Train AML Random Forest model")
    parser.add_argument("--dataset", dest="dataset_name", default=DEFAULT_DATASET_NAME)
    parser.add_argument("--artifact-suffix", default=DEFAULT_ARTIFACT_SUFFIX)
    args = parser.parse_args()
    train_aml_model(
        dataset_name=args.dataset_name,
        artifact_suffix=args.artifact_suffix,
    )
