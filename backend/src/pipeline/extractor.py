"""Stage 1: Multilingual structured extraction (Gemini primary, Groq fallback)."""

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from typing import Literal

from google import genai
from google.genai import types as genai_types
from groq import AsyncGroq
from pydantic import BaseModel, ValidationError

from models.incident import ExtractedIncident
from prompts.extractor_v1 import (
    EXTRACTOR_PROMPT_SPEC,
    PROMPT_VERSION,
    build_user_prompt,
)
from security.pii import mask_text_pii

logger = logging.getLogger("pipeline.extractor")

LLMCaller = Callable[[str, str, float], Awaitable[str]]


class ExtractionResult(BaseModel):
    """Typed output returned by ExtractorStage with full provider traceability."""

    success: bool
    extracted: ExtractedIncident | None = None
    prompt_version: str = PROMPT_VERSION
    model_name: str | None = None
    llm_provider_used: Literal["gemini", "groq_fallback", "none"] = "none"
    fallback_reason: str | None = None
    latency_ms: float = 0.0
    error: str | None = None


def _is_rate_limit_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    return any(
        marker in text
        for marker in ("429", "rate limit", "ratelimit", "resourceexhausted", "quota")
    )


def _classify_error(exc: Exception) -> str:
    if isinstance(exc, asyncio.TimeoutError | TimeoutError):
        return "timeout"
    if _is_rate_limit_error(exc):
        return "rate_limit"
    text = f"{type(exc).__name__}: {exc}".lower()
    if any(m in text for m in ("503", "unavailable", "high demand", "overloaded")):
        return "capacity_unavailable"
    if isinstance(exc, json.JSONDecodeError):
        return "invalid_json"
    if isinstance(exc, ValidationError):
        return "schema_validation_error"
    return "api_error"


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    match = re.match(
        r"^```(?:json)?\s*\n?(.*?)\n?```$", text, flags=re.DOTALL | re.IGNORECASE
    )
    return match.group(1).strip() if match else text


def _normalize_extracted(model: ExtractedIncident) -> ExtractedIncident:
    """Ensure blank strings never masquerade as known values."""
    updates: dict[str, object] = {}
    for field in (
        "language",
        "incident_type",
        "location",
        "location_evidence",
        "urgency",
        "reasoning",
    ):
        val = getattr(model, field)
        if isinstance(val, str) and not val.strip():
            updates[field] = None
    if model.location is None and model.location_evidence is not None:
        updates["location_evidence"] = None
    return model.model_copy(update=updates) if updates else model


async def _default_gemini_call(
    system_instruction: str, user_prompt: str, timeout_s: float
) -> str:
    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key or api_key.startswith("your_"):
        raise RuntimeError("GOOGLE_API_KEY is not configured")

    model_name = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
    client = genai.Client(api_key=api_key)
    config = genai_types.GenerateContentConfig(
        system_instruction=system_instruction,
        temperature=0.0,
        response_mime_type="application/json",
        response_json_schema=EXTRACTOR_PROMPT_SPEC.output_schema,
    )
    response = await asyncio.wait_for(
        client.aio.models.generate_content(
            model=model_name,
            contents=user_prompt,
            config=config,
        ),
        timeout=timeout_s,
    )
    if not response.text:
        raise ValueError("Gemini returned empty response text")
    return response.text


async def _default_groq_call(
    system_instruction: str, user_prompt: str, timeout_s: float
) -> str:
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key or api_key.startswith("your_"):
        raise RuntimeError("GROQ_API_KEY is not configured")

    model_name = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    client = AsyncGroq(api_key=api_key, timeout=timeout_s)
    completion = await asyncio.wait_for(
        client.chat.completions.create(
            model=model_name,
            temperature=0.0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        ),
        timeout=timeout_s,
    )
    content = completion.choices[0].message.content if completion.choices else None
    if not content:
        raise ValueError("Groq returned empty message content")
    return content


class ExtractorStage:
    """Structured multilingual incident extractor with Gemini primary and Groq fallback."""

    def __init__(
        self,
        gemini_caller: LLMCaller | None = None,
        groq_caller: LLMCaller | None = None,
        gemini_timeout_seconds: float | None = None,
        groq_timeout_seconds: float | None = None,
    ) -> None:
        self._gemini_caller = gemini_caller or _default_gemini_call
        self._groq_caller = groq_caller or _default_groq_call
        self._gemini_timeout = (
            gemini_timeout_seconds
            if gemini_timeout_seconds is not None
            else float(os.environ.get("GEMINI_TIMEOUT_SECONDS", "8.0"))
        )
        self._groq_timeout = (
            groq_timeout_seconds
            if groq_timeout_seconds is not None
            else float(os.environ.get("GROQ_TIMEOUT_SECONDS", "10.0"))
        )

    def _validate_response(self, raw_text: str) -> ExtractedIncident:
        cleaned = _strip_json_fences(raw_text)
        data = json.loads(cleaned)
        parsed = ExtractedIncident.model_validate(data)
        return _normalize_extracted(parsed)

    async def extract(self, original_message: str) -> ExtractionResult:
        """Extract structured facts from a citizen message without mutating the source text."""
        started = time.perf_counter()
        user_prompt = build_user_prompt(original_message)
        gemini_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
        groq_model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
        masked_preview = mask_text_pii(original_message)[:80]

        fallback_reason: str | None = None
        try:
            raw = await asyncio.wait_for(
                self._gemini_caller(
                    EXTRACTOR_PROMPT_SPEC.system_instruction,
                    user_prompt,
                    self._gemini_timeout,
                ),
                timeout=self._gemini_timeout,
            )
            extracted = self._validate_response(raw)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "Extraction succeeded via gemini prompt=%s latency_ms=%.2f preview=%s",
                PROMPT_VERSION,
                latency_ms,
                masked_preview,
            )
            return ExtractionResult(
                success=True,
                extracted=extracted,
                prompt_version=PROMPT_VERSION,
                model_name=gemini_model,
                llm_provider_used="gemini",
                fallback_reason=None,
                latency_ms=latency_ms,
            )
        except Exception as exc:
            fallback_reason = _classify_error(exc)
            logger.warning(
                "Gemini extraction failed (%s: %s); falling back to Groq. preview=%s",
                fallback_reason,
                type(exc).__name__,
                masked_preview,
            )

        try:
            raw_groq = await asyncio.wait_for(
                self._groq_caller(
                    EXTRACTOR_PROMPT_SPEC.system_instruction,
                    user_prompt,
                    self._groq_timeout,
                ),
                timeout=self._groq_timeout,
            )
            extracted = self._validate_response(raw_groq)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "Extraction succeeded via groq_fallback reason=%s prompt=%s latency_ms=%.2f",
                fallback_reason,
                PROMPT_VERSION,
                latency_ms,
            )
            return ExtractionResult(
                success=True,
                extracted=extracted,
                prompt_version=PROMPT_VERSION,
                model_name=groq_model,
                llm_provider_used="groq_fallback",
                fallback_reason=fallback_reason,
                latency_ms=latency_ms,
            )
        except Exception as groq_exc:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            groq_reason = _classify_error(groq_exc)
            logger.error(
                "Both Gemini (%s) and Groq (%s) extraction failed. preview=%s",
                fallback_reason,
                groq_reason,
                masked_preview,
            )
            return ExtractionResult(
                success=False,
                extracted=None,
                prompt_version=PROMPT_VERSION,
                model_name=None,
                llm_provider_used="none",
                fallback_reason=f"{fallback_reason}->{groq_reason}",
                latency_ms=latency_ms,
                error=f"gemini:{fallback_reason}; groq:{groq_reason}",
            )
