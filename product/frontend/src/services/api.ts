import { FactsError } from '../features/finance/financialFacts'
import type { Issue } from '../features/finance/financialFacts'

export const SESSION_EXPIRED = 'buy-or-wait-session-expired'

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
  const writes = !['GET', 'HEAD', 'OPTIONS'].includes(method)
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (writes) headers.set('X-XSRF-TOKEN', await csrf())
  let response = await fetch(path, { ...init, headers, credentials: 'include' })
  if (response.status === 401 && response.headers.get('X-BOW-Refresh') === 'required' && await refreshAccess()) {
    if (writes) headers.set('X-XSRF-TOKEN', await csrf())
    response = await fetch(path, { ...init, headers, credentials: 'include' })
  }
  if (!response.ok && !acceptedStatuses.includes(response.status)) {
    const protectedData = path.startsWith('/api/') && !path.startsWith('/api/auth/')
    if (typeof window !== 'undefined' && (protectedData || path === '/api/auth/me')) {
      // A 403 can also be an active session's access or CSRF error.
      const session = protectedData && response.status === 403
        ? await fetch('/api/auth/me', { credentials: 'include' }).catch(() => null) : null
      if (response.status === 401 || session?.status === 403 ||
          (session?.status === 401 && session.headers.get('X-BOW-Refresh') !== 'required')) {
        window.dispatchEvent(new Event(SESSION_EXPIRED))
        throw new Error('Your session expired. Sign in again to continue.')
      }
    }
    const body = await response.json().catch(() => null) as { detail?: string; message?: string; fields?: Issue[] } | null
    if (body?.fields?.length) throw new FactsError(body.fields)
    throw new Error(body?.detail ?? body?.message ?? `Request failed (${response.status})`)
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>
}
