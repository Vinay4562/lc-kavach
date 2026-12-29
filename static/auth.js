let hasSession=false;
let csrfToken='';
let authExpired=false;
let expiresAt=0;
let sessionTicker=null;
let sessionCleanup=()=>{};
let escapeListenerBound=false;
// Purge any legacy token keys stored by earlier builds so secrets never sit in sessionStorage.
try{
  sessionStorage.removeItem('t');
  sessionStorage.removeItem('w');
  sessionStorage.removeItem('exp');
}catch{}
let who=null;
const el=id=>document.getElementById(id);
function readCookie(name){
  const prefix=name+'=';
  for(const part of (document.cookie||'').split(';')){
    const item=part.trim();
    if(item.startsWith(prefix))return decodeURIComponent(item.slice(prefix.length));
  }
  return '';
}
function stopSessionTicker(){
  if(sessionTicker!==null){clearInterval(sessionTicker);sessionTicker=null}
}
function keep(active,w,expiresIn=0,csrf=''){
  if(!active&&hasSession&&!authExpired){try{sessionCleanup()}catch(_){}}
  hasSession=Boolean(active);who=active?w:null;authExpired=!active;
  csrfToken=active?(csrf||readCookie('lc_csrf')||''):'';
  expiresAt=active?Date.now()+Math.max(0,Number(expiresIn)||0)*1000:0;
  try{
    sessionStorage.removeItem('t');
    sessionStorage.removeItem('w');
    sessionStorage.removeItem('exp');
  }catch{}
  if(!active){stopSessionTicker();stopNotificationPolling();}
}
function registerSessionCleanup(fn){sessionCleanup=typeof fn==='function'?fn:()=>{}}
function expireSession(message='Your session has expired. Please sign in again.'){
  if(authExpired)return;
  authExpired=true;
  stopSessionTicker();
  try{sessionCleanup()}catch(_){}
  keep(false,null);
  again(message);
}
function updateSessionClock(){
  if(!hasSession||!expiresAt)return;
  const remaining=Math.max(0,Math.ceil((expiresAt-Date.now())/1000));
  const clock=el('session-countdown');
  if(clock){
    const mins=Math.floor(remaining/60),secs=remaining%60;
    const stamp=mins+':'+String(secs).padStart(2,'0');
    clock.textContent=remaining<=120?'Expires in '+stamp:'Session '+stamp;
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
const roleLabels={lineman:'Lineman',operator:'Operator',crew:'Crew'};

const sharedStyle = document.createElement('style');
sharedStyle.textContent = `
/* Shared Phase 10E authentication, header session controls, and notifications. */
[hidden]{display:none!important;}
body.auth-screen{height:auto!important;min-height:100vh;min-height:100dvh;overflow-y:auto!important;overflow-x:hidden!important;background:radial-gradient(ellipse at 18% 12%,#1b446c 0,transparent 46%),linear-gradient(145deg,#0B2038 0%,#123451 62%,#0B2038 100%)!important;}
body.auth-screen .shell{min-height:100vh;min-height:100dvh;max-width:100%!important;margin:0!important;padding:28px 20px 36px!important;display:flex!important;flex-direction:column!important;justify-content:center!important;align-items:center!important;gap:22px!important;}
body.auth-screen .topbar{width:min(100%,440px)!important;margin:0!important;padding:0!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;gap:14px!important;background:transparent!important;border:0!important;box-shadow:none!important;}
body.auth-screen .topbar-inner{width:100%!important;max-width:440px!important;margin:0!important;padding:0!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;gap:14px!important;}
body.auth-screen .topbar .identity{justify-content:center;text-align:left;}
body.auth-screen .content{width:100%!important;min-height:0!important;display:grid!important;grid-template-columns:minmax(0,440px)!important;justify-content:center!important;align-content:center!important;gap:0!important;padding:0!important;}
body.auth-screen .content>.left-col,body.auth-screen .content>.hero,body.auth-screen .content>.field-head,body.auth-screen .content>.stage-banner,body.auth-screen .content>.feeder-section,body.auth-screen .content>.field-safety,body.auth-screen .content>#app,body.auth-screen>main,body.auth-screen .notification-panel,body.auth-screen .notification-backdrop,body.auth-screen .mobile-bottom-nav,body.auth-screen .more-sheet,body.auth-screen .more-backdrop{display:none!important;}
body.auth-screen>header{min-height:100vh;min-height:100dvh;display:flex!important;align-items:center!important;justify-content:center!important;border:0!important;background:transparent!important;box-shadow:none!important;padding:0!important;}
body.auth-screen>.nav,body.auth-screen>header>.nav{width:min(100%,460px)!important;min-height:100vh;min-height:100dvh;margin:0 auto!important;padding:28px 20px 36px!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;gap:24px!important;}
body.auth-screen .brand{justify-content:center;text-align:left;}
body.auth-screen #who{width:100%!important;max-width:440px!important;}
body.auth-screen .login-panel{width:100%!important;background:#fff!important;color:#17283d!important;padding:28px 26px!important;border-radius:20px!important;border:1px solid #d7e2ee!important;box-shadow:0 24px 64px #04112090!important;text-align:left!important;}
body.auth-screen .login-heading{display:grid;gap:6px;margin-bottom:20px;}
body.auth-screen .login-eyebrow{display:inline-flex;align-items:center;width:fit-content;padding:4px 10px;border-radius:999px;background:#e8f0fc;border:1px solid #cdddf3;font-size:10.5px!important;letter-spacing:1.1px;color:#1d4e97!important;font-weight:850;}
body.auth-screen .login-heading strong{font-size:24px!important;letter-spacing:-.45px;color:#0B2038!important;}
body.auth-screen .login-help{font-size:13px!important;color:#5b6e84!important;line-height:1.45;}
body.auth-screen .login-demo-note{margin-top:10px;padding:8px 11px;border-radius:10px;background:#f4f8fe;border:1px solid #d9e6f6;color:#274463;font-size:11.5px;line-height:1.4;}
body.auth-screen .demo-creds-card{margin-top:10px;border:1px solid #f0d9a3;border-left:4px solid #c98f22;border-radius:12px;background:#fffaf0;padding:9px 10px;display:grid;gap:7px;}
body.auth-screen .demo-creds-card[hidden]{display:none!important;}
body.auth-screen .demo-creds-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;}
body.auth-screen .demo-creds-title{font-size:12px;font-weight:850;color:#4e360d;line-height:1.25;}
body.auth-screen .demo-creds-chip{display:inline-flex;align-items:center;padding:2px 7px;border-radius:999px;background:#fff;border:1px solid #e7cd8a;color:#664916;font-size:9.5px;font-weight:850;letter-spacing:.45px;text-transform:uppercase;}
body.auth-screen .demo-creds-notice{font-size:11px;color:#664916;line-height:1.35;}
body.auth-screen .demo-creds-list{display:grid;gap:5px;}
body.auth-screen .demo-creds-row{display:flex;align-items:center;justify-content:space-between;gap:6px;padding:6px 8px;border:1px solid #eedcb0;border-radius:9px;background:#fff;flex-wrap:wrap;}
body.auth-screen .demo-creds-meta{min-width:0;flex:1 1 140px;display:flex;align-items:center;gap:6px;flex-wrap:wrap;}
body.auth-screen .demo-role-pill{font-size:9.5px;font-weight:850;text-transform:uppercase;letter-spacing:.35px;padding:2px 6px;border-radius:999px;background:#e8f0fc;color:#1d4e97;}
body.auth-screen .demo-acct-name{font-size:12px;font-weight:750;color:#132b46;}
body.auth-screen .demo-acct-code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px;font-weight:800;color:#0B2038;background:#f3f6fb;border:1px solid #dce5ef;border-radius:6px;padding:1px 6px;letter-spacing:.6px;}
body.auth-screen .demo-creds-actions{display:flex;align-items:center;gap:5px;flex:0 0 auto;}
body.auth-screen .demo-use-btn,body.auth-screen .demo-copy-btn{min-height:34px;padding:4px 9px;border-radius:8px;font:inherit;font-size:11px;font-weight:800;cursor:pointer;white-space:nowrap;}
body.auth-screen .demo-use-btn{border:1px solid #bdd5f8;background:#edf4ff;color:#174ba8;}
body.auth-screen .demo-use-btn:hover{background:#dceaff;}
body.auth-screen .demo-copy-btn{border:1px solid #d7e2ee;background:#f7faff;color:#274463;}
body.auth-screen .demo-copy-btn:hover{background:#ebf2fa;}
body.auth-screen .demo-use-btn:focus-visible,body.auth-screen .demo-copy-btn:focus-visible{outline:3px solid #276BD7;outline-offset:2px;}
body.auth-screen .role-switch-btn{margin-top:10px;width:100%;min-height:44px;padding:10px 14px;border-radius:11px;border:1px solid #c9d7e6;background:#fff;color:#143861;font:inherit;font-size:13.5px;font-weight:750;text-decoration:none;display:flex;align-items:center;justify-content:center;gap:8px;transition:background .15s,border-color .15s,color .15s;}
body.auth-screen .role-switch-btn:hover{background:#f2f7ff;border-color:#93b6e6;color:#0B2038;}
body.auth-screen .role-switch-btn:focus-visible{outline:3px solid #276BD7;outline-offset:2px;}
body.auth-screen .login-form{display:grid!important;grid-template-columns:minmax(0,1fr)!important;gap:8px!important;}
body.auth-screen .login-form label,body.auth-screen .login-form label[for="n"],body.auth-screen .login-form label[for="p"]{grid-column:1!important;margin-top:6px!important;font-size:12px!important;font-weight:750!important;color:#233d59!important;}
body.auth-screen .login-form select,body.auth-screen .login-form input{grid-column:1!important;width:100%!important;height:48px!important;min-height:48px!important;padding:0 14px!important;border:1px solid #c9d7e6!important;border-radius:11px!important;background:#f8fafd!important;color:#132b46!important;font:inherit!important;font-size:16px!important;outline:none!important;}
body.auth-screen .login-form select:focus-visible,body.auth-screen .login-form input:focus-visible{border-color:#276BD7!important;box-shadow:0 0 0 3px #276bd72e!important;background:#fff!important;}
body.auth-screen .login-submit{grid-column:1!important;width:100%!important;height:48px!important;min-height:48px!important;margin-top:12px!important;border:0!important;border-radius:11px!important;background:linear-gradient(105deg,#276BD7,#174ba8)!important;color:#fff!important;font-size:15px!important;font-weight:800!important;cursor:pointer!important;display:flex!important;align-items:center!important;justify-content:center!important;gap:8px!important;box-shadow:0 8px 18px #174ba83d!important;}
body.auth-screen .login-submit:focus-visible{outline:3px solid #f0b94c!important;outline-offset:2px!important;}
body.auth-screen .login-submit:disabled{opacity:.65!important;cursor:wait!important;}
body.auth-screen .login-message{grid-column:1!important;min-height:18px;margin:4px 0 0!important;color:#B42E3A!important;font-size:12px!important;font-weight:650;line-height:1.45;}
body.auth-screen .login-foot{grid-column:1!important;border-top:1px solid #e7eef6!important;margin-top:14px!important;padding-top:12px!important;color:#5b6e84!important;font-size:11px!important;display:flex;align-items:flex-start;gap:7px;line-height:1.45;}
body.auth-screen .login-lock{color:#15734E;font-size:10px;flex:0 0 auto;margin-top:2px;}
body.auth-screen .brand-name,body.auth-screen .brand{color:#fff!important;}
body.auth-screen .brand-sub{color:#c2d4e7!important;font-size:10.5px!important;max-width:none!important;}
body.auth-screen .shield,body.auth-screen .mark{width:46px!important;height:46px!important;flex:0 0 auto;}

/* Authenticated header session badge: crisp 1-row on desktop, structured compact card on mobile. */
.session-badge{display:flex;align-items:center;justify-content:flex-end;gap:12px;flex-wrap:wrap;color:#eef4fb;font-size:13px;width:100%;}
.session-identity{display:flex;align-items:center;gap:8px;min-width:0;}
.session-user-dot{width:8px;height:8px;border-radius:99px;background:#3fd397;flex:0 0 auto;box-shadow:0 0 0 3px #3fd3972a;}
.session-user{font-weight:700;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:210px;}
.session-role-chip{display:inline-flex;align-items:center;padding:3px 8px;border-radius:999px;background:#ffffff1a;border:1px solid #ffffff26;color:#d8e7f7;font-size:10.5px;font-weight:750;letter-spacing:.4px;text-transform:uppercase;flex:0 0 auto;}
.session-controls{display:flex;align-items:center;gap:8px;flex-wrap:nowrap;}
.session-countdown{display:inline-flex;align-items:center;justify-content:center;padding:7px 10px;border-radius:9px;background:#07172880;border:1px solid #ffffff1c;font-size:11.5px;font-weight:650;color:#d0e0f0;font-variant-numeric:tabular-nums;white-space:nowrap;min-height:36px;}
.session-countdown.urgent{background:#5f3b07cc;border-color:#f0b94c80;color:#ffe2a1;font-weight:800;}
.notification-trigger{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:40px;padding:8px 12px;border:1px solid #ffffff38;border-radius:12px;background:rgba(255,255,255,.14);backdrop-filter:blur(12px);color:#fff;font:inherit;font-size:12px;font-weight:750;cursor:pointer;white-space:nowrap;transition:background .15s,border-color .15s,transform .15s;position:relative;}
.notification-trigger:hover{background:rgba(255,255,255,.22);border-color:#ffffff5c;}
.notification-trigger svg,.role-switch-link svg,.logout-link svg{width:17px;height:17px;flex:0 0 auto;}
.notification-trigger .notification-count{display:inline-grid;place-items:center;min-width:19px;height:19px;padding:0 5px;border-radius:999px;background:#ff8a00;color:#0b1a2e;font-size:10.5px;font-weight:850;line-height:1;box-shadow:0 2px 6px rgba(251,100,27,.45);}
.notification-trigger .notification-count[hidden]{display:none;}
.logout-link{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:40px;padding:8px 13px;border:1px solid #ffffff35;border-radius:12px;background:rgba(255,255,255,.12);backdrop-filter:blur(12px);color:#fff;font:inherit;font-size:12px;font-weight:750;cursor:pointer;white-space:nowrap;transition:background .15s,border-color .15s;}
.logout-link:hover{background:rgba(255,86,102,.28);border-color:#ff9aa588;}
.role-switch-link{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:40px;padding:8px 13px;border:1px solid rgba(140,183,245,.5);border-radius:12px;background:rgba(40,116,240,.34);backdrop-filter:blur(12px);color:#fff;font:inherit;font-size:12px;font-weight:750;text-decoration:none;white-space:nowrap;transition:background .15s,border-color .15s;}
.role-switch-link:hover{background:rgba(40,116,240,.52);border-color:#b8d4fb99;}
.role-switch-short{display:none;}
.role-switch-link:focus-visible,.notification-trigger:focus-visible,.logout-link:focus-visible,.notification-close:focus-visible,.notification-read:focus-visible{outline:3px solid #f0b94c;outline-offset:2px;}

/* Notification panel: anchored dropdown on desktop, accessible bottom sheet on mobile. */
.notification-backdrop{position:fixed;inset:0;z-index:990;background:rgba(11,32,56,.42);backdrop-filter:blur(2px);}
.notification-backdrop[hidden]{display:none;}
.notification-panel{position:fixed;z-index:1000;top:76px;right:20px;width:min(410px,calc(100vw - 28px));max-height:min(74vh,640px);display:flex;flex-direction:column;overflow:hidden;background:#fff;color:#17283d;border:1px solid #d7e2ee;border-radius:16px;box-shadow:0 22px 60px rgba(7,26,43,.28);}
.notification-panel[hidden]{display:none;}
.notification-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:15px 16px;border-bottom:1px solid #e6edf5;flex:0 0 auto;}
.notification-head strong{font-size:15px;color:#0B2038;}
.notification-sub{font-size:11.5px;color:#5b6e84;margin-top:2px;}
.notification-close{min-height:40px;min-width:68px;padding:8px 13px;border:1px solid #d7e2ee;border-radius:10px;background:#f4f7fb;color:#1c3552;font:inherit;font-size:12px;font-weight:750;cursor:pointer;}
.notification-list{overflow-y:auto;overscroll-behavior:contain;flex:1 1 auto;padding:8px 14px 16px;}
.notification-item{padding:13px 10px;margin-bottom:8px;border:1px solid #e8eef5;border-radius:12px;background:#fbfcfe;}
.notification-item:last-child{margin-bottom:0;}
.notification-item.unread{border-left:4px solid #276BD7;background:#f4f8ff;border-color:#d8e6fb;}
.notification-title{font-size:13px;font-weight:800;color:#122d4a;line-height:1.35;}
.notification-message{font-size:12.5px;line-height:1.5;color:#4a5f76;margin-top:4px;overflow-wrap:anywhere;}
.notification-time{font-size:11px;color:#62758a;margin-top:6px;}
.notification-read{margin-top:10px;min-height:40px;padding:8px 13px;background:#e8f1ff;color:#1b4f9e;border:1px solid #c9defc;border-radius:9px;font:inherit;font-size:12px;font-weight:750;cursor:pointer;}
.notification-empty,.notification-error{padding:28px 14px;text-align:center;color:#5b6e84;font-size:13px;line-height:1.55;}
.notification-error{color:#B42E3A;}

@media(max-width:768px){
  body.auth-screen .shell{padding:14px 14px 20px!important;gap:12px!important;}
  body.auth-screen>.nav,body.auth-screen>header>.nav{padding:14px 14px 20px!important;gap:12px!important;}
  body.auth-screen .login-panel{padding:18px 18px!important;border-radius:18px!important;}
  body.auth-screen .login-heading{gap:4px;margin-bottom:12px!important;}
  body.auth-screen .login-heading strong{font-size:21px!important;}
  body.auth-screen .login-form{gap:6px!important;}
  body.auth-screen .login-form label{margin-top:3px!important;}
  body.auth-screen .login-submit{margin-top:8px!important;}
  body.auth-screen .role-switch-btn{margin-top:8px!important;}
  body.auth-screen .login-demo-note{margin-top:8px!important;padding:6px 9px!important;font-size:11px!important;}
  body.auth-screen .demo-creds-card{margin-top:8px!important;padding:8px 9px!important;gap:5px!important;}
  body.auth-screen .demo-creds-row{padding:5px 7px!important;}
  .session-badge{flex-direction:column;align-items:stretch;gap:4px;padding:0;border:0;background:transparent;}
  .session-identity{justify-content:flex-start;width:100%;gap:6px;min-height:24px;padding:3px 9px;border-radius:999px;background:rgba(255,255,255,.11);border:1px solid rgba(255,255,255,.18);backdrop-filter:blur(10px);}
  .session-user{max-width:none;flex:1 1 auto;font-size:12px;font-weight:750;}
  .session-role-chip{font-size:9px;padding:2px 6px;}
  .session-countdown-inline{margin-left:auto;min-height:20px;padding:1px 6px;border-radius:999px;font-size:10px;border:0;background:rgba(5,18,36,.42);}
  .session-controls{display:flex;align-items:center;justify-content:flex-end;gap:6px;width:auto;}
  body.operator-workspace .nav,
  body.lineman-workspace .topbar-inner{position:relative;display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;column-gap:8px;row-gap:6px;padding:8px 12px;}
  body.operator-workspace .nav>.brand,
  body.lineman-workspace .topbar-inner>.identity{grid-column:1;grid-row:1;}
  body.operator-workspace .nav>#who,
  body.lineman-workspace .topbar-inner>#who{grid-column:1/-1;grid-row:2;display:contents;}
  body.operator-workspace .session-badge,
  body.lineman-workspace .session-badge{display:contents;}
  body.operator-workspace .session-controls,
  body.lineman-workspace .session-controls{grid-column:2;grid-row:1;}
  body.operator-workspace .session-identity,
  body.lineman-workspace .session-identity{grid-column:1/-1;grid-row:2;}
  .notification-trigger,.logout-link,.role-switch-link{width:44px;min-width:44px;height:44px;min-height:44px;padding:0;border-radius:14px;}
  .notification-trigger .btn-label,.role-switch-link .btn-label,.logout-link .btn-label{display:none!important;}
  .notification-trigger svg,.role-switch-link svg,.logout-link svg{width:19px;height:19px;}
  .notification-trigger .notification-count{position:absolute;top:-3px;right:-3px;min-width:18px;height:18px;padding:0 4px;font-size:10px;border:2px solid #0e2a4b;}
  .notification-panel{top:auto;bottom:0;left:0;right:0;width:100%;max-height:78dvh;border-radius:22px 22px 0 0;border-bottom:0;padding-bottom:env(safe-area-inset-bottom,0px);}
  .notification-close,.notification-read{min-height:44px;}
}
@media(max-width:359px){
  body.auth-screen .login-panel{padding:20px 16px!important;}
  .notification-trigger,.logout-link,.role-switch-link{width:44px;min-width:44px;height:44px;min-height:44px;padding:0;}
  .session-countdown-inline{font-size:9.5px;padding:1px 5px;}
}
@media(max-height:620px){
  body.auth-screen .shell,body.auth-screen>header>.nav{justify-content:flex-start!important;padding-top:16px!important;padding-bottom:24px!important;gap:14px!important;}
  body.auth-screen .login-panel{padding:20px 22px!important;}
  body.auth-screen .login-heading{margin-bottom:12px!important;}
}
@media(prefers-reduced-motion:reduce){
  .notification-trigger,.logout-link,.role-switch-link,.role-switch-btn{transition:none!important;}
}
`;
document.head.appendChild(sharedStyle);

let notificationPoll=null,notificationBusy=false;
function notificationTime(value){
  const d=new Date(value);return Number.isNaN(d.getTime())?'':d.toLocaleString();
}
function setNotificationOpen(open){
  const panel=el('notification-panel'),backdrop=el('notification-backdrop'),trigger=el('notification-trigger');
  if(!panel)return;
  panel.hidden=!open;
  if(backdrop)backdrop.hidden=!open;
  trigger?.setAttribute('aria-expanded',String(open));
  if(open)loadNotifications();
}
function notificationPanel(){
  if(el('notification-panel'))return;
  const backdrop=document.createElement('div');
  backdrop.id='notification-backdrop';backdrop.className='notification-backdrop';backdrop.hidden=true;
  backdrop.onclick=()=>setNotificationOpen(false);
  const panel=document.createElement('section');
  panel.id='notification-panel';panel.className='notification-panel';panel.hidden=true;
  panel.setAttribute('role','dialog');
  panel.setAttribute('aria-modal','false');
  panel.setAttribute('aria-label','Notifications');
  panel.innerHTML='<div class="notification-head"><div><strong>Notifications</strong><div id="notification-summary" class="notification-sub">Private updates for this account</div></div><button id="notification-close" class="notification-close" type="button">Close</button></div><div id="notification-list" class="notification-list" aria-live="polite"><div class="notification-empty">Loading notifications…</div></div>';
  document.body.append(backdrop,panel);
  el('notification-close').onclick=()=>setNotificationOpen(false);
  if(!escapeListenerBound){
    escapeListenerBound=true;
    document.addEventListener('keydown',e=>{
      if(e.key==='Escape'&&el('notification-panel')&&!el('notification-panel').hidden){
        setNotificationOpen(false);
        el('notification-trigger')?.focus();
      }
    });
  }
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
  if(!hasSession||authExpired||notificationBusy)return;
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
  el('notification-panel')?.remove();
  el('notification-backdrop')?.remove();
}
function startNotifications(container){
  stopNotificationPolling();notificationPanel();
  const badge=document.createElement('button');
  badge.type='button';badge.id='notification-trigger';badge.className='notification-trigger';
  badge.setAttribute('aria-controls','notification-panel');badge.setAttribute('aria-expanded','false');
  badge.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg><span class="btn-label">Alerts</span><span id="notification-count" class="notification-count" hidden>0</span>';
  badge.setAttribute('aria-label','Alerts and notifications');
  badge.title='Alerts';
  badge.onclick=()=>{
    const panel=el('notification-panel');
    if(!panel)return;
    setNotificationOpen(panel.hidden);
  };
  const clock=el('session-countdown');
  if(container){container.insertBefore(badge,clock||container.firstChild);}
  else if(clock?.parentElement){clock.parentElement.insertBefore(badge,clock);}
  loadNotifications();notificationPoll=setInterval(loadNotifications,15000);
}

function showLogin(roles,ready,msg=''){
  document.body.classList.remove('lineman-workspace','operator-workspace');
  document.body.classList.add('auth-screen');
  keep(false,null);el('app').hidden=true;
  const isOp=roles.includes('operator')&&!roles.includes('lineman');
  const allowed=accounts.filter(a=>roles.includes(a.role));
  const defaultAccount=allowed.find(a=>a.role==='operator')||allowed.find(a=>a.role==='lineman')||allowed[0];
  const eyebrow=isOp?'OPERATOR ACCESS':'FIELD ACCESS';
  const help=isOp?'Sign in to the LC Kavach Operations Console.':'Sign in to the Lineman / Crew Voice Assistant.';
  const switchHref=isOp?'/':'/operator';
  const switchText=isOp?'Lineman / Crew sign in':'Operator sign in';
  const switchAria=isOp?'Switch to Lineman and Crew sign in page':'Switch to Operator sign in page';
  el('who').innerHTML=`
    <section class="login-panel" aria-label="${safeText(eyebrow)} sign in">
      <div class="login-heading">
        <span class="login-eyebrow">${safeText(eyebrow)}</span>
        <strong>Welcome back</strong>
        <span class="login-help">${safeText(help)}</span>
      </div>
      <form id="login-form" class="login-form">
        <label for="n">Demo account</label>
        <select id="n" name="account">${allowed.map(a=>`<option value="${safeText(a.name)}" ${a.name===defaultAccount?.name?'selected':''}>${safeText(a.name)} · ${safeText(roleLabels[a.role]||a.role)}</option>`).join('')}</select>
        <label for="p">PIN</label>
        <input id="p" name="pin" type="password" inputmode="numeric" autocomplete="current-password" maxlength="12" placeholder="Enter your PIN" required>
        <button id="go" class="login-submit" type="submit">Sign in <span aria-hidden="true">→</span></button>
        <p id="m" class="login-message" role="alert" aria-live="polite">${safeText(msg)}</p>
      </form>
      <a class="role-switch-btn" href="${switchHref}" aria-label="${safeText(switchAria)}">${safeText(switchText)} <span aria-hidden="true">→</span></a>
      <div id="login-demo-note" class="login-demo-note">Judges: demo PINs are in the final submission. Demo role switching — sign-in still required.</div>
      <section id="demo-creds-card" class="demo-creds-card" aria-label="Hackathon demo credentials" hidden>
        <div class="demo-creds-head">
          <span class="demo-creds-title">Hackathon demo — synthetic data only</span>
          <span class="demo-creds-chip">Demo only</span>
        </div>
        <div id="demo-creds-notice" class="demo-creds-notice"></div>
        <div id="demo-creds-list" class="demo-creds-list"></div>
      </section>
      <div class="login-foot"><span class="login-lock" aria-hidden="true">●</span><span>Protected demo session · 15-minute expiry · Synthetic data only</span></div>
    </section>`;
  const workspaceKey=isOp?'operator':'field';
  fetch('/api/demo-accounts?workspace='+workspaceKey,{credentials:'same-origin'})
    .then(r=>r.ok?r.json():null)
    .then(data=>{
      const card=el('demo-creds-card'),list=el('demo-creds-list'),notice=el('demo-creds-notice'),note=el('login-demo-note');
      if(!card||!list||!data||!data.enabled||!Array.isArray(data.accounts)||!data.accounts.length)return;
      if(note)note.textContent='Demo role switching — sign-in still required. Display flag turns off after the hackathon.';
      if(notice)notice.textContent=data.notice||'Synthetic demo data only. Not for real Line Clear operations. AI advises, deterministic rules decide.';
      list.replaceChildren();
      data.accounts.forEach(acct=>{
        const row=document.createElement('div');row.className='demo-creds-row';
        const meta=document.createElement('div');meta.className='demo-creds-meta';
        const rolePill=document.createElement('span');rolePill.className='demo-role-pill';rolePill.textContent=acct.role_label||acct.role;
        const nameEl=document.createElement('span');nameEl.className='demo-acct-name';nameEl.textContent=acct.name;
        const codeEl=document.createElement('span');codeEl.className='demo-acct-code';codeEl.textContent=acct.pin;
        meta.append(rolePill,nameEl,codeEl);
        const actions=document.createElement('div');actions.className='demo-creds-actions';
        const useBtn=document.createElement('button');useBtn.type='button';useBtn.className='demo-use-btn';
        useBtn.textContent='Use this demo account';
        useBtn.setAttribute('aria-label','Use demo account '+acct.name);
        useBtn.onclick=()=>{
          const sel=el('n'),inp=el('p'),go=el('go');
          if(sel)sel.value=acct.name;
          if(inp)inp.value=acct.pin;
          if(go)go.focus();
        };
        const copyBtn=document.createElement('button');copyBtn.type='button';copyBtn.className='demo-copy-btn';
        copyBtn.textContent='Copy';
        copyBtn.setAttribute('aria-label','Copy PIN for '+acct.name);
        copyBtn.onclick=async()=>{
          try{
            if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(acct.pin);
            copyBtn.textContent='Copied';
            setTimeout(()=>{copyBtn.textContent='Copy'},1200);
          }catch(_){}
        };
        actions.append(useBtn,copyBtn);
        row.append(meta,actions);
        list.appendChild(row);
      });
      card.hidden=false;
    }).catch(()=>{});
  const form=el('login-form'),submit=el('go');
  form.onsubmit=async e=>{
    e.preventDefault();submit.disabled=true;submit.textContent='Signing in…';el('m').textContent='';
    try{
      const r=await fetch('/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:el('n').value,pin:el('p').value})});
      const j=await r.json();
      if(!r.ok){el('m').textContent=j.detail||'Sign-in failed. Check the account and PIN.';return}
      if(!roles.includes(j.role)){
        await fetch('/logout',{method:'POST',credentials:'same-origin',headers:{'X-CSRF-Token':j.csrf_token||readCookie('lc_csrf')||''}}).catch(()=>{});
        el('m').textContent='This account cannot access this workspace.';return;
      }
      el('p').value='';
      keep(true,{name:j.name,role:j.role},j.expires_in,j.csrf_token||'');enter(roles,ready);
    }catch(_){el('m').textContent='Unable to reach the local service. Please try again.'}
    finally{submit.disabled=false;submit.innerHTML='Sign in <span aria-hidden="true">→</span>'}
  };
}
let again=()=>{};
function enter(roles,ready){
  document.body.classList.remove('auth-screen');
  if(roles.includes('operator')&&!roles.includes('lineman')){
    document.body.classList.remove('lineman-workspace');
    document.body.classList.add('operator-workspace');
  }else{
    document.body.classList.remove('operator-workspace');
    document.body.classList.add('lineman-workspace');
  }
  stopSessionTicker();
  el('who').innerHTML='';
  const badge=document.createElement('div');badge.className='session-badge';
  const ident=document.createElement('div');ident.className='session-identity';
  const dot=document.createElement('span');dot.className='session-user-dot';dot.setAttribute('aria-hidden','true');
  const label=document.createElement('span');label.className='session-user';label.textContent=who.name;
  label.title='Signed in as '+who.name;
  const roleChip=document.createElement('span');roleChip.className='session-role-chip';roleChip.textContent=roleLabels[who.role]||who.role;
  ident.append(dot,label,roleChip);
  const isOp=roles.includes('operator')&&!roles.includes('lineman');
  const controls=document.createElement('div');controls.className='session-controls';
  const roleSwitch=document.createElement('a');roleSwitch.className='role-switch-link';
  roleSwitch.href=isOp?'/':'/operator';
  roleSwitch.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 3h5v5"/><path d="M4 20 21 3"/><path d="M21 16v5h-5"/><path d="M15 15l6 6"/><path d="M4 4l5 5"/></svg><span class="btn-label">'+(isOp?'Switch role: Field':'Switch role: Operator')+'</span>';
  roleSwitch.setAttribute('aria-label',isOp?'Switch role to Field sign-in':'Switch role to Operator sign-in');
  roleSwitch.title='Demo role switching — sign-in still required.';
  const clock=document.createElement('span');clock.id='session-countdown';clock.className='session-countdown';clock.setAttribute('aria-live','polite');
  const out=document.createElement('button');out.type='button';out.className='logout-link';
  out.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg><span class="btn-label">Log out</span>';
  out.setAttribute('aria-label','Log out');
  out.title='Log out';
  out.onclick=async()=>{
    try{
      const headers={};
      const csrf=csrfToken||readCookie('lc_csrf');
      if(csrf)headers['X-CSRF-Token']=csrf;
      await fetch('/logout',{method:'POST',credentials:'same-origin',headers});
    }finally{again()}
  };
  const placeClock=()=>{
    if(window.innerWidth<=768){
      if(clock.parentElement!==ident){clock.classList.add('session-countdown-inline');ident.append(clock);}
    }else{
      clock.classList.remove('session-countdown-inline');
      if(clock.parentElement!==controls){controls.insertBefore(clock,roleSwitch);}
    }
  };
  controls.append(clock,roleSwitch,out);
  badge.append(ident,controls);el('who').append(badge);
  el('app').hidden=false;
  updateSessionClock();sessionTicker=setInterval(updateSessionClock,1000);
  startNotifications(controls);
  placeClock();
  window.addEventListener('resize',placeClock);
  const prevCleanup=sessionCleanup;
  registerSessionCleanup(()=>{window.removeEventListener('resize',placeClock);try{prevCleanup()}catch(_){}});
  ready(who.role);
}
async function api(url,opts={}){
  if(authExpired||!hasSession)throw new Error('Please sign in again.');
  const method=String(opts.method||'GET').toUpperCase();
  const headers={...(opts.headers||{})};
  if(['POST','PUT','PATCH','DELETE'].includes(method)){
    const csrf=csrfToken||readCookie('lc_csrf');
    if(csrf&&!headers['X-CSRF-Token'])headers['X-CSRF-Token']=csrf;
  }
  const r=await fetch(url,{...opts,credentials:'same-origin',headers});
  if(r.status===401){
    expireSession('Your session has expired. Please sign in again.');
    throw new Error('Please sign in again.');
  }
  return r;
}
async function start(roles,ready){
  again=msg=>showLogin(roles,ready,msg);
  try{
    const r=await fetch('/api/session',{credentials:'same-origin'});
    if(r.ok){
      const j=await r.json();
      if(roles.includes(j.role)&&j.expires_in>0){
        keep(true,{name:j.name,role:j.role},j.expires_in,j.csrf_token||'');
        enter(roles,ready);
        return;
      }
    }
  }catch(_){}
  again('');
}
