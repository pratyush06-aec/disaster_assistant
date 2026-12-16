"""Phase 6 tests: Planner resource recommendations, Auditor grounding checks, and isolation."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import db
from models.incident import ExtractedIncident, PriorityCategory, VerificationStatus
from pipeline.auditor import AuditorStage
from pipeline.extractor import ExtractorStage
from pipeline.planner import PlannerStage
from prompts.auditor_v1 import PROMPT_VERSION as AUDITOR_VERSION
from services.geocoder import GeocoderService
from stats_server import (
    app,
    get_auditor,
    get_extractor,
    get_geocoder,
    get_slack_notifier,
)


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase6.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    db.init_db()
    return db_file


@pytest.mark.unit
@pytest.mark.whitebox
def test_planner_recommends_grounded_ranked_resources_without_dispatch() -> None:
    planner = PlannerStage()
    ext = ExtractedIncident(
        language="hi-en",
        incident_type="flood",
        location="Ghatal",
        location_evidence="Ghatal",
        people_affected=8,
        injuries=2,
        resources_required=["rescue_boat"],
        confidence=0.9,
    )
    recs = planner.recommend(
        ext,
        priority_category=PriorityCategory.CRITICAL,
        original_message="Ghatal flood, 8 people trapped on roof, 2 injured, need rescue boat",
    )
    assert len(recs) >= 4
    codes = [r.resource_code for r in recs]
    assert "AMBULANCE" in codes
    assert "RESCUE_BOAT" in codes
    assert "RESCUE_TEAM" in codes
    assert "TEMP_SHELTER" in codes
    assert all(r.status == "SUGGESTED" for r in recs)
    assert all(r.suggested_priority == "IMMEDIATE" for r in recs)
    assert all(bool(r.reason) for r in recs)
    # Scores descending
    scores = [r.relevance_score for r in recs]
    assert scores == sorted(scores, reverse=True)

    # None extraction produces zero invented resources
    assert planner.recommend(None, priority_category=PriorityCategory.MEDIUM) == []


@pytest.mark.unit
@pytest.mark.security
def test_auditor_flags_unsupported_claims_contradictions_and_null_violations() -> None:
    auditor = AuditorStage()
    assert AUDITOR_VERSION == "auditor-v1.0"

    # 1. Clean grounded report passes
    clean = auditor.audit(
        original_message="Flood in Salt Lake, 4 people stranded",
        extracted=ExtractedIncident(
            language="en",
            incident_type="flood",
            location="Salt Lake",
            location_evidence="Salt Lake",
            people_affected=4,
            injuries=None,
            confidence=0.9,
        ),
    )
    assert clean.passed is True
    assert clean.requires_human_review is False

    # 2. Hallucinated location & fabricated count
    hallucinated = auditor.audit(
        original_message="Water rising fast please send help",
        extracted=ExtractedIncident(
            language="en",
            incident_type="flood",
            location="Kolkata",
            location_evidence="Kolkata",
            people_affected=15,
            confidence=0.85,
        ),
    )
    assert hallucinated.passed is False
    assert hallucinated.requires_human_review is True
    assert "UNSUPPORTED_CLAIM" in hallucinated.added_flags
    assert "NEEDS_HUMAN_VERIFICATION" in hallucinated.added_flags

    # 3. Null-preservation violation ("unknown" string) + injuries > people_affected
    inconsistent = auditor.audit(
        original_message="3 people hurt near bridge",
        extracted=ExtractedIncident(
            location="unknown",
            people_affected=2,
            injuries=5,
        ),
    )
    assert inconsistent.passed is False
    assert "UNSUPPORTED_CLAIM" in inconsistent.added_flags
    assert "CONTRADICTORY_INFO" in inconsistent.added_flags


@pytest.mark.api
@pytest.mark.integration
@pytest.mark.system
@pytest.mark.e2e
@pytest.mark.regression
def test_resources_endpoint_and_auditor_failure_isolation(isolated_db: Path) -> None:
    async def mock_gemini(_sys: str, usr: str, _t: float) -> str:
        if "HALLUCINATED" in usr:
            return json.dumps(
                {
                    "language": "en",
                    "incident_type": "flood",
                    "location": "Invented City",
                    "location_evidence": "Invented City",
                    "people_affected": 12,
                    "injuries": 0,
                    "resources_required": ["rescue_boat"],
                    "urgency": "high",
                    "confidence": 0.9,
                    "reasoning": "Hallucinated test",
                    "extracted_entities": {},
                    "suspicious_indicators": [],
                }
            )
        if "Murshidabad" in usr:
            return json.dumps(
                {
                    "language": "en",
                    "incident_type": "collapse",
                    "location": "Murshidabad",
                    "location_evidence": "Murshidabad",
                    "people_affected": 2,
                    "injuries": None,
                    "resources_required": ["rescue_team"],
                    "urgency": "high",
                    "confidence": 0.9,
                    "reasoning": "Embankment issue in Murshidabad",
                    "extracted_entities": {},
                    "suspicious_indicators": [],
                }
            )
        return json.dumps(
            {
                "language": "en",
                "incident_type": "flood",
                "location": "Malda",
                "location_evidence": "Malda",
                "people_affected": 5,
                "injuries": 1,
                "resources_required": ["rescue_boat"],
                "urgency": "high",
                "confidence": 0.92,
                "reasoning": "Flood in Malda",
                "extracted_entities": {},
                "suspicious_indicators": [],
            }
        )

    async def mock_geo(q: str):
        if "Malda" in q:
            return (25.01, 88.14, "Malda")
        if "Murshidabad" in q:
            return (24.18, 88.27, "Murshidabad")
        return None

    async def noop_geo(_q: str):
        return None

    async def noop_slack(*_args, **_kwargs) -> bool:
        return False

    app.dependency_overrides[get_extractor] = lambda: ExtractorStage(
        gemini_caller=mock_gemini
    )
    app.dependency_overrides[get_geocoder] = lambda: GeocoderService(
        primary_fetcher=mock_geo, fallback_fetcher=noop_geo
    )
    app.dependency_overrides[get_slack_notifier] = lambda: noop_slack
    try:
        client = TestClient(app)

        # 1. Valid report creates ranked SUGGESTED resources & clean audit
        r1 = client.post(
            "/api/reports",
            json={"original_message": "Flood in Malda, 5 people trapped, 1 injured"},
        )
        assert r1.status_code == 201
        inc1 = r1.json()["incident"]
        res_ep = client.get(f"/api/incidents/{inc1['id']}/resources")
        assert res_ep.status_code == 200
        assert res_ep.json()["auto_dispatch_enabled"] is False
        suggested = res_ep.json()["suggested_resources"]
        assert len(suggested) >= 3
        assert all(item["status"] == "SUGGESTED" for item in suggested)
        assert any(a["action"] == "PLANNED" for a in inc1["audit_logs"])
        assert any(a["action"] == "AUDITED" for a in inc1["audit_logs"])

        # 2. Hallucinated report is flagged UNSUPPORTED_CLAIM + NEEDS_HUMAN_VERIFICATION
        r2 = client.post(
            "/api/reports",
            json={"original_message": "HALLUCINATED water rising fast help"},
        )
        assert r2.status_code == 201
        inc2 = r2.json()["incident"]
        assert "UNSUPPORTED_CLAIM" in inc2["flags"]
        assert (
            inc2["verification_status"]
            == VerificationStatus.NEEDS_HUMAN_VERIFICATION.value
        )

        # 3. Audit crash does not erase valid source report
        class BrokenAuditor(AuditorStage):
            def audit(self, *, original_message: str, extracted):
                raise RuntimeError("Simulated auditor crash")

        app.dependency_overrides[get_auditor] = lambda: BrokenAuditor()
        r3 = client.post(
            "/api/reports",
            json={"original_message": "Murshidabad embankment leak, 2 people waiting"},
        )
        assert r3.status_code == 201
        inc3 = r3.json()["incident"]
        assert (
            inc3["original_message"] == "Murshidabad embankment leak, 2 people waiting"
        )
        assert any(a["action"] == "AUDIT_ERROR" for a in inc3["audit_logs"])
    finally:
        app.dependency_overrides.clear()
