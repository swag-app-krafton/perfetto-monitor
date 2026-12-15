import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, apiUrl, basePath, signInUrl } from './client'

// The laptop's pages are built for '/', the hosted copy's for '/swagperf/'
// (vite build --base, in the image). Both forms are checked here.
describe('the base path (SPEC-PAY-0089/AC-1)', () => {
  it('is empty on the laptop and the prefix in the hosted copy', () => {
    expect(basePath('/')).toBe('')
    expect(basePath('/swagperf/')).toBe('/swagperf')
  })

  it('carries every API call', () => {
    expect(apiUrl('/api/history', '/')).toBe('/api/history')
    expect(apiUrl('/api/history', '/swagperf/')).toBe('/swagperf/api/history')
  })
})

describe('a call without a sign-in (SPEC-PAY-0089/AC-3)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('names the page to come back to', () => {
    expect(signInUrl('/swagperf/history?run=3', '/swagperf/')).toBe('/swagperf/signin?next=%2Fhistory%3Frun%3D3')
    expect(signInUrl('/swagperf/', '/swagperf/')).toBe('/swagperf/signin?next=%2F')
  })

  it('sends the browser to sign in when the hosted copy answers 401', async () => {
    const assign = vi.fn()
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: 'sign_in_required' }), { status: 401 })))
    vi.stubGlobal('location', { ...window.location, assign, pathname: '/overview', search: '' })
    await expect(api.get('/api/history')).rejects.toBeInstanceOf(ApiError)
    expect(assign).toHaveBeenCalledWith('/signin?next=%2Foverview')
  })

  it('leaves any other error to the page', async () => {
    const assign = vi.fn()
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: 'no run' }), { status: 404 })))
    vi.stubGlobal('location', { ...window.location, assign })
    await expect(api.get('/api/run/meta?id=1')).rejects.toThrow('no run')
    expect(assign).not.toHaveBeenCalled()
  })
})

describe('an error with words for the reader (SPEC-PAY-0089/AC-19)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('carries the message, not only the code', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: 'not_recorded', message: 'not signed in to the hosted copy (swagperf login); nothing was sent' }), { status: 409 })))
    await expect(api.post('/api/record/81')).rejects.toThrow('not signed in to the hosted copy (swagperf login); nothing was sent')
  })
})
