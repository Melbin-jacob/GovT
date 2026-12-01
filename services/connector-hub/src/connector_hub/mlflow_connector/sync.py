"""Model versions -> monitoring results.

For each registered model mapped to a hub system (``data/config/mlflow-mapping.toml``,
configuration, not code), the connector takes the latest READY model version, reads its
run's metrics (the latest value of each mapped metric key) and its artifact metadata, and
records the values as monitoring results in the assessment engine (judged there against
the department's thresholds). A metric the run does not have is listed as missing, never
guessed. Re-running is harmless: the engine skips a result it already holds.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from connector_hub.mlflow_connector.client import MLflowClient, MLflowError


@dataclass(frozen=True)
class ModelMapping:
    registered_model: str
    system_id: str
    metrics: dict[str, str]  # hub measure -> MLflow metric key


def load_mlflow_mapping(path: Path) -> list[ModelMapping]:
    data = tomllib.loads(path.read_text("utf-8"))
    out = []
    for i, raw in enumerate(data.get("model", [])):
        if not raw.get("registered_model") or not raw.get("system_id") or not raw.get("metrics"):
            raise ValueError(f"{path.name}: model[{i}] needs registered_model, system_id, metrics")
        out.append(
            ModelMapping(
                str(raw["registered_model"]),
                str(raw["system_id"]),
                {str(k): str(v) for k, v in raw["metrics"].items()},
            )
        )
    return out


class ResultSink(Protocol):
    def record(self, system_id: str, results: list[dict[str, Any]]) -> dict[str, Any]: ...


def _latest_version(versions: list[dict[str, Any]]) -> dict[str, Any] | None:
    ready = [v for v in versions if v.get("status", "READY") == "READY" and v.get("run_id")]
    return max(ready, key=lambda v: int(v["version"]), default=None)


def _latest_metrics(run: dict[str, Any]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for m in run.get("data", {}).get("metrics", []):
        key = str(m.get("key"))
        if key not in latest or int(m.get("timestamp", 0)) >= int(latest[key].get("timestamp", 0)):
            latest[key] = m
    return latest


def _when(ms: Any) -> str:
    return datetime.fromtimestamp(int(ms) / 1000, tz=UTC).isoformat()


def sync_models(
    client: MLflowClient, mappings: list[ModelMapping], sink: ResultSink
) -> dict[str, Any]:
    models = []
    for mapping in mappings:
        entry: dict[str, Any] = {
            "registered_model": mapping.registered_model,
            "system_id": mapping.system_id,
        }
        try:
            version = _latest_version(client.model_versions(mapping.registered_model))
            if version is None:
                entry["status"] = "no-ready-version"
                models.append(entry)
                continue
            run_id = str(version["run_id"])
            run = client.run(run_id)
            artifacts = client.artifacts(run_id)
        except MLflowError as exc:
            entry.update(status="failed", error=str(exc))
            models.append(entry)
            continue
        metrics = _latest_metrics(run)
        source = f"mlflow:{mapping.registered_model}/v{version['version']}/{run_id}"[:255]
        results, missing = [], []
        for measure, key in sorted(mapping.metrics.items()):
            metric = metrics.get(key)
            if metric is None:
                missing.append(key)
                continue
            results.append(
                {
                    "measure": measure,
                    "value": metric["value"],
                    "observed_at": _when(metric.get("timestamp") or run["info"].get("end_time")),
                    "model_version": str(version["version"]),
                    "source": source,
                }
            )
        entry.update(
            model_version=str(version["version"]),
            run_id=run_id,
            missing_metrics=missing,
            artifacts=artifacts,
        )
        if results:
            recorded = sink.record(mapping.system_id, results)
            entry.update(
                status="recorded",
                recorded=recorded.get("recorded", 0),
                duplicates=recorded.get("duplicates", 0),
                breaches=recorded.get("breaches", 0),
            )
        else:
            entry["status"] = "no-mapped-metrics"
        models.append(entry)
    return {"models": models}
