import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'

import { jsonResponse, renderApp, requestsOf, routeFetch } from '../test-utils'
import { makeItem, makeStats } from './fixtures'

const err = (code: string) => ({ error: { code, message: 'server detail' } })
const result = (n: number) => ({
  due: '2026-11-22T10:00:00Z',
  interval_text: '3 d',
  card: makeItem(n).card,
})

function setup(
  items = [makeItem(1), makeItem(2)],
  extra: Parameters<typeof routeFetch>[0] = {},
  path = '/review',
) {
  const fetchMock = routeFetch({
    'GET /api/v1/review/queue': () => jsonResponse({ items, next_due: null }),
    'GET /api/v1/review/stats': () => jsonResponse(makeStats()),
    'POST /api/v1/review/card-1': () => jsonResponse(result(1)),
    'POST /api/v1/review/card-2': () => jsonResponse(result(2)),
    ...extra,
  })
  return { fetchMock, ...renderApp(path) }
}

type Posted = { url: string; key: string | null; body: { rating: number; duration_ms: number } }
const posts = (m: ReturnType<typeof routeFetch>) =>
  m.mock.calls
    .filter(([, init]) => init?.method === 'POST')
    .map(([url, init]) => ({
      url: String(url),
      key: new Headers(init?.headers).get('Idempotency-Key'),
      body: JSON.parse(init!.body as string) as { rating: number; duration_ms: number },
    }))

let user: ReturnType<typeof userEvent.setup>
beforeEach(() => {
  user = userEvent.setup()
})

describe('Review screen', () => {
  it('shows a loading state then the card front with an AI label and source link', async () => {
    setup()
    expect(await screen.findByRole('status', { name: /loading your review queue/i })).toBeVisible()
    expect(await screen.findByRole('heading', { name: 'Question 1?' })).toBeVisible()
    expect(screen.getByText(/AI-generated/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /The forgetting curve/ })).toHaveAttribute(
      'href',
      '/library/src-1',
    )
    expect(screen.queryByText('Answer 1')).not.toBeInTheDocument()
  })

  it('passes concept_id and source_id filters to the queue', async () => {
    const { fetchMock } = setup([makeItem(1)], {}, '/review?concept_id=c-9&source_id=s-9')
    await screen.findByText('Question 1?')
    const q = requestsOf(fetchMock).find((r) => r.url.pathname.endsWith('/review/queue'))!
    expect(q.url.searchParams.get('concept_id')).toBe('c-9')
    expect(q.url.searchParams.get('source_id')).toBe('s-9')
    expect(q.url.searchParams.get('limit')).toBe('20')
  })

  it('reveals with the button and shows back, explanation, italic evidence and interval labels', async () => {
    setup()
    await user.click(await screen.findByRole('button', { name: /show answer/i }))
    expect(await screen.findByText('Answer 1')).toBeVisible()
    expect(screen.getByText('Because 1')).toBeVisible()
    expect(screen.getByText(/quote 1/).closest('blockquote')).toHaveClass('italic')
    expect(screen.getByRole('button', { name: /Good.*3 d/ })).toBeVisible()
    expect(screen.getByRole('button', { name: /Again.*10 min/ })).toBeVisible()
  })

  it('reveals with Space', async () => {
    setup()
    await screen.findByText('Question 1?')
    await user.keyboard(' ')
    expect(await screen.findByText('Answer 1')).toBeVisible()
  })

  it('rates with the keys 1-4, sends rating, duration and an Idempotency-Key, and advances', async () => {
    const { fetchMock } = setup()
    await screen.findByText('Question 1?')
    await user.keyboard(' ')
    await user.keyboard('3')

    expect(await screen.findByText('Question 2?')).toBeVisible()
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    const first = posts(fetchMock)[0]!
    expect(first.url).toContain('/api/v1/review/card-1')
    expect(first.body.rating).toBe(3)
    expect(first.body.duration_ms).toBeGreaterThanOrEqual(0)
    expect(first.key).toMatch(/^[0-9a-f-]{36}$/)

    await user.keyboard(' ')
    await user.keyboard('1')
    await screen.findByText('Session complete')
    const all = posts(fetchMock)
    expect(all[1]!.body.rating).toBe(1)
    expect(all[1]!.key).not.toBe(first.key)
  })

  it('ignores rating keys before the answer is revealed', async () => {
    const { fetchMock } = setup()
    await screen.findByText('Question 1?')
    await user.keyboard('3')
    expect(posts(fetchMock)).toHaveLength(0)
    expect(screen.getByText('Question 1?')).toBeVisible()
  })

  it('rates with the buttons', async () => {
    const { fetchMock } = setup()
    await user.click(await screen.findByRole('button', { name: /show answer/i }))
    await user.click(await screen.findByRole('button', { name: /Easy/ }))
    await screen.findByText('Question 2?')
    await waitFor(() => expect(posts(fetchMock)[0]?.body.rating).toBe(4))
  })

  it('rolls back on a failing POST, shows an error, and the retry reuses the same key', async () => {
    let calls = 0
    const { fetchMock } = setup([makeItem(1), makeItem(2)], {
      'POST /api/v1/review/card-1': () => {
        calls += 1
        return calls === 1 ? jsonResponse(err('internal_error'), 503) : jsonResponse(result(1))
      },
    })
    await screen.findByText('Question 1?')
    await user.keyboard(' ')
    await user.keyboard('2')

    // Rolled back to card 1, revealed, with an inline error that hides the server detail.
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/didn't save/i)
    expect(alert).not.toHaveTextContent('server detail')
    expect(screen.getByText('Question 1?')).toBeVisible()
    expect(screen.getByText('Answer 1')).toBeVisible()

    await user.keyboard('2')
    await screen.findByText('Question 2?')
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(2))
    const [a, b] = posts(fetchMock) as [Posted, Posted]
    expect(a.key).toBe(b.key)
  })

  it('shows a summary with the breakdown, recall rate and next due', async () => {
    setup()
    await screen.findByText('Question 1?')
    await user.keyboard(' ')
    await user.keyboard('1')
    await user.keyboard(' ')
    await user.keyboard('3')
    const summary = await screen.findByRole('region', { name: /session complete/i })
    expect(summary).toHaveTextContent('reviewed 2 cards')
    expect(summary).toHaveTextContent('recalled 50%')
    expect(within(summary).getByText('Again').previousSibling).toHaveTextContent('1')
    expect(within(summary).getByText('Good').previousSibling).toHaveTextContent('1')
    expect(summary).toHaveTextContent(/Next card due/)
    expect(screen.getByRole('link', { name: /back to today/i })).toBeVisible()
  })

  it('shows the caught-up empty state when the queue is empty', async () => {
    setup([])
    expect(await screen.findByText('All caught up')).toBeVisible()
    expect(screen.getByRole('link', { name: /back to today/i })).toBeVisible()
  })

  it('uses next_due on the caught-up screen', async () => {
    const soon = new Date(Date.now() + 3 * 3_600_000).toISOString()
    setup([], { 'GET /api/v1/review/queue': () => jsonResponse({ items: [], next_due: soon }) })
    expect(await screen.findByText(/Next card due in 3 h/)).toBeVisible()
  })

  it('skips a card that was suspended elsewhere (409) instead of rolling back', async () => {
    setup([makeItem(1), makeItem(2)], {
      'POST /api/v1/review/card-1': () => jsonResponse(err('card_suspended'), 409),
    })
    await screen.findByText('Question 1?')
    await user.keyboard(' ')
    await user.keyboard('3')
    expect(await screen.findByText('Question 2?')).toBeVisible()
    expect(await screen.findByRole('alert')).toHaveTextContent(/suspended/i)
  })

  it('hides "Show in source" when the card has no chunk', async () => {
    setup([makeItem(1, { chunk_id: null })])
    await user.click(await screen.findByRole('button', { name: /show answer/i }))
    await screen.findByText('Answer 1')
    expect(screen.queryByRole('button', { name: 'Show in source' })).not.toBeInTheDocument()
  })

  it('shows an error with retry when the queue fails to load', async () => {
    let n = 0
    setup([makeItem(1)], {
      'GET /api/v1/review/queue': () => {
        n += 1
        return n === 1
          ? jsonResponse(err('internal_error'), 500)
          : jsonResponse({ items: [makeItem(1)], next_due: null })
      },
    })
    await user.click(await screen.findByRole('button', { name: /try again/i }))
    expect(await screen.findByText('Question 1?')).toBeVisible()
  })

  describe('card menu', () => {
    it('edits front/back inline and saves with PATCH', async () => {
      const { fetchMock } = setup([makeItem(1)], {
        'PATCH /api/v1/cards/card-1': ({ body }) =>
          jsonResponse({ ...makeItem(1).card, ...(body as object) }),
      })
      await screen.findByText('Question 1?')
      await user.click(screen.getByRole('button', { name: 'Card options' }))
      await user.click(await screen.findByRole('menuitem', { name: 'Edit' }))
      const front = await screen.findByLabelText('Question')
      await user.clear(front)
      await user.type(front, 'Better question?')
      await user.click(screen.getByRole('button', { name: 'Save changes' }))

      expect(await screen.findByRole('heading', { name: 'Better question?' })).toBeVisible()
      const patch = requestsOf(fetchMock).find((r) => r.method === 'PATCH')!
      expect(patch.body).toEqual({ front: 'Better question?' })
    })

    it('suspends a card and moves on', async () => {
      const { fetchMock } = setup([makeItem(1), makeItem(2)], {
        'PATCH /api/v1/cards/card-1': () =>
          jsonResponse({ ...makeItem(1).card, status: 'suspended' }),
      })
      await screen.findByText('Question 1?')
      await user.click(screen.getByRole('button', { name: 'Card options' }))
      await user.click(await screen.findByRole('menuitem', { name: 'Suspend' }))
      expect(await screen.findByText('Question 2?')).toBeVisible()
      expect(requestsOf(fetchMock).find((r) => r.method === 'PATCH')!.body).toEqual({
        status: 'suspended',
      })
    })

    it('deletes after confirmation only', async () => {
      const { fetchMock } = setup([makeItem(1), makeItem(2)], {
        'DELETE /api/v1/cards/card-1': () => new Response(null, { status: 204 }),
      })
      await screen.findByText('Question 1?')
      await user.click(screen.getByRole('button', { name: 'Card options' }))
      await user.click(await screen.findByRole('menuitem', { name: 'Delete' }))
      const dialog = await screen.findByRole('alertdialog')
      expect(requestsOf(fetchMock).some((r) => r.method === 'DELETE')).toBe(false)
      await user.click(within(dialog).getByRole('button', { name: 'Delete card' }))
      expect(await screen.findByText('Question 2?')).toBeVisible()
      expect(requestsOf(fetchMock).some((r) => r.method === 'DELETE')).toBe(true)
    })
  })

  describe('keyboard shortcuts', () => {
    it('are ignored while typing in the edit form', async () => {
      const { fetchMock } = setup([makeItem(1)])
      await screen.findByText('Question 1?')
      await user.click(screen.getByRole('button', { name: 'Card options' }))
      await user.click(await screen.findByRole('menuitem', { name: 'Edit' }))
      const front = await screen.findByLabelText('Question')
      await user.click(front)
      await user.keyboard(' 123')
      expect(front).toHaveValue('Question 1?' + ' 123')
      expect(screen.queryByRole('group', { name: /how well/i })).not.toBeInTheDocument()
      expect(posts(fetchMock)).toHaveLength(0)
    })

    it('are ignored while the delete dialog is open', async () => {
      setup([makeItem(1)])
      await screen.findByText('Question 1?')
      await user.click(screen.getByRole('button', { name: 'Card options' }))
      await user.click(await screen.findByRole('menuitem', { name: 'Delete' }))
      await screen.findByRole('alertdialog')
      await user.keyboard('x')
      await user.keyboard('1')
      expect(screen.queryByText('Answer 1')).not.toBeInTheDocument()
    })
  })
})
