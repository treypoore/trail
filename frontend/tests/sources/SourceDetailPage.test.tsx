import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { YOUTUBE_TRANSCRIPT_HELP } from '@/features/sources/status'
import type { SourceDetail } from '@/features/sources/api'

import { jsonResponse, renderApp, requestsOf, routeFetch } from '../test-utils'
import { makeSource, page } from './fixtures'

/** Matches the StatusChip whose full text is `Status: <label>`. */
const chip = (label: string) => (_: string, el: Element | null) =>
  el?.hasAttribute('data-status') === true && el.textContent === `Status: ${label}`

const DETAIL = 'GET /api/v1/sources/src-1'

const detailCalls = (fetchMock: ReturnType<typeof routeFetch>) =>
  requestsOf(fetchMock).filter(
    (r) => r.method === 'GET' && r.url.pathname === '/api/v1/sources/src-1',
  ).length

describe('Source detail page', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('shows title, kind, link, counts and a plain-text preview', async () => {
    routeFetch({
      [DETAIL]: () =>
        jsonResponse(makeSource({ text_preview: '<b>not html</b> Ebbinghaus', char_count: 9000 })),
    })
    renderApp('/library/src-1')

    expect(
      await screen.findByRole('heading', { level: 1, name: 'The forgetting curve' }),
    ).toBeInTheDocument()
    expect(screen.getByText(chip('Ready'))).toBeInTheDocument()
    expect(screen.getByText('Article')).toBeInTheDocument()
    const link = screen.getByRole('link', { name: /example\.com\/forgetting-curve/ })
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(screen.getByText('Concepts', { selector: 'dt' }).nextElementSibling).toHaveTextContent(
      '7',
    )
    expect(screen.getByText('Questions').nextElementSibling).toHaveTextContent('12')
    // Source text is rendered as text, never as markup.
    expect(screen.getByText(/<b>not html<\/b> Ebbinghaus/)).toBeInTheDocument()
  })

  it('shows a not-found state for a 404', async () => {
    routeFetch({})
    renderApp('/library/src-1')
    expect(await screen.findByText('Source not found')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to your library' })).toHaveAttribute(
      'href',
      '/library',
    )
  })

  it('needs transcript: paste + Continue sends PATCH {text} and resumes', async () => {
    let current: SourceDetail = makeSource({
      kind: 'youtube_url',
      url: 'https://www.youtube.com/watch?v=abc',
      status: 'needs_input',
      status_detail: 'server text',
      concept_count: 0,
      card_count: 0,
      text_preview: null,
    })
    const fetchMock = routeFetch({
      [DETAIL]: () => jsonResponse(current),
      'PATCH /api/v1/sources/src-1': ({ body }) => {
        current = { ...current, status: 'extracting', status_detail: null }
        return jsonResponse({ ...current, echoed: body })
      },
    })
    const user = userEvent.setup()
    renderApp('/library/src-1')

    const panel = (await screen.findByRole('heading', { name: 'Needs transcript' })).closest(
      'section',
    )!
    expect(panel).toHaveTextContent(YOUTUBE_TRANSCRIPT_HELP)

    await user.click(within(panel).getByRole('button', { name: 'Continue' }))
    expect(within(panel).getByRole('alert')).toHaveTextContent('Paste the transcript first.')

    await user.type(within(panel).getByLabelText('Transcript'), 'Welcome back to the show.')
    expect(within(panel).getByText('25 / 200,000 characters')).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: 'Continue' }))

    expect(await screen.findByText(chip('Reading'))).toBeInTheDocument()
    const patch = requestsOf(fetchMock).find((r) => r.method === 'PATCH')!
    expect(patch.body).toEqual({ text: 'Welcome back to the show.' })
    expect(screen.queryByRole('heading', { name: 'Needs transcript' })).not.toBeInTheDocument()
  })

  it('failed: shows a friendly reason and Retry re-enqueues', async () => {
    let current: SourceDetail = makeSource({
      status: 'failed',
      error_code: 'fetch_blocked',
      status_detail: 'HTTP 403 from upstream',
    })
    const fetchMock = routeFetch({
      [DETAIL]: () => jsonResponse(current),
      'POST /api/v1/sources/src-1/retry': () => {
        current = { ...current, status: 'queued', error_code: null, status_detail: null }
        return jsonResponse({ source: current, job_id: 'j2' }, 202)
      },
    })
    const user = userEvent.setup()
    renderApp('/library/src-1')

    const panel = (
      await screen.findByRole('heading', { name: "We couldn't process this source" })
    ).closest('section')!
    expect(panel).toHaveTextContent(/couldn't open that page/)
    expect(panel).not.toHaveTextContent('HTTP 403')

    await user.click(within(panel).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText(chip('Queued'))).toBeInTheDocument()
    expect(requestsOf(fetchMock).some((r) => r.method === 'POST')).toBe(true)
  })

  it('delete asks for confirmation, then deletes and returns to the library', async () => {
    const fetchMock = routeFetch({
      [DETAIL]: () => jsonResponse(makeSource()),
      'DELETE /api/v1/sources/src-1': () => new Response(null, { status: 204 }),
      'GET /api/v1/sources': () => jsonResponse(page([])),
    })
    const user = userEvent.setup()
    const { router } = renderApp('/library/src-1')

    await user.click(await screen.findByRole('button', { name: 'Delete' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Delete this source?' })
    expect(dialog).toHaveTextContent('“The forgetting curve”')

    // Cancel does nothing.
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(requestsOf(fetchMock).some((r) => r.method === 'DELETE')).toBe(false)

    await user.click(screen.getByRole('button', { name: 'Delete' }))
    const again = await screen.findByRole('alertdialog')
    await user.click(within(again).getByRole('button', { name: 'Delete source' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/library'))
    expect(await screen.findByText('Your library is empty')).toBeInTheDocument()
    expect(requestsOf(fetchMock).filter((r) => r.method === 'DELETE')).toHaveLength(1)
  })

  it('polls every 2 s while in progress and stops once the source is ready', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const sequence: SourceDetail['status'][] = ['embedding', 'mapping', 'ready']
    let i = 0
    const fetchMock = routeFetch({
      [DETAIL]: () => jsonResponse(makeSource({ status: sequence[Math.min(i++, 2)]! })),
    })
    renderApp('/library/src-1')

    expect(await screen.findByText(chip('Indexing'))).toBeInTheDocument()
    expect(detailCalls(fetchMock)).toBe(1)

    await act(() => vi.advanceTimersByTimeAsync(2_000))
    expect(await screen.findByText(chip('Finding concepts'))).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(2_000))
    expect(await screen.findByText(chip('Ready'))).toBeInTheDocument()
    const callsAtReady = detailCalls(fetchMock)
    expect(callsAtReady).toBe(3)

    await act(() => vi.advanceTimersByTimeAsync(30_000))
    expect(detailCalls(fetchMock)).toBe(callsAtReady)
  })

  it('does not poll a source that is already waiting for input', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = routeFetch({
      [DETAIL]: () => jsonResponse(makeSource({ kind: 'youtube_url', status: 'needs_input' })),
    })
    renderApp('/library/src-1')
    await screen.findByText(chip('Needs your input'))
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    expect(detailCalls(fetchMock)).toBe(1)
  })

  it('backs off to 5 s after 60 s of polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = routeFetch({
      [DETAIL]: () => jsonResponse(makeSource({ status: 'queued' })),
    })
    renderApp('/library/src-1')
    await screen.findByText(chip('Queued'))

    for (let t = 0; t < 31; t += 1) await act(() => vi.advanceTimersByTimeAsync(2_000))
    const afterMinute = detailCalls(fetchMock)
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    // Two polls in the next 10 s (5 s cadence), not five (2 s cadence).
    expect(detailCalls(fetchMock) - afterMinute).toBeLessThanOrEqual(2)
    expect(detailCalls(fetchMock) - afterMinute).toBeGreaterThanOrEqual(1)
  })
})
