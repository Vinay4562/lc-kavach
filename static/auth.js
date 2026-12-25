let token='';
let authExpired=false;
try{token=sessionStorage.getItem('t')||''}catch{}
let who=null;
const el=id=>document.getElementById(id);
function keep(t,w){token=t;who=w;authExpired=!t;try{sessionStorage.setItem('t',t);sessionStorage.setItem('w',JSON.stringify(w))}catch{}}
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
      keep(j.token,{name:j.name,role:j.role});enter(roles,ready);
    }catch(_){el('m').textContent='Unable to reach the local service. Please try again.'}
    finally{submit.disabled=false;submit.innerHTML='Sign in <span aria-hidden="true">→</span>'}
  };
}
let again=()=>{};
function enter(roles,ready){
  el('who').innerHTML='';
  const badge=document.createElement('div');badge.className='session-badge';
  const label=document.createElement('span');label.textContent='Signed in as '+who.name;
  const out=document.createElement('button');out.type='button';out.className='logout-link';out.textContent='Log out';
  out.onclick=async()=>{try{await fetch('/logout',{method:'POST',headers:{Authorization:'Bearer '+token}})}finally{again()}};
  badge.append(label,out);el('who').append(badge);el('app').hidden=false;ready(who.role);
}
async function api(url,opts={}){
  // Stop background polling after the first 401. Otherwise a stale page can
  // keep sending unauthorized requests and flood the append-only audit trail.
  if(authExpired)throw new Error('Please sign in again.');
  const r=await fetch(url,{...opts,headers:{...(opts.headers||{}),Authorization:'Bearer '+token}});
  if(r.status===401){
    authExpired=true;
    again('Your session has expired. Please sign in again.');
    throw new Error('Please sign in again.');
  }
  return r;
}
function start(roles,ready){
  again=msg=>showLogin(roles,ready,msg);
  try{who=JSON.parse(sessionStorage.getItem('w'))}catch{}
  if(token&&who&&roles.includes(who.role))enter(roles,ready);else again();
}
