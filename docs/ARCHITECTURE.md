# Trail: Architecture (Technical Solution)

This document covers lifecycle Phase 2 (technical solution). AI-specific logic (prompts, schemas, retrieval, FSRS) is in `AI_SPEC.md`. The reasoning behind each choice is in `DECISIONS.md`.

## 1. System overview

```mermaid
flowchart LR
  subgraph Client
    W[React SPA<br/>Amplify Hosting]
  end
  subgraph "AWS us-east-2 · one Amplify Gen 2 app (amplify/backend.ts)"
    GW[API Gateway<br/>HTTP API]
    API[API Lambda<br/>FastAPI via Mangum<br/>Python 3.12]
    Q[(SQS trail-jobs<br/>+ DLQ trail-jobs-dlq)]
    L[Worker Lambda<br/>same package]
    MG[Migrate Lambda<br/>CDK Trigger on deploy]
    EB[EventBridge rules<br/>weekly reports + keep-alive]
    SM[Secrets Manager]
  end
  subgraph Supabase
    AUTH[Supabase Auth]
    PG[(Postgres + pgvector<br/>schema: app)]
  end
  subgraph AI providers
    ANT[Anthropic API<br/>Claude smart/fast]
    OAI[OpenAI Embeddings<br/>text-embedding-3-small]
  end
  W -- magic link / JWT --> AUTH
  W -- HTTPS + Bearer JWT --> GW
  GW --> API
  API -- verify JWT via JWKS --> AUTH
  API -- SQL --> PG
  API -- enqueue job --> Q
  Q -- event source mapping --> L
  L -- SQL --> PG
  L --> ANT & OAI
  API --> ANT & OAI
  EB -- enqueue --> Q
  API & L & MG -. read .-> SM
  MG -- alembic upgrade --> PG
```

**The request path rule:** the browser only talks to Supabase Auth (to sign in) and to the FastAPI API. Anything that can take more than about 5 seconds (ingestion, card generation, report generation) is a job. The API writes a `jobs` row, enqueues a message, and returns `202`. The worker does the work and writes results back. The UI polls the resource status. The only synchronous LLM call on the request path is the tutor, which is retrieval plus one completion, with p95 under 15 s.

## 2. Tech stack

| Layer | Choice | Why this over the alternatives |
|---|---|---|
| Frontend | React 19, Vite, TypeScript (strict), Tailwind CSS, shadcn/ui, TanStack Query v5, React Router v7, `openapi-typescript` for API types | Same proven pattern as Deal: shadcn gives accessible primitives without a designer, and TanStack Query handles polling and cache. Rejected: Next.js (the backend is FastAPI by requirement, so SSR adds a second server for no gain). |
| Concept map | `@xyflow/react` (React Flow) for rendering and interaction, `d3-force` for layout | React Flow gives pan, zoom, selection, custom nodes and accessibility hooks. Force layout suits a non-hierarchical idea network. Rejected: Cytoscape.js (heavier, weaker React integration), raw D3 (too much hand-rolled interaction code). |
| Auth (client) | `@supabase/supabase-js` for **auth only** | Magic link and Google with almost no code. The client never queries tables through Supabase. |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x async + `asyncpg`, Alembic, `uv`, `ruff`, `pytest`, `httpx` | Python is where the AI tooling is (py-fsrs, trafilatura, tokenizers). FastAPI gives typed async endpoints and OpenAPI for generated TS types. Rejected: Node backend (py-fsrs and the extraction libraries are Python-first). |
| Database | Postgres (Supabase) + `pgvector` (HNSW, cosine) + Postgres full-text search | One instance holds relational data, embeddings and keyword search, which enables hybrid retrieval in a single SQL query. Rejected: a separate vector DB such as Pinecone (a second system, sync bugs, cost). |
| Migrations | Alembic, against the `app` schema | The backend owns its schema. The same migrations run on local Docker Postgres for tests and on Supabase for dev and prod. |
| Auth (server) | Supabase JWT verification with PyJWT + JWKS (`/auth/v1/.well-known/jwks.json`), cached for 10 min | No auth server to build. The `sub` claim becomes `app.users.id`. |
| LLM | Anthropic Claude via `anthropic` SDK: **smart** (Sonnet tier) for card generation, tutor and report narrative; **fast** (Haiku tier) for concept extraction and canonicalization adjudication | Strong structured output (tool use) and **native citations via `search_result` blocks**, which is exactly what a grounded tutor needs. Same reasoning as Deal's lifecycle doc. Wrapped in a `LLMProvider` interface so Gemini can be swapped in by config. |
| Embeddings | OpenAI `text-embedding-3-small`, 1536-d | Deal's choice: cheap, good quality, and 1536-d fits pgvector HNSW. Wrapped in an `EmbeddingProvider` interface. |
| Spaced repetition | `fsrs` (py-fsrs), pinned | Official FSRS implementation. The card state is serializable and maps cleanly to columns. |
| Content extraction | `trafilatura` (articles), a small in-repo httpx transcript fetcher (best-effort, local dev; the `youtube-transcript-api` package is not used), `tiktoken` (token counting for chunking) | trafilatura is the most robust open-source main-text extractor. Transcripts degrade gracefully to `needs_input`. |
| Queue / async | AWS SQS standard queue + DLQ (maxReceiveCount 3) → worker Lambda (zip package, Python 3.12, 2048 MB, 300 s timeout, batch 5) | A 2-hour podcast transcript is roughly 30k tokens and takes 1–3 minutes to process, so it must not block a request. Scales to zero. Same pattern as Deal's ML workers. |
| Local queue | `PostgresJobQueue`: the worker polls `app.jobs` with `FOR UPDATE SKIP LOCKED` | Zero extra infrastructure for local dev and tests. The same handler code runs in both modes. |
| API hosting | **AWS Amplify Gen 2 backend:** FastAPI on a Python 3.12 Lambda (x86_64, 1024 MB, 29 s timeout) via **Mangum**, behind an **API Gateway HTTP API** | James's choice, consistent with Deal's 3.4 deploy. One push deploys everything, and it costs nearly nothing when idle. Amplify Hosting compute is Node-only, so the Python API runs as an Amplify custom function (D2). Trade-offs: cold starts and the 30 s HTTP API cap (only the tutor is synchronous). |
| Web hosting | AWS Amplify Hosting, connected to GitHub (`frontend/` as app root) | James already shipped Deal this way: push → live, with free HTTPS. |
| Scheduling | EventBridge rules (defined in `amplify/backend.ts`) → SQS: a weekly `{"scheduled":"weekly_fanout"}` message (the worker enqueues per-user report jobs) and a daily `{"scheduled":"keepalive"}` message (the worker runs `SELECT 1` so Supabase Free never pauses) | Serverless cron in the same CDK file, and no public endpoint needed. |
| Secrets | AWS Secrets Manager secret `trail/prod/app` (prod, read at Lambda cold start), `.env` (local, git-ignored) | Never in git, Lambda env vars or `amplify_outputs.json`. |
| CI/CD | GitHub Actions for lint + tests on every push and PR. **The Amplify pipeline deploys on push to `main`:** the backend first (`npx ampx pipeline-deploy`, with migrations running before the code update via the Trigger), then the frontend build. | One pipeline for the whole app; automatic deploys meet the Workshop 3 and 6 outcomes. |
| Observability | Structured JSON logs → CloudWatch; `app.llm_calls` table (tokens, latency, cost estimate, prompt version); CloudWatch alarms on DLQ depth and 5xx rate | Enough for a capstone. Langfuse/Sentry are optional later (D16). |
| Testing | pytest + pytest-asyncio + Docker Postgres; Vitest + React Testing Library; Playwright (golden-path E2E); `make eval` for AI quality | Mirrors Deal's testing methodology, scaled to a solo build. |

## 3. Repository layout

```
trail/
├── CLAUDE.md
├── KICKOFF.md                    # James's start-here guide
├── Makefile
├── docker-compose.yml            # postgres (pgvector/pgvector:pg16) for local dev and tests
├── .env.example
├── .github/workflows/
│   └── ci.yml                    # lint + tests on PR and push (deploys are Amplify's job)
├── amplify.yml                   # Amplify build spec: backend (ampx pipeline-deploy) then frontend
├── package.json                  # root: @aws-amplify/backend, @aws-amplify/backend-cli, aws-cdk-lib, constructs
├── amplify/
│   ├── backend.ts                # defineBackend + custom stack: Lambdas, HTTP API, SQS/DLQ, Trigger, rules, alarms, outputs
│   ├── functions/trail-python/resource.ts  # shared Python asset with uv local bundling (DEPLOY §4)
│   └── tsconfig.json
├── backend/
│   ├── pyproject.toml            # uv-managed
│   ├── alembic.ini
│   ├── alembic/versions/
│   ├── requirements.lock         # uv export --no-dev; used by Lambda bundling
│   ├── src/trail/
│   │   ├── config.py             # pydantic-settings; every env var declared here
│   │   ├── main.py               # FastAPI app factory, CORS, middleware, routers
│   │   ├── lambda_api.py         # handler = Mangum(app, lifespan="off")
│   │   ├── migrate_handler.py    # Lambda: alembic upgrade head (CDK Trigger)
│   │   ├── auth.py               # JWT verification dependency → CurrentUser
│   │   ├── errors.py             # error envelope + exception handlers
│   │   ├── api/routes/           # me.py, sources.py, concepts.py, map.py, review.py, cards.py, tutor.py, goals.py, reports.py, health.py
│   │   ├── services/             # sources.py, concepts.py, review.py, tutor.py, reports.py, goals.py, account.py, limits.py
│   │   ├── db/
│   │   │   ├── base.py, session.py
│   │   │   ├── models.py         # SQLAlchemy models (schema "app")
│   │   │   └── repositories/     # one per aggregate; every method takes user_id
│   │   ├── ai/
│   │   │   ├── providers/        # base.py (LLMProvider, EmbeddingProvider), anthropic.py, openai_embed.py, fake.py
│   │   │   ├── prompts/          # <name>/v1.md (versioned)
│   │   │   ├── schemas.py        # Pydantic output schemas (AI_SPEC §3)
│   │   │   ├── structured.py     # call → validate → retry-once → fail helper
│   │   │   ├── retrieval.py      # hybrid search + RRF
│   │   │   ├── guards.py         # evidence check, citation validation, number check
│   │   │   └── llm_log.py        # writes app.llm_calls
│   │   ├── pipeline/             # fetch.py (SSRF-safe), extract.py, youtube.py, clean.py, chunk.py, embed.py, concepts.py, canonicalize.py, relations.py, cards.py, run.py
│   │   ├── srs/fsrs_service.py   # wraps py-fsrs; DB ↔ fsrs.Card mapping
│   │   ├── queue/                # base.py (JobQueue), postgres.py, sqs.py
│   │   └── worker/
│   │       ├── handlers.py       # ingest_source, regenerate_cards, weekly_report, weekly_fanout
│   │       ├── local.py          # `python -m trail.worker.local` polling loop
│   │       └── lambda_handler.py # SQS batch → handlers, partial batch failure response
│   ├── scripts/                  # mint_test_token.py (ENV=test only), audit_card_evidence.py, cost_today.sql
│   └── tests/
│       ├── conftest.py           # DB fixture (transaction per test), two users, fake providers, JWT factory
│       ├── unit/ api/ pipeline/ ai/ srs/
│       └── fixtures/
├── frontend/
│   ├── package.json, vite.config.ts, tsconfig.json, tailwind.config.ts, components.json
│   ├── amplify.yml
│   ├── src/
│   │   ├── main.tsx, App.tsx, router.tsx
│   │   ├── lib/                  # api.ts (fetch wrapper + auth header), supabase.ts, queryClient.ts
│   │   ├── api/schema.d.ts       # generated: npm run gen:api
│   │   ├── components/ui/        # shadcn
│   │   ├── components/           # AppShell, SourceCard, StatusChip, CitationChip, CitationDrawer, AiBadge, EmptyState, ...
│   │   ├── features/             # auth/, today/, sources/, review/, tutor/, map/, reports/, settings/
│   │   └── hooks/
│   ├── tests/                    # vitest
│   └── e2e/                      # playwright
├── scripts/put_secrets.sh        # James runs: creates/updates Secrets Manager trail/prod/app (read -s prompts)
├── evals/
│   ├── fixtures/                 # 3 sample sources (provided)
│   ├── tutor_gold.jsonl          # provided seed set
│   ├── run_evals.py
│   └── reports/                  # eval outputs (git-ignored except summary.md)
└── docs/
```

## 4. Data model (Postgres, schema `app`)

All tables have RLS **enabled with no policies**, so the Supabase Data API, which uses the anon or authenticated role, can read nothing. The backend connects as the `postgres` role or a dedicated `trail_app` role that owns the schema. Primary keys are `uuid` (`gen_random_uuid()`), and timestamps are `timestamptz` defaulting to `now()`. Every user-owned table has `user_id uuid not null` plus an index that leads with `user_id`.

```sql
create schema if not exists app;
create extension if not exists vector;        -- Supabase: create in schema extensions, then reference extensions.vector
-- Enums
create type app.source_kind   as enum ('article_url','youtube_url','text_note','transcript');
create type app.source_status as enum ('queued','fetching','extracting','chunking','embedding','mapping','generating_cards','ready','needs_input','failed');
create type app.concept_status as enum ('active','merged','deleted');
create type app.relation_type as enum ('prerequisite_of','part_of','example_of','contrasts_with','causes','related_to');
create type app.edge_origin   as enum ('llm','co_occurrence','user');
create type app.card_type     as enum ('recall','mcq');
create type app.card_status   as enum ('active','suspended','deleted');
create type app.job_status    as enum ('queued','running','succeeded','failed','dead');

create table app.users (
  id uuid primary key,                        -- = Supabase auth sub
  email text not null,
  timezone text not null default 'America/New_York',
  daily_new_card_limit int not null default 20 check (daily_new_card_limit between 0 and 200),
  desired_retention numeric(3,2) not null default 0.90 check (desired_retention between 0.70 and 0.97),
  created_at timestamptz not null default now(),
  deleted_at timestamptz
);

create table app.goals (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  title text not null check (length(title) between 3 and 200),
  description text check (length(description) <= 2000),
  target_date date,
  is_active boolean not null default true,
  embedding vector(1536),
  created_at timestamptz not null default now()
);
create unique index goals_one_active on app.goals(user_id) where is_active;

create table app.sources (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  kind app.source_kind not null,
  url text,
  title text,
  author text,
  raw_text text,                              -- user-pasted text or extracted text (max 200k chars)
  content_hash text,                          -- sha256 of normalized text, for de-duplication
  char_count int,
  status app.source_status not null default 'queued',
  status_detail text,                         -- user-facing message for needs_input / failed
  error_code text,                            -- machine code: fetch_blocked, too_large, extract_empty, ...
  pipeline_version int not null default 1,
  concept_count int not null default 0,
  card_count int not null default 0,
  created_at timestamptz not null default now(),
  processed_at timestamptz
);
create index on app.sources(user_id, created_at desc);
create unique index sources_dedupe on app.sources(user_id, content_hash) where content_hash is not null;

create table app.chunks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  source_id uuid not null references app.sources(id) on delete cascade,
  ordinal int not null,
  text text not null,
  token_count int not null,
  start_char int not null,
  end_char int not null,
  embedding vector(1536),
  tsv tsvector generated always as (to_tsvector('english', text)) stored,
  unique (source_id, ordinal)
);
create index on app.chunks(user_id);
create index chunks_embedding_hnsw on app.chunks using hnsw (embedding vector_cosine_ops);
create index chunks_tsv_gin on app.chunks using gin (tsv);

create table app.concepts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  name text not null,
  normalized_name text not null,              -- lower, trimmed, punctuation-stripped, singularized
  definition text not null,
  definition_chunk_id uuid references app.chunks(id) on delete set null,
  importance smallint not null default 3 check (importance between 1 and 5),
  embedding vector(1536),
  status app.concept_status not null default 'active',
  merged_into_id uuid references app.concepts(id),
  user_edited boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index concepts_unique_active on app.concepts(user_id, normalized_name) where status = 'active';
create index concepts_embedding_hnsw on app.concepts using hnsw (embedding vector_cosine_ops);

create table app.concept_mentions (
  concept_id uuid not null references app.concepts(id) on delete cascade,
  chunk_id uuid not null references app.chunks(id) on delete cascade,
  source_id uuid not null references app.sources(id) on delete cascade,
  user_id uuid not null references app.users(id) on delete cascade,
  evidence_quote text not null,
  primary key (concept_id, chunk_id)
);
create index on app.concept_mentions(user_id, source_id);

create table app.concept_edges (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  from_concept_id uuid not null references app.concepts(id) on delete cascade,
  to_concept_id uuid not null references app.concepts(id) on delete cascade,
  relation app.relation_type not null,
  origin app.edge_origin not null,
  weight real not null default 1.0,
  evidence_chunk_id uuid references app.chunks(id) on delete set null,
  created_at timestamptz not null default now(),
  check (from_concept_id <> to_concept_id),
  unique (user_id, from_concept_id, to_concept_id, relation)
);

create table app.cards (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  concept_id uuid references app.concepts(id) on delete set null,
  source_id uuid not null references app.sources(id) on delete cascade,
  chunk_id uuid references app.chunks(id) on delete set null,
  type app.card_type not null,
  prompt text not null,
  answer text not null,
  options jsonb,                              -- mcq: ["A","B","C","D"]
  correct_option smallint,                    -- mcq: 0..3
  explanation text,
  evidence_quote text not null,
  status app.card_status not null default 'active',
  user_edited boolean not null default false,
  prompt_version text not null,
  -- FSRS state (mirrors fsrs.Card; see AI_SPEC §6)
  fsrs_state smallint not null default 1,     -- 1 Learning, 2 Review, 3 Relearning (py-fsrs State enum values)
  fsrs_step smallint,
  stability double precision,
  difficulty double precision,
  due timestamptz not null default now(),
  last_review timestamptz,
  is_new boolean not null default true,       -- never reviewed (counts against the daily new-card limit)
  created_at timestamptz not null default now()
);
create index cards_due on app.cards(user_id, status, due);
create index on app.cards(user_id, concept_id);

create table app.reviews (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  card_id uuid not null references app.cards(id) on delete cascade,
  rating smallint not null check (rating between 1 and 4),
  reviewed_at timestamptz not null default now(),
  duration_ms int,
  mcq_selected smallint,
  mcq_correct boolean,
  due_before timestamptz not null,
  due_after timestamptz not null,
  retrievability_before double precision      -- for stats; null for new cards
);
create index on app.reviews(user_id, reviewed_at desc);

create table app.tutor_threads (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  title text,
  scope jsonb not null default '{"type":"all"}',  -- {"type":"all"} | {"type":"source","id":..} | {"type":"concept","id":..}
  created_at timestamptz not null default now()
);
create table app.tutor_messages (
  id uuid primary key default gen_random_uuid(),
  thread_id uuid not null references app.tutor_threads(id) on delete cascade,
  user_id uuid not null references app.users(id) on delete cascade,
  role text not null check (role in ('user','assistant')),
  content text not null,
  segments jsonb,                             -- assistant: [{text, citations:[{n, chunk_id, source_id, cited_text}]}]
  grounded boolean,
  partial boolean,                            -- some answer text is uncited (AI_SPEC §7.3)
  retrieved jsonb,                            -- [{chunk_id, score, rank}]
  created_at timestamptz not null default now()
);

create table app.weekly_reports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  week_start date not null,                   -- Monday, in the user's timezone
  goal_id uuid references app.goals(id) on delete set null,
  metrics jsonb not null,                     -- AI_SPEC §8: the ONLY source of numbers
  narrative jsonb,                            -- {summary, focus_next_week[]} validated
  status text not null default 'queued',      -- queued|ready|failed
  created_at timestamptz not null default now(),
  unique (user_id, week_start)
);

create table app.jobs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references app.users(id) on delete cascade,
  type text not null,                         -- ingest_source | regenerate_cards | weekly_report | weekly_fanout
  dedupe_key text not null,                   -- e.g. ingest_source:<source_id>:v<pipeline_version>
  payload jsonb not null,
  status app.job_status not null default 'queued',
  attempts int not null default 0,
  last_error text,
  run_after timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (dedupe_key)
);
create index jobs_poll on app.jobs(status, run_after);

create table app.llm_calls (
  id uuid primary key default gen_random_uuid(),
  user_id uuid,
  job_id uuid,
  purpose text not null,                      -- concept_extract | canonicalize | relations | card_gen | tutor | report | judge
  provider text not null,
  model text not null,
  prompt_version text not null,
  input_tokens int, output_tokens int, cache_read_tokens int,
  latency_ms int,
  cost_usd_est numeric(10,6),
  ok boolean not null,
  error text,
  created_at timestamptz not null default now()
);
create index on app.llm_calls(created_at);

create table app.corrections (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.users(id) on delete cascade,
  entity_type text not null,                  -- concept | card | edge
  entity_id uuid not null,
  action text not null,                       -- rename | edit_definition | merge | delete | edit_prompt | edit_answer | suspend
  before jsonb, after jsonb,
  created_at timestamptz not null default now()
);

create table app.usage_daily (
  user_id uuid not null references app.users(id) on delete cascade,
  day date not null,
  sources_created int not null default 0,
  tutor_questions int not null default 0,
  report_generations int not null default 0,
  primary key (user_id, day)
);

-- RLS: enable on every table, add no policies.
-- (Alembic migration loops over all app.* tables: ALTER TABLE ... ENABLE ROW LEVEL SECURITY;)
```

**Deletion semantics:**
- Deleting a source cascades to its chunks, mentions and cards. Concepts left with zero mentions are set to `status='deleted'`. Edges whose `evidence_chunk_id` became null **and** whose origin is `llm` are deleted.
- Account deletion (`DELETE /me`) hard-deletes the `app.users` row (which cascades everything) and calls the Supabase Admin API to delete the auth user.

## 5. API contract (prefix `/api/v1`, JSON, Bearer JWT except health)

Errors always use the envelope `{"error":{"code":"not_found","message":"..."}}`. Lists use cursor pagination: `?limit=20&cursor=<opaque>` returns `{"items":[...],"next_cursor":...}`.

| Method & path | Purpose | Notes |
|---|---|---|
| `GET /healthz` | Liveness | No auth. `?deep=1` runs `SELECT 1` (keeps Supabase awake). |
| `GET /me` | Profile + settings | Upserts `app.users` on first call (JIT provisioning from the JWT). |
| `PATCH /me` | Update timezone, daily limit, retention | Validated ranges. |
| `GET /me/export` | Full JSON export of the user's data | One JSON document, built in memory and capped at 5 MB (Lambda/API Gateway cannot return more than ~6 MB); over the cap returns **413** `export_too_large`. `chunks.text` and embeddings are omitted: chunk text is `sources.raw_text[start_char:end_char]` (stated in the document's `notes` field). |
| `DELETE /me` | Delete account and all data | Requires body `{"confirm":"DELETE"}`. |
| `POST /sources` | Create source | Body: `{kind, url?, text?, title?}`. Validates kind/field combinations and size limits; rate-limited (AI_SPEC §10). Returns **202** `{source, job_id}`. Duplicate content returns **200** with the existing source and `"duplicate":true`. |
| `GET /sources` | List | Filters `status`, `q` (title search). |
| `GET /sources/{id}` | Detail | Includes status, `status_detail`, counts, and the first 2,000 chars of text. |
| `PATCH /sources/{id}` | Rename, or supply a transcript when `needs_input` | Supplying `text` while `needs_input` re-enqueues from the `extracting` step. |
| `POST /sources/{id}/retry` | Re-enqueue a failed source | Only from `failed`. |
| `DELETE /sources/{id}` | Delete with cascade | See deletion semantics. |
| `GET /sources/{id}/chunks/{chunk_id}` | Chunk text, for the citation drawer | Ownership enforced. |
| `GET /concepts` | List with mastery | `?source_id=&q=&sort=importance|mastery|recent`. |
| `GET /concepts/{id}` | Detail | Definition + citation, mentions (snippets), related concepts, cards, mastery. |
| `PATCH /concepts/{id}` | Rename / edit definition | Logs a correction; sets `user_edited`. |
| `POST /concepts/{id}/merge` | `{into_id}` | Moves mentions, cards and edges, marks `merged`, logs a correction. |
| `DELETE /concepts/{id}` | Soft delete | Cards keep existing with `concept_id` null. |
| `GET /map` | Graph | `?goal_only=&source_id=&min_importance=` returns `{nodes:[{id,name,importance,mastery,source_count,on_goal}], edges:[{id,from,to,relation,origin,weight}]}`, capped at 300 nodes by importance. |
| `GET /review/queue` | Next cards | `?limit=20&concept_id=&source_id=`. Due review cards first (oldest due), then new cards up to the remaining daily new-card allowance (limit minus cards first reviewed today in `users.timezone`). Suspended and deleted cards are excluded. Returns `{items:[{card, preview:{again,hard,good,easy}}], next_due}`; `card` = `{id,type,front,back,explanation,evidence_quote,source_id,source_title,chunk_id,concept_id,concept_name,status,user_edited,state(new|learning|review|relearning),due}`; each preview entry is `{due, interval_text}` (e.g. "10 min", "3 d", "2 mo"). `next_due` is the earliest due of reviewed active cards (empty-state copy). |
| `POST /review/{card_id}` | Submit rating | Body `{rating:1-4, duration_ms?}` (`mcq_selected` is accepted and ignored; MCQ is out of scope). Header `Idempotency-Key` (optional, 1-200 chars): a repeated key creates one review row and returns the same result; the same key on another card is 409. Returns `{due, interval_text, card}`. 409 if the card is suspended; 404 if deleted or foreign. |
| `GET /review/stats` | Dashboard numbers | `{due_today, new_available, reviews_7d, recall_rate_7d (null if none), streak, streak_days:[7 bools, oldest first, today last]}`. `due_today` counts reviewed cards due now or earlier; days are local days in `users.timezone`; the streak holds until the local day ends. |
| `PATCH /cards/{id}` | Edit front/back/explanation, suspend/unsuspend | Body any of `{front, back, explanation, status: "active"|"suspended"}` (unknown fields 422; the evidence quote is never editable). Returns the card. Content edits set `user_edited` and log a `card/edit` correction; status changes log `suspend`/`unsuspend`. |
| `DELETE /cards/{id}` | Soft delete | 204; sets `status=deleted` and logs a `card/delete` correction. |
| `POST /tutor/threads` | New thread (201) | `{scope}`: `{"type":"all"}` \| `{"type":"source","id":uuid}` \| `{"type":"concept","id":uuid}`. A source/concept that is not the caller's (or is merged/deleted) is 404. Returns `{id, title, scope, created_at}`. |
| `GET /tutor/threads`, `GET /tutor/threads/{id}` | List / messages | List: `{items:[ThreadOut]}` newest first. Detail: `{thread: ThreadOut, messages: [MessageOut]}` oldest first. |
| `POST /tutor/threads/{id}/messages` | Ask | `{question}` (1-1,000 chars after trim; blank is 422). Returns the assistant `MessageOut`: `{id, role, content, segments:[{text, citations:[{n, chunk_id, source_id, source_title, cited_text}]}], grounded, partial, created_at}`. 404 foreign thread; 429 `rate_limited` (+`Retry-After`) over `LIMIT_TUTOR_DAY`; 503 `ai_unavailable` when the global daily budget is spent or the provider fails. Synchronous. |
| `GET /goals`, `POST /goals`, `PATCH /goals/{id}` | Goal CRUD | Creating a goal deactivates the previous active one; the goal is embedded on save. |
| `GET /reports`, `GET /reports/{id}` | Reports | |
| `POST /reports/generate` | `{week_start?}` | **202**. Default is the current week to date. Limited to 3 per day. |

FastAPI exposes `/openapi.json`. The frontend generates types from it in CI and locally.

## 6. Configuration and connections

`backend/src/trail/config.py` (pydantic-settings) declares every variable; names are in `.env.example`.

- **`DATABASE_URL`**:
  - Local: Docker Postgres, `pool_size=5`, `pool_pre_ping=True`.
  - Prod: all three Lambdas use the Supabase **transaction-mode pooler** (port 6543), loaded from Secrets Manager. With `DB_NULLPOOL=true`, the engine uses `NullPool` and disables asyncpg prepared-statement caching, which a transaction pooler breaks: `connect_args={"statement_cache_size": 0, "prepared_statement_cache_size": 0}`. Confirm against current Supabase and SQLAlchemy docs during Phase 6.
- **`DATABASE_URL_WORKER`** is used only locally if you want the worker on a different DB; in prod it is unset, and the worker falls back to `DATABASE_URL`.
- **The `vector` type on Supabase** lives in the `extensions` schema. The Alembic migration runs `create extension if not exists vector with schema extensions;` and models use `pgvector.sqlalchemy.Vector(1536)`. Set the `search_path` to include `extensions` for the app role, or qualify the type.
- **Queue:** `QUEUE_BACKEND=postgres|sqs` and `SQS_QUEUE_URL`.
- **CORS:** `CORS_ORIGINS` is a comma-separated list (local `http://localhost:5173`, plus the Amplify domain in prod). No wildcard.

## 7. Job pipeline (`ingest_source`)

Every step is **idempotent** and **resumable**. A step checks whether its output already exists for `(source_id, pipeline_version)` before doing work, so SQS at-least-once delivery and retries are safe.

```
POST /sources ──► jobs(queued, dedupe_key=ingest_source:<id>:v1) ──► queue.enqueue
worker.handle(ingest_source):
  1 fetching     article_url → SSRF-safe fetch (SECURITY §3) → HTML
                 youtube_url → try youtube-transcript-api (ENABLE_YT_FETCH=true locally, false in prod)
                               on any failure → status=needs_input, status_detail=instructions → STOP (success)
                 text_note/transcript → skip
  2 extracting   HTML → trafilatura main text + title/author; empty or < 300 chars → failed(extract_empty)
                 transcript → strip timestamps/speaker noise (pipeline/clean.py); normalize whitespace
                 enforce max 200,000 chars → failed(too_large) with message
                 compute content_hash → if duplicate for user → status=ready pointing to existing (no reprocess)
  3 chunking     token-aware chunks (AI_SPEC §2) → insert chunks (no embeddings yet)
  4 embedding    batch embed (≤ 96 chunks/call) → update chunks.embedding
  5 mapping      concept extraction (fast model, per window) → canonicalize vs existing concepts →
                 upsert concepts + mentions → relation extraction → upsert edges → co-occurrence edges
  6 generating_cards  card generation (smart model, per concept group) → evidence guard → dedupe → insert cards
  7 ready        set counts, processed_at; job succeeded
  on exception: attempts += 1; if attempts < 3 → re-raise (SQS redelivers; local queue sets run_after = now + 30s·2^attempts)
                else status=failed(error_code), job=dead; DLQ gets the message (prod)
```

Other job types:
- `regenerate_cards`: `{source_id}`, runs step 6 only, with a new `prompt_version`.
- `weekly_fanout`: triggered by an EventBridge message `{"scheduled":"weekly_fanout"}` every Monday at 12:00 UTC. It enqueues one `weekly_report` per user whose local time is past Monday 08:00 and who has no report for that week. It is safe to run again later.
- `keepalive`: an EventBridge message `{"scheduled":"keepalive"}` daily; the worker runs `SELECT 1`. It creates no job row.
- **Message body contract (SQS):** `{"job_id": "<uuid>"}` for API-created jobs (the worker loads the `app.jobs` row) or `{"scheduled": "<name>"}` for EventBridge messages. Reject any other shape and log it.
- `weekly_report`: `{user_id, week_start}`, computes metrics → narrative (AI_SPEC §8).

**Lambda handler:** it receives a batch of up to 5 messages and processes each one independently. It returns `{"batchItemFailures":[{"itemIdentifier": messageId}]}` for failures, so only those messages retry. This requires `ReportBatchItemFailures` on the event source mapping. The SQS visibility timeout is 1,800 s (6× the 300 s function timeout, per AWS guidance), and the DLQ uses `maxReceiveCount=3`.

**Status polling:** the frontend polls `GET /sources/{id}` every 2 s while the status is non-terminal, backing off to 5 s after 60 s. Terminal statuses are `ready`, `needs_input` and `failed`.

## 8. Frontend architecture

- **Routing:** `/login`, `/` (Today), `/library`, `/library/:id`, `/review`, `/tutor`, `/tutor/:threadId`, `/map`, `/reports`, `/reports/:id`, `/settings`. Everything except `/login` sits behind `<RequireAuth>`.
- **Data:** one TanStack Query hook per endpoint in `features/*/api.ts`. Mutations invalidate the right keys, and the review submit is optimistic.
- **Auth:** `supabase.auth.onAuthStateChange` stores the session, and `lib/api.ts` attaches `Authorization: Bearer <access_token>`. On a 401 it refreshes once, then redirects to `/login`.
- **Env:**
  - The API base URL comes from `amplify_outputs.json` → `custom.apiUrl` in prod, with a fallback to `VITE_API_BASE_URL` locally. `lib/config.ts` resolves this once.
  - `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` are public by design; RLS with no policies protects the tables.
- **Map:** `features/map/` runs `d3-force` in a Web Worker for more than 150 nodes, renders with React Flow using custom `ConceptNode` components, and offers a list-view table with the same data.
- **Accessibility:** focus rings, aria labels on icon buttons, keyboard review (Space = reveal, 1–4 = rate) and visible focus order.

## 9. Local development

```bash
cp .env.example .env            # James fills in keys (agents never read .env)
make setup                      # uv sync, npm ci, docker compose up -d db, alembic upgrade head
make dev                        # uvicorn :8000 + worker.local + vite :5173 (honcho/Procfile or concurrently)
make seed                       # loads evals/fixtures for a local demo user
```

Local auth uses the **dev Supabase project** for sign-in. The database is either Docker Postgres or the dev Supabase DB, chosen by `DATABASE_URL`. Tests always use Docker Postgres (`TEST_DATABASE_URL`) and mint their own JWTs with a test RSA key (`AUTH_TEST_MODE` only works when `ENV=test`, and startup asserts this).
