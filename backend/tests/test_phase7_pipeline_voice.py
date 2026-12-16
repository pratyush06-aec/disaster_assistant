"""Phase 7 tests: 5-stage orchestrator, voice persona & fallback LLM, and Slack retries."""

import json
from pathlib import Path

import pytest
from livekit.agents import llm as lk_llm

import agent
import db
from models.incident import ReportIngestRequest, VerificationStatus
from pipeline.extractor import ExtractorStage
from pipeline.orchestrator import IncidentPipeline
from prompts.voice_agent_v1 import SYSTEM_PROMPT, VOICE_PROMPT_VERSION
from services.geocoder import GeocoderService
from services.slack import notify_slack_safe


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase7.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    db.init_db()
    return db_file


@pytest.mark.integration
@pytest.mark.system
@pytest.mark.e2e
async def test_five_stage_orchestrator_end_to_end_traces(isolated_db: Path) -> None:
    async def mock_gemini(_sys: str, _usr: str, _t: float) -> str:
        return json.dumps(
            {
                "language": "bn-en",
                "incident_type": "flood",
                "location": "Kakdwip",
                "location_evidence": "Kakdwip e baandh bhenge geche",
                "people_affected": 12,
                "injuries": 2,
                "resources_required": ["rescue_boat", "medical_team"],
                "urgency": "critical",
                "confidence": 0.93,
                "reasoning": "Embankment breach at Kakdwip with 12 affected and 2 injured",
                "extracted_entities": {"locations": ["Kakdwip"]},
                "suspicious_indicators": [],
            }
        )

    async def mock_geo(q: str):
        return (21.87, 88.18, q)

    slack_sent: list[str] = []

    async def mock_slack(inc, *, is_duplicate_location_update: bool = False) -> bool:
        slack_sent.append(f"{inc.ticket_reference}:{is_duplicate_location_update}")
        return True

    pipeline = IncidentPipeline(
        extractor=ExtractorStage(gemini_caller=mock_gemini),
        geocoder=GeocoderService(primary_fetcher=mock_geo),
        slack_notifier=mock_slack,
    )
    res = await pipeline.process_report(
        ReportIngestRequest(
            original_message="Kakdwip e baandh bhenge geche, 12 jon atke ache, 2 jon আহত, boat dorkar",
            user_id="citizen-voice-1",
            source_channel="voice",
        )
    )
    assert res.created is True
    assert [t.stage for t in res.stage_traces] == [
        "EXTRACTOR",
        "PRIORITIZER",
        "DEDUPER",
        "PLANNER",
        "AUDITOR",
    ]
    assert all(t.status == "ok" for t in res.stage_traces)
    assert res.incident.verification_status == VerificationStatus.PENDING
    assert any(a.action == "PIPELINE_TRACE" for a in res.incident.audit_logs)
    assert len(slack_sent) == 0
    assert len(db.get_resource_recommendations(res.incident.id)) >= 4


@pytest.mark.unit
@pytest.mark.whitebox
def test_voice_prompt_callmi_persona_and_llm_fallback_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert VOICE_PROMPT_VERSION == "voice-agent-v1.0"
    assert "ENGLISH ONLY" in SYSTEM_PROMPT
    assert "Bengali" in SYSTEM_PROMPT
    assert "Hindi" in SYSTEM_PROMPT
    assert (
        "Now I will be asking you a few specific questions related to the crisis situation"
        in SYSTEM_PROMPT
    )

    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-google-key")
    monkeypatch.setenv("GROQ_API_KEY", "dummy-groq-key")
    llm_with_fallback = agent.build_voice_llm()
    assert isinstance(llm_with_fallback, lk_llm.FallbackAdapter)

    monkeypatch.setenv("GROQ_API_KEY", "your_groq_api_key_here")
    llm_primary_only = agent.build_voice_llm()
    assert not isinstance(llm_primary_only, lk_llm.FallbackAdapter)


@pytest.mark.regression
@pytest.mark.sanity
async def test_slack_retries_on_transient_503_and_recovers(
    isolated_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inc, _ = db.ingest_raw_report(ReportIngestRequest(original_message="Test retry"))
    confirmed = db.confirm_incident(inc.id, operator_id="admin-1", verify_location=False)
    assert confirmed is not None
    monkeypatch.setenv(
        "SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T111/B111/Z111"
    )

    attempts = 0

    async def flaky_poster(_url: str, _payload: dict) -> int:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return 503
        return 200

    ok = await notify_slack_safe(
        confirmed,
        is_confirmed_update=True,
        poster=flaky_poster,
        max_retries=2,
        retry_delay_seconds=0.01,
    )
    assert ok is True
    assert attempts == 3
