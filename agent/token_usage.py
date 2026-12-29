#!/usr/bin/env python3
"""Day totals the CLI program itself recorded, owned by the bridge.

The bridge reads the CLI session files from its own saved positions and keeps
the UTC-day totals itself, independent of any turn. One state file holds the
positions, the identities already counted and the day totals; it is written
beside the real file and renamed in one step, so either all of it is saved or
nothing is. State carries hashes and counts only: no paths, no session ids and
no text.

A record is added to the UTC day written in the record. A record without a time
is "not measured", never today. For cumulative totals the last total per source
is kept, so a repeat adds 0 and a new source starts at its own zero. A file
that became shorter or was replaced starts a new source; records already
counted stay counted once. Identities are kept longer than the longest day
range shown. A program that records nothing yields no figure at all (not a
zero).
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

FIELDS = ("input", "output", "cache_read", "cache_write")
POSITIONS_FILE = "usage-positions.json"
STATE_VERSION = 2
MAX_DAYS = 90
DEFAULT_DAYS = 7
KEEP_DAYS = 400  # at least as long as the longest day range shown (90 days)
_HEAD_LEN = 1024
_TAIL_LEN = 128
_LOCK = threading.RLock()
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


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()[:32]


def _hash_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:32] if raw else ""


def _normal_path(path: Any) -> str:
    return os.path.normpath(os.path.abspath(str(path)))


def _path_key(path: Any) -> str:
    return _hash_text(_normal_path(path))


def _root_key(root: Any) -> str:
    return _hash_text(_normal_path(root))


def _zero() -> dict[str, int]:
    return {f: 0 for f in FIELDS}


def _nonneg_int(v: Any) -> Optional[int]:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return v


def _norm_fields(raw: Any) -> Optional[dict[str, int]]:
    if not isinstance(raw, dict):
        return None
    out: dict[str, int] = {}
    for f in FIELDS:
        val = _nonneg_int(raw.get(f))
        if val is None:
            return None
        out[f] = val
    return out


def _discover(root: Optional[Path]) -> dict[str, os.stat_result]:
    found: dict[str, os.stat_result] = {}
    if root is None or not root.is_dir():
        return found
    for base, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            if not name.endswith(".jsonl"):
                continue
            path = os.path.join(base, name)
            try:
                found[path] = os.stat(path)
            except OSError:
                continue
    return found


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


def _fingerprint(fh: Any, offset: int) -> tuple[str, str]:
    if offset <= 0:
        return "", ""
    fh.seek(0)
    head = _hash_bytes(fh.read(min(offset, _HEAD_LEN)))
    start = max(0, offset - _TAIL_LEN)
    fh.seek(start)
    tail = _hash_bytes(fh.read(offset - start))
    return head, tail


def _codex_values(raw: Any) -> Optional[dict[str, int]]:
    if not isinstance(raw, dict):
        return None
    inp = _nonneg_int(raw.get("input_tokens"))
    out = _nonneg_int(raw.get("output_tokens"))
    cached = _nonneg_int(raw.get("cached_input_tokens", 0))
    if inp is None or out is None or cached is None:
        return None
    # Codex input_tokens includes the cached part; report the fresh part separately.
    return {"input": max(0, inp - cached), "output": out, "cache_read": cached, "cache_write": 0}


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
        val = _nonneg_int(usage.get(key))
        if val is None:
            return None
        out[field] = val
        got = True
    return out if got else None


def _entry_valid(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    offset = _nonneg_int(entry.get("offset"))
    if offset is None:
        return False
    if not isinstance(entry.get("head"), str) or not isinstance(entry.get("tail"), str):
        return False
    if not isinstance(entry.get("mtime_ns"), int) or isinstance(entry.get("mtime_ns"), bool):
        return False
    last = entry.get("last_total")
    return last is None or _norm_fields(last) is not None


def _anchor_codex_last_total(fh: Any, size: int) -> Optional[dict[str, int]]:
    if size <= 0:
        return None
    try:
        start = max(0, size - 262144)
        fh.seek(start)
        raw = fh.read(size - start)
    except OSError:
        return None
    if start > 0:
        nl = raw.find(b"\n")
        raw = raw[nl + 1:] if nl >= 0 else b""
    last: Optional[dict[str, int]] = None
    for line in raw.splitlines():
        try:
            obj = json.loads(line.decode("utf-8", errors="replace"))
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
        vals = _codex_values(info.get("total_token_usage"))
        if vals is not None:
            last = vals
    return last


def _anchor_entry(path: str, st: os.stat_result, fmt: str) -> Optional[dict[str, Any]]:
    size = int(st.st_size)
    try:
        with open(path, "rb") as fh:
            head, tail = _fingerprint(fh, size)
            last_total = _anchor_codex_last_total(fh, size) if fmt == "codex-jsonl" else None
    except OSError:
        return None
    return {
        "offset": size,
        "head": head,
        "tail": tail,
        "mtime_ns": int(st.st_mtime_ns),
        "last_total": last_total,
    }


def _anchor_state(cfg: dict[str, Any], root: Path, fmt: str) -> dict[str, Any]:
    sources: dict[str, Any] = {}
    for path, st in _discover(root).items():
        entry = _anchor_entry(path, st, fmt)
        if entry is not None:
            sources[_path_key(path)] = entry
    return {
        "version": STATE_VERSION,
        "format": fmt,
        "root": _root_key(root),
        "days": {},
        "identities": {},
        "sources": sources,
    }


def _state_valid(state: Any, fmt: str, root: Path) -> bool:
    return (
        isinstance(state, dict)
        and state.get("version") == STATE_VERSION
        and state.get("format") == fmt
        and state.get("root") == _root_key(root)
        and isinstance(state.get("days"), dict)
        and isinstance(state.get("identities"), dict)
        and isinstance(state.get("sources"), dict)
    )


def _normalize_state(state: dict[str, Any]) -> None:
    days: dict[str, Any] = {}
    for day, vals in (state.get("days") or {}).items():
        if not isinstance(day, str) or len(day) != 10:
            continue
        clean = _norm_fields(vals)
        if clean is not None and sum(clean.values()) > 0:
            days[day] = clean
    state["days"] = days
    identities: dict[str, Any] = {}
    for key, day in (state.get("identities") or {}).items():
        if isinstance(key, str) and isinstance(day, str):
            identities[key] = day
    state["identities"] = identities
    sources: dict[str, Any] = {}
    for key, entry in (state.get("sources") or {}).items():
        if isinstance(key, str) and _entry_valid(entry):
            sources[key] = entry
    state["sources"] = sources


def _load_or_anchor(state_dir: Any, cfg: dict[str, Any], root: Path, fmt: str) -> tuple[dict[str, Any], Path, bool]:
    path = positions_path(state_dir)
    state = _read_state(path)
    if not _state_valid(state, fmt, root):
        fresh = _anchor_state(cfg, root, fmt)
        _write_state(path, fresh)
        return fresh, path, True
    _normalize_state(state)
    return state, path, False


def init_state(state_dir: Any, cli_cfg: Any) -> Optional[Path]:
    """Create the one state file on first start; forget vanished files."""
    cfg = _usage_cfg(cli_cfg)
    if cfg is None:
        return None
    root = _session_root(cfg)
    if root is None:
        return None
    fmt = str(cfg.get("format"))
    with _LOCK:
        state, path, _fresh = _load_or_anchor(state_dir, cfg, root, fmt)
        current = _discover(root)
        current_keys = {_path_key(p) for p in current}
        sources = state["sources"]
        kept = {k: v for k, v in sources.items() if k in current_keys}
        if kept != sources:
            state["sources"] = kept
            _write_state(path, state)
        return path


def _record_day(obj: dict[str, Any], payload: Any = None) -> Optional[str]:
    ts = obj.get("timestamp")
    if ts is None and isinstance(payload, dict):
        ts = payload.get("timestamp")
    if ts is None or isinstance(ts, bool):
        return None
    dt: Optional[datetime] = None
    if isinstance(ts, (int, float)):
        val = float(ts)
        if val > 1e12:
            val /= 1000.0
        try:
            dt = datetime.fromtimestamp(val, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(ts, str) and ts.strip():
        try:
            dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _utc_day(now: Any) -> str:
    if now is None:
        dt = datetime.now(timezone.utc)
    elif isinstance(now, str):
        dt = datetime.fromisoformat(now.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _add_day(state: dict[str, Any], day: Optional[str], vals: dict[str, int]) -> bool:
    if day is None or sum(vals.values()) <= 0:
        return False
    acc = state["days"].setdefault(day, _zero())
    for f in FIELDS:
        acc[f] = int(acc.get(f, 0)) + int(vals[f])
    return True


def _identity_key(path_key: str, material: str) -> str:
    return _hash_text(f"{path_key}\x1f{material}")


def _process_line(
    state: dict[str, Any], fmt: str, path_key: str, line_bytes: bytes,
    last_total: Optional[dict[str, int]],
) -> tuple[Optional[dict[str, int]], dict[str, int], bool]:
    """Process one JSON line. Return (new last_total, added counts, changed flag)."""
    added = _zero()
    try:
        obj = json.loads(line_bytes.decode("utf-8", errors="replace"))
    except ValueError:
        return last_total, added, False
    if not isinstance(obj, dict):
        return last_total, added, False
    raw_hash = _hash_bytes(line_bytes)

    if fmt == "claude-jsonl":
        if obj.get("type") != "assistant":
            return last_total, added, False
        msg = obj.get("message")
        if not isinstance(msg, dict):
            return last_total, added, False
        vals = _claude_line_usage(msg)
        if vals is None:
            return last_total, added, False
        mid = msg.get("id")
        material = f"claude-id:{mid}" if isinstance(mid, str) and mid else f"claude-line:{raw_hash}"
        # A message id is unique across sessions: a continued session that copies
        # earlier messages into a new file must not count them again.
        ident = _identity_key("" if material.startswith("claude-id:") else path_key, material)
        day = _record_day(obj)
        identities = state["identities"]
        if ident in identities:
            return last_total, added, False
        identities[ident] = day or ""
        if _add_day(state, day, vals):
            for f in FIELDS:
                added[f] += vals[f]
        return last_total, added, True

    if fmt != "codex-jsonl":
        return last_total, added, False
    if obj.get("type") != "event_msg":
        return last_total, added, False
    payload = obj.get("payload")
    if not isinstance(payload, dict) or payload.get("type") != "token_count":
        return last_total, added, False
    info = payload.get("info")
    if not isinstance(info, dict):
        return last_total, added, False
    total = _codex_values(info.get("total_token_usage"))
    last = _codex_values(info.get("last_token_usage"))
    if total is None and last is None:
        return last_total, added, False
    ident = _identity_key(path_key, f"codex-line:{raw_hash}")
    day = _record_day(obj, payload)
    identities = state["identities"]
    seen = ident in identities
    changed = False

    if total is not None:
        if seen:
            if last_total is None:
                last_total = dict(total)
                changed = True
            elif all(total[f] >= last_total[f] for f in FIELDS) and total != last_total:
                last_total = dict(total)
                changed = True
            return last_total, added, changed
        prev = last_total
        if prev is None:
            delta = dict(total)
        elif all(total[f] == prev[f] for f in FIELDS):
            delta = _zero()
        elif any(total[f] < prev[f] for f in FIELDS):
            delta = dict(total)
        else:
            delta = {f: total[f] - prev[f] for f in FIELDS}
        last_total = dict(total)
        identities[ident] = day or ""
        changed = True
        if _add_day(state, day, delta):
            for f in FIELDS:
                added[f] += delta[f]
        return last_total, added, changed

    # No cumulative total: count the per-call usage once.
    if seen:
        return last_total, added, False
    identities[ident] = day or ""
    changed = True
    if last is not None and _add_day(state, day, last):
        for f in FIELDS:
            added[f] += last[f]
    return last_total, added, changed


def _scan_state(state: dict[str, Any], cfg: dict[str, Any], root: Path) -> tuple[dict[str, int], bool]:
    fmt = str(cfg.get("format"))
    files = _discover(root)
    current_paths = {_path_key(path): (path, st) for path, st in files.items()}
    old_sources = state["sources"]
    new_sources: dict[str, Any] = {}
    added = _zero()
    changed = False

    for pkey, (path, st) in current_paths.items():
        old_entry = old_sources.get(pkey)
        if not _entry_valid(old_entry):
            old_entry = None
        entry = dict(old_entry) if old_entry is not None else None
        offset = int(entry["offset"]) if entry is not None else 0
        last_total = _norm_fields(entry.get("last_total")) if entry is not None else None
        reset = entry is None
        try:
            with open(path, "rb") as fh:
                if entry is not None:
                    if int(st.st_size) < offset:
                        reset = True
                    elif offset > 0:
                        try:
                            head_now, tail_now = _fingerprint(fh, offset)
                        except OSError:
                            head_now, tail_now = "", ""
                        if head_now != entry.get("head") or tail_now != entry.get("tail"):
                            reset = True
                        elif int(st.st_size) == offset and int(st.st_mtime_ns) != int(entry.get("mtime_ns", -1)):
                            reset = True
                if reset:
                    offset = 0
                    last_total = None
                size = int(st.st_size)
                consumed = offset
                if size > offset:
                    try:
                        fh.seek(offset)
                        raw = fh.read(size - offset)
                    except OSError:
                        raw = b""
                    nl = raw.rfind(b"\n") if raw else -1
                    if nl >= 0:
                        complete = raw[: nl + 1]
                        consumed = offset + len(complete)
                        for line in complete.split(b"\n"):
                            if not line:
                                continue
                            line_bytes = line.rstrip(b"\r")
                            if not line_bytes:
                                continue
                            last_total, line_added, line_changed = _process_line(
                                state, fmt, pkey, line_bytes, last_total
                            )
                            if line_changed:
                                changed = True
                            for f in FIELDS:
                                added[f] += line_added[f]
                if consumed > 0:
                    try:
                        head, tail = _fingerprint(fh, consumed)
                    except OSError:
                        head, tail = "", ""
                else:
                    head, tail = "", ""
                new_entry = {
                    "offset": consumed,
                    "head": head,
                    "tail": tail,
                    "mtime_ns": int(st.st_mtime_ns),
                    "last_total": last_total,
                }
        except OSError:
            if entry is not None:
                new_sources[pkey] = entry
            continue
        if reset or new_entry != old_entry:
            changed = True
        new_sources[pkey] = new_entry

    if new_sources != old_sources:
        changed = True
    state["sources"] = new_sources
    if _prune_state(state):
        changed = True
    return added, changed


def _prune_state(state: dict[str, Any]) -> bool:
    latest: Optional[str] = None
    for day in list(state["days"].keys()) + [v for v in state["identities"].values() if len(v) == 10]:
        if isinstance(day, str) and len(day) == 10 and (latest is None or day > latest):
            try:
                datetime.strptime(day, "%Y-%m-%d")
            except ValueError:
                continue
            latest = day
    if latest is None:
        return False
    try:
        cutoff = (datetime.strptime(latest, "%Y-%m-%d").date() - timedelta(days=KEEP_DAYS)).isoformat()
    except ValueError:
        return False
    changed = False
    days = {d: v for d, v in state["days"].items() if d >= cutoff}
    if days != state["days"]:
        state["days"] = days
        changed = True
    identities = {
        k: v for k, v in state["identities"].items()
        if not (isinstance(v, str) and len(v) == 10 and v < cutoff)
    }
    if identities != state["identities"]:
        state["identities"] = identities
        changed = True
    return changed


def _with_scan(state_dir: Any, cli_cfg: Any) -> Optional[tuple[dict[str, Any], dict[str, int]]]:
    cfg = _usage_cfg(cli_cfg)
    if cfg is None:
        return None
    root = _session_root(cfg)
    if root is None:
        return None
    fmt = str(cfg.get("format"))
    with _LOCK:
        state, path, _fresh = _load_or_anchor(state_dir, cfg, root, fmt)
        added, changed = _scan_state(state, cfg, root)
        if changed:
            _write_state(path, state)
        return state, added


def usage_for(state_dir: Any, cli_cfg: Any, rec: Any) -> Optional[dict[str, int]]:
    """The measured four numbers added since the last reading, or None."""
    got = _with_scan(state_dir, cli_cfg)
    if got is None:
        return None
    _state, added = got
    return dict(added) if sum(added.values()) > 0 else None


def totals_by_day(state_dir: Any, cli_cfg: Any) -> dict[str, dict[str, int]]:
    """All measured UTC-day totals stored by the bridge."""
    got = _with_scan(state_dir, cli_cfg)
    if got is None:
        return {}
    state, _added = got
    return {day: {f: int(vals.get(f, 0)) for f in FIELDS} for day, vals in sorted(state["days"].items())}


def _clamp_days(days: Any) -> int:
    try:
        n = int(days)
    except (TypeError, ValueError):
        n = DEFAULT_DAYS
    return max(1, min(MAX_DAYS, n))


def summary(state_dir: Any, cli_cfg: Any, *, days: int = DEFAULT_DAYS, now: Any = None) -> dict[str, Any]:
    """Day totals for the last `days` UTC days. Unmeasured days are None, never zero."""
    n = _clamp_days(days)
    today = _utc_day(now)
    end = datetime.strptime(today, "%Y-%m-%d").date()
    wanted = [(end - timedelta(days=n - 1 - i)).isoformat() for i in range(n)]
    got = _with_scan(state_dir, cli_cfg)
    stored = got[0]["days"] if got is not None else {}
    history: list[dict[str, Any]] = []
    today_entry: Optional[dict[str, Any]] = None
    for day in wanted:
        vals = _norm_fields(stored.get(day))
        if vals is not None and sum(vals.values()) > 0:
            entry = {"day": day, **vals, "total": sum(vals.values())}
            if day == today:
                today_entry = dict(entry)
        else:
            entry = {"day": day, **{f: None for f in FIELDS}, "total": None}
        history.append(entry)
    return {
        "days": n,
        "measured": any(h["total"] is not None for h in history),
        "today": today_entry,
        "history": history,
    }


def usage_report(state_dir: Any, cli_cfg: Any, *, days: int = DEFAULT_DAYS, now: Any = None) -> dict[str, Any]:
    """Totals per day for the bridge answer: only measured days, never a zero."""
    s = summary(state_dir, cli_cfg, days=days, now=now)
    totals: dict[str, dict[str, int]] = {}
    for h in s["history"]:
        if h["total"] is None:
            continue
        totals[h["day"]] = {
            "input": int(h["input"]),
            "output": int(h["output"]),
            "cache_read": int(h["cache_read"]),
            "cache_write": int(h["cache_write"]),
            "total": int(h["total"]),
        }
    return {"days": s["days"], "totals": totals}
