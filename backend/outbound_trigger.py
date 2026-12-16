"""
Outbound Call Trigger Script for Disaster Response Agent.

Usage:
    uv run python outbound_trigger.py +91XXXXXXXXXX
"""

import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

_backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(_backend_dir / "src"))

for _env_file in (_backend_dir / ".env", _backend_dir / ".env.local"):
    if _env_file.exists():
        load_dotenv(_env_file, override=True)

from services.telephony import initiate_outbound_welfare_call  # noqa: E402


async def make_outbound_call(phone_number: str) -> None:
    """Initiate an outbound SIP call via the shared telephony service."""
    try:
        result = await initiate_outbound_welfare_call(
            phone_number, requested_by="cli", enforce_cooldown=False
        )
    except Exception as exc:
        print(f"\n✗ Error: {exc}")
        sys.exit(1)

    print("✓ Call initiated!")
    print(f"  Callee: {result['masked_phone']}")
    print(f"  Room:   {result['room_name']}")
    print(f"  SIP ID: {result['sip_participant_id']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: uv run python outbound_trigger.py +91XXXXXXXXXX")
        sys.exit(1)

    asyncio.run(make_outbound_call(sys.argv[1]))
