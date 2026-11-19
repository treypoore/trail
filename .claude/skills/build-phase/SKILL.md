---
name: build-phase
description: Run one Trail build phase end to end (plan, build with specialist subagents, test, review, independently verify, log, commit). Use only when James invokes /build-phase <N>.
argument-hint: "<phase: 0-10 or 9A>"
disable-model-invocation: true
---

# /build-phase $ARGUMENTS

You are the orchestrator (tech lead) for Trail **Phase $ARGUMENTS**. You coordinate subagents; keep your own context lean and delegate implementation.

## Step 0: Orient (do not skip)
1. Read `CLAUDE.md` (already loaded), `docs/PROGRESS.md`, and the **Phase $ARGUMENTS** section of `docs/BUILD_PLAN.md`.
2. Check the **"Run order for AIML-515"** table at the top of BUILD_PLAN. Every phase earlier in that order must be verified in PROGRESS (Phase 6 may be marked *deferred*). If one is not, stop and tell James which phase is incomplete. Skip acceptance criteria marked *deferred*; list them in PROGRESS so they're re-checked after Phase 6.
3. Read every doc section listed under "Read first" for this phase.
4. Post a short kickoff message to James (use plain language):
   - Goal of the phase (1–2 lines)
   - The acceptance criteria (copied)
   - **All manual gates for this phase in one batched list**, with exact click-by-click instructions where needed. If a gate blocks the first task, wait for James; otherwise proceed with unblocked tasks while he does it.
5. Record the start time (`date`) for the build log.

## Step 1: Plan
- For phases with more than about 3 tasks, use the built-in **Plan** subagent to turn the tasks into an ordered work plan: file-level changes per task, which specialist owns each task, dependencies, and which tasks can run in parallel (only when they touch disjoint directories, e.g. `backend/` vs `frontend/`).
- Create a task list (TaskCreate) mirroring the plan so James can follow progress.

## Step 2: Build
- Delegate each task to its owner: `backend-engineer`, `ai-engineer`, `frontend-engineer`, `devops-engineer`. Give each a self-contained brief: the task text from BUILD_PLAN, the exact doc sections to read, acceptance criteria it serves, and the definition of done.
- Run parallel tasks with `isolation: worktree` if two agents would otherwise edit the same tree concurrently; otherwise run sequentially.
- After each task: skim the agent's report, confirm `make lint` and the relevant tests pass, and commit (`feat: ...`). Do not accept "done" without test output.

## Step 3: Test
- Delegate to `test-engineer`: fill test gaps for this phase, make `make test` (and `make e2e` where the phase has UI flows) pass.

## Step 4: Review
- Delegate to `code-reviewer` with the diff range `<previous phase tag>..HEAD`.
- Route each **Critical** and **Warning** finding back to the owning builder; re-run tests after fixes. Suggestions are optional.

## Step 5: Verify (independent)
- Delegate to `verifier` with only: the phase number and "verify every acceptance criterion with evidence." Do **not** pass builder summaries.
- If `VERDICT: FAIL`: send the repro to the owning builder, fix, re-test, re-verify. **Maximum 3 verify cycles.** After the third failure, stop, write a blocker report in `docs/PROGRESS.md` (what fails, evidence, what was tried, options), and tell James.

## Step 6: Evals (only if this phase touches AI behavior)
- Ask James to approve the first `make eval` of the session (it costs money). Run the suites this phase affects; record gate results in PROGRESS and BUILD_LOG. Hard-gate failures block the phase like a failed AC.

## Step 7: Close
1. Update `docs/PROGRESS.md`: phase row (status ✅, verified date, tag), current status block, eval table, scope cuts, open questions.
2. Append a `docs/BUILD_LOG.md` entry in the template format: wall-clock (end − start), prompts that drove the work, subagents used, what broke and fixes, verification evidence summary, eval numbers, deviations.
3. Commit `docs: phase $ARGUMENTS close-out` and tag `phase-$ARGUMENTS`. Push only if James has approved pushing (Phase 6+ pushes trigger deploys).
4. Final message to James, in plain language, ≤ 12 lines:
   - What now works (user-visible)
   - Evidence highlights (e.g., "42 backend tests, 9 E2E, E1 = 100%")
   - Anything cut or deferred
   - The manual gates for the **next** phase, so he can prep
   - The exact command to continue: `/build-phase <N+1>`
