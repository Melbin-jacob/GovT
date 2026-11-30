"""The MLflow connector: configuration (allow-listed host, https, credentials never in the
repository), a read-only client against the mock MLflow server (artifact metadata only),
and the sync of mapped metrics into monitoring results."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from connector_hub.app import app, get_mlflow, get_results_sink
from connector_hub.mlflow_connector import (
    MLflowClient,
    MLflowError,
    ModelMapping,
    load_mlflow_config,
    load_mlflow_mapping,
    sync_models,
)
from connector_hub.mock_mlflow import create_app
from connector_hub.servicenow import ConnectorConfigError
from govhub_shared.auth import GOVERNANCE_OFFICER
from govhub_shared.auth.testing import headers, service, user

REPO = Path(__file__).resolve().parents[3]
SEED = REPO / "data/demo/mlflow/seed.json"
TOKEN = "demo-mlflow-token-not-a-secret"
ENV = {
    "MLFLOW_TRACKING_URL": "http://mock-mlflow:8000",
    "MLFLOW_TOKEN": TOKEN,
    "CONNECTOR_ALLOWED_HOSTS": "mock-mlflow",
    "CONNECTOR_ALLOW_INSECURE_HTTP": "1",
    "MLFLOW_ENV_FILE": "/nonexistent",
}


def mock_transport() -> httpx.MockTransport:
    mock = TestClient(create_app(SEED))

    def handle(request: httpx.Request) -> httpx.Response:
        resp = mock.request(request.method, request.url.raw_path.decode(),
                            headers=dict(request.headers))  # fmt: skip
        return httpx.Response(resp.status_code, content=resp.content, headers=resp.headers)

    return httpx.MockTransport(handle)


def client(**env: str) -> MLflowClient:
    return MLflowClient(load_mlflow_config({**ENV, **env}), transport=mock_transport())


class FakeSink:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[dict[str, Any]]]] = []

    def record(self, system_id: str, results: list[dict[str, Any]]) -> dict[str, Any]:
        self.calls.append((system_id, results))
        return {"recorded": len(results), "duplicates": 0, "breaches": 0}


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"MLFLOW_TRACKING_URL": ""}, "not configured"),
        ({"CONNECTOR_ALLOWED_HOSTS": "other"}, "not in CONNECTOR_ALLOWED_HOSTS"),
        ({"CONNECTOR_ALLOW_INSECURE_HTTP": ""}, "must use https"),
        ({"MLFLOW_TOKEN": "", "MLFLOW_USERNAME": "u"}, "both MLFLOW_USERNAME"),
    ],
)
def test_bad_configuration_is_refused(env: dict[str, str], message: str) -> None:
    with pytest.raises(ConnectorConfigError, match=message):
        load_mlflow_config({**ENV, **env})


def test_the_token_is_never_shown() -> None:
    config = load_mlflow_config(ENV)
    assert TOKEN not in repr(config)


def test_a_wrong_token_is_an_error() -> None:
    with pytest.raises(MLflowError, match="refused"):
        client(MLFLOW_TOKEN="wrong").model_versions("example-permit-screener")


def test_reads_versions_runs_and_artifact_metadata_only() -> None:
    c = client()
    versions = c.model_versions("example-permit-screener")
    assert [v["version"] for v in versions] == ["1", "2"]
    run = c.run("run-permits-2")
    assert {m["key"] for m in run["data"]["metrics"]} >= {"eval_accuracy", "harmful_rate"}
    files = c.artifacts("run-permits-2")
    assert {f["path"] for f in files} == {"eval_report.html", "output_samples", "model"}
    assert all(set(f) == {"path", "is_dir", "file_size"} for f in files)  # no content


def test_the_latest_ready_version_and_its_metrics_are_recorded() -> None:
    sink = FakeSink()
    mappings = load_mlflow_mapping(REPO / "data/config/mlflow-mapping.toml")
    out = sync_models(client(), mappings, sink)
    by_model = {m["registered_model"]: m for m in out["models"]}
    permits = by_model["example-permit-screener"]
    assert (permits["model_version"], permits["run_id"], permits["status"]) == (
        "2", "run-permits-2", "recorded",
    )  # fmt: skip
    assert by_model["example-benefits-triage"]["model_version"] == "3"  # 4 is not READY
    recorded = dict(sink.calls)["SYS-002"]
    harmful = next(r for r in recorded if r["measure"] == "harmful-output-rate")
    assert harmful["value"] == 0.03 and harmful["model_version"] == "2"
    assert harmful["source"] == "mlflow:example-permit-screener/v2/run-permits-2"
    assert harmful["observed_at"].startswith("2026-11-20T12:00:00")
    # accuracy-drop compares the accuracy itself with the baseline: the same metric.
    values = {r["measure"]: r["value"] for r in recorded}
    assert values["accuracy"] == values["accuracy-drop"] == 0.91


def test_a_missing_metric_is_reported_never_guessed() -> None:
    sink = FakeSink()
    mapping = ModelMapping("example-permit-screener", "SYS-002",
                           {"accuracy": "eval_accuracy", "training-data-completeness": "nope"})  # fmt: skip
    out = sync_models(client(), [mapping], sink)
    assert out["models"][0]["missing_metrics"] == ["nope"]
    assert [r["measure"] for r in sink.calls[0][1]] == ["accuracy"]
    unknown = sync_models(client(), [ModelMapping("no-such-model", "SYS-002", {"a": "b"})], sink)
    assert unknown["models"][0]["status"] == "no-ready-version"


def test_the_mapping_uses_known_measures_and_systems() -> None:
    monitoring = tomllib.loads((REPO / "data/config/monitoring.toml").read_text("utf-8"))
    systems = (REPO / "data/inventory/systems.csv").read_text("utf-8")
    for m in load_mlflow_mapping(REPO / "data/config/mlflow-mapping.toml"):
        assert set(m.metrics) <= set(monitoring["measures"]), m
        assert f'"{m.system_id}"' in systems, m


def test_sync_endpoint_and_who_may_call_it() -> None:
    sink = FakeSink()
    app.dependency_overrides[get_mlflow] = lambda: client()
    app.dependency_overrides[get_results_sink] = lambda: sink
    try:
        api = TestClient(app)
        officer = headers(user("u-go", platform=(GOVERNANCE_OFFICER,)), "connector-hub")
        resp = api.post("/mlflow/sync", headers=officer)
        assert resp.status_code == 200, resp.text
        assert len(resp.json()["models"]) == 3 and len(sink.calls) == 3
        job = headers(service("control-centre-service", all_tenants=True), "connector-hub")
        assert api.post("/mlflow/sync", headers=job).status_code == 200
        reviewer = headers(user("u-rv", reviewer=["office-fictional-permits"]), "connector-hub")
        assert api.post("/mlflow/sync", headers=reviewer).status_code == 403
        assert api.post("/mlflow/sync").status_code == 401
    finally:
        app.dependency_overrides.clear()
