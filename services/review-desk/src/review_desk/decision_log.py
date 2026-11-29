"""Append-only, hash-chained decision logs: one chain per tenant.

Every human decision is one record in its finding's tenant's chain (Milestone 7; until
then a single chain held every tenant, and it is now closed: kept, verifiable, refusing
new records, its final head in ``log_closures`` and named by each tenant chain's first
record). A tenant's chain can be exported and verified on its own. Each record contains
the hash of the previous record and is itself hashed (SHA-256 over its canonical JSON:
sorted keys, no whitespace, UTF-8), so changing, removing or reordering any record breaks
the chain from that point on.

Protection in depth:
- the database refuses UPDATE, DELETE and TRUNCATE on the log (triggers);
- appends are serialized per tenant with a transaction-level advisory lock, so a chain
  never forks;
- ``verify`` recomputes every hash and link, from the database or an exported file;
- a hash chain alone cannot notice records cut off at the *end*. After each decision (or
  every N) the service stores (sequence number, head hash) outside the database: as a work
  note on the task in ServiceNow and in an append-only file (``checkpoints.py``). ``verify``
  takes those as trusted checkpoints, so a database owner who disables the triggers and
  deletes the newest records is still caught.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from govhub_shared.hashchain import (
    GENESIS,
    Checkpoint,
    Entry,
    VerifyResult,
    canonical,
    entry_line,
    file_entries,
    hash_text,
    verify_entries,
)
from review_desk.models import DecisionRecord, LogClosure, TenantDecisionRecord

__all__ = [
    "GENESIS",
    "Checkpoint",
    "Entry",
    "VerifyResult",
    "canonical",
    "entry_line",
    "file_entries",
    "hash_text",
    "verify_entries",
]

LOG_LOCK_KEY = 0x4C4F4743  # "LOGC": with the tenant's hash, one lock per chain
LEGACY = "decision_log"  # the closed single log's name in log_closures


def append(session: Session, record: dict[str, Any]) -> TenantDecisionRecord:
    """Append a record to its tenant's chain (inside the caller's transaction). Fills seq
    and both hashes. The first record of a chain names the closed legacy log's head."""
    tenant = str(record["tenant"])
    session.execute(text("SELECT pg_advisory_xact_lock(:k, hashtext(:t))"),
                    {"k": LOG_LOCK_KEY, "t": tenant})  # fmt: skip
    last = session.scalar(
        select(TenantDecisionRecord)
        .where(TenantDecisionRecord.tenant == tenant)
        .order_by(TenantDecisionRecord.seq.desc())
        .limit(1)
    )
    seq = (last.seq + 1) if last else 1
    previous = last.record_hash if last else GENESIS
    body = {**record, "seq": seq, "previous-record-hash": previous}
    closure = session.get(LogClosure, LEGACY) if last is None else None
    if closure is not None and closure.records:
        body["continues-legacy-log"] = {"head-seq": closure.head_seq,
                                        "head-hash": closure.head_hash}  # fmt: skip
    canonical_text = canonical(body)
    row = TenantDecisionRecord(
        tenant=tenant,
        seq=seq,
        uuid=str(record["uuid"]),
        finding_id=str(record["finding-uuid"]),
        action=str(record["action"]),
        record_text=canonical_text,
        previous_hash=previous,
        record_hash=hash_text(canonical_text),
    )
    session.add(row)
    session.flush()
    return row


def chain_tenants(session: Session) -> list[str]:
    """Tenants with a chain that this session may see."""
    rows = session.scalars(select(TenantDecisionRecord.tenant).distinct())
    return sorted(rows)


def chain_entries(session: Session, tenant: str) -> list[Entry]:
    rows = session.scalars(
        select(TenantDecisionRecord)
        .where(TenantDecisionRecord.tenant == tenant)
        .order_by(TenantDecisionRecord.seq)
    )
    return [Entry(r.seq, r.record_text, r.previous_hash, r.record_hash) for r in rows]


def legacy_entries(session: Session) -> list[Entry]:
    """The closed single log (every tenant's records: the caller widens the scope)."""
    rows = session.scalars(select(DecisionRecord).order_by(DecisionRecord.seq))
    return [Entry(r.seq, r.record_text, r.previous_hash, r.record_hash) for r in rows]


def verify_chain(
    session: Session,
    tenant: str,
    *,
    expect_seq: int | None = None,
    expect_head: str | None = None,
    checkpoints: Sequence[Checkpoint] = (),
) -> VerifyResult:
    return verify_entries(
        chain_entries(session, tenant),
        expect_seq=expect_seq,
        expect_head=expect_head,
        checkpoints=checkpoints,
    )


def legacy_closure(session: Session) -> dict[str, Any] | None:
    closure = session.get(LogClosure, LEGACY)
    if closure is None:
        return None
    return {"head_seq": closure.head_seq, "head_hash": closure.head_hash,
            "records": closure.records, "closed_at": closure.closed_at.isoformat()}  # fmt: skip


def verify_legacy(session: Session, checkpoints: Sequence[Checkpoint] = ()) -> VerifyResult:
    """The closed log must still end exactly at the head recorded when it was closed."""
    closure = session.get(LogClosure, LEGACY)
    expect = (closure.head_seq, closure.head_hash) if closure and closure.records else None
    return verify_entries(
        legacy_entries(session),
        expect_seq=expect[0] if expect else None,
        expect_head=expect[1] if expect else None,
        checkpoints=checkpoints,
    )


def export_lines(session: Session, tenant: str) -> Iterator[str]:
    """JSON Lines of one tenant's chain: the exact canonical text that was hashed, with
    the chain's tenant on every line."""
    for entry in chain_entries(session, tenant):
        yield json.dumps({"tenant": tenant, **json.loads(entry_line(entry))}, ensure_ascii=False)


def export_tenant(lines: Sequence[str]) -> str | None:
    """The one tenant of an export (None if lines name several or none)."""
    tenants = {json.loads(line).get("tenant") for line in lines if line.strip()}
    return str(next(iter(tenants))) if len(tenants) == 1 and None not in tenants else None


def checkpoint(session: Session, tenant: str) -> dict[str, Any]:
    entries = chain_entries(session, tenant)
    head = entries[-1] if entries else None
    return {
        "tenant": tenant,
        "head_seq": head.seq if head else 0,
        "head_hash": head.record_hash if head else GENESIS,
        "records": len(entries),
    }
