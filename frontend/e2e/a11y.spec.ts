import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { adminOrgs, adminUsers, batchView, history, holding, pending, scanFirst } from './data'
import { mockApi, signIn } from './mock'

type Reply = { status?: number; json: unknown }
const ok = (json: unknown) => () => ({ json }) as Reply
const me = (org: string, role: string) => ok({ org, role })

const pages: { name: string; path: string; as?: [string, string]; routes: Record<string, () => Reply> }[] = [
  { name: 'home', path: '/', routes: {} },
  { name: 'sign in', path: '/login', routes: {} },
  { name: 'pack verification', path: '/v/SER1', routes: { 'GET /v/SER1': ok(scanFirst) } },
  { name: 'batch verification', path: '/verify/B-1', routes: { 'GET /verify/B-1': ok(batchView) } },
  { name: 'review queue', path: '/auditor/review', as: ['AuditorMSP', 'auditor'], routes: { 'GET /assessments/pending': ok(pending) } },
  { name: 'manufacturer dashboard', path: '/dashboard', as: ['ManufacturerMSP', 'manufacturer'], routes: { 'GET /inventory': ok([holding]) } },
  { name: 'batch history', path: '/history/B-1', as: ['ManufacturerMSP', 'manufacturer'], routes: { 'GET /batches/B-1/history': ok(history) } },
  { name: 'administration', path: '/admin', as: ['AuditorMSP', 'auditor'], routes: { 'GET /admin/users': ok(adminUsers), 'GET /admin/orgs': ok(adminOrgs) } },
]

async function audit(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  return r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${v.id}: ${v.nodes.length} node(s)`)
}

for (const p of pages) {
  test(`no serious accessibility violations: ${p.name}`, async ({ page }) => {
    const routes = { ...p.routes } as Record<string, () => Reply>
    if (p.as) {
      routes['GET /auth/me'] = me(...p.as)
      await signIn(page)
    }
    await mockApi(page, routes as any)
    await page.goto(p.path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    expect(await audit(page)).toEqual([])
  })
}
