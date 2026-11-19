# Trail: Security, Privacy and Responsible AI

This doc is both the build spec for the controls and the evidence map for assignment 5.4 (Security, Testing and Responsible AI). Each control names the test that proves it.

## 1. Threat model (short)

| Asset | Threat | Primary control |
|---|---|---|
| A user's sources, cards, chats | Another user reads them (IDOR) | `user_id` from the JWT on every query; 404 on foreign IDs; two-user tests on every endpoint |
| The API | Unauthenticated access, token forgery | JWKS signature + `aud`/`iss`/`exp` checks; no auth bypass outside `ENV=test` |
| Internal network / cloud metadata | SSRF through "paste a URL" | SSRF guard (§3) |
| LLM behavior | Prompt injection inside saved content | Untrusted delimiters, output-only tools, schema validation, eval E8 |
| Budget | Abuse that runs up LLM spend | Per-user daily limits, global daily budget, per-IP rate limit |
| Secrets | Leak via git, logs or the client bundle | `.env` git-ignored and denied to agents; Secrets Manager; gitleaks in CI; only `VITE_` public values in the bundle |
| Supabase Data API | Direct table reads with the public anon key | Tables in the `app` schema with RLS enabled and no policies; verified by test |

## 2. Authentication and authorization

- **`auth.py`** (FastAPI dependency `get_current_user`):
  - Parse the Bearer token.
  - Fetch JWKS from `SUPABASE_URL/auth/v1/.well-known/jwks.json` (cache 10 min, refetch on unknown `kid`).
  - Verify the signature with the algorithm from the JWK, plus `exp`, `iss == SUPABASE_URL + "/auth/v1"` and `aud == "authenticated"`.
  - Reject tokens whose `role` is not `authenticated`.
- **Test mode:** `AUTH_TEST_MODE=true` is allowed only when `ENV=test`, and the app refuses to start otherwise. It verifies tokens signed by a test RSA key generated in `conftest.py`.
- **Demo account (6.2 grading):** an ordinary user created in the Supabase dashboard with a strong password. It gets the same per-user limits and isolation as everyone else, its credentials live only in the submission comments, and the password is rotated after grading. There's no public sign-up while Supabase uses its built-in email sender.
- **Repositories:** every repository method signature requires `user_id`, and there are no "get by id" methods without it. Code review rejects any query on a user-owned table that lacks a `user_id` filter.
- **Return 404 (not 403)** for resources owned by someone else, so IDs can't be enumerated.
- **Tests:** `tests/api/test_isolation.py` is parametrized over every route with a path ID. User B must get 404 for user A's source, chunk, concept, card, thread and report, and list endpoints must never return A's items.

## 3. SSRF-safe URL fetching (`pipeline/fetch.py`)

These rules have no exceptions. Each one has a unit test:
1. Allow only the `http` and `https` schemes. Reject userinfo in the URL (`user:pass@`). Allow only ports 80 and 443.
2. Resolve DNS **before** connecting. Reject the request if **any** resolved IP is private, loopback, link-local (including `169.254.169.254` and the ECS metadata range `169.254.170.2`), multicast, reserved, or IPv6 ULA/link-local. Use `ipaddress` checks (`is_private`, `is_loopback`, `is_link_local`, `is_reserved`, `is_multicast`).
3. Connect to the **resolved IP** with the original Host header and SNI. That blocks DNS-rebinding between the check and the connection. With `httpx` this means a custom transport, or re-checking the peer IP through the response's network stream. Implement and test one approach.
4. Follow at most 3 redirects, **re-running checks 1–3 on every hop**.
5. Timeouts are 5 s to connect and 15 s total. The response size cap is 5 MB (stream and abort). The content type must be `text/html`, `application/xhtml+xml` or `text/plain`.
6. Send the User-Agent `TrailBot/1.0 (+https://<app-domain>/bot)`. Respect `429` and `503` by failing with a friendly `fetch_blocked`.
7. Never return fetched bytes or error bodies to the client, only `error_code` and a friendly `status_detail`.

## 4. Input validation and output encoding

- Pydantic models on every request body enforce lengths: notes and transcripts ≤ 200k chars, questions ≤ 1,000, titles ≤ 300, goal title 3–200.
- URLs must be valid absolute URLs ≤ 2,048 chars. A YouTube URL is detected by host (`youtube.com`, `youtu.be`, `m.youtube.com`) and its video ID is parsed and validated (`[A-Za-z0-9_-]{11}`).
- The frontend renders AI and source text as **plain text** (React escaping). If Markdown rendering is added for tutor answers, use `react-markdown` without raw HTML (`skipHtml`), and add no `dangerouslySetInnerHTML` anywhere (enforced by an ESLint rule).
- **Export** returns JSON only and is generated server-side from the DB, so there is no CSV formula-injection surface. If CSV is ever added, prefix cells that start with `= + - @` with `'` (a lesson from Deal).

## 5. Transport, headers and CORS

- HTTPS everywhere: the API Gateway HTTP API endpoint (TLS by default) for the API, and Amplify Hosting for the web app.
- API Gateway stage throttling (20 rps, burst 40) sits in front of the app-level limits.
- Security headers middleware on the API: `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`.
- Amplify custom headers for the SPA: a CSP that allows `self`, the API origin and the Supabase origin; `frame-ancestors 'none'`.
- CORS uses an explicit origins list with `allow_credentials=false` (the Bearer token is not a cookie), allowed methods `GET, POST, PATCH, DELETE` and allowed headers `Authorization, Content-Type, Idempotency-Key`.

## 6. Secrets and configuration

| Secret | Local | Prod |
|---|---|---|
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | `.env` | Secrets Manager `trail/prod/app`, read by the Lambdas at cold start (`AWS_SECRET_ID`), never placed in Lambda env vars |
| `DATABASE_URL`, `DATABASE_URL_WORKER` | `.env` | Secrets Manager |
| `SUPABASE_SERVICE_ROLE_KEY` (account deletion only) | `.env` | Secrets Manager; used only in `services/account.py` |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | `.env` / `frontend/.env.local` | Amplify env vars (public by design) |

- Create **dedicated, revocable keys for Trail** with provider-side spend limits set, as James did for Deal.
- Add `gitleaks` to CI (`.github/workflows/ci.yml`). A pre-commit hook is optional.
- Logs never include tokens, API keys or full source text. Log only `source_id` and lengths.

## 7. Dependency and supply chain

- `uv lock` and `package-lock.json` are committed.
- CI runs `pip-audit` and `npm audit --audit-level=high` (informational at first, blocking from Phase 9 on).
- The Lambda bundle is rebuilt from `requirements.lock` on every Amplify deploy, so there are no long-lived images to patch.

## 8. Abuse and cost controls

See `AI_SPEC.md` §10. Tests cover the 429 behavior and the global-budget behavior (with the budget forced to 0).

## 9. Privacy and data handling

- **Data stored:** the user's email, their sources (text), derived data (chunks, embeddings, concepts, cards), reviews, chats and reports.
- **Shared with processors:** source chunks and questions go to Anthropic (generation) and OpenAI (embeddings) **only to process the user's own request**. Use API keys under the providers' standard API terms, under which API inputs are not used for training by default. James verifies the current terms before launch and links them in the privacy note.
- **User rights:** export everything (`GET /me/export`) and delete everything (`DELETE /me`, which hard-deletes the data and the auth user).
- **No PII is sent to the LLM beyond the user's own content.** Emails are never included in prompts.
- **Privacy note page** (`/privacy`, a static route) explains these points in plain language.

## 10. Responsible AI controls (for 5.4 and the lifecycle presentation)

| Principle | Control in Trail | Evidence |
|---|---|---|
| **Groundedness / honesty** | Tutor answers only from the user's sources, with validated citations or an explicit "not in your sources" | E1 (citation validity = 100%), E4 (refusal accuracy), E5 (faithfulness) |
| **Transparency** | "AI" badge on generated content; card backs show the evidence quote and source; citation drawer shows the passage | Playwright E2E asserts the badge and evidence are present |
| **Human agency** | Learner self-rates recall; can edit, merge or delete concepts and cards; edits are logged, never silently overwritten | API tests for edit flows; `user_edited` respected by canonicalization (unit test) |
| **Accuracy of claims about the learner** | Report numbers computed in SQL; narrative number guard | E3 (= 100%) |
| **Safety against manipulation** | Injection-resistant prompts; output-only tool use | E8 (0 successes) |
| **Privacy** | Per-user isolation, export/delete, minimal data sharing, no training use | Isolation tests; export/delete API tests |
| **Fairness / accessibility** | Plain-language definitions; WCAG AA contrast; keyboard review; map list-view alternative; no demographic data collected | axe-core check in Playwright on the main screens |
| **Wellbeing** | No streak-loss shaming; the daily new-card cap prevents review avalanches; the report tone is "warm, honest" | Copy review checklist in Phase 9 |
| **Accountability** | `llm_calls` audit log with prompt versions; corrections log; eval reports stored per prompt version | `evals/reports/summary.md` |

**Known limitations** (published on the About/Privacy page and in the presentation):
- Concept extraction can miss or over-split ideas, and the user can merge or delete them.
- Card answers are checked against an evidence quote, but the questions can still be imperfect.
- The tutor can only be as correct as the user's sources. If a source is wrong, Trail will faithfully cite a wrong claim.
- YouTube transcripts need to be pasted.
- English only.
