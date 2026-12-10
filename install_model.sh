#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
command -v ollama >/dev/null || { echo 'Instal Ollama dahulu: https://ollama.com/download' >&2; exit 1; }
MODEL=MATARA-v10
FILE=Modelfile
GGUF=models/MATARA-Qwen2.5-7B-Instruct-v4-Ara-Q4_K_M.gguf
[[ -f "$GGUF" ]] || { echo "Berkas GGUF belum ada: $GGUF" >&2; exit 1; }
[[ "$(head -c 4 "$GGUF")" == GGUF ]] || { echo 'Berkas bukan GGUF yang valid (header salah).' >&2; exit 1; }
ollama list >/dev/null || { echo 'Ollama belum aktif. Jalankan ollama serve di terminal terpisah.' >&2; exit 1; }
ollama create "$MODEL" -f "$FILE"
printf '\nModel terdaftar: %s:latest\nPastikan OLLAMA_MODEL di .env sama dengan nama ini.\n' "$MODEL"
