"""The recording never shows anything outside the hub at http://127.0.0.1:8004."""

from __future__ import annotations

from urllib.parse import urlsplit

HOST = "127.0.0.1"
PORT = 8004
BASE = f"http://{HOST}:{PORT}"


class GuardError(RuntimeError):
    """A URL outside the hub, or a script that would open one."""


def allowed(url: str) -> bool:
    """True only for http://127.0.0.1:8004/... (no other host, port, scheme or userinfo)."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "http"
        and parts.hostname == HOST
        and port == PORT
        and parts.username is None
        and parts.password is None
        and parts.netloc == f"{HOST}:{PORT}"
    )


def hub_url(path: str) -> str:
    """A path on the hub ('/en/review'); anything that could leave the hub is refused."""
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        raise GuardError(f"refused: {path!r} is not a path on the hub")
    url = BASE + path
    if not allowed(url):
        raise GuardError(f"refused: {url!r} is outside {BASE}")
    return url


def page_allowed(url: str) -> bool:
    """A page the browser may be on: the hub, or the empty page before the first visit."""
    return url == "about:blank" or allowed(url)
