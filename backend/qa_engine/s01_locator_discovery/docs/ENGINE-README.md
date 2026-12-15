# epigee-ai-qa

AI-assisted website QA: the discovery engine logs into a web application, explores its pages
and UI states without submitting or changing data, extracts interactive elements, generates and
validates Playwright locators (with an LLM as a bounded assistant), and stores everything in
SQLite as a locator registry. Test generation, execution and self-healing are planned.

Developers and AI agents: start with [CLAUDE.md](CLAUDE.md).

## Structure
```
epigee-ai-qa/
├── CLAUDE.md                     Development rules, status, agentic workflow
├── requirements.txt
├── .env / .env.example           URL, credentials, limits, LLM provider, output paths
├── .claude/                      Claude Code skills, subagents and settings (agentic workflow)
├── qa-engine/discovery-engine/   Engine source; main.py is the entry point
├── applications/admin-portal/    application-config.yaml (descriptive) + discovery_output/
└── docs/locator-discovery/       running-discovery.md, architecture.md, data-contracts.md
```

## Quick start (Windows PowerShell, from this folder)
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
copy .env.example .env        # then fill in APP_URL / APP_USERNAME / APP_PASSWORD
ollama pull qwen2.5:7b        # default LLM provider; Ollama should be running

# 1) log in once and save the session (no page traversal)
$env:APP_URL="https://<host>/<login>"; $env:MAX_PAGES="0"; $env:USE_SAVED_AUTH="false"; $env:PYTHONIOENCODING="utf-8"
.venv\Scripts\python.exe qa-engine\discovery-engine\main.py

# 2) discover one page with the saved session (repeat per page, one at a time)
$env:APP_URL="https://<host>/<page>"; $env:MAX_PAGES="1"; $env:USE_SAVED_AUTH="true"
.venv\Scripts\python.exe qa-engine\discovery-engine\main.py
```

Whole-website crawl, every environment variable, what `main.py` writes, how to check a run, and
the Python API: **[docs/locator-discovery/running-discovery.md](docs/locator-discovery/running-discovery.md)**.

Output goes to `applications/admin-portal/discovery_output/` (gitignored):
- `knowledge.db`: the source of truth; it accumulates across runs
- `auth_state.json`: a live session; treat it as a secret
- `discovery_report.json`: covers the last run only
- `pages/*.json`: rebuilt from the DB on every run

## Agentic workflow (Claude Code)

Start Claude Code in this folder and ask, for example:
- `Run discovery and improve the engine for Login: <url>, Bank Exchange Rate: <url>`
- `/discovery-report bank exchange page`
- `Add support for identifying custom dropdowns.`

See [CLAUDE.md](CLAUDE.md) §11 for the skills and subagents.

## Docs
- [Running discovery](docs/locator-discovery/running-discovery.md): setup, environment variables, run recipes, outputs, API usage
- [Architecture](docs/locator-discovery/architecture.md): how the engine works, plus the known-issue register (§17)
- [Data contracts](docs/locator-discovery/data-contracts.md): public API and schema 1.2 output format
