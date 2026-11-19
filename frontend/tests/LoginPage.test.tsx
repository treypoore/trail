import { AuthApiError, AuthRetryableFetchError } from '@supabase/supabase-js'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { MESSAGES } from '@/features/auth/authErrors'

import { fakeAuth, makeSession } from './mocks/supabase'
import { jsonResponse, mockFetch, OK_ANY, renderApp } from './test-utils'

async function fillPassword(email = 'ada@example.com', password = 'correct horse') {
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Email'), email)
  await user.type(screen.getByLabelText('Password'), password)
  return user
}

describe('LoginPage', () => {
  it('signs in with email + password and lands on Today', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    const { router } = renderApp('/login', { session: null })

    const user = await fillPassword()
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(fakeAuth.signInWithPassword).toHaveBeenCalledWith({
      email: 'ada@example.com',
      password: 'correct horse',
    })
    expect(await screen.findByRole('heading', { level: 1, name: 'Today' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
  })

  it('shows a friendly message for a wrong password', async () => {
    fakeAuth.signInWithPassword.mockResolvedValueOnce({
      data: { session: null, user: null },
      error: new AuthApiError('Invalid login credentials', 400, 'invalid_credentials'),
    })
    renderApp('/login', { session: null })

    const user = await fillPassword()
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(MESSAGES.invalidCredentials)
    expect(screen.getByLabelText('Password')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('heading', { level: 1, name: 'Sign in to Trail' })).toBeInTheDocument()
  })

  it('shows a friendly message when rate limited (429)', async () => {
    fakeAuth.signInWithPassword.mockResolvedValueOnce({
      data: { session: null, user: null },
      error: new AuthApiError('Request rate limit reached', 429, 'over_request_rate_limit'),
    })
    renderApp('/login', { session: null })

    const user = await fillPassword()
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(MESSAGES.rateLimitedLogin)
  })

  it('shows a friendly message on a network error, never the raw error', async () => {
    fakeAuth.signInWithPassword.mockResolvedValueOnce({
      data: { session: null, user: null },
      error: new AuthRetryableFetchError('TypeError: Failed to fetch', 0),
    })
    renderApp('/login', { session: null })

    const user = await fillPassword()
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(MESSAGES.network)
    expect(alert).not.toHaveTextContent('Failed to fetch')
  })

  it('sends a magic link and shows the check-your-email state', async () => {
    const user = userEvent.setup()
    renderApp('/login', { session: null })

    await user.click(await screen.findByRole('button', { name: 'Email me a link instead' }))
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    await user.type(screen.getByLabelText('Email'), ' ada@example.com ')
    await user.click(screen.getByRole('button', { name: 'Email me a link' }))

    expect(fakeAuth.signInWithOtp).toHaveBeenCalledWith({
      email: 'ada@example.com',
      options: {
        emailRedirectTo: `${window.location.origin}/auth/callback`,
        shouldCreateUser: false,
      },
    })
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Check your email' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('ada@example.com')

    await user.click(screen.getByRole('button', { name: 'Sign in with a password instead' }))
    expect(screen.getByLabelText('Password')).toBeInTheDocument()
  })

  it('does not reveal whether an email has an account', async () => {
    fakeAuth.signInWithOtp.mockResolvedValueOnce({
      data: { user: null, session: null },
      error: new AuthApiError('Signups not allowed for otp', 422, 'otp_disabled'),
    })
    const user = userEvent.setup()
    renderApp('/login', { session: null })

    await user.click(await screen.findByRole('button', { name: 'Email me a link instead' }))
    await user.type(screen.getByLabelText('Email'), 'nobody@example.com')
    await user.click(screen.getByRole('button', { name: 'Email me a link' }))

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Check your email' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('explains the email rate limit for magic links', async () => {
    fakeAuth.signInWithOtp.mockResolvedValueOnce({
      data: { user: null, session: null },
      error: new AuthApiError('email rate limit exceeded', 429, 'over_email_send_rate_limit'),
    })
    const user = userEvent.setup()
    renderApp('/login', { session: null })

    await user.click(await screen.findByRole('button', { name: 'Email me a link instead' }))
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.click(screen.getByRole('button', { name: 'Email me a link' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(MESSAGES.rateLimitedEmail)
    expect(screen.queryByRole('heading', { name: 'Check your email' })).not.toBeInTheDocument()
  })

  it('hides the Google button unless VITE_ENABLE_GOOGLE is "true"', async () => {
    renderApp('/login', { session: null })
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /google/i })).not.toBeInTheDocument()
  })

  it('shows the Google button when enabled and starts OAuth', async () => {
    vi.stubEnv('VITE_ENABLE_GOOGLE', 'true')
    const user = userEvent.setup()
    renderApp('/login', { session: null })

    await user.click(await screen.findByRole('button', { name: 'Continue with Google' }))
    expect(fakeAuth.signInWithOAuth).toHaveBeenCalledWith({
      provider: 'google',
      options: { redirectTo: `${window.location.origin}/auth/callback` },
    })
  })

  it('has no sign-up form', async () => {
    renderApp('/login', { session: null })
    await screen.findByRole('button', { name: 'Sign in' })
    expect(
      screen.queryByRole('button', { name: /sign up|create account/i }),
    ).not.toBeInTheDocument()
  })

  it('redirects an already signed-in visitor to Today', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    const { router } = renderApp('/login', { session: makeSession() })

    expect(await screen.findByRole('heading', { level: 1, name: 'Today' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
  })
})
