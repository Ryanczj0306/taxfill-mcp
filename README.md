# taxfill-mcp

English · [简体中文](README.zh-CN.md)

**Your AI assistant prepares a paper U.S. tax return: taxfill fills the official PDFs, checks the math, and tells you exactly how to sign and mail it.**

![Status: pre-release](https://img.shields.io/badge/status-pre--release-orange)
![CI](https://github.com/Ryanczj0306/taxfill-mcp/actions/workflows/ci.yml/badge.svg)
![Tests: 27,339 passing](https://img.shields.io/badge/tests-27%2C339%20passing-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

> [!WARNING]
> taxfill-mcp is **not tax advice** and **not a tax preparer**. Everything it produces is a **review draft**: you check
> every number, sign every form, and file the return yourself. It does **not** e-file (paper print-and-mail, by design).
> It covers **individual** returns only, no company returns. MIT licensed, provided as-is **with no warranty**.

## What it does

The AI interviews and reasons with you; taxfill does the arithmetic, PDF field mechanics, consistency checks and filing logistics.

- **Guided interview to filled forms.** Your MCP agent (Claude Code, Claude Desktop/Cowork, Copilot, Codex CLI) asks
  the right questions, reads your W-2s and 1099s, and fills the official IRS and state PDFs. Unknown values stay blank; nothing is invented.
- **Math you don't have to trust an LLM for.** Tax figures come from a deterministic calc engine over cited, per-year tax
  data. The mandatory verify gate checks each form's own sums, cross-form consistency and clipped text, and compares the
  PDF with the engine's results your agent hands it; then the agent looks at every rendered page. Some forms have
  [no sums to check](docs/COVERAGE.md).
- **The last mile, done.** A plain-language bottom line, then a personal pay / print / sign / mail checklist.
- **Private and free.** taxfill runs on your computer and sends nothing about you anywhere: no cloud, no accounts, no
  telemetry. Its only download is blank forms from the tax agencies' own sites (or an exact Internet Archive copy when a state
  site blocks scripts), checksum-verified for a form with a pack (a form with no pack has its checksum recorded, not
  pinned). Your AI assistant does see the documents and answers you give it, under its provider's data policy; taxfill
  masks SSN-shaped values in its own error messages.

## Quickstart

> **Pre-release:** runs from a source checkout. It is **not on PyPI yet**, so `uvx taxfill-mcp` and the one-click
> `.mcpb` bundle are not available yet. Known gaps: [FAQ](docs/USER_GUIDE.md#faq).

You need [`uv`](https://docs.astral.sh/uv/) (it installs Python for you) and `git`.

**1. Install, check, try it offline.**

```bash
git clone https://github.com/Ryanczj0306/taxfill-mcp
cd taxfill-mcp
uv sync                 # creates the venv, installs the packages
uv run taxfill doctor   # offline setup check: every line [ok], [warn], [FAIL] or [info], with any fix under it
uv run taxfill demo     # a synthetic return through the real tools, offline, in a temporary folder
uv run taxfill tools    # lists every tool (your agent starts the server itself)
```

`taxfill doctor` never goes online and reads nothing about you; it exits 1 if anything FAILs. `taxfill demo` runs
fictitious taxpayers only, never touches your workspace and never downloads (`--list` shows the scenarios; what each
one shows and the results it must reach: [examples](docs/EXAMPLES.md)).

**2. Connect your agent** with the **absolute path** to the checkout, and install the workflow skill so the agent
follows taxfill's rules (you confirm every value before filling; the verify gate is mandatory).
`uv run taxfill doctor --clients` prints each config below with your real paths filled in (that output contains your
home-folder path, so keep it out of public issues).

- **Claude Code** — add the server for every project, then install the skill:
  ```bash
  claude mcp add --scope user taxfill -- uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill-mcp
  mkdir -p ~/.claude/skills/taxfill && cp skills/claude/SKILL.md ~/.claude/skills/taxfill/
  ```

- **Claude Desktop / Cowork** — merge this into the `mcpServers` object of `claude_desktop_config.json` (Settings →
  Developer → Edit Config) and restart the app; then, with code execution enabled, copy the `skills/claude` folder as
  `taxfill` (the folder must carry the skill's name), zip that folder and upload the ZIP as a skill
  ([how](https://support.claude.com/en/articles/12512180-use-skills-in-claude)):
  ```json
  { "mcpServers": { "taxfill": {
      "command": "uv",
      "args": ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"] } } }
  ```

- **Codex CLI** — add the server with `codex mcp add`, or put the same table in `~/.codex/config.toml` yourself; then
  copy [`skills/codex/AGENTS.md`](skills/codex/AGENTS.md) into the folder you run Codex from (or `~/.codex/AGENTS.md`):
  ```bash
  codex mcp add taxfill -- uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill-mcp
  ```
  ```toml
  [mcp_servers.taxfill]
  command = "uv"
  args = ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"]
  ```

- **VS Code (GitHub Copilot)** — save this in Copilot's own MCP file, `~/.copilot/mcp-config.json`
  (`$COPILOT_HOME/mcp-config.json` if you set `COPILOT_HOME`), for every workspace, or in a `.mcp.json` at the root of
  one workspace; both take a top-level `mcpServers` object ([VS Code docs](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration)).
  Then copy [`skills/copilot/instructions.md`](skills/copilot/instructions.md) to `.github/copilot-instructions.md` in
  the workspace you open:
  ```json
  { "mcpServers": { "taxfill": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"],
      "tools": ["*"] } } }
  ```
  An older `.vscode/mcp.json` with a `"servers"` object is the format of VS Code's Local harness, which is deprecated
  and will be removed in February 2027: use the files above for a new setup.

**3. Ask your agent:** *"Help me prepare my 2025 federal return."* Filling in the
[intake worksheet](docs/INTAKE_WORKSHEET.md) first makes the interview faster.

Tools not showing up? Run `uv run taxfill doctor` and fix any `[FAIL]` line first, check that the path is absolute,
and fully restart the client; if Claude Desktop reports `spawn uv ENOENT`, set `"command"` to the full path printed
by `which uv`. More: [troubleshooting](docs/USER_GUIDE.md#troubleshooting).

## Without an AI assistant: in your browser, or as a Mac app (in development)

`taxfill web` is a local app in Chinese and English, not released: it runs from this checkout, or as a Mac app that you build from it. So far it
asks about your visa, days in the U.S. and household in plain questions, says which federal form that points to and why
(or which fact is missing), and keeps the figures you copy from a W-2, 1099 and other tax papers. Where its rules cover
your facts, it fills in the forms of a 2025 federal return and explains every amount beside the page, for you to check one
by one; then it makes a PDF that you sign and mail yourself, or a draft marked as not checked. For 2026 it gives an
estimate on the official forms, from your latest pay stub until the W-2 comes; every page of it is marked as not for
filing, and it lists what to wait for and by when. It also checks a 2025
federal return you have already filed. You type in its main lines, or the app reads the PDF your tax program saved; it
compares them with your papers, works out the tax again, gives reasons and sources, and fills in an amended return for
you to check. For a couple of whom at least one was not a tax resident all year, it shows the joint return by choice
(section 6013) beside the returns without it, and leaves the choice to the two of them. It works out the cost of sold shares that
came from an employer (RSUs, ESPP, options), and the interest from bank deposits abroad in dollars; what it refuses, and where its
figures can still be wrong, is in [its limits](docs/dev/WEB_LIMITS.md). There is also a practice run on a
made-up person. For 2025 it also works out the state tax of California and New York, for people who lived there all
year with only wages, interest and dividends, and makes a draft to copy from. It leaves out all other state tax and sends nothing. It answers only on your own computer (127.0.0.1). The one-page
[guide](docs/web-app/GUIDE.md) says how to use and remove it;
how to build it: [browser](docs/USER_GUIDE.md#the-web-app-taxfill-web), [Mac app](desktop/README.md).

## How a session works

```
INTAKE → EXTRACT & CONFIRM → ESTIMATE & ROADMAP → RESIDENCY & SCOPE → POSITIONS → FILL → VERIFY → SUMMARY → FILE & PAY
```

You confirm every extracted value before filling and approve the summary before printing. Each position you take is
recorded with its authority in `RECONCILIATION.md`, your audit trail. Progress is saved in a local workspace
(`~/taxfill-workspace/<year>/`), so you can resume days later.

## What it covers

| | Coverage |
|---|---|
| **Federal forms** | Form 1040 with its schedules and attachments for TY2023–2025, Form 1040-NR from TY2022, Form 8843 from TY2019 — 155 packs, including TY2026 planning drafts |
| **Federal tax law** | 2019–2026 (2026 is planning-only) |
| **State forms** | Resident returns for 42 of the 42 income-tax jurisdictions in TY2025, 41 in TY2024, all 42 in TY2023; separate nonresident returns for CA and NY — [check your state](docs/COVERAGE.md#state-forms) |
| **Print-and-hand-fill** | 13 state-return worksheets for years whose form is not a fillable PDF (CT, HI, NM, SC; WV for 2025) — the values are stamped onto the official blank |
| **FBAR** | A FinCEN Form 114 worksheet, for keying into FinCEN's BSA E-Filing System (the FBAR is e-filed, never mailed with the return) |
| **State tax law** | All 50 states + DC, 2023–2025 (2026: 3 jurisdictions so far) |
| **Documents read** | 29 tax-document kinds (W-2, 1099s, 1098s, 1042-S, …) |
| **Not covered** | Company returns: Forms 1065, 1120, 1120-S and 5472. A business you run in your own name goes on Schedule C of Form 1040, from the income and expenses you give |

TY2026 is for planning only until the IRS has published all 2026 forms and instructions: `fill_form` fills the 1040-ES
vouchers and refuses every other 2026 form. As of December 23, 2026, seven packs still use drafts, including Form 8949.
Full form-by-year matrix: [docs/COVERAGE.md](docs/COVERAGE.md).

## Read more

| If you want to… | Read |
|---|---|
| Gather your documents first | [Intake worksheet](docs/INTAKE_WORKSHEET.md) · [中文版](docs/INTAKE_WORKSHEET.zh-CN.md) |
| Try it offline: synthetic taxpayers through the real tools, with the results each must reach | [Examples](docs/EXAMPLES.md) (`uv run taxfill demo`) |
| See the nine steps, a sample return, troubleshooting, privacy, FAQ | [User guide](docs/USER_GUIDE.md) |
| Look up the 23 MCP tools, the 50 calc ops, or the `taxfill` CLI for non-MCP agents | [Tools reference](docs/TOOLS.md) |
| Browse all docs, including maintainer docs | [Docs index](docs/README.md) · [`docs/dev/`](docs/dev/) |
| Make your first contribution (synthetic data only) | [Your first contribution](.github/CONTRIBUTING.md#your-first-contribution) |
| Contribute a form pack or state knowledge | [CONTRIBUTING](.github/CONTRIBUTING.md) · [Pack-authoring guide](docs/dev/CONTRIBUTING-PACKS.md) |
| Report a bug, a wrong number or a missing form (no real data) | [New issue](https://github.com/Ryanczj0306/taxfill-mcp/issues/new/choose) |
| Report a security or privacy issue privately | [SECURITY](.github/SECURITY.md) |

**Repo layout:** `packages/core` (pure-Python engine) · `packages/mcp-server` (thin MCP wrapper plus the `taxfill` CLI) ·
`packages/web` (the local web app) · `desktop` (the Mac app around it) · `formpacks/` (per-form field maps as YAML) ·
`knowledge/` (per-year tax law as cited YAML) · `skills/` (agent instructions) · `scripts/` (maintainer tooling). Coverage grows by adding data packs, not engine code; blank PDFs are fetched at runtime, never stored here.

## License

[MIT](LICENSE). Provided as-is, with no warranty. Not tax advice; you review, sign and file your own return.
