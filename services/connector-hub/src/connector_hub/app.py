"""FastAPI application for the connector hub (internal network only)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from connector_hub import inventory, notify_api
from connector_hub.config import get_settings
from connector_hub.db import get_session
from connector_hub.engine_results import EngineResultsError, HttpEngineResults
from connector_hub.mapping import Mapping, load_mapping
from connector_hub.mlflow_connector import (
    MLflowClient,
    load_mlflow_config,
    load_mlflow_mapping,
    sync_models,
)
from connector_hub.mlflow_connector.sync import ResultSink
from connector_hub.models import ACCESS_LOG
from connector_hub.servicenow import (
    ConnectorConfigError,
    ServiceNowClient,
    ServiceNowError,
    display,
    load_config,
    value,
)
from connector_hub.task_sync import TaskRequest, sync_impact_report, upsert_request
from connector_hub.tasks import TaskWriter
from govhub_shared import accesslog
from govhub_shared.auth import AUDITOR, GOVERNANCE_OFFICER, REVIEWER, TENANT_ADMIN, Principal
from govhub_shared.auth.client import trust_store
from govhub_shared.auth.web import install, require

app = FastAPI(title="Canadian AI Governance Hub - Connector hub", version="0.1.0")
app.include_router(notify_api.router)
app.include_router(accesslog.router(ACCESS_LOG, notify_api.scoped_session))


def get_client() -> ServiceNowClient:
    """Overridden in tests. Configuration is read per request so health works without it."""
    return ServiceNowClient(load_config())


def get_mapping() -> Mapping:
    return load_mapping(Path(get_settings().mapping_path))


Client = Annotated[ServiceNowClient, Depends(get_client)]
MappingDep = Annotated[Mapping, Depends(get_mapping)]


@app.exception_handler(ConnectorConfigError)
def _config_error(_request: Request, exc: ConnectorConfigError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(ServiceNowError)
def _servicenow_error(_request: Request, exc: ServiceNowError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": str(exc)})


# Who may call what (docs/access-matrix.md), from internal tokens.
SyncTrigger = Annotated[
    Principal, Depends(require(TENANT_ADMIN, services=("control-centre-service",)))
]
ReportTasks = Annotated[
    Principal,
    Depends(require(GOVERNANCE_OFFICER, services=("review-desk", "control-centre-service"))),
]
DeskOnly = Annotated[Principal, Depends(require(services=("review-desk",)))]
MLflowTrigger = Annotated[
    Principal, Depends(require(GOVERNANCE_OFFICER, services=("control-centre-service",)))
]
NoteReader = Annotated[
    Principal,
    Depends(
        require(REVIEWER, TENANT_ADMIN, AUDITOR, GOVERNANCE_OFFICER, services=("review-desk",))
    ),
]

# Internal tokens (GOVHUB_TRUST_FILE); without them protected endpoints answer 503.
_trust = trust_store()
if _trust is not None:
    install(app, "connector-hub", _trust)


@app.get("/health", tags=["ops"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", tags=["ops"])
def ready(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    """The notification database answers (the outbox and the log live there)."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ready"}


@app.post("/inventory/sync", tags=["inventory"])
def sync_inventory(
    who: SyncTrigger, client: Client, mapping: MappingDep, dry_run: bool = False
) -> dict[str, Any]:
    """Pull the AI systems from ServiceNow, push them to the rulebook as a new inventory
    snapshot, and create/update/close data-gap tasks. ``dry_run`` only pulls."""
    result = inventory.pull_inventory(client, mapping)
    summary: dict[str, Any] = {
        "source": f"servicenow:{client.config.host}",
        "systems": len(result.systems),
        "rejected": result.rejected,
        "data_gaps": result.gaps,
    }
    if dry_run:
        summary["preview"] = result.systems
        return summary
    summary["rulebook"] = inventory.push_to_rulebook(
        get_settings().rulebook_url, result, summary["source"]
    )
    writer = TaskWriter(client, mapping)
    summary["data_gap_tasks"] = inventory.sync_data_gap_tasks(writer, result)
    summary["warnings"] = writer.warnings
    return summary


@app.post("/tasks/sync-impact-report", tags=["tasks"])
def sync_report_tasks(
    who: ReportTasks,
    client: Client,
    mapping: MappingDep,
    report: Annotated[dict[str, Any], Body(description="A rulebook impact report")],
) -> dict[str, Any]:
    """Create or update one ServiceNow task per impact-report task. Idempotent: tasks are
    matched by the report's task_id (stored as correlation_id); a re-sync never reopens a
    task someone has moved on."""
    return sync_impact_report(TaskWriter(client, mapping), report)


@app.post("/tasks", tags=["tasks"])
def upsert_task(
    who: DeskOnly, client: Client, mapping: MappingDep, request: TaskRequest
) -> dict[str, Any]:
    """Create or update a single hub task (used by review-desk for remediation and
    evidence requests)."""
    writer = TaskWriter(client, mapping)
    return {**upsert_request(writer, request), "warnings": writer.warnings}


@app.get("/tasks/notes", tags=["tasks"])
def list_notes(
    who: NoteReader, client: Client, mapping: MappingDep, type: str = "reassessment"
) -> list[dict[str, str]]:
    """Work notes of the hub's tasks of one type (used to read decision-log checkpoints)."""
    fields = mapping.task_fields
    rows = client.query(
        mapping.task_table,
        f"{fields['type']}={type}^{fields['correlation_display']}={mapping.correlation_display}",
        ["number", fields["correlation_id"], fields["work_notes"]],
    )
    return [
        {
            "number": display(r, "number"),
            "correlation_id": value(r, fields["correlation_id"]),
            "work_notes": display(r, fields["work_notes"]),
        }
        for r in rows
    ]


@app.post("/tasks/{correlation_id}/notes", tags=["tasks"])
def add_note(
    correlation_id: str,
    who: DeskOnly,
    client: Client,
    mapping: MappingDep,
    text: Annotated[str, Body(embed=True, min_length=1)],
    state: Annotated[str | None, Body(embed=True)] = None,
) -> dict[str, Any]:
    """Append a work note; optionally set the state by name (e.g. closed_complete)."""
    if state is not None and state not in mapping.task_states:
        raise HTTPException(422, f"unknown state {state!r}; one of {sorted(mapping.task_states)}")
    try:
        return TaskWriter(client, mapping).note(correlation_id, text, state)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


def get_mlflow() -> MLflowClient:
    """Overridden in tests. Configuration is read per request (MLFLOW_*, .env.mlflow)."""
    return MLflowClient(load_mlflow_config())


def get_results_sink() -> ResultSink:
    return HttpEngineResults(get_settings().assessment_engine_url)


@app.post("/mlflow/sync", tags=["mlflow"])
def sync_mlflow(
    who: MLflowTrigger,
    client: Annotated[MLflowClient, Depends(get_mlflow)],
    sink: Annotated[ResultSink, Depends(get_results_sink)],
) -> dict[str, Any]:
    """Pull each mapped model's latest version, its run metrics and artifact metadata (never
    the artifacts) and record the mapped metrics as monitoring results in the assessment
    engine (judged there against each department's thresholds)."""
    mappings = load_mlflow_mapping(Path(get_settings().mlflow_mapping_path))
    try:
        return sync_models(client, mappings, sink)
    except EngineResultsError as exc:
        raise HTTPException(502, str(exc)) from exc
