import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import indexHtml from '../../index.html?raw'
import Inventory from '../components/Inventory'
import css from '../styles.css?raw'
import { renderApp, stubFetch } from './helpers'

const sources = import.meta.glob<string>(['../**/*.tsx', '!../test/**'], { query: '?raw', import: 'default', eager: true })

const vars = (block: string): Record<string, string> =>
  Object.fromEntries([...block.matchAll(/--([a-z-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)].map((m) => [m[1], m[2].toLowerCase()]))
const light = vars(css.match(/:root\s*\{([^}]*)\}/)![1])
const dark = vars(css.match(/@media \(prefers-color-scheme: dark\)\s*\{\s*:root\s*\{([^}]*)\}/)![1])

const luminance = (hex: string) => {
  const n = parseInt(hex.slice(1), 16)
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const c = v / 255
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

const TEXT_PAIRS = [['text', 'bg'], ['text', 'surface'], ['muted', 'bg'], ['muted', 'surface'], ['link', 'bg'], ['link', 'surface'], ['header-fg', 'header-bg'],
  ['primary-fg', 'primary'], ['primary-fg', 'primary-hover'], ['ok-fg', 'ok-bg'], ['warn-fg', 'warn-bg'], ['bad-fg', 'bad-bg'], ['text', 'th-bg']]
const UI_PAIRS = [['focus', 'bg'], ['focus', 'surface']]

function check(palette: Record<string, string>) {
  for (const [fg, bg] of TEXT_PAIRS) expect(contrast(palette[fg], palette[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5)
  for (const [fg, bg] of UI_PAIRS) expect(contrast(palette[fg], palette[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(3)
}

describe('theme', () => {
  it('meets WCAG AA contrast in the light scheme', () => {
    check(light)
  })

  it('meets WCAG AA contrast in the dark scheme, and overrides every surface and text colour', () => {
    for (const k of ['bg', 'surface', 'text', 'muted', 'link', 'header-bg', 'primary', 'primary-hover', 'ok-bg', 'ok-fg', 'warn-bg', 'warn-fg', 'bad-bg', 'bad-fg', 'th-bg', 'focus'])
      expect(dark[k], `the dark scheme must define --${k}`).toBeDefined()
    check({ ...light, ...dark })
  })

  it('is self-contained and works under a strict content-security policy', () => {
    expect(css).not.toMatch(/url\(|@import|https?:\/\/|!important|expression\(/)
  })

  it('has the responsive, motion, print and focus rules', () => {
    for (const rule of ['@media (prefers-color-scheme: dark)', '@media (prefers-reduced-motion: no-preference)', '@media (max-width: 40rem)', '@media print', ':focus-visible', '.skip:focus', '.table-wrap', '.sr {'])
      expect(css, rule).toContain(rule)
  })

  it('styles every class that a component uses', () => {
    const used = new Set<string>()
    for (const text of Object.values(sources)) for (const m of text.matchAll(/className="([^"]+)"/g)) m[1].split(/\s+/).forEach((c) => used.add(c))
    expect(used.size).toBeGreaterThanOrEqual(8)
    const missing = [...used].filter((c) => !new RegExp(`\\.${c.replace(/-/g, '\\-')}(?![A-Za-z0-9_-])`).test(css))
    expect(missing).toEqual([])
  })

  it('wraps every table so it scrolls instead of breaking the page on small screens', () => {
    const withTables = Object.entries(sources).filter(([, t]) => t.includes('<table>'))
    expect(withTables.length).toBeGreaterThanOrEqual(4)
    for (const [file, t] of withTables) expect(t.split('<table>').length, file).toBe(t.split('className="table-wrap"').length)
    const { container } = render(
      <MemoryRouter>
        <Inventory items={[{ batchId: 'B-1', org: 'ManufacturerMSP', availableQty: 5, inTransitOutQty: 0, damagedQty: 0, disputedQty: 0 }]} />
      </MemoryRouter>,
    )
    expect(container.querySelector('.table-wrap > table')).not.toBeNull()
  })

  it('renders no inline style attributes, which the content-security policy would block', () => {
    stubFetch(() => undefined)
    for (const path of ['/', '/login']) {
      const { container, unmount } = renderApp(path)
      expect(container.querySelectorAll('[style]'), path).toHaveLength(0)
      unmount()
    }
  })

  it('gives the sign-in and home forms a card', () => {
    stubFetch(() => undefined)
    for (const path of ['/', '/login']) {
      const { container, unmount } = renderApp(path)
      expect(container.querySelector('form.card.narrow'), path).not.toBeNull()
      unmount()
    }
  })

  it('declares the colour scheme, theme colour and an inline icon, and loads nothing external', () => {
    expect(indexHtml).toContain('<meta name="color-scheme" content="light dark"')
    expect(indexHtml).toContain('<meta name="theme-color"')
    expect(indexHtml).toMatch(/<link rel="icon" href="data:image\/svg\+xml,/)
    expect(indexHtml).not.toMatch(/(?:src|href)="https?:/)
    expect(indexHtml).toContain('<script type="module" src="/src/main.tsx">')
  })
})
