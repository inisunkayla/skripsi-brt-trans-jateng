# Analisis Aksesibilitas dan Optimasi Lokasi Halte BRT Trans Jateng Koridor VII

Repositori ini menyimpan source code Python dan notebook untuk mendukung penelitian aksesibilitas halte, pembentukan jaringan jalan, OD Matrix, optimasi lokasi halte A1/A2, pembentukan area layanan 400 m, visualisasi peta, dan dashboard Streamlit.

## Struktur folder

```text
BRT_Koridor_VII_GitHub_Starter/
├── app.py
├── requirements.txt
├── .gitignore
├── data/
│   ├── README.md
│   └── .gitkeep
├── notebooks/
│   ├── 00_OD_400m_BERSAMA_REVISI_TOPOLOGI_AUDIT.ipynb
│   ├── 02_MCLP_A_65_PENALTI_SENSITIVITY.ipynb
│   ├── Audit_Fasilitas_Graph_OD_Utama.ipynb
│   ├── Analisis_Perubahan_Halte_dan_Akses_Fasilitas_BRT.ipynb
│   ├── Notebook_Pembuatan_Service_Area_3_Skenario.ipynb
│   └── Notebook_Peta_Bab_IV_SERVICE_AREA_FINAL.ipynb
└── scripts/
    └── generate_bab4_maps.py
```

## Urutan kerja analisis

Urutan berikut adalah alur kerja umum; periksa bagian konfigurasi/path pada setiap notebook dan sesuaikan dengan lokasi data lokal sebelum menjalankannya.

1. `00_OD_400m_BERSAMA_REVISI_TOPOLOGI_AUDIT.ipynb` — pembentukan graph jaringan jalan, snapping, Dijkstra, OD Matrix, dan audit topologi.
2. `02_MCLP_A_65_PENALTI_SENSITIVITY.ipynb` — optimasi lokasi halte untuk skenario A1 dan A2 serta sensitivitas penalti.
3. `Audit_Fasilitas_Graph_OD_Utama.ipynb` — pemeriksaan aksesibilitas fasilitas menggunakan graph jaringan.
4. `Analisis_Perubahan_Halte_dan_Akses_Fasilitas_BRT.ipynb` — penyusunan tabel perubahan halte dan data aksesibilitas fasilitas untuk dashboard.
5. `Notebook_Pembuatan_Service_Area_3_Skenario.ipynb` — pembentukan poligon area layanan 400 m untuk Existing, A1, dan A2.
6. `Notebook_Peta_Bab_IV_SERVICE_AREA_FINAL.ipynb` — pembuatan peta untuk Bab IV.
7. `app.py` — dashboard interaktif.

## Menjalankan dashboard

Pastikan data dashboard yang dibutuhkan tersedia secara lokal di folder `data/`, kemudian jalankan dari direktori utama repositori:

```bash
streamlit run app.py
```

Dashboard membaca sejumlah file CSV dan GeoPackage. Daftar nama file yang dibutuhkan dicatat di `data/README.md`. Data tersebut tidak disertakan dalam repositori starter ini.

## Menyiapkan lingkungan Python

Gunakan Python 3.12. Instal dependensi dari Anaconda Prompt atau terminal yang sudah mengaktifkan environment Python:

```bash
pip install -r requirements.txt
```

Jika instalasi pustaka geospasial melalui `pip` bermasalah, gunakan environment Conda dan instal paket geospasial melalui `conda-forge`.

## Catatan data dan privasi

- File GeoPackage (`.gpkg`), CSV hasil olahan, data penduduk rinci, dan keluaran analisis lokal sengaja tidak dimasukkan ke Git.
- Jangan commit API key, token, password, file `.env`, atau `.streamlit/secrets.toml`.
- Notebook dapat berisi output lama. Hapus output notebook sebelum commit jika output memuat data sensitif atau membuat file terlalu besar.
- Sebelum repository dibuat publik, pastikan lisensi dan izin penggunaan data, peta dasar, serta sumber eksternal sudah sesuai.
- Beberapa notebook masih menggunakan struktur folder/path lokal penelitian. Ubah bagian konfigurasi path agar sesuai dengan komputer yang menjalankan notebook.

## Lisensi

Belum ditetapkan. Tambahkan lisensi hanya setelah hak publikasi kode dan data dipastikan.
