# Financial Crime Intelligence Platform (FCIP) - Indonesia

Platform intelijen kejahatan keuangan (**AML & Fraud Monitoring**) *end-to-end* yang memadukan **Random Forest** (deteksi tipologi AML), **Isolation Forest** (deteksi anomali Fraud), manajemen investigasi kasus (*Case Management*), kontrol akses berbasis peran (**RBAC**), pelaporan terpadu, dan visualisasi data interaktif untuk sektor finansial di Indonesia.

---

## 📁 Struktur Folder Proyek

```text
FCIP/
├── Assets/                   # Aset logo institusi (Logo V-TEKI HD.png) untuk halaman autentikasi
├── backend/                  # Layanan backend Flask modular, REST API & training ML
│   ├── __init__.py
│   ├── app.py                # Entry point aplikasi & server runner Flask (port 5001)
│   ├── login.py              # Suite pengujian autentikasi & RBAC
│   ├── routes/               # Blueprint modular (auth, dashboard, datasets, predict)
│   ├── services/             # Logika bisnis (auth, ML scoring, dataset, training_data)
│   ├── aml/                  # Skema 46 fitur AML & modul training (train.py)
│   ├── fraud/                # Deteksi Fraud, Isolation Forest, processor & training (train.py)
│   ├── models/               # Artefak model terlatih (.joblib) & metrik evaluasi (.json)
│   ├── utils/                # Konektor database MariaDB / MySQL (db.py)
│   ├── config/               # Resolusi path dinamis (paths.py) & konfigurasi .env (settings.py)
│   ├── requirements.txt      # Dependensi khusus backend
│   └── README.md
│
├── Frontend/                 # Antarmuka web multi-halaman & SPA workspace
│   ├── pages/                # Template Jinja2 (base, dashboard, alert-queue, case-management, data-operations, reporting, governance)
│   ├── css/                  # Stylesheet modular per halaman & design system global
│   ├── js/                   # Logika frontend modular (API client, RBAC, case workflow, dll.)
│   ├── assets/               # Aset gambar & logo sidebar
│   └── README.md
│
├── database/                 # Skema basis data, dataset, migrasi, dan seeder
│   ├── dataset/              # Dataset terpartisi (customer, device, account, transaction, aml, fraud)
│   ├── migrations/           # Skema DDL MariaDB
│   ├── seeds/                # Skrip seeding data ke MariaDB
│   ├── schema.sql            # Dump skema database financial_crime
│   ├── db.py                 # Utilitas database standalone untuk skrip seeding
│   ├── init_database.py      # Inisialisasi struktur tabel database
│   ├── import_fcip_data.py   # Impor data sintetis ke MariaDB
│   └── README.md
│
├── docs/                     # Arsitektur, laporan evaluasi model, dan panduan demo/kontribusi
│   ├── architecture/
│   └── documentation/
│
├── data/                     # Direktori fallback skor transaksi & staging uploads
├── tests/                    # Unit & integration testing suites
├── .env.example              # Contoh konfigurasi variabel lingkungan
├── .gitignore                # Aturan pengabaian file Git
├── README.md                 # Dokumentasi utama proyek
└── requirements.txt          # Dependensi Python level root
```

---

## 🚀 Panduan Memulai Cepat

### 1. Prasyarat Sistem
- Python 3.10+ (disarankan memakai virtual environment `.venv`)
- MariaDB / MySQL 10.4+ pada port `3306` (database `financial_crime`)

### 2. Instalasi Dependensi & Konfigurasi Database
1. Instal paket Python:
   ```bash
   pip install -r requirements.txt
   ```
2. Buat database MariaDB/MySQL:
   ```sql
   CREATE DATABASE IF NOT EXISTS financial_crime;
   ```
3. Impor skema database:
   ```bash
   mysql -u root -p financial_crime < database/schema.sql
   ```
4. Salin `.env.example` menjadi `.env` dan sesuaikan kredensial:
   ```ini
   DB_HOST=localhost
   DB_PORT=3306
   DB_NAME=financial_crime
   DB_USER=root
   DB_PASSWORD=
   DB_SSL=false
   SECRET_KEY=fcip-secret-token-key-2026-indonesia
   AUTH_MODE=local_jwt
   ```

### 3. Menjalankan Server Backend
Seluruh entry point server dan pelatihan model sekarang terpusat di `backend/`. Jalankan server dari root proyek dengan salah satu perintah berikut:
```bash
python -m backend.app
```
atau:
```bash
python backend/app.py
```
Aplikasi aktif di **http://127.0.0.1:5001/** (host & port dapat diubah via variabel lingkungan `FCIP_HOST` dan `FCIP_PORT`).

### Deploy demo ke Vercel

Vercel dapat menjalankan Flask FCIP sebagai Python Function. Berkas `app.py`, `requirements.txt`, `pyproject.toml`, `vercel.json`, dan `build_vercel.py` menyiapkan entrypoint dan aset frontend untuk proses import.

1. Push perubahan ini ke GitHub dan buat database MySQL/MariaDB eksternal yang menerima koneksi dari Vercel.
2. Di Vercel, pilih **Add New → Project → Import** dan pilih repository FCIP. Biarkan Root Directory di root repository. Sebelum deployment pertama, isi variabel Production berikut dengan kredensial database:

   ```text
   APP_ENV=production
   DB_HOST=<host database>
   DB_PORT=<port database>
   DB_NAME=<nama database>
   DB_USER=<user database non-root>
   DB_PASSWORD=<password database>
   DB_SSL=true
   SECRET_KEY=<secret acak minimal 32 karakter>
   AUTH_MODE=local_jwt
   ```

   Untuk TiDB Cloud Starter, pilih koneksi **MySQL Compatible**, gunakan host, port, dan username persis seperti yang tampil di **Connect**, serta aktifkan TLS melalui `DB_SSL=true`. Buat secret dengan `python -c "import secrets; print(secrets.token_urlsafe(48))"` dan masukkan langsung di halaman import atau **Project Settings → Environment Variables**. Jangan commit `.env` atau menaruh secret di chat. Jika memakai Preview deployment, isi variabel yang sama untuk Preview.
3. Setelah variabel tersimpan, deploy. Siapkan schema di database baru: dari komputer lokal yang punya akses, isi `.env` lokal dengan variabel database dan jalankan `python database/init_database.py`; alternatifnya, jalankan `database/schema.sql` pada SQL console provider.
4. Setelah schema tersedia, jalankan `python -m backend.provision_public_demo` dari root proyek dengan `.env` lokal yang menunjuk ke database eksternal. Script meminta konfirmasi `RESET`, membuat atau memperbarui satu admin dengan password baru, lalu menonaktifkan akun seed lainnya. Untuk mereset satu akun tanpa mengubah pengguna lain, jalankan `python -m backend.reset_user_credentials`; script mempertahankan role, mengganti password, dan mengaktifkan hanya akun yang dipilih. Redeploy aplikasi jika diperlukan.
5. Buka domain yang ditampilkan Vercel dan cek `/api/health`; pastikan koneksi database dan kedua model berstatus siap sebelum membagikan link. Jangan bagikan kredensial admin; pengguna dapat mendaftar dan menunggu persetujuan.

**Batas demo Vercel:** request body dibatasi 4,5 MB oleh Vercel; konfigurasi ini membatasi Flask hingga 4.000.000 byte. Upload dataset besar atau banyak file sekaligus dapat ditolak. FCIP memakai `/tmp` untuk staging dan CSV hasil di Vercel; filesystem itu sementara dan tidak cocok untuk menyimpan histori setelah instance berganti. Jadi konfigurasi ini membuat UI/API tersedia untuk demo, tetapi upload dan histori yang harus persisten memerlukan integrasi object storage/database sebelum dipakai sebagai layanan operasional. Gunakan hanya data sintetis.

### 4. Pelatihan Ulang Model ML (Opsional)
Dataset referensi dimuat secara dinamis via `backend/config/paths.py` (`database/dataset/` atau fallback `data/`):
```bash
# Latih ulang model AML (Random Forest) -> backend/models/aml/
python -m backend.aml.train

# Buat ulang benchmark sintetis Fraud jika diperlukan
python -m backend.fraud.generate_training_data --rows 100000 --seed 42

# Latih ulang model Fraud (Isolation Forest) -> backend/models/fraud/
python -m backend.fraud.train
```

Training Fraud memakai `FCIP_Transaction_350000_FK_FIXED.csv` jika tersedia; jika tidak, loader memakai `FCIP_Fraud_Synthetic_Training.csv` dan file referensi yang sudah ada. Model Fraud yang tersimpan sekarang dilatih dari benchmark sintetis; metriknya bukan bukti performa atas fraud nyata. Jangan melatih ulang model AML dengan benchmark fraud ini sebagai pengganti data AML yang representatif. Rincian dataset ada di [dokumentasi database](database/README.md).

### 5. Upload Dataset & Alur Kerja Operasional
1. **Data Operations → Unified Data Upload** (diakses oleh `admin`, `supervisor`, dan `auditor`; Auditor hanya dapat membaca riwayat. Upload, validasi file, pemrosesan, dan penutupan batch hanya diizinkan untuk `admin` dan `supervisor`):
   - Unggah file transaksi CSV/Excel (`transaction_id`, `account_id`, kolom nominal, dan kolom waktu transaksi). Maksimal 5 file per batch (batas payload 50 MB).
   - File `Customer`, `Account`, `Device`, dan `Merchant` dapat disertakan untuk memperkaya 46 fitur relasional Fraud & AML.
2. **Alert Queue & Case Management**:
   - Klik **Account ID** di **Alert Queue** untuk melihat detail investigasi akun dan membuat kasus (`+ Create Case`).
   - `admin`, `supervisor`, `investigator`, dan `analyst` dapat memperbarui status alert; hanya `admin` dan `supervisor` yang dapat mengubah penugasan alert. Analyst tidak dapat membuat atau mengubah kasus, sedangkan Auditor hanya dapat membaca.
   - Pada **Case Management**, apabila seorang **Investigator** mengubah status kasus menjadi **ESCALATED**, kasus tersebut terkunci dari pengubahan Investigator dan **hanya Admin atau Supervisor** yang dapat mengubah status maupun menugaskan ulang ke Investigator lain dari database atau memilih `Unassigned` agar dapat diambil oleh penyelidik yang tersedia.
3. **Reporting & Governance**:
   - **Reporting**: Analisis cakupan Comprehensive, Fraud, AML, atau Cases beserta ekspor CSV.
   - **Governance**: Persetujuan registrasi akun baru, manajemen role/status user (khusus Admin), matriks **Access Review (RBAC)**, dan **Compliance Audit Log**.

### 6. Demo screening, entity resolution, dan graph
Daftar screening dimulai kosong dan dikelola melalui endpoint `/api/screening/entities`; aplikasi tidak menyertakan daftar sanksi/PEP nyata. Matching entity menghasilkan kandidat untuk tinjauan manusia dan tidak melakukan auto-merge. Endpoint graph menerima transaksi yang dipilih (maksimal 5.000 per permintaan). Petunjuk request, batasan, serta persiapan demo online ada di [Panduan Demo dan Konfirmasi Kontribusi](docs/documentation/DEMO_AND_CONTRIBUTIONS.md).

Laporan evaluasi terbaru tersedia di [AML](docs/documentation/AML_RANDOM_FOREST_REPORT.md) dan [Fraud](docs/documentation/FRAUD_ISOLATION_FOREST_REPORT.md). Benchmark Fraud sintetis saat ini menghasilkan ROC-AUC 0.5804 dan recall SUSPICIOUS 0.1328; angka ini hanya mengukur pola sintetis dan tidak layak dijadikan klaim performa produksi.

### 7. Menjalankan Pengujian
```bash
# Pengujian autentikasi & RBAC end-to-end (terhadap server lokal aktif)
python -X utf8 tests/test_login.py

# Pengujian unit RBAC, case escalation, reporting, & upload (tanpa server eksternal)
python -m unittest tests.test_dashboard_actions tests.test_reporting tests.test_rbac_escalation_and_auth tests.test_monitoring tests.test_fraud_training_data
```

---

## 👥 Pengguna Default & Role Autentikasi

Semua akun default menggunakan kata sandi: `Password123!`

Password default hanya untuk demo lokal. Login production menolak password `Password123!`; gunakan password khusus per akun. Untuk reset satu akun production tanpa menonaktifkan akun lain, jalankan `python -m backend.reset_user_credentials` dari root proyek dengan `.env` yang menunjuk ke database production.

| Role | Email Institusi | Hak Akses Utama |
|---|---|---|
| **Administrator** (`admin`) | `admin@fcip.id` | Akses penuh seluruh modul, persetujuan registrasi, manajemen role/user, reassignment kasus `ESCALATED` |
| **Supervisor** (`supervisor`) | `supervisor@fcip.id` | Dashboard, Alert Queue, Case Management (termasuk kasus `ESCALATED` & penugasan ulang), Data Operations, Reporting (tanpa akses Governance) |
| **Investigator** (`investigator`) | `investigator@fcip.id` | Dashboard, Alert Queue, Case Management (kasus non-`ESCALATED`), Reporting, pemeriksaan screening & graph (Read-Only) |
| **Analyst** (`analyst`) | `analyst@fcip.id` | Dashboard, pembaruan status Alert Queue (tanpa penugasan), pemeriksaan screening & graph (Read-Only); tanpa Case Management, Reporting, atau Data Operations |
| **Compliance Auditor** (`auditor`) | `auditor@fcip.id` | Pemeriksaan lintas modul secara Read-Only, screening/graph, & pembacaan Compliance Audit Log |
