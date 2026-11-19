# Trail: Decision Log

Every decision uses the same reasoning pattern as Deal's lifecycle doc: **the choice, why it beats the alternatives, and what was rejected**. Where Trail deliberately departs from Deal, the entry says so and explains why the other route is better here.

Agents: do not reverse a decision on your own. If evidence says one is wrong (a library is dead, a service is unavailable), log it under "Open questions for James" in `PROGRESS.md` with the evidence and a proposed alternative, then continue with whatever is unblocked.

---

### D1. Ship the core loop first; the map and report come second
- **Choice:** Release 1 is *add source → concepts → review → tutor*, deployed and verified. Release 2 adds the concept map, goal and weekly report.
- **Why:** this is the same move that saved Deal, which narrowed to a single-flow MVP ("Offer Check") before expanding. The course passes only if the deployed app works. The map and report both read data that the core loop produces, so building them first would mean demoing on empty data.
- **Rejected:** building all four features in parallel (more integration risk and a later first deploy).

### D2. Deploy everything through AWS Amplify (Gen 2), not App Runner or ECS *(a departure from the assignment's named service; James's call)*
- **Choice:** one Amplify Gen 2 app connected to GitHub `main`:
  - **Amplify Hosting** serves the React SPA.
  - The **Amplify backend** (`amplify/backend.ts`, CDK) defines the FastAPI API as a Python 3.12 Lambda (via Mangum) behind an API Gateway HTTP API, plus the SQS worker Lambda, a migrate-on-deploy Trigger, EventBridge schedules and alarms.
- **Why:**
  - **Continuity with Deal.** James deployed Deal to Amplify in 3.4 after App Runner turned out to be closed to new customers (since April 30, 2026). The same substitution, explained the same way, keeps 6.2 consistent, and James already knows the console and the push-to-deploy flow.
  - **One pipeline.** A single `git push` builds and deploys the backend and frontend together, with branch previews possible later.
  - **Near-zero idle cost.** Everything is serverless (about $1–5 a month at capstone traffic), compared with roughly $35–50 a month for an always-on Fargate service plus a load balancer.
  - **No containers to manage.** No ECR, no Docker images, no load balancer.
- **Constraints accepted:**
  - Amplify Hosting compute runs Node.js only, so the Python API lives in the Amplify *backend* as Lambda, using Amplify's documented custom-function pattern.
  - Amplify Git builds don't support Docker bundling, so Python dependencies are bundled with `uv pip install --target` on the build host (DEPLOY §4). The bundle must stay under 250 MB unzipped.
  - API Gateway HTTP API caps requests at 30 s, so the tutor (the only synchronous LLM call) uses a 20 s LLM timeout. Everything else is async via SQS.
  - Lambda cold starts (about 2–5 s after idle) are acceptable for the capstone and are noted in the 6.2 report.
- **Rejected:**
  - App Runner (closed to new customers).
  - ECS Express Mode (the earlier plan: always-on cost and a separate container pipeline).
  - Amplify Hosting compute for the API (Node-only).
  - Raw CLI-provisioned Lambdas (no single push-to-deploy flow).
- **Fallback B** (if Amplify's build host can't bundle the Python deps): keep Amplify Hosting for the web app and deploy the same `backend.ts` from GitHub Actions with `npx ampx pipeline-deploy` (Amplify's custom-pipeline path). See DEPLOY §8.

### D3. Async jobs run on SQS → Lambda (a zip-packaged Python worker)
- **Choice:**
  - A standard SQS queue `trail-jobs` with DLQ `trail-jobs-dlq` (maxReceiveCount 3).
  - The worker Lambda uses the same code package as the API with a different handler: 2048 MB, 300 s timeout, batch size 5, `reportBatchItemFailures`, max concurrency 5.
  - EventBridge rules enqueue the weekly fan-out and the daily keep-alive.
  - Everything is defined in `amplify/backend.ts`.
- **Why:** this matches the user's spec and Deal's design (SQS + Lambda workers that scale to zero). Long transcripts never time out a request, and a 2-hour podcast takes 1–3 minutes, well inside 300 s. It also keeps every request well under the HTTP API's 30 s cap.
- **Rejected:**
  - Celery/Redis (an always-on service).
  - Running jobs inside the API Lambda (it would hit the 30 s cap).
  - An ECS worker service (always-on cost for bursty work).
- **Local parity:** the `JobQueue` interface has `PostgresJobQueue` (local and tests) and `SqsJobQueue` (prod), and both call the same `worker/handlers.py`.

### D4. One Postgres (Supabase) for relational data, vectors and full-text
- **Choice:** Supabase Postgres with `pgvector` (HNSW, cosine) and a generated `tsvector` column, all in the `app` schema. Alembic owns migrations.
- **Why:** this is Deal's choice and the user's spec ("same Postgres instance thanks to pgvector"). It enables hybrid retrieval in one SQL query and a single backup and restore story. Supabase also bundles Auth (D5).
- **Departure from Deal:** Deal relied on Supabase RLS policies and client-side queries. Trail's client never queries tables, because FastAPI is the only data path. Tables still get RLS **enabled with no policies**, so the public anon key can read nothing through the Data API (defense in depth).
- **Rejected:**
  - RDS Postgres (no bundled auth; an always-on instance would add the only non-serverless cost).
  - Pinecone or other vector DBs (a second system to sync).
- **Known cost:** the free plan pauses after 7 days of inactivity. A daily keep-alive is scheduled at deploy, and upgrading to Pro ($25/mo) is optional if James keeps Trail running past the course.

### D5. Auth is Supabase Auth, verified in FastAPI
- **Choice:** **email + password** sign-in as the primary path, plus a magic link (Google OAuth optional behind a flag, because it needs Google Cloud console setup).
  - **Why password is primary:** without custom SMTP, Supabase's built-in email service only delivers to members of the project's organization team, at 2 emails per hour. Magic links and sign-up confirmations would never reach the instructor or the friends 6.2 asks James to share the app with.
  - **Accounts for testers:** James creates them in the Supabase dashboard (Authentication → Add user → Auto-confirm), so no email is sent. That includes a **demo account** for graders, whose credentials go in the submission comments.
  - **Public self-sign-up** waits until custom SMTP is configured (Phase 10 optional).
  - The rest of the auth design is unchanged: FastAPI verifies JWTs against Supabase JWKS and provisions `app.users` just in time.
- **Why:** it is free and battle-tested, and agents writing their own auth is the riskiest code in the app. This is Deal's choice.
- **Rejected:** Amplify Auth / Cognito, even though everything else is on Amplify. The database is Supabase either way, Supabase Auth already issues verifiable JWTs, and switching would add a second identity system to sync. Also rejected: rolling our own JWT + password auth (security risk).

### D6. The LLM is Claude, with a smart/fast split, native citations and a provider adapter
- **Choice:**
  - The smart tier (Sonnet) handles card generation, the tutor and report narratives.
  - The fast tier (Haiku) handles concept extraction, relations and adjudication.
  - The tutor uses Anthropic **`search_result` content blocks with citations enabled**.
- **Why:**
  - It is the same model reasoning as Deal's lifecycle doc: strong structured output via tool use, and the fast tier for high-volume extraction (Deal's "Haiku triage, Sonnet where it matters").
  - **The more advantageous route for Trail:** the API natively returns citations that point at the exact search result and the cited text. That makes "answers only from your sources, with citations" a verifiable guarantee (D6 + E1) instead of a hope.
- **Departure from Deal's actual build:** Deal shipped on Gemini because it was built in Google AI Studio Build Mode. Trail is built with Claude Code from the start, so the build tool no longer forces the choice.
- **Escape hatch:** `LLMProvider` is an interface, so a `GeminiProvider` can be added if cost or keys require it (James already has a production Gemini key with spending limits). Gemini would need its own citation strategy (structured output with `chunk_ref`s plus the same validator).

### D7. Embeddings use OpenAI `text-embedding-3-small` (1536-d)
- **Choice:** Deal's embedding choice, kept.
- **Why:** it is cheap, strong for retrieval, and 1536-d sits under pgvector's HNSW dimension limit. Anthropic has no first-party embedding model.
- **Rejected:** local sentence-transformers (adds a heavy model to the Lambda image and cold starts), and Voyage (a fine alternative, but one more vendor account for James to set up).
- **Swap path:** the `EmbeddingProvider` interface. Changing models requires re-embedding (a migration job), so do not change it casually.

### D8. Spaced repetition uses FSRS (py-fsrs), not SM-2
- **Choice:** FSRS via the official Python package, pinned, with desired retention 0.90 by default (user-adjustable from 0.70 to 0.97).
- **Why:**
  - FSRS is the modern, data-driven successor to SM-2-style schedulers. It models each card's stability and difficulty and schedules toward a target recall probability, while SM-2's fixed ease multipliers are known to over- or under-schedule.
  - The library is maintained and gives exact interval previews for the UI.
  - Storing review logs now enables per-user parameter optimization later (the same "rules now, learned model later" path as Deal's payment-risk model).
- **Rejected:** SM-2 (simpler, but worse scheduling, and a hand-rolled implementation is another bug surface), and Leitner boxes (too coarse).

### D9. Learners self-rate recall; the LLM never grades
- **Choice:** recall cards are reveal-then-rate (Again/Hard/Good/Easy). For MCQ, a wrong answer becomes Again automatically, and a right answer offers Hard/Good/Easy.
- **Why:** this is human-in-the-loop by default, as in Deal. Self-rating is the proven SRS interaction, and LLM grading of free text adds latency, cost and a new failure mode at the most frequent interaction in the app.
- **Rejected:** LLM-graded free-text answers (deferred to v2 as optional feedback that never sets the rating).

### D10. Every number in AI text comes from the record
- **Choice:** report numbers are computed in SQL, and the LLM only writes prose around them. A number-fidelity guard rejects any narrative containing a number not present in the metrics (eval E3, a hard gate).
- **Why:** this is Deal's rule ("fees and dates are injected from the record, never generated") applied to Trail. A wrong progress number destroys trust in the whole product.

### D11. Frontend: Vite React SPA on Amplify; React Flow + d3-force for the map
- **Why:**
  - The user's spec says React, and the backend is FastAPI, so SSR frameworks add nothing.
  - Amplify Hosting is the pipeline James already shipped Deal on.
  - React Flow handles interaction (zoom, pan, select, custom nodes), and d3-force handles organic layout of a non-hierarchical graph. A list view gives accessibility and a mobile fallback.
- **Rejected:** Next.js (a second server), Cytoscape.js (weaker React ergonomics), and a 3D graph (looks impressive, but is hard to use and not accessible).

### D12. The UI polls job status instead of using realtime subscriptions
- **Why:** app tables are deliberately not exposed to Supabase Realtime (D4). Polling one source every 2–5 s during processing is trivial load and has no new failure modes.
- **Departure from Deal:** Deal used Supabase Realtime. Here polling is the simpler and safer route.

### D13. YouTube is best-effort fetch with paste as the reliable fallback, and no proxies
- **Why:** YouTube blocks most cloud-provider IPs for transcript requests, so prod fetches will usually fail. Residential proxies cost money and carry ToS risk.
- **Choice:** `ENABLE_YT_FETCH=true` locally (it often works from home IPs) and `false` in prod. In prod, a YouTube URL goes straight to `needs_input`, with clear "Show transcript → copy → paste" instructions. The URL and title are still stored for citations.

### D14. Infrastructure as code lives in Amplify Gen 2's `amplify/backend.ts` (TypeScript CDK)
- **Choice:** every AWS backend resource (Lambdas, HTTP API, SQS + DLQ, migrate Trigger, EventBridge rules, alarms, IAM grants) is declared in `amplify/backend.ts` and deployed by the Amplify pipeline on every push. The only hand-run script is `scripts/put_secrets.sh` (James enters secret values interactively).
- **Why:** it is reviewable in git and deployed the same way every time. Teardown is "delete the Amplify app." Plus it replaces the earlier plan's dozen CLI scripts with one file James can show in the 6.2 report.
- **Rejected:** raw AWS CLI scripts (no automatic deploy; drift), and Terraform or SAM (a second deployment tool next to Amplify).

### D15. Python tooling: uv, ruff, pytest, Alembic
- **Why:** these are fast, standard and well known to coding agents. `uv` gives reproducible locks for both Docker images.

### D16. Observability: an `llm_calls` table plus CloudWatch; Langfuse and Sentry are deferred
- **Why:** Deal's doc used Langfuse for LLM traces. For a solo capstone, a Postgres table (tokens, latency, cost, prompt version, success) answers the same questions with zero new vendors, and CloudWatch alarms cover the DLQ and 5xx. Add Langfuse when prompt iteration becomes weekly.

### D17. No streaming for the tutor in the MVP
- **Why:** citation validation (D6) needs the complete response, and "must work" beats perceived speed. Show a typing indicator. Streaming is a v1.1 item.

### D18. Paste-first onboarding
- **Choice:** new users paste a source first and set a goal afterward (skippable).
- **Why:** Deal's A/B plan flagged paste-first versus profile-first as the key onboarding question. For Trail the "aha" moment is seeing your own material become concepts and questions, so delay every form until after that moment.

### D19. Structured output via native JSON-schema output, not a forced tool call (Phase 3)
- **Choice:** the Anthropic adapter requests `output_config.format = {"type": "json_schema", ...}` (schema from `anthropic.transform_schema(Model)`) and parses the reply text with `Model.model_validate_json`. No forced `tool_choice`, no `temperature`; `effort="low"` for the fast model.
- **Why:** a forced tool call returns HTTP 400 on `claude-sonnet-5-5`. This deliberately departs from AI_SPEC section 1 ("one forced tool"). The validate-retry-once contract (CLAUDE.md rule 1) and the logging are unchanged; on retry the previous assistant text is replayed unchanged plus a user message listing the validation errors.
