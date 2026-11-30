"""Access log: who read evidence or performed an admin action, one hash chain per tenant.

Every service that holds tenant data keeps an ``access_log`` table (``create_sql`` in a
migration): append-only (UPDATE, DELETE and TRUNCATE refused by triggers), row-level
security by tenant, one hash chain per tenant (primary key tenant + seq), the same record
hashing as the decision logs (``govhub_shared.hashchain``).

A record holds IDs and codes only: who (user or service ID, kind, roles in the tenant),
what (an action code such as ``evidence.read``), on what (document, system or grant IDs),
under which break-glass grant if any, and when. Never evidence text, search queries or
model output. The record is written in the same transaction as the access, before the
response: if it cannot be written, the access fails (fail closed).

Writing a record about a tenant the caller's scope does not include (a platform-admin's
admin action on a tenant) reads that tenant's chain head (seq and hash) to append: the
one cross-tenant read here, listed in docs/access-matrix.md.
"""

# No ``from __future__ import annotations``: the FastAPI helpers below are read at run time.

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    func,
    select,
    text,
)
from sqlalchemy.orm import Session

from govhub_shared import tenancy
from govhub_shared.auth.principal import Principal
from govhub_shared.hashchain import GENESIS, Entry, VerifyResult, canonical, hash_text
from govhub_shared.hashchain import verify_entries as _verify_entries

TABLE: Final = "access_log"
LOCK_KEY: Final = 0x41434345  # "ACCE": with the tenant's hash, one lock per chain
# Action codes (language-neutral; the UI renders them in EN/FR).
ACTIONS: Final = frozenset({
    "evidence.list", "evidence.read", "evidence.search", "evidence.upload", "evidence.delete",
    "facts.read", "facts.write", "provenance.read", "assessment.read",
    "assessment-results.read", "profiles.assign", "settings.change",
    "break-glass.request", "break-glass.approve", "break-glass.deny", "break-glass.revoke",
    "break-glass.expire", "retention.run", "retention.delete", "monitoring.threshold",
    "notifications.subscribe", "notifications.unsubscribe",
})  # fmt: skip


def table(metadata: MetaData) -> Table:
    """The ``access_log`` table in a service's metadata (Core; services query it directly)."""
    return Table(
        TABLE,
        metadata,
        Column("tenant", String(100), primary_key=True),
        Column("seq", BigInteger, primary_key=True, autoincrement=False),
        Column("action", String(60), nullable=False),
        Column("actor", String(200), nullable=False),
        Column("record_text", Text, nullable=False),
        Column("previous_hash", String(71), nullable=False),
        Column("record_hash", String(71), nullable=False, unique=True),
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    )


def create_sql() -> list[str]:
    """Migration statements: the table, append-only triggers, row-level security."""
    return [
        f"""CREATE TABLE {TABLE} (
            tenant varchar(100) NOT NULL,
            seq bigint NOT NULL,
            action varchar(60) NOT NULL,
            actor varchar(200) NOT NULL,
            record_text text NOT NULL,
            previous_hash varchar(71) NOT NULL,
            record_hash varchar(71) NOT NULL UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant, seq))""",
        f"CREATE INDEX ix_{TABLE}_action ON {TABLE} (tenant, action)",
        """CREATE OR REPLACE FUNCTION govhub_access_log_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'the access log is append-only (% refused)', TG_OP
                USING ERRCODE = 'integrity_constraint_violation';
        END;
        $$ LANGUAGE plpgsql""",
        f"CREATE TRIGGER {TABLE}_no_update_delete BEFORE UPDATE OR DELETE ON {TABLE} "
        "FOR EACH ROW EXECUTE FUNCTION govhub_access_log_append_only()",
        f"CREATE TRIGGER {TABLE}_no_truncate BEFORE TRUNCATE ON {TABLE} "
        "FOR EACH STATEMENT EXECUTE FUNCTION govhub_access_log_append_only()",
        tenancy.FUNCTION_SQL,
        *tenancy.policy_sql(TABLE),
    ]


def drop_sql() -> list[str]:
    return [*tenancy.drop_policy_sql(TABLE), f"DROP TABLE IF EXISTS {TABLE}"]


def actor_of(who: Principal | None, tenant: str) -> dict[str, Any]:
    """Who, as recorded: ID, kind, and the roles they hold in this tenant and platform-wide
    (no other tenants' roles: a record says nothing about other tenants)."""
    if who is None:
        return {"id": "system", "kind": "system"}
    out: dict[str, Any] = {"id": who.id, "kind": who.kind}
    roles = sorted(who.tenant_roles.get(tenant, ()))
    if roles:
        out["tenant-roles"] = roles
    if who.platform_roles:
        out["platform-roles"] = sorted(who.platform_roles)
    if who.kind == "service" and who.all_tenants:
        out["all-tenants"] = True
    return out


def record(
    session: Session,
    log: Table,
    *,
    service: str,
    tenant: str,
    who: Principal | None,
    action: str,
    target: dict[str, Any],
    grant: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Append one record to the tenant's chain, in the caller's transaction (the caller
    commits). Raises on any failure, so the access it describes fails too."""
    if action not in ACTIONS:
        raise ValueError(f"unknown access-log action {action!r}")
    grant = grant or (who.grant if who is not None else None)
    scope = tenancy.scope_of(session)
    if scope is None or tenant in scope:
        return _append(session, log, service, tenant, who, action, target, grant, now)
    # An action on a tenant outside the caller's scope (e.g. a platform-admin's request
    # for a break-glass grant): append to that tenant's chain only.
    with tenancy.widened(session, frozenset({tenant})):
        return _append(session, log, service, tenant, who, action, target, grant, now)


def _append(
    session: Session,
    log: Table,
    service: str,
    tenant: str,
    who: Principal | None,
    action: str,
    target: dict[str, Any],
    grant: str | None,
    now: datetime | None,
) -> dict[str, Any]:
    session.execute(text("SELECT pg_advisory_xact_lock(:k, hashtext(:t))"),
                    {"k": LOCK_KEY, "t": tenant})  # fmt: skip
    head = session.execute(
        select(log.c.seq, log.c.record_hash)
        .where(log.c.tenant == tenant)
        .order_by(log.c.seq.desc())
        .limit(1)
    ).first()
    seq = head[0] + 1 if head else 1
    previous = head[1] if head else GENESIS
    actor = actor_of(who, tenant)
    body: dict[str, Any] = {
        "service": service,
        "tenant": tenant,
        "action": action,
        "actor": actor,
        "target": target,
        "timestamp": (now or datetime.now(UTC)).isoformat(),
        "seq": seq,
        "previous-record-hash": previous,
    }
    if grant is not None:
        body["break-glass-grant"] = grant
    record_text = canonical(body)
    digest = hash_text(record_text)
    session.execute(log.insert().values(
        tenant=tenant, seq=seq, action=action, actor=str(actor["id"])[:200],
        record_text=record_text, previous_hash=previous, record_hash=digest,
    ))  # fmt: skip
    return {**body, "record-hash": digest}


def entries(session: Session, log: Table, tenant: str) -> list[Entry]:
    rows = session.execute(
        select(log.c.seq, log.c.record_text, log.c.previous_hash, log.c.record_hash)
        .where(log.c.tenant == tenant)
        .order_by(log.c.seq)
    )
    return [Entry(int(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows]


def verify(session: Session, log: Table, tenant: str) -> VerifyResult:
    return _verify_entries(entries(session, log, tenant))


def records(
    session: Session, log: Table, tenant: str, *, actions: Sequence[str] = (), limit: int = 200
) -> list[dict[str, Any]]:
    """The tenant's records, newest first (optionally only some actions)."""
    import json

    query = select(log.c.record_text, log.c.record_hash).where(log.c.tenant == tenant)
    if actions:
        query = query.where(log.c.action.in_(list(actions)))
    rows = session.execute(query.order_by(log.c.seq.desc()).limit(limit))
    return [{**json.loads(r[0]), "record-hash": r[1]} for r in rows]


def head(session: Session, log: Table, tenant: str) -> dict[str, Any]:
    row = session.execute(
        select(log.c.seq, log.c.record_hash, func.count().over())
        .where(log.c.tenant == tenant)
        .order_by(log.c.seq.desc())
        .limit(1)
    ).first()
    return {"tenant": tenant, "head_seq": int(row[0]) if row else 0,
            "head_hash": str(row[1]) if row else GENESIS,
            "records": int(row[2]) if row else 0}  # fmt: skip


def router(log: Table, session_dependency: Any) -> Any:
    """``GET /access-log`` and ``GET /access-log/verify`` for one tenant's chain: its
    tenant-admins and auditors (another tenant's chain is "not found")."""
    from typing import Annotated

    from fastapi import APIRouter, Depends, HTTPException, Query

    from govhub_shared.auth import AUDITOR, TENANT_ADMIN
    from govhub_shared.auth.web import require

    api = APIRouter(tags=["access log"])
    reader = Annotated[Principal, Depends(require(TENANT_ADMIN, AUDITOR))]
    session_dep = Annotated[Session, Depends(session_dependency)]
    tenant_q = Annotated[str, Query(description="The tenant whose access log to read")]

    def _check(who: Principal, tenant: str) -> None:
        if tenant not in who.tenants_with(TENANT_ADMIN, AUDITOR):
            raise HTTPException(404, f"no access log for tenant {tenant}")

    @api.get("/access-log")
    def read_access_log(
        session: session_dep,
        who: reader,
        tenant: tenant_q,
        action: Annotated[list[str], Query()] = [],  # noqa: B006 - FastAPI query default
        limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    ) -> dict[str, Any]:
        """The tenant's access-log records, newest first, and the chain's head."""
        _check(who, tenant)
        return {"head": head(session, log, tenant),
                "records": records(session, log, tenant, actions=action, limit=limit)}  # fmt: skip

    @api.get("/access-log/verify")
    def verify_access_log(session: session_dep, who: reader, tenant: tenant_q) -> dict[str, Any]:
        """Recompute every hash and link of the tenant's access-log chain."""
        _check(who, tenant)
        return {"tenant": tenant, **verify(session, log, tenant).as_dict()}

    return api
