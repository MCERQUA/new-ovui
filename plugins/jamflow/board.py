"""Live JamFlow board and helpers engine for this OpenVoiceUI install.

Every status, glow, and history row comes strictly from real signals of THIS
install (never hardcoded accounts, external hosts, or synthetic green).
Layout and lock state are persisted on the server under runtime/jamflow/.
"""
from __future__ import annotations

import errno
import fcntl
import http.client
import importlib.util
import json
import keyword
import logging
import os
import queue
import re
import shutil
import sqlite3
import stat
import threading
import time
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote, unquote, urlparse

from app.files.paths import WORKSPACE_STARTUP_BUDGET
from app.files.safe_open import (
    UnsafePath,
    append_beneath,
    atomic_write_beneath,
    open_beneath,
    open_dir_beneath,
    read_beneath,
    rel_under,
    rename_beneath,
    scandir_beneath,
    split_rel,
)

logger = logging.getLogger(__name__)

_TB_SPEC = importlib.util.spec_from_file_location(
    "plugin_jamflow_tabs_builder",
    str(Path(__file__).resolve().parent / "tabs_and_builder.py"),
)
_TB_MOD = importlib.util.module_from_spec(_TB_SPEC)
_TB_SPEC.loader.exec_module(_TB_MOD)

_HI_SPEC = importlib.util.spec_from_file_location("plugin_jamflow_history", str(Path(__file__).resolve().parent / "history.py"))
_HI_MOD = importlib.util.module_from_spec(_HI_SPEC)
_HI_SPEC.loader.exec_module(_HI_MOD)

_REM_SPEC = importlib.util.spec_from_file_location("plugin_jamflow_reminders", str(Path(__file__).resolve().parent / "reminders.py"))
_REM_MOD = importlib.util.module_from_spec(_REM_SPEC)
_REM_SPEC.loader.exec_module(_REM_MOD)

_DR_SPEC = importlib.util.spec_from_file_location("plugin_jamflow_day_reflection", str(Path(__file__).resolve().parent / "day_reflection.py"))
_DR_MOD = importlib.util.module_from_spec(_DR_SPEC)
_DR_SPEC.loader.exec_module(_DR_MOD)

_KC_SPEC = importlib.util.spec_from_file_location("plugin_jamflow_knowledge_check", str(Path(__file__).resolve().parent / "knowledge_check.py"))
_KC_MOD = importlib.util.module_from_spec(_KC_SPEC)
_KC_SPEC.loader.exec_module(_KC_MOD)

_LAYOUT_SPEC = importlib.util.spec_from_file_location(
    "plugin_jamflow_layouts", str(Path(__file__).resolve().parent / "layouts.py")
)
_layouts = importlib.util.module_from_spec(_LAYOUT_SPEC)
_LAYOUT_SPEC.loader.exec_module(_layouts)

NOTIFY_PER_DAY = 3
NOT_BACKED_UP = frozenset({".server-keys", ".server-private", "__pycache__"})
BACKUPS_KEPT = 7
KNOWLEDGE_STALE_DAYS = 30
_KNOWLEDGE_READ_MAX_BYTES = 2 * 1024 * 1024
# href="other.html", href="/pages/other.html", with or without ?x or #y; nothing with a host or a folder in it
PAGE_LINK = re.compile(r"""\bhref\s*=\s*["'](?:/pages/|\./)?([^"'/:?#{}$<>+]+\.html)(?=["'?#])""", re.I)
WIKI_LINK = re.compile(r"\[\[([^\]|\n#]+?)(?:#[^\]|\n]*)?(?:\|[^\]\n]*)?\]\]")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FENCE_RE = re.compile(r"```.*?```", re.S)
_EMPTY_SOURCE_VALUES = frozenset({"", "[]", "none", "null", "n/a", "-"})



def _ui_version() -> str:
    """The version the screen itself carries. A page whose own version differs reloads, so there is only one."""
    try:
        text = (Path(__file__).resolve().parent / "ui" / "watch.js").read_text(encoding="utf-8")
    except OSError:
        return ""
    found = re.search(r'const UI_VERSION = "([^"]+)"', text)
    return found.group(1) if found else ""


UI_VERSION = _ui_version()
EVENTS_KEPT = 300            # what a page that opens now can still see
TURN_LOOK_S = 1.0            # how often to look for a turn while somebody watches the board
TURN_REST_S = 10.0           # and while nobody does


def _one_line(value: Any) -> str:
    return " ".join(str(value if value is not None else "").splitlines()).strip()


class HelperContext(dict):
    """Small context handed to a plugin helper program.

    The values are available both as dict items and as attributes, with a few
    convenient aliases for the folder names.  ``runtime_dir``, ``canvas_dir``
    and ``workspace_dir`` are Path objects; ``log`` is callable, has the usual
    logger methods (``info``, ``warning``, ``error``), and is also a string
    path to the helper's own log file.  ``ask(text, limit_seconds)`` puts one
    question to the owner's agent program and returns its answer, or raises
    ``RuntimeError`` saying "not connected".  ``notify(text)`` puts one line in
    front of the owner.  The bridge address and password stay inside the board
    (in closures), so ``str()``, ``repr()`` and a JSON dump of the context
    never contain them.
    """

    _ALIASES = {
        "runtime": "runtime_dir",
        "runtime_folder": "runtime_dir",
        "canvas": "canvas_dir",
        "canvas_folder": "canvas_dir",
        "workspace": "workspace_dir",
        "workspace_folder": "workspace_dir",
    }

    def __init__(
        self,
        runtime_dir: Path,
        canvas_dir: Path,
        log: Any,
        *,
        workspace_dir: Optional[Path] = None,
        ask: Optional[Callable[[str, float], str]] = None,
        notify: Optional[Callable[[str], bool]] = None,
    ) -> None:
        runtime_path = Path(runtime_dir)
        workspace_path = Path(workspace_dir) if workspace_dir is not None else runtime_path / "workspace"
        super().__init__(
            runtime_dir=runtime_path,
            canvas_dir=Path(canvas_dir),
            workspace_dir=workspace_path,
            ask=ask,
            notify=notify,
            log=log,
        )

    def __getitem__(self, key: str) -> Any:
        return super().__getitem__(self._ALIASES.get(key, key))

    def get(self, key: str, default: Any = None) -> Any:
        return super().get(self._ALIASES.get(key, key), default)

    def __contains__(self, key: object) -> bool:
        return super().__contains__(self._ALIASES.get(key, key) if isinstance(key, str) else key)

    def __getattr__(self, name: str) -> Any:
        key = self._ALIASES.get(name, name)
        try:
            return self[key]
        except KeyError:
            raise AttributeError(name) from None


class _HelperLog(str):
    """Callable logger that is also a path string (so ``open(ctx['log'], 'a')`` works)."""

    def __new__(cls, root: Path, path: Path, log: logging.Logger, helper_id: str) -> "_HelperLog":
        obj = super().__new__(cls, str(path))
        obj._root = Path(root)
        obj._path = Path(path)
        obj._logger = log
        obj._helper_id = helper_id
        return obj

    def _emit(self, level: str, args: tuple[Any, ...]) -> None:
        message = _one_line(" ".join(str(a) for a in args))
        getattr(self._logger, level)("JamFlow helper %s: %s", self._helper_id, message)
        try:
            line = f"{_utc_now()} {self._helper_id}: {message}\n"
            append_beneath(self._root, rel_under(self._root, self._path), line.encode("utf-8"), create_dirs=True)
        except (OSError, ValueError):
            pass

    def __call__(self, *args: Any, **kwargs: Any) -> None:
        self._emit("info", args)

    def info(self, *args: Any, **kwargs: Any) -> None:
        self._emit("info", args)

    def warning(self, *args: Any, **kwargs: Any) -> None:
        self._emit("warning", args)

    warn = warning

    def error(self, *args: Any, **kwargs: Any) -> None:
        self._emit("error", args)

    def debug(self, *args: Any, **kwargs: Any) -> None:
        self._emit("debug", args)

    def write(self, text: str) -> int:
        self._emit("info", (text,))
        return len(str(text))

# Clean non-purple flow palette (green, amber, sky blue, cyan, coral)
LINES: dict[str, dict[str, str]] = {
    "voice": {"label": "Voice flow", "color": "#3fb950"},
    "agent": {"label": "Agent flow", "color": "#58a6ff"},
    "storage": {"label": "Pages & memory flow", "color": "#39c5cf"},
    "helper": {"label": "Helpers flow", "color": "#d29922"},
}

# Built-in helpers from docs/helpers-board.md (asleep until connected unless needs == "")
BUILTIN_HELPERS: list[dict[str, Any]] = [
    {
        "id": "workspace-backup",
        "name": "Backup of the workspace",
        "what": "Packs settings, pages, uploads and databases into one zip, reads it back, and keeps the newest seven. Key folders are left out.",
        "needs": ["storage"],
        "when": "daily or by hand",
        "every_s": 86400,
        "model": "none",
        "limits": {"runs_per_day": 4, "max_s": 60},
        "writes": "runtime/jamflow/backups/",
        "default_awake": True,
    },
    {
        "id": "knowledge-check",
        "name": "Knowledge check",
        "what": "Checks saved pages and knowledge/ for stale pages, dead links, missing index entries, unsourced pages, and startup budget.",
        "needs": [],
        "when": "daily or by hand",
        "every_s": 86400,
        "model": "none",
        "limits": {"runs_per_day": 4, "max_s": 60},
        "writes": "runtime/jamflow/helper-runs.jsonl, workspace/knowledge/check-list.md",
        "default_awake": True,
    },
    {
        "id": "reminders",
        "name": "Reminders and promises",
        "what": "Reads workspace/reminders.jsonl and puts each due open reminder in front of the owner once.",
        "needs": [],
        "when": "every 15 min or by hand",
        "every_s": 900,
        "model": "none",
        "limits": {"runs_per_day": 96, "max_s": 30, "notices_per_day": 50},
        "writes": "runtime/jamflow/helper-runs.jsonl, runtime/jamflow/reminders-state.json",
        "default_awake": False,
    },
    {
        "id": "knowledge-daily-check",
        "name": "Knowledge daily check",
        "what": "Once a day reads workspace/knowledge and writes knowledge/to-do.md with stale pages, dead links, index gaps, missing sources, duplicate about lines, big pages and the startup budget.",
        "needs": [],
        "when": "daily or by hand",
        "every_s": 86400,
        "model": "none",
        "limits": {"runs_per_day": 4, "max_s": 60},
        "writes": "runtime/jamflow/helper-runs.jsonl, workspace/knowledge/to-do.md, runtime/jamflow/knowledge-check-state.json",
        "default_awake": False,
    },
    {
        "id": "day-reflection",
        "name": "Reflection of the day",
        "what": "After the local day ends, a tool-free model returns a reflection. JamFlow appends it to notes/YYYY/MM-DD.md and saves sourced facts in knowledge/pages.",
        "needs": ["model", "time zone (timezone) in day-reflection.json"],
        "when": "once a day, after the person's day ends",
        "every_s": 86400,
        "model": "default",
        "limits": {"runs_per_day": 8, "max_s": 900},
        "writes": "workspace/notes/YYYY/MM-DD.md, workspace/knowledge/pages, runtime/jamflow/day-reflection-state.json",
        "default_awake": False,
    },
    {
        "id": "learn-corrections",
        "name": "Learning from corrections",
        "what": "Turns repeated corrections into testable trial lessons.",
        "needs": ["model"],
        "when": "after corrections",
        "model": "default",
        "limits": {"runs_per_day": 6, "max_s": 90},
        "writes": "runtime/jamflow/lessons/",
        "default_awake": False,
    },
    {
        "id": "check-mail",
        "name": "Check mail",
        "what": "Watches a connected mailbox for new messages.",
        "needs": ["mail"],
        "when": "every 10 min",
        "model": "default",
        "limits": {"runs_per_day": 144, "max_s": 60},
        "writes": "runtime/jamflow/helper-runs.jsonl",
        "default_awake": False,
    },
    {
        "id": "check-sms",
        "name": "Check text messages",
        "what": "Watches a connected phone number for incoming texts.",
        "needs": ["sms"],
        "when": "on message",
        "model": "default",
        "limits": {"runs_per_day": 200, "max_s": 60},
        "writes": "runtime/jamflow/helper-runs.jsonl",
        "default_awake": False,
    },
    {
        "id": "bookkeeper",
        "name": "Bookkeeper",
        "what": "Sorts uploaded receipts and flags missing records.",
        "needs": ["receipts"],
        "when": "daily",
        "model": "default",
        "limits": {"runs_per_day": 4, "max_s": 120},
        "writes": "runtime/jamflow/helper-runs.jsonl",
        "default_awake": False,
    },
    {
        "id": "website-seo",
        "name": "Website and SEO watch",
        "what": "Checks connected site health and search visibility.",
        "needs": ["website", "seo-plugin"],
        "when": "weekly",
        "model": "default",
        "limits": {"runs_per_day": 2, "max_s": 180},
        "writes": "runtime/jamflow/helper-runs.jsonl",
        "default_awake": False,
    },
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def _probe_http(url: str, path: str = "/health", token: str = "", timeout: float = 1.5) -> tuple[bool, int, dict[str, Any]]:
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    full_path = parsed.path.rstrip("/") + path
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    conn = cls(host, port, timeout=timeout)
    try:
        conn.request("GET", full_path, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw.strip() else {}
        except ValueError:
            body = {}
        return (200 <= resp.status < 300), resp.status, (body if isinstance(body, dict) else {})
    except OSError:
        return False, 0, {}
    finally:
        try:
            conn.close()
        except OSError:
            pass


class JamFlowBoard:
    """Self-contained JamFlow board engine for one OpenVoiceUI installation."""

    def __init__(
        self,
        *,
        runtime_dir: Optional[Path] = None,
        plugins_dir: Optional[Path] = None,
        canvas_dir: Optional[Path] = None,
        workspace_dir: Optional[Path] = None,
        bridge_url: Optional[str] = None,
        bridge_token: Optional[str] = None,
        bridge_token_file: Optional[Path] = None,
    ) -> None:
        project_root = Path(__file__).resolve().parents[2]
        self.runtime_dir = Path(runtime_dir or os.getenv("JAMFLOW_RUNTIME_DIR") or (project_root / "runtime"))
        self.plugins_dir = Path(plugins_dir or os.getenv("PLUGIN_DIR") or (project_root / "plugins"))
        self.canvas_dir = Path(canvas_dir or os.getenv("CANVAS_PAGES_DIR") or (self.runtime_dir / "canvas-pages"))
        self.workspace_dir = Path(workspace_dir or os.getenv("WORKSPACE_DIR") or (self.runtime_dir / "workspace"))
        self._explicit_bridge_url = bridge_url
        self._explicit_bridge_token = bridge_token
        self._explicit_bridge_token_file = bridge_token_file

        self.state_dir = self.runtime_dir / "jamflow"
        self.layout_file = self.state_dir / "layout.json"
        self.helpers_state_file = self.state_dir / "helpers-state.json"
        self.runs_log = self.state_dir / "helper-runs.jsonl"
        self.transitions_log = self.state_dir / "transitions.jsonl"
        self.notices_log = self.state_dir / "notices.jsonl"
        self.state_dir.mkdir(parents=True, exist_ok=True)

        self._started_at = time.time()
        self._lock = threading.RLock()
        self._subscribers: set[queue.Queue[tuple[str, dict[str, Any]]]] = set()
        self._last_states: dict[str, str] = {}
        self._working_helpers: dict[str, dict[str, Any]] = {}
        self._recent_events: list[dict[str, Any]] = []
        self._last_event_ts = 0.0
        self._event_n = 0
        self._usage_db = Path(os.getenv("OVUI_DB_PATH") or (self.runtime_dir / "usage.db"))
        self._last_turn_row: Optional[int] = None
        self._agent_busy: Optional[bool] = None
        self._somebody_came = threading.Event()
        self.proof_file = self.state_dir / "first-events.json"
        self._first_events: dict[str, dict[str, str]] = self._load_first_events()
        self._helper_threads: dict[str, threading.Thread] = {}
        self._helper_runners: dict[str, Callable[[], tuple[bool, str]]] = {
            "workspace-backup": self._run_workspace_backup,
            "knowledge-check": self._run_knowledge_check,
            "reminders": self._run_reminders,
            "knowledge-daily-check": self._run_knowledge_daily_check,
            "day-reflection": self._run_day_reflection,
        }

    # ── Config / live probes ──────────────────────────────────────────────────

    def _bridge_url(self) -> str:
        if self._explicit_bridge_url is not None:
            return self._explicit_bridge_url.strip().rstrip("/")
        return os.getenv("AGENT_BRIDGE_URL", "").strip().rstrip("/")

    def _bridge_token(self) -> str:
        if self._explicit_bridge_token is not None:
            return self._explicit_bridge_token.strip()
        env_tok = os.getenv("AGENT_BRIDGE_TOKEN", "").strip()
        if env_tok:
            return env_tok
        tf = self._explicit_bridge_token_file or Path(os.getenv("AGENT_TOKEN_FILE", "/run/agent-bridge/token"))
        try:
            return tf.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _discover_plugins(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        if not self.plugins_dir.is_dir():
            return found
        for pdir in sorted(self.plugins_dir.iterdir()):
            mf = pdir / "plugin.json"
            if not mf.is_file():
                continue
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data.setdefault("id", pdir.name)
                    data["_plugin_dir"] = str(Path(os.path.abspath(pdir)))
                    found.append(data)
            except (OSError, ValueError):
                continue
        return found

    def _all_helpers(self) -> list[dict[str, Any]]:
        helpers = [dict(h) for h in BUILTIN_HELPERS]
        seen = {h["id"] for h in helpers}
        for plugin in self._discover_plugins():
            for h in plugin.get("helpers") or []:
                if not isinstance(h, dict) or not h.get("id") or h["id"] in seen:
                    continue
                seen.add(str(h["id"]))
                default_awake = h.get("default_awake")
                helpers.append({
                    "id": str(h["id"]),
                    "name": str(h.get("name") or h["id"]),
                    "what": str(h.get("what") or ""),
                    "needs": list(h.get("needs") or []),
                    "when": str(h.get("when") or "by hand"),
                    "every_s": h.get("every_s"),
                    "model": str(h.get("model") or "default"),
                    "limits": dict(h.get("limits") or {}) if isinstance(h.get("limits"), dict) else {},
                    "writes": str(h.get("writes") or "runtime/jamflow/helper-runs.jsonl"),
                    "default_awake": bool(default_awake),
                    "plugin": plugin.get("id", ""),
                    "program": h.get("program"),
                    "_plugin_dir": plugin.get("_plugin_dir", ""),
                })
        return helpers

    @staticmethod
    def _helper_has_program(h: dict[str, Any]) -> bool:
        program = h.get("program")
        return isinstance(program, str) and bool(program.strip())

    @staticmethod
    def _every_seconds(h: dict[str, Any]) -> Optional[float]:
        raw = h.get("every_s")
        if raw is None or isinstance(raw, bool) or raw == "":
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    @staticmethod
    def _runs_per_day_limit(h: dict[str, Any]) -> Optional[int]:
        limits = h.get("limits")
        raw = limits.get("runs_per_day") if isinstance(limits, dict) else None
        if raw is None or isinstance(raw, bool):
            return None
        try:
            value = int(float(raw))
        except (TypeError, ValueError, OverflowError):
            return None
        return value if value >= 0 else None

    @staticmethod
    def _max_s(h: dict[str, Any]) -> float:
        limits = h.get("limits")
        raw = limits.get("max_s") if isinstance(limits, dict) else None
        if raw is None or isinstance(raw, bool):
            return 60.0
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError):
            return 60.0
        return value if value > 0 else 60.0

    def _runs_today(self, helper_id: str) -> int:
        today = _utc_now()[:10]
        if not self.runs_log.is_file():
            return 0
        try:
            lines = self.runs_log.read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0
        count = 0
        for line in lines:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("helper") != helper_id:
                continue
            if row.get("status") not in ("ok", "failed"):
                continue
            if str(row.get("ts") or "")[:10] == today:
                count += 1
        return count

    def _program_ref(self, h: dict[str, Any]) -> tuple[Path, str, str]:
        """Validate ``file.py:function`` and return (plugin folder, relative file, function)."""
        program = h.get("program")
        if not isinstance(program, str) or program.count(":") != 1:
            raise ValueError("program must be file.py:function inside the plugin folder")
        file_rel, func_name = (part.strip() for part in program.split(":", 1))
        if not file_rel or not func_name:
            raise ValueError("program must be file.py:function inside the plugin folder")
        if not func_name.isidentifier() or keyword.iskeyword(func_name):
            raise ValueError(f"program function name is not valid: {func_name}")
        if not file_rel.endswith(".py"):
            raise ValueError(f"program file must be a .py file inside its plugin folder: {file_rel}")
        try:
            parts = split_rel(file_rel)
        except OSError as exc:
            raise ValueError(f"program path goes outside its plugin folder: {file_rel} ({exc})") from exc

        plugin_dir_raw = h.get("_plugin_dir") or ""
        if not plugin_dir_raw:
            raise ValueError("program has no plugin folder")
        plugin_dir = Path(str(plugin_dir_raw))
        try:
            root_st = os.stat(plugin_dir)
        except OSError:
            raise ValueError(f"plugin folder is missing: {plugin_dir}") from None
        if not stat.S_ISDIR(root_st.st_mode):
            raise ValueError(f"plugin folder is not a folder: {plugin_dir}")

        cur = plugin_dir
        st = None
        for index, part in enumerate(parts):
            cur = cur / part
            try:
                st = os.lstat(cur)
            except FileNotFoundError:
                raise ValueError(f"program file not found inside its plugin folder: {file_rel}") from None
            except OSError as exc:
                raise ValueError(f"program file cannot be read inside its plugin folder: {file_rel} ({exc})") from None
            if stat.S_ISLNK(st.st_mode):
                raise ValueError(f"program path has a link (symlink): {file_rel}")
            if index < len(parts) - 1:
                if not stat.S_ISDIR(st.st_mode):
                    raise ValueError(f"program path is not a folder inside its plugin folder: {file_rel}")
            elif not stat.S_ISREG(st.st_mode):
                raise ValueError(f"program is not a regular file inside its plugin folder: {file_rel}")

        try:
            resolved_root = plugin_dir.resolve(strict=True)
            resolved_file = cur.resolve(strict=True)
        except OSError:
            raise ValueError(f"program path cannot be resolved inside its plugin folder: {file_rel}") from None
        if resolved_file == resolved_root or not resolved_file.is_relative_to(resolved_root):
            raise ValueError(f"program path goes outside its plugin folder: {file_rel}")
        return plugin_dir, "/".join(parts), func_name

    def _load_program_runner(self, helper_id: str, h: dict[str, Any]) -> Callable[[HelperContext], Any]:
        plugin_dir, module_ref, func_name = self._program_ref(h)
        from app.plugins.plugins import _load_plugin_module

        plugin_id = str(h.get("plugin") or plugin_dir.name)
        module = _load_plugin_module(plugin_id, plugin_dir, module_ref, "helper")
        if module is None:
            raise ValueError(f"program file not found inside its plugin folder: {module_ref}")
        fn = getattr(module, func_name, None)
        if not callable(fn):
            raise ValueError(f"program function {func_name} is missing or not callable")
        return fn

    def _helper_context(self, helper_id: str) -> HelperContext:
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", helper_id) or "helper"
        log_path = self.state_dir / "helper-logs" / f"{safe_id}.log"
        log = _HelperLog(self.runtime_dir, log_path, logger, helper_id)

        def ask(text: str, limit_seconds: float = 30.0) -> str:
            return self._helper_ask(helper_id, text, limit_seconds)

        def notify(text: str) -> bool:
            return self._helper_notify(helper_id, text)

        return HelperContext(
            self.runtime_dir,
            self.canvas_dir,
            log,
            workspace_dir=self.workspace_dir,
            ask=ask,
            notify=notify,
        )

    def _helper_ask(self, helper_id: str, text: str, limit_seconds: float = 30.0) -> str:
        """Put one question to the owner's agent program and return its answer text.

        The bridge address and password never leave the board and never appear in
        errors: a helper may log or store what it gets back.
        """
        if not isinstance(text, str) or not text.strip():
            raise ValueError("question text is empty")
        try:
            limit = float(limit_seconds)
        except (TypeError, ValueError):
            limit = 30.0
        if limit <= 0:
            raise RuntimeError("not connected: no time to wait for the agent")
        url = self._bridge_url()
        if not url:
            raise RuntimeError("not connected: no agent bridge address configured")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise RuntimeError("not connected: the agent bridge address is not usable")
        token = self._bridge_token()
        reflection = helper_id == "day-reflection"
        path = parsed.path.rstrip("/") + ("/reflection" if reflection else "/turn")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        payload = {"text": text} if reflection else {"text": text, "speaker": f"helper:{helper_id}", "session": ""}
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json" if reflection else "text/event-stream"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        deadline = time.monotonic() + limit
        cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        conn = cls(parsed.hostname, port, timeout=max(0.05, limit))
        try:
            conn.request("POST", path, body=body, headers=headers)
            resp = conn.getresponse()
            if resp.status != 200:
                raise RuntimeError("not connected: the agent bridge did not accept the question")
            if reflection:
                # Old bridges must fail closed. Never retry on the writable /turn endpoint.
                raw = resp.read(131073)
                if len(raw) > 131072:
                    raise RuntimeError("not connected: reflection answer too large")
                result = json.loads(raw)
                answer = result.get("text") if isinstance(result, dict) else None
                if not isinstance(answer, str) or not answer.strip():
                    raise RuntimeError("not connected: no reflection answer")
                return answer.strip()
            said: list[str] = []
            event = ""
            saw_done = False
            turn_id: Optional[str] = None
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("not connected: the agent bridge did not answer in time")
                if conn.sock is not None:
                    try:
                        conn.sock.settimeout(remaining)
                    except OSError:
                        pass
                raw = resp.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if not line:
                    event = ""
                    continue
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event = line.split(":", 1)[1].strip()
                    continue
                if not line.startswith("data:"):
                    continue
                data_raw = line.split(":", 1)[1].strip()
                if event == "accepted":
                    try:
                        payload = json.loads(data_raw)
                    except ValueError:
                        payload = {}
                    if isinstance(payload, dict) and isinstance(payload.get("turn"), str):
                        turn_id = payload["turn"]
                    continue
                if event == "say":
                    try:
                        payload = json.loads(data_raw)
                    except ValueError:
                        payload = {}
                    if isinstance(payload, dict) and isinstance(payload.get("text"), str):
                        said.append(payload["text"])
                elif event == "done":
                    saw_done = True
                    break
                elif event == "error":
                    raise RuntimeError("not connected: the agent bridge reported an error")
            if not saw_done:
                raise RuntimeError("not connected: the answer broke off")
            answer = " ".join(part for part in said if part).strip()
            if not answer:
                raise RuntimeError("not connected: the answer was empty")
            return answer
        except RuntimeError:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            raise RuntimeError("not connected: the agent bridge could not be reached") from None
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _read_notices(self) -> list[dict[str, Any]]:
        if not self.notices_log.is_file():
            return []
        notices: list[dict[str, Any]] = []
        try:
            for line in self.notices_log.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    notices.append(row)
        except OSError:
            return []
        return notices

    def recent_notices(self, n: int = 100) -> list[dict[str, Any]]:
        """The owner's notice list: one line per helper notice, newest last, with the helper's name."""
        names = {
            str(h.get("id")): str(h.get("name") or h.get("id"))
            for h in self._all_helpers()
        }
        with self._lock:
            rows = self._read_notices()
        selected = rows[-n:] if n > 0 else []
        out: list[dict[str, Any]] = []
        for row in selected:
            item = dict(row)
            helper_id = str(item.get("helper") or "")
            item["helper_name"] = names.get(helper_id, helper_id)
            out.append(item)
        return out

    @staticmethod
    def _notices_per_day_limit(h: dict[str, Any]) -> int:
        limits = h.get("limits")
        raw = limits.get("notices_per_day") if isinstance(limits, dict) else None
        if raw is None or isinstance(raw, bool):
            return NOTIFY_PER_DAY
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return NOTIFY_PER_DAY
        return value if value >= 0 else NOTIFY_PER_DAY

    def _helper_notice_limit(self, helper_id: str) -> int:
        for h in self._all_helpers():
            if str(h.get("id")) == helper_id:
                return self._notices_per_day_limit(h)
        return NOTIFY_PER_DAY

    def _helper_notify(self, helper_id: str, text: str) -> bool:
        """Add one line to the owner's notice list. At most limits.notices_per_day per helper per UTC day."""
        line = _one_line(text)
        if not line:
            raise ValueError("notice text is empty")
        limit = self._helper_notice_limit(helper_id)
        with self._lock:
            now = _utc_now()
            today = now[:10]
            rows = self._read_notices()
            used = sum(
                1 for row in rows
                if row.get("helper") == helper_id and str(row.get("ts") or "")[:10] == today
            )
            if used >= limit:
                return False
            self._append_jsonl(self.notices_log, {"ts": now, "helper": helper_id, "text": line})
            return True

    def _load_helpers_state(self) -> dict[str, dict[str, Any]]:
        if not self.helpers_state_file.is_file():
            return {}
        try:
            d = json.loads(self.helpers_state_file.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_helpers_state(self, state: dict[str, dict[str, Any]]) -> None:
        _atomic_write_json(self.helpers_state_file, state)

    def _last_helper_runs(self) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        if not self.runs_log.is_file():
            return latest
        try:
            for line in self.runs_log.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                hid = row.get("helper")
                if isinstance(hid, str):
                    latest[hid] = row
        except OSError:
            pass
        return latest

    def _append_jsonl(self, path: Path, row: dict[str, Any]) -> None:
        line = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            append_beneath(self.runtime_dir, rel_under(self.runtime_dir, path), line, create_dirs=True)

    # ── Core & Helper evaluation (100% live signals) ──────────────────────────

    def _eval_core(self) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        standing: dict[str, dict[str, Any]] = {}
        node_status: dict[str, str] = {}

        # 1. App
        up_s = int(max(0, time.time() - self._started_at))
        standing["core:app"] = {
            "state": "ok",
            "why": f"OpenVoiceUI serving (up {up_s}s)",
            "src": "in-process Flask runtime",
        }
        node_status["core:app"] = "live"

        # 2. Agent (live bridge /health)
        b_url = self._bridge_url()
        if not b_url:
            standing["core:agent"] = {
                "state": "idle",
                "why": "AGENT_BRIDGE_URL not configured",
                "src": "env:AGENT_BRIDGE_URL",
            }
            node_status["core:agent"] = "sleep"
        else:
            ok, code, data = _probe_http(b_url, "/health", token=self._bridge_token(), timeout=1.5)
            st_val = str(data.get("state") or "") if ok else ""
            if ok and st_val in ("ready", "busy"):
                cli = data.get("cli") or "agent"
                mdl = data.get("model") or ""
                standing["core:agent"] = {
                    "state": "ok",
                    "why": f"{cli} {st_val}" + (f" ({mdl})" if mdl else ""),
                    "src": f"{b_url}/health",
                }
                node_status["core:agent"] = "live"
            elif ok and st_val in ("starting", "waiting_for_person", "needs_login"):
                standing["core:agent"] = {
                    "state": "warn",
                    "why": f"agent {st_val}",
                    "src": f"{b_url}/health",
                }
                node_status["core:agent"] = "warn"
            else:
                why = f"agent down (HTTP {code})" if code else "agent bridge unreachable"
                standing["core:agent"] = {"state": "bad", "why": why, "src": f"{b_url}/health"}
                node_status["core:agent"] = "down"

        # 3. Voice In (STT)
        stt_url = os.getenv("STT_API_URL", "").strip().rstrip("/")
        if stt_url:
            ok, code, _ = _probe_http(stt_url, "/health", timeout=1.5)
            if ok or (0 < code < 500):
                standing["core:voice-in"] = {"state": "ok", "why": f"STT endpoint responding (HTTP {code})", "src": stt_url}
                node_status["core:voice-in"] = "live"
            else:
                standing["core:voice-in"] = {"state": "bad", "why": "STT endpoint unreachable", "src": stt_url}
                node_status["core:voice-in"] = "down"
        else:
            standing["core:voice-in"] = {"state": "ok", "why": "Browser Web Speech API active", "src": "browser-stt"}
            node_status["core:voice-in"] = "live"

        # 4. Voice Out (TTS)
        sup_url = os.getenv("SUPERTONIC_API_URL", "").strip().rstrip("/")
        if sup_url:
            ok, code, _ = _probe_http(sup_url, "/health", timeout=1.5)
            if ok:
                standing["core:voice-out"] = {"state": "ok", "why": "Supertonic TTS healthy", "src": f"{sup_url}/health"}
                node_status["core:voice-out"] = "live"
            else:
                standing["core:voice-out"] = {"state": "bad", "why": f"Supertonic TTS unreachable (HTTP {code})", "src": f"{sup_url}/health"}
                node_status["core:voice-out"] = "down"
        else:
            tts_keys = [k for k in ("GROQ_API_KEY", "ELEVENLABS_API_KEY", "RESEMBLE_API_KEY", "XAI_API_KEY", "FAL_KEY") if os.getenv(k)]
            if tts_keys:
                standing["core:voice-out"] = {"state": "ok", "why": f"TTS provider configured ({len(tts_keys)} key(s))", "src": "env"}
                node_status["core:voice-out"] = "live"
            else:
                standing["core:voice-out"] = {"state": "idle", "why": "No TTS service configured yet", "src": "env"}
                node_status["core:voice-out"] = "sleep"

        # 5. Pages
        if self.canvas_dir.is_dir():
            html_n = sum(1 for p in self.canvas_dir.iterdir() if p.is_file() and p.suffix == ".html")
            standing["core:pages"] = {"state": "ok", "why": f"{html_n} canvas page(s)", "src": str(self.canvas_dir)}
            node_status["core:pages"] = "live"
        else:
            standing["core:pages"] = {"state": "warn", "why": "Canvas pages folder not initialized", "src": str(self.canvas_dir)}
            node_status["core:pages"] = "warn"

        # 6. Plugins
        plugins = self._discover_plugins()
        standing["core:plugins"] = {
            "state": "ok",
            "why": f"{len(plugins)} plugin(s) installed: {', '.join(p['id'] for p in plugins[:6])}",
            "src": str(self.plugins_dir),
        }
        node_status["core:plugins"] = "live"

        # 7. Memory (transcripts & uploads)
        tdir = self.runtime_dir / "transcripts"
        udir = self.runtime_dir / "uploads"
        if self.runtime_dir.is_dir():
            tn = sum(1 for p in tdir.iterdir() if p.is_file()) if tdir.is_dir() else 0
            un = sum(1 for p in udir.iterdir() if p.is_file()) if udir.is_dir() else 0
            standing["core:memory"] = {"state": "ok", "why": f"{tn} transcript(s), {un} upload(s)", "src": str(self.runtime_dir)}
            node_status["core:memory"] = "live"
        else:
            standing["core:memory"] = {"state": "bad", "why": "Runtime storage missing", "src": str(self.runtime_dir)}
            node_status["core:memory"] = "down"

        return standing, node_status

    def _helper_missing_needs(self, h: dict[str, Any], hstate: dict[str, Any], core_standing: dict[str, dict[str, Any]], plugin_ids: set[str]) -> list[str]:
        connected = set(hstate.get("connected") or [])
        missing: list[str] = []
        for need in h.get("needs") or []:
            if need in connected:
                continue
            if need == "storage" and self.runtime_dir.is_dir():
                continue
            if need == "model" and core_standing.get("core:agent", {}).get("state") == "ok" and hstate.get("enabled") is True:
                continue
            if need == "seo-plugin" and "seo-platform" in plugin_ids:
                continue
            if h.get("id") == "day-reflection" and need.startswith("time zone") and _DR_MOD.settings_status(self.runtime_dir)[0]:
                continue
            missing.append(need)
        return missing

    def _eval_helpers(self, core_standing: dict[str, dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        standing: dict[str, dict[str, Any]] = {}
        node_status: dict[str, str] = {}
        hstates = self._load_helpers_state()
        last_runs = self._last_helper_runs()
        plugin_ids = {p["id"] for p in self._discover_plugins()}

        for h in self._all_helpers():
            hid = h["id"]
            nid = f"helper:{hid}"
            hs = hstates.get(hid) or {}
            working = self._working_helpers.get(hid)
            last = last_runs.get(hid)
            missing = self._helper_missing_needs(h, hs, core_standing, plugin_ids)

            if hs.get("switched_off") is True:
                standing[nid] = {
                    "state": "held",
                    "helper_state": "switched_off",
                    "why": "PAUSED — switched off (data kept)",
                    "src": str(self.helpers_state_file),
                }
                node_status[nid] = "sleep"
            elif working is not None:
                standing[nid] = {
                    "state": "ok",
                    "helper_state": "working",
                    "why": f"working — started {working.get('started_at', '')}",
                    "src": str(self.runs_log),
                }
                node_status[nid] = "live"
            elif hid not in self._helper_runners and not self._helper_has_program(h):
                standing[nid] = {
                    "state": "idle",
                    "helper_state": "not_built",
                    "why": "not built yet — there is no program behind this helper",
                    "src": "plugins/jamflow/HELPERS.md",
                }
                node_status[nid] = "sleep"
            elif last and last.get("status") == "failed":
                standing[nid] = {
                    "state": "bad",
                    "helper_state": "failed",
                    "why": f"failed — {last.get('reason') or 'run failed'} ({last.get('ts', '')})",
                    "src": str(self.runs_log),
                }
                node_status[nid] = "down"
            elif hid == "day-reflection" and not _DR_MOD.settings_status(self.runtime_dir)[0]:
                standing[nid] = {
                    "state": "idle",
                    "helper_state": "asleep",
                    "why": f"asleep — {_DR_MOD.settings_status(self.runtime_dir)[1]}",
                    "src": str(self.runtime_dir / _DR_MOD.SETTINGS_REL),
                }
                node_status[nid] = "sleep"
            elif missing and hs.get("enabled") is not True:
                standing[nid] = {
                    "state": "idle",
                    "helper_state": "asleep",
                    "why": f"asleep — needs {', '.join(missing)}",
                    "src": "plugins/jamflow/HELPERS.md",
                }
                node_status[nid] = "sleep"
            elif not h.get("default_awake") and hs.get("enabled") is not True:
                why = "asleep — switch on to wake"
                if last and last.get("status") == "ok":
                    why += f"; last run: {last.get('reason') or 'ran'} ({last.get('ts', '')})"
                standing[nid] = {
                    "state": "idle",
                    "helper_state": "asleep",
                    "why": why,
                    "src": str(self.helpers_state_file),
                }
                node_status[nid] = "sleep"
            elif self._is_late(h, last):
                standing[nid] = {
                    "state": "warn",
                    "helper_state": "late",
                    "why": f"late — last run {last.get('ts') if last else 'never'}",
                    "src": str(self.runs_log),
                }
                node_status[nid] = "live"
            else:
                note = f"awake — {last.get('reason') or 'ran'} ({last.get('ts')})" if (last and last.get("status") == "ok") else "awake — has not run yet"
                standing[nid] = {
                    "state": "ok",
                    "helper_state": "awake",
                    "why": note,
                    "src": str(self.runs_log if last else self.helpers_state_file),
                }
                node_status[nid] = "live"

            # These opt-in schedules can be on while the helper is still asleep
            # (for example, reflection needs a time zone). Report both facts.
            if hid in ("reminders", "day-reflection"):
                standing[nid]["schedule_enabled"] = hs.get("enabled") is True and hs.get("switched_off") is not True

        return standing, node_status

    def _record_transitions(self, standing: dict[str, dict[str, Any]]) -> None:
        now = _utc_now()
        with self._lock:
            for nid, info in standing.items():
                cur = str(info.get("state") or "idle")
                prev = self._last_states.get(nid)
                self._last_states[nid] = cur
                if prev is not None and prev != cur:
                    row = {"ts": now, "node": nid, "was": prev, "now": cur, "why": info.get("why", "")}
                    self._append_jsonl(self.transitions_log, row)
                    self._emit_event("fire", {
                        "node": nid,
                        "hops": [nid],
                        "kind": "health",
                        "label": f"{nid} {prev} -> {cur}",
                        "detail": {"was": prev, "now": cur, "why": info.get("why", "")},
                    })

    # ── Graph, layout, lock, node detail, history ─────────────────────────────

    def build_graph(self) -> dict[str, Any]:
        core_nodes = [
            {"id": "core:voice-in", "label": "Voice In", "kind": "service", "line": "voice", "zone": "core", "icon": "MIC", "sub": "speech to text", "desc": "Captures spoken input (browser Web Speech or external STT).", "x": 60, "y": 130, "num": "n1"},
            {"id": "core:app", "label": "App", "kind": "service", "line": "voice", "zone": "core", "icon": "APP", "sub": "OpenVoiceUI", "desc": "Main web app serving voice turns, pages, push socket, and plugins.", "x": 300, "y": 210, "num": "n2"},
            {"id": "core:voice-out", "label": "Voice Out", "kind": "service", "line": "voice", "zone": "core", "icon": "TTS", "sub": "text to speech", "desc": "Speaks agent replies and detached late answers.", "x": 60, "y": 290, "num": "n3"},
            {"id": "core:agent", "label": "Agent", "kind": "agent", "line": "agent", "zone": "core", "icon": "AI", "sub": "tmux agent bridge", "desc": "Standalone CLI agent in tmux reached via the bridge.", "x": 540, "y": 210, "num": "n4"},
            {"id": "core:pages", "label": "Pages", "kind": "storage", "line": "storage", "zone": "core", "icon": "PG", "sub": "canvas pages", "desc": "Interactive HTML canvas pages stored on disk.", "x": 300, "y": 380, "num": "n5"},
            {"id": "core:plugins", "label": "Plugins", "kind": "service", "line": "storage", "zone": "core", "icon": "PLG", "sub": "installed plugins", "desc": "Modular features loaded from plugins/*/plugin.json.", "x": 540, "y": 380, "num": "n6"},
            {"id": "core:memory", "label": "Memory", "kind": "storage", "line": "storage", "zone": "core", "icon": "MEM", "sub": "transcripts & files", "desc": "Conversation transcripts, uploads, and workspace storage.", "x": 540, "y": 100, "num": "n7"},
        ]

        helpers = self._all_helpers()
        helper_nodes = []
        for idx, h in enumerate(helpers):
            col = idx % 3
            row = idx // 3
            helper_nodes.append({
                "id": f"helper:{h['id']}",
                "label": h["name"],
                "kind": "helper",
                "line": "helper",
                "zone": "helpers",
                "icon": "HLP",
                "sub": h["when"],
                "desc": h["what"],
                "needs": h["needs"],
                "model": h["model"],
                "writes": h["writes"],
                "x": 820 + col * 220,
                "y": 130 + row * 115,
                "num": f"h{idx + 1}",
            })

        edges = [
            {"id": "core:voice-in>core:app", "from": "core:voice-in", "to": "core:app", "line": "voice"},
            {"id": "core:app>core:voice-out", "from": "core:app", "to": "core:voice-out", "line": "voice"},
            {"id": "core:app>core:agent", "from": "core:app", "to": "core:agent", "line": "agent"},
            {"id": "core:agent>core:memory", "from": "core:agent", "to": "core:memory", "line": "storage"},
            {"id": "core:app>core:pages", "from": "core:app", "to": "core:pages", "line": "storage"},
            {"id": "core:app>core:plugins", "from": "core:app", "to": "core:plugins", "line": "storage"},
        ]
        for h in helpers:
            nid = f"helper:{h['id']}"
            src = "core:agent" if ("model" in (h.get("needs") or [])) else "core:app"
            edges.append({"id": f"{src}>{nid}", "from": src, "to": nid, "line": "helper"})

        zones = [
            {"id": "core", "label": "CORE — app · agent · voice · storage", "hub": True, "x": 30, "y": 70, "w": 730, "h": 410},
            {"id": "helpers", "label": "HELPERS — background jobs (asleep until connected)", "hub": False, "x": 790, "y": 70, "w": 710, "h": 410},
        ]

        return {
            "card_w": 190,
            "cron_count": len(helpers),
            "edges": edges,
            "generated": _utc_now(),
            "graph_rebuilds": 1,
            "held_count": 0,
            "lines": LINES,
            "nodes": core_nodes + helper_nodes,
            "parked_review": 0,
            "retired_edges": [],
            "tenants": [],
            "zones": zones,
        }

    def get_layout(self) -> dict[str, Any]:
        if self.layout_file.is_file():
            try:
                data = json.loads(self.layout_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return {
                        "positions": data.get("positions") if isinstance(data.get("positions"), dict) else {},
                        "locked": bool(data.get("locked", True)),
                        "saved": data.get("saved"),
                    }
            except (OSError, ValueError):
                pass
        return {"positions": {}, "locked": True, "saved": None}

    def set_lock(self, locked: bool) -> dict[str, Any]:
        with self._lock:
            cur = self.get_layout()
            cur["locked"] = bool(locked)
            cur["saved"] = _utc_now()
            _atomic_write_json(self.layout_file, cur)
            return {"locked": cur["locked"], "saved": cur["saved"]}

    def _generated(self, view, graph, mine, *, reset=False, cards=None):
        # Each generated view keeps its own arrangement across Mine edits and restarts.
        if view not in _layouts.VIEWS:
            raise ValueError("Unknown view")
        path = self.state_dir / f"layout-{view}.json"
        saved = {}
        if not reset and path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
        ids = {n["id"] for n in graph["nodes"]}
        if not isinstance(saved, dict) or not isinstance(saved.get("moves", {}), dict):
            raise ValueError("Unreadable layout")
        moves = {i: p for i, p in saved.get("moves", {}).items() if i in ids}
        if not all(map(_layouts.valid_position, moves.values())):
            raise ValueError("Invalid saved moves")
        made = saved.get("made")
        rebuild = (not isinstance(made, dict) or not isinstance(made.get("positions"), dict)
                   or not isinstance(made.get("titles"), list)
                   or not all(map(_layouts.valid_position, made["positions"].values())))
        changed = rebuild or set(made["positions"]) != ids
        if rebuild or (changed and not _layouts.add_cards(made, graph, ids)):
            made = _layouts.generate(view, graph, mine)
        if cards:
            moves.update(cards)
        if changed or cards:
            made["positions"].update(moves)
            _atomic_write_json(path, {"made": made, "moves": moves})
        return made

    def watch_layouts(self):
        with self._lock:
            mine = self.get_layout()
            graph = self.build_graph()
            made, errors = {}, {}
            for view in _layouts.VIEWS:
                try:
                    made[view] = self._generated(view, graph, mine["positions"])
                except (OSError, ValueError):
                    logger.exception("Cannot read Watch layout %s", view)
                    errors[view] = "Layout unavailable"
            return {**mine, "views": ["mine", *_layouts.VIEWS], "made": made, "error": errors}

    def edit_view(self, view, data):
        with self._lock:
            mine = self.get_layout()
            if mine["locked"]:
                return {"error": "Layout locked"}, 423
            if view == "mine":
                positions = data.get("positions", {})
                if not all(map(_layouts.valid_position, positions.values())):
                    return {"error": "Invalid card coordinates"}, 400
                mine.update(positions=positions, saved=_utc_now())
                _atomic_write_json(self.layout_file, mine)
                return mine, 200
            graph = self.build_graph()
            if set(data) == {"view", "reset"} and data["reset"] is True:
                made = self._generated(view, graph, mine["positions"], reset=True)
                return {"view": view, "reset": True, "made": made}, 200
            cards = data.get("cards")
            ids = {n["id"] for n in graph["nodes"]}
            if (set(data) != {"view", "cards"} or not isinstance(cards, dict) or not cards
                    or not ids.issuperset(cards) or not all(map(_layouts.valid_position, cards.values()))):
                return {"error": "Expected known cards with finite coordinates or reset"}, 400
            try:
                self._generated(view, graph, mine["positions"], cards=cards)
            except (OSError, ValueError):
                return {"error": "Cannot save layout"}, 503
            return {"view": view, "saved": len(cards)}, 200

    def snapshot(self) -> dict[str, Any]:
        core_st, core_ns = self._eval_core()
        hlp_st, hlp_ns = self._eval_helpers(core_st)
        standing = {**core_st, **hlp_st}
        node_status = {**core_ns, **hlp_ns}
        self._record_transitions(standing)
        graph = self.build_graph()
        layout = self.get_layout()
        # proven: something really went through this node on this install; wired: it is watched, nothing yet
        proof = {nid: "proven" if nid in self._first_events else "wired" for nid in standing}
        proven = sum(1 for v in proof.values() if v == "proven")
        return {
            "graph": graph,
            "node_status": node_status,
            "standing": standing,
            "layout": {"positions": layout["positions"], "saved": layout["saved"]},
            "layout_state": "ok",
            "feed": {"last_event_ts": self._last_event_ts, "server_ts": time.time()},
            "proof": proof,
            "proof_counts": {"proven": proven, "wired": len(standing) - proven, "dark": 0},
            "capabilities": {"available": False, "tenants": {}},
            "exercise": {},
            "onboard_cursors": {},
            "cache": {"hit": False},
            "notices": self.recent_notices(),
            "ui_version": UI_VERSION,
        }

    def status_only(self) -> dict[str, Any]:
        snap = self.snapshot()
        statuses = snap["node_status"]
        live = sum(1 for nid in snap["standing"] if statuses.get(nid) == "live")
        down = sum(1 for nid in snap["standing"] if statuses.get(nid) == "down")
        return {
            "node_status": snap["node_status"],
            "standing": snap["standing"],
            "feed": snap["feed"],
            "proof": snap["proof"],
            "proof_counts": snap["proof_counts"],
            "onboard_cursors": {},
            "live": live,
            "down": down,
            "notices": snap["notices"],
            "ui_version": UI_VERSION,
        }

    def node_detail(self, node_id: str) -> Optional[dict[str, Any]]:
        snap = self.snapshot()
        nodes = {n["id"]: n for n in snap["graph"]["nodes"]}
        node = nodes.get(node_id)
        if node is None:
            return None
        edges = snap["graph"]["edges"]

        def card(nid: str, line: str) -> dict[str, Any]:
            n = nodes[nid]
            return {"id": nid, "label": n["label"], "kind": n["kind"], "line": line,
                    "status": snap["node_status"].get(nid, "idle"), "standing": snap["standing"].get(nid, {}).get("state", "")}

        neighbors = {
            "in": [card(e["from"], e["line"]) for e in edges if e["to"] == node_id],
            "out": [card(e["to"], e["line"]) for e in edges if e["from"] == node_id],
        }
        recent = [e for e in reversed(self.recent_events(EVENTS_KEPT)) if node_id in (e.get("hops") or [e.get("node")])][:50]
        history: list[dict[str, Any]] = []
        if node_id.startswith("helper:") and self.runs_log.is_file():
            hid = node_id.split(":", 1)[1]
            for line in self.runs_log.read_text(encoding="utf-8").splitlines()[-50:]:
                try:
                    row = json.loads(line)
                    if row.get("helper") == hid:
                        history.append(row)
                except ValueError:
                    continue
        return {
            "node": node,
            "status": snap["node_status"].get(node_id, "idle"),
            "standing": snap["standing"].get(node_id, {}),
            "neighbors": neighbors,
            "recent": recent,
            "history": history[-20:],
            "last": {"ts": recent[0]["ts"], "label": recent[0]["label"]} if recent else None,
            "learnings_n": 0,
            "proof": {"status": snap["proof"].get(node_id, "dark"), **self._first_events.get(node_id, {})},
            "records_stat": {},
            "registry": {},
            "time": _utc_now(),
        }

    def get_history_summary(self, days: int = 7, top: int = 15) -> dict[str, Any]:
        return _HI_MOD.summary(self.transitions_log, days=days, top=top)

    def get_node_history(self, node_id: str, days: int = 30) -> Optional[dict[str, Any]]:
        if node_id not in {n["id"] for n in self.build_graph()["nodes"]}:
            return None
        return _HI_MOD.node_history(self.transitions_log, node_id, days=days)

    def get_node_log(self, node_id: str, n: int = 200, src: int = 0) -> Optional[dict[str, Any]]:
        """The rows of this node in the board's own records. Only files the board writes itself."""
        if node_id not in {x["id"] for x in self.build_graph()["nodes"]}:
            return None
        key, _, name = node_id.partition(":")
        files = [("changes", self.transitions_log, "node", node_id)]
        if key == "helper":
            files.insert(0, ("runs", self.runs_log, "helper", name))
        sources = []
        for i, (kind, path, _f, _v) in enumerate(files):
            st = path.stat() if path.is_file() else None
            sources.append({"i": i, "kind": kind, "path": str(path),
                            "size": st.st_size if st else 0, "mtime": st.st_mtime if st else None})
        src = src if 0 <= src < len(files) else 0
        _kind, path, field, value = files[src]
        rows = [r for r in _HI_MOD.read_rows(path)[0] if r.get(field) == value]
        lines = [" ".join(str(r[k]) for k in ("ts", "status", "reason", "was", "now", "why") if r.get(k)) for r in rows]
        return {"node": node_id, "sources": sources, "selected": src, "lines": lines[-n:], "truncated": len(lines) > n}

    def get_node_doc(self, node_id: str, which: str) -> Optional[dict[str, Any]]:
        """What this node is, in words. There are no written lessons on a fresh install, and it says so."""
        node = next((n for n in self.build_graph()["nodes"] if n["id"] == node_id), None)
        if node is None:
            return None
        if which == "learnings":
            return {"node": node_id, "which": which, "text": "", "entries": []}
        parts = [f"# {node['label']}", str(node.get("desc") or node.get("sub") or "")]
        parts += [f"- {name}: {', '.join(v) if isinstance(v, list) else v}"
                  for name, v in (("Needs", node.get("needs")), ("Runs", node.get("sub") if node.get("kind") == "helper" else None),
                                  ("Writes", node.get("writes"))) if v]
        return {"node": node_id, "which": which, "text": "\n".join(parts), "entries": []}

    def get_custody(self, event_id: str) -> Optional[dict[str, Any]]:
        """One event with the steps it took over the map. None when it is no longer kept."""
        with self._lock:
            ev = next((e for e in reversed(self._recent_events) if e.get("id") == event_id), None)
        if ev is None:
            return None
        names = {n["id"]: n["label"] for n in self.build_graph()["nodes"]}
        src = str((ev.get("detail") or {}).get("src") or "")
        hops = ev.get("hops") or [ev.get("node")]
        steps = [{"what": f"{names.get(a, a)} to {names.get(b, b)}" if b else f"{names.get(a, a)}",
                  "who": names.get(a, a), "where": names.get(b, b) if b else names.get(a, a), "verified": None}
                 for a, b in (list(zip(hops, hops[1:])) or [(hops[0], None)])]
        steps[-1].update({"verified": True, "receipt": src} if src else {})
        return {"event": ev, "steps": steps}

    # ── Helper controls & real runs ───────────────────────────────────────────

    def set_helper_state(self, helper_id: str, *, enabled: Optional[bool] = None, switched_off: Optional[bool] = None, connect: Optional[list[str]] = None) -> dict[str, Any]:
        known = {h["id"] for h in self._all_helpers()}
        if helper_id not in known:
            raise KeyError(f"unknown helper: {helper_id}")
        with self._lock:
            states = self._load_helpers_state()
            cur = dict(states.get(helper_id) or {})
            if enabled is not None:
                cur["enabled"] = bool(enabled)
                if enabled:
                    cur["switched_off"] = False
            if switched_off is not None:
                cur["switched_off"] = bool(switched_off)
            if connect is not None:
                cur["connected"] = sorted(set(cur.get("connected") or []) | set(connect))
            cur["updated_at"] = _utc_now()
            states[helper_id] = cur
            self._save_helpers_state(states)
        snap = self.status_only()
        self._emit_event("status", snap)
        return {"ok": True, "helper": helper_id, "standing": snap["standing"].get(f"helper:{helper_id}")}

    def _files_to_back_up(self) -> tuple[list[str], int]:
        """Regular files below the runtime folder. Links are not followed; key folders and older backups stay out."""
        found: list[str] = []
        size = 0
        for base, dirs, names in os.walk(self.runtime_dir, followlinks=False):
            here = os.path.relpath(base, self.runtime_dir)
            dirs[:] = sorted(d for d in dirs if d not in NOT_BACKED_UP and os.path.join(here, d) != os.path.join("jamflow", "backups"))
            for name in sorted(names):
                full = os.path.join(base, name)
                if os.path.islink(full) or not os.path.isfile(full) or name.endswith(("-wal", "-shm", "-journal", ".tmp")):
                    continue
                found.append(os.path.normpath(os.path.join(here, name)))
                size += os.path.getsize(full)
        return found, size

    def _run_workspace_backup(self) -> tuple[bool, str]:
        if not self.runtime_dir.is_dir():
            return False, f"storage folder missing: {self.runtime_dir}"
        bdir = self.state_dir / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        files, size = self._files_to_back_up()
        free = shutil.disk_usage(bdir).free
        if free < size * 1.1 + 100_000_000:
            return False, f"not enough room: {size // 1_000_000} MB to pack, {free // 1_000_000} MB free"
        name = f"backup-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.zip"
        rel = f"jamflow/backups/{name}"
        gone = 0
        fd = open_beneath(self.runtime_dir, rel + ".part", os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w+b") as raw:
            with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as out:
                for f in files:
                    try:
                        src = os.fdopen(open_beneath(self.runtime_dir, f), "rb")
                    except FileNotFoundError:
                        gone += 1          # went away between the listing and now
                        continue
                    with src:
                        database = src.read(16) == b"SQLite format 3\x00"
                        src.seek(0)
                        with out.open(f, "w", force_zip64=True) as dst:
                            if database:   # a plain copy of a database in use can be torn
                                dst.write(self._database_copy(f))
                            else:
                                shutil.copyfileobj(src, dst, 1 << 20)
            raw.flush()
            os.fsync(raw.fileno())
            raw.seek(0)
            with zipfile.ZipFile(raw) as back:
                bad = back.testzip()
                count = len(back.namelist())
        if bad or count != len(files) - gone:
            return False, f"the zip does not read back: {bad or f'{count} of {len(files) - gone} files'}"
        rename_beneath(self.runtime_dir, rel + ".part", rel)
        kept = sorted(p for p in bdir.glob("backup-*.zip") if p.is_file())
        for old in kept[:-BACKUPS_KEPT]:
            old.unlink()
        return True, f"packed {count} file(s), {size // 1_000_000} MB, and read them back"

    def _database_copy(self, rel: str) -> bytes:
        con = sqlite3.connect(f"file:{quote(str(self.runtime_dir / rel))}?mode=ro", uri=True, timeout=10)
        try:
            return con.serialize()
        finally:
            con.close()

    @staticmethod
    def _norm_wiki_name(name: str) -> str:
        s = name.strip()
        if s.lower().endswith(".md"):
            s = s[:-3]
        return re.sub(r"[\s_]+", "-", s.lower()).strip("-")

    @staticmethod
    def _parse_knowledge_headers(text: str) -> dict[str, str]:
        lines = text.splitlines()
        block: list[str] = []
        if lines and lines[0].strip() == "---":
            for ln in lines[1:60]:
                if ln.strip() == "---":
                    break
                block.append(ln)
        else:
            seen_key = False
            for ln in lines[:25]:
                s = ln.strip()
                if not s:
                    if seen_key:
                        break
                    continue
                if s.startswith("#"):
                    continue
                if ":" in s or (seen_key and s.startswith("-")):
                    block.append(ln)
                    if ":" in s:
                        seen_key = True
                elif seen_key:
                    break

        headers: dict[str, str] = {}
        current_key: Optional[str] = None
        for ln in block:
            s = ln.strip()
            if s.startswith("-") and current_key:
                item = s[1:].strip().strip("\"'")
                if item:
                    headers[current_key] = f"{headers[current_key]}, {item}" if headers[current_key] else item
                continue
            m = re.match(r"^(about|sources|checked|sure)\s*:\s*(.*)$", s, re.I)
            if m:
                current_key = m.group(1).lower()
                val = m.group(2).strip().strip("\"'")
                headers[current_key] = val
            else:
                current_key = None
        return headers

    def _safe_ws_char_count(self, rel: str) -> int:
        try:
            raw = read_beneath(self.workspace_dir, rel, max_bytes=_KNOWLEDGE_READ_MAX_BYTES)
            return len(raw.decode("utf-8", errors="replace"))
        except UnsafePath as exc:
            if exc.errno == errno.EFBIG:
                try:
                    fd = open_beneath(self.workspace_dir, rel)
                    try:
                        return int(os.fstat(fd).st_size)
                    finally:
                        os.close(fd)
                except (OSError, UnsafePath):
                    return _KNOWLEDGE_READ_MAX_BYTES + 1
            return 0
        except OSError:
            return 0

    def _measure_startup_budget(self) -> int:
        rels = ["START.md"]
        try:
            for name, st in sorted(scandir_beneath(self.workspace_dir, "agent"), key=lambda item: item[0].lower()):
                if name.endswith(".md") and stat.S_ISREG(st.st_mode):
                    rels.append(f"agent/{name}")
        except (OSError, UnsafePath):
            pass
        rels.extend(("person/ABOUT.md", "knowledge/index.md"))
        return sum(self._safe_ws_char_count(rel) for rel in rels)

    def _check_knowledge_dir(self) -> tuple[str, int]:
        today = datetime.now(timezone.utc).date()
        page_names: list[str] = []
        try:
            for name, st in sorted(scandir_beneath(self.workspace_dir, "knowledge/pages"), key=lambda item: item[0].lower()):
                if name.endswith(".md") and stat.S_ISREG(st.st_mode):
                    page_names.append(name)
        except (OSError, UnsafePath):
            page_names = []

        known_stems = {self._norm_wiki_name(Path(n).stem) for n in page_names}
        try:
            index_text = read_beneath(self.workspace_dir, "knowledge/index.md", max_bytes=_KNOWLEDGE_READ_MAX_BYTES).decode(
                "utf-8", errors="replace"
            )
        except (OSError, UnsafePath):
            index_text = ""

        indexed_stems = {self._norm_wiki_name(t) for t in WIKI_LINK.findall(index_text)}
        for target in MD_LINK.findall(index_text):
            clean = target.split("#", 1)[0].split("?", 1)[0].rstrip("/")
            if clean:
                indexed_stems.add(self._norm_wiki_name(Path(clean).name))

        stale: list[str] = []
        dead_wiki: list[str] = []
        unindexed: list[str] = []
        unsourced: list[str] = []
        by_about: dict[str, list[str]] = {}

        for name in page_names:
            try:
                text = read_beneath(self.workspace_dir, f"knowledge/pages/{name}", max_bytes=_KNOWLEDGE_READ_MAX_BYTES).decode(
                    "utf-8", errors="replace"
                )
            except (OSError, UnsafePath):
                continue
            headers = self._parse_knowledge_headers(text)

            checked_raw = (headers.get("checked") or "").strip()
            if not checked_raw:
                stale.append(f"{name} (missing checked date)")
            else:
                try:
                    checked_dt = date.fromisoformat(checked_raw[:10])
                    age_days = (today - checked_dt).days
                    if age_days > KNOWLEDGE_STALE_DAYS:
                        stale.append(f"{name} (checked {checked_dt.isoformat()}, {age_days}d ago)")
                except ValueError:
                    stale.append(f"{name} (invalid checked date: {checked_raw[:20]})")

            sources_raw = (headers.get("sources") or "").strip().lower()
            if sources_raw in _EMPTY_SOURCE_VALUES:
                unsourced.append(name)

            about_norm = re.sub(r"\s+", " ", (headers.get("about") or "").strip().lower())
            if about_norm:
                by_about.setdefault(about_norm, []).append(name)

            stem_norm = self._norm_wiki_name(Path(name).stem)
            exact_ref = re.search(rf"(?<![A-Za-z0-9_/-]){re.escape(name)}(?![A-Za-z0-9_-])", index_text)
            if stem_norm not in indexed_stems and not exact_ref:
                unindexed.append(name)

            body = FENCE_RE.sub("", text)
            for target in sorted({t.strip() for t in WIKI_LINK.findall(body) if t.strip()}):
                if self._norm_wiki_name(target) not in known_stems:
                    dead_wiki.append(f"{name} -> [[{target}]]")

        duplicates = [f"{subj}: {', '.join(files)}" for subj, files in sorted(by_about.items()) if len(files) > 1]
        startup_chars = self._measure_startup_budget()
        over_budget = startup_chars > WORKSPACE_STARTUP_BUDGET

        sections: list[str] = [
            "# Knowledge check list",
            "",
            f"Checked: {_utc_now()} | Pages: {len(page_names)} | Startup chars: {startup_chars:,} / {WORKSPACE_STARTUP_BUDGET:,}",
            "",
        ]
        issue_parts: list[str] = []
        if stale:
            issue_parts.append(f"{len(stale)} stale")
            sections.append("## Stale pages")
            sections.extend(f"- {item}" for item in stale)
            sections.append("")
        if dead_wiki:
            issue_parts.append(f"{len(dead_wiki)} dead wiki link(s)")
            sections.append("## Dead wiki links")
            sections.extend(f"- {item}" for item in dead_wiki)
            sections.append("")
        if unindexed:
            issue_parts.append(f"{len(unindexed)} missing from index")
            sections.append("## Missing from knowledge/index.md")
            sections.extend(f"- {item}" for item in unindexed)
            sections.append("")
        if unsourced:
            issue_parts.append(f"{len(unsourced)} unsourced")
            sections.append("## Missing sources")
            sections.extend(f"- {item}" for item in unsourced)
            sections.append("")
        if duplicates:
            issue_parts.append(f"{len(duplicates)} duplicate subject(s)")
            sections.append("## Duplicate subjects")
            sections.extend(f"- {item}" for item in duplicates)
            sections.append("")
        if over_budget:
            issue_parts.append(f"startup over budget ({startup_chars:,}/{WORKSPACE_STARTUP_BUDGET:,})")
            sections.append("## Startup budget exceeded")
            sections.append(
                f"- Startup files total {startup_chars:,} characters (limit {WORKSPACE_STARTUP_BUDGET:,}). "
                "Trim START.md, agent/, person/ABOUT.md, or knowledge/index.md."
            )
            sections.append("")
        if not issue_parts:
            sections.append("- No issues found.")
            sections.append("")

        try:
            atomic_write_beneath(
                self.workspace_dir,
                "knowledge/check-list.md",
                ("\n".join(sections).rstrip() + "\n").encode("utf-8"),
                mode=None,
                create_dirs=False,
            )
        except (OSError, UnsafePath) as exc:
            logger.warning("Knowledge check-list.md write skipped (non-fatal): %s", exc)

        if issue_parts:
            return f"{len(page_names)} page(s), {', '.join(issue_parts)}", len(page_names)
        return f"{len(page_names)} page(s), ok", len(page_names)

    def _has_knowledge_dir(self) -> bool:
        try:
            dfd = open_dir_beneath(self.workspace_dir, "knowledge")
            os.close(dfd)
            return True
        except (OSError, UnsafePath):
            return False

    def _run_knowledge_check(self) -> tuple[bool, str]:
        has_canvas = self.canvas_dir.is_dir()
        has_knowledge = self._has_knowledge_dir()
        if not has_canvas and not has_knowledge:
            return False, f"canvas pages dir missing: {self.canvas_dir}"

        if has_canvas:
            pages = sorted(
                p.name for p in self.canvas_dir.iterdir()
                if p.suffix == ".html" and not p.is_symlink() and p.is_file()
            )
            dead: list[str] = []
            for name in pages:
                text = read_beneath(self.canvas_dir, name, 5_000_000).decode("utf-8", errors="replace")
                for target in sorted({unquote(t) for t in PAGE_LINK.findall(text)}):
                    if not (self.canvas_dir / target).is_file():
                        dead.append(f"{name} -> {target}")
            if dead:
                more = f" and {len(dead) - 3} more" if len(dead) > 3 else ""
                canvas_summary = f"{len(pages)} page(s), {len(dead)} dead link(s): {', '.join(dead[:3])}{more}"
            else:
                canvas_summary = f"{len(pages)} page(s), no dead links between them"
        else:
            canvas_summary = "0 page(s), canvas dir missing"

        if not has_knowledge:
            return True, canvas_summary

        k_summary, _ = self._check_knowledge_dir()
        return True, f"{canvas_summary}; knowledge: {k_summary}"

    def _run_reminders(self) -> tuple[bool, str]:
        return _REM_MOD.run(self._helper_context("reminders"))

    def _run_knowledge_daily_check(self) -> tuple[bool, str]:
        return _KC_MOD.run(self._helper_context("knowledge-daily-check"))

    def _run_day_reflection(self) -> tuple[bool, str]:
        return _DR_MOD.run(self._helper_context("day-reflection"))

    # ── Helpers that run by themselves ────────────────────────────────────────

    def _is_late(self, h: dict[str, Any], last: Optional[dict[str, Any]]) -> bool:
        every = self._every_seconds(h)
        if not every:
            return False
        try:
            then = datetime.strptime(str((last or {})["ts"]), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        except (KeyError, ValueError):
            then = self._started_at
        return time.time() - max(then, self._started_at - every) > every * 1.5

    def _execute_with_timeout(
        self, helper_id: str, fn: Callable[[], Any], max_s: float
    ) -> tuple[Any, bool, Optional[BaseException]]:
        """Run fn for at most max_s. A thread cannot be stopped, so a run that went over time still
        counts as running: the next one does not start beside it."""
        old = self._helper_threads.get(helper_id)
        if old is not None and old.is_alive():
            return None, False, RuntimeError("the run before this one went over time and is still going")
        done = threading.Event()
        box: dict[str, Any] = {}

        def target() -> None:
            try:
                box["value"] = fn()
            except BaseException as exc:
                box["error"] = exc
            finally:
                done.set()

        worker = threading.Thread(target=target, name="jamflow-helper-run", daemon=True)
        self._helper_threads[helper_id] = worker
        worker.start()
        if not done.wait(timeout=max_s):
            return None, True, None
        return box.get("value"), False, box.get("error")

    def run_due_helpers(self, now: Optional[float] = None) -> list[str]:
        """Run every awake helper and enabled scheduled workflow whose time has come. One server process at a time."""
        fd = open_beneath(self.runtime_dir, "jamflow/schedule.lock", os.O_RDWR | os.O_CREAT, 0o600, create_dirs=True)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return []
            ran = []
            now_ts = time.time() if now is None else float(now)
            standing = self.status_only()["standing"]
            last_runs = self._last_helper_runs()
            for h in self._all_helpers():
                every = self._every_seconds(h)
                if not every or (standing.get(f"helper:{h['id']}") or {}).get("helper_state") not in ("awake", "late", "failed"):
                    continue
                limit = self._runs_per_day_limit(h)
                if limit is not None and self._runs_today(h["id"]) >= limit:
                    continue
                try:
                    then = datetime.strptime(str(last_runs[h["id"]]["ts"]), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
                except (KeyError, ValueError):
                    then = 0.0
                due = now_ts - then >= every
                if h["id"] == "day-reflection":   # by the person's day; an hour between two tries, so a failure does not use up the day's runs
                    due = now_ts - then >= 3600 and _DR_MOD.is_due(self.runtime_dir, now=now_ts)
                if due:
                    if h["id"] == "day-reflection" and now is not None:
                        self.run_helper(h["id"], runner=lambda: _DR_MOD.run(
                            self._helper_context("day-reflection"), now=now_ts))
                    else:
                        self.run_helper(h["id"])
                    ran.append(h["id"])
            for wf_id in _TB_MOD.run_due_scheduled_workflows(self, now=now):
                ran.append(f"workflow:{wf_id}")
            return ran
        finally:
            os.close(fd)

    def start_schedule(self, every_s: float = 300.0) -> threading.Thread:
        stop = threading.Event()
        self._schedule_stop = stop

        def loop() -> None:
            while not stop.wait(every_s):
                try:
                    self.run_due_helpers()
                    self.snapshot()          # a change is recorded also when nobody has the board open
                    self._append_jsonl(self.transitions_log, {"ts": _utc_now(), "kind": "alive"})
                except Exception:
                    logger.exception("JamFlow helper schedule: this round failed")

        def turns() -> None:
            try:
                self.mark_start()
            except Exception:
                logger.exception("JamFlow: the start could not be written to the record")
            while not stop.is_set():
                try:
                    self.look_for_turns()
                except Exception:
                    logger.exception("JamFlow: could not look for turns")
                with self._lock:
                    watched = bool(self._subscribers)
                self._somebody_came.wait(TURN_LOOK_S if watched else TURN_REST_S)
                self._somebody_came.clear()

        turns_thread = threading.Thread(target=turns, name="jamflow-turns", daemon=True)
        turns_thread.start()
        th = threading.Thread(target=loop, name="jamflow-schedule", daemon=True)
        th.start()
        self._schedule_threads = (turns_thread, th)
        return th

    def stop_schedule(self) -> None:
        """Stop the turn watcher and helper schedule threads started for this board."""
        stop = getattr(self, "_schedule_stop", None)
        if stop is not None:
            stop.set()
        self._somebody_came.set()
        for thread in getattr(self, "_schedule_threads", ()):
            thread.join(timeout=2.0)

    def mark_start(self) -> None:
        """Write that the server started, with the state every node has now."""
        snap = self.snapshot()
        self._append_jsonl(self.transitions_log, {
            "ts": _utc_now(), "kind": "boot",
            "by_node": {k: v.get("state") for k, v in snap["standing"].items()},
        })

    # ── Turns: what the person said and what the agent answered ───────────────

    def look_for_turns(self) -> int:
        """Turn real turns into events. Reads two things that exist anyway: the bridge's own state and the
        timing row the app writes after each answer. No words of the conversation are read or shown."""
        found = 0
        with self._lock:
            watched = bool(self._subscribers)
        url = self._bridge_url()
        if url and watched:
            ok, _code, data = _probe_http(url, "/health", token=self._bridge_token(), timeout=1.5)
            busy = ok and data.get("state") == "busy"
            if ok:
                if busy and self._agent_busy is False:
                    found += 1
                    self._emit_event("fire", {
                        "node": "core:agent", "hops": ["core:voice-in", "core:app", "core:agent"], "kind": "turn",
                        "line": "agent", "label": "The agent started on a message",
                        "detail": {"src": f"{url}/health", "status": "busy"},
                    })
                self._agent_busy = busy
        else:
            self._agent_busy = None      # not looked: the next look only learns the state
        for row in self._new_turn_rows():
            found += 1
            secs = f" in {row['total_ms'] / 1000:.1f} s" if row["total_ms"] else ""
            spoken = bool(row["tts_text_len"]) and bool(row["tts_success"])
            self._emit_event("fire", {
                "node": "core:agent" if row["error"] else "core:voice-out" if spoken else "core:app",
                "hops": ["core:app", "core:agent"] if row["error"] else
                        ["core:agent", "core:app"] + (["core:voice-out"] if spoken else []),
                "kind": "turn", "line": "voice" if spoken else "agent",
                "label": "A message got no answer" if row["error"] else f"The agent answered{secs}",
                "detail": {"src": f"{self._usage_db.name}: conversation_metrics row {row['id']}",
                           "status": "failed" if row["error"] else "ok", "spoken": spoken},
            })
        return found

    def _new_turn_rows(self) -> list[sqlite3.Row]:
        if not self._usage_db.is_file():
            if self._last_turn_row is None:
                self._last_turn_row = 0
            return []
        con = sqlite3.connect(f"file:{quote(str(self._usage_db))}?mode=ro", uri=True, timeout=1.0)
        try:
            con.row_factory = sqlite3.Row
            if self._last_turn_row is None:       # first look: what is already there is not news
                self._last_turn_row = con.execute("SELECT COALESCE(MAX(id), 0) FROM conversation_metrics").fetchone()[0]
                return []
            rows = con.execute(
                "SELECT id, total_ms, tts_text_len, tts_success, error FROM conversation_metrics WHERE id > ? ORDER BY id LIMIT 50",
                (self._last_turn_row,)).fetchall()
        except sqlite3.OperationalError:          # no such table yet, or the file is locked: look again later
            return []
        finally:
            con.close()
        if rows:
            self._last_turn_row = rows[-1]["id"]
        return rows

    def run_helper(self, helper_id: str, runner: Optional[Callable[[], tuple[bool, str]]] = None) -> dict[str, Any]:
        helpers = {h["id"]: h for h in self._all_helpers()}
        if helper_id not in helpers:
            raise KeyError(f"unknown helper: {helper_id}")
        h = helpers[helper_id]
        nid = f"helper:{helper_id}"
        started = _utc_now()
        with self._lock:
            self._working_helpers[helper_id] = {"started_at": started}
        self._append_jsonl(self.runs_log, {"ts": started, "helper": helper_id, "status": "working", "reason": "started"})
        self._emit_event("fire", {
            "node": nid,
            "hops": ["core:app", nid],
            "kind": "helper",
            "label": f"{h['name']} working",
            "detail": {"helper": helper_id, "status": "working"},
        })

        fn = runner or self._helper_runners.get(helper_id)
        invoke: Optional[Callable[[], Any]] = None
        if fn is not None:
            invoke = fn
        elif self._helper_has_program(h):
            def invoke() -> Any:
                program_fn = self._load_program_runner(helper_id, h)
                return program_fn(self._helper_context(helper_id))
        else:
            invoke = None

        max_s = self._max_s(h)
        try:
            if invoke is None:
                ok, reason = False, "not built yet: there is no program behind this helper"
            else:
                raw, timed_out, error = self._execute_with_timeout(helper_id, invoke, max_s)
                if timed_out:
                    ok, reason = False, f"over time: timed out after {max_s:g}s (limits.max_s)"
                elif error is not None:
                    ok, reason = False, _one_line(str(error) or type(error).__name__)
                elif isinstance(raw, (tuple, list)) and len(raw) == 2:
                    ok, reason = bool(raw[0]), _one_line(raw[1])
                else:
                    ok, reason = False, f"program returned {type(raw).__name__}, expected (ok, one line)"
        except Exception as exc:
            ok, reason = False, _one_line(str(exc) or type(exc).__name__)
        finally:
            with self._lock:
                self._working_helpers.pop(helper_id, None)

        finished = _utc_now()
        status = "ok" if ok else "failed"
        record = {"ts": finished, "helper": helper_id, "status": status, "reason": reason}
        self._append_jsonl(self.runs_log, record)
        self._emit_event("fire", {
            "node": nid,
            "hops": ["core:app", nid],
            "kind": "helper",
            "label": f"{h['name']} {status}: {reason}",
            "detail": {"helper": helper_id, "status": status, "reason": reason},
        })
        snap = self.status_only()
        self._emit_event("status", snap)
        return {"ok": ok, "record": record, "standing": snap["standing"].get(nid)}

    # ── SSE event pub/sub ─────────────────────────────────────────────────────

    def subscribe(self) -> queue.Queue[tuple[str, dict[str, Any]]]:
        q: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue(maxsize=200)
        with self._lock:
            self._subscribers.add(q)
        self._somebody_came.set()
        return q

    def unsubscribe(self, q: queue.Queue[tuple[str, dict[str, Any]]]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _load_first_events(self) -> dict[str, dict[str, str]]:
        try:
            data = json.loads(self.proof_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}

    def _remember_first(self, ev: dict[str, Any]) -> None:
        new = [n for n in (ev.get("hops") or [ev.get("node")]) if n and n not in self._first_events]
        if new:
            self._first_events.update({n: {"first_ts": ev["ts"], "first_label": ev["label"]} for n in new})
            _atomic_write_json(self.proof_file, self._first_events)

    def recent_events(self, n: int) -> list[dict[str, Any]]:
        with self._lock:
            return self._recent_events[-n:] if n > 0 else []

    def _emit_event(self, event_name: str, payload: dict[str, Any]) -> None:
        with self._lock:
            if event_name == "fire":
                now = time.time()
                self._event_n += 1
                # the shape the screen reads: its own id with the time in it, and a time it can parse
                payload = {"id": f"we-{int(now * 1000):013d}-{self._event_n}", "ts": _utc_now(),
                           "line": "helper" if payload.get("kind") == "helper" else "agent", **payload}
                self._last_event_ts = now
                self._recent_events = (self._recent_events + [payload])[-EVENTS_KEPT:]
                self._remember_first(payload)
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait((event_name, payload))
            except queue.Full:
                pass

    # ── Local-install tab views & Flow Builder ────────────────────────────────

    def get_overview(self) -> dict[str, Any]:
        return _TB_MOD.build_overview_view(self, _probe_http)

    def get_agents(self) -> dict[str, Any]:
        return _TB_MOD.build_agents_view(self, _probe_http)

    def get_machines(self) -> dict[str, Any]:
        return _TB_MOD.build_machines_view(self)

    def get_local_ai(self) -> dict[str, Any]:
        return _TB_MOD.build_local_ai_view(self, _probe_http)

    def get_alerts(self) -> dict[str, Any]:
        return _TB_MOD.build_alerts_view(self)

    def get_numbers(self) -> dict[str, Any]:
        return _TB_MOD.build_numbers_view(self)

    def get_builder_catalog(self) -> dict[str, Any]:
        return _TB_MOD.build_catalog(self)

    def list_workflows(self) -> list[dict[str, Any]]:
        return _TB_MOD.list_workflows(self)

    def get_workflow(self, wf_id: str) -> Optional[dict[str, Any]]:
        return _TB_MOD.get_workflow(self, wf_id)

    def create_workflow(self, payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        return _TB_MOD.create_workflow(self, payload)

    def update_workflow(self, wf_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        return _TB_MOD.update_workflow(self, wf_id, payload)

    def get_workflow_schedule(self, wf_id: str) -> Optional[dict[str, Any]]:
        return _TB_MOD.get_workflow_schedule(self, wf_id)

    def run_workflow(self, wf_id: str, now: Optional[float] = None) -> Optional[dict[str, Any]]:
        return _TB_MOD.run_workflow(self, wf_id, now=now)
