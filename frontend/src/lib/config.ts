/**
 * Public runtime config, resolved once.
 *
 * Phase 6 adds `amplify_outputs.json` (`custom.apiUrl`) as the primary source in prod; until then
 * the API base URL comes from `VITE_API_BASE_URL`, defaulting to the local API.
 */
const DEFAULT_API_BASE_URL = 'http://localhost:8000'

export function resolveApiBaseUrl(raw: string | undefined): string {
  const value = raw?.trim() || DEFAULT_API_BASE_URL
  return value.replace(/\/+$/, '')
}

export const config = {
  apiBaseUrl: resolveApiBaseUrl(import.meta.env.VITE_API_BASE_URL),
} as const

/** Google sign-in needs Google Cloud console setup, so it is off unless explicitly enabled (D5). */
export function isGoogleEnabled(): boolean {
  return import.meta.env.VITE_ENABLE_GOOGLE === 'true'
}
