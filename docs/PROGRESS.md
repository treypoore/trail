# Trail: Progress Tracker

The agents update this file at the end of every phase and whenever they get blocked. James reads it first after stepping away. Keep it current and short: details go in `BUILD_LOG.md`.

## Current status
- **Current phase:** Phase 0 ✅ verified. Next: Phase 1 (data model, auth and account)
- **Last verified:** Phase 0 on 2026-11-19 (verifier: AC0.1–AC0.5 PASS at a7492ee)
- **Live URLs:** web: n/a · API: n/a
- **Release:** R1 ☐ local · ☐ deployed  |  R2 ☐ local · ☐ deployed

## Phase checklist
| Phase | Status | Verified on | Commit/tag | Notes |
|---|---|---|---|---|
| 0 Foundation | ✅ | 2026-11-19 | `phase-0` | 48 backend + 22 frontend tests, 10 E2E; Tailwind v4 (no tailwind.config.ts); `tsc -b` type-check |
| 1 Data + auth | ☐ | | | |
| 2 Ingestion | ☐ | | | |
| 3 Concepts | ☐ | | | |
| 4 Review (FSRS) | ☐ | | | |
| 5 Tutor | ☐ | | | |
| 6 Deploy R1 | ⏸ deferred to Workshop 6 (run order) | | | |
| 7 Map | ☐ | | | |
| 8 Goals + report | ☐ | | | |
| 9A Local test + security pass (5.4) | ☐ | | | |
| 9 Hardening (prod items) | ☐ | | | |
| 10 Release package | ☐ | | | |

## Environment checklist (James)
- [x] GitHub repo `trail` created (private) and kit pushed (`origin` = treypoore/trail, `gh` authed)
- [x] Docker Desktop running
- [ ] `.env` created from `.env.example` (file exists; agents can't check its contents; needed from Phase 3) with Trail-only API keys (Anthropic, OpenAI) and spend limits set at each provider
- [ ] Supabase `trail-dev` project created; URL, anon key, service-role key and pooler strings in `.env`; `http://localhost:5173` added to Auth URLs
- [ ] (Phase 6) Free-plan credits checked; Supabase `trail-prod` created; `scripts/put_secrets.sh` run
- [ ] (Phase 6) Amplify app created from GitHub `main`; Hosting env vars set; alarm email subscription confirmed

## Model IDs confirmed (Phase 0, task 7)
| Var | Value | Confirmed against docs on |
|---|---|---|
| LLM_MODEL_SMART | `claude-sonnet-5-5` (unchanged) | 2026-11-19, platform.claude.com/docs/en/models/overview |
| LLM_MODEL_FAST | `claude-haiku-5-5` (unchanged) | 2026-11-19, platform.claude.com/docs/en/models/overview |
| EMBEDDING_MODEL | `text-embedding-3-small`, 1536-d default (unchanged) | 2026-11-19, developers.openai.com/api/docs/guides/embeddings |

## Eval gates (latest run)
| Gate | Target | Latest | Run date | Prompt versions |
|---|---|---|---|---|
| E1 Citation validity | = 100% | | | |
| E2 Stored card evidence | = 100% (gen ≥ 85%) | | | |
| E3 Report numbers | = 100% | | | |
| E4 In-scope / refusal | ≥ 90% / ≥ 90% | | | |
| E5 Faithfulness | ≥ 0.90 | | | |
| E6 Concept recall | ≥ 80% | | | |
| E7 Merge recall / false merges | ≥ 75% / 0 | | | |
| E8 Injection | 0 fails | | | |
| E9 Retrieval hit@8 | ≥ 0.85 | | | |

## Scope cuts (made to protect the "must work" bar)
_None yet._

## Open questions for James
_None open._ Resolved 2026-11-19 by James:
- `tsc -b` (every tsconfig has `noEmit`) satisfies the `tsc --noEmit` wording in CLAUDE.md §6 / BUILD_PLAN; `make lint` and CI run `npm run typecheck`.
- API security headers (SECURITY §5: HSTS, nosniff, Referrer-Policy, X-Frame-Options) are added in **Phase 9A**.

## Blockers
_None._ (Local Postgres stale-lock blocker resolved 2026-11-19: James reset the volume, and `trail_test` + pgvector are confirmed.)
