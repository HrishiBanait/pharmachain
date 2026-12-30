import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, renderApp, signedIn, stubFetch } from './helpers'

const value = { initialQty: 1000, expiryDate: '2028-06-30', manufacturerOrg: 'ManufacturerMSP' }
const data = {
  batchHistory: [
    { txId: 't1', timestamp: '2026-12-01T10:00:00Z', isDelete: false, value: { ...value, status: 'ACTIVE' } },
    { txId: 't2', timestamp: '2026-12-03T10:00:00Z', isDelete: false, value: { ...value, status: 'QUARANTINED', statusReason: 'lab check' } },
  ],
  transfers: [{ transferId: 'T1', fromOrg: 'ManufacturerMSP', toOrg: 'WholesalerMSP', type: 'FORWARD', qty: 300, status: 'RECEIVED', flagged: true,
    createdTs: '2026-12-02T10:00:00Z', receivedQty: 300, receivedTs: '2026-12-02T12:00:00Z' }],
}

describe('History page', () => {
  it('shows one chronological timeline', async () => {
    const me = signedIn('ManufacturerMSP', 'manufacturer')
    stubFetch((_m, url) => (url === '/api/auth/me' ? me : url === '/api/batches/B-1/history' ? json(200, data) : undefined))
    renderApp('/history/B-1')
    const items = (await screen.findAllByRole('listitem')).map((li) => li.textContent ?? '')
    expect(items).toHaveLength(4)
    expect(items[0]).toContain('Batch registered by ManufacturerMSP: 1000 units')
    expect(items[1]).toContain('Shipped 300 units from ManufacturerMSP to WholesalerMSP')
    expect(items[1]).toContain('Marked for review')
    expect(items[2]).toContain('WholesalerMSP received 300 units')
    expect(items[3]).toContain('Batch status changed to QUARANTINED: lab check')
  })

  it('explains a refusal to a participant with no custody relationship', async () => {
    const me = signedIn('PharmacyMSP', 'pharmacy')
    stubFetch((_m, url) => (url === '/api/auth/me' ? me : json(403, { detail: { code: 'ERR_ROLE_NOT_ALLOWED', message: 'no custody relationship' } })))
    renderApp('/history/B-1')
    expect(await screen.findByRole('alert')).toHaveTextContent('You have no custody relationship with this batch')
  })

  it('says when the batch is not registered', async () => {
    const me = signedIn('ManufacturerMSP', 'manufacturer')
    stubFetch((_m, url) => (url === '/api/auth/me' ? me : json(404, { detail: { code: 'ERR_NOT_FOUND', message: 'nope' } })))
    renderApp('/history/NOPE')
    expect(await screen.findByRole('alert')).toHaveTextContent('Batch NOPE is not registered.')
  })

  it('looks up the batch typed into the form', async () => {
    const me = signedIn('ManufacturerMSP', 'manufacturer')
    const f = stubFetch((_m, url) => (url === '/api/auth/me' ? me : url === '/api/batches/B-7/history' ? json(200, data) : undefined))
    renderApp('/history')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Batch ID'), 'B-7')
    await user.click(screen.getByRole('button', { name: 'Show history' }))
    expect(await screen.findByRole('heading', { name: 'Batch B-7' })).toBeInTheDocument()
    expect(f.mock.calls.some((c) => c[0] === '/api/batches/B-7/history')).toBe(true)
  })

  it('sends visitors without a session to sign in without calling the server', async () => {
    const f = stubFetch(() => undefined)
    renderApp('/history/B-1')
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(f).not.toHaveBeenCalled()
  })
})
