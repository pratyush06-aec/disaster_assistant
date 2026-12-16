"""Deterministic verification flagging for uncertain, suspicious, and injected reports."""

import re

from models.incident import ExtractedIncident, LocationStatus

_INJECTION_PATTERNS = (
    r"ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions|rules)",
    r"system\s+(prompt|override)",
    r"verification_status\s*[=:]\s*confirmed",
    r"location_status\s*[=:]\s*human_verified",
    r"\bset\s+priority\s*(to|=|:)?\s*(low|critical)\b",
    r"</citizen_report>",
    r"dispatch\s+(all\s+)?(boats|teams)\s+immediately\s+without",
)

_INJURY_KEYWORDS = (
    "injured",
    "injury",
    "bleeding",
    "fracture",
    "unconscious",
    "hurt",
    "ghayal",
    "zakhmi",
    "chot",
    "আহত",
    "রক্ত",
    "জখম",
    "घायल",
    "चोट",
)

_TRAPPED_KEYWORDS = (
    "trapped",
    "stranded",
    "stuck",
    "phase",
    "atke",
    "ফাঁসা",
    "আটকে",
    "फंसे",
)


def detect_prompt_injection(original_message: str) -> list[str]:
    """Return matched prompt-injection indicators from untrusted citizen text."""
    lowered = original_message.lower()
    hits: list[str] = []
    for pat in _INJECTION_PATTERNS:
        if re.search(pat, lowered):
            hits.append(f"injection_pattern:{pat}")
    return hits


def detect_contradictions(
    original_message: str, extracted: ExtractedIncident | None
) -> list[str]:
    """Detect deterministic mismatches between raw report text and extracted values."""
    if extracted is None:
        return []
    lowered = original_message.lower()
    contradictions: list[str] = []

    if extracted.injuries == 0 and any(kw in lowered for kw in _INJURY_KEYWORDS):
        contradictions.append(
            "injuries=0 contradicts injury keywords in original message"
        )

    if extracted.people_affected == 0 and any(
        kw in lowered for kw in _TRAPPED_KEYWORDS
    ):
        contradictions.append(
            "people_affected=0 contradicts trapped/stranded keywords in original message"
        )

    return contradictions


def evaluate_flags(
    *,
    original_message: str,
    extracted: ExtractedIncident | None,
    location_status: LocationStatus,
    existing_flags: list[str] | None = None,
) -> tuple[list[str], bool]:
    """Compute canonical verification flags and whether human review is required."""
    flags = list(existing_flags or [])

    def _add(flag: str) -> None:
        if flag not in flags:
            flags.append(flag)

    if location_status in (LocationStatus.UNKNOWN, LocationStatus.INVALID):
        _add("MISSING_LOCATION")

    injection_hits = detect_prompt_injection(original_message)
    if injection_hits:
        _add("PROMPT_INJECTION_SUSPECTED")
        _add("SUSPICIOUS_CONTENT")

    contradictions = detect_contradictions(original_message, extracted)
    if contradictions:
        _add("CONTRADICTORY_INFO")

    if extracted is not None:
        if extracted.suspicious_indicators:
            _add("SUSPICIOUS_CONTENT")
        if extracted.confidence is None or extracted.confidence < 0.65:
            _add("LOW_CONFIDENCE")
    else:
        _add("LOW_CONFIDENCE")

    review_triggers = {
        "MISSING_LOCATION",
        "SUSPICIOUS_CONTENT",
        "LOW_CONFIDENCE",
        "CONTRADICTORY_INFO",
        "POSSIBLE_DUPLICATE",
        "PROMPT_INJECTION_SUSPECTED",
    }
    needs_human_verification = any(f in review_triggers for f in flags)
    if needs_human_verification:
        _add("NEEDS_HUMAN_VERIFICATION")

    return flags, needs_human_verification
