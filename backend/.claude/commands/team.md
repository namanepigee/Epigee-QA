---
description: Show the backend's two agent teams - development agents (build the code) and runtime agents (run the product)
---
Answer from this text only. Do not call tools or edit files. Show two short tables, then the commands.

DEVELOPMENT AGENTS (Claude Code, `.claude/agents/`; they write and fix code; call them by name or @agent-<name>):
| Agent | Owns |
| backend-architect | read-only plans and reviews against ARCHITECTURE.md |
| locators-dev | qa_engine/s02_locator_registry (+ the s01 wrapper around the teammate's discovery engine) |
| test-generation-dev | qa_engine/s03_test_generation (the only AI stage) |
| scripts-dev | qa_engine/s04_script_generation |
| execution-dev | qa_engine/s05_test_execution |
| orchestrator-dev | orchestrator/ (runtime agents, runners) + pipeline API |
| backend-dev | api/, shared/, prisma/, tooling |

RUNTIME AGENTS (code in orchestrator/agents/; they run for the end user, in this order; `python manage.py pipeline agents`):
| # | Agent | Stage | AI | Can wait for a person |
| 1 | Test-case agent | 03 | yes (skipped if cases exist) | no |
| 2 | Review agent | 03 | no | yes: approval |
| 3 | Locator agent | 02 | no | yes: locator file, URL/login |
| 4 | Script agent | 04 | no (optional AI wording) | no |
| 5 | Execution agent | 05 | no | no |
Supervisor: the orchestrator (orchestrator/core.py) runs them through project runner -> feature runner -> step runner.

COMMANDS: /plan "<idea>", /new-feature <name> "<what>", /change-feature <name> "<what>", /fix-pipeline locators|cases|scripts|runs|orchestrator "<problem>", /handoff, /team.
Finish with: "Details: AGENTS.md."
