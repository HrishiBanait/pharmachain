import { describe, expect, it, vi } from 'vitest'
import { api, ApiError, getToken, setToken, setUnauthorizedHandler } from '../api'
import { json, stubFetch } from './helpers'

describe('api', () => {
  it('sends the bearer token only when asked to', async () => {
    const f = stubFetch(() => json(200, { ok: true }))
    setToken('abc')
    await api('/x')
    await api('/y', { auth: false })
    const headers = (i: number) => (f.mock.calls[i][1] as RequestInit).headers as Record<string, string>
    expect(f.mock.calls[0][0]).toBe('/api/x')
    expect(headers(0).Authorization).toBe('Bearer abc')
    expect(headers(1).Authorization).toBeUndefined()
  })

  it('a 401 while holding a token clears it and tells the app', async () => {
    stubFetch(() => json(401, { detail: 'invalid or expired token' }))
    const spy = vi.fn()
    setUnauthorizedHandler(spy)
    setToken('abc')
    await expect(api('/auth/me')).rejects.toMatchObject({ status: 401 })
    expect(spy).toHaveBeenCalledTimes(1)
    expect(getToken()).toBeNull()
  })

  it('a 401 without a token (a failed login) does not trigger the sign-out handler', async () => {
    stubFetch(() => json(401, { detail: 'invalid credentials' }))
    const spy = vi.fn()
    setUnauthorizedHandler(spy)
    await expect(api('/auth/login', { method: 'POST', body: {}, auth: false })).rejects.toBeInstanceOf(ApiError)
    expect(spy).not.toHaveBeenCalled()
  })

  it('turns an error body into a readable ApiError with the retry hint', async () => {
    stubFetch(() => json(429, { detail: { code: 'ERR_X', message: 'boom' } }, { 'Retry-After': '12' }))
    const err = await api('/x').catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 429, message: 'ERR_X: boom', retryAfter: 12 })
  })
})
