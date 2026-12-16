"""Pydantic domain models for incidents, citizen reports, sessions, and audits."""

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PriorityCategory(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class VerificationStatus(str, Enum):
    PENDING = "PENDING"
    NEEDS_HUMAN_VERIFICATION = "NEEDS_HUMAN_VERIFICATION"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class LocationStatus(str, Enum):
    UNKNOWN = "UNKNOWN"
    EXTRACTED = "EXTRACTED"
    GEOCODED_UNVERIFIED = "GEOCODED_UNVERIFIED"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"
    INVALID = "INVALID"


class ProcessingStatus(str, Enum):
    RECEIVED = "RECEIVED"
    PROCESSING = "PROCESSING"
    PROCESSED = "PROCESSED"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"
    PENDING_RETRY = "PENDING_RETRY"
    NEEDS_MANUAL_REVIEW = "NEEDS_MANUAL_REVIEW"


class ExtractedIncident(BaseModel):
    """Schema-validated extraction output. Unknown fields must remain None."""

    language: str | None = None
    incident_type: str | None = None
    location: str | None = None
    location_evidence: str | None = None
    people_affected: int | None = Field(default=None, ge=0)
    injuries: int | None = Field(default=None, ge=0)
    resources_required: list[str] = Field(default_factory=list)
    urgency: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    reasoning: str | None = None
    extracted_entities: dict[str, list[str]] = Field(default_factory=dict)
    suspicious_indicators: list[str] = Field(default_factory=list)


class ReportIngestRequest(BaseModel):
    """Incoming citizen report payload (text, voice escalation, or simulation)."""

    original_message: str = Field(min_length=1, max_length=10000)
    ticket_reference: str | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=128)
    source_channel: str = Field(default="web_text", max_length=32)
    user_id: str | None = Field(default=None, max_length=128)
    phone_number: str | None = Field(default=None, max_length=32)
    user_latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    user_longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    is_simulated: bool = False


class BulkReportIngestRequest(BaseModel):
    """Bulk citizen report ingestion payload."""

    reports: list[ReportIngestRequest] = Field(min_length=1, max_length=100)


class SourceReportRecord(BaseModel):
    """Immutable citizen report linked to an incident."""

    id: int
    incident_id: int
    idempotency_key: str
    user_id: str | None = None
    source_channel: str
    original_message: str
    extracted: ExtractedIncident | None = None
    location_text: str | None = None
    normalized_location_key: str | None = None
    language: str | None = None
    confidence: float | None = None
    processing_status: ProcessingStatus
    llm_provider_used: str | None = None
    fallback_reason: str | None = None
    prompt_version: str | None = None
    model_name: str | None = None
    is_simulated: bool = False
    created_at: str


class AuditEntry(BaseModel):
    """Immutable audit trail entry for pipeline stages and operator decisions."""

    id: int
    incident_id: int
    actor_type: str
    actor_id: str
    action: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class IncidentRecord(BaseModel):
    """Persistent disaster incident record presented to operators."""

    id: int
    ticket_reference: str
    incident_type: str | None = None
    language: str | None = None
    original_message: str
    extracted: ExtractedIncident | None = None
    location_text: str | None = None
    location_evidence: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    location_status: LocationStatus = LocationStatus.UNKNOWN
    normalized_location_key: str | None = None
    people_affected: int | None = None
    injuries: int | None = None
    resources_required: list[str] = Field(default_factory=list)
    priority_category: PriorityCategory = PriorityCategory.MEDIUM
    priority_score: float = 0.0
    priority_reason: str | None = None
    confidence: float | None = None
    verification_status: VerificationStatus = VerificationStatus.PENDING
    processing_status: ProcessingStatus = ProcessingStatus.RECEIVED
    flags: list[str] = Field(default_factory=list)
    prompt_version: str | None = None
    model_name: str | None = None
    llm_provider_used: str | None = None
    fallback_reason: str | None = None
    ruleset_version: str | None = None
    report_count: int = 1
    is_simulated: bool = False
    slack_notified_at: str | None = None
    created_at: str
    updated_at: str
    source_reports: list[SourceReportRecord] = Field(default_factory=list)
    audit_logs: list[AuditEntry] = Field(default_factory=list)


class LoginRequest(BaseModel):
    """Credentials payload for creating an 8-hour server-side session."""

    role: Literal["user", "admin", "auto"] = "auto"
    identifier: str = Field(min_length=1, max_length=128)
    display_name: str | None = Field(default=None, max_length=128)
    phone_number: str | None = Field(default=None, max_length=32)
    passcode: str = Field(default="", max_length=128)


class SignupRequest(BaseModel):
    """Citizen account registration payload."""

    identifier: str = Field(min_length=1, max_length=128)
    display_name: str | None = Field(default=None, max_length=128)
    phone_number: str | None = Field(default=None, max_length=32)
    passcode: str = Field(min_length=4, max_length=128)


class SessionInfo(BaseModel):
    """Server-side session metadata returned after validating session-id."""

    session_id: str
    role: Literal["user", "admin"]
    subject_id: str
    display_name: str | None = None
    phone_number: str | None = None
    created_at: str
    expires_at: str


class ConfirmIncidentRequest(BaseModel):
    """Operator confirmation payload."""

    note: str | None = Field(default=None, max_length=1000)
    verify_location: bool = False


class EditIncidentRequest(BaseModel):
    """Operator edit payload. Immutable fields (original_message, verification_status) are forbidden."""

    model_config = ConfigDict(extra="forbid")

    incident_type: str | None = Field(default=None, max_length=64)
    location_text: str | None = Field(default=None, max_length=256)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    location_status: LocationStatus | None = None
    people_affected: int | None = Field(default=None, ge=0)
    injuries: int | None = Field(default=None, ge=0)
    resources_required: list[str] | None = None
    priority_category: PriorityCategory | None = None
    priority_reason: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=1000)


class RejectIncidentRequest(BaseModel):
    """Operator rejection payload (retains incident & original report)."""

    reason: str = Field(min_length=3, max_length=1000)


class MergeIncidentRequest(BaseModel):
    """Operator-approved duplicate merge payload."""

    target_incident_id: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=1000)
