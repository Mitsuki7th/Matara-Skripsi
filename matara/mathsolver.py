"""Pustaka rumus matematika SD kelas IV-VI, dihitung di backend dengan pecahan eksak.

Modul ini TIDAK memanggil model dan tidak menulis kalimat tutor. Tugasnya satu:
diberi jenis rumus dan angka-angkanya, hitung jawaban yang pasti benar.
Jawaban itu dipakai tutor.py untuk memeriksa balasan model (lihat solver.py).

Cakupan mengikuti buku Matematika SD Kurikulum Merdeka:
  Kelas IV : bilangan cacah, pecahan & persen, pola bilangan, luas/volume satuan, bangun datar, data
  Kelas V  : KPK & FPB, pecahan, keliling, luas bangun datar, data
  Kelas VI : perkalian/pembagian pecahan, desimal, rasio & skala, kubus & balok, peluang
Ditambah pengukuran (konversi satuan, kecepatan, debit) yang sering muncul di soal cerita.

Semua perhitungan memakai Fraction supaya 1/3 + 1/8 tidak terkena galat pembulatan.
"""
from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction


class SoalTidakLengkap(Exception):
    """Parameter yang dibutuhkan rumus tidak ada atau tidak masuk akal."""


# --------------------------------------------------------------------------- nilai & format

def to_fraction(value) -> Fraction:
    """Terima int, float, Fraction, atau teks Indonesia ('2,5', '1 1/2', '100.000', '3/4')."""
    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        raise SoalTidakLengkap('Nilai boolean bukan bilangan.')
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        return Fraction(value).limit_denominator(10**6)
    text = str(value).strip().replace('−', '-')
    if not text:
        raise SoalTidakLengkap('Nilai kosong.')
    m = re.fullmatch(r'(-?\d+)\s+(\d+)\s*/\s*(\d+)', text)          # pecahan campuran: 1 1/2
    if m:
        whole, num, den = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if den == 0:
            raise SoalTidakLengkap('Penyebut nol.')
        sign = -1 if whole < 0 else 1
        return Fraction(whole) + sign * Fraction(num, den)
    m = re.fullmatch(r'(-?\d+)\s*/\s*(\d+)', text)                   # pecahan biasa: 3/4
    if m:
        if int(m.group(2)) == 0:
            raise SoalTidakLengkap('Penyebut nol.')
        return Fraction(int(m.group(1)), int(m.group(2)))
    plain = text
    if re.fullmatch(r'-?\d{1,3}(?:\.\d{3})+(?:,\d+)?', plain):       # 100.000 atau 1.250,5
        plain = plain.replace('.', '')
    plain = plain.replace(',', '.')
    try:
        return Fraction(plain)
    except (ValueError, ZeroDivisionError) as e:
        raise SoalTidakLengkap(f'Nilai "{value}" tidak dikenali sebagai bilangan.') from e


def fmt(value) -> str:
    """Tulis bilangan seperti di buku SD: 36 · 11/24 · 1 1/2 · 100.000.

    Pecahan tetap ditulis sebagai pecahan, karena itu bentuk yang dipakai siswa.
    Bentuk desimalnya diambil terpisah lewat fmt_desimal().
    """
    if isinstance(value, str):
        return value
    f = to_fraction(value)
    if f.denominator == 1:
        n = f.numerator
        return f'{n:,}'.replace(',', '.') if abs(n) >= 1000 else str(n)
    whole, rest = divmod(abs(f.numerator), f.denominator)
    sign = '-' if f < 0 else ''
    return f'{sign}{whole} {rest}/{f.denominator}' if whole else f'{sign}{rest}/{f.denominator}'


def fmt_desimal(value) -> str | None:
    """Bentuk desimal yang persis (maksimal 3 angka di belakang koma), atau None bila tidak ada."""
    f = to_fraction(value)
    if f.denominator == 1:
        return None
    for digits in (1, 2, 3):
        scaled = f * 10 ** digits
        if scaled.denominator == 1:
            return f'{float(f):.{digits}f}'.replace('.', ',')
    return None


@dataclass(frozen=True)
class Jawaban:
    """Hasil hitungan backend. `nilai` None untuk jawaban berupa pilihan (mis. 'kotak A')."""
    jenis: str
    nilai: Fraction | None
    satuan: str = ''
    teks: str = ''                     # jawaban non-angka, mis. nama bangun atau pilihan
    cara: str = ''                     # langkah hitung singkat, hanya untuk catatan internal
    tambahan: dict = field(default_factory=dict)   # nilai antara, mis. {'kpk': 24}

    def kalimat(self) -> str:
        if self.nilai is None:
            return self.teks
        satuan = f' {self.satuan}' if self.satuan else ''
        return f'{fmt(self.nilai)}{satuan}'


# --------------------------------------------------------------------------- pembantu

def _f(params: dict, *names, wajib=True, default=None):
    """Ambil satu parameter dengan beberapa nama alternatif, ubah jadi Fraction."""
    for name in names:
        if name in params and params[name] is not None and params[name] != '':
            return to_fraction(params[name])
    if wajib:
        raise SoalTidakLengkap(f'Parameter {names[0]} tidak ada.')
    return None if default is None else to_fraction(default)


def _i(params: dict, *names, wajib=True, default=None) -> int:
    value = _f(params, *names, wajib=wajib, default=default)
    if value is None:
        return None
    if value.denominator != 1:
        raise SoalTidakLengkap(f'Parameter {names[0]} harus bilangan bulat.')
    return value.numerator


def _list(params: dict, *names) -> list[Fraction]:
    for name in names:
        value = params.get(name)
        if isinstance(value, (list, tuple)) and value:
            return [to_fraction(v) for v in value]
        if isinstance(value, str) and value.strip():
            parts = [p for p in re.split(r'[;,]\s*|\s+', value.strip()) if p]
            if parts:
                return [to_fraction(p) for p in parts]
    raise SoalTidakLengkap(f'Daftar angka {names[0]} tidak ada.')


def _satuan(params: dict, default: str = '') -> str:
    value = params.get('satuan') or params.get('unit') or default
    return str(value).strip()


def _pangkat(satuan: str, n: int) -> str:
    if not satuan:
        return ''
    if satuan.endswith(('²', '³')):
        return satuan
    return satuan + ('²' if n == 2 else '³')


def _positif(name: str, value: Fraction) -> Fraction:
    if value <= 0:
        raise SoalTidakLengkap(f'{name} harus lebih dari nol.')
    return value


# --------------------------------------------------------------------------- bilangan cacah

def r_tambah(p):
    xs = _list(p, 'angka', 'bilangan', 'nilai')
    return Jawaban('tambah', sum(xs, Fraction(0)), _satuan(p), cara=' + '.join(fmt(x) for x in xs))


def r_kurang(p):
    xs = _list(p, 'angka', 'bilangan', 'nilai')
    total = xs[0]
    for x in xs[1:]:
        total -= x
    return Jawaban('kurang', total, _satuan(p), cara=' − '.join(fmt(x) for x in xs))


def r_kali(p):
    xs = _list(p, 'angka', 'bilangan', 'nilai')
    total = Fraction(1)
    for x in xs:
        total *= x
    return Jawaban('kali', total, _satuan(p), cara=' × '.join(fmt(x) for x in xs))


def r_bagi(p):
    xs = _list(p, 'angka', 'bilangan', 'nilai')
    total = xs[0]
    for x in xs[1:]:
        if x == 0:
            raise SoalTidakLengkap('Pembagi nol.')
        total /= x
    return Jawaban('bagi', total, _satuan(p), cara=' : '.join(fmt(x) for x in xs))


def r_hitung(p):
    """Ekspresi bebas, mis. '12 × 10 × 5' atau '(3/4 + 1/2) * 8'. Hanya + - * / ( ) dan angka."""
    text = str(p.get('ekspresi') or p.get('expression') or '').strip()
    if not text:
        raise SoalTidakLengkap('Ekspresi kosong.')
    return Jawaban('hitung', hitung_ekspresi(text), _satuan(p), cara=text)


def r_kpk(p):
    xs = [_positif('Bilangan', x) for x in _list(p, 'angka', 'bilangan')]
    if any(x.denominator != 1 for x in xs):
        raise SoalTidakLengkap('KPK hanya untuk bilangan bulat.')
    value = math.lcm(*[x.numerator for x in xs])
    return Jawaban('kpk', Fraction(value), _satuan(p), cara='KPK ' + ' dan '.join(fmt(x) for x in xs))


def r_fpb(p):
    xs = [_positif('Bilangan', x) for x in _list(p, 'angka', 'bilangan')]
    if any(x.denominator != 1 for x in xs):
        raise SoalTidakLengkap('FPB hanya untuk bilangan bulat.')
    value = math.gcd(*[x.numerator for x in xs])
    return Jawaban('fpb', Fraction(value), _satuan(p), cara='FPB ' + ' dan '.join(fmt(x) for x in xs))


def r_pola_bilangan(p):
    """Suku ke-n barisan aritmetika: a, a+b, a+2b, ..."""
    a = _f(p, 'suku_pertama', 'awal', 'a')
    b = _f(p, 'beda', 'selisih', 'b')
    n = _i(p, 'n', 'suku_ke', 'urutan')
    if n < 1:
        raise SoalTidakLengkap('Nomor suku harus 1 atau lebih.')
    return Jawaban('pola_bilangan', a + (n - 1) * b, _satuan(p),
                   cara=f'{fmt(a)} + ({n} − 1) × {fmt(b)}')


# --------------------------------------------------------------------------- pecahan, desimal, persen

def _dua_pecahan(p):
    a = _f(p, 'pecahan1', 'a', 'angka1', 'bilangan1')
    b = _f(p, 'pecahan2', 'b', 'angka2', 'bilangan2')
    return a, b


def r_pecahan_tambah(p):
    a, b = _dua_pecahan(p)
    return Jawaban('pecahan_tambah', a + b, _satuan(p), cara=f'{fmt(a)} + {fmt(b)}',
                   tambahan={'penyebut_sama': math.lcm(a.denominator, b.denominator)})


def r_pecahan_kurang(p):
    a, b = _dua_pecahan(p)
    return Jawaban('pecahan_kurang', a - b, _satuan(p), cara=f'{fmt(a)} − {fmt(b)}',
                   tambahan={'penyebut_sama': math.lcm(a.denominator, b.denominator)})


def r_pecahan_kali(p):
    a, b = _dua_pecahan(p)
    return Jawaban('pecahan_kali', a * b, _satuan(p), cara=f'{fmt(a)} × {fmt(b)}')


def r_pecahan_bagi(p):
    a, b = _dua_pecahan(p)
    if b == 0:
        raise SoalTidakLengkap('Pembagi nol.')
    return Jawaban('pecahan_bagi', a / b, _satuan(p), cara=f'{fmt(a)} : {fmt(b)}')


def r_pecahan_dari(p):
    """'2/5 dari taman' — bagian dari suatu keseluruhan."""
    bagian = _f(p, 'pecahan', 'bagian', 'a')
    total = _f(p, 'keseluruhan', 'total', 'jumlah', 'b')
    return Jawaban('pecahan_dari', bagian * total, _satuan(p), cara=f'{fmt(bagian)} × {fmt(total)}')


def r_pecahan_senilai(p):
    """Pecahan paling sederhana dari a/b."""
    a = _f(p, 'pembilang', 'a')
    b = _f(p, 'penyebut', 'b')
    if b == 0:
        raise SoalTidakLengkap('Penyebut nol.')
    return Jawaban('pecahan_senilai', a / b, _satuan(p), cara=f'{fmt(a)}/{fmt(b)} disederhanakan')


def r_pecahan_ke_desimal(p):
    a = _f(p, 'pecahan', 'a', 'pembilang')
    b = _f(p, 'penyebut', 'b', wajib=False)
    value = a / b if b not in (None, 0) else a
    return Jawaban('pecahan_ke_desimal', value, _satuan(p), cara='diubah menjadi desimal')


def r_persen_dari(p):
    """p% dari n."""
    persen = _f(p, 'persen', 'p', 'persentase')
    total = _f(p, 'nilai', 'total', 'n', 'keseluruhan')
    return Jawaban('persen_dari', persen * total / 100, _satuan(p),
                   cara=f'{fmt(persen)}% × {fmt(total)}')


def r_persen_berapa(p):
    """Bagian adalah berapa persen dari keseluruhan."""
    bagian = _f(p, 'bagian', 'a')
    total = _positif('Keseluruhan', _f(p, 'keseluruhan', 'total', 'b'))
    return Jawaban('persen_berapa', bagian * 100 / total, '%', cara=f'{fmt(bagian)} : {fmt(total)} × 100')


def r_diskon(p):
    """Harga setelah potongan persen."""
    harga = _f(p, 'harga', 'nilai', 'total')
    persen = _f(p, 'persen', 'diskon')
    return Jawaban('diskon', harga - harga * persen / 100, _satuan(p, 'rupiah'),
                   cara=f'{fmt(harga)} − {fmt(persen)}% × {fmt(harga)}',
                   tambahan={'potongan': harga * persen / 100})


# --------------------------------------------------------------------------- rasio, skala

def r_rasio_bagian(p):
    """Rasio a : b dengan total diketahui -> besar bagian pertama (atau bagian yang diminta)."""
    a = _positif('Rasio pertama', _f(p, 'rasio1', 'a', 'bagian1'))
    b = _positif('Rasio kedua', _f(p, 'rasio2', 'b', 'bagian2'))
    total = _f(p, 'total', 'keseluruhan', 'jumlah')
    which = str(p.get('dicari') or p.get('bagian_dicari') or '1').strip().lower()
    satuan = a if which in ('1', 'a', 'pertama') else b
    return Jawaban('rasio_bagian', total * satuan / (a + b), _satuan(p),
                   cara=f'{fmt(satuan)}/({fmt(a)}+{fmt(b)}) × {fmt(total)}')


def r_rasio_senilai(p):
    """a : b = c : ? """
    a = _positif('Nilai a', _f(p, 'a', 'rasio1'))
    b = _f(p, 'b', 'rasio2')
    c = _f(p, 'c', 'nilai_diketahui')
    return Jawaban('rasio_senilai', b * c / a, _satuan(p), cara=f'{fmt(b)} × {fmt(c)} : {fmt(a)}')


def r_skala(p):
    """Jarak sebenarnya dari jarak peta dan skala 1 : s (hasil dalam satuan jarak peta)."""
    peta = _f(p, 'jarak_peta', 'peta', 'jarak')
    s = _positif('Skala', _f(p, 'skala', 's', 'penyebut_skala'))
    return Jawaban('skala', peta * s, _satuan(p, 'cm'), cara=f'{fmt(peta)} × {fmt(s)}')


def r_skala_peta(p):
    """Jarak di peta dari jarak sebenarnya dan skala 1 : s."""
    asli = _f(p, 'jarak_sebenarnya', 'sebenarnya', 'jarak')
    s = _positif('Skala', _f(p, 'skala', 's', 'penyebut_skala'))
    return Jawaban('skala_peta', asli / s, _satuan(p, 'cm'), cara=f'{fmt(asli)} : {fmt(s)}')


# --------------------------------------------------------------------------- keliling

def r_keliling_persegi(p):
    s = _positif('Sisi', _f(p, 'sisi', 's'))
    return Jawaban('keliling_persegi', 4 * s, _satuan(p, 'cm'), cara=f'4 × {fmt(s)}')


def r_keliling_persegi_panjang(p):
    pj = _positif('Panjang', _f(p, 'panjang', 'p'))
    lb = _positif('Lebar', _f(p, 'lebar', 'l'))
    return Jawaban('keliling_persegi_panjang', 2 * (pj + lb), _satuan(p, 'cm'),
                   cara=f'2 × ({fmt(pj)} + {fmt(lb)})')


def r_keliling_segitiga(p):
    xs = _list(p, 'sisi', 'sisi_sisi', 'angka')
    return Jawaban('keliling_segitiga', sum(xs, Fraction(0)), _satuan(p, 'cm'),
                   cara=' + '.join(fmt(x) for x in xs))


def r_keliling_segi_banyak(p):
    xs = _list(p, 'sisi', 'sisi_sisi', 'angka')
    return Jawaban('keliling_segi_banyak', sum(xs, Fraction(0)), _satuan(p, 'cm'),
                   cara=' + '.join(fmt(x) for x in xs))


def r_keliling_lingkaran(p):
    r = _f(p, 'jari_jari', 'r', wajib=False)
    d = _f(p, 'diameter', 'd', wajib=False)
    if r is None and d is None:
        raise SoalTidakLengkap('Jari-jari atau diameter tidak ada.')
    d = d if d is not None else 2 * r
    pi = _f(p, 'pi', wajib=False) or (Fraction(22, 7) if d % 7 == 0 else Fraction(314, 100))
    return Jawaban('keliling_lingkaran', pi * d, _satuan(p, 'cm'), cara=f'π × {fmt(d)}')


# --------------------------------------------------------------------------- luas bangun datar

def r_luas_persegi(p):
    s = _positif('Sisi', _f(p, 'sisi', 's'))
    return Jawaban('luas_persegi', s * s, _pangkat(_satuan(p, 'cm'), 2), cara=f'{fmt(s)} × {fmt(s)}')


def r_luas_persegi_panjang(p):
    pj = _positif('Panjang', _f(p, 'panjang', 'p'))
    lb = _positif('Lebar', _f(p, 'lebar', 'l'))
    return Jawaban('luas_persegi_panjang', pj * lb, _pangkat(_satuan(p, 'cm'), 2),
                   cara=f'{fmt(pj)} × {fmt(lb)}')


def r_luas_segitiga(p):
    a = _positif('Alas', _f(p, 'alas', 'a'))
    t = _positif('Tinggi', _f(p, 'tinggi', 't'))
    return Jawaban('luas_segitiga', a * t / 2, _pangkat(_satuan(p, 'cm'), 2),
                   cara=f'{fmt(a)} × {fmt(t)} : 2')


def r_luas_jajargenjang(p):
    a = _positif('Alas', _f(p, 'alas', 'a'))
    t = _positif('Tinggi', _f(p, 'tinggi', 't'))
    return Jawaban('luas_jajargenjang', a * t, _pangkat(_satuan(p, 'cm'), 2), cara=f'{fmt(a)} × {fmt(t)}')


def r_luas_trapesium(p):
    a = _positif('Sisi sejajar 1', _f(p, 'sisi_sejajar1', 'a', 'atas'))
    b = _positif('Sisi sejajar 2', _f(p, 'sisi_sejajar2', 'b', 'bawah'))
    t = _positif('Tinggi', _f(p, 'tinggi', 't'))
    return Jawaban('luas_trapesium', (a + b) * t / 2, _pangkat(_satuan(p, 'cm'), 2),
                   cara=f'({fmt(a)} + {fmt(b)}) × {fmt(t)} : 2')


def r_luas_layang_layang(p):
    d1 = _positif('Diagonal 1', _f(p, 'diagonal1', 'd1'))
    d2 = _positif('Diagonal 2', _f(p, 'diagonal2', 'd2'))
    return Jawaban('luas_layang_layang', d1 * d2 / 2, _pangkat(_satuan(p, 'cm'), 2),
                   cara=f'{fmt(d1)} × {fmt(d2)} : 2')


def r_luas_belah_ketupat(p):
    d1 = _positif('Diagonal 1', _f(p, 'diagonal1', 'd1'))
    d2 = _positif('Diagonal 2', _f(p, 'diagonal2', 'd2'))
    return Jawaban('luas_belah_ketupat', d1 * d2 / 2, _pangkat(_satuan(p, 'cm'), 2),
                   cara=f'{fmt(d1)} × {fmt(d2)} : 2')


def r_luas_lingkaran(p):
    r = _f(p, 'jari_jari', 'r', wajib=False)
    d = _f(p, 'diameter', 'd', wajib=False)
    if r is None and d is None:
        raise SoalTidakLengkap('Jari-jari atau diameter tidak ada.')
    r = r if r is not None else d / 2
    pi = _f(p, 'pi', wajib=False) or (Fraction(22, 7) if (2 * r) % 7 == 0 else Fraction(314, 100))
    return Jawaban('luas_lingkaran', pi * r * r, _pangkat(_satuan(p, 'cm'), 2), cara=f'π × {fmt(r)}²')


def r_luas_petak(p):
    """Luas dengan satuan petak: baris × petak per baris (Kelas IV)."""
    baris = _positif('Baris', _f(p, 'baris', 'r', 'banyak_baris'))
    kolom = _positif('Petak per baris', _f(p, 'kolom', 'c', 'petak_per_baris', 'per_baris'))
    return Jawaban('luas_petak', baris * kolom, _satuan(p, 'petak'), cara=f'{fmt(baris)} × {fmt(kolom)}')


def r_luas_petak_setengah(p):
    """Petak utuh ditambah setengah petak (Kelas IV)."""
    utuh = _f(p, 'petak_utuh', 'utuh', 'penuh')
    setengah = _f(p, 'setengah_petak', 'setengah')
    return Jawaban('luas_petak_setengah', utuh + setengah / 2, _satuan(p, 'petak'),
                   cara=f'{fmt(utuh)} + {fmt(setengah)} : 2')


def r_luas_gabungan(p):
    """Jumlah luas beberapa bagian, dikurangi bagian yang bertumpuk bila ada."""
    bagian = _list(p, 'luas_bagian', 'bagian', 'luas', 'angka')
    tumpang = _f(p, 'tumpang_tindih', 'tumpang', 'irisan', wajib=False, default=0)
    total = sum(bagian, Fraction(0)) - tumpang
    return Jawaban('luas_gabungan', total, _satuan(p, 'petak'),
                   cara=' + '.join(fmt(x) for x in bagian) + (f' − {fmt(tumpang)}' if tumpang else ''))


def r_luas_sisa(p):
    """Luas seluruhnya dikurangi bagian yang tidak termasuk."""
    total = _f(p, 'luas_total', 'total', 'seluruh', wajib=False)
    if total is None:
        total = _f(p, 'baris', 'r') * _f(p, 'kolom', 'c', 'petak_per_baris')
    kurang = _f(p, 'bagian_kosong', 'kosong', 'dikurangi', 'bagian')
    return Jawaban('luas_sisa', total - kurang, _satuan(p, 'petak'), cara=f'{fmt(total)} − {fmt(kurang)}')


# --------------------------------------------------------------------------- bangun ruang

def r_volume_kubus(p):
    s = _positif('Rusuk', _f(p, 'rusuk', 'sisi', 's'))
    return Jawaban('volume_kubus', s ** 3, _pangkat(_satuan(p, 'cm'), 3),
                   cara=f'{fmt(s)} × {fmt(s)} × {fmt(s)}')


def r_volume_balok(p):
    pj = _positif('Panjang', _f(p, 'panjang', 'p'))
    lb = _positif('Lebar', _f(p, 'lebar', 'l'))
    tg = _positif('Tinggi', _f(p, 'tinggi', 't'))
    return Jawaban('volume_balok', pj * lb * tg, _pangkat(_satuan(p, 'cm'), 3),
                   cara=f'{fmt(pj)} × {fmt(lb)} × {fmt(tg)}')


def r_volume_lapis(p):
    """Volume dari banyak kubus satuan per lapis dikali banyak lapis (Kelas IV)."""
    alas = _positif('Isi satu lapis', _f(p, 'alas', 'per_lapis', 'isi_lapis'))
    lapis = _positif('Banyak lapis', _f(p, 'lapis', 'tinggi', 'banyak_lapis'))
    return Jawaban('volume_lapis', alas * lapis, _satuan(p, 'kubus satuan'),
                   cara=f'{fmt(alas)} × {fmt(lapis)}')


def r_luas_permukaan_kubus(p):
    s = _positif('Rusuk', _f(p, 'rusuk', 'sisi', 's'))
    return Jawaban('luas_permukaan_kubus', 6 * s * s, _pangkat(_satuan(p, 'cm'), 2), cara=f'6 × {fmt(s)}²')


def r_luas_permukaan_balok(p):
    pj = _positif('Panjang', _f(p, 'panjang', 'p'))
    lb = _positif('Lebar', _f(p, 'lebar', 'l'))
    tg = _positif('Tinggi', _f(p, 'tinggi', 't'))
    return Jawaban('luas_permukaan_balok', 2 * (pj * lb + pj * tg + lb * tg),
                   _pangkat(_satuan(p, 'cm'), 2),
                   cara=f'2 × ({fmt(pj)}×{fmt(lb)} + {fmt(pj)}×{fmt(tg)} + {fmt(lb)}×{fmt(tg)})')


def r_rusuk_kubus(p):
    s = _positif('Rusuk', _f(p, 'rusuk', 'sisi', 's'))
    return Jawaban('rusuk_kubus', 12 * s, _satuan(p, 'cm'), cara=f'12 × {fmt(s)}')


# --------------------------------------------------------------------------- pengukuran

PANJANG = {'km': 1000, 'hm': 100, 'dam': 10, 'm': 1, 'dm': Fraction(1, 10),
           'cm': Fraction(1, 100), 'mm': Fraction(1, 1000)}
BERAT = {'ton': 1_000_000, 'kuintal': 100_000, 'kg': 1000, 'hg': 100, 'ons': 100, 'dag': 10,
         'g': 1, 'gram': 1, 'dg': Fraction(1, 10), 'cg': Fraction(1, 100), 'mg': Fraction(1, 1000)}
ISI = {'kl': 1000, 'hl': 100, 'dal': 10, 'l': 1, 'liter': 1, 'dl': Fraction(1, 10),
       'cl': Fraction(1, 100), 'ml': Fraction(1, 1000), 'cc': Fraction(1, 1000)}
WAKTU = {'jam': 3600, 'menit': 60, 'detik': 1, 'sekon': 1, 'hari': 86400, 'minggu': 604800}
TABEL = {'panjang': PANJANG, 'berat': BERAT, 'massa': BERAT, 'isi': ISI, 'volume': ISI, 'waktu': WAKTU}


def r_konversi(p):
    nilai = _f(p, 'nilai', 'angka', 'jumlah')
    dari = str(p.get('dari') or p.get('satuan_awal') or '').strip().lower()
    ke = str(p.get('ke') or p.get('satuan_tujuan') or '').strip().lower()
    for tabel in (PANJANG, BERAT, ISI, WAKTU):
        if dari in tabel and ke in tabel:
            return Jawaban('konversi', nilai * tabel[dari] / tabel[ke], ke,
                           cara=f'{fmt(nilai)} {dari} ke {ke}')
    raise SoalTidakLengkap(f'Satuan "{dari}" ke "{ke}" tidak dikenali.')


def r_kecepatan(p):
    jarak = _f(p, 'jarak', 's')
    waktu = _positif('Waktu', _f(p, 'waktu', 't'))
    return Jawaban('kecepatan', jarak / waktu, _satuan(p, 'km/jam'), cara=f'{fmt(jarak)} : {fmt(waktu)}')


def r_jarak(p):
    v = _f(p, 'kecepatan', 'v')
    t = _f(p, 'waktu', 't')
    return Jawaban('jarak', v * t, _satuan(p, 'km'), cara=f'{fmt(v)} × {fmt(t)}')


def r_waktu_tempuh(p):
    jarak = _f(p, 'jarak', 's')
    v = _positif('Kecepatan', _f(p, 'kecepatan', 'v'))
    return Jawaban('waktu_tempuh', jarak / v, _satuan(p, 'jam'), cara=f'{fmt(jarak)} : {fmt(v)}')


def r_debit(p):
    volume = _f(p, 'volume', 'isi')
    waktu = _positif('Waktu', _f(p, 'waktu', 't'))
    return Jawaban('debit', volume / waktu, _satuan(p, 'liter/detik'), cara=f'{fmt(volume)} : {fmt(waktu)}')


# --------------------------------------------------------------------------- data & peluang

def r_rata_rata(p):
    xs = _list(p, 'data', 'angka', 'nilai')
    return Jawaban('rata_rata', sum(xs, Fraction(0)) / len(xs), _satuan(p),
                   cara=f'jumlah {fmt(sum(xs, Fraction(0)))} : {len(xs)} data')


def r_jumlah_data(p):
    xs = _list(p, 'data', 'angka', 'nilai')
    return Jawaban('jumlah_data', sum(xs, Fraction(0)), _satuan(p), cara=f'{len(xs)} data dijumlah')


def r_median(p):
    xs = sorted(_list(p, 'data', 'angka', 'nilai'))
    n = len(xs)
    value = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2
    return Jawaban('median', value, _satuan(p), cara='nilai tengah setelah diurutkan')


def r_modus(p):
    xs = _list(p, 'data', 'angka', 'nilai')
    best = max(set(xs), key=lambda v: (xs.count(v), -xs.index(v)))
    return Jawaban('modus', best, _satuan(p), cara='nilai yang paling sering muncul')


def r_selisih_data(p):
    xs = _list(p, 'data', 'angka', 'nilai')
    return Jawaban('selisih_data', max(xs) - min(xs), _satuan(p),
                   cara=f'{fmt(max(xs))} − {fmt(min(xs))}')


def r_peluang(p):
    kejadian = _f(p, 'kejadian', 'berhasil', 'a')
    total = _positif('Banyak kemungkinan', _f(p, 'total', 'semua', 'kemungkinan', 'b'))
    return Jawaban('peluang', kejadian / total, _satuan(p), cara=f'{fmt(kejadian)} dari {fmt(total)}')


# --------------------------------------------------------------------------- perbandingan dua benda

def r_bandingkan(p):
    """Bandingkan dua nilai yang sudah dihitung; jawabannya nama pilihan, bukan angka."""
    a = _f(p, 'nilai_a', 'a')
    b = _f(p, 'nilai_b', 'b')
    nama_a = str(p.get('nama_a') or 'A')
    nama_b = str(p.get('nama_b') or 'B')
    if a == b:
        return Jawaban('bandingkan', None, teks='keduanya sama besar', cara=f'{fmt(a)} = {fmt(b)}')
    menang, besar, kecil = (nama_a, a, b) if a > b else (nama_b, b, a)
    return Jawaban('bandingkan', None, teks=menang, cara=f'{fmt(besar)} > {fmt(kecil)}',
                   tambahan={'nilai_a': a, 'nilai_b': b})


# --------------------------------------------------------------------------- daftar rumus

RUMUS = {
    # bilangan
    'tambah': r_tambah, 'kurang': r_kurang, 'kali': r_kali, 'bagi': r_bagi, 'hitung': r_hitung,
    'kpk': r_kpk, 'fpb': r_fpb, 'pola_bilangan': r_pola_bilangan,
    # pecahan, desimal, persen
    'pecahan_tambah': r_pecahan_tambah, 'pecahan_kurang': r_pecahan_kurang,
    'pecahan_kali': r_pecahan_kali, 'pecahan_bagi': r_pecahan_bagi, 'pecahan_dari': r_pecahan_dari,
    'pecahan_senilai': r_pecahan_senilai, 'pecahan_ke_desimal': r_pecahan_ke_desimal,
    'persen_dari': r_persen_dari, 'persen_berapa': r_persen_berapa, 'diskon': r_diskon,
    # rasio & skala
    'rasio_bagian': r_rasio_bagian, 'rasio_senilai': r_rasio_senilai,
    'skala': r_skala, 'skala_peta': r_skala_peta,
    # keliling
    'keliling_persegi': r_keliling_persegi, 'keliling_persegi_panjang': r_keliling_persegi_panjang,
    'keliling_segitiga': r_keliling_segitiga, 'keliling_segi_banyak': r_keliling_segi_banyak,
    'keliling_lingkaran': r_keliling_lingkaran,
    # luas
    'luas_persegi': r_luas_persegi, 'luas_persegi_panjang': r_luas_persegi_panjang,
    'luas_segitiga': r_luas_segitiga, 'luas_jajargenjang': r_luas_jajargenjang,
    'luas_trapesium': r_luas_trapesium, 'luas_layang_layang': r_luas_layang_layang,
    'luas_belah_ketupat': r_luas_belah_ketupat, 'luas_lingkaran': r_luas_lingkaran,
    'luas_petak': r_luas_petak, 'luas_petak_setengah': r_luas_petak_setengah,
    'luas_gabungan': r_luas_gabungan, 'luas_sisa': r_luas_sisa,
    # bangun ruang
    'volume_kubus': r_volume_kubus, 'volume_balok': r_volume_balok, 'volume_lapis': r_volume_lapis,
    'luas_permukaan_kubus': r_luas_permukaan_kubus, 'luas_permukaan_balok': r_luas_permukaan_balok,
    'rusuk_kubus': r_rusuk_kubus,
    # pengukuran
    'konversi': r_konversi, 'kecepatan': r_kecepatan, 'jarak': r_jarak,
    'waktu_tempuh': r_waktu_tempuh, 'debit': r_debit,
    # data & peluang
    'rata_rata': r_rata_rata, 'jumlah_data': r_jumlah_data, 'median': r_median, 'modus': r_modus,
    'selisih_data': r_selisih_data, 'peluang': r_peluang,
    # perbandingan
    'bandingkan': r_bandingkan,
}

JENIS = sorted(RUMUS)


def hitung(jenis: str, params: dict) -> Jawaban:
    """Hitung jawaban acuan. Lempar SoalTidakLengkap bila jenis tidak dikenal atau angka kurang."""
    fn = RUMUS.get(str(jenis).strip().lower())
    if fn is None:
        raise SoalTidakLengkap(f'Jenis soal "{jenis}" belum ada rumusnya di backend.')
    if not isinstance(params, dict):
        raise SoalTidakLengkap('Parameter soal harus berupa objek.')
    return fn(params)


# --------------------------------------------------------------------------- ekspresi aman

_AMAN = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub,
         ast.Mult, ast.Div, ast.USub, ast.UAdd, ast.Pow)


def hitung_ekspresi(text: str) -> Fraction:
    """Hitung ekspresi aritmetika sederhana. Hanya angka dan + − × : ( ) yang diterima."""
    expr = (text.replace('×', '*').replace('÷', '/').replace('−', '-')
            .replace('x', '*').replace('X', '*').replace(':', '/'))
    expr = re.sub(r'(?<=\d)\.(?=\d{3}\b)', '', expr)   # 100.000 -> 100000
    expr = re.sub(r'(?<=\d),(?=\d)', '.', expr)         # 2,5 -> 2.5
    if not re.fullmatch(r'[\d\s+\-*/().]+', expr):
        raise SoalTidakLengkap('Ekspresi memuat lambang yang tidak diizinkan.')
    try:
        tree = ast.parse(expr, mode='eval')
    except SyntaxError as e:
        raise SoalTidakLengkap('Ekspresi tidak bisa dibaca.') from e
    for node in ast.walk(tree):
        if not isinstance(node, _AMAN):
            raise SoalTidakLengkap('Ekspresi memuat bagian yang tidak diizinkan.')
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise SoalTidakLengkap('Ekspresi hanya boleh berisi angka.')

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            return Fraction(str(node.value))
        if isinstance(node, ast.UnaryOp):
            value = ev(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        left, right = ev(node.left), ev(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Pow):
            if right.denominator != 1 or right > 6:
                raise SoalTidakLengkap('Pangkat terlalu besar.')
            return left ** right.numerator
        if right == 0:
            raise SoalTidakLengkap('Pembagi nol.')
        return left / right

    return ev(tree)


# --------------------------------------------------------------------------- membaca angka di teks

ANGKA_RE = re.compile(r'(?<![\d/,.])(\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|'
                      r'\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)(?![\d/])')


def angka_dalam(text: str) -> list[Fraction]:
    """Semua bilangan yang tertulis di teks, termasuk pecahan dan pecahan campuran."""
    out = []
    for m in ANGKA_RE.finditer(text or ''):
        try:
            out.append(to_fraction(m.group(1)))
        except SoalTidakLengkap:
            continue
    return out


def menyebut(text: str, nilai: Fraction) -> bool:
    """Apakah teks menyebut bilangan ini? Desimal dibandingkan dengan toleransi pembulatan kecil."""
    if nilai is None:
        return False
    for found in angka_dalam(text):
        if found == nilai:
            return True
        if nilai.denominator != 1 and abs(float(found) - float(nilai)) < 0.005:
            return True
    return False
