import logging
import os
import sys
import traceback
import json
import random
import string
import aiohttp
from pathlib import Path

# Force utf-8 encoding for standard output to prevent LiveKit CLI rich console crashes on Windows
if sys.stdout and sys.stdout.encoding.lower() != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')
if sys.stderr and sys.stderr.encoding.lower() != 'utf-8':
    sys.stderr.reconfigure(encoding='utf-8')

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    RunContext,
    cli,
    function_tool,
    llm as lk_llm,
    room_io,
    tokenize,
)
import sys
from livekit.plugins import deepgram, google, groq, murf, noise_cancellation, silero

import db
import stats_server
import weather_api
from models.incident import ReportIngestRequest
from pipeline.orchestrator import IncidentPipeline
from prompts.voice_agent_v1 import (
    OUTBOUND_PROMPT_ADDENDUM,
    SHELTER_SPECIALIST_PROMPT,
    SYSTEM_PROMPT,
)
from security.pii import mask_phone
db.init_db()

# ── DEBUG: Configure logging ────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("agent")
# logger.setLevel(logging.DEBUG)

# ── DEBUG: Env file loading ─────────────────────────────────────────────────
_backend_dir = Path(__file__).resolve().parent.parent
for _env_file in (_backend_dir / ".env", _backend_dir / ".env.local"):
    if _env_file.exists():
        load_dotenv(_env_file, override=True)

# ── DEBUG: Verify critical env vars ─────────────────────────────────────────
# _required_env_vars = [
#     "LIVEKIT_URL",
#     "LIVEKIT_API_KEY",
#     "LIVEKIT_API_SECRET",
#     "MURF_API_KEY",
#     "DEEPGRAM_API_KEY",
#     "GOOGLE_API_KEY",
# ]
# for var in _required_env_vars:
#     val = os.environ.get(var)
#     if val:
#         masked = val[:6] + "..." if len(val) > 6 else val
#         logger.debug("[ENV] %s = %s", var, masked)
#     else:
#         logger.error("[ENV] %s is NOT SET — this will cause failures!", var)

# logger.debug("[ENV] Python version: %s", sys.version)
# logger.debug("[ENV] Working directory: %s", os.getcwd())

# Prompts live modularly in prompts/voice_agent_v1.py (VOICE_PROMPT_VERSION).


def build_voice_llm() -> lk_llm.LLM:
    """Configure Gemini as primary voice LLM with automatic Groq fallback."""
    gemini_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
    groq_model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    attempt_timeout = float(os.environ.get("GEMINI_TIMEOUT_SECONDS", "8.0"))
    primary = google.LLM(model=gemini_model, temperature=0.5)

    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    if groq_key and not groq_key.startswith("your_"):
        secondary = groq.LLM(model=groq_model, temperature=0.5)
        return lk_llm.FallbackAdapter(
            [primary, secondary],
            attempt_timeout=attempt_timeout,
            max_retry_per_llm=1,
        )
    return primary


class ShelterSpecialist(Agent):
    """Shelter Information Specialist — handles shelter-related queries after handoff from the main agent."""

    def __init__(
        self,
        caller_context: str = "",
        phone_number: str | None = None,
        call_id: int | None = None,
    ) -> None:
        self._phone_number = phone_number
        self._call_id = call_id
        prompt = SHELTER_SPECIALIST_PROMPT
        if caller_context:
            prompt += f"\n\n[CALLER CONTEXT FROM MAIN AGENT]\n{caller_context}"
        super().__init__(instructions=prompt)

    @function_tool
    async def transfer_back_to_main(self, context: RunContext) -> None:
        """Use this tool to transfer the caller back to the main dispatch agent Pooja when they ask about something outside your shelter expertise."""
        main_agent = Assistant(phone_number=self._phone_number, call_id=self._call_id)
        await context.session.update_agent(main_agent)


class Assistant(Agent):
    def __init__(
        self,
        phone_number: str | None = None,
        is_outbound: bool = False,
        call_id: int | None = None,
        user_id: str | None = None,
    ) -> None:
        self._call_id = call_id
        self._phone_number = phone_number
        self._user_id = user_id
        # Append phone number to prompt context if available
        prompt = SYSTEM_PROMPT
        if is_outbound:
            prompt += OUTBOUND_PROMPT_ADDENDUM
        if phone_number:
            prompt += f"\n\n[SYSTEM] The caller's phone number is {phone_number}. Use lookup_caller right away to see if they are a returning caller."
        else:
            prompt += "\n\n[SYSTEM] No phone number was provided automatically. Greet the caller warmly, then ask for their phone number to look them up."

        super().__init__(instructions=prompt)

    @function_tool
    async def lookup_caller(self, context: RunContext, phone_number: str) -> str:
        """Use this tool to look up a caller's previous details and facts using their phone number.
        
        Args:
            phone_number: The phone number of the caller.
        """
        data = db.get_caller(phone_number)
        if data:
            return f"Found caller: {data}"
        return "No previous records found for this phone number."

    @function_tool
    async def save_caller_info(self, context: RunContext, phone_number: str, name: str, language_preference: str, facts: str) -> str:
        """Use this tool to save or update details about a caller.
        
        Args:
            phone_number: The phone number of the caller.
            name: The name of the caller.
            language_preference: The caller's preferred language.
            facts: A JSON string containing facts like location, household size, medical needs.
        """
        db.upsert_caller(phone_number, name, language_preference, facts)
        return "Caller info saved successfully."

    @function_tool
    async def create_escalation(self, context: RunContext, phone_number: str, who_needs_help: str, what_happened: str, agent_checked: str, urgency: str, language_followup: str) -> str:
        """Use this tool to escalate a critical situation to a human operator.
        
        Args:
            phone_number: The phone number of the caller.
            who_needs_help: Description of who needs help.
            what_happened: Description of the incident or situation.
            agent_checked: What the agent has already checked or verified.
            urgency: The urgency level (e.g., Low, Medium, High, Critical).
            language_followup: The caller's language and preferred follow-up method.
        """
        reference_id = "ESC-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
        db.create_escalation_record(
            reference_id, phone_number, who_needs_help, what_happened, agent_checked, urgency, language_followup
        )
        pipeline_result = await IncidentPipeline().process_report(
            ReportIngestRequest(
                original_message=(
                    f"Who needs help: {who_needs_help} | What happened: {what_happened} | "
                    f"Agent checked: {agent_checked} | Urgency: {urgency} | Follow-up: {language_followup}"
                ),
                ticket_reference=reference_id,
                idempotency_key=f"voice-esc-{reference_id}",
                source_channel="voice",
                user_id=self._user_id or phone_number or self._phone_number or None,
                phone_number=phone_number or self._phone_number or None,
            )
        )
        logger.info(
            "Voice escalation %s processed outcome=%s caller=%s",
            pipeline_result.incident.ticket_reference,
            pipeline_result.dedupe_outcome,
            mask_phone(phone_number),
        )
        if pipeline_result.dedupe_outcome == "SAME_USER_DUPLICATE_BLOCKED":
            return (
                f"You already have an active escalation ticket with Reference ID "
                f"{pipeline_result.incident.ticket_reference} for this location."
            )
        return (
            f"Escalation ticket created successfully. The Reference ID is "
            f"{pipeline_result.incident.ticket_reference}."
        )

    @function_tool
    async def get_district_alert(self, context: RunContext, district_name: str) -> str:
        """Use this tool whenever a caller asks about flood warnings, weather alerts, forecasts, or safety status.
        
        Args:
            district_name: The SPECIFIC name of the district (e.g. "Kolkata", "Bardhaman"). Never use generic terms like "this location".
        """
        return await weather_api.fetch_district_alert(district_name)

    @function_tool
    async def record_call_outcome(self, context: RunContext, successful: bool, reason: str) -> str:
        """Use this tool to record whether the call was successful.

        Args:
            successful: True if the call met the success criteria, False otherwise.
            reason: A brief description of why the call was successful or not.
        """
        if self._call_id is not None:
            db.update_call_log(self._call_id, successful, reason)
            return "Call outcome recorded."
        return "No call ID available to record outcome."

    @function_tool
    async def transfer_to_shelter_specialist(
        self, context: RunContext, caller_context_summary: str
    ) -> None:
        """Use this tool to transfer the call to the Shelter Information Specialist.
        Call this when the user asks about emergency shelters, relief camps, safe zones, or evacuation points.

        Args:
            caller_context_summary: A brief summary of everything you know about the caller — their name, phone number, location, household size, medical needs, and what they are asking about.
        """
        specialist = ShelterSpecialist(
            caller_context=caller_context_summary,
            phone_number=self._phone_number,
            call_id=self._call_id,
        )
        await context.session.update_agent(specialist)


server = AgentServer(
    num_idle_processes=int(os.environ.get("LIVEKIT_NUM_IDLE_PROCESSES", "0"))
)
# logger.debug("[SERVER] AgentServer created")


def prewarm(proc: JobProcess):
    # logger.debug("[PREWARM] Starting prewarm — loading Silero VAD model...")
    try:
        proc.userdata["vad"] = silero.VAD.load()
        # logger.debug("[PREWARM] Silero VAD model loaded successfully")
    except Exception as e:
        # logger.error("[PREWARM] Failed to load Silero VAD model: %s", e)
        # logger.error("[PREWARM] Traceback:\n%s", traceback.format_exc())
        raise


server.setup_fnc = prewarm
# logger.debug("[SERVER] Prewarm function registered")


@server.rtc_session(agent_name="my-agent")
async def my_agent(ctx: JobContext):
    # logger.debug("═" * 60)
    # logger.debug("[SESSION] my_agent() called — new session starting")
    # logger.debug("[SESSION] Room name: %s", ctx.room.name)
    # logger.debug("[SESSION] Room SID: %s", ctx.room.sid)

    # Logging setup
    # Add any other context you want in all log entries here
    ctx.log_context_fields = {
        "room": ctx.room.name,
    }

    # ── DEBUG: STT init ─────────────────────────────────────────────────
    # logger.debug("[STT] Initializing Deepgram STT (model=nova-3)...")
    try:
        stt = deepgram.STT(model="nova-3", language="multi")
        # logger.debug("[STT] Deepgram STT created successfully")
    except Exception as e:
        # logger.error("[STT] Failed to create Deepgram STT: %s", e)
        # logger.error("[STT] Traceback:\n%s", traceback.format_exc())
        raise

    try:
        llm = build_voice_llm()
    except Exception as e:
        raise

    # ── DEBUG: TTS init ─────────────────────────────────────────────────
    # logger.debug("[TTS] Initializing Murf TTS (voice=en-US-matthew, style=Conversation)...")
    try:
        tts = murf.TTS(
            voice="Pooja",
            style="Conversational",
            tokenizer=tokenize.basic.SentenceTokenizer(min_sentence_len=2),
            text_pacing=True,
        )
        # logger.debug("[TTS] Murf TTS created successfully")
    except Exception as e:
        # logger.error("[TTS] Failed to create Murf TTS: %s", e)
        # logger.error("[TTS] Traceback:\n%s", traceback.format_exc())
        raise

    # ── DEBUG: Turn detector init ───────────────────────────────────────
    # logger.debug("[TURN] Initializing MultilingualModel turn detector...")
    use_turn_detector = (
        os.environ.get(
            "ENABLE_TURN_DETECTOR",
            "false" if os.environ.get("RENDER") else "true",
        ).lower()
        == "true"
    )
    if use_turn_detector:
        from livekit.plugins.turn_detector.multilingual import MultilingualModel

        turn_detection = MultilingualModel()
    else:
        turn_detection = "vad"

    # ── DEBUG: VAD retrieval ────────────────────────────────────────────
    # logger.debug("[VAD] Retrieving prewarmed VAD from proc.userdata...")
    try:
        vad = ctx.proc.userdata["vad"]
        # logger.debug("[VAD] VAD retrieved successfully: %s", type(vad).__name__)
    except KeyError as e:
        # logger.error("[VAD] VAD not found in proc.userdata! Prewarm may have failed. Key: %s", e)
        raise

    # ── DEBUG: AgentSession creation ────────────────────────────────────
    # logger.debug("[PIPELINE] Creating AgentSession with full voice pipeline...")
    try:
        # Set up a voice AI pipeline using Murf Falcon, Gemini, Deepgram, and the LiveKit turn detector
        session = AgentSession(
            # Speech-to-text (STT) is your agent's ears, turning the user's speech into text that the LLM can understand
            # See all available models at https://docs.livekit.io/agents/models/stt/
            stt=stt,
            # A Large Language Model (LLM) is your agent's brain, processing user input and generating a response
            # See all available models at https://docs.livekit.io/agents/models/llm/
            llm=llm,
            # Text-to-speech (TTS) is your agent's voice, turning the LLM's text into speech that the user can hear
            # See all available models as well as voice selections at https://docs.livekit.io/agents/models/tts/
            tts=tts,
            # VAD and turn detection are used to determine when the user is speaking and when the agent should respond
            # See more at https://docs.livekit.io/agents/build/turns
            turn_detection=turn_detection,
            vad=vad,
            # allow the LLM to generate a response while waiting for the end of turn
            # See more at https://docs.livekit.io/agents/build/audio/#preemptive-generation
            preemptive_generation=True,
        )
        # logger.debug("[PIPELINE] AgentSession created successfully")
    except Exception as e:
        # logger.error("[PIPELINE] Failed to create AgentSession: %s", e)
        # logger.error("[PIPELINE] Traceback:\n%s", traceback.format_exc())
        raise

    # To use a realtime model instead of a voice pipeline, use the following session setup instead.
    # (Note: This is for the OpenAI Realtime API. For other providers, see https://docs.livekit.io/agents/models/realtime/))
    # 1. Install livekit-agents[openai]
    # 2. Set OPENAI_API_KEY in .env.local
    # 3. Add `from livekit.plugins import openai` to the top of this file
    # 4. Use the following session setup instead of the version above
    # session = AgentSession(
    #     llm=openai.realtime.RealtimeModel(voice="marin")
    # )

    # # Add a virtual avatar to the session, if desired
    # # For other providers, see https://docs.livekit.io/agents/models/avatar/
    # avatar = hedra.AvatarSession(
    #   avatar_id="...",  # See https://docs.livekit.io/agents/models/avatar/plugins/hedra
    # )
    # # Start the avatar and wait for it to join
    # await avatar.start(session, room=ctx.room)

    # ── DEBUG: Session start ────────────────────────────────────────────
    # logger.debug("[START] Starting session — connecting agent to room with noise cancellation...")
    try:
        # Extract phone number & authenticated web user_id from participant when available
        remote_participant = next(iter(ctx.room.remote_participants.values()), None)
        phone_number = remote_participant.identity if remote_participant else None
        participant_user_id: str | None = None
        if remote_participant and getattr(remote_participant, "metadata", None):
            try:
                meta = json.loads(remote_participant.metadata)
                if isinstance(meta, dict):
                    participant_user_id = meta.get("user_id") or None
                    if meta.get("phone_number"):
                        phone_number = str(meta["phone_number"])
            except Exception:
                pass

        # Detect if this is an outbound call (room name starts with "outbound-")
        is_outbound = ctx.room.name.startswith("outbound-")

        # Create a call log entry (defaults to failed until the agent marks it successful)
        call_id = db.create_call_log()

        # Start the session, which initializes the voice pipeline and warms up the models
        await session.start(
            agent=Assistant(
                phone_number=phone_number,
                is_outbound=is_outbound,
                call_id=call_id,
                user_id=participant_user_id,
            ),
            room=ctx.room,
            room_options=room_io.RoomOptions(
                audio_input=room_io.AudioInputOptions(
                    noise_cancellation=lambda params: (
                        noise_cancellation.BVCTelephony()
                        if params.participant.kind
                        == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
                        else noise_cancellation.BVC()
                    ),
                ),
            ),
        )
        # logger.debug("[START] session.start() completed successfully")
    except Exception as e:
        # logger.error("[START] session.start() FAILED: %s", e)
        # logger.error("[START] Traceback:\n%s", traceback.format_exc())
        raise

    # ── DEBUG: Room connect ─────────────────────────────────────────────
    # logger.debug("[CONNECT] Calling ctx.connect() — joining room...")
    try:
        # Join the room and connect to the user
        await ctx.connect()
        # Immediately greet the user as requested in Step 4
        # Adding a brief delay ensures the frontend audio tracks are fully mounted before speaking
        import asyncio
        await asyncio.sleep(1.5)
        if is_outbound:
            await session.say(
                "Hello, this is Pooja, an AI assistant from the Regional Emergency Management Authority. "
                "I am calling to perform a routine welfare check because your household is flagged in a vulnerable district. "
                "If you do not wish to speak, just say Stop and I will end this call immediately. "
                "Are you and your family safe right now?",
                allow_interruptions=True,
            )
        else:
            await session.say(
                "Hello, emergency disaster response hotline. This is Pooja. "
                "Are you safe right now, and may I have your name and phone number?",
                allow_interruptions=True,
            )
        # logger.debug("[CONNECT] ctx.connect() completed — agent is now in the room")
    except Exception as e:
        # logger.error("[CONNECT] ctx.connect() FAILED: %s", e)
        # logger.error("[CONNECT] Traceback:\n%s", traceback.format_exc())
        raise

    # logger.debug("═" * 60)
    # logger.debug("[SESSION] Agent fully started and connected to room: %s", ctx.room.name)


if __name__ == "__main__":
    # Start the Control Room HTTP server only in the main process (not in worker/inference subprocesses)
    if len(sys.argv) < 2 or sys.argv[1] != "download-files":
        stats_server.start_stats_server()
    cli.run_app(server)
