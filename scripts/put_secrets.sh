#!/usr/bin/env bash
# Create or update the AWS Secrets Manager secret `trail/prod/app` (us-east-2).
#
# JAMES RUNS THIS HIMSELF in his own terminal. Agents write it but never run it, and never see the
# values. It prompts with `read -s` (no echo), builds the JSON in memory, pipes it to the AWS CLI
# over stdin (never argv, never a temp file, never shell history) and never prints a value.
#
# Usage:  scripts/put_secrets.sh             prompt for every value, then create/update the secret
#         scripts/put_secrets.sh --dry-run   list the key names it would write; calls nothing
#
# Keys (DEPLOY section 3): ANTHROPIC_API_KEY, OPENAI_API_KEY, DATABASE_URL,
#   [DATABASE_URL_MIGRATE: the Supabase SESSION pooler URL (port 5432), recommended], SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY
# Every run replaces the whole secret, so enter all values each time.
# Works with macOS's bash 3.2 (no associative arrays).
set -euo pipefail

SECRET_ID="${TRAIL_SECRET_ID:-trail/prod/app}"
REGION="${AWS_REGION:-us-east-2}"
KEYS=(ANTHROPIC_API_KEY OPENAI_API_KEY DATABASE_URL DATABASE_URL_MIGRATE SUPABASE_URL SUPABASE_SERVICE_ROLE_KEY)
OPTIONAL=(DATABASE_URL_MIGRATE)

is_optional() { local k; for k in "${OPTIONAL[@]}"; do [ "$k" = "$1" ] && return 0; done; return 1; }
# Values live in SEC_<KEY> shell variables (never exported, never in argv).
get() { local n="SEC_$1"; printf '%s' "${!n}"; }

if [ "${1:-}" = "--dry-run" ]; then
  echo "DRY RUN: would write secret '$SECRET_ID' in $REGION with keys (no AWS call is made):"
  for k in "${KEYS[@]}"; do
    if is_optional "$k"; then echo "  - $k (optional)"; else echo "  - $k"; fi
  done
  exit 0
fi
[ "$#" -eq 0 ] || { echo "usage: $0 [--dry-run]" >&2; exit 64; }

command -v aws >/dev/null 2>&1 || { echo "aws CLI not found" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "python3 not found" >&2; exit 1; }
[ -t 0 ] || { echo "run this in an interactive terminal (it reads from the keyboard)" >&2; exit 1; }

echo "AWS identity (read-only check):"
aws sts get-caller-identity --query '[Account,Arn]' --output text --region "$REGION" || {
  echo "AWS credentials are not working; fix that first." >&2; exit 1; }
echo "Target: secret '$SECRET_ID' in $REGION"
echo "Values are hidden while you type. Press Enter on an optional key to skip it."
echo

for k in "${KEYS[@]}"; do
  suffix=""; is_optional "$k" && suffix=" (optional)"
  case "$k" in
    DATABASE_URL) label="$k (Supabase TRANSACTION pooler, port 6543, postgresql+asyncpg://)";;
    DATABASE_URL_MIGRATE) label="$k (Supabase SESSION pooler URL, port 5432 on the pooler host, postgresql+asyncpg://; recommended, NOT the direct db.<ref>.supabase.co host: it is IPv6-only and Lambda has no IPv6)";;
    *) label="$k";;
  esac
  IFS= read -r -s -p "$label$suffix: " val </dev/tty
  echo
  if [ -z "$val" ] && ! is_optional "$k"; then
    echo "  $k is required." >&2; exit 1
  fi
  printf -v "SEC_$k" '%s' "$val"
  val=""
done

# Shape checks. They print key names only.
case "$(get DATABASE_URL)" in
  postgresql+asyncpg://*) ;;
  *) echo "DATABASE_URL must start with postgresql+asyncpg:// (Supabase transaction pooler, port 6543)." >&2; exit 1;;
esac
case "$(get DATABASE_URL)" in
  *:6543/*) ;;
  *) echo "WARNING: DATABASE_URL does not use port 6543 (the transaction pooler). Continue only if intended." >&2;;
esac
if [ -z "$(get DATABASE_URL_MIGRATE)" ]; then
  echo "WARNING: DATABASE_URL_MIGRATE is empty, so migrations will use the 6543 transaction pooler. Use the SESSION pooler (port 5432) URL for DDL / CREATE EXTENSION." >&2
else
  case "$(get DATABASE_URL_MIGRATE)" in
    postgresql+asyncpg://*) ;;
    *) echo "DATABASE_URL_MIGRATE must start with postgresql+asyncpg://" >&2; exit 1;;
  esac
  case "$(get DATABASE_URL_MIGRATE)" in
    *@db.*.supabase.co*) echo "DATABASE_URL_MIGRATE looks like the DIRECT host (IPv6-only; Lambda cannot reach it). Use the session pooler host (…pooler.supabase.com:5432)." >&2; exit 1;;
  esac
  case "$(get DATABASE_URL_MIGRATE)" in
    *:5432/*) ;;
    *) echo "WARNING: DATABASE_URL_MIGRATE does not use port 5432 (session pooler)." >&2;;
  esac
fi
case "$(get SUPABASE_URL)" in
  https://*) ;;
  *) echo "SUPABASE_URL must start with https://" >&2; exit 1;;
esac

echo
echo "About to write to '$SECRET_ID' (values not shown):"
for k in "${KEYS[@]}"; do
  v="$(get "$k")"
  if [ -n "$v" ]; then echo "  - $k (${#v} characters)"; else echo "  - $k (skipped)"; fi
done
IFS= read -r -p "Type 'yes' to write them: " confirm </dev/tty
[ "$confirm" = "yes" ] || { echo "Aborted; nothing was written."; exit 1; }

# Build the JSON in memory. Values reach python through its environment, not argv.
build_json() {
  ANTHROPIC_API_KEY="$(get ANTHROPIC_API_KEY)" OPENAI_API_KEY="$(get OPENAI_API_KEY)" \
  DATABASE_URL="$(get DATABASE_URL)" DATABASE_URL_MIGRATE="$(get DATABASE_URL_MIGRATE)" \
  SUPABASE_URL="$(get SUPABASE_URL)" SUPABASE_SERVICE_ROLE_KEY="$(get SUPABASE_SERVICE_ROLE_KEY)" \
  python3 -c '
import json, os
keys = ["ANTHROPIC_API_KEY","OPENAI_API_KEY","DATABASE_URL","DATABASE_URL_MIGRATE","SUPABASE_URL","SUPABASE_SERVICE_ROLE_KEY"]
print(json.dumps({k: os.environ[k] for k in keys if os.environ.get(k)}))'
}

if aws secretsmanager describe-secret --secret-id "$SECRET_ID" --region "$REGION" >/dev/null 2>&1; then
  echo "Secret exists; writing a new version."
  build_json | aws secretsmanager put-secret-value --secret-id "$SECRET_ID" \
    --secret-string file:///dev/stdin --region "$REGION" --query '[Name,VersionId]' --output text
else
  echo "Secret does not exist; creating it."
  build_json | aws secretsmanager create-secret --name "$SECRET_ID" \
    --description "Trail prod runtime config (read by the Lambdas at cold start)" \
    --secret-string file:///dev/stdin --region "$REGION" --query '[Name,ARN]' --output text
fi

for k in "${KEYS[@]}"; do printf -v "SEC_$k" '%s' ""; done
echo "Done. Values are stored; none were printed or written to disk."
