import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { renderApp, stubFetch } from './helpers'

describe('route guards', () => {
  it('sends a visitor without a session from an auditor page to the sign-in form', async () => {
    const f = stubFetch(() => undefined)
    renderApp('/auditor/review')
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(f).not.toHaveBeenCalled()
  })
})
