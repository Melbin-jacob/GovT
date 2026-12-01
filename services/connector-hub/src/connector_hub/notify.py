"""Notifications: bilingual, logged, sent only from connector-hub, to allow-listed hosts.

Hub services post an event (a code and its parameters: IDs, codes, counts; never evidence
text, policy wording or model output). connector-hub stores it, makes one delivery per
matching subscription of that tenant, tries each at once and retries the rest from the
housekeeping job. Every attempt is logged (append-only).

Channels:

- **webhook**: JSON, signed with HMAC-SHA256 (``X-GovHub-Signature: t=<unix>,v1=<hex>`` over
  ``"<t>.<body>"``) with the secret named by the subscription (an environment variable
  ``NOTIFY_SECRET_<NAME>``, from a Kubernetes Secret); never sent unsigned.
- **teams**: a Microsoft Teams Workflows webhook, an Adaptive Card with both languages.
- **email**: through the configured SMTP relay (STARTTLS required), both languages in one
  message; the recipient's domain must be in ``NOTIFY_EMAIL_DOMAINS``.

Every destination host (webhook, Teams, the SMTP relay) must be in
``CONNECTOR_ALLOWED_HOSTS``; ``http://`` only with ``CONNECTOR_ALLOW_INSECURE_HTTP=1`` (mocks).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import smtplib
import ssl
import time
import tomllib
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from functools import lru_cache
from importlib.resources import files
from typing import Any, Final, Protocol
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from connector_hub.models import Delivery, DeliveryAttempt, Notification, Subscription

LANGS: Final = ("en", "fr")
EVENTS: Final = (
    "findings.created",
    "monitoring.breach",
    "rollout.proposed",
    "finding.past-due",
    "closure.proposed",
    "recheck.assigned",
    "recheck.disagreement",
    "test",
)
CHANNELS: Final = ("webhook", "email", "teams")
MAX_ATTEMPTS: Final = 5
_PARAM: Final = re.compile(r"^[\w.:/@()+-]{0,100}$")  # no spaces: never a sentence
_SECRET_NAME: Final = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_EMAIL: Final = re.compile(r"^[^@\s]{1,64}@([a-z0-9-]+(\.[a-z0-9-]+)+)$")


class NotifyError(ValueError):
    pass


# --- text ------------------------------------------------------------------------------


@lru_cache
def messages(lang: str) -> dict[str, str]:
    text = files("connector_hub").joinpath("locales", f"notifications.{lang}.toml")
    data = tomllib.loads(text.read_text("utf-8"))
    return {str(k): str(v) for k, v in data["messages"].items()}


def check_params(params: Mapping[str, Any]) -> dict[str, Any]:
    """IDs, codes and numbers only: a short value of safe characters, a number, or a list
    of those. Anything that could carry free text is refused."""
    out: dict[str, Any] = {}
    for key, value in params.items():
        if not re.fullmatch(r"[a-z_]{1,30}", key):
            raise NotifyError(f"parameter name {key!r} is not allowed")
        items = value if isinstance(value, list) else [value]
        if len(items) > 50:
            raise NotifyError(f"{key}: at most 50 values")
        for item in items:
            if isinstance(item, bool) or not (
                isinstance(item, int | float) or (isinstance(item, str) and _PARAM.match(item))
            ):
                raise NotifyError(f"{key}: only IDs, codes and numbers (no free text)")
        out[key] = value
    return out


def render(event: str, params: Mapping[str, Any], link: str) -> dict[str, dict[str, str]]:
    """{"en": {"title", "body"}, "fr": {...}}, from the locale files."""
    values = {
        k: ", ".join(map(str, v)) if isinstance(v, list) else str(v) for k, v in params.items()
    }
    out = {}
    for lang in LANGS:
        m = messages(lang)
        body = m[f"{event}.body"].format_map(_Missing(values))
        if link:
            body += "\n" + m["open"].format(link=link)
        out[lang] = {"title": m[f"{event}.title"].format_map(_Missing(values)), "body": body}
    return out


class _Missing(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return "-"


# --- configuration ---------------------------------------------------------------------


@dataclass(frozen=True)
class NotifyConfig:
    allowed_hosts: tuple[str, ...]
    allow_insecure_http: bool = False
    email_domains: tuple[str, ...] = ()
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_from: str = ""
    smtp_username: str = ""
    smtp_password: str = field(default="", repr=False)
    smtp_starttls: bool = True
    secrets: Mapping[str, str] = field(default_factory=dict, repr=False)

    def secret(self, name: str | None) -> str | None:
        return self.secrets.get((name or "").upper().replace("-", "_")) if name else None


def load_notify_config(env: Mapping[str, str] | None = None) -> NotifyConfig:
    env = dict(os.environ if env is None else env)

    def split(key: str) -> tuple[str, ...]:
        return tuple(h.strip().lower() for h in env.get(key, "").split(",") if h.strip())

    return NotifyConfig(
        allowed_hosts=split("CONNECTOR_ALLOWED_HOSTS"),
        allow_insecure_http=env.get("CONNECTOR_ALLOW_INSECURE_HTTP", "") in ("1", "true"),
        email_domains=split("NOTIFY_EMAIL_DOMAINS"),
        smtp_host=env.get("SMTP_HOST", ""),
        smtp_port=int(env.get("SMTP_PORT", "587") or 587),
        smtp_from=env.get("SMTP_FROM", ""),
        smtp_username=env.get("SMTP_USERNAME", ""),
        smtp_password=env.get("SMTP_PASSWORD", ""),
        # Plain SMTP only for the mock relay, and only with the insecure flag as well.
        smtp_starttls=env.get("SMTP_STARTTLS", "1") not in ("0", "false"),
        secrets={
            k.removeprefix("NOTIFY_SECRET_"): v
            for k, v in env.items()
            if k.startswith("NOTIFY_SECRET_") and v
        },
    )


def check_target(config: NotifyConfig, channel: str, target: str) -> str:
    """The destination (host, or the email's domain), after the allow-list checks."""
    if channel == "email":
        match = _EMAIL.match(target.strip().lower())
        if match is None:
            raise NotifyError("not an email address")
        domain = match.group(1)
        if domain not in config.email_domains:
            raise NotifyError(f"email domain {domain!r} is not in NOTIFY_EMAIL_DOMAINS")
        return domain
    parts = urlsplit(target)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("https", "http") or not host:
        raise NotifyError("not a URL")
    if parts.scheme == "http" and not config.allow_insecure_http:
        raise NotifyError("webhooks must use https")
    if host not in config.allowed_hosts:
        raise NotifyError(f"host {host!r} is not in CONNECTOR_ALLOWED_HOSTS")
    return host


# --- payloads and signing --------------------------------------------------------------


def webhook_body(note: Notification, text: dict[str, dict[str, str]], delivery_id: str) -> bytes:
    body = {
        "id": note.id,
        "delivery": delivery_id,
        "event": note.event,
        "tenant": note.tenant,
        "occurred_at": note.created_at.isoformat(),
        "params": note.params,
        "link": note.link,
        "text": text,
    }
    return json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")


def sign(secret: str, body: bytes, timestamp: int) -> str:
    mac = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"


def verify(secret: str, body: bytes, header: str, now: int, tolerance: int = 300) -> bool:
    """What a receiver does (documented for subscribers; used by the mock and tests)."""
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    try:
        timestamp = int(parts["t"])
    except (KeyError, ValueError):
        return False
    expected = sign(secret, body, timestamp)
    return abs(now - timestamp) <= tolerance and hmac.compare_digest(expected, header)


def teams_card(text: dict[str, dict[str, str]], link: str, demo: bool) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    for lang in LANGS:
        blocks += [
            {
                "type": "TextBlock",
                "text": text[lang]["title"],
                "weight": "Bolder",
                "wrap": True,
                "size": "Medium",
            },
            {"type": "TextBlock", "text": text[lang]["body"], "wrap": True},
        ]
    if demo:
        blocks.append(
            {
                "type": "TextBlock",
                "text": f"{messages('en')['demo']} / {messages('fr')['demo']}",
                "isSubtle": True,
                "wrap": True,
            }
        )
    card: dict[str, Any] = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": blocks,
    }
    if link:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Open / Ouvrir", "url": link}]
    return {
        "type": "message",
        "attachments": [
            {"contentType": "application/vnd.microsoft.card.adaptive", "content": card}
        ],
    }


def email_message(
    config: NotifyConfig, to: str, text: dict[str, dict[str, str]], demo: bool
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"[{messages('en')['prefix']}] {text['en']['title']} / {text['fr']['title']}"
    msg["From"] = config.smtp_from
    msg["To"] = to
    parts = [
        f"{text['en']['title']}\n\n{text['en']['body']}",
        f"{text['fr']['title']}\n\n{text['fr']['body']}",
    ]
    if demo:
        parts.append(f"{messages('en')['demo']} / {messages('fr')['demo']}")
    msg.set_content("\n\n---\n\n".join(parts))
    return msg


# --- sending ---------------------------------------------------------------------------


class Transport(Protocol):
    def post(self, url: str, body: bytes, headers: dict[str, str]) -> int: ...

    def send_mail(self, config: NotifyConfig, message: EmailMessage) -> None: ...


class LiveTransport:
    """httpx (no redirects: never leave the allow-listed host) and smtplib (STARTTLS)."""

    def __init__(self, http: httpx.Client | None = None) -> None:
        self.http = http or httpx.Client(timeout=15.0, follow_redirects=False)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> int:
        return self.http.post(url, content=body, headers=headers).status_code

    def send_mail(self, config: NotifyConfig, message: EmailMessage) -> None:
        with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=15) as smtp:
            if config.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if config.smtp_username:
                smtp.login(config.smtp_username, config.smtp_password)
            smtp.send_message(message)


def attempt(
    session: Session,
    config: NotifyConfig,
    transport: Transport,
    delivery: Delivery,
    *,
    demo: bool,
    now: datetime | None = None,
) -> str:
    """Try one delivery once; record the attempt; schedule a retry or give up."""
    now = now or datetime.now(UTC)
    note = session.get(Notification, delivery.notification_id)
    sub = session.get(Subscription, delivery.subscription_id)
    destination, result = "-", "error"
    try:
        if note is None or sub is None or not sub.active:
            raise NotifyError("subscription gone")
        destination = check_target(config, sub.channel, sub.target)
        text = render(note.event, note.params, note.link)
        if sub.channel == "email":
            if not config.smtp_host or not config.smtp_from:
                raise NotifyError("no SMTP relay configured")
            check_target(config, "webhook", f"https://{config.smtp_host}/")  # relay allow-listed
            if not config.smtp_starttls and not config.allow_insecure_http:
                raise NotifyError("SMTP without STARTTLS is only for the mock relay")
            transport.send_mail(config, email_message(config, sub.target, text, demo))
            result = "sent"
        else:
            if sub.channel == "webhook":
                secret = config.secret(sub.secret_name)
                if not secret:
                    raise NotifyError("no signing secret: never sent unsigned")
                body = webhook_body(note, text, delivery.id)
                headers = {
                    "Content-Type": "application/json",
                    "X-GovHub-Event": note.event,
                    "X-GovHub-Delivery": delivery.id,
                    "X-GovHub-Signature": sign(secret, body, int(time.time())),
                }
            else:
                body = json.dumps(teams_card(text, note.link, demo), ensure_ascii=False).encode()
                headers = {"Content-Type": "application/json"}
            status = transport.post(sub.target, body, headers)
            result = "sent" if 200 <= status < 300 else f"http-{status}"
    except NotifyError as exc:
        result = "refused-" + re.sub(r"[^a-z]+", "-", str(exc).lower()).strip("-")[:50]
    except (httpx.HTTPError, smtplib.SMTPException, OSError) as exc:
        result = f"error-{exc.__class__.__name__}"[:60]
    delivery.attempts += 1
    delivery.last_result = result[:60]
    if result == "sent":
        delivery.status, delivery.sent_at = "sent", now
    elif result.startswith("refused-") or delivery.attempts >= MAX_ATTEMPTS:
        delivery.status = "failed"
    else:
        delivery.next_attempt_at = now + timedelta(minutes=5 * 2**delivery.attempts)
    session.add(
        DeliveryAttempt(
            tenant=delivery.tenant,
            delivery_id=delivery.id,
            channel=delivery.channel,
            destination=destination[:255],
            result=result[:60],
            at=now,
        )
    )
    session.flush()
    return result


def enqueue(
    session: Session,
    *,
    tenant: str,
    event: str,
    params: Mapping[str, Any],
    link: str,
    by: str,
    now: datetime | None = None,
) -> tuple[Notification, list[Delivery]]:
    if event not in EVENTS:
        raise NotifyError(f"unknown event {event!r}")
    now = now or datetime.now(UTC)
    note = Notification(
        id=str(uuid.uuid4()),
        tenant=tenant,
        event=event,
        params=check_params(params),
        link=link[:300],
        created_by=by[:128],
        created_at=now,
    )
    session.add(note)
    subs = session.scalars(
        select(Subscription).where(Subscription.tenant == tenant, Subscription.active)
    )
    deliveries = [
        Delivery(
            id=str(uuid.uuid4()),
            tenant=tenant,
            notification_id=note.id,
            subscription_id=s.id,
            channel=s.channel,
            status="pending",
            attempts=0,
            next_attempt_at=now,
            last_result="",
        )
        for s in subs
        if "*" in s.events or event in s.events
    ]
    session.add_all(deliveries)
    session.flush()
    return note, deliveries


def due(session: Session, now: datetime | None = None) -> list[Delivery]:
    now = now or datetime.now(UTC)
    return list(
        session.scalars(
            select(Delivery).where(Delivery.status == "pending", Delivery.next_attempt_at <= now)
        )
    )


def subscribe(
    session: Session,
    config: NotifyConfig,
    *,
    tenant: str,
    channel: str,
    target: str,
    events: list[str],
    secret_name: str | None,
    by: str,
) -> Subscription:
    if channel not in CHANNELS:
        raise NotifyError(f"channel must be one of {CHANNELS}")
    unknown = [e for e in events if e != "*" and e not in EVENTS]
    if not events or unknown:
        raise NotifyError(f"unknown or no events {unknown}")
    check_target(config, channel, target)
    if channel == "webhook":
        if not secret_name or not _SECRET_NAME.match(secret_name):
            raise NotifyError("a webhook needs a secret_name (lowercase letters, digits, -)")
        if not config.secret(secret_name):
            raise NotifyError(f"no NOTIFY_SECRET_{secret_name.upper().replace('-', '_')} is set")
    elif secret_name:
        raise NotifyError("only webhooks are signed")
    sub = Subscription(
        id=str(uuid.uuid4()),
        tenant=tenant,
        channel=channel,
        target=target.strip(),
        events=sorted(set(events)),
        secret_name=secret_name,
        active=True,
        created_by=by[:128],
        created_at=datetime.now(UTC),
    )
    session.add(sub)
    session.flush()
    return sub


def subscription_view(sub: Subscription) -> dict[str, Any]:
    return {
        "id": sub.id,
        "tenant": sub.tenant,
        "channel": sub.channel,
        "target": sub.target,
        "events": sub.events,
        "secret_name": sub.secret_name,
        "active": sub.active,
        "created_by": sub.created_by,
        "created_at": sub.created_at.isoformat(),
    }


Clock = Callable[[], datetime]
