# Tool reference

All 23 tools are available today (from source); the server registers exactly 23 (CI-asserted).

A typical session calls them in this order: `intake_checklist` → read and confirm each document
(`list_document_kinds`, `extract_document`) → `estimate_refund` → `residency` / `state_scope` → `list_forms` /
`get_form_map` → `fetch_blank` → `fill_form` → `verify_form` / `verify_filing` (loop until clean) → `render_form`
(vision-review every page) → `filing_summary` (the user approves the bottom line) → `file_and_pay`. The agent skill
files in [`skills/`](../skills/) teach this flow, with copy-paste recipes per scenario.

## MCP tools

| Tool | Purpose |
|---|---|
| `intake_checklist` | Next interview questions + required documents. The empty-profile result carries the onboarding `worksheet` and `example_profile` (the profile's exact shape); each question's `answers_into` is the exact field path; `ready_to_fill` waits for the deductions-and-payments answers (`ready_to_fill_blockers`), and for a settled residency (`residency.undetermined`); a dual-status year routes to `calc` op `dual_status_return` inside its TY2025 wage-only bounds (`residency.dual_status_return` until the inputs it lists are recorded) and is refused outside them, with the failed bound named (`residency.dual_status_unsupported`); a possible First-Year Choice is a note, never an election — the same answer `estimate_refund` gives |
| `list_document_kinds` | The supported tax-document types (no argument: an index with box counts) and, with `kind` (one kind or a list), their official box layouts — read the kind you hold before `extract_document` |
| `extract_document` | Structure + validate your reading of a W-2/1099/1098/1042-S/etc. into provenance-tagged fields; `fields` echoes the boxes you passed plus missing required ones (`echo_all=True`: every layout box). Pass `tax_year`: box numbers and codes are read as on that year's form (box 11 of a 2021 Form 1099-DIV is box 12 of today's) |
| `residency` | Federal NRA/RA/dual-status via the Substantial Presence Test, work shown |
| `state_scope` | Which states to file, in what role, with which forms and candidate benefits |
| `list_forms` / `get_form_map` | Discover form packs; line-to-field maps + math relations + page-header `mirrors` (the templates fill_form builds) + `unfillable_lines` (printed lines the blank cannot take, to hand-write; `fill_form` refuses them and `verify_form` counts the amount declared in `expected`). With `form="unmapped"`: a no-pack blank's fields, pack-blind anchors and a numbered sweep page (see [Forms with no pack](#forms-with-no-pack-formunmapped)) |
| `fetch_blank` | Download the official blank PDF, checksum-verified against its pack. With `form="unmapped"`: an official https .gov blank with no pack, its sha256 recorded (not pinned) and its first page checked for the year and title |
| `fill_form` | Deterministic fill; comb/format handling; fills the page-header mirrors you leave out (CA Form 540's Sides 2-6 name and SSN), listed in `mirrored`; narrows a comb whose cells cross its printed separators (the IRS SSN dots), listed in `combs_aligned`; rejects unknown lines. With `form="unmapped"`: a stamped, unverified draft keyed by field name |
| `verify_form` / `verify_filing` | Assertion diffs, relation math, clipping scan, checkbox audit, cross-form consistency, the Form 8949 -> Schedule D -> Form 1040 investment chain (P1-09b), page-header mirrors. `verify_form` with `form="unmapped"` gives the UNMAPPED verdict; both refuse an unmapped draft on the pack path |
| `render_form` | Page PNGs returned as MCP image content for agent vision review |
| `calc` | Deterministic tax math — 50 ops (`calc(op, args)`). Tax computation: `tax`, `tax_with_preferential_rates`, `standard_deduction`, `se_tax`, `additional_medicare_tax`, `form_8959`, `niit`, `taxable_social_security`, `excess_ss`, `employee_fica`, `capital_loss_limitation`, `schedule_b`, `form_8949`, `schedule_d`, `form_1040x`, `amend_1040nr`, `first_year_choice`, `dual_status_return`, `state_tax`; Credits and deductions: `child_tax_credit`, `eitc`, `dependent_care_credit`, `education_credits`, `ptc_annual`, `ptc_monthly`, `foreign_tax_credit_election`, `student_loan_interest_deduction`, `schedule_1a_deductions`, `schedule_a_deductions`, `charitable_deduction`, `qbi_deduction`, `hsa_deduction`, `treaty_benefit`, `claim_of_right_repayment`; Retirement and equity: `contribution_limits`, `elective_deferral_room`, `ira_contribution_eligibility`, `ira_pro_rata`, `ira_net_income_attributable`, `ira_recharacterization`, `roth_conversion`, `espp_disposition`; Planning and payments: `estimated_tax_safe_harbor`, `underpayment_penalty`, `withholding_projection`, `paystub_to_w2`, `annualize_ytd`, `marginal_dollar_savings`, `magi_ladder`, `foreign_asset_reporting` |
| `estimate_refund` | Early refund/owed range from a partial profile, with composition and assumption list — labeled ESTIMATE for a closed year and PROJECTION for a planning year (a provisional pack, today TY2026). Takes W-2s as printed (`w2s`, with `box17`) and `other_state_local_taxes`: `itemizing_comparison` weighs the state and local tax against the standard deduction, and `roadmap.returns_and_forms` lists the likely schedules and forms plus the state return(s) (dollar figures are federal only). Facts of the people decide credits and deductions: whether somebody can claim the filer, age, blindness, tax IDs, where each child lived and studied, and for a nonresident the country and the days in the U.S. A fact that is not recorded and can move the result is in the range, with a sentence that names the field and the amount. No choice is made for the person: a joint return with a nonresident spouse is the estimate only when the election is recorded. A confirmed filing status that the record speaks against is named first |
| `compare_scenarios` | Two or more what-if scenarios diffed against the first, with an exact per-slot ledger and a sequential input walk that telescopes to the headline delta |
| `get_sources` | Ranked official .gov sources per topic (freshness protocol) |
| `filing_summary` | Plain-language bottom line per jurisdiction before printing |
| `file_and_pay` | Personalized pay/print/sign/assemble/mail checklist for a return, Form 843, 8843, 4868 (extension) or 1040-ES (estimated tax voucher); a form name it does not know gets no address and a sentence that says why |
| `hand_fill_worksheet` | A line→value worksheet for the print-only state forms (CT, HI, NM, SC; WV for TY2025) and FinCEN Form 114, which have no fillable AcroForm |
| `workspace_save` / `workspace_load` | Persist and resume the intake profile in the local workspace (`~/taxfill-workspace/<year>/`) |
| `workspace_record_position` / `workspace_reconcile` | Record each decided position with its authority, then generate RECONCILIATION.md and CHECKLIST.md |

## Forms with no pack (`form="unmapped"`)

When `list_forms` has no pack for a form, four tools take `form="unmapped"` instead of a pack key and return an
**unverified draft that is never filing-grade**: every response carries `grade: "unmapped_draft"`, `limits` and
`next_step`, and every page of every PDF written is stamped "UNMAPPED DRAFT — NOT FILING-GRADE" in its content
stream. The flow ([ADR-0002](dev/adr/ADR-0002-fallback-surface.md)):

| Step | Call | New parameters (only with `form="unmapped"`; refused with a pack key) |
|---|---|---|
| 1 | `fetch_blank` | `source_url` (the form's https PDF on the agency's .gov site), `form_title` (its printed name, e.g. "SD 100"), `local_blank` (optional: a PDF the user saved from `source_url` in a browser). Returns `sha256`: every later step names the blank by it |
| 2 | `get_form_map` | `source_url`, `blank_sha256`. Returns each field's kind, flags, options and pack-blind anchor per box, `hand_write` (boxes never filled), and `sweep_path`: show it with `render_form` so the user can confirm boxes |
| 3 | `fill_form` | `source_url`, `blank_sha256`, `money_fields`, `provenance`, `confirmed_fields`. `values` is keyed by field name; ReadOnly, calculated, signature, pushbutton, viewer-guard, hidden and unanchored boxes come back in `hand_write`, and a box anchored `low` or `med` is written only when confirmed. Every value is labelled "agent-computed, unverified". With no passing anchor benchmark, or for a blank with no fillable field, no PDF is written (`status: "worksheet_only"`) |
| 4 | `verify_form` | `source_url`, `blank_sha256`, `declared_relations`; `expected` is fill_form's `written` map. `ok` only when every section passes; then `verified_at` (unsigned) names the file's sha256 and any change to the file voids it. `ok` never lifts the grade |

Then `render_form` every page and hand-write the `hand_write` entries. `verify_filing` refuses an item whose form is
`"unmapped"`, and the pack path's `verify_form` / `verify_filing` refuse an unmapped draft. Refused outright: a form a
shipped pack covers, an IRS early-release draft, a non-government host, a revision-dated, XFA-only, scanned or locked
blank. A refusal says that no PDF was written and points at the official source.

## Calling the tools from a shell (non-MCP agents)

An agent that can run a shell command but doesn't speak MCP (Codex CLI, a script,
CI) can reach the **same tools** through the bundled `taxfill` CLI. It dispatches
through the same FastMCP registry as the stdio server, so it always covers every
tool with no extra wiring:

```bash
uv run taxfill tools                  # discover: tool names + which args each takes
uv run taxfill tools --json           # machine-readable (name, description, inputSchema)

uv run taxfill call list_forms '{"jurisdiction": "federal", "year": 2023}'
echo '{"path": "w2.png", "kind": "W-2", "fields": {}}' | uv run taxfill call extract_document --stdin
uv run taxfill call render_form '{"pdf_path": "filled.pdf", "pages": [1], "dpi": 150}' --out-dir ./pages
```

From a source checkout the CLI runs through `uv run` — inside the checkout, or from anywhere with
`uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill …`. Once taxfill is installed from PyPI, `taxfill` is on
your `PATH` and the `uv run` prefix goes away.

`call` prints the tool's structured result as JSON on stdout; `render_form`'s page
images are written to files (their paths returned under `"images"`). A tool that
raises exits non-zero with a JSON error on stderr — so shell agents can branch on
the exit code.

The global `--root` names the workspace folder: `taxfill --root ~/taxes call workspace_save '{...}'` passes it to
every tool that takes a workspace `root` (`workspace_save`, `workspace_load`, `workspace_record_position`,
`workspace_reconcile`, `compare_scenarios`), unless the JSON names its own `root`, and uses it as the call's
workspace, so what the other tools keep in the workspace lands there too (`fetch_blank`'s `local_blank` copy in
`<year>/unmapped_blanks`, which `get_form_map`, `fill_form` and `verify_form` read back):
`taxfill --root ~/taxes purge <year>` then removes it all. The blank cache does not move with `--root`: the call uses
the cache it would use without it (`TAXFILL_BLANKS_CACHE`, else a source checkout's `.cache/blanks`, else the default
workspace's `.cache/blanks` for an installed package), so blanks already downloaded are reused and none is stored
under the `--root` folder. Without `--root` a tool uses the default workspace (`TAXFILL_WORKSPACE`, else
`./taxfill-workspace` if it exists, else `~/taxfill-workspace`).

### Checking the setup and trying it offline

Three commands help before the first real session. None of them goes online, lists your workspace or reads your
files (the only files `doctor` and `demo` open in it are cached public blank forms, by name):

```bash
uv run taxfill --version              # taxfill <version> (taxfill-core <version>)
uv run taxfill doctor                 # offline check of this install; safe to paste into an issue
uv run taxfill doctor --clients       # + the MCP config for Claude Code, Claude Desktop, Codex CLI, VS Code
uv run taxfill demo                   # a synthetic return end to end, in a temporary folder
uv run taxfill demo --list            # the scenarios; docs/EXAMPLES.md describes each
uv run taxfill demo --scenario investor --steps   # print each step as a `taxfill call` command
```

- **`taxfill doctor [--json] [--clients]`** checks Python (3.11 or newer), the two taxfill packages and their
  dependencies (versions agree, `mcp` is a 1.x release), the bundled tax data, that the MCP server loads, whether the
  workspace folder can be written, which pinned blank forms are already cached, and that `uv` is on `PATH`. It never
  lists the workspace or reads your files; it only checks the cached public blank forms by name (an installed
  package keeps that cache in the workspace's `.cache/blanks`). Each line reads `[ok]`, `[warn]`, `[FAIL]` or `[info]`, with a fix under any
  problem; the home folder shows as `~`. Exit code 0 means no `[FAIL]`, 1 means at least one, 2 a usage error.
  `--clients` adds copy-paste configuration for this install — a `claude mcp add` line, the Claude Desktop
  `mcpServers` entry, Codex's `[mcp_servers.taxfill]` table for `~/.codex/config.toml`, and VS Code / Copilot's
  `mcpServers` entry for `~/.copilot/mcp-config.json` or `.mcp.json` (plus the older `.vscode/mcp.json` form of VS Code's deprecated Local harness). It
  prints absolute paths, so that output contains your home-folder path: keep it out of public issues.
- **`taxfill demo [--list] [--scenario ID] [--json] [--keep] [--steps]`** runs one of the synthetic scenarios in
  [EXAMPLES.md](EXAMPLES.md) through the same tool registry, with a fresh temporary workspace (deleted afterwards
  unless `--keep`), and checks every expected figure. It never downloads: the fill and verify steps run only when
  that form's official blank is already cached (Form 1040 in `w2-single`, Form 1040-X in `amendment`), and are
  skipped otherwise. Without `--scenario` it runs `w2-single`. Exit code 0 means every expected outcome held,
  1 a mismatch or a tool error, 2 an unknown scenario.

### The local web app

**`taxfill web [--no-browser]`** serves the browser app on 127.0.0.1 until Ctrl+C and prints an address that works once;
`--root` names its workspace. With `--stop-with-stdin`, for a program that starts it, it also ends when its standard input
closes. It needs the `taxfill-web` package (a checkout's `uv sync` installs it; otherwise the
`taxfill-mcp[web]` extra) and exits 2 with that hint when it is missing. In development and not released: see the
[user guide](USER_GUIDE.md#the-web-app-taxfill-web) for what it does so far. It adds no MCP tool.

## When a state website refuses the download

If a state host refuses every non-browser fetcher (HTTP 403), `fetch_blank` first tries the
pack's `mirror_urls` — an exact Wayback snapshot of the official URL, used only when its
bytes hash to the pinned digest. Failing that, save the PDF from a browser and seed it:
`uv run taxfill seed-blank saved.pdf --pack formpacks/states/ma/2023/form1/pack.yaml` (or
`--url <source_url> --sha256 <pdf_sha256>`). The file is digest-checked before it is cached.
