"""Assembly with ffmpeg: title card, scenes in order, end card; loudness normalised;
1080p H.264 MP4, clean and with burned-in subtitles."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from .record import LEAD, TAIL, Clip
from .script import Card
from .voice import INPUT, duration, ffmpeg

FPS = 30
SIZE = (1920, 1080)
VIDEO = [
    "-c:v",
    "libx264",
    "-preset",
    "medium",
    "-crf",
    "18",
    "-pix_fmt",
    "yuv420p",
    "-r",
    str(FPS),
]
AUDIO = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
FIT = (
    f"scale={SIZE[0]}:{SIZE[1]}:force_original_aspect_ratio=decrease:flags=lanczos,"
    f"pad={SIZE[0]}:{SIZE[1]}:(ow-iw)/2:(oh-ih)/2:color=white,setsar=1,fps={FPS},"
    "format=yuv420p"
)
SUBTITLE_STYLE = (
    "FontName=DejaVu Sans,FontSize=12,PrimaryColour=&H00FFFFFF,"
    "BackColour=&H99000000,BorderStyle=4,Outline=1,Shadow=0,MarginV=16"
)

CARD_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; width: 1920px; height: 1080px; background: #ffffff; }}
body {{ display: flex; flex-direction: column; justify-content: center; align-items: center;
       font-family: "DejaVu Sans", "Helvetica Neue", Arial, sans-serif; color: #1a1a1a;
       text-align: center; }}
.bar {{ width: 160px; height: 10px; background: #26374a; margin-bottom: 56px; }}
.l0 {{ font-size: 64px; font-weight: 700; max-width: 1600px; line-height: 1.25; }}
.ln {{ font-size: 42px; margin-top: 36px; color: #333333; }}
.credits {{ margin-top: 64px; max-width: 1500px; font-size: 24px; line-height: 1.45;
            color: #444444; }}
.credits p {{ margin: 8px 0; }}
.draft {{ font-size: 36px; margin-top: 48px; padding: 12px 28px; border: 3px solid #a0522d;
          color: #8b3a0f; }}
</style></head><body><div class="bar"></div>{lines}</body></html>"""


def card_png(page: Any, card: Card, out: Path, *, draft: bool = False) -> Path:
    """Render a card (plain local HTML, no network) to a 1920x1080 PNG."""
    lines = "".join(
        f'<div class="{"l0" if i == 0 else "ln"}">{html.escape(line)}</div>'
        for i, line in enumerate(card.lines)
    )
    if draft and card.draft_line:
        lines += f'<div class="draft">{html.escape(card.draft_line)}</div>'
    if card.credits:
        credits = "".join(f"<p>{html.escape(c)}</p>" for c in card.credits)
        lines += f'<div class="credits">{credits}</div>'
    page.set_viewport_size({"width": SIZE[0], "height": SIZE[1]})
    page.set_content(CARD_HTML.format(lines=lines))
    page.screenshot(path=str(out))
    return out


def still(png: Path, seconds: float, out: Path, voice: Path | None = None) -> Path:
    """A still image as a segment, silent or with the narration starting at LEAD."""
    audio = ["-i", str(voice)] if voice else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    ffmpeg(
        "-loop",
        "1",
        "-framerate",
        str(FPS),
        "-i",
        str(png),
        *audio,
        "-filter_complex",
        f"[0:v]{FIT}[v];{_voice_filter(seconds)}",
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-t",
        f"{seconds:.3f}",
        *VIDEO,
        *AUDIO,
        str(out),
    )
    return out


def _voice_filter(seconds: float) -> str:
    delay = int(LEAD * 1000)
    return (
        f"[1:a]aresample=48000,aformat=channel_layouts=stereo,adelay={delay}:all=1,"
        f"apad=whole_dur={seconds:.3f}[a]"
    )


def clip_segment(clip: Clip, voice: Path, out: Path) -> Path:
    """The recorded frames (each shown until the next) with the scene's narration."""
    lines = ["ffconcat version 1.0"]
    frames = clip.frames
    for i, frame in enumerate(frames):
        start = 0.0 if i == 0 else frame.at
        end = frames[i + 1].at if i + 1 < len(frames) else clip.seconds
        lines += [f"file '{frame.path.resolve()}'", f"duration {max(end - start, 0.001):.4f}"]
    lines.append(f"file '{frames[-1].path.resolve()}'")
    listing = out.with_suffix(".ffconcat")
    listing.write_text("\n".join(lines) + "\n", "utf-8")
    ffmpeg(
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(listing),
        "-i",
        str(voice),
        "-filter_complex",
        f"[0:v]{FIT}[v];{_voice_filter(clip.seconds)}",
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-t",
        f"{clip.seconds:.3f}",
        *VIDEO,
        *AUDIO,
        str(out),
    )
    return out


def supplied(scene_id: int) -> Path | None:
    """The presenter's own clip or screenshot for a scene: demo-video-input/scene-<n>.*"""
    for ext in ("mov", "mp4", "png"):
        path = INPUT / f"scene-{scene_id}.{ext}"
        if path.is_file():
            return path
    return None


def supplied_segment(source: Path, voice: Path, voice_seconds: float, out: Path) -> Path:
    """The presenter's clip trimmed (or slowed) to the narration, or their screenshot with a
    slow pan. Nothing is blurred: the presenter checks their clip shows no secrets."""
    seconds = voice_seconds + LEAD + TAIL
    if source.suffix == ".png":
        pan = (
            f"scale=w='if(gt(a,16/9),-2,2208)':h='if(gt(a,16/9),1242,-2)':flags=lanczos,"
            f"crop=1920:1080:x='(iw-1920)*t/{seconds:.3f}':y='(ih-1080)*t/{seconds:.3f}',"
            f"setsar=1,fps={FPS},format=yuv420p"
        )
        ffmpeg(
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-i",
            str(source),
            "-i",
            str(voice),
            "-filter_complex",
            f"[0:v]{pan}[v];{_voice_filter(seconds)}",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-t",
            f"{seconds:.3f}",
            *VIDEO,
            *AUDIO,
            str(out),
        )
        return out
    length = duration(source)
    slow = max(1.0, seconds / length) if length > 0 else 1.0
    ffmpeg(
        "-i",
        str(source),
        "-i",
        str(voice),
        "-filter_complex",
        f"[0:v]setpts={slow:.4f}*PTS,{FIT},tpad=stop_mode=clone:stop_duration={seconds:.3f}[v];"
        f"{_voice_filter(seconds)}",
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-t",
        f"{seconds:.3f}",
        *VIDEO,
        *AUDIO,
        str(out),
    )
    return out


def join(segments: list[Path], out: Path, work: Path) -> Path:
    """Concatenate, then normalise the loudness of the whole track (EBU R128)."""
    listing = work / "segments.ffconcat"
    listing.write_text(
        "ffconcat version 1.0\n" + "".join(f"file '{s.resolve()}'\n" for s in segments), "utf-8"
    )
    joined = work / "joined.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined))
    ffmpeg(
        "-i",
        str(joined),
        "-c:v",
        "copy",
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
        *AUDIO,
        "-movflags",
        "+faststart",
        str(out),
    )
    joined.unlink()
    return out


def burn(video: Path, srt: Path, out: Path) -> Path:
    """The same video with the subtitles drawn in (libass)."""
    name = str(srt.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    ffmpeg(
        "-i",
        str(video),
        "-vf",
        f"subtitles='{name}':force_style='{SUBTITLE_STYLE}'",
        *VIDEO,
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(out),
    )
    return out
