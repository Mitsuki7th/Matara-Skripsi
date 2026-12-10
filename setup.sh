#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
command -v python3 >/dev/null || { echo 'Instal Python 3 terlebih dahulu.' >&2; exit 1; }
python3 -m venv .venv || { echo 'Instal python3-venv / python3-virtualenv.' >&2; exit 1; }
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python configure.py
printf '\n[MATARA] Setup selesai. Letakkan GGUF di models/, jalankan bash install_model.sh, lalu bash run.sh.\n'
