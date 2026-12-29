import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, renderApp, stubFetch } from './helpers'

async function fillAndSubmit(password: string) {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('Username'), 'alice')
  await user.type(screen.getByLabelText('Password'), password)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
}

describe('Login', () => {
  it('signs in, keeps the token for the tab and shows who is signed in', async () => {
    stubFetch((m, url, body) => {
      if (m === 'POST' && url === '/api/auth/login')
        return body.username === 'alice' && body.password === 'right-password' ? json(200, { access_token: 'tok', token_type: 'bearer', expires_in: 1800 }) : json(401, { detail: 'invalid credentials' })
      if (url === '/api/auth/me') return json(200, { org: 'AuditorMSP', role: 'auditor' })
    })
    renderApp('/login')
    await fillAndSubmit('right-password')
    expect(await screen.findByText(/Signed in as AuditorMSP \(auditor\)/)).toBeInTheDocument()
    expect(sessionStorage.getItem('pharmachain.token')).toBe('tok')
  })

  it('says so when the password is wrong and stores nothing', async () => {
    stubFetch((m, url) => (m === 'POST' && url === '/api/auth/login' ? json(401, { detail: 'invalid credentials' }) : undefined))
    renderApp('/login')
    await fillAndSubmit('wrong-password')
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong username or password.')
    expect(sessionStorage.getItem('pharmachain.token')).toBeNull()
  })

  it('shows the lockout time when too many attempts were made', async () => {
    stubFetch((m, url) => (m === 'POST' && url === '/api/auth/login' ? json(429, { detail: 'too many failed attempts' }, { 'Retry-After': '30' }) : undefined))
    renderApp('/login')
    await fillAndSubmit('whatever-password')
    expect(await screen.findByRole('alert')).toHaveTextContent('Try again in 30 seconds')
  })
})
