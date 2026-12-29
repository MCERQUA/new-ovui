"""Measured token counts per agent and UTC day.

Numbers come only from what an agent program or model endpoint itself reported
for a turn. One row per agent and UTC day, added up. No conversation text, no
paths, no session ids: a row carries only the agent id, the UTC day, and the
four numbers (input, output, cache read, cache write).

The rows and the identities already counted live in one file, written in one
step (beside the real file, then renamed): either both are saved or neither is.
A failed write loses nothing, so a retry counts the turn once. An agent with no
recorded turns has no row; callers show "not measured" rather than a zero
nobody counted. Identities are kept longer than the longest day range shown.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix fallback
    fcntl = None

FIELDS = ("input", "output", "cache_read", "cache_write")
VERSION = 2
DEFAULT_DAYS = 7
MAX_DAYS = 90
# Kept at least as long as the longest range shown (MAX_DAYS); 400 days gives
# plenty of margin so an older turn is never counted a second time.
TURN_LEDGER_KEEP_DAYS = 400
_LOCK = threading.RLock()


def default_runtime_dir() -> Path:
    env = os.environ.get("JAMFLOW_RUNTIME_DIR", "").strip()
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[1] / "runtime"


def _rt(runtime_dir: Any) -> Path:
    return Path(runtime_dir) if runtime_dir is not None else default_runtime_dir()


def _state_dir(runtime_dir: Any) -> Path:
    return _rt(runtime_dir) / "jamflow"


def _rows_path(runtime_dir: Any) -> Path:
    return _state_dir(runtime_dir) / "token-history.json"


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


def _clamp_days(days: Any) -> int:
    try:
        n = int(days)
    except (TypeError, ValueError):
        n = DEFAULT_DAYS
    return max(1, min(MAX_DAYS, n))


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return raw if isinstance(raw, dict) else default


def _read_store(runtime_dir: Any) -> dict[str, Any]:
    path = _rows_path(runtime_dir)
    data = _read_json(path, {"version": VERSION, "rows": [], "counted": {}})
    if not isinstance(data.get("rows"), list):
        data["rows"] = []
    if not isinstance(data.get("counted"), dict):
        data["counted"] = {}
    return data


def _atomic_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, sort_keys=True)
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


@contextlib.contextmanager
def _locked(runtime_dir: Any) -> Iterator[None]:
    d = _state_dir(runtime_dir)
    d.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        fh = None
        try:
            if fcntl is not None:
                fh = open(d / "token-history.lock", "a+")
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            if fh is not None:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                finally:
                    fh.close()


def _nonneg_int(v: Any) -> Optional[int]:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return v


def _clean_usage(usage: Any) -> Optional[dict[str, int]]:
    if not isinstance(usage, dict):
        return None
    out: dict[str, int] = {}
    for f in FIELDS:
        if f not in usage:
            return None
        v = _nonneg_int(usage.get(f))
        if v is None:
            return None
        out[f] = v
    if sum(out.values()) <= 0:
        return None
    return out


def from_anthropic_usage(raw: Any) -> Optional[dict[str, int]]:
    """Map an Anthropic-style usage object to our four counts."""
    if not isinstance(raw, dict):
        return None
    vals = {
        "input": _nonneg_int(raw.get("input_tokens", 0)),
        "output": _nonneg_int(raw.get("output_tokens", 0)),
        "cache_read": _nonneg_int(raw.get("cache_read_input_tokens", 0)),
        "cache_write": _nonneg_int(raw.get("cache_creation_input_tokens", 0)),
    }
    if any(v is None for v in vals.values()):
        return None
    return _clean_usage(vals)


def from_openai_usage(raw: Any) -> Optional[dict[str, int]]:
    """Map an OpenAI-style usage object (prompt/completion + cached) to our four."""
    if not isinstance(raw, dict):
        return None
    prompt = _nonneg_int(raw.get("prompt_tokens", raw.get("input_tokens", 0)))
    completion = _nonneg_int(raw.get("completion_tokens", raw.get("output_tokens", 0)))
    if prompt is None or completion is None:
        return None
    details = raw.get("prompt_tokens_details")
    cached = None
    if isinstance(details, dict):
        cached = _nonneg_int(details.get("cached_tokens"))
    if cached is None:
        cached = _nonneg_int(raw.get("cached_tokens", 0))
    if cached is None:
        return None
    return _clean_usage({
        "input": max(0, prompt - cached),
        "output": completion,
        "cache_read": cached,
        "cache_write": 0,
    })


def _turn_key(agent: str, turn_id: Optional[str]) -> Optional[str]:
    if not isinstance(turn_id, str) or not turn_id.strip():
        return None
    raw = f"{agent}|{turn_id.strip()}"
    return hashlib.sha256(raw.encode("utf-8", "surrogateescape")).hexdigest()[:32]


def record(
    agent_id: str,
    usage: Any,
    *,
    turn_id: Optional[str] = None,
    runtime_dir: Any = None,
    now: Any = None,
) -> bool:
    """Add one turn's measured counts to its agent's row for the UTC day.

    Returns True when a row changed. A turn id already recorded is ignored, so
    a restart or repeated delivery cannot count the same turn twice. The row and
    the counted identity go into the same file in one atomic write.
    """
    if not isinstance(agent_id, str) or not agent_id.strip():
        return False
    clean = _clean_usage(usage)
    if clean is None:
        return False
    agent = agent_id.strip()
    day = _utc_day(now)
    key = _turn_key(agent, turn_id)
    with _locked(runtime_dir):
        rows_path = _rows_path(runtime_dir)
        data = _read_store(runtime_dir)
        rows = data["rows"]
        counted = data["counted"]
        if key is not None and key in counted:
            return False
        row = None
        for r in rows:
            if isinstance(r, dict) and r.get("agent") == agent and r.get("day") == day:
                row = r
                break
        if row is None:
            row = {"agent": agent, "day": day, **{f: 0 for f in FIELDS}}
            rows.append(row)
        for f in FIELDS:
            base = _nonneg_int(row.get(f)) or 0
            row[f] = base + clean[f]
        if key is not None:
            cutoff = (datetime.strptime(day, "%Y-%m-%d").date() - timedelta(days=TURN_LEDGER_KEEP_DAYS)).isoformat()
            counted = {k: v for k, v in counted.items() if isinstance(v, str) and v >= cutoff}
            counted[key] = day
            data["counted"] = counted
        data["version"] = VERSION
        data["rows"] = rows
        # One write holds both the row and the already-counted note.
        _atomic_write(rows_path, data)
        return True


CORE_AGENT_ID = "core:agent"


def record_bridge_turn(
    usage: Any,
    *,
    turn_id: Optional[str] = None,
    agent_id: str = CORE_AGENT_ID,
    runtime_dir: Any = None,
) -> bool:
    """The one place both the helper board and the talk gateway record a bridge turn.

    Both paths see the same bridge turn id, so a turn that arrives twice is added once.
    """
    try:
        return record(agent_id, usage, turn_id=turn_id, runtime_dir=runtime_dir)
    except OSError:
        return False


def _day_range(today: str, days: int) -> list[str]:
    end = datetime.strptime(today, "%Y-%m-%d").date()
    return [(end - timedelta(days=days - 1 - i)).isoformat() for i in range(days)]


def summary(
    agent_id: str,
    *,
    days: int = DEFAULT_DAYS,
    runtime_dir: Any = None,
    now: Any = None,
) -> dict[str, Any]:
    """Last `days` UTC days for one agent; unmeasured days are None, never zero."""
    today = _utc_day(now)
    n = _clamp_days(days)
    wanted = _day_range(today, n)
    wanted_set = set(wanted)
    data = _read_store(runtime_dir)
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    totals: dict[str, dict[str, int]] = {}
    for r in rows:
        if not isinstance(r, dict) or r.get("agent") != agent_id:
            continue
        day = r.get("day")
        if not isinstance(day, str) or day not in wanted_set:
            continue
        acc = totals.setdefault(day, {f: 0 for f in FIELDS})
        for f in FIELDS:
            v = _nonneg_int(r.get(f))
            if v:
                acc[f] += v
    history: list[dict[str, Any]] = []
    today_entry: Optional[dict[str, Any]] = None
    for d in wanted:
        vals = totals.get(d)
        if vals and sum(vals.values()) > 0:
            entry = {"day": d, **vals, "total": sum(vals.values())}
        else:
            entry = {"day": d, **{f: None for f in FIELDS}, "total": None}
        history.append(entry)
        if d == today and entry["total"] is not None:
            today_entry = dict(entry)
    return {
        "agent": agent_id,
        "measured": any(h["total"] is not None for h in history),
        "today": today_entry,
        "history": history,
    }


def known_agents(*, runtime_dir: Any = None) -> list[str]:
    data = _read_store(runtime_dir)
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    seen: set[str] = set()
    for r in rows:
        if isinstance(r, dict) and isinstance(r.get("agent"), str) and r["agent"]:
            seen.add(r["agent"])
    return sorted(seen)


def agents_summary(
    agent_ids: Any,
    *,
    days: int = DEFAULT_DAYS,
    runtime_dir: Any = None,
    now: Any = None,
) -> list[dict[str, Any]]:
    """Summaries for the listed agents first, then any other agent in the store."""
    ids: list[str] = []
    for a in list(agent_ids or []):
        if isinstance(a, str) and a and a not in ids:
            ids.append(a)
    for a in known_agents(runtime_dir=runtime_dir):
        if a not in ids:
            ids.append(a)
    return [summary(a, days=days, runtime_dir=runtime_dir, now=now) for a in ids]
