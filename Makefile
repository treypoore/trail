# Trail developer commands. Run `make help` for the list (mirrors CLAUDE.md section 6).
#
# Notes:
# - Never sources .env: pydantic-settings reads the repo-root .env from Python.
# - Backend code runs with PYTHONPATH=src from backend/, because macOS can flag the editable
#   trail.pth as "hidden" and Python 3.12.10+ skips hidden .pth files.
# - Works with GNU Make 3.81 (macOS default): no .ONESHELL, multi-line recipes use `\`.

SHELL := /bin/bash
.DEFAULT_GOAL := help

# Homebrew (uv) lives in /opt/homebrew/bin; node, npm and docker in /usr/local/bin.
# Prepend both so targets work from a bare shell; missing dirs are harmless.
export PATH := /opt/homebrew/bin:/usr/local/bin:$(PATH)
# Make 3.81 execs simple recipe lines without a shell and looks them up on its ORIGINAL PATH,
# so resolve the tools to absolute paths once (falls back to the bare name if not found).
UV     := $(shell PATH="$(PATH)" command -v uv || echo uv)
DOCKER := $(shell PATH="$(PATH)" command -v docker || echo docker)

BACKEND  := backend
FRONTEND := frontend
API_HOST := 127.0.0.1
API_PORT := 8000
# Run backend Python with src on the path (see note above). Use from inside backend/.
PY_RUN   := PYTHONPATH=src uv run --no-sync

.PHONY: help setup dev db-up db-down test test-backend test-web e2e lint format \
        migrate migration eval seed lambda-bundle

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Install backend (uv) and frontend (npm) deps, start Docker Postgres, migrate
	cd $(BACKEND) && uv sync --locked
	cd $(FRONTEND) && npm ci
	$(MAKE) db-up
	$(MAKE) migrate

db-up: ## Start the local pgvector Postgres (port 54329) and wait until healthy
	$(DOCKER) compose up -d --wait db

db-down: ## Stop the local Postgres (data volume is kept)
	$(DOCKER) compose down

dev: db-up ## Run the API (:8000), the local worker and the web app (:5173) together
	$(UV) run --project $(BACKEND) --no-sync honcho -f Procfile.dev start

test: test-backend test-web ## Backend pytest + frontend vitest

test-backend: db-up ## pytest only (uses Docker Postgres trail_test; resets its app schema)
	cd $(BACKEND) && uv run --no-sync pytest

test-web: ## vitest only
	cd $(FRONTEND) && npm test

# Playwright starts (or reuses) Vite itself. The API is reused if already up (e.g. `make dev`),
# otherwise started here in the background and stopped when the tests finish.
e2e: ## Playwright golden-path tests against the local stack
	@if curl -sf http://localhost:$(API_PORT)/healthz >/dev/null; then \
	  echo "e2e: reusing the API already running on :$(API_PORT)"; \
	  cd $(FRONTEND) && npm run e2e; \
	else \
	  echo "e2e: starting the API on :$(API_PORT) for this run"; \
	  cd $(BACKEND); \
	  $(PY_RUN) uvicorn --factory trail.main:create_app --host $(API_HOST) --port $(API_PORT) --log-level warning & \
	  api_pid=$$!; \
	  trap 'kill $$api_pid 2>/dev/null || true; wait $$api_pid 2>/dev/null || true' EXIT; \
	  for _ in $$(seq 1 60); do \
	    curl -sf http://localhost:$(API_PORT)/healthz >/dev/null && break; sleep 0.5; \
	  done; \
	  curl -sf http://localhost:$(API_PORT)/healthz >/dev/null || { echo "e2e: API did not start"; exit 1; }; \
	  cd ../$(FRONTEND) && npm run e2e; \
	fi

lint: ## ruff check + ruff format --check + eslint + tsc (tsc -b)
	cd $(BACKEND) && uv run --no-sync ruff check .
	cd $(BACKEND) && uv run --no-sync ruff format --check .
	cd $(FRONTEND) && npm run lint
	cd $(FRONTEND) && npm run typecheck

format: ## ruff format + prettier
	cd $(BACKEND) && uv run --no-sync ruff format .
	cd $(FRONTEND) && npm run format

# Targets whatever DATABASE_URL points at (.env, read by Python). That is Docker by default; if
# .env points at a Supabase project, this migrates that project.
migrate: ## alembic upgrade head (DATABASE_URL from .env)
	cd $(BACKEND) && $(PY_RUN) alembic upgrade head

migration: ## alembic revision --autogenerate (usage: make migration m="msg"); hand-review it
	@if [ -z "$(m)" ]; then echo 'usage: make migration m="describe the change"' >&2; exit 1; fi
	cd $(BACKEND) && $(PY_RUN) alembic revision --autogenerate -m "$(m)"

# Costs real money (Anthropic + OpenAI calls). Guarded: requires CONFIRM=1. Optional ONLY=<suite>.
eval: ## Run docs/EVALS.md suites against real APIs (costs money; needs CONFIRM=1)
	@echo "WARNING: make eval calls real, billable LLM and embedding APIs. Ask James first."
	@if [ "$${CONFIRM:-}" != "1" ]; then \
	  echo "Refusing to run without CONFIRM=1 (e.g. make eval CONFIRM=1 ONLY=ingest)."; exit 1; \
	fi
	@echo "make eval: not implemented until Phase 3 (first eval suite)." >&2; exit 1

seed: ## Load evals/fixtures as a demo user's sources (local only)
	@echo "make seed: not implemented until Phase 2 (sources and ingestion pipeline)." >&2; exit 1

lambda-bundle: ## Build the Lambda package into .build/lambda and print its unzipped size (< 200 MB)
	@echo "make lambda-bundle: not implemented until Phase 6 (deploy R1 to Amplify)." >&2; exit 1
