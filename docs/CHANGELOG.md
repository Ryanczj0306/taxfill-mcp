# Changelog

Every release of TaxFill: the `taxfill-core`, `taxfill-mcp` and `taxfill-web` packages on PyPI, which share one
version, and the `taxfill.mcpb` bundle attached to the GitHub release. The format follows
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
income-tax return for the person's review: it fills the official PDFs from confirmed inputs, checks the math,
and gives a sign-and-mail checklist. Not tax advice, not a tax preparer: every output is a review draft that the
person checks, signs and files.

### Coverage

<!-- BEGIN GENERATED release counts: scripts/sync_doc_counts.py --write rewrites this block until the section heading is dated -->
- **23 MCP tools** over stdio, among them `calc` with **50 deterministic ops** over cited per-year tax data; `taxfill call` runs the same tools from a shell for agents without MCP.
- **29 tax-document kinds** that `extract_document` structures and validates (W-2, the 1099s, the 1098s, 1042-S, the K-1s, …).
- **155 federal form packs**: TY2019 1 · TY2020 1 · TY2021 1 · TY2022 5 · TY2023 35 · TY2024 35 · TY2025 38; planning year TY2026 39.
- **133 fillable state packs** (TY2023 48 · TY2024 41 · TY2025 41 · TY2026 3) plus **13 print-and-hand-fill state worksheets** (CT, HI, NM and SC for 2023–2025; WV for 2025). Of the 42 income-tax jurisdictions, a state return fills for all 42 in TY2023, 41 in TY2024, all 42 in TY2025 and 3 in TY2026.
- **A FinCEN Form 114 (FBAR) worksheet** for 2023–2026, for keying into FinCEN's BSA E-Filing System.
- **Tax knowledge**: federal 2019–2026 (2026 is planning-only); state, all 42 income-tax jurisdictions for 2023, 2024 and 2025; 3 so far for 2026.
<!-- END GENERATED release counts -->

### Added

- **The packages and a bundle.** `taxfill-core` is the engine (intake, residency, calc, fill, verify, render,
  workspace) with the knowledge and form-pack data inside the wheel. `taxfill-mcp` is the stdio MCP server
  (`uvx taxfill-mcp`) plus the `taxfill` CLI. `taxfill.mcpb` is a bundle for Claude Desktop that installs the
  published server on first launch; it uses the experimental uv runtime of the MCPB format (manifest 0.4), which
  is untested in Claude Desktop so far (see "Not in this release").
- **TY2025 is the newest filing-grade tax year.** The TY2026 packs are provisional and `fill_form` refuses them, those
  on a final form too: the IRS has not published all 2026 forms and instructions yet. Projections for 2026
  come from `estimate_refund` and `compare_scenarios`; a rehearsal fill of a 2026 form is available only
  through the `taxfill-core` Python API, not through the MCP server or the `taxfill` CLI. The exception is the
  2026 Form 1040-ES, whose vouchers are paid during 2026 and fill normally.
- **The first TY2026 state returns, for planning.** Arizona Form 140, New Jersey NJ-1040 and Virginia Form 760 are
  mapped from the states' final 2026 blanks, with each state's 2026 rates, credits, law changes and filing rules
  cited to its own 2026 documents. A state year follows the federal year: until TY2026 is filing-grade, `state_tax`
  labels the figure a projection, `fill_form` and `verify_form` refuse the form, and `filing_summary` and
  `file_and_pay` say NOT READY TO FILE. No other state has a TY2026 pack yet.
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
- **An unmapped draft for a form with no pack.** With `form="unmapped"`, `fetch_blank`, `get_form_map`, `fill_form` and
  `verify_form` turn an agency's official blank into an unverified draft to copy by hand. Every page is stamped
  "UNMAPPED DRAFT — NOT FILING-GRADE", and it never becomes filing-grade.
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
  warning, and `verify_form` checks every header against page 1. One of these packs is California's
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
  TY2026 and years before 2023, a carryback, cents, an original return that does not add up, a balance due without
  what was paid with it, a refund received that is not the one claimed without the reason, and an earlier amendment
  without its figures.
  - Filing status: a change from married filing jointly to any other status is refused, quoting the instructions
    ("you can't change your filing status from a joint return to separate returns after the due date of the original
    return"); the cases it does not work are named (a change by the due date, Pub. 501's personal representative for
    a decedent, an annulled marriage). A change to married filing jointly from MFS, HOH or single (and, as the op's
    own limit, QSS) is figured only when the new `spouse_filed_original` input is false: when the spouse filed an
    original return, its payments and refund are not inputs, and the spouse's refund would otherwise be paid twice.
  - `previously_adjusted['5']` must follow column A's lines 3, 4a and 4b (or be the actual negative taxable income
    under the instructions' Line 5 rule); a 2024 Schedule 3's second write-in row (`13z.type_continued`) joins line 15.
  - The 1040-X packs check C = A + B on every line, column A's own arithmetic and 21 = 22 + 23, and print negative
    amounts in parentheses, as the instructions ask (also Part I's column B, a drop in dependents).
  - `verify_filing` ties column C to the corrected Form 1040 and its Schedule 3, checks the header year and column A
    line 5, fails a 1040-X with amounts beside a Form 1040-NR and fails two corrected returns. A 1040-X filled exactly
    per the Form 1040-NR paper procedure (page 1 blank but for name, address and SSN/ITIN) verifies ok beside its Form
    1040-NR, with the blank year and filing status SKIPPED under that caution.
  - A 1040-X completed per the instructions' "which lines to complete" chart (lines 4a-23, 5-23, 6-23 or 11-23,
    also when the chart's first line is $0 and left blank) is not failed on the blank lines above the change: those
    checks are SKIPPED with the chart quoted. A change that reaches above its chart row (for example an income change
    kept as lines 11-23, or as lines 4a-23 when line 5 moves by more than lines 4a and 4b explain) FAILs.
  - A TY2026 rehearsal (`verify_filing(rehearsal=True)`, core only) reports the 1040-X ties as SKIPPED.

  The filing manifest takes line 23 (`applied_to_estimated_tax`), and a federal Form 1040-X marked `amended: false` is
  refused; it used to get the original return's checklist. Knowledge for 2023-2025 names the Form 1040 and Schedule
  3 lines the op reads (`form_lines`). Not covered: Part I (dependents) in the op, a 1040-NR or dual-status
  amendment's numbers, carrybacks, a joint-to-separate change, and a separate-to-joint change when the spouse filed
  an original return.
- **TY2025 First-Year Choice, a wage-only dual-status return and 1040-NR amendments (P-045).** Three `calc` ops,
  each worked from the official 2025 texts (Pub. 519 (2025) pp. 10-12, 48 and 51; the 2025 Form 1040-NR and Form 1040
  instructions; the Form 1040-X instructions, Rev. December 2025) and each refusing what it does not work:
  - `first_year_choice`: eligibility (no green card, the 2025 test not met, no 2024 residency or choice), the earliest
    qualifying 31-day period and its 75% window with up to 5 days of absence, the earlier runs that fail, the 2026
    test pending with its projected earliest date, Form 4868 timing and the risk past October 15, and a statement
    draft. It never elects on its own (`elect: true` on an available result) and never reads residency from a visa
    label.
  - `dual_status_return`: a W-2-wages-only TY2025 year, arrival or departure, single or married filing separately,
    itemized deductions only. It gives the return ("Dual Status Return") and the attached, unsigned statement ("Dual
    Status Stmt") on the right forms, the tax on both periods' wages, the withholding reconciled and both forms'
    relations checked. `file_and_pay` gives its manifest item a PREPARED note in place of the unsupported banner.
    `verify_filing` checks a dual-status pair's labels, its "Other" boxes and Form 1040 line 12c. Other income,
    treaty claims, dependents, joint returns and other years stay unsupported.
  - `amend_1040nr`: the paper Form 1040-X for a TY2025 Form 1040-NR, or a Form 1040 <-> Form 1040-NR switch. The
    1040-X takes identity and Part II only. The corrected return is marked "Amended". The comparison and the payment
    reconciliation are kept review-only, apart from the printable values. A corrected 1040-NR is checked as a
    nonresident's (no standard deduction but India Article 21(2), no joint or head-of-household status), and a switch
    needs the residency tool's settled answer. `form_1040x` still refuses these and points here. `verify_filing`
    fails a 1040-X beside a Form 1040-NR whose "Other" box does not say "Amended" (Pub. 519 (2025) p. 51).
  - Two synthetic demos: `first-year-choice` and `amend-1040nr`.
- **The nonresident ops, end to end (P-045 audit, 2026-12-21).** Intake, `residency`, `estimate_refund`,
  `filing_summary`, `file_and_pay`, the tool descriptions, the skills and the guides state the same bounds.
  - A TY2025 dual-status year inside `dual_status_return`'s bounds gets the blocker `residency.dual_status_return`
    until the op's inputs are recorded: the W-2s, the paystubs that split them by pay date, the Form 1095-A and
    foreign-account answers, and the first day present. The first day present is asked unless the residency starting
    date is the green card's (Pub. 519 (2025) p. 10: "the earlier of" the two). Outside the bounds,
    `residency.dual_status_unsupported` stays and names the bound that failed. Every W-2 spelling intake accepts
    counts as wages, and a year whose W-2s are all answered "not applicable" is refused, not asked again.
  - The estimate says "FULL-YEAR APPROXIMATION, not the dual-status return" inside the bounds and "NOT SUPPORTED:
    full-year approximation (<the bound>)" outside them. A TY2025 dual-status return mails to the dual-status address
    in the Instructions for Form 1040-NR (2025) p. 13. An elected First-Year Choice attaches its signed statement and
    puts the wait for the 2026 substantial presence test first; a 1040-NR to 1040 switch gets the paper Form 1040-X
    procedure.
  - A 6th calendar year as a student is flagged (Pub. 519 (2025) p. 7) and asked, never treated as exempt.
  - Synthetic Texas controls: F-1 OPT to H-1B on October 1, 2025 (92 counted days, Form 1040-NR, the choice open but
    not made), the STEM OPT student who stays exempt all year, and the 6th-year student.
- **TY2026 finals and re-drafts, read 2026-12-21 and 2026-12-23 (JT6).** The 2026 year stays provisional.
  - The final Form 1040-V (2026) moves Arizona, Colorado, Oregon, Pennsylvania and Washington's with-payment address
    to P.O. Box 1214, Charlotte (the draft grouped them with Louisville). `file_and_pay` follows it, and a TY2026
    dual-status return with a payment takes the 1040-V's dual-status row, P.O. Box 1303, Charlotte.
  - The finals of Pub 915 (2026), the Instructions for Form 2441 (2026), Form 2441 and Form 8863 now back the
    taxable Social Security, dependent-care and education-credit blocks; no figure changed.
  - The IRS re-created two drafts at the same URLs. Schedule A ("Created 12/9/26"): line 13 is "Reserved" on a
    read-only box and line 15 takes the worksheet's line 7, so the pack no longer fills 13 or checks `15 == 13 + 14`;
    it stays a draft. Form 4868 ("Created 12/1/26"): wording only.
  - Form 4868 (2026) is final since 2026-12-23. Its pack and the 2026 due dates now cite that final; no box, no date
    and no quoted sentence changed. Like every 2026 return form it fills in rehearsal mode only.
  - Not final yet: Forms 1040-X, 2210, 8949 and 8995, Schedules 3-A, A and A (Form 1040-NR), the 2026
    Instructions for Form 1040 and 1040-NR (posted as drafts; no address or filing threshold is taken from a draft)
    and Pub 501.
- **Corrected for TY2026: who is paid the refunded part of the EIC, the ACTC and the AOTC.** The rule behind the draft
  Schedule 3-A is final (T.D. 10064, Treas. Reg. 1.32-4, filed December 21, 2026, scheduled for publication on December
  23, 2026) and covers calendar year 2026. That part, the credits over the tax, is paid only with a U.S. citizen, a U.S.
  national or a qualified alien (8 U.S.C. 1641) on the return on the day it is filed. An H-1B or F-1 holder is none of
  these, also when they are a resident for tax.
  - `estimate_refund` used to count that money in its point and to leave it out of the low end only. When the filer, on a
    joint return both spouses, is recorded as not qualified, every figure now leaves it out (point, range, each filing
    status and `compare_scenarios`), on a ledger line of its own, `public_benefit_held_back`. The credits keep their full
    lines, also as inputs of the estimated tax safe harbor (IRC 6654(f)(4)). Two separate returns take the deduction
    method that is better with the money that is paid.
  - The status that counts is the one in force on the day the return can be filed: a visa that has ended or has not
    begun settles nothing, and "green card pending" is no green card. What the profile leaves in doubt is not counted on:
    only the high end has the money. With nothing recorded, or a battered alien whose case the IRS has to decide, only
    the low end leaves it out. Either way the result names the refunded part, the figure to count on and the fact to
    record, and `compare_scenarios` prints each scenario's other figure and says when the best one depends on it.
  - T status counts as qualified: the final definition cites all of 8 U.S.C. 1641, the proposed one cited 1641(b) only.
  - The 6% excise on excess IRA contributions no longer counts as tax that the credits pay: the 2026 Schedule 2 lists
    it in Section B, which Schedule 3-A leaves out.
  - The rule changes no year before 2026.
- **Corrected for every year: who gets the EIC and the child tax credit in `estimate_refund`.** The estimate counted both
  for any filer, so a parent with an ITIN could be shown thousands of dollars too much.
  - A recorded tax ID that is an ITIN, the filer's or on a joint return the spouse's, now ends the EIC (IRC 32(c)(1)(E)
    and 32(m)). From 2025, when no filer has a Social Security number, a child counts for the $500 credit for other
    dependents instead of the child tax credit (IRC 24(h)(7)).
  - Without a qualifying child the EIC needs a filer, or a spouse on a joint return, of 25 to 64 at the end of the year
    (IRC 32(c)(1)(A)(ii)(II); for 2021 from 19, a student from 24, with no upper age). A recorded age outside ends it.
  - What the profile does not say is said in the answer, with the amount: no tax ID or date of birth recorded, a child of
    19 to 23 in school (a larger credit), a separated spouse. These sentences hung on a label that no year has printed
    since the packs carry the IRS's EIC Table, so nobody saw them.
- **Corrected: the qualified business income deduction in `estimate_refund`.** For 2025 the estimate now takes it as Form
  8995 does, up to the income threshold; above it, and for the years whose pack has no Form 8995 figures (2019 to 2024 and
  2026), the answer names the deduction as missing. It was left out without a word.
- **Corrected: `compare_scenarios` with `income_overrides` on the first scenario.** The attribution walked from the income
  without them, which gave steps for changes that were none, or an error instead of an answer.
- **The finals watch reads the knowledge pack.** `scripts/check_finals.py` stops re-alerting a publication whose
  final the year's knowledge already records (Pub 1040 (2026) was re-alerted on every run). It watches the finals of
  the irs-dft drafts the knowledge cites by URL and files them in their own `ty<year>-finals: re-verify knowledge`
  issue (the 1040-V and Pub 915 finals had posted unseen). A 200 that is not a PDF is an error, never "posted", and
  the drafts watch of `check_watches.py` reports such a page as BLIND.
- **Freshness (issue #3): every drift and network red of 2026-12-21 fixed at its source, nothing quarantined.**
  - Georgia moved its fillable forms to FillableFormsV2: Form 500 2023-2025 re-pointed, and 2025 re-pinned to the
    build Georgia serves. That build ships its 525-TV voucher shown with "Paper Return" pre-ticked; a new optional
    pack key, `start_hidden`, keeps the voucher hidden until written. The driver's-license box takes 8 characters.
  - Idaho Form 40 2023-2025 and the 2024 IL-1040 re-pinned (re-saves with no field change).
  - The NJ 2025 NJ-1040 and OK 2025 Form 511 packs, and the NJ and OK 2025 knowledge, cite their dated 2025 paths
    now that the "current" paths serve the 2026 documents; every quoted span re-read verbatim there. Utah's and
    Illinois's 2025 knowledge stay on their "current" folders, which still serve 2025, on a short reasoned list.
  - Re-pointed: the FBAR line-item instructions (fincen.gov/system/files), the Kansas 2025 estimated-tax voucher (an
    archived copy; Kansas removed it), Alabama's overtime notice and the Illinois 2023 instructions.
  - The TY2026 states watch stays on the paths where the 2026 blanks post. The anchor benchmark and the label
    measurement are re-measured on the re-pinned blanks.
  - From the review: the dual-status statement shows its period's withholding on line 25d and the return
    identifies it to the right of its line 25d (`hand_write`), as the Form 1040-NR instructions say; verify skips
    the statement's payment-total relation. A First-Year Choice result is replayed from its own inputs before it
    is accepted, and a departure year with a 2025 residency start is refused. `verify_filing` treats a corrected
    Form 1040 marked "Amended" beside a blank 1040-X as the paper switch from Form 1040-NR, and gives a lone
    labelled dual-status return a caution, not a failure.
- **The TY2023 claim-of-right credit is on Schedule 3 line 13b.** `calc` `claim_of_right_repayment` and the 2023
  knowledge named line 13d, the deferred net 965 tax line; the 2023 face prints the section 1341 credit at 13b
  (pitfall P-025 now reads 13d in 2021-2022, 13b from 2023).
- **Form 1040 line 37 includes the estimated tax penalty.** The 2023-2026 Form 1040 and 1040-NR packs now check
  line 37 as the tax owed plus line 38, and the overpayment lines as the overpayment less line 38, as the Form 1040
  instructions direct; a return that added the penalty used to fail `verify_form`.
- **Corrected: `verify_filing` failed correct returns when it held one form against another.** Its rules know where an amount
  usually goes; they did not know the cases in which the forms themselves say something else, and the message then asked for
  a right form to be filled in again. If you changed a form because of such a message, work it out again and verify the whole
  filing once more. For TY2022-2026:
  - Several copies of a form. The Schedules SE of two spouses and the Schedules C of several businesses are added up. Of
    several Forms 1116, Forms 8863, Schedules B, E or 1-A, the copy with the totals is checked. Two Forms 1116 for two
    categories with a Part IV each, and only one of the credits on Schedule 3, is a failure: the other credit is lost.
  - Two federal returns of one year in one filing, as of spouses who file apart: each goes with the schedules whose form_key has
    the same ending ('f1040_2', 'sched_1_2'). What the keys do not settle is skipped.
  - The name and number on a Schedule C or SE of a joint return can be those of either spouse. The identity check wanted one
    name and one number on all forms, and failed every couple with a Schedule SE for the second spouse.
  - A part that stays empty: Part II of Form 2441 when the employer's benefits used up the costs; line 41 of a Schedule E with
    rentals only, where line 26 goes to Schedule 1 (`verify_form` no longer asks for it on the schedule alone, TY2023-2026); a
    part of Schedule B with no more than $1,500.
  - A year with two residencies. The schedules are held against the return and not against the form that is only its
    statement, and the deductions of both parts are added.
  - Returns of two years in one filing: each goes with the schedules of its own year. Somebody with a Form 1040-NR is no
    longer told to attach a Form 1040, and Schedule B is held against its lines 2b and 3b.
  - Schedule A (Form 1040), TY2023-2026: line 2 is held against the adjusted gross income when it is filled in. A total that
    is not the deduction on Form 1040 gives a note and no failure; it is right for somebody who took the standard deduction
    and attaches the schedule to a California return. A deduction below the standard one is a failure.
  - Schedule A (Form 1040-NR), line 1b, is held against the limit of the filing status and the income. The form's own check knew
    the largest limit only ($10,000, in TY2025 $40,000, in the TY2026 draft $40,400) and failed every married person with a
    separate return who took half of it, which is right. If you raised line 1b because of it, put it back. `verify_form` on the
    schedule alone now refuses only more than the largest limit.
  - What cannot be checked is listed as skipped, with the reason and what to compare by hand.
- **Corrected: the federal income on a state return, in `verify_filing`.** For TY2023-2026 the check held it against Form 1040
  even when the state wants another amount, and asked you to put that amount on the state form. If you followed it, look at the
  state return again.
  - Couples whose state return and federal return are not for the same persons: one of two spouses with a joint federal return,
    or one state return for two federal returns, registered partners included (AZ, CA, DC, DE, GA, IL, KY, MA, MD, ME, MI, NC,
    NE, NY, OK, OR, RI, UT, VA, VT, WI, WV, as far as each state allows it). The line is skipped, with what it should show.
    Where the state takes a separate return after a joint federal one in some cases only, the note says in which; Massachusetts
    (from TY2024) and Maine want a joint return otherwise. With both federal returns in the filing, one state return is held
    against their sum.
    Oregon, Utah and Vermont want a mark on the form in that case, and a missing mark is still a failure.
  - Couples who file apart on one form in Delaware and Kentucky: the two columns are added up.
  - Deductions above the income: Iowa wants the negative amount on IA 1040, line 2. If you put 0 there because of the check, you
    may have paid Iowa tax on additions that the negative amount takes away. Colorado takes an amount below zero on line 1 too.
  - Colorado without the TABOR refund, Louisiana with Schedule E or an income below zero, an Illinois loss that goes to other
    years, a loss that is marked with a box instead of a minus sign (DC, KS, MA, OH, VA), and registered partners with
    California's worksheet.
  - Form 1040-NR beside a state return: the income is checked where the state's text names that form (AZ 140NR and 140PY for
    TY2023, DC, IL, MI, MN, OH, OR, UT); elsewhere you are told which line to compare.
- **A printed count is checked against its boxes (pitfall P-047).** `verify_form` and `verify_filing` read a form's
  printed math from the PDF for check boxes (ticked is 1) and typed numbers too, not for money lines only. The Delaware
  PIT-RES (2023-2025) and PIT-NON (2023) packs now compare "Enter number of boxes checked" with the 60-or-over boxes; a
  ticked box beside a count of 0 used to pass. A correct Oklahoma Form 511 for 2024 whose typed counts are multiplied
  by $1,000 or $40 used to fail, and now passes.
- **Right-aligned and centred boxes also look right in macOS Preview (pitfall P-048).** Preview reads a box's text
  alignment on the box only, and many state blanks set it on the field above. Amounts were drawn from the left there,
  on Oregon's OR-40 in other digit cells. The fill now states the alignment on each box it writes; the values are the
  same.
- **Residency is never assumed (pitfall P-043).** The `residency` tool says whether its answer is settled.
  - Its result carries `definitive`, `open_questions`, `return_form` ('1040' / '1040-NR' / 'dual_status' /
    'undetermined') and `supported`.
  - It takes `first_us_entry`, `lpr_start`, `first_day_present` and `following_year_days`.
  - A timeline that starts on OPT, or after the first U.S. entry, is flagged when earlier time could flip the answer.
  - The arrival-year split keys on the first day present in the year (IRS residency Examples 6, 7, 9 and 10; Pub 519
    (2025) pp. 9-10, with its 10-day de minimis).
  - A green card that starts during the year makes a dual-status candidate, also with no visa timeline (intake then
    asks for the earlier status and the prior-year days); one that starts after the year leaves that year a visa
    filer's year, never a settled Form 1040.
  - A declared U.S. person is classified on the green card test, never as a nonresident.
  - Intake keeps `ready_to_fill` false with `residency.undetermined`; with `residency.dual_status_return` for a TY2025
    dual-status year inside `calc` `dual_status_return`'s bounds, until that op's inputs are recorded (the first day
    present among them, never the visa period's start); or with `residency.dual_status_unsupported` outside them, the
    failed bound named. While it does, `next_questions` holds a question whose answer can settle it (a missing day
    count, the timeline, the first day present, the prior-year return) or a `residency.facts_check` naming the
    reasons.
  - `estimate_refund` brackets the other reading of an unsettled answer. It reports `federal_return` and
    `residency_definitive`, and never routes an undetermined filer to Form 1040-NR. Intake, `estimate_refund` and
    `compare_scenarios` read the profile through one residency view, so intake is ready exactly when the estimate is
    settled (day counts from I-94 history settle a near-183-day recount in all three), and `compare_scenarios` never
    recommends head of household on an unsettled residency.
  - A recorded prior-year return the facts contradict (CHECK THE PRIOR-YEAR RETURN, either way) leaves the answer
    unsettled and asks which is wrong. When the prior year's own First-Year Choice was open (IRS residency Example 8),
    intake asks whether that return made the choice, and every recorded answer has an outcome ('not_filed': no choice
    made).
  - Near-threshold answers on remembered counts (183-200 weighted days, 28-30 days in the year) carry a DOUBLE-CHECK
    THE DAY COUNTS note and stay settled, by design: Pub 519's 31-day and 183-day tests are bright lines.
  - The `intake_checklist` description names the residency blockers.
- **The FICA exemption follows the status and the residency, not the visa label (pitfall P-046).**
  - `employee_fica` refuses an exempt F-2 / J-2 / M-2 / Q-3 segment (Pub 519 (2025) p. 61: covered). It flags any
    other non-F/J/M/Q exempt segment and a missing residency classification.
  - In an F-1 -> H-1B year, FICA on the H-1B part is owed, never "withheld in error", also when days pass between the
    two statuses; a B-1/B-2 visit in between is skipped. Intake and `estimate_refund` limit the refund claim to the
    F-1 part of W-2 boxes 4 and 6.
  - In a dual-status F/J year the intake note says FICA is owed from the residency starting date; an unsettled year
    never says "likely withheld in error".
  - The dual-status roadmap lists Form 8843 only when an F/J/M/Q period falls in the year, and the India student
    treaty note also matches "Republic of India".
- **Two sources named correctly.** The Texas no-income-tax entry now cites the Texas Comptroller (Publication
  #96-1774) instead of a "TX Department of Revenue", and the late-Form 8843 consequence cites the IRS Substantial
  Presence Test page.
- **`taxfill doctor`, an offline setup check.** It checks, without going online or reading anything about the person,
  what the server needs: Python and the installed packages (matching versions, the MCP SDK below 2), the bundled data,
  that the server starts and lists its tools, that the workspace folder can be written (it never lists the workspace
  or reads your files; it only checks the cached public blank forms by name), the blank-form cache and uv. Each check prints `[ok]`, `[warn]`, `[FAIL]` or `[info]`, with a fix under any that has
  something to do, then a `Result:` line, and the command exits 1 on a FAIL. `--json` gives the same report; both show
  the home folder as `~`, so they can be pasted into an issue. `--clients` prints the MCP config for Claude Code,
  Claude Desktop / Cowork, Codex CLI (`~/.codex/config.toml`) and VS Code with GitHub Copilot (an `mcpServers` entry
  for `~/.copilot/mcp-config.json` or a workspace `.mcp.json`, then the older `.vscode/mcp.json` form of VS Code's
  deprecated Local harness) with absolute paths, under a warning that it holds the home-folder path; the Codex TOML
  is valid for any path (a TOML basic-string escape, not JSON's). `taxfill --version` prints both package versions.
- **`taxfill-mcp` started by hand in a terminal** prints one line on stderr: an MCP client starts it, how to run
  `taxfill doctor` for this install, and that Ctrl+C (or Ctrl+D) quits; Ctrl+C exits at once with code 130. stdout
  carries only the protocol, and an MCP client's pipe gets neither the hint nor the handler.
- **`taxfill demo`, synthetic examples through the real tools, offline.** Fictitious taxpayers (`--list` names
  them) run through the same tool registry as the server, each
  checked against the results docs/EXAMPLES.md writes down for it. The workspace is a temporary folder (deleted
  unless `--keep`), never the person's own, and nothing is downloaded: a fill step runs only when its blank is
  already cached. `--list`, `--scenario ID`, `--json`, and `--steps`, which prints each step as a ready `taxfill
  call` command line that starts the way the install runs `taxfill` (`uv run taxfill` in a source checkout, `uv run
  --project <checkout> taxfill` elsewhere; doctor's `Next:` line does the same and, like the rest of its default
  report, shows the home folder as `~`, also when it is a symlink). It exits 0 when every expected result holds, 1 on a mismatch or a tool error, 2 for an unknown
  scenario.
- **`taxfill --root DIR call <tool>` works under DIR.** `call` used to ignore `--root`, so the workspace tools wrote
  to the default workspace. It now passes the root to every tool that takes one when the JSON arguments leave it out,
  and makes DIR the call's workspace, so `fetch_blank`'s `local_blank` copy lands under DIR too. The blank cache does
  not move: the call uses the cache it would use without `--root`. `taxfill --root DIR purge <year>` removes the copy,
  also from a year folder that holds only that copy (pitfall P-044).
- **Setup docs for each client.** The README, now also in Simplified Chinese (README.zh-CN.md), and the user guide
  give the MCP config for Claude Code, Claude Desktop / Cowork, Codex CLI and VS Code (GitHub Copilot: its own
  `~/.copilot/mcp-config.json`, not the deprecated `.vscode/mcp.json`), checked against each client's own
  documentation, and troubleshooting starts from `taxfill doctor`. The Chinese README's privacy section carries every
  caveat of the user guide's "Privacy, in plain words" (filled PDFs saved outside the drafts folder, files you saved
  yourself, disk encryption), and the post-release grep catches its Chinese pre-release wording. CONTRIBUTING has a
  "Your first contribution" path. The GitHub issue forms (bug report, wrong number, form or state request, setup or
  docs) each require a no-personal-data checkbox, and blank issues are turned off.
- **The MIT LICENSE ships in every distribution** (each wheel's `.dist-info/licenses/` and each sdist), and the
  `.mcpb` manifest's `verify_form` description is whole again: it stopped mid-sentence.
- **An offline release pre-flight for maintainers.** `scripts/release_check.py` (in the repository, not the
  packages) checks the version sites, the CHANGELOG, the bundle manifest and the files `mcpb pack` would ship, the
  tracked files (every SSN/ITIN-shaped value, dashed or undashed after an identifier key, must be in the synthetic
  999-88 range or on an explicit placeholder list; a leading 9 is not enough, since ITINs start with 9), and the
  packages built offline, and prints `release-ready: yes/no`. It never uploads, tags or
  pushes.

- **The start of a local web app, `taxfill web`.** For people with no AI assistant: an app in the browser, in Chinese
  and English, served from the user's own computer (127.0.0.1 only, an address that works once, no telemetry). It is a
  third package, `taxfill-web`, installed with `taxfill-mcp[web]`; the MCP server does not need it. It has a start page,
  creating and deleting returns in the shared workspace, and a practice run that compares a made-up person's filed Form
  1040 with their W-2 line by line, with sources. `--no-browser` only prints the address.
- **The web app asks the identity questions and takes documents.** Plain questions about status, visa history, trips,
  household, states and earlier returns, saved one by one; the engine's residency answer as a form with reasons and IRS
  sources, or the fact that is missing; and typed-in W-2, 1042-S, 1099 and other boxes with arithmetic checks. In core:
  `presence` (trips to days in the U.S.), `entered_documents`, and `Workspace.save_answers`. The CLI and the MCP tools
  read a year's own return as the app saved it, and the reverse.
- **The web app fills in the forms of a 2025 federal return.** Where its rules cover the facts, it shows every page as it
  will be printed, beside an explanation of each amount with its source, in Chinese and English. The person confirms the
  amounts one by one; when something behind one changes, exactly the places that rest on it ask again. It exports a PDF to
  sign and mail, or a draft with "DRAFT - NOT CHECKED - DO NOT FILE" on every page, and lists the steps: sign, put
  together, pay, mail. An amended return works the same way: Form 1040-X with the corrected return behind it. The SSN,
  address and bank account are typed for that file and stored nowhere. Whoever has to send Form 8843 is told so also where
  the app gives no figures. In core: `packet` (which forms, and every cell with
  its source), `packet_pdf` (the checked file), `return_review` (what was confirmed), `paper_questions`, `filing_steps`.
- **The printed forms carry what the calculator now works out for families, nonresidents and investors.** Each new place has its
  explanation and its official source beside it:
  - Form 8995 for box 5 of Form 1099-DIV (2025), and Schedule 1-A behind Form 1040-NR for tips and overtime.
  - Form 8949, column (f), with code B for shares from an employer, or BW together with a wash sale.
  - The boxes on line 12d for a spouse who is 65 or older or blind also on the return of a married head of household.
  - Only people who are dependents have a row on page 1. The child who opens a filing status without being one is named beside it.
  - Form 2120 is on the list of papers to fill in by hand, with the people it is for and its place in the packet. Form 3520 is on the
    list of what does not go into the envelope, because it has an address of its own.
  - The questions for Form 1040-NR and Form 8843 name the whole test: who counts as a commuter, which days are left out, and what
    "subject to tax" abroad means.
- **The web app estimates a 2026 federal return.** The same way as for 2025, from the questions to the forms, with a pay stub
  in place of a W-2 that has not come yet. It says what the estimate counts on, which forms rest on an IRS draft, and which
  credits are not paid out. Every line has the name printed at that place on the 2026 form. The PDF is stamped as not for
  filing and asks for no SSN, address or bank account. In place of "sign and mail" there is a list of what comes next: the
  papers and the final forms to wait for, with their days, and, when $1,000 or more will be owed, how to pay estimated tax
  until January 15, 2027, which can lower a penalty (`pay_estimated_tax` in `filing_steps`).
- **The web app checks a 2025 federal return that was already filed.** The person types in its main lines, or the app
  reads the PDF a tax program saved, in memory and without keeping it. It compares them with the documents, works out the
  tax again where its rules cover the facts and otherwise says why there is no figure, gives reasons and IRS sources, and
  drafts what Form 1040-X would say. Federal tax only.
- **Refund and IRA deadlines for two groups are right.** `file_and_pay` and `filing_summary` name June 15 as the start
  of the refund window for a Form 1040-NR without wages subject to withholding, and no longer call it closed two months
  early. For 2019 and 2020 they say that a return filed by April 15 counts from April 15, and that only the reach to
  the tax withheld follows the postponed due date (Notice 2023-21). `calc` `ira_recharacterization` takes
  `nonresident_without_wages`: due June 15, six months to December 15 (Pub. 519 (2025) p. 50).
  The checklist of a Form 1040-X also says that a disaster postponement lengthens the lookback period for claims filed
  after December 26, 2025.
- **The explanation from `amend_1040nr` says what is owed or refunded now** where the corrected return's own last lines
  show another amount, because the first refund goes back or tax was already paid.
- **Every paper form is read as its own year prints it.** On 2026-12-23 the boxes that `extract_document` and the web
  app know were compared, one by one, with the official forms of 2019 to 2026. What was wrong, and for whom:
  - *Boxes that changed numbers.* An amount could land in the wrong box without a word on a Form 1099-DIV for 2019 to
    2021 (exempt-interest dividends are box 11 there, box 12 later) and on a Form 1099-R for 2019 (its state and local
    boxes are 12 to 17, later 14 to 19). The web app asked for box 6 of a Form 1099-K for 2024 where the paper has box 8.
    Forms 1099-G, 1099-NEC, 1099-R, 1099-K and 1042-S for 2026 have new numbers too. Pass `tax_year` to
    `extract_document`: a number is then read as that year's paper prints it, and one that stands on another box comes back
    in `unexpected` with a finding. The web app shows the numbers of the year and hides boxes its paper does not have.
  - *Money put into an HSA.* `hsa_deduction`, the note for Form 5498-SA and the Claude skill took Form 8889 line 2 from
    box 2 of Form 5498-SA. That box counts what was paid in during the year, for whichever year. Whoever paid between
    January and the April deadline for the year before was led to deduct that money again, and to leave out what was
    paid the next spring for this year. The op's arithmetic was right.
  - *Tips, overtime and paid family leave in 2026.* Forms 1099-NEC (1b to 1d), 1099-MISC (13a, 13b, 14) and 1099-G (10)
    have new boxes that were missing, so a deduction for tips or overtime could be overlooked. The tips and the overtime
    are already part of the main amount and are never added to it.
  - *Partners, S corporation shareholders and beneficiaries.* The labels of the coded boxes of a Schedule K-1 sent the
    reader to an attached statement, although the amount stands beside the code. Box 14 of the partner's form now asks
    for code A only; the foreign tax boxes of 2019 and 2020 have a place.
  - *Employee stock.* The web app refused a price per share with more than two decimals on Forms 3921 and 3922, and put
    a dollar sign before a number of shares. A part of a share, as in 12.3456 shares, was refused on Form 3921.
  - *Sales through a broker.* On Form 1099-B, code X (the broker does not know how long the property was held) was called
    unreadable; the dates now decide. The note says that boxes 8 to 11 (futures, foreign currency and index options)
    belong on Form 6781, which TaxFill does not compute, and the web app asks about them. A broker may leave the day of
    purchase, the cost and the kind of gain blank. The web app then said to enter 0, which would tax the whole price as
    gain; it now says where the answer is.
  - *Nonresidents with a Form 1042-S.* Form 1040-NR line 25g takes box 10, the total credit. The checkup and the return
    calculator took box 7a, which is another amount when another payer also withheld tax (box 8) or some was paid back
    (box 9). Box 10 is now in the list, and it is asked for when it is empty.
  - *Health insurance.* A Form 1095-A marked VOID or CORRECTED is pointed out, and its line 1 takes a state's full name.
    The Form 1095-C for 2019, whose line 17 is a person and not a ZIP code, is described.
  - *Pay stubs.* A 403(b) has lines of its own, and `paystub_to_w2` gives it codes E and BB. The HSA line is only for
    money that goes in through the cafeteria plan; any other HSA deduction stays in the wages.
  - *Tax numbers with only the last four digits* (XXX-XX-1234), as the law allows on a payee's copy, are a right reading
    and no longer called a misread; the finding says where to find the whole number.
  - *Also:* Form SSA-1042S is not Form SSA-1099 (its box 6 is a tax rate). A Roth SEP or Roth SIMPLE IRA is a Roth IRA on
    a custodian's statement. Tax-exempt interest is also in box 11 of a Form 1099-OID (Form 1040 line 2a). For 2019 and
    2020 `foreign_tax_credit_election` names the Schedules K-1 of Forms 1065 and 1120-S, which came before Schedule K-3.
    The web app says "Your paper has more boxes" on every form where boxes with amounts are left out, not only on Form
    1099-INT.

- **`file_and_pay` gives an address only to a form it knows.** Until 2026-12-23 every federal form name it did not know,
  Form 4868 and Form 1040-ES among them, got the Form 1040 address, a signature line and "attach your W-2". Form 4868 and
  the vouchers of Forms 1040-ES and 1040-ES (NR) now have their own checklists for 2023 to 2026: the address table of the
  year's own form, with and without a payment, its due dates (the last 2026 voucher: January 15, 2027), how to write the
  check, and that neither form is signed. Any other name, and a year that was not read, gets no address and a sentence
  that says why. A state form that is not one of the state's returns (Virginia's 760IP, New Jersey's NJ-630) no longer
  gets the return's address; New Jersey's NJ-1040NR, D.C.'s D-40B and Kentucky's 740-NP-R get their own; a nonresident
  return whose instructions were not read gets a warning instead. `filing_summary` follows.
- **A rehearsal fill of a final 2026 form no longer calls the form a draft.** Its stamp reads "REHEARSAL — PLANNING ONLY —
  NOT FOR FILING", and the warning says that the form is final and the year is open for planning only.
- **The return calculator in core works tax year 2026, as an estimate.** `compute_return` works a whole Form 1040 or 1040-NR
  from the saved answers and typed documents, line by line with the source of every figure: residents, nonresidents, and years
  with a change of status. No tool answer changes.
  - New in 2026: gifts of money without itemizing, the 0.5% floor on itemized gifts, mortgage insurance, the cut in the 37%
    bracket, tips and overtime as Form W-2 box 12 shows them, a Social Security number valid for work for the education credits,
    and Schedule 3-A, which holds back refunded credits from somebody who does not qualify.
  - Before the W-2 comes, the latest pay stub of each job stands in for it, with the pay days still to come in the year.
  - Every figure that rests on a draft form or draft instructions is named in a note.
  - Checked against returns of 2026 worked by hand from the official texts by people who had not seen the calculator: 34 whole
    returns and 21 about the refunded credits agree on every line, but for one text cell of Schedule OI. Nine more refuse, because
    they need something that is not covered in 2025 either (self-employment, Marketplace insurance, Forms 1099-NEC and 1099-R,
    adoption, a spouse treated as a resident by choice).
  - The last row of the EIC Table gives the credit in the table's own note, and none from the end on. The cents of a couple's
    excess Social Security tax are added before rounding. The box about the main home in the U.S. needs a yes from both
    spouses. A negative income no longer stops an itemized deduction without medical costs or gifts. These four hold for
    2025 too, see the next entries.
- **The paper forms of a 2026 return, filled as an estimate.** Where the calculator works a 2026 return, core now fills its
  federal forms too: which sheets go together, every word and box with its source, and the questions that only the paper
  asks, typed on the official blanks and read back. A Schedule EIC, which has no pack, is named as missing. Every page is
  stamped as planning only, and a form that the IRS has only as a draft says so. Nothing is to be signed, paid or mailed. The
  steps say what to wait for: the papers of the year, each with the last day to send it, and the final forms. Compared cell
  by cell with eight returns filled in by hand from the official forms by somebody who had not seen the program. No tool
  answer changes. For 2025 too, Schedule OI now has the months claimed in earlier years in each row of item L, also where
  wages and a scholarship are exempt under the same treaty article.
- **Corrected for 2019 to 2026: the end of the earned income credit, in `calc` `eitc`, `estimate_refund` and
  `compare_scenarios`.** The row of the IRS's EIC Table in which the income limit lies mostly has a note in place of a
  figure. Somebody whose earned income or adjusted gross income was in that row got a figure up to $3 too low, or up to $5
  too high from the limit on, where there is no credit. In 2025, a parent with one child and wages of $50,410 got $1, and
  the note says $3. All 62 notes in the tables of the eight years are tested at both ends.
- **Corrected for 2025, in the return calculator and the checkup of a filed return.** Wrong until now were:
  - the same last row of the EIC Table. Where its note gives $0 (a single person's wages of $19,100 to $19,103 without a child, a
    couple's of $57,550 to $57,553 with one child), the box on line 27c is now checked too. So it is on the return of a year with
    a change of status, for an income below the credit's limit: nobody who was a nonresident for a part of the year can take it;
  - the excess Social Security tax of a couple who both had too much withheld, by $1, when the cents of the two add up
    differently than the rounded amounts;
  - the box about the main home on a joint return, checked although only one of the spouses had said yes. When somebody has not
    answered, a note now says so and the box stays empty, also for a single person with wages only. On the return of a year with
    a change of status the box was never checked, and "I don't know" about it stopped the whole return;
  - a return with an income below zero and itemized deductions without medical costs or gifts, refused although it can be worked.
- **Losses of both terms can be carried over.** Until 2026-12-25 the web app stopped asking about losses from earlier years once
  one amount above zero was entered. Somebody with a short-term and a long-term loss could then enter only that one, and the
  tax came out too high: by $1,200 for $91,000 of pay, a long-term gain of $20,000, a short-term loss of $1,000 that was
  entered and a long-term loss of $8,000 that was not. Whoever has both should open the return again: the second amount is
  asked for now (Schedule D lines 6 and 14).
- **Form 8863 line 23 is printed only with an answer.** For a student below half-time the web app put "No" at "claimed for any 4
  prior tax years" without having asked. No figure changes.
- **Only income taxes and state funds are deducted as state income tax.** Until 2026-12-24 the web app's check of a filed 2025
  return deducted every label it knew in box 14 of a Form W-2, whatever the state, and all of box 19. It now goes by
  Publication 17, the Instructions for Schedule A, Rev. Rul. 2025-4 and what each state says. What was wrong, and for whom,
  if they itemize or file Form 1040-NR:
  - *A voluntary or private plan* cannot be deducted: VPDI in California (up to 1.2% of the pay in 2025; it can stand in box
    14 or 19), and the insurance that an employer in Hawaii buys (TDI). With $90,000 of pay and $1,080 of VPDI, the refund
    came out $242 too high.
  - *A flat local tax for having a job there* is not an income tax: LST in Pennsylvania ($52 a year), and in box 19 a head
    tax in Colorado or a city's weekly fee in West Virginia ($69 a year in Denver, $156 in Morgantown).
  - *New York's insurance for disability and family leave* (NYSDI, NYPFL; $385.73 at most in 2025, about $85 of tax at 22%)
    was always deducted. It is state income tax when the insurer is the state's own, NYSIF. Contributions to a private plan for
    disability "are not 'taxes'" (Rev. Rul. 81-192, on New York's law), and for family leave the IRS has not said what they are.
    Form W-2 does not name the insurer, so the amount is left out, and the page says how to add it with NYSIF.
  - *No figures at all* came with labels it did not know. These work now, and count: UI and FLI beside a private plan's
    "P.P. #" in New Jersey, FAMLI in Colorado, the leave programs of Oregon, Delaware and Maine, Oregon's transit tax (STT),
    and UC, PA SUI and AK SUI for the unemployment funds of Pennsylvania and Alaska. NYS PFL and DBL are read as New York's.
  - *WA Cares:* no IRS publication says whether it counts, so it is left out and the page says so.

  Where the same letters stand for something else in another state, box 15 decides, and it is asked for when it is empty. So
  is box 20 beside an amount in box 19 in California, which can be SDI or VPDI.
  What to do: if your Form W-2 has one of these, open the check again. It works everything out anew, and names such an
  amount if the return you sent deducted it. In `estimate_refund`, leave such a plan or flat tax out of
  `other_state_local_taxes`, and New York's insurance unless the insurer is NYSIF; its description says so now.
  `intake_checklist` tells nonresidents too that a contribution to a state's disability or leave fund counts on Schedule A
  (Form 1040-NR).
- **The dates of a filed return go by the person, and what is not known is said.** Until 2026-12-24 the web app's check of a
  filed 2025 return took the last day from the form that was sent, and called a return late, or a claim too late, while
  something was open that could give more time. It now shows the earliest day, names below it what would make it a later one
  and until when, and says "late", "too late" or "can no longer come back" only when nothing open can change that (IRC 6072,
  6511, 6513 and 7508A; 26 CFR 1.6072-1, 1.6081-4 and 1.6081-5). No answer of a tool changes. What was wrong, and for whom:
  - *Tax residents without wages who sent Form 1040-NR* were given June 15, 2026 for the return, and with a return sent early
    June 15, 2029 for a claim. June is only for nonresidents. Their days are April 15, 2026 and April 17, 2029, and tax withheld
    is out of reach two months earlier after a late return.
  - *Nonresidents without wages with tax withheld on a Form 1099* (line 25b) were told that a claim until June 15, 2029 reaches
    it. That tax counts as paid on April 15, so April 15, 2029 is the day to act by; it has a line of its own now.
  - *Nonresidents without wages who sent Form 1040* read from April 18, 2029 on that it was too late. No official text says
    which day holds for a return on the wrong form, so the page names April 17 and June 15 and calls it over after the second.
  - *People who live abroad.* Citizens and tax residents who lived and worked abroad had until June 15, 2026. The page never asked,
    and called a return sent after April 15 late. On a joint return it is enough that one of the two qualifies, whoever is entered
    first. Whether somebody on a visa who had left for good by then still had the two months, no official text says: both days are
    shown. The IRS can give people abroad more time still, until December 15, 2026 after a letter or until the day on an approved
    Form 2350. A return sent after the other days is therefore not called late for certain, and the page names both.
  - *A question without an answer*, such as the one about an extension (Form 4868), counted as "no", and an open residency as
    "resident".
  - *Places where the IRS gave more time after a disaster*, such as parts of Michigan (until November 2, 2026) and of Washington
    (until May 1, 2026): a return sent by that day was called late, and the last day to claim tax withheld came up to six and a
    half months too early. TaxFill does not know the places. The page asks for the day in the notice and links to the list.
  - *April 15, 2029 is a Sunday.* On April 16 and 17 tax withheld was called lost after a late return, although the IRS takes a
    late return until the next working day. It has not said so for an amended return. The page now says what is certain and what is not.

  What to do: open the check again, and if you sent the return after April 15, 2026, answer the new questions under "What happened
  afterwards". If you meant to claim money back by a day in June 2029 and one of the first two points is yours, go by April 15, 2029.
  Every last day now says that it includes itself.
- **Corrected in the return calculator: the box on line 27c of Form 1040 (no earned income credit).** The program asked the
  questions of the instructions in another order and left the box out in cases that name it, for 2025 and in the draft for 2026.
  No amount changes. With an income below the credit's limit the box is now checked too for
  - a filer, or a spouse on a joint return, without a Social Security number valid for work who is under 25 or over 64, files
    separately, or has more than $11,950 of investment income. The number is asked for in these cases now;
  - a person who passes every other step but had no earned income, such as somebody with bank interest alone;
  - a married person who files without the spouse, gets no credit anyway, and whose spouse was a nonresident for a part of the
    year, where the answers say so.

  *Separated parents whose spouse was a nonresident* keep the credit, which the law gives by the filer's own residency. A note
  now says that the steps in the instructions name the spouse too, and what follows from them.
  What to do: look at line 27c again if you filled in a Form 1040 from this program and one of these is you.
- **Family: the web app now asks for the whole official test of a filing status, a dependent and a credit.** Until 2026-12-25 some
  questions named only a part of it, so an honest answer could lead to a wrong tax on a 2025 return or in the 2026 estimate:
  - *Head of household* came from a yes to "a home for a child or relative". It now follows from the people on the list: who
    lived with you, who paid for the home, and who can be claimed. With a mother abroad, a brother in his own flat or a partner,
    the status is Single: with $98,000 of wages in 2025 a tax of $13,015, about $1,900 more than was shown.
  - *A widowed person* got the rates of a couple with a dependent who is not their child. Only a child or stepchild opens that status.
  - *A dependent* who only lives in Canada or Mexico brought the credit of $500. It is for citizens, nationals and tax residents.
    Own income, support, a joint return, and the placement of a foster child are now asked where they can matter.
  - *A child's Social Security number* that came after the due date, or that is not valid for work, brought the child tax credit
    and the earned income credit (EIC).
  - *Who can list a child* goes by rules, not by who listed the child first. A mother whose former husband lists their son without
    her signed Form 8332 keeps the claim ($3,250 on $52,000 of wages), and so does a grandmother whose daughter does not list the
    grandchild and has less income.
  - *A parent whom several people support* under a signed agreement (Form 2120) is a dependent and brings $500, but never Head of
    household ($1,050 on $64,000 of wages). This is a question of its own now.
  - *A birth, an adoption or a death in the year*: the time at home counts from then or until then, and the questions say so. A
    widow who had a baby in January 2025 could lose the rates of a couple ($1,079 on $64,000 of wages).
  - *A foster child, or a child to be adopted, who was placed with you in the year:* the time counts from that day too. The words
    named only an adoption, so the honest answer for a foster child placed in September was no: with $45,000 of wages $275 to pay
    instead of $3,839 back in 2025. If this is you, answer the question about living with you again.
  - *A typing mistake in the list of dependents:* putting one letter of a name right deleted the answers about everybody on
    the list. They now stay with the person, and go only with somebody who leaves the list or is replaced.
  - *A dependent's citizenship or tax residency* was named on the results page by the words for the person's own visa status.
    It now goes by its own name with its own reason, the link leads to the list, and an answer from before the question was
    split says that it has to be chosen again.
  - *Questions that a changed answer brings* stood at the end of the page without a word. The changed card now says so and leads
    there. The help and the problem of a question with choices are read out by a screen reader.
  - *Another filing status than on the return* came with no reason. The results now name the answers it rests on, each with the
    way to it, because one wrong answer about a child is enough for a wrong suggestion.
  - *Married to a nonresident, and head of household:* the deductions for tips, overtime and seniors, and the credits for care,
    education and low income, were given although the law still sees a married person. After six months apart with an own child at
    home the deductions and the credits for care and low income stay (IRC 21(e)(4), 32(d)(2) and 7703(b)). On $32,000 of wages with
    one child the earned income credit is $2,942 for 2025, and beside a spouse in the same home there is none.
  - *An earlier choice to treat a nonresident spouse as a resident* goes on until it is ended, also on separate returns. The spouse
    is a resident then, so Head of household needs six months apart and an own child at home. It was offered without that: with
    $80,000 of wages and one child $3,775 back in 2025 instead of $1,145 as Married filing separately. For parents who did live
    apart and had school costs, the question about the spouse's residency came back after every answer. Now there is a figure.
  - *A spouse who died before turning 65* counted as 65, by the year of birth alone. The day is now asked for when it decides.
  - *A spouse who died after the end of the year* made somebody single who was married for the whole year. The citizenship of that
    spouse counts too, for the two more months that people abroad have to file.

  What to do: open the check again. It works everything out anew and asks what is missing. Somebody without a family is asked
  nothing more, with one exception: a student or another person who counts as somebody's child for the EIC is asked whether that
  person has to file a return, because the credit hangs on it, and can then be asked whether the IRS ever turned it down. A profile that an AI agent wrote keeps its answers: there `hoh_qualifying_person` was always the whole test.
- **More questions of the web app that named a part of the rule.** The same check of a 2025 return and estimate for 2026:
  - *School costs.* Tuition that parents or others paid counts as paid by the student, but the question asked only what "you"
    paid: a student with $30,000 of wages and $25,000 of tuition paid from abroad lost $1,475. A term that begins by March of
    the next year counts for the American opportunity credit. Books bought in a shop do not count for the lifetime learning
    credit. No credit comes from a school outside the US student aid program or, for 2025, for a student without a tax number.
  - *Living with a parent who files nothing* no longer costs the earned income credit (EIC). A mother of 22 with $15,000 of
    wages and a small child, living with her own mother, lost $4,328 in 2025.
  - *A spouse's green card that came after New Year* opens the refunded credits of a joint 2026 return that is filed after it.
    The page held them back, $9,691 for a couple with $36,000 of wages and two children.
  - *Dependents of a nonresident* went by the passport. The rule goes by the country where the home is: a Mexican citizen who
    lived in Spain gets no child tax credit ($2,200), a Chinese citizen with a home in Canada does.
  - *Child care by family* brought the care credit. What is paid to the spouse, the child's other parent, an own child under
    19 or a dependent does not count, and a partner's child who is no qualifying child does not either.
  - *On a joint return* the questions about accounts abroad, other income and costs, and tax already paid said only "you". They
    name the spouse now. A couple whose wife had an account abroad or sent in $1,500 of estimated tax could leave it out.
  - *Shares from an employer* (RSUs, ESPP, options) were taxed twice when Form 1099-B prints a cost of 0: $6,000 for a student on
    OPT who sold $20,000 of vested shares. The pay on Form W-2 is asked for now and counts as cost. For residents, who were
    turned away, the return is worked out with code B on Form 8949.
  - *A home, land or other property that was sold*, also abroad, has an option of its own among the other items and stops with
    its own reason. Until now nothing named it, and a gain could stay out of the return without a word.
  - *State income tax paid beside the W-2*, such as with last year's state return, counts for a nonresident too, and the words
    name it: it is easily missed ($132 on $600). A state tax refund is not taken off.
  - *Two states on one W-2*: the page says to add up the two amounts. It said to keep the second for later, and its tax was
    lost ($440 on $2,000 of tax). If you typed in such a W-2, add the second state to boxes 16 and 17.
  - *Overtime for 2025*: the question names the hours above 40 in a week. Extra pay under state law or company rules does not
    count, and of double time only half of the extra part does. If you gave more than that, change your answer.
  - *Student loan interest*: a Form 1098-E of a loan that somebody else has to pay back brings no deduction. Now it is asked;
    it was $550 too little tax on $2,500 of interest.
  - *The signed statement of a couple with a nonresident spouse* goes only with the first joint return. The check of a sent
    return asked whether this return had it, and an honest no made it work out a separate return, $7,724 more in one example.
  - *No stop where nothing changes*: a state tax refund for a year without itemized deductions, money put into a Roth IRA, and for
    a nonresident income from abroad and the interest on a car loan of 2025. Each has a note.
  - *New among the other items*: large gifts from people abroad, which need Form 3520, and a registered domestic partner in
    California, Nevada or Washington, where half of the pay of both can count.
  - *Overtime and tips of a nonresident* are worked out on Schedule 1-A. They stopped the return.
  - *Forms 3922 and 5498* (shares bought through a plan at work, a Roth IRA) and foreign tax on a nonresident's dividends no longer
    stop the return: they change nothing on it.
  - *The standard deduction under the India treaty during OPT*: whether that work is a student's is not settled. The question and a
    note say so now.
  - *Words that left out a part of the test*: Hong Kong is not covered by the treaty with China; a loan for a new car counts only when
    the car secures it; a full-time student is not one of an online-only school; a scholar paid only from abroad can have more years
    without counting days; boxes 2b to 2d of Form 1099-DIV need an adjustment.
  - *Box 5 of Form 1099-DIV*, common with index funds, is worked out on Form 8995 for 2025. It stopped the return.
  - *Smaller words*: gifts to one person do not count; a payment marked for an extension is a request for more time; a CP2000 only
    proposes a change; a scholarship is not a student's own money when parents ask whether they can claim them.
  - *Questions that no figure used* are gone: the months of an HSA plan, the basis of an IRA, and boxes 5 and 7 in words.

  What to do: open the check again and answer what is new. If you gave overtime, a Form 1098-E, a Form 1099-B with shares from an
  employer or a W-2 with two states, look at those answers once more. An answer "none of these" about other items stays as it
  was, so look at that list again if you sold a home, got a large gift from abroad or have a registered domestic partner.
- **`verify_filing` no longer fails a head of household whose loss on Schedule D, line 21, is $1,500.** That is the right amount for
  somebody who is still married (IRC 1211(b)(1)). The forms do not say who is, so the check is left open and says what to confirm.
  Any other amount below the limit still fails.
- **A married person who files as head of household: what the law still counts as married.** A spouse who was a nonresident opens
  the filing status and nothing more (Pub. 501 (2025), p. 8). For tips, overtime, seniors, care and education the return calculator
  already knew this. These parts are new. Where the words on a form say something else, a note names that reading and its amount:
  - *Student loan interest* (Schedule 1, line 21) needs a joint return (IRC 221(e)(2); 26 CFR 1.221-1(b)(3)). With $60,000 of wages, a
    child and $2,000 of interest the refund was $240 too high ($4,415, now $4,175). Nothing changes after six months apart with an
    own child at home.
  - *A loss from sales* lowers other income by $1,500 at most (Schedule D, line 21), also after living apart (IRC 1211(b)(1); Pub. 550
    (2025), p. 101). With $60,000 of wages and a loss of $5,000 the refund was $180 too high ($4,535, now $4,355), as the
    estimate had it. The other $3,500 go on to the next year.
  - *State and local taxes* on Schedule A count up to half the limit, $20,000 for 2025 and $20,200 for 2026, also after living apart
    (IRC 164(b)(6)). With $150,000 of wages and $28,000 of property tax the refund was $1,050 too high ($6,587, now $5,537). From
    2026 on mortgage insurance is cut from an income of $50,000 (IRC 163(h)(3)(E)). The question about a mortgage names the limit
    of $375,000 for these people too, and says like the message after a no that Publication 936 names it for separate returns alone.
  - *The standard deduction* is zero when the spouse itemizes on an own return, for example with Form 1040-NR (IRC 63(c)(6)(A) and (g)).
    The page asks about it now. With $60,000 of wages and one child $1,337 come back for 2025 instead of $4,175. Nothing changes
    after six months apart with an own child at home.
  - *Age 65 and blindness* add $1,600 each for 2025 and $1,650 for 2026, the amount of married people, not $2,000 and $2,050 (IRC
    63(f)(3) and (g)). The chart of the instructions has the higher amount for every head of household, so a note names it. It was
    $48 too much back on $70,000 of wages.
  - *A spouse who is 65 or older or blind*, had no income from the United States and is nobody's dependent adds $1,600 each for 2025 and
    $1,650 for 2026 (IRC 63(f)(1)(B) and (2)(B) with 151(b) and 872(a); Pub. 501 (2025), pp. 8 and 23). The page asks about it, as it
    did for a separate return. With $60,000 of wages, one child and a spouse of 70 the refund for 2025 is $4,367, not $4,175. The
    instructions for Form 1040 (2025), p. 33, say not to check these boxes as head of household, so a note has the amount without them.
  - *Additional Medicare Tax* (Form 8959) starts at $125,000 of pay beside a nonresident spouse in the home, not at $200,000 (IRC
    3101(b)(2)(B)). With $150,000 of wages $225 were missing. Boxes 5 and 6 of Form W-2 are asked for from there on.
  - *Net investment income tax* (Form 8960) starts at an income of $125,000 for the same people (26 CFR 1.1411-2(a)(2)(iii)(A); the
    form's instructions, line 14). With $130,000 of wages and $20,000 of interest $760 were missing, and $45 on Form 8959. After
    six months apart with an own child it stays at $200,000, and a note names the other limit. Form 8960 goes along above
    $125,000 also when no tax comes of it, and a note then explains why line 14 is not the $200,000 of the instructions.
  - *The alternative minimum tax* (Form 6251) has half of a couple's exemption for them, $68,500 for 2025 and $70,100 for 2026, and not
    the $88,100 and $90,100 that the form lists for every head of household (IRC 55(b)(1)(C) and 55(d)(1)). TaxFill does not work
    out this tax. It gave a figure without a word. Now it stops and names both exemptions: with one child and the standard deduction from
    about $163,000 of wages for 2025 and $161,000 for 2026. On $190,000 of wages the tax is $591 more for 2025 and $583 for 2026.
  - *Six months apart with a grown child:* any own child at home who is a dependent makes somebody unmarried, not only one under 19 or a
    student (IRC 7703(b)(1); Instructions for Form 1040 (2025), p. 15). With $60,000 of wages and a child of 30 without income, Head of
    household was not offered beside a citizen spouse: $2,475 back for 2025 instead of $1,425 on a separate return. Beside a
    nonresident spouse who itemizes the standard deduction was 0, and $363 were owed.
  - *A separate return after six months apart, with a child whom several people support:* the law counts this person as unmarried (IRC 7703(b)
    and 152(d)(3)), but Head of household is closed to them and the form has no box. The figures follow the form: no standard deduction
    when the spouse itemizes, and no student loan interest. A note now says what the law gives.
  - *Who paid for the own home* is asked before six months apart count (IRC 7703(b)(2)), also where Head of household comes from a parent in
    the parent's own home. This is about a child at home whom several people support by a written agreement. With $60,000 of wages and a
    spouse who itemizes the page took a yes for granted: $2,975 back for 2025, and $137 after a no.
  - *Child care after six months apart* counts for any person whose care brings the credit, for example a grandchild, also beside a
    nonresident spouse (IRC 21(e)(4)). It wanted an own child: $600 more back with $60,000 of wages and $3,000 of care for 2025.
    More than half of the cost of that home has to be paid (IRC 21(e)(4)(A)(ii)). Who is head of household through a parent got the
    credit also after a no: $5,275 back with a child of 9, and now $4,675.
  What to do: open the check again. If your case is here, look at the line that is named, also on a return you have sent.
- **The checkup of a return that was sent gives the right reason for a deduction.** It said that itemized deductions "come to more"
  also where they are less, for example $6,000 against a standard deduction of $23,625 that is not open because the spouse itemizes
  (IRC 63(c)(6)(A)). It now names the answer or the filing status behind the difference. The figures were right.
  On a separate return with a box ticked for a spouse of 65 or older it also names the answer about the spouse's income ($17,350 on the
  return, $16,000 of own costs), and not only the filer's own birth date and blindness (Pub. 501 (2025), p. 23).
  Where a return itemizes more state and local tax than counts, and the standard deduction is larger with the limit, the limit is named:
  $28,000 of property tax and $90,000 of wages of a married head of household, for example. Before, a smaller deduction seemed to
  take the place of a larger one without a cause. The sentence about half of the limit names married heads of household too.
- **Child care for a child who is no citizen, national or tax resident no longer stops the return.** Such costs bring no credit, and
  since the check of the family questions they are not counted ($4,775 back on $60,000 of wages with $3,000 of care for another
  child, $5,375 before). Who paid for nobody else was told that the person is not on the list. Now the return is worked out with a
  note: $4,175 back, or $3,575 with $5,000 of the employer's care benefits in box 10, all of them taxed.
  What to do: open the check again if it stopped there.
- **A foster child or a grandchild makes nobody a qualifying surviving spouse.** The law wants a son, daughter or stepchild (IRC
  2(a)(1)(B)(i); Pub. 501 (2025), p. 11). The web app asks for that already. In a profile that an AI agent wrote, a yes to
  `maintained_home_for_dependent_child` was enough. The return calculator now looks at the list of dependents too. With $60,000 of
  wages and a foster child: head of household, $4,175 back instead of $5,254.
  What to do: check the filing status of a 2024 or 2025 return if this is you.

### Not in this release

- **The web app covers federal returns for 2025, and for 2026 as an estimate, as far as its calculator does.** For another
  situation it says why and gives no figure. Every page of a 2026 return is stamped as not for filing. No state return, no
  e-file.
- **No company returns.** Forms 1065, 1120, 1120-S and 5472 are not supported.
- **No dual-status return beyond the TY2025 wage-only case.** `calc` `dual_status_return` prepares one kind: TY2025,
  U.S.-source W-2 wages only, single or married filing separately, itemized deductions, no credits or dependents. Any
  other dual-status year (other income, a treaty claim, a joint return, another tax year, an amendment of a
  dual-status return) is refused (`supported: false`) with the failed bound named: the estimate labels its figures
  "NOT SUPPORTED: full-year approximation (<the bound>)" and the `file_and_pay` checklist leads with an UNSUPPORTED
  banner, as the hand-off to a preparer or to Pub 519 ch. 6. A First-Year Choice is never made for the person. Pub
  519 (2025) p. 48: "Dual-status taxpayers cannot e-file their U.S. income tax return for tax year 2025."
- **No e-file.** Returns are printed, signed and mailed. The FBAR worksheet's values are keyed into FinCEN's own
  system by the person.
- **No filing-grade form without a pack** (`list_forms` shows which forms have one, except the print-only state forms
  that `hand_fill_worksheet` serves). Any other form gets at most the unmapped draft above.
- **State amended returns are pointers.** No state amended form has a pack, and only Georgia's knowledge carries
  its amended-return rules; for every other state the checklist names the revenue department's site.
- **No TY2026 returns.** The 2026 packs (Form 1040-ES excepted), those on a final form too, stay unfilable for filing until
  the IRS has published all 2026 forms and instructions and a later release opens the year.
- **No proven one-click install yet.** `taxfill.mcpb` uses the MCPB format's experimental uv runtime (manifest
  0.4). On a Claude Desktop build without that runtime, install uv first
  (https://docs.astral.sh/uv/getting-started/installation/); a build that only knows an older manifest version
  may refuse the bundle, and then `uvx taxfill-mcp` (with uv installed) is the way to connect.
- **MCP Python SDK 1.x only.** `taxfill-mcp` depends on `mcp>=1.2,<2`; the server is not yet ported to the 2.x API.

[Unreleased]: https://github.com/Ryanczj0306/taxfill-mcp/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Ryanczj0306/taxfill-mcp/releases/tag/v0.1.0
