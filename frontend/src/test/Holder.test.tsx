import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, renderApp, signedIn, stubFetch } from './helpers'

const incoming = { transferId: 'T1', batchId: 'B-1', fromOrg: 'ManufacturerMSP', toOrg: 'WholesalerMSP', type: 'FORWARD', qty: 300, status: 'PENDING', flagged: true, riskBand: 'HIGH' }
const holding = (org: string) => ({ batchId: 'B-1', org, availableQty: 300, inTransitOutQty: 0, damagedQty: 0, disputedQty: 0 })
const sent = { transfer: { ...incoming, transferId: 'T-new', qty: 10, toOrg: 'DistributorMSP' }, risk: { risk_band: 'HIGH', risk_score: 0.91234, reason_codes: [], model_version: 'pc-risk-0.1.0' }, flagged_for_review: true, advisory: true }

function setup(org: string, role: string, extra?: (m: string, url: string, body: any) => Response | undefined) {
  const me = signedIn(org, role)
  const posted: { url: string; body: any }[] = []
  stubFetch((m, url, body) => {
    if (url === '/api/auth/me') return me
    if (m === 'GET' && url === '/api/incoming') return json(200, org === 'WholesalerMSP' ? [incoming] : [])
    if (m === 'GET' && url === '/api/inventory') return json(200, [holding(org)])
    const r = extra?.(m, url, body)
    if (r) return r
    if (m === 'POST') {
      posted.push({ url, body })
      return json(200, url.endsWith('/transfers') ? sent : { ok: true })
    }
  })
  return posted
}

describe('Stock dashboard', () => {
  it('confirms a short delivery with the quantity actually received', async () => {
    const posted = setup('WholesalerMSP', 'wholesaler')
    renderApp('/dashboard')
    expect(await screen.findByText('T1')).toBeInTheDocument()
    expect(screen.getByText('Marked for review')).toBeInTheDocument()
    const user = userEvent.setup()
    const field = screen.getByLabelText('Received quantity')
    expect(field).toHaveValue(300)
    await user.clear(field)
    await user.type(field, '280')
    await user.click(screen.getByRole('button', { name: 'Confirm receipt' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Receipt recorded.')
    expect(posted[0].url).toBe('/api/batches/B-1/receive')
    expect(posted[0].body).toMatchObject({ transfer_id: 'T1', received_qty: 280 })
    expect(posted[0].body.request_id).toMatch(/^rc-/)
  })

  it('refuses an impossible received quantity without calling the server', async () => {
    const posted = setup('WholesalerMSP', 'wholesaler')
    renderApp('/dashboard')
    const field = await screen.findByLabelText('Received quantity')
    const user = userEvent.setup()
    await user.clear(field)
    await user.type(field, '301')
    await user.click(screen.getByRole('button', { name: 'Confirm receipt' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('from 0 to 300')
    expect(posted).toHaveLength(0)
  })

  it('ships stock and shows the risk result with the review flag', async () => {
    const posted = setup('WholesalerMSP', 'wholesaler')
    renderApp('/dashboard')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Quantity'), '10')
    await user.click(screen.getByRole('button', { name: 'Ship stock' }))
    const box = await screen.findByText(/Risk: HIGH \(score 0\.912\)/)
    expect(box).toBeInTheDocument()
    expect(screen.getByText(/Marked for review by an auditor/)).toBeInTheDocument()
    expect(posted.find((p) => p.url === '/api/transfers')!.body).toMatchObject({ batch_id: 'B-1', to_org: 'DistributorMSP', qty: 10, type: 'FORWARD' })
  })

  it('pharmacies return stock to the distributor', async () => {
    const posted = setup('PharmacyMSP', 'pharmacy')
    renderApp('/dashboard')
    const user = userEvent.setup()
    expect(await screen.findByText(/return stock to the distributor/)).toBeInTheDocument()
    await user.type(screen.getByLabelText('Quantity'), '5')
    await user.click(screen.getByRole('button', { name: 'Ship stock' }))
    await screen.findByText(/Risk: HIGH/)
    expect(posted.find((p) => p.url === '/api/transfers')!.body).toMatchObject({ to_org: 'DistributorMSP', type: 'RETURN', qty: 5 })
  })

  it('shows the ledger code when a transfer is refused', async () => {
    setup('WholesalerMSP', 'wholesaler', (m, url) =>
      m === 'POST' && url === '/api/transfers' ? json(409, { detail: { code: 'ERR_INSUFFICIENT_QUANTITY', message: 'requested 999, available 300' } }) : undefined,
    )
    renderApp('/dashboard')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Quantity'), '999')
    await user.click(screen.getByRole('button', { name: 'Ship stock' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('ERR_INSUFFICIENT_QUANTITY: requested 999, available 300')
  })

  it('says the outcome is unknown when the ledger is unavailable', async () => {
    setup('WholesalerMSP', 'wholesaler', (m, url) => (m === 'POST' && url === '/api/transfers' ? json(503, { detail: 'ledger unavailable, retry later' }) : undefined))
    renderApp('/dashboard')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Quantity'), '10')
    await user.click(screen.getByRole('button', { name: 'Ship stock' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('may or may not have been recorded')
  })
})
