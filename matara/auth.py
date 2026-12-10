"""Student login using PBKDF2 and HttpOnly session cookies."""
from __future__ import annotations
import hashlib
import hmac
import secrets
import time

from . import db

ITERATIONS = 350_000
EXPIRES_AFTER = 7 * 24 * 60 * 60


def hash_password(password: str) -> str:
    salt=secrets.token_bytes(16)
    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,ITERATIONS)
    return f'pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}'


def password_ok(password: str, saved: str) -> bool:
    try:
        algo,iters,salt,digest=saved.split('$')
        if algo!='pbkdf2_sha256' or not 100_000<=int(iters)<=2_000_000:return False
        trial=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),int(iters))
        return hmac.compare_digest(trial,bytes.fromhex(digest))
    except (ValueError, TypeError):return False


def authenticate(username: str, password: str):
    item=db.one('SELECT * FROM students WHERE username=?',(username.lower(),))
    if not item:  # Small bounded work makes the timing difference less obvious.
        hashlib.pbkdf2_hmac('sha256',password.encode(),b'0'*16,ITERATIONS)
        return None
    return item if password_ok(password,item['password_hash']) else None


def start_login(student_id: int):
    token=secrets.token_urlsafe(36)
    db.issue_login(student_id,token,int(time.time()+EXPIRES_AFTER))
    return token
