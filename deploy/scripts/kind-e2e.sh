#!/usr/bin/env bash
# The hub on a throwaway kind cluster, the way OpenShift would run it: the namespace
# enforces Kubernetes' "restricted" pod security and every pod runs under one random high
# UID. Used by CI and by `make demo-k8s`.
#
#   deploy/scripts/kind-e2e.sh up        cluster, images, Secrets, both charts (demo values)
#   deploy/scripts/kind-e2e.sh forward   port-forwards on the Compose ports (8000-8005)
#   deploy/scripts/kind-e2e.sh checks    every check below; results in $OUT/results.md
#   deploy/scripts/kind-e2e.sh down      delete the cluster
#
# Needs docker, kind, kubectl, helm and uv. Synthetic data and fictional users only.
set -uo pipefail
cd "$(dirname "$0")/../.."
CLUSTER="${CLUSTER:-govhub}"
NS="${NS:-govhub}"
TAG="${TAG:-kind}"
OUT="${OUT:-kind-output}"
KEYS="${KEYS:-$OUT/keys}"
SERVICES=(rulebook review-desk assessment-engine connector-hub control-centre)
mkdir -p "$OUT"
k() { kubectl --namespace "$NS" "$@"; }

up() {
  set -e
  kind get clusters 2>/dev/null | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" --wait 120s
  for s in "${SERVICES[@]}"; do
    docker build -q -f "services/$s/Dockerfile" -t "govhub/$s:$TAG" . >/dev/null
    kind load docker-image --name "$CLUSTER" "govhub/$s:$TAG"
  done
  # The PostgreSQL image is pinned by digest in the chart; the node pulls it by digest
  # (kind cannot load this multi-platform image from the local store).
  helm template deploy/helm/govhub-postgres | sed -n 's/^ *image: *"*\([^"]*@sha256:[0-9a-f]*\)"*$/\1/p' \
    | head -1 > "$OUT/postgres-digest.txt"
  grep -q '@sha256:' "$OUT/postgres-digest.txt" || { echo "PostgreSQL image is not pinned" >&2; exit 1; }
  echo "PostgreSQL image (pinned): $(cat "$OUT/postgres-digest.txt")"
  kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"
  kubectl label --overwrite namespace "$NS" pod-security.kubernetes.io/enforce=restricted \
    pod-security.kubernetes.io/enforce-version=latest pod-security.kubernetes.io/warn=restricted
  # One random high UID for every pod (OpenShift assigns one per namespace).
  [ -f "$OUT/uid" ] || echo $(( 1000600000 + RANDOM * 10 + RANDOM % 10 )) > "$OUT/uid"
  uid="$(cat "$OUT/uid")"
  NAMESPACE="$NS" deploy/scripts/demo-secrets.sh "$KEYS"
  local sec=(--set "podSecurity.runAsUser=$uid" --set "podSecurity.fsGroup=$uid")
  helm upgrade --install govhub-db deploy/helm/govhub-postgres --namespace "$NS" "${sec[@]}" \
    --wait --wait-for-jobs --timeout 10m
  helm upgrade --install govhub deploy/helm/govhub --namespace "$NS" "${sec[@]}" \
    -f deploy/helm/govhub/values-demo.yaml --set image.tag="$TAG" --set image.pullPolicy=Never \
    --wait --timeout 15m
  set +e
}

forward() {
  pkill -f "kubectl --namespace $NS port-forward" 2>/dev/null || true
  local pairs=(rulebook:8000 connector-hub:8001 review-desk:8002 mock-servicenow:8003
               control-centre:8004 assessment-engine:8005 mock-receivers:8007)
  for p in "${pairs[@]}"; do
    k port-forward "service/${p%%:*}" "${p##*:}:8000" >>"$OUT/port-forward.log" 2>&1 &
  done
  for p in "${pairs[@]}"; do
    for _ in $(seq 1 60); do curl -s -o /dev/null "http://127.0.0.1:${p##*:}/health" && break; sleep 1; done
  done
}

RESULTS="$OUT/results.md"
record() {  # record NAME PASS|FAIL DETAIL
  echo "| $1 | $2 | $3 |" >> "$RESULTS"
  echo "[$2] $1: $3"
}

# Exit code of a connection from one pod to host:port (0: connected).
connect() {
  k exec "deploy/$1" -- python -c "
import socket, sys
try:
    socket.create_connection(('$2', $3), timeout=5).close()
except OSError:
    sys.exit(1)" >/dev/null 2>&1
}

check_security() {
  local uid; uid="$(cat "$OUT/uid")"
  local enforce; enforce="$(kubectl get namespace "$NS" -o jsonpath='{.metadata.labels.pod-security\.kubernetes\.io/enforce}')"
  [ "$enforce" = restricted ] && record "Namespace enforces restricted pod security" PASS "label enforce=restricted" \
    || record "Namespace enforces restricted pod security" FAIL "enforce=$enforce"
  # The API server refuses a pod that breaks the profile (proves the label is enforced).
  if k run psa-probe --image="govhub/rulebook:$TAG" --image-pull-policy=Never --restart=Never \
      --overrides='{"spec":{"containers":[{"name":"p","image":"govhub/rulebook:'"$TAG"'","securityContext":{"privileged":true}}]}}' \
      >"$OUT/psa-probe.txt" 2>&1; then
    k delete pod psa-probe --wait=false >/dev/null 2>&1
    record "A privileged pod is refused" FAIL "it was admitted"
  else
    record "A privileged pod is refused" PASS "$(grep -o 'violates PodSecurity[^:]*' "$OUT/psa-probe.txt" | head -1)"
  fi
  local running; running="$(k get pods --field-selector=status.phase=Running -o name | wc -l)"
  local bad=0
  for s in "${SERVICES[@]}" mock-servicenow mock-mlflow mock-receivers fake-model; do
    [ "$(k exec "deploy/$s" -- id -u 2>/dev/null)" = "$uid" ] || bad=$((bad + 1))
  done
  [ "$(k exec statefulset/postgres -- id -u 2>/dev/null)" = "$uid" ] || bad=$((bad + 1))
  [ "$bad" = 0 ] && record "Every pod runs under the random UID" PASS "uid $uid in all ${#SERVICES[@]} services, 4 demo pieces and Postgres ($running pods running)" \
    || record "Every pod runs under the random UID" FAIL "$bad pod(s) not under uid $uid"
  local ro; ro="$(k exec deploy/rulebook -- sh -c 'touch /app/x 2>&1 || echo read-only')"
  case "$ro" in *read-only*|*Read-only*) record "Read-only root file system" PASS "rulebook cannot write /app" ;;
    *) record "Read-only root file system" FAIL "$ro" ;; esac
}

check_smoke() {
  export GOVHUB_KEYS_DIR="$KEYS"
  local token auth version next
  token="$(uv run --quiet python -m govhub_shared.auth.mint --keys "$KEYS" --aud rulebook --user demo-officer-01)"
  auth="Authorization: Bearer $token"
  version=$(python3 -c 'import json; print(json.load(open("data/catalogs/dadm-section6.en.json"))["catalog"]["metadata"]["version"])')
  next=$(python3 -c "v='$version'.split('.'); print(f'{v[0]}.{int(v[1]) + 1}.0')")
  store() {  # the five Canadian frameworks (Milestone 10), English and French
    for name in dadm-section6 psd aia gc-ai-strategy gc-ai-principles; do
      for lang in en fr; do
        curl --fail -sS -X POST localhost:8000/catalogs -H "$auth" -H 'content-type: application/json' \
          --data-binary "@data/catalogs/$name.$lang.json" >/dev/null || return 1
      done
    done
  }
  if store \
     && curl --fail -sS -X POST -H "$auth" "localhost:8000/catalogs/dadm-section6/versions/$version/retire-control/DADM-6.3.5" >/dev/null \
     && curl --fail -sS -H "$auth" "localhost:8000/catalogs/dadm-section6/diff?from=$version&to=$next" \
       | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["retired"] == ["DADM-6.3.5"]'; then
    record "API smoke test (store catalogs, retire, diff)" PASS "5 frameworks stored in EN and FR; DADM-6.3.5 retired in $next"
  else
    record "API smoke test (store catalogs, retire, diff)" FAIL "see the job log"
  fi
}

check_demo() {
  export GOVHUB_KEYS_DIR="$KEYS"
  if scripts/demo-impact.sh http://localhost:8000 "$OUT/demo-output" >"$OUT/demo-impact.log" 2>&1 \
     && scripts/demo-review.sh "$OUT/demo-review-output" >"$OUT/demo-review.log" 2>&1; then
    record "End-to-end demo (policy diff -> impact -> tasks -> decisions -> log -> POA&M)" PASS \
      "$(grep -c 'Demo checks passed' "$OUT"/demo-*.log) demo scripts passed"
  else
    record "End-to-end demo (policy diff -> impact -> tasks -> decisions -> log -> POA&M)" FAIL \
      "$(tail -3 "$OUT/demo-review.log" "$OUT/demo-impact.log" | tr '\n' ' ' | cut -c1-200)"
  fi
  if scripts/demo-monitoring.sh "$OUT/demo-monitoring-output" >"$OUT/demo-monitoring.log" 2>&1; then
    record "Monitoring demo (mock MLflow -> results -> breaches -> findings)" PASS \
      "$(grep -m1 '^Sweep' "$OUT/demo-monitoring.log" | cut -c1-160)"
    record "Notifications (signed webhook, Teams card, email; every attempt logged)" PASS \
      "$(grep -m1 '^Notifications' "$OUT/demo-monitoring.log" | cut -c1-160)"
  else
    record "Monitoring demo (mock MLflow -> results -> breaches -> findings)" FAIL \
      "$(tail -3 "$OUT/demo-monitoring.log" | tr '\n' ' ' | cut -c1-200)"
  fi
}

expect() {  # expect allowed|blocked FROM HOST PORT LABEL
  if connect "$2" "$3" "$4"; then got=allowed; else got=blocked; fi
  [ "$got" = "$1" ] && record "$5" PASS "$2 -> $3:$4 $got" || record "$5" FAIL "$2 -> $3:$4 $got, expected $1"
}

check_egress() {
  expect blocked rulebook mock-servicenow 8000 "Blocked: rulebook -> ServiceNow (mock)"
  expect allowed connector-hub mock-servicenow 8000 "Control: connector-hub -> ServiceNow (mock)"
  expect blocked control-centre mock-servicenow 8000 "Blocked: control-centre -> ServiceNow (mock)"
  expect blocked rulebook fake-model 8000 "Blocked: rulebook -> model server (fake)"
  expect allowed assessment-engine fake-model 8000 "Control: assessment-engine -> model server (fake)"
  expect blocked review-desk fake-model 8000 "Blocked: review-desk -> model server (fake)"
  expect blocked rulebook mock-mlflow 8000 "Blocked: rulebook -> MLflow (mock)"
  expect blocked assessment-engine mock-mlflow 8000 "Blocked: assessment-engine -> MLflow (mock)"
  expect allowed connector-hub mock-mlflow 8000 "Control: connector-hub -> MLflow (mock)"
  expect allowed connector-hub assessment-engine 8000 "Control: connector-hub -> assessment-engine (MLflow results)"
  expect blocked review-desk mock-receivers 8000 "Blocked: review-desk -> notification receivers (webhook)"
  expect blocked control-centre mock-receivers 2525 "Blocked: control-centre -> SMTP relay (mock)"
  expect allowed connector-hub mock-receivers 8000 "Control: connector-hub -> notification receivers (webhook)"
  expect allowed connector-hub mock-receivers 2525 "Control: connector-hub -> SMTP relay (mock)"
  expect blocked rulebook review-desk 8000 "Blocked: rulebook -> review-desk (no such call)"
  expect allowed control-centre review-desk 8000 "Control: control-centre -> review-desk"
  expect blocked fake-model postgres 5432 "Blocked: fake-model -> Postgres (not a database client)"
  expect allowed rulebook postgres 5432 "Control: rulebook -> Postgres"
  expect blocked connector-hub 1.1.1.1 443 "Blocked: connector-hub -> the internet (1.1.1.1:443)"
  expect blocked assessment-engine 1.1.1.1 443 "Blocked: assessment-engine -> the internet (1.1.1.1:443)"
}

status_with() {  # HTTP status of GET /catalogs on the rulebook with a token from KEYS_DIR
  local t; t="$(uv run --quiet python -m govhub_shared.auth.mint --keys "$1" --aud rulebook --user demo-officer-01)"
  curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $t" localhost:8000/catalogs
}

check_rotation() {
  local issuer=control-centre work="$OUT/rotation-control-centre" old new
  old="$(tr -d '\n' < "$KEYS/$issuer.kid")"
  local before; before="$(status_with "$KEYS")"
  WORK="$work" NAMESPACE="$NS" deploy/scripts/rotate-key.sh stage "$issuer" >"$OUT/rotation.log" 2>&1
  forward
  local staged_old staged_new; staged_old="$(status_with "$KEYS")"; staged_new="$(status_with "$work")"
  WORK="$work" NAMESPACE="$NS" deploy/scripts/rotate-key.sh switch "$issuer" >>"$OUT/rotation.log" 2>&1
  forward
  local ui; ui="$(curl -s -o /dev/null -w '%{http_code}' -c "$OUT/c.txt" -b "$OUT/c.txt" -X POST \
    -d user=demo-reviewer-01 localhost:8004/en/sign-in/demo)"
  local ui_page; ui_page="$(curl -s -o /dev/null -w '%{http_code}' -b "$OUT/c.txt" localhost:8004/en/review)"
  # The wait (5 min 30 s) is shortened here: the old key's tokens are then checked directly.
  WORK="$work" NAMESPACE="$NS" deploy/scripts/rotate-key.sh retire "$issuer" "$old" >>"$OUT/rotation.log" 2>&1
  forward
  local after_old after_new; after_old="$(status_with "$KEYS")"; after_new="$(status_with "$work")"
  new="$(tr -d '\n' < "$work/$issuer.kid")"
  local detail="before 200=$before; staged old/new $staged_old/$staged_new; UI after switch $ui/$ui_page; retired old/new $after_old/$after_new"
  if [ "$before $staged_old $staged_new $ui_page $after_old $after_new" = "200 200 200 200 401 200" ]; then
    record "Key rotation (control-centre: $old -> $new)" PASS "$detail"
  else
    record "Key rotation (control-centre: $old -> $new)" FAIL "$detail"
  fi
}

checks() {
  { echo "## Kind cluster: restricted pod security, random UID"; echo
    echo "Postgres image: \`$(cat "$OUT/postgres-digest.txt" 2>/dev/null)\`"; echo
    echo "| Check | Result | Detail |"; echo "|---|---|---|"; } > "$RESULTS"
  check_security
  forward
  check_smoke
  check_demo
  check_egress
  check_rotation
  echo
  cat "$RESULTS"
  ! grep -q "| FAIL |" "$RESULTS"
}

case "${1:-}" in
  up) up ;;
  forward) forward ;;
  checks) checks ;;
  down) kind delete cluster --name "$CLUSTER" ;;
  *) echo "usage: $0 up|forward|checks|down" >&2; exit 2 ;;
esac
