import { expect, test } from '@playwright/test'
import { mockApi } from './mock'

test('the skip link is the first tab stop and moves focus to the main region', async ({ page }) => {
  await page.goto('/')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#main')).toBeFocused()
})

test('the sign-in form can be completed with the keyboard alone', async ({ page }) => {
  await mockApi(page, {
    'POST /auth/login': () => ({ json: { access_token: 't', token_type: 'bearer', expires_in: 1800 } }),
    'GET /auth/me': () => ({ json: { org: 'AuditorMSP', role: 'auditor' } }),
    'GET /assessments/pending': () => ({ json: [] }),
  })
  await page.goto('/login')
  await page.getByLabel('Username').focus()
  await page.keyboard.type('alice')
  await page.keyboard.press('Tab')
  await page.keyboard.type('a-long-password')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Signed in as AuditorMSP (auditor)')).toBeVisible()
})
