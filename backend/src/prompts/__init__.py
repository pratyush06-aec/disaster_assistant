"""Versioned modular prompts for LLM pipeline stages and voice agent."""

from prompts.auditor_v1 import AUDITOR_SPEC
from prompts.auditor_v1 import PROMPT_VERSION as AUDITOR_PROMPT_VERSION
from prompts.extractor_v1 import EXTRACTOR_PROMPT_SPEC
from prompts.extractor_v1 import PROMPT_VERSION as EXTRACTOR_PROMPT_VERSION
from prompts.voice_agent_v1 import (
    OUTBOUND_PROMPT_ADDENDUM,
    SHELTER_SPECIALIST_PROMPT,
    SYSTEM_PROMPT,
    VOICE_PROMPT_VERSION,
)

__all__ = [
    "AUDITOR_PROMPT_VERSION",
    "AUDITOR_SPEC",
    "EXTRACTOR_PROMPT_SPEC",
    "EXTRACTOR_PROMPT_VERSION",
    "OUTBOUND_PROMPT_ADDENDUM",
    "SHELTER_SPECIALIST_PROMPT",
    "SYSTEM_PROMPT",
    "VOICE_PROMPT_VERSION",
]
