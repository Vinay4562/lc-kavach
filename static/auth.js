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
  if(!t)stopSessionTicker();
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
function showLogin(roles,ready,msg=''){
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
