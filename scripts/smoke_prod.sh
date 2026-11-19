#!/usr/bin/env bash
# Read-only smoke test of the deployed Trail API. Makes only GET/OPTIONS requests.
#
# Usage: scripts/smoke_prod.sh <API_URL> <WEB_ORIGIN>
#   API_URL     custom.apiUrl from amplify_outputs.json, e.g. https://abc123.execute-api.us-east-2.amazonaws.com
#   WEB_ORIGIN  the Amplify site origin, e.g. https://main.d1234abcd.amplifyapp.com
# Optional: TRAIL_TOKEN=<short-lived Supabase access token> adds an authenticated /me check.
# The token is sent only in an Authorization header and is never printed.
set -uo pipefail

API="${1:-}"; ORIGIN="${2:-}"
[ -n "$API" ] && [ -n "$ORIGIN" ] || { echo "usage: $0 <API_URL> <WEB_ORIGIN>" >&2; exit 64; }
API="${API%/}"; ORIGIN="${ORIGIN%/}"
case "$API" in https://*) ;; *) echo "API_URL must be https://" >&2; exit 64;; esac

PASS=0; FAIL=0
ok()   { echo "PASS  $1"; PASS=$((PASS+1)); }
bad()  { echo "FAIL  $1"; FAIL=$((FAIL+1)); }
status() { curl -sS -o /dev/null -m 40 -w '%{http_code}' "$@" 2>/dev/null || echo 000; }
HDRS="$(mktemp)"; BODY="$(mktemp)"; trap 'rm -f "$HDRS" "$BODY"' EXIT

echo "API: $API"; echo "Origin: $ORIGIN"; echo

code=$(curl -sS -m 40 -o "$BODY" -w '%{http_code}' "$API/healthz" 2>/dev/null || echo 000)
if [ "$code" = 200 ] && grep -q '"ok"' "$BODY"; then ok "GET /healthz -> 200 status ok"; else bad "GET /healthz -> $code"; fi

code=$(curl -sS -m 40 -o "$BODY" -w '%{http_code}' "$API/healthz?deep=1" 2>/dev/null || echo 000)
if [ "$code" = 200 ]; then ok "GET /healthz?deep=1 -> 200 (database reachable)"; else bad "GET /healthz?deep=1 -> $code (DB or secret problem; see CloudWatch /aws/lambda/trail-api)"; fi

code=$(status "$API/api/v1/me")
if [ "$code" = 401 ]; then ok "GET /api/v1/me without a token -> 401"; else bad "GET /api/v1/me without a token -> $code (expected 401)"; fi

code=$(curl -sS -m 40 -D "$HDRS" -o /dev/null -w '%{http_code}' -X OPTIONS "$API/api/v1/me" \
  -H "Origin: $ORIGIN" -H 'Access-Control-Request-Method: GET' \
  -H 'Access-Control-Request-Headers: authorization,content-type' 2>/dev/null || echo 000)
acao=$(tr -d '\r' < "$HDRS" | awk -F': ' 'tolower($1)=="access-control-allow-origin"{print $2}')
if [ "$code" -ge 200 ] && [ "$code" -lt 300 ] && [ "$acao" = "$ORIGIN" ]; then
  ok "CORS preflight from $ORIGIN -> $code, allow-origin matches"
else
  bad "CORS preflight from $ORIGIN -> $code, allow-origin='${acao:-none}' (set CORS_ORIGINS and redeploy)"
fi

curl -sS -m 40 -D "$HDRS" -o /dev/null -X OPTIONS "$API/api/v1/me" \
  -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: GET' 2>/dev/null
evil=$(tr -d '\r' < "$HDRS" | awk -F': ' 'tolower($1)=="access-control-allow-origin"{print $2}')
if [ -z "$evil" ]; then ok "CORS preflight from an unlisted origin is not allowed"; else bad "CORS allows an unlisted origin ('$evil')"; fi

if [ -n "${TRAIL_TOKEN:-}" ]; then
  code=$(curl -sS -m 40 -o /dev/null -w '%{http_code}' -H "Authorization: Bearer ${TRAIL_TOKEN}" "$API/api/v1/me" 2>/dev/null || echo 000)
  if [ "$code" = 200 ]; then ok "GET /api/v1/me with TRAIL_TOKEN -> 200"; else bad "GET /api/v1/me with TRAIL_TOKEN -> $code"; fi
else
  echo "SKIP  authenticated /api/v1/me (set TRAIL_TOKEN to include it)"
fi

echo; echo "Passed: $PASS  Failed: $FAIL"
[ "$FAIL" -eq 0 ]
