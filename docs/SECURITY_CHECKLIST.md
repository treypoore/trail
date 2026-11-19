# Trail: Security Checklist (Phase 9A, assignment 5.4)

**Course prompt (verbatim):** *"Perform a complete security audit: exposed API keys or secrets, SQL injection risks, insecure data handling."* Also covers `docs/SECURITY.md` §1–§10.

**Audited:** 2026-11-19, 17:35–17:50 EST, on `main` at `e30a247` plus the uncommitted 9A fixes. Production was probed with read-only requests only. Nothing was deployed.

**Result:** **0 Critical, 0 High open.** 2 Medium open, 2 Low open (one is a missing privacy page). Everything else verified. All open items are in `docs/BUGS.md` with plans.

Status key: ✅ verified (evidence shown) · ⚠️ open (see BUGS.md) · ➖ not applicable yet.

## 1. Exposed API keys or secrets

| # | Measure | Status | Evidence (file, test or command) |
|---|---|---|---|
| S1 | No secrets in git history | ✅ | `gitleaks git .` → "60 commits scanned … no leaks found" (2026-11-19 17:39). CI job "Security (gitleaks + dependency audits)" in `.github/workflows/ci.yml` |
| S2 | No `.env` file tracked; only `.env.example` (names, no values) | ✅ | `git ls-files \| grep .env` → `.env.example` only; `backend/tests/test_repo_hygiene.py` |
| S3 | No key-shaped strings in tracked code | ✅ | `git grep -E 'sk-ant-…\|sk-proj-…\|AKIA…\|eyJhbGciOi…'` → only fake placeholders (`"sk-ant-secret"`) in `tests/test_config.py` and `tests/unit/test_secrets_loader.py` |
| S4 | Prod secrets live only in AWS Secrets Manager `trail/prod/app`, read at Lambda cold start; not in Lambda env vars, `amplify_outputs.json` or build logs | ✅ | `backend/src/trail/config.py` secrets loader; `tests/unit/test_secrets_loader.py`; CDK imports the secret by name (`amplify/trail/trail-backend.ts`); Phase 6 offline template check (`docs/evidence/phase-6/synth.log`) |
| S5 | Secret values hidden from `repr` and logs | ✅ | `tests/test_config.py::test_secrets_and_db_urls_hidden_from_repr`; `test_secrets_loader.py` asserts the key never appears in `repr` |
| S6 | Least privilege: each Lambda reads only `trail/prod/app`; only API and worker send to SQS | ✅ | CDK `secret.grantRead` / `grantSendMessages` (no wildcards); Phase 6 template check |
| S7 | Frontend ships only public values (Supabase URL and anon key, API URL) | ✅ | `VITE_*` vars only; `custom.apiUrl` from `amplify_outputs.json`; app tables in the `app` schema with RLS on and no policies, so the anon key reads nothing (`tests/test_rls.py`) |
| S8 | Test-mode auth can never run in prod | ✅ | `tests/test_config.py::test_auth_test_mode_refused_in_prod_via_environment`, `tests/unit/test_lambda_safety.py::test_auth_test_mode_is_refused_in_lambda_even_with_env_test`, `tests/unit/test_auth.py::test_build_verifier_refuses_test_mode_outside_test_env`; test key git-ignored (`test_repo_hygiene.py::test_test_mode_signing_key_is_git_ignored`) |
| S9 | Dedicated, revocable provider keys with spend limits | ✅ | James, 2026-11-19 (PROGRESS approvals); plus `LLM_DAILY_BUDGET_USD` cap in code |

## 2. SQL injection

| # | Measure | Status | Evidence |
|---|---|---|---|
| Q1 | All queries go through SQLAlchemy ORM / Core with bound parameters; no SQL in routers | ✅ | `backend/src/trail/api/` contains no `text(` SQL (grep); repositories in `db/` use ORM expressions |
| Q2 | Raw SQL sites use bind parameters for every user value | ✅ | `backend/src/trail/ai/retrieval.py`: the query vector (`:q`), question text (`:qt`) and user id (`:uid`) are bound; the only interpolations are a fixed scope-SQL map keyed by an enum and integer constants (`int(HNSW_EF_SEARCH)`, `CANDIDATES`) |
| Q3 | Full-text search can't be abused | ✅ | `websearch_to_tsquery('english', :qt)` takes a bound string and never raises on syntax |
| Q4 | A SQL-looking input is stored as plain text | ✅ | Bound parameters (Q1–Q2); Pydantic length limits (`tests/unit/test_source_schemas.py::test_text_over_limit_is_too_large_error`); the manual weird-input row in `docs/TEST_REPORT.md` (T-ADD-07) |
| Q5 | Defense in depth: RLS on every `app` relation, no policies | ✅ | `tests/test_rls.py`; Phase 1 AC1.1 (18 relations) |

## 3. Insecure data handling

| # | Measure | Status | Evidence |
|---|---|---|---|
| D1 | Every request is authenticated with a verified Supabase JWT (asymmetric JWKS only; anonymous and HS256 tokens rejected) | ✅ | `tests/unit/test_auth.py` (`test_wrong_key_rejected`, `test_symmetric_algorithm_never_allowed`, `test_jwks_rejects_missing_kid`, anonymous-token tests); **prod:** `GET /api/v1/me` with no token → 401 envelope, forged token on `/api/v1/sources` → 401 (2026-11-19 17:50) |
| D2 | Tenant isolation: `user_id` comes only from the JWT; user B gets 404 on user A's resources for **every** route | ✅ | `tests/api/test_isolation.py` (route list from `app.openapi()`, so new routes are covered automatically; BUG-005 fixed the vacuous version); per-feature isolation tests in `test_sources_api.py`, `test_concepts_api.py`, `test_review_api.py`, `test_tutor_api.py`, `tests/tutor/test_retrieval.py`; `tests/test_worker_local.py::test_reset_never_touches_another_users_job` |
| D3 | Tutor citations must resolve to chunks retrieved for this request and owned by the user | ✅ | `tests/tutor/test_citation_guard.py` (`test_chunk_owned_by_someone_else_is_rejected`, `test_chunk_without_a_recorded_owner_is_rejected`, `test_wrong_index_is_rejected_even_with_a_retrieved_uuid`); E1 100% |
| D4 | SSRF guard on every URL fetch (scheme, userinfo, port, private/loopback/link-local/metadata IPs, DNS rebinding, redirect re-check, 3-redirect cap) | ✅ | `tests/unit/test_fetch.py` (`test_rule1_scheme_userinfo_port`, `test_rule2_any_private_answer_blocks`, `test_ac23_metadata_endpoint`, `test_ac23_private_10`, `test_dns_rebinding_on_redirect_is_rechecked`, `test_three_redirects_ok_fourth_blocked`); `tests/pipeline/test_pipeline.py::test_ac23_redirect_to_private_chain_fails_with_fetch_blocked`; Phase 2 AC2.3: 15 SSRF targets blocked, canary saw 0 connections |
| D5 | Credentials in URLs are rejected, not stored | ✅ | 422 at the API (`ddda746`, BUG-013); `test_fetch.py::test_rule1_scheme_userinfo_port` |
| D6 | Input limits: notes/transcripts ≤ 200k chars, questions ≤ 1,000, URLs ≤ 2,048 | ✅ | `tests/unit/test_source_schemas.py`; tutor schema tests in `tests/api/test_tutor_api.py` |
| D7 | Untrusted source text is delimited and labeled in every prompt; injected instructions aren't followed | ✅ | `tests/unit/test_card_guards.py::test_card_gen_prompt_is_recall_only_and_marks_source_untrusted`, `::test_render_group_wraps_and_neutralizes_source_text`; eval E8 0 failures (ingest and tutor), fixture 03 |
| D8 | No raw HTML rendering of AI or source text (XSS) | ✅ | `dangerouslySetInnerHTML` count in `frontend/src` = 0; ESLint rule guarded by `frontend/tests/eslint-security.test.ts` |
| D9 | Errors never leak stack traces or provider bodies; consistent `{"error":{code,message}}` envelope | ✅ | `tests/test_errors.py`; `tests/test_health.py::test_unhandled_500_carries_cors_headers_envelope_and_request_id`; frontend `RouteErrorPage` shows no error text (`frontend/tests/RouteErrorPage.test.tsx`, BUG-029) |
| D10 | Every AI-generated card carries a verbatim evidence quote; failures are dropped | ✅ | `tests/pipeline/test_cards_pipeline.py::test_fake_end_to_end_stores_recall_cards_with_verbatim_evidence`; `tests/unit/test_card_guards.py`; E2 100% (60/60 stored) |
| D11 | User rights: export everything, delete everything (DB + auth user, with tombstone) | ✅ | `tests/api/test_me.py` (`test_export_contains_every_section`, `test_export_over_the_cap_is_413_envelope`, delete tests); Phase 1 AC1.5 |
| D12 | Logs carry ids and lengths, never tokens, keys or full source text | ✅ | SECURITY §6 rule; S5 tests; `log_llm_call` stores tokens counts and cost only |
| D13 | Privacy note page (`/privacy`) | ⚠️ | **Not built** (no route in `frontend/src/router.tsx`). BUG-038, Low |

## 4. Transport, headers, CORS (SECURITY §5)

| # | Measure | Status | Evidence |
|---|---|---|---|
| H1 | HTTPS everywhere | ✅ | API Gateway and Amplify Hosting endpoints are TLS-only; SQS enforces TLS (CDK policy) |
| H2 | API security headers: HSTS, nosniff, X-Frame-Options DENY, Referrer-Policy | ✅ | **prod** `curl -D - …/healthz` shows all four (17:35); `tests/unit/test_lambda_api.py` |
| H3 | SPA headers: CSP (`script-src 'self'`, limited `connect-src`, `frame-ancestors 'none'`, `object-src 'none'`), HSTS, X-Frame-Options, Referrer-Policy | ✅ | **prod** `curl -I https://main.d1mof5aof6lr03.amplifyapp.com/` (17:35); `customHttp.yml`; `frontend/tests/config.test.ts` |
| H4 | CORS: explicit allow-list, no credentials, no wildcard | ✅ | `tests/test_config.py::test_cors_origins_parsed_and_wildcard_dropped`, `tests/test_health.py::test_cors_allows_configured_origin_only`, `::test_cors_preflight_rejects_unlisted_method`; **prod** preflight from `https://evil.example` → 400, no `Access-Control-Allow-Origin` |

## 5. Abuse and cost controls (SECURITY §8)

| # | Measure | Status | Evidence |
|---|---|---|---|
| A1 | Per-user daily tutor limit → 429 with Retry-After | ✅ | `tests/api/test_tutor_api.py::test_daily_limit_429_on_question_n_plus_1` |
| A2 | Global daily LLM budget → 503, nothing persisted | ✅ | `test_tutor_api.py::test_zero_budget_is_503_and_persists_nothing`, `::test_budget_counts_only_todays_spend`; unpriced models can't bypass it (BUG-022) |
| A3 | API Gateway stage throttling 20 rps / burst 40 | ✅ | CDK `defaultRouteSettings`; Phase 6 template check |
| A4 | Per-IP / per-minute rate limit | ⚠️ | **Open, BUG-031 (Medium).** Plan: per-route throttles in CDK + per-user per-minute limiter; needs a deploy |
| A5 | Budget check atomic under concurrency | ⚠️ | **Open, BUG-035 (Low).** Bounded overshoot only |
| A6 | Queue safety: DLQ after 3 receives, SSE-SQS, alarm on any DLQ message | ✅ | CDK (`trail-jobs-dlq`, `trail-dlq-not-empty`); Phase 6 template check |

## 6. Dependency and supply chain (SECURITY §7)

| # | Measure | Status | Evidence |
|---|---|---|---|
| P1 | Python deps: no known vulnerabilities | ✅ | `pip-audit -r backend/requirements.lock` → "No known vulnerabilities found" (17:41) |
| P2 | npm deps: no known vulnerabilities | ✅ | `npm audit --omit=dev --prefix frontend` → "found 0 vulnerabilities" (17:41) |
| P3 | Locked, pinned dependencies; Lambda lock can't go stale | ✅ | `uv.lock`, `requirements.lock`, `package-lock.json`; CI "requirements.lock is up to date" step |
| P4 | Bundle rebuilt from the lock on every deploy | ✅ | `scripts/build_lambda_bundle.sh` via CDK local bundling |

## 7. Auth edge cases

| # | Measure | Status | Evidence |
|---|---|---|---|
| U1 | Password sign-in works (primary path, D5) | ✅ | `frontend/e2e/auth.spec.ts` (login, wrong password, reload, sign-out, redirect-back); James G1.3; prod demo video |
| U2 | Magic-link sign-in | ⚠️ | **Open, BUG-001 (Medium)**; secondary path, password login unaffected |
| U3 | Deleted accounts can't be resurrected by an old token | ✅ | Tombstone (BUG-007); `tests/api/test_me.py` delete tests |

## Open findings (all in `docs/BUGS.md`)
| ID | Severity | Finding |
|---|---|---|
| BUG-001 | Medium | Magic link fails ("expired or already used") |
| BUG-031 | Medium | No per-IP / per-minute rate limit |
| BUG-035 | Low | Non-atomic global budget check |
| BUG-038 | Low | `/privacy` page not built |

No Critical or High findings are open. Every fix made tonight is local and test-backed; production is unchanged.
