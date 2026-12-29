"""Local-install JamFlow tab views (Overview, Agents, Machines, Local AI,
Alerts, Numbers) and thin delegation to sibling builder_engine.py.

Every value returned here comes strictly from THIS OpenVoiceUI installation.
"""
from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app import token_history

_BE_SPEC = importlib.util.spec_from_file_location(
    "plugin_jamflow_builder_engine",
    str(Path(__file__).resolve().parent / "builder_engine.py"),
)
_BE = importlib.util.module_from_spec(_BE_SPEC)
_BE_SPEC.loader.exec_module(_BE)

build_catalog = _BE.build_catalog
list_workflows = _BE.list_workflows
get_workflow = _BE.get_workflow
get_workflow_schedule = _BE.get_workflow_schedule
create_workflow = _BE.create_workflow
update_workflow = _BE.update_workflow


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Host / container resource collector (stdlib only, safe fallbacks) ────────

def _read_proc_loadavg() -> tuple[Optional[float], Optional[float], Optional[float]]:
    try:
        raw = Path("/proc/loadavg").read_text(encoding="utf-8").strip().split()
        if len(raw) >= 3:
            return round(float(raw[0]), 2), round(float(raw[1]), 2), round(float(raw[2]), 2)
    except (OSError, ValueError):
        pass
    try:
        l1, l5, l15 = os.getloadavg()
        return round(l1, 2), round(l5, 2), round(l15, 2)
    except (OSError, AttributeError):
        return None, None, None


def _read_proc_meminfo() -> dict[str, Optional[float]]:
    out: dict[str, Optional[float]] = {
        "ram_total_mb": None,
        "ram_used_mb": None,
        "ram_pct": None,
        "swap_total_mb": None,
        "swap_used_mb": None,
        "swap_pct": None,
    }
    try:
        vals: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].endswith(":"):
                try:
                    vals[parts[0][:-1]] = int(parts[1])
                except ValueError:
                    continue
        mt = vals.get("MemTotal")
        ma = vals.get("MemAvailable", vals.get("MemFree"))
        if mt and mt > 0 and ma is not None:
            used_kb = max(0, mt - ma)
            out["ram_total_mb"] = round(mt / 1024.0, 1)
            out["ram_used_mb"] = round(used_kb / 1024.0, 1)
            out["ram_pct"] = round((used_kb / mt) * 100.0, 1)
        st = vals.get("SwapTotal")
        sf = vals.get("SwapFree")
        if st is not None and st > 0 and sf is not None:
            sused = max(0, st - sf)
            out["swap_total_mb"] = round(st / 1024.0, 1)
            out["swap_used_mb"] = round(sused / 1024.0, 1)
            out["swap_pct"] = round((sused / st) * 100.0, 1)
        elif st == 0:
            out["swap_total_mb"] = 0.0
            out["swap_used_mb"] = 0.0
            out["swap_pct"] = 0.0
    except OSError:
        pass
    return out


def _read_proc_uptime() -> Optional[int]:
    try:
        raw = Path("/proc/uptime").read_text(encoding="utf-8").strip().split()
        if raw:
            return int(float(raw[0]))
    except (OSError, ValueError):
        pass
    return None


def _disk_entry(label: str, path: Path) -> Optional[dict[str, Any]]:
    try:
        target = path if path.exists() else path.parent
        usage = shutil.disk_usage(target)
        if usage.total <= 0:
            return None
        return {
            "mount": label,
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "used_gb": round(usage.used / (1024 ** 3), 2),
            "free_gb": round(usage.free / (1024 ** 3), 2),
            "pct": round((usage.used / usage.total) * 100.0, 1),
        }
    except OSError:
        return None


def collect_machine_snapshot(runtime_dir: Path, started_at: float) -> dict[str, Any]:
    cores = os.cpu_count() or 1
    l1, l5, l15 = _read_proc_loadavg()
    mem = _read_proc_meminfo()
    host_up = _read_proc_uptime()
    proc_up = int(max(0.0, time.time() - started_at))
    cpu_pct = round(min(100.0, (l1 / max(1, cores)) * 100.0), 1) if l1 is not None else None

    disks: list[dict[str, Any]] = []
    rt_disk = _disk_entry("runtime", runtime_dir)
    if rt_disk:
        disks.append(rt_disk)
    root_disk = _disk_entry("/", Path("/"))
    if root_disk:
        if not rt_disk or (
            root_disk["total_gb"] != rt_disk["total_gb"]
            or abs(root_disk["free_gb"] - rt_disk["free_gb"]) > 0.25
        ):
            disks.append(root_disk)

    status = "ok"
    reasons: list[str] = []
    if mem["ram_pct"] is not None and mem["ram_pct"] >= 92.0:
        status = "bad"
        reasons.append(f"RAM at {mem['ram_pct']}%")
    elif mem["ram_pct"] is not None and mem["ram_pct"] >= 82.0:
        status = "warn"
        reasons.append(f"RAM at {mem['ram_pct']}%")

    for d in disks:
        if d["pct"] >= 92.0:
            status = "bad"
            reasons.append(f"Disk {d['mount']} at {d['pct']}%")
        elif d["pct"] >= 85.0 and status == "ok":
            status = "warn"
            reasons.append(f"Disk {d['mount']} at {d['pct']}%")

    if l1 is not None and l1 > cores * 2.0 and status == "ok":
        status = "warn"
        reasons.append(f"Load {l1} on {cores} core(s)")

    return {
        "node": "local",
        "label": "This machine",
        "status": status,
        "status_reason": "; ".join(reasons) if reasons else "Within normal limits",
        "platform": platform.system() or "Linux",
        "arch": platform.machine() or "",
        "python": platform.python_version(),
        "cpu_cores": cores,
        "cpu_pct": cpu_pct,
        "load1": l1,
        "load5": l5,
        "load15": l15,
        "ram_total_mb": mem["ram_total_mb"],
        "ram_used_mb": mem["ram_used_mb"],
        "ram_pct": mem["ram_pct"],
        "swap_total_mb": mem["swap_total_mb"],
        "swap_used_mb": mem["swap_used_mb"],
        "swap_pct": mem["swap_pct"],
        "uptime_s": host_up if host_up is not None else proc_up,
        "process_uptime_s": proc_up,
        "disks": disks,
    }


# ── Tab API builders ─────────────────────────────────────────────────────────

def _merge_bridge_totals(row: dict[str, Any], bridge_totals: dict[str, Any]) -> None:
    """Add the bridge's own day totals to the core agent row, never turning unknown into zero."""
    fields = token_history.FIELDS
    history = row.get("history")
    if not isinstance(history, list):
        return
    for entry in history:
        if not isinstance(entry, dict):
            continue
        b = bridge_totals.get(entry.get("day"))
        if not isinstance(b, dict):
            continue
        added: list[int] = []
        for f in fields:
            v = b.get(f)
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                added = []
                break
            added.append(v)
        if not added or sum(added) <= 0:
            continue
        local_measured = isinstance(entry.get("total"), int) and not isinstance(entry.get("total"), bool)
        merged: dict[str, int] = {}
        for f, v in zip(fields, added):
            lv = entry.get(f) if local_measured else 0
            if isinstance(lv, bool) or not isinstance(lv, int) or lv < 0:
                lv = 0
            merged[f] = lv + v
        entry.update(merged)
        entry["total"] = sum(merged.values())
    measured = [e for e in history if isinstance(e, dict) and isinstance(e.get("total"), int)
                and not isinstance(e.get("total"), bool)]
    row["measured"] = bool(measured)
    last = history[-1] if history else None
    row["today"] = dict(last) if (isinstance(last, dict) and isinstance(last.get("total"), int)
                                  and not isinstance(last.get("total"), bool)) else None


def build_agents_view(board: Any, probe_http: Any) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    b_url = board._bridge_url()
    if b_url:
        t0 = time.monotonic()
        ok, code, data = probe_http(b_url, "/health", token=board._bridge_token(), timeout=1.5)
        ms = int(round((time.monotonic() - t0) * 1000))
        raw_state = str(data.get("state") or "") if ok else ""
        if ok and raw_state in ("ready", "busy"):
            state = "ok"
            detail = f"{raw_state} ({ms} ms)"
        elif ok and raw_state in ("starting", "waiting_for_person", "needs_login"):
            state = "warn"
            detail = f"{raw_state} ({ms} ms)"
        else:
            state = "bad"
            detail = f"unreachable (HTTP {code})" if code else "bridge unreachable"
        items.append({
            "id": "core:agent",
            "name": str(data.get("cli") or "Agent Bridge"),
            "kind": "agent-bridge",
            "state": state,
            "bridge_state": raw_state or ("down" if state == "bad" else "unknown"),
            "model": str(data.get("model") or ""),
            "latency_ms": ms,
            "detail": detail,
            "configured_via": "AGENT_BRIDGE_URL",
        })

    for plugin in board._discover_plugins():
        caps = plugin.get("capabilities") or []
        role = str(plugin.get("kind") or plugin.get("category") or "")
        if "agent" in caps or "gateway" in caps or role in ("agent", "gateway"):
            items.append({
                "id": f"plugin:{plugin['id']}",
                "name": str(plugin.get("name") or plugin["id"]),
                "kind": "gateway-plugin",
                "state": "ok",
                "bridge_state": "installed",
                "model": "",
                "latency_ms": None,
                "detail": str(plugin.get("description") or "Installed gateway plugin"),
                "configured_via": f"plugins/{plugin['id']}/plugin.json",
            })

    counts = {
        "total": len(items),
        "ok": sum(1 for x in items if x["state"] == "ok"),
        "warn": sum(1 for x in items if x["state"] == "warn"),
        "bad": sum(1 for x in items if x["state"] == "bad"),
    }
    names = {it["id"]: it["name"] for it in items}
    bridge_totals: dict[str, Any] = {}
    if b_url:
        try:
            uok, _ucode, udata = probe_http(
                b_url, f"/usage?days={token_history.DEFAULT_DAYS}",
                token=board._bridge_token(), timeout=1.5,
            )
        except Exception:
            uok, udata = False, {}
        if uok and isinstance(udata, dict) and isinstance(udata.get("totals"), dict):
            bridge_totals = udata["totals"]
    agents_tokens: list[dict[str, Any]] = []
    try:
        for row in token_history.agents_summary(
            [it["id"] for it in items], days=token_history.DEFAULT_DAYS, runtime_dir=board.runtime_dir
        ):
            row["name"] = names.get(row["agent"], row["agent"])
            if row["agent"] == token_history.CORE_AGENT_ID and bridge_totals:
                _merge_bridge_totals(row, bridge_totals)
            agents_tokens.append(row)
    except OSError:
        agents_tokens = []
    return {
        "generated_at": _utc_now(),
        "configured": bool(items),
        "counts": counts,
        "items": items,
        "empty_note": "" if items else "Connect an agent gateway in Settings to see live agents on this install.",
        "token_history": {
            "days": token_history.DEFAULT_DAYS,
            "generated_at": _utc_now(),
            "agents": agents_tokens,
        },
    }


def build_machines_view(board: Any) -> dict[str, Any]:
    local = collect_machine_snapshot(board.runtime_dir, board._started_at)
    nodes = [local]
    counts = {
        "total": len(nodes),
        "ok": sum(1 for n in nodes if n["status"] == "ok"),
        "warn": sum(1 for n in nodes if n["status"] == "warn"),
        "bad": sum(1 for n in nodes if n["status"] == "bad"),
    }
    return {"generated_at": _utc_now(), "counts": counts, "nodes": nodes, "empty_note": ""}


def build_local_ai_view(board: Any, probe_http: Any) -> dict[str, Any]:
    candidates = [
        ("stt", "Speech-to-Text (STT)", "STT_API_URL", "/health"),
        ("tts", "Supertonic TTS", "SUPERTONIC_API_URL", "/health"),
        ("llm", "Local Model Endpoint", "LOCAL_LLM_URL", "/health"),
        ("ollama", "Ollama Local Runtime", "OLLAMA_HOST", "/api/tags"),
        ("vllm", "Local OpenAI-Compatible Runtime", "VLLM_API_URL", "/health"),
    ]
    items: list[dict[str, Any]] = []
    for kind, label, env_name, probe_path in candidates:
        raw_url = os.getenv(env_name, "").strip().rstrip("/")
        if not raw_url:
            continue
        t0 = time.monotonic()
        ok, code, data = probe_http(raw_url, probe_path, timeout=1.5)
        ms = int(round((time.monotonic() - t0) * 1000))
        reachable = ok or (0 < code < 500)
        state = "ok" if ok else ("warn" if reachable else "bad")
        models: list[str] = []
        if isinstance(data, dict):
            if isinstance(data.get("models"), list):
                for m in data["models"][:8]:
                    if isinstance(m, dict) and m.get("name"):
                        models.append(str(m["name"]))
                    elif isinstance(m, str):
                        models.append(m)
            elif data.get("model"):
                models.append(str(data["model"]))
        items.append({
            "id": f"local-ai:{kind}",
            "name": label,
            "kind": kind,
            "state": state,
            "http_status": code,
            "latency_ms": ms,
            "models": models,
            "detail": f"HTTP {code} ({ms} ms)" if code else "endpoint unreachable",
            "configured_via": env_name,
        })

    counts = {
        "total": len(items),
        "ok": sum(1 for x in items if x["state"] == "ok"),
        "warn": sum(1 for x in items if x["state"] == "warn"),
        "bad": sum(1 for x in items if x["state"] == "bad"),
    }
    return {
        "generated_at": _utc_now(),
        "configured": bool(items),
        "counts": counts,
        "items": items,
        "empty_note": "" if items else "Configure a local model, STT, or TTS endpoint in Settings to see local AI status here.",
    }


def build_alerts_view(board: Any, snap: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    snap = snap or board.snapshot()
    nodes_by_id = {n["id"]: n for n in snap["graph"]["nodes"]}
    items: list[dict[str, Any]] = []
    for nid, st in snap["standing"].items():
        state = str(st.get("state") or "idle")
        hstate = str(st.get("helper_state") or "")
        if not (state in ("bad", "blocked") or hstate in ("failed", "late")):
            continue
        node = nodes_by_id.get(nid) or {}
        severity = "bad" if (state in ("bad", "blocked") or hstate == "failed") else "warn"
        items.append({
            "id": nid,
            "label": str(node.get("label") or nid),
            "num": str(node.get("num") or ""),
            "kind": str(node.get("kind") or "node"),
            "zone": str(node.get("zone") or ""),
            "state": state,
            "helper_state": hstate,
            "severity": severity,
            "why": str(st.get("why") or ""),
        })
    items.sort(key=lambda x: (0 if x["severity"] == "bad" else 1, x["label"].lower()))
    return {
        "generated_at": _utc_now(),
        "count": len(items),
        "items": items,
        "empty_note": "" if items else "All clear — no active alerts on this install.",
    }


def build_numbers_view(board: Any, snap: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    snap = snap or board.snapshot()
    standing = snap["standing"]
    machine = collect_machine_snapshot(board.runtime_dir, board._started_at)
    alerts = build_alerts_view(board, snap=snap)
    history = board.get_history_summary(days=7)

    run_rows = _BE.count_jsonl_rows(board.runs_log)
    runs_ok = sum(1 for r in run_rows if r.get("status") == "ok")
    runs_failed = sum(1 for r in run_rows if r.get("status") == "failed")
    wf_rows = _BE.count_jsonl_rows(board.state_dir / "workflow-runs.jsonl")
    workflows = list_workflows(board)

    pages_n = sum(1 for p in board.canvas_dir.iterdir() if p.is_file() and p.suffix == ".html") if board.canvas_dir.is_dir() else 0
    tdir, udir = board.runtime_dir / "transcripts", board.runtime_dir / "uploads"
    transcripts_n = sum(1 for p in tdir.iterdir() if p.is_file()) if tdir.is_dir() else 0
    uploads_n = sum(1 for p in udir.iterdir() if p.is_file()) if udir.is_dir() else 0
    plugins = board._discover_plugins()

    node_counts = {
        "total": len(standing),
        "live": sum(1 for v in standing.values() if v.get("state") == "ok"),
        "warn": sum(1 for v in standing.values() if v.get("state") == "warn"),
        "bad": sum(1 for v in standing.values() if v.get("state") in ("bad", "blocked")),
        "idle": sum(1 for v in standing.values() if v.get("state") == "idle"),
        "held": sum(1 for v in standing.values() if v.get("state") == "held"),
    }
    helper_st = [v for k, v in standing.items() if k.startswith("helper:")]
    helper_counts = {
        "total": len(helper_st),
        "awake": sum(1 for v in helper_st if v.get("helper_state") == "awake"),
        "working": sum(1 for v in helper_st if v.get("helper_state") == "working"),
        "late": sum(1 for v in helper_st if v.get("helper_state") == "late"),
        "failed": sum(1 for v in helper_st if v.get("helper_state") == "failed"),
        "asleep": sum(1 for v in helper_st if v.get("helper_state") == "asleep"),
        "not_built": sum(1 for v in helper_st if v.get("helper_state") == "not_built"),
        "switched_off": sum(1 for v in helper_st if v.get("helper_state") == "switched_off"),
        "runs_logged": len(run_rows),
        "runs_ok": runs_ok,
        "runs_failed": runs_failed,
    }
    primary_disk = machine["disks"][0] if machine["disks"] else None
    hero = [
        {"id": "live-nodes", "label": "Live Nodes", "value": node_counts["live"], "display": f"{node_counts['live']}/{node_counts['total']}", "sub": f"{node_counts['idle']} idle, {node_counts['warn']} warn", "state": "bad" if node_counts["bad"] else ("warn" if node_counts["warn"] else "ok")},
        {"id": "alerts", "label": "Active Alerts", "value": alerts["count"], "display": str(alerts["count"]), "sub": "bad, failed, or late", "state": "bad" if alerts["count"] else "ok"},
        {"id": "helpers-awake", "label": "Helpers Awake", "value": helper_counts["awake"] + helper_counts["working"], "display": f"{helper_counts['awake'] + helper_counts['working']}/{helper_counts['total']}", "sub": f"{helper_counts['runs_logged']} run log entries", "state": "bad" if helper_counts["failed"] else ("warn" if helper_counts["late"] else "ok")},
        {"id": "saved-pages", "label": "Saved Pages", "value": pages_n, "display": str(pages_n), "sub": f"{transcripts_n} transcript(s), {uploads_n} upload(s)", "state": "ok"},
        {"id": "ram", "label": "Memory Used", "value": machine["ram_pct"], "display": f"{machine['ram_pct']}%" if machine["ram_pct"] is not None else "n/a", "sub": f"{machine['ram_used_mb']} / {machine['ram_total_mb']} MB" if machine["ram_total_mb"] is not None else "Unavailable", "state": "unknown" if machine["ram_pct"] is None else ("bad" if machine["ram_pct"] >= 92 else ("warn" if machine["ram_pct"] >= 82 else "ok"))},
        {"id": "disk", "label": "Disk Used", "value": primary_disk["pct"] if primary_disk else None, "display": f"{primary_disk['pct']}%" if primary_disk else "n/a", "sub": f"{primary_disk['free_gb']} GB free of {primary_disk['total_gb']} GB" if primary_disk else "Unavailable", "state": "unknown" if not primary_disk else ("bad" if primary_disk["pct"] >= 92 else ("warn" if primary_disk["pct"] >= 85 else "ok"))},
    ]
    return {
        "generated_at": _utc_now(),
        "hero": hero,
        "nodes": node_counts,
        "helpers": helper_counts,
        "pages": {"count": pages_n},
        "memory": {"transcripts": transcripts_n, "uploads": uploads_n},
        "plugins": {"count": len(plugins), "ids": [p["id"] for p in plugins]},
        "workflows": {"count": len(workflows), "runs_logged": len(wf_rows)},
        "transitions": {"rows": history["rows"], "nodes_with_transitions": history["nodes_with_transitions"], "into_bad": len(history["into_bad"]), "history_begins": history["history_begins"], "note": history["note"]},
        "system": {
            "cpu_cores": machine["cpu_cores"],
            "load1": machine["load1"],
            "load5": machine["load5"],
            "load15": machine["load15"],
            "ram_pct": machine["ram_pct"],
            "ram_used_mb": machine["ram_used_mb"],
            "ram_total_mb": machine["ram_total_mb"],
            "disk_pct": primary_disk["pct"] if primary_disk else None,
            "disk_used_gb": primary_disk["used_gb"] if primary_disk else None,
            "disk_total_gb": primary_disk["total_gb"] if primary_disk else None,
            "uptime_s": machine["uptime_s"],
            "process_uptime_s": machine["process_uptime_s"],
        },
    }


def build_overview_view(board: Any, probe_http: Any) -> dict[str, Any]:
    snap = board.snapshot()
    numbers = build_numbers_view(board, snap=snap)
    alerts = build_alerts_view(board, snap=snap)
    machine = collect_machine_snapshot(board.runtime_dir, board._started_at)
    agents = build_agents_view(board, probe_http)
    local_ai = build_local_ai_view(board, probe_http)

    node_rows = [
        {
            "id": n["id"],
            "num": n.get("num", ""),
            "label": n["label"],
            "kind": n["kind"],
            "zone": n["zone"],
            "state": snap["standing"].get(n["id"], {}).get("state", "idle"),
            "helper_state": snap["standing"].get(n["id"], {}).get("helper_state", ""),
            "why": snap["standing"].get(n["id"], {}).get("why", ""),
        }
        for n in snap["graph"]["nodes"]
    ]
    return {
        "generated_at": _utc_now(),
        "install": {"uptime_s": machine["process_uptime_s"], "host_uptime_s": machine["uptime_s"], "platform": machine["platform"], "python": machine["python"]},
        "health": numbers["nodes"],
        "helpers": numbers["helpers"],
        "alerts": {"count": alerts["count"], "items": alerts["items"][:8], "empty_note": alerts["empty_note"]},
        "machine": machine,
        "agents": {"configured": agents["configured"], "counts": agents["counts"], "empty_note": agents["empty_note"]},
        "local_ai": {"configured": local_ai["configured"], "counts": local_ai["counts"], "empty_note": local_ai["empty_note"]},
        "transitions": numbers["transitions"],
        "workflows": numbers["workflows"],
        "nodes": node_rows,
        "notices": snap.get("notices") or [],
    }


def run_workflow(board: Any, wf_id: str, now: Optional[float] = None) -> Optional[dict[str, Any]]:
    return _BE.run_workflow(
        board,
        wf_id,
        collect_machine_fn=collect_machine_snapshot,
        build_alerts_fn=build_alerts_view,
        now=now,
    )


def run_due_scheduled_workflows(board: Any, now: Optional[float] = None) -> list[str]:
    return _BE.run_due_scheduled_workflows(
        board,
        now=now,
        collect_machine_fn=collect_machine_snapshot,
        build_alerts_fn=build_alerts_view,
    )
