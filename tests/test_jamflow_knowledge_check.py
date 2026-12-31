"""Tests for the daily knowledge check helper (JamFlow).

The helper reads workspace/knowledge without a model or network, writes
knowledge/to-do.md, finds each kind of fault, stays quiet on a second run on
the same day, reports an unreadable folder as a failure, and never changes the
person's own page.
"""
from __future__ import annotations

import importlib.util
import os
import re
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

PLUGIN_DIR = ROOT / "plugins" / "jamflow"
TODAY = "2026-12-31"
NOW = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc).timestamp()


def _load_kc_module():
    spec = importlib.util.spec_from_file_location(
        "test_jf_knowledge_check", str(PLUGIN_DIR / "knowledge_check.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_board_module():
    spec = importlib.util.spec_from_file_location("test_jf_kc_board", str(PLUGIN_DIR / "board.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _page_text(about: str, sources: str | None, checked: str | None, body: str = "") -> str:
    lines = ["---", f"about: {about}"]
    if sources is not None:
        lines.append(f"sources: {sources}")
    if checked is not None:
        lines.append(f"checked: {checked}")
    lines.extend(["sure: yes", "---", "", body or "A small fact."])
    return "\n".join(lines) + "\n"


def _write_page(ws: Path, name: str, text: str) -> Path:
    path = ws / "knowledge" / "pages" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_clean_wiki(ws: Path, page: str = "alpha") -> None:
    (ws / "knowledge" / "pages").mkdir(parents=True, exist_ok=True)
    _write_page(ws, f"{page}.md", _page_text(f"About {page}", "sources/note.txt", TODAY))
    (ws / "knowledge" / "index.md").write_text(
        f"# Index\n\n- [[{page}]] - about {page}\n", encoding="utf-8"
    )
    (ws / "person").mkdir(parents=True, exist_ok=True)
    (ws / "person" / "ABOUT.md").write_text("The person's own page.\n", encoding="utf-8")
    (ws / "START.md").write_text("Start here.\n", encoding="utf-8")


def _ctx(tmp_path: Path):
    ws = tmp_path / "workspace"
    rt = tmp_path / "runtime"
    ws.mkdir(parents=True, exist_ok=True)
    rt.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    return {
        "workspace_dir": ws,
        "runtime_dir": rt,
        "log": logs.append,
        "logs": logs,
        "notify": lambda text: True,
        "ask": lambda text, limit_seconds=30.0: "",
    }


def test_stale_and_missing_checked_dates_are_found(tmp_path: Path):
    kc = _load_kc_module()
    ws = tmp_path / "ws"
    _write_clean_wiki(ws)
    _write_page(ws, "old.md", _page_text("Old page", "sources/old.txt", "2026-10-01"))
    _write_page(ws, "nodate.md", _page_text("No date page", "sources/n.txt", None))
    (ws / "knowledge" / "index.md").write_text(
        "# Index\n\n- [[alpha]]\n- [[old]]\n- [[nodate]]\n", encoding="utf-8"
    )
    result = kc.check_workspace(ws, now=NOW)
    assert any(i.startswith("stale page: pages/old.md") for i in result.issues)
    assert any(i.startswith("missing checked date: pages/nodate.md") for i in result.issues)
    assert result.errors == []


def test_dead_wiki_link_is_found(tmp_path: Path):
    kc = _load_kc_module()
    ws = tmp_path / "ws"
    _write_clean_wiki(ws)
    _write_page(
        ws,
        "alpha.md",
        _page_text("About alpha", "sources/note.txt", TODAY, "See [[nowhere]] for more."),
    )
    result = kc.check_workspace(ws, now=NOW)
    assert "dead link: pages/alpha.md -> [[nowhere]]" in result.issues


def test_page_missing_in_index_and_index_line_without_page_are_found(tmp_path: Path):
    kc = _load_kc_module()
    ws = tmp_path / "ws"
    _write_clean_wiki(ws)
    _write_page(ws, "beta.md", _page_text("Beta page", "sources/b.txt", TODAY))
    (ws / "knowledge" / "index.md").write_text(
        "# Index\n\n- [[alpha]]\n- [[ghost]]\n", encoding="utf-8"
    )
    result = kc.check_workspace(ws, now=NOW)
    assert "page missing in index.md: pages/beta.md" in result.issues
    assert "index line without a page: [[ghost]]" in result.issues


def test_page_without_sources_is_found(tmp_path: Path):
    kc = _load_kc_module()
    ws = tmp_path / "ws"
    _write_clean_wiki(ws)
    _write_page(ws, "empty-src.md", _page_text("Empty source", "[]", TODAY))
    _write_page(ws, "no-src.md", _page_text("No source", None, TODAY))
    (ws / "knowledge" / "index.md").write_text(
        "# Index\n\n- [[alpha]]\n- [[empty-src]]\n- [[no-src]]\n", encoding="utf-8"
    )
    result = kc.check_workspace(ws, now=NOW)
    assert "no sources: pages/empty-src.md" in result.issues
    assert "no sources: pages/no-src.md" in result.issues


def test_duplicate_about_ignores_case_and_punctuation(tmp_path: Path):
    kc = _load_kc_module()
    ws = tmp_path / "ws"
    _write_clean_wiki(ws)
    _write_page(ws, "one.md", _page_text("General, Co.", "sources/1.txt", TODAY))
    _write_page(ws, "two.md", _page_text("  general   co ", "sources/2.txt", TODAY))
    (ws / "knowledge" / "index.md").write_text(
        "# Index\n\n- [[alpha]]\n- [[one]]\n- [[two]]\n", encoding="utf-8"
    )
    result = kc.check_workspace(ws, now=NOW)
    dup = [i for i in result.issues if i.startswith("duplicate about:")]
    assert len(dup) == 1
    assert "pages/one.md" in dup[0] and "pages/two.md" in dup[0]
    assert "(general co)" in dup[0]


def test_startup_budget_counts_start_agent_about_and_index(tmp_path: Path):
    kc = _load_kc_module()
    ws = tmp_path / "ws"
    _write_clean_wiki(ws)
    (ws / "agent").mkdir(parents=True, exist_ok=True)
    (ws / "START.md").write_text("s" * 13000, encoding="utf-8")
    (ws / "agent" / "notes.md").write_text("a" * 5000, encoding="utf-8")
    (ws / "person" / "ABOUT.md").write_text("p" * 5000, encoding="utf-8")
    (ws / "knowledge" / "index.md").write_text(
        "- [[alpha]]\n" + ("i" * 3000), encoding="utf-8"
    )
    result = kc.check_workspace(ws, now=NOW)
    assert result.startup_chars >= 26000
    budget = [i for i in result.issues if i.startswith("startup budget:")]
    assert len(budget) == 1
    assert "25000" in budget[0] and "over by" in budget[0]


def test_page_over_200kb_is_listed_too_big_and_not_read(tmp_path: Path):
    kc = _load_kc_module()
    ws = tmp_path / "ws"
    _write_clean_wiki(ws)
    big = ws / "knowledge" / "pages" / "huge.md"
    # No frontmatter at all: if it were read it would also be reported missing
    # checked, missing sources and missing from about handling.
    big.write_text("x" * (200 * 1024 + 10), encoding="utf-8")
    (ws / "knowledge" / "index.md").write_text(
        "# Index\n\n- [[alpha]]\n- [[huge]]\n", encoding="utf-8"
    )
    result = kc.check_workspace(ws, now=NOW)
    assert "too big: pages/huge.md ({} bytes, over 200 KB), not read".format(
        200 * 1024 + 10
    ) in result.issues
    assert not any("huge.md" in i and "checked" in i for i in result.issues)
    assert not any("no sources: pages/huge.md" in i for i in result.issues)
    assert result.pages == 2


def test_clean_wiki_gives_an_empty_list_with_the_date(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    _write_clean_wiki(ctx["workspace_dir"])
    result = kc.check_workspace(ctx["workspace_dir"], now=NOW)
    assert result.issues == []
    assert result.errors == []
    assert result.date == TODAY
    assert result.pages == 1
    ok, reason = kc.run(ctx, now=NOW)
    assert ok is True
    assert TODAY in reason
    todo = (ctx["workspace_dir"] / "knowledge" / "to-do.md").read_text(encoding="utf-8")
    assert TODAY in todo
    assert "no problems found" in todo


def test_empty_wiki_says_no_pages_yet_not_all_good(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    (ctx["workspace_dir"] / "knowledge").mkdir(parents=True, exist_ok=True)
    result = kc.check_workspace(ctx["workspace_dir"], now=NOW)
    assert result.empty is True
    assert "no pages yet" in result.issues
    ok, reason = kc.run(ctx, now=NOW)
    assert ok is True
    assert "no pages yet" in reason
    assert "all good" not in reason.lower()
    todo = (ctx["workspace_dir"] / "knowledge" / "to-do.md").read_text(encoding="utf-8")
    assert "no pages yet" in todo
    assert "all good" not in todo.lower()


def test_unreadable_folder_is_not_an_all_clear(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    _write_clean_wiki(ctx["workspace_dir"])
    pages_dir = ctx["workspace_dir"] / "knowledge" / "pages"
    old_mode = stat.S_IMODE(pages_dir.stat().st_mode)
    pages_dir.chmod(0)
    try:
        result = kc.check_workspace(ctx["workspace_dir"], now=NOW)
        assert result.errors
        assert "could not be read" in result.errors[0]
        ok, reason = kc.run(ctx, now=NOW)
        assert ok is False
        assert "could not be read" in reason
        assert not (ctx["workspace_dir"] / "knowledge" / "to-do.md").exists()
        assert not (ctx["runtime_dir"] / "jamflow" / "knowledge-check-state.json").exists()
    finally:
        pages_dir.chmod(old_mode)


def test_unreadable_folder_says_so_on_the_board_card(tmp_path: Path):
    bmod = _load_board_module()
    rt = tmp_path / "rt"
    canvas = rt / "canvas-pages"
    canvas.mkdir(parents=True, exist_ok=True)
    plugins = tmp_path / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    board = bmod.JamFlowBoard(runtime_dir=rt, plugins_dir=plugins, canvas_dir=canvas)
    _write_clean_wiki(board.workspace_dir)
    pages_dir = board.workspace_dir / "knowledge" / "pages"
    old_mode = stat.S_IMODE(pages_dir.stat().st_mode)
    pages_dir.chmod(0)
    try:
        out = board.run_helper("knowledge-daily-check")
        assert out["ok"] is False
        assert out["record"]["status"] == "failed"
        assert "could not be read" in out["record"]["reason"]
    finally:
        pages_dir.chmod(old_mode)


def test_second_run_on_the_same_day_does_nothing(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    _write_clean_wiki(ctx["workspace_dir"])
    ok, first = kc.run(ctx, now=NOW)
    assert ok is True
    todo = ctx["workspace_dir"] / "knowledge" / "to-do.md"
    before = todo.read_bytes()
    before_mtime = todo.stat().st_mtime_ns

    # The wiki changes the same day; the helper must not run again until tomorrow.
    _write_page(
        ctx["workspace_dir"], "alpha.md",
        _page_text("About alpha", "sources/note.txt", "2020-01-01"),
    )
    ok, second = kc.run(ctx, now=NOW + 3600)
    assert ok is True
    assert "already checked today" in second
    assert todo.read_bytes() == before
    assert todo.stat().st_mtime_ns == before_mtime
    state = (ctx["runtime_dir"] / "jamflow" / "knowledge-check-state.json").read_text(
        encoding="utf-8"
    )
    assert TODAY in state


def test_to_do_has_newest_date_on_top_and_keeps_old_section(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    _write_clean_wiki(ctx["workspace_dir"])
    day1 = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc).timestamp()
    ok, _ = kc.run(ctx, now=day1)
    assert ok is True
    _write_page(
        ctx["workspace_dir"], "alpha.md",
        _page_text("About alpha", "sources/note.txt", "2020-01-01"),
    )
    ok, _ = kc.run(ctx, now=NOW)
    assert ok is True
    todo = (ctx["workspace_dir"] / "knowledge" / "to-do.md").read_text(encoding="utf-8")
    assert "## 2026-12-31" in todo and "## 2026-12-30" in todo
    assert todo.index("## 2026-12-31") < todo.index("## 2026-12-30")
    assert "stale page: pages/alpha.md" in todo


def test_to_do_is_at_most_40_lines_and_says_how_many_more(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    _write_clean_wiki(ctx["workspace_dir"])
    links = " ".join(f"[[missing-{n}]]" for n in range(50))
    _write_page(
        ctx["workspace_dir"], "alpha.md",
        _page_text("About alpha", "sources/note.txt", TODAY, links),
    )
    ok, reason = kc.run(ctx, now=NOW)
    assert ok is True
    assert "50 issue(s)" in reason
    todo = (ctx["workspace_dir"] / "knowledge" / "to-do.md").read_text(encoding="utf-8")
    lines = todo.splitlines()
    assert len(lines) <= 40
    assert len(lines) == 40
    m = re.search(r"- \.\.\. and (\d+) more$", lines[-1])
    assert m is not None
    assert int(m.group(1)) == 13
    assert sum(1 for line in lines if line.startswith("- dead link:")) == 37


def test_person_page_is_byte_for_byte_the_same_after_the_run(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    _write_clean_wiki(ctx["workspace_dir"])
    about = ctx["workspace_dir"] / "person" / "ABOUT.md"
    before = about.read_bytes()
    paths_before = {
        p.relative_to(ctx["workspace_dir"]).as_posix()
        for p in ctx["workspace_dir"].rglob("*")
    }
    ok, _ = kc.run(ctx, now=NOW)
    assert ok is True
    assert about.read_bytes() == before
    paths_after = {
        p.relative_to(ctx["workspace_dir"]).as_posix()
        for p in ctx["workspace_dir"].rglob("*")
    }
    assert paths_after - paths_before == {"knowledge/to-do.md"}


def test_symlink_page_is_not_followed_out_of_the_workspace(tmp_path: Path):
    kc = _load_kc_module()
    ctx = _ctx(tmp_path)
    _write_clean_wiki(ctx["workspace_dir"])
    outside = tmp_path / "outside.md"
    outside.write_text(
        _page_text("Outside page", None, "2020-01-01", "[[elsewhere]]"), encoding="utf-8"
    )
    before = outside.read_bytes()
    os.symlink(outside, ctx["workspace_dir"] / "knowledge" / "pages" / "linked.md")
    result = kc.check_workspace(ctx["workspace_dir"], now=NOW)
    assert result.pages == 1
    assert not any("linked.md" in i for i in result.issues)
    assert outside.read_bytes() == before


def test_helper_is_registered_and_uses_the_board_switch(tmp_path: Path):
    bmod = _load_board_module()
    rt = tmp_path / "rt"
    canvas = rt / "canvas-pages"
    canvas.mkdir(parents=True, exist_ok=True)
    plugins = tmp_path / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    board = bmod.JamFlowBoard(runtime_dir=rt, plugins_dir=plugins, canvas_dir=canvas)
    helpers = {h["id"]: h for h in board._all_helpers()}
    assert "knowledge-daily-check" in helpers
    assert helpers["knowledge-daily-check"]["model"] == "none"
    assert "knowledge-daily-check" in board._helper_runners
    _write_clean_wiki(board.workspace_dir)
    out = board.run_helper("knowledge-daily-check")
    assert out["ok"] is True
    assert out["record"]["status"] == "ok"
    assert (board.workspace_dir / "knowledge" / "to-do.md").is_file()

    board.set_helper_state("knowledge-daily-check", switched_off=True)
    standing = board.status_only()["standing"]["helper:knowledge-daily-check"]
    assert standing["helper_state"] == "switched_off"


def test_linked_or_too_big_index_is_reported_and_does_not_crash(tmp_path: Path):
    mod = _load_kc_module()
    ctx = _ctx(tmp_path)
    ws = ctx["workspace_dir"]
    _write_clean_wiki(ws)
    index = ws / "knowledge" / "index.md"
    outside = tmp_path / "outside.md"
    outside.write_text("[[alpha]]", encoding="utf-8")
    index.rename(tmp_path / "old-index.md")
    os.symlink(outside, index)
    linked = mod.check_workspace(ws, now=NOW)
    assert any("page missing in index.md: pages/alpha.md" in i for i in linked.issues)

    index.rename(tmp_path / "old-link.md")
    index.write_bytes(b"x" * (mod._READ_MAX_BYTES + 1))
    big = mod.check_workspace(ws, now=NOW)
    assert any("index.md is too large" in e for e in big.errors)
