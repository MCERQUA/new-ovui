"""The very first start: the folder for what the app writes does not exist yet."""
import stat

from app.files import private_dir


def test_private_dir_is_made_together_with_its_parent(tmp_path):
    made = private_dir._ensure(tmp_path / 'runtime' / '.server-private')
    assert made.is_dir()
    assert stat.S_IMODE(made.stat().st_mode) == 0o700
