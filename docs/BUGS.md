# Trail: Known Bugs

Open defects found during the build that weren't fixed in the phase where they appeared. Each one names the phase that owns the investigation. Fixed bugs stay here with a resolution line, for the 5.4 and 6.4 write-ups.

| ID | Status | Found | Owner phase | Summary |
|---|---|---|---|---|
| BUG-001 | Open | 2026-11-19 (G1.3) | 9A | Magic-link sign-in always reports "expired or already used" |

---

## BUG-001: Magic-link sign-in always reports "expired or already used"

- **Severity:** Medium. **Password login is the primary sign-in path (D5) and it is verified working**, both by James manually against dev Supabase (G1.3) and by the Playwright E2E tests. The magic link is a secondary option.
- **Found by:** James, manual gate G1.3, 2026-11-19.
- **Environment:** local dev (`make dev`, http://localhost:5173) against the trail-dev Supabase project, using Supabase's built-in email sender.
- **Symptoms:**
  1. First attempt, before the fix in e816760: the email arrived, but clicking the link ended on a bare `http://localhost:5173/login` with no `code=` or `error=` and no session.
  2. After e816760 (public `/auth/callback` route, `emailRedirectTo` set to it, and the redirect URL added in Supabase): the callback page now catches the failure and shows **"expired or already used"**. This happens even when the link is clicked within about a minute of the email arriving.
- **What is known:**
  - The callback page reads Supabase's `error_code` (`otp_expired` or similar) from the redirect, so Supabase rejected the token before the app ever saw it.
  - The client uses `flowType: 'implicit'` (`frontend/src/lib/supabase.ts`).
  - The Playwright test (with mocked GoTrue) of the success path through `/auth/callback#access_token=…` passes, so the app's token handling works when Supabase returns a valid session.
- **Hypotheses to check in Phase 9A (from James):**
  1. **React StrictMode runs the code exchange twice in dev.** A one-time code consumed twice fails the second time. `AuthCallbackPage` already guards `exchangeCodeForSession` with a ref, but verify the guard holds, and also check `verifyOtp` and the supabase-js init path. The guard must make the exchange run exactly once.
  2. **An email link scanner consumes the one-time link first.** A safe-links or anti-phishing scanner in the mail provider (for example a school Microsoft 365 tenant) can GET the link before the human clicks it. That would explain "expired" within a minute. Consider switching to **Supabase's email OTP code** (the user types a 6-digit code: `signInWithOtp`, then `verifyOtp({ type: 'email' })`), which scanners cannot consume. This needs the email template to include `{{ .Token }}`.
  3. **The PKCE code verifier is missing when the link opens in a different browser or tab.** If the project or link uses PKCE (`?code=`), the verifier lives in the original tab's storage. Opening the link in another browser, or in a mail app's in-app browser, fails the exchange. The callback page has a distinct "open it in the same browser" message for this case; confirm which message actually appears.
- **Investigation steps for 9A:** capture the full callback URL, with the token redacted, and the exact `error_code`. Check Supabase Auth logs (Dashboard → Logs → Auth) to see whether the `/verify` request came from a non-browser user agent or IP, which would mean a scanner. Then test with a non-school inbox.
- **Workaround:** use password sign-in. Graders and testers get dashboard-created, auto-confirmed accounts with passwords (D5).
