# Backend FCIP (Financial Crime Intelligence Platform)

Layanan backend Flask berbasis modular yang menyediakan REST API untuk autentikasi JWT, otorisasi berbasis peran (RBAC), deteksi kejahatan finansial secara real-time, pemrosesan dataset relasional, serta modul pelatihan model ML.

---

## 🏗️ Struktur Arsitektur Backend

- **`__init__.py`**: Penanda paket Python sehingga modul dapat dijalankan via `python -m backend.<modul>`.
- **`app.py`**: Entry point utama aplikasi Flask sekaligus server runner (`run_server()` pada `127.0.0.1:5001` atau env `FCIP_HOST`/`FCIP_PORT`). Mendaftarkan blueprint modular, CORS, dan batas payload upload (50 MB).
- **`login.py`**: Suite pengujian integrasi autentikasi & RBAC.
- **`routes/`**:
  - `auth_routes.py`: Login, sesi profil (`/api/auth/me`), cek ketersediaan nama/email registrasi (`/api/auth/check-availability`), registrasi, persetujuan/ubah role/status user oleh Admin, dan audit log.
  - `dashboard_routes.py`: Rendering halaman Jinja2, penyajian aset (`/static/*` & `/Assets/*`), statistik dashboard, stream alerts, manajemen kasus (`/api/cases/*` termasuk `/api/cases/investigators`), serta reporting (`/api/reporting/stats`, `/api/reporting/export`).
  - `dataset_routes.py`: Deteksi dataset, pemrosesan batch unified upload, riwayat batch, dan generator data dummy.
  - `predict_routes.py`: Inferensi prediksi transaksi tunggal real-time (`/api/predict`, `/api/predict/fraud`).
  - `monitoring_routes.py`: Kandidat entity resolution (`/api/entities/resolve`), pengelolaan dan pemeriksaan watchlist (`/api/screening/*`), serta graph transaksi (`/api/monitoring/graph`).
- **`services/`**:
  - `auth_service.py`: Token JWT HMAC-SHA256, decorator `@require_roles`, dan pencatatan audit log.
  - `ml_service.py`: Lazy loading & caching model AML/Fraud dengan resolusi fallback path otomatis.
  - `dataset_service.py`: Penggabungan data referensi, scoring batch, dan registry dataset staging.
  - `training_data.py`: Loader dataset relasional & perhitungan fitur historis transaksi bersama untuk pipeline training AML & Fraud.
- **`aml/`**:
  - `random_forest.py`: Skema 46 fitur AML, preprocessing `prepare_aml_features`, dan tier risiko.
  - `train.py`: Skrip pelatihan ulang model Supervised Random Forest AML (`python -m backend.aml.train`).
- **`fraud/`**:
  - `isolation_forest.py`: Implementasi `FraudIsolationForest` dengan kalibrasi probabilitas sigmoid.
  - `generate_training_data.py`: Generator benchmark transaksi sintetis berlabel untuk pipeline Fraud.
  - `detector.py`: Aturan heuristik fraud & skor anomali.
  - `processor.py`: Mesin validasi relasional 5 dataset, feature engineering, dan batch scoring ke MariaDB.
  - `train.py`: Skrip pelatihan ulang model Unsupervised Isolation Forest Fraud (`python -m backend.fraud.train`).
- **`models/`**: Penyimpanan artefak model `.joblib` dan metrik evaluasi `.json` (`aml/` & `fraud/`).
- **`config/`**:
  - `paths.py`: Resolusi path terpusat relatif terhadap root proyek (`FRONTEND_DIR`, `ASSETS_DIR`, `MODELS_DIR`, `DATABASE_DIR`, `STAGING_DIR`) lengkap dengan fallback path.
  - `settings.py`: Pemuatan konfigurasi database dan kunci JWT dari `.env`.
- **`utils/`**:
  - `db.py`: Pengelola koneksi MariaDB / MySQL (`get_raw_connection`, `get_db_cursor`, `check_connection`).

Entity resolution dan fuzzy screening hanya mengembalikan kandidat yang harus ditinjau manusia; tidak ada auto-merge atau keputusan sanksi otomatis. Watchlist tidak memiliki data seed dan harus diisi dari sumber resmi.

---

## 🚀 Menjalankan Server & Training dari Backend

Seluruh perintah dapat dijalankan dari root proyek (maupun langsung terhadap file):

```bash
# Menjalankan server Flask
python -m backend.app
# atau
python backend/app.py

# Melatih ulang model AML Random Forest
python -m backend.aml.train

# Melatih ulang model Fraud Isolation Forest
python -m backend.fraud.generate_training_data --rows 100000 --seed 42
python -m backend.fraud.train
```

Dataset ini hanya untuk demo dan evaluasi pola sintetis. Skor hasilnya bukan validasi terhadap fraud nyata atau dasar keputusan produksi.

## 🧪 Eksekusi Pengujian

```bash
python -X utf8 backend/login.py
```
