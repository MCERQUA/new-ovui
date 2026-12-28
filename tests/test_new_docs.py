"""Built-tree test: the rewritten docs name only paths that exist in the tree."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILT_LAYOUT = (REPO_ROOT / "web" / "main.js").is_file()

NEW_DOCS = (
    Path("docs/AGENTS.md"),
    Path("docs/llms.txt"),
    Path("plugins/README.md"),
)

LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
PATH_EXT_RE = re.compile(
    r"^[A-Za-z0-9_.-]+\.(py|md|txt|json|ya?ml|js|sh|html|css|svg|toml|ini|cfg|service|example)$"
)

ALL_REL_PATHS = [
    p.relative_to(REPO_ROOT).as_posix()
    for p in REPO_ROOT.rglob("*")
    if ".git" not in p.parts
]
ALL_BASENAMES = {Path(p).name for p in ALL_REL_PATHS}

pytestmark = pytest.mark.skipif(
    not BUILT_LAYOUT,
    reason="checks the clean built tree; skipped in the old source layout",
)


def _clean_token(raw: str) -> str:
    token = raw.strip("\"'`()[]{}<> ,;:")
    return token.rstrip(".,;:")


def _looks_like_path(token: str) -> bool:
    if not token or token in {"-", "--", "&&", "||"}:
        return False
    if "://" in token or token.startswith("#") or token.startswith("$"):
        return False
    if any(ch in token for ch in "*?{}|%"):
        return False
    if "/" in token:
        return True
    if token.startswith(".") and len(token) > 1:
        return True
    return bool(PATH_EXT_RE.match(token))


def _code_path_tokens(code_text: str) -> list[str]:
    tokens: list[str] = []
    for raw in code_text.split():
        for part in raw.split("="):
            token = _clean_token(part)
            if _looks_like_path(token):
                tokens.append(token)
    return tokens


def _doc_code_paths(text: str) -> list[str]:
    tokens: list[str] = []
    for match in FENCE_RE.finditer(text):
        tokens.extend(_code_path_tokens(match.group(1)))
    remainder = FENCE_RE.sub("", text)
    for match in INLINE_CODE_RE.finditer(remainder):
        tokens.extend(_code_path_tokens(match.group(1)))
    return tokens


def _doc_link_targets(text: str) -> list[str]:
    targets: list[str] = []
    for match in LINK_RE.finditer(text):
        target = match.group(1).strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        else:
            target = target.split()[0] if target.split() else ""
        target = unquote(target)
        target = target.split("#", 1)[0].split("?", 1)[0]
        if not target or SCHEME_RE.match(target):
            continue
        targets.append(target)
    return targets


def _link_exists(doc: Path, target: str) -> bool:
    if target.startswith("/"):
        resolved = (REPO_ROOT / target.lstrip("/")).resolve()
    else:
        resolved = (doc.parent / target).resolve()
    try:
        resolved.relative_to(REPO_ROOT)
    except ValueError:
        return False
    return resolved.exists()


def _repo_path_exists(token: str) -> bool:
    if any(ch in token for ch in "*?["):
        return any(fnmatch.fnmatch(rel, token.lstrip("./")) for rel in ALL_REL_PATHS)
    if "/" not in token:
        if token.startswith("."):
            return (REPO_ROOT / token).exists()
        return token in ALL_BASENAMES or (REPO_ROOT / token).exists()
    return (REPO_ROOT / token.lstrip("./")).exists()


def test_new_docs_name_only_paths_in_the_built_tree():
    missing: list[str] = []
    for rel_doc in NEW_DOCS:
        doc = REPO_ROOT / rel_doc
        assert doc.is_file(), f"{rel_doc} missing from built tree"
        text = doc.read_text(encoding="utf-8")
        for target in _doc_link_targets(text):
            if not _link_exists(doc, target):
                missing.append(f"{rel_doc}: link target {target!r}")
        for token in _doc_code_paths(text):
            if not _repo_path_exists(token):
                missing.append(f"{rel_doc}: path {token!r}")
    assert not missing, "paths named by new docs are missing in built tree:\n" + "\n".join(
        sorted(set(missing))
    )
