import { CircleAlert, Loader2, MailCheck, Route } from 'lucide-react'
import { type FormEvent, useId, useState } from 'react'
import { Navigate, useLocation } from 'react-router'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/features/auth/auth-context'
import { magicLinkMessage, oauthMessage, passwordSignInMessage } from '@/features/auth/authErrors'
import { authCallbackUrl, rememberAuthFrom, safeFromPath } from '@/features/auth/authRedirect'
import type { LoginRedirectState } from '@/features/auth/RequireAuth'
import { isGoogleEnabled } from '@/lib/config'
import { isSupabaseConfigured, supabase } from '@/lib/supabase'

type Mode = 'password' | 'magic' | 'sent'

/** Only same-app paths are honored, so `from` can't become an open redirect. */
function safeFrom(state: unknown): string {
  return safeFromPath((state as LoginRedirectState | null)?.from)
}

function FormError({ id, message }: { id: string; message: string | null }) {
  if (!message) return null
  return (
    <div
      id={id}
      role="alert"
      className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2.5 text-sm text-destructive"
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <p>{message}</p>
    </div>
  )
}

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.27-4.74 3.27-8.1z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.1A6.6 6.6 0 0 1 5.5 12c0-.73.13-1.44.34-2.1V7.06H2.18A11 11 0 0 0 1 12c0 1.78.43 3.45 1.18 4.94l3.66-2.84z"
      />
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1A11 11 0 0 0 2.18 7.06l3.66 2.84C6.71 7.31 9.14 5.38 12 5.38z"
      />
    </svg>
  )
}

export function LoginPage() {
  const { status } = useAuth()
  const location = useLocation()
  const [mode, setMode] = useState<Mode>('password')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const errorId = useId()
  const googleEnabled = isGoogleEnabled()

  if (status === 'authenticated') {
    return <Navigate to={safeFrom(location.state)} replace />
  }

  const switchMode = (next: Mode) => {
    setMode(next)
    setError(null)
    setPassword('')
  }

  const onPasswordSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      const { error: authError } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      })
      // On success AuthProvider receives SIGNED_IN and this page redirects.
      if (authError) setError(passwordSignInMessage(authError))
    } catch (e) {
      setError(passwordSignInMessage(e))
    } finally {
      setPending(false)
    }
  }

  const onMagicSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      // The link opens /auth/callback (usually in a new tab), which returns here afterwards.
      rememberAuthFrom(safeFrom(location.state))
      const { error: authError } = await supabase.auth.signInWithOtp({
        email: email.trim(),
        options: { emailRedirectTo: authCallbackUrl(), shouldCreateUser: false },
      })
      const message = authError ? magicLinkMessage(authError) : null
      if (message) setError(message)
      else setMode('sent')
    } catch (e) {
      const message = magicLinkMessage(e)
      if (message) setError(message)
      else setMode('sent')
    } finally {
      setPending(false)
    }
  }

  const onGoogle = async () => {
    setPending(true)
    setError(null)
    try {
      rememberAuthFrom(safeFrom(location.state))
      const { error: authError } = await supabase.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: authCallbackUrl() },
      })
      if (authError) setError(oauthMessage(authError))
    } catch (e) {
      setError(oauthMessage(e))
    } finally {
      setPending(false)
    }
  }

  const disabled = pending || status === 'loading' || !isSupabaseConfigured
  const describedBy = error ? errorId : undefined

  return (
    <div className="flex min-h-dvh flex-col bg-muted/40 px-4 py-10 sm:justify-center">
      <main className="mx-auto w-full max-w-sm">
        <div className="mb-8 flex flex-col items-center text-center">
          <span className="mb-4 grid size-11 place-items-center rounded-xl bg-primary text-primary-foreground">
            <Route className="size-5" aria-hidden="true" />
          </span>
          <h1 className="text-2xl font-semibold tracking-tight">
            {mode === 'sent' ? 'Check your email' : 'Sign in to Trail'}
          </h1>
          {mode !== 'sent' ? (
            <p className="mt-1 text-sm text-muted-foreground">
              Pick up where you left off: today's reviews are waiting.
            </p>
          ) : null}
        </div>

        <div className="rounded-xl border bg-card p-6 shadow-xs">
          {!isSupabaseConfigured ? (
            <div className="mb-4">
              <FormError
                id={`${errorId}-config`}
                message="Sign-in isn't configured for this build. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY."
              />
            </div>
          ) : null}

          {mode === 'sent' ? (
            <div className="flex flex-col items-center gap-4 text-center" role="status">
              <span className="grid size-11 place-items-center rounded-full bg-accent text-accent-foreground">
                <MailCheck className="size-5" aria-hidden="true" />
              </span>
              <p className="text-sm text-muted-foreground">
                If an account exists for{' '}
                <span className="font-medium text-foreground">{email.trim()}</span>, a sign-in link
                is on its way. Open it on this device to continue.
              </p>
              <Button variant="outline" className="w-full" onClick={() => switchMode('password')}>
                Sign in with a password instead
              </Button>
              <Button variant="link" size="sm" onClick={() => switchMode('magic')}>
                Use a different email
              </Button>
            </div>
          ) : (
            <form
              onSubmit={(e) => void (mode === 'password' ? onPasswordSubmit(e) : onMagicSubmit(e))}
              className="grid gap-4"
              aria-label={mode === 'password' ? 'Sign in with password' : 'Email me a sign-in link'}
            >
              <div className="grid gap-2">
                <Label htmlFor="login-email">Email</Label>
                <Input
                  id="login-email"
                  type="email"
                  name="email"
                  autoComplete="email"
                  inputMode="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  aria-describedby={describedBy}
                  aria-invalid={error ? true : undefined}
                  className="h-11"
                />
              </div>

              {mode === 'password' ? (
                <div className="grid gap-2">
                  <Label htmlFor="login-password">Password</Label>
                  <Input
                    id="login-password"
                    type="password"
                    name="password"
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    aria-describedby={describedBy}
                    aria-invalid={error ? true : undefined}
                    className="h-11"
                  />
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  We'll email you a one-time link. It only works for existing accounts.
                </p>
              )}

              <FormError id={errorId} message={error} />

              <Button type="submit" size="lg" className="h-11 w-full" disabled={disabled}>
                {pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
                {mode === 'password'
                  ? pending
                    ? 'Signing in…'
                    : 'Sign in'
                  : pending
                    ? 'Sending link…'
                    : 'Email me a link'}
              </Button>

              <Button
                type="button"
                variant="link"
                className="justify-self-center"
                onClick={() => switchMode(mode === 'password' ? 'magic' : 'password')}
              >
                {mode === 'password' ? 'Email me a link instead' : 'Use my password instead'}
              </Button>
            </form>
          )}

          {googleEnabled && mode !== 'sent' ? (
            <>
              <div className="my-5 flex items-center gap-3 text-xs text-muted-foreground">
                <span className="h-px flex-1 bg-border" />
                or
                <span className="h-px flex-1 bg-border" />
              </div>
              <Button
                type="button"
                variant="outline"
                className="h-11 w-full"
                onClick={() => void onGoogle()}
                disabled={disabled}
              >
                <GoogleIcon />
                Continue with Google
              </Button>
            </>
          ) : null}
        </div>

        <p className="mt-6 text-center text-xs text-muted-foreground">
          Trail accounts are invite-only for now. Ask the person who shared Trail with you for an
          account.
        </p>
      </main>
    </div>
  )
}
