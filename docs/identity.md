# Identity: sign-in, internal tokens, roles

## How it fits together

```
browser ──(OIDC code flow + PKCE)──> sign-in provider (Keycloak locally / Entra ID)
   │                                        ▲
   ▼                                        │ only control-centre calls it,
control-centre ── internal token (ES256, 5 min, one audience) ──> rulebook,
   (session)                                │                     review-desk,
                                            │                     assessment-engine,
                                            │                     connector-hub
services ── their own service tokens ──> each other (internal network)
```

- **control-centre** is the only component that talks to the sign-in provider, and only
  to the hosts in `OIDC_ALLOWED_HOSTS` (HTTPS; plain HTTP only with
  `OIDC_ALLOW_INSECURE_HTTP=1` for a local Keycloak). connector-hub still calls ServiceNow.
  Nothing else calls out.
- After sign-in, control-centre keeps a **server-side session** (the cookie holds a random
  token; the database holds its hash): idle 30 minutes, at most 8 hours (PLACEHOLDER).
- For every call to a hub service, control-centre mints an **internal token** for that
  service only (`aud`), valid 5 minutes, signed ES256 with a key ID (`kid`). It carries
  the user's roles per tenant. Services verify it against a local **trust file** of
  public keys and never contact the sign-in provider.
- Services call each other with tokens signed by **their own keys** (service identities).

## Roles

| Role | Scope | Notes |
|---|---|---|
| `system-owner` | per tenant | their tenant's systems and evidence |
| `reviewer` | per tenant | findings, decisions, assessments |
| `tenant-admin` | per tenant | data settings, residency labels, evidence deletion, break-glass approval; holds `profile-assignment` (which profiles apply to the tenant's systems) |
| `auditor` | per tenant | read-only, including logs |
| `governance-officer` | platform | shared catalogs and drafts |
| `platform-admin` | platform | operations; no tenant data without a break-glass grant |

Role and group names here are **fictional and unverified**: replace them with your own.

## Local and CI: Keycloak

The Compose file has a Keycloak service (profile `oidc`, image
`quay.io/keycloak/keycloak:26.0.7`) with a fictional realm
(`docker/keycloak/govhub-realm.json`, generated from `data/demo/users.toml` by
`scripts/make_keycloak_realm.py`; a test keeps them in sync).

```bash
docker compose --profile oidc up -d --wait keycloak
AUTH_MODE=oidc make up
```

Open http://127.0.0.1:8004 and sign in as a fictional user, e.g. `demo-reviewer-01`,
password `dev-only-fictional` (local and CI only). Keycloak's console is on
http://127.0.0.1:8080 (admin / `dev-only-admin`).

- Realm `govhub`, client `control-centre`: confidential client, standard flow only
  (no direct grants), PKCE `S256` required, redirect `http://127.0.0.1:8004/auth/callback`.
- Groups: `/govhub/<tenant>/<role>` and `/govhub/platform/<role>`. A **group membership**
  mapper puts full paths in the ID token's `groups` claim.
- Inside Compose, control-centre fetches discovery from `http://keycloak:8080` (backchannel)
  while browsers use `http://127.0.0.1:8080`: `KC_HOSTNAME` sets the issuer to the
  browser address and `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true` lets the token and key
  endpoints answer on the internal name.

## The same setup with Microsoft Entra ID (documented, not yet tested)

No Entra test tenant has been used yet (project owner's answer 8); the steps below follow
the same configuration control-centre reads, and need to be confirmed on a real tenant.

1. **App registration** (Entra admin centre > App registrations > New): a web app.
   - Redirect URI (Web): `https://<control-centre host>/auth/callback`.
   - Front-channel logout URL: `https://<control-centre host>/en/sign-in`.
   - Certificates & secrets: a client secret (or, better, a certificate; control-centre
     reads the secret from `OIDC_CLIENT_SECRET`, from a Kubernetes secret).
   - API permissions: `openid`, `profile`, `email` (delegated).
2. **Groups in the token**: Token configuration > Add groups claim > Security groups, ID
   token. Entra sends group **object IDs**, not paths, so list each group in
   `data/config/oidc-roles.toml` under `[groups]`:

   ```toml
   user_id_claim = "oid"
   [groups]
   "<object id>" = { tenant = "dept-a", role = "reviewer" }
   "<object id>" = { platform = "governance-officer" }
   ```

   Users in more than 200 groups get a "groups overage" claim instead of the list; assign
   only the hub's groups to the app (Enterprise applications > the app > Properties >
   Assignment required, and Token configuration > "Groups assigned to the application").
   App roles are an alternative to groups (one role value per tenant and role).
3. **control-centre configuration**:

   ```bash
   AUTH_MODE=oidc
   OIDC_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
   OIDC_CLIENT_ID=<application (client) id>
   OIDC_CLIENT_SECRET=<from a secret>
   OIDC_REDIRECT_URL=https://<control-centre host>/auth/callback
   OIDC_ALLOWED_HOSTS=login.microsoftonline.com
   ```

   PKCE `S256` is used as with Keycloak. The ID token is verified against Entra's
   published keys (signature, issuer, audience = client ID, expiry, nonce).
4. **Network**: control-centre must reach `login.microsoftonline.com` over HTTPS; nothing
   else in the hub does.

## Demo mode (evaluator walkthroughs)

`AUTH_MODE=demo` replaces sign-in with fictional users chosen on the page ("Acting as")
and shows the banner "Demo mode: fictional users, no sign-in." Services still receive only
internal tokens. It **refuses to start** unless control-centre is bound to a loopback or
internal address (or to all interfaces with `GOVHUB_INTERNAL_ONLY=1`, as in Compose where
ports are published on 127.0.0.1) **and** every tenant is marked synthetic.

## Keys

`python -m govhub_shared.auth.devkeys var/keys` makes development keys and `trust.json`
(Compose does this in a one-shot `keys` container into its own volume). In production,
each issuer's private key is a secret mounted into that service only, and every service
gets the same trust file. **Rotation**: add the new public key (new `kid`) to the trust
file everywhere, switch the issuer to the new private key, then remove the old public key
after at most 5 minutes plus clock skew.

## Tenant isolation in the database (row-level security)

Every table holding one tenant's data has a `tenant` column and a PostgreSQL policy
(`govhub_shared.tenancy`), enabled on 12 tables: the rulebook's `ai_systems` and
`profile_assignments`; review-desk's `findings`, `review_sessions`, `decision_log`,
`tenant_decision_log` and `poam_versions`; the engine's `evidence_documents`, `evidence_passages`, `system_facts`,
`assessments` and `assessment_results_documents`. Each request's database session is bound
to the caller's tenants (the same rule as the application's checks: the tenants where the
caller holds one of the service's tenant roles; every tenant only for a service token with
the all-tenants scope). The binding is two transaction-local settings, re-applied at the
start of every transaction; when they are absent the policies return no rows.

The services connect as `govhub_app`, which owns no table and has no `BYPASSRLS`, so the
policies bind it. Migrations and `assessment-engine backfill-tenants` run as the owner
(`*_MIGRATION_DATABASE_URL`), which RLS is not forced on.

A few platform operations read across tenants, each named in code (`tenancy.widened`)
and listed, with what they return, in `docs/access-matrix.md` ("Documented cross-tenant
reads"); `scripts/access_matrix.py` fails if any other function widens the scope. Writes
are still checked under the caller's scope. Decision chains are per tenant, so appending
a decision reads only that tenant's chain.

The policies back up the application's own checks (a forgotten filter returns nothing
rather than another tenant's rows). They do not defend against arbitrary SQL run as the
app role, which could change the settings. control-centre's tables (tenants, sign-in
sessions) are platform tables and have no policy. connector-hub's database (Milestone 9)
holds notification subscriptions, notifications, deliveries and their attempt log, each
with a `tenant` column and the policy.

## Access log

Every service holding tenant data keeps an `access_log` table (`govhub_shared.accesslog`):
one hash chain per tenant, append-only (database triggers), row-level security by tenant,
the same record hashing as the decision logs. A record says who (user or service ID, kind,
roles in that tenant and platform roles, break-glass grant if any), what (an action code),
on what (system, document, passage, grant IDs) and when. It never holds evidence text,
file names, search queries or model output.

Recorded today: in the assessment engine, every evidence list, passage read, search,
facts read, assessment and assessment-results read, review-desk's provenance check, and
every upload and facts write; in the rulebook, profile assignments (a tenant-admin
action); in control-centre, tenant settings, break-glass grants and retention runs (later
commits). The record is written in the same transaction as the access, before the
response: if it cannot be written, the access fails. Tenant-admins and auditors read and
verify their tenant's chain (`GET /access-log`, `GET /access-log/verify` on each service).

## Break-glass grants

A platform-admin has no tenant role. To read one tenant's data (an incident, a support
request), they request a grant in control-centre with a reason. A tenant-admin of that
tenant approves or denies it; never the requester (checked in code and by a database
constraint). While the grant is active (4 hours from approval, PLACEHOLDER), the
platform-admin's session carries the `auditor` role in that tenant only, and every token
minted for them names the grant (`grant` claim). Services refuse a `grant` claim unless it
belongs to a platform-admin with exactly one tenant, read-only. Every read under the grant
is recorded with the grant's ID in that tenant's access logs. A tenant-admin (or the
platform-admin) can end it early; after its time it ends on its own, and the housekeeping
job (`control-centre housekeeping`, a scheduled job) records the expiry.

Every step (request, approve or deny, revoke, expire) is recorded in the tenant's access
log. The tenant's tenant-admins and auditors see all its grants; a platform-admin sees only
the grants they requested (row-level security on the requester, `govhub.actor`). A
platform-admin has at most one pending or active grant at a time.

## Retention and deletion

Each tenant's retention period is in its data settings (2 years, PLACEHOLDER). The
scheduled job `control-centre housekeeping` (a Kubernetes CronJob; control-centre's service
key, all-tenants scope) asks the assessment engine, per tenant, to delete evidence uploaded
before `now - period` (`POST /retention/apply`, that identity only). The engine deletes
the documents, their passages and their files, and records one `retention.delete` per
document in the tenant's access log (document, system, the file's SHA-256 as proof of what
was deleted, upload time, run ID; never content). control-centre records the run
(`retention_runs`, and `retention.run` in the tenant's access log), including failures; a
failure in one tenant never stops the others. A tenant-admin can also delete one document
(`DELETE /evidence/{id}`, recorded as `evidence.delete`).

Nothing in a log or a decision is deleted, so every hash chain stays whole; assessments
are kept (the record of what a person decided on). Files are stored per tenant, so one
tenant's deletion never touches another's; files stored before Milestone 7 (shared by
content) are removed only once no document of any tenant refers to them.
