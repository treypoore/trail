# Trail: Product Requirements (PRD)

This document covers lifecycle Phase 1 (problem framing) and Phase 3 (design and prototype) for agents. The technical design is in `ARCHITECTURE.md` and the AI behavior is in `AI_SPEC.md`.

## 1. Problem

Self-learners and career-switchers take in a lot of material: podcasts on the commute, YouTube tutorials, long-form articles and newsletters. Almost none of it sticks:

- **No retention mechanism.** Consumption is passive. Without retrieval practice, most new material fades within days.
- **No structure.** Ideas from a podcast never connect to the article that explained the same thing better. Learners can't see what they know or where the gaps are.
- **Bookmark graveyard.** "Save for later" becomes "never." Saved links pile up without being processed.
- **No accountability to a goal.** A career-switcher aiming for, say, data analytics can't tell whether this week's consumption moved them toward that goal or was just entertainment.

General chatbots don't fix this. They answer from the open web rather than from what the learner actually saved, they don't schedule review, and they keep no memory of a personal body of knowledge.

## 2. Target users and personas

All three personas share the same situation: they learn outside a formal course, use free or cheap content, and have limited time (30–60 minutes a day at most).

| Persona | Profile | Volume | Job to be done |
|---|---|---|---|
| **Marcus, the career-switcher** | 31, operations coordinator moving into data analytics; YouTube tutorials + podcasts | 5–10 sources/week | "Turn what I watch into skills I can prove in an interview." |
| **Aisha, the curious generalist** | 27, product designer; long-form articles, newsletters, history and science podcasts | 10–15 sources/week | "Stop forgetting the great stuff I read, and see how ideas connect." |
| **Dan, the upskilling professional** | 42, sales manager learning AI tooling for work; articles + vendor webinars | 3–5 sources/week | "Know enough to make good decisions, and prove to myself I'm progressing." |

**Ranked pain points:**
1. Forgetting what was consumed.
2. No way to test themselves on their own material.
3. Can't find "where did I hear that?" later.
4. No sense of progress against a goal.
5. Notes scattered across apps.

## 3. Product principles

These are inherited from Deal and adapted for Trail.

1. **One loop done end to end beats many half-features.** The core loop is *save → understand → review → ask*. The map and the report build on that loop; they never block it.
2. **Your sources, not the internet.** Every AI output traces back to the user's own saved text: tutor citations, card evidence and concept mentions.
3. **Show the AI's work.** Citations are clickable, evidence quotes are visible on card backs, and AI-generated labels are everywhere. The goal is a user who corrects the model, not one who trusts it blindly.
4. **The learner stays in control.** The user rates their own recall. They can edit, merge or delete any concept or card, and those edits improve the system (they are logged as corrections).
5. **Honest about limits.** If the sources don't cover a question, Trail says so. If a YouTube transcript can't be fetched, Trail asks for it instead of guessing.

## 4. Scope

### Release 1: Core Loop (must ship first, and must work deployed)

| # | Feature | AI component | Must work for pass |
|---|---|---|---|
| F1 | **Add a source**: paste an article URL, a YouTube URL, notes or a transcript. Processing runs in the background with a visible status. | Extraction, chunking, embeddings | Yes |
| F2 | **Library**: list of sources with status chips, plus a detail view (title, text preview, concepts found, cards made, retry and delete). | None | Yes |
| F3 | **Concept extraction**: each source yields named concepts with short definitions and evidence, merged across sources when they are the same idea. | Concept extraction + canonicalization | Yes |
| F4 | **Review session**: due cards (recall and multiple choice) generated from the user's sources; reveal, self-rate, and FSRS schedules the next review. The card back shows the evidence quote and source link. | Question generation + FSRS | Yes |
| F5 | **Grounded tutor**: chat that answers only from the user's sources with numbered citations. Clicking a citation shows the exact source passage. Out-of-scope questions get an honest "not in your sources." | RAG + citations | Yes |
| F6 | **Auth and account**: email + password sign-in (primary), magic link (team emails), data export, account deletion. | None | Yes |

### Release 2: Map and Report (ship after R1 is deployed and verified)

| # | Feature | AI component | Must work for pass |
|---|---|---|---|
| F7 | **Concept map**: interactive graph of concepts (nodes) and relationships (edges) across all sources, plus a list-view fallback. Clicking a node opens concept detail (definition with citation, sources, related concepts, mastery) with "Quiz me" and "Ask tutor" actions. | Relation extraction + cross-source linking | Yes |
| F8 | **Goal**: the user sets one active learning goal (free text plus an optional target date). | Goal embedding | Yes |
| F9 | **Weekly report**: what you actually learned versus your goal, covering sources processed, concepts added, reviews, retention, on-goal versus off-goal share, the strongest and weakest concepts, and a suggested focus for next week. Generated on demand and automatically each Monday. | Metrics in SQL + LLM narrative with numbers injected | Yes |

### Explicitly out of scope (and why)

| Excluded | Reason | Revisit |
|---|---|---|
| Audio upload and transcription (podcast MP3s) | Adds a speech-to-text vendor and long jobs; pasting a transcript covers it | v2 |
| PDF and EPUB upload | Parsing edge cases; pasted text covers MVP | v2 |
| Browser extension "save to Trail" | Separate build target | v2 |
| Server-side YouTube transcript fetching via proxies | YouTube blocks cloud IPs, and proxies add cost and ToS risk | Never via proxies; official API if one appears |
| LLM grading of free-text answers | Reliability risk; self-rating is the proven SRS pattern | v2, as optional feedback that never sets the rating |
| Shared or collaborative maps, social features | Changes the data model and privacy posture | 1-year roadmap |
| Native mobile apps | A responsive web app is enough; PWA-installable | v2 |
| Streaming tutor responses | Citation validation is simpler on complete responses | v1.1 |
| Personalized FSRS parameters (optimizer) | Needs about 1,000+ reviews per user | Phase 6 of lifecycle: rules now, learned later |
| Non-English sources | Prompts and evals are English-only | 1-year roadmap |

## 5. User flows

### Flow A: first run to first review (target: under 5 minutes)
1. **Sign in** with email + password (or a magic link, or Google if enabled). New users land on **Today**.
2. **Empty state:** "Paste something you learned from recently." The add-source box is front and center (paste-first onboarding; the goal prompt comes after the first source).
3. **Paste** an article URL. A source card appears with live status: `Queued → Reading → Splitting → Finding concepts → Writing questions → Ready`. Typical time is 20–60 seconds.
4. **When ready**, the card shows "7 concepts · 12 questions" and a toast offers "Start your first review (12 cards)."
5. **Prompt to set a goal** (one field, skippable): "What are you learning toward?"
6. **Review:** card front → *Show answer* → the back shows the answer, an evidence quote with a source link, and four buttons (Again, Hard, Good, Easy), each with the next interval ("<10m", "1d", "3d", "8d").
7. **Session summary:** cards reviewed, % recalled, and when the next review is due.

### Flow B: ask the tutor
1. Open **Tutor**. The scope selector defaults to "All my sources" (optionally one source or one concept).
2. Ask "What's the difference between spacing and interleaving?"
3. The answer arrives (a non-streamed response with a typing indicator) with inline numbered citations [1][2]. Clicking a citation opens a drawer with the source title and the cited passage highlighted.
4. If nothing relevant was retrieved: "I couldn't find that in your sources. Try adding a source about it.", with a button that opens Add Source. There is no general-knowledge answer.

### Flow C: YouTube transcript needed
1. The user pastes a YouTube URL. The pipeline tries the transcript fetch. In prod this usually fails because of cloud IP blocking.
2. The source moves to `needs_input`. The card says: "YouTube didn't share the transcript with us. Open the video → ⋯ → Show transcript → copy and paste it here." It shows an inline textarea and a **Continue** button.
3. When the user pastes, the pipeline resumes from extraction.

### Flow D: the map (R2)
1. Open **Map**. A force-directed graph shows concepts sized by importance and colored by mastery (not started, learning, solid), with edges labeled on hover.
2. Filters: goal-related only, one source, minimum importance. A toggle switches to **List view** (an accessible table).
3. Clicking a node opens a side panel with the definition (with citation), sources that mention it, related concepts, mastery, **Quiz me** (a review session filtered to this concept) and **Ask tutor** (scope set to this concept).
4. Edit actions: rename, edit the definition, merge into another concept, delete. Each edit is logged as a correction.

### Flow E: weekly report (R2)
1. Every Monday at 08:00 in the user's timezone, or whenever the user taps **Generate this week's report**.
2. The report shows metric tiles (sources, new concepts, reviews, recall rate, streak days), a goal-alignment bar (on-goal versus off-goal concepts), the top 3 strongest and top 3 weakest concepts, and a 3–5 sentence narrative with a "Focus next week" list. Every number comes from the metrics payload.

## 6. Screens

| Screen | Primary width | Key components |
|---|---|---|
| Sign in | 390 | Email + password form (primary), "Email me a link instead" option, optional Google button, friendly error states (wrong password, rate limited) |
| Today (home) | 390 / 1280 | Due-count hero + "Start review", add-source box, recent sources with status, goal chip, R2 report teaser |
| Add Source (modal) | 390 | Tabs: Link · Notes · Transcript; optional title; size counter; submit |
| Library | 1280 | Sources table/cards with status filter and search; empty state |
| Source detail | 1280 | Title, kind, status, retry; "Needs transcript" panel; text preview; concepts list; cards list (edit and suspend); delete |
| Review session | 390 | Card front/back, MCQ options, rating buttons with intervals, evidence + source link, progress bar, keyboard shortcuts (1–4, space) |
| Tutor | 1280 (works at 390) | Thread list, message list, citation chips, citation drawer, scope selector |
| Map (R2) | 1280 | Graph canvas, filters, legend, node side panel, list-view toggle |
| Report (R2) | 1280 | Metric tiles, alignment bar, strongest/weakest lists, narrative, focus list, past reports |
| Settings | 390 | Goal, timezone, daily new-card limit (default 20), desired retention (default 0.90), export data, delete account |

**Design system:** shadcn/ui on Tailwind. The palette is neutral with one accent (a trail green such as `emerald-600`) for primary actions. Mastery colors are reserved for the map and stats: slate = not started, amber = learning, emerald = solid. A small "AI" badge sits on every AI-generated text block. Respect `prefers-reduced-motion`, keep all controls keyboard-reachable, and meet WCAG AA contrast.

## 7. Success criteria

| Criterion | Target (first 90 days after launch) |
|---|---|
| Activated users who complete a first review session | ≥ 60% |
| Median time from sign-up to first review | < 5 min |
| D7 retention (reviewed on ≥ 2 distinct days in week 1) | ≥ 35% |
| Average review recall rate (non-"Again" share), weeks 2–4 | 80–90% (FSRS desired retention 0.90) |
| Tutor answers with ≥ 1 valid citation (in-scope questions) | ≥ 95% |
| Users who agree "Trail helped me remember what I consumed" (in-app survey at day 14) | ≥ 60% |

## 8. Business context (for the lifecycle presentation)

- **Model:** freemium. Free covers 10 sources/month and 30 tutor questions/month. Pro at **$8/month** is unlimited within fair use and adds weekly reports, the map and export.
- **Competitors** (James re-checks current features before presenting, because these products change fast): Anki and RemNote (strong SRS, but cards are mostly hand-made), Readwise (resurfaces highlights), Google NotebookLM and Notion AI (grounded Q&A and study aids over uploaded documents), and raw ChatGPT or Claude (no persistent personal corpus or review schedule).
- **Wedge:** Trail combines *cards auto-generated from everyday consumption (links, transcripts, notes)*, *FSRS scheduling*, a *cross-source concept map* and a *goal-vs-actual weekly report* in one loop, built around the learner's goal rather than around a single document set.
