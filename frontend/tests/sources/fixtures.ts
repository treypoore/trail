import type { SourceDetail, SourceOut } from '@/features/sources/types'

export function makeSource(overrides: Partial<SourceDetail> = {}): SourceDetail {
  const base: SourceOut = {
    id: 'src-1',
    kind: 'article_url',
    url: 'https://example.com/forgetting-curve',
    title: 'The forgetting curve',
    author: null,
    status: 'ready',
    status_detail: null,
    error_code: null,
    char_count: 5400,
    concept_count: 7,
    card_count: 12,
    created_at: '2026-11-18T15:00:00Z',
    processed_at: '2026-11-18T15:01:00Z',
  }
  return {
    ...base,
    text_preview: 'Ebbinghaus measured how memory decays.',
    text_truncated: false,
    ...overrides,
  }
}

export function page(items: SourceOut[], next_cursor: string | null = null) {
  return { items, next_cursor }
}
