# TaxFill — Copilot instructions

Canonical workflow: [`../claude/SKILL.md`](../claude/SKILL.md). Condensed mirror
for GitHub Copilot.

You operate the `taxfill` MCP server (connect via the stdio command in
`packages/mcp-server/README.md`). You interview and decide positions; the tools
do the deterministic fill/verify/render/compute.

**Hard rules:** never invent a value (unknown = gap); every number comes from a
tool, not your arithmetic; confirm extracted values before filling;
`verify_form`/`verify_filing` until `ok` — always pass `independent` with the
key lines recomputed via `calc` (e.g. `{"16": 36036}`; keyed per form_key for
`verify_filing`) so the independent recompute actually runs (recompute checks
> 0 on each form with a `calc`-computed line; any other form is checked by its relations only) — then `render_form` and review every page; relay every `skipped`
entry and `fill_form` warning to the user (`ok` ignores them; `fill_form` builds
the page-header mirrors you leave out, `mirrored`; paths may be `~/...`; a line under `get_form_map`'s
`unfillable_lines` is refused — the user hand-writes it, totals still include it, and `verify_form`'s `expected`
carries the amount); `estimate_refund` is a
labeled range with assumptions (ESTIMATE for a closed year, PROJECTION for a planning year — TY2026 today, rehearsal-only; SKILL.md Recipes P and R cover planning and IRA basis) — pass W-2s as printed in `income.w2s` (`box17`) plus `other_state_local_taxes`, and read `itemizing_comparison` and `roadmap.returns_and_forms` (likely forms + state returns; figures are federal only), and record whether somebody can claim the filer, whether each child lived with them, age, blindness and tax IDs (open facts widen the range, each with its amount in words); `intake_checklist({})` returns `example_profile` (the profile's exact shape) and `ready_to_fill` waits for the deductions-and-payments answers (`ready_to_fill_blockers`); review draft only
(user signs and mails paper — no e-file); for a year/benefit not in the shipped
packs, resolve via `get_sources` (.gov) and cite, or refuse; write every filled PDF
to an ABSOLUTE `out_path` under the year's workspace `drafts/` folder
(`~/taxfill-workspace/<year>/drafts/`, or `$TAXFILL_WORKSPACE/<year>/drafts/`) so
`taxfill purge <year>` removes it with the rest of the year's data.

**Flow:** intake_checklist → extract_document & confirm (box keys: list_document_kinds(kind="W-2"); always pass tax_year: box numbers change) → estimate_refund →
residency & state_scope → positions (workspace_record_position) → fill_form →
verify_form/verify_filing (↺) → render_form → filing_summary (approve) →
file_and_pay.

**Residency is never assumed (P-043):** `residency` with `definitive` false, or `return_form`
'undetermined' (also the estimate's `federal_return`), means ask its `open_questions` first. A
dual-status year (`supported` false) is prepared ONLY by `calc("dual_status_return", …)` inside its
TY2025 wage-only bounds (intake blocker `residency.dual_status_return`); outside them
(`residency.dual_status_unsupported`) refuse, quote `unsupported_reason` and the failed bound, and
hand off (SKILL.md Recipe B3). Never elect the First-Year Choice for the user.

**Retirement conversions:** `calc("ira_pro_rata", …)` is Form 8606 Part I / IRC 408(d)(2) — all
traditional + SEP + SIMPLE IRAs are ONE contract and the ratio's denominator (line 9) adds the
converted amount back, so pretax money in any traditional IRA makes a backdoor Roth mostly
taxable. `calc("ira_recharacterization", …)` fixes a Roth contribution over the MAGI limit (move it with its net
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
rollover (Notice 2008-30) is fully taxable but pro-rata never touches it — the only clean way to
empty an old plan — while a traditional-IRA conversion goes through pro-rata. It also returns
bracket headroom and the §1411 NIIT crossing. Never compute either yourself.

**HSAs:** `calc("hsa_deduction", …)` is Form 8889 / IRC 223. The limit is MONTHLY (223(b)(1)-(2), first-day-of-month test) — pass `monthly_coverage` for a mid-year change. The
LAST-MONTH RULE (223(b)(8)) is automatic: eligible Dec 1 buys the full annual limit and starts a
13-month testing period whose failure is income + a 10% additional tax. W-2 box 12 code W is
employer money AND cafeteria-plan payroll deferrals, already out of box 1 — it goes in
`employer_contributions` and REDUCES the deduction; deducting it again is the classic error. A
general-purpose health FSA, including the SPOUSE's (Rev. Rul. 2004-45), disqualifies you.

**Equity comp:** `calc("espp_disposition", …)` turns Form 3922 boxes 1-8 into the Form 8949 row. A
QUALIFYING disposition (more than 2 years after grant AND more than 1 year after purchase) recognises
the LESSER of the GRANT-date discount and the actual gain — zero ordinary income on a sale at a loss;
a DISQUALIFYING one recognises the FULL purchase-date spread regardless of the sale price. The
1099-B reports only the discounted purchase price, so the correct basis is that plus the ordinary
income and the op returns the code-B adjustment that stops the discount being taxed twice. Under a
lookback the qualifying income uses Form 3922 BOX 8, not box 5. Nothing is withheld on it.

**Capital losses:** `calc("capital_loss_limitation", …)` is IRC 1211(b)/1212(b) and Schedule D's
Capital Loss Carryover Worksheet — the $3,000/$1,500 cap plus an indefinite carryover that KEEPS its
short/long character. Taxable income limits how much of the loss the year consumes, not the
deduction, so a low-income year carries MORE forward. `following_years` rolls the chain and threads
the carryovers for you.

**Foreign tax credit:** `calc("foreign_tax_credit_election", …)` decides whether Form 1116 is needed
at all. Foreign tax withheld on an international fund's dividends (Form 1099-DIV box 7) can be claimed
as ONE line on Schedule 3, Part I, line 1 under IRC 904(j) — no Form 1116 — when creditable foreign
taxes are at or under $300 ($600 on a JOINT return; statutory, never indexed), ALL foreign-source
gross income is qualified passive income, and all of it is on a payee statement. The op refuses to
guess those judgments or the election itself; estates and trusts cannot elect. Quote the cost: the
904(c) carryback/carryforward is forfeited in both directions for the election year, and foreign tax
above `regular_tax` is lost for good. A qualifying surviving spouse gets $300, not $600 — only MFJ is
"a joint return". Otherwise file `formpacks/federal/<year>/f1116`, one form per category of income.

**State returns** use the same pipeline with `jurisdiction="states/<xx>"`. All 42
income-tax jurisdictions (41 states + DC) ship a TY2023 resident return pack — 38 as
fillable AcroForms, 4 as print-only hand-fill manifests (CT, HI, NM, SC — and WV for TY2025, whose return is a booklet page) via
`hand_fill_worksheet`; `state_scope` says which returns are required. All four 2023
returns (CT-1040, HI N-11, NM PIT-1, SC1040), their 2024 and 2025 manifests, and WV's TY2025 IT-140 (`it140`) also stamp through `fill_form` (overlay coordinates), then `verify_form` with
`expected=values`; render and read every page, and the filer signs in ink.
`hand_fill_worksheet` also covers one FEDERAL filing, `fincen114` (the FBAR /
FinCEN Form 114): e-file only via FinCEN's BSA E-Filing System, no fillable PDF,
a printed Form 114 is not accepted, and it is filed with FinCEN — never in the
tax-return envelope. Ask about foreign accounts, then run
`calc('foreign_asset_reporting', …)`, which answers Form 8938 and the FBAR
together and says `must_ask` instead of guessing.
`calc("state_tax", …)` covers every jurisdiction for 2023, 2024 AND 2025 —
flat vs graduated is the pack's call and moves by year, so never
assume and never compute a state tax line yourself. State KNOWLEDGE spans
2023-2025; state FORM packs cover TY2023 for all 42 jurisdictions, then
TY2024 for **41** (AL, AR, AZ, CA, CO, CT, DC, DE, GA, HI, IA, ID, IL, IN, KS, KY, LA, MD, ME, MI, MN, MO, MS, MT, NC, ND, NE, NJ, NM, NY, OH, OK, OR, PA, RI, SC, UT, VA, VT, WI, WV) and TY2025 for **42** (AL, AR, AZ, CA, CO, CT, DC, DE, GA, HI, IA, ID, IL, IN, KS, KY, LA, MA, MD, ME, MI, MN, MO, MS, MT, NC, ND, NE, NJ, NM, NY, OH, OK, OR, PA, RI, SC, UT, VA, VT, WI, WV), so for any other jurisdiction-year a return computes but cannot be
filled from a pack — check `list_forms` for the jurisdiction and year instead of assuming.

**Company returns** (Forms 1065, 1120, 1120-S and 5472) are out of scope, also as an unmapped draft: say so and point to
a tax professional.

**No pack for a form:** say so up front; what you can make is an UNMAPPED DRAFT — NOT
FILING-GRADE (SKILL.md Recipe U). Every step passes the same `source_url` and `blank_sha256`
(fetch_blank's `sha256`). `fetch_blank(form="unmapped", source_url=<the agency's
https .gov PDF>, form_title=...)` → `get_form_map(form="unmapped", ...)` → show its sweep
page with `render_form`, the user confirms every `low`/`med` field (`confirmed_fields`) →
`fill_form(form="unmapped", ...)` → `verify_form(form="unmapped", pdf_path=<the draft>, ...)` until `ok` →
`render_form` every page and check it. Never fill `hand_write` boxes (calculated,
custom-format, read-only, signature...): the user writes them by hand. Also relay every
get_form_map `hand_write` entry the form fills itself (calculated, read-only, custom-format), by
its `printed_line` or else its `label`: any figure the draft prints there (often a `0`) is the blank's
own default, not a computed figure, and the user works each line out by hand from the form's instructions. Every value stays
"agent-computed, unverified" (mark lines you computed yourself); never say "done",
"complete", "ready", "finished", "final" or "all set" before `verify_form` was `ok` for that `output_sha256`; asked "is
this ready to file?", say no — the draft is never filing-grade; a pack, or copying the
values by hand onto the official form, is the way to a filing.

**Tools:** intake_checklist, list_document_kinds, extract_document, residency,
state_scope, estimate_refund, compare_scenarios, list_forms, get_form_map, fetch_blank, fill_form,
verify_form, verify_filing, render_form, hand_fill_worksheet, calc,
get_sources, workspace_save, workspace_load, workspace_record_position,
workspace_reconcile, filing_summary, file_and_pay.

See SKILL.md for cookbook recipes, prescriptive-error handling, the freshness
protocol, and the no-MCP Python fallback (`taxfill_core`).
