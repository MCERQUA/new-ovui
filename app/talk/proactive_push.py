"""Gateway-agnostic proactive push sink registry.

Connects the app's unprompted-speech and turn-error broadcasters
(`server.push_proactive_message`, `server.push_proactive_error`) to any gateway
plugin (such as `plugins/tmux-agent`) without importing or depending on any
specific gateway implementation.

Import-order safe: a plugin loaded before `app/main.py` registers the sink subscribes
via `on_sink_registered()` (weak-referenced) and is notified as soon as the app
registers `push_proactive_message`.

Event-driven browser presence: when no visible browser is open, gateway push loops
wait on `wait_for_browser_connect()` (backed by a `threading.Condition`) instead of
polling the bridge in a loop. `app/main.py` calls `notify_browser_connected()` when a
browser opens `/ws/push` or reports visible.
"""
from __future__ import annotations

import logging
import threading
import weakref
from typing import Callable, Optional

logger = logging.getLogger(__name__)

ProactiveSink = Callable[..., int]

_lock = threading.Lock()
_sink: Optional[ProactiveSink] = None
_error_sink: Optional[ProactiveSink] = None
_listeners: list[weakref.ReferenceType] = []

_browser_cond = threading.Condition()
_browser_seq = 0


def register_proactive_sink(sink: Optional[ProactiveSink]) -> None:
    """Register (or clear, with None) the app's proactive push broadcaster."""
    global _sink
    with _lock:
        _sink = sink
        alive: list[weakref.ReferenceType] = []
        callbacks: list[Callable[[], None]] = []
        for ref in _listeners:
            cb = ref()
            if cb is not None:
                alive.append(ref)
                callbacks.append(cb)
        _listeners[:] = alive

    if sink is not None:
        for cb in callbacks:
            try:
                cb()
            except Exception as exc:
                logger.warning("proactive push listener callback failed: %s", exc)


def register_proactive_error_sink(sink: Optional[ProactiveSink]) -> None:
    """Register (or clear, with None) the app's screen-only turn-error broadcaster."""
    global _error_sink
    with _lock:
        _error_sink = sink


def get_proactive_sink() -> Optional[ProactiveSink]:
    """Return the currently registered proactive push sink, or None."""
    with _lock:
        return _sink


def get_proactive_error_sink() -> Optional[ProactiveSink]:
    """Return the currently registered proactive error sink, or None."""
    with _lock:
        return _error_sink


def on_sink_registered(callback: Callable[[], None]) -> None:
    """Invoke `callback` immediately if a sink is already registered, else when one registers."""
    with _lock:
        already = _sink is not None
        if isinstance(callback, type(on_sink_registered)):
            ref = weakref.ref(callback)
        else:
            ref = weakref.WeakMethod(callback)
        _listeners.append(ref)
    if already:
        try:
            callback()
        except Exception as exc:
            logger.warning("proactive push listener callback failed: %s", exc)


def browser_connect_seq() -> int:
    """Monotonic counter incremented whenever a browser connects or reports visible."""
    with _browser_cond:
        return _browser_seq


def notify_browser_connected() -> None:
    """Wake any push worker waiting for a browser to connect or become visible."""
    global _browser_seq
    with _browser_cond:
        _browser_seq += 1
        _browser_cond.notify_all()


def wake_browser_waiters() -> None:
    """Wake waiters without changing browser_connect_seq (e.g. on gateway shutdown)."""
    with _browser_cond:
        _browser_cond.notify_all()


def wait_for_browser_connect(
    after_seq: int,
    stop_event: threading.Event,
    timeout: Optional[float] = None,
) -> bool:
    """Block with zero polling until a browser connects/becomes visible or stop_event fires.

    Returns True if a browser event arrived (`_browser_seq > after_seq`), False if stopped
    or timed out.
    """
    with _browser_cond:
        def _ready() -> bool:
            return _browser_seq > after_seq or stop_event.is_set()

        if not _ready():
            _browser_cond.wait_for(_ready, timeout=timeout)
        return _browser_seq > after_seq and not stop_event.is_set()


def deliver_proactive_message(
    text: str,
    session_key: Optional[str] = None,
    run_id: Optional[str] = None,
) -> int:
    """Deliver an unprompted / late spoken message through the app's push broadcaster.

    Returns the number of visible browser tabs that received it (0 if no sink or no
    connected visible browser tab).
    """
    sink = get_proactive_sink()
    if sink is None:
        return 0
    try:
        res = sink(text, session_key=session_key, run_id=run_id)
        return int(res) if isinstance(res, int) else (1 if res else 0)
    except Exception as exc:
        logger.warning("proactive push sink raised: %s", exc)
        return 0


def deliver_proactive_error(
    error: str,
    session_key: Optional[str] = None,
    run_id: Optional[str] = None,
) -> int:
    """Deliver a screen-only detached turn-error notice (no TTS / no canned speech).

    Returns the number of visible browser tabs that received it.
    """
    sink = get_proactive_error_sink()
    if sink is None:
        return 0
    try:
        res = sink(error, session_key=session_key, run_id=run_id)
        return int(res) if isinstance(res, int) else (1 if res else 0)
    except Exception as exc:
        logger.warning("proactive error sink raised: %s", exc)
        return 0
