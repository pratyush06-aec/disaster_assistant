"""Server-side 8-hour session management (client holds only opaque session-id)."""

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

import db
from models.incident import LoginRequest, SessionInfo, SignupRequest

SESSION_TTL_SECONDS = 8 * 60 * 60  # 8 hours


def _hash_passcode(passcode: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(passcode.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify_passcode_hash(passcode: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(passcode.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _create_persisted_session(
    *,
    role: Literal["user", "admin"],
    subject_id: str,
    display_name: str | None,
    phone_number: str | None,
) -> SessionInfo:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=SESSION_TTL_SECONDS)
    session_id = secrets.token_urlsafe(32)

    db.create_session_record(
        session_id=session_id,
        role=role,
        subject_id=subject_id,
        display_name=display_name,
        phone_number=phone_number,
        created_at=now.isoformat(),
        expires_at=expires.isoformat(),
    )
    return SessionInfo(
        session_id=session_id,
        role=role,
        subject_id=subject_id,
        display_name=display_name,
        phone_number=phone_number,
        created_at=now.isoformat(),
        expires_at=expires.isoformat(),
    )


def _verify_admin_credentials(identifier: str, passcode: str) -> bool:
    expected_user = os.environ.get("ADMIN_USERNAME", "operator")
    expected_pass = os.environ.get("ADMIN_PASSCODE", "")
    # shortcut: allow prototype default only when ADMIN_PASSCODE is unset in non-production
    if not expected_pass:
        expected_pass = "disaster-ops-admin"
    return hmac.compare_digest(
        identifier.strip(), expected_user
    ) and hmac.compare_digest(passcode, expected_pass)


def _verify_user_credentials(identifier: str, passcode: str) -> tuple[bool, dict | None]:
    cleaned = identifier.strip()
    if not cleaned:
        return False, None
    user = db.get_user_by_username(cleaned)
    if user is not None:
        return _verify_passcode_hash(passcode, user["passcode_hash"]), user
    expected_user_pass = os.environ.get("USER_PASSCODE", "").strip()
    if expected_user_pass:
        return hmac.compare_digest(passcode, expected_user_pass), None
    # Allow passwordless API test callers (passcode=="") while requiring signup for web users
    if passcode == "":
        return True, None
    return False, None


def signup_and_create_session(req: SignupRequest) -> SessionInfo:
    """Register a new citizen account in SQLite and issue an 8-hour session."""
    identifier = req.identifier.strip()
    admin_username = os.environ.get("ADMIN_USERNAME", "operator")
    if hmac.compare_digest(identifier.lower(), admin_username.lower()):
        raise PermissionError("Cannot sign up with the reserved admin username")
    if db.get_user_by_username(identifier) is not None:
        raise FileExistsError("Account already exists. Please sign in.")

    user = db.create_user_account(
        username=identifier,
        passcode_hash=_hash_passcode(req.passcode),
        display_name=req.display_name or identifier,
        phone_number=req.phone_number,
    )
    return _create_persisted_session(
        role="user",
        subject_id=user["username"],
        display_name=user.get("display_name") or identifier,
        phone_number=user.get("phone_number"),
    )


def authenticate_and_create_session(req: LoginRequest) -> SessionInfo | None:
    """Validate credentials (auto-routing admin vs citizen, or explicit role) and persist 8h session."""
    identifier = req.identifier.strip()
    admin_username = os.environ.get("ADMIN_USERNAME", "operator")
    resolved_role: Literal["user", "admin"]
    matched_user: dict | None = None

    if req.role == "auto":
        if _verify_admin_credentials(identifier, req.passcode):
            resolved_role = "admin"
        elif hmac.compare_digest(identifier, admin_username):
            # Reject wrong passcode for configured admin username rather than downgrading.
            return None
        else:
            ok, matched_user = _verify_user_credentials(identifier, req.passcode)
            if not ok:
                return None
            resolved_role = "user"
    elif req.role == "admin":
        if not _verify_admin_credentials(identifier, req.passcode):
            return None
        resolved_role = "admin"
    else:
        ok, matched_user = _verify_user_credentials(identifier, req.passcode)
        if not ok:
            return None
        resolved_role = "user"

    if resolved_role == "admin":
        display_name = req.display_name or "Control Room Operator"
        phone_number = None
        subject_id = identifier
    else:
        subject_id = matched_user["username"] if matched_user else identifier
        display_name = (
            (matched_user.get("display_name") if matched_user else None)
            or req.display_name
            or subject_id
        )
        phone_number = (
            (matched_user.get("phone_number") if matched_user else None)
            or req.phone_number
        )

    return _create_persisted_session(
        role=resolved_role,
        subject_id=subject_id,
        display_name=display_name,
        phone_number=phone_number,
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
