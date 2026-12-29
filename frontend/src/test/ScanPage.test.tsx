import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { json, renderApp, stubFetch } from './helpers'

const first = {
  registered: true, scan_count: 1, first_scan_ts: '2026-12-20T10:00:00Z', possible_copy: false, message: 'First verification of this pack.',
  batch: { batchId: 'B-1', status: 'ACTIVE', expiryDate: '2028-12-31' }, product: { medicineName: 'Paracetamol', strength: '500mg', dosageForm: 'tablet' }, expired: false,
}

describe('ScanPage', () => {
  it('a first scan shows the product and no warning', async () => {
    stubFetch((m, url) => (m === 'GET' && url === '/api/v/SER1' ? json(200, first) : undefined))
    renderApp('/v/SER1')
    expect(await screen.findByText('Paracetamol')).toBeInTheDocument()
    expect(screen.getByText('First verification of this pack.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('a repeat scan raises a visible warning that is not worded as proof', async () => {
    const repeat = { ...first, scan_count: 2, possible_copy: true, message: 'This pack was already verified 1 time(s) before, first on 2026-12-20T10:00:00Z. This can mean a copied code: check the physical pack.' }
    stubFetch((m, url) => (m === 'GET' && url === '/api/v/SER1' ? json(200, repeat) : undefined))
    renderApp('/v/SER1')
    expect(await screen.findByRole('alert')).toHaveTextContent(/already verified 1 time/)
    expect(screen.getByText(/not proof of a counterfeit/)).toBeInTheDocument()
  })

  it('an unknown pack says it is not registered', async () => {
    stubFetch(() => json(404, { detail: { registered: false } }))
    renderApp('/v/UNKNOWN')
    expect(await screen.findByRole('alert')).toHaveTextContent(/not registered/i)
  })

  it('counts the scan exactly once even when React re-runs effects (StrictMode)', async () => {
    const f = stubFetch((m, url) => (m === 'GET' && url === '/api/v/SER1' ? json(200, first) : undefined))
    renderApp('/v/SER1', true)
    expect(await screen.findByText('Paracetamol')).toBeInTheDocument()
    expect(f.mock.calls.filter((c) => c[0] === '/api/v/SER1')).toHaveLength(1)
  })
})
