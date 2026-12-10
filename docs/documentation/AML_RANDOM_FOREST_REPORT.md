# Laporan Evaluasi Model AML (Random Forest, V1 Baseline)

## 1. Ringkasan Eksekutif
Model AML (*Anti-Money Laundering*) menggunakan **Supervised Random Forest Classifier**. Data dibagi secara kronologis; threshold dipilih pada validation set dan hasil final dilaporkan pada test set yang tidak digunakan saat pemilihan threshold.

**Sumber dataset:** `FCIP_Transaction_SYNTHETIC_100000.csv`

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
- **Threshold keputusan:** 0.6443 (dipilih dari validation untuk memaksimalkan F1 SUSPICIOUS)

## 3. Evaluasi Validation dan Generalisasi
| Metrik Evaluasi | Data Latih (Train) | Data Uji (Test) | Selisih (Gap) | Status Generalisasi |
|---|---:|---:|---:|:---:|
| **ROC-AUC** | **0.9986** | **0.9972** | **0.0014** | - |
| **F1-Score (SUSPICIOUS)** | **0.9486** | **0.9371** | **0.0115** | - |

F1 SUSPICIOUS pada validation set: **0.9526**.

## 4. Evaluasi Kinerja per Kelas (Held-out Test)
| Kelas Transaksi | Precision | Recall | F1-Score | Support (Baris Uji) |
|---|---:|---:|---:|---:|
| **NORMAL** | **0.9965** | **0.9879** | **0.9922** | 13,405 |
| **SUSPICIOUS** | **0.9053** | **0.9712** | **0.9371** | 1,595 |
| **Akurasi Global** | - | - | **0.9861** | 15,000 |

## 5. Confusion Matrix (Held-out Test)
| Aktual / Prediksi | Prediksi NORMAL | Prediksi SUSPICIOUS |
|---|---:|---:|
| **Aktual NORMAL** | 13,243 | 162 |
| **Aktual SUSPICIOUS** | 46 | 1,549 |
