"""Shared configuration defaults. Website-specific values can be overridden per run."""
from dataclasses import dataclass, replace
from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv()

def _bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}

def _optional_bool(name):
    value = os.getenv(name)
    if value is None or not value.strip():
        return None
    return value.strip().lower() in {"1", "true", "yes", "on"}

def _csv(name):
    return tuple(x.strip().lower() for x in os.getenv(name, "").split(",") if x.strip())

@dataclass(frozen=True)
class Settings:
    # Website-specific defaults (normally supplied by main.py from .env).
    app_url: str = os.getenv("APP_URL", os.getenv("START_URL", ""))
    username: str = os.getenv("APP_USERNAME", os.getenv("LOGIN_USERNAME", ""))
    password: str = os.getenv("APP_PASSWORD", os.getenv("LOGIN_PASSWORD", ""))
    allowed_domains: tuple = _csv("ALLOWED_DOMAINS")
    same_origin_only: bool = _bool("SAME_ORIGIN_ONLY", True)
    use_saved_auth: bool = _bool("USE_SAVED_AUTH", True)
    storage_state: Path = Path(os.getenv("STORAGE_STATE", "discovery_output/auth_state.json"))

    # Shared discovery/runtime configuration.
    headless: bool = _bool("HEADLESS", True)
    browser: str = os.getenv("BROWSER", "chromium")
    max_pages: int = int(os.getenv("MAX_PAGES", "150"))
    max_actions_per_page: int = int(os.getenv("MAX_ACTIONS_PER_PAGE", "30"))
    max_depth: int = int(os.getenv("MAX_DEPTH", "10"))
    navigation_timeout_ms: int = int(os.getenv("NAVIGATION_TIMEOUT_MS", "30000"))
    action_timeout_ms: int = int(os.getenv("ACTION_TIMEOUT_MS", "10000"))
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    ollama_timeout: float = float(os.getenv("OLLAMA_TIMEOUT", "180"))
    llm_provider: str = os.getenv("LLM_PROVIDER", "ollama")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    llm_locator_fallback: bool = _bool("LLM_LOCATOR_FALLBACK", True)
    llm_locator_max_elements: int = int(os.getenv("LLM_LOCATOR_MAX_ELEMENTS", "12"))
    output_dir: Path = Path(os.getenv("OUTPUT_DIR", "discovery_output"))
    database_path: Path = Path(os.getenv("DATABASE_PATH", "discovery_output/knowledge.db"))
    dom_max_elements: int = int(os.getenv("DOM_MAX_ELEMENTS", "1000"))
    dom_max_text: int = int(os.getenv("DOM_MAX_TEXT", "300"))
    redact_values: bool = True

    @classmethod
    def from_env(cls, require_url=False):
        settings = cls()
        if require_url and not settings.app_url:
            raise ValueError("APP_URL is required. Set it in .env or pass base_url to run_discovery().")
        return settings

    def with_overrides(self, **overrides):
        allowed = set(self.__dataclass_fields__)
        clean = {k: v for k, v in overrides.items() if k in allowed and v is not None}
        if "storage_state" in clean:
            clean["storage_state"] = Path(clean["storage_state"])
        if "database_path" in clean:
            clean["database_path"] = Path(clean["database_path"])
        if "output_dir" in clean:
            clean["output_dir"] = Path(clean["output_dir"])
        if "allowed_domains" in clean and isinstance(clean["allowed_domains"], str):
            clean["allowed_domains"] = tuple(x.strip().lower() for x in clean["allowed_domains"].split(",") if x.strip())
        return replace(self, **clean)
