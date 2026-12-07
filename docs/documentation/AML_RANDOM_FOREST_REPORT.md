# Laporan Evaluasi Model AML (Random Forest)

## Ringkasan

Benchmark model Random Forest dihitung pada 19.067 transaksi held-out dengan pemisahan kronologis 80/20 dan threshold 0.50. Dataset bersifat sintetis; hasil ini tidak membuktikan performa pada transaksi produksi.

## Spesifikasi

- **Algoritma:** `sklearn.ensemble.RandomForestClassifier`
- **Fitur:** 46 fitur relasional
- **Hyperparameter:** 150 estimator, max depth 10, min samples leaf 4, min samples split 10, class weight `balanced`
- **Train/test:** 76.265 / 19.067 transaksi
- **Train/test ROC-AUC:** 0.8976 / 0.8458 (gap 0.0518)

## Hasil held-out test

| Kelas | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| NORMAL | 0.9617 | 0.8372 | 0.8952 | 17.056 |
| SUSPICIOUS | 0.3419 | 0.7176 | 0.4632 | 2.011 |

- **ROC-AUC:** 0.8458
- **PR-AUC:** 0.5292
- **F1 SUSPICIOUS:** 0.4632
- **Akurasi:** 0.8246
- **False-positive rate pada transaksi NORMAL:** 2.777 / 17.056 = **16,28%**

Confusion matrix (baris aktual NORMAL/SUSPICIOUS, kolom prediksi NORMAL/SUSPICIOUS):

| Aktual / Prediksi | NORMAL | SUSPICIOUS |
|---|---:|---:|
| NORMAL | 14.279 | 2.777 |
| SUSPICIOUS | 568 | 1.443 |

## Interpretasi dan batasan

Precision SUSPICIOUS sebesar 0.3419 berarti sekitar dua dari tiga prediksi SUSPICIOUS pada threshold ini adalah false positive pada benchmark tersebut. Recall 0.7176 menunjukkan 568 dari 2.011 transaksi SUSPICIOUS tidak tertangkap. Oleh karena itu, klaim bahwa false positive telah ditekan secara drastis atau bahwa model siap untuk penggunaan operasional tidak didukung oleh angka ini.

Gap ROC-AUC 0.0518 bukan bukti bebas data leakage atau jaminan generalisasi. Sebelum penggunaan produksi, validasi pada data berlabel yang representatif, tinjau biaya false positive/negative, dan pilih threshold bersama pemilik proses.
