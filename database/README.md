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
   - Dataset unggahan contoh tersedia di `sample/`; `staging_uploads/` dipakai untuk file sementara.
   - `fcip_scored_transactions.csv` dibuat oleh proses upload/scoring; file hasil ini tidak disertakan sebagai data awal.

5. **`aml/`**: Lokasi dataset AML opsional untuk training/evaluasi ulang; data tersebut tidak disertakan di workspace ini.

6. **`fraud/`**:
   - `FCIP_Fraud_Synthetic_Training.csv`: 100.000 transaksi sintetis berlabel untuk melatih dan menguji pipeline Fraud. Akun, merchant, dan nasabah memakai referensi sintetis yang tersedia; skenario perangkat baru juga menyertakan ID perangkat yang sengaja belum ada di referensi.
   - Buat ulang dengan `python -m backend.fraud.generate_training_data --rows 100000 --seed 42`.
   - Metrik dari dataset ini hanya benchmark internal untuk pola buatan; bukan bukti performa atas fraud nyata.

Pipeline training tetap memilih `FCIP_Transaction_350000_FK_FIXED.csv` bila file asli tersedia. Jika tidak ada, loader memakai dataset sintetis di atas.

---

## ⚙️ Migrasi dan Seeding Basis Data

- **`migrations/001_initial_schema.sql`**: Definisi skema tabel MariaDB/MySQL:
  - `users`: Data pengguna, role, status akun (`active`, `pending`), dan hash sandi.
  - `transactions`: Tabel utama transaksi keuangan.
  - `alerts`: Peringatan transaksi mencurigakan hasil inferensi ML.
  - `investigations`: Manajemen investigasi kasus kejahatan keuangan.
  - `audit_logs`: Catatan riwayat aktivitas keamanan yang tidak dapat diubah (immutable).
  - `upload_batches`: Riwayat metadata unggahan file transaksi.
- **`migrations/002_screening_entities.sql`**: Migrasi aditif untuk database yang sudah memakai skema awal.
  - Membuat `screening_entities`, daftar watchlist PEP/sanksi yang dikelola operator; tabel kosong sampai sumber resmi dimasukkan.
- **`migrations/003_monitoring_rules.sql`**: Membuat `monitoring_rules` dan menyemai aturan demo yang dipakai langsung oleh pipeline Fraud.
  - Migrasi bersifat aditif; perubahan toggle/threshold disimpan di database dan hanya memengaruhi batch scoring berikutnya.
  - Aturan tujuan berisiko dimulai nonaktif dengan daftar negara kosong. Konfigurasikan hanya dengan kebijakan/sumber yang disetujui.

Skema utama untuk database baru berada di `schema.sql`; gunakan `python database/init_database.py` hanya untuk inisialisasi instalasi baru. Untuk database yang sudah berisi data, terapkan migrasi tambahan secara berurutan melalui klien MySQL/MariaDB (atau tab SQL phpMyAdmin). Jangan jalankan ulang inisialisasi pada database demo yang sudah berisi data.

- **`seeds/`**:
  - `import_reference_data.py`: Skrip impor data nasabah, rekening, dan perangkat ke MariaDB.
  - `import_transactions.py`: Skrip impor transaksi masal ke basis data.
  - `import_predictions.py`: Skrip impor hasil scoring risiko ke tabel alerts.
