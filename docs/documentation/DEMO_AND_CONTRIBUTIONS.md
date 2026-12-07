# Panduan Demo dan Konfirmasi Kontribusi

## Run lokal sebelum demo (Windows PowerShell)

Jalankan perintah dari root repository: `H:\tomas\Github\CP_GroupA`.

1. Pastikan MySQL/MariaDB aktif. `.env` harus menunjuk ke database lokal yang benar (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`). Jika dependensi belum terpasang, jalankan `python -m pip install -r requirements.txt`.
2. Koneksi lokal dan akun demo sebelumnya sudah diperiksa. Database kini berisi batch transaksi/prediksi hasil demo terdahulu. **Jangan jalankan ulang inisialisasi database untuk persiapan presentasi ini.** Terapkan migrasi aditif `database/migrations/003_monitoring_rules.sql` satu kali melalui klien MySQL/phpMyAdmin sebelum backend dijalankan; jangan drop/truncate tabel. Untuk instalasi baru saja, isi `.env` lalu jalankan `python database/init_database.py`.
3. Jalankan backend di terminal pertama dan biarkan terminal tetap terbuka:

   ```powershell
   python -m backend.app
   ```

4. Buka [http://127.0.0.1:5001/](http://127.0.0.1:5001/) di browser. Kredensial admin lokal yang sudah diuji: `admin@fcip.id` / `Password123!`. Semua kredensial demo tercantum di README utama.
5. Periksa [http://127.0.0.1:5001/api/health](http://127.0.0.1:5001/api/health). Sebelum upload, kondisi yang diharapkan: `ok: true`, `database_connected: true`, `models.aml: true`, `models.fraud: true`. `dataset_connected: false` dan `scored_transaction_rows: 0` masih wajar sebelum upload pertama.

Jika port 5001 sedang digunakan, hentikan server lama dengan `Ctrl+C` pada terminalnya. Setelah demo, hentikan backend dengan cara yang sama.

### 1. Jalankan upload pertama sekali

Database lokal telah memiliki riwayat upload dan sebagian data referensi. Untuk demo yang dapat diulang dengan relasi yang lengkap, unggah **lima file berikut bersama-sama** agar referensi tersedia dan sistem menjalankan AML + Fraud:

| Jenis | File |
|---|---|
| Transaction | `database/dataset/sample/dummy_transactions_siap_upload.csv` (10 transaksi sintetis) |
| Account | `database/dataset/account/FCIP_E04_Account_Wallet_FINAL_15000.csv` |
| Customer | `database/dataset/customer/customer_10000_fcip_synthetic.csv` |
| Device | `database/dataset/device/FCIP_Device_10000_FINAL.csv` |
| Merchant | `database/dataset/customer/merchant_2000_fcip_synthetic.csv` |

Di aplikasi: **Data Operations → Unified Data Upload**. Tambahkan kelima file ke dropzone (file picker boleh dibuka berulang kali; file yang sudah dipilih tetap berada di daftar), beri nama batch seperti `Demo FCIP`, lalu pastikan opsi **Auto-run ML Pipelines & Alerts** dicentang. Tunggu deteksi menunjukkan kelima file valid dan mode **DUAL**, lalu klik tombol **Jalankan Fraud + AML Processing (Dual Pipeline)** satu kali. Deteksi kelima file ini sudah diuji: pipeline mode `DUAL`, semua valid.

Tunggu sampai hasil menampilkan status `COMPLETED` dan jumlah 10 transaksi. Upload ini menyimpan referensi dan hasil demo ke database lokal. Hindari mengulang batch yang sama berkali-kali karena setiap upload membuat riwayat batch baru. Pemeriksaan relasi antar-file menolak foreign key yang tidak cocok; bila reference file tidak disertakan, UI menandainya belum diuji dan pipeline menggunakan data referensi di database saat tersedia.

Batch lama di database lokal dibuat sebelum penyimpanan `merchant_id`/`device_id` diperbaiki, sehingga ringkasan merchant dapat masih kosong untuk batch tersebut. Upload lima-file baru di atas menyimpan ID relasional itu dan menjadi data yang dipakai untuk demo agregasi merchant/device berikutnya.

**Jangan pakai `FCIP_Fraud_Synthetic_Training.csv` untuk mengharapkan alert AML.** Itu benchmark anomali Fraud, bukan dataset AML. Pada batch 1.000 baris yang baru diuji, AML memang `COMPLETED` dan menyimpan 1.000 prediksi, tetapi semuanya `NORMAL` (skor maksimum 0.468, di bawah ambang 0.50); alert yang muncul berasal dari Fraud. Sebaliknya, pemeriksaan tanpa menyimpan pada model AML aktif memberi 6/10 prediksi `SUSPICIOUS` untuk `dummy_transactions_siap_upload.csv`. File demo itu tetap sintetis dan hasilnya hanya untuk memperagakan alur, bukan validasi AML nyata.

### 2. Tunjukkan hasil alur kerja

1. **Dashboard** — ringkas statistik setelah upload.
2. **Alert Queue** — buka alert yang tersedia dan tunjukkan skor/tingkat risiko. Bila model tidak membuat alert, tunjukkan hasil scoring batch sebagai gantinya; jangan menjanjikan bahwa setiap transaksi pasti menjadi alert.
3. **Case Management** — tunjukkan alur tindak lanjut alert/case jika ada alert yang sesuai.
4. **Rule Management** — tunjukkan toggle/threshold aturan yang tersimpan, ringkasan risiko customer/merchant, batch/model monitoring, lalu klik **Graph dataset scoring terbaru**. Perubahan aturan oleh Admin/Supervisor tersimpan dan memengaruhi batch Fraud berikutnya.
5. **Entity Resolution** — gunakan nama/kandidat contoh fiktif untuk menunjukkan hasil rekomendasi; sistem tidak melakukan auto-merge.
6. **PEP & Sanctions Watchlist** — watchlist sengaja kosong. Bila ingin memperagakan match, tambahkan satu entri fiktif yang jelas berlabel demo melalui akun admin/supervisor, periksa namanya, lalu hapus entri demo tersebut setelah presentasi. Jangan gunakan nama orang nyata atau menyebut daftar kosong sebagai bukti tidak ada kecocokan.
7. **Reporting / Governance** — akhiri dengan ringkasan laporan dan audit trail.

**Batas klaim saat presentasi:** upload belum menjalankan screening watchlist secara otomatis. Rule engine demo mendukung aturan bawaan yang dapat diaktif/nonaktifkan; ini bukan mesin aturan AML generik dan belum menggantikan tinjauan kepatuhan. Skor model adalah prioritas tinjauan, bukan keputusan otomatis.

## Status tujuh domain Group A (MVP demo lokal)

| Domain | Yang dapat didemokan | Batas MVP |
|---|---|---|
| D1 Ingestion & data quality | Unified upload, validasi kolom/nominal, pemeriksaan relasi ID antar-file, hasil pemeriksaan di UI | Relasi tanpa file referensi berstatus belum diuji; belum ada karantina/lineage produksi |
| D2 Entity resolution | Rekomendasi kecocokan nama/alias dengan skor dan tinjauan manusia | Tidak ada auto-merge atau keputusan resolusi persisten |
| D3 Risk scoring customer/merchant | Agregat jumlah transaksi, suspicious, eksposur, rata-rata dan maksimum risiko AML/Fraud | Skor agregat untuk prioritas demo, bukan profil risiko regulasi |
| D4 Transaction monitoring & rules | Aturan bawaan tersimpan di MySQL; toggle/threshold digunakan oleh batch Fraud selanjutnya | Belum ada editor rule DSL atau eksekusi jadwal streaming |
| D5 Anomaly & graph | Model anomali Fraud sintetis dan graph account-counterparty/device dari transaksi hasil scoring | Benchmark sintetis; metrik tidak membuktikan kinerja pada fraud nyata |
| D6 Screening/watchlist | CRUD PEP/sanksi, pemeriksaan fuzzy manual, sumber dan URL dapat dicatat | Watchlist sengaja kosong; upload tidak menjalankan screening otomatis |
| D13 Rule & model monitoring | Status 10 batch terakhir, status AML/Fraud, jumlah rule aktif, ketersediaan metrik training | Belum menghitung drift statistik atau memonitor kualitas label produksi |

Ketujuh domain di atas lengkap untuk **MVP demo lokal**, bukan siap produksi. Domain Group B yang sudah tersedia tidak diubah oleh pekerjaan ini.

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

## Rule, risk, screening, dan graph API

Seluruh endpoint memerlukan bearer token. Role auditor hanya dapat membaca/menjalankan pemeriksaan; perubahan watchlist hanya untuk `admin` atau `supervisor`.

- `GET /api/monitoring/rules` membaca konfigurasi rule tersimpan.
- `PUT /api/monitoring/rules/<rule_id>` menerima `enabled` (boolean), `threshold_value` (angka non-negatif), atau `parameters_json` (JSON object). Perubahan rule hanya untuk Admin/Supervisor dan digunakan oleh batch Fraud berikutnya.
- `GET /api/monitoring/entity-risk?entity_type=customer|merchant|account&limit=100` mengembalikan agregat skor AML/Fraud untuk maksimum 500 entitas.
- `GET /api/monitoring/status` menampilkan status batch terbaru dan jumlah rule aktif.
- `POST /api/entities/resolve` menerima `{ "incoming": {"name": "..."}, "candidates": [{"entity_id": "...", "name": "...", "aliases": []}], "threshold": 0.85 }` (maksimal 1.000 kandidat). Hasilnya adalah kandidat untuk tinjauan manusia; sistem **tidak** menggabung atau mengubah identitas secara otomatis.
- `GET /api/screening/entities` membaca daftar watchlist.
- `POST /api/screening/entities` menambah entitas, misalnya `{ "name": "...", "aliases": [], "category": "PEP", "source": "...", "reference_url": "..." }`. `category` hanya `PEP` atau `SANCTIONS`.
- `PUT /api/screening/entities/<screening_id>` memperbarui entri yang sudah ada dengan bentuk body yang sama seperti `POST`.
- `POST /api/screening/check` menerima `{ "name": "...", "threshold": 0.85 }` dan mengembalikan kandidat yang perlu ditinjau.
- `DELETE /api/screening/entities/<screening_id>` menghapus entri.
- `POST /api/monitoring/graph` menerima `{ "transactions": [{ "account_id": "...", "counterparty_id": "...", "device_id": "...", "amount_idr": 1000 }] }` atau `{ "latest": true }` untuk hasil scoring terbaru. Maksimal 5.000 transaksi dipakai per graph; jika dataset lebih besar respons menandai `truncated`. Graph mengagregasi hubungan account-counterparty dan account-device.

Watchlist awal sengaja kosong. Jangan mengisi nama nyata atau menganggap daftar kosong sebagai bukti tidak ada kecocokan; operator harus memasukkan sumber resmi yang berizin, mencatat sumber/tanggal pembaruan, dan melakukan tinjauan manual atas kandidat fuzzy.

Pemeriksaan nama saat ini dijalankan secara manual melalui halaman/API; proses upload belum otomatis memeriksa setiap nama nasabah/counterparty terhadap watchlist. Entity resolution memakai nama dan alias yang diberikan sebagai kandidat, bukan pengenal resmi atau bukti identitas. Perhitungan velocity Fraud memakai riwayat transaksi yang terdapat dalam batch upload saat ini, bukan keseluruhan histori akun.

## Batas evaluasi model

Model Fraud sekarang dilatih dari benchmark sintetis 100.000 baris, bukan dataset transaksi nyata. Hasil held-out saat ini: ROC-AUC 0.5804, PR-AUC 0.0852, recall `SUSPICIOUS` 0.1328, dan false-positive rate `NORMAL` 0.0690. Angka ini hanya menggambarkan pola sintetis yang disisipkan dan **bukan** bukti kinerja produksi. Rujuk laporan AML dan Fraud di folder dokumentasi; jangan menyebut skor model sebagai probabilitas fraud yang terkalibrasi.

Untuk demo lokal, terapkan migrasi `database/migrations/003_monitoring_rules.sql` setelah migrasi screening, verifikasi `/api/health`, lalu pastikan Rule Management memuat konfigurasi, batch, dan metrik. Untuk deployment produksi diperlukan sumber screening berizin, histori transaksi persisten, validasi operasional, pengujian model pada data representatif, dan monitoring drift/label sebelum mengklaim kesiapan produksi.

