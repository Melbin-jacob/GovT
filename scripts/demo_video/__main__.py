"""make demo-video: the narrated demo video in English and French (docs/demo-video.md).

Usage (PYTHONPATH=scripts uv run python -m demo_video ...):

- voices: download the voices (once)
- build: both languages, all scenes
- build --lang en --scenes 1 --stand-in-voice --out DIR: the smoke test
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

from . import assemble, subtitles
from .guard import BASE
from .record import LEAD, TAIL, browser, record_scene
from .script import LANGS, ROOT, Script, load
from .voice import CACHE, download, duration, narrate, piper_binary, verify, voice_config

OUTPUT = ROOT / "demo-video-output"
WORK = ROOT / "demo-video-cache/work"
TARGET = (180.0, 270.0)  # 3:00 to 4:30, only a warning; never padded to reach it
MAX_OVERRUN = 5.0  # seconds past the voice; more means the computer slept or slowed the browser
LENGTH_TOLERANCE = 1.0  # seconds between the planned and the finished video


class BuildFailedError(Exception):
    """The build stopped. The previous videos in the output folder were not replaced."""


def check_overrun(lang: str, scene: int, overrun: float) -> None:
    """A scene whose actions ran far past its narration is a failed recording, never padded."""
    if overrun <= MAX_OVERRUN:
        return
    raise BuildFailedError(
        f"[{lang}] scene {scene}: the actions ran {overrun:.1f} s past the voice (the limit is "
        f"{MAX_OVERRUN:.0f} s). The computer probably slept or slowed the browser. Rerun this "
        f"language: make demo-video LANG_ONLY={lang} (on a Mac: caffeinate -dimsu make "
        f"demo-video LANG_ONLY={lang}). To try the scene alone first: make demo-video "
        f"LANG_ONLY={lang} SCENES={scene} (writes a separate -scenes-{scene} file)."
    )


def output_names(stem: str) -> list[str]:
    return [f"{stem}.mp4", f"{stem}-subtitled.mp4", f"{stem}.srt", f"{stem}.vtt"]


def check_outputs(staging: Path, names: list[str], planned: float) -> None:
    """Every file is there and not empty; both videos have the planned length."""
    for name in names:
        path = staging / name
        if not path.is_file() or path.stat().st_size == 0:
            raise BuildFailedError(f"{name} was not written")
        if path.suffix == ".mp4" and abs(duration(path) - planned) > LENGTH_TOLERANCE:
            raise BuildFailedError(
                f"{name} is {duration(path):.1f} s long; the scenes add up to {planned:.1f} s"
            )


def publish(staging: Path, names: list[str], out_dir: Path) -> None:
    """Replace the previous files only now that the new ones passed the checks."""
    for name in names:
        os.replace(staging / name, out_dir / name)  # same folder tree: an atomic rename
    shutil.rmtree(staging, ignore_errors=True)


def ffmpeg_problems() -> list[str]:
    """What this ffmpeg lacks for the build (Homebrew and distribution builds differ)."""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return ["ffmpeg and ffprobe must be installed"]

    def listing(kind: str) -> str:
        argv = ["ffmpeg", "-hide_banner", kind]
        return subprocess.run(argv, capture_output=True, text=True, check=False).stdout  # noqa: S603

    filters, encoders = listing("-filters"), listing("-encoders")
    problems = []
    if not re.search(r"\bsubtitles\b", filters):
        problems.append(
            "no 'subtitles' filter (ffmpeg built without libass; on macOS use ffmpeg-full)"
        )
    if not re.search(r"\blibx264\b", encoders):
        problems.append("no libx264 encoder")
    for name in ("loudnorm", "tpad", "apad", "adelay"):
        if not re.search(rf"\b{name}\b", filters):
            problems.append(f"no '{name}' filter")
    return problems


def _hub_up() -> bool:
    try:
        return httpx.get(f"{BASE}/health", timeout=5.0).status_code == 200
    except httpx.HTTPError:
        return False


def _minutes(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def build_language(script: Script, scenes: list[int], out_dir: Path, *, stand_in: bool) -> float:
    work = WORK / script.lang
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    chosen = [s for s in script.scenes if s.id in scenes]
    print(f"[{script.lang}] narration ({'stand-in' if stand_in else script.voice})")
    voices = {s.id: narrate(script, s, work, stand_in=stand_in) for s in chosen}
    for n in voices.values():
        print(f"  scene {n.scene}: {n.seconds:5.1f} s  {n.source}")
    segments: list[Path] = []
    cues: list[subtitles.Cue] = []
    clock = 0.0
    with browser(script.lang, work) as rec:
        title = assemble.card_png(
            rec.card_page, script.title_card, work / "title.png", draft=not script.final
        )
        segments.append(assemble.still(title, script.title_card.seconds, work / "seg-00.mp4"))
        clock += script.title_card.seconds
        for scene in chosen:
            n = voices[scene.id]
            seg = work / f"seg-{scene.id:02d}.mp4"
            source = assemble.supplied(scene.id)
            if source or scene.supplied:
                if source:
                    assemble.supplied_segment(source, n.path, n.seconds, seg)
                    print(f"  scene {scene.id}: {source.name} (supplied by the presenter)")
                else:
                    card = assemble.card_png(rec.card_page, script.scene5_card, work / "scene5.png")
                    assemble.still(card, n.seconds + LEAD + TAIL, seg, voice=n.path)
                    print("  scene 5: title card (no demo-video-input/scene-5.*)")
                seconds = n.seconds + LEAD + TAIL
            else:
                started = time.monotonic()
                clip = record_scene(rec, script, scene, n.seconds)
                seconds = clip.seconds
                note = (
                    f", actions ran {clip.overrun:.1f} s past the voice"
                    if clip.overrun >= 0.05
                    else ""
                )
                print(
                    f"  scene {scene.id}: recorded {len(clip.frames)} frames, "
                    f"{seconds:.1f} s (in {time.monotonic() - started:.0f} s){note}"
                )
                check_overrun(script.lang, scene.id, clip.overrun)
                assemble.clip_segment(clip, n.path, seg)
            start_ms = round((clock + LEAD) * 1000)
            cues += subtitles.time_scene(
                scene.narration, start_ms, start_ms + round(n.seconds * 1000)
            )
            segments.append(seg)
            clock += seconds
        end = assemble.card_png(rec.card_page, script.end_card, work / "end.png")
        segments.append(assemble.still(end, script.end_card.seconds, work / "seg-99.mp4"))
        clock += script.end_card.seconds
    suffix = "" if len(chosen) == len(script.scenes) else "-scenes-" + "-".join(map(str, scenes))
    name = f"EGCS-GovHub-demo-{script.lang.upper()}{suffix}"
    # Written under a temporary folder first: a failed build never replaces a good video.
    staging = out_dir / f".incomplete-{name}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    stem = staging / name
    srt = stem.with_suffix(".srt")
    srt.write_text(subtitles.srt(cues), "utf-8")
    stem.with_suffix(".vtt").write_text(subtitles.vtt(cues), "utf-8")
    clean = assemble.join(segments, stem.with_suffix(".mp4"), work)
    assemble.burn(clean, srt, staging / f"{name}-subtitled.mp4")
    seconds = duration(clean)
    check_outputs(staging, output_names(name), clock)
    publish(staging, output_names(name), out_dir)
    return seconds


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="demo_video")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("voices", help="download and check the voice models (the only online step)")
    sub.add_parser("prepare", help="add the DEMO systems to the local hub's inventory")
    build = sub.add_parser("build", help="record and assemble the video")
    build.add_argument("--lang", nargs="+", choices=LANGS, default=list(LANGS))
    build.add_argument("--scenes", default="", help="e.g. 1 or 1,3 (default: all)")
    build.add_argument("--out", type=Path, default=OUTPUT)
    build.add_argument(
        "--stand-in-voice", action="store_true", help="silence instead of Piper (the smoke test)"
    )
    build.add_argument("--no-prepare", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "voices":
        for lang in LANGS:
            name = load(lang).voice
            print(f"{name}: {voice_config(name)['licence']}")
            download(name)
        print(f"Voices ready in {CACHE.relative_to(ROOT)}/ (hashes checked).")
        return 0
    if not _hub_up():
        print(f"The hub is not running at {BASE}: run make demo-all first.", file=sys.stderr)
        return 1
    if args.command == "prepare":
        from .prepare import prepare

        prepare()
        return 0

    scripts = [load(lang) for lang in args.lang]
    every = [s.id for s in scripts[0].scenes]
    scenes = [int(x) for x in args.scenes.split(",") if x.strip()] or every
    if unknown := set(scenes) - set(every):
        parser.error(f"no scene {sorted(unknown)}")
    if problems := ffmpeg_problems():
        print("ffmpeg: " + "; ".join(problems) + " (see docs/demo-video.md)", file=sys.stderr)
        return 1
    if not args.stand_in_voice:
        if not piper_binary():
            print(
                "Piper is not installed: see docs/demo-video.md (or --stand-in-voice).",
                file=sys.stderr,
            )
            return 1
        for script in scripts:
            if problems := verify(script.voice):
                print(
                    f"{script.voice}: {'; '.join(problems)}. Run make demo-video-voices.",
                    file=sys.stderr,
                )
                return 1
        version = subprocess.run(  # noqa: S603 - the Piper program found above
            [str(piper_binary()), "--version"], capture_output=True, text=True, check=False
        ).stdout.strip()
        print(f"Piper: {version or 'version unknown'} ({piper_binary()})")
        if not version.startswith("piper 1.9"):
            print("  note: docs/demo-video.md uses piper-tts 1.9.0; others may sound different")
    if 6 in scenes:
        from .prepare import open_findings

        have = open_findings()
        if have < len(scripts):
            print(
                f"Scene 6 decides one open finding per language; the reviewer has {have}. "
                "Run scripts/demo-review.sh (or make demo-all) first.",
                file=sys.stderr,
            )
            return 1
    if 4 in scenes and not args.no_prepare:
        from .prepare import prepare

        prepare()
    totals = {}
    for script in scripts:
        try:
            totals[script.lang] = build_language(
                script, scenes, args.out, stand_in=args.stand_in_voice
            )
        except BuildFailedError as failed:
            print(f"\nBUILD FAILED: {failed}", file=sys.stderr)
            print(
                f"The previous {script.lang.upper()} files in {args.out}/ were not replaced."
                + (f" Finished and replaced: {', '.join(totals).upper()}." if totals else ""),
                file=sys.stderr,
            )
            return 1
    print()
    for lang, seconds in totals.items():
        target = TARGET[0] <= seconds <= TARGET[1]
        note = "" if target or len(scenes) < len(every) else "  (outside the usual 3:00-4:30)"
        print(f"{lang.upper()}: {_minutes(seconds)} ({seconds:.1f} s){note}")
    print(f"Output in {args.out}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
