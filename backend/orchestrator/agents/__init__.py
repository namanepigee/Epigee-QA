"""
THE PIPELINE: the runtime agents, in the order the orchestrator runs them. This list IS the process.
To add, remove or reorder an agent, change this list (see AGENTS.md, "Add a runtime agent").
"""
from __future__ import annotations

from typing import Any, Optional

from ..types import RuntimeAgent
from .execution import execution_agent
from .locators import locators_agent
from .review import review_agent
from .scripts import scripts_agent
from .test_cases import test_cases_agent

# Locators FIRST: the test-case AI is given the real screens and elements found by discovery, so its steps name real things.
PIPELINE: list[RuntimeAgent] = [locators_agent, test_cases_agent, review_agent, scripts_agent, execution_agent]


def describe_agents(agents: Optional[list[RuntimeAgent]] = None) -> list[dict[str, Any]]:
    """A plain description of the agent team, for the API, the CLI and the Pipeline screen."""
    return [{"order": i + 1, "id": a.id, "name": a.name, "stage": a.stage, "goal": a.goal, "usesAI": a.uses_ai,
             "humanGate": a.human_gate, "tools": a.tools} for i, a in enumerate(agents or PIPELINE)]
