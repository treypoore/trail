import { type Page, type Route } from '@playwright/test'

import { ACCESS_TOKEN_ENV, E2E_USER } from './env'

/** localStorage key the Supabase client uses (frontend/src/lib/supabase.ts). */
export const AUTH_STORAGE_KEY = 'trail-auth'

export function accessToken(): string {
  const token = process.env[ACCESS_TOKEN_ENV]
  if (!token) throw new Error(`${ACCESS_TOKEN_ENV} is not set; is e2e/global-setup.ts configured?`)
  return token
}

/** A Supabase user object as GoTrue returns it. */
export function supabaseUser() {
  return {
    id: E2E_USER.id,
    aud: 'authenticated',
    role: 'authenticated',
    email: E2E_USER.email,
    email_confirmed_at: '2026-01-01T00:00:00Z',
    app_metadata: { provider: 'email', providers: ['email'] },
    user_metadata: {},
    identities: [],
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  }
}

/** A GoTrue session (token endpoint response, also the shape supabase-js persists). */
export function supabaseSession(token = accessToken()) {
  const expiresIn = 3600
  return {
    access_token: token,
    token_type: 'bearer',
    expires_in: expiresIn,
    expires_at: Math.floor(Date.now() / 1000) + expiresIn,
    refresh_token: 'e2e-refresh-token',
    user: supabaseUser(),
  }
}

/** Seeds a signed-in session before any page script runs (for specs that start logged in). */
export async function seedSession(page: Page): Promise<void> {
  await page.addInitScript(
    ([key, value]) => {
      try {
        // Only on the tab's first app load: a spec that signs out must stay signed out after
        // navigating or reloading.
        if (window.sessionStorage.getItem('e2e-seeded')) return
        window.sessionStorage.setItem('e2e-seeded', '1')
        window.localStorage.setItem(key, value)
      } catch {
        // about:blank and other opaque origins have no storage; nothing to seed there.
      }
    },
    [AUTH_STORAGE_KEY, JSON.stringify(supabaseSession())] as const,
  )
}

/** The fake GoTrue is cross-origin to the app, so its responses need CORS headers. */
const CORS_HEADERS = {
  'access-control-allow-origin': '*',
  'access-control-allow-headers': '*',
  'access-control-allow-methods': 'GET, POST, PUT, DELETE, OPTIONS',
  // Real GoTrue sends this; supabase-js uses it to decide how to read error codes.
  'x-supabase-api-version': '2024-01-01',
}

async function json(route: Route, status: number, body: unknown) {
  if (route.request().method() === 'OPTIONS') {
    return route.fulfill({ status: 204, headers: CORS_HEADERS })
  }
  return route.fulfill({
    status,
    headers: CORS_HEADERS,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
}

/** Matches a GoTrue endpoint by path (query strings are checked by the caller if needed). */
export const authPath = (suffix: string) => (url: URL) => url.pathname === `/auth/v1/${suffix}`

/**
 * Fake GoTrue for the endpoints the app calls. Password sign-in succeeds only for `password`.
 * Returns the list of auth calls seen, for assertions.
 */
export async function routeSupabaseAuth(
  page: Page,
  { password = 'correct-horse-battery' }: { password?: string } = {},
) {
  const calls: string[] = []
  await page.route(authPath('token'), async (route) => {
    if (route.request().method() === 'OPTIONS') return json(route, 204, null)
    const url = new URL(route.request().url())
    calls.push(`token:${url.searchParams.get('grant_type')}`)
    if (url.searchParams.get('grant_type') !== 'password') {
      return json(route, 400, { code: 'unsupported_grant_type', msg: 'unsupported in e2e' })
    }
    const body = route.request().postDataJSON() as { email?: string; password?: string }
    if (body.email === E2E_USER.email && body.password === password) {
      return json(route, 200, supabaseSession())
    }
    // GoTrue's real error shape for a wrong password.
    return json(route, 400, {
      code: 400,
      error_code: 'invalid_credentials',
      msg: 'Invalid login credentials',
    })
  })
  await page.route(authPath('otp'), async (route) => {
    if (route.request().method() === 'OPTIONS') return json(route, 204, null)
    calls.push('otp')
    return json(route, 200, {})
  })
  await page.route(authPath('user'), async (route) => {
    if (route.request().method() === 'OPTIONS') return json(route, 204, null)
    calls.push('user')
    const auth = route.request().headers()['authorization'] ?? ''
    if (auth !== `Bearer ${accessToken()}`) return json(route, 401, { code: 'bad_jwt', msg: 'bad' })
    return json(route, 200, supabaseUser())
  })
  await page.route(authPath('logout'), async (route) => {
    if (route.request().method() === 'OPTIONS') return json(route, 204, null)
    calls.push('logout')
    return route.fulfill({ status: 204, headers: CORS_HEADERS })
  })
  return calls
}
