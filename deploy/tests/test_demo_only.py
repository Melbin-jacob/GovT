"""Demo-mode-only people and groups (the live ServiceNow demo's presenter and DEMO groups,
``demo_only = true`` in data/demo/users.toml and tenants.toml) never reach a non-demo
deployment: not the sign-in realms, not the Helm chart's default or production values,
not the manifests they render, not the OIDC role map."""

from __future__ import annotations

import json
import tomllib

import pytest
from chart_support import CHART, HELM, ROOT, render

USERS = tomllib.loads((ROOT / "data/demo/users.toml").read_text("utf-8"))["users"]
TENANTS = tomllib.loads((ROOT / "data/demo/tenants.toml").read_text("utf-8"))["tenants"]
DEMO_ONLY = sorted(
    [u["id"] for u in USERS if u.get("demo_only")]
    + [t["id"] for t in TENANTS if t.get("demo_only")]
)


def test_there_are_demo_only_entries_to_guard() -> None:
    assert "demo-presenter-01" in DEMO_ONLY and len(DEMO_ONLY) == 4


def test_not_in_any_sign_in_realm() -> None:
    for path in ("docker/keycloak/govhub-realm.json", "deploy/helm/govhub/files/govhub-realm.json"):
        text = (ROOT / path).read_text("utf-8")
        realm = json.loads(text)
        names = {u["username"] for u in realm["users"]}
        assert not names & set(DEMO_ONLY), path
        for ident in DEMO_ONLY:
            assert ident not in text, (path, ident)


def test_not_in_helm_defaults_production_values_or_role_map() -> None:
    for path in ("deploy/helm/govhub/values.yaml", "deploy/helm/govhub/values-production.yaml",
                 "data/config/oidc-roles.toml"):  # fmt: skip
        text = (ROOT / path).read_text("utf-8")
        for ident in DEMO_ONLY:
            assert ident not in text, (path, ident)


@pytest.mark.skipif(HELM is None, reason="helm not installed (set HELM or PATH)")
def test_not_in_manifests_rendered_from_default_or_production_values() -> None:
    for values in ((), ("values-production.yaml",)):
        text = json.dumps(render(CHART, *values))
        for ident in DEMO_ONLY:
            assert ident not in text, (values, ident)
        assert "--seed-tenants" not in text  # outside the demo nothing is seeded at all
