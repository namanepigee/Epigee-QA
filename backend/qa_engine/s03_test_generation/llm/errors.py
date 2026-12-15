from __future__ import annotations

from typing import Any

from shared.utils.errors import AppError


class LLMError(AppError):
    def __init__(self, message: str, status_code: int = 502, code: str = "LLM_ERROR", is_transient: bool = False, details: Any = None):
        super().__init__(message, status_code, code, details)
        self.is_transient = is_transient


class LLMRateLimitError(LLMError):
    def __init__(self, message: str = "AI provider rate limit reached. Please retry in a few moments."):
        super().__init__(message, 429, "LLM_RATE_LIMIT", True)


class LLMTimeoutError(LLMError):
    def __init__(self, message: str = "AI generation request timed out."):
        super().__init__(message, 504, "LLM_TIMEOUT", True)


class LLMAuthenticationError(LLMError):
    def __init__(self, message: str = "Invalid or unauthorized AI provider API key."):
        super().__init__(message, 401, "LLM_AUTH_ERROR", False)


class LLMTokenLimitError(LLMError):
    def __init__(self, message: str = "Document exceeds model token context limits."):
        super().__init__(message, 413, "LLM_TOKEN_LIMIT", False)


class LLMInvalidResponseError(LLMError):
    def __init__(self, message: str, details: Any = None):
        super().__init__(message, 502, "LLM_INVALID_RESPONSE", False, details)


class LLMQuotaExhaustedError(LLMError):
    """Daily/free-tier quota used up: retrying the same model is pointless, but another model may still have quota."""

    def __init__(self, message: str):
        super().__init__(message, 429, "LLM_QUOTA_EXHAUSTED", True)


class LLMModelUnavailableError(LLMError):
    """The configured model does not exist or is closed to this key: skip it, do not retry it."""

    def __init__(self, message: str):
        super().__init__(message, 502, "LLM_MODEL_UNAVAILABLE", True)
