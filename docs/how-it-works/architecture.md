# OpenVoiceUI Architecture

This document describes how OpenVoiceUI is put together, so you can find the file you need
and extend the system without reverse-engineering it first.

It is written against the code in this repository. Where a subsystem has a deeper reference
doc, it is linked. For the conceptual positioning of the project, see
[vision.md](vision.md). For AI-coding-agent orientation, see
[AGENTS.md](../AGENTS.md). For contribution mechanics, see
[CONTRIBUTING.md](../CONTRIBUTING.md).

---

## Table of Contents

1. [The one-paragraph version](#the-one-paragraph-version)
2. [Runtime topology](#runtime-topology)
3. [Repository layout](#repository-layout)
4. [Backend: Flask](#backend-flask)
5. [Frontend: vanilla JS ES modules](#frontend-vanilla-js-es-modules)
6. [The gateway layer (agent brain)](#the-gateway-layer-agent-brain)
7. [The provider system (LLM / STT / TTS)](#the-provider-system-llm--stt--tts)
8. [How to add a new provider](#how-to-add-a-new-provider)
9. [The plugin system](#the-plugin-system)
10. [The canvas page system](#the-canvas-page-system)
11. [Faces](#faces)
12. [Profiles](#profiles)
13. [Configuration](#configuration)
14. [Tests](#tests)

---

## The one-paragraph version

OpenVoiceUI is a Python **Flask** server in `app/` plus a **vanilla-JavaScript ES-module**
frontend in `web/` (no build step, no framework). The Flask server owns HTTP/WebSocket
endpoints, TTS synthesis, canvas page storage, profiles, plugins, and the connection to the
**agent gateway**. The frontend owns the microphone, speech recognition, the animated face,
the canvas iframe, the music player, and the settings/admin UI. The agent runs in its own
`agent/` container next to the app: `docker compose up --build` starts it, the bridge in
`agent/bridge.py` talks to a command-line agent inside tmux, and the bundled
`plugins/tmux-agent/` gateway connects a voice turn to that bridge. Every other agent
framework is an add-on plugin folder. The LLM choice belongs to the agent runtime, not to
the Flask app.

---

## Runtime topology

```
  Browser
   |  microphone -> STT (Web Speech API in-browser, or a server STT provider)
   |
   |  POST /api/conversation            (SSE stream of tokens + events)
   |  POST /api/tts/generate            (audio bytes back)
   |  GET  /pages/<page>.html           (canvas pages, rendered in an iframe)
   v
  openvoiceui container  (default port 5001)
   |    python3 -m app.main -> app.factory.create_app()
   |    app/main.py registers the built-in blueprints, then loads plugins
   |
   |  app/talk/gateway_manager.py -> stream_to_queue(...)
   v
  Gateway plugin  (default: plugins/tmux-agent/gateway.py)
   |
   |  HTTP / WebSocket to the agent bridge on the agent container
   v
  agent container
   |    agent/bridge.py -> tmux session running AGENT_CLI
   v
  Whatever model that CLI is configured to use
```

Every other agent framework is also a gateway plugin in its own folder: OpenClaw under
`plugins/openclaw/`, Hermes under `plugins/hermes-agent/`, and an OpenRouter or any
OpenAI-compatible endpoint under `plugins/openrouter/`. Each add-on has its own manifest,
documentation and enablement steps. OpenClaw also ships a separate compose file,
`plugins/openclaw/compose.yml`; its requirements are in
[`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md). Hermes has
its own page in [`plugins/hermes-agent/README.md`](../../plugins/hermes-agent/README.md).
OpenRouter is described by [`plugins/openrouter/plugin.json`](../../plugins/openrouter/plugin.json)
and [`plugins/README.md`](../../plugins/README.md).

Two things to internalise:

- **The LLM choice does not live in OpenVoiceUI.** It lives in the agent runtime behind the
  gateway. See [The gateway layer](#the-gateway-layer-agent-brain).
- **Speech in and speech out are separate paths.** STT usually happens in the browser;
  TTS always happens on the server (so API keys stay server-side).

---

## Repository layout

```
app/                    Python package for the Flask server
  main.py               Start here: python3 -m app.main. Loads .env, builds the
                        app, registers built-in blueprints, loads plugins
  factory.py            create_app() Flask factory: CORS, Limiter, Sock,
                        ProxyFix, upload limits, auth gate, security headers.
                        Returns (app, sock)
  talk/                 A voice turn: conversation route, gateways, TTS, STT
                        providers, tools, vision, transcripts, prompts, voices
  pages/                Canvas pages, versions, styles, faces, icons, themes
  people/               Sign-in, identity, onboarding, profiles + routes
  files/                Paths, uploads and static files, workspace, db pool
  keys/                 Credential vault, key page, durable keys
  connect/              Connectors and MCP
  plugins/              Plugin loading, routes, registry, extensions
  safety/               Access-log redaction, CSP, rate limits, public address
  admin/                Admin API, service catalog, health, reports, updates
  config/               YAML/JSON configuration + loader with env overrides
  talk/prompts/         Agent system prompt files (hot-reloaded)
web/                    Vanilla ES-module frontend (no bundler)
  index.html            Thin shell that loads web/main.js as a module
  main.js               Application entry point and live runtime wiring
  core/                 Framework-free primitives (EventBus, EventBridge, ...)
  shell/                Bridges and orchestrator between adapters and UI
  talk/                 Browser STT/TTS and the gateway-backed adapter
  face/                 Built-in faces and face manifest
  ui/                   UI surfaces: app shell, settings, face, themes
  start/                Canvas pages shipped with the product
  shared/               Shared page modules seeded into canvas-pages/_shared/
  static/               Static assets (icons, favicon, service worker)
  styles/               Base, dark theme, face and Pi styles
  admin/                Admin panel page
agent/                  The built-in agent container
  Dockerfile            Image for the agent service
  entrypoint.sh         Links bundled skills, prepares the CLI, starts bridge
  bridge.py             Bridge between OpenVoiceUI and the tmux session
  say                   Small helper the agent calls to speak in the app
  clis/                 CLI launch/config definitions (claude.json)
  skills/               Bundled agent skills
  AGENT.md              Instructions for an agent working in this container
plugins/                Optional pieces, one folder per plugin
  tmux-agent/           Bundled default gateway to the built-in agent
  openclaw/             OpenClaw gateway add-on (+ compose.yml, REQUIREMENTS.md)
  hermes-agent/         Hermes gateway add-on
  openrouter/           OpenRouter/OpenAI-compatible gateway add-on
  example-gateway/      Small echo gateway for tests and development
  README.md             Plugin and gateway authoring guide
  <name>/               One plugin: plugin.json, code, pages, web, tests
install/                Non-Docker install scripts (server, skills installer)
pinokio/                Pinokio launcher scripts
tools/                  Developer tools
tests/                  pytest suite and JS tests
docs/                   Long-form documentation site sources
compose.yml             Docker Compose stack: agent, openvoiceui, supertonic
Dockerfile              Image for the openvoiceui service
requirements.txt        Python dependencies
.env.example            Every supported setting, with comments
package.json            Frontend/test tooling metadata
README.md  LICENSE
```

Runtime data is gitignored and created on first start under `runtime/` (canvas pages,
uploads, music, transcripts, usage database, manifest, and other working files). In Docker
Compose it lives in named volumes; see [installation.md](../getting-started/installation.md).
Every runtime path is defined once in `app/files/paths.py`.

---

## Backend: Flask

### Entry point and factory

`python3 -m app.main` starts `app/main.py`. It loads `.env` from the repository root, then
calls the factory:

```python
from app.factory import create_app
app, sock = create_app()
```

`app/factory.py::create_app()` builds the Flask app and initialises CORS,
`flask_limiter`, `flask_sock` (WebSockets), `ProxyFix`, the 100 MB upload limit, the
optional Clerk auth gate, security headers and origin checks. It returns the
`(app, sock)` tuple. The Flask-Sock instance is stored at `app.extensions['ovu_sock']`
so plugins can register sockets without importing the entry point.

`app/main.py` then registers the built-in blueprints, runs provider autodiscovery, loads
plugins and extensions, and starts the startup sync jobs:

```python
from app.talk.providers.registry import registry as _provider_registry
_provider_registry.autodiscover()

from app.plugins.plugins import load_plugins
load_plugins(app, sock=sock, include_bundled=True)

from app.plugins.extensions import load_extensions
load_extensions(app)
```

Order matters: plugins register their own blueprints and sockets, so they load after the
built-in blueprints. `include_bundled=True` loads folders from `plugins/` as well as any
plugins installed under `PLUGIN_DIR` (default `runtime/plugins/`).

### Where the blueprints live

One module per feature area. Each defines a `*_bp` blueprint that `app/main.py` registers.
The main areas are:

| Module | Responsibility |
|---|---|
| `app/admin/admin.py` | Admin API: agent config, server stats, panel data |
| `app/admin/services.py` | Admin-only Service Catalog aggregating gateway/STT/TTS/provider config |
| `app/admin/health.py` | `/health/live` and `/health/ready` probes |
| `app/admin/report_issue.py` | User-submitted bug/feedback reports |
| `app/admin/update_manager.py` | Update checking and controlled self-update |
| `app/talk/conversation.py` | Main `/api/conversation` turn endpoint plus `/api/tts/*` |
| `app/talk/chat.py` | Lightweight text completion endpoint used by canvas pages |
| `app/talk/tools.py` | Voice Agent Tool Bus: `/api/tools/*` |
| `app/talk/vision.py` | Camera / vision / face recognition |
| `app/talk/` (`transcripts.py`) | Listen-mode transcript storage |
| `app/talk/instructions.py` | Live editor for agent instruction files |
| `app/talk/greetings.py` | Greetings read/write (`app/talk/greetings.json`) |
| `app/talk/own_words_routes.py` | Assistant wording and facts |
| `app/talk/voice_tool.py` | Voices exposed as an agent tool |
| `app/talk/message_classifier.py` | Classifies an incoming message before dispatch |
| `app/pages/canvas.py` | Canvas pages, manifest, context, page serving |
| `app/pages/canvas_versioning.py` | Automatic version history for canvas pages |
| `app/pages/canvas_styles.py` | Canvas design-system (style) store + renderer |
| `app/pages/canvas_styles_routes.py` | Canvas style picker API |
| `app/pages/custom_faces.py` | Custom face HTML pages stored in `runtime/faces/` |
| `app/pages/icons.py` | Icon library + AI icon generation |
| `app/pages/theme.py` | Server-side theme persistence |
| `app/pages/pi.py` | Raspberry-Pi-optimised page serving |
| `app/pages/default_pages.py` | Seeds shipped canvas pages into the runtime folder |
| `app/pages/canvas_shared.py` | Seeds shared canvas modules into the runtime folder |
| `app/people/profiles_routes.py` | Agent profile CRUD + activation |
| `app/people/identity_routes.py` | Resolved identity for the logged-in user |
| `app/people/onboarding.py` | Onboarding state read/write |
| `app/keys/vault_routes.py` | Credential vault: keys, OAuth flows, sync, connection tests |
| `app/keys/key_page.py` | Owner key-entry page and its host gate |
| `app/connect/mcp_connectors.py` | MCP connector endpoints and proxy |
| `app/connect/custom_connectors_routes.py` | Owner-created connectors |
| `app/plugins/plugins_routes.py` | Plugin management API: list / install / assets / config |
| `app/plugins/registry.py` | Pinokio registry check-in endpoint |
| `app/files/workspace.py` | Read-only browser over the agent workspace directory |
| `app/files/static_files.py` | Static asset and upload serving |
| `plugins/music/music.py` | Music library, playlists, playback state |
| `plugins/music/suno.py` | Suno song generation |
| `plugins/music/albums.py` | Music albums |
| `plugins/music/audio_clips.py` | Audio clip creation |
| `plugins/music/airadio_bridge.py` | Bridge to an external AI-radio service |
| `plugins/images/fal.py` | fal.ai image-generation proxy (keeps the key server-side) |
| `plugins/images/image_gen.py` | Image-generation proxy (Gemini / Imagen / HuggingFace) |
| `plugins/images/grid_gen.py` | Grid image-generation endpoints |
| `plugins/voice-elevenlabs/elevenlabs_hybrid.py` | ElevenLabs Conversational + gateway hybrid bridge |
| `plugins/browser/browse.py` | Proxy to the co-browsing service |
| `plugins/business/biz_routes.py` | Business plugin routes |
| `plugins/maps/maps.py` | Maps config + server-side directions proxy |
| `plugins/stories/story.py` | Story engine scene generation |
| `plugins/chatgpt-import/chatgpt_import.py` | Import a ChatGPT data export |
| `plugins/teleprompter/teleprompter.py` | Teleprompter plugin routes |
| `plugins/terminal/terminal_sandbox.py` | Terminal sandbox websocket handling |
| `plugins/jamflow/routes/jamflow.py` | JamFlow board and helper API |
| `plugins/booking/routes/booking.py` | Booking plugin API |

Plugin modules are registered from their `plugin.json`; see
[The plugin system](#the-plugin-system). Plugin folders can add routes, sockets, pages,
faces, profiles or lore without touching core files.

### The service layer

The backend logic that used to sit in a separate service folder now lives inside the `app/`
subpackages, next to the routes that use it:

| Module | Responsibility |
|---|---|
| `app/talk/gateway_manager.py` | `GatewayManager` singleton: discovers plugin gateways, routes `stream_to_queue()`, `ask()`, `send_steer()`, `list_gateways()` |
| `app/talk/gateways/base.py` | `GatewayBase` — the abstract contract every gateway implements |
| `app/talk/gateway.py` | Backwards-compatibility shim re-exporting gateway helpers |
| `app/talk/tts.py` | Unified TTS service — single entry point for speech generation |
| `app/talk/tts_fallback.py` | Loads the TTS fallback chain + voice-gender map from `app/config/tts-fallback.json` |
| `app/talk/speech_normalizer.py` | Cleans agent text before TTS, rules from `app/config/speech_normalization.yaml` |
| `app/talk/ai_providers.py` | Loads the LLM provider catalog from `app/config/ai-providers.json` |
| `app/plugins/plugins.py` | Plugin discovery, install/uninstall/update, and `load_plugins(app)` |
| `app/plugins/extensions.py` | External extensions under `OVU_EXT_DIR` |
| `app/pages/canvas_styles.py` | Per-install canvas design-system store + renderer |
| `app/pages/canvas_versioning.py` | Automatic version history for canvas pages |
| `app/files/paths.py` | Canonical path constants — **always import paths from here** |
| `app/people/auth.py` | Clerk JWT verification (Bearer header or `__session` cookie); optional |
| `app/people/identity.py` | Maps an authenticated user to an identity injected as context |
| `app/keys/vault.py` | Credential vault — single source of truth for API keys and OAuth tokens |
| `app/files/db_pool.py` | SQLite connection pool with WAL enabled |
| `app/pages/ui_state.py` | Writes agent-facing UI state to a durable workspace markdown file |
| `app/talk/memory_client.py` | Read access to the agent's memory/search store |
| `app/talk/push_turn_hold.py` | Coordinates a turn held open while the agent prepares a reply |
| `app/talk/proactive_push.py` | Pushes agent messages that arrive after a turn went quiet |
| `app/talk/voice_clone.py` | Voice-cloning helpers and local voice catalog |
| `app/talk/tool_jobs.py` | Background jobs for the voice tool bus |
| `app/files/upload_gate.py` | Upload authorization and access checks |
| `app/files/upload_links.py` | Signed upload links (CLI and server helpers) |
| `app/files/safe_open.py` | No-follow file reads anchored to a directory |
| `app/files/own_files.py` | Per-owner file access helpers |
| `app/safety/access_log_redact.py` | Redacts media signatures before the access log |
| `app/safety/csp.py` | Builds the Content-Security-Policy from configured sources |
| `app/safety/rate_limits.py` | Shared rate-limit helpers |
| `app/connect/connectors.py` | Connector catalog and credential wiring |
| `app/connect/custom_connectors.py` | Owner-created custom connectors |
| `app/connect/live_connections.py` | Live connection registry for plugins |
| `app/connect/mcp_connectors_proxy.py` | MCP connector proxy |

Gateway-specific compatibility helpers live with their add-on, not in core: the OpenClaw
add-on keeps its version/protocol helpers and event matchers in `plugins/openclaw/compat.py`.

### Path constants

Every runtime path is defined once in `app/files/paths.py`. Do not hardcode paths.

```python
from app.files.paths import (
    APP_ROOT, RUNTIME_DIR, UPLOADS_DIR, CANVAS_PAGES_DIR,
    CANVAS_MANIFEST_PATH, MUSIC_DIR, TRANSCRIPTS_DIR, DB_PATH,
    WORKSPACE_DIR, SOUNDS_DIR, STATIC_DIR, DEFAULT_PAGES_DIR,
)
```

Several are env-overridable (`CANVAS_PAGES_DIR`, `OVUI_DB_PATH`, `WORKSPACE_DIR`) so a
container deployment can bind-mount them. `PLUGIN_DIR`, `BUNDLED_PLUGIN_DIR` and
`PLUGIN_CATALOG_DIR` follow the same rule.

---

## Frontend: vanilla JS ES modules

There is **no build step and no framework**. `web/index.html` is a thin shell that loads a
few global scripts and then a single module entry point:

```html
<script type="module" src="./main.js"></script>
```

`web/main.js` imports `AppShell.inject()` to build the DOM, starts the update checker, wires
bridges, and contains the bulk of the live application wiring (voice loop, streaming
response handling, agent tag dispatch). It is large by design — it is the shell's runtime.

### `web/` layout

```
web/
  index.html            Thin page shell; loads main.js as a module
  main.js               Application entry point and runtime wiring
  core/                 Framework-free primitives
    EventBus.js           Pub/sub: on/off/once/emit. The cross-component contract.
    EventBridge.js        The adapter <-> shell boundary (AgentEvents / AgentActions)
    VoiceSession.js       Voice session state machine
    EmotionEngine.js      Maps agent signals to face moods
    Config.js             Frontend config access
    constants.js          Shared constants
    appControl.js         App-level control helpers
    canvasFrame.js        Canvas iframe messaging helpers
    characterMoves.js     Character animation primitives
    ownVoice.js           Own-voice playback helpers
    pushChannel.js        Push-channel socket client
    safeRedirect.js       Safe redirect helper
    uploadsMediaRecover.js Media recovery for uploads
  shell/                Bridges that connect an active adapter to UI subsystems
    orchestrator.js       AgentOrchestrator: register adapters, switch modes, show/hide UI
                          based on the adapter's declared capabilities
    adapter-registry.js   Adapter ID -> module path map + cached dynamic import
    canvas-bridge.js      Canvas show/update commands
    face-bridge.js        Face mood/lifecycle
    tool-bridge.js        Tool-bus events
    transcript-bridge.js  Transcript + action console
    waveform-bridge.js    Audio visualiser feed
    camera-bridge.js      Camera/vision
    caller-bridge.js      Phone-filter audio effect
    profile-discovery.js  Profile listing/selection
  talk/                 Browser STT/TTS and the gateway-backed adapter
    ClawdBotAdapter.js    Default adapter (gateway-backed)
    WebSpeechSTT.js       Web Speech API STT + WakeWordDetector
    GroqSTT.js, DeepgramSTT.js, DeepgramStreamingSTT.js, ExternalSTT.js
    TTSPlayer.js          Audio playback of server-generated speech
    tts/                  Browser-side TTS provider wrappers (BaseTTSProvider.js,
                          SupertonicProvider.js, HumeProvider.js, index.js)
  face/                 Face implementations
    BaseFace.js           Abstract base (init / setMood / destroy), VALID_MOODS
    EyeFace.js            Animated eyes
    HaloSmokeFace.js      Reactive halo/smoke orb
    MascotFullFace.js     Full mascot face
    MonitorHeadFace.js    Monitor-head face
    FaceBench.js          Face testing bench
    manifest.json         Face registry: id, name, module path, preview, moods, features
  ui/                   UI surfaces
    AppShell.js           inject() — builds the application DOM
    SessionControl.js, ProfileSwitcher.js, UpdateBanner.js
    CharacterOverVideo.js Character overlay during video
    face/                 FaceRenderer.js, FacePicker.js, CustomFaceLoader.js
    settings/             SettingsPanel.js/.css, TTSVoicePreview.js, PlaylistEditor.js
    themes/               ThemeManager.js
    visualizers/          BaseVisualizer.js, PartyFXVisualizer.js/.css
    connectors/           ConnectorsMenu.js, CreateConnector.js, FindApp.js, KeyPage.js
  start/                Canvas pages shipped with the product
  shared/               Shared modules for canvas pages
  static/               favicon, web manifest, service worker, install page
  styles/               base.css, theme-dark.css, face.css, pi-overrides.css
  admin/index.html      Admin panel page
```

### The two frontend contracts

**EventBus** (`web/core/EventBus.js`) is the intra-frontend pub/sub:

```js
import { eventBus } from './core/EventBus.js';
const unsub = eventBus.on('tts:start', (data) => { /* ... */ });
eventBus.emit('face:mood', { mood: 'thinking' });
```

**EventBridge** (`web/core/EventBridge.js`) is the boundary between an *adapter* and the
shell. Adapters talk to the outside world **only** through the bridge — they never touch
the DOM directly. The rules are stated at the top of
[`docs/examples/_template.js`](../examples/_template.js):

1. Communicate with the outside world only through the bridge.
2. Manage your own audio, WebSocket, and SDK internally.
3. Release all resources in `destroy()`.
4. Never import from another adapter.

### Adapters and capabilities

An adapter declares a `capabilities` array. `web/shell/orchestrator.js` maps capabilities
to UI element IDs (`CAPABILITY_UI_MAP`) and shows/hides controls accordingly, then connects
only the bridges that adapter supports. Adding an adapter:

1. Copy `docs/examples/_template.js` to a new module under `web/talk/`.
2. Implement `init`, `start`, `stop`, `destroy` and declare `capabilities`.
3. Add an entry to `ADAPTER_PATHS` in `web/shell/adapter-registry.js`.
4. Create a profile in `app/people/profiles/` with `"adapter": "my-adapter"`.

Voice adapter add-ons ship their own browser modules in their plugin folder, for example
`plugins/voice-elevenlabs/web/elevenlabs-hybrid.js`, `plugins/voice-hume/web/hume-evi.js`
and `plugins/voice-xai/web/xai-realtime.js`.

---

## The gateway layer (agent brain)

A **gateway** is the connection to whatever actually runs the agent. `GatewayBase`
(`app/talk/gateways/base.py`) is the contract:

```python
class GatewayBase:
    gateway_id: str = "unnamed"
    persistent: bool = False          # True = you hold a live connection

    def is_configured(self) -> bool: ...
    def stream_to_queue(self, event_queue, message, session_key,
                        captured_actions=None, **kwargs) -> None: ...
    def is_healthy(self) -> bool: ...
    def check_health(self) -> tuple: ...
    def get_config_schema(self) -> dict: ...
    def configure(self, partial: dict) -> dict: ...
    def restart_scope(self) -> str: ...
    def shutdown(self) -> None: ...
```

`stream_to_queue()` is the hot path: it pushes event dicts (streaming text chunks,
`text_done`, `error`, tool/action events) into a `queue.Queue` that the conversation route
drains into the browser's SSE stream. The event protocol is documented at the top of
`app/talk/gateways/base.py`.

`app/talk/gateway_manager.py` holds the singleton:

```python
from app.talk.gateway_manager import gateway_manager

gateway_manager.stream_to_queue(event_queue, message, session_key,
                                captured_actions, gateway_id='tmux-agent')
response = gateway_manager.ask('my-gateway', 'Summarise this: ...', session_key)
```

The default gateway is `tmux-agent`, provided by the bundled
`plugins/tmux-agent/` plugin, which reaches the bridge in the `agent` container. A profile
can name a different gateway with `adapter_config.gateway_id`; if it names none, the
manager uses `AGENT_GATEWAY` from the environment, else `tmux-agent`. An uninstalled or
unconfigured gateway reports an error; it does not silently answer through another one.

Every agent framework is an add-on plugin folder with `"provides": "gateway"` in its
`plugin.json`:

- **tmux agent** — `plugins/tmux-agent/` (bundled default; see
  [agent-in-tmux.md](agent-in-tmux.md))
- **OpenClaw** — `plugins/openclaw/` (see
  [`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md) and
  `plugins/openclaw/compose.yml`)
- **Hermes** — `plugins/hermes-agent/` (see
  [`plugins/hermes-agent/README.md`](../../plugins/hermes-agent/README.md))
- **OpenRouter** — `plugins/openrouter/` (see
  [`plugins/openrouter/plugin.json`](../../plugins/openrouter/plugin.json))
- **Example gateway** — `plugins/example-gateway/` (offline echo gateway for tests and
  development)

A framework add-on is only active when its folder is installed and its required settings
are present.

**Because the gateway owns the agent, the LLM choice is not OpenVoiceUI's concern.** See
[`app/talk/providers/llm/DEPRECATED.md`](../../app/talk/providers/llm/DEPRECATED.md) —
the `app/talk/providers/llm/` package has no production call sites and exists only for
registry stability. The provider *catalog* the admin panel renders is
`app/config/ai-providers.json` via `app/talk/ai_providers.py`.

---

## The provider system (LLM / STT / TTS)

Two related mechanisms exist. Know which one you are touching.

### 1. `app/talk/providers/` — the ABC + registry pattern

`app/talk/providers/base.py` defines the common contract:

```python
class BaseProvider(ABC):
    def __init__(self, config: Dict[str, Any] = None): ...
    @abstractmethod
    def is_available(self) -> bool: ...
    @abstractmethod
    def get_info(self) -> Dict[str, Any]: ...   # must include 'name' and 'status'
    def get_config(self, key, default=None): ...
```

plus `ProviderError`, `ProviderUnavailableError`, `ProviderGenerationError`.

Per-type abstract subclasses add the real work method:

| Type | Base class | Required method | Result type |
|---|---|---|---|
| LLM | `app/talk/providers/llm/base.py::LLMProvider` | `generate()`, `generate_stream()` | `LLMResponse` |
| STT | `app/talk/providers/stt/base.py::STTProvider` | `transcribe(audio_data, language=None, **kw)` | `TranscriptionResult` |
| TTS | `app/talk/providers/tts/base.py::TTSProvider` | `generate_speech(text, **kw)`, `list_voices()` | `bytes` / `list[str]` |

`app/talk/providers/registry.py` is the singleton registry:

```python
from app.talk.providers.registry import registry, ProviderType

registry.register(ProviderType.STT, 'whisper', WhisperProvider)
stt = registry.get_provider(ProviderType.STT)            # configured default
stt = registry.get_provider(ProviderType.STT, 'whisper') # explicit
registry.list_providers(ProviderType.STT)                # metadata, sorted by priority
```

Convenience wrappers exist: `get_llm_provider()`, `get_tts_provider()`, `get_stt_provider()`.

**Auto-discovery.** `registry.autodiscover()` reads `app/config/providers.yaml`, imports
every module listed under each type's `modules:` key (so their `register()` calls fire),
and caches the YAML so `get_provider()` can merge config. `${ENV_VAR}` placeholders in the
YAML are resolved from the environment at build time via `_resolve_env_vars()`. Config
merge order is: static config passed to `register()`, then YAML config on top.

**What is actually load-bearing today:** the `stt:` section. `app/main.py` calls
`autodiscover()` at startup so the Service Catalog reads STT ids from the same registry
`/api/stt/*` uses. The `llm:` section is deprecated (see above) and the `tts:` section is
informational — live TTS runs through `app/talk/voices/`. This is documented in the header
of `app/config/providers.yaml` itself; trust that header over any other summary.

### 2. `app/talk/voices/` — the canonical TTS implementations

Live speech synthesis uses this package, not `app/talk/providers/tts/`. (The latter are
thin adapter wrappers that exist so the registry and its tests have TTS entries.)

```python
from app.talk.voices import get_provider, list_providers, invalidate

provider = get_provider()            # configured default_provider
provider = get_provider('supertonic')
audio = provider.generate_speech("Hello world", voice='M1')   # -> bytes
```

Structure:

- `app/talk/voices/base_provider.py` — `TTSProvider` ABC with three abstract methods
  (`generate_speech`, `list_voices`, `get_info`) plus concrete helpers
  (`is_available`, `validate_text`, `validate_voice`, `get_default_voice`), the
  `TTSVoice` / `TTSProviderInfo` dataclasses, and the error hierarchy
  (`TTSProviderError`, `TTSGenerationError`, `TTSConfigurationError`,
  `TTSVoiceNotFoundError`).
- `app/talk/voices/__init__.py` — the `_PROVIDERS` id-to-class dict, plus a
  process-lifetime instance cache and an mtime-checked config cache. `invalidate()`
  drops both when config is rewritten.
- `app/talk/voices/providers_config.json` — the catalog: display name, cost, quality,
  latency, features, `requires_api_key`, languages, notes, `status`, and the
  `default_provider` key.
- One `*_provider.py` per backend: `elevenlabs_provider.py`, `grok_provider.py`,
  `groq_provider.py`, `hume_provider.py`, `qwen3_provider.py`, `qwen3_gpu_provider.py`,
  `qwen3_local_provider.py`, `qwen3_mlx_provider.py`, `resemble_provider.py`,
  `supertonic_provider.py`.

`list_providers(probe=False)` builds metadata from the config catalog **without**
instantiating anything or calling a vendor API — that is the health/readiness path.
`probe=True` instantiates and calls `get_info()` for live detail; use it only for
admin/UI endpoints. Never make a health probe hit a third-party API.

Above this sits `app/talk/tts.py` (unified entry point) and `app/talk/tts_fallback.py`
(fallback chain and voice-gender map from `app/config/tts-fallback.json`), with
`app/talk/speech_normalizer.py` cleaning text before synthesis.

---

## How to add a new provider

### Adding a TTS provider (most common)

1. **Implement it** as `app/talk/voices/<name>_provider.py`:

   ```python
   from .base_provider import TTSProvider, TTSGenerationError

   class MyProvider(TTSProvider):
       def __init__(self):
           self._api_key = os.getenv("MYPROVIDER_API_KEY")
           self._status = "active" if self._api_key else "inactive"

       def generate_speech(self, text: str, **kwargs) -> bytes:
           self.validate_text(text)
           voice = kwargs.get("voice") or self.get_default_voice()
           try:
               return call_my_api(text, voice)     # -> raw WAV/MP3 bytes
           except Exception as e:
               raise TTSGenerationError("myprovider", str(e))

       def list_voices(self) -> list[str]:
           return ["voice-a", "voice-b"]

       def get_info(self) -> dict:
           return {
               "name": "My Provider",
               "status": self._status,
               "description": "One-line description",
               "capabilities": {
                   "streaming": False, "ssml": False,
                   "custom_voices": False, "languages": ["en"],
               },
           }
   ```

   Keep construction cheap. The instance is cached for the process lifetime and
   `get_info()` is called on catalog paths — do not open sockets in `__init__`.

2. **Register the class** in `app/talk/voices/__init__.py`: import it and add it to the
   `_PROVIDERS` dict (`'myprovider': MyProvider`) and to `__all__`.

3. **Add catalog metadata** to `app/talk/voices/providers_config.json` under `providers`:
   `name`, `provider_id`, `cost_per_minute`, `quality`, `latency`, `features`,
   `requires_api_key`, `status`, `description`, `languages`, `notes`.

4. **Declare env vars** in `.env.example` with a comment.

5. **Test it** in isolation — TTS providers are unit-testable without a gateway. See
   `tests/test_tts_providers_extended.py`.

6. Update the TTS provider table in `README.md`.

### Adding an STT provider

1. Create `app/talk/providers/stt/<name>_provider.py`, subclass
   `app/talk/providers/stt/base.py::STTProvider`, implement `transcribe()` returning a
   `TranscriptionResult`, and override `get_info()`.
2. At the bottom of the module, register it:

   ```python
   from app.talk.providers.registry import registry, ProviderType
   registry.register(ProviderType.STT, 'myprovider', MyProviderSTT)
   ```

3. Import the module from `app/talk/providers/stt/__init__.py` (with a `# noqa: F401`
   comment) so a plain package import also registers it.
4. Add the module path under `stt.modules` in `app/config/providers.yaml`, and a
   `stt.providers.myprovider` block with `name`, `priority`, and any
   `${ENV_VAR}` placeholders you need.
5. Add env vars to `.env.example`.

If the recognition runs in the browser instead of on the server, add a module under
`web/talk/` following the shape of `web/talk/WebSpeechSTT.js` (which exports both
the STT class and a matching `WakeWordDetector`).

### Adding an LLM

Do **not** add it under `app/talk/providers/llm/`. LLM routing belongs to the agent runtime
behind the gateway. Either:

- add the model to `app/config/ai-providers.json` so it appears in the admin catalog and let
  the active gateway's `configure()` route it, or
- write a [gateway plugin](#gateway-plugins) that talks to your backend directly.

---

## The plugin system

Plugins are folders under `plugins/` (bundled) or `PLUGIN_DIR` (installed at runtime, default
`runtime/plugins/`). Each has a `plugin.json` manifest. Neither requires a rebuild — drop
the folder in and restart. There are two plugin flavours, loaded by different code.

### Gateway plugins

Loaded by `app/talk/gateway_manager.py::_load_plugins()`. Selected by
`"provides": "gateway"`.

```
plugins/<name>/
  plugin.json          {"id","name","version","provides":"gateway",
                        "gateway_class":"Gateway","requires_env":[...]}
  gateway.py           class Gateway(GatewayBase)
  README.md            optional add-on page
  requirements.txt     optional
```

The manager skips the plugin if any `requires_env` var is missing, imports `gateway.py`,
looks up `gateway_class` (default `"Gateway"`), verifies it subclasses `GatewayBase`,
instantiates it, and registers it under its `gateway_id`. Route traffic to it by setting
`"gateway_id": "my-gateway"` in a profile's `adapter_config`, or by setting
`AGENT_GATEWAY`.

`plugins/example-gateway/` is a working echo reference implementation, and
`plugins/README.md` documents the full event protocol. Each framework add-on has its own
folder and page: OpenClaw in `plugins/openclaw/`, Hermes in `plugins/hermes-agent/`,
OpenRouter in `plugins/openrouter/`.

### Feature plugins (pages, routes, faces, profiles, lore)

Loaded by `app/plugins/plugins.py::load_plugins(app, sock=None, include_bundled=False)`,
called from `app/main.py` after all built-in blueprints are registered. It scans the plugin
directories, reads each `plugin.json`, and:

1. **Routes** — for each entry in `routes[]`, it imports the module by file path. An
   entry with `blueprint` registers that object as a Flask blueprint (optionally with
   `url_prefix`); an entry with `register` calls that function with the app.
2. **Sockets** — each `sockets[]` entry with `module` and `register` calls the register
   function with the Flask-Sock instance.
3. **Pages** — for each entry in `pages[]` (`{file, title, icon}`), it copies the HTML into
   `CANVAS_PAGES_DIR` **only if the destination does not already exist** (never overwrites
   a user's edited page), then calls `app.pages.canvas.add_page_to_manifest(...)` so the
   page joins the canvas manifest.
4. **Faces and web assets** — if `faces[]` is present, it registers a static blueprint
   serving the plugin directory at `/plugins/<id>/`. The frontend fetches
   `/api/plugins/assets` on page load and injects the returned scripts and stylesheets.
5. **Profiles** — copies each `profiles[]` file into the runtime profiles dir if absent.
6. **Lore** — copies knowledge files declared under `lore` into the agent workspace (if
   writable) so the agent can read them, namespaced by plugin id.
7. **Connections** — registers plugin `connection` definitions with
   `app/connect/live_connections.py`.
8. Stores the manifest in the in-memory `_registry` that `app/plugins/plugins_routes.py`
   serves.

Manifest fields observed in the shipped plugins: `id`, `name`, `version`, `description`,
`author`, `type`, `license`, `requires`, `repository`, `install`, `pages`, `routes`,
`sockets`, `faces`, `profiles`, `lore`, `requires_env`, `credentials`, `lifecycle`,
`app_hooks`, `connection`.

`app/plugins/plugins.py` also handles install/uninstall/update from a local catalog
directory (`PLUGIN_CATALOG_DIR`, default `plugin-catalog/` beside the app) or a remote
registry, and can run lifecycle hooks for plugins that need host-side provisioning.

**A plugin page becomes a canvas page** by the copy-plus-manifest step in (3) — after that
it is an ordinary canvas page, served at `/pages/<name>.html`, listed in the manifest, and
addressable by the agent.

---

## The canvas page system

Canvas pages are plain HTML files rendered in an iframe inside the shell. They are the
"show" half of OpenVoiceUI.

- **Storage:** `CANVAS_PAGES_DIR` (default `runtime/canvas-pages/`, env-overridable).
  Pages shipped with the product live in `web/start/`.
- **Serving:** `GET /pages/<path>` (`app/pages/canvas.py`). Path traversal is blocked by
  the canvas path guard. Related routes serve `/images/<path>`, `/canvas-data/<filename>`,
  and proxy an external URL or dev server.
- **Creation:** `POST /api/canvas/pages`; `POST /api/canvas/update`;
  `POST /api/canvas/show` to display one.
- **Versioning:** `app/pages/canvas_versioning.py` snapshots previous content into a
  versions subdirectory on every write regardless of source, exposed via
  `/api/canvas/versions/<page_id>` (list, preview, restore).
- **Page data:** `GET/POST /api/canvas/data/<filename>` gives a page server-side JSON
  persistence, with a merge that preserves existing values.
- **Styles:** `app/pages/canvas_styles.py` + `app/pages/canvas_styles_routes.py` implement a
  design-system picker; presets live in `app/pages/styles/`, and a page records the style it
  was authored under.
- **Shared modules:** `app/pages/canvas_shared.py` seeds `web/shared/` into
  `canvas-pages/_shared/` so pages can import shared helpers from `/pages/_shared/<file>`.

### `canvas-manifest.json`

`CANVAS_MANIFEST_PATH` (`runtime/canvas-manifest.json`) is the index of every page. Shape:

```json
{
  "version": 1,
  "last_updated": "...",
  "categories": { "<category>": { "name": "...", "icon": "...", "color": "...", "pages": ["id"] } },
  "pages": {
    "<page-id>": {
      "filename": "page-id.html",
      "display_name": "Page Id",
      "description": "",
      "category": "tools",
      "tags": [],
      "created": "...", "modified": "...",
      "starred": false,
      "is_public": false,
      "is_locked": false,
      "voice_aliases": ["..."],
      "access_count": 0,
      "icon": "...", "style": "..."
    }
  },
  "uncategorized": [],
  "recently_viewed": [],
  "user_custom_order": null
}
```

Key functions in `app/pages/canvas.py`:

| Function | Purpose |
|---|---|
| `load_canvas_manifest()` | mtime-cached load; returns a deep copy so callers can mutate freely |
| `save_canvas_manifest()` | direct write (bind-mounted files do not support atomic rename) |
| `add_page_to_manifest()` | register or refresh one page; preserves user-customised fields |
| `sync_canvas_manifest()` | reconcile the manifest against files on disk |
| `suggest_category()` | keyword-based category inference |
| `generate_voice_aliases()` | spoken names the agent can use to open the page |
| `extract_page_icon()` | reads the canonical icon from a meta tag in the page HTML |
| `track_page_access()` | bumps `access_count` / recently-viewed |
| `get_canvas_context()` | builds the canvas description injected into the agent's context |

The manifest is protected by `_manifest_lock`; hold it when a load-modify-save must be
atomic. The page HTML is the source of truth for the icon.

### Agent tags

The agent triggers UI behaviour by emitting bracket tags in its text
(`[CANVAS:page-id]`, `[MOOD:happy]`, `[MUSIC_PLAY]`, `[SOUND:name]`, ...). The frontend
extracts and strips them before display, then dispatches the action. There is also a
structured `[CANVAS_ACTION:{...}]` form for driving forms inside a canvas page, extracted
by brace-walking rather than regex because the payload nests. Full list:
[`docs/reference/agent-tags.md`](../reference/agent-tags.md).

---

## Faces

A face is the animated presence in the shell.

- `web/face/manifest.json` lists built-in faces: `id`, `name`, `description`, `module`
  path, `preview`, `moods`, `features`, `configurable`.
- `web/face/BaseFace.js` is the abstract base. Extend it and implement `init(container)`,
  `setMood(mood)`, and `destroy()`. `VALID_MOODS` is
  `neutral, happy, sad, angry, thinking, surprised, listening`. Faces emit `face:mood`,
  `face:ready`, and `face:changed` on the EventBus.
- Built-ins: `EyeFace.js` (animated eyes), `HaloSmokeFace.js` (audio-reactive orb),
  `MascotFullFace.js`, and `MonitorHeadFace.js`.
- `web/ui/face/` holds `FaceRenderer.js`, `FacePicker.js`, and `CustomFaceLoader.js`.
- Plugins can ship faces via the manifest `faces[]` array; their scripts and CSS are served
  from `/plugins/<id>/` and injected via `/api/plugins/assets`.
- Custom HTML faces live in `runtime/faces/` and are managed by `app/pages/custom_faces.py`.
  The starting template is in `web/face/` (the custom-face skill in
  `agent/skills/custom-faces/SKILL.md` describes the flow).

---

## Profiles

A profile is a JSON file describing one agent persona end to end: prompt, LLM settings,
voice, STT behaviour, context options, and which adapter/gateway to use.

- Files: `app/people/profiles/*.json`, validated against
  `app/people/profiles/schema.json`, managed by `app/people/profiles/manager.py`, exposed
  by `app/people/profiles_routes.py`.
- The active profile is recorded at `runtime/profiles/.active-profile`.
- Notable sections in `app/people/profiles/default.json`: `system_prompt`, `llm` (provider,
  model, parameters, queue mode), `voice` (`tts_provider`, `voice_id`, speed, sentence
  chunking), `stt` (provider, language, silence timeout, wake words, PTT), `context`.
- `adapter` selects the frontend adapter; `adapter_config.gateway_id` selects the backend
  gateway.

`app/talk/prompts/` holds system prompt files that are hot-reloaded — no restart needed.

---

## Configuration

Three layers, in increasing priority:

1. **`app/config/default.yaml`** — the defaults: `server.{host,port,debug,threaded}`,
   `gateway.{url,auth_token,session_key}`, `models.*`, `tts.provider`,
   `conversation.{max_history_messages,active_profile}`, `logging.level`, `features.*`.
2. **`app/config/flags.yaml`** — feature flags, readable via `config.flag('name')`.
3. **Environment variables** — loaded from `.env` by `app/main.py` at startup.

`app/config/loader.py` implements the override rules:

```python
from app.config.loader import config

config.get('server.port')      # 5001
config['tts.provider']
config.flag('use_blueprints')
```

- **Named overrides** (highest priority) via `_ENV_MAP`: `PORT`, `CLAWDBOT_GATEWAY_URL`,
  `CLAWDBOT_AUTH_TOKEN`, `GATEWAY_SESSION_KEY`, `GEMINI_MODEL`, `TTS_PROVIDER`,
  `USE_GROQ_TTS`, `MAX_HISTORY_MESSAGES`, `LOG_LEVEL`, `ENABLE_FTS`, `ENABLE_BRIEFING`,
  `ENABLE_HISTORY_RELOAD`, `OPENCLAW_WORKSPACE`. (`CLAWDBOT_*` and `OPENCLAW_WORKSPACE`
  are used by the OpenClaw add-on.)
- **Generic double-underscore override**: `SERVER__PORT=5002` sets `server.port`.
- **Feature flags**: `FEATURE_<FLAG_NAME_UPPER>=true|false`.

The built-in agent is configured in `.env` with `AGENT_CLI`, `AGENT_MODEL_URL`,
`AGENT_MODEL_KEY`, `AGENT_MODEL`, `AGENT_API_KEY`, `AGENT_COMMAND`,
`AGENT_BRIDGE_HOST_PORT`, `AGENT_GATEWAY`, `TMUX_AGENT_TURN_BUDGET_S` and
`TMUX_AGENT_WORD_IDLE_BUDGET_S`. Each framework add-on keeps its own settings in `.env`
when installed; see the add-on page.

Other config files:

| File | Purpose |
|---|---|
| `app/config/providers.yaml` | Provider registry autodiscovery + per-provider config (STT is the load-bearing section) |
| `app/config/ai-providers.json` | LLM provider catalog rendered by the admin panel |
| `app/config/tts-fallback.json` | TTS fallback chain + voice-gender map |
| `app/config/speech_normalization.yaml` | Text normalisation rules applied before TTS |
| `app/config/theme.json` | Theme defaults |
| `app/config/tools.yaml` | Agent tool catalog defaults |
| `app/config/app-directory.json` | App directory entries |
| `app/config/connectors-catalog.json` | Connector catalog |
| `app/talk/voices/providers_config.json` | TTS provider catalog + `default_provider` |

Every new environment variable must be added to `.env.example` with a comment.

---

## Tests

```bash
venv/bin/python3 -m pytest tests/ -q
```

`tests/pytest.ini` sets `testpaths = tests`. `tests/conftest.py` provides fixtures. Coverage
spans the app factory, config loader, routes (admin, canvas, conversation, music,
static), the provider base and registry, TTS providers, profiles, health, the db pool, the
speech normalizer, adapter discovery, and UI state.

Most subsystems are testable without a running gateway — TTS providers, config, the
registry, and route handlers in particular. Use `plugins/example-gateway/` when you need a
gateway that answers without any external service.

---

## Further reading

- [`docs/reference/architecture.md`](../reference/architecture.md) — request-flow-level
  reference including the agent tag system and the display pipeline
- [`docs/reference/agent-tags.md`](../reference/agent-tags.md) — full tag list
- [`docs/reference/api.md`](../reference/api.md) — HTTP API reference
- [`docs/extending/plugin-system.md`](../extending/plugin-system.md),
  [`building-canvas-pages.md`](../extending/building-canvas-pages.md),
  [`building-face-plugins.md`](../extending/building-face-plugins.md)
- [`docs/customization/tts-providers.md`](../customization/tts-providers.md),
  [`profiles.md`](../customization/profiles.md), [`themes.md`](../customization/themes.md)
- [`plugins/README.md`](../../plugins/README.md) — gateway plugin authoring guide
- [`docs/how-it-works/agent-in-tmux.md`](agent-in-tmux.md) — built-in agent container
- [`docs/SECURITY.md`](../SECURITY.md) — vulnerability reporting
