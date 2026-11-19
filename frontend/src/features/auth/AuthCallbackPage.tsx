import { CircleAlert, Loader2, Route } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { Button } from '@/components/ui/button'
import { useAuth } from '@/features/auth/auth-context'
import { callbackMessage } from '@/features/auth/authErrors'
import { AUTH_CALLBACK_PATH, takeAuthFrom } from '@/features/auth/authRedirect'
import { supabase } from '@/lib/supabase'

type EmailOtpType = 'magiclink' | 'email' | 'signup' | 'invite' | 'recovery' | 'email_change'
const OTP_TYPES = new Set<string>([
  'magiclink',
  'email',
  'signup',
  'invite',
  'recovery',
  'email_change',
])

interface CallbackParams {
  code: string | null
  tokenHash: string | null
  type: string | null
  error: string | null
  errorCode: string | null
}

function readParams(search: string, hash: string): CallbackParams {
  const q = new URLSearchParams(search)
  const h = new URLSearchParams(hash.replace(/^#/, ''))
  const pick = (key: string) => q.get(key) ?? h.get(key)
  return {
    code: q.get('code'),
    tokenHash: q.get('token_hash'),
    type: q.get('type'),
    error: pick('error_description') ?? pick('error'),
    errorCode: pick('error_code') ?? pick('error'),
  }
}

/**
 * Public route for magic-link and OAuth redirects (outside RequireAuth, so nothing redirects
 * before the session is known). Handles:
 * - implicit flow: `#access_token=...` (supabase-js consumes it during init; `getSession()` waits)
 * - PKCE: `?code=...` → `exchangeCodeForSession`
 * - custom email templates: `?token_hash=...&type=...` → `verifyOtp`
 * - errors: `error` / `error_code` / `error_description` in the query or hash
 */
export function AuthCallbackPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const { status } = useAuth()
  // Capture the URL once: the effect below strips it.
  const [params] = useState(() => readParams(location.search, location.hash))
  const [phase, setPhase] = useState<'working' | 'done' | 'error'>('working')
  const [message, setMessage] = useState<string | null>(null)
  const [destination] = useState(() => takeAuthFrom())
  const started = useRef(false)

  useEffect(() => {
    // Single-use codes: never run twice (StrictMode mounts effects twice in dev).
    if (started.current) return
    started.current = true

    // Strip tokens, codes and errors from the address bar and history. Only after the async work
    // below has started: supabase-js reads `#access_token` during its own (async) init, and
    // getSession() waits for that, so stripping earlier could race it.
    const strip = () => void navigate(AUTH_CALLBACK_PATH, { replace: true })

    const fail = (code: string | null | undefined, msg?: string | null) => {
      strip()
      setMessage(callbackMessage(code, msg))
      setPhase('error')
    }
    const succeed = () => {
      strip()
      setPhase('done')
    }

    const run = async () => {
      if (params.error || params.errorCode) {
        // Let supabase-js finish init (it also sees the error) before touching the URL.
        await supabase.auth.getSession().catch(() => undefined)
        return fail(params.errorCode, params.error)
      }
      try {
        if (params.code) {
          const { data, error } = await supabase.auth.exchangeCodeForSession(params.code)
          if (error || !data.session) return fail(error?.code, error?.message)
          return succeed()
        }
        if (params.tokenHash && params.type && OTP_TYPES.has(params.type)) {
          const { data, error } = await supabase.auth.verifyOtp({
            token_hash: params.tokenHash,
            type: params.type as EmailOtpType,
          })
          if (error || !data.session) return fail(error?.code, error?.message)
          return succeed()
        }
        // Implicit flow: supabase-js parsed the hash during init; getSession() waits for that.
        const { data, error } = await supabase.auth.getSession()
        if (error || !data.session) return fail(error?.code, error?.message)
        succeed()
      } catch (e) {
        fail(null, e instanceof Error ? e.message : null)
      }
    }
    void run()
  }, [navigate, params])

  // Enter the app only once AuthProvider has the session, so RequireAuth never bounces to /login.
  useEffect(() => {
    if (phase === 'done' && status === 'authenticated') {
      void navigate(destination, { replace: true })
    }
  }, [phase, status, destination, navigate])

  return (
    <main className="grid min-h-dvh place-items-center bg-background px-6 py-10">
      <div className="flex w-full max-w-sm flex-col items-center gap-4 text-center">
        <span className="grid size-10 place-items-center rounded-lg bg-primary text-primary-foreground">
          <Route className="size-5" aria-hidden="true" />
        </span>
        {phase === 'error' ? (
          <>
            <h1 className="text-xl font-semibold tracking-tight">We couldn't sign you in</h1>
            <p role="alert" className="flex gap-2 text-left text-sm text-muted-foreground">
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
              {message}
            </p>
            <Button asChild className="h-11 w-full sm:h-10">
              <Link to="/login" replace>
                Back to sign in
              </Link>
            </Button>
          </>
        ) : (
          <>
            <h1 className="text-xl font-semibold tracking-tight">Signing you in…</h1>
            <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" />
              Checking your sign-in link
            </p>
          </>
        )}
      </div>
    </main>
  )
}
