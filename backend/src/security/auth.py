"""FastAPI dependencies enforcing server-side 8-hour session & role authorization."""

from fastapi import Header, HTTPException, Request

from models.incident import SessionInfo
from security import sessions


def _extract_session_id(request: Request, x_session_id: str | None) -> str | None:
    return x_session_id or request.cookies.get("session-id")


def require_authenticated_session(
    request: Request,
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> SessionInfo:
    """Require any valid, unrevoked, non-expired server-side session."""
    sid = _extract_session_id(request, x_session_id)
    session = sessions.validate_session(sid)
    if not session:
        raise HTTPException(
            status_code=401, detail="Authentication required or session expired"
        )
    return session


def require_admin_session(
    request: Request,
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> SessionInfo:
    """Enforce operator/admin authorization on state-changing control-room APIs."""
    session = require_authenticated_session(request, x_session_id)
    if session.role != "admin":
        raise HTTPException(
            status_code=403, detail="Admin operator privileges required"
        )
    return session
