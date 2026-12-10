"""MATARA 10 — FastAPI + Ollama. Ara (model hasil SFT) menulis semua balasan; backend hanya menahan."""
from __future__ import annotations

import asyncio
import secrets
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from matara import auth, config, db, guard, ollama, tutor
from matara.schemas import ChatBody, LoginBody, RegisterBody, SessionBody

VERSION = '10.0.0-ara'
ROOT = Path(__file__).resolve().parent
_session_locks: dict[str, asyncio.Lock] = {}
_background: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title='MATARA — Socratic Math Tutor', version=VERSION,lifespan=lifespan)
app.mount('/static', StaticFiles(directory=ROOT/'static'), name='static')


@app.middleware('http')
async def no_cache_private(request: Request, call_next):
    # Same-origin and strict cookies protect the local UI against cross-site requests.
    if request.method in ('POST','PUT','PATCH','DELETE'):
        origin=request.headers.get('origin')
        if origin:
            from urllib.parse import urlsplit
            parsed=urlsplit(origin)
            if parsed.netloc.lower()!=request.headers.get('host','').lower():
                return PlainTextResponse('Origin tidak diizinkan.',status_code=403)
    response=await call_next(request)
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control']='no-store'
    return response


def current_student(request: Request):
    student=db.student_for_token(request.cookies.get('matara_session'))
    if not student:raise HTTPException(401,'Silakan masuk dahulu.')
    return student


def own_session(sid: str, student: dict):
    item=db.session_for_student(sid,student['id'])
    if not item:raise HTTPException(404,'Sesi tidak ditemukan atau bukan milik akun ini.')
    return item


def set_cookie(response: Response,key: str,value: str, max_age=604800):
    response.set_cookie(key,value,httponly=True,samesite='strict',secure=config.COOKIE_SECURE,max_age=max_age,path='/')


@app.get('/')
async def index(request: Request):
    params=[(k,v) for k,v in request.query_params.multi_items() if not k.lower().startswith('utm_')]
    if len(params)!=len(request.query_params.multi_items()):
        return RedirectResponse('/'+(('?'+urlencode(params)) if params else ''),status_code=302)
    return FileResponse(ROOT/'static'/'index.html')


@app.get('/admin')
async def admin_page():
    return FileResponse(ROOT/'static'/'admin.html')


@app.post('/api/auth/register')
async def register(req: RegisterBody, response: Response):
    try:
        uid=db.add_student(req.username, req.name, req.grade, auth.hash_password(req.password))
    except sqlite3.IntegrityError:
        raise HTTPException(409,'Nama pengguna sudah digunakan.')
    set_cookie(response,'matara_session',auth.start_login(uid))
    return {'ok':True}


@app.post('/api/auth/login')
async def login(req: LoginBody,response:Response):
    student=auth.authenticate(req.username,req.password)
    if not student:raise HTTPException(401,'Nama pengguna atau kata sandi salah.')
    set_cookie(response,'matara_session',auth.start_login(student['id']))
    return {'ok':True}


@app.post('/api/auth/logout')
async def logout(request:Request,response:Response):
    db.revoke_login(request.cookies.get('matara_session'))
    response.delete_cookie('matara_session',path='/')
    response.delete_cookie('model_connected',path='/')
    return {'ok':True}


@app.get('/api/auth/me')
async def me(student:dict=Depends(current_student)):
    return {'name':student['display_name'],'username':student['username'], 'grade':student['grade'],
            'participant_code':student['participant_code']}


@app.get('/api/health')
async def health(request:Request):
    s=await ollama.status()
    requested=request.cookies.get('model_connected')=='1'
    connected=bool(requested and s['ok'] and s['model_found'])
    return {**s,'backend_ok':True,'backend_version':VERSION,'model_requested':requested,
            'model_connected':connected,'model_ready':bool(connected and s.get('model_loaded')),
            'profile_required':True,
            'sampling':{'temperature':config.OLLAMA_TEMPERATURE,'top_p':config.OLLAMA_TOP_P,
                        'top_k':config.OLLAMA_TOP_K}}


@app.get('/api/queue')
async def queue():
    return await ollama.queue_status()


@app.post('/api/model/connect')
async def model_connect(response:Response):
    s=await ollama.status()
    if not s['ok']:
        raise HTTPException(503,'Ollama tidak bisa dihubungi. Jalankan `sudo systemctl start ollama`.')
    if not s['model_found']:
        raise HTTPException(503,f'Model {config.OLLAMA_MODEL} belum tersedia. Periksa `ollama list` dan .env.')
    set_cookie(response,'model_connected','1')
    if not s.get('model_loaded'):
        # Muat model di latar belakang; UI menampilkan "Memuat model..." lalu "Siap".
        task=asyncio.create_task(ollama.warmup())
        _background.add(task);task.add_done_callback(_background.discard)
    return {'ok':True,'model_connected':True,'model':config.OLLAMA_MODEL,'model_loaded':bool(s.get('model_loaded'))}


@app.post('/api/model/disconnect')
async def model_disconnect(response:Response):
    response.delete_cookie('model_connected',path='/')
    return {'ok':True,'model_connected':False}


@app.post('/api/research/session/start')
async def session_start(student:dict=Depends(current_student)):
    sid=str(uuid.uuid4())
    db.new_session(sid,student['id'])
    return {'ok':True,'session_id':sid,'participant':{'participant_code':student['participant_code'],'grade':student['grade']}}


@app.get('/api/research/sessions')
async def my_sessions(student:dict=Depends(current_student)):
    """Riwayat belajar siswa yang sedang masuk (untuk fitur histori)."""
    return {'items':db.student_sessions(student['id'])}


@app.get('/api/me/recent-messages')
async def recent_messages(student:dict=Depends(current_student)):
    """Pesan yang pernah dikirim siswa, untuk tombol panah atas/bawah di kotak ketik."""
    return {'items':db.recent_user_messages(student['id'])}


@app.get('/api/research/session/active')
async def session_active(student:dict=Depends(current_student)):
    s=db.active_session(student['id'])
    return {'active':s is not None,'session':s}


@app.post('/api/research/session/end')
async def session_end(req:SessionBody,student:dict=Depends(current_student)):
    own_session(req.session_id,student)
    lock=_session_locks.setdefault(req.session_id,asyncio.Lock())
    async with lock:
        if not db.end_session(req.session_id,student['id']):
            raise HTTPException(409,'Sesi sudah selesai.')
    _session_locks.pop(req.session_id,None)
    return {'ok':True,'session_id':req.session_id}


def session_state(sid: str):
    saved=db.turns(sid)
    pose=saved[-1]['pose'] if saved else None
    return {'session_id':sid,'turn_count':len(saved),'last_pose':pose,
            # 'celebrate' hanya tebakan tampilan dari teks Ara, bukan penilaian benar/salah.
            'problem_status':'maybe_done' if pose=='celebrate' else 'in_progress'}


@app.get('/api/session/{session_id}')
async def session_info(session_id:str,student:dict=Depends(current_student)):
    own_session(session_id,student)
    return session_state(session_id)


@app.get('/api/research/session/{session_id}/history')
async def session_history(session_id:str,student:dict=Depends(current_student)):
    s=own_session(session_id,student)
    return {**session_state(session_id),'grade':s['grade'],'participant_code':s['participant_code'],
            'status':s['status'],'turns':db.turns(session_id)}


@app.post('/api/reset')
async def reset(_req:SessionBody,student:dict=Depends(current_student)):
    raise HTTPException(409,'Akhiri sesi sekarang dan mulai sesi baru untuk soal berikutnya.')


@app.post('/api/chat')
async def chat(req:ChatBody,request:Request,student:dict=Depends(current_student)):
    if request.cookies.get('model_connected')!='1':
        raise HTTPException(409,'Tekan Konek untuk menghubungkan model Ollama.')
    if not req.message.strip():raise HTTPException(422,'Pesan kosong.')
    s=own_session(req.session_id,student)
    if s['status']!='active':raise HTTPException(409,'Sesi sudah selesai. Mulai sesi baru.')
    lock=_session_locks.setdefault(req.session_id,asyncio.Lock())
    async with lock:
        s=own_session(req.session_id,student)
        if s['status']!='active':raise HTTPException(409,'Sesi sudah selesai.')
        started=time.perf_counter()
        history=db.turns(req.session_id)  # tutor.select_history menjaga soal pertama tetap ikut
        text=guard.mask_private(req.message.strip())
        hit=guard.check(text,first_turn=not history)
        if hit:   # penahan input: Ara menjawab dengan kalimat tetap, model tidak dipanggil
            pose='celebrate' if hit.kind=='terima_kasih' else 'wave' if hit.kind in ('sapaan','identity') else 'explain'
            result={'content':hit.reply,'pose':pose,'attempts':0,'flags':['input_'+hit.kind]}
        else:
            try:
                result=await tutor.respond(history,text,ollama.chat,ollama.extract)
            except ollama.OllamaUnavailable as e:
                raise HTTPException(503,str(e)) from e
            except tutor.InvalidModelResponse as e:
                raise HTTPException(502,'Ara belum berhasil menyusun jawaban. Pesanmu belum tersimpan; tekan Kirim lagi, ya.') from e
        elapsed=int((time.perf_counter()-started)*1000)
        turn_index=db.save_turn(req.session_id,text,result['content'],elapsed,result['attempts'],
                                result['pose'],','.join(result['flags']))
        meta={'pose':result['pose'],'flags':result['flags'],'attempts':result['attempts'],
              'student_answer_status':'not_verified','response_time_ms':elapsed,'turn_index':turn_index,
              'model':config.OLLAMA_MODEL}
        return {'session_id':req.session_id,'reply':result['content'],'meta':meta}


def require_admin(token:str|None):
    if len(config.ADMIN_TOKEN)<24:
        raise HTTPException(503,'ADMIN_TOKEN belum disetel dengan aman pada .env.')
    if not token or not secrets.compare_digest(token,config.ADMIN_TOKEN):
        raise HTTPException(401,'Token admin tidak valid.')


@app.get('/api/admin/summary')
async def admin_summary(x_admin_token:str|None=Header(default=None)):
    require_admin(x_admin_token)
    return db.stats()


@app.get('/api/admin/sessions')
async def admin_sessions(grade:int|None=Query(default=None,ge=4,le=6),
                         status:str|None=Query(default=None,pattern=r'^(active|ended)$'),
                         search:str=Query(default='',max_length=40),
                         page:int=Query(default=1,ge=1),
                         page_size:int=Query(default=15,ge=1,le=50),
                         x_admin_token:str|None=Header(default=None)):
    require_admin(x_admin_token)
    return db.admin_sessions(grade,status,search,page,page_size)


@app.get('/api/admin/sessions/{session_id}')
async def admin_detail(session_id:str,x_admin_token:str|None=Header(default=None)):
    require_admin(x_admin_token)
    result=db.admin_session_detail(session_id)
    if not result:raise HTTPException(404,'Sesi tidak ditemukan.')
    return result


@app.get('/api/admin/export.csv')
async def admin_export(x_admin_token:str|None=Header(default=None)):
    require_admin(x_admin_token)
    return PlainTextResponse(db.export_csv(),media_type='text/csv; charset=utf-8',
                             headers={'Content-Disposition':'attachment; filename="matara_research_logs.csv"'})
