"""Gemini provider — same interfaces as OllamaPlanner / LocatorResolver.

Uses the Gemini REST API via httpx (no additional package required).
Enforces the same JSON schemas and grounding checks as the Ollama versions.
"""
import asyncio
import json
import httpx

from intelligence.ollama import PLAN_SCHEMA, SYSTEM_PROMPT, ALLOWED, OllamaPlanner
from intelligence.locator_resolver import (
    SCHEMA as LOCATOR_SCHEMA,
    SYSTEM as LOCATOR_SYSTEM,
    ALLOWED_STRATEGIES,
    _compact,
    _candidate,
)

_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _gemini_url(model: str, api_key: str) -> str:
    return f"{_GEMINI_BASE}/{model}:generateContent?key={api_key}"


def _schema_to_gemini(schema: dict) -> dict:
    """Convert a JSON Schema object to the subset Gemini's responseSchema accepts.

    Gemini only supports a strict subset: type (uppercase, single value),
    properties, required, items, enum. Handles nullable via nullable:true.
    """
    out: dict = {}
    t = schema.get("type")

    # JSON Schema allows type as an array, e.g. ["integer", "null"].
    # Gemini requires a single uppercase type + nullable:true.
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        if non_null:
            out["type"] = non_null[0].upper()
        if "null" in t:
            out["nullable"] = True
    elif isinstance(t, str):
        out["type"] = t.upper()

    if "enum" in schema:
        out["enum"] = schema["enum"]
    if "properties" in schema:
        out["properties"] = {
            k: _schema_to_gemini(v) for k, v in schema["properties"].items()
        }
    if "required" in schema:
        out["required"] = schema["required"]
    if "items" in schema:
        out["items"] = _schema_to_gemini(schema["items"])
    # anyOf for nullable — Gemini uses nullable:true instead
    if "anyOf" in schema:
        types = [s.get("type") for s in schema["anyOf"] if "type" in s]
        if "null" in types:
            non_null = [s for s in schema["anyOf"] if s.get("type") != "null"]
            if len(non_null) == 1:
                out = _schema_to_gemini(non_null[0])
                out["nullable"] = True
    return out


class GeminiPlanner:
    """Action planner backed by the Gemini API.

    Drop-in replacement for OllamaPlanner — same plan() signature and return shape.
    """

    def __init__(self, settings):
        self.settings = settings
        self._url = _gemini_url(settings.gemini_model, settings.gemini_api_key)
        # Reuse OllamaPlanner's validation logic (schema + action checks).
        self._validator = OllamaPlanner.__new__(OllamaPlanner)
        self._validator.settings = settings

    async def plan(self, snapshot, resolved_actions=None, candidate_elements=None):
        candidates = candidate_elements
        if candidates is None:
            candidates = snapshot.get("elements", [])
        candidates = candidates[:40]

        compact = {
            "url": snapshot.get("url", ""),
            "title": snapshot.get("title", ""),
            "headings": snapshot.get("headings", [])[:12],
            "eligible_elements": [
                OllamaPlanner._compact_element(e) for e in candidates
            ],
            "previously_attempted": (resolved_actions or [])[:30],
        }

        payload = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Choose at most one action from this data. "
                                "Return an empty actions array if no action is appropriate.\n"
                                + json.dumps(compact, ensure_ascii=False)
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": 350,
                "responseMimeType": "application/json",
                "responseSchema": _schema_to_gemini(PLAN_SCHEMA),
            },
        }

        timeout = httpx.Timeout(connect=10, read=self.settings.ollama_timeout,
                                write=30, pool=10)
        last_error = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(self._url, json=payload)
                    response.raise_for_status()

                body = response.json()
                content = (
                    body.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                if not content or not content.strip():
                    raise ValueError("Gemini returned empty content")

                try:
                    result = json.loads(content)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Gemini returned invalid JSON: {content[:300]!r}"
                    ) from exc

                plan = self._validator._validate_plan(result, candidates)
                plan["_gemini_metrics"] = {
                    "usage": body.get("usageMetadata"),
                    "finish_reason": (
                        body.get("candidates", [{}])[0].get("finishReason")
                    ),
                }
                return plan

            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt == 0:
                    await asyncio.sleep(1)
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                last_error = exc
                break

        raise last_error


class GeminiLocatorResolver:
    """Locator resolver backed by the Gemini API.

    Drop-in replacement for LocatorResolver — same resolve() signature and return shape.
    """

    def __init__(self, settings):
        self.settings = settings
        self._url = _gemini_url(settings.gemini_model, settings.gemini_api_key)

    async def resolve(self, elements):
        if not elements or not getattr(self.settings, "llm_locator_fallback", True):
            return {}

        limit = max(1, int(getattr(self.settings, "llm_locator_max_elements", 12)))
        selected = elements[:limit]

        payload = {
            "system_instruction": {"parts": [{"text": LOCATOR_SYSTEM}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": json.dumps(
                                {"elements": [_compact(e) for e in selected]},
                                ensure_ascii=False,
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": 1200,
                "responseMimeType": "application/json",
                "responseSchema": _schema_to_gemini(LOCATOR_SCHEMA),
            },
        }

        timeout = httpx.Timeout(connect=10, read=self.settings.ollama_timeout,
                                write=30, pool=10)
        last_error = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(self._url, json=payload)
                    response.raise_for_status()

                body = response.json()
                content = (
                    body.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                if not content or not content.strip():
                    raise ValueError("Gemini returned empty content")

                decoded = json.loads(content)
                by_index = {e.get("index"): e for e in selected}
                results = {}
                for resolution in decoded.get("resolutions", []):
                    index = resolution.get("element_index")
                    element = by_index.get(index)
                    if element is None:
                        continue
                    candidates = []
                    for item in resolution.get("candidates", [])[:3]:
                        if not isinstance(item, dict):
                            continue
                        c = _candidate(item, element)
                        if c and c not in candidates:
                            candidates.append(c)
                    results[index] = {
                        "logical_name": str(resolution.get("logical_name") or "")[:120] or None,
                        "candidates": candidates,
                    }
                return results

            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt == 0:
                    await asyncio.sleep(1)
            except (ValueError, TypeError, KeyError, IndexError) as exc:
                last_error = exc
                break

        raise last_error
