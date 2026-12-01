"""Write data/profiles/<catalog>-all.json: an OSCAL 1.1.3 profile selecting every active
check of each Canadian framework added in Milestone 10 (psd, aia, gc-ai-strategy,
gc-ai-principles), so systems can be scoped to them. Deterministic; schema-validated.

    uv run python scripts/framework_profiles.py [--check]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from govhub_shared import OSCAL_NS, OSCAL_VERSION
from govhub_shared.oscal import dump_json, normalize, stable_uuid, validate

ROOT = Path(__file__).resolve().parents[1]
CATALOGS = ROOT / "data/catalogs"
PROFILES = ROOT / "data/profiles"
NAMES = ("psd", "aia", "gc-ai-strategy", "gc-ai-principles")


def build(catalog: str) -> dict[str, object]:
    meta = json.loads((CATALOGS / f"{catalog}.en.json").read_text("utf-8"))["catalog"]["metadata"]
    name = f"{catalog}-all"
    doc = {
        "profile": {
            "uuid": stable_uuid("profile", name),
            "metadata": {
                "title": f"{meta['title']}: all checks",
                "last-modified": meta["last-modified"],
                "version": "1.0.0",
                "oscal-version": OSCAL_VERSION,
                "props": [{"name": "profile-name", "ns": OSCAL_NS, "value": name}],
                "remarks": "Every active control in the catalog (written by Claude Code, "
                "Milestone 10). Withdrawn controls are never resolved into a baseline.",
            },
            "imports": [{"href": f"../catalogs/{catalog}.en.json", "include-all": {}}],
            "merge": {"as-is": True},
        }
    }
    final = normalize(doc, "profile")
    validate(final, "profile")
    return final


def main(argv: list[str]) -> int:
    stale = []
    for catalog in NAMES:
        path = PROFILES / f"{catalog}-all.json"
        text = dump_json(build(catalog))
        if "--check" in argv:
            if not path.is_file() or path.read_text("utf-8") != text:
                stale.append(str(path))
        else:
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
    for path in stale:
        print(f"stale: {path} (run uv run python scripts/framework_profiles.py)")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
