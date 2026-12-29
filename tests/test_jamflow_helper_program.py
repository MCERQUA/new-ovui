"""Tests for plugin-provided JamFlow helper programs (plugins/jamflow/MAKE-A-HELPER.md)."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

PLUGIN_DIR = ROOT / "plugins" / "jamflow"


def _load_board_module():
    spec = importlib.util.spec_from_file_location("test_jf_helper_board", str(PLUGIN_DIR / "board.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_plugin(tmp_path: Path, manifest: dict, files: dict[str, str]) -> Path:
    plugins = tmp_path / "plugins"
    pdir = plugins / str(manifest["id"])
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel, text in files.items():
        target = pdir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return plugins


def _board(tmp_path: Path, plugins: Path | None = None):
    mod = _load_board_module()
    rt = tmp_path / "rt"
    canvas = rt / "canvas-pages"
    canvas.mkdir(parents=True, exist_ok=True)
    return mod.JamFlowBoard(
        runtime_dir=rt,
        plugins_dir=plugins or (tmp_path / "plugins"),
        canvas_dir=canvas,
    )


def test_documented_example_loads_and_runs(tmp_path: Path):
    doc = (ROOT / 'plugins' / 'jamflow' / 'MAKE-A-HELPER.md').read_text(encoding="utf-8")
    blocks = re.findall(r"```(\w+)\n(.*?)```", doc, re.S)
    manifest_text = next(body for lang, body in blocks if lang == "json")
    helper_text = next(body for lang, body in blocks if lang == "python")
    manifest = json.loads(manifest_text)
    plugin_id = manifest["id"]
    helper_id = manifest["helpers"][0]["id"]
    program = manifest["helpers"][0]["program"]
    filename = program.split(":", 1)[0]

    plugins = _make_plugin(tmp_path, manifest, {filename: helper_text})
    board = _board(tmp_path, plugins)
    (board.canvas_dir / "one.html").write_text("<p>one</p>", encoding="utf-8")

    # a new helper sleeps, also with a schedule, until the owner switches it on
    assert board.status_only()["standing"][f"helper:{helper_id}"]["helper_state"] == "asleep"
    assert helper_id not in board.run_due_helpers()
    board.set_helper_state(helper_id, enabled=True)

    out = board.run_helper(helper_id)
    assert out["ok"] is True, out
    assert out["record"]["status"] == "ok"
    assert "checked 1 page(s)" in out["record"]["reason"]
    assert (board.runtime_dir / "my-helper.txt").read_text(encoding="utf-8") == "checked 1 page(s)\n"
    log_file = board.state_dir / "helper-logs" / f"{helper_id}.log"
    assert "checked 1 page(s)" in log_file.read_text(encoding="utf-8")
    assert board.status_only()["standing"][f"helper:{helper_id}"]["helper_state"] == "awake"


def test_program_is_loaded_through_plugin_loader_and_gets_context(tmp_path: Path):
    manifest = {
        "id": "ctx-plugin",
        "helpers": [{
            "id": "ctx-helper",
            "name": "Context helper",
            "program": "helper.py:run",
            "default_awake": True,
            "limits": {"max_s": 5},
        }],
    }
    helper_py = (
        "def run(ctx):\n"
        "    pages = sorted(p.name for p in ctx['canvas_dir'].glob('*.html'))\n"
        "    (ctx['runtime_dir'] / 'ctx.txt').write_text(','.join(pages), encoding='utf-8')\n"
        "    ctx['log']('hello from helper')\n"
        "    ctx.log.info('second line')\n"
        "    return True, 'ok: %s' % (','.join(pages) or 'none')\n"
    )
    plugins = _make_plugin(tmp_path, manifest, {"helper.py": helper_py})
    board = _board(tmp_path, plugins)
    (board.canvas_dir / "a.html").write_text("a", encoding="utf-8")

    import app.plugins.plugins as plugins_mod

    calls: list[tuple] = []
    original = plugins_mod._load_plugin_module

    def spy(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    plugins_mod._load_plugin_module = spy
    try:
        out = board.run_helper("ctx-helper")
    finally:
        plugins_mod._load_plugin_module = original

    assert out["ok"] is True, out
    assert calls and calls[0][0] == "ctx-plugin" and calls[0][2] == "helper.py"
    assert (board.runtime_dir / "ctx.txt").read_text(encoding="utf-8") == "a.html"
    log_text = (board.state_dir / "helper-logs" / "ctx-helper.log").read_text(encoding="utf-8")
    assert "hello from helper" in log_text and "second line" in log_text


def test_program_path_outside_folder_or_symlink_is_refused(tmp_path: Path):
    plugin_dir = tmp_path / "plugins" / "safe-plugin"
    plugin_dir.mkdir(parents=True)
    outside = tmp_path / "outside.py"
    outside.write_text(
        "from pathlib import Path\n"
        "def run(ctx):\n"
        "    (ctx['runtime_dir'] / 'outside-ran').write_text('yes', encoding='utf-8')\n"
        "    return True, 'outside ran'\n",
        encoding="utf-8",
    )
    (plugin_dir / "good.py").write_text("def run(ctx):\n    return True, 'good ran'\n", encoding="utf-8")
    (plugin_dir / "link.py").symlink_to(outside)
    manifest = {
        "id": "safe-plugin",
        "helpers": [
            {"id": "good-helper", "program": "good.py:run", "default_awake": True, "limits": {"max_s": 5}},
            {"id": "escape-helper", "program": "../outside.py:run", "default_awake": True, "limits": {"max_s": 5}},
            {"id": "link-helper", "program": "link.py:run", "default_awake": True, "limits": {"max_s": 5}},
            {"id": "missing-fn", "program": "good.py:nope", "default_awake": True, "limits": {"max_s": 5}},
        ],
    }
    (plugin_dir / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    board = _board(tmp_path)

    good = board.run_helper("good-helper")
    assert good["ok"] is True and good["record"]["reason"] == "good ran"

    escape = board.run_helper("escape-helper")
    assert escape["ok"] is False
    assert escape["record"]["status"] == "failed"
    assert "outside" in escape["record"]["reason"] or "folder" in escape["record"]["reason"]
    assert not (board.runtime_dir / "outside-ran").exists()

    link = board.run_helper("link-helper")
    assert link["ok"] is False
    assert "link" in link["record"]["reason"] or "symlink" in link["record"]["reason"]
    assert not (board.runtime_dir / "outside-ran").exists()

    missing = board.run_helper("missing-fn")
    assert missing["ok"] is False
    assert "missing" in missing["record"]["reason"] or "not callable" in missing["record"]["reason"]


def test_program_over_time_is_failed_promptly(tmp_path: Path):
    manifest = {
        "id": "slow-plugin",
        "helpers": [{
            "id": "slow-helper",
            "program": "slow.py:run",
            "default_awake": True,
            "limits": {"max_s": 0.05},
        }],
    }
    helper_py = "import time\ndef run(ctx):\n    time.sleep(0.4)\n    return True, 'too late'\n"
    plugins = _make_plugin(tmp_path, manifest, {"slow.py": helper_py})
    board = _board(tmp_path, plugins)

    t0 = time.monotonic()
    out = board.run_helper("slow-helper")
    elapsed = time.monotonic() - t0
    assert out["ok"] is False
    assert out["record"]["status"] == "failed"
    assert "over time" in out["record"]["reason"] and "time" in out["record"]["reason"]
    assert elapsed < 0.35, elapsed
    assert board.status_only()["standing"]["helper:slow-helper"]["helper_state"] == "failed"

    # the first run is still going: the next one does not start beside it
    again = board.run_helper("slow-helper")
    assert again["ok"] is False and "still going" in again["record"]["reason"], again
    time.sleep(0.6)
    after = board.run_helper("slow-helper")
    assert "over time" in after["record"]["reason"], after


def test_program_failure_and_bad_return_are_failed(tmp_path: Path):
    manifest = {
        "id": "bad-result-plugin",
        "helpers": [
            {"id": "raises-helper", "program": "bad.py:raises", "default_awake": True, "limits": {"max_s": 5}},
            {"id": "bad-return-helper", "program": "bad.py:bad", "default_awake": True, "limits": {"max_s": 5}},
            {"id": "false-helper", "program": "bad.py:false", "default_awake": True, "limits": {"max_s": 5}},
        ],
    }
    helper_py = (
        "def raises(ctx):\n"
        "    raise RuntimeError('boom')\n"
        "def bad(ctx):\n"
        "    return 'not a pair'\n"
        "def false(ctx):\n"
        "    return False, 'said no'\n"
    )
    plugins = _make_plugin(tmp_path, manifest, {"bad.py": helper_py})
    board = _board(tmp_path, plugins)

    assert board.run_helper("raises-helper")["ok"] is False
    assert "boom" in board.run_helper("raises-helper")["record"]["reason"]
    bad = board.run_helper("bad-return-helper")
    assert bad["ok"] is False and "expected" in bad["record"]["reason"]
    false = board.run_helper("false-helper")
    assert false["ok"] is False and false["record"]["reason"] == "said no"


def test_schedule_uses_every_s_and_obeys_runs_per_day(tmp_path: Path):
    manifest = {
        "id": "sched-plugin",
        "helpers": [{
            "id": "sched-helper",
            "program": "helper.py:run",
            "every_s": 0.01,
            "limits": {"runs_per_day": 2, "max_s": 5},
        }],
    }
    helper_py = (
        "from pathlib import Path\n"
        "def run(ctx):\n"
        "    p = ctx['runtime_dir'] / 'counter.txt'\n"
        "    n = int(p.read_text()) if p.exists() else 0\n"
        "    p.write_text(str(n + 1))\n"
        "    return True, 'run %d' % (n + 1)\n"
    )
    plugins = _make_plugin(tmp_path, manifest, {"helper.py": helper_py})
    board = _board(tmp_path, plugins)
    for builtin in ("workspace-backup", "knowledge-check"):
        board.set_helper_state(builtin, switched_off=True)
    assert board.status_only()["standing"]["helper:sched-helper"]["helper_state"] == "asleep"
    board.set_helper_state("sched-helper", enabled=True)
    # due every 10 ms, so on a busy computer it may already count as late here; it must not be asleep
    assert board.status_only()["standing"]["helper:sched-helper"]["helper_state"] in ("awake", "late")

    for _ in range(4):
        board.run_due_helpers()
        time.sleep(0.02)

    assert (board.runtime_dir / "counter.txt").read_text(encoding="utf-8") == "2"
    rows = [json.loads(line) for line in board.runs_log.read_text(encoding="utf-8").splitlines() if line.strip()]
    done = [r for r in rows if r.get("helper") == "sched-helper" and r.get("status") in ("ok", "failed")]
    assert len(done) == 2
    assert all(r["status"] == "ok" for r in done)


def test_plugin_helper_without_program_is_not_built(tmp_path: Path):
    manifest = {
        "id": "plain-plugin",
        "helpers": [{"id": "plain-helper", "name": "Plain", "needs": []}],
    }
    plugins = _make_plugin(tmp_path, manifest, {})
    board = _board(tmp_path, plugins)
    board.set_helper_state("plain-helper", enabled=True)
    assert board.status_only()["standing"]["helper:plain-helper"]["helper_state"] == "not_built"
    out = board.run_helper("plain-helper")
    assert out["ok"] is False and "not built" in out["record"]["reason"]
    assert out["standing"]["helper_state"] == "not_built"
