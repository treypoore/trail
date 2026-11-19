# Trail: Test Report (Phase 9A, assignment 5.4)

**Course prompt (verbatim):** *"List every feature and button in my second app that needs testing."*

**Run:** 2026-11-19, 17:33–17:50 EST (manual rows later that evening on prod), local stack on `main` at `e30a247` plus the 9A fixes (BUG-028, BUG-029, BUG-030). Production (https://main.d1mof5aof6lr03.amplifyapp.com, Amplify job 3) was not changed. Read-only prod checks are marked **prod**.

**How to read the Result column**
- **Pass (E2E)**: a Playwright test in `frontend/e2e/` drives it in a real browser against the local test-mode stack, at both 1280 px and 390 px. Latest run: **38/38 passed** (17:44, after tonight's fixes).
- **Pass (unit/API)**: a Vitest test (`frontend/tests/`) or pytest test (`backend/tests/`) covers it. Latest runs: **185/185 Vitest**, **726/726 pytest**.
- **Pass (prod)**: checked tonight against the live deployment with read-only requests.
- **Pass (manual, prod)**: James ran it by hand on the live site (manual gate G9A.1), 2026-11-19 evening.

## (a) Checklist summary

| Screen / area | Rows | Pass (automated) | Pass (prod check) | Pass (manual, prod) | Fail |
|---|---|---|---|---|---|
| Sign-in and session | 9 | 7 | 1 | 0 | 1 (BUG-001, open) |
| App shell and navigation | 7 | 7 | 0 | 0 | 0 |
| Today | 5 | 5 | 0 | 0 | 0 |
| Add source | 13 | 10 | 0 | 3 | 0 |
| Library and source detail | 9 | 8 | 0 | 1 | 0 |
| Concepts | 8 | 8 | 0 | 0 | 0 |
| Review (FSRS) | 10 | 10 | 0 | 0 | 0 |
| Tutor | 11 | 11 | 0 | 0 | 0 |
| Settings and account | 7 | 7 | 0 | 0 | 0 |
| Map and Reports (deferred features) | 2 | 2 | 0 | 0 | 0 |
| Errors and resilience | 6 | 5 | 1 | 0 | 0 |
| Screen sizes and keyboard | 6 | 4 | 0 | 2 | 0 |
| Deployment (prod) | 5 | 0 | 5 | 0 | 0 |
| **Total** | **98** | **84** | **7** | **6** | **1** |

**97 of 98 rows pass with evidence. 1 fails (BUG-001, magic link, a secondary sign-in path with an open plan). No rows are left untested.** No Critical or High bug is open.

## Checklist

### Sign-in and session (`/login`, `/auth/callback`)
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-AUTH-01 | Email + Password fields, **Sign in** button | Lands on Today; Today and Settings load from the real API | Pass (E2E) | `e2e/auth.spec.ts` "password login lands on Today…" |
| T-AUTH-02 | Wrong password | Friendly error, stays on `/login` | Pass (E2E) | `auth.spec.ts` "wrong password shows a friendly error…" |
| T-AUTH-03 | Empty / invalid email | Field validation, no request | Pass (unit) | `tests/LoginPage.test.tsx` |
| T-AUTH-04 | **Email me a link** (magic link request) | "Check your email" | Pass (E2E) | `auth.spec.ts` "magic link: request shows 'check your email'…" (mocked GoTrue) |
| T-AUTH-05 | Clicking a real magic link | Signs in | **Fail** | BUG-001 (open, Medium): Supabase reports "expired or already used". Password login is the primary path |
| T-AUTH-06 | Expired / reused link on `/auth/callback` | Explains itself, link back to sign-in | Pass (E2E) | `auth.spec.ts` "an expired or reused link explains itself"; `tests/AuthCallback.test.tsx` |
| T-AUTH-07 | Reload keeps the session; **Sign out** returns to `/login` and stays out | As stated | Pass (E2E) | `auth.spec.ts` "reload keeps the session; sign out…" |
| T-AUTH-08 | Deep link while signed out (`/settings`) | Redirect to `/login`, then back to `/settings` | Pass (E2E) | `auth.spec.ts` "unauthenticated /settings redirects…"; `tests/RequireAuth.test.tsx` |
| T-AUTH-09 | API rejects missing / forged tokens | 401 envelope | Pass (prod) | `GET /api/v1/me` no token → 401; forged token → 401 (17:50); `backend/tests/unit/test_auth.py` |

### App shell and navigation
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-NAV-01 | Sidebar links (Today, Library, Review, Tutor, Map, Reports, Settings) at 1280 px | Each section opens | Pass (E2E) | `e2e/app-shell.spec.ts` "every section is reachable…" |
| T-NAV-02 | Bottom nav + **More** sheet at 390 px | Each section opens | Pass (E2E) | same spec, mobile project; `tests/AppShell.test.tsx` |
| T-NAV-03 | Active link highlight, nested routes | `/library/x` highlights Library only | Pass (unit) | `AppShell.test.tsx` `isNavItemActive` |
| T-NAV-04 | **Skip to content** link | First Tab focuses it; Enter jumps to main | Pass (E2E) | `app-shell.spec.ts` "keyboard users can skip to content" |
| T-NAV-05 | Unknown URL | "Page not found" + **Back to Today** | Pass (unit) | `NotFoundPage` via router tests |
| T-NAV-06 | Screen crash | Friendly error, **Try again**, **Back to Today**, nav stays | Pass (unit) | `tests/RouteErrorPage.test.tsx` (BUG-029, new tonight) |
| T-NAV-07 | API status card | "API: ok" when up | Pass (E2E) | `app-shell.spec.ts` "Today shows the live API health" |

### Today
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-TODAY-01 | Today's review hero (due count, **Start review**) | Correct count; opens Review | Pass (E2E) | `e2e/review.spec.ts`; `tests/TodayPage.test.tsx` |
| T-TODAY-02 | Recent sources list | Shows latest sources with status chips | Pass (unit) | `TodayPage.test.tsx` |
| T-TODAY-03 | **Add a source** button | Opens the Add dialog | Pass (E2E) | `e2e/add-source.spec.ts` |
| T-TODAY-04 | Empty state (new user) | Friendly empty state with a next step | Pass (unit) | `TodayPage.test.tsx` |
| T-TODAY-05 | Load errors ("Couldn't load…" + **Try again**) | Error card with retry | Pass (unit) | `TodayPage.test.tsx` |

### Add source (dialog)
| ID | Feature / input | Expected | Result | Evidence |
|---|---|---|---|---|
| T-ADD-01 | **Notes** tab, paste text, **Add** | 202 → Ready; appears in Library | Pass (E2E) | `add-source.spec.ts` "notes: add → Ready → visible in Library…" |
| T-ADD-02 | **Transcript** tab | Ready; timestamps cleaned | Pass (unit/API) | `tests/sources/`; `backend/tests/unit/test_clean.py` |
| T-ADD-03 | **Link** tab, article URL | Fetched, title extracted, Ready | Pass (API) | `backend/tests/pipeline/test_pipeline.py`; Phase 2 AC2.2 (Wikipedia) |
| T-ADD-04 | YouTube link | **Needs your input** → paste transcript → **Continue** → Ready | Pass (E2E) | `add-source.spec.ts` "YouTube: Needs your input…" |
| T-ADD-05 | Same note twice | "Already in your library" | Pass (E2E) | `add-source.spec.ts` "duplicate…" |
| T-ADD-06 | Empty / whitespace-only text | Inline validation, **Add** disabled or 422 | Pass (unit) | `tests/sources/`; `backend/tests/unit/test_source_schemas.py` |
| T-ADD-07 | SQL-looking text `'; DROP TABLE app.users;--` | Stored as plain text; nothing else happens | Pass (unit/API) | bound parameters only (SECURITY_CHECKLIST Q1–Q4) |
| T-ADD-08 | Over 200,000 chars | Friendly "too long" error (422) | Pass (unit) | `test_source_schemas.py::test_text_over_limit_is_too_large_error` |
| T-ADD-09 | Private-IP / metadata URL (`http://169.254.169.254/`, `http://10.0.0.1/`) | Source fails with `fetch_blocked` | Pass (unit/API) | `backend/tests/unit/test_fetch.py` (rule 2, metadata, private_10, rebinding) |
| T-ADD-10 | Non-http URL (`file:`, `gopher:`), URL with `user:pw@` | 422 | Pass (unit/API) | `test_fetch.py::test_rule1_scheme_userinfo_port`; BUG-013 fix |
| T-ADD-11 | Emoji / non-English text | Saved, chunked, displayed correctly | Pass (manual, prod) | James, 2026-11-19, on the live site: emoji, Japanese, French and Russian rendered; reached Ready |
| T-ADD-12 | HTML / `<script>` tags in a note | Shown as text, never executed | Pass (manual, prod) | James, 2026-11-19, on the live site: no alert, tags shown literally (`<script>`, `<b>`, `<img onerror>`); backed by React escaping and `tests/eslint-security.test.ts` |
| T-ADD-13 | Double-click **Add** | One source, not two | Pass (manual, prod) | James, 2026-11-19, on the live site: one source in Library |

### Library and source detail
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-LIB-01 | Library list, status chips, live polling to Ready | Updates without reload | Pass (E2E) | `add-source.spec.ts` |
| T-LIB-02 | **Search by title** | Filters list | Pass (unit) | `tests/sources/` |
| T-LIB-03 | Status filter (All / Ready / Queued / Needs your input / Failed) | Filters list; "No sources match" | Pass (unit) | `tests/sources/` |
| T-LIB-04 | Empty library | "Your library is empty" + Add | Pass (unit) | `tests/sources/` |
| T-LIB-05 | Source detail: text preview (keyboard-scrollable), concept chips | Renders; chips open the drawer | Pass (E2E + unit) | `e2e/concepts.spec.ts`; `tests/concepts/Concepts.test.tsx` |
| T-LIB-06 | **Delete** source → confirm / **Cancel** | Deleted; orphan concepts removed, shared ones kept | Pass (API) | `backend/tests/api/test_sources_api.py`; Phase 3 AC3.4 |
| T-LIB-07 | Needs-input source: paste transcript, continue | Ready | Pass (E2E) | `add-source.spec.ts` YouTube flow |
| T-LIB-08 | Another user's source id in the URL | "Source not found" (API 404) | Pass (API) | `backend/tests/api/test_isolation.py` |
| T-LIB-09 | Failed source shows reason and a next step | Clear message | Pass (manual, prod) | James, 2026-11-19, on the live site: `https://example.invalid/` ended Failed with a plain-language reason |

### Concepts
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-CON-01 | Concepts page list, **Search by name**, **Sort by** (Importance / Mastery / Recently added) | Filters and sorts | Pass (API) | `backend/tests/api/test_concepts_api.py::test_list_filter_sort_and_pagination` (the UI controls themselves have no Vitest test) |
| T-CON-02 | Concept drawer via chip or `?concept=` (survives refresh) | Opens with definition, quotes, source links, **AI** label | Pass (E2E + unit) | `e2e/concepts.spec.ts`; `Concepts.test.tsx` |
| T-CON-03 | **Rename** (Concept name) | Saved; "Edited by you"; correction logged | Pass (E2E + API) | `concepts.spec.ts` "note → chips → drawer → rename"; `backend/tests/api/test_concepts_api.py` |
| T-CON-04 | Edit definition | Saved; never overwritten by later ingests | Pass (API) | `test_concepts_api.py`; Phase 3 AC3.3 |
| T-CON-05 | **Merge** (search targets, confirm) | Mentions/cards move; correction logged | Pass (unit + API) | `tests/concepts/`; `test_concepts_api.py` |
| T-CON-06 | **Delete concept** → confirm / Cancel | Removed | Pass (unit + API) | `tests/concepts/`; `test_concepts_api.py` |
| T-CON-07 | Empty, loading and error states | "No concepts yet", spinner, "Couldn't load…" + retry | Pass (unit) | `Concepts.test.tsx` "shows loading, then the empty state" |
| T-CON-08 | Prompt-injection fixture (03) doesn't create injected concepts | Dropped by evidence check | Pass (API + eval) | `backend/tests/pipeline/test_concepts_pipeline.py`; E8 0 fails |

### Review (FSRS)
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-REV-01 | **Show answer** (button or Space) | Reveals the answer | Pass (E2E) | `e2e/review.spec.ts` "keyboard-only session…" |
| T-REV-02 | **Again / Hard / Good / Easy** (buttons or 1–4) | Shown interval equals the API's scheduled interval | Pass (E2E) | same spec (asserts displayed interval = POST response) |
| T-REV-03 | Session progress and summary | Progress bar; summary at the end | Pass (E2E) | same spec |
| T-REV-04 | **All caught up** state, **Back to Today**, **Review everything**, **Add a source** | As labeled | Pass (unit) | `tests/review/` |
| T-REV-05 | Card menu (**Card options**) → **Edit** | Saves; correction logged; evidence quote can't be changed (422) | Pass (unit + API) | `tests/review/`; `backend/tests/api/test_review_api.py` |
| T-REV-06 | Card menu → **Suspend** | Card leaves the queue | Pass (unit + API) | `tests/review/`; `test_review_api.py` |
| T-REV-07 | Card menu → **Delete** → confirm / Cancel | Card removed | Pass (unit + API) | same |
| T-REV-08 | Source passage sheet ("The passage this card was written from") | Shows the evidence chunk | Pass (unit) | `tests/review/` |
| T-REV-09 | Same rating sent twice (one Idempotency-Key) | One review row | Pass (API) | `test_review_api.py`; Phase 4 AC4.4 |
| T-REV-10 | Daily new-card cap respects the user's timezone | Resets at local midnight | Pass (API) | freezegun test (Phase 4 AC4.3) |

### Tutor
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-TUT-01 | Composer, **Send** (button or Enter) | Answer with numbered citation chips | Pass (E2E) | `e2e/tutor.spec.ts` "cited answer opens the drawer…" |
| T-TUT-02 | Citation chip → drawer ("The passage the tutor cited"), Esc closes | Shows the exact passage and source link | Pass (E2E) | same spec |
| T-TUT-03 | Out-of-scope question | "I couldn't find that in your sources", no general knowledge | Pass (E2E + eval) | same spec; E4 refusal 100% |
| T-TUT-04 | **Ask about**: All my sources / One source / One concept (pickers) | Retrieval scoped to the choice | Pass (unit + API) | `tests/tutor/`; `backend/tests/tutor/test_retrieval.py` |
| T-TUT-05 | Conversation list, open a thread, **Start a new chat** | As labeled | Pass (unit) | `tests/tutor/` |
| T-TUT-06 | Daily limit reached | Friendly message (API 429 + Retry-After) | Pass (E2E + API) | `tutor.spec.ts` "friendly messages for the daily limit…"; `test_tutor_api.py::test_daily_limit_429_on_question_n_plus_1` |
| T-TUT-07 | Tutor unavailable / budget exhausted | Friendly message (503), nothing saved | Pass (E2E + API) | same spec; `test_zero_budget_is_503_and_persists_nothing` |
| T-TUT-08 | Every citation belongs to this user and this request | Forged / foreign citations dropped | Pass (unit + eval) | `backend/tests/tutor/test_citation_guard.py`; E1 100% |
| T-TUT-09 | Answer never ends mid-sentence | Dangling uncited fragments trimmed | Pass (unit) | `test_citation_guard.py::test_lead_in_left_by_a_dropped_failed_block_is_trimmed` (BUG-028, new tonight) |
| T-TUT-10 | Question > 1,000 chars / empty | Validation error | Pass (unit/API) | `tests/tutor/`; `test_tutor_api.py` |
| T-TUT-11 | Another user's thread id | "Conversation not found" (404) | Pass (API) | `test_isolation.py`; `test_tutor_api.py` |

### Settings and account
| ID | Feature / button | Expected | Result | Evidence |
|---|---|---|---|---|
| T-SET-01 | **Timezone** + "Use this device's timezone" | Saved; never silently overwritten | Pass (unit) | `tests/SettingsPage.test.tsx` |
| T-SET-02 | **New cards per day** (range-checked) | Saved; invalid values rejected | Pass (unit + API) | `SettingsPage.test.tsx`; `tests/preferences.test.ts`; `backend/tests/api/test_me.py` |
| T-SET-03 | **Desired retention** | Saved; range-checked | Pass (unit + API) | same |
| T-SET-04 | **Export my data** | JSON with every section; 413 over 5 MB | Pass (API) | `test_me.py::test_export_contains_every_section`, `::test_export_over_the_cap_is_413_envelope` |
| T-SET-05 | **Delete account** → type to confirm / **Cancel** | Everything deleted (16 tables), auth user removed, other users untouched | Pass (unit + API) | `SettingsPage.test.tsx`; `test_me.py`; Phase 1 AC1.5 |
| T-SET-06 | Partial delete (Supabase admin call fails) | "Not fully deleted" + **Retry** | Pass (unit) | `SettingsPage.test.tsx` (BUG-010) |
| T-SET-07 | **Sign out** | Back to `/login` | Pass (E2E) | `auth.spec.ts` |

### Map and Reports (features deferred to v1.1)
| ID | Feature | Expected | Result | Evidence |
|---|---|---|---|---|
| T-MAP-01 | Map page | Empty state "Your map is empty" (no crash) | Pass (E2E) | `app-shell.spec.ts` nav test opens it |
| T-REP-01 | Reports page | Empty state "No reports yet" (no crash) | Pass (E2E) | same |

### Errors and resilience
| ID | Scenario | Expected | Result | Evidence |
|---|---|---|---|---|
| T-ERR-01 | API down mid-session | "API: unreachable" + **Try again**, no crash | Pass (E2E) | `app-shell.spec.ts` "shows a friendly error with retry when the API is down" |
| T-ERR-02 | Any API error | `{"error":{"code","message"}}`, no stack trace | Pass (API) | `backend/tests/test_errors.py`; `test_health.py::test_unhandled_500_carries_cors_headers_envelope_and_request_id` |
| T-ERR-03 | Render error in a screen | Friendly boundary (BUG-029) | Pass (unit) | `tests/RouteErrorPage.test.tsx` |
| T-ERR-04 | Worker killed mid-pipeline | Job resumes, no duplicate chunks | Pass (API) | Phase 2 AC2.5; `backend/tests/test_worker_local.py` |
| T-ERR-05 | LLM output fails validation | Retry once, then `needs_review` / `failed`, never stored raw | Pass (unit) | `backend/tests/unit/test_anthropic_provider.py`, structured-output tests |
| T-ERR-06 | Prod deep health | `db: ok`, pgvector 0.8.2 | Pass (prod) | `GET /healthz?deep=1` (17:35) |

### Screen sizes and keyboard
| ID | Scenario | Expected | Result | Evidence |
|---|---|---|---|---|
| T-RWD-01 | 1280 px, every main flow | Usable, no overflow | Pass (E2E) | all specs, `desktop-1280` project |
| T-RWD-02 | 390 px, every main flow | Usable, no horizontal scroll | Pass (E2E) | all specs, `mobile-390` project; BUG-017 fix |
| T-RWD-03 | 768 px | Layout adapts | Pass (manual, prod) | James, 2026-11-19, on the live site: Today, Library, detail, Review, Tutor + citation, Settings; no horizontal scroll |
| T-RWD-04 | 200% zoom | Content reflows, nothing hidden | Pass (manual, prod) | James, 2026-11-19, on the live site: same screens + Add dialog; vertical scroll only, all buttons reachable |
| T-KBD-01 | Keyboard-only review session | Space / 1–4, no mouse | Pass (E2E) | `review.spec.ts` "keyboard-only session…" |
| T-KBD-02 | Keyboard-only tutor: type, Enter, open citation, Esc | Works | Pass (E2E) | `tutor.spec.ts` |

### Deployment (prod, read-only, 2026-11-19 17:35–17:50)
| ID | Check | Result | Evidence |
|---|---|---|---|
| T-DEP-01 | Web app serves | Pass (prod) | `https://main.d1mof5aof6lr03.amplifyapp.com/` → 200 |
| T-DEP-02 | API health + DB + pgvector | Pass (prod) | `/healthz` ok; `/healthz?deep=1` → `db: ok`, `pgvector: 0.8.2` |
| T-DEP-03 | Security headers on web and API | Pass (prod) | see SECURITY_CHECKLIST H2–H3 |
| T-DEP-04 | Foreign-origin CORS preflight refused | Pass (prod) | `Origin: https://evil.example` → 400, no ACAO |
| T-DEP-05 | Deploy pipeline (push → Amplify → migrate → Lambdas) | Pass (prod) | Amplify job 3 SUCCEED (e30a247, 16:16–16:23) |

**Manual rows (G9A.1), run by James on prod, all Pass. Inputs used:** T-ADD-11 `Spaced repetition 🧠 — 間隔反復は記憶を強化する。 La répétition espacée.` · T-ADD-12 `<script>alert(1)</script><b>bold?</b>` · T-ADD-13 double-click **Add** on a new note · T-LIB-09 add `https://example.invalid/` · T-RWD-03 resize to 768 px · T-RWD-04 Cmd + to 200%.

## (b) Bugs found and fixed
From `docs/BUGS.md`: **38 logged, 29 fixed, 9 open (0 Critical, 0 High, 3 Medium, 6 Low).** Fixed tonight (local, not deployed): **BUG-028** tutor answer ending mid-sentence, **BUG-029** no React error boundary, **BUG-030** a Vitest timing flake. The fixes with the biggest impact during the week: BUG-024 (migrate Lambda would have failed the first deploy), BUG-005/007/008 (isolation test gap, resurrected accounts, anonymous tokens), BUG-020/021 (tutor prompt injection, retrieval recall).

## (c) Security vulnerabilities identified and resolved
From `docs/SECURITY_CHECKLIST.md`: secrets (gitleaks clean over 60 commits, no tracked `.env`, Secrets Manager only), SQL injection (bound parameters everywhere, RLS defense in depth), data handling (JWT on every request, 404 two-user isolation on every route, SSRF guard, input limits, untrusted-content delimiting, no raw HTML). Resolved during the build: BUG-005, 007, 008, 013, 020, 022. **Open: BUG-031 (no per-IP rate limit, Medium), BUG-001 (Medium), BUG-035 and BUG-038 (Low). No Critical or High open.** `pip-audit` and `npm audit`: 0 known vulnerabilities.

## (d) Accessibility features
| Feature | Where | Evidence |
|---|---|---|
| **axe-core scans, WCAG 2.0/2.1 A + AA: 0 violations** | Today/app shell, Login, Add Source, Library/detail, Review (mid-session and summary), Tutor (answer + citation drawer) at 1280 and 390 px | `e2e/app-shell.spec.ts`, `auth.spec.ts`, `add-source.spec.ts`, `review.spec.ts`, `tutor.spec.ts` (38/38 at 17:44) |
| **Keyboard navigation** | Skip-to-content link; whole review session by keyboard (Space to reveal, 1–4 to rate); tutor Enter to send, Esc closes the citation drawer; dialogs and menus (Radix) trap and return focus | T-NAV-04, T-KBD-01, T-KBD-02 |
| **Visible focus** | `focus-visible` rings on every interactive element (78 uses) | `frontend/src` |
| **Labels for icon buttons and regions** | 27 `aria-label`s (e.g. "Card options", "Delete concept", "How well did you remember?", "Primary" nav) and 27 `sr-only` texts; decorative icons `aria-hidden` | `frontend/src` |
| **Live status for async work** | 32 `role="status"` / `aria-live` regions (loading spinners, source status, review progress); errors use `role="alert"` | `ErrorState`, `SourceList`, `ReviewSession` |
| **Mobile layout** | Mobile-first; review screen optimized for 390 px; bottom nav + More sheet; no horizontal scroll (BUG-017 fixed) | T-RWD-02 |
| **Reduced motion** | `@media (prefers-reduced-motion: reduce)` in `index.css`; spinners use `motion-safe:` | `frontend/src/index.css:115` |
| **Keyboard-scrollable regions** | Source text preview is focusable (BUG-012, axe `scrollable-region-focusable`) | `4944d0b` |
| **Page language** | `<html lang="en">` | `frontend/index.html` |
| **Zoom and tablet width** | 200% zoom and 768 px checked by hand on prod (T-RWD-03/04, Pass) | James, 2026-11-19 |
| **Not yet verified** | Map and Reports have no content to scan yet (features deferred) | |

## (e) Eval gates (latest real runs, 2026-11-19; no new eval run tonight)
| Gate | Target | Latest |
|---|---|---|
| E1 citation validity | 100% | 100% (41/41) |
| E2 stored card evidence | 100% | 100% (60/60) |
| E3 report numbers | 100% | n/a (reports deferred to v1.1) |
| E4 in-scope / refusal | ≥ 90% / ≥ 90% | 100% / 100% |
| E5 faithfulness | ≥ 0.90 | 0.95 |
| E6 concept recall | ≥ 80% | 90 / 86 / 100% |
| E7 merge recall (soft) | ≥ 75% | 67% (soft miss; BUG-036) |
| E8 injection | 0 fails | 0 |
| E9 retrieval hit@8 | ≥ 0.85 | 100% |
Every hard gate is green. The tutor eval ran before the Phase 5 review-fix commit (`260bc07`) and tonight's BUG-028 change. BUG-028 only removes trailing **uncited** text, so E1/E5 can't get worse, but a re-run (about $0.30) needs James's OK.

## (f) Test suites
| Suite | Count | Result | Command |
|---|---|---|---|
| Backend pytest (unit, API, isolation, pipeline, tutor) | 726 | 726 passed (17:42) | `make test-backend` |
| Frontend Vitest + RTL | 185 | 185 passed, 3 consecutive full runs (17:43) | `make test-web` |
| Playwright E2E with axe, 2 viewports | 38 (19 tests × 1280 / 390) | 38 passed (17:44) | `make e2e` |
| Lint / types | | ruff, eslint, prettier and `tsc -b` clean on the changed files | `make lint` |
| CI (`.github/workflows/ci.yml`) | | backend, frontend, infra (synth + bundle < 200 MB), E2E, security (gitleaks, audits) jobs | on push |

Coverage percentages were not measured tonight.
