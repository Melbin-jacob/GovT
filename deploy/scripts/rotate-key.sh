#!/usr/bin/env bash
# Rotate one issuer's signing key in a running deployment, without refusing any valid
# token (docs/deployment.md). Three phases, run in order:
#
#   rotate-key.sh stage  ISSUER   new key made; its public key ADDED to the trust ConfigMap;
#                                 every service restarted so it trusts both keys
#   rotate-key.sh switch ISSUER   the issuer's Secret replaced by the new private key; the
#                                 issuer restarted (it now signs with the new key)
#   (wait at least 5 minutes + 30 s clock skew: tokens signed with the old key expire)
#   rotate-key.sh retire ISSUER OLD_KID   the old public key removed; services restarted
#
# Uses the namespace of the current kubectl context (or NAMESPACE). The new private key
# lives only in WORK (default ./rotation-ISSUER, mode 0700) until "switch"; delete it after.
set -euo pipefail
cd "$(dirname "$0")/../.."
phase="$1"; issuer="$2"
ns=()
[ -n "${NAMESPACE:-}" ] && ns=(--namespace "$NAMESPACE")
work="${WORK:-rotation-$issuer}"
k() { kubectl "${ns[@]}" "$@"; }
restart_all() {
  k rollout restart deployment -l app.kubernetes.io/part-of=govhub,app.kubernetes.io/component=service
  for d in $(k get deployment -l app.kubernetes.io/part-of=govhub,app.kubernetes.io/component=service -o name); do
    k rollout status "$d" --timeout=300s
  done
}
deployment_of() {  # the deployment that signs as ISSUER (none: a job reads it at its next run)
  case "$1" in control-centre-service) echo "" ;; *) echo "deployment/$1" ;; esac
}
case "$phase" in
  stage)
    mkdir -p "$work" && chmod 700 "$work"
    k get configmap govhub-trust -o jsonpath='{.data.trust\.json}' > "$work/trust.json"
    uv run --quiet python -m govhub_shared.auth.rotate new "$issuer" --trust "$work/trust.json" --out "$work"
    k create configmap govhub-trust --from-file=trust.json="$work/trust.json" --dry-run=client -o yaml | k apply -f -
    restart_all
    echo "staged: every service trusts $(cat "$work/$issuer.kid") as well; now run: switch $issuer" ;;
  switch)
    k create secret generic "govhub-key-$issuer" --from-file=key.pem="$work/$issuer.pem" \
      --from-file=key.kid="$work/$issuer.kid" --dry-run=client -o yaml | k apply -f -
    d="$(deployment_of "$issuer")"
    if [ -n "$d" ]; then k rollout restart "$d" && k rollout status "$d" --timeout=300s; fi
    echo "switched: $issuer signs with $(cat "$work/$issuer.kid"); wait 5 min 30 s, then: retire $issuer OLD_KID" ;;
  retire)
    old="$3"
    k get configmap govhub-trust -o jsonpath='{.data.trust\.json}' > "$work/trust.json"
    uv run --quiet python -m govhub_shared.auth.rotate retire "$issuer" "$old" --trust "$work/trust.json"
    k create configmap govhub-trust --from-file=trust.json="$work/trust.json" --dry-run=client -o yaml | k apply -f -
    restart_all
    echo "retired $old: delete $work (it holds the new private key)" ;;
  *) echo "usage: $0 stage|switch|retire ISSUER [OLD_KID]" >&2; exit 2 ;;
esac
