"""
Health probe endpoints for liveness and readiness checks.
ADR-006: Separate liveness + readiness probes (Kubernetes-compatible).

Liveness  (/health/live)  — is the process running?
Readiness (/health/ready) — can it serve requests? (Gateway + TTS loaded)
"""

import os
import socket
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse


@dataclass
class CheckResult:
    healthy: bool
    message: str
    details: Optional[Dict] = field(default=None)
    degraded: bool = False


class HealthChecker:
    """Liveness and readiness health checks."""

    def __init__(self):
        self.start_time = time.time()

    def liveness(self) -> CheckResult:
        """Liveness probe — always 200 if the process is alive."""
        return CheckResult(
            healthy=True,
            message="Process is running",
            details={"uptime_seconds": round(time.time() - self.start_time, 1)},
        )

    def readiness(self) -> CheckResult:
        """Readiness probe.

        Core (non-gateway) checks (TTS) are hard readiness requirements: a
        failure returns healthy=False, degraded=False (HTTP 503).

        The gateway is a soft dependency: when core checks pass but the
        gateway is unreachable/asleep/down (including when it is not set up),
        readiness returns healthy=False, degraded=True so /health/ready serves
        HTTP 200 with a degraded status.
        """
        checks: Dict[str, Dict] = {}
        gateway_healthy = True
        core_ok = True

        # --- Gateway check (soft dependency -> degraded 200 when down) ---
        try:
            gateway_ok = _check_gateway()
            checks["gateway"] = gateway_ok.__dict__
            if not gateway_ok.healthy:
                gateway_healthy = False
        except Exception as exc:
            checks["gateway"] = {"healthy": False, "message": str(exc)}
            gateway_healthy = False

        # --- TTS providers check (core readiness requirement -> 503 when down) ---
        try:
            tts_ok = _check_tts()
            checks["tts"] = tts_ok.__dict__
            if not tts_ok.healthy:
                core_ok = False
        except Exception as exc:
            checks["tts"] = {"healthy": False, "message": str(exc)}
            core_ok = False

        if core_ok and gateway_healthy:
            return CheckResult(
                healthy=True,
                degraded=False,
                message="All checks passed",
                details=checks,
            )

        if core_ok and not gateway_healthy:
            return CheckResult(
                healthy=False,
                degraded=True,
                message="Degraded: gateway unreachable",
                details=checks,
            )

        return CheckResult(
            healthy=False,
            degraded=False,
            message="One or more checks failed",
            details=checks,
        )


def readiness_http_response(result: CheckResult):
    """Build (payload_dict, http_status_code) for GET /health/ready.

    - Healthy (core + gateway ok): HTTP 200, status="ok", degraded=False, gateway="up".
    - Degraded (core ok, gateway down/unreachable/asleep): HTTP 200,
      status="degraded", degraded=True, gateway="down".
    - Unhealthy (core/non-gateway failure): HTTP 503, status="unhealthy",
      degraded=False, gateway="up"|"down".
    """
    gw_info = (result.details or {}).get("gateway") or {}
    gw_state = "up" if gw_info.get("healthy") else "down"
    try:
        from app.admin.model_status import startup_notice
        model_notice = startup_notice() or None
    except Exception:
        model_notice = None

    if result.healthy:
        status = "ok"
        code = 200
    elif result.degraded:
        status = "degraded"
        code = 200
    else:
        status = "unhealthy"
        code = 503

    payload = {
        "healthy": result.healthy,
        "degraded": result.degraded,
        "status": status,
        "gateway": gw_state,
        "message": result.message,
        "model_notice": model_notice,
        "details": result.details,
    }
    return payload, code


# ---------------------------------------------------------------------------
# Individual check helpers
# ---------------------------------------------------------------------------

def _active_gateway_id() -> str:
    """Return the active voice profile's gateway_id, else the framework that answers by default."""
    try:
        import app.people.profiles_routes as _rp
        from app.people.profiles.manager import get_profile_manager

        active_id = getattr(_rp, "_active_profile_id", None)
        if active_id:
            prof = get_profile_manager().get_profile(active_id)
            if prof is not None:
                ac = getattr(prof, "adapter_config", None)
                if ac is None and isinstance(prof, dict):
                    ac = prof.get("adapter_config")
                if isinstance(ac, dict) and ac.get("gateway_id"):
                    return str(ac["gateway_id"])
    except Exception:
        pass
    from app.talk.gateway_manager import DEFAULT_GATEWAY_ID
    return DEFAULT_GATEWAY_ID


def _provider_default_host() -> Optional[str]:
    """A host name a registered health provider gives as its default, else None."""
    try:
        from app.plugins.hooks import get_health_checks
        for provider in get_health_checks():
            if not isinstance(provider, dict):
                continue
            host = provider.get("default_host")
            if isinstance(host, str) and host.strip():
                return host.strip()
    except Exception:
        pass
    return None


def _default_gateway_host() -> str:
    """A host name a registered health provider gives as its default, else the local host."""
    return _provider_default_host() or "127.0.0.1"


def _explicit_voice_bridge_port() -> Optional[int]:
    """A valid explicit VOICE_BRIDGE_PORT, else None."""
    raw = (os.getenv("VOICE_BRIDGE_PORT") or "").strip()
    if not raw:
        return None
    try:
        port = int(raw)
    except ValueError:
        return None
    return port if 1 <= port <= 65535 else None


def _comms_brain_target() -> Tuple[str, int]:
    """Resolve host:port for the comms-brain voice-bridge (default :18797)."""
    fallback_host = _default_gateway_host()
    raw = os.getenv("COMMS_BRAIN_URL") or os.getenv("VOICE_BRIDGE_URL") or ""
    if raw:
        parsed = urlparse(raw)
        host = parsed.hostname or fallback_host
        port = parsed.port or (443 if parsed.scheme == "https" else 18797)
        return host, port
    gw_url = os.getenv("CLAWDBOT_GATEWAY_URL", "")
    host = (urlparse(gw_url).hostname if gw_url else None) or fallback_host
    port = _explicit_voice_bridge_port()
    return host, port if port is not None else 18797


def _check_registered(gateway_id: str):
    """The registered framework's own cheap probe, or None when no framework of that name is registered."""
    try:
        from app.talk.gateway_manager import gateway_manager
        gw = gateway_manager.get(gateway_id)
        if gw is None:
            return None
        if not gw.is_configured():
            return CheckResult(healthy=False, message=f"{gateway_id} is not set up")
        if gateway_id == "tmux-agent" and hasattr(gw, "get_agent_info"):
            state = gw.get_agent_info().get("state")
            if state == "waiting_for_person":
                return CheckResult(healthy=False, message="this program's screen is not known")
            if state == "needs_login":
                return CheckResult(healthy=False, message="Sign in inside the agent terminal")
            if state in ("ready", "busy"):
                return CheckResult(healthy=True, message=f"{gateway_id} is reachable", details={"checked": "live"})
            return CheckResult(healthy=False, message=f"{gateway_id} is not reachable")
        healthy, latency = gw.check_health()
    except Exception:   # no detail: /health/ready is answered without a sign-in
        return CheckResult(healthy=False, message=f"{gateway_id} could not be checked")
    if not healthy:
        return CheckResult(healthy=False, message=f"{gateway_id} is not reachable")
    if latency is None:   # the framework has no live probe: its settings are all that was looked at
        return CheckResult(healthy=True, message=f"{gateway_id} is set up", details={"checked": "settings"})
    return CheckResult(healthy=True, message=f"{gateway_id} is reachable", details={"checked": "live"})


def _check_comms_brain() -> CheckResult:
    """Cheap local HTTP /health probe for comms-brain voice-bridge (:18797)."""
    manual_address = any(
        (os.getenv(name) or "").strip()
        for name in ("COMMS_BRAIN_URL", "VOICE_BRIDGE_URL", "CLAWDBOT_GATEWAY_URL")
    ) or _explicit_voice_bridge_port() is not None
    if not manual_address and _provider_default_host() is None:
        return CheckResult(
            healthy=False,
            message="comms-brain voice-bridge is not set up",
            details={"gateway_id": "comms-brain"},
        )
    host, port = _comms_brain_target()
    url = f"http://{host}:{port}/health"
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            if resp.status == 200:
                return CheckResult(
                    healthy=True,
                    message=f"comms-brain voice-bridge reachable ({host}:{port})",
                    details={"gateway_id": "comms-brain", "host": host, "port": port},
                )
            return CheckResult(
                healthy=False,
                message=f"comms-brain voice-bridge HTTP {resp.status} ({host}:{port})",
                details={"gateway_id": "comms-brain", "host": host, "port": port},
            )
    except Exception as exc:
        return CheckResult(
            healthy=False,
            message=f"comms-brain voice-bridge unreachable ({host}:{port}): {exc}",
            details={"gateway_id": "comms-brain", "host": host, "port": port},
        )


def _check_hook_health(gateway_id: str):
    """Ask the add-on that owns this gateway for its own health check, or None."""
    try:
        from app.plugins.hooks import get_health_checks
        providers = get_health_checks(gateway_id)
    except Exception:
        return None
    for provider in providers:
        check = provider.get("check")
        if not callable(check):
            continue
        try:
            result = check()
        except Exception:
            return CheckResult(healthy=False, message=f"{gateway_id} could not be checked")
        if isinstance(result, CheckResult):
            return result
        if isinstance(result, dict):
            return CheckResult(
                healthy=bool(result.get("healthy")),
                message=str(result.get("message", "")),
                details=result.get("details"),
                degraded=bool(result.get("degraded", False)),
            )
        if isinstance(result, tuple) and len(result) >= 2:
            return CheckResult(healthy=bool(result[0]), message=str(result[1]))
        return CheckResult(healthy=bool(result), message=f"{gateway_id} checked")
    return None


def _check_gateway() -> CheckResult:
    """Check gateway REACHABILITY without making a third-party HTTP call.

    Readiness must be cheap: no WebSocket handshake, no vendor API. When the
    active profile routes through `comms-brain`, probe the local voice-bridge
    (:18797 /health). Otherwise ask the gateway add-on's registered health
    check, if any; then fall back to the registered gateway's own probe.
    """
    active = _active_gateway_id()
    if active == "comms-brain":
        return _check_comms_brain()
    hook_result = _check_hook_health(active)
    if hook_result is not None:
        return hook_result
    registered = _check_registered(active)
    if registered is not None:
        return registered
    return CheckResult(healthy=False, message=f"{active} is not installed")


# Cached TTS provider-id list (module-level, TTL). Readiness must not
# instantiate providers (which triggers Supertonic health GET / ElevenLabs
# voices fetch — third-party calls per probe). We only need the registered
# ids, which are static config, so cache them.
_TTS_LIST_CACHE: Dict[str, object] = {"ids": None, "fetched_at": 0.0}
_TTS_LIST_TTL = 300  # 5 minutes


def _get_tts_provider_ids() -> List[str]:
    """Return registered TTS provider ids from the registry WITHOUT instantiating.

    Cached for _TTS_LIST_TTL. Prefers a non-instantiating registry accessor
    (`available_providers()` / `_PROVIDERS` keys) so no provider __init__ runs.
    """
    now = time.time()
    cached = _TTS_LIST_CACHE.get("ids")
    if cached is not None and (now - float(_TTS_LIST_CACHE.get("fetched_at", 0))) < _TTS_LIST_TTL:
        return cached  # type: ignore[return-value]

    ids: List[str] = []
    try:
        import app.talk.voices as _tp
        # Prefer the raw registry keys — no instantiation, no network.
        registry = getattr(_tp, "_PROVIDERS", None)
        if isinstance(registry, dict) and registry:
            ids = list(registry.keys())
        else:
            fn = getattr(_tp, "available_providers", None)
            if callable(fn):
                ids = list(fn())
    except Exception:
        ids = []

    _TTS_LIST_CACHE["ids"] = ids
    _TTS_LIST_CACHE["fetched_at"] = now
    return ids


def _check_tts() -> CheckResult:
    """Check that at least one TTS provider is REGISTERED (no instantiation)."""
    try:
        ids = _get_tts_provider_ids()
        if not ids:
            return CheckResult(healthy=False, message="No TTS providers available")
        return CheckResult(
            healthy=True,
            message=f"{len(ids)} TTS provider(s) registered",
            details={"providers": ids},
        )
    except ImportError:
        return CheckResult(healthy=False, message="tts_providers module not importable")


# Module-level singleton — imported by app/main.py
health_checker = HealthChecker()
