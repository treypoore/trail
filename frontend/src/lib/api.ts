import { config } from '@/lib/config'
import { supabase } from '@/lib/supabase'

/** Error envelope returned by the API: `{"error": {"code": "...", "message": "..."}}`. */
export interface ApiErrorBody {
  error: { code: string; message: string }
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

function isErrorEnvelope(value: unknown): value is ApiErrorBody {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false
  const err = (value as { error: unknown }).error
  return (
    typeof err === 'object' &&
    err !== null &&
    typeof (err as { code?: unknown }).code === 'string' &&
    typeof (err as { message?: unknown }).message === 'string'
  )
}

export interface ApiRequestInit extends Omit<RequestInit, 'body'> {
  body?: unknown
  /** Attach the Supabase bearer token (default true). Only `/healthz` opts out. */
  auth?: boolean
}

async function currentAccessToken(): Promise<string | null> {
  const { data } = await supabase.auth.getSession()
  return data.session?.access_token ?? null
}

// Concurrent 401s share one refresh instead of racing the refresh token.
let refreshInFlight: Promise<string | null> | null = null

function refreshAccessToken(): Promise<string | null> {
  refreshInFlight ??= supabase.auth
    .refreshSession()
    .then(({ data, error }) => (error ? null : (data.session?.access_token ?? null)))
    .catch(() => null)
    .finally(() => {
      refreshInFlight = null
    })
  return refreshInFlight
}

async function parseBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  const payload = await parseBody(response)
  if (isErrorEnvelope(payload)) {
    return new ApiError(response.status, payload.error.code, payload.error.message)
  }
  return new ApiError(response.status, 'http_error', `Request failed (${response.status}).`)
}

/**
 * Sends a request with the bearer token. On a 401 it refreshes the session once and retries; if
 * the retry is still 401, it signs out locally. `AuthProvider` hears the SIGNED_OUT event and
 * `RequireAuth` sends the user to `/login` (ARCHITECTURE §8).
 * Network failures surface as `ApiError(0, 'network_error', ...)` so views can show a retry.
 */
async function send(path: string, init: ApiRequestInit): Promise<Response> {
  const { body, headers, auth = true, ...rest } = init

  const attempt = async (token: string | null): Promise<Response> => {
    const requestHeaders = new Headers(headers)
    if (!requestHeaders.has('Accept')) requestHeaders.set('Accept', 'application/json')
    if (body !== undefined) requestHeaders.set('Content-Type', 'application/json')
    if (token) requestHeaders.set('Authorization', `Bearer ${token}`)
    try {
      return await fetch(`${config.apiBaseUrl}${path}`, {
        ...rest,
        headers: requestHeaders,
        body: body === undefined ? undefined : JSON.stringify(body),
      })
    } catch {
      throw new ApiError(0, 'network_error', 'Could not reach the Trail API.')
    }
  }

  if (!auth) return attempt(null)

  const response = await attempt(await currentAccessToken())
  if (response.status !== 401) return response

  const refreshed = await refreshAccessToken()
  const retried = refreshed ? await attempt(refreshed) : response
  if (retried.status === 401) {
    await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined)
  }
  return retried
}

/** JSON request. Returns `undefined` for 204. */
export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  const response = await send(path, init)
  if (!response.ok) throw await toApiError(response)
  if (response.status === 204) return undefined as T
  return (await parseBody(response)) as T
}

/** Binary/file download (e.g. the account export), with the same auth and refresh rules. */
export async function apiFetchBlob(path: string, init: ApiRequestInit = {}): Promise<Blob> {
  const response = await send(path, init)
  if (!response.ok) throw await toApiError(response)
  return response.blob()
}
