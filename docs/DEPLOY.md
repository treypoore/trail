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
  - `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`

  Agents write the script; they never run it or see the values.
- **Runtime:** when `AWS_SECRET_ID` is set, `config.py` calls `secretsmanager:GetSecretValue` once per cold start and merges the JSON into settings. No secret values go into Lambda env vars, `amplify_outputs.json`, the repo or build logs.
- `backend.ts` imports the secret by name (`Secret.fromSecretNameV2(stack, 'TrailSecret', 'trail/prod/app')`) and calls `grantRead` on all three Lambdas.
- **Non-secret Lambda env:**
  - `ENV=prod`, `QUEUE_BACKEND=sqs`, `SQS_QUEUE_URL` (from CDK), `CORS_ORIGINS` (Amplify domain; §6)
  - `ENABLE_YT_FETCH=false`, `AWS_SECRET_ID=trail/prod/app`, `DB_NULLPOOL=true`
  - `LLM_MODEL_SMART`, `LLM_MODEL_FAST`, `EMBEDDING_MODEL`, `LLM_DAILY_BUDGET_USD`, `LOG_LEVEL=INFO`

## 4. Python packaging for Lambda (local bundling, no Docker)
- `backend/requirements.lock` is generated by `uv export --no-dev --no-hashes --format requirements-txt > backend/requirements.lock` and committed. CI fails if it is stale (`uv export ... | diff - backend/requirements.lock`).
- The asset in `amplify/functions/trail-python/resource.ts` uses:
  ```ts
  Code.fromAsset(path.join(repoRoot, 'backend'), {
    bundling: {
      image: DockerImage.fromRegistry('dummy'),   // never used; local bundling must succeed
      local: {
        tryBundle(outputDir: string) {
          execSync(`uv pip install --no-cache --target ${outputDir} -r backend/requirements.lock ` +
                   `--python-version 3.12 --python-platform x86_64-manylinux2014 --only-binary=:all:`,
                   { cwd: repoRoot, stdio: 'inherit' });
          execSync(`cp -r backend/src/trail ${outputDir}/trail && cp -r backend/alembic backend/alembic.ini ${outputDir}/`,
                   { cwd: repoRoot, stdio: 'inherit' });
          // strip tests, __pycache__, *.pyi, dist-info RECORD bloat as needed to stay < 200 MB
          return true;
        },
      },
    },
  })
  ```
  Verify the exact uv flags with `uv pip install --help` for the installed version.
- **Why x86_64:** the Amplify build host is x86_64 Amazon Linux, so `manylinux2014_x86_64` wheels match without cross-compiling surprises.
- **Handlers in one package:**
  - `trail.lambda_api.handler` = `Mangum(app, lifespan="off")`
  - `trail.worker.lambda_handler.handler` (SQS batches)
  - `trail.migrate_handler.handler` (runs `alembic upgrade head`)
- The API keeps a normal FastAPI app, so local dev still uses `uvicorn trail.main:app`. Only the Lambda entrypoint adds Mangum.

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
9. **Message contract on `trail-jobs`:** `{"job_id":"<uuid>"}` from the API, or `{"scheduled":"weekly_fanout"|"keepalive"}` from EventBridge. `keepalive` runs `SELECT 1` and nothing else.

## 6. Build spec (root `amplify.yml`)
```yaml
version: 1
backend:
  phases:
    preBuild:
      commands:
        - curl -LsSf https://astral.sh/uv/install.sh | sh
        - export PATH="$HOME/.local/bin:$PATH"
        - uv python install 3.12
        - npm ci
    build:
      commands:
        - export PATH="$HOME/.local/bin:$PATH"
        - npx ampx pipeline-deploy --branch $AWS_BRANCH --app-id $AWS_APP_ID
frontend:
  phases:
    preBuild:
      commands:
        - cd frontend && npm ci
    build:
      commands:
        - cp ../amplify_outputs.json src/amplify_outputs.json
        - npm run build
  artifacts:
    baseDirectory: frontend/dist
    files: ['**/*']
  cache:
    paths: ['frontend/node_modules/**/*', 'node_modules/**/*']
```
Agents verify the current Gen 2 monorepo build-spec format in the Amplify docs and adapt it (for example `appRoot`, or where `amplify_outputs.json` is written).

**Amplify console settings** (James, gate G6.3):
- Connect the repo `trail`, branch `main`.
- Hosting env vars: `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_ENABLE_GOOGLE=false`, `ALERT_EMAIL`, `WEEKLY_REPORTS_ENABLED=false`, `CORS_ORIGINS=https://main.<appid>.amplifyapp.com`.
- Rewrites: `</^[^.]+$|\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp)$)([^.]+$)/>` → `/index.html` (200).
- Custom headers: the CSP and security headers from SECURITY §5. The CSP `connect-src` must include the HTTP API domain (`https://*.execute-api.us-east-2.amazonaws.com`) and the Supabase domain.
- **First-deploy chicken-and-egg:** the Amplify domain is only known after the app is created. Create the app, then set `CORS_ORIGINS` and redeploy (one extra push).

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
| Item | Value |
|---|---|
| Web URL | |
| API URL (`custom.apiUrl`) | |
| Lambda functions | |
| Queue / DLQ | |
| Rules | |
| Bundle size (unzipped) | |
| Deviations from this runbook | |
