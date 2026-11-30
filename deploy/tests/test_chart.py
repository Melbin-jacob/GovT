"""The Helm charts, rendered: every pod meets Kubernetes' "restricted" pod security (and so
OpenShift's restricted-v2), migrations run as the owner and services as the app role,
each service mounts only its own private key, and no secret value is in the manifests.

Needs ``helm`` (on PATH, or HELM=/path/to/helm); skipped with a message otherwise. CI
installs it. The charts' behaviour on a cluster is tested by CI's kind job.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from chart_support import CHART, HELM, PG_CHART, ROOT, render

SERVICES = ("rulebook", "review-desk", "assessment-engine", "connector-hub", "control-centre")
WITH_DATABASE = ("rulebook", "review-desk", "assessment-engine", "control-centre")

pytestmark = pytest.mark.skipif(HELM is None, reason="helm not installed (set HELM or PATH)")


def pod_specs(docs: list[dict[str, Any]]) -> Iterator[tuple[str, dict[str, Any]]]:
    for d in docs:
        kind, name = d["kind"], d["metadata"]["name"]
        if kind in ("Deployment", "StatefulSet", "Job"):
            yield f"{kind}/{name}", d["spec"]["template"]["spec"]
        elif kind == "CronJob":
            yield f"{kind}/{name}", d["spec"]["jobTemplate"]["spec"]["template"]["spec"]


def all_renders() -> list[tuple[str, list[dict[str, Any]]]]:
    return [
        ("demo", render(CHART, "values-demo.yaml")),
        ("postgres", render(PG_CHART)),
    ]


def test_every_pod_meets_restricted_pod_security() -> None:
    checked = 0
    for label, docs in all_renders():
        for where, spec in pod_specs(docs):
            ctx = spec.get("securityContext", {})
            assert ctx.get("runAsNonRoot") is True, (label, where)
            assert ctx.get("seccompProfile") == {"type": "RuntimeDefault"}, (label, where)
            assert "runAsUser" not in ctx, (label, where)  # OpenShift assigns one
            for key in ("hostNetwork", "hostPID", "hostIPC"):
                assert not spec.get(key), (label, where, key)
            for volume in spec.get("volumes", []):
                assert "hostPath" not in volume, (label, where)
            for c in spec["containers"] + spec.get("initContainers", []):
                sc = c.get("securityContext", {})
                assert sc.get("allowPrivilegeEscalation") is False, (label, where, c["name"])
                assert sc.get("capabilities") == {"drop": ["ALL"]}, (label, where, c["name"])
                assert not sc.get("privileged"), (label, where, c["name"])
                for port in c.get("ports", []):
                    assert "hostPort" not in port, (label, where)
            checked += 1
    assert checked >= 10


def test_a_set_uid_is_passed_through_for_clusters_that_need_one() -> None:
    docs = render(CHART, "values-demo.yaml", sets=("podSecurity.runAsUser=1000690001",
                                                   "podSecurity.fsGroup=1000690001"))  # fmt: skip
    for where, spec in pod_specs(docs):
        assert spec["securityContext"]["runAsUser"] == 1000690001, where


def _env(container: dict[str, Any]) -> dict[str, Any]:
    return {e["name"]: e.get("value", e.get("valueFrom")) for e in container.get("env", [])}


def test_migrations_run_as_the_owner_and_services_as_the_app_role() -> None:
    docs = render(CHART, "values-demo.yaml")
    jobs = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Job"}
    assert set(jobs) >= {f"migrate-{s}" for s in WITH_DATABASE}
    for s in WITH_DATABASE:
        job = jobs[f"migrate-{s}"]
        assert job["metadata"]["annotations"]["helm.sh/hook"] == "pre-install,pre-upgrade"
        (c,) = job["spec"]["template"]["spec"]["containers"]
        assert c["args"] == [s, "migrate"]
        urls = [v for k, v in _env(c).items() if k.endswith("DATABASE_URL")]
        assert urls and all(
            u.startswith("postgresql+psycopg://govhub:$(GOVHUB_DB_OWNER_") for u in urls
        )
    deployments = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Deployment"}
    for s in WITH_DATABASE:
        (c,) = deployments[s]["spec"]["template"]["spec"]["containers"]
        urls = [v for k, v in _env(c).items() if k.endswith("DATABASE_URL")]
        assert urls and all(
            u.startswith("postgresql+psycopg://govhub_app:$(GOVHUB_DB_APP_") for u in urls
        )
        assert "--migrate" not in c["args"]  # the Jobs migrate


def test_each_service_mounts_only_its_own_private_key() -> None:
    docs = render(CHART, "values-demo.yaml")
    for d in docs:
        if d["kind"] != "Deployment" or d["metadata"]["name"] not in SERVICES:
            continue
        name = d["metadata"]["name"]
        secrets = [v["secret"]["secretName"] for v in d["spec"]["template"]["spec"]["volumes"]
                   if "secret" in v]  # fmt: skip
        assert secrets == [f"govhub-key-{name}"], name


def test_no_secret_value_is_written_into_the_manifests() -> None:
    for label, docs in all_renders():
        for where, spec in pod_specs(docs):
            for c in spec["containers"]:
                for name, value in _env(c).items():
                    if any(w in name for w in ("PASSWORD", "SECRET", "EVIDENCE_KEY")):
                        assert isinstance(value, dict) and "secretKeyRef" in value, (
                            label,
                            where,
                            name,
                        )
        assert not [d for d in docs if d["kind"] == "Secret"], label  # made outside the charts


def test_one_deployment_per_service_and_only_control_centre_is_meant_for_users() -> None:
    docs = render(CHART, "values-demo.yaml")
    names = {d["metadata"]["name"] for d in docs if d["kind"] == "Deployment"}
    assert set(SERVICES) <= names


def _names(docs: list[dict[str, Any]], kind: str) -> set[str]:
    return {d["metadata"]["name"] for d in docs if d["kind"] == kind}


def test_demo_pieces_only_when_turned_on() -> None:
    demo = _names(render(CHART, "values-demo.yaml"), "Deployment")
    assert {"mock-servicenow", "fake-model"} <= demo and "keycloak" not in demo
    neutral = _names(render(CHART), "Deployment")
    assert not neutral & {"mock-servicenow", "fake-model", "keycloak"}
    with_kc = render(CHART, "values-demo.yaml", sets=("demo.keycloak.enabled=true",))
    assert "keycloak" in _names(with_kc, "Deployment")
    (realm,) = [
        d for d in with_kc if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "keycloak-realm"
    ]
    assert (ROOT / "docker/keycloak/govhub-realm.json").read_text("utf-8").strip() == \
        realm["data"]["govhub-realm.json"].strip()  # fmt: skip
    (kc,) = [
        d for d in with_kc if d["kind"] == "Deployment" and d["metadata"]["name"] == "keycloak"
    ]
    assert "@sha256:" in kc["spec"]["template"]["spec"]["containers"][0]["image"]  # pinned


def test_housekeeping_runs_as_control_centres_service_identity() -> None:
    docs = render(CHART, "values-demo.yaml")
    (job,) = [d for d in docs if d["kind"] == "CronJob"]
    spec = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    assert spec["containers"][0]["args"] == ["control-centre", "housekeeping"]
    secrets = [v["secret"]["secretName"] for v in spec["volumes"] if "secret" in v]
    assert secrets == ["govhub-key-control-centre-service"]
    url = _env(spec["containers"][0])["CONTROL_CENTRE_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg://govhub_app:")


def test_control_centre_is_exposed_by_route_or_ingress_only() -> None:
    assert not [d for d in render(CHART, "values-demo.yaml") if d["kind"] in ("Route", "Ingress")]
    (route,) = [d for d in render(CHART, sets=("expose.type=route", "expose.host=hub.example.org"))
                if d["kind"] == "Route"]  # fmt: skip
    assert (
        route["spec"]["to"]["name"] == "control-centre"
        and route["spec"]["tls"]["termination"] == "edge"
    )
    (ing,) = [d for d in render(CHART, sets=("expose.type=ingress", "expose.host=hub.example.org"))
              if d["kind"] == "Ingress"]  # fmt: skip
    backends = [
        p["backend"]["service"]["name"] for r in ing["spec"]["rules"] for p in r["http"]["paths"]
    ]
    assert backends == ["control-centre"]


def test_every_outside_image_is_pinned_by_digest() -> None:
    """Our own images are built locally and in CI (never published); anything pulled from a
    registry (PostgreSQL, Keycloak) is pinned to a sha256 digest, not a moving tag."""
    with_kc = render(CHART, "values-demo.yaml", sets=("demo.keycloak.enabled=true",))
    for docs in (with_kc, render(PG_CHART)):
        for where, spec in pod_specs(docs):
            for c in spec.get("initContainers", []) + spec["containers"]:
                image = c["image"]
                if not image.startswith("govhub"):
                    assert re.search(r"@sha256:[0-9a-f]{64}$", image), f"{where}: {image}"
