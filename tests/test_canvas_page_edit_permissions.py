"""Server-written canvas pages must stay editable in place by the workspace agent."""
import stat
from pathlib import Path


def test_server_written_page_is_writable_by_another_uid(tmp_path, monkeypatch):
    import app.pages.canvas as canvas
    monkeypatch.setattr(canvas, 'CANVAS_PAGES_DIR', tmp_path)
    canvas._write_page_replacing(tmp_path / 'p.html', '<html>x</html>')
    mode = stat.S_IMODE((tmp_path / 'p.html').stat().st_mode)
    assert mode & 0o002, (f'server-written page is {oct(mode)}: the agent (uid 1000, no shared '
                          'group with the server) can no longer edit it in place')
