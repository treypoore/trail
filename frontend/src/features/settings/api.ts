import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { components } from '@/api/schema'
import { apiFetch, apiFetchBlob } from '@/lib/api'

/** API shapes, generated from the FastAPI OpenAPI schema (`npm run gen:api`). */
export type MeOut = components['schemas']['MeResponse']
export type MeUpdate = components['schemas']['MeUpdate']
export type DeleteMeIn = components['schemas']['DeleteAccountRequest']

export const meKeys = {
  all: ['me'] as const,
}

/** GET /api/v1/me (JIT-provisions the user row on first call). */
export function useMe() {
  return useQuery({
    queryKey: meKeys.all,
    queryFn: ({ signal }) => apiFetch<MeOut>('/api/v1/me', { signal }),
  })
}

/** PATCH /api/v1/me */
export function useUpdateMe() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (patch: MeUpdate) =>
      apiFetch<MeOut>('/api/v1/me', { method: 'PATCH', body: patch }),
    onSuccess: (me) => queryClient.setQueryData(meKeys.all, me),
  })
}

/** DELETE /api/v1/me with the typed confirmation body. Returns 204. */
export function useDeleteAccount() {
  return useMutation({
    mutationFn: () => {
      const body: DeleteMeIn = { confirm: 'DELETE' }
      return apiFetch<void>('/api/v1/me', { method: 'DELETE', body })
    },
  })
}

/**
 * GET /api/v1/me/export. The token travels in a header, so a plain link can't download it;
 * fetch it as a Blob and hand it to the browser as a file.
 */
export function useExportData() {
  return useMutation({
    mutationFn: async () => {
      const blob = await apiFetchBlob('/api/v1/me/export', {
        headers: { Accept: 'application/json' },
      })
      const date = new Date().toISOString().slice(0, 10)
      downloadBlob(blob, `trail-export-${date}.json`)
    },
  })
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  // Give the browser a tick to start the download before releasing the object URL.
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
