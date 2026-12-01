# Access matrix (role by endpoint)

Generated from `docs/access-matrix.toml` by `scripts/access_matrix.py`; a test fails
if any route of the five services is missing or if a declared gate differs from the
code. Roles: SO system-owner, RV reviewer, GO governance-officer, TA tenant-admin,
AU auditor (read-only), PA platform-admin. **Scope** says what the roles apply to:
`shared` (not tenant data), `tenant` (only the caller's tenants: other tenants'
records are "not found"), `platform`, `public` (probes and sign-in pages).
Gates: `require` (checked before the endpoint runs), `code` (checked per tenant or
per system inside the endpoint), `session` (control-centre pages: a signed-in user;
the services behind them check the user's token again), `public`.

## rulebook

| Method | Path | Gate | Roles | Services | Scope | Notes |
|---|---|---|---|---|---|---|
| POST | `/sources` | require | GO | - | shared |  |
| GET | `/sources` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/sources/{instrument}/versions/{version}` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/sources/{instrument}/versions/{version}/clauses/{number}` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/sources/{instrument}/diff` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| POST | `/sources/{instrument}/diff` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| PUT | `/profiles/{name}` | require | GO | - | shared |  |
| GET | `/profiles` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/profiles/{name}` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| PUT | `/inventory` | require | - | connector-hub | platform | replaces every tenant's systems; needs all-tenants scope |
| GET | `/inventory` | require | AU, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | tenant | systems of the caller's tenants only |
| GET | `/systems/{system_id}` | require | AU, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | tenant |  |
| PUT | `/systems/{system_id}/profiles` | require | TA | - | tenant | capability profile-assignment, in the system's tenant |
| POST | `/impact-reports` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | tenant | shared controls; systems of the caller's tenants only |
| POST | `/drafts/batches` | require | GO | - | shared |  |
| GET | `/drafts/batches` | require | AU, GO, RV | assessment-engine | shared |  |
| GET | `/drafts/batches/{batch_id}` | require | AU, GO, RV | assessment-engine | shared |  |
| PUT | `/drafts/items/{item_id}/model/{lang}` | require | - | assessment-engine | shared |  |
| GET | `/drafts/log/verify` | require | AU, GO | - | shared |  |
| POST | `/drafts/sessions` | require | GO, RV | - | shared |  |
| POST | `/drafts/batches/{batch_id}/views` | require | GO, RV | - | shared |  |
| PUT | `/drafts/items/{item_id}` | require | GO, RV | - | shared |  |
| POST | `/drafts/items/{item_id}/approve` | require | GO | - | shared |  |
| POST | `/drafts/items/{item_id}/reject` | require | GO | - | shared |  |
| GET | `/drafts/batches/{batch_id}/publish-defaults` | require | AU, GO, RV | assessment-engine | shared |  |
| POST | `/drafts/batches/{batch_id}/publish` | require | GO | - | shared | only with the ID of a current preview (shown first) |
| GET | `/drafts/batches/{batch_id}/preview` | require | GO | - | platform | the impact report of the version publishing would store (every tenant's systems) |
| GET | `/drafts/batches/{batch_id}/change-set` | require | AU, GO | - | shared |  |
| GET | `/drafts/log/export` | require | AU, GO | - | shared |  |
| GET | `/health` | public | - | - | public | probe |
| GET | `/ready` | public | - | - | public | probe |
| POST | `/catalogs` | require | GO | - | shared |  |
| GET | `/catalogs` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/catalogs/{name}/versions/{version}` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| POST | `/catalogs/{name}/versions/{version}/retire-control/{control_id}` | require | GO | - | shared |  |
| POST | `/catalogs/{name}/diff` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/catalogs/{name}/diff` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| POST | `/profiles/resolve` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/controls/{control_id}` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared |  |
| GET | `/access-log` | require | AU, TA | - | tenant | the tenant's access-log records (admin actions) |
| GET | `/access-log/verify` | require | AU, TA | - | tenant | recomputes the tenant's access-log chain |
| GET | `/crosswalks` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared | crosswalks between frameworks (shared reference data, links only) |
| GET | `/crosswalks/{name}` | require | AU, GO, RV, SO, TA | assessment-engine, connector-hub, control-centre-service, review-desk | shared | one crosswalk with its OSCAL profile document |

## review-desk

| Method | Path | Gate | Roles | Services | Scope | Notes |
|---|---|---|---|---|---|---|
| GET | `/health` | public | - | - | public | probe |
| GET | `/ready` | public | - | - | public | probe |
| GET | `/batch-accept/eligible` | require | SO, RV, TA, AU | assessment-engine, control-centre-service | tenant |  |
| POST | `/batch-accept` | require | RV | - | tenant | each finding checked on its own (eligibility, role in its tenant, conflict of interest); one log record each |
| POST | `/rechecks/sample` | require | GO | control-centre-service | platform | the weekly blind re-check sample of every tenant (once per tenant and week); logged |
| GET | `/rechecks` | require | SO, RV, TA, AU | assessment-engine, control-centre-service | tenant | open re-checks without the first decision; never the caller's own decisions |
| POST | `/rechecks/{item_id}` | code | RV | - | tenant | not the first decider; conflict of interest checked; logged; a disagreement is flagged |
| GET | `/rechecks/pairs` | require | SO, RV, TA, AU | assessment-engine, control-centre-service | tenant | human-vs-human pairs (IDs and verdicts) for the accuracy harness |
| GET | `/fixes/awaiting` | require | - | assessment-engine | tenant | a system's findings waiting for remediation evidence |
| PUT | `/findings/{finding_id}/recheck` | require | - | assessment-engine | tenant | the re-check after a fix; met with enough confidence proposes closure (a person confirms) |
| GET | `/governance-leads` | require | SO, RV, TA, AU | assessment-engine, control-centre-service | tenant |  |
| PUT | `/governance-leads/{tenant}` | code | TA | - | tenant | names the tenant's governance lead; logged in the tenant's decision chain |
| GET | `/rollout/plans` | require | SO, RV, TA, AU | assessment-engine, control-centre-service | tenant |  |
| POST | `/rollout/plans/{plan_id}/confirm` | code | RV, TA | - | tenant | only the tenant's named governance lead; moves later waves' due dates; logged |
| POST | `/escalations/run` | require | GO | control-centre-service | platform | the housekeeping job: past-due findings of every tenant, escalated once to each lead |
| POST | `/intake/impact-report` | require | GO | connector-hub, control-centre-service | tenant |  |
| GET | `/queue` | require | AU, RV, SO, TA | assessment-engine, control-centre-service | tenant |  |
| GET | `/findings/{finding_id}` | require | AU, RV, SO, TA | assessment-engine, control-centre-service | tenant |  |
| PUT | `/findings/{finding_id}/assessment` | require | - | assessment-engine | tenant | engine drafts; the finding stays open |
| POST | `/findings/{finding_id}/open` | require | RV | - | tenant | a reviewer of the finding's tenant |
| POST | `/findings/{finding_id}/decisions` | require | RV | - | tenant | a reviewer of the finding's tenant; refused on conflict of interest |
| GET | `/poam` | require | AU, RV, SO, TA | assessment-engine, control-centre-service | tenant |  |
| GET | `/poam/{system_id}` | require | AU, RV, SO, TA | assessment-engine, control-centre-service | tenant |  |
| GET | `/findings/{finding_id}/decisions` | require | AU, RV, SO, TA | assessment-engine, control-centre-service | tenant |  |
| GET | `/decision-log/verify` | require | AU, RV, TA | - | tenant |  |
| GET | `/decision-log/checkpoint-status` | require | AU, RV, TA | - | tenant |  |
| GET | `/decision-log/export` | require | AU, RV, TA | - | tenant | records of the caller's tenants |
| POST | `/decision-log/verify-export` | require | AU, RV, TA | - | tenant |  |
| GET | `/decision-log/checkpoint` | require | AU, RV, TA | - | tenant |  |
| GET | `/decision-log/chains` | require | AU, RV, TA | - | tenant | the caller's tenants' chains; the legacy log's closing head |
| GET | `/decision-log/legacy` | require | AU, RV, TA | - | platform | documented exception: verifies the closed single log across tenants, counts and hashes only |
| POST | `/forecast` | require | AU, GO, RV, TA | - | tenant |  |
| GET | `/forecast` | require | AU, GO, RV, TA | - | tenant |  |

## assessment-engine

| Method | Path | Gate | Roles | Services | Scope | Notes |
|---|---|---|---|---|---|---|
| GET | `/health` | public | - | - | public | probe |
| GET | `/ready` | public | - | - | public | probe |
| GET | `/evidence-policy` | require | AU, GO, PA, RV, SO, TA | control-centre-service, review-desk | tenant |  |
| POST | `/systems/{system_id}/evidence` | code | SO, RV | - | tenant | uploader recorded (conflict of interest); access-logged later |
| GET | `/systems/{system_id}/evidence` | code | SO, RV, TA, AU | - | tenant | metadata only, no text |
| GET | `/evidence/{document_id}/passages` | code | SO, RV, AU | - | tenant | evidence text |
| GET | `/systems/{system_id}/evidence/search` | code | SO, RV, AU | - | tenant | evidence text |
| PUT | `/systems/{system_id}/facts` | code | SO, RV | - | tenant | writer recorded (conflict of interest) |
| GET | `/systems/{system_id}/facts` | code | SO, RV, AU | - | tenant |  |
| GET | `/systems/{system_id}/provenance` | require | - | review-desk | tenant | who uploaded evidence or wrote facts (conflict of interest) |
| GET | `/systems/{system_id}/rule-checks` | code | SO, RV, AU | - | tenant |  |
| POST | `/assessments` | code | RV | - | tenant | drafts only; a person decides |
| GET | `/assessments/{assessment_id}` | code | SO, RV, AU | - | tenant |  |
| GET | `/runs/{run_id}/assessment-results` | code | SO, RV, AU | - | tenant | OSCAL assessment-results |
| POST | `/systems/{system_id}/assess-open-findings` | code | RV | - | tenant | drafts go to review-desk |
| POST | `/drafting/batches/{batch_id}/draft` | require | GO | - | tenant |  |
| POST | `/systems/{system_id}/recheck-fixes` | code | RV, SO | - | tenant | re-assesses findings waiting for a fix; drafts only, never closes |
| GET | `/monitoring/config` | require | SO, RV, TA, AU, GO, PA | control-centre-service, review-desk | shared | measures, default thresholds (PLACEHOLDER), measure-to-check mappings |
| GET | `/systems/{system_id}/monitoring` | code | SO, RV, TA, AU | - | tenant | thresholds in force, latest results, monitoring checks |
| GET | `/systems/{system_id}/monitoring/history` | code | SO, RV, TA, AU | - | tenant |  |
| PUT | `/systems/{system_id}/monitoring/thresholds/{measure}` | code | TA | - | tenant | a new threshold version; access-logged |
| PUT | `/monitoring/tenants/{tenant}/thresholds/{measure}` | code | TA | - | tenant | a new department-wide threshold version; access-logged |
| POST | `/systems/{system_id}/measurements` | code | SO | - | tenant | also the connector-hub service (MLflow); recorder kept (conflict of interest) |
| POST | `/systems/{system_id}/measurements/csv` | code | SO | - | tenant | CSV upload for teams without MLflow; recorder kept (conflict of interest) |
| GET | `/monitoring/breaches` | require | GO, RV | control-centre-service | tenant | breached monitoring checks per system (input of a monitoring impact report) |
| GET | `/access-log` | require | AU, TA | - | tenant | the tenant's access-log records (who read evidence, admin actions) |
| GET | `/access-log/verify` | require | AU, TA | - | tenant | recomputes the tenant's access-log chain |
| DELETE | `/evidence/{document_id}` | code | TA | - | tenant | a tenant-admin of the system's tenant; recorded in its access log |
| POST | `/retention/apply` | require | - | control-centre-service | platform | the retention job, all-tenants scope; one access-log record per deleted document |

## connector-hub

| Method | Path | Gate | Roles | Services | Scope | Notes |
|---|---|---|---|---|---|---|
| GET | `/ready` | public | - | - | public | probe (the notification database answers) |
| POST | `/notifications/events` | require | - | assessment-engine, control-centre-service, review-desk, rulebook | tenant | hub services only; parameters are IDs, codes and counts (free text refused) |
| POST | `/notifications/deliver` | require | GO | control-centre-service | platform | retries due deliveries of every tenant (the housekeeping job) |
| GET | `/notifications` | code | TA, AU | - | tenant | the tenant's notifications, deliveries and every attempt (codes and destinations) |
| GET | `/notifications/subscriptions` | code | TA, AU | - | tenant |  |
| POST | `/notifications/subscriptions` | code | TA | - | tenant | allow-listed hosts and email domains only; access-logged |
| DELETE | `/notifications/subscriptions/{subscription_id}` | code | TA | - | tenant | deactivates (never deletes); access-logged |
| GET | `/access-log` | require | AU, TA | - | tenant | the tenant's access-log records (subscription changes) |
| GET | `/access-log/verify` | require | AU, TA | - | tenant | recomputes the tenant's access-log chain |
| POST | `/mlflow/sync` | require | GO | control-centre-service | platform | pulls mapped MLflow models (versions, metrics, artifact metadata only) into monitoring results |
| GET | `/health` | public | - | - | public | probe |
| POST | `/inventory/sync` | require | TA | control-centre-service | platform | the sync job runs as connector-hub, all tenants |
| POST | `/tasks/sync-impact-report` | require | GO | control-centre-service, review-desk | shared |  |
| POST | `/tasks` | require | - | review-desk | shared |  |
| GET | `/tasks/notes` | require | AU, GO, RV, TA | review-desk | shared |  |
| POST | `/tasks/{correlation_id}/notes` | require | - | review-desk | shared |  |

## control-centre

| Method | Path | Gate | Roles | Services | Scope | Notes |
|---|---|---|---|---|---|---|
| GET | `/{lang}/policy-change` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/impact` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/review` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/review/{finding_id}` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/review/{finding_id}/evidence` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/review/{finding_id}/assess` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/review/{finding_id}/open` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/review/{finding_id}/decide` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/decision-log` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/inventory` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/drafts` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/drafts` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/drafts/{batch_id}` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/drafts/{batch_id}/items/{item_id}/edit` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/drafts/{batch_id}/items/{item_id}/{action}` | session | - | - | tenant | signed-in user; the services check the user's token again |
| POST | `/{lang}/drafts/{batch_id}/publish` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/sign-in` | public | - | - | public | sign-in page |
| POST | `/{lang}/sign-in/demo` | public | - | - | public | demo mode only (404 otherwise) |
| GET | `/auth/login` | public | - | - | public | OIDC (oidc mode only) |
| GET | `/auth/callback` | public | - | - | public | OIDC (oidc mode only) |
| POST | `/{lang}/sign-out` | public | - | - | public | ends the session |
| GET | `/internal/tenants` | require | - | assessment-engine, connector-hub, review-desk, rulebook | platform | hub services only |
| GET | `/health` | public | - | - | public | probe |
| GET | `/` | public | - | - | public | language choice |
| GET | `/{lang}/` | session | - | - | tenant | signed-in user; the services check the user's token again |
| GET | `/{lang}/settings` | session | AU, TA | - | tenant | each tenant's data settings; row-level security shows only the person's tenants |
| GET | `/{lang}/monitoring` | session | SO, RV, TA, AU, GO | - | tenant | systems of the caller's tenants; the engine checks each system again |
| POST | `/{lang}/monitoring/{system}/threshold` | session | TA | - | tenant | the engine checks the role in the system's tenant and logs the change |
| POST | `/{lang}/monitoring/{system}/upload` | session | SO | - | tenant | CSV results, forwarded to the engine (which checks the role) |
| POST | `/{lang}/monitoring/mlflow-sync` | session | GO | - | platform | connector-hub checks the role |
| POST | `/{lang}/settings/{tenant}/lead` | session | TA | - | tenant | review-desk checks the role and logs the lead |
| POST | `/{lang}/review/recheck/{item_id}` | session | RV | - | tenant | review-desk checks the reviewer |
| POST | `/{lang}/review/batch-accept` | session | RV | - | tenant | review-desk checks each finding |
| POST | `/{lang}/review/rollout/{plan_id}/confirm` | session | RV, TA | - | tenant | review-desk accepts only the tenant's governance lead |
| POST | `/{lang}/settings/{tenant}` | session | TA | - | tenant | a tenant-admin of that tenant only; recorded in its access log |
| POST | `/{lang}/review/{finding_id}/evidence/{document_id}/delete` | session | TA | - | tenant | the engine checks the tenant-admin role again; recorded in the access log |
| GET | `/{lang}/break-glass` | session | AU, PA, TA | - | tenant | the tenant's grants (tenant-admins, auditors); a platform-admin sees only their own requests |
| POST | `/{lang}/break-glass` | session | PA | - | platform | a platform-admin asks for read-only access to one tenant, with a reason |
| POST | `/{lang}/break-glass/{grant_id}/decide` | session | TA | - | tenant | a tenant-admin of the grant's tenant, never the requester |
| POST | `/{lang}/break-glass/{grant_id}/revoke` | session | PA, TA | - | tenant | a tenant-admin of the grant's tenant, or the requester |
| GET | `/{lang}/access-log` | session | AU, TA | - | tenant | the tenant's access-log records of control-centre, the engine and the rulebook; also a platform-admin with an active grant (read-only) |
| GET | `/{lang}/frameworks` | session | SO, RV, TA, AU, GO | - | shared | other frameworks and their crosswalks to the Canadian checks |

platform-admin holds no tenant role: it reaches no tenant data, except read-only
(auditor) in one tenant while a break-glass grant approved by that tenant's
tenant-admin is active (4 hours, PLACEHOLDER; `docs/identity.md`). Health and
readiness probes are public on every service.

## Documented cross-tenant reads (exceptions)

Every request's database session sees only the caller's tenants (row-level security,
`docs/identity.md`). These are the only places that read across tenants; the check
fails if any other function widens the scope.

| # | Service | Code | Reads | Returns | Why |
|---|---|---|---|---|---|
| 1 | review-desk | `review_desk/app.py:intake` | findings of every tenant (to create and de-duplicate them) | the created findings | Impact-report intake is platform-wide: a governance officer or the hub's own services post it. |
| 2 | review-desk | `review_desk/app.py:verify_legacy_log` | the closed legacy decision log (every tenant's records before per-tenant chains) | counts, sequence numbers and hashes only; no record content | The closed log is one chain across tenants; it can only be verified whole. |
| 3 | review-desk | `review_desk/forecast.py:measured_seconds` | review durations of every tenant's decisions | one platform-wide median (minutes per finding) | The review rate is a platform statistic; only the durations are read, not the records. |
| 4 | review-desk | `review_desk/app.py:forecast_report`<br>`review_desk/app.py:forecast_queue` | open findings of every tenant, for a governance officer only (others keep their own scope) | hours and counts per tenant; no findings | Governance officers plan review capacity across departments. |
| 5 | review-desk | `review_desk/cli.py:_log_command` | every tenant's decision chain and the closed legacy log | verification results and exports, to the operator's terminal | An operator's command run inside the deployment (no HTTP caller); without it the app role would see no rows and an empty log would verify. |
| 6 | all services with tenant data | `govhub_shared/accesslog.py:record` | the head (sequence number and hash) of one tenant's access-log chain | nothing; it appends a record about an action on that tenant | An admin action on a tenant outside the actor's scope (a platform-admin's break-glass request) must still be logged in that tenant's chain. |
| 7 | control-centre | `control_centre/cli.py:_seed` | the tenants list and every tenant's settings row | the IDs of the tenants it added, to the operator's terminal | An operator's command (no signed-in person): onboarding creates each new tenant's initial settings. |
| 8 | control-centre | `control_centre/cli.py:_housekeeping` | break-glass grants of every tenant (and, with retention, each tenant's settings) | the IDs of the grants it expired, to the job's log | The scheduled job acts on every tenant: it records each expiry in that tenant's access log. |
| 9 | assessment-engine | `assessment_engine/monitoring_api.py:get_breaches` | monitoring results of every tenant (governance officer, or the hub's monitoring job) | system IDs, check IDs and breached measure codes only; no values | Breaches become findings platform-wide, like impact-report intake; a reviewer sees their own tenants only. |
| 10 | connector-hub | `connector_hub/notify_api.py:deliver_due` | pending notification deliveries of every tenant | counts only (attempted, sent) | The housekeeping job retries every tenant's due deliveries; each attempt is logged in that tenant's rows. |
| 11 | rulebook | `rulebook/approval.py:preview` | the inventory of every tenant (systems, impact levels, profiles) | the would-be impact report: affected systems by impact level and their tasks | A governance officer publishes a version for every tenant, so the pre-publish preview counts every tenant's findings. |
| 12 | review-desk | `review_desk/workflow_api.py:run_escalations` | open findings of every tenant (due dates and states) | per tenant: how many were escalated, the oldest due date, the lead | The housekeeping job escalates every tenant's past-due findings; each escalation is logged in that tenant's chain. |
| 13 | review-desk | `review_desk/workflow_api.py:sample_rechecks` | the week's accept decisions of every tenant | how many findings each tenant had sampled | The weekly job samples every tenant; each sampled finding is a record in that tenant's chain. |
