"""Jalankan server dengan konfigurasi yang sama pada Windows dan Linux."""
import os
from pathlib import Path
import uvicorn

if __name__ == '__main__':
    os.chdir(Path(__file__).resolve().parent)
    from matara import config
    print(f'MATARA: http://{config.APP_HOST}:{config.APP_PORT} | {config.OLLAMA_MODEL}')
    uvicorn.run('app:app', host=config.APP_HOST, port=config.APP_PORT)
