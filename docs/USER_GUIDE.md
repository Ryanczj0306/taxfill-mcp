# User guide

> **Not tax advice, not a tax preparer.** Everything taxfill produces is a **review draft**: you review every number,
> sign every form and file the return yourself, on paper (no e-filing, by design). MIT licensed, with no warranty.

**Contents:** [What it is](#what-it-is-and-is-not) · [Install and connect](#install-and-connect) ·
[Check your setup](#check-your-setup-taxfill-doctor) · [Try it offline](#try-it-offline-taxfill-demo) ·
[The web app](#the-web-app-taxfill-web) · [How a session works](#how-a-session-works) · [What to prepare](#what-to-prepare) ·
[Your first return](#your-first-return-in-15-minutes) · [Privacy](#privacy-in-plain-words) ·
[Troubleshooting](#troubleshooting) · [FAQ](#faq)

## What it is (and is not)

**It is:**

- **Free and open source** (MIT).
- **Runs entirely on your computer.** No cloud, no accounts, no telemetry.
- A set of MCP tools that give any AI agent (Claude Desktop/Cowork, Claude Code, Copilot, Codex CLI, ...) a guided tax interview, deterministic PDF form filling, a mandatory verification gate, and a personalized print-sign-mail-pay checklist.
- A pile of **versioned form and jurisdiction knowledge** (field maps, math relations, mailing addresses, state rules) shipped as data, so agents stop rediscovering it every session.

**It is not:**

- A tax preparer or a tax-advice engine. The agent and the user decide positions; the server validates mechanics.
- An e-filing service. Output is a paper return you print, sign, and mail — by design.
- A tool for company returns. It prepares individual returns only; Forms 1065, 1120, 1120-S and 5472 are not supported.
- A guarantee of correctness. Every output is a draft for **your** review.

**Who it's for.** Tax prep with an LLM agent works well today only when an expert checks every step. taxfill-mcp turns that expertise into infrastructure: structured intake, deterministic filling, automated verification, and filing logistics that **any** MCP-capable agent can use, for anyone who has tax documents and an AI assistant.

## Install and connect

You need [`uv`](https://docs.astral.sh/uv/) (it bootstraps Python for you) and `git`.

```bash
git clone https://github.com/Ryanczj0306/taxfill-mcp
cd taxfill-mcp
uv sync                 # creates the venv, installs the packages
uv run taxfill doctor   # offline setup check (next section)
uv run taxfill demo     # a synthetic return through the real tools, offline (see "Try it offline")
```

Then point your agent at it — always with the **absolute path** to the checkout — and install the workflow skill.
The skill is what teaches the agent taxfill's rules (confirm every extracted value before filling, never invent a
number, the mandatory verify gate), so do not skip it. You do not have to type the paths:
`uv run taxfill doctor --clients` prints every block below with your checkout's absolute path filled in. That output
contains your home-folder path, so copy it into your client's config, not into a public issue.

- **Claude Code** — `--scope user` makes the server available in every folder (the default scope is only the
  current directory), and the skill goes in your personal skills folder:

  ```bash
  claude mcp add --scope user taxfill -- uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill-mcp
  mkdir -p ~/.claude/skills/taxfill && cp skills/claude/SKILL.md ~/.claude/skills/taxfill/
  ```

  `claude mcp list` shows the server's status, and `/mcp` inside Claude Code does the same.

- **Claude Desktop / Cowork** — open the config with Settings → Developer → Edit Config (the file is
  `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS, `%APPDATA%\Claude\claude_desktop_config.json`
  on Windows), add the server, and fully quit and restart the app. Desktop apps often do not see your shell's `PATH`: if the server
  fails with `spawn uv ENOENT`, replace `"uv"` with the full path printed by `which uv`. Then add the skill: copy the
  `skills/claude` folder as `taxfill` (the folder must carry the skill's name), zip that folder and upload the ZIP as a custom skill ([how](https://support.claude.com/en/articles/12512180-use-skills-in-claude); code execution must be enabled).

  ```json
  { "mcpServers": { "taxfill": {
      "command": "uv",
      "args": ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"] } } }
  ```

- **Codex CLI** — Codex keeps its MCP servers in `~/.codex/config.toml` (a trusted project can also have its own
  `.codex/config.toml`). Add taxfill with one command, or write the table yourself:

  ```bash
  codex mcp add taxfill -- uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill-mcp
  ```

  ```toml
  [mcp_servers.taxfill]
  command = "uv"
  args = ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"]
  ```

  Then copy [`skills/codex/AGENTS.md`](../skills/codex/AGENTS.md) into the folder you run Codex from (or
  `~/.codex/AGENTS.md` for every folder).

- **VS Code (GitHub Copilot)** — Copilot reads MCP servers from two files of its own, both with a top-level
  `"mcpServers"` object: `~/.copilot/mcp-config.json` for every workspace (`$COPILOT_HOME/mcp-config.json` when
  `COPILOT_HOME` is set), and `.mcp.json` at the root of one workspace (VS Code's **MCP: Add Server** offers that
  file only with the experimental setting `chat.mcp.workspaceRootConfig.enabled`). The user file is the one to use:
  the entry holds the absolute path to your checkout, so keep it out of a repository you share. `"type": "stdio"`
  and `"tools": ["*"]` follow VS Code's own stdio example; `["*"]` makes all of taxfill's tools available and does
  not bypass tool approvals:

  ```json
  { "mcpServers": { "taxfill": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"],
      "tools": ["*"] } } }
  ```

  VS Code's [MCP configuration reference](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration) (updated
  12/15/2026): "For new Copilot configurations, use these native destinations, not `.vscode/mcp.json` or profile
  `mcp.json`." Those older files use a `"servers"` object and belong to the Local harness, and "The Local harness is
  deprecated and will be removed in February 2027."

  Then copy [`skills/copilot/instructions.md`](../skills/copilot/instructions.md) to
  `.github/copilot-instructions.md` in the workspace you open.

Then ask your agent something like *"Help me prepare my 2025 federal return."* — it starts the interview.

**Coming with v0.1 (once published to PyPI):**

- **Claude Desktop / Cowork** — an MCPB bundle (`taxfill.mcpb`), meant to install with a double-click for non-technical users. It is untested in Claude Desktop so far.
- **Claude Code:** `claude mcp add --scope user taxfill -- uvx taxfill-mcp` (`uvx` bootstraps Python; no checkout needed).

A 60-second demo GIF lands with v0.1.

### Check your setup: `taxfill doctor`

`uv run taxfill doctor` (run in the checkout) checks, **offline and read-only**, everything the server needs: your
Python and the installed packages (matching versions, the MCP SDK below 2), the bundled tax data, that the server
starts and lists its tools, that your workspace folder can be written, the blank-form cache and `uv`. It never goes
online, never lists your workspace and never reads your files: the only files it opens are the cached public blank
forms, each looked up by name (an installed package keeps that cache in the workspace's `.cache/blanks`). Its first
line says so:

```
taxfill doctor — offline check; no network, nothing about you is read
```

Every check prints one line, `[ok]`, `[warn]`, `[FAIL]` or `[info]`, named by its id: `python`, `dependencies`,
`versions`, `mcp-sdk`, `data`, `server`, `workspace`, `blank-cache` and `uv`, then two `[info]` lines, `network`
(never tested: doctor stays offline) and `install` (how your MCP client starts the server). A check with something
to do prints its fix indented under it (`fix: …`). The last line, `Result: …`, sums them up: when nothing FAILs
it reads `Result: ready (0 problems, 0 warnings)` (or with the number of warnings), otherwise
``Result: 2 problems — fix the [FAIL] lines above, then run `taxfill doctor` again`` (with the number of problems).
It exits **0** when nothing FAILs (warnings are fine), **1** when something does, and **2** on a mistyped option.

- `taxfill doctor --json` gives the same report as JSON. Both outputs show your home folder as `~`, so they are
  safe to paste into an issue.
- `taxfill doctor --clients` adds the copy-paste MCP configs above, for Claude Code, Claude Desktop / Cowork,
  Codex CLI and VS Code (Copilot), with **absolute paths** — it warns that the output contains your home-folder
  path; keep it out of public issues.
- `taxfill --version` prints the installed versions: `taxfill <version> (taxfill-core <version>)`.

### Try it offline: `taxfill demo`

`uv run taxfill demo` runs a fictitious taxpayer (the `w2-single` scenario, unless `--scenario` names another)
through the **real** tools, start to finish, and checks every result against the outcome written down for it. Nothing about you is involved: the people are made up (SSNs in the
never-issued 999-88 range, "Example" employers), the workspace is a temporary folder that is deleted afterwards
(never your own `taxfill-workspace`), and nothing is downloaded — a fill step runs only when its official blank is
already cached; otherwise the step prints `skip` and the outcomes it would have checked print `[skip]`.

- `--list` shows the scenarios, and `--scenario <id>` runs one of them; [the examples page](EXAMPLES.md) says
  what each one shows and the figures it must reach.
- `--steps` prints each step's tool and JSON arguments as a ready `taxfill call` command line, so you can run the
  example by hand, one tool at a time. Each line starts the way your install runs `taxfill`: from a source checkout,
  where `uv run` does not put `taxfill` on your `PATH`, that is `uv run taxfill` inside the checkout and
  `uv run --project <checkout> taxfill` anywhere else; an installed `taxfill` is used as it is. The commands
  doctor's `Next:` line suggests start the same way.
- `--json` gives machine-readable output, and `--keep` keeps the temporary folder so you can look at what the
  tools wrote.

It exits **0** when every expected result holds, **1** on a mismatch or a tool error, and **2** for an unknown
scenario.

## The web app: `taxfill web`

A local app in your browser, in Chinese and English, for people with no AI assistant. It is in development and not
released. On one page, for people: [guide](web-app/GUIDE.md) · [使用说明](web-app/GUIDE.zh-CN.md). So far it has:

- a start page with a practice run and four cards: a 2026 return (an estimate only), a 2025 checkup, amending an earlier
  return, and a 2025 return;
- creating and deleting returns, in the same workspace the CLI and your agent use;
- questions about your status, visa history, days in the U.S., household, states and earlier returns. Answers save as you
  go, "I don't know" is an answer, and you can stop at any time and go on later;
- what the answers mean: resident, nonresident or a split year, with the federal form, the reasons and the IRS sources.
  While a fact is missing it names that fact and no form. It explains choices such as the First-Year Choice and never
  makes one for you;
- typing in the boxes of your W-2, 1042-S, 1099s and other tax papers, with a note when boxes do not fit together. It
  asks for no SSN and refuses text that looks like one;
- the 2025 checkup of a federal return you have already filed. You type in its main lines, or the app reads the PDF your
  tax program saved (not a scan or a photo). It compares them with your papers, works out the tax again where its rules
  cover your facts and otherwise says why there is no figure, gives reasons and IRS sources, and drafts what an amended
  return (Form 1040-X) would say;
- the forms of a 2025 return, new or amended, where those rules cover your facts: each page as it will be printed, and
  beside it what every amount is and where it comes from. You confirm the amounts one by one, and when something behind one
  changes, it asks again for exactly the places that rest on it;
- a PDF of these forms to sign and mail. Your SSN or ITIN, address and bank account are typed for this file and stored
  nowhere. While something is not looked at or not answered, each page says "DRAFT - NOT CHECKED - DO NOT FILE". A list
  of steps goes with it: sign, put together, pay, where to mail it and by when. If you have to send Form 8843, the app
  says so even when it can give no figures;
- the joint return by choice (IRC 6013(g) and (h)) for a couple of whom at least one was not a tax resident all year: whether
  it is open to them and why not, what it means, and the figures with it and without it beside each other. Both are asked, and
  nothing is picked for them. If they choose it, the app fills in the joint return with the statement that both sign. If the
  return has to wait for a First-Year Choice, it says until when, and what Form 4868 takes. It gives no figure where another
  country taxes pay for work abroad, where one of them claims to live in another country under a tax treaty, or for a choice
  that is made or still in force once a spouse has died;
- shares that came from your employer (RSUs, restricted stock, ESPP, options) and were sold: it works out their cost, because the
  Form 1099-B often leaves out what was already taxed as pay, and moves the loss of a wash sale. A page for the IRS explains the cost
  sale by sale. Where one Form 1099-B stands for many lots, you add the broker's list of the sales;
- interest from bank deposits abroad: you type it in the currency of the account, and the app changes it into dollars. It says
  whether the report about accounts abroad (FBAR) or Form 8938 is due. You send the FBAR and get Form 8938 yourself. It gives no figure
  for funds, wealth management products, shares or insurance abroad;
- the 2026 estimate, where those rules cover your facts: what will probably come out, on the official forms. Until the
  W-2 comes, your latest pay stub stands in for it, with the pay days still to come in the year. The app says what the
  estimate counts on, which forms still rest on an IRS draft, and which credits the IRS may not pay out to you. If you
  will owe $1,000 or more, it says until when a payment ahead can still lower a penalty. You can save a PDF to keep. It
  asks for no SSN, address or bank account, and every page of the PDF is stamped as not for filing. A list says which
  papers to wait for and by when;
- the practice run: a made-up person whose filed return is compared, line by line, with their W-2, each line opening to
  its source. It saves nothing.

It leaves out state tax and sends nothing. Where it sees that its rules do not cover your situation, it says so and gives no figure.
Some limits remain, and a figure can be wrong: [what it works out, and what it does not](dev/WEB_LIMITS.md). Every result is a draft
for you to check.

Your agent and the CLI see the answers and the list of documents of a year's own return ("Prepare a return"), and the
app shows what they saved. A checkup or an amendment is seen by the app only. The box figures you type stay in files
beside the profile, which the MCP tools do not read.

Build the page once (you need [Node.js](https://nodejs.org/) 22.12 or newer), then start the app:

```bash
(cd packages/web/frontend && npm ci && npm run build)
uv run taxfill web                 # --no-browser only prints the address
```

The command opens an address that works once; run it again for a new one, and press Ctrl+C to stop. `--root` chooses
another workspace, as for the other commands. The app answers only on 127.0.0.1, with no option to change that, and
sends nothing about you anywhere. Its only downloads are official blank forms from irs.gov, which it needs to fill in the
forms and to read a printed PDF, and asks you about first. Deleting a return overwrites and removes only that return's
files; `taxfill purge <year>` removes the year, the app's own notes about it included. What protects it:
[SECURITY.md](../.github/SECURITY.md).

### As a Mac app

The same app in a window of its own, for a Mac with Apple silicon and macOS 13.3 or later. It needs no Python and no terminal once it
is built ([how](../desktop/README.md)); no built copy is published. Apple has not checked it: the [guide](web-app/GUIDE.md) says what macOS
shows and where to click.

### Without a checkout, from the wheel files

This needs Python 3.11 or newer ([python.org](https://www.python.org/downloads/); a Mac has none of its own) and the three
files `taxfill_core-….whl`, `taxfill_web-….whl` and `taxfill_mcp-….whl`, which are not published yet. In the terminal, in the folder
with these files:

```bash
python3 -m venv ~/taxfill-app                       # a folder of its own
~/taxfill-app/bin/pip install taxfill_*.whl         # fetches the packages they need from PyPI
~/taxfill-app/bin/taxfill web                       # each time you want to use it
```

To remove it: choose Settings, "Delete all data" in the app, press Ctrl+C in the terminal, then delete the folder `taxfill-app`
in your home folder. After that two things can be left: pip's own cache of downloads (`~/Library/Caches/pip` on a Mac), and
the PDFs you saved yourself. If you delete only `taxfill-app`, your returns stay in `~/taxfill-workspace`.

Tried on 2026-12-26 on one Mac with Apple silicon and Python 3.12, with nothing else of Python within reach. Not tried: Windows,
Linux, an Intel Mac.

## How a session works

The agent walks you through nine steps. Progress lives in a resumable local workspace, so you can stop and pick up days later (real filings take time while you hunt for documents):

```
INTAKE → EXTRACT & CONFIRM → ESTIMATE & ROADMAP ↺ → RESIDENCY & SCOPE → POSITIONS → FILL → VERIFY → SUMMARY → FILE & PAY
```

1. **Intake** — a guided interview. The server tells the agent exactly what to ask and which documents to collect; you answer in chat and snap photos of your tax docs.
2. **Extract & confirm** — the agent reads each document (its vision does the reading; `extract_document` structures and validates the reading) into a table of values, each with a record of where it came from. You confirm the table before anything gets filled. Hard rule: **unknown values stay blank** — nothing is ever invented.
3. **Estimate & roadmap** — as soon as your first W-2/1099 is confirmed, you get a preliminary refund/owed **range** for the federal return (no state tax in it) with its assumptions stated, plus a personalized roadmap (which forms, which documents are still missing). It is refreshed after every later step — with "what changed" — until it converges to the exact summary number. Always labeled ESTIMATE, never fake precision.
4. **Residency & scope** — computes your federal residency status (resident / nonresident / dual-status) and which states you owe a return to, producing the exact list of forms you need.
5. **Positions** — you and the agent decide elections, treaty articles, filing status (including married-filing-jointly vs separately), and credits. The agent records every decision and its legal authority in a `RECONCILIATION.md` — your audit trail.
6. **Fill** — deterministic, field-map-driven PDF filling. No hand-rolled scripts.
7. **Verify** — a mandatory gate: math checks, cross-form consistency, clipped-text scans, and a visual review of every rendered page. Loops until zero issues.
8. **Summary** — bottom line first, in plain language: *"Federal 2025: refund $1,250. Federal 2024: you owe $380, plus a late penalty the IRS will bill separately."* (a hypothetical nonresident student with one back year; demo numbers) You approve before anything is printed.
9. **File & pay** — a personalized checklist: how to pay, where to sign, how to assemble each envelope, where to mail it (certified mail walkthrough included), and what mail to expect afterward.

### Why agents need this

LLMs can already do high-quality tax reasoning. What they lack — and what taxfill provides — is everything around the reasoning:

1. **Guided intake** — users don't know what to provide; agents ask ad-hoc.
2. **A reliable execution layer** — hand-rolled PDF scripts vary in quality every session.
3. **Verification discipline** — math checks, cross-form consistency, and render reviews get re-invented (or skipped) each time.
4. **Persistent form knowledge** — field names, comb-cell limits, checkbox quirks, and mailing addresses should be versioned data, not rediscovered facts.
5. **Filing logistics** — payment, signatures, envelope assembly, and mailing are where users fail at the last mile.
6. **Trustworthy arithmetic** — nobody should trust LLM mental math on a tax return, and they shouldn't have to: the tax figures come from a deterministic calc engine over cited per-year data, and the verify gate compares the PDF with the engine's results the agent hands it. Precision is the product.

## What to prepare

Snap a clear photo (or PDF) of each document you have — all four corners in frame, no glare. The interview tells you exactly which ones apply to you; a typical set:

- **Identity:** SSN or ITIN; your **current** mailing address (where you get mail *today*).
- **Income:** every **W-2**, and any **1099** (NEC for self-employment, INT/DIV for bank/brokerage, B for sales), **1098-T** (tuition), **K-1**.
- **If you're on a visa (F/J/H/L/…):** passport ID page, visa, **I-94** travel history, and **I-20** (F-1) or **DS-2019** (J-1).
- **For a refund or to pay electronically:** a check or your bank's routing + account numbers.
- **Back-filing:** which years you've filed before, and anything you already paid.

The agent confirms each extracted value with you before it touches a form, and anything missing is reported as a gap — never guessed.

For a complete fill-in checklist of everything to gather, use the [intake worksheet](INTAKE_WORKSHEET.md)
([中文版](INTAKE_WORKSHEET.zh-CN.md)).

## Your first return in ~15 minutes

An abbreviated, synthetic walkthrough (a hypothetical filer with demo numbers: a new-grad software engineer, one W-2, single, 2025). To follow along, attach the sample [W-2](samples/w2_2025_synthetic.png) ([PDF](samples/w2_2025_synthetic.pdf)) — a demo persona, never real data:

> **You:** I need to file my 2025 federal taxes. I have one W-2.
>
> **Agent:** *(calls `intake_checklist`)* Let's start. What's your full legal name and SSN? Are you a U.S. citizen or green-card holder? Where did you live and work in 2025? And your **current** mailing address — where you receive mail *today*, not where you lived in 2025?
>
> **You:** *(answers — Washington all year; uploads a photo of the W-2; gives the routing and account numbers from a check, for direct deposit)*
>
> **Agent:** *(calls `extract_document`, then `state_scope`)* From your W-2 I read **wages $168,100** and **federal tax withheld $30,487** — can you confirm those two numbers? Washington does not tax wages, so there is no state return. *(you confirm)* *(calls `estimate_refund`)* Preliminary **ESTIMATE: a refund of about $1,076** — assuming single, standard deduction, no other income or credits. I'll tighten it as we go.
>
> **Agent:** *(calls `calc`: the 2025 tax on $152,350 of taxable income is $29,411; then `fill_form` for Form 1040 and `verify_form`)* Filled and verified — all math checks pass. *(calls `render_form`)* Here are your pages — please look them over. *(shows images)*
>
> **Agent:** *(calls `filing_summary`)* **Bottom line — Federal 2025: refund $1,076 (direct deposit)**, because your employer withheld more than you owe. The refund-claim deadline is around 2029-04-17. Approve and I'll prepare the mailing checklist?
>
> **You:** Approved.
>
> **Agent:** *(calls `file_and_pay`)* Print only the form pages (not the instructions), single-sided; sign and date the return in ink; attach your W-2; and mail to **Ogden, UT 84201-0002** (Washington, refund). Photograph the signed pages and keep a copy. Done — you review, sign, and mail it yourself.

## Privacy, in plain words

- **taxfill runs locally.** The engine, the server and the CLI run on your computer and send nothing about you
  anywhere. Your **AI assistant** is a different matter: it reads the documents and answers you give it (a cloud model
  unless you run a local one), under its provider's data policy — decide what to share with it accordingly.
- **The only internet access** is downloading blank tax forms from the tax agencies' own sites — or, when a state site
  blocks scripted downloads, an exact Internet Archive copy of that same URL — checksum-verified either way for a form
  with a pack (a form with no pack has its checksum recorded, not pinned, and no archive copy is used).
- **No telemetry, no accounts, no uploads.** The tool keeps no logs of its own.
- **Errors are redacted.** Identifier-shaped content (SSN/ITIN patterns, long digit runs) is masked before any error echoes a value — in the engine's own errors AND the CLI, because tool errors land in your agent's transcript.
- **Tool results carry absolute local paths.** `fetch_blank`, `fill_form` and the workspace tools return each file's full path, home folder included, because your agent hands it to its own file tools (many accept only absolute paths), so review a transcript before you share it; an error that only mentions a file shows your home folder as `~`, and any path you type may start with `~/`.
- **Your data lives in one place you own:** `~/taxfill-workspace/<year>/` (override with `TAXFILL_WORKSPACE`; an existing `./taxfill-workspace` from an earlier release keeps working). The saved profile and source documents are under it. Filled PDFs go wherever the agent's `fill_form` `out_path` points — the skill files tell the agent to use the year's `drafts/` folder (`~/taxfill-workspace/<year>/drafts/`), so the purge below removes them too; if you asked for another folder, delete those files yourself.
- Any documents you save locally hold sensitive data at rest — keep OS disk encryption on (FileVault / BitLocker).
- The workspace can be wiped any time with a single `uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill purge <year>` (once installed from PyPI, just `taxfill purge <year>`), which overwrites the file bytes before deleting (best-effort on copy-on-write filesystems/SSDs — see [SECURITY.md](../.github/SECURITY.md) for the honest caveat); also delete any files you saved yourself when you're done.
- Found a way any of this fails? [SECURITY.md](../.github/SECURITY.md) has the private reporting channel.

## Troubleshooting

**Start with `uv run taxfill doctor`** in the checkout. Fix every `[FAIL]` line with the fix printed under it, then
run it again until no `[FAIL]` is left (it exits 0). Most connection problems below show up there first.

- **`uv: command not found`** — install uv: `curl -LsSf https://astral.sh/uv/install.sh | sh` (macOS/Linux) or see the [uv docs](https://docs.astral.sh/uv/). It bootstraps Python; you don't install Python yourself.
- **Permission prompts on first run** — your OS may ask to allow network access (only for downloading blank forms from the tax agencies' own sites) and file access (the folder where filled PDFs are written). Both are expected.
- **The client doesn't see the `taxfill` tools** — make sure the MCP command uses the **absolute** path to the
  checkout (`uv run --project /ABS/PATH …`; `uv run taxfill doctor --clients` prints it for you), then fully restart
  the client. `uv run taxfill tools` run in that folder should list the tools.
  - **Claude Code:** `claude mcp list` shows whether the server connected; `/mcp` inside a session does too.
  - **Claude Desktop / Cowork:** `spawn uv ENOENT` means the app cannot find `uv`: use the full path from `which uv`
    as the `command`. The app's MCP logs are in `~/Library/Logs/Claude/` on macOS and `%APPDATA%\Claude\logs` on
    Windows: `mcp.log`, and `mcp-server-taxfill.log` for the server's own messages.
  - **Codex CLI:** the table must be `[mcp_servers.taxfill]` in `~/.codex/config.toml`. If Codex reports that the
    server did not start in time, add `startup_timeout_sec = 30` to that table (Codex waits 10 seconds by default).
  - **VS Code:** the server goes in `~/.copilot/mcp-config.json` (or `.mcp.json` at the workspace root) under a
    top-level `"mcpServers"` object, with `"type": "stdio"`. An entry in `.vscode/mcp.json` or the profile
    `mcp.json` (a `"servers"` object) is the format of the deprecated Local harness, which Copilot does not read
    directly: move it into one of the two files above.
- **Where are my filled PDFs?** — wherever the agent set `out_path` in `fill_form`; by default the skill files have it write them to `~/taxfill-workspace/<year>/drafts/`, which `taxfill purge <year>` also removes. Ask the agent for the exact path if you can't find them.
- **How do I resume later?** — progress can persist to a local workspace: the agent saves your profile and decisions (`workspace_save` / `workspace_record_position`) and resumes them in a later session with `workspace_load`, so you can stop and pick up days later. Wipe it any time with `uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill purge <year>`.
- **Still stuck?** — [open an issue](https://github.com/Ryanczj0306/taxfill-mcp/issues/new/choose) and paste the
  output of `uv run taxfill doctor --json` (it shows your home folder as `~` and contains nothing about you). Never
  paste the `--clients` output, a document, an SSN or any other real data; a security or privacy problem goes to the
  private channel in [SECURITY.md](../.github/SECURITY.md) instead.

## FAQ

**Is this legal?**
Yes. You are preparing and filing your own return — the same thing you'd do with pen and paper, with an AI assistant and verification tooling helping. taxfill is not a paid preparer and never signs anything; you do.

**What if I already filed?**
v0.1 targets original returns (including late back-filing). Amended returns ship too: Form 1040-X Rev. 12-2025 for TY2023–2025 (the revision the current Form 1040-X instructions are used with; on a TY2023 or TY2024 amendment the qualified business income deduction goes on line 4a and line 4b, the 2025 Schedule 1-A deductions, stays blank), and the Rev. 12-2026 draft for TY2026 (rehearsal-only until the final posts). `file_and_pay` gives an amended return its own checklist: a Form 1040-X gets the address, payment and attachment rules of the current Form 1040-X instructions, and a state amended return gets the state's own rules where its knowledge pack carries them (Georgia's Form 500X today) or a pointer to the state revenue department, never the original return's address or due date. A TY2025 Form 1040-NR, or a switch between Form 1040 and Form 1040-NR, gets the paper Form 1040-X procedure (`calc` op `amend_1040nr`): the 1040-X carries only your identity and the explanation, and the corrected return goes behind it.

**What if I get audited?**
The agent records every position decision and its cited authority in a `RECONCILIATION.md` — a line-by-line audit trail of what was claimed and why, which is exactly what you want to have on hand. (The skill instructs the agent to maintain it as you go.)

**Does it e-file?**
No, by design. Output is a paper return: you print it, sign it, and mail it (the file & pay checklist walks you through certified mail). Paper filing keeps a human signature and review in the loop for every return.

**How much does it cost?**
Free. Open source, MIT licensed, runs on your own machine.

**What isn't supported yet?**
taxfill is pre-release: it is not on PyPI yet, so the one-line `uvx` install, the one-click `.mcpb` bundle and the
demo GIF are still to come. Company returns are not supported: no Form 1065, 1120, 1120-S or 5472. A business you run in
your own name goes on Schedule C of Form 1040, from the income and expenses you give.
A state return fills for all 42 income-tax jurisdictions in TY2023 and TY2025 and 41 in
TY2024 — check your state in [COVERAGE.md](COVERAGE.md). For TY2024 and TY2025, separate nonresident / part-year
returns are mapped only for California (Form 540NR) and New York (IT-203) (TY2023 adds Alabama, Arkansas, Arizona
and Delaware); where one return serves every filer (PA-40, for example), the residency boxes are mapped but most
nonresident apportionment schedules are not yet. State amended returns get a checklist pointer, not a filled form.
TY2026 is for planning only until the IRS has published all 2026 forms and instructions: `fill_form` fills the 1040-ES
vouchers and refuses every other 2026 form. As of December 23, 2026, seven packs still use drafts, including Form 8949.
A dual-status year is prepared for TY2025 only, and only with U.S. W-2 wages alone (single or married filing
separately, itemized deductions, no credits or dependents: `calc` op `dual_status_return`, a paper return). Any other
dual-status year is handed off to a paid preparer. The First-Year Choice is worked by `calc` op `first_year_choice`
and is made only when you decide to make it. Maintainers
track the remaining work in [dev/ROADMAP.md](dev/ROADMAP.md).
