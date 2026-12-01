"""Command-line entry point: ``connector-hub <command>``."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="connector-hub", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Run the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--migrate", action="store_true", help="Apply migrations first")
    sub.add_parser("migrate", help="Apply database migrations (advisory lock)")
    receivers = sub.add_parser(
        "mock-receivers", help="Run mock webhook, Teams and SMTP receivers (tests, CI, demo only)"
    )
    receivers.add_argument("--host", default="127.0.0.1")
    receivers.add_argument("--port", type=int, default=8007)
    receivers.add_argument("--smtp-port", type=int, default=2525)
    receivers.add_argument(
        "--secret", default="", help="The webhook signing secret to check signatures with"
    )
    mock = sub.add_parser(
        "mock-servicenow", help="Run the mock ServiceNow Table API (tests, CI, demo only)"
    )
    mock.add_argument("--host", default="127.0.0.1")
    mock.add_argument("--port", type=int, default=8003)
    mock.add_argument("--seed", default="data/demo/servicenow/seed.json")
    mock_ml = sub.add_parser(
        "mock-mlflow", help="Run the mock MLflow server (tests, CI, demo only)"
    )
    mock_ml.add_argument("--host", default="127.0.0.1")
    mock_ml.add_argument("--port", type=int, default=8006)
    mock_ml.add_argument("--seed", default="data/demo/mlflow/seed.json")
    sync = sub.add_parser(
        "sync-inventory",
        help="Pull AI systems from ServiceNow, push them to the rulebook, sync data-gap tasks",
    )
    sync.add_argument("--dry-run", action="store_true", help="Only pull and print")
    sub.add_parser(
        "check-servicenow",
        help="Check a real instance: read the inventory, create/update/close a smoke task",
    )
    args = parser.parse_args(argv)
    if args.command == "check-servicenow":
        from pathlib import Path

        from connector_hub.config import get_settings
        from connector_hub.live_check import run_check
        from connector_hub.mapping import load_mapping
        from connector_hub.servicenow import (
            ConnectorConfigError,
            ServiceNowClient,
            ServiceNowError,
            load_config,
        )

        try:
            client = ServiceNowClient(load_config())
            return run_check(client, load_mapping(Path(get_settings().mapping_path)), print)
        except (ConnectorConfigError, ServiceNowError) as exc:
            print(f"[fail] {exc}")
            return 1
    if args.command == "sync-inventory":
        import json

        from fastapi.testclient import TestClient

        from connector_hub.app import app

        response = TestClient(app).post("/inventory/sync", params={"dry_run": args.dry_run})
        print(json.dumps(response.json(), indent=2, ensure_ascii=False))
        return 0 if response.status_code == 200 else 1
    if args.command == "migrate" or (args.command == "serve" and args.migrate):
        from connector_hub.migrate import upgrade

        upgrade()
        if args.command == "migrate":
            return 0
    if args.command == "mock-receivers":
        import os

        import uvicorn

        from connector_hub.mock_receivers import Store, start_smtp
        from connector_hub.mock_receivers import create_app as create_receivers

        store = Store()
        start_smtp(store, args.host, args.smtp_port)
        secret = (args.secret or os.environ.get("MOCK_WEBHOOK_SECRET", "")
                  or os.environ.get("NOTIFY_SECRET_DEMO", ""))  # fmt: skip
        uvicorn.run(create_receivers(store, secret), host=args.host, port=args.port)
        return 0
    if args.command == "mock-mlflow":
        import uvicorn

        from connector_hub.mock_mlflow import create_app as create_mlflow

        uvicorn.run(create_mlflow(args.seed), host=args.host, port=args.port)
        return 0
    if args.command == "mock-servicenow":
        import uvicorn

        from connector_hub.mock_servicenow import create_app

        uvicorn.run(create_app(args.seed), host=args.host, port=args.port)
        return 0
    if args.command == "serve":
        import uvicorn

        uvicorn.run("connector_hub.app:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
