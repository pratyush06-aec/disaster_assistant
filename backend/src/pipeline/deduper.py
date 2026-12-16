"""Stage 3: Idempotency guard, same-user location guard, and safe deduplication."""

import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from models.incident import (
    ExtractedIncident,
    IncidentRecord,
    LocationStatus,
    VerificationStatus,
)
from services.geocoder import GeocodingResult, haversine_km

_STOPWORDS = {
    "the",
    "a",
    "an",
    "in",
    "at",
    "on",
    "near",
    "and",
    "or",
    "is",
    "are",
    "hai",
    "mein",
    "me",
    "ke",
    "ka",
    "ki",
    "ko",
    "se",
    "ache",
    "e",
    "help",
    "please",
}

_TYPE_FAMILIES = {
    "flood": "water_storm",
    "waterlogging": "water_storm",
    "cyclone": "water_storm",
    "storm": "water_storm",
    "dam_breach": "water_storm",
    "embankment_breach": "water_storm",
    "fire": "fire",
    "explosion": "fire",
    "collapse": "structural_rescue",
    "building_collapse": "structural_rescue",
    "bridge_collapse": "structural_rescue",
    "landslide": "structural_rescue",
    "trapped": "structural_rescue",
    "medical": "medical",
    "medical_emergency": "medical",
    "injury": "medical",
    "electrocution": "utility_hazard",
    "power_outage": "utility_hazard",
}


class DedupeDecision(BaseModel):
    """Explainable decision from DeduperStage."""

    outcome: Literal[
        "NEW_INCIDENT",
        "SAME_USER_DUPLICATE_BLOCKED",
        "AUTO_LINKED_EXISTING",
        "POSSIBLE_DUPLICATE_FLAGGED",
    ]
    target_incident_id: int | None = None
    target_ticket_reference: str | None = None
    similarity_score: float = 0.0
    reason: str
    is_duplicate_location_update: bool = False


def _tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    raw = re.findall(r"[\w]+", text.lower(), flags=re.UNICODE)
    return {
        tok for tok in raw if (len(tok) > 1 or tok.isdigit()) and tok not in _STOPWORDS
    }


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _incident_family(incident_type: str | None) -> str | None:
    if not incident_type:
        return None
    norm = re.sub(r"[\s-]+", "_", incident_type.strip().lower())
    return _TYPE_FAMILIES.get(norm, norm)


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class DeduperStage:
    """Evaluates same-user duplicate protection and cross-user incident similarity."""

    def __init__(self, max_window_hours: float = 12.0) -> None:
        self._max_window_hours = max_window_hours

    def evaluate(
        self,
        *,
        user_id: str | None,
        original_message: str,
        extracted: ExtractedIncident | None,
        geocoding: GeocodingResult,
        candidates: list[IncidentRecord],
        now: datetime | None = None,
        current_incident_id: int | None = None,
    ) -> DedupeDecision:
        """Determine whether to keep new, block same-user duplicate, link, or flag."""
        norm_loc = geocoding.normalized_location_key
        loc_evidence = extracted.location_evidence if extracted else None
        inc_type = extracted.incident_type if extracted else None
        now_dt = now or datetime.now(timezone.utc)

        # 1. Same-user + same-location guard (only when both user_id and location are known).
        if user_id and norm_loc and geocoding.location_status != LocationStatus.UNKNOWN:
            for cand in candidates:
                if current_incident_id is not None and cand.id == current_incident_id:
                    continue
                if cand.verification_status == VerificationStatus.REJECTED:
                    continue
                same_loc = cand.normalized_location_key == norm_loc
                same_user = any(sr.user_id == user_id for sr in cand.source_reports)
                if same_loc and same_user:
                    return DedupeDecision(
                        outcome="SAME_USER_DUPLICATE_BLOCKED",
                        target_incident_id=cand.id,
                        target_ticket_reference=cand.ticket_reference,
                        similarity_score=1.0,
                        reason=(
                            f"User already has active ticket {cand.ticket_reference} "
                            f"for location '{geocoding.location_text}'."
                        ),
                    )

        # 2. Never auto-merge when location evidence is missing.
        if not norm_loc or not loc_evidence or not loc_evidence.strip():
            return DedupeDecision(
                outcome="NEW_INCIDENT",
                reason="Location evidence is missing; automatic merge is blocked.",
            )

        incoming_family = _incident_family(inc_type)
        incoming_tokens = _tokens(original_message) | _tokens(
            " ".join(extracted.resources_required) if extracted else ""
        )

        best_score = 0.0
        best_geo = 0.0
        best_cand: IncidentRecord | None = None
        best_reason = ""

        for cand in candidates:
            if current_incident_id is not None and cand.id == current_incident_id:
                continue
            if cand.verification_status == VerificationStatus.REJECTED:
                continue
            if not cand.normalized_location_key or not cand.location_evidence:
                continue

            # Never merge distinct rescue situations merely sharing an area.
            cand_family = _incident_family(cand.incident_type)
            if incoming_family and cand_family and incoming_family != cand_family:
                continue

            hours_apart = (
                abs((now_dt - _parse_iso(cand.created_at)).total_seconds()) / 3600.0
            )
            if hours_apart > self._max_window_hours:
                continue
            time_score = max(0.0, 1.0 - (hours_apart / self._max_window_hours))

            if (
                geocoding.latitude is not None
                and geocoding.longitude is not None
                and cand.latitude is not None
                and cand.longitude is not None
            ):
                dist_km = haversine_km(
                    geocoding.latitude,
                    geocoding.longitude,
                    cand.latitude,
                    cand.longitude,
                )
                if dist_km <= 0.5:
                    geo_score = 1.0
                elif dist_km <= 1.5:
                    geo_score = 0.85
                elif dist_km <= 3.0:
                    geo_score = 0.6
                elif dist_km <= 5.0:
                    geo_score = 0.35
                else:
                    continue
                geo_desc = f"distance={dist_km:.2f}km"
            else:
                if cand.normalized_location_key == norm_loc:
                    geo_score = 0.9
                else:
                    loc_overlap = _jaccard(
                        _tokens(norm_loc), _tokens(cand.normalized_location_key)
                    )
                    if loc_overlap < 0.5:
                        continue
                    geo_score = 0.75 * loc_overlap
                geo_desc = f"location_key_match={geo_score:.2f}"

            type_score = (
                1.0
                if (incoming_family and cand_family and incoming_family == cand_family)
                else 0.5
            )
            cand_tokens = _tokens(cand.original_message) | _tokens(
                " ".join(cand.resources_required)
            )
            text_score = _jaccard(incoming_tokens, cand_tokens)

            score = round(
                0.45 * geo_score
                + 0.25 * type_score
                + 0.15 * time_score
                + 0.15 * text_score,
                3,
            )
            if score > best_score:
                best_score = score
                best_geo = geo_score
                best_cand = cand
                best_reason = (
                    f"Matched {cand.ticket_reference} ({geo_desc}, "
                    f"type={cand.incident_type}, hours_apart={hours_apart:.1f}, score={score:.2f})."
                )

        if best_cand and best_score >= 0.72 and best_geo >= 0.75:
            return DedupeDecision(
                outcome="AUTO_LINKED_EXISTING",
                target_incident_id=best_cand.id,
                target_ticket_reference=best_cand.ticket_reference,
                similarity_score=best_score,
                reason=best_reason,
                is_duplicate_location_update=True,
            )

        if best_cand and best_score >= 0.45 and best_geo >= 0.35:
            return DedupeDecision(
                outcome="POSSIBLE_DUPLICATE_FLAGGED",
                target_incident_id=best_cand.id,
                target_ticket_reference=best_cand.ticket_reference,
                similarity_score=best_score,
                reason=best_reason,
            )

        return DedupeDecision(
            outcome="NEW_INCIDENT",
            reason="No matching active incident met deduplication thresholds.",
        )
