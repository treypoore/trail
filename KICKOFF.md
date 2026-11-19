# Trail: Start Here (for James)

This kit lets Claude Code's agents build Trail with as little hands-on work from you as possible. You set up a few accounts and keys, type one command per phase, and approve anything that costs money. The agents plan, code, test, review and independently verify each phase, then log everything you'll need for your reports.

## What's in the kit

| File | What it's for |
|---|---|
| `CLAUDE.md` | The rulebook every agent loads automatically: stack, non-negotiables, workflow |
| `docs/BUILD_PLAN.md` | The step-by-step plan: 11 phases, each with tasks, pass/fail checks and your manual steps |
| `docs/PRD.md` | What Trail does and for whom: features, user flows, screens |
| `docs/ARCHITECTURE.md` | How it's built: stack, folders, database tables, API endpoints, background jobs |
| `docs/AI_SPEC.md` | Exactly how every AI feature works, plus the guardrails |
| `docs/DECISIONS.md` | Every technology choice, made with the same reasoning you used for Deal |
| `docs/SECURITY.md` | Security, privacy and responsible-AI controls (your 5.4 evidence map) |
| `docs/EVALS.md` | How AI quality is measured and the pass gates |
| `docs/DEPLOY.md` | AWS deployment runbook: everything through AWS Amplify (Hosting + a Python Lambda backend), like Deal |
| `docs/PROGRESS.md` | **Check this first whenever you come back.** Where things stand |
| `docs/BUILD_LOG.md` | Agents log prompts, time, bugs and fixes here; it feeds your reports |
| `.claude/agents/` | 7 specialist agents: backend, AI, frontend, DevOps, tests, reviewer, verifier |
| `.claude/skills/build-phase/` | The `/build-phase N` command that runs a whole phase |
| `.claude/settings.json` | Safety rails: agents can't read your keys, and they must ask before pushes, paid evals or AWS changes |
| `evals/` | Sample sources and gold questions used to grade the AI |

## One-time setup (about 30–45 minutes)

1. **Make the repo.**
   - Create a private GitHub repo named `trail`.
   - Unzip this kit into a folder named `trail` (no spaces or parentheses in the name; that's what tripped up the Deal folder).
   - In Terminal:
     ```
     cd ~/Desktop/trail
     git init && git add . && git commit -m "chore: agent handoff kit"
     git branch -M main
     git remote add origin https://github.com/<you>/trail.git
     git push -u origin main
     ```
2. **Install the tools** (skip any you already have):
   - Docker Desktop (open it so it's running)
   - Node 20+
   - `uv` (`brew install uv`)
   - The AWS CLI v2 (`brew upgrade awscli`)
   - The GitHub CLI (`brew install gh`, then `gh auth login`)
3. **Make Trail-only API keys.** Just like your "Deal local dev" key, use dedicated keys so you can revoke them:
   - Anthropic Console → API key **plus a monthly spend limit**.
   - OpenAI Platform → API key (it's only used for embeddings, so it's cheap) **plus a usage limit**.
4. **Create a Supabase project** named `trail-dev` (free plan, East US region). From Project Settings, copy:
   - the Project URL
   - the anon key
   - the service-role key
   - the **Session pooler** and **Transaction pooler** connection strings

   Then go to Auth → URL Configuration and add `http://localhost:5173` as the Site URL.
5. **Fill in your keys:**
   ```
   cp .env.example .env
   open -e .env
   ```
   Paste the values and save. Do the same for `frontend/.env.local` once Phase 0 creates the `frontend` folder. **The agents are blocked from reading these files**, so your keys stay private.
6. **Start Claude Code** in the repo folder: `cd ~/Desktop/trail` then `claude`.

## Running the build

Type one command per phase, in order:

```
/build-phase 0
```

When it finishes, it tells you what now works, what it verified, and what you need to prep for the next phase. Then you run `/build-phase 1`, and so on through 10.

**Your manual steps, all in one place:**

| Phase | What you do | Time |
|---|---|---|
| 0 | Repo, keys, Docker (the setup above) | Done already |
| 1 | Supabase `trail-dev` setup; create a test user in the dashboard; one password login and one magic-link login | 5 min |
| 3, 5 | Approve the first `make eval` run (it costs a few cents) | 1 min |
| 4 | Do a 10-card review session and give a thumbs up or down on card quality | 10 min |
| 5 | Ask the tutor 3 questions of your own | 5 min |
| 6 | **Approve the AWS plan** (about $1–5/month; it's all serverless). Create Supabase `trail-prod`. Run `scripts/put_secrets.sh` to enter secrets privately. Create the Amplify app from GitHub in the console (like Deal) and paste in the env vars it lists. Confirm the alarm email | 30 min |
| 8 | Approve turning on the weekly report schedule; set your own learning goal | 5 min |
| 9 | Screenshot AWS Cost Explorer for the report | 2 min |

**When you come back after stepping away:** open `docs/PROGRESS.md`. It shows the current phase, the latest verification and any questions waiting for you.

## How this maps to your assignments

| Assignment | Phases that produce it | What to pull from |
|---|---|---|
| 5.2 Discussion: problem framing and technical definition | Ready now | `PRD.md` §1–4, `ARCHITECTURE.md` §1–2, `DECISIONS.md` |
| 5.3 Build your second app in an IDE with AI agents | 0–5 | `BUILD_LOG.md` (prompts, time, subagents), `PROGRESS.md`, screenshots in `docs/evidence/` |
| 5.4 Security, testing and responsible AI | 9 (plus evidence from every phase) | `docs/TEST_REPORT.md` (generated in Phase 9), `SECURITY.md` §10, eval summary |
| 6.2 Deploy your second app to AWS (paste the adapted "one prompt" from BUILD_PLAN Phase 6) | 6 (plus auto-deploys in 7–8) | `docs/DEPLOYMENT_REPORT_NOTES.md`, the screenshot checklist in Phase 6, `scripts/aws_status.sh`, the demo account, `DEPLOY.md` §11 "As built", the App Runner → Amplify rationale (D2, same story as Deal's 3.4) |
| 6.3 Showcase | 10 | Live URL, `docs/DEMO_SCRIPT.md` |
| 6.4 Full lifecycle presentation | 10 | `docs/LIFECYCLE_SUMMARY.md`, `BUILD_LOG.md` metrics ("built faster than Deal") |

**If time is tight:** Phases 0–6 give you a deployed, working core (add sources → concepts → spaced-repetition review → grounded tutor). That alone meets "it must work." Phases 7–8 add the concept map and the weekly report.

## If something goes wrong

- **A phase fails verification 3 times:** the agents stop and write a blocker report in `PROGRESS.md`. Read it, then paste it into a Claude chat for a plain-English explanation and options.
- **An agent asks to do something you don't understand:** say "explain this in plain terms before I approve."
- **You want to change scope:** edit `docs/PRD.md` §4 (or ask Claude to), and log the decision in `DECISIONS.md` so every agent sees it.
- **Costs:** Anthropic and OpenAI spend limits, plus `LLM_DAILY_BUDGET_USD=5` in the app, cap AI spend. After grading, delete the Amplify app in the console (that removes the backend too), then follow `DEPLOY.md` §10.
