"""Read one person's calendar day from server-dated transcript folders."""
from __future__ import annotations

import json
import os
import re
import stat
import time as clock
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from app.files.safe_open import UnsafePath, open_dir_beneath, open_in_dir, read_fd

DAMAGED_AFTER_SECONDS = 86_400


def _server_dates(start: datetime, end: datetime):
    # The writer uses datetime.now() for the path. Bound all possible server
    # dates, even after a server timezone change or across the date line.
    current = (start - timedelta(hours=12)).date()
    last = (end + timedelta(hours=14) - timedelta(microseconds=1)).date()
    while current <= last:
        yield current.isoformat()
        current += timedelta(days=1)


def _stamp(item, folder, name, zone):
    """Use the persisted instant first. Legacy wall times use the writer's clock."""
    if isinstance(item, dict):
        if item.get("timestamp"):
            return datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
        if item.get("time"):
            return datetime.fromisoformat(f"{item.get('date') or folder}T{item['time']}")
    if isinstance(item, str):
        header = re.match(r"Title:[^\n]*\nDate: +([0-9-]+ [0-9:]+)", item)
        if header:
            return datetime.fromisoformat(header[1])
    if re.match(r"^\d\d-\d\d-\d\d_", name):
        return datetime.fromisoformat(folder + "T" + name[:8].replace("-", ":"))
    # Undated legacy notes have no clock to convert. Keep their recorded date.
    return datetime.combine(date.fromisoformat(folder), time(12), zone)


def _render(item, local):
    if isinstance(item, str):
        return item
    if not isinstance(item, dict):
        return json.dumps(item, ensure_ascii=False)
    lines = []
    stamp = local.isoformat()
    for key, label in (("user", "Person"), ("assistant", "Agent")):
        value = item.get(key)
        if isinstance(value, str) and value.strip() and value != "__session_start__":
            lines.append(f"[{stamp}] {label}: {value}")
    if item.get("tools"):
        lines.append(f"[{stamp}] Tools: " + json.dumps(item["tools"], ensure_ascii=False))
    if not lines and not item.keys() & {"user", "assistant", "tools"}:
        return json.dumps(item, ensure_ascii=False)
    return "\n".join(lines)


def _read(dfd, name):
    fd = open_in_dir(dfd, name)
    try:
        raw = read_fd(fd).decode("utf-8", errors="replace")
    finally:
        os.close(fd)
    if not raw.strip():
        return []
    payload = json.loads(raw) if name.lower().endswith(".json") else raw
    return payload if isinstance(payload, list) else [payload]


def read_transcripts(runtime_dir: Path, day: str, tz_name: str):
    """Return (sources, omissions, error). On a read error retry the whole day."""
    zone = ZoneInfo(tz_name)
    local_day = date.fromisoformat(day)
    start = datetime.combine(local_day, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(local_day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    rows, omitted = [], []
    for folder in _server_dates(start, end):
        rel = f"transcripts/{folder}"
        try:
            try:
                dfd = open_dir_beneath(runtime_dir, rel)
            except FileNotFoundError:
                continue
            try:
                for name in sorted(os.listdir(dfd)):
                    source = f"{folder}/{name}"
                    rel = f"transcripts/{source}"
                    info = os.stat(name, dir_fd=dfd, follow_symlinks=False)
                    mode = info.st_mode
                    if stat.S_ISLNK(mode):
                        return [], [], f"refused: {rel} is a link"
                    if not stat.S_ISREG(mode):
                        if folder == day:
                            omitted.append((source, "not a plain file"))
                        continue
                    try:
                        items = _read(dfd, name)
                    except ValueError:
                        # Perhaps still being written: then the day is tried again. Untouched
                        # for a day it stays damaged, and must not hold up the days after it.
                        if clock.time() - info.st_mtime < DAMAGED_AFTER_SECONDS:
                            raise
                        omitted.append((source, "damaged"))
                        continue
                    for item in items:
                        instant = _stamp(item, folder, name, zone).astimezone(timezone.utc)
                        if start <= instant < end:
                            text = _render(item, instant.astimezone(zone))
                            if text.strip():
                                rows.append((instant, source, text))
            finally:
                os.close(dfd)
        except UnsafePath as exc:
            return [], [], f"refused: link or unsafe path at {rel}: {exc}"
        except (OSError, ValueError, OverflowError, AttributeError) as exc:
            return [], [], f"could not read {rel}: {exc}"
    rows.sort(key=lambda row: row[0])
    return [(name, text) for _, name, text in rows], omitted, None
