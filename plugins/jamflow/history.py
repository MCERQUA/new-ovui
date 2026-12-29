"""What the board remembers about health changes, and the answers it gives from that.

The record is one append-only file with a small row per change:
  {"ts", "node", "was", "now", "why"}      a node changed its state
  {"ts", "kind": "boot", "by_node": {..}}  the server started, with the state of every node
  {"ts", "kind": "alive"}                  the server was still running at this moment

Time between the last sign of life and the next start is "unaccounted": it is never counted as good,
as bad or as recovered. Every answer says when the record begins, so a question about 30 days against
a record of two days cannot look like 28 quiet days.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

BAD_STATES = ("bad", "fail")
TOGETHER_S = 300          # two nodes that go bad within this time went bad together
TAIL_BYTES = 16 * 1024 * 1024
KEEP_INTERVALS = 50
KEEP_ROWS = 500


def parse_ts(text: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_rows(path: Path) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Every readable row, oldest first, and the time of the first one we can see."""
    if not path.is_file():
        return [], None
    with open(path, "rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - TAIL_BYTES))
        if size > TAIL_BYTES:
            fh.readline()
        raw = fh.read().decode("utf-8", "replace")
    rows = []
    for line in raw.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and parse_ts(r.get("ts")) is not None:
            rows.append(r)
    rows.sort(key=lambda r: parse_ts(r["ts"]))
    return rows, (rows[0]["ts"] if rows else None)


def _new_node() -> dict[str, Any]:
    return {"state_s": Counter(), "unaccounted_s": 0.0, "transitions": 0, "into_bad": 0, "recovered": 0,
            "bad_since": None, "last": None, "last_ts": None, "bad_intervals": []}


def _per_node(rows: list[dict[str, Any]], since: datetime, now: datetime) -> dict[str, dict[str, Any]]:
    """Seconds in each state from `since` to `now`, and the bad stretches, for every node.

    Rows before `since` only tell in which state a node came into the window.
    """
    per: dict[str, dict[str, Any]] = {}
    open_at: dict[str, tuple[str, datetime]] = {}
    bad_from: dict[str, datetime] = {}      # start of the bad stretch a node is in; bad to fail stays the same one
    alive: Optional[datetime] = None

    def add(node: str, state: str, a: datetime, b: datetime) -> None:
        secs = (b - max(a, since)).total_seconds()
        if secs > 0:
            per.setdefault(node, _new_node())["state_s"][state] += secs

    for r in rows:
        ts = parse_ts(r["ts"])
        if ts is None or ts > now:
            continue
        kind = r.get("kind")
        if kind == "alive":
            alive = ts
            continue
        if kind == "boot":
            for node, (state, a) in open_at.items():
                seen_until = max(a, alive) if alive else a
                add(node, state, a, seen_until)
                gap = (ts - max(seen_until, since)).total_seconds()
                if gap > 0:
                    per.setdefault(node, _new_node())["unaccounted_s"] += gap
                if state in BAD_STATES and ts >= since:
                    per.setdefault(node, _new_node())["bad_intervals"].append([_iso(bad_from[node]), None, None])
            alive = ts
            open_at = {n: (s, ts) for n, s in (r.get("by_node") or {}).items() if isinstance(s, str)}
            bad_from = {n: ts for n, (s, _a) in open_at.items() if s in BAD_STATES}
            continue
        node, state = r.get("node"), r.get("now")
        if not node or not isinstance(state, str):
            continue
        if node in open_at:
            before, a = open_at[node]
            add(node, before, a, ts)
            if before in BAD_STATES and state not in BAD_STATES and ts >= since:
                p = per.setdefault(node, _new_node())
                p["recovered"] += 1
                began = bad_from[node]
                p["bad_intervals"].append([_iso(began), _iso(ts), round((ts - began).total_seconds())])
        if ts >= since:
            p = per.setdefault(node, _new_node())
            p["transitions"] += 1
            p["last"], p["last_ts"] = state, r["ts"]
            if state in BAD_STATES and r.get("was") not in BAD_STATES:
                p["into_bad"] += 1
        open_at[node] = (state, ts)
        if state in BAD_STATES:
            bad_from.setdefault(node, ts)
        else:
            bad_from.pop(node, None)
    for node, (state, a) in open_at.items():
        add(node, state, a, now)
        if state in BAD_STATES:
            p = per.setdefault(node, _new_node())
            began = bad_from[node]
            p["bad_since"] = _iso(began)
            p["bad_intervals"].append([_iso(began), None, round((now - began).total_seconds())])
    return per


def node_history(path: Path, node: str, days: int = 30, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    rows, begins = read_rows(path)
    p = _per_node(rows, since, now).get(node)
    inside = [r for r in rows if parse_ts(r["ts"]) >= since]
    stats = None
    if p is not None and p["transitions"]:
        stats = {
            "transitions": p["transitions"], "into_bad": p["into_bad"], "recovered": p["recovered"],
            "time_in_state_s": {k: round(v) for k, v in p["state_s"].items()},
            "unaccounted_s": round(p["unaccounted_s"]), "bad_since": p["bad_since"],
            "last": p["last"], "last_ts": p["last_ts"], "bad_intervals": p["bad_intervals"][-KEEP_INTERVALS:],
        }
    return {
        "node": node, "days": days, "history_begins": begins,
        "covers_window": bool(begins and parse_ts(begins) <= since),
        "boots": sum(1 for r in inside if r.get("kind") == "boot"),
        "stats": stats,
        "rows": [{"ts": r["ts"], "from": r.get("was"), "to": r.get("now"), "why": r.get("why", "")}
                 for r in inside if r.get("node") == node][-KEEP_ROWS:],
    }


def summary(path: Path, days: int = 7, top: int = 15, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    rows, begins = read_rows(path)
    per = _per_node(rows, since, now)
    inside = [r for r in rows if parse_ts(r["ts"]) >= since]
    changes = [r for r in inside if r.get("node")]

    def bad_s(p: dict[str, Any]) -> int:
        return round(sum(v for k, v in p["state_s"].items() if k in BAD_STATES))

    falls = [(parse_ts(r["ts"]), str(r["node"])) for r in changes
             if r.get("now") in BAD_STATES and r.get("was") not in BAD_STATES]
    pairs: Counter = Counter()
    for i, (t1, a) in enumerate(falls):
        for t2, b in falls[i + 1:]:
            if (t2 - t1).total_seconds() > TOGETHER_S:
                break
            if a != b:
                pairs[tuple(sorted((a, b)))] += 1
    moved = {n: p for n, p in per.items() if p["transitions"]}

    def ranked(key: str, name: str) -> list[dict[str, Any]]:
        return [{"node": n, name: p[key]} for n, p in sorted(moved.items(), key=lambda x: -x[1][key]) if p[key]][:top]

    return {
        "days": days, "generated_at": _iso(now), "history_begins": begins,
        "covers_window": bool(begins and parse_ts(begins) <= since),
        "rows": len(changes), "nodes_with_transitions": len(moved),
        "boots": [r["ts"] for r in inside if r.get("kind") == "boot"],
        "flappers": ranked("transitions", "transitions"),
        "into_bad": ranked("into_bad", "count"),
        "time_in_bad": [{"node": n, "seconds": bad_s(p)}
                        for n, p in sorted(per.items(), key=lambda x: -bad_s(x[1])) if bad_s(p)][:top],
        "still_bad": [{"node": n, "since": p["bad_since"]} for n, p in per.items() if p["bad_since"]],
        "never_recovered": [{"node": n, "since": p["bad_since"]} for n, p in per.items()
                            if p["bad_since"] and not p["recovered"]],
        "went_bad_together": [{"pair": list(k), "count": v} for k, v in pairs.most_common(top) if v >= 2],
        "note": ("No transitions recorded on this install yet." if not changes else
                 "Counts cover the recorded span only; time while the server was off is not counted as good or bad."),
    }
