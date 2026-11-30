# Deployment: Kubernetes and OpenShift (Helm)

Two charts in `deploy/helm/`:

- `govhub`: the five services, their migrations (Jobs), the housekeeping CronJob, the
  NetworkPolicies, and, for the demo only, the mock ServiceNow, the scripted fake model
  and (optionally) Keycloak with the fictional realm.
- `govhub-postgres`: a demo-only PostgreSQL 16 (`quay.io/sclorg/postgresql-16-c9s`,
  built for arbitrary UIDs) with a Job that creates the databases and the app role.
  Production uses an external, managed PostgreSQL.

**What has been tested, and where.** CI installs both charts on a throwaway kind cluster
whose namespace enforces Kubernetes' `restricted` pod security, with every pod running
under a random high UID (as OpenShift assigns them); it runs the API smoke test and the
review demo, checks that disallowed egress is blocked, and rotates a key. The charts have
**not yet been tested on a real OpenShift cluster**: the Route and EgressFirewall
templates are rendered and checked in tests, not applied to OpenShift.

## Security of every pod

Every pod: `runAsNonRoot`, no fixed UID (OpenShift's `restricted-v2` SCC assigns one;
`podSecurity.runAsUser` exists for clusters that need it), `seccompProfile: RuntimeDefault`;
every container: no privilege escalation, all capabilities dropped, not privileged, a
read-only root file system with an in-memory `/tmp` (Keycloak and PostgreSQL excepted:
they write in their own directories). No host network, ports or paths. No service account
token is mounted. `deploy/tests/test_chart.py` checks all of this on the rendered charts.

## Secrets the deployment provides

The charts create no Secret: they reference these (development: `deploy/scripts/demo-secrets.sh`).

| Name | Keys | Used by |
|---|---|---|
| `govhub-db` | `owner-password`, `app-password` (URL-safe characters) | migrations (owner), services and housekeeping (app role) |
| `govhub-mlflow` | `token` (optional) | connector-hub (MLflow) |
| `govhub-notify` | one key per webhook signing secret (`DEMO` becomes `NOTIFY_SECRET_DEMO`) | connector-hub |
| `govhub-smtp` | `username`, `password` (optional) | connector-hub (SMTP relay) |
| `govhub-key-<issuer>` | `key.pem`, `key.kid` | one per issuer: `control-centre` (user tokens), `control-centre-service` (housekeeping), `rulebook`, `review-desk`, `assessment-engine`, `connector-hub`; each pod mounts only its own |
| ConfigMap `govhub-trust` | `trust.json` | every service: the public keys of every issuer |
| `govhub-servicenow` | `username`, `password` | connector-hub |
| `govhub-oidc` | `client-secret` | control-centre |
| `govhub-evidence` | `key` (base64 of 32 bytes) | assessment-engine (AES-256-GCM of evidence files) |

## Install

Demo (synthetic data, fictional users, everything inside the cluster):

```bash
kubectl create namespace govhub
kubectl label namespace govhub pod-security.kubernetes.io/enforce=restricted
kubectl config set-context --current --namespace govhub
deploy/scripts/demo-secrets.sh
helm install govhub-db deploy/helm/govhub-postgres --wait --wait-for-jobs
helm install govhub deploy/helm/govhub -f deploy/helm/govhub/values-demo.yaml --wait
kubectl port-forward service/control-centre 8004:8000
```

`make demo-k8s` does all of this on a local kind cluster.

Production-like: start from `deploy/helm/govhub/values-production.yaml` (every `CHANGE ME`),
create the Secrets from your secret store, then `helm install govhub deploy/helm/govhub
-f values-production.yaml`. The images are built from this repository
(`docker build -f services/<name>/Dockerfile -t <registry>/govhub/<name>:<tag> .`) and
pushed to your own registry; set `image.repository` and `image.tag`.

### External PostgreSQL

The DBA runs, once, as a superuser (or a role with CREATEDB and CREATEROLE):

```sql
CREATE ROLE govhub LOGIN PASSWORD '...';          -- owner: migrations only
CREATE ROLE govhub_app LOGIN PASSWORD '...' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE DATABASE rulebook OWNER govhub;
CREATE DATABASE review_desk OWNER govhub;
CREATE DATABASE assessment_engine OWNER govhub;
CREATE DATABASE control_centre OWNER govhub;
```

The migrations grant `govhub_app` what it needs. Use `database.sslmode: verify-full`.

## Migrations and upgrades

Each service with a database has a migration Job (`migrate-<service>`), a Helm
pre-install/pre-upgrade hook that runs `<service> migrate` as the owner. The services run
as `govhub_app`, which owns nothing and cannot bypass row-level security. Each migrate
command holds an advisory lock, so a re-run or a second replica is safe.

## Housekeeping

The `housekeeping` CronJob (daily, 03:17 by default) runs `control-centre housekeeping` as
control-centre's service identity: it records expired break-glass grants, applies each
tenant's retention period (docs/identity.md) and turns monitoring breaches into findings
(the monitoring sweep: breaches -> monitoring impact report -> ServiceNow tasks -> review
queue, `housekeeping.monitoringSweep`; a breach that lasts stays one finding).

## Network rules

`templates/networkpolicy.yaml` denies all traffic in and out of every hub pod, then allows:

| From | To | Port |
|---|---|---|
| control-centre | rulebook, review-desk, connector-hub, assessment-engine | 8000 |
| review-desk | assessment-engine, connector-hub | 8000 |
| assessment-engine | rulebook, review-desk | 8000 |
| connector-hub | rulebook | 8000 |
| housekeeping | assessment-engine, rulebook, review-desk, connector-hub (monitoring sweep) | 8000 |
| **connector-hub only** | ServiceNow (`networkPolicy.servicenow.cidrs`; demo: mock-servicenow) | 443 |
| **connector-hub only** | MLflow (`networkPolicy.mlflow.cidrs`; demo: mock-mlflow) | 443 |
| **connector-hub only** | webhooks, Teams and the SMTP relay (`networkPolicy.notify.cidrs`; demo: mock-receivers) | 443, 587 |
| **control-centre only** | the sign-in provider (`networkPolicy.signIn.cidrs`; demo: Keycloak) | 443 |
| **assessment-engine only** | the model server (`networkPolicy.model.cidrs`; demo: fake-model) | as set |
| services, migration Jobs, housekeeping | PostgreSQL | 5432 |
| every pod | cluster DNS | 53 (OpenShift: 5353) |
| people (`networkPolicy.usersFrom`) | control-centre | 8000 |

Standard NetworkPolicies match IP ranges, not host names. **ServiceNow's addresses (and
those of cloud sign-in providers) can change**: keep the ranges in the values current, and
on OpenShift also enable `egressFirewall` (`templates/egressfirewall.yaml`), which allows
named hosts and denies the rest of the internet for the namespace. The NetworkPolicies
still decide which pod may use each destination. `deploy/tests/test_network_policy.py`
evaluates the rendered policies against this table; CI checks a real cluster enforces them.

## Key rotation

Tokens live at most 5 minutes, with 30 seconds of clock skew allowed. To rotate one
issuer's key without refusing any valid token:

1. **Stage**: `deploy/scripts/rotate-key.sh stage ISSUER`. A new key is made, its public
   key added to the trust ConfigMap, and every service restarted, so each trusts both keys.
2. **Switch**: `deploy/scripts/rotate-key.sh switch ISSUER`. The issuer's Secret holds the
   new private key and the issuer restarts; it signs with the new key from now on.
3. **Wait** at least 5 minutes 30 seconds: every token signed with the old key has expired.
4. **Retire**: `deploy/scripts/rotate-key.sh retire ISSUER OLD_KID`. The old public key
   is removed from the trust file and the services restart.
5. Delete the working folder (`rotation-ISSUER/`): it holds the new private key.

An issuer's last key is never removed (`govhub_shared.auth.rotate` refuses). In a real
deployment the new private key goes to the secret store, not a local folder. CI runs this
procedure on the kind cluster (with a shortened wait, the old key's tokens being checked
directly) and checks that calls keep working at every step.

## OpenShift notes

- Set `expose.type: route` (edge TLS) and `networkPolicy.dns` for `openshift-dns` (port
  5353), as in `values-production.yaml`.
- The `restricted-v2` SCC applies: no `runAsUser`, the images write only where group 0
  may write.
- `egressFirewall.enabled: true` needs OVN-Kubernetes (the default network since 4.12).
