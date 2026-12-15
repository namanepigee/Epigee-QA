from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from qa_engine.s02_locator_registry import LocatorRegistry
from shared.contracts import TestContractV1


@dataclass
class GenerateOptions:
    project_id: str
    document_id: str
    document_title: str
    document_content: str
    source_type: Optional[str] = None  # BRD (default) or USER_MANUAL; changes the prompt guidance
    feature_name: Optional[str] = None
    version_number: Optional[int] = None
    change_note: Optional[str] = None
    db_schema: Optional[str] = None
    db_schema_filename: Optional[str] = None
    screen_designs: Optional[list[dict[str, Any]]] = None
    # optional extra inputs; every one may be missing
    registry: Optional[LocatorRegistry] = None
    use_cases: Optional[str] = None
    test_data_requirements: Optional[str] = None


@dataclass
class IncrementalOptions(GenerateOptions):
    previous_version: int = 0
    diff_added: list[str] = field(default_factory=list)
    diff_removed: list[str] = field(default_factory=list)
    existing_cases: list[dict[str, str]] = field(default_factory=list)


@dataclass
class GenerateResult:
    contract: TestContractV1
    model_used: str
    execution_duration_ms: int
    repair_attempts: int
    scenarios: Optional[list[dict[str, str]]] = None  # the AI's list of testable items
    token_usage: Optional[dict[str, int]] = None


@dataclass
class IncrementalResult:
    contract: TestContractV1
    impacted: Any
    model_used: str
    execution_duration_ms: int
    repair_attempts: int
    scenarios: Optional[list[dict[str, str]]] = None


class LLMProvider(Protocol):
    provider_name: str
    model_name: str

    def generate_test_cases(self, options: GenerateOptions) -> GenerateResult: ...

    # Optional: generate_incremental(options: IncrementalOptions) -> IncrementalResult
    # Optional: generate_text(prompt: str, system_instruction: str | None) -> str (used by stage 04 for check lines)
