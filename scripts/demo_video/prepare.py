"""Before recording: make the local hub show what the narration says (local stack only).

Scene 4 is the impact report as the fictional presenter (demo-presenter-01), who sees the
DEMO groups only. The DEMO systems are added to the hub's inventory as the live
ServiceNow demo reads them (connector_hub.demo_servicenow), here from an in-process mock
seeded with the same records: nothing reaches a real instance. The other systems in the
inventory are kept. Development keys only (GOVHUB_KEYS_DIR, or the Compose container).
"""

from __future__ import annotations

import json
import warnings
from datetime import date
from typing import Any

from .script import ROOT

RULEBOOK = "http://127.0.0.1:8000"
DESK = "http://127.0.0.1:8002"


def demo_systems() -> list[dict[str, Any]]:
    with warnings.catch_warnings():
        # Starlette's TestClient warns about its move to httpx2 (see docs/decisions.md);
        # here it only serves the in-process mock.
        warnings.filterwarnings("ignore", "Using `httpx` with `starlette.testclient`")
        from fastapi.testclient import TestClient

    from connector_hub import demo_servicenow as demo
    from connector_hub.mapping import load_mapping
    from connector_hub.mock_servicenow import create_app
    from connector_hub.servicenow import ServiceNowClient
    from connector_hub.servicenow.config import ServiceNowConfig

    base = json.loads((ROOT / "data/demo/servicenow/seed.json").read_text("utf-8"))
    http = TestClient(create_app(seed=demo.mock_seed(base)), base_url="http://mock-servicenow")
    config = ServiceNowConfig(
        instance_url="http://mock-servicenow",
        username="govhub.integration",
        password="mock-only-password",  # noqa: S106 - the mock's
        allowed_hosts=("mock-servicenow",),
        allow_insecure_http=True,
    )
    client = ServiceNowClient(config, http=http, sleep=lambda _s: None)
    mapping = load_mapping(ROOT / "data/config/servicenow-mapping.toml")
    pulled = demo.pull_demo(client, mapping)
    problems = demo.lifecycle_problems(pulled, mapping) + demo.gap_problems(pulled)
    if problems:
        raise SystemExit("DEMO systems differ from the import files: " + "; ".join(problems))
    return pulled.systems


def prepare(out: Any = print) -> None:
    import httpx

    from connector_hub import demo_servicenow as demo

    hub = demo.HttpHub(ROOT, rulebook=RULEBOOK, desk=DESK)
    hub.prepare()  # the fictional Directive's sources, catalog and profiles (idempotent)
    sync = demo._token("rulebook", "--service", "connector-hub", "--all-tenants")
    headers = {"Authorization": f"Bearer {sync}"}
    current = httpx.get(f"{RULEBOOK}/inventory", headers=headers, timeout=60.0)
    current.raise_for_status()
    kept = [
        s
        for s in current.json().get("systems", [])
        if not str(s.get("system_id", "")).startswith(demo.SYSTEM_PREFIX)
    ]
    systems = demo_systems()
    hub.put_inventory(kept + systems)
    report = hub.impact_report(date.today())
    problems = demo.report_problems(report)
    if problems:
        raise SystemExit("the DEMO impact report is not what scene 4 says: " + "; ".join(problems))
    ranked = report["systems"]
    out(
        f"Inventory: {len(kept)} systems kept, {len(systems)} DEMO systems added; the "
        f"presenter's impact report ranks {len(ranked)} (first: {ranked[0]['system_id']}, "
        f"impact {ranked[0]['impact_level']})."
    )


def open_findings() -> int:
    """How many open findings the reviewer has (each run decides one per language)."""
    import httpx

    from connector_hub import demo_servicenow as demo

    token = demo._token("review-desk", "--user", "demo-reviewer-01")
    response = httpx.get(
        f"{DESK}/queue",
        params={"limit": 1000},
        headers={"Authorization": f"Bearer {token}"},
        timeout=60.0,
    )
    response.raise_for_status()
    return sum(1 for f in response.json()["findings"] if f.get("state") == "open")


__all__ = ["demo_systems", "open_findings", "prepare"]
