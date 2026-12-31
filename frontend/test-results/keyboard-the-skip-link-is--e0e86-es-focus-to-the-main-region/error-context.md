# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: keyboard.spec.ts >> the skip link is the first tab stop and moves focus to the main region
- Location: e2e/keyboard.spec.ts:4:1

# Error details

```
Error: expect(locator).toBeFocused() failed

Locator:  getByRole('link', { name: 'Skip to content' })
Expected: focused
Received: inactive
Timeout:  5000ms

Call log:
  - Expect "toBeFocused" getByRole('link', { name: 'Skip to content' }) with timeout 5000ms
  - waiting for getByRole('link', { name: 'Skip to content' })
    - waiting for "http://127.0.0.1:5173/" navigation to finish...
    - navigated to "http://127.0.0.1:5173/"
    13 × locator resolved to <a class="skip" href="#main">Skip to content</a>
       - unexpected value "inactive"

```

```yaml
- link "Skip to content":
  - /url: "#main"
```

# Test source

```ts
  1  | import { expect, test } from '@playwright/test'
  2  | import { mockApi } from './mock'
  3  | 
  4  | test('the skip link is the first tab stop and moves focus to the main region', async ({ page }) => {
  5  |   await page.goto('/')
  6  |   await page.keyboard.press('Tab')
> 7  |   await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
     |                                                                     ^ Error: expect(locator).toBeFocused() failed
  8  |   await page.keyboard.press('Enter')
  9  |   await expect(page.locator('#main')).toBeFocused()
  10 | })
  11 | 
  12 | test('the sign-in form can be completed with the keyboard alone', async ({ page }) => {
  13 |   await mockApi(page, {
  14 |     'POST /auth/login': () => ({ json: { access_token: 't', token_type: 'bearer', expires_in: 1800 } }),
  15 |     'GET /auth/me': () => ({ json: { org: 'AuditorMSP', role: 'auditor' } }),
  16 |     'GET /assessments/pending': () => ({ json: [] }),
  17 |   })
  18 |   await page.goto('/login')
  19 |   await page.getByLabel('Username').focus()
  20 |   await page.keyboard.type('alice')
  21 |   await page.keyboard.press('Tab')
  22 |   await page.keyboard.type('a-long-password')
  23 |   await page.keyboard.press('Enter')
  24 |   await expect(page.getByText('Signed in as AuditorMSP (auditor)')).toBeVisible()
  25 | })
  26 | 
```