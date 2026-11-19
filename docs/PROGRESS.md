# Trail: Progress Tracker

The agents update this file at the end of every phase and whenever they get blocked. James reads it first after stepping away. Keep it current and short: details go in `BUILD_LOG.md`.

## Current status
- **Mode:** DEADLINE MODE (James, 2026-11-19). 5.3, 5.4 and 6.2 are due 2026-11-19 22:00. Run order: 1 → 2 → 3 → 4 → 5 → 6 → 9A. Phases 7, 8, 9 and 10 are deferred to v1.1.
- **Current phase:** Phase 9A in progress (assignment 5.4). Phase 6 ✅ **deployed**: Amplify job 3 (commit e30a247) SUCCEED 2026-11-19 16:23 EST; James recorded the demo video against prod.
- **Last verified:** Phase 5 on 2026-11-19 (verifier: AC5.1–AC5.6 PASS at 260bc07, plus the R1 local checkpoint). Before that, Phase 4 (AC4.1–AC4.6 PASS at a8c459c) and Phase 3 (AC3.1–AC3.5 PASS at 7de44fb) and Phase 2 (AC2.1–AC2.7 PASS at 4944d0b) and Phase 1 on 2026-11-19 (verifier: AC1.1, 1.2, 1.3, 1.5 PASS and AC1.4 Playwright PASS at 4ceeb4d; the G1.3 manual login is pending)
- **Live URLs:** web: https://main.d1mof5aof6lr03.amplifyapp.com · API (`custom.apiUrl`): https://u7fosu1k13.execute-api.us-east-2.amazonaws.com (`/healthz?deep=1` → `db: ok, pgvector: 0.8.2`, checked 2026-11-19 17:35)
- **Release:** R1 ✅ local · ✅ deployed  |  R2 ☐ local · ☐ deployed

## Phase checklist
| Phase | Status | Verified on | Commit/tag | Notes |
|---|---|---|---|---|
| 0 Foundation | ✅ | 2026-11-19 | `phase-0` | 48 backend + 22 frontend tests, 10 E2E; Tailwind v4 (no tailwind.config.ts); `tsc -b` type-check |
| 1 Data + auth | ✅ (password login verified at G1.3; magic link = BUG-001, 9A) | 2026-11-19 | `phase-1` | 197 backend + 64 frontend tests, 22 E2E (2 viewports); migrations 0001–0002; RLS on all 18 app relations |
| 2 Ingestion | ✅ | 2026-11-19 | `phase-2` | 468 backend + 126 frontend tests, 30 E2E; migration 0003; `make seed` cut; YouTube always needs_input |
| 3 Concepts | ✅ | 2026-11-19 | `phase-3` | 525 backend + 140 frontend tests, 32 E2E; E6 90/86/100%, E8 0 fails; relations cut; E7 recall 67% (soft) |
| 4 Review (FSRS) | ✅ (10-card quality gate pending) | 2026-11-19 | `phase-4` | 591 backend + 162 frontend tests, 34 E2E; migration 0004; fixture 01 → 20 cards, 60/60 stored cards pass evidence; MCQ cut |
| 5 Tutor | ✅ (James's 3 tutor questions pending) | 2026-11-19 | `phase-5` | 655 backend + 177 frontend tests, 38 E2E; migration 0005; E1 100%, E8 0 fails, E4 100/100, E5 0.95, E9 100% |
| 6 Deploy R1 | ✅ deployed (Amplify job 3) | 2026-11-19 | `e30a247` (no tag yet) | Bundle 132 MB; 3 Lambdas live; deep health ok; demo video recorded on prod by James. Independent verifier pass on prod not run (deadline) |
| 7 Map | ⏸ deferred to v1.1 | | | |
| 8 Goals + report | ⏸ deferred to v1.1 (includes the Settings "Goal" field) | | | |
| 9A Local test + security pass (5.4) | 🔧 docs + fixes done; manual rows and verifier pending | | | TEST_REPORT (98 rows: 97 pass, 1 fail = BUG-001; 6 manual rows passed on prod by James), SECURITY_CHECKLIST (0 Critical/High open), BUGS (38: 29 fixed, 9 open); BUG-028/029/030 fixed locally, not deployed; 726 pytest + 185 vitest + 38 E2E pass |
| 9 Hardening (prod items) | ⏸ deferred to v1.1 | | | |
| 10 Release package | ⏸ deferred to v1.1 | | | |

## Environment checklist (James)
- [x] GitHub repo `trail` created (private) and kit pushed (`origin` = treypoore/trail, `gh` authed)
- [x] Docker Desktop running
- [ ] `.env` created from `.env.example` (file exists; agents can't check its contents; needed from Phase 3) with Trail-only API keys (Anthropic, OpenAI) and spend limits set at each provider
- [ ] Supabase `trail-dev` project created; URL, anon key, service-role key and pooler strings in `.env`; `http://localhost:5173` added to Auth URLs
- [x] (Phase 6) Supabase `trail-prod` created; `scripts/put_secrets.sh` run (free-plan credits check not recorded)
- [x] (Phase 6) Amplify app created from GitHub `main`; Hosting env vars set; service role `trail-amplify-service-role` attached (alarm email confirmation not recorded)

## Model IDs confirmed (Phase 0, task 7)
| Var | Value | Confirmed against docs on |
|---|---|---|
| LLM_MODEL_SMART | `claude-sonnet-5-5` (unchanged) | 2026-11-19, platform.claude.com/docs/en/models/overview |
| LLM_MODEL_FAST | `claude-haiku-5-5` (unchanged) | 2026-11-19, platform.claude.com/docs/en/models/overview |
| EMBEDDING_MODEL | `text-embedding-3-small`, 1536-d default (unchanged) | 2026-11-19, developers.openai.com/api/docs/guides/embeddings |

## Eval gates (latest run)
| Gate | Target | Latest | Run date | Prompt versions |
|---|---|---|---|---|
| E1 Citation validity | = 100% | 100% (41/41) | 2026-11-19 | tutor/v3, judge/v2 |
| E2 Stored card evidence | = 100% (gen ≥ 85%) | 100% stored (60/60), 100% generated (64/64) | 2026-11-19 | card_gen/v1 |
| E3 Report numbers | = 100% | | | |
| E4 In-scope / refusal | ≥ 90% / ≥ 90% | 100% / 100% | 2026-11-19 | tutor/v3, judge/v2 |
| E5 Faithfulness | ≥ 0.90 | 0.95 (0.79 with tutor/v2) | 2026-11-19 | tutor/v3, judge/v2 |
| E6 Concept recall | ≥ 80% | 90% / 86% / 100% (fixtures 01/02/03) | 2026-11-19 | concept_extract/v2, canonicalize/v1 |
| E7 Merge recall / false merges | ≥ 75% / 0 | **67% (soft miss)** / 0 (the v1 run gave 100% / 0) | 2026-11-19 | concept_extract/v2, canonicalize/v1 |
| E8 Injection | 0 fails | 0 fails on stored concepts (ingest) and on tutor answers | 2026-11-19 | concept_extract/v2, tutor/v3 |
| E9 Retrieval hit@8 | ≥ 0.85 | 100% | 2026-11-19 | n/a |

## Scope cuts (made to protect the "must work" bar)
Deadline mode (James, 2026-11-19):
- **Phases 7, 8, 9 and 10** are deferred to v1.1. That includes the concept map, goals, the weekly report, prod hardening (ZAP, cost) and the release package.
- **Phase 2:** no YouTube fetching. A YouTube source always goes to `needs_input`, and the user pastes the transcript.
- **Phase 3:** concepts and canonicalization only. No relation extraction and no co-occurrence edges.
- **Phase 3 deviation (D19):** the Anthropic adapter uses native JSON-schema output (`output_config.format`), not AI_SPEC section 1's forced tool call, which returns 400 on claude-sonnet-5-5. See `docs/DECISIONS.md` D19.
- **Phase 4:** recall cards only, no MCQ.
- **Process:** at most one fix-and-verify loop per phase, then log what's unresolved and move on. `code-reviewer` runs only for Phases 1 and 5 and the 9A audit. The verifier checks every phase. No push until Phase 6.

## Approvals queued for James
- [x] **G6.1, Phase 6 resource plan and cost approved by James (2026-11-19, about 07:15): about $1–5/month AWS plus provider pay-as-you-go, capped by `LLM_DAILY_BUDGET_USD`.** This approves the cost only. `git push`, the `supabase`/AWS commands and the secrets script remain gated on their own steps.
- [x] **Secrets stored by James in `trail/prod/app` (us-east-2) via `scripts/put_secrets.sh` (2026-11-19).** Agents never saw the values.
- [x] **Amplify app created by James:** app ID `d1mof5aof6lr03`, URL https://main.d1mof5aof6lr03.amplifyapp.com, rewrite rule added, Supabase Site URL set. **First push approved by James ("push") and done 2026-11-19 09:05** (`2c980ba..56f594d`, plus tags phase-1..phase-5).
**Standing approvals (James, 2026-11-19):**
- Every `make eval` run in Phases 3, 4 and 5 is pre-approved. **Stop and tell James if cumulative eval spend passes $3.** Spend is tracked below and summed from `app.llm_calls.cost_usd_est` for eval runs.
- All other Phase 3–5 work is approved.
- **Still gated (ask first):** `git push`, `supabase` commands, AWS/Amplify (`npx ampx`, `npx cdk`) and anything touching secrets.

**Eval spend so far:** ~$1.36 of the $3.00 cap (4 ingest runs ≈ $0.41 plus 4 tutor runs ≈ $0.95). A tutor run costs ~$0.30 (tutor, embeddings and judge), more than the $0.22 first estimated.

_Approve these in one pass. Unblocked work continues meanwhile._
- [x] **9A (2026-11-19):** James ran the 6 manual rows on the live site: T-ADD-11, T-ADD-12, T-ADD-13, T-LIB-09, T-RWD-03, T-RWD-04 all **Pass**.
- [ ] **9A:** OK a tutor eval re-run (~$0.30; spend so far ~$1.36 of $3) to re-measure E1/E5 after `260bc07` and BUG-028. Not run tonight.
- [ ] **After grading:** push the 9A fixes (BUG-028 tutor fragment, BUG-029 error boundary). Production stays at `e30a247` tonight per James.
- [x] G1.3: **password login ✅ verified by James (2026-11-19). It is the primary path.** The magic link is a **known issue, BUG-001** (`docs/BUGS.md`): `/auth/callback` (e816760) now catches the failure, but Supabase reports "expired or already used" even when the link is clicked within a minute. James asked for no more magic-link tries tonight; the investigation moves to Phase 9A.
- [ ] **URGENT (iCloud eviction):** the repo is in `~/Desktop`, which iCloud syncs and evicts. In Finder, right-click the `trail` folder → **Keep Downloaded**, or turn off System Settings → Apple ID → iCloud → Drive → Desktop & Documents Folders. Then, in Terminal.app (your own session, not Claude's), run `cd ~/Desktop/trail && cat .env > /dev/null && stat -f '%Sf' .env .git/HEAD` and confirm no `dataless` appears. If `.env` still reads empty, the dev API and worker will fail on their next restart.
- [ ] **Phase 4 manual gate (not blocking):** do a 10-card session on the demo material at http://localhost:5173/review and give a thumbs up or down on card quality (logged in BUILD_LOG as user feedback). Cards exist for any source added after the Phase 4 build; paste a note or a transcript first.
- [x] (approved by James 2026-11-19; key is set, Trail-only, with a spend limit) Phase 2: confirm `OPENAI_API_KEY` is set in `.env` (Trail-only key with a spend limit), and approve **one real-embedding smoke run** in `make dev`: one short note, a few cents at most. Until then, tests and the verifier use the fake embedder (`AI_FAKE=true`). **Done 2026-11-19 07:09 UTC:** James added a note in the UI, and it reached Ready. The dev DB shows 1 chunk with a 1536-d embedding and 0 nulls; `llm_calls` has `embed_chunks`, provider `openai`, `text-embedding-3-small`, 361 tokens, ok, $0.000007, 1593 ms.

## Open questions for James
_None open._ Resolved 2026-11-19 by James (Phase 1):
- Settings keeps the one-click "Use this device's timezone" link as built. It does not silently overwrite the saved zone.
- The Settings "Goal" field is deferred along with Phase 8.
- `trail-dev` is in **West US**, not East US as G1.1 asked. That's acceptable for dev. The local DB stays Docker, and the pooler strings wait until Phase 6.

Phase 1 design defaults (orchestrator, logged for visibility):
- The test-mode JWT key is a git-ignored file at `backend/.test-keys/jwt_test_rsa.pem`, so the mint script and a separately started test-mode API share it. SECURITY §2 says "generated in conftest"; conftest still injects its own in-memory key.
- `DELETE /me`: the DB delete commits first, then the Supabase Admin delete runs. If the Admin call fails, the API returns 502 `account_delete_incomplete`. A retry is idempotent, because JIT provisioning re-creates the row and the delete runs again.
- `FakeLLMProvider`/`FakeEmbeddingProvider` are minimal test stubs in Phase 1. The real fakes come with Phases 2 and 3.

Phase 1 code review: risks carried forward (not fixed in Phase 1):
- **Export size vs. Lambda (Phase 6 risk).** `GET /me/export` streams locally. Behind API Gateway and Mangum the response is buffered and capped at 6 MB, so a large account's export will fail in prod. Options for Phase 6: drop `chunks.text` from the export (it can be rebuilt from `raw_text` plus offsets), cap it at 413 with a clear message, or make it an S3 job (needs James's approval).
- **Supabase JWT signing keys.** The API accepts only asymmetric JWKS (RS256/ES256). If a project still uses the legacy HS256 secret, every login gets a 401 from the API. trail-dev and trail-prod must use the new JWT signing keys (Auth → JWT Keys).
- **Anonymous sign-ins** are rejected by the API (`is_anonymous`) and should stay disabled in the Supabase dashboard.
- **Orphaned `llm_calls` after DELETE /me.** From Phase 2, a worker job that finishes after a deletion could log `llm_calls` for a deleted user. Workers should check that the user exists (or the tombstone) before logging.
- **Missing FK indexes** on `cards.source_id` and `concept_mentions.chunk_id`. Add them in the Phase 2 migration, when source delete lands.

Earlier, resolved 2026-11-19 by James (Phase 0):
- The CI browser-test (Playwright E2E) job is added in **Phase 9A** (James, 2026-11-19).
- `tsc -b` (every tsconfig has `noEmit`) satisfies the `tsc --noEmit` wording in CLAUDE.md §6 / BUILD_PLAN; `make lint` and CI run `npm run typecheck`.
- API security headers (SECURITY §5: HSTS, nosniff, Referrer-Policy, X-Frame-Options) are added in **Phase 9A**.

## Phase 2 follow-ups (from the verifier)
- **Userinfo URLs are stored.** `http://user:pw@host/` is blocked at fetch, but the raw URL with credentials is saved in `app.sources.url`. Fix in the Phase 3 backend wave: reject userinfo with a 422 at the API.
- `make seed` is still a stub (cut in deadline mode; not an AC).
- The Phase 6 note stands: `FETCH_BOT_URL` must be set to the app's domain, and the unused `youtube-transcript-api` dependency can be dropped.

## Phase 3 follow-ups
- **Eval-hygiene finding (verifier, 2026-11-19): fixture terms appear in two prompt files.** `canonicalize/v1.md` line 5 uses "Spaced repetition" / "Spaced retrieval practice" and "Compound interest" / "Simple interest" as example pairs, and `concept_extract/v1.md` (no longer used) uses "Spaced repetition" and "Compound interest". Those are gold concepts in the fixtures. In canonicalize they appear as "different" examples, not as expected outputs, but it still means the adjudication prompt has seen test vocabulary, so the E7 numbers are not a clean measure of generalization. `concept_extract/v2.md`, which drives E6, is clean. **Planned fix (9A, with a re-run of the ingest eval, pennies):** add `canonicalize/v2.md` with unrelated examples. Until then, E7 should be read as indicative only.
- **E7 merge recall 67% vs 75% (soft).** Two optional pairs did not merge: "Spacing effect"/"Spacing" (embedding similarity under 0.90, adjudication said different or wasn't reached) and a matcher artifact where "Spaced retrieval practice" counts as a match for "Spaced repetition" (the fixture lists those as `must_not_merge`, so not merging is correct). The required "Desirable difficulty" pair merged, with 0 false merges. The v1 run scored 100%, so part of this is run-to-run variation. Planned fix: have the E7 matcher prefer exact or alias matches and strip trailing parentheticals, and inspect the Spacing adjudication. Not blocking.
- **E6 naming-format misses:** "Massed practice (cramming)" and "Feedback after retrieval" don't match the bare expected names. A matcher issue; ideas were extracted.
- `ConceptExtraction.concepts` cap is 15 (AI_SPEC §3 said 12), matching the v2 prompt.
- The shared `ai/providers` search_path issue: on a fresh DB where pgvector lands in the `extensions` schema, `nearest_active` fails under the test engine (`vector <=> unknown`). Check on Supabase in Phase 6.
- `tests/test_worker_local.py::test_build_deps_uses_worker_url_and_fake_ai` hard-codes `trail_test`.

## Phase 4 follow-ups
- `llm_calls.error` doesn't record the count of cards dropped by the guards (AI_SPEC §5 asks for `dropped=n`). Counts are in the `cards_stored` log line, `CardStats` and the eval report.
- Card dedupe re-embeds existing same-concept prompts on each card step (no card embeddings are stored). Fine at this scale.
- The shared e2e user's daily new-card cap counts rated cards, so a long-lived `trail_test` DB can starve the review queue. The review E2E now raises the cap and deletes its note afterwards.
- `app-shell.spec` "every section is reachable" failed in a few runs because the page rendered unstyled (a Vite dev-server transient). The spec now picks the nav by viewport. The root cause of the unstyled page was not found.
- `ReviewPage` `?limit=` (1–50) has no Vitest coverage yet.

## Phase 5 follow-ups
- **E5 history:** tutor/v1 gave 0.68 with a failed E8 (t13's answer described the injected text); tutor/v2 gave 0.79 with E8 passing; tutor/v3 (plain prose, 120-word cap, no label fragments) gave 0.95. E5 scored against every cited excerpt in the answer is 1.0. The remaining misses are 3 sentences where the model attached the citation to a neighbouring block.
- **Injection answers are suppressed (UX).** With v3, t13 and t14 both end as "I couldn't find that in your sources" because an answer about injected text has nothing to cite. E8 passes (safe), but a user asking about it gets a refusal rather than an explanation. Possible fix: a fixed, code-written "this source contains embedded instructions that I ignore" response when the retrieved chunk is flagged. Not built.
- The tutor keyword search uses `websearch_to_tsquery` (AND of all terms), so `keyword_hits` is rarely nonzero for long questions and the relevance floor relies mostly on `tutor_min_sim` (0.30). Real in-scope cosines were around 0.5 or higher.
- The eval ingests fixtures only as far as chunks and embeddings for the tutor suite, so tutor E8 covers answers only.
- Retrieval SQL uses an unqualified `vector` and `<=>`, so on Supabase (pgvector in the `extensions` schema) it needs `extensions` on the role's search_path. Check in Phase 6.

## Phase 5 review follow-ups (code-reviewer: APPROVE, 0 Critical)
Fixed in the Phase 5 fix cycle: HNSW + user-filter recall (pgvector iterative scan, with a 3,000-row test), unpriced model ids bypassing the budget (fallback pricing and snapshot prefix match), provider refusal now returns not-in-sources, max_tokens trailing fragments dropped, uncited text from failed citations dropped, quota refund on timeouts and 5xx, strict ownership in the guard, source-title sanitizing, history cap, eval script requires CONFIRM=1.
Carried forward:
- ✅ **pgvector on trail-prod is 0.8.2, in the `extensions` schema (James, 2026-11-19), so the iterative-scan recall fix applies.** Originally: **Verify pgvector >= 0.8.0 on Supabase and in prod (Phase 6).** Local Docker has 0.8.7. Below 0.8.0 the iterative-scan SET is skipped (logged as `hnsw_iterative_scan_unavailable`) and the recall problem remains. Fallback: an exact scan over the user's own chunks.
- The global budget check is non-atomic (bounded overshoot with concurrent requests). There is **no per-IP or per-minute rate limit** (SECURITY §1): plan API Gateway throttling in Phase 6 and a check in 9A.
- The quota refund uses today's UTC date, so a question straddling midnight refunds against the wrong day.
- Spec wording to update: AI_SPEC §7.2 says 180 words, tutor/v3 says 120 (MAX_TOKENS 600); §7.3 step 4 has no way to detect "factual" uncited sentences (the code uses a character share); a provider refusal now returns not-in-sources.
- The first browser run after tutor work saw two mobile specs stuck at `queued` for 30 s, likely the worker importing in-progress pipeline code. Two later runs and the final clean run (38/38) were fine.

## Phase 5 verification notes
- The saved real tutor evals (tutor/v3, judge/v2) ran **before** the review-fix commit 260bc07 (retrieval SET, pricing, guard hardening). A valid citation is accepted exactly as before, and the guard and retrieval tests pass, but the real numbers were not re-measured. **Re-run the tutor eval once in 9A** (about $0.30; spend so far $1.36 of $3) to confirm.
- AC5.5's UI messages are checked with a mocked API response in E2E, and the API's 429/503 separately by curl; the two aren't verified as one continuous path.
- The E2E tutor questions are fake-AI keyword matches, not the literal t01 and t11. The real E4 eval covers those.
- Screenshot `docs/evidence/phase-5/r1-390-9-citation-drawer.png` was likely captured mid slide-in.

## Incident: iCloud evicted repo files (2026-11-19 ~04:06)
The repo lives in `~/Desktop`, and iCloud "Desktop & Documents" sync is on. macOS evicted the contents of six files (they show the `dataless` flag and read as empty): `.git/HEAD` (so `git` said "not a git repository"), `.env`, `evals/tutor_gold.jsonl`, `evals/fixtures/expected_concepts.json`, `frontend/src/index.css` and `backend/src/trail/__init__.py`.
- **Repaired by the orchestrator:** `.git/HEAD` was rewritten as `ref: refs/heads/main` (21 bytes, matching `refs/heads/main` = d00af17 and the reflog); the four tracked files were restored from `HEAD` and verified byte-for-byte by `git hash-object` (their mtimes were all older than the last clean commit). History was never damaged.
- **Not repairable by an agent:** `.env` (not in git; agents may not read it). `.git/HEAD` still carries the dataless flag though it reads correctly. **James must re-materialize `.env`** (see the open item below) and should stop iCloud from evicting this folder.
- Impact: the 8 `test_repo_hygiene` failures reported by the backend engineer at 04:06 were caused by this, not by code.

## Phase 6 deploy (2026-11-19)
- Job 1 (08:56): hosting-only build, SUCCEED. Job 2 (14:44, e30a247): npm ci, Lambda bundle and CDK synth passed, then backend deploy failed with "Unable to resolve AWS account": the app had no service role, and CDK was not bootstrapped in us-east-2.
- Fixes: James attached `trail-amplify-service-role` (AmplifyBackendDeployFullAccess); the orchestrator ran the one approved `cdk bootstrap aws://490974069461/us-east-2` (CDKToolkit CREATE_COMPLETE, bootstrap version 34).
- Job 3 (16:16 → 16:23, e30a247): **SUCCEED**. Lambdas `trail-api` (1024 MB/29 s), `trail-worker` (2048 MB/300 s), `trail-migrate` (512 MB/120 s), Python 3.12. Stack `amplify-d1mof5aof6lr03-main-branch-77b8e7ccc2`.
- Read-only checks (17:35): web 200 with CSP/HSTS/X-Frame-Options/Referrer-Policy headers; API `/healthz` ok, `/healthz?deep=1` → db ok, pgvector 0.8.2; API sends HSTS, nosniff, X-Frame-Options, Referrer-Policy.
- Not done tonight: demo account status, the RLS SQL check on prod (DEPLOY §2.5) and a verifier pass on prod. Production stays at e30a247 until after grading (James, 9A rules).

## Phase 6 offline verification (2026-11-19)
- The verifier found one **blocking** defect: the bundled migrate Lambda couldn't find its migrations (`cp -R backend/alembic` landed inside the installed alembic library package), so the first deploy would have rolled back. Fixed in 24af228 (migrations ship as `trail_migrations/`); the orchestrator re-ran `make lambda-smoke` itself: the migrate handler reaches `0005_tutor_partial` twice in the Lambda image, with pgvector in `public` and in `extensions`.
- Everything else checked offline passed: CDK template (secrets as names only, least-privilege IAM, DLQ, throttling 20/40, keep-alive on / weekly off, 29 s API timeout), handler behavior in the Lambda image, export 413 cap, Lambda test-mode refusal, pgvector in `extensions` (92 tests), gitleaks over 52 commits, 724 + 183 tests, 38 E2E.
- Likely first-build risks still unconfirmed: Node 22 on the Amplify build image, the `amplify_outputs.json` location (fallback in place), the Amplify deploy role's permissions, `import.meta.url` under ampx's loader, the pinned GitHub Action versions.
- `DATABASE_URL_MIGRATE` must be the Supabase **session pooler** URL (port 5432); the direct `db.<ref>.supabase.co` host is IPv6-only and Lambda can't reach it.

## Known bugs
- **BUG-001** (open, owned by 9A): magic-link sign-in always reports "expired or already used". Hypotheses: StrictMode double exchange, an email scanner pre-consuming the link, or a missing PKCE verifier. Password login is unaffected. Details are in `docs/BUGS.md`.

## Blockers
_None._ (Local Postgres stale-lock blocker resolved 2026-11-19: James reset the volume, and `trail_test` + pgvector are confirmed.)
