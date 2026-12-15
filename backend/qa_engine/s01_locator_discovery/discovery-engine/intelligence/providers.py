"""Factory functions that return the configured LLM provider.

Set LLM_PROVIDER=gemini in .env to use Gemini; default is ollama.
Every caller uses these instead of importing a specific class directly.
"""
from intelligence.ollama import OllamaPlanner
from intelligence.locator_resolver import LocatorResolver
from intelligence.gemini import GeminiPlanner, GeminiLocatorResolver


def make_planner(settings):
    """Return an action planner for the configured LLM_PROVIDER."""
    if getattr(settings, "llm_provider", "ollama") == "gemini":
        if not getattr(settings, "gemini_api_key", ""):
            raise ValueError(
                "LLM_PROVIDER=gemini requires GEMINI_API_KEY to be set in .env"
            )
        return GeminiPlanner(settings)
    return OllamaPlanner(settings)


def make_locator_resolver(settings):
    """Return a locator resolver for the configured LLM_PROVIDER."""
    if getattr(settings, "llm_provider", "ollama") == "gemini":
        if not getattr(settings, "gemini_api_key", ""):
            raise ValueError(
                "LLM_PROVIDER=gemini requires GEMINI_API_KEY to be set in .env"
            )
        return GeminiLocatorResolver(settings)
    return LocatorResolver(settings)
