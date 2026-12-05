#!/usr/bin/env bash
# The whole evaluator demo, from a clean clone, in one command: `make demo-all`.
#
# Needs Docker (with Compose v2), curl and Python 3. Builds the images, starts the stack in
# demo mode (fictional users, synthetic data, a scripted fake model, a mock ServiceNow),
# loads every synthetic demo (policy change -> impact -> tasks -> decisions -> log -> POA&M;
# assessment-engine drafts; monitoring breaches -> findings), then prints where to go and
# who to be.
#
# It starts from empty volumes each time (stored versions are immutable, so the demo data
# can only be loaded once into a stack): your previous demo stack's data is removed.
set -euo pipefail
cd "$(dirname "$0")/.."
start=$(date +%s)
for tool in docker curl python3; do
  command -v "$tool" >/dev/null || { echo "demo-all needs $tool" >&2; exit 1; }
done
docker compose version >/dev/null || { echo "demo-all needs Docker Compose v2" >&2; exit 1; }
# The closing summary reads TOML (tomllib: Python 3.11 or later). The steps only need any
# Python 3, but macOS's own python3 is 3.9, so there the summary runs on uv's Python 3.12.
if python3 -c 'import tomllib' 2>/dev/null; then
  summary_python=(python3)
elif command -v uv >/dev/null; then
  summary_python=(uv run --quiet --no-project --python 3.12 python)
else
  echo "demo-all needs python3 3.11 or later, or uv (brew install uv)" >&2; exit 1
fi
export AUTH_MODE=demo

step() { printf '\n== %s (%ss)\n' "$1" "$(( $(date +%s) - start ))"; }
step "1/5 Building and starting the stack (demo mode)"
docker compose down -v --remove-orphans >/dev/null 2>&1 || true
docker compose up -d --build --wait
step "2/5 Policy change -> impact report (synthetic Directive on Example Widgets)"
scripts/demo-impact.sh http://localhost:8000 demo-output > demo-output.log 2>&1 || { tail -20 demo-output.log; exit 1; }
step "3/5 Tasks -> human decisions -> verified log -> POA&M (mock ServiceNow)"
scripts/demo-review.sh demo-review-output > demo-review-output.log 2>&1 || { tail -20 demo-review-output.log; exit 1; }
step "4/5 Assessment-engine drafts (scripted fake model, synthetic evidence)"
scripts/demo-assessment.sh demo-assessment-output > demo-assessment-output.log 2>&1 || { tail -20 demo-assessment-output.log; exit 1; }
step "5/5 Monitoring: MLflow (mock) and CSV results -> breaches -> findings"
scripts/demo-monitoring.sh demo-monitoring-output > demo-monitoring-output.log 2>&1 || { tail -20 demo-monitoring-output.log; exit 1; }
elapsed=$(( $(date +%s) - start ))
echo "$elapsed" > demo-all-seconds.txt

"${summary_python[@]}" - "$elapsed" <<'PY'
import sys, tomllib
elapsed = int(sys.argv[1])
users = tomllib.load(open("data/demo/users.toml", "rb"))["users"]
roles = ("platform", "reviewer", "system-owner", "tenant-admin", "auditor")
print(f"""
==============================================================================
 The demo is ready ({elapsed // 60} min {elapsed % 60} s). Synthetic data and fictional people only.

 Open:  http://127.0.0.1:8004   (English or French; demo mode, no password)
 Walkthrough: docs/evaluator-walkthrough.md (5 minutes, EN and FR)

 Sign in as (switch any time with "Acting as" in the header):""")
for u in users:
    held = [f"{r}: {', '.join(u[r])}" if r != "platform" else ", ".join(u[r]) + " (platform-wide)"
            for r in roles if u.get(r)]
    print(f"   {u['id']:<24} {u['name']}")
    print(f"   {'':<24} {'; '.join(held)}")
print("""
 APIs (internal tokens required): rulebook :8000, connector-hub :8001, review-desk :8002,
 assessment-engine :8005; mock ServiceNow :8003 (/__mock/tables/u_govhub_task);
 mock MLflow :8006.
 Stop: docker compose down    (add -v to delete the demo data)
==============================================================================""")
PY
