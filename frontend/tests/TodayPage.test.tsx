import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { jsonResponse, mockFetch, renderApp } from './test-utils'

describe('Today page API status', () => {
  it('shows a loading state, then "API: ok"', async () => {
    let resolveHealth: (r: Response) => void = () => {}
    mockFetch().mockReturnValueOnce(new Promise((resolve) => (resolveHealth = resolve)))
    renderApp('/')

    expect(await screen.findByText('Checking API…')).toBeInTheDocument()
    resolveHealth(jsonResponse({ status: 'ok' }))
    expect(await screen.findByText('API: ok')).toBeInTheDocument()
  })

  it('shows a friendly error with a working retry', async () => {
    const fetchMock = mockFetch()
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    fetchMock.mockResolvedValueOnce(jsonResponse({ status: 'ok' }))
    const user = userEvent.setup()
    renderApp('/')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('API: unreachable')
    expect(alert).not.toHaveTextContent('Failed to fetch')

    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('API: ok')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    // Health is public: no bearer token is sent.
    expect(new Headers(fetchMock.mock.calls[0]![1]?.headers).has('Authorization')).toBe(false)
  })

  it('shows the error state, without the server message, when the API returns an error envelope', async () => {
    mockFetch().mockResolvedValueOnce(
      jsonResponse({ error: { code: 'internal_error', message: 'db pool exhausted' } }, 503),
    )
    renderApp('/')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('API: unreachable')
    expect(alert).not.toHaveTextContent('db pool exhausted')
    expect(screen.queryByText('API: ok')).not.toBeInTheDocument()
  })

  it('offers a next action in the empty state', async () => {
    mockFetch().mockResolvedValueOnce(jsonResponse({ status: 'ok' }))
    renderApp('/')
    expect(await screen.findByRole('link', { name: 'Add your first source' })).toHaveAttribute(
      'href',
      '/library',
    )
    await screen.findByText('API: ok')
  })
})
