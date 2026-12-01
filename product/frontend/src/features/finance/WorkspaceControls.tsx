import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent, ReactNode } from 'react'
import { X } from 'lucide-react'
import { FactsError, issueText } from './financialFacts'
import type { Api, Issue } from './financialFacts'

export type Page<T> = { items: T[]; page: number; size: number; totalElements: number; totalPages: number; hasNext: boolean; hasPrevious: boolean }

export function useResource<T>(api: Api, path: string | null) {
  const [revision, setRevision] = useState(0)
  const [state, setState] = useState<{ key: string; value?: T; error?: string }>({ key: '' })
  const key = path == null ? '' : path + '#' + revision
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    api<T>(path, { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setState({ key, value })
    }).catch(cause => {
      if (!controller.signal.aborted) setState({ key, error: cause instanceof Error ? cause.message : 'Try again in a moment.' })
    })
    return () => controller.abort()
  }, [api, path, key])
  const current = state.key === key ? state : undefined
  return { value: current?.value, error: current?.error, loading: path != null && !current, reload: () => setRevision(r => r + 1) }
}

export function QueryStatus({ loading, error, retry }: { loading: boolean; error?: string; retry: () => void }) {
  if (loading) return <p className="workspace-status" role="status">Loading…</p>
  if (error) return <div className="form-error" role="alert"><p>{error}</p><button className="button secondary" onClick={retry}>Try again</button></div>
  return null
}

export function Pagination<T>({ data, onPage }: { data: Page<T>; onPage: (page: number) => void }) {
  const { page, size, totalPages, totalElements, items, hasNext, hasPrevious } = data
  const pages = Array.from(new Set([0, page - 1, page, page + 1, totalPages - 1]))
    .filter(p => p >= 0 && p < totalPages).sort((a,b) => a - b)
  return <div className="pagination">
    <p role="status">Showing {items.length ? page * size + 1 : 0}–{items.length ? page * size + items.length : 0} of {totalElements}</p>
    {totalPages > 1 && <nav aria-label="Pagination" className="pagination-controls">
      <button className="button secondary" disabled={!hasPrevious} onClick={() => onPage(page - 1)}>Previous</button>
      {pages.map((p, i) => <span key={p}>{i > 0 && p > pages[i - 1] + 1 && <span aria-hidden="true">… </span>}
        <button className={'button ' + (p === page ? 'primary' : 'secondary')} aria-label={'Page ' + (p + 1)}
          aria-current={p === page ? 'page' : undefined} onClick={() => onPage(p)}>{p + 1}</button></span>)}
      <button className="button secondary" disabled={!hasNext} onClick={() => onPage(page + 1)}>Next</button>
    </nav>}
  </div>
}

export function Modal({ title, busy, dirty, onClose, children }: {
  title: string; busy?: boolean; dirty?: boolean; onClose: () => void; children: (requestClose: () => void) => ReactNode
}) {
  const id = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const discard = useRef<HTMLButtonElement>(null)
  const [confirming, setConfirming] = useState(false)
  useLayoutEffect(() => {
    const node = dialog.current
    const previous = document.activeElement
    if (!node) return
    node.showModal()
    node.querySelector<HTMLElement>('[data-initial-focus]')?.focus()
    return () => {
      node.close()
      if (previous instanceof HTMLElement && previous !== document.body && previous.isConnected) previous.focus()
      else document.querySelector<HTMLElement>('[data-route-focus]')?.focus()
    }
  }, [])
  useEffect(() => { if (confirming) discard.current?.focus() }, [confirming])
  function close() {
    if (busy) return
    if (dirty) setConfirming(true)
    else onClose()
  }
  function trap(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.key !== 'Tab') return
    const elements = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(
      'button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], summary, [tabindex="0"]'))
      .filter(node => node.tabIndex >= 0 && !node.closest('[inert]') && node.getClientRects().length > 0)
    const first = elements[0]
    const last = elements.at(-1)
    if (event.shiftKey && document.activeElement === first && last) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last && first) {
      event.preventDefault()
      first.focus()
    }
  }
  return <dialog ref={dialog} className="finance-dialog" aria-labelledby={id}
    onCancel={event => { event.preventDefault(); close() }} onKeyDown={trap}>
    <div className="dialog-header"><h2 id={id}>{title}</h2>
      <button type="button" className="icon-button dialog-close" disabled={busy} onClick={close} aria-label="Close dialog"><X size={21} /></button></div>
    {confirming && <div className="discard-box" role="alert">
      <p>Discard your unsaved changes?</p>
      <div className="dialog-actions"><button ref={discard} type="button" className="button secondary" onClick={() => {
        setConfirming(false)
        requestAnimationFrame(() => dialog.current?.querySelector<HTMLElement>('[data-initial-focus]')?.focus())
      }}>Keep editing</button>
        <button type="button" className="button primary" onClick={onClose}>Discard changes</button></div>
    </div>}
    <div className="dialog-body" inert={confirming}>{children(close)}</div>
  </dialog>
}

export function FieldFeedback({ messages, id }: { messages: string[]; id: string }) {
  return messages.length > 0 && <div className="form-feedback" id={id}>{messages.map(message => <p key={message}>{message}</p>)}</div>
}

export function IssueList({ issues }: { issues: Issue[] }) {
  return issues.length > 0 && <ul className="fact-issues" role="alert">{issues.map((issue, i) => {
    const record = /^records\[(\d+)\]/.exec(issue.path)
    return <li key={i}>{issueText(issue).slice(issue.path.length + 2)} {record &&
      <a href={'/records?record=' + record[1]}>Review record #{record[1]}</a>}</li>
  })}</ul>
}

export function FormError({ error }: { error: unknown }) {
  if (!error) return null
  if (error instanceof FactsError && error.fields.length > 0) return <IssueList issues={error.fields} />
  return <p className="form-error" role="alert">{error instanceof Error ? error.message : 'Could not save your changes. Try again.'}</p>
}
