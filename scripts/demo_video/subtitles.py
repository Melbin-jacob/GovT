"""Subtitles from the script text, timed to each scene's audio (.srt and .vtt).

Each scene's narration is cut into cues of at most two lines of at most 42 characters
(a word longer than that gets a line of its own), breaking at sentence ends first. Cues
share the scene's audio in proportion to their length: the first starts when the voice
starts, the last ends when it ends, and no two overlap.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_CHARS = 42
MAX_LINES = 2


@dataclass(frozen=True)
class Cue:
    start_ms: int
    end_ms: int
    lines: tuple[str, ...]


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[\"'«A-ZÀ-Ý])", " ".join(text.split()))
    return [p for p in parts if p]


def wrap(text: str, width: int = MAX_CHARS) -> list[str]:
    """Greedy word wrap (a word longer than the width gets a line of its own)."""
    lines: list[str] = []
    for word in text.split():
        if lines and len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


_NO_LINE_START = {"»", ":", ";", "?", "!"}  # French spacing: these stay with the word before


def two_lines(text: str) -> tuple[str, ...] | None:
    """One cue's text on one line, or on two lines of similar length; None if it won't fit."""
    words = text.split()
    if len(text) <= MAX_CHARS:
        return (text,)
    best: tuple[int, tuple[str, str]] | None = None
    for i in range(1, len(words)):
        if words[i] in _NO_LINE_START:
            continue
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if len(a) <= MAX_CHARS and len(b) <= MAX_CHARS:
            score = max(len(a), len(b)) - (4 if a.endswith(",") else 0)
            if best is None or score < best[0]:
                best = (score, (a, b))
    return best[1] if best else None


def _split(sentence: str, parts: int) -> list[str]:
    """Words into `parts` groups of similar length, preferring breaks after a comma."""
    words = sentence.split()
    target = len(sentence) / parts
    groups: list[list[str]] = [[]]
    for i, word in enumerate(words):
        groups[-1].append(word)
        size = len(" ".join(groups[-1]))
        left = len(words) - i - 1
        if (
            len(groups) < parts
            and left
            and words[i + 1] not in _NO_LINE_START
            and (size >= target or (word.endswith(",") and size >= target * 0.7))
        ):
            groups.append([])
    return [" ".join(g) for g in groups if g]


def chunks(text: str) -> list[tuple[str, ...]]:
    """The cue texts for one scene: each sentence in as few balanced 2-line cues as fit."""
    out: list[tuple[str, ...]] = []
    for sentence in sentences(text):
        for parts in range(1, len(sentence.split()) + 1):
            cues = [two_lines(g) for g in _split(sentence, parts)]
            if all(cues):
                out += [c for c in cues if c]
                break
        else:  # a single word longer than a line: give it its own line
            out += [
                tuple(wrap(sentence)[i : i + MAX_LINES])
                for i in range(0, len(wrap(sentence)), MAX_LINES)
            ]
    return out


def time_scene(text: str, start_ms: int, end_ms: int) -> list[Cue]:
    """Cues for one scene, spread over [start_ms, end_ms] by length; no overlaps."""
    texts = chunks(text)
    if not texts or end_ms <= start_ms:
        return []
    weights = [sum(len(line) for line in t) + 8 for t in texts]  # +8: a short pause per cue
    total = sum(weights)
    cues = []
    done = 0
    for i, (lines, weight) in enumerate(zip(texts, weights, strict=True)):
        a = start_ms + round((end_ms - start_ms) * done / total)
        done += weight
        b = end_ms if i == len(texts) - 1 else start_ms + round((end_ms - start_ms) * done / total)
        cues.append(Cue(a, b, lines))
    return cues


def _stamp(ms: int, sep: str) -> str:
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def srt(cues: list[Cue]) -> str:
    blocks = [
        f"{i}\n{_stamp(c.start_ms, ',')} --> {_stamp(c.end_ms, ',')}\n" + "\n".join(c.lines)
        for i, c in enumerate(cues, 1)
    ]
    return "\n\n".join(blocks) + "\n"


def vtt(cues: list[Cue]) -> str:
    blocks = [
        f"{_stamp(c.start_ms, '.')} --> {_stamp(c.end_ms, '.')}\n" + "\n".join(c.lines)
        for c in cues
    ]
    return "WEBVTT\n\n" + "\n\n".join(blocks) + "\n"
