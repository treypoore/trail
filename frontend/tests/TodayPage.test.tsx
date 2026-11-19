import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { makeSource, page } from './sources/fixtures'
import { jsonResponse, mockFetch, renderApp, requestsOf, routeFetch } from './test-utils'

const emptySources = () => jsonResponse(page([]))

describe('Today page API status', () => {
  it('shows a loading state, then "API: ok"', async () => {
    let resolveHealth: (r: Response) => void = () => {}
    routeFetch({
      'GET /healthz': () => new Promise((resolve) => (resolveHealth = resolve)),
      'GET /api/v1/sources': emptySources,
    })
    renderApp('/')

    expect(await screen.findByText('Checking API…')).toBeInTheDocument()
    resolveHealth(jsonResponse({ status: 'ok' }))
    expect(await screen.findByText('API: ok')).toBeInTheDocument()
  })

  it('shows a friendly error with a working retry', async () => {
    let healthCalls = 0
    const fetchMock = routeFetch({
      'GET /healthz': () => {
        healthCalls += 1
        if (healthCalls === 1) throw new TypeError('Failed to fetch')
        return jsonResponse({ status: 'ok' })
      },
      'GET /api/v1/sources': emptySources,
    })
    const user = userEvent.setup()
    renderApp('/')

    const alert = await screen.findByText('API: unreachable')
    const region = alert.closest('[role="alert"]') as HTMLElement
    expect(region).not.toHaveTextContent('Failed to fetch')

    await user.click(within(region).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('API: ok')).toBeInTheDocument()
    expect(healthCalls).toBe(2)
    // Health is public: no bearer token is sent.
    const healthCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith('/healthz'))!
    expect(new Headers(healthCall[1]?.headers).has('Authorization')).toBe(false)
  })

  it('shows the error state, without the server message, when the API returns an error envelope', async () => {
    routeFetch({
      'GET /healthz': () =>
        jsonResponse({ error: { code: 'internal_error', message: 'db pool exhausted' } }, 503),
      'GET /api/v1/sources': emptySources,
    })
    renderApp('/')

    const status = await screen.findByText('API: unreachable')
    expect(status.closest('[role="alert"]')).not.toHaveTextContent('db pool exhausted')
    expect(screen.queryByText('API: ok')).not.toBeInTheDocument()
  })
})

describe('Today page sources', () => {
  it('shows the add box and an empty recent list with a next action', async () => {
    routeFetch({
      'GET /healthz': () => jsonResponse({ status: 'ok' }),
      'GET /api/v1/sources': emptySources,
    })
    renderApp('/')

    expect(
      await screen.findByRole('heading', { name: 'Paste something you learned from recently' }),
    ).toBeInTheDocument()
    expect(await screen.findByText(/No sources yet/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add your first source' })).toBeInTheDocument()
  })

  it('lists the 5 most recent sources with their status', async () => {
    const items = Array.from({ length: 5 }, (_, i) =>
      makeSource({ id: `s${i}`, title: `Source ${i}`, status: i === 0 ? 'chunking' : 'ready' }),
    )
    const fetchMock = routeFetch({
      'GET /healthz': () => jsonResponse({ status: 'ok' }),
      'GET /api/v1/sources': () => jsonResponse(page(items)),
    })
    renderApp('/')

    const list = await screen.findByRole('list', { name: 'Recent sources' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(5)
    expect(within(list).getByRole('link', { name: 'Source 0' })).toHaveAttribute(
      'href',
      '/library/s0',
    )
    expect(within(list).getByText('Splitting')).toBeInTheDocument()
    const listCall = requestsOf(fetchMock).find((r) => r.url.pathname === '/api/v1/sources')!
    expect(listCall.url.searchParams.get('limit')).toBe('5')
  })

  it('opens the Add Source dialog on the Notes tab from the add box', async () => {
    mockFetch().mockImplementation(async () => jsonResponse({ status: 'ok', ...page([]) }))
    const user = userEvent.setup()
    renderApp('/')

    await user.click(await screen.findByRole('button', { name: 'Paste notes or a transcript' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add a source' })
    expect(within(dialog).getByRole('tab', { name: 'Notes' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
  })
})
