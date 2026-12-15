"""
PUBLIC API of stage 05, test execution: run a feature's Playwright (pytest) project, keep per-case results, render the
report. No AI. Other code imports ONLY from this file.
Development agent: execution-dev. Runtime agent: Execution agent (orchestrator/agents/execution.py).
"""
from .service import (  # noqa: F401
    cancel_project_run,
    get_project_run,
    list_project_runs,
    render_project_run_report,
    resolve_run_artifact,
    start_test_run,
)
