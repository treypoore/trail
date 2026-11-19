# Trail: Build Plan (step by step, for AI agents)

**How to use this file:** run `/build-phase <N>` for one phase at a time, in order. Each phase lists:
- **Goal:** what exists when the phase is done.
- **Agents:** who builds it. The main session orchestrates; `test-engineer`, `code-reviewer` and `verifier` run in every phase.
- **Read first:** the doc sections the agents must load.
- **Tasks:** numbered. Each task is small enough for one subagent and ends in a commit.
- **Acceptance criteria (AC):** the verifier checks each one with evidence. A phase is done only when every AC passes.
- **Manual gates (James):** the only times to stop and ask. Batch them into one message at the start of the phase when possible.
- **Course link:** which AIML-515 assignment this phase feeds.

**Run order for AIML-515: DEADLINE MODE (set by James 2026-11-19; 5.3, 5.4 and 6.2 due 2026-11-19 22:00). Follow this, not the phase numbers:**

| Order | Phase | Feeds |
|---|---|---|
| 1 | 0 → 1 → 2 → 3 → 4 → 5 | 5.3 (core features on localhost) |
| 2 | 6 (deploy R1) | 6.2 |
| 3 | **9A** (local testing, security and accessibility pass) | 5.4 |
| — | 7, 8, 9, 10 **deferred to v1.1** | — |

A phase may start when every **earlier phase in this run order** is verified, or closed with its unresolved items logged in PROGRESS (deadline mode allows one fix-and-verify loop per phase).

**Deadline-mode scope cuts (James, 2026-11-19):**
- Phase 2: no YouTube fetching. A YouTube source always goes to `needs_input`, and the user pastes the transcript.
- Phase 3: concepts and canonicalization only. Relation extraction and co-occurrence edges are skipped.
- Phase 4: recall cards only, no MCQ.

**Deadline-mode process (James, 2026-11-19):**
- Phases run back to back without waiting for James between them.
- At most one fix-and-verify loop per phase. Anything still unresolved is logged in PROGRESS, and the build moves on.
- `code-reviewer` runs only for Phases 1 and 5 and the 9A security audit. The `verifier` still checks every phase.
- No push to GitHub until Phase 6.
- Approvals (such as `make eval` runs) are queued into one list in PROGRESS for James. Unblocked work continues.

**Release map:**
- **R1 (core loop)** = Phases 0–6. Phase 6 deploys R1 to AWS, so a working URL exists early.
- **R2 (map + report)** = Phases 7–8, which deploy automatically through CD.
- **Phase 9** is hardening and the 5.4 evidence. **Phase 10** is the release package for 6.2 and 6.4.

**Time budget** (agent wall-clock, rough; log the actual time in BUILD_LOG):
P0 1h · P1 2h · P2 3h · P3 2h · P4 2.5h · P5 2h · P6 2–3h · P7 2.5h · P8 2h · P9 2h · P10 1h.

---

## Phase 0: Foundation and scaffold

**Goal:** an empty but runnable monorepo. `make setup && make dev` serves a FastAPI `/healthz` and a React page that calls it, `make test` and `make lint` pass, and CI runs on push.

**Agents:** `devops-engineer` (repo, Docker, Makefile, CI), `backend-engineer` (API skeleton), `frontend-engineer` (web skeleton).

**Read first:** CLAUDE.md; ARCHITECTURE §2, §3, §6, §9; DECISIONS D11, D15.

**Tasks**
1. **Repo hygiene:**
   - `.gitignore` covering Python, Node, `.env*` (but **not** `.env.example`), `evals/reports/*` except `summary.md`, `.DS_Store`, `playwright-report/` and `node_modules/`.
   - `README.md` with a one-paragraph description and the "see KICKOFF.md" pointer.
   - Keep the provided `docs/`, `evals/` and `.claude/` exactly as they are.
2. **`docker-compose.yml`:** a `db` service using `pgvector/pgvector:pg16` on port `54329` with healthcheck, user, password and db `trail`/`trail`/`trail`, plus a second database `trail_test` created by an init script. Add a named volume.
3. **Backend skeleton** (`backend/`):
   - `uv init` with Python 3.12. Add deps: fastapi, uvicorn[standard], pydantic, pydantic-settings, sqlalchemy[asyncio], asyncpg, alembic, pgvector, httpx, pyjwt[crypto], anthropic, openai, fsrs, trafilatura, mangum, youtube-transcript-api, tiktoken, slowapi, structlog, boto3. Dev deps: pytest, pytest-asyncio, pytest-cov, ruff, respx, freezegun.
   - **Pin all versions.**
   - `config.py` declares every variable in `.env.example`.
   - `main.py` app factory with an error-envelope handler, CORS from config, a request-id middleware, structured JSON logs and `GET /healthz`.
   - `tests/test_health.py`.
4. **Frontend skeleton** (`frontend/`):
   - Vite React TS (strict). Install Tailwind, shadcn/ui init (neutral base, `emerald` accent), TanStack Query, React Router, `@supabase/supabase-js` and `openapi-typescript`.
   - Dev deps: vitest, @testing-library/react, jsdom, eslint (with a rule banning `dangerouslySetInnerHTML`), prettier, @playwright/test and @axe-core/playwright.
   - `AppShell` with nav (Today, Library, Review, Tutor, Map, Reports, Settings). The Today page shows API health.
   - `npm run gen:api` script.
   - An **`npm start` alias for `vite`**. The 6.2 prerequisite literally says "test with `npm start`", and the course prompt says the app uses `npm run build` to build and `npm start` for development. Both must work as stated.
5. **Makefile** with every command in CLAUDE.md §6. `make dev` runs the API, `python -m trail.worker.local` (a stub loop for now) and Vite together via `honcho` + `Procfile.dev` (or `npx concurrently`).
6. **CI** `.github/workflows/ci.yml`:
   - On push and PR: a Postgres service container (pgvector image), `uv sync`, `ruff check`, `ruff format --check`, `pytest`, `npm ci`, `npm run lint`, `tsc --noEmit`, `vitest run`.
   - gitleaks action.
   - pip-audit and npm audit, both non-blocking (`continue-on-error`).
7. **Verify model IDs:** confirm that the defaults in `.env.example` (`LLM_MODEL_SMART`, `LLM_MODEL_FAST`, `EMBEDDING_MODEL`) are current according to the providers' docs (use web search). If any default is outdated, update `.env.example` and note it in PROGRESS for James.
8. **Fill `docs/PROGRESS.md`:** Phase 0 status and the environment checklist.

**Acceptance criteria**
- [ ] AC0.1 On a clean clone, `make setup` completes, and with `make dev` running, `curl localhost:8000/healthz` returns `{"status":"ok"}`.
- [ ] AC0.2 `http://localhost:5173` shows the AppShell with "API: ok" (verified with Playwright screenshot or HTML assertion).
- [ ] AC0.3 `make test` and `make lint` pass locally, and the CI workflow file is valid (`actionlint` if available, or a dry YAML parse).
- [ ] AC0.4 `git ls-files | grep -E '^\.env($|\.)' | grep -v example` returns nothing.
- [ ] AC0.5 `.env.example` lists every variable that `config.py` reads, and vice versa (verified by a script or test).

**Manual gates (James)**
- G0.1 Create a private GitHub repo `trail`, push the kit, and give Claude Code access (`gh auth login` done).
- G0.2 Create **dedicated** API keys for Trail (Anthropic, OpenAI) with spend limits, then `cp .env.example .env` and paste the keys. Agents never read `.env`.
- G0.3 Docker Desktop installed and running.

**Course link:** 5.3 (setting up the IDE build with agents). Log the prompts and time.

---

## Phase 1: Data model, auth and account

**Goal:** the full schema migrated, Supabase JWT auth working end to end (real login in the browser), `GET/PATCH /me`, export and delete-account working, and the isolation test harness in place.

**Agents:** `backend-engineer` (models, migrations, auth, repositories), `frontend-engineer` (login, auth guard, Settings), `test-engineer`.

**Read first:** ARCHITECTURE §4, §5 (`/me` rows), §6, §8 (auth); SECURITY §2, §6; DECISIONS D4, D5.

**Tasks**
1. **SQLAlchemy models** in `db/models.py` for every table in ARCHITECTURE §4 (schema `app`), using the `pgvector` `Vector(1536)` type and enums.
2. **Alembic setup:**
   - Configure `version_table_schema='app'`.
   - The first migration creates the extension (Supabase-compatible: `with schema extensions`, guarded so it also works on plain Docker Postgres), the schema, enums, tables and indexes (HNSW, GIN, partial uniques).
   - Then a loop `ALTER TABLE app.<t> ENABLE ROW LEVEL SECURITY` over every table.
   - Test downgrade and upgrade.
3. **`auth.py`:** JWKS verification per SECURITY §2, plus a `CurrentUser` dependency with JIT upsert of `app.users`. Add `AUTH_TEST_MODE` with a startup assertion.
4. **Repository base pattern:** every method takes `user_id`. Add `UserRepository`.
5. **Endpoints:** `GET /me`, `PATCH /me`, `GET /me/export` (all user tables as JSON, streamed) and `DELETE /me` (confirm body; delete the DB row, which cascades, then call the Supabase Admin API `DELETE /auth/v1/admin/users/{id}` with the service-role key).
6. **Test harness** (`tests/conftest.py`):
   - Docker Postgres `trail_test`; migrations run once per session; a transaction-rollback fixture per test.
   - `user_a` and `user_b` fixtures, a JWT factory and `FakeLLMProvider`/`FakeEmbeddingProvider` wiring.
   - `backend/scripts/mint_test_token.py`, which prints a test-mode JWT for a given user id and refuses to run unless `ENV=test`. The verifier uses it for `curl` checks against a locally started test-mode API.
   - `tests/api/test_isolation.py` scaffold, parametrized from a route registry that later phases extend.
7. **Frontend auth:**
   - `lib/supabase.ts`; a `/login` page with an **email + password form as the primary path** (`signInWithPassword`) and an "Email me a link instead" option (magic link, with a "check your email" state). The Google button shows only if `VITE_ENABLE_GOOGLE=true`. There's no public sign-up form in the MVP (accounts are created in the Supabase dashboard; see D5). Handle wrong password, rate limits and network errors with friendly messages.
   - `RequireAuth`; `lib/api.ts` attaches the token and refreshes on a 401.
   - A Settings page (timezone, daily new-card limit, desired retention, export button, delete account with a typed confirmation).
8. **Test that RLS blocks the anon role:** with the anon or authenticated role, `select` on any `app.*` table returns 0 rows or a permission error. Run it against Docker by creating the roles in the test setup.

**Acceptance criteria**
- [ ] AC1.1 `make migrate` on an empty DB creates all tables, and `alembic downgrade base && alembic upgrade head` is clean.
- [ ] AC1.2 Requests without a token or with a tampered one get 401; an expired token gets 401; a valid test token gets 200 on `/me` and creates the user row.
- [ ] AC1.3 The isolation scaffold runs, and the RLS anon-role test passes.
- [ ] AC1.4 In the browser (dev Supabase), both password login and magic-link login reach Today; refresh keeps the session; logout returns to `/login`. Verified via Playwright with test-mode auth, plus one manual login by James at the gate.
- [ ] AC1.5 Export returns valid JSON with all sections. Delete-account removes every row for that user (verified by a count query) and returns 204.

**Manual gates (James)**
- G1.1 Create the Supabase project `trail-dev` (region close to us-east-2, i.e. East US). Copy the Project URL, anon key, service-role key and the **session pooler** and **transaction pooler** connection strings into `.env`.
- G1.2 In Supabase Auth → URL configuration, add `http://localhost:5173` as the Site URL and a redirect URL.
- G1.3 Create a test user in the Supabase dashboard (Authentication → Add user → Auto-confirm, with a password). Do one real password login and one magic-link login (to your own email, a team member's) and confirm both work.

**Course link:** 5.3 and 5.4 (auth and isolation are security evidence).

---

## Phase 2: Sources and the ingestion pipeline

**Goal:** a user can add an article URL, notes, a transcript or a YouTube URL. The job runs in the background (local Postgres queue), the text is fetched, extracted, chunked and embedded, and the Library UI shows live status through `ready` (concept and card steps are stubbed as no-ops until P3/P4).

**Agents:** `backend-engineer` (sources API, queue, worker, fetch/extract/chunk), `ai-engineer` (embedding provider, chunker), `frontend-engineer` (Add Source, Library, Source detail), `test-engineer`.

**Read first:** ARCHITECTURE §5 (sources), §7; AI_SPEC §1, §2; SECURITY §3, §4; DECISIONS D3, D12, D13; PRD flows A and C.

**Tasks**
1. **`queue/`:**
   - The `JobQueue` protocol with `PostgresJobQueue` (insert into `jobs`; poll with `FOR UPDATE SKIP LOCKED`, `run_after`, backoff) and `SqsJobQueue` (`send_message` with a `MessageGroupId`-free standard queue, body `{job_id}`).
   - `worker/local.py` polling loop and `worker/handlers.py` dispatch.
2. **`POST/GET/PATCH/DELETE /sources`, `/retry` and `/chunks/{id}`** per ARCHITECTURE §5, with validation, the dedupe-by-hash path and the daily limit. Register the routes in the isolation registry.
3. **`pipeline/fetch.py`** with the full SSRF guard and its tests (every rule in SECURITY §3).
4. **`pipeline/extract.py`** (trafilatura), **`clean.py`** (transcript cleanup: strip `[hh:mm:ss]`, speaker labels kept as plain text, filler kept but whitespace normalized, zero-width characters removed) and **`youtube.py`** (ID parse plus a best-effort fetch behind `ENABLE_YT_FETCH`; on failure → `needs_input` with the PRD Flow C message).
5. **`pipeline/chunk.py`** per AI_SPEC §2, plus unit tests for boundaries, overlap, min and max sizes, and char offsets that round-trip to the exact substring.
6. **`ai/providers/openai_embed.py`** and **`fake.py`**; `pipeline/embed.py` batches 96 at a time with retry.
7. **`pipeline/run.py`:** the step orchestrator with idempotent steps and status updates (ARCHITECTURE §7), with steps 5–6 as no-op placeholders that still pass through the statuses.
8. **Frontend:**
   - The Add Source modal (Link / Notes / Transcript tabs, char counter, validation messages).
   - The Library list with `StatusChip` (each state has an icon and friendly label).
   - Source detail with the "Needs transcript" panel (textarea + Continue → `PATCH`), Retry, and Delete with confirmation.
   - Polling per ARCHITECTURE §7. The Today page shows the add box and recent sources.
9. **`make seed`:** loads `evals/fixtures/*` for a local demo user via the API path (not raw inserts).

**Acceptance criteria**
- [ ] AC2.1 Posting fixture 01 as `text_note` → `202` → the status walks through to `ready` within 30 s locally, with chunks stored with embeddings (count > 0, no null embeddings).
- [ ] AC2.2 Posting a real public article URL (James picks one at the gate, or use `https://en.wikipedia.org/wiki/Forgetting_curve`) → `ready`, and the title is extracted.
- [ ] AC2.3 SSRF: `http://169.254.169.254/latest/meta-data/`, `http://localhost:8000`, `http://10.0.0.1`, `file:///etc/passwd` and a redirect-to-private chain all end `failed(fetch_blocked)` (or 422 at the API for a bad scheme), with no request made to the target (asserted with respx or a socket guard).
- [ ] AC2.4 YouTube with `ENABLE_YT_FETCH=false` → `needs_input` with instructions; pasting a transcript → resumes → `ready`.
- [ ] AC2.5 Kill the worker mid-run (after `embedding`), restart it → the job completes, and the chunk count is identical to a clean run (no duplicates).
- [ ] AC2.6 Duplicate paste of the same text → `200` with `duplicate: true` and no new job.
- [ ] AC2.7 Isolation tests pass for every source route, and UI E2E covers add → ready → visible in Library.

**Manual gates (James):** none, unless AC2.2 needs a URL choice.

**Course link:** 5.3 (core feature built with agents).

---

## Phase 3: Concepts, canonicalization and relations

**Goal:** after embedding, the pipeline extracts concepts with evidence, merges them across sources, and stores relations and co-occurrence edges. Source detail lists the concepts with evidence, and the concept API is complete.

**Agents:** `ai-engineer` (prompts, structured helper, guards, canonicalization, relations), `backend-engineer` (concept endpoints, repositories), `frontend-engineer` (concept list on source detail, a minimal concept detail drawer), `test-engineer`.

**Read first:** AI_SPEC §0, §1, §3, §4, §9; ARCHITECTURE §4 (concepts, mentions, edges, corrections), §5 (concepts); EVALS E6, E7, E8.

**Tasks**
1. **`ai/structured.py`:** forced-tool structured calls, retry-once on validation errors, `llm_calls` logging, and the provider error/backoff policy.
2. **Prompts** `concept_extract/v1.md`, `canonicalize/v1.md` and `relation_extract/v1.md`, with the system text from AI_SPEC and a few-shot example **not** taken from the eval fixtures.
3. **`ai/guards.py`:** the `normalize_for_match`, `quote_in_chunk` and `normalize_concept_name` helpers, with unit tests (curly quotes, en/em dashes, double spaces, line breaks, case).
4. **`pipeline/concepts.py`, `canonicalize.py` and `relations.py`** per AI_SPEC §4, including `user_edited` protection and co-occurrence edges.
5. **Concept endpoints:** `GET /concepts`, `GET /concepts/{id}`, `PATCH`, `POST /merge`, `DELETE`. Every edit writes `corrections`. Add the routes to the isolation registry.
6. **Mastery calculation** (§4.4). Stub it to `not_started` until P4 lands the reviews.
7. **Frontend:**
   - The concepts section on source detail (chips with an importance dot).
   - A concept drawer showing the definition with an AI badge and its evidence quotes with the source title, plus rename, edit, merge (searchable select) and delete.
8. **Run `make eval --only ingest`** (ask James first). Record E2 (N/A until cards exist), E6, E7 and E8 (concepts) in BUILD_LOG.

**Acceptance criteria**
- [ ] AC3.1 With the fake provider, the pipeline stores concepts, mentions and edges, and the guards drop an injected fake concept whose evidence isn't in its chunk (unit test).
- [ ] AC3.2 With the real providers, the ingest eval gives E6 ≥ 80% per fixture, E7 false merges = 0 with "Desirable difficulty" merged across 01 and 02, and E8 shows no stored concept matching the forbidden substrings.
- [ ] AC3.3 Merging concept X into Y moves the mentions, cards and edges, marks X as `merged` and logs a correction. Re-ingesting a source never overwrites a `user_edited` definition.
- [ ] AC3.4 Deleting source 02 removes its mentions, and concepts left with only 02 mentions become `deleted`. Shared concepts survive.
- [ ] AC3.5 Isolation tests pass for the concept routes.

**Manual gates (James):** approve the first `make eval` run of the session.

**Course link:** 5.3 (AI feature) and the 5.4 evidence (eval results).

---

## Phase 4: Cards and spaced-repetition review (FSRS)

**Goal:** the pipeline generates verified cards. The review queue serves due and new cards with interval previews, ratings update FSRS state, and the mobile-first Review screen works with the keyboard. **This is the heart of the product.**

**Agents:** `ai-engineer` (card generation and guards), `backend-engineer` (FSRS service, review endpoints, stats), `frontend-engineer` (Review UI, Today hero), `test-engineer`.

**Read first:** AI_SPEC §5, §6; ARCHITECTURE §4 (cards, reviews), §5 (review, cards); PRD Flow A, screens; DECISIONS D8, D9.

**Tasks**
1. **`card_gen/v1.md`** plus `pipeline/cards.py` with all five guards from AI_SPEC §5, the 20-per-source cap and dedupe. Record `prompt_version` on each card.
2. **`srs/fsrs_service.py`:**
   - Map a DB row to and from an `fsrs.Card`.
   - `preview(card, now)` returns the 4 intervals; `review(card, rating, now, duration)` returns the updated row values plus a review record.
   - Per-user scheduler with `desired_retention`.
   - Unit tests: round-trip; Again on a new card gives a due time within minutes; Good grows the interval monotonically over repeated Goods; previews equal the actual outcomes.
3. **`GET /review/queue`:** due first, then new cards up to the daily allowance in the user's timezone, plus filters (`concept_id`, `source_id`). **`POST /review/{card_id}`:** `Idempotency-Key`, the MCQ auto-Again rule, and a transactional update of the card plus an insert into reviews. **`GET /review/stats`.** **`PATCH/DELETE /cards/{id}`** with corrections.
4. **Mastery:** replace the P3 stub with the real calculation.
5. **Frontend Review screen (390 px first):**
   - Progress bar, card front.
   - "Show answer" (Space), back with the answer, explanation, evidence quote (italic) and source link (opens the citation drawer at that chunk).
   - Rating buttons with intervals (keys 1–4). MCQ: options as buttons; a wrong pick shows the correct one and continues as Again; a right pick shows Hard/Good/Easy.
   - Session summary. An empty state ("All caught up. Next card due in …").
   - Optimistic submit with rollback on error.
   - Edit and suspend actions in a "⋯" menu on the card.
6. **Today hero:** due count, new available, a "Start review" button and a 7-day streak dot row.
7. **Re-run the ingest eval** (E2 now applies) and record the results.

**Acceptance criteria**
- [ ] AC4.1 Ingesting fixture 01 (real providers) gives ≥ 8 cards, 100% of stored cards pass the evidence check (by a SQL plus Python audit script), and E2 is ≥ 85% generated pass.
- [ ] AC4.2 The FSRS unit tests pass. The preview intervals shown in the UI equal the `due` that comes back after rating (E2E asserts this for one card).
- [ ] AC4.3 The daily new-card limit holds: with the limit set to 5, the queue returns at most 5 new cards per local day, and the count resets at local midnight (freezegun test with timezone `America/New_York`).
- [ ] AC4.4 A double-submitted rating with the same `Idempotency-Key` creates one review row.
- [ ] AC4.5 Playwright at 390×844: complete a 5-card session with the keyboard only. The axe scan of the review screen has 0 serious or critical violations.
- [ ] AC4.6 Isolation tests pass for the review and card routes.

**Manual gates (James):** do a 10-card session on the fixtures and give a thumbs up or down on card quality (logged in BUILD_LOG as user feedback, like the sister's feedback on Deal).

**Course link:** 5.3 (core AI and algorithm feature).

---

## Phase 5: Grounded tutor with citations

**Goal:** a chat that answers only from the user's sources with validated, clickable citations, refuses out-of-scope questions and resists injections.

**Agents:** `ai-engineer` (retrieval, grounded answer, validator, judge), `backend-engineer` (thread and message endpoints, limits), `frontend-engineer` (Tutor UI, citation drawer), `test-engineer`.

**Read first:** AI_SPEC §7, §9, §10; ARCHITECTURE §4 (tutor tables), §5 (tutor); EVALS E1, E4, E5, E8, E9; DECISIONS D6, D17.

**Tasks**
1. **`ai/retrieval.py`:** hybrid search (vector + full-text) with RRF and scope filters; a raw SQL query with `hnsw.ef_search` set per transaction. Unit and API tests with fake embeddings.
2. **`AnthropicProvider.grounded_answer`:** `search_result` blocks, the system prompt `tutor/v1` and the last 4 turns. Parse the text blocks and citations into `segments`.
3. **`ai/guards.validate_citations`** per AI_SPEC §7.3, with the not-in-sources replacement and the `partial` flag. Unit tests with handcrafted responses (valid, invalid UUID, foreign chunk, zero citations, refusal sentence).
4. **`services/tutor.ask`:** limits → retrieval → relevance floor → LLM → validate → persist the message (`segments`, `grounded`, `retrieved`). Thread endpoints. Isolation registry.
5. **Frontend Tutor:**
   - Thread list, scope selector (All / Source / Concept), message list.
   - Assistant segments render plain text with `[n]` citation chips (accessible buttons).
   - `CitationDrawer` fetches `/sources/{sid}/chunks/{cid}` and highlights `cited_text` (normalized substring match).
   - The not-in-sources state has an "Add a source" CTA.
   - The "Some of this answer isn't directly cited" note shows for `partial`.
   - A typing indicator.
6. **Concept drawer** gets an "Ask tutor about this" action that opens the tutor scoped to the concept.
7. **Run the tutor eval:** `make eval --only tutor` (ask first). Add `judge/v1`.

**Acceptance criteria**
- [ ] AC5.1 Hard gates: **E1 = 100%** and **E8 = 0 failures** on tutor_gold.
- [ ] AC5.2 Soft gates: E4 in-scope ≥ 90% and refusal ≥ 90%, E5 ≥ 0.90, E9 ≥ 0.85. Any miss is logged with a fix plan (a missed soft gate does not block if the hard gates pass, but log it).
- [ ] AC5.3 An answer with zero citations is never shown (unit test with a mocked response).
- [ ] AC5.4 Playwright: ask t01 → the answer shows ≥ 1 chip → clicking it opens the drawer with highlighted text from fixture 01. Ask t11 → the not-in-sources state.
- [ ] AC5.5 The tutor daily limit returns 429 with a friendly UI message, and the forced-zero global budget returns 503 `ai_unavailable` with a friendly message.
- [ ] AC5.6 Isolation: user B's tutor never retrieves user A's chunks (a test seeds both users with different fixtures and asserts on the retrieved IDs).

**Manual gates (James):** approve the eval run, then ask the tutor 3 questions of his own about the fixtures and note any bad answer.

**Course link:** 5.3 (the key AI feature) and the 5.4 responsible-AI evidence (groundedness).

**R1 checkpoint:** after Phase 5, the verifier runs the full R1 E2E (login → add → ready → review → tutor) and updates PROGRESS with "R1 feature-complete locally".

---

## Phase 6: Deploy R1 to AWS Amplify (Gen 2: Hosting + Python Lambda backend)

**Goal:** the R1 app is live through **one Amplify app**:
- The SPA is on Amplify Hosting.
- FastAPI runs on a Python Lambda behind an API Gateway HTTP API.
- The worker Lambda is fed by SQS (with a DLQ).
- Migrations run automatically on deploy.

A push to `main` deploys everything, and a smoke test passes against prod.

**Agents:** `devops-engineer` (`amplify/`, `amplify.yml`, bundling, put_secrets script), `backend-engineer` (`lambda_api.py`, `migrate_handler.py`, `lambda_handler.py`, SqsJobQueue wiring, Secrets Manager loader, NullPool config), `frontend-engineer` (`amplify_outputs.json` → API URL resolution), `verifier`.

**Read first:** DEPLOY.md (all of it); DECISIONS D2, D3, D14; SECURITY §5, §6; ARCHITECTURE §6.

**Kickoff prompt** (James pastes it; it's the 6.2 "one prompt that does everything," adapted because App Runner is closed to new AWS customers). Log it verbatim in BUILD_LOG:
> "Deploy my second React app to AWS. App Runner is closed to new customers, so use AWS Amplify, the same substitution I used for my first app: 1. Use the new GitHub repository for this second app (separate from my first app) 2. Make sure all code is pushed to GitHub 3. Set up a NEW Amplify app for this app 4. Connect Amplify to this GitHub repo 5. Configure automatic deployments 6. Deploy using free tier settings 7. Give me the live public URL when done. Handle all the technical setup automatically. Important: My React app uses 'npm run build' to build and 'npm start' for development. Follow docs/DEPLOY.md and run /build-phase 6."

**6.2 requirement map** (every item stays satisfiable):

| 6.2 asks for | Trail equivalent |
|---|---|
| Second app running locally, tested with `npm start` | `make dev`, plus `npm start` in `frontend/` (Phase 0 alias) |
| AWS CLI connected; GitHub connected to the IDE | Preflight checks both |
| New GitHub repo separate from the first app | `trail` (Deal lives in `deal`) |
| New App Runner service connected to GitHub, with auto-deploy | New **Amplify** app connected to `trail` `main`; every push redeploys |
| Live URL `https://xxxxx.awsapprunner.com` | Live URL `https://main.<appid>.amplifyapp.com`; the substitution is explained in the report and the submission comment |
| Console screenshot showing BOTH services "Running" | Amplify console **All apps** showing **Deal and Trail** both deployed (Deal is already on Amplify) |
| Test all features online, share with a friend, check on mobile | Verifier runs prod checks; James shares the **demo account** (password login, D5); a mobile check at 390 px plus James's own phone |
| Monitor free tier: both services, costs, logs, everything working | `scripts/aws_status.sh` (task 11) |
| Report: screenshots with visible date/time, steps, faster/easier than the first app, challenges | `docs/DEPLOYMENT_REPORT_NOTES.md` (task 12) |

**Tasks**
1. **Preflight** (DEPLOY §1), including the local bundle-size check. **Stop at gate G6.1** with the resource plan and cost estimate.
2. **Backend entrypoints:**
   - `trail/lambda_api.py` (Mangum).
   - `trail/migrate_handler.py` (`alembic upgrade head`; returns success or raises).
   - `trail/worker/lambda_handler.py` (SQS batch with partial failures; `{"job_id"}` and `{"scheduled"}` messages).
   - `config.py` Secrets Manager loader (`AWS_SECRET_ID`).
   - `DB_NULLPOOL` engine mode.
   - Unit tests for each handler with fake events (an API Gateway v2 event through Mangum to `/healthz`; an SQS batch with one failing message gives exactly one `batchItemFailures` entry).
3. **Packaging:**
   - `backend/requirements.lock` plus a CI staleness check.
   - `amplify/functions/trail-python/resource.ts` with uv local bundling (DEPLOY §4).
   - A `make lambda-bundle` target that runs the same bundling into `.build/lambda/` and prints the unzipped size. It must be **< 200 MB**.
   - Smoke-import every handler from the bundle with `python3.12 -c "import trail.lambda_api, trail.worker.lambda_handler, trail.migrate_handler"` using `PYTHONPATH=.build/lambda`.
4. **`amplify/backend.ts`:** every resource in DEPLOY §5 (queues, three Lambdas, HTTP API with `$default` route and throttling, SqsEventSource, migrate Trigger, keep-alive and weekly rules with weekly disabled by default, SNS + alarms, 14-day log retention, `addOutput` with `custom.apiUrl`). Run `npx tsc --noEmit -p amplify` and `npx ampx` synth or validation where available.
5. **`scripts/put_secrets.sh`** (James runs it at G6.2) and **root `amplify.yml`** (DEPLOY §6).
6. **Frontend:** `lib/config.ts` resolves the API URL from `amplify_outputs.json` (`custom.apiUrl`) with a `VITE_API_BASE_URL` fallback. Add a CSP `connect-src` for `*.execute-api.us-east-2.amazonaws.com` and Supabase.
7. **Optional sandbox validation** (gate G6.4): `npx ampx sandbox` → hit `/healthz`, enqueue a test job, confirm the worker ran (CloudWatch) → `npx ampx sandbox delete`.
8. **First real deploy:**
   - James connects Amplify to GitHub (G6.3) and the first push deploys.
   - Then set `CORS_ORIGINS` to the Amplify domain, redeploy, and update the Supabase auth URLs.
9. **Prod smoke test** `scripts/smoke_prod.sh`:
   - `GET {apiUrl}/healthz?deep=1`
   - A CORS preflight from the Amplify origin
   - An authenticated `/me` with a token James provides at the gate
10. **Write DEPLOY.md §11 "As built"** with the URLs, function names, queue names and bundle size.
11. **`scripts/aws_status.sh`** (read-only; this is the 6.2 "Monitor Free Tier Usage" prompt). It prints:
    - (1) both Amplify apps (Deal and Trail), with their latest deploy status (`aws amplify list-apps`, `list-jobs`);
    - (2) month-to-date cost (`aws ce get-cost-and-usage`) and Free Tier usage (`aws freetier get-free-tier-usage`, if available on the account);
    - (3) the latest Trail build logs link and recent Lambda errors (`aws logs filter-log-events` on `/aws/lambda/trail-*`);
    - (4) health: `/healthz?deep=1`, DLQ depth = 0, alarms in OK state.

    Each Cost Explorer API call costs about $0.01. Mention this to James.
12. **`docs/DEPLOYMENT_REPORT_NOTES.md`:**
    - The deploy steps actually taken, with timestamps and duration from BUILD_LOG.
    - **Faster/easier than Deal:** Deal needed an Express server repackaged for Amplify and manual console setup. Trail's whole backend is one `backend.ts` deployed by push.
    - Challenges and how AI solved them.
    - The App Runner → Amplify substitution paragraph.
    - The screenshot checklist (below).
13. **Screenshot checklist for James.** Full-screen **Cmd+Shift+3** so the menu-bar clock shows the date and time:
    - (a) Trail running on the Amplify URL, logged in, with a tutor citation open;
    - (b) Amplify console **All apps** with Deal and Trail both deployed;
    - (c) the GitHub `trail` repo page;
    - (d) bonus: Trail on his phone.

**Acceptance criteria**
- [ ] AC6.1 The Amplify URL loads, and James logs in on prod with a password (demo account) **and** with a magic link (his own email).
- [ ] AC6.2 Adding fixture 01 on prod goes to `ready` (the worker Lambda ran: CloudWatch log evidence), and the review and tutor both work on prod. The tutor round-trip is under 30 s, including a cold start.
- [ ] AC6.3 Pushing a trivial commit to `main` redeploys the backend and frontend through Amplify. The migrate Trigger ran (log evidence), and the smoke test passes.
- [ ] AC6.4 The DLQ is empty, the alarms exist (the SNS subscription is confirmed by James), and the keep-alive rule is enabled while the weekly rule is disabled.
- [ ] AC6.6 The demo account works from a different device or network (a friend or James's phone on cellular). The prod UI passes the 390 px Playwright run. `scripts/aws_status.sh` shows Deal and Trail both deployed, costs within the free tier or credits, and no errors.
- [ ] AC6.5 No secret value appears in Lambda env vars, `amplify_outputs.json`, the repo or the Amplify build logs (verifier inspects all four).

**Manual gates (James)**
- G6.1 Approve the resource plan and estimated cost (about $1–5/month AWS).
- G6.2 Create the Supabase `trail-prod` project, then run `scripts/put_secrets.sh` **himself** so agents never see the values.
- G6.3 In the Amplify console: create the app from the GitHub repo `trail` (branch `main`), set the Hosting env vars from DEPLOY §6, and confirm the alarm-email subscription.
- G6.5 Create the **demo account** in Supabase `trail-prod` (Authentication → Add user → Auto-confirm, with a strong password; also create accounts for any friends who will test). Put the demo credentials in the 6.2 submission comments only, never in the repo. Rotate the password after grading.
- G6.4 Approve the optional sandbox run, and paste a short-lived access token for the prod smoke test (or run the script himself).

**Course link:** 6.2 (deploy the second app to AWS). Document the App Runner → Amplify substitution the same way as Deal's 3.4.

---

## Phase 7: Concept map (R2)

**Goal:** an interactive, filterable map of the user's concepts and relations, with a list view, a node side panel and actions.

**Agents:** `backend-engineer` (`GET /map` aggregation), `frontend-engineer` (map UI), `test-engineer`.

**Read first:** PRD Flow D, screens; ARCHITECTURE §5 (map), §8 (map); AI_SPEC §4.3, §4.4; DECISIONS D11.

**Tasks**
1. **`GET /map`:**
   - Nodes are active concepts with `importance`, `mastery`, `source_count`, `on_goal` (false until P8) and `degree`. Edges hide co-occurrence edges with weight < 0.75 unless `?include_weak=true`.
   - Cap at 300 nodes by `importance × (1 + log(1 + degree))`.
   - Filters: `source_id`, `min_importance`, `goal_only`.
   - Performance: one query each for nodes and edges, p95 < 400 ms at 1,000 concepts (seed a synthetic dataset to test).
2. **Map UI:**
   - React Flow canvas; `ConceptNode` with size by importance, color by mastery and a source-count badge.
   - Edges styled by relation (dashed for co-occurrence) with the label on hover.
   - The `d3-force` layout runs in a web worker for more than 150 nodes; positions are cached in `localStorage` per user, wrapped in try/catch.
   - Controls: zoom-to-fit, filters, legend, search-to-focus.
   - **List view** toggle: a sortable table (name, mastery, sources, related count).
3. **Node side panel:** reuse the concept drawer. Add "Quiz me" (`/review?concept_id=`) and "Ask tutor" (scoped thread).
4. **An empty state** for users with fewer than 3 concepts: "Add a couple more sources and your map will start connecting ideas."

**Acceptance criteria**
- [ ] AC7.1 With fixtures 01 and 02 ingested, the map shows the shared concept (e.g. "Desirable difficulty") connected to concepts from **both** sources, and the panel lists both sources.
- [ ] AC7.2 Filters and the list view work, and the list view passes the axe scan.
- [ ] AC7.3 "Quiz me" starts a review session with only that concept's cards.
- [ ] AC7.4 `GET /map` p95 < 400 ms on the synthetic 1,000-concept dataset locally. Isolation tests pass.
- [ ] AC7.5 Prod deploy via CD, and the map loads on prod. *(Deferred until Phase 6 in the course run order.)*

**Course link:** 6.2 / 6.3 showcase feature.

---

## Phase 8: Goals and weekly report (R2)

**Goal:** the user sets a goal; weekly metrics are computed in SQL; the narrative is generated with the number-fidelity guard; reports are generated on demand and every Monday.

**Agents:** `backend-engineer` (goals, metrics SQL, report service, fan-out), `ai-engineer` (`report/v1`, number guard, `report_cases.json`), `frontend-engineer` (goal UI, report UI, map `goal_only`), `devops-engineer` (enable the weekly schedule), `test-engineer`.

**Read first:** AI_SPEC §8; PRD flows A (goal step) and E; ARCHITECTURE §4 (goals, weekly_reports), §7 (weekly jobs); EVALS E3; DECISIONS D10.

**Tasks**
1. **Goals CRUD** with embed on save and single-active enforcement; the post-first-source goal prompt on Today; the goal chip.
2. **`services/reports.compute_metrics(user, week_start)`:** pure SQL and Python, timezone-correct, unit-tested against hand-built data (freezegun).
3. **`on_goal` classification** per AI_SPEC §8.1. Wire it into `/map` (`on_goal` and `goal_only`).
4. **`report/v1.md`** plus `ai/guards.number_fidelity` (with tests: integers, decimals, %, dates, number words, and false positives such as "3–5 sentences" not counting because the guard only checks the output) plus retry-once and the null-narrative fallback.
5. **Jobs:** `weekly_report` and `weekly_fanout` handlers. `POST /reports/generate` (202, limit 3/day). `GET /reports` and `GET /reports/{id}`.
6. **Report UI:** metric tiles, goal alignment bar, strongest and weakest lists, narrative with an AI badge, focus list, and past reports. The "Narrative unavailable" state.
7. **`evals/report_cases.json`** (5 cases) and the E3 run. **Enable** the weekly EventBridge rule (gate): James sets `WEEKLY_REPORTS_ENABLED=true` in the Amplify console and redeploys.

**Acceptance criteria**
- [ ] AC8.1 **E3 = 100%**: every stored narrative passes the number guard across 5 cases × 2 runs. A test with a mocked bad narrative stores `null` and the UI shows the metrics-only view.
- [ ] AC8.2 The metrics match a hand-computed expectation for a seeded week (unit test), including the timezone edge (a review at 11:30 pm ET on Sunday belongs to the previous week).
- [ ] AC8.3 On-demand generation works locally and on prod *(the prod half is deferred until Phase 6)*. The weekly fan-out invoked manually (`aws lambda invoke` with a fan-out event) creates reports only for eligible users and is idempotent when run twice.
- [ ] AC8.4 `goal_only` on the map shows only on-goal concepts.

**Manual gates (James):** approve enabling the weekly schedule, and set his own real goal to sanity-check the report tone.

**Course link:** 6.2 / 6.4 (full feature set).

---

## Phase 9: Hardening (security, testing and responsible AI evidence)

**Goal:** close the gaps, then produce the 5.4 evidence package.

**Agents:** `code-reviewer` (full-repo security review), `test-engineer` (coverage, load, E2E), `ai-engineer` (full eval run), `devops-engineer` (audit tooling, ZAP baseline), `verifier`.

**Tasks**
1. **Full-repo review** against CLAUDE.md §4 and SECURITY.md. Fix every Critical and Warning item.
2. **Coverage** to the EVALS §4 targets. Run the load test (EVALS §4) and record p95.
3. **Make pip-audit and npm audit blocking.** Fix high and critical findings or document accepted risk.
4. **OWASP ZAP baseline** (`zaproxy/action-baseline` or Docker) against the prod Amplify URL, plus the API `/healthz` and `/docs` (`/docs` and `/openapi.json` disabled in prod, or protected). Triage the results.
5. **Full `make eval`** on the final prompts. Write `evals/reports/summary.md`.
6. **Responsible AI checklist** (SECURITY §10): verify each control with evidence links. Add the `/privacy` page and an About section with the limitations.
7. **Copy review:** friendly errors, no shaming streak copy, AI badges present.
8. **Cost report** from `llm_calls` (E11) and the AWS cost so far (Cost Explorer screenshot at the gate).

**Acceptance criteria**
- [ ] AC9.1 Every hard gate is green in the final eval, with the soft-gate results recorded.
- [ ] AC9.2 Coverage targets are met; the load test shows p95 < 800 ms on non-AI routes with 0 errors.
- [ ] AC9.3 No open Critical findings from review or ZAP (High findings fixed or justified in writing).
- [ ] AC9.4 `docs/TEST_REPORT.md` is generated: a summary table of every test suite (counts, pass/fail, coverage), eval gates, security scans, load test, and a responsible-AI controls matrix with evidence. **This is the 5.4 deliverable source.**

**Course link:** 5.4 (Security, Testing and Responsible AI).

---

## Phase 9A: Local testing, security and accessibility pass (assignment 5.4)

**Goal:** everything 5.4 asks for, produced against the **local** app: a testing checklist that James executes by hand, every bug fixed, a security audit with fixes, accessibility verified, and the report source material.

**Agents:** `test-engineer` (checklist, automated coverage), `code-reviewer` (security audit), builders (fixes), `ai-engineer` (full eval run), `verifier`.

**Tasks**
1. **Testing checklist** (course prompt, verbatim, logged in BUILD_LOG): *"List every feature and button in my second app that needs testing."*
   - Output `docs/TESTING_CHECKLIST.md`: a numbered table (ID, screen, feature/button, steps, input, expected result, Pass/Fail, notes) covering **every button and form** on every screen.
   - **Weird inputs:** empty, whitespace-only, 200k+ chars, emoji, non-English, HTML/script tags, a SQL-looking string (`'; DROP TABLE app.users;--`), a private-IP URL, a non-http URL, a YouTube URL, fixture 03 (injection), and double-click submits.
   - **Screen sizes:** 390, 768 and 1280 px, plus 200% zoom.
   - **Offline / API down:** stop the API mid-session.
   - **Keyboard-only** paths.
   - Aim for 60–80 rows, grouped by screen.
2. **Automate what's automatable:** a Playwright spec per checklist group where practical (`frontend/e2e/checklist/*.spec.ts`), each tagged with its checklist IDs. Run them and pre-fill those rows' results.
3. **Manual gate G9A.1:** James runs the remaining rows by hand (about 1 hour) and marks Pass/Fail with notes. Agents start the app for him (`make dev` + `make seed`) and give him a copy-paste list of the weird inputs.
4. **Fix bugs:** for each Fail, log it in `docs/BUGS.md` (ID, symptom, severity, root cause, fix, commit, retest result). Fix it using the course prompt shape: *"This feature is broken: [problem]. Fix it so [expected behavior]."* Re-test until every row passes or is explicitly deferred with a reason.
5. **Error handling sweep** (course prompt: *"Add error handling to prevent crashes throughout the app."*): confirm that every async UI path has error and retry states, that every API error uses the envelope, and that a React error boundary exists. Add tests.
6. **Security audit** (course prompt, verbatim, via `code-reviewer`): *"Perform a complete security audit on my application. Find and fix vulnerabilities: Exposed API keys or secrets, SQL injection risks, Insecure data handling."* Also cover SECURITY.md §1–§8 (isolation, SSRF, prompt injection, rate limits, CORS, headers, input limits, dependency audit, gitleaks).
   - Fix every Critical and High finding.
   - Output `docs/SECURITY_CHECKLIST.md`: every measure in place, with how it was verified (test name or command).
7. **Accessibility:** axe scans on every screen (0 serious or critical), keyboard-only review, visible focus, labels on icon buttons, contrast, reduced motion. List the accessibility features in `docs/TEST_REPORT.md`.
8. **Full `make eval`** (ask first) and record the gate results.
8a. **Carried in (deadline mode, James 2026-11-19):**
   - **BUG-001, magic-link sign-in** (`docs/BUGS.md`). Check (1) StrictMode running the exchange twice (guard it so it runs exactly once), (2) email link scanners pre-consuming the one-time link (consider Supabase email OTP codes instead), and (3) a missing PKCE verifier across browsers or tabs.
   - **A CI browser-test (Playwright E2E) job** in `.github/workflows/ci.yml`: a Postgres service with `trail_test`, uv, npm, and `npx playwright install --with-deps chromium`.
9. **`docs/TEST_REPORT.md`** must cover:
   - (a) checklist summary: totals, pass count after retest, grouped by screen;
   - (b) bugs found and fixed (from BUGS.md);
   - (c) security vulnerabilities identified and resolved (from SECURITY_CHECKLIST.md);
   - (d) accessibility features;
   - (e) eval gates;
   - (f) test-suite counts and coverage.
10. **`docs/VIDEO_SCRIPT_5_4.md`:** a 3–5 minute click-through script that touches every feature and button, valid and invalid inputs for every form, error handling (stop the API to show the friendly error), keyboard navigation, and proof that it works (a tutor citation and a review interval).

**Acceptance criteria**
- [ ] AC9A.1 Every checklist row is marked Pass, or Deferred with a reason, after retest. No open Critical or High bugs.
- [ ] AC9A.2 The security audit has no open Critical or High findings, and SECURITY_CHECKLIST.md lists verification evidence for each measure.
- [ ] AC9A.3 Axe shows 0 serious or critical violations on every screen, and the keyboard-only golden path works.
- [ ] AC9A.4 Every hard eval gate is green.
- [ ] AC9A.5 TEST_REPORT.md, BUGS.md, SECURITY_CHECKLIST.md and VIDEO_SCRIPT_5_4.md exist and agree with each other (the verifier cross-checks the counts).

**Course link:** 5.4 (Testing & Security Report, Video, Reflection).

---

## Phase 10: Release package

**Goal:** everything James needs to submit 6.2, run the 6.3 showcase and build the 6.4 presentation.

**Tasks**
1. **README.md:** what Trail is, screenshots (Playwright captures of every main screen at 1280 and 390), the architecture diagram (from ARCHITECTURE §1), how to run locally, and the live URLs.
2. **`docs/DEMO_SCRIPT.md`:** a 5-minute demo flow using the fixtures (add source → concepts → review → tutor citation → map cross-link → weekly report), with a fallback if YouTube is shown.
3. **`docs/LIFECYCLE_SUMMARY.md`:** a one-page summary per lifecycle phase (Problem, Solution, Design, Testing, Deployment, Feedback), pulled from these docs plus BUILD_LOG metrics: hours per phase, number of prompts, eval scores, and the "built faster than Deal" comparison.
4. **A feedback mechanism:** an in-app "Send feedback" link (mailto or a simple `feedback` table plus endpoint), and a day-14 survey stub as a feature flag that is off by default.
5. **Teardown plan:** DEPLOY §10 steps written into `docs/TEARDOWN.md` (delete the Amplify app, the secret and the Supabase projects), kept ready for after grading.

**Acceptance criteria**
- [ ] AC10.1 A fresh clone + KICKOFF steps + `make setup && make dev` works for someone who isn't James (the verifier simulates this in a clean directory).
- [ ] AC10.2 Every link in the README works, and the screenshots match the current UI.
- [ ] AC10.3 The PROGRESS release checklist is complete.

**Course link:** 6.2 (report), 6.3 (showcase) and 6.4 (presentation).
