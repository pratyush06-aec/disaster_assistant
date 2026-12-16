"""Stage 4: Deterministic, explainable priority scoring engine."""

import re

from pydantic import BaseModel

from config.priority_rules_v1 import DEFAULT_RULESET, PriorityRuleset
from models.incident import ExtractedIncident, PriorityCategory


class PriorityDecision(BaseModel):
    """Explainable deterministic priority output."""

    priority_score: float
    priority_category: PriorityCategory
    priority_reason: str
    ruleset_version: str
    breakdown: dict[str, float]


def _normalize_key(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[\s-]+", "_", value.strip().lower())


def _has_any_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in keywords)


def _score_people_affected(count: int | None) -> float:
    if count is None or count <= 0:
        return 0.0
    if count >= 50:
        return 25.0
    if count >= 15:
        return 20.0
    if count >= 5:
        return 14.0
    return 8.0


def _score_injuries(count: int | None) -> float:
    if count is None or count <= 0:
        return 0.0
    if count >= 10:
        return 35.0
    if count >= 3:
        return 26.0
    return 18.0


class PrioritizerStage:
    """Computes deterministic, ruleset-versioned incident priority from extracted facts."""

    def __init__(self, ruleset: PriorityRuleset = DEFAULT_RULESET) -> None:
        self._rules = ruleset

    def score(
        self,
        extracted: ExtractedIncident | None,
        *,
        original_message: str = "",
        processing_failed: bool = False,
        people_affected_override: int | None = None,
        injuries_override: int | None = None,
        resources_override: list[str] | None = None,
    ) -> PriorityDecision:
        """Score an incident deterministically; missing fields never imply harmlessness."""
        reasons: list[str] = []
        breakdown: dict[str, float] = {}

        if processing_failed or extracted is None:
            # Failed AI extraction stays elevated for operator review rather than defaulting to LOW.
            combined_text = original_message
            trap_pts = (
                self._rules.trapped_points
                if _has_any_keyword(combined_text, self._rules.trapped_keywords)
                else 0.0
            )
            infra_pts = (
                self._rules.infrastructure_failure_points
                if _has_any_keyword(combined_text, self._rules.infrastructure_keywords)
                else 0.0
            )
            score_val = min(
                100.0,
                max(
                    self._rules.extraction_failure_floor,
                    self._rules.extraction_failure_floor + trap_pts + infra_pts,
                ),
            )
            breakdown["uncertainty_floor"] = self._rules.extraction_failure_floor
            if trap_pts:
                breakdown["trapped_indicator"] = trap_pts
                reasons.append("trapped/stranded keywords in raw report")
            if infra_pts:
                breakdown["infrastructure_failure"] = infra_pts
                reasons.append("critical infrastructure keywords in raw report")
            reasons.append(
                "AI extraction unavailable — elevated uncertainty floor applied"
            )
            category = self._categorize(score_val)
            return PriorityDecision(
                priority_score=round(score_val, 2),
                priority_category=category,
                priority_reason=f"{category.value} ({score_val:.0f}/100): "
                + "; ".join(reasons)
                + ".",
                ruleset_version=self._rules.version,
                breakdown=breakdown,
            )

        people_affected = (
            people_affected_override
            if people_affected_override is not None
            else extracted.people_affected
        )
        injuries = (
            injuries_override if injuries_override is not None else extracted.injuries
        )
        resources = (
            resources_override
            if resources_override is not None
            else extracted.resources_required
        )

        # 1. Incident type base score
        norm_type = _normalize_key(extracted.incident_type)
        base_type_score = self._rules.incident_type_scores.get(
            norm_type, 20.0 if norm_type else 15.0
        )
        breakdown["incident_type"] = base_type_score
        reasons.append(
            f"incident_type={extracted.incident_type or 'unspecified'} (+{base_type_score:.0f})"
        )

        # 2. Injuries & affected people
        inj_pts = _score_injuries(injuries)
        if inj_pts > 0:
            breakdown["injuries"] = inj_pts
            reasons.append(f"injuries={injuries} (+{inj_pts:.0f})")

        ppl_pts = _score_people_affected(people_affected)
        if ppl_pts > 0:
            breakdown["people_affected"] = ppl_pts
            reasons.append(f"people_affected={people_affected} (+{ppl_pts:.0f})")

        # 3. Trapped-person & infrastructure failure signals (factual text + reasoning)
        signal_text = " ".join(
            part
            for part in (
                original_message,
                extracted.reasoning or "",
                extracted.incident_type or "",
                " ".join(resources),
            )
            if part
        )
        if _has_any_keyword(signal_text, self._rules.trapped_keywords):
            breakdown["trapped_indicator"] = self._rules.trapped_points
            reasons.append(
                f"trapped/stranded indicator (+{self._rules.trapped_points:.0f})"
            )

        if _has_any_keyword(signal_text, self._rules.infrastructure_keywords):
            breakdown["infrastructure_failure"] = (
                self._rules.infrastructure_failure_points
            )
            reasons.append(
                f"critical infrastructure failure (+{self._rules.infrastructure_failure_points:.0f})"
            )

        # 4. Resource urgency (take strongest requested resource + small breadth bonus)
        res_scores = [
            self._rules.resource_weights.get(_normalize_key(r), 6.0) for r in resources
        ]
        if res_scores:
            res_pts = min(24.0, max(res_scores) + 2.0 * (len(res_scores) - 1))
            breakdown["resource_urgency"] = res_pts
            reasons.append(f"resources={','.join(resources)} (+{res_pts:.0f})")

        # 5. Uncertainty & missing-field handling (missing info never implies harmlessness)
        uncertainty_pts = 0.0
        missing_notes: list[str] = []
        if extracted.location is None:
            uncertainty_pts += self._rules.missing_location_points
            missing_notes.append("location unknown")
        if people_affected is None and injuries is None:
            uncertainty_pts += self._rules.missing_counts_points
            missing_notes.append("affected/injury counts unknown")
        if extracted.confidence is None or extracted.confidence < 0.6:
            uncertainty_pts += self._rules.low_confidence_points
            missing_notes.append("low/unknown extraction confidence")

        if uncertainty_pts > 0:
            breakdown["uncertainty"] = uncertainty_pts
            reasons.append(
                f"uncertainty ({', '.join(missing_notes)}, +{uncertainty_pts:.0f})"
            )

        raw_total = sum(breakdown.values())
        has_uncertainty = uncertainty_pts > 0
        if has_uncertainty and raw_total < self._rules.uncertainty_floor_score:
            breakdown["uncertainty_floor_adjustment"] = (
                self._rules.uncertainty_floor_score - raw_total
            )
            raw_total = self._rules.uncertainty_floor_score
            reasons.append(
                f"uncertainty floor applied (minimum {self._rules.uncertainty_floor_score:.0f})"
            )

        final_score = round(min(100.0, raw_total), 2)
        category = self._categorize(final_score)
        # Note: extracted.urgency from the LLM is intentionally NOT allowed to override final_score/category.
        return PriorityDecision(
            priority_score=final_score,
            priority_category=category,
            priority_reason=f"{category.value} ({final_score:.0f}/100): "
            + "; ".join(reasons)
            + ".",
            ruleset_version=self._rules.version,
            breakdown=breakdown,
        )

    def _categorize(self, score: float) -> PriorityCategory:
        if score >= self._rules.critical_threshold:
            return PriorityCategory.CRITICAL
        if score >= self._rules.high_threshold:
            return PriorityCategory.HIGH
        if score >= self._rules.medium_threshold:
            return PriorityCategory.MEDIUM
        return PriorityCategory.LOW
