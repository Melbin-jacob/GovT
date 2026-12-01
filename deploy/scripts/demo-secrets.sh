#!/usr/bin/env bash
# Development and CI only: create the Secrets and the trust ConfigMap the govhub chart
# expects, in the current kubectl namespace (or NAMESPACE). Real deployments create them
# from their own secret store (docs/deployment.md). Keys come from the hub's own generator
# (ES256, one key per issuer); passwords are random, URL-safe.
#
#   deploy/scripts/demo-secrets.sh [KEYS_DIR]
set -euo pipefail
cd "$(dirname "$0")/../.."
ns=(--namespace "${NAMESPACE:-$(kubectl config view --minify -o jsonpath='{..namespace}' 2>/dev/null || true)}")
[ -n "${ns[1]}" ] || ns=()
keys="${1:-$(mktemp -d)}"
apply() { kubectl "${ns[@]}" apply -f -; }
secret() { kubectl "${ns[@]}" create secret generic "$@" --dry-run=client -o yaml | apply; }
random() { python3 -c "import secrets; print(secrets.token_urlsafe(24).replace('-', 'a').replace('_', 'b'))"; }

[ -f "$keys/trust.json" ] || uv run --quiet python -m govhub_shared.auth.devkeys "$keys" >/dev/null
for pem in "$keys"/*.pem; do
  issuer="$(basename "$pem" .pem)"
  secret "govhub-key-$issuer" --from-file=key.pem="$pem" --from-file=key.kid="$keys/$issuer.kid"
done
kubectl "${ns[@]}" create configmap govhub-trust --from-file=trust.json="$keys/trust.json" \
  --dry-run=client -o yaml | apply

# Keep existing passwords on a re-run (the database already uses them).
if ! kubectl "${ns[@]}" get secret govhub-db >/dev/null 2>&1; then
  secret govhub-db --from-literal=owner-password="$(random)" \
    --from-literal=app-password="$(random)" --from-literal=admin-password="$(random)"
fi
secret govhub-servicenow --from-literal=username=govhub.integration \
  --from-literal=password=mock-only-password
# The mock MLflow's fixed, fictional token (data/demo/mlflow/seed.json); not a secret.
secret govhub-mlflow --from-literal=token=demo-mlflow-token-not-a-secret
# The demo webhook signing secret (fixed, fictional; the mock receivers check it).
secret govhub-notify --from-literal=DEMO=demo-webhook-secret-not-a-secret
secret govhub-evidence --from-literal=key="$(python3 -c 'import base64, os; print(base64.b64encode(os.urandom(32)).decode())')"
secret govhub-oidc --from-literal=client-secret=dev-only-fictional-client-secret
echo "Secrets ready (keys in $keys)"
