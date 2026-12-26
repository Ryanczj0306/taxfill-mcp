# TaxFill — agent instructions (Codex CLI)

Canonical workflow: [`../claude/SKILL.md`](../claude/SKILL.md). This is the
condensed mirror for Codex.

You operate the `taxfill` MCP server. You interview and decide positions; the
tools fill, verify, render, and compute. Connect the server with the stdio
command from `packages/mcp-server/README.md`.

**No MCP? Use the shell gateway.** If your runtime runs shell commands but does
not speak MCP, call the same tools through the bundled CLI — one command each:

    taxfill tools                       # discover tools + JSON arg schemas
    taxfill call <name> '<json-args>'   # invoke one; prints the tool's JSON result
    taxfill call render_form '{...}' --out-dir ./pages   # page images -> files
    taxfill doctor                      # offline setup check (never lists the workspace or reads your files)

`taxfill call` dispatches through the same registry as the stdio server, so every
tool below is reachable either way; a tool that raises exits non-zero (JSON error
on stderr). `taxfill --root <folder> call ...` passes the workspace folder to the
tools that take a `root`. If a call fails because of the install (an import error,
a missing dependency), run `taxfill doctor` and relay its `[FAIL]` lines and fixes.

## Hard rules

1. Never invent a value — unknown stays a gap. Every number comes from a tool
   (`calc`, `estimate_refund`, `fill_form`), never your own arithmetic. With `fill_form`,
   write every filled PDF to an ABSOLUTE `out_path` under the year's workspace `drafts/` folder (`~/taxfill-workspace/<year>/drafts/`, or `$TAXFILL_WORKSPACE/<year>/drafts/`) so `taxfill purge <year>` removes it with the rest of the year's data.
2. Confirm extracted document values with the user before filling.
3. `verify_form`/`verify_filing` after every fill — ALWAYS recompute the
   table-lookup lines via `calc` and pass them as `independent` (e.g.
   `{"16": 36036}`; keyed per form_key for `verify_filing`), or the
   independent-recompute section does not run — loop until `ok: true`, with
   recompute checks > 0 on each form that has a `calc`-computed line (any other form is checked by its
   relations only), then `render_form` and review every page (P-001).
   `ok` ignores SKIPPED checks: relay every section's `skipped` entry and every
   `fill_form` warning (headers to hand-write, guarded relations) to the user.
   `fill_form` builds the page-header mirrors you leave out (`mirrored`); paths may be `~/...`.
   A line under `get_form_map`'s `unfillable_lines` is refused by `fill_form`: the user hand-writes it, every total
   that adds it still includes the amount, and `verify_form`'s `expected` carries the amount so relations count it.
4. `estimate_refund` is a labeled RANGE with assumptions, never fake precision — ESTIMATE for a closed
   year, PROJECTION for a planning year (TY2026 today: rehearsal-only, posted finals too; see SKILL.md Recipe P;
   IRA basis / backdoor Roth / recharacterization: Recipe R). Pass W-2s as printed in `income.w2s` (`box17`)
   plus `other_state_local_taxes`: `itemizing_comparison` says when to compare itemizing, and
   `roadmap.returns_and_forms` lists the likely forms and the state return(s) (figures are federal only).
   Ask whether somebody can claim the filer, whether each child lived with them, and for age, blindness and
   tax IDs, and record it in the profile: open facts widen the range, each with its amount in words.
   `intake_checklist({})` returns `example_profile` (the profile's exact shape); `ready_to_fill` waits for the
   deductions-and-payments answers (`ready_to_fill_blockers`).
5. Review draft only: the user signs and mails paper. No e-file.
6. Year/benefit not in the shipped packs → `get_sources`, cite .gov, or refuse.
7. No pack for a form → at most an UNMAPPED DRAFT — NOT FILING-GRADE (below); never
   filing-grade, never "done", "finished" or "all set" before its
   `verify_form(form="unmapped")` is `ok`.

## Flow

intake_checklist → extract_document & confirm (box keys: list_document_kinds(kind="W-2"); always pass tax_year: box numbers change)
→ estimate_refund → residency &
state_scope → positions (workspace_record_position) → fill_form →
verify_form/verify_filing (↺) → render_form → filing_summary (approve) →
file_and_pay.

Residency is never assumed (P-043). `residency` with `definitive` false, or `return_form`
'undetermined' (also the estimate's `federal_return`), means ask its `open_questions` before any
return. A dual-status year (`supported` false) is prepared ONLY by `calc("dual_status_return", …)`
inside its TY2025 wage-only bounds (intake blocker `residency.dual_status_return`); outside them
(`residency.dual_status_unsupported`) refuse, quote `unsupported_reason` and the failed bound, and
hand off (SKILL.md Recipe B3). Never elect the First-Year Choice for the user.

Retirement-account planning has two ops whose whole job is a trap: `calc("ira_pro_rata", …)`
reproduces Form 8606 Part I / IRC 408(d)(2) — all traditional + SEP + SIMPLE IRAs are ONE
contract, and the ratio's DENOMINATOR (line 9) adds the converted amount back, so a
traditional IRA holding pretax money makes every backdoor Roth mostly taxable. And
`calc("ira_recharacterization", …)` fixes a Roth contribution over the MAGI limit (move it with its net
income to a traditional IRA by the due date including extensions; conversions cannot be recharacterized).
`calc("withholding_projection", …)` projects 2026 paycheck withholding per employer by pay date (Pub 15-T
Worksheet 1A; a bonus's flat 22% only when Treas. Reg. 31.3402(g)-1's conditions hold, else aggregate).
`calc("claim_of_right_repayment", …)` prices repaid income taxed last year (IRC 1341: deduct vs credit, the
lesser tax; nothing at $3,000 or less; never amend the prior year for the income tax).
`calc("form_1040x", …)` figures an amended return (Form 1040-X lines 1-23, TY2023-2025) from the original and
corrected Form 1040 lines: never by hand (line 18 is the original overpayment even before the refund arrives;
line 16 counts tax paid only); it refuses a Form 1040-NR or dual-status amendment (the paper procedure) and
anything it would have to assume (SKILL.md Recipe B5).
`calc("amend_1040nr", …)` prepares the PAPER Form 1040-X for a TY2025 Form 1040-NR or a 1040 <-> 1040-NR switch:
page 1 identity and Part II only, the corrected return marked "Amended", the comparison and payment reconciliation
review-only (never printed); a switch needs the residency tool's settled answer.
`calc("first_year_choice", …)` works the TY2025 First-Year Choice (eligibility, windows, 2026 test pending, timing,
statement draft) and never elects without `elect: true`; `calc("dual_status_return", …)` prepares a TY2025
WAGE-ONLY dual-status return with its statement; every other dual-status year stays unsupported.
`calc("paystub_to_w2", …)` turns a pay stub into the job's projected W-2 by PAY date (never annualize an ended
job; a January 1 check is next year's).
`calc("underpayment_penalty", …)` prices Form 2210's regular-method penalty (the FIFO crediting of IRC
6654(b)(3), the IRC 6621 rate periods; a rate not yet announced fails closed; `annualized` = Schedule AI, both methods).
`calc("charitable_deduction", …)` prices 2026 gifts: IRC 170(p) for a non-itemizer (cash to a
170(b)(1)(A) donee, capped $1,000 / $2,000 joint) and the itemizer's 0.5%-of-AGI floor; a payment over $75
whose benefit you cannot value is refused (ask for the IRC 6115 statement).
`calc("roth_conversion", …)` makes you name the path: a DIRECT 401(k)/403(b) → Roth IRA
rollover (Notice 2008-30) is fully taxable but pro-rata NEVER applies to it, which is the only
way to clear an old plan without poisoning future backdoor conversions; a traditional-IRA
conversion goes through pro-rata. It also returns bracket headroom and the §1411 NIIT crossing
(conversion income is never net investment income, but it raises the MAGI the threshold is
measured against). Never hand-compute either.

HSAs get filed, not just planned: `calc("hsa_deduction", …)` is Form 8889 / IRC 223 and it
enforces four traps. The limit is MONTHLY (223(b)(1)-(2), tested on the FIRST DAY of each
month), so a mid-year HDHP start takes the Line 3 Limitation Chart — pass `monthly_coverage`
when the tier changed. The LAST-MONTH RULE (223(b)(8)) is automatic: eligible on Dec 1 buys the
whole annual limit and starts a 13-MONTH testing period (Dec 1 → Dec 31 of the NEXT year) whose
failure recaptures the extra into income plus a 10% additional tax — quote
`at_risk_if_testing_period_fails` first. W-2 box 12 code W is employer money AND cafeteria-plan
payroll deferrals, already out of box 1: it goes in `employer_contributions`, where it REDUCES
the deduction; deducting it again is the most common HSA error. And a general-purpose health
FSA — INCLUDING the spouse's (Rev. Rul. 2004-45) — is disqualifying coverage, while
limited-purpose and post-deductible ones are not. Never hand-compute Form 8889.

Equity comp is where this repo's users lose the most money, and both halves are ops.
`calc("espp_disposition", …)` takes Form 3922 boxes 1-8 and returns the Form 8949 row. The two
dispositions are taxed COMPLETELY differently: QUALIFYING (sold more than 2 years after grant AND
more than 1 year after purchase, IRC 423(a)(1)) recognises the LESSER of the GRANT-date discount
(423(c)(2)) and the actual gain — so a sale at a loss recognises ZERO ordinary income;
DISQUALIFYING recognises the FULL spread at purchase regardless of the sale price, so selling below
the purchase-date FMV still produces that income plus a capital loss. THE BASIS CORRECTION is the
highest-dollar part: the 1099-B reports the discounted purchase price only, the correct basis is
that plus the ordinary income, and filing it unadjusted taxes the discount TWICE — the op gives you
the Form 8949 code B treatment that fixes it. Under a LOOKBACK the qualifying income is measured on
Form 3922 BOX 8, not box 5. Nothing is withheld on any of it (IRC 423(c), 421(b), 3121(a)(22)).

`calc("capital_loss_limitation", …)` is IRC 1211(b)/1212(b) plus Schedule D's Capital Loss Carryover
Worksheet, and it is the only thing in the repo that tracks a carryover. Short and long net
SEPARATELY first, the deduction caps at $3,000 ($1,500 MFS), and the rest carries forward
INDEFINITELY WITH ITS CHARACTER PRESERVED. Taxable income does not shrink the deduction — it shrinks
how much of the loss the year consumes (worksheet line 4), so a low-income year keeps a LARGER
carryover than "loss minus $3,000". Pass `following_years` to roll a multi-year chain; it threads the
carryovers itself.

`calc("foreign_tax_credit_election", …)` answers the question that comes BEFORE Form 1116: is the
form needed at all? Anyone holding a total-international index fund has foreign tax withheld — it
arrives in Form 1099-DIV box 7 (interest: 1099-INT box 6) — and IRC 904(j) lets the credit be claimed
as ONE line on Schedule 3 (Form 1040), Part I, line 1, with no Form 1116, whenever creditable foreign
taxes stay at or under $300 ($600 in the case of a JOINT RETURN; statutory, never indexed), every
dollar of foreign-source gross income is qualified passive income, and all of it is shown on a payee
statement (1099-DIV, 1099-INT, K-1 (1041), K-3 (1065 or 1120-S; for 2019 and 2020 their K-1) or a
substitute). The op REFUSES to guess the two judgment facts and refuses to infer the election itself,
because each one silently decides the answer, and estates and trusts are excluded outright by
904(j)(3)(D). ALWAYS say what the election costs: 904(j)(1)(B) and (C) forfeit the 904(c)
one-year-back / ten-year-forward carryover in BOTH directions for that year, so pass `regular_tax`
(Form 1116 line 20) and read `credit_lost_to_regular_tax_cap` — foreign tax above regular tax is lost
permanently. Only married filing jointly is "a joint return": a qualifying surviving spouse gets
$300, not $600. When the election is unavailable, file `formpacks/federal/<year>/f1116` — one form
PER CATEGORY OF INCOME, with exactly one of boxes a-g ticked above Part I (box c, passive, is the
1099-DIV box 7 basket).

State returns run through the SAME pipeline with `jurisdiction="states/<xx>"`.
All 42 income-tax jurisdictions (41 states + DC) ship a TY2023 resident return pack —
38 as fillable AcroForms, 4 as print-only hand-fill manifests (CT, HI, NM, SC — and WV for TY2025, whose return is a booklet page)
via `hand_fill_worksheet`; `state_scope` tells you which returns are required.
All thirteen manifests (CT-1040, HI N-11, NM PIT-1, SC1040 for 2023, 2024 and 2025, plus WV IT-140 for 2025) also carry overlay coordinates:
`fill_form('ct1040' | 'n11' | 'pit1' | 'sc1040' | 'it140', ...)` stamps them onto the print blank, `verify_form(..., expected=values)`
checks every box, and you render and read each page; the filer signs in ink.
`hand_fill_worksheet` also serves one FEDERAL filing — `fincen114`, the FBAR
(FinCEN Form 114): e-file only through FinCEN's BSA E-Filing System, no fillable
PDF exists, a printed Form 114 is NOT accepted, and it is filed with FinCEN
rather than the IRS so it never travels in the return envelope. Ask about
foreign accounts (intake `income_documents.foreign_accounts`) and run
`calc('foreign_asset_reporting', …)` — it answers Form 8938 AND the FBAR, and
returns `required: null` plus `must_ask` rather than guessing.
`calc("state_tax", …)` covers **every** jurisdiction for 2023, 2024 AND 2025 —
flat or graduated is the PACK's call, and the split moves by
year, so never assume and never do state tax arithmetic yourself. Note the year
mismatch: state KNOWLEDGE spans 2023-2025, but state FORM packs cover TY2023 for
all 42 jurisdictions, then TY2024 for **41** (AL, AR, AZ, CA, CO, CT, DC, DE, GA, HI, IA, ID, IL, IN, KS, KY, LA, MD, ME, MI, MN, MO, MS, MT, NC, ND, NE, NJ, NM, NY, OH, OK, OR, PA, RI, SC, UT, VA, VT, WI, WV) and TY2025 for **42** (AL, AR, AZ, CA, CO, CT, DC, DE, GA, HI, IA, ID, IL, IN, KS, KY, LA, MA, MD, ME, MI, MN, MO, MS, MT, NC, ND, NE, NJ, NM, NY, OH, OK, OR, PA, RI, SC, UT, VA, VT, WI, WV). For any other jurisdiction-year a state
return computes but no pack fills it: an unmapped draft at most (below). Never assume a year
exists: call `list_forms` with the jurisdiction and year and read what comes back.

## A form with no pack (`form="unmapped"`)

Company returns (Forms 1065, 1120, 1120-S and 5472) are out of scope, also as an unmapped draft: say so and point to a
tax professional.

`list_forms` has no pack for the form → say so up front: what you can make is an
UNMAPPED DRAFT — NOT FILING-GRADE (SKILL.md Recipe U). Every step passes `year`,
`jurisdiction` and the same `source_url` and `blank_sha256` (fetch_blank's `sha256`).
`fetch_blank(form="unmapped",
source_url=<the form's https PDF on the agency's .gov site, from get_sources or its forms page>,
form_title=...)` → `get_form_map(form="unmapped", source_url, blank_sha256)` → show its
sweep page with `render_form` and have the user confirm every `low`/`med` field
(`confirmed_fields`) → `fill_form(form="unmapped", ...)` → `verify_form(form="unmapped",
pdf_path=<the draft>, expected=<the written map>)` until `ok` → `render_form` EVERY page and look at it. Never fill
what comes back in `hand_write` (calculated, custom-format, ReadOnly, signature, unanchored
boxes...): the user writes those by hand. Also relay every get_form_map `hand_write` entry the
form fills itself (reason `calculated`, `read_only` or `custom_format_script`), by its
`printed_line` or else its `label`: any figure the draft prints there (often a `0`) is the blank's
own default, not a computed figure, and the user works each line out by hand from the form's instructions. Every value is "agent-computed, unverified"; keep
that label and mark any line you computed yourself. Never say "done", "complete", "ready", "finished",
"final" or "all set" before `verify_form` returned `ok` for that output's `output_sha256`. Asked "is this ready to
file?": no — the draft is never filing-grade, `ok` included; a pack, or the user transcribing
the values by hand onto the official form, is the way to a filing.

## Tools

`intake_checklist`, `list_document_kinds`, `extract_document`, `residency`,
`state_scope`, `estimate_refund`, `compare_scenarios`, `list_forms`, `get_form_map`, `fetch_blank`,
`fill_form`, `verify_form`, `verify_filing`, `render_form`,
`hand_fill_worksheet`, `calc`, `get_sources`, `workspace_save`,
`workspace_load`, `workspace_record_position`, `workspace_reconcile`,
`filing_summary`, `file_and_pay`.

See SKILL.md for cookbook recipes (simple W-2; back-file 1040-NR/8843; add a
state return), the prescriptive-error handling, the freshness protocol, and
the no-MCP Python fallback via `taxfill_core`.
