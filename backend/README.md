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
  - `dataset_routes.py`: Deteksi dataset, quarantine baris upload, pemrosesan batch unified, entity resolution demo, party-risk/graph APIs, screening sintetis, monitoring skor, riwayat batch, dan generator data dummy.
  - `rule_routes.py`: Rule management Supabase serta evaluasi rule server-side dengan role authorization.
  - `predict_routes.py`: Inferensi prediksi transaksi tunggal real-time (`/api/predict`, `/api/predict/fraud`).
- **`services/`**:
  - `auth_service.py`: Token JWT HMAC-SHA256, decorator `@require_roles`, dan pencatatan audit log.
  - `ml_service.py`: Lazy loading & caching model AML/Fraud dengan resolusi fallback path otomatis.
  - `dataset_service.py`: Penggabungan data referensi, scoring batch, dan registry dataset staging.
  - `entity_resolution.py`, `party_risk.py`, `monitoring_rules.py`, `demo_compliance.py`: Logika demo deterministik untuk resolusi identitas, agregasi risiko, rule DSL, screening sintetis, dan distribusi skor.
  - `training_data.py`: Loader dataset relasional & perhitungan fitur historis transaksi bersama untuk pipeline training AML & Fraud.
  - `generate_training_dataset.py`: Generator dataset transaksi sintetis berlabel untuk training dan validasi alur model; bukan data untuk menyatakan performa produksi.
- **`aml/`**:
  - `random_forest.py`: Skema 46 fitur AML, preprocessing `prepare_aml_features`, dan tier risiko.
  - `train.py`: Skrip pelatihan ulang model Supervised Random Forest AML (`python -m backend.aml.train`).
- **`fraud/`**:
  - `isolation_forest.py`: Implementasi legacy `FraudIsolationForest`; artefak Fraud v3 aktif adalah Random Forest terawasi.
  - `detector.py`: Aturan heuristik fraud & skor anomali.
  - `processor.py`: Mesin validasi relasional 5 dataset, feature engineering, dan batch scoring ke Supabase PostgreSQL.
  - `train.py`: Skrip pelatihan ulang model supervised Random Forest Fraud (`python -m backend.fraud.train`).
- **`models/`**: Penyimpanan artefak model `.joblib` dan metrik evaluasi `.json` (`aml/` & `fraud/`).
- **`config/`**:
  - `paths.py`: Resolusi path terpusat relatif terhadap root proyek (`FRONTEND_DIR`, `ASSETS_DIR`, `MODELS_DIR`, `DATABASE_DIR`, `STAGING_DIR`) lengkap dengan fallback path.
  - `settings.py`: Pemuatan konfigurasi database dan kunci JWT dari `.env`.
- **`utils/`**:
  - `db.py`: Pengelola koneksi PostgreSQL / Supabase (`get_raw_connection`, `get_db_cursor`, `check_connection`).

---

## 🚀 Menjalankan Server & Training dari Backend

Seluruh perintah dapat dijalankan dari root proyek (maupun langsung terhadap file):

```bash
# Menjalankan server Flask
python -m backend.app
# atau
python backend/app.py

# Membuat dataset realistis sintetis v3 untuk demo
python -m backend.services.generate_realistic_training_dataset --fraud-label-mode behavioral_v3

# Melatih AML dan Fraud v3 (artefak versi sebelumnya tetap tersimpan)
python -m backend.aml.train --dataset FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv --artifact-suffix _v3
python -m backend.fraud.train --dataset FCIP_Transaction_SYNTHETIC_REALISTIC_V3_100000.csv --artifact-suffix _v3
```

Runtime demo menggunakan artefak model dan metrik v3 jika tersedia. Generator membuat label simulasi; metrik test menunjukkan konsistensi pada skenario sintetis, bukan validasi terhadap hasil investigasi atau akurasi pada transaksi nyata. Jangan menghapus artefak v1/v2 sebelum kebutuhan perbandingan/audit selesai.

## 🧪 Eksekusi Pengujian

```bash
python -X utf8 backend/login.py
```
