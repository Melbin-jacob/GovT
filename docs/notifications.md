# Notifications

Milestone 9. Hub services tell a department about events; **only connector-hub sends**,
only to allow-listed destinations, and every attempt is logged. Each message carries
English and French. Parameters are IDs, codes, dates and counts only: never evidence text,
policy wording or model output. Free text is refused when an event is posted.

## Events

| Event | Sent by | When |
|---|---|---|
| `findings.created` | review-desk | findings enter the queue (policy change or monitoring) |
| `monitoring.breach` | the monitoring sweep | a system's measure is outside its threshold |
| `rollout.proposed` | review-desk | a staged rollout plan waits for the governance lead |
| `finding.past-due` | the housekeeping job | findings passed their due date (escalation) |
| `closure.proposed` | review-desk | a re-check after a fix came back met |
| `recheck.assigned` | review-desk | the weekly blind re-check sample is ready |
| `recheck.disagreement` | review-desk | a blind re-check verdict differs from the first decision |
| `test` | - | testing a subscription |

The text is in `services/connector-hub/src/connector_hub/locales/notifications.{en,fr}.toml`.
The French is unverified, written by Claude Code.

## Channels

- **Webhook**: JSON, `POST`, with these headers:
  - `X-GovHub-Event` and `X-GovHub-Delivery`;
  - `X-GovHub-Signature: t=<unix seconds>,v1=<hex>`, where `v1` is HMAC-SHA256 of
    `"<t>." + body` with the subscription's secret.

  A receiver recomputes it, compares in constant time and refuses anything older than 5
  minutes (`connector_hub.notify.verify`). The secret is never stored in the database: the
  subscription names it, and connector-hub reads `NOTIFY_SECRET_<NAME>` from its
  environment (the `govhub-notify` Secret: each key becomes one variable). A webhook
  without its secret is never sent unsigned.
- **Teams**: an Adaptive Card (both languages, an "Open / Ouvrir" button) posted to a Teams
  **Workflows** webhook URL. Microsoft is retiring the older Office 365 connectors.
  Exact hosts only, as configured.
- **Email**: one message through the configured SMTP relay (STARTTLS required; the demo's
  mock relay is the only exception). The subject has both languages; the body is English,
  then French. Recipients only in `NOTIFY_EMAIL_DOMAINS`.

Every webhook, Teams and SMTP host must be in `CONNECTOR_ALLOWED_HOSTS`. NetworkPolicies
let only connector-hub reach them (`networkPolicy.notify`), and no redirect is followed.

## Subscriptions, retries and the log

- A department's tenant-admin adds and removes destinations:
  - `POST /notifications/subscriptions`;
  - `DELETE /notifications/subscriptions/{id}` deactivates a destination, never deletes
    it.

  Both actions are recorded in the department's access log.
- Each event makes one delivery per matching active subscription, which is tried at once.
- Failures are retried by the housekeeping job (`POST /notifications/deliver`) with growing
  delays, then given up after 5 attempts.
- Notifications and attempts are append-only. Auditors and tenant-admins read them at
  `GET /notifications?tenant=`.
- A notification that cannot be posted never blocks what it reports on.

## Demo

`make demo-monitoring` subscribes a signed webhook, a Teams stand-in and an email address
for the Office of Fictional Permits, then checks what the mock receivers got: the
signatures are valid, both languages are present, and every attempt is logged. The mock
receivers are `connector-hub mock-receivers`: webhook and Teams endpoints, and an SMTP
relay.
