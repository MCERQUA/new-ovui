#!/usr/bin/env python3
"""Token counts the CLI program itself recorded for a turn.

The bridge never estimates from text length. A CLI descriptor may carry a
"usage" block naming its session-file format and folder. The bridge keeps one
small position file in its own state folder: the end of the last reading for
each session file. The very first start takes the present file ends as its
beginning. When a turn ends or is aborted, the bridge reads only what lies
past the saved positions and saves the new ends, so a line written after
`say --done` is counted once, with the next turn. Files that no longer exist
are forgotten. A program that records nothing yields no figure at all (not a
zero).
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

FIELDS = ("input", "output", "cache_read", "cache_write")
POSITIONS_FILE = "usage-positions.json"
STATE_VERSION = 1
_CLAUDE_KEYS = {
    "input": "input_tokens",
    "output": "output_tokens",
    "cache_read": "cache_read_input_tokens",
    "cache_write": "cache_creation_input_tokens",
}


def _usage_cfg(cli_cfg: Any) -> Optional[dict[str, Any]]:
    u = cli_cfg.get("usage") if isinstance(cli_cfg, dict) else None
    return u if isinstance(u, dict) and u.get("format") else None


def _session_root(cfg: dict[str, Any]) -> Optional[Path]:
    env_name = str(cfg.get("root_env") or "")
    root = (os.environ.get(env_name, "") if env_name else "") or str(cfg.get("root_default") or "")
    if not root:
        return None
    root = os.path.expanduser(os.path.expandvars(root))
    sub = str(cfg.get("sessions_subdir") or "").strip("/")
    return Path(root) / sub if sub else Path(root)


def _files(root: Optional[Path]) -> dict[str, int]:
    sizes: dict[str, int] = {}
    if root is None or not root.is_dir():
        return sizes
    for base, _dirs, names in os.walk(root):
        for name in names:
            if not name.endswith(".jsonl"):
                continue
            path = os.path.join(base, name)
            try:
                sizes[path] = os.path.getsize(path)
            except OSError:
                continue
    return sizes


def positions_path(state_dir: Any) -> Path:
    return Path(state_dir) / POSITIONS_FILE


def _read_state(path: Path) -> Optional[dict[str, Any]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def _write_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _anchor(cfg: dict[str, Any], root: Path) -> dict[str, Any]:
    """A fresh position file taking the present file ends as the beginning."""
    return {
        "version": STATE_VERSION,
        "format": str(cfg.get("format")),
        "root": str(root),
        "files": _files(root),
    }


def _valid_offset(v: Any) -> Optional[int]:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return v


def _prune(state: dict[str, Any], cfg: dict[str, Any], root: Path) -> bool:
    """Forget files that no longer exist; keep positions for existing ones."""
    current = _files(root)
    old = state.get("files") if isinstance(state.get("files"), dict) else {}
    files: dict[str, int] = {}
    for path in current:
        off = _valid_offset(old.get(path))
        if off is not None:
            files[path] = off
    changed = files != old
    state["files"] = files
    return changed


def init_state(state_dir: Any, cli_cfg: Any) -> Optional[Path]:
    """Create the one position file on first start; forget vanished files."""
    cfg = _usage_cfg(cli_cfg)
    if cfg is None:
        return None
    root = _session_root(cfg)
    if root is None:
        return None
    path = positions_path(state_dir)
    state = _read_state(path)
    if (
        not isinstance(state, dict)
        or state.get("format") != str(cfg.get("format"))
        or state.get("root") != str(root)
        or not isinstance(state.get("files"), dict)
    ):
        _write_state(path, _anchor(cfg, root))
        return path
    if _prune(state, cfg, root):
        _write_state(path, state)
    return path


def _int_or_none(v: Any) -> Optional[int]:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return v


def _claude_line_usage(msg: dict[str, Any]) -> Optional[dict[str, int]]:
    usage = msg.get("usage")
    if not isinstance(usage, dict):
        return None
    out: dict[str, int] = {}
    got = False
    for field, key in _CLAUDE_KEYS.items():
        if key not in usage:
            out[field] = 0
            continue
        val = _int_or_none(usage.get(key))
        if val is None:
            return None
        out[field] = val
        got = True
    return out if got else None


def _claude_usage(chunks: list[str]) -> Optional[dict[str, int]]:
    """Claude Code transcripts: assistant lines carry message.id and message.usage."""
    by_id: dict[str, dict[str, int]] = {}
    for ci, chunk in enumerate(chunks):
        for li, line in enumerate(chunk.splitlines()):
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict) or obj.get("type") != "assistant":
                continue
            msg = obj.get("message")
            if not isinstance(msg, dict):
                continue
            vals = _claude_line_usage(msg)
            if vals is None:
                continue
            mid = msg.get("id")
            key = mid if isinstance(mid, str) and mid else f"anon:{ci}:{li}"
            # Several lines can belong to one response (same message.id): count it once.
            by_id[key] = vals
    if not by_id:
        return None
    return {f: sum(v[f] for v in by_id.values()) for f in FIELDS}


def _codex_usage(chunks: list[str]) -> Optional[dict[str, int]]:
    """Codex rollouts: event_msg token_count info.last_token_usage per model call."""
    totals = {f: 0 for f in FIELDS}
    seen_cumulative: set[tuple[Any, ...]] = set()
    found = False
    for chunk in chunks:
        for line in chunk.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict) or obj.get("type") != "event_msg":
                continue
            payload = obj.get("payload")
            if not isinstance(payload, dict) or payload.get("type") != "token_count":
                continue
            info = payload.get("info")
            if not isinstance(info, dict):
                continue
            last = info.get("last_token_usage")
            if not isinstance(last, dict):
                continue
            cumulative = info.get("total_token_usage")
            if isinstance(cumulative, dict):
                marker = tuple(cumulative.get(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"))
                if marker in seen_cumulative:
                    continue
                seen_cumulative.add(marker)
            inp = _int_or_none(last.get("input_tokens"))
            cached = _int_or_none(last.get("cached_input_tokens", 0))
            out = _int_or_none(last.get("output_tokens"))
            if inp is None or cached is None or out is None:
                continue
            # Codex input_tokens includes the cached part; report the fresh part separately.
            totals["input"] += max(0, inp - cached)
            totals["output"] += out
            totals["cache_read"] += cached
            found = True
    return totals if found else None


def _read_appended(cfg: dict[str, Any], state: dict[str, Any]) -> list[str]:
    """Read only complete lines past the saved ends; advance ends and forget gone files."""
    root = _session_root(cfg)
    current = _files(root)
    old = state.get("files") if isinstance(state.get("files"), dict) else {}
    chunks: list[str] = []
    new_files: dict[str, int] = {}
    for path, size in current.items():
        offset = _valid_offset(old.get(path))
        if offset is None or size < offset:
            offset = 0
        consumed = offset
        if size > offset:
            try:
                with open(path, "rb") as fh:
                    fh.seek(offset)
                    raw = fh.read(size - offset)
            except OSError:
                raw = b""
            if raw:
                nl = raw.rfind(b"\n")
                if nl >= 0:
                    complete = raw[: nl + 1]
                    chunks.append(complete.decode("utf-8", errors="replace"))
                    consumed = offset + len(complete)
        new_files[path] = consumed
    state["files"] = new_files
    return chunks


def usage_for(state_dir: Any, cli_cfg: Any, rec: Any) -> Optional[dict[str, int]]:
    """The four numbers recorded since the last reading, cached on the turn record."""
    if not isinstance(rec, dict):
        return None
    cached = rec.get("usage")
    if isinstance(cached, dict) and all(
        isinstance(cached.get(f), int) and not isinstance(cached.get(f), bool) and cached.get(f) >= 0
        for f in FIELDS
    ):
        return {f: int(cached[f]) for f in FIELDS}
    cfg = _usage_cfg(cli_cfg)
    if cfg is None:
        return None
    root = _session_root(cfg)
    if root is None:
        return None
    path = positions_path(state_dir)
    state = _read_state(path)
    if (
        not isinstance(state, dict)
        or state.get("format") != str(cfg.get("format"))
        or state.get("root") != str(root)
        or not isinstance(state.get("files"), dict)
    ):
        state = _anchor(cfg, root)
    chunks = _read_appended(cfg, state)
    _write_state(path, state)
    if not chunks:
        return None
    fmt = state.get("format")
    if fmt == "claude-jsonl":
        counts = _claude_usage(chunks)
    elif fmt == "codex-jsonl":
        counts = _codex_usage(chunks)
    else:
        counts = None
    if not counts or sum(counts.values()) <= 0:
        return None
    rec["usage"] = counts
    return counts


def done_fields(state_dir: Any, cli_cfg: Any, rec: Any) -> dict[str, Any]:
    """The one-line bridge call: {"usage": {...}} when the CLI recorded counts, else {}."""
    counts = usage_for(state_dir, cli_cfg, rec)
    return {"usage": counts} if counts else {}
