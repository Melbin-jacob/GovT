"""Roll-up checks (Milestone 10): status derived by plain code from the checks a roll-up
check rolls up, as the crosswalk links them (``rolls-up``; govhub_shared.crosswalk).

For each linked check, the latest assessment of the same system (any run, or this run)
counts; a linked check never assessed counts as unknown. Then, in this order:

1. any linked check not met            -> not-met
2. any partially met                   -> partially-met
3. any unable to determine or unknown  -> unable-to-determine (never a guess)
4. every linked check not applicable   -> not-applicable
5. otherwise (all met or not applicable, at least one met) -> met

The links are proposed and unverified until annotators confirm them; the rationale says so.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from assessment_engine import messages as msg
from assessment_engine.models import Assessment
from govhub_shared.crosswalk import Link, components

Key = tuple[str, str]  # (catalog, control)
COUNTED = ("met", "partially-met", "not-met", "not-applicable", "unable-to-determine")


def latest_verdicts(session: Session, system_id: str, keys: Iterable[Key]) -> dict[Key, str]:
    wanted = set(keys)
    if not wanted:
        return {}
    rows = session.scalars(
        select(Assessment)
        .where(
            Assessment.system_id == system_id,
            Assessment.control_id.in_(sorted({c for _, c in wanted})),
        )
        .order_by(Assessment.created_at, Assessment.id)
    )
    out: dict[Key, str] = {}
    for row in rows:  # oldest first: the latest wins
        key = (row.catalog, row.control_id)
        if key in wanted:
            out[key] = row.verdict
    return out


def derive(parts: list[Key], verdicts: Mapping[Key, str]) -> tuple[str, dict[str, int], list[Key]]:
    """(verdict, counts per verdict, linked checks with no result yet)."""
    unknown = [k for k in parts if k not in verdicts]
    counts = Counter(verdicts[k] for k in parts if k in verdicts)
    counts["unable-to-determine"] += len(unknown)
    if counts["not-met"]:
        verdict = "not-met"
    elif counts["partially-met"]:
        verdict = "partially-met"
    elif counts["unable-to-determine"]:
        verdict = "unable-to-determine"
    elif not counts["met"]:
        verdict = "not-applicable"
    else:
        verdict = "met"
    return verdict, {k: counts[k] for k in COUNTED}, unknown


def assess(
    session: Session,
    links: list[Link],
    *,
    system_id: str,
    catalog: str,
    control_id: str,
    current: Mapping[Key, str] | None = None,
) -> dict[str, Any] | None:
    """The roll-up outcome, or None when the check rolls nothing up (no links)."""
    parts = components(links, catalog, control_id)
    if not parts:
        return None
    verdicts = {**latest_verdicts(session, system_id, parts), **dict(current or {})}
    verdicts = {k: v for k, v in verdicts.items() if k in set(parts)}
    verdict, counts, unknown = derive(parts, verdicts)
    catalogs = sorted({c for c, _ in parts})
    rationale = {
        lang: msg.render(
            "rollup.derived", lang, total=len(parts), catalogs=", ".join(catalogs),
            met=counts["met"], partial=counts["partially-met"], not_met=counts["not-met"],
            na=counts["not-applicable"], unknown=counts["unable-to-determine"],
        )
        for lang in msg.LANGS
    }  # fmt: skip
    return {
        "control_id": control_id,
        "method": "rule",
        "verdict": verdict,
        "confidence": None if verdict == "unable-to-determine" else 1.0,
        "rationale": rationale,
        "rule_status": "rollup-links-proposed-unverified",
        "rollup": {
            "components": len(parts),
            "catalogs": catalogs,
            "counts": counts,
            "not_met": [f"{c}:{k}" for (c, k) in parts if verdicts.get((c, k)) == "not-met"],
            "not_assessed": [f"{c}:{k}" for c, k in unknown],
        },
    }
