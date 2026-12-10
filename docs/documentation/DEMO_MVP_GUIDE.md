# Panduan Demo MVP FCIP

Dokumen ini mencatat fitur yang dapat didemokan secara fungsional pada data
sintetis. Status **Ada (MVP)** bukan klaim kesiapan produksi atau bukti kinerja
pada transaksi nyata.

## Status Fitur

| ID | Fitur | Status Demo | Batasan yang perlu disebutkan |
|---|---|---|---|
| D1 | Validasi upload dan karantina per baris | Ada (MVP) | Baris valid tetap dinilai AML/Fraud; baris tidak valid menyimpan alasan dan dapat diunduh. Batas file 50 MB. |
| D2 | Resolusi entitas deterministik | Ada (MVP) | Pencocokan eksak berdasarkan ID nasional, email, atau kombinasi telepon + nama + tanggal lahir. `resolved_entity_id` diperbarui di Supabase untuk `customer_id` yang sudah ada. Nama saja tidak menggabungkan entitas. |
| D3 | Skor risiko customer/merchant | Ada (MVP) | Agregasi dari transaksi berskor pada batch Supabase terbaru atau batch yang dipilih. |
| D4 | Rule management dan evaluasi server-side | Ada (MVP) | Rule tersimpan di Supabase dan diuji melalui endpoint evaluasi; kondisi dibatasi pada field/operator yang diizinkan. |
| D5 | Transaction relationship graph | Ada (MVP) | API membentuk edge account → counterparty, atau account → merchant bila counterparty tidak tersedia. Bukan visualisasi multi-hop penuh. |
| D6 | Watchlist/PEP screening | Ada (MVP) | Hanya daftar sintetis untuk demonstrasi. Tidak terhubung ke sumber sanksi/PEP eksternal. Semua hit wajib ditinjau manusia. |
| D13 | Model monitoring | Ada (MVP) | Menampilkan distribusi skor batch aktif/terpilih. Drift temporal dan validasi terhadap hasil investigasi belum tersedia. |

Group B dan pembagian kontribusi anggota tidak termasuk cakupan. AI Narrative/STR
draft juga tidak termasuk cakupan demo ini.

## Persiapan Supabase dan Vercel

1. Buka SQL Editor proyek Supabase.
2. Jalankan [`002_demo_mvp.sql`](../../database/migrations/002_demo_mvp.sql).
   Migration menambahkan penyimpanan baris karantina dan tabel monitoring rules,
   beserta tiga rule demo.
3. Pastikan Vercel memiliki konfigurasi koneksi `DATABASE_URL`/Supabase seperti
   yang digunakan aplikasi.
4. Login dengan role yang diizinkan. Mengelola rule memerlukan `admin`,
   `analyst`, atau `supervisor`; membaca library memerlukan token role pembaca.

Jika migration belum dijalankan, API rule atau penyimpanan karantina akan
mengembalikan error yang menyebut migration tersebut, bukan berpura-pura berhasil.

## Endpoint untuk Pembuktian

Semua contoh menggunakan host aplikasi yang sedang didemokan, misalnya
`https://<domain-vercel>`.

### D1 — Upload, karantina, dan unduh hasil

Gunakan halaman **Data Operations → Unified Data Upload** atau
`POST /api/datasets/unified-upload` dengan CSV yang berisi satu baris valid dan
satu baris dengan tanggal/nominal tidak valid. Respons yang berhasil diproses
sebagian memuat:

- `accepted_rows` dan `quarantined_rows`
- `quality_summary` dengan jumlah per jenis masalah
- `overall_status: "PARTIAL"`
- `quarantine_url`

Unduh CSV karantina melalui URL tersebut dengan token role `admin`, `analyst`,
atau `supervisor`. Baris dan alasan karantina disimpan di Supabase; CSV juga
tersedia dari staging selama file masih ada.

### D2 — Resolusi entitas

`POST /api/entities/resolve`

```json
{
  "customers": [
    {"customer_id": "DEMO-1", "email": "sample@example.test"},
    {"customer_id": "DEMO-2", "email": "SAMPLE@example.test"},
    {"customer_id": "DEMO-3", "full_name": "Nama Sama"}
  ]
}
```

Dua email yang sama setelah normalisasi memperoleh `resolved_entity_id` sama.
Untuk `customer_id` yang ditemukan pada tabel `customers`, nilai tersebut juga
disimpan ke kolom `resolved_entity_id`.
Nama yang sama tanpa identifier kuat tidak otomatis digabung.

### D3 — Agregasi risiko pihak

- `GET /api/party-risk/customer`
- `GET /api/party-risk/merchant`

Respons berisi jumlah transaksi, jumlah prediksi suspicious, skor rata-rata dan
maksimum, total nominal, serta risk level indikatif. Data berasal dari transaksi
dan prediksi Supabase; gunakan `?upload_id=<batch_id>` untuk memilih batch.
Field `evaluation_note`
menjelaskan bahwa model dilatih menggunakan data sintetis.

### D4 — Rule management

Halaman `/rules` membaca dan mengubah rule Supabase. Pengujian rule satu transaksi:

`POST /api/rules/evaluate`

```json
{
  "transaction": {
    "amount_idr": 750000000,
    "risk_score": 0.91,
    "transaction_hour": 2
  }
}
```

API mengembalikan `matched_rules` dan memperbarui `trigger_count`. Evaluasi
memakai aturan aktif dan tidak menjalankan ekspresi kode bebas.

### D5 — Transaction graph

`GET /api/transaction-graph?max_edges=500`

Respons memuat `nodes`, `edges`, `edge_count`, dan `truncated`. Batas `max_edges`
adalah 1–2.000 edge; data berasal dari batch transaksi berskor di Supabase.

### D6 — Synthetic watchlist/PEP screening

- `GET /api/screening/watchlist` untuk memeriksa sumber data demo.
- `POST /api/screening` dengan body `{"name":"Demo Person Alpha"}` untuk menguji hit.

Respons selalu menandai `demo_only: true`. Data ini bukan daftar PEP atau sanksi
nyata dan tidak boleh dipakai untuk keputusan operasional.

### D13 — Score distribution monitoring

`GET /api/model-monitoring`

Menampilkan jumlah skor, rata-rata/median, distribusi rentang skor, dan jumlah
skor risiko tinggi dari batch Supabase terbaru atau batch pilihan.
`drift_status: "NOT_ASSESSED"` dan
`outcome_validation: "UNAVAILABLE"` berarti API ini tidak mengklaim drift telah
terdeteksi atau akurasi produksi telah tervalidasi.

## Pengujian Lokal

```powershell
python -m pytest tests\test_dataset_upload_detection.py tests\test_party_risk.py tests\test_demo_compliance.py tests\test_monitoring_rules.py -q
```

Demo ini adalah bukti fungsi perangkat lunak pada data sintetis. Validasi
produksi tetap memerlukan data yang berizin, label hasil investigasi yang
terverifikasi, integrasi watchlist resmi, monitoring drift berkala, dan uji
operasional.
