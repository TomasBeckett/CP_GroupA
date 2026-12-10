# Database & Datasets FCIP (Financial Crime Intelligence Platform)

Folder ini mengelola seluruh aset data transaksi, tabel referensi entitas, migrasi skema basis data, dan skrip seeding untuk platform FCIP.

---

## 🗄️ Partisi Dataset (`database/dataset/`)

Seluruh dataset dikelompokkan secara terstruktur berdasarkan domain fungsionalnya:

1. **`customer/`**:
   - `customer_10000_fcip_synthetic.csv`: Profil 10.000 nasabah sintetis (identitas, skor KYC, status pekerjaan, kelompok pendapatan).
   - `merchant_2000_fcip_synthetic.csv`: Profil 2.000 merchant terdaftar (kategori MCC, rata-rata transaksi, jam operasional).

2. **`device/`**:
   - `FCIP_Device_10000_FINAL.csv`: Data sidik jari 10.000 perangkat (tipe OS, versi aplikasi, indikator emulator/root).

3. **`account/`**:
   - `FCIP_E04_Account_Wallet_FINAL_15000.csv`: Data 15.000 akun e-wallet & rekening perbankan terhubung.

4. **`transaction/`**:
   - `FCIP_Transaction_350000_FK_FIXED.csv`: Dataset utama berisi 350.000 transaksi berlabel dengan relasi foreign key valid.
   - `fcip_scored_transactions.csv`: Transaksi yang telah diprediksi oleh pipeline Random Forest dan siap dirender oleh dashboard.
   - `dummy_transactions_siap_upload.csv`: Data uji untuk simulasi alur unggah batch.
   - `staging_uploads/`: Direktori penyimpanan sementara untuk file transaksi yang diunggah analis.

5. **`aml/`**:
   - `FCIP_AML_SAMPLED_22500.csv`: Sampel representatif 22.500 data AML seimbang.
   - `FCIP_AML_SAMPLING_SUMMARY.csv`: Ringkasan metrik sampling AML.
   - `AML_RANDOM_FOREST_TEST_PREDICTIONS.csv`: Hasil prediksi uji evaluasi model AML.

---

## ⚙️ Skema Supabase dan Migration

- **`schema_supabase.sql`**: Skema bootstrap PostgreSQL untuk Supabase.
- **`migrations/002_demo_mvp.sql`**: Migration idempotent untuk metadata dan
  record baris karantina serta tabel `monitoring_rules` dengan rule demo. Jalankan
  di Supabase SQL Editor sebelum menggunakan rule management atau unified upload
  yang menyimpan baris karantina.
- **`migrations/001_initial_schema.sql`**: Skema historis MySQL/MariaDB; bukan
  migration PostgreSQL Supabase.

- **`seeds/`**:
  - `import_reference_data.py`: Skrip impor data nasabah, rekening, dan perangkat.
  - `import_transactions.py`: Skrip impor transaksi masal ke basis data.
  - `import_predictions.py`: Skrip impor hasil scoring risiko ke tabel alerts.

Pada deployment Vercel, file staging bersifat sementara. Metadata batch dan
baris karantina pada alur unified disimpan di Supabase setelah migration
`002_demo_mvp.sql` diterapkan.
