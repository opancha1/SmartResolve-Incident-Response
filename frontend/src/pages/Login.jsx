import {useState} from 'react';
import AuthLoading from '../components/AuthLoading';
import ThemeToggle from '../components/ThemeToggle';

const demoCredentials = __PRESENTATION_LOGIN__;

function initialForm(portal, mode) {
 const credentials = mode === 'login' ? demoCredentials?.[portal] : null;
 return {email: credentials?.email ?? '', password: credentials?.password ?? '', full_name: ''};
}

export default function Login({theme,onToggleTheme,initialPortal,onAuthenticate,signingIn}){
 const [portal,setPortal] = useState(initialPortal);
 const [mode,setMode] = useState('login');
 const [form,setForm] = useState(()=>initialForm(initialPortal,'login'));
 const [error,setError] = useState('');
 const [showPassword,setShowPassword] = useState(false);
 const operations = portal === 'operations';
 const registering = mode === 'register';
 const demoLogin = Boolean(demoCredentials?.[portal]) && !registering;

 function changeView(nextPortal,nextMode) {
  if (portal === nextPortal && mode === nextMode) return;
  setPortal(nextPortal);
  setMode(nextMode);
  if (demoCredentials) setForm(initialForm(nextPortal,nextMode));
  setShowPassword(false);
  setError('');
 }

 async function auth(event){
  event.preventDefault();
  if(signingIn)return;
  setShowPassword(false);
  setError('');
  try{await onAuthenticate(portal,mode,form)}
  catch(reason){setError(reason.message)}
 }

 if(signingIn)return <AuthLoading signingIn/>;
 return <div className="connect-shell">
  <div className={`connect-card login-card ${operations?'technician-login':''}`}>
   <div className="login-card-head">
    <div className="connect-brand">◈ SmartResolve <span>{operations?'Operations':'Connect'}</span></div>
    <ThemeToggle theme={theme} onToggle={onToggleTheme}/>
   </div>
   <div className="login-tabs" role="tablist" aria-label="Choose login portal">
    <button type="button" role="tab" aria-selected={!operations} className={!operations?'selected':''} onClick={()=>changeView('user','login')}>User Login</button>
    <button type="button" role="tab" aria-selected={operations} className={operations?'selected':''} onClick={()=>changeView('operations','login')}>Technician Login</button>
   </div>
   <p className="eyebrow">{operations?'SMARTRESOLVE OPERATIONS':'SMARTRESOLVE CONNECT'}</p>
   <h1>{operations?'Sign in to Technician Portal.':'Sign in to User Portal.'}</h1>
   <p>{operations?'Investigate incidents, manage tickets, and monitor campus IT operations.':'Get support, submit requests, and track your tickets.'}</p>
   {demoLogin&&<div className="login-demo-note"><strong>Presentation Demo Mode</strong><p>Demo credentials are automatically filled.</p></div>}
   <form className="form" onSubmit={auth}>
    {registering&&<label>Full name<input required minLength="2" value={form.full_name} onChange={e=>setForm({...form,full_name:e.target.value})}/></label>}
    <label>Email<input type="email" autoComplete="username" required value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></label>
    <div className="login-password">
     <label htmlFor="login-password">Password</label>
     <div className="login-password-row">
      <input id="login-password" type={showPassword?'text':'password'} autoComplete={registering?'new-password':'current-password'} required minLength={registering?10:1} value={form.password} onChange={e=>setForm({...form,password:e.target.value})}/>
      <button className="link-button" type="button" aria-controls="login-password" onClick={()=>setShowPassword(value=>!value)}>{showPassword?'Hide password':'Show password'}</button>
     </div>
    </div>
    <button>{registering?'Create user account':operations?'Sign in to Technician Portal':'Sign in to User Portal'}</button>
   </form>
   {error&&<p className="error-banner login-error" role="alert">{error}</p>}
   <p className="switch-auth">{operations?<>Technician access is provisioned by an administrator. <a href="/connect">Open Connect</a></>:<>
    {registering?'Already have an account?':'New to SmartResolve?'} <button type="button" className="link-button" onClick={()=>changeView('user',registering?'login':'register')}>{registering?'Sign in':'Register'}</button>
   </>}</p>
  </div>
 </div>;
}
