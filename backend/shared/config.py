"""
The ONLY place configuration is read (environment variables and backend/.env).
Every other module imports `env` from here; nothing else reads os.environ (except the stage-01 engine,
which runs in its own process with the environment it is given).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent

# backend/.env first, then the repository root .env (values already set are kept)
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(BACKEND_DIR.parent / ".env")


def _str(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() not in {"false", "0", "off", "no"}


@dataclass(frozen=True)
class Env:
    PORT: int
    NODE_ENV: str  # kept for parity with the TypeScript backend: development | production | test
    CLIENT_URL: str
    DATABASE_URL: str
    APP_SECRET: str

    # LLM for test generation (stage 03)
    LLM_PROVIDER: str
    GEMINI_API_KEY: str
    GEMINI_MODEL: str
    GEMINI_FALLBACK_MODELS: str
    LLM_TIMEOUT_MS: int
    LLM_MAX_RETRIES: int
    LLM_MAX_REPAIRS: int
    LLM_IDLE_TIMEOUT_MS: int
    GEN_TWO_PASS: str
    OPENROUTER_API_KEY: str
    OPENROUTER_MODEL: str
    OPENROUTER_FALLBACK_MODELS: str
    LLM_MAX_OUTPUT_TOKENS: int
    GEN_ITEMS_PER_CALL: int
    GEN_CONCURRENCY: int

    MAX_UPLOAD_MB: int
    STORAGE_DIR: str
    LOG_LEVEL: str
    LOG_TO_CONSOLE: bool

    # Stage 01 (teammate's discovery engine). Its own LLM is separate from stage 03's.
    DISCOVERY_LLM_PROVIDER: str
    DISCOVERY_HEADLESS: bool
    DISCOVERY_MAX_ACTIONS_PER_PAGE: int
    DISCOVERY_TIMEOUT_MINUTES: int
    DISCOVERY_MAX_PAGES: int
    DISCOVERY_GEMINI_MODEL: str
    OLLAMA_URL: str
    OLLAMA_MODEL: str

    @property
    def storage_root(self) -> Path:
        """storage/ (the parent of STORAGE_DIR, which is storage/uploads by default)."""
        return self.uploads_dir.parent

    @property
    def uploads_dir(self) -> Path:
        p = Path(self.STORAGE_DIR)
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    @property
    def projects_dir(self) -> Path:
        return self.storage_root / "projects"


def load_env() -> Env:
    return Env(
        PORT=_int("PORT", 4000),
        NODE_ENV=_str("NODE_ENV", "development"),
        CLIENT_URL=_str("CLIENT_URL", "http://localhost:5173"),
        DATABASE_URL=_str("DATABASE_URL", ""),
        APP_SECRET=_str("APP_SECRET", "epigee-dev-only-secret"),
        LLM_PROVIDER=_str("LLM_PROVIDER", "gemini"),
        GEMINI_API_KEY=_str("GEMINI_API_KEY", ""),
        GEMINI_MODEL=_str("GEMINI_MODEL", "gemini-3.5-flash"),
        GEMINI_FALLBACK_MODELS=_str("GEMINI_FALLBACK_MODELS", "gemini-3.8-flash"),
        LLM_TIMEOUT_MS=_int("LLM_TIMEOUT_MS", 120000),
        LLM_MAX_RETRIES=_int("LLM_MAX_RETRIES", 0),
        LLM_MAX_REPAIRS=_int("LLM_MAX_REPAIRS", 0),
        LLM_IDLE_TIMEOUT_MS=_int("LLM_IDLE_TIMEOUT_MS", 120000),
        GEN_TWO_PASS=_str("GEN_TWO_PASS", "false"),
        OPENROUTER_API_KEY=_str("OPENROUTER_API_KEY", ""),
        OPENROUTER_MODEL=_str("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free"),
        OPENROUTER_FALLBACK_MODELS=_str("OPENROUTER_FALLBACK_MODELS", ""),
        LLM_MAX_OUTPUT_TOKENS=_int("LLM_MAX_OUTPUT_TOKENS", 32000),
        GEN_ITEMS_PER_CALL=_int("GEN_ITEMS_PER_CALL", 12),
        GEN_CONCURRENCY=_int("GEN_CONCURRENCY", 2),
        MAX_UPLOAD_MB=_int("MAX_UPLOAD_MB", 25),
        STORAGE_DIR=_str("STORAGE_DIR", "./storage/uploads"),
        LOG_LEVEL=_str("LOG_LEVEL", "info").lower(),
        LOG_TO_CONSOLE=_bool("LOG_TO_CONSOLE", False),
        DISCOVERY_LLM_PROVIDER=_str("DISCOVERY_LLM_PROVIDER", "none"),
        DISCOVERY_HEADLESS=_bool("DISCOVERY_HEADLESS", True),
        DISCOVERY_MAX_ACTIONS_PER_PAGE=_int("DISCOVERY_MAX_ACTIONS_PER_PAGE", 30),
        DISCOVERY_TIMEOUT_MINUTES=_int("DISCOVERY_TIMEOUT_MINUTES", 15),
        DISCOVERY_MAX_PAGES=_int("DISCOVERY_MAX_PAGES", 3),
        DISCOVERY_GEMINI_MODEL=_str("DISCOVERY_GEMINI_MODEL", "gemini-2.0-flash"),
        OLLAMA_URL=_str("OLLAMA_URL", "http://localhost:11434"),
        OLLAMA_MODEL=_str("OLLAMA_MODEL", "qwen2.5:7b"),
    )


env = load_env()
