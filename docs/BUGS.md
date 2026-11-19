# Trail: Bug Log

Every defect found during the build week (2026-11-18 → 2026-11-19), in phase order, with its fix and how the fix was confirmed. Sources: `docs/BUILD_LOG.md`, `docs/PROGRESS.md`, git history and the Phase 9A pass. Fixed bugs stay listed for the 5.4 and 6.4 write-ups.

**Severity:** Critical = deploy or data-loss blocker · High = security, isolation or a core flow broken · Medium = a feature degraded or a user-visible error · Low = cosmetic, test-only or tooling.

**Totals:** 38 logged · **29 fixed** · **9 open** (0 Critical, 0 High, 3 Medium, 6 Low).

## Summary

| ID | Status | Sev | Phase | Summary | Fix / plan |
|---|---|---|---|---|---|
| BUG-001 | **Open** | Medium | 1 | Magic-link sign-in always reports "expired or already used" | Plan below; password login is the primary path |
| BUG-002 | Fixed | Medium | 0 | 500 responses had no CORS headers, so the browser showed a CORS error instead of the error envelope | `91db2c4` |
| BUG-003 | Fixed | Low | 0 | `import trail` failed under `uv run` (macOS hid the editable `.pth`; Python 3.12.10+ skips hidden `.pth` files) | `7f2da05` |
| BUG-004 | Fixed | Low | 0 | `tsc --noEmit` checked nothing with project references | switched to `tsc -b` (Phase 0) |
| BUG-005 | Fixed | High | 1 | Two-user isolation meta-test was vacuous (walked `app.routes`, found no API routes) | `0111d4f` (routes from `app.openapi()`) |
| BUG-006 | Fixed | Medium | 1 | `DELETE /me` with no admin key deleted data, then returned 502 | `9a2e605` (key checked first; 503) |
| BUG-007 | Fixed | High | 1 | A deleted user's still-valid token re-created their row through JIT provisioning | `9a2e605` (`app.deleted_users` tombstone) |
| BUG-008 | Fixed | High | 1 | Anonymous Supabase tokens (and empty-email tokens) were accepted | `9a2e605` |
| BUG-009 | Fixed | Medium | 1 | JWKS stale-key refresh race returned 503 on concurrent cold starts | `9a2e605` |
| BUG-010 | Fixed | Medium | 1 | Delete dialog said "not deleted" after a partial delete (502) | `4ceeb4d` |
| BUG-011 | Fixed | Medium | 2 | Article fetch got 403 (Wikipedia) with a bare `TrailBot/1.0` User-Agent | `37b0e20` (`FETCH_BOT_URL` contact UA) |
| BUG-012 | Fixed | Medium | 2 | axe `scrollable-region-focusable` on the source text preview at 390 px | `4944d0b` |
| BUG-013 | Fixed | Medium | 2→3 | URLs with credentials (`http://user:pw@host/`) were blocked at fetch but stored in `sources.url` | `ddda746` (422 at the API) |
| BUG-014 | Fixed | Medium | 3 | Concept recall (E6) 60–67% with `concept_extract/v1` | `7de44fb` (v2 prompt; 90/86/100%) |
| BUG-015 | Fixed | Low | 3 | Two concept-name normalizers disagreed | Phase 3 (one shared `normalize_concept_name` + parity test) |
| BUG-016 | Fixed | High | 3 | Forced tool calls return 400 on `claude-sonnet-5-5` | native JSON-schema output (DECISIONS D19) |
| BUG-017 | Fixed | Medium | 4 | Review screen overflowed horizontally (421 px at a 390 px viewport) with long concept names | Phase 4 frontend (grid-cols-1, min-w-0, overflow-wrap) |
| BUG-018 | Fixed | Medium | 4 | FSRS interval preview could differ from the real review (global-random fuzz) | Phase 4 (fuzz seeded from card state) |
| BUG-019 | Fixed | Low | 4 | Review E2E starved by the shared test user's daily new-card cap | Phase 4 (spec raises the cap, cleans up) |
| BUG-020 | Fixed | High | 5 | tutor/v1 described injected source text (E8 hard gate failed) | tutor/v2, then v3 `6309ec7` (E8 0 fails) |
| BUG-021 | Fixed | High | 5 | HNSW + `user_id` filter could return too few chunks on a shared table | `260bc07` (pgvector iterative scan; 3,000-row test) |
| BUG-022 | Fixed | Medium | 5 | An unpriced model id bypassed the daily LLM budget | `260bc07` (fallback pricing, prefix match) |
| BUG-023 | Fixed | Medium | 5 | Provider refusals, `max_tokens` fragments and failed-citation text could reach the answer | `260bc07` |
| BUG-024 | Fixed | **Critical** | 6 | Migrate Lambda couldn't import its migrations (`cp -R backend/alembic` landed inside the alembic library), so the first deploy would roll back | `24af228` (`trail_migrations/` + `make lambda-smoke`) |
| BUG-025 | Fixed | High | 6 | `asyncpg` 0.32 has no `manylinux2014` wheel for Python 3.12; the Lambda bundle couldn't build | Phase 6 (`manylinux_2_28`) |
| BUG-026 | Fixed | High | 6 | Root `package-lock.json` out of sync; `npm ci` failed in CI and would fail the Amplify build | `e30a247` |
| BUG-027 | Fixed | High | 6 | Amplify job 2 failed at backend deploy: "Unable to resolve AWS account" (no service role; CDK not bootstrapped in us-east-2) | config: role attached + one-time `cdk bootstrap`; job 3 SUCCEED |
| BUG-028 | Fixed (local, not deployed) | Medium | 9A | Tutor answer could end mid-sentence (dangling uncited lead-in) | 9A commit; details below |
| BUG-029 | Fixed (local, not deployed) | Medium | 9A | No React error boundary: a render error showed React Router's raw "Unexpected Application Error" page | 9A commit; details below |
| BUG-030 | Fixed | Low | 9A | Vitest flake: first concepts test timed out (1 s) under heavy machine load | 9A commit (5 s timeout on that query) |
| BUG-031 | **Open** | Medium | 5 | No per-IP / per-minute rate limit (only API Gateway's global 20 rps / burst 40 and per-user daily quotas) | Plan below |
| BUG-032 | **Open** | Medium | env | iCloud keeps evicting repo files (`dataless`), which hangs git, `make dev` and tests | Plan below |
| BUG-033 | **Open** | Low | 5 | Questions about injected text end as "not in your sources" instead of an explanation (safe, weaker UX) | Plan below |
| BUG-034 | **Open** | Low | 5 | Tutor quota refund uses today's UTC date; a question straddling midnight refunds the wrong day | Plan below |
| BUG-035 | **Open** | Low | 5 | Global daily-budget check is not atomic (bounded overshoot under concurrency) | Plan below |
| BUG-036 | **Open** | Low | 3 | `canonicalize/v1` examples use fixture vocabulary (eval hygiene; E7 is indicative only) | Plan below |
| BUG-037 | **Open** | Low | 4 | `app-shell` E2E occasionally saw an unstyled page (Vite dev-server transient; root cause unknown) | Plan below |
| BUG-038 | **Open** | Low | 9A | SECURITY §9's `/privacy` note page was never built (found in the 9A audit) | Plan below |

Not counted as bugs (accepted limitations, documented in DEPLOY/PROGRESS): `GET /me/export` capped at 5 MB with 413; Lambda cold starts of about 2–5 s; YouTube always needs a pasted transcript.

---

## Details: fixed in Phase 9A (tonight, 2026-11-19)

### BUG-028: tutor answer ends mid-sentence
- **Symptom:** a grounded answer could end with a fragment such as "They nap because".
- **Root cause:** the citation guard (`backend/src/trail/ai/guards.py`, `validate_citations`) drops any block whose citations all fail validation. When the model split a sentence into an uncited lead-in plus a cited block, and that cited block failed, the lead-in was left dangling at the end. The existing trailing-fragment trim only ran when `stop_reason == "max_tokens"`.
- **Fix:** after failed blocks are dropped, trailing **uncited** segments that don't end like a sentence (`. ! ? : ; ) " ' ” ’`) are trimmed, whatever the stop reason. Cited text is never trimmed and at least one segment always remains, so no grounded content is lost and rule 3 (grounded or silent) is unchanged.
- **Tests:** `backend/tests/tutor/test_citation_guard.py`: `test_lead_in_left_by_a_dropped_failed_block_is_trimmed`, `test_finished_uncited_sentence_and_cited_fragment_are_kept`, and `test_max_tokens_drops_trailing_uncited_fragment` (updated: an `end_turn` fragment is now trimmed too).
- **Retest:** `make test-backend` 726 passed.
- **Deployment:** not deployed (production stays at `e30a247` tonight). Ships with the next push.

### BUG-029: no error boundary
- **Symptom:** any uncaught render error replaced the whole app with React Router's developer error page.
- **Fix:** `frontend/src/components/RouteErrorPage.tsx` (friendly `role="alert"` message, "Try again" reload, "Back to Today" link; error details go to the console only). Wired as `errorElement` on `/login`, `/auth/callback`, the authenticated shell, and a pathless wrapper inside the shell, so an error in one screen keeps the navigation visible.
- **Tests:** `frontend/tests/RouteErrorPage.test.tsx` (a throwing route shows the alert, both recovery actions and no error text; every top-level route and the in-shell wrapper has an `errorElement`).
- **Retest:** `make test-web` 185 passed (three consecutive full runs), `tsc -b` and eslint clean.

### BUG-030: Vitest timing flake
- **Symptom:** `Concepts.test.tsx › renders chips with importance…` failed twice while the backend suite ran in parallel (load average ~40), and passed alone and in three later full runs.
- **Fix:** that one cold `findByRole` waits up to 5 s instead of 1 s. Test-only change.

---

## Details: open bugs and plans

### BUG-001: Magic-link sign-in always reports "expired or already used"
- **Severity:** Medium. **Password login is the primary sign-in path (D5) and is verified** by James (G1.3), by Playwright E2E, and on prod (James's demo video). Graders and testers use dashboard-created, auto-confirmed password accounts.
- **Found by:** James, manual gate G1.3, 2026-11-19, local dev against trail-dev with Supabase's built-in email sender.
- **Symptoms:** before `e816760` the link landed on a bare `/login` with no session. After `e816760` (public `/auth/callback`, `emailRedirectTo` set, redirect URL whitelisted) the callback page shows "expired or already used", even when clicked within about a minute.
- **Known:** the callback reads Supabase's `error_code` from the redirect, so Supabase rejected the token before the app saw it. The client uses `flowType: 'implicit'`. The mocked-GoTrue E2E of the success path passes, so the app's token handling works when Supabase returns a session.
- **Hypotheses:** (1) an email link scanner (e.g. a school Microsoft 365 Safe Links) GETs the one-time link first, which fits "expired within a minute"; (2) StrictMode double exchange (the callback guards `exchangeCodeForSession` with a ref; less likely with implicit flow); (3) PKCE verifier missing across browsers or tabs.
- **Why not fixed tonight:** testing needs real emails (Supabase's sender allows 2/hour to team members only) and a change to the Supabase email template on prod, which James ruled out tonight.
- **Plan (v1.1):** check Supabase Auth logs for a `/verify` from a non-browser user agent (scanner); test with a non-school inbox; if a scanner is confirmed, switch to the **6-digit email OTP** (`signInWithOtp` then `verifyOtp({ type: 'email' })`, template with `{{ .Token }}`), which scanners can't consume.

### BUG-031: no per-IP rate limit
- **Risk:** an attacker with many accounts, or unauthenticated traffic, is limited only by API Gateway's global stage limit (20 rps, burst 40), so one client can use the whole budget and slow others. Per-user daily quotas (tutor questions, new sources) and the global LLM budget cap cost.
- **Why not tonight:** needs an infrastructure change and a deploy, and production is frozen.
- **Plan:** AWS WAF can't attach to an HTTP API, so add per-route throttling on `POST /api/v1/tutor/*` and `POST /api/v1/sources` in `amplify/trail/trail-backend.ts`, plus a small per-user per-minute limiter in the API (Postgres counter). Needs James's go for the deploy.

### BUG-032: iCloud evicts repo files
- **Impact:** git, `make dev` and tests hang on `dataless` files (this happened three times on 2026-11-19, including `frontend/src/App.tsx` again tonight, restored from a fresh clone before testing).
- **Plan:** move the repo out of `~/Desktop` (for example `~/dev/trail`), or turn off iCloud "Desktop & Documents". James's call. Detection and repair steps are in PROGRESS ("Incident: iCloud evicted repo files").

### BUG-033: injected-text questions get "not in your sources"
- **Plan:** when a retrieved chunk is flagged as containing instructions, return a fixed, code-written message ("this source contains embedded instructions, which I ignore") instead of a refusal. No model text involved, so E8 stays safe.

### BUG-034: quota refund on the wrong day at midnight
- **Plan:** record the quota date on the request and refund against that date, not `today()`.

### BUG-035: non-atomic global budget check
- **Plan:** reserve the estimated cost with one `UPDATE … RETURNING` against a daily budget row before the call, and reconcile after.

### BUG-036: fixture vocabulary in `canonicalize/v1`
- **Plan:** add `canonicalize/v2.md` with unrelated example pairs, re-run the ingest eval (pennies; needs James's OK for `make eval`).

### BUG-037: unstyled page in an E2E run
- **Mitigation in place:** the spec selects the nav by viewport. **Plan:** capture the Vite log and a trace the next time it occurs.

### BUG-038: no `/privacy` page
- **Found by:** the 9A security audit (`docs/SECURITY_CHECKLIST.md` D13). `frontend/src/router.tsx` has no `/privacy` route.
- **Plan:** a static, public route with SECURITY §9's plain-language text (what is stored, which processors see it, export and delete), linked from Login and Settings. Frontend-only, about 20 minutes; ships with the next deploy.

