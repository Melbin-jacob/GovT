"""Deleting evidence: the retention job (documents older than the tenant's retention
period) and a tenant-admin's deletion of one document.

A deletion removes the document, its passages and (when nothing refers to it any more)
its stored file, and records one access-log record per document in the tenant's chain:
document and system IDs, the file's SHA-256 (proof of what was deleted, without content),
when it was uploaded and whether the file itself was removed. Assessments are kept: they
are the record of what a person decided on, and they hold only the passages a verdict
quoted. Logs are never touched, so every hash chain stays whole.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from assessment_engine.evidence import lock
from assessment_engine.models import ACCESS_LOG, EvidenceDocument, Passage
from assessment_engine.storage import EvidenceStore
from govhub_shared import accesslog, tenancy
from govhub_shared.auth import Principal

SERVICE = "assessment-engine"


def delete_documents(
    session: Session,
    store: EvidenceStore,
    docs: list[EvidenceDocument],
    *,
    who: Principal,
    action: str,
    run: str | None = None,
) -> list[dict[str, Any]]:
    """Delete ``docs`` (one tenant's) in the caller's transaction; returns what was deleted.
    Files are removed inside the per-tenant lock, before the caller commits."""
    out = []
    for tenant in sorted({str(d.tenant) for d in docs}):
        lock(session, tenant)
    for doc in docs:
        tenant, path = str(doc.tenant), doc.stored_path
        target: dict[str, Any] = {
            "system": doc.system_id, "document": doc.id, "sha256": doc.sha256,
            "uploaded-at": doc.uploaded_at.isoformat(),
        }  # fmt: skip
        if run is not None:
            target["run"] = run
        session.query(Passage).filter(Passage.document_id == doc.id).delete()
        session.delete(doc)
        session.flush()
        target["file-deleted"] = _delete_file_if_unused(session, store, path)
        accesslog.record(session, ACCESS_LOG, service=SERVICE, tenant=tenant, who=who,
                         action=action, target=target)  # fmt: skip
        out.append(target)
    return out


def _delete_file_if_unused(session: Session, store: EvidenceStore, path: str) -> bool:
    """A per-tenant file is the tenant's alone; a shared (pre-Milestone 7) file is removed
    only by a caller that sees every tenant, once no document anywhere refers to it."""
    if store.tenant_of_path(path) is None and tenancy.scope_of(session) is not None:
        return False  # shared file, tenant-scoped caller: the retention job removes it later
    refs = session.scalar(
        select(func.count()).select_from(EvidenceDocument)
        .where(EvidenceDocument.stored_path == path)
    )  # fmt: skip
    return bool(refs == 0 and store.delete(path))


def apply_retention(
    session: Session, store: EvidenceStore, *, tenant: str, cutoff: datetime, who: Principal,
    run: str,
) -> dict[str, Any]:  # fmt: skip
    """Delete the tenant's evidence uploaded before ``cutoff`` (the caller commits)."""
    docs = list(session.scalars(
        select(EvidenceDocument)
        .where(EvidenceDocument.tenant == tenant, EvidenceDocument.uploaded_at < cutoff)
        .order_by(EvidenceDocument.uploaded_at)
    ))  # fmt: skip
    deleted = delete_documents(session, store, docs, who=who, action="retention.delete", run=run)
    kept = session.scalar(
        select(func.count()).select_from(EvidenceDocument)
        .where(EvidenceDocument.tenant == tenant)
    )  # fmt: skip
    return {"tenant": tenant, "cutoff": cutoff.isoformat(), "run": run, "deleted": deleted,
            "kept": int(kept or 0)}  # fmt: skip
