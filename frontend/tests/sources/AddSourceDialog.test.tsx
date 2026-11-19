import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { jsonResponse, renderApp, requestsOf, routeFetch, type RouteHandler } from '../test-utils'
import { makeSource, page } from './fixtures'

function setup(post: RouteHandler, listItems = () => page([])) {
  const fetchMock = routeFetch({
    'GET /api/v1/sources': () => jsonResponse(listItems()),
    'POST /api/v1/sources': post,
  })
  const user = userEvent.setup()
  const app = renderApp('/library')
  return { fetchMock, user, ...app }
}

async function openDialog(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: 'Add source' }))
  return screen.findByRole('dialog', { name: 'Add a source' })
}

const posts = (fetchMock: ReturnType<typeof routeFetch>) =>
  requestsOf(fetchMock).filter((r) => r.method === 'POST')

describe('Add Source dialog', () => {
  it('validates the link before sending anything', async () => {
    const { fetchMock, user } = setup(() => jsonResponse({}, 500))
    const dialog = await openDialog(user)

    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent(/Paste a link/)

    const input = within(dialog).getByLabelText('Article or YouTube link')
    await user.type(input, 'not a link')
    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent(/doesn’t look like a link/)
    expect(input).toHaveAttribute('aria-invalid', 'true')

    await user.clear(input)
    await user.type(input, 'ftp://example.com/file')
    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent(
      'Only http:// and https:// links are supported.',
    )
    expect(posts(fetchMock)).toHaveLength(0)
  })

  it('tells the user YouTube links need a pasted transcript', async () => {
    const { user } = setup(() => jsonResponse({}, 500))
    const dialog = await openDialog(user)
    expect(dialog).toHaveTextContent('YouTube links will ask you to paste the transcript.')
  })

  it('submits an article link, closes, and refreshes the list', async () => {
    const created = makeSource({ id: 'new-1', status: 'queued', title: null })
    let listCalls = 0
    const { fetchMock, user } = setup(
      () => jsonResponse({ source: created, job_id: 'job-1' }, 202),
      () => {
        listCalls += 1
        return listCalls === 1 ? page([]) : page([created])
      },
    )
    const dialog = await openDialog(user)
    await user.type(
      within(dialog).getByLabelText('Article or YouTube link'),
      'https://example.com/forgetting-curve',
    )
    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(posts(fetchMock)[0]!.body).toEqual({
      kind: 'article_url',
      url: 'https://example.com/forgetting-curve',
    })
    const list = await screen.findByRole('list', { name: 'Sources' })
    expect(within(list).getByText('Queued')).toBeInTheDocument()
  })

  it('sends YouTube links as youtube_url', async () => {
    const { fetchMock, user } = setup(() =>
      jsonResponse(
        { source: makeSource({ kind: 'youtube_url', status: 'queued' }), job_id: 'j' },
        202,
      ),
    )
    const dialog = await openDialog(user)
    await user.type(
      within(dialog).getByLabelText('Article or YouTube link'),
      'https://youtu.be/dQw4w9WgXcQ',
    )
    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    expect(posts(fetchMock)[0]!.body).toMatchObject({ kind: 'youtube_url' })
  })

  it('submits notes with a title and shows a live character counter', async () => {
    const { fetchMock, user } = setup(() =>
      jsonResponse(
        { source: makeSource({ kind: 'text_note', status: 'queued' }), job_id: 'j' },
        202,
      ),
    )
    const dialog = await openDialog(user)
    await user.click(within(dialog).getByRole('tab', { name: 'Notes' }))

    await user.type(within(dialog).getByLabelText(/Title/), 'Spacing effect')
    await user.type(within(dialog).getByLabelText('Your notes'), 'Spaced practice beats cramming.')
    expect(within(dialog).getByText('31 / 200,000 characters')).toBeInTheDocument()

    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    expect(posts(fetchMock)[0]!.body).toEqual({
      kind: 'text_note',
      text: 'Spaced practice beats cramming.',
      title: 'Spacing effect',
    })
  })

  it('blocks empty and over-limit transcripts', async () => {
    const { fetchMock, user } = setup(() => jsonResponse({}, 500))
    const dialog = await openDialog(user)
    await user.click(within(dialog).getByRole('tab', { name: 'Transcript' }))

    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Paste the transcript first.')

    fireEvent.change(within(dialog).getByLabelText('Transcript text'), {
      target: { value: 'a'.repeat(200_001) },
    })
    expect(within(dialog).getByText('200,001 / 200,000 characters')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent(/limit is 200,000/)
    expect(posts(fetchMock)).toHaveLength(0)
  })

  it('shows a friendly duplicate message linking to the existing source', async () => {
    const existing = makeSource({ id: 'existing-9', title: 'My spacing notes', kind: 'text_note' })
    const { user, router } = setup(() => jsonResponse({ source: existing, duplicate: true }, 200))
    const dialog = await openDialog(user)
    await user.click(within(dialog).getByRole('tab', { name: 'Notes' }))
    await user.type(within(dialog).getByLabelText('Your notes'), 'Same text again')
    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))

    const status = await within(dialog).findByRole('status')
    expect(status).toHaveTextContent('already in your library as “My spacing notes”')
    const link = within(status).getByRole('link', { name: 'Open it' })
    expect(link).toHaveAttribute('href', '/library/existing-9')

    await user.click(link)
    await waitFor(() => expect(router.state.location.pathname).toBe('/library/existing-9'))
    expect(screen.queryByRole('dialog', { name: 'Add a source' })).not.toBeInTheDocument()
  })

  it.each([
    [429, 'rate_limited', /today's limit/],
    [422, 'validation_error', /Check the link or text/],
  ])('shows a friendly message for %i %s', async (status, code, expected) => {
    const { user } = setup(() =>
      jsonResponse({ error: { code, message: 'internal server detail' } }, status),
    )
    const dialog = await openDialog(user)
    await user.type(within(dialog).getByLabelText('Article or YouTube link'), 'https://example.com')
    await user.click(within(dialog).getByRole('button', { name: 'Add to library' }))

    const alert = await within(dialog).findByRole('alert')
    expect(alert).toHaveTextContent(expected)
    expect(alert).not.toHaveTextContent('internal server detail')
    expect(dialog).toBeInTheDocument()
  })
})
