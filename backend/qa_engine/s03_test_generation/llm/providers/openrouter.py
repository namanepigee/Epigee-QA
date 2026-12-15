"""
OpenRouter restricted to FREE models: any model id that does not end in ":free" is rejected, so a typo in .env can never
spend credits. Replies are streamed: a slow model is fine as long as it keeps producing output (idle timeout + hard cap).
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Optional

import httpx

from shared.config import env
from shared.utils.logger import logger

from ..errors import (
    LLMAuthenticationError,
    LLMError,
    LLMModelUnavailableError,
    LLMQuotaExhaustedError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTokenLimitError,
)
from .base import ImagePart, TwoPassProvider

BASE_URL = "https://openrouter.ai/api/v1"
FREE_SUFFIX = ":free"

_free_models_cache: Optional[list[str]] = None
_cache_lock = threading.Lock()


def discover_free_models() -> list[str]:
    """Free models currently listed by OpenRouter, biggest context first. Cached for the life of the process."""
    global _free_models_cache
    with _cache_lock:
        if _free_models_cache is not None:
            return _free_models_cache
        try:
            data = httpx.get(f"{BASE_URL}/models", timeout=15).json().get("data") or []

            def free(m: dict) -> bool:
                p = m.get("pricing") or {}
                out = (m.get("architecture") or {}).get("output_modalities")
                return (m.get("id", "").endswith(FREE_SUFFIX) and float(p.get("prompt") or 0) == 0 and float(p.get("completion") or 0) == 0
                        and (not out or "text" in out) and not re.search(r"embed|moderation|guard|image|audio|tts|whisper", m.get("id", ""), re.I)
                        and (m.get("context_length") or 0) >= 32000)

            models = sorted((m for m in data if free(m)), key=lambda m: -(m.get("context_length") or 0))
            _free_models_cache = [m["id"] for m in models]
            logger.info("Discovered free OpenRouter models", {"count": len(_free_models_cache), "top": _free_models_cache[:5]})
            return _free_models_cache
        except Exception as err:  # noqa: BLE001
            logger.warn("Could not fetch the OpenRouter free-model list", {"message": str(err)})
            return []


class OpenRouterProvider(TwoPassProvider):
    provider_name = "openrouter"

    def __init__(self, *, model_name: Optional[str] = None, api_key: Optional[str] = None, max_retries: Optional[int] = None,
                 timeout_ms: Optional[int] = None):
        super().__init__()
        self.api_key = api_key if api_key is not None else env.OPENROUTER_API_KEY
        if not self.api_key:
            raise LLMAuthenticationError("OPENROUTER_API_KEY is not set. Add it to backend/.env (or set LLM_PROVIDER=gemini).")
        self.model_name = model_name or env.OPENROUTER_MODEL
        self.allow_discovery = not model_name  # an explicitly requested model means exactly that model
        self.configured_fallbacks = [] if model_name else [m.strip() for m in env.OPENROUTER_FALLBACK_MODELS.split(",") if m.strip() and m.strip() != self.model_name]
        for m in [self.model_name, *self.configured_fallbacks]:
            if not m.endswith(FREE_SUFFIX):
                raise LLMError(
                    f"Refusing to use OpenRouter model '{m}': only free models (ids ending in '{FREE_SUFFIX}') are allowed so no credits are spent.",
                    500, "LLM_PAID_MODEL_BLOCKED", False,
                )
        self.active_model = self.model_name
        self.max_retries = env.LLM_MAX_RETRIES if max_retries is None else max_retries
        self.timeout_ms = timeout_ms or env.LLM_TIMEOUT_MS
        self.exhausted_until: dict[str, float] = {}
        self.output_tokens = env.LLM_MAX_OUTPUT_TOKENS

    def _model_chain(self) -> list[str]:
        fallbacks = self.configured_fallbacks
        if not fallbacks and self.allow_discovery:
            fallbacks = [m for m in discover_free_models() if m != self.model_name][:4]
        full = [self.model_name, *fallbacks]
        now = time.time()
        usable = [m for m in full if self.exhausted_until.get(m, 0) <= now]
        return usable or full

    def execute_with_retry(self, prompt: str, system_instruction: Optional[str] = None, image_parts: Optional[list[ImagePart]] = None) -> str:
        if image_parts:
            logger.warn("Free OpenRouter models are text-only: screenshots are described by name/notes only, not sent as images")
        chain = self._model_chain()
        last: Optional[BaseException] = None
        for i, model in enumerate(chain):
            self.active_model = model
            try:
                return self._complete_with_retry(prompt, system_instruction or "", self.max_retries if i == 0 else 1)
            except LLMError as error:
                last = error
                if isinstance(error, LLMQuotaExhaustedError):
                    self.exhausted_until[model] = time.time() + 3600
                if not error.is_transient or i == len(chain) - 1:
                    raise
                logger.warn(f"Model {model} unavailable; falling back to {chain[i + 1]}", {"message": error.message[:160]})
        raise last or LLMError("No OpenRouter model available")

    def _complete_with_retry(self, prompt: str, system_instruction: str, max_retries: int) -> str:
        attempt = 0
        delay = 3.0
        while attempt <= max_retries:
            attempt += 1
            try:
                return self._call_once(prompt, system_instruction)
            except Exception as error:  # noqa: BLE001
                classified = error if isinstance(error, LLMError) else self._classify(error)
                hopeless = isinstance(classified, (LLMQuotaExhaustedError, LLMModelUnavailableError))
                # a throttled free model rarely recovers within seconds: no waiting, the caller tries the next model
                if isinstance(classified, LLMRateLimitError):
                    limit = 0
                elif isinstance(classified, LLMTimeoutError):
                    limit = min(max_retries, 1)
                else:
                    limit = max_retries
                if hopeless or not classified.is_transient or attempt > limit:
                    raise classified from None
                logger.warn(f"Transient OpenRouter error on attempt {attempt}/{limit}, retrying in {int(delay * 1000)}ms...",
                            {"code": classified.code, "message": classified.message[:200]})
                time.sleep(delay)
                delay *= 2
        raise LLMError("Exhausted maximum retry attempts for AI provider")

    def _call_once(self, prompt: str, system_instruction: str) -> str:
        idle_s = env.LLM_IDLE_TIMEOUT_MS / 1000
        cap_s = max(self.timeout_ms, env.LLM_IDLE_TIMEOUT_MS) / 1000
        started = time.monotonic()
        body = {
            "model": self.active_model, "stream": True, "temperature": 0, "seed": 42, "max_tokens": self.output_tokens,
            "messages": [{"role": "system", "content": system_instruction}, {"role": "user", "content": prompt}],
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", "HTTP-Referer": env.CLIENT_URL, "X-Title": "Epigee QA"}
        timeout = httpx.Timeout(connect=30, read=idle_s, write=60, pool=30)
        try:
            with httpx.stream("POST", f"{BASE_URL}/chat/completions", json=body, headers=headers, timeout=timeout) as res:
                ctype = res.headers.get("content-type", "")
                if res.status_code >= 400 or "text/event-stream" not in ctype:
                    try:
                        data = json.loads(res.read() or b"{}")
                    except ValueError:
                        data = {}
                    err = data.get("error") or {}
                    if res.status_code >= 400 or err:
                        msg = err.get("message") or ""
                        if re.search(r"max[_ ](completion[_ ])?tokens", msg, re.I) and self.output_tokens > 4096:
                            self.output_tokens = max(4096, self.output_tokens // 2)
                            logger.warn("Model rejected max_tokens; retrying with a smaller output limit", {"maxTokens": self.output_tokens})
                            raise LLMError(msg, 400, "LLM_PROVIDER_ERROR", True)
                        code = err.get("code")
                        status = int(code) if str(code).isdigit() else res.status_code
                        raise self._classify_http(status, msg or f"HTTP {res.status_code}")
                    text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content")
                    if not text or not text.strip():
                        raise LLMError("OpenRouter returned an empty response; the free model may be busy.", 502, "LLM_PROVIDER_ERROR", True)
                    self.last_truncated = (data.get("choices") or [{}])[0].get("finish_reason") == "length"
                    return text

                content = ""
                finish = None
                for line in res.iter_lines():
                    if time.monotonic() - started > cap_s:
                        raise LLMTimeoutError(f"{self.active_model} did not finish within {round(cap_s)}s.")
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue  # ': OPENROUTER PROCESSING' keep-alives etc.
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(payload)
                    except ValueError:
                        continue
                    if chunk.get("error"):
                        e = chunk["error"]
                        code = e.get("code")
                        raise self._classify_http(int(code) if str(code).isdigit() else 502, e.get("message") or "stream error")
                    choice = (chunk.get("choices") or [{}])[0]
                    delta = (choice.get("delta") or {}).get("content")
                    if delta:
                        content += delta
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
        except httpx.ReadTimeout:
            raise LLMTimeoutError(f"{self.active_model} went silent for {round(idle_s)}s (the free model is busy).") from None
        except httpx.TimeoutException:
            raise LLMTimeoutError(f"{self.active_model} did not finish within {round(cap_s)}s.") from None
        except httpx.HTTPError as e:
            raise self._classify(e) from None
        if not content.strip():
            raise LLMError("OpenRouter returned an empty response; the free model may be busy.", 502, "LLM_PROVIDER_ERROR", True)
        self.last_truncated = finish == "length"
        if self.last_truncated:
            logger.warn("OpenRouter response was cut off by the token limit")
        return content

    def _classify_http(self, status: int, message: str) -> LLMError:
        if status in (401, 403):
            return LLMAuthenticationError(f"OpenRouter rejected the API key: {message}")
        if status == 402:
            return LLMError(f"OpenRouter reports insufficient credits ({message}). Only free models are used; check the model id ends in ':free'.",
                            402, "LLM_PAYMENT_REQUIRED", False)
        if status == 429:
            if re.search(r"per.?day|daily", message, re.I):
                return LLMQuotaExhaustedError(
                    f"OpenRouter's free daily request limit is used up for {self.active_model} ({message[:120]}). "
                    "Wait for the reset, or buy a small credit balance (10 credits raises the free limit to 1,000 requests/day)."
                )
            return LLMRateLimitError(message)
        if status == 404 or re.search(r"no endpoints found|model.*not (found|available)", message, re.I):
            return LLMModelUnavailableError(f"OpenRouter model {self.active_model} is not available: {message[:120]}")
        if status in (408, 504):
            return LLMTimeoutError(message)
        if status == 413 or re.search(r"context length|maximum context|too many tokens", message, re.I):
            return LLMTokenLimitError(message)
        transient = status >= 500 or (status == 400 and bool(re.search(r"provider", message, re.I)))
        return LLMError(message, status if status >= 400 else 502, "LLM_PROVIDER_ERROR", transient)

    def _classify(self, error: BaseException) -> LLMError:
        if isinstance(error, LLMError):
            return error
        message = str(error)
        return LLMError(message, 502, "LLM_PROVIDER_ERROR", bool(re.search(r"fetch failed|ECONN|ENOTFOUND|EAI_AGAIN|network|connect", message, re.I)))
