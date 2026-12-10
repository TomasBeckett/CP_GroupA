"""FCIP Fraud Random Forest Training Pipeline.

Trains a supervised classifier on relational transaction features and known
NORMAL/SUSPICIOUS labels. Run via: python -m backend.fraud.train
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import warnings

import pandas as pd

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

from backend.config.paths import FRAUD_MODELS_DIR, PROJECT_ROOT as CONFIG_ROOT
from backend.fraud.isolation_forest import FRAUD_FEATURES
from backend.services.model_training import (
    chronological_split,
    make_random_forest_pipeline,
    select_f1_threshold,
)
from backend.services.training_data import load_and_enrich_data

DEFAULT_DATASET_NAME = "FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv"
DEFAULT_ARTIFACT_SUFFIX = "_v3"


def fraud_target_column(df: pd.DataFrame) -> str:
    """Prefer a fraud-specific label when the source provides one."""
    return "fraud_label" if "fraud_label" in df.columns else "scenario_label"


def train_fraud_model(
    max_rows: int | None = 100000,
    dataset_name: str | None = DEFAULT_DATASET_NAME,
    artifact_suffix: str = DEFAULT_ARTIFACT_SUFFIX,
):
    """Train and persist the supervised Fraud Random Forest model."""
    t_start = time.time()
    FRAUD_MODELS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("MEMULAI PELATIHAN MODEL FRAUD RANDOM FOREST (SUPERVISED)")
    print("=" * 70)

    df = load_and_enrich_data(max_rows=max_rows, dataset_name=dataset_name)
    print(f"Total baris dimuat: {len(df):,}")
    dataset_source = str(df.attrs.get("dataset_source", "unknown"))
    print(f"Sumber data: {dataset_source}")
    print(f"Rentang waktu: {df['_tx_time'].min()} s/d {df['_tx_time'].max()}")

    target_column = fraud_target_column(df)
    labelled = df[
        df[target_column].astype(str).str.upper().isin(["NORMAL", "SUSPICIOUS"])
    ].copy()
    labelled["target"] = (
        labelled[target_column].astype(str).str.upper() == "SUSPICIOUS"
    ).astype(int)
    labelled = labelled.sort_values(
        ["_tx_time", "transaction_id"], kind="mergesort"
    ).reset_index(drop=True)
    if labelled.empty:
        raise ValueError("Tidak ada transaksi dengan label NORMAL atau SUSPICIOUS")

    train_df, validation_df, test_df = chronological_split(labelled)
    for split_name, split_df in [
        ("Train", train_df),
        ("Validation", validation_df),
        ("Test", test_df),
    ]:
        counts = split_df["target"].value_counts()
        if set(counts.index) != {0, 1}:
            raise ValueError(
                f"{split_name} harus memiliki label NORMAL dan SUSPICIOUS; "
                f"distribusi ditemukan: {counts.to_dict()}"
            )
        print(
            f"{split_name} rows: {len(split_df):,}; "
            f"NORMAL={int(counts.get(0, 0)):,}, "
            f"SUSPICIOUS={int(counts.get(1, 0)):,}; "
            f"periode {split_df['_tx_time'].min()} s/d {split_df['_tx_time'].max()}"
        )

    print("\nMelatih supervised Random Forest...")
    model = make_random_forest_pipeline()
    t_fit = time.time()
    model.fit(train_df[FRAUD_FEATURES], train_df["target"])
    print(f"Pelatihan selesai dalam {time.time() - t_fit:.2f} detik.")

    validation_scores = model.predict_proba(validation_df[FRAUD_FEATURES])[:, 1]
    threshold = select_f1_threshold(validation_df["target"], validation_scores)
    model.decision_threshold_ = threshold

    train_scores = model.predict_proba(train_df[FRAUD_FEATURES])[:, 1]
    train_preds = (train_scores >= threshold).astype(int)
    train_auc = float(roc_auc_score(train_df["target"], train_scores))
    train_f1 = float(f1_score(train_df["target"], train_preds, zero_division=0))

    validation_preds = (validation_scores >= threshold).astype(int)
    validation_f1 = float(
        f1_score(validation_df["target"], validation_preds, zero_division=0)
    )

    test_scores = model.predict_proba(test_df[FRAUD_FEATURES])[:, 1]
    test_preds = (test_scores >= threshold).astype(int)
    test_auc = float(roc_auc_score(test_df["target"], test_scores))
    test_pr_auc = float(average_precision_score(test_df["target"], test_scores))
    test_f1 = float(f1_score(test_df["target"], test_preds, zero_division=0))

    cm = confusion_matrix(test_df["target"], test_preds, labels=[0, 1])
    report = classification_report(
        test_df["target"],
        test_preds,
        labels=[0, 1],
        target_names=["NORMAL", "SUSPICIOUS"],
        output_dict=True,
        zero_division=0,
    )

    print("\nHASIL EVALUASI FRAUD RANDOM FOREST:")
    print(
        f"- Threshold validation: {threshold:.4f} "
        f"(validation F1 SUSPICIOUS: {validation_f1:.4f})"
    )
    print(f"- Test ROC-AUC: {test_auc:.4f} | Test PR-AUC: {test_pr_auc:.4f}")
    print(
        f"- SUSPICIOUS precision: {report['SUSPICIOUS']['precision']:.4f} | "
        f"recall: {report['SUSPICIOUS']['recall']:.4f} | "
        f"F1: {report['SUSPICIOUS']['f1-score']:.4f}"
    )
    print(f"- Test accuracy: {report['accuracy']:.4f}")
    print("- Confusion matrix (baris aktual [NORMAL, SUSPICIOUS]):")
    print(cm)

    pattern_breakdown = {}
    if "synthetic_pattern" in test_df.columns:
        pattern_frame = test_df[["synthetic_pattern"]].copy()
        pattern_frame["_risk_score"] = test_scores
        pattern_frame["_pred"] = test_preds
        for pattern, group in pattern_frame.groupby("synthetic_pattern", dropna=False):
            total = len(group)
            pattern_breakdown[str(pattern)] = {
                "total": total,
                "detected_suspicious": int(group["_pred"].sum()),
                "detection_rate": round(float(group["_pred"].mean()), 4),
                "avg_risk_percent": round(
                    float(group["_risk_score"].mean() * 100), 2
                ),
            }

    metrics = {
        "model_name": "FraudRandomForest",
        "algorithm": "RandomForestClassifier (Supervised)",
        "dataset_source": dataset_source,
        "target_label_column": target_column,
        "artifact_suffix": artifact_suffix,
        "feature_count": len(FRAUD_FEATURES),
        "split_method": "Chronological 70% train / 15% validation / 15% test",
        "train_rows": len(train_df),
        "validation_rows": len(validation_df),
        "test_rows": len(test_df),
        "train_period_start": str(train_df["_tx_time"].min()),
        "train_period_end": str(train_df["_tx_time"].max()),
        "validation_period_start": str(validation_df["_tx_time"].min()),
        "validation_period_end": str(validation_df["_tx_time"].max()),
        "test_period_start": str(test_df["_tx_time"].min()),
        "test_period_end": str(test_df["_tx_time"].max()),
        "decision_threshold": round(threshold, 6),
        "validation_f1_suspicious": round(validation_f1, 4),
        "train_roc_auc": round(train_auc, 4),
        "train_f1_suspicious": round(train_f1, 4),
        "test_roc_auc": round(test_auc, 4),
        "test_pr_auc": round(test_pr_auc, 4),
        "test_f1_suspicious": round(test_f1, 4),
        "precision_suspicious": round(report["SUSPICIOUS"]["precision"], 4),
        "recall_suspicious": round(report["SUSPICIOUS"]["recall"], 4),
        "f1_suspicious": round(report["SUSPICIOUS"]["f1-score"], 4),
        "precision_normal": round(report["NORMAL"]["precision"], 4),
        "recall_normal": round(report["NORMAL"]["recall"], 4),
        "f1_normal": round(report["NORMAL"]["f1-score"], 4),
        "confusion_matrix": cm.tolist(),
        "classification_report": report,
        "pattern_detection_rates": pattern_breakdown,
    }

    model_path = FRAUD_MODELS_DIR / (
        f"fcip_fraud_isolation_forest_pipeline{artifact_suffix}.joblib"
    )
    joblib.dump(model, model_path)
    print(f"\nModel tersimpan di:\n- {model_path}")

    metrics_path = FRAUD_MODELS_DIR / f"fcip_fraud_metrics{artifact_suffix}.json"
    metrics_json = json.dumps(metrics, indent=2)
    metrics_path.write_text(metrics_json, encoding="utf-8")
    print(f"\nMetrik tersimpan di:\n- {metrics_path}")

    data_note = (
        "Dataset sintetis; metrik test hanya mengukur konsistensi terhadap pola "
        "yang dibangun dan bukan bukti performa pada transaksi dunia nyata."
        if "SYNTHETIC" in dataset_source.upper()
        else "Metrik test tidak menggantikan pemantauan performa pada data produksi."
    )
    label_assumption = (
        "Label Fraud v3 disimulasikan dari transaksi rapid fund movement dan "
        "sebagian grup burst pada perangkat rooted; ini bukan label hasil investigasi."
        if "REALISTIC_V3" in dataset_source.upper()
        else ""
    )
    if label_assumption:
        metrics["synthetic_label_assumption"] = label_assumption
        metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    report_version = artifact_suffix.strip("_").upper() or "V1 BASELINE"
    report_md = f"""# Laporan Evaluasi Model Fraud Detection (Supervised Random Forest)
Versi: **{report_version}**

## Ringkasan
Model fraud menggunakan **Supervised Random Forest Classifier** dengan label
`NORMAL` dan `SUSPICIOUS`. Split dilakukan kronologis untuk menguji generalisasi
ke transaksi yang lebih baru; threshold dipilih hanya menggunakan validation set.

**Sumber dataset:** `{dataset_source}`

**Catatan:** {data_note}
**Kolom label:** `{target_column}`
{f"**Asumsi label sintetis:** {label_assumption}" if label_assumption else ""}

## Pembagian Data
- Train: {len(train_df):,} baris (70%)
- Validation: {len(validation_df):,} baris (15%)
- Test: {len(test_df):,} baris (15%)
- Threshold dari validation (F1 terbaik): **{threshold:.4f}**

## Hasil Test (threshold validation)
| Metrik | Nilai |
|---|---:|
| ROC-AUC | **{test_auc:.4f}** |
| Average Precision (PR-AUC) | **{test_pr_auc:.4f}** |
| Precision SUSPICIOUS | **{report['SUSPICIOUS']['precision']:.4f}** |
| Recall SUSPICIOUS | **{report['SUSPICIOUS']['recall']:.4f}** |
| F1 SUSPICIOUS | **{report['SUSPICIOUS']['f1-score']:.4f}** |
| F1 SUSPICIOUS validation | **{validation_f1:.4f}** |

## Confusion Matrix Test
Baris: aktual [NORMAL, SUSPICIOUS]; kolom: prediksi [NORMAL, SUSPICIOUS].

| Aktual / Prediksi | NORMAL | SUSPICIOUS |
|---|---:|---:|
| NORMAL | {cm[0][0]:,} | {cm[0][1]:,} |
| SUSPICIOUS | {cm[1][0]:,} | {cm[1][1]:,} |
"""
    report_name = f"FRAUD_ISOLATION_FOREST_REPORT{artifact_suffix.upper()}.md"
    report_path = CONFIG_ROOT / "docs" / "documentation" / report_name
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_md, encoding="utf-8")
    print(f"Laporan evaluasi tersimpan di:\n- {report_path}")
    print(f"\nSeluruh proses selesai dalam {time.time() - t_start:.2f} detik.")
    return metrics


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=FutureWarning)
    parser = argparse.ArgumentParser(description="Train Fraud Random Forest model")
    parser.add_argument("--dataset", dest="dataset_name", default=DEFAULT_DATASET_NAME)
    parser.add_argument("--artifact-suffix", default=DEFAULT_ARTIFACT_SUFFIX)
    args = parser.parse_args()
    train_fraud_model(
        dataset_name=args.dataset_name,
        artifact_suffix=args.artifact_suffix,
    )
