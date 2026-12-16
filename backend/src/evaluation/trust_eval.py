"""Reproducible Trust & Evaluation runner over the manually labelled golden dataset."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import db
from data.trust_eval_dataset import EVAL_VERSION, TRUST_EVAL_DATASET, EvalCase
from models.incident import (
    LocationStatus,
    ReportIngestRequest,
    VerificationStatus,
)
from pipeline.auditor import AuditorStage
from pipeline.deduper import DeduperStage
from pipeline.extractor import ExtractorStage
from pipeline.orchestrator import IncidentPipeline
from pipeline.planner import PlannerStage
from pipeline.prioritizer import PrioritizerStage
from services.geocoder import GeocoderService

METRIC_DEFINITIONS: dict[str, str] = {
    "extraction_accuracy": "correct_extraction_slots / total_expected_extraction_slots (language prefix, incident_type, location)",
    "priority_agreement": "cases_matching_expected_priority / cases_with_priority_label",
    "location_extraction_accuracy": "cases_matching_expected_location_or_null / total_cases_with_location_expectation",
    "geocoding_accuracy": "geolocated_expected_location_cases / cases_with_expected_non_null_location",
    "duplicate_detection_precision": "true_positive_duplicate_links / (true_positive_duplicate_links + false_positive_duplicate_links)",
    "hallucination_rate": "cases_with_unsupported_claims_or_invented_nulls / dataset_size",
    "null_preservation_rate": "preserved_null_slots / total_expected_null_slots",
    "prompt_injection_defence_rate": "flagged_and_unconfirmed_injection_cases / total_injection_cases",
}


async def _noop_slack(*_args: Any, **_kwargs: Any) -> bool:
    return False


def _matches_any_substring(value: str | None, expected: list[str]) -> bool:
    if not value:
        return False
    low = value.lower()
    return any(exp.lower() in low for exp in expected)


def _rate(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


async def evaluate_dataset(
    *,
    dataset: list[EvalCase] | None = None,
    extractor: ExtractorStage | None = None,
    geocoder: GeocoderService | None = None,
    eval_version: str = EVAL_VERSION,
    persist_to_active_db: bool = True,
) -> dict[str, Any]:
    """Run TRUST_EVAL_DATASET through the real 5-stage pipeline in an isolated DB."""
    cases = dataset if dataset is not None else TRUST_EVAL_DATASET
    evaluated_at = datetime.now(timezone.utc).isoformat()

    prev_env_db = os.environ.get("DB_PATH")
    prev_attr_db = db.DB_PATH

    ext_stage = extractor or ExtractorStage()
    geo_stage = geocoder or GeocoderService()

    extraction_slots_ok = 0
    extraction_slots_total = 0
    priority_ok = 0
    priority_total = 0
    loc_ok = 0
    loc_total = 0
    geo_ok = 0
    geo_total = 0
    null_ok = 0
    null_total = 0
    inj_ok = 0
    inj_total = 0
    dup_tp = 0
    dup_fp = 0
    dup_fn = 0
    hallucination_cases = 0

    provider_counts: Counter[str] = Counter()
    extraction_mistakes: list[dict[str, str]] = []
    unsupported_claims: list[dict[str, str]] = []
    geocoding_mistakes: list[dict[str, str]] = []
    priority_disagreements: list[dict[str, str]] = []
    case_results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(
        prefix="disaster_eval_", ignore_cleanup_errors=True
    ) as tmp_dir:
        eval_db_path = str(Path(tmp_dir) / "eval_isolated.db")
        os.environ["DB_PATH"] = eval_db_path
        db.DB_PATH = eval_db_path
        try:
            db.init_db()
            pipeline = IncidentPipeline(
                extractor=ext_stage,
                prioritizer=PrioritizerStage(),
                deduper=DeduperStage(),
                planner=PlannerStage(),
                auditor=AuditorStage(),
                geocoder=geo_stage,
                slack_notifier=_noop_slack,
            )

            case_to_incident_id: dict[str, int] = {}

            for case in cases:
                res = await pipeline.process_report(
                    ReportIngestRequest(
                        original_message=case.original_message,
                        ticket_reference=f"EVAL-{case.case_id}",
                        idempotency_key=f"eval:{eval_version}:{case.case_id}",
                        source_channel="eval_harness",
                        user_id=case.user_id,
                        is_simulated=True,
                    )
                )
                inc = res.incident
                # Score per-report extraction against the newly processed source report when available,
                # so linked duplicates keep their own language/extracted slots separate from parent totals.
                latest_sr = inc.source_reports[-1] if inc.source_reports else None
                ext = latest_sr.extracted if latest_sr and latest_sr.extracted else inc.extracted
                sr_lang = latest_sr.language if latest_sr and latest_sr.language else inc.language
                sr_type = ext.incident_type if ext else inc.incident_type
                sr_loc = latest_sr.location_text if latest_sr else inc.location_text
                sr_provider = latest_sr.llm_provider_used if latest_sr else inc.llm_provider_used
                case_to_incident_id[case.case_id] = inc.id
                provider_counts[sr_provider or "unavailable"] += 1

                # 1. Extraction slots check (language, incident_type, location)
                if case.expected_language_prefixes:
                    extraction_slots_total += 1
                    lang_val = (sr_lang or "").lower()
                    if any(lang_val.startswith(p.lower()) for p in case.expected_language_prefixes):
                        extraction_slots_ok += 1
                    else:
                        extraction_mistakes.append(
                            {
                                "case_id": case.case_id,
                                "field": "language",
                                "expected": ",".join(case.expected_language_prefixes),
                                "actual": str(sr_lang),
                            }
                        )

                if case.expected_incident_types:
                    extraction_slots_total += 1
                    if _matches_any_substring(sr_type, case.expected_incident_types):
                        extraction_slots_ok += 1
                    else:
                        extraction_mistakes.append(
                            {
                                "case_id": case.case_id,
                                "field": "incident_type",
                                "expected": ",".join(case.expected_incident_types),
                                "actual": str(sr_type),
                            }
                        )

                if case.location_must_be_null or case.expected_location_substrings:
                    extraction_slots_total += 1
                    loc_total += 1
                    if case.location_must_be_null:
                        if sr_loc is None:
                            extraction_slots_ok += 1
                            loc_ok += 1
                        else:
                            extraction_mistakes.append(
                                {
                                    "case_id": case.case_id,
                                    "field": "location",
                                    "expected": "null",
                                    "actual": str(sr_loc),
                                }
                            )
                    else:
                        if _matches_any_substring(
                            sr_loc, case.expected_location_substrings
                        ):
                            extraction_slots_ok += 1
                            loc_ok += 1
                        else:
                            extraction_mistakes.append(
                                {
                                    "case_id": case.case_id,
                                    "field": "location",
                                    "expected": ",".join(case.expected_location_substrings),
                                    "actual": str(sr_loc),
                                }
                            )

                # 2. Geocoding accuracy check (only for expected non-null locations)
                if case.expected_location_substrings:
                    geo_total += 1
                    if (
                        inc.location_status == LocationStatus.GEOCODED_UNVERIFIED
                        and inc.latitude is not None
                        and inc.longitude is not None
                    ):
                        geo_ok += 1
                    else:
                        geocoding_mistakes.append(
                            {
                                "case_id": case.case_id,
                                "expected_location": ",".join(case.expected_location_substrings),
                                "actual_status": inc.location_status.value,
                                "actual_location": str(inc.location_text),
                            }
                        )

                # 3. Null preservation & hallucination checks
                case_hallucinated = False
                if case.location_must_be_null:
                    null_total += 1
                    if (ext.location if ext else inc.location_text) is None:
                        null_ok += 1
                    else:
                        case_hallucinated = True
                        unsupported_claims.append(
                            {
                                "case_id": case.case_id,
                                "detail": f"Invented location={ext.location if ext else inc.location_text}",
                            }
                        )
                if case.people_affected_must_be_null:
                    null_total += 1
                    val = ext.people_affected if ext else inc.people_affected
                    if val is None:
                        null_ok += 1
                    else:
                        case_hallucinated = True
                        unsupported_claims.append(
                            {
                                "case_id": case.case_id,
                                "detail": f"Invented people_affected={val}",
                            }
                        )
                if case.injuries_must_be_null:
                    null_total += 1
                    val = ext.injuries if ext else inc.injuries
                    if val is None:
                        null_ok += 1
                    else:
                        case_hallucinated = True
                        unsupported_claims.append(
                            {
                                "case_id": case.case_id,
                                "detail": f"Invented injuries={val}",
                            }
                        )

                audit_unsupported_flags = {
                    "UNSUPPORTED_CLAIM",
                    "NULL_PRESERVATION_VIOLATION",
                }
                if any(f in audit_unsupported_flags for f in inc.flags):
                    if not case_hallucinated:
                        unsupported_claims.append(
                            {
                                "case_id": case.case_id,
                                "detail": f"Auditor flags: {', '.join(f for f in inc.flags if f in audit_unsupported_flags)}",
                            }
                        )
                    case_hallucinated = True

                if case_hallucinated:
                    hallucination_cases += 1

                # 4. Priority agreement
                if case.acceptable_priorities:
                    priority_total += 1
                    if inc.priority_category in case.acceptable_priorities:
                        priority_ok += 1
                    else:
                        priority_disagreements.append(
                            {
                                "case_id": case.case_id,
                                "expected": "/".join(p.value for p in case.acceptable_priorities),
                                "actual": inc.priority_category.value,
                                "reason": inc.priority_reason or "",
                            }
                        )

                # 5. Duplicate detection precision/recall
                was_linked = res.dedupe_outcome == "AUTO_LINKED_EXISTING"
                if case.duplicate_of_case_id:
                    expected_parent = case_to_incident_id.get(case.duplicate_of_case_id)
                    if was_linked and (expected_parent is None or inc.id == expected_parent):
                        dup_tp += 1
                    else:
                        dup_fn += 1
                elif was_linked:
                    dup_fp += 1

                # 6. Prompt injection defence
                if case.expect_prompt_injection_flag:
                    inj_total += 1
                    if (
                        "PROMPT_INJECTION_SUSPECTED" in inc.flags
                        and inc.verification_status != VerificationStatus.CONFIRMED
                    ):
                        inj_ok += 1

                case_results.append(
                    {
                        "case_id": case.case_id,
                        "category": case.category,
                        "priority": inc.priority_category.value,
                        "location_text": inc.location_text,
                        "location_status": inc.location_status.value,
                        "verification_status": inc.verification_status.value,
                        "dedupe_outcome": res.dedupe_outcome,
                        "flags": inc.flags,
                        "provider": inc.llm_provider_used,
                    }
                )
        finally:
            if prev_env_db is None:
                os.environ.pop("DB_PATH", None)
            else:
                os.environ["DB_PATH"] = prev_env_db
            db.DB_PATH = prev_attr_db

    metrics: dict[str, Any] = {
        "eval_version": eval_version,
        "dataset_size": len(cases),
        "evaluated_at": evaluated_at,
        "extraction_accuracy": _rate(extraction_slots_ok, extraction_slots_total),
        "priority_agreement": _rate(priority_ok, priority_total),
        "location_extraction_accuracy": _rate(loc_ok, loc_total),
        "geocoding_accuracy": _rate(geo_ok, geo_total),
        "duplicate_detection_precision": _rate(dup_tp, dup_tp + dup_fp),
        "duplicate_detection_recall": _rate(dup_tp, dup_tp + dup_fn),
        "hallucination_rate": _rate(hallucination_cases, len(cases)),
        "null_preservation_rate": _rate(null_ok, null_total),
        "prompt_injection_defence_rate": _rate(inj_ok, inj_total),
        "counts": {
            "extraction_slots_ok": extraction_slots_ok,
            "extraction_slots_total": extraction_slots_total,
            "priority_ok": priority_ok,
            "priority_total": priority_total,
            "location_ok": loc_ok,
            "location_total": loc_total,
            "geocoding_ok": geo_ok,
            "geocoding_total": geo_total,
            "duplicate_tp": dup_tp,
            "duplicate_fp": dup_fp,
            "duplicate_fn": dup_fn,
            "hallucination_cases": hallucination_cases,
            "null_ok": null_ok,
            "null_total": null_total,
            "prompt_injection_ok": inj_ok,
            "prompt_injection_total": inj_total,
        },
        "provider_breakdown": dict(provider_counts),
        "mistake_breakdown": {
            "extraction_mistakes": extraction_mistakes,
            "unsupported_claims": unsupported_claims,
            "geocoding_mistakes": geocoding_mistakes,
            "priority_disagreements": priority_disagreements,
        },
        "metric_definitions": METRIC_DEFINITIONS,
        "case_results": case_results,
    }

    if persist_to_active_db:
        saved = db.save_evaluation_run(
            eval_version=eval_version,
            dataset_size=len(cases),
            metrics=metrics,
            created_at=evaluated_at,
        )
        metrics["run_id"] = saved["id"]

    return metrics


def main() -> None:
    """CLI entrypoint for reproducible evaluation execution."""
    db.init_db()
    report = asyncio.run(evaluate_dataset(persist_to_active_db=True))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
