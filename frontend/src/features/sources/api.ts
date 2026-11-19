import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from '@tanstack/react-query'
import { useRef } from 'react'

import type { components } from '@/api/schema'
import { apiFetch } from '@/lib/api'

import { pollInterval } from './status'

/** API shapes, generated from the FastAPI OpenAPI schema (`npm run gen:api`). */
export type SourceKind = components['schemas']['SourceKind']
export type SourceStatus = components['schemas']['SourceStatus']
export type SourceOut = components['schemas']['SourceOut']
export type SourceDetail = components['schemas']['SourceDetail']
export type SourceCreate = components['schemas']['SourceCreate']
export type SourceCreateResponse = components['schemas']['CreateSourceResponse']
export type SourceList = components['schemas']['SourceList']
export type SourceUpdate = components['schemas']['SourcePatch']

export interface SourceFilters {
  status?: SourceStatus
  q?: string
  limit?: number
}

export const sourceKeys = {
  all: ['sources'] as const,
  lists: () => [...sourceKeys.all, 'list'] as const,
  list: (filters: SourceFilters) => [...sourceKeys.lists(), filters] as const,
  infinite: (filters: SourceFilters) => [...sourceKeys.lists(), 'infinite', filters] as const,
  details: () => [...sourceKeys.all, 'detail'] as const,
  detail: (id: string) => [...sourceKeys.details(), id] as const,
}

function listPath(filters: SourceFilters, cursor?: string | null): string {
  const params = new URLSearchParams()
  if (filters.status) params.set('status', filters.status)
  if (filters.q?.trim()) params.set('q', filters.q.trim())
  if (filters.limit) params.set('limit', String(filters.limit))
  if (cursor) params.set('cursor', cursor)
  const qs = params.toString()
  return `/api/v1/sources${qs ? `?${qs}` : ''}`
}

/**
 * A `refetchInterval` callback implementing ARCHITECTURE §7: 2 s while any source is in progress,
 * 5 s after 60 s of continuous polling, off once everything is terminal. The clock resets when
 * polling stops, so a source that resumes (retry, pasted transcript) polls fast again.
 */
function usePollingInterval<TData>(statusesOf: (data: TData | undefined) => SourceStatus[]) {
  const since = useRef<number | null>(null)
  return (query: { state: { status: string; data: TData | undefined } }): number | false => {
    if (query.state.status === 'error') {
      since.current = null
      return false
    }
    const now = Date.now()
    const interval = pollInterval(
      statusesOf(query.state.data),
      since.current ? now - since.current : 0,
    )
    if (interval === false) since.current = null
    else since.current ??= now
    return interval
  }
}

/** GET /api/v1/sources (one page). Used for Today's recent list. */
export function useSources(filters: SourceFilters = {}) {
  const refetchInterval = usePollingInterval<SourceList>((d) => d?.items.map((s) => s.status) ?? [])
  return useQuery({
    queryKey: sourceKeys.list(filters),
    queryFn: ({ signal }) => apiFetch<SourceList>(listPath(filters), { signal }),
    refetchInterval,
  })
}

/** GET /api/v1/sources with cursor pagination. Used for the Library. */
export function useSourcesInfinite(filters: SourceFilters = {}) {
  const refetchInterval = usePollingInterval<InfiniteData<SourceList, string | null>>(
    (d) => d?.pages.flatMap((p) => p.items.map((s) => s.status)) ?? [],
  )
  return useInfiniteQuery({
    queryKey: sourceKeys.infinite(filters),
    queryFn: ({ signal, pageParam }) =>
      apiFetch<SourceList>(listPath(filters, pageParam), { signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
    refetchInterval,
  })
}

/** GET /api/v1/sources/{id} */
export function useSource(id: string) {
  const refetchInterval = usePollingInterval<SourceDetail>((d) => (d ? [d.status] : []))
  return useQuery({
    queryKey: sourceKeys.detail(id),
    queryFn: ({ signal }) =>
      apiFetch<SourceDetail>(`/api/v1/sources/${encodeURIComponent(id)}`, { signal }),
    refetchInterval,
  })
}

/** POST /api/v1/sources → 202 `{source, job_id}` or 200 `{source, duplicate: true}`. */
export function useCreateSource() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: SourceCreate) =>
      apiFetch<SourceCreateResponse>('/api/v1/sources', { method: 'POST', body }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: sourceKeys.lists() }),
  })
}

function invalidateSource(queryClient: ReturnType<typeof useQueryClient>, id: string) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: sourceKeys.detail(id) }),
    queryClient.invalidateQueries({ queryKey: sourceKeys.lists() }),
  ])
}

/** PATCH /api/v1/sources/{id}: `{title}`, or `{text}` while `needs_input`. */
export function useUpdateSource(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (patch: SourceUpdate) =>
      apiFetch<SourceOut>(`/api/v1/sources/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: patch,
      }),
    onSuccess: () => invalidateSource(queryClient, id),
  })
}

/** POST /api/v1/sources/{id}/retry (only from `failed`). */
export function useRetrySource(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      apiFetch<unknown>(`/api/v1/sources/${encodeURIComponent(id)}/retry`, { method: 'POST' }),
    onSuccess: () => invalidateSource(queryClient, id),
  })
}

/** DELETE /api/v1/sources/{id} → 204. */
export function useDeleteSource(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      apiFetch<void>(`/api/v1/sources/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    // The caller navigates away, then drops the detail cache (removing it while the detail
    // page is still mounted would trigger a refetch that 404s).
    onSuccess: () => queryClient.invalidateQueries({ queryKey: sourceKeys.lists() }),
  })
}

export type ChunkOut = components['schemas']['ChunkOut']

/** GET /api/v1/sources/{source_id}/chunks/{chunk_id} (evidence "Show in source"). */
export function useChunk(sourceId: string, chunkId: string, enabled = true) {
  return useQuery({
    queryKey: [...sourceKeys.all, 'chunk', sourceId, chunkId] as const,
    queryFn: ({ signal }) =>
      apiFetch<ChunkOut>(
        `/api/v1/sources/${encodeURIComponent(sourceId)}/chunks/${encodeURIComponent(chunkId)}`,
        { signal },
      ),
    enabled,
    staleTime: 5 * 60_000,
  })
}
