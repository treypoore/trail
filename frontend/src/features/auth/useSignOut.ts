import { useCallback } from 'react'
import { useNavigate } from 'react-router'

import { supabase } from '@/lib/supabase'

/** Signs out everywhere if possible, always clears the local session, then goes to `/login`. */
export function useSignOut() {
  const navigate = useNavigate()
  return useCallback(async () => {
    const { error } = await supabase.auth.signOut().catch((e: unknown) => ({ error: e }))
    // A network failure leaves the local session in place; drop it locally so logout always works.
    if (error) await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined)
    await navigate('/login', { replace: true })
  }, [navigate])
}
