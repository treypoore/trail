# Trail: Build Log

Append one entry per phase (and per significant fix loop). It feeds the 5.3/5.4/6.2 reports and the 6.4 lifecycle presentation ("time saved", "prompts that worked", "build #2 versus Deal"). Agents write it; James adds the "James's time" and "User feedback" lines.

Use the same structure every time:

```
## Phase N: <name>  (YYYY-MM-DD)
- Agent wall-clock: <h:mm>   |  James's hands-on time: <min>
- Prompts that drove the work (verbatim or near-verbatim, most effective first):
  1. "<prompt>" → <what it produced>
- Subagents used: <names + what each did>
- What broke and how it was fixed:
  - <symptom> → <root cause> → <fix> (commit <sha>)
- Verification evidence: <commands run + key output lines / test counts / screenshots saved to docs/evidence/phase-N/>
- Eval results (if run): <gate: value>
- Scope cuts / deviations: <none | what and why>
- User feedback (James / testers): <quote + resulting change>
```

---

<!-- Entries start below this line -->

## Phase 0: Foundation and scaffold  (2026-11-19)
- Agent wall-clock: 0:58 (23:43 → 00:42 EST, including about 15 min stalled on a full disk)  |  James's hands-on time: ~2:00 (installing Homebrew and Docker, creating API keys and the Supabase project, filling in .env, freeing disk space, fixing the GitHub workflow permission)
- Prompts that drove the work:
  1. "/build-phase 0" → the orchestrator ran Plan → three parallel builders (root/docker, backend/, frontend/) → Makefile/CI → test pass → review → fixes → independent verify.
  2. The Plan subagent prompt asked for **interface contracts first** (module path, uvicorn command, /healthz shape, VITE_API_BASE_URL, test DB URL, lint/test commands, how AC0.5 is enforced). This let the backend and frontend agents build in parallel with no rework.
  3. The verifier got only "verify every acceptance criterion with evidence", with no builder summaries.
- Subagents used:
  - **Plan:** the work plan and contracts.
  - **devops-engineer:** .gitignore, README, docker-compose and the pgvector init (T1–T2); the Makefile, honcho Procfile.dev and CI with actionlint, gitleaks and the audits (T5–T6).
  - **backend-engineer:** the FastAPI skeleton (T3), then the review fixes.
  - **frontend-engineer:** Vite/React/Tailwind v4/shadcn, the AppShell and the health card (T4).
  - **test-engineer:** env parity in both directions, repo hygiene and error-envelope tests.
  - **code-reviewer:** 0 Critical, 5 Warnings.
  - **verifier:** PASS.
  - The orchestrator confirmed the model IDs (T7) by web search and wrote PROGRESS (T8).
- What broke and how it was fixed:
  - **Disk full (ENOSPC) mid-build:** git said "not a git repository" and all commands failed. Root cause: the Mac's disk was full; Trail itself uses about 250 MB. Fix: stopped the builders, and James freed space (13 GB). .git turned out to be intact, and the builders resumed with their context.
  - **Stale Postgres lock file:** `trail-db` was stuck restarting with `bogus data in lock file "postmaster.pid"`, left by the disk-full event. Fix: James ran `docker compose down -v && make db-up`.
  - **`import trail` failed under `uv run`:** macOS set the UF_HIDDEN flag on the editable `trail.pth` in `.venv`, and Python 3.12.10+ skips hidden .pth files. Fix: `pythonpath=["src"]` for pytest, and `PYTHONPATH=src` in the Procfile, Makefile and CI (7f2da05, ac10559).
  - **shadcn CLI:** it hung on an interactive init and pulled in an unrelated npm package `cn`. Fix: wrote components.json by hand, removed `cn`, and pointed imports at `@/lib/utils`.
  - **`tsc --noEmit` checked nothing:** with project references it has no files of its own to check. Fix: use `tsc -b` (noEmit in every tsconfig). Approved by James.
  - **Review warnings (91db2c4):**
    - 500s lacked CORS headers. Fix: an ASGI UnhandledErrorMiddleware inside CORS.
    - The worker DB URL didn't fall back to DATABASE_URL in prod.
    - CORS didn't match SECURITY §5 (credentials, PUT, missing Idempotency-Key).
    - The module-level `app` read the real .env at import. Fix: `uvicorn --factory`.
- Verification evidence:
  - **AC0.1:** a fresh clone ran `make setup` (exit 0, 9.4 s), then `make dev`; /healthz returned 200 {"status":"ok"}.
  - **AC0.2:** Playwright saw all seven nav items and "API: ok" with 0 console errors, and "API: unreachable" with the API down. Screenshots: docs/evidence/phase-0/.
  - **AC0.3:** `make test` (48 pytest + 22 vitest) and `make lint` exit 0; actionlint clean.
  - **AC0.4:** the `git ls-files` check returns nothing.
  - **AC0.5:** 31 Settings fields equal the 35 example names minus 4 VITE_*; 12 parity and hygiene tests pass.
  - **Also:** `make e2e` 10/10 (desktop-1280 and mobile-390, axe with 0 violations); gitleaks, pip-audit and npm audit clean.
  - First GitHub CI run failed: `test_defaults_boot_without_env_file` assumed no process env, but CI sets `ENV=test` → test now clears every Settings env var first → CI green (post-tag fix commit; `phase-0` tag left on 565b810).
- Eval results: n/a (no AI behavior in this phase).
- Scope cuts / deviations:
  - **Tailwind v4** has no tailwind.config.ts.
  - **TypeScript** is pinned to 5.9, because typescript-eslint and openapi-typescript don't support 7.
  - **honcho** was added as a backend dev dependency.
  - **Unimplemented make targets** (migrate, seed, eval, lambda-bundle) exit 1 with a "Phase N" message.
  - **DB URLs** use `Field(repr=False)` rather than SecretStr.
  - **API security headers** are deferred to 9A (James).
- User feedback (James / testers): approved both proposed defaults (`tsc -b`; security headers in 9A).
