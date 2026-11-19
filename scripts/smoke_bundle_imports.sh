#!/usr/bin/env bash
# Import the three Lambda handlers from a built bundle inside the real Lambda Python 3.12 image
# (linux/amd64), because the manylinux wheels cannot import on macOS. Local Docker only; the
# image comes from the public ECR gallery and no cloud resource is created.
# Usage: scripts/smoke_bundle_imports.sh [BUNDLE_DIR]   (default .build/lambda)
# Set SKIP_DOCKER_SMOKE=1 to skip (prints a notice, exits 0).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUNDLE="${1:-$REPO_ROOT/.build/lambda}"
case "$BUNDLE" in /*) ;; *) BUNDLE="$REPO_ROOT/$BUNDLE";; esac
[ -d "$BUNDLE/trail" ] || { echo "no bundle at $BUNDLE (run make lambda-bundle)" >&2; exit 1; }
for f in lambda_api.py migrate_handler.py worker/lambda_handler.py; do
  [ -f "$BUNDLE/trail/$f" ] || { echo "MISSING handler file: trail/$f" >&2; exit 1; }
done
[ -f "$BUNDLE/alembic.ini" ] && [ -f "$BUNDLE/trail_migrations/env.py" ] || { echo "MISSING migrations in bundle" >&2; exit 1; }
if [ "${SKIP_DOCKER_SMOKE:-0}" = "1" ] || ! docker info >/dev/null 2>&1; then
  echo "NOTE: Docker unavailable or skipped; handler files exist but imports were NOT exercised."
  exit 0
fi
echo "==> Importing handlers inside public.ecr.aws/lambda/python:3.12 (linux/amd64)"
docker run --rm --platform linux/amd64 --entrypoint python -v "$BUNDLE:/var/task:ro" \
  -e ENV=prod -e AWS_LAMBDA_FUNCTION_NAME=smoke \
  public.ecr.aws/lambda/python:3.12 -c '
import importlib, sys
sys.path.insert(0, "/var/task")
for name, attr in [("trail.lambda_api", "handler"), ("trail.worker.lambda_handler", "handler"), ("trail.migrate_handler", "handler")]:
    mod = importlib.import_module(name)
    assert callable(getattr(mod, attr)), name
    print("ok", name + "." + attr)
'
