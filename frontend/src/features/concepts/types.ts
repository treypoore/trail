// TODO(gen:api): temporary hand-written contract; replace with
// `components['schemas'][...]` from src/api/schema.d.ts after `npm run gen:api`.
export interface ConceptSummary {
  id: string
  name: string
  definition: string
  /** 1 (minor) to 5 (core). */
  importance: number
  /** Null until the user has reviewed cards for this concept. */
  mastery: number | null
  source_count: number
  mention_count: number
  user_edited: boolean
}

export interface ConceptList {
  items: ConceptSummary[]
  next_cursor: string | null
}

export interface ConceptMention {
  source_id: string
  source_title: string | null
  chunk_id: string
  evidence_quote: string
}

export interface ConceptDefinitionChunk {
  source_id: string
  source_title: string | null
  chunk_id: string
}

export interface ConceptDetail extends ConceptSummary {
  definition_chunk: ConceptDefinitionChunk | null
  mentions: ConceptMention[]
  related: unknown[]
  cards: unknown[]
  status: string
}

export interface ConceptPatch {
  name?: string
  definition?: string
}
