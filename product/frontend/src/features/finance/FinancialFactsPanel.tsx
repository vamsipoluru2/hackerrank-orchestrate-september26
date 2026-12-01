import { useRef, useState } from 'react'
import { ENGINE_DECISIONS, ForecastFailure } from './ForecastDecisions'
import type { Evaluation, ForecastDetail } from './ForecastDecisions'
import { FieldFeedback, FormError, IssueList, Modal } from './WorkspaceControls'
import { BASIS, FACTS, coverageFormIssues, coveragePayload, currencies, decimal, hasEssentialCoverage, horizonDate,
  profileDraft, profileFormIssues, profilePayload, purchaseFormIssues, readinessText, recordDraft, recordFormIssues,
  recordPayload, snapshotPayload } from './financialFacts'
import type { Api, Issue, Preview, Profile, ProfileDraft, RecordDraft, RecordItem } from './financialFacts'

type FormProps = { profile: Profile | null; api: Api; onClose: () => void }
type ProfileSave = (profile: Profile, message: string) => void

function useSave() {
  const lock = useRef(false)
  const [pending, setPending] = useState('')
  const [error, setError] = useState<unknown>()
  async function run(name: string, action: () => Promise<void>) {
    if (lock.current) return
    lock.current = true; setPending(name); setError(undefined)
    try { await action() } catch (cause) { setError(cause) }
    finally { lock.current = false; setPending('') }
  }
  return { pending, error, clearError: () => setError(undefined), run }
}

function Currency({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return <select required value={value} onChange={event => onChange(event.target.value)}>
    <option value="">Choose currency</option>{currencies.map(currency => <option key={currency}>{currency}</option>)}
  </select>
}

function SubmitActions({ name, busy, messages, id, cancel }: {
  name: string; busy: boolean; messages: string[]; id: string; cancel: () => void
}) {
  return <><FieldFeedback id={id} messages={messages} />
    <div className="dialog-actions">
      <button type="button" className="button secondary" disabled={busy} onClick={cancel}>Cancel</button>
      <button className="button primary" type="submit" disabled={busy || messages.length > 0}
        aria-describedby={messages.length ? id : undefined}>{busy ? 'Saving…' : name}</button>
    </div></>
}

export function SnapshotReadiness({ preview }: { preview: Preview }) {
  return <div className="readiness" role="status"><h3>{readinessText(preview)}</h3>
    <p>The review checks completeness. Check affordability for the purchase forecast.</p>
    <IssueList issues={preview.missingInputs} />
  </div>
}

export function BalanceDialog({ profile, api, onClose, onSave }: FormProps & { onSave: ProfileSave }) {
  const [initial] = useState(() => profileDraft(profile))
  const [form, setForm] = useState(initial)
  const [acknowledged, setAcknowledged] = useState(false)
  const task = useSave()
  const busy = !!task.pending
  const dirty = acknowledged || (Object.keys(initial) as (keyof ProfileDraft)[]).some(key => initial[key] !== form[key])
  const messages = profileFormIssues(form, acknowledged)
  function change(field: keyof ProfileDraft, value: string) {
    setForm(current => ({ ...current, [field]: value }))
    setAcknowledged(false)
    task.clearError()
  }
  return <Modal title="Balance & reserve" onClose={onClose} dirty={dirty} busy={busy}>{cancel =>
    <form className="form-stack" onSubmit={event => {
      event.preventDefault()
      if (messages.length) return
      void task.run('balance', async () => {
        const saved = await api<Profile>(FACTS + '/profile', { method: 'PUT', body: JSON.stringify(profilePayload(form, acknowledged)) })
        onSave(saved, 'Balance saved. Review your records and confirm upcoming expenses again.')
      })
    }}>
      <fieldset className="dialog-fields" disabled={busy}>
        <p className="panel-intro">Your protected reserve is the money you want to keep untouched.</p>
        <div className="facts-grid">
          <label>Currency<Currency value={form.homeCurrency} onChange={value => change('homeCurrency', value)} /></label>
          <label>Current balance<input data-initial-focus required inputMode="decimal" value={form.currentBalance} onChange={e => change('currentBalance', e.target.value)} /></label>
          <label>Protected reserve<input required inputMode="decimal" value={form.minimumReserve} onChange={e => change('minimumReserve', e.target.value)} /></label>
          <label>Last balance update<input required type="date" value={form.balanceAsOfDate} onChange={e => change('balanceAsOfDate', e.target.value)} /></label>
        </div>
        <label>What does this balance represent?<select required value={form.balanceBasis} onChange={e => change('balanceBasis', e.target.value)}>
          <option value="">Choose a balance basis</option><option value={BASIS}>Settled cash before pending debits</option></select></label>
        <small>Use cash after settled transactions, before subtracting pending or scheduled debits.</small>
        <label className="check-label"><input type="checkbox" checked={acknowledged} onChange={e => setAcknowledged(e.target.checked)} />I reviewed this balance and its basis.</label>
        <p className="form-feedback">Saving creates a new balance observation. Review which records it includes and confirm upcoming expenses again.</p>
      </fieldset>
      <FormError error={task.error} />
      <SubmitActions name="Save account settings" messages={messages} id="balance-help" busy={busy} cancel={cancel} />
    </form>
  }</Modal>
}

export function coverageLabel(profile: Profile | null) {
  if (hasEssentialCoverage(profile, profile?.balanceAsOfDate ?? '')) return 'Confirmed'
  return profile?.expectedDebitsCompleteThrough || profile?.expenseCoverageConfirmed ? 'Needs review' : 'Not confirmed'
}

export function CoverageDialog({ profile, api, onClose, onSave }: FormProps & { onSave: ProfileSave }) {
  const [through, setThrough] = useState(profile?.expectedDebitsCompleteThrough ?? '')
  const [allowance, setAllowance] = useState(profile?.weeklyEssentialAllowance ?? '')
  const [confirmed, setConfirmed] = useState(false)
  const task = useSave()
  const busy = !!task.pending
  const horizon = horizonDate(profile?.balanceAsOfDate ?? '')
  const messages = coverageFormIssues(through, confirmed, allowance)
  if (!confirmed) messages.push('Check the expense declaration to confirm coverage.')
  const dirty = confirmed || through !== (profile?.expectedDebitsCompleteThrough ?? '') || allowance !== (profile?.weeklyEssentialAllowance ?? '')
  function save(confirm: boolean) {
    const date = confirm ? through : profile?.expectedDebitsCompleteThrough
    if (!date || (confirm && messages.length)) return
    void task.run('coverage', async () => {
      const payload = coveragePayload(date, confirm, confirm ? allowance : profile?.weeklyEssentialAllowance ?? '')
      const saved = await api<Profile>(FACTS + '/coverage', { method: 'PUT', body: JSON.stringify(payload) })
      onSave(saved, confirm ? 'Upcoming expenses saved.' : 'Expense confirmation withdrawn.')
    })
  }
  return <Modal title="Upcoming expenses" dirty={dirty} busy={busy} onClose={onClose}>{cancel =>
    <form className="form-stack" onSubmit={event => { event.preventDefault(); save(true) }}>
      <fieldset className="dialog-fields" disabled={busy}>
        <p className="panel-intro">Include rent, groceries, transport, utilities, medical costs and other essentials.</p>
        <p role="status">Coverage status: <strong>{coverageLabel(profile)}</strong></p>
        {horizon && <p>Purchase checks need coverage through <strong>{horizon}</strong>.</p>}
        <label>Expenses complete through<input data-initial-focus required type="date" value={through}
          onChange={e => { setThrough(e.target.value); setConfirmed(false) }} /></label>
        <label>Weekly allowance for unlisted essentials<input required={confirmed} inputMode="decimal" value={allowance}
          onChange={e => { setAllowance(e.target.value); setConfirmed(false) }} /><small>Enter 0 when every essential expense is already listed.</small></label>
        <label className="check-label"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
          My records and weekly allowance cover all essential expenses through this date.</label>
      </fieldset>
      {through && horizon && through < horizon && <p className="form-feedback">This covers part of the planning period. Extend it through {horizon} before checking affordability.</p>}
      <FormError error={task.error} />
      {profile?.expenseCoverageConfirmed && <button type="button" className="button secondary" disabled={busy} onClick={() => save(false)}>Withdraw confirmation</button>}
      <SubmitActions name="Confirm expenses" messages={messages} id="coverage-help" busy={busy} cancel={cancel} />
    </form>
  }</Modal>
}

export function PurchaseDialog({ profile, api, onClose, onSave, onCorrect }: FormProps & {
  onSave: (forecast: ForecastDetail) => void; onCorrect: (target: 'balance' | 'coverage') => void
}) {
  const requestDate = profile?.financialProfileConfirmed ? profile.balanceAsOfDate ?? '' : ''
  const [draft, setDraft] = useState({ itemName: '', amount: '', desiredCompletionDate: '', planningGoal: 'earliest', sameDayCashFlowOrdering: '' })
  const form = { ...draft, requestDate }
  const [preview, setPreview] = useState<Preview | null>(null)
  const [issues, setIssues] = useState<Issue[]>([])
  const task = useSave()
  const busy = !!task.pending
  const covered = hasEssentialCoverage(profile, requestDate)
  const messages = purchaseFormIssues(form)
  const ready = preview?.outcome === 'ready' && preview.snapshot != null && preview.missingInputs.length === 0
  const dirty = !!(draft.itemName || draft.amount || draft.desiredCompletionDate || draft.planningGoal !== 'earliest' || draft.sameDayCashFlowOrdering)
  function change(field: keyof typeof draft, value: string) {
    setDraft(current => ({ ...current, [field]: value }))
    setPreview(null); setIssues([]); task.clearError()
  }
  function submit(action: 'review' | 'check') {
    if (messages.length || (action === 'check' && (!ready || !covered))) return
    setIssues([])
    void task.run(action, async () => {
      const options = { method: 'POST', body: JSON.stringify(snapshotPayload(form)) }
      if (action === 'review') setPreview(await api<Preview>(FACTS + '/snapshots', options, [422]))
      else {
        const result = await api<Evaluation>(ENGINE_DECISIONS, options, [422])
        if (result.outcome === 'completed' && result.decision) onSave(result.decision)
        else { setIssues(result.fields ?? []); setPreview(null) }
      }
    })
  }
  return <Modal title="Can I buy this?" dirty={dirty} busy={busy} onClose={onClose}>{cancel =>
    <form className="form-stack" onSubmit={event => { event.preventDefault(); submit('review') }}>
      <fieldset className="dialog-fields" disabled={busy}>
        <p className="panel-intro">Check a purchase against your saved balance, expenses and protected reserve.</p>
        <p>Balance date for this assessment: <strong>{requestDate || 'Save your balance first'}</strong></p>
        {(!requestDate || [...(preview?.missingInputs ?? []), ...issues].some(issue => issue.path.startsWith('profile.'))) && <button className="button secondary" type="button" onClick={() => onCorrect('balance')}>Open balance &amp; reserve</button>}
        <label>Item name<input data-initial-focus required maxLength={160} value={draft.itemName} onChange={e => change('itemName', e.target.value)} /></label>
        <div className="facts-grid">
          <label>Purchase amount {profile?.homeCurrency && '(' + profile.homeCurrency + ')'}<input required inputMode="decimal" value={draft.amount} onChange={e => change('amount', e.target.value)} /></label>
          <label>Completion deadline<input required type="date" min={requestDate || undefined} max={horizonDate(requestDate) || undefined} value={draft.desiredCompletionDate} onChange={e => change('desiredCompletionDate', e.target.value)} /></label>
        </div>
        <label>Purchase preference<select value={draft.planningGoal} onChange={e => change('planningGoal', e.target.value)}>
          <option value="earliest">Buy as soon as I can afford it.</option>
          <option value="flexibility">Keep my money available until the deadline.</option>
          <option value="defer">Prefer to defer this purchase.</option>
        </select></label>
        <details className="form-details"><summary>Advanced settings</summary>
          <p>By default, debits are checked before credits on the same day.</p>
          <label className="check-label"><input type="checkbox" checked={draft.sameDayCashFlowOrdering === 'daily_netting_confirmed'}
            onChange={e => change('sameDayCashFlowOrdering', e.target.checked ? 'daily_netting_confirmed' : '')} />
            I accept daily netting, where same-day credits can cover debits regardless of when they settle.</label>
        </details>
      </fieldset>
      {!covered && <div className="form-feedback"><p>Confirm upcoming expenses before checking affordability.</p>
        <button className="button secondary" type="button" disabled={busy} onClick={() => onCorrect('coverage')}>Open expense coverage</button></div>}
      <FieldFeedback id="purchase-help" messages={messages} />
      <IssueList issues={issues} />
      {preview && <SnapshotReadiness preview={preview} />}
      {!!task.error && (ready && task.error instanceof Error ? <ForecastFailure message={task.error.message} /> : <FormError error={task.error} />)}
      <p className="muted">First review your saved details, then check affordability. Neither step makes a payment.</p>
      <div className="dialog-actions"><button className="button secondary" type="button" disabled={busy} onClick={cancel}>Cancel</button>
        <button className="button secondary" type="submit" disabled={busy || messages.length > 0} aria-describedby={messages.length ? 'purchase-help' : undefined}>{task.pending === 'review' ? 'Reviewing…' : 'Review purchase details'}</button>
        <button className="button primary" type="button" disabled={busy || !ready || !covered} aria-describedby="check-help" onClick={() => submit('check')}>{task.pending === 'check' ? 'Checking…' : 'Check affordability'}</button>
      </div>
      <small id="check-help">{!ready ? 'Review the purchase details before checking affordability.' : !covered ? 'Confirm upcoming expenses to continue.' : 'Your purchase details are ready to check.'}</small>
    </form>
  }</Modal>
}

export function RecordEditor({ record, profile, api, onClose, onSave }: FormProps & {
  record?: RecordItem; onSave: (record: RecordItem) => void
}) {
  const [initial] = useState(() => recordDraft(record))
  const [form, setForm] = useState(initial)
  const task = useSave()
  const busy = !!task.pending
  const dirty = (Object.keys(form) as (keyof RecordDraft)[]).some(key => initial[key] !== form[key])
  const messages = profile?.financialProfileConfirmed ? recordFormIssues(form, profile, false) : ['Save your balance in Balance & reserve before editing this record.']
  function change<K extends keyof RecordDraft>(field: K, value: RecordDraft[K]) {
    setForm(current => ({ ...current, [field]: value }))
    task.clearError()
  }
  return <Modal title={record ? 'Edit financial record' : 'Add financial record'} onClose={onClose} dirty={dirty} busy={busy}>{cancel =>
    <form className="form-stack" onSubmit={event => {
      event.preventDefault()
      if (messages.length) return
      void task.run('record', async () => {
        const { kind, label, amount, dueDate, status, flexible, protectedExpense } = form
        const saved = await api<RecordItem>(FACTS + '/records' + (record ? '/' + record.id + '/entry' : ''),
          { method: record ? 'PUT' : 'POST', body: JSON.stringify({
            record: { kind, label, amount: decimal(amount, true), dueDate, status, flexible, protectedExpense }, facts: recordPayload(form),
          }) })
        onSave(saved)
      })
    }}>
      <fieldset className="dialog-fields" disabled={busy}>
        <div className="facts-grid">
          <label>Type<select value={form.kind} onChange={e => change('kind', e.target.value)}><option value="BILL">Bill</option><option value="EXPENSE">Expense</option><option value="INCOME">Income</option></select></label>
          <label>Description<input data-initial-focus required maxLength={160} value={form.label} onChange={e => change('label', e.target.value)} /></label>
          <label>Amount<input required inputMode="decimal" value={form.amount} onChange={e => change('amount', e.target.value)} /></label>
          <label>Currency<Currency value={form.currency} onChange={value => change('currency', value)} /></label>
          <label>Due date<input required type="date" value={form.dueDate} onChange={e => change('dueDate', e.target.value)} /></label>
          <label>Settlement date<input required type="date" value={form.settlementDate} onChange={e => change('settlementDate', e.target.value)} /><small>When the cash is expected to move.</small></label>
          <label>Cash state<select required value={form.cashState} onChange={e => change('cashState', e.target.value)}><option value="">Choose state</option>
            {['settled','pending','scheduled','cancelled','failed','unrealized'].map(value => <option key={value}>{value}</option>)}</select></label>
          <label>Confirmation<select required value={form.confirmation} onChange={e => change('confirmation', e.target.value)}><option value="">Choose confirmation</option>
            <option value="confirmed">Confirmed</option><option value="unconfirmed">Unconfirmed</option><option value="unknown">Unknown</option></select></label>
          {form.kind === 'INCOME' && <label>Income type<select value={form.incomeKind} onChange={e => change('incomeKind', e.target.value)}>
            <option value="">Choose income type</option>{['salary','bonus','commission','refund','investment_gain','other'].map(k => <option key={k} value={k}>{k.replaceAll('_',' ')}</option>)}</select>
            <small>The forecast counts confirmed salary as future income.</small></label>}
          <label>Included in the latest balance?<select required value={form.inclusion} onChange={e => change('inclusion', e.target.value)}>
            <option value="">Unknown or out of date</option><option value="true">Yes — included</option><option value="false">No — excluded</option></select>
            <small>Only settled cash belongs in the observed balance.</small></label>
        </div>
        <details className="form-details"><summary>Advanced details</summary>
          <div className="facts-grid">
            <label>Ledger status<select value={form.status} onChange={e => change('status', e.target.value)}><option value="UPCOMING">Upcoming</option><option value="SETTLED">Settled</option></select></label>
            <label className="check-label"><input type="checkbox" checked={form.flexible} onChange={e => change('flexible', e.target.checked)} />Flexible</label>
            <label className="check-label"><input type="checkbox" checked={form.protectedExpense} onChange={e => change('protectedExpense', e.target.checked)} />Protected expense</label>
          </div>
        </details>
        <small>Adding or editing a record means your upcoming expenses need review.</small>
      </fieldset>
      <FormError error={task.error} />
      <SubmitActions name="Save record" messages={messages} id="record-help" busy={busy} cancel={cancel} />
    </form>
  }</Modal>
}
