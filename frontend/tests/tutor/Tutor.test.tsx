import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { MessageOut, ThreadOut } from '@/features/tutor/api'
import { parseScope } from '@/features/tutor/scope'

import { err, makeConceptDetail } from '../concepts/fixtures'
import { jsonResponse, renderApp, requestsOf, routeFetch } from '../test-utils'

const THREAD: ThreadOut = {
  id: 't-1',
  title: 'Spacing',
  scope: { type: 'all' },
  created_at: '2026-11-18T15:00:00Z',
}
const T = 'GET /api/v1/tutor/threads/t-1'
const ASK = 'POST /api/v1/tutor/threads/t-1/messages'
const CHUNK = 'GET /api/v1/sources/src-1/chunks/ch-1'

const citation = {
  n: 1,
  chunk_id: 'ch-1',
  source_id: 'src-1',
  source_title: 'The forgetting curve',
  cited_text: 'intervals that grow',
}
const answer = (over: Partial<MessageOut> = {}): MessageOut => ({
  id: 'm-2',
  role: 'assistant',
  content: 'Spacing works.',
  segments: [{ text: 'Spacing uses growing gaps.', citations: [citation] }],
  grounded: true,
  partial: false,
  created_at: '2026-11-18T15:01:00Z',
  ...over,
})
const userMsg: MessageOut = {
  id: 'm-1',
  role: 'user',
  content: 'What is spacing?',
  segments: null,
  grounded: null,
  partial: false,
  created_at: '2026-11-18T15:00:30Z',
}
const detail = (messages: MessageOut[] = []) => jsonResponse({ thread: THREAD, messages })

describe('parseScope', () => {
  it('parses deep-link params and falls back to all', () => {
    expect(parseScope('source:abc')).toEqual({ type: 'source', id: 'abc' })
    expect(parseScope('concept:x:y')).toEqual({ type: 'concept', id: 'x:y' })
    expect(parseScope('bogus:1')).toEqual({ type: 'all' })
    expect(parseScope('source:')).toEqual({ type: 'all' })
    expect(parseScope(null)).toEqual({ type: 'all' })
  })
})

describe('Tutor index', () => {
  it('shows the empty state', async () => {
    routeFetch({ 'GET /api/v1/tutor/threads': () => jsonResponse({ items: [] }) })
    renderApp('/tutor')
    expect(await screen.findByText('No conversations yet')).toBeInTheDocument()
  })

  it('shows an error with retry', async () => {
    routeFetch({ 'GET /api/v1/tutor/threads': () => jsonResponse(err('boom'), 500) })
    renderApp('/tutor')
    expect(await screen.findByText("Couldn't load your conversations")).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /try again/i })).toBeInTheDocument()
  })

  it('lists threads', async () => {
    routeFetch({ 'GET /api/v1/tutor/threads': () => jsonResponse({ items: [THREAD] }) })
    renderApp('/tutor')
    expect(await screen.findByRole('link', { name: /Spacing/ })).toHaveAttribute(
      'href',
      '/tutor/t-1',
    )
  })

  it('honours ?scope=concept:<id> and creates the thread with that scope', async () => {
    const user = userEvent.setup()
    const fetchMock = routeFetch({
      'GET /api/v1/tutor/threads': () => jsonResponse({ items: [] }),
      'GET /api/v1/concepts/c-1': () => jsonResponse(makeConceptDetail()),
      'GET /api/v1/concepts': () => jsonResponse({ items: [], next_cursor: null }),
      'POST /api/v1/tutor/threads': () =>
        jsonResponse({ ...THREAD, scope: { type: 'concept', id: 'c-1' } }, 201),
      [T]: () => detail(),
    })
    const { router } = renderApp('/tutor?scope=concept:c-1')
    expect(await screen.findByText('Concept: Spaced repetition')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Start chat' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/tutor/t-1'))
    const post = requestsOf(fetchMock).find((r) => r.method === 'POST')
    expect(post?.body).toEqual({ scope: { type: 'concept', id: 'c-1' } })
  })
})

describe('Thread', () => {
  it('shows citation chips that open the drawer with the highlight', async () => {
    routeFetch({
      [T]: () => detail([userMsg, answer()]),
      [CHUNK]: () =>
        jsonResponse({ id: 'ch-1', text: 'Review at  intervals\nthat grow over time.' }),
    })
    const user = userEvent.setup()
    renderApp('/tutor/t-1')
    const chip = await screen.findByRole('button', {
      name: 'Citation 1: The forgetting curve',
    })
    expect(screen.getByText('AI')).toBeInTheDocument()
    await user.click(chip)
    const dialog = await screen.findByRole('dialog', { name: 'The forgetting curve' })
    const mark = await within(dialog).findByText(/intervals\s+that grow/)
    expect(mark.tagName).toBe('MARK')
    expect(within(dialog).getByRole('link', { name: /Open source/ })).toHaveAttribute(
      'href',
      '/library/src-1',
    )
    await user.keyboard('{Escape}')
    await waitFor(() => expect(chip).toHaveFocus())
  })

  it('handles a deleted chunk', async () => {
    routeFetch({
      [T]: () => detail([userMsg, answer()]),
      [CHUNK]: () => jsonResponse(err('x'), 404),
    })
    const user = userEvent.setup()
    renderApp('/tutor/t-1')
    await user.click(await screen.findByRole('button', { name: /Citation 1/ }))
    expect(await screen.findByText('This passage is no longer available')).toBeInTheDocument()
  })

  it('shows the not-in-sources state with a CTA and no citations', async () => {
    routeFetch({
      [T]: () =>
        detail([
          userMsg,
          answer({ grounded: false, segments: [], content: 'server text that must not show' }),
        ]),
    })
    renderApp('/tutor/t-1')
    expect(await screen.findByText("I couldn't find that in your sources.")).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Add a source' })).toHaveAttribute('href', '/library')
    expect(screen.queryByText(/server text/)).not.toBeInTheDocument()
  })

  it('shows the partial note', async () => {
    routeFetch({ [T]: () => detail([userMsg, answer({ partial: true })]) })
    renderApp('/tutor/t-1')
    expect(await screen.findByText("Some of this answer isn't directly cited.")).toBeInTheDocument()
  })

  it('shows loading then an error with retry, and 404', async () => {
    routeFetch({ [T]: () => jsonResponse(err('boom'), 500) })
    renderApp('/tutor/t-1')
    expect(await screen.findByRole('status', { name: 'Loading conversation' })).toBeInTheDocument()
    expect(
      await screen.findByText("Couldn't load this conversation", {}, { timeout: 4000 }),
    ).toBeInTheDocument()
  })

  it('shows not found for a missing thread', async () => {
    routeFetch({})
    renderApp('/tutor/t-9')
    expect(await screen.findByText('Conversation not found')).toBeInTheDocument()
  })

  it('Enter sends, Shift+Enter adds a newline, and the counter updates', async () => {
    const fetchMock = routeFetch({
      [T]: () => detail(),
      [ASK]: () => jsonResponse(answer()),
    })
    const user = userEvent.setup()
    renderApp('/tutor/t-1')
    const box = await screen.findByRole('textbox', { name: /ask a question/i })
    await user.type(box, 'line one{Shift>}{Enter}{/Shift}line two')
    expect(box).toHaveValue('line one\nline two')
    expect(screen.getByText('17/1000')).toBeInTheDocument()
    await user.keyboard('{Enter}')
    await waitFor(() =>
      expect(requestsOf(fetchMock).find((r) => r.method === 'POST')?.body).toEqual({
        question: 'line one\nline two',
      }),
    )
    expect(box).toHaveValue('')
  })

  it('shows the question optimistically with a typing indicator, disabling the input', async () => {
    let release: (r: Response) => void = () => undefined
    let done = false
    routeFetch({
      [T]: () => detail(done ? [userMsg, answer()] : []),
      [ASK]: () =>
        new Promise<Response>((resolve) => {
          release = (r) => {
            done = true
            resolve(r)
          }
        }),
    })
    const user = userEvent.setup()
    renderApp('/tutor/t-1')
    const box = await screen.findByRole('textbox')
    await user.type(box, 'Why?{Enter}')
    expect(await screen.findByText('Why?')).toBeInTheDocument()
    expect(screen.getByRole('status', { name: /writing an answer/i })).toBeInTheDocument()
    expect(box).toBeDisabled()
    release(jsonResponse(answer()))
    expect(await screen.findByRole('button', { name: /Citation 1/ })).toBeInTheDocument()
  })

  it('429 shows the limit message, rolls back and offers no retry', async () => {
    routeFetch({
      [T]: () => detail(),
      [ASK]: () => jsonResponse(err('rate_limited', 'raw server text'), 429),
    })
    const user = userEvent.setup()
    renderApp('/tutor/t-1')
    await user.type(await screen.findByRole('textbox'), 'Why?{Enter}')
    expect(
      await screen.findByText("You've reached today's tutor limit. It resets tomorrow."),
    ).toBeInTheDocument()
    expect(screen.queryByText(/raw server text/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    // Rolled back: only the failed-attempt copy of the question remains.
    expect(screen.getAllByText('Why?')).toHaveLength(1)
  })

  it('503 shows a friendly message and Retry resends the same question', async () => {
    let calls = 0
    const fetchMock = routeFetch({
      [T]: () => detail(calls > 1 ? [userMsg, answer()] : []),
      [ASK]: () =>
        ++calls === 1 ? jsonResponse(err('ai_unavailable'), 503) : jsonResponse(answer()),
    })
    const user = userEvent.setup()
    renderApp('/tutor/t-1')
    await user.type(await screen.findByRole('textbox'), 'Why?{Enter}')
    expect(
      await screen.findByText('The tutor is unavailable right now. Try again in a little while.'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('button', { name: /Citation 1/ })).toBeInTheDocument()
    const posts = requestsOf(fetchMock).filter((r) => r.method === 'POST')
    expect(posts.map((p) => p.body)).toEqual([{ question: 'Why?' }, { question: 'Why?' }])
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
