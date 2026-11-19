#!/usr/bin/env bash
# Read-only status of Trail (and Deal) on AWS: the 6.2 "Monitor Free Tier Usage" check.
# Only describe/list/get/filter calls. Cost Explorer calls cost about $0.01 each; skip them with
# --no-cost. Usage: scripts/aws_status.sh [--no-cost] [API_URL]
set -uo pipefail
REGION="${AWS_REGION:-us-east-2}"
NOCOST=0; API=""
for a in "$@"; do case "$a" in --no-cost) NOCOST=1;; https://*) API="${a%/}";; *) echo "usage: $0 [--no-cost] [API_URL]" >&2; exit 64;; esac; done
command -v aws >/dev/null 2>&1 || { echo "aws CLI not found" >&2; exit 1; }
hr() { printf '\n== %s ==\n' "$1"; }
q() { aws "$@" --region "$REGION" 2>&1 || echo "(call failed or not permitted: aws $1 $2)"; }

hr "Identity"
q sts get-caller-identity --query '[Account,Arn]' --output text

hr "1. Amplify apps and latest deploys"
q amplify list-apps --query 'apps[].[name,appId,defaultDomain]' --output text
for id in $(aws amplify list-apps --region "$REGION" --query 'apps[].appId' --output text 2>/dev/null); do
  echo "-- app $id"
  q amplify list-jobs --app-id "$id" --branch-name main --max-items 1 \
    --query 'jobSummaries[].[status,commitId,startTime,endTime]' --output text
done

hr "2. Cost and Free Tier"
# shellcheck disable=SC2016  # JMESPath backticks are literals, not command substitution
if [ "$NOCOST" -eq 1 ]; then echo "(skipped: --no-cost)"; else
  start=$(date -u +%Y-%m-01); end=$(date -u -v+1d +%Y-%m-%d 2>/dev/null || date -u -d '+1 day' +%Y-%m-%d)
  aws ce get-cost-and-usage --region us-east-1 --time-period "Start=$start,End=$end" --granularity MONTHLY \
    --metrics UnblendedCost --group-by Type=DIMENSION,Key=SERVICE \
    --query 'ResultsByTime[0].Groups[?Metrics.UnblendedCost.Amount!=`0`].[Keys[0],Metrics.UnblendedCost.Amount]' --output text 2>&1 \
    || echo "(Cost Explorer not enabled or not permitted)"
  aws freetier get-free-tier-usage --region us-east-1 \
    --query 'freeTierUsages[].[service,description,actualUsageAmount,limit]' --output text 2>&1 \
    || echo "(freetier API not available on this account)"
fi

hr "3. Recent Lambda errors (last 24 h)"
since=$(( ($(date +%s) - 86400) * 1000 ))
for fn in trail-api trail-worker trail-migrate; do
  n=$(aws logs filter-log-events --region "$REGION" --log-group-name "/aws/lambda/$fn" --start-time "$since" \
        --filter-pattern '?ERROR ?Traceback ?"Task timed out"' --max-items 20 --query 'length(events)' --output text 2>/dev/null)
  echo "$fn: ${n:-no log group yet} error-like log events"
done

hr "4. Health"
if [ -n "$API" ]; then
  printf 'GET /healthz?deep=1 -> '; curl -sS -m 40 -o /dev/null -w '%{http_code}\n' "$API/healthz?deep=1" 2>&1
else echo "(pass the API URL as an argument to include /healthz?deep=1)"; fi
url=$(aws sqs get-queue-url --queue-name trail-jobs-dlq --region "$REGION" --query QueueUrl --output text 2>/dev/null)
if [ -n "$url" ]; then
  printf 'DLQ depth: '; aws sqs get-queue-attributes --queue-url "$url" --region "$REGION" \
    --attribute-names ApproximateNumberOfMessages --query 'Attributes.ApproximateNumberOfMessages' --output text
else echo "DLQ trail-jobs-dlq not found"; fi
echo "Alarms:"
q cloudwatch describe-alarms --alarm-name-prefix trail- --query 'MetricAlarms[].[AlarmName,StateValue]' --output text
echo "EventBridge rules:"
q events list-rules --name-prefix trail- --query 'Rules[].[Name,State,ScheduleExpression]' --output text
