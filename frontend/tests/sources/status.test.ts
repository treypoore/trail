import { describe, expect, it } from 'vitest'

import {
  checkUrl,
  IN_PROGRESS_STATUSES,
  pollInterval,
  requestErrorMessage,
  sourceTitle,
  statusMessage,
  TERMINAL_STATUSES,
  YOUTUBE_TRANSCRIPT_HELP,
} from '@/features/sources/status'
import { ApiError } from '@/lib/api'

describe('pollInterval (ARCHITECTURE §7)', () => {
  it('polls every 2 s while any source is in progress', () => {
    for (const status of IN_PROGRESS_STATUSES) {
      expect(pollInterval([status], 0)).toBe(2000)
      expect(pollInterval(['ready', status], 59_999)).toBe(2000)
    }
  })

  it('backs off to 5 s after 60 s of polling', () => {
    expect(pollInterval(['embedding'], 60_000)).toBe(5000)
    expect(pollInterval(['queued'], 300_000)).toBe(5000)
  })

  it('stops once every status is terminal (ready, needs_input, failed)', () => {
    for (const status of TERMINAL_STATUSES) expect(pollInterval([status], 0)).toBe(false)
    expect(pollInterval(['ready', 'needs_input', 'failed'], 10_000)).toBe(false)
    expect(pollInterval([], 0)).toBe(false)
  })
})

describe('checkUrl', () => {
  it('accepts http and https links and detects YouTube', () => {
    expect(checkUrl(' https://example.com/a ')).toEqual({
      ok: true,
      url: 'https://example.com/a',
      kind: 'article_url',
    })
    expect(checkUrl('http://example.com')).toMatchObject({ ok: true, kind: 'article_url' })
    for (const yt of [
      'https://www.youtube.com/watch?v=abc',
      'https://youtu.be/abc',
      'https://m.youtube.com/watch?v=abc',
    ]) {
      expect(checkUrl(yt)).toMatchObject({ ok: true, kind: 'youtube_url' })
    }
  })

  it('rejects empty input, non-URLs and other schemes', () => {
    expect(checkUrl('')).toMatchObject({ ok: false })
    expect(checkUrl('example.com')).toMatchObject({ ok: false })
    expect(checkUrl('file:///etc/passwd')).toMatchObject({
      ok: false,
      message: 'Only http:// and https:// links are supported.',
    })
    expect(checkUrl('javascript:alert(1)')).toMatchObject({ ok: false })
    expect(checkUrl('ftp://example.com/x')).toMatchObject({ ok: false })
  })
})

describe('statusMessage', () => {
  const base = { status_detail: null, error_code: null } as const

  it('uses friendly copy for known error codes', () => {
    for (const code of ['fetch_blocked', 'extract_empty', 'too_large']) {
      const msg = statusMessage({
        ...base,
        kind: 'article_url',
        status: 'failed',
        error_code: code,
      })
      expect(msg).toBeTruthy()
      expect(msg).not.toContain(code)
    }
  })

  it('shows the Flow C instructions for YouTube needing input', () => {
    expect(statusMessage({ ...base, kind: 'youtube_url', status: 'needs_input' })).toBe(
      YOUTUBE_TRANSCRIPT_HELP,
    )
  })

  it('falls back to status_detail, then a generic message', () => {
    expect(
      statusMessage({ ...base, kind: 'article_url', status: 'failed', status_detail: 'Nope.' }),
    ).toBe('Nope.')
    expect(statusMessage({ ...base, kind: 'article_url', status: 'failed' })).toMatch(/Try again/)
    expect(statusMessage({ ...base, kind: 'article_url', status: 'ready' })).toBeNull()
  })
})

describe('requestErrorMessage', () => {
  it('maps rate_limited and validation_error without leaking the server message', () => {
    const rl = requestErrorMessage(new ApiError(429, 'rate_limited', 'bucket=42'), 'x')
    expect(rl).toMatch(/limit/)
    expect(rl).not.toContain('bucket')
    const ve = requestErrorMessage(new ApiError(422, 'validation_error', 'loc body.url'), 'x')
    expect(ve).not.toContain('loc')
    expect(requestErrorMessage(new ApiError(500, 'internal_error', 'trace'), 'fallback')).toBe(
      'fallback',
    )
    expect(requestErrorMessage(new Error('boom'), 'fallback')).toBe('fallback')
  })
})

describe('sourceTitle', () => {
  it('prefers the title, then the host, then a kind fallback', () => {
    expect(sourceTitle({ title: ' T ', url: null, kind: 'text_note' })).toBe('T')
    expect(
      sourceTitle({ title: null, url: 'https://www.example.com/x', kind: 'article_url' }),
    ).toBe('example.com')
    expect(sourceTitle({ title: null, url: null, kind: 'transcript' })).toBe('Untitled transcript')
  })
})
