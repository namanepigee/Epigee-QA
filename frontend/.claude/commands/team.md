---
description: Show the frontend's development agents and how the UI relates to the backend's runtime agents
---
Answer from this text only. Do not call tools or edit files.

FRONTEND DEVELOPMENT AGENTS (Claude Code, `.claude/agents/`; call by name or @agent-<name>):
| Agent | Does |
| ui-designer | designs screens before building (DESIGN mode) and audits UI changes (REVIEW mode); owns DESIGN.md; never edits code |
| frontend-dev | builds and fixes UI code + Vitest tests |

The frontend has NO runtime agents. The runtime agents (Test-case, Review, Locator, Script, Execution) live in the backend (`../backend/orchestrator/agents/`); the Pipeline screen starts them and shows what they do.
Backend development agents (in ../backend): backend-architect, locators-dev, test-generation-dev, scripts-dev, execution-dev, orchestrator-dev, backend-dev.

COMMANDS: /design "<screen>", /new-feature <name> "<what>", /change-feature <name> "<what>", /design-review [screen], /handoff, /team.
Finish with: "Details: AGENTS.md and DESIGN.md."
