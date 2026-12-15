"""Action vocabulary, locator strategies and assertion definitions of the test-case contract (v1)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field

from .base import ZModel, opt

# navigate -> page.goto(url); click; fill; select; check; uncheck; wait_for; assert -> expect(...); hover; press_key; scroll
ActionVocabulary = Literal["navigate", "click", "fill", "select", "check", "uncheck", "wait_for", "assert", "hover", "press_key", "scroll"]
ACTIONS = ["navigate", "click", "fill", "select", "check", "uncheck", "wait_for", "assert", "hover", "press_key", "scroll"]

# Never invent selectors for an uninspected UI: unresolved targets use 'unresolved_discovery'.
LocatorStrategy = Literal["testid", "css", "xpath", "role", "text", "placeholder", "unresolved_discovery"]


class AlternativeLocator(ZModel):
    strategy: LocatorStrategy
    value: str = Field(min_length=1)


class LocatorDefinition(ZModel):
    strategy: LocatorStrategy
    value: str = Field(min_length=1, description="Locator value is required")
    description: Optional[str] = opt()
    alternatives: list[AlternativeLocator] = Field(default_factory=list)


AssertionType = Literal["VISIBILITY", "TEXT_EQUALS", "URL_CONTAINS", "ATTRIBUTE_EQUALS", "ELEMENT_COUNT", "STATE"]
AssertionOperator = Literal["EQUALS", "NOT_EQUALS", "CONTAINS", "MATCHES_REGEX", "GREATER_THAN", "EXISTS"]


class AssertionDefinition(ZModel):
    id: Optional[str] = opt()
    stepId: Optional[str] = opt()
    assertionType: AssertionType
    operator: AssertionOperator = "EQUALS"
    locator: Optional[LocatorDefinition] = opt()
    expectedValue: str
    description: str = Field(min_length=1)
    isCritical: bool = True
