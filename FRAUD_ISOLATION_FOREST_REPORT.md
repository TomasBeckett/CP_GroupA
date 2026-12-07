# Laporan Evaluasi Model Fraud Detection (Isolation Forest)

## Ringkasan dan batas penggunaan
Dataset transaksi dan label benchmark dibuat secara sintetis. Metrik ini hanya memeriksa pola sintetis yang sengaja disisipkan, bukan kemampuan mendeteksi fraud nyata. Jangan gunakan hasil ini sebagai bukti performa produksi. Skor sigmoid adalah skor risiko hasil transformasi, bukan probabilitas fraud yang telah dikalibrasi.

## Spesifikasi
- **Algoritma:** `sklearn.ensemble.IsolationForest` dengan 200 estimator.
- **Fitur:** 46 fitur relasional; contamination parameter 0.05.
- **Sumber data:** `database/dataset/fraud/FCIP_Fraud_Synthetic_Training.csv`.
- **Data train/test:** 80,000 / 20,000 transaksi (pemisahan kronologis).
- **Periode test:** 2026-11-05 11:54:07 s/d 2026-12-06 23:56:52.
- **Ambang prediksi:** skor risiko >= 0.50.

## Hasil held-out test
| Metrik | Nilai |
|---|---:|
| ROC-AUC | 0.5804 |
| Average Precision (PR-AUC) | 0.0852 |
| Precision SUSPICIOUS | 0.1092 |
| Recall SUSPICIOUS | 0.1328 |
| F1 SUSPICIOUS | 0.1199 |
| False-positive rate NORMAL | 0.0690 |

Confusion matrix (baris aktual NORMAL/SUSPICIOUS, kolom prediksi NORMAL/SUSPICIOUS):

| Aktual / Prediksi | NORMAL | SUSPICIOUS |
|---|---:|---:|
| NORMAL | 17,506 | 1,297 |
| SUSPICIOUS | 1,038 | 159 |

## Kesimpulan
Jangan gunakan skor model ini sebagai keputusan otomatis atau klaim probabilitas. Pertahankan tinjauan analis, bandingkan dengan aturan eksplisit, dan latih/evaluasi ulang menggunakan dataset fraud berlabel yang representatif sebelum menyatakan peningkatan kinerja.
