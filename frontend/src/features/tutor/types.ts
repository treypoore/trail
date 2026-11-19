// TODO(gen:api): replace with `components['schemas'][...]` once `npm run gen:api` includes the tutor
// endpoints. Hand-written against the Phase 5 contract only until then.

export type TutorScope =
  { type: 'all' } | { type: 'source'; id: string } | { type: 'concept'; id: string }

export interface ThreadOut {
  id: string
  title: string | null
  scope: TutorScope
  created_at: string
}

export interface Citation {
  n: number
  chunk_id: string
  source_id: string
  source_title: string | null
  cited_text: string
}

export interface Segment {
  text: string
  citations: Citation[]
}

export interface MessageOut {
  id: string
  role: 'user' | 'assistant'
  content: string
  segments: Segment[]
  grounded: boolean
  partial: boolean
  created_at: string
}

export interface ThreadDetail {
  thread: ThreadOut
  messages: MessageOut[]
}

export interface ThreadList {
  items: ThreadOut[]
}
