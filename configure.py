"""Buat konfigurasi lokal tanpa menyertakan token admin dalam repositori."""
from pathlib import Path
import re
import secrets

root = Path(__file__).resolve().parent
path = root / '.env'
if not path.exists():
    path.write_text((root / '.env.example').read_text(encoding='utf-8'), encoding='utf-8')
text = path.read_text(encoding='utf-8')
match = re.search(r'^ADMIN_TOKEN[ 	]*=[ 	]*([^\r\n]*)', text, re.M)
if not match or len(match.group(1).strip()) < 24:
    token = secrets.token_urlsafe(32)
    if match:
        text = text[:match.start()] + 'ADMIN_TOKEN=' + token + text[match.end():]
    else:
        text = text.rstrip() + '\nADMIN_TOKEN=' + token + '\n'
    path.write_text(text, encoding='utf-8')
try:
    path.chmod(0o600)
except OSError:
    pass
(root / 'data').mkdir(exist_ok=True)
print('Konfigurasi lokal siap. Jangan unggah .env atau data/.')
