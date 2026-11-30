import { useEffect, useState } from 'react'
import { displayMoney } from './financialFacts'
import type { Api } from './financialFacts'

export const ENGINE_DECISIONS = '/api/v1/engine-decisions'
export type ForecastSummary = {
  id: string; evaluatedAt: string; contractVersion: string; engineVersion: string; capability: string; inputFingerprint: string
  purchase: { item_name: string; requested_amount: string; request_date: string; desired_completion_date: string }
  result: {
    forecast_end_date: string; warnings: string[]; limitations: string[]
    planner?: { choice: 'earliest' | 'deadline' | 'defer'; payment_date?: string; source: 'llm' | 'offline' }
    decision: { currency: string; amount_safe_to_pay: string; affordability_status: 'affordable_now' | 'affordable_later' | 'not_affordable'
      earliest_date_for_full_payment?: string; completes_by_deadline: boolean; decision_explanation: string }
  }
}
export type ForecastDetail = { summary: ForecastSummary; snapshot: unknown }
export type Evaluation = { outcome: string; fields?: { path: string; reason: string }[]; decision: ForecastDetail | null }
const statuses = { affordable_now: 'Affordable now', affordable_later: 'Affordable later', not_affordable: 'Not affordable within this forecast' }
const assumptions: Record<string, string> = {
  same_day_debits_before_credits: 'Same-day debits are checked before credits conservatively.',
  same_day_flows_netted_as_confirmed: 'You opted into daily netting: same-day credits may cover same-day debits without intraday timing.',
  supplied_data_only: 'Uses only the financial facts supplied in this snapshot.',
  no_recurrence_inference: 'No recurring income or expense inference.',
  full_payment_only: 'Full payment now or later only; no installments or spending cuts.',
  ai_plan_unavailable: 'The AI planner was unavailable. The app used its verified forecast.',
}
export function ForecastResult({ summary, archived = false }: { summary: ForecastSummary; archived?: boolean }) {
  const decision = summary.result.decision
  const planner = summary.result.planner
  const advisory = decision.affordability_status === 'affordable_later' && !decision.completes_by_deadline
  const canShowRecommendation = !archived && !advisory
  const selected = canShowRecommendation && decision.completes_by_deadline ? planner : undefined
  const showEngineExplanation = !selected || selected.payment_date === decision.earliest_date_for_full_payment
  return <article className="readiness" aria-label="Saved forecast decision">
    <p className="eyebrow">FORECAST DECISION · HISTORICAL SNAPSHOT</p><h3>{summary.purchase.item_name}: {statuses[decision.affordability_status]}</h3>
    <p>Evaluation recorded at <time dateTime={summary.evaluatedAt}>{new Date(summary.evaluatedAt).toLocaleString()}</time>. Balance observed / purchase requested: {summary.purchase.request_date}.</p>
    <p>This result describes the evaluated snapshot, not continuously current finances. No money was deducted and no payment was made.</p>
    <p>The forecast depends on the recorded obligations and the essential expense coverage you confirmed.</p>
    <dl><dt>Safe to pay on the request date</dt><dd>{displayMoney(decision.amount_safe_to_pay, decision.currency)} (capped at the purchase price)</dd>
      <dt>Requested amount</dt><dd>{displayMoney(summary.purchase.requested_amount, decision.currency)}</dd>
      <dt>Earliest feasible full-payment date</dt><dd>{decision.earliest_date_for_full_payment ?? 'None within the forecast horizon'}</dd>
      <dt>Completion deadline</dt><dd>{summary.purchase.desired_completion_date} · {decision.completes_by_deadline ? 'Met by the forecast plan' : 'Not met by the forecast plan'}</dd>
      <dt>Forecast through</dt><dd>{summary.result.forecast_end_date}</dd></dl>
    {selected && <p><strong>{selected.source === 'llm' ? 'AI planner' : 'Deterministic planner'}</strong> · {selected.choice === 'defer' ? 'Defer this purchase. The amounts above show the projected capacity.' : `Recommended payment date: ${selected.payment_date}.`}</p>}
    {canShowRecommendation && showEngineExplanation && <p>{decision.decision_explanation}</p>}
    {selected?.payment_date && !showEngineExplanation && <p>The selected date meets your deadline and keeps your recorded reserve intact in this forecast.</p>}
    {advisory && <p>The later date is a conditional estimate. No payment recommendation meets the requested deadline.</p>}
    {archived && <p>Review current essential expenses and run a new forecast before using a saved result.</p>}
    <h4>Assumptions and warnings</h4>
    <ul>{[...summary.result.limitations, ...summary.result.warnings].map((code, index) => <li key={index}>{assumptions[code] ?? code.replaceAll('_', ' ')}</li>)}</ul>
    <small>Contract {summary.contractVersion} · Engine {summary.engineVersion}</small>
  </article>
}
export function ForecastFailure({ message }: { message: string }) {
  return <p className="form-error" role="alert">Forecast unavailable: {message} This is not a “not affordable” decision. No legacy fallback was used. Check forecast history before submitting again.</p>
}
export function ForecastHistory({ api, latestId }: { api: Api; latestId?: string }) {
  const [rows, setRows] = useState<ForecastSummary[]>([])
  const [selected, setSelected] = useState<ForecastDetail | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let active = true
    setError(''); setBusy(true)
    api<ForecastSummary[]>(ENGINE_DECISIONS).then(data => { if (active) setRows(data) })
      .catch(() => { if (active) setError('Could not load forecast history. A newly saved result may still exist; reload before submitting again.') })
      .finally(() => { if (active) setBusy(false) })
    return () => { active = false }
  }, [api, latestId])
  return <article className="panel" id="forecast-history"><h2>Forecast decision history</h2>
    <p>Latest 20 saved forecasts, with the inputs and assumptions used at the time.</p>
    {busy && <p role="status">Loading forecast history…</p>}{error && <p className="form-error" role="alert">{error}</p>}
    {!busy && !error && rows.length === 0 && <p>No forecast decisions saved yet.</p>}
    {rows.map(row => <div className="fact-record" key={row.id}><strong>{row.purchase.item_name}</strong><p>{statuses[row.result.decision.affordability_status]} · {displayMoney(row.purchase.requested_amount, row.result.decision.currency)} · {new Date(row.evaluatedAt).toLocaleString()}</p>
      <button type="button" className="button secondary" disabled={busy} onClick={async () => {
        setBusy(true); setError(''); setSelected(null)
        try { setSelected(await api<ForecastDetail>(`${ENGINE_DECISIONS}/${row.id}`)) }
        catch { setError('Could not load this saved forecast. It may no longer be accessible.') }
        finally { setBusy(false) }
      }}>View saved forecast</button></div>)}
    {selected && <><button className="button secondary" type="button" onClick={() => setSelected(null)}>Close saved forecast</button><ForecastResult summary={selected.summary} archived /></>}
  </article>
}
