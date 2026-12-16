"""Stage 4/6: Resource recommendation planner (advisory only — zero auto-dispatch)."""

import re

from pydantic import BaseModel

from config.resource_catalogue import RESOURCE_ALIASES, RESOURCE_CATALOGUE
from models.incident import ExtractedIncident, PriorityCategory


class SuggestedResource(BaseModel):
    """Ranked resource suggestion grounded in extracted incident evidence."""

    resource_code: str
    resource_name: str
    suggested_priority: str
    relevance_score: float
    reason: str
    status: str = "SUGGESTED"


class PlannerStage:
    """Recommends ranked resources from the predefined catalogue without dispatching."""

    def recommend(
        self,
        extracted: ExtractedIncident | None,
        *,
        priority_category: PriorityCategory,
        original_message: str = "",
        people_affected_override: int | None = None,
        injuries_override: int | None = None,
        resources_override: list[str] | None = None,
    ) -> list[SuggestedResource]:
        if extracted is None:
            return []

        people = (
            people_affected_override
            if people_affected_override is not None
            else extracted.people_affected
        )
        injuries = (
            injuries_override if injuries_override is not None else extracted.injuries
        )
        req_resources = (
            resources_override
            if resources_override is not None
            else extracted.resources_required
        )
        inc_type = (extracted.incident_type or "").lower()
        msg_lower = original_message.lower()

        candidates: dict[str, tuple[float, list[str]]] = {}

        def _add(code: str, score: float, reason: str) -> None:
            if code not in RESOURCE_CATALOGUE:
                return
            prev_score, prev_reasons = candidates.get(code, (0.0, []))
            if reason not in prev_reasons:
                prev_reasons.append(reason)
            candidates[code] = (max(prev_score, score), prev_reasons)

        # 1. Explicit resource needs extracted from citizen report
        for raw_res in req_resources:
            norm = re.sub(r"[\s-]+", "_", raw_res.strip().lower())
            code = RESOURCE_ALIASES.get(norm)
            if code:
                _add(
                    code,
                    RESOURCE_CATALOGUE[code].base_relevance,
                    f"explicitly indicated by report ({raw_res})",
                )

        # 2. Grounded incident-type & injury/affected mappings
        if any(
            k in inc_type
            for k in ("flood", "waterlogging", "dam_breach", "embankment", "cyclone")
        ):
            _add(
                "RESCUE_BOAT",
                0.93,
                f"flood/storm hazard ({extracted.incident_type}) may require water rescue",
            )
            _add(
                "EVACUATION_SUPPORT",
                0.84,
                f"relocation support for {extracted.incident_type}",
            )

        if any(
            k in inc_type for k in ("collapse", "landslide", "fire", "dam_breach")
        ) or any(
            k in msg_lower
            for k in ("trapped", "stranded", "atke", "phase", "ফাঁসা", "আটকে", "फंसे")
        ):
            _add(
                "RESCUE_TEAM",
                0.95,
                "trapped/structural hazard requires trained rescue personnel",
            )

        if (injuries is not None and injuries > 0) or "medical" in inc_type:
            count_note = (
                f"{injuries} injuries reported"
                if injuries
                else "medical emergency reported"
            )
            _add("AMBULANCE", 0.96, count_note)
            _add("MEDICAL_TEAM", 0.91, count_note)

        if people is not None and people >= 3:
            _add(
                "TEMP_SHELTER",
                0.78,
                f"{people} people affected may need temporary shelter",
            )
            _add(
                "FOOD_WATER", 0.74, f"relief supplies for {people} affected individuals"
            )

        # 3. Map priority category to suggested urgency label
        if priority_category == PriorityCategory.CRITICAL:
            suggested_prio = "IMMEDIATE"
        elif priority_category == PriorityCategory.HIGH:
            suggested_prio = "HIGH"
        else:
            suggested_prio = "STANDARD"

        ranked: list[SuggestedResource] = []
        for code, (score, reasons) in sorted(
            candidates.items(), key=lambda item: item[1][0], reverse=True
        ):
            item = RESOURCE_CATALOGUE[code]
            ranked.append(
                SuggestedResource(
                    resource_code=item.code,
                    resource_name=item.name,
                    suggested_priority=suggested_prio,
                    relevance_score=round(score, 2),
                    reason="; ".join(reasons),
                    status="SUGGESTED",
                )
            )
        return ranked
