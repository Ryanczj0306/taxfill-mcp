# Documentation

New here? Start with the [project README](../README.md) ([简体中文](../README.zh-CN.md)), then the user guide.

## Using taxfill

| Page | What's in it |
|---|---|
| [User guide](USER_GUIDE.md) | Install and connect (with the MCP config for each client), `taxfill doctor`, `taxfill demo`, how a session works, what to prepare, a sample first return, privacy, troubleshooting, FAQ |
| [Web app guide](web-app/GUIDE.md) · [中文版](web-app/GUIDE.zh-CN.md) | One page for people who use `taxfill web` or the Mac app: open it, use it, delete the data, remove it |
| [Examples](EXAMPLES.md) | The synthetic `taxfill demo` scenarios: what each shows and the results it must reach, offline |
| [Intake worksheet](INTAKE_WORKSHEET.md) · [中文版](INTAKE_WORKSHEET.zh-CN.md) | Everything to gather before you start, as a fill-in checklist |
| [Coverage](COVERAGE.md) | Every supported form by tax year, federal and state — generated from the packs |
| [Tool reference](TOOLS.md) | The MCP tools and calc ops, and the `taxfill` shell CLI for agents without MCP |
| [Agent skills](../skills/) | The workflow instructions for Claude, Codex and Copilot |

## Contributing and maintaining

| Page | What's in it |
|---|---|
| [Contributing](../.github/CONTRIBUTING.md) | Ground rules, [your first contribution](../.github/CONTRIBUTING.md#your-first-contribution), dev setup, the pitfall rule, testing, the PII rule |
| [Issue forms](../.github/ISSUE_TEMPLATE/) | Bug report, wrong number (pitfall report), form or state request, setup or docs — synthetic data only; security problems go to private reporting |
| [Pack-authoring guide](dev/CONTRIBUTING-PACKS.md) | How a new form or tax year goes from blank PDF to audited pack |
| [Form-pack conventions](../formpacks/CONVENTIONS.md) | The binding rules every `pack.yaml` follows, and which test enforces each |
| [Design spec](dev/DEV_PLAN.md) | The single source of truth for the design |
| [Roadmap](dev/ROADMAP.md) | The remaining work, as the current plan |
| [History](dev/HISTORY.md) | How the completed phases were built |
| [Field notes](dev/FIELD_NOTES.md) | Gaps found by driving an agent end to end through hypothetical demo cases |
| [Web app: decisions](dev/adr/ADR-0003-local-web.md) · [contract](dev/WEB_CONTRACT.md) · [progress](dev/WEB_PROGRESS.md) · [limits](dev/WEB_LIMITS.md) | The local web app, `taxfill web`: what was decided, its routes and rules, how far it is, and what it does not work out |
| [Publishing](dev/PUBLISHING.md) | The release runbook (PyPI, the `.mcpb` bundle), with the offline pre-flight `scripts/release_check.py` |
| [Changelog](CHANGELOG.md) | What each release contains |
| [Acceptance test](dev/ACCEPTANCE.md) | The v0.1 ship gate: a non-developer reaches a filled form in under 20 minutes |
| [Demo storyboard](dev/DEMO.md) | The planned demo GIF |
| [Security policy](../.github/SECURITY.md) | How to report a vulnerability privately |

## Repository layout

```
taxfill-mcp/
├── packages/
│   ├── core/          # pure-Python engine: intake, residency, calc, fill, verify, render, workspace
│   │   └── tests/     # unit + integration tests; evals/ holds the end-to-end synthetic scenarios
│   ├── mcp-server/    # thin MCP wrapper (stdio) + the `taxfill` CLI; bundle/ is the .mcpb recipe
│   ├── web/           # the local web app, `taxfill web` (in development); frontend/ is its React source
│   └── conftest.py    # shared pytest fixtures and the freshness-quarantine hook
├── desktop/           # the Mac app around `taxfill web`: its shell, its build and its tests
├── formpacks/         # per-form field maps + verifier relations (federal/<year>/<form>, states/<st>/<year>/<form>)
├── knowledge/         # per-year tax law as cited YAML: federal, states, treaties, sources, pitfalls
├── skills/            # agent workflow instructions (Claude, Codex, Copilot)
├── scripts/           # maintainer tooling: count sync, drift and finals checks, pack scaffolding
└── docs/              # this folder; dev/ holds the maintainer docs
```

The engine is form- and jurisdiction-agnostic: federal and state forms share one `pack.yaml` schema, so coverage
grows by adding data packs, never by changing engine code. Blank PDFs are downloaded at runtime from the tax agencies' own sites
(or an exact Internet Archive copy when a state site blocks scripts) and checksum-verified for a form with a pack (a form
with no pack has its checksum recorded, not pinned) — never stored in the repo.
