"""Demo-mode-only people and groups (Milestone 12).

Marked ``demo_only = true`` in data/demo/users.toml and data/demo/tenants.toml: the live
ServiceNow demo's fictional presenter and its DEMO groups. They exist only in demo mode:
- tenants: ``tenants.seed`` creates them only when asked to (the CLI asks in demo mode);
- outside demo mode, control-centre refuses to start if the tenant registry or the OIDC
  role map names one, and refuses a sign-in that carries one (``startup.check``,
  ``screens/signin.oidc_callback``);
- they never appear in the Keycloak realms or the Helm chart's default and production
  values (scripts/make_keycloak_realm.py skips them; deploy/tests/test_demo_only.py).
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from govhub_shared.auth import Principal


@dataclass(frozen=True)
class DemoOnly:
    users: frozenset[str]
    tenants: frozenset[str]

    def in_principal(self, who: Principal) -> list[str]:
        """The demo-only user or groups this signed-in person carries (empty if none)."""
        found = [who.id] if who.id in self.users else []
        return found + sorted(set(who.tenant_roles) & self.tenants)


def _marked(path: str, table: str) -> frozenset[str]:
    file = Path(path)
    if not file.is_file():
        return frozenset()
    entries: list[dict[str, Any]] = tomllib.loads(file.read_text("utf-8")).get(table, [])
    return frozenset(str(e["id"]) for e in entries if e.get("demo_only") is True)


@lru_cache
def demo_only(users_file: str, tenants_file: str) -> DemoOnly:
    return DemoOnly(_marked(users_file, "users"), _marked(tenants_file, "tenants"))


def role_map_tenants(role_map_file: str) -> set[str]:
    """Tenants the OIDC role map names explicitly ([groups] entries)."""
    file = Path(role_map_file)
    if not file.is_file():
        return set()
    groups: dict[str, Any] = tomllib.loads(file.read_text("utf-8")).get("groups", {})
    return {str(g["tenant"]) for g in groups.values() if isinstance(g, dict) and "tenant" in g}


def problems_outside_demo(
    marks: DemoOnly, registry: Iterable[str], mapped: Iterable[str]
) -> list[str]:
    problems = []
    registered = sorted(set(registry) & marks.tenants)
    if registered:
        problems.append(
            f"demo-only tenants are registered outside demo mode: {', '.join(registered)}"
        )
    in_map = sorted(set(mapped) & marks.tenants)
    if in_map:
        problems.append(f"the OIDC role map names demo-only tenants: {', '.join(in_map)}")
    return problems
