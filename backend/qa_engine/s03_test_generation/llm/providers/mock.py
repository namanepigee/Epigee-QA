"""Deterministic provider for development and tests: no network, no cost."""
from __future__ import annotations

import time
from datetime import datetime, timezone

from shared.contracts import validate_test_contract

from ...generation.sources import provided_sources
from ..errors import LLMInvalidResponseError, LLMRateLimitError
from ..types import GenerateOptions, GenerateResult


class MockLLMProvider:
    provider_name = "mock"
    model_name = "mock-test-engine-v1"

    def __init__(self, *, simulate_transient_error: bool = False, simulate_invalid_json: bool = False, simulate_broken_requirements: bool = False):
        self.simulate_transient_error = simulate_transient_error
        self.simulate_invalid_json = simulate_invalid_json
        self.simulate_broken_requirements = simulate_broken_requirements

    def generate_test_cases(self, options: GenerateOptions) -> GenerateResult:
        t0 = time.monotonic()
        if self.simulate_transient_error:
            raise LLMRateLimitError("Simulated 429 rate limit error in mock provider")
        if self.simulate_invalid_json:
            raise LLMInvalidResponseError("Malformed JSON response returned by mock provider")
        requirement_code = "REQ-BROKEN-GHOST" if self.simulate_broken_requirements else "REQ-MOCK-001"
        has_db = bool(options.db_schema and options.db_schema.strip())
        has_screens = bool(options.screen_designs)

        pre = ["Active authenticated session"]
        post: list[str] = []
        if has_db:
            pre.append("Database seeded: accounts table initialized with valid schema record")
            post.append("Database asserted: user_audit_logs record created with matching session token")

        steps = [
            {"stepNumber": 1, "action": "navigate", "description": "Open profile dashboard", "locator": None, "requiresDiscovery": False,
             "inputData": "/profile", "expectedResult": "Dashboard page loads", "timeoutMs": 8000, "assertions": []},
            {"stepNumber": 2, "action": "assert", "description": "Verify profile greeting header",
             "locator": {"strategy": "text", "value": "Profile Dashboard", "alternatives": [{"strategy": "role", "value": "heading"}]} if has_screens
             else {"strategy": "unresolved_discovery", "value": "DISCOVERY_REQUIRED: profile_heading", "alternatives": []},
             "requiresDiscovery": not has_screens, "expectedResult": "Heading displays user name as shown in screen design", "timeoutMs": 5000, "assertions": []},
        ]
        if has_db:
            steps.append({"stepNumber": 3, "action": "assert", "description": "Verify database state persistence for user profile record", "locator": None,
                          "requiresDiscovery": False, "inputData": "SELECT status, updated_at FROM accounts WHERE user_id = :userId",
                          "expectedResult": "Record verified in database schema: user status is ACTIVE and updated_at is recent", "timeoutMs": 5000, "assertions": []})

        payload = {
            "schema_version": "1.0.0",
            "metadata": {"projectId": options.project_id, "documentId": options.document_id,
                         "generatedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                         "aiModel": self.model_name, "totalRequirements": 1, "totalCases": 1, "ambiguityFlagCount": 0},
            "requirements": [{
                "id": "req_mock_1", "requirementCode": "REQ-MOCK-001", "category": "Account Management",
                "summary": f"Mock requirement generated from {options.document_title}",
                "description": "User must be able to view their profile dashboard.",
                "acceptanceCriteria": ["Dashboard displays within 1s", "Avatar is visible"], "priority": "High",
                "sourceSection": "1.0 Overview", "sourcePage": 1, "isAmbiguous": False, "assumptions": ["User is authenticated"],
            }],
            "testCases": [{
                "id": "tc_mock_1", "stableCode": "TC-MOCK-001", "requirementCodes": [requirement_code],
                "title": "Verify profile dashboard renders correctly", "description": "Validates profile page loading and greeting message",
                "type": "E2E", "priority": "P1", "preConditions": pre, "postConditions": post, "assumptions": [],
                "expectedResult": "Profile dashboard loads and user greeting header displays correctly",
                "actualResult": "Pending execution", "statusReasoning": "Ready for test execution baseline",
                "automationReadiness": "READY_FOR_AUTOMATION" if has_screens else "REQUIRES_DISCOVERY", "status": "DRAFT",
                "tags": ["smoke", "profile", *(["database"] if has_db else []), *(["ui-verified"] if has_screens else []),
                         *[f"source:{n}" for n in provided_sources(options.source_type, has_screens=has_screens, has_db=has_db)]],
                "testData": [], "steps": steps, "assertions": [], "version": 1, "isApproved": False,
            }],
        }
        v = validate_test_contract(payload)
        if not v.success or v.data is None:
            raise LLMInvalidResponseError(f"Mock contract failed schema validation: {', '.join(v.errors or [])}")
        return GenerateResult(contract=v.data, model_used=self.model_name, execution_duration_ms=int((time.monotonic() - t0) * 1000),
                              repair_attempts=0, token_usage={"promptTokens": 250, "candidateTokens": 380, "totalTokens": 630})
