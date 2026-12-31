"""Daily check of the workspace knowledge folder (JamFlow).

No model and no network. Once a day this helper reads ``knowledge/`` in the
workspace through ``app.files.safe_open`` and writes a short, dated to-do list
to ``knowledge/to-do.md``. It looks for pages that are stale or have no checked
date, dead ``[[links]]``, pages missing from ``index.md``, index entries whose
page is missing, pages without sources, pages with the same ``about`` line,
pages over 200 KB, and startup files over the 25,000 character limit.

A second run on the same day does nothing. The date of the last finished run
is kept in ``runtime/jamflow/knowledge-check-state.json``. An unreadable
folder is reported as a failed run and no to-do list is written.
"""
from __future__ import annotations

import errno
import json
import os
import re
import stat
import time
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from app.files.safe_open import (
    UnsafePath,
    atomic_write_beneath,
    open_beneath,
    read_beneath,
    scandir_beneath,
)

STALE_DAYS = 60
MAX_PAGE_BYTES = 200 * 1024
STARTUP_BUDGET_CHARS = 25_000
MAX_TODO_LINES = 40
_READ_MAX_BYTES = 2 * 1024 * 1024

TO_DO_REL = "knowledge/to-do.md"
STATE_REL = "jamflow/knowledge-check-state.json"

WIKI_LINK = re.compile(r"\[\[([^\]|\n#]+?)(?:#[^\]|\n]*)?(?:\|[^\]\n]*)?\]\]")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FENCE_RE = re.compile(r"```.*?```", re.S)
_EMPTY_SOURCE_VALUES = frozenset({"", "[]", "none", "null", "n/a", "-"})
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class CheckResult:
    def __init__(self, date: str, issues: list[str] | None = None, pages: int = 0,
                 startup_chars: int = 0, empty: bool = False, errors: list[str] | None = None):
        self.date = date
        self.issues = [] if issues is None else issues
        self.pages = pages
        self.startup_chars = startup_chars
        self.empty = empty
        self.errors = [] if errors is None else errors


def _one_line(value: Any) -> str:
    return " ".join(str(value if value is not None else "").splitlines()).strip()


def _day(now: float | None = None) -> date:
    now_ts = time.time() if now is None else float(now)
    return datetime.fromtimestamp(now_ts, tz=timezone.utc).date()


def _norm_wiki_name(name: str) -> str:
    s = name.strip()
    if s.lower().endswith(".md"):
        s = s[:-3]
    return re.sub(r"[\s_]+", "-", s.lower()).strip("-")


def _parse_headers(text: str) -> dict[str, str]:
    lines = text.splitlines()
    block: list[str] = []
    if lines and lines[0].strip() == "---":
        for ln in lines[1:60]:
            if ln.strip() == "---":
                break
            block.append(ln)
    else:
        seen_key = False
        for ln in lines[:25]:
            s = ln.strip()
            if not s:
                if seen_key:
                    break
                continue
            if s.startswith("#"):
                continue
            if ":" in s or (seen_key and s.startswith("-")):
                block.append(ln)
                if ":" in s:
                    seen_key = True
            elif seen_key:
                break

    headers: dict[str, str] = {}
    current_key: str | None = None
    for ln in block:
        s = ln.strip()
        if s.startswith("-") and current_key:
            item = s[1:].strip().strip("\"'")
            if item:
                headers[current_key] = f"{headers[current_key]}, {item}" if headers[current_key] else item
            continue
        m = re.match(r"^(about|sources|checked|sure)\s*:\s*(.*)$", s, re.I)
        if m:
            current_key = m.group(1).lower()
            val = m.group(2).strip().strip("\"'")
            headers[current_key] = val
        else:
            current_key = None
    return headers


def _has_sources(raw: str) -> bool:
    value = (raw or "").strip()
    if value.lower() in _EMPTY_SOURCE_VALUES:
        return False
    if re.fullmatch(r"\[\s*\]", value):
        return False
    return bool(value)


def _norm_about(raw: str) -> str:
    text = unicodedata.normalize("NFKC", raw).lower()
    out: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat.startswith("P") or cat.startswith("S"):
            out.append(" ")
        else:
            out.append(ch)
    return " ".join("".join(out).split())


def _startup_char_count(root: Path, errors: list[str]) -> int:
    rels = ["START.md"]
    try:
        entries = scandir_beneath(root, "agent")
    except FileNotFoundError:
        entries = []
    except (OSError, UnsafePath) as exc:
        errors.append(f"agent folder could not be read: {_one_line(exc)}")
        entries = []
    for name, st in sorted(entries, key=lambda item: item[0].lower()):
        if name.endswith(".md") and stat.S_ISREG(st.st_mode):
            rels.append(f"agent/{name}")
    rels.extend(("person/ABOUT.md", "knowledge/index.md"))

    total = 0
    for rel in rels:
        try:
            raw = read_beneath(root, rel, max_bytes=_READ_MAX_BYTES)
            total += len(raw.decode("utf-8", errors="replace"))
        except FileNotFoundError:
            continue
        except UnsafePath as exc:
            if exc.errno == errno.EFBIG:
                try:
                    fd = open_beneath(root, rel)
                    try:
                        total += int(os.fstat(fd).st_size)
                    finally:
                        os.close(fd)
                except (OSError, UnsafePath):
                    total += _READ_MAX_BYTES + 1
            # A symlink is skipped: never follow a link out of the workspace.
            continue
        except OSError as exc:
            errors.append(f"{rel} could not be read: {_one_line(exc)}")
    return total


def _index_references(index_text: str, known_stems: set[str]) -> tuple[set[str], list[str]]:
    """Return indexed page stems and index entries whose page is missing."""
    indexed: set[str] = set()
    missing: list[str] = []
    seen_missing: set[str] = set()
    for target in WIKI_LINK.findall(index_text):
        stem = _norm_wiki_name(target)
        if not stem:
            continue
        indexed.add(stem)
        missing_key = f"[[{target.strip()}]]"
        if stem not in known_stems and missing_key not in seen_missing:
            seen_missing.add(missing_key)
            missing.append(missing_key)
    # Markdown links in the index are also page references when they point at
    # a .md file or into pages/.
    for raw in MD_LINK.findall(index_text):
        target = raw.split("#", 1)[0].split("?", 1)[0].strip()
        if not target:
            continue
        low = target.lower()
        if low.startswith(("http://", "https://", "mailto:", "tel:", "data:")):
            continue
        path = unquote(target).lstrip("/")
        if not (low.endswith(".md") or path.startswith("pages/") or "/pages/" in f"/{path}"):
            continue
        base = path.rsplit("/", 1)[-1]
        stem = _norm_wiki_name(base)
        if not stem:
            continue
        indexed.add(stem)
        if stem not in known_stems and target not in seen_missing:
            seen_missing.add(target)
            missing.append(target)
    return indexed, missing


def check_workspace(workspace_dir: str | os.PathLike[str], now: float | None = None) -> CheckResult:
    """Read knowledge/ and return what needs attention. Never follows links out."""
    root = Path(workspace_dir)
    today = _day(now)
    day_s = today.isoformat()
    result = CheckResult(date=day_s)

    # The knowledge folder itself must be readable. A missing folder is an
    # empty wiki, not an unreadable one.
    try:
        scandir_beneath(root, "knowledge")
    except FileNotFoundError:
        pass
    except (OSError, UnsafePath) as exc:
        result.errors.append(f"knowledge folder could not be read: {_one_line(exc)}")
        return result

    try:
        entries = scandir_beneath(root, "knowledge/pages")
    except FileNotFoundError:
        entries = []
    except (OSError, UnsafePath) as exc:
        result.errors.append(f"knowledge/pages folder could not be read: {_one_line(exc)}")
        return result

    index_text = ""
    try:
        index_text = read_beneath(root, "knowledge/index.md", max_bytes=_READ_MAX_BYTES).decode(
            "utf-8", errors="replace"
        )
    except FileNotFoundError:
        pass
    except UnsafePath as exc:
        if exc.errno == errno.EFBIG:
            result.errors.append("knowledge/index.md is too large to read")
        # A link is skipped, never followed.
    except OSError as exc:
        result.errors.append(f"knowledge/index.md could not be read: {_one_line(exc)}")

    page_names: list[str] = []
    page_texts: dict[str, str] = {}
    too_big: list[str] = []
    for name, st in sorted(entries, key=lambda item: item[0].lower()):
        if not name.endswith(".md") or not stat.S_ISREG(st.st_mode):
            continue
        page_names.append(name)
        rel = f"knowledge/pages/{name}"
        if st.st_size > MAX_PAGE_BYTES:
            too_big.append(name)
            result.issues.append(
                f"too big: pages/{name} ({st.st_size} bytes, over 200 KB), not read"
            )
            continue
        try:
            text = read_beneath(root, rel, max_bytes=MAX_PAGE_BYTES + 1).decode("utf-8", errors="replace")
        except FileNotFoundError:
            continue
        except UnsafePath as exc:
            if exc.errno == errno.EFBIG:
                too_big.append(name)
                result.issues.append(f"too big: pages/{name} (over 200 KB), not read")
            continue
        except OSError as exc:
            result.errors.append(f"{rel} could not be read: {_one_line(exc)}")
            continue
        page_texts[name] = text

    result.pages = len(page_names)
    if not page_names:
        result.empty = True

    known_stems = {_norm_wiki_name(name) for name in page_names}
    by_about: dict[str, list[str]] = {}
    for name in page_names:
        if name in too_big or name not in page_texts:
            continue
        text = page_texts[name]
        headers = _parse_headers(text)
        checked_raw = headers.get("checked", "").strip()
        if not checked_raw:
            result.issues.append(f"missing checked date: pages/{name}")
        else:
            try:
                checked = date.fromisoformat(checked_raw[:10])
            except ValueError:
                result.issues.append(f"stale page: pages/{name} checked date is unreadable ({checked_raw})")
            else:
                age = (today - checked).days
                if age > STALE_DAYS:
                    result.issues.append(
                        f"stale page: pages/{name} checked {checked.isoformat()} ({age} days old)"
                    )
        if not _has_sources(headers.get("sources", "")):
            result.issues.append(f"no sources: pages/{name}")
        about = _norm_about(headers.get("about", ""))
        if about:
            by_about.setdefault(about, []).append(name)

        body = FENCE_RE.sub("", text)
        for target in sorted({t.strip() for t in WIKI_LINK.findall(body) if t.strip()}):
            stem = _norm_wiki_name(target)
            if stem and stem not in known_stems:
                result.issues.append(f"dead link: pages/{name} -> [[{target}]]")

    for about, names in sorted(by_about.items()):
        if len(names) > 1:
            listed = ", ".join(f"pages/{n}" for n in sorted(names))
            result.issues.append(f"duplicate about: {listed} ({about})")

    # Index checks.
    if index_text:
        indexed, missing_index = _index_references(index_text, known_stems)
        for item in missing_index:
            result.issues.append(f"index line without a page: {item}")
        for name in page_names:
            stem = _norm_wiki_name(name)
            if stem in indexed:
                continue
            if re.search(rf"(?<![A-Za-z0-9_/-]){re.escape(name)}(?![A-Za-z0-9_-])", index_text):
                continue
            result.issues.append(f"page missing in index.md: pages/{name}")
    else:
        for name in page_names:
            result.issues.append(f"page missing in index.md: pages/{name}")

    result.startup_chars = _startup_char_count(root, result.errors)
    if result.startup_chars > STARTUP_BUDGET_CHARS:
        result.issues.append(
            f"startup budget: {result.startup_chars} / {STARTUP_BUDGET_CHARS} characters"
            f" (over by {result.startup_chars - STARTUP_BUDGET_CHARS})"
        )

    if result.empty:
        result.issues.insert(0, "no pages yet")
    return result


def _read_existing_todo(root: Path) -> dict[str, list[str]]:
    try:
        text = read_beneath(root, TO_DO_REL, max_bytes=_READ_MAX_BYTES).decode("utf-8", errors="replace")
    except (OSError, UnsafePath):
        return {}
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            candidate = line[3:].strip()
            if _DATE_RE.match(candidate):
                current = candidate
                sections.setdefault(current, [])
            else:
                current = None
        elif current and line.startswith("- "):
            if line.startswith("- ... and "):
                continue
            sections[current].append(line)
    return sections


def _build_todo(existing: dict[str, list[str]], day_s: str, entries: list[str]) -> str:
    history = {d: list(lines) for d, lines in existing.items() if d != day_s}
    history[day_s] = [f"- {_one_line(item)}" for item in entries]
    ordered = sorted(history.items(), key=lambda kv: kv[0], reverse=True)

    flat: list[tuple[str, str]] = []
    for d, lines in ordered:
        for line in lines:
            flat.append((d, line))

    lines = ["# Knowledge to-do"]
    if not flat:
        return "\n".join(lines) + "\n"

    full: list[str] = list(lines)
    current_date: str | None = None
    for d, line in flat:
        if d != current_date:
            full.append(f"## {d}")
            current_date = d
        full.append(line)
    if len(full) <= MAX_TODO_LINES:
        return "\n".join(full) + "\n"

    # Too long: keep the newest entries and say how many are left out.
    body_limit = MAX_TODO_LINES - 1  # room for the "and N more" line
    shown = 0
    current_date = None
    for d, line in flat:
        extra = 1 + (1 if d != current_date else 0)
        if len(lines) + extra > body_limit:
            break
        if d != current_date:
            lines.append(f"## {d}")
            current_date = d
        lines.append(line)
        shown += 1
    omitted = len(flat) - shown
    lines.append(f"- ... and {omitted} more")
    return "\n".join(lines[:MAX_TODO_LINES]) + "\n"


def _load_state(runtime_dir: Path) -> tuple[dict[str, Any], str]:
    try:
        raw = read_beneath(runtime_dir, STATE_REL, max_bytes=64 * 1024).decode("utf-8")
    except FileNotFoundError:
        return {}, ""
    except (OSError, UnsafePath) as exc:
        return {}, f"knowledge-check-state.json could not be read: {_one_line(exc)}"
    try:
        data = json.loads(raw)
    except ValueError:
        return {}, "knowledge-check-state.json could not be read: not JSON"
    if not isinstance(data, dict):
        return {}, "knowledge-check-state.json could not be read: not a JSON object"
    return data, ""


def _save_state(runtime_dir: Path, day_s: str, result: CheckResult) -> None:
    payload = {
        "last_run_date": day_s,
        "pages": result.pages,
        "issues": len([i for i in result.issues if i != "no pages yet"]),
        "empty": result.empty,
    }
    atomic_write_beneath(
        runtime_dir,
        STATE_REL,
        (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        create_dirs=True,
        fsync=True,
    )


def run(ctx: Any, now: float | None = None) -> tuple[bool, str]:
    """Run the daily knowledge check once per UTC day; write knowledge/to-do.md."""
    now_ts = time.time() if now is None else float(now)
    today = _day(now_ts)
    day_s = today.isoformat()
    workspace_dir = Path(ctx["workspace_dir"])
    runtime_dir = Path(ctx["runtime_dir"])
    log = ctx.get("log")

    state, state_error = _load_state(runtime_dir)
    if state_error:
        if callable(log):
            log(state_error)
        return False, state_error
    if state.get("last_run_date") == day_s:
        return True, f"already checked today ({day_s})"

    result = check_workspace(workspace_dir, now=now_ts)
    if result.errors:
        reason = "; ".join(result.errors)
        if callable(log):
            log(f"could not check knowledge: {reason}")
        return False, f"knowledge could not be checked: {reason}"

    existing = _read_existing_todo(workspace_dir)
    if result.empty:
        entries = ["no pages yet"]
    elif result.issues:
        entries = list(result.issues)
    else:
        entries = ["no problems found"]
    todo_text = _build_todo(existing, day_s, entries)

    try:
        atomic_write_beneath(
            workspace_dir,
            TO_DO_REL,
            todo_text.encode("utf-8"),
            create_dirs=True,
            fsync=True,
        )
    except (OSError, UnsafePath) as exc:
        reason = f"knowledge/to-do.md could not be written: {_one_line(exc)}"
        if callable(log):
            log(reason)
        return False, reason

    try:
        _save_state(runtime_dir, day_s, result)
    except (OSError, UnsafePath) as exc:
        reason = f"knowledge-check-state.json could not be written: {_one_line(exc)}"
        if callable(log):
            log(reason)
        return False, reason

    if callable(log):
        log(day_s + ": " + ("no pages yet" if result.empty else f"{len(result.issues)} issue(s)"))

    if result.empty:
        return True, f"{day_s}: no pages yet"
    if not result.issues:
        return True, f"{day_s}: {result.pages} page(s), 0 issues"
    preview = "; ".join(result.issues[:5])
    more = f"; ... and {len(result.issues) - 5} more" if len(result.issues) > 5 else ""
    return True, f"{day_s}: {len(result.issues)} issue(s): {preview}{more}"
