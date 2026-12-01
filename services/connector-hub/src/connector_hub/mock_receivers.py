"""Mock notification receivers, for tests, CI and the demo only. Never for production.

- ``POST /hooks/{name}``: a webhook receiver. It checks the GovHub signature with the
  secret given at start (``--secret``) and records whether it was valid.
- ``POST /teams/{name}``: a Teams Workflows webhook stand-in (records the Adaptive Card).
- An SMTP relay on ``--smtp-port`` (plain SMTP, no STARTTLS: the mock only), recording each
  message.
- ``GET /__mock/received``, ``POST /__mock/reset``, ``GET /health``.
"""

from __future__ import annotations

import asyncio
import email
import email.policy
import json
import threading
import time
from typing import Any

from fastapi import FastAPI, Request

from connector_hub.notify import verify


class Store:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.items: list[dict[str, Any]] = []

    def add(self, item: dict[str, Any]) -> None:
        with self.lock:
            self.items.append(item)

    def all(self) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.items)

    def reset(self) -> None:
        with self.lock:
            self.items.clear()


def create_app(store: Store, secret: str) -> FastAPI:
    app = FastAPI(title="Mock notification receivers (demo and CI only)")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/hooks/{name}")
    async def hook(name: str, request: Request) -> dict[str, Any]:
        body = await request.body()
        signature = request.headers.get("X-GovHub-Signature", "")
        valid = bool(secret) and verify(secret, body, signature, int(time.time()))
        store.add({"kind": "webhook", "name": name, "signature_valid": valid,
                   "event": request.headers.get("X-GovHub-Event"),
                   "body": json.loads(body or b"{}")})  # fmt: skip
        return {"received": True}

    @app.post("/teams/{name}")
    async def teams(name: str, request: Request) -> dict[str, Any]:
        store.add({"kind": "teams", "name": name, "body": await request.json()})
        return {"received": True}

    @app.get("/__mock/received")
    def received(kind: str | None = None) -> list[dict[str, Any]]:
        return [i for i in store.all() if kind is None or i["kind"] == kind]

    @app.post("/__mock/reset")
    def reset() -> dict[str, bool]:
        store.reset()
        return {"reset": True}

    return app


async def _smtp_session(store: Store, reader: asyncio.StreamReader,
                        writer: asyncio.StreamWriter) -> None:  # fmt: skip
    """Just enough SMTP (RFC 5321) for one client: EHLO/HELO, MAIL, RCPT, DATA, RSET, QUIT."""

    async def say(line: str) -> None:
        writer.write(f"{line}\r\n".encode())
        await writer.drain()

    await say("220 mock-relay ESMTP (mock, demo and CI only)")
    sender, rcpts = "", list[str]()
    while True:
        raw = await reader.readline()
        if not raw:
            break
        command = raw.decode("utf-8", "replace").strip()
        verb = command[:4].upper()
        if verb in ("EHLO", "HELO"):
            await say("250 mock-relay")
        elif verb == "MAIL":
            sender, rcpts = command.split(":", 1)[1].strip(" <>"), []
            await say("250 OK")
        elif verb == "RCPT":
            rcpts.append(command.split(":", 1)[1].strip(" <>"))
            await say("250 OK")
        elif verb == "DATA":
            await say("354 End data with <CR><LF>.<CR><LF>")
            lines = []
            while (line := await reader.readline()) not in (b".\r\n", b".\n", b""):
                line = line[1:] if line.startswith(b"..") else line
                lines.append(line.replace(b"\r\n", b"\n"))  # SMTP's CRLF -> LF
            message = email.message_from_bytes(b"".join(lines), policy=email.policy.default)
            body = message.get_body(preferencelist=("plain",))
            store.add({"kind": "email", "from": sender, "to": rcpts,
                       "subject": str(message["Subject"]),
                       "body": body.get_content() if body is not None else ""})  # fmt: skip
            await say("250 OK: queued")
        elif verb == "RSET":
            sender, rcpts = "", []
            await say("250 OK")
        elif verb == "QUIT":
            await say("221 Bye")
            break
        else:
            await say("502 Command not implemented")
    writer.close()


def start_smtp(store: Store, host: str, port: int) -> threading.Thread:
    """Serve SMTP in a background thread (its own event loop)."""
    ready = threading.Event()

    def run() -> None:
        loop = asyncio.new_event_loop()

        async def main() -> None:
            server = await asyncio.start_server(lambda r, w: _smtp_session(store, r, w), host, port)
            ready.set()
            async with server:
                await server.serve_forever()

        loop.run_until_complete(main())

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    ready.wait(10)
    return thread
