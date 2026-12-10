# Laporan Evaluasi Model Fraud Detection (Supervised Random Forest, V2)

## Ringkasan
Model fraud menggunakan **Supervised Random Forest Classifier** dengan label
`NORMAL` dan `SUSPICIOUS`. Split dilakukan kronologis untuk menguji generalisasi
ke transaksi yang lebih baru; threshold dipilih hanya menggunakan validation set.

**Sumber dataset:** `FCIP_Transaction_SYNTHETIC_REALISTIC_100000.csv`

**Catatan:** Dataset sintetis; metrik test hanya mengukur konsistensi terhadap pola yang dibangun dan bukan bukti performa pada transaksi dunia nyata.
**Kolom label:** `fraud_label`

## Pembagian Data
- Train: 70,000 baris (70%)
- Validation: 15,000 baris (15%)
- Test: 15,000 baris (15%)
- Threshold dari validation (F1 terbaik): **0.5631**

## Hasil Test (threshold validation)
| Metrik | Nilai |
|---|---:|
| ROC-AUC | **0.8494** |
| Average Precision (PR-AUC) | **0.1029** |
| Precision SUSPICIOUS | **0.0940** |
| Recall SUSPICIOUS | **0.5160** |
| F1 SUSPICIOUS | **0.1591** |
| F1 SUSPICIOUS validation | **0.1736** |

## Confusion Matrix Test
Baris: aktual [NORMAL, SUSPICIOUS]; kolom: prediksi [NORMAL, SUSPICIOUS].

| Aktual / Prediksi | NORMAL | SUSPICIOUS |
|---|---:|---:|
| NORMAL | 12,952 | 1,705 |
| SUSPICIOUS | 166 | 177 |
