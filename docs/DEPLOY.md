# Trail: Deployment Runbook (AWS Amplify Gen 2, us-east-2)

This doc covers lifecycle Phase 5. It is used in BUILD_PLAN Phase 6. **Nothing that creates or changes cloud resources runs without James's explicit "go" in the session** (CLAUDE.md rule 9). That includes `npx ampx sandbox`, `npx ampx pipeline-deploy` and any `aws` command that creates, updates or deletes.

## 0. Shape of the deployment (D2, D3, D14)

**Everything deploys through one Amplify Gen 2 app connected to GitHub `main`.** One push builds and deploys both the backend and the frontend, the same "push → live" flow James used for Deal.

| Piece | Where it runs | Defined in |
|---|---|---|
| React SPA | Amplify Hosting (CDN + HTTPS) | `frontend/` + root `amplify.yml` |
| FastAPI API | AWS Lambda (Python 3.12, x86_64, zip) via **Mangum**, behind an **API Gateway HTTP API** | `amplify/backend.ts` (CDK) |
| Job worker | AWS Lambda (same code package, different handler), triggered by **SQS** `trail-jobs` + DLQ | `amplify/backend.ts` |
| DB migrations | A `trail-migrate` Lambda run by a CDK **Trigger** on every deploy, *before* the API and worker update | `amplify/backend.ts` |
| Schedules | EventBridge rules → SQS (`keepalive` daily; `weekly_fanout` Mondays, disabled until Phase 8) | `amplify/backend.ts` |
| Secrets | AWS Secrets Manager secret `trail/prod/app`, read at Lambda cold start | Created by James (§3) |
| Database + Auth | Supabase `trail-prod` (Postgres + pgvector + Auth) | Supabase dashboard |

**Why not Amplify Hosting compute for the API:** Amplify Hosting's SSR compute runs a Node.js server only, so a Python API has to live in the Amplify **backend** (Lambda), not in Hosting. Amplify Gen 2 officially supports Python functions through its CDK "custom functions" pattern.

**Two Amplify constraints that shape the build:**
1. **No Docker bundling in Amplify's Git-based builds.** Python dependencies are bundled with **local bundling**: `uv pip install --target` run on the Amplify build host. No container images, no ECR.
2. **API Gateway HTTP API caps integrations at 30 seconds.** Only the tutor is synchronous: its LLM timeout is 20 s and the API Lambda timeout is 29 s. Everything long goes through SQS.

## 1. Preflight (read-only; then stop at gate G6.1)
1. `aws sts get-caller-identity` and `aws configure get region` (expect `us-east-2`; the project is "Idea Launchpad").
2. `node -v` must be ≥ 20, and `npx ampx --version` must work. If it doesn't, install with `npm add --save-dev @aws-amplify/backend @aws-amplify/backend-cli aws-cdk-lib constructs` at the repo root.
3. Check that the bootstrap exists: Amplify Gen 2 needs the CDK bootstrap in us-east-2. The Amplify console bootstraps automatically on the first deploy; note it in the plan.
4. Ask James to check **Billing → Credits** and note the remaining Free-plan credits in PROGRESS.
5. **Bundle-size check:** build the Lambda asset locally (§4) and confirm the unzipped size is **< 200 MB** (the Lambda limit is 250 MB). If it's over, trim dependencies before going further.
6. Show James the **resource plan and cost estimate**:

| Resource | Est. monthly at capstone traffic (verify in the AWS Pricing Calculator) |
|---|---|
| Amplify Hosting (build minutes, storage, data transfer) | ~$0–2 |
| Lambda: API + worker + migrate (pay per request; scales to zero) | ~$0–1, mostly inside the free tier |
| API Gateway HTTP API | < $0.10 |
| SQS, EventBridge rules, CloudWatch Logs (14-day retention) | < $1 |
| Secrets Manager (1 secret) | ~$0.40 |
| **AWS total** | **≈ $1–5 / month.** No always-on servers. |
| Supabase `trail-prod` (Free) | $0. Pauses after 7 idle days; the keep-alive prevents this |
| Anthropic + OpenAI | Pay-as-you-go, capped by provider spend limits + `LLM_DAILY_BUDGET_USD` |

**Trade-off to state in the 6.2 report:** Lambda **cold starts**. The first request after a few idle minutes takes about 2–5 s while Python imports load. That's acceptable for a capstone, and it's the price of near-zero idle cost.

**→ G6.1: James approves the plan before step 2.**

## 2. Supabase prod
1. **James** creates the project `trail-prod` (East US) and saves the DB password.
2. In Auth → URL config, set the Site URL to the Amplify domain (after the first deploy) and add redirect URLs for the Amplify domain and `http://localhost:5173`.
3. Copy the **Transaction pooler** connection string (port 6543). Both Lambdas use it (§5).
4. **Auth emails:** without custom SMTP, Supabase's built-in sender only delivers to members of the organization's team, at 2 emails/hour. So:
   - Use **password sign-in** for graders and friends. James creates their accounts in Authentication → Add user → **Auto-confirm user**, which sends no email.
   - Create a **demo account** for the 6.2 submission.
   - Optional later: custom SMTP (a free tier at Resend, Brevo or similar, with a verified sending domain) to enable magic links and self-sign-up for anyone.
5. After the first deploy, confirm that `app.*` tables have RLS enabled:
   ```sql
   select relname, relrowsecurity from pg_class join pg_namespace n on n.oid = relnamespace where nspname = 'app';
   ```

## 3. Secrets
- **James** runs `scripts/put_secrets.sh`. It prompts with `read -s` (no echo) for each value and creates or updates the JSON secret `trail/prod/app` with these keys:
  - `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`
  - `DATABASE_URL` (transaction pooler, `postgresql+asyncpg://...:6543/postgres`)
  - `DATABASE_URL_MIGRATE` (recommended: the Supabase **session pooler** URL, port 5432 on the `*.pooler.supabase.com` host, `postgresql+asyncpg://`. Do **not** use the direct `db.<ref>.supabase.co` host: it is IPv6-only and a Lambda outside a VPC has no IPv6. DDL and `CREATE EXTENSION` are safer on the session pooler than through 6543. Unset = falls back to `DATABASE_URL`)
  - `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`
  - `scripts/put_secrets.sh --dry-run` prints these key names and calls nothing. Every real run rewrites the whole secret, so enter all values each time.

  Agents write the script; they never run it or see the values.
- **Runtime:** when `AWS_SECRET_ID` is set, `config.py` calls `secretsmanager:GetSecretValue` once per cold start and merges the JSON into settings. No secret values go into Lambda env vars, `amplify_outputs.json`, the repo or build logs.
- `backend.ts` imports the secret by name (`Secret.fromSecretNameV2(stack, 'TrailSecret', 'trail/prod/app')`) and calls `grantRead` on all three Lambdas.
- **Non-secret Lambda env:**
  - `ENV=prod`, `QUEUE_BACKEND=sqs`, `SQS_QUEUE_URL` (from CDK), `CORS_ORIGINS` (Amplify domain; §6)
  - `ENABLE_YT_FETCH=false`, `AWS_SECRET_ID=trail/prod/app`, `DB_NULLPOOL=true`
  - `LLM_MODEL_SMART`, `LLM_MODEL_FAST`, `EMBEDDING_MODEL`, `LLM_DAILY_BUDGET_USD`, `LOG_LEVEL=INFO`
  - `AI_FAKE=false`, `AUTH_TEST_MODE=false`, `FETCH_BOT_URL`, `WEEKLY_REPORTS_ENABLED`, `TIKTOKEN_CACHE_DIR=/var/task/tiktoken_cache`

**Backend handler contract (Phase 6, as built by `backend-engineer`)**

| Handler | Entry | Reads | Notes |
|---|---|---|---|
| API | `trail.lambda_api.handler` | Secret keys + env above | Mangum, `lifespan="off"`, built lazily on first invoke. Route must be `ANY` so `OPTIONS` reaches FastAPI's CORS middleware. Adds HSTS / nosniff / Referrer-Policy / X-Frame-Options. `GET /healthz?deep=1` = `SELECT 1` + pgvector check. |
| Worker | `trail.worker.lambda_handler.handler` | Same secret + env; needs `sqs:SendMessage` on `trail-jobs` (retry re-send) | One persistent event loop per container. Returns `{"batchItemFailures": [...]}`: only unexpected infrastructure errors (DB/SQS down) fail a record; jobs `execute_job` already recorded (succeeded / failed / dead / retry-with-backoff) are SUCCESS. A retry is re-sent with `DelaySeconds` = backoff (30 s, 60 s, ...). Handles `{"scheduled":"keepalive"}` (`SELECT 1`) and `{"scheduled":"weekly_fanout"}` (no-op until Phase 8). Unknown shapes are logged and dropped. |
| Migrate | `trail.migrate_handler.handler` | `DATABASE_URL_MIGRATE` (optional, falls back to `DATABASE_URL`) | `alembic upgrade head`; idempotent; returns `{"status":"ok","head":"<rev>"}` or raises (fails the deploy). `alembic.ini` + `trail_migrations/` sit at the bundle root next to `trail/` (the bundle-specific layout). |

- **Secret JSON keys** (`trail/prod/app`; any `Settings` field name is accepted, upper-case): required `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DATABASE_URL` (`postgresql+asyncpg://...`), `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`; optional `DATABASE_URL_MIGRATE` (a direct or session-pooler URL for DDL, port 5432), `SUPABASE_ANON_KEY`. `ENV`, `AUTH_TEST_MODE` and `AWS_SECRET_ID` are never read from the secret.
- **Lambda env**: the list above plus `AWS_REGION` (set by the runtime). `AWS_LAMBDA_FUNCTION_NAME` is set by the runtime and must not be overridden: when present the app refuses `AUTH_TEST_MODE` and any `ENV` other than `prod`.
- **IAM**: all three functions `secretsmanager:GetSecretValue` on the secret; API and worker `sqs:SendMessage` on `trail-jobs`; worker also consumes (event source).
- **Tokenizer**: `trail.pipeline.chunk` uses `<bundle root>/tiktoken_cache/<sha1 of the BPE URL>` when present (no env var needed; `TIKTOKEN_CACHE_DIR` pointing at the same directory also works). Produce it with `uv run python backend/scripts/seed_tiktoken_cache.py <bundle root>/tiktoken_cache` (downloads once, verifies SHA-256). If absent or unusable it falls back to downloading, then to the regex approximation, logging a warning.
- **pgvector location**: the engine runs `SET LOCAL search_path TO public, extensions` at the start of every transaction (works through the transaction pooler; no startup parameter, no connect-time `SET`), so the `vector` type and `<=>` resolve whether the extension is in `public` (Docker) or `extensions` (Supabase).
- **Timeouts**: API Lambda 29 s. Tutor: embedding capped at 8 s, whole question (embed + retrieval + LLM) at 26 s. Worker Lambda 300 s: a pipeline run that exceeds it is killed; its job stays `running`, and SQS redelivers after the 1800 s visibility timeout, when the stale claim (no heartbeat for 330 s) is taken over and `attempts` counts it.
- **`GET /me/export`** is built in memory and capped at 5 MB (413 `export_too_large`); `chunks.text` is omitted (`sources.raw_text[start_char:end_char]`).

**Amplify build-time variables read by `amplify/backend.ts`** (Hosting console, Environment variables; all optional):

| Variable | Default | Used for |
|---|---|---|
| `ALERT_EMAIL` | none (no subscription is created) | SNS email subscription for the alarms |
| `CORS_ORIGINS` | derived: `https://<AWS_BRANCH>.<AWS_APP_ID>.amplifyapp.com` (Amplify sets both vars itself) | API CORS allow-list. Set it only for a custom domain |
| `FETCH_BOT_URL` | `<derived origin>/bot` | Contact URL in the fetcher User-Agent |
| `WEEKLY_REPORTS_ENABLED` | `false` | Enables the weekly EventBridge rule (Phase 8) |
| `LLM_MODEL_SMART`, `LLM_MODEL_FAST`, `EMBEDDING_MODEL`, `LLM_DAILY_BUDGET_USD` | `claude-sonnet-5-5`, `claude-haiku-5-5`, `text-embedding-3-small`, `5` | Lambda env |

Because the Amplify origin is derivable at build time, `CORS_ORIGINS` needs no second deploy (this removes the first-deploy chicken-and-egg described in section 6).

## 4. Python packaging for Lambda (local bundling, no Docker)
- `backend/requirements.lock` is generated by `make lock` (`uv export --no-dev --no-hashes --no-emit-project --no-annotate --no-header`) and committed. `make lock-check` and the CI backend job fail if it is stale (they re-export and `diff`). **Run `make lock` after any dependency change.**
- **One script builds the bundle:** `scripts/build_lambda_bundle.sh [OUTPUT_DIR]`. `make lambda-bundle` runs it into `.build/lambda` and then smoke-imports the three handlers inside the real `public.ecr.aws/lambda/python:3.12` image (local Docker only). `amplify/trail/python-code.ts` calls the same script from CDK `local.tryBundle` (the Docker image is the dummy `dummy` and is never used; the script throws on failure so the real error shows).
- What the script does:
  1. `uv pip install --no-cache --target <out> --python-version 3.12 --python-platform x86_64-manylinux_2_28 --only-binary=:all: -r backend/requirements.lock`. **`manylinux_2_28`, not `manylinux2014`:** `asyncpg 0.32` publishes only a `manylinux_2_28` wheel for CPython 3.12. Lambda's `python3.12` runtime is Amazon Linux 2023 (glibc 2.34), so these wheels load. The installing host's own Python version does not matter.
  2. Copies `backend/src/trail` to the bundle root and the migrations to **`trail_migrations/`** (not `alembic/`, which is the installed alembic library package). The bundle's `alembic.ini` is generated with `script_location = %(here)s/trail_migrations`. The build fails if `trail_migrations/env.py` or `versions/0001*.py` is missing. `make lambda-smoke` runs the migrate handler from the bundle twice against a throwaway pgvector container, with the extension in `public` and then in `extensions`.
  3. Seeds `tiktoken_cache/` with `backend/scripts/seed_tiktoken_cache.py` (the cl100k BPE file, SHA-256 checked).
  4. Removes `boto3`, `botocore`, `s3transfer`, `jmespath` (the Lambda runtime provides them; the code only calls Secrets Manager and SQS). `KEEP_BOTO=1` keeps them (159 MB instead of 132 MB).
  5. Removes `uvloop`, `httptools`, `watchfiles`, `websockets` (uvicorn extras, unused under Mangum), tests, `__pycache__`, `*.pyi`, C headers and `RECORD` files.
  6. Prints the 10 largest packages and the unzipped size, and **exits non-zero above 200 MB** (`BUNDLE_LIMIT_MB`).
- The asset hash is a content hash of `backend/src`, `backend/alembic`, `requirements.lock` and the script, so the migrate Trigger re-runs only when the code changes.
- **Handlers in one package:**
  - `trail.lambda_api.handler` = `Mangum(app, lifespan="off")`
  - `trail.worker.lambda_handler.handler` (SQS batches)
  - `trail.migrate_handler.handler` (runs `alembic upgrade head`)
- The API keeps a normal FastAPI app, so local dev still uses `uvicorn trail.main:app`. Only the Lambda entrypoint adds Mangum.
- **Credential-free check of the whole stack:** `npm run synth:offline` (root) synthesizes `amplify/trail/trail-backend.ts` with a plain CDK `App` and a fake account (no AWS calls), building the bundle on the way. `npx tsc --noEmit -p amplify` typechecks it. CI runs both.

## 5. Backend resources (`amplify/backend.ts`)
Define them in a custom stack: `const stack = backend.createStack('TrailBackend')`. Use stable `aws-cdk-lib` constructs only.

1. **Queues:**
   - `trail-jobs-dlq` (14-day retention).
   - `trail-jobs` (visibility timeout **1800 s**, retention 4 days, DLQ `maxReceiveCount: 3`).
2. **`trail-api` Lambda:**
   - Python 3.12, x86_64, **1024 MB**, timeout **29 s**, handler `trail.lambda_api.handler`, env per §3.
   - `queue.grantSendMessages(apiFn)`.
   - Reserved concurrency is not set; API Gateway throttling protects it.
3. **HTTP API:** `new HttpApi(stack, 'TrailHttpApi', { createDefaultStage: true })` with one `$default` route (ANY) → `HttpLambdaIntegration`.
   - **No API Gateway CORS config.** FastAPI's CORS middleware answers the OPTIONS preflight, which avoids duplicate CORS headers.
   - Default stage throttling: rate 20 rps, burst 40 (`CfnStage` override if the L2 doesn't expose it).
4. **`trail-worker` Lambda:**
   - Same asset, handler `trail.worker.lambda_handler.handler`, **2048 MB**, timeout **300 s**.
   - `new SqsEventSource(queue, { batchSize: 5, reportBatchItemFailures: true, maxConcurrency: 5 })`.
   - `queue.grantSendMessages(workerFn)` (the fan-out enqueues per-user jobs).
5. **`trail-migrate` Lambda + Trigger:**
   - Same asset, handler `trail.migrate_handler.handler`, 512 MB, 120 s.
   - `new triggers.Trigger(stack, 'MigrateOnDeploy', { handler: migrateFn, executeBefore: [apiFn, workerFn], executeOnHandlerChange: true })`. Confirm the property names in the `aws-cdk-lib/triggers` docs.
   - A failed migration fails the deploy, so new code never runs on an old schema.
6. **Schedules** (`aws-events` + `aws-events-targets`):
   - `KeepAlive`: `cron(0 9 * * ? *)` → `SqsQueue(queue, { message: RuleTargetInput.fromObject({ scheduled: 'keepalive' }) })`, **enabled**.
   - `WeeklyFanout`: `cron(0 12 ? * MON *)` → `{ scheduled: 'weekly_fanout' }`. The `enabled` flag is read from the `WEEKLY_REPORTS_ENABLED` build env var (default `false`; James flips it in Phase 8).
7. **Alarms:**
   - An SNS topic with an email subscription to `ALERT_EMAIL` (an Amplify build env var; James confirms the subscription email).
   - Alarms: DLQ `ApproximateNumberOfMessagesVisible > 0`; HTTP API `5xx > 5` in 5 min; worker `Errors > 3` in 15 min.
   - Log retention is 14 days on all three functions.
8. **Outputs:** `backend.addOutput({ custom: { apiUrl: httpApi.apiEndpoint, region: stack.region } })`. This lands in `amplify_outputs.json`, and the frontend reads `custom.apiUrl` in prod (local dev falls back to `VITE_API_BASE_URL`). No copying URLs by hand.
9. **As built differences:**
   - Resources live in a plain construct, `amplify/trail/trail-backend.ts`, so they can also be synthesized offline; `backend.ts` only wires it to Amplify (`createStack`, `addOutput`).
   - Physical names carry no suffix on `main` (`trail-api`, `trail-worker`, `trail-migrate`, `trail-jobs`, `trail-jobs-dlq`); other branches or a sandbox get `-<branch>` or `-sbx`, so a sandbox never collides with prod.
   - HTTP API throttling is set through the `$default` stage's `defaultRouteSettings` (20 rps, burst 40). The migrate Trigger has a 150 s custom-resource timeout for a 120 s Lambda.
   - Each function has its own explicit 14-day `LogGroup`. All three read only `trail/prod/app` (`secret.grantRead`); the API and worker can send to the queue (`grantSendMessages`); the worker consumes it (via `SqsEventSource`).
10. **Message contract on `trail-jobs`:** `{"job_id":"<uuid>"}` from the API, or `{"scheduled":"weekly_fanout"|"keepalive"}` from EventBridge. `keepalive` runs `SELECT 1` and nothing else.

## 6. Build spec (root `amplify.yml`, `customHttp.yml`)
The files are in the repo root; read them there (they are the source of truth, not a copy here). Summary:
- **backend phase:** select Node 22, install `uv`, `npm ci`, then `npx ampx pipeline-deploy --branch $AWS_BRANCH --app-id $AWS_APP_ID --outputs-out-dir frontend/src`. While it synthesizes `amplify/backend.ts`, CDK local bundling runs `scripts/build_lambda_bundle.sh`. It writes `frontend/src/amplify_outputs.json` (git-ignored).
- **frontend phase:** `cd frontend && npm ci`, regenerate `amplify_outputs.json` with `ampx generate outputs` if it did not carry over, `npm run build`, artifacts from `frontend/dist`. `src/lib/config.ts` reads `custom.apiUrl` from that file (via `import.meta.glob`, so its absence is fine locally) and falls back to `VITE_API_BASE_URL`.
- It is a single app at the repo root (no `appRoot`/`applications` block, no `AMPLIFY_MONOREPO_APP_ROOT`).
- **Custom headers** live in `customHttp.yml` (the file AWS recommends over the buildspec): CSP (`script-src 'self'`, `connect-src` = self + `https://*.execute-api.us-east-2.amazonaws.com` + `https://*.supabase.co` + `wss://*.supabase.co`, `frame-ancestors 'none'`), HSTS, nosniff, `X-Frame-Options: DENY`, Referrer-Policy, Permissions-Policy. `style-src` keeps `'unsafe-inline'` for Radix and xyflow inline styles. `frontend/tests/config.test.ts` guards the CSP file and the absence of inline scripts.

**Amplify console settings** (James, gate G6.3), in this order:
1. Create the app from GitHub `trail`, branch `main`. It is a normal single-app repo: do **not** tick "My app is a monorepo".
2. Hosting, Environment variables: `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_ENABLE_GOOGLE=false`, `ALERT_EMAIL`, `WEEKLY_REPORTS_ENABLED=false`. `CORS_ORIGINS` is optional (derived, see section 3). Do not set `VITE_API_BASE_URL` in prod (it would be ignored in favor of `custom.apiUrl` anyway).
3. Rewrites and redirects (Hosting, Rewrites and redirects, Manage redirects), one rule:
   - Source address: `</^[^.]+$|\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp)$)([^.]+$)/>`
   - Target address: `/index.html`
   - Type: `200 (Rewrite)`
4. Build settings: leave the repo's `amplify.yml` in charge (the console editor must not override it). Custom headers come from `customHttp.yml`; nothing to paste.
5. Confirm the SNS subscription email that AWS sends to `ALERT_EMAIL`.
6. Supabase Auth, URL configuration: Site URL and redirect URLs = the Amplify domain (and `http://localhost:5173`).
- **Order matters:** run `scripts/put_secrets.sh` (G6.2) **before** the first push. The migrate Trigger reads the secret during the deploy and a missing secret fails the deploy.
- **First-deploy chicken-and-egg:** gone for CORS, because the origin is derived from `AWS_APP_ID` and `AWS_BRANCH`. Only set `CORS_ORIGINS` for a custom domain.

## 7. Local and sandbox testing
- Day-to-day development stays local: `make dev` (uvicorn + Postgres queue + Vite). No AWS needed.
- Before the first real deploy, an optional **`npx ampx sandbox`** (gate: costs pennies, creates a personal cloud copy) validates `backend.ts`, the bundling and the Lambda wiring. Delete it afterward with `npx ampx sandbox delete`.

## 8. Fallback: backend deploy via GitHub Actions
If local bundling fails inside Amplify's build image (for example a missing toolchain):
- Keep Amplify Hosting for the frontend. Disable the `backend` section in `amplify.yml` and point the frontend to an `amplify_outputs.json` generated by the workflow.
- Deploy the backend from GitHub Actions with Amplify's documented **custom pipeline**: `npx ampx pipeline-deploy --branch main --app-id <id>` on `ubuntu-latest` with uv installed. AWS auth via GitHub OIDC (role trust limited to `repo:<owner>/trail:ref:refs/heads/main`; James approves the trust policy).
- Record this as D2-B in DECISIONS and PROGRESS.

## 9. Monitoring
- CloudWatch alarms (§5.7) email James.
- Logs: Amplify console → Monitoring for builds and hosting; CloudWatch log groups `/aws/lambda/trail-*` for the API, worker and migrate functions.
- Daily LLM cost: `backend/scripts/cost_today.sql` against `app.llm_calls`.
- **`scripts/aws_status.sh`** (read-only) covers the 6.2 "Monitor Free Tier Usage" check: both Amplify apps (Deal + Trail) and their latest deploys, month-to-date cost and Free Tier usage, recent Lambda errors, DLQ depth and health.

## 10. Teardown (after grading, if not keeping Trail)
- Amplify console → the app → **Delete app**. This removes the hosting **and** the backend stack: Lambdas, API, queues, rules and alarms.
- Delete the secret: `aws secretsmanager delete-secret --secret-id trail/prod/app --recovery-window-in-days 7` (James runs this).
- James deletes the Supabase projects in the dashboard.
- Delete any leftover sandbox: `npx ampx sandbox delete`.

## 11. As built (agents fill this in during Phase 6)
Status: **code and offline checks done; nothing deployed yet** (values marked "after deploy" are filled in after the first push).

| Item | Value |
|---|---|
| Web URL | after deploy: `https://main.<appid>.amplifyapp.com` |
| API URL (`custom.apiUrl`) | after deploy: read it from `frontend/src/amplify_outputs.json` / the Amplify build log |
| Lambda functions | `trail-api` (1024 MB, 29 s, `trail.lambda_api.handler`), `trail-worker` (2048 MB, 300 s, SQS batch 5, max concurrency 5), `trail-migrate` (512 MB, 120 s, runs via Trigger before the other two); Python 3.12, x86_64 |
| Queue / DLQ | `trail-jobs` (visibility 1800 s, retention 4 d, `maxReceiveCount` 3) / `trail-jobs-dlq` (14 d); SSE-SQS, TLS enforced |
| Rules | `trail-keepalive` (`cron(0 9 * * ? *)`, ENABLED), `trail-weekly-fanout` (`cron(0 12 ? * MON *)`, DISABLED until `WEEKLY_REPORTS_ENABLED=true`) |
| Alarms | `trail-dlq-not-empty`, `trail-api-5xx`, `trail-worker-errors` -> SNS `trail-alerts` -> `ALERT_EMAIL` |
| Bundle size (unzipped) | 132 MB (limit 200 MB; 159 MB if boto3 is kept in) |
| Deviations from this runbook | `manylinux_2_28` wheels (asyncpg); boto3/botocore come from the Lambda runtime; `customHttp.yml` for headers instead of the buildspec; `uv python install` dropped (uv needs no 3.12 interpreter for a cross-platform `--target` install); CORS origin derived from `AWS_APP_ID`/`AWS_BRANCH`; outputs written with `--outputs-out-dir frontend/src` |
