"""Screen recording of the hub, timed to the narration (Playwright + Chromium screencast).

1920x1080 frames (a 1670x939 window at 115% zoom), a visible cursor that moves slowly and
pulses on every click, and actions paced to fit inside each scene's narration (the last
frame is held if they finish early). The browser may reach http://127.0.0.1:8004 only:
every other request is blocked, and the recording stops if the page ever leaves the hub.
"""

from __future__ import annotations

import base64
import math
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .guard import BASE, GuardError, hub_url, page_allowed
from .script import Action, Scene, Script

VIEWPORT = {"width": 1670, "height": 939}
ZOOM = 1920 / 1670  # device scale: about 115%, and 1920x1080 frames
LEAD = 0.8  # seconds of picture before the voice starts
TAIL = 1.4  # and after it ends

# Seconds each action takes at its natural pace (pauses scale; the rest is movement).
NOMINAL = {
    "goto": 1.5,
    "click": 2.2,
    "select": 2.2,
    "check": 1.6,
    "point": 1.4,
    "highlight": 2.4,
    "scroll": 1.6,
    "open_finding": 5.5,
    "act_as": 2.0,
}

CURSOR_JS = """
(() => {
  const KEY = "demo-video-cursor";
  let pos = {x: 835, y: 470};
  try { pos = JSON.parse(sessionStorage.getItem(KEY)) || pos; } catch (e) {}
  function make() {
    if (document.getElementById("demo-video-cursor")) return;
    const c = document.createElement("div");
    c.id = "demo-video-cursor";
    c.setAttribute("aria-hidden", "true");
    const s = c.style;
    s.position = "fixed"; s.zIndex = "2147483647"; s.pointerEvents = "none";
    s.width = "22px"; s.height = "22px"; s.marginLeft = "-11px"; s.marginTop = "-11px";
    s.borderRadius = "50%"; s.background = "rgba(255, 196, 0, 0.55)";
    s.border = "2px solid #1a1a1a"; s.boxShadow = "0 0 0 2px #ffffff";
    s.left = pos.x + "px"; s.top = pos.y + "px";
    document.documentElement.appendChild(c);
  }
  function move(e) {
    pos = {x: e.clientX, y: e.clientY};
    try { sessionStorage.setItem(KEY, JSON.stringify(pos)); } catch (err) {}
    const c = document.getElementById("demo-video-cursor");
    if (c) { c.style.left = pos.x + "px"; c.style.top = pos.y + "px"; }
  }
  function pulse(e) {
    const r = document.createElement("div");
    r.setAttribute("aria-hidden", "true");
    const s = r.style;
    s.position = "fixed"; s.zIndex = "2147483646"; s.pointerEvents = "none";
    s.left = e.clientX + "px"; s.top = e.clientY + "px";
    s.width = "60px"; s.height = "60px"; s.marginLeft = "-30px"; s.marginTop = "-30px";
    s.borderRadius = "50%"; s.border = "4px solid #d4351c";
    document.documentElement.appendChild(r);
    r.animate([{transform: "scale(0.3)", opacity: 1}, {transform: "scale(1.4)", opacity: 0}],
              {duration: 700, easing: "ease-out"}).onfinish = () => r.remove();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", make);
  else make();
  window.addEventListener("mousemove", move, true);
  window.addEventListener("mousedown", pulse, true);
})();
"""

AIM_JS = """
(el) => {
  const hits = (x, y) => {
    const e = document.elementFromPoint(x, y);
    return e && (e === el || el.contains(e));
  };
  for (const r of el.getClientRects()) {
    if (r.width < 1 || r.height < 1) continue;
    const x = r.left + Math.min(r.width / 2, 60), y = r.top + Math.min(r.height / 2, 24);
    if (hits(x, y)) return [x, y];
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    if (hits(cx, cy)) return [cx, cy];
  }
  return null;
}
"""

HIGHLIGHT_JS = """
(el) => {
  document.querySelectorAll("[data-demo-video-highlight]").forEach((e) => {
    e.style.outline = ""; e.style.outlineOffset = "";
    e.removeAttribute("data-demo-video-highlight");
  });
  el.setAttribute("data-demo-video-highlight", "");
  el.style.outline = "4px solid #d4351c";
  el.style.outlineOffset = "4px";
}
"""


@dataclass
class Frame:
    at: float  # seconds since the scene started
    path: Path


@dataclass
class Clip:
    scene: int
    frames: list[Frame]
    seconds: float  # the segment length (picture), the voice starts at LEAD
    overrun: float = 0.0  # seconds the actions ran past the narration (0 when they fit)


@dataclass
class Recorder:
    page: Any
    cdp: Any
    work: Path
    card_page: Any = None  # a separate page for the title cards (local HTML, no network)
    blocked: list[str] = field(default_factory=list)
    x: float = 835.0
    y: float = 470.0
    _frames: list[tuple[float, bytes]] = field(default_factory=list)
    _recording: bool = False

    # --- capture -------------------------------------------------------------------

    def _on_frame(self, event: dict[str, Any]) -> None:
        self.cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
        if self._recording:
            stamp = float(event["metadata"].get("timestamp", 0.0))
            self._frames.append((stamp, base64.b64decode(event["data"])))

    def start(self) -> float:
        self._frames.clear()
        self._recording = True
        self.cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 92, "maxWidth": 1920, "maxHeight": 1080},
        )
        self.wait(0.15)
        # Force a first frame even on a still page: nudge the cursor where it already is.
        self.page.mouse.move(self.x + 1, self.y)
        self.page.mouse.move(self.x, self.y)
        return self.now()

    def stop(self, scene: int, t0: float, seconds: float, overrun: float) -> Clip:
        self.wait(0.2)
        self.cdp.send("Page.stopScreencast")
        self._recording = False
        folder = self.work / f"frames-{scene}"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.jpg"):
            old.unlink()
        frames = []
        for i, (stamp, data) in enumerate(self._frames):
            path = folder / f"{i:06d}.jpg"
            path.write_bytes(data)
            frames.append(Frame(max(0.0, stamp - t0), path))
        if not frames:
            raise SystemExit(f"scene {scene}: no frames were captured")
        return Clip(scene, frames, seconds, overrun)

    def now(self) -> float:
        return time.time()  # the screencast stamps frames with this machine's wall clock

    def wait(self, seconds: float) -> None:
        if seconds > 0:
            self.page.wait_for_timeout(seconds * 1000)  # keeps frames flowing (not sleep)

    # --- guard ---------------------------------------------------------------------

    def check_page(self) -> None:
        if not page_allowed(self.page.url):
            raise GuardError(
                f"refused: the browser left the hub ({self.page.url!r}); recording stopped"
            )
        if self.blocked:
            raise GuardError(f"refused: the page tried to reach {self.blocked[0]!r}")

    # --- movement ------------------------------------------------------------------

    def move_to(self, x: float, y: float, seconds: float = 0.8) -> None:
        """A slow, eased move that takes `seconds` of wall-clock time."""
        x0, y0 = self.x, self.y
        if math.hypot(x - x0, y - y0) < 2:
            return
        start = time.monotonic()
        while True:
            t = min(1.0, (time.monotonic() - start) / max(seconds, 0.05))
            ease = 0.5 - math.cos(math.pi * t) / 2
            self.page.mouse.move(x0 + (x - x0) * ease, y0 + (y - y0) * ease)
            if t >= 1.0:
                break
            self.wait(1 / 40)
        self.x, self.y = x, y

    def _scroll_into_view(self, locator: Any, settle: float = 0.6) -> None:
        """Scroll smoothly, then wait until the element stops moving (max 3 s)."""
        locator.evaluate("(el) => el.scrollIntoView({behavior: 'smooth', block: 'center'})")
        self.wait(settle)
        last = locator.bounding_box()
        for _ in range(30):
            self.wait(0.1)
            box = locator.bounding_box()
            if box == last:
                return
            last = box

    def _aim(self, locator: Any) -> tuple[float, float]:
        """A point that really hits the element: the middle of its first line box (a link
        that wraps over two lines has empty space in the middle of its bounding box)."""
        box = locator.bounding_box()
        if box is None or box["y"] < 0 or box["y"] + box["height"] > VIEWPORT["height"]:
            self._scroll_into_view(locator)
        point = locator.evaluate(AIM_JS)
        if point is None:
            raise SystemExit("element has no visible point to click")
        return float(point[0]), float(point[1])

    def move_onto(self, locator: Any, seconds: float = 0.8) -> None:
        locator.wait_for(state="visible", timeout=15_000)
        self.move_to(*self._aim(locator), seconds)
        x, y = self._aim(locator)  # the page may have moved meanwhile: re-aim
        if math.hypot(x - self.x, y - self.y) > 3:
            self.move_to(x, y, 0.25)

    def click_on(self, locator: Any, seconds: float = 0.8) -> None:
        href = locator.get_attribute("href") if locator.evaluate("e => e.tagName") == "A" else None
        self.move_onto(locator, seconds)
        self.wait(0.15)
        self.page.mouse.down()
        self.wait(0.08)
        self.page.mouse.up()
        if href and href.startswith("/") and not href.startswith("//"):
            path = href.split("#")[0]
            self.page.wait_for_url(lambda url: url.split("#")[0].endswith(path), timeout=20_000)
        else:
            self.wait(0.3)  # a form button may start a navigation
        self.page.wait_for_load_state("load")
        self.check_page()
        self.page.mouse.move(self.x, self.y)  # redraw the cursor on a new page

    # --- actions -------------------------------------------------------------------

    def locate(self, action: Action) -> Any:
        if "selector" in action.args:
            return self.page.locator(action["selector"]).first
        return self.page.get_by_role(action["role"], name=action["name"], exact=True).first

    def run(self, action: Action, scale: float, ui: str) -> None:
        page, do = self.page, action.do
        move = 0.9 * scale
        if do == "pause":
            self.wait(float(action["seconds"]) * scale)
        elif do == "goto":
            page.goto(hub_url(action["path"]))
            page.wait_for_load_state("load")
            self.check_page()
            page.mouse.move(self.x, self.y)
            self.wait(0.6 * scale)
        elif do == "click":
            self.click_on(self.locate(action), move)
        elif do == "select":
            field_ = page.get_by_label(action["label"], exact=True)
            self.move_onto(field_, move)
            self.wait(0.3 * scale)
            field_.select_option(str(action["value"]))
            self.wait(0.5 * scale)
        elif do == "check":
            self.move_onto(page.get_by_label(action["label"], exact=True), move)
            page.get_by_label(action["label"], exact=True).check()
            self.wait(0.3 * scale)
        elif do == "fill":
            field_ = page.get_by_label(action["label"], exact=True)
            self.click_on(field_, move)
            text = str(action["text"])
            delay = max(25.0, min(90.0, 1000 * 0.06 * scale))
            if field_.get_attribute("type") == "date":
                field_.fill(text)  # a date picker takes the whole value at once
            else:
                page.keyboard.type(text, delay=delay)
        elif do == "point":
            self.move_onto(self.page.locator(action["selector"]).first, move)
            self.wait(0.3 * scale)
        elif do == "highlight":
            locator = self.page.locator(action["selector"]).first
            locator.wait_for(state="visible", timeout=15_000)
            self._scroll_into_view(locator, 0.7 * scale)
            locator.evaluate(HIGHLIGHT_JS)
            self.move_onto(locator, move)
        elif do == "scroll":
            locator = self.page.locator(action["selector"]).first
            locator.wait_for(state="visible", timeout=15_000)
            self._scroll_into_view(locator, 1.0 * scale)
        elif do == "open_finding":
            self.open_finding(str(action["start"]), move)
        elif do == "act_as":
            self.act_as(str(action["user"]), ui)
        self.check_page()

    def open_finding(self, start: str, move: float) -> None:
        rows = self.page.locator("table[data-table=queue] tbody tr")
        rows.first.wait_for(state="visible", timeout=15_000)
        for i in range(rows.count()):
            row = rows.nth(i)
            if row.locator("td[data-state]").get_attribute("data-state") == "open":
                self.click_on(row.locator("a").first, move)
                break
        else:
            raise SystemExit(
                "no open finding in the review queue: run scripts/demo-review.sh "
                "(each video run decides one finding per language)"
            )
        self.wait(0.8)
        self.click_on(self.page.get_by_role("button", name=start, exact=True), move)

    def act_as(self, user: str, ui: str) -> None:
        """Demo mode only: sign in as a fictional person (off camera, in `setup`)."""
        page = self.page
        page.goto(hub_url(f"/{ui}/sign-in"))
        self.check_page()
        page.locator("#user").select_option(user)
        page.locator("form button[type=submit]").first.click()
        page.wait_for_load_state("load")
        self.check_page()
        if page.locator(f'[data-user="{user}"]').count() == 0:
            raise SystemExit(f"could not act as {user}: is the hub in demo mode (make demo-all)?")


def nominal(action: Action) -> float:
    if action.do == "pause":
        return float(action["seconds"])
    if action.do == "fill":
        return 2.0 + 0.07 * len(str(action["text"]))
    return NOMINAL[action.do]


def speed(actions: list[Action], window: float) -> float:
    """How fast the movements run: 1.0 when everything fits in the narration, else
    compressed (down to 45%)."""
    total = sum(nominal(a) for a in actions)
    return 1.0 if total <= window else max(0.45, window / total)


def pause_length(actions: list[Action], i: int, left: float, factor: float) -> float:
    """Pause i's share of the time left: what the remaining movements don't need, split
    between the remaining pauses by their nominal length. Recomputed at every pause, so a
    slow page load is absorbed by the pauses after it."""
    rest = actions[i:]
    pauses = sum(float(a["seconds"]) for a in rest if a.do == "pause")
    moves = sum(nominal(a) for a in rest if a.do != "pause") * factor
    share = float(actions[i]["seconds"]) / pauses if pauses else 0.0
    return max(0.3, (left - moves) * share)


@contextmanager
def browser(lang: str, work: Path) -> Iterator[Recorder]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        chromium = pw.chromium.launch()
        context = chromium.new_context(
            viewport=VIEWPORT,
            device_scale_factor=ZOOM,
            locale="fr-CA" if lang == "fr" else "en-CA",
            base_url=BASE,
            service_workers="block",
            accept_downloads=False,
        )
        context.add_init_script(CURSOR_JS)
        page = context.new_page()
        cdp = context.new_cdp_session(page)
        rec = Recorder(page=page, cdp=cdp, work=work)

        def route(r: Any) -> None:
            from .guard import allowed

            if allowed(r.request.url):
                r.continue_()
            else:
                rec.blocked.append(r.request.url)
                r.abort("blockedbyclient")

        context.route("**/*", route)
        cdp.on("Page.screencastFrame", rec._on_frame)
        cards = chromium.new_context(viewport={"width": 1920, "height": 1080})
        cards.route("**/*", lambda r: r.abort("blockedbyclient"))  # cards load nothing
        rec.card_page = cards.new_page()
        try:
            yield rec
        finally:
            cards.close()
            context.close()
            chromium.close()


def record_scene(rec: Recorder, script: Script, scene: Scene, voice_seconds: float) -> Clip:
    """Run the setup off camera, then the actions on camera, paced to end with the voice."""
    for action in scene.setup:
        rec.run(action, 1.0, script.ui)
    rec.page.mouse.move(rec.x, rec.y)
    budget = voice_seconds + LEAD * 0.5  # the actions end as the voice ends
    factor = speed(scene.actions, budget)
    t0 = rec.start()
    rec.wait(LEAD * 0.5)
    for i, action in enumerate(scene.actions):
        if action.do == "pause":
            left = LEAD * 0.5 + budget - (rec.now() - t0)
            rec.wait(pause_length(scene.actions, i, left, factor))
        else:
            rec.run(action, factor, script.ui)
    elapsed = rec.now() - t0
    seconds = voice_seconds + LEAD + TAIL
    overrun = max(0.0, elapsed - (voice_seconds + LEAD))
    if overrun > 0:
        seconds = elapsed + TAIL  # the voice is padded with silence instead of cutting
    rec.wait(seconds - (rec.now() - t0))  # hold the last frame
    return rec.stop(scene.id, t0, seconds, overrun)
