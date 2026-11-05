import { api } from './api'
import { useEffect, useState } from 'react'
import { ArrowUpRight, BadgeCheck, CalendarDays, Check, CircleHelp, Clock3, LogOut, PiggyBank, ShieldCheck, Sparkles, Wallet } from 'lucide-react'

import FinancialFacts from './FinancialFactsPanel'
import { FACTS, cents, displayMoney, fromCents } from './financialFacts'
import type { Profile, RecordItem } from './financialFacts'

type User = { id: number; email: string; displayName: string }
type Decision = { id: number; itemName: string; requestedAmount: number; safeToPayNow: number; status: string; recommendation: string; explanation: string; createdAt: string; currency: string }

const money = (amount: number, currency: string) => new Intl.NumberFormat(undefined, { style: 'currency', currency, maximumFractionDigits: 0 }).format(amount)

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [records, setRecords] = useState<RecordItem[]>([])
  const [decisions, setDecisions] = useState<Decision[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(() => new URLSearchParams(window.location.search).get('authError') === 'google' ? 'Google sign-in could not be completed. Try password login or a different Google account.' : '')
  const [notice, setNotice] = useState('')
  const [authMode, setAuthMode] = useState<'login' | 'register'>('register')
  const [showPassword, setShowPassword] = useState(false)
  const [verificationToken, setVerificationToken] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('verify-email') ?? '')
  const [verificationEmail, setVerificationEmail] = useState(() => sessionStorage.getItem('pendingVerificationEmail') ?? '')
  const [verificationCode, setVerificationCode] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [authSubmitting, setAuthSubmitting] = useState(false)
  const [otpPending, setOtpPending] = useState(false)
  const [loginCode, setLoginCode] = useState('')
  const [googleEnabled, setGoogleEnabled] = useState(false)
  const [authForm, setAuthForm] = useState({ email: '', password: '', displayName: '' })
  const [purchaseForm, setPurchaseForm] = useState({ itemName: '', amount: '' })

  async function loadDashboard() {
    const [nextProfile, nextRecords, nextDecisions] = await Promise.all([
      api<Profile>(`${FACTS}/profile`), api<RecordItem[]>(`${FACTS}/records`), api<Decision[]>('/api/decisions'),
    ])
    setProfile(nextProfile)
    setRecords(nextRecords)
    setDecisions(nextDecisions)
  }

  useEffect(() => {
    api<{ googleEnabled: boolean; otpPending: boolean }>('/api/auth/options').then(options => {
      setGoogleEnabled(options.googleEnabled)
      setOtpPending(options.otpPending)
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
    setAuthSubmitting(true)
    setLoginCode('')
    try {
      const path = authMode === 'register' ? '/api/auth/register' : '/api/auth/login'
      const body = authMode === 'register' ? authForm : { email: authForm.email, password: authForm.password }
      if (authMode === 'register') {
        const result = await api<{ message: string }>(path, { method: 'POST', body: JSON.stringify(body) })
        setNotice(result.message)
        beginEmailVerification(authForm.email.trim().toLowerCase())
        setAuthMode('login')
      } else {
        const result = await api<{ otpRequired?: boolean; verificationRequired?: boolean; email?: string; message: string }>(path, { method: 'POST', body: JSON.stringify(body) })
        if (result.verificationRequired) {
          beginEmailVerification(result.email ?? authForm.email.trim().toLowerCase())
          setOtpPending(false)
        } else {
          setOtpPending(result.otpRequired === true)
        }
        setNotice(result.message)
      }
      setShowPassword(false)
      setAuthForm(previous => ({ ...previous, password: '' }))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to sign in.') }
    finally { setAuthBusy(false); setAuthSubmitting(false) }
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

  async function checkPurchase(event: React.FormEvent) {
    event.preventDefault()
    setError('')
    try {
      await api<Decision>('/api/decisions/check', { method: 'POST', body: JSON.stringify({ itemName: purchaseForm.itemName, amount: purchaseForm.amount }) })
      setPurchaseForm({ itemName: '', amount: '' })
      await loadDashboard()
      setNotice('Purchase decision saved to your history.')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to check this purchase.') }
  }

  async function signOut() {
    try { await api('/api/auth/logout', { method: 'POST' }) } finally {
      setUser(null)
      setProfile(null)
      setRecords([])
      setDecisions([])
    }
  }

  if (loading) return <main className="loading"><span className="loader" />Loading your workspace</main>
  if (!user) return <main className="auth-shell">
    <section className="auth-aside">
      <div className="brand"><span className="brand-mark"><Wallet size={19} /></span><span>BUY / WAIT</span></div>
      <div className="aside-copy"><p className="eyebrow">PERSONAL FINANCE, WITH CONTEXT</p><h1>Make the next purchase a considered one.</h1><p>Keep your cash commitments in view before you decide what comes next.</p></div>
      <div className="aside-note"><ShieldCheck size={18} /> Your account is protected by an encrypted, server-managed session.</div>
    </section>
    <section className="auth-panel">
      <div className="auth-form-wrap">
        <p className="eyebrow">YOUR MONEY, YOUR CALL</p><h2>{authSubmitting && authMode === 'login' ? 'Please enter your 6-digit OTP' : authSubmitting ? 'Preparing your code' : verificationToken || verificationEmail ? 'Verify your email' : otpPending ? 'Please enter your 6-digit OTP' : authMode === 'register' ? 'Create your account' : 'Welcome back'}</h2>
        <p className="muted">A clearer view of what is safe to spend.</p>
        {notice && <p role="status">{notice}</p>}
        {authSubmitting && authMode === 'register' ? <div className="form-stack" role="status" aria-live="polite">
          <span className="loader" aria-hidden="true" />
          <p>Creating your account and sending your verification code.</p>
          <small>Email delivery can take a few seconds. Please keep this page open.</small>
        </div> : verificationToken ? <form className="form-stack" onSubmit={confirmEmail}>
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
        </form> : otpPending || (authSubmitting && authMode === 'login') ? <form className="form-stack" onSubmit={submitLoginCode}>
          <p role="status" aria-live="polite">{authSubmitting ? 'Checking your details and sending your code. You can enter it here as soon as it arrives.' : 'We sent a login code to your email. Enter it below to finish signing in. Check Spam if it has not arrived.'}</p>
          {authSubmitting && <span className="loader" aria-hidden="true" />}
          <label>Email login code<input autoFocus required type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={loginCode} onChange={e => setLoginCode(e.target.value.replace(/\D/g, ''))} /></label>
          <small>Use the six-digit code from your email. It expires in 5 minutes and allows five attempts.</small>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full" disabled={authBusy || !otpPending} type="submit">{authSubmitting ? 'Sending code…' : 'Verify and log in'}</button>
          <button className="button secondary" disabled={authBusy} type="button" onClick={() => { setOtpPending(false); setLoginCode(''); setError(''); setNotice(''); setAuthMode('login') }}>Back to login / request new code</button>
        </form> : <form className="form-stack" onSubmit={submitAuth}>
          {authMode === 'register' && <label>Your name<input required maxLength={120} autoComplete="name" value={authForm.displayName} onChange={e => setAuthForm({ ...authForm, displayName: e.target.value })} /></label>}
          <label>Email address<input required type="email" autoComplete="email" value={authForm.email} onChange={e => setAuthForm({ ...authForm, email: e.target.value })} /></label>
          <label>Password<input required type={showPassword ? 'text' : 'password'} minLength={authMode === 'register' ? 12 : 1} maxLength={128} autoComplete={authMode === 'register' ? 'new-password' : 'current-password'} value={authForm.password} onChange={e => setAuthForm({ ...authForm, password: e.target.value })} />{authMode === 'register' && <small>Use at least 12 characters.</small>}</label>
          <label className="check-label"><input type="checkbox" checked={showPassword} onChange={e => setShowPassword(e.target.checked)} />Show password</label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full" disabled={authBusy} type="submit">{authBusy ? 'Please wait…' : authMode === 'register' ? 'Create account' : 'Log in'}<ArrowUpRight size={16} /></button>
        </form>}
        {!authSubmitting && !verificationToken && !verificationEmail && !otpPending && <>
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
  const upcomingBills = upcoming.filter(record => record.kind !== 'INCOME').reduce((sum, record) => sum + cents(record.amount), 0n)
  const remaining = cents(profile?.currentBalance ?? '0') - cents(profile?.minimumReserve ?? '0') - upcomingBills
  const safe = fromCents(remaining > 0n ? remaining : 0n)
  const recent = decisions.slice(0, 5)

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><Wallet size={19} /></span><span>BUY / WAIT</span></div>
      <div className="workspace-tag"><span className="online-dot" /> FINANCIAL OVERVIEW</div>
      <nav><a className="nav-item active" href="#overview"><Wallet size={17} />Overview</a><a className="nav-item" href="#records"><CalendarDays size={17} />Commitments</a><a className="nav-item" href="#decisions"><Clock3 size={17} />Legacy decision history</a></nav>
      <div className="sidebar-bottom"><div className="profile-mini"><div className="avatar">{user.displayName.slice(0, 1).toUpperCase()}</div><div><strong>{user.displayName}</strong><span>{user.email}</span></div></div><button className="signout" onClick={signOut} title="Sign out"><LogOut size={16} /></button></div>
    </aside>

    <main className="main-content" id="overview">
      <header className="topbar"><div><span className="crumb">Workspace</span><span className="crumb-sep">/</span><strong>Overview</strong></div><div className="topbar-right"><span className="private-label"><ShieldCheck size={15} /> PRIVATE WORKSPACE</span><button className="icon-button" onClick={() => setNotice('Amounts are based on the balance, reserve, and upcoming commitments you entered.')} title="About these numbers"><CircleHelp size={17} /></button></div></header>
      <div className="page-wrap">
        <section className="welcome-row"><div><p className="eyebrow">YOUR MONEY AT A GLANCE</p><h1>Good to see you, {user.displayName.split(' ')[0]}.</h1><p className="muted">A practical snapshot of your balance and planned spending.</p></div><div className="date-stamp"><CalendarDays size={16} /> TODAY <strong>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date())}</strong></div></section>
        {(error || notice) && <div className={error ? 'toast error' : 'toast'} role={error ? 'alert' : 'status'}>{error || notice}<button onClick={() => { setError(''); setNotice('') }}>Dismiss</button></div>}

        <section className="metrics" aria-label="Financial summary">
          <article className="metric balance-metric"><div className="metric-head"><span>Current balance</span><Wallet size={17} /></div><strong>{displayMoney(profile?.currentBalance ?? '0', currency)}</strong><small>Last updated from your profile</small></article>
          <article className="metric"><div className="metric-head"><span>Listed-bill remainder</span><BadgeCheck size={17} /></div><strong>{displayMoney(safe, currency)}</strong><small>Simple summary; not a forecast or readiness result</small></article>
          <article className="metric"><div className="metric-head"><span>Protected reserve</span><PiggyBank size={17} /></div><strong>{displayMoney(profile?.minimumReserve ?? '0', currency)}</strong><small>Minimum balance you want to keep</small></article>
          <article className="metric"><div className="metric-head"><span>Upcoming commitments</span><Clock3 size={17} /></div><strong>{displayMoney(fromCents(upcomingBills), currency)}</strong><small>{upcoming.filter(record => record.kind !== 'INCOME').length} planned outflow{upcoming.filter(record => record.kind !== 'INCOME').length === 1 ? '' : 's'}</small></article>
        </section>

        <section className="work-grid">
          <article className="panel purchase-panel">
            <div className="panel-heading"><div><p className="eyebrow">LEGACY BALANCE CHECK</p><h2>Current-balance check</h2></div><span className="heading-icon"><Sparkles size={18} /></span></div>
            <p className="panel-intro">Check a purchase against your current balance, reserve, and upcoming bills.</p>
            <form className="form-stack compact" onSubmit={checkPurchase}>
              <label>What are you considering?<input required maxLength={160} placeholder="e.g. New laptop" value={purchaseForm.itemName} onChange={e => setPurchaseForm({ ...purchaseForm, itemName: e.target.value })} /></label>
              <label>Price <span className="input-currency">{currency}</span><input required min="0.01" step="0.01" type="number" placeholder="0.00" value={purchaseForm.amount} onChange={e => setPurchaseForm({ ...purchaseForm, amount: e.target.value })} /></label>
              <button className="button primary" type="submit">Check purchase<ArrowUpRight size={16} /></button>
            </form>
          </article>

        </section>

        {profile && <FinancialFacts profile={profile} records={records} api={api} refresh={loadDashboard} />}
        <section className="bottom-grid">
          <article className="panel history-panel" id="decisions">
            <div className="panel-heading"><div><p className="eyebrow">YOUR CALLS</p><h2>Legacy decision history</h2></div><span className="count-pill">{decisions.length}</span></div>
            <div className="history-list">
              {recent.length === 0 ? <div className="empty-state"><CircleHelp size={20} /><span>Your saved purchase checks will appear here.</span></div> : recent.map(decision => <div className="decision-row" key={decision.id}>
                <div className={`decision-badge ${decision.recommendation.toLowerCase()}`}>{decision.recommendation === 'PAY_NOW' ? <Check size={16} /> : <Clock3 size={16} />}</div>
                <div className="decision-info"><strong>{decision.itemName}</strong><span>{money(decision.requestedAmount, decision.currency)} · {decision.recommendation.replace('_', ' ').toLowerCase()}</span><small>{decision.explanation}</small></div>
              </div>)}
            </div>
            <div className="release-note"><span className="release-dot" /> Payment-plan comparison arrives in Release 2</div>
          </article>
        </section>
        <footer className="page-foot"><span>BUY / WAIT</span><span>Release 1 · Current-balance decision model</span><span>Private by design</span></footer>
      </div>
    </main>
  </div>
}
