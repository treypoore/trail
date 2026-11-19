import { useQuery } from '@tanstack/react-query'

import type { components } from '@/api/schema'
import { apiFetch } from '@/lib/api'

export type HealthResponse = components['schemas']['HealthResponse']

export const healthKeys = {
  all: ['health'] as const,
}

/** GET /healthz (no auth). */
export function useHealth() {
  return useQuery({
    queryKey: healthKeys.all,
    queryFn: ({ signal }) => apiFetch<HealthResponse>('/healthz', { signal, auth: false }),
  })
}
