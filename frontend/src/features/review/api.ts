import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'

import type { components } from '@/api/schema'

/** API shapes, generated from the FastAPI OpenAPI schema (`npm run gen:api`). */
export type ReviewCard = components['schemas']['CardOut']
export type QueueItem = components['schemas']['QueueItem']
export type ReviewQueue = components['schemas']['QueueResponse']
export type ReviewResult = components['schemas']['ReviewResponse']
export type ReviewStats = components['schemas']['ReviewStats']
export type CardPatch = components['schemas']['CardPatch']
export type Rating = 1 | 2 | 3 | 4
export type RatingName = keyof components['schemas']['RatingPreview']

export interface QueueFilters {
  limit?: number
  concept_id?: string | null
  source_id?: string | null
}

export const reviewKeys = {
  all: ['review'] as const,
  queue: (filters: QueueFilters) => [...reviewKeys.all, 'queue', filters] as const,
  stats: () => [...reviewKeys.all, 'stats'] as const,
}

function queuePath(filters: QueueFilters): string {
  const params = new URLSearchParams()
  params.set('limit', String(filters.limit ?? 20))
  if (filters.concept_id) params.set('concept_id', filters.concept_id)
  if (filters.source_id) params.set('source_id', filters.source_id)
  return `/api/v1/review/queue?${params.toString()}`
}

/**
 * GET /api/v1/review/queue. A session works from a snapshot, so this never refetches on its own
 * and keeps nothing in the cache after the page unmounts (gcTime 0): every visit starts fresh.
 */
export function useReviewQueue(filters: QueueFilters) {
  return useQuery({
    queryKey: reviewKeys.queue(filters),
    queryFn: ({ signal }) => apiFetch<ReviewQueue>(queuePath(filters), { signal }),
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  })
}

/** GET /api/v1/review/stats (Today hero, "next due" on the empty state). */
export function useReviewStats() {
  return useQuery({
    queryKey: reviewKeys.stats(),
    queryFn: ({ signal }) => apiFetch<ReviewStats>('/api/v1/review/stats', { signal }),
  })
}

export interface SubmitReviewArgs {
  cardId: string
  rating: Rating
  durationMs: number
  /** Generated once per card presentation; reuse it on every retry. */
  idempotencyKey: string
}

/** POST /api/v1/review/{card_id}. Cache invalidation is left to the session (it ends with stats). */
export function useSubmitReview() {
  return useMutation({
    mutationFn: ({ cardId, rating, durationMs, idempotencyKey }: SubmitReviewArgs) =>
      apiFetch<ReviewResult>(`/api/v1/review/${encodeURIComponent(cardId)}`, {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: { rating, duration_ms: Math.max(0, Math.round(durationMs)) },
      }),
  })
}

/** PATCH /api/v1/cards/{id}. */
export function useUpdateCard() {
  return useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: CardPatch }) =>
      apiFetch<ReviewCard>(`/api/v1/cards/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: patch,
      }),
  })
}

/** DELETE /api/v1/cards/{id}. */
export function useDeleteCard() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/api/v1/cards/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: reviewKeys.stats() }),
  })
}
