import type { AuthChangeEvent, Session } from '@supabase/supabase-js'
import { vi } from 'vitest'

type Listener = (event: AuthChangeEvent, session: Session | null) => void

export function makeSession(
  overrides: { accessToken?: string; email?: string; userId?: string } = {},
): Session {
  const { accessToken = 'token-1', email = 'ada@example.com', userId = 'user-a' } = overrides
  return {
    access_token: accessToken,
    refresh_token: 'refresh-1',
    token_type: 'bearer',
    expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: {
      id: userId,
      email,
      aud: 'authenticated',
      app_metadata: {},
      user_metadata: {},
      created_at: '2026-11-01T00:00:00Z',
    },
  }
}

const listeners = new Set<Listener>()
let currentSession: Session | null = null

export function setSession(session: Session | null, event: AuthChangeEvent = 'SIGNED_IN') {
  currentSession = session
  for (const listener of listeners) listener(session ? event : 'SIGNED_OUT', session)
}

/** In-memory stand-in for `supabase.auth`; `resetFakeAuth()` runs before every test. */
export const fakeAuth = {
  getSession: vi.fn(),
  onAuthStateChange: vi.fn(),
  signInWithPassword: vi.fn(),
  signInWithOtp: vi.fn(),
  signInWithOAuth: vi.fn(),
  signOut: vi.fn(),
  refreshSession: vi.fn(),
  exchangeCodeForSession: vi.fn(),
  verifyOtp: vi.fn(),
}

/** Sets the stored session a fresh page load would restore, without touching mock overrides. */
export function primeSession(session: Session | null) {
  listeners.clear()
  currentSession = session
}

export function resetFakeAuth(session: Session | null = null) {
  primeSession(session)
  fakeAuth.getSession.mockReset().mockImplementation(async () => ({
    data: { session: currentSession },
    error: null,
  }))
  fakeAuth.onAuthStateChange.mockReset().mockImplementation((listener: Listener) => {
    listeners.add(listener)
    return { data: { subscription: { unsubscribe: () => listeners.delete(listener) } } }
  })
  fakeAuth.signInWithPassword.mockReset().mockImplementation(async () => {
    const next = makeSession()
    setSession(next)
    return { data: { session: next, user: next.user }, error: null }
  })
  fakeAuth.signInWithOtp
    .mockReset()
    .mockResolvedValue({ data: { user: null, session: null }, error: null })
  fakeAuth.signInWithOAuth
    .mockReset()
    .mockResolvedValue({ data: { provider: 'google', url: '' }, error: null })
  fakeAuth.signOut.mockReset().mockImplementation(async () => {
    setSession(null)
    return { error: null }
  })
  const signInViaRedirect = async () => {
    const next = makeSession()
    setSession(next)
    return { data: { session: next, user: next.user }, error: null }
  }
  fakeAuth.exchangeCodeForSession.mockReset().mockImplementation(signInViaRedirect)
  fakeAuth.verifyOtp.mockReset().mockImplementation(signInViaRedirect)
  fakeAuth.refreshSession
    .mockReset()
    .mockResolvedValue({ data: { session: null, user: null }, error: { message: 'no' } })
}

export const supabaseModuleMock = {
  supabase: { auth: fakeAuth },
  isSupabaseConfigured: true,
  AUTH_STORAGE_KEY: 'trail-auth',
}
