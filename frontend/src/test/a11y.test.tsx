import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { titleFor } from '../titles'
import { renderApp, stubFetch } from './helpers'

describe('navigation accessibility', () => {
  it('has a distinct title for every route', () => {
    const paths = ['/', '/login', '/dashboard', '/history/B-1', '/verify/B-1', '/v/SER1', '/auditor/review', '/auditor/rejected', '/auditor/duplicates', '/admin']
    const titles = paths.map(titleFor)
    expect(new Set(titles).size).toBe(paths.length)
    expect(titleFor('/nowhere')).toBe('Page not found')
  })

  it('offers a skip link that targets a focusable main region', () => {
    stubFetch(() => undefined)
    renderApp('/')
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main')
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main')
    expect(screen.getByRole('main')).toHaveAttribute('tabindex', '-1')
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument()
  })

  it('sets the page title on load and when the route changes', async () => {
    stubFetch(() => undefined)
    renderApp('/')
    expect(document.title).toBe('Verify a batch · PharmaChain')
    await userEvent.setup().click(screen.getByRole('link', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(document.title).toBe('Sign in · PharmaChain')
  })

  it('moves focus to the main region after navigating', async () => {
    stubFetch(() => undefined)
    renderApp('/')
    await userEvent.setup().click(screen.getByRole('link', { name: 'Sign in' }))
    await screen.findByRole('heading', { name: 'Sign in' })
    expect(document.activeElement).toBe(screen.getByRole('main'))
  })
})
