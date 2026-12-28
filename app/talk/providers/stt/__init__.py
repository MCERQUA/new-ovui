"""STT provider package.

Importing this package registers all STT providers with the registry.
"""

from app.talk.providers.stt.base import STTProvider, TranscriptionResult, STTError

# Import concrete providers so their registry.register() calls fire
from app.talk.providers.stt import webspeech_provider  # noqa: F401
from app.talk.providers.stt import whisper_provider  # noqa: F401
from app.talk.providers.stt import external_provider  # noqa: F401
from app.talk.providers.stt import grok_provider  # noqa: F401

__all__ = ["STTProvider", "TranscriptionResult", "STTError"]
