"""The "Reminders and promises" helper (JamFlow).

Reads reminders from ``reminders.jsonl`` in the workspace folder. Each line is
one JSON object: ``{"id", "text", "due", "tz", "status"}``. A due reminder that
is still open is put in front of the owner once through the helper context's
``notify``. Sent state lives in ``runtime/jamflow/reminders-state.json`` so a
restart or a night switched off never repeats a notice. A line that cannot be
read is reported in the one-line result instead of being dropped.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REMINDERS_NAME = "reminders.jsonl"
STATE_NAME = "reminders-state.json"
# A reminder noticed later than this after its due time is marked late (once).
LATE_AFTER_S = 15 * 60
_SKIP_STATUSES = frozenset({"done", "cancelled", "canceled"})


def _one_line(value: Any) -> str:
    return " ".join(str(value if value is not None else "").splitlines()).strip()


def _load_state(path: Path) -> tuple[dict[str, Any], str]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"sent": {}}, ""
    except OSError as exc:
        return {"sent": {}}, f"{STATE_NAME} could not be read: {exc}"
    try:
        data = json.loads(raw)
    except ValueError:
        return {"sent": {}}, f"{STATE_NAME} could not be read: not JSON"
    if not isinstance(data, dict):
        return {"sent": {}}, f"{STATE_NAME} could not be read: not a JSON object"
    sent = data.get("sent")
    if not isinstance(sent, dict):
        return {"sent": {}}, f"{STATE_NAME} could not be read: sent is not an object"
    for key, value in sent.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            return {"sent": {}}, f"{STATE_NAME} could not be read: sent entry is not an object"
    return {"sent": sent}, ""


def _same_due(saved: Any, due_ts: float) -> bool:
    if isinstance(saved, bool) or not isinstance(saved, (int, float)):
        return False
    try:
        return abs(float(saved) - float(due_ts)) < 1e-6
    except (TypeError, ValueError):
        return False


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def _due_timestamp(due_raw: str, tz_name: str) -> float:
    """The moment a local date-time in ``tz_name`` happens, following summer and winter time."""
    try:
        zone = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise ValueError(f"unknown time zone {tz_name!r}") from None
    due = datetime.fromisoformat(due_raw)
    if due.tzinfo is None:
        due = due.replace(tzinfo=zone)
    return due.timestamp()


def _read_reminders(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], []
    except OSError as exc:
        return [], [f"file could not be read: {exc}"]
    rows: list[dict[str, Any]] = []
    unreadable: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            unreadable.append(f"line {number}: not JSON")
            continue
        if not isinstance(row, dict):
            unreadable.append(f"line {number}: not an object")
            continue
        rid = row.get("id")
        text_value = row.get("text")
        due_raw = row.get("due")
        tz_name = row.get("tz")
        status = row.get("status", "open")
        if not isinstance(rid, str) or not rid.strip():
            unreadable.append(f"line {number}: missing id")
            continue
        if not isinstance(text_value, str) or not text_value.strip():
            unreadable.append(f"line {number}: missing text")
            continue
        if not isinstance(due_raw, str) or not due_raw.strip():
            unreadable.append(f"line {number}: missing due")
            continue
        if not isinstance(tz_name, str) or not tz_name.strip():
            unreadable.append(f"line {number}: missing tz")
            continue
        if status is not None and not isinstance(status, str):
            unreadable.append(f"line {number}: status is not text")
            continue
        try:
            due_ts = _due_timestamp(due_raw.strip(), tz_name.strip())
        except ValueError as exc:
            unreadable.append(f"line {number}: {exc}")
            continue
        rows.append({
            "id": rid.strip(),
            "text": _one_line(text_value),
            "due_ts": due_ts,
            "status": (status or "open").strip().lower(),
            "line": number,
        })
    return rows, unreadable


def run(ctx: Any, now: float | None = None) -> tuple[bool, str]:
    """Notice every due open reminder once; report unreadable lines on the helper's node."""
    now_ts = time.time() if now is None else float(now)
    workspace_dir = Path(ctx["workspace_dir"])
    runtime_dir = Path(ctx["runtime_dir"])
    reminders_path = workspace_dir / REMINDERS_NAME
    state_path = runtime_dir / "jamflow" / STATE_NAME
    log = ctx.get("log")

    rows, unreadable = _read_reminders(reminders_path)
    state, state_error = _load_state(state_path)
    if state_error:
        if callable(log):
            log(f"unreadable state: {state_error}")
        return False, state_error
    sent: dict[str, Any] = state["sent"]

    noticed = 0
    late_count = 0
    held_back = 0
    for row in rows:
        rid = row["id"]
        if row["status"] in _SKIP_STATUSES:
            continue
        previous = sent.get(rid)
        if isinstance(previous, dict) and _same_due(previous.get("due"), row["due_ts"]):
            continue
        if now_ts < row["due_ts"]:
            continue
        late = (now_ts - row["due_ts"]) > LATE_AFTER_S
        line = f"Late reminder: {row['text']}" if late else row["text"]
        ok = ctx["notify"](line)
        if not ok:
            held_back += 1
            continue
        sent[rid] = {
            "sent_at": datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "due": row["due_ts"],
            "late": bool(late),
        }
        _save_state(state_path, state)
        noticed += 1
        if late:
            late_count += 1

    if callable(log):
        for item in unreadable:
            log(f"unreadable reminder {item}")
        if noticed:
            log(f"noticed {noticed} reminder(s)")
        if held_back:
            log(f"{held_back} reminder notice(s) held back by the daily limit")

    parts: list[str] = []
    if noticed:
        parts.append(f"noticed {noticed}" + (f" ({late_count} late)" if late_count else ""))
    if held_back:
        parts.append(f"{held_back} held back (daily notice limit)")
    if unreadable:
        parts.append(f"{len(unreadable)} unreadable line(s): " + "; ".join(unreadable))
    if not parts:
        return True, "nothing due"
    return held_back == 0, "; ".join(parts)
