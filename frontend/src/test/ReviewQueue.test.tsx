import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, renderApp, signedIn, stubFetch } from './helpers'

const item = {
  assessment_id: 'A-1', transfer_id: 'T1', batch_id: 'B-1', created_ts: '2026-12-20T10:00:00Z', model_version: 'pc-risk-0.1.0',
  risk_score: 0.91234, risk_band: 'HIGH', reason_codes: ['QTY_DEVIATION'],
}

describe('ReviewQueue', () => {
  it('is closed to other roles and never even requests the data', async () => {
    const me = signedIn('ManufacturerMSP', 'manufacturer')
    const f = stubFetch((_m, url) => (url === '/api/auth/me' ? me : undefined))
    renderApp('/auditor/review')
    expect(await screen.findByRole('alert')).toHaveTextContent(/auditor role/)
    expect(f.mock.calls.some((c) => String(c[0]).includes('/assessments/pending'))).toBe(false)
  })

  it('lists flagged transfers and records a decision with the note', async () => {
    const me = signedIn('AuditorMSP', 'auditor')
    const posted: unknown[] = []
    stubFetch((m, url, body) => {
      if (url === '/api/auth/me') return me
      if (m === 'GET' && url === '/api/assessments/pending') return json(200, [item])
      if (m === 'POST' && url === '/api/assessments/A-1/review') {
        posted.push(body)
        return json(200, { assessment_id: 'A-1', review_status: 'CLEARED' })
      }
    })
    renderApp('/auditor/review')
    expect(await screen.findByText('T1')).toBeInTheDocument()
    expect(screen.getByText(/0\.912/)).toBeInTheDocument()
    expect(screen.getByText(/QTY_DEVIATION/)).toBeInTheDocument()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Note'), 'checked invoices')
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Review recorded.')
    expect(screen.queryByText('T1')).toBeNull()
    expect(posted).toEqual([{ decision: 'CLEARED', note: 'checked invoices' }])
  })

  it('keeps the item and shows the reason when the server refuses the decision', async () => {
    const me = signedIn('AuditorMSP', 'auditor')
    stubFetch((m, url) => {
      if (url === '/api/auth/me') return me
      if (m === 'GET' && url === '/api/assessments/pending') return json(200, [item])
      if (m === 'POST') return json(409, { detail: 'assessment is CLEARED, not PENDING_REVIEW' })
    })
    renderApp('/auditor/review')
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Escalate' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/not PENDING_REVIEW/)
    expect(screen.getByText('T1')).toBeInTheDocument()
  })
})
