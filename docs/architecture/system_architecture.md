# Arsitektur Sistem Financial Crime Intelligence Platform (FCIP)

Dokumen ini menjelaskan rancangan arsitektur tingkat tinggi (high-level architecture), alur data inferensi Machine Learning, mekanisme Role-Based Access Control (RBAC), serta integritas basis data platform FCIP.

---

## 🏛️ Diagram Arsitektur Tingkat Tinggi

```
                  +-------------------------------------------------+
                  |         Browser Client (Jinja2/HTML/CSS/JS)     |
                  |                Frontend/pages/                  |
                  +-----------------------+-------------------------+
                                          |
                                HTTP / REST API (Port 5001)
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                            FCIP Modular Backend Flask                             |
|                                                                                   |
|  +-------------------+  +-------------------+  +-------------------+              |
|  |    auth_routes    |  | dashboard_routes  |  |   dataset_routes  |              |
|  +---------+---------+  +---------+---------+  +---------+---------+              |
|            |                      |                      |                        |
|            v                      v                      v                        |
|  +-------------------+  +-------------------+  +-------------------+              |
|  |   auth_service    |  |    ml_service     |  |  dataset_service  |              |
|  | (JWT HMAC-SHA256) |  | (RF Model Caching)|  | (Feature Enrich)  |              |
|  +---------+---------+  +---------+---------+  +---------+---------+              |
|            |                      |                      |                        |
|            v                      v                      v                        |
|  +-------------------+  +-------------------+  +-------------------+              |
|  |  Database Utility |  |  aml/random_forest|  |   fraud/detector  |              |
|  | (utils/db.py)     |  | (46 Feature Pipeline) (Heuristik & Aturan)              |
|  +---------+---------+  +---------+---------+  +-------------------+              |
+------------|----------------------|-----------------------------------------------+
             |                      |
             v                      v
+------------------------+  +-------------------------------------------------------+
|  Local MariaDB (3306)  |  |                 File System Repositories              |
|   financial_crime      |  |                                                       |
|                        |  | - backend/models/aml/ (Model .joblib & metrik)         |
| - users                |  | - database/dataset/ (Customer, Device, Account, TX)   |
| - transactions         |  | - database/dataset/transaction/staging_uploads/       |
| - alerts               |  +-------------------------------------------------------+
| - investigations       |
| - audit_logs           |
| - upload_batches       |
+------------------------+
```

---

## 🔄 Alur Scoring Transaksi (Inference Pipeline)

1. **Input Transaksi**: Transaksi diterima melalui endpoint `/api/predict` (real-time single) atau `/api/datasets/upload` (batch file).
2. **Pengayaan Fitur (Feature Enrichment)**:
   - Data nasabah, perangkat, merchant, dan rekening digabungkan berdasarkan ID relasi.
   - Fitur historis (frekuensi transaksi 1 jam, 24 jam, nominal akumulasi) dihitung secara run-time.
   - Fitur waktu (jam, hari dalam minggu, bulan) diekstraksi dari timestamp UTC.
3. **Inferensi Model Machine Learning**:
   - Skema 46 fitur (20 numerik, 26 kategorikal) dimasukkan ke dalam Pipeline Random Forest (`fcip_aml_random_forest_pipeline.joblib`).
   - Probabilitas kelas mencurigakan dihitung (`predict_proba`).
4. **Penetapan Tingkat Risiko (Risk Tiering)**:
   - Skor >= 0.80 -> **CRITICAL** (Merah Pekat)
   - Skor 0.60 - 0.79 -> **HIGH** (Merah Muda)
   - Skor 0.30 - 0.59 -> **MEDIUM** (Kuning)
   - Skor < 0.30 -> **LOW** (Biru/Hijau)
5. **Pencatatan Alerts**: Transaksi yang melampaui ambang batas batas peringatan disimpan ke database dan ditampilkan di antrean alert real-time.

---

## 🛡️ Sistem Otorisasi dan Keamanan (RBAC)

Autentikasi menggunakan JSON Web Token (JWT) yang ditandatangani menggunakan algoritma HMAC-SHA256 dengan secret key aman.

| Role | Izin Modul | Otoritas Endpoint |
|---|---|---|
| **admin** | Manajemen Pengguna & Persetujuan Akun | `/api/admin/*`, seluruh endpoint baca/tulis |
| **analyst** | Scoring & Pengunggahan Dataset | `/api/datasets/upload`, `/api/predict`, monitoring |
| **investigator** | Analisis Kasus & Pembuatan Laporan | `/api/cases`, pembacaan alert, investigasi |
| **supervisor** | Tinjauan Alert & Delegasi Kasus | Review alerts, persetujuan investigasi |
| **auditor** | Pemeriksaan Kepatuhan & Log Audit | `/api/audit-logs`, pemantauan read-only |

Seluruh endpoint sensitif dilindungi dengan decorator `@require_roles(*roles)` yang memeriksa token otentikasi di header `Authorization: Bearer <token>`.
