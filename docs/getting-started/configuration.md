---
sidebar_position: 2
title: Configuration
---

# Configuration

All configuration is managed through a single `.env` file in the project root. Copy the example file and fill in your values:

```bash
cp .env.example .env
```

Docker Compose, the CLI wizard, and the VPS setup all read from this file.

## Required Keys

To have a conversation you need a model for the agent and a server secret. The app itself starts without a model and says no model is connected yet.

### 1. Model for the built-in agent

The built-in agent runs in the `agent/` container and uses `AGENT_CLI` (default `claude`). Set its model endpoint, key, and model name in `.env`:

```bash
AGENT_CLI=claude
AGENT_MODEL_URL=https://api.z.ai/api/anthropic
AGENT_MODEL_KEY=your-model-api-key
AGENT_MODEL=glm-5.3-flash
```

`AGENT_MODEL_URL` is any Anthropic-compatible model service. Leave `AGENT_MODEL_KEY` blank if the service needs no key. If `AGENT_CLI=custom`, set `AGENT_COMMAND` to the command to run instead.

Other agent frameworks are add-on plugins, each with its own folder and page:

- **OpenClaw** -- `plugins/openclaw/` (see [`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md) and `plugins/openclaw/compose.yml`)
- **Hermes** -- `plugins/hermes-agent/` (see [`plugins/hermes-agent/README.md`](../../plugins/hermes-agent/README.md))
- **OpenRouter** -- `plugins/openrouter/` (see [`plugins/openrouter/plugin.json`](../../plugins/openrouter/plugin.json))

They keep their own settings in `.env` when installed; see each add-on page.

### 2. Server secret

```bash
SECRET_KEY=any-random-string-here
```

Generate one with `python3 -c "import secrets; print(secrets.token_hex(32))"`. If unset, a random key is generated per restart and sessions do not survive a restart.

When sign-in is on, agent callers also need `AGENT_API_KEY` (an OpenVoiceUI agent-auth key, generated with the same command). It is not a model provider key.

## Optional Keys by Category

### TTS (Text-to-Speech)

| Variable | Provider | Notes |
|----------|----------|-------|
| `GROQ_API_KEY` | Groq Orpheus | Fast, high quality, free tier. Also used for Whisper STT. |
| `USE_GROQ` | -- | Set to `true` to enable Groq integration. |
| `USE_GROQ_TTS` | -- | Set to `true` to enable Groq Orpheus as a TTS option. |
| `FAL_KEY` | Qwen3-TTS (fal.ai) | Voice cloning via fal.ai. |
| `ELEVENLABS_API_KEY` | ElevenLabs | Premium TTS with instant voice cloning and 29 languages. |
| `ELEVENLABS_VOICE_ID` | ElevenLabs | Default voice ID. Browse voices at [elevenlabs.io/app/voice-library](https://elevenlabs.io/app/voice-library). |
| `RESEMBLE_API_KEY` | Resemble AI | Chatterbox streaming TTS, cloned voices. |
| `RESEMBLE_VOICE_UUID` | Resemble AI | Default voice UUID. |
| `XAI_API_KEY` | xAI Grok | One key serves Grok TTS and Grok STT. |
| `HUME_API_KEY` | Hume EVI | Emotion-aware, expressive TTS. |
| `HUME_SECRET_KEY` | Hume EVI | Required alongside `HUME_API_KEY`. |
| `SUPERTONIC_API_URL` | Supertonic (local) | Override only if running Supertonic elsewhere. Ships with Docker Compose -- no config needed. |

Supertonic (local TTS) is included in the Docker Compose stack and works without any API key. It is the default fallback when no cloud TTS is configured.

### STT (Speech-to-Text)

| Variable | Notes |
|----------|-------|
| `STT_API_URL` | External STT service (any Whisper-compatible OpenAI-style endpoint). |
| `STT_API_KEY` | Optional Bearer token for the external STT service. |
| `STT_API_FORMAT` | `auto`, `openai`, or `whisper_asr`. |
| `STT_MODEL` | Model name sent to the external STT service. |
| `STT_LANGUAGE` | Language code for the external STT service. |
| `XAI_STT_LANGUAGE` | Language code for xAI streaming STT. |
| `DEEPGRAM_API_KEY` | Deepgram cloud streaming STT. |

Browser Web Speech API is the default STT and needs no setting.

### Music Generation

| Variable | Notes |
|----------|-------|
| `SUNO_API_KEY` | Enables AI music generation via Suno. |
| `SUNO_CALLBACK_URL` | Webhook URL for async generation results (e.g. `https://your-domain.com/api/suno/callback`). |
| `SUNO_WEBHOOK_SECRET` | Optional HMAC secret for webhook verification. |
| `SUNO_DEFAULT_MODEL` | Default Suno model; V6 names are the current ones. |

### Authentication (Clerk)

| Variable | Notes |
|----------|-------|
| `CLERK_PUBLISHABLE_KEY` | Enables Clerk login. Leave unset for open access (single-user installs). |
| `CANVAS_REQUIRE_AUTH` | Set to `true` to require login for canvas pages. |
| `ALLOWED_USER_IDS` | Comma-separated Clerk user IDs. Restricts access to specific users. Find your user ID in server logs after first login. |
| `ADMIN_USER_IDS` | Comma-separated Clerk user IDs allowed to use `/admin` and privileged APIs. Unset: nobody is admin while sign-in is on. |
| `UPLOAD_POST_AUTH` | How uploads without a session, agent key, or upload grant are handled when sign-in is on: `log` (default) stores and logs, `enforce` refuses. |
| `UPLOADS_AUTH_MODE` | `/uploads/` access when `CANVAS_REQUIRE_AUTH` is on: `shadow` (default; serve everything, log would-be denials to `uploads/.uploads-auth-shadow.jsonl`), `enforce` (require a Clerk session, a signed link, or the `X-Agent-Key` header), or `off`. Whatever the mode, the `GET /api/uploads` listing (Clerk session or `X-Agent-Key`) and the always-private areas `uploads/field-dock/` and `uploads/sms/` (plus `UPLOADS_PRIVATE_PREFIXES`) are always enforced. |
| `UPLOADS_PRIVATE_PREFIXES` | Extra always-private `uploads/` subfolders, comma-separated (e.g. `uploads/receipts/`, `uploads/leads/`). Enforced in every `UPLOADS_AUTH_MODE`. The built-in `uploads/field-dock/` and `uploads/sms/` cannot be removed. |
| `UPLOADS_SIGNING_KEY` | Secret for signed `/uploads/` links (`?exp=&sig=`, at least 16 chars; generate with `python3 -c "import secrets; print(secrets.token_hex(32))"`). Unset = signed links are not accepted. **Use a unique key per instance:** the signature covers only the path and expiry, so two instances sharing a key would accept each other's links for the same filename. Mint one with `python3 -m app.files.upload_links sign <file> --ttl 7d` (max 30 days). |

Without Clerk keys, the app runs open -- no login required. This is fine for single-user and local installs.

### Vision

| Variable | Notes |
|----------|-------|
| `GEMINI_API_KEY` | Enables screenshot and image analysis via Google Gemini. [Get key](https://aistudio.google.com/app/apikey). |
| `IMAGE_GEN_ALLOW_AGENT` | Set to `1` to allow `X-Agent-Key` callers on image generation routes. |
| `IMAGE_GEN_AGENT_ROUTE` | Text shown when an agent caller is refused on image generation routes. |

### Search

| Variable | Notes |
|----------|-------|
| `BRAVE_API_KEY` | Enables web search tool in the agent. Free tier: 2,000 queries/month. [Get key](https://brave.com/search/api/). Must also be set in the agent container's environment. |

### Built-in agent and gateways

| Variable | Notes |
|----------|-------|
| `AGENT_CLI` | Command line agent to run in the agent container (default `claude`). |
| `AGENT_COMMAND` | Custom command when `AGENT_CLI=custom`. |
| `CLAUDE_CODE_VERSION` | Optional pinned Claude Code version for the agent image build. |
| `AGENT_GATEWAY` | Default gateway id when a profile names none (default `tmux-agent`). Set to the id of an installed add-on gateway to make it the default. |
| `TMUX_AGENT_TURN_BUDGET_S` | Seconds before tmux-agent detaches and delivers the reply by push. |
| `TMUX_AGENT_WORD_IDLE_BUDGET_S` | Post-first-word silence budget in seconds before detaching. |
| `AGENT_BRIDGE_HOST_PORT` | Loopback-only host port for the agent bridge (default 18798). |

### Connectors

| Variable | Notes |
|----------|-------|
| `VAULT_KEK_PATH` | Path to the vault key-encryption key (32 random bytes as 64 hex digits). |
| `OWNER_KEY_ORIGIN` | Separate HTTPS address for the page where an owner types a connector key. |
| `CONNECTORS_TEST_VIEW` | Set to `1` to list every connector, marked as a test view. |

## Environment Variable Reference

Core server and built-in agent variables:

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `PORT` | No | `5001` | Server port. |
| `BIND_ADDRESS` | No | `127.0.0.1` | Address the app's port opens on. Set `0.0.0.0` to reach it from other machines (set up sign-in first). |
| `DOMAIN` | No | -- | Domain name (VPS/production installs). |
| `SECRET_KEY` | Recommended | Random per restart | Flask session secret. Generate with `python3 -c "import secrets; print(secrets.token_hex(32))"`. |
| `CANVAS_PAGES_DIR` | No | `runtime/canvas-pages/` | Where canvas HTML pages are stored. Docker: leave unset (uses volume mount). VPS: set to the path created by the deploy script. |
| `AGENT_CLI` | No | `claude` | Agent command run in the agent container. |
| `AGENT_COMMAND` | No | -- | Custom command when `AGENT_CLI=custom`. |
| `AGENT_MODEL_URL` | For a model | -- | Anthropic-compatible model service address. |
| `AGENT_MODEL_KEY` | No | -- | Key for the model service. |
| `AGENT_MODEL` | For a model | -- | Model name at the service. |
| `AGENT_API_KEY` | With sign-in | -- | OpenVoiceUI agent-auth key. |
| `AGENT_GATEWAY` | No | `tmux-agent` | Default gateway id. |
| `AGENT_BRIDGE_HOST_PORT` | No | `18798` | Loopback-only host port for the agent bridge. |
| `TMUX_AGENT_TURN_BUDGET_S` | No | `45` | Turn budget in seconds for tmux-agent. |
| `TMUX_AGENT_WORD_IDLE_BUDGET_S` | No | `20` | Post-first-word silence budget in seconds. |
| `GATEWAY_SESSION_KEY` | No | `voice-main-1` | Session key prefix. Change if running multiple instances. |
| `GROQ_API_KEY` | Recommended | -- | Groq API key for Orpheus TTS and Whisper STT. |
| `USE_GROQ` | No | -- | Set `true` to enable Groq integration. |
| `USE_GROQ_TTS` | No | -- | Set `true` to enable Groq Orpheus TTS. |
| `FAL_KEY` | No | -- | fal.ai API key for Qwen3-TTS voice cloning. |
| `ELEVENLABS_API_KEY` | No | -- | ElevenLabs TTS API key. |
| `ELEVENLABS_VOICE_ID` | No | -- | Default ElevenLabs voice ID. |
| `RESEMBLE_API_KEY` | No | -- | Resemble AI TTS API key. |
| `RESEMBLE_VOICE_UUID` | No | -- | Default Resemble voice UUID. |
| `XAI_API_KEY` | No | -- | xAI key for Grok TTS and STT. |
| `XAI_STT_LANGUAGE` | No | `en` | Language for xAI STT. |
| `HUME_API_KEY` | No | -- | Hume EVI API key. |
| `HUME_SECRET_KEY` | No | -- | Hume EVI secret key. |
| `SUPERTONIC_API_URL` | No | `http://supertonic:8765` | Supertonic TTS service URL. |
| `DEEPGRAM_API_KEY` | No | -- | Deepgram STT API key. |
| `STT_API_URL` | No | -- | External Whisper-compatible STT service URL. |
| `STT_API_KEY` | No | -- | Optional Bearer token for external STT. |
| `STT_API_FORMAT` | No | `auto` | External STT API format: `auto`, `openai`, or `whisper_asr`. |
| `STT_MODEL` | No | `whisper-1` | Model name for external STT. |
| `STT_LANGUAGE` | No | `en` | Language code for external STT. |
| `GEMINI_API_KEY` | No | -- | Google Gemini API key for vision/image analysis. |
| `IMAGE_GEN_ALLOW_AGENT` | No | `0` | Allow `X-Agent-Key` callers on image generation routes. |
| `IMAGE_GEN_AGENT_ROUTE` | No | -- | Refusal text for agent callers on image generation routes. |
| `SUNO_API_KEY` | No | -- | Suno API key for AI music generation. |
| `SUNO_CALLBACK_URL` | No | -- | Suno webhook callback URL. |
| `SUNO_WEBHOOK_SECRET` | No | -- | Suno webhook HMAC secret. |
| `SUNO_DEFAULT_MODEL` | No | `V5_5` | Default Suno model. |
| `BRAVE_API_KEY` | No | -- | Brave Search API key. |
| `CLERK_PUBLISHABLE_KEY` | No | -- | Clerk publishable key for authentication. |
| `CANVAS_REQUIRE_AUTH` | No | -- | Set `true` to require Clerk auth for canvas pages. |
| `ALLOWED_USER_IDS` | No | -- | Comma-separated Clerk user IDs for access control. |
| `ADMIN_USER_IDS` | No | -- | Comma-separated Clerk user IDs allowed on `/admin` and privileged APIs. |
| `UPLOAD_POST_AUTH` | No | `log` | Upload auth when sign-in is on: `log` or `enforce`. |
| `UPLOADS_AUTH_MODE` | No | `shadow` | `/uploads/` access mode: `shadow`, `enforce` or `off`. |
| `UPLOADS_PRIVATE_PREFIXES` | No | -- | Extra always-private `uploads/` subfolders (comma-separated); added to the built-in `uploads/field-dock/`, `uploads/sms/`. |
| `UPLOADS_SIGNING_KEY` | No | -- | HMAC secret for signed `/uploads/` links; must be unique per instance. Unset = signed links disabled. |
| `VAULT_KEK_PATH` | No | -- | Path to the vault key-encryption key. |
| `OWNER_KEY_ORIGIN` | No | -- | Separate HTTPS origin for the owner key page. |
| `CONNECTORS_TEST_VIEW` | No | -- | Set to `1` to list every connector as a test view. |
| `RATELIMIT_DEFAULT` | No | -- | Rate limit override. Format: `"200 per day;50 per hour"`. |
| `CORS_ORIGINS` | No | -- | Extra CORS origins, comma-separated. |
| `CSP_TRUSTED_HOSTS` | No | -- | Extra hosts for the Content-Security-Policy of the app and canvas pages (script, style, connect, frame), space- or comma-separated, e.g. `https://*.example.com`. `https://` entries also allow `wss://`. Unset = no extra hosts. |

Add-on gateways and frameworks add their own variables (for example `CLAWDBOT_GATEWAY_URL`, `CLAWDBOT_AUTH_TOKEN`, and `OPENCLAW_VERSION` for OpenClaw). See the add-on page in each plugin folder.

## First Run Walkthrough

After installing via any method:

1. **Open the app** at `http://localhost:5001`. You should see the voice interface with an animated face or orb.

2. **Allow microphone access** when your browser prompts. HTTPS is required in production; HTTP localhost works for local development. Chrome or Edge is recommended -- Firefox has limited Web Speech API support.

3. **Check the admin dashboard** at `http://localhost:5001/admin`. This shows the active profile, connected providers, system health, and all configuration options.

4. **Test the voice connection.** Click the call button (or say the wake word if configured). The agent should greet you. If you see connection errors, verify:
   - `AGENT_MODEL_URL`, `AGENT_MODEL_KEY`, and `AGENT_MODEL` are set in `.env`
   - The containers are healthy: `docker compose ps`
   - Container logs show no errors: `docker compose logs agent openvoiceui`
   - If you installed a gateway add-on, check its own page and logs

5. **Configure your model provider.** Set the model endpoint in `.env`, or use the agent settings in the admin dashboard.

6. **Explore profiles.** Go to the admin dashboard and try switching between agent profiles, or create your own. See [Profiles & Personas](/customization/profiles) for the full schema.

## Next Steps

- [Profiles & Personas](/customization/profiles) -- customize the agent's voice, personality, and features
- [Canvas System](/features/canvas-system) -- how the AI builds live pages
- [Admin Dashboard](/features/admin-dashboard) -- manage everything from the browser
- [TTS Providers](/customization/tts-providers) -- compare voice providers
