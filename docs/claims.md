# Status of claims

Each claim of the solution proposal, paraphrased and referenced by a short ID
(the proposal is not in this repository), with its evidence and a strict status.
Generated from `docs/claims.toml` by `scripts/claims.py`; CI checks it is current
and that every evidence path exists.

- **Proven**: built and shown by a test or CI job, on synthetic data.
- **Pending real data**: built; showing it needs real data, a real ServiceNow
  instance or a real model (only synthetic or mock so far).
- **Pending external review**: built; showing it needs someone outside the project
  (security assessment, an OpenShift cluster, French reviewers, annotators).
- **Not built**: not in the code (verified by searching it).
- **Cut**: the project owner decided not to build it; to be removed from the proposal.

Kubernetes/OpenShift: tested on kind with restricted pod security and random UIDs;
not yet tested on a real OpenShift cluster.

| Status | Claims |
|---|---|
| Proven | 45 |
| Pending real data | 12 |
| Pending external review | 8 |
| Not built | 3 |
| Cut (to be removed from the proposal) | 2 |
| **Total** | **70** |

ID prefixes: ES executive summary, DEMO demo, SD solution design, INT integrations,
RT requirement traceability, TR trustworthiness, HW how it works.

| ID | Claim (paraphrased) | Status | Evidence | Note |
|---|---|---|---|---|
| ES-1 | Rules become versioned, machine-readable OSCAL checks | Proven | `services/rulebook/tests/test_api.py`<br>`data/catalogs/dadm-section6.en.json`<br>`shared/tests/test_oscal_schema.py` |  |
| ES-2 | An AI model drafts check changes from policy text; a governance officer approves them before they take effect | Proven | `services/rulebook/tests/test_drafts_approval.py`<br>`services/control-centre/e2e/test_drafts_demo.py` | Shown with recorded model replies on synthetic text; drafting accuracy with a real model: see TR-1. |
| ES-3 | A rule change triggers impact analysis: affected systems flagged, owners get ServiceNow tasks | Proven | `services/rulebook/tests/test_impact.py`<br>`scripts/demo-review.sh` |  |
| ES-4 | Every finding has one of five verdicts, a confidence score, the exact clause and the evidence used | Proven | `services/assessment-engine/tests`<br>`services/review-desk/tests/test_decisions.py` |  |
| ES-5 | Sovereign: runs on government infrastructure or a Canadian cloud, self-hosted model by default, data under government control | Pending external review | `docs/deployment.md`<br>`deploy/tests/test_network_policy.py`<br>`.github/workflows/ci.yml` | Plain containers, no cloud-specific service; tested on kind only. Hosting location is the deployer's. |
| ES-6 | Loaded with the five Canadian frameworks the challenge names | Not built | `data/golden/dadm-section6.csv` | Only Directive on Automated Decision-Making section 6 (draft golden set). The other four frameworks and the rest of the Directive are not loaded. |
| ES-7 | Ships with published accuracy measurements in English and French | Pending real data | `services/assessment-engine/tests`<br>`data/accuracy/synthetic-demo`<br>`Makefile` | The harness reports EN and FR separately; only synthetic cases with recorded replies so far (make real-run for a real model). |
| DEMO-1 | Load a redacted Directive update | Proven | `data/demo/sources`<br>`docs/evaluator-walkthrough.md` | With a synthetic directive standing in for the redacted Directive (official text is never shipped). |
| DEMO-2 | Clause changes side by side, every change in obligation words flagged | Proven | `services/control-centre/e2e/test_demo.py`<br>`services/rulebook/tests` |  |
| DEMO-3 | Affected systems ranked by impact level | Proven | `services/rulebook/tests/test_impact.py` |  |
| DEMO-4 | ServiceNow tasks generated for each owner | Pending real data | `services/connector-hub/tests`<br>`scripts/demo-review.sh` | Against the mock ServiceNow only; no real instance tested. |
| DEMO-5 | Reviewer-hours forecast, and a staged rollout plan when it exceeds capacity | Proven | `services/review-desk/tests/test_workflow.py`<br>`services/control-centre/tests/test_workflow_screens.py`<br>`services/review-desk/src/review_desk/workflow.py` | Over capacity, code proposes waves (highest impact first, later due dates); the group's governance lead confirms; logged. The extension (2 weeks per wave) is a PLACEHOLDER. |
| DEMO-6 | Incomplete inventory: missing fields become Can't tell findings and data-gap tasks, not errors | Proven | `services/connector-hub/tests`<br>`services/control-centre/tests/test_log_and_inventory.py`<br>`data/rules/dadm-section6.rules.toml` | One inventory with complete and incomplete records rather than two runs. |
| SD-1 | Five services on Kubernetes, compatible with OpenShift | Pending external review | `deploy/helm/govhub`<br>`deploy/scripts/kind-e2e.sh`<br>`deploy/tests/test_chart.py` | Tested on kind with restricted pod security and random UIDs; not yet tested on a real OpenShift cluster. |
| SD-2 | Open-source stack with S3-compatible evidence storage | Cut (to be removed from the proposal) | `services/assessment-engine/src/assessment_engine/storage.py` | Cut by the project owner (Milestone 9 plan): evidence stays on an encrypted file volume (AES-256-GCM); remove the S3 claim from the proposal. |
| SD-3 | A message queue between services | Cut (to be removed from the proposal) | `services/review-desk/src/review_desk/tasks.py` | Cut by the project owner (Milestone 9 plan): services call each other over HTTP; remove the message-queue claim from the proposal. |
| SD-4 | A model gateway; inference inside the deployment by default; a Canadian-region cloud model only if an administrator enables it | Proven | `shared/src/govhub_shared/model_gateway.py`<br>`shared/tests/test_model_gateway.py`<br>`deploy/tests/test_network_policy.py` | Any other model host is an allow-list setting of the deployment (MODEL_GATEWAY_ALLOWED_HOSTS and the network policy). |
| SD-5 | No policy text, evidence or findings are sent to an external AI service | Proven | `deploy/tests/test_network_policy.py`<br>`deploy/scripts/kind-e2e.sh`<br>`CLAUDE.md` |  |
| SD-6 | Connectors pull system details, evidence and metrics into one standard AI-system record and push tasks back; configured, not coded | Pending real data | `services/connector-hub/tests`<br>`data/config` | ServiceNow inventory and tasks only (mock); evidence and metrics connectors are not built (see INT-2). |
| SD-7 | Departments tailor rules through their own profiles, never by editing the master | Proven | `services/rulebook/tests/test_access.py`<br>`services/rulebook/tests/test_tenant_isolation.py` |  |
| SD-8 | Data, model and output measures tracked against thresholds each team sets | Proven | `services/assessment-engine/tests/test_monitoring.py`<br>`data/config/monitoring.toml`<br>`services/assessment-engine/src/assessment_engine/monitoring.py` | Eight measures in five kinds; thresholds per group and per system, versioned and access-logged; default values are PLACEHOLDER. |
| SD-9 | Evidence, approvals and fixes linked and tagged with who submitted them and whether authorized | Proven | `services/assessment-engine/tests/test_access.py`<br>`services/review-desk/tests/test_access.py` |  |
| SD-10 | OIDC sign-in compatible with Microsoft Entra ID | Pending external review | `services/control-centre/e2e_oidc/test_keycloak_signin.py`<br>`docs/identity.md` | Tested end to end with Keycloak in CI; Entra ID documented, not tested. |
| SD-11 | A bilingual dashboard | Pending external review | `services/control-centre/tests/test_french_pages.py`<br>`docs/fr-ui-strings.md` | Every screen in EN and FR; French strings written by Claude Code, unverified. |
| INT-1 | ServiceNow connector: inventory, remediation tasks and approvals on standard ITSM and CMDB tables | Pending real data | `services/connector-hub/tests`<br>`docs/servicenow-setup.md` | Mock instance only; tasks use a custom u_govhub_task table extending task. |
| INT-2 | MLflow connector: model versions, performance and fairness metrics, output samples | Pending real data | `services/connector-hub/tests/test_mlflow.py`<br>`services/connector-hub/src/connector_hub/mlflow_connector/client.py`<br>`data/config/mlflow-mapping.toml` | Model versions, run metrics and artifact metadata from MLflow's REST API, tested against a mock MLflow only. Output samples are never downloaded (metadata only; uploaded samples would be evidence). |
| INT-3 | Open API documented in OpenAPI | Proven | `services/rulebook/src/rulebook/app.py`<br>`docs/access-matrix.md` | The four API services publish OpenAPI; the control-centre UI does not. |
| INT-4 | Webhooks: any system pushes records in or receives alerts | Proven | `services/connector-hub/tests/test_notifications.py`<br>`docs/notifications.md`<br>`services/assessment-engine/tests/test_monitoring.py` | Outgoing: HMAC-signed webhooks for every hub event. Pushing records in: the documented APIs and the measurement upload (no generic inbound webhook). |
| INT-5 | OSCAL import and export | Proven | `services/rulebook/tests/test_api.py`<br>`services/review-desk/tests/test_poam_and_tasks.py`<br>`services/assessment-engine/tests` | Catalogs in and out; assessment results and POA&M out. |
| INT-6 | A department without ServiceNow keeps email or Teams notifications | Pending real data | `services/connector-hub/tests/test_notifications.py`<br>`scripts/demo-monitoring.sh`<br>`docs/notifications.md` | Email through an SMTP relay and Teams Workflows webhooks, both languages, tested against mock receivers only. |
| INT-7 | Remediation goes to ServiceNow as a task, never an incident; field mappings in configuration | Proven | `services/connector-hub/tests`<br>`data/config` |  |
| RT-01 | Keep systems aligned with Canadian rules; flag affected systems and reassessment | Proven | `services/rulebook/tests/test_impact.py` |  |
| RT-02 | Interoperate with enterprise systems and AI/ML platforms with minimal customization | Pending real data | `services/connector-hub/tests` | ServiceNow (mock) only; no AI/ML platform connector (INT-2). |
| RT-03 | Exchange governance information through standards-based APIs | Proven | `services/rulebook/tests/test_api.py`<br>`shared/tests/test_oscal_schema.py` |  |
| RT-04 | Collect, aggregate and maintain information across systems | Pending real data | `services/rulebook/tests`<br>`services/connector-hub/tests` | One AI-system record from ServiceNow (mock); no other source. |
| RT-05 | Open standards and documented interfaces (OSCAL, OpenAPI, OIDC) | Proven | `shared/tests/test_oscal_schema.py`<br>`services/control-centre/e2e_oidc/test_keycloak_signin.py` |  |
| RT-06 | Restrict, monitor and control admin, support and data access; vendor access off by default; access logs | Proven | `services/control-centre/tests/test_breakglass.py`<br>`services/assessment-engine/tests/test_access_log.py`<br>`docs/access-matrix.md` |  |
| RT-07 | Residency, retention, access and deletion managed without the vendor | Proven | `services/control-centre/tests/test_tenant_data.py`<br>`services/assessment-engine/tests/test_retention.py` | Residency is a declared label per department (PLACEHOLDER labels), not enforced by the hub; where data lives is the deployment's. |
| RT-08 | Assess and reassess; turn requirements into checks; find non-conformities | Pending real data | `services/assessment-engine/tests`<br>`data/accuracy/synthetic-demo` | Works on synthetic evidence with recorded model replies; accuracy on real evidence not yet measured. |
| RT-09 | Add, change, version, replace and retire rules; assign them by use or risk | Proven | `services/rulebook/tests/test_api.py`<br>`data/profiles` |  |
| RT-10 | The five Canadian frameworks | Not built | `data/golden/dadm-section6.csv` | Same as ES-6: Directive section 6 only. |
| RT-11 | Extensible to NIST, ISO and the EU AI Act, with a NIST AI RMF demo | Proven | `services/rulebook/tests/test_second_framework.py`<br>`services/control-centre/tests/test_frameworks_screen.py`<br>`data/frameworks/crosswalks/nist-ai-rmf-to-dadm.json` | A second framework loads and links without code changes: an ILLUSTRATIVE, UNVERIFIED NIST AI RMF subset (8 subcategory IDs, paraphrased titles, no NIST wording) is imported from a golden-set CSV, stored like any catalog, and linked to DADM checks by an OSCAL 1.1.3 crosswalk (7 mappings, all proposed and unverified), shown on screen 11. ISO and EU AI Act catalogs are not supplied; OSCAL 1.2's mapping model is for later. |
| RT-12 | Findings give the requirement, evidence, result and confidence | Proven | `services/assessment-engine/tests`<br>`services/assessment-engine/src/assessment_engine/oscal_ar.py` |  |
| RT-13 | Link and keep assurance artifacts; record who provided each | Proven | `services/assessment-engine/tests/test_access.py` |  |
| RT-14 | Met / Partially met / Not met / Not applicable / Unable to determine | Proven | `services/review-desk/tests/test_decisions.py` |  |
| RT-15 | Reviewers validate, reject, change or annotate; decisions logged | Proven | `services/review-desk/tests/test_decisions.py`<br>`services/review-desk/tests/test_checkpoints.py` |  |
| RT-16 | Risks from data, models and outputs feed into assessments | Proven | `services/assessment-engine/tests/test_monitoring.py`<br>`services/rulebook/tests/test_monitoring_report.py`<br>`services/control-centre/tests/test_monitoring_sweep.py`<br>`scripts/demo-monitoring.sh` | A breach becomes a finding through the normal impact-report path (tasks, queue, POA&M), judged by plain code. The DADM measure mappings are proposed and unverified. |
| RT-17 | Data risks and quality with baselines and thresholds | Proven | `services/assessment-engine/tests/test_monitoring.py`<br>`data/config/monitoring.toml` | Training and input completeness and input drift, with baselines and thresholds; teams supply the numbers (the hub does not compute them from raw data). |
| RT-18 | Monitor outputs for accuracy, quality, fairness, consistency and safety | Proven | `services/assessment-engine/tests/test_monitoring.py`<br>`scripts/demo-monitoring.sh` | Accuracy, fairness gap, consistency and harmful-output rate per system against thresholds, on synthetic results; teams supply the numbers. |
| RT-19 | On-premises, private cloud or Canadian cloud | Pending external review | `deploy/helm/govhub`<br>`docs/deployment.md` | Same build everywhere; tested on kind only (SD-1). |
| RT-20 | Bilingual interface, documents, reports and workflows | Pending external review | `services/control-centre/tests/test_french_pages.py`<br>`docs/evaluator-walkthrough.md` | UI, impact reports and walkthrough in both languages; French unverified; most technical docs English only. |
| RT-21 | Multiple departments with independent governance | Proven | `services/review-desk/tests/test_tenant_isolation.py`<br>`services/control-centre/tests/test_tenant_data.py` | Three fictional departments; row-level security on every tenant table. |
| RT-22 | Reports, alerts, collaboration and ticketing (ServiceNow tasks, email, webhooks) | Pending real data | `services/connector-hub/tests/test_notifications.py`<br>`services/connector-hub/tests/test_task_sync.py`<br>`docs/notifications.md` | ServiceNow tasks, webhooks, email and Teams are built; tested against mocks only (no real ServiceNow, relay or Teams). |
| TR-1 | A hand-mapped golden set is a permanent test suite, re-run on every model, prompt or policy change; three accuracy numbers published each sprint | Pending external review | `data/golden/dadm-section6.csv`<br>`.github/workflows/ci.yml`<br>`Makefile` | Release gates run in CI on recordings; the golden set is a draft until annotators confirm it. |
| TR-2 | A weekly blind human re-check of a sample of approved findings | Proven | `services/review-desk/tests/test_recheck.py`<br>`services/assessment-engine/tests/test_recheck_scores.py`<br>`services/review-desk/src/review_desk/recheck.py` | A reproducible sample (5%, at least 1: PLACEHOLDER) of each group's accepted findings per week goes to a second reviewer who does not see the first decision; agreement is a separate human-vs-human score; disagreements are flagged, never auto-corrected. |
| TR-3 | Plain code, not AI, extracts obligation words; disagreeing drafts flagged; check IDs frozen | Proven | `services/rulebook/src/rulebook/obligations.py`<br>`services/rulebook/tests` |  |
| TR-4 | Low-confidence findings default to Can't tell, each with a named owner and a due date | Proven | `services/assessment-engine/tests`<br>`services/rulebook/tests/test_impact.py` | Due dates are PLACEHOLDERS. |
| TR-5 | A bilingual terminology list built from the official French texts | Not built | `data/golden` | No terminology list; French catalog fields come only from the golden set's French columns. |
| TR-6 | French accuracy reported separately; French findings below the threshold go to human review | Proven | `services/assessment-engine/tests`<br>`data/accuracy/synthetic-demo` | Every finding goes to human review anyway. |
| TR-7 | Queue ranked by impact, severity and uncertainty; reviewer-hours forecast; nothing closes without a human | Proven | `services/review-desk/tests/test_queue.py`<br>`services/review-desk/tests/test_forecast.py` |  |
| TR-8 | Batch-approve high-confidence, low-impact Met findings, one audit record per item | Proven | `services/review-desk/tests/test_batch_accept.py`<br>`services/control-centre/tests/test_workflow_screens.py` | Met, confidence at least 0.90 and impact level I or II (PLACEHOLDER values); conflict of interest checked per finding; one log record per finding with the batch ID; batch decisions never feed the measured review rate. |
| TR-9 | Model metrics and output samples (MLflow and an upload endpoint) checked against team-set thresholds | Pending real data | `services/connector-hub/tests/test_mlflow.py`<br>`services/assessment-engine/tests/test_monitoring.py` | Upload (JSON or CSV) and MLflow both record results judged against group thresholds; MLflow tested against a mock only. |
| TR-10 | Tenant ID on every record with row-level security; separate profiles, queues and reports; master rulebook read-only | Proven | `services/rulebook/tests/test_tenant_isolation.py`<br>`services/review-desk/tests/test_tenant_isolation.py`<br>`services/assessment-engine/tests/test_tenant_isolation.py` |  |
| TR-11 | The golden set runs on two or three model sizes; speed, accuracy and hardware published for each | Pending real data | `docs/model-setup.md`<br>`Makefile` | make real-run produces the report for one model at a time. |
| TR-12 | Security design mapped to ITSG-33 for Protected B (encryption, customer-managed keys, no outbound calls, full access logging) | Pending external review | `docs/itsg-33-draft.md`<br>`deploy/tests/test_network_policy.py` | A first draft, every row needing security review; encryption in transit and key custody are the platform's. |
| TR-13 | Before a new rule version is published, the hub shows the findings it will create and the reviewer hours they need | Proven | `services/rulebook/tests/test_drafts_approval.py`<br>`services/control-centre/tests/test_drafts_screen.py`<br>`services/rulebook/src/rulebook/approval.py` | The drafts screen shows the would-be findings by impact level and the reviewer hours against each group's capacity; publishing needs the ID of a current preview. |
| TR-14 | Review rate measured from the department's own timed reviews | Proven | `services/review-desk/tests/test_forecast.py` |  |
| TR-15 | Over capacity, rollout is staged; past-due findings escalate to the department's AI governance lead | Proven | `services/review-desk/tests/test_workflow.py`<br>`data/config/workflow.toml` | Staged rollout as in DEMO-5; past-due findings are escalated once to the governance lead (logged, notified, ServiceNow work note). Values are PLACEHOLDERS. |
| TR-16 | Missing inventory fields never block: Can't tell plus a data-gap task; non-standard ServiceNow fields mapped in configuration | Proven | `services/connector-hub/tests`<br>`data/config` |  |
| HW-1 | When a fix is submitted, the hub re-checks automatically and proposes closure; a person confirms | Proven | `services/review-desk/tests/test_closure.py`<br>`services/assessment-engine/tests/test_recheck_fixes.py`<br>`services/control-centre/tests/test_workflow_screens.py` | Uploading remediation evidence re-checks the finding at once; met with confidence at least 0.80 (PLACEHOLDER) proposes closure; a person confirms (the POA&M risk closes) or rejects it. Nothing closes automatically. |

## Not built (for decision)

- **ES-6** Loaded with the five Canadian frameworks the challenge names. Only Directive on Automated Decision-Making section 6 (draft golden set). The other four frameworks and the rest of the Directive are not loaded.
- **RT-10** The five Canadian frameworks. Same as ES-6: Directive section 6 only.
- **TR-5** A bilingual terminology list built from the official French texts. No terminology list; French catalog fields come only from the golden set's French columns.

## Cut (to be removed from the proposal)

- **SD-2** Open-source stack with S3-compatible evidence storage. Cut by the project owner (Milestone 9 plan): evidence stays on an encrypted file volume (AES-256-GCM); remove the S3 claim from the proposal.
- **SD-3** A message queue between services. Cut by the project owner (Milestone 9 plan): services call each other over HTTP; remove the message-queue claim from the proposal.
