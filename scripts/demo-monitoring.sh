#!/usr/bin/env bash
# Demo: monitoring of data, models and outputs -> findings in the review queue.
#
# SYNTHETIC/FICTIONAL data only, run after scripts/demo-review.sh (the catalogs, inventory
# and profiles are loaded). The models are the mock MLflow server's synthetic models
# (data/demo/mlflow/seed.json); every number is made up.
#
#   scripts/demo-monitoring.sh [OUT_DIR]
#
# Compose by default (the sweep runs in control-centre's container with the dev service
# key); with GOVHUB_KEYS_DIR set (e.g. kind with port-forwards) it runs locally.
set -euo pipefail

ENGINE="${ENGINE:-http://127.0.0.1:8005}"
DESK="${DESK:-http://127.0.0.1:8002}"
CONNECTOR="${CONNECTOR:-http://127.0.0.1:8001}"
RECEIVERS="${RECEIVERS:-http://127.0.0.1:8007}"
RULEBOOK="${RULEBOOK:-http://localhost:8000}"
AS_OF="2026-12-01"
OUT="${1:-$(mktemp -d)}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$OUT"

# shellcheck source=lib/hub-token.sh
. "$ROOT/scripts/lib/hub-token.sh"
hub_tokens
call() {  # call METHOD URL [BODY_FILE]
  if [ $# -ge 3 ]; then
    curl --fail-with-body -sS -X "$1" "$2" -H "$(hub_auth "$1" "$2")" -H 'content-type: application/json' --data-binary "@$3"
  else
    curl --fail-with-body -sS -X "$1" "$2" -H "$(hub_auth "$1" "$2")"
  fi
}

echo "== 0. Notifications for the Office of Fictional Permits: a signed webhook, Teams, email"
curl -sS -X POST "$RECEIVERS/__mock/reset" > /dev/null
for body in \
  '{"channel": "webhook", "target": "http://mock-receivers:8000/hooks/permits", "events": ["*"], "secret_name": "demo"}' \
  '{"channel": "teams", "target": "http://mock-receivers:8000/teams/permits", "events": ["monitoring.breach"]}' \
  '{"channel": "email", "target": "governance.lead@example.invalid", "events": ["monitoring.breach", "findings.created"]}'; do
  echo "${body%\}}, \"tenant\": \"office-fictional-permits\"}" > "$OUT/subscribe.json"
  call POST "$CONNECTOR/notifications/subscriptions" "$OUT/subscribe.json" >> "$OUT/subscriptions.json"
done

echo "== 1. A group's own threshold: Office of Fictional Permits, fairness gap at most 0.03"
echo '{"threshold": 0.03, "note": "set by the fictional tenant administrator"}' > "$OUT/threshold.json"
call PUT "$ENGINE/monitoring/tenants/office-fictional-permits/thresholds/fairness-gap" \
  "$OUT/threshold.json" > "$OUT/threshold-result.json"

echo "== 2. Pull the mapped models' latest results from MLflow (mock, synthetic)"
call POST "$CONNECTOR/mlflow/sync" > "$OUT/mlflow-sync.json"
call POST "$CONNECTOR/mlflow/sync" > "$OUT/mlflow-sync-again.json"  # duplicates are skipped

echo "== 3. A team without MLflow uploads a CSV (SYS-005, fictional)"
cat > "$OUT/sys005.csv" <<CSV
measure,value,observed_at,model_version
accuracy,0.94,2026-11-25,2026.11
consistency,0.99,2026-11-25,2026.11
harmful-output-rate,0.002,2026-11-25,2026.11
CSV
curl --fail-with-body -sS -H "$(hub_auth POST "$ENGINE/systems/SYS-005/measurements/csv")" \
  -F "file=@$OUT/sys005.csv;type=text/csv" "$ENGINE/systems/SYS-005/measurements/csv" > "$OUT/upload-sys005.json"

echo "== 4. Monitoring checks and breaches as of $AS_OF"
call GET "$ENGINE/systems/SYS-002/monitoring?as_of=$AS_OF" > "$OUT/sys002.json"
call GET "$ENGINE/systems/SYS-003/monitoring?as_of=$AS_OF" > "$OUT/sys003.json"

echo "== 5. The monitoring sweep: breaches -> impact report -> ServiceNow tasks -> findings"
sweep() {  # sweep OUT_FILE: as control-centre's service identity, on the fixed demo date
  if [ -n "${GOVHUB_KEYS_DIR:-}" ]; then
    GOVHUB_SIGNING_KEY_FILE="$GOVHUB_KEYS_DIR/control-centre-service.pem" \
    GOVHUB_SIGNING_KID_FILE="$GOVHUB_KEYS_DIR/control-centre-service.kid" \
    RULEBOOK_URL="$RULEBOOK" REVIEW_DESK_URL="$DESK" CONNECTOR_HUB_URL="$CONNECTOR" \
    ASSESSMENT_ENGINE_URL="$ENGINE" \
      uv run --quiet control-centre monitoring-sweep --as-of "$AS_OF" --no-mlflow > "$1"
  else  # Compose: inside control-centre's container, which mounts the dev keys volume
    docker compose exec -T \
      -e GOVHUB_SIGNING_KEY_FILE=/keys/control-centre-service.pem \
      -e GOVHUB_SIGNING_KID_FILE=/keys/control-centre-service.kid \
      control-centre control-centre monitoring-sweep --as-of "$AS_OF" --no-mlflow > "$1"
  fi
}
sweep "$OUT/sweep.json"
sweep "$OUT/sweep-again.json"  # a breach that lasts stays one finding: nothing new
call GET "$DESK/queue?limit=1000" > "$OUT/queue.json"
curl -sS "$RECEIVERS/__mock/received" > "$OUT/received.json"
call GET "$CONNECTOR/notifications?tenant=office-fictional-permits" > "$OUT/notifications.json"

python3 - "$OUT" <<'PY'
import json, sys
out = sys.argv[1]
def load(name):
    text = open(f"{out}/{name}", encoding="utf-8").read()
    try:  # tolerate anything printed before the JSON (a container runtime's notices)
        return json.loads(text[text.index("{"):])
    except ValueError:
        sys.exit(f"{name} is not JSON: {text[:500]!r}")
sync, again = load("mlflow-sync.json"), load("mlflow-sync-again.json")
recorded = sum(m.get("recorded", 0) for m in sync["models"])
dupes = sum(m.get("duplicates", 0) for m in again["models"])
assert recorded > 0 and dupes == recorded, (recorded, dupes)
assert all(set(f) == {"path", "is_dir", "file_size"} for m in sync["models"]
           for f in m.get("artifacts", [])), "artifact metadata only"
checks = {c["control_id"]: c for c in load("sys002.json")["checks"]}
assert checks["WID-6.5.3"]["verdict"] == "not-met", checks["WID-6.5.3"]  # harmful outputs
assert checks["WID-6.5.2"]["verdict"] == "not-met"  # fairness gap 0.04 > the group's 0.03
assert checks["DADM-6.3.2-B"]["mapping_status"] == "proposed-unverified"
sweep, second = load("sweep.json")["sweep"], load("sweep-again.json")["sweep"]
created = sum(r.get("findings_created", 0) for r in sweep["reports"])
assert created > 0 and sweep["breaches"] > 0, sweep
created_again = sum(r.get("findings_created", 0) for r in second["reports"])
# Breaches of systems outside a check's profile make no finding (and come back each time).
assert created_again == 0 and second["already_open"] > 0, second
queue = load("queue.json")["findings"]
breach = [f for f in queue if any(r.get("code") == "monitoring-breach" for r in f["reasons"])]
assert breach and all(f["verdict"] in ("not-met", "unable-to-determine") for f in breach)
assert any(f["verdict"] == "not-met" and f["confidence"] == 1.0 for f in breach)
received = json.load(open(f"{out}/received.json", encoding="utf-8"))
hooks = [r for r in received if r["kind"] == "webhook"]
assert hooks and all(h["signature_valid"] for h in hooks), hooks
assert {"monitoring.breach", "findings.created"} <= {h["event"] for h in hooks}
cards = [r for r in received if r["kind"] == "teams"]
assert cards and "AdaptiveCard" in json.dumps(cards[0]["body"])
text = json.dumps(cards[0]["body"], ensure_ascii=False)
assert "Monitoring breach" in text and "Dépassement de seuil" in text
mails = [r for r in received if r["kind"] == "email"]
assert mails and all(m["to"] == ["governance.lead@example.invalid"] for m in mails)
assert all(" / " in m["subject"] and "\n---\n" in m["body"] for m in mails)
log = load("notifications.json")["notifications"]
results = [a["result"] for n in log for d in n["deliveries"] for a in d["attempts"]]
assert results and set(results) == {"sent"}, results
print(f"Notifications: {len(hooks)} signed webhooks (all valid), {len(cards)} Teams cards, "
      f"{len(mails)} emails, every attempt logged ({len(results)})")
print(f"MLflow: {recorded} results recorded from {len(sync['models'])} models; "
      f"a second pull skipped {dupes} duplicates")
print(f"Sweep as of 2026-12-01: {sweep['breaches']} breaches -> {created} findings "
      f"({len(breach)} in the queue); a second sweep created none "
      f"({second['already_open']} already open)")
for f in sorted(breach, key=lambda f: (f["system_id"], f["control_id"])):
    print(f"  {f['system_id']} {f['control_id']}: {f['verdict']}")
PY
echo "Outputs in $OUT"
