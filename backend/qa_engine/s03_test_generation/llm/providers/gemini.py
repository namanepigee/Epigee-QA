"""Gemini through the google-genai SDK, with a model fallback chain and backoff for overload."""
from __future__ import annotations

import base64
import re
import threading
import time
from typing import Optional

from shared.config import env
from shared.utils.logger import logger

from ..errors import (
    LLMAuthenticationError,
    LLMError,
    LLMInvalidResponseError,
    LLMModelUnavailableError,
    LLMQuotaExhaustedError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTokenLimitError,
)
from .base import ImagePart, TwoPassProvider


class GeminiProvider(TwoPassProvider):
    provider_name = "gemini"

    def __init__(self, *, model_name: Optional[str] = None, api_key: Optional[str] = None, max_retries: Optional[int] = None,
                 timeout_ms: Optional[int] = None):
        super().__init__()
        key = api_key or env.GEMINI_API_KEY
        if not key:
            raise LLMAuthenticationError("GEMINI_API_KEY is not set. Add it to backend/.env or switch LLM_PROVIDER.")
        self.model_name = model_name or env.GEMINI_MODEL
        self.active_model = self.model_name
        self.fallback_models = [] if model_name else [m.strip() for m in env.GEMINI_FALLBACK_MODELS.split(",") if m.strip() and m.strip() != self.model_name]
        self.max_retries = env.LLM_MAX_RETRIES if max_retries is None else max_retries
        self.timeout_ms = timeout_ms or env.LLM_TIMEOUT_MS
        # models whose daily quota is spent are skipped for an hour
        self.exhausted_until: dict[str, float] = {}
        self._lock = threading.Lock()
        from google import genai  # imported here so the backend starts without the SDK when another provider is used

        self.client = genai.Client(api_key=key)

    def execute_with_retry(self, prompt: str, system_instruction: Optional[str] = None, image_parts: Optional[list[ImagePart]] = None) -> str:
        full = [self.model_name, *self.fallback_models]
        now = time.time()
        usable = [m for m in full if self.exhausted_until.get(m, 0) <= now]
        chain = usable or full  # everything exhausted: try anyway, quota may have reset
        last: Optional[BaseException] = None
        for i, model in enumerate(chain):
            self.active_model = model
            try:
                # the first model gets the full retry budget (overload is usually brief); fallbacks get fewer
                return self._with_model_retry(model, prompt, system_instruction, image_parts or [], self.max_retries)
            except LLMError as error:
                last = error
                if isinstance(error, LLMQuotaExhaustedError):
                    self.exhausted_until[model] = time.time() + 3600
                if not error.is_transient or i == len(chain) - 1:
                    raise
                logger.warn(f"Model {model} unavailable; falling back to {chain[i + 1]}", {"message": error.message[:160]})
        raise last or LLMError("No Gemini model available")

    def _with_model_retry(self, model: str, prompt: str, system_instruction: Optional[str], image_parts: list[ImagePart], max_retries: int) -> str:
        attempt = 0
        delay = 2.5
        # One call per model by default (LLM_MAX_RETRIES=0). Retries happen only when LLM_MAX_RETRIES is raised.
        while attempt <= max_retries:
            attempt += 1
            try:
                return self._single_call(model, prompt, system_instruction, image_parts)
            except Exception as error:  # noqa: BLE001
                classified = self._classify(error, model)
                hopeless = isinstance(classified, (LLMQuotaExhaustedError, LLMModelUnavailableError))
                if hopeless or not classified.is_transient or attempt > max_retries:
                    raise classified from None
                logger.warn(f"Transient Gemini error on attempt {attempt}/{max_retries + 1}, retrying in {int(delay * 1000)}ms...",
                            {"code": classified.code, "message": classified.message})
                time.sleep(delay)
                delay *= 2
        raise LLMError("Exhausted maximum retry attempts for AI provider")

    def _single_call(self, model: str, prompt: str, system_instruction: Optional[str], image_parts: list[ImagePart]) -> str:
        from google.genai import types

        if image_parts:
            parts = [types.Part(text=prompt)]
            for p in image_parts:
                if "text" in p:
                    parts.append(types.Part(text=p["text"]))
                else:
                    blob = p["inline_data"]
                    parts.append(types.Part(inline_data=types.Blob(mime_type=blob["mime_type"], data=base64.b64decode(blob["data"]))))
            contents = [types.Content(role="user", parts=parts)]
        else:
            contents = prompt
        response = self.client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                response_mime_type="application/json",
                temperature=0,
                max_output_tokens=65536,
                http_options=types.HttpOptions(timeout=self.timeout_ms),
            ),
        )
        finish = None
        if response.candidates:
            finish = getattr(response.candidates[0].finish_reason, "name", response.candidates[0].finish_reason)
        self.last_truncated = finish == "MAX_TOKENS"
        if self.last_truncated:
            logger.warn("Gemini response was cut off by the output token limit; keeping the complete test cases before the cut")
        text = response.text
        if not text:
            raise LLMInvalidResponseError("Gemini returned an empty text response.")
        return text

    def _classify(self, error: BaseException, model: str) -> LLMError:
        if isinstance(error, LLMError):
            return error
        message = str(getattr(error, "message", None) or error)
        status = getattr(error, "code", None) or getattr(error, "status_code", None)
        status = status if isinstance(status, int) else None
        if status in (401, 403) or "API_KEY_INVALID" in message or "unauthorized" in message:
            return LLMAuthenticationError(message)
        if re.search(r"PerDay|per day|requests per day", message, re.I) and (status == 429 or "RESOURCE_EXHAUSTED" in message):
            m = re.search(r"retry in ([0-9hms.]+)", message, re.I)
            resets = f" (resets in about {m.group(1).split('.')[0]})" if m else ""
            return LLMQuotaExhaustedError(
                f"Gemini's daily free-tier quota is used up for {model}{resets}. Use another API key, enable billing on this one, "
                "or set GEMINI_MODEL / GEMINI_FALLBACK_MODELS in backend/.env to a model that still has quota."
            )
        if status == 404 or "NOT_FOUND" in message or "no longer available" in message:
            return LLMModelUnavailableError(f"Model {model} is not available to this API key. Update GEMINI_MODEL / GEMINI_FALLBACK_MODELS in backend/.env.")
        if status == 429 or "RESOURCE_EXHAUSTED" in message or "quota" in message or "rate limit" in message:
            return LLMRateLimitError(message)
        if status == 504 or re.search(r"timeout|timed out|aborted|ETIMEDOUT", message, re.I):
            return LLMTimeoutError(message)
        if "token" in message and ("limit" in message or "maximum context" in message):
            return LLMTokenLimitError(message)
        return LLMError(message, status or 502, "LLM_PROVIDER_ERROR", status in (500, 502, 503))
