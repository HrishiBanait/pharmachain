import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, renderApp, signedIn, stubFetch } from './helpers'

const holding = {
  batchId: 'B-1', org: 'ManufacturerMSP', availableQty: 700, inTransitOutQty: 300, damagedQty: 0, disputedQty: 0,
  product: { medicineName: 'Paracetamol', strength: '500mg', dosageForm: 'tablet' }, batch: { status: 'ACTIVE', expiryDate: '2028-12-31' },
}

function setup(extra?: (m: string, url: string, body: any) => Response | undefined) {
  const me = signedIn('ManufacturerMSP', 'manufacturer')
  const posted: { url: string; body: any }[] = []
  stubFetch((m, url, body) => {
    if (url === '/api/auth/me') return me
    if (m === 'GET' && url === '/api/inventory') return json(200, [holding])
    const r = extra?.(m, url, body)
    if (r) return r
    if (m === 'POST') {
      posted.push({ url, body })
      return json(200, { ok: true })
    }
  })
  return posted
}

describe('Manufacturer dashboard', () => {
  it('registers a product with the typed values and a fresh request id', async () => {
    const posted = setup()
    renderApp('/dashboard')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('New product ID'), 'P-9')
    await user.type(screen.getByLabelText('Medicine name'), 'Paracetamol')
    await user.type(screen.getByLabelText('Strength'), '500mg')
    await user.type(screen.getByLabelText('Dosage form'), 'tablet')
    await user.click(screen.getByRole('button', { name: 'Register product' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Product P-9 registered.')
    expect(posted[0].url).toBe('/api/products')
    expect(posted[0].body).toMatchObject({ product_id: 'P-9', name: 'Paracetamol', strength: '500mg', dosage_form: 'tablet' })
    expect(posted[0].body.request_id).toMatch(/^ui-[A-Za-z0-9-]+$/)
  })

  it('shows the ledger code when a registration is refused', async () => {
    setup((m, url) => (m === 'POST' && url === '/api/products' ? json(409, { detail: { code: 'ERR_ALREADY_EXISTS', message: 'product P-9 already exists' } }) : undefined))
    renderApp('/dashboard')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('New product ID'), 'P-9')
    await user.type(screen.getByLabelText('Medicine name'), 'X')
    await user.type(screen.getByLabelText('Strength'), '1mg')
    await user.type(screen.getByLabelText('Dosage form'), 'tablet')
    await user.click(screen.getByRole('button', { name: 'Register product' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('ERR_ALREADY_EXISTS: product P-9 already exists')
  })

  it('registers a batch with a numeric quantity', async () => {
    const posted = setup()
    renderApp('/dashboard')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Batch ID'), 'B-7')
    await user.type(screen.getByLabelText('Batch product ID'), 'P-9')
    await user.type(screen.getByLabelText('Manufacturing date'), '2026-11-01')
    await user.type(screen.getByLabelText('Expiry date'), '2028-06-30')
    await user.type(screen.getByLabelText('Quantity', { selector: '#b-qty' }), '1000')
    await user.click(screen.getByRole('button', { name: 'Register batch' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Batch B-7 registered.')
    expect(posted[0].url).toBe('/api/batches')
    expect(posted[0].body).toMatchObject({ batch_id: 'B-7', product_id: 'P-9', mfg_date: '2026-11-01', expiry_date: '2028-06-30', initial_qty: 1000, doc_hash: '' })
  })

  it('shows QR codes as images, never as injected markup', async () => {
    const evil = '<svg xmlns="http://www.w3.org/2000/svg"><script>window.hacked=1</script></svg>'
    setup((m, url) =>
      m === 'POST' && url === '/api/batches/B-1/serials'
        ? json(200, { batch_id: 'B-1', serials: [{ serial_id: 'A'.repeat(26), url: 'http://127.0.0.1:5173/v/AAAA', qr_svg: evil }] })
        : undefined,
    )
    const { container } = renderApp('/dashboard')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('QR batch ID'), 'B-1')
    await user.click(screen.getByRole('button', { name: 'Generate QR codes' }))
    const img = await screen.findByAltText('QR code')
    expect(img.getAttribute('src')).toMatch(/^data:image\/svg\+xml/)
    expect(screen.getByText('http://127.0.0.1:5173/v/AAAA')).toBeInTheDocument()
    expect(container.querySelector('svg')).toBeNull()
    expect(container.querySelector('script')).toBeNull()
  })

  it('lists the stock with medicine and status', async () => {
    setup()
    renderApp('/dashboard')
    expect(await screen.findByText('Paracetamol 500mg')).toBeInTheDocument()
    expect(screen.getByText('ACTIVE, expires 2028-12-31')).toBeInTheDocument()
    expect(screen.getByText('700')).toBeInTheDocument()
  })
})
