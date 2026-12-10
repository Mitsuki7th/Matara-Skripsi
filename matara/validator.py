"""Validator hitungan: memeriksa pernyataan aritmetika di dalam balasan tutor.

Yang diperiksa hanya bentuk yang jelas:
  - "A + B = C", "A kali B adalah C", "A : B = C" (operator simbol atau kata)
  - "P% dari N adalah M"
Angka boleh memakai "ribu" / "juta" dan pemisah ribuan titik (100.000) atau desimal koma (2,5).
Kalimat yang tidak cocok pola TIDAK dianggap salah. Hasil bulat yang dibulatkan ditoleransi
setengah satuan desimal yang ditulis pada C.

Validator hanya menandai; tutor (model) yang diminta menulis ulang. Tidak ada jawaban yang disisipkan.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

NUM = r'(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)(?:\s*(ribu|juta))?'
EQ = r'\s*(?:=|adalah|yaitu|menjadi|sama dengan|hasilnya|jadi)\s*'
OP = r'(\+|-|−|x|\*|×|:|/|÷|tambah(?:kan)?|ditambah|kurang(?:kan)?|dikurangi|kali|dikali|bagi|dibagi)'

BIN_RE = re.compile(NUM + r'\s*' + OP + r'\s*' + NUM + EQ + NUM, re.I)
PCT_RE = re.compile(r'(\d+(?:,\d+)?)\s*%\s*dari\s+' + NUM + EQ + NUM, re.I)

PLUS = {'+', 'tambah', 'tambahkan', 'ditambah'}
MINUS = {'-', '−', 'kurang', 'kurangkan', 'dikurangi'}
TIMES = {'x', '*', '×', 'kali', 'dikali'}
DIV = {':', '/', '÷', 'bagi', 'dibagi'}
MULT = {'ribu': 1_000, 'juta': 1_000_000}


@dataclass(frozen=True)
class Wrong:
    snippet: str      # kutipan kalimat tutor yang salah
    expected: str     # hasil yang benar, ditulis dengan format Indonesia
    tolerance: float  # selisih yang masih dianggap pembulatan


def _to_value(num: str, unit: str | None) -> tuple[float, int]:
    """Kembalikan (nilai dalam satuan penuh, jumlah desimal yang ditulis)."""
    if re.fullmatch(r'\d{1,3}(?:\.\d{3})+', num):
        raw, decimals = float(num.replace('.', '')), 0
    else:
        decimals = len(num.split(',')[1]) if ',' in num else 0
        raw = float(num.replace(',', '.'))
    return raw * MULT.get((unit or '').lower(), 1), decimals


def _tolerance(decimals: int, unit: str | None) -> float:
    return 0.5 * (10 ** -decimals) * MULT.get((unit or '').lower(), 1) + 1e-9


def _fmt(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f'{int(round(value)):,}'.replace(',', '.')
    return f'{value:,.2f}'.replace(',', '#').replace('.', ',').replace('#', '.')


_WORD_OPS = r'(?:\+|-|−|x|\*|×|:|/|÷|tambah(?:kan)?|ditambah|kurang(?:kan)?|dikurangi|kali|dikali|bagi|dibagi)'
_CHAIN_BEFORE = re.compile(r'[\d)]\s*' + _WORD_OPS + r'\s*$|\d/$|\bkelas\s*$', re.I)
# Ara mengutip hitungan siswa untuk dikoreksi ("kamu bilang 342 ÷ 6 = 56"): bukan kesalahan Ara.
_QUOTING = re.compile(r'\b(bilang|tulis|menulis|jawab|menjawab|hitung(?:an)?mu|kamu dapat|dapat)\s*(?:bahwa\s*)?$', re.I)
# Sesudah hasil: operasi lanjutan (rantai), "sisa" (pembagian bersisa), atau satuan "buah ..." (nilai tempat).
_CHAIN_AFTER = re.compile(r'\s*(?:' + _WORD_OPS + r'\s*\d|' + _WORD_OPS + r'\s+[a-z]|sisa\b|buah\b|%|…|\.\.\.)', re.I)


def _is_part_of_longer(text: str, start: int, end: int) -> bool:
    """True bila kalimat ini bagian dari ekspresi berantai (6 × 5 × 5 = 150, 8 dikali 3 dikali 7 hasilnya 168),
    pecahan (7/8 × 40 = 35), atau pembagian bersisa (178 dibagi 30 hasilnya 5 sisa 28)."""
    before = text[:start]
    return bool(_CHAIN_BEFORE.search(before) or _QUOTING.search(before) or _CHAIN_AFTER.match(text[end:]))


def check(text: str) -> list[Wrong]:
    wrong: list[Wrong] = []
    for m in PCT_RE.finditer(text):
        if _is_part_of_longer(text, m.start(), m.end()):
            continue
        p_txt, b, bu, c, cu = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
        p = float(p_txt.replace(',', '.'))
        base, _ = _to_value(b, bu)
        shown, dec = _to_value(c, cu)
        expected = p / 100 * base
        tol = _tolerance(dec, cu)
        if abs(expected - shown) > tol:
            wrong.append(Wrong(m.group(0).strip(), _fmt(expected), tol))
    for m in BIN_RE.finditer(text):
        if _is_part_of_longer(text, m.start(), m.end()):
            continue
        a, au, op, b, bu, c, cu = m.group(1), m.group(2), m.group(3).lower(), m.group(4), m.group(5), m.group(6), m.group(7)
        x, _ = _to_value(a, au)
        y, _ = _to_value(b, bu)
        shown, dec = _to_value(c, cu)
        if op in PLUS:
            expected = x + y
        elif op in MINUS:
            expected = x - y
        elif op in TIMES:
            expected = x * y
        elif op in DIV:
            # '/' tanpa spasi (1/2) adalah pecahan, bukan pembagian
            if y == 0 or (op == '/' and ' / ' not in m.group(0)):
                continue
            expected = x / y
        else:
            continue
        tol = _tolerance(dec, cu)
        if abs(expected - shown) > tol:
            wrong.append(Wrong(m.group(0).strip(), _fmt(expected), tol))
    return wrong


def correction_note(wrong: list[Wrong]) -> str:
    lines = '; '.join(f'"{w.snippet}" (yang benar: {w.expected})' for w in wrong)
    return ('Catatan untuk tutor (tidak ditampilkan ke siswa): ada hitungan yang salah dalam jawabanmu: '
            f'{lines}. Tulis ulang jawaban dalam format JSON yang sama dengan hitungan yang benar. '
            'Jangan menyebut catatan ini.')


# ---------------------------------------------------------------- hitungan SISWA
# Dipakai untuk menahan Ara yang memvonis "hitunganmu salah" padahal hitungan siswa benar.
from fractions import Fraction  # noqa: E402

_SNUM = r'\d+(?:[.,]\d+)*'
_STUDENT_EQ = re.compile(r'((?:' + _SNUM + r'\s*[+\-−×x*:÷]\s*)+' + _SNUM + r')\s*=\s*(' + _SNUM + r')(?!\s*[/:]\s*\d)', re.I)


def _frac(num: str) -> Fraction:
    if re.fullmatch(r'\d{1,3}(?:\.\d{3})+', num):
        return Fraction(num.replace('.', ''))
    return Fraction(num.replace(',', '.'))


def _evaluate(expr: str) -> Fraction | None:
    """Hitung ekspresi tanpa kurung, dengan aturan kali/bagi lebih dulu."""
    toks = re.findall(_SNUM + r'|[+\-−×x*:÷]', expr, re.I)
    terms, signs = [_frac(toks[0])], []
    for op, num in zip(toks[1::2], toks[2::2]):
        v = _frac(num)
        if op.lower() in ('×', 'x', '*'):
            terms[-1] *= v
        elif op in (':', '÷'):
            if v == 0:
                return None
            terms[-1] /= v
        else:
            signs.append(op)
            terms.append(v)
    total = terms[0]
    for op, v in zip(signs, terms[1:]):
        total = total + v if op == '+' else total - v
    return total


def student_equations_all_correct(text: str) -> list[str] | None:
    """Daftar hitungan siswa bila SEMUA tanda '=' di pesannya adalah hitungan sederhana yang benar.

    None bila tidak ada hitungan, ada yang salah, ada kurung, atau ada '=' yang tidak terbaca
    (rasio 4:8 = 9:18, pecahan 5/15 = 1/3, satuan km/jam). Sengaja konservatif: ragu = tidak dinilai.
    """
    if '(' in text or '/' in text:
        return None
    # Hitungan berbentuk kata ("550 dibagi 110 sama dengan 4") tidak bisa dipastikan: jangan dinilai.
    if re.search(r'\b(?:di)?(?:bagi|kali|tambah|kurang)(?:kan|i)?\b|\bsama dengan\b|\bhasilnya\b', text, re.I):
        return None
    found = _STUDENT_EQ.findall(text)
    if not found or len(found) != text.count('='):
        return None
    shown = []
    for expr, res in found:
        value = _evaluate(expr)
        target = _frac(res)
        decimals = len(res.split(',')[1]) if ',' in res else 0
        if value is None or abs(float(value - target)) > 0.5 * 10 ** -decimals + 1e-9:
            return None
        pretty = re.sub(r'\s*(?<=\d)\s*[x*]\s*(?=\d)', ' × ', expr, flags=re.I)
        shown.append(f'{pretty.strip()} = {res}')
    return shown
