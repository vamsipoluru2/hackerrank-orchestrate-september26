import { useState } from 'react'
import { ArrowRight, CalendarDays, Clock3, List, LogOut, PiggyBank, ShieldCheck, ShoppingBag, Wallet } from 'lucide-react'
import { BalanceDialog, CoverageDialog, PurchaseDialog, coverageLabel } from './FinancialFactsPanel'
import { FinancialRecordsPage, RECORDS, UpcomingAmounts } from './FinancialRecordsPage'
import type { RecordSummary } from './FinancialRecordsPage'
import { ENGINE_DECISIONS, ForecastDetailPage, ForecastHistory, ForecastResult } from './ForecastDecisions'
import type { ForecastSummary } from './ForecastDecisions'
import { QueryStatus, useResource } from './WorkspaceControls'
import type { Page } from './WorkspaceControls'
import { FACTS, displayMoney } from './financialFacts'
import type { Api, Profile } from './financialFacts'
import './workspace.css'

type User = { id: number; email: string; displayName: string }
type Dialog = 'balance' | 'coverage' | 'purchase'

export default function Workspace({ user, api, onSignOut, message, error, dismiss }: {
  user: User; api: Api; onSignOut: () => void; message: string; error: string; dismiss: () => void
}) {
  const path = window.location.pathname.replace(/\/$/, '') || '/'
  const detail = /^\/forecasts\/([a-fA-F0-9-]{36})$/.exec(path)
  const home = path === '/'
  const records = path === '/records'
  const history = path === '/forecasts' || !!detail
  const profile = useResource<Profile>(api, home || records ? FACTS + '/profile' : null)
  const summary = useResource<RecordSummary>(api, home || records ? RECORDS + '/summary' : null)
  const latest = useResource<Page<ForecastSummary>>(api, home ? ENGINE_DECISIONS + '/page?page=0&size=10' : null)
  const [savedProfile, setSavedProfile] = useState<Profile | null>(null)
  const [savedForecast, setSavedForecast] = useState<ForecastSummary | null>(null)
  const [modal, setModal] = useState<Dialog | null>(() => {
    const requested = new URLSearchParams(window.location.search).get('setup')
    return home && (requested === 'balance' || requested === 'coverage') ? requested : null
  })
  const [notice, setNotice] = useState('')
  const currentProfile = savedProfile ?? profile.value ?? null
  const currentForecast = savedForecast ?? latest.value?.items[0]
  const balanceIsSaved = currentProfile?.financialProfileConfirmed === true
  const coverage = coverageLabel(currentProfile)
  const title = records ? 'Financial records' : history ? 'Forecast history' : 'Overview'

  function close() {
    setModal(null)
    if (new URLSearchParams(window.location.search).has('setup')) window.history.replaceState(null, '', '/')
  }
  function afterProfile(next: Profile, text: string) {
    setSavedProfile(next); setNotice(text); close()
  }

  return <div className="app-shell consumer-workspace">
    <aside className="sidebar">
      <a href="/" className="brand workspace-brand"><span className="brand-mark"><Wallet size={19}/></span><span>BUY / WAIT</span></a>
      <nav aria-label="Workspace">
        <a className={'nav-item' + (home ? ' active' : '')} aria-current={home ? 'page' : undefined} href="/"><Wallet size={17}/>Overview</a>
        <a className={'nav-item' + (records ? ' active' : '')} aria-current={records ? 'page' : undefined} href="/records"><List size={17}/>Financial records</a>
        <a className={'nav-item' + (history ? ' active' : '')} aria-current={history ? 'page' : undefined} href="/forecasts"><Clock3 size={17}/>Forecast history</a>
      </nav>
      <div className="sidebar-bottom"><div className="profile-mini"><div className="avatar">{user.displayName.slice(0,1).toUpperCase()}</div>
        <div><strong>{user.displayName}</strong><span>{user.email}</span></div></div>
        <button className="signout" onClick={onSignOut} aria-label="Sign out" title="Sign out"><LogOut size={17}/></button></div>
    </aside>
    <main className="main-content">
      <header className="topbar"><div><span className="crumb">Workspace</span><span className="crumb-sep">/</span><strong>{title}</strong></div>
        <div className="topbar-right"><span className="private-label"><ShieldCheck size={16}/> Private workspace</span>
          <button type="button" className="icon-button mobile-signout" onClick={onSignOut} aria-label="Sign out" title="Sign out"><LogOut size={18}/></button></div></header>
      <div className="page-wrap">
        {(error || message || notice) && <div className={error ? 'toast error' : 'toast'} role={error ? 'alert' : 'status'}>{error || notice || message}
          <button onClick={() => { dismiss(); setNotice('') }}>Dismiss</button></div>}
        {(home || records) && <QueryStatus loading={profile.loading} error={profile.error} retry={profile.reload} />}
        {home && <>
          <section className="workspace-heading dashboard-heading">
            <div><p className="eyebrow">YOUR MONEY AT A GLANCE</p><h1 data-route-focus tabIndex={-1}>Good to see you, {user.displayName.split(' ')[0]}.</h1>
              <p className="muted">See what’s coming up and check a purchase before you commit.</p></div>
          </section>
          <section className="metrics" aria-label="Financial summary">
            <article className="metric balance-metric"><div className="metric-head"><span>Current balance</span><Wallet size={18}/></div>
              <strong>{balanceIsSaved ? displayMoney(currentProfile.currentBalance, currentProfile.homeCurrency) : '—'}</strong>
              <small>{balanceIsSaved ? 'Last balance update · ' + currentProfile.balanceAsOfDate : 'Set your balance to get started'}</small></article>
            <article className="metric"><div className="metric-head"><span>Protected reserve</span><PiggyBank size={18}/></div>
              <strong>{balanceIsSaved ? displayMoney(currentProfile.minimumReserve, currentProfile.homeCurrency) : '—'}</strong><small>Money you want to keep untouched</small></article>
            <article className="metric"><div className="metric-head"><span>Upcoming commitments</span><CalendarDays size={18}/></div>
              {summary.value ? <UpcomingAmounts summary={summary.value} income={false} /> : <strong>—</strong>}
              <small>Upcoming bills and expense records</small></article>
          </section>
          {summary.error && <QueryStatus loading={false} error={summary.error} retry={summary.reload} />}
          <section className="dashboard-section" aria-labelledby="manage-heading"><header className="section-heading"><h2 id="manage-heading">Manage your finances</h2></header>
            <div className="action-tiles">
              <button type="button" className="action-tile main-action" onClick={() => setModal('purchase')} disabled={profile.loading}>
                <span className="action-icon"><ShoppingBag size={21}/></span><strong>Can I buy this?</strong><span>Check what fits your budget.</span><ArrowRight className="tile-arrow" size={17}/></button>
              <button type="button" className="action-tile" onClick={() => setModal('balance')} disabled={profile.loading}>
                <span className="action-icon"><PiggyBank size={21}/></span><strong>Balance &amp; reserve</strong><span>Update your balance and protected money.</span><ArrowRight className="tile-arrow" size={17}/></button>
              <a className="action-tile" href="/records"><span className="action-icon"><List size={21}/></span><strong>Financial records</strong>
                <span>Manage income, bills and expenses.</span><ArrowRight className="tile-arrow" size={17}/></a>
              <button type="button" className="action-tile" onClick={() => setModal('coverage')} disabled={profile.loading}>
                <span className="action-icon"><ShieldCheck size={21}/></span><strong>Expense coverage</strong><span>Review upcoming essentials.</span>
                <small className={'status-tag ' + (coverage === 'Confirmed' ? 'affordable_now' : 'affordable_later')}>{profile.loading ? 'Loading…' : coverage}</small>
                <ArrowRight className="tile-arrow" size={17}/></button>
              <a className="action-tile" href="/forecasts"><span className="action-icon"><Clock3 size={21}/></span><strong>Forecast history</strong>
                <span>Revisit your previous assessments.</span><ArrowRight className="tile-arrow" size={17}/></a>
            </div>
          </section>
          <section className="dashboard-section" aria-labelledby="latest-heading"><header className="section-heading"><h2 id="latest-heading">Latest purchase assessment</h2>
            {currentForecast && <a className="back-link" href={'/forecasts/' + currentForecast.id}>View saved details <ArrowRight size={15}/></a>}</header>
            {currentForecast ? <ForecastResult summary={currentForecast} archived={!savedForecast} /> : <>
              <QueryStatus loading={latest.loading} error={latest.error} retry={latest.reload} />
              {latest.value && <div className="empty-panel"><ShoppingBag size={25}/><h3>No purchase assessments yet</h3>
                <p>Check a purchase to see what fits your budget and when.</p></div>}
            </>}
          </section>
          {!profile.loading && modal === 'balance' && <BalanceDialog key="balance" profile={currentProfile} api={api} onClose={close} onSave={afterProfile} />}
          {!profile.loading && modal === 'coverage' && <CoverageDialog key="coverage" profile={currentProfile} api={api} onClose={close} onSave={afterProfile} />}
          {!profile.loading && modal === 'purchase' && <PurchaseDialog key="purchase" profile={currentProfile} api={api} onClose={close} onCorrect={setModal}
            onSave={forecast => { setSavedForecast(forecast.summary); setNotice('Assessment saved.'); close() }} />}
        </>}
        {records && <FinancialRecordsPage api={api} profile={currentProfile} summary={summary.value} summaryError={summary.error} retrySummary={summary.reload}
          refresh={() => { profile.reload(); summary.reload() }} />}
        {path === '/forecasts' && <ForecastHistory api={api} />}
        {detail && <ForecastDetailPage api={api} id={detail[1]} />}
        {!home && !records && !history && <div className="empty-panel"><h1>Page unavailable</h1><a className="button secondary" href="/">Return to dashboard</a></div>}
      </div>
    </main>
  </div>
}
