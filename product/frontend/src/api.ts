import { FactsError } from './financialFacts'
import type { Issue } from './financialFacts'

async function csrf() {
  const response = await fetch('/api/auth/csrf', { credentials: 'include' })
  if (!response.ok) throw new Error('Could not establish a secure session.')
  const body = await response.json() as { token: string }
  return body.token
}

export async function api<T>(path: string, init: RequestInit = {}, acceptedStatuses: number[] = []): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-XSRF-TOKEN', await csrf())
  const response = await fetch(path, { ...init, headers, credentials: 'include' })
  if (!response.ok && !acceptedStatuses.includes(response.status)) {
    const body = await response.json().catch(() => null) as { detail?: string; message?: string; fields?: Issue[] } | null
    if (body?.fields?.length) throw new FactsError(body.fields)
    throw new Error(body?.detail ?? body?.message ?? `Request failed (${response.status})`)
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>
}
