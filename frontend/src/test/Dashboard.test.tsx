import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { json, renderApp, signedIn, stubFetch } from './helpers'

describe('Dashboard routing by role', () => {
  it('sends visitors without a session to sign in', async () => {
    const f = stubFetch(() => undefined)
    renderApp('/dashboard')
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(f).not.toHaveBeenCalled()
  })

  it('shows the manufacturer dashboard to manufacturers', async () => {
    const me = signedIn('ManufacturerMSP', 'manufacturer')
    stubFetch((_m, url) => (url === '/api/auth/me' ? me : url === '/api/inventory' ? json(200, []) : undefined))
    renderApp('/dashboard')
    expect(await screen.findByRole('heading', { name: 'Manufacturer dashboard' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'My dashboard' })).toBeInTheDocument()
  })

  it('shows the stock dashboard to wholesalers, distributors and pharmacies', async () => {
    const me = signedIn('DistributorMSP', 'distributor')
    stubFetch((_m, url) => (url === '/api/auth/me' ? me : url === '/api/inventory' || url === '/api/incoming' ? json(200, []) : undefined))
    renderApp('/dashboard')
    expect(await screen.findByRole('heading', { name: 'Stock dashboard' })).toBeInTheDocument()
    expect(await screen.findByText('No shipments are waiting for you.')).toBeInTheDocument()
  })

  it('sends auditors to the review queue', async () => {
    const me = signedIn('AuditorMSP', 'auditor')
    stubFetch((_m, url) => (url === '/api/auth/me' ? me : url === '/api/assessments/pending' ? json(200, []) : undefined))
    renderApp('/dashboard')
    expect(await screen.findByRole('heading', { name: 'Review queue' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'My dashboard' })).toBeNull()
  })
})