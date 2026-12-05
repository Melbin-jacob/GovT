# CLAUDE.md — Canadian AI Governance Hub

Conventions for anyone (human or AI) working in this repo. Read before changing code.
Design decisions and their reasons are logged in `docs/decisions.md`.

## What this is
A prototype for the SSC AI governance challenge. It turns governance rules into versioned
OSCAL checks, detects rule changes, flags affected AI systems, assesses them with five
verdicts plus a confidence score, and logs every human decision in a hash-chained record.
**An AI model only drafts; a human always decides.**

## Stack (fixed)
- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, PostgreSQL 16.
- uv workspace (`uv.lock` is committed; use `uv sync --all-packages --frozen`).
- ruff (lint + format), mypy **strict** for `shared` and `rulebook`, pytest.
- Docker Compose for local dev only. Everything must run as plain containers on
  Kubernetes/OpenShift: no cloud-specific services, non-root images that work under an
  arbitrary UID. **Only connector-hub (to hosts listed in its configuration) and
  control-centre (only to the configured sign-in provider, `OIDC_ALLOWED_HOSTS`) may make
  outbound calls; nothing else ever calls out.** (Calls between hub services inside the
  deployment are internal.) The model server is also internal to the deployment: the
  assessment engine reaches it only through `govhub_shared.model_gateway`, and only hosts
  listed in `MODEL_GATEWAY_ALLOWED_HOSTS` (approved).

## Layout
- `services/<name>/` — one folder per service: connector-hub, rulebook, assessment-engine,
  review-desk, control-centre. Implemented: rulebook (M1–2), connector-hub and review-desk (M3),
  control-centre UI (M4; sign-in M7), rulebook drafts (M6), monitoring, workflow,
  notifications and a second framework (M9), the five Canadian frameworks (M10).
- `shared/` — `govhub_shared`: constants, OSCAL helpers, model-gateway interface.
- `data/golden/` — hand-mapped golden set CSVs (five Canadian frameworks: dadm-section6, psd,
  aia, gc-ai-strategy, gc-ai-principles; `crosswalk-canada.csv` links them). `data/catalogs/` —
  generated catalogs.
  `data/profiles/` — OSCAL profiles.
- `schemas/` — vendored NIST OSCAL JSON schemas (see `schemas/oscal-1.1.3/SOURCE.md`).
- `data/sources/` — source registry and metadata-only JSON; `raw/` (official text) is gitignored.
- `data/inventory/` — fictional inventory; `data/config/` — PLACEHOLDER due dates.
- `data/demo/` — synthetic demo data (Directive on Example Widgets). Keep it obviously fictional.
- `data/frameworks/` — other frameworks (illustrative, unverified NIST AI RMF subset: IDs and
  paraphrased titles only, never NIST wording from memory) and OSCAL crosswalks
  (`scripts/crosswalk.py`; every mapping proposed, unverified until confirmed).
- `deploy/` — Helm charts (`govhub`, demo-only `govhub-postgres`), scripts for demo Secrets,
  key rotation and the kind test; chart tests in `deploy/tests`.
- `docs/` — design notes and the decision log; `docs/claims.md` (from `claims.toml`).

## OSCAL rules
- **OSCAL version is pinned to 1.1.3** (`govhub_shared.OSCAL_VERSION`). Use
  compliance-trestle **3.12.4** exactly; trestle 4.x/5.x target OSCAL 1.2.1.
- Every OSCAL artifact we write is validated against the vendored NIST 1.1.3 JSON schema.
  A validation error is a failure, never a warning.
- Custom props always carry `ns: "https://egcsgroup.com/ns/oscal"` (`govhub_shared.OSCAL_NS`).
- **Trestle boundary:** trestle's models use the `pydantic.v1` compatibility layer. They are
  used only inside `shared/src/govhub_shared/oscal/`. That package converts to plain dicts or
  our own Pydantic v2 models before returning. No `trestle` or `pydantic.v1` import anywhere
  else.
- Document UUIDs: control/part identity is deterministic; the catalog's top-level `uuid` is
  derived from a hash of its content, so identical content gives an identical uuid and any
  change gives a new one.
- Group IDs are `dadm-6.1` … `dadm-6.5` (OSCAL tokens may contain dots but not start with a digit).

## Policy content rules
- **Never invent policy text.** The golden-set CSV is the only source of check wording.
  Do not paraphrase, translate or "fix" it in code. If text is missing, omit the field.
  AI-drafted wording enters only after a person approves it (Milestone 6), with provenance
  (`Drafted by`, `Approved by`, `Approval record` columns); approval never makes a control
  `reviewed`. The exported CSV change keeps the golden set as the record.
- Optional columns: `Obligation` (codes: must, must-not, should, should-not, may, may-not,
  restriction; proposed by `rulebook propose-obligations` only from linked clauses, never
  guessed), `Status` (active/withdrawn), `Group` (groups-file key; new sections of a
  renumbered directive get neutral group IDs `<prefix>-G<nn>`).
- **English and French are separate catalogs with identical control IDs.** The parity check
  fails if a control exists in one language and not the other.
- French guidance, assessment objective and reviewed statement come only from the optional
  CSV columns `S'applique lorsque`, `Preuves attendues`, `Libellé final convenu`. If absent,
  the FR fields are omitted (never filled with English).
- Review status: a control is `reviewed` only when that language's agreed-wording column is
  filled (EN: `Agreed final wording`; FR: `Libellé final convenu`); otherwise `draft`.
- **Control IDs are frozen once published.** Never regenerate or renumber them. Reusing an
  ID for a different clause label must raise a warning.
- **Removing a control is an explicit retire**: a new minor version in which the control
  stays, with prop `status = withdrawn`. Never a silent delete. Stored versions are immutable.
- Clause labels are stored as-is (e.g. `6.3.9 or 6.3.10`); do not normalize them.
- Controlled-vocabulary props (`check-type`, `numbering-status`, `review-status`) hold
  language-neutral codes in both catalogs; unknown CSV values fail the import.
- Generated files never depend on the clock: `last-modified` comes from `SOURCE_DATE` in the
  golden set's `.settings.toml`. Any commit that changes the golden-set CSV or groups file
  must advance `SOURCE_DATE` (CI: `rulebook check-source-date`).

## Official policy text (source documents)
- Official text is supplied by the deploying organization; EGCS does not distribute it.
  It lives only in `data/sources/raw/` (gitignored, excluded from Docker builds) and in a
  deployment's database. Commit only `*.meta.json` (numbers and hashes), never text.
- CI and tests use the synthetic "Directive on Example Widgets" under `data/demo/`. Tests
  on real text must skip with a clear message when the raw files are absent.
- Matching normalizes typography (`rulebook/sources/normalize.py`); stored text never is.

## Rulebook service rules
- A catalog version is (name, semantic version, language). Stored versions are immutable:
  the API returns 409 for changed content and a DB trigger refuses UPDATE/DELETE. Schema
  changes go through a new Alembic migration in `services/rulebook/src/rulebook/migrations`;
  always run them via `rulebook.migrate` (it holds an advisory lock for multi-replica safety).
- New versions must be newer than the latest; a control may not disappear (422) — retire it;
  an ID reused with a different clause label returns a warning.
- Obligation words are detected by plain code (`rulebook/obligations.py`), never by a model.
- Profile resolution is local only (`govhub_shared.oscal.profile`); unsupported profile
  features must fail loudly. Withdrawn controls are never resolved into a baseline.
- Tests that need PostgreSQL use `RULEBOOK_TEST_DATABASE_URL` (default: Compose DB on
  localhost); `make test` starts the Compose database if the variable is unset.
- Text written by an assistant that is not from the CSV (titles, remarks, example profile)
  is listed in `docs/decisions.md` as unverified.

## Impact reports
- Reports never read the clock (`as_of` is an input); `report_id` is a content hash.
- Renumbering or typography alone never triggers re-review; substance changes do.
- The report ID is language-neutral (inputs, coded reasons, systems; never the language or
  wording). Generated text is never written inline: it is a code with parameters rendered
  from `rulebook/locales/explanations.{en,fr}.toml` into both languages.
- Tasks are returned as ServiceNow-shaped `sc_task` JSON, never incidents, and are not sent
  until connector-hub exists. Due-date values are PLACEHOLDERS until the organization sets them.

## Connectors and review desk
- ServiceNow credentials come from environment variables or a gitignored `.env.servicenow`;
  never commit them. CI and tests use the mock ServiceNow only.
- Hub tasks go to the custom table `u_govhub_task` (extends `task`), never `incident`.
- Identity (Milestone 7, `docs/identity.md`): users sign in at control-centre (OIDC);
  services accept only internal tokens (ES256, key ID, one audience, 5 minutes) verified
  against a local trust file, and call each other with their own service keys. Roles are
  per tenant; governance-officer and platform-admin are platform-wide. No placeholder
  identity headers remain. A reviewer never decides a finding of a system whose evidence
  or facts they supplied (conflict of interest, enforced by review-desk).
- Tenant data is isolated in the database too: services run as `govhub_app` (owns
  nothing, no BYPASSRLS), migrations as the owner. Every table with tenant data gets a
  `tenant` column and the RLS policy (`govhub_shared.tenancy.policy_sql`) in its migration
  (a test fails otherwise); routes take their session from the binding dependency, never
  `get_session` directly. A cross-tenant read is `tenancy.widened(...)`, named in code
  and in `docs/identity.md`.
- Every evidence read and every admin action is recorded in the tenant's access log
  (`govhub_shared.accesslog.record`, IDs and codes only, never evidence text or queries),
  in the same transaction and before the response: no record, no access.
- Retention (`control-centre housekeeping`) deletes evidence only, never a log or a
  decision record; each deletion is an access-log record. Evidence files are stored per
  tenant (`tenants/<tenant>/`).
- Decision logs are append-only and hash-chained, one chain per tenant
  (`tenant_decision_log`); never update or delete their rows. The single pre-M7 log
  (`decision_log`) is closed and kept, verified against its recorded closing head. Each
  chain's head is checkpointed outside the database (ServiceNow work note + checkpoint file on
  a separate volume); a checkpoint failure is reported, never blocks a decision.

## Assessment engine
- Rule-based checks: plain code in `data/rules/*.rules.toml` (unverified drafts until the
  annotators confirm them); a missing fact gives unable-to-determine, never a guess.
- Judgment checks: evidence goes to the model only as delimited data; a verdict must quote
  the cited passage word for word (clause-diff normalization); below the confidence
  threshold, unparseable, or met with flagged (instruction-like) text in context gives
  unable-to-determine. The model never closes a finding.
- Evidence is never committed, never logged; real labelled cases stay in
  `data/accuracy/private/` (gitignored). Recordings are committed for synthetic cases only.
- Accuracy: human-labelled and synthetic scores are never mixed; every report says
  DRAFT GOLDEN SET until confirmed; `make accuracy` (release gate) must pass.
- Drafting (M6): the rulebook plans with plain code; the model drafts each language from
  that language's text only (never translated); instruction-like clause text is never sent.
  Only a governance officer approves, never the person who last edited the draft
  (two-person rule, enforced by the rulebook), and only after opening both languages'
  drafts in their approval session since the draft last changed (server-recorded views;
  the checkbox is only the explicit confirmation). The approval log is append-only and
  hash-chained like the decision log. New control IDs are `<prefix>-C<nnn>`, never reused.
  The drafting harness's synthetic batch is the planner's output (regenerate with
  `UPDATE_DRAFTING_BATCH=1`); recordings via `scripts/make_synthetic_recordings.py`.

## Web UI (control-centre)
- Server-rendered (FastAPI + Jinja2), plain forms; nothing loaded from another origin (CSP).
- Every UI string in both `locales/en.toml` and `locales/fr.toml`; French strings written by
  an assistant are unverified and listed in `docs/fr-ui-strings.md` (regenerate with
  `uv run python scripts/fr_strings.py`; CI checks it). Policy wording comes
  from the catalogs, never from the UI strings.
- French pages never show English generated text (test scans every French page).
- Never use Government of Canada logos, wordmark, flag symbols or "Canada.ca" text. Keep the
  demo banner, the bilingual footer and the synthetic/fictional notes.
- Sign-in: `AUTH_MODE=oidc` in any real deployment. `AUTH_MODE=demo` (fictional users,
  labelled banner) refuses to start unless bound internally and every tenant is synthetic.
- `make demo-ui` (Playwright + axe) must pass with zero axe violations; so must
  `make demo-drafts` (run last: it publishes a catalog version).
- Drafts screen: each page shows its own language's drafts only; the acting person is the
  signed-in user (in demo mode, the "Acting as" fictional user in the header).

## AI usage
- All model access goes through `govhub_shared.model_gateway` (`OpenAIGateway` to a
  self-hosted OpenAI-compatible server; `RecordedGateway` replays recorded replies).
  **CI and tests never run a real model**: they use recordings made on synthetic evidence.
- Never log prompts, evidence passages or model replies (evidence may be personal or
  Protected information). Log task, model, token counts and timings only.
- The model drafts verdicts; it never closes a finding. A human decides.

## Deployment (Milestone 8)
- Charts create no Secrets; every pod meets `restricted` pod security with no fixed UID
  (tests render the charts and check it). Images from a registry are pinned by digest; our
  own images are built locally and in CI, never published.
- A new call between services means a new entry in the NetworkPolicy call map and in
  `deploy/tests/test_network_policy.py`; egress is denied by default.
- `docs/claims.md` is generated (`scripts/claims.py`); statuses are strict, and a claim is
  `proven` only when a test or CI job shows it.

## Working rules
- Small commits with clear messages. Never put model identifiers in commits or code.
- Before saying something is done, run `make lint typecheck test` and report the results.
- Leave `TODO(<service>)` markers and interface stubs for out-of-scope work rather than
  half-implementing it (connectors, UI, auth, assessments).
- pytest runs with `filterwarnings = error`; filter a specific warning only with a comment
  explaining why.

## Monitoring, workflow and notifications (Milestone 9)
- Monitoring checks are plain code: a breach gives not-met, a missing or stale result
  unable-to-determine. Thresholds are versioned per tenant/system; results are append-only
  and keep the threshold in force. Mappings to DADM checks stay "proposed, unverified"
  until annotators confirm them. MLflow: metadata only, pulled by connector-hub.
- connector-hub has its own database (notifications, deliveries, access log; tenant RLS).
  Only connector-hub sends notifications, to allowed hosts and email domains. Notification
  parameters are IDs, codes and numbers only (never evidence or free text); text comes
  from bilingual locale files. Webhooks are HMAC-signed; secrets only from the environment.
- Workflow values (`data/config/workflow.toml`) are PLACEHOLDERS. Plain code proposes
  (rollout waves, closure after a fix); a person confirms. Due dates move only when the
  tenant's governance lead confirms a plan. Batch accept writes one log record per finding
  and checks conflict of interest per finding. Blind re-check agreement is human-vs-human
  and never mixed with model or synthetic scores. Nothing closes automatically.
- Publishing a catalog version needs a pre-publish preview (its ID is in the approval log).
- No service code names a specific framework; a new framework is data (CSV + crosswalk).

## The five Canadian frameworks (Milestone 10)
- Every framework is a golden set imported by the same importer; no service code names a
  framework. Clause labels without an N.N section use `GROUP_FROM_ID` in the settings file.
  Never write a source address or version that is not on record (`href` is optional).
- "Applies when" becomes a rule only through `govhub_shared.applicability` (fixed phrasings
  at the start of the English cell); everything else stays guidance for people. A missing
  fact gives unable-to-determine.
- Links between frameworks live in `data/golden/crosswalk-canada.csv` (regenerate with
  `scripts/crosswalk.py`); every link is proposed and unverified until annotators confirm
  it. A roll-up check's status is derived by plain code from its linked checks, never by a
  model; related checks share facts and evidence, never verdicts.
- Accuracy is reported and gated per framework; synthetic Canadian cases are NOT labels.
- Pushes go through `.githooks/pre-push` (`make check`); see `CONTRIBUTING.md`.

## Handoff (Milestone 11)
- `make check` includes `make terminology`: an Official term (or a translator-decided one)
  translated differently fails; Likely/Verify variants are listed as warnings. Never edit
  the terminology list's French or a translator's decision yourself.
- ServiceNow setup: `integrations/servicenow/govhub-update-set.xml` is generated
  (`scripts/servicenow_update_set.py`; v2, built from a real-PDI test, not yet imported
  cleanly on a fresh instance); keep it in step with `data/config/servicenow-mapping.toml`
  and `docs/servicenow-setup.md`. Every record carries sys_scope = global; every field the
  hub writes on u_govhub_task needs its own ACL for u_govhub_task_writer (never itil or
  task_editor), or ServiceNow silently drops it. `make servicenow-check` must read back
  every write and fail on a dropped field.
- Annotators' sheets (`*.xlsx`) are never committed; agreed wording reaches the CSVs only
  through `scripts/annotation_roundtrip.py` (IDs unchanged, SOURCE_DATE advanced).
- `docs/handoff/` is generated (`scripts/handoff.py`, checked in CI) except `real-run/`.

## Live ServiceNow demo (Milestone 12)
- `connector_hub.demo_servicenow` touches only DEMO records: systems `DEMO-SYS-*` (DEMO
  query and a second check), tasks `DEMO-*` (checked for every task before the first
  write), every write read back, nothing ever deleted, `DRY_RUN=1` writes nothing. Keep
  these guards when changing it, with tests against the mock. It refuses to run unless the
  instance holds what the import files set (lifecycle codes and labels, data gaps) and the
  report excludes exactly the retired DEMO system.
- Choice fields (install_status, u_aia_impact_level) are read by their stored code, never
  only by label; the mock ServiceNow stores codes and shows labels from its per-table
  `choices`. Lifecycle codes are per inventory table (`[inventory.lifecycle_profiles.*]`):
  cmdb_ci_business_app overrides the generic cmdb_ci list; a test keeps each profile's
  labels equal to that table's list in the mock.
- DEMO records reach an instance only as import files an admin loads
  (`integrations/servicenow/demo/`, checked in CI); never prompt for or store an admin
  password. The demo's fictional presenter (`demo-presenter-01`) is the reviewer of the
  DEMO groups. Both are `demo_only`: the DEMO groups are registered tenants in demo mode
  only, never in a realm, Helm default/production values or the role map
  (`deploy/tests/test_demo_only.py`); outside demo mode control-centre refuses them.

## Demo video (Milestone 13)
- `make demo-video` (scripts/demo_video) builds the EN/FR video from
  `data/demo-video/script.{en,fr}.toml` after `make demo-all`; never in CI (the smoke test
  runs only via `make demo-video-smoke`). Outputs, presenter inputs and voices are gitignored.
- The English narration is the project owner's wording; the French script is a draft by an
  assistant, unverified, and must keep the terminology list's French (`make terminology`).
- Voices: Piper 1.9.0 as an external program only (never in uv.lock); voice models pinned by
  SHA-256 in `voices.toml`, with licences that allow commercial use (recorded in
  docs/demo-video.md); the French voice (CC BY 4.0) is credited on the end card. No cloud
  speech service, no music; never pad the video to reach a length.
- A scene more than 5 s past its narration fails the build (never padded). Outputs go to a
  temporary folder and replace the previous files only after the checks pass.
- The recorder never shows anything outside http://127.0.0.1:8004 (requests blocked,
  paths only, page URL checked after every action). Scene 5 (real ServiceNow) is supplied
  by the presenter; nothing is blurred automatically.
