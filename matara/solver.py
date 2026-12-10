"""Kunci jawaban: menghitung jawaban soal di backend dan menjaga kapan jawaban itu boleh keluar.

Alur satu giliran percakapan:
  1. ekstrak.py mengenali jenis soal dan angkanya (pola kata dulu, lalu model bila perlu).
  2. mathsolver.py menghitung jawabannya dengan pecahan eksak.
  3. tutor.py memakai kunci ini untuk memeriksa balasan model:
       - tahap Review/Heuristic  : balasan TIDAK boleh menyebut angka jawaban;
       - tahap Summarize         : balasan WAJIB menyebut angka jawaban yang benar.
     Bila dilanggar, model diminta menulis ulang. Jawaban backend tidak pernah ditampilkan
     langsung ke siswa kecuali sebagai penyelamat terakhir pada tahap Summarize.

Bila soal tidak dikenali, modul ini mengembalikan None dan percakapan berjalan apa adanya.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import ekstrak, mathsolver

_CACHE: dict[str, object] = {}
_CACHE_MAX = 256


# Petunjuk langkah pertama per jenis soal. Tidak boleh memuat jawaban akhir.
PETUNJUK_LANGKAH = {
    'kpk': 'minta siswa menulis beberapa kelipatan dari bilangan yang lebih besar, lalu mencari kelipatan yang juga habis dibagi bilangan lainnya.',
    'fpb': 'minta siswa menulis faktor dari kedua bilangan, lalu mencari faktor yang sama dan paling besar.',
    'pecahan_tambah': 'minta siswa menyamakan penyebut dulu sebelum menjumlahkan pembilangnya.',
    'pecahan_kurang': 'minta siswa menyamakan penyebut dulu sebelum mengurangkan pembilangnya.',
    'pecahan_kali': 'minta siswa mengalikan pembilang dengan pembilang dan penyebut dengan penyebut.',
    'pecahan_bagi': 'minta siswa mengubah pembagi menjadi kebalikannya, lalu mengalikan.',
    'luas_persegi': 'minta siswa menyebut rumus luas persegi panjang dan menunjuk dua sisi yang dipakai.',
    'luas_petak': 'minta siswa menyebut rumus luas dan menunjuk dua sisi yang dipakai.',
    'volume_kubus': 'minta siswa menyebut rumus volume dan menunjuk ukuran sisi yang dipakai.',
    'volume_balok': 'minta siswa menyebut rumus volume balok dan menunjuk panjang, lebar, dan tinggi.',
    'keliling_persegi': 'minta siswa menghitung berapa sisi yang dijumlahkan dan panjang tiap sisinya.',
    'rata_rata': 'minta siswa menjumlahkan semua data dulu, lalu menghitung banyaknya data.',
    'persen_dari': 'minta siswa mengubah persen menjadi pecahan per seratus.',
    '_umum': 'minta siswa menyebut rumus atau langkah pertama yang akan dipakai.',
}


@dataclass(frozen=True)
class Kunci:
    jenis: str
    jawaban: mathsolver.Jawaban
    sumber: str          # 'pola' (regex) atau 'model' (ekstraksi lewat model)
    soal: str = ''

    @property
    def nilai(self):
        return self.jawaban.nilai

    def kalimat_jawaban(self) -> str:
        return self.jawaban.kalimat()

    def menyebut(self, teks: str) -> bool:
        """Apakah balasan menyebut jawaban ini?"""
        if self.jawaban.nilai is not None:
            return mathsolver.menyebut(teks or '', self.jawaban.nilai)
        target = (self.jawaban.teks or '').strip().lower()
        return bool(target) and target in (teks or '').lower()

    def layak_dijaga_awal(self) -> bool:
        """Jawaban yang terlalu mudah tertukar dengan angka lain tidak dijaga pada tahap awal.

        Contoh: jawaban 2 bisa muncul sebagai nomor langkah atau angka di soal, sehingga
        menandainya sebagai bocor akan sering keliru.
        """
        nilai = self.jawaban.nilai
        if nilai is None:
            return bool(self.jawaban.teks)
        if nilai.denominator == 1 and abs(nilai.numerator) < 10:
            return False
        return not mathsolver.menyebut(self.soal, nilai)

    def catatan_awal(self) -> str:
        petunjuk = PETUNJUK_LANGKAH.get(self.jenis, PETUNJUK_LANGKAH['_umum'])
        return ('Catatan untuk tutor (tidak ditampilkan ke siswa): jawaban akhir soal ini adalah '
                f'{self.kalimat_jawaban()} (dari {self.jawaban.cara}). JANGAN menyebut angka itu sekarang. '
                'Ajukan satu pertanyaan atau satu langkah kecil supaya siswa menemukannya sendiri. '
                f'Langkah yang disarankan untuk pertanyaan ini: {petunjuk} '
                'Angka itu baru boleh disebut setelah siswa sampai ke sana, pada tahap Summarize.')

    def catatan_bocor(self) -> str:
        return ('Catatan untuk tutor (tidak ditampilkan ke siswa): balasan tadi menyebut jawaban akhir '
                f'({self.kalimat_jawaban()}) padahal siswa belum menemukannya. Tulis ulang tanpa angka itu: '
                'cukup satu pertanyaan atau satu langkah kecil.')

    def catatan_rangkuman(self) -> str:
        desimal = mathsolver.fmt_desimal(self.jawaban.nilai) if self.jawaban.nilai is not None else None
        tambah = f' (atau {desimal})' if desimal else ''
        return ('Catatan untuk tutor (tidak ditampilkan ke siswa): pada rangkuman, sebutkan dengan jelas '
                f'bahwa jawabannya {self.kalimat_jawaban()}{tambah}, dihitung dari {self.jawaban.cara}.')

    def catatan_sudah_benar(self) -> str:
        return ('Catatan untuk tutor (tidak ditampilkan ke siswa): siswa sudah menyebut jawaban yang benar, '
                f'yaitu {self.kalimat_jawaban()}. Sekarang saatnya tahap Summarize: rangkum konsep dan langkah inti, '
                'sebut jawaban itu dengan jelas, dan jangan mengajukan pertanyaan baru tentang jawaban yang sama.')

    def catatan_terlalu_awal(self) -> str:
        return ('Catatan untuk tutor (tidak ditampilkan ke siswa): siswa belum menyebut jawaban yang benar, '
                'jadi belum saatnya merangkum. Pakai tahap Review atau Heuristic dengan satu pertanyaan atau '
                'satu langkah kecil, dan jangan menyebut jawaban akhir.')

    def kalimat_penutup(self) -> str:
        return f'Jadi jawabannya {self.kalimat_jawaban()}.'

    def rangkuman_aman(self) -> str:
        """Rangkuman buatan backend, dipakai bila model tetap menulis jawaban yang salah."""
        cara = f' Kita menghitungnya dari {self.jawaban.cara}.' if self.jawaban.cara else ''
        return f'Yuk kita rapikan. {self.kalimat_penutup()}{cara} Kamu sudah bekerja sampai akhir, bagus!'


def _bersih(teks: str) -> str:
    return re.sub(r'\s+', ' ', (teks or '')).strip().lower()


def _angka_params(obj) -> list:
    if isinstance(obj, dict):
        return [x for v in obj.values() for x in _angka_params(v)]
    if isinstance(obj, (list, tuple)):
        return [x for v in obj for x in _angka_params(v)]
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [str(obj)]
    if isinstance(obj, str):
        return re.findall(r'\d+\s*/\s*\d+|\d+(?:[.,]\d+)*', obj)
    return []


def params_dari_soal(params, soal: str) -> bool:
    """Kunci hasil bacaan model hanya dipercaya bila semua angkanya memang tertulis di soal."""
    di_soal = {mathsolver.to_fraction(a) for a in re.findall(r'\d+\s*/\s*\d+|\d+(?:[.,]\d+)*', soal or '')}
    di_soal |= {mathsolver.to_fraction(a) for a in re.findall(r'\d+', soal or '')}
    di_soal.discard(None)
    angka = [mathsolver.to_fraction(a) for a in _angka_params(params)]
    return bool(angka) and all(a is not None and a in di_soal for a in angka)


def _buat(hasil, soal: str, sumber: str) -> Kunci | None:
    if not hasil:
        return None
    jenis, params = hasil
    if sumber == 'model' and not params_dari_soal(params, soal):
        return None
    try:
        jawaban = mathsolver.hitung(jenis, params)
    except (mathsolver.SoalTidakLengkap, ValueError, TypeError, ZeroDivisionError, OverflowError):
        return None
    if jawaban.nilai is None and not jawaban.teks:
        return None
    return Kunci(jenis=jenis, jawaban=jawaban, sumber=sumber, soal=soal)


def kunci_dari_pola(soal: str) -> Kunci | None:
    """Kunci jawaban dari pola kata saja, tanpa memanggil model."""
    return _buat(ekstrak.dari_pola(soal), soal, 'pola')


def teks_soal(history: list[dict], user_text: str) -> str:
    """Soal biasanya ada di pesan pertama siswa; pesan terbaru dipakai bila riwayat kosong."""
    if history:
        return history[0].get('user_message') or user_text or ''
    return user_text or ''


async def cari_kunci(history: list[dict], user_text: str, extract_fn=None) -> Kunci | None:
    """Cari kunci jawaban untuk soal sesi ini. Hasilnya disimpan agar tidak dihitung ulang tiap giliran."""
    soal = teks_soal(history, user_text)
    key = _bersih(soal)
    if not key:
        return None
    if key in _CACHE:
        return _CACHE[key]
    kunci = kunci_dari_pola(soal)
    if kunci is None and extract_fn is not None:
        kunci = _buat(await ekstrak.dari_model(soal, extract_fn), soal, 'model')
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = kunci
    return kunci


def lupakan_cache() -> None:
    _CACHE.clear()
