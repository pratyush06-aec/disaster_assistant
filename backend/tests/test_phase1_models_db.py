"""Phase 1 tests: data models, SQLite persistence, idempotency, 8h server sessions, and API."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import db
from models.incident import (
    ExtractedIncident,
    LocationStatus,
    LoginRequest,
    ProcessingStatus,
    ReportIngestRequest,
    VerificationStatus,
)
from pipeline.extractor import ExtractorStage
from security import pii, sessions
from services.geocoder import GeocoderService
from stats_server import app, get_extractor, get_geocoder, get_slack_notifier


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase1.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("ADMIN_USERNAME", "operator")
    monkeypatch.setenv("ADMIN_PASSCODE", "secret-pass-123")
    db.init_db()
    return db_file


def test_extracted_incident_preserves_unknowns_as_none() -> None:
    extracted = ExtractedIncident()
    assert extracted.location is None
    assert extracted.people_affected is None
    assert extracted.injuries is None
    assert extracted.resources_required == []
    assert extracted.confidence is None

    with pytest.raises(ValidationError):
        ExtractedIncident(injuries=-1)


def test_ingest_idempotency_and_immutable_original_message(isolated_db: Path) -> None:
    raw_msg = "Hamare gaon mein paani bhar gaya hai, 4 log chhat par phase hain"
    req = ReportIngestRequest(
        original_message=raw_msg,
        ticket_reference="ESC-1001",
        idempotency_key="ticket-1001",
        source_channel="voice",
        user_id="+919876543210",
    )
    inc1, created1 = db.ingest_raw_report(req)
    assert created1 is True
    assert inc1.ticket_reference == "ESC-1001"
    assert inc1.original_message == raw_msg
    assert inc1.location_status == LocationStatus.UNKNOWN
    assert len(inc1.source_reports) == 1
    assert len(inc1.audit_logs) == 1
    assert inc1.audit_logs[0].action == "INGESTED"

    # Repeated submission with same idempotency key must not create duplicate rows.
    inc2, created2 = db.ingest_raw_report(req)
    assert created2 is False
    assert inc2.id == inc1.id
    assert len(db.list_incidents()) == 1

    # Failed AI processing must never destroy or overwrite the original citizen message.
    failed = db.mark_processing_failure(inc1.id, "Gemini timeout")
    assert failed is not None
    assert failed.original_message == raw_msg
    assert failed.processing_status == ProcessingStatus.EXTRACTION_FAILED
    assert failed.verification_status == VerificationStatus.NEEDS_HUMAN_VERIFICATION
    assert any(a.action == "PROCESSING_FAILED" for a in failed.audit_logs)


def test_server_side_8h_session_lifecycle(isolated_db: Path) -> None:
    assert sessions.SESSION_TTL_SECONDS == 8 * 3600

    # User dummy login succeeds and expires in exactly 8 hours.
    user_sess = sessions.authenticate_and_create_session(
        LoginRequest(
            role="user",
            identifier="citizen-1",
            display_name="Asha",
            phone_number="+919800001111",
        )
    )
    assert user_sess is not None
    created = datetime.fromisoformat(user_sess.created_at)
    expires = datetime.fromisoformat(user_sess.expires_at)
    assert abs((expires - created) - timedelta(hours=8)) < timedelta(seconds=2)
    assert sessions.validate_session(user_sess.session_id) is not None

    # Admin login rejects bad passcode, accepts valid credentials.
    assert (
        sessions.authenticate_and_create_session(
            LoginRequest(role="admin", identifier="operator", passcode="wrong")
        )
        is None
    )
    admin_sess = sessions.authenticate_and_create_session(
        LoginRequest(role="admin", identifier="operator", passcode="secret-pass-123")
    )
    assert admin_sess is not None
    assert admin_sess.role == "admin"

    # Revoking invalidates session immediately.
    assert sessions.revoke_session(user_sess.session_id) is True
    assert sessions.validate_session(user_sess.session_id) is None

    # Expired session is rejected.
    expired_time = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    db.create_session_record(
        session_id="expired-tok",
        role="user",
        subject_id="citizen-2",
        display_name="Ravi",
        phone_number=None,
        created_at=expired_time,
        expires_at=expired_time,
    )
    assert sessions.validate_session("expired-tok") is None


def test_api_endpoints_stats_auth_and_incidents(isolated_db: Path) -> None:
    async def mock_gemini(_sys: str, _usr: str, _t: float) -> str:
        return (
            '{"language":"en","incident_type":"collapse","location":"Ghatal",'
            '"location_evidence":"near Ghatal","people_affected":null,"injuries":null,'
            '"resources_required":[],"urgency":"high","confidence":0.9,"reasoning":"test",'
            '"extracted_entities":{},"suspicious_indicators":[]}'
        )

    async def mock_geo(_q: str) -> tuple[float, float, str] | None:
        return (22.66, 87.74, "Ghatal")

    async def noop_slack(*_args, **_kwargs) -> bool:
        return False

    app.dependency_overrides[get_extractor] = lambda: ExtractorStage(
        gemini_caller=mock_gemini
    )
    app.dependency_overrides[get_geocoder] = lambda: GeocoderService(
        primary_fetcher=mock_geo
    )
    app.dependency_overrides[get_slack_notifier] = lambda: noop_slack
    try:
        client = TestClient(app)

        # Legacy stats endpoint remains intact.
        call_id = db.create_call_log()
        assert call_id is not None
        db.update_call_log(call_id, True, "Escalated")
        stats_res = client.get("/api/stats")
        assert stats_res.status_code == 200
        assert stats_res.json() == {"total": 1, "successful": 1, "failed": 0}

        # Auth login -> session check -> logout -> 401.
        login_res = client.post(
            "/api/auth/login",
            json={"role": "user", "identifier": "demo-user-1", "display_name": "Demo"},
        )
        assert login_res.status_code == 200
        sid = login_res.json()["session_id"]

        sess_res = client.get("/api/auth/session", headers={"X-Session-Id": sid})
        assert sess_res.status_code == 200
        assert sess_res.json()["subject_id"] == "demo-user-1"

        assert (
            client.post("/api/auth/logout", headers={"X-Session-Id": sid}).status_code
            == 200
        )
        assert (
            client.get("/api/auth/session", headers={"X-Session-Id": sid}).status_code
            == 401
        )

        # Report ingestion + retrieval + idempotency.
        r1 = client.post(
            "/api/reports",
            json={
                "original_message": "Bridge broken near Ghatal",
                "ticket_reference": "INC-GHATAL-1",
                "idempotency_key": "k-ghatal-1",
            },
        )
        assert r1.status_code == 201
        assert r1.json()["created"] is True
        inc_id = r1.json()["incident"]["id"]

        r2 = client.post(
            "/api/reports",
            json={
                "original_message": "Bridge broken near Ghatal",
                "ticket_reference": "INC-GHATAL-1",
                "idempotency_key": "k-ghatal-1",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["created"] is False

        list_res = client.get("/api/incidents")
        assert list_res.status_code == 200
        assert len(list_res.json()["incidents"]) == 1

        detail_res = client.get(f"/api/incidents/{inc_id}")
        assert detail_res.status_code == 200
        assert detail_res.json()["ticket_reference"] == "INC-GHATAL-1"
    finally:
        app.dependency_overrides.clear()


def test_pii_masking() -> None:
    assert pii.mask_phone("+919876543210") == "+********3210"
    masked = pii.mask_text_pii("Call +91 9876543210 or mail user@example.com")
    assert "9876543210" not in masked
    assert "user@example.com" not in masked
    assert "3210" in masked
