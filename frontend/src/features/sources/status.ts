import { ApiError } from '@/lib/api'

import type { SourceKind, SourceOut, SourceStatus } from './types'

/** Max characters for pasted text (AI_SPEC §10). */
export const MAX_SOURCE_CHARS = 200_000

export const IN_PROGRESS_STATUSES: readonly SourceStatus[] = [
  'queued',
  'fetching',
  'extracting',
  'chunking',
  'embedding',
  'mapping',
  'generating_cards',
]

/** Terminal statuses stop polling (ARCHITECTURE §7). */
export const TERMINAL_STATUSES: readonly SourceStatus[] = ['ready', 'needs_input', 'failed']

export function isInProgress(status: SourceStatus): boolean {
  return IN_PROGRESS_STATUSES.includes(status)
}

/** Friendly labels follow PRD Flow A: Queued → Reading → Splitting → Finding concepts → … */
export const STATUS_LABELS: Record<SourceStatus, string> = {
  queued: 'Queued',
  fetching: 'Fetching',
  extracting: 'Reading',
  chunking: 'Splitting',
  embedding: 'Indexing',
  mapping: 'Finding concepts',
  generating_cards: 'Writing questions',
  ready: 'Ready',
  needs_input: 'Needs your input',
  failed: 'Failed',
}

export const KIND_LABELS: Record<SourceKind, string> = {
  article_url: 'Article',
  youtube_url: 'YouTube',
  text_note: 'Notes',
  transcript: 'Transcript',
}

export const POLL_FAST_MS = 2_000
export const POLL_SLOW_MS = 5_000
export const POLL_BACKOFF_AFTER_MS = 60_000

/**
 * Polling cadence (ARCHITECTURE §7): every 2 s while anything is in progress, 5 s once polling has
 * run for 60 s, and off (`false`) when every status is terminal.
 */
export function pollInterval(statuses: readonly SourceStatus[], elapsedMs: number): number | false {
  if (!statuses.some(isInProgress)) return false
  return elapsedMs >= POLL_BACKOFF_AFTER_MS ? POLL_SLOW_MS : POLL_FAST_MS
}

export const YOUTUBE_TRANSCRIPT_HELP =
  "YouTube didn't share the transcript with us. Open the video → ⋯ → Show transcript → copy and paste it here."

const ERROR_CODE_MESSAGES: Record<string, string> = {
  fetch_blocked:
    "We couldn't open that page. It may block automated readers or not be publicly reachable. Copy the text and add it as Notes instead.",
  extract_empty:
    "We couldn't find enough readable text on that page. Copy the article text and add it as Notes instead.",
  too_large:
    'This source is longer than 200,000 characters. Split it into smaller parts and add them separately.',
}

/** User-facing explanation for `needs_input` / `failed`. Known codes win over server text. */
export function statusMessage(
  source: Pick<SourceOut, 'status' | 'kind' | 'status_detail' | 'error_code'>,
): string | null {
  if (source.error_code && ERROR_CODE_MESSAGES[source.error_code]) {
    return ERROR_CODE_MESSAGES[source.error_code]!
  }
  if (source.status === 'needs_input') {
    if (source.kind === 'youtube_url') return YOUTUBE_TRANSCRIPT_HELP
    return source.status_detail ?? 'Paste the text for this source to continue.'
  }
  if (source.status === 'failed') {
    return source.status_detail ?? 'Something went wrong while processing this source. Try again.'
  }
  return null
}

/** Friendly copy for a failed request (never the raw server message). */
export function requestErrorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) return fallback
  switch (error.code) {
    case 'rate_limited':
      return "You've reached today's limit for adding sources. Try again tomorrow."
    case 'too_large':
      return 'That text is longer than 200,000 characters. Split it into smaller parts.'
    case 'validation_error':
      return "Something about that input wasn't accepted. Check the link or text and try again."
    case 'network_error':
      return "Couldn't reach Trail. Check your connection and try again."
    default:
      if (error.status === 429) {
        return "You've reached today's limit for adding sources. Try again tomorrow."
      }
      if (error.status === 413) {
        return 'That text is longer than 200,000 characters. Split it into smaller parts.'
      }
      return fallback
  }
}

/** Display title: the record's title, else the URL host, else a kind-based fallback. */
export function sourceTitle(source: Pick<SourceOut, 'title' | 'url' | 'kind'>): string {
  const title = source.title?.trim()
  if (title) return title
  if (source.url) {
    try {
      return new URL(source.url).hostname.replace(/^www\./, '')
    } catch {
      return source.url
    }
  }
  return source.kind === 'transcript' ? 'Untitled transcript' : 'Untitled note'
}

const dateFormat = new Intl.DateTimeFormat(undefined, {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
})

export function formatAddedDate(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '' : dateFormat.format(date)
}

const YOUTUBE_HOSTS = new Set(['youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be'])

export type UrlCheck = { ok: true; url: string; kind: SourceKind } | { ok: false; message: string }

/** Client-side check: http(s) only, with a host. The server's SSRF guard is the real control. */
export function checkUrl(raw: string): UrlCheck {
  const value = raw.trim()
  if (!value) return { ok: false, message: 'Paste a link to an article or a YouTube video.' }
  let parsed: URL
  try {
    parsed = new URL(value)
  } catch {
    return { ok: false, message: 'That doesn’t look like a link. It should start with https://' }
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return { ok: false, message: 'Only http:// and https:// links are supported.' }
  }
  if (!parsed.hostname) return { ok: false, message: 'That link is missing a website address.' }
  const host = parsed.hostname.toLowerCase().replace(/^www\./, '')
  return { ok: true, url: value, kind: YOUTUBE_HOSTS.has(host) ? 'youtube_url' : 'article_url' }
}

export const numberFormat = new Intl.NumberFormat()

export function plural(count: number, one: string, many: string): string {
  return `${numberFormat.format(count)} ${count === 1 ? one : many}`
}
