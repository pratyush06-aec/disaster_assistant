"""PII masking helpers for operator-facing logs and diagnostics."""

import re

_PHONE_RE = re.compile(r"(?<!\d)(\+?\d[\d\s-]{6,}\d)(?!\d)")
_EMAIL_RE = re.compile(
    r"\b([A-Za-z0-9._%+-])([A-Za-z0-9._%+-]*)(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b"
)


def mask_phone(phone: str | None) -> str:
    """Mask all but the last 4 digits of a phone number for safe logging."""
    if not phone:
        return "[none]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) <= 4:
        return "****"
    prefix = "+" if phone.strip().startswith("+") else ""
    return f"{prefix}{'*' * (len(digits) - 4)}{digits[-4:]}"


def mask_text_pii(text: str | None) -> str:
    """Redact phone numbers and email addresses in free text for log safety."""
    if not text:
        return ""
    masked = _EMAIL_RE.sub(lambda m: f"{m.group(1)}***{m.group(3)}", text)
    return _PHONE_RE.sub(lambda m: mask_phone(m.group(1)), masked)
