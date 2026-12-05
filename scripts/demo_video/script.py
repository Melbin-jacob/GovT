"""The narration script as data: data/demo-video/script.<lang>.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .guard import GuardError, hub_url

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "data/demo-video"
LANGS = ("en", "fr")
SUPPLIED_SCENE = 5  # recorded by the presenter on a real ServiceNow instance

# action -> required keys (and optional ones)
ACTIONS: dict[str, tuple[set[str], set[str]]] = {
    "goto": ({"path"}, set()),
    "click": (set(), {"role", "name", "selector"}),
    "select": ({"label", "value"}, set()),
    "check": ({"label"}, set()),
    "fill": ({"label", "text"}, set()),
    "point": ({"selector"}, set()),
    "highlight": ({"selector"}, set()),
    "scroll": ({"selector"}, set()),
    "act_as": ({"user"}, set()),
    "open_finding": ({"start"}, set()),
    "pause": ({"seconds"}, set()),
}


@dataclass(frozen=True)
class Action:
    do: str
    args: dict[str, Any]

    def __getitem__(self, key: str) -> Any:
        return self.args[key]


@dataclass(frozen=True)
class Card:
    lines: list[str]
    seconds: float = 5.0
    draft_line: str = ""
    credits: list[str] = field(default_factory=list)  # small print (voice credits)


@dataclass(frozen=True)
class Scene:
    id: int
    title: str
    narration: str
    setup: list[Action] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)

    @property
    def supplied(self) -> bool:
        return self.id == SUPPLIED_SCENE


@dataclass(frozen=True)
class Script:
    lang: str
    status: str
    voice: str
    ui: str
    title_card: Card
    end_card: Card
    scene5_card: Card
    scenes: list[Scene]

    @property
    def final(self) -> bool:
        return self.status == "final"

    def scene(self, scene_id: int) -> Scene:
        return next(s for s in self.scenes if s.id == scene_id)


def _action(raw: dict[str, Any], where: str) -> Action:
    raw = dict(raw)
    do = raw.pop("do", None)
    if do not in ACTIONS:
        raise ValueError(f"{where}: unknown action {do!r}")
    required, optional = ACTIONS[do]
    missing = required - raw.keys()
    extra = raw.keys() - required - optional
    if missing or extra:
        raise ValueError(f"{where}: {do} needs {sorted(required)}, got {sorted(raw)}")
    if do == "click" and not ({"role", "name"} <= raw.keys() or "selector" in raw):
        raise ValueError(f"{where}: click needs role + name, or a selector")
    if do == "goto":
        hub_url(str(raw["path"]))  # refuses anything outside the hub
    if do == "pause" and not 0 < float(raw["seconds"]) <= 30:
        raise ValueError(f"{where}: pause must be 0-30 seconds")
    return Action(do, raw)


def _card(raw: dict[str, Any]) -> Card:
    return Card(
        [str(x) for x in raw["lines"]],
        float(raw.get("seconds", 5.0)),
        str(raw.get("draft_line", "")),
        [str(x) for x in raw.get("credits", [])],
    )


def parse(text: str, name: str = "script") -> Script:
    data = tomllib.loads(text)
    scenes = []
    for raw in data["scene"]:
        where = f"{name} scene {raw.get('id')}"
        narration = " ".join(str(raw.get("narration", "")).split())
        if not narration:
            raise ValueError(f"{where}: no narration")
        scenes.append(
            Scene(
                id=int(raw["id"]),
                title=str(raw["title"]),
                narration=narration,
                setup=[_action(a, f"{where} setup") for a in raw.get("setup", [])],
                actions=[_action(a, where) for a in raw.get("actions", [])],
            )
        )
    ids = [s.id for s in scenes]
    if ids != list(range(1, len(ids) + 1)):
        raise ValueError(f"{name}: scene ids must be 1..n in order, got {ids}")
    for scene in scenes:
        if not scene.supplied and not scene.actions:
            raise ValueError(f"{name} scene {scene.id}: no screen actions")
    return Script(
        lang=str(data["lang"]),
        status=str(data["status"]),
        voice=str(data["voice"]),
        ui=str(data["ui"]),
        title_card=_card(data["title_card"]),
        end_card=_card(data["end_card"]),
        scene5_card=_card(data["scene5_card"]),
        scenes=scenes,
    )


def load(lang: str, root: Path = SCRIPTS) -> Script:
    if lang not in LANGS:
        raise ValueError(f"unknown language {lang!r}")
    path = root / f"script.{lang}.toml"
    script = parse(path.read_text("utf-8"), path.name)
    if script.lang != lang:
        raise ValueError(f"{path.name}: lang is {script.lang!r}")
    return script


__all__ = ["ACTIONS", "Action", "Card", "GuardError", "Scene", "Script", "load", "parse"]
