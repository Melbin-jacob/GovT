"""The narration: one audio file per scene from Piper (offline), or the presenter's own.

demo-video-input/voice-<scene>.m4a (or .wav/.mp3) replaces the synthetic voice for that
scene. Piper runs as an external program (`piper` on PATH or $PIPER); it is never a
dependency of the hub. No cloud speech service is ever called.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .script import ROOT, Scene, Script

VOICES = ROOT / "data/demo-video/voices.toml"
CACHE = ROOT / "demo-video-cache/voices"
INPUT = ROOT / "demo-video-input"
SAMPLE_RATE = 48000


@dataclass(frozen=True)
class Narration:
    scene: int
    path: Path
    seconds: float
    source: str  # "piper <voice>", "presenter <file>" or "stand-in (silence)"


def voice_config(name: str) -> dict[str, object]:
    data = tomllib.loads(VOICES.read_text("utf-8"))
    voices: dict[str, dict[str, object]] = data["voice"]
    if name not in voices:
        raise SystemExit(f"voice {name!r} is not in {VOICES.relative_to(ROOT)}")
    return {**voices[name], "revision": data["revision"], "url": data["url"]}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def model_path(name: str) -> Path:
    return CACHE / name / f"{name}.onnx"


def verify(name: str) -> list[str]:
    """Problems with the cached model files (missing, wrong size or hash)."""
    problems = []
    for entry in voice_config(name)["files"]:  # type: ignore[attr-defined]
        path = CACHE / name / Path(entry["path"]).name
        if not path.is_file():
            problems.append(f"missing {path.relative_to(ROOT)}")
        elif "size" in entry and path.stat().st_size != entry["size"]:
            problems.append(f"{path.name}: size {path.stat().st_size}, expected {entry['size']}")
        elif _sha256(path) != entry["sha256"]:
            problems.append(f"{path.name}: SHA-256 differs from {VOICES.name}")
    return problems


def download(name: str) -> None:
    """Fetch a voice's files from the pinned revision (the only online step)."""
    import httpx

    config = voice_config(name)
    folder = CACHE / name
    folder.mkdir(parents=True, exist_ok=True)
    for entry in config["files"]:  # type: ignore[attr-defined]
        target = folder / Path(entry["path"]).name
        if target.is_file() and _sha256(target) == entry["sha256"]:
            print(f"  {name}: {target.name} already here (hash checked)")
            continue
        url = str(config["url"]).format(revision=config["revision"], path=entry["path"])
        print(f"  {name}: downloading {target.name}")
        partial = target.with_suffix(target.suffix + ".part")
        with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as response:
            response.raise_for_status()
            with partial.open("wb") as fh:
                for block in response.iter_bytes(1 << 20):
                    fh.write(block)
        if _sha256(partial) != entry["sha256"]:
            partial.unlink()
            raise SystemExit(f"{name}: {target.name} does not match the pinned SHA-256; removed")
        partial.replace(target)
    problems = verify(name)
    if problems:
        raise SystemExit(f"{name}: " + "; ".join(problems))


def piper_binary() -> str | None:
    return os.environ.get("PIPER") or shutil.which("piper")


def duration(path: Path) -> float:
    argv = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json"]
    out = subprocess.run([*argv, str(path)], check=True, capture_output=True, text=True)  # noqa: S603
    return float(json.loads(out.stdout)["format"]["duration"])


def ffmpeg(*args: str) -> None:
    argv = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode != 0:
        raise SystemExit(f"ffmpeg failed: {done.stderr.strip()[-800:]}")


def override(scene: Scene) -> Path | None:
    for ext in ("m4a", "wav", "mp3"):
        path = INPUT / f"voice-{scene.id}.{ext}"
        if path.is_file():
            return path
    return None


def _to_wav(src: Path, out: Path) -> None:
    ffmpeg("-i", str(src), "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(out))


def narrate(script: Script, scene: Scene, work: Path, *, stand_in: bool = False) -> Narration:
    """The scene's narration as a 48 kHz mono WAV, and how long it is."""
    work.mkdir(parents=True, exist_ok=True)
    out = work / f"voice-{scene.id}.wav"
    own = override(scene)
    if own:
        _to_wav(own, out)
        return Narration(scene.id, out, duration(out), f"presenter {own.name}")
    if stand_in:
        seconds = round(len(scene.narration) / 15.0, 2)  # about a speaking pace
        ffmpeg(
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={SAMPLE_RATE}:cl=mono",
            "-t",
            str(seconds),
            "-c:a",
            "pcm_s16le",
            str(out),
        )
        return Narration(scene.id, out, duration(out), "stand-in (silence)")
    binary = piper_binary()
    if not binary:
        raise SystemExit("Piper is not installed (see docs/demo-video.md), or set PIPER")
    problems = verify(script.voice)
    if problems:
        raise SystemExit(
            f"voice {script.voice}: {'; '.join(problems)}. Run make demo-video-voices first."
        )
    config = voice_config(script.voice)
    raw = work / f"voice-{scene.id}.piper.wav"
    done = subprocess.run(  # noqa: S603 - fixed argv; the text goes in on stdin
        [
            binary,
            "-m",
            str(model_path(script.voice)),
            "-f",
            str(raw),
            "--length-scale",
            str(config.get("length_scale", 1.0)),
            "--sentence-silence",
            "0.6",
        ],
        input=scene.narration,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0 or not raw.is_file():
        raise SystemExit(f"piper failed on scene {scene.id}: {done.stderr.strip()[-400:]}")
    _to_wav(raw, out)
    raw.unlink()
    return Narration(scene.id, out, duration(out), f"piper {script.voice}")
