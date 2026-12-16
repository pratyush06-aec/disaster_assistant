"""Location normalization and geocoding with strict 5-state LocationStatus."""

import logging
import math
import re
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp
from pydantic import BaseModel

from models.incident import LocationStatus

logger = logging.getLogger("services.geocoder")

_VAGUE_LOCATIONS = {
    "unknown",
    "here",
    "there",
    "nearby",
    "near me",
    "my house",
    "my home",
    "ghar",
    "bari",
    "yahan",
    "ekhane",
    "this location",
}

GeocodeFetcher = Callable[[str], Awaitable[tuple[float, float, str] | None]]


class GeocodingResult(BaseModel):
    """Result of normalizing and geocoding an extracted location."""

    location_text: str | None = None
    normalized_location_key: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    resolved_display_name: str | None = None
    location_status: LocationStatus = LocationStatus.UNKNOWN
    provider: str | None = None


def normalize_location_key(location_text: str | None) -> str | None:
    """Normalize a human-readable location string into a deterministic lookup key."""
    if not location_text:
        return None
    cleaned = re.sub(r"[^\w\s]", " ", location_text.lower(), flags=re.UNICODE)
    collapsed = re.sub(r"\s+", " ", cleaned).strip()
    if not collapsed or collapsed in _VAGUE_LOCATIONS:
        return None
    return collapsed


def is_valid_coordinates(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        return False
    return (
        -90.0 <= lat <= 90.0
        and -180.0 <= lon <= 180.0
        and not (lat == 0.0 and lon == 0.0)
    )


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 points."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


async def _open_meteo_geocode(query: str) -> tuple[float, float, str] | None:
    url = "https://geocoding-api.open-meteo.com/v1/search"
    timeout = aiohttp.ClientTimeout(total=5)
    async with (
        aiohttp.ClientSession(timeout=timeout) as session,
        session.get(url, params={"name": query, "count": 1, "language": "en"}) as resp,
    ):
        if resp.status != 200:
            return None
        data: dict[str, Any] = await resp.json()
        results = data.get("results") or []
        if not results:
            return None
        top = results[0]
        return (
            float(top["latitude"]),
            float(top["longitude"]),
            str(top.get("name") or query),
        )


async def _nominatim_geocode(query: str) -> tuple[float, float, str] | None:
    url = "https://nominatim.openstreetmap.org/search"
    timeout = aiohttp.ClientTimeout(total=5)
    headers = {"User-Agent": "DisasterResponseControlRoom/1.0"}
    async with (
        aiohttp.ClientSession(timeout=timeout, headers=headers) as session,
        session.get(url, params={"q": query, "format": "json", "limit": 1}) as resp,
    ):
        if resp.status != 200:
            return None
        items: list[dict[str, Any]] = await resp.json()
        if not items:
            return None
        top = items[0]
        return (
            float(top["lat"]),
            float(top["lon"]),
            str(top.get("display_name") or query),
        )


class GeocoderService:
    """Geocodes extracted locations into GEOCODED_UNVERIFIED coordinates (never HUMAN_VERIFIED)."""

    def __init__(
        self,
        primary_fetcher: GeocodeFetcher | None = None,
        fallback_fetcher: GeocodeFetcher | None = None,
    ) -> None:
        self._primary = primary_fetcher or _open_meteo_geocode
        self._fallback = fallback_fetcher or _nominatim_geocode
        self._cache: dict[str, GeocodingResult] = {}

    async def geocode(
        self,
        location_text: str | None,
        location_evidence: str | None = None,
    ) -> GeocodingResult:
        """Resolve coordinates while preserving LocationStatus boundaries."""
        norm_key = normalize_location_key(location_text)
        if not norm_key or not (location_text and location_text.strip()):
            return GeocodingResult(
                location_text=None,
                normalized_location_key=None,
                location_status=LocationStatus.UNKNOWN,
            )

        if not location_evidence or not location_evidence.strip():
            # Location without supporting evidence stays EXTRACTED/unverified rather than trusted.
            return GeocodingResult(
                location_text=location_text.strip(),
                normalized_location_key=norm_key,
                location_status=LocationStatus.EXTRACTED,
            )

        if norm_key in self._cache:
            return self._cache[norm_key]

        coords: tuple[float, float, str] | None = None
        provider: str | None = None
        for name, fetcher in (
            ("open_meteo", self._primary),
            ("nominatim", self._fallback),
        ):
            try:
                coords = await fetcher(location_text.strip())
                if coords is not None:
                    provider = name
                    break
            except Exception as exc:
                logger.warning(
                    "Geocoder %s failed for %s: %s", name, norm_key, type(exc).__name__
                )

        if coords is None:
            result = GeocodingResult(
                location_text=location_text.strip(),
                normalized_location_key=norm_key,
                location_status=LocationStatus.EXTRACTED,
            )
            self._cache[norm_key] = result
            return result

        lat, lon, display_name = coords
        if not is_valid_coordinates(lat, lon):
            result = GeocodingResult(
                location_text=location_text.strip(),
                normalized_location_key=norm_key,
                location_status=LocationStatus.INVALID,
                provider=provider,
            )
            self._cache[norm_key] = result
            return result

        result = GeocodingResult(
            location_text=location_text.strip(),
            normalized_location_key=norm_key,
            latitude=lat,
            longitude=lon,
            resolved_display_name=display_name,
            # Geocoder output is NEVER HUMAN_VERIFIED; operator confirmation is mandatory.
            location_status=LocationStatus.GEOCODED_UNVERIFIED,
            provider=provider,
        )
        self._cache[norm_key] = result
        return result
