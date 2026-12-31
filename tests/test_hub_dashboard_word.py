"""The served Hub calls the app Dashboard; a person never reads JamDash.

The Hub is vendored from another project (plugins/business/hub/VENDORED.json), but its visible
wording is this app's own: page titles, headings, buttons and prepared messages say Dashboard.
Code names inside literals (JAMDASH_MODE, /shared/jamdash.css, schema names) and comments keep
their source spelling. This test loads the served HTML and every served JavaScript module and
looks at the text a person can read: HTML text and readable attributes, and JavaScript string
and template literals (comments and regex literals excluded).
"""
from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path

from flask import Flask

REPO_ROOT = Path(__file__).resolve().parents[1]
HUB_DIR = REPO_ROOT / 'plugins' / 'business' / 'hub'

READABLE_ATTRS = {
    'title', 'alt', 'placeholder', 'value', 'label',
    'aria-label', 'aria-description', 'aria-placeholder', 'aria-roledescription', 'aria-valuetext',
}

# Code names that are not words a person reads in the Hub. They keep the source spelling.
ALLOWED_CODE_NAMES = (
    'JAMDASH_MODE', 'JAMDASH_API_BASE', 'JAMDASH_BIZ_API_BASE',
    'JAMDASH_CONNECT_API_BASE', 'JAMDASH_TENANT', 'JAMDASH_EXT_BASE',
    'JAMDASH_EXT_ADMIN',
    '/shared/jamdash.css', 'assets/css/jamdash.css', 'jamdash.css',
    'MCERQUA/jamdash',
    'jamdash_takeoff_index_v1', 'jamdash_takeoff_archive_v1',
    'jamdash_takeoff_public_v1',
)

_REGEX_PREV_CHARS = set('([{=,:;!?&|+-*%^~<>')
_REGEX_KEYWORDS = {
    'return', 'typeof', 'instanceof', 'in', 'of', 'new', 'delete', 'void',
    'throw', 'case', 'do', 'else', 'yield', 'await',
}


class _VisibleHtml(HTMLParser):
    """Collect text a person can read: body text, title, and readable attributes."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self.parts: list[str] = []

    def _attrs(self, attrs):
        for name, value in attrs:
            if name.lower() in READABLE_ATTRS and value:
                self.parts.append(value)

    def handle_starttag(self, tag, attrs):
        self._attrs(attrs)
        if tag in ('script', 'style'):
            self._skip += 1

    def handle_startendtag(self, tag, attrs):
        self._attrs(attrs)

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _html_readable_text(html: str) -> list[str]:
    parser = _VisibleHtml()
    parser.feed(html)
    parser.close()
    return parser.parts


def _js_string_literals(source: str) -> list[str]:
    """Return the contents of '...', "..." and template-literal text chunks.

    Comments and regular-expression literals are skipped so a code comment or a pattern cannot
    hide or invent visible wording.
    """
    out: list[str] = []
    n = len(source)

    def regex_allowed(prev: str) -> bool:
        if prev == 'start':
            return True
        if prev.startswith('kw:'):
            return prev[3:] in _REGEX_KEYWORDS
        return prev in _REGEX_PREV_CHARS

    def scan_string(j: int, quote: str) -> tuple[int, str]:
        j += 1
        buf: list[str] = []
        while j < n:
            ch = source[j]
            if ch == '\\' and j + 1 < n:
                buf.append(ch)
                buf.append(source[j + 1])
                j += 2
                continue
            if ch == quote:
                return j + 1, ''.join(buf)
            if ch == '\n' and quote != '`':
                return j, ''.join(buf)
            buf.append(ch)
            j += 1
        return j, ''.join(buf)

    def scan_regex(j: int) -> int:
        j += 1
        in_class = False
        while j < n:
            ch = source[j]
            if ch == '\\':
                j += 2
                continue
            if ch == '[':
                in_class = True
            elif ch == ']':
                in_class = False
            elif ch == '/' and not in_class:
                j += 1
                while j < n and (source[j].isalpha()):
                    j += 1
                return j
            elif ch == '\n':
                return j
            j += 1
        return j

    def scan_template(j: int) -> int:
        buf: list[str] = []
        while j < n:
            ch = source[j]
            if ch == '\\' and j + 1 < n:
                buf.append(ch)
                buf.append(source[j + 1])
                j += 2
                continue
            if ch == '`':
                out.append(''.join(buf))
                return j + 1
            if ch == '$' and j + 1 < n and source[j + 1] == '{':
                out.append(''.join(buf))
                buf = []
                j = scan_code(j + 2, stop_brace=True)
                continue
            buf.append(ch)
            j += 1
        out.append(''.join(buf))
        return j

    def scan_code(j: int, stop_brace: bool = False) -> int:
        prev = 'start'
        depth = 0
        while j < n:
            ch = source[j]
            if ch.isspace():
                j += 1
                continue
            if ch == '/' and j + 1 < n and source[j + 1] == '/':
                nl = source.find('\n', j + 2)
                j = n if nl == -1 else nl
                continue
            if ch == '/' and j + 1 < n and source[j + 1] == '*':
                end = source.find('*/', j + 2)
                j = n if end == -1 else end + 2
                continue
            if ch in ('"', "'"):
                j, text = scan_string(j, ch)
                out.append(text)
                prev = 'str'
                continue
            if ch == '`':
                j = scan_template(j + 1)
                prev = 'template'
                continue
            if ch == '/':
                if regex_allowed(prev):
                    j = scan_regex(j)
                    prev = 'regex'
                else:
                    j += 1
                    prev = '/'
                continue
            if ch == '{':
                depth += 1
                prev = '{'
                j += 1
                continue
            if ch == '}':
                if stop_brace and depth == 0:
                    return j + 1
                depth -= 1
                prev = '}'
                j += 1
                continue
            if ch.isalpha() or ch in '_$':
                k = j + 1
                while k < n and (source[k].isalnum() or source[k] in '_$'):
                    k += 1
                word = source[j:k]
                prev = ('kw:' + word) if word in _REGEX_KEYWORDS else 'ident'
                j = k
                continue
            if ch.isdigit():
                k = j + 1
                while k < n and (source[k].isalnum() or source[k] in '._'):
                    k += 1
                prev = 'num'
                j = k
                continue
            prev = ch
            j += 1
        return j

    scan_code(0)
    return out


def _without_code_names(text: str) -> str:
    for name in ALLOWED_CODE_NAMES:
        text = text.replace(name, '')
    return text


def _client(monkeypatch):
    import plugins.business.hub as hub
    monkeypatch.setattr(hub, 'HUB_DIR', HUB_DIR)
    monkeypatch.delenv('CLERK_PUBLISHABLE_KEY', raising=False)
    monkeypatch.delenv('VITE_CLERK_PUBLISHABLE_KEY', raising=False)
    monkeypatch.delenv('CANVAS_REQUIRE_AUTH', raising=False)
    monkeypatch.setenv('JAMBOT_TENANT', 'test-dev')
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['CLERK_AUTH_ENABLED'] = False
    app.register_blueprint(hub.hub_bp)
    return app.test_client()


def test_served_hub_never_shows_the_word_jamdash(monkeypatch):
    client = _client(monkeypatch)
    page = client.get('/hub/')
    assert page.status_code == 200
    html = page.get_data(as_text=True)

    findings: list[str] = []
    html_parts = _html_readable_text(html)
    assert html_parts, 'the served Hub page yielded no readable HTML text'
    for part in html_parts:
        if 'JamDash' in _without_code_names(part):
            findings.append(f'/hub/ HTML text: {part.strip()!r}')

    scripts = sorted(p for p in HUB_DIR.rglob('*') if p.is_file() and p.suffix.lower() in ('.js', '.mjs'))
    assert scripts, 'no Hub JavaScript modules found'
    for path in scripts:
        rel = path.relative_to(HUB_DIR).as_posix()
        resp = client.get('/hub/' + rel)
        assert resp.status_code == 200, rel
        js = resp.get_data(as_text=True)
        for literal in _js_string_literals(js):
            if 'JamDash' in _without_code_names(literal):
                findings.append(f'/hub/{rel} string: {literal.strip()!r}')

    assert not findings, 'Visible Hub text still calls the app JamDash (use Dashboard):\n' + '\n'.join(findings)
