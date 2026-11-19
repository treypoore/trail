import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { components } from '@/api/schema'
import { apiFetch, ApiError } from '@/lib/api'

/** API shapes, generated from the FastAPI OpenAPI schema (`npm run gen:api`). */
export type ThreadOut = components['schemas']['ThreadOut']
export type ThreadDetail = components['schemas']['ThreadDetail']
export type ThreadList = components['schemas']['ThreadList']
export type MessageOut = components['schemas']['MessageOut']
export type Segment = components['schemas']['SegmentOut']
export type Citation = components['schemas']['CitationOut']
export type TutorScope = ThreadOut['scope']

export const tutorKeys = {
  all: ['tutor'] as const,
  lists: () => [...tutorKeys.all, 'list'] as const,
  detail: (id: string) => [...tutorKeys.all, 'thread', id] as const,
}

export const MAX_QUESTION_CHARS = 1000

/** GET /api/v1/tutor/threads */
export function useThreads() {
  return useQuery({
    queryKey: tutorKeys.lists(),
    queryFn: ({ signal }) => apiFetch<ThreadList>('/api/v1/tutor/threads', { signal }),
    select: (data) => data.items,
  })
}

/** GET /api/v1/tutor/threads/{id} */
export function useThread(id: string) {
  return useQuery({
    queryKey: tutorKeys.detail(id),
    queryFn: ({ signal }) =>
      apiFetch<ThreadDetail>(`/api/v1/tutor/threads/${encodeURIComponent(id)}`, { signal }),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 1,
  })
}

/** POST /api/v1/tutor/threads */
export function useCreateThread() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (scope: TutorScope) =>
      apiFetch<ThreadOut>('/api/v1/tutor/threads', { method: 'POST', body: { scope } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: tutorKeys.lists() }),
  })
}

/**
 * POST /api/v1/tutor/threads/{id}/messages (synchronous, up to ~20 s). The question shows at once
 * as an optimistic message; on failure the cache is rolled back and the caller shows the error.
 */
export function useAsk(threadId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (question: string) =>
      apiFetch<MessageOut>(`/api/v1/tutor/threads/${encodeURIComponent(threadId)}/messages`, {
        method: 'POST',
        body: { question },
      }),
    onMutate: async (question) => {
      const key = tutorKeys.detail(threadId)
      await queryClient.cancelQueries({ queryKey: key })
      const previous = queryClient.getQueryData<ThreadDetail>(key)
      if (previous) {
        const optimistic: MessageOut = {
          id: `optimistic-${Date.now()}`,
          role: 'user',
          content: question,
          segments: null,
          grounded: null,
          partial: false,
          created_at: new Date().toISOString(),
        }
        queryClient.setQueryData<ThreadDetail>(key, {
          ...previous,
          messages: [...previous.messages, optimistic],
        })
      }
      return { previous }
    },
    onError: (_error, _question, context) => {
      if (context?.previous) {
        queryClient.setQueryData(tutorKeys.detail(threadId), context.previous)
      }
    },
    onSettled: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: tutorKeys.detail(threadId) }),
        queryClient.invalidateQueries({ queryKey: tutorKeys.lists() }),
      ])
    },
  })
}
