"""Complete 5-stage pipeline orchestrator: Extractor -> Prioritizer -> Deduper -> Planner -> Auditor."""

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field

import db
from config.priority_rules_v1 import RULESET_VERSION
from models.incident import (
    IncidentRecord,
    LocationStatus,
    ProcessingStatus,
    ReportIngestRequest,
    VerificationStatus,
)
from pipeline.auditor import AuditorStage
from pipeline.deduper import DeduperStage
from pipeline.extractor import ExtractorStage
from pipeline.planner import PlannerStage
from pipeline.prioritizer import PrioritizerStage
from prompts.auditor_v1 import PROMPT_VERSION as AUDITOR_VERSION
from prompts.extractor_v1 import PROMPT_VERSION as EXTRACTOR_VERSION
from security.pii import mask_text_pii
from services.flags import evaluate_flags
from services.geocoder import GeocoderService, GeocodingResult, is_valid_coordinates
from services.slack import notify_slack_safe

logger = logging.getLogger("pipeline.orchestrator")

SlackNotifier = Callable[..., Awaitable[bool]]


class StageTrace(BaseModel):
    """Execution trace for a single pipeline stage."""

    stage: str
    status: str
    version: str | None = None
    duration_ms: float = 0.0
    summary: dict[str, Any] = Field(default_factory=dict)


class PipelineResult(BaseModel):
    """Typed end-to-end result returned by IncidentPipeline."""

    created: bool
    dedupe_outcome: str
    is_duplicate_location_update: bool
    message: str
    incident: IncidentRecord
    stage_traces: list[StageTrace] = Field(default_factory=list)


class IncidentPipeline:
    """Orchestrates Extractor -> Prioritizer -> Deduper -> Planner -> Auditor with isolation."""

    def __init__(
        self,
        *,
        extractor: ExtractorStage | None = None,
        prioritizer: PrioritizerStage | None = None,
        deduper: DeduperStage | None = None,
        planner: PlannerStage | None = None,
        auditor: AuditorStage | None = None,
        geocoder: GeocoderService | None = None,
        slack_notifier: SlackNotifier | None = None,
    ) -> None:
        self.extractor = extractor or ExtractorStage()
        self.prioritizer = prioritizer or PrioritizerStage()
        self.deduper = deduper or DeduperStage()
        self.planner = planner or PlannerStage()
        self.auditor = auditor or AuditorStage()
        self.geocoder = geocoder or GeocoderService()
        self.slack_notifier = slack_notifier or notify_slack_safe

    async def _notify_slack_isolated(
        self, incident: IncidentRecord, *, is_duplicate_location_update: bool
    ) -> None:
        if incident.verification_status != VerificationStatus.CONFIRMED:
            return
        try:
            await self.slack_notifier(
                incident, is_duplicate_location_update=is_duplicate_location_update
            )
        except Exception as exc:
            logger.error(
                "Slack notification failed for ticket=%s (%s)",
                incident.ticket_reference,
                type(exc).__name__,
            )

    def _run_planner(
        self,
        incident: IncidentRecord,
        traces: list[StageTrace],
        *,
        combined_text: str | None = None,
    ) -> None:
        t0 = time.perf_counter()
        try:
            recs = self.planner.recommend(
                incident.extracted,
                priority_category=incident.priority_category,
                original_message=combined_text or incident.original_message,
                people_affected_override=incident.people_affected,
                injuries_override=incident.injuries,
                resources_override=incident.resources_required,
            )
            db.save_resource_recommendations(
                incident.id, [r.model_dump() for r in recs]
            )
            traces.append(
                StageTrace(
                    stage="PLANNER",
                    status="ok",
                    version="catalogue-v1.0",
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    summary={"suggested_count": len(recs), "auto_dispatch": False},
                )
            )
        except Exception as exc:
            logger.error("Planner failed for %s: %s", incident.ticket_reference, exc)
            traces.append(
                StageTrace(
                    stage="PLANNER",
                    status="failed",
                    version="catalogue-v1.0",
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    summary={"error": type(exc).__name__},
                )
            )

    def _run_auditor(
        self, incident: IncidentRecord, traces: list[StageTrace]
    ) -> IncidentRecord:
        t0 = time.perf_counter()
        try:
            findings = self.auditor.audit(
                original_message=incident.original_message,
                extracted=incident.extracted,
            )
            audited = db.record_audit_findings(
                incident.id,
                auditor_version=findings.auditor_version,
                passed=findings.passed,
                requires_human_review=findings.requires_human_review,
                added_flags=findings.added_flags,
                issues=findings.issues,
            )
            traces.append(
                StageTrace(
                    stage="AUDITOR",
                    status="ok",
                    version=AUDITOR_VERSION,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    summary={
                        "passed": findings.passed,
                        "requires_human_review": findings.requires_human_review,
                        "added_flags": findings.added_flags,
                    },
                )
            )
            return audited or incident
        except Exception as exc:
            logger.error("Auditor failed for %s: %s", incident.ticket_reference, exc)
            db.append_audit_log(
                incident.id,
                "system",
                "auditor",
                "AUDIT_ERROR",
                {"error": str(exc)[:300]},
            )
            traces.append(
                StageTrace(
                    stage="AUDITOR",
                    status="failed",
                    version=AUDITOR_VERSION,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    summary={"error": type(exc).__name__},
                )
            )
            return db.get_incident_by_id(incident.id) or incident

    async def process_report(self, payload: ReportIngestRequest) -> PipelineResult:
        """Run a citizen report through all 5 stages with idempotency and failure isolation."""
        traces: list[StageTrace] = []
        masked_preview = mask_text_pii(payload.original_message)[:80]

        incident, created = db.ingest_raw_report(payload)
        if not created:
            logger.info(
                "Idempotent replay for ticket=%s channel=%s",
                incident.ticket_reference,
                payload.source_channel,
            )
            return PipelineResult(
                created=False,
                dedupe_outcome="IDEMPOTENT_REPLAY",
                is_duplicate_location_update=False,
                message=f"Existing ticket {incident.ticket_reference} returned idempotently.",
                incident=incident,
                stage_traces=traces,
            )

        # Stage 1: EXTRACTOR (Gemini primary + Groq fallback)
        t_ext = time.perf_counter()
        ext_res = await self.extractor.extract(incident.original_message)
        traces.append(
            StageTrace(
                stage="EXTRACTOR",
                status="ok" if ext_res.success else "failed",
                version=EXTRACTOR_VERSION,
                duration_ms=round((time.perf_counter() - t_ext) * 1000, 2),
                summary={
                    "provider": ext_res.llm_provider_used,
                    "fallback_reason": ext_res.fallback_reason,
                },
            )
        )

        if not ext_res.success or ext_res.extracted is None:
            failed = db.mark_processing_failure(
                incident.id,
                ext_res.error or "Extraction failed",
                status=ProcessingStatus.EXTRACTION_FAILED,
                actor_id="extractor",
            )
            current = failed or incident
            t_pri = time.perf_counter()
            p_fail = self.prioritizer.score(
                None, original_message=current.original_message, processing_failed=True
            )
            current = (
                db.save_priority_result(
                    current.id,
                    priority_category=p_fail.priority_category,
                    priority_score=p_fail.priority_score,
                    priority_reason=p_fail.priority_reason,
                    ruleset_version=p_fail.ruleset_version,
                )
                or current
            )
            traces.append(
                StageTrace(
                    stage="PRIORITIZER",
                    status="ok",
                    version=RULESET_VERSION,
                    duration_ms=round((time.perf_counter() - t_pri) * 1000, 2),
                    summary={
                        "category": p_fail.priority_category.value,
                        "fallback": True,
                    },
                )
            )
            if is_valid_coordinates(payload.user_latitude, payload.user_longitude):
                lat = float(payload.user_latitude)  # type: ignore[arg-type]
                lon = float(payload.user_longitude)  # type: ignore[arg-type]
                loc_label = f"Device GPS ({lat:.4f}, {lon:.4f})"
                current = (
                    db.save_geocoding_result(
                        current.id,
                        location_text=loc_label,
                        normalized_location_key=f"gps_{lat:.3f}_{lon:.3f}",
                        latitude=lat,
                        longitude=lon,
                        location_status=LocationStatus.GEOCODED_UNVERIFIED,
                    )
                    or current
                )
            self._run_planner(current, traces)
            final_inc = self._run_auditor(current, traces)
            db.append_audit_log(
                final_inc.id,
                "system",
                "orchestrator",
                "PIPELINE_TRACE",
                {"traces": [t.model_dump() for t in traces]},
            )
            final_inc = db.get_incident_by_id(final_inc.id) or final_inc
            if final_inc.verification_status == VerificationStatus.CONFIRMED:
                await self.slack_notifier(final_inc, is_duplicate_location_update=False)
            return PipelineResult(
                created=True,
                dedupe_outcome="NEW_INCIDENT",
                is_duplicate_location_update=False,
                message="Persisted for manual review after extraction failure.",
                incident=final_inc,
                stage_traces=traces,
            )

        current = (
            db.save_extraction_result(
                incident.id,
                ext_res.extracted,
                prompt_version=ext_res.prompt_version,
                model_name=ext_res.model_name,
                llm_provider_used=ext_res.llm_provider_used,
                fallback_reason=ext_res.fallback_reason,
                latency_ms=ext_res.latency_ms,
            )
            or incident
        )

        # Stage 2: PRIORITIZER
        t_pri = time.perf_counter()
        p_decision = self.prioritizer.score(
            ext_res.extracted, original_message=current.original_message
        )
        current = (
            db.save_priority_result(
                current.id,
                priority_category=p_decision.priority_category,
                priority_score=p_decision.priority_score,
                priority_reason=p_decision.priority_reason,
                ruleset_version=p_decision.ruleset_version,
            )
            or current
        )
        traces.append(
            StageTrace(
                stage="PRIORITIZER",
                status="ok",
                version=RULESET_VERSION,
                duration_ms=round((time.perf_counter() - t_pri) * 1000, 2),
                summary={
                    "category": p_decision.priority_category.value,
                    "score": p_decision.priority_score,
                },
            )
        )

        # Location intelligence & deterministic flags:
        # 1. Browser GPS coordinates (if user enabled location)
        # 2. Plain place name / AI-extracted location geocoded via GeocoderService
        geo = await self.geocoder.geocode(
            ext_res.extracted.location, ext_res.extracted.location_evidence
        )
        if is_valid_coordinates(payload.user_latitude, payload.user_longitude):
            lat = float(payload.user_latitude)  # type: ignore[arg-type]
            lon = float(payload.user_longitude)  # type: ignore[arg-type]
            loc_label = geo.location_text or f"Device GPS ({lat:.4f}, {lon:.4f})"
            loc_key = geo.normalized_location_key or f"gps_{lat:.3f}_{lon:.3f}"
            geo = GeocodingResult(
                location_text=loc_label,
                normalized_location_key=loc_key,
                latitude=lat,
                longitude=lon,
                resolved_display_name=geo.resolved_display_name or loc_label,
                location_status=LocationStatus.GEOCODED_UNVERIFIED,
                provider="device_geolocation",
            )
        current = (
            db.save_geocoding_result(
                current.id,
                location_text=geo.location_text,
                normalized_location_key=geo.normalized_location_key,
                latitude=geo.latitude,
                longitude=geo.longitude,
                location_status=geo.location_status,
            )
            or current
        )
        flags, needs_human = evaluate_flags(
            original_message=current.original_message,
            extracted=ext_res.extracted,
            location_status=geo.location_status,
            existing_flags=current.flags,
        )
        current = (
            db.update_flags_and_verification(
                current.id, flags=flags, needs_human_verification=needs_human
            )
            or current
        )

        # Stage 3: DEDUPER
        t_ded = time.perf_counter()
        candidates = db.list_active_dedupe_candidates(is_simulated=payload.is_simulated)
        decision = self.deduper.evaluate(
            user_id=payload.user_id,
            original_message=current.original_message,
            extracted=ext_res.extracted,
            geocoding=geo,
            candidates=candidates,
            current_incident_id=current.id,
        )
        resolved = db.apply_dedupe_decision(
            provisional_incident_id=current.id,
            outcome=decision.outcome,
            target_incident_id=decision.target_incident_id,
            similarity_score=decision.similarity_score,
            reason=decision.reason,
            user_id=payload.user_id,
        )
        final_inc = resolved or current
        traces.append(
            StageTrace(
                stage="DEDUPER",
                status="ok",
                version="deduper-v1.0",
                duration_ms=round((time.perf_counter() - t_ded) * 1000, 2),
                summary={
                    "outcome": decision.outcome,
                    "similarity_score": decision.similarity_score,
                },
            )
        )

        if decision.outcome == "SAME_USER_DUPLICATE_BLOCKED":
            logger.info(
                "Blocked same-user duplicate for ticket=%s preview=%s",
                final_inc.ticket_reference,
                masked_preview,
            )
            return PipelineResult(
                created=False,
                dedupe_outcome=decision.outcome,
                is_duplicate_location_update=False,
                message=decision.reason,
                incident=final_inc,
                stage_traces=traces,
            )

        if decision.outcome == "AUTO_LINKED_EXISTING":
            combined_text = (
                " ".join(sr.original_message for sr in final_inc.source_reports)
                or final_inc.original_message
            )
            re_decision = self.prioritizer.score(
                final_inc.extracted,
                original_message=combined_text,
                people_affected_override=final_inc.people_affected,
                injuries_override=final_inc.injuries,
                resources_override=final_inc.resources_required,
            )
            final_inc = (
                db.save_priority_result(
                    final_inc.id,
                    priority_category=re_decision.priority_category,
                    priority_score=re_decision.priority_score,
                    priority_reason=re_decision.priority_reason,
                    ruleset_version=re_decision.ruleset_version,
                )
                or final_inc
            )
            self._run_planner(final_inc, traces, combined_text=combined_text)
            final_inc = self._run_auditor(final_inc, traces)
            db.append_audit_log(
                final_inc.id,
                "system",
                "orchestrator",
                "PIPELINE_TRACE",
                {"traces": [t.model_dump() for t in traces]},
            )
            final_inc = db.get_incident_by_id(final_inc.id) or final_inc
            await self._notify_slack_isolated(
                final_inc, is_duplicate_location_update=True
            )
            return PipelineResult(
                created=False,
                dedupe_outcome=decision.outcome,
                is_duplicate_location_update=True,
                message=decision.reason,
                incident=final_inc,
                stage_traces=traces,
            )

        # Stage 4 & 5: PLANNER & AUDITOR
        self._run_planner(final_inc, traces)
        final_inc = self._run_auditor(final_inc, traces)
        db.append_audit_log(
            final_inc.id,
            "system",
            "orchestrator",
            "PIPELINE_TRACE",
            {"traces": [t.model_dump() for t in traces]},
        )
        final_inc = db.get_incident_by_id(final_inc.id) or final_inc
        await self._notify_slack_isolated(final_inc, is_duplicate_location_update=False)

        logger.info(
            "Pipeline completed ticket=%s priority=%s verification=%s preview=%s",
            final_inc.ticket_reference,
            final_inc.priority_category.value,
            final_inc.verification_status.value,
            masked_preview,
        )
        return PipelineResult(
            created=True,
            dedupe_outcome=decision.outcome,
            is_duplicate_location_update=False,
            message=decision.reason,
            incident=final_inc,
            stage_traces=traces,
        )
