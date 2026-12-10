# MATARA — Teman Berpikir Matematika

MATARA adalah aplikasi web pendamping belajar matematika untuk siswa SD kelas 4–6 dengan pendekatan Sokratik. Ara membimbing siswa melalui pertanyaan, petunjuk, koreksi, dan rangkuman. Aplikasi menggunakan FastAPI, HTML/CSS/JavaScript, SQLite lokal, dan Ollama.

Dikembangkan oleh Marco, Program Studi Teknik Informatika, Universitas Tarumanagara, dengan pembimbing Viny Christanti Mawardi, S.Kom., M.Kom.

## Persiapan

- Python 3.10 atau lebih baru (disarankan 3.11/3.12).
- [Ollama](https://ollama.com/download).
- RAM 16 GB atau lebih disarankan. GPU dapat mempercepat inferensi.
- Ruang kosong 12–15 GB atau lebih untuk model, salinan internal Ollama, dan dependensi.

## 1. Unduh model

Buka [repositori model MATARA di Hugging Face](https://huggingface.co/BroNotCool/MATARA-Qwen2.5-7B-GGUF), pilih **Files and versions**, lalu unduh GGUF v4 Q4_K_M. Akses mengikuti pengaturan repositori model.

Letakkan file tersebut dalam folder `models/` dengan nama:

```text
models/MATARA-Qwen2.5-7B-Instruct-v4-Ara-Q4_K_M.gguf
```

Nama tersebut harus sama dengan baris `FROM` di `Modelfile`. Jangan mengganti bobot dengan model lain. Apabila file yang sama memiliki nama berbeda, sesuaikan namanya. Bobot model tidak disertakan dalam repositori kode.

## 2. Instalasi Linux/macOS

Unduh atau clone repositori ini, lalu buka terminal di folder yang berisi `app.py`. Pastikan Ollama aktif (`ollama list`); jika belum, jalankan `ollama serve` di terminal terpisah.

```bash
bash setup.sh
bash install_model.sh
bash run.sh
```

Buka **http://127.0.0.1:8000** di browser. Pada penggunaan berikutnya cukup jalankan `bash run.sh` selama Ollama tersedia. Jika pembuatan virtual environment gagal, pasang `python3-venv` pada Ubuntu/Debian atau `python3-virtualenv` pada Fedora.

## 3. Instalasi Windows (PowerShell)

Buka PowerShell di folder proyek. Pastikan Ollama telah terpasang dan berjalan.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe configure.py
ollama create MATARA-v10 -f Modelfile
.\.venv\Scripts\python.exe start.py
```

Buka http://127.0.0.1:8000. Jika `py` tidak tersedia, gunakan `python` yang mengarah ke Python 3.

## 4. Cara menggunakan aplikasi

1. Daftar akun, pilih kelas 4, 5, atau 6 SD, lalu masuk.
2. Pilih **Mulai satu soal** dan tekan **Konek**.
3. Tunggu model siap, lalu kirim soal dan ikuti pertanyaan Ara.
4. Tekan **Selesai belajar** setelah memahami pembahasan. Riwayat tersedia di beranda.

Panduan lengkap: [Manual Book MATARA (PDF)](docs/Manual_Book_MATARA.pdf). Panduan visual menggunakan edisi 26 November 2026; untuk lokasi file model dan instalasi ikuti README ini.

## Struktur program

| Berkas/folder | Fungsi |
| --- | --- |
| `app.py`, `matara/` | Backend, autentikasi, prompt Ara, penahan, pemeriksa matematika |
| `static/` | Frontend dan aset aplikasi |
| `models/`, `Modelfile` | Lokasi GGUF dan konfigurasi Ollama |
| `docs/` | Manual program |
| `setup.sh`, `install_model.sh`, `run.sh`, `start.py` | Instalasi dan menjalankan aplikasi |
| `.env.example`, `configure.py` | Konfigurasi lokal tanpa rahasia |

Model default: `MATARA-v10:latest`. Konfigurasi `.env` dan database kosong dibuat secara otomatis. Jangan mengunggah `.env`, token admin, atau database siswa. Gunakan aplikasi pada jaringan lokal yang tepercaya, bukan langsung di internet. Jika model tidak ditemukan, periksa `ollama list` dan jalankan `bash check_model.sh` setelah setup.

## Sumber model dan dataset

- [Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct) — base model, Apache 2.0.
- [SocraticMATH](https://github.com/ECNU-ICALK/SocraticMath) — sumber dialog penelitian; ketentuan dataset CC BY-NC 4.0.
- [MathDial](https://github.com/eth-nlped/mathdial) — sumber dialog penelitian; lihat lisensi pada sumber distribusi asli (repositori GitHub mencantumkan CC BY-SA 4.0).

Dataset digunakan dalam penelitian melalui penerjemahan, preprocessing, dan adaptasi dialog. Dataset, adapter, hasil evaluasi, dan bobot model tidak disertakan dalam repositori kode ini.

## Lisensi

Belum ada lisensi terbuka yang ditetapkan untuk kode MATARA. Materi pihak ketiga tetap mengikuti ketentuan lisensi masing-masing. Untuk penggunaan atau distribusi ulang kode, aset, dan bobot model, pastikan izin yang sesuai dari pemegang hak. Tautan model tidak merupakan pemberian izin distribusi ulang atau penggunaan komersial.
