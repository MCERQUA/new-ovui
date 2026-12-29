"""Core-side Gemini base URL and guard lookup.

The images plugin's gemini_guard offers the real base and request check through
app.plugins.services; when images is not installed there is no guard and the base
falls back to GEMINI_API_BASE (when valid) or Google's public endpoint.
"""
import os
from urllib.parse import urlparse

from app.plugins import services

DEFAULT_GEMINI_API_BASE = 'https://generativelanguage.googleapis.com/v1beta'


def gemini_api_base() -> str:
    offered = services.get('images.gemini_api_base')
    if offered is not None:
        return offered()
    base = (os.environ.get('GEMINI_API_BASE') or '').strip().rstrip('/')
    if base and urlparse(base).scheme in ('http', 'https') and urlparse(base).hostname:
        return base
    return DEFAULT_GEMINI_API_BASE


def check_gemini_request(url: str, payload=None) -> None:
    """Ask the guard to check a Gemini request; no-op when images is not installed."""
    offered = services.get('images.check_gemini_request')
    if offered is not None:
        offered(url, payload)
