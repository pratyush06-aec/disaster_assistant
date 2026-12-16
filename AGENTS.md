# AGENTS.md

This is a monorepo for a voice AI agent starter, powered by Murf Falcon TTS and LiveKit Agents.

## Repository structure

```
murf-livekit-starter/
├── backend/          # Python voice agent (LiveKit Agents + Murf Falcon TTS)
│   ├── src/agent.py  # Agent entrypoint — all pipeline config lives here
│   └── tests/        # LLM-judged eval tests
├── frontend/         # Next.js UI (LiveKit Agents UI components)
│   ├── app/          # Pages and API routes
│   ├── components/   # UI components (agents-ui, app, ui)
│   └── app-config.ts # Branding and feature config
├── start_app.sh      # Start all services (macOS/Linux)
└── start_app.ps1     # Start all services (Windows)
```

## Backend

### Tech stack
- **Python 3.10+** with **uv** package manager
- **LiveKit Agents SDK** (`livekit-agents ~1.4`) — voice AI agent framework
- **Murf Falcon** (`livekit-murf`) — text-to-speech
- **Deepgram Nova-3** — speech-to-text
- **Google Gemini** — LLM
- **Silero VAD** + **LiveKit Turn Detector** — voice activity and turn detection

### Key file: `backend/src/agent.py`
This is the single entrypoint. It contains:
- `SYSTEM_PROMPT` — controls the agent's behavior (change this to change the use case)
- `Assistant` class — extends `Agent`, where tools are added via `@function_tool`
- `my_agent()` — sets up the voice pipeline (STT → LLM → TTS) and connects to LiveKit
- `prewarm()` — pre-loads the Silero VAD model

### Running the backend
```bash
cd backend
uv sync
uv run python src/agent.py download-files   # first time only
uv run python src/agent.py dev              # development
uv run python src/agent.py console          # terminal-only testing
```

### Environment variables
Copy `backend/.env.example` to `backend/.env.local`. Required keys:
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `MURF_API_KEY`
- `DEEPGRAM_API_KEY`
- `GOOGLE_API_KEY`

### Code style
Uses **ruff** for linting and formatting:
```bash
uv run ruff check .
uv run ruff format .
```
Config is in `pyproject.toml` — 88 char line length, double quotes, space indent.

### Testing
Tests are in `backend/tests/test_agent.py`. They use LiveKit's testing framework with LLM-as-judge evaluation (not mocks). Run with:
```bash
uv run pytest
```
Requires `LIVEKIT_URL`, `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` to be set.

When modifying the system prompt or adding tools, write tests first. Use the existing tests as a pattern — they call `session.run(user_input=...)` and use `.judge()` to evaluate responses.

### Dependencies
Managed via `uv` and defined in `pyproject.toml`. Always use `uv sync` and `uv run` — never `pip install`.

## Frontend

### Tech stack
- **Next.js** (React, TypeScript)
- **pnpm** package manager
- **LiveKit Agents UI** (shadcn-based components)
- **Tailwind CSS**

### Key files
- `frontend/app-config.ts` — branding, feature flags, accent colors, visualizer config
- `frontend/app/page.tsx` — main page
- `frontend/app/api/token/route.ts` — LiveKit token endpoint
- `frontend/components/app/` — app-level logic (welcome view, view controller, theme)
- `frontend/components/agents-ui/` — voice UI components (visualizers, controls, chat)

### Running the frontend
```bash
cd frontend
pnpm install
pnpm dev
```

### Environment variables
Copy `frontend/.env.example` to `frontend/.env.local`. Required:
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `AGENT_NAME` (optional — set to `my-agent` for explicit dispatch)

### Linting
```bash
pnpm lint         # ESLint
pnpm format:check # Prettier
```

## Common tasks

### Change what the agent does
Edit `SYSTEM_PROMPT` in `backend/src/agent.py`. See `backend/README.md` for example prompts.

### Change the voice
Edit the `voice` argument in `murf.TTS(...)` in `backend/src/agent.py`. Browse voices at https://murf.ai/api/docs/voices-styles/voice-library.

### Add a tool to the agent
Add a method to the `Assistant` class in `backend/src/agent.py` with the `@function_tool` decorator. There's a commented example (weather lookup) in the file. Import `function_tool` and `RunContext` from `livekit.agents`.

### Switch the LLM
Replace the `llm=google.LLM(...)` call in `agent.py`. For OpenAI: install `livekit-agents[openai]`, set `OPENAI_API_KEY`, import `openai` from `livekit.plugins`, and use `openai.LLM(...)`.

### Change frontend branding
Edit `frontend/app-config.ts` — company name, page title, logo paths, accent colors, button text, visualizer type.

## Documentation references

- Murf Falcon TTS: https://murf.ai/api/docs/text-to-speech/streaming
- Murf Voice Library: https://murf.ai/api/docs/voices-styles/voice-library
- LiveKit Agents SDK: https://docs.livekit.io/agents
- LiveKit Agents UI: https://livekit.io/ui
- Deepgram STT: https://developers.deepgram.com

## Agent skills

All six global skill suites are active and integrated into this repository's workflow. Follow them on every change:

### Issue tracker

Issues for `pratyush06-aec/murf-livekit-starter` are tracked via GitHub (`gh` CLI), with `.scratch/` as offline/sandbox fallback. See `docs/agents/issue-tracker.md`.

### Triage labels

Canonical triage roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context repo (`GLOSSARY.md` + `docs/adr/`). See `docs/agents/domain.md`.

### Engineering & UI craft standards (mandatory on every line of code)

1. **Minimalism & Scope (`ponytail`)**: Solve the whole problem with the smallest complete change. Reuse existing repo helpers/dependencies, avoid speculative wrappers or bloat, leave a focused test/self-check for non-trivial logic, and mark any deliberate limit with `shortcut: <limit>, <when to upgrade>`.
2. **Real Engineering (`mattpocock/skills`)**: Design deep modules behind clean interfaces, test at public seams (TDD vertical slices without tautological assertions), diagnose bugs with a reproducible failing case first, and stick strictly to `GLOSSARY.md` terminology.
3. **UI Baseline & Accessibility (`ibelick/ui-skills`)**: Use `cn` from `@/lib/shadcn/utils`, Tailwind `size-*` for square elements, `h-dvh` instead of `h-screen`, `safe-area-inset` for fixed bars/sheets, Radix/accessible primitives (`frontend/components/ui/`), `aria-label` on icon-only buttons, `AlertDialog` for destructive confirmations, compositor-only animations (`transform`, `opacity`), and no unrequested AI slop/gradients.
4. **Motion & Design Engineering (`emilkowalski/skills`)**: Zero animation on keyboard shortcuts/high-frequency actions, sub-300ms UI transitions with `ease-out` curves (`cubic-bezier(0.23, 1, 0.32, 1)`), `scale(0.97)`/`:active` tactile feedback, `flex-shrink: 0` on icons/avatars, `tabular-nums` for dynamic numbers, and Sonner (`frontend/components/ui/sonner.tsx`) for toasts.
5. **Interface Polish (`jakubkrehel/make-interfaces-feel-better`)**: Concentric border radii (`outer = inner + padding`), optical alignment, layered shadows for elevation vs borders for structure, `-webkit-font-smoothing: antialiased`, `text-wrap: balance`/`pretty`, `transition` with explicit properties (never `transition: all`), minimum 44x44px mobile / 40x40px desktop hit targets, and consistent `lucide-react` stroke weights via `currentColor`.
6. **Stitch Design System (`google-labs-code/stitch-skills`)**: When working with Stitch or documenting design tokens, maintain token integrity in `DESIGN.md`, strip mockup artifacts, and bind components to Tailwind/CSS design tokens in `frontend/styles/globals.css`.

