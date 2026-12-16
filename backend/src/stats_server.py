"""FastAPI backend API server exposing call stats, server-side sessions, and incidents."""

import logging
import os
import threading
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import uvicorn
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import db
from data.simulate_night_dataset import (
    SIMULATE_NIGHT_DATASET,
    SIMULATION_SCENARIO_VERSION,
)
from evaluation.trust_eval import evaluate_dataset
from models.incident import (
    BulkReportIngestRequest,
    ConfirmIncidentRequest,
    EditIncidentRequest,
    IncidentRecord,
    LoginRequest,
    MergeIncidentRequest,
    ProcessingStatus,
    RejectIncidentRequest,
    ReportIngestRequest,
    SessionInfo,
    SignupRequest,
)
from pipeline.auditor import AuditorStage
from pipeline.deduper import DeduperStage
from pipeline.extractor import ExtractorStage
from pipeline.orchestrator import IncidentPipeline
from pipeline.planner import PlannerStage
from pipeline.prioritizer import PrioritizerStage
from security import sessions
from security.auth import require_admin_session, require_authenticated_session
from services.geocoder import GeocoderService
from services.slack import notify_slack_safe
from services.telephony import initiate_outbound_welfare_call

logger = logging.getLogger("stats_server")

_backend_dir = Path(__file__).resolve().parent.parent
for _env_file in (_backend_dir / ".env", _backend_dir / ".env.local"):
    if _env_file.exists():
        load_dotenv(_env_file, override=True)

SlackNotifier = Callable[..., Awaitable[bool]]
TelephonyInitiator = Callable[..., Awaitable[dict[str, str]]]


@asynccontextmanager
async def _lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Disaster Response Control Room API", version="1.0.0", lifespan=_lifespan
)

_allowed_origins_raw = os.environ.get(
    "ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
)
_allowed_origins = [o.strip() for o in _allowed_origins_raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "X-Session-Id", "Authorization"],
)


def get_extractor() -> ExtractorStage:
    return ExtractorStage()


def get_geocoder() -> GeocoderService:
    return GeocoderService()


def get_deduper() -> DeduperStage:
    return DeduperStage()


def get_prioritizer() -> PrioritizerStage:
    return PrioritizerStage()


def get_planner() -> PlannerStage:
    return PlannerStage()


def get_auditor() -> AuditorStage:
    return AuditorStage()


def get_slack_notifier() -> SlackNotifier:
    return notify_slack_safe


def get_telephony_initiator() -> TelephonyInitiator:
    return initiate_outbound_welfare_call


def _extract_session_id(request: Request, x_session_id: str | None) -> str | None:
    return x_session_id or request.cookies.get("session-id")


def _build_pipeline(
    extractor: ExtractorStage,
    geocoder: GeocoderService,
    deduper: DeduperStage,
    prioritizer: PrioritizerStage,
    planner: PlannerStage,
    auditor: AuditorStage,
    slack_notifier: SlackNotifier,
) -> IncidentPipeline:
    return IncidentPipeline(
        extractor=extractor,
        prioritizer=prioritizer,
        deduper=deduper,
        planner=planner,
        auditor=auditor,
        geocoder=geocoder,
        slack_notifier=slack_notifier,
    )


@app.get("/api/stats")
def get_stats() -> dict[str, int]:
    """Preserve existing call stats endpoint used by the dashboard."""
    return db.get_call_stats()


@app.post("/api/auth/signup", response_model=SessionInfo, status_code=201)
def auth_signup(payload: SignupRequest) -> SessionInfo:
    try:
        return sessions.signup_and_create_session(payload)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/auth/login", response_model=SessionInfo)
def auth_login(payload: LoginRequest) -> SessionInfo:
    session = sessions.authenticate_and_create_session(payload)
    if not session:
        admin_username = os.environ.get("ADMIN_USERNAME", "operator")
        user_pass_env = os.environ.get("USER_PASSCODE", "").strip()
        ident = payload.identifier.strip()
        if (
            ident
            and ident.lower() != admin_username.lower()
            and not user_pass_env
            and db.get_user_by_username(ident) is None
        ):
            raise HTTPException(
                status_code=401,
                detail="Account not found. Please sign up to create your account.",
                headers={"X-Auth-Code": "USER_NOT_FOUND"},
            )
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return session


@app.get("/api/auth/session", response_model=SessionInfo)
def auth_session(
    request: Request,
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> SessionInfo:
    sid = _extract_session_id(request, x_session_id)
    session = sessions.validate_session(sid)
    if not session:
        raise HTTPException(status_code=401, detail="Session missing or expired")
    return session


@app.post("/api/auth/logout")
def auth_logout(
    request: Request,
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> dict[str, bool]:
    sid = _extract_session_id(request, x_session_id)
    revoked = sessions.revoke_session(sid)
    return {"revoked": revoked}


@app.post("/api/reports")
async def create_report(
    payload: ReportIngestRequest,
    request: Request,
    response: Response,
    extractor: Annotated[ExtractorStage, Depends(get_extractor)],
    geocoder: Annotated[GeocoderService, Depends(get_geocoder)],
    deduper: Annotated[DeduperStage, Depends(get_deduper)],
    prioritizer: Annotated[PrioritizerStage, Depends(get_prioritizer)],
    planner: Annotated[PlannerStage, Depends(get_planner)],
    auditor: Annotated[AuditorStage, Depends(get_auditor)],
    slack_notifier: Annotated[SlackNotifier, Depends(get_slack_notifier)],
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> dict:
    sid = _extract_session_id(request, x_session_id)
    session = sessions.validate_session(sid)
    if session and not payload.user_id:
        payload = payload.model_copy(update={"user_id": session.subject_id})

    pipeline = _build_pipeline(
        extractor, geocoder, deduper, prioritizer, planner, auditor, slack_notifier
    )
    result = await pipeline.process_report(payload)
    response.status_code = 201 if result.created else 200
    return result.model_dump()


@app.post("/api/reports/bulk")
async def create_bulk_reports(
    payload: BulkReportIngestRequest,
    request: Request,
    extractor: Annotated[ExtractorStage, Depends(get_extractor)],
    geocoder: Annotated[GeocoderService, Depends(get_geocoder)],
    deduper: Annotated[DeduperStage, Depends(get_deduper)],
    prioritizer: Annotated[PrioritizerStage, Depends(get_prioritizer)],
    planner: Annotated[PlannerStage, Depends(get_planner)],
    auditor: Annotated[AuditorStage, Depends(get_auditor)],
    slack_notifier: Annotated[SlackNotifier, Depends(get_slack_notifier)],
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> dict:
    sid = _extract_session_id(request, x_session_id)
    session = sessions.validate_session(sid)
    pipeline = _build_pipeline(
        extractor, geocoder, deduper, prioritizer, planner, auditor, slack_notifier
    )

    results: list[dict] = []
    created_count = 0
    duplicate_count = 0
    failed_count = 0

    for item in payload.reports:
        req_item = (
            item.model_copy(update={"user_id": session.subject_id})
            if session and not item.user_id
            else item
        )
        res = await pipeline.process_report(req_item)
        if res.created:
            created_count += 1
        else:
            duplicate_count += 1
        if res.incident.processing_status == ProcessingStatus.EXTRACTION_FAILED:
            failed_count += 1
        results.append(res.model_dump())

    return {
        "total": len(results),
        "created_count": created_count,
        "duplicate_count": duplicate_count,
        "failed_count": failed_count,
        "results": results,
    }


@app.get("/api/incidents")
def get_incidents(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    priority: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    include_simulated: bool = Query(default=True),
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> dict[str, list[dict]]:
    sid = _extract_session_id(request, x_session_id)
    session = sessions.validate_session(sid)
    # Prevent cross-citizen PII leakage: citizen sessions only see their own reports.
    if session and session.role == "user":
        items = db.list_incidents(
            limit=limit,
            priority=priority,
            verification_status=verification_status,
            include_simulated=include_simulated,
            user_id=session.subject_id,
        )
        own_items: list[dict] = []
        for item in items:
            own_reports = [
                sr for sr in item.source_reports if sr.user_id == session.subject_id
            ]
            scoped = item.model_copy(
                update={
                    "source_reports": own_reports,
                    "audit_logs": [],
                }
            )
            own_items.append(scoped.model_dump())
        return {"incidents": own_items}

    items = db.list_incidents(
        limit=limit,
        priority=priority,
        verification_status=verification_status,
        include_simulated=include_simulated,
    )
    return {"incidents": [item.model_dump() for item in items]}


@app.get("/api/incidents/{incident_id}", response_model=IncidentRecord)
def get_incident(incident_id: int) -> IncidentRecord:
    incident = db.get_incident_by_id(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@app.get("/api/incidents/{incident_id}/duplicates")
def get_incident_duplicates(incident_id: int) -> dict[str, list[dict]]:
    if not db.get_incident_by_id(incident_id, include_children=False):
        raise HTTPException(status_code=404, detail="Incident not found")
    return {"duplicates": db.get_duplicate_links(incident_id)}


@app.get("/api/incidents/{incident_id}/priority-history")
def get_incident_priority_history(incident_id: int) -> dict[str, list[dict]]:
    if not db.get_incident_by_id(incident_id, include_children=False):
        raise HTTPException(status_code=404, detail="Incident not found")
    return {"priority_history": db.get_priority_history(incident_id)}


@app.get("/api/incidents/{incident_id}/resources")
def get_incident_resources(incident_id: int) -> dict:
    if not db.get_incident_by_id(incident_id, include_children=False):
        raise HTTPException(status_code=404, detail="Incident not found")
    return {
        "auto_dispatch_enabled": False,
        "suggested_resources": db.get_resource_recommendations(incident_id),
    }


@app.get("/api/incidents/{incident_id}/audit")
def get_incident_audit(
    incident_id: int,
    _admin: Annotated[SessionInfo, Depends(require_admin_session)],
) -> dict[str, list[dict]]:
    if not db.get_incident_by_id(incident_id, include_children=False):
        raise HTTPException(status_code=404, detail="Incident not found")
    return {"audit_logs": [a.model_dump() for a in db.get_audit_logs(incident_id)]}


@app.post("/api/incidents/{incident_id}/confirm", response_model=IncidentRecord)
async def confirm_incident_endpoint(
    incident_id: int,
    payload: ConfirmIncidentRequest,
    admin: Annotated[SessionInfo, Depends(require_admin_session)],
    slack_notifier=Depends(get_slack_notifier),
) -> IncidentRecord:
    try:
        updated = db.confirm_incident(
            incident_id,
            operator_id=admin.subject_id,
            note=payload.note,
            verify_location=payload.verify_location,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Incident not found")
    await slack_notifier(updated, is_confirmed_update=True)
    return updated


@app.patch("/api/incidents/{incident_id}", response_model=IncidentRecord)
def edit_incident_endpoint(
    incident_id: int,
    payload: EditIncidentRequest,
    admin: Annotated[SessionInfo, Depends(require_admin_session)],
) -> IncidentRecord:
    try:
        updated = db.edit_incident(
            incident_id,
            operator_id=admin.subject_id,
            patch=payload,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Incident not found")
    return updated


@app.post("/api/incidents/{incident_id}/reject", response_model=IncidentRecord)
def reject_incident_endpoint(
    incident_id: int,
    payload: RejectIncidentRequest,
    admin: Annotated[SessionInfo, Depends(require_admin_session)],
) -> IncidentRecord:
    updated = db.reject_incident(
        incident_id,
        operator_id=admin.subject_id,
        reason=payload.reason,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Incident not found")
    return updated


@app.post("/api/incidents/{incident_id}/merge", response_model=IncidentRecord)
def merge_incident_endpoint(
    incident_id: int,
    payload: MergeIncidentRequest,
    admin: Annotated[SessionInfo, Depends(require_admin_session)],
) -> IncidentRecord:
    try:
        updated = db.merge_incidents(
            incident_id,
            payload.target_incident_id,
            operator_id=admin.subject_id,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Incident not found")
    return updated


class SimulationStepRequest(BaseModel):
    """Step payload selecting one labelled scenario report by sim_id."""

    sim_id: str = Field(min_length=1, max_length=64)
    run_tag: str = Field(default="default", min_length=1, max_length=64)


@app.get("/api/simulation/dataset")
def get_simulation_dataset(
    _admin: Annotated[SessionInfo, Depends(require_admin_session)],
) -> dict:
    """Return the timestamp-ordered Simulate Night synthetic scenario dataset."""
    return {
        "scenario_version": SIMULATION_SCENARIO_VERSION,
        "total": len(SIMULATE_NIGHT_DATASET),
        "items": [item.model_dump() for item in SIMULATE_NIGHT_DATASET],
    }


@app.post("/api/simulation/step")
async def run_simulation_step(
    payload: SimulationStepRequest,
    _admin: Annotated[SessionInfo, Depends(require_admin_session)],
    extractor: Annotated[ExtractorStage, Depends(get_extractor)],
    geocoder: Annotated[GeocoderService, Depends(get_geocoder)],
    deduper: Annotated[DeduperStage, Depends(get_deduper)],
    prioritizer: Annotated[PrioritizerStage, Depends(get_prioritizer)],
    planner: Annotated[PlannerStage, Depends(get_planner)],
    auditor: Annotated[AuditorStage, Depends(get_auditor)],
    slack_notifier: Annotated[SlackNotifier, Depends(get_slack_notifier)],
) -> dict:
    """Replay a single labelled report through the exact production 5-stage pipeline."""
    item = next(
        (row for row in SIMULATE_NIGHT_DATASET if row.sim_id == payload.sim_id),
        None,
    )
    if not item:
        raise HTTPException(status_code=404, detail="Simulation scenario item not found")

    pipeline = _build_pipeline(
        extractor, geocoder, deduper, prioritizer, planner, auditor, slack_notifier
    )
    ingest_req = ReportIngestRequest(
        original_message=item.original_message,
        ticket_reference=f"SIM-{item.sim_id.upper()}-{payload.run_tag[:12]}",
        idempotency_key=f"sim:{payload.run_tag}:{item.sim_id}",
        source_channel=item.source_channel,
        user_id=item.user_id,
        is_simulated=True,
    )
    result = await pipeline.process_report(ingest_req)
    inc_id = result.incident.id
    return {
        "scenario": item.model_dump(),
        "result": result.model_dump(),
        "suggested_resources": db.get_resource_recommendations(inc_id),
        "duplicate_links": db.get_duplicate_links(inc_id),
    }


@app.post("/api/simulation/reset")
def reset_simulation(
    _admin: Annotated[SessionInfo, Depends(require_admin_session)],
) -> dict[str, int]:
    """Delete simulated incidents while leaving all real citizen reports untouched."""
    deleted = db.delete_simulated_incidents()
    return {"deleted_incidents": deleted}


@app.get("/api/evaluation/latest")
def get_latest_evaluation(
    _admin: Annotated[SessionInfo, Depends(require_admin_session)],
) -> dict:
    """Return latest persisted Trust evaluation run and history (never fabricated)."""
    latest = db.get_latest_evaluation_run()
    history = db.list_evaluation_runs(limit=5)
    return {
        "latest": latest,
        "history": [
            {
                "id": h["id"],
                "eval_version": h["eval_version"],
                "dataset_size": h["dataset_size"],
                "created_at": h["created_at"],
                "extraction_accuracy": h["metrics"].get("extraction_accuracy"),
                "priority_agreement": h["metrics"].get("priority_agreement"),
                "hallucination_rate": h["metrics"].get("hallucination_rate"),
            }
            for h in history
        ],
    }


@app.post("/api/evaluation/run")
async def trigger_evaluation_run(
    _admin: Annotated[SessionInfo, Depends(require_admin_session)],
    extractor: Annotated[ExtractorStage, Depends(get_extractor)],
    geocoder: Annotated[GeocoderService, Depends(get_geocoder)],
) -> dict:
    """Execute reproducible Trust evaluation against the golden dataset and persist results."""
    metrics = await evaluate_dataset(
        extractor=extractor,
        geocoder=geocoder,
        persist_to_active_db=True,
    )
    return {
        "latest": db.get_latest_evaluation_run(),
        "metrics": metrics,
    }


class OutboundCallRequest(BaseModel):
    """Dashboard-triggered outbound Twilio SIP welfare call request."""

    phone_number: str = Field(min_length=7, max_length=24)


@app.post("/api/outbound-call")
async def trigger_outbound_call(
    payload: OutboundCallRequest,
    session: Annotated[SessionInfo, Depends(require_authenticated_session)],
    initiator: Annotated[TelephonyInitiator, Depends(get_telephony_initiator)],
) -> dict[str, str]:
    """Initiate an authenticated outbound Twilio SIP call to Pooja from the dashboard."""
    try:
        return await initiator(
            payload.phone_number,
            requested_by=f"{session.role}:{session.subject_id}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def start_stats_server(port: int | None = None) -> None:
    """Start the FastAPI HTTP server in a background daemon thread."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    resolved_port = port if port is not None else int(os.environ.get("PORT", "8089"))
    config = uvicorn.Config(app, host="0.0.0.0", port=resolved_port, log_level="warning")
    server = uvicorn.Server(config)

    def _run() -> None:
        try:
            server.run()
        except OSError as exc:
            logger.warning("Stats server on port %d skipped (%s)", resolved_port, exc)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    logger.info("API server running on http://localhost:%d", port)
