"""
Shared generation strategy (two-pass inventory -> cases -> gap-fill -> merge, with single-pass fallback).
A concrete provider only implements how ONE model call is made (retry, model fallback, transport): execute_with_retry().
"""
from __future__ import annotations

import os
import re
import threading
import time
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Optional

from qa_engine.s02_locator_registry import build_extra_inputs_section
from shared.config import env
from shared.contracts import TestContractV1
from shared.utils.logger import logger

from ...generation.contract_parser import ParsedContract, parse_contract_response
from ...generation.incremental import build_incremental_prompt
from ...generation.prompts.system_instruction import (
    build_dynamic_user_prompt,
    build_repair_prompt,
    determine_prompt_mode,
    get_system_instruction_for_mode,
)
from ...generation.scenarios import normalize_scenarios
from ...generation.sources import provided_sources
from ...generation.two_pass import (
    INVENTORY_SYSTEM_INSTRUCTION,
    build_chunk_scope,
    build_inventory_prompt,
    chunk_items,
    find_uncovered_items,
    merge_contracts,
    parse_inventory,
)
from ..errors import LLMError, LLMInvalidResponseError
from ..types import GenerateOptions, GenerateResult, IncrementalOptions, IncrementalResult

ImagePart = dict[str, Any]  # {"text": str} or {"inline_data": {"mime_type": str, "data": str}}
_ITEM_TAG = re.compile(r"^item:(I-\d+)$", re.I)


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


_PROMPT_LOG = Path(__file__).resolve().parents[4] / "logs" / "llm_prompts.log"
_prompt_lock = threading.Lock()
_call_no = 0


def _log_prompt(provider: "TwoPassProvider", prompt: str, system_instruction: Optional[str], image_parts: Optional[list]) -> None:
    """Writes every prompt sent to the model, in full, to backend/logs/llm_prompts.log (set LOG_LLM_PROMPTS=false to stop),
    and one summary line to backend.log. Screenshots are listed by their description, never their bytes."""
    global _call_no
    if os.getenv("LOG_LLM_PROMPTS", "true").lower() in ("0", "false", "no", "off"):
        return
    try:
        images = [p["text"] for p in (image_parts or []) if isinstance(p, dict) and "text" in p]
        with _prompt_lock:
            _call_no += 1
            n = _call_no
            _PROMPT_LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(_PROMPT_LOG, "a", encoding="utf-8") as f:
                f.write(f"\n{'=' * 100}\nLLM CALL #{n}  {time.strftime('%Y-%m-%d %H:%M:%S')}  provider={provider.provider_name}  "
                        f"model={provider.active_model or provider.model_name}\n{'=' * 100}\n"
                        f"--- SYSTEM INSTRUCTION ({len(system_instruction or '')} chars) ---\n{system_instruction or ''}\n"
                        f"--- USER PROMPT ({len(prompt)} chars) ---\n{prompt}\n"
                        f"--- SCREENSHOTS SENT ({len(images)}) ---\n" + "\n".join(images) + "\n")
        logger.info("LLM prompt logged", {"call": n, "file": str(_PROMPT_LOG), "model": provider.active_model or provider.model_name,
                                          "systemChars": len(system_instruction or ""), "promptChars": len(prompt), "screenshots": len(images)})
    except Exception as err:  # noqa: BLE001  logging must never break a generation
        logger.warn("Could not log the LLM prompt", {"message": str(err)})


class TwoPassProvider:
    provider_name = "base"
    model_name = ""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        impl = cls.__dict__.get("execute_with_retry")
        if impl is None or getattr(impl, "_logs_prompt", False):
            return

        def wrapped(self, prompt, system_instruction=None, image_parts=None, _impl=impl):
            _log_prompt(self, prompt, system_instruction, image_parts)
            return _impl(self, prompt, system_instruction, image_parts)

        wrapped._logs_prompt = True  # type: ignore[attr-defined]
        wrapped.__name__ = impl.__name__
        cls.execute_with_retry = wrapped  # type: ignore[method-assign]

    def __init__(self) -> None:
        self.active_model = ""
        self.last_truncated = False
        self.max_repair_attempts = env.LLM_MAX_REPAIRS

    # ------------------------------------------------------------------ one model call (implemented by providers)
    def execute_with_retry(self, prompt: str, system_instruction: Optional[str] = None, image_parts: Optional[list[ImagePart]] = None) -> str:
        raise NotImplementedError

    def generate_text(self, prompt: str, system_instruction: Optional[str] = None) -> str:
        """One plain model call, no screenshots. Returns the raw reply (JSON text)."""
        return self.execute_with_retry(prompt, system_instruction)

    # ------------------------------------------------------------------ strategies
    def generate_test_cases(self, options: GenerateOptions) -> GenerateResult:
        two_pass = env.GEN_TWO_PASS.lower() not in ("false", "0", "off")
        if not two_pass:
            return self.generate_single_pass(options)
        try:
            return self.generate_two_pass(options)
        except LLMInvalidResponseError as error:
            # only a malformed reply justifies a second strategy; outages, quota and auth errors surface as they are
            logger.warn("Two-pass generation produced unusable output; falling back to a single call", {"message": error.message[:200]})
            return self.generate_single_pass(options)

    def _common(self, options: GenerateOptions) -> tuple[str, list[ImagePart]]:
        has_db = bool(options.db_schema and options.db_schema.strip())
        has_screens = bool(options.screen_designs)
        has_use_cases = bool(options.use_cases and options.use_cases.strip())
        has_test_data = bool(options.test_data_requirements and options.test_data_requirements.strip())
        return (
            get_system_instruction_for_mode(
                determine_prompt_mode(has_db, has_screens),
                has_use_cases=has_use_cases,
                has_test_data=has_test_data,
            ),
            self.build_image_parts(options.screen_designs),
        )

    @staticmethod
    def _provided(options: GenerateOptions) -> list[str]:
        """The inputs this call has (BRD / manual, screenshots, DB schema, use cases): the only sources a case may cite."""
        return provided_sources(options.source_type, has_screens=bool(options.screen_designs),
                                has_db=bool(options.db_schema and options.db_schema.strip()),
                                has_use_cases=bool(options.use_cases and options.use_cases.strip()))

    def _user_prompt(self, options: GenerateOptions) -> str:
        return build_dynamic_user_prompt(provided=self._provided(options), 
            source_type=options.source_type, feature_name=options.feature_name, version_number=options.version_number,
            change_note=options.change_note, document_title=options.document_title, document_content=options.document_content,
            db_schema=options.db_schema, db_schema_filename=options.db_schema_filename, screen_designs=options.screen_designs,
            extra_inputs=self.extra_inputs(options),
        )

    def generate_two_pass(self, options: GenerateOptions) -> GenerateResult:
        """Pass 1: inventory every testable item. Pass 2: write cases per group. Audit: fill gaps."""
        t0 = time.monotonic()
        system_instruction, image_parts = self._common(options)
        inventory_raw = self.execute_with_retry(
            build_inventory_prompt(
                source_type=options.source_type, document_title=options.document_title, document_content=options.document_content,
                feature_name=options.feature_name, version_number=options.version_number, change_note=options.change_note,
                db_schema=options.db_schema, db_schema_filename=options.db_schema_filename, screen_designs=options.screen_designs,
                use_cases=options.use_cases, test_data_requirements=options.test_data_requirements,
            ),
            INVENTORY_SYSTEM_INSTRUCTION,
            image_parts,
        )
        inventory = parse_inventory(inventory_raw)
        if not inventory:
            raise LLMInvalidResponseError("Could not build the inventory of testable items from the BRD.")
        logger.info("Test inventory built", {"items": len(inventory["items"]), "requirements": len(inventory["requirements"])})

        base_prompt = self._user_prompt(options)
        lock = threading.Lock()
        parts: list[TestContractV1] = []
        counters = {"repairs": 0, "failed": 0}

        def run_group(items: list[dict]) -> None:
            try:
                contract, repairs, _, _ = self.call_and_parse(base_prompt + build_chunk_scope(items, inventory["requirements"]), system_instruction, image_parts, options)
                with lock:
                    counters["repairs"] += repairs
                    parts.append(contract)
            except LLMInvalidResponseError:
                with lock:
                    counters["failed"] += 1
                logger.warn("A group of items failed to generate; it will be retried in the gap-fill step", {"items": ",".join(i["id"] for i in items)})
            # any other LLMError (auth / quota / outage) affects every group: it propagates and stops the run

        groups = chunk_items(inventory["items"], env.GEN_ITEMS_PER_CALL)
        workers = max(1, min(env.GEN_CONCURRENCY, len(groups)))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gen") as pool:
            futures = [pool.submit(run_group, g) for g in groups]
            done, pending = wait(futures, return_when=FIRST_EXCEPTION)
            for f in done:
                if f.exception():
                    for p in pending:
                        p.cancel()
                    raise f.exception()  # type: ignore[misc]

        # Audit: any item no case claims goes back for one more round
        all_cases = [tc for c in parts for tc in c.testCases]
        uncovered = find_uncovered_items(inventory["items"], all_cases) if parts else inventory["items"]
        if not parts and counters["failed"] > 0:
            uncovered = inventory["items"]
        if uncovered:
            logger.info("Gap-fill for uncovered items", {"count": len(uncovered)})
            for group in chunk_items(uncovered, env.GEN_ITEMS_PER_CALL + 2):
                run_group(group)

        if not parts:
            raise LLMInvalidResponseError("No group of test cases could be generated.")
        ok, merged, errors = merge_contracts(parts, inventory, {"projectId": options.project_id, "documentId": options.document_id, "aiModel": self.active_model})
        if not ok or merged is None:
            raise LLMInvalidResponseError("Merged contract is invalid: " + "; ".join(errors or []))
        duration = _ms(t0)
        logger.info("Two-pass generation completed", {"items": len(inventory["items"]), "groups": len(groups), "failedGroups": counters["failed"],
                                                       "totalCases": len(merged.testCases), "durationMs": duration})
        return GenerateResult(contract=merged, scenarios=normalize_scenarios(inventory["items"]), model_used=self.active_model,
                              execution_duration_ms=duration, repair_attempts=counters["repairs"])

    def top_up_thin_result(self, raw_inventory: Optional[list], contract: TestContractV1, user_prompt: str,
                           system_instruction: str, image_parts: list[ImagePart], options: GenerateOptions) -> Optional[TestContractV1]:
        """The single call sometimes stops early. When its own inventory shows items with no case (or too few cases),
        send just those items back and merge the extra cases in. Never fails the run."""
        try:
            items = []
            for i in raw_inventory or []:
                if isinstance(i, dict) and i.get("id") and i.get("statement"):
                    items.append({
                        "id": str(i["id"]).upper(),
                        "requirementCode": str(i.get("requirementCode") or (contract.requirements[0].requirementCode if contract.requirements else "REQ-001")),
                        "kind": str(i.get("kind") or "rule"),
                        "statement": str(i["statement"]),
                    })
            if not items or not contract.requirements:
                return None
            per_item: dict[str, int] = {}
            for tc in contract.testCases:
                for tag in tc.tags:
                    m = _ITEM_TAG.match(tag.strip())
                    if m:
                        k = m.group(1).upper()
                        per_item[k] = per_item.get(k, 0) + 1
            if len(per_item) < len(items) * 0.4:
                return None  # the model did not tag cases; coverage cannot be judged
            thin = len(contract.testCases) < len(items) * 0.8
            need = [i for i in items if i["id"] not in per_item or (thin and per_item.get(i["id"], 0) <= 1)]
            if not need:
                return None
            logger.info("Top-up for a thin reply", {"items": len(items), "cases": len(contract.testCases), "requeued": len(need)})
            requirements = [{"requirementCode": r.requirementCode, "category": r.category, "summary": r.summary,
                             "description": r.description, "priority": r.priority} for r in contract.requirements]
            parts = [contract]
            for group in chunk_items(need, env.GEN_ITEMS_PER_CALL):
                try:
                    c, _, _, _ = self.call_and_parse(user_prompt + build_chunk_scope(group, requirements), system_instruction, image_parts, options)
                    parts.append(c)
                except LLMInvalidResponseError:
                    logger.warn("A top-up group failed; keeping what was generated", {"items": ",".join(i["id"] for i in group)})
                except LLMError:
                    break
            if len(parts) == 1:
                return None
            ok, merged, _ = merge_contracts(parts, {"requirements": requirements, "items": items},
                                            {"projectId": options.project_id, "documentId": options.document_id, "aiModel": self.active_model})
            if not ok or merged is None:
                return None
            logger.info("Top-up finished", {"before": len(contract.testCases), "after": len(merged.testCases)})
            return merged
        except Exception as err:  # noqa: BLE001 - a top-up must never fail the run
            logger.warn("Top-up skipped", {"error": str(err)})
            return None

    def call_and_parse(self, user_prompt: str, system_instruction: str, image_parts: list[ImagePart], options: GenerateOptions
                       ) -> tuple[TestContractV1, int, Any, Any]:
        """One model call with the bounded schema-repair loop. Returns (contract, repairs, impacted, inventory)."""
        raw = self.execute_with_retry(user_prompt, system_instruction, image_parts)
        parsed = self.parse_and_validate(raw, options)
        if not parsed.success and self.last_truncated:
            raise LLMInvalidResponseError("The model ran out of output space for this group.")
        repairs = 0
        while not parsed.success and repairs < self.max_repair_attempts:
            repairs += 1
            raw = self.execute_with_retry(build_repair_prompt(raw, parsed.errors or []), system_instruction)
            parsed = self.parse_and_validate(raw, options)
        if not parsed.success or parsed.contract is None:
            raise LLMInvalidResponseError("Invalid test contract: " + "; ".join(parsed.errors or []))
        return parsed.contract, repairs, parsed.impacted, parsed.inventory

    def generate_incremental(self, options: IncrementalOptions) -> IncrementalResult:
        """Update an existing suite after a BRD change: one call that returns only new cases plus the cases it affects."""
        t0 = time.monotonic()
        system_instruction, image_parts = self._common(options)
        prompt = build_incremental_prompt(
            source_type=options.source_type, feature_name=options.feature_name, previous_version=options.previous_version,
            new_version=options.version_number, change_note=options.change_note, document_title=options.document_title,
            document_content=options.document_content, diff_added=options.diff_added, diff_removed=options.diff_removed,
            existing_cases=options.existing_cases, db_schema=options.db_schema, db_schema_filename=options.db_schema_filename,
            screen_designs=options.screen_designs, extra_inputs=self.extra_inputs(options),
        )
        logger.info("Incremental generation", {"added": len(options.diff_added), "removed": len(options.diff_removed), "existingCases": len(options.existing_cases)})
        contract, repairs, impacted, inventory = self.call_and_parse(prompt, system_instruction, image_parts, options)
        return IncrementalResult(contract=contract, scenarios=normalize_scenarios(inventory), impacted=impacted,
                                 model_used=self.active_model, execution_duration_ms=_ms(t0), repair_attempts=repairs)

    def generate_single_pass(self, options: GenerateOptions) -> GenerateResult:
        """Original strategy: one call for everything."""
        t0 = time.monotonic()
        system_instruction, image_parts = self._common(options)
        logger.info("Initiating AI test case generation", {"model": self.model_name, "documentId": options.document_id,
                                                            "contentCharacterLength": len(options.document_content)})
        user_prompt = self._user_prompt(options)
        raw = self.execute_with_retry(user_prompt, system_instruction, image_parts)
        parsed = self.parse_and_validate(raw, options)
        if not parsed.success and self.last_truncated:
            # re-sending a huge truncated reply for "repair" is slow and cannot work; fail fast with guidance
            raise LLMInvalidResponseError(
                f"{self.active_model} ran out of output space before finishing. Try a shorter BRD, or split it into features and upload them separately."
            )
        repairs = 0
        while not parsed.success and repairs < self.max_repair_attempts:
            repairs += 1
            logger.warn("AI output failed schema validation; triggering bounded repair flow", {"attempt": repairs, "errors": parsed.errors})
            try:
                raw = self.execute_with_retry(build_repair_prompt(raw, parsed.errors or []), system_instruction)
                parsed = self.parse_and_validate(raw, options)
            except Exception as repair_error:  # noqa: BLE001
                logger.error("Failed during AI repair attempt", {"attempt": repairs, "error": str(repair_error)})
                break
        if not parsed.success or parsed.contract is None:
            raise LLMInvalidResponseError(
                f"The AI generated an invalid test contract after {repairs} repair attempts: " + "; ".join(parsed.errors or [])
            )
        self.log_inventory_coverage(parsed)
        topped = self.top_up_thin_result(parsed.inventory, parsed.contract, user_prompt, system_instruction, image_parts, options)
        contract = topped or parsed.contract
        duration = _ms(t0)
        logger.info("AI test case generation completed", {"model": self.model_name, "durationMs": duration, "repairAttempts": repairs,
                                                           "totalCases": len(contract.testCases), "totalRequirements": len(contract.requirements)})
        return GenerateResult(contract=contract, scenarios=normalize_scenarios(parsed.inventory), model_used=self.active_model,
                              execution_duration_ms=duration, repair_attempts=repairs, token_usage=parsed.token_usage)

    # ------------------------------------------------------------------ helpers
    def extra_inputs(self, options: GenerateOptions) -> str:
        """Optional inputs (locator file, use cases, test data notes); empty when none were supplied."""
        return build_extra_inputs_section(
            registry=options.registry, use_cases=options.use_cases, test_data_requirements=options.test_data_requirements,
            relevance_text=f"{options.feature_name or ''} {options.document_content[:20000]}",
        )

    def build_image_parts(self, screens: Optional[list[dict[str, Any]]]) -> list[ImagePart]:
        """Screen designs as inline images so a vision model actually sees them. Only PNG/JPEG/WebP; total capped."""
        parts: list[ImagePart] = []
        if not screens:
            return parts
        supported = {"image/png", "image/jpeg", "image/webp"}
        max_total = 14 * 1024 * 1024
        total = 0
        for idx, screen in enumerate(screens):
            mime = screen.get("mimeType")
            data = screen.get("imageBase64")
            if not data and screen.get("dataUrl"):
                m = re.match(r"^data:([^;]+);base64,(.+)$", screen["dataUrl"], re.S)
                if m:
                    mime = mime or m.group(1)
                    data = m.group(2)
            if not data or not mime:
                continue
            if mime not in supported:
                logger.warn("Skipping unsupported screen design image type", {"filename": screen.get("filename"), "mimeType": mime})
                continue
            if total + len(data) > max_total:
                logger.warn("Skipping screen design: image payload budget exceeded", {"filename": screen.get("filename")})
                continue
            total += len(data)
            parts.append({"text": f"Screen {idx + 1} image ({screen.get('filename') or 'design'}): {screen.get('description') or 'UI mockup'}"})
            parts.append({"inline_data": {"mime_type": mime, "data": data}})
        return parts

    def parse_and_validate(self, raw_text: str, options: GenerateOptions) -> ParsedContract:
        return parse_contract_response(raw_text, {"projectId": options.project_id, "documentId": options.document_id}, self.active_model, options.registry,
                                       provided=self._provided(options), doc_text=options.document_content)

    def log_inventory_coverage(self, parsed: ParsedContract) -> None:
        ids = [str((i or {}).get("id") or "").upper() for i in (parsed.inventory or []) if isinstance(i, dict)]
        ids = [i for i in ids if i]
        if not ids or parsed.contract is None:
            return
        covered = set()
        for tc in parsed.contract.testCases:
            for tag in tc.tags:
                m = _ITEM_TAG.match(tag.strip())
                if m:
                    covered.add(m.group(1).upper())
        missing = [i for i in ids if i not in covered]
        logger.info("Inventory coverage", {"items": len(ids), "covered": len(ids) - len(missing), "cases": len(parsed.contract.testCases)})
        if missing and len(covered) >= len(ids) * 0.4:
            logger.warn("Some inventory items have no test case (the reply may have been cut off)", {"missing": ",".join(missing)})
