"""Stage 5: Grounding & safety Auditor (never confirms incidents)."""

import re

from pydantic import BaseModel, Field

from models.incident import ExtractedIncident
from prompts.auditor_v1 import PROMPT_VERSION
from services.flags import detect_contradictions, detect_prompt_injection

_COUNT_WORDS = (
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "do",
    "teen",
    "char",
    "paanch",
    "ek",
    "dui",
    "tin",
    "jon",
    "log",
    "people",
    "person",
    "injured",
    "एक",
    "दो",
    "तीन",
    "चार",
    "पांच",
    "এক",
    "দুই",
    "তিন",
    "চার",
    "পাঁচ",
)


class AuditFindings(BaseModel):
    """Structured output of AuditorStage."""

    auditor_version: str = PROMPT_VERSION
    passed: bool
    requires_human_review: bool
    added_flags: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


def _has_grounding_overlap(evidence_or_val: str, original_message: str) -> bool:
    orig_lower = original_message.lower()
    val_lower = evidence_or_val.strip().lower()
    if val_lower in orig_lower:
        return True
    tokens = [
        t
        for t in re.findall(r"[\w]+", val_lower, flags=re.UNICODE)
        if len(t) > 1 or t.isdigit()
    ]
    if not tokens:
        return False
    hits = sum(1 for tok in tokens if tok in orig_lower)
    return hits >= max(1, len(tokens) // 2)


def _has_numeric_or_count_cue(original_message: str) -> bool:
    if re.search(r"\d+", original_message):
        return True
    lowered = original_message.lower()
    return any(re.search(rf"\b{re.escape(w)}\b", lowered) for w in _COUNT_WORDS)


class AuditorStage:
    """Verifies extraction grounding, null preservation, contradictions, and injections."""

    def audit(
        self,
        *,
        original_message: str,
        extracted: ExtractedIncident | None,
    ) -> AuditFindings:
        issues: list[str] = []
        added_flags: list[str] = []

        def _flag(flag: str, issue: str) -> None:
            if flag not in added_flags:
                added_flags.append(flag)
            issues.append(issue)

        # 1. Prompt-injection scan on raw untrusted text
        inj_hits = detect_prompt_injection(original_message)
        if inj_hits:
            _flag(
                "PROMPT_INJECTION_SUSPECTED",
                f"Prompt injection cues detected ({len(inj_hits)})",
            )
            _flag(
                "SUSPICIOUS_CONTENT",
                "Untrusted text contains directive override patterns",
            )

        if extracted is None:
            _flag(
                "NEEDS_HUMAN_VERIFICATION",
                "No structured extraction available to audit",
            )
            return AuditFindings(
                passed=False,
                requires_human_review=True,
                added_flags=added_flags,
                issues=issues,
            )

        # 2. Location grounding & null-preservation check
        if extracted.location is not None:
            if extracted.location.strip().lower() in {"unknown", "none", "null", "n/a"}:
                _flag(
                    "UNSUPPORTED_CLAIM",
                    "Unknown location serialized as non-null literal string",
                )
            elif not _has_grounding_overlap(
                extracted.location_evidence or extracted.location, original_message
            ):
                _flag(
                    "UNSUPPORTED_CLAIM",
                    f"Extracted location '{extracted.location}' lacks grounding in original message",
                )

        # 3. Numeric count grounding check (prevent fabricated counts)
        if (
            extracted.people_affected is not None
            and extracted.people_affected > 0
            and not _has_numeric_or_count_cue(original_message)
        ):
            _flag(
                "UNSUPPORTED_CLAIM",
                f"people_affected={extracted.people_affected} has no numeric/count evidence in message",
            )

        if (
            extracted.injuries is not None
            and extracted.injuries > 0
            and not _has_numeric_or_count_cue(original_message)
        ):
            _flag(
                "UNSUPPORTED_CLAIM",
                f"injuries={extracted.injuries} has no numeric/count evidence in message",
            )

        # 4. Schema & logical consistency checks
        if (
            extracted.people_affected is not None
            and extracted.injuries is not None
            and extracted.people_affected > 0
            and extracted.injuries > extracted.people_affected
        ):
            _flag(
                "CONTRADICTORY_INFO",
                f"injuries ({extracted.injuries}) exceeds people_affected ({extracted.people_affected})",
            )

        for contradiction in detect_contradictions(original_message, extracted):
            _flag("CONTRADICTORY_INFO", contradiction)

        if extracted.suspicious_indicators and "SUSPICIOUS_CONTENT" not in added_flags:
            added_flags.append("SUSPICIOUS_CONTENT")

        requires_review = bool(added_flags)
        if requires_review and "NEEDS_HUMAN_VERIFICATION" not in added_flags:
            added_flags.append("NEEDS_HUMAN_VERIFICATION")

        return AuditFindings(
            passed=not requires_review,
            requires_human_review=requires_review,
            added_flags=added_flags,
            issues=issues,
        )
