"""Phase 3 tests: geocoding status boundaries, same-user guard, cross-user dedupe, and Slack."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import db
from models.incident import ExtractedIncident, LocationStatus
from pipeline.deduper import DeduperStage
from pipeline.extractor import ExtractorStage
from services.geocoder import GeocoderService, haversine_km, normalize_location_key
from services.slack import notify_slack_safe
from stats_server import app, get_extractor, get_geocoder, get_slack_notifier


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase3.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    db.init_db()
    return db_file


@pytest.mark.unit
@pytest.mark.whitebox
async def test_geocoder_status_boundaries_and_fallback() -> None:
    async def fail_primary(_q: str):
        raise RuntimeError("Open-Meteo down")

    async def ok_nominatim(q: str):
        if "invalid-coord" in q:
            return (999.0, 0.0, "Broken")
        return (22.5726, 88.3639, "Kolkata, West Bengal")

    svc = GeocoderService(primary_fetcher=fail_primary, fallback_fetcher=ok_nominatim)

    # 1. Missing or vague locations stay UNKNOWN.
    assert (await svc.geocode(None, None)).location_status == LocationStatus.UNKNOWN
    assert (
        await svc.geocode("near me", "near me")
    ).location_status == LocationStatus.UNKNOWN
    assert normalize_location_key("Salt Lake, Sector-5!") == "salt lake sector 5"

    # 2. Location without evidence stays EXTRACTED (no geocoder trust).
    no_ev = await svc.geocode("Kolkata", None)
    assert no_ev.location_status == LocationStatus.EXTRACTED
    assert no_ev.latitude is None

    # 3. Resolved coordinates are GEOCODED_UNVERIFIED — NEVER HUMAN_VERIFIED.
    geo = await svc.geocode("Kolkata", "flooded in Kolkata")
    assert geo.location_status == LocationStatus.GEOCODED_UNVERIFIED
    assert geo.provider == "nominatim"
    assert geo.latitude == pytest.approx(22.5726)

    # 4. Invalid coordinates produce INVALID status.
    inv = await svc.geocode("invalid-coord place", "invalid-coord place")
    assert inv.location_status == LocationStatus.INVALID
    assert inv.latitude is None

    # 5. Haversine sanity (~0 km identical, ~14 km Kolkata-Howrah/airport scale).
    assert haversine_km(22.57, 88.36, 22.57, 88.36) == 0.0


@pytest.mark.unit
@pytest.mark.security
async def test_deduper_never_merges_missing_location_or_distinct_emergencies() -> None:
    deduper = DeduperStage()
    svc = GeocoderService(
        primary_fetcher=lambda q: _async_val((22.5726, 88.3639, q)),
    )

    # Create an active flood incident at Park Street.
    inc, _ = db.ingest_raw_report(
        __import__(
            "models.incident", fromlist=["ReportIngestRequest"]
        ).ReportIngestRequest(
            original_message="Flood water entering ground floor at Park Street",
            user_id="user-a",
        )
    )
    ext_flood = ExtractedIncident(
        language="en",
        incident_type="flood",
        location="Park Street",
        location_evidence="at Park Street",
        people_affected=4,
    )
    geo_ps = await svc.geocode("Park Street", "at Park Street")
    db.save_extraction_result(
        inc.id,
        ext_flood,
        prompt_version="v1",
        model_name="m",
        llm_provider_used="gemini",
    )
    db.save_geocoding_result(
        inc.id,
        location_text=geo_ps.location_text,
        normalized_location_key=geo_ps.normalized_location_key,
        latitude=geo_ps.latitude,
        longitude=geo_ps.longitude,
        location_status=geo_ps.location_status,
    )
    candidates = db.list_active_dedupe_candidates(is_simulated=False)

    # Missing location evidence must NEVER auto-merge.
    geo_unknown = await svc.geocode(None, None)
    d_missing = deduper.evaluate(
        user_id="user-b",
        original_message="Flood water entering ground floor",
        extracted=ExtractedIncident(incident_type="flood"),
        geocoding=geo_unknown,
        candidates=candidates,
    )
    assert d_missing.outcome == "NEW_INCIDENT"

    # Distinct rescue situation (fire) at the exact same location must NOT merge with flood.
    d_fire = deduper.evaluate(
        user_id="user-b",
        original_message="Transformer fire broke out at Park Street",
        extracted=ExtractedIncident(
            incident_type="fire",
            location="Park Street",
            location_evidence="at Park Street",
        ),
        geocoding=geo_ps,
        candidates=candidates,
    )
    assert d_fire.outcome == "NEW_INCIDENT"


async def _async_val(val):
    return val


@pytest.mark.api
@pytest.mark.integration
@pytest.mark.system
@pytest.mark.e2e
def test_same_user_block_cross_user_link_and_slack_notice(
    isolated_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slack_calls: list[dict] = []

    async def mock_gemini(_sys: str, usr: str, _t: float) -> str:
        if "Howrah" in usr:
            return json.dumps(
                {
                    "language": "en",
                    "incident_type": "flood",
                    "location": "Howrah Maidan",
                    "location_evidence": "Howrah Maidan",
                    "people_affected": 2,
                    "injuries": None,
                    "resources_required": ["rescue_boat"],
                    "urgency": "high",
                    "confidence": 0.9,
                    "reasoning": "Flood in Howrah Maidan",
                    "extracted_entities": {},
                    "suspicious_indicators": [],
                }
            )
        if "Nearby" in usr:
            return json.dumps(
                {
                    "language": "en",
                    "incident_type": "flood",
                    "location": "Ghatal East",
                    "location_evidence": "Ghatal East",
                    "people_affected": 1,
                    "injuries": None,
                    "resources_required": [],
                    "urgency": "medium",
                    "confidence": 0.85,
                    "reasoning": "Water rising near Ghatal East",
                    "extracted_entities": {},
                    "suspicious_indicators": [],
                }
            )
        return json.dumps(
            {
                "language": "hi-en",
                "incident_type": "flood",
                "location": "Ghatal",
                "location_evidence": "Ghatal mein paani",
                "people_affected": 4,
                "injuries": 1,
                "resources_required": ["rescue_boat"],
                "urgency": "high",
                "confidence": 0.92,
                "reasoning": "Flooding in Ghatal",
                "extracted_entities": {},
                "suspicious_indicators": [],
            }
        )

    async def mock_geo(q: str):
        if "Ghatal East" in q:
            # ~2.2 km from Ghatal -> should flag POSSIBLE_DUPLICATE rather than auto-merge
            return (22.680, 87.740, "Ghatal East")
        if "Ghatal" in q:
            return (22.660, 87.740, "Ghatal")
        if "Howrah" in q:
            return (22.585, 88.330, "Howrah Maidan")
        return None

    async def capture_slack(
        inc,
        *,
        is_duplicate_location_update: bool = False,
        is_confirmed_update: bool = False,
    ) -> bool:
        slack_calls.append(
            {
                "ticket": inc.ticket_reference,
                "is_dup_update": is_duplicate_location_update,
                "is_confirmed_update": is_confirmed_update,
                "people_affected": inc.people_affected,
                "report_count": inc.report_count,
            }
        )
        return True

    app.dependency_overrides[get_extractor] = lambda: ExtractorStage(
        gemini_caller=mock_gemini
    )
    app.dependency_overrides[get_geocoder] = lambda: GeocoderService(
        primary_fetcher=mock_geo
    )
    app.dependency_overrides[get_slack_notifier] = lambda: capture_slack
    try:
        client = TestClient(app)
        u1 = client.post(
            "/api/auth/login", json={"role": "user", "identifier": "user-1"}
        ).json()["session_id"]
        u2 = client.post(
            "/api/auth/login", json={"role": "user", "identifier": "user-2"}
        ).json()["session_id"]

        # 1. User 1 reports Ghatal flood -> new unconfirmed ticket (no Slack yet).
        r1 = client.post(
            "/api/reports",
            headers={"X-Session-Id": u1},
            json={
                "original_message": "Ghatal mein paani bhar gaya, 4 log phase hain",
                "idempotency_key": "u1-ghatal-1",
            },
        )
        assert r1.status_code == 201
        ticket_1 = r1.json()["incident"]["ticket_reference"]
        inc_1_id = r1.json()["incident"]["id"]
        assert (
            r1.json()["incident"]["location_status"]
            == LocationStatus.GEOCODED_UNVERIFIED.value
        )
        assert len(slack_calls) == 0

        # Admin confirms ticket_1 -> Slack rescue-team alert fires now.
        monkeypatch.setenv("ADMIN_USERNAME", "operator")
        monkeypatch.setenv("ADMIN_PASSCODE", "ops-pass-999")
        admin_sid = client.post(
            "/api/auth/login",
            json={"role": "admin", "identifier": "operator", "passcode": "ops-pass-999"},
        ).json()["session_id"]
        conf_res = client.post(
            f"/api/incidents/{inc_1_id}/confirm",
            headers={"X-Session-Id": admin_sid},
            json={"verify_location": False},
        )
        assert conf_res.status_code == 200
        assert len(slack_calls) == 1
        assert slack_calls[0]["is_confirmed_update"] is True

        # 2. Same user (User 1) tries again at same location -> BLOCKED, no new ticket or Slack!
        r_same_user = client.post(
            "/api/reports",
            headers={"X-Session-Id": u1},
            json={
                "original_message": "Ghatal mein paani badh raha hai please help",
                "idempotency_key": "u1-ghatal-2",
            },
        )
        assert r_same_user.status_code == 200
        assert r_same_user.json()["created"] is False
        assert r_same_user.json()["dedupe_outcome"] == "SAME_USER_DUPLICATE_BLOCKED"
        assert r_same_user.json()["incident"]["ticket_reference"] == ticket_1
        assert len(slack_calls) == 1

        # 3. Same user (User 1) reports a DIFFERENT location -> allowed (unconfirmed, no Slack yet).
        r_diff_loc = client.post(
            "/api/reports",
            headers={"X-Session-Id": u1},
            json={
                "original_message": "Howrah Maidan mein paani bhar gaya hai",
                "idempotency_key": "u1-howrah-1",
            },
        )
        assert r_diff_loc.status_code == 201
        assert len(slack_calls) == 1

        # 4. Different user (User 2) reports matching confirmed Ghatal flood -> links to ticket_1,
        #    updates affected count (4 + 4 = 8), preserves both source reports, sends follow-up notice!
        r_u2 = client.post(
            "/api/reports",
            headers={"X-Session-Id": u2},
            json={
                "original_message": "Ghatal mein paani bhar gaya, 4 log aur phase hain",
                "idempotency_key": "u2-ghatal-1",
            },
        )
        assert r_u2.status_code == 200
        assert r_u2.json()["dedupe_outcome"] == "AUTO_LINKED_EXISTING"
        assert r_u2.json()["is_duplicate_location_update"] is True
        linked = r_u2.json()["incident"]
        assert linked["id"] == inc_1_id
        assert linked["report_count"] == 2
        assert linked["people_affected"] == 8
        assert len(linked["source_reports"]) == 2
        assert len(slack_calls) == 2
        assert slack_calls[1]["is_dup_update"] is True
        assert slack_calls[1]["people_affected"] == 8

        # 5. Nearby location (~2.2 km away) -> kept separate + flagged POSSIBLE_DUPLICATE.
        r_nearby = client.post(
            "/api/reports",
            json={
                "original_message": "Nearby Ghatal East water rising",
                "idempotency_key": "anon-nearby-1",
            },
        )
        assert r_nearby.status_code == 201
        nearby_inc = r_nearby.json()["incident"]
        assert nearby_inc["id"] != inc_1_id
        assert "POSSIBLE_DUPLICATE" in nearby_inc["flags"]

        dups = client.get(f"/api/incidents/{nearby_inc['id']}/duplicates").json()[
            "duplicates"
        ]
        assert len(dups) == 1
        assert dups[0]["status"] == "PROPOSED"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.regression
@pytest.mark.sanity
async def test_slack_graceful_noop_and_idempotency(
    isolated_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inc, _ = db.ingest_raw_report(
        __import__(
            "models.incident", fromlist=["ReportIngestRequest"]
        ).ReportIngestRequest(original_message="Test slack resilience")
    )
    # Placeholder webhook -> graceful False, no exception.
    monkeypatch.setenv(
        "SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/your/webhook/url"
    )
    assert await notify_slack_safe(inc) is False

    # Configured webhook -> sends once, then blocks repeat new-ticket alert.
    monkeypatch.setenv(
        "SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T000/B000/XXX"
    )
    sent_payloads: list[dict] = []

    async def fake_post(_url: str, payload: dict) -> int:
        sent_payloads.append(payload)
        return 200

    # Unconfirmed incident -> skipped even with valid webhook.
    assert await notify_slack_safe(inc, poster=fake_post) is False
    assert len(sent_payloads) == 0

    confirmed = db.confirm_incident(inc.id, operator_id="admin-1", verify_location=False)
    assert confirmed is not None

    assert await notify_slack_safe(confirmed, poster=fake_post) is True
    refreshed = db.get_incident_by_id(inc.id)
    assert refreshed is not None and refreshed.slack_notified_at is not None
    assert await notify_slack_safe(refreshed, poster=fake_post) is False
    assert len(sent_payloads) == 1

    # Duplicate location update notice still posts follow-up message.
    assert (
        await notify_slack_safe(
            refreshed, is_duplicate_location_update=True, poster=fake_post
        )
        is True
    )
    assert "One more case from previously reported location" in sent_payloads[1]["text"]


@pytest.mark.performance
@pytest.mark.load
def test_deduper_scoring_performance_under_200_candidates() -> None:
    deduper = DeduperStage()
    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    candidates = []
    for i in range(200):
        candidates.append(
            __import__("models.incident", fromlist=["IncidentRecord"]).IncidentRecord(
                id=i + 1,
                ticket_reference=f"INC-{i:04d}",
                incident_type="flood",
                original_message=f"Flood at zone {i}",
                location_text=f"Zone {i}",
                location_evidence=f"at Zone {i}",
                latitude=22.5 + (i * 0.01),
                longitude=88.3 + (i * 0.01),
                normalized_location_key=f"zone {i}",
                created_at=now.isoformat(),
                updated_at=now.isoformat(),
            )
        )

    started = time.perf_counter()
    res = deduper.evaluate(
        user_id="perf-user",
        original_message="Flood at Zone 199",
        extracted=ExtractedIncident(
            incident_type="flood", location="Zone 199", location_evidence="at Zone 199"
        ),
        geocoding=__import__(
            "services.geocoder", fromlist=["GeocodingResult"]
        ).GeocodingResult(
            location_text="Zone 199",
            normalized_location_key="zone 199",
            latitude=22.5 + (199 * 0.01),
            longitude=88.3 + (199 * 0.01),
            location_status=LocationStatus.GEOCODED_UNVERIFIED,
        ),
        candidates=candidates,
        now=now,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert res.outcome == "AUTO_LINKED_EXISTING"
    assert elapsed_ms < 100.0


def test_device_geolocation_attached_when_no_place_name() -> None:
    """Browser GPS coordinates attach to ticket as GEOCODED_UNVERIFIED even without a place name."""
    db.init_db()

    async def mock_gemini(_msg: str) -> str:
        return json.dumps(
            {
                "language": "en",
                "incident_type": "medical_emergency",
                "location": None,
                "location_evidence": None,
                "people_affected": 2,
                "injuries": 1,
                "resources_required": ["ambulance"],
                "urgency": "high",
                "confidence": 0.9,
                "reasoning": "Medical emergency with no text location",
                "extracted_entities": {},
                "suspicious_indicators": [],
            }
        )

    async def mock_geo(_query: str) -> tuple[float, float, str] | None:
        return None

    async def noop_slack(*_args: object, **_kwargs: object) -> bool:
        return True

    app.dependency_overrides[get_extractor] = lambda: ExtractorStage(
        gemini_caller=mock_gemini
    )
    app.dependency_overrides[get_geocoder] = lambda: GeocoderService(
        primary_fetcher=mock_geo
    )
    app.dependency_overrides[get_slack_notifier] = lambda: noop_slack
    try:
        client = TestClient(app)
        u_resp = client.post(
            "/api/auth/login", json={"role": "user", "identifier": "gps-user"}
        )
        session_id = u_resp.json()["session_id"]

        r = client.post(
            "/api/reports",
            headers={"X-Session-Id": session_id},
            json={
                "original_message": "Two people injured here, please send help",
                "idempotency_key": f"gps-user-{__import__('uuid').uuid4()}",
                "user_latitude": 22.5726,
                "user_longitude": 88.3639,
            },
        )
        assert r.status_code == 201
        inc = r.json()["incident"]
        assert inc["latitude"] == pytest.approx(22.5726, abs=1e-4)
        assert inc["longitude"] == pytest.approx(88.3639, abs=1e-4)
        assert inc["location_status"] == LocationStatus.GEOCODED_UNVERIFIED.value
        assert "Device GPS" in (inc["location_text"] or "")
    finally:
        app.dependency_overrides.clear()
