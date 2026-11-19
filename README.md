# Trail

Trail is a personal learning app for self-learners and career-switchers who consume podcasts, YouTube and articles but retain little of it. Paste a link, notes or a transcript, and Trail builds a concept map that links ideas across all your sources, quizzes you with FSRS spaced repetition using questions generated from what you saved (each with a verbatim evidence quote), offers a tutor that answers only from your own sources with a citation for every claim, and writes a weekly report comparing what you actually learned with your stated goal. Built with React + Vite on AWS Amplify Hosting, a FastAPI Python Lambda backend, Supabase Postgres + pgvector, and Anthropic Claude. Built for AIML-515 (AI Integration Capstone, Indiana Wesleyan University).

**New here? See [KICKOFF.md](KICKOFF.md)** for account setup, keys and how the build runs. Project docs live in [`docs/`](docs/) (start with `docs/PROGRESS.md`).

## Quickstart

Prerequisites: Docker Desktop (running), Node 22+, Python 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
cp .env.example .env   # then fill in your keys (never commit .env)
make setup             # install backend + frontend deps, start Docker Postgres (port 54329)
make dev               # API on :8000, local worker, web app on :5173
```

Other commands: `make test`, `make lint`, `make e2e` (run `make help`, or see `CLAUDE.md` §6, for the full list).
