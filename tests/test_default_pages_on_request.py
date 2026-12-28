"""An update puts no page on an account that did not ask for it."""
from pathlib import Path

import pytest

from app.pages.default_pages import ON_REQUEST, ready_made_pages, seed_default_pages

SOURCE = Path(__file__).resolve().parent.parent / 'web' / 'start'


@pytest.fixture(autouse=True)
def nothing_asked(monkeypatch):
    monkeypatch.delenv('EXTRA_PAGES', raising=False)


def seed(tmp_path):
    seed_default_pages(SOURCE, tmp_path / 'pages', tmp_path / 'kept.json')
    return {p.name for p in (tmp_path / 'pages').iterdir()}


def in_use(tmp_path):
    (tmp_path / 'pages').mkdir()
    (tmp_path / 'pages' / 'my-prices.html').write_text('<p>mine</p>')


def test_every_page_on_request_exists():
    assert ON_REQUEST and ON_REQUEST <= set(ready_made_pages(SOURCE))


def test_a_new_installation_gets_the_tools_and_no_page_for_play(tmp_path):
    placed = seed(tmp_path)
    assert not placed & ON_REQUEST
    assert {'desktop.html', 'file-explorer.html'} <= placed


def test_an_update_puts_no_page_on_an_installation_in_use(tmp_path):
    in_use(tmp_path)
    assert seed(tmp_path) == {'my-prices.html', 'desktop.html'}


@pytest.mark.parametrize('setting', ['dj-booth', ' dj-booth.html , nothing-like-it'])
def test_only_the_one_that_was_asked_for(tmp_path, monkeypatch, setting):
    in_use(tmp_path)
    monkeypatch.setenv('EXTRA_PAGES', setting)
    assert seed(tmp_path) == {'my-prices.html', 'desktop.html', 'dj-booth.html'}


def test_an_installed_page_is_still_renewed(tmp_path):
    source, pages = tmp_path / 'source', tmp_path / 'pages'
    source.mkdir(), pages.mkdir()
    old, new = ('<!-- openvoiceui-version: %d -->\n<p>%d</p>' % (n, n) for n in (1, 2))
    (pages / 'beat-game.html').write_text(old)
    (source / 'beat-game.html').write_text(new)
    from app.pages.default_pages import content_hash
    (source / '.shipped.json').write_text('{"pages": {"beat-game.html": ["%s"]}}' % content_hash(old.encode()))
    seed_default_pages(source, pages, tmp_path / 'kept.json')
    assert '<p>2</p>' in (pages / 'beat-game.html').read_text()


def test_an_add_on_keeps_its_pages_in_its_own_folder(tmp_path):
    source, own = tmp_path / 'app' / 'source', tmp_path / 'app' / 'plugins' / 'music' / 'pages'
    source.mkdir(parents=True), own.mkdir(parents=True)
    (source / 'desktop.html').write_text('<p>desktop</p>')
    (own / 'clip-tool.html').write_text('<p>clips</p>')
    (own / 'beat-game.html').write_text('<p>game</p>')
    (own / 'installed-by-hand.html').write_text('<p>placed by its own installer</p>')
    (source / '.shipped.json').write_text('{"pages": {"clip-tool.html": [], "beat-game.html": []}}')
    assert list(ready_made_pages(source)) == ['beat-game.html', 'clip-tool.html', 'desktop.html']
    seed_default_pages(source, tmp_path / 'pages', tmp_path / 'kept.json')
    assert {p.name for p in (tmp_path / 'pages').iterdir()} == {'clip-tool.html', 'desktop.html'}
