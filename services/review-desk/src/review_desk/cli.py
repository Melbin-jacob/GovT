"""Command-line entry point: ``review-desk <command>``."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def _log_command(args: argparse.Namespace) -> int:
    import json
    from pathlib import Path

    from sqlalchemy.orm import sessionmaker

    from govhub_shared import tenancy
    from review_desk import checkpoints, decision_log
    from review_desk.config import get_settings
    from review_desk.db import get_engine
    from review_desk.tasks import HttpTaskSink

    notes: list[tuple[str, str]] = []
    if args.command == "verify-log" and args.trust_servicenow:
        url = get_settings().connector_hub_url
        found_notes = HttpTaskSink(url).task_notes() if url else None
        if found_notes is None:
            print("ServiceNow checkpoints unavailable (CONNECTOR_HUB_URL)")
            return 2
        notes = found_notes

    def trusted(chain: str) -> list[decision_log.Checkpoint]:
        out: list[decision_log.Checkpoint] = []
        if args.command != "verify-log":
            return out
        if args.trust_file is not None:
            path = args.trust_file or get_settings().checkpoint_file
            out += checkpoints.read_file(Path(path), chain)
        if args.trust_servicenow:
            out += checkpoints.parse_notes(notes, chain)
        return out

    if args.command == "verify-log" and args.file:
        lines = Path(args.file).read_text(encoding="utf-8").splitlines()
        tenant = decision_log.export_tenant(lines) or decision_log.LEGACY
        result = decision_log.verify_entries(
            decision_log.file_entries(lines), expect_seq=args.expect_seq,
            expect_head=args.expect_head, checkpoints=trusted(tenant),
        )  # fmt: skip
        print(json.dumps({"chain": tenant, **result.as_dict()}, indent=2))
        return 0 if result.ok else 1
    with sessionmaker(bind=get_engine())() as session:
        # An operator's command on the whole log: every tenant (row-level security would
        # otherwise show the app role nothing, and an empty log "verifies").
        tenancy.bind(session, tenancy.ALL_TENANTS)
        if args.command == "verify-log":
            tenants = [args.tenant] if args.tenant else decision_log.chain_tenants(session)
            ok = True
            for tenant in tenants:
                result = decision_log.verify_chain(
                    session, tenant, expect_seq=args.expect_seq, expect_head=args.expect_head,
                    checkpoints=trusted(tenant),
                )  # fmt: skip
                print(json.dumps({"chain": tenant, **result.as_dict()}, indent=2))
                ok = ok and result.ok
            if not args.tenant:
                legacy = decision_log.verify_legacy(session, trusted(decision_log.LEGACY))
                print(json.dumps({"chain": decision_log.LEGACY, **legacy.as_dict()}, indent=2))
                ok = ok and legacy.ok
            return 0 if ok else 1
        if args.command == "checkpoint":
            heads = [
                decision_log.checkpoint(session, t) for t in decision_log.chain_tenants(session)
            ]
            print(json.dumps({"chains": heads, "legacy": decision_log.legacy_closure(session)},
                             indent=2))  # fmt: skip
            return 0
        if args.legacy:
            out = [decision_log.entry_line(e) for e in decision_log.legacy_entries(session)]
        else:
            out = list(decision_log.export_lines(session, args.tenant))
        text = "".join(line + "\n" for line in out)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        else:
            print(text, end="")
        return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="review-desk", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Run the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--migrate", action="store_true", help="Apply migrations first")
    sub.add_parser("migrate", help="Apply database migrations")
    verify = sub.add_parser(
        "verify-log",
        help="Verify the decision chains (every tenant's and the closed legacy log) or a file",
    )
    verify.add_argument("--file", help="Exported JSON Lines file (default: the database)")
    verify.add_argument("--tenant", help="Only this tenant's chain")
    verify.add_argument("--expect-seq", type=int, help="Checkpoint sequence number")
    verify.add_argument("--expect-head", help="Checkpoint head hash")
    verify.add_argument(
        "--trust-file",
        nargs="?",
        const="",
        help="Trust the checkpoint file (default: REVIEW_DESK_CHECKPOINT_FILE)",
    )
    verify.add_argument(
        "--trust-servicenow",
        action="store_true",
        help="Trust checkpoints in ServiceNow work notes (via CONNECTOR_HUB_URL)",
    )
    export = sub.add_parser("export-log", help="Export one decision chain as JSON Lines")
    which = export.add_mutually_exclusive_group(required=True)
    which.add_argument("--tenant", help="The tenant's chain")
    which.add_argument("--legacy", action="store_true", help="The closed legacy log")
    export.add_argument("--out", help="Output file (default: stdout)")
    sub.add_parser("checkpoint", help="Print the current head (seq, hash) of every chain")
    args = parser.parse_args(argv)
    if args.command in ("verify-log", "export-log", "checkpoint"):
        return _log_command(args)
    if args.command == "migrate" or (args.command == "serve" and args.migrate):
        from review_desk.migrate import upgrade

        upgrade()
    if args.command == "serve":
        import uvicorn

        uvicorn.run("review_desk.app:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
