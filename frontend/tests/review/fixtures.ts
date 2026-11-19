import type { QueueItem, ReviewStats } from '@/features/review/types'

export function makeItem(n: number, overrides: Partial<QueueItem['card']> = {}): QueueItem {
  return {
    card: {
      id: `card-${n}`,
      front: `Question ${n}?`,
      back: `Answer ${n}`,
      explanation: `Because ${n}`,
      evidence_quote: `quote ${n}`,
      source_id: 'src-1',
      source_title: 'The forgetting curve',
      chunk_id: `ch-${n}`,
      concept_id: 'c-1',
      concept_name: 'Spaced repetition',
      suspended: false,
      ...overrides,
    },
    previews: {
      '1': { due: '2026-11-19T10:10:00Z', interval_text: '10 min' },
      '2': { due: '2026-11-20T10:00:00Z', interval_text: '1 d' },
      '3': { due: '2026-11-22T10:00:00Z', interval_text: '3 d' },
      '4': { due: '2026-11-26T10:00:00Z', interval_text: '7 d' },
    },
    is_new: n === 1,
  }
}

export function makeStats(overrides: Partial<ReviewStats> = {}): ReviewStats {
  return {
    due_today: 5,
    new_available: 3,
    reviews_7d: 20,
    recall_rate_7d: 0.8,
    streak: 3,
    streak_days: [false, false, false, false, true, true, true],
    ...overrides,
  }
}
