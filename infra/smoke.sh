#!/usr/bin/env bash
# Proves that the stack from docker-compose.yml works as a whole: website, API, database, worker
# and visitor. Creates a throwaway account. Usage: infra/smoke.sh [website to research]
set -euo pipefail
site=${1:-http://no-such-business.invalid}
jar=$(mktemp)
trap 'rm -f "$jar"' EXIT
call() {
  curl -sS --fail-with-body -b "$jar" -c "$jar" -H 'content-type: application/json' \
    -H 'x-zovapex-client: smoke' "http://localhost:3000/api$1" "${@:2}"
}
value() { python3 -c "import json,sys; print(eval('d$1', {'d': json.load(sys.stdin)}))"; }

for _ in $(seq 60); do curl -sf http://localhost:3000/login >/dev/null && call /health/ready >/dev/null 2>&1 && break; sleep 2; done
call /v1/auth/register -d "{\"email\":\"smoke-$RANDOM$RANDOM@example.com\",\"full_name\":\"Smoke\",\"organization_name\":\"Smoke test\",\"password\":\"smoke test $RANDOM$RANDOM\"}" >/dev/null
lead=$(call /v1/leads -d "{\"name\":\"Smoke\",\"website_url\":\"$site\"}" | value '["id"]')
call /v1/research -d "{\"lead_ids\":[\"$lead\"]}" >/dev/null
for _ in $(seq 60); do
  status=$(call "/v1/leads/$lead/research" | value '[0]["status"]' 2>/dev/null || echo waiting)
  case $status in complete | unreadable) echo "Works. The report about $site is $status."; exit 0 ;; esac
  sleep 2
done
echo "No finished report after two minutes: $status"
exit 1
