import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'

import type { MeOut } from '@/features/settings/api'

import { fakeAuth } from './mocks/supabase'
import { callInfo, jsonResponse, mockFetch, renderApp } from './test-utils'

const ME: MeOut = {
  id: 'user-a',
  email: 'ada@example.com',
  timezone: 'America/New_York',
  daily_new_card_limit: 20,
  desired_retention: 0.9,
  created_at: '2026-11-01T12:00:00Z',
}

/** Routes fetches by method + path; unmatched calls fail loudly. */
function mockApi(handlers: Record<string, (init?: RequestInit) => Response | Promise<Response>>) {
  const fetchMock = mockFetch()
  fetchMock.mockImplementation(async (input, init) => {
    const { pathname } = new URL(String(input))
    const key = `${init?.method ?? 'GET'} ${pathname}`
    const handler = handlers[key]
    if (!handler) throw new Error(`Unexpected request: ${key}`)
    return handler(init)
  })
  return fetchMock
}

const requestsTo = (fetchMock: ReturnType<typeof mockFetch>, method: string, path: string) =>
  fetchMock.mock.calls
    .map((call) => callInfo(call))
    .filter((c) => c.method === method && new URL(c.url).pathname === path)

beforeEach(() => {
  vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions').mockReturnValue({
    timeZone: 'Europe/London',
  } as Intl.ResolvedDateTimeFormatOptions)
})

describe('SettingsPage', () => {
  it('shows a loading state, then the saved preferences', async () => {
    let resolveMe: (r: Response) => void = () => {}
    mockApi({ 'GET /api/v1/me': () => new Promise((resolve) => (resolveMe = resolve)) })
    renderApp('/settings')

    expect(await screen.findByText('Loading your settings…')).toBeInTheDocument()
    resolveMe(jsonResponse(ME))

    expect(await screen.findByText('ada@example.com', { selector: 'p' })).toBeInTheDocument()
    expect(screen.getByLabelText('Timezone')).toHaveValue('America/New_York')
    expect(screen.getByLabelText('New cards per day')).toHaveValue(20)
    expect(screen.getByLabelText('Desired retention')).toHaveValue('90')
    expect(screen.getByRole('button', { name: 'Save preferences' })).toBeDisabled()
  })

  it('accepts desired_retention serialized as a decimal string', async () => {
    mockApi({ 'GET /api/v1/me': () => jsonResponse({ ...ME, desired_retention: '0.85' }) })
    renderApp('/settings')
    expect(await screen.findByLabelText('Desired retention')).toHaveValue('85')
  })

  it('shows a friendly error with a working retry', async () => {
    let fail = true
    mockApi({
      'GET /api/v1/me': () =>
        fail
          ? jsonResponse({ error: { code: 'internal_error', message: 'pool exhausted' } }, 500)
          : jsonResponse(ME),
    })
    const user = userEvent.setup()
    renderApp('/settings')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("Couldn't load your settings")
    expect(alert).not.toHaveTextContent('pool exhausted')

    fail = false
    await user.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByLabelText('Timezone')).toBeInTheDocument()
  })

  it('PATCHes only the changed fields and confirms the save', async () => {
    const fetchMock = mockApi({
      'GET /api/v1/me': () => jsonResponse(ME),
      'PATCH /api/v1/me': (init) =>
        jsonResponse({ ...ME, ...(JSON.parse(String(init?.body)) as Partial<MeOut>) }),
    })
    const user = userEvent.setup()
    renderApp('/settings')

    const limit = await screen.findByLabelText('New cards per day')
    await user.clear(limit)
    await user.type(limit, '35')
    await user.click(screen.getByRole('button', { name: /Use this device's timezone/ }))
    expect(screen.getByLabelText('Timezone')).toHaveValue('Europe/London')

    await user.click(screen.getByRole('button', { name: 'Save preferences' }))

    expect(await screen.findByText('Saved')).toBeInTheDocument()
    const [patch] = requestsTo(fetchMock, 'PATCH', '/api/v1/me')
    expect(JSON.parse(String(patch!.body))).toEqual({
      timezone: 'Europe/London',
      daily_new_card_limit: 35,
    })
    expect(patch!.headers.get('Authorization')).toBe('Bearer token-1')
    expect(screen.getByRole('button', { name: 'Save preferences' })).toBeDisabled()
  })

  it('blocks an out-of-range daily limit before it reaches the API', async () => {
    const fetchMock = mockApi({ 'GET /api/v1/me': () => jsonResponse(ME) })
    const user = userEvent.setup()
    renderApp('/settings')

    const limit = await screen.findByLabelText('New cards per day')
    await user.clear(limit)
    await user.type(limit, '500')

    expect(limit).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Choose a number from 0 to 200.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save preferences' })).toBeDisabled()
    expect(requestsTo(fetchMock, 'PATCH', '/api/v1/me')).toHaveLength(0)
  })

  it('downloads the export through an authenticated fetch', async () => {
    const fetchMock = mockApi({
      'GET /api/v1/me': () => jsonResponse(ME),
      'GET /api/v1/me/export': () => jsonResponse({ user: ME, sources: [] }),
    })
    const createObjectURL = vi.fn(() => 'blob:trail-export')
    const revokeObjectURL = vi.fn()
    const original = { createObjectURL: URL.createObjectURL, revokeObjectURL: URL.revokeObjectURL }
    Object.assign(URL, { createObjectURL, revokeObjectURL })
    onTestFinished(() => {
      Object.assign(URL, original)
    })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const user = userEvent.setup()
    renderApp('/settings')

    await user.click(await screen.findByRole('button', { name: 'Export my data' }))

    expect(await screen.findByText(/Export downloaded/)).toBeInTheDocument()
    const [exportCall] = requestsTo(fetchMock, 'GET', '/api/v1/me/export')
    expect(exportCall!.headers.get('Authorization')).toBe('Bearer token-1')
    expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob))
    expect(click).toHaveBeenCalledTimes(1)
    const anchor = click.mock.contexts[0] as HTMLAnchorElement
    expect(anchor.download).toMatch(/^trail-export-\d{4}-\d{2}-\d{2}\.json$/)
    await waitFor(() => expect(revokeObjectURL).toHaveBeenCalledWith('blob:trail-export'))
  })
})

describe('Delete account', () => {
  async function openDialog() {
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Delete account' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Delete your account?' })
    return { user, dialog }
  }

  it('stays disabled until DELETE is typed exactly', async () => {
    const fetchMock = mockApi({ 'GET /api/v1/me': () => jsonResponse(ME) })
    renderApp('/settings')
    const { user, dialog } = await openDialog()

    const confirm = within(dialog).getByRole('button', { name: 'Delete my account' })
    const input = within(dialog).getByLabelText(/to confirm/)
    expect(confirm).toBeDisabled()

    await user.type(input, 'delete')
    expect(confirm).toBeDisabled()
    await user.type(input, '{Enter}')
    expect(requestsTo(fetchMock, 'DELETE', '/api/v1/me')).toHaveLength(0)

    await user.clear(input)
    await user.type(input, 'DELETE')
    expect(confirm).toBeEnabled()
  })

  it('deletes with the confirm body, signs out locally and goes to /login', async () => {
    const fetchMock = mockApi({
      'GET /api/v1/me': () => jsonResponse(ME),
      'DELETE /api/v1/me': () => new Response(null, { status: 204 }),
    })
    const { router } = renderApp('/settings')
    const { user, dialog } = await openDialog()

    await user.type(within(dialog).getByLabelText(/to confirm/), 'DELETE')
    await user.click(within(dialog).getByRole('button', { name: 'Delete my account' }))

    expect(await screen.findByRole('heading', { name: 'Sign in to Trail' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    const [del] = requestsTo(fetchMock, 'DELETE', '/api/v1/me')
    expect(JSON.parse(String(del!.body))).toEqual({ confirm: 'DELETE' })
    expect(fakeAuth.signOut).toHaveBeenCalledWith({ scope: 'local' })
  })

  it.each([
    ['auth_unavailable', 503],
    ['internal_error', 500],
  ])('says nothing was deleted on %s (%i) and keeps the user signed in', async (code, status) => {
    mockApi({
      'GET /api/v1/me': () => jsonResponse(ME),
      'DELETE /api/v1/me': () =>
        jsonResponse({ error: { code, message: 'server detail' } }, status),
    })
    const { router } = renderApp('/settings')
    const { user, dialog } = await openDialog()

    await user.type(within(dialog).getByLabelText(/to confirm/), 'DELETE')
    await user.click(within(dialog).getByRole('button', { name: 'Delete my account' }))

    const alert = await within(dialog).findByRole('alert')
    expect(alert).toHaveTextContent("Your account wasn't deleted")
    expect(alert).not.toHaveTextContent('server detail')
    expect(within(dialog).queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Delete my account' })).toBeEnabled()
    expect(fakeAuth.signOut).not.toHaveBeenCalled()
    expect(router.state.location.pathname).toBe('/settings')
  })

  it('on a partial delete (502 account_delete_incomplete) offers Retry without refetching /me', async () => {
    let deleteCalls = 0
    const fetchMock = mockApi({
      'GET /api/v1/me': () => jsonResponse(ME),
      'DELETE /api/v1/me': () => {
        deleteCalls += 1
        return deleteCalls === 1
          ? jsonResponse(
              { error: { code: 'account_delete_incomplete', message: 'Sign-in not removed.' } },
              502,
            )
          : new Response(null, { status: 204 })
      },
    })
    const { router } = renderApp('/settings')
    const { user, dialog } = await openDialog()

    await user.type(within(dialog).getByLabelText(/to confirm/), 'DELETE')
    await user.click(within(dialog).getByRole('button', { name: 'Delete my account' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      "Your data was deleted, but your sign-in couldn't be removed. Try again.",
    )
    expect(
      within(dialog).queryByRole('button', { name: 'Delete my account' }),
    ).not.toBeInTheDocument()
    expect(fakeAuth.signOut).not.toHaveBeenCalled()
    expect(router.state.location.pathname).toBe('/settings')
    // The tombstoned account would 401 on GET /me (and api.ts would sign out), so no refetch.
    expect(requestsTo(fetchMock, 'GET', '/api/v1/me')).toHaveLength(1)

    await user.click(within(dialog).getByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('heading', { name: 'Sign in to Trail' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    const deletes = requestsTo(fetchMock, 'DELETE', '/api/v1/me')
    expect(deletes).toHaveLength(2)
    expect(JSON.parse(String(deletes[1]!.body))).toEqual({ confirm: 'DELETE' })
    expect(fakeAuth.signOut).toHaveBeenCalledWith({ scope: 'local' })
    expect(requestsTo(fetchMock, 'GET', '/api/v1/me')).toHaveLength(1)
  })

  it('keeps the partial-delete message if the retry fails for another reason', async () => {
    let deleteCalls = 0
    mockApi({
      'GET /api/v1/me': () => jsonResponse(ME),
      'DELETE /api/v1/me': () => {
        deleteCalls += 1
        if (deleteCalls === 1) {
          return jsonResponse({ error: { code: 'account_delete_incomplete', message: 'x' } }, 502)
        }
        throw new TypeError('Failed to fetch')
      },
    })
    renderApp('/settings')
    const { user, dialog } = await openDialog()

    await user.type(within(dialog).getByLabelText(/to confirm/), 'DELETE')
    await user.click(within(dialog).getByRole('button', { name: 'Delete my account' }))
    await user.click(await within(dialog).findByRole('button', { name: 'Retry' }))

    await waitFor(() => expect(deleteCalls).toBe(2))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Your data was deleted')
    expect(within(dialog).getByRole('button', { name: 'Retry' })).toBeEnabled()
  })

  it('can be cancelled without deleting anything', async () => {
    const fetchMock = mockApi({ 'GET /api/v1/me': () => jsonResponse(ME) })
    renderApp('/settings')
    const { user, dialog } = await openDialog()

    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))

    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument())
    expect(requestsTo(fetchMock, 'DELETE', '/api/v1/me')).toHaveLength(0)
  })
})
