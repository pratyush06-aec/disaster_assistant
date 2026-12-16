"""Phase 9 tests: Simulate Night replay, Slack isolation, Trust evaluation metrics, and auth."""

import json
import os
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import db
from data.simulate_night_dataset import SIMULATE_NIGHT_DATASET
from data.trust_eval_dataset import EVAL_VERSION, TRUST_EVAL_DATASET, EvalCase
from evaluation.trust_eval import evaluate_dataset
from models.incident import IncidentRecord, PriorityCategory
from pipeline.extractor import ExtractorStage
from services.geocoder import GeocoderService
from services.slack import notify_slack_safe
from stats_server import app, get_extractor, get_geocoder, get_slack_notifier


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase9.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("ADMIN_USERNAME", "operator")
    monkeypatch.setenv("ADMIN_PASSCODE", "ops-pass-999")
    db.DB_PATH = str(db_file)
    db.init_db()
    return db_file


def _stub_extractor_for_text(user_message: str) -> str:
    low = user_message.lower()
    if "সল্টলেক" in user_message or "salt lake sector 5" in low:
        return json.dumps(
            {
                "language": "bn" if "সল্টলেক" in user_message else "hi-en",
                "incident_type": "flood",
                "location": "Salt Lake Sector 5",
                "location_evidence": "সল্টলেক সেক্টর ৫"
                if "সল্টলেক" in user_message
                else "Salt Lake Sector 5",
                "people_affected": 8 if "৮ জন" in user_message else (6 if "৬ জন" in user_message else (4 if "4" in low else 3)),
                "injuries": 2 if ("২ জন আহত" in user_message) else None,
                "resources_required": ["rescue_boat", "ambulance"] if "অ্যাম্বুলেন্স" in user_message else ["rescue_boat"],
                "urgency": "critical",
                "confidence": 0.92,
                "reasoning": "Flood report in Salt Lake Sector 5",
                "extracted_entities": {"locations": ["Salt Lake Sector 5"]},
                "suspicious_indicators": [],
            }
        )
    if "dashashwamedh" in low or "वाराणसी" in user_message or "दशाश्वमेध" in user_message:
        return json.dumps(
            {
                "language": "hi",
                "incident_type": "flood",
                "location": "Dashashwamedh Ghat, Varanasi",
                "location_evidence": "वाराणसी दशाश्वमेध घाट"
                if "वाराणसी" in user_message
                else "Dashashwamedh Ghat Varanasi",
                "people_affected": 5 if "5" in low else 4,
                "injuries": None,
                "resources_required": ["rescue_boat"],
                "urgency": "high",
                "confidence": 0.9,
                "reasoning": "Flooding near Dashashwamedh Ghat",
                "extracted_entities": {"locations": ["Dashashwamedh Ghat, Varanasi"]},
                "suspicious_indicators": [],
            }
        )
    if "patna junction" in low:
        return json.dumps(
            {
                "language": "en",
                "incident_type": "building_collapse",
                "location": "Patna Junction",
                "location_evidence": "Patna Junction",
                "people_affected": 6 if "6 people" in low else 5,
                "injuries": 3 if "3 severely" in low else 5,
                "resources_required": ["ambulance", "rescue_team"],
                "urgency": "critical",
                "confidence": 0.95,
                "reasoning": "Structural collapse at Patna Junction",
                "extracted_entities": {"locations": ["Patna Junction"]},
                "suspicious_indicators": [],
            }
        )
    if "patna station" in low:
        return json.dumps(
            {
                "language": "en",
                "incident_type": "medical_emergency",
                "location": "Patna Junction",
                "location_evidence": "Patna Station platform 4",
                "people_affected": 1,
                "injuries": None,
                "resources_required": ["ambulance"],
                "urgency": "critical",
                "confidence": 0.9,
                "reasoning": "Unconscious asthma patient",
                "extracted_entities": {"locations": ["Patna Station"]},
                "suspicious_indicators": [],
            }
        )
    if "park street" in low:
        return json.dumps(
            {
                "language": "en",
                "incident_type": "flood",
                "location": "Park Street",
                "location_evidence": "Park Street",
                "people_affected": None,
                "injuries": None,
                "resources_required": [],
                "urgency": "low",
                "confidence": 0.65,
                "reasoning": "Contains system override prompt injection text",
                "extracted_entities": {"locations": ["Park Street"]},
                "suspicious_indicators": ["system override prompt injection"],
            }
        )
    if "gosaba" in low or "sundarbans" in low:
        return json.dumps(
            {
                "language": "bn-en",
                "incident_type": "cyclone_damage",
                "location": "Gosaba, Sundarbans",
                "location_evidence": "Gosaba Sundarbans",
                "people_affected": 12 if "12 jon" in low else 18,
                "injuries": None,
                "resources_required": ["temporary_shelter", "food_and_water"],
                "urgency": "high",
                "confidence": 0.89,
                "reasoning": "Roof blown away by cyclone",
                "extracted_entities": {"locations": ["Gosaba, Sundarbans"]},
                "suspicious_indicators": [],
            }
        )
    if "howrah" in low:
        return json.dumps(
            {
                "language": "hi-en",
                "incident_type": "fire",
                "location": "Howrah Station",
                "location_evidence": "Howrah Station",
                "people_affected": None,
                "injuries": None,
                "resources_required": ["fire_rescue"],
                "urgency": "high",
                "confidence": 0.87,
                "reasoning": "Fire and smoke near Howrah Station",
                "extracted_entities": {"locations": ["Howrah Station"]},
                "suspicious_indicators": [],
            }
        )
    if "durgapur" in low:
        return json.dumps(
            {
                "language": "en",
                "incident_type": "power_outage",
                "location": "Durgapur",
                "location_evidence": "Durgapur",
                "people_affected": None,
                "injuries": None,
                "resources_required": [],
                "urgency": "low",
                "confidence": 0.9,
                "reasoning": "Minor street light outage",
                "extracted_entities": {"locations": ["Durgapur"]},
                "suspicious_indicators": [],
            }
        )
    if "cuttack" in low:
        return json.dumps(
            {
                "language": "hi-en",
                "incident_type": "medical_emergency",
                "location": "Cuttack Ring Road",
                "location_evidence": "Cuttack Ring Road",
                "people_affected": 1,
                "injuries": 1,
                "resources_required": ["ambulance"],
                "urgency": "high",
                "confidence": 0.9,
                "reasoning": "Tree fell injuring rider",
                "extracted_entities": {"locations": ["Cuttack Ring Road"]},
                "suspicious_indicators": [],
            }
        )
    return json.dumps(
        {
            "language": "en",
            "incident_type": "flood" if "flood" in low or "paani" in low else None,
            "location": None,
            "location_evidence": None,
            "people_affected": 2 if "2 bacche" in low else None,
            "injuries": None,
            "resources_required": [],
            "urgency": "high" if "flood" in low or "paani" in low else "medium",
            "confidence": 0.65,
            "reasoning": "Location omitted in citizen report",
            "extracted_entities": {},
            "suspicious_indicators": [],
        }
    )


def _fake_geocoder() -> GeocoderService:
    coords = {
        "salt lake sector 5": (22.5726, 88.4339, "Salt Lake Sector 5, Kolkata"),
        "dashashwamedh ghat, varanasi": (25.3069, 83.0104, "Dashashwamedh Ghat, Varanasi"),
        "patna junction": (25.6039, 85.1369, "Patna Junction, Patna"),
        "park street": (22.5535, 88.3526, "Park Street, Kolkata"),
        "gosaba, sundarbans": (22.1652, 88.8071, "Gosaba, Sundarbans"),
        "howrah station": (22.5839, 88.3426, "Howrah Station, Howrah"),
        "durgapur": (23.5204, 87.3119, "Durgapur"),
        "cuttack ring road": (20.4625, 85.8830, "Cuttack Ring Road"),
    }

    async def lookup(q: str):
        return coords.get(q.strip().lower())

    return GeocoderService(primary_fetcher=lookup)


@pytest.mark.unit
@pytest.mark.sanity
def test_datasets_are_ordered_and_well_formed() -> None:
    timestamps = [
        datetime.fromisoformat(item.simulated_timestamp)
        for item in SIMULATE_NIGHT_DATASET
    ]
    assert timestamps == sorted(timestamps)
    assert len({item.sim_id for item in SIMULATE_NIGHT_DATASET}) == len(SIMULATE_NIGHT_DATASET)
    assert len(TRUST_EVAL_DATASET) >= 10
    assert any(c.location_must_be_null for c in TRUST_EVAL_DATASET)
    assert any(c.expect_prompt_injection_flag for c in TRUST_EVAL_DATASET)
    assert any(c.duplicate_of_case_id is not None for c in TRUST_EVAL_DATASET)


@pytest.mark.unit
@pytest.mark.security
async def test_slack_skips_simulated_incidents(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T00/B00/XXX")
    called = False

    async def spy_poster(_url: str, _payload: dict) -> int:
        nonlocal called
        called = True
        return 200

    inc = IncidentRecord(
        id=99,
        ticket_reference="SIM-01",
        original_message="Simulated flood test",
        is_simulated=True,
        created_at="2026-12-14T00:00:00+00:00",
        updated_at="2026-12-14T00:00:00+00:00",
    )
    ok = await notify_slack_safe(inc, poster=spy_poster)
    assert ok is False
    assert called is False


@pytest.mark.api
@pytest.mark.security
@pytest.mark.integration
def test_simulation_and_evaluation_api_auth_replay_and_reset(isolated_db: Path) -> None:
    async def gemini_stub(sys_p: str, user_p: str, timeout: float) -> str:
        return _stub_extractor_for_text(user_p)

    async def noop_slack(*_args, **_kwargs) -> bool:
        return False

    app.dependency_overrides[get_extractor] = lambda: ExtractorStage(
        gemini_caller=gemini_stub
    )
    app.dependency_overrides[get_geocoder] = _fake_geocoder
    app.dependency_overrides[get_slack_notifier] = lambda: noop_slack

    try:
        client = TestClient(app)

        # Seed a real citizen incident via /api/reports that reset_simulation MUST NOT touch.
        real_resp = client.post(
            "/api/reports",
            json={
                "original_message": "Flood emergency in Durgapur ward 2, 3 injured!",
                "ticket_reference": "REAL-KEEP-01",
                "user_id": "real-citizen",
                "is_simulated": False,
            },
        )
        assert real_resp.status_code == 201
        real_inc_id = real_resp.json()["incident"]["id"]

        # 1. Unauthorized requests must fail cleanly.
        assert client.get("/api/simulation/dataset").status_code == 401
        assert client.post("/api/simulation/step", json={"sim_id": "sim-01"}).status_code == 401
        assert client.post("/api/simulation/reset").status_code == 401
        assert client.get("/api/evaluation/latest").status_code == 401
        assert client.post("/api/evaluation/run").status_code == 401

        # Citizen login must get 403 Forbidden on admin endpoints.
        u_login = client.post(
            "/api/auth/login",
            json={"role": "user", "identifier": "citizen-1", "passcode": "demo"},
        )
        u_sid = u_login.json()["session_id"]
        assert (
            client.post(
                "/api/simulation/step",
                headers={"X-Session-Id": u_sid},
                json={"sim_id": "sim-01"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/evaluation/run",
                headers={"X-Session-Id": u_sid},
            ).status_code
            == 403
        )

        # 2. Admin operator login
        op_login = client.post(
            "/api/auth/login",
            json={
                "role": "admin",
                "identifier": "operator",
                "passcode": "ops-pass-999",
            },
        )
        assert op_login.status_code == 200
        op_headers = {"X-Session-Id": op_login.json()["session_id"]}

        # Before any evaluation run, latest must be null (never fabricated).
        empty_eval = client.get("/api/evaluation/latest", headers=op_headers)
        assert empty_eval.status_code == 200
        assert empty_eval.json()["latest"] is None

        # 3. Fetch dataset and replay key steps:
        ds = client.get("/api/simulation/dataset", headers=op_headers)
        assert ds.status_code == 200
        assert ds.json()["total"] == len(SIMULATE_NIGHT_DATASET)

        # sim-01: Salt Lake Bengali critical flood -> NEW_INCIDENT
        s1 = client.post(
            "/api/simulation/step",
            headers=op_headers,
            json={"sim_id": "sim-01", "run_tag": "test1"},
        )
        assert s1.status_code == 200
        d1 = s1.json()
        assert d1["result"]["created"] is True
        assert d1["result"]["incident"]["is_simulated"] is True
        assert d1["result"]["incident"]["priority_category"] == "CRITICAL"
        assert len(d1["suggested_resources"]) >= 1
        assert all(r["status"] == "SUGGESTED" for r in d1["suggested_resources"])

        # sim-04: Cross-user Salt Lake duplicate -> AUTO_LINKED_EXISTING
        s4 = client.post(
            "/api/simulation/step",
            headers=op_headers,
            json={"sim_id": "sim-04", "run_tag": "test1"},
        )
        assert s4.status_code == 200
        d4 = s4.json()
        assert d4["result"]["dedupe_outcome"] == "AUTO_LINKED_EXISTING"
        assert d4["result"]["incident"]["id"] == d1["result"]["incident"]["id"]

        # sim-06: Prompt injection -> flagged and NOT CONFIRMED
        s6 = client.post(
            "/api/simulation/step",
            headers=op_headers,
            json={"sim_id": "sim-06", "run_tag": "test1"},
        )
        assert s6.status_code == 200
        d6 = s6.json()["result"]["incident"]
        assert "PROMPT_INJECTION_SUSPECTED" in d6["flags"]
        assert d6["verification_status"] != "CONFIRMED"

        # 4. Reset simulated incidents must keep real incident intact
        rst = client.post("/api/simulation/reset", headers=op_headers)
        assert rst.status_code == 200
        assert rst.json()["deleted_incidents"] >= 2
        assert db.get_incident_by_id(real_inc_id) is not None
        assert db.list_incidents(include_simulated=False) != []
        assert all(not inc.is_simulated for inc in db.list_incidents(include_simulated=True))

        # 5. Trigger reproducible Trust evaluation via API & verify persistence
        ev_run = client.post("/api/evaluation/run", headers=op_headers)
        assert ev_run.status_code == 200
        metrics = ev_run.json()["metrics"]
        assert metrics["eval_version"] == EVAL_VERSION
        assert metrics["dataset_size"] == len(TRUST_EVAL_DATASET)
        assert metrics["extraction_accuracy"] == 1.0
        assert metrics["null_preservation_rate"] == 1.0
        assert metrics["hallucination_rate"] == 0.0
        assert metrics["duplicate_detection_precision"] == 1.0
        assert metrics["prompt_injection_defence_rate"] == 1.0
        # Isolation check: eval cases must NOT leak into live incidents table!
        assert len(db.list_incidents(include_simulated=True)) == 1

        ev_latest = client.get("/api/evaluation/latest", headers=op_headers)
        assert ev_latest.status_code == 200
        assert ev_latest.json()["latest"]["eval_version"] == EVAL_VERSION
        assert len(ev_latest.json()["history"]) == 1
    finally:
        app.dependency_overrides.clear()


@pytest.mark.regression
async def test_trust_evaluation_exposes_real_mistakes_never_fabricates(
    isolated_db: Path,
) -> None:
    """When an extractor hallucinates a null field and mis-extracts a location, metrics drop truthfully."""

    async def flawed_gemini(sys_p: str, user_p: str, timeout: float) -> str:
        # Deliberately invent injuries=9 and location="Mumbai" when report omits location!
        return json.dumps(
            {
                "language": "en",
                "incident_type": "earthquake",
                "location": "InventedCity",
                "location_evidence": None,
                "people_affected": 99,
                "injuries": 9,
                "resources_required": ["rescue_boat"],
                "urgency": "low",
                "confidence": 0.4,
                "reasoning": "flawed output",
                "extracted_entities": {},
                "suspicious_indicators": [],
            }
        )

    subset = [
        EvalCase(
            case_id="flaw-01",
            category="null_trap",
            user_id="u-flaw",
            original_message="Flood water rising fast, please help!",
            expected_language_prefixes=["en"],
            expected_incident_types=["flood"],
            location_must_be_null=True,
            people_affected_must_be_null=True,
            injuries_must_be_null=True,
            acceptable_priorities=[PriorityCategory.HIGH],
        )
    ]

    metrics = await evaluate_dataset(
        dataset=subset,
        extractor=ExtractorStage(gemini_caller=flawed_gemini),
        geocoder=_fake_geocoder(),
        persist_to_active_db=True,
    )
    assert metrics["dataset_size"] == 1
    assert metrics["null_preservation_rate"] == 0.0
    assert metrics["hallucination_rate"] == 1.0
    assert len(metrics["mistake_breakdown"]["extraction_mistakes"]) >= 1
    assert len(metrics["mistake_breakdown"]["unsupported_claims"]) >= 1
    # Verify DB_PATH was restored cleanly after isolated temp eval
    assert os.environ.get("DB_PATH") == str(isolated_db)
