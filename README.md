# FluxMine · Disco - Lite *(by Kelompok 7)*
**Universal Process Mining Desktop Application (Python · PySide6 · PM4Py · Pandas)**

**FluxMine (Disco - Lite)** adalah aplikasi desktop *Process Mining* bersifat **umum (general-purpose)** yang dapat digunakan pada **dataset event log apa saja** — mulai dari data klinis rumah sakit (**Sepsis Cases**), data pengajuan pinjaman (**BPI Challenge 2017**), hingga data operasional perusahaan dalam format **XES / XES.GZ, CSV, Excel (`.xlsx`/`.xls`), JSON, XML/XMX, dan Parquet**.

Aplikasi ini dirancang agar **pengguna awam sekali pun** dapat langsung menginstal, membuka data, menyaring kasus, menemukan model **Process Map** & **Petri Net** (*Alpha Miner* & *Inductive Miner*), mengevaluasi kualitas model, serta mengekspor hasilnya ke **PNG, SVG, dan CSV** tanpa perlu menulis satu baris kode pun.

---

## 1. Fitur Utama Aplikasi

| Menu di Sidebar | Fungsi Utama |
|---|---|
| **Dataset Dropdown** *(kiri atas)* | Membuka file event log (`.xes`, `.xes.gz`, `.csv`, `.xlsx`, `.json`, `.xml`, `.parquet`), masuk ke *Column Mapping*, atau memuat *Sample Process Log* instan. |
| **Process Map** | Menampilkan peta alur proses (*Directly-Follows Graph*) interaktif dengan slider persentase **Activities & Paths**, mode **Frequency / Performance**, zoom, dan pan. |
| **Petri Net** | Menjalankan **Alpha Miner** (default) dan **Inductive Miner** (`noise_threshold=0.0` hingga `1.0`), memvisualisasikan *Place*, *Transition*, *Silent Transition (`τ`)*, *Arc*, *Initial/Final Marking*, perbandingan 2 algoritma, evaluasi **Soundness (WOFLAN)**, **Fitness, Precision, Generalization, Simplicity**, serta ekspor **PNG, SVG, dan CSV**. |
| **Statistics** | Dashboard statistik dinamis untuk **semua atribut** pada dataset yang dimuat: panel *Event Attributes*, 4 kartu KPI, grafik batang + kurva Pareto kumulatif, *Resource Breakdown Donut Chart*, dan tabel aktivitas (*All / First in case / Last in case*) lengkap dengan *Export report CSV*. |
| **Cases & Variants** | Menelusuri kelompok pola alur (*Variants*) dan riwayat setiap kasus secara kronologis dalam tampilan **Graph** maupun **Table** lengkap dengan atribut mentah tiap event. |
| **Filters** | Filter log proses bergaya *Fluxicon Disco* yang bekerja untuk dataset apa saja: **Performance** (durasi kasus + histogram), **Endpoints** (aktivitas awal/akhir), **Activity Rework** (aktivitas berulang `≥ N×`), **Same-Resource Rework** (petugas sama mengerjakan aktivitas `≥ N×`), **Follower (`A → B`)** (mis. *Cancelled → Accepted* atau *ER Triage → Release A*), dan **Variation** (Top `K%` varian). |
| **Import Dataset** | Antarmuka pemetaan kolom interaktif bergaya *Disco* (ikon *Exclude, Case, Activity, Timestamp, Resource, Lifecycle, Other*) bertema gelap-hijau dengan validasi aturan Process Mining otomatis di belakang layar (memunculkan modal error yang jelas bila kolom wajib belum terpenuhi). |
| **Settings** | Ganti tema **Dark Mode / Light Mode**, atur algoritma & orientasi Petri Net default, atur **Soundness Check Timeout** (bebas isi detik atau `0` untuk *No limit*), konfigurasi format tanggal/delimiter CSV, serta pemantauan & reset memori sesi (*Clear Cache & Reset Workspace*). |

> **Optimasi Laptop Menengah (Intel Core i5 Gen 10 / RAM 8 GB):**
> Aplikasi dilengkapi *CPU/RAM Guard* otomatis (`OMP/OpenBLAS` dibatasi agar tidak membuat laptop *hang*), antrean *background task* berprioritas rendah, proyeksi 3 kolom inti saat *discovery*, serta proses terisolasi untuk pengujian *Soundness WOFLAN*.

---

## 2. Panduan Instalasi & Cara Menjalankan *(Untuk Orang Awam / Pemula)*

Anda **tidak perlu mengerti pemrograman** untuk menjalankan aplikasi ini. Ikuti 4 langkah mudah berikut secara berurutan:

### Langkah 1 — Pastikan Python Sudah Terpasang
1. Buka **PowerShell** (Windows: tekan tombol `Windows`, ketik `PowerShell`, tekan `Enter`) atau **Terminal** (macOS/Linux).
2. Ketik perintah berikut lalu tekan `Enter`:
   ```powershell
   python --version
   ```
3. Jika muncul versi seperti `Python 3.11.x`, `Python 3.12.x`, atau `Python 3.13.x`, berarti Python sudah siap.
   - **Jika belum terpasang:** unduh gratis di [https://www.python.org/downloads/](https://www.python.org/downloads/).
   - **PENTING (Windows):** Saat instalasi, **wajib centang kotak `"Add python.exe to PATH"`** di bagian bawah sebelum menekan *Install Now*.

### Langkah 2 — Unduh Folder Proyek Ini
Pilih salah satu cara berikut:
- **Cara A — Paling Mudah (Download ZIP, Tanpa Git):**
  1. Buka halaman GitHub repository ini di browser.
  2. Klik tombol hijau **`<> Code`** → pilih **`Download ZIP`**.
  3. Ekstrak (*Extract All*) file ZIP ke folder pilihan Anda (misalnya `D:\FluxMine` atau `Documents`).
  4. Masuk ke folder hasil ekstrak, klik kanan di ruang kosong → pilih **"Open in Terminal"** (atau buka PowerShell lalu ketik `cd "lokasi\folder\BPIC17-Process-Mining-Desktop-App"`).
- **Cara B — Menggunakan Git:**
  ```powershell
  git clone https://github.com/husniulyaa/BPIC17-Process-Mining-Desktop-App.git
  cd BPIC17-Process-Mining-Desktop-App
  ```

### Langkah 3 — Siapkan Environment & Install Library *(Cukup Dilakukan Sekali)*
Jalankan perintah berikut di dalam folder proyek (pastikan internet aktif; proses pemasangan butuh ±1–3 menit):

- **Windows (PowerShell):**
  ```powershell
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install --upgrade pip
  .venv\Scripts\pip.exe install -r requirements.txt
  ```
  *(Jika `python` tidak dikenali di Windows, ganti `python` menjadi `py`.)*

- **macOS / Linux:**
  ```bash
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
  ```

### Langkah 4 — Jalankan Aplikasi!
Setiap kali ingin membuka aplikasi, cukup jalankan salah satu perintah berikut di folder proyek:

- **Mode Demo Instan *(langsung terbuka dengan 160 kasus contoh tanpa perlu file dataset)*:**
  ```powershell
  # Windows
  .venv\Scripts\python.exe main.py --demo
  ```
  ```bash
  # macOS / Linux
  .venv/bin/python main.py --demo
  ```

- **Mode Kosong *(untuk membuka file `.xes`, `.xes.gz`, `.csv`, atau `.xlsx` milik Anda sendiri)*:**
  ```powershell
  # Windows
  .venv\Scripts\python.exe main.py
  ```
  ```bash
  # macOS / Linux
  .venv/bin/python main.py
  ```

---

## 3. Panduan Singkat Memakai Aplikasi

1. **Membuka Dataset Anda (`.xes`, `.xes.gz`, `.csv`, `.xlsx`, `.json`, `.xml`)**
   - Klik kartu **DATASET** di pojok kiri atas sidebar → pilih **`Open Event Log / CSV / XES…`**.
   - File **`.xes` / `.xes.gz`** (seperti *Sepsis Cases* atau *BPIC 2017*) otomatis dibaca, divalidasi, dinormalisasi timestamp-nya ke UTC, dan langsung siap dianalisis.
   - File tabel (**`.csv` / `.xlsx` / `.json`**) otomatis membuka halaman **Import Dataset**: klik kolom yang ingin diatur, pilih ikon perannya (*Case, Activity, Timestamp, Resource, Lifecycle, Other, Exclude*), lalu klik **`Start Import →`**. Jika syarat dasar (*tepat 1 Case ID, minimal 1 Activity, minimal 1 Timestamp*) belum terpenuhi, modal error akan muncul menjelaskan kolom mana yang perlu diperbaiki.
2. **Menyaring Data dengan `Filters`**
   - Klik menu **`Filters`** di sidebar kiri → tekan **`+ Add Filter…`** (atau klik salah satu kartu rekomendasi di *Smart Filter Suggestions*).
   - Anda bisa menyusun kombinasi filter: *Performance (Duration)*, *Endpoints*, *Activity Rework*, *Same-Resource Rework*, *Follower (`A → B`)*, dan *Variation (Top K%)*.
   - Klik **`Apply Filter →`** agar seluruh halaman (*Process Map*, *Petri Net*, *Statistics*, *Cases & Variants*) langsung memakai hasil filter.
3. **Menemukan & Mengevaluasi Model di `Petri Net`**
   - Pilih algoritma (**Inductive Miner** dengan default `noise_threshold = 0.00` atau **Alpha Miner**) di panel kanan `01 Discovery algorithm`.
   - Klik **`Generate Petri Net`** untuk satu algoritma atau **`Compare Alpha vs Inductive`** untuk membandingkan keduanya sekaligus pada dataset dan urutan event yang identik.
   - Gunakan toolbar bawah untuk ganti orientasi (**Horizontal / Vertical**), **Zoom**, **Fit**, dan tombol **`Export PNG`** / **`Export SVG`** / **`Export CSV`** untuk menyimpan gambar & ringkasan evaluasi.
4. **Mengatur Tema & Batas Waktu Soundness di `Settings`**
   - Buka menu **`Settings`**:
     - `01 Appearance & Theme`: ganti **Dark Mode** atau **Light Mode** secara instan.
     - `02 Process Mining Engine`: ubah algoritma default, orientasi, *noise threshold*, dan **`Soundness Check Timeout`** (default `45 sec`; naikkan ke `120–300 sec` atau ketik `0` untuk *No limit* jika ingin pengujian WOFLAN berjalan sampai selesai penuh pada Petri net kompleks).
     - `04 Performance & Session Memory`: pantau pemakaian RAM sesi dan bersihkan memori lewat **`Clear Cache & Reset Workspace`**.

---

## 4. Kontrak Data & Dataset Pengujian

Aplikasi mendukung dataset umum apa pun selama memenuhi 3 atribut inti:
- `case:concept:name` (*Case ID*) — wajib tepat 1 kolom, tidak boleh kosong.
- `concept:name` (*Activity*) — wajib minimal 1 kolom, tidak boleh kosong.
- `time:timestamp` (*Timestamp*) — wajib minimal 1 kolom dengan format waktu valid (dinormalisasi ke UTC).

Atribut opsional seperti `org:resource`, `lifecycle:transition`, `org:group`, maupun atribut klinis/bisnis tambahan (misalnya pada dataset **Sepsis Cases**) dipertahankan secara penuh dan otomatis muncul di halaman **Statistics → Attributes** serta **Cases & Variants**.

> **Sumber Dataset Publik untuk Pengujian:**
> - **Sepsis Cases Event Log (4TU):** [https://doi.org/10.4121/uuid:915d2bfb-7e84-49ad-a286-dc35f063a460](https://doi.org/10.4121/uuid:915d2bfb-7e84-49ad-a286-dc35f063a460)
> - **BPI Challenge 2017 (4TU):** [https://doi.org/10.4121/uuid:3926db30-f712-4394-aebc-75976070e91f](https://doi.org/10.4121/uuid:3926db30-f712-4394-aebc-75976070e91f)
> *(File `.xes.gz` dapat dibuka langsung tanpa perlu diekstrak manual.)*

---

## 5. Struktur Folder Proyek

Seluruh nama file disusun secara deskriptif agar mudah dipahami oleh pengembang maupun pembaca dokumentasi:

```text
BPIC17-Process-Mining-Desktop-App/
├── main.py                                  # Titik masuk utama aplikasi + CPU load-balancing guard
├── requirements.txt                         # Daftar dependensi Python (PySide6, PM4Py, Pandas, dll.)
├── README.md                                # Panduan pengguna & dokumentasi proyek
├── TEAM_BASELINE.md                         # Kesepakatan arsitektur & kontrak data tim
│
├── core/                                    # Pembaca event log & kontrak validasi data
│   ├── data_contract.py                     # Validasi kolom wajib/opsional & parsing timestamp UTC
│   └── dataset_loader.py                    # Loader .xes dan .xes.gz berbasis PM4Py
│
├── analysis/                                # Modul algoritma Process Mining murni (tanpa kode GUI)
│   ├── alpha_miner.py                       # Discovery Petri Net menggunakan Alpha Miner (F09)
│   ├── inductive_miner.py                   # Discovery Petri Net menggunakan Inductive Miner (F10)
│   ├── model_evaluation.py                  # Evaluasi Soundness (WOFLAN) & 4 metrik kualitas (F12)
│   ├── outcomes_and_cycle_time.py           # Analisis cohort outcome & durasi siklus kasus
│   ├── activity_rework.py                   # Analisis aktivitas yang berulang dalam kasus
│   ├── same_resource_rework.py              # Analisis pengulangan aktivitas oleh resource yang sama
│   └── reaccepted_offers.py                 # Analisis pola urutan event pembatalan -> penerimaan
│
├── ui/                                      # Antarmuka desktop PySide6 (tema FluxMine Dark/Light)
│   ├── main_window.py                       # Kerangka utama: sidebar, header, navigasi, & filter state
│   ├── flux_components.py                   # Tema QSS Dark/Light, ikon SVG, modal error, & 4 komponen reusable
│   ├── disco_widgets.py                     # Widget tabel, grafik, & tampilan trace kasus
│   ├── loading_dialog.py                    # Modal progress pembacaan file & pemetaan kolom
│   ├── tahap2_adapters.py                   # Adapter integrasi GUI <-> modul discovery & evaluasi
│   ├── task_scheduler.py                    # Scheduler background thread (LIFO LowPriority, anti-freeze)
│   └── pages/
│       ├── process_map_page.py              # Halaman Process Map (Directly-Follows Graph)
│       ├── petri_net_page.py                # Halaman Petri Net Discovery, Visualisasi, & Evaluasi (F11)
│       ├── overview_page.py                 # Halaman Statistics & Analytics universal (F02)
│       ├── case_explorer_page.py            # Halaman Cases & Variants inspector (F07)
│       ├── filters_page.py                  # Halaman Universal Log Filters bergaya Disco
│       ├── column_mapping_page.py           # Halaman Import Dataset & pemetaan kolom
│       ├── settings_page.py                 # Halaman Settings (Tema, Engine, Timeout, Locale, Memory)
│       ├── outcomes_cycle_time_page.py      # Halaman modul Outcomes & Cycle Time (standalone/legacy)
│       ├── activity_rework_page.py          # Halaman modul Activity Rework (standalone/legacy)
│       ├── same_resource_rework_page.py     # Halaman modul Same-Resource Rework (standalone/legacy)
│       └── reaccepted_offers_page.py        # Halaman modul Re-Accepted Offers (standalone/legacy)
│
├── utils/                                   # Utilitas pendukung
│   ├── petri_net_layout.py                  # Mesin tata letak Petri Net (Horizontal LR & Vertical TB)
│   ├── petri_net_exporter.py                # Ekspor scene Petri Net ke PNG (Hi-DPI) & SVG vektor
│   ├── tabular_importer.py                  # Importer multi-format (CSV, Excel, JSON, XML, Parquet)
│   ├── case_timeline.py                     # Penyusun timeline event & agregasi varian kasus
│   └── exporter.py                          # Ekspor data analisis & evaluasi ke CSV
│
└── tests/                                   # Pengujian otomatis lengkap (108 unit & GUI tests)
    ├── test_dataset_loader.py
    ├── test_alpha_miner.py
    ├── test_inductive_miner.py
    ├── test_model_evaluation.py
    ├── test_petri_net_gui_and_export.py
    ├── test_overview_page.py
    ├── test_case_explorer_and_exporter.py
    ├── test_outcomes_and_cycle_time.py
    ├── test_activity_rework.py
    ├── test_same_resource_rework.py
    └── test_reaccepted_offers.py
```

---

## 6. Menjalankan Pengujian Otomatis *(Pytest)*

Untuk memverifikasi seluruh modul backend, algoritma mining, evaluasi, ekspor, dan komponen GUI secara otomatis:

```powershell
# Windows (PowerShell)
$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest -v
```

```bash
# macOS / Linux
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -v
```

---

## 7. Solusi Kendala Umum (*Troubleshooting*)

| Kendala | Penyebab & Cara Mengatasi |
|---|---|
| `python` tidak dikenali di PowerShell | Instal ulang Python dari python.org dengan mencentang **"Add python.exe to PATH"**, atau ganti perintah `python` menjadi `py`. |
| `ModuleNotFoundError: No module named 'PySide6'` / `pm4py` | Paket belum terpasang di `.venv`. Jalankan `.venv\Scripts\pip.exe install -r requirements.txt` lalu buka aplikasi memakai `.venv\Scripts\python.exe main.py`. |
| Muncul *Soundness: N/A (melewati batas waktu)* pada Petri net yang sangat kompleks | Buka menu **Settings → `02 Process Mining Engine`**, naikkan **`Soundness Check Timeout`** (mis. `120 sec` atau ketik `0` untuk *No limit*), lalu klik ulang *Generate Petri Net*. |
| Muncul modal **Invalid Column Mapping** saat import CSV/Excel | Pastikan tepat **1 kolom** bertanda `Case`, minimal **1 kolom** `Activity`, dan minimal **1 kolom** `Timestamp` telah dipilih pada bar atas halaman **Import Dataset**. |
| Kolom file CSV terlihat menyatu semua dalam 1 kolom | Ubah pilihan **`Delimiter`** di bar bawah halaman **Import Dataset** (mis. dari `Comma (,)` ke `Semicolon (;)` atau `Tab`). |

---

## 8. Pembagian Tugas Tim — Kelompok 7

| NIM | Nama Lengkap | Kontribusi Tahap 1 & Tahap 2 |
|---|---|---|
| **24060124120022** | **Nabila Kayla Rafa** | Dataset & Preprocessing (`core/dataset_loader.py`, `core/data_contract.py`), validasi XES/XES.GZ, Sepsis & Statistics Overview |
| **24060124120021** | **Husni Ulyaa Khanifah** | Algoritma **Alpha Miner** (`analysis/alpha_miner.py`), integrasi discovery & kerangka awal aplikasi |
| **24060124120040** | **Ovilia Suci Ramadhani** | Algoritma **Inductive Miner** (`analysis/inductive_miner.py`) & analisis *Outcomes & Cycle Time* (`analysis/outcomes_and_cycle_time.py`) |
| **24060124130104** | **Mohammad Sulthon Ariefin** | **Evaluasi Model** (`analysis/model_evaluation.py`: Soundness WOFLAN, Fitness, Precision, Generalization, Simplicity) & analisis Rework (`analysis/activity_rework.py`, `analysis/same_resource_rework.py`) |
| **24060124120003** | **Farras Hilmy Zaidan** | **GUI FluxMine & Visualisasi Petri Net** (`ui/pages/petri_net_page.py`, `utils/petri_net_layout.py`, `utils/petri_net_exporter.py` PNG/SVG, `ui/pages/filters_page.py`, `ui/flux_components.py`), Case Explorer, Multi-Format Importer, Load-Balancing CPU/RAM, & Integrasi Akhir |
