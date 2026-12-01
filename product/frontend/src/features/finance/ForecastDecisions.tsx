import { CalendarDays, ChevronLeft, Clock3 } from 'lucide-react'
import { useState } from 'react'
import { displayMoney } from './financialFacts'
import type { Api } from './financialFacts'
import { Pagination, QueryStatus, useResource } from './WorkspaceControls'
import type { Page } from './WorkspaceControls'

export const ENGINE_DECISIONS = '/api/v1/engine-decisions'
export const statuses = { affordable_now: 'Affordable now', affordable_later: 'Affordable later', not_affordable: 'Not affordable in this planning period' }
export type ForecastSummary = {
  id: string; evaluatedAt: string; contractVersion: string; engineVersion: string; capability: string; inputFingerprint: string
  purchase: { item_name: string; requested_amount: string; request_date: string; desired_completion_date: string; planning_goal?: string }
  result: {
    forecast_end_date: string; warnings: string[]; limitations: string[]
    planner?: { choice: 'earliest' | 'deadline' | 'defer'; payment_date?: string; source: 'llm' | 'offline' }
    decision: { currency: string; amount_safe_to_pay: string; affordability_status: keyof typeof statuses
      earliest_date_for_full_payment?: string; completes_by_deadline: boolean; decision_explanation: string
      payment_plan?: { date: string; amount: string }[] }
  }
}
type SavedSnapshot = {
  profile: { home_currency: string; current_available_balance: string; minimum_balance_to_keep: string; balance_as_of_date: string; balance_basis: string }
  coverage: { expected_debits_complete_through: string; confirmed_by_user: boolean; same_day_cash_flow_ordering?: string }
  events: { event_id: string; description: string; direction: string; amount: string; currency: string; settlement_date: string
    cash_state: string; confirmation: string; included_in_opening_balance: boolean; income_kind?: string }[]
}
export type ForecastDetail = { summary: ForecastSummary; snapshot: SavedSnapshot }
export type Evaluation = { outcome: string; fields?: { path: string; reason: string }[]; decision: ForecastDetail | null }
const assumptions: Record<string, string> = {
  same_day_debits_before_credits: 'Same-day debits are checked before credits.',
  same_day_flows_netted_as_confirmed: 'Same-day credits may cover debits regardless of settlement timing, as you confirmed.',
  supplied_data_only: 'Uses recorded financial information and confirmed upcoming expenses.',
  no_recurrence_inference: 'Recurring cash movements are included when recorded.',
  full_payment_only: 'Checks full payments only.',
  ai_plan_unavailable: 'The rule-based recommendation was used because the AI response could not be verified.',
  baseline_reserve_breach: 'Your savings may fall below your protected amount.',
  desired_completion_date_not_met: 'No eligible payment plan meets the deadline.',
  unsupported_future_income_excluded_until_settled: 'Some expected income was excluded until it settles.',
  unsettled_or_unconfirmed_credit_excluded: 'Unsettled or unconfirmed income was excluded.',
  same_day_or_overdue_debits_reserved: 'Open debits due by the balance date were reserved immediately.',
  non_spendable_events_excluded: 'Cancelled, failed or other non-spendable activity was excluded.',
  events_beyond_horizon_excluded: 'Records after the planning period are excluded.',
}
const important = new Set(['baseline_reserve_breach','unsupported_future_income_excluded_until_settled',
  'unsettled_or_unconfirmed_credit_excluded','same_day_flows_netted_as_confirmed'])
const preference: Record<string,string> = {
  earliest: 'Buy as soon as I can afford it', flexibility: 'Keep my money available until the deadline', defer: 'Prefer to defer this purchase',
}
const explain = (code: string) => assumptions[code] ?? code.replaceAll('_', ' ')

export function ForecastResult({ summary, archived = false }: { summary: ForecastSummary; archived?: boolean }) {
  const { decision, planner, warnings, limitations } = summary.result
  const feasible = decision.completes_by_deadline
  const selected = feasible ? planner : undefined
  const fallback = warnings.includes('ai_plan_unavailable')
  const date = selected ? selected.payment_date : feasible ? decision.payment_plan?.[0]?.date ?? decision.earliest_date_for_full_payment : undefined
  const sameDate = date === decision.earliest_date_for_full_payment
  const explainNow = !archived && (feasible || !decision.earliest_date_for_full_payment) &&
    (!selected || (selected.choice !== 'defer' && sameDate))
  const critical = warnings.filter(code => important.has(code))
  const details = [...limitations, ...warnings.filter(code => !important.has(code) && code !== 'desired_completion_date_not_met')]
  return <article className="forecast-card" aria-label="Saved forecast decision">
    <header className="forecast-heading"><div><small>{archived ? 'Previous assessment' : 'Saved assessment'}</small>
      <h3>{summary.purchase.item_name}</h3></div><span className={'status-tag ' + decision.affordability_status}>{statuses[decision.affordability_status]}</span></header>
    <p className="muted">Assessed <time dateTime={summary.evaluatedAt}>{new Date(summary.evaluatedAt).toLocaleString()}</time> · Balance dated {summary.purchase.request_date}</p>
    {archived && <p className="form-feedback">This recommendation reflects your saved financial information. Review current essential expenses and run a new forecast before using it.</p>}
    <dl className="forecast-values">
      <div><dt>Purchase amount</dt><dd>{displayMoney(summary.purchase.requested_amount, decision.currency)}</dd></div>
      <div><dt>Safe to pay on the balance date</dt><dd>{displayMoney(decision.amount_safe_to_pay, decision.currency)}</dd></div>
      <div><dt>Earliest date you can buy</dt><dd>{decision.earliest_date_for_full_payment ?? 'None in this planning period'}</dd></div>
      <div><dt>Full payment feasible by deadline</dt><dd>{feasible ? 'Yes' : 'No'} <small>· {summary.purchase.desired_completion_date}</small></dd></div>
    </dl>
    {!feasible && <p className="forecast-warning"><strong>No eligible payment plan meets the deadline.</strong>
      {decision.earliest_date_for_full_payment && ' The later date is a conditional estimate.'}</p>}
    <p className="planner-status"><strong>{selected?.source === 'llm' ? 'AI-assisted recommendation' : 'Rule-based recommendation'}</strong>
      {fallback && <span> · AI fallback</span>}
      {selected?.choice === 'defer' ? ' · Defer this purchase. No payment date is recommended.'
        : date ? ' · ' + (archived ? 'Original recommended payment date: ' : 'Recommended payment date: ') + date + '.' : ''}</p>
    {fallback && <p className="muted">{explain('ai_plan_unavailable')}</p>}
    {explainNow && <p>{decision.decision_explanation.replace(/\btoday\b/gi, 'on the balance date')}</p>}
    {!explainNow && !archived && date &&
      <p>The recommended date meets your deadline and protects your reserve using the saved information.</p>}
    {!archived && selected?.choice === 'defer' &&
      <p>The forecast found a feasible date. Your preference is to leave the purchase unscheduled.</p>}
    {critical.length > 0 && <ul className="forecast-warning">{critical.map(code => <li key={code}>{explain(code)}</li>)}</ul>}
    <p className="muted">This assessment makes no payment.</p>
    <details className="form-details calculation-details"><summary>Calculation details</summary>
      <p>Planning period through {summary.result.forecast_end_date} · Contract {summary.contractVersion} · Engine {summary.engineVersion}</p>
      <ul>{details.map((code, index) => <li key={index}>{explain(code)}</li>)}</ul>
      {archived && <p>Saved calculation explanation: {decision.decision_explanation}</p>}
    </details>
  </article>
}

export function ForecastFailure({ message }: { message: string }) {
  return <p className="form-error" role="alert">Forecast unavailable: {message} Affordability is still unknown. Check forecast history before submitting again.</p>
}

export function ForecastHistory({ api }: { api: Api }) {
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(0)
  const params = new URLSearchParams({ page: String(page), size: '10', q: query, status })
  const forecasts = useResource<Page<ForecastSummary>>(api, ENGINE_DECISIONS + '/page?' + params)
  return <>
    <a className="back-link" href="/"><ChevronLeft size={16} />Dashboard</a>
    <header className="workspace-heading"><div><h1>Forecast history</h1><p className="muted">Revisit your saved purchase assessments.</p></div></header>
    <div className="list-controls"><label>Search assessments<input type="search" maxLength={160} value={query} onChange={e => { setQuery(e.target.value); setPage(0) }} /></label>
      <label>Affordability<select value={status} onChange={e => { setStatus(e.target.value); setPage(0) }}><option value="">All statuses</option>
        {Object.entries(statuses).map(([id,description]) => <option key={id} value={id}>{description}</option>)}</select></label>
      <span className="muted">Newest first</span></div>
    <QueryStatus loading={forecasts.loading} error={forecasts.error} retry={forecasts.reload} />
    {forecasts.value && <>
      {forecasts.value.items.length === 0 && <div className="empty-panel"><Clock3 size={26}/><h2>{query || status ? 'No matching assessments' : 'No saved assessments yet'}</h2>
        <p>{query || status ? 'Try another search or status.' : 'Check a purchase from your dashboard to save your first assessment.'}</p></div>}
      <div className="forecast-list">{forecasts.value.items.map(row => <article className="forecast-list-entry panel" key={row.id}>
        <div className="list-icon"><CalendarDays size={19} /></div><div><h2>{row.purchase.item_name}</h2>
          <p>{displayMoney(row.purchase.requested_amount, row.result.decision.currency)} · {statuses[row.result.decision.affordability_status]}</p>
          <small>{new Date(row.evaluatedAt).toLocaleString()}</small></div>
        <a className="button secondary" href={'/forecasts/' + row.id}>View assessment<span className="sr-only">{' for ' + row.purchase.item_name}</span></a>
      </article>)}</div>
      <Pagination data={forecasts.value} onPage={setPage} />
    </>}
  </>
}

export function ForecastDetailPage({ api, id }: { api: Api; id: string }) {
  const saved = useResource<ForecastDetail>(api, ENGINE_DECISIONS + '/' + encodeURIComponent(id))
  const result = saved.value
  const data = result?.snapshot
  return <>
    <a className="back-link" href="/forecasts"><ChevronLeft size={16} />Forecast history</a>
    <header className="workspace-heading"><h1>Previous assessment</h1></header>
    <QueryStatus loading={saved.loading} error={saved.error} retry={saved.reload} />
    {result && <ForecastResult summary={result.summary} archived />}
    {data && <section className="panel saved-facts">
      <h2>Financial information used</h2>
      <dl className="forecast-values">
        <div><dt>Saved balance</dt><dd>{displayMoney(data.profile.current_available_balance, data.profile.home_currency)}</dd></div>
        <div><dt>Protected reserve</dt><dd>{displayMoney(data.profile.minimum_balance_to_keep, data.profile.home_currency)}</dd></div>
        <div><dt>Last balance update</dt><dd>{data.profile.balance_as_of_date}</dd></div>
        <div><dt>Expenses confirmed through</dt><dd>{data.coverage.expected_debits_complete_through}</dd></div>
        <div><dt>Balance basis</dt><dd>{data.profile.balance_basis === 'settled_cash_excluding_unsettled_debits' ? 'Settled cash before pending debits' : data.profile.balance_basis}</dd></div>
        <div><dt>Purchase preference</dt><dd>{preference[result.summary.purchase.planning_goal ?? 'earliest']}</dd></div>
        <div><dt>Same-day cash ordering</dt><dd>{data.coverage.same_day_cash_flow_ordering === 'daily_netting_confirmed' ? 'Daily netting as confirmed' : 'Debits before credits'}</dd></div>
      </dl>
      <h3>Saved cash movements</h3>
      {data.events.length === 0 && <p className="muted">No cash movements were recorded for this assessment.</p>}
      {data.events.map(row => <div className="saved-event" key={row.event_id}><div><strong>{row.description}</strong>
        <p>{row.settlement_date} · {row.direction === 'credit' ? 'Income' : row.direction === 'debit' ? 'Outgoing' : 'Non-cash'}</p></div>
        <div><strong>{displayMoney(row.amount,row.currency)}</strong><p>{row.cash_state} · {row.confirmation}{row.income_kind && ' · ' + row.income_kind.replaceAll('_',' ')}
          {' · ' + (row.included_in_opening_balance ? 'Included in balance' : 'Outside observed balance')}</p></div></div>)}
    </section>}
  </>
}
