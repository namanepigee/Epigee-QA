"""
The runtime multi-agent pipeline: the five runtime agents and their supervisor, built on LangGraph.
Public: get_orchestrator(), Orchestrator, describe_agents(), PIPELINE.
"""
from .agents import PIPELINE, describe_agents  # noqa: F401
from .core import Orchestrator, build_result, get_orchestrator, initial_steps  # noqa: F401
