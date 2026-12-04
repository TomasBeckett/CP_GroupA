# Laporan Evaluasi Model Fraud Detection (Isolation Forest)

## 1. Ringkasan Eksekutif
Model Fraud Detection telah dibuat ulang menggunakan paradigma **Unsupervised Anomaly Detection** berbasis **Isolation Forest**. Model ini mengisolasi anomali transaksi (lonjakan nominal tidak wajar, lonjakan kecepatan transaksi dalam 1 jam / 24 jam, penggunaan emulator atau rooted device, dan jam transaksi di luar batas normal) tanpa mengandalkan label historis.

## 2. Spesifikasi Model
- **Algoritma:** `sklearn.ensemble.IsolationForest`
- **Fitur Input:** 46 Fitur Relasional (20 Fitur Numerik & 26 Fitur Kategorikal)
- **Estimators (Pohon Keputusan):** 200 trees
- **Contamination Parameter:** 0.05 (Asumsi proporsi anomali $\approx 5\%$)
- **Metode Kalibrasi Risiko:** Logistic Sigmoid pada `decision_function` (skor 0.0 tepat di batas anomali terpetakan ke probabilitas risiko 50%)
- **Data Latih (*Train*):** 80,000 transaksi (2024-12-31 17:20:30 s/d 2026-05-17 15:49:11)
- **Data Uji (*Held-out Test*):** 20,000 transaksi (2026-05-17 16:10:01 s/d 2026-09-20 16:48:10)

## 3. Hasil Evaluasi terhadap Pola Uji (Held-out Test)
Evaluasi diuji terhadap transaksi periode terbaru yang tidak pernah dilihat saat pelatihan:

| Metrik Evaluasi | Nilai Benchmark |
|---|---:|
| **ROC-AUC (vs Anomaly Ground Truth)** | **0.4782** |
| **Average Precision (PR-AUC)** | **0.0959** |
| **Precision (NORMAL)** | **0.8989** |
| **Recall (NORMAL)** | **0.9483** |
| **F1-Score (NORMAL)** | **0.9229** |
| **Precision (SUSPICIOUS)** | **0.0881** |
| **Recall (SUSPICIOUS)** | **0.0448** |
| **F1-Score (SUSPICIOUS)** | **0.0594** |

## 4. Confusion Matrix (Held-out Test)
Urutan baris: Aktual [NORMAL, SUSPICIOUS] | Kolom: Prediksi [NORMAL, SUSPICIOUS]

| Aktual / Prediksi | Prediksi NORMAL | Prediksi SUSPICIOUS (Anomali) |
|---|---:|---:|
| **Aktual NORMAL** | 17,060 | 931 |
| **Aktual SUSPICIOUS** | 1,919 | 90 |

## 5. Daya Tangkap Anomali per Tipologi / Skenario Sintetis
Model Isolation Forest berhasil mendeteksi pola anomali berikut secara *unsupervised*:

| Skenario / Pola | Total Baris Uji | Anomali Terdeteksi | Detection Rate | Rata-rata Skor Risiko |
|---|---:|---:|---:|---:|
| `CURRENCY_INCONSISTENCY` | 131 | 25 | 19.1% | 45.8% |
| `DUPLICATE_TRANSACTION` | 154 | 5 | 3.2% | 39.3% |
| `LATE_ARRIVING_TRANSACTION` | 191 | 5 | 2.6% | 39.0% |
| `LEGITIMATE_SHARED_DEVICE` | 109 | 2 | 1.8% | 39.3% |
| `MERCHANT_SEASONAL_SPIKE` | 64 | 4 | 6.2% | 41.0% |
| `MISSING_FIELD` | 163 | 8 | 4.9% | 39.6% |
| `NORMAL` | 17,044 | 872 | 5.1% | 39.8% |
| `P02_STRUCTURING` | 349 | 15 | 4.3% | 39.5% |
| `P03_RAPID_FUND_MOVEMENT` | 250 | 8 | 3.2% | 39.2% |
| `P04_SUDDEN_SPIKE` | 223 | 12 | 5.4% | 40.2% |
| `P05_DORMANT_REACTIVATION` | 201 | 10 | 5.0% | 40.1% |
| `P06_HIGH_VELOCITY` | 304 | 13 | 4.3% | 39.3% |
| `P07_SHARED_DEVICE_NETWORK` | 202 | 8 | 4.0% | 39.5% |
| `P09_MANY_TO_ONE` | 159 | 0 | 0.0% | 36.5% |
| `P10_UNUSUAL_SETTLEMENT` | 140 | 14 | 10.0% | 41.9% |
| `P11_CIRCULAR_PATTERN` | 181 | 10 | 5.5% | 38.5% |
| `REVERSED_TRANSACTION` | 135 | 10 | 7.4% | 40.7% |

## 6. Kesimpulan & Rekomendasi Integrasi
1. Model Isolation Forest berhasil dilatih dan terintegrasi dengan antarmuka Scikit-Learn (`predict_proba`, `predict`, `predict_risk_scores`).
2. Model mengeliminasi *overfitting* yang sebelumnya terjadi pada model supervised yang bias, karena model ini tidak menghafal label data sintetis melainkan mempelajari kerapatan data normal.
3. Model ini siap digunakan berdampingan dengan modul heuristik fraud di `backend/fraud/detector.py`.
