"""Safe Flow Builder catalog, persistence (via app.files.safe_open), and
non-shell DAG execution for this OpenVoiceUI installation.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import re
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.files.safe_open import (
    UnsafePath,
    append_beneath,
    open_beneath,
    read_beneath,
    rel_under,
    rename_beneath,
)

logger = logging.getLogger(__name__)

WF_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_WORKFLOW_BYTES = 256_000
MAX_WORKFLOW_NODES = 100
MAX_WORKFLOW_EDGES = 250
MIN_SCHEDULE_MINUTES = 5
MAX_SCHEDULE_MINUTES = 10080

_LEGACY_CADENCE_MINUTES: dict[str, Optional[int]] = {
    "hourly": 60,
    "daily": 1440,
    "weekly": 10080,
    "manual": None,
}

_CORE_NODE_ICONS: dict[str, str] = {
    "core:voice-in": "mic",
    "core:app": "app",
    "core:voice-out": "speaker",
    "core:agent": "agent",
    "core:pages": "pages",
    "core:plugins": "plugins",
    "core:memory": "memory",
}


def _utc_now(ts: Optional[float] = None) -> str:
    if ts is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_to_ts(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None


def _coerce_now(now: Any) -> float:
    if now is None:
        return time.time()
    if isinstance(now, datetime):
        return now.timestamp()
    return float(now)


def _parse_bool(val: Any, default: bool = True) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in ("false", "0", "no", "off", ""):
        return False
    if s in ("true", "1", "yes", "on"):
        return True
    return default


def _parse_int(val: Any) -> Optional[int]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val)
    s = str(val).strip()
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def _schedule_state_rel(wf_id: str) -> str:
    return f"jamflow/workflows/.schedule-{wf_id}.json"


def _read_schedule_state(board: Any, wf_id: str) -> dict[str, Any]:
    try:
        raw = read_beneath(board.runtime_dir, _schedule_state_rel(wf_id), MAX_WORKFLOW_BYTES)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, UnsafePath, ValueError, OSError):
        return {}


def _write_schedule_state(board: Any, wf_id: str, state: dict[str, Any]) -> None:
    rel = _schedule_state_rel(wf_id)
    tmp_rel = f"jamflow/workflows/.schedule-{wf_id}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    encoded = (json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    if len(encoded) > MAX_WORKFLOW_BYTES:
        raise ValueError("schedule state exceeds maximum allowed size")
    fd = open_beneath(board.runtime_dir, tmp_rel, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600, create_dirs=True)
    with os.fdopen(fd, "wb") as f:
        f.write(encoded)
        f.flush()
        os.fsync(f.fileno())
    rename_beneath(board.runtime_dir, tmp_rel, rel)


def _extract_schedule_config(wf: dict[str, Any]) -> Optional[dict[str, Any]]:
    nodes = wf.get("nodes") if isinstance(wf, dict) else None
    if not isinstance(nodes, list):
        return None
    sched_node = next((n for n in nodes if isinstance(n, dict) and n.get("type") == "trigger:schedule"), None)
    if sched_node is None:
        return None
    params = sched_node.get("params") if isinstance(sched_node.get("params"), dict) else {}
    enabled = _parse_bool(params.get("enabled"), default=True)
    if "every_minutes" in params and params.get("every_minutes") not in (None, ""):
        every_minutes = _parse_int(params.get("every_minutes"))
    elif "every" in params:
        cadence = str(params.get("every") or "").strip().lower()
        every_minutes = _LEGACY_CADENCE_MINUTES.get(cadence)
        if cadence == "manual":
            enabled = False
    else:
        every_minutes = 60

    valid = every_minutes is not None and MIN_SCHEDULE_MINUTES <= every_minutes <= MAX_SCHEDULE_MINUTES
    every_s = (every_minutes * 60) if (every_minutes is not None and every_minutes > 0) else 0
    return {
        "node_id": str(sched_node.get("id") or ""),
        "enabled": bool(enabled),
        "every_minutes": every_minutes,
        "every_s": int(every_s),
        "valid": bool(valid),
        "note": str(params.get("note") or ""),
    }


def _build_schedule_info(board: Any, wf: dict[str, Any], wf_id: str) -> Optional[dict[str, Any]]:
    cfg = _extract_schedule_config(wf)
    if cfg is None:
        return None
    state = _read_schedule_state(board, wf_id)
    last_run_ts = state.get("last_run_ts") if isinstance(state.get("last_run_ts"), str) and state.get("last_run_ts") else None
    last_status = state.get("last_status") if isinstance(state.get("last_status"), str) and state.get("last_status") else None
    last_epoch = _iso_to_ts(last_run_ts)
    if cfg["enabled"] and cfg["valid"] and last_epoch is not None:
        next_run_ts: Optional[str] = _utc_now(last_epoch + cfg["every_s"])
    elif cfg["enabled"] and cfg["valid"] and isinstance(state.get("next_run_ts"), str) and state.get("next_run_ts"):
        next_run_ts = state.get("next_run_ts")
    else:
        next_run_ts = None
    return {
        "enabled": cfg["enabled"],
        "every_s": cfg["every_s"],
        "last_run_ts": last_run_ts,
        "last_status": last_status,
        "next_run_ts": next_run_ts,
    }


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (s[:36] or "workflow").strip("-") or "workflow"


def _validate_wf_id(wf_id: str) -> str:
    clean = str(wf_id or "").strip().lower()
    if not WF_ID_RE.fullmatch(clean):
        raise ValueError("workflow id must match [a-z0-9][a-z0-9_-]{0,63}")
    return clean


def _workflow_rel(wf_id: str) -> str:
    return f"jamflow/workflows/{wf_id}.json"


def count_jsonl_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.is_file():
        return rows
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
            except ValueError:
                continue
    except OSError:
        pass
    return rows


def build_catalog(board: Any) -> dict[str, Any]:
    types: list[dict[str, Any]] = [
        {
            "id": "trigger:manual",
            "name": "Manual Trigger",
            "desc": "Starts this workflow when you click Run.",
            "category": "Triggers",
            "icon": "play",
            "inputs": [],
            "outputs": [{"name": "out"}],
            "params": [{"name": "label", "label": "Label", "type": "text", "default": "Manual run"}],
        },
        {
            "id": "trigger:schedule",
            "name": "Schedule",
            "desc": "Runs this workflow automatically on a repeating schedule.",
            "category": "Triggers",
            "icon": "clock",
            "inputs": [],
            "outputs": [{"name": "out"}],
            "params": [
                {"name": "every_minutes", "label": "Every (minutes)", "type": "number", "default": 60, "min": MIN_SCHEDULE_MINUTES, "max": MAX_SCHEDULE_MINUTES},
                {"name": "enabled", "label": "Enabled", "type": "boolean", "default": True},
                {"name": "note", "label": "Note (optional)", "type": "text", "default": ""},
            ],
        },
        {
            "id": "check:health",
            "name": "Check Install Health",
            "desc": "Reads live standing of all nodes on this install.",
            "category": "Checks",
            "icon": "activity",
            "inputs": [{"name": "in"}],
            "outputs": [{"name": "out"}],
            "params": [],
        },
        {
            "id": "check:resources",
            "name": "Check Machine Resources",
            "desc": "Reads live CPU load, RAM, and disk usage of this machine.",
            "category": "Checks",
            "icon": "cpu",
            "inputs": [{"name": "in"}],
            "outputs": [{"name": "out"}],
            "params": [],
        },
        {
            "id": "check:alerts",
            "name": "Check Active Alerts",
            "desc": "Checks whether any node or helper is currently bad, failed, or late.",
            "category": "Checks",
            "icon": "alert",
            "inputs": [{"name": "in"}],
            "outputs": [{"name": "out"}],
            "params": [],
        },
        {
            "id": "note:unmapped",
            "name": "Unmapped block",
            "desc": "This placeholder has no action. Choose a replacement to make it functional.",
            "category": "Notes",
            "icon": "block",
            "inputs": [{"name": "in"}],
            "outputs": [{"name": "out"}],
            "params": [],
        },
        {
            "id": "action:summary",
            "name": "Build Status Summary",
            "desc": "Combines outputs from upstream workflow blocks into a plain summary.",
            "category": "Notify & Log",
            "icon": "summary",
            "inputs": [{"name": "in"}],
            "outputs": [{"name": "out"}],
            "params": [{"name": "title", "label": "Summary Title", "type": "text", "default": "Workflow Summary"}],
        },
        {
            "id": "action:log",
            "name": "Write Run Note",
            "desc": "Records a note in the workflow run log.",
            "category": "Notify & Log",
            "icon": "log",
            "inputs": [{"name": "in"}],
            "outputs": [],
            "params": [{"name": "message", "label": "Note", "type": "text", "default": "Checked install"}],
        },
    ]

    for h in board._all_helpers():
        hid = h["id"]
        implemented = hid in board._helper_runners
        types.append({
            "id": f"helper:{hid}",
            "name": h["name"],
            "desc": h["what"] + ("" if implemented else " (Not built yet on this install.)"),
            "category": "Helpers",
            "icon": "helper",
            "implemented": implemented,
            "inputs": [{"name": "in"}],
            "outputs": [{"name": "out"}],
            "params": [],
        })

    for n in board.build_graph()["nodes"]:
        if n["zone"] != "core":
            continue
        types.append({
            "id": n["id"],
            "name": f"Inspect {n['label']}",
            "desc": n.get("desc") or f"Checks live state of {n['label']}.",
            "category": "Core Nodes",
            "icon": _CORE_NODE_ICONS.get(n["id"], "block"),
            "inputs": [{"name": "in"}],
            "outputs": [{"name": "out"}],
            "params": [],
        })

    categories = list(dict.fromkeys(t["category"] for t in types))
    return {"types": types, "categories": categories, "count": len(types)}


def _sanitize_workflow(payload: dict[str, Any], wf_id: str, catalog_ids: set[str]) -> tuple[dict[str, Any], list[str]]:
    if not isinstance(payload, dict):
        raise ValueError("workflow JSON object required")
    name = str(payload.get("name") or wf_id).strip()[:120] or wf_id
    raw_nodes = payload.get("nodes") if isinstance(payload.get("nodes"), list) else []
    raw_edges = payload.get("edges") if isinstance(payload.get("edges"), list) else []
    if len(raw_nodes) > MAX_WORKFLOW_NODES:
        raise ValueError(f"too many nodes (max {MAX_WORKFLOW_NODES})")
    if len(raw_edges) > MAX_WORKFLOW_EDGES:
        raise ValueError(f"too many edges (max {MAX_WORKFLOW_EDGES})")

    nodes: list[dict[str, Any]] = []
    seen_nodes: set[str] = set()
    warnings: list[str] = []
    for idx, rn in enumerate(raw_nodes):
        if not isinstance(rn, dict):
            continue
        nid = str(rn.get("id") or f"n{idx + 1}").strip()[:64]
        if not nid or nid in seen_nodes:
            nid = f"n{idx + 1}_{len(seen_nodes) + 1}"
        seen_nodes.add(nid)
        ntype = str(rn.get("type") or "").strip()[:80]
        if not ntype:
            continue
        if ntype not in catalog_ids:
            warnings.append(f"node {nid} uses unknown block type {ntype}")
        try:
            x = round(float(rn.get("x", 80 + idx * 230)), 1)
            y = round(float(rn.get("y", 120)), 1)
        except (TypeError, ValueError):
            x, y = 80.0 + idx * 230.0, 120.0
        raw_params = rn.get("params") if isinstance(rn.get("params"), dict) else {}
        clean_params = {str(k)[:64]: (v if isinstance(v, (str, int, float, bool)) else str(v)) for k, v in raw_params.items()}
        if ntype == "trigger:schedule":
            clean_params["enabled"] = _parse_bool(clean_params.get("enabled"), default=True)
            if "every_minutes" in clean_params and clean_params["every_minutes"] not in (None, ""):
                parsed_min = _parse_int(clean_params["every_minutes"])
                if parsed_min is not None:
                    clean_params["every_minutes"] = parsed_min
                    if parsed_min < MIN_SCHEDULE_MINUTES or parsed_min > MAX_SCHEDULE_MINUTES:
                        warnings.append(
                            f"node {nid} every_minutes={parsed_min} outside [{MIN_SCHEDULE_MINUTES}, {MAX_SCHEDULE_MINUTES}]"
                        )
            elif "every" in clean_params:
                cadence = str(clean_params.get("every") or "").strip().lower()
                mapped = _LEGACY_CADENCE_MINUTES.get(cadence)
                if mapped is not None:
                    clean_params["every_minutes"] = mapped
                elif cadence == "manual":
                    clean_params["enabled"] = False
            else:
                clean_params["every_minutes"] = 60
            clean_params["note"] = str(clean_params.get("note") or "")[:200]
        nodes.append({
            "id": nid,
            "type": ntype,
            "label": str(rn.get("label") or ntype)[:100],
            "x": x,
            "y": y,
            "params": clean_params,
        })

    edges: list[dict[str, Any]] = []
    for idx, re_item in enumerate(raw_edges):
        if not isinstance(re_item, dict):
            continue
        fr = re_item.get("from")
        to = re_item.get("to")
        if isinstance(fr, list) and len(fr) >= 1:
            fn, fp = str(fr[0]), str(fr[1] if len(fr) > 1 else "out")
        elif isinstance(fr, str):
            fn, fp = fr, "out"
        else:
            continue
        if isinstance(to, list) and len(to) >= 1:
            tn, tp = str(to[0]), str(to[1] if len(to) > 1 else "in")
        elif isinstance(to, str):
            tn, tp = to, "in"
        else:
            continue
        if fn not in seen_nodes or tn not in seen_nodes or fn == tn:
            continue
        edges.append({
            "id": str(re_item.get("id") or f"e{idx + 1}")[:64],
            "from": [fn, fp],
            "to": [tn, tp],
        })

    wf = {
        "id": wf_id,
        "name": name,
        "nodes": nodes,
        "edges": edges,
        "updated_at": _utc_now(),
    }
    return wf, warnings


def _write_workflow_safe(board: Any, wf_id: str, wf: dict[str, Any]) -> None:
    rel = _workflow_rel(wf_id)
    tmp_rel = f"jamflow/workflows/.{wf_id}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    encoded = (json.dumps(wf, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    if len(encoded) > MAX_WORKFLOW_BYTES:
        raise ValueError("workflow exceeds maximum allowed size")
    fd = open_beneath(board.runtime_dir, tmp_rel, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600, create_dirs=True)
    with os.fdopen(fd, "wb") as f:
        f.write(encoded)
        f.flush()
        os.fsync(f.fileno())
    rename_beneath(board.runtime_dir, tmp_rel, rel)


def _recent_workflow_runs(board: Any, wf_id: Optional[str] = None, limit: int = 20) -> list[dict[str, Any]]:
    rows = count_jsonl_rows(board.state_dir / "workflow-runs.jsonl")
    if wf_id is not None:
        rows = [r for r in rows if r.get("workflow_id") == wf_id]
    return list(reversed(rows[-limit:]))


def list_workflows(board: Any) -> list[dict[str, Any]]:
    wf_dir = board.state_dir / "workflows"
    if not wf_dir.is_dir():
        return []
    last_by_wf: dict[str, dict[str, Any]] = {}
    for r in count_jsonl_rows(board.state_dir / "workflow-runs.jsonl"):
        wid = r.get("workflow_id")
        if isinstance(wid, str):
            last_by_wf[wid] = {
                "run_id": r.get("run_id"),
                "status": r.get("status"),
                "finished_at": r.get("finished_at"),
            }
    items: list[dict[str, Any]] = []
    for p in sorted(wf_dir.iterdir()):
        if not p.is_file() or p.suffix != ".json" or p.name.startswith(".") or p.is_symlink():
            continue
        wf_id = p.stem
        if not WF_ID_RE.fullmatch(wf_id):
            continue
        try:
            raw = read_beneath(board.runtime_dir, _workflow_rel(wf_id), MAX_WORKFLOW_BYTES)
            wf = json.loads(raw.decode("utf-8"))
        except (OSError, UnsafePath, ValueError):
            continue
        if not isinstance(wf, dict):
            continue
        entry: dict[str, Any] = {
            "id": wf_id,
            "name": str(wf.get("name") or wf_id),
            "node_count": len(wf.get("nodes") or []),
            "edge_count": len(wf.get("edges") or []),
            "updated_at": wf.get("updated_at"),
            "last_run": last_by_wf.get(wf_id),
        }
        sched = _build_schedule_info(board, wf, wf_id)
        if sched is not None:
            entry["schedule"] = sched
        items.append(entry)
    return items


def get_workflow(board: Any, wf_id: str) -> Optional[dict[str, Any]]:
    clean = _validate_wf_id(wf_id)
    try:
        raw = read_beneath(board.runtime_dir, _workflow_rel(clean), MAX_WORKFLOW_BYTES)
    except (FileNotFoundError, UnsafePath):
        return None
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            return None
        raise
    wf = json.loads(raw.decode("utf-8"))
    if not isinstance(wf, dict):
        return None
    out: dict[str, Any] = {"workflow": wf, "runs": _recent_workflow_runs(board, wf_id=clean, limit=10)}
    sched = _build_schedule_info(board, wf, clean)
    if sched is not None:
        out["schedule"] = sched
    return out


def get_workflow_schedule(board: Any, wf_id: str) -> Optional[dict[str, Any]]:
    loaded = get_workflow(board, wf_id)
    if loaded is None:
        return None
    return loaded.get("schedule")


def create_workflow(board: Any, payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    requested_id = str(payload.get("id") or "").strip().lower()
    if requested_id:
        wf_id = _validate_wf_id(requested_id)
    else:
        base = _slugify(str(payload.get("name") or "workflow"))
        wf_id = f"wf-{base}-{uuid.uuid4().hex[:6]}"
    cat_ids = {t["id"] for t in build_catalog(board)["types"]}
    wf, warnings = _sanitize_workflow(payload, wf_id, cat_ids)
    with board._lock:
        _write_workflow_safe(board, wf_id, wf)
    return wf, warnings


def update_workflow(board: Any, wf_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    clean = _validate_wf_id(wf_id)
    cat_ids = {t["id"] for t in build_catalog(board)["types"]}
    wf, warnings = _sanitize_workflow(payload, clean, cat_ids)
    with board._lock:
        _write_workflow_safe(board, clean, wf)
    return wf, warnings


def _topo_sort(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {n["id"]: n for n in nodes}
    indeg = {n["id"]: 0 for n in nodes}
    adj: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    for e in edges:
        fr, to = e["from"][0], e["to"][0]
        if fr in by_id and to in by_id and fr != to:
            adj[fr].append(to)
            indeg[to] += 1
    q = deque([nid for nid, deg in indeg.items() if deg == 0])
    order: list[dict[str, Any]] = []
    while q:
        cur = q.popleft()
        order.append(by_id[cur])
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    if len(order) != len(nodes):
        raise ValueError("workflow contains a cycle")
    return order


def run_workflow(
    board: Any,
    wf_id: str,
    *,
    collect_machine_fn: Any,
    build_alerts_fn: Any,
    now: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    loaded = get_workflow(board, wf_id)
    if loaded is None:
        return None
    wf = loaded["workflow"]
    ordered = _topo_sort(wf.get("nodes") or [], wf.get("edges") or [])
    run_ts = _coerce_now(now)
    run_dt = datetime.fromtimestamp(run_ts, tz=timezone.utc)
    run_id = f"run-{run_dt.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    started_at = _utc_now(run_ts)
    steps: list[dict[str, Any]] = []
    overall = "ok"

    for node in ordered:
        nid = node["id"]
        ntype = node["type"]
        params = node.get("params") or {}
        t0 = time.monotonic()
        st = "ok"
        out: Any = {}

        if ntype == "trigger:manual":
            out = {"triggered": True, "label": str(params.get("label") or "Manual run")}
        elif ntype == "trigger:schedule":
            cfg = _extract_schedule_config({"nodes": [node]})
            out = {
                "triggered": True,
                "enabled": bool(cfg["enabled"]) if cfg else False,
                "every_minutes": cfg["every_minutes"] if cfg else None,
                "every_s": cfg["every_s"] if cfg else None,
                "note": str(params.get("note") or ""),
            }
        elif ntype == "check:health":
            s = board.status_only()["standing"]
            ok_n = sum(1 for v in s.values() if v.get("state") == "ok")
            bad_n = sum(1 for v in s.values() if v.get("state") in ("bad", "blocked"))
            st = "warn" if bad_n else "ok"
            out = {"total": len(s), "ok": ok_n, "bad": bad_n}
        elif ntype == "check:resources":
            m = collect_machine_fn(board.runtime_dir, board._started_at)
            st = "bad" if m["status"] == "bad" else ("warn" if m["status"] == "warn" else "ok")
            out = {"status": m["status"], "load1": m["load1"], "ram_pct": m["ram_pct"], "disks": m["disks"]}
        elif ntype == "check:alerts":
            al = build_alerts_fn(board)
            st = "warn" if al["count"] else "ok"
            out = {"count": al["count"], "alerts": [a["id"] for a in al["items"]]}
        elif ntype.startswith("core:"):
            s = board.status_only()["standing"].get(ntype)
            if s is None:
                st = "failed"
                out = {"error": f"unknown core node {ntype}"}
            else:
                st = "failed" if s.get("state") == "bad" else ("warn" if s.get("state") == "warn" else "ok")
                out = {"state": s.get("state"), "why": s.get("why")}
        elif ntype.startswith("helper:"):
            hid = ntype.split(":", 1)[1]
            try:
                res = board.run_helper(hid)
                st = "ok" if res.get("ok") else "failed"
                out = res.get("record") or {}
            except KeyError:
                st = "failed"
                out = {"error": f"unknown helper {hid}"}
        elif ntype == "note:unmapped":
            st = "warn"
            out = {"note": "Unmapped block. No action taken."}
        elif ntype == "action:summary":
            title = str(params.get("title") or "Workflow Summary")
            ok_steps = sum(1 for x in steps if x["status"] == "ok")
            fail_steps = sum(1 for x in steps if x["status"] == "failed")
            out = {"title": title, "prior_steps": len(steps), "ok": ok_steps, "failed": fail_steps}
        elif ntype == "action:log":
            out = {"note": str(params.get("message") or "Checked install")}
        else:
            st = "failed"
            out = {"error": f"unregistered block type: {ntype}"}

        if st == "failed":
            overall = "failed"
        elif st == "warn" and overall == "ok":
            overall = "warn"

        steps.append({
            "node_id": nid,
            "type": ntype,
            "label": node.get("label") or ntype,
            "status": st,
            "duration_ms": int(round((time.monotonic() - t0) * 1000)),
            "output": out,
        })

    finished_ts = run_ts if now is not None else time.time()
    finished_at = _utc_now(finished_ts)
    record = {
        "run_id": run_id,
        "workflow_id": wf["id"],
        "workflow_name": wf["name"],
        "started_at": started_at,
        "finished_at": finished_at,
        "status": overall,
        "steps": steps,
    }
    line = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    sched_cfg = _extract_schedule_config(wf)
    with board._lock:
        append_beneath(
            board.runtime_dir,
            rel_under(board.runtime_dir, board.state_dir / "workflow-runs.jsonl"),
            line,
            create_dirs=True,
        )
        if sched_cfg is not None:
            next_iso = _utc_now(finished_ts + sched_cfg["every_s"]) if (sched_cfg["enabled"] and sched_cfg["valid"]) else None
            _write_schedule_state(
                board,
                wf["id"],
                {
                    "workflow_id": wf["id"],
                    "enabled": sched_cfg["enabled"],
                    "every_s": sched_cfg["every_s"],
                    "last_run_ts": finished_at,
                    "last_status": overall,
                    "last_run_id": run_id,
                    "next_run_ts": next_iso,
                },
            )
    board._emit_event("fire", {
        "ts": time.time(),
        "node": "core:app",
        "hops": ["core:app"],
        "kind": "workflow",
        "label": f"Workflow {wf['name']} ({overall})",
        "detail": {"run_id": run_id, "workflow_id": wf["id"], "status": overall, "steps": len(steps)},
    })
    return record


def run_due_scheduled_workflows(
    board: Any,
    now: Optional[float] = None,
    *,
    collect_machine_fn: Any = None,
    build_alerts_fn: Any = None,
) -> list[str]:
    """Scan saved workflows for enabled trigger:schedule blocks and run any that are due."""
    wf_dir = board.state_dir / "workflows"
    if not wf_dir.is_dir():
        return []
    now_ts = _coerce_now(now)
    now_iso = _utc_now(now_ts)
    ran: list[str] = []

    for p in sorted(wf_dir.iterdir()):
        if not p.is_file() or p.suffix != ".json" or p.name.startswith(".") or p.is_symlink():
            continue
        wf_id = p.stem
        if not WF_ID_RE.fullmatch(wf_id):
            continue
        try:
            raw = read_beneath(board.runtime_dir, _workflow_rel(wf_id), MAX_WORKFLOW_BYTES)
            wf = json.loads(raw.decode("utf-8"))
        except (OSError, UnsafePath, ValueError):
            continue
        if not isinstance(wf, dict):
            continue

        cfg = _extract_schedule_config(wf)
        if cfg is None or not cfg["enabled"] or not cfg["valid"]:
            continue

        every_s = cfg["every_s"]
        state = _read_schedule_state(board, wf_id)
        last_epoch = _iso_to_ts(state.get("last_run_ts"))
        if last_epoch is not None and (now_ts - last_epoch) < every_s:
            continue

        try:
            if collect_machine_fn is not None and build_alerts_fn is not None:
                rec = run_workflow(
                    board,
                    wf_id,
                    collect_machine_fn=collect_machine_fn,
                    build_alerts_fn=build_alerts_fn,
                    now=now_ts,
                )
            else:
                rec = board.run_workflow(wf_id, now=now_ts)
        except Exception:
            logger.exception("Scheduled workflow %s failed to execute", wf_id)
            with board._lock:
                _write_schedule_state(
                    board,
                    wf_id,
                    {
                        "workflow_id": wf_id,
                        "enabled": True,
                        "every_s": every_s,
                        "last_run_ts": now_iso,
                        "last_status": "failed",
                        "last_run_id": None,
                        "next_run_ts": _utc_now(now_ts + every_s),
                    },
                )
            ran.append(wf_id)
            continue

        if rec is not None:
            with board._lock:
                _write_schedule_state(
                    board,
                    wf_id,
                    {
                        "workflow_id": wf_id,
                        "enabled": True,
                        "every_s": every_s,
                        "last_run_ts": rec.get("finished_at") or now_iso,
                        "last_status": rec.get("status") or "ok",
                        "last_run_id": rec.get("run_id"),
                        "next_run_ts": _utc_now(now_ts + every_s),
                    },
                )
            ran.append(wf_id)

    return ran
