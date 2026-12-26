let token='';
let authExpired=false;
let expiresAt=0;
let sessionTicker=null;
let sessionCleanup=()=>{};
try{
  token=sessionStorage.getItem('t')||'';
  expiresAt=Number(sessionStorage.getItem('exp')||0);
}catch{}
let who=null;
const el=id=>document.getElementById(id);
function stopSessionTicker(){
  if(sessionTicker!==null){clearInterval(sessionTicker);sessionTicker=null}
}
function keep(t,w,expiresIn=0){
  if(!t&&token&&!authExpired){try{sessionCleanup()}catch(_){}}
  token=t;who=w;authExpired=!t;
  expiresAt=t?Date.now()+Math.max(0,Number(expiresIn)||0)*1000:0;
  try{
    if(t){sessionStorage.setItem('t',t);sessionStorage.setItem('w',JSON.stringify(w));sessionStorage.setItem('exp',String(expiresAt))}
    else{sessionStorage.removeItem('t');sessionStorage.removeItem('w');sessionStorage.removeItem('exp')}
  }catch{}
  if(!t){stopSessionTicker();stopNotificationPolling();}
}
function registerSessionCleanup(fn){sessionCleanup=typeof fn==='function'?fn:()=>{}}
function expireSession(message='Your session has expired. Please sign in again.'){
  if(authExpired)return;
  authExpired=true;
  stopSessionTicker();
  try{sessionCleanup()}catch(_){}
  keep('',null);
  again(message);
}
function updateSessionClock(){
  if(!token||!expiresAt)return;
  const remaining=Math.max(0,Math.ceil((expiresAt-Date.now())/1000));
  const clock=el('session-countdown');
  if(clock){
    const mins=Math.floor(remaining/60),secs=remaining%60;
    clock.textContent=remaining<=120?'Session expires in '+mins+':'+String(secs).padStart(2,'0'):'Session '+mins+':'+String(secs).padStart(2,'0');
    clock.classList.toggle('urgent',remaining<=120);
    clock.setAttribute('aria-label',remaining<=120?'Session expires in '+mins+' minutes and '+secs+' seconds':'Session time remaining '+mins+' minutes and '+secs+' seconds');
    clock.title=remaining<=120?'Finish or discard any unsent recording before the session expires.':'Session automatically expires after 15 minutes.';
  }
  if(remaining<=0)expireSession('Your 15-minute session has expired. Any recording that was still in progress was discarded. Please sign in again.');
}
const accounts=[
  {name:'Demo Lineman',role:'lineman'},
  {name:'Demo Operator',role:'operator'},
  {name:'Ramesh',role:'crew'},
  {name:'Suresh',role:'crew'},
  {name:'Mahesh',role:'crew'}
];

const notificationStyle = document.createElement('style');
notificationStyle.textContent = `
/* Dedicated, centered authentication screen for the operator console. */
/* The root lineman/crew workspace has a different shell from the operator page. */
body.auth-screen .shell{min-height:100vh;max-width:100%;padding:28px 24px 40px;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:24px;}
body.auth-screen .topbar{width:min(100%,520px);padding:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:24px;}
body.auth-screen .topbar .identity{justify-content:center;}
body.auth-screen .content{width:100%;min-height:0;display:grid;grid-template-columns:minmax(0,420px);justify-content:center;align-content:center;gap:0;}
body.auth-screen .content>.hero{display:none!important;}
body.auth-screen .content>#app{display:none!important;}
body.auth-screen #who{width:100%;max-width:420px;}
body.auth-screen .login-panel{padding:30px;}
body.auth-screen .login-form{display:grid;grid-template-columns:minmax(0,1fr);gap:9px;}
body.auth-screen .login-form label,body.auth-screen .login-form label[for="n"],body.auth-screen .login-form label[for="p"]{grid-column:1;margin-top:4px;}
body.auth-screen .login-form select,body.auth-screen .login-form input,body.auth-screen .login-submit,body.auth-screen .login-message,body.auth-screen .login-foot{grid-column:1;}
@media(max-width:760px){body.auth-screen .shell{padding:22px 18px 30px;gap:20px;}body.auth-screen .topbar{padding:0;gap:20px;}body.auth-screen .content{grid-template-columns:minmax(0,1fr);}body.auth-screen #who{width:100%;}}
@media(max-height:620px){body.auth-screen .shell{justify-content:flex-start;padding-top:18px;gap:14px;}body.auth-screen .topbar{gap:14px;}body.auth-screen .login-panel{padding:20px 24px;}}

body.auth-screen{min-height:100vh;background:radial-gradient(ellipse at 18% 12%,#1d4264 0,transparent 42%),linear-gradient(145deg,#0b1d32,#173653);}
body.auth-screen>header{min-height:100vh;display:flex;align-items:center;justify-content:center;border:0;background:transparent;}
body.auth-screen>.nav,body.auth-screen>header>.nav{width:min(100%,520px);min-height:100vh;margin:0 auto;padding:36px 24px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:28px;}
body.auth-screen .brand{justify-content:center;text-align:left;}
body.auth-screen #who{width:min(100%,420px);}
body.auth-screen .login-panel{width:100%;padding:30px;border-radius:20px;border:1px solid #dce5ef;box-shadow:0 24px 70px #020b18a8;}
body.auth-screen .login-heading{gap:7px;margin-bottom:20px;}
body.auth-screen .login-heading strong{font-size:23px;letter-spacing:-.45px;}
body.auth-screen .login-help{font-size:12px;}
body.auth-screen .login-form{display:grid;grid-template-columns:minmax(0,1fr);gap:9px;}
body.auth-screen .login-form label,body.auth-screen .login-form label[for="n"],body.auth-screen .login-form label[for="p"]{grid-column:1; margin-top:4px;font-size:11px;}
body.auth-screen .login-form select,body.auth-screen .login-form input{grid-column:1;width:100%;height:46px;padding:0 12px;font-size:13px;}
body.auth-screen .login-submit{grid-column:1;height:46px;margin-top:8px;font-size:13px;}
body.auth-screen .login-message,body.auth-screen .login-foot{grid-column:1;}
body.auth-screen>main{display:none!important;}
body.auth-screen .notification-panel{display:none!important;}
@media(max-width:560px){body.auth-screen>header>.nav{padding:26px 20px;gap:24px;}body.auth-screen .login-panel{padding:24px 21px;border-radius:17px;}body.auth-screen .brand-sub{max-width:none;}}
@media(max-height:620px){body.auth-screen>header>.nav{min-height:100vh;padding-top:18px;padding-bottom:18px;gap:16px;}body.auth-screen .login-panel{padding:20px 24px;}body.auth-screen .login-heading{margin-bottom:12px;}}

.notification-trigger{position:relative;background:#244b73;color:#fff;border:1px solid #ffffff35;border-radius:9px;padding:8px 11px;font-size:11px;font-weight:800}
.notification-trigger .notification-count{display:inline-grid;place-items:center;min-width:18px;height:18px;margin-left:5px;padding:0 5px;border-radius:99px;background:#e8a23a;color:#17283d;font-size:10px}
.notification-trigger:focus-visible,.notification-close:focus-visible,.notification-read:focus-visible{outline:3px solid #f3c66d;outline-offset:2px}
.notification-panel{position:fixed;z-index:1000;top:76px;right:18px;width:min(390px,calc(100vw - 24px));max-height:min(70vh,620px);overflow:hidden;background:#fff;color:#17283d;border:1px solid #dce5ef;border-radius:15px;box-shadow:0 18px 55px #071a2b35}
.notification-panel[hidden]{display:none}
.notification-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:14px 15px;border-bottom:1px solid #e8edf3}
.notification-head strong{font-size:13px}.notification-sub{font-size:10px;color:#7b8b9d;margin-top:3px}
.notification-close{border:1px solid #dce5ef;background:#f7f9fc;color:#40566e;padding:7px 9px;border-radius:8px}
.notification-list{overflow:auto;max-height:calc(min(70vh,620px) - 60px);padding:5px 12px 12px}
.notification-item{padding:12px 4px;border-bottom:1px solid #edf1f5}
.notification-item:last-child{border-bottom:0}
.notification-item.unread{border-left:3px solid #3977d5;padding-left:9px}
.notification-title{font-size:12px;font-weight:800;color:#243b55}
.notification-message{font-size:11px;line-height:1.5;color:#64778d;margin-top:4px}
.notification-time{font-size:9px;color:#8996a5;margin-top:6px}
.notification-read{margin-top:8px;padding:6px 9px;background:#edf4ff;color:#2459a5;border:1px solid #d8e6fb;border-radius:7px;font-size:10px}
.notification-empty,.notification-error{padding:25px 12px;text-align:center;color:#8290a1;font-size:11px;line-height:1.5}
.notification-error{color:#a8313b}
@media(max-width:560px){.notification-panel{top:70px;right:12px}.session-badge{flex-wrap:wrap;gap:8px}}
`;
document.head.appendChild(notificationStyle);
let notificationPoll=null,notificationBusy=false,notificationItems=[];
function notificationTime(value){
  const d=new Date(value);return Number.isNaN(d.getTime())?'':d.toLocaleString();
}
function notificationPanel(){
  if(el('notification-panel'))return;
  const panel=document.createElement('section');
  panel.id='notification-panel';panel.className='notification-panel';panel.hidden=true;
  panel.setAttribute('aria-label','Notifications');
  panel.innerHTML='<div class="notification-head"><div><strong>Notifications</strong><div id="notification-summary" class="notification-sub">Private updates for this account</div></div><button id="notification-close" class="notification-close" type="button">Close</button></div><div id="notification-list" class="notification-list" aria-live="polite"><div class="notification-empty">Loading notifications…</div></div>';
  document.body.appendChild(panel);
  el('notification-close').onclick=()=>{panel.hidden=true;el('notification-trigger')?.setAttribute('aria-expanded','false')};
  panel.addEventListener('click',async event=>{
    const button=event.target.closest('[data-notification-read]');
    if(!button)return;
    const id=Number(button.dataset.notificationRead);
    button.disabled=true;
    try{
      const response=await api('/api/notifications/'+id+'/read',{method:'POST'});
      if(!response.ok){let data={};try{data=await response.json()}catch{}throw new Error(data.detail||'Unable to mark notification as read.')}
      await loadNotifications();
    }catch(error){
      button.disabled=false;
      const status=el('notification-summary');if(status)status.textContent=error.message||'Notification update failed.';
    }
  });
}
function renderNotifications(data){
  const count=Number(data.unread_count)||0;
  const badge=el('notification-count');if(badge){badge.textContent=count>99?'99+':String(count);badge.hidden=count===0}
  const summary=el('notification-summary');if(summary)summary.textContent=count+' unread · '+(data.items||[]).length+' recent';
  const list=el('notification-list');if(!list)return;
  const items=data.items||[];
  list.innerHTML=items.length?items.map(n=>'<article class="notification-item '+(n.read_at?'':'unread')+'"><div class="notification-title">'+safeText(n.title)+'</div><div class="notification-message">'+safeText(n.message)+'</div><div class="notification-time">'+safeText(notificationTime(n.created_at))+'</div>'+(n.read_at?'':'<button type="button" class="notification-read" data-notification-read="'+Number(n.id)+'">Mark as read</button>')+'</article>').join(''):'<div class="notification-empty">You’re all caught up. New workflow updates will appear here.</div>';
}
function safeText(value){
  return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
async function loadNotifications(){
  if(!token||authExpired||notificationBusy)return;
  notificationBusy=true;
  try{
    const response=await api('/api/notifications?limit=30');
    if(!response.ok)throw new Error('Notifications are temporarily unavailable.');
    renderNotifications(await response.json());
  }catch(error){
    const list=el('notification-list');if(list)list.innerHTML='<div class="notification-error">Notifications could not be loaded. '+safeText(error.message)+'</div>';
  }finally{notificationBusy=false}
}
function stopNotificationPolling(){
  if(notificationPoll!==null){clearInterval(notificationPoll);notificationPoll=null}
  const panel=el('notification-panel');if(panel)panel.remove();
}
function startNotifications(){
  stopNotificationPolling();notificationPanel();
  const badge=document.createElement('button');badge.type='button';badge.id='notification-trigger';badge.className='notification-trigger';badge.setAttribute('aria-controls','notification-panel');badge.setAttribute('aria-expanded','false');badge.innerHTML='Notifications <span id="notification-count" class="notification-count" hidden>0</span>';
  badge.onclick=async()=>{
    const panel=el('notification-panel');panel.hidden=!panel.hidden;badge.setAttribute('aria-expanded',String(!panel.hidden));
    if(!panel.hidden)await loadNotifications();
  };
  const clock=el('session-countdown');clock?.parentElement?.insertBefore(badge,clock);
  loadNotifications();notificationPoll=setInterval(loadNotifications,15000);
}

function showLogin(roles,ready,msg=''){
  document.body.classList.remove('lineman-workspace');
  document.body.classList.add('auth-screen');
  keep('',null);el('app').hidden=true;
  const allowed=accounts.filter(a=>roles.includes(a.role));
  const defaultAccount=allowed.find(a=>a.role==='operator')||allowed.find(a=>a.role==='lineman')||allowed[0];
  el('who').innerHTML=`
    <section class="login-panel" aria-label="Secure sign in">
      <div class="login-heading">
        <span class="login-eyebrow">SECURE ACCESS</span>
        <strong>Welcome back</strong>
        <span class="login-help">Sign in to your LC Kavach workspace.</span>
      </div>
      <form id="login-form" class="login-form">
        <label for="n">Demo account</label>
        <select id="n" name="account">${allowed.map(a=>`<option value="${a.name}" ${a.name===defaultAccount?.name?'selected':''}>${a.name}</option>`).join('')}</select>
        <label for="p">PIN</label>
        <input id="p" name="pin" type="password" inputmode="numeric" autocomplete="current-password" maxlength="12" placeholder="Enter your PIN" required>
        <button id="go" class="login-submit" type="submit">Sign in <span aria-hidden="true">→</span></button>
        <p id="m" class="login-message" role="alert" aria-live="polite">${msg}</p>
      </form>
      <div class="login-foot"><span class="login-lock" aria-hidden="true">●</span> Protected demo session · 15-minute expiry</div>
    </section>`;
  const form=el('login-form'),submit=el('go');
  form.onsubmit=async e=>{
    e.preventDefault();submit.disabled=true;submit.textContent='Signing in…';el('m').textContent='';
    try{
      const r=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:el('n').value,pin:el('p').value})});
      const j=await r.json();
      if(!r.ok){el('m').textContent=j.detail||'Sign-in failed. Check the account and PIN.';return}
      if(!roles.includes(j.role)){el('m').textContent='This account cannot access this workspace.';return}
      keep(j.token,{name:j.name,role:j.role},j.expires_in);enter(roles,ready);
    }catch(_){el('m').textContent='Unable to reach the local service. Please try again.'}
    finally{submit.disabled=false;submit.innerHTML='Sign in <span aria-hidden="true">→</span>'}
  };
}
let again=()=>{};
function enter(roles,ready){
  document.body.classList.remove('auth-screen');
  document.body.classList.add('lineman-workspace');
  stopSessionTicker();
  el('who').innerHTML='';
  const badge=document.createElement('div');badge.className='session-badge';
  const label=document.createElement('span');label.textContent='Signed in as '+who.name;
  const clock=document.createElement('span');clock.id='session-countdown';clock.className='session-countdown';clock.setAttribute('aria-live','polite');
  const out=document.createElement('button');out.type='button';out.className='logout-link';out.textContent='Log out';
  out.onclick=async()=>{try{await fetch('/logout',{method:'POST',headers:{Authorization:'Bearer '+token}})}finally{again()}};
  badge.append(label,clock,out);el('who').append(badge);
  el('app').hidden=false;
  updateSessionClock();sessionTicker=setInterval(updateSessionClock,1000);
  startNotifications();
  ready(who.role);
}
async function api(url,opts={}){
  if(authExpired)throw new Error('Please sign in again.');
  const r=await fetch(url,{...opts,headers:{...(opts.headers||{}),Authorization:'Bearer '+token}});
  if(r.status===401){
    expireSession('Your session has expired. Please sign in again.');
    throw new Error('Please sign in again.');
  }
  return r;
}
function start(roles,ready){
  again=msg=>showLogin(roles,ready,msg);
  try{who=JSON.parse(sessionStorage.getItem('w'))}catch{}
  if(token&&who&&roles.includes(who.role)&&expiresAt>Date.now()){
    authExpired=false;enter(roles,ready);
  }else again(token?'Your session is no longer valid. Please sign in again.':'');
}
