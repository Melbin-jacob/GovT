"""Rendering the Helm charts for tests (unique module name on purpose)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "deploy/helm/govhub"
PG_CHART = ROOT / "deploy/helm/govhub-postgres"
HELM = os.environ.get("HELM") or shutil.which("helm")


class StrictLoader(yaml.SafeLoader):
    """A safe loader that refuses duplicate keys (YAML parsers keep the last one quietly;
    the Kubernetes API server refuses the manifest)."""


def _no_duplicates(loader: yaml.SafeLoader, node: yaml.MappingNode) -> Any:
    keys = [loader.construct_object(k) for k, _ in node.value]
    duplicates = sorted({str(k) for k in keys if keys.count(k) > 1})
    if duplicates:
        raise AssertionError(f"duplicate keys in a rendered manifest: {duplicates}")
    return loader.construct_mapping(node)


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicates)


def render(chart: Path = CHART, *values: str, sets: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    args = [str(HELM), "template", "t", str(chart)]
    for v in values:
        args += ["-f", str(chart / v)]
    for s in sets:
        args += ["--set", s]
    out = subprocess.run(args, check=True, capture_output=True, text=True).stdout
    return [d for d in yaml.load_all(out, Loader=StrictLoader) if d]
