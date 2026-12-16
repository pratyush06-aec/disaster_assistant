"""Shared outbound Twilio SIP call orchestration via LiveKit Server API."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
import time
from collections.abc import Callable
from typing import Any

from livekit import api as lk_api

from security.pii import mask_phone

logger = logging.getLogger("services.telephony")

_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_COOLDOWN_SECONDS = 30.0
_LAST_CALL_BY_SUBJECT: dict[str, float] = {}


def normalize_e164_phone(raw_phone: str) -> str:
    """Normalize a phone string and strictly validate E.164 format."""
    cleaned = re.sub(r"[\s\-()]+", "", (raw_phone or "").strip())
    if not cleaned:
        raise ValueError("Phone number is required")
    if not cleaned.startswith("+"):
        if re.fullmatch(r"\d{10}", cleaned):
            cleaned = f"+91{cleaned}"
        else:
            raise ValueError(
                "Provide E.164 format (+<country><number>, e.g. +919876543210)"
            )
    if not _E164_RE.fullmatch(cleaned):
        raise ValueError(
            "Invalid E.164 phone number; expected + and 8-15 digits"
        )
    return cleaned


def _check_and_mark_cooldown(subject_key: str) -> None:
    now = time.monotonic()
    last = _LAST_CALL_BY_SUBJECT.get(subject_key)
    if last is not None and (now - last) < _COOLDOWN_SECONDS:
        remaining = int(_COOLDOWN_SECONDS - (now - last)) + 1
        raise PermissionError(
            f"Please wait {remaining}s before initiating another outbound call"
        )
    _LAST_CALL_BY_SUBJECT[subject_key] = now


def is_sip_outbound_configured() -> bool:
    trunk = os.environ.get("SIP_OUTBOUND_TRUNK_ID", "").strip()
    return (
        bool(trunk)
        and trunk != "ST_xxxxxxxxxxxx"
        and all(
            bool(os.environ.get(k, "").strip())
            and not os.environ.get(k, "").strip().startswith("your_")
            for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
        )
    )


async def initiate_outbound_welfare_call(
    phone_number: str,
    *,
    requested_by: str = "cli",
    enforce_cooldown: bool = True,
    dispatch_wait_seconds: float = 2.0,
    livekit_factory: Callable[[str, str, str], Any] | None = None,
) -> dict[str, str]:
    """Dispatch Pooja (`my-agent`) and dial `phone_number` over LiveKit SIP trunk."""
    e164 = normalize_e164_phone(phone_number)

    livekit_url = os.environ.get("LIVEKIT_URL", "").strip()
    api_key = os.environ.get("LIVEKIT_API_KEY", "").strip()
    api_secret = os.environ.get("LIVEKIT_API_SECRET", "").strip()
    sip_trunk_id = os.environ.get("SIP_OUTBOUND_TRUNK_ID", "").strip()

    if (
        not livekit_url
        or not api_key
        or not api_secret
        or not sip_trunk_id
        or sip_trunk_id == "ST_xxxxxxxxxxxx"
    ):
        raise RuntimeError(
            "Outbound telephony not configured; set LIVEKIT_* and SIP_OUTBOUND_TRUNK_ID"
        )

    if enforce_cooldown:
        _check_and_mark_cooldown(f"{requested_by}:{e164}")

    agent_name = os.environ.get("AGENT_NAME", "my-agent").strip() or "my-agent"
    room_name = f"outbound-welfare-check-{e164.lstrip('+')}-{secrets.token_hex(3)}"

    factory = livekit_factory or (
        lambda u, k, s: lk_api.LiveKitAPI(url=u, api_key=k, api_secret=s)
    )
    client = factory(livekit_url, api_key, api_secret)

    try:
        await client.agent_dispatch.create_dispatch(
            lk_api.CreateAgentDispatchRequest(
                agent_name=agent_name,
                room=room_name,
            )
        )
        if dispatch_wait_seconds > 0:
            await asyncio.sleep(dispatch_wait_seconds)

        participant = await client.sip.create_sip_participant(
            lk_api.CreateSIPParticipantRequest(
                sip_trunk_id=sip_trunk_id,
                sip_call_to=e164,
                room_name=room_name,
                participant_identity=e164,
                participant_name="Citizen Phone Callee",
            )
        )
        logger.info(
            "Outbound call initiated requested_by=%s callee=%s room=%s",
            requested_by,
            mask_phone(e164),
            room_name,
        )
        return {
            "status": "dialing",
            "room_name": room_name,
            "masked_phone": mask_phone(e164),
            "sip_participant_id": str(getattr(participant, "participant_id", "")),
        }
    finally:
        await client.aclose()
