import { api, SESSION_EXPIRED } from './services/api'
import { useEffect, useState } from 'react'
import { ArrowUpRight, CalendarDays, CircleHelp, Clock3, LogOut, PiggyBank, ShieldCheck, Wallet } from 'lucide-react'

import FinancialFacts from './features/finance/FinancialFactsPanel'
import Landing from './features/landing/Landing'
import { FACTS, cents, displayMoney, fromCents } from './features/finance/financialFacts'
import type { Profile, RecordItem } from './features/finance/financialFacts'

type User = { id: number; email: string; displayName: string }
export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [records, setRecords] = useState<RecordItem[]>([])
  const [authVisible, setAuthVisible] = useState(() => new URLSearchParams(window.location.search).has('authError'))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(() => new URLSearchParams(window.location.search).get('authError') === 'google' ? 'Google sign-in could not be completed. Try password login or a different Google account.' : '')
  const [notice, setNotice] = useState('')
  const [authMode, setAuthMode] = useState<'login' | 'register'>('register')
  const [showPassword, setShowPassword] = useState(false)
  const [verificationToken, setVerificationToken] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('verify-email') ?? '')
  const [verificationEmail, setVerificationEmail] = useState(() => sessionStorage.getItem('pendingVerificationEmail') ?? '')
  const [verificationCode, setVerificationCode] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [otpPending, setOtpPending] = useState(false)
  const [loginCode, setLoginCode] = useState('')
  const [googleEnabled, setGoogleEnabled] = useState(false)
  const [authForm, setAuthForm] = useState({ email: '', password: '', displayName: '' })

  useEffect(() => {
    function sessionExpired() {
      setUser(null)
      setProfile(null)
      setRecords([])
      setAuthMode('login')
      setAuthVisible(true)
      setOtpPending(false)
      setNotice('')
      setError('Your session expired. Sign in again to continue.')
    }
    window.addEventListener(SESSION_EXPIRED, sessionExpired)
    return () => window.removeEventListener(SESSION_EXPIRED, sessionExpired)
  }, [])

  async function loadDashboard() {
    const [nextProfile, nextRecords] = await Promise.all([
      api<Profile>(`${FACTS}/profile`), api<RecordItem[]>(`${FACTS}/records`),
    ])
    setProfile(nextProfile)
    setRecords(nextRecords)
  }

  useEffect(() => {
    api<{ googleEnabled: boolean; otpPending: boolean; emailCodesEnabled?: boolean }>('/api/auth/options').then(options => {
      setGoogleEnabled(options.googleEnabled)
      setOtpPending(options.emailCodesEnabled !== false && options.otpPending)
      if (options.emailCodesEnabled === false) {
        sessionStorage.removeItem('pendingVerificationEmail')
        setVerificationEmail('')
        setVerificationToken('')
      }
    }).catch(() => setGoogleEnabled(false))
    if (new URLSearchParams(window.location.search).has('authError')) {
      window.history.replaceState(null, '', window.location.pathname + window.location.hash)
    }
    if (verificationToken) {
      window.history.replaceState(null, '', window.location.pathname + window.location.search)
      setLoading(false)
      return
    }
    api<User>('/api/auth/me').then(async nextUser => {
      setUser(nextUser)
      await loadDashboard()
    }).catch(() => setUser(null)).finally(() => setLoading(false))
  }, [])

  async function submitAuth(event: React.FormEvent) {
    event.preventDefault()
    setError('')
    setNotice('')
    setAuthBusy(true)
    setLoginCode('')
    try {
      const path = authMode === 'register' ? '/api/auth/register' : '/api/auth/login'
      const body = authMode === 'register' ? authForm : { email: authForm.email, password: authForm.password }
      if (authMode === 'register') {
        const result = await api<{ message: string; verificationRequired?: boolean }>(path, { method: 'POST', body: JSON.stringify(body) })
        setNotice(result.message)
        if (result.verificationRequired !== false) beginEmailVerification(authForm.email.trim().toLowerCase())
        setAuthMode('login')
      } else {
        const result = await api<{ otpRequired?: boolean; verificationRequired?: boolean; email?: string; message?: string; id?: number; displayName?: string }>(path, { method: 'POST', body: JSON.stringify(body) })
        if (result.verificationRequired) {
          beginEmailVerification(result.email ?? authForm.email.trim().toLowerCase())
          setOtpPending(false)
        } else if (result.otpRequired) {
          setOtpPending(result.otpRequired === true)
        } else if (typeof result.id === 'number' && result.email && result.displayName) {
          setUser({ id: result.id, email: result.email, displayName: result.displayName })
          await loadDashboard()
        } else {
          throw new Error('Could not establish your session.')
        }
        setNotice(result.message ?? '')
      }
      setShowPassword(false)
      setAuthForm(previous => ({ ...previous, password: '' }))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to sign in.') }
    finally { setAuthBusy(false) }
  }

  function beginEmailVerification(email: string) {
    sessionStorage.setItem('pendingVerificationEmail', email)
    setVerificationEmail(email)
    setVerificationCode('')
  }

  function leaveEmailVerification() {
    sessionStorage.removeItem('pendingVerificationEmail')
    setVerificationEmail('')
    setVerificationCode('')
    setAuthMode('login')
    setError('')
    setNotice('')
  }

  async function submitVerificationCode(event: React.FormEvent) {
    event.preventDefault()
    setError('')
    setAuthBusy(true)
    try {
      const result = await api<{ message: string }>('/api/auth/verify-email/otp', {
        method: 'POST', body: JSON.stringify({ email: verificationEmail, code: verificationCode }),
      })
      setAuthForm(previous => ({ ...previous, email: verificationEmail, password: '' }))
      leaveEmailVerification()
      setNotice(result.message)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to verify email code.') }
    finally { setAuthBusy(false) }
  }

  async function submitLoginCode(event: React.FormEvent) {
    event.preventDefault()
    if (!otpPending || authBusy) return
    setError('')
    setAuthBusy(true)
    try {
      const nextUser = await api<User>('/api/auth/login/otp', { method: 'POST', body: JSON.stringify({ code: loginCode }) })
      setUser(nextUser)
      setOtpPending(false)
      setLoginCode('')
      setNotice('')
      await loadDashboard()
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to verify login code.') }
    finally { setAuthBusy(false) }
  }

  async function confirmEmail(event: React.FormEvent) {
    event.preventDefault()
    setError('')
    setAuthBusy(true)
    try {
      const result = await api<{ message: string }>('/api/auth/verify-email', { method: 'POST', body: JSON.stringify({ token: verificationToken }) })
      setVerificationToken('')
      setAuthMode('login')
      setNotice(result.message)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to verify email.') }
    finally { setAuthBusy(false) }
  }

  async function resendVerification() {
    setError('')
    setNotice('')
    const email = (verificationEmail || authForm.email).trim().toLowerCase()
    if (!email) { setError('Enter your email address first.'); return }
    setAuthBusy(true)
    try {
      const result = await api<{ message: string }>('/api/auth/resend-verification', { method: 'POST', body: JSON.stringify({ email }) })
      beginEmailVerification(email)
      setNotice(result.message)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to send verification email.') }
    finally { setAuthBusy(false) }
  }

  async function signOut() {
    try {
      await api('/api/auth/logout', { method: 'POST' })
      setUser(null)
      setProfile(null)
      setRecords([])
      setAuthVisible(false)
    } catch { setError('Could not confirm sign-out. Try again.') }
  }

  if (loading) return <main className="loading"><span className="loader" />Loading your workspace</main>
  if (!user && !authVisible && !verificationToken && !verificationEmail && !otpPending) return <Landing onAuth={mode => {
    setAuthMode(mode); setAuthVisible(true); setError(''); setNotice('')
    window.scrollTo(0, 0)
  }} />
  if (!user) return <main className="auth-shell">
    <section className="auth-aside">
      <div className="brand"><span className="brand-mark"><Wallet size={19} /></span><span>BUY / WAIT</span></div>
      <div className="aside-copy"><p className="eyebrow">PERSONAL FINANCE, WITH CONTEXT</p><h1>Make the next purchase a considered one.</h1><p>Keep your cash commitments in view before you decide what comes next.</p></div>
      <div className="aside-note"><ShieldCheck size={18} /> Your planning workspace is tied to your account.</div>
    </section>
    <section className="auth-panel">
      <div className="auth-form-wrap">
        <button className="button secondary" type="button" onClick={() => { setAuthVisible(false); setOtpPending(false); setVerificationToken(''); leaveEmailVerification() }}>Product home</button>
        <p className="eyebrow">YOUR MONEY, YOUR CALL</p><h2>{verificationToken || verificationEmail ? 'Verify your email' : otpPending ? 'Please enter your 6-digit OTP' : authMode === 'register' ? 'Create your account' : 'Welcome back'}</h2>
        <p className="muted">A clearer view of what is safe to spend.</p>
        {notice && <p role="status">{notice}</p>}
        {verificationToken ? <form className="form-stack" onSubmit={confirmEmail}>
          <p>Confirm your email address to finish setting up your account.</p>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full" disabled={authBusy} type="submit">Confirm email</button>
          <button className="button secondary" type="button" disabled={authBusy} onClick={() => { setVerificationToken(''); setAuthMode('login'); setError('') }}>Back to login</button>
        </form> : verificationEmail ? <form className="form-stack" onSubmit={submitVerificationCode}>
          <p>Enter the account verification code sent to {verificationEmail}. You only verify your email once.</p>
          <label>Account verification code<input autoFocus required type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={verificationCode} onChange={e => setVerificationCode(e.target.value.replace(/\D/g, ''))} /></label>
          <small>The code expires in 5 minutes and allows five attempts. A new code replaces the previous one.</small>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full" disabled={authBusy} type="submit">Verify email</button>
          <button className="button secondary" disabled={authBusy} type="button" onClick={resendVerification}>Resend verification code</button>
          <button className="button secondary" disabled={authBusy} type="button" onClick={leaveEmailVerification}>Back to login</button>
        </form> : otpPending ? <form className="form-stack" onSubmit={submitLoginCode}>
          <p>We sent a login code to your email. Enter it below to finish signing in. Check Spam if it has not arrived.</p>
          <label>Email login code<input autoFocus required type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={loginCode} onChange={e => setLoginCode(e.target.value.replace(/\D/g, ''))} /></label>
          <small>Use the six-digit code from your email. It expires in 5 minutes and allows five attempts.</small>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full" disabled={authBusy} type="submit">Verify and log in</button>
          <button className="button secondary" disabled={authBusy} type="button" onClick={() => { setOtpPending(false); setLoginCode(''); setError(''); setNotice(''); setAuthMode('login') }}>Back to login / request new code</button>
        </form> : <form className="form-stack" onSubmit={submitAuth}>
          {authMode === 'register' && <label>Your name<input required maxLength={120} autoComplete="name" value={authForm.displayName} onChange={e => setAuthForm({ ...authForm, displayName: e.target.value })} /></label>}
          <label>Email address<input required type="email" autoComplete="email" value={authForm.email} onChange={e => setAuthForm({ ...authForm, email: e.target.value })} /></label>
          <label>Password<input required type={showPassword ? 'text' : 'password'} minLength={authMode === 'register' ? 12 : 1} maxLength={128} autoComplete={authMode === 'register' ? 'new-password' : 'current-password'} value={authForm.password} onChange={e => setAuthForm({ ...authForm, password: e.target.value })} />{authMode === 'register' && <small>Use at least 12 characters.</small>}</label>
          <label className="check-label"><input type="checkbox" checked={showPassword} onChange={e => setShowPassword(e.target.checked)} />Show password</label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full" disabled={authBusy} type="submit">{authBusy ? 'Please wait…' : authMode === 'register' ? 'Create account' : 'Log in'}<ArrowUpRight size={16} /></button>
        </form>}
        {!authBusy && !verificationToken && !verificationEmail && !otpPending && <>
          <p className="auth-switch">{authMode === 'register' ? 'Already have an account?' : 'New to Buy or Wait?'} <button disabled={authBusy} onClick={() => { setError(''); setNotice(''); setShowPassword(false); setAuthMode(authMode === 'register' ? 'login' : 'register') }}>{authMode === 'register' ? 'Log in' : 'Create account'}</button></p>
          {googleEnabled ? <a className="button secondary full" href="/api/oauth2/authorization/google">Continue with Google</a> : <>
            <button className="button secondary full" type="button" disabled aria-describedby="google-unavailable">Continue with Google</button>
            <p id="google-unavailable" className="auth-switch">Google sign-in is currently unavailable. Please use email login.</p>
          </>}
        </>}
      </div>
      <footer>BUY / WAIT <span>PRIVATE BY DESIGN</span></footer>
    </section>
  </main>

  const currency = profile?.homeCurrency ?? 'INR'
  const upcoming = records.filter(record => record.status === 'UPCOMING')
  const upcomingBills = upcoming.filter(record => record.kind !== 'INCOME').reduce((total, record) => total + cents(record.amount), 0n)

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><Wallet size={19} /></span><span>BUY / WAIT</span></div>
      <div className="workspace-tag"><span className="online-dot" /> FINANCIAL OVERVIEW</div>
      <nav><a className="nav-item active" href="#overview"><Wallet size={17} />Overview</a><a className="nav-item" href="#records"><CalendarDays size={17} />Commitments</a><a className="nav-item" href="#forecast-history"><Clock3 size={17} />Forecast history</a></nav>
      <div className="sidebar-bottom"><div className="profile-mini"><div className="avatar">{user.displayName.slice(0, 1).toUpperCase()}</div><div><strong>{user.displayName}</strong><span>{user.email}</span></div></div><button className="signout" onClick={signOut} title="Sign out"><LogOut size={16} /></button></div>
    </aside>

    <main className="main-content" id="overview">
      <header className="topbar"><div><span className="crumb">Workspace</span><span className="crumb-sep">/</span><strong>Overview</strong></div><div className="topbar-right"><span className="private-label"><ShieldCheck size={15} /> PRIVATE WORKSPACE</span><button className="icon-button" onClick={() => setNotice('Amounts are based on the balance, reserve, and upcoming commitments you entered.')} title="About these numbers"><CircleHelp size={17} /></button></div></header>
      <div className="page-wrap">
        <section className="welcome-row"><div><p className="eyebrow">YOUR MONEY AT A GLANCE</p><h1>Good to see you, {user.displayName.split(' ')[0]}.</h1><p className="muted">A practical snapshot of your balance and planned spending.</p></div><div className="date-stamp"><CalendarDays size={16} /> TODAY <strong>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date())}</strong></div></section>
        {(error || notice) && <div className={error ? 'toast error' : 'toast'} role={error ? 'alert' : 'status'}>{error || notice}<button onClick={() => { setError(''); setNotice('') }}>Dismiss</button></div>}

        <section className="metrics" aria-label="Financial summary">
          <article className="metric balance-metric"><div className="metric-head"><span>Current balance</span><Wallet size={17} /></div><strong>{displayMoney(profile?.currentBalance ?? '0', currency)}</strong><small>Last updated from your profile</small></article>

          <article className="metric"><div className="metric-head"><span>Protected reserve</span><PiggyBank size={17} /></div><strong>{displayMoney(profile?.minimumReserve ?? '0', currency)}</strong><small>Minimum balance you want to keep</small></article>
          <article className="metric"><div className="metric-head"><span>Upcoming commitments</span><Clock3 size={17} /></div><strong>{displayMoney(fromCents(upcomingBills), currency)}</strong><small>{upcoming.filter(record => record.kind !== 'INCOME').length} planned outflow{upcoming.filter(record => record.kind !== 'INCOME').length === 1 ? '' : 's'}</small></article>
        </section>

        {profile && <FinancialFacts profile={profile} records={records} api={api} refresh={loadDashboard} />}
        <footer className="page-foot"><span>BUY / WAIT</span><span>Cash-flow planning</span><span>Private by design</span></footer>
      </div>
    </main>
  </div>
}
