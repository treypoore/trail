import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { CALLBACK_MESSAGES, callbackMessage } from '@/features/auth/authErrors'
import { hasAuthParams, safeFromPath } from '@/features/auth/authRedirect'

import { fakeAuth, makeSession, setSession } from './mocks/supabase'
import { jsonResponse, mockFetch, OK_ANY, renderApp } from './test-utils'

const HASH = new URLSearchParams({
  access_token: 'token-1',
  refresh_token: 'refresh-1',
  expires_in: '3600',
  token_type: 'bearer',
  type: 'magiclink',
}).toString()

const todayHeading = () => screen.findByRole('heading', { level: 1, name: 'Today' })

describe('/auth/callback', () => {
  afterEach(() => window.localStorage.clear())

  it('implicit hash tokens: waits for the session, strips the URL and lands on Today', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    // supabase-js consumed the hash during init, so getSession() resolves with the session.
    const { router } = renderApp(`/auth/callback#${HASH}`, { session: makeSession() })

    expect(screen.getByText('Signing you in…')).toBeInTheDocument()
    expect(await todayHeading()).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
    expect(router.state.location.hash).toBe('')
    expect(fakeAuth.exchangeCodeForSession).not.toHaveBeenCalled()
  })

  it('returns to the page remembered before the link was sent', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    window.localStorage.setItem('trail-auth-from', '/review')
    const { router } = renderApp(`/auth/callback#${HASH}`, { session: makeSession() })
    expect(await screen.findByRole('heading', { level: 1, name: 'Review' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/review')
    expect(window.localStorage.getItem('trail-auth-from')).toBeNull()
  })

  it('ignores an unsafe remembered destination', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    window.localStorage.setItem('trail-auth-from', '//evil.example/x')
    const { router } = renderApp(`/auth/callback#${HASH}`, { session: makeSession() })
    expect(await todayHeading()).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
  })

  it('PKCE ?code: exchanges the code once, then lands on Today without the code', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    const { router } = renderApp('/auth/callback?code=abc123', { session: null })

    expect(await todayHeading()).toBeInTheDocument()
    expect(fakeAuth.exchangeCodeForSession).toHaveBeenCalledTimes(1)
    expect(fakeAuth.exchangeCodeForSession).toHaveBeenCalledWith('abc123')
    expect(router.state.location.search).toBe('')
  })

  it('token_hash links are verified with verifyOtp', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    renderApp('/auth/callback?token_hash=th1&type=magiclink', { session: null })
    expect(await todayHeading()).toBeInTheDocument()
    expect(fakeAuth.verifyOtp).toHaveBeenCalledWith({ token_hash: 'th1', type: 'magiclink' })
  })

  it('error params in the hash: friendly message, link back to /login, URL stripped', async () => {
    const { router } = renderApp(
      '/auth/callback#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired',
      { session: null },
    )
    expect(await screen.findByRole('heading', { name: "We couldn't sign you in" })).toBeVisible()
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent(CALLBACK_MESSAGES.expired)
    expect(alert).not.toHaveTextContent('Email link is invalid')
    expect(screen.getByRole('link', { name: 'Back to sign in' })).toHaveAttribute('href', '/login')
    await waitFor(() => expect(router.state.location.hash).toBe(''))
    expect(router.state.location.pathname).toBe('/auth/callback')
  })

  it('error params in the query are handled too', async () => {
    renderApp('/auth/callback?error=access_denied&error_description=denied', { session: null })
    expect(await screen.findByRole('alert')).toHaveTextContent(CALLBACK_MESSAGES.denied)
  })

  it('a failed code exchange shows a friendly error', async () => {
    fakeAuth.exchangeCodeForSession.mockResolvedValueOnce({
      data: { session: null, user: null },
      error: Object.assign(new Error('PKCE code verifier not found in storage.'), {
        code: 'pkce_verifier_missing',
      }),
    })
    renderApp('/auth/callback?code=abc', { session: null })
    expect(await screen.findByRole('alert')).toHaveTextContent(CALLBACK_MESSAGES.otherBrowser)
  })

  it('no params and no session: friendly error instead of a silent redirect', async () => {
    renderApp('/auth/callback', { session: null })
    expect(await screen.findByRole('alert')).toHaveTextContent(CALLBACK_MESSAGES.generic)
  })
})

describe('RequireAuth and auth redirects', () => {
  it('shows loading, not a redirect, until the initial session resolves', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    let resolve: (v: unknown) => void = () => {}
    fakeAuth.getSession.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    const { router } = renderApp('/library', { session: null })

    await new Promise((r) => setTimeout(r, 50))
    expect(screen.getByText('Loading your session…')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/library')

    // The initial session (e.g. from a consumed magic-link hash) arrives: no detour via /login.
    const session = makeSession()
    resolve({ data: { session }, error: null })
    setSession(session, 'INITIAL_SESSION')
    expect(await screen.findByRole('heading', { level: 1, name: 'Library' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/library')
  })

  it('sends an auth error that landed on a guarded page to the callback, not a bare /login', async () => {
    const { router } = renderApp('/#error=access_denied&error_code=otp_expired', {
      session: null,
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(CALLBACK_MESSAGES.expired)
    expect(router.state.location.pathname).toBe('/auth/callback')
  })
})

describe('auth redirect helpers', () => {
  it('safeFromPath only allows same-app paths', () => {
    expect(safeFromPath('/library?tab=all')).toBe('/library?tab=all')
    expect(safeFromPath('/settings#access_token=x')).toBe('/settings')
    for (const bad of [
      '//evil.com',
      'https://evil.com',
      '/\\evil.com',
      '/login',
      '/auth/callback?code=1',
      null,
      42,
    ]) {
      expect(safeFromPath(bad)).toBe('/')
    }
  })

  it('hasAuthParams spots tokens, codes and errors', () => {
    expect(hasAuthParams('', '#access_token=a')).toBe(true)
    expect(hasAuthParams('?code=1', '')).toBe(true)
    expect(hasAuthParams('', '#error_description=x')).toBe(true)
    expect(hasAuthParams('?tab=all', '#section')).toBe(false)
  })

  it('callbackMessage never echoes provider text', () => {
    expect(callbackMessage('otp_expired', 'raw')).toBe(CALLBACK_MESSAGES.expired)
    expect(callbackMessage(null, 'something odd')).toBe(CALLBACK_MESSAGES.generic)
  })
})
