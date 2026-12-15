from __future__ import annotations

from typing import Any, Optional

from shared.config import env
from shared.utils.logger import logger


class LLMProviderFactory:
    _custom: Optional[Any] = None

    @staticmethod
    def get_provider(name: Optional[str] = None) -> Any:
        provider = (name or env.LLM_PROVIDER).lower()
        if provider == "gemini":
            from .providers.gemini import GeminiProvider

            return GeminiProvider()
        if provider == "openrouter":
            from .providers.openrouter import OpenRouterProvider

            return OpenRouterProvider()
        if provider == "mock":
            from .providers.mock import MockLLMProvider

            return MockLLMProvider()
        logger.warn(f"Unknown LLM_PROVIDER '{provider}', falling back to Gemini provider")
        from .providers.gemini import GeminiProvider

        return GeminiProvider()

    @classmethod
    def set_custom_provider(cls, provider: Optional[Any]) -> None:
        """Tests install a fake provider here."""
        cls._custom = provider

    @classmethod
    def get_default(cls) -> Any:
        return cls._custom if cls._custom is not None else cls.get_provider()
