"""Internal client for review-desk: open findings in, assessment drafts out."""

from __future__ import annotations

from typing import Any, Protocol

import httpx

from assessment_engine.models import Assessment
from govhub_shared.auth.client import ServiceAuth, signing_key

OPEN_STATES = ("open", "awaiting-evidence")


class ReviewDesk(Protocol):
    def open_findings(self, system_id: str) -> list[dict[str, Any]]: ...

    def push(self, finding_id: str, draft: dict[str, Any]) -> str: ...

    def awaiting_fix(self, system_id: str) -> list[dict[str, Any]]: ...

    def push_recheck(self, finding_id: str, draft: dict[str, Any]) -> dict[str, Any]: ...


class HttpReviewDesk:
    def __init__(self, base_url: str, http: httpx.Client | None = None) -> None:
        # The engine's service token for review-desk; all tenants (it assesses whichever
        # system a reviewer asked for, and posts drafts the reviewer then decides on).
        self.http = http or httpx.Client(
            base_url=base_url, timeout=30.0,
            auth=ServiceAuth(signing_key("assessment-engine"), "review-desk", all_tenants=True),
        )  # fmt: skip

    def open_findings(self, system_id: str) -> list[dict[str, Any]]:
        resp = self.http.get("/queue", params={"limit": 1000})
        resp.raise_for_status()
        return [
            f
            for f in resp.json()["findings"]
            if f["system_id"] == system_id and f["state"] in OPEN_STATES
        ]

    def push(self, finding_id: str, draft: dict[str, Any]) -> str:
        try:
            resp = self.http.put(f"/findings/{finding_id}/assessment", json=draft)
        except httpx.HTTPError as exc:
            return f"not sent: {exc.__class__.__name__}"
        return "sent" if resp.status_code < 400 else f"not sent: HTTP {resp.status_code}"

    def awaiting_fix(self, system_id: str) -> list[dict[str, Any]]:
        """Findings waiting for remediation evidence (re-checked when it arrives)."""
        return _awaiting_fix(self.http, system_id)

    def push_recheck(self, finding_id: str, draft: dict[str, Any]) -> dict[str, Any]:
        return _push_recheck(self.http, finding_id, draft)


def _awaiting_fix(http: httpx.Client, system_id: str) -> list[dict[str, Any]]:
    resp = http.get("/fixes/awaiting", params={"system_id": system_id})
    resp.raise_for_status()
    return list(resp.json()["findings"])


def _push_recheck(http: httpx.Client, finding_id: str, draft: dict[str, Any]) -> dict[str, Any]:
    try:
        resp = http.put(f"/findings/{finding_id}/recheck", json=draft)
    except httpx.HTTPError as exc:
        return {"status": f"not sent: {exc.__class__.__name__}"}
    if resp.status_code >= 400:
        return {"status": f"not sent: HTTP {resp.status_code}"}
    body: dict[str, Any] = resp.json()
    return {"status": "sent", "closure_proposed": body.get("closure_proposed", False)}


def draft_of(row: Assessment) -> dict[str, Any]:
    """The review-desk payload for one stored assessment (no evidence text but the quote)."""
    d = row.detail
    return {
        "assessment_id": row.id,
        "run_id": row.run_id,
        "method": row.method,
        "verdict": row.verdict,
        "confidence": row.confidence,
        "rationale": d.get("rationale", {}),
        "model_id": d.get("model_id"),
        "prompt_version": d.get("prompt_version") or None,
        "model_verdict": d.get("model_verdict"),
        "downgrade_reason": d.get("downgrade_reason"),
        "cited_passage_id": d.get("cited_passage_id"),
        "cited_quote": d.get("cited_quote"),
        "evidence_language": row.lang if row.method == "model" else None,
        "flagged_passage_ids": d.get("flagged_passage_ids", []),
        "rule_status": d.get("rule_status"),
        "facts_used": d.get("facts_used", {}),
        "missing_facts": d.get("missing_facts", []),
        "measures_used": d.get("measures", []) if row.method == "monitoring" else [],
        "mapping_status": d.get("mapping_status") if row.method == "monitoring" else None,
    }
