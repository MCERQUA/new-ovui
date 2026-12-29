---
sidebar_position: 2
title: Architecture
---

# OpenVoiceUI Architecture Reference

This is the quick reference for how the pieces connect and where the code lives. For a
longer walkthrough with the repository layout and authoring guides, see
[how-it-works/architecture.md](../how-it-works/architecture.md).

The start command is `python3 -m app.main`. The default agent runs in its own `agent/`
container behind the bundled `tmux-agent` gateway. Every other agent framework is an
add-on plugin folder with its own page; none is treated as the normal case.

---

## Table of Contents

1. [System Overview](#system-overview)
2. [Request Flow](#request-flow)
3. [Agent Tag System](#agent-tag-system)
4. [Display Pipeline (Security Critical)](#display-pipeline)
5. [Frontend Architecture](#frontend-architecture)
6. [Backend Architecture](#backend-architecture)
7. [Canvas System](#canvas-system)
8. [Music System](#music-system)
9. [Voice Pipeline](#voice-pipeline)
10. [Profile System](#profile-system)
11. [Security Model](#security-model)
12. [Configuration & Environment](#configuration)

---

## System Overview

```
Browser (Chrome)
    |
    |  POST /api/conversation?stream=1
    v
Flask server (port 5001)  —  python3 -m app.main
    |
    |  app/talk/gateway_manager.py
    v
Gateway plugin (default: plugins/tmux-agent/)
    |
    |  HTTP / WebSocket to the agent bridge
    v
agent container  —  agent/bridge.py -> tmux running AGENT_CLI
    |
    v
Model configured for that agent
```

**Three main systems:**
- **Flask server** (`app/main.py`, `app/factory.py`) — routes, TTS, profiles, plugins and the gateway manager
- **Gateway plugins** (`app/talk/gateway_manager.py`, `app/talk/gateways/base.py`, `plugins/tmux-agent/`) — connect a turn to the agent runtime. OpenClaw (`plugins/openclaw/`), Hermes (`plugins/hermes-agent/`) and OpenRouter (`plugins/openrouter/`) are add-on gateway plugins, each with its own folder and page.
- **Frontend** (`web/main.js`, `web/core/`, `web/shell/`, `web/talk/`) — voice UI, STT, display and tag parsing

---

## Request Flow

1. User speaks → **WebSpeechSTT** (`web/talk/WebSpeechSTT.js`) transcribes to text
2. Frontend sends `POST /api/conversation?stream=1` with message + UI context
3. Server builds the **context prefix** (canvas state, music state, track list, page list) in `app/talk/conversation.py`
4. Server loads the **system prompt** from `app/talk/prompts/voice-system-prompt.md` (hot-reload)
5. `app/talk/conversation.py` asks `gateway_manager.stream_to_queue()` to send the message to the active gateway. The default gateway is the bundled `plugins/tmux-agent/` plugin; a profile can select another installed gateway plugin with `adapter_config.gateway_id`.
6. The gateway routes the turn to its agent runtime. For the built-in agent that is `agent/bridge.py` and the tmux session running `AGENT_CLI`.
7. Server processes the stream: `delta` → `text_done` → TTS generation via `app/talk/tts.py` → `audio` events
8. Frontend parses the stream in `web/main.js` and `web/core/VoiceSession.js`: displays text, executes tags, plays audio via `web/talk/TTSPlayer.js`
9. TTS plays → STT muted → TTS ends → settling delay → STT unmuted

---

## Agent Tag System

Tags are inline commands embedded in the agent's text response. They control the UI without
tool calls.

### Complete Tag Reference

| Tag | Format | Action | Parser Locations |
|-----|--------|--------|-----------------|
| CANVAS | `[CANVAS:page-id]` | Open canvas page | `web/core/VoiceSession.js`, `web/main.js` |
| CANVAS_MENU | `[CANVAS_MENU]` | Open page picker | `web/core/VoiceSession.js`, `web/main.js` |
| HTML Creation | fenced `html` block | Save & show new page | `web/main.js` |
| MUSIC_PLAY | `[MUSIC_PLAY]` or `[MUSIC_PLAY:name]` | Play track | `web/core/VoiceSession.js`, `web/main.js` |
| MUSIC_STOP | `[MUSIC_STOP]` | Stop music | `web/core/VoiceSession.js`, `web/main.js` |
| MUSIC_NEXT | `[MUSIC_NEXT]` | Skip track | `web/core/VoiceSession.js`, `web/main.js` |
| SUNO_GENERATE | `[SUNO_GENERATE:description]` | Generate AI song | `web/core/VoiceSession.js`, `web/main.js` |
| SPOTIFY | `[SPOTIFY:track\|artist]` | Play from Spotify | `web/core/VoiceSession.js`, `web/main.js` |
| SOUND | `[SOUND:name]` | DJ soundboard effect | `web/core/VoiceSession.js`, `web/main.js` |
| SLEEP | `[SLEEP]` | Return to wake-word mode | `web/core/VoiceSession.js`, `web/main.js`, `web/core/appControl.js` |
| WAKE | `[WAKE]` | From outside a turn only: leave wake-word mode | `web/core/appControl.js` |
| REGISTER_FACE | `[REGISTER_FACE:name]` | Save face from camera | `web/core/VoiceSession.js`, `web/main.js` |
| SESSION_RESET | `[SESSION_RESET]` | Clear conversation | `app/talk/conversation.py` |

### Three-Layer Processing

Tags are processed at three layers — **all three must be kept in sync**:

1. **Backend strip** (`app/talk/conversation.py: clean_for_tts()`) — Removes tags before TTS generation so they are not spoken
2. **Frontend parse** (`web/main.js` and `web/core/VoiceSession.js`) — Detects tags in the stream and fires UI actions
3. **Frontend strip** (`web/main.js: stripCanvasTags()` and `web/core/VoiceSession.js`) — Removes tags from display text

### Tag Injection Points

The agent learns about tags from three sources:

1. **System prompt** (`app/talk/prompts/voice-system-prompt.md`) — Tag format and usage rules. Hot-reload, no restart needed.
2. **Context prefix** (`app/talk/conversation.py`) — Dynamic state: canvas open/closed, music playing, available pages, available tracks, available sounds
3. **Generated tracks** — Music helpers in `plugins/music/` expose generated tracks; `app/talk/conversation.py` adds them to context.

### Critical Rule

> **Any change to tag names, formats, or parsing MUST be updated in ALL files simultaneously:**
> - `app/talk/prompts/voice-system-prompt.md` (agent instructions)
> - `app/talk/conversation.py` (clean_for_tts + context prefix)
> - `web/main.js` (stripCanvasTags + stream handling)
> - `web/core/VoiceSession.js` (tag detection + stripping)

---

## Display Pipeline

**SECURITY CRITICAL** — This is where XSS protection lives.

```
Agent text response
    |
    v
stripCanvasTags()     — Remove [CANVAS:], [MUSIC_PLAY], etc.
    |
    v
escapeHtml()          — Escape <, >, &, " to prevent XSS
    |
    v
.replace(/\n/g, '<br>')  — Convert newlines
    |
    v
element.innerHTML     — Safe to set because HTML is escaped
```

### Rules

1. **NEVER set innerHTML without calling escapeHtml() first**
2. Streaming updates and the final `text_done` path must both escape HTML
3. `stripCanvasTags()` does NOT escape HTML — it only removes known tags
4. If you add a new display path, it MUST go through escapeHtml

### Files

- `web/main.js` — `escapeHtml()`, `stripCanvasTags()`, `displayMessage()`
- `web/core/VoiceSession.js` — `_stripCmdTags()` (emits events, no DOM)
- `web/shell/transcript-bridge.js` — renders transcript/action-console events

---

## Frontend Architecture

The frontend is vanilla JavaScript ES modules with no build step. `web/index.html` loads
`web/main.js`, which wires the DOM shell, bridges, voice session and streaming response
handling.

### Core Modules (web/core/)

| File | Purpose |
|------|---------|
| `EventBus.js` | Pub/sub event system |
| `EventBridge.js` | Adapter <-> shell event/action boundary |
| `VoiceSession.js` | Voice session orchestrator (STT + TTS + tags) |
| `EmotionEngine.js` | Emotion inference from text → face mood |
| `Config.js` | Frontend configuration access |
| `appControl.js` | App-level control helpers |
| `pushChannel.js` | Push-channel socket client |
| `canvasFrame.js` | Canvas iframe messaging helpers |
| `safeRedirect.js` | Safe redirect helper |

### Shell Modules (web/shell/)

| File | Purpose |
|------|---------|
| `orchestrator.js` | Registers adapters, switches modes, connects bridges by capability |
| `adapter-registry.js` | Adapter ID → module path registry |
| `canvas-bridge.js` | Canvas commands |
| `face-bridge.js` | Face mood and lifecycle |
| `tool-bridge.js` | Tool-bus events |
| `transcript-bridge.js` | Transcript and action console |
| `waveform-bridge.js` | Audio visualizer feed |
| `camera-bridge.js` | Camera and vision |
| `caller-bridge.js` | Phone-filter audio effect |
| `profile-discovery.js` | Profile listing and selection |

### Talk Modules (web/talk/)

| File | Purpose |
|------|---------|
| `ClawdBotAdapter.js` | Gateway-backed default adapter |
| `WebSpeechSTT.js` | Browser speech recognition + wake word |
| `GroqSTT.js`, `DeepgramSTT.js`, `DeepgramStreamingSTT.js`, `ExternalSTT.js` | Server/browser STT options |
| `TTSPlayer.js` | Audio playback with queue + waveform |

### UI and Voice Adapters

- UI surfaces live under `web/ui/` (`AppShell.js`, `SessionControl.js`, `ProfileSwitcher.js`, settings, themes, face, visualizers, connectors).
- Face modules live under `web/face/` with `web/face/manifest.json`.
- Gateway and voice add-ons ship their own browser modules in their plugin folder, for example `plugins/voice-elevenlabs/web/elevenlabs-hybrid.js`, `plugins/voice-elevenlabs/web/elevenlabs-classic.js`, `plugins/voice-hume/web/hume-evi.js` and `plugins/voice-xai/web/xai-realtime.js`.
- Adapting a new voice product: put the module under `web/talk/`, register it in `web/shell/adapter-registry.js`, and select it in a profile under `adapter`.

### EventBus Events

**Session:** `session:start`, `session:stop`, `session:reset`, `session:listening`, `session:error`
**Voice:** `tts:start`, `tts:stop`, `stt:start`, `stt:stop`
**Conversation:** `session:message`, `session:streaming`, `session:thinking`, `session:tool`, `session:emotion`
**Commands:** `cmd:canvas_menu`, `cmd:canvas_page`, `cmd:music_play`, `cmd:music_stop`, `cmd:music_next`, `cmd:suno_generate`, `cmd:spotify`, `cmd:sound`, `cmd:register_face`, `cmd:sleep`
**UI:** `config:loaded`, `profile:switched`, `face:mood`, `music:play`, `music:stop`

---

## Backend Architecture

The backend is one Flask package, started by `python3 -m app.main`. `app/factory.py`
builds the app and `app/main.py` registers built-in blueprints, then loads plugins from
`plugins/` and `runtime/plugins/`. Plugin routes and services live in their own folder
under `plugins/`, one per optional feature.

### Built-in Blueprints and Feature Modules

| File | Key Endpoints | Purpose |
|------|--------------|---------|
| `app/talk/conversation.py` | `POST /api/conversation`, `/api/tts/*` | Main voice endpoint (streaming) |
| `app/talk/chat.py` | `/api/chat` | Lightweight completion for canvas pages |
| `app/talk/instructions.py` | `/api/instructions/<name>` | Hot-reload prompt editor |
| `app/talk/vision.py` | `/api/vision`, `/api/identify`, `/api/faces` | Camera, face recognition |
| `app/talk/transcripts.py` | `/api/transcripts` | Conversation transcripts |
| `app/talk/greetings.py` | `/api/greetings` | Greeting templates |
| `app/talk/tools.py` | `/api/tools/*` | Voice Agent Tool Bus |
| `app/talk/voice_tool.py` | Voice tool routes | Voices exposed as an agent tool |
| `app/talk/own_words_routes.py` | `/api/own-words/*` | Assistant wording and facts |
| `app/pages/canvas.py` | `/api/canvas/*`, `/pages/*` | Canvas pages, manifest, proxy |
| `app/pages/canvas_versioning.py` | Canvas versions | Page history |
| `app/pages/canvas_styles_routes.py` | `/api/canvas/styles/*` | Canvas style picker |
| `app/pages/custom_faces.py` | Custom faces | Custom face HTML pages |
| `app/pages/icons.py` | Icon API | Icon library + generation |
| `app/pages/theme.py` | `/api/theme` | UI theme persistence |
| `app/people/profiles_routes.py` | `/api/profiles` | Profile CRUD and activation |
| `app/people/identity_routes.py` | Identity API | Resolved user identity |
| `app/people/onboarding.py` | Onboarding API | Onboarding state |
| `app/keys/vault_routes.py` | `/api/keys/*` | Credential vault |
| `app/connect/mcp_connectors.py` | MCP connector API | Connector endpoints and proxy |
| `app/plugins/plugins_routes.py` | `/api/plugins/*` | Plugin management |
| `app/files/static_files.py` | `/sounds/*`, `/uploads/*`, `/api/upload` | Static, upload and signed-link serving |
| `app/files/workspace.py` | Workspace browser | Read-only agent workspace view |
| `app/admin/admin.py` | `/api/server-stats`, `/api/admin/*` | Admin dashboard |
| `app/admin/services.py` | Service catalog | Gateway/STT/TTS/provider config |
| `app/admin/health.py` | `/health/live`, `/health/ready` | Probes |
| `app/admin/report_issue.py` | Issue reports | User feedback |
| `app/admin/update_manager.py` | Update API | Update checks and self-update |

Plugin feature modules live under their own folders, for example `plugins/music/music.py`
(library, playlists, playback), `plugins/music/suno.py` (song generation),
`plugins/music/albums.py`, `plugins/images/fal.py`, `plugins/maps/maps.py`,
`plugins/browser/browse.py`, `plugins/stories/story.py` and `plugins/terminal/terminal_sandbox.py`.

### Service Layer (app/*)

| File | Purpose |
|------|---------|
| `app/talk/gateway_manager.py` | Gateway registry, routing, plugin discovery |
| `app/talk/gateways/base.py` | `GatewayBase` contract for every gateway |
| `app/talk/gateway.py` | Backwards-compatible gateway shim |
| `app/talk/tts.py` | TTS generation wrapper |
| `app/talk/tts_fallback.py` | TTS fallback chain configuration |
| `app/talk/speech_normalizer.py` | Text normalization for TTS |
| `app/talk/ai_providers.py` | Provider catalog loader |
| `app/people/auth.py` | Clerk JWT verification |
| `app/people/identity.py` | Authenticated user identity context |
| `app/admin/health.py` | Liveness/readiness probes |
| `app/files/db_pool.py` | SQLite connection pool |
| `app/files/paths.py` | Central path definitions |
| `app/files/upload_gate.py` | Upload access checks |
| `app/files/upload_links.py` | Signed upload links |
| `app/files/safe_open.py` | No-follow file reads |
| `app/keys/vault.py` | Credential vault |
| `app/plugins/plugins.py` | Plugin loading and discovery |
| `app/plugins/extensions.py` | External extension loading |
| `app/safety/csp.py` | Content-Security-Policy builder |
| `app/safety/rate_limits.py` | Shared rate-limit helpers |
| `app/safety/access_log_redact.py` | Access-log redaction |

Gateway-specific compatibility helpers live with their add-on, not in core: the OpenClaw
add-on's protocol helpers and event matchers are in `plugins/openclaw/compat.py`.

### TTS Providers (app/talk/voices/)

Provider modules live in `app/talk/voices/` beside `base_provider.py` and
`providers_config.json`. The catalog is `app/config/providers.yaml` and the admin catalog
is `app/config/ai-providers.json`.

| Provider Module | Requires |
|-----------------|----------|
| `groq_provider.py` | `GROQ_API_KEY` |
| `supertonic_provider.py` | `SUPERTONIC_API_URL` or local models |
| `qwen3_provider.py`, `qwen3_gpu_provider.py`, `qwen3_local_provider.py`, `qwen3_mlx_provider.py` | `FAL_KEY` or local Qwen3 setup |
| `elevenlabs_provider.py` | `ELEVENLABS_API_KEY` |
| `grok_provider.py` | `XAI_API_KEY` |
| `resemble_provider.py` | `RESEMBLE_API_KEY` |
| `hume_provider.py` | `HUME_API_KEY` |

---

## Canvas System

### Components

- **Pages directory** (`CANVAS_PAGES_DIR`, default: `runtime/canvas-pages/`) — HTML files
- **Manifest** (`runtime/canvas-manifest.json`) — registry of pages with categories
- **Routes** (`app/pages/canvas.py`) — page serving, manifest sync and context
- **Frontend** (`web/core/canvasFrame.js`, `web/shell/canvas-bridge.js`) — iframe and messages

### How Pages Open

1. Agent includes `[CANVAS:page-id]` in its response
2. Frontend tag handling detects the tag
3. Syncs manifest (`POST /api/canvas/manifest/sync`)
4. Loads the page in the canvas iframe

### How Pages Are Created

1. Agent outputs a fenced HTML block
2. Frontend detects the completed page during streaming
3. Calls `POST /api/canvas/pages` with the HTML
4. Server saves the file, registers it in the manifest and returns the URL
5. Canvas iframe loads the new page

### Context Injection

Every message includes available page IDs from canvas context in `app/talk/conversation.py`.

---

## Music System

Music comes from the bundled `plugins/music/` plugin. Its API module is
`plugins/music/music.py`; song generation is `plugins/music/suno.py`.

### Playlists

| Playlist | Directory | Metadata File | Served Via |
|----------|-----------|--------------|-----------|
| Library | `runtime/music/` | `music_metadata.json` | `GET /music/<file>` |
| Generated | `runtime/generated_music/` | `generated_metadata.json` | `GET /generated_music/<file>` |
| Spotify | (virtual — no local files) | — | Frontend Spotify SDK |

### Track Flow

1. `GET /api/music?action=list&playlist=library` → returns track objects
2. Agent uses `[MUSIC_PLAY:Track Name]` → frontend matches by title
3. Frontend plays the audio
4. Server tracks playback state in its music state store

### Suno AI Song Generation

1. Agent includes `[SUNO_GENERATE:description]` in its response
2. Frontend requests generation
3. Frontend hits `POST /api/suno` with action=generate
4. Suno processes the request and webhook callback
5. Track saved to `runtime/generated_music/`

### DJ Soundboard

Available sounds live under `plugins/music/sounds/`. Two trigger methods:

1. **Tags** — `[SOUND:air_horn]` (explicit, DJ mode only)
2. **Trigger words** — frontend matches phrases like "air horn" and "rewind"

### Context Injection

`app/talk/conversation.py` adds available tracks, DJ sounds and current playback state to
each turn.

---

## Voice Pipeline

### Speech-to-Text (STT)

- **Default provider:** Web Speech API (browser-native, requires Chrome + internet)
- **File:** `web/talk/WebSpeechSTT.js`
- **Server/browser options:** `app/talk/providers/stt/` and `web/talk/`
- **Silence timeout:** configurable via profile `stt.silence_timeout_ms`
- **Wake word:** `WakeWordDetector` class, configurable words
- **Mute cycle:** muted during TTS playback to prevent echo capture

### Text-to-Speech (TTS)

- **Generation:** server-side via `app/talk/tts.py` → provider in `app/talk/voices/`
- **Delivery:** base64-encoded audio in the streamed response (`type: audio`)
- **Playback:** `web/talk/TTSPlayer.js` with audio queue
- **Mid-stream TTS:** server generates speech per sentence as sentences complete

### Mute/Unmute Cycle

```
TTS audio starts
    → stt.mute() — blocks STT results
    → eventBus.emit('tts:start') — MusicPlayer ducks volume

TTS audio ends
    → settling delay (prevents tail-echo)
    → stt.resume() — re-enables STT
    → eventBus.emit('tts:stop') — MusicPlayer restores volume
```

---

## Profile System

### Schema (`app/people/profiles/schema.json`)

Profiles control behavior:

| Section | Controls |
|---------|----------|
| `llm` | Model settings recorded for the profile |
| `voice` | TTS provider, voice ID, speed, parallel sentences |
| `stt` | Language, silence timeout, wake words, PTT mode |
| `features` | Canvas, vision, music, tools, DJ soundboard |
| `ui` | Theme, face, transcript panel, thought bubbles |
| `conversation` | Greeting, auto-hangup, interruption, max response length |
| `adapter` | Frontend adapter choice |
| `adapter_config` | Gateway selection (`gateway_id`) and adapter settings |

### API (`app/people/profiles_routes.py`)

- `GET /api/profiles` — List all
- `GET /api/profiles/active` — Current active profile
- `GET /api/profiles/<id>` — Read one
- `POST /api/profiles` — Create new
- `PUT /api/profiles/<id>` — Update
- `POST /api/profiles/activate` — Switch active profile
- `DELETE /api/profiles/<id>` — Delete (default protected)

### Storage

- Manager: `app/people/profiles/manager.py`
- Built-in profile JSON: `app/people/profiles/`
- Runtime profiles directory: `runtime/profiles/`
- Active profile ID: `runtime/profiles/.active-profile` (via `ACTIVE_PROFILE_FILE` in `app/files/paths.py`)
- Applied on page load and profile switch

---

## Security Model

### XSS Protection

- **escapeHtml()** applied before ALL innerHTML assignments
- Display pipeline: strip tags → escape HTML → innerHTML
- **DO NOT** add new innerHTML paths without escapeHtml

### Content Security Policy

Built by `app/safety/csp.py` and applied in `app/factory.py` after_request handling.

### Rate Limiting

- Default: 200 requests/minute per IP
- Configurable via `RATELIMIT_DEFAULT`
- Helpers in `app/safety/rate_limits.py`

### Input and File Validation

- Turn handling in `app/talk/conversation.py`
- Upload size limit and auth gate in `app/factory.py`
- Upload access checks in `app/files/upload_gate.py` and upload links in `app/files/upload_links.py`
- File reads anchored with `app/files/safe_open.py`
- Static and upload serving in `app/files/static_files.py`
- Canvas page ID and filename sanitization in `app/pages/canvas.py`

### Prompt Boundaries

- System prompt files live under `app/talk/prompts/`
- The active gateway owns the model request format; keep prompt text and user text separated where the gateway supports distinct roles

### Error Handling

- Generic error messages to HTTP responses (no stack traces)
- Detailed errors logged server-side only

### What NOT to Change Without Security Review

1. Any `innerHTML` assignment path
2. Tag stripping functions (`stripCanvasTags`, `_stripCmdTags`, `clean_for_tts`)
3. CSP builder and headers in `app/safety/csp.py` and `app/factory.py`
4. Upload access checks in `app/files/upload_gate.py` and `app/files/upload_links.py`
5. Input validation guards
6. Error response formatting

---

## Configuration & Environment

`.env.example` lists every supported setting with comments. The built-in agent needs a
model endpoint; add-on gateways each have their own page.

### Required Environment Variables (built-in agent)

| Variable | Purpose |
|----------|---------|
| `AGENT_CLI` | Agent CLI to run in the agent container (default `claude`) |
| `AGENT_MODEL_URL` | Model endpoint URL for the agent CLI |
| `AGENT_MODEL_KEY` | API key for that endpoint |
| `AGENT_MODEL` | Model name |
| `SECRET_KEY` | Flask session key |

### Optional Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `PORT` | `5001` | App port |
| `BIND_ADDRESS` | `127.0.0.1` | Host bind address |
| `AGENT_CLI` | `claude` | Built-in agent CLI |
| `AGENT_COMMAND` | — | Custom command when `AGENT_CLI=custom` |
| `AGENT_GATEWAY` | `tmux-agent` | Default gateway plugin ID |
| `AGENT_BRIDGE_HOST_PORT` | `18798` | Host loopback port for agent bridge |
| `AGENT_MODEL_URL` | — | Model endpoint for built-in agent |
| `AGENT_MODEL_KEY` | — | Model API key |
| `AGENT_MODEL` | — | Model name |
| `TMUX_AGENT_TURN_BUDGET_S` | `45` | Turn budget |
| `TMUX_AGENT_WORD_IDLE_BUDGET_S` | `20` | Word idle budget |
| `GROQ_API_KEY` | — | Groq TTS/STT |
| `FAL_KEY` | — | Qwen3-TTS via fal.ai and image generation |
| `SUNO_API_KEY` | — | AI song generation |
| `CANVAS_PAGES_DIR` | `runtime/canvas-pages/` | Canvas HTML storage |
| `CANVAS_REQUIRE_AUTH` | `false` | Clerk auth on canvas |
| `RATELIMIT_DEFAULT` | `200 per minute` | Rate limit |
| `CORS_ORIGINS` | — | Extra CORS origins (comma-separated) |
| `SECRET_KEY` | auto-generated | Flask session key |

Add-on framework variables (OpenClaw, Hermes, OpenRouter) are documented with their
respective plugins.

### Runtime Directories (all gitignored)

```
runtime/
  canvas-pages/          — Canvas HTML pages
  music/                 — Library playlist
  generated_music/       — AI-generated tracks
  known_faces/           — Face recognition data
  faces/                 — User photos
  transcripts/             — Listen-mode transcriptions
  uploads/               — User-uploaded files
  profiles/              — Runtime profiles and active profile marker
  plugins/               — Installed non-bundled plugins
  workspace/             — Agent workspace
  usage.db               — SQLite database
```

### Hot-Reload Files

| File | What It Controls | Reload Method |
|------|-----------------|---------------|
| `app/talk/prompts/voice-system-prompt.md` | Agent personality + tag instructions | Reloaded every request |
| `runtime/profiles/` and `app/people/profiles/` | Behavior settings | Reloaded on profile switch |
| `runtime/canvas-manifest.json` | Available canvas pages | Reloaded on manifest sync |
| `app/config/` YAML and JSON | Providers, speech rules, theme | Read at startup or per lookup |

---

## Test Suite

- **Location:** `tests/`
- **Runner:** `venv/bin/python3 -m pytest tests/ -q`
- **Docs path test:** `tests/test_docs_paths.py` checks that paths named in the docs exist.
