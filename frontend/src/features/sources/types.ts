/**
 * TODO(gen:api): temporary hand-written shapes for the sources API (ARCHITECTURE §5), used until
 * the backend routes land and `npm run gen:api` regenerates `src/api/schema.d.ts`. Then replace
 * each type here with `components['schemas'][...]` (see features/settings/api.ts) and delete
 * anything the generated schema already covers.
 */

/** `app.source_kind` (ARCHITECTURE §4). */
export type SourceKind = 'article_url' | 'youtube_url' | 'text_note' | 'transcript'

/** `app.source_status` (ARCHITECTURE §4, §7). */
export type SourceStatus =
  | 'queued'
  | 'fetching'
  | 'extracting'
  | 'chunking'
  | 'embedding'
  | 'mapping'
  | 'generating_cards'
  | 'ready'
  | 'needs_input'
  | 'failed'

/** One source in a list. Counts come from the record, never from the model. */
export interface SourceOut {
  id: string
  kind: SourceKind
  url: string | null
  title: string | null
  author: string | null
  status: SourceStatus
  status_detail: string | null
  error_code: string | null
  char_count: number | null
  concept_count: number
  card_count: number
  created_at: string
  processed_at: string | null
}

/** GET /sources/{id}: the list fields plus the first 2,000 chars of text. */
export interface SourceDetail extends SourceOut {
  text_preview: string | null
  text_truncated: boolean
}

export interface SourceCreate {
  kind: SourceKind
  url?: string
  text?: string
  title?: string
}

/** 202 `{source, job_id}` or 200 `{source, duplicate: true}`. */
export interface SourceCreateResponse {
  source: SourceOut
  job_id?: string | null
  duplicate?: boolean
}

export interface SourceList {
  items: SourceOut[]
  next_cursor: string | null
}

export interface SourceUpdate {
  title?: string
  text?: string
}
