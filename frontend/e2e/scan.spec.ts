import { expect, test } from '@playwright/test'
import { scanFirst, scanRepeat } from './data'
import { mockApi } from './mock'

test('a first scan shows the product and no warning', async ({ page }) => {
  await mockApi(page, { 'GET /v/SER1': () => ({ json: scanFirst }) })
  await page.goto('/v/SER1')
  await expect(page.getByText('Paracetamol')).toBeVisible()
  await expect(page.getByText('First verification of this pack.')).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a repeat scan raises a visible warning, and the scan is requested exactly once', async ({ page }) => {
  const hits = await mockApi(page, { 'GET /v/SER1': () => ({ json: scanRepeat }) })
  await page.goto('/v/SER1')
  await expect(page.getByRole('alert')).toContainText('already verified 1 time')
  expect(hits.filter((h) => h === 'GET /v/SER1')).toHaveLength(1)
})

test('an unknown pack says it is not registered', async ({ page }) => {
  await mockApi(page, { 'GET /v/NOPE': () => ({ status: 404, json: { detail: { registered: false } } }) })
  await page.goto('/v/NOPE')
  await expect(page.getByRole('alert')).toContainText('not registered')
})
