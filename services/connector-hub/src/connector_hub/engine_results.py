"""Monitoring results go to the assessment engine (internal), with connector-hub's own
service key and the all-tenants scope (the engine checks each system's tenant)."""

from __future__ import annotations

from typing import Any

import httpx

from govhub_shared.auth.client import ServiceAuth, signing_key


class EngineResultsError(RuntimeError):
    pass


class HttpEngineResults:
    def __init__(self, base_url: str, http: httpx.Client | None = None) -> None:
        self.http = http or httpx.Client(
            base_url=base_url,
            timeout=30.0,
            auth=ServiceAuth(signing_key("connector-hub"), "assessment-engine", all_tenants=True),
        )

    def record(self, system_id: str, results: list[dict[str, Any]]) -> dict[str, Any]:
        resp = self.http.post(
            f"/systems/{system_id}/measurements", json={"results": results, "source": "mlflow"}
        )
        if resp.status_code >= 400:
            raise EngineResultsError(f"the assessment engine answered HTTP {resp.status_code}")
        body: dict[str, Any] = resp.json()
        return body
