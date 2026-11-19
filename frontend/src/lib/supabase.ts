import { createClient } from '@supabase/supabase-js'

/**
 * Browser Supabase client (auth only; the app never queries tables through it).
 *
 * `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` are public by design: every `app.*` table has
 * RLS enabled with no policies, so the anon key can read nothing (ARCHITECTURE §8).
 */
const url = import.meta.env.VITE_SUPABASE_URL?.trim() ?? ''
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY?.trim() ?? ''

/** False when the public Supabase config is missing; the login page explains this instead of crashing. */
export const isSupabaseConfigured = url !== '' && anonKey !== ''

/**
 * Fixed storage key (instead of the default `sb-<project-ref>-auth-token`) so Playwright can seed a
 * test-mode session in localStorage without knowing the project ref.
 */
export const AUTH_STORAGE_KEY = 'trail-auth'

export const supabase = createClient(
  // createClient throws on an empty URL; a placeholder keeps the module importable when unconfigured.
  isSupabaseConfigured ? url : 'http://supabase.invalid',
  isSupabaseConfigured ? anonKey : 'unconfigured',
  {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      // Picks up `#access_token=...` from magic-link redirects (implicit flow).
      detectSessionInUrl: true,
      flowType: 'implicit',
      storageKey: AUTH_STORAGE_KEY,
    },
  },
)
