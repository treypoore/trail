#!/usr/bin/env bash
# Real migrate smoke: run trail.migrate_handler.handler from the built bundle, inside the Lambda
# Python 3.12 image, against a throwaway pgvector Postgres on a private Docker network.
# Runs the handler TWICE (1st upgrades to head, 2nd must be a no-op). Local Docker only; the
# credentials below are throwaway and the container is removed on exit.
# Usage: scripts/smoke_migrate.sh [BUNDLE_DIR] [public|extensions]
#   second arg: schema holding the pgvector extension (Supabase uses "extensions"). Default public.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUNDLE="${1:-$REPO_ROOT/.build/lambda}"
case "$BUNDLE" in /*) ;; *) BUNDLE="$REPO_ROOT/$BUNDLE";; esac
EXT_SCHEMA="${2:-public}"
[ -f "$BUNDLE/trail_migrations/env.py" ] || { echo "no bundle at $BUNDLE (run make lambda-bundle)" >&2; exit 1; }
# Revision id of the newest migration file (file names and revision ids can differ).
LAST_FILE="$(find "$REPO_ROOT/backend/alembic/versions" -name '[0-9]*.py' | sort | tail -1)"
HEAD_EXPECTED="$(sed -n 's/^revision[^"]*"\([^"]*\)".*/\1/p' "$LAST_FILE" | head -1)"
[ -n "$HEAD_EXPECTED" ] || { echo "could not read head revision from $LAST_FILE" >&2; exit 1; }

SUFFIX="$$"
NET="trail-migrate-smoke-$SUFFIX"; DB="trail-migrate-pg-$SUFFIX"
cleanup() { docker rm -f "$DB" >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker network create "$NET" >/dev/null
docker run -d --name "$DB" --network "$NET" -e POSTGRES_USER=trail -e POSTGRES_PASSWORD=smoke \
  -e POSTGRES_DB=trail pgvector/pgvector:pg16 >/dev/null
for _ in $(seq 1 40); do
  docker exec "$DB" pg_isready -U trail -d trail >/dev/null 2>&1 && break; sleep 1
done
docker exec "$DB" psql -U trail -d trail -v ON_ERROR_STOP=1 -q \
  -c "CREATE SCHEMA IF NOT EXISTS extensions;" \
  -c "CREATE EXTENSION IF NOT EXISTS vector SCHEMA $EXT_SCHEMA;" \
  -c "ALTER DATABASE trail SET search_path = \"\$user\", public, extensions;"
echo "==> pgvector in schema '$EXT_SCHEMA'; expecting head $HEAD_EXPECTED"

run_handler() {
  docker run --rm --platform linux/amd64 --network "$NET" --entrypoint python \
    -v "$BUNDLE:/var/task:ro" -e ENV=prod -e AWS_LAMBDA_FUNCTION_NAME=smoke \
    -e "DATABASE_URL=postgresql+asyncpg://trail:smoke@$DB:5432/trail" \
    public.ecr.aws/lambda/python:3.12 -W ignore -c '
import sys; sys.path.insert(0, "/var/task")
from trail.migrate_handler import handler
print("RESULT", handler({}, None))' 2>&1 | grep -E "RESULT|Error|error" || true
}
for n in 1 2; do
  echo "==> migrate run $n"
  out="$(run_handler)"; echo "$out"
  echo "$out" | grep -q "RESULT {'status': 'ok', 'head': '$HEAD_EXPECTED'}" \
    || { echo "FAIL: run $n did not report head $HEAD_EXPECTED" >&2; exit 1; }
done
ver="$(docker exec "$DB" psql -U trail -d trail -Atc "select version_num from app.alembic_version" 2>&1 || true)"
echo "alembic_version in DB: $ver"
[ "$ver" = "$HEAD_EXPECTED" ] || { echo "FAIL: DB is not at $HEAD_EXPECTED" >&2; exit 1; }
echo "OK: migrations applied on run 1, run 2 was a no-op"
