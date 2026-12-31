"""
GatewayManager — registry and router for all gateway implementations.

Responsibilities:
  - Discovers and loads all gateway plugins from plugins/*/plugin.json
  - Routes stream_to_queue() calls to the correct gateway by ID
  - Provides ask() for inter-gateway delegation (one agent calling another)
  - Exposes list_gateways() for health endpoint and admin UI

Usage:
    from app.talk.gateway_manager import gateway_manager

    # Standard voice request (routes to gateway from active profile):
    gateway_manager.stream_to_queue(
        event_queue, message, session_key, captured_actions,
        gateway_id='tmux-agent'   # or whatever the active profile specifies
    )

    # Inter-gateway delegation (one agent calling another):
    response = gateway_manager.ask('claude-api', 'Summarise this text: ...', session_key)

Profile integration:
    Profiles select a gateway via adapter_config.gateway_id.
    If not set, defaults to AGENT_GATEWAY (environment), else 'tmux-agent'.
    Example profile snippet:

        "adapter_config": {
            "gateway_id": "claude-api",
            "sessionKey": "claude-1"
        }

Plugin discovery:
    On startup, the manager scans plugins/*/plugin.json for entries where
    "provides": "gateway". See plugins/README.md for the contributor guide.
    A gateway that is not installed is reported as such; the manager never
    silently answers through a different gateway.
"""

import importlib.util
import json
import logging
import os
import queue
import sys
import threading
import types
from pathlib import Path
from typing import Optional

from app.talk.gateways.base import GatewayBase

logger = logging.getLogger(__name__)

# Root of the project (two levels up from this file)
_PROJECT_ROOT = Path(__file__).parent.parent.parent
_PLUGINS_DIR = Path(os.getenv('BUNDLED_PLUGIN_DIR') or str(_PROJECT_ROOT / 'plugins'))

# The framework that answers when a profile names none: AGENT_GATEWAY, else tmux-agent.
DEFAULT_GATEWAY_ID = (os.getenv('AGENT_GATEWAY') or 'tmux-agent').strip() or 'tmux-agent'


class GatewayManager:
    """Registry and router for all gateway implementations."""

    def __init__(self):
        self._gateways: dict[str, GatewayBase] = {}
        self._info: dict[str, dict] = {}    # gateway id -> name, description, source for the admin page
        self._paused_plugins: dict[str, list] = {}
        self._lock = threading.RLock()
        self._in_flight: dict[str, int] = {}
        self._switched_off: dict[str, str] = {}  # gateway id -> plugin id
        self._draining: dict[str, tuple] = {}    # gateway id -> deferred shutdown work

    # ------------------------------------------------------------------ #
    # Registration                                                         #
    # ------------------------------------------------------------------ #

    def register(self, gateway: GatewayBase) -> None:
        """Register a gateway instance. Overwrites any existing entry with the same ID."""
        if not isinstance(gateway, GatewayBase):
            raise TypeError(f"Expected GatewayBase subclass, got {type(gateway)}")
        gid = gateway.gateway_id
        if not gateway.is_configured():
            logger.warning(
                f"Gateway '{gid}' registered but not configured "
                f"(missing env vars). Requests to it will fail."
            )
        self._gateways[gid] = gateway
        self._info[gid] = {'name': gid, 'description': '', 'source': 'plugin'}
        status = "configured" if gateway.is_configured() else "NOT configured"
        logger.info(f"GatewayManager: registered '{gid}' ({status})")

    # ------------------------------------------------------------------ #
    # Routing                                                              #
    # ------------------------------------------------------------------ #

    def get(self, gateway_id: Optional[str]) -> Optional[GatewayBase]:
        """Return the gateway for the given ID, or None if not found."""
        gid = gateway_id or DEFAULT_GATEWAY_ID
        return self._gateways.get(gid)

    def _acquire_turn(self, gid: str) -> tuple:
        """Return (gateway, refusal_message). Counts a running turn when a gateway is found."""
        with self._lock:
            gw = self._gateways.get(gid)
            if gw is not None:
                self._in_flight[gid] = self._in_flight.get(gid, 0) + 1
                return gw, None
            if gid in self._switched_off:
                plugin_id = self._switched_off[gid]
                return None, (
                    f"Gateway '{gid}' is switched off "
                    f"(plugin '{plugin_id}' is disabled)"
                )
            return None, f"Gateway '{gid}' is not installed (no gateway plugin provides it)"

    def _release_turn(self, gid: str) -> None:
        """Count a finished turn; if this was the last one while off, shut down now."""
        deferred = None
        with self._lock:
            left = self._in_flight.get(gid, 0) - 1
            if left <= 0:
                self._in_flight.pop(gid, None)
                deferred = self._draining.pop(gid, None)
            else:
                self._in_flight[gid] = left
        if deferred is not None:
            self._shutdown_gateway(*deferred)

    @staticmethod
    def _shutdown_gateway(gid: str, gateway: GatewayBase, plugin_id: str) -> None:
        shutdown = getattr(gateway, 'shutdown', None)
        if callable(shutdown):
            try:
                shutdown()
            except Exception:
                logger.exception(
                    "Gateway '%s' shutdown failed while switching off plugin %s",
                    gid, plugin_id,
                )

    def stream_to_queue(
        self,
        event_queue: queue.Queue,
        message: str,
        session_key: str,
        captured_actions: Optional[list] = None,
        gateway_id: Optional[str] = None,
        **kwargs,
    ) -> None:
        """
        Route a voice request to the named gateway and stream events into
        event_queue. Blocking — returns when the response is complete.

        gateway_id None means the default (AGENT_GATEWAY, else 'tmux-agent').
        If that gateway is not installed, an error event names it; no other
        gateway answers in its place. A gateway whose plugin is switched off
        drains turns already running and refuses a new turn with a clear
        message.
        """
        gid = gateway_id or DEFAULT_GATEWAY_ID
        gw, refusal = self._acquire_turn(gid)

        if gw is None:
            err = refusal
            logger.error(err)
            if captured_actions is None:
                captured_actions = []
            event_queue.put({'type': 'error', 'error': err})
            return

        try:
            if not gw.is_configured():
                err = f"Gateway '{gw.gateway_id}' is not configured (check env vars)"
                logger.error(err)
                if captured_actions is None:
                    captured_actions = []
                event_queue.put({'type': 'error', 'error': err})
                return

            # Per-turn speaker goes out of band (app/talk/gateways/base.py::get_turn_speaker), never as a
            # kwarg: gateways that do not take **kwargs keep working unchanged.
            from app.talk.gateways.base import _TURN_SPEAKER
            _tok = _TURN_SPEAKER.set(kwargs.pop('speaker', None))
            try:
                gw.stream_to_queue(event_queue, message, session_key, captured_actions, **kwargs)
            finally:
                _TURN_SPEAKER.reset(_tok)
        finally:
            self._release_turn(gid)

    def ask(self, gateway_id: str, message: str, session_key: str) -> str:
        """
        Inter-gateway delegation: ask a gateway a question and return the
        full response as a string. Synchronous.

        Used when one agent wants to delegate work to another. Example:
            response = gateway_manager.ask('claude-api', 'Summarise: ...', 'sub-1')

        Returns empty string on error (errors are logged).
        """
        gw, refusal = self._acquire_turn(gateway_id)
        if gw is None:
            logger.error(f"ask(): {refusal}")
            return ''
        try:
            if not gw.is_configured():
                logger.error(f"ask(): gateway '{gateway_id}' not configured")
                return ''

            q: queue.Queue = queue.Queue()
            captured: list = []
            gw.stream_to_queue(q, message, session_key, captured)

            # Drain queue for text_done or error
            while True:
                try:
                    event = q.get(timeout=330)
                except queue.Empty:
                    logger.warning(f"ask('{gateway_id}'): timeout waiting for response")
                    return ''
                if event.get('type') == 'text_done':
                    return event.get('response') or ''
                if event.get('type') == 'error':
                    logger.error(f"ask('{gateway_id}'): gateway error: {event.get('error')}")
                    return ''
        finally:
            self._release_turn(gateway_id)

    # ------------------------------------------------------------------ #
    # Steer (inject message into active run)                               #
    # ------------------------------------------------------------------ #

    def send_steer(
        self,
        message: str,
        session_key: str,
        gateway_id: Optional[str] = None,
    ) -> bool:
        """
        Send a steer message to the named gateway (fire-and-forget).

        Used when the user speaks while the agent is silently working
        (tools / sub-agents).  Instead of aborting the active run,
        this injects the user's message at the next tool boundary via
        the gateway's own steer queue handles injection at the next tool boundary.

        The active /api/conversation streaming response continues
        receiving the steered output — no new streaming connection
        is created.

        Returns True if the message was delivered, False otherwise.
        """
        gid = gateway_id or DEFAULT_GATEWAY_ID
        with self._lock:
            gw = self._gateways.get(gid)
            switched_off = gid in self._switched_off
        if gw is None:
            if switched_off:
                logger.warning(
                    "Gateway '%s' is switched off (plugin '%s' is disabled)",
                    gid, self._switched_off.get(gid),
                )
            else:
                logger.warning(f"Gateway '{gid}' is not installed (no gateway plugin provides it)")
            return False
        if not gw.is_configured():
            return False
        if not hasattr(gw, 'send_steer'):
            logger.warning(f"Gateway '{gw.gateway_id}' does not support steer")
            return False
        return gw.send_steer(message, session_key)

    # ------------------------------------------------------------------ #
    # Health / status                                                      #
    # ------------------------------------------------------------------ #

    def list_gateways(self, rich: bool = False) -> list[dict]:
        """Return status of all registered gateways (for health endpoint / admin UI).

        rich=False (default) keeps the original cheap shape used by the existing
        /api/server-stats consumer — no health I/O beyond is_healthy().
        rich=True adds the WO-2.1 contract fields (capabilities, config_schema,
        latency, restart_scope, credentials) for the Service Catalog + Agent
        Framework tab. Rich mode calls check_health() which may do a cheap
        socket/ping probe.
        """
        out = []
        for gw in self._gateways.values():
            entry = {
                'id': gw.gateway_id,
                'configured': gw.is_configured(),
                'healthy': gw.is_healthy(),
                'persistent': gw.persistent,
            }
            if rich:
                caps = getattr(gw, 'capabilities', frozenset())
                try:
                    healthy, latency = gw.check_health()
                except Exception as exc:
                    logger.warning("check_health failed for %s: %s", gw.gateway_id, exc)
                    healthy, latency = gw.is_healthy(), None
                try:
                    schema = gw.get_config_schema()
                except Exception:
                    schema = {'fields': [], 'editable': False}
                try:
                    rscope = gw.restart_scope()
                except Exception:
                    rscope = 'none'
                # Credential ids referenced by the schema (no secret values).
                creds = [f['credential'] for f in schema.get('fields', [])
                         if f.get('credential')]
                entry.update(self._info.get(gw.gateway_id, {}))
                entry.update({
                    'capabilities': sorted(caps),
                    'config_schema': schema,
                    'credentials': creds,
                    'restart_scope': rscope,
                    'health': {'healthy': healthy, 'latency_ms': latency},
                })
            out.append(entry)
        return out

    def is_configured(self) -> bool:
        """True if at least one gateway is configured (backwards compat for health check)."""
        return any(gw.is_configured() for gw in self._gateways.values())

    # ------------------------------------------------------------------ #
    # Startup loading                                                      #
    # ------------------------------------------------------------------ #

    def deactivate_plugin(self, plugin_id: str) -> None:
        """Switch off gateways provided by one plugin.

        Turns already running are allowed to drain. A new turn is refused while
        the plugin is off. The gateway's shutdown runs when the last running
        turn finishes (or at once when none is running).
        """
        source = f'plugin:{plugin_id}'
        paused = []
        immediate_shutdown = []
        with self._lock:
            for gid, info in list(self._info.items()):
                if info.get('source') != source:
                    continue
                gateway = self._gateways.pop(gid, None)
                if gateway is None:
                    continue
                paused.append((gid, gateway, info))
                self._info.pop(gid, None)
                self._switched_off[gid] = plugin_id
                if self._in_flight.get(gid, 0) > 0:
                    # Let the running turn finish, then shut down on release.
                    self._draining[gid] = (gid, gateway, plugin_id)
                else:
                    immediate_shutdown.append((gid, gateway, plugin_id))
            if paused:
                self._paused_plugins[plugin_id] = paused
        for item in immediate_shutdown:
            self._shutdown_gateway(*item)
        if paused:
            logger.info("GatewayManager: switched off plugin %s (%d gateway(s))", plugin_id, len(paused))

    def activate_plugin(self, plugin_id: str) -> None:
        """Switch back on gateways provided by one plugin that was disabled at runtime."""
        with self._lock:
            paused = self._paused_plugins.pop(plugin_id, [])
            to_start = []
            for gid, gateway, info in paused:
                was_draining = self._draining.pop(gid, None) is not None
                self._gateways[gid] = gateway
                self._info[gid] = info
                self._switched_off.pop(gid, None)
                if not was_draining:
                    to_start.append((gid, gateway))
        for gid, gateway in to_start:
            start = getattr(gateway, 'start_background', None)
            if callable(start):
                try:
                    start()
                except Exception:
                    logger.exception("Gateway '%s' restart failed while switching on plugin %s", gid, plugin_id)
        if paused:
            logger.info("GatewayManager: switched on plugin %s (%d gateway(s))", plugin_id, len(paused))

    def _load_plugins(self) -> None:
        """
        Scan plugins/*/plugin.json for gateway plugins and register them.

        Plugin structure:
            plugins/
              my-gateway/
                plugin.json    {"id": "...", "provides": "gateway", "gateway_class": "Gateway"}
                gateway.py     class Gateway(GatewayBase): ...

        Plugins are skipped (with a warning) if:
          - plugin.json is missing or malformed
          - provides != "gateway"
          - gateway.py is missing
          - required env vars (requires_env) are not set
          - the gateway class fails to instantiate
        """
        if not _PLUGINS_DIR.exists():
            return

        loaded = []
        for plugin_dir in sorted(_PLUGINS_DIR.iterdir()):
            if not plugin_dir.is_dir():
                continue
            manifest_path = plugin_dir / 'plugin.json'
            if not manifest_path.exists():
                continue

            try:
                manifest = json.loads(manifest_path.read_text())
            except Exception as e:
                logger.warning(f"plugins/{plugin_dir.name}: invalid plugin.json — {e}")
                continue

            if manifest.get('provides') != 'gateway':
                continue  # not a gateway plugin, skip silently

            plugin_id = manifest.get('id', plugin_dir.name)

            # Check required env vars
            required_env = manifest.get('requires_env', [])
            missing = [v for v in required_env if not os.getenv(v)]
            if missing:
                logger.warning(
                    f"plugins/{plugin_dir.name}: skipping '{plugin_id}' — "
                    f"missing env vars: {', '.join(missing)}"
                )
                continue

            # Load gateway.py
            gateway_file = plugin_dir / 'gateway.py'
            if not gateway_file.exists():
                logger.warning(f"plugins/{plugin_dir.name}: no gateway.py found, skipping")
                continue

            try:
                # Make the plugin importable under plugins.<dir>.gateway (parent
                # packages may be absent: plugin dir names can contain '-'). This
                # keeps tests and other modules able to import the plugin module.
                _plugins_pkg = sys.modules.get('plugins')
                if _plugins_pkg is None:
                    _plugins_pkg = types.ModuleType('plugins')
                    _plugins_pkg.__path__ = [str(_PLUGINS_DIR)]
                    sys.modules['plugins'] = _plugins_pkg
                _parent_name = f"plugins.{plugin_dir.name}"
                _parent_pkg = sys.modules.get(_parent_name)
                if _parent_pkg is None:
                    _parent_pkg = types.ModuleType(_parent_name)
                    _parent_pkg.__path__ = [str(plugin_dir)]
                    _parent_pkg.__package__ = _parent_name
                    sys.modules[_parent_name] = _parent_pkg
                if not hasattr(_plugins_pkg, plugin_dir.name):
                    setattr(_plugins_pkg, plugin_dir.name, _parent_pkg)
                spec = importlib.util.spec_from_file_location(
                    f"plugins.{plugin_dir.name}.gateway",
                    gateway_file
                )
                module = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = module
                setattr(_parent_pkg, 'gateway', module)
                spec.loader.exec_module(module)
            except Exception as e:
                logger.warning(f"plugins/{plugin_dir.name}: failed to import gateway.py — {e}")
                continue

            # Get the gateway class
            class_name = manifest.get('gateway_class', 'Gateway')
            cls = getattr(module, class_name, None)
            if cls is None:
                logger.warning(
                    f"plugins/{plugin_dir.name}: class '{class_name}' not found in gateway.py"
                )
                continue
            if not (isinstance(cls, type) and issubclass(cls, GatewayBase)):
                logger.warning(
                    f"plugins/{plugin_dir.name}: '{class_name}' must subclass GatewayBase"
                )
                continue

            # Instantiate and register
            try:
                instance = cls()
                self.register(instance)
                self._info[instance.gateway_id] = {
                    'name': manifest.get('name') or instance.gateway_id,
                    'description': manifest.get('description', ''),
                    'source': f'plugin:{plugin_id}',
                }
                loaded.append(plugin_id)
            except Exception as e:
                logger.warning(f"plugins/{plugin_dir.name}: failed to instantiate {class_name} — {e}")
                continue

        if loaded:
            logger.info(f"GatewayManager: loaded plugin gateways: {', '.join(loaded)}")


# ---------------------------------------------------------------------------
# Singleton — used everywhere via: from app.talk.gateway_manager import gateway_manager
# ---------------------------------------------------------------------------

gateway_manager = GatewayManager()
gateway_manager._load_plugins()

ids = list(gateway_manager._gateways.keys())
logger.info(f"GatewayManager ready — {len(ids)} gateway(s): {', '.join(ids)}")
