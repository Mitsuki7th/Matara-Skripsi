#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
[[ -x .venv/bin/python ]] || { echo 'Jalankan bash setup.sh dahulu.'; exit 1; }
.venv/bin/python - <<'PY'
import asyncio
import json
from matara import ollama
s = asyncio.run(ollama.status())
print(json.dumps(s, indent=2, ensure_ascii=False))
raise SystemExit(0 if s['ok'] and s['model_found'] else 1)
PY
