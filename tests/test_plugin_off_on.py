"""Every plugin comes off and on.

This test group follows docs/how-it-works/core-and-plugins.md.  It starts the
real app in a scratch folder, never the network, once for each of:

* BARE  - empty plugins folder;
* ALONE - each plugin folder by itself (cases made from plugins/*/plugin.json);
* ALL   - every plugin folder together;
* OFF/ON - switch a plugin off in the running app and on again;
* NAMES - plugin ids in the core (app/ and web/) against a shrinking list.

The child process that starts the app lives in tests/plugin_off_on_probe.py.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import site
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "plugin_off_on_probe.py"
PLUGINS_DIR = ROOT / "plugins"
ALLOWLIST_PATH = ROOT / "tests" / "plugin_name_allowlist.json"


# ---------------------------------------------------------------------------
# Discovery (never a hand-typed list of plugin ids)
# ---------------------------------------------------------------------------

def _plugin_folders() -> list[Path]:
    return sorted(
        p for p in PLUGINS_DIR.iterdir()
        if p.is_dir() and p.name != "__pycache__" and (p / "plugin.json").is_file()
    )


def _load_manifest(folder: Path) -> dict:
    try:
        data = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _all_plugin_info() -> dict[str, dict]:
    out = {}
    for folder in _plugin_folders():
        manifest = _load_manifest(folder)
        pid = str(manifest.get("id") or folder.name)
        out[pid] = {"folder": folder.name, "path": folder, "manifest": manifest}
    return out


PLUGIN_INFO = _all_plugin_info()
PLUGIN_FOLDERS = list(PLUGIN_INFO)
PLUGIN_IDS = sorted(PLUGIN_INFO)


def _own_pages(pid: str) -> list[str]:
    """Page file basenames this plugin advertises and that exist in its folder."""
    info = PLUGIN_INFO.get(pid) or {}
    folder = info.get("path")
    manifest = info.get("manifest") or {}
    names = []
    if folder is not None:
        for entry in manifest.get("pages") or []:
            rel = entry.get("file") if isinstance(entry, dict) else entry
            if rel and (folder / rel).is_file():
                names.append(Path(rel).name)
        for name in manifest.get("default_pages") or []:
            if isinstance(name, str) and (folder / "pages" / name).is_file():
                names.append(Path(name).name)
    return sorted(set(names))


# ---------------------------------------------------------------------------
# Running the child probe
# ---------------------------------------------------------------------------

def _child_env(tmp: Path) -> dict:
    paths = [p for p in site.getsitepackages() + [site.getusersitepackages()] if os.path.isdir(p)]
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp / "home"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": os.pathsep.join(paths),
    }


def _run_probe(tmp: Path, folders: list[str], steps: list[dict] | None = None,
               probe_plugin_routes: bool = False, timeout: int = 180) -> dict:
    tmp.mkdir(parents=True, exist_ok=True)
    plugin_root = tmp / "plugins"
    plugin_root.mkdir(exist_ok=True)
    for folder in folders:
        src = PLUGINS_DIR / folder
        dst = plugin_root / folder
        if dst.exists():
            continue
        shutil.copytree(
            src, dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
    if not (plugin_root / "__init__.py").is_file():
        (plugin_root / "__init__.py").write_text("", encoding="utf-8")
    spec = {
        "root": str(ROOT),
        "tmp": str(tmp),
        "steps": steps or [],
        "probe_plugin_routes": bool(probe_plugin_routes),
    }
    spec_path = tmp / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(PROBE), str(spec_path)],
        cwd=str(ROOT), env=_child_env(tmp),
        capture_output=True, text=True, timeout=timeout,
    )
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT"):
            return json.loads(line[len("RESULT"):])
    raise AssertionError(
        f"probe did not return a result (rc={proc.returncode})\n"
        f"STDOUT:\n{proc.stdout[-4000:]}\nSTDERR:\n{proc.stderr[-4000:]}"
    )


# ---------------------------------------------------------------------------
# Shared request steps and simple checks
# ---------------------------------------------------------------------------

CORE_STEPS = [
    ("health_live", {"path": "/health/live"}),
    ("health_ready", {"path": "/health/ready"}),
    ("start_page", {"path": "/"}),
    ("desktop_page", {"path": "/pages/desktop.html"}),
    ("page_list", {"path": "/api/canvas/manifest"}),
    ("settings", {"path": "/api/config"}),
    ("keys", {"path": "/api/vault/credentials"}),
    ("apps", {"path": "/api/vault/apps"}),
    ("plugin_list", {"path": "/api/plugins"}),
    ("tool_list", {"path": "/api/tools/catalog"}),
    ("instructions", {"path": "/api/instructions"}),
]


def _step_list(*extra: dict) -> list[dict]:
    steps = [{"kind": "request", "label": label, **req} for label, req in CORE_STEPS]
    steps.extend(extra)
    return steps


def _json_text(step: dict) -> str:
    body = step.get("body")
    return body if isinstance(body, str) else ""


def _word_re(pid: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(pid) + r"(?![A-Za-z0-9_-])")


def _log_text(entry: dict) -> str:
    return str(entry.get("message", "")) + "\n" + str(entry.get("traceback", ""))


def _error_logs(result: dict) -> list[dict]:
    bad = []
    for entry in result.get("logs", []):
        level = str(entry.get("level", "")).upper()
        if level in ("ERROR", "CRITICAL"):
            bad.append(entry)
        elif entry.get("traceback"):
            bad.append(entry)
        elif "Traceback (most recent call last)" in _log_text(entry):
            bad.append(entry)
    return bad


def _hook_owners(snapshot: dict, pid: str) -> dict:
    hooks = snapshot.get("hooks") or {}
    old = hooks.get("legacy") or {}
    providers = hooks.get("providers") or {}
    startup = hooks.get("startup") or {}
    return {
        "legacy": sorted(k for k, v in old.items() if v == pid),
        "providers": sorted(
            k for k, entries in providers.items()
            if any(isinstance(e, dict) and e.get("owner") == pid for e in (entries or []))
        ),
        "startup": sorted(k for k, v in startup.items() if v == pid),
    }


def _manifest_filenames(step: dict) -> set[str]:
    data = step.get("json")
    if not isinstance(data, dict):
        return set()
    pages = data.get("pages")
    found = set()
    if isinstance(pages, dict):
        for key, value in pages.items():
            if isinstance(value, dict):
                for field in ("filename", "file", "path"):
                    if isinstance(value.get(field), str):
                        found.add(Path(value[field]).name)
                found.add(str(key))
            elif isinstance(value, str):
                found.add(Path(value).name)
                found.add(str(key))
    elif isinstance(pages, list):
        for value in pages:
            if isinstance(value, dict):
                for field in ("filename", "file", "path"):
                    if isinstance(value.get(field), str):
                        found.add(Path(value[field]).name)
    return found


def _fill_rule(rule: str) -> str:
    def repl(m):
        kind = (m.group(1) or "").split("(")[0].strip()
        if kind == "any":
            options = m.group(1)[4:].split(",")
            return options[0].strip(" '\")")
        if kind in ("int", "integer"):
            return "1"
        if kind == "float":
            return "1.0"
        if kind == "uuid":
            return "00000000-0000-0000-0000-000000000000"
        if kind == "path":
            return "x"
        return "x"
    return re.sub(r"<(?:([^<>:]+(?:\([^)]*\))?):)?[^<>]+>", repl, rule)


def _is_clear_not_set_up(step: dict) -> bool:
    if step.get("status") != 503:
        return True
    body = _json_text(step).strip().lower()
    if not body:
        return False
    return any(word in body for word in ("not", "setup", "set up", "configured", "disabled", "unavailable"))


# ---------------------------------------------------------------------------
# Fixtures: one started app shared by each group's cases
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def bare_result(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("bare")
    return _run_probe(tmp, [], _step_list(), timeout=120)


@pytest.fixture(scope="module")
def all_result(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("all")
    steps = _step_list()
    for pid in PLUGIN_IDS:
        for name in _own_pages(pid):
            steps.append({
                "kind": "request", "label": f"page:{pid}:{name}",
                "path": f"/pages/{name}", "timeout": 10,
            })
    folders = [PLUGIN_INFO[pid]["folder"] for pid in PLUGIN_IDS]
    return _run_probe(tmp, folders, steps, timeout=180)


# ---------------------------------------------------------------------------
# 1. BARE
# ---------------------------------------------------------------------------

def test_bare_app_starts_and_answers(bare_result):
    res = bare_result
    assert res["start_s"] < 30, f"bare start took {res['start_s']}s"
    assert res["loaded"] == [], f"plugins loaded with an empty plugins folder: {res['loaded']}"
    assert res["loaded"] == sorted(res["loaded"])
    assert res["plugin_threads_started"] == [], res["plugin_threads_started"]
    assert res["plugin_threads_alive"] == [], res["plugin_threads_alive"]
    assert res["startup_hook_errors"] == [], res["startup_hook_errors"]
    assert res["hook_failures"] == {}, res["hook_failures"]
    assert res["app_hooks_failed"] == {}, res["app_hooks_failed"]

    owned_rules = [r for r in res["rules"] if r.get("owner")]
    assert owned_rules == [], f"plugin routes exist with no plugins: {owned_rules}"

    snap = res["snapshot"]
    hooks = snap.get("hooks") or {}
    assert not (hooks.get("legacy") or {}), hooks.get("legacy")
    for name, entries in (hooks.get("providers") or {}).items():
        assert not [e for e in entries if isinstance(e, dict) and e.get("owner")], (name, entries)
    assert not (hooks.get("startup") or {}), hooks.get("startup")

    # Every core answer is an answer: no request error, no 500.
    for label, _req in CORE_STEPS:
        step = res["steps"][label]
        assert "error" not in step, f"{label}: {step}"
        status = step.get("status")
        assert status is not None and status < 500, f"{label}: status {status}"
        assert step.get("timed_out") is not True, f"{label} timed out"
    assert res["steps"]["plugin_list"].get("json") == {"plugins": []}

    # Page list carries no page owned by an absent plugin.
    manifest_files = _manifest_filenames(res["steps"]["page_list"])
    shipped_owners = json.loads(
        (ROOT / "web" / "start" / ".shipped.json").read_text(encoding="utf-8")
    ).get("owners") or {}
    leaked = sorted(f for f in manifest_files if f in shipped_owners)
    assert leaked == [], f"pages of absent plugins in the manifest: {leaked}"
    declared = set()
    for pid in PLUGIN_IDS:
        folder = PLUGIN_INFO[pid]["path"]
        manifest = PLUGIN_INFO[pid]["manifest"]
        for entry in manifest.get("pages") or []:
            rel = entry.get("file") if isinstance(entry, dict) else entry
            if rel:
                declared.add(Path(rel).name)
        for name in manifest.get("default_pages") or []:
            if isinstance(name, str):
                declared.add(Path(name).name)
    leaked = sorted(f for f in manifest_files if f in declared)
    assert leaked == [], f"plugin page names in bare manifest: {leaked}"

    # No error log, no traceback, and no log line naming an absent plugin.
    bad = _error_logs(res)
    assert bad == [], f"errors in bare log: {bad[:5]}"
    log_hits = []
    for entry in res["logs"]:
        text = _log_text(entry)
        for pid in PLUGIN_IDS:
            if _word_re(pid).search(text):
                log_hits.append((pid, entry.get("level"), entry.get("message", "")[:160]))
    assert log_hits == [], f"bare log names absent plugins: {log_hits[:10]}"

    # Structured core answers name no absent plugin (ordinary words are page
    # vocabulary, counted in NAMES under quoted/path rules only).
    ordinary = set(_ordinary_ids())
    answer_hits = []
    for label, _req in CORE_STEPS:
        step = res["steps"][label]
        if label in ("start_page", "desktop_page"):
            continue
        text = _json_text(step)
        if not text:
            continue
        for pid in PLUGIN_IDS:
            if pid in ordinary:
                continue
            if _word_re(pid).search(text):
                answer_hits.append((label, pid))
    assert answer_hits == [], f"core answers name absent plugins: {answer_hits}"

    assert res["network_attempts"] == [], res["network_attempts"]


# ---------------------------------------------------------------------------
# 2. ALONE
# ---------------------------------------------------------------------------

def _test_alone(tmp_path, pid):
    info = PLUGIN_INFO[pid]
    manifest = info["manifest"]
    folder = info["folder"]
    steps = _step_list()
    for name in _own_pages(pid):
        steps.append({
            "kind": "request", "label": f"page:{name}",
            "path": f"/pages/{name}", "timeout": 10,
        })
    res = _run_probe(tmp_path, [folder], steps, probe_plugin_routes=True, timeout=150)

    problems = []
    if res["loaded"] != [pid]:
        requires = manifest.get("requires_plugins")
        if requires:
            # Must declare real plugins and be switched off with a message.
            if not isinstance(requires, list) or not all(isinstance(x, str) for x in requires):
                problems.append(f"requires_plugins must be a list of ids: {requires!r}")
            bad_ids = [x for x in (requires or []) if x not in PLUGIN_IDS]
            if bad_ids:
                problems.append(f"requires_plugins names unknown plugins: {bad_ids}")
            missing = [x for x in (requires or []) if x in PLUGIN_IDS and x != pid]
            said = []
            for entry in res.get("logs", []):
                text = _log_text(entry)
                if pid in text and any(m in text for m in missing):
                    said.append(entry.get("message", ""))
            if missing and not said:
                problems.append(
                    f"switched off for missing {missing} without a log message naming it and {pid}"
                )
            if not missing:
                problems.append(
                    f"requires_plugins {requires!r} has no missing plugin when alone, but it did not load"
                )
        else:
            problems.append(f"not loaded and no requires_plugins: loaded={res['loaded']}")
    else:
        requires = manifest.get("requires_plugins") or []
        if requires:
            missing = [x for x in requires if x != pid]
            if missing:
                problems.append(f"loaded although required plugins are missing: {missing}")

    if res["startup_hook_errors"]:
        problems.append(f"startup hook errors: {res['startup_hook_errors']}")
    if res["hook_failures"]:
        problems.append(f"hook failures: {res['hook_failures']}")
    if res["app_hooks_failed"]:
        problems.append(f"app hook failures: {res['app_hooks_failed']}")

    bad_logs = _error_logs(res)
    if bad_logs:
        problems.append("error log: " + "; ".join(
            f"{b.get('level')} {b.get('name')}: {str(b.get('message'))[:200]}" for b in bad_logs[:5]
        ))

    if res["loaded"] == [pid]:
        # Declared routes: every file exists unless the manifest says from_catalog,
        # and every registered route answers (not 404/405/500; 401/403 and a clear
        # 503 "not set up yet" are answers).
        for rf in res["plugins"].get(pid, {}).get("route_files", []):
            if not rf.get("exists") and not manifest.get("from_catalog"):
                problems.append(f"route module missing: {rf.get('module')}")
        answers = res.get("route_answers") or {}
        for key, step in answers.items():
            if "error" in step:
                problems.append(f"route {key} failed: {step['error']}")
                continue
            status = step.get("status")
            if status is None:
                problems.append(f"route {key} gave no answer")
            elif status == 500:
                problems.append(f"route {key} answered 500: {_json_text(step)[:160]}")
            elif status > 500:
                if not _is_clear_not_set_up(step) and not (
                    status == 501 and ("implement" in _json_text(step).lower() or "not " in _json_text(step).lower())
                ):
                    problems.append(f"route {key} answered {status}: {_json_text(step)[:160]}")

        # Declared pages exist (unless from_catalog), are copied and answer.
        for pf in res["plugins"].get(pid, {}).get("page_files", []):
            if not pf.get("exists"):
                if not manifest.get("from_catalog"):
                    problems.append(f"page file missing: {pf.get('file')}")
                continue
            if not pf.get("copied"):
                problems.append(f"page not copied: {pf.get('file')}")
        for name in _own_pages(pid):
            step = res["steps"].get(f"page:{name}")
            if step is None:
                continue
            if "error" in step:
                problems.append(f"page {name} failed: {step['error']}")
            elif step.get("status") not in (200, 401, 403):
                problems.append(f"page {name} answered {step.get('status')}: {_json_text(step)[:160]}")

    assert problems == [], f"{pid} alone:\n  " + "\n  ".join(problems)


@pytest.mark.parametrize("pid", PLUGIN_FOLDERS, ids=PLUGIN_FOLDERS)
def test_each_plugin_alone(pid, tmp_path):
    _test_alone(tmp_path, pid)


# ---------------------------------------------------------------------------
# 3. ALL
# ---------------------------------------------------------------------------

def test_all_plugins_together(all_result):
    res = all_result
    problems = []
    expected_loaded = set(PLUGIN_IDS)
    loaded = set(res["loaded"])
    if loaded != expected_loaded:
        problems.append(f"not loaded: {sorted(expected_loaded - loaded)}; extra: {sorted(loaded - expected_loaded)}")
    if res["startup_hook_errors"]:
        problems.append(f"startup hook errors: {res['startup_hook_errors']}")
    if res["hook_failures"]:
        problems.append(f"hook failures: {res['hook_failures']}")
    if res["app_hooks_failed"]:
        problems.append(f"app hook failures: {res['app_hooks_failed']}")
    bad_logs = _error_logs(res)
    if bad_logs:
        problems.append("error log: " + "; ".join(
            f"{b.get('level')} {b.get('name')}: {str(b.get('message'))[:200]}" for b in bad_logs[:5]
        ))

    # No two claim the same route (path + method), whether plugins or core.
    claims = {}
    for rule in res["rules"]:
        owner = rule.get("owner") or "core"
        for method in rule.get("methods") or []:
            claims.setdefault((rule["rule"], method), []).append((owner, rule["endpoint"]))
    collisions = []
    for (rule, method), owners in sorted(claims.items()):
        if len(owners) > 1:
            # A claim matters here when a plugin is one of the claimants.
            if not any(o[0] != "core" for o in owners):
                continue
            collisions.append(f"{method} {rule}: " + ", ".join(f"{o[0]}({o[1]})" for o in owners))
    if collisions:
        problems.append("route collisions: " + "; ".join(collisions[:20]))

    # No two claim the same page file name or menu/page display name.
    page_files = {}
    page_names = {}
    for pid in PLUGIN_IDS:
        manifest = PLUGIN_INFO[pid]["manifest"]
        for entry in manifest.get("pages") or []:
            if not isinstance(entry, dict):
                continue
            rel = entry.get("file")
            if rel:
                page_files.setdefault(Path(rel).name, []).append(pid)
            name = entry.get("name")
            if isinstance(name, str) and name.strip():
                page_names.setdefault(name.strip().lower(), []).append(pid)
        for name in manifest.get("default_pages") or []:
            if isinstance(name, str):
                page_files.setdefault(Path(name).name, []).append(pid)
    dupes = []
    for name, owners in sorted(page_files.items()):
        if len(owners) > 1:
            dupes.append(f"page file {name}: {owners}")
    for name, owners in sorted(page_names.items()):
        if len(owners) > 1:
            dupes.append(f"page name {name!r}: {owners}")
    if dupes:
        problems.append("duplicate pages: " + "; ".join(dupes[:20]))

    # Core still answers with all plugins on.
    for label, _req in CORE_STEPS:
        step = res["steps"][label]
        if "error" in step:
            problems.append(f"core {label}: {step['error']}")
        elif step.get("status") is None or step.get("status") >= 500:
            problems.append(f"core {label}: status {step.get('status')}")
    plugin_list = res["steps"]["plugin_list"].get("json") or {}
    listed = {p.get("id") for p in plugin_list.get("plugins", []) if isinstance(p, dict)}
    if listed != expected_loaded:
        problems.append(f"plugin list differs: missing {sorted(expected_loaded - listed)}, extra {sorted(listed - expected_loaded)}")

    # Every advertised page answers.
    for pid in PLUGIN_IDS:
        for name in _own_pages(pid):
            step = res["steps"].get(f"page:{pid}:{name}")
            if step is None:
                continue
            if "error" in step:
                problems.append(f"page {pid}/{name}: {step['error']}")
            elif step.get("status") not in (200, 401, 403):
                problems.append(f"page {pid}/{name}: status {step.get('status')}")

    assert problems == [], "all plugins:\n  " + "\n  ".join(problems)


# ---------------------------------------------------------------------------
# 4. OFF MEANS OFF
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def off_on_result(tmp_path_factory, all_result):
    tmp = tmp_path_factory.mktemp("offon")
    sentinel = tmp / "rt" / "saved-data-sentinel.txt"
    sentinel.parent.mkdir(parents=True, exist_ok=True)
    sentinel.write_text("saved data stays\n", encoding="utf-8")
    steps = [
        {"kind": "snapshot", "label": "baseline"},
        {"kind": "rules", "label": "rules_baseline"},
        {"kind": "request", "label": "manifest_baseline", "path": "/api/canvas/manifest"},
        {"kind": "request", "label": "instructions_baseline", "path": "/api/instructions"},
    ]
    sample_routes = {}
    for pid in PLUGIN_IDS:
        owned = [r for r in all_result["rules"] if r.get("owner") == pid]
        if owned:
            pick = sorted(owned, key=lambda r: (r["rule"], r["endpoint"]))[0]
            method = pick["methods"][0] if pick.get("methods") else "GET"
            sample_routes[pid] = (method, _fill_rule(pick["rule"]))
    for pid, (method, path) in sample_routes.items():
        req = {"kind": "request", "label": f"route_baseline:{pid}", "path": path,
               "method": method, "timeout": 8}
        if method not in ("GET", "HEAD"):
            req["json"] = {}
        steps.append(req)
    for pid in PLUGIN_IDS:
        steps.append({"kind": "request", "label": f"disable:{pid}",
                      "path": f"/api/plugins/{pid}/disable", "method": "POST"})
        steps.append({"kind": "snapshot", "label": f"off:snap:{pid}"})
        steps.append({"kind": "rules", "label": f"off:rules:{pid}"})
        steps.append({"kind": "request", "label": f"off:manifest:{pid}", "path": "/api/canvas/manifest"})
        steps.append({"kind": "request", "label": f"off:instructions:{pid}", "path": "/api/instructions"})
        steps.append({"kind": "file_exists", "label": f"off:saved:{pid}", "path": str(sentinel)})
        if pid in sample_routes:
            method, path = sample_routes[pid]
            req = {"kind": "request", "label": f"off:route:{pid}", "path": path, "method": method, "timeout": 8}
            if method not in ("GET", "HEAD"):
                req["json"] = {}
            steps.append(req)
        for name in _own_pages(pid):
            steps.append({"kind": "request", "label": f"off:page:{pid}:{name}",
                          "path": f"/pages/{name}", "timeout": 8})
        steps.append({"kind": "request", "label": f"enable:{pid}",
                      "path": f"/api/plugins/{pid}/enable", "method": "POST"})
        steps.append({"kind": "wait", "label": f"on:wait:{pid}", "seconds": 0.3})
        steps.append({"kind": "snapshot", "label": f"on:snap:{pid}"})
        steps.append({"kind": "rules", "label": f"on:rules:{pid}"})
        steps.append({"kind": "request", "label": f"on:manifest:{pid}", "path": "/api/canvas/manifest"})
        steps.append({"kind": "request", "label": f"on:instructions:{pid}", "path": "/api/instructions"})
        if pid in sample_routes:
            method, path = sample_routes[pid]
            req = {"kind": "request", "label": f"on:route:{pid}", "path": path, "method": method, "timeout": 8}
            if method not in ("GET", "HEAD"):
                req["json"] = {}
            steps.append(req)
        for name in _own_pages(pid):
            steps.append({"kind": "request", "label": f"on:page:{pid}:{name}",
                          "path": f"/pages/{name}", "timeout": 8})
    folders = [PLUGIN_INFO[pid]["folder"] for pid in PLUGIN_IDS]
    steps.append({"kind": "snapshot", "label": "final"})
    steps.append({"kind": "rules", "label": "rules_final"})
    result = _run_probe(tmp, folders, steps, timeout=180)
    result["_sentinel"] = str(sentinel)
    result["_sample_routes"] = sample_routes
    return result


def test_switch_off_and_on_again(off_on_result):
    res = off_on_result
    problems = []
    baseline = res["steps"]["baseline"]
    manifest_base = _manifest_filenames(res["steps"]["manifest_baseline"])
    instr_base = res["steps"]["instructions_baseline"]
    instr_ids_base = sorted(
        f.get("id") for f in (instr_base.get("json") or {}).get("files", [])
        if isinstance(f, dict)
    ) if instr_base.get("json") else []

    for pid in PLUGIN_IDS:
        dis = res["steps"][f"disable:{pid}"]
        if dis.get("status") != 200:
            problems.append(f"{pid}: disable answered {dis.get('status')} ({_json_text(dis)[:100]})")
            continue
        ena = res["steps"][f"enable:{pid}"]
        if ena.get("status") != 200:
            problems.append(f"{pid}: enable answered {ena.get('status')} ({_json_text(ena)[:100]})")
            continue

        sig = lambda s: [_hook_owners(s, pid), sorted(
            [(t.get("name"), t.get("owner")) for t in s.get("plugin_threads_alive", []) if t.get("owner") == pid]
        )]
        base_sig = sig(baseline)

        off_snap = res["steps"][f"off:snap:{pid}"]
        if pid in off_snap.get("loaded", []):
            problems.append(f"{pid}: still loaded after disable")
        off_hooks = _hook_owners(off_snap, pid)
        if any(off_hooks.values()):
            problems.append(f"{pid}: hooks still registered while off: {off_hooks}")
        if off_snap.get("plugin_threads_alive"):
            leftover = [(t.get("name"), t.get("owner")) for t in off_snap["plugin_threads_alive"] if t.get("owner") == pid]
            if leftover:
                problems.append(f"{pid}: background work still alive while off: {leftover}")
        off_rules = res["steps"][f"off:rules:{pid}"]
        if any(r.get("owner") == pid for r in off_rules):
            problems.append(f"{pid}: routes still registered while off: "
                            + str([r["rule"] for r in off_rules if r.get("owner") == pid][:4]))
        if pid in res["_sample_routes"]:
            route_step = res["steps"][f"off:route:{pid}"]
            base_status = res["steps"][f"route_baseline:{pid}"].get("status")
            if base_status != 404 and route_step.get("status") != 404:
                problems.append(f"{pid}: route still answers while off: {route_step.get('status')} {_json_text(route_step)[:100]}")
        for name in _own_pages(pid):
            if name in manifest_base and name in _manifest_filenames(res["steps"][f"off:manifest:{pid}"]):
                problems.append(f"{pid}: page {name} still in manifest while off")
        base_instr_files = (instr_base.get("json") or {}).get("files", []) if instr_base.get("json") else []
        pid_instr_ids = {
            f.get("id") for f in base_instr_files
            if isinstance(f, dict) and (f.get("scope") == pid or f.get("framework") == pid)
        }
        off_instr = res["steps"][f"off:instructions:{pid}"]
        off_instr_files = (off_instr.get("json") or {}).get("files", []) if off_instr.get("json") else []
        off_instr_ids = {f.get("id") for f in off_instr_files if isinstance(f, dict)}
        if pid_instr_ids and pid_instr_ids & off_instr_ids:
            problems.append(f"{pid}: instructions still list plugin files while off: "
                            + str(sorted(pid_instr_ids & off_instr_ids)))
        if not res["steps"][f"off:saved:{pid}"].get("exists"):
            problems.append(f"{pid}: saved data disappeared while off")
        for name in _own_pages(pid):
            page_step = res["steps"][f"off:page:{pid}:{name}"]
            if page_step.get("status") == 200:
                problems.append(f"{pid}: page {name} still served while off")

        on_snap = res["steps"][f"on:snap:{pid}"]
        if pid not in on_snap.get("loaded", []):
            problems.append(f"{pid}: not loaded after enable")
        if sig(on_snap) != base_sig:
            problems.append(f"{pid}: hooks/background work not restored: {sig(on_snap)} != {base_sig}")
        on_rules = res["steps"][f"on:rules:{pid}"]
        base_rules = [r for r in res["steps"]["rules_baseline"] if r.get("owner") == pid]
        if sorted((r["rule"], r["endpoint"], tuple(r["methods"])) for r in on_rules if r.get("owner") == pid) != \
                sorted((r["rule"], r["endpoint"], tuple(r["methods"])) for r in base_rules):
            problems.append(f"{pid}: routes not restored exactly after enable")
        if pid in res["_sample_routes"]:
            route_step = res["steps"][f"on:route:{pid}"]
            base_step = res["steps"][f"route_baseline:{pid}"]
            if "error" in route_step or route_step.get("status") != base_step.get("status"):
                problems.append(f"{pid}: route answer changed after enable: {route_step.get('status')} != {base_step.get('status')} {route_step.get('error', '')}")
        on_manifest = _manifest_filenames(res["steps"][f"on:manifest:{pid}"])
        for name in _own_pages(pid):
            if name in manifest_base and name not in on_manifest:
                problems.append(f"{pid}: page {name} not back in manifest after enable")
        on_instr = res["steps"][f"on:instructions:{pid}"]
        on_instr_ids = sorted(
            f.get("id") for f in (on_instr.get("json") or {}).get("files", [])
            if isinstance(f, dict)
        ) if on_instr.get("json") else []
        if on_instr_ids != instr_ids_base:
            problems.append(f"{pid}: instructions not restored after enable")
        for name in _own_pages(pid):
            page_step = res["steps"][f"on:page:{pid}:{name}"]
            if page_step.get("status") not in (200, 401, 403):
                problems.append(f"{pid}: page {name} not back after enable: {page_step.get('status')}")

    final_snap = res["steps"]["final"]
    if sorted(final_snap.get("loaded", [])) != sorted(res["steps"]["baseline"].get("loaded", [])):
        problems.append("loaded plugins differ after a full off/on round")
    key = lambda r: (r["rule"], r["endpoint"], tuple(r["methods"]), r.get("owner"))
    if sorted(key(r) for r in res["steps"]["rules_final"]) != sorted(key(r) for r in res["steps"]["rules_baseline"]):
        problems.append("routes differ after a full off/on round")
    if not Path(res["_sentinel"]).is_file():
        problems.append("saved data sentinel is gone at the end")

    assert problems == [], "off/on:\n  " + "\n  ".join(problems[:60])


# ---------------------------------------------------------------------------
# 5. NAMES
# ---------------------------------------------------------------------------

SCAN_EXTS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css",
    ".json", ".md", ".txt", ".yml", ".yaml", ".svg", ".sh", ".toml", ".ini", ".cfg",
    ".csv", ".xml",
}
SKIP_DIRS = {"__pycache__", "node_modules", ".git", "dist", "build", ".pytest_cache", ".venv", "venv"}


def _allowlist() -> dict:
    return json.loads(ALLOWLIST_PATH.read_text(encoding="utf-8"))


def _ordinary_ids() -> list[str]:
    return list(_allowlist().get("ordinary_ids") or [])


def _hits_for(text: str, pid: str, ordinary: set[str]) -> list[re.Match]:
    if pid in ordinary:
        patterns = [
            re.compile(r"""(['"`])%s\1""" % re.escape(pid)),
            re.compile(
                r"(?:^|[/\\])%s(?:/|\.(?:html?|js|mjs|cjs|json|py|css|svg|md|txt|yml|yaml)\b)"
                % re.escape(pid), re.M,
            ),
        ]
        out = []
        seen = set()
        for pat in patterns:
            for m in pat.finditer(text):
                if m.start() not in seen:
                    seen.add(m.start())
                    out.append(m)
        return out
    return list(_word_re(pid).finditer(text))


def _scan_core_names() -> dict[str, list[dict]]:
    ordinary = set(_ordinary_ids())
    found = {pid: [] for pid in PLUGIN_IDS}
    for base in ("app", "web"):
        for dirpath, dirs, files in os.walk(ROOT / base):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for filename in sorted(files):
                path = Path(dirpath) / filename
                if path.suffix.lower() not in SCAN_EXTS and filename != ".shipped.json":
                    continue
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                rel = str(path.relative_to(ROOT))
                for pid in PLUGIN_IDS:
                    matches = _hits_for(text, pid, ordinary)
                    if not matches:
                        continue
                    for match in matches:
                        line_no = text.count("\n", 0, match.start()) + 1
                        found[pid].append({"file": rel, "line": line_no})
    return found


def test_core_does_not_name_plugins_beyond_the_shrinking_list():
    allow = _allowlist()
    ordinary = set(allow.get("ordinary_ids") or [])
    assert ordinary <= set(PLUGIN_IDS), f"ordinary_ids not current plugins: {sorted(ordinary - set(PLUGIN_IDS))}"
    entries = allow.get("allow") or {}
    problems = []
    for pid in sorted(entries):
        if pid not in PLUGIN_IDS:
            problems.append(f"allowlist names a plugin that is gone: {pid}")
            continue
        entry = entries[pid]
        if not isinstance(entry.get("max"), int) or entry["max"] < 0:
            problems.append(f"{pid}: max must be a non-negative integer")
        if not str(entry.get("reason", "")).strip():
            problems.append(f"{pid}: every allowed mention needs its reason next to it")
    found = _scan_core_names()
    for pid in PLUGIN_IDS:
        count = len(found[pid])
        allowed = (entries.get(pid) or {}).get("max", 0)
        if count > allowed:
            sample = ", ".join(f"{h['file']}:{h['line']}" for h in found[pid][:12])
            problems.append(f"{pid}: {count} mentions in app/ and web/, allowed {allowed}: {sample}")
    assert problems == [], "plugin names in the core:\n  " + "\n  ".join(problems)
