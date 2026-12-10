"""Jembatan tipis antara model Ara (matara-v4) dan situs.

Model dilatih dengan data MATARA_SFT_GABUNGAN_1586: system prompt Ara -> user <-> assistant,
dengan balasan Ara berupa TEKS BIASA (tanpa JSON, tanpa label RHRS). Modul ini:
  1. menyusun pesan persis seperti format training,
  2. membersihkan keluaran (giliran siswa palsu, awalan "Ara:"),
  3. menjalankan penahan keluaran; bila melanggar, model menghasilkan ulang dengan pesan yang sama,
  4. memilih pose Ara untuk tampilan (hanya kosmetik, tidak memengaruhi model).
"""
from __future__ import annotations

import re

from . import config, guard, mathsolver, penahan, solver, validator


class InvalidModelResponse(Exception):
    pass


def estimate_tokens(text: str) -> int:
    return len(text) // 3 + 6        # perkiraan kasar Qwen untuk teks Indonesia


def select_history(history: list[dict]) -> list[dict]:
    """Giliran pertama (berisi soal) SELALU ikut; bila terlalu panjang, giliran tengah dibuang."""
    if not history:
        return []
    turns = history[-config.HISTORY_MAX_TURNS:]
    if history[0] is not turns[0]:
        turns = [history[0]] + turns[1:]

    def cost(t: dict) -> int:
        return estimate_tokens(t['user_message']) + estimate_tokens(t['assistant_response'])

    budget = config.HISTORY_TOKEN_BUDGET - estimate_tokens(config.SYS_PROMPT)
    first, rest = turns[0], turns[1:]
    used, kept = cost(first), []
    for t in reversed(rest):
        c = cost(t)
        if used + c > budget:
            break
        kept.append(t)
        used += c
    return [first] + list(reversed(kept))


def make_messages(history: list[dict], user_text: str) -> list[dict]:
    """Format identik dengan data latih: system -> user -> assistant (teks) -> ... -> user."""
    messages = [{'role': 'system', 'content': config.SYS_PROMPT}]
    for t in select_history(history):
        messages.append({'role': 'user', 'content': guard.normalize(t['user_message'])})
        messages.append({'role': 'assistant', 'content': t['assistant_response']})
    messages.append({'role': 'user', 'content': guard.normalize(user_text)})   # 'brp' -> 'berapa', dst.
    return messages


# ---------------------------------------------------------------- pose (kosmetik)
_PRAISE = re.compile(r'^\s*(benar|betul|tepat|hebat|bagus|keren|mantap|pintar|yap|ya,? betul|sip)\b'
                     r'|^[^.!?]*(?<!tidak )(?<!belum )(?<!kurang )\b(dengan benar|sudah benar|sudah tepat|benar sekali)\b', re.I)
_WRONG = re.compile(r'\b(belum tepat|kurang tepat|belum benar|keliru|hampir|salah|coba periksa|coba cek|perhatikan lagi)\b', re.I)
_HINT = re.compile(r'\b(coba|petunjuk|ingat|misalnya|contoh|bayangkan|gimana kalau|bagaimana kalau)\b', re.I)


def pose_for(text: str) -> str:
    """Pose chibi Ara di layar. Bukan label RHRS dan tidak dikirim ke model."""
    asks = '?' in text
    if _PRAISE.search(text) and not asks:
        return 'celebrate'          # konfirmasi + rangkuman (akhir soal)
    if _WRONG.search(text):
        return 'wrong'              # menyemangati memperbaiki
    if _PRAISE.search(text):
        return 'hint'               # memuji langkah, lalu lanjut bertanya
    if _HINT.search(text):
        return 'hint'
    return 'explain' if asks else 'idle'


# ---------------------------------------------------------------- pemeriksa jawaban (kunci backend)
_ANGKA = re.compile(r'\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|\d+(?:[.,]\d+)*')
_PUJI_AWAL = re.compile(r'^\W*(?:betul|benar|tepat|bagus|hebat|keren|pintar|mantap|sip|yap|ya|iya)\b'
                        r'|\b(?:sudah benar|sudah tepat|benar sekali|tepat sekali|jawabanmu benar)\b', re.I)
_KOREKSI = re.compile(r'\b(belum|kurang|bukan|tidak|hampir|salah|keliru|periksa|cek lagi|coba lagi)\b', re.I)


_BIL = r'\d+(?:[.,]\d+)*(?:\s*/\s*\d+)?'
_OP = r'\s*([×x*·:÷/+\-−])\s*'
_EKSPR = re.compile(r'(?<![\d.,/])(' + _BIL + r'(?:' + _OP.replace('(', '(?:') + _BIL + r')+)(?:\s*[²³])?')


def _nilai_ekspr(teks: str):
    """Nilai deret hitung sederhana kiri-ke-kanan dengan prioritas × dan :, mis. '8 × 6 × 5', '2 × (8 + 6)' tidak didukung."""
    try:
        bagian = re.split(_OP, teks.strip())
        bil = [mathsolver.to_fraction(b) for b in bagian[0::2]]
        ops = bagian[1::2]
        # prioritas kali/bagi
        nilai, op_sisa = [bil[0]], []
        for op, b in zip(ops, bil[1:]):
            if op in '×x*·':
                nilai[-1] = nilai[-1] * b
            elif op in ':÷/':
                nilai[-1] = nilai[-1] / b
            else:
                nilai.append(b); op_sisa.append(op)
        hasil = nilai[0]
        for op, b in zip(op_sisa, nilai[1:]):
            hasil = hasil + b if op == '+' else hasil - b
        return hasil
    except Exception:
        return None


def nilai_antara(kunci, history: list[dict]) -> set:
    """Nilai langkah antara yang wajar: hasil hitungan yang ditanyakan Ara di giliran terakhir
    (mis. "berapa hasil 8 × 6?") dan hasil awalan rumus kunci (8 × 6 dari 8 × 6 × 5)."""
    calon = set()
    teks = []
    if history:
        teks.append(history[-1].get('assistant_response') or '')
    if kunci is not None and getattr(kunci.jawaban, 'cara', None):
        cara = str(kunci.jawaban.cara)
        teks.append(cara)
        m = _EKSPR.search(cara)
        if m:   # semua awalan deret: 8 × 6 × 5 -> 8 × 6
            bagian = re.split(_OP, m.group(1))
            for k in range(3, len(bagian), 2):
                v = _nilai_ekspr(''.join(bagian[:k]))
                if v is not None:
                    calon.add(v)
    for t in teks:
        for m in _EKSPR.finditer(t):
            v = _nilai_ekspr(m.group(1))
            if v is not None:
                calon.add(v)
                if m.group(0).rstrip().endswith('²'):
                    calon.add(v * v)
    return calon


_PANGKAT_SATUAN = re.compile(r'\b((?:mm|cm|dm|m|km|meter|senti(?:meter)?))\s*(?:\^\s*)?[23²³]\b', re.I)


def tanpa_pangkat_satuan(teks: str) -> str:
    """'240 cm3' / '48 cm^2' -> '240 cm' / '48 cm' agar angka 3 atau 2 pada satuan tidak dibaca sebagai jawaban."""
    return _PANGKAT_SATUAN.sub(r'\1', teks or '')


def status_jawaban(kunci, history: list[dict], user_text: str) -> str:
    """'benar' / 'langkah' (hasil langkah antara yang benar) / 'salah' / '' (belum ada jawaban berangka atau tanpa kunci)."""
    if kunci is None or not history:
        return ''
    if kunci.jawaban.nilai is None:            # jawaban berupa teks, mis. "pukul 08.24"
        return 'benar' if kunci.menyebut(user_text) else ''
    angka = list(re.finditer(r'(' + _ANGKA.pattern + r')(?:\s*(ribu|rb|juta)\b)?', tanpa_pangkat_satuan(user_text), re.I))
    if not angka:
        return ''
    m = angka[-1]                                 # jawaban siswa = angka terakhir yang ia tulis
    nilai = mathsolver.to_fraction(m.group(1))
    if nilai is not None and m.group(2):
        nilai *= 1_000_000 if m.group(2).lower() == 'juta' else 1000
    benar = (nilai is not None and nilai == kunci.jawaban.nilai) or mathsolver.menyebut(m.group(1), kunci.jawaban.nilai)
    if benar:
        return 'benar'
    if nilai is not None and nilai in nilai_antara(kunci, history):
        return 'langkah'      # mis. Ara bertanya "berapa 8 × 6?" lalu siswa menjawab 48: langkah benar, bukan jawaban salah
    return 'salah'


def hitungan_siswa_salah(user_text: str) -> list:
    """Hitungan eksplisit siswa yang salah, mis. '100 ribu - 10 ribu = 70 ribu' (tanpa perlu kunci soal)."""
    return validator.check(user_text or '')


def periksa_kunci(text: str, kunci, status: str, user_text: str) -> list[str]:
    issues = []
    if config.CHECK_KUNCI and status != 'benar' and hitungan_siswa_salah(user_text):
        if _PUJI_AWAL.search(text) and not _KOREKSI.search(text):
            issues.append('puji_salah')               # Ara membenarkan hitungan siswa yang salah
        if re.search(r'selesai\s+belajar', text, re.I):
            issues.append('puji_salah')               # menutup soal padahal hitungan siswa salah
    if kunci is None or not config.CHECK_KUNCI:
        return sorted(set(issues))
    if status == 'salah':
        if _PUJI_AWAL.search(text) and not _KOREKSI.search(text):
            issues.append('puji_salah')               # Ara membenarkan jawaban yang salah
        if kunci.layak_dijaga_awal() and kunci.menyebut(text):
            issues.append('bocor')                    # Ara menyebut jawaban akhir sebelum siswa menemukannya
    elif status in ('', 'langkah') and kunci.layak_dijaga_awal() and kunci.menyebut(text) and not kunci.menyebut(user_text):
        issues.append('bocor')
    return sorted(set(issues))


def penutup_kunci(kunci) -> str:
    """Konfirmasi + rangkuman langkah + ajakan Selesai belajar, sesuai gaya penutup data latih v4."""
    cara = f' Kita mendapatkannya dari {kunci.jawaban.cara}.' if kunci.jawaban.cara else ''
    jawab = kunci.kalimat_jawaban()
    if re.search(r'\d,\d', kunci.soal or '') and kunci.jawaban.nilai is not None:
        desimal = mathsolver.fmt_desimal(kunci.jawaban.nilai)      # soal desimal dijawab dengan desimal
        if desimal:
            jawab = desimal + (f' {kunci.jawaban.satuan}' if kunci.jawaban.satuan else '')
    return (f'Betul, {jawab}. Kamu sudah menemukan jawabannya sendiri.{cara} '
            'Kalau masih ada langkah yang membingungkan, tanyakan saja. Kalau sudah paham, tekan Selesai belajar.')


# ---------------------------------------------------------------- bantuan berlebih (RHRS: satu petunjuk kecil)
_DAFTAR = re.compile(r'\d+(?:[.,]\d+)?(?:\s*(?:,|dan)\s*\d+(?:[.,]\d+)?){3,}')
_CONTOH = re.compile(r'\b(?:contoh(?:nya)?|misalnya)\b', re.I)
_HITUNGAN = re.compile(r'\d+(?:[.,]\d+)?\s*(?:[+\-−×x*:÷/]|dikali|dibagi|ditambah|dikurangi)\s*\d')

PETUNJUK_SISWA = {
    'fpb': 'Coba tulis dulu faktor-faktor dari bilangan yang pertama. Bilangan apa saja yang bisa membagi habis bilangan itu?',
    'kpk': 'Coba tulis beberapa kelipatan dari bilangan yang lebih besar dulu. Apa saja kelipatannya?',
    'pecahan_tambah': 'Coba lihat penyebut kedua pecahan dulu. Apakah penyebutnya sudah sama?',
    'pecahan_kurang': 'Coba lihat penyebut kedua pecahan dulu. Apakah penyebutnya sudah sama?',
    'pecahan_kali': 'Coba kalikan pembilang dengan pembilang dulu. Berapa hasilnya?',
    'pecahan_bagi': 'Coba ubah pecahan pembaginya menjadi kebalikannya dulu. Pecahan apa yang kamu dapat?',
    'luas_persegi_panjang': 'Luas persegi panjang dihitung dari panjang dan lebarnya. Berapa panjang dan lebar di soal ini?',
    'luas_segitiga': 'Luas segitiga memakai alas dan tinggi. Berapa alas dan tingginya di soal ini?',
    'volume_balok': 'Volume balok memakai panjang, lebar, dan tinggi. Ukuran mana saja yang ada di soal?',
    'volume_kubus': 'Volume kubus memakai panjang rusuknya. Berapa panjang rusuk di soal ini?',
    'keliling_persegi': 'Persegi punya empat sisi yang sama panjang. Berapa panjang satu sisinya?',
    'rata_rata': 'Coba jumlahkan semua datanya dulu. Berapa jumlahnya?',
}
PETUNJUK_UMUM = ('Tidak apa-apa kalau belum tahu. Kita mulai dari langkah kecil, ya: '
                 'apa yang diketahui dan apa yang ditanyakan di soal ini?')


def _angka(teks: str) -> set[str]:
    return {a.replace(' ', '') for a in _ANGKA.findall(teks or '')}


def bantuan_berlebih(text: str, konteks: str) -> bool:
    """Ara memberi daftar angka baru (mis. semua faktor) atau contoh hitungan sendiri.

    Pada RHRS, petunjuk (heuristic) cukup satu langkah kecil; siswa yang menulis daftar atau hitungannya.
    """
    baru = _angka(text) - _angka(konteks)
    if _DAFTAR.search(text) and len(baru) >= 3:
        return True
    return bool(_CONTOH.search(text)) and (len(baru) >= 2 or bool(_HITUNGAN.search(text)))


def petunjuk_kecil(text: str, kunci, konteks: str) -> str:
    """Pertahankan kalimat penjelasan Ara yang tidak memuat angka baru, lalu tambah satu petunjuk kecil."""
    lama = _angka(konteks)
    simpan = []
    for k in re.split(r'(?<=[.!?])\s+', text.strip()):
        if _CONTOH.search(k) or '?' in k or (_angka(k) - lama):
            break
        simpan.append(k)
    tanya = PETUNJUK_SISWA.get(getattr(kunci, 'jenis', ''), '') if kunci is not None else ''
    if not tanya:
        if kunci is not None and kunci.jenis.startswith('luas_persegi'):
            tanya = PETUNJUK_SISWA['luas_persegi_panjang']
        else:
            tanya = PETUNJUK_UMUM if not simpan else 'Coba kamu mulai dari langkah pertama. Apa yang akan kamu cari dulu?'
    return ' '.join(simpan + [tanya]).strip()


# ---------------------------------------------------------------- batas belum paham (3 kali)
_BINGUNG = re.compile(r'\b(?:tidak|belum|kurang|masih\s+belum|masih\s+tidak)\s+(?:\w+\s+)?(?:paham|ngerti|mengerti|tahu|tau|'
                      r'bisa|nangkep|jelas)\b|\bbingung\b|\b(?:nyerah|menyerah)\b', re.I)
CATATAN_PEMBAHASAN = ('\n\n(Siswa sudah tiga kali menyatakan belum paham. Sekarang bahas cara penyelesaian soal ini langkah '
                      'demi langkah dengan bahasa sederhana, sebutkan jawaban akhirnya, lalu ajak siswa menekan Selesai belajar.)')


def bingung(teks: str) -> bool:
    return bool(_BINGUNG.search(guard.normalize(teks or '')))


def jumlah_bingung(history: list[dict], user_text: str) -> int:
    return sum(bingung(t['user_message']) for t in history) + bingung(user_text)


def pembahasan_kunci(kunci) -> str:
    """Pembahasan baku dari kunci backend: cara, jawaban akhir, dan ajakan Selesai belajar."""
    j = kunci.jawaban
    angka = mathsolver.fmt(j.nilai) if j.nilai is not None else ''
    if re.search(r'\d,\d', kunci.soal or '') and j.nilai is not None:
        angka = mathsolver.fmt_desimal(j.nilai) or angka
    hasil = (angka + (f' {j.satuan}' if j.satuan else '')).strip() or kunci.kalimat_jawaban()
    langkah = f' Langkahnya: {j.cara} = {hasil}.' if j.cara else ''
    return (f'Tidak apa-apa, kita bahas bersama, ya.{langkah} Jadi jawabannya {hasil}. Coba baca lagi langkah tadi '
            'pelan-pelan, lalu tanyakan bagian yang masih membingungkan. Kalau sudah paham, tekan Selesai belajar.')


def cadangan_salah(user_text: str) -> str:
    salah = hitungan_siswa_salah(user_text)
    if salah:
        kiri = re.split(r'\s*(?:=|adalah|yaitu|menjadi|sama dengan|hasilnya|jadi)\s*', salah[0].snippet)[0]
        return (f'Hmm, coba kita cek lagi bagian ini, ya: {kiri}. '
                'Coba hitung pelan-pelan sekali lagi. Berapa hasilnya?')
    angka = _ANGKA.findall(tanpa_pangkat_satuan(user_text))
    sebut = f' {angka[-1]}' if angka else ' jawaban itu'
    return (f'Hmm, coba kita periksa lagi, ya. Bagaimana kamu mendapatkan{sebut}? '
            'Ceritakan langkahmu satu per satu supaya kita bisa cek bersama.')


# ---------------------------------------------------------------- satu giliran
async def respond(history: list[dict], user_text: str, chat_fn, extract_fn=None) -> dict:
    messages = make_messages(history, user_text)
    kunci = None
    if config.CHECK_KUNCI:
        try:
            kunci = await solver.cari_kunci(history, user_text, extract_fn if config.EXTRACT_ENABLED else None)
        except Exception:                 # kunci hanya pengaman tambahan; kegagalannya tidak menghentikan Ara
            kunci = None
    status = status_jawaban(kunci, history, user_text)
    # Batas belum paham: pada pernyataan bingung ke-3 (dan seterusnya), Ara membahas cara dan jawaban akhir.
    if config.BATAS_BINGUNG and history and bingung(user_text) and jumlah_bingung(history, user_text) >= config.BATAS_BINGUNG:
        if kunci is not None:
            text = pembahasan_kunci(kunci)
            return {'content': text, 'pose': pose_for(text), 'attempts': 0, 'flags': ['pembahasan', 'pembahasan_kunci'],
                    'kunci': f'{kunci.jenis}:{kunci.kalimat_jawaban()}'}
        messages = make_messages(history, user_text)
        messages[-1] = {'role': 'user', 'content': messages[-1]['content'] + CATATAN_PEMBAHASAN}
        text = penahan.clean(await chat_fn(messages))
        flags = ['pembahasan']
        if not text or penahan.periksa(text, first_turn=False, student_text=user_text) and \
                set(penahan.periksa(text, first_turn=False, student_text=user_text)) & {'identitas', 'kasar'}:
            text = ('Tidak apa-apa, kita bahas bersama, ya. Coba tuliskan lagi soalnya, nanti kita kerjakan langkah demi '
                    'langkah sampai ketemu jawabannya.')
            flags.append('cadangan')
        if not re.search(r'selesai\s+belajar', text, re.I):
            text = text.rstrip() + ' Kalau sudah paham, tekan Selesai belajar.'
        return {'content': text, 'pose': pose_for(text), 'attempts': 1, 'flags': flags}
    konteks = ' '.join([t['user_message'] for t in history] + [user_text])   # angka yang sudah ditulis siswa
    first_turn = not history
    flags: list[str] = []
    attempts, text, ok = 0, '', False
    last_issues: list[str] = []
    last_text = ''
    for attempt in range(config.PENAHAN_RETRIES + 1):
        temperature = None if attempt == 0 else min(0.9, config.OLLAMA_TEMPERATURE + 0.2 * attempt)
        attempts += 1
        candidate = penahan.clean(await chat_fn(messages, temperature=temperature))
        if not candidate:
            flags.append('kosong')
            continue
        issues = penahan.periksa(candidate, first_turn=first_turn, student_text=user_text)
        issues += periksa_kunci(candidate, kunci, status, user_text)
        if config.CHECK_BANTUAN and status != 'benar' and bantuan_berlebih(candidate, konteks):
            issues.append('bantuan_berlebih')
        if not issues:
            text, ok = candidate, True
            break
        flags.extend(issues)
        last_issues = issues
        last_text = candidate
        if set(issues) <= penahan.SOFT_ISSUES:
            text = candidate             # masalah ringan: simpan sebagai cadangan terbaik
    if not ok:
        if text and set(last_issues) <= penahan.SOFT_ISSUES:
            pass                         # nada keras yang bertahan: tetap dipakai, sudah dicatat
        elif not last_issues:            # semua percobaan kosong
            raise InvalidModelResponse('Ara belum berhasil menulis balasan.')
        elif last_issues == ['bantuan_berlebih']:
            text = petunjuk_kecil(last_text, kunci, konteks)
            flags.append('petunjuk_kecil')
        elif 'puji_salah' in last_issues or ('bocor' in last_issues and (status == 'salah' or hitungan_siswa_salah(user_text))):
            text = cadangan_salah(user_text)
            flags.append('cadangan')
        else:
            text = penahan.cadangan(last_issues, user_text)
            flags.append('cadangan')
    # Jawaban siswa cocok dengan kunci, tetapi Ara belum menutup soal: pakai penutup baku.
    if (config.CHECK_KUNCI and status == 'benar' and kunci is not None
            and not (re.search(r'selesai\s+belajar', text, re.I) and '?' not in text)):
        text = penutup_kunci(kunci)
        flags.append('penutup_kunci')
    if len(text) > config.MAX_REPLY_CHARS:
        text = penahan.truncate(text, config.MAX_REPLY_CHARS)
        flags.append('panjang')
    out = {'content': text, 'pose': pose_for(text), 'attempts': attempts, 'flags': sorted(set(flags))}
    if kunci is not None:
        out['kunci'] = f'{kunci.jenis}:{kunci.kalimat_jawaban()}'
    return out
