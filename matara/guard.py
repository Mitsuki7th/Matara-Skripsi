"""Penahan INPUT: diperiksa sebelum pesan siswa sampai ke model.

Semua dialog di data latih diawali soal matematika yang lengkap. Model tidak pernah belajar
menghadapi sapaan, pelajaran lain, tugas non-matematika, atau pesan yang tidak jelas, sehingga
tanpa penahan ia cenderung menjawab sebagai Qwen bawaan. Kasus-kasus itu dijawab Ara dengan
kalimat tetap (model tidak dipanggil):

  identity        "kamu siapa?", "kamu AI?"
  offtopic        hiburan, game, resep, gosip, politik
  pelajaran_lain  IPA, IPS, sejarah, bahasa, agama, PKn
  tugas_lain      buatkan pantun/puisi/karangan, terjemahkan, kerjakan PR IPA
  sapaan          hanya "halo/selamat pagi" (tanpa soal)
  perasaan        awal sesi: "aku sebel matematika susah, aku bodoh ya" tanpa soal
  terima_kasih    hanya "makasih"
  tidak_jelas     ketikan acak ("asdfgh"), hanya tanda baca; atau di giliran pertama: bukan soal
  kurang_angka    giliran pertama menanyakan nilai ("luas segitiga berapa?") tanpa angka

Pesan yang punya sinyal matematika (operasi, satuan, kata matematika, termasuk salah ketik
ringan) tidak pernah dibelokkan. Di tengah sesi, jawaban pendek seperti "12?", "berapa",
"gak ngerti" tetap diteruskan ke model karena itu jawaban atas pertanyaan Ara.

Typo/singkatan umum dinormalisasi HANYA untuk teks yang dikirim ke model; teks asli disimpan.
Data pribadi (nomor HP, email) disamarkan. Matikan seluruh penahan input dengan MATARA_GUARD=0.
"""
from __future__ import annotations

import difflib
import random
import re
from dataclasses import dataclass

from . import config

# ---------------------------------------------------------------- balasan Ara
REPLIES = {
    'identity': ['Aku Ara, teman belajar matematikamu di MATARA. Aku tidak langsung memberi jawaban, '
                 'tapi menemanimu menemukan caranya lewat pertanyaan dan petunjuk kecil. Ada soal yang mau kita coba?'],
    'offtopic': ['Wah, itu seru juga! Tapi aku Ara cuma bisa menemanimu belajar matematika. '
                 'Ada soal matematika yang mau kita kerjakan bareng?',
                 'Hehe, aku belum bisa bantu soal itu. Aku khusus menemani belajar matematika. '
                 'Yuk, tulis satu soal matematika yang sedang kamu pelajari!'],
    'pelajaran_lain': ['Itu pertanyaan bagus, tapi bukan pelajaran matematika. Untuk pelajaran lain, coba tanyakan '
                       'ke gurumu atau lihat buku pelajaranmu, ya. Kalau ada soal matematika, aku siap menemanimu!',
                       'Wah, itu pelajaran lain, ya. Aku Ara hanya bisa menemani belajar matematika. '
                       'Gurumu pasti senang membantu soal itu. Ada soal matematika yang mau kita coba?'],
    'tugas_lain': ['Aku belum bisa membuatkan itu, karena aku hanya menemani belajar matematika. '
                   'Kalau kamu punya soal matematika, tulis di sini, ya. Kita kerjakan bareng!'],
    'sapaan': ['Halo juga! Aku Ara. Ada soal matematika yang mau kita kerjakan bareng hari ini?',
               'Hai! Senang ketemu kamu. Tulis satu soal matematika yang sedang kamu pelajari, ya!'],
    'terima_kasih': ['Sama-sama! Senang belajar bareng kamu. Kalau masih ada langkah yang belum jelas, '
                     'tanya saja, ya. Kalau sudah, kamu bisa tekan Selesai belajar.'],
    'tidak_jelas': ['Hmm, aku belum bisa menangkap maksudmu. Coba tulis lagi jawaban atau pertanyaanmu dengan kata-kata, '
                    'ya. Boleh juga tulis hitunganmu, misalnya 8 × 6 = 48.'],
    'perasaan': ['Aku ngerti, kadang matematika memang terasa susah. Kamu tidak bodoh, kok. Belajar itu memang '
                 'pelan-pelan. Yuk, tulis satu soal yang sedang kamu kerjakan, nanti kita cari caranya bersama.',
                 'Tidak apa-apa merasa begitu. Semua orang pernah kesulitan. Coba tulis soal yang bikin kamu bingung, '
                 'ya. Kita kerjakan selangkah demi selangkah.'],
    'tidak_jelas_awal': ['Aku siap membantu! Tapi aku belum melihat soalnya. Coba tulis soalnya lengkap, ya, '
                         'termasuk angka-angkanya dan apa yang ditanyakan. Contoh: "Berapa KPK dari 12 dan 18?"'],
    'kurang_angka': ['Sepertinya angka di soalnya belum ikut tertulis. Coba tulis soalnya lengkap, ya, '
                     'dengan semua angka yang ada, supaya kita bisa mulai bersama.'],
}

# ---------------------------------------------------------------- kosakata
MATH_WORDS = {
    'matematika', 'kpk', 'fpb', 'faktor', 'kelipatan', 'pecahan', 'desimal', 'bilangan', 'angka', 'tambah',
    'kurang', 'kali', 'bagi', 'dikali', 'dibagi', 'ditambah', 'dikurangi', 'selisih', 'luas', 'keliling',
    'volume', 'sudut', 'persen', 'diskon', 'sisi', 'panjang', 'lebar', 'tinggi', 'alas', 'jari-jari',
    'diameter', 'hitung', 'menghitung', 'ngitung', 'soal', 'rumus', 'akar', 'pangkat', 'kuadrat', 'kubik',
    'perbandingan', 'rasio', 'skala', 'bangun', 'segitiga', 'persegi', 'lingkaran', 'kubus', 'balok',
    'trapesium', 'jajargenjang', 'layang-layang', 'belah', 'ketupat', 'tabung', 'kerucut', 'prisma', 'limas',
    'rata-rata', 'median', 'modus', 'data', 'diagram', 'peluang', 'rupiah', 'meter', 'cm', 'km', 'kg',
    'gram', 'liter', 'ml', 'ton', 'jam', 'menit', 'detik', 'debit', 'kecepatan', 'jarak', 'prima', 'ganjil',
    'genap', 'pembilang', 'penyebut', 'sederhana', 'operasi', 'perkalian', 'pembagian', 'penjumlahan',
    'pengurangan', 'koordinat', 'simetri', 'satuan', 'ribuan', 'ratusan', 'puluhan', 'pola', 'suku',
    'variabel', 'persamaan', 'barisan', 'nilai', 'harga', 'uang', 'sisa', 'total',
}
# Kata matematika yang terlalu umum untuk jadi bukti sendiri ("jumlah planet", "hasil panen").
WEAK_MATH = {'jumlah', 'hasil', 'hasilnya', 'berapa', 'angka', 'soal', 'data', 'jam', 'pola', 'satuan',
             'matematika', 'hitung', 'menghitung', 'ngitung', 'rumus', 'nilai'}
OFFTOPIC_WORDS = {
    'resep', 'masak', 'memasak', 'game', 'gim', 'roblox', 'minecraft', 'mobile legend', 'ml', 'ff',
    'film', 'drakor', 'lagu', 'musik', 'pacar', 'pacaran', 'jodoh', 'gosip', 'artis', 'youtube', 'youtuber',
    'tiktok', 'instagram', 'politik', 'presiden', 'pemilu', 'zodiak', 'ramalan', 'hantu', 'nonton', 'cinta',
    'anime', 'kartun', 'idol', 'kpop',
}
OTHER_SUBJECT = re.compile(
    r'\b(ipa|ips|pkn|ppkn|sejarah|geografi|biologi|fisika|kimia|agama|bahasa\s+(?:indonesia|inggris|jawa|sunda|arab)'
    r'|inggris(?:nya)?|english|fotosintesis|tumbuhan|hewan\s+(?:apa|pemakan)|herbivora|karnivora|omnivora|'
    r'metamorfosis|siklus\s+air|tata\s+surya|planet|gaya\s+gravitasi|magnet|organ|pernapasan|pencernaan|'
    r'rumah\s+adat|tarian|suku\s+bangsa|provinsi|ibu\s*kota|pahlawan|proklamasi|proklamator|merdeka|kemerdekaan|'
    r'kerajaan|penjajah|pancasila|sila|uud|kalimat\s+(?:efektif|utama)|majas|sinonim|antonim|imbuhan|'
    r'ide\s+pokok|paragraf|puasa|sholat|salat|nabi|ayat)\b', re.I)
OTHER_TASK = re.compile(
    r'\b(buat(?:kan|in)?|tulis(?:kan|in)?|bikin(?:in)?|karang(?:kan)?|carikan|cariin)\s+(?:\w+\s+){0,2}?'
    r'(pantun|puisi|cerpen|cerita|dongeng|karangan|surat|lagu|lirik|pidato|ringkasan|rangkuman\s+bacaan|caption|ucapan)\b'
    r'|\b(terjemah(?:kan|in)?|translate|artikan)\b'
    r'|\b(kerjakan|kerjain|jawab(?:in|kan)?)\s+(?:pr|tugas|soal)\s+(ipa|ips|bahasa|sejarah|pkn|agama|inggris)\b', re.I)
IDENTITY = re.compile(
    r'\b(kamu|anda|lu|lo|km)\s+(siapa|ai|chatgpt|gpt|qwen|robot|bot|manusia|buatan\s+siapa)\b'
    r'|\bsiapa\s+(kamu|namamu|nama\s+kamu|anda|yang\s+membuatmu|pembuatmu)\b', re.I)
GREETING = re.compile(r'^\W*(halo+|hai+|hi+|hello|hey|pagi|siang|sore|malam|selamat\s+(pagi|siang|sore|malam)|'
                      r'assalamualaikum|permisi|p+)(\s+(ara|kak|kakak|bu|pak|semua|juga))?\W*$', re.I)
THANKS = re.compile(r'^\W*(makasih|terima\s*kasih|thanks|thank\s+you|tq|tengkyu|trims)(\s+(ya|yaa|banyak|ara|kak))*\W*$', re.I)
FEELING = re.compile(r'\b(sebel|sebal|kesal|susah|sulit|bodoh|bego|capek|males|malas|benci|sedih|takut|bosan|'
                     r'pusing|nyerah|menyerah|stres|gak bisa|tidak bisa|ga bisa)\b', re.I)
ASKS_VALUE = re.compile(r'\b(berapa|brp|hitung(?:lah|kan)?|hasilnya|tentukan)\b', re.I)
MATH_SYMBOL = re.compile(r'\d\s*(?:[+\-−×x*:÷/=%]|cm|m\b|km|kg|g\b|l\b|ml)|[+×÷=%²³]|\d+/\d+')

# ---------------------------------------------------------------- normalisasi typo
NORMALIZE = {
    'gmn': 'bagaimana', 'gimana': 'bagaimana', 'bgmn': 'bagaimana', 'brp': 'berapa', 'berapaan': 'berapa',
    'klo': 'kalau', 'kalo': 'kalau', 'dgn': 'dengan', 'dg': 'dengan', 'dn': 'dan', 'yg': 'yang',
    'tdk': 'tidak', 'gk': 'tidak', 'ga': 'tidak', 'gak': 'tidak', 'nggak': 'tidak', 'enggak': 'tidak',
    'udh': 'sudah', 'udah': 'sudah', 'blm': 'belum', 'krn': 'karena', 'utk': 'untuk', 'tp': 'tapi',
    'jd': 'jadi', 'bs': 'bisa', 'trs': 'terus', 'dlm': 'dalam', 'dr': 'dari', 'sm': 'sama', 'aj': 'aja',
    'jwb': 'jawab', 'jwbn': 'jawaban', 'jawban': 'jawaban', 'ngitung': 'menghitung',
}
_NORM_RE = re.compile(r'\b(' + '|'.join(sorted(NORMALIZE, key=len, reverse=True)) + r')\b', re.I)
_WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z\-]*")
_MATH_LIST = sorted(MATH_WORDS - WEAK_MATH)

PHONE_RE = re.compile(r'(?<!\d)(?:\+62|62|0)8\d{7,11}(?!\d)')
EMAIL_RE = re.compile(r'\b[\w.+-]+@[\w-]+\.[\w.]+\b')


@dataclass(frozen=True)
class GuardHit:
    kind: str
    reply: str


def mask_private(text: str) -> str:
    """Samarkan nomor HP dan email. Angka soal (pendek) tidak tersentuh."""
    text = PHONE_RE.sub('[nomor disamarkan]', text)
    return EMAIL_RE.sub('[email disamarkan]', text)


def normalize(text: str) -> str:
    """Ganti singkatan umum (brp, gmn, dgn, ...). Hanya untuk teks yang dikirim ke model."""
    if not config.GUARD_ENABLED:
        return text

    def repl(m: re.Match) -> str:
        word = NORMALIZE[m.group(0).lower()]
        return word.capitalize() if m.group(0)[:1].isupper() else word
    text = _NORM_RE.sub(repl, text)
    # Notasi papan ketik -> notasi data latih: 20 x 10 -> 20 × 10, 4*5 -> 4 × 5, cm^3 -> cm³
    text = re.sub(r'(?<=\d)\s*[xX*]\s*(?=\d)', ' × ', text)
    return text.replace('^2', '²').replace('^3', '³')


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text)]


def _is_math_word(word: str) -> bool:
    """Kata matematika, termasuk salah ketik ringan ('prsegi', 'kelpatan', 'pecahn')."""
    if word in MATH_WORDS:
        return word not in WEAK_MATH
    if len(word) >= 5:
        return bool(difflib.get_close_matches(word, _MATH_LIST, n=1, cutoff=0.84))
    return False


# Rumus dengan simbol huruf, mis. "p x l x t", "s x s", "1/2 x a x t", "2 x (p + l)", "pi r^2".
RUMUS_SIMBOL = re.compile(r'^\W*(?:\(?\s*(?:[a-z]{1,2}|\d+(?:[.,/]\d+)?)\s*\)?\s*(?:[x×*:/+\-^]|kali|dikali|tambah|kurang|bagi)\s*)+'
                          r'\(?\s*(?:[a-z]{1,2}|\d+)\s*\)?\s*(?:[²³]|\^\s*[23])?\W*$', re.I)


def math_signal(text: str) -> str:
    """'strong' (operasi/satuan/kata matematika), 'digits' (hanya ada angka), atau 'none'."""
    if RUMUS_SIMBOL.match(text or ''):
        return 'strong'
    if MATH_SYMBOL.search(text) or any(_is_math_word(w) for w in _words(text)):
        return 'strong'
    return 'digits' if re.search(r'\d', text) else 'none'


def _gibberish(text: str) -> bool:
    """Ketikan acak ("asdfgh", "jjjjj") atau hanya tanda baca. Pesan berangka tidak pernah dianggap acak."""
    if re.search(r'\d', text) or RUMUS_SIMBOL.match(text):
        return False
    letters = re.sub(r'[^a-zA-Z]', '', text)
    if not letters:
        return True                                        # hanya tanda baca / emoji
    if len(letters) < 5 or any(_is_math_word(w) for w in _words(text)):
        return False
    vowels = sum(c in 'aiueoAIUEO' for c in letters)
    return vowels / len(letters) < 0.2 or bool(re.search(r'([a-z])\1{3,}|[^aiueo\W\d_]{6,}', text, re.I))


def _reply(kind: str) -> GuardHit:
    return GuardHit(kind.replace('_awal', ''), random.choice(REPLIES[kind]))


def check(text: str, first_turn: bool = True) -> GuardHit | None:
    """GuardHit bila Ara menjawab dengan kalimat tetap; None bila pesan diteruskan ke model."""
    if not config.GUARD_ENABLED:
        return None
    norm = normalize(text)
    signal = math_signal(norm)
    words = set(_words(norm))

    if _gibberish(text):
        return _reply('tidak_jelas_awal' if first_turn else 'tidak_jelas')
    if signal != 'strong':
        if IDENTITY.search(norm):
            return _reply('identity')
        if OTHER_TASK.search(norm):
            return _reply('tugas_lain')
        if OTHER_SUBJECT.search(norm):
            return _reply('pelajaran_lain')
        if words & OFFTOPIC_WORDS:
            return _reply('offtopic')
        if GREETING.match(norm):
            return _reply('sapaan')
        if THANKS.match(norm):
            return _reply('terima_kasih')
    if first_turn:
        if signal == 'none' and FEELING.search(norm):
            return _reply('perasaan')          # curhat tanpa soal: Ara menenangkan, lalu minta soal
        if signal == 'strong' and not re.search(r'\d', norm) and ASKS_VALUE.search(norm) and len(words) <= 8:
            return _reply('kurang_angka')     # "luas segitiga berapa?" tanpa ukuran
        if signal == 'none' and not ASKS_VALUE.search(norm) and len(words) <= 4:
            return _reply('tidak_jelas_awal')  # "yang tadi", "soal nomor" tanpa isi
        if signal == 'none' and len(words) <= 2:
            return _reply('tidak_jelas_awal')  # "berapa", "hitung" saja
        if signal == 'digits' and len(words) <= 3:
            return _reply('tidak_jelas_awal')  # "soal nomor 3", "pak budi beli 3"
    return None
