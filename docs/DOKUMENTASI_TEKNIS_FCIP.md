# CONFIDENTIAL · DOKUMENTASI TEKNIS · ARSITEKTUR & IMPLEMENTASI SISTEM

**Financial Crime Intelligence Platform (FCIP)**  
**Dokumentasi Teknis Arsitektur, Dual Machine Learning & Integrasi Basis Data v1.0.0**  

Spesifikasi teknis menyeluruh implementasi sistem pada repositori **CP_GroupA** (`https://github.com/TomasBeckett/CP_GroupA.git`), mencakup arsitektur modular Flask, pipeline deteksi Fraud (Isolation Forest 46 fitur relasional) & AML (Random Forest 46 fitur & 17 fitur), skema MariaDB, otorisasi RBAC JWT, serta kesesuaiannya terhadap dokumen kebutuhan fungsional FCIP-FRD Versi 0.9.

| Atribut Dokumen | Keterangan |
|---|---|
| **Disiapkan untuk** | Tim Penguji Capstone & Mitra Industri — UKDW × V-TEKI (Entitas Simulasi: PT Nusantara Digital Payment) |
| **Disiapkan oleh** | V-TEKI — PT Viktori Aksara Teknologi Indonesia (Tim Engineering FCIP Capstone) |
| **Repositori** | `https://github.com/TomasBeckett/CP_GroupA.git` |
| **Referensi** | FCIP-FRD Versi 0.9 (Financial Crime Intelligence Platform FRD) & Repositori `CP_GroupA` |
| **Tanggal** | 7 Desember 2026 |
| **Versi** | v1.0.0 (Baseline Dokumentasi Teknis `CP_GroupA`) |
| **Klasifikasi** | Confidential · Lingkungan Simulasi & Data Sintetis |

## Kontrol Dokumen

| Versi | Tanggal | Keterangan | Disusun oleh |
|---|---|---|---|
| v0.9 | Baseline FRD | Penyusunan Functional Requirements Document (FCIP-FRD v0.9 DRAFT) mencakup Domain D1–D15, 12 pola deteksi, 21 entitas data, dan 4 garis batas sistem. | Tim Penyusun FCIP-FRD (UKDW × V-TEKI) |
| v1.0.0 | 07 Des 2026 | Penyelarasan dokumentasi teknis terhadap kondisi aktual repositori Git `CP_GroupA` (`TomasBeckett/CP_GroupA`): Backend Flask Modular (`backend/app.py`, port 5001), Dual ML (Fraud Isolation Forest 46 Fitur & AML Random Forest 46/17 Fitur), 15 tabel MariaDB, RBAC JWT 5 peran, UI 8 template Jinja2 (6 menu sidebar aktif), prosedur instalasi dari `git clone`, dan hasil verifikasi pengujian aktual. | Tim Engineering FCIP (V-TEKI × UKDW) |

---

## 1. Gambaran Umum, Arsitektur Sistem & Pemetaan FCIP-FRD

Financial Crime Intelligence Platform (FCIP) pada repositori `CP_GroupA` (`https://github.com/TomasBeckett/CP_GroupA.git`) merupakan aplikasi pemantauan kejahatan finansial terpadu berbasis Python Flask, Scikit-Learn, dan MariaDB yang dirancang untuk mendeteksi indikasi Fraud dan Anti-Money Laundering (AML) secara paralel. Seluruh skenario, data transaksi, profil nasabah (entitas simulasi PT Nusantara Digital Payment), serta metrik evaluasi di dalam repositori ini sepenuhnya menggunakan data sintetis untuk keperluan proyek Capstone UKDW × V-TEKI dan tidak terhubung ke sistem perbankan produksi.

### 1.1 Arsitektur Modular Empat Lapisan & Aliran Data

Implementasi pada `CP_GroupA` disusun secara modular agar pemrosesan batch dataset, inferensi model Machine Learning, tata kelola akses (RBAC), dan antarmuka investigasi terpisah secara bersih ke dalam empat lapisan berikut:

1. **Presentation Layer (`Frontend/`, `Assets/`):** Menggunakan template Jinja2 (`Frontend/pages/base.html` serta 8 template halaman di `Frontend/pages/*.html`), stylesheet CSS modular (`Frontend/css/`), dan logika klien JavaScript (`Frontend/js/`) tanpa build-step eksternal. Sidebar navigasi menampilkan **6 menu utama** (`Dashboard`, `Alert Queue`, `Case Management`, `Data Operations`, `Reporting`, `Governance`), sementara rute `/rules` (`rule-management.html`) disembunyikan dari menu navigasi namun tetap dipertahankan rutenya. Autentikasi sesi disimpan di `localStorage`/`sessionStorage` (`fcip_token`, `fcip_user`) dan disinkronkan melalui mekanisme anti-flash RBAC (`data-fcip-role` pada elemen `<html>`) di `base.html` sebelum `DOMContentLoaded` agar navigasi tersaring sejak render awal.
2. **Application & REST API Layer (`backend/app.py`, `backend/routes/`):** Server Flask berjalan pada `http://127.0.0.1:5001` (dapat dikonfigurasi melalui `FCIP_HOST` dan `FCIP_PORT`) dengan batas payload unggahan 50 MB (`MAX_CONTENT_LENGTH = 50 * 1024 * 1024`) dan mengorganisasikan endpoint ke dalam empat Flask Blueprint: `auth_bp` (autentikasi, registrasi & administrasi user), `dashboard_bp` (halaman UI, health check, ringkasan eksekutif, alert queue, investigasi kasus, pelaporan), `dataset_bp` (unified upload, deteksi tipe dataset, riwayat batch & tutup dataset), serta `predict_bp` (inferensi single-transaction real-time AML & Fraud).
3. **Domain Services & Dual ML Engine (`backend/services/`, `backend/aml/`, `backend/fraud/`):** Menggunakan model Random Forest v3 untuk inferensi demo AML dan Fraud. AML memakai `backend/models/aml/fcip_aml_random_forest_pipeline_v3.joblib`; Fraud memakai `backend/models/fraud/fcip_fraud_isolation_forest_pipeline_v3.joblib` (nama artefak historis, algoritme di dalamnya supervised Random Forest). Kedua jalur memakai 46 fitur relasional dan pemilihan threshold dari validation. AML batch scoring, single-transaction inference, Fraud scoring, dan `/api/health` diarahkan ke v3 saat artefaknya tersedia. Model AML 17 fitur dan model versi lama tetap tersedia sebagai fallback, bukan target aktif saat v3 tersedia.

   **Batas evaluasi demo:** dataset v3 dan label Fraud-nya sintetis. Hasil train/validation/test membuktikan perilaku pada skenario generator, bukan performa pada kasus fraud/AML nyata atau hasil investigasi operasional.
4. **Persistence & Staging Layer (`database/schema.sql`, `backend/utils/db.py`):** Seluruh entitas operasional, prediksi, alert, kasus investigasi, akun pengguna, dan jejak audit disimpan pada MariaDB basis data `financial_crime` melalui PyMySQL dengan context manager `get_db_cursor` (commit/rollback otomatis). Berkas unggahan mentah, registri batch JSON (`dataset_registry.json`), dan fallback skor CSV (`data/fcip_scored_transactions.csv`) dibuat dan dikelola secara dinamis saat runtime di `database/dataset/transaction/staging_uploads/` serta `data/` (keduanya tidak diikutkan pada snapshot awal `git clone`).

> **Prinsip Batas Sistem FCIP (Selaras 4 Garis Batas FCIP-FRD v0.9):**
> - **Batas 1 — Deteksi -> Alert Only:** Pipeline ML (Random Forest & Isolation Forest) dan aturan heuristik berhenti pada pembuatan skor risiko serta entri alert; sistem tidak pernah memblokir, menahan, atau membekukan transaksi maupun akun secara otomatis.
> - **Batas 2 — Keputusan Manusia (Human-in-the-Loop):** Status investigasi, penugasan penyidik, pengambilalihan oleh Supervisor/Admin, pelepasan kasus ke antrean, serta penutupan alert/kasus hanya dapat dipicu secara sadar oleh operator terotorisasi.
> - **Batas 3 — Transparansi & Grounding Data:** Ringkasan metrik dan pelaporan (termasuk `sla_compliance_rate = "N/A"` pada `/api/reporting/stats`) disajikan sesuai fakta kolom yang benar-benar tersimpan di MariaDB tanpa angka fabrikasi (catatan: placeholder statis HTML di `reporting.html` sebelum API merespons masih mencantumkan nilai awal sebelum ditimpa respons API).
> - **Batas 4 — Pelaporan Internal Terbatas:** Modul Reporting hanya menghasilkan agregasi analitik dan ekspor CSV lokal untuk tinjauan internal; sistem tidak melakukan pengiriman otomatis laporan ke regulator eksternal (PPATK/OJK).

### 1.2 Pemetaan Implementasi Repositori terhadap FCIP-FRD (v0.9)

| No | Area / Domain FCIP-FRD v0.9 | Target Spesifikasi pada FRD | Status di `CP_GroupA` | Realisasi Aktual & Catatan Cakupan |
|---|---|---|---|---|
| 1 | D1 & D2: Auth, RBAC & Tata Kelola | Autentikasi terotorisasi, approval akun, 11 persona dengan pemisahan tugas (SoD) Maker ≠ Checker dan Audit Log. | Terimplementasi (5 Peran Inti) | JWT HMAC-SHA256 + scrypt hashing; 5 peran aktif (`admin`, `supervisor`, `investigator`, `analyst`, `auditor`); cek ketersediaan nama/email & registrasi `pending` → approval Admin; `audit_logs` aktif. |
| 2 | D3 & D4: Ingestion & Integritas Data | Unggah dataset multi-entitas, validasi skema, FK checks, idempotency, dan registrasi batch lintas 21 entitas (E01–E21). | Demo MVP (5 Entitas Inti + Karantina Baris) | `/api/datasets/unified-upload` dan `/api/datasets/detect` mengenali 5 jenis data inti. Baris transaksi bermasalah dipisahkan dari baris yang di-score; alasan dan data karantina disimpan di Supabase setelah `database/migrations/002_demo_mvp.sql` diterapkan. Staging file Vercel bersifat sementara. |
| 3 | D5 & D6: Dual ML & Rule Engine | Deteksi anomali & tipologi kejahatan finansial (12 pola P01–P12), skoring terkalibrasi, dan manajemen rule deteksi. | Dual ML v3 + Rule Management Demo | AML dan Fraud menggunakan model Random Forest v3 yang dilatih pada data sintetis. Halaman `/rules` mengambil rule dari Supabase; `/api/rules/evaluate` mengevaluasi kondisi terbatas server-side. Rule management demo belum menggantikan seluruh heuristik di pipeline scoring. |
| 4 | D7–D9: Alert Queue & Case Management | Triage alert terprioritas, eksklusivitas penanganan kasus (locking), eskalasi, pelepasan kasus, dan riwayat investigasi. | Terimplementasi Penuh (Inti) | Alert Queue per akun unik terindikasi, Case Management dengan proteksi baca-saja/lock milik orang lain, row lock `FOR UPDATE`, Takeover, penguncian kasus `ESCALATED` khusus Admin/Supervisor, dan `/release`. |
| 5 | D10–D12: Reporting, SLA & Audit | Laporan eksekutif, ekspor data, pelacakan SLA & jejak audit permanen. | Terimplementasi Sebagian | Halaman Reporting menyediakan ekspor CSV & metrik MariaDB. Backend mengembalikan `sla_compliance_rate = "N/A"` karena tabel `investigations` belum menyimpan tenggat/durasi penyelesaian terverifikasi. |
| 6 | D13–D15: Graph, Watchlist, AI Draft | Entity 360° & Relationship Graph visual, Watchlist Screening eksternal, serta AI Narrative Copilot (grounded draft). | Demo MVP Sebagian; AI Draft Belum Termasuk | `/api/transaction-graph` menyediakan relasi account-to-counterparty/merchant terbatas; `/api/screening` hanya membandingkan dengan watchlist sintetis; belum ada visualisasi multi-hop penuh atau integrasi sanksi/PEP eksternal. AI Narrative Copilot tidak termasuk demo ini. |

---

## 2. Implementasi Backend, Pipeline ML Dual-Model & Skema Basis Data

Bab ini menguraikan rincian teknis implementasi sisi server di dalam direktori `backend/`, pipeline pelatihan di `backend/aml/train.py` & `backend/fraud/train.py`, artefak model terlatih di `backend/models/`, dan struktur basis data relasional MariaDB pada `database/schema.sql`.

### 2.1 Rekayasa 46 Fitur Relasional, Varian 17 Fitur Batch & Pipeline Dual ML

Pipeline **Fraud (`FraudIsolationForest`)** dan pipeline **AML 46-fitur (`fcip_aml_random_forest_pipeline.joblib`)** mengonsumsi vektor fitur relasional yang identik sebanyak **46 fitur** (didefinisikan pada `backend/aml/random_forest.py` dan diimpor oleh `backend/fraud/isolation_forest.py` serta `backend/services/training_data.py`), terdiri atas **20 fitur numerik** dan **26 fitur kategorikal**:

- **20 Fitur Numerik:** `hour`, `day_of_week`, `log_amount_idr`, `fx_rate_reference`, `account_age_days`, `customer_tenure_days`, `customer_kyc_completeness_score`, `device_age_days`, `merchant_age_days`, `merchant_outlet_count`, `prior_tx_count_1h`, `prior_tx_count_24h`, `prior_amount_idr_1h`, `prior_amount_idr_24h`, `prior_in_amount_idr_24h`, `prior_out_amount_idr_24h`, `minutes_since_previous_tx`, `customer_record_available_at_tx`, `device_seen_before_tx`, dan `merchant_opened_before_tx`.
- **26 Fitur Kategorikal:** `direction`, `currency_original`, `channel`, `transaction_type`, `counterparty_country`, `source_system_code`, `account_type`, `account_currency`, `account_owner_type`, `customer_occupation`, `customer_income_band`, `customer_nationality`, `customer_kyc_status`, `customer_status`, `device_type`, `device_os_family`, `device_app_version`, `device_is_emulator_flag`, `device_is_rooted_flag`, `device_specificity_flag`, `merchant_mcc`, `merchant_mcc_description`, `merchant_volume_band`, `merchant_ticket_band`, `merchant_operating_hours`, dan `merchant_mcc_flag`.

Untuk mencegah kebocoran label (*data leakage*) saat pelatihan (`backend/services/training_data.py`), histori *prior window* (`1h` & `24h`) dan usia entitas dihitung secara kronologis menggunakan `np.searchsorted` ketat sebelum waktu transaksi (`_tx_time`), sedangkan `EXCLUDED_AML_COLUMNS` (25 kolom seperti `transaction_id`, `account_id`, `synthetic_pattern`, `scenario_label`, `aml_label`, `risk_score`, `prediction`) dibuang oleh `prepare_aml_features()`.

Sementara itu, pada **jalur batch AML** (`backend/services/dataset_service.py`), ketika artefak sekunder `backend/models/aml/aml_random_forest_pipeline.joblib` tersedia, `ml_service.get_models()` memuatnya sebagai `_AML_MODEL` sehingga skoring batch menggunakan **17 fitur tingkat transaksi** hasil `prepare_aml_features()` (`9` numerik: `amount_original`, `amount_idr`, `fx_rate_reference`, `lag_days`, `transaction_hour`, `transaction_dayofweek`, `transaction_month`, `business_dayofweek`, `business_month`; dan `8` kategorikal: `source_system_code`, `direction`, `currency_original`, `channel`, `transaction_type`, `counterparty_country`, `status_from_source`, `late_arrival_flag`).

> **Rumus Kalibrasi Skor, Klasifikasi Risiko & Aturan Heuristik `FraudDetector`:**
> - **Kalibrasi Fraud Isolation Forest:** Skor mentah `decision_function(X)` diubah ke probabilitas `[0.0001, 0.9999]` memakai fungsi sigmoid logistik: `risk = clip(1 / (1 + exp(12.0 * raw)), 0.0001, 0.9999)`. Titik batas anomali `raw = 0.0` memetakan ke probabilitas `0.50` (50%); ambang biner `predict()` adalah `risk >= 0.50`.
> - **4 Tingkat Risiko (`compute_risk_level`):** `CRITICAL` (`>= 0.80`), `HIGH` (`0.60 – 0.7999`), `MEDIUM` (`0.30 – 0.5999`), dan `LOW` (`< 0.30`). Nilai `threshold` default pada endpoint `/api/predict`, `/api/predict/fraud`, dan batch `processor.py` adalah `0.50`.
> - **Heuristik `FraudDetector` (`backend/fraud/detector.py`):** Mendeteksi `RULE_CTR_LARGE_AMOUNT` (`>= Rp 500.000.000`, bobot `+0.40`), `RULE_HIGH_VALUE` (`>= Rp 100.000.000`, `+0.25`), `RULE_DEVICE_EMULATOR` (`+0.35`), `RULE_DEVICE_ROOTED` (`+0.30`), `RULE_UNUSUAL_HOURS` (pukul `01:00–04:00`), dan `RULE_STRUCTURING_PATTERN` (`+0.35`) dengan skor dasar `0.05` dan batas maksimum `0.99`. Pada `processor.py`, skor akhir transaksi diambil dari `max(ml_score, rule_score)` dan status `SUSPICIOUS` ditetapkan bila `score >= threshold` atau `len(rules) > 0`.

Tabel berikut merangkum spesifikasi teknis dan metrik evaluasi aktual dari artefak model yang tersimpan di `backend/models/aml/fcip_model_metrics.json`, `backend/models/aml/AML_RANDOM_FOREST_METRICS.json`, dan `backend/models/fraud/fcip_fraud_metrics.json`:

| No | Dimensi Evaluasi / Parameter | AML Utama (46 Fitur) | AML Batch Sekunder (17 Fitur) | Fraud Model (Isolation Forest 46 Fitur) |
|---|---|---|---|---|
| 1 | Kelas & Paradigma | `RandomForestClassifier` (Supervised) | `RandomForestClassifier` (Supervised) | `FraudIsolationForest` (Unsupervised) |
| 2 | Parameter / Skema Fitur | `n_estimators=150`, `max_depth=10`, `min_samples_split=10`, `min_samples_leaf=4`, `class_weight='balanced'` | 17 fitur transaksi (9 numerik, 8 kategorikal) sebelum one-hot encoding, `threshold=0.5`, `random_state=42` | `n_estimators=200`, `contamination=0.05`, `max_samples='auto'`, `calibration_slope=12.0` |
| 3 | Komposisi Dataset Uji | Train: 76.265 baris · Test: 19.067 baris (Split kronologis 80/20) | Dataset: 22.500 baris (Train: 18.000 · Test: 4.500) | Train: 80.000 baris · Test: 20.000 baris (Periode uji `2026-05-17` s/d `2026-09-20`) |
| 4 | ROC-AUC / PR-AUC (Test) | ROC-AUC: `0.8458` · PR-AUC: `0.5292` (Train ROC-AUC: `0.8976`, gap `0.0518`) | ROC-AUC: `0.9331` · Akurasi global: `0.9058` | ROC-AUC: `0.4782` · PR-AUC: `0.0959` (Benchmark tanpa label saat fit) |
| 5 | Performa Kelas NORMAL | Precision: `0.9617` · Recall: `0.8372` · F1: `0.8952` (n=17.056) · Akurasi global `0.8246` | Precision: `0.5635` · Recall: `0.6740` · F1: `0.6138` (n=500) | Precision: `0.8989` · Recall: `0.9483` · F1: `0.9229` (n=17.991) |
| 6 | Performa Kelas SUSPICIOUS | Precision: `0.3419` · Recall: `0.7176` · F1: `0.4632` (n=2.011) | Precision: `0.9582` · Recall: `0.9348` · F1: `0.9463` (n=4.000) | Precision: `0.0881` · Recall: `0.0448` · F1: `0.0594` (n=2.009) |
| 7 | Artefak Model Tersimpan | `backend/models/aml/fcip_aml_random_forest_pipeline.joblib` (8,58 MB) | `backend/models/aml/aml_random_forest_pipeline.joblib` (5,22 MB) | `backend/models/fraud/fcip_fraud_isolation_forest_pipeline.joblib` (2,46 MB) |

### 2.2 Katalog Endpoint REST API Backend Flask

Seluruh komunikasi antara antarmuka klien dan server dilayani oleh `backend/app.py` melalui empat Flask Blueprint (`auth_bp`, `dashboard_bp`, `dataset_bp`, `predict_bp`):

| No | Method & Endpoint | Blueprint | Otorisasi / Guard | Fungsi & Perilaku Aktual |
|---|---|---|---|---|
| 1 | `GET /api/auth/config` · `POST /api/auth/login` · `GET /api/auth/me` · `GET /api/auth/check-availability` · `POST /api/auth/register` | `auth_bp` | Publik (login/register/check-availability) & Bearer JWT (`/me`) | Konfigurasi `local_jwt`, validasi kredensial & kecocokan role (`403 ROLE_MISMATCH`), cek duplikasi nama/email, registrasi status `pending`. |
| 2 | `GET /api/admin/users` · `POST /api/admin/users/<id>/approve` · `POST /api/admin/users/<id>/role` · `POST /api/admin/users/<id>/status` · `GET /api/audit-logs` | `auth_bp` | `@require_roles("admin")` & `@require_roles("auditor", "admin", "supervisor")` | Manajemen pengguna, approval registrasi `pending`, ubah role/status user, dan pembacaan hingga 100 log audit terbaru. |
| 3 | `GET /api/health` · `GET /api/summary` · `GET /api/dashboard/summary` · `GET /api/model-metrics` · `GET /api/fraud-metrics` | `dashboard_bp` | Terbuka (telemetry & metrics) | Status koneksi MariaDB, kesiapan model AML & Fraud, ringkasan agregat portofolio per batch (`upload_id`) & fallback CSV, serta pembacaan metrik JSON. |
| 4 | `GET /api/alerts` · `GET /api/alerts/critical-accounts` (alias `/api/alerts/accounts`) · `GET /api/alerts/critical-accounts/export` · `GET /api/accounts/<id>/detail` · `POST /api/alerts/<id>/status` | `dashboard_bp` | Publik (`GET`) · `POST /status`: `@require_roles("admin", "analyst", "investigator", "supervisor")` | Streaming alert teragregasi per akun unik, ekspor CSV akun kritis, profil investigasi lengkap akun, dan pembaruan status alert. |
| 5 | `GET /api/cases` · `GET /api/cases/<id>` · `GET /api/cases/investigators` · `POST /api/cases` (alias `/api/cases/create`) · `POST /api/cases/<id>/update` · `POST /api/cases/<id>/release` | `dashboard_bp` | `GET /cases*` menolak `analyst` (403); `/investigators`: `admin, investigator, supervisor, auditor`; mutasi `POST`: `admin, investigator, supervisor` (`/create` juga izinkan `analyst`) | Daftar & detail kasus, daftar investigator aktif, pembuatan kasus dari alert prioritas tertinggi, pembaruan dengan `FOR UPDATE` + cek `409 stale_data`/`assignee_conflict`, kunci status `ESCALATED` khusus Admin/Supervisor, serta `/release`. |
| 6 | `GET /api/reporting/stats` · `GET /api/reporting/export` | `dashboard_bp` | Menolak `analyst` (`403`) bila token dikirim | Statistik portofolio & ekspor CSV terfilter (`type`, `risk`, `window`). Mengembalikan `sla_compliance_rate = "N/A"`. |
| 7 | `GET /api/datasets` · `GET /api/datasets/recent` (alias `/api/data-operations/recent-datasets`, `/api/datasets/active`) · `GET /api/datasets/history` · `POST /api/datasets/detect` · `POST /api/datasets/process` · `POST /api/datasets/upload` · `POST /api/datasets/unified-upload` · `GET/POST /api/dummy/generate` · `POST /api/fraud/upload` · `POST /api/fraud/process` · `GET /api/fraud/batches` · `POST /api/datasets/<id>/close` | `dataset_bp` | `upload` & `unified-upload` cek peran (`admin, analyst, supervisor, data_engineer`) bila token ada; `/fraud/upload` cek peran non-`investigator`/`auditor` | Deteksi tipe & validasi kolom hingga 5 berkas (`.csv`/`.xlsx`/`.xls`, maks 50 MB), eksekusi paralel AML + Fraud, riwayat & penutupan batch (`CLOSED`), dan generator data dummy. |
| 8 | `POST /api/predict` · `POST /api/predict/fraud` | `predict_bp` | Validasi JSON & `threshold` `[0..1]` | Skoring tunggal real-time AML Random Forest (46 fitur) & Fraud Isolation Forest (46 fitur) dengan konversi otomatis `amount_idr` → `log_amount_idr`. |

### 2.3 Skema Basis Data Relasional MariaDB (`financial_crime`)

Basis data MariaDB (default `localhost:3306`, skema `financial_crime`, engine `InnoDB` charset `utf8mb4_unicode_ci`) didefinisikan dalam `database/schema.sql` dan terdiri atas **15 tabel relasional**:

| No | Nama Tabel | Primary Key | Relasi Foreign Key & Indeks Kunci | Peran Operasional |
|---|---|---|---|---|
| 1 | `customers` | `customer_id` | Indeks: `customer_status`, `kyc_status`, `scenario_label` | Profil nasabah, pekerjaan, rentang penghasilan, status KYC, dan skor kelengkapan KYC. |
| 2 | `accounts` | `account_id` | FK `customer_id` → `customers` (`ON DELETE SET NULL`) | Rekening/dompet digital nasabah, mata uang, tanggal buka/tutup, serta saldo snapshot. |
| 3 | `devices` | `device_id` | Indeks: `device_type`, `(is_emulator_flag, is_rooted_flag)` | Atribut perangkat nasabah termasuk OS, versi aplikasi, serta penanda emulator dan perangkat rooted. |
| 4 | `merchants` | `merchant_id` | Indeks: `mcc`, `status` | Data merchant termasuk kode MCC, deskripsi usaha, jam operasi deklarasi, dan `outlet_count`. |
| 5 | `counterparties` | `counterparty_id` | Indeks: `counterparty_country` | Data pihak lawan transaksi beserta negara asal dan klasifikasi risiko awal. |
| 6 | `transactions` | `transaction_id` | FK `account_id` (`CASCADE`), `counterparty_id`/`device_id`/`merchant_id` (`SET NULL`); Indeks waktu & `batch_id` | Tabel fakta transaksi inti (`amount_original`, `amount_idr`, `channel`, `transaction_type`, `batch_id`, `lag_days`). |
| 7 | `aml_predictions` | `prediction_id` | FK `transaction_id` → `transactions` (`CASCADE`) | Hasil inferensi model AML Random Forest (`prediction`, `risk_score`, `risk_level`, `model_version`). |
| 8 | `fraud_predictions` | `prediction_id` | FK `transaction_id` → `transactions` (`CASCADE`) | Hasil inferensi Isolation Forest & heuristik (`anomaly_score`, `risk_score`, `risk_level`, `rules_triggered`). |
| 9 | `alerts` | `alert_id` | FK `account_id` → `accounts` & `transaction_id` → `transactions` (`CASCADE`); indeks komposit prioritas & batch | Antrean alert terprioritas (`alert_type`, `detection_type`, `priority`, `risk_score`, `status`, `assignee`, `is_latest`). |
| 10 | `investigations` | `case_id` | Indeks: `status`, `risk`, `assignee` (terkait `alert_id` & `account_id`) | Register kasus investigasi (`status`, `assignee`, `exposure`, `disposition`, `notes`, `sla`, `updated_at`). *(Catatan: `dashboard_routes.py` juga merujuk kolom `detection_type`, `priority`, `related_alert_ids` pada query kasus).* |
| 11 | `upload_batches` | `batch_id` | Indeks: `upload_type` | Metadata batch unggahan CSV/XLSX (`total_rows`, `predicted_suspicious`, `fraud_status`, `aml_status`, `overall_status`). |
| 12 | `upload_errors` | `error_id` (AI) | FK `batch_id` → `upload_batches` (`CASCADE`) | Log baris gagal saat proses validasi maupun ingesti batch dataset. |
| 13 | `users` | `user_id` | `UNIQUE email` | Akun pengguna platform (`role`, `status`, `password_hash` scrypt, `mfa_enabled`, `last_login`). |
| 14 | `audit_logs` | `log_id` (AI) | `event_time` (`current_timestamp`) | Jejak audit permanen aktivitas login, registrasi, approval admin, perubahan role/kasus, dan penutupan dataset. |
| 15 | `model_versions` | `model_id` | PK `model_id` (seed `AML_RF_V1`, `FRAUD_IF_V1`) | Registri versi model beserta metadata `file_path` dan `metrics_json`. *(Catatan: seed `FRAUD_IF_V1` pada `schema.sql` masih merujuk path legacy, sementara runtime menggunakan `backend/models/fraud/fcip_fraud_isolation_forest_pipeline.joblib`).* |

---

## 3. Antarmuka Frontend, Keamanan RBAC & Verifikasi Pengujian

### 3.1 Arsitektur Halaman Frontend & Alur Kerja Operasional

Seluruh 8 template halaman di `Frontend/pages/` mewarisi kerangka `base.html`, menggunakan utilitas API terpusat di `Frontend/js/api.js`, manajemen shell/RBAC di `Frontend/js/global.js`, serta sinkronisasi selector dataset aktif di `Frontend/js/dataset-context.js`.

- **Navigasi Sidebar Aktual:** Menampilkan **6 tautan utama** (`Dashboard`, `Alert Queue`, `Case Management`, `Data Operations`, `Reporting`, `Governance`). Tautan **Rule Management** sengaja disembunyikan dari sidebar sesuai arahan di `base.html` baris 234, meski rute `/rules` tetap dapat diakses langsung oleh `admin`, `supervisor`, dan `auditor`.
- **Case Locking, Eskalasi & Pelepasan Kasus (`case-management.js` & `dashboard_routes.py`):**
  1. Saat investigator membuka modal kasus non-`CLOSED` yang sedang ditangani investigator lain, antarmuka otomatis beralih ke **Mode Read-Only** disertai peringatan.
  2. Apabila status kasus adalah **`ESCALATED`**, form terkunci untuk `investigator` dan backend (`POST /api/cases/<id>/update` & `/release`) menolak dengan HTTP `403`. Hanya **`admin`** dan **`supervisor`** yang dapat mengubah status atau menugaskan ulang kasus ke investigator aktif dari database (`/api/cases/investigators`) atau ke `Unassigned`.
  3. Di sisi backend, mutasi mengunci baris dengan `SELECT ... FOR UPDATE` dan memvalidasi stempel waktu `expected_updated_at` (mengembalikan HTTP `409 stale_data` jika ada perubahan paralel).
  4. Investigator pemilik kasus (untuk kasus non-`ESCALATED`) maupun Admin/Supervisor dapat melepas kasus kembali ke antrean `Unassigned` via `POST /api/cases/<id>/release` dengan alasan wajib minimal 5 karakter.
- **Pelaporan Terfilter & Transparansi Metrik (`reporting.html`, `reporting.js` & `/api/reporting/*`):** Halaman Reporting menyajikan bagian Executive Summary, Fraud Report, AML Report, dan Investigation Report beserta kontrol filter (`Report Type`, `Risk Threshold`, `Observation Window`) dan tombol `Export CSV Report`. Backend `/api/reporting/stats` selalu mengembalikan `sla_compliance_rate = "N/A"` karena kolom tenggat SLA terverifikasi belum tersedia di skema `investigations`. *(Catatan teknis: `reporting.js` saat ini mengirim parameter `type` dan `risk` ke `/api/reporting/export`, sedangkan pemanggilan `/api/reporting/stats` masih menggunakan URL tanpa query filter dan HTML placeholder awalnya memuat teks statis `94.8%` sebelum ditimpa oleh respons API).*

| No | Rute URL & Template | Skrip JS Utama | Peran Diizinkan (UI) | Kapabilitas Utama Halaman |
|---|---|---|---|---|
| 1 | `/` atau `/dashboard` (`dashboard.html`) | `dashboard.js` | Semua 5 Peran | Ringkasan eksekutif Dual Monitoring (Fraud kiri, AML kanan), dual dataset selector aktif, KPI portofolio, dan banner Mode Read-Only untuk Auditor. |
| 2 | `/alerts` (`alert-queue.html`) | `alert-queue.js` | Semua 5 Peran | Stream akun unik terindikasi mencurigakan (Fraud & AML), filter prioritas/tipe/penyelidik/status, panel full-page investigasi akun, pembuatan kasus (`+ Create Case`), serta ekspor CSV. |
| 3 | `/alerts/detail` (`alert-detail.html`) | `alert-detail.js` | Semua 5 Peran | Terminal investigasi detail per alert/transaksi: skor risiko, faktor pemicu, grafik pola transaksi, profil subjek, dan aksi eskalasi/EDD/STR. |
| 4 | `/cases` (`case-management.html`) | `case-management.js` | `admin`, `investigator`, `supervisor`, `auditor` | Register kasus MariaDB, modal edit dengan proteksi Read-Only milik orang lain & kunci `ESCALATED`, fitur Ambil Alih, penugasan ulang (Admin/Supervisor), serta Lepas Kasus ke antrean. |
| 5 | `/rules` (`rule-management.html` — tersembunyi dari sidebar) | `rule-management.js` | `admin`, `supervisor`, `auditor` | Pustaka 6 aturan deteksi lokal sisi klien beserta toggle aktivasi dan modal tambah aturan lokal. |
| 6 | `/operations` atau `/data-operations` (`data-operations.html`) | `data-operations.js` | `admin`, `supervisor`, `auditor` | Tab 1 Unified Data Upload (dropzone multi-file CSV/XLSX maks 5 file / 50 MB dengan auto-deteksi 5 entitas, checklist FK, riwayat 10 kolom); Tab 2 Interactive Model Inference. |
| 7 | `/reporting` (`reporting.html`) | `reporting.js` | `admin`, `investigator`, `supervisor`, `auditor` | Laporan Executive Summary, Fraud, AML, Case Investigation, `SLA Compliance = N/A` dari API, dan Export CSV Report. |
| 8 | `/governance` (`governance.html`) | `governance.js` | `admin`, `auditor` | Administrasi pengguna (persetujuan registrasi `pending`, ubah role/status), matriks RBAC 5 peran, dan Compliance Audit Log (ekspor CSV hingga 100 entri dari backend). |

### 3.2 Mekanisme Autentikasi JWT, Matriks RBAC & Anti-Flash UI

Autentikasi pada `backend/services/auth_service.py` menerbitkan token gaya JWT beralgoritma `HS256` (`HMAC-SHA256`) dengan masa berlaku default `86.400` detik (24 jam), memuat klaim `sub`, `email`, `role`, `name`, `iat`, dan `exp`. Kata sandi pengguna di-hash menggunakan Werkzeug `scrypt`. Pada `base.html`, skrip sinkron di `<head>` membaca sesi dari `localStorage`/`sessionStorage`, menetapkan atribut `data-fcip-role` pada `<html>`, menyaring menu sidebar melalui CSS sebelum `DOMContentLoaded`, dan mengalihkan (`window.location.replace('/dashboard')`) jika peran mencoba membuka rute terlarang.

| No | Kode Role | Label Antarmuka | View Diizinkan (UI) | Kewenangan Operasional & Backend |
|---|---|---|---|---|
| 1 | `admin` | `Administrator` | Semua view (`dashboard`, `alerts`, `cases`, `rules`, `operations`, `reporting`, `governance`) | Akses penuh administrasi user (`/api/admin/users/*`), audit log, mutasi kasus (termasuk `ESCALATED` & penugasan ulang), upload dataset, dan pelaporan. |
| 2 | `supervisor` | `Supervisor` | `dashboard`, `alerts`, `cases`, `rules`, `operations`, `reporting` | Pengawasan investigasi, berwenang mengambil alih, mengubah, atau menugaskan ulang kasus `ESCALATED`, upload dataset di Data Operations, baca `/api/audit-logs`, serta pelaporan. |
| 3 | `investigator` | `Investigator` | `dashboard`, `alerts`, `cases`, `reporting` | Investigasi alert & kasus, pembaruan kasus non-`ESCALATED` miliknya, pelepasan kasus sendiri (`/release`), dan akses Reporting. Ditolak saat upload dataset (`403`). |
| 4 | `analyst` | `Analyst` | `dashboard`, `alerts` | Triage Alert Queue, pembaruan status alert, dan eskalasi alert menjadi kasus (`+ Create Case`). Ditolak pada `/api/cases`, `/api/cases/<id>`, `/api/reporting/*`, dan `/api/admin/*` (`403`). |
| 5 | `auditor` | `Compliance Auditor` | Semua view (Mode Read-Only) | Membaca `/api/audit-logs` dan meninjau seluruh modul dengan banner `#auditorBanner`; kontrol mutasi UI dinonaktifkan dan endpoint mutasi RBAC backend menolak dengan HTTP `403`. |

**Akun Default Simulasi (Seeder pada `database/schema.sql`, sandi default `Password123!`):**
- `admin@fcip.id` (`admin`) · `supervisor@fcip.id` (`supervisor`) · `investigator@fcip.id` (`investigator`) · `analyst@fcip.id` (`analyst`) · `auditor@fcip.id` (`auditor`).

> **Catatan Hardening Keamanan (Lingkungan Simulasi vs Produksi):**
> 1. **Fallback Kata Sandi Demo:** Pada `backend/routes/auth_routes.py` (baris 65–66), terdapat kondisi darurat demo (`if not pwd_valid and password == "Password123!": pwd_valid = True`) agar akun simulasi mudah diuji. Wajib dihapus sebelum penerapan produksi.
> 2. **Kunci JWT & Header CORS:** Nilai default `SECRET_KEY` di `backend/config/settings.py` dan header `Access-Control-Allow-Origin: *` di `backend/app.py` wajib diganti dengan secret acak kuat di `.env` serta pembatasan origin spesifik.
> 3. **Cakupan Guard RBAC API:** Endpoint `/api/admin/*`, `/api/audit-logs`, `/api/cases/*`, `/api/alerts/<id>/status`, dan `/api/reporting/*` telah menerapkan guard peran. Sebagian endpoint baca publik (`/api/summary`, `/api/alerts`, `/api/accounts/<id>/detail`) serta `/api/datasets/unified-upload` saat tanpa header `Authorization` masih mengizinkan akses terbuka untuk kebutuhan demo/uji lokal.

### 3.3 Verifikasi Pengujian & Prosedur Menjalankan Sistem (Fresh Clone GitHub)

Hasil eksekusi verifikasi langsung terhadap basis kode repositori `CP_GroupA`:

1. **Suite Unit Test `unittest` (`python -m unittest tests.test_dataset_service_aml tests.test_dataset_upload_detection tests.test_fraud_processor_features -v`):**
   - Sebanyak **16 kasus uji** (`test_dataset_service_aml.py`: 3 uji, `test_dataset_upload_detection.py`: 7 uji, `test_fraud_processor_features.py`: 6 uji) berjalan dalam **2,106 detik** dan seluruhnya berstatus **`OK`** tanpa memerlukan server MariaDB aktif.
2. **Suite Uji Fungsional Bermock (Gaya Pytest):**
   - Lima berkas uji di `tests/` (`test_dashboard_actions.py`: 5 metode, `test_reporting.py`: 4 metode, `test_rbac_escalation_and_auth.py`: 5 metode, `test_alert_queue_priorities.py`: 3 metode, `test_dashboard_summary.py`: 3 metode) berisi total **20 metode `test_*`** dengan mock database & auth. Seluruh **20/20 metode lulus (`passed=20, failed=0`)** saat dieksekusi melalui runner Python (catatan: paket `pytest` tidak tercantum di `backend/requirements.txt` dan belum terpasang di interpreter sistem uji, serta kelas pengujian tersebut tidak mewarisi `unittest.TestCase`).
3. **Skrip Uji Integrasi Database (`tests/test_login.py` / `backend/login.py` & `tests/test_critical_accounts_e2e.py`):**
   - `tests/test_login.py` mengeksekusi `from backend.login import *` di level modul dan menguji 9 tahapan end-to-end dengan Flask `test_client()` terhadap MariaDB `localhost:3306` (`financial_crime`). Pada pengujian di lingkungan terisolasi tanpa koneksi MariaDB aktif, tahap 1 (`GET /api/health` HTTP 200 dengan model AML & Fraud siap serta 46 fitur) dan tahap 2 (`GET /api/auth/config` mode `local_jwt`) berhasil, sedangkan tahap login (`POST /api/auth/login`) dan uji E2E memerlukan server MariaDB `localhost:3306` yang aktif dan telah mengimpor `database/schema.sql`. *(Catatan: karena `tests/test_login.py` langsung mengeksekusi login saat diimpor, jalankan unit test per modul atau menggunakan `pytest` dibanding `unittest discover` bila MariaDB belum aktif).*

**Prosedur Instalasi & Menjalankan dari Fresh Clone (`https://github.com/TomasBeckett/CP_GroupA.git`):**
1. Clone repositori dan masuk ke direktori proyek:
   - `git clone https://github.com/TomasBeckett/CP_GroupA.git`
   - `cd CP_GroupA`
2. Pasang dependensi Python dari root repositori:
   - `pip install -r backend/requirements.txt`
3. Siapkan konfigurasi & basis data lokal:
   - Salin `.env.example` menjadi `.env` dan sesuaikan `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, serta `SECRET_KEY`.
   - Pastikan MariaDB/MySQL aktif di port `3306`, buat database `financial_crime`, lalu impor `database/schema.sql` (atau jalankan `python database/init_database.py`).
4. Jalankan server backend dari root proyek:
   - `python -m backend.app` atau `python backend/app.py`
   - Buka `http://127.0.0.1:5001/`, masuk menggunakan akun default (mis. `admin@fcip.id` / `Password123!`), lalu unggah dataset sampel dari `database/dataset/sample/` atau dataset relasional di `database/dataset/` melalui **Data Operations -> Unified Data Upload** (direktori `database/dataset/transaction/staging_uploads/` dan `data/` akan dibuat otomatis saat upload/scoring pertama kali).

---

## Lampiran: Inventaris Struktur Repositori Git `CP_GroupA`

Tabel berikut membedakan secara jelas berkas yang **tersedia langsung setelah `git clone https://github.com/TomasBeckett/CP_GroupA.git`** serta direktori yang **terbentuk secara dinamis saat runtime** (diabaikan oleh `.gitignore`):

| Folder | Berkas Utama (Tracked di Git) | Isi, Tanggung Jawab & Catatan Runtime |
|---|---|---|
| `(root)` | `.env.example`, `.gitignore`, `README.md` | Contoh variabel lingkungan (`.env` dibuat lokal), aturan pengabaian Git, dan panduan utama proyek. |
| `Assets/` | `Logo V-TEKI HD.png` | Aset logo resolusi tinggi untuk layar autentikasi (`/Assets/<filename>`). |
| `backend/` | `app.py`, `login.py`, `requirements.txt`, `README.md`, `__init__.py` | Entry point aplikasi Flask (port 5001, batas unggah 50 MB, 4 blueprint), modul uji integrasi `login.py`, dan daftar dependensi Python. |
| `backend/aml/` | `random_forest.py`, `train.py`, `__init__.py` | Konstanta 46 fitur (20 numerik, 26 kategorikal), `EXCLUDED_AML_COLUMNS`, `compute_risk_level()`, `prepare_aml_features()`, dan skrip pelatihan `python -m backend.aml.train`. |
| `backend/fraud/` | `isolation_forest.py`, `detector.py`, `processor.py`, `train.py`, `__init__.py` | Pipeline inferensi Fraud aktif memakai model Random Forest v3; modul `isolation_forest.py` tetap menjadi kompatibilitas/legacy, aturan heuristik `FraudDetector` tetap berjalan, dan `train.py` melatih model supervised. |
| `backend/routes/` | `auth_routes.py`, `dashboard_routes.py`, `dataset_routes.py`, `predict_routes.py` | Endpoint REST API autentikasi/RBAC, halaman & operasi dashboard/alert/kasus/reporting, unified upload dataset, serta prediksi tunggal. |
| `backend/services/` | `auth_service.py`, `dataset_service.py`, `ml_service.py`, `training_data.py` | Layanan JWT HS256 & `@require_roles`, manajemen staging & dataset registry, caching model `.joblib`, skoring batch, dan enrichment 46 fitur untuk training. |
| `backend/config/` & `backend/utils/` | `paths.py`, `settings.py`, `db.py` | Resolusi path lintas direktori dengan fallback, pembacaan `.env`, dan context manager koneksi PyMySQL (`commit`/`rollback`). |
| `backend/models/` | `aml/fcip_aml_random_forest_pipeline_v3.joblib`, `aml/fcip_model_metrics_v3.json`, `fraud/fcip_fraud_isolation_forest_pipeline_v3.joblib`, `fraud/fcip_fraud_metrics_v3.json` | Artefak dan metrik v3 yang dihasilkan untuk demo; file v1/v2 dipertahankan sebagai cadangan/perbandingan. Pastikan model dan metrik v3 tersedia sebelum menjalankan demo. |
| `database/` | `schema.sql`, `db.py`, `init_database.py`, `import_fcip_data.py`, `migrations/001_initial_schema.sql`, `seeds/*.py`, `README.md` | Skema DDL 15 tabel MariaDB `financial_crime`, skrip inisialisasi/seeding ke database lokal. |
| `database/dataset/` | Dataset referensi akun/nasabah/perangkat/merchant dan sampel upload; dataset transaksi sintetis dapat dibuat dengan `python -m backend.services.generate_training_dataset` | Transaksi asli 350.000 baris tidak disertakan di repo. Generator menulis 100.000 baris sintetis ke `transaction/FCIP_Transaction_SYNTHETIC_100000.csv`; loader training memakai dataset asli bila tersedia, atau dataset sintetis ini sebagai fallback. Metrik dari fallback sintetis bukan bukti performa produksi. |
| `data/` *(Runtime/Untracked)* | *(Tidak ada di Git saat fresh clone; terbentuk otomatis sebagai `data/fcip_scored_transactions.csv` saat scoring CSV)* | Direktori fallback skor transaksi lokal (diisi otomatis oleh `persist_scored_upload()` ketika upload/scoring dijalankan). |
| `Frontend/` | `pages/*.html` (9 berkas: `base.html` + 8 halaman), `js/*.js`, `css/*.css`, `assets/v-teki-logo.png`, `README.md` | 8 template Jinja2 turunan `base.html` dengan anti-flash RBAC (6 menu sidebar aktif), skrip klien modular, stylesheet per halaman, dan aset logo sidebar. |
| `docs/` | `DOKUMENTASI_TEKNIS_FCIP.docx`, `DOKUMENTASI_TEKNIS_FCIP.md`, `documentation/README.md`, laporan AML/Fraud v1-v3 | Dokumentasi teknis arsitektur dan satu katalog laporan evaluasi per model/versi di `docs/documentation/`. |
| `tests/` | `test_dataset_service_aml.py`, `test_dataset_upload_detection.py`, `test_fraud_processor_features.py`, `test_dashboard_actions.py`, `test_reporting.py`, `test_rbac_escalation_and_auth.py`, `test_alert_queue_priorities.py`, `test_dashboard_summary.py`, `test_login.py`, `test_critical_accounts_e2e.py` | 3 berkas unit test `unittest` (16 uji lulus), 5 berkas uji bermock gaya pytest (20 uji lulus), serta 2 berkas uji integrasi/E2E berbasis koneksi MariaDB. |
