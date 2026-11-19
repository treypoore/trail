import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { jsonResponse, renderApp, requestsOf, routeFetch } from '../test-utils'
import { makeSource } from '../sources/fixtures'
import { err, makeConcept, makeConceptDetail } from './fixtures'

const SRC = 'GET /api/v1/sources/src-1'
const LIST = 'GET /api/v1/concepts'
const DETAIL = 'GET /api/v1/concepts/c-1'
const list = (
  items = [makeConcept(), makeConcept({ id: 'c-2', name: 'Forgetting curve', importance: 3 })],
) => jsonResponse({ items, next_cursor: null })
const CHUNK = 'GET /api/v1/sources/src-1/chunks/ch-1'

describe('Source detail concepts section', () => {
  it('renders chips with importance and opens the drawer via ?concept=', async () => {
    routeFetch({
      [SRC]: () => jsonResponse(makeSource()),
      [LIST]: () => list(),
      [DETAIL]: () => jsonResponse(makeConceptDetail()),
    })
    const user = userEvent.setup()
    const { router } = renderApp('/library/src-1')

    // BUG-030: first (cold) test in the file; 1 s default timed out under heavy machine load.
    const chip = await screen.findByRole(
      'button',
      { name: /Spaced repetition.*Core \(5 of 5\)/ },
      { timeout: 5000 },
    )
    expect(screen.getByRole('button', { name: /Forgetting curve/ })).toBeInTheDocument()
    await user.click(chip)

    expect(router.state.location.search).toBe('?concept=c-1')
    const dialog = await screen.findByRole('dialog', { name: 'Spaced repetition' })
    expect(
      within(dialog).getByText('Reviewing material at increasing intervals.'),
    ).toBeInTheDocument()
    expect(within(dialog).getByText(/AI/)).toBeInTheDocument()
    expect(within(dialog).getByText(/“intervals that grow”/)).toBeInTheDocument()
    expect(
      within(dialog).getAllByRole('link', { name: 'The forgetting curve' })[0],
    ).toHaveAttribute('href', '/library/src-1')
  })

  it('survives refresh: opens straight from the URL', async () => {
    routeFetch({
      [SRC]: () => jsonResponse(makeSource()),
      [LIST]: () => list(),
      [DETAIL]: () => jsonResponse(makeConceptDetail()),
    })
    renderApp('/library/src-1?concept=c-1')
    expect(await screen.findByRole('dialog', { name: 'Spaced repetition' })).toBeInTheDocument()
  })

  it('shows loading, then the empty state', async () => {
    routeFetch({ [SRC]: () => jsonResponse(makeSource()), [LIST]: () => list([]) })
    renderApp('/library/src-1')
    expect(await screen.findByRole('status', { name: 'Loading concepts' })).toBeInTheDocument()
    expect(await screen.findByText('No concepts found in this source')).toBeInTheDocument()
  })

  it('shows an error with retry', async () => {
    let fail = true
    routeFetch({
      [SRC]: () => jsonResponse(makeSource()),
      [LIST]: () => (fail ? jsonResponse(err('internal', 'stack trace'), 500) : list()),
    })
    const user = userEvent.setup()
    renderApp('/library/src-1')
    expect(await screen.findByText("Couldn't load concepts")).toBeInTheDocument()
    expect(screen.queryByText(/stack trace/)).not.toBeInTheDocument()
    fail = false
    await user.click(screen.getByRole('button', { name: /Try again/ }))
    expect(await screen.findByRole('button', { name: /Spaced repetition/ })).toBeInTheDocument()
  })

  it('does not request concepts for a source that is not ready', async () => {
    const fetchMock = routeFetch({
      [SRC]: () => jsonResponse(makeSource({ status: 'extracting' })),
    })
    renderApp('/library/src-1')
    await screen.findByRole('heading', { level: 1 })
    expect(requestsOf(fetchMock).some((r) => r.url.pathname === '/api/v1/concepts')).toBe(false)
  })
})

describe('Concept drawer', () => {
  it('shows "Edited by you" instead of the AI badge when user_edited', async () => {
    routeFetch({
      [LIST]: () => list(),
      [DETAIL]: () => jsonResponse(makeConceptDetail({ user_edited: true })),
    })
    renderApp('/concepts?concept=c-1')
    const dialog = await screen.findByRole('dialog', { name: 'Spaced repetition' })
    expect(within(dialog).getByText('Edited by you')).toBeInTheDocument()
    expect(within(dialog).queryByText('generated')).not.toBeInTheDocument()
  })

  it('renames, and shows a friendly message on a 409', async () => {
    let clash = true
    const fetchMock = routeFetch({
      [LIST]: () => list(),
      [DETAIL]: () => jsonResponse(makeConceptDetail()),
      'PATCH /api/v1/concepts/c-1': () =>
        clash
          ? jsonResponse(err('conflict', 'duplicate key value'), 409)
          : jsonResponse(makeConceptDetail()),
    })
    const user = userEvent.setup()
    renderApp('/concepts?concept=c-1')
    const dialog = await screen.findByRole('dialog', { name: 'Spaced repetition' })

    await user.click(within(dialog).getByRole('button', { name: 'Rename' }))
    const input = within(dialog).getByLabelText('Concept name')
    await user.clear(input)
    await user.click(within(dialog).getByRole('button', { name: 'Save name' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Give the concept a name.')

    await user.type(input, 'Forgetting curve')
    await user.click(within(dialog).getByRole('button', { name: 'Save name' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'You already have a concept with that name.',
    )
    expect(dialog).not.toHaveTextContent('duplicate key')

    clash = false
    await user.click(within(dialog).getByRole('button', { name: 'Save name' }))
    await waitFor(() =>
      expect(within(dialog).queryByLabelText('Concept name')).not.toBeInTheDocument(),
    )
    const patches = requestsOf(fetchMock).filter((r) => r.method === 'PATCH')
    expect(patches.at(-1)?.body).toEqual({ name: 'Forgetting curve' })
  })

  it('merges via search with a confirmation, then shows the target', async () => {
    const fetchMock = routeFetch({
      [LIST]: () => list(),
      [DETAIL]: () => jsonResponse(makeConceptDetail()),
      'GET /api/v1/concepts/c-2': () =>
        jsonResponse(makeConceptDetail({ id: 'c-2', name: 'Forgetting curve' })),
      'POST /api/v1/concepts/c-1/merge': () => jsonResponse({}),
    })
    const user = userEvent.setup()
    const { router } = renderApp('/concepts?concept=c-1')
    const dialog = await screen.findByRole('dialog', { name: 'Spaced repetition' })

    const targets = await within(dialog).findByRole('list', { name: 'Merge targets' })
    // Never offers merging a concept into itself.
    expect(within(targets).queryByText('Spaced repetition')).not.toBeInTheDocument()
    await user.click(within(targets).getByRole('button', { name: 'Forgetting curve' }))

    const confirm = await screen.findByRole('alertdialog')
    expect(confirm).toHaveTextContent('merged into “Forgetting curve”')
    expect(requestsOf(fetchMock).some((r) => r.method === 'POST')).toBe(false)
    await user.click(within(confirm).getByRole('button', { name: 'Merge concepts' }))

    await waitFor(() => expect(router.state.location.search).toBe('?concept=c-2'))
    expect(requestsOf(fetchMock).find((r) => r.method === 'POST')?.body).toEqual({ into_id: 'c-2' })
    expect(await screen.findByRole('dialog', { name: 'Forgetting curve' })).toBeInTheDocument()
  })

  it('asks before deleting, then closes the drawer', async () => {
    const fetchMock = routeFetch({
      [LIST]: () => list(),
      [DETAIL]: () => jsonResponse(makeConceptDetail()),
      'DELETE /api/v1/concepts/c-1': () => new Response(null, { status: 204 }),
    })
    const user = userEvent.setup()
    const { router } = renderApp('/concepts?concept=c-1')
    const dialog = await screen.findByRole('dialog', { name: 'Spaced repetition' })

    await user.click(within(dialog).getByRole('button', { name: 'Delete concept' }))
    const confirm = await screen.findByRole('alertdialog')
    expect(requestsOf(fetchMock).some((r) => r.method === 'DELETE')).toBe(false)
    await user.click(within(confirm).getByRole('button', { name: 'Delete concept' }))

    await waitFor(() => expect(router.state.location.search).toBe(''))
    expect(requestsOf(fetchMock).some((r) => r.method === 'DELETE')).toBe(true)
  })

  it('shows a friendly state when the concept no longer exists', async () => {
    routeFetch({ [LIST]: () => list() })
    renderApp('/concepts?concept=gone')
    expect(await screen.findByText('This concept no longer exists')).toBeInTheDocument()
  })

  it('shows an error with retry when the concept fails to load', async () => {
    routeFetch({ [LIST]: () => list(), [DETAIL]: () => jsonResponse(err('internal'), 500) })
    renderApp('/concepts?concept=c-1')
    // The concept query retries once (1 s backoff) before showing the error.
    expect(
      await screen.findByText("Couldn't load this concept", {}, { timeout: 4000 }),
    ).toBeInTheDocument()
  })

  it('shows the source chunk with the quote highlighted', async () => {
    routeFetch({
      [LIST]: () => list(),
      [DETAIL]: () => jsonResponse(makeConceptDetail()),
      [CHUNK]: () =>
        jsonResponse({
          id: 'ch-1',
          source_id: 'src-1',
          ordinal: 0,
          text: 'Use <i>intervals\n that  grow</i> over time.',
          token_count: 9,
          start_char: 0,
          end_char: 40,
        }),
    })
    const user = userEvent.setup()
    renderApp('/concepts?concept=c-1')
    const dialog = await screen.findByRole('dialog', { name: 'Spaced repetition' })
    await user.click(within(dialog).getByRole('button', { name: 'Show in source' }))
    const mark = await within(dialog).findByText((_, el) => el?.tagName === 'MARK')
    expect(mark).toHaveTextContent('intervals that grow')
  })
})

describe('Concepts page', () => {
  it('lists concepts, searches, and loads more', async () => {
    const fetchMock = routeFetch({
      [LIST]: ({ url }) =>
        url.searchParams.get('cursor')
          ? jsonResponse({
              items: [makeConcept({ id: 'c-9', name: 'Interleaving' })],
              next_cursor: null,
            })
          : jsonResponse({ items: [makeConcept()], next_cursor: 'abc' }),
    })
    const user = userEvent.setup()
    renderApp('/concepts')
    expect(await screen.findByRole('button', { name: /Spaced repetition/ })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Load more' }))
    expect(await screen.findByRole('button', { name: /Interleaving/ })).toBeInTheDocument()

    await user.type(screen.getByLabelText('Search concepts'), 'inter')
    await waitFor(() =>
      expect(requestsOf(fetchMock).some((r) => r.url.searchParams.get('q') === 'inter')).toBe(true),
    )
  })

  it('shows the empty state', async () => {
    routeFetch({ [LIST]: () => list([]) })
    renderApp('/concepts')
    expect(await screen.findByText('No concepts yet')).toBeInTheDocument()
  })
})
