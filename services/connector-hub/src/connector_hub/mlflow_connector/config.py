"""MLflow connection settings: environment variables, or a local ``KEY=VALUE`` file
(default ``.env.mlflow``, gitignored). Environment variables win. Credentials are never
logged, never written anywhere, and never committed.

- ``MLFLOW_TRACKING_URL`` e.g. ``https://mlflow.example.gc.ca``
- ``MLFLOW_TOKEN`` (sent as a bearer token), or ``MLFLOW_USERNAME`` and ``MLFLOW_PASSWORD``
  (basic auth, MLflow's own authentication); neither for a server without authentication
- ``CONNECTOR_ALLOWED_HOSTS``: the tracking server's host must be listed (the same list as
  ServiceNow's: connector-hub only calls configured hosts)
- ``CONNECTOR_ALLOW_INSECURE_HTTP=1``: allow ``http://`` (the mock only)
- ``MLFLOW_ENV_FILE``: path of the local file (default ``.env.mlflow``)
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from connector_hub.servicenow.config import ConnectorConfigError, _read_env_file


@dataclass(frozen=True)
class MLflowConfig:
    tracking_url: str
    allowed_hosts: tuple[str, ...]
    token: str = field(default="", repr=False)
    username: str = ""
    password: str = field(default="", repr=False)
    allow_insecure_http: bool = False

    @property
    def host(self) -> str:
        return urlsplit(self.tracking_url).hostname or ""

    def check(self) -> None:
        parts = urlsplit(self.tracking_url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            raise ConnectorConfigError(f"MLFLOW_TRACKING_URL is not a URL: {self.tracking_url!r}")
        if parts.scheme == "http" and not self.allow_insecure_http:
            raise ConnectorConfigError(
                "MLFLOW_TRACKING_URL must use https (http is only for the mock, with "
                "CONNECTOR_ALLOW_INSECURE_HTTP=1)"
            )
        if self.host not in self.allowed_hosts:
            raise ConnectorConfigError(
                f"host {self.host!r} is not in CONNECTOR_ALLOWED_HOSTS; the connector only "
                "calls configured hosts"
            )
        if bool(self.username) != bool(self.password):
            raise ConnectorConfigError("set both MLFLOW_USERNAME and MLFLOW_PASSWORD, or neither")


def load_mlflow_config(env: Mapping[str, str] | None = None) -> MLflowConfig:
    env = dict(os.environ if env is None else env)
    file_values = _read_env_file(Path(env.get("MLFLOW_ENV_FILE", ".env.mlflow")))
    merged = {**file_values, **{k: v for k, v in env.items() if v}}
    if not merged.get("MLFLOW_TRACKING_URL"):
        raise ConnectorConfigError(
            "MLflow is not configured: set MLFLOW_TRACKING_URL (environment or .env.mlflow)"
        )
    config = MLflowConfig(
        tracking_url=merged["MLFLOW_TRACKING_URL"].rstrip("/"),
        allowed_hosts=tuple(
            h.strip().lower()
            for h in merged.get("CONNECTOR_ALLOWED_HOSTS", "").split(",")
            if h.strip()
        ),
        token=merged.get("MLFLOW_TOKEN", ""),
        username=merged.get("MLFLOW_USERNAME", ""),
        password=merged.get("MLFLOW_PASSWORD", ""),
        allow_insecure_http=merged.get("CONNECTOR_ALLOW_INSECURE_HTTP", "") in ("1", "true"),
    )
    config.check()
    return config
