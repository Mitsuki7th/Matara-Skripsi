"""SQLite persistence for students, auth sessions, study sessions, and audit logs."""
from __future__ import annotations

import csv
import io
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256

from . import config


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


@contextmanager
def conn():
    config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(config.DATABASE_PATH, timeout=10)
    cx.row_factory = sqlite3.Row
    cx.execute('PRAGMA foreign_keys = ON')
    cx.execute('PRAGMA busy_timeout = 10000')
    try:
        yield cx
        cx.commit()
    except Exception:
        cx.rollback()
        raise
    finally:
        cx.close()


def init_db():
    with conn() as cx:
        cx.execute('PRAGMA journal_mode=WAL')
        cx.executescript('''
        CREATE TABLE IF NOT EXISTS students(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          username TEXT UNIQUE NOT NULL,
          display_name TEXT NOT NULL,
          grade INTEGER NOT NULL CHECK (grade BETWEEN 4 AND 6),
          password_hash TEXT NOT NULL,
          participant_code TEXT UNIQUE NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tokens(
          token_sha256 TEXT PRIMARY KEY,
          student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
          expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions(
          id TEXT PRIMARY KEY,
          student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
          status TEXT NOT NULL CHECK (status IN ('active','ended')),
          started_at TEXT NOT NULL, ended_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_sessions_student ON sessions(student_id, started_at);
        CREATE TABLE IF NOT EXISTS turns(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
          turn_index INTEGER NOT NULL,
          user_message TEXT NOT NULL,
          assistant_response TEXT NOT NULL,
          rhrs_stage TEXT NOT NULL,
          duration_ms INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          UNIQUE(session_id, turn_index)
        );
        CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id,turn_index);
        ''')
        cols = {r[1] for r in cx.execute('PRAGMA table_info(turns)').fetchall()}
        if 'attempts' not in cols:  # migrasi dari v8: jumlah panggilan model per giliran
            cx.execute('ALTER TABLE turns ADD COLUMN attempts INTEGER NOT NULL DEFAULT 1')
        if 'pose' not in cols:      # v10: pose Ara di layar (kosmetik, ditebak dari teks)
            cx.execute("ALTER TABLE turns ADD COLUMN pose TEXT NOT NULL DEFAULT ''")
        if 'flags' not in cols:     # v10: catatan penahan, mis. 'hitung,cadangan'
            cx.execute("ALTER TABLE turns ADD COLUMN flags TEXT NOT NULL DEFAULT ''")


def one(sql: str, args: tuple = ()) -> dict | None:
    with conn() as cx:
        row = cx.execute(sql, args).fetchone()
        return dict(row) if row else None


def many(sql: str, args: tuple = ()) -> list[dict]:
    with conn() as cx:
        return [dict(r) for r in cx.execute(sql, args).fetchall()]


def add_student(username: str, display_name: str, grade: int, password_hash: str):
    # Unique anonymized research code is not linked to username in exports.
    with conn() as cx:
        code = 'MT-' + secrets.token_hex(4).upper()
        cur = cx.execute('INSERT INTO students(username,display_name,grade,password_hash,participant_code,created_at) VALUES(?,?,?,?,?,?)',
                         (username.lower(), display_name, grade, password_hash, code, utcnow()))
        return cur.lastrowid


def issue_login(student_id: int, raw_token: str, expiry: int):
    with conn() as cx:
        cx.execute('DELETE FROM tokens WHERE expires_at < ?', (int(datetime.now(timezone.utc).timestamp()),))
        cx.execute('INSERT INTO tokens(token_sha256,student_id,expires_at) VALUES(?,?,?)',
                   (sha256(raw_token.encode()).hexdigest(), student_id, expiry))


def revoke_login(raw_token: str | None):
    if raw_token:
        with conn() as cx:
            cx.execute('DELETE FROM tokens WHERE token_sha256=?', (sha256(raw_token.encode()).hexdigest(),))


def student_for_token(raw_token: str | None):
    if not raw_token: return None
    return one('''SELECT s.id,s.username,s.display_name,s.grade,s.participant_code
                  FROM tokens t JOIN students s ON s.id=t.student_id
                  WHERE t.token_sha256=? AND t.expires_at>?''',
               (sha256(raw_token.encode()).hexdigest(), int(datetime.now(timezone.utc).timestamp())))


def new_session(sid: str, student_id: int):
    with conn() as cx:
        cx.execute('INSERT INTO sessions(id,student_id,status,started_at) VALUES(?,?,?,?)', (sid, student_id,'active',utcnow()))


def session_for_student(sid: str, student_id: int):
    return one('''SELECT s.id AS session_id, s.student_id, s.status, s.started_at, s.ended_at,
                         st.participant_code, st.grade, st.display_name
                  FROM sessions s JOIN students st ON st.id=s.student_id
                  WHERE s.id=? AND s.student_id=?''',(sid, student_id))


def active_session(student_id: int):
    return one('''SELECT s.id AS session_id,s.status,s.started_at,st.grade,st.participant_code
                  FROM sessions s JOIN students st ON st.id=s.student_id
                  WHERE s.student_id=? AND s.status='active' ORDER BY s.started_at DESC LIMIT 1''', (student_id,))


def end_session(sid: str, student_id: int):
    with conn() as cx:
        cur=cx.execute("UPDATE sessions SET status='ended',ended_at=? WHERE id=? AND student_id=? AND status='active'",
                       (utcnow(),sid,student_id))
        return cur.rowcount>0


def turns(sid: str, limit: int | None = None):
    if limit is None:
        return many('SELECT * FROM turns WHERE session_id=? ORDER BY turn_index', (sid,))
    result = many('SELECT * FROM turns WHERE session_id=? ORDER BY turn_index DESC LIMIT ?', (sid, limit))
    return list(reversed(result))


def save_turn(sid: str, user_text: str, assistant_text: str, duration_ms: int, attempts: int = 1,
              pose: str = '', flags: str = ''):
    # Lock in app prevents two requests for one session from racing.
    # rhrs_stage tetap ada untuk database lama; model Ara tidak menghasilkan label, jadi diisi ''.
    with conn() as cx:
        next_idx = cx.execute('SELECT COALESCE(MAX(turn_index),0)+1 FROM turns WHERE session_id=?',(sid,)).fetchone()[0]
        cx.execute('INSERT INTO turns(session_id,turn_index,user_message,assistant_response,rhrs_stage,duration_ms,created_at,attempts,pose,flags) VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (sid,next_idx,user_text,assistant_text,'',duration_ms,utcnow(),attempts,pose,flags))
        return next_idx


def student_sessions(student_id: int, limit: int = 30):
    """Riwayat belajar milik satu siswa: judul = pesan pertama (soal)."""
    return many('''SELECT s.id AS session_id, s.status, s.started_at, s.ended_at,
                          (SELECT user_message FROM turns WHERE session_id=s.id ORDER BY turn_index LIMIT 1) AS title,
                          (SELECT pose FROM turns WHERE session_id=s.id ORDER BY turn_index DESC LIMIT 1) AS last_pose,
                          (SELECT COUNT(*) FROM turns WHERE session_id=s.id) AS turn_count
                   FROM sessions s WHERE s.student_id=?
                   ORDER BY s.started_at DESC LIMIT ?''', (student_id, limit))


def recent_user_messages(student_id: int, limit: int = 50):
    """Pesan siswa terakhir (terbaru di akhir) untuk fitur panah atas/bawah."""
    rows = many('''SELECT t.user_message FROM turns t JOIN sessions s ON s.id=t.session_id
                   WHERE s.student_id=? ORDER BY t.created_at DESC, t.id DESC LIMIT ?''', (student_id, limit))
    return [r['user_message'] for r in reversed(rows)]


def stats():
    with conn() as cx:
        p=cx.execute('SELECT count(*) FROM students').fetchone()[0]
        s=cx.execute('SELECT count(*) FROM sessions').fetchone()[0]
        t=cx.execute('SELECT count(*) FROM turns').fetchone()[0]
        grades = cx.execute('''SELECT st.grade,COUNT(DISTINCT st.id) participants,
                        COUNT(DISTINCT s.id) sessions,COUNT(t.id) turns FROM students st
                        LEFT JOIN sessions s ON s.student_id=st.id
                        LEFT JOIN turns t ON t.session_id=s.id
                        GROUP BY st.grade ORDER BY st.grade''').fetchall()
        flag_rows = cx.execute("SELECT flags FROM turns WHERE flags<>''").fetchall()
        avg_ms = cx.execute('SELECT AVG(duration_ms) FROM turns').fetchone()[0]
        retried = cx.execute('SELECT COUNT(*) FROM turns WHERE attempts>1').fetchone()[0]
    by_flag: dict[str, int] = {}
    for r in flag_rows:
        for f in r['flags'].split(','):
            by_flag[f] = by_flag.get(f, 0) + 1
    return {'participants':p, 'sessions':s, 'turns':t, 'by_grade':[dict(g) for g in grades],
            'by_flag':by_flag, 'turns_flagged':len(flag_rows),
            'avg_response_ms':int(avg_ms) if avg_ms else 0, 'turns_retried':retried}


def admin_sessions(grade=None, status=None, search='', page=1, page_size=15):
    cond=['1=1']; params=[]
    if grade is not None:cond.append('st.grade=?');params.append(grade)
    if status:cond.append('s.status=?');params.append(status)
    if search:cond.append('st.participant_code LIKE ?');params.append('%'+search+'%')
    where=' AND '.join(cond)
    with conn() as cx:
        total=cx.execute('SELECT count(*) FROM sessions s JOIN students st ON st.id=s.student_id WHERE '+where,params).fetchone()[0]
        rows=cx.execute(f'''SELECT s.id session_id,st.participant_code,st.grade,s.status,s.started_at,s.ended_at,
                   COUNT(t.id) turn_count
                   FROM sessions s JOIN students st ON st.id=s.student_id
                   LEFT JOIN turns t ON t.session_id=s.id
                   WHERE {where}
                   GROUP BY s.id ORDER BY s.started_at DESC LIMIT ? OFFSET ?''', (*params,page_size,(page-1)*page_size)).fetchall()
    return {'items':[dict(r) for r in rows], 'total':total,'page':page,'pages':max(1,(total+page_size-1)//page_size)}


def admin_session_detail(sid: str):
    s=one('''SELECT s.id session_id,st.participant_code,st.grade,s.status,s.started_at,s.ended_at
              FROM sessions s JOIN students st ON st.id=s.student_id WHERE s.id=?''',(sid,))
    return {'session':s,'turns':turns(sid)} if s else None


def export_csv():
    rows=many('''SELECT s.id session_id, st.participant_code,st.grade,s.status,s.started_at,
                        t.turn_index,t.user_message,t.assistant_response,t.pose,t.flags,t.duration_ms,t.attempts,t.created_at
                 FROM sessions s JOIN students st ON st.id=s.student_id
                 LEFT JOIN turns t ON t.session_id=s.id ORDER BY s.started_at,t.turn_index''')
    stream=io.StringIO(); cols=['session_id','participant_code','grade','status','started_at','turn_index','user_message','assistant_response','pose','flags','duration_ms','attempts','created_at']
    writer=csv.DictWriter(stream, fieldnames=cols); writer.writeheader()
    for row in rows:
        for key in ('user_message','assistant_response'):
            if isinstance(row.get(key),str) and row[key][:1] in ('=','+','-','@'):
                row[key]="'"+row[key]  # mitigate spreadsheet formula injection
        writer.writerow(row)
    return stream.getvalue()
