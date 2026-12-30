import { expect, test } from '@playwright/test'
import { pending } from './data'
import { mockApi } from './mock'

test('an auditor signs in, reviews a flagged transfer and signs out', async ({ page }) => {
  const hits = await mockApi(page, {
    'POST /auth/login': (b) => (b.password === 'right-password-1' ? { json: { access_token: 't', token_type: 'bearer', expires_in: 1800 } } : { status: 401, json: { detail: 'invalid credentials' } }),
    'GET /auth/me': () => ({ json: { org: 'AuditorMSP', role: 'auditor' } }),
    'GET /assessments/pending': () => ({ json: pending }),
    'POST /assessments/A-1/review': (b) => ({ json: { assessment_id: 'A-1', review_status: b.decision } }),
  })
  await page.goto('/login')
  await page.getByLabel('Username').fill('alice')
  await page.getByLabel('Password').fill('wrong-password-1')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toHaveText('Wrong username or password.')
  await page.getByLabel('Password').fill('right-password-1')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Signed in as AuditorMSP (auditor)')).toBeVisible()
  await page.getByRole('link', { name: 'Review queue' }).click()
  await expect(page.getByText('T1', { exact: true })).toBeVisible()
  await page.getByLabel('Note').fill('checked the invoices')
  await page.getByRole('button', { name: 'Clear' }).click()
  await expect(page.getByRole('status')).toHaveText('Review recorded.')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('link', { name: 'Sign in' })).toBeVisible()
  expect(hits).toContain('POST /assessments/A-1/review')
})
