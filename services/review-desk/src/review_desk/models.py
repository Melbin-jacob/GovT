"""SQLAlchemy models for the review desk."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

VERDICTS = ("met", "partially-met", "not-met", "not-applicable", "unable-to-determine")
STATES = (
    "open",
    "awaiting-evidence",
    "accepted",
    "accepted-with-remediation",
    "rejected",
    "overridden",
    # Milestone 9: after a fix, the engine proposes closure; a person confirms.
    "closure-proposed",
    "closed",
)


class Base(DeclarativeBase):
    pass


class Finding(Base):
    """One system x control to review. Until the assessment engine exists, every finding
    starts as a placeholder: verdict unable-to-determine, no confidence."""

    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("report_id", "system_id", "control_id", name="uq_findings_report"),
        CheckConstraint(f"verdict IN {VERDICTS}", name="ck_findings_verdict"),
        CheckConstraint(f"state IN {STATES}", name="ck_findings_state"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    report_id: Mapped[str] = mapped_column(String(64), index=True)
    task_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    servicenow_task: Mapped[str | None] = mapped_column(String(40), nullable=True)
    system_id: Mapped[str] = mapped_column(String(100), index=True)
    system_name: Mapped[str] = mapped_column(String(300))
    tenant: Mapped[str] = mapped_column(String(100), index=True)
    owner_email: Mapped[str | None] = mapped_column(String(300), nullable=True)
    impact_level: Mapped[str] = mapped_column(String(10))
    catalog: Mapped[str] = mapped_column(String(200))
    catalog_version: Mapped[str] = mapped_column(String(50))
    control_id: Mapped[str] = mapped_column(String(200))
    statement: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_requested: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Coded reasons from the impact report ({"code", "params", "text": {"en", "fr"}}); older
    # reports gave plain English strings.
    reasons: Mapped[list[Any]] = mapped_column(JSONB)
    obligation_change: Mapped[bool] = mapped_column(Boolean)
    verdict: Mapped[str] = mapped_column(String(30))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    rationale: Mapped[str] = mapped_column(Text)
    # The assessment engine's latest draft for this finding (method, model, citation,
    # flags, rationale in both languages); None while the finding is a placeholder.
    assessment: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    placeholder: Mapped[bool] = mapped_column(Boolean)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    state: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Past its due date without a decision: escalated once to the tenant's governance lead.
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalated_to: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # The engine's re-check after a fix (HW-1): its draft, and the state before a proposed
    # closure (a rejected closure goes back to it).
    recheck: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class GovernanceLead(Base):
    """The person a tenant names to confirm staged rollouts and receive escalations."""

    __tablename__ = "governance_leads"

    tenant: Mapped[str] = mapped_column(String(100), primary_key=True)
    person: Mapped[str] = mapped_column(String(200))
    set_by: Mapped[str] = mapped_column(String(200))
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RolloutPlan(Base):
    """A staged plan for a tenant whose review effort exceeds its weekly capacity:
    waves of findings (highest impact first) with later due dates. Proposed by code;
    due dates change only when the governance lead confirms it."""

    __tablename__ = "rollout_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(12))  # proposed | confirmed | superseded
    basis: Mapped[dict[str, Any]] = mapped_column(JSONB)
    waves: Mapped[list[Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecheckItem(Base):
    """One accepted finding sampled for a blind second review. The first decision is kept
    here for the comparison and never shown to the second reviewer."""

    __tablename__ = "recheck_items"
    __table_args__ = (UniqueConstraint("finding_id", "week"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(100), index=True)
    finding_id: Mapped[str] = mapped_column(String(36), index=True)
    week: Mapped[str] = mapped_column(String(10))  # ISO week, e.g. 2026-W49
    first_reviewer: Mapped[str] = mapped_column(String(200))
    first_verdict: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10))  # open | done
    second_reviewer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    second_verdict: Mapped[str | None] = mapped_column(String(30), nullable=True)
    agrees: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReviewSession(Base):
    """A reviewer opened a finding. Decision time - opened_at = time spent (server clock,
    so a reviewer cannot report their own timing)."""

    __tablename__ = "review_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id"), index=True)
    reviewer: Mapped[str] = mapped_column(String(200))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    tenant: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)


class DecisionRecord(Base):
    """One entry of the LEGACY single decision log (one chain for every tenant), closed in
    Milestone 7: kept and verifiable, no new records (decision_log.py)."""

    __tablename__ = "decision_log"

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    uuid: Mapped[str] = mapped_column(String(36), unique=True)
    finding_id: Mapped[str] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(40))
    record_text: Mapped[str] = mapped_column(Text)
    previous_hash: Mapped[str] = mapped_column(String(71))
    record_hash: Mapped[str] = mapped_column(String(71), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Read from the record's own text (never written): row-level security by tenant.
    tenant: Mapped[str | None] = mapped_column(
        String(100), Computed("(record_text::jsonb) ->> 'tenant'", persisted=True), nullable=True
    )


class TenantDecisionRecord(Base):
    """One entry of a tenant's append-only, hash-chained decision log (decision_log.py):
    one chain per tenant. ``record_text`` is the exact canonical JSON that was hashed."""

    __tablename__ = "tenant_decision_log"

    tenant: Mapped[str] = mapped_column(String(100), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    uuid: Mapped[str] = mapped_column(String(36), unique=True)
    finding_id: Mapped[str] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(40))
    record_text: Mapped[str] = mapped_column(Text)
    previous_hash: Mapped[str] = mapped_column(String(71))
    record_hash: Mapped[str] = mapped_column(String(71), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LogClosure(Base):
    """The final head of a closed log (the single legacy decision log). Append-only."""

    __tablename__ = "log_closures"

    log: Mapped[str] = mapped_column(String(40), primary_key=True)
    head_seq: Mapped[int] = mapped_column(BigInteger)
    head_hash: Mapped[str] = mapped_column(String(71))
    records: Mapped[int] = mapped_column(BigInteger)
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PoamVersion(Base):
    """One immutable version of a system's OSCAL POA&M document."""

    __tablename__ = "poam_versions"
    __table_args__ = (UniqueConstraint("system_id", "version", name="uq_poam_system_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    system_id: Mapped[str] = mapped_column(String(100), index=True)
    version: Mapped[int] = mapped_column(Integer)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tenant: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
