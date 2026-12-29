const KEY = 'pharmachain.token'

export const getToken = () => sessionStorage.getItem(KEY)
export const setToken = (t: string) => sessionStorage.setItem(KEY, t)
export const clearToken = () => sessionStorage.removeItem(KEY)

let onUnauthorized: () => void = () => {}
export const setUnauthorizedHandler = (fn: () => void) => {
  onUnauthorized = fn
}

function describe(detail: unknown): string | undefined {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return 'The request was not valid.'
  if (detail && typeof detail === 'object') {
    const o = detail as Record<string, unknown>
    if (typeof o.message === 'string') return typeof o.code === 'string' ? `${o.code}: ${o.message}` : o.message
    if (typeof o.code === 'string') return o.code
  }
  return undefined
}

export class ApiError extends Error {
  status: number
  detail: unknown
  retryAfter?: number
  constructor(status: number, detail: unknown, retryAfter?: number) {
    super(describe(detail) ?? `Request failed (HTTP ${status})`)
    this.status = status
    this.detail = detail
    this.retryAfter = retryAfter
  }
}

export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Request failed. Check your connection.')

type Init = { method?: string; body?: unknown; auth?: boolean }

export async function api<T>(path: string, init: Init = {}): Promise<T> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (init.auth !== false && token) headers.Authorization = `Bearer ${token}`
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api${path}`, {
    method: init.method ?? 'GET',
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  })
  let data: unknown = null
  try {
    data = await res.json()
  } catch {
    /* empty or non-JSON body */
  }
  if (res.ok) return data as T
  const detail = data && typeof data === 'object' && 'detail' in data ? (data as { detail: unknown }).detail : data
  if (res.status === 401 && token && init.auth !== false) {
    clearToken()
    onUnauthorized()
  }
  const ra = Number(res.headers.get('Retry-After'))
  throw new ApiError(res.status, detail, Number.isFinite(ra) && ra > 0 ? ra : undefined)
}
