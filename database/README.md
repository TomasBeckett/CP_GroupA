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

## ⚙️ Migrasi dan Seeding Basis Data

- **`migrations/001_initial_schema.sql`**: Definisi skema tabel MariaDB/MySQL:
  - `users`: Data pengguna, role, status akun (`active`, `pending`), dan hash sandi.
  - `transactions`: Tabel utama transaksi keuangan.
  - `alerts`: Peringatan transaksi mencurigakan hasil inferensi ML.
  - `investigations`: Manajemen investigasi kasus kejahatan keuangan.
  - `audit_logs`: Catatan riwayat aktivitas keamanan yang tidak dapat diubah (immutable).
  - `upload_batches`: Riwayat metadata unggahan file transaksi.

- **`seeds/`**:
  - `import_reference_data.py`: Skrip impor data nasabah, rekening, dan perangkat ke MariaDB.
  - `import_transactions.py`: Skrip impor transaksi masal ke basis data.
  - `import_predictions.py`: Skrip impor hasil scoring risiko ke tabel alerts.
