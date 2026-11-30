import { useRef, useState } from 'react'
import { ENGINE_DECISIONS, ForecastFailure, ForecastHistory, ForecastResult } from './ForecastDecisions'
import type { Evaluation, ForecastDetail } from './ForecastDecisions'
import { BASIS, FACTS, FactsError, coveragePayload, coverageState, currencies, decimal, displayMoney, hasEssentialCoverage, horizonDate, issueText, profilePayload, readinessText, recordDraft, recordPayload, snapshotPayload } from './financialFacts'
import type { Api, Issue, Preview, Profile, RecordDraft, RecordItem } from './financialFacts'

function Issues({ issues }: { issues: Issue[] }) {
  return issues.length > 0 && <ul className="fact-issues" role="alert">{issues.map((issue, index) => <li key={index}>{issueText(issue)}</li>)}</ul>
}
export function SnapshotReadiness({ preview }: { preview: Preview }) {
  return <div className="readiness" role="status"><h3>{readinessText(preview)}</h3><p>Readiness is not an affordability decision. This preview describes saved facts at the time of this request. Record numbers below match the financial records list.</p><Issues issues={preview.missingInputs} /></div>
}
function Currency({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return <select required value={value} onChange={e => onChange(e.target.value)}><option value="">Unknown — choose currency</option>{currencies.map(c => <option key={c}>{c}</option>)}</select>
}
export function RecordEditor({ record, api, changed, dirty, cancel }: { record?: RecordItem; api: Api; changed: () => Promise<void>; dirty: () => void; cancel: () => void }) {
  const [form, setForm] = useState(() => recordDraft(record))
  const [createdId, setCreatedId] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [issues, setIssues] = useState<Issue[]>([])
  const baseSaved = record != null || createdId != null
  function update<K extends keyof RecordDraft>(key: K, value: RecordDraft[K]) {
    dirty(); setIssues([]); setError(''); setForm(previous => ({ ...previous, [key]: value }))
  }
  async function save(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError(''); setIssues([])
    try {
      const payload = recordPayload(form)
      let id = record?.id ?? createdId
      if (id == null) {
        const created = await api<{ id: number }>('/api/records', { method: 'POST', body: JSON.stringify({
          kind: form.kind, label: form.label, amount: decimal(form.amount, true), dueDate: form.dueDate,
          status: form.status, flexible: form.flexible, protectedExpense: form.protectedExpense,
        }) })
        id = created.id; setCreatedId(id)
      }
      await api(`${FACTS}/records/${id}`, { method: 'PUT', body: JSON.stringify(payload) })
      await changed(); cancel()
    } catch (cause) {
      if (cause instanceof FactsError) setIssues(cause.fields)
      setError(cause instanceof Error ? cause.message : 'Could not save record details.')
    } finally { setBusy(false) }
  }
  return <form className="form-stack fact-editor" onSubmit={save}>
    <fieldset disabled={busy}><legend>{record ? `Review ${record.label}` : 'Add a financial record'}</legend>
      {!record && <div className="facts-grid"><label>Type<select disabled={baseSaved} value={form.kind} onChange={e => update('kind', e.target.value)}>{['BILL', 'EXPENSE', 'INCOME'].map(k => <option key={k}>{k}</option>)}</select></label>
        <label>Description<input disabled={baseSaved} required maxLength={160} value={form.label} onChange={e => update('label', e.target.value)} /></label>
        <label>Amount<input disabled={baseSaved} required inputMode="decimal" title="Use up to 17 whole digits and 2 decimal places." pattern="[0-9]{1,17}(\.[0-9]{1,2})?" value={form.amount} onChange={e => update('amount', e.target.value)} /></label>
        <label>Due date<input disabled={baseSaved} required type="date" value={form.dueDate} onChange={e => update('dueDate', e.target.value)} /></label>
        <label>Existing ledger status<select disabled={baseSaved} value={form.status} onChange={e => update('status', e.target.value)}><option value="UPCOMING">Upcoming</option><option value="SETTLED">Settled</option></select></label>
        <label className="check-label"><input disabled={baseSaved} type="checkbox" checked={form.flexible} onChange={e => update('flexible', e.target.checked)} />Flexible</label>
        <label className="check-label"><input disabled={baseSaved} type="checkbox" checked={form.protectedExpense} onChange={e => update('protectedExpense', e.target.checked)} />Protected expense</label></div>}
      {createdId != null && <p role="status">Record #{createdId} has been created. Retry saving its financial details here; this will not create another record. If you close this editor, find it in the list to complete its details.</p>}
      {record && <p>{displayMoney(record.amount, record.currency ?? 'Currency unknown')} · Due {record.dueDate} · Ledger status {record.status}. Base record values are preserved.</p>}
      <p className="panel-intro">Settlement means when cash moves, which can differ from the due date. Cash state is separate from the existing ledger status. Unknown saved facts need your review.</p>
      <div className="facts-grid">
        <label>Settlement date<input required type="date" value={form.settlementDate} onChange={e => update('settlementDate', e.target.value)} /></label>
        <label>Record currency<Currency value={form.currency} onChange={value => update('currency', value)} /></label>
        <label>Cash state<select required value={form.cashState} onChange={e => update('cashState', e.target.value)}><option value="">Unknown — choose state</option>{['settled', 'pending', 'scheduled', 'cancelled', 'failed', 'unrealized'].map(s => <option key={s}>{s}</option>)}</select></label>
        <label>Confirmation<select required value={form.confirmation} onChange={e => update('confirmation', e.target.value)}><option value="">Not recorded — choose</option><option value="confirmed">Confirmed</option><option value="unconfirmed">Unconfirmed</option><option value="unknown">Unknown</option></select></label>
        {form.kind === 'INCOME' && <label>Income type<select value={form.incomeKind} onChange={e => update('incomeKind', e.target.value)}><option value="">Unknown / not supplied</option>{['salary', 'bonus', 'commission', 'refund', 'investment_gain', 'other'].map(k => <option key={k}>{k}</option>)}</select><small>Only confirmed salary counts as future income in V1. Other future credits are excluded until settled.</small></label>}
        <label>Included in the latest observed balance?<select required value={form.inclusion} onChange={e => update('inclusion', e.target.value)}><option value="">Unknown / stale — review</option><option value="true">Yes — already included (settled cash only)</option><option value="false">No — not included (unsettled or non-cash)</option></select><small>Review again whenever you save a new balance observation.</small></label>
      </div>
      {error && <p role="alert" className="form-error">{error}</p>}<Issues issues={issues} />
      <div className="fact-actions"><button className="button primary" type="submit">{busy ? 'Saving…' : 'Save financial record details'}</button><button className="button secondary" type="button" onClick={cancel}>Close editor</button></div>
    </fieldset>
  </form>
}

export default function FinancialFacts({ profile, records, api, refresh }: { profile: Profile | null; records: RecordItem[]; api: Api; refresh: () => Promise<void> }) {
  const [profileForm, setProfileForm] = useState(() => ({ homeCurrency: profile?.homeCurrency ?? '', currentBalance: profile?.financialProfileConfirmed ? profile.currentBalance : '', minimumReserve: profile?.financialProfileConfirmed ? profile.minimumReserve : '', balanceAsOfDate: profile?.balanceAsOfDate ?? '', balanceBasis: profile?.balanceBasis ?? '' }))
  const [basisAcknowledged, setBasisAcknowledged] = useState(false)
  const [coverageAcknowledged, setCoverageAcknowledged] = useState(false)
  const [coverageThrough, setCoverageThrough] = useState(profile?.expectedDebitsCompleteThrough ?? '')
  const [weeklyAllowance, setWeeklyAllowance] = useState(profile?.weeklyEssentialAllowance ?? '')
  const [coverageDirty, setCoverageDirty] = useState(false)
  const [editor, setEditor] = useState<number | 'new' | null>(null)
  const [revision, setRevision] = useState(0)
  const [previewForm, setPreviewForm] = useState({ itemName: '', amount: '', requestDate: profile?.balanceAsOfDate ?? '', desiredCompletionDate: '', sameDayCashFlowOrdering: '', planningGoal: 'earliest' })
  const [preview, setPreview] = useState<Preview | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [issues, setIssues] = useState<Issue[]>([])
  const [unsaved, setUnsaved] = useState(false)
  const [profileDirty, setProfileDirty] = useState(false)
  const [forecast, setForecast] = useState<ForecastDetail | null>(null)
  const [forecastError, setForecastError] = useState('')
  const evaluationPending = useRef(false)
  const horizon = horizonDate(previewForm.requestDate)
  const coverageReady = hasEssentialCoverage(profile, previewForm.requestDate) && !coverageDirty
  function dirty() { setUnsaved(true); setPreview(null); setForecast(null); setCoverageAcknowledged(false); setNotice('') }
  async function changed() {
    dirty(); await refresh(); setUnsaved(false)
  }
  async function run(action: () => Promise<void>) {
    setBusy(true); setError(''); setNotice(''); setIssues([])
    try { await action() } catch (cause) {
      if (cause instanceof FactsError) setIssues(cause.fields)
      setError(cause instanceof Error ? cause.message : 'Could not complete this request.')
    } finally { setBusy(false) }
  }
  function profileChange(key: keyof typeof profileForm, value: string) {
    dirty(); setProfileDirty(true); setBasisAcknowledged(false); setProfileForm({ ...profileForm, [key]: value })
  }
  function purchaseChange(key: keyof typeof previewForm, value: string) {
    setPreview(null); setForecast(null); setForecastError('')
    setPreviewForm(previous => ({ ...previous, [key]: value }))
  }
  async function evaluate() {
    if (evaluationPending.current || busy || unsaved || profileDirty || !coverageReady || editor != null) return
    let payload
    try { payload = snapshotPayload(previewForm) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Review the purchase inputs.'); return }
    evaluationPending.current = true
    setBusy(true); setError(''); setIssues([]); setNotice(''); setForecast(null); setForecastError(''); setPreview(null)
    try {
      const result = await api<Evaluation>(ENGINE_DECISIONS, { method: 'POST', body: JSON.stringify(payload) }, [422])
      if (result.outcome === 'completed' && result.decision) setForecast(result.decision)
      else { setIssues(result.fields ?? []); setNotice('Financial inputs need attention. No forecast decision was saved.') }
    } catch (cause) {
      if (cause instanceof FactsError) { setIssues(cause.fields); setError(cause.message) }
      else setForecastError(cause instanceof Error ? cause.message : 'Could not obtain a forecast.')
    } finally { setBusy(false); evaluationPending.current = false }
  }
  return <section className="financial-facts" aria-label="Financial facts and snapshot readiness">
    <div role="status" aria-live="polite">{notice}</div>
    {error && <p className="form-error" role="alert">{error}</p>}<Issues issues={issues} />
    <fieldset className="facts-workspace" disabled={busy}>
      <div className="work-grid">
        <article className="panel" id="financial-profile"><h2>Balance & reserve</h2>
          <p className="panel-intro">{profile?.financialProfileConfirmed ? `Saved observation: ${profile.balanceAsOfDate}.` : 'Your balance facts are unknown until you explicitly save this setup. Legacy defaults are not confirmations.'}</p>
          <form className="form-stack" onSubmit={event => { event.preventDefault(); void run(async () => {
            await api(`${FACTS}/profile`, { method: 'PUT', body: JSON.stringify(profilePayload(profileForm, basisAcknowledged)) })
            await changed(); setProfileDirty(false); setBasisAcknowledged(false); setRevision(r => r + 1)
            setNotice('Balance saved. Review every record’s inclusion against this observation, then reconfirm expense coverage.')
          }) }}>
            <div className="facts-grid"><label>Currency<Currency value={profileForm.homeCurrency} onChange={value => profileChange('homeCurrency', value)} /></label>
              <label>Current balance<input required inputMode="decimal" title="Use up to 17 whole digits and 2 decimal places." pattern="[0-9]{1,17}(\.[0-9]{1,2})?" value={profileForm.currentBalance} onChange={e => profileChange('currentBalance', e.target.value)} /></label>
              <label>Minimum reserve<input required inputMode="decimal" title="Use up to 17 whole digits and 2 decimal places." pattern="[0-9]{1,17}(\.[0-9]{1,2})?" value={profileForm.minimumReserve} onChange={e => profileChange('minimumReserve', e.target.value)} /></label>
              <label>Balance observation date<input required type="date" value={profileForm.balanceAsOfDate} onChange={e => profileChange('balanceAsOfDate', e.target.value)} /></label></div>
            <label>What does this balance represent?<select required value={profileForm.balanceBasis} onChange={e => profileChange('balanceBasis', e.target.value)}><option value="">Unknown — choose balance basis</option><option value={BASIS}>Settled cash, before pending debits are reserved</option></select></label>
            <small>Use cash after settled transactions, before subtracting pending or scheduled debits. A bank’s “available balance” may already subtract pending payments; reconcile it first. That alternative basis is not supported in V1.</small>
            <label className="check-label"><input required type="checkbox" checked={basisAcknowledged} onChange={e => { setBasisAcknowledged(e.target.checked); setPreview(null) }} />I reviewed this balance and its basis.</label>
            <small>Every save creates a new observation, even on the same date, and requires record inclusion and coverage to be reviewed again.</small>
            <button className="button secondary" disabled={editor != null} type="submit">Save account settings</button>
          </form>
        </article>
        <article className="panel" id="snapshot-preview"><h2>Purchase snapshot preview</h2>
          <p className="panel-intro">Preview checks completeness only; it is not an affordability result. Evaluate sends saved facts to the forecast engine and saves its validated decision. Neither action makes a payment.</p>
          <form className="form-stack" onSubmit={event => { event.preventDefault(); void run(async () => {
            setPreview(null)
            setPreview(await api<Preview>(`${FACTS}/snapshots`, { method: 'POST', body: JSON.stringify(snapshotPayload(previewForm)) }, [422]))
          }) }}>
            <label>Item<input required maxLength={160} disabled={busy} value={previewForm.itemName} onChange={e => purchaseChange('itemName', e.target.value)} /></label>
            <label>Amount<input required inputMode="decimal" title="Use up to 17 whole digits and 2 decimal places." pattern="[0-9]{1,17}(\.[0-9]{1,2})?" disabled={busy} value={previewForm.amount} onChange={e => purchaseChange('amount', e.target.value)} /></label>
            <div className="facts-grid"><label>Request date<input required type="date" disabled={busy} value={previewForm.requestDate} onChange={e => purchaseChange('requestDate', e.target.value)} /><small>Must match the saved balance observation.</small></label>
              <label>Completion deadline<input required type="date" min={previewForm.requestDate} max={horizon || undefined} disabled={busy} value={previewForm.desiredCompletionDate} onChange={e => purchaseChange('desiredCompletionDate', e.target.value)} /></label></div>
            <label>What matters most?<select disabled={busy} value={previewForm.planningGoal} onChange={e => purchaseChange('planningGoal', e.target.value)}><option value="earliest">Pay as soon as feasible</option><option value="flexibility">Keep cash available until the deadline</option><option value="defer">Prefer to defer this purchase</option></select></label>
            <label>Same-day cash ordering<select disabled={busy} value={previewForm.sameDayCashFlowOrdering} onChange={e => purchaseChange('sameDayCashFlowOrdering', e.target.value)}><option value="">Conservative: debits before credits</option><option value="daily_netting_confirmed">I explicitly accept netting all cash flows within a day</option></select><small>Daily netting assumes same-day credits can cover same-day debits regardless of their actual timing.</small></label>
            <button className="button primary" disabled={busy || unsaved || profileDirty || editor != null} type="submit">Preview saved financial facts</button>
            <button className="button primary" disabled={busy || unsaved || profileDirty || !coverageReady || editor != null} type="button" onClick={event => { if (event.currentTarget.form?.reportValidity()) void evaluate() }}>{busy && evaluationPending.current ? 'Evaluating forecast…' : 'Evaluate and save forecast'}</button>
            {!coverageReady && <small><a href="#expense-coverage">Confirm essential expense coverage</a> before evaluating a purchase.</small>}
            {(unsaved || profileDirty || editor != null) && <small>Save or close your record editor and save any changed account settings before previewing.</small>}
          </form>
          {preview && <SnapshotReadiness preview={preview} />}
          {forecastError && <ForecastFailure message={forecastError} />}
          {forecast && coverageReady && <ForecastResult summary={forecast.summary} />}
        </article>
      </div>
      <article className="panel" id="records"><h2>Financial records</h2><p className="panel-intro">Dated cash flows only. Currency conversion, recurring forecasts and installments are not supported by this preview.</p>
        <button className="button secondary" type="button" disabled={editor != null || profileDirty} onClick={() => { setPreview(null); setEditor('new') }}>Add record</button>
        {editor != null && <RecordEditor key={`${editor}-${revision}`} record={typeof editor === 'number' ? records.find(r => r.id === editor) : undefined} api={api} dirty={dirty} changed={changed} cancel={() => { setEditor(null); setUnsaved(profileDirty); setPreview(null); void refresh().catch(() => setError('Could not refresh saved records. Reload the page before previewing.')) }} />}
        <div className="record-list">{records.length === 0 ? <p>No records saved. Expense coverage still needs your confirmation.</p> : records.map(record => <div className="fact-record" key={record.id}>
          <div><strong>{record.label} · Record #{record.id}</strong><p>{record.kind} · {displayMoney(record.amount, record.currency ?? 'Currency unknown')} · Due {record.dueDate}</p><small>Settlement: {record.settlementDate ?? 'unknown'} · Cash: {record.cashState ?? 'unknown'} · Confirmation: {record.confirmation ?? 'unknown'} · Opening balance: {record.includedInOpeningBalance == null ? 'unknown' : record.includedInOpeningBalance ? 'included' : 'not included'}{!record.balanceInclusionCurrent ? ' — unknown/stale: review for current observation' : ''}</small>{record.kind === 'INCOME' && <small>Income type: {record.incomeKind ?? 'unknown'}</small>}</div>
          <div className="fact-actions"><button className="button secondary" type="button" disabled={editor != null || profileDirty} onClick={() => { setPreview(null); setEditor(record.id) }}>Review details</button><button className="button secondary" type="button" disabled={editor != null || profileDirty} onClick={() => void run(async () => { await api(`/api/records/${record.id}`, { method: 'DELETE' }); await changed(); setNotice('Record removed. Reconfirm expense coverage.') })}>Remove</button></div>
        </div>)}</div>
      </article>
      <article className="panel" id="expense-coverage"><h2>Expense coverage confirmation</h2>
        <p role="status">{unsaved || profileDirty ? 'Unsaved financial edits — save them before confirming coverage.' : coverageState(profile, previewForm.requestDate)}</p>
        <p className="panel-intro">Include rent, groceries, transport, utilities, and other expected expenses through {horizon || '90 days after your request date'}. Use the weekly allowance to cover spending you have yet to list. If you cannot estimate your expenses, leave coverage unconfirmed.</p>
        <form className="form-stack" onSubmit={event => { event.preventDefault(); void run(async () => {
          await api(`${FACTS}/coverage`, { method: 'PUT', body: JSON.stringify(coveragePayload(coverageThrough, coverageAcknowledged, weeklyAllowance)) })
          setCoverageDirty(false)
          setPreview(null); setForecast(null); setCoverageAcknowledged(false); await refresh(); setNotice('Coverage declaration saved. Run the preview to check all financial details.')
        }) }}>
          <label>Expenses complete through<input required type="date" value={coverageThrough} onChange={e => { setCoverageDirty(true); setCoverageThrough(e.target.value); setCoverageAcknowledged(false); setPreview(null) }} /></label>
          <label>Weekly allowance for unlisted essentials<input required={coverageAcknowledged} inputMode="decimal" value={weeklyAllowance} onChange={e => { setCoverageDirty(true); setWeeklyAllowance(e.target.value); setCoverageAcknowledged(false); setPreview(null) }} /><small>Reserved at the start of each forecast week. Explicitly enter 0 if all essentials are already listed.</small></label>
          <label className="check-label"><input type="checkbox" checked={coverageAcknowledged} onChange={e => { setCoverageDirty(true); setCoverageAcknowledged(e.target.checked); setPreview(null) }} />My listed expenses and allowance cover groceries, transport, and other essentials through this date.</label>
          <small>An unchecked declaration withdraws confirmation; it never means your expenses are complete. Partial coverage cannot make the snapshot ready.</small>
          <button className="button secondary" disabled={unsaved || profileDirty || editor != null} type="submit">Save my coverage declaration</button>
        </form>
      </article>
    </fieldset>
    <ForecastHistory api={api} latestId={forecast?.summary.id} />
  </section>
}
