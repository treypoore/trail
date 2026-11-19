import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useRef, useState } from 'react'

import { AuthContext, type AuthState } from '@/features/auth/auth-context'
import { supabase } from '@/lib/supabase'

/**
 * Holds the Supabase session. `getSession()` resolves the initial state (including a magic-link
 * hash picked up by `detectSessionInUrl`); `onAuthStateChange` keeps it current afterwards.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [state, setState] = useState<AuthState>({ status: 'loading', session: null })
  const userIdRef = useRef<string | null>(null)

  useEffect(() => {
    let active = true

    const apply = (session: AuthState['session']) => {
      if (!active) return
      const nextUserId = session?.user.id ?? null
      // Never let one account see another account's cached data.
      if (userIdRef.current !== null && userIdRef.current !== nextUserId) queryClient.clear()
      userIdRef.current = nextUserId
      setState({ status: session ? 'authenticated' : 'unauthenticated', session })
    }

    // Keep this callback synchronous: awaiting other supabase calls inside it can deadlock.
    const { data } = supabase.auth.onAuthStateChange((_event, session) => apply(session))

    supabase.auth
      .getSession()
      .then(({ data: { session } }) => apply(session))
      .catch(() => apply(null))

    return () => {
      active = false
      data.subscription.unsubscribe()
    }
  }, [queryClient])

  return <AuthContext.Provider value={state}>{children}</AuthContext.Provider>
}
