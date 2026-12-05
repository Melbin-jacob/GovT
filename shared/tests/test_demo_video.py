"""The demo video (Milestone 13): the scripts as data, the subtitles, the French
terminology and the guard that keeps the recording on the hub. The recording itself runs
only on request (`make demo-video`); the smoke test (scene 1, offline) runs when
DEMO_VIDEO_SMOKE=1 and the hub is up (`make demo-video-smoke`)."""

from __future__ import annotations

import itertools
import os
import re
import runpy
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


from demo_video import record, subtitles  # noqa: E402
from demo_video.guard import GuardError, allowed, hub_url, page_allowed  # noqa: E402
from demo_video.script import LANGS, SUPPLIED_SCENE, load, parse  # noqa: E402

LOCALES = ROOT / "services/control-centre/src/control_centre/locales"


def _strings(lang: str) -> set[str]:
    data = tomllib.loads((LOCALES / f"{lang}.toml").read_text("utf-8"))["strings"]
    return {v for v in data.values() if isinstance(v, str)}


# --- the scripts ---------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGS)
def test_script_parses_with_narration_and_actions(lang: str) -> None:
    script = load(lang)
    assert script.lang == lang and script.ui == lang
    assert [s.id for s in script.scenes] == list(range(1, 9))
    for scene in script.scenes:
        assert scene.title and len(scene.narration.split()) > 10, scene.id
        if scene.id == SUPPLIED_SCENE:
            assert scene.actions == []  # the presenter's own recording, or a title card
        else:
            assert scene.actions, f"scene {scene.id} has no screen actions"
    assert script.title_card.lines and script.end_card.lines and script.scene5_card.lines


def test_english_is_final_and_french_is_a_marked_draft() -> None:
    en, fr = load("en"), load("fr")
    assert en.final and en.voice == "en_US-ljspeech-high"
    assert not fr.final and "unverified" in fr.status and "translator review" in fr.status
    assert fr.title_card.draft_line  # the French title card says it is a draft
    text = (ROOT / "data/demo-video/script.fr.toml").read_text("utf-8")
    assert "UNVERIFIED, NEEDS TRANSLATOR REVIEW" in text.splitlines()[0]
    assert [s.id for s in en.scenes] == [s.id for s in fr.scenes]
    assert [[a.do for a in s.actions] for s in en.scenes] == [
        [a.do for a in s.actions] for s in fr.scenes
    ]


def test_the_english_narration_is_the_briefs_wording() -> None:
    en = load("en")
    assert en.scene(3).narration.startswith("Here are two versions of a fictional directive")
    assert "'should' became 'must'" in en.scene(3).narration
    assert en.scene(8).narration.endswith("Thank you for watching.")
    assert en.title_card.lines == [
        "Canadian AI Governance Hub: prototype demo, EGCS Group",
        "All data shown is fictional",
    ]


@pytest.mark.parametrize("lang", LANGS)
def test_action_labels_are_the_hubs_own_ui_strings(lang: str) -> None:
    """Every label, button and start label the actions use is a string of that language's
    UI (nav links as "<n>. <string>"), so the French run clicks through the French UI."""
    strings = _strings(lang)
    script = load(lang)
    for scene in script.scenes:
        for action in [*scene.setup, *scene.actions]:
            for key in ("label", "name", "start"):
                if key not in action.args:
                    continue
                text = str(action[key])
                bare = re.sub(r"^\d+\. ", "", text)
                languages = {"English", "Français"}  # the language switch shows both
                assert text in strings or bare in strings or text in languages, (
                    f"{lang} scene {scene.id}: {text!r} is not a {lang} UI string"
                )


def test_parse_refuses_bad_scripts() -> None:
    good = (ROOT / "data/demo-video/script.en.toml").read_text("utf-8")
    with pytest.raises(GuardError):
        parse(good.replace('path = "/en/review"', 'path = "https://example.com/"'))
    with pytest.raises(GuardError):
        parse(good.replace('path = "/en/review"', 'path = "//example.com/x"'))
    with pytest.raises(ValueError, match="unknown action"):
        parse(good.replace('do = "point"', 'do = "teleport"', 1))
    with pytest.raises(ValueError, match="no narration"):
        parse(re.sub(r'narration = """AI can draft.*?"""', 'narration = ""', good, flags=re.S))
    with pytest.raises(ValueError, match="no screen actions"):
        parse(re.sub(r"(id = 7\n.*?)actions = \[.*?\n\]", r"\1actions = []", good, flags=re.S))


# --- the guard -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8004/",
        "http://127.0.0.1:8004/en/review?x=1",
        "http://127.0.0.1:8004/static/hub.css",
    ],
)
def test_guard_allows_the_hub(url: str) -> None:
    assert allowed(url) and page_allowed(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8000/inventory",
        "http://127.0.0.1:8003/api/now/table/task",
        "http://localhost:8004/",
        "https://127.0.0.1:8004/",
        "http://127.0.0.1/",
        "http://127.0.0.1:8004@evil.example/",
        "http://user:pw@127.0.0.1:8004/",
        "http://127.0.0.1.nip.io:8004/",
        "https://dev00000.service-now.com/",
        "https://fonts.googleapis.com/css",
        "data:text/html,hi",
        "file:///etc/passwd",
        "http://[::1]:8004/",
        "http://127.0.0.1:80040/",
        "",
    ],
)
def test_guard_refuses_anything_else(url: str) -> None:
    assert not allowed(url)
    assert not page_allowed(url)


def test_guard_paths() -> None:
    assert hub_url("/fr/") == "http://127.0.0.1:8004/fr/"
    assert page_allowed("about:blank")  # the empty page before the first visit
    for bad in ("en/", "//evil.example/", "http://127.0.0.1:8004/", "\\\\evil", "@evil/"):
        with pytest.raises(GuardError):
            hub_url(bad)


# --- subtitles -------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGS)
def test_subtitle_cues_fit_two_lines_of_42(lang: str) -> None:
    for scene in load(lang).scenes:
        cues = subtitles.chunks(scene.narration)
        assert " ".join(" ".join(c) for c in cues).split() == scene.narration.split()
        for cue in cues:
            assert 1 <= len(cue) <= subtitles.MAX_LINES, cue
            assert all(len(line) <= subtitles.MAX_CHARS for line in cue), cue
            assert not any(line.split()[0] in {"»", ":", ";", "?", "!"} for line in cue)


@pytest.mark.parametrize("lang", LANGS)
def test_subtitle_timing_covers_each_audio_file_without_overlap(lang: str) -> None:
    clock, cues = 6000, []
    for scene in load(lang).scenes:
        voice_ms = 1000 * len(scene.narration) // 14 + 37  # any length, uneven on purpose
        start = clock + 1000
        scene_cues = subtitles.time_scene(scene.narration, start, start + voice_ms)
        assert scene_cues[0].start_ms == start  # the first cue starts with the voice
        assert scene_cues[-1].end_ms == start + voice_ms  # and the last ends with it
        for a, b in itertools.pairwise(scene_cues):
            assert a.end_ms == b.start_ms  # back to back: no gap, no overlap
        assert all(c.end_ms > c.start_ms for c in scene_cues)
        cues += scene_cues
        clock = start + voice_ms + 2200
    for a, b in itertools.pairwise(cues):
        assert a.end_ms <= b.start_ms
    srt, vtt = subtitles.srt(cues), subtitles.vtt(cues)
    stamps = re.findall(r"(\d\d:\d\d:\d\d,\d{3}) --> (\d\d:\d\d:\d\d,\d{3})", srt)
    assert len(stamps) == len(cues) and srt.startswith("1\n00:00:07,000 --> ")
    assert vtt.startswith("WEBVTT\n\n00:00:07.000 --> ")


def test_subtitle_stamps() -> None:
    cue = subtitles.Cue(3_723_004, 3_725_500, ("a", "b"))
    assert subtitles.srt([cue]) == "1\n01:02:03,004 --> 01:02:05,500\na\nb\n"
    assert subtitles.vtt([cue]) == "WEBVTT\n\n01:02:03.004 --> 01:02:05.500\na\nb\n"


# --- pacing ----------------------------------------------------------------------------


def test_pacing_fills_the_narration_and_absorbs_slow_pages() -> None:
    actions = load("en").scene(3).actions
    assert record.speed(actions, 60.0) == 1.0
    assert 0.45 <= record.speed(actions, 5.0) < 1.0
    first_pause = next(i for i, a in enumerate(actions) if a.do == "pause")
    roomy = record.pause_length(actions, first_pause, 30.0, 1.0)
    tight = record.pause_length(actions, first_pause, 8.0, 1.0)
    assert roomy > tight >= 0.3


# --- French terminology ----------------------------------------------------------------


def test_french_script_uses_the_terminology_list() -> None:
    """Strict for every term on the list (Official, Likely and Verify alike): where the
    English narration mentions a term, the French uses the listed French."""
    mod = runpy.run_path(str(ROOT / "scripts/terminology.py"))
    terms = mod["load_terms"]()
    corpus = list(mod["_video_texts"]())
    assert len(corpus) == 8 * 2 + 3
    for term in terms:
        term.decided = True  # check every term as if Official
    result = mod["check"](terms, corpus)
    assert result.failures == []
    used = {
        t.term_id
        for t in terms
        if any(r.search(mod["norm"](x.en)) for x in corpus for r in t.en_res)
    }
    assert {"T-015", "T-031", "T-032", "T-035", "T-036"} <= used  # the list covers these


# --- smoke test: scene 1 only, offline (on request) ------------------------------------


def _hub_up() -> bool:
    import httpx

    try:
        return httpx.get("http://127.0.0.1:8004/health", timeout=3.0).status_code == 200
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(
    os.environ.get("DEMO_VIDEO_SMOKE") != "1",
    reason="records the hub: set DEMO_VIDEO_SMOKE=1 (make demo-video-smoke)",
)
def test_smoke_scene_1_offline(tmp_path: Path) -> None:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg is not installed")
    if not _hub_up():
        pytest.skip("the hub is not running at http://127.0.0.1:8004 (make demo-all)")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "scripts")}
    for proxy in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(proxy, None)  # offline: nothing but the local hub
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "demo_video",
            "build",
            "--lang",
            "en",
            "--scenes",
            "1",
            "--stand-in-voice",
            "--out",
            str(tmp_path),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    stem = tmp_path / "EGCS-GovHub-demo-EN-scenes-1"
    for suffix in (".mp4", ".srt", ".vtt"):
        assert stem.with_suffix(suffix).is_file()
    assert (tmp_path / f"{stem.name}-subtitled.mp4").is_file()
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,width,height",
            "-of",
            "csv=p=0",
            str(stem.with_suffix(".mp4")),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "h264,1920,1080" in probe.stdout and "aac" in probe.stdout
    script = load("en")
    seconds = float(
        subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(stem.with_suffix(".mp4")),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    expected = script.title_card.seconds + script.end_card.seconds
    assert seconds > expected + len(script.scene(1).narration) / 15.0


# --- credits and the presenter's own material ------------------------------------------


def test_end_cards_credit_the_voice_and_its_data() -> None:
    """CC BY 4.0 (SIWIS, Hi-Fi TTS) requires attribution: the French end card gives it.
    LJ Speech is public domain; the English card credits it anyway, as a courtesy."""
    fr = " ".join(load("fr").end_card.credits)
    for needed in ("fr_FR-siwis-medium", "SIWIS", "10.7488/ds/1705", "Hi-Fi", "CC BY 4.0",
                   "creativecommons.org/licenses/by/4.0", "synthèse"):  # fmt: skip
        assert needed in fr, needed
    en = " ".join(load("en").end_card.credits)
    for needed in ("en_US-ljspeech-high", "LJ Speech", "public domain", "synthetic"):
        assert needed in en, needed
    voices = tomllib.loads((ROOT / "data/demo-video/voices.toml").read_text("utf-8"))["voice"]
    assert "CC BY 4.0" in voices["fr_FR-siwis-medium"]["licence"]
    assert "Public domain" in voices["en_US-ljspeech-high"]["licence"]


def test_presenter_clip_replaces_any_scene(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from demo_video import assemble, voice

    monkeypatch.setattr(assemble, "INPUT", tmp_path)
    monkeypatch.setattr(voice, "INPUT", tmp_path)
    assert assemble.supplied(3) is None
    (tmp_path / "scene-3.png").write_bytes(b"x")
    (tmp_path / "scene-3.mp4").write_bytes(b"x")
    assert assemble.supplied(3) == tmp_path / "scene-3.mp4"  # a video wins over a screenshot
    assert assemble.supplied(5) is None
    (tmp_path / "voice-2.m4a").write_bytes(b"x")
    assert voice.override(load("en").scene(2)) == tmp_path / "voice-2.m4a"
    assert voice.override(load("en").scene(1)) is None


# --- a bad build never replaces a good one ---------------------------------------------


def test_a_scene_far_past_its_voice_fails_the_build() -> None:
    from demo_video.__main__ import MAX_OVERRUN, BuildFailedError, check_overrun

    check_overrun("en", 8, 0.0)
    check_overrun("en", 8, MAX_OVERRUN)  # a little late is absorbed by the hold
    with pytest.raises(BuildFailedError) as failed:
        check_overrun("en", 8, 81.0)  # the Mac slept: never padded into the video
    message = str(failed.value)
    for needed in ("scene 8", "81.0 s", "LANG_ONLY=en", "SCENES=8", "caffeinate -dimsu"):
        assert needed in message, needed


def test_outputs_replace_the_previous_ones_only_after_the_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from demo_video import __main__ as build

    out, staging = tmp_path / "out", tmp_path / "out" / ".incomplete-X"
    staging.mkdir(parents=True)
    names = build.output_names("X")
    for name in names:
        (out / name).write_text("good")  # the previous build
        (staging / name).write_text("new")
    lengths = {"X.mp4": 191.4, "X-subtitled.mp4": 191.4}
    monkeypatch.setattr(build, "duration", lambda path: lengths[path.name])

    lengths["X-subtitled.mp4"] = 120.0  # e.g. cut short
    with pytest.raises(build.BuildFailedError, match=re.escape("X-subtitled.mp4 is 120.0 s")):
        build.check_outputs(staging, names, 191.2)
    (staging / "X.vtt").unlink()
    lengths["X-subtitled.mp4"] = 191.4
    with pytest.raises(build.BuildFailedError, match=re.escape("X.vtt was not written")):
        build.check_outputs(staging, names, 191.2)
    assert all((out / name).read_text() == "good" for name in names)

    (staging / "X.vtt").write_text("new")
    build.check_outputs(staging, names, 191.2)
    build.publish(staging, names, out)
    assert all((out / name).read_text() == "new" for name in names)
    assert not staging.exists()
