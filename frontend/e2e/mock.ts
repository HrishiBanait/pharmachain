import type { Page, Route } from '@playwright/test'

type Reply = { status?: number; json: unknown; headers?: Record<string, string> }
type Handler = (body: any) => Reply

/** Answers every /api/* request from a table keyed "METHOD /path"; anything else is a 404. Returns the list of requests seen. */
export async function mockApi(page: Page, routes: Record<string, Handler>): Promise<string[]> {
  const hits: string[] = []
  await page.route('**/api/**', async (route: Route) => {
    const req = route.request()
    const key = `${req.method()} ${new URL(req.url()).pathname.replace(/^\/api/, '')}`
    hits.push(key)
    const h = routes[key]
    if (!h) return route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ detail: `no mock for ${key}` }) })
    const r = h(req.postData() ? JSON.parse(req.postData()!) : undefined)
    await route.fulfill({ status: r.status ?? 200, contentType: 'application/json', headers: r.headers, body: JSON.stringify(r.json) })
  })
  return hits
}

export const signIn = (page: Page) => page.addInitScript(() => sessionStorage.setItem('pharmachain.token', 'e2e-token'))
