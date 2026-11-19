import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { fakeAuth, makeSession, setSession } from './mocks/supabase'
import { jsonResponse, mockFetch, OK_ANY, renderApp } from './test-utils'

describe('RequireAuth', () => {
  it('shows a loading state while the session resolves', async () => {
    renderApp('/library', { session: null })
    // The first render happens before getSession() resolves.
    expect(screen.getByText('Loading your session…')).toBeInTheDocument()
    await screen.findByRole('heading', { name: 'Sign in to Trail' })
  })

  it('sends signed-out visitors to /login and back to where they were going', async () => {
    const { router } = renderApp('/library?tab=all', { session: null })

    expect(await screen.findByRole('heading', { name: 'Sign in to Trail' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(router.state.location.state).toEqual({ from: '/library?tab=all' })

    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'pw')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { level: 1, name: 'Library' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/library')
    expect(router.state.location.search).toBe('?tab=all')
  })

  it('keeps a restored session (page refresh) on the requested page', async () => {
    const { router } = renderApp('/review', { session: makeSession() })
    expect(await screen.findByRole('heading', { level: 1, name: 'Review' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/review')
  })

  it('returns to /login when the session ends elsewhere', async () => {
    const { router } = renderApp('/library')
    await screen.findByRole('heading', { level: 1, name: 'Library' })

    setSession(null)

    expect(await screen.findByRole('heading', { name: 'Sign in to Trail' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })
})

describe('Sign out', () => {
  it('signs out from the app shell and lands on /login', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    const user = userEvent.setup()
    const { router } = renderApp('/')

    const [sidebar] = await screen.findAllByRole('navigation', { name: 'Primary' })
    expect(within(sidebar!).getByText('ada@example.com')).toBeInTheDocument()
    await user.click(within(sidebar!).getByRole('button', { name: 'Sign out' }))

    expect(fakeAuth.signOut).toHaveBeenCalled()
    expect(await screen.findByRole('heading', { name: 'Sign in to Trail' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })

  it('still signs out locally when the global sign-out call fails', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    fakeAuth.signOut.mockImplementationOnce(async () => ({ error: new Error('offline') }))
    const user = userEvent.setup()
    const { router } = renderApp('/')

    const [sidebar] = await screen.findAllByRole('navigation', { name: 'Primary' })
    await user.click(within(sidebar!).getByRole('button', { name: 'Sign out' }))

    expect(fakeAuth.signOut).toHaveBeenLastCalledWith({ scope: 'local' })
    expect(await screen.findByRole('heading', { name: 'Sign in to Trail' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })
})
