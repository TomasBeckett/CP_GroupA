"""FCIP Fraud Isolation Forest Training Pipeline.

Trains an unsupervised Isolation Forest on relational transaction features
to detect transactional fraud, velocity spikes, and device/account anomalies.
Run via: python -m backend.fraud.train
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import warnings

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import joblib
from sklearn.metrics import average_precision_score, classification_report, confusion_matrix, roc_auc_score

from backend.config.paths import FRAUD_MODELS_DIR, PROJECT_ROOT as CONFIG_ROOT
from backend.fraud.isolation_forest import FRAUD_FEATURES, FraudIsolationForest
from backend.services.training_data import (
    SYNTHETIC_TRAINING_FILE,
    get_training_transaction_path,
    load_and_enrich_data,
)


def train_fraud_model(max_rows: int | None = 100000):
    """Train the Fraud Isolation Forest model and persist artifacts to backend/models/fraud/."""
    t_start = time.time()
    FRAUD_MODELS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("MEMULAI PELATIHAN MODEL FRAUD ISOLATION FOREST (UNSUPERVISED)")
    print("=" * 70)

    dataset_path = get_training_transaction_path()
    dataset_source = dataset_path.relative_to(CONFIG_ROOT).as_posix()
    dataset_is_synthetic = dataset_path.name == SYNTHETIC_TRAINING_FILE
    df = load_and_enrich_data(max_rows=max_rows)
    print(f"Total baris dimuat: {len(df):,}")
    print(f"Rentang waktu: {df['_tx_time'].min()} s/d {df['_tx_time'].max()}")

    df = df.sort_values(["_tx_time", "transaction_id"], kind="mergesort").reset_index(drop=True)
    split_idx = int(len(df) * 0.8)
    train_df = df.iloc[:split_idx].copy()
    test_df = df.iloc[split_idx:].copy()

    print(f"Train rows (early period): {len(train_df):,}")
    print(f"Test rows (latest period): {len(test_df):,}")

    print("\nMelatih FraudIsolationForest pada fitur relasional...")
    model = FraudIsolationForest(
        n_estimators=200,
        contamination=0.05,
        max_samples="auto",
        random_state=42,
        n_jobs=-1,
        calibration_slope=12.0,
    )
    t_fit = time.time()
    model.fit(train_df[FRAUD_FEATURES])
    print(f"Pelatihan selesai dalam {time.time() - t_fit:.2f} detik.")

    print("\nEvaluasi performa deteksi anomali pada periode uji (held-out test)...")
    test_scores = model.predict_risk_scores(test_df[FRAUD_FEATURES])
    test_preds = (test_scores >= 0.50).astype(int)

    test_target = (test_df["scenario_label"].astype(str).str.upper() == "SUSPICIOUS").astype(int)
    auc = float(roc_auc_score(test_target, test_scores))
    pr_auc = float(average_precision_score(test_target, test_scores))

    cm = confusion_matrix(test_target, test_preds, labels=[0, 1])
    false_positive_rate = float(cm[0, 1] / cm[0].sum()) if cm[0].sum() else 0.0
    report = classification_report(
        test_target, test_preds, target_names=["NORMAL", "SUSPICIOUS"], output_dict=True, zero_division=0
    )

    pattern_breakdown = {}
    if "synthetic_pattern" in test_df.columns:
        test_df["_risk_score"] = test_scores
        test_df["_pred"] = test_preds
        for pattern, group in test_df.groupby("synthetic_pattern"):
            detected = int((group["_pred"] == 1).sum())
            total = len(group)
            rate = float(detected / total) if total > 0 else 0.0
            avg_risk = float(group["_risk_score"].mean())
            pattern_breakdown[str(pattern)] = {
                "total": total,
                "detected_anomalies": detected,
                "detection_rate": round(rate, 4),
                "avg_risk_percent": round(avg_risk * 100, 2),
            }

    metrics = {
        "model_name": "FraudIsolationForest",
        "algorithm": "IsolationForest (Unsupervised Anomaly Detection)",
        "dataset_source": dataset_source,
        "dataset_is_synthetic": dataset_is_synthetic,
        "train_suspicious_labels": int(
            (train_df["scenario_label"].astype(str).str.upper() == "SUSPICIOUS").sum()
        ),
        "test_suspicious_labels": int(test_target.sum()),
        "feature_count": len(FRAUD_FEATURES),
        "train_rows": len(train_df),
        "test_rows": len(test_df),
        "test_period_start": str(test_df["_tx_time"].min()),
        "test_period_end": str(test_df["_tx_time"].max()),
        "contamination_parameter": 0.05,
        "roc_auc_benchmark": round(auc, 4),
        "pr_auc_benchmark": round(pr_auc, 4),
        "precision_suspicious": round(report["SUSPICIOUS"]["precision"], 4),
        "recall_suspicious": round(report["SUSPICIOUS"]["recall"], 4),
        "f1_suspicious": round(report["SUSPICIOUS"]["f1-score"], 4),
        "precision_normal": round(report["NORMAL"]["precision"], 4),
        "recall_normal": round(report["NORMAL"]["recall"], 4),
        "f1_normal": round(report["NORMAL"]["f1-score"], 4),
        "false_positive_rate_normal": round(false_positive_rate, 4),
        "confusion_matrix": cm.tolist(),
        "pattern_detection_rates": pattern_breakdown,
        "score_mapping": "Logistic sigmoid on decision_function (slope=12.0); not probability calibration",
    }

    p_primary = FRAUD_MODELS_DIR / "fcip_fraud_isolation_forest_pipeline.joblib"
    joblib.dump(model, p_primary)
    print(f"\nModel tersimpan di:\n- {p_primary}")

    m_primary = FRAUD_MODELS_DIR / "fcip_fraud_metrics.json"
    m_json = json.dumps(metrics, indent=2)
    m_primary.write_text(m_json, encoding="utf-8")
    print(f"\nMetrik tersimpan di:\n- {m_primary}")

    benchmark_note = (
        "Dataset transaksi dan label benchmark dibuat secara sintetis. Metrik ini hanya "
        "memeriksa pola sintetis yang sengaja disisipkan, bukan kemampuan mendeteksi fraud nyata."
        if dataset_is_synthetic
        else "Pastikan label dan sumber dataset telah diverifikasi sebelum memakai metrik ini."
    )
    report_md = f"""# Laporan Evaluasi Model Fraud Detection (Isolation Forest)

## Ringkasan dan batas penggunaan
{benchmark_note} Jangan gunakan hasil ini sebagai bukti performa produksi. Skor sigmoid adalah skor risiko hasil transformasi, bukan probabilitas fraud yang telah dikalibrasi.

## Spesifikasi
- **Algoritma:** `sklearn.ensemble.IsolationForest` dengan 200 estimator.
- **Fitur:** {len(FRAUD_FEATURES)} fitur relasional; contamination parameter 0.05.
- **Sumber data:** `{dataset_source}`.
- **Data train/test:** {len(train_df):,} / {len(test_df):,} transaksi (pemisahan kronologis).
- **Periode test:** {test_df['_tx_time'].min()} s/d {test_df['_tx_time'].max()}.
- **Ambang prediksi:** skor risiko >= 0.50.

## Hasil held-out test
| Metrik | Nilai |
|---|---:|
| ROC-AUC | {auc:.4f} |
| Average Precision (PR-AUC) | {pr_auc:.4f} |
| Precision SUSPICIOUS | {report['SUSPICIOUS']['precision']:.4f} |
| Recall SUSPICIOUS | {report['SUSPICIOUS']['recall']:.4f} |
| F1 SUSPICIOUS | {report['SUSPICIOUS']['f1-score']:.4f} |
| False-positive rate NORMAL | {false_positive_rate:.4f} |

Confusion matrix (baris aktual NORMAL/SUSPICIOUS, kolom prediksi NORMAL/SUSPICIOUS):

| Aktual / Prediksi | NORMAL | SUSPICIOUS |
|---|---:|---:|
| NORMAL | {cm[0, 0]:,} | {cm[0, 1]:,} |
| SUSPICIOUS | {cm[1, 0]:,} | {cm[1, 1]:,} |

## Kesimpulan
Jangan gunakan skor model ini sebagai keputusan otomatis atau klaim probabilitas. Pertahankan tinjauan analis, bandingkan dengan aturan eksplisit, dan latih/evaluasi ulang menggunakan dataset fraud berlabel yang representatif sebelum menyatakan peningkatan kinerja.
"""
    (CONFIG_ROOT / "FRAUD_ISOLATION_FOREST_REPORT.md").write_text(report_md, encoding="utf-8")
    docs_dir = CONFIG_ROOT / "docs" / "documentation"
    if (CONFIG_ROOT / "docs").exists():
        docs_dir.mkdir(parents=True, exist_ok=True)
        (docs_dir / "FRAUD_ISOLATION_FOREST_REPORT.md").write_text(report_md, encoding="utf-8")
    print(f"\nSeluruh proses selesai dalam {time.time() - t_start:.2f} detik.")
    return metrics


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=FutureWarning)
    train_fraud_model()
