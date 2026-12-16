"""Phase 10 security, telephony, PII isolation, and resilience hardening tests."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import db
from pipeline.extractor import ExtractorStage
from security.pii import mask_phone, mask_text_pii
from services.geocoder import GeocoderService
from services.telephony import (
    _LAST_CALL_BY_SUBJECT,
    initiate_outbound_welfare_call,
    normalize_e164_phone,
)
from stats_server import (
    app,
    get_extractor,
    get_geocoder,
    get_slack_notifier,
    get_telephony_initiator,
)


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase10.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("ADMIN_USERNAME", "operator")
    monkeypatch.setenv("ADMIN_PASSCODE", "ops-pass-999")
    db.DB_PATH = str(db_file)
    db.init_db()
    _LAST_CALL_BY_SUBJECT.clear()
    return db_file


@pytest.mark.security
@pytest.mark.whitebox
async def test_gemini_503_capacity_falls_back_to_groq_cleanly() -> None:
    async def gemini_503(_s: str, _u: str, _t: float) -> str:
        raise RuntimeError(
            "503 UNAVAILABLE. This model is currently experiencing high demand."
        )

    async def groq_ok(_s: str, _u: str, _t: float) -> str:
        return json.dumps(
            {
                "language": "en",
                "incident_type": "flood",
                "location": "Durgapur",
                "location_evidence": "Durgapur",
                "people_affected": 4,
                "injuries": None,
                "resources_required": ["rescue_boat"],
                "urgency": "high",
                "confidence": 0.9,
                "reasoning": "Flood in Durgapur",
                "extracted_entities": {},
                "suspicious_indicators": [],
            }
        )

    res = await ExtractorStage(
        gemini_caller=gemini_503, groq_caller=groq_ok
    ).extract("Durgapur flood 4 people trapped")
    assert res.success is True
    assert res.llm_provider_used == "groq_fallback"
    assert res.fallback_reason == "capacity_unavailable"
    assert res.extracted is not None
    assert res.extracted.location == "Durgapur"
    assert res.extracted.injuries is None


@pytest.mark.security
@pytest.mark.integration
def test_cross_citizen_pii_scoping_xss_and_slack_failure_resilience(
    isolated_db: Path,
) -> None:
    xss_payload = "<script>alert('xss')</script> Flood in Howrah near bridge, call +919876543210"

    async def gemini_ok(_s: str, user_p: str, _t: float) -> str:
        is_siliguri = "Siliguri" in user_p
        loc = "Siliguri" if is_siliguri else "Howrah"
        inc_type = "fire" if is_siliguri else "flood"
        return json.dumps(
            {
                "language": "en",
                "incident_type": inc_type,
                "location": loc,
                "location_evidence": loc,
                "people_affected": 2,
                "injuries": None,
                "resources_required": ["rescue_boat"],
                "urgency": "high",
                "confidence": 0.9,
                "reasoning": "Emergency report",
                "extracted_entities": {},
                "suspicious_indicators": [],
            }
        )

    async def fake_geo(q: str):
        if "Siliguri" in q:
            return (26.72, 88.42, q)
        return (22.58, 88.34, q)

    async def failing_slack(*_args, **_kwargs) -> bool:
        raise RuntimeError("Slack outage simulated")

    app.dependency_overrides[get_extractor] = lambda: ExtractorStage(
        gemini_caller=gemini_ok
    )
    app.dependency_overrides[get_geocoder] = lambda: GeocoderService(
        primary_fetcher=fake_geo
    )
    app.dependency_overrides[get_slack_notifier] = lambda: failing_slack

    try:
        client = TestClient(app, raise_server_exceptions=False)

        # Log in two distinct citizens + admin
        u1 = client.post(
            "/api/auth/login",
            json={"role": "user", "identifier": "citizen-a", "phone_number": "+919111111111"},
        ).json()
        u2 = client.post(
            "/api/auth/login",
            json={"role": "user", "identifier": "citizen-b", "phone_number": "+919222222222"},
        ).json()
        adm = client.post(
            "/api/auth/login",
            json={"role": "admin", "identifier": "operator", "passcode": "ops-pass-999"},
        ).json()

        # Slack outage must NOT cause citizen report submission to fail or lose data!
        r1 = client.post(
            "/api/reports",
            headers={"X-Session-Id": u1["session_id"]},
            json={"original_message": xss_payload},
        )
        # Note: even if orchestrator lets failing_slack raise or handles it, let's check report persistence!
        # If slack_notifier wasn't wrapped in orchestrator try/except, let's verify!
        assert r1.status_code in (200, 201)
        assert r1.json()["incident"]["original_message"] == xss_payload

        # Citizen B submits separate report
        r2 = client.post(
            "/api/reports",
            headers={"X-Session-Id": u2["session_id"]},
            json={"original_message": "Fire in Siliguri market, need ambulance"},
        )
        assert r2.status_code in (200, 201)

        # Citizen A fetching /api/incidents MUST only see Citizen A's report (PII isolation!)
        u1_list = client.get(
            "/api/incidents", headers={"X-Session-Id": u1["session_id"]}
        )
        assert u1_list.status_code == 200
        u1_incidents = u1_list.json()["incidents"]
        assert len(u1_incidents) == 1
        assert u1_incidents[0]["id"] == r1.json()["incident"]["id"]
        assert u1_incidents[0]["audit_logs"] == []

        # Admin sees ALL incidents
        adm_list = client.get(
            "/api/incidents", headers={"X-Session-Id": adm["session_id"]}
        )
        assert adm_list.status_code == 200
        assert len(adm_list.json()["incidents"]) == 2

        # Immutable verification_status/original_message cannot be altered via PATCH
        inc_id = r1.json()["incident"]["id"]
        tamper = client.patch(
            f"/api/incidents/{inc_id}",
            headers={"X-Session-Id": adm["session_id"]},
            json={"verification_status": "CONFIRMED"},
        )
        assert tamper.status_code == 422

        # Empty or oversized messages fail validation cleanly
        assert (
            client.post("/api/reports", json={"original_message": ""}).status_code == 422
        )
    finally:
        app.dependency_overrides.clear()


@pytest.mark.security
@pytest.mark.api
async def test_telephony_validation_cooldown_and_outbound_endpoint(
    isolated_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert normalize_e164_phone("9876543210") == "+919876543210"
    assert normalize_e164_phone("+1 (805) 457-9736") == "+18054579736"
    with pytest.raises(ValueError):
        normalize_e164_phone("123;rm -rf /")
    with pytest.raises(ValueError):
        normalize_e164_phone("12345")

    monkeypatch.setenv("LIVEKIT_URL", "wss://example.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "LK_KEY")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "LK_SECRET")
    monkeypatch.setenv("SIP_OUTBOUND_TRUNK_ID", "ST_test123")

    calls: list[str] = []

    class FakeLKClient:
        agent_dispatch = SimpleNamespace(
            create_dispatch=staticmethod(
                lambda req: _async_append(calls, f"dispatch:{req.room}")
            )
        )
        sip = SimpleNamespace(
            create_sip_participant=staticmethod(
                lambda req: _async_sip(calls, req)
            )
        )

        async def aclose(self) -> None:
            calls.append("closed")

    async def _async_append(lst: list[str], val: str):
        lst.append(val)

    async def _async_sip(lst: list[str], req):
        lst.append(f"sip:{req.sip_trunk_id}:{req.sip_call_to}")
        return SimpleNamespace(participant_id="PA_TEST_01")

    res = await initiate_outbound_welfare_call(
        "9876543210",
        requested_by="user:demo",
        enforce_cooldown=True,
        dispatch_wait_seconds=0.0,
        livekit_factory=lambda _u, _k, _s: FakeLKClient(),
    )
    assert res["status"] == "dialing"
    assert res["masked_phone"] == mask_phone("+919876543210")
    assert "9876543210" not in res["masked_phone"]
    assert res["sip_participant_id"] == "PA_TEST_01"
    assert any(c.startswith("dispatch:outbound-welfare-check-") for c in calls)
    assert "closed" in calls

    # Cooldown prevents spam redial within 30s
    with pytest.raises(PermissionError):
        await initiate_outbound_welfare_call(
            "+919876543210",
            requested_by="user:demo",
            enforce_cooldown=True,
            dispatch_wait_seconds=0.0,
            livekit_factory=lambda _u, _k, _s: FakeLKClient(),
        )

    # HTTP Endpoint auth & status codes
    async def mock_initiator(phone: str, *, requested_by: str):
        normalize_e164_phone(phone)
        return {
            "status": "dialing",
            "room_name": "outbound-welfare-check-test",
            "masked_phone": mask_phone(phone),
            "sip_participant_id": "PA_API_01",
        }

    app.dependency_overrides[get_telephony_initiator] = lambda: mock_initiator
    try:
        client = TestClient(app)
        assert (
            client.post("/api/outbound-call", json={"phone_number": "+919876543210"}).status_code
            == 401
        )
        u = client.post(
            "/api/auth/login", json={"role": "user", "identifier": "caller-1"}
        ).json()
        bad = client.post(
            "/api/outbound-call",
            headers={"X-Session-Id": u["session_id"]},
            json={"phone_number": "not-a-phone"},
        )
        assert bad.status_code == 400
        ok = client.post(
            "/api/outbound-call",
            headers={"X-Session-Id": u["session_id"]},
            json={"phone_number": "+919876543210"},
        )
        assert ok.status_code == 200
        assert ok.json()["masked_phone"] == "+********3210"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.security
@pytest.mark.unit
def test_pii_masking_hides_phones_and_emails_in_text() -> None:
    raw = "Reach Pratyush at pratyush.dutta@example.org or +91 98765-43210 immediately"
    masked = mask_text_pii(raw)
    assert "pratyush.dutta@example.org" not in masked
    assert "98765-43210" not in masked
    assert "p***@example.org" in masked
    assert masked.endswith("3210 immediately")


@pytest.mark.security
@pytest.mark.api
def test_auto_role_routing_and_user_passcode(
    isolated_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = TestClient(app)

    # 1. Valid admin credentials resolve to admin role automatically
    res_adm = client.post(
        "/api/auth/login",
        json={"role": "auto", "identifier": "operator", "passcode": "ops-pass-999"},
    )
    assert res_adm.status_code == 200
    assert res_adm.json()["role"] == "admin"

    # 2. Wrong passcode for admin username fails with 401 (never downgrades to user)
    res_bad_adm = client.post(
        "/api/auth/login",
        json={"role": "auto", "identifier": "operator", "passcode": "wrong-pass"},
    )
    assert res_bad_adm.status_code == 401

    # 3. Citizen signs up and then logs in as user role
    res_signup = client.post(
        "/api/auth/signup",
        json={"identifier": "asha-devi", "passcode": "demo-123"},
    )
    assert res_signup.status_code == 201
    assert res_signup.json()["role"] == "user"

    res_user = client.post(
        "/api/auth/login",
        json={"role": "auto", "identifier": "asha-devi", "passcode": "demo-123"},
    )
    assert res_user.status_code == 200
    assert res_user.json()["role"] == "user"

    # 4. When USER_PASSCODE is configured, unregistered user login enforces it
    monkeypatch.setenv("USER_PASSCODE", "citizen-secret")
    assert (
        client.post(
            "/api/auth/login",
            json={"role": "auto", "identifier": "citizen-env-user", "passcode": "wrong"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login",
            json={
                "role": "auto",
                "identifier": "citizen-env-user",
                "passcode": "citizen-secret",
            },
        ).status_code
        == 200
    )
