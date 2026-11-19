import { isAuthError, isAuthRetryableFetchError } from '@supabase/supabase-js'

export const MESSAGES = {
  invalidCredentials: "That email and password don't match. Check them and try again.",
  rateLimitedLogin: 'Too many sign-in attempts. Wait a minute, then try again.',
  rateLimitedEmail:
    'Too many sign-in emails were sent recently. Wait a few minutes, or sign in with your password.',
  network: "We couldn't reach the sign-in service. Check your connection and try again.",
  notConfirmed: "This account hasn't been confirmed yet. Ask whoever invited you to confirm it.",
  generic: 'Something went wrong while signing in. Please try again in a moment.',
} as const

const RATE_LIMIT_CODES = new Set([
  'over_email_send_rate_limit',
  'over_request_rate_limit',
  'over_sms_send_rate_limit',
])

/** Codes Supabase returns for an unknown email when sign-up is off. Treated as "sent" (no enumeration). */
const UNKNOWN_ACCOUNT_CODES = new Set(['otp_disabled', 'signup_disabled', 'user_not_found'])

function isNetworkError(error: unknown): boolean {
  if (isAuthRetryableFetchError(error)) return true
  if (error instanceof TypeError) return true
  return isAuthError(error) && error.status === 0
}

function isRateLimited(error: unknown): boolean {
  if (!isAuthError(error)) return false
  return error.status === 429 || (error.code !== undefined && RATE_LIMIT_CODES.has(error.code))
}

/** Friendly copy for password sign-in failures. Never shows raw provider messages. */
export function passwordSignInMessage(error: unknown): string {
  if (isNetworkError(error)) return MESSAGES.network
  if (isRateLimited(error)) return MESSAGES.rateLimitedLogin
  if (isAuthError(error)) {
    if (error.code === 'invalid_credentials' || /invalid login credentials/i.test(error.message)) {
      return MESSAGES.invalidCredentials
    }
    if (error.code === 'email_not_confirmed') return MESSAGES.notConfirmed
  }
  return MESSAGES.generic
}

/**
 * Magic-link failures: `null` means "show the check-your-email state anyway" (an unknown address
 * must look the same as a known one, so accounts can't be enumerated).
 */
export function magicLinkMessage(error: unknown): string | null {
  if (isNetworkError(error)) return MESSAGES.network
  if (isRateLimited(error)) return MESSAGES.rateLimitedEmail
  if (isAuthError(error) && error.code !== undefined && UNKNOWN_ACCOUNT_CODES.has(error.code)) {
    return null
  }
  if (isAuthError(error) && /signups not allowed/i.test(error.message)) return null
  return MESSAGES.generic
}

export function oauthMessage(error: unknown): string {
  if (isNetworkError(error)) return MESSAGES.network
  if (isRateLimited(error)) return MESSAGES.rateLimitedLogin
  return MESSAGES.generic
}

export const CALLBACK_MESSAGES = {
  expired:
    'This sign-in link has expired or was already used. Links work once and expire after an hour. Request a new one, or sign in with your password.',
  otherBrowser:
    'This sign-in link has to be opened in the same browser you requested it from. Request a new link here, or sign in with your password.',
  denied: 'Sign-in was cancelled or not allowed. Try again, or sign in with your password.',
  generic: "That sign-in link didn't work. Request a new one, or sign in with your password.",
} as const

/** Friendly copy for a redirect or exchange error; never the raw provider text. */
export function callbackMessage(code: string | null | undefined, message?: string | null): string {
  const text = `${code ?? ''} ${message ?? ''}`.toLowerCase()
  if (/otp_expired|expired|already been used|invalid or has expired/.test(text)) {
    return CALLBACK_MESSAGES.expired
  }
  if (/code verifier|flow_state|pkce|bad_code_verifier/.test(text)) {
    return CALLBACK_MESSAGES.otherBrowser
  }
  if (/access_denied/.test(text)) return CALLBACK_MESSAGES.denied
  return CALLBACK_MESSAGES.generic
}
