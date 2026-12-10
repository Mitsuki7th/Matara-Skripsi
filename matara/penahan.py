"""Penahan KELUARAN: memeriksa balasan model, tidak pernah mengarahkan model.

Prinsip:
  - Tidak ada catatan tersembunyi. Bila ada pelanggaran, model menghasilkan ulang dengan
    pesan yang SAMA PERSIS (hanya temperature sedikit naik).
  - Maksimal 1 + PENAHAN_RETRIES panggilan per giliran.
  - Bila tetap melanggar, siswa mendapat kalimat cadangan dalam suara Ara, tanpa angka.
  - Setiap pelanggaran dicatat (kolom `flags`) untuk dilaporkan di hasil penelitian.

Pemeriksaan (masing-masing bisa dimatikan lewat .env):
  bocor_awal  giliran pertama, siswa belum mencoba, tapi Ara sudah menyebut jawaban akhir
  hitung      Ara menulis hitungan yang salah (A + B = C, P% dari N = M) -> validator.py
  identitas   Ara keluar dari persona: menyebut Qwen/Alibaba/"model bahasa"/"sebagai AI"
  kasar       kata yang tidak pantas untuk anak
  vonis_keliru  Ara bilang "hitunganmu salah" padahal semua hitungan eksplisit siswa benar
  soal_karangan  giliran pertama tanpa angka dari siswa, tapi Ara memunculkan hitungan sendiri ("45 : 9")
  nada_keras  "kamu hitung salah", "jawabanmu salah" (diulang sekali; bila tetap, dipakai dan dicatat)
  panjang     balasan jauh lebih panjang dari gaya data latih (dipotong, tidak diulang)
"""
from __future__ import annotations

import re

from . import config, validator

# ---------------------------------------------------------------- pembersihan teks
# Model kadang melanjutkan menulis giliran siswa. Potong di penanda giliran berikutnya.
_TURN_CUT = re.compile(r'(?:<\|im_(?:start|end)\|>|<\|endoftext\|>|\n\s*(?:user|siswa|murid|kamu)\s*:)', re.I)
_PREFIX = re.compile(r'^\s*(?:assistant|ara|matara)\s*:\s*', re.I)


def clean(raw: str) -> str:
    text = _TURN_CUT.split(raw or '', maxsplit=1)[0]
    text = _PREFIX.sub('', text.strip())
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def truncate(text: str, limit: int) -> str:
    """Potong di akhir kalimat terdekat sebelum `limit` karakter."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    ends = [m.end() for m in re.finditer(r'[.!?](?=\s|$)', cut)]
    return (cut[:ends[-1]] if ends else cut.rsplit(' ', 1)[0] + '…').strip()


# ---------------------------------------------------------------- pemeriksaan
IDENTITY_DRIFT = re.compile(
    r'\b(qwen|alibaba|tongyi|openai|chatgpt|model bahasa|language model|large language|'
    r'sebagai (?:sebuah )?(?:ai|kecerdasan buatan|asisten virtual|model)|saya adalah (?:ai|asisten))\b', re.I)
# 'anjing'/'babi' sengaja tidak dimasukkan: sering muncul sebagai hewan di soal cerita.
KASAR = re.compile(
    r'\b(bodoh|goblok|tolol|bego|dungu|idiot|bangsat|kampret|sialan|brengsek|'
    r'payah banget|bodo amat)\b', re.I)
FINAL_ANSWER = re.compile(
    r'\b(?:jadi[, ]+)?(?:jawaban(?:nya| akhirnya| akhir)?|hasil(?:nya| akhirnya| akhir)?)\s*'
    r'(?:adalah|yaitu|ialah|=|sama dengan)\s*[\d(]', re.I)
STUDENT_TRIED = re.compile(
    r'\b(aku|saya)\s+(dapat|jawab|kira|pikir|hitung|rasa|coba)|\bjawaban(ku| aku| saya)\b|\bhasil(ku| aku)\b'
    r'|\bmenurut(ku| aku| saya)\b|\bbenar\s*(kan|gak|tidak|nggak)\b|=\s*\d', re.I)

# Vonis "salah" yang ditujukan ke HITUNGAN siswa (bukan ke konsep/langkah).
CALC_WRONG = re.compile(
    r'\b(?:hitung\w*|perhitungan\w*|operasi\s+\w+|kalian\w*|pembagian\w*)\b\W+(?:\w+\W+){0,3}?'
    r'(?:salah|keliru|belum tepat|kurang tepat|tidak tepat|belum benar)\b'
    r'|\bsalah\s+(?:hitung|menghitung)\b', re.I)
# Nada yang terlalu keras untuk anak (ada di data latih hasil terjemahan). Diulang sekali, tidak diganti.
HARSH = re.compile(
    r'\b(?:kamu|kau)\s+(?:\w+\s+){0,2}?(?:hitung|menghitung|jawab|menjawab)\s+(?:dengan\s+)?salah\b'
    r'|\bjawabanmu\s+salah\b|\bitu\s+salah\s*[.!]|\bitu\s+(?:\w+\s+){1,2}salah\b(?!\s+satu)', re.I)
# Ara memunculkan soal/hitungan sendiri padahal siswa belum menulis angka apa pun.
EXPRESSION = re.compile(r'\d+(?:[.,]\d+)*\s*(?:[+\-−×x*:÷/]|dibagi|dikali|ditambah|dikurangi)\s*\d', re.I)
OPENS_WITH_PRAISE = re.compile(r'^\W*(?:benar|betul|tepat|bagus|hebat|iya|ya,|yap|keren|pintar)\b', re.I)
SOFT_ISSUES = {'nada_keras'}       # bila tetap muncul setelah diulang, balasan tetap dipakai (hanya dicatat)

FALLBACK_REPLY = ('Hmm, sebentar ya, aku mau kita cek bersama pelan-pelan. '
                  'Coba ceritakan langkah pertama yang kamu pakai untuk soal ini?')
FALLBACK_IDENTITY = ('Aku Ara, teman belajar matematikamu. Yuk, kita lanjutkan soalnya. '
                     'Bagian mana yang mau kamu coba dulu?')


def _quoted_from_student(snippet: str, student_text: str) -> bool:
    """Hitungan salah yang angkanya persis ditulis siswa = Ara sedang mengutip untuk dikoreksi."""
    nums = re.findall(r'\d+(?:[.,]\d+)*', snippet)
    have = set(re.findall(r'\d+(?:[.,]\d+)*', student_text or ''))
    return bool(nums) and all(n in have for n in nums)


def periksa(text: str, *, first_turn: bool, student_text: str) -> list[str]:
    issues = []
    if config.CHECK_IDENTITY and IDENTITY_DRIFT.search(text):
        issues.append('identitas')
    if config.CHECK_KASAR and KASAR.search(text):
        issues.append('kasar')
    if (config.CHECK_BOCOR and first_turn and not STUDENT_TRIED.search(student_text)
            and FINAL_ANSWER.search(text)):
        issues.append('bocor_awal')
    if config.CHECK_HITUNG and any(not _quoted_from_student(w.snippet, student_text) for w in validator.check(text)):
        issues.append('hitung')
    if (config.CHECK_VONIS and CALC_WRONG.search(text) and not OPENS_WITH_PRAISE.search(text)
            and validator.student_equations_all_correct(student_text)):
        issues.append('vonis_keliru')
    if config.CHECK_KARANGAN and first_turn and not re.search(r'\d', student_text) and EXPRESSION.search(text):
        issues.append('soal_karangan')
    if config.CHECK_NADA and HARSH.search(text):
        issues.append('nada_keras')
    return issues


FALLBACK_NO_PROBLEM = ('Aku siap menemanimu. Soal mana yang sedang kamu kerjakan? '
                       'Tulis soalnya lengkap dengan angka-angkanya, ya. Kita kerjakan pelan-pelan bersama.')


def cadangan(issues: list[str], student_text: str = '') -> str:
    if issues == ['identitas']:
        return FALLBACK_IDENTITY
    if 'soal_karangan' in issues:
        return FALLBACK_NO_PROBLEM
    if 'vonis_keliru' in issues:
        eqs = validator.student_equations_all_correct(student_text) or []
        hitung = ', '.join(eqs[:3])
        return (f'Tunggu, aku cek lagi ya. Hitunganmu {hitung} sudah benar! 👍 '
                'Sekarang, apakah hasil itu sudah menjawab yang ditanyakan di soal?')
    return FALLBACK_REPLY
