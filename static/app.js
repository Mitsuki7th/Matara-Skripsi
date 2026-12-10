'use strict';
/* MATARA 10 — antarmuka siswa. Semua balasan Ara berasal dari model; UI hanya menampilkan. */
const $ = (id) => document.getElementById(id);
const STORE_KEY = 'matara-session-id-v9';
const PREF_KEY = 'matara-display-v9';
const state = {register:false,hasHistory:true,student:null,sessionId:null,connected:false,busy:false,connecting:false,stage:null,
  readonly:false,liveChat:false,fontIndex:1,sent:[],histIndex:0,draft:''};
const stageNames = {review:'Review',heuristic:'Heuristic',rectify:'Rectify',summarize:'Summarize'};
const stageDescriptions = {review:'Memahami soal dan informasi',heuristic:'Mencari ide untuk mencoba',rectify:'Memeriksa langkah dan ide',summarize:'Merangkum cara yang dipelajari'};
const FONT_STEPS = [0.9,1,1.15,1.3,1.5,1.75];
const show = (id,yes=true) => $(id).classList.toggle('hidden',!yes);
function errorIn(id,message=''){$(id).textContent=message;show(id,Boolean(message));}

/* ---------- jendela bantuan ---------- */
let helpReturnFocus=null;
function openHelp(){helpReturnFocus=document.activeElement;show('helpModal',true);$('helpClose').focus();}
function closeHelp(){show('helpModal',false);if(helpReturnFocus&&helpReturnFocus.focus)helpReturnFocus.focus();helpReturnFocus=null;}
// Pengguna baru = belum pernah punya sesi berisi percakapan dan belum pernah melihat panduan otomatis.
const HELP_SEEN_KEY='matara-help-seen-v10';
function helpSeenList(){try{return JSON.parse(localStorage.getItem(HELP_SEEN_KEY)||'[]')||[];}catch{return [];}}
function isNewUser(){
  if(!state.student||state.hasHistory)return false;
  const who=String(state.student.username||state.student.id||state.student.name||'');
  const seen=helpSeenList();if(seen.includes(who))return false;
  try{localStorage.setItem(HELP_SEEN_KEY,JSON.stringify([...seen,who].slice(-200)));}catch{}
  return true;
}
$('helpBtn').onclick=openHelp;$('helpClose').onclick=closeHelp;$('helpOk').onclick=closeHelp;
$('helpModal').addEventListener('click',e=>{if(e.target===$('helpModal'))closeHelp();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('helpModal').classList.contains('hidden')){e.preventDefault();closeHelp();return;}
  if(e.key==='Tab'&&!$('helpModal').classList.contains('hidden')){   // fokus tetap di dalam jendela
    const f=[...$('helpModal').querySelectorAll('button')];const first=f[0],last=f[f.length-1];
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
  }
});

/* ---------- pose Ara di setiap balasan (chibi). Pose dikirim backend, ditebak dari teks balasan. ---------- */
const POSE_FILES={wave:'01_login_menyapa',think:'02_memikirkan_jawaban',wrong:'03_jawaban_salah_menyemangati',
  celebrate:'04_jawaban_benar_merayakan',explain:'05_menjelaskan_bertahap',idle:'06_menunggu_mendengarkan',
  hint:'07_memberikan_petunjuk',close:'08_penutupan_sesi'};
const STAGE_POSE={review:'explain',heuristic:'hint',rectify:'wrong',summarize:'celebrate'};   // riwayat database lama
const poseOf=(t)=>t.pose||STAGE_POSE[String(t.rhrs_stage||'').toLowerCase()]||'idle';
const poseSrc=(name)=>`/static/assets/companion/${POSE_FILES[name]}.webp`;
for(const name of Object.keys(POSE_FILES)){const pre=new Image();pre.src=poseSrc(name);}   // siap sebelum dipakai

/* ---------- penyimpanan preferensi (aman bila localStorage diblokir) ---------- */
function loadPrefs(){try{return JSON.parse(localStorage.getItem(PREF_KEY)||'{}')||{};}catch{return {};}}
function savePrefs(){try{localStorage.setItem(PREF_KEY,JSON.stringify({font:state.fontIndex}));}catch{}}
function sessionGet(){try{return sessionStorage.getItem(STORE_KEY);}catch{return null;}}
function sessionSet(v){try{v?sessionStorage.setItem(STORE_KEY,v):sessionStorage.removeItem(STORE_KEY);}catch{}}

/* ---------- ukuran tulisan & mode proyektor otomatis (aktif hanya saat sesi belajar) ---------- */
function applyDisplay(){
  // Di sesi belajar aktif, tampilan proyektor (tulisan besar, sidebar disembunyikan) langsung dipakai.
  // Ini tidak mengubah preferensi yang disimpan; saat keluar, preferensi pengguna kembali berlaku.
  const proj=state.liveChat;
  const idx=state.liveChat?Math.max(state.fontIndex,3):state.fontIndex;
  const scale=FONT_STEPS[idx];
  document.documentElement.style.setProperty('--font-scale',String(scale));
  $('fontLabel').textContent=Math.round(scale*100)+'%';
  $('fontDown').disabled=state.fontIndex<=0;$('fontUp').disabled=state.fontIndex>=FONT_STEPS.length-1;
  document.body.classList.toggle('projector',proj);
  show('connectButtons',state.liveChat);   // Konek/Diskonek hanya muncul di ruang chat bersama Ara
  savePrefs();
}
$('fontDown').onclick=()=>{state.fontIndex=Math.max(0,state.fontIndex-1);applyDisplay();};
$('fontUp').onclick=()=>{state.fontIndex=Math.min(FONT_STEPS.length-1,state.fontIndex+1);applyDisplay();};
document.addEventListener('keydown',e=>{
  if(!(e.ctrlKey||e.metaKey)||e.altKey)return;
  if(e.key==='='||e.key==='+'){e.preventDefault();$('fontUp').click();}
  else if(e.key==='-'){e.preventDefault();$('fontDown').click();}
});

/* ---------- API ---------- */
async function api(url,{method='GET',body,headers={}}={}){
  const init={method,credentials:'same-origin',cache:'no-store',headers:{...headers}};
  if(body!==undefined){init.headers['Content-Type']='application/json';init.body=JSON.stringify(body);}
  const res=await fetch(url,init);const data=await res.json().catch(()=>({}));
  if(!res.ok){let msg=data.detail;if(Array.isArray(msg))msg=msg.map(x=>x.msg).join('; ');throw new Error(typeof msg==='string'?msg:`Permintaan gagal (${res.status})`);}
  return data;
}
function view(which){for(const id of ['authView','homeView','chatView'])show(id,id===which);}

/* ---------- akun ---------- */
function mode(register){
  state.register=register;show('registerFields',register);
  $('loginTab').classList.toggle('active',!register);$('registerTab').classList.toggle('active',register);
  $('displayName').required=register;$('grade').required=register;
  $('password').autocomplete=register?'new-password':'current-password';
  $('authSubmit').textContent=register?'Buat akun dan mulai belajar →':'Masuk dan mulai belajar →';errorIn('authError');
}
$('loginTab').onclick=()=>mode(false);
$('registerTab').onclick=()=>mode(true);
function clearErrors(){errorIn('authError');errorIn('homeError');errorIn('chatError');}
function showHome(){
  clearErrors();view('homeView');state.readonly=false;state.liveChat=false;applyDisplay();checkConnection();
  $('studentGreeting').textContent=state.student.name;
  $('profileTag').textContent='Kelas '+state.student.grade+' SD';
  loadHistory();
}
function showAuth(){state.student=null;state.hasHistory=true;state.sessionId=null;state.sent=[];sessionSet(null);state.liveChat=false;applyDisplay();view('authView');}
$('authForm').addEventListener('submit',async e=>{
  e.preventDefault();errorIn('authError');const button=$('authSubmit');button.disabled=true;
  try{
    const body={username:$('username').value.trim(),password:$('password').value};
    if(state.register){body.name=$('displayName').value.trim();body.grade=Number($('grade').value);}
    await api('/api/auth/'+(state.register?'register':'login'),{method:'POST',body});
    $('password').value='';await loadProfile();checkConnection();
  }catch(e){errorIn('authError',e.message);}finally{button.disabled=false;}
});
$('logoutBtn').onclick=async()=>{
  try{await api('/api/auth/logout',{method:'POST'});showAuth();checkConnection();}catch(e){errorIn('homeError',e.message);}
};

/* ---------- status Ollama: mati / tidak ada model / memuat / siap ---------- */
let pollTimer=null;
function setConn(dot,title,sub,loading=false){
  $('connectionDot').className='connection-dot '+dot;
  $('connectionTitle').textContent=title;$('connectionSub').textContent=sub;show('readyMeter',loading);
}
async function checkConnection(){
  clearTimeout(pollTimer);let next=15000;
  try{
    const d=await api('/api/health');state.connected=Boolean(d.model_connected);
    const model=d.configured_model||'matara:latest';const warm=d.warmup||{};
    if(!d.ok)setConn('offline','Ollama belum aktif','Jalankan: sudo systemctl start ollama');
    else if(!d.model_found)setConn('offline','Model belum ditemukan',model+' tidak ada di ollama list');
    else if(!state.connected)setConn('offline','Belum terhubung',state.liveChat?'Tekan Konek · '+model:'Konek di ruang belajar · '+model);
    else if(d.model_ready){
      const gpu=typeof d.gpu_percent==='number'?` · GPU ${d.gpu_percent}%`:'';
      setConn('online','Model siap ✓',model+gpu);
    }else if(warm.state==='loading'){
      const sec=warm.started?Math.max(0,Math.round(Date.now()/1000-warm.started)):0;
      setConn('loading','Model tidak siap','Sedang dimuat… '+sec+' dtk (bisa 1–3 menit)',true);next=2000;
    }else if(warm.state==='error')setConn('offline','Gagal memuat model',warm.error||'Periksa terminal Ollama');
    else setConn('loading','Model tidak siap','Akan disiapkan saat pesan pertama');
  }catch{
    state.connected=false;setConn('offline','Backend tidak tersedia','Periksa terminal ./run.sh');
  }
  $('connectBtn').disabled=state.connected||state.connecting;
  $('disconnectBtn').disabled=!state.connected||state.connecting;
  pollTimer=setTimeout(checkConnection,next);
}
async function changeConnection(which){
  if(state.connecting)return;state.connecting=true;
  $('connectBtn').disabled=true;$('disconnectBtn').disabled=true;
  $('connectionTitle').textContent=which==='connect'?'Menghubungkan…':'Memutus koneksi…';
  try{await api('/api/model/'+which,{method:'POST'});errorIn('chatError');errorIn('homeError');}
  catch(e){if(state.sessionId)errorIn('chatError',e.message);else if(state.student)errorIn('homeError',e.message);else errorIn('authError',e.message);}
  finally{state.connecting=false;checkConnection();}
}
$('connectBtn').onclick=()=>changeConnection('connect');
$('disconnectBtn').onclick=()=>changeConnection('disconnect');

/* ---------- tampilan percakapan ---------- */
function updateStage(stage){
  state.stage=stage;const normalized=typeof stage==='string'?stage.toLowerCase():null;
  const sn=$('stageName'),sc=$('stageCaption');
  if(sn)sn.textContent=stageNames[normalized]||'Belum dimulai';
  if(sc)sc.textContent=stageDescriptions[normalized]||'Ayo tulis soalnya dahulu.';
  document.querySelectorAll('.stage-pills [data-stage]').forEach(el=>el.classList.toggle('active',el.dataset.stage===normalized));
  show('summaryNote',normalized==='celebrate'&&!state.readonly);
}
function addMessage(who,content,stage=null,{pose=null}={}){
  const log=$('chatMessages');const wrapper=document.createElement('article');wrapper.className='bubble-row '+(who==='assistant'?'bot':'student');
  if(who==='assistant'){
    const img=document.createElement('img');
    if(state.readonly){                       // riwayat yang sudah selesai: avatar kecil saja
      img.className='message-avatar';img.src='/static/assets/matara-head.webp';img.alt='Ara';
    }else{                                    // sesi aktif: pose chibi; balasan terbaru paling besar
      // balasan sebelumnya berubah menjadi avatar lingkaran kecil (riwayat); hanya balasan terbaru yang berpose
      log.querySelectorAll('.message-pose').forEach(n=>{n.className='message-avatar';n.src='/static/assets/matara-head.webp';n.alt='Ara';});
      img.className='message-pose latest';img.alt='';
      img.src=poseSrc(pose||stage||'idle');
    }
    wrapper.appendChild(img);
  }
  const side=document.createElement('div');side.className='message-side';
  const by=document.createElement('div');by.className='message-by';by.textContent=who==='assistant'?'Ara':'Kamu';
  const bubble=document.createElement('div');bubble.className='message-bubble'+(who==='assistant'?' fresh':'');bubble.textContent=content;
  side.append(by,bubble);wrapper.appendChild(side);log.appendChild(wrapper);log.scrollTop=log.scrollHeight;
}
function initChat(grade,{readonly=false}={}){
  state.readonly=readonly;state.liveChat=!readonly;applyDisplay();view('chatView');checkConnection();
  $('studentLabel').textContent=readonly?`Kelas ${grade} SD · Rekaman sesi`:`Kelas ${grade} SD · Satu soal setiap sesi`;
  $('chatMessages').replaceChildren();updateStage(null);errorIn('chatError');
  show('liveBar',!readonly);show('readonlyBar',readonly);show('backBtn',readonly);show('finishBtn',!readonly);
  show('quickPrompts',!readonly);
  if(!readonly){
    addMessage('assistant','Hai! 🌟 Aku Ara. Ceritakan satu soal matematika yang sedang kamu pelajari, ya. Kita cari caranya bersama!',null,{pose:'wave'});
    $('chatInput').value='';state.histIndex=state.sent.length;state.draft='';$('chatInput').focus();
    if(isNewUser())openHelp();   // pengguna baru: tampilkan panduan sebelum mulai chat
  }
}
function renderTurns(turns){
  if(!turns.length)return;show('quickPrompts',false);
  if(!state.readonly)closeHelp();   // sesi lanjutan yang sudah berisi percakapan tidak perlu panduan otomatis
  for(const t of turns){addMessage('user',t.user_message);addMessage('assistant',t.assistant_response,poseOf(t));}
}
$('startBtn').onclick=async()=>{
  $('startBtn').disabled=true;errorIn('homeError');
  try{const d=await api('/api/research/session/start',{method:'POST'});state.sessionId=d.session_id;sessionSet(state.sessionId);initChat(state.student.grade);}
  catch(e){errorIn('homeError',e.message);}finally{$('startBtn').disabled=false;}
};
$('backBtn').onclick=()=>showHome();

function setBusy(on){
  state.busy=on;$('chatInput').disabled=on;$('sendBtn').disabled=on;$('finishBtn').disabled=on;show('typing',on);
  $('chatInput').placeholder=on?'Ara sedang menjawab…':'Tulis soal matematika atau jawabanmu di sini...';
}
let queuePoll=null;
function monitorQueue(on){
  if(queuePoll){clearInterval(queuePoll);queuePoll=null;}
  if(on)queuePoll=setInterval(async()=>{
    try{const q=await api('/api/queue');$('queueInfo').textContent=q.waiting>0?`(${q.waiting} menunggu)`:'';}catch{}
  },2500);
  else $('queueInfo').textContent='';
}
function rememberSent(message){
  if(state.sent[state.sent.length-1]!==message)state.sent.push(message);
  if(state.sent.length>100)state.sent=state.sent.slice(-100);
  state.histIndex=state.sent.length;state.draft='';
}
$('chatForm').addEventListener('submit',async e=>{
  e.preventDefault();const message=$('chatInput').value.trim();if(!message||state.busy||!state.sessionId||state.readonly)return;
  errorIn('chatError');if(!state.connected){errorIn('chatError','Tekan tombol Konek di kanan atas agar Ara dapat menjawab.');return;}
  $('chatInput').value='';addMessage('user',message);rememberSent(message);show('quickPrompts',false);setBusy(true);monitorQueue(true);
  try{
    const d=await api('/api/chat',{method:'POST',body:{session_id:state.sessionId,message}});
    addMessage('assistant',d.reply,d.meta?.pose);updateStage(d.meta?.pose);
  }catch(e){
    $('chatMessages').lastElementChild?.remove();   // pesan tidak tersimpan di server
    errorIn('chatError',e.message+' Kamu boleh menekan Kirim lagi setelah koneksi pulih.');$('chatInput').value=message;
  }
  finally{monitorQueue(false);setBusy(false);$('chatInput').focus();checkConnection();}
});

/* ---------- panah atas/bawah: memilih pesan yang pernah dikirim ---------- */
$('chatInput').addEventListener('keydown',e=>{
  const box=e.target;
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('chatForm').requestSubmit();return;}
  if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||box.selectionStart!==box.selectionEnd)return;
  const before=box.value.slice(0,box.selectionStart),after=box.value.slice(box.selectionEnd);
  if(e.key==='ArrowUp'&&!before.includes('\n')&&state.histIndex>0){
    e.preventDefault();
    if(state.histIndex===state.sent.length)state.draft=box.value;
    state.histIndex-=1;box.value=state.sent[state.histIndex];
    box.setSelectionRange(box.value.length,box.value.length);
  }else if(e.key==='ArrowDown'&&!after.includes('\n')&&state.histIndex<state.sent.length){
    e.preventDefault();
    state.histIndex+=1;box.value=state.histIndex===state.sent.length?state.draft:state.sent[state.histIndex];
    box.setSelectionRange(box.value.length,box.value.length);
  }
});
$('quickPrompts').querySelectorAll('button').forEach(button=>button.onclick=()=>{$('chatInput').value=button.dataset.prompt;$('chatInput').focus();});
$('finishBtn').onclick=async()=>{
  if(state.busy||!state.sessionId)return;
  if(!confirm('Selesaikan sesi belajar ini dan simpan percakapannya?'))return;
  $('finishBtn').disabled=true;errorIn('chatError');
  try{await api('/api/research/session/end',{method:'POST',body:{session_id:state.sessionId}});
    sessionSet(null);state.sessionId=null;
    addMessage('assistant','Terima kasih sudah belajar bersama Ara! Sampai jumpa di soal berikutnya.','close',{pose:'close'});
    setTimeout(showHome,2600);
  }catch(e){errorIn('chatError',e.message);}finally{$('finishBtn').disabled=false;}
};

/* ---------- riwayat belajar ---------- */
function fmtDate(t){try{return new Date(t).toLocaleString('id-ID',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});}catch{return t||'';}}
async function loadHistory(){
  const list=$('historyList');
  try{
    const d=await api('/api/research/sessions');list.replaceChildren();
    state.hasHistory=d.items.some(s=>s.turn_count>0);
    const items=d.items.filter(s=>s.turn_count>0||s.status==='active');
    if(!items.length){const p=document.createElement('p');p.className='history-empty';p.textContent='Belum ada riwayat. Yuk mulai soal pertamamu!';list.appendChild(p);return;}
    for(const s of items){
      const b=document.createElement('button');b.type='button';b.className='history-item';
      const main=document.createElement('span');main.className='h-main';
      const title=document.createElement('span');title.className='h-title';title.textContent=s.title||'(soal belum ditulis)';
      const meta=document.createElement('span');meta.className='h-meta';
      meta.textContent=`${fmtDate(s.started_at)} · ${s.turn_count} giliran`+'';
      main.append(title,meta);
      const tag=document.createElement('span');
      const active=s.status==='active';
      tag.className='h-tag'+(active?' active':s.last_pose==='celebrate'?' summarize':'');
      tag.textContent=active?'Lanjutkan ▶':s.last_pose==='celebrate'?'Selesai ⭐':'Selesai';
      b.append(main,tag);b.onclick=()=>openSession(s.session_id,active);list.appendChild(b);
    }
  }catch(e){list.replaceChildren();const p=document.createElement('p');p.className='history-empty';p.textContent='Riwayat belum bisa dimuat: '+e.message;list.appendChild(p);}
}
$('refreshHistory').onclick=loadHistory;
async function openSession(sid,live){
  errorIn('homeError');
  try{
    const d=await api('/api/research/session/'+encodeURIComponent(sid)+'/history');
    const readonly=!(live&&d.status==='active');
    if(!readonly){state.sessionId=sid;sessionSet(sid);}
    initChat(d.grade,{readonly});renderTurns(d.turns);updateStage(d.last_pose);
  }catch(e){errorIn('homeError',e.message);}
}
async function restoreIfAny(){
  let sid=sessionGet();
  if(!sid){try{const d=await api('/api/research/session/active');sid=d.session?.session_id||null;}catch{}}
  if(!sid)return;
  try{
    const d=await api('/api/research/session/'+encodeURIComponent(sid)+'/history');
    if(d.status!=='active')throw Error('Sesi tidak aktif');
    state.sessionId=sid;sessionSet(sid);initChat(d.grade);renderTurns(d.turns);updateStage(d.last_pose);
  }catch{sessionSet(null);state.sessionId=null;}
}
async function loadProfile(){
  try{
    state.student=await api('/api/auth/me');
    try{state.sent=(await api('/api/me/recent-messages')).items||[];}catch{state.sent=[];}
    state.histIndex=state.sent.length;showHome();await restoreIfAny();
  }catch{showAuth();}
}

const prefs=loadPrefs();
if(Number.isInteger(prefs.font)&&prefs.font>=0&&prefs.font<FONT_STEPS.length)state.fontIndex=prefs.font;
applyDisplay();mode(false);loadProfile();checkConnection();
