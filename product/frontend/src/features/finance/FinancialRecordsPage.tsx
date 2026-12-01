import { ArrowDownLeft, ArrowUpRight, ChevronLeft, Pencil, Plus, Receipt, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { RecordEditor } from './FinancialFactsPanel'
import { FACTS, cents, displayMoney, fromCents } from './financialFacts'
import type { Api, Profile, RecordItem } from './financialFacts'
import { Modal, Pagination, QueryStatus, useResource } from './WorkspaceControls'
import type { Page } from './WorkspaceControls'

export const RECORDS = FACTS + '/records'
export type RecordSummary = { totalRecords: number; upcoming: { kind: RecordItem['kind']; currency: string | null; amount: string | null; count: number }[] }

export function UpcomingAmounts({ summary, income }: { summary: RecordSummary; income: boolean }) {
  const groups = new Map<string, bigint>()
  let unknown = 0
  for (const row of summary.upcoming) {
    if ((row.kind === 'INCOME') !== income) continue
    if (row.currency && row.amount != null) groups.set(row.currency, (groups.get(row.currency) ?? 0n) + cents(row.amount))
    else unknown += row.count
  }
  return <div className="currency-totals">
    {Array.from(groups).map(([currency, amount]) => <strong key={currency}>{displayMoney(fromCents(amount), currency)}</strong>)}
    {groups.size === 0 && <strong>{unknown ? '—' : '0'}</strong>}
    {unknown > 0 && <small>{unknown} with unconfirmed currency</small>}
  </div>
}

function DeleteRecord({ record, api, onClose, onDelete }: { record: RecordItem; api: Api; onClose: () => void; onDelete: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function remove() {
    if (busy) return
    setBusy(true); setError('')
    try {
      await api('/api/records/' + record.id, { method: 'DELETE' })
      onDelete()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not delete the record.')
    } finally { setBusy(false) }
  }
  return <Modal title="Delete financial record?" onClose={onClose} busy={busy}>{cancel => <>
    <p>Delete <strong>{record.label}</strong> from your current records? Your previous assessments keep the information used at the time.</p>
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="dialog-actions"><button type="button" data-initial-focus className="button secondary" disabled={busy} onClick={cancel}>Cancel</button>
      <button type="button" className="button danger" disabled={busy} onClick={() => void remove()}>{busy ? 'Deleting…' : 'Delete record'}</button></div>
  </>}</Modal>
}

export function FinancialRecordsPage({ api, profile, summary, refresh, summaryError, retrySummary }: {
  api: Api; profile: Profile | null; summary?: RecordSummary; refresh: () => void; summaryError?: string; retrySummary: () => void
}) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const [kind, setKind] = useState('')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState('due')
  const [editing, setEditing] = useState('')
  const [linked, setLinked] = useState(() => {
    const id = new URLSearchParams(window.location.search).get('record')
    return id && /^[1-9]\d{0,18}$/.test(id) ? id : ''
  })
  const [deleting, setDeleting] = useState<RecordItem | null>(null)
  const [notice, setNotice] = useState('')
  const link = useResource<RecordItem>(api, linked ? RECORDS + '/' + linked : null)
  const params = new URLSearchParams({ page: String(page), size: '12', q: query, sort })
  if (kind) params.set('kind', kind)
  if (status) params.set('status', status)
  const listing = useResource<Page<RecordItem>>(api, RECORDS + '/page?' + params)
  const current = listing.value
  useEffect(() => {
    if (current && page > 0 && page >= current.totalPages) setPage(Math.max(0, current.totalPages - 1))
  }, [current, page])
  const edited = linked ? link.value : current?.items.find(row => String(row.id) === editing)
  const mayEdit = profile?.financialProfileConfirmed === true
  const filtered = !!(query || kind || status)
  function closeEdit() {
    setEditing('')
    if (linked) {
      setLinked('')
      window.history.replaceState(null, '', '/records')
    }
  }
  function saved(message: string) {
    setNotice(message)
    closeEdit(); setDeleting(null)
    listing.reload()
    refresh()
  }

  return <>
    <a className="back-link" href="/"><ChevronLeft size={16} />Dashboard</a>
    <header className="workspace-heading"><div><h1 data-route-focus tabIndex={-1}>Financial records</h1><p className="muted">Manage the money you expect to receive and pay.</p></div>
      <button type="button" className="button primary" disabled={!mayEdit} aria-describedby={!mayEdit ? 'record-setup' : undefined}
        onClick={() => setEditing('new')}><Plus size={17} />Add record</button></header>
    {!mayEdit && <p className="form-feedback" id="record-setup">Save your current balance before adding or editing records. <a href="/?setup=balance">Open balance &amp; reserve</a></p>}
    {notice && <p role="status" className="form-feedback">{notice} <a href="/?setup=coverage">Review expense coverage</a></p>}
    {summaryError && <QueryStatus loading={false} error={summaryError} retry={retrySummary} />}
    {summary && <section className="metrics" aria-label="Record totals">
      <article className="metric"><div className="metric-head"><span>Upcoming income</span><ArrowDownLeft size={17} /></div><UpcomingAmounts summary={summary} income /></article>
      <article className="metric"><div className="metric-head"><span>Upcoming expenses</span><ArrowUpRight size={17} /></div><UpcomingAmounts summary={summary} income={false} /></article>
      <article className="metric"><div className="metric-head"><span>Total records</span><Receipt size={17} /></div><strong>{summary.totalRecords}</strong></article>
    </section>}
    <div className="list-controls">
      <label>Search records<input type="search" maxLength={160} value={query} onChange={e => { setQuery(e.target.value); setPage(0) }} /></label>
      <label>Type<select value={kind} onChange={e => { setKind(e.target.value); setPage(0) }}><option value="">All types</option><option value="INCOME">Income</option><option value="EXPENSE">Expense</option><option value="BILL">Bill</option></select></label>
      <label>Status<select value={status} onChange={e => { setStatus(e.target.value); setPage(0) }}><option value="">All statuses</option><option value="UPCOMING">Upcoming</option><option value="SETTLED">Settled</option></select></label>
      <label>Sort by<select value={sort} onChange={e => { setSort(e.target.value); setPage(0) }}><option value="due">Due date, earliest first</option><option value="due_desc">Due date, latest first</option><option value="newest">Recently added</option><option value="amount">Amount, grouped by currency</option></select></label>
    </div>
    <QueryStatus loading={listing.loading} error={listing.error} retry={listing.reload} />
    {current && <>
      {current.items.length === 0 && <div className="empty-panel"><Receipt size={28} /><h2>{filtered ? 'No matching records' : 'No financial records yet'}</h2>
        <p>{filtered ? 'Try a different search or filter.' : 'Add an income, bill or expense to get started.'}</p></div>}
      <div className="record-tiles">{current.items.map(record => {
        const income = record.kind === 'INCOME'
        const Icon = income ? ArrowDownLeft : record.kind === 'BILL' ? Receipt : ArrowUpRight
        return <article className="record-tile" key={record.id}>
          <div className="record-tile-head"><span className={'list-icon' + (income ? ' income' : '')}><Icon size={18} /></span>
            <span className="status-tag">{record.status === 'UPCOMING' ? 'Upcoming' : 'Settled'}</span></div>
          <div><h2>{record.label}</h2><p className="record-amount">{displayMoney(record.amount, record.currency ?? '')}
            {!record.currency && <small> Currency unconfirmed</small>}</p></div>
          <p className="muted">{record.kind === 'BILL' ? 'Bill' : income ? 'Income' : 'Expense'} · {income ? 'Incoming' : 'Outgoing'}</p>
          <p className="muted">{record.settlementDate ? 'Settlement ' + record.settlementDate : 'Due ' + record.dueDate}</p>
          <div className="record-tile-actions">
            <button type="button" className="button secondary" aria-label={'View or edit ' + record.label} onClick={() => setEditing(String(record.id))}><Pencil size={15} />View / edit</button>
            <button type="button" className="icon-button delete-record" aria-label={'Delete ' + record.label} onClick={() => setDeleting(record)}><Trash2 size={17} /></button>
          </div>
        </article>
      })}</div>
      <Pagination data={current} onPage={setPage} />
    </>}
    {linked && <QueryStatus loading={link.loading} error={link.error} retry={link.reload} />}
    {(editing === 'new' || edited) && <RecordEditor key={edited?.id ?? 'new'} record={edited} profile={profile} api={api}
      onClose={closeEdit} onSave={() => saved('Record saved.')} />}
    {deleting && <DeleteRecord record={deleting} api={api} onClose={() => setDeleting(null)} onDelete={() => saved('Record deleted.')} />}
  </>
}
