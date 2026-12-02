"""Command-line entry point: ``control-centre <command>``."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def _seed(path: str) -> list[str]:
    """An operator's command: create tenants and their initial settings. It writes rows of
    tenants no person is signed in for, so it binds every tenant (row-level security)."""
    from pathlib import Path

    from sqlalchemy.orm import sessionmaker

    from control_centre.config import get_settings
    from control_centre.db import get_engine
    from control_centre.tenants import seed
    from govhub_shared import tenancy

    with sessionmaker(bind=get_engine())() as session:
        tenancy.bind(session, tenancy.ALL_TENANTS, actor="seed-tenants")
        # Demo-only tenants (the live ServiceNow demo's DEMO groups) only in demo mode.
        return seed(session, Path(path), include_demo_only=get_settings().auth_mode == "demo")


def _housekeeping() -> dict[str, object]:
    """The scheduled job (a Kubernetes CronJob in a deployment): break-glass grants past
    their time are marked expired, and each tenant's evidence older than its retention
    period is deleted (retention.py); everything is recorded in each tenant's access log.
    It acts on every tenant, so it binds every tenant (row-level security). It signs its
    calls with control-centre's service key (GOVHUB_SIGNING_KEY_FILE of the job)."""
    from sqlalchemy.orm import sessionmaker

    from control_centre import breakglass, retention
    from control_centre.config import get_settings
    from control_centre.db import get_engine
    from govhub_shared import tenancy

    with sessionmaker(bind=get_engine())() as session:
        tenancy.bind(session, tenancy.ALL_TENANTS, actor="housekeeping")
        expired = breakglass.expire_due(session)
        url = get_settings().assessment_engine_url
        runs = retention.run_retention(session, retention.HttpEvidenceRetention(url)) if url else []
        session.commit()
    return {"expired_grants": expired, "retention": runs, "monitoring": _monitoring_sweep()}


def _monitoring_sweep(as_of: str | None = None, mlflow: bool = True) -> dict[str, object]:
    """Breaches become findings (monitoring_sweep.py), as control-centre's service. A
    failure is reported in the job's output, never stops the other housekeeping.
    ``as_of``: the date checks are judged on (default today; the demo uses a fixed date)."""
    from datetime import UTC, date, datetime, timedelta

    import httpx

    from control_centre import monitoring_sweep
    from control_centre.backends import BackendError, Backends, identity_for
    from control_centre.config import get_settings
    from control_centre.retention import JOB
    from govhub_shared.auth.client import signing_key

    settings = get_settings()
    if not settings.monitoring_sweep and as_of is None:
        return {"skipped": "MONITORING_SWEEP is off"}
    key = signing_key("control-centre-service")
    if key is None:
        return {"skipped": "no service key (GOVHUB_SIGNING_KEY_FILE)"}
    identity = identity_for(JOB, key)
    hub = Backends.for_user(settings, identity)
    out: dict[str, object] = {}
    try:  # fresh MLflow results first (503: MLflow not configured; teams upload instead)
        out["mlflow"] = hub.connector.post("/mlflow/sync", {}) if mlflow else "skipped"
    except BackendError as exc:
        out["mlflow"] = {"not_synced": exc.status}
    except httpx.HTTPError as exc:
        out["mlflow"] = {"failed": exc.__class__.__name__}
    day = date.fromisoformat(as_of) if as_of else datetime.now(UTC).date()
    try:
        out["sweep"] = monitoring_sweep.sweep(hub, day)
    except (BackendError, httpx.HTTPError, KeyError) as exc:
        out["sweep"] = {"failed": exc.__class__.__name__}
    try:  # past-due findings: escalated once to each tenant's governance lead
        out["escalations"] = hub.desk.post("/escalations/run", {"as_of": day.isoformat()})
    except (BackendError, httpx.HTTPError) as exc:
        out["escalations"] = {"failed": exc.__class__.__name__}
    try:  # last week's blind re-check sample (once per tenant and week)
        last_monday = day - timedelta(days=day.weekday() + 7)
        out["rechecks"] = hub.desk.post("/rechecks/sample", {"week_start": last_monday.isoformat()})
    except (BackendError, httpx.HTTPError) as exc:
        out["rechecks"] = {"failed": exc.__class__.__name__}
    try:  # notifications that could not be sent at once are retried here
        out["notifications"] = hub.connector.post("/notifications/deliver", {})
    except (BackendError, httpx.HTTPError) as exc:
        out["notifications"] = {"failed": exc.__class__.__name__}
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="control-centre", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Run the web UI")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8004)
    serve.add_argument("--migrate", action="store_true", help="Apply migrations first")
    serve.add_argument("--seed-tenants", metavar="FILE", help="Create missing tenants first")
    sub.add_parser("check-strings", help="EN/FR UI strings have the same keys")
    sub.add_parser("migrate", help="Apply database migrations (advisory lock)")
    seed_cmd = sub.add_parser("seed-tenants", help="Create the tenants of a TOML file (if missing)")
    seed_cmd.add_argument("file", help="e.g. data/demo/tenants.toml")
    sub.add_parser(
        "housekeeping",
        help="Scheduled job: expire grants, apply retention, pull MLflow, monitoring sweep",
    )
    sweep_cmd = sub.add_parser(
        "monitoring-sweep", help="Pull MLflow results and turn breaches into findings now"
    )
    sweep_cmd.add_argument("--as-of", help="Judge checks on this date (default: today)")
    sweep_cmd.add_argument("--no-mlflow", action="store_true", help="Skip the MLflow pull")
    args = parser.parse_args(argv)
    if args.command == "monitoring-sweep":
        import json

        out = _monitoring_sweep(args.as_of, mlflow=not args.no_mlflow)
        print(json.dumps(out, indent=2))
        sweep = out.get("sweep")
        return 1 if not isinstance(sweep, dict) or "failed" in sweep else 0
    if args.command == "housekeeping":
        import json

        print(json.dumps(_housekeeping(), indent=2))
        return 0
    if args.command == "migrate" or (args.command == "serve" and args.migrate):
        from control_centre.migrate import upgrade

        upgrade()
        if args.command == "migrate":
            return 0
    seed_file = getattr(args, "seed_tenants", None) or getattr(args, "file", None)
    if args.command == "seed-tenants" or (args.command == "serve" and seed_file):
        added = _seed(str(seed_file))
        print(f"tenants added: {', '.join(added) or 'none (all present)'}")
        if args.command == "seed-tenants":
            return 0
    if args.command == "check-strings":
        from control_centre.i18n import check_parity

        problems = check_parity()
        for problem in problems:
            print(problem)
        return 1 if problems else 0
    import uvicorn
    from sqlalchemy.orm import sessionmaker as _sessionmaker

    from control_centre.config import get_settings
    from control_centre.db import get_engine as _get_engine
    from control_centre.startup import StartupRefusedError, check

    with _sessionmaker(bind=_get_engine())() as session:
        try:
            check(get_settings(), args.host, session)
        except StartupRefusedError as exc:
            print(exc)
            return 2
    uvicorn.run("control_centre.app:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
