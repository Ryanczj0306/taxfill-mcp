# Changelog

Every release of TaxFill: the `taxfill-core` and `taxfill-mcp` packages on PyPI, which share one version, and the
`taxfill.mcpb` bundle attached to the GitHub release. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/); versions follow
[PEP 440](https://peps.python.org/pep-0440/).

How this file is used (maintainers: [PUBLISHING.md](dev/PUBLISHING.md) step 1):

- The release commit gives the release its own section, `## [<version>] - <YYYY-MM-DD>`. Pushing the tag
  `v<version>` runs `.github/workflows/release.yml`, which publishes that section as the GitHub release notes
  (`scripts/release_notes.py`). The workflow stops before any upload if the section is missing or has no date.
- The coverage bullets between the GENERATED markers are rewritten by `scripts/sync_doc_counts.py --write` (CI's
  `--check` fails when they drift) until the section's heading carries a date. A dated section is never rewritten.

## [Unreleased]

Nothing yet. Until v0.1.0 is tagged, new changes go into the 0.1.0 section below.

## [0.1.0] - Unreleased

The first release. TaxFill is a local MCP server that helps an AI agent prepare a paper U.S. federal and state
income-tax return for the person's review: it fills the official PDFs from confirmed inputs, verifies every figure,
and gives a sign-and-mail checklist. Not tax advice, not a tax preparer: every output is a review draft that the
person checks, signs and files.

### Coverage

<!-- BEGIN GENERATED release counts: scripts/sync_doc_counts.py --write rewrites this block until the section heading is dated -->
- **23 MCP tools** over stdio, among them `calc` with **47 deterministic ops** over cited per-year tax data; `taxfill call` runs the same tools from a shell for agents without MCP.
- **29 tax-document kinds** that `extract_document` structures and validates (W-2, the 1099s, the 1098s, 1042-S, the K-1s, …).
- **155 federal form packs**: TY2019 1 · TY2020 1 · TY2021 1 · TY2022 5 · TY2023 35 · TY2024 35 · TY2025 38; planning year TY2026 39.
- **130 fillable state packs** (TY2023 48 · TY2024 41 · TY2025 41) plus **13 print-and-hand-fill state worksheets** (CT, HI, NM and SC for 2023–2025; WV for 2025). Of the 42 income-tax jurisdictions, a state return fills for all 42 in TY2023, 41 in TY2024 and all 42 in TY2025.
- **A FinCEN Form 114 (FBAR) worksheet** for 2023–2026, for keying into FinCEN's BSA E-Filing System.
- **Tax knowledge**: federal 2019–2026 (2026 is planning-only); state, all 42 income-tax jurisdictions for 2023, 2024 and 2025.
<!-- END GENERATED release counts -->

### Added

- **Two packages and a bundle.** `taxfill-core` is the engine (intake, residency, calc, fill, verify, render,
  workspace) with the knowledge and form-pack data inside the wheel. `taxfill-mcp` is the stdio MCP server
  (`uvx taxfill-mcp`) plus the `taxfill` CLI. `taxfill.mcpb` is a bundle for Claude Desktop that installs the
  published server on first launch; it uses the experimental uv runtime of the MCPB format (manifest 0.4), which
  is untested in Claude Desktop so far (see "Not in this release").
- **TY2025 is the newest filing-grade tax year.** The TY2026 packs are provisional: most are mapped from the IRS
  early-release drafts, and `fill_form` refuses them: 2026 is not yet a filing year. Projections for 2026
  come from `estimate_refund` and `compare_scenarios`; a rehearsal fill of a 2026 draft form is available only
  through the `taxfill-core` Python API, not through the MCP server or the `taxfill` CLI. The exception is the
  2026 Form 1040-ES, whose vouchers are paid during 2026 and fill normally.
- **The session, end to end:** a guided interview (`intake_checklist`, with a fill-in onboarding worksheet),
  document reading the person confirms (`extract_document`), an early refund estimate or planning-year projection
  (`estimate_refund`) and what-if comparisons (`compare_scenarios`), federal residency by the Substantial Presence
  Test (`residency`) and which states need a return (`state_scope`), a deterministic fill (`fill_form`), a
  mandatory verify gate (`verify_form`, `verify_filing`, and `render_form` page images for a visual check), and a
  plain-language bottom line with a pay / sign / assemble / mail checklist (`filing_summary`, `file_and_pay`).
- **Amended returns.** Form 1040-X packs for TY2023 to TY2025 map the current revision (December 2025), the one an
  amendment filed now uses. `file_and_pay` and `filing_summary` give an amended return its own checklist: the Form
  1040-X Where To File address, payment, the corrected return behind it and the claim window from the current
  instructions; Georgia's Form 500X rules; and, for any other state, a pointer to its revenue department instead of
  the original return's address and due date.
- **Print-only state forms**: `hand_fill_worksheet` lists every line to hand-write, and `fill_form` stamps the
  values onto the official blank.
- **A resumable local workspace** (`workspace_save`, `workspace_load`): each position taken is recorded with its
  authority (`workspace_record_position`) and written out as `RECONCILIATION.md` with a `CHECKLIST.md`
  (`workspace_reconcile`); `taxfill purge <year>` overwrites and deletes a year's workspace.
- **Blank forms are downloaded at runtime** from the tax agencies' own sites (or an exact, digest-checked Internet
  Archive copy when a state site blocks scripts) and checksum-verified; no blank PDF is stored in the packages.
- **Filled PDFs carry no XFA layer.** A filled form keeps the official AcroForm fields with their appearances
  and drops the XFA layer that hybrid IRS forms carry, so Adobe Acrobat and Reader draw the filled fields rather
  than the form's empty XFA data.
- **Page headers are filled and checked.** Where a form repeats the filer's name and SSN at the top of later pages,
  the pack declares how each header is built from the page-1 lines. `fill_form` fills the headers you leave out
  (listed in `mirrored`), shortening a name that does not fit as the pack allows or leaving it to hand-write with a
  warning, and `verify_form` checks every header against page 1. 56 packs declare them, among them California's
  Form 540, whose Sides 2-6 headers had printed blank.
- **State exemption credits are computed.** `calc` `state_tax` takes the credit counts and federal AGI and returns
  each exemption credit as its own field, with the AGI rules applied: California for 2023-2025, and Arkansas,
  Delaware, Iowa, Nebraska and Oregon for 2025.
- **Part-year and nonresident filers get their own forms.** Every state's 2025 knowledge cites the part-year and
  nonresident form and its instructions, so `state_scope` points those filers at the right documents.
- **`~/` paths are accepted** in every tool argument, CLI path and `TAXFILL_*` setting. Results keep full paths;
  refusals that only name a path show your home folder as `~`.
- **Ink-signature lines stay blank.** A box that sits on a signature line is not fillable where the instructions
  require a signature (Kansas, Kentucky, Illinois); Missouri's is, because its form accepts a typed name.
- **Checks that depend on a checkbox.** Iowa's line 12 check is skipped when the Income Tax Reduction Worksheet box
  is checked, and `verify_form` lists every skipped check instead of counting it as passed.
- **Form W-2 code titles follow the W-2's own year**, and code II is accepted from 2024 W-2s on.
- **SSN digits clear the printed dashes.** On the 2023-2026 Form 1040 and 1040-X, `fill_form` aligns the SSN boxes
  with the separators printed in them (`combs_aligned`).
- **Estimated tax payments are their own `estimate_refund` input.** `income.estimated_payments` takes Form 1040-ES
  payments, a prior-year overpayment applied and a Form 4868 payment; `federal_withholding` is withholding only.
  The bottom line is unchanged, but the estimated-tax safe harbor no longer counts 1040-ES payments as withholding
  paid evenly through the year (IRC 6654(g)). The ledger row for withholding now reads "Less: federal income tax
  withheld", and estimated payments get their own row.
- **Schedule A and Form 8959 are computed.** `calc` `schedule_a_deductions` works Schedule A for TY2023-2025 line
  by line in the pack's own keys: the medical floor, the state and local tax limit (the 2025 phase-down worksheet
  included; married filing separately halves it) and the total against the standard deduction. It refuses mortgage
  interest the filer has not confirmed within the limits, gifts past Pub 526's simple limits, gambling losses
  (bingo, lottery and raffle tickets included) without the winnings, a negative AGI with medical expenses, and
  TY2026. `calc` `form_8959` works the whole Form 8959 for TY2023-2026, the withholding
  reconciliation (Part V) included. `verify_form` checks both through their `independent` values. The Schedule A
  line 5e rule is now an upper bound, so a correct married-filing-separately return passes, and Form 8959's line 10
  (line 15 in 2026) is checked only when there is self-employment income, so a wage-only return passes.
  `estimate_refund` weighs state and local tax against the $10,000 cap in TY2023 and TY2024 too. Its 2025-2026
  state and local tax limit now rounds each worksheet line to whole dollars like the op, which moves the limit by
  $1 near the phase-down threshold (single, modified AGI $500,005: $39,998, was $39,999). It also credits
  Additional Medicare Tax withholding (Form 8959 Part V) for TY2023 and TY2024, which it used to leave out.
- **`calc` `additional_medicare_tax` rounds each Form 8959 line once.** It used to round each part to cents and
  then to dollars, which came out $1 high when a part ended in half a cent (wages $200,055: $0, was $1).
  `estimate_refund` prices the tax through it.
- **Form 8949, Schedule D and Schedule B are computed.** `calc` `form_8949` (TY2023-2026) puts each sale on its
  Part, box, row and copy of Form 8949, or on Schedule D line 1a or 8a when Exception 1 applies (a sale can opt
  out), works each row and each page's totals in whole dollars, and returns the exact arguments `schedule_d` takes.
  `calc` `schedule_d` (TY2023-2026) works the whole Schedule D from those pages, the line 1a and 8a totals, the
  other forms' and K-1 results, capital gain distributions and last year's carryover: lines 7, 15 and 16, line 21
  (the $3,000 loss limit, $1,500 married filing separately), the Form 1040 capital gain line, which tax worksheet
  applies, and the carryover to next year. `calc` `schedule_b` (TY2023-2026) lays out Schedule B payer by payer, with
  the nominee, accrued interest, OID and bond premium subtractions under a subtotal, the rows that do not fit on an
  attached statement, and Part III, and returns taxable interest, ordinary dividends, tax-exempt interest and
  qualified dividends for Form 1040. They refuse, with no number, a missing basis, a statement imported twice, a sale
  outside the year, a wash-sale amount above the loss, a missing foreign-account, foreign-trust or QOF answer, a
  dividend nominee amount without its qualified part, and a sale counted both on Form 8949 and on line 1a.
  `verify_filing` now ties Schedule D rows 1b, 2, 3, 8b, 9 and 10 to the totals of every Form 8949 copy in the
  filing, the Form 1040 capital gain line to line 16 or line 21, and line 21 to the loss limit. A Form 8949 part
  with no box or two boxes and another year's Form 8949 fail. A page that repeats another is counted, with a caution
  to confirm the sales are separate, so the Schedule D row decides. The 2023, 2024 and 2026 Schedule D packs now
  check lines 7 and 15, as the 2025 pack did. Knowledge for 2019-2026 names the Form 1040 lines
  for tax-exempt interest, taxable interest and ordinary dividends (`form_lines` `f1040.tax_exempt_interest`,
  `f1040.taxable_interest`, `f1040.ordinary_dividends`). Not covered: Exception 2 summary rows and codes M, P, Y, Z
  and 2026's F, Form 1040-NR filers, qualified opportunity fund rows, the 28% Rate Gain, Unrecaptured Section 1250
  Gain and Schedule D Tax Worksheets (lines 18 and 19 are inputs), and Form 8815, Form 4797, Form 6252 and the other
  forms that feed these schedules (their results are inputs).
- **TY2026 Form 8949 exists only as a draft.** The IRS has posted no final 2026 Form 8949 and no 2026 instructions
  for it: the file at irs-dft/i8949--dft.pdf is the 2025 instructions' October 2025 draft. TY2026 Form 8949 and
  Schedule D results are rehearsals worked under the 2025 instructions, and code F, new for 2026, is refused. The 2026
  Schedule D face is final, so `schedule_d` carries a 2026 loss to 2027 and `capital_loss_limitation` cites the 2026
  face. The carryover of a 2025 loss into 2026 rests on the draft 2026 Schedule D instructions (December 2, 2026),
  whose worksheet matches 2025's word for word, and its citation now says so.
- **The refund-claim window ends on a business day.** `file_and_pay` and `filing_summary` move a window that ends on
  a weekend or DC legal holiday to the next business day (IRC 7503): TY2025's runs to 2029-04-17.
- **Form 1040-X is computed and checked.** `calc` `form_1040x` (TY2023-2025, the December 2025 revision) works
  columns A, B and C and lines 16-23 from the original and corrected Form 1040 lines: line 16 counts only tax paid,
  line 18 is the original overpayment whether or not the refund has arrived, line 19 may be negative, and line 23
  (applied to next year's estimated tax) needs a later year. It refuses, with no number, a Form 1040-NR amendment, a
  switch between Form 1040 and Form 1040-NR and a dual-status return (it quotes the instructions' paper procedure),
  TY2026 and years before 2023, a change between married filing jointly and separately, a carryback, cents, an
  original return that does not add up, a balance due without what was paid with it, a refund received that is not
  the one claimed without the reason, and an earlier amendment without its figures. The 1040-X packs now check
  C = A + B on every line, column A's own arithmetic and 21 = 22 + 23, and print negative amounts in parentheses, as
  the instructions ask. `verify_filing` ties column C to the corrected Form 1040 and its Schedule 3, checks the
  header year, fails a 1040-X with amounts beside a Form 1040-NR and fails two corrected returns. The filing manifest
  takes line 23 (`applied_to_estimated_tax`), and a federal Form 1040-X marked `amended: false` is refused; it used
  to get the original return's checklist. Knowledge for 2023-2025 names the Form 1040 and Schedule 3 lines the op
  reads (`form_lines`). Not covered: Part I (dependents), a 1040-NR or dual-status amendment's numbers, carrybacks
  and a joint-to-separate change.
- **Form 1040 line 37 includes the estimated tax penalty.** The 2023-2026 Form 1040 and 1040-NR packs now check
  line 37 as the tax owed plus line 38, and the overpayment lines as the overpayment less line 38, as the Form 1040
  instructions direct; a return that added the penalty used to fail `verify_form`.
- **Residency is never assumed (pitfall P-043).** The `residency` tool says whether its answer is settled.
  - Its result carries `definitive`, `open_questions`, `return_form` ('1040' / '1040-NR' / 'dual_status' /
    'undetermined') and `supported`.
  - It takes `first_us_entry`, `lpr_start`, `first_day_present` and `following_year_days`.
  - A timeline that starts on OPT, or after the first U.S. entry, is flagged when earlier time could flip the answer.
  - The arrival-year split keys on the first day present in the year (IRS residency Examples 6, 7, 9 and 10; Pub 519
    (2025) pp. 9-10, with its 10-day de minimis).
  - A green card that starts during the year makes a dual-status candidate.
  - A declared U.S. person is classified on the green card test, never as a nonresident.
  - Intake keeps `ready_to_fill` false with `residency.undetermined` or `residency.dual_status_unsupported`, and asks
    the open questions.
  - `estimate_refund` brackets the other reading of an unsettled answer. It reports `federal_return` and
    `residency_definitive`, and never routes an undetermined filer to Form 1040-NR.
- **The FICA exemption follows the status and the residency, not the visa label (pitfall P-046).**
  - `employee_fica` refuses an exempt F-2 / J-2 / M-2 / Q-3 segment (Pub 519 (2025) p. 61: covered). It flags any
    other non-F/J/M/Q exempt segment and a missing residency classification.
  - In an F-1 -> H-1B year, FICA on the H-1B part is owed, never "withheld in error".
- **Two sources named correctly.** The Texas no-income-tax entry now cites the Texas Comptroller (Publication
  #96-1774) instead of a "TX Department of Revenue", and the late-Form 8843 consequence cites the IRS Substantial
  Presence Test page.
- **`taxfill doctor`, an offline setup check.** It checks, without going online or reading anything about the person,
  what the server needs: Python and the installed packages (matching versions, the MCP SDK below 2), the bundled data,
  that the server starts and lists its tools, that the workspace folder can be written (its contents are never read),
  the blank-form cache and uv. Each check prints `[ok]`, `[warn]`, `[FAIL]` or `[info]`, with a fix under any that has
  something to do, then a `Result:` line, and the command exits 1 on a FAIL. `--json` gives the same report; both show
  the home folder as `~`, so they can be pasted into an issue. `--clients` prints the MCP config for Claude Code,
  Claude Desktop / Cowork, Codex CLI (`~/.codex/config.toml`) and VS Code with GitHub Copilot (an `mcpServers` entry
  for `~/.copilot/mcp-config.json` or a workspace `.mcp.json`, then the older `.vscode/mcp.json` form of VS Code's
  deprecated Local harness) with absolute paths, under a warning that it holds the home-folder path.
  `taxfill --version` prints both package versions.
- **`taxfill demo`, synthetic examples through the real tools, offline.** Six fictitious taxpayers (`w2-single`,
  `f1-opt`, `opt-to-h1b`, `investor`, `married`, `amendment`) run through the same tool registry as the server, each
  checked against the results docs/EXAMPLES.md writes down for it. The workspace is a temporary folder (deleted
  unless `--keep`), never the person's own, and nothing is downloaded: a fill step runs only when its blank is
  already cached. `--list`, `--scenario ID`, `--json`, and `--steps`, which prints each step as a `taxfill call`
  command line. It exits 0 when every expected result holds, 1 on a mismatch or a tool error, 2 for an unknown
  scenario.
- **`taxfill --root DIR call <tool>` works under DIR.** `call` used to ignore `--root`, so the workspace tools wrote
  to the default workspace; it now passes the root to every tool that takes one when the JSON arguments leave it out
  (pitfall P-044).
- **Setup docs for each client.** The README, now also in Simplified Chinese (README.zh-CN.md), and the user guide
  give the MCP config for Claude Code, Claude Desktop / Cowork, Codex CLI and VS Code (GitHub Copilot: its own
  `~/.copilot/mcp-config.json`, not the deprecated `.vscode/mcp.json`), checked against each client's own
  documentation, and troubleshooting starts from `taxfill doctor`. CONTRIBUTING has a
  "Your first contribution" path. The GitHub issue forms (bug report, wrong number, form or state request, setup or
  docs) each require a no-personal-data checkbox, and blank issues are turned off.
- **The MIT LICENSE ships in both distributions** (each wheel's `.dist-info/licenses/` and each sdist), and the
  `.mcpb` manifest's `verify_form` description is whole again: it stopped mid-sentence.
- **An offline release pre-flight for maintainers.** `scripts/release_check.py` (in the repository, not the
  packages) checks the version sites, the CHANGELOG, the bundle manifest and the files `mcpb pack` would ship, the
  tracked files, and both packages built offline, and prints `release-ready: yes/no`. It never uploads, tags or
  pushes.

### Not in this release

- **No dual-status return.** A dual-status year, including one a First-Year Choice would create, is refused
  (`supported: false`). The estimate labels its figures "NOT SUPPORTED: full-year approximation", and the
  `file_and_pay` checklist leads with an UNSUPPORTED banner, as the hand-off to a preparer or to Pub 519 ch. 6. Pub
  519 (2025) p. 48: "Dual-status taxpayers cannot e-file their U.S. income tax return for tax year 2025."
- **No e-file.** Returns are printed, signed and mailed. The FBAR worksheet's values are keyed into FinCEN's own
  system by the person.
- **A form with no pack is refused** (`list_forms` shows which forms have one, except the print-only state forms
  that `hand_fill_worksheet` serves). A later release adds an unmapped draft for such a form, which is never
  filing-grade.
- **State amended returns are pointers.** No state amended form has a pack, and only Georgia's knowledge carries
  its amended-return rules; for every other state the checklist names the revenue department's site.
- **No TY2026 final forms.** The 2026 packs stay unfilable for filing until a later release re-pins them on the
  IRS's final 2026 forms.
- **No proven one-click install yet.** `taxfill.mcpb` uses the MCPB format's experimental uv runtime (manifest
  0.4). On a Claude Desktop build without that runtime, install uv first
  (https://docs.astral.sh/uv/getting-started/installation/); a build that only knows an older manifest version
  may refuse the bundle, and then `uvx taxfill-mcp` (with uv installed) is the way to connect.
- **MCP Python SDK 1.x only.** `taxfill-mcp` depends on `mcp>=1.2,<2`; the server is not yet ported to the 2.x API.

[Unreleased]: https://github.com/Ryanczj0306/taxfill-mcp/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Ryanczj0306/taxfill-mcp/releases/tag/v0.1.0
