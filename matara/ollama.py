"""Klien Ollama. Model Ara (bukan aturan) yang menulis balasan tutor."""
from __future__ import annotations

import asyncio
import time

import httpx

from . import config

_inflight = 0
_waiting = 0
_lock = asyncio.Lock()
_warm = {'state': 'idle', 'started': None, 'seconds': None, 'error': None}


class OllamaUnavailable(Exception):
    pass


def _same_model(name: str) -> bool:
    want = config.OLLAMA_MODEL
    if name == want:
        return True
    base = want[:-7] if want.endswith(':latest') else want
    return name in (base, base + ':latest')


async def status() -> dict:
    """Status bertingkat: Ollama hidup? model terpasang? model sudah dimuat ke memori?"""
    result = {'ok': False, 'model_found': False, 'model_loaded': False,
              'configured_model': config.OLLAMA_MODEL, 'available_models': [],
              'warmup': dict(_warm)}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            tags = await client.get(config.OLLAMA_URL + '/api/tags')
            tags.raise_for_status()
            models = [v.get('name', '') for v in tags.json().get('models', []) if isinstance(v, dict)]
            result.update(ok=True, available_models=models, model_found=any(_same_model(m) for m in models))
            try:
                ps = await client.get(config.OLLAMA_URL + '/api/ps')
                if ps.status_code == 200:
                    loaded = ps.json().get('models', [])
                    for item in loaded:
                        if isinstance(item, dict) and (_same_model(item.get('name', '')) or _same_model(item.get('model', ''))):
                            result['model_loaded'] = True
                            vram, size = item.get('size_vram') or 0, item.get('size') or 0
                            result['gpu_percent'] = round(100 * vram / size) if size else None
                            result['expires_at'] = item.get('expires_at')
            except (httpx.HTTPError, ValueError):
                pass  # /api/ps tidak wajib; versi Ollama lama mungkin belum punya.
    except (httpx.HTTPError, ValueError, KeyError) as e:
        result['error'] = type(e).__name__
    if _warm['state'] != 'loading':
        if result['model_loaded']:
            _warm['state'] = 'ready'
        elif result['ok'] and _warm['state'] == 'ready':
            _warm['state'] = 'idle'  # keep_alive habis: Ollama sudah melepas model dari memori.
    result['warmup'] = dict(_warm)
    return result


async def warmup() -> dict:
    """Muat model ke memori (GPU/CPU) sebelum siswa mengirim soal pertama."""
    if _warm['state'] == 'loading':
        return dict(_warm)
    _warm.update(state='loading', started=time.time(), seconds=None, error=None)
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(config.OLLAMA_TIMEOUT, connect=10.0)) as client:
            # Prompt kosong = hanya memuat model (dokumentasi Ollama /api/generate).
            r = await client.post(config.OLLAMA_URL + '/api/generate',
                                  json={'model': config.OLLAMA_MODEL, 'keep_alive': config.OLLAMA_KEEP_ALIVE,
                                        'options': {'num_ctx': config.OLLAMA_NUM_CTX}})
            if r.status_code >= 400:
                raise OllamaUnavailable(f'Ollama HTTP {r.status_code}: {r.text[:200]}')
        _warm.update(state='ready', seconds=round(time.perf_counter() - started, 1))
    except (httpx.HTTPError, OllamaUnavailable) as e:
        _warm.update(state='error', error=str(e) or type(e).__name__)
    return dict(_warm)


async def unload() -> None:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            await client.post(config.OLLAMA_URL + '/api/generate',
                              json={'model': config.OLLAMA_MODEL, 'keep_alive': 0})
    except httpx.HTTPError:
        pass
    _warm.update(state='idle', started=None, seconds=None, error=None)


async def queue_status() -> dict:
    return {'waiting': _waiting, 'running': _inflight}


def build_payload(messages: list[dict], temperature: float | None = None) -> dict:
    payload = {
        'model': config.OLLAMA_MODEL,
        'messages': messages,
        'stream': False,
        'keep_alive': config.OLLAMA_KEEP_ALIVE,
        'options': {
            'temperature': config.OLLAMA_TEMPERATURE if temperature is None else temperature,
            'top_p': config.OLLAMA_TOP_P,
            'top_k': config.OLLAMA_TOP_K,
            'repeat_penalty': config.OLLAMA_REPEAT_PENALTY,
            'num_ctx': config.OLLAMA_NUM_CTX,
            'num_predict': config.OLLAMA_NUM_PREDICT,
        },
    }
    # Tanpa 'format': model dilatih menulis teks biasa, bukan JSON.
    return payload


async def chat(messages: list[dict], temperature: float | None = None) -> str:
    global _waiting, _inflight
    _waiting += 1
    acquired = False
    try:
        async with _lock:  # Satu permintaan sekaligus: GPU 6 GB tidak kuat paralel.
            _waiting -= 1
            acquired = True
            _inflight += 1
            try:
                payload = build_payload(messages, temperature)
                async with httpx.AsyncClient(timeout=httpx.Timeout(config.OLLAMA_TIMEOUT, connect=10.0)) as client:
                    response = await client.post(config.OLLAMA_URL + '/api/chat', json=payload)
                    if response.status_code == 404:
                        raise OllamaUnavailable('Model MATARA tidak ditemukan di Ollama. Periksa `ollama list`.')
                    if response.status_code >= 400:
                        raise OllamaUnavailable(f'Ollama mengembalikan HTTP {response.status_code}: {response.text[:300]}')
                    result = response.json()
                reply = result.get('message', {}).get('content')
                if not isinstance(reply, str) or not reply.strip():
                    raise OllamaUnavailable('Ollama menghasilkan respons kosong.')
                _warm.update(state='ready')
                return reply
            except httpx.TimeoutException as e:
                raise OllamaUnavailable('Ollama melewati batas waktu. Model mungkin sedang dimuat atau kehabisan memori.') from e
            except httpx.HTTPError as e:
                raise OllamaUnavailable('Tidak bisa menghubungi Ollama. Pastikan layanan Ollama aktif.') from e
            except (ValueError, KeyError, TypeError) as e:
                raise OllamaUnavailable('Format respons HTTP Ollama tidak dapat dibaca.') from e
            finally:
                _inflight -= 1
    finally:
        if not acquired:
            _waiting -= 1


async def extract(messages: list[dict], schema: dict) -> str:
    """Panggilan terpisah untuk MEMBACA angka soal menjadi JSON (lihat ekstrak.py).

    Temperature 0, keluaran dibatasi skema JSON, dan tidak pernah dipakai untuk menulis balasan Ara.
    """
    global _waiting, _inflight
    _waiting += 1
    acquired = False
    try:
        async with _lock:
            _waiting -= 1
            acquired = True
            _inflight += 1
            try:
                payload = {
                    'model': config.EXTRACT_MODEL or config.OLLAMA_MODEL,
                    'messages': messages,
                    'stream': False,
                    'keep_alive': config.OLLAMA_KEEP_ALIVE,
                    'format': schema,
                    'options': {'temperature': 0, 'top_p': 1, 'num_ctx': config.OLLAMA_NUM_CTX, 'num_predict': 256},
                }
                async with httpx.AsyncClient(timeout=httpx.Timeout(config.OLLAMA_TIMEOUT, connect=10.0)) as client:
                    response = await client.post(config.OLLAMA_URL + '/api/chat', json=payload)
                    if response.status_code >= 400:
                        raise OllamaUnavailable(f'Ollama HTTP {response.status_code}')
                    return response.json().get('message', {}).get('content') or ''
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
                raise OllamaUnavailable('Ekstraksi soal gagal.') from e
            finally:
                _inflight -= 1
    finally:
        if not acquired:
            _waiting -= 1
