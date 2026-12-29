"""All canvas writers must preserve in-place edit access for the workspace agent."""
import os
import stat


def _mode(p):
    return stat.S_IMODE(os.stat(p).st_mode)


def test_version_restore_keeps_page_editable_by_agent(tmp_path, monkeypatch):
    import app.pages.canvas as canvas
    import app.pages.canvas_versioning as cv
    monkeypatch.setattr(canvas, 'CANVAS_PAGES_DIR', tmp_path)
    monkeypatch.setattr(cv, 'CANVAS_PAGES_DIR', tmp_path)
    page = tmp_path / 'p.html'
    canvas._write_page_replacing(page, '<html>v2</html>')       # the fixed writer: 0666
    assert _mode(page) & 0o002, 'precondition: the PR writes pages 0666'
    vdir = tmp_path / '.versions'
    vdir.mkdir()
    (vdir / 'p.1700000000.html').write_bytes(b'<html>v1</html>')
    assert cv.restore_version('p', 1700000000)
    assert page.read_bytes() == b'<html>v1</html>'
    assert _mode(page) & 0o002, (
        f'restored page is {oct(_mode(page))}: the agent (uid 1000) can no longer edit it in '
        'place after a version restore (B1 class, app/pages/canvas_versioning.py:252)')


def test_anchored_in_place_write_keeps_the_existing_mode(tmp_path):
    """Root cause: Path.write_text keeps an existing file's mode; Anchored.write_text (the
    drop-in the PR swapped in at ~40 sites) silently chmods it to `mode` (default 0644)."""
    from app.files.safe_open import Anchored
    f = tmp_path / 'shared.json'
    f.write_text('{}')
    os.chmod(f, 0o666)
    Anchored(tmp_path, 'shared.json').write_text('{"a": 1}')
    assert _mode(f) == 0o666, (f'Anchored.write_text re-moded an existing shared file to '
                               f'{oct(_mode(f))} (Path.write_text keeps 0o666)')
