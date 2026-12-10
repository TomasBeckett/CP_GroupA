# Laporan Evaluasi Model Fraud Detection (Supervised Random Forest)
Versi: **V3**

## Ringkasan
Model fraud menggunakan **Supervised Random Forest Classifier** dengan label
`NORMAL` dan `SUSPICIOUS`. Split dilakukan kronologis untuk menguji generalisasi
ke transaksi yang lebih baru; threshold dipilih hanya menggunakan validation set.

**Sumber dataset:** `FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv`

**Catatan:** Dataset sintetis; metrik test hanya mengukur konsistensi terhadap pola yang dibangun dan bukan bukti performa pada transaksi dunia nyata.
**Kolom label:** `fraud_label`
**Asumsi label sintetis:** Label Fraud v3 disimulasikan dari transaksi rapid fund movement dan sebagian grup burst pada perangkat rooted; ini bukan label hasil investigasi.

## Pembagian Data
- Train: 70,000 baris (70%)
- Validation: 15,000 baris (15%)
- Test: 15,000 baris (15%)
- Threshold dari validation (F1 terbaik): **0.6947**

## Hasil Test (threshold validation)
| Metrik | Nilai |
|---|---:|
| ROC-AUC | **0.9868** |
| Average Precision (PR-AUC) | **0.7955** |
| Precision SUSPICIOUS | **0.6269** |
| Recall SUSPICIOUS | **0.7636** |
| F1 SUSPICIOUS | **0.6885** |
| F1 SUSPICIOUS validation | **0.7780** |

## Confusion Matrix Test
Baris: aktual [NORMAL, SUSPICIOUS]; kolom: prediksi [NORMAL, SUSPICIOUS].

| Aktual / Prediksi | NORMAL | SUSPICIOUS |
|---|---:|---:|
| NORMAL | 14,520 | 150 |
| SUSPICIOUS | 78 | 252 |
