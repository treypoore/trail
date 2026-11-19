import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { jsonResponse, mockFetch, renderApp } from './test-utils'

describe('Today page API status', () => {
  it('shows a loading state, then "API: ok"', async () => {
    mockFetch().mockResolvedValueOnce(jsonResponse({ status: 'ok' }))
    renderApp('/')

    expect(screen.getByText('Checking API…')).toBeInTheDocument()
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
    expect(screen.getByRole('link', { name: 'Add your first source' })).toHaveAttribute(
      'href',
      '/library',
    )
    await screen.findByText('API: ok')
  })
})
