"""Monitoring of data, models and outputs: plain code, no model.

Teams supply measured values (the MLflow connector in connector-hub, or an upload); the
hub never computes them from raw data. Each value is judged against the threshold in force
for that department and system (``data/config/monitoring.toml`` defaults, PLACEHOLDER,
overridden by versions a tenant-admin sets) and stored with a copy of that threshold.

A monitoring check (a control mapped to measures in the config) is:

- not met when the latest recent result of any mapped measure is a breach;
- unable to determine when any mapped measure has no recent result (or none is mapped);
- met when every mapped measure's latest recent result is within its threshold.

"Recent" means observed within ``window_days`` before the as-of date. Missing data is
never treated as met.
"""

from __future__ import annotations

import math
import tomllib
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Final, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from assessment_engine import messages as msg
from assessment_engine.models import MonitoringResult, MonitoringThreshold

KINDS: Final = ("accuracy", "fairness", "consistency", "safety", "data-quality")
DIRECTIONS: Final = ("min", "max", "max-drop")
MAPPING_STATUSES: Final = ("proposed-unverified", "confirmed", "synthetic")
ALL_SYSTEMS: Final = "*"
Outcome = Literal["within", "breach"]


class MonitoringConfigError(ValueError):
    pass


class MeasurementError(ValueError):
    pass


@dataclass(frozen=True)
class Measure:
    code: str
    kind: str
    en: str
    fr: str
    unit: str
    direction: str
    threshold: float
    baseline: float | None


@dataclass(frozen=True)
class Mapping:
    catalog: str
    control: str
    measures: tuple[str, ...]
    status: str


@dataclass
class MonitoringConfig:
    measures: dict[str, Measure]
    mappings: list[Mapping]
    window_days: int
    status: str
    path: str
    by_control: dict[tuple[str, str], Mapping] = field(default_factory=dict)

    def mapping(self, catalog: str, control: str) -> Mapping | None:
        return self.by_control.get((catalog, control))

    def view(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "status": self.status,
            "window_days": self.window_days,
            "measures": {
                m.code: {
                    "kind": m.kind,
                    "en": m.en,
                    "fr": m.fr,
                    "unit": m.unit,
                    "direction": m.direction,
                    "threshold": m.threshold,
                    "baseline": m.baseline,
                }
                for m in self.measures.values()
            },
            "mappings": [
                {
                    "catalog": m.catalog,
                    "control": m.control,
                    "measures": list(m.measures),
                    "status": m.status,
                }
                for m in self.mappings
            ],
        }


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise MonitoringConfigError(f"{where}: expected a finite number, got {value!r}")
    return float(value)


def load_config(path: Path) -> MonitoringConfig:
    data = tomllib.loads(path.read_text("utf-8"))
    meta = data.get("meta", {})
    measures: dict[str, Measure] = {}
    for code, raw in data.get("measures", {}).items():
        where = f"{path.name}: measures.{code}"
        if raw.get("kind") not in KINDS:
            raise MonitoringConfigError(f"{where}: kind must be one of {KINDS}")
        if raw.get("direction") not in DIRECTIONS:
            raise MonitoringConfigError(f"{where}: direction must be one of {DIRECTIONS}")
        if not raw.get("en") or not raw.get("fr"):
            raise MonitoringConfigError(f"{where}: needs en and fr names")
        baseline = raw.get("baseline")
        if raw["direction"] == "max-drop" and baseline is None:
            raise MonitoringConfigError(f"{where}: max-drop needs a baseline")
        measures[code] = Measure(
            code=code,
            kind=raw["kind"],
            en=raw["en"],
            fr=raw["fr"],
            unit=raw.get("unit", ""),
            direction=raw["direction"],
            threshold=_number(raw.get("threshold"), where),
            baseline=None if baseline is None else _number(baseline, where),
        )
    mappings: list[Mapping] = []
    by_control: dict[tuple[str, str], Mapping] = {}
    for i, raw in enumerate(data.get("mapping", [])):
        where = f"{path.name}: mapping[{i}]"
        unknown = [m for m in raw.get("measures", []) if m not in measures]
        if not raw.get("measures") or unknown:
            raise MonitoringConfigError(f"{where}: unknown or no measures {unknown}")
        if raw.get("status") not in MAPPING_STATUSES:
            raise MonitoringConfigError(f"{where}: status must be one of {MAPPING_STATUSES}")
        key = (str(raw["catalog"]), str(raw["control"]))
        if key in by_control:
            raise MonitoringConfigError(f"{where}: {key} is mapped twice")
        mapping = Mapping(key[0], key[1], tuple(raw["measures"]), raw["status"])
        mappings.append(mapping)
        by_control[key] = mapping
    return MonitoringConfig(
        measures=measures,
        mappings=mappings,
        window_days=int(meta.get("window_days", 30)),
        status=str(meta.get("status", "UNSPECIFIED")),
        path=str(path),
        by_control=by_control,
    )


# --- thresholds ------------------------------------------------------------------------


def _latest_threshold(
    session: Session, tenant: str, system_id: str, measure: str
) -> MonitoringThreshold | None:
    return session.scalars(
        select(MonitoringThreshold)
        .where(
            MonitoringThreshold.tenant == tenant,
            MonitoringThreshold.system_id == system_id,
            MonitoringThreshold.measure == measure,
        )
        .order_by(MonitoringThreshold.version.desc())
        .limit(1)
    ).first()


def threshold_in_force(
    session: Session, config: MonitoringConfig, tenant: str, system_id: str, measure: str
) -> dict[str, Any]:
    """The system's own threshold, else the department's, else the config default."""
    m = config.measures[measure]
    scopes = [("system", system_id)] if system_id != ALL_SYSTEMS else []
    for scope, sid in [*scopes, ("tenant", ALL_SYSTEMS)]:
        row = _latest_threshold(session, tenant, sid, measure)
        if row is not None:
            return {
                "direction": m.direction,
                "threshold": row.threshold,
                "baseline": row.baseline,
                "scope": scope,
                "version": row.version,
                "id": row.id,
                "status": "set",
                "set_by": row.set_by,
                "set_at": row.set_at.isoformat(),
            }
    return {
        "direction": m.direction,
        "threshold": m.threshold,
        "baseline": m.baseline,
        "scope": "default",
        "version": 0,
        "id": None,
        "status": config.status,
    }


def set_threshold(
    session: Session,
    config: MonitoringConfig,
    *,
    tenant: str,
    system_id: str,
    measure: str,
    threshold: float,
    baseline: float | None,
    note: str,
    who: str,
    now: datetime | None = None,
) -> MonitoringThreshold:
    """A new version (the old ones stay: every result points at the one it used)."""
    if measure not in config.measures:
        raise MeasurementError(f"unknown measure {measure!r}")
    _number(threshold, "threshold")
    if baseline is not None:
        _number(baseline, "baseline")
    current = threshold_in_force(session, config, tenant, system_id, measure)
    if config.measures[measure].direction == "max-drop" and baseline is None:
        baseline = current["baseline"]
        if baseline is None:
            raise MeasurementError(f"{measure}: a drop is measured from a baseline; give one")
    latest = _latest_threshold(session, tenant, system_id, measure)
    row = MonitoringThreshold(
        tenant=tenant,
        system_id=system_id,
        measure=measure,
        version=(latest.version if latest else 0) + 1,
        threshold=float(threshold),
        baseline=None if baseline is None else float(baseline),
        note=note[:500],
        set_by=who[:128],
        set_at=now or datetime.now(UTC),
    )
    session.add(row)
    session.flush()
    return row


def judge(value: float, threshold: dict[str, Any]) -> Outcome:
    limit = float(threshold["threshold"])
    if threshold["direction"] == "min":
        return "breach" if value < limit else "within"
    if threshold["direction"] == "max":
        return "breach" if value > limit else "within"
    return "breach" if float(threshold["baseline"]) - value > limit else "within"


# --- results ---------------------------------------------------------------------------


def record(
    session: Session,
    config: MonitoringConfig,
    *,
    tenant: str,
    system_id: str,
    entries: list[dict[str, Any]],
    source: str,
    who: str,
    now: datetime | None = None,
) -> tuple[list[MonitoringResult], list[str]]:
    """Judge and store each value; one the system already holds (same measure, time,
    source and value: a re-run of a sync) is skipped and returned as a duplicate."""
    now = now or datetime.now(UTC)
    rows = []
    duplicates: list[str] = []
    for i, entry in enumerate(entries):
        where = f"result {i + 1}"
        measure = str(entry.get("measure", ""))
        if measure not in config.measures:
            raise MeasurementError(f"{where}: unknown measure {measure!r}")
        try:
            value = _number(entry.get("value"), where)
        except MonitoringConfigError as exc:
            raise MeasurementError(str(exc)) from exc
        observed = entry.get("observed_at")
        observed_at = observed if isinstance(observed, datetime) else _parse_time(observed, where)
        if observed_at > now + timedelta(days=1):
            raise MeasurementError(f"{where}: observed_at is in the future")
        source_of = str(entry.get("source") or source)[:255]
        if _already_recorded(session, system_id, measure, observed_at, source_of, value):
            duplicates.append(measure)
            continue
        threshold = threshold_in_force(session, config, tenant, system_id, measure)
        rows.append(
            MonitoringResult(
                id=str(uuid.uuid4()),
                tenant=tenant,
                system_id=system_id,
                measure=measure,
                value=value,
                observed_at=observed_at,
                source=source_of,
                model_version=(
                    str(entry["model_version"])[:100] if entry.get("model_version") else None
                ),
                recorded_by=who[:128],
                recorded_at=now,
                threshold=threshold,
                outcome=judge(value, threshold),
            )
        )
    session.add_all(rows)
    session.flush()
    return rows, duplicates


def _already_recorded(
    session: Session, system_id: str, measure: str, observed_at: datetime, source: str,
    value: float,
) -> bool:  # fmt: skip
    """The same value from the same source for the same time (a re-run of a sync)."""
    found = session.scalar(
        select(func.count()).select_from(MonitoringResult).where(
            MonitoringResult.system_id == system_id, MonitoringResult.measure == measure,
            MonitoringResult.observed_at == observed_at, MonitoringResult.source == source,
            MonitoringResult.value == value,
        )
    )  # fmt: skip
    return bool(found)


def _parse_time(value: Any, where: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise MeasurementError(f"{where}: observed_at must be an ISO date or time") from exc
    if len(str(value)) == 10:  # a date: end of that day
        parsed = datetime.combine(parsed.date(), time(23, 59, 59))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def result_view(row: MonitoringResult) -> dict[str, Any]:
    return {
        "id": row.id,
        "system_id": row.system_id,
        "measure": row.measure,
        "value": row.value,
        "observed_at": row.observed_at.isoformat(),
        "source": row.source,
        "model_version": row.model_version,
        "recorded_by": row.recorded_by,
        "recorded_at": row.recorded_at.isoformat(),
        "threshold": row.threshold,
        "outcome": row.outcome,
    }


def history(
    session: Session, system_id: str, measure: str | None = None, limit: int = 200
) -> list[MonitoringResult]:
    query = select(MonitoringResult).where(MonitoringResult.system_id == system_id)
    if measure:
        query = query.where(MonitoringResult.measure == measure)
    order = (MonitoringResult.observed_at.desc(), MonitoringResult.recorded_at.desc())
    return list(session.scalars(query.order_by(*order).limit(limit)))


def latest(
    session: Session, system_id: str, as_of: date, window_days: int
) -> dict[str, MonitoringResult]:
    """Each measure's latest result observed in the window ending on ``as_of``."""
    end = datetime.combine(as_of, time.max, tzinfo=UTC)
    start = datetime.combine(as_of - timedelta(days=window_days), time.min, tzinfo=UTC)
    ranked = (
        select(
            MonitoringResult.id,
            func.row_number()
            .over(
                partition_by=MonitoringResult.measure,
                order_by=(MonitoringResult.observed_at.desc(), MonitoringResult.recorded_at.desc()),
            )
            .label("n"),
        )
        .where(
            MonitoringResult.system_id == system_id,
            MonitoringResult.observed_at >= start,
            MonitoringResult.observed_at <= end,
        )
        .subquery()
    )
    rows = session.scalars(
        select(MonitoringResult)
        .join(ranked, ranked.c.id == MonitoringResult.id)
        .where(ranked.c.n == 1)
    )
    return {r.measure: r for r in rows}


# --- the monitoring check --------------------------------------------------------------


@dataclass
class CheckOutcome:
    control_id: str
    verdict: str
    reason: str
    measures: list[dict[str, Any]]
    mapping_status: str | None
    window_days: int = 30

    def rationale(self) -> dict[str, str]:
        out = {}
        for lang in msg.LANGS:
            if self.reason == "no-mapping":
                out[lang] = msg.render("monitoring.no-mapping", lang)
                continue
            wanted = {"breach": "breach", "no-recent-result": "no-recent-result"}.get(self.reason)
            shown = [m for m in self.measures if wanted is None or m["outcome"] == wanted]
            if self.reason == "no-recent-result":
                names = msg.join([m["measure"] for m in shown], lang)
                text = msg.render("monitoring.missing", lang, days=self.window_days, measures=names)
            else:
                parts = [
                    msg.render("monitoring.measure", lang, measure=m["measure"],
                               value=msg.value(float(m["value"]), lang),
                               threshold=msg.value(float(m["threshold"]["threshold"]), lang))
                    for m in shown
                ]  # fmt: skip
                key = "monitoring.breach" if self.reason == "breach" else "monitoring.met"
                text = msg.render(key, lang, measures=msg.join(parts, lang))
            if self.mapping_status == "proposed-unverified":
                text += " " + msg.render("monitoring.unverified", lang)
            out[lang] = text
        return out

    def as_dict(self) -> dict[str, Any]:
        return {
            "control_id": self.control_id,
            "verdict": self.verdict,
            "reason": self.reason,
            "mapping_status": self.mapping_status,
            "measures": self.measures,
            "rationale": self.rationale(),
        }


def check(
    session: Session,
    config: MonitoringConfig,
    *,
    system_id: str,
    catalog: str,
    control_id: str,
    as_of: date,
    recent: dict[str, MonitoringResult] | None = None,
) -> CheckOutcome:
    mapping = config.mapping(catalog, control_id)
    if mapping is None:
        return CheckOutcome(control_id, "unable-to-determine", "no-mapping", [], None)
    recent = recent if recent is not None else latest(session, system_id, as_of, config.window_days)
    measures: list[dict[str, Any]] = []
    missing: list[str] = []
    breached: list[str] = []
    for code in mapping.measures:
        row = recent.get(code)
        if row is None:
            missing.append(code)
            measures.append({"measure": code, "outcome": "no-recent-result"})
            continue
        if row.outcome == "breach":
            breached.append(code)
        measures.append(
            {
                "measure": code,
                "outcome": row.outcome,
                "value": row.value,
                "observed_at": row.observed_at.isoformat(),
                "result_id": row.id,
                "threshold": row.threshold,
            }
        )
    if breached:
        verdict, reason = "not-met", "breach"
    elif missing:
        verdict, reason = "unable-to-determine", "no-recent-result"
    else:
        verdict, reason = "met", "within-thresholds"
    return CheckOutcome(control_id, verdict, reason, measures, mapping.status, config.window_days)


def breaches(
    session: Session,
    config: MonitoringConfig,
    *,
    system_ids: list[str],
    as_of: date,
    catalog: str | None = None,
) -> list[dict[str, Any]]:
    """For each system, the mapped checks with a breach (the input of a monitoring impact
    report): system, catalog, control, breached measures. Missing data is not a breach."""
    out = []
    for system_id in sorted(set(system_ids)):
        recent = latest(session, system_id, as_of, config.window_days)
        if not recent:
            continue
        for mapping in config.mappings:
            if catalog and mapping.catalog != catalog:
                continue
            hit = sorted(
                m for m in mapping.measures if m in recent and recent[m].outcome == "breach"
            )
            if hit:
                out.append(
                    {
                        "system_id": system_id,
                        "catalog": mapping.catalog,
                        "control_id": mapping.control,
                        "measures": hit,
                        "mapping_status": mapping.status,
                    }
                )
    return out
