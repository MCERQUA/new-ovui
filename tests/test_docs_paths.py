"""Repository paths named in docs/ and README.md must exist in the tree.

The check covers both ways the documents point at files:

- a path in inline backticks, such as `app/main.py`
- a folder picture (a fenced directory tree)

Paths that are not files in the checkout (runtime data, files a person or agent
creates, illustrative plugin names) stand on the short list below with a reason.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOC_FILES = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]

# Not in the checkout. Keep this list short and say why for each entry.
ALLOWED_MISSING = [
    (
        r"^(?:\.env(?:\.[A-Za-z0-9_.-]+)?|\.openclaw\.env)$",
        "configuration file the reader, installer or an add-on creates from .env.example",
    ),
    (
        r"^runtime(?:/.*)?$",
        "runtime data folder created at first start (gitignored, not in the checkout)",
    ),
    (
        r"^(?:uploads|canvas-pages|known_faces|music|generated_music|faces|transcripts"
        r"|profiles|vault|songs|pictures|recordings|sfx|wav|video)(?:/.*)?$",
        "runtime data folder, or a pre-2.0 folder name shown in a migration table; created at run time",
    ),
    (
        r"^(?:canvas-manifest\.json|music_metadata\.json|generated_metadata\.json|order\.json"
        r"|platform-credentials\.json|platform-oauth\.json|playbook-state\.json"
        r"|activity-log\.jsonl|metrics\.json|links\.json|audit\.jsonl"
        r"|actions/<token_id>\.jsonl)$",
        "data file written into a runtime folder at run time",
    ),
    (
        r"^UPLOADS_DIR/.*$",
        "path under the uploads runtime folder, written at run time",
    ),
    (
        r"^plugin-catalog/?$",
        "optional local plugin catalog folder (default PLUGIN_CATALOG_DIR), created or mounted by the host",
    ),
    (
        r"^\.openvoiceui-skills\.json$",
        "install record written into the target skills folder by install/install-skills.js",
    ),
    (
        r"^(?:START\.md|SOUL\.md|CLAUDE\.md|work/|person/ABOUT\.md|knowledge/index\.md)$",
        "workspace or agent-CLI file created at run time",
    ),
    (
        r"^(?:workspace/)?(?:notes(?:/.*)?|knowledge/pages(?:/.*)?)$",
        "day-reflection workspace notes and knowledge pages, written by the agent at run time",
    ),
    (
        r"^(?:plugins/)?my-(?:face|pages|gateway)(?:-plugin)?(?:/.*)?$",
        "illustrative folder name in a plugin-authoring example",
    ),
    (
        r"^(?:style-guide\.html|dapp-builder\.html|weather-dashboard\.html)$",
        "example page name written by the reader or the agent",
    ),
    (
        r"^deploy/",
        "historical path named in CHANGELOG/CONTRIBUTORS",
    ),
]

FILE_EXTS = {
    "py", "md", "json", "jsonl", "js", "mjs", "cjs", "ts", "tsx", "sh", "yml", "yaml",
    "html", "css", "txt", "svg", "png", "jpg", "jpeg", "webp", "glb", "gltf",
    "service", "toml", "ini", "cfg", "csv", "lock", "xml", "ico", "woff",
    "woff2", "ttf", "mp3", "wav", "m4a", "ogg", "mp4", "webm", "pdf", "conf",
}
PURE_SUFFIXES = {f".{ext}" for ext in FILE_EXTS} | {".bak", ".deleted", ".revoked", ".active-profile"}
DOMAIN_RE = re.compile(r"^\.[a-z0-9-]+\.(?:com|org|net|io|ai|dev|app|local)$")
BARE_NAMES = {"Dockerfile", "Makefile", "LICENSE", "Procfile", "compose.yml", "requirements.txt"}
NON_PATH_WORDS = {"feat/", "fix/", "refactor/", "chore/", "release/"}
TOP = {p.name for p in ROOT.iterdir() if p.name != ".git"}


def _all_file_names() -> set[str]:
    names: set[str] = set()
    skip = {".git", "__pycache__", ".pytest_cache", "node_modules", "runtime", ".venv", "venv"}
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        names.update(files)
    return names


ALL_FILE_NAMES = _all_file_names()


def _strip_markdown_punctuation(token: str) -> str:
    token = token.strip()
    # Do not strip a leading dot: .env.example and .github/ are real names.
    while token and token[-1] in ".,;:)":
        token = token[:-1]
    return token


def _is_repo_path(token: str) -> bool:
    if not token or any(ch.isspace() for ch in token):
        return False
    if "://" in token or token.startswith(("mailto:", "http", "ws")):
        return False
    if token.startswith("~"):
        return False
    if token.startswith("/"):
        # /web/... and /src/... are repository paths; other leading-slash names
        # are web addresses (/api/..., /pages/...).
        if token.startswith(("/web/", "/src/")):
            token = token[1:]
        else:
            return False
    if "=" in token or token.startswith("-"):
        return False
    if token in NON_PATH_WORDS:
        return False
    if "#" in token:
        token = token.split("#", 1)[0]
    if "::" in token:
        token = token.split("::", 1)[0]
    if not token:
        return False
    if token in PURE_SUFFIXES or DOMAIN_RE.match(token):
        return False
    if token.startswith(("./", "../")):
        return True
    if "/" in token:
        if token.endswith("/"):
            return True
        first = token.split("/", 1)[0]
        if first in TOP:
            return True
        if any(token.lower().endswith("." + ext) for ext in FILE_EXTS):
            return True
        return False
    if token in BARE_NAMES:
        return True
    if token.startswith(".") and re.fullmatch(r"\.[A-Za-z0-9][A-Za-z0-9._-]*", token):
        return True
    return any(token.lower().endswith("." + ext) for ext in FILE_EXTS)


def _normalize(token: str) -> str | None:
    token = _strip_markdown_punctuation(token)
    if not token or not _is_repo_path(token):
        return None
    if "#" in token:
        token = token.split("#", 1)[0]
    if "::" in token:
        token = token.split("::", 1)[0]
    if token.startswith(("/web/", "/src/")):
        token = token[1:]
    return token or None


def _allowed(token: str, doc: Path) -> bool:
    if doc.name in {"CHANGELOG.md", "CONTRIBUTORS.md"}:
        return True
    return any(re.fullmatch(pattern, token) for pattern, _reason in ALLOWED_MISSING)


def _placeholder_parent(token: str) -> str | None:
    """Literal directory before the first <name>, wildcard or ... segment."""
    parts = token.split("/")
    literal: list[str] = []
    for part in parts:
        if not part or any(ch in part for ch in "<>*{") or part.endswith("..."):
            break
        literal.append(part)
    if len(literal) == len(parts):
        return None
    return "/".join(literal)


def _exists_relative(token: str, doc: Path) -> bool:
    token = token.removeprefix("./")
    candidates = []
    if token.startswith("../"):
        candidates.append(doc.parent / token)
    else:
        candidates.append(ROOT / token)
        candidates.append(doc.parent / token)
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.exists() and (resolved == ROOT or ROOT in resolved.parents):
            return True
    placeholder_parent = _placeholder_parent(token)
    if placeholder_parent is not None:
        base = ROOT / placeholder_parent
        try:
            resolved = base.resolve()
        except OSError:
            return False
        return resolved.is_dir() and (resolved == ROOT or ROOT in resolved.parents)
    if "/" not in token:
        return token in ALL_FILE_NAMES
    return False


def _inline_tokens(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in re.finditer(r"(`+)([^`\n]+?)\1", line):
            token = _normalize(match.group(2))
            if token:
                out.append((lineno, token))
    return out


def _looks_like_tree(lines: list[str]) -> bool:
    nonempty = [line for line in lines if line.strip()]
    if not nonempty:
        return False
    if any(("├──" in line or "└──" in line) for line in nonempty):
        return True
    first = nonempty[0]
    if first != first.lstrip():
        return False
    head = first.split("#", 1)[0].strip()
    if not re.fullmatch(r"[A-Za-z0-9_.@+-]+/", head):
        return False
    # A plain directory listing needs at least one indented child line.
    return any(line.startswith(("  ", "\t")) for line in nonempty[1:])


def _tree_token(line: str) -> str | None:
    body = line.split("#", 1)[0].rstrip()
    if not body.strip():
        return None
    match = re.match(r"^(?:[│| ]*)(?:[├└]──\s+|`-\s+)?(.+?)(?:\s{2,}|\s+-\s+|$)", body)
    if not match:
        return None
    token = match.group(1).strip()
    # An explanatory note after a single space is not part of the path.
    token = token.split()[0] if token else token
    token = token.rstrip()
    if not token or token in {"...", "│", "├", "└"}:
        return None
    if "/" not in token and not any(token.lower().endswith("." + ext) for ext in FILE_EXTS):
        return None
    return token


def _parse_tree(lines: list[str]) -> list[str]:
    paths: list[str] = []
    branch_style = any(("├──" in line or "└──" in line) for line in lines)
    if branch_style:
        stack: dict[int, str] = {}
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            branch = re.match(r"^((?:│   |    )*)(?:├── |└── )(.+)$", line)
            if branch:
                depth = len(branch.group(1)) // 4 + 1
                token = _tree_token("    " * depth + branch.group(2))
            elif not line.startswith((" ", "│", "├", "└")):
                depth = 0
                token = _tree_token(line)
            else:
                continue
            if not token:
                continue
            parent = stack.get(depth - 1, "") if depth else ""
            path = f"{parent}{token}"
            paths.append(path)
            stack[depth] = path if token.endswith("/") else ""
            for deeper in [d for d in stack if d > depth]:
                del stack[deeper]
        return paths

    stack_indent: list[tuple[int, str]] = []
    for line in lines:
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        token = _tree_token(line)
        if not token:
            continue
        while stack_indent and indent <= stack_indent[-1][0]:
            stack_indent.pop()
        parent = stack_indent[-1][1] if stack_indent else ""
        path = f"{parent}{token}"
        paths.append(path)
        if token.endswith("/"):
            stack_indent.append((indent, path))
    return paths


def _folder_picture_tokens(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    lines = text.splitlines()
    in_fence = False
    start = 0
    buf: list[str] = []
    for lineno, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            if not in_fence:
                in_fence = True
                start = lineno + 1
                buf = []
            else:
                if _looks_like_tree(buf):
                    for offset, token in enumerate(_parse_tree(buf)):
                        out.append((start + offset, token))
                in_fence = False
            continue
        if in_fence:
            buf.append(line)
    return out


def _missing_in(doc: Path) -> list[str]:
    text = doc.read_text(encoding="utf-8")
    failures: list[str] = []
    seen: set[tuple[int, str]] = set()
    for lineno, token in _inline_tokens(text) + _folder_picture_tokens(text):
        if (lineno, token) in seen:
            continue
        seen.add((lineno, token))
        if _exists_relative(token, doc) or _allowed(token, doc):
            continue
        failures.append(f"{doc.relative_to(ROOT)}:{lineno}: {token}")
    return failures


@pytest.mark.parametrize("doc", DOC_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_document_paths_exist(doc):
    failures = _missing_in(doc)
    assert not failures, "paths named in the document do not exist:\n" + "\n".join(failures)
