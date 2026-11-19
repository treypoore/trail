import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'

import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/features/auth/auth-context'

export interface LoginRedirectState {
  from?: string
}

/** Gate for every route except `/login`. Remembers where the user was going. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <div className="grid min-h-dvh place-items-center bg-background px-6" aria-busy="true">
        <div className="flex w-full max-w-xs flex-col items-center gap-3">
          <Skeleton className="size-10 rounded-lg" />
          <Skeleton className="h-4 w-40" />
          <span className="sr-only" role="status">
            Loading your session…
          </span>
        </div>
      </div>
    )
  }

  if (status === 'unauthenticated') {
    // The hash is dropped on purpose: it can hold magic-link tokens.
    const from = `${location.pathname}${location.search}`
    const state: LoginRedirectState = { from }
    return <Navigate to="/login" replace state={state} />
  }

  return children
}
