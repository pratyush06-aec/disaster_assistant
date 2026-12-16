"""Predefined emergency resource catalogue (advisory only — never auto-dispatched)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ResourceCatalogueItem:
    code: str
    name: str
    description: str
    base_relevance: float


RESOURCE_CATALOGUE: dict[str, ResourceCatalogueItem] = {
    "RESCUE_BOAT": ResourceCatalogueItem(
        code="RESCUE_BOAT",
        name="Rescue Boats",
        description="Inflatable/motorized watercraft for floodwater extraction and stranded residents.",
        base_relevance=0.95,
    ),
    "RESCUE_TEAM": ResourceCatalogueItem(
        code="RESCUE_TEAM",
        name="Rescue Teams",
        description="Trained NDRF/SDRF search-and-rescue personnel for trapped or structural emergencies.",
        base_relevance=0.92,
    ),
    "AMBULANCE": ResourceCatalogueItem(
        code="AMBULANCE",
        name="Ambulances",
        description="Emergency medical transport for injured or critically ill citizens.",
        base_relevance=0.94,
    ),
    "MEDICAL_TEAM": ResourceCatalogueItem(
        code="MEDICAL_TEAM",
        name="Medical Teams",
        description="Field paramedics, trauma kits, and triage clinicians.",
        base_relevance=0.90,
    ),
    "EVACUATION_SUPPORT": ResourceCatalogueItem(
        code="EVACUATION_SUPPORT",
        name="Evacuation Support",
        description="Transport buses, route coordination, and safe-zone relocation teams.",
        base_relevance=0.85,
    ),
    "TEMP_SHELTER": ResourceCatalogueItem(
        code="TEMP_SHELTER",
        name="Temporary Shelters",
        description="Relief camps, dry bedding, and accessible emergency housing.",
        base_relevance=0.78,
    ),
    "FOOD_WATER": ResourceCatalogueItem(
        code="FOOD_WATER",
        name="Food and Water Supplies",
        description="Clean drinking water, dry rations, and infant/medical nutrition kits.",
        base_relevance=0.75,
    ),
}

RESOURCE_ALIASES: dict[str, str] = {
    "rescue_boat": "RESCUE_BOAT",
    "boat": "RESCUE_BOAT",
    "boats": "RESCUE_BOAT",
    "rescue_team": "RESCUE_TEAM",
    "ndrf": "RESCUE_TEAM",
    "sdrf": "RESCUE_TEAM",
    "ambulance": "AMBULANCE",
    "medical_team": "MEDICAL_TEAM",
    "medical": "MEDICAL_TEAM",
    "doctor": "MEDICAL_TEAM",
    "medicine": "MEDICAL_TEAM",
    "evacuation_support": "EVACUATION_SUPPORT",
    "evacuation": "EVACUATION_SUPPORT",
    "temporary_shelter": "TEMP_SHELTER",
    "shelter": "TEMP_SHELTER",
    "relief_camp": "TEMP_SHELTER",
    "food_and_water": "FOOD_WATER",
    "food_water": "FOOD_WATER",
    "food": "FOOD_WATER",
    "water": "FOOD_WATER",
}
