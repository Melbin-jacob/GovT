"""ORM models of connector-hub: notification subscriptions, notifications, deliveries and
their append-only attempt log, and the access log (subscription changes)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from govhub_shared import accesslog


class Base(DeclarativeBase):
    pass


class Subscription(Base):
    """Where one tenant's notifications go: a webhook, an email address or a Teams
    workflow webhook. A webhook's signing secret is never stored: ``secret_name`` names
    an environment variable of connector-hub (a Kubernetes Secret)."""

    __tablename__ = "notification_subscriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(100), index=True)
    channel: Mapped[str] = mapped_column(String(10))  # webhook | email | teams
    target: Mapped[str] = mapped_column(String(500))
    events: Mapped[list[str]] = mapped_column(JSONB)  # event codes, or ["*"]
    secret_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Notification(Base):
    """One event to tell a tenant about: a code and its parameters (IDs, codes, counts;
    never evidence text or policy wording). Append-only."""

    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(100), index=True)
    event: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    link: Mapped[str] = mapped_column(String(300))
    created_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Delivery(Base):
    """One notification to one subscription (the outbox): retried until sent or given up."""

    __tablename__ = "notification_deliveries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(100), index=True)
    notification_id: Mapped[str] = mapped_column(ForeignKey("notifications.id"), index=True)
    subscription_id: Mapped[str] = mapped_column(String(36))
    channel: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))  # pending | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_result: Mapped[str] = mapped_column(String(60), default="")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DeliveryAttempt(Base):
    """Every attempt, kept: the notification log (append-only)."""

    __tablename__ = "notification_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant: Mapped[str] = mapped_column(String(100), index=True)
    delivery_id: Mapped[str] = mapped_column(String(36), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    destination: Mapped[str] = mapped_column(String(255))  # host, or the email's domain
    result: Mapped[str] = mapped_column(String(60))  # sent | http-NNN | refused-* | error-*
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# Subscription changes (admin actions), one hash chain per tenant (govhub_shared.accesslog).
ACCESS_LOG = accesslog.table(Base.metadata)
