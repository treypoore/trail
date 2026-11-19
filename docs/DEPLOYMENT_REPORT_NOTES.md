# Trail: Deployment report notes (facts for the 6.2 write-up)

Fill the timestamps and URLs after the real deploy. Everything below marked "built" is in the repo and was checked offline; nothing here was deployed when this was written.

## Architecture in one paragraph
One AWS Amplify Gen 2 app connected to GitHub `main`. A push builds and deploys everything. **Amplify Hosting** serves the React single-page app (CDN, HTTPS). The **backend** is declared in TypeScript CDK (`amplify/backend.ts` + `amplify/trail/trail-backend.ts`): a FastAPI app on **AWS Lambda** (Python 3.12, via Mangum) behind an **API Gateway HTTP API**; an **SQS** queue with a dead-letter queue feeding a second **worker Lambda**; a third **migrate Lambda** that a CDK Trigger runs on every deploy before the new API and worker go live; **EventBridge** rules (daily keep-alive, weekly report, off for now); **CloudWatch** alarms and an **SNS** email topic. **Supabase** (free tier) holds Postgres + pgvector and Auth. Secrets sit in **Secrets Manager** (`trail/prod/app`).

```
Browser -> Amplify Hosting (SPA, CSP headers)
        -> API Gateway HTTP API ($default, 20 rps / burst 40) -> trail-api Lambda -> Supabase Postgres (pooler 6543)
                                                                     |-> SQS trail-jobs -> trail-worker Lambda -> Anthropic / OpenAI / Supabase
EventBridge (daily keepalive) -> SQS -> worker -> SELECT 1        DLQ -> CloudWatch alarm -> SNS email
deploy: Amplify build -> uv bundles Python deps -> ampx pipeline-deploy -> migrate Lambda (alembic) -> API + worker
```

## Services used and region
All in **us-east-2 (Ohio)**: Amplify Hosting, Lambda x3, API Gateway (HTTP API), SQS x2, EventBridge x2 rules, CloudWatch Logs + alarms x3, SNS x1, Secrets Manager x1, CloudFormation (created by Amplify). Outside AWS: Supabase (Postgres, Auth), Anthropic API, OpenAI embeddings API, GitHub.

## Costs (estimates at capstone traffic; verify in the Pricing Calculator)
| Item | Per month |
|---|---|
| Amplify Hosting (build minutes, storage, transfer) | ~$0-2 |
| Lambda (3 functions, scale to zero) | ~$0-1 (inside free tier) |
| API Gateway HTTP API | < $0.10 |
| SQS, EventBridge, CloudWatch Logs (14-day retention), SNS | < $1 |
| Secrets Manager (1 secret) | ~$0.40 |
| **AWS total** | **about $1-5** |
| Supabase Free | $0 (pauses after 7 idle days; the daily keep-alive prevents it) |
| Anthropic + OpenAI | pay as you go, capped by provider limits and `LLM_DAILY_BUDGET_USD` (default $5/day) |
No always-on servers, no load balancer, no NAT gateway, no containers or ECR. Cost Explorer calls in `scripts/aws_status.sh` cost about $0.01 each.

## Security controls (built)
- **Secrets:** API keys and DB URL live only in Secrets Manager, written by James through `scripts/put_secrets.sh` (hidden prompts, in-memory JSON, nothing in argv, files, history or logs). Lambdas read them at cold start. Lambda env vars hold names and non-secret settings only. `amplify_outputs.json` holds only the public API URL and region.
- **Least privilege:** each Lambda can read just `trail/prod/app`; only the API and worker can send to the queue (CDK `grant*`, no wildcards); the worker alone consumes it.
- **Network edge:** HTTPS only (API Gateway and Amplify); API stage throttling 20 rps / burst 40; explicit CORS allow-list from the FastAPI middleware (no wildcard, no cookies).
- **Browser:** CSP with `script-src 'self'`, `connect-src` limited to the API and Supabase, `frame-ancestors 'none'`, HSTS, nosniff, `X-Frame-Options: DENY`, Referrer-Policy.
- **Data:** the app schema has RLS enabled with no policies, so Supabase's public Data API reads nothing; every query is filtered by the verified JWT's user id; JWT verified against Supabase's asymmetric keys.
- **Queue safety:** SSE-SQS encryption, TLS-only policy, DLQ after 3 receives, partial-batch failure reporting, alarm on any DLQ message.
- **Supply chain:** pinned dependencies, `requirements.lock` staleness check in CI, gitleaks, pip-audit and npm audit, bundle rebuilt from the lock on every deploy.
- **Test-mode guard:** the Lambda config refuses `AUTH_TEST_MODE` and requires `ENV=prod` inside Lambda.

## Faster/easier than Deal (for the report)
Deal needed an Express server repackaged for Amplify and manual console setup. Trail's whole backend is TypeScript in the repo and deploys by push: one command-free path, reviewable in git, and teardown is "delete the Amplify app". The one wrinkle is that Amplify's Git builds have no Docker, so Python dependencies are bundled with `uv pip install --target` on the build host. The same script runs locally (`make lambda-bundle`) and in CI, so the package was tested (size, imports, a real request through Mangum in the Lambda image) before any deploy.

## Challenges (and how they were solved)
- **No Docker in Amplify builds** -> local bundling with `uv` (cross-platform wheel install), one script shared by Amplify, `make` and CI.
- **200 MB budget** -> 132 MB after dropping the runtime-provided `boto3`/`botocore` and unused uvicorn extras (159 MB with boto3 kept).
- **`asyncpg` has no `manylinux2014` wheel for Python 3.12** -> install for `manylinux_2_28`, which Lambda's Amazon Linux 2023 supports.
- **API Gateway's 30 s cap** -> API Lambda timeout 29 s; the tutor LLM timeout is 20 s; everything slower is an SQS job.
- **Supabase free tier pauses** -> daily EventBridge keep-alive through the same queue.
- **Pooler vs prepared statements** -> `DB_NULLPOOL=true` and no statement cache on the transaction pooler.
- **Chicken-and-egg CORS** -> the Amplify origin is derived from `AWS_APP_ID` and `AWS_BRANCH` at build time.

## App Runner -> Amplify substitution paragraph
The assignment names AWS App Runner. App Runner stopped accepting new customers on April 30, 2026, and this account cannot create a service. As with Deal in 3.4, Amplify is used instead: it connects to GitHub, redeploys on every push to `main`, and gives a public HTTPS URL. For Trail, Amplify Hosting serves the front end and the Amplify backend (CDK) deploys the Python API as Lambda functions behind API Gateway, because Amplify Hosting's own compute runs Node.js only.

## Known issues and trade-offs
- **Cold starts:** the first request after idle takes about 2-5 s (Python imports). The price of near-zero idle cost.
- **Response size:** API Gateway/Lambda caps responses at 6 MB, so `GET /me/export` fails for very large accounts (carried from Phase 1 review).
- **YouTube:** transcript fetching from cloud IPs is blocked, so YouTube sources always go to `needs_input` and the user pastes the transcript (`ENABLE_YT_FETCH=false`).
- **Rate limiting:** only the API Gateway stage limit (global) plus per-user daily quotas; no per-IP limit yet (9A).
- **Email auth:** Supabase's built-in sender only reaches team members (2/hour); testers use password sign-in with auto-confirmed accounts.
- **Rewrite rule and Supabase URLs are console steps**, not code (listed in DEPLOY section 6).
- Weekly report rule exists but is disabled until Phase 8.

## Screenshot checklist (from BUILD_PLAN 6.2)
Full-screen Cmd+Shift+3 so the clock shows: (a) Trail on the Amplify URL, logged in, tutor citation open; (b) Amplify console All apps with Deal and Trail deployed; (c) the GitHub `trail` repo; (d) optional: Trail on his phone. Also useful: the Amplify build log showing the bundle size line, and the CloudWatch log of the migrate Lambda.
