# OpenVoiceUI Setup Guide

This guide covers three install paths:
- [Docker](#docker-quick-start) -- easiest, works on any OS
- [VPS / Linux server](#vps-setup) -- for production self-hosting
- [Local development](#local-development) -- for contributors

---

## Prerequisites

| Requirement | Notes |
|---|---|
| **Model endpoint for the agent** | The built-in agent runs a command line agent in `AGENT_CLI` (default `claude`) against an Anthropic-compatible endpoint: `AGENT_MODEL_URL`, `AGENT_MODEL_KEY`, `AGENT_MODEL`. Any service of that kind works. |
| **Groq API key** | Optional. For Orpheus TTS (fast, high quality). Free tier available. [Get key](https://console.groq.com). Supertonic runs locally with no key. |
| Python 3.10+ | For local / VPS installs |
| Docker + Compose | For Docker install and for the built-in agent container |

> **The built-in agent is the default and ships in `agent/`.** `docker compose up --build` starts it. Other agent frameworks are add-on plugins, each with its own folder and page: OpenClaw in `plugins/openclaw/` (see [`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md)), Hermes in `plugins/hermes-agent/` (see [`plugins/hermes-agent/README.md`](../../plugins/hermes-agent/README.md)), and OpenRouter in `plugins/openrouter/` (see [`plugins/openrouter/plugin.json`](../../plugins/openrouter/plugin.json)). You need none of them for a stock install.

---

## Upgrading from Pre-2.0

If you have an existing installation, runtime data directories have moved under `runtime/`:

| Old Location | New Location |
|---|---|
| `uploads/` | `runtime/uploads/` |
| `canvas-pages/` | `runtime/canvas-pages/` |
| `known_faces/` | `runtime/known_faces/` |
| `music/` | `runtime/music/` |
| `generated_music/` | `runtime/generated_music/` |
| `faces/` | `runtime/faces/` |
| `transcripts/` | `runtime/transcripts/` |
| `usage.db` | `runtime/usage.db` |

To migrate, move your existing data into the new paths:
```bash
mkdir -p runtime
for dir in uploads canvas-pages known_faces music generated_music faces transcripts; do
  [ -d "$dir" ] && mv "$dir" "runtime/$dir"
done
[ -f usage.db ] && mv usage.db runtime/usage.db
```

Docker users: `docker compose down`, pull the latest code, then `docker compose up --build`. Volume mounts in `compose.yml` already point to `runtime/`.

---

## The built-in agent

The built-in agent runs in the `agent/` container. It is configured in `.env`:

```bash
AGENT_CLI=claude
AGENT_MODEL_URL=https://api.z.ai/api/anthropic
AGENT_MODEL_KEY=your-model-api-key
AGENT_MODEL=glm-5.3-flash
```

- `AGENT_CLI` defaults to `claude`; set `AGENT_CLI=custom` with `AGENT_COMMAND` to run another command.
- `CLAUDE_CODE_VERSION` optionally pins the Claude Code version in the agent image.
- `AGENT_MODEL_URL` is any Anthropic-compatible model service. The key may be left blank; the app still starts and says no model is connected yet.
- `AGENT_BRIDGE_HOST_PORT` (default 18798) is the loopback-only host port for the bridge.
- `TMUX_AGENT_TURN_BUDGET_S` and `TMUX_AGENT_WORD_IDLE_BUDGET_S` tune when a turn detaches and pushes the rest of the reply.

Docker users: `docker compose up --build` starts the `agent`, `openvoiceui`, and `supertonic` containers automatically. See [the agent in tmux](../how-it-works/agent-in-tmux.md) for how it works.

### Agent framework add-ons

Every framework other than the built-in tmux agent is an add-on plugin folder:

- **OpenClaw** -- `plugins/openclaw/`; requirements in [`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md) and its container in `plugins/openclaw/compose.yml`.
- **Hermes** -- `plugins/hermes-agent/`; see [`plugins/hermes-agent/README.md`](../../plugins/hermes-agent/README.md).
- **OpenRouter** -- `plugins/openrouter/`; see [`plugins/openrouter/plugin.json`](../../plugins/openrouter/plugin.json).

Install the add-on, follow its page for settings, and select its gateway id in the profile or with `AGENT_GATEWAY`.

---

## Docker Quick Start

**Fastest path. Recommended for trying OpenVoiceUI.**

```bash
git clone https://github.com/MCERQUA/new-ovui.git
cd new-ovui
cp .env.example .env
```

Edit `.env` and set at minimum:
```bash
AGENT_CLI=claude
AGENT_MODEL_URL=https://api.z.ai/api/anthropic
AGENT_MODEL_KEY=your-model-api-key
AGENT_MODEL=glm-5.3-flash
SECRET_KEY=any-random-string-here
GROQ_API_KEY=your-groq-api-key
```

`GROQ_API_KEY` is optional: Supertonic is the local TTS and needs no key.

The compose stack starts three containers for you:
- **agent** -- the built-in agent and its bridge
- **openvoiceui** -- the UI/API server on port 5001
- **supertonic** -- local TTS engine

```bash
docker compose up --build
```

Open [http://localhost:5001](http://localhost:5001) in your browser. Allow microphone access and speak.

> Leave `CANVAS_PAGES_DIR` unset for Docker -- it defaults correctly to the mounted volume.

**To stop:**
```bash
docker compose down
```

**Persistent data** (canvas pages, music, uploads, transcripts) lives in Docker named volumes and survives container restarts: `openvoiceui-runtime`, `agent-workspace`, `agent-state`, `agent-bridge-token`, `canvas-pages`, `uploads`, `transcripts`, `generated-music`, `music`.

---

## VPS Setup

For a production install on a Linux VPS with nginx + SSL.

### 1. Clone and configure

```bash
git clone https://github.com/MCERQUA/new-ovui.git
cd new-ovui
cp .env.example .env
nano .env   # or your preferred editor
```

Set these in `.env`:
```bash
PORT=5001
DOMAIN=your-domain.com
SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))")
AGENT_CLI=claude
AGENT_MODEL_URL=https://api.z.ai/api/anthropic
AGENT_MODEL_KEY=your-model-api-key
AGENT_MODEL=glm-5.3-flash
GROQ_API_KEY=your-groq-api-key
CANVAS_PAGES_DIR=/var/www/openvoiceui/canvas-pages
```

The built-in agent runs in the `agent/` container from `compose.yml`. A bare VPS install of the Flask app alone needs an installed gateway add-on (or the agent container) to hold a conversation.

### 2. Create Python virtual environment

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

### 3. Test the server runs

```bash
set -a && source .env && set +a
venv/bin/python3 -m app.main
```

Open `http://your-server-ip:5001` to verify. Press Ctrl+C when done.

### 4. Run the setup script (nginx + SSL + systemd)

Edit the top of `install/server/setup-sudo.sh` (in the repo root) to set your domain and email, then:
```bash
sudo bash setup-sudo.sh
```

This creates:
- `/etc/nginx/sites-available/your-domain.com` -- nginx reverse proxy config
- `/etc/systemd/system/openvoiceui.service` -- systemd service
- `/var/www/openvoiceui/canvas-pages` -- canvas page storage directory
- Let's Encrypt SSL certificate

### 5. Verify

```bash
sudo systemctl status openvoiceui
sudo journalctl -u openvoiceui -f
```

Open `https://your-domain.com` in your browser.

---

## Local Development

For contributors running without Docker or a VPS.

```bash
git clone https://github.com/MCERQUA/new-ovui.git
cd new-ovui
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edit .env -- set SECRET_KEY and the built-in agent settings (AGENT_CLI, AGENT_MODEL_URL,
# AGENT_MODEL_KEY, AGENT_MODEL). The agent container comes from docker compose up --build.
venv/bin/python3 -m app.main
```

Open [http://localhost:5001](http://localhost:5001).

The system prompt (`app/talk/prompts/voice-system-prompt.md`) hot-reloads -- edit it without restarting the server.

---

## Configuration Reference

All configuration is via `.env`. Key variables:

| Variable | Required | Default | Description |
|---|---|---|---|
| `AGENT_CLI` | No | `claude` | Command line agent run in the agent container |
| `AGENT_COMMAND` | No | — | Custom command when `AGENT_CLI=custom` |
| `AGENT_MODEL_URL` | For a model | — | Anthropic-compatible model service URL |
| `AGENT_MODEL_KEY` | No | — | Key for the model service |
| `AGENT_MODEL` | For a model | — | Model name at the service |
| `AGENT_GATEWAY` | No | `tmux-agent` | Default gateway id |
| `SECRET_KEY` | Recommended | random | Flask session key |
| `PORT` | No | `5001` | Server port |
| `BIND_ADDRESS` | No | `127.0.0.1` | Address the port opens on; `0.0.0.0` to reach from other machines |
| `CANVAS_PAGES_DIR` | No | `runtime/canvas-pages/` | Where canvas HTML pages are stored |
| `GATEWAY_SESSION_KEY` | No | `voice-main-1` | Session prefix (change for multiple instances) |
| `GROQ_API_KEY` | No | — | Groq Orpheus TTS and Whisper STT |
| `SUPERTONIC_API_URL` | No | `http://supertonic:8765` | Local Supertonic TTS service |
| `FAL_KEY` | No | — | fal.ai key for Qwen3-TTS |
| `HUME_API_KEY` | No | — | Hume EVI TTS |
| `HUME_SECRET_KEY` | No | — | Hume EVI TTS secret |
| `GEMINI_API_KEY` | No | — | Vision / screenshot analysis |
| `SUNO_API_KEY` | No | — | AI music generation |
| `CLERK_PUBLISHABLE_KEY` | No | — | Auth (leave unset for open access) |

Add-on gateways bring their own variables; see the add-on page in each plugin folder (for OpenClaw, [`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md)).

---

## Useful Commands

```bash
# VPS: view live logs
sudo journalctl -u openvoiceui -f

# VPS: restart
sudo systemctl restart openvoiceui

# VPS: status
systemctl status openvoiceui

# Docker: view logs
docker compose logs -f

# Docker: restart
docker compose restart

# Run tests
venv/bin/python -m pytest tests/
```

---

## Troubleshooting

**Voice input not working**
- Allow microphone in browser (HTTPS required in production, HTTP localhost is fine for dev)
- Check browser console for WebSpeech API errors
- Chrome/Edge recommended; Firefox has limited WebSpeech support

**Agent not responding**
- Check the agent container is running: `docker compose ps`
- Check `AGENT_MODEL_URL`, `AGENT_MODEL_KEY`, and `AGENT_MODEL` are set in `.env`
- Check logs: `sudo journalctl -u openvoiceui -f` or `docker compose logs -f agent openvoiceui`
- If you installed a gateway add-on, check its own page and logs; check its gateway id is selected in the profile or `AGENT_GATEWAY`

**TTS audio not playing**
- Check `GROQ_API_KEY` is set and valid, or use Supertonic with no key
- Try a different TTS provider in the Settings panel
- Check logs for `tts_error` events

**502 Bad Gateway (nginx)**
- Verify the server is running: `systemctl status openvoiceui`
- Verify PORT in `.env` matches nginx proxy port (default 5001)
- Check nginx error log: `sudo tail -f /var/log/nginx/error.log`

**Canvas pages not loading / black screen**
- Verify `CANVAS_PAGES_DIR` path exists and is writable by the server user
- Docker: leave `CANVAS_PAGES_DIR` unset so it uses the mounted volume
- Docker: the `agent` and `openvoiceui` services share the `canvas-pages` named volume -- if you customised the compose file make sure both services mount it at the same paths as the default `compose.yml`
- Check logs for canvas route errors

**Permission errors on VPS**
- Canvas dir and uploads must be owned by the service user: `sudo chown -R $USER /var/www/openvoiceui`

**OpenClaw add-on container**
- The OpenClaw add-on has its own compose file (`plugins/openclaw/compose.yml`) and settings page. If you run it outside this compose stack, follow [`plugins/openclaw/REQUIREMENTS.md`](../../plugins/openclaw/REQUIREMENTS.md) for its gateway bind and auth settings, and share the canvas-pages directory so it can write pages that openvoiceui serves.
