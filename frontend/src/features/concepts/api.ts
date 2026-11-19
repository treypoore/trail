import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'

import { sourceKeys } from '@/features/sources/api'
import { apiFetch, ApiError } from '@/lib/api'

import type { components } from '@/api/schema'

/** API shapes, generated from the FastAPI OpenAPI schema (`npm run gen:api`). */
export type ConceptSummary = components['schemas']['ConceptSummary']
export type ConceptDetail = components['schemas']['ConceptDetail']
export type ConceptList = components['schemas']['ConceptList']
export type ConceptPatch = components['schemas']['ConceptPatch']
export type ConceptMention = components['schemas']['MentionOut']
export type Mastery = ConceptSummary['mastery']

export interface ConceptFilters {
  source_id?: string
  q?: string
  sort?: 'importance' | 'mastery' | 'recent'
  limit?: number
}

export const conceptKeys = {
  all: ['concepts'] as const,
  lists: () => [...conceptKeys.all, 'list'] as const,
  list: (filters: ConceptFilters) => [...conceptKeys.lists(), filters] as const,
  infinite: (filters: ConceptFilters) => [...conceptKeys.lists(), 'infinite', filters] as const,
  details: () => [...conceptKeys.all, 'detail'] as const,
  detail: (id: string) => [...conceptKeys.details(), id] as const,
}

function listPath(filters: ConceptFilters, cursor?: string | null): string {
  const params = new URLSearchParams()
  if (filters.source_id) params.set('source_id', filters.source_id)
  if (filters.q?.trim()) params.set('q', filters.q.trim())
  if (filters.sort) params.set('sort', filters.sort)
  if (filters.limit) params.set('limit', String(filters.limit))
  if (cursor) params.set('cursor', cursor)
  const qs = params.toString()
  return `/api/v1/concepts${qs ? `?${qs}` : ''}`
}

/** GET /api/v1/concepts (one page). */
export function useConcepts(filters: ConceptFilters = {}, enabled = true) {
  return useQuery({
    queryKey: conceptKeys.list(filters),
    queryFn: ({ signal }) => apiFetch<ConceptList>(listPath(filters), { signal }),
    enabled,
    placeholderData: keepPreviousData,
  })
}

/** GET /api/v1/concepts with cursor pagination (the /concepts page). */
export function useConceptsInfinite(filters: ConceptFilters = {}) {
  return useInfiniteQuery({
    queryKey: conceptKeys.infinite(filters),
    queryFn: ({ signal, pageParam }) =>
      apiFetch<ConceptList>(listPath(filters, pageParam), { signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
  })
}

/** GET /api/v1/concepts/{id} */
export function useConcept(id: string) {
  return useQuery({
    queryKey: conceptKeys.detail(id),
    queryFn: ({ signal }) =>
      apiFetch<ConceptDetail>(`/api/v1/concepts/${encodeURIComponent(id)}`, { signal }),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 1,
  })
}

function useInvalidateConcepts() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: conceptKeys.all }),
      // Concept counts live on source rows and details.
      queryClient.invalidateQueries({ queryKey: sourceKeys.all }),
    ])
}

/**
 * After merge/delete the old concept's detail would 404 on refetch while the drawer is still
 * mounted, so detail queries are only marked stale; lists and source counts refetch.
 */
function useInvalidateAfterRemoval() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: conceptKeys.lists() }),
      queryClient.invalidateQueries({ queryKey: conceptKeys.details(), refetchType: 'none' }),
      queryClient.invalidateQueries({ queryKey: sourceKeys.all }),
    ])
}

/** PATCH /api/v1/concepts/{id}: 409 when the name clashes with another concept. */
export function useUpdateConcept(id: string) {
  const invalidate = useInvalidateConcepts()
  return useMutation({
    mutationFn: (patch: ConceptPatch) =>
      apiFetch<ConceptDetail>(`/api/v1/concepts/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: patch,
      }),
    onSuccess: invalidate,
  })
}

/** POST /api/v1/concepts/{id}/merge: folds this concept into `into_id`. */
export function useMergeConcept(id: string) {
  const invalidate = useInvalidateAfterRemoval()
  return useMutation({
    mutationFn: (intoId: string) =>
      apiFetch<unknown>(`/api/v1/concepts/${encodeURIComponent(id)}/merge`, {
        method: 'POST',
        body: { into_id: intoId },
      }),
    onSuccess: invalidate,
  })
}

/** DELETE /api/v1/concepts/{id} → 204. */
export function useDeleteConcept(id: string) {
  const invalidate = useInvalidateAfterRemoval()
  return useMutation({
    mutationFn: () =>
      apiFetch<void>(`/api/v1/concepts/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    onSuccess: invalidate,
  })
}

/** Friendly copy for a failed concept request (never the raw server message). */
export function conceptErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'You already have a concept with that name.'
    if (error.status === 404) return 'That concept no longer exists.'
    if (error.code === 'network_error') {
      return "Couldn't reach Trail. Check your connection and try again."
    }
  }
  return fallback
}
