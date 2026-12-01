"""Monitoring endpoints: measures, thresholds per department and system, measured results
(upload or the MLflow connector), monitoring checks and breaches. See monitoring.py."""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Final

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from assessment_engine import monitoring
from assessment_engine.access import (
    METADATA_READERS,
    AnySignedIn,
    PrincipalDep,
    Systems,
    check_system,
    visible_tenants,
)
from assessment_engine.config import get_settings
from assessment_engine.db import get_session
from assessment_engine.models import ACCESS_LOG, MonitoringResult
from govhub_shared import accesslog, tenancy
from govhub_shared.auth import GOVERNANCE_OFFICER, REVIEWER, SYSTEM_OWNER, TENANT_ADMIN, Principal
from govhub_shared.auth.web import forbidden, require, require_in_tenant

SERVICE: Final = "assessment-engine"
# Services that may record results for any system (the MLflow connector).
RECORDING_SERVICES: Final = ("connector-hub",)
MAX_CSV_BYTES: Final = 1024 * 1024

router = APIRouter(tags=["monitoring"])
scoped_session = tenancy.tenant_session(get_session, visible_tenants)
ReadSession = Annotated[Session, Depends(scoped_session)]
BreachReader = Annotated[
    Principal,
    Depends(require(GOVERNANCE_OFFICER, REVIEWER, services=("control-centre-service",))),
]


def get_monitoring_config() -> monitoring.MonitoringConfig:
    """Overridden in tests."""
    return monitoring.load_config(Path(get_settings().monitoring_config_path))


Config = Annotated[monitoring.MonitoringConfig, Depends(get_monitoring_config)]


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


@router.get("/monitoring/config")
def monitoring_config(config: Config, who: AnySignedIn) -> dict[str, Any]:
    """The measures the hub knows (default thresholds: PLACEHOLDER) and which checks each
    measure supports (mapping status: proposed-unverified, confirmed or synthetic)."""
    return config.view()


@router.get("/systems/{system_id}/monitoring")
def system_monitoring(
    system_id: str,
    session: ReadSession,
    config: Config,
    who: PrincipalDep,
    systems: Systems,
    as_of: date,
) -> dict[str, Any]:
    """Each measure's threshold in force and latest recent result, and every monitoring
    check with its verdict (plain code, no model)."""
    tenant = check_system(systems, who, system_id, *METADATA_READERS)
    recent = monitoring.latest(session, system_id, as_of, config.window_days)
    measures = []
    for code in config.measures:
        row = recent.get(code)
        measures.append(
            {
                "measure": code,
                "threshold": monitoring.threshold_in_force(
                    session, config, tenant, system_id, code
                ),
                "latest": monitoring.result_view(row) if row is not None else None,
            }
        )
    checks = [
        monitoring.check(
            session,
            config,
            system_id=system_id,
            catalog=m.catalog,
            control_id=m.control,
            as_of=as_of,
            recent=recent,
        ).as_dict()
        | {"catalog": m.catalog}
        for m in config.mappings
    ]
    return {
        "system_id": system_id,
        "tenant": tenant,
        "as_of": as_of.isoformat(),
        "window_days": config.window_days,
        "measures": measures,
        "checks": checks,
    }


@router.get("/systems/{system_id}/monitoring/history")
def monitoring_history(
    system_id: str,
    session: ReadSession,
    who: PrincipalDep,
    systems: Systems,
    measure: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    """Every recorded result (newest first), each with the threshold it was judged by."""
    check_system(systems, who, system_id, *METADATA_READERS)
    rows = monitoring.history(session, system_id, measure, limit)
    return {"system_id": system_id, "results": [monitoring.result_view(r) for r in rows]}


class ThresholdBody(BaseModel):
    threshold: float
    baseline: float | None = None
    note: str = Field(default="", max_length=500)


def _set_threshold(
    session: Session,
    config: monitoring.MonitoringConfig,
    who: Principal,
    tenant: str,
    system_id: str,
    measure: str,
    body: ThresholdBody,
) -> dict[str, Any]:
    try:
        row = monitoring.set_threshold(
            session,
            config,
            tenant=tenant,
            system_id=system_id,
            measure=measure,
            threshold=body.threshold,
            baseline=body.baseline,
            note=body.note,
            who=who.id,
        )
    except (monitoring.MeasurementError, monitoring.MonitoringConfigError) as exc:
        raise _bad(exc) from exc
    accesslog.record(
        session,
        ACCESS_LOG,
        service=SERVICE,
        tenant=tenant,
        who=who,
        action="monitoring.threshold",
        target={"system": system_id, "measure": measure, "version": row.version},
    )
    session.commit()
    return monitoring.threshold_in_force(session, config, tenant, system_id, measure)


@router.put("/systems/{system_id}/monitoring/thresholds/{measure}")
def put_system_threshold(
    system_id: str,
    measure: str,
    body: ThresholdBody,
    session: ReadSession,
    config: Config,
    who: PrincipalDep,
    systems: Systems,
) -> dict[str, Any]:
    """A new threshold version for one system (tenant-admin; logged)."""
    tenant = check_system(systems, who, system_id, TENANT_ADMIN)
    return _set_threshold(session, config, who, tenant, system_id, measure, body)


@router.put("/monitoring/tenants/{tenant}/thresholds/{measure}")
def put_tenant_threshold(
    tenant: str,
    measure: str,
    body: ThresholdBody,
    session: ReadSession,
    config: Config,
    who: PrincipalDep,
) -> dict[str, Any]:
    """A new threshold version for all the department's systems (tenant-admin; logged)."""
    if who.kind != "user" or tenant not in who.tenants:
        raise HTTPException(404, f"tenant {tenant} not found")
    require_in_tenant(who, tenant, TENANT_ADMIN)
    return _set_threshold(session, config, who, tenant, monitoring.ALL_SYSTEMS, measure, body)


def _recording_tenant(systems: Systems, who: Principal, system_id: str) -> str:
    """System owners record their systems' results; the MLflow connector any system's."""
    if who.kind == "service":
        if who.id not in RECORDING_SERVICES or not who.all_tenants:
            raise forbidden("only the connector service records results", "service")
        tenant = systems.tenant_of(system_id)
        if tenant is None:
            raise HTTPException(404, f"system {system_id} not found")
        return tenant
    return check_system(systems, who, system_id, SYSTEM_OWNER)


class ResultsBody(BaseModel):
    results: list[dict[str, Any]] = Field(min_length=1, max_length=1000)
    source: str = Field(default="upload", max_length=255)


@router.post("/systems/{system_id}/measurements", status_code=201)
def post_measurements(
    system_id: str,
    session: ReadSession,
    config: Config,
    who: PrincipalDep,
    systems: Systems,
    body: Annotated[ResultsBody, Body()],
) -> dict[str, Any]:
    """Record measured values: [{"measure", "value", "observed_at", "model_version"?,
    "source"?}]. Each is judged against the threshold in force; the recorder is kept
    (conflict of interest, like facts)."""
    tenant = _recording_tenant(systems, who, system_id)
    return _record(session, config, who, tenant, system_id, body.results, body.source)


@router.post("/systems/{system_id}/measurements/csv", status_code=201)
async def post_measurements_csv(
    system_id: str,
    session: ReadSession,
    config: Config,
    who: PrincipalDep,
    systems: Systems,
    file: Annotated[UploadFile, File(description="CSV: measure,value,observed_at[,model_version]")],
) -> dict[str, Any]:
    """The same as JSON, from a CSV file (teams without MLflow)."""
    tenant = _recording_tenant(systems, who, system_id)
    data = await file.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise HTTPException(413, "the CSV file is larger than 1 MB")
    try:
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise HTTPException(422, "the file is not a UTF-8 CSV") from exc
    entries = []
    for row in rows:
        try:
            value: Any = float(row.get("value") or "")
        except ValueError:
            value = row.get("value")
        entries.append({**row, "value": value})
    if not entries:
        raise HTTPException(422, "the CSV file has no rows")
    return _record(session, config, who, tenant, system_id, entries, "upload:csv")


def _record(
    session: Session,
    config: monitoring.MonitoringConfig,
    who: Principal,
    tenant: str,
    system_id: str,
    entries: list[dict[str, Any]],
    source: str,
) -> dict[str, Any]:
    try:
        rows, duplicates = monitoring.record(
            session,
            config,
            tenant=tenant,
            system_id=system_id,
            entries=entries,
            source=source,
            who=who.id,
        )
    except monitoring.MeasurementError as exc:
        raise _bad(exc) from exc
    session.commit()
    return {
        "system_id": system_id,
        "recorded": len(rows),
        "duplicates": len(duplicates),
        "breaches": sum(r.outcome == "breach" for r in rows),
        "results": [monitoring.result_view(r) for r in rows],
    }


@router.get("/monitoring/breaches")
def get_breaches(
    session: ReadSession,
    config: Config,
    who: BreachReader,
    as_of: date,
    catalog: Annotated[str | None, Query()] = None,
    tenant: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """Mapped checks whose latest recent result is a breach, per system (input of a
    monitoring impact report). A reviewer sees their tenants' systems; a governance officer
    and the hub's monitoring job see every tenant's (system IDs and measure codes only)."""
    if who.kind == "service" or who.has(GOVERNANCE_OFFICER):
        with tenancy.widened(session, tenancy.ALL_TENANTS):
            return _breaches(session, config, None, as_of, catalog, tenant)
    return _breaches(session, config, who.tenants_with(REVIEWER), as_of, catalog, tenant)


def _breaches(
    session: Session,
    config: monitoring.MonitoringConfig,
    tenants: frozenset[str] | None,
    as_of: date,
    catalog: str | None,
    tenant: str | None,
) -> dict[str, Any]:
    query = select(MonitoringResult.system_id).distinct()
    if tenants is not None:
        query = query.where(MonitoringResult.tenant.in_(sorted(tenants)))
    if tenant:
        query = query.where(MonitoringResult.tenant == tenant)
    ids = sorted(session.scalars(query))
    found = monitoring.breaches(session, config, system_ids=ids, as_of=as_of, catalog=catalog)
    return {"as_of": as_of.isoformat(), "window_days": config.window_days, "breaches": found}
