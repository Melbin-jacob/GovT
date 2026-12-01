"""The rendered NetworkPolicies, evaluated: who may open a connection to whom. The result
must be exactly the network rules of CLAUDE.md (only connector-hub reaches ServiceNow,
MLflow and notification destinations,
only control-centre the sign-in provider, only assessment-engine the model server; calls
between services only where the code makes them; everything else denied). CI's kind job
then checks that a real cluster enforces them."""

from __future__ import annotations

import ipaddress
from typing import Any

import pytest
from chart_support import CHART, HELM, PG_CHART, render

pytestmark = pytest.mark.skipif(HELM is None, reason="helm not installed (set HELM or PATH)")

SERVICES = ("rulebook", "review-desk", "assessment-engine", "connector-hub", "control-centre")
CALLS = {  # what the code calls (CLAUDE.md, docs/identity.md)
    ("control-centre", "rulebook"), ("control-centre", "review-desk"),
    ("control-centre", "connector-hub"), ("control-centre", "assessment-engine"),
    ("review-desk", "assessment-engine"), ("review-desk", "connector-hub"),
    ("assessment-engine", "rulebook"), ("assessment-engine", "review-desk"),
    ("connector-hub", "rulebook"), ("housekeeping", "assessment-engine"),
    # The monitoring sweep (breaches -> report -> tasks -> findings), Milestone 9.
    ("housekeeping", "rulebook"), ("housekeeping", "review-desk"),
    ("housekeeping", "connector-hub"),
    # MLflow results go to the assessment engine (Milestone 9).
    ("connector-hub", "assessment-engine"),
}  # fmt: skip


def _pods(docs: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Pod name -> labels, from every workload template of both charts."""
    pods: dict[str, dict[str, str]] = {}
    for d in docs:
        spec = d.get("spec", {})
        template = spec.get("template") or spec.get("jobTemplate", {}).get("spec", {}).get(
            "template"
        )
        if d["kind"] in ("Deployment", "StatefulSet", "Job", "CronJob") and template:
            labels = dict(template["metadata"]["labels"])
            labels.setdefault("app.kubernetes.io/part-of", "govhub")
            pods[labels["app.kubernetes.io/name"]] = labels
    return pods


def _matches(selector: dict[str, Any], labels: dict[str, str]) -> bool:
    return all(labels.get(k) == v for k, v in selector.get("matchLabels", {}).items())


def _peer_allows(peer: dict[str, Any], dst: dict[str, str] | str) -> bool:
    if isinstance(dst, str):  # an external IP address
        block = peer.get("ipBlock")
        return bool(block) and ipaddress.ip_address(dst) in ipaddress.ip_network(block["cidr"])
    if "ipBlock" in peer or "namespaceSelector" in peer:
        return False
    return _matches(peer["podSelector"], dst)


def _port_ok(rule: dict[str, Any], port: int) -> bool:
    ports = rule.get("ports")
    return not ports or any(p["port"] == port for p in ports)


def allowed(policies: list[dict[str, Any]], src: dict[str, str],
            dst: dict[str, str] | str, port: int) -> bool:  # fmt: skip
    """Kubernetes semantics: a pod selected by a policy of a type is isolated for it and
    allowed only what one of those policies allows; both ends must allow a pod-to-pod
    connection."""
    egress = [p for p in policies if "Egress" in p["spec"]["policyTypes"]
              and _matches(p["spec"]["podSelector"], src)]  # fmt: skip
    if egress and not any(_port_ok(r, port) and any(_peer_allows(peer, dst) for peer in r.get("to", []))
                          for p in egress for r in p["spec"].get("egress") or []):  # fmt: skip
        return False
    if isinstance(dst, str):
        return True
    ingress = [p for p in policies if "Ingress" in p["spec"]["policyTypes"]
               and _matches(p["spec"]["podSelector"], dst)]  # fmt: skip
    return not ingress or any(
        _port_ok(r, port) and any(_peer_allows(peer, src) for peer in r.get("from", []))
        for p in ingress
        for r in p["spec"].get("ingress") or []
    )


def _setup(
    *values: str, sets: tuple[str, ...] = ()
) -> tuple[list[dict[str, Any]], dict[str, dict[str, str]]]:
    docs = render(CHART, *values, sets=sets)
    pods = _pods(docs + render(PG_CHART))
    return [d for d in docs if d["kind"] == "NetworkPolicy"], pods


def test_calls_between_services_are_exactly_what_the_code_makes() -> None:
    policies, pods = _setup("values-demo.yaml", sets=("demo.keycloak.enabled=true",))
    callers = [*SERVICES, "housekeeping"]
    found = {(a, b) for a in callers for b in SERVICES
             if a != b and allowed(policies, pods[a], pods[b], 8000)}  # fmt: skip
    assert found == CALLS


@pytest.mark.parametrize(
    ("target", "port", "only"),
    [("mock-servicenow", 8000, "connector-hub"), ("fake-model", 8000, "assessment-engine"),
     ("keycloak", 8080, "control-centre"), ("mock-mlflow", 8000, "connector-hub"),
     ("mock-receivers", 8000, "connector-hub"), ("mock-receivers", 2525, "connector-hub")],
)  # fmt: skip
def test_each_external_stand_in_has_exactly_one_client(target: str, port: int, only: str) -> None:
    policies, pods = _setup("values-demo.yaml", sets=("demo.keycloak.enabled=true",))
    clients = {name for name, labels in pods.items()
               if name != target and allowed(policies, labels, pods[target], port)}  # fmt: skip
    assert clients == {only}


@pytest.mark.parametrize(
    ("address", "port", "only"),
    [("203.0.113.10", 443, {"connector-hub"}),      # ServiceNow (documentation range)
     ("192.0.2.20", 443, {"connector-hub"}),        # MLflow (documentation range)
     ("192.0.2.200", 443, {"connector-hub"}),       # webhooks and Teams (documentation range)
     ("192.0.2.200", 587, {"connector-hub"}),       # the SMTP relay
     ("192.0.2.20", 587, set()),                    # MLflow's range: no SMTP port
     ("198.51.100.5", 443, {"control-centre"}),     # the sign-in provider
     ("10.20.4.4", 8000, {"assessment-engine"}),    # the model server
     ("8.8.8.8", 443, set()),                       # anything else on the internet
     ("8.8.8.8", 53, set())],                       # including DNS outside the cluster
)  # fmt: skip
def test_production_external_destinations(address: str, port: int, only: set[str]) -> None:
    policies, pods = _setup("values-production.yaml")
    clients = {name for name, labels in pods.items() if allowed(policies, labels, address, port)}
    assert clients == only


def test_only_database_clients_reach_postgres() -> None:
    policies, pods = _setup("values-demo.yaml", sets=("demo.keycloak.enabled=true",))
    clients = {name for name, labels in pods.items()
               if name != "postgres" and allowed(policies, labels, pods["postgres"], 5432)}  # fmt: skip
    assert clients == {"rulebook", "review-desk", "assessment-engine", "control-centre",
                       "connector-hub", "housekeeping", "postgres-init", "migrate-rulebook",
                       "migrate-review-desk", "migrate-assessment-engine",
                       "migrate-control-centre", "migrate-connector-hub"}  # fmt: skip


def test_every_hub_pod_is_isolated_both_ways() -> None:
    policies, pods = _setup("values-demo.yaml", sets=("demo.keycloak.enabled=true",))
    for name, labels in pods.items():
        types = {t for p in policies if _matches(p["spec"]["podSelector"], labels)
                 for t in p["spec"]["policyTypes"]}  # fmt: skip
        assert types == {"Ingress", "Egress"}, name
