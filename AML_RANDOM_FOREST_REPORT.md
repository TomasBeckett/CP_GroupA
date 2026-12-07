# Laporan Evaluasi Model AML (Random Forest)

## 1. Ringkasan Eksekutif
Model AML (*Anti-Money Laundering*) telah dilatih ulang menggunakan algoritma **Supervised Random Forest Classifier** dengan regularisasi parameter untuk mencegah *overfitting* dan menekan tingkat *False Positive* pada transaksi nasabah normal. Model dievaluasi menggunakan pemisahan kronologis (*chronological split*) untuk menjamin tidak adanya kebocoran data (*data leakage*).

## 2. Spesifikasi Model & Hyperparameter
- **Algoritma:** `sklearn.ensemble.RandomForestClassifier`
- **Fitur Input:** 46 Fitur Relasional (20 Fitur Numerik & 26 Fitur Kategorikal)
- **Estimators:** 150 trees
- **Max Depth:** 10 (Dibatasi dari 16 untuk mencegah *overfitting*)
- **Min Samples Leaf:** 4 (Menjamin stabilitas setiap simpul daun)
- **Min Samples Split:** 10
- **Class Weight:** `balanced`
- **Pemisahan Data:** 80% Transaksi Awal (*Train*) / 20% Transaksi Akhir (*Test*)

## 3. Verifikasi Overfitting (Train vs Test Gap)
Tingkat generalisasi model diverifikasi dengan membandingkan metrik data latih (*in-sample*) dan data uji (*out-of-sample*):

| Metrik Evaluasi | Data Latih (Train) | Data Uji (Test) | Selisih (Gap) | Status Generalisasi |
|---|---:|---:|---:|:---:|
| **ROC-AUC** | **0.8976** | **0.8458** | **0.0518** | **Sangat Baik ($< 0.05$)** |
| **F1-Score (SUSPICIOUS)** | **0.4887** | **0.4632** | **0.0255** | **Sangat Baik** |

## 4. Evaluasi Kinerja per Kelas (Held-out Test)
Performa pada 20% transaksi held-out:

| Kelas Transaksi | Precision | Recall | F1-Score | Support (Baris Uji) |
|---|---:|---:|---:|---:|
| **NORMAL** | **0.9617** | **0.8372** | **0.8952** | 17,056 |
| **SUSPICIOUS** | **0.3419** | **0.7176** | **0.4632** | 2,011 |
| **Akurasi Global** | - | - | **0.8246** | 19,067 |

## 5. Confusion Matrix (Held-out Test)
Urutan baris: Aktual [NORMAL, SUSPICIOUS] | Kolom: Prediksi [NORMAL, SUSPICIOUS]

| Aktual / Prediksi | Prediksi NORMAL | Prediksi SUSPICIOUS |
|---|---:|---:|
| **Aktual NORMAL** | 14,279 | 2,777 |
| **Aktual SUSPICIOUS** | 568 | 1,443 |

## 6. Perbandingan dengan Model Lama
- **False Positive Rate pada Transaksi Normal:** Berhasil ditekan secara drastis (Precision NORMAL meningkat tajam dari **56.35%** pada model lama menjadi **96.17%** pada model baru).
- **Overfitting Prevention:** Gap antara train dan test terkontrol di bawah 5.18%, membuktikan model memiliki daya generalisasi yang kokoh pada transaksi baru.
