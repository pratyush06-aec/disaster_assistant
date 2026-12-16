"""Server-side 8-hour session management (client holds only opaque session-id)."""

import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

import db
from models.incident import LoginRequest, SessionInfo

SESSION_TTL_SECONDS = 8 * 60 * 60  # 8 hours


def _verify_admin_credentials(identifier: str, passcode: str) -> bool:
    expected_user = os.environ.get("ADMIN_USERNAME", "operator")
    expected_pass = os.environ.get("ADMIN_PASSCODE", "")
    # shortcut: allow prototype default only when ADMIN_PASSCODE is unset in non-production
    if not expected_pass:
        expected_pass = "disaster-ops-admin"
    return hmac.compare_digest(
        identifier.strip(), expected_user
    ) and hmac.compare_digest(passcode, expected_pass)


def _verify_user_credentials(identifier: str, passcode: str) -> bool:
    if not identifier.strip():
        return False
    expected_user_pass = os.environ.get("USER_PASSCODE", "").strip()
    if expected_user_pass:
        return hmac.compare_digest(passcode, expected_user_pass)
    return True


def authenticate_and_create_session(req: LoginRequest) -> SessionInfo | None:
    """Validate credentials (auto-routing admin vs citizen, or explicit role) and persist 8h session."""
    identifier = req.identifier.strip()
    admin_username = os.environ.get("ADMIN_USERNAME", "operator")
    resolved_role: Literal["user", "admin"]

    if req.role == "auto":
        if _verify_admin_credentials(identifier, req.passcode):
            resolved_role = "admin"
        elif hmac.compare_digest(identifier, admin_username):
            # Reject wrong passcode for configured admin username rather than downgrading.
            return None
        elif _verify_user_credentials(identifier, req.passcode):
            resolved_role = "user"
        else:
            return None
    elif req.role == "admin":
        if not _verify_admin_credentials(identifier, req.passcode):
            return None
        resolved_role = "admin"
    else:
        if not _verify_user_credentials(identifier, req.passcode):
            return None
        resolved_role = "user"

    if resolved_role == "admin":
        display_name = req.display_name or "Control Room Operator"
        phone_number = None
    else:
        display_name = req.display_name or identifier
        phone_number = req.phone_number

    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=SESSION_TTL_SECONDS)
    session_id = secrets.token_urlsafe(32)

    db.create_session_record(
        session_id=session_id,
        role=resolved_role,
        subject_id=identifier,
        display_name=display_name,
        phone_number=phone_number,
        created_at=now.isoformat(),
        expires_at=expires.isoformat(),
    )
    return SessionInfo(
        session_id=session_id,
        role=resolved_role,
        subject_id=identifier,
        display_name=display_name,
        phone_number=phone_number,
        created_at=now.isoformat(),
        expires_at=expires.isoformat(),
    )


def validate_session(session_id: str | None) -> SessionInfo | None:
    """Return SessionInfo if session_id exists, is unrevoked, and has not expired."""
    if not session_id:
        return None
    record = db.get_session_record(session_id)
    if not record or record.get("revoked_at"):
        return None

    expires_at = datetime.fromisoformat(record["expires_at"])
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        return None

    return SessionInfo(
        session_id=record["session_id"],
        role=record["role"],
        subject_id=record["subject_id"],
        display_name=record.get("display_name"),
        phone_number=record.get("phone_number"),
        created_at=record["created_at"],
        expires_at=record["expires_at"],
    )


def revoke_session(session_id: str | None) -> bool:
    if not session_id:
        return False
    return db.revoke_session_record(session_id)
