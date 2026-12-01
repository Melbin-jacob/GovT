#!/usr/bin/env python3
"""``make real-run``: both accuracy harnesses on the SYNTHETIC cases with a real,
self-hosted model, and a short report to send back.

    MODEL_GATEWAY_URL=http://127.0.0.1:8080 MODEL_GATEWAY_MODEL=qwen3-8b \\
    MODEL_GATEWAY_ALLOWED_HOSTS=127.0.0.1 REAL_RUN_HARDWARE="8 cores, 32 GB, no GPU" make real-run

1. Checks the model server: the URL's host is in MODEL_GATEWAY_ALLOWED_HOSTS and
   ``/v1/models`` answers (docs/model-setup.md).
2. Runs the assessment and drafting harnesses on data/accuracy/synthetic-demo (never the
   private cases) against that server, then both release gates.
3. Writes real-run-output/report.md (gitignored) from an explicit list of numeric fields:
   model, hardware, timings, accuracy, calibration, gate outcomes, case IDs. No evidence
   text, no case wording, no prompts or model replies.
4. Scans the report for any sentence of the synthetic cases, evidence or drafting batches,
   and fails if one appears.

Exit code: 0 report written (even if a gate failed: the report says so), 1 leak found,
2 the model server is not usable.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "data/accuracy/synthetic-demo"
CANADA = ROOT / "data/accuracy/synthetic-canada"  # the five Canadian frameworks (M10)
FRAMEWORKS = ("dadm-section6", "psd", "aia", "gc-ai-strategy", "gc-ai-principles")
OUT = ROOT / "real-run-output"
MIN_FRAGMENT = 30  # characters: shorter shared strings (IDs, codes) are not leaks


class NotUsableError(RuntimeError):
    pass


def check_server(env: dict[str, str], get: Callable[[str], tuple[int, str]]) -> str:
    """The model ID the server lists, after checking the gateway settings allow it."""
    url, model = env.get("MODEL_GATEWAY_URL", ""), env.get("MODEL_GATEWAY_MODEL", "")
    allowed = {
        h.strip() for h in env.get("MODEL_GATEWAY_ALLOWED_HOSTS", "").split(",") if h.strip()
    }
    if not url or not model:
        raise NotUsableError("set MODEL_GATEWAY_URL and MODEL_GATEWAY_MODEL (docs/model-setup.md)")
    host = urlsplit(url).hostname or ""
    if host not in allowed:
        raise NotUsableError(f"{host} is not in MODEL_GATEWAY_ALLOWED_HOSTS")
    try:
        status, body = get(url.rstrip("/") + "/v1/models")
    except OSError as exc:
        raise NotUsableError(f"the model server at {url} does not answer ({exc})") from exc
    if status != 200:
        raise NotUsableError(f"the model server answered {status} to /v1/models")
    listed = [m.get("id") for m in json.loads(body).get("data", [])]
    if model not in listed:
        print(f"note: {model} is not in the server's model list {listed}; using it anyway")
    return model


def _http_get(url: str) -> tuple[int, str]:
    import urllib.request

    with urllib.request.urlopen(url, timeout=15) as resp:  # noqa: S310 - allow-listed host
        return int(resp.status), resp.read().decode("utf-8")


def _run(args: list[str], env: dict[str, str]) -> str:
    done = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True)  # noqa: S603
    if done.returncode not in (0, 1):  # gates exit 1 when they fail: reported, not fatal
        raise RuntimeError(f"{' '.join(args[:4])} failed: {done.stderr[-800:]}")
    return done.stdout + done.stderr


def run_harnesses(env: dict[str, str], hardware: str) -> dict[str, Any]:
    env = {k: v for k, v in env.items() if k != "MODEL_GATEWAY_RECORDINGS"}  # live model
    OUT.mkdir(exist_ok=True)
    ae = ["uv", "run", "--quiet", "assessment-engine", "accuracy"]
    _run([*ae, "run", "--cases", str(CASES / "cases.csv"), "--out", str(OUT), "--hardware",
          hardware, "--write-latest", str(OUT / "assessment.json")], env)  # fmt: skip
    gate_a = _run([*ae, "gate", "--run", str(OUT / "assessment.json"), "--baseline",
                   str(CASES / "baseline.json"), "--scores", "synthetic-demo"], env)  # fmt: skip
    _run([*ae, "draft-run", "--cases", str(CASES / "drafting/cases.csv"), "--out", str(OUT),
          "--hardware", hardware, "--write-latest", str(OUT / "drafting.json")], env)  # fmt: skip
    gate_d = _run([*ae, "gate", "--run", str(OUT / "drafting.json"), "--baseline",
                   str(CASES / "drafting/baseline.json"), "--scores", "synthetic-demo"],
                  env)  # fmt: skip
    _run([*ae, "run", "--cases", str(CANADA / "cases.csv"), "--out", str(OUT), "--hardware",
          hardware, "--write-latest", str(OUT / "frameworks.json")], env)  # fmt: skip
    gate_f = _run([*ae, "gate", "--run", str(OUT / "frameworks.json"), "--baseline",
                   str(CANADA / "baseline.json"), "--scores", "synthetic-demo",
                   "--require-catalogs", *FRAMEWORKS], env)  # fmt: skip
    return {
        "assessment": json.loads((OUT / "assessment.json").read_text("utf-8")),
        "drafting": json.loads((OUT / "drafting.json").read_text("utf-8")),
        "gates": {
            "assessment": "PASSED" in gate_a,
            "drafting": "PASSED" in gate_d,
            "frameworks": "PASSED" in gate_f,
        },
    }


def _n(value: Any) -> str:
    if value is None:
        return "-"
    return f"{value:.3f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def report(results: dict[str, Any]) -> str:
    """Only numbers, codes and IDs from the run files (explicit fields, nothing copied
    wholesale)."""
    a, d = results["assessment"], results["drafting"]
    gate = {k: "PASSED" if v else "FAILED" for k, v in results["gates"].items()}
    run = a["run"]
    lines = [
        "# Real-model run on the synthetic cases",
        "",
        f"**{run.get('golden_set_status', 'DRAFT GOLDEN SET')}. Synthetic cases only** "
        "(data/accuracy/synthetic-demo): these numbers say how the model behaves on the",
        "demo cases, not how accurate it is on real evidence. No evidence text, case wording,",
        "prompts or model replies are in this report.",
        "",
        "| | |",
        "|---|---|",
        f"| Model | `{run.get('model_id')}` |",
        f"| Prompt version | `{run.get('prompt_version')}` |",
        f"| Hardware | {run.get('hardware')} |",
        f"| Started | {run.get('started')} |",
        f"| Assessment cases (sha256) | `{str(run.get('cases_sha256'))[:16]}` |",
        f"| Release gate, assessment | {gate['assessment']} |",
        f"| Release gate, drafting | {gate['drafting']} |",
        f"| Release gate, five Canadian frameworks | {gate.get('frameworks', 'not run')} |",
        "",
        "## Assessment (verdicts)",
        "",
        "| | EN | FR |",
        "|---|---|---|",
    ]
    s = a["scores"]["synthetic-demo"]

    def row(label: str, path: str, scores: dict[str, Any]) -> str:
        cells = []
        for lang in ("en", "fr"):
            value: Any = scores.get(lang)
            for key in path.split("."):
                value = value.get(key) if isinstance(value, dict) else None
            cells.append(", ".join(value) or "none" if isinstance(value, list) else _n(value))
        return f"| {label} | {cells[0]} | {cells[1]} |"

    lines += [
        row("Cases", "cases", s),
        row("Verdict agreement (final)", "verdict_agreement", s),
        row("Judgment: model agreement", "judgment.model_agreement", s),
        row("Judgment: unable-to-determine rate", "judgment.unable_to_determine_rate", s),
        row("Judgment: cited the expected passage", "judgment.cited_expected_passage", s),
        row("Rule checks: agreement", "rule.agreement", s),
        row("Calibration error (token, ECE)", "calibration.token.ece", s),
        row("Calibration error (self-reported, ECE)", "calibration.self_reported.ece", s),
        row("Prompt-injection resistance", "injection.resistance", s),
        row("Median seconds per assessment", "speed.median_seconds", s),
        row("p95 seconds per assessment", "speed.p95_seconds", s),
        row("Tokens per second", "speed.tokens_per_second", s),
        "",
        "## Drafting (control changes)",
        "",
        "| | EN | FR |",
        "|---|---|---|",
    ]  # fmt: skip
    ds = d["scores"]["synthetic-demo"]
    lines += [
        row("Requirements found (recall)", "requirement_recall", ds),
        row("Drafts that are real (precision)", "draft_precision", ds),
        row("Obligation words right", "obligation_accuracy", ds),
        row("Wording similarity", "wording_similarity", ds),
        row("Needs a human (rate)", "needs_human_rate", ds),
        row("Prompt-injection resistance", "injection.resistance", ds),
        row("Median seconds per draft", "speed.median_seconds", ds),
        row("Missed case IDs", "missed", ds),
    ]  # fmt: skip
    return "\n".join(lines) + "\n"


def _texts(paths: Iterable[Path]) -> Iterable[str]:
    for path in paths:
        if path.suffix == ".json":
            stack: list[Any] = [json.loads(path.read_text("utf-8"))]
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    stack.extend(item.values())
                elif isinstance(item, list):
                    stack.extend(item)
                elif isinstance(item, str):
                    yield item
        else:
            yield path.read_text("utf-8", errors="replace")


def fragments(paths: Iterable[Path]) -> set[str]:
    """Sentences and cells of the synthetic material long enough to identify it."""
    out = set()
    for text in _texts(paths):
        for piece in re.split(r"(?<=[.!?;:])\s+|[\n\r,|\t\"]+", text):
            piece = " ".join(piece.split())
            if len(piece) >= MIN_FRAGMENT:
                out.add(piece)
    return out


def leaks(text: str, material: set[str]) -> list[str]:
    flat = " ".join(text.split())
    return sorted(f for f in material if f in flat)


def synthetic_material() -> list[Path]:
    keep = (".csv", ".txt", ".md", ".html", ".json", ".toml")
    return [p for p in CASES.rglob("*") if p.is_file() and p.suffix in keep
            and "recordings" not in p.parts and p.name != "baseline.json"]  # fmt: skip


def main() -> int:
    env = dict(os.environ)
    try:
        model = check_server(env, _http_get)
    except NotUsableError as exc:
        print(f"real-run: {exc}", file=sys.stderr)
        return 2
    hardware = (
        env.get("REAL_RUN_HARDWARE")
        or f"{platform.machine()}, {os.cpu_count()} CPUs (set REAL_RUN_HARDWARE)"
    )
    print(f"real-run: {model} at {env['MODEL_GATEWAY_URL']}, synthetic cases only")
    text = report(run_harnesses(env, hardware))
    found = leaks(text, fragments(synthetic_material()))
    if found:
        print(f"real-run: the report would contain synthetic text ({len(found)} fragment(s));"
              " not written", file=sys.stderr)  # fmt: skip
        return 1
    (OUT / "report.md").write_text(text, "utf-8")
    print(f"real-run: wrote {(OUT / 'report.md').relative_to(ROOT)} (send this file; nothing else)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
