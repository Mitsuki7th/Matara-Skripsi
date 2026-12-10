"""Satu sumber pengaturan aplikasi (versi LLM-only: tidak ada solver, validator, atau penjaga)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')


def str_env(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


def float_env(name: str, default: float) -> float:
    try:
        return float(str_env(name, str(default)))
    except ValueError:
        return default


def int_env(name: str, default: int) -> int:
    try:
        return int(str_env(name, str(default)))
    except ValueError:
        return default


APP_HOST = str_env('APP_HOST', '127.0.0.1')
APP_PORT = int_env('APP_PORT', 8000)
DATABASE_PATH = Path(str_env('MATARA_DB', str(ROOT / 'data' / 'matara.sqlite3'))).expanduser()

# --- Ollama -------------------------------------------------------------------
OLLAMA_URL = str_env('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
OLLAMA_MODEL = str_env('OLLAMA_MODEL', 'MATARA-v10:latest')
OLLAMA_TIMEOUT = float_env('OLLAMA_TIMEOUT_SECONDS', 300)
OLLAMA_KEEP_ALIVE = str_env('OLLAMA_KEEP_ALIVE', '30m')

# Backend SELALU mengirim opsi ini, jadi nilai di sini yang berlaku, BUKAN Modelfile (0.7).
# Notebook menguji model secara greedy (do_sample=False); 0.3 dekat dengan itu tetapi tidak kaku.
# num_predict 320: balasan terpanjang di data latih ±670 karakter (±220 token).
OLLAMA_TEMPERATURE = float_env('OLLAMA_TEMPERATURE', 0.3)
OLLAMA_TOP_P = float_env('OLLAMA_TOP_P', 0.8)
OLLAMA_TOP_K = int_env('OLLAMA_TOP_K', 20)
OLLAMA_REPEAT_PENALTY = float_env('OLLAMA_REPEAT_PENALTY', 1.05)
OLLAMA_NUM_CTX = int_env('OLLAMA_NUM_CTX', 4096)
OLLAMA_NUM_PREDICT = int_env('OLLAMA_NUM_PREDICT', 320)

# --- Penahan (lihat matara/guard.py dan matara/penahan.py) ------------------------
def flag_env(name: str, default: str = '1') -> bool:
    return str_env(name, default).lower() not in ('0', 'false', 'off', 'tidak')


GUARD_ENABLED = flag_env('MATARA_GUARD')            # penahan input: di luar matematika, identitas
CHECK_IDENTITY = flag_env('MATARA_CEK_IDENTITAS')   # Ara keluar persona (Qwen/AI/model bahasa)
CHECK_KASAR = flag_env('MATARA_CEK_KASAR')          # kata tidak pantas untuk anak
CHECK_BOCOR = flag_env('MATARA_CEK_BOCOR')          # jawaban akhir di giliran pertama
CHECK_HITUNG = flag_env('MATARA_CEK_HITUNG')        # hitungan salah di balasan Ara
CHECK_VONIS = flag_env('MATARA_CEK_VONIS')          # Ara menyalahkan hitungan siswa yang sebenarnya benar
CHECK_KARANGAN = flag_env('MATARA_CEK_KARANGAN')    # Ara mengarang soal sebelum siswa memberi soal
CHECK_NADA = flag_env('MATARA_CEK_NADA')            # nada keras ("kamu hitung salah")
# Pemeriksa jawaban (dikembalikan dari v9): backend menghitung kunci jawaban soal lalu memeriksa
# apakah Ara membenarkan jawaban siswa yang salah, dan menutup soal bila jawaban siswa sudah benar.
CHECK_KUNCI = flag_env('MATARA_CEK_KUNCI')
# Bantuan berlebih: Ara memberi contoh hitungan atau daftar angka baru (mis. semua faktor) sebelum siswa mencoba.
CHECK_BANTUAN = flag_env('MATARA_CEK_BANTUAN')
# Batas belum paham (arahan dosen pembimbing): setelah siswa 3 kali menyatakan belum paham dalam satu sesi,
# Ara membahas cara penyelesaian dan jawaban akhirnya.
BATAS_BINGUNG = max(0, int_env('MATARA_BATAS_BINGUNG', 3))   # 0 = aturan dimatikan
EXTRACT_ENABLED = flag_env('MATARA_EKSTRAK', '0')   # 1 = bila pola kata gagal, model membaca angka soal (bawaan mati: bacaan model v4 sering keliru)
EXTRACT_MODEL = str_env('MATARA_EKSTRAK_MODEL', '') or None   # kosong = model yang sama (hemat VRAM)
# Bila melanggar, model menghasilkan ulang dengan pesan yang sama. 1 = maksimal 2 panggilan per giliran.
PENAHAN_RETRIES = max(0, min(3, int_env('MATARA_PENAHAN_RETRIES', 1)))
# Balasan Ara di data latih: median 148, maksimum 669 karakter.
MAX_REPLY_CHARS = max(200, int_env('MATARA_MAX_REPLY_CHARS', 700))

# --- Riwayat percakapan ---------------------------------------------------------
# Data latih: 3–8 giliran Ara per dialog. Riwayat dikirim utuh;
# bila melewati anggaran, giliran tengah dipangkas, tetapi SOAL (pesan pertama) selalu ikut.
HISTORY_MAX_TURNS = max(1, min(40, int_env('MATARA_HISTORY_TURNS', 16)))
HISTORY_TOKEN_BUDGET = max(512, OLLAMA_NUM_CTX - OLLAMA_NUM_PREDICT - 400)

MAX_USER_CHARS = 2500
COOKIE_SECURE = str_env('COOKIE_SECURE', 'false').lower() == 'true'
ADMIN_TOKEN = str_env('ADMIN_TOKEN', '')

# Prompt WAJIB sama persis dengan prompt saat training model yang dipakai:
#   prompt Ara v4 dari MATARA_dataset_v4 (1.841 + 99 dialog; dicek tes SHA-256).
SYS_PROMPT = (ROOT / 'matara' / 'system_prompt.txt').read_text(encoding='utf-8').strip()
