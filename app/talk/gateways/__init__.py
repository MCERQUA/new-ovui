"""
Gateway implementations for OpenVoiceUI.

Gateways come from plugins (drop one into plugins/<id>/gateway.py):
  See plugins/README.md for the contributor guide.
"""
from app.talk.gateways.base import GatewayBase

__all__ = ['GatewayBase']
