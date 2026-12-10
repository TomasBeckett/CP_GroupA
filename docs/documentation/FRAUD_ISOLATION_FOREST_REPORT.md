# Laporan Evaluasi Model Fraud Detection (Supervised Random Forest, V1 Baseline)

## Ringkasan
Model fraud menggunakan **Supervised Random Forest Classifier** dengan label
`NORMAL` dan `SUSPICIOUS`. Split dilakukan kronologis untuk menguji generalisasi
ke transaksi yang lebih baru; threshold dipilih hanya menggunakan validation set.

**Sumber dataset:** `FCIP_Transaction_SYNTHETIC_100000.csv`

**Catatan:** Dataset sintetis; metrik test hanya mengukur konsistensi terhadap pola yang dibangun dan bukan bukti performa pada transaksi dunia nyata.

## Pembagian Data
- Train: 70,000 baris (70%)
- Validation: 15,000 baris (15%)
- Test: 15,000 baris (15%)
- Threshold dari validation (F1 terbaik): **0.6443**

## Hasil Test (threshold validation)
| Metrik | Nilai |
|---|---:|
| ROC-AUC | **0.9972** |
| Average Precision (PR-AUC) | **0.9778** |
| Precision SUSPICIOUS | **0.9053** |
| Recall SUSPICIOUS | **0.9712** |
| F1 SUSPICIOUS | **0.9371** |
| F1 SUSPICIOUS validation | **0.9526** |

## Confusion Matrix Test
Baris: aktual [NORMAL, SUSPICIOUS]; kolom: prediksi [NORMAL, SUSPICIOUS].

| Aktual / Prediksi | NORMAL | SUSPICIOUS |
|---|---:|---:|
| NORMAL | 13,243 | 162 |
| SUSPICIOUS | 46 | 1,549 |
