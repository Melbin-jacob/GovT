"""Notification endpoints (see notify.py): events from hub services, retries from the
housekeeping job, subscriptions managed by each tenant's tenant-admin, and the log."""

from __future__ import annotations

import os
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from connector_hub import notify
from connector_hub.config import get_settings
from connector_hub.db import get_session
from connector_hub.models import ACCESS_LOG, Delivery, DeliveryAttempt, Notification, Subscription
from govhub_shared import accesslog, tenancy
from govhub_shared.auth import AUDITOR, GOVERNANCE_OFFICER, TENANT_ADMIN, Principal
from govhub_shared.auth.web import principal, require, require_in_tenant

SERVICE: Final = "connector-hub"
EMITTERS: Final = ("review-desk", "control-centre-service", "assessment-engine", "rulebook")
router = APIRouter(tags=["notifications"])


def visible(who: Principal | None) -> frozenset[str] | None:
    return tenancy.visible(who, TENANT_ADMIN, AUDITOR)


scoped_session = tenancy.tenant_session(get_session, visible)
ReadSession = Annotated[Session, Depends(scoped_session)]
Emitter = Annotated[Principal, Depends(require(services=EMITTERS))]
Deliverer = Annotated[
    Principal, Depends(require(GOVERNANCE_OFFICER, services=("control-centre-service",)))
]
PrincipalDep = Annotated[Principal, Depends(principal)]


def get_notify_config() -> notify.NotifyConfig:
    """Overridden in tests (environment: CONNECTOR_ALLOWED_HOSTS, SMTP_*, NOTIFY_*)."""
    return notify.load_notify_config()


def get_transport() -> notify.Transport:
    return notify.LiveTransport()


Config = Annotated[notify.NotifyConfig, Depends(get_notify_config)]
TransportDep = Annotated[notify.Transport, Depends(get_transport)]


def _demo() -> bool:
    return os.environ.get("NOTIFY_DEMO", "") in ("1", "true")


class EventBody(BaseModel):
    tenant: str = Field(min_length=1, max_length=100)
    event: str
    params: dict[str, Any] = Field(default_factory=dict)
    link_path: str = Field(default="", max_length=200, pattern=r"^(/[\w./?=&%-]*)?$")


@router.post("/notifications/events", status_code=201)
def post_event(
    body: EventBody, session: ReadSession, config: Config, transport: TransportDep, who: Emitter
) -> dict[str, Any]:
    """A hub service tells a tenant about an event: stored, one delivery per matching
    subscription, each tried at once (retried later by the housekeeping job)."""
    link = get_settings().hub_url.rstrip("/") + body.link_path if body.link_path else ""
    try:
        note, deliveries = notify.enqueue(
            session, tenant=body.tenant, event=body.event, params=body.params, link=link, by=who.id
        )
    except notify.NotifyError as exc:
        raise HTTPException(422, str(exc)) from exc
    results = {
        d.id: notify.attempt(session, config, transport, d, demo=_demo()) for d in deliveries
    }
    session.commit()
    return {
        "notification": note.id,
        "event": note.event,
        "deliveries": [
            {"id": d.id, "channel": d.channel, "result": results[d.id]} for d in deliveries
        ],
    }


@router.post("/notifications/deliver")
def deliver_due(
    session: ReadSession, config: Config, transport: TransportDep, who: Deliverer
) -> dict[str, Any]:
    """Retry the deliveries that are due (the housekeeping job). Every tenant."""
    with tenancy.widened(session, tenancy.ALL_TENANTS):
        results = [
            notify.attempt(session, config, transport, d, demo=_demo()) for d in notify.due(session)
        ]
        session.commit()
    return {"attempted": len(results), "sent": results.count("sent")}


def _tenant_role(who: Principal, tenant: str, *roles: str) -> None:
    if who.kind == "user" and tenant not in who.tenants:
        raise HTTPException(404, f"tenant {tenant} not found")
    require_in_tenant(who, tenant, *roles)


@router.get("/notifications")
def list_notifications(
    session: ReadSession,
    who: PrincipalDep,
    tenant: Annotated[str, Query()],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, Any]:
    """The tenant's notifications, each with its deliveries and every attempt (codes and
    destinations only)."""
    _tenant_role(who, tenant, TENANT_ADMIN, AUDITOR)
    notes = session.scalars(
        select(Notification)
        .where(Notification.tenant == tenant)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    out = []
    for n in notes:
        deliveries = session.scalars(select(Delivery).where(Delivery.notification_id == n.id))
        items = []
        for d in deliveries:
            attempts = session.scalars(
                select(DeliveryAttempt)
                .where(DeliveryAttempt.delivery_id == d.id)
                .order_by(DeliveryAttempt.id)
            )
            items.append(
                {
                    "id": d.id,
                    "channel": d.channel,
                    "status": d.status,
                    "attempts": [
                        {"at": a.at.isoformat(), "destination": a.destination, "result": a.result}
                        for a in attempts
                    ],
                }
            )
        out.append(
            {
                "id": n.id,
                "event": n.event,
                "params": n.params,
                "link": n.link,
                "created_at": n.created_at.isoformat(),
                "created_by": n.created_by,
                "deliveries": items,
            }
        )
    return {"tenant": tenant, "notifications": out}


@router.get("/notifications/subscriptions")
def list_subscriptions(
    session: ReadSession, who: PrincipalDep, tenant: Annotated[str, Query()]
) -> dict[str, Any]:
    _tenant_role(who, tenant, TENANT_ADMIN, AUDITOR)
    subs = session.scalars(
        select(Subscription).where(Subscription.tenant == tenant).order_by(Subscription.created_at)
    )
    return {
        "tenant": tenant,
        "events": list(notify.EVENTS),
        "subscriptions": [notify.subscription_view(s) for s in subs],
    }


class SubscriptionBody(BaseModel):
    tenant: str
    channel: str
    target: str = Field(min_length=3, max_length=500)
    events: list[str] = Field(min_length=1, max_length=20)
    secret_name: str | None = None


@router.post("/notifications/subscriptions", status_code=201)
def add_subscription(
    body: SubscriptionBody, session: ReadSession, config: Config, who: PrincipalDep
) -> dict[str, Any]:
    """A tenant-admin adds a destination (allow-listed host or email domain; a webhook
    names its signing secret). Recorded in the tenant's access log."""
    _tenant_role(who, body.tenant, TENANT_ADMIN)
    try:
        sub = notify.subscribe(
            session,
            config,
            tenant=body.tenant,
            channel=body.channel,
            target=body.target,
            events=body.events,
            secret_name=body.secret_name,
            by=who.id,
        )
    except notify.NotifyError as exc:
        raise HTTPException(422, str(exc)) from exc
    accesslog.record(
        session,
        ACCESS_LOG,
        service=SERVICE,
        tenant=body.tenant,
        who=who,
        action="notifications.subscribe",
        target={"subscription": sub.id, "channel": sub.channel},
    )
    session.commit()
    return notify.subscription_view(sub)


@router.delete("/notifications/subscriptions/{subscription_id}")
def remove_subscription(
    subscription_id: str, session: ReadSession, who: PrincipalDep
) -> dict[str, Any]:
    """Deactivated, never deleted (the log refers to it). Recorded in the access log."""
    sub = session.get(Subscription, subscription_id)
    if sub is None:
        raise HTTPException(404, "subscription not found")
    _tenant_role(who, sub.tenant, TENANT_ADMIN)
    sub.active = False
    accesslog.record(
        session,
        ACCESS_LOG,
        service=SERVICE,
        tenant=sub.tenant,
        who=who,
        action="notifications.unsubscribe",
        target={"subscription": sub.id, "channel": sub.channel},
    )
    session.commit()
    return notify.subscription_view(sub)
