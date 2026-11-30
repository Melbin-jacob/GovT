"""Key rotation for one issuer, in three steps (docs/deployment.md):

    python -m govhub_shared.auth.rotate new ISSUER --trust trust.json --out DIR [--kid KID]
        A new private key (DIR/ISSUER.pem, DIR/ISSUER.kid) and its public key ADDED to the
        trust file; the old key stays trusted. Every service must load the new trust file
        before the issuer starts signing with the new key.
    (switch the issuer to the new private key)
    python -m govhub_shared.auth.rotate retire ISSUER OLD_KID --trust trust.json
        After at least 5 minutes plus clock skew (no token signed with the old key is still
        valid), the old public key is removed. An issuer's last key is never removed.

``list --trust trust.json`` prints every issuer's key IDs. Private keys are written with
mode 0600 and never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from govhub_shared.auth.tokens import TrustStore, generate_key


def _save(trust: TrustStore, path: Path) -> None:
    path.write_text(json.dumps(trust.to_json(), indent=1) + "\n", "utf-8")


def new_key(trust_path: Path, issuer: str, out: Path, kid: str | None = None) -> str:
    trust = TrustStore.from_file(trust_path)
    if issuer not in trust.issuers:
        raise ValueError(f"{issuer} is not in the trust file (add issuers deliberately)")
    kind = trust.issuers[issuer][0]
    kid = kid or f"{issuer}-{datetime.now(UTC):%Y%m%d%H%M%S}"
    if kid in trust.issuers[issuer][1]:
        raise ValueError(f"key ID {kid} is already trusted for {issuer}")
    key = generate_key(issuer, kid)
    out.mkdir(parents=True, exist_ok=True)
    pem = out / f"{issuer}.pem"
    pem.write_bytes(key.private_pem)
    pem.chmod(0o600)
    (out / f"{issuer}.kid").write_text(kid + "\n", "utf-8")
    trust.add(issuer, kind, kid, key.public_pem())
    _save(trust, trust_path)
    return kid


def retire_key(trust_path: Path, issuer: str, kid: str) -> None:
    trust = TrustStore.from_file(trust_path)
    keys = trust.issuers.get(issuer, ("service", {}))[1]
    if kid not in keys:
        raise ValueError(f"{issuer} has no key {kid}")
    if len(keys) == 1:
        raise ValueError(f"{kid} is {issuer}'s only key: add the new one first")
    trust.remove(issuer, kid)
    _save(trust, trust_path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="govhub_shared.auth.rotate",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new")
    new.add_argument("issuer")
    new.add_argument("--trust", required=True, type=Path)
    new.add_argument("--out", required=True, type=Path)
    new.add_argument("--kid")
    retire = sub.add_parser("retire")
    retire.add_argument("issuer")
    retire.add_argument("kid")
    retire.add_argument("--trust", required=True, type=Path)
    listing = sub.add_parser("list")
    listing.add_argument("--trust", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "new":
            print(new_key(args.trust, args.issuer, args.out, args.kid))
        elif args.command == "retire":
            retire_key(args.trust, args.issuer, args.kid)
            print(f"removed {args.kid} from {args.issuer}")
        else:
            for issuer, (_kind, keys) in sorted(TrustStore.from_file(args.trust).issuers.items()):
                print(issuer, " ".join(sorted(keys)))
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
