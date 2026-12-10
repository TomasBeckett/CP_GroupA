# Financial Crime Intelligence Platform (FCIP) - Indonesia

Platform intelijen kejahatan keuangan (**AML & Fraud Monitoring**) yang memadukan model **Random Forest v3** untuk AML dan Fraud, heuristik deteksi, manajemen investigasi kasus, kontrol akses berbasis peran (**RBAC**), dan pelaporan. Artefak v3 dievaluasi pada dataset sintetis; metriknya bukan bukti performa produksi.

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
│   ├── utils/                # Konektor PostgreSQL / Supabase (db.py)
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
│   ├── migrations/           # Skema database dan migration Supabase
│   ├── seeds/                # Skrip seeding data ke MariaDB
│   ├── schema_supabase.sql   # Skema bootstrap PostgreSQL / Supabase
│   ├── db.py                 # Utilitas database standalone untuk skrip seeding
│   ├── init_database.py      # Inisialisasi struktur tabel database
│   ├── import_fcip_data.py   # Impor data sintetis ke MariaDB
│   └── README.md
│
├── docs/                     # Dokumentasi arsitektur & laporan evaluasi model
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
- Proyek Supabase PostgreSQL, atau koneksi PostgreSQL kompatibel

### 2. Instalasi Dependensi & Konfigurasi Database
1. Instal paket Python:
   ```bash
   pip install -r requirements.txt
   ```
2. Jalankan `database/schema_supabase.sql` di Supabase SQL Editor untuk bootstrap skema.
3. Jalankan `database/migrations/002_demo_mvp.sql` untuk penyimpanan karantina dan monitoring rules demo.
4. Salin `.env.example` menjadi `.env` dan sesuaikan kredensial:
   ```ini
   DATABASE_URL=postgresql://postgres:<password>@<host>:5432/postgres?sslmode=require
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

### 4. Pelatihan Ulang Model ML (Opsional)
Dataset referensi dimuat secara dinamis via `backend/config/paths.py` (`database/dataset/` atau fallback `data/`):
```bash
# Buat dataset demo sintetis realistis v3
python -m backend.services.generate_realistic_training_dataset --fraud-label-mode behavioral_v3

# Latih AML dan Fraud v3; metrik/laporan train-validation-test disimpan terpisah
python -m backend.aml.train --dataset FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv --artifact-suffix _v3
python -m backend.fraud.train --dataset FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv --artifact-suffix _v3
```

Saat artefak v3 tersedia, aplikasi memakainya untuk inferensi AML dan Fraud serta menampilkan metrik v3. Dataset dan label v3 bersifat sintetis; hasil evaluasi tidak membuktikan performa pada transaksi nyata. Artefak versi lama dipertahankan sebagai cadangan/perbandingan.

### 5. Upload Dataset & Alur Kerja Operasional
1. **Data Operations → Unified Data Upload** (diakses oleh `admin`, `supervisor`, `auditor` — aksi upload diizinkan untuk `admin`, `analyst`, `supervisor`, `data_engineer`):
   - Unggah file transaksi CSV/Excel (`transaction_id`, `account_id`, kolom nominal, dan kolom waktu transaksi). Maksimal 5 file per batch (batas payload 50 MB).
   - File `Customer`, `Account`, `Device`, dan `Merchant` dapat disertakan untuk memperkaya 46 fitur relasional Fraud & AML.
   - Baris invalid dikarantina dengan alasan; baris valid tetap dinilai. Unduh karantina dari URL respons upload.
2. **Alert Queue & Case Management**:
   - Klik **Account ID** di **Alert Queue** untuk melihat detail investigasi akun dan membuat kasus (`+ Create Case`).
   - Pada **Case Management**, apabila seorang **Investigator** mengubah status kasus menjadi **ESCALATED**, kasus tersebut terkunci dari pengubahan Investigator dan **hanya Admin atau Supervisor** yang dapat mengubah status maupun menugaskan ulang ke Investigator lain dari database atau memilih `Unassigned` agar dapat diambil oleh penyelidik yang tersedia.
3. **Reporting & Governance**:
   - **Reporting**: Analisis cakupan Comprehensive, Fraud, AML, atau Cases beserta ekspor CSV.
   - **Governance**: Persetujuan registrasi akun baru, manajemen role/status user (khusus Admin), matriks **Access Review (RBAC)**, dan **Compliance Audit Log**.

### 6. Menjalankan Pengujian
```bash
# Pengujian autentikasi & RBAC end-to-end (terhadap server lokal aktif)
python -X utf8 tests/test_login.py

# Pengujian unit RBAC, case escalation, reporting, & upload (tanpa server eksternal)
python -m unittest tests.test_dashboard_actions tests.test_reporting tests.test_rbac_escalation_and_auth

# Uji MVP upload, resolusi, party risk, rules, screening, graph, dan monitoring
python -m pytest tests/test_dataset_upload_detection.py tests/test_party_risk.py tests/test_demo_compliance.py tests/test_monitoring_rules.py -q
```

### 7. Panduan Status Demo MVP

Lihat [panduan fitur dan endpoint demo](docs/documentation/DEMO_MVP_GUIDE.md) untuk
status D1, D2, D3, D4, D5, D6, D13, contoh request, serta batasan data sintetis.

---

## 👥 Pengguna Default & Role Autentikasi

Semua akun default menggunakan kata sandi: `Password123!`

| Role | Email Institusi | Hak Akses Utama |
|---|---|---|
| **Administrator** (`admin`) | `admin@fcip.id` | Akses penuh seluruh modul, persetujuan registrasi, manajemen role/user, reassignment kasus `ESCALATED` |
| **Supervisor** (`supervisor`) | `supervisor@fcip.id` | Dashboard, Alert Queue, Case Management (termasuk kasus `ESCALATED` & penugasan ulang), Data Operations, Reporting (tanpa akses Governance) |
| **Investigator** (`investigator`) | `investigator@fcip.id` | Dashboard, Alert Queue, Case Management (kasus non-`ESCALATED`), Reporting |
| **Analyst** (`analyst`) | `analyst@fcip.id` | Dashboard, Alert Queue |
| **Compliance Auditor** (`auditor`) | `auditor@fcip.id` | Pemeriksaan lintas modul secara Read-Only & pembacaan Compliance Audit Log |
