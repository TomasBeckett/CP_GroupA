# Panduan Demo dan Konfirmasi Kontribusi

## Run lokal sebelum demo (Windows PowerShell)

Jalankan perintah dari root repository: `H:\tomas\Github\CP_GroupA`.

1. Pastikan MySQL/MariaDB aktif. `.env` harus menunjuk ke database lokal yang benar (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`). Jika dependensi belum terpasang, jalankan `python -m pip install -r requirements.txt`.
2. Koneksi lokal saat panduan ini diperiksa sudah sehat, tabel aplikasi dan akun demo sudah ada. **Jangan jalankan ulang inisialisasi database untuk persiapan presentasi ini.** Untuk instalasi baru saja, isi `.env` lalu jalankan `python database/init_database.py`.
3. Jalankan backend di terminal pertama dan biarkan terminal tetap terbuka:

   ```powershell
   python -m backend.app
   ```

4. Buka [http://127.0.0.1:5001/](http://127.0.0.1:5001/) di browser. Kredensial admin lokal yang sudah diuji: `admin@fcip.id` / `Password123!`. Semua kredensial demo tercantum di README utama.
5. Periksa [http://127.0.0.1:5001/api/health](http://127.0.0.1:5001/api/health). Sebelum upload, kondisi yang diharapkan: `ok: true`, `database_connected: true`, `models.aml: true`, `models.fraud: true`. `dataset_connected: false` dan `scored_transaction_rows: 0` masih wajar sebelum upload pertama.

Jika port 5001 sedang digunakan, hentikan server lama dengan `Ctrl+C` pada terminalnya. Setelah demo, hentikan backend dengan cara yang sama.

### 1. Jalankan upload pertama sekali

Database lokal yang diperiksa memiliki akun demo dan skema, tetapi tabel `accounts`, `customers`, `devices`, `merchants`, dan `transactions` masih kosong. Karena itu, unggah **lima file berikut bersama-sama** agar sistem mengisi data referensi lalu menjalankan AML + Fraud:

| Jenis | File |
|---|---|
| Transaction | `database/dataset/sample/dummy_transactions_siap_upload.csv` (10 transaksi sintetis) |
| Account | `database/dataset/account/FCIP_E04_Account_Wallet_FINAL_15000.csv` |
| Customer | `database/dataset/customer/customer_10000_fcip_synthetic.csv` |
| Device | `database/dataset/device/FCIP_Device_10000_FINAL.csv` |
| Merchant | `database/dataset/customer/merchant_2000_fcip_synthetic.csv` |

Di aplikasi: **Data Operations → Unified Data Upload**. Tambahkan kelima file ke dropzone (file picker boleh dibuka berulang kali; file yang sudah dipilih tetap berada di daftar), beri nama batch seperti `Demo FCIP`, lalu pastikan opsi **Auto-run ML Pipelines & Alerts** dicentang. Tunggu deteksi menunjukkan kelima file valid dan mode **DUAL**, lalu klik tombol **Jalankan Fraud + AML Processing (Dual Pipeline)** satu kali. Deteksi kelima file ini sudah diuji: pipeline mode `DUAL`, semua valid.

Tunggu sampai hasil menampilkan status `COMPLETED` dan jumlah 10 transaksi. Upload ini menyimpan referensi dan hasil demo ke database lokal. Hindari mengulang batch yang sama berkali-kali karena setiap upload membuat riwayat batch baru.

**Jangan pakai `FCIP_Fraud_Synthetic_Training.csv` untuk mengharapkan alert AML.** Itu benchmark anomali Fraud, bukan dataset AML. Pada batch 1.000 baris yang baru diuji, AML memang `COMPLETED` dan menyimpan 1.000 prediksi, tetapi semuanya `NORMAL` (skor maksimum 0.468, di bawah ambang 0.50); alert yang muncul berasal dari Fraud. Sebaliknya, pemeriksaan tanpa menyimpan pada model AML aktif memberi 6/10 prediksi `SUSPICIOUS` untuk `dummy_transactions_siap_upload.csv`. File demo itu tetap sintetis dan hasilnya hanya untuk memperagakan alur, bukan validasi AML nyata.

### 2. Tunjukkan hasil alur kerja

1. **Dashboard** — ringkas statistik setelah upload.
2. **Alert Queue** — buka alert yang tersedia dan tunjukkan skor/tingkat risiko. Bila model tidak membuat alert, tunjukkan hasil scoring batch sebagai gantinya; jangan menjanjikan bahwa setiap transaksi pasti menjadi alert.
3. **Case Management** — tunjukkan alur tindak lanjut alert/case jika ada alert yang sesuai.
4. **Rule Management** — tunjukkan template aturan dan bagian graph. Klik **Graph dataset scoring terbaru** setelah upload berhasil.
5. **Entity Resolution** — gunakan nama/kandidat contoh fiktif untuk menunjukkan hasil rekomendasi; sistem tidak melakukan auto-merge.
6. **PEP & Sanctions Watchlist** — watchlist sengaja kosong. Bila ingin memperagakan match, tambahkan satu entri fiktif yang jelas berlabel demo melalui akun admin/supervisor, periksa namanya, lalu hapus entri demo tersebut setelah presentasi. Jangan gunakan nama orang nyata atau menyebut daftar kosong sebagai bukti tidak ada kecocokan.
7. **Reporting / Governance** — akhiri dengan ringkasan laporan dan audit trail.

**Batas klaim saat presentasi:** upload belum menjalankan screening watchlist secara otomatis. Toggle/template di Rule Management hanya berlaku di sesi UI dan belum mengubah konfigurasi scoring backend. Skor model adalah prioritas tinjauan, bukan keputusan otomatis.

### Cek cepat sebelum mulai

- Backend menampilkan URL `http://127.0.0.1:5001/` dan `/api/health` menunjukkan database serta kedua model siap.
- Login admin berhasil sebelum hari presentasi.
- Lima file muncul sebagai `TRANSACTION`, `ACCOUNT`, `CUSTOMER`, `DEVICE`, `MERCHANT`; hasil deteksi `DUAL`.
- Selesaikan upload pertama sebelum demo dan pastikan halaman Dashboard/Alert Queue dapat dibuka.
- Jika unggahan gagal, baca pesan error pada halaman; jangan menjalankan ulang batch tanpa memeriksa riwayat upload terlebih dahulu.

## Alur demo per peran

| Peran | Demo yang disarankan | Batas akses utama |
|---|---|---|
| Admin | Tinjau/approve akun, kelola watchlist, cek audit log, lalu buka dashboard dan laporan. | Akses penuh; kelola watchlist dan data pengguna. |
| Supervisor | Upload transaksi contoh, periksa scoring/alert, buka graph dataset terbaru, kelola watchlist, dan tinjau/assign case. | Operasional dan kelola watchlist; tanpa administrasi role pengguna. |
| Analyst | Buka dashboard/alert, lakukan pemeriksaan nama dan entity resolution, lalu tinjau graph. | Read-only untuk watchlist/rule templates; tidak mengelola akun/case. |
| Investigator | Tinjau alert/case, lakukan pemeriksaan nama dan entity resolution, lalu lihat graph. | Tidak mengubah watchlist; proses update case mengikuti status/otorisasi. |
| Auditor | Tinjau dashboard, screening, graph, report, dan audit trail. | Read-only; tidak dapat mengubah watchlist, rules, atau data operasional. |

## Entity resolution, screening, dan graph API

Seluruh endpoint memerlukan bearer token. Role auditor hanya dapat membaca/menjalankan pemeriksaan; perubahan watchlist hanya untuk `admin` atau `supervisor`.

- `POST /api/entities/resolve` menerima `{ "incoming": {"name": "..."}, "candidates": [{"entity_id": "...", "name": "...", "aliases": []}], "threshold": 0.85 }` (maksimal 1.000 kandidat). Hasilnya adalah kandidat untuk tinjauan manusia; sistem **tidak** menggabung atau mengubah identitas secara otomatis.
- `GET /api/screening/entities` membaca daftar watchlist.
- `POST /api/screening/entities` menambah entitas, misalnya `{ "name": "...", "aliases": [], "category": "PEP", "source": "...", "reference_url": "..." }`. `category` hanya `PEP` atau `SANCTIONS`.
- `PUT /api/screening/entities/<screening_id>` memperbarui entri yang sudah ada dengan bentuk body yang sama seperti `POST`.
- `POST /api/screening/check` menerima `{ "name": "...", "threshold": 0.85 }` dan mengembalikan kandidat yang perlu ditinjau.
- `DELETE /api/screening/entities/<screening_id>` menghapus entri.
- `POST /api/monitoring/graph` menerima `{ "transactions": [{ "account_id": "...", "counterparty_id": "...", "device_id": "...", "amount_idr": 1000 }] }` atau `{ "latest": true }` untuk hasil scoring terbaru. Maksimal 5.000 transaksi dipakai per graph; jika dataset lebih besar respons menandai `truncated`. Graph mengagregasi hubungan account-counterparty dan account-device.

Watchlist awal sengaja kosong. Jangan mengisi nama nyata atau menganggap daftar kosong sebagai bukti tidak ada kecocokan; operator harus memasukkan sumber resmi yang berizin, mencatat sumber/tanggal pembaruan, dan melakukan tinjauan manual atas kandidat fuzzy.

Pemeriksaan nama saat ini dijalankan secara manual melalui halaman/API; proses upload belum otomatis memeriksa setiap nama nasabah/counterparty terhadap watchlist. Entity resolution memakai nama dan alias yang diberikan sebagai kandidat, bukan pengenal resmi atau bukti identitas.

## Batas evaluasi model

Model Fraud sekarang dilatih dari benchmark sintetis 100.000 baris, bukan dataset transaksi nyata. Hasil held-out saat ini: ROC-AUC 0.5804, PR-AUC 0.0852, recall `SUSPICIOUS` 0.1328, dan false-positive rate `NORMAL` 0.0690. Angka ini hanya menggambarkan pola sintetis yang disisipkan dan **bukan** bukti kinerja produksi. Rujuk laporan AML dan Fraud di folder dokumentasi; jangan menyebut skor model sebagai probabilitas fraud yang terkalibrasi.

Untuk demo online, terapkan migrasi `database/migrations/002_screening_entities.sql` atau skema terbaru, verifikasi `/api/health`, dan pastikan database serta penyimpanan file bersifat persisten.

