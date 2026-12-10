#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if [ ! -x .venv/bin/python ]; then echo '[ERROR] Jalankan ./setup.sh dahulu.' >&2; exit 1; fi

# .env TIDAK dijalankan sebagai skrip bash (dulu: ". ./.env"), karena nilai berspasi atau komentar
# di baris yang sama membuat bash mengira kata berikutnya adalah perintah ("schema: command not found").
# Backend membaca .env sendiri lewat python-dotenv; di sini hanya diambil nilai untuk ditampilkan.
env_get() {
  local key="$1" def="$2" val=""
  if [ -f .env ]; then
    val="$(grep -E "^[[:space:]]*${key}[[:space:]]*=" .env | tail -1 | cut -d= -f2- || true)"
    val="${val%%#*}"                                  # buang komentar di baris yang sama
    val="$(printf '%s' "$val" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^["'\'']//' -e 's/["'\'']$//')"
  fi
  printf '%s' "${val:-$def}"
}

APP_HOST="$(env_get APP_HOST 127.0.0.1)"
APP_PORT="$(env_get APP_PORT 8000)"
MODEL="$(env_get OLLAMA_MODEL MATARA-v10:latest)"
TEMP="$(env_get OLLAMA_TEMPERATURE 0.3)"
TURNS="$(env_get MATARA_HISTORY_TURNS 16)"

echo '[MATARA] Aplikasi: http://'"$APP_HOST:$APP_PORT"
echo '[MATARA] Admin:    http://'"$APP_HOST:$APP_PORT"'/admin'
echo '[MATARA] Model:    '"$MODEL"' · temperature '"$TEMP"' · keluaran teks biasa (persona Ara)'
if grep -qE '^[[:space:]]*OLLAMA_FORMAT[[:space:]]*=[[:space:]]*(schema|json)' .env 2>/dev/null; then
  echo '[INFO] OLLAMA_FORMAT di .env diabaikan: model Ara dilatih menulis teks biasa, bukan JSON.'
fi
if [ "$TURNS" -lt 10 ] 2>/dev/null; then
  echo '[PERINGATAN] MATARA_HISTORY_TURNS < 10 (nilai lama v8). Disarankan 16 agar percakapan panjang tetap utuh.'
fi
exec .venv/bin/python -m uvicorn app:app --host "$APP_HOST" --port "$APP_PORT"
