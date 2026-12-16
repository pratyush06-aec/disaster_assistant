"""SQLite persistence layer for voice calls, server-side sessions, and disaster incidents."""

import json
import logging
import os
import random
import sqlite3
import string
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from models.incident import (
    AuditEntry,
    EditIncidentRequest,
    ExtractedIncident,
    IncidentRecord,
    LocationStatus,
    PriorityCategory,
    ProcessingStatus,
    ReportIngestRequest,
    SourceReportRecord,
    VerificationStatus,
)

logger = logging.getLogger("db")

_DEFAULT_DB_PATH = str(Path(__file__).resolve().parents[2] / "caller_data.db")


def get_db_path() -> str:
    """Resolve the SQLite path consistently regardless of working directory."""
    return os.environ.get("DB_PATH") or _DEFAULT_DB_PATH


# Keep module-level attribute for backward compatibility with existing callers/tests.
DB_PATH = get_db_path()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    db_path = os.environ.get("DB_PATH") or DB_PATH
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db() -> None:
    """Initialize all SQLite tables and indexes idempotently."""
    try:
        with _connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    name TEXT,
                    language_preference TEXT,
                    facts TEXT,
                    last_interaction DATETIME
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS escalations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reference_id TEXT,
                    phone_number TEXT,
                    who_needs_help TEXT,
                    what_happened TEXT,
                    agent_checked TEXT,
                    urgency TEXT,
                    language_followup TEXT,
                    timestamp DATETIME
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS call_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    successful INTEGER DEFAULT 0,
                    reason TEXT DEFAULT '',
                    timestamp DATETIME
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    display_name TEXT,
                    phone_number TEXT,
                    passcode_hash TEXT NOT NULL,
                    created_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    role TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    display_name TEXT,
                    phone_number TEXT,
                    created_at DATETIME NOT NULL,
                    expires_at DATETIME NOT NULL,
                    revoked_at DATETIME
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_reference TEXT NOT NULL UNIQUE,
                    incident_type TEXT,
                    language TEXT,
                    original_message TEXT NOT NULL,
                    extracted_json TEXT,
                    location_text TEXT,
                    location_evidence TEXT,
                    latitude REAL,
                    longitude REAL,
                    location_status TEXT NOT NULL DEFAULT 'UNKNOWN',
                    normalized_location_key TEXT,
                    people_affected INTEGER,
                    injuries INTEGER,
                    resources_required_json TEXT DEFAULT '[]',
                    priority_category TEXT NOT NULL DEFAULT 'MEDIUM',
                    priority_score REAL NOT NULL DEFAULT 0.0,
                    priority_reason TEXT,
                    confidence REAL,
                    verification_status TEXT NOT NULL DEFAULT 'PENDING',
                    processing_status TEXT NOT NULL DEFAULT 'RECEIVED',
                    flags_json TEXT DEFAULT '[]',
                    prompt_version TEXT,
                    model_name TEXT,
                    llm_provider_used TEXT,
                    fallback_reason TEXT,
                    ruleset_version TEXT,
                    report_count INTEGER NOT NULL DEFAULT 1,
                    is_simulated INTEGER NOT NULL DEFAULT 0,
                    slack_notified_at DATETIME,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS source_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL REFERENCES incidents(id),
                    idempotency_key TEXT NOT NULL UNIQUE,
                    user_id TEXT,
                    source_channel TEXT NOT NULL,
                    original_message TEXT NOT NULL,
                    extracted_json TEXT,
                    location_text TEXT,
                    normalized_location_key TEXT,
                    language TEXT,
                    confidence REAL,
                    processing_status TEXT NOT NULL,
                    llm_provider_used TEXT,
                    fallback_reason TEXT,
                    prompt_version TEXT,
                    model_name TEXT,
                    is_simulated INTEGER NOT NULL DEFAULT 0,
                    created_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL REFERENCES incidents(id),
                    actor_type TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details_json TEXT DEFAULT '{}',
                    created_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS duplicate_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    parent_incident_id INTEGER NOT NULL REFERENCES incidents(id),
                    candidate_incident_id INTEGER REFERENCES incidents(id),
                    source_report_id INTEGER REFERENCES source_reports(id),
                    link_type TEXT NOT NULL,
                    similarity_score REAL NOT NULL DEFAULT 0.0,
                    reason TEXT,
                    status TEXT NOT NULL DEFAULT 'PROPOSED',
                    created_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS priority_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL REFERENCES incidents(id),
                    priority_category TEXT NOT NULL,
                    priority_score REAL NOT NULL,
                    reason TEXT NOT NULL,
                    ruleset_version TEXT NOT NULL,
                    created_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS resource_recommendations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL REFERENCES incidents(id),
                    resource_code TEXT NOT NULL,
                    resource_name TEXT NOT NULL,
                    suggested_priority TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'SUGGESTED',
                    created_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS evaluation_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    eval_version TEXT NOT NULL,
                    dataset_size INTEGER NOT NULL,
                    metrics_json TEXT NOT NULL,
                    created_at DATETIME NOT NULL
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_incidents_priority ON incidents(priority_category, verification_status)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_incidents_loc_key ON incidents(normalized_location_key)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_source_reports_user_loc ON source_reports(user_id, normalized_location_key)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_incident ON audit_logs(incident_id, created_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at)"
            )
            conn.commit()
    except Exception as e:
        logger.error("Failed to initialize database: %s", e)


# ── Legacy caller / escalation / call_log functions (preserved) ────────────


def get_caller(user_id: str) -> dict | None:
    try:
        with _connect() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            if row:
                data = dict(row)
                if data.get("facts"):
                    try:
                        data["facts"] = json.loads(data["facts"])
                    except Exception:
                        data["facts"] = {}
                return data
            return None
    except Exception as e:
        logger.error("Failed to fetch caller data: %s", e)
        return None


def upsert_caller(
    user_id: str, name: str, language_preference: str, facts: str | dict
) -> None:
    try:
        facts_str = json.dumps(facts) if isinstance(facts, dict) else facts
        now = _utc_now_iso()
        with _connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO users (user_id, name, language_preference, facts, last_interaction)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    name = excluded.name,
                    language_preference = excluded.language_preference,
                    facts = excluded.facts,
                    last_interaction = excluded.last_interaction
                """,
                (user_id, name, language_preference, facts_str, now),
            )
            conn.commit()
    except Exception as e:
        logger.error("Failed to upsert caller data: %s", e)


def create_escalation_record(
    reference_id: str,
    phone_number: str,
    who_needs_help: str,
    what_happened: str,
    agent_checked: str,
    urgency: str,
    language_followup: str,
) -> None:
    try:
        now = _utc_now_iso()
        with _connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO escalations (
                    reference_id, phone_number, who_needs_help, what_happened,
                    agent_checked, urgency, language_followup, timestamp
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reference_id,
                    phone_number,
                    who_needs_help,
                    what_happened,
                    agent_checked,
                    urgency,
                    language_followup,
                    now,
                ),
            )
            conn.commit()
    except Exception as e:
        logger.error("Failed to create escalation record: %s", e)


def create_call_log() -> int | None:
    """Create a new call log entry (defaults to failed). Returns the call_id."""
    try:
        now = _utc_now_iso()
        with _connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO call_logs (successful, reason, timestamp) VALUES (0, '', ?)",
                (now,),
            )
            conn.commit()
            return cursor.lastrowid
    except Exception as e:
        logger.error("Failed to create call log: %s", e)
        return None


def update_call_log(call_id: int, successful: bool, reason: str) -> None:
    """Update an existing call log with the outcome."""
    try:
        with _connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE call_logs SET successful = ?, reason = ? WHERE id = ?",
                (1 if successful else 0, reason, call_id),
            )
            conn.commit()
    except Exception as e:
        logger.error("Failed to update call log: %s", e)


def get_call_stats() -> dict[str, int]:
    """Return aggregate call stats: total, successful, failed."""
    try:
        with _connect() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM call_logs")
            total = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM call_logs WHERE successful = 1")
            successful = cursor.fetchone()[0]
            return {
                "total": total,
                "successful": successful,
                "failed": total - successful,
            }
    except Exception as e:
        logger.error("Failed to get call stats: %s", e)
        return {"total": 0, "successful": 0, "failed": 0}


# ── Server-side session helpers ────────────────────────────────────────────


def get_user_by_username(username: str) -> dict[str, Any] | None:
    """Return a persisted citizen user account by username (case-insensitive)."""
    normalized = username.strip().lower()
    if not normalized:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM auth_accounts WHERE lower(username) = ?",
            (normalized,),
        ).fetchone()
    return dict(row) if row else None


def create_user_account(
    *,
    username: str,
    passcode_hash: str,
    display_name: str | None = None,
    phone_number: str | None = None,
) -> dict[str, Any]:
    """Persist a new citizen user account in SQLite."""
    cleaned = username.strip()
    now = _utc_now_iso()
    with _connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO auth_accounts (username, display_name, phone_number, passcode_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cleaned, display_name or cleaned, phone_number, passcode_hash, now),
        )
        user_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM auth_accounts WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else {"username": cleaned, "display_name": display_name or cleaned}


def create_session_record(
    session_id: str,
    role: str,
    subject_id: str,
    display_name: str | None,
    phone_number: str | None,
    created_at: str,
    expires_at: str,
) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO sessions (
                session_id, role, subject_id, display_name, phone_number, created_at, expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                role,
                subject_id,
                display_name,
                phone_number,
                created_at,
                expires_at,
            ),
        )
        conn.commit()


def get_session_record(session_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return dict(row) if row else None


def revoke_session_record(session_id: str) -> bool:
    now = _utc_now_iso()
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE session_id = ? AND revoked_at IS NULL",
            (now, session_id),
        )
        conn.commit()
        return cur.rowcount > 0


# ── Incident, source report & audit persistence ────────────────────────────


def _generate_ticket_reference() -> str:
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"INC-{suffix}"


def _json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _row_to_source_report(row: sqlite3.Row) -> SourceReportRecord:
    d = dict(row)
    extracted_raw = _json_loads(d.get("extracted_json"), None)
    return SourceReportRecord(
        id=d["id"],
        incident_id=d["incident_id"],
        idempotency_key=d["idempotency_key"],
        user_id=d.get("user_id"),
        source_channel=d["source_channel"],
        original_message=d["original_message"],
        extracted=ExtractedIncident(**extracted_raw) if extracted_raw else None,
        location_text=d.get("location_text"),
        normalized_location_key=d.get("normalized_location_key"),
        language=d.get("language"),
        confidence=d.get("confidence"),
        processing_status=ProcessingStatus(d["processing_status"]),
        llm_provider_used=d.get("llm_provider_used"),
        fallback_reason=d.get("fallback_reason"),
        prompt_version=d.get("prompt_version"),
        model_name=d.get("model_name"),
        is_simulated=bool(d.get("is_simulated", 0)),
        created_at=d["created_at"],
    )


def _row_to_audit_entry(row: sqlite3.Row) -> AuditEntry:
    d = dict(row)
    return AuditEntry(
        id=d["id"],
        incident_id=d["incident_id"],
        actor_type=d["actor_type"],
        actor_id=d["actor_id"],
        action=d["action"],
        details=_json_loads(d.get("details_json"), {}),
        created_at=d["created_at"],
    )


def _row_to_incident(
    conn: sqlite3.Connection, row: sqlite3.Row, include_children: bool = True
) -> IncidentRecord:
    d = dict(row)
    extracted_raw = _json_loads(d.get("extracted_json"), None)
    incident_id = d["id"]
    source_reports: list[SourceReportRecord] = []
    audit_logs: list[AuditEntry] = []

    if include_children:
        sr_rows = conn.execute(
            "SELECT * FROM source_reports WHERE incident_id = ? ORDER BY id ASC",
            (incident_id,),
        ).fetchall()
        source_reports = [_row_to_source_report(r) for r in sr_rows]
        al_rows = conn.execute(
            "SELECT * FROM audit_logs WHERE incident_id = ? ORDER BY id ASC",
            (incident_id,),
        ).fetchall()
        audit_logs = [_row_to_audit_entry(r) for r in al_rows]

    return IncidentRecord(
        id=incident_id,
        ticket_reference=d["ticket_reference"],
        incident_type=d.get("incident_type"),
        language=d.get("language"),
        original_message=d["original_message"],
        extracted=ExtractedIncident(**extracted_raw) if extracted_raw else None,
        location_text=d.get("location_text"),
        location_evidence=d.get("location_evidence"),
        latitude=d.get("latitude"),
        longitude=d.get("longitude"),
        location_status=LocationStatus(d["location_status"]),
        normalized_location_key=d.get("normalized_location_key"),
        people_affected=d.get("people_affected"),
        injuries=d.get("injuries"),
        resources_required=_json_loads(d.get("resources_required_json"), []),
        priority_category=PriorityCategory(d["priority_category"]),
        priority_score=float(d["priority_score"]),
        priority_reason=d.get("priority_reason"),
        confidence=d.get("confidence"),
        verification_status=VerificationStatus(d["verification_status"]),
        processing_status=ProcessingStatus(d["processing_status"]),
        flags=_json_loads(d.get("flags_json"), []),
        prompt_version=d.get("prompt_version"),
        model_name=d.get("model_name"),
        llm_provider_used=d.get("llm_provider_used"),
        fallback_reason=d.get("fallback_reason"),
        ruleset_version=d.get("ruleset_version"),
        report_count=int(d.get("report_count", 1)),
        is_simulated=bool(d.get("is_simulated", 0)),
        slack_notified_at=d.get("slack_notified_at"),
        created_at=d["created_at"],
        updated_at=d["updated_at"],
        source_reports=source_reports,
        audit_logs=audit_logs,
    )


def ingest_raw_report(req: ReportIngestRequest) -> tuple[IncidentRecord, bool]:
    """Persist an incoming citizen report atomically with request-level idempotency.

    Returns (IncidentRecord, created). Repeated idempotency_key or ticket_reference
    returns the existing incident with created=False without modifying original data.
    """
    ticket_ref = (req.ticket_reference or _generate_ticket_reference()).strip()
    idemp_key = (req.idempotency_key or ticket_ref).strip()
    now = _utc_now_iso()

    with _connect() as conn:
        existing_sr = conn.execute(
            "SELECT incident_id FROM source_reports WHERE idempotency_key = ?",
            (idemp_key,),
        ).fetchone()
        if existing_sr:
            row = conn.execute(
                "SELECT * FROM incidents WHERE id = ?",
                (existing_sr["incident_id"],),
            ).fetchone()
            return _row_to_incident(conn, row), False

        existing_inc = conn.execute(
            "SELECT * FROM incidents WHERE ticket_reference = ?",
            (ticket_ref,),
        ).fetchone()
        if existing_inc:
            return _row_to_incident(conn, existing_inc), False

        cur = conn.execute(
            """
            INSERT INTO incidents (
                ticket_reference, original_message, location_status,
                priority_category, priority_score, verification_status,
                processing_status, is_simulated, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ticket_ref,
                req.original_message,
                LocationStatus.UNKNOWN.value,
                PriorityCategory.MEDIUM.value,
                0.0,
                VerificationStatus.PENDING.value,
                ProcessingStatus.RECEIVED.value,
                1 if req.is_simulated else 0,
                now,
                now,
            ),
        )
        incident_id = cur.lastrowid

        conn.execute(
            """
            INSERT INTO source_reports (
                incident_id, idempotency_key, user_id, source_channel,
                original_message, processing_status, is_simulated, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                idemp_key,
                req.user_id,
                req.source_channel,
                req.original_message,
                ProcessingStatus.RECEIVED.value,
                1 if req.is_simulated else 0,
                now,
            ),
        )

        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "citizen" if req.user_id else "system",
                req.user_id or req.source_channel,
                "INGESTED",
                json.dumps(
                    {"idempotency_key": idemp_key, "source_channel": req.source_channel}
                ),
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, row), True


def mark_processing_failure(
    incident_id: int,
    reason: str,
    status: ProcessingStatus = ProcessingStatus.EXTRACTION_FAILED,
    actor_id: str = "pipeline",
) -> IncidentRecord | None:
    """Record an AI/pipeline failure without mutating the immutable original_message."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT flags_json FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None
        flags = _json_loads(row["flags_json"], [])
        if "NEEDS_HUMAN_VERIFICATION" not in flags:
            flags.append("NEEDS_HUMAN_VERIFICATION")
        conn.execute(
            """
            UPDATE incidents
            SET processing_status = ?,
                verification_status = ?,
                flags_json = ?,
                fallback_reason = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                status.value,
                VerificationStatus.NEEDS_HUMAN_VERIFICATION.value,
                json.dumps(flags),
                reason[:500],
                now,
                incident_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "system",
                actor_id,
                "PROCESSING_FAILED",
                json.dumps({"status": status.value, "reason": reason[:500]}),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def save_extraction_result(
    incident_id: int,
    extracted: ExtractedIncident,
    *,
    prompt_version: str,
    model_name: str | None,
    llm_provider_used: str,
    fallback_reason: str | None = None,
    latency_ms: float = 0.0,
) -> IncidentRecord | None:
    """Persist validated extraction fields while keeping original_message immutable."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT flags_json FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None

        flags = _json_loads(row["flags_json"], [])
        if extracted.location is None and "MISSING_LOCATION" not in flags:
            flags.append("MISSING_LOCATION")
        if extracted.suspicious_indicators and "SUSPICIOUS_CONTENT" not in flags:
            flags.append("SUSPICIOUS_CONTENT")
        if (
            extracted.confidence is not None
            and extracted.confidence < 0.6
            and "LOW_CONFIDENCE" not in flags
        ):
            flags.append("LOW_CONFIDENCE")

        needs_review = bool(
            extracted.suspicious_indicators
            or extracted.location is None
            or (extracted.confidence is not None and extracted.confidence < 0.6)
        )
        if needs_review and "NEEDS_HUMAN_VERIFICATION" not in flags:
            flags.append("NEEDS_HUMAN_VERIFICATION")

        verification_status = (
            VerificationStatus.NEEDS_HUMAN_VERIFICATION.value
            if needs_review
            else VerificationStatus.PENDING.value
        )
        location_status = (
            LocationStatus.EXTRACTED.value
            if extracted.location
            else LocationStatus.UNKNOWN.value
        )
        extracted_json = extracted.model_dump_json()

        conn.execute(
            """
            UPDATE incidents
            SET incident_type = ?,
                language = ?,
                extracted_json = ?,
                location_text = ?,
                location_evidence = ?,
                location_status = ?,
                people_affected = ?,
                injuries = ?,
                resources_required_json = ?,
                confidence = ?,
                verification_status = ?,
                processing_status = ?,
                flags_json = ?,
                prompt_version = ?,
                model_name = ?,
                llm_provider_used = ?,
                fallback_reason = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                extracted.incident_type,
                extracted.language,
                extracted_json,
                extracted.location,
                extracted.location_evidence,
                location_status,
                extracted.people_affected,
                extracted.injuries,
                json.dumps(extracted.resources_required),
                extracted.confidence,
                verification_status,
                ProcessingStatus.PROCESSED.value,
                json.dumps(flags),
                prompt_version,
                model_name,
                llm_provider_used,
                fallback_reason,
                now,
                incident_id,
            ),
        )
        conn.execute(
            """
            UPDATE source_reports
            SET extracted_json = ?,
                location_text = ?,
                language = ?,
                confidence = ?,
                processing_status = ?,
                llm_provider_used = ?,
                fallback_reason = ?,
                prompt_version = ?,
                model_name = ?
            WHERE incident_id = ? AND id = (
                SELECT MIN(id) FROM source_reports WHERE incident_id = ?
            )
            """,
            (
                extracted_json,
                extracted.location,
                extracted.language,
                extracted.confidence,
                ProcessingStatus.PROCESSED.value,
                llm_provider_used,
                fallback_reason,
                prompt_version,
                model_name,
                incident_id,
                incident_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "system",
                "extractor",
                "EXTRACTED",
                json.dumps(
                    {
                        "prompt_version": prompt_version,
                        "model_name": model_name,
                        "llm_provider_used": llm_provider_used,
                        "fallback_reason": fallback_reason,
                        "latency_ms": latency_ms,
                    }
                ),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def append_audit_log(
    incident_id: int,
    actor_type: str,
    actor_id: str,
    action: str,
    details: dict[str, Any] | None = None,
) -> None:
    now = _utc_now_iso()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (incident_id, actor_type, actor_id, action, json.dumps(details or {}), now),
        )
        conn.commit()


def get_incident_by_id(
    incident_id: int, include_children: bool = True
) -> IncidentRecord | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return (
            _row_to_incident(conn, row, include_children=include_children)
            if row
            else None
        )


def get_incident_by_ticket(
    ticket_reference: str, include_children: bool = True
) -> IncidentRecord | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE ticket_reference = ?",
            (ticket_reference,),
        ).fetchone()
        return (
            _row_to_incident(conn, row, include_children=include_children)
            if row
            else None
        )


def list_incidents(
    limit: int = 100,
    priority: str | None = None,
    verification_status: str | None = None,
    include_simulated: bool = True,
    user_id: str | None = None,
) -> list[IncidentRecord]:
    clauses: list[str] = []
    params: list[Any] = []
    if priority:
        clauses.append("priority_category = ?")
        params.append(priority)
    if verification_status:
        clauses.append("verification_status = ?")
        params.append(verification_status)
    if not include_simulated:
        clauses.append("is_simulated = 0")
    if user_id:
        clauses.append(
            "EXISTS (SELECT 1 FROM source_reports sr WHERE sr.incident_id = incidents.id AND sr.user_id = ?)"
        )
        params.append(user_id)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = (
        f"SELECT * FROM incidents {where} ORDER BY priority_score DESC, id DESC LIMIT ?"
    )
    params.append(limit)

    with _connect() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
        return [
            _row_to_incident(conn, r, include_children=bool(user_id))
            for r in rows
        ]


def save_geocoding_result(
    incident_id: int,
    *,
    location_text: str | None,
    normalized_location_key: str | None,
    latitude: float | None,
    longitude: float | None,
    location_status: LocationStatus,
) -> IncidentRecord | None:
    """Persist normalized location and coordinates (never promoting to HUMAN_VERIFIED)."""
    if location_status == LocationStatus.HUMAN_VERIFIED:
        raise ValueError("Geocoding cannot set HUMAN_VERIFIED status")
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT id FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None
        conn.execute(
            """
            UPDATE incidents
            SET location_text = ?,
                normalized_location_key = ?,
                latitude = ?,
                longitude = ?,
                location_status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                location_text,
                normalized_location_key,
                latitude,
                longitude,
                location_status.value,
                now,
                incident_id,
            ),
        )
        conn.execute(
            """
            UPDATE source_reports
            SET location_text = ?,
                normalized_location_key = ?
            WHERE incident_id = ? AND id = (
                SELECT MIN(id) FROM source_reports WHERE incident_id = ?
            )
            """,
            (location_text, normalized_location_key, incident_id, incident_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def list_active_dedupe_candidates(
    *, is_simulated: bool = False, limit: int = 200
) -> list[IncidentRecord]:
    """Return active non-rejected incidents with source_reports for deduplication."""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM incidents
            WHERE verification_status != ? AND is_simulated = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (VerificationStatus.REJECTED.value, 1 if is_simulated else 0, limit),
        ).fetchall()
        return [_row_to_incident(conn, r, include_children=True) for r in rows]


def _delete_provisional_incident(conn: sqlite3.Connection, provisional_id: int) -> None:
    conn.execute("DELETE FROM audit_logs WHERE incident_id = ?", (provisional_id,))
    conn.execute(
        "DELETE FROM priority_history WHERE incident_id = ?", (provisional_id,)
    )
    conn.execute(
        "DELETE FROM resource_recommendations WHERE incident_id = ?", (provisional_id,)
    )
    conn.execute(
        """
        DELETE FROM duplicate_links
        WHERE parent_incident_id = ?
           OR candidate_incident_id = ?
           OR source_report_id IN (
               SELECT id FROM source_reports WHERE incident_id = ?
           )
        """,
        (provisional_id, provisional_id, provisional_id),
    )
    conn.execute("DELETE FROM source_reports WHERE incident_id = ?", (provisional_id,))
    conn.execute("DELETE FROM incidents WHERE id = ?", (provisional_id,))


def apply_dedupe_decision(
    *,
    provisional_incident_id: int,
    outcome: str,
    target_incident_id: int | None,
    similarity_score: float,
    reason: str,
    user_id: str | None = None,
) -> IncidentRecord | None:
    """Apply DeduperStage decision atomically while preserving every citizen SourceReport."""
    now = _utc_now_iso()
    with _connect() as conn:
        if outcome == "SAME_USER_DUPLICATE_BLOCKED" and target_incident_id is not None:
            _delete_provisional_incident(conn, provisional_incident_id)
            conn.execute(
                """
                INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    target_incident_id,
                    "system",
                    "deduper",
                    "SAME_USER_DUPLICATE_BLOCKED",
                    json.dumps({"user_id": user_id, "reason": reason}),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (target_incident_id,)
            ).fetchone()
            return _row_to_incident(conn, row) if row else None

        if outcome == "AUTO_LINKED_EXISTING" and target_incident_id is not None:
            prov_inc = conn.execute(
                "SELECT people_affected, injuries, resources_required_json FROM incidents WHERE id = ?",
                (provisional_incident_id,),
            ).fetchone()
            target_inc = conn.execute(
                "SELECT people_affected, injuries, resources_required_json, report_count FROM incidents WHERE id = ?",
                (target_incident_id,),
            ).fetchone()
            if not prov_inc or not target_inc:
                return None

            sr_row = conn.execute(
                "SELECT id FROM source_reports WHERE incident_id = ? ORDER BY id ASC LIMIT 1",
                (provisional_incident_id,),
            ).fetchone()
            sr_id = sr_row["id"] if sr_row else None

            if sr_id is not None:
                conn.execute(
                    "UPDATE source_reports SET incident_id = ? WHERE id = ?",
                    (target_incident_id, sr_id),
                )

            def _combine_counts(a: int | None, b: int | None) -> int | None:
                if a is not None and b is not None:
                    return a + b
                return a if a is not None else b

            combined_affected = _combine_counts(
                target_inc["people_affected"], prov_inc["people_affected"]
            )
            combined_injuries = _combine_counts(
                target_inc["injuries"], prov_inc["injuries"]
            )
            merged_resources = sorted(
                set(_json_loads(target_inc["resources_required_json"], []))
                | set(_json_loads(prov_inc["resources_required_json"], []))
            )
            new_report_count = int(target_inc["report_count"]) + 1

            conn.execute(
                """
                UPDATE incidents
                SET report_count = ?,
                    people_affected = ?,
                    injuries = ?,
                    resources_required_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    new_report_count,
                    combined_affected,
                    combined_injuries,
                    json.dumps(merged_resources),
                    now,
                    target_incident_id,
                ),
            )
            _delete_provisional_incident(conn, provisional_incident_id)
            conn.execute(
                """
                INSERT INTO duplicate_links (
                    parent_incident_id, candidate_incident_id, source_report_id,
                    link_type, similarity_score, reason, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_incident_id,
                    None,
                    sr_id,
                    "AUTO_MERGED",
                    similarity_score,
                    reason,
                    "MERGED",
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    target_incident_id,
                    "system",
                    "deduper",
                    "DEDUPLICATED",
                    json.dumps(
                        {
                            "source_report_id": sr_id,
                            "similarity_score": similarity_score,
                            "reason": reason,
                            "report_count": new_report_count,
                            "people_affected": combined_affected,
                        }
                    ),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (target_incident_id,)
            ).fetchone()
            return _row_to_incident(conn, row) if row else None

        if outcome == "POSSIBLE_DUPLICATE_FLAGGED" and target_incident_id is not None:
            row = conn.execute(
                "SELECT flags_json FROM incidents WHERE id = ?",
                (provisional_incident_id,),
            ).fetchone()
            if row:
                flags = _json_loads(row["flags_json"], [])
                for f in ("POSSIBLE_DUPLICATE", "NEEDS_HUMAN_VERIFICATION"):
                    if f not in flags:
                        flags.append(f)
                conn.execute(
                    """
                    UPDATE incidents
                    SET flags_json = ?,
                        verification_status = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps(flags),
                        VerificationStatus.NEEDS_HUMAN_VERIFICATION.value,
                        now,
                        provisional_incident_id,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO duplicate_links (
                        parent_incident_id, candidate_incident_id, source_report_id,
                        link_type, similarity_score, reason, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        target_incident_id,
                        provisional_incident_id,
                        None,
                        "POSSIBLE_DUPLICATE",
                        similarity_score,
                        reason,
                        "PROPOSED",
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        provisional_incident_id,
                        "system",
                        "deduper",
                        "POSSIBLE_DUPLICATE_FLAGGED",
                        json.dumps(
                            {
                                "candidate_parent_id": target_incident_id,
                                "similarity_score": similarity_score,
                                "reason": reason,
                            }
                        ),
                        now,
                    ),
                )
                conn.commit()

        row = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (provisional_incident_id,)
        ).fetchone()
        return _row_to_incident(conn, row) if row else None


def get_duplicate_links(incident_id: int) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM duplicate_links
            WHERE parent_incident_id = ? OR candidate_incident_id = ?
            ORDER BY id DESC
            """,
            (incident_id, incident_id),
        ).fetchall()
        return [dict(r) for r in rows]


def mark_slack_notified(incident_id: int) -> None:
    now = _utc_now_iso()
    with _connect() as conn:
        conn.execute(
            "UPDATE incidents SET slack_notified_at = ? WHERE id = ? AND slack_notified_at IS NULL",
            (now, incident_id),
        )
        conn.commit()


def save_priority_result(
    incident_id: int,
    *,
    priority_category: PriorityCategory,
    priority_score: float,
    priority_reason: str,
    ruleset_version: str,
) -> IncidentRecord | None:
    """Persist deterministic priority score, reason, ruleset version, and history."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT id FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None
        conn.execute(
            """
            UPDATE incidents
            SET priority_category = ?,
                priority_score = ?,
                priority_reason = ?,
                ruleset_version = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                priority_category.value,
                priority_score,
                priority_reason,
                ruleset_version,
                now,
                incident_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO priority_history (
                incident_id, priority_category, priority_score, reason, ruleset_version, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                priority_category.value,
                priority_score,
                priority_reason,
                ruleset_version,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "system",
                "prioritizer",
                "PRIORITIZED",
                json.dumps(
                    {
                        "priority_category": priority_category.value,
                        "priority_score": priority_score,
                        "priority_reason": priority_reason,
                        "ruleset_version": ruleset_version,
                    }
                ),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def get_priority_history(incident_id: int) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM priority_history WHERE incident_id = ? ORDER BY id ASC",
            (incident_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_audit_logs(incident_id: int) -> list[AuditEntry]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE incident_id = ? ORDER BY id ASC",
            (incident_id,),
        ).fetchall()
        return [_row_to_audit_entry(r) for r in rows]


def update_flags_and_verification(
    incident_id: int,
    *,
    flags: list[str],
    needs_human_verification: bool,
) -> IncidentRecord | None:
    """Update system flags; AI/system may set NEEDS_HUMAN_VERIFICATION, never CONFIRMED."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT verification_status FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None
        current_status = row["verification_status"]
        if current_status in (
            VerificationStatus.CONFIRMED.value,
            VerificationStatus.REJECTED.value,
        ):
            new_status = current_status
        elif needs_human_verification:
            new_status = VerificationStatus.NEEDS_HUMAN_VERIFICATION.value
        else:
            new_status = VerificationStatus.PENDING.value

        conn.execute(
            """
            UPDATE incidents
            SET flags_json = ?,
                verification_status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(flags), new_status, now, incident_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def confirm_incident(
    incident_id: int,
    *,
    operator_id: str,
    note: str | None = None,
    verify_location: bool = False,
) -> IncidentRecord | None:
    """Human operator confirms an incident (and optionally verifies its coordinates)."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None

        loc_status = row["location_status"]
        if verify_location:
            if (
                row["latitude"] is None
                or row["longitude"] is None
                or loc_status == LocationStatus.INVALID.value
            ):
                raise ValueError(
                    "Cannot mark location HUMAN_VERIFIED without valid coordinates"
                )
            loc_status = LocationStatus.HUMAN_VERIFIED.value

        conn.execute(
            """
            UPDATE incidents
            SET verification_status = ?,
                location_status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (VerificationStatus.CONFIRMED.value, loc_status, now, incident_id),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "operator",
                operator_id,
                "CONFIRM",
                json.dumps(
                    {
                        "previous_verification_status": row["verification_status"],
                        "new_verification_status": VerificationStatus.CONFIRMED.value,
                        "previous_location_status": row["location_status"],
                        "new_location_status": loc_status,
                        "note": note,
                    }
                ),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def edit_incident(
    incident_id: int,
    *,
    operator_id: str,
    patch: EditIncidentRequest,
) -> IncidentRecord | None:
    """Apply operator-authorized edits while keeping original_message immutable."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None

        updates: dict[str, Any] = {}
        diff: dict[str, dict[str, Any]] = {}
        fields_set = patch.model_fields_set

        scalar_map = {
            "incident_type": "incident_type",
            "location_text": "location_text",
            "latitude": "latitude",
            "longitude": "longitude",
            "people_affected": "people_affected",
            "injuries": "injuries",
            "priority_reason": "priority_reason",
        }
        for req_field, col in scalar_map.items():
            if req_field in fields_set:
                new_val = getattr(patch, req_field)
                if new_val != row[col]:
                    updates[col] = new_val
                    diff[col] = {"before": row[col], "after": new_val}

        if "location_text" in fields_set:
            from services.geocoder import normalize_location_key

            norm_key = normalize_location_key(patch.location_text)
            updates["normalized_location_key"] = norm_key

        if "resources_required" in fields_set and patch.resources_required is not None:
            old_res = _json_loads(row["resources_required_json"], [])
            if patch.resources_required != old_res:
                updates["resources_required_json"] = json.dumps(
                    patch.resources_required
                )
                diff["resources_required"] = {
                    "before": old_res,
                    "after": patch.resources_required,
                }

        if "location_status" in fields_set and patch.location_status is not None:
            new_lat = updates.get("latitude", row["latitude"])
            new_lon = updates.get("longitude", row["longitude"])
            if patch.location_status == LocationStatus.HUMAN_VERIFIED and (
                new_lat is None or new_lon is None
            ):
                raise ValueError(
                    "Cannot mark location HUMAN_VERIFIED without latitude and longitude"
                )
            if patch.location_status.value != row["location_status"]:
                updates["location_status"] = patch.location_status.value
                diff["location_status"] = {
                    "before": row["location_status"],
                    "after": patch.location_status.value,
                }

        if (
            "priority_category" in fields_set
            and patch.priority_category is not None
            and patch.priority_category.value != row["priority_category"]
        ):
            updates["priority_category"] = patch.priority_category.value
            diff["priority_category"] = {
                "before": row["priority_category"],
                "after": patch.priority_category.value,
            }
            reason = patch.priority_reason or f"Operator override by {operator_id}"
            updates["priority_reason"] = reason
            conn.execute(
                """
                    INSERT INTO priority_history (
                        incident_id, priority_category, priority_score, reason, ruleset_version, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                (
                    incident_id,
                    patch.priority_category.value,
                    float(row["priority_score"]),
                    reason,
                    f"operator-override:{operator_id}",
                    now,
                ),
            )

        if updates:
            updates["updated_at"] = now
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(
                f"UPDATE incidents SET {set_clause} WHERE id = ?",
                (*updates.values(), incident_id),
            )

        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "operator",
                operator_id,
                "EDIT",
                json.dumps({"diff": diff, "note": patch.note}),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def reject_incident(
    incident_id: int,
    *,
    operator_id: str,
    reason: str,
) -> IncidentRecord | None:
    """Mark an incident REJECTED while preserving the record and all source reports."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT verification_status FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if not row:
            return None
        conn.execute(
            """
            UPDATE incidents
            SET verification_status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (VerificationStatus.REJECTED.value, now, incident_id),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "operator",
                operator_id,
                "REJECT",
                json.dumps(
                    {
                        "previous_verification_status": row["verification_status"],
                        "reason": reason,
                    }
                ),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def merge_incidents(
    source_incident_id: int,
    target_incident_id: int,
    *,
    operator_id: str,
    note: str | None = None,
) -> IncidentRecord | None:
    """Operator-approved merge moving source reports & audit trail into target incident."""
    if source_incident_id == target_incident_id:
        raise ValueError("Cannot merge an incident into itself")
    now = _utc_now_iso()
    with _connect() as conn:
        src = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (source_incident_id,)
        ).fetchone()
        tgt = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (target_incident_id,)
        ).fetchone()
        if not src or not tgt:
            return None

        src_reports = conn.execute(
            "SELECT id FROM source_reports WHERE incident_id = ?", (source_incident_id,)
        ).fetchall()
        conn.execute(
            "UPDATE source_reports SET incident_id = ? WHERE incident_id = ?",
            (target_incident_id, source_incident_id),
        )

        def _combine(a: int | None, b: int | None) -> int | None:
            if a is not None and b is not None:
                return a + b
            return a if a is not None else b

        combined_affected = _combine(tgt["people_affected"], src["people_affected"])
        combined_injuries = _combine(tgt["injuries"], src["injuries"])
        merged_resources = sorted(
            set(_json_loads(tgt["resources_required_json"], []))
            | set(_json_loads(src["resources_required_json"], []))
        )
        new_count = int(tgt["report_count"]) + int(src["report_count"])

        conn.execute(
            """
            UPDATE incidents
            SET report_count = ?,
                people_affected = ?,
                injuries = ?,
                resources_required_json = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                new_count,
                combined_affected,
                combined_injuries,
                json.dumps(merged_resources),
                now,
                target_incident_id,
            ),
        )
        _delete_provisional_incident(conn, source_incident_id)
        conn.execute(
            """
            INSERT INTO duplicate_links (
                parent_incident_id, candidate_incident_id, source_report_id,
                link_type, similarity_score, reason, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                target_incident_id,
                None,
                src_reports[0]["id"] if src_reports else None,
                "OPERATOR_MERGED",
                1.0,
                note or f"Merged {src['ticket_reference']} by {operator_id}",
                "MERGED",
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                target_incident_id,
                "operator",
                operator_id,
                "MERGE",
                json.dumps(
                    {
                        "merged_ticket_reference": src["ticket_reference"],
                        "moved_source_report_ids": [r["id"] for r in src_reports],
                        "note": note,
                    }
                ),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (target_incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def save_resource_recommendations(
    incident_id: int,
    recommendations: list[dict[str, Any]],
) -> None:
    """Persist ranked resource suggestions (status is always SUGGESTED, never dispatched)."""
    now = _utc_now_iso()
    with _connect() as conn:
        if not conn.execute(
            "SELECT id FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone():
            return
        conn.execute(
            "DELETE FROM resource_recommendations WHERE incident_id = ?", (incident_id,)
        )
        for rec in recommendations:
            conn.execute(
                """
                INSERT INTO resource_recommendations (
                    incident_id, resource_code, resource_name, suggested_priority,
                    reason, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, 'SUGGESTED', ?)
                """,
                (
                    incident_id,
                    rec["resource_code"],
                    rec["resource_name"],
                    rec["suggested_priority"],
                    rec["reason"],
                    now,
                ),
            )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "system",
                "planner",
                "PLANNED",
                json.dumps(
                    {
                        "count": len(recommendations),
                        "resource_codes": [r["resource_code"] for r in recommendations],
                        "auto_dispatch": False,
                    }
                ),
                now,
            ),
        )
        conn.commit()


def get_resource_recommendations(incident_id: int) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM resource_recommendations WHERE incident_id = ? ORDER BY id ASC",
            (incident_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def record_audit_findings(
    incident_id: int,
    *,
    auditor_version: str,
    passed: bool,
    requires_human_review: bool,
    added_flags: list[str],
    issues: list[str],
) -> IncidentRecord | None:
    """Persist Auditor findings without ever setting CONFIRMED or erasing source reports."""
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute(
            "SELECT flags_json, verification_status FROM incidents WHERE id = ?",
            (incident_id,),
        ).fetchone()
        if not row:
            return None

        flags = _json_loads(row["flags_json"], [])
        for f in added_flags:
            if f not in flags:
                flags.append(f)

        current_ver = row["verification_status"]
        if requires_human_review and current_ver not in (
            VerificationStatus.CONFIRMED.value,
            VerificationStatus.REJECTED.value,
        ):
            new_ver = VerificationStatus.NEEDS_HUMAN_VERIFICATION.value
        else:
            new_ver = current_ver

        conn.execute(
            """
            UPDATE incidents
            SET flags_json = ?,
                verification_status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(flags), new_ver, now, incident_id),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (incident_id, actor_type, actor_id, action, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                "system",
                "auditor",
                "AUDITED",
                json.dumps(
                    {
                        "auditor_version": auditor_version,
                        "passed": passed,
                        "requires_human_review": requires_human_review,
                        "added_flags": added_flags,
                        "issues": issues,
                    }
                ),
                now,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        return _row_to_incident(conn, updated)


def delete_simulated_incidents() -> int:
    """Remove all synthetic simulation records while leaving real incidents intact."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id FROM incidents WHERE is_simulated = 1"
        ).fetchall()
        for row in rows:
            _delete_provisional_incident(conn, int(row["id"]))
        conn.execute("DELETE FROM source_reports WHERE is_simulated = 1")
        conn.commit()
        return len(rows)


def save_evaluation_run(
    *,
    eval_version: str,
    dataset_size: int,
    metrics: dict[str, Any],
    created_at: str | None = None,
) -> dict[str, Any]:
    """Persist a measured Trust & Evaluation run in SQLite."""
    ts = created_at or _utc_now_iso()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO evaluation_runs (eval_version, dataset_size, metrics_json, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (eval_version, int(dataset_size), json.dumps(metrics), ts),
        )
        conn.commit()
        run_id = cur.lastrowid
        row = conn.execute(
            "SELECT * FROM evaluation_runs WHERE id = ?", (run_id,)
        ).fetchone()
        return {
            "id": row["id"],
            "eval_version": row["eval_version"],
            "dataset_size": row["dataset_size"],
            "metrics": _json_loads(row["metrics_json"], {}),
            "created_at": row["created_at"],
        }


def get_latest_evaluation_run() -> dict[str, Any] | None:
    """Return the most recent persisted evaluation run, or None if not yet evaluated."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM evaluation_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "eval_version": row["eval_version"],
            "dataset_size": row["dataset_size"],
            "metrics": _json_loads(row["metrics_json"], {}),
            "created_at": row["created_at"],
        }


def list_evaluation_runs(limit: int = 10) -> list[dict[str, Any]]:
    """Return recent persisted evaluation runs (newest first)."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM evaluation_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            {
                "id": r["id"],
                "eval_version": r["eval_version"],
                "dataset_size": r["dataset_size"],
                "metrics": _json_loads(r["metrics_json"], {}),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
