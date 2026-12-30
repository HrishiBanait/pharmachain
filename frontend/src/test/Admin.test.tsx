
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, renderApp, signedIn, stubFetch } from './helpers'
import { screen, within } from '@testing-library/react'

const users = [
  { username: 'alice', org: 'AuditorMSP', role: 'auditor', active: true },
  { username: 'mike', org: 'ManufacturerMSP', role: 'manufacturer', active: true },
]
const orgs = [
  { org: 'AuditorMSP', role: 'auditor' }, { org: 'ManufacturerMSP', role: 'manufacturer' }, { org: 'PharmacyMSP', role: 'pharmacy' },
]

function setup(extra?: (m: string, url: string, body: any) => Response | undefined) {
  const me = signedIn('AuditorMSP', 'auditor')
  const posted: { url: string; body: any }[] = []
  const f = stubFetch((m, url, body) => {
    if (url === '/api/auth/me') return me
    if (m === 'GET' && url === '/api/admin/users') return json(200, users)
    if (m === 'GET' && url === '/api/admin/orgs') return json(200, orgs)
    const r = extra?.(m, url, body)
    if (r) return r
    if (m === 'POST') {
      posted.push({ url, body })
      return json(200, { ok: true })
    }
  })
  return { posted, f }
}

describe('Participants and users', () => {
  it('lists users with their status', async () => {
    setup()
    renderApp('/admin')
    expect(await screen.findByText('mike')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Deactivate mike' })).toBeInTheDocument()
    expect(screen.getAllByText('active')).toHaveLength(2)
  })

  it('creates a user whose role follows the chosen organization', async () => {
    const { posted } = setup()
    renderApp('/admin')
    const user = userEvent.setup()
    const orgSelect = await screen.findByLabelText('Organization')
    await within(orgSelect).findByText('PharmacyMSP')
    await user.selectOptions(orgSelect, 'PharmacyMSP')
    expect(screen.getByText('Role: pharmacy')).toBeInTheDocument()
    await user.type(screen.getByLabelText('New username'), 'rita')
    await user.type(screen.getByLabelText('Password'), 'long-enough-pass')
    await user.click(screen.getByRole('button', { name: 'Create user' }))
    expect(await screen.findByRole('status')).toHaveTextContent('User rita created.')
    expect(posted[0]).toEqual({ url: '/api/admin/users', body: { username: 'rita', org: 'PharmacyMSP', role: 'pharmacy', password: 'long-enough-pass' } })
  })

  it("shows the server's reason when a user cannot be created", async () => {
    setup((m, url) => (m === 'POST' && url === '/api/admin/users' ? json(422, { detail: 'password must be at least 12 characters' }) : undefined))
    renderApp('/admin')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('New username'), 'rita')
    await user.type(screen.getByLabelText('Password'), 'short')
    await user.click(screen.getByRole('button', { name: 'Create user' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('password must be at least 12 characters')
  })

  it('deactivates a user', async () => {
    const { posted } = setup()
    renderApp('/admin')
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Deactivate mike' }))
    expect(await screen.findByRole('status')).toHaveTextContent('mike is now inactive.')
    expect(posted[0]).toEqual({ url: '/api/admin/users/mike/active', body: { active: false } })
  })

  it('shows the refusal to deactivate the last active auditor', async () => {
    setup((m, url) => (m === 'POST' && url.endsWith('/alice/active') ? json(409, { detail: 'cannot deactivate the last active auditor' }) : undefined))
    renderApp('/admin')
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Deactivate alice' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('cannot deactivate the last active auditor')
  })

  it('updates a participant status on the ledger', async () => {
    const { posted, f } = setup()
    renderApp('/admin')
    await screen.findByText('mike')
    console.log('ADMIN FETCH CALLS:', f.mock.calls)
    console.log('ORGANIZATION SELECT:', screen.getByLabelText('Participant organization').innerHTML)
    const user = userEvent.setup()
    await user.selectOptions(screen.getByLabelText('Participant organization'), 'PharmacyMSP')
    await user.selectOptions(screen.getByLabelText('Credential status'), 'REVOKED')
    await user.click(screen.getByRole('button', { name: 'Update participant' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Participant PharmacyMSP is now REVOKED.')
    expect(posted[0].url).toBe('/api/admin/participants')
    expect(posted[0].body).toMatchObject({ org: 'PharmacyMSP', role: 'pharmacy', status: 'REVOKED' })
    expect(posted[0].body.request_id).toMatch(/^pt-/)
  })

  it('is closed to other roles and requests nothing', async () => {
    const me = signedIn('ManufacturerMSP', 'manufacturer')
    const f = stubFetch((_m, url) => (url === '/api/auth/me' ? me : undefined))
    renderApp('/admin')
    expect(await screen.findByRole('alert')).toHaveTextContent(/auditor role/)
    expect(f.mock.calls.some((c) => String(c[0]).includes('/admin/'))).toBe(false)
  })
})
