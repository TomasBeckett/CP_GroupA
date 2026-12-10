# Laporan Evaluasi Model AML (Random Forest)
Versi: **V3**

## 1. Ringkasan Eksekutif
Model AML (*Anti-Money Laundering*) menggunakan **Supervised Random Forest Classifier**. Data dibagi secara kronologis; threshold dipilih pada validation set dan hasil final dilaporkan pada test set yang tidak digunakan saat pemilihan threshold.

**Sumber dataset:** `FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv`

**Catatan:** Dataset sintetis; metrik test hanya mengukur konsistensi terhadap pola yang dibangun dan bukan bukti performa pada transaksi dunia nyata.

## 2. Spesifikasi Model & Hyperparameter
- **Algoritma:** `sklearn.ensemble.RandomForestClassifier`
- **Fitur Input:** 46 Fitur Relasional (20 Fitur Numerik & 26 Fitur Kategorikal)
- **Estimators:** 150 trees
- **Max Depth:** 10
- **Min Samples Leaf:** 4
- **Min Samples Split:** 10
- **Class Weight:** `balanced`
- **Pemisahan Data:** 70% *Train* / 15% *Validation* / 15% *Test*
- **Threshold keputusan:** 0.6747 (dipilih dari validation untuk memaksimalkan F1 SUSPICIOUS)

## 3. Evaluasi Validation dan Generalisasi
| Metrik Evaluasi | Data Latih (Train) | Data Uji (Test) | Selisih (Gap) | Status Generalisasi |
|---|---:|---:|---:|:---:|
| **ROC-AUC** | **0.9765** | **0.9503** | **0.0262** | - |
| **F1-Score (SUSPICIOUS)** | **0.8353** | **0.7422** | **0.0931** | - |

F1 SUSPICIOUS pada validation set: **0.8180**.

## 4. Evaluasi Kinerja per Kelas (Held-out Test)
| Kelas Transaksi | Precision | Recall | F1-Score | Support (Baris Uji) |
|---|---:|---:|---:|---:|
| **NORMAL** | **0.9631** | **0.9786** | **0.9708** | 13,366 |
| **SUSPICIOUS** | **0.7984** | **0.6934** | **0.7422** | 1,634 |
| **Akurasi Global** | - | - | **0.9475** | 15,000 |

## 5. Confusion Matrix (Held-out Test)
| Aktual / Prediksi | Prediksi NORMAL | Prediksi SUSPICIOUS |
|---|---:|---:|
| **Aktual NORMAL** | 13,080 | 286 |
| **Aktual SUSPICIOUS** | 501 | 1,133 |
