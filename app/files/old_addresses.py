"""Addresses of program files as they were before the folders were put in order.

Pages that people made themselves can load a face, a style or a script of the app by its address,
for example /src/face/mascot/jambot-mascot.glb. In the ordered layout that file lives under /web/.
Such an old address is answered with a redirect to the new one, so those pages keep working.
The redirect gives nothing away: the new address passes the same sign-in check as always.

structure: keep old paths
"""

from pathlib import Path

from flask import redirect, request

# The first line that fits wins. Folders that kept their name under web/ need no line of their own.
MOVED = (
    ('/src/admin.html', '/web/admin/index.html'),
    ('/src/app.js', '/web/main.js'),
    ('/src/providers/', '/web/talk/'),
    ('/src/', '/web/'),
    ('/static/emulators/', '/plugins/emulators/web/'),
    ('/static/', '/web/static/'),
)


def new_address(path: str) -> str | None:
    """The address a program file has now, or None when `path` is not an old one."""
    for old, new in MOVED:
        if (path != old and path.startswith(old)) if old.endswith('/') else path == old:
            return new + path[len(old):]
    return None


def register(app, app_root) -> bool:
    """Answer old addresses with a redirect. Does nothing while the files still live in src/."""
    if (Path(app_root) / 'src').is_dir():
        return False

    @app.before_request
    def _old_address():
        if request.method not in ('GET', 'HEAD'):
            return None
        target = new_address(request.path)
        if target is None:
            return None
        query = request.query_string.decode('latin-1')
        return redirect(target + ('?' + query if query else ''), code=302)

    return True
