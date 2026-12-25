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
income-tax return for the person's review: it fills the official PDFs from confirmed inputs, verifies every figure,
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
- **TY2025 is the newest filing-grade tax year.** The TY2026 packs are provisional: most are mapped from the IRS
  early-release drafts, and `fill_form` refuses them: 2026 is not yet a filing year. Projections for 2026
  come from `estimate_refund` and `compare_scenarios`; a rehearsal fill of a 2026 draft form is available only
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
- **TY2026 finals and re-drafts, read 2026-12-21 (JT6).** The 2026 year stays provisional.
  - The final Form 1040-V (2026) moves Arizona, Colorado, Oregon, Pennsylvania and Washington's with-payment address
    to P.O. Box 1214, Charlotte (the draft grouped them with Louisville). `file_and_pay` follows it, and a TY2026
    dual-status return with a payment takes the 1040-V's dual-status row, P.O. Box 1303, Charlotte.
  - The finals of Pub 915 (2026), the Instructions for Form 2441 (2026), Form 2441 and Form 8863 now back the
    taxable Social Security, dependent-care and education-credit blocks; no figure changed.
  - The IRS re-created two drafts at the same URLs. Schedule A ("Created 12/9/26"): line 13 is "Reserved" on a
    read-only box and line 15 takes the worksheet's line 7, so the pack no longer fills 13 or checks `15 == 13 + 14`.
    Form 4868 ("Created 12/1/26"): wording only. Both packs are re-pinned and stay drafts.
  - Not final yet: Forms 1040-X, 2210, 4868, 8949 and 8995, Schedules 3-A, A and A (Form 1040-NR), the 2026
    Instructions for Form 1040 and 1040-NR (posted as drafts; no address or filing threshold is taken from a draft)
    and Pub 501.
- **Corrected for TY2026: who is paid the refunded part of the EIC, the ACTC and the AOTC.** The rule behind the draft
  Schedule 3-A is final (T.D. 10064, Treas. Reg. 1.32-4, 91 FR 85190, December 23, 2026) and covers calendar year
  2026. That part, the credits over the tax, is paid only with a U.S. citizen, a U.S.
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
    19 to 23 in school (a larger credit), a separated spouse (the last two can be recorded now, see below). These sentences hung on a label that no year has printed
    since the packs carry the IRS's EIC Table, so nobody saw them.
- **Corrected: the qualified business income deduction in `estimate_refund`.** For 2025 the estimate now takes it as Form
  8995 does, up to the income threshold; above it, and for the years whose pack has no Form 8995 figures (2019 to 2024 and
  2026), the answer names the deduction as missing. It was left out without a word.
- **Corrected: `estimate_refund` for families, students, low incomes and small businesses.** Refund or balance due before
  and now, for 2025 unless another year is named; every figure was worked by hand from the official text first.
  - *Earned income* follows EIC Worksheet B and Schedule 8812: a business loss lowers it, half of the self-employment tax
    comes off, treaty-exempt pay does not count. Head of household, one child, wages 14,000, loss 6,000: 6,328, now 3,854
    (IRC 32(c)(2), 24(d)(1)(B)(i)).
  - *Who is a dependent.* Somebody without U.S. status brings no credit; a parent, in-law, cousin or friend brings only the
    500 credit, a cousin, friend or partner only as a member of the household. A cousin of 13, wages 30,000: 6,986, now
    2,025 (IRC 152(b)(3), (c)(2), (d)(2)). An unmarried filer who said that nobody qualifies them as head of household no
    longer gets it at the high end of the range.
  - *A filer whom somebody can claim* (`identity.claimed_as_dependent`, also the spouse's) has the smaller standard
    deduction, no EIC and no credits for dependents. Age 19, wages 6,000, interest 1,100, 180 withheld: 180, now 114
    (IRC 63(c)(5), 32(c)(1)(A)(ii)(III), 152(b)(1), 36B(c)(1)(D)).
  - *Where a child lived and studied* (`household.dependents[]`: `lived_with_you`, `full_time_student`,
    `permanently_disabled`). A child who lives with the other parent brings no EIC: wages 30,000, 1,000 withheld, 4,986,
    now 1,725, and 475 owed without Form 8332. A student under 24 does: head of household, wages 25,000, 500 withheld:
    500, now 4,560 (IRC 32(c)(3), 152(c)(3), 152(e)).
  - *Separated spouses* get the EIC from 2021 on with `household.spouses_lived_apart_all_year` and a child at home: wages
    25,000, 500 withheld, 1,772, now 5,832 (IRC 32(d)(2)(B)).
  - *Age 65 and blindness* (`identity.blind`, also the spouse's) raise the standard deduction. Born 1955, pay 60,000, 6,000
    withheld: 1,645, now 1,885 (IRC 63(f)). The senior deduction no longer vanishes when no tax ID is recorded.
  - *Tips and overtime* need the Social Security number of whoever earned them. ITIN, wages 60,000, 5,000 of overtime
    premium: 1,525, now 925 (IRC 224(e), 225(d)). Tips on a W-2 that nobody claimed are named and stand at the high end.
  - *Two Forms W-2 of one employer* bring no excess social security credit. 7,000 in box 4 of each: 3,801, now 719 (IRC
    6413(c)(1)). Medicare tax withheld is added up with its cents, so no dollar of extra withholding appears.
  - *Dependent care benefits* (W-2 box 10) above their limit are income. Joint, 5,000 from each employer, care of 12,000:
    1,902, now 1,002 (IRC 129(a)(2), Form 2441 Part III).
  - *Refunded child tax credit of three or more children* also by the payroll tax method. 4,000 of pay, 12,300 of interest:
    225, now 306 (Schedule 8812 Part II-B).
  - *The credits also pay a repayment of advance premium credit.* Head of household with a parent, 27,000 of pay, 750 to
    repay: 250, now 412 (Schedule 2 Part I).
  - *Additional Medicare Tax*: one spouse's loss no longer hides the other's profit. Profit 300,000, loss 100,000: owed
    46,726, now 46,969 (Form 8959 line 8).
  - *2026: the limit on itemized deductions* is worked for each filing status. Joint, 900,000 of pay, 60,000 itemized: tax
    238,815, now 240,013 (IRC 68; the Schedule A worksheet is a draft, Pub. 505 (2026) is final).
  - *The last band of the EIC Table* (also `calc` op `eitc`, 2019 to 2026) ends where the credit ends. One child, 50,433 of
    pay: a credit of 1, now 3; from 50,434 on none (the footnotes of the printed table).
  - A couple with the W-2s of one spouse and a plain `wages` amount of the other gets an estimate and not an error.
- **Corrected: `estimate_refund` for nonresidents, new arrivals and people who left.**
  - *Child credits on Form 1040-NR* only for U.S. nationals and residents of Canada and Mexico, within limits for South Korea
    and India. Student from China, one child, wages 60,000, 8,000 withheld: a refund of 2,080, now 120 owed (IRC 873(b)(3),
    Instructions for Form 1040-NR line 19).
  - *Dividends, interest, gains and U.S. social security* are taxed at the flat or treaty rate of Schedule NEC, on ledger
    lines of their own. Student from Brazil, wages 20,000 (2,200 withheld), dividends 1,000 (300 withheld): 215, now 35.
    Pensioner in the Philippines, benefits 12,000, 3,060 withheld: 3,060, now 0 (IRC 871(a)).
  - *Pay that a treaty exempts and Form 1042-S reports* (`treaty_exempt_on_1042s`) is not in W-2 box 1 and is no longer
    subtracted from it. Student from China, W-2 27,000, 5,000 on Form 1042-S: a refund of 321, now 279 owed.
  - *No self-employment tax* for a nonresident. Student from China, wages 15,000, contract work 4,000: 1,484 owed, now 949
    (IRC 1402(b)).
  - *Year of arrival*: fewer than 31 days in the year before and no green card settle the split year, so the range no longer
    holds a full-year resident's refund. *Year of departure*: the range holds the split year as well. Left on June 30,
    wages 60,000: 3,191, now 608 to 3,191 (IRC 7701(b)).
  - *2026: cash gifts without itemizing* also on Form 1040-NR, up to 1,000. Wages 60,000, gifts 600: 82, now 214 (IRC
    170(p); the instructions are a draft).
  - Words only: which part of a spouse's social security tax can come back, what opens a joint return to two nonresidents
    through the First-Year Choice, and exactly which days or statuses are missing when residency is not determined.
- **`estimate_refund`: open facts and the words around the figure.** A fact that is not recorded and can move the result is in
  the range, with a sentence that names the field and the amount: dates of birth, a child's number or studies, tuition
  under 24, foreign tax up to 300 (600 joint), W-2s without an employer's name. The list of likely forms follows the lines
  of the figure, and sentences that do not concern the person are gone.
- **Corrected after four more independent checks of `estimate_refund` (December 24 and 25, 2026).** "Back" is a refund and "owed"
  a balance due, before and now; "A to B" is the range the answer gives. 2025 unless another year is named.
  - *Married to a nonresident, no choice recorded.* A joint return with a nonresident exists only when both spouses choose it, so
    it is no longer the estimate. The estimate is the return without it, and the joint result is the high end. Citizen with
    a spouse who came on an F-2 visa, 60,000 of pay, 6,000 withheld: 3,054 back, now 925 back, and 3,054 only with the choice (IRC
    6013(a)(1), (g)). The same where the residency of the spouse, or your own, is open: the sentence says that a joint return
    needs no choice if both of you were residents all year, and what settles it. A spouse recorded only as no U.S. person, same
    pay: 3,054 back, now 925, in a range from 2,120 owed (if the spouse itemizes) to 3,054 back.
  - *Residency.* A stay of fewer than 31 days in the year, or too few days in three years, settles a nonresident year without any
    visa history. A J-1 student is read as a student. J-1, J-2 or Q-1 without a word on the program is settled in the first two
    calendar years, in which no day counts, for a student, a teacher or a trainee: from Spain, J-1 since August
    2024, 60,000 of pay, 6,000 withheld: 925 back, now 2,120 owed. From China the range also holds pay that the treaty leaves
    untaxed for a researcher. From the third year on it stays open (IRC 7701(b)(5)). A status that the tool cannot read, and a year without one, are named. A
    count of days that is missing is in the range where it matters: in H-1B status since 2020, 60,000 of pay, the days of 2025 not
    recorded: 2,120 owed, now 2,120 owed to 925 back. Whoever recorded a foreign citizenship and did not say whether they
    are a U.S. person sees both results. 30,000 of pay: 1,525 back, now 365 owed to 1,525 back (IRC 7701(b)).
  - *Head of household.* A widowed parent can be one from the third year after the death (60,000 of pay, a child of 13: 1,125 back,
    now 2,175), and so can a married parent who lives apart with a child (it is in the range now). Without a nonresident
    spouse in the home, the credits treat such a parent as unmarried: 60,000 of pay, 5,000 of overtime: 4,175 back, now 4,775 (IRC
    2(b), 2(c), 7703(b)).
  - *Married, living apart, Form 1040-NR.* A resident of Canada, Mexico or South Korea, a U.S. national and a student from India who
    lives apart with a child can file as single. It is in the range, and the estimate when everything is recorded.
  - *A confirmed filing status that the record speaks against* is named first, with the result of the status that fits. Single, but
    recorded as married, 50,000 of pay: 875 owed, and now also "1,147 back as married filing jointly". Qualifying surviving
    spouse with only a foster child: 5,254 back, and now also 4,175 as head of household (IRC 2(a)(1)(B)(i)).
  - *Widowed in the tax year itself.* With the year recorded, the answer no longer says that it is missing. It says that a joint
    return for that year is possible if you did not marry again, and what a separate one gives (IRC 6013(a)(2)).
  - *The earned income credit.* A child without a Social Security number opens the small credit at every age from 2021 on: a parent
    of 70, 8,000 of pay: 0, now 614 back. A child who is no U.S. citizen, national or resident can count: 30,000 of pay, 362 back,
    now 3,623. The answer says when investment income is what ends the credit (IRC 32(c), Pub. L. 117-2, sec. 9622).
  - *Who the dependents are.* If nobody recorded what a dependent is to you, the range holds both answers. If nobody recorded
    whether a dependent is a U.S. citizen, national or resident, the dependent counts. Where the dependent has a Social Security
    number, or lived with you and nobody on the return is recorded as no U.S. person, a sentence names the result without that:
    a child of 10 with a number, 60,000 of pay as head of household: 4,175 back, and 1,975 if not. Otherwise the range holds
    both. A child of 12 whose relationship is not recorded, 14,000 of pay:
    7,428 back, now 1,789 to 7,428 (IRC 152(b)(3), (c)(2)).
  - *Child care.* The cost counts only for a dependent child who lived with you: a child of 5 with the other parent, 3,000 of care:
    1,525 to 3,725 back, now 925 to 3,125. A married parent who lives apart, with a home for the child, has the credit and
    the full limit for an employer's benefits on a separate return. 50,000 of pay, 5,000 of benefits: 2,025 back, now up to 2,390
    (IRC 21(e)).
  - *Form 1040-NR.* No deduction for the interest on a car loan for 2025: 61,000 of pay, 2,000 of interest, 600 back, now 160. The
    draft instructions for 2026 no longer rule it out, so 2026 has both results. The standard deduction of a student from
    India is in the range: 15,000 of pay, 565 owed, now 565 owed to 1,000 back. So is pay that a tax treaty can leave untaxed when
    nothing is recorded about it: a student from China, 15,000 of pay: 565 owed, now 565 to 3 owed.
  - *Forms W-2 and 1099 with a box missing.* No box 4 or 6: the usual tax is in the range (jobs of 150,000 and 90,000: 3,823 owed, now
    4,183 to 221 owed). Box 6 without box 5 gives no credit for tax withheld in excess: 60,000 in box 1, 80,000 in
    box 3, 1,160 in box 6: 1,215 back, now 925. Where box 6 stands for more than 200,000 from one employer, the credit is the high
    end of the range (IRC 3102(f)(1)). Dividends without box 1b: 10,000 of them, 855 owed, now 855 owed to 40
    back. A Form 1095-A with an empty column: 1,325 back, now 1,325 to 8,525. Money from a Roth IRA with box 2a blank: 1,681 owed,
    now 1,681 owed to 79 back (2023). No box 2 at all is said.
  - *Medicare tax.* What an employer withheld above 1.45% is credited in 2019 to 2022 too: 2019, one job of 230,000, 3,694 owed, now
    3,424. A few cents in box 6 are no longer taken for it.
  - *Premium tax credit.* Alaska and Hawaii have their own poverty line: 2026, Alaska, 70,000 of pay: 3,576 owed, now 1,952 back.
    Below the poverty line the range holds the result without the credit. For 2026 the answer no longer promises a limit on what
    goes back, because there is none (P.L. 119-21, sec. 71305).
  - *Gifts to charity without itemizing* count in 2020 and 2021: 2020, 18,000 of pay, a gift of 250: 137 back, now 162.
  - *Capital loss of a married head of household.* The law allows 1,500 and the form 3,000: a loss of 5,000: 3,355 back, now 3,355 to
    3,535 (IRC 1211(b)(1)).
  - *Separate returns.* The range holds the case that your spouse itemizes: 60,000 of pay, 925 back, now 2,120 owed to 925 back (IRC
    63(c)(6)(A)).
  - *Young people with investment income in 2019* (Form 8615): the rates of estates and trusts apply unless the parents' rate is
    chosen. 6,000 of interest at 16: the low end was 1,517 owed and is 658 owed. A person without a recorded birth date hears what a
    parent's claim would change.
  - *Named, not in the figure, and only to the people it concerns:* for 2020 and 2021 a stimulus payment that never came, the choice to
    use the income of 2019, and unemployment pay of 2020 that is not taxed; Social Security paid for an earlier year; the last day to
    claim a refund; blindness that is not recorded; the ITIN a dependent without a Social Security number needs; the
    conditions of the American opportunity credit; Social Security tax above the limit on two forms of one employer.
  - *Social Security and Medicare tax withheld in error* (students, IRC 3121(b)(19)): the amount counts box 6 too, only the months in
    F-1 or J-1 status, also when that status came second. 10,000 of pay: "at least 620", now 765.
  - `what_would_change_it` has every sentence on an open fact that is in the range, and the list of forms names Schedule NEC.
  - An estimate is faster: each knowledge pack is parsed once. A couple with open facts: 5 seconds, now 0.2.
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
- **`taxfill demo`, synthetic examples through the real tools, offline.** Six fictitious taxpayers (`w2-single`,
  `f1-opt`, `opt-to-h1b`, `investor`, `married`, `amendment`) run through the same tool registry as the server, each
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

### Not in this release

- **The web app does not prepare a return yet.** It does not read a PDF or photo or compute a real person's figures; the
  pages for those say so.
- **No dual-status return beyond the TY2025 wage-only case.** `calc` `dual_status_return` prepares one kind: TY2025,
  U.S.-source W-2 wages only, single or married filing separately, itemized deductions, no credits or dependents. Any
  other dual-status year (other income, a treaty claim, a joint return, another tax year, an amendment of a
  dual-status return) is refused (`supported: false`) with the failed bound named: the estimate labels its figures
  "NOT SUPPORTED: full-year approximation (<the bound>)" and the `file_and_pay` checklist leads with an UNSUPPORTED
  banner, as the hand-off to a preparer or to Pub 519 ch. 6. A First-Year Choice is never made for the person. Pub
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
