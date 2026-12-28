"""
Provider package — ADR-003: Abstract base class + registry pattern.

Sub-packages:
  app.talk.providers.llm      — LLMProvider base class + concrete providers
  app.talk.providers.tts      — TTSProvider base class + concrete providers
  app.talk.providers.stt      — STTProvider base class + concrete providers
  app.talk.providers.registry — ProviderRegistry singleton (P5-T2)
"""

from app.talk.providers.base import (
    BaseProvider,
    ProviderError,
    ProviderUnavailableError,
    ProviderGenerationError,
)
from app.talk.providers.registry import (
    ProviderRegistry,
    ProviderType,
    registry,
    get_llm_provider,
    get_tts_provider,
    get_stt_provider,
)

__all__ = [
    # Base classes
    "BaseProvider",
    "ProviderError",
    "ProviderUnavailableError",
    "ProviderGenerationError",
    # Registry
    "ProviderRegistry",
    "ProviderType",
    "registry",
    "get_llm_provider",
    "get_tts_provider",
    "get_stt_provider",
]
