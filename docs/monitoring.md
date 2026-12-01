# Monitoring of data, models and outputs

Milestone 9. Teams supply measured values; the hub compares each one with the threshold
set for the system or its group, and judges the checks those measures support with plain
code. A breach becomes a finding through the same path as a policy change (impact
report, ServiceNow task, review queue, POA&M). A person decides; nothing closes by itself.

## What is measured

`data/config/monitoring.toml` defines the measures. Every default threshold and baseline
is a PLACEHOLDER chosen for the demo; each group sets its own.

| Measure | Kind | Breach when |
|---|---|---|
| `accuracy` | accuracy | below the threshold |
| `accuracy-drop` | accuracy | more than the threshold below the approved baseline |
| `fairness-gap` | fairness | the largest gap in favourable-outcome rate between groups is above the threshold |
| `consistency` | consistency | the share of repeated inputs with the same output is below the threshold |
| `harmful-output-rate` | safety | the share of reviewed outputs found harmful is above the threshold |
| `training-data-completeness` | data quality | below the threshold |
| `input-data-completeness` | data quality | below the threshold |
| `input-drift` | data quality | the population stability index is above the threshold |

The hub never computes these numbers from raw data, predictions or output samples. It only
compares the numbers a team supplies.

## Where results come from

- **MLflow** (connector-hub, `POST /mlflow/sync`, nightly in the housekeeping job). For
  each registered model in `data/config/mlflow-mapping.toml` (configuration, not code), the
  connector reads:
  - the latest READY version;
  - the latest value of each mapped metric in that version's run;
  - the run's artifact **metadata** (names, sizes, folders). Artifacts are never
    downloaded.

  A missing metric is reported, never guessed. Re-running skips values the hub already
  holds. Configuration and network:
  - `MLFLOW_TRACKING_URL`, and either `MLFLOW_TOKEN` or `MLFLOW_USERNAME` with
    `MLFLOW_PASSWORD`, from the environment or a gitignored `.env.mlflow`
    (`.env.mlflow.example`);
  - the host must be in `CONNECTOR_ALLOWED_HOSTS`;
  - only connector-hub may reach MLflow (NetworkPolicy).
- **Upload** (assessment-engine, `POST /systems/{id}/measurements` as JSON, or `/csv`; or
  screen 10): system owners. CSV columns are `measure,value,observed_at,model_version`.
  Output samples, if a team must share them, are uploaded as evidence (encrypted, subject
  to retention, every read logged), never as results.

Each result is stored with a copy of the threshold it was judged against. The history is
append-only, and the person or service that recorded a result counts as having supplied
facts for the system (conflict of interest when deciding its findings).

## Thresholds

A threshold applies at one of three levels:

- the default from the configuration file (PLACEHOLDER);
- a group's own value for all its systems;
- a value for one system.

The most specific one is in force. Tenant-admins set thresholds on screen 10 or through
the API. Each change is a new version, never an edit, and is recorded in the group's
access log.

## Checks and mappings

A mapping in `monitoring.toml` says which measures support which check. A monitoring check
is:

- **not met** when the latest recent result of any of its measures is a breach;
- **unable to determine** when any of its measures has no result within the window (30
  days before the as-of date) or no measure is mapped;
- **met** only when every mapped measure is within its threshold.

The mappings to DADM checks (6.3.1-B, 6.3.2-A and -B, 6.3.4-A and -B) were proposed at the
project owner's request. They are marked `proposed-unverified` in the configuration and on
the screen until the annotators confirm them. The synthetic Directive on Example Widgets
has three synthetic monitoring checks (`WID-6.5.1` to `WID-6.5.3`, check type
`monitoring`).

## From a breach to a finding

The monitoring sweep (`control-centre monitoring-sweep`, or the housekeeping job) runs
with control-centre's service key:

1. the assessment engine lists the breaches;
2. the rulebook builds a monitoring impact report per catalog. Only the breached system's
   mapped checks are affected, with due dates and bilingual task text as for any report;
3. connector-hub creates the ServiceNow tasks;
4. the review desk takes in the findings;
5. the engine judges those findings from the monitoring results (plain code, confidence 1
   when determined).

A breach that lasts stays one open finding.

`make demo-monitoring` (after `make demo-review`) shows all of it on synthetic data.
