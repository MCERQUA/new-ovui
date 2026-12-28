#!/usr/bin/env python3
"""
OpenVoiceUI Server — Entry Point

Initialises the Flask application and registers all route blueprints.
Routes are split into focused blueprints under routes/; this file handles
startup wiring, session management, usage tracking, and standalone endpoints
that don't belong to a specific feature blueprint.

Start:
    venv/bin/python3 server.py

See README.md for full setup instructions.
"""

import asyncio
import base64
import faulthandler
import json
import logging
import os
import queue
import re
import requests
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import websockets
from dotenv import load_dotenv
from flask import Response, g, request, jsonify

# The app runs as __main__. Without these lines an import under its old or moved name (`server` or
# `app.main`; routes/conversation.py's fallback) would load this file a second time: a second app,
# a second gateway connection, and an empty set of push sockets that takes over every background
# message until the next restart.
if __name__ == "__main__":
    sys.modules["server"] = sys.modules["__main__"]
    sys.modules["app.main"] = sys.modules["__main__"]

faulthandler.enable()  # print traceback on hard crashes (SIGSEGV etc.)

# Gemini = vision/text only, never image generation (2026-11-22). Importing the guard
# wraps requests.Session.send for the whole process; see services/gemini_guard.py.
import plugins.images.gemini_guard as _ovui_services_gemini_guard  # noqa: F401,E402

# Load environment variables before anything else
env_path = Path(__file__).parent.parent / ".env"
load_dotenv(env_path, override=True)

logging.basicConfig(level=logging.INFO)
from app.safety.access_log_redact import install as _install_access_log_redact  # noqa: E402
_install_access_log_redact()  # review-link media sig never reaches the access log
logger = logging.getLogger(__name__)

SERVER_START_TIME = time.time()


# ---------------------------------------------------------------------------
# Faster-Whisper — lazy-loaded on first /api/stt/local request
# ---------------------------------------------------------------------------

_whisper_model = None


def get_whisper_model():
    """LEGACY in-process Whisper. Only used if the shared STT service is absent.

    Prefer the shared jambot-parakeet service (see local_stt below): the model is
    ~680MB and baking it into every one of 24+ OVU containers would be wasteful
    on a memory-constrained box. faster-whisper is also NOT installed by default
    (commented out in requirements.txt), so this path normally raises.
    """
    global _whisper_model
    if _whisper_model is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise ImportError(
                "Local STT requires either the shared jambot-parakeet service "
                "(preferred — set PARAKEET_STT_URL) or faster-whisper installed "
                "in this container."
            )
        logger.info("Loading Faster-Whisper model (first STT request)...")
        _whisper_model = WhisperModel("tiny", device="cpu", compute_type="float32")
        logger.info("Faster-Whisper model ready.")
    return _whisper_model


# Shared on-box STT (NVIDIA Parakeet TDT 0.6B v3) on the jambot-shared network.
# Free, keyless, audio never leaves the server. See deploy/parakeet-stt/.
PARAKEET_STT_URL = os.getenv("PARAKEET_STT_URL", "http://jambot-parakeet:8770")


def _parakeet_transcribe(audio_bytes, filename="audio.webm", timeout=180):
    """POST to the shared STT service. Returns transcript str, or None if the
    service is unreachable so the caller can fall back rather than fail."""
    import requests
    try:
        r = requests.post(
            f"{PARAKEET_STT_URL}/transcribe",
            files={"audio": (filename, audio_bytes)},
            timeout=timeout,
        )
        if r.status_code != 200:
            logger.warning("parakeet STT http %s: %s", r.status_code, r.text[:200])
            return None
        return (r.json() or {}).get("text", "")
    except Exception as e:
        # Unreachable is a fallback condition, not an error to surface upward.
        logger.info("parakeet STT unavailable (%s) — falling back", e)
        return None


# ---------------------------------------------------------------------------
# Flask app factory + blueprint registration
# ---------------------------------------------------------------------------

from app.factory import create_app
app, sock = create_app()

from plugins.music.music import music_bp
app.register_blueprint(music_bp)

from app.pages.canvas import (
    canvas_bp,
    canvas_context,
    update_canvas_context,
    extract_canvas_page_content,
    get_canvas_context,
    load_canvas_manifest,
    save_canvas_manifest,
    add_page_to_manifest,
    sync_canvas_manifest,
    CANVAS_MANIFEST_PATH,
    CANVAS_PAGES_DIR,
    CATEGORY_ICONS,
    CATEGORY_COLORS,
)
app.register_blueprint(canvas_bp)

# Ready-made pages: placed when missing, updated when stamped anew, left alone when they carry their
# own changes. Default pages are app infrastructure (e.g. desktop menu): auth is skipped in canvas.py.
from app.files.paths import DEFAULT_PAGES_DIR, KEPT_PAGES_PATH
from app.pages.default_pages import seed_default_pages
seed_default_pages(DEFAULT_PAGES_DIR, CANVAS_PAGES_DIR, KEPT_PAGES_PATH)


# Seed shared canvas modules (canvas-shared/*) into canvas-pages/_shared/ so pages can import
# them from /pages/_shared/<file> (e.g. html-surfaces.js for the bundled threejs-html-surfaces skill).
from app.files.paths import CANVAS_SHARED_DIR
from app.pages.canvas_shared import seed_canvas_shared
seed_canvas_shared(CANVAS_SHARED_DIR, CANVAS_PAGES_DIR)

from app.files.static_files import static_files_bp, DJ_SOUNDS, SOUNDS_DIR
app.register_blueprint(static_files_bp)

from plugins.social.review_links import review_links_bp   # per-post visitor review links, token-gated (#769)
app.register_blueprint(review_links_bp)

from plugins.music.albums import albums_bp
app.register_blueprint(albums_bp)

from app.admin.admin import admin_bp
app.register_blueprint(admin_bp)

from app.pages.theme import theme_bp
app.register_blueprint(theme_bp)

from app.pages.canvas_styles_routes import canvas_styles_bp
app.register_blueprint(canvas_styles_bp)

from app.talk.conversation import conversation_bp, clean_for_tts
app.register_blueprint(conversation_bp)

from app.people.profiles_routes import profiles_bp
app.register_blueprint(profiles_bp)

import importlib as _ovui_hyph_importlib
_ovui_hyph_mod = _ovui_hyph_importlib.import_module('plugins.voice-elevenlabs.elevenlabs_hybrid')
elevenlabs_hybrid_bp = _ovui_hyph_mod.elevenlabs_hybrid_bp
app.register_blueprint(elevenlabs_hybrid_bp)

from app.talk.instructions import instructions_bp
app.register_blueprint(instructions_bp)

from app.talk.greetings import greetings_bp
app.register_blueprint(greetings_bp)

from plugins.music.suno import set_job_listener, start_collector, suno_bp
app.register_blueprint(suno_bp)

from plugins.images.fal import fal_bp
app.register_blueprint(fal_bp)

from plugins.music.airadio_bridge import airadio_bp
app.register_blueprint(airadio_bp)

# Voice Agent Tool Bus — /api/tools/* (catalog, invoke, jobs, SSE events).
# Spec: docs/jambot/voice-agent-tool-bus.md
from app.talk.tools import tools_bp
app.register_blueprint(tools_bp)

try:
    from routes.song_tagger import song_tagger_bp
    app.register_blueprint(song_tagger_bp)
except ImportError:
    pass

from app.talk.vision import vision_bp
app.register_blueprint(vision_bp)

from app.talk.transcripts import transcripts_bp
app.register_blueprint(transcripts_bp)

from plugins.music.audio_clips import audio_clips_bp
app.register_blueprint(audio_clips_bp)
from app.talk.voice_tool import voice_tool_bp  # voices as an agent tool (2026-12-08)
app.register_blueprint(voice_tool_bp)

from app.talk.own_words_routes import own_words_bp  # the assistant words a fact itself; no fixed spoken sentences
app.register_blueprint(own_words_bp)

from app.pages.pi import pi_bp
app.register_blueprint(pi_bp)

from app.people.onboarding import onboarding_bp
app.register_blueprint(onboarding_bp)

from plugins.images.image_gen import image_gen_bp
app.register_blueprint(image_gen_bp)
from plugins.images.grid_gen import grid_gen_bp
app.register_blueprint(grid_gen_bp)

from app.talk.chat import chat_bp
app.register_blueprint(chat_bp)

from app.files.workspace import workspace_bp
app.register_blueprint(workspace_bp)

from app.pages.icons import icons_bp
from app.admin.report_issue import report_issue_bp
app.register_blueprint(icons_bp)
app.register_blueprint(report_issue_bp)

from app.plugins.registry import registry_bp
app.register_blueprint(registry_bp)

# Plugin system — auto-discover and load installed plugins
from app.plugins.plugins_routes import plugins_bp
app.register_blueprint(plugins_bp)

from app.pages.custom_faces import custom_faces_bp
app.register_blueprint(custom_faces_bp)

from app.keys.vault_routes import vault_bp
app.register_blueprint(vault_bp)

from app.people.identity_routes import identity_bp
app.register_blueprint(identity_bp)

from app.admin.services import services_bp
app.register_blueprint(services_bp)

from app.connect.mcp_connectors import mcp_connectors_bp
app.register_blueprint(mcp_connectors_bp)
from app.connect.custom_connectors_routes import custom_agent_bp, custom_owner_bp
app.register_blueprint(custom_agent_bp)
app.register_blueprint(custom_owner_bp)
from app.pages.app_directory_routes import app_directory_bp
app.register_blueprint(app_directory_bp)
from app.keys.key_page import key_page_bp
app.register_blueprint(key_page_bp)

# WO-1.3 — wire the STT provider registry. autodiscover() loads
# config/providers.yaml and imports the STT provider modules so their
# registry.register() calls fire; the Service Catalog then reads STT ids from
# the SAME registry consumed by /api/stt/*. LLM entries in the yaml are
# DEPRECATED (see providers/llm/DEPRECATED.md) — importing them registers
# classes with zero call sites, harmless. Failure is non-fatal: the STT catalog
# falls back to the static handler-derived list.
try:
    from app.talk.providers.registry import registry as _provider_registry
    _provider_registry.autodiscover()
    logger.info("Provider registry autodiscover complete (STT wired).")
except Exception as _e:
    logger.warning(f"Provider registry autodiscover failed (non-critical): {_e}")

from app.plugins.plugins import load_plugins
load_plugins(app, sock=sock, include_bundled=True)

# External extensions (OVU_EXT_DIR) — strict no-op when unset
from app.plugins.extensions import load_extensions
load_extensions(app)

# Auto-sync canvas manifest on startup so any pages written outside the API
# are picked up immediately without a restart.
try:
    sync_canvas_manifest()
    logger.info("Canvas manifest synced on startup.")
except Exception as _e:
    logger.warning(f"Canvas manifest auto-sync failed (non-critical): {_e}")

# Start canvas page version watcher (auto-saves versions when pages change)
try:
    from app.pages.canvas_versioning import start_version_watcher
    start_version_watcher()
    logger.info("Canvas version watcher started.")
except Exception as _e:
    logger.warning(f"Canvas version watcher failed to start (non-critical): {_e}")


# ---------------------------------------------------------------------------
# Voice session management
# ---------------------------------------------------------------------------

from app.files.paths import VOICE_SESSION_FILE as _VSF_PATH, DB_PATH, UPLOADS_DIR
VOICE_SESSION_FILE = Path(_VSF_PATH)
_consecutive_empty_responses = 0


def _save_session_counter(counter: int) -> None:
    VOICE_SESSION_FILE.write_text(str(counter))


def get_voice_session_key() -> str:
    """Return the current voice session key, e.g. 'voice-main-6'."""
    prefix = os.getenv("VOICE_SESSION_PREFIX", "voice-main")
    try:
        counter = int(VOICE_SESSION_FILE.read_text().strip())
    except (FileNotFoundError, ValueError):
        counter = 1
        _save_session_counter(counter)
    return f"{prefix}-{counter}"


def bump_voice_session() -> str:
    """Increment the session counter and return the new session key."""
    global _consecutive_empty_responses
    prefix = os.getenv("VOICE_SESSION_PREFIX", "voice-main")
    try:
        counter = int(VOICE_SESSION_FILE.read_text().strip())
    except (FileNotFoundError, ValueError):
        counter = 1
    counter += 1
    _save_session_counter(counter)
    _consecutive_empty_responses = 0
    new_key = f"{prefix}-{counter}"
    logger.info(f"Session bumped → {new_key}")
    return new_key


# ---------------------------------------------------------------------------
# User usage tracking (SQLite)
# ---------------------------------------------------------------------------

MONTHLY_LIMIT = int(os.getenv("MONTHLY_USAGE_LIMIT", "20"))
UNLIMITED_USERS: list = [
    u.strip() for u in os.getenv("UNLIMITED_USER_IDS", "").split(",") if u.strip()
]
from app.files.db_pool import SQLitePool
db_pool = SQLitePool(DB_PATH, pool_size=5)


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS usage (
            user_id TEXT PRIMARY KEY,
            message_count INTEGER DEFAULT 0,
            month TEXT,
            updated_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS conversation_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT DEFAULT 'default',
            role TEXT NOT NULL,
            message TEXT NOT NULL,
            tts_provider TEXT,
            voice TEXT,
            created_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS conversation_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT DEFAULT 'default',
            profile TEXT,
            model TEXT,
            handshake_ms INTEGER,
            llm_inference_ms INTEGER,
            tts_generation_ms INTEGER,
            total_ms INTEGER,
            user_message_len INTEGER,
            response_len INTEGER,
            tts_text_len INTEGER,
            tts_provider TEXT,
            tts_success INTEGER DEFAULT 1,
            tts_error TEXT,
            tool_count INTEGER DEFAULT 0,
            fallback_used INTEGER DEFAULT 0,
            error TEXT,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()


def get_current_month() -> str:
    return datetime.now().strftime("%Y-%m")


def get_user_usage(user_id: str) -> int:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT message_count, month FROM usage WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row:
        count, month = row
        return count if month == get_current_month() else 0
    return 0


def increment_usage(user_id: str) -> None:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    current_month = get_current_month()
    now = datetime.now().isoformat()
    c.execute("SELECT month FROM usage WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    if row:
        if row[0] != current_month:
            c.execute(
                "UPDATE usage SET message_count = 1, month = ?, updated_at = ? WHERE user_id = ?",
                (current_month, now, user_id),
            )
        else:
            c.execute(
                "UPDATE usage SET message_count = message_count + 1, updated_at = ? WHERE user_id = ?",
                (now, user_id),
            )
    else:
        c.execute(
            "INSERT INTO usage (user_id, message_count, month, updated_at) VALUES (?, 1, ?, ?)",
            (user_id, current_month, now),
        )
    conn.commit()
    conn.close()


init_db()


# ---------------------------------------------------------------------------
# Upload directory
# ---------------------------------------------------------------------------

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
# /tmp is shared with the terminal sandbox user, so nothing of the server's
# lives there: every tempfile.mkstemp/NamedTemporaryFile (and TMPDIR for child
# processes) goes to the server-private 0700 dir, and the Brain events file
# (conversation text) is created 0600 there, or a planted one is refused.
from app.files.private_dir import set_process_tempdir as _set_private_tempdir
try:
    _set_private_tempdir()
except Exception as _ptd_e:
    logger.error(f'server-private tempdir unavailable ({_ptd_e}); temp files stay in the default dir')
from app.files.events_file import ensure_private as _ensure_private_events
_ensure_private_events()


# ---------------------------------------------------------------------------
# Routes — index
# ---------------------------------------------------------------------------

@app.route("/")
def serve_index():
    """Serve index.html with injected runtime config.

    Set AGENT_SERVER_URL in .env to override the backend URL the frontend
    connects to. Defaults to window.location.origin (correct for same-origin
    deployments).
    """
    import pathlib
    from app.files.paths import APP_ROOT
    html = (APP_ROOT / 'web' / 'index.html').read_text()
    server_url = os.environ.get("AGENT_SERVER_URL", "").strip().rstrip("/")
    clerk_key = (os.environ.get("CLERK_PUBLISHABLE_KEY") or os.environ.get("VITE_CLERK_PUBLISHABLE_KEY", "")).strip()
    client_name = os.environ.get("CLIENT_NAME", "").strip()
    import json as _json
    devsite_map_raw = os.environ.get("DEVSITE_MAP", "{}").strip()
    try:
        devsite_map = _json.loads(devsite_map_raw)
    except Exception:
        devsite_map = {}
    config_parts = []
    config_parts.append(f'serverUrl:"{server_url}"' if server_url else 'serverUrl:window.location.origin')
    if clerk_key:
        config_parts.append(f'clerkPublishableKey:"{clerk_key}"')
    from app.keys.key_page import key_origin
    if key_origin():
        config_parts.append(f'keyOrigin:{_json.dumps(key_origin())}')      # signed out there when signing out here
    if devsite_map:
        config_parts.append(f'devsiteMap:{_json.dumps(devsite_map)}')
    if client_name:
        config_parts.append(f'clientName:{_json.dumps(client_name)}')
        config_parts.append('managedUpdates:true')
    config_block = f'<script>window.AGENT_CONFIG={{{",".join(config_parts)}}};</script>'
    html = html.replace("<head>", f"<head>\n  {config_block}", 1)
    # Replace PWA title and apple-mobile-web-app-title with client name
    if client_name:
        html = html.replace("<title>OpenVoiceUI</title>", f"<title>{client_name}</title>")
        html = html.replace('content="OpenVoiceUI"', f'content="{client_name}"')
    resp = Response(html, mimetype="text/html")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp


# ---------------------------------------------------------------------------
# Routes — version info
# ---------------------------------------------------------------------------

_VERSION_INFO = {"commit": "unknown", "branch": "unknown", "date": "unknown"}
_version_file = Path(__file__).parent.parent / "version.json"
if _version_file.exists():
    try:
        _VERSION_INFO = json.loads(_version_file.read_text())
    except Exception:
        pass

# Read package.json version as authoritative version string
_PACKAGE_VERSION = "unknown"
_package_file = Path(__file__).parent.parent / 'package.json'
if _package_file.exists():
    try:
        _PACKAGE_VERSION = json.loads(_package_file.read_text()).get("version", "unknown")
    except Exception:
        pass
_VERSION_INFO["version"] = _PACKAGE_VERSION


@app.route("/api/config", methods=["GET"])
def get_public_config():
    """Public client config — only values safe to expose pre-auth.
    admin.html bootstraps Clerk from this (it is served statically and does not
    get the window.AGENT_CONFIG injection index.html gets)."""
    clerk_key = (os.getenv("CLERK_PUBLISHABLE_KEY") or os.getenv("VITE_CLERK_PUBLISHABLE_KEY", "")).strip()
    return jsonify({"clerkPublishableKey": clerk_key})


@app.route("/api/version", methods=["GET"])
def get_version():
    """Return build version and check GitHub for latest release."""
    data = {**_VERSION_INFO, "uptime_seconds": round(time.time() - SERVER_START_TIME)}
    # Check for newer release on GitHub (cached, non-blocking)
    latest = _get_latest_release_info()
    if latest:
        data["latest_commit"] = latest["sha"]
        data["latest_date"] = latest["date"]
        data["latest_message"] = latest["message"]
        data["latest_version"] = latest.get("latest_version", "")
        # Check if we need an update. Three strategies:
        # 1. git merge-base (if .git exists) — handles being ahead of release
        # 2. Commit SHA comparison — direct match
        # 3. package.json version vs release tag — fallback when commit unknown
        current = _VERSION_INFO.get("commit", "unknown")
        data["update_available"] = False
        if current != "unknown" and latest.get("sha"):
            app_dir = Path(__file__).parent.parent
            if (app_dir / ".git").is_dir() and re.fullmatch(r"[0-9a-f]{7,40}", latest["sha"] or ""):
                try:
                    # argv is fixed except a hex sha (validated: never an option); scrubbed env
                    from app.files.safe_proc import minimal_env as _minimal_env
                    result = subprocess.run(
                        ["git", "merge-base", "--is-ancestor",
                         latest["sha"], "HEAD"],
                        cwd=str(app_dir), capture_output=True, timeout=5, env=_minimal_env(),
                    )
                    # returncode 0 = release is ancestor of HEAD (up to date)
                    # returncode 1 = release is NOT ancestor (need update)
                    data["update_available"] = result.returncode != 0
                except Exception:
                    data["update_available"] = not latest["sha"].startswith(current)
            else:
                data["update_available"] = not latest["sha"].startswith(current)
        elif current == "unknown" and latest.get("latest_version"):
            # Commit unknown (Docker build without args, etc.)
            # Fall back to comparing package.json version against release tag.
            pkg_ver = _PACKAGE_VERSION
            rel_tag = latest["latest_version"]
            if pkg_ver != "unknown" and rel_tag:
                rel_ver = rel_tag.lstrip("v")
                data["update_available"] = rel_ver.split("-")[0] != pkg_ver.split("-")[0] or rel_ver > pkg_ver
    return jsonify(data)


# Cache GitHub check for 5 minutes to avoid hammering the API
_github_cache = {"data": None, "expires": 0}


_GITHUB_REPO = os.environ.get("GITHUB_REPO", "MCERQUA/OpenVoiceUI").strip()


def _get_latest_release_info():
    """Fetch the latest GitHub release and its commit SHA.

    Only compares against tagged releases — not every commit on main.
    This prevents false "update available" banners from routine merges.
    """
    now = time.time()
    if _github_cache["data"] and now < _github_cache["expires"]:
        return _github_cache["data"]
    try:
        # Get the latest release
        rel = requests.get(
            f"https://api.github.com/repos/{_GITHUB_REPO}/releases/latest",
            headers={"Accept": "application/vnd.github.v3+json"},
            timeout=5,
        )
        if rel.status_code != 200:
            return _github_cache.get("data")

        rel_data = rel.json()
        tag_name = rel_data.get("tag_name", "")

        # Get the commit SHA for this release tag
        tag_resp = requests.get(
            f"https://api.github.com/repos/{_GITHUB_REPO}/git/ref/tags/{tag_name}",
            headers={"Accept": "application/vnd.github.v3+json"},
            timeout=5,
        )
        sha = ""
        if tag_resp.status_code == 200:
            tag_obj = tag_resp.json().get("object", {})
            sha = tag_obj.get("sha", "")[:7]

        result = {
            "sha": sha,
            "date": rel_data.get("published_at", ""),
            "message": rel_data.get("name", tag_name),
            "latest_version": tag_name,
        }
        _github_cache["data"] = result
        _github_cache["expires"] = now + 300  # 5 min cache
        return result
    except Exception:
        pass
    return _github_cache.get("data")


def _self_update():
    """Intelligent update: analyse → detect agent → review → apply → verify.

    Instead of a blind ``git pull``, this:
    1. Analyses what changed upstream vs what's customised locally
    2. Searches for an available CLI coding agent (claude, codex, z-code, etc.)
    3. If an agent is found AND there are conflicts → spawns it with a
       comprehensive prompt that enumerates every possible breaking point
    4. If no agent or low risk → uses heuristic-based smart update with
       automatic backup/rollback
    5. Verifies health after every update; rolls back on failure

    Works in all deployment scenarios: native, Docker, multi-tenant, Pinokio.
    """
    from app.admin.update_manager import UpdateManager

    app_dir = Path(__file__).parent.parent
    mgr = UpdateManager(app_dir)
    return mgr.apply_update()


@app.route("/api/version/preview", methods=["GET"])
def preview_update():
    """Return a preview of what an update would change, without applying it.

    The frontend can call this to show the user:
    - What files will change
    - What local customisations exist
    - What conflicts were detected
    - Which update method will be used (AI agent or smart fallback)
    - Risk level (low / medium / high)
    """
    from app.admin.update_manager import UpdateManager

    app_dir = Path(__file__).parent.parent
    mgr = UpdateManager(app_dir)
    return jsonify(mgr.get_update_preview())


@app.route("/api/version/update", methods=["POST"])
def trigger_update():
    """Update the app to the latest version.

    Tries three strategies in order:
    1. Intelligent self-update (analyses diffs, detects agent, backs up,
       verifies) — works for native/Pinokio/dev/Docker installs with .git
    2. Host update service (JamBot / managed Docker hosting)
    3. Returns instructions as last resort
    """
    # Check if already current
    latest = _get_latest_release_info()
    current = _VERSION_INFO.get("commit", "unknown")
    if latest and current != "unknown" and latest["sha"].startswith(current):
        return jsonify({"status": "current", "message": "Already up to date"})

    # Strategy 1: Intelligent self-update if this is a git repo
    app_dir = Path(__file__).parent.parent
    if (app_dir / ".git").is_dir():
        result = _self_update()
        status = result.get("status", "error")

        if status == "success":
            return jsonify({
                "status": "updating",
                "message": "Update applied — app will restart in a moment",
                "method": result.get("method", "unknown"),
                "details": {
                    "files_updated": len(result.get("files_updated", [])),
                    "customisations_preserved": result.get("customisations_preserved", []),
                    "warnings": result.get("warnings", []),
                },
            })
        elif status == "current":
            return jsonify({"status": "current", "message": "Already up to date"})
        elif status == "rolled_back":
            return jsonify({
                "status": "rolled_back",
                "message": "Update was rolled back due to issues",
                "reason": result.get("reason", "Verification failed"),
                "method": result.get("method", "unknown"),
            }), 409
        else:
            return jsonify({
                "status": "error",
                "error": result.get("reason", result.get("error", "Update failed")),
                "method": result.get("method", "unknown"),
            }), 500

    # Strategy 2: Host update service (JamBot / managed Docker)
    client_name = os.environ.get("CLIENT_NAME", "").strip()
    if client_name:
        for host in ["host.docker.internal", "172.17.0.1"]:
            try:
                r = requests.post(f"http://{host}:5199/update/{client_name}", timeout=5)
                if r.status_code == 200:
                    return jsonify({"status": "updating", "message": "Updating — your system will restart in a moment"})
            except Exception:
                pass

    # Strategy 3: Manual — shouldn't happen often
    return jsonify({"status": "manual", "message": "Pull the latest version and rebuild to update"})


# ---------------------------------------------------------------------------
# Routes — health probes
# ---------------------------------------------------------------------------

from app.admin.health import (
    health_checker as _health_checker,
    readiness_http_response as _readiness_http_response,
)


@app.route("/health/live", methods=["GET"])
def health_live():
    """Liveness probe — always 200 while the process is running."""
    result = _health_checker.liveness()
    return jsonify({"healthy": result.healthy, "message": result.message, "details": result.details}), 200


@app.route("/health/ready", methods=["GET"])
def health_ready():
    """Readiness probe — 200 when healthy or degraded (gateway down), 503 on core failure."""
    result = _health_checker.readiness()
    payload, code = _readiness_http_response(result)
    return jsonify(payload), code


@app.route("/api/memory-status", methods=["GET"])
def memory_status():
    """Process memory usage — for watchdog monitoring."""
    import resource
    rusage = resource.getrusage(resource.RUSAGE_SELF)
    current_mb = rusage.ru_maxrss / 1024  # ru_maxrss is KB on Linux
    return jsonify({"process": {"current_mb": round(current_mb, 1)}})


# ---------------------------------------------------------------------------
# Routes — session
# ---------------------------------------------------------------------------

@app.route("/api/session", methods=["GET"])
def session_info():
    """Return the current voice session key and consecutive-empty-response count."""
    return jsonify({
        "sessionKey": get_voice_session_key(),
        "consecutiveEmpty": _consecutive_empty_responses,
    })


@app.route("/api/session/reset", methods=["POST"])
def session_reset():
    """Reset the voice session context.

    Body (JSON, optional):
      { "mode": "soft" }  — bump session key only (default)
      { "mode": "hard" }  — bump session key and pre-warm the new session
    """
    from app.talk.gateway import gateway_connection

    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "soft")
    if mode not in ("soft", "hard"):
        return jsonify({"error": f"Invalid mode '{mode}'. Use 'soft' or 'hard'."}), 400

    old_key = get_voice_session_key()
    new_key = bump_voice_session()

    if mode == "hard":
        def _prewarm():
            try:
                gateway_connection.stream_to_queue(
                    queue.Queue(),
                    "[SYSTEM: session pre-warm, reply with exactly: ok]",
                    new_key,
                    [],
                )
                logger.info(f"Pre-warm complete for {new_key}")
            except Exception as e:
                logger.warning(f"Pre-warm failed: {e}")
        threading.Thread(target=_prewarm, daemon=True).start()

    return jsonify({
        "old": old_key,
        "new": new_key,
        "mode": mode,
        "message": f"Session reset ({mode})." + (" Pre-warming new session..." if mode == "hard" else ""),
    })


# ---------------------------------------------------------------------------
# Routes — diagnostics
# ---------------------------------------------------------------------------

@app.route("/api/diagnostics", methods=["GET"])
def diagnostics():
    """Diagnostic dashboard — uptime, active config, recent timing metrics."""
    import resource
    from app.admin.diagnostics_facts import last_hour_cutoff, turn_counts, voice_setup

    uptime_seconds = int(time.time() - SERVER_START_TIME)
    uptime_h = uptime_seconds // 3600
    uptime_m = (uptime_seconds % 3600) // 60
    rusage = resource.getrusage(resource.RUSAGE_SELF)
    memory_mb = round(rusage.ru_maxrss / 1024, 1)

    state = {
        "server": {
            "uptime": f"{uptime_h}h {uptime_m}m",
            "uptime_seconds": uptime_seconds,
            "memory_mb": memory_mb,
            "pid": os.getpid(),
            "started_at": datetime.fromtimestamp(SERVER_START_TIME).isoformat(),
        },
        "config": {
            **voice_setup(),
            "session_key": get_voice_session_key(),
            "port": os.getenv("PORT", "5001"),
        },
        "turns": turn_counts(DB_PATH),
    }

    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("""
            SELECT profile, model, handshake_ms, llm_inference_ms,
                   tts_generation_ms, total_ms, user_message_len,
                   response_len, tts_text_len, tts_provider, tts_success,
                   tts_error, tool_count, fallback_used, error, created_at
            FROM conversation_metrics
            ORDER BY id DESC LIMIT 10
        """)
        state["recent_conversations"] = [dict(r) for r in c.fetchall()]
        c.execute("""
            SELECT COUNT(*) as total_conversations,
                   AVG(total_ms) as avg_total_ms,
                   AVG(llm_inference_ms) as avg_llm_ms,
                   AVG(tts_generation_ms) as avg_tts_ms,
                   AVG(handshake_ms) as avg_handshake_ms,
                   SUM(CASE WHEN tts_success = 0 THEN 1 ELSE 0 END) as tts_failures,
                   SUM(CASE WHEN error IS NOT NULL THEN 1 ELSE 0 END) as errors,
                   MAX(total_ms) as max_total_ms,
                   MIN(total_ms) as min_total_ms
            FROM conversation_metrics
            WHERE created_at > ?
        """, (last_hour_cutoff(),))
        stats = dict(c.fetchone() or {})
        for key in ("avg_total_ms", "avg_llm_ms", "avg_tts_ms", "avg_handshake_ms"):
            if stats.get(key) is not None:
                stats[key] = round(stats[key])
        state["last_hour_stats"] = stats
        conn.close()
    except Exception as e:
        state["metrics_error"] = str(e)

    return jsonify(state)


# ---------------------------------------------------------------------------
# Routes — Hume EVI token (used by src/adapters/hume-evi.js)
# ---------------------------------------------------------------------------

@app.route("/api/hume/token", methods=["GET"])
def get_hume_token():
    """Return a short-lived Hume access token for EVI WebSocket connections.

    Returns 403 when Hume credentials are not configured — the frontend
    adapter treats this as 'Hume unavailable' rather than an error.
    """
    api_key = os.getenv("HUME_API_KEY")
    secret_key = os.getenv("HUME_SECRET_KEY")

    if not api_key or not secret_key:
        return jsonify({"error": "Hume API credentials not configured", "available": False}), 403

    try:
        credentials = f"{api_key}:{secret_key}"
        encoded = base64.b64encode(credentials.encode()).decode()
        response = requests.post(
            "https://api.hume.ai/oauth2-cc/token",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {encoded}",
            },
            data={"grant_type": "client_credentials"},
            timeout=10,
        )
        if response.status_code != 200:
            logger.error(f"Hume token request failed: {response.status_code} — {response.text}")
            return jsonify({"error": "Failed to get Hume access token", "available": False}), 500
        token_data = response.json()
        return jsonify({
            "access_token": token_data.get("access_token"),
            "expires_in": token_data.get("expires_in", 3600),
            "config_id": os.getenv("HUME_CONFIG_ID"),
            "available": True,
        })
    except Exception as e:
        logger.error(f"Hume token error: {e}")
        return jsonify({"error": "Failed to retrieve token", "available": False}), 500


# ---------------------------------------------------------------------------
# Routes — xAI Grok Realtime config (used by src/adapters/xai-realtime.js)
# ---------------------------------------------------------------------------

@app.route("/api/xai/config", methods=["GET"])
def get_xai_config():
    """Check whether xAI Realtime is configured server-side.

    Returns {"available": true} when XAI_API_KEY is set.
    The frontend adapter calls this during init so it can surface a helpful
    message instead of silently failing on WebSocket connect.
    """
    api_key = os.getenv("XAI_API_KEY")
    return jsonify({"available": bool(api_key)})


# ---------------------------------------------------------------------------
# Routes — STT (Speech-to-Text)
# ---------------------------------------------------------------------------

@app.route("/api/stt/groq", methods=["POST"])
def groq_stt():
    """Transcribe audio using Groq Whisper Large v3 Turbo (cloud, fast)."""
    from app.talk.tts import get_groq_client as _get_groq_client

    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    audio_file = request.files["audio"]
    groq = _get_groq_client()
    if not groq:
        return jsonify({"error": "Groq client not available — check GROQ_API_KEY"}), 500

    try:
        audio_bytes = audio_file.read()
        audio_tuple = (
            audio_file.filename or "audio.webm",
            audio_bytes,
            audio_file.content_type or "audio/webm",
        )
        transcription = groq.audio.transcriptions.create(
            file=audio_tuple,
            model="whisper-large-v3-turbo",
            response_format="verbose_json",
            language="en",
            temperature=0,
            prompt="",
        )
        # Filter segments with high no_speech_prob or low confidence (Whisper hallucinations)
        import re as _re
        segments = getattr(transcription, 'segments', None)
        if segments:
            filtered_texts = []
            for seg in segments:
                _nsp = seg.get('no_speech_prob', 0) if isinstance(seg, dict) else getattr(seg, 'no_speech_prob', 0)
                _alp = seg.get('avg_logprob', 0) if isinstance(seg, dict) else getattr(seg, 'avg_logprob', 0)
                _stxt = (seg.get('text', '') if isinstance(seg, dict) else seg.text).strip()
                # Reject: high no-speech probability OR very low confidence
                if _nsp >= 0.2:
                    logger.debug(f"Groq STT: dropping segment (no_speech_prob={_nsp:.2f}): {_stxt!r}")
                    continue
                if _alp < -1.0:
                    logger.debug(f"Groq STT: dropping segment (avg_logprob={_alp:.2f}): {_stxt!r}")
                    continue
                filtered_texts.append(_stxt)
            text = ' '.join(filtered_texts).strip()
        else:
            text = (transcription.text or "").strip()
        logger.info(f"Groq STT: {text!r}")

        # --- Whisper hallucination filtering ---
        _WHISPER_HALLUCINATIONS = {
            "thank you", "thanks for watching", "thanks for listening",
            "i'm here with closed captioning", "closed captioning",
            "subscribe", "please subscribe", "like and subscribe",
            "you", "bye", "the end", "subtitles by", "translated by",
            "voice command for ai assistant", "voice command for ai",
            "alright", "all right", "okay", "ok", "yeah", "yes",
            "um", "uh", "hmm", "huh", "oh", "ah",
            "so", "well", "right", "sure", "hey",
            "thanks", "thank you so much",
            "i don't know", "i'm sorry",
        }
        # Substrings that indicate prompt-echo or known garbage
        _HALLUCINATION_SUBSTRINGS = [
            "voice command for ai",
            "thanks for watching", "thanks for listening",
            "like and subscribe", "please subscribe",
            "subtitles by", "translated by", "closed captioning",
            "coupo foundation",  # known recurring hallucination
        ]
        text_lower = text.lower().rstrip('.!?,;:')
        _meaningful = _re.sub(r'[^a-zA-Z0-9]', '', text)

        def _is_hallucination(t, t_lower):
            # Exact match against known phrases
            if t_lower in _WHISPER_HALLUCINATIONS:
                return True
            # Too short to be real speech
            if len(_meaningful) < 3:
                return True
            # Prompt text or known garbage appears anywhere in transcription
            for sub in _HALLUCINATION_SUBSTRINGS:
                if sub in t_lower:
                    return True
            # Repetitive pattern: same word/phrase repeated many times
            words = _re.findall(r'[a-zA-Z]+', t)
            if len(words) >= 4:
                from collections import Counter
                counts = Counter(w.lower() for w in words)
                most_common_count = counts.most_common(1)[0][1]
                if most_common_count / len(words) >= 0.5:
                    return True
            return False

        if _is_hallucination(text, text_lower):
            logger.info(f"Groq STT: FILTERED hallucination/garbage: {text!r}")
            return jsonify({"transcript": "", "success": True, "filtered": True})

        return jsonify({"transcript": text, "success": True})
    except Exception as e:
        logger.error(f"Groq STT error: {e}")
        return jsonify({"error": "Speech-to-text failed"}), 500


@app.route("/api/stt/deepgram/token", methods=["GET"])
def deepgram_stt_token():
    """Return the Deepgram API key for browser-side WebSocket streaming.

    The browser needs the key to open a direct WebSocket to Deepgram's
    live transcription API.  The key is passed via the WebSocket sub-protocol
    header so it never appears in URLs or logs.

    TODO(scoped-key): Deepgram supports scoped / short-lived project keys via
    its /v1/projects/{id}/keys grant API. We should mint a temporary key with
    only 'usage:write' scope + a short TTL per session instead of handing out
    the long-lived project key. Until that helper exists we return the
    configured key ONLY to authenticated callers (Clerk session or agent key).

    SECURITY: the raw key must never be returned unauthenticated. The public
    allowlist no longer exposes /api/stt/* (require_auth gates it), and this
    in-handler check is defense-in-depth so the key can't leak even if the
    gate is ever loosened.
    """
    # Defense-in-depth auth check (only enforced when Clerk auth is configured;
    # local/self-hosted mode with no Clerk key runs fully open per app.py).
    _clerk_configured = bool(
        (os.getenv("CLERK_PUBLISHABLE_KEY") or os.getenv("VITE_CLERK_PUBLISHABLE_KEY", "")).strip()
    )
    if _clerk_configured:
        _agent_key = os.environ.get("AGENT_API_KEY", "").strip()
        _is_agent = bool(_agent_key) and request.headers.get("X-Agent-Key") == _agent_key
        if not _is_agent:
            from app.people.auth import get_token_from_request, verify_clerk_token
            _token = get_token_from_request()
            _user = verify_clerk_token(_token) if _token else None
            if not _user:
                return jsonify({"error": "Unauthorized", "code": "auth_required"}), 401

    api_key = os.environ.get("DEEPGRAM_API_KEY", "")
    if not api_key:
        return jsonify({"error": "DEEPGRAM_API_KEY not configured"}), 500
    return jsonify({"token": api_key})


@app.route("/api/stt/deepgram", methods=["POST"])
def deepgram_stt():
    """Transcribe audio using Deepgram Nova-2 API (reliable, low-cost)."""
    import re as _re

    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    api_key = os.environ.get("DEEPGRAM_API_KEY", "")
    if not api_key:
        return jsonify({"error": "DEEPGRAM_API_KEY not configured"}), 500

    audio_file = request.files["audio"]
    try:
        audio_bytes = audio_file.read()
        content_type = audio_file.content_type or "audio/webm"

        import requests as _requests
        resp = _requests.post(
            "https://api.deepgram.com/v1/listen",
            params={
                "model": "nova-2",
                "language": "en",
                "smart_format": "true",
                "punctuate": "true",
            },
            headers={
                "Authorization": f"Token {api_key}",
                "Content-Type": content_type,
            },
            data=audio_bytes,
            timeout=15,
        )

        # JamBot Books: Deepgram uses `requests` (no httpx SDK to attach), so
        # record the STT call explicitly (file-drop leg). Fire-and-forget.
        try:
            from services.jambot_books_hook import record_provider_call
            record_provider_call('deepgram', endpoint='/v1/listen', op='stt',
                                 units=str(len(audio_bytes)), status=resp.status_code,
                                 model='nova-2')
        except Exception:
            pass

        if resp.status_code != 200:
            logger.error(f"Deepgram API error {resp.status_code}: {resp.text[:300]}")
            return jsonify({"error": f"Deepgram API error: {resp.status_code}"}), 502

        result = resp.json()
        channels = result.get("results", {}).get("channels", [])
        if not channels:
            return jsonify({"transcript": "", "success": True})

        alt = channels[0].get("alternatives", [{}])[0]
        text = alt.get("transcript", "").strip()
        confidence = alt.get("confidence", 0)

        logger.info(f"Deepgram STT: {text!r} (confidence={confidence:.2f})")

        # Low confidence filter
        if confidence < 0.3 and text:
            logger.info(f"Deepgram STT: FILTERED low confidence ({confidence:.2f}): {text!r}")
            return jsonify({"transcript": "", "success": True, "filtered": True})

        # Hallucination filtering (same as Groq)
        _HALLUCINATIONS = {
            "thank you", "thanks for watching", "thanks for listening",
            "subscribe", "please subscribe", "like and subscribe",
            "the end", "subtitles by", "translated by", "closed captioning",
            "voice command for ai assistant", "voice command for ai",
            "thanks", "thank you so much",
        }
        _HALLUCINATION_SUBSTRINGS = [
            "voice command for ai", "thanks for watching", "thanks for listening",
            "like and subscribe", "please subscribe",
            "subtitles by", "translated by", "closed captioning",
        ]
        text_lower = text.lower().rstrip('.!?,;:')
        meaningful = _re.sub(r'[^a-zA-Z0-9]', '', text)

        if text_lower in _HALLUCINATIONS:
            logger.info(f"Deepgram STT: FILTERED hallucination: {text!r}")
            return jsonify({"transcript": "", "success": True, "filtered": True})
        if len(meaningful) < 3:
            logger.info(f"Deepgram STT: FILTERED too short: {text!r}")
            return jsonify({"transcript": "", "success": True, "filtered": True})
        for sub in _HALLUCINATION_SUBSTRINGS:
            if sub in text_lower:
                logger.info(f"Deepgram STT: FILTERED hallucination substring: {text!r}")
                return jsonify({"transcript": "", "success": True, "filtered": True})

        return jsonify({"transcript": text, "success": True, "confidence": confidence})
    except Exception as e:
        logger.error(f"Deepgram STT error: {e}")
        return jsonify({"error": "Speech-to-text failed"}), 500


@app.route("/api/stt/local", methods=["POST"])
def local_stt():
    """Transcribe audio using local Faster-Whisper with Silero VAD.

    Requires faster-whisper and ffmpeg. Uses the 'tiny' model to keep
    memory usage low.
    """
    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    audio_file = request.files["audio"]
    audio_bytes = audio_file.read()

    # PREFERRED PATH: the shared jambot-parakeet service. One ~680MB model for
    # the whole fleet instead of a copy per OVU container, and it does its own
    # ffmpeg normalisation. Falls through to the in-process path below only if
    # the service is unreachable — a missing shared service degrades, it does
    # not break voice.
    _text = _parakeet_transcribe(audio_bytes, audio_file.filename or "audio.webm")
    if _text is not None:
        # the length only: what people say in a call or a room does not belong in the server log
        logger.info("Local STT (parakeet): %d characters", len(_text))
        return jsonify({"transcript": _text, "success": True, "engine": "parakeet-tdt-0.6b-v3"})

    with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name

    try:
        wav_path = tmp_path.replace(".webm", ".wav")
        # fixed argv over server-private temp files (tempfile -> private dir); scrubbed env
        from app.files.safe_proc import minimal_env as _minimal_env
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", tmp_path, "-ar", "16000", "-ac", "1", "-f", "wav", wav_path],
            capture_output=True,
            timeout=10,
            env=_minimal_env(),
        )
        if result.returncode != 0:
            logger.warning(f"FFmpeg conversion failed, transcribing original: {result.stderr.decode()}")
            wav_path = tmp_path

        segments, info = get_whisper_model().transcribe(
            wav_path,
            language="en",
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500, "threshold": 0.5},
        )
        transcript = " ".join(seg.text for seg in segments).strip()
        logger.info("Local STT: %d characters (%.1fs)", len(transcript), info.duration)
        return jsonify({"transcript": transcript, "success": True})
    except Exception as e:
        logger.error(f"Local STT error: {e}")
        return jsonify({"error": "Speech-to-text failed"}), 500
    finally:
        for f in [tmp_path, tmp_path.replace(".webm", ".wav")]:
            try:
                os.unlink(f)
            except OSError:
                pass


@app.route("/api/stt/external", methods=["POST"])
def external_stt():
    """Transcribe audio using an external STT service (bring your own).

    Sends audio to the URL configured in STT_API_URL. Supports OpenAI-compatible
    and generic Whisper ASR formats. Configure via .env or admin panel.
    """
    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    audio_file = request.files["audio"]
    audio_bytes = audio_file.read()
    language = request.form.get("language", "en")

    try:
        from app.talk.providers.stt.external_provider import ExternalSTTProvider
        provider = ExternalSTTProvider()
        result = provider.transcribe(audio_bytes, language=language)

        if not result.text:
            return jsonify({"transcript": "", "success": True, "filtered": True})

        return jsonify({
            "transcript": result.text,
            "success": True,
            "confidence": result.confidence,
            "duration_ms": result.duration_ms,
        })
    except Exception as e:
        logger.error(f"External STT error: {e}")
        return jsonify({"error": f"External STT failed: {e}"}), 500


# ---------------------------------------------------------------------------
# Routes — web search
# ---------------------------------------------------------------------------

@app.route("/api/search/brave", methods=["GET"])
def brave_search():
    """Web search via Brave Search API. Requires BRAVE_API_KEY in .env."""
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify({"error": "No query provided"}), 400

    brave_api_key = os.getenv("BRAVE_API_KEY")
    if not brave_api_key:
        return jsonify({"error": "BRAVE_API_KEY not configured"}), 500

    try:
        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={"Accept": "application/json", "X-Subscription-Token": brave_api_key},
            params={"q": query, "count": 10, "search_lang": "en", "freshness": "pw"},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        results = [
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "description": r.get("description", ""),
            }
            for r in data.get("web", {}).get("results", [])[:5]
        ]
        return jsonify({"query": query, "results": results, "success": True})
    except Exception as e:
        logger.error(f"Brave Search error: {e}")
        return jsonify({"error": "Search failed"}), 500


@app.route("/api/search", methods=["GET", "POST"])
def web_search():
    """Web search via DuckDuckGo routed through residential SOCKS5 proxy."""
    import urllib.parse
    from html.parser import HTMLParser

    if request.method == "POST":
        query = (request.get_json() or {}).get("query")
    else:
        query = request.args.get("query")

    if not query:
        return jsonify({"error": "query required"}), 400

    class _DDGParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.results = []
            self._current = {}
            self._capture = False
            self._text = ""

        def handle_starttag(self, tag, attrs):
            d = dict(attrs)
            if tag == "a" and d.get("class") == "result__a":
                self._current = {"url": d.get("href", ""), "title": "", "snippet": ""}
                self._capture = True
            elif tag == "a" and d.get("class") == "result__snippet":
                self._capture = True

        def handle_endtag(self, tag):
            if tag == "a" and self._capture:
                if self._current and not self._current.get("title"):
                    self._current["title"] = self._text.strip()
                elif self._current.get("title") and not self._current.get("snippet"):
                    self._current["snippet"] = self._text.strip()
                    if self._current["title"] and self._current["url"]:
                        self.results.append(self._current)
                    self._current = {}
                self._capture = False
                self._text = ""

        def handle_data(self, data):
            if self._capture:
                self._text += data

    # Route through residential proxy (avoids datacenter IP blocks)
    proxy_server = os.getenv("BROWSE_PROXY_SERVER", "")
    session_proxies = {"http": proxy_server, "https": proxy_server} if proxy_server else None

    try:
        encoded = urllib.parse.quote_plus(query)
        resp = requests.get(
            f"https://html.duckduckgo.com/html/?q={encoded}",
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
            proxies=session_proxies,
            timeout=15,
        )
        resp.raise_for_status()
        html = resp.text
        parser = _DDGParser()
        parser.feed(html)
        results = parser.results[:5]
        return jsonify({"query": query, "results": results, "success": True})
    except Exception as e:
        logger.error(f"DuckDuckGo search error: {e}")
        return jsonify({"error": "Search failed"}), 500


# ---------------------------------------------------------------------------
# Routes — usage quotas
# ---------------------------------------------------------------------------

@app.route("/api/usage/<user_id>", methods=["GET"])
def check_usage(user_id):
    """Return the current month's usage for a user."""
    # Clerk-authenticated users may only query their own usage.
    # Internal agent calls (X-Agent-Key, no g.clerk_user_id) are trusted.
    authenticated_user = g.get('clerk_user_id')
    if authenticated_user and authenticated_user != user_id:
        return jsonify({'error': 'Unauthorized', 'code': 'user_mismatch'}), 403
    if user_id in UNLIMITED_USERS:
        return jsonify({
            "user_id": user_id,
            "used": get_user_usage(user_id),
            "limit": -1,
            "remaining": -1,
            "allowed": True,
            "unlimited": True,
        })
    count = get_user_usage(user_id)
    return jsonify({
        "user_id": user_id,
        "used": count,
        "limit": MONTHLY_LIMIT,
        "remaining": max(0, MONTHLY_LIMIT - count),
        "allowed": count < MONTHLY_LIMIT,
    })


@app.route("/api/usage/<user_id>/increment", methods=["POST"])
def track_usage(user_id):
    """Increment usage count for a user (called after each agent response)."""
    authenticated_user = g.get('clerk_user_id')
    if authenticated_user and authenticated_user != user_id:
        return jsonify({'error': 'Unauthorized', 'code': 'user_mismatch'}), 403
    if user_id in UNLIMITED_USERS:
        increment_usage(user_id)
        return jsonify({
            "user_id": user_id,
            "used": get_user_usage(user_id),
            "limit": -1,
            "remaining": -1,
            "unlimited": True,
        })
    count = get_user_usage(user_id)
    if count >= MONTHLY_LIMIT:
        return jsonify({"error": "Monthly limit reached", "used": count, "limit": MONTHLY_LIMIT}), 429
    increment_usage(user_id)
    new_count = count + 1
    return jsonify({
        "user_id": user_id,
        "used": new_count,
        "limit": MONTHLY_LIMIT,
        "remaining": max(0, MONTHLY_LIMIT - new_count),
    })


# ---------------------------------------------------------------------------
# Routes — server commands (whitelisted)
# ---------------------------------------------------------------------------

ALLOWED_COMMANDS = {
    "git_status":     {"cmd": ["git", "status"],                                "desc": "Git working tree status"},
    "git_log":        {"cmd": ["git", "log", "--oneline", "-10"],               "desc": "Last 10 commits"},
    "disk_usage":     {"cmd": ["df", "-h", "/"],                                "desc": "Disk usage"},
    "memory":         {"cmd": ["free", "-h"],                                   "desc": "Memory usage"},
    "uptime":         {"cmd": ["uptime"],                                       "desc": "System uptime"},
    "date":           {"cmd": ["date"],                                         "desc": "Current date/time"},
    "whoami":         {"cmd": ["whoami"],                                       "desc": "Current user"},
    "nginx_status":   {"cmd": ["systemctl", "status", "nginx", "--no-pager"],   "desc": "Nginx status"},
    "service_status": {"cmd": ["systemctl", "status", "openvoiceui", "--no-pager"], "desc": "OpenVoiceUI service status"},
    "network":        {"cmd": ["ss", "-tuln"],                                  "desc": "Active network listeners"},
    "processes":      {"cmd": ["ps", "aux", "--sort=-%cpu"],                    "desc": "Running processes by CPU"},
    "hostname":       {"cmd": ["hostname"],                                     "desc": "Server hostname"},
    "ip_address":     {"cmd": ["hostname", "-I"],                               "desc": "Server IP addresses"},
}

_COMMAND_KEYWORDS = {
    "git": "git_status", "commit": "git_log", "disk": "disk_usage",
    "space": "disk_usage", "memory": "memory", "ram": "memory",
    "time": "date", "date": "date", "nginx": "nginx_status",
    "web": "nginx_status", "service": "service_status",
    "openvoiceui": "service_status", "network": "network",
    "ports": "network", "process": "processes", "cpu": "processes",
    "running": "processes", "host": "hostname", "ip": "ip_address",
    "address": "ip_address", "uptime": "uptime",
}


@app.route("/api/command", methods=["GET", "POST"])
def run_command():
    """Run a whitelisted server command. Accepts a command key or natural language."""
    if request.method == "POST":
        command = (request.get_json() or {}).get("command")
    else:
        command = request.args.get("command")

    if not command:
        return jsonify({
            "available_commands": [{"name": k, "description": v["desc"]} for k, v in ALLOWED_COMMANDS.items()],
        })

    key = command.lower().replace(" ", "_").replace("-", "_")
    matched = key if key in ALLOWED_COMMANDS else next(
        (v for k, v in _COMMAND_KEYWORDS.items() if k in key), None
    )

    if not matched:
        return jsonify({"error": "command not in whitelist", "available": list(ALLOWED_COMMANDS.keys())}), 400

    cmd_info = ALLOWED_COMMANDS[matched]
    try:
        # fixed, whitelisted argv only (the caller picks a KEY, never text that reaches
        # argv); no shell; and no server secrets in the child's environment
        from app.files.safe_proc import minimal_env as _minimal_env
        result = subprocess.run(
            cmd_info["cmd"],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(Path(__file__).parent.parent),
            env=_minimal_env(),
        )
        output = (result.stdout.strip() or result.stderr.strip())[:1500]
        return jsonify({
            "command": matched,
            "description": cmd_info["desc"],
            "output": output,
            "return_code": result.returncode,
        })
    except subprocess.TimeoutExpired:
        return jsonify({"error": f"'{matched}' timed out after 30s"}), 504
    except Exception as e:
        logger.error(f"Command error ({matched}): {e}")
        return jsonify({"error": "Command execution failed"}), 500


@app.route("/api/commands", methods=["GET"])
def list_commands():
    """List all whitelisted commands."""
    return jsonify({
        "commands": [{"name": k, "description": v["desc"]} for k, v in ALLOWED_COMMANDS.items()]
    })


# ---------------------------------------------------------------------------
# Routes — file upload
# ---------------------------------------------------------------------------

@app.route("/api/upload", methods=["POST"])
def upload_file():
    """Upload a file for the voice agent (images, text, code, etc.)."""
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "No filename"}), 400

    allowed_exts = {
        ".png", ".jpg", ".jpeg", ".gif", ".webp",
        ".pdf", ".txt", ".md", ".json", ".csv",
        ".html", ".js", ".py", ".ts", ".css",
    }
    ext = Path(file.filename).suffix.lower()
    if ext not in allowed_exts:
        return jsonify({"error": f"File type '{ext}' not allowed"}), 400

    safe_name = re.sub(r"[^\w\-.]", "_", file.filename)[:80]
    save_name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe_name}"
    save_path = UPLOADS_DIR / save_name
    from app.files.safe_open import Anchored as _Anchored
    with _Anchored(UPLOADS_DIR, save_name).open('wb') as _out:   # no-follow (uploads/ is agent-writable)
        file.save(_out)

    is_image = ext in {".png", ".jpg", ".jpeg", ".gif", ".webp"}
    result = {
        "filename": save_name,
        "original_name": file.filename,
        "path": str(save_path),
        "type": "image" if is_image else "text",
        "size": save_path.stat().st_size,
        "url": f"/uploads/{save_name}",
    }
    if not is_image and ext != ".pdf":
        try:
            with _Anchored(UPLOADS_DIR, save_name).open('r', errors='replace') as _pf:
                result["content_preview"] = _pf.read(2000)
        except Exception:
            pass

    logger.info(f"Upload: {file.filename} → {save_path} ({result['size']} bytes)")
    return jsonify(result)


# GET /api/uploads (the uploads listing) lives in routes/static_files.py::list_uploads, behind
# the same uploads gate as the files themselves.


# ---------------------------------------------------------------------------
# Z.AI direct fallback — voice path (glm-5-flash)
# ---------------------------------------------------------------------------

def get_zai_direct_response(message: str, session_id: str = None) -> str:
    """Call Z.AI glm-5-flash directly for voice fallback (no tools, no gateway)."""
    import urllib.request as _urlreq
    import json as _json
    zai_key = os.getenv("ZAI_API_KEY", "")
    if not zai_key:
        logger.warning("get_zai_direct_response: ZAI_API_KEY not set")
        return None
    payload = _json.dumps({
        "model": "glm-5-flash",
        "messages": [{"role": "user", "content": message}],
        "max_tokens": 512,
        "temperature": 0.7,
    }).encode()
    req = _urlreq.Request(
        "https://api.z.ai/api/paas/v4/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {zai_key}", "Content-Type": "application/json"},
    )
    try:
        with _urlreq.urlopen(req, timeout=30) as r:
            d = _json.load(r)
        msg = d["choices"][0]["message"]
        if msg.get("reasoning_content") and not msg.get("content"):
            return None  # thinking-only block — treat as empty
        return msg.get("content", "").strip() or None
    except Exception as exc:
        logger.error(f"get_zai_direct_response failed: {exc}")
        return None


# ---------------------------------------------------------------------------
# WebSocket — Gateway proxy (/ws/clawdbot)
# ---------------------------------------------------------------------------

from app.talk.tts import generate_tts_b64 as _generate_tts_b64


def _push_tts_args() -> dict:
    """The ACTIVE PROFILE's engine + voice for audio the server speaks on its own (pushes, WS proxy).

    These paths used to call _generate_tts_b64(text, voice="M1") with no provider: groq (the default
    engine) + "M1" (a supertonic MALE voice) -> the speak-time mismatch map -> groq/troy. Every push
    came out in a male voice whatever the profile said (one tenant 2026-11-15: profile groq/autumn,
    owner on a live call: "You are a male's voice I want Chloe's voice back"). It went unheard until
    #585 opened the push socket in every voice mode. The browser's own turns already send the profile
    voice; this makes server-initiated audio match. No profile -> the old call, unchanged.
    """
    try:
        import app.people.profiles_routes as _profiles_mod
        from app.people.profiles.manager import get_profile_manager
        prof = get_profile_manager().get_profile(_profiles_mod._active_profile_id)
        v = getattr(prof, "voice", None)
        if v is not None and getattr(v, "voice_id", None):
            return {"voice": v.voice_id, "tts_provider": getattr(v, "tts_provider", None) or "groq"}
    except Exception as exc:
        logger.warning(f"push TTS: active profile voice unavailable ({exc.__class__.__name__}) — default voice")
    return {"voice": "M1"}


def _tts_bytes(text: str) -> bytes:
    """Generate TTS audio bytes for the WebSocket proxy."""
    b64 = _generate_tts_b64(text, **_push_tts_args())
    if b64 is None:
        raise RuntimeError("TTS generation returned no audio")
    return base64.b64decode(b64)


# ---------------------------------------------------------------------------
# Proactive push — agent-initiated messages to connected browsers
# ---------------------------------------------------------------------------
# Registry of live /ws/clawdbot browser sockets. When a subagent finishes
# after the originating HTTP stream closed, the gateway layer's orphan
# continuation (provided by the gateway add-on) collects the agent's follow-up
# and calls push_proactive_message() — closing the "I'll let you know when
# it's done" loop that previously never fired.

# ws -> outbound queue.Queue. flask_sock's ws.send() is NOT thread-safe, so
# proactive pushes (generated on the gateway daemon thread) must NOT call
# ws.send() directly while the socket's own bridge loop is also writing
# (keepalives, TTS) — interleaved frames corrupt the push channel (WS-2).
# Instead every producer ENQUEUES here; each /ws/clawdbot connection's own
# writer coroutine is the ONLY thread that touches its ws.send().
_push_clients_lock = threading.Lock()
_push_clients: dict = {}          # ws -> queue.Queue
_push_client_session: dict = {}   # ws -> last sessionKey the browser declared (WS-9)
# ws -> time.monotonic() of the tab's last "I am visible" report. A hidden tab
# still receives the push (it shows on return), but only a tab that said it was
# visible within _PUSH_VISIBLE_TTL_S counts as "seen", so a tab left open in the
# background never swallows the offline relay to the owner. The browser
# re-reports about every 20 s while connected (src/core/pushChannel.js), so a
# sleeping laptop's socket stops counting within a minute even while TCP still
# thinks it is open. A socket that never reports (the /ws/clawdbot bridge, which
# the client does not report on) is never "seen".
_push_client_visible: dict = {}
# ws -> the Clerk user id that opened the socket (None when Clerk is off). The
# platform operator is on every tenant's ALLOWED_USER_IDS; his tab still gets
# the push but never counts as the owner having seen it.
_push_client_user: dict = {}
_PUSH_VISIBLE_TTL_S = 60.0
# ws -> {"heard": last report, "used": last time it was in view or playing (both time.monotonic()),
# "playing": bool}. Decides which window a pushed music command goes to.
_push_client_state: dict = {}
_PUSH_HEARD_TTL_S = 130.0   # a browser may slow a hidden tab's 20 s report to once a minute
_PUSH_PLAYING_TTL_S = 45.0  # not one that plays: with two of its reports missed it is gone
_push_receipt_lock = threading.Lock()  # serialize JSONL appends (WS-10)


def _register_push_client(ws, user_id=None):
    """Register a browser socket and return its outbound queue.

    It starts NOT visible: only a recent visibility report from the browser
    makes it count as seen."""
    q = queue.Queue()
    with _push_clients_lock:
        _push_clients[ws] = q
        _push_client_visible.pop(ws, None)
        _push_client_state.pop(ws, None)
        _push_client_user[ws] = user_id
        n = len(_push_clients)
    logger.info(f"Proactive push: client registered ({n} connected)")
    try:
        from app.talk.proactive_push import notify_browser_connected
        notify_browser_connected()
    except Exception:
        pass
    return q


def _unregister_push_client(ws):
    with _push_clients_lock:
        q = _push_clients.pop(ws, None)
        _push_client_session.pop(ws, None)
        _push_client_visible.pop(ws, None)
        _push_client_user.pop(ws, None)
        _push_client_state.pop(ws, None)
    if q is not None:
        # Wake the socket's writer so it can observe the shutdown and exit.
        try:
            q.put_nowait(None)
        except Exception:
            pass


def _push_queue_for(ws):
    with _push_clients_lock:
        return _push_clients.get(ws)


def _note_push_client_session(ws, session_key):
    """Record the sessionKey a browser is working under so proactive pushes
    can be scoped to the right tab (WS-9)."""
    if not session_key:
        return
    with _push_clients_lock:
        if ws in _push_clients:
            _push_client_session[ws] = session_key


def _set_push_client_visible(ws, visible, playing=False):
    """Record the browser's report: document.visibilityState, and whether its player plays.

    A visible report stamps the time; a hidden one clears it."""
    with _push_clients_lock:
        if ws in _push_clients:
            now = time.monotonic()
            state = _push_client_state.setdefault(ws, {"used": 0.0, "playing": False})
            # in view or playing, now or until this report: it was used just now
            if visible or playing or state["playing"] or ws in _push_client_visible:
                state["used"] = now
            state.update(heard=now, playing=playing)
            if visible:
                _push_client_visible[ws] = time.monotonic()
            else:
                _push_client_visible.pop(ws, None)
            # A window told to start a song now plays it: only now do the ones it takes over from stop.
            waiting = state.pop("takes_over", None) if playing else None
            if waiting and now <= waiting[1]:
                quiet = json.dumps({"type": "proactive_message", "text": "", "sessionKey": None, "quiet": True,
                                    "ts": time.time(), "id": uuid.uuid4().hex})
                for other in waiting[0]:
                    if other in _push_clients and _push_client_state.get(other, {}).get("playing"):
                        _push_clients[other].put_nowait(quiet)
    if visible:
        try:
            from app.talk.proactive_push import notify_browser_connected
            notify_browser_connected()
        except Exception:
            pass


def _push_user_is_operator(user_id):
    """True for a user whose open tab must NOT count as the owner having seen a push.

    That is the platform operator (PLATFORM_ADMIN_USER_IDS, app/people/auth.py) and
    anyone in PUSH_NON_OWNER_USER_IDS: the sub-host operators jambot-create-user.sh
    adds to every tenant's ALLOWED_USER_IDS (SUBHOST_CLERK_IDS). Neither is the
    tenant's owner, so a result reaching only their tab must still be relayed.
    PUSH_NON_OWNER_USER_IDS grants nothing; it only stops a tab counting as seen.
    It is read per call (pushes are rare) so the value in the container env is
    the one used.

    Not ADMIN_USER_IDS: that set holds the tenant OWNER too (jambot-create-user.sh
    writes owner + platform admin), and the owner is exactly who must count. No
    per-tenant owner id exists to compare against (measured 2026-11-14: the first
    ALLOWED/ADMIN id is the platform admin on 18 of 24 tenants)."""
    if not user_id:
        return False
    raw = os.getenv("PUSH_NON_OWNER_USER_IDS", "")
    if user_id in {u.strip() for u in raw.split(",") if u.strip()}:
        return True
    try:
        from app.people.auth import is_platform_admin
    except Exception:
        return False
    return is_platform_admin(user_id)


def _push_client_seen(user_id, visible_at, now):
    """Would the owner have seen a push that reached this socket?"""
    if visible_at is None or now - visible_at > _PUSH_VISIBLE_TTL_S:
        return False
    return not _push_user_is_operator(user_id)


# push id -> (Clerk user id it was sent to, queue the browser's answer goes into)
_push_ack_waiters: dict = {}


def push_app_control(user_id, push_id, text, speak=True, timeout=5.0):
    """Let an agent act in ONE window of this user, outside a turn, and learn what really happened.

    Tags in `text` run in the browser (web/core/appControl.js); the words around them are shown and
    spoken once the tags have worked. The newest window in view gets it, else the newest one open.
    -> {"result": "delivered" | "app not open" | "cannot tell" | "failed", "note": ..., "why": ...}
    "delivered" comes from the browser alone, never from having put a frame on a socket.
    With tags and words, "result" is the command's and "note" also says what became of the words."""
    now = time.monotonic()
    with _push_clients_lock:
        mine = [(ws, q) for ws, q in _push_clients.items() if user_id and _push_client_user.get(ws) == user_id]
        seen = [(ws, q) for ws, q in mine
                if now - _push_client_visible.get(ws, float("-inf")) <= _PUSH_VISIBLE_TTL_S]
    if not mine:
        return {"result": "app not open"}
    window = (seen or mine)[-1][1]
    tag = re.compile(r"\[[A-Z_]+(?::[^\[\]]*)?\]")
    tags = "".join(tag.findall(text))
    # what is left is shown and spoken, so nothing in it may look like a tag to the window, in any spelling
    words = re.sub(r"\s+", " ", re.sub(r"(?i)\[[a-z_]+(?::[^\]]*)?\]", " ", text)).strip()

    def stamped(frame, frame_id):
        return json.dumps({**frame, "id": frame_id, "ts": time.time()})

    def ask(frame, frame_id=push_id, wait=None):
        answers = queue.Queue()
        with _push_clients_lock:
            _push_ack_waiters[frame_id] = (user_id, answers)
        try:
            window.put_nowait(stamped(frame, frame_id))
            # making the voice may have used the time up already: the window still gets a moment to answer
            got = answers.get(timeout=max(1.5, timeout - (time.monotonic() - now)) if wait is None else wait)
        except queue.Empty:
            return {"result": "cannot tell"}
        finally:
            with _push_clients_lock:
                _push_ack_waiters.pop(frame_id, None)
        out = {k: str(got[k])[:300] for k in ("note", "why") if got.get(k)}
        return {"result": "delivered" if got.get("ok") is True else "failed", **out}

    def say(**extra):
        audio = None
        try:
            audio = _generate_tts_b64(words, **_push_tts_args())
        except Exception as e:
            logger.warning(f"App control: TTS failed ({e.__class__.__name__}), text only")
        return {"type": "proactive_message", "text": words, "audio": audio, "sessionKey": None, **extra}

    if not tags:
        if not speak or not words:
            return {"result": "failed", "why": "another agent is chosen in the app, so the words were left out"
                    if words else "nothing to do"}
        return ask(say(ack=True))
    # The voice is made while the command runs, and thrown away if the command does not work.
    voice = queue.Queue()
    if words and speak:
        threading.Thread(target=lambda: voice.put(say(ack=True)), daemon=True).start()

    def send_words():
        """Send the words and say what became of them, inside the time the caller already waits."""
        words_id, end = f"{push_id}-words", now + timeout
        try:
            frame = voice.get(timeout=max(0, end - time.monotonic()))
        except queue.Empty:
            threading.Thread(target=lambda: window.put_nowait(stamped(voice.get(), words_id)), daemon=True).start()
            return "the words are on their way, not confirmed"
        got = ask(frame, words_id, wait=max(0, end - time.monotonic()))
        if got["result"] == "delivered":
            return "the words were heard"
        if got["result"] == "failed":
            return f"words not heard: {got.get('why', 'the app did not say why')}"
        return "cannot tell whether the words were heard"

    out = ask({"type": "app_control", "text": tags})
    if words and out["result"] == "delivered":
        told = send_words() if speak else "the words were left out, another agent is chosen in the app"
        out["note"] = "; ".join(filter(None, (out.get("note"), told)))
    logger.info(f"App control {push_id}: {out['result']} ({len(mine)} windows, {len(seen)} in view)")
    return out


# Pushed words a window says it will not speak after all. Only these codes are taken, and the log
# line is written here: a window's own text is never logged.
_PUSH_DROP_REASONS = {"old": "they waited too long", "newer": "newer words were waiting",
                      "stopped": "stopped or hung up first"}
_PUSH_DROP_MAX = 30        # lines per user in ten minutes
_push_drop_times: dict = {}


def _log_push_drop(ws, data):
    push_id, reason = data.get("id"), data.get("reason")
    if not (isinstance(push_id, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", push_id)
            and isinstance(reason, str) and reason in _PUSH_DROP_REASONS):
        return
    now = time.monotonic()
    with _push_clients_lock:
        user_id = _push_client_user.get(ws)
        if not user_id or ws not in _push_clients:
            return
        times = [t for t in _push_drop_times.get(user_id, []) if now - t < 600]
        if len(times) >= _PUSH_DROP_MAX:
            return
        _push_drop_times[user_id] = times + [now]
    logger.info(f"Pushed words {push_id} not spoken: {_PUSH_DROP_REASONS[reason]}")


def _handle_push_client_frame(ws, msg):
    """Take one frame a browser sent on a push-registered socket. True if used."""
    try:
        data = json.loads(msg)
    except (TypeError, ValueError):
        return False
    if isinstance(data, dict) and data.get("type") == "visibility":
        _set_push_client_visible(ws, data.get("visible") is True, data.get("playing") is True)
        return True
    if isinstance(data, dict) and data.get("type") == "push_ack":
        with _push_clients_lock:
            user_id, answers = _push_ack_waiters.get(str(data.get("id"))) or (None, None)
            if answers is not None and _push_client_user.get(ws) == user_id:
                answers.put_nowait(data)
        return True
    if isinstance(data, dict) and data.get("type") == "push_drop":
        _log_push_drop(ws, data)
        return True
    return False


_PUSH_KEEPALIVE_S = 25.0


def _serve_push_socket(ws, keepalive_s=None, user_id=None):
    """Serve one browser's /ws/push socket until it closes.

    The push channel used to ride only on /ws/clawdbot, which the client opens
    only when the user SWITCHES transport to supertonic. Supertonic is already
    the default, so the switch never ran and no browser ever registered: every
    push fleet-wide logged "no connected browsers" (2026-11-14). This socket is
    push-only: no gateway bridge, so it does not depend on gateway health or on
    the voice mode, and the client opens it at app start.

    This (request) thread is the ONLY writer to ws (WS-2): it drains the queue
    and sends a keepalive when idle so proxies keep the socket open. A daemon
    reader thread takes the browser's visibility reports and unregisters the
    socket when it closes, which wakes the writer with the None sentinel.
    """
    keepalive_s = _PUSH_KEEPALIVE_S if keepalive_s is None else keepalive_s
    # Hidden until the browser says otherwise: a tab that never reports must
    # not stop the offline relay.
    q = _register_push_client(ws, user_id=user_id)

    def _reader():
        try:
            while True:
                msg = ws.receive()
                if msg is None:
                    break
                _handle_push_client_frame(ws, msg)
        except Exception:
            pass  # socket closed
        finally:
            _unregister_push_client(ws)

    threading.Thread(target=_reader, name="push-socket-reader", daemon=True).start()
    # A proactive push that arrives while this user's voice turn is open is
    # held until the turn ends (services/push_turn_hold.py). Fail-open: no
    # hold if the module cannot load.
    try:
        from app.talk.push_turn_hold import SocketHold
        hold = SocketHold(user_id, "ws/push")
    except Exception as e:
        logger.warning(f"Proactive push: turn hold unavailable ({e}) — pushes are not held")
        hold = None
    try:
        ws.send(json.dumps({"type": "push_ready", "ts": time.time()}))
        last_send = time.monotonic()
        while True:
            try:
                frame = q.get(timeout=hold.wait_s(keepalive_s) if hold else keepalive_s)
            except queue.Empty:
                frame = False  # nothing new (False: the queue never carries it)
            if frame is None:  # unregistered: socket closed
                break
            out = [frame] if frame is not False else []
            if hold is not None:
                try:
                    out = hold.offer(frame) if frame is not False else hold.due()
                except Exception as e:  # fail-open: write it now
                    logger.warning(f"Proactive push: turn hold failed ({e}) — writing unheld")
            if not out and frame is False and time.monotonic() - last_send >= keepalive_s:
                out = [json.dumps({"type": "keepalive", "ts": time.time()})]
            for f in out:
                ws.send(f)
                last_send = time.monotonic()
    except Exception:
        pass  # send failed: socket closed
    finally:
        if hold is not None:
            hold.lost_on_close()
        _unregister_push_client(ws)
        try:
            ws.close()
        except Exception:
            pass


def push_song_job(job: dict):
    """A song started / finished / failed (plugins/music/suno.py): tell every open page.

    Not speech: no TTS, no receipt, no session scoping, never held for a voice turn."""
    frame = json.dumps({**job, "type": "song_job"})
    with _push_clients_lock:
        targets = list(_push_clients.values())
    for q in targets:
        q.put_nowait(frame)


def push_proactive_message(text: str, session_key: str = None, run_id: str = None):
    """Broadcast an agent-initiated message to connected browsers.

    Called from a daemon thread (gateway loop side) — no Flask context.
    The raw text (with [CANVAS:...] etc. action tags intact) is sent so the
    client can dispatch the tags; TTS is generated from the tag-stripped text.

    Delivery is scoped (WS-9): if this frame carries a sessionKey AND a client
    has declared one, it is delivered only on a match; a client that never
    declared a sessionKey receives everything (backward compatible).

    Returns the number of browsers that SAW it: sockets whose tab reported
    visible within _PUSH_VISIBLE_TTL_S and that do not belong to the platform
    operator. Hidden, stale and operator tabs still get the frame but do not
    count, so a push only they received returns 0 and the gateway still relays
    it through the tenant's own agent. Every call writes a receipt — including delivered=0 when no browser is connected, so
    a completion that finished while the owner was away leaves a trace (the
    gateway then relays it through the tenant's own agent).
    """
    with _push_clients_lock:
        any_clients = bool(_push_clients)
    if not any_clients:
        # Checked before TTS so an unheard push does not pay for audio.
        logger.warning("Proactive push: no connected browsers — message not delivered "
                       f"(text: {text[:100]})")
        _write_push_receipt(text, session_key, 0, 0, run_id)
        return 0
    spoken = re.sub(r'\[[A-Z_]+(?::[^\]]*)?\]', '', text).strip()
    audio_b64 = None
    # A push is unprompted speech: a profile with conversation.speak_unprompted=false
    # gets it as text only (no TTS is paid for). Unreadable profile -> speak (default).
    try:
        from app.people.profiles_routes import speaks_unprompted
        if spoken and not speaks_unprompted():
            logger.info("Proactive push: text only (profile conversation.speak_unprompted=false)")
            spoken = ""
    except Exception:
        pass
    if spoken:
        try:
            audio_b64 = _generate_tts_b64(spoken, **_push_tts_args())
        except Exception as e:
            logger.warning(f"Proactive push: TTS failed ({e}) — sending text-only")
    payload = {
        "type": "proactive_message",
        "text": text,
        "audio": audio_b64,
        "sessionKey": session_key,
        "ts": time.time(),
        # One frame can reach a tab on two sockets (/ws/push and /ws/clawdbot);
        # the client plays each id once.
        "id": uuid.uuid4().hex,
    }
    frame = json.dumps(payload)
    with _push_clients_lock:
        targets = list(_push_clients.items())
        sessions = dict(_push_client_session)
        visible = dict(_push_client_visible)
        users = dict(_push_client_user)
        state = {ws: dict(s) for ws, s in _push_client_state.items()}
    now = time.monotonic()
    if not targets:  # last browser left while TTS was generating
        logger.warning("Proactive push: no connected browsers — message not delivered "
                       f"(text: {text[:100]})")
        _write_push_receipt(text, session_key, 0, 0, run_id)
        return 0
    # Music tags act by window, never the platform operator's. "Stop" written last: every window is
    # told to be quiet. A song to start: ONE window runs the tags (in view and already playing, else
    # the newest in view; with none in view, the one used last among those still reporting). Any other
    # that plays is told to be quiet only once the chosen one reports that it plays: it may refuse or
    # not find the song. "Next" alone goes to the window that plays. A frame carries "music" or "quiet".
    marks, player, playing = {}, None, []
    tags = [t.upper() for t in re.findall(
        r"\[(MUSIC_PLAY|MUSIC_STOP|MUSIC_NEXT|SPOTIFY|SOUNDCLOUD|BANDCAMP)[:\]]", text, re.I)]
    if tags:
        mine = [ws for ws, _ in targets
                if not (session_key and sessions.get(ws) and sessions[ws] != session_key)
                and not _push_user_is_operator(users.get(ws))]
        if tags[-1] == "MUSIC_STOP":
            marks = dict.fromkeys(mine, "quiet")
        elif mine:
            def reporting(ws):
                s = state.get(ws)
                return bool(s) and now - s["heard"] <= (_PUSH_PLAYING_TTL_S if s["playing"] else _PUSH_HEARD_TTL_S)

            def rank(ws):   # still reporting, then used last, then newest open
                return reporting(ws), state.get(ws, {}).get("used", 0.0), mine.index(ws)

            playing = [ws for ws in mine if reporting(ws) and state[ws]["playing"]]
            in_view = [ws for ws in mine
                       if reporting(ws) and _push_client_seen(users.get(ws), visible.get(ws), now)]
            if set(tags) == {"MUSIC_NEXT"} and playing:
                player = max(playing, key=rank)
            else:
                player = ([ws for ws in in_view if ws in playing] or in_view or [max(mine, key=rank)])[-1]
            marks = {player: "music"}
        with _push_clients_lock:
            for s in _push_client_state.values():
                s.pop("takes_over", None)   # what an earlier command was waiting for is out of date
            others = [ws for ws in playing if ws is not player]
            if others and player in _push_client_state:
                # 200 s: the app drops a frame older than 180 s, so a later report is not about this one
                _push_client_state[player]["takes_over"] = (others, now + 200.0)
    delivered = 0
    seen = 0
    for ws, q in targets:
        reg_key = sessions.get(ws)
        if session_key and reg_key and reg_key != session_key:
            continue  # WS-9: this push belongs to a different session/tab
        try:
            q.put_nowait(json.dumps({**payload, marks[ws]: True}) if ws in marks else frame)
            delivered += 1
            if _push_client_seen(users.get(ws), visible.get(ws), now):
                seen += 1
        except Exception:
            _unregister_push_client(ws)
    logger.info(f"Proactive push: enqueued to {delivered}/{len(targets)} clients "
                f"({seen} visible)")
    _write_push_receipt(text, session_key, delivered, len(targets), run_id, visible=seen)
    return seen


def push_proactive_error(error: str, session_key: str = None, run_id: str = None) -> int:
    """Broadcast a screen-only error notice when a detached turn failed with no text.

    Silent (no TTS, no canned spoken sentence). Raw internal error detail is logged
    server-side only; connected tabs receive a neutral `turn_error` frame so the person
    sees on screen that the turn failed. Returns count of visible non-operator tabs
    that received it.
    """
    logger.warning(
        "Proactive push turn error (session=%s run=%s): %s",
        session_key,
        run_id,
        str(error or "")[:200],
    )
    with _push_clients_lock:
        targets = list(_push_clients.items())
        sessions = dict(_push_client_session)
        visible = dict(_push_client_visible)
        users = dict(_push_client_user)
    if not targets:
        return 0
    frame = json.dumps({
        "type": "turn_error",
        "code": "turn_failed",
        "sessionKey": session_key,
        "runId": run_id,
        "ts": time.time(),
        "id": uuid.uuid4().hex,
    })
    now = time.monotonic()
    seen = 0
    for ws, q in targets:
        if session_key and sessions.get(ws) and sessions[ws] != session_key:
            continue
        try:
            q.put_nowait(frame)
            if _push_client_seen(users.get(ws), visible.get(ws), now):
                seen += 1
        except Exception:
            _unregister_push_client(ws)
    return seen


try:
    from app.talk.proactive_push import register_proactive_error_sink
    register_proactive_error_sink(push_proactive_error)
    logger.info("Proactive push error sink registered for gateway plugins")
except Exception as _e:
    logger.error(f"Failed to register proactive push error sink: {_e}")


_PUSH_RECEIPT_PATH = Path("/app/runtime/transcripts/.proactive-push.jsonl")


def _write_push_receipt(text, session_key, delivered, clients, run_id=None, visible=None):
    """Durable, host-visible receipt of every proactive push (bind-mounted
    transcripts dir) — drives the JamFlow board signal and survives restarts.
    Multiple proactive-push threads can append concurrently, so serialize the
    write under a module lock — interleaved partial lines corrupt the JSONL
    the JamFlow board reads (WS-10)."""
    try:
        receipt_path = _PUSH_RECEIPT_PATH
        line = json.dumps({
            "ts": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "session_key": session_key,
            "run_id": run_id,
            "delivered": delivered,
            "clients": clients,
            "visible": delivered if visible is None else visible,
            "text": text[:300],
        }) + "\n"
        with _push_receipt_lock:
            # transcripts/ is agent-writable: append through a no-follow open of the
            # receipt in its (mount-point) directory
            from app.files.safe_open import Anchored as _Anchored
            with _Anchored(Path(receipt_path).parent, Path(receipt_path).name).open("a") as f:
                f.write(line)
    except Exception as e:
        logger.debug(f"Proactive push receipt write failed: {e}")


# Register on the gateway-agnostic proactive push bus so plugins (e.g. tmux-agent)
# deliver detached / late answers to connected browsers without touching OpenClaw.
try:
    from app.talk.proactive_push import register_proactive_sink
    register_proactive_sink(push_proactive_message)
    logger.info("Proactive push sink registered for gateway plugins")
except Exception as _e:
    logger.error(f"Failed to register proactive push sink: {_e}")


@sock.route("/ws/push")
def push_websocket(ws):
    """Proactive-push channel: background-job results reach the open app.

    app.py's require_auth has already checked the Clerk session (the __session
    cookie; a browser WebSocket cannot send a Bearer header). The internal agent
    key also passes that gate, but this channel is for the owner's browser only.
    """
    from flask import current_app, g
    user_id = getattr(g, "clerk_user_id", None)
    if current_app.config.get("CLERK_AUTH_ENABLED") and not user_id:
        logger.warning("Push socket rejected — no Clerk user session")
        ws.close()
        return
    _serve_push_socket(ws, user_id=user_id)


# ---------------------------------------------------------------------------
# WebSocket — xAI Grok Realtime proxy (/ws/xai-realtime)
# ---------------------------------------------------------------------------
# Transparent bidirectional bridge: browser ↔ wss://api.x.ai/v1/realtime
# The XAI_API_KEY is injected as a Bearer header here — it never reaches
# the browser. All JSON event frames (including base64 PCM16 audio) are
# forwarded as-is; the adapter in xai-realtime.js handles the protocol.
# ---------------------------------------------------------------------------

@sock.route("/ws/xai-realtime")
def xai_realtime_websocket(ws):
    """WebSocket proxy between browser and xAI Grok Realtime API."""
    from app.people.auth import verify_clerk_token, get_token_from_request

    token   = get_token_from_request()
    user_id = verify_clerk_token(token) if token else None
    if not user_id:
        logger.warning("xAI Realtime WebSocket rejected — no valid Clerk token")
        ws.send(json.dumps({"type": "error", "message": "Unauthorized"}))
        ws.close()
        return

    api_key = os.getenv("XAI_API_KEY")
    if not api_key:
        logger.error("XAI_API_KEY not set — xAI Realtime WebSocket rejected")
        ws.send(json.dumps({"type": "error", "message": "xAI API key not configured on server"}))
        ws.close()
        return

    xai_url = "wss://api.x.ai/v1/realtime?model=grok-voice-think-fast-1.0"
    logger.info(f"xAI Realtime: new session for user_id={user_id}")

    async def _run():
        try:
            async with websockets.connect(
                xai_url,
                additional_headers={
                    "Authorization": f"Bearer {api_key}",
                    "OpenAI-Beta":   "realtime=v1",
                },
            ) as xai_ws:
                logger.info("xAI Realtime: upstream connection established")

                async def _from_client():
                    """Browser → xAI: relay all frames (text and binary)."""
                    loop = asyncio.get_running_loop()
                    while True:
                        # run_in_executor so blocking ws.receive() doesn't
                        # starve _from_xai() waiting on async xai_ws.recv().
                        msg = await loop.run_in_executor(None, ws.receive)
                        if msg is None:
                            logger.info("xAI Realtime: browser disconnected")
                            break
                        await xai_ws.send(msg)

                async def _from_xai():
                    """xAI → browser: relay all frames (text and binary)."""
                    while True:
                        try:
                            msg = await asyncio.wait_for(xai_ws.recv(), timeout=300.0)
                        except asyncio.TimeoutError:
                            logger.warning("xAI Realtime: upstream recv() timed out after 300s")
                            try:
                                ws.send(json.dumps({"type": "error", "message": "xAI connection timed out"}))
                            except Exception:
                                pass
                            return
                        # ws.send() handles both str and bytes frames
                        ws.send(msg)

                await asyncio.gather(_from_client(), _from_xai())

        except (ConnectionRefusedError, OSError) as e:
            logger.error(f"xAI Realtime: cannot connect to xAI: {e}")
            try:
                ws.send(json.dumps({"type": "error", "message": "Cannot connect to xAI API"}))
            except Exception:
                pass
        except Exception as e:
            logger.error(f"xAI Realtime: WebSocket error: {e}")
            try:
                ws.send(json.dumps({"type": "error", "message": "xAI Realtime connection error"}))
            except Exception:
                pass

    try:
        asyncio.run(_run())
    except Exception as e:
        logger.error(f"xAI Realtime: fatal error: {e}")
    finally:
        logger.info(f"xAI Realtime: session ended for user_id={user_id}")


# ---------------------------------------------------------------------------
# Optional WebSocket plugins (/ws/browse-stream, /ws/terminal) are registered
# by plugins/browser/plugin.json and plugins/terminal/plugin.json.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Game Library API
# ---------------------------------------------------------------------------
# Serves game catalog data to canvas pages (same-origin, no CORS needed).
# Reads /app/runtime/game-catalog.json (mounted from /mnt/game-drive/catalog.json).
# Falls back to HTTP proxy at host:6360 if file not mounted.
_GAME_CATALOG_PATH = os.getenv("GAME_CATALOG_PATH", "/app/runtime/game-catalog.json")
_GAME_SERVER_URL = os.getenv("GAME_SERVER_URL", "http://172.19.0.1:6360")

def _open_trusted_catalog(path):
    """The mounted catalog file (a host bind mount, not agent-writable)."""
    return open(path)


def _load_game_catalog():
    """Load catalog from mounted file. Returns list or None on failure."""
    # Check primary path, then uploads fallback (uploads/ is always mounted)
    from app.files.safe_open import Anchored as _Anchored
    for path in [_GAME_CATALOG_PATH, "/app/runtime/uploads/game-catalog.json"]:
        try:
            # the uploads fallback is agent-writable: no-follow open there
            fh = (_Anchored("/app/runtime/uploads", path).open() if path.startswith("/app/runtime/uploads/")
                  else _open_trusted_catalog(path))
            with fh as f:
                return json.load(f)
        except Exception:
            continue
    return None

@app.route("/api/games", methods=["GET"])
def games_api():
    catalog = _load_game_catalog()
    if catalog is not None:
        system = request.args.get("system", "").lower()
        genre = request.args.get("genre", "").lower()
        search = request.args.get("search", "").lower()
        games = [g for g in catalog if g.get("status") == "downloaded"]
        if system:
            games = [g for g in games if g.get("system", "").lower() == system]
        if genre:
            games = [g for g in games if g.get("genre", "").lower() == genre]
        if search:
            games = [g for g in games if
                     search in g.get("title", "").lower() or
                     search in g.get("description", "").lower()]
        return jsonify(games)
    try:
        import requests as _req
        r = _req.get(f"{_GAME_SERVER_URL}/api/games", params=dict(request.args), timeout=10)
        return Response(r.content, status=r.status_code, mimetype="application/json")
    except Exception as e:
        return jsonify({"error": f"Game server unreachable: {e}"}), 502

@app.route("/api/games/stats", methods=["GET"])
def games_stats_api():
    catalog = _load_game_catalog()
    if catalog is not None:
        total = len(catalog)
        downloaded = sum(1 for g in catalog if g.get("status") == "downloaded")
        pending = sum(1 for g in catalog if g.get("status") == "pending")
        failed = sum(1 for g in catalog if g.get("status") == "failed")
        by_system, by_genre = {}, {}
        for g in catalog:
            if g.get("status") == "downloaded":
                s = g.get("system", "unknown")
                by_system[s] = by_system.get(s, 0) + 1
                gr = g.get("genre", "unknown")
                by_genre[gr] = by_genre.get(gr, 0) + 1
        return jsonify({"total": total, "downloaded": downloaded,
                        "pending": pending, "failed": failed,
                        "bySystem": by_system, "byGenre": by_genre})
    try:
        import requests as _req
        r = _req.get(f"{_GAME_SERVER_URL}/api/stats", timeout=10)
        return Response(r.content, status=r.status_code, mimetype="application/json")
    except Exception as e:
        return jsonify({"error": f"Game server unreachable: {e}"}), 502

@app.route("/api/games/systems", methods=["GET"])
def games_systems_api():
    catalog = _load_game_catalog()
    if catalog is not None:
        systems = sorted(set(g.get("system", "") for g in catalog if g.get("system")))
        return jsonify(systems)
    try:
        import requests as _req
        r = _req.get(f"{_GAME_SERVER_URL}/api/systems", timeout=10)
        return Response(r.content, status=r.status_code, mimetype="application/json")
    except Exception as e:
        return jsonify({"error": f"Game server unreachable: {e}"}), 502


# ---------------------------------------------------------------------------
# Per-endpoint rate limits (applied after all routes are registered)
# ---------------------------------------------------------------------------
# limiter.limit() returns a wrapped function — must assign it back into
# app.view_functions or the limit is silently discarded.
# The table lives in services/rate_limits.py (importable + tested).
from app.safety.rate_limits import apply_endpoint_rate_limits
apply_endpoint_rate_limits(app)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5001))

    # Clean SIGTERM shutdown so systemd stop/restart works correctly.
    # Restart=on-failure only triggers on non-zero exit — os._exit(0) prevents that.
    def _handle_sigterm(signum, frame):
        logger.info("SIGTERM received — shutting down.")
        os._exit(0)

    signal.signal(signal.SIGTERM, _handle_sigterm)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)

    logger.info(f"OpenVoiceUI starting on port {port}")
    logger.info(f"  Frontend  → http://localhost:{port}/")
    logger.info(f"  Health    → http://localhost:{port}/health/ready")
    logger.info(f"  Admin     → http://localhost:{port}/web/admin/index.html")

    from app.admin.model_status import startup_notice as _model_startup_notice
    _model_notice = _model_startup_notice()
    if _model_notice:
        logger.warning(_model_notice)

    # Optional plugin background startup hooks (non-fatal per hook).
    try:
        from app.plugins.plugins import run_startup_hooks as _run_plugin_startup_hooks
        _run_plugin_startup_hooks()
    except Exception:
        logger.exception("Plugin startup hooks failed")

    # Only here, never at module level: importing this file (tools, tests) must not start it.
    set_job_listener(push_song_job)
    start_collector()   # fetches songs no page or webhook brought in

    host = os.getenv("HOST", "127.0.0.1")  # Docker sets HOST=0.0.0.0; VPS stays loopback
    app.run(host=host, port=port, debug=False, threaded=True)
