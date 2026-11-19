# Trail: Progress Tracker

The agents update this file at the end of every phase and whenever they get blocked. James reads it first after stepping away. Keep it current and short: details go in `BUILD_LOG.md`.

## Current status
- **Current phase:** Phase 0, not started
- **Last verified:** n/a
- **Live URLs:** web: n/a · API: n/a
- **Release:** R1 ☐ local · ☐ deployed  |  R2 ☐ local · ☐ deployed

## Phase checklist
| Phase | Status | Verified on | Commit/tag | Notes |
|---|---|---|---|---|
| 0 Foundation | ☐ | | | |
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
- [ ] GitHub repo `trail` created (private) and kit pushed
- [ ] Docker Desktop running
- [ ] `.env` created from `.env.example` with Trail-only API keys (Anthropic, OpenAI) and spend limits set at each provider
- [ ] Supabase `trail-dev` project created; URL, anon key, service-role key and pooler strings in `.env`; `http://localhost:5173` added to Auth URLs
- [ ] (Phase 6) Free-plan credits checked; Supabase `trail-prod` created; `scripts/put_secrets.sh` run
- [ ] (Phase 6) Amplify app created from GitHub `main`; Hosting env vars set; alarm email subscription confirmed

## Model IDs confirmed (Phase 0, task 7)
| Var | Value | Confirmed against docs on |
|---|---|---|
| LLM_MODEL_SMART | | |
| LLM_MODEL_FAST | | |
| EMBEDDING_MODEL | | |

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
_None yet. Agents add here, one bullet each: question, why it matters, proposed default._

## Blockers
_None._
