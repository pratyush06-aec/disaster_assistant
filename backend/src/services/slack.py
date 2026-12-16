"""Reliable, idempotent Slack notification helper (sole operator notification channel)."""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable

import aiohttp

import db
from models.incident import IncidentRecord, VerificationStatus

logger = logging.getLogger("services.slack")

SlackPoster = Callable[[str, dict], Awaitable[int]]


def _is_configured_webhook(url: str | None) -> bool:
    if not url:
        return False
    cleaned = url.strip()
    return (
        cleaned.startswith("https://hooks.slack.com/")
        and "your/webhook/url" not in cleaned
    )


async def _default_post(url: str, payload: dict) -> int:
    timeout = aiohttp.ClientTimeout(total=5)
    async with (
        aiohttp.ClientSession(timeout=timeout) as session,
        session.post(url, json=payload) as resp,
    ):
        return resp.status


async def notify_slack_safe(
    incident: IncidentRecord,
    *,
    is_duplicate_location_update: bool = False,
    is_confirmed_update: bool = False,
    poster: SlackPoster | None = None,
    max_retries: int = 2,
    retry_delay_seconds: float = 0.25,
) -> bool:
    """Send new-ticket alert or repeated-location notice with bounded retry and idempotency.

    Gracefully no-ops when SLACK_WEBHOOK_URL is unset or a placeholder.
    """
    webhook_url = os.environ.get("SLACK_WEBHOOK_URL")
    if incident.is_simulated:
        logger.info(
            "Simulated incident; skipping live Slack webhook for %s",
            incident.ticket_reference,
        )
        return False

    if not _is_configured_webhook(webhook_url):
        logger.info(
            "SLACK_WEBHOOK_URL not configured; skipping Slack notice for %s",
            incident.ticket_reference,
        )
        return False

    if incident.verification_status != VerificationStatus.CONFIRMED:
        logger.info(
            "Incident %s not CONFIRMED (%s); skipping Slack alert",
            incident.ticket_reference,
            incident.verification_status.value,
        )
        return False

    if (
        not is_duplicate_location_update
        and not is_confirmed_update
        and incident.slack_notified_at
    ):
        return False

    loc_label = incident.location_text or "Location unknown (needs verification)"
    affected_label = (
        str(incident.people_affected)
        if incident.people_affected is not None
        else "Unknown"
    )

    if is_confirmed_update:
        coords_label = (
            f" | *Coords:* {incident.latitude:.4f}, {incident.longitude:.4f}"
            if incident.latitude is not None and incident.longitude is not None
            else ""
        )
        text = (
            f"✅ *Confirmed Emergency Incident ({incident.ticket_reference})*\n"
            f"*Location:* {loc_label} ({incident.location_status.value}){coords_label}\n"
            f"*Incident Type:* {incident.incident_type or 'unclassified'}\n"
            f"*People Affected:* {affected_label} | *Priority:* {incident.priority_category.value}\n"
            f"*Verification:* {incident.verification_status.value}"
        )
    elif is_duplicate_location_update:
        text = (
            f"📍 *One more case from previously reported location* (`{loc_label}`)\n"
            f"*Linked Ticket:* {incident.ticket_reference}\n"
            f"*Updated People Affected:* {affected_label} ({incident.report_count} linked reports)\n"
            f"*Incident Type:* {incident.incident_type or 'unclassified'} | "
            f"*Priority:* {incident.priority_category.value}"
        )
    else:
        text = (
            f"🚨 *New Emergency Incident ({incident.ticket_reference})*\n"
            f"*Location:* {loc_label} ({incident.location_status.value})\n"
            f"*Incident Type:* {incident.incident_type or 'unclassified'}\n"
            f"*People Affected:* {affected_label} | *Priority:* {incident.priority_category.value}\n"
            f"*Verification:* {incident.verification_status.value}"
        )

    send_fn = poster or _default_post
    for attempt in range(max_retries + 1):
        try:
            status = await send_fn(webhook_url, {"text": text})  # type: ignore[arg-type]
            if status in (200, 201, 204):
                if not is_duplicate_location_update and not is_confirmed_update:
                    db.mark_slack_notified(incident.id)
                db.append_audit_log(
                    incident.id,
                    "system",
                    "slack",
                    "SLACK_NOTIFIED",
                    {
                        "is_duplicate_location_update": is_duplicate_location_update,
                        "is_confirmed_update": is_confirmed_update,
                    },
                )
                return True
            logger.warning(
                "Slack webhook HTTP %s for %s (attempt %d/%d)",
                status,
                incident.ticket_reference,
                attempt + 1,
                max_retries + 1,
            )
            if status < 500 and status != 429:
                break
        except Exception as exc:
            logger.warning(
                "Slack notification error for %s (attempt %d/%d): %s",
                incident.ticket_reference,
                attempt + 1,
                max_retries + 1,
                type(exc).__name__,
            )
        if attempt < max_retries:
            await asyncio.sleep(retry_delay_seconds * (2**attempt))

    return False
