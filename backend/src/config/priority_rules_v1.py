"""Versioned deterministic priority scoring configuration (priority-rules-v1.0)."""

from dataclasses import dataclass, field

RULESET_VERSION = "priority-rules-v1.0"


@dataclass(frozen=True)
class PriorityRuleset:
    """Configurable deterministic weights and thresholds for incident prioritization."""

    version: str = RULESET_VERSION

    # Category score thresholds (0-100 scale)
    critical_threshold: float = 75.0
    high_threshold: float = 50.0
    medium_threshold: float = 25.0

    # Uncertainty policy: missing/failed data must never force an emergency to LOW
    uncertainty_floor_score: float = 30.0
    missing_location_points: float = 10.0
    missing_counts_points: float = 10.0
    low_confidence_points: float = 10.0
    extraction_failure_floor: float = 45.0

    # Factual feature weights
    trapped_points: float = 35.0
    infrastructure_failure_points: float = 30.0
    suspicious_penalty: float = (
        0.0  # Suspicious flags affect verification, not safety floor
    )

    # Incident type base severity scores
    incident_type_scores: dict[str, float] = field(
        default_factory=lambda: {
            "dam_breach": 40.0,
            "embankment_breach": 38.0,
            "building_collapse": 38.0,
            "bridge_collapse": 35.0,
            "landslide": 34.0,
            "cyclone": 30.0,
            "flood": 28.0,
            "fire": 32.0,
            "electrocution": 32.0,
            "medical_emergency": 30.0,
            "waterlogging": 20.0,
            "power_outage": 18.0,
            "shelter_request": 18.0,
            "supply_request": 15.0,
            "weather_inquiry": 8.0,
            "general_inquiry": 8.0,
        }
    )

    # Resource urgency points
    resource_weights: dict[str, float] = field(
        default_factory=lambda: {
            "rescue_boat": 18.0,
            "rescue_team": 18.0,
            "ambulance": 18.0,
            "medical_team": 16.0,
            "evacuation_support": 15.0,
            "temporary_shelter": 10.0,
            "food_and_water": 8.0,
            "food_water": 8.0,
        }
    )

    trapped_keywords: tuple[str, ...] = (
        "trapped",
        "stranded",
        "stuck",
        "drowning",
        "roof",
        "rooftop",
        "chhat",
        "phase",
        "phasa",
        "fanse",
        "atke",
        "ফাঁসা",
        "আটকে",
        "ছাদে",
        "डूब",
        "फंसे",
        "छत",
    )

    infrastructure_keywords: tuple[str, ...] = (
        "dam break",
        "dam breach",
        "embankment",
        "bridge collapse",
        "bridge broken",
        "bandh",
        "বাঁধ",
        "পুল",
        "बांध",
        "पुल",
        "electric pole",
        "live wire",
        "transformer",
    )


DEFAULT_RULESET = PriorityRuleset()
