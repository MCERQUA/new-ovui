"""
Backwards-compatibility shim.

The gateway implementation has moved to:
  the gateway plugin             — persistent WS gateway implementation
  app/talk/gateway_manager.py     — registry, plugin loader, router

New code should import from gateway_manager:
    from app.talk.gateway_manager import gateway_manager

Existing code that imports gateway_connection continues to work unchanged:
    from app.talk.gateway import gateway_connection
"""
from app.talk.gateway_manager import gateway_manager as gateway_connection

__all__ = ['gateway_connection']
