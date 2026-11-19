// TODO(gen:api): replace this hand-written module with types from `components['schemas']` once
// the review endpoints appear in src/api/schema.d.ts (`npm run gen:api`). Field names follow the
// Phase 4 contract handed to the frontend and may differ slightly from the generated ones.

export type Rating = 1 | 2 | 3 | 4

export interface ReviewCard {
  id: string
  front: string
  back: string
  explanation: string | null
  evidence_quote: string
  source_id: string
  source_title: string | null
  chunk_id: string
  concept_id: string | null
  concept_name: string | null
  suspended: boolean
}

export interface RatingPreview {
  due: string
  interval_text: string
}

export interface QueueItem {
  card: ReviewCard
  previews: Record<'1' | '2' | '3' | '4', RatingPreview>
  is_new: boolean
}

export interface ReviewQueue {
  items: QueueItem[]
}

export interface ReviewResult {
  due: string
  interval_text: string
  card: ReviewCard
}

export interface ReviewStats {
  due_today: number
  new_available: number
  reviews_7d: number
  recall_rate_7d: number | null
  streak: number
  streak_days: boolean[]
}

export interface CardPatch {
  front?: string
  back?: string
  explanation?: string | null
  suspended?: boolean
}

export interface QueueFilters {
  limit?: number
  concept_id?: string | null
  source_id?: string | null
}
