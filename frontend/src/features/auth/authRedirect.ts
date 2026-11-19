/**
 * Where auth redirects land, and where the user goes afterwards.
 *
 * Magic links and OAuth return to `/auth/callback` (a public route), which waits for supabase-js
 * to finish URL detection, handles errors and PKCE codes, strips tokens from the URL and only then
 * enters the app. James's Supabase "Redirect URLs" must include `<origin>/auth/callback`.
 */

export const AUTH_CALLBACK_PATH = '/auth/callback'

/** localStorage, not sessionStorage: the emailed link usually opens in a new tab. */
const FROM_KEY = 'trail-auth-from'

export function authCallbackUrl(): string {
  return `${window.location.origin}${AUTH_CALLBACK_PATH}`
}

/** Only same-app paths are honored, so `from` can't become an open redirect. */
export function safeFromPath(from: unknown): string {
  if (typeof from !== 'string' || !from.startsWith('/') || from.startsWith('//')) return '/'
  if (from.includes('\\')) return '/'
  // Path + query only: never carry a hash (it can hold tokens).
  const path = from.split('#')[0] ?? '/'
  if (path === '/login' || path.startsWith('/login?')) return '/'
  if (path === AUTH_CALLBACK_PATH || path.startsWith(`${AUTH_CALLBACK_PATH}?`)) return '/'
  return path
}

/** Remember where to go after the emailed link (or OAuth) brings the user back. */
export function rememberAuthFrom(from: string): void {
  try {
    window.localStorage.setItem(FROM_KEY, safeFromPath(from))
  } catch {
    // Storage can be unavailable (private mode); falling back to `/` is fine.
  }
}

/** Read and clear the remembered destination. */
export function takeAuthFrom(): string {
  try {
    const value = window.localStorage.getItem(FROM_KEY)
    window.localStorage.removeItem(FROM_KEY)
    return safeFromPath(value)
  } catch {
    return '/'
  }
}

const HASH_KEYS = ['access_token', 'refresh_token', 'error', 'error_code', 'error_description']
const QUERY_KEYS = ['code', 'token_hash', 'error', 'error_code', 'error_description']

/** True when a URL carries auth-redirect params (tokens, a PKCE code or an error). */
export function hasAuthParams(search: string, hash: string): boolean {
  const h = new URLSearchParams(hash.replace(/^#/, ''))
  const q = new URLSearchParams(search)
  return HASH_KEYS.some((k) => h.has(k)) || QUERY_KEYS.some((k) => q.has(k))
}
