import type { ConceptDetail, ConceptSummary } from '@/features/concepts/api'

export function makeConcept(overrides: Partial<ConceptSummary> = {}): ConceptSummary {
  return {
    id: 'c-1',
    name: 'Spaced repetition',
    definition: 'Reviewing material at increasing intervals.',
    importance: 5,
    mastery: 'not_started',
    source_count: 1,
    mention_count: 2,
    user_edited: false,
    ...overrides,
  }
}

export function makeConceptDetail(overrides: Partial<ConceptDetail> = {}): ConceptDetail {
  return {
    ...makeConcept(),
    definition_chunk: {
      source_id: 'src-1',
      source_title: 'The forgetting curve',
      chunk_id: 'ch-1',
    },
    mentions: [
      {
        source_id: 'src-1',
        source_title: 'The forgetting curve',
        chunk_id: 'ch-1',
        evidence_quote: 'intervals that grow',
      },
    ],
    related: [],
    cards: [],
    status: 'active',
    ...overrides,
  }
}

export const err = (code: string, message = 'server detail') => ({ error: { code, message } })
