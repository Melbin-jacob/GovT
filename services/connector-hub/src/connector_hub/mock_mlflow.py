"""Mock MLflow tracking server (REST API 2.0 subset), for tests, CI and the demo only.

Serves the synthetic models of ``data/demo/mlflow/seed.json``:

- ``GET /api/2.0/mlflow/model-versions/search?filter=name='...'``
- ``GET /api/2.0/mlflow/runs/get?run_id=...``
- ``GET /api/2.0/mlflow/artifacts/list?run_id=...`` (metadata only, as the real API)
- ``GET /health``

Requests need ``Authorization: Bearer <seed token>`` (the token is a fixed, fictional
value in the seed, not a secret). Never for production.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Header, Query
from fastapi.responses import JSONResponse

Auth = Annotated[str | None, Header(alias="Authorization")]
_NAME = re.compile(r"^name\s*=\s*'((?:[^'\\]|\\.)*)'$")


def create_app(seed_path: str | Path) -> FastAPI:
    seed: dict[str, Any] = json.loads(Path(seed_path).read_text("utf-8"))
    app = FastAPI(title="Mock MLflow (demo and CI only)")
    token = f"Bearer {seed['token']}"

    def refused(auth: str | None) -> JSONResponse | None:
        if auth != token:
            return JSONResponse(
                {"error_code": "UNAUTHENTICATED", "message": "missing or wrong token"}, 401
            )
        return None

    def not_found(message: str) -> JSONResponse:
        return JSONResponse({"error_code": "RESOURCE_DOES_NOT_EXIST", "message": message}, 404)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "server": "mock MLflow (synthetic data)"}

    @app.get("/api/2.0/mlflow/model-versions/search", response_model=None)
    def search(
        authorization: Auth = None, filter: Annotated[str, Query()] = ""
    ) -> dict[str, Any] | JSONResponse:
        if (bad := refused(authorization)) is not None:
            return bad
        match = _NAME.match(filter.strip())
        if match is None:
            return JSONResponse(
                {"error_code": "INVALID_PARAMETER_VALUE", "message": "filter name='...'"}, 400
            )
        name = match.group(1).replace("\\'", "'")
        versions = seed["registered_models"].get(name, [])
        return {"model_versions": [{"name": name, **v} for v in versions]}

    @app.get("/api/2.0/mlflow/runs/get", response_model=None)
    def get_run(authorization: Auth = None, run_id: str = "") -> dict[str, Any] | JSONResponse:
        if (bad := refused(authorization)) is not None:
            return bad
        if run_id not in seed["runs"]:
            return not_found(f"run {run_id} not found")
        return {"run": seed["runs"][run_id]}

    @app.get("/api/2.0/mlflow/artifacts/list", response_model=None)
    def artifacts(authorization: Auth = None, run_id: str = "") -> dict[str, Any] | JSONResponse:
        if (bad := refused(authorization)) is not None:
            return bad
        if run_id not in seed["runs"]:
            return not_found(f"run {run_id} not found")
        return {"root_uri": f"mock-artifacts:/{run_id}", "files": seed["artifacts"].get(run_id, [])}

    return app
