# Disaster Response Intelligence

A real-time, multilingual disaster response and crisis triage platform powered by **LiveKit Agents**, **Murf Falcon TTS**, **Deepgram Nova-3 STT**, **Google Gemini / Groq**, and **Next.js**. Citizens can report emergencies via live voice call or typed text in **English, Hindi, Bengali, Hinglish, or Banglish**, while human operators in the **Admin Control Room** verify locations, confirm tickets, and dispatch confirmed alerts to rescue teams via **Slack**.

---

## End-to-End Workflow Overview

```mermaid
flowchart LR
    U[Citizen Sign-In] --> G{Enable Browser GPS?}
    G -- Yes --> R[Submit Voice or Text Report + GPS]
    G -- No --> R2[Submit Voice or Text Report]
    R & R2 --> P[5-Stage AI Pipeline]
    P --> DB[(SQLite: PENDING / NEEDS_HUMAN_VERIFICATION)]
    DB --> A[Admin Control Room]
    A -->|Verify Coords + Confirm| C[CONFIRMED + HUMAN_VERIFIED]
    C --> S[Slack Rescue-Team Alert]
    C --> T[Citizen Ticket Tracker: Map Route + Confirmed Status]
```

---

## 1. Authentication & Role-Based Gate

![Sign-In Gate with Disaster Earth 3D Globe](docs/images/auth-sign-in.jpg)

- Implemented in `frontend/components/auth/LoginGate.tsx` over an interactive Three.js **Disaster Earth** background (`frontend/public/disaster.html`).
- Supports **English (`en`)**, **Hindi (`hi`)**, and **Bengali (`bn`)** UI localization (`frontend/lib/i18n.ts`).
- **Session Cookie Preference:** Users can choose an **8-hour `HttpOnly` session cookie** or **Tab-Only ephemeral session** (`X-Session-Id` header via `frontend/lib/client-auth.ts`).
- **Role Routing:**
  - Regular citizen accounts (`role: "user"`) land on `UserDashboard` (`/`).
  - Operator accounts (`role: "admin"`) land on `AdminControlRoom` (`/dashboard` or `/`).
- **Citizen Isolation:** `GET /api/incidents` in `backend/src/stats_server.py` filters results by `user_id` for `user` sessions so citizens only see their own reported tickets.

---

## 2. Citizen Portal (`UserDashboard`)

![Citizen Dashboard with Voice Hotline Card](docs/images/citizen-dashboard.jpg)

When a citizen signs in, they land on a full-bleed Disaster Earth-graded canvas (`frontend/components/user-portal/UserDashboard.tsx`) with three interactive hotspots mapped to the image:

| Hotspot | Action | Description |
| --- | --- | --- |
| **Left Eye** | **Voice Hotline (Pooja)** | Connects live WebRTC audio via LiveKit (`AgentSessionView_01`) or triggers an outbound Twilio SIP callback (`POST /api/control-room/outbound-call`). |
| **Right Eye** | **Text Incident Report** | Submits a free-text emergency report in English, Hindi, Bengali, or mixed language (`POST /api/control-room/reports`). |
| **Mouth** | **Your Reported Incidents** | Lists the citizen's submitted tickets. Clicking any ticket opens `TicketTrackerModal`. |

### Browser Location Prompt & 3-Tier Location Resolution
On landing, citizens see an **"Enable your location"** dialog:
1. **Tier 1 — Browser GPS (if enabled):** `user_latitude` and `user_longitude` are attached to the report (`ReportIngestRequest`) and stored as `GEOCODED_UNVERIFIED` even if the text omits a place name or AI extraction fails.
2. **Tier 2 — Plain Place Name:** If GPS is skipped, `GeocoderService` (`backend/src/services/geocoder.py`) resolves any extracted place name with supporting evidence via Open-Meteo / Nominatim into `GEOCODED_UNVERIFIED` coordinates.
3. **Tier 3 — AI / Manual Fallback:** If neither GPS nor a geocodable place name is present, the incident remains `EXTRACTED` or `UNKNOWN` until an admin sets or confirms coordinates in the Control Room.

### Citizen Ticket Tracking (`TicketTrackerModal`)
Implemented in `frontend/components/user-portal/TicketTrackerModal.tsx` (rendered via `createPortal` above the navbar):
- Shows a clean, non-technical status to the citizen:
  - **Before admin action:** `Pending — Your case is under review.`
  - **After admin confirmation:** `Confirmed — Help has been sent to you.`
- Displays an interactive **Leaflet** map plotting only the **Help Center**, the **Reported Location**, and the connecting route between them.

---

## 3. Admin Control Room (`AdminControlRoom`)

![Admin Control Room Dashboard](docs/images/admin-control-room.jpg)

Implemented in `frontend/components/control-room/AdminControlRoom.tsx` with four operator tabs:

- **Priority Queue (`IncidentDetailPanel.tsx`):** Displays incidents sorted by deterministic priority score (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`), original citizen message, priority breakdown, and location evidence. Operators can **Confirm**, **Confirm & Verify Map**, **Edit / Override**, **Reject**, or **Merge** duplicates.
- **Verified Locations Map (`VerifiedMap.tsx`):** Strictly plots only incidents whose `location_status === 'HUMAN_VERIFIED'` and coordinates are valid.
- **Simulate Night (`SimulateNightPanel.tsx`):** Replays realistic multilingual crisis scenarios from `backend/src/data/simulate_night_dataset.py` with live step-by-step pipeline inspection (live Slack webhooks are skipped for simulated incidents).
- **Trust & Evaluation (`TrustPanel.tsx`):** Benchmarks extraction/prioritization/dedupe accuracy against `backend/src/data/trust_eval_dataset.py` (`backend/src/evaluation/trust_eval.py`).

### Gated Rescue-Team Slack Alerts
- `notify_slack_safe` (`backend/src/services/slack.py`) enforces a strict boundary: **no Slack alert is ever sent for `PENDING`, `NEEDS_HUMAN_VERIFICATION`, or `REJECTED` incidents**.
- Only when an admin confirms an incident (`POST /api/incidents/{id}/confirm`) does `stats_server.py` dispatch the `✅ Confirmed Emergency Incident` Slack alert with `*Verification:* CONFIRMED` and verified coordinates.

---

## 4. Core Backend Architecture & 5-Stage Pipeline

Every incoming report passes through `PipelineOrchestrator.process_report()` (`backend/src/pipeline/orchestrator.py`):

1. **Stage 1 — `ExtractorStage` (`backend/src/pipeline/extractor.py`):**
   Uses Google Gemini (with Groq fallback and prompt-injection hardening) to extract structured `ExtractedIncident` fields (`incident_type`, `location`, `location_evidence`, `people_affected`, `injuries`, `resources_required`, `urgency`, `confidence`).
2. **Stage 2 — `PrioritizerStage` (`backend/src/pipeline/prioritizer.py`):**
   Applies deterministic, explainable scoring rules (`backend/src/config/priority_rules_v1.py`) to compute `priority_score` (0–100), `priority_category`, and `priority_reason`.
3. **Location Intelligence & Flags (`backend/src/services/geocoder.py`, `backend/src/services/flags.py`):**
   Applies the 3-tier location resolution and evaluates deterministic risk/verification flags.
4. **Stage 3 — `DeduperStage` (`backend/src/pipeline/deduper.py`):**
   - Blocks same-user duplicate reports at the same location (`SAME_USER_DUPLICATE_BLOCKED`).
   - Auto-links cross-user reports at the same location (`AUTO_LINKED_EXISTING`), aggregating `people_affected` and `report_count`.
   - Flags nearby (~2 km) incidents as `POSSIBLE_DUPLICATE` for human review.
5. **Stage 4 — `PlannerStage` (`backend/src/pipeline/planner.py`):**
   Generates advisory `SuggestedResource` recommendations from `backend/src/config/resource_catalogue.py` (never auto-dispatched).
6. **Stage 5 — `AuditorStage` (`backend/src/pipeline/auditor.py`):**
   Runs a final consistency/safety audit and writes an immutable `PIPELINE_TRACE` entry to `audit_logs` in SQLite (`backend/src/db.py`).

### Voice Agent (`backend/src/agent.py`)
- **Pipeline:** Deepgram Nova-3 STT → Google Gemini LLM (with Groq fallback) → Murf Falcon TTS + Silero VAD + LiveKit Turn Detector.
- **Tools:** `lookup_caller`, `save_caller_info`, `get_district_alert` (Open-Meteo live weather/flood alerts via `weather_api.py`), `create_escalation`, and `record_call_outcome`.
- **Outbound Calling:** `backend/outbound_trigger.py` and `backend/src/services/telephony.py` initiate SIP calls via LiveKit Cloud + Twilio.

---

## 5. Project Structure

```text
murf-livekit-starter/
├── backend/
│   ├── src/
│   │   ├── agent.py                 # LiveKit voice agent entrypoint & tools
│   │   ├── stats_server.py          # FastAPI control-room & citizen API (port 8089)
│   │   ├── db.py                    # SQLite persistence, sessions, incidents, audits
│   │   ├── weather_api.py           # Open-Meteo live weather & flood alerts
│   │   ├── config/                  # Deterministic priority rules & resource catalogue
│   │   ├── data/                    # Simulate Night & Trust Eval datasets
│   │   ├── evaluation/              # Trust evaluation runner
│   │   ├── models/incident.py       # Pydantic domain & API models
│   │   ├── pipeline/                # 5-stage orchestrator, extractor, prioritizer, deduper, planner, auditor
│   │   ├── prompts/                 # Versioned LLM prompts (voice, extractor, auditor)
│   │   ├── security/                # Session auth & PII masking
│   │   └── services/                # Geocoder, flags, Slack webhook, telephony
│   ├── tests/                       # Phase 1–10 pytest suite
│   └── outbound_trigger.py          # Outbound SIP call trigger script
├── frontend/
│   ├── app/                         # Next.js pages & API proxy routes (/api/control-room, /api/auth, /api/token)
│   ├── components/
│   │   ├── auth/LoginGate.tsx       # Disaster Earth globe sign-in gate
│   │   ├── control-room/            # ControlRoomShell, AdminControlRoom, IncidentDetailPanel, VerifiedMap, SimulateNightPanel, TrustPanel
│   │   └── user-portal/             # UserDashboard & TicketTrackerModal
│   ├── lib/                         # i18n (en/hi/bn), client-auth, utils
│   ├── public/                      # disaster.html (Three.js globe) & images/war-destruction-bg.jpg
│   └── styles/globals.css           # Disaster Earth color tokens
├── docs/images/                     # README screenshots
├── start_app.ps1                    # Windows startup script
└── start_app.sh                     # macOS/Linux startup script
```

---

## 6. Environment Setup & Running Locally

### Prerequisites
- **Python 3.10+** with **`uv`**
- **Node.js 18+** with **`pnpm`**

### Environment Variables
Copy `backend/.env.example` to `backend/.env.local` and `frontend/.env.example` to `frontend/.env.local`.

**Backend (`backend/.env.local`):**
```env
LIVEKIT_URL=wss://<your-project>.livekit.cloud
LIVEKIT_API_KEY=your_livekit_api_key
LIVEKIT_API_SECRET=your_livekit_api_secret
MURF_API_KEY=your_murf_key
DEEPGRAM_API_KEY=your_deepgram_key
GOOGLE_API_KEY=your_gemini_key
GROQ_API_KEY=your_groq_key_optional
ADMIN_USERNAME=operator
ADMIN_PASSCODE=your_admin_passcode
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...
SIP_OUTBOUND_TRUNK_ID=ST_xxxxxxxxxxxx
```

**Frontend (`frontend/.env.local`):**
```env
LIVEKIT_URL=wss://<your-project>.livekit.cloud
LIVEKIT_API_KEY=your_livekit_api_key
LIVEKIT_API_SECRET=your_livekit_api_secret
AGENT_NAME=my-agent
```

### Start Services
Use `./start_app.sh` (macOS/Linux) or `.\start_app.ps1` (Windows), or run manually:

```bash
# Terminal 1 — Backend (Agent + FastAPI control-room API on :8089)
cd backend
uv sync
uv run python src/agent.py download-files   # first time only
uv run python src/agent.py dev

# Terminal 2 — Frontend (Next.js on :3000)
cd frontend
pnpm install
pnpm dev
```

---

## 7. Testing & Verification

```bash
# Backend unit, pipeline, security, and integration tests
cd backend
uv run pytest

# Frontend lint & typecheck
cd frontend
pnpm lint
pnpm exec tsc --noEmit
```
