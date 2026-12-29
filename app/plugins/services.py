"""Small meeting place between core code and optional plugins.

A plugin offers a function under a name when its module is imported; core code asks
for that name and gets None when no plugin offers it.  Callers must have a sensible
answer for None (no music line, no picture button, no error).

Names currently offered:

Music (plugins/music/music.py):
  music.current_state            () -> live music-state dict
  music.tracks                   (playlist='library') -> list of track dicts
  music.latest_generated         () -> latest generated track dict or None
  music.add_song                 (root, rel, write) -> name used by song_manager

Music/Suno (plugins/music/suno.py):
  music.suno.set_job_listener    (listener) -> None
  music.suno.start_collector     () -> None
  music.suno.completed           () -> list of finished song jobs (peek, does not clear)
  music.suno.take_completed      () -> finished song jobs, clearing the queue
  music.suno.take_failed         () -> last failed song jobs, clearing the queue
  music.suno.jobs                () -> pending jobs dict
  music.suno.active_job_max_age  () -> seconds a pending job stays active
  music.suno.is_song_job         (job) -> bool

Images (plugins/images/gemini_guard.py):
  images.gemini_api_base         () -> Gemini API base URL
  images.check_gemini_request    (url, payload=None) -> raises GeminiGenerationBlocked
Images (plugins/images/image_gen.py):
  images.icon_hf                 (full_prompt) -> (image_bytes, mime_type)
Images (plugins/images/metered_spend.py):
  images.log_spend               (route, model, n_calls=1, cost_key=None) -> None
"""

_services = {}


class ServiceError(Exception):
    """An offered service failed in a way core should show as it is (message + status)."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def provide(name, fn):
    """Offer `fn` under `name` (a plugin calls this when its module loads)."""
    _services[name] = fn


def get(name, default=None):
    """The function offered under `name`, or `default` (None) when nobody offers it."""
    return _services.get(name, default)


def clear():
    """Forget every offered service (tests)."""
    _services.clear()


def names():
    return tuple(sorted(_services))
