#!/usr/bin/env bash
# Build the Trail Lambda package (Python 3.12, linux x86_64) WITHOUT Docker.
#
# Used by both `make lambda-bundle` (outputs to .build/lambda) and amplify/backend.ts
# (CDK local bundling `tryBundle`, outputs to the CDK asset dir). Same script, same bundle.
#
# Usage: scripts/build_lambda_bundle.sh [OUTPUT_DIR]      (default: <repo>/.build/lambda)
# Env:   BUNDLE_LIMIT_MB (default 200)   KEEP_BOTO=1 keeps boto3/botocore in the bundle
#
# Local only: downloads wheels, writes files under OUTPUT_DIR. Touches no cloud resource.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:-$REPO_ROOT/.build/lambda}"
LIMIT_MB="${BUNDLE_LIMIT_MB:-200}"
LOCK="$REPO_ROOT/backend/requirements.lock"

# uv may live outside PATH on a fresh build host or a bare macOS shell.
for d in "$HOME/.local/bin" /opt/homebrew/bin /usr/local/bin; do
  [ -d "$d" ] && PATH="$d:$PATH"
done
command -v uv >/dev/null 2>&1 || { echo "uv not found; install it from https://docs.astral.sh/uv/" >&2; exit 1; }
[ -f "$LOCK" ] || { echo "missing $LOCK (run: make lock)" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT"

echo "==> Installing dependencies for linux x86_64 / CPython 3.12 into $OUT"
uv pip install --no-cache --quiet --target "$OUT" \
  --python-version 3.12 --python-platform x86_64-manylinux_2_28 --only-binary=:all: \
  -r "$LOCK"

echo "==> Copying application code"
cp -R "$REPO_ROOT/backend/src/trail" "$OUT/trail"
# The alembic LIBRARY is installed at $OUT/alembic/, so the migrations must NOT use that name.
# They go to trail_migrations/ and the bundle gets its own alembic.ini pointing there
# (trail.migrate_handler only reads script_location from the ini, so no code change is needed).
cp -R "$REPO_ROOT/backend/alembic" "$OUT/trail_migrations"
sed -e 's|^script_location *=.*|script_location = %(here)s/trail_migrations|' \
    -e '/^prepend_sys_path/d' \
    "$REPO_ROOT/backend/alembic.ini" > "$OUT/alembic.ini"
grep -q '^script_location = %(here)s/trail_migrations$' "$OUT/alembic.ini" \
  || { echo "FAIL: could not rewrite script_location in the bundle alembic.ini" >&2; exit 1; }

# tiktoken downloads its BPE file on first use; Lambda has no useful cache dir, so ship it.
SEED="$REPO_ROOT/backend/scripts/seed_tiktoken_cache.py"
if [ -f "$SEED" ]; then
  echo "==> Seeding tiktoken cache"
  mkdir -p "$OUT/tiktoken_cache"
  # The seed script is stdlib-only, so any python3 on the build host will do.
  # The CA bundle comes from the certifi we just installed, so a python3 without a system trust
  # store (python.org macOS builds) can still verify the download.
  SSL_CERT_FILE="$OUT/certifi/cacert.pem" python3 "$SEED" "$OUT/tiktoken_cache" || { echo "tiktoken seed failed" >&2; exit 1; }
else
  echo "==> (skipping tiktoken cache: backend/scripts/seed_tiktoken_cache.py not present yet)"
fi

# The Lambda python3.12 runtime already provides boto3/botocore (~80 MB unzipped). We only use
# Secrets Manager and SQS, which every runtime version supports. Set KEEP_BOTO=1 to ship our pin.
if [ "${KEEP_BOTO:-0}" != "1" ]; then
  echo "==> Dropping boto3/botocore/s3transfer/jmespath (provided by the Lambda runtime)"
  rm -rf "$OUT"/boto3 "$OUT"/boto3-*.dist-info "$OUT"/botocore "$OUT"/botocore-*.dist-info \
         "$OUT"/s3transfer "$OUT"/s3transfer-*.dist-info "$OUT"/jmespath "$OUT"/jmespath-*.dist-info
fi

# uvicorn[standard] extras are only used by `uvicorn trail.main:app` locally; the Lambda runs
# Mangum, so these native extensions are dead weight (uvloop alone is ~16 MB).
rm -rf "$OUT"/uvloop "$OUT"/uvloop-*.dist-info "$OUT"/httptools "$OUT"/httptools-*.dist-info \
       "$OUT"/watchfiles "$OUT"/watchfiles-*.dist-info "$OUT"/websockets "$OUT"/websockets-*.dist-info

echo "==> Stripping tests, caches, type stubs and bytecode"
find "$OUT" -type d \( -name __pycache__ -o -name tests -o -name test \) -prune -exec rm -rf {} + 2>/dev/null || true
find "$OUT" -type f \( -name '*.pyc' -o -name '*.pyi' -o -name 'py.typed' -o -name '*.c' -o -name '*.h' -o -name '*.pxd' \) -delete
find "$OUT" -type d -name '*.dist-info' -exec sh -c 'rm -f "$1"/RECORD "$1"/INSTALLER "$1"/direct_url.json' _ {} \;
rm -rf "${OUT:?}/bin"

# Reproducible-ish timestamps do not matter here; size does.
# Structure check: migrations present and the alembic library untouched.
for f in trail_migrations/env.py alembic/command.py; do
  [ -f "$OUT/$f" ] || { echo "FAIL: bundle is missing $f" >&2; exit 3; }
done
ls "$OUT"/trail_migrations/versions/0001*.py >/dev/null 2>&1 \
  || { echo "FAIL: bundle is missing trail_migrations/versions/0001*.py" >&2; exit 3; }
[ ! -e "$OUT/alembic/versions" ] || { echo "FAIL: migrations leaked into the alembic library dir" >&2; exit 3; }

SIZE_KB=$(du -sk "$OUT" | cut -f1)
SIZE_MB=$(( (SIZE_KB + 1023) / 1024 ))
echo
echo "==> Top 10 largest entries in the bundle (MB)"
(cd "$OUT" && du -sk ./* | sort -rn | head -10 | awk '{printf "  %7.1f  %s\n", $1/1024, $2}')
echo
echo "Unzipped bundle size: ${SIZE_MB} MB (limit ${LIMIT_MB} MB; Lambda hard limit is 250 MB)"
if [ "$SIZE_MB" -gt "$LIMIT_MB" ]; then
  echo "FAIL: bundle exceeds ${LIMIT_MB} MB" >&2
  exit 2
fi
echo "OK"
