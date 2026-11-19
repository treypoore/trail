import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { jsonResponse, renderApp, requestsOf, routeFetch } from '../test-utils'
import { makeSource, page } from './fixtures'

const listCalls = (fetchMock: ReturnType<typeof routeFetch>) =>
  requestsOf(fetchMock).filter((r) => r.method === 'GET' && r.url.pathname === '/api/v1/sources')

describe('Library page', () => {
  it('shows skeletons while loading', async () => {
    routeFetch({ 'GET /api/v1/sources': () => new Promise(() => {}) })
    renderApp('/library')
    expect(await screen.findByRole('status', { name: 'Loading sources' })).toBeInTheDocument()
  })

  it('shows an empty state whose CTA opens Add Source', async () => {
    routeFetch({ 'GET /api/v1/sources': () => jsonResponse(page([])) })
    const user = userEvent.setup()
    renderApp('/library')

    expect(await screen.findByText('Your library is empty')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add your first source' }))
    expect(await screen.findByRole('dialog', { name: 'Add a source' })).toBeInTheDocument()
  })

  it('shows a friendly error with a working retry', async () => {
    let calls = 0
    routeFetch({
      'GET /api/v1/sources': () => {
        calls += 1
        return calls === 1
          ? jsonResponse({ error: { code: 'internal_error', message: 'pool exhausted' } }, 500)
          : jsonResponse(page([makeSource()]))
      },
    })
    const user = userEvent.setup()
    renderApp('/library')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("Couldn't load your library")
    expect(alert).not.toHaveTextContent('pool exhausted')
    await user.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('link', { name: 'The forgetting curve' })).toBeInTheDocument()
  })

  it('lists sources with title, kind, added date, counts and status', async () => {
    routeFetch({
      'GET /api/v1/sources': () =>
        jsonResponse(
          page([
            makeSource(),
            makeSource({
              id: 'yt',
              kind: 'youtube_url',
              title: 'Learning how to learn',
              status: 'needs_input',
            }),
          ]),
        ),
    })
    renderApp('/library')

    const list = await screen.findByRole('list', { name: 'Sources' })
    const [first, second] = within(list).getAllByRole('listitem')
    expect(within(first!).getByRole('link', { name: 'The forgetting curve' })).toHaveAttribute(
      'href',
      '/library/src-1',
    )
    expect(first).toHaveTextContent('Article')
    expect(first).toHaveTextContent(/Added Nov 1[78], 2026/)
    expect(first).toHaveTextContent('7 concepts · 12 questions')
    expect(first).toHaveTextContent('Status: Ready')
    expect(second).toHaveTextContent('YouTube')
    expect(second).toHaveTextContent('Status: Needs your input')
  })

  it('sends the status filter and title search to the API', async () => {
    const fetchMock = routeFetch({
      'GET /api/v1/sources': ({ url }) =>
        jsonResponse(
          page(url.searchParams.get('q') === 'zzz' ? [] : [makeSource({ status: 'failed' })]),
        ),
    })
    const user = userEvent.setup()
    renderApp('/library')
    await screen.findByRole('list', { name: 'Sources' })

    await user.selectOptions(screen.getByLabelText('Filter by status'), 'failed')
    await waitFor(() =>
      expect(listCalls(fetchMock).at(-1)!.url.searchParams.get('status')).toBe('failed'),
    )

    await user.type(screen.getByLabelText('Search by title'), 'zzz')
    expect(await screen.findByText('No sources match')).toBeInTheDocument()
    const last = listCalls(fetchMock).at(-1)!.url.searchParams
    expect(last.get('q')).toBe('zzz')
    expect(last.get('status')).toBe('failed')

    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(await screen.findByRole('list', { name: 'Sources' })).toBeInTheDocument()
    expect(screen.getByLabelText('Search by title')).toHaveValue('')
  })

  it('loads the next page with the cursor', async () => {
    const fetchMock = routeFetch({
      'GET /api/v1/sources': ({ url }) =>
        jsonResponse(
          url.searchParams.get('cursor') === 'c2'
            ? page([makeSource({ id: 'b', title: 'Second page' })])
            : page([makeSource({ id: 'a', title: 'First page' })], 'c2'),
        ),
    })
    const user = userEvent.setup()
    renderApp('/library')

    await user.click(await screen.findByRole('button', { name: 'Load more' }))
    expect(await screen.findByRole('link', { name: 'Second page' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'First page' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
    expect(listCalls(fetchMock).some((r) => r.url.searchParams.get('cursor') === 'c2')).toBe(true)
  })
})
