import { StrictMode } from 'react'
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import App from '../App'
import { AuthProvider } from '../auth'

export function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } })
}

/** Replaces fetch. The handler returns a Response, or undefined for "no such route" (answered with 404). */
export function stubFetch(handler: (method: string, url: string, body: any) => Response | undefined) {
  const fn = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    return handler(method, String(url), body) ?? json(404, { detail: `no stub for ${method} ${String(url)}` })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

/** Pretends a user is already signed in: stores a token and returns the /auth/me answer for the stub. */
export function signedIn(org: string, role: string) {
  sessionStorage.setItem('pharmachain.token', 'test-token')
  return json(200, { org, role })
}

export function renderApp(path = '/', strict = false) {
  const tree = (
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>
  )
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree)
}
