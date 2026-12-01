"""Impact report: from a rule change to the systems and tasks it affects.

Triggers (either or both):

- a **source change**: two versions of the official text. The clause diff finds changed,
  split, merged, removed and added clauses; ``source-clause`` links map them to controls.
- a **catalog change**: two catalog versions (controls edited directly, no source change).
  Changed and added controls are affected with reason "control changed" / "control added".

Each system's checks in scope are its profiles resolved against the report's catalog
version. Affected (system, control) pairs are findings that need re-review. Output is
deterministic for the same inputs: no clock is read and the report ID is a content hash.

The report is language-neutral. Findings come from one reference diff (English when it is
stored, else French; EN/FR divergences are reported as maintenance items) and a catalog
change counts in either language. Every generated sentence is a code with parameters,
rendered in both languages from ``locales/explanations.*.toml`` (``explain.py``). The
report ID hashes inputs, codes and parameters, never the language or the wording, so the
same report has one ID in English and French. ``lang`` only selects the language of the
control text (statements) and of the ``detail`` fields.

Nothing is sent anywhere: the tasks are returned as JSON shaped like ServiceNow task
records. TODO(connector-hub): push them to ServiceNow ``sc_task`` (never ``incident``).
TODO(review-desk): persist reports and open findings in the review queue.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Final, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from govhub_shared import OSCAL_NS, applicability
from govhub_shared.oscal import (
    ControlView,
    ProfileResolutionError,
    iter_controls,
    resolve_profile,
)
from govhub_shared.text import normalize_for_match
from rulebook import explain, store
from rulebook import inventory as inv
from rulebook.diff import FieldChange, diff_catalogs
from rulebook.sources import store as source_store
from rulebook.sources.diff import (
    METHOD,
    SPLIT_THRESHOLD,
    THRESHOLD,
    SourceDiff,
    cross_check,
    diff_sources,
)

Lang = Literal["en", "fr"]
PRIORITY = {4: 1, 3: 2, 2: 3, 1: 4}  # ServiceNow priority: 1 = critical ... 4 = low


# --- request ---------------------------------------------------------------------------


class SourceTrigger(BaseModel):
    instrument: str
    from_version: str = Field(alias="from")
    to_version: str = Field(alias="to")


class CatalogTrigger(BaseModel):
    from_version: str = Field(alias="from")
    to_version: str = Field(alias="to")


class MonitoringBreach(BaseModel):
    system_id: str
    control_id: str
    measures: list[str] = Field(min_length=1)


class MonitoringTrigger(BaseModel):
    """Breaches from the assessment engine's ``/monitoring/breaches``: a measured value
    outside its threshold makes the mapped check of that one system need review."""

    breaches: list[MonitoringBreach] = Field(min_length=1)


class ImpactRequest(BaseModel):
    catalog: str = Field(description="Catalog name, e.g. dadm-section6")
    catalog_version: str | None = Field(
        default=None, description="Catalog version for links and scope (default: catalog_change.to)"
    )
    source: SourceTrigger | None = None
    catalog_change: CatalogTrigger | None = None
    monitoring: MonitoringTrigger | None = None
    as_of: date = Field(
        description="Reference date for due dates (the report never reads the clock)"
    )
    lang: Lang = Field(
        default="en", description="Language of control text and detail fields (not the ID)"
    )
    tenant: str | None = Field(default=None, description="Only systems of this tenant")

    @model_validator(mode="after")
    def _check(self) -> ImpactRequest:
        if self.monitoring is not None and (self.source or self.catalog_change):
            raise ValueError("a monitoring report has no source or catalog change")
        if self.source is None and self.catalog_change is None and self.monitoring is None:
            raise ValueError("give a source change, a catalog_change, or both (or monitoring)")
        if self.catalog_change is not None:
            if self.catalog_version is None:
                self.catalog_version = self.catalog_change.to_version
            elif self.catalog_version != self.catalog_change.to_version:
                raise ValueError("catalog_version must equal catalog_change.to")
        if self.catalog_version is None:
            raise ValueError("catalog_version is required without a catalog_change")
        return self


# --- due dates -------------------------------------------------------------------------


@dataclass(frozen=True)
class DueDatePolicy:
    default: dict[int, tuple[int, str]]
    tenants: dict[str, dict[int, tuple[int, str]]]
    path: str

    def due(self, tenant: str, level: int, as_of: date) -> tuple[date, dict[str, str]]:
        """Due date and its basis in both languages."""
        override = self.tenants.get(tenant, {}).get(level)
        days, status = override or self.default[level]
        basis = {}
        for lang in explain.LANGS:
            scope = (
                explain.render("due.scope.tenant", lang, {"tenant": tenant})
                if override
                else explain.render("due.scope.default", lang)
            )
            basis[lang] = explain.render(
                "due.basis",
                lang,
                {"status": status, "level": inv.ROMAN_OF[level], "days": days, "scope": scope},
            )
        return as_of + timedelta(days=days), basis


def load_due_dates(path: Path) -> DueDatePolicy:
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    def table(raw: Mapping[str, Any], where: str) -> dict[int, tuple[int, str]]:
        out: dict[int, tuple[int, str]] = {}
        for key, entry in raw.items():
            level = int(key.removeprefix("level_"))
            if level not in inv.ROMAN_OF or not isinstance(entry.get("days"), int):
                raise ValueError(f"{path} [{where}] {key}: expected level_1..4 with integer days")
            out[level] = (entry["days"], str(entry.get("status", "UNSPECIFIED")))
        return out

    default = table(data.get("default", {}), "default")
    missing = sorted(set(inv.ROMAN_OF) - set(default))
    if missing:
        raise ValueError(f"{path} [default]: missing level(s) {missing}")
    tenants = {t: table(v, f"tenants.{t}") for t, v in data.get("tenants", {}).items()}
    return DueDatePolicy(default=default, tenants=tenants, path=str(path))


# --- affected controls -----------------------------------------------------------------


@dataclass
class Reason:
    trigger: Literal["source", "catalog", "monitoring"]
    code: str  # explanations template "reason.<code>"
    params: dict[str, Any]
    flags: list[str] = field(default_factory=list)

    def neutral(self) -> dict[str, Any]:
        return {
            "trigger": self.trigger,
            "code": self.code,
            "params": self.params,
            "flags": self.flags,
        }

    def as_dict(self, lang: str) -> dict[str, Any]:
        text = explain.both(f"reason.{self.code}", self.params)
        return {**self.neutral(), "text": text, "detail": text[lang]}


def maintenance_item(code: str, params: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return explain.item(f"maintenance.{code}", params, **extra)


@dataclass
class Findings:
    controls: dict[str, list[Reason]] = field(default_factory=lambda: defaultdict(list))
    maintenance: list[dict[str, Any]] = field(default_factory=list)
    retired: list[str] = field(default_factory=list)
    # Monitoring: the affected controls of each system (a breach is one system's, not every
    # system's in scope). None for policy changes.
    per_system: dict[str, set[str]] | None = None

    def add(self, control_id: str, reason: Reason) -> None:
        self.controls[control_id].append(reason)


def _source_clauses(control: ControlView) -> list[str]:
    return [p.value for p in control.props if p.name == "source-clause" and p.ns == OSCAL_NS]


def _catalog_meta(doc: Mapping[str, Any], name: str) -> str | None:
    for prop in doc["catalog"]["metadata"].get("props", []):
        if prop.get("name") == name and prop.get("ns") == OSCAL_NS:
            return str(prop["value"])
    return None


def _source_findings(
    session: Session,
    request: ImpactRequest,
    catalog_doc: Mapping[str, Any],
    controls: list[ControlView],
    findings: Findings,
) -> dict[str, Any]:
    assert request.source is not None  # noqa: S101 - caller checks
    src = request.source
    linked_instrument = _catalog_meta(catalog_doc, "source-instrument")
    linked_version = _catalog_meta(catalog_doc, "source-version")
    if linked_instrument != src.instrument:
        raise store.InvalidCatalogError(
            f"catalog {request.catalog} {request.catalog_version} is linked to "
            f"{linked_instrument!r}, not {src.instrument!r}"
        )
    if linked_version not in (src.from_version, src.to_version):
        raise store.InvalidCatalogError(
            f"catalog source-clause links use {src.instrument} {linked_version}; the source "
            f"change must start or end there (got {src.from_version} -> {src.to_version})"
        )
    side: Literal["from", "to"] = "from" if linked_version == src.from_version else "to"

    diffs: dict[str, SourceDiff] = {}
    for lang in ("en", "fr"):
        try:
            diffs[lang] = diff_sources(
                source_store.get_source(session, src.instrument, src.from_version, lang),
                source_store.get_source(session, src.instrument, src.to_version, lang),
                include_text=False,
            )
        except store.NotFoundError:
            continue
    if not diffs:
        raise store.NotFoundError(
            f"source {src.instrument} {src.from_version} -> {src.to_version} is not stored"
        )
    diff = diffs.get("en") or diffs["fr"]  # reference diff: the same in both languages
    divergences = (
        [d.model_dump(mode="json") for d in cross_check(diffs["en"], diffs["fr"])]
        if len(diffs) == 2
        else []
    )
    divergent = {d["clause"] for d in divergences}

    by_clause: dict[str, list[str]] = defaultdict(list)
    for control in controls:
        for clause in _source_clauses(control):
            by_clause[clause].append(control.id)

    def link_key(old: str, new: str) -> str:
        return old if side == "from" else new

    def hit(clause: str, reason: Reason) -> bool:
        ids = by_clause.get(clause, [])
        for cid in ids:
            extra = ["language-divergence"] if clause in divergent else []
            findings.add(
                cid, Reason(reason.trigger, reason.code, reason.params, reason.flags + extra)
            )
        return bool(ids)

    for pair in diff.pairs:
        if "split" in pair.flags or "merge" in pair.flags:
            continue  # handled with the split/merge group below
        key = link_key(pair.old, pair.new)
        if "text-changed" in pair.flags:
            flags = [f for f in pair.flags if f in ("obligation-change", "renumbered")]
            params = {"old": pair.old, "new": pair.new, "score": pair.score}
            code = "clause-changed" if pair.old == pair.new else "clause-changed-renumbered"
            if not hit(key, Reason("source", code, params, flags)):
                findings.maintenance.append(
                    maintenance_item("unmapped-changed", params, clause=pair.new)
                )
        elif "renumbered" in pair.flags and side == "from" and by_clause.get(pair.old):
            findings.maintenance.append(
                maintenance_item(
                    "update-reference",
                    {"old": pair.old, "new": pair.new},
                    clause=pair.old,
                    controls=sorted(by_clause[pair.old]),
                )
            )
    for split in diff.splits:
        params = {"old": split.old, "into": list(split.into)}
        keys = [split.old] if side == "from" else split.into
        if not any(
            [hit(k, Reason("source", "clause-split", params, list(split.flags))) for k in keys]
        ):
            findings.maintenance.append(
                maintenance_item("unmapped-split", params, clause=split.old)
            )
    for merge in diff.merges:
        params = {"olds": list(merge.olds), "into": merge.into}
        keys = merge.olds if side == "from" else [merge.into]
        if not any(
            [hit(k, Reason("source", "clause-merged", params, list(merge.flags))) for k in keys]
        ):
            findings.maintenance.append(
                maintenance_item("unmapped-merge", params, clause=merge.into)
            )
    for old in diff.removed:
        params = {"clause": old, "version": src.to_version}
        if side == "from" and not hit(old, Reason("source", "clause-removed", params)):
            findings.maintenance.append(maintenance_item("removed-no-control", params, clause=old))
    for new in diff.added:
        params = {"clause": new, "version": src.to_version}
        if side == "from" or not hit(new, Reason("source", "clause-added", params)):
            findings.maintenance.append(maintenance_item("unmapped-added", params, clause=new))
    for d in divergences:
        findings.maintenance.append(
            maintenance_item(
                "language-divergence",
                {"kind": d["kind"], "en": d["en"], "fr": d["fr"]},
                clause=d["clause"],
            )
        )
    return {
        "instrument": src.instrument,
        "from": src.from_version,
        "to": src.to_version,
        "catalog_links_use": f"{src.instrument} {linked_version} ({side} side)",
        "method": METHOD,
        "threshold": THRESHOLD,
        "split_threshold": SPLIT_THRESHOLD,
        "summary": diff.summary,
        "language_divergences": len(divergences),
    }


# Fields whose change alone never triggers re-review: renumbering (links, clause labels,
# groups) and record-keeping (provenance of approved drafts, review and numbering status).
BOOKKEEPING_FIELDS: Final = frozenset(
    {
        "links",
        "group",
        "prop:label",
        "prop:hub:source-clause",
        "prop:hub:numbering-status",
        "prop:hub:review-status",
        "prop:hub:drafted-by",
        "prop:hub:approved-by",
        "prop:hub:approval-record",
    }
)


def is_substantive(change: FieldChange) -> bool:
    """A change that needs re-review: anything except renumbering, record-keeping or
    typography (wording equal after clause-diff normalization). Unknown fields count."""
    if change.field in BOOKKEEPING_FIELDS:
        return False
    if (
        change.field.startswith("part:")
        and isinstance(change.before, str)
        and isinstance(change.after, str)
    ):
        return normalize_for_match(change.before) != normalize_for_match(change.after)
    return True


def _catalog_findings(
    session: Session, request: ImpactRequest, findings: Findings, candidate: Candidate | None
) -> dict[str, Any]:
    assert request.catalog_change is not None  # noqa: S101 - caller checks
    change = request.catalog_change
    results = []
    for lang in ("en", "fr"):  # a change in either language counts
        try:
            results.append(
                diff_catalogs(
                    _document(session, request.catalog, change.from_version, lang, candidate),
                    _document(session, request.catalog, change.to_version, lang, candidate),
                    catalog=request.catalog,
                    lang=lang,
                    from_version=change.from_version,
                    to_version=change.to_version,
                )
            )
        except store.NotFoundError:
            continue
    if not results:
        raise store.NotFoundError(
            f"catalog {request.catalog} {change.from_version} -> {change.to_version} not stored"
        )
    fields: dict[str, set[str]] = defaultdict(set)
    flags: dict[str, set[str]] = defaultdict(set)
    added: set[str] = set()
    retired: set[str] = set()
    bookkeeping: set[str] = set()
    for result in results:
        for control in result.changed:
            substantive = [c for c in control.changes if is_substantive(c)]
            if not substantive:
                bookkeeping.add(control.id)
                continue
            fields[control.id].update(c.field for c in substantive)
            flags[control.id].update(
                f for c in substantive for f in c.flags if f == "obligation-change"
            )
        added.update(result.added)
        retired.update(result.retired)
    for cid in sorted(fields):
        params = {
            "from": change.from_version,
            "to": change.to_version,
            "fields": sorted(fields[cid]),
        }
        findings.add(cid, Reason("catalog", "control-changed", params, sorted(flags[cid])))
    for cid in sorted(added):
        findings.add(cid, Reason("catalog", "control-added", {"version": change.to_version}))
    findings.retired.extend(sorted(retired))
    return {
        "from": change.from_version,
        "to": change.to_version,
        "summary": results[0].summary,
        # changed only in links, numbering or provenance: no re-review (listed for audit)
        "not_reassessed": sorted(bookkeeping - set(fields) - added - retired),
    }


# --- systems ---------------------------------------------------------------------------


def _import_catalog_name(href: str) -> str | None:
    path = urlsplit(href).path
    parts = path.strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "catalogs":  # /catalogs/{name}/versions/{v}
        return parts[1]
    name = path.rsplit("/", 1)[-1]
    for suffix in (".en.json", ".fr.json", ".json"):
        if name.endswith(suffix):
            return name.removesuffix(suffix)
    return None


def _scope(
    profile: Mapping[str, Any], catalog: str, catalog_doc: Mapping[str, Any]
) -> set[str] | None:
    """Controls a profile selects from this catalog; None if the profile is for another one."""
    names = {_import_catalog_name(i["href"]) for i in profile["profile"]["imports"]}
    if catalog not in names:
        return None
    if names != {catalog}:
        raise store.InvalidCatalogError(
            f"profile imports several catalogs {sorted(map(str, names))}"
        )
    try:
        result = resolve_profile(profile, lambda _href: catalog_doc)
    except ProfileResolutionError as exc:
        raise store.InvalidCatalogError("profile could not be resolved", exc.errors) from exc
    return set(result.control_ids)


def _prop_dicts(control: ControlView) -> list[dict[str, Any]]:
    return [{"name": p.name, "ns": p.ns, "value": p.value} for p in control.props]


def _sha(value: Any) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _monitoring_findings(
    request: ImpactRequest, by_id: Mapping[str, ControlView], findings: Findings
) -> dict[str, Any]:
    assert request.monitoring is not None  # noqa: S101 - caller checks
    findings.per_system = defaultdict(set)
    measures: dict[str, set[str]] = defaultdict(set)
    unknown: set[str] = set()
    for b in request.monitoring.breaches:
        if b.control_id not in by_id:
            unknown.add(b.control_id)
            continue
        findings.per_system[b.system_id].add(b.control_id)
        measures[b.control_id] |= set(b.measures)
    for cid in sorted(measures):
        findings.add(cid, Reason("monitoring", "monitoring-breach",
                                 {"measures": sorted(measures[cid])}))  # fmt: skip
    for cid in sorted(unknown):
        findings.maintenance.append(
            maintenance_item("monitoring-unknown-control", {"control": cid})
        )
    return {
        "breaches": sorted(
            (
                {
                    "system_id": b.system_id,
                    "control_id": b.control_id,
                    "measures": sorted(set(b.measures)),
                }
                for b in request.monitoring.breaches
            ),
            key=lambda x: (x["system_id"], x["control_id"]),
        )
    }


@dataclass(frozen=True)
class Candidate:
    """A version not stored yet (a pre-publish preview): its documents per language."""

    version: str
    documents: Mapping[str, Mapping[str, Any]]


def _document(
    session: Session, name: str, version: str, lang: str, candidate: Candidate | None
) -> Mapping[str, Any]:
    if candidate is not None and version == candidate.version:
        return candidate.documents[lang]
    doc: Mapping[str, Any] = store.get_version(session, name, version, lang).document
    return doc


def build_report(
    session: Session,
    request: ImpactRequest,
    due_dates: DueDatePolicy,
    visible: frozenset[str] | None = None,
    candidate: Candidate | None = None,
) -> dict[str, Any]:
    """``visible``: the caller's tenants (None: all); other tenants' systems are left out.
    ``candidate``: a version built in memory (preview), used in place of a stored one."""
    assert request.catalog_version is not None  # noqa: S101 - validated
    catalog_doc = _document(
        session, request.catalog, request.catalog_version, request.lang, candidate
    )
    controls = [c for c in iter_controls(catalog_doc) if c.prop("status") != "withdrawn"]
    by_id = {c.id: c for c in controls}
    findings = Findings()
    triggers: dict[str, Any] = {}
    if request.source is not None:
        triggers["source"] = _source_findings(session, request, catalog_doc, controls, findings)
    if request.catalog_change is not None:
        triggers["catalog"] = _catalog_findings(session, request, findings, candidate)
    if request.monitoring is not None:
        triggers["monitoring"] = _monitoring_findings(request, by_id, findings)

    affected_controls: list[dict[str, Any]] = [
        {
            "id": cid,
            "label": by_id[cid].prop("label") if cid in by_id else None,
            "source_clauses": _source_clauses(by_id[cid]) if cid in by_id else [],
            "obligation_change": any("obligation-change" in r.flags for r in reasons),
            "reasons": [r.as_dict(request.lang) for r in reasons],
        }
        for cid, reasons in sorted(findings.controls.items())
    ]
    neutral_controls = [
        {
            "id": cid,
            "reasons": [r.neutral() for r in reasons],
        }
        for cid, reasons in sorted(findings.controls.items())
    ]
    affected_ids = {c["id"] for c in affected_controls}

    snapshot, systems = inv.current_inventory(session)
    previous_doc = (
        _document(
            session,
            request.catalog,
            request.catalog_change.from_version,
            request.lang,
            candidate,
        )
        if request.catalog_change is not None and findings.retired
        else None
    )
    profiles: dict[str, dict[str, Any]] = {}
    ranked: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    def exclude(system_id: str, code: str, **params: Any) -> None:
        entry = explain.item(f"excluded.{code}", params, system_id=system_id)
        entry["reason"] = entry["text"][request.lang]
        excluded.append(entry)

    retired_in_scope: dict[str, list[str]] = defaultdict(list)
    # Applicability (govhub_shared.applicability, from the catalog's props): a check that
    # does not apply at the system's known impact level is not in its scope; a check
    # assessed once per tenant goes to the tenant's first system that has it in scope.
    rules_by_id = {c.id: applicability.from_props(_prop_dicts(c)) for c in controls}
    tenant_claims: dict[tuple[str, str], str] = {}
    for system in systems:
        if request.tenant and system.tenant != request.tenant:
            continue
        if visible is not None and system.tenant not in visible:
            continue
        if system.lifecycle == "retired":
            exclude(system.system_id, "lifecycle-retired")
            continue
        in_scope: set[str] = set()
        previous_scope: set[str] = set()  # scope under catalog_change.from (for retirements)
        applicable = False
        for name in system.profiles:
            if name not in profiles:
                profiles[name] = inv.get_profile(session, name)
            selected = _scope(profiles[name], request.catalog, catalog_doc)
            if selected is not None:
                applicable = True
                in_scope |= selected
                if previous_doc is not None:
                    previous_scope |= _scope(profiles[name], request.catalog, previous_doc) or set()
        if not applicable:
            exclude(system.system_id, "no-profile", catalog=request.catalog)
            continue
        for cid in findings.retired:
            if cid in previous_scope:
                retired_in_scope[cid].append(system.system_id)
        level_code = applicability.level_name(system.impact_level)
        not_applicable = sorted(
            cid
            for cid in in_scope
            if cid in rules_by_id
            and rules_by_id[cid].levels
            and level_code is not None
            and level_code not in rules_by_id[cid].levels
        )
        in_scope -= set(not_applicable)
        once_per_tenant: list[dict[str, str]] = []
        for cid in sorted(in_scope):
            if cid not in rules_by_id or rules_by_id[cid].scope != "tenant":
                continue
            owner = tenant_claims.setdefault((system.tenant, cid), system.system_id)
            if owner != system.system_id:
                in_scope.discard(cid)
                once_per_tenant.append({"control": cid, "system": owner})
        hits = sorted(in_scope & affected_ids)
        if findings.per_system is not None:
            hits = sorted(set(hits) & findings.per_system.get(system.system_id, set()))
            if not hits:
                exclude(system.system_id, "no-breach")
                continue
        if not hits:
            if set(not_applicable) & affected_ids:
                exclude(system.system_id, "not-applicable-level", level=level_code)
            elif any(e["control"] in affected_ids for e in once_per_tenant):
                exclude(system.system_id, "assessed-once-per-tenant")
            else:
                exclude(system.system_id, "no-affected-control")
            continue
        ranked.append(
            {
                "system_id": system.system_id,
                "name": system.name,
                "tenant": system.tenant,
                "owner": system.owner,
                "impact_level": system.impact_label,
                "lifecycle": system.lifecycle,
                "data_gaps": list(system.data_gaps),
                "controls_in_scope": len(in_scope),
                "findings_to_review": len(hits),
                "obligation_changes": sum(
                    1 for c in affected_controls if c["id"] in hits and c["obligation_change"]
                ),
                "controls": hits,
                **(
                    {"not_applicable": [c for c in not_applicable if c in affected_ids]}
                    if set(not_applicable) & affected_ids
                    else {}
                ),
                **(
                    {
                        "assessed_once_per_tenant": [
                            e for e in once_per_tenant if e["control"] in affected_ids
                        ]
                    }
                    if any(e["control"] in affected_ids for e in once_per_tenant)
                    else {}
                ),
                "_record": system,
            }
        )
    ranked.sort(
        key=lambda s: (-inv.RANK[s["impact_level"]], -s["findings_to_review"], s["system_id"])
    )

    trigger_parts = [
        f"{t['instrument']} {t['from']} → {t['to']}"
        if k == "source"
        else f"{request.catalog} {t['from']} → {t['to']}"
        for k, t in triggers.items()
        if k != "monitoring"
    ]
    intro_key = "task.intro.monitoring" if "monitoring" in triggers else "task.intro"
    inputs = {
        "catalog": request.catalog,
        "catalog_version": request.catalog_version,
        "tenant": request.tenant,
        "as_of": request.as_of.isoformat(),
        "inventory_snapshot_hash": snapshot.content_hash,
        **({"profile_assignments_hash": h} if (h := inv.assignments_hash(session)) else {}),
        "due_date_policy": f"{due_dates.path} (PLACEHOLDER values, not policy)",
    }
    # The ID never depends on the language or on template wording: inputs, triggers,
    # coded reasons and the ranked systems only.
    report_id = _sha(
        {
            "inputs": inputs,
            "triggers": triggers,
            "affected_controls": neutral_controls,
            "systems": [s["system_id"] for s in ranked],
        }
    )[:16]
    report_core: dict[str, Any] = {
        "inputs": {**inputs, "lang": request.lang},
        "triggers": triggers,
        "affected_controls": affected_controls,
    }

    tasks: list[dict[str, Any]] = []
    for rank, entry in enumerate(ranked, start=1):
        record: inv.SystemRecord = entry.pop("_record")
        entry["rank"] = rank
        # Unknown impact level: treated as level IV (strictest) until the owner sets it.
        level = record.impact_level or 4
        due, basis = due_dates.due(record.tenant, level, request.as_of)
        if record.impact_level is None:
            basis = {
                lang: f"{explain.render('due.unknown-level', lang)}; {text}"
                for lang, text in basis.items()
            }
        task_controls = []
        for cid in entry["controls"]:
            control = by_id.get(cid)
            info = next(c for c in affected_controls if c["id"] == cid)
            task_controls.append(
                {
                    "id": cid,
                    "statement": control.part("statement") if control else None,
                    "evidence_requested": control.part("assessment-objective") if control else None,
                    "obligation_change": info["obligation_change"],
                    "reasons": info["reasons"],
                }
            )
        title = explain.both("task.title", {"n": len(task_controls), "system": record.name})
        blocks = []
        for lang in explain.LANGS:  # ServiceNow gets both languages: English, then French
            trigger = explain.join(trigger_parts, lang)
            marker = " " + explain.render("task.obligation", lang)
            blocks.append(
                "\n".join(
                    [
                        explain.render(
                            intro_key, lang, {"trigger": trigger, "catalog": request.catalog}
                        ),
                        *(
                            f"- {c['id']}{marker if c['obligation_change'] else ''}: "
                            + "; ".join(r["text"][lang] for r in c["reasons"])
                            for c in task_controls
                        ),
                    ]
                )
            )
        tasks.append(
            {
                "task_id": f"IMP-{report_id[:8]}-{record.system_id}",
                "table": "sc_task",
                "type": "reassessment",
                "title": title,
                "short_description": f"{title['en']} / {title['fr']}",
                "description": "\n\n".join(blocks),
                "assignment_group": record.tenant,
                "assigned_to": record.owner_email,
                "priority": PRIORITY[level],
                "due_date": due.isoformat(),
                "due_date_basis": f"{basis['en']} / {basis['fr']}",
                "due_date_basis_text": basis,
                "system_id": record.system_id,
                "impact_level": record.impact_label,
                "controls": task_controls,
            }
        )

    maintenance = list(findings.maintenance)
    for cid in sorted(findings.retired):
        maintenance.append(
            maintenance_item(
                "control-retired", {}, control=cid, systems=retired_in_scope.get(cid, [])
            )
        )
    for entry in maintenance:
        entry["detail"] = entry["text"][request.lang]
    by_level: dict[str, int] = defaultdict(int)
    for entry in ranked:
        by_level[entry["impact_level"]] += entry["findings_to_review"]
    return {
        "report_id": report_id,
        **report_core,
        "summary": {
            "affected_controls": len(affected_controls),
            "affected_systems": len(ranked),
            "findings_to_review": sum(s["findings_to_review"] for s in ranked),
            "findings_by_impact_level": dict(
                sorted(by_level.items(), key=lambda kv: -inv.RANK[kv[0]])
            ),
            "obligation_changes": sum(c["obligation_change"] for c in affected_controls),
            "maintenance_items": len(maintenance),
            "excluded_systems": len(excluded),
        },
        "systems": ranked,
        "tasks": tasks,
        "maintenance": maintenance,
        "excluded_systems": excluded,
    }
