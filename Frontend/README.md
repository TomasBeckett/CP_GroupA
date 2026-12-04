# Frontend FCIP (Financial Crime Intelligence Platform)

Antarmuka dasbor interaktif berbasis Single Page Application (SPA) modern yang menyajikan intelijen transaksi finansial berisiko tinggi secara visual, terstruktur, dan responsif.

---

## 🎨 Komponen Antarmuka

- **`pages/` (`base.html`, `dashboard.html`, `alert-queue.html`, `alert-detail.html`, `case-management.html`, `rule-management.html`, `data-operations.html`, `reporting.html`, `governance.html`)**:
  Template Jinja2 modular untuk seluruh antarmuka FCIP. Memuat:
  1. **Authentication Shell**: Form login interaktif, pendaftaran akun baru, dan pemulihan kata sandi.
  2. **Operations Overview**: Kartu metrik transaksi, rasio fraud, transaksi berisiko tinggi, dan grafik distribusi risiko.
  3. **Dual Monitoring Pipeline**:
     - *Fraud Monitoring*: Deteksi pola transaksi tidak lazim dan anomali perangkat.
     - *AML Monitoring*: Deteksi pencucian uang, structuring, smurfing, dan transfer lintas negara berisiko.
  4. **Alerts & Streams**: Daftar antrean peringatan real-time yang dapat difilter berdasarkan skor risiko, batch upload, dan status penanganan.
  5. **Role-Based Views**:
     - Panel Khusus Administrator (Persetujuan pengguna tertunda & audit keamanan).
     - Panel Auditor Keamanan (Audit trail log komprehensif).
     - Panel Analis & Investigasi Kasus.
  6. **Security & Session Management**: Tombol Keluar (Logout) yang terpasang pada topbar dan profil sidebar pengguna.

---

## 🔒 Otomatisasi Role & Tampilan Bersih

Tampilan antarmuka disesuaikan secara otomatis berdasarkan kredensial pengguna yang terdaftar di database MariaDB saat login:
- Menu seleksi role manual pada form login disembunyikan agar pengguna langsung diarahkan ke role resminya di database.
- Dropdown pergantian role manual di sidebar disembunyikan untuk menjaga integritas tata kelola keamanan.
- Hak akses tombol dan menu navigasi dikendalikan secara dinamis berdasarkan respons token JWT dari backend.
