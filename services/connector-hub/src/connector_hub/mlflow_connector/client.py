"""A read-only MLflow REST API (2.0) client: model versions, runs and artifact listings.

It never downloads an artifact (output samples may hold personal or Protected
information): only names, sizes and whether each is a directory. No redirects are
followed, so a call never leaves the allow-listed host.
"""

from __future__ import annotations

from typing import Any

import httpx

from connector_hub.mlflow_connector.config import MLflowConfig


class MLflowError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class MLflowClient:
    def __init__(self, config: MLflowConfig, transport: httpx.BaseTransport | None = None) -> None:
        """``transport``: tests route calls to the mock in-process."""
        config.check()
        self.config = config
        auth: httpx.Auth | None = None
        headers = {"Accept": "application/json"}
        if config.token:
            headers["Authorization"] = f"Bearer {config.token}"
        elif config.username:
            auth = httpx.BasicAuth(config.username, config.password)
        self.http = httpx.Client(
            base_url=config.tracking_url,
            timeout=30.0,
            follow_redirects=False,
            headers=headers,
            auth=auth,
            transport=transport,
        )

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self.http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise MLflowError(0, f"MLflow is unreachable ({exc.__class__.__name__})") from exc
        if resp.status_code in (401, 403):
            raise MLflowError(resp.status_code, "MLflow refused the connector's credentials")
        if resp.status_code >= 400:
            raise MLflowError(resp.status_code, f"MLflow answered HTTP {resp.status_code}")
        try:
            data: dict[str, Any] = resp.json()
        except ValueError as exc:
            raise MLflowError(resp.status_code, "MLflow did not answer with JSON") from exc
        return data

    def model_versions(self, name: str) -> list[dict[str, Any]]:
        quoted = name.replace("'", "\\'")
        data = self._get(
            "/api/2.0/mlflow/model-versions/search",
            {"filter": f"name='{quoted}'", "max_results": 200},
        )
        return list(data.get("model_versions", []))

    def run(self, run_id: str) -> dict[str, Any]:
        run: dict[str, Any] = self._get("/api/2.0/mlflow/runs/get", {"run_id": run_id})["run"]
        return run

    def artifacts(self, run_id: str) -> list[dict[str, Any]]:
        """Metadata of the run's top-level artifacts: path, is_dir, file_size. No content."""
        data = self._get("/api/2.0/mlflow/artifacts/list", {"run_id": run_id})
        return [
            {
                "path": f.get("path"),
                "is_dir": bool(f.get("is_dir")),
                "file_size": f.get("file_size"),
            }
            for f in data.get("files", [])
        ]
