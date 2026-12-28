"""Tests for first-start workspace seeding, START.md startup prompt, and knowledge/ checks.

Covers docs/how-it-works/workspace.md:
  1. First-start creation of START.md (<60 lines), CLAUDE.md, AGENTS.md, agent/,
     person/, knowledge/{RULES.md,index.md,log.md,sources/,pages/}, projects/,
     notes/, work/, archive/ via create_app() and ensure_workspace_seed().
  2. Never overwriting existing files (including owner-edited or empty files).
  3. Agent startup text names START.md across both static prompt and fallback
     prompt paths, respecting the 25,000-character startup budget.
  4. JamFlowBoard._run_knowledge_check() checks knowledge/ (stale checked date,
     dead [[page]] links, pages missing from index.md, unsourced pages, startup
     budget) while preserving canvas HTML dead-link checks and writing
     knowledge/check-list.md.
"""
from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_jamflow_board():
    spec = importlib.util.spec_from_file_location(
        "test_ws_jf_board", str(ROOT / 'plugins' / 'jamflow' / 'board.py')
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_create_app_seeds_workspace_once_and_start_md_under_60_lines(tmp_path: Path, monkeypatch):
    ws = tmp_path / "workspace"
    monkeypatch.setenv("WORKSPACE_DIR", str(ws))

    from app.factory import create_app

    create_app(config_override={"TESTING": True, "RATELIMIT_ENABLED": False})

    for rel_dir in (
        "agent",
        "person",
        "knowledge",
        "knowledge/sources",
        "knowledge/pages",
        "projects",
        "notes",
        "work",
        "archive",
    ):
        assert (ws / rel_dir).is_dir(), f"missing directory: {rel_dir}"

    for rel_file in (
        "START.md",
        "CLAUDE.md",
        "AGENTS.md",
        "agent/WHO-I-AM.md",
        "agent/HOW-I-WORK.md",
        "agent/TOOLS.md",
        "person/ABOUT.md",
        "person/PEOPLE.md",
        "knowledge/RULES.md",
        "knowledge/index.md",
        "knowledge/log.md",
    ):
        p = ws / rel_file
        assert p.is_file(), f"missing starter file: {rel_file}"
        assert p.read_text(encoding="utf-8").strip(), f"empty starter file: {rel_file}"

    start_text = (ws / "START.md").read_text(encoding="utf-8")
    start_lines = start_text.splitlines()
    assert 5 <= len(start_lines) < 60, f"START.md must be under 60 lines, got {len(start_lines)}"
    for section in ("agent/", "person/", "knowledge/", "projects/", "notes/", "work/", "archive/"):
        assert section in start_text, f"START.md should map {section}"

    claude_lines = [ln for ln in (ws / "CLAUDE.md").read_text(encoding="utf-8").splitlines() if ln.strip()]
    agents_lines = [ln for ln in (ws / "AGENTS.md").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(claude_lines) == 1 and "START.md" in claude_lines[0]
    assert len(agents_lines) == 1 and "START.md" in agents_lines[0]


def test_reseed_and_second_create_app_never_overwrite_existing_files(tmp_path: Path, monkeypatch):
    ws = tmp_path / "workspace"
    monkeypatch.setenv("WORKSPACE_DIR", str(ws))

    from app.factory import create_app
    from app.files.workspace import ensure_workspace_seed

    # Pre-seed a customized START.md before the very first start
    ws.mkdir(parents=True)
    custom_start = "# My Own Start Map\nCustom owner instructions.\n"
    (ws / "START.md").write_text(custom_start, encoding="utf-8")

    res1 = ensure_workspace_seed(ws)
    assert res1["ok"] is True
    assert (ws / "START.md").read_text(encoding="utf-8") == custom_start
    assert (ws / "knowledge" / "RULES.md").is_file()

    # Customize additional files, including an intentionally empty file
    custom_index = "# Knowledge Index\n- [[acme-pricing]] — Acme prices (checked 2026-12-01)\n"
    custom_about = "# About\nPrefer short answers.\n"
    (ws / "knowledge" / "index.md").write_text(custom_index, encoding="utf-8")
    (ws / "person" / "ABOUT.md").write_text(custom_about, encoding="utf-8")
    (ws / "agent" / "TOOLS.md").write_text("", encoding="utf-8")

    # Re-run both direct seed and create_app()
    res2 = ensure_workspace_seed(ws)
    assert res2["ok"] is True
    assert res2["created_files"] == []
    create_app(config_override={"TESTING": True, "RATELIMIT_ENABLED": False})

    assert (ws / "START.md").read_text(encoding="utf-8") == custom_start
    assert (ws / "knowledge" / "index.md").read_text(encoding="utf-8") == custom_index
    assert (ws / "person" / "ABOUT.md").read_text(encoding="utf-8") == custom_about
    assert (ws / "agent" / "TOOLS.md").read_text(encoding="utf-8") == ""


def test_seed_is_nonfatal_when_root_cannot_be_created(tmp_path: Path):
    from app.files.workspace import ensure_workspace_seed

    blocker = tmp_path / "not-a-dir"
    blocker.write_text("file blocking dir", encoding="utf-8")
    res = ensure_workspace_seed(blocker)
    assert res["ok"] is False


def test_workspace_startup_block_names_start_md_and_respects_25000_budget(tmp_path: Path):
    from app.files.workspace import (
        WORKSPACE_STARTUP_BUDGET,
        measure_workspace_startup_chars,
        workspace_startup_block,
    )

    ws = tmp_path / "fresh-ws"
    block = workspace_startup_block(ws)
    assert (ws / "START.md").is_file()
    assert "START.md" in block
    assert "knowledge/index.md" in block
    assert "exceed" not in block.lower()

    total_ok, _ = measure_workspace_startup_chars(ws)
    assert 0 < total_ok <= WORKSPACE_STARTUP_BUDGET

    # Negative control: person/PEOPLE.md is NOT part of the 25,000-char startup budget
    (ws / "person" / "PEOPLE.md").write_text("p" * 30_000, encoding="utf-8")
    total_with_people, _ = measure_workspace_startup_chars(ws)
    assert total_with_people == total_ok
    assert "exceed" not in workspace_startup_block(ws).lower()

    # Exceed budget via person/ABOUT.md
    (ws / "person" / "ABOUT.md").write_text("a" * (WORKSPACE_STARTUP_BUDGET + 500), encoding="utf-8")
    total_over, _ = measure_workspace_startup_chars(ws)
    assert total_over > WORKSPACE_STARTUP_BUDGET

    over_block = workspace_startup_block(ws)
    assert "START.md" in over_block
    assert "exceed" in over_block.lower() or "over" in over_block.lower()
    assert "25,000" in over_block
    assert len(over_block) < 1000


def test_conversation_fallback_and_static_prompt_paths_name_start_md(tmp_path: Path, monkeypatch):
    ws = tmp_path / "conv-ws"
    monkeypatch.setenv("WORKSPACE_DIR", str(ws))

    import app.talk.conversation as conv

    # 1. Fallback prompt path names START.md and keeps degraded addendum last
    fb = conv._fallback_system_prompt()
    assert "START.md" in fb
    assert "DEGRADED-MODE NOTICE" in fb
    assert fb.index("START.md") < fb.index("DEGRADED-MODE NOTICE")
    assert (ws / "START.md").is_file()

    # 2. Main static_parts path in routes/conversation.py hooks workspace_startup_block
    captured: list[str] = []

    class _ScriptedGateway:
        def is_configured(self):
            return True

        def get(self, gateway_id=None):
            return None

        def stream_to_queue(self, event_queue, message, session_key, captured_actions=None, **kw):
            captured.append(message)
            event_queue.put({"type": "handshake", "ms": 1})
            event_queue.put({"type": "text_done", "response": "ok", "actions": []})

    monkeypatch.setattr(conv, "gateway_manager", _ScriptedGateway())
    monkeypatch.setattr(conv, "_connector_instructions", lambda: "")
    monkeypatch.setattr(conv, "_tts_generate_b64", lambda text, **kw: "QUJD")
    monkeypatch.setattr(conv, "save_conversation_turn", lambda **kw: None)
    monkeypatch.setattr(conv, "log_conversation", lambda *a, **kw: None)
    monkeypatch.setattr(conv, "log_metrics", lambda m: None)
    monkeypatch.setattr(conv, "_start_stream_offline_relay", lambda **kw: None)

    from app.factory import create_app

    app, _ = create_app(config_override={"TESTING": True, "RATELIMIT_ENABLED": False})
    if "conversation" not in app.blueprints:
        app.register_blueprint(conv.conversation_bp)

    resp = app.test_client().post(
        "/api/conversation?stream=1",
        json={"message": "hello", "session_id": "test-ws-start-1", "tts_provider": "groq"},
    )
    resp.get_data(as_text=True)
    resp.close()
    assert resp.status_code == 200
    assert captured, "scripted gateway did not receive the assembled message"
    assert "START.md" in captured[0]
    assert "25,000" in captured[0]


def test_jamflow_knowledge_check_catches_issues_preserves_canvas_and_writes_checklist(tmp_path: Path):
    bmod = _load_jamflow_board()
    from app.files.workspace import ensure_workspace_seed

    rt = tmp_path / "rt"
    canvas = rt / "canvas-pages"
    canvas.mkdir(parents=True)
    (canvas / "a.html").write_text('<a href="b.html">b</a> <a href="/pages/gone.html">g</a>', encoding="utf-8")
    (canvas / "b.html").write_text('<a href="./a.html">a</a>', encoding="utf-8")

    ws = tmp_path / "workspace"
    ensure_workspace_seed(ws)

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pages = ws / "knowledge" / "pages"
    (ws / "knowledge" / "sources" / "price-sheet.txt").write_text("Widget: $10\n", encoding="utf-8")

    # Good page
    (pages / "pricing.md").write_text(
        f"---\nabout: Widget pricing\nsources: sources/price-sheet.txt\nchecked: {today_str}\nsure: yes\n---\n\n"
        "See [[legacy-notes|Legacy]] for history.\n",
        encoding="utf-8",
    )
    # Stale page with dead [[missing-page]] link
    (pages / "legacy-notes.md").write_text(
        "---\nabout: Legacy notes\nsources: sources/price-sheet.txt\nchecked: 2020-01-01\nsure: likely\n---\n\n"
        "Broken reference to [[missing-page|Missing]].\n",
        encoding="utf-8",
    )
    # Unindexed + unsourced page
    (pages / "orphan-topic.md").write_text(
        f"---\nabout: Orphan topic\nchecked: {today_str}\nsure: guess\n---\n\nNo sources header here.\n",
        encoding="utf-8",
    )
    # Symlink negative control (must be ignored, never followed)
    outside = tmp_path / "outside.md"
    outside.write_text("checked: 1999-01-01\n[[outside-dead]]\n", encoding="utf-8")
    (pages / "symlinked.md").symlink_to(outside)

    # Index references pricing and legacy-notes, omits orphan-topic
    (ws / "knowledge" / "index.md").write_text(
        "# Knowledge index\n"
        f"- [[pricing]] — Widget pricing (checked {today_str})\n"
        "- [Legacy notes](pages/legacy-notes.md) — Legacy notes (checked 2020-01-01)\n",
        encoding="utf-8",
    )
    # Push startup files over the 25,000-character budget
    (ws / "person" / "ABOUT.md").write_text("x" * 25_500, encoding="utf-8")

    board = bmod.JamFlowBoard(
        runtime_dir=rt,
        plugins_dir=tmp_path / "plugins",
        canvas_dir=canvas,
        workspace_dir=ws,
    )
    out = board.run_helper("knowledge-check")
    assert out["ok"] is True
    reason = out["record"]["reason"]

    # Canvas HTML dead link check preserved
    assert "a.html -> gone.html" in reason
    # Knowledge counts reported
    assert "1 stale" in reason
    assert "1 dead wiki link" in reason
    assert "1 missing from index" in reason
    assert "1 unsourced" in reason
    assert "over budget" in reason
    # Symlink was ignored
    assert "outside-dead" not in reason
    assert "symlinked.md" not in reason

    checklist = ws / "knowledge" / "check-list.md"
    assert checklist.is_file()
    cl_text = checklist.read_text(encoding="utf-8")
    assert "legacy-notes.md" in cl_text
    assert "missing-page" in cl_text
    assert "orphan-topic.md" in cl_text
    assert "25,000" in cl_text or "25000" in cl_text
    assert "outside-dead" not in cl_text

    # Fix all issues -> clean pass (positive control)
    (canvas / "gone.html").write_text("<p>here</p>", encoding="utf-8")
    (pages / "legacy-notes.md").write_text(
        f"---\nabout: Legacy notes\nsources: sources/price-sheet.txt\nchecked: {today_str}\nsure: yes\n---\n\n"
        "Links to [[pricing]].\n",
        encoding="utf-8",
    )
    (pages / "orphan-topic.md").write_text(
        f"---\nabout: Orphan topic\nsources: sources/price-sheet.txt\nchecked: {today_str}\nsure: yes\n---\n\n"
        "Now sourced.\n",
        encoding="utf-8",
    )
    (ws / "knowledge" / "index.md").write_text(
        "# Knowledge index\n"
        f"- [[pricing]] — Widget pricing (checked {today_str})\n"
        f"- [[legacy-notes]] — Legacy notes (checked {today_str})\n"
        f"- [[orphan-topic]] — Orphan topic (checked {today_str})\n",
        encoding="utf-8",
    )
    (ws / "person" / "ABOUT.md").write_text("# About\nShort profile.\n", encoding="utf-8")

    out_clean = board.run_helper("knowledge-check")
    assert out_clean["ok"] is True
    reason_clean = out_clean["record"]["reason"]
    assert "no dead links" in reason_clean
    assert "knowledge: 3 page(s), ok" in reason_clean
    cl_clean = checklist.read_text(encoding="utf-8")
    assert "No issues found" in cl_clean
