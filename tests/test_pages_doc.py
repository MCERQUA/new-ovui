"""docs/extending/pages-and-plugins.md names every page that ships, in the right group."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs/extending/pages-and-plugins.md").read_text(encoding="utf-8")
PACK = "plugins/business/schemas/packs/risk-transfer/pages/"
GROUPS = {name: set(re.findall(r"`((?:web|plugins)/[^`]+\.html)`", part))
          for name, part in (p.split("\n", 1) for p in DOC.split("\n## ")[1:])}


def shipped():
    files = [*(ROOT / "web/start").glob("*.html"), *(ROOT / "plugins").rglob("*.html")]
    return {f.relative_to(ROOT).as_posix() for f in files}


def has_server_part(page):
    """Anything the add-on runs inside the app: web addresses, live connections, or code called by the app."""
    manifest = json.loads((ROOT / "plugins" / page.split("/")[1] / "plugin.json").read_text(encoding="utf-8"))
    return any(manifest.get(key) for key in ("routes", "sockets", "app_hooks", "gateway_class", "lifecycle"))


def test_every_page_has_one_line_and_every_line_has_a_page():
    listed = [p for group in GROUPS.values() for p in group]
    assert len(listed) == len(set(listed))
    pages = shipped()
    assert {p for p in pages if not p.startswith(PACK)} == set(listed)
    assert PACK in DOC and len([p for p in pages if p.startswith(PACK)]) == 7


def test_pages_stand_in_the_right_group():
    assert GROUPS["App pages"] == {p for p in shipped() if p.startswith("web/start/")}
    assert not [p for p in GROUPS["Simple plugins"] if has_server_part(p)]
    assert not [p for p in GROUPS["Plugins with a server part"] if not has_server_part(p)]
