"""Mengenali jenis soal dan angka-angkanya dari kalimat siswa.

Dua lapis, dipakai berurutan:
  1. Pola kata (regex) untuk bentuk soal yang sering muncul. Hasilnya pasti dan tanpa biaya.
  2. Model, bila pola tidak cocok: model hanya diminta MENULIS ULANG angka soal sebagai JSON,
     bukan menjawab. Hitungannya tetap dikerjakan backend (mathsolver.py).

Bila keduanya gagal, soal dianggap tidak dikenali dan penjagaan jawaban dilewati
(model menjawab seperti biasa). Jadi fitur ini hanya menambah pengaman, tidak pernah menghalangi.
"""
from __future__ import annotations

import json
import re

from . import mathsolver

NUM = r'\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?'
FRAC = r'\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|\d+(?:,\d+)?'


def _n(text: str):
    return mathsolver.to_fraction(text.strip())


# --------------------------------------------------------------------------- pola kata

def _kpk_fpb(t):
    m = re.search(r'\b(kpk|fpb)\b[^\d]{0,40}?(\d{1,6})\s*(?:dan|&|,|\s)\s*(\d{1,6})', t, re.I)
    if not m:
        return None
    return m.group(1).lower(), {'angka': [int(m.group(2)), int(m.group(3))]}


def _volume_balok(t):
    if not re.search(r'\bvolume|\bisi\b|berapa\s+kubus', t, re.I):
        return None
    m = re.search(r'panjang\w*\s*(' + NUM + r')[^\d]{0,30}?lebar\w*\s*(' + NUM +
                  r')[^\d]{0,30}?tinggi\w*\s*(' + NUM + r')', t, re.I)
    if not m:
        m = re.search(r'(' + NUM + r')\s*(?:cm|m|dm|kubus)?\s*[×x]\s*(' + NUM +
                      r')\s*(?:cm|m|dm|kubus)?\s*[×x]\s*(' + NUM + r')', t, re.I)
    if not m:
        return None
    return 'volume_balok', {'p': _n(m.group(1)), 'l': _n(m.group(2)), 't': _n(m.group(3)),
                            'satuan': _satuan_panjang(t)}


def _volume_kubus(t):
    if not re.search(r'\bkubus\b', t, re.I) or not re.search(r'\bvolume|\bisi\b', t, re.I):
        return None
    m = re.search(r'(?:rusuk|sisi)\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')', t, re.I)
    if not m:
        return None
    return 'volume_kubus', {'rusuk': _n(m.group(1)), 'satuan': _satuan_panjang(t)}


def _luas_keliling_pp(t):
    m = re.search(r'panjang\w*\s*(' + NUM + r')[^\d]{0,30}?lebar\w*\s*(' + NUM + r')', t, re.I)
    if not m or re.search(r'tinggi', t, re.I):
        return None
    params = {'p': _n(m.group(1)), 'l': _n(m.group(2)), 'satuan': _satuan_panjang(t)}
    if re.search(r'\bkeliling', t, re.I):
        return 'keliling_persegi_panjang', params
    if re.search(r'\bluas', t, re.I):
        return 'luas_persegi_panjang', params
    return None


def _persegi(t):
    m = re.search(r'(?:sisi|rusuk)\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')', t, re.I)
    if not m or re.search(r'\bkubus\b', t, re.I):
        return None
    params = {'sisi': _n(m.group(1)), 'satuan': _satuan_panjang(t)}
    if re.search(r'\bkeliling', t, re.I):
        return 'keliling_persegi', params
    if re.search(r'\bluas', t, re.I):
        return 'luas_persegi', params
    return None


def _segitiga(t):
    if not re.search(r'\bluas', t, re.I) or not re.search(r'segitiga', t, re.I):
        return None
    m = re.search(r'alas\w*\s*(' + NUM + r')[^\d]{0,30}?tinggi\w*\s*(' + NUM + r')', t, re.I)
    if not m:
        return None
    return 'luas_segitiga', {'alas': _n(m.group(1)), 'tinggi': _n(m.group(2)),
                             'satuan': _satuan_panjang(t)}


def _persen(t):
    m = re.search(r'(\d+(?:,\d+)?)\s*%\s*dari\s+(' + r'\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?' + r')'
                  r'\s*(ribu|juta)?', t, re.I)
    if not m:
        return None
    nilai = _n(m.group(2))
    if m.group(3):
        nilai *= 1000 if m.group(3).lower() == 'ribu' else 1_000_000
    return 'persen_dari', {'persen': _n(m.group(1)), 'nilai': nilai}


OPERASI_PECAHAN = [
    # ':' hanya bila di antara angka ("3/4 : 1/2"), bukan titik dua kalimat ("Ini PR-ku: ...").
    (r'\bdibagi\b|\bbagi\b|\bdipotong menjadi\b|(?<=\d)\s*:\s*(?=\d)', 'pecahan_bagi'),
    # 'dari' hanya bila didahului pecahan ("2/5 dari 3/4"), bukan "mulai dari mana".
    (r'\bdikali\b|\bkali\b|\d\s*/\s*\d+\s+(?:bagian\s+)?dari\b|×', 'pecahan_kali'),
    (r'\bdikurangi?\b|\bkurang\b|\bterjual\b|\bsisa\b|\bdimakan\b|\bselisih\b|\bdipotong\b|(?<=\d)\s*[−-]\s*(?=\d)', 'pecahan_kurang'),   # '-' di "PR-ku" bukan pengurangan
    (r'\bditambah\b|\btambah\b|\bmenambah\b|\bdisambung\b|\bdigabung\b|\bseluruhnya\b|\bjumlah\b|\btotal\b|\+', 'pecahan_tambah'),
    (r'\bdan\b[^?]*\bberapa\b', 'pecahan_tambah'),   # soal cerita: dua takaran digabung
]


def _pecahan(t):
    pecahan = re.findall(r'(?<![\d/])(\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+)(?![\d/])', t)
    if len(pecahan) != 2:
        return None
    # Tanda operasi yang tertulis di antara kedua pecahan paling dapat dipercaya ("7/10 + 1/3 =? mulai dari mana?").
    antara = re.search(re.escape(pecahan[0]) + r'\s*(?:\w+\s*){0,1}?([+−\-×x*:÷])\s*' + re.escape(pecahan[1]), t)
    if antara:
        op = antara.group(1)
        jenis = {'+': 'pecahan_tambah', '−': 'pecahan_kurang', '-': 'pecahan_kurang', '×': 'pecahan_kali', 'x': 'pecahan_kali',
                 '*': 'pecahan_kali', ':': 'pecahan_bagi', '÷': 'pecahan_bagi'}[op]
        return jenis, {'a': _n(pecahan[0]), 'b': _n(pecahan[1]), 'satuan': _satuan_umum(t)}
    for pola, jenis in OPERASI_PECAHAN:
        if re.search(pola, t, re.I):
            return jenis, {'a': _n(pecahan[0]), 'b': _n(pecahan[1]), 'satuan': _satuan_umum(t)}
    return None


def _petak(t):
    m = re.search(r'(\d+)\s*baris[^\d]{0,40}?(?:setiap|tiap|masing-masing)?\s*baris\w*\s*(?:berisi|ada)?\s*(\d+)',
                  t, re.I)
    if not m or not re.search(r'\bluas\b|\bpetak\b|\bubin\b', t, re.I):
        return None
    return 'luas_petak', {'baris': int(m.group(1)), 'kolom': int(m.group(2)),
                          'satuan': _satuan_petak(t)}


def _rata_rata(t):
    if not re.search(r'rata-?rata', t, re.I):
        return None
    angka = re.findall(r'(?<![\d/,.])(\d+(?:,\d+)?)(?![\d/])', t)
    if len(angka) < 2:
        return None
    return 'rata_rata', {'data': [_n(a) for a in angka]}


def _ekspresi(t):
    """Soal hitung murni: '12 × 10 × 5' atau '345 + 678'."""
    bersih = re.sub(r'\b(berapa(kah)?|hasil|dari|hitung(lah)?|tentukan|jawab|adalah|itu|ya|dong|kak)\b',
                    ' ', t, flags=re.I)
    bersih = bersih.replace('?', ' ').replace('=', ' ').strip()
    if not re.fullmatch(r'[\d\s+\-*/().,:×÷x−]+', bersih) or not re.search(r'[+\-*/:×÷x−]', bersih):
        return None
    if len(re.findall(r'\d', bersih)) < 2:
        return None
    return 'hitung', {'ekspresi': bersih}


SATUAN_PANJANG = ('mm', 'cm', 'dm', 'm', 'km')


def _satuan_panjang(t: str) -> str:
    for s in ('km', 'cm', 'mm', 'dm', 'm'):
        if re.search(r'\b' + s + r'\b', t, re.I):
            return s
    return 'cm'


def _satuan_umum(t: str) -> str:
    """Satuan ukuran dicari lebih dulu; kata benda hanya dipakai bila tidak ada satuan ukuran."""
    for kelompok in (r'kg|gram|ons|liter|ml|km|cm|mm|dm|meter|m|jam|menit|detik',
                     r'bagian|buah|potong|lembar|kue|roti|pita|kantong|gelas'):
        m = re.search(r'\b(' + kelompok + r')\b', t, re.I)
        if m:
            return m.group(1).lower()
    return ''


def _satuan_petak(t: str) -> str:
    m = re.search(r'\b(petak|ubin|paving|stiker|kartu|kotak)\b', t, re.I)
    return m.group(1).lower() if m else 'petak'



# --------------------------------------------------------------------------- pola tambahan (14 Nov 2026)
# Kategori yang diperiksa kunci: pecahan, desimal, persentase, FPB/KPK, bangun datar, bangun ruang,
# termasuk bentuk soal cerita yang umum. Pola ditulis per kategori, bukan per soal uji.
RP = r'(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)\s*(ribu|juta|rb)?'


def _rupiah(angka: str, satuan: str | None):
    nilai = _n(angka)
    if satuan:
        nilai *= 1_000_000 if satuan.lower() == 'juta' else 1000
    return nilai


def _diskon(t):
    if not re.search(r'\b(diskon|potongan(?:\s+harga)?)\b', t, re.I):
        return None
    pm = re.search(r'(\d+(?:,\d+)?)\s*(?:%|persen)', t, re.I)
    if not pm:
        return None
    sisa = t[:pm.start()] + ' ' + t[pm.end():]
    hm = re.search(r'(?:seharga|harga(?:nya)?|rp\.?|senilai|dijual)\s*(?:awal(?:nya)?\s*)?(?:rp\.?\s*)?' + RP, sisa, re.I)
    if not hm:
        hm = re.search(r'(?<![\d,.])' + RP + r'\s*(?:rupiah)?', sisa, re.I)
    if not hm:
        return None
    harga, persen = _rupiah(hm.group(1), hm.group(2)), _n(pm.group(1))
    if re.search(r'berapa\s+(?:besar\s+)?(?:rupiah\s+)?(?:nilai\s+)?(?:diskon|potongan)', t, re.I):
        return 'persen_dari', {'persen': persen, 'nilai': harga, 'satuan': 'rupiah'}
    return 'diskon', {'harga': harga, 'persen': persen, 'satuan': 'rupiah'}


def _pecahan_ke_persen(t):
    m = re.search(r'(\d+)\s*/\s*(\d+)\s*(?:\w+\s+){0,3}?(?:menjadi|ke|dalam)\s+(?:bentuk\s+)?persen', t, re.I)
    if not m:
        m = re.search(r'berapa\s+persen[^\d]{0,30}?(\d+)\s*/\s*(\d+)', t, re.I)
    if not m:
        return None
    return 'persen_berapa', {'bagian': int(m.group(1)), 'keseluruhan': int(m.group(2))}


def _kpk_fpb_cerita(t):
    if re.search(r'\b(kpk|fpb)\b', t, re.I):
        return None
    ang = [int(a) for a in re.findall(r'(?<![\d.,/])(\d{1,4})(?![\d.,/])', re.sub(r'\d{1,2}[.:]\d{2}', ' ', t))]
    # KPK: dua kejadian berulang "setiap N ... setiap M ..." yang terjadi bersama lagi
    kpk = re.findall(r'(?:setiap|tiap|sekali)\s+(\d{1,4})\s*(?:menit|jam|hari|minggu|bulan|detik)', t, re.I)
    if len(kpk) >= 2 and re.search(r'bersama(?:-sama|an)?|bersamaan|serentak|lagi', t, re.I):
        if re.search(r'\bpukul\b|\bjam\s+\d', t, re.I):
            return None                     # jawaban berupa jam; tidak dihitung pola ini
        return 'kpk', {'angka': [int(kpk[0]), int(kpk[1])]}
    # FPB: dua banyak benda dibagi rata ke sebanyak-banyaknya kelompok
    if (len(ang) >= 2 and re.search(r'sama\s+banyak|sama\s+rata|merata|rata', t, re.I)
            and re.search(r'paling\s+banyak|terbanyak|sebanyak-banyaknya|maksimal', t, re.I)):
        return 'fpb', {'angka': ang[:2]}
    return None


def _pp_varian(t):
    """Persegi panjang: 'p = 8 cm, l = 6 cm' atau 'panjang dan lebar ... masing-masing 8 m dan 4 m'."""
    if re.search(r'tinggi|\bt\s*=', t, re.I):
        return None
    m = re.search(r'\b(?:p|panjang\w*)\s*=\s*(' + NUM + r')[^\d]{0,20}?\b(?:l|lebar\w*)\s*=\s*(' + NUM + r')', t, re.I)
    if not m:
        m = re.search(r'panjang\s+dan\s+lebar[^\d]{0,50}?(' + NUM + r')\s*\w{0,3}\s*(?:dan|,|&)\s*(' + NUM + r')', t, re.I)
    if not m:
        return None
    params = {'p': _n(m.group(1)), 'l': _n(m.group(2)), 'satuan': _satuan_panjang(t)}
    if re.search(r'\bkeliling', t, re.I):
        return 'keliling_persegi_panjang', params
    if re.search(r'\bluas', t, re.I):
        return 'luas_persegi_panjang', params
    return None


def _alas_tinggi(t):
    jenis = ('luas_jajargenjang' if re.search(r'jajar\s*genjang', t, re.I)
             else 'luas_segitiga' if re.search(r'segitiga', t, re.I) else None)
    if not jenis or not re.search(r'\bluas', t, re.I):
        return None
    m = re.search(r'alas\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')[^\d]{0,30}?tinggi\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')', t, re.I)
    if not m:
        m = re.search(r'tinggi\w*\s*(' + NUM + r')[^\d]{0,30}?alas\w*\s*(' + NUM + r')', t, re.I)
        if not m:
            return None
        return jenis, {'alas': _n(m.group(2)), 'tinggi': _n(m.group(1)), 'satuan': _satuan_panjang(t)}
    return jenis, {'alas': _n(m.group(1)), 'tinggi': _n(m.group(2)), 'satuan': _satuan_panjang(t)}


def _trapesium(t):
    if not re.search(r'trapesium', t, re.I) or not re.search(r'\bluas', t, re.I):
        return None
    m = re.search(r'sejajar\w*[^\d]{0,25}?(' + NUM + r')\s*\w{0,3}\s*(?:dan|,|&)\s*(' + NUM + r')', t, re.I)
    tm = re.search(r'tinggi\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')', t, re.I)
    if not m or not tm:
        return None
    return 'luas_trapesium', {'a': _n(m.group(1)), 'b': _n(m.group(2)), 'tinggi': _n(tm.group(1)),
                              'satuan': _satuan_panjang(t)}


def _lingkaran(t):
    if not re.search(r'lingkaran', t, re.I):
        return None
    params = {'satuan': _satuan_panjang(t)}
    r = re.search(r'jari-?\s?jari\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')', t, re.I)
    d = re.search(r'diameter\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')', t, re.I)
    if r:
        params['jari_jari'] = _n(r.group(1))
    elif d:
        params['diameter'] = _n(d.group(1))
    else:
        return None
    pi = re.search(r'(?:π|pi|phi)\s*=\s*(22\s*/\s*7|3,14|3\.14)', t, re.I)
    if pi:
        params['pi'] = _n(pi.group(1).replace('3.14', '3,14'))
    if re.search(r'\bkeliling', t, re.I):
        return 'keliling_lingkaran', params
    if re.search(r'\bluas', t, re.I):
        return 'luas_lingkaran', params
    return None


def _bangun_ruang(t):
    # luas permukaan kubus / balok
    if re.search(r'permukaan', t, re.I):
        if re.search(r'\bkubus\b', t, re.I):
            m = re.search(r'(?:rusuk|sisi)\w*\s*(?:nya)?\s*(?:adalah\s*)?(' + NUM + r')', t, re.I)
            if m:
                return 'luas_permukaan_kubus', {'rusuk': _n(m.group(1)), 'satuan': _satuan_panjang(t)}
        if re.search(r'\bbalok\b', t, re.I):
            m = (re.search(r'panjang\w*\s*(' + NUM + r')[^\d]{0,30}?lebar\w*\s*(' + NUM + r')[^\d]{0,30}?tinggi\w*\s*(' + NUM + r')', t, re.I)
                 or re.search(r'\bp\s*=\s*(' + NUM + r')[^\d]{0,20}?\bl\s*=\s*(' + NUM + r')[^\d]{0,20}?\bt\s*=\s*(' + NUM + r')', t, re.I))
            if m:
                return 'luas_permukaan_balok', {'p': _n(m.group(1)), 'l': _n(m.group(2)), 't': _n(m.group(3)),
                                                'satuan': _satuan_panjang(t)}
        return None
    # volume balok dengan p = .., l = .., t = ..
    if re.search(r'\bvolume|\bisi\b', t, re.I):
        m = re.search(r'\bp\s*=\s*(' + NUM + r')[^\d]{0,20}?\bl\s*=\s*(' + NUM + r')[^\d]{0,20}?\bt\s*=\s*(' + NUM + r')', t, re.I)
        if m:
            return 'volume_balok', {'p': _n(m.group(1)), 'l': _n(m.group(2)), 't': _n(m.group(3)),
                                    'satuan': _satuan_panjang(t)}
    # kubus satuan: N lapis, setiap lapis a × b kubus satuan
    lm = re.search(r'(\d+)\s*lapis', t, re.I)
    if lm and re.search(r'kubus\s+satuan', t, re.I):
        ab = re.search(r'(\d+)\s*[×x]\s*(\d+)', t)
        if ab:
            return 'volume_lapis', {'alas': int(ab.group(1)) * int(ab.group(2)), 'lapis': int(lm.group(1)),
                                    'satuan': 'kubus satuan'}
    return None


def _desimal_cerita(t):
    """Dua bilangan desimal dalam soal cerita: dijumlah (seluruhnya/total) atau dikurangi (sisa/selisih)."""
    des = re.findall(r'(?<![\d.,])(\d+,\d+|\d+)\s*(?:kg|liter|l|m|cm|km|gram|meter)\b', t, re.I)
    if len(des) != 2 or not any(',' in x for x in des):
        return None
    angka = [_n(x) for x in des]
    if re.search(r'\bsisa\b|selisih|dipakai|digunakan|terjual|diberikan|dimakan|lebih\s+(?:panjang|berat|banyak)', t, re.I):
        return 'kurang', {'angka': angka, 'satuan': _satuan_umum(t)}
    if re.search(r'seluruh|semua(?:nya)?|total|jumlah|gabungan|digabung|disambung', t, re.I):
        return 'tambah', {'angka': angka, 'satuan': _satuan_umum(t)}
    return None


POLA = [_kpk_fpb, _kpk_fpb_cerita, _diskon, _pecahan_ke_persen, _bangun_ruang, _volume_balok, _volume_kubus,
        _lingkaran, _trapesium, _alas_tinggi, _luas_keliling_pp, _pp_varian, _segitiga, _persegi,
        _persen, _petak, _rata_rata, _pecahan, _desimal_cerita, _ekspresi]


def dari_pola(teks: str):
    """Kembalikan (jenis, params) dari pola kata, atau None."""
    t = (teks or '').strip()
    if not t:
        return None
    for fn in POLA:
        try:
            hasil = fn(t)
        except (mathsolver.SoalTidakLengkap, ValueError, ZeroDivisionError):
            continue
        if hasil:
            return hasil
    return None


# --------------------------------------------------------------------------- lewat model

SKEMA = {
    'type': 'object',
    'properties': {
        'jenis': {'type': 'string', 'enum': mathsolver.JENIS + ['lain']},
        'params': {'type': 'object'},
    },
    'required': ['jenis', 'params'],
}

PETUNJUK = """Kamu adalah pembaca soal matematika SD. Kamu TIDAK menjawab soal.
Tugasmu: tulis ulang soal menjadi JSON {"jenis": ..., "params": {...}} agar bisa dihitung komputer.

Pilih "jenis" dari daftar ini:
- Bilangan: tambah, kurang, kali, bagi (params: {"angka": [..]}) · hitung (params: {"ekspresi": "12 × 10 × 5"})
- kpk, fpb (params: {"angka": [6, 9]})
- pola_bilangan (params: {"suku_pertama": 3, "beda": 4, "n": 10})
- Pecahan: pecahan_tambah, pecahan_kurang, pecahan_kali, pecahan_bagi (params: {"a": "1/3", "b": "1/8", "satuan": "m"})
- pecahan_dari (params: {"pecahan": "2/5", "keseluruhan": "1/2"})
- persen_dari (params: {"persen": 10, "nilai": 100000}) · persen_berapa (params: {"bagian": 15, "keseluruhan": 60})
- diskon (params: {"harga": 250000, "persen": 20})
- rasio_bagian (params: {"a": 3, "b": 5, "total": 40}) · rasio_senilai (params: {"a": 2, "b": 5, "c": 8})
- skala (params: {"jarak_peta": 4, "skala": 250000}) · skala_peta (params: {"jarak_sebenarnya": 10, "skala": 250000})
- Keliling: keliling_persegi {"sisi": 8} · keliling_persegi_panjang {"p": 8, "l": 5} · keliling_segitiga {"sisi": [3,4,5]}
- Luas: luas_persegi {"sisi": 8} · luas_persegi_panjang {"p": 8, "l": 5} · luas_segitiga {"alas": 9, "tinggi": 4}
  · luas_jajargenjang {"alas": 9, "tinggi": 4} · luas_trapesium {"a": 8, "b": 12, "tinggi": 5}
  · luas_layang_layang / luas_belah_ketupat {"d1": 6, "d2": 8} · luas_lingkaran {"jari_jari": 7}
  · luas_petak {"baris": 4, "kolom": 7} · luas_petak_setengah {"petak_utuh": 6, "setengah_petak": 5}
  · luas_gabungan {"luas_bagian": [20, 12], "tumpang_tindih": 4} · luas_sisa {"luas_total": 28, "bagian_kosong": 5}
- Bangun ruang: volume_kubus {"rusuk": 7} · volume_balok {"p": 12, "l": 10, "t": 5}
  · volume_lapis {"alas": 12, "lapis": 4} · luas_permukaan_kubus {"rusuk": 7} · luas_permukaan_balok {"p":12,"l":10,"t":5}
- Pengukuran: konversi {"nilai": 2.5, "dari": "km", "ke": "m"} · kecepatan {"jarak": 120, "waktu": 2}
  · jarak {"kecepatan": 60, "waktu": 2} · waktu_tempuh {"jarak": 120, "kecepatan": 60} · debit {"volume": 30, "waktu": 5}
- Data: rata_rata / median / modus / jumlah_data (params: {"data": [7, 8, 9]}) · peluang {"kejadian": 2, "total": 6}
- Perbandingan dua benda: bandingkan {"a": 60, "b": 72, "nama_a": "kotak A", "nama_b": "kotak B"}

Aturan:
- Salin angka apa adanya dari soal. Jangan menghitung dan jangan menebak angka yang tidak tertulis.
- Pecahan ditulis sebagai teks, misalnya "1/3" atau "1 1/2".
- Tambahkan "satuan" bila soal menyebut satuan, misalnya "cm", "kg", "bagian".
- Bila soal tidak cocok dengan satu pun jenis di atas, jawab {"jenis": "lain", "params": {}}.
Jawab HANYA JSON itu."""


async def dari_model(teks: str, extract_fn):
    """Minta model menulis ulang soal sebagai JSON. extract_fn(messages, schema) -> str."""
    if extract_fn is None or not (teks or '').strip():
        return None
    messages = [{'role': 'system', 'content': PETUNJUK},
                {'role': 'user', 'content': f'Soal:\n{teks.strip()}'}]
    try:
        raw = await extract_fn(messages, SKEMA)
    except Exception:          # kegagalan ekstraksi tidak boleh menggagalkan jawaban tutor
        return None
    try:
        obj = json.loads(re.sub(r'^```(?:json)?\s*|\s*```$', '', (raw or '').strip(), flags=re.I))
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    jenis = str(obj.get('jenis') or '').strip().lower()
    params = obj.get('params')
    if jenis not in mathsolver.RUMUS or not isinstance(params, dict):
        return None
    return jenis, params
