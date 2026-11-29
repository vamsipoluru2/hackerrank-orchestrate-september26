import { FactsError } from '../features/finance/financialFacts'
import type { Issue } from '../features/finance/financialFacts'

async function csrf() {
  const response = await fetch('/api/auth/csrf', { credentials: 'include' })
  if (!response.ok) throw new Error('Could not establish a secure session.')
  const body = await response.json() as { token: string }
  return body.token
}

let refreshInFlight: Promise<boolean> | undefined

function refreshAccess(): Promise<boolean> {
  if (!refreshInFlight) {
    const rotate = async () => {
      const response = await fetch('/api/auth/refresh', {
        method: 'POST', credentials: 'include', headers: { 'X-XSRF-TOKEN': await csrf() },
      })
      return response.status === 204
    }
    const locks = globalThis.navigator?.locks
    refreshInFlight = (locks ? locks.request('buy-or-wait-refresh', rotate) : rotate())
      .catch(() => false).finally(() => { refreshInFlight = undefined })
  }
  return refreshInFlight
}

export async function api<T>(path: string, init: RequestInit = {}, acceptedStatuses: number[] = []): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-XSRF-TOKEN', await csrf())
  let response = await fetch(path, { ...init, headers, credentials: 'include' })
  if (response.status === 401 && response.headers.get('X-BOW-Refresh') === 'required' && await refreshAccess()) {
    response = await fetch(path, { ...init, headers, credentials: 'include' })
  }
  if (!response.ok && !acceptedStatuses.includes(response.status)) {
    const body = await response.json().catch(() => null) as { detail?: string; message?: string; fields?: Issue[] } | null
    if (body?.fields?.length) throw new FactsError(body.fields)
    throw new Error(body?.detail ?? body?.message ?? `Request failed (${response.status})`)
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>
}
