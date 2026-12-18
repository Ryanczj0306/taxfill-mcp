# P1-09b — Schedule B, Schedule D and Form 8949: interface and acceptance cases

Status: interface frozen 2026-12-17 for independent acceptance and brought in line with the implementation the same
day (commits 98f31ae..0944114 on branch `feat/investment-forms`; every change is listed with its IRS text in
[Changes after build](#changes-after-build-2026-12-17)). Accept against this version.
Scope: walkthrough finding P1-09's remaining figures ("the Schedule B and D totals" were the agent's own
arithmetic). Three calc ops, one `verify_filing` check family, TY2023-2025 filing-grade, TY2026 rehearsal.
Every name and number below is fictitious.

## Official basis (read 2026-12-17)

| Form | TY2023 | TY2024 | TY2025 | TY2026 |
|---|---|---|---|---|
| Schedule B face | final | final | final | **final** (irs-prior/f1040sb--2026.pdf, sha256 f4b1827b…, pinned) |
| Schedule B instructions | i1040sb--2023 | i1040sb--2024 | i1040sb--2025 | **final** i1040sb--2026 (= irs-pdf/i1040sb.pdf, sha256 cb1efb3d…) |
| Schedule D face | final | final | final | **final** (irs-prior/f1040sd--2026.pdf, sha256 740d5abb…, pinned) |
| Schedule D instructions | i1040sd--2023 | i1040sd--2024 | i1040sd--2025 | **draft only** (irs-dft/i1040sd--dft.pdf, "Instructions for Schedule D (Form 1040) (2026)", dated Dec 2, 2026, sha256 19edf0b7…; irs-prior/i1040sd--2026.pdf 404) |
| Form 8949 face | final, 14 rows, boxes A-F | final, 14 rows, boxes A-F | final, 11 rows, boxes A-L | **draft only** (irs-dft/f8949--dft.pdf "Created 4/1/26", sha256 891d869c…; irs-prior/f8949--2026.pdf 404; irs-pdf/f8949.pdf is still the 2025 revision, sha256 27451389…) |
| Form 8949 instructions | i8949--2023 | i8949--2024 | i8949--2025 | **none posted**, draft or final (irs-prior/i8949--2026.pdf 404). irs-dft/i8949--dft.pdf (sha256 357c6bc4…) is NOT a 2026 draft: it is titled "2025 Instructions for Form 8949", footer "Instructions for Form 8949 (2025) ... Oct 15, 2025", the 2025 edition's early-release draft |

**Form 8949 for TY2026 has no final, and no 2026 instructions exist at all.** The 2026 f8949 pack stays
`source_status: draft`; every TY2026 result is REHEARSAL / projection-grade (calc stamps `provisional`; `fill_form`,
`verify_form` and `verify_filing` refuse it outside rehearsal). The 2026 draft face prints the 2025 revision's words
with the year changed (no line, box or row moved). TY2026 therefore applies the 2025 FINAL Form 8949 instructions
plus the one change the 2026 draft Schedule D instructions announce: "New Code F. Use Code F to represent the end of
the temporary deferral period for a QOF. See Form 8949 instructions for additional information." Code F is refused
(a QOF row; see `form_8949`).

## Conventions shared by the three ops

* Decimal throughout; inputs accept numbers or numeric strings (`"1,234.56"`, `"$1,234.56"`); bools, NaN and
  infinities are refused.
* Whole dollars on every face (IRS rounding: 50 cents or more away from zero). An **entry row** (a Schedule B
  payer row, a Form 8949 transaction row) is rounded on its own; a **total line** adds the rows as entered
  (the face's "Add the amounts ..."). A Schedule D line 1a/8a total (no Form 8949 behind it) adds the lots with
  cents and rounds once, then `h = d - e`. Qualified dividends add with cents and round once. On a Form 8949 row,
  d, e and g are each rounded and h is figured from the rounded columns; only a code N row's g absorbs the $1
  residue so that its h is 0.
* Signs: losses and subtractions are negative numbers, except Schedule D **lines 6, 14 and 21**, whose boxes are
  printed inside parentheses: they are entered as positive amounts. The Form 1040 capital gain line (form_lines
  `f1040.capital_gain`: line 7 in 2023-2024, 7a from 2025) receives the loss as a negative number.
* `schedule_b` and `schedule_d` results carry `lines` (keyed by the pack's own line keys, for `fill_form`),
  `independent` (the money lines, for `verify_form` / `verify_filing`), `destinations` (keyed by `form_lines` role),
  `confirm` (facts the filer must confirm), `inputs`, `work`, `citation`, `citations`. `form_8949` carries `lines` and
  `independent` **per copy** (`copies[]`: a multi-copy form has no single `lines`) and no `destinations` (its totals
  reach Schedule D through `schedule_d_input`). Source ids are carried through, never dropped.
* **Refusal** (a `ValueError` whose message starts `<op> REFUSED:`, ends "No number is given here." and gives no
  number) instead of a guess when a fact is missing, ambiguous or outside the op. Malformed input in `schedule_b` (a
  wrong type, an unknown key or kind) and an unknown `filing_status` in `schedule_d` raise a plain `ValueError`
  without the prefix. Unsupported: Form 1040-NR filers, Form 6781 / 4797 / 6252 / 4684 / 8824 / 2439 computation
  (their RESULTS enter Schedule D as inputs), Form 8815 computation (its line 14 enters Schedule B line 3), the 28%
  Rate Gain Worksheet, the Unrecaptured Section 1250 Gain Worksheet and the Schedule D Tax Worksheet (lines 18 and
  19 are inputs; the tax worksheet is only named), Form 8949 Exception 2 (summary statements, code M), QOF rows
  (codes Y, Z and 2026's F), code P (1040-NR partnership-interest sellers).

## Op `form_8949`

```
calc form_8949 {
  year,                                  # 2023-2026 (2026: draft pack, rehearsal)
  transactions: [{                       # any other key is REFUSED
    id,                                  # unique caller id (refused if repeated)
    source,                              # provenance, e.g. "Fictional Brokerage 1099-B 2025, acct ..0001, row 7"
    description,                         # column (a)
    date_acquired,                       # "YYYY-MM-DD" | "VARIOUS" | "INHERITED"
    date_sold,                           # "YYYY-MM-DD", inside `year`
    proceeds,                            # column (d), >= 0
    cost_basis,                          # column (e), >= 0; key REQUIRED; null = unknown -> REFUSED; 0 is accepted (confirm)
    reported_on,                         # "1099-B" | "1099-DA" (TY2025+) | "none" (also a 1099-S / 1099-K sale)
    basis_reported_to_irs?,              # bool, required with 1099-B / 1099-DA; true with "none" is refused
    term?,                               # "short" | "long"; required with VARIOUS; must agree with concrete dates
    reported_term?,                      # 1099-B box 2 / 1099-DA box 6 as printed: "short" | "long" | "ordinary"
                                         #   (ordinary only with a code O); a short/long mismatch with the true term -> code T
    digital_asset?,                      # with reported_on "none": box I / L (TY2025+) instead of C / F
    adjustments?: [{code, amount}],      # one column (f) letter each and its column (g) amount, per the year's i8949
                                         #   table; amount may be left out only for the zero-only codes C and T
    allow_identical?,                    # the caller confirms a row identical to another is a separate sale
    exception_1?                         # this lot's own Exception 1 choice; overrides the call's (true on a lot that
                                         #   does not qualify is REFUSED)
  }],
  exception_1? = true                    # box A/D (TY2025+: also G/J) lots with no code -> Schedule D 1a / 8a
}
```

Routing: term from the dates (more than one year: sold after the anniversary of the acquisition date; Pub 550,
"start counting on the date after the day you acquired the property"); INHERITED is long-term. The leap day leaves
"more than 1 year" open for three sales, each of which needs an explicit `term`: acquired Feb 29 and sold on Feb 28
or Mar 1 of the next year, and acquired Feb 28 and sold on the next year's Feb 29 (the anniversary reading says
long; counting a year from Mar 1 ends on Feb 29, which says short). Box: 1099-B with basis reported A/D, not
reported B/E, not on a 1099-B C/F; TY2025+: 1099-DA with basis reported G/J, not reported H/K, a digital asset on
neither I/L (a digital asset on a 1099-B follows the face's 1099-B boxes, with a confirm). Rows per page and the
boxes come from the year's f8949 pack (14 / A-F in 2023-2024, 11 / A-L in 2025-2026). Column (f) lists every code,
alphabetical; column (g) is the net of the amounts. Exception 1 is a per-lot choice (i1040sd: line 1a may hold "the
aggregate totals from any transactions" meeting it): the call's `exception_1` sets the default and a lot's own
`exception_1` overrides it. From TY2025 a basis-reported 1099-DA lot with no code qualifies too (box G / J).

Column (g) per code, as the year's table prints it: C and T -0-; D negative or -0-; E and O either sign; H, Q, R, X
negative; L and S positive (L + S no more than the row's loss after its other adjustments); W positive, or -0- when
no part of the loss is a wash-sale loss (W no more than the row's loss after its other adjustments); N brings column
(h) to exactly 0; B is -0- on box B/E/H/K, the worksheet amount (either sign) on box A/D/G/J, refused on box
C/F/I/L (no statement to correct).

Result: `year`; `rows_per_page`; `pages` (each a Part I or II page: `part`, `box`, `page_of_box`, `pages_of_box`,
`form_key`, `transaction_ids`, `codes`, `totals {d, e, g, h}`), every Part I page (face box order, then page) before
every Part II page; `copies` (fill-ready: `form_key` "f8949", "f8949_2", ..., `short_term_box`, `long_term_box`,
`lines` (the checked box, each row with columns f and g only when the row has a code, line 2 with g only when a row
on the page has one), `independent`; copy *n* holds the *n*-th short-term page and the *n*-th long-term page; no name
or SSN: the caller adds them); `exception_1_ids` (input order); `transactions` (per id: `term`, `route` "form_8949" |
"1a" | "8a", `box`, `form_key`, `row`, `codes`, `columns`); `schedule_d_input` (`form_8949_pages`, each with a unique
`source` such as "Form 8949 (2025) f8949, Part I, box A, page 1 of 2", and `direct`, whose `d` and `e` are whole
dollars already rounded once from the cents sums: the exact arguments `schedule_d` takes); `confirm`, `inputs`,
`work`, citations (2026 also cites irs-dft/i8949--dft.pdf as "titled 2025, Oct 15, 2025").

REFUSED: missing or null basis (every such id in one refusal); negative basis; a repeated `id`; two rows equal in
description, both dates, proceeds, basis, reporting and adjustments without `allow_identical` on both (a re-imported
statement); a sale outside `year`; an acquisition after the sale; negative proceeds; 1099-DA before TY2025; an
unknown code for the year or a multi-letter code entry; codes M (Exception 2 summary rows), P (1040-NR
partnership-interest seller), Y and Z (QOF rows) and, in 2026, F (QOF end of deferral) as outside the op; a code
amount against the column (g) rules above (among them a negative W, or W above the row's loss); N that leaves column
(h) nonzero; T on a "none" row, or T while `reported_term` agrees with the true term; `reported_term` on a "none"
row; `reported_term: "ordinary"` without code O; VARIOUS without `term`; INHERITED with `term: short`; a `term` that
contradicts concrete dates; the three leap-day sales without `term`; a lot's `exception_1: true` on a lot that is not
box A/D/G/J or has a code; `basis_reported_to_irs` missing with a 1099-B / 1099-DA, or true with "none"; an unknown
transaction key; no f8949 pack or code table for the year.

## Op `schedule_d`

```
calc schedule_d {
  year, filing_status,
  qof_disposed,                          # REQUIRED: the header QOF question is never guessed
  form_8949_pages?: [{box, d, e, g?, h, transaction_ids?, source?, codes?, distinct?}
                     | {box, totals: {d, e, g, h}, part?, page_of_box?, pages_of_box?, form_key?,
                        transaction_ids?, source?, codes?, distinct?}],                   # each page's line 2 totals
  direct?: {"1a": {d, e, h?, transaction_ids? | source, distinct?}, "8a": {...}},        # Exception 1 totals
  other_forms?: [{line: "4" | "11", form, amount, source, distinct?}],                    # Forms 6252, 4684, 6781, 8824, 4797, 2439
  k1?: [{line: "5" | "12", amount, source, distinct?}],
  capital_gain_distributions?: [{amount, source, unrecaptured_1250?, section_1202?, collectibles_28?, distinct?}],  # 1099-DIV 2a-2d
  carryover?: {short_term, long_term, source},                                            # last year's worksheet lines 8 and 13
  rate_28_gain?, unrecaptured_1250_gain?,                                                 # lines 18 and 19, from their worksheets
  form_4952_filed?, has_qualified_dividends?,                                             # lines 20 and 22 when reached
  taxable_income_before_capital_loss?,                                                    # next year's carryover worksheet
  nonresident_alien? = false                                                              # true -> REFUSED (Form 1040-NR)
}
```

Rows: 1b = boxes A + G, 2 = B + H, 3 = C + I, 8b = D + J, 9 = E + K, 10 = F + L (2023-2024: A-F only). A page comes
flat (`g` blank = 0) or in `form_8949`'s `totals {}` shape, never both. Each page must satisfy `h = d - e + g` and,
as a sum of whole-dollar rows, carry no cents. `direct` has no column g; an `h` given there is checked against
`d - e`, never trusted. Line 7 = 1a-5 (h) less line 6; line 15 = 8a-13 (h) less line 14; 16 = 7 + 15; line 21 = the
smaller of the loss and $3,000 ($1,500 married filing separately), entered positive; the Form 1040 capital gain line
= 16 when a gain, -21 when a loss, 0 when zero. Lines 7, 15 and 16 are always filled (zero included); column g only
when nonzero; lines 18 and 19 only when above 0. Lines 17-22 follow the printed skip paths; a line 20 No only because
Form 4952 is filed names the Schedule D Tax Worksheet with a confirm that its heading needs an amount on Form 4952
line 4g.

Carryover to next year: `calc.capital_loss_limitation` works the Capital Loss Carryover Worksheet (lines 1-13) for
every year in `calc._CAPITAL_LOSS_VERIFIED_REVISIONS`, 2022-2026. The worksheet that carries a TY2025 loss into
TY2026 was read only on the 2026 DRAFT instructions (irs-dft/i1040sd--dft.pdf, Dec 2, 2026), whose lines 1-13 read
word for word as the 2025 worksheet; the citation says so and asks for a re-check against the final. TY2026 into
TY2027 uses the same worksheet (the 2027 instructions are not published). Without
`taxable_income_before_capital_loss` the carryover is `None` with a confirm; line 16 not a loss gives 0 / 0.

`schedule_d_required` is false only on Form 1040's Exception 1 (capital gain distributions only, no box 2b-2d
amount, no carryover, no QOF).

Result: `lines`, `independent`, `destinations` (`f1040.capital_gain`), `net_short_term`, `net_long_term`,
`net_capital`, `deduction`, `tax_computation` (`worksheet`: "qualified_dividends_and_capital_gain" |
"schedule_d_tax_worksheet" | null, the `tax_with_preferential_rates` arguments it implies, and `reason`),
`carryover_to_next_year` (`to_year`, `short_term`, `long_term`, `taxable_income_before_capital_loss`,
`taxable_income`, `loss_absorbed`, `worksheet_lines`, `basis`), `sources` (per line, the ids it adds),
`schedule_d_required`, `confirm`, `inputs`, `work`, `citation`, `citations`.

REFUSED: `qof_disposed` missing or not a boolean; `qof_disposed` true with no Form 8949 page (the face: "If 'Yes,'
attach Form 8949"); `nonresident_alien` true; a year outside TY2023-2026; nothing passed; a box not on the year's form
(G-L before TY2025) or a `part` that does not match the box; a page in both shapes, with d / e / h missing, negative
d or e, `h != d - e + g`, or a total with cents; `direct` with a key other than 1a / 8a, a column g, no provenance,
negative d or e, or an `h` that is not `d - e`; the same transaction id twice across pages and `direct` (double
counting); the same non-empty source with the same amounts on two entries without ids, unless every copy carries
`distinct: true` (a re-imported statement); an `other_forms` line other than 4 / 11, a form the line does not print,
or a negative amount from a gain-only form (6252, 4797, 2439); a `k1` line other than 5 / 12; a missing source; a
negative box 2a, or a box 2b / 2c / 2d below 0 or above 2a; a negative carryover, or a nonzero one with no source;
a negative `rate_28_gain` / `unrecaptured_1250_gain`; line 17 Yes with a known source of line 18 / 19 (a Part II
page with code C or Q, a 1099-DIV box 2b / 2c / 2d amount) **or a possible one** (line 11 Form 2439 / 4684 / 4797 /
6252 / 6781 / 8824, a line 12 Schedule K-1) and the value not given (pass 0 when the worksheet gives none); line 20
or 22 reached without its answer.

## Op `schedule_b`

```
calc schedule_b {
  year, filing_status?,
  interest?: [{payer, amount, source, seller_financed?, buyer_identified?, allow_identical?}],
  interest_adjustments?: [{kind: "nominee" | "accrued_interest" | "oid" | "abp", amount, payer?, source?}],
  excludable_savings_bond_interest?,     # Form 8815 line 14 -> line 3: a number or {amount, source}
  tax_exempt_interest?: [{payer, amount, source, allow_identical?}],                      # 1099-INT box 8, 1099-OID box 2, 1099-DIV box 12
  tax_exempt_adjustments?: [{kind: "bond_premium" | "acquisition_premium", amount, source?}],
  dividends?: [{payer, amount, qualified?, source, allow_identical?}],                    # 1099-DIV box 1a (1b)
  dividend_adjustments?: [{kind: "nominee", amount, qualified, payer?, source?}],         # qualified REQUIRED (0 when none)
  foreign_accounts,                      # REQUIRED {has_interest_or_signature_authority, fincen_114_required?, countries?}
  foreign_trust                          # REQUIRED (line 8)
}
```

Layout: seller-financed mortgage interest first; when there are adjustments, a "Subtotal" row and one row per
kind ("Nominee Distribution", "Accrued Interest", "OID Adjustment", "ABP Adjustment") under the last entry,
subtracted (negative); each kind is the total of that kind, added with cents and rounded once. An adjustment that
names a `payer` must name one listed on line 1 / line 5 and cannot exceed that payer's amount. When the rows do not
fit (14 interest, 15 dividend rows on every 2023-2026 face, read off the pack), the last payer row that fits reads
"See attached statement" with the statement's total, and `statements` lists the rest in the line 1 / line 5 format,
headed with the [NAME] and [SSN] placeholders. Line 2 = the rows as entered (subtotal less adjustments), 4 = 2 - 3,
6 the same for dividends. Tax-exempt interest never enters Schedule B: its net goes to Form 1040 line 2a.
Qualified dividends are box 1b less the qualified part of any nominee subtraction (Pub 550), added with cents and
rounded once; a dividend row without `qualified` reads 0, with a confirm naming the payer. Part III: "over $1,500" is
tested on line 4 and on line 6 separately; both members of each answered yes / no group are given (True / False);
with 7a Yes and FinCEN No, any countries given stay off 7b, with a confirm. 7b's countries fill its two write-in
lines (`7b`, `7b.continued`) and the rest go to a statement; the fit is measured as `fill_form` measures
(taxfill_core.textfit) on the year's pinned blank when it is cached (the 2026 widgets print at 9 pt against 8 pt in
2023-2025, so fewer countries fit), and when it is not, every country goes on 7b's first line with a confirm. A payer
name too wide for its box is a confirm, not a refusal.

Result: `lines`, `independent`, `statements` (`line` "1" | "5" | "7b", `face_row`, `title`, `rows`
[{`text`, `amount`, `source`}], `total`, `text`), `destinations` (`f1040.taxable_interest` = 4,
`f1040.ordinary_dividends` = 6, `f1040.tax_exempt_interest`, `f1040.qualified_dividends`), the same four as
`taxable_interest`, `ordinary_dividends`, `tax_exempt_interest`, `qualified_dividends`; `schedule_b_required` and
`schedule_b_reasons` (the instructions' bullets, verbatim, with the figures); `part_iii_required`; `rows_per_part`
{interest, dividends}; `sources` (per line and destination); `confirm`, `inputs`, `work`, citations. TY2026 (face and
instructions final, knowledge pack planning-only) fills and verifies only with `rehearsal=True`.

REFUSED: `foreign_accounts` or `foreign_trust` missing, or 7a's first answer missing (Part III is never guessed);
7a "Yes" without the FinCEN answer; FinCEN "Yes" without a country; FinCEN "Yes", or countries, with 7a "No" (a
contradiction); seller-financed interest without `buyer_identified: true`; line 3 above line 2 (rounding alone can
cause it: two rows of 100.49 give line 2 200, a Form 8815 line 14 of 200.98 gives 201), line 3 on a separate
return, or line 3 without `filing_status`; a negative amount where the instructions give none; a payer row with no
payer or no source; subtractions larger than the subtotal (on the rounded rows and on the cents); an adjustment
naming a payer not on line 1 / 5, or more than that payer's amount (for dividends, a nominee qualified part above
that payer's qualified); two rows identical in payer, amount and source (dividends: and qualified) without
`allow_identical` on both; a dividend nominee subtraction without its `qualified` part, or with one above its amount
or above the qualified dividends listed; a row's qualified above its ordinary dividends; amortized tax-exempt premium
above the tax-exempt interest; a year outside TY2023-2026.

Not refused: qualified dividends above line 6 by rounding alone (three fully qualified rows of 100.49 give line 6
300 and qualified dividends 301, since the rows round each and the qualified total rounds once).

## Verification (`verify_filing`)

`verify._investment_checks` adds ordinary `cross_form` entries (status PASS / FAIL / SKIPPED, blank lines read as 0
and listed in `blank_as_zero`, whole dollars). `<sd>` below is the Schedule D item's own form_key (the literal
`sched_d` when there is none); the Form 1040 key comes from form_lines `f1040.capital_gain` (7 in 2023-2024, 7a
from 2025). The relation strings emitted:

| Relation | Status |
|---|---|
| `<sd>.<row>.<col> == sum(f8949[<letters>].<part>.2.<col>)`, e.g. `sched_d.1b.d == sum(f8949[A\|G].short_term.2.d)` (2025-2026), `sched_d.1b.d == sum(f8949[A].short_term.2.d)` (2023-2024); rows 1b, 2, 3, 8b, 9, 10, columns d, e, g, h; emitted for a row that a Form 8949 part feeds or that is nonzero | PASS / FAIL: the row equals the sum over **every** Form 8949 item in the filing (any form_key) of its line 2 totals, by the box checked on that part |
| `<f1040>.<7\|7a> == (<sd>.16 if <sd>.16 > 0; -\|<sd>.21\| if <sd>.16 < 0; 0 if <sd>.16 == 0)`, e.g. `f1040.7a == (sched_d.16 if sched_d.16 > 0; -\|sched_d.21\| if sched_d.16 < 0; 0 if sched_d.16 == 0)` | PASS / FAIL |
| `<sd>.21 == min(-<sd>.16, 1500\|3000)` (the cap from the filing's Form 1040 filing status: 1500 for married filing separately) | PASS / FAIL (a blank line 21 on a loss FAILs) |
| `<sd>.21 == min(-<sd>.16, 3000; 1500 if married filing separately)` (no Form 1040, or no single status checked) | SKIPPED between the caps, FAIL outside both |
| `<sd>.21 == 0 when <sd>.16 >= 0` | PASS / FAIL (line 21 filled on a gain or zero) |
| `<f8949_key>.<part>.box` | FAIL: a part with amounts and no box, two boxes ("Check only one box"), or a box the face does not print on that part |
| `<f8949_key>.tax_year == <sd or f1040>.tax_year`; `Form 8949 items of one tax year` (several years, no reference form) | FAIL; the page is not counted |
| `<dup>.<part> != <first>.<part>` | FAIL: the same part, box and rows attached twice (a re-imported statement); the duplicate is not counted |
| `one Schedule D per return`; `one Form 1040 per return`; `<f1040>.tax_year == <sd>.tax_year` | FAIL |
| `<f1040>.<7\|7a>` | FAIL: the year's Form 1040 pack maps no line for `f1040.capital_gain` |
| `sched_d.<row> == sum(f8949[..].<part>.2)` (Form 8949 with no Schedule D); `<sd>.<row> == sum(f8949[..].<part>.2)` (a nonzero row with no Form 8949) | SKIPPED, with a caution naming the nonzero amounts |
| `<f1040>.<key> == sched_d.16 or -sched_d.21` (a Form 1040 with no Schedule D; with no Form 8949 either, only when its capital gain line is nonzero) | SKIPPED, with a caution |
| `f1040.capital_gain == <sd>.16 or -<sd>.21` (no Form 1040); `<nr>.capital_gain == <sd>.16 or -<sd>.21` (a Form 1040-NR filing, outside P1-09b); `<f1040>.capital_gain` (a year whose form_lines has no `f1040.capital_gain`) | SKIPPED |

The S2 filing (two Form 8949 copies, Schedule D, Form 1040 with married filing separately) emits 14 investment
checks, all PASS: rows 1b, 9 and 10 in four columns, line 21 (`min(-sched_d.16, 1500)`) and line 7a.

Pack relations: the 2023, 2024 and 2026 sched_d packs gain the 2025 pack's `7 == 1a.h + 1b.h + 2.h + 3.h + 4 + 5 -
max(6, -6)` and `15 == 8a.h + 8b.h + 9.h + 10.h + 11 + 12 + 13 - max(14, -14)` (2026 read off the final face).
Schedule B 4 = 1040 2b and 6 = 1040 3b (pack `cross_form`, unchanged). Each op's `independent` runs the recompute per
item. A 2026 filing is checked only with `rehearsal=True` (core); the MCP `verify_filing` refuses 2026 as
planning-only. Not cross-checked: the Form 1040 "Schedule D not required" box against an attached Schedule D, and a
re-paginated or re-ordered re-import (only a byte-equal page is seen; `form_8949`'s identical-row refusal covers the
rest).

## Acceptance case S1 — Schedule B, TY2025, single

Interest (rows as entered): First Fictional Bank 1,234.56 -> 1,235; Example Credit Union 89.50 -> 90; Treasury
Direct (fictional, series EE redeemed) 400.00 -> 400; Sample Bank 01-14 at 10.00 each. Adjustments: nominee
200.00 (part of First Fictional Bank's 1099-INT, `payer: "First Fictional Bank"`), accrued interest 34.49. Form 8815
line 14: 150. Tax-exempt: Fictional Muni Fund 1099-INT box 8 300.00 less bond premium 20.00. Dividends: Fictional
Index Fund 1,500.75 (qualified 1,200.00); Sample REIT 250.25 (qualified 0); Example Co 99.50 (qualified 99.50).
Foreign account: yes, FinCEN 114 yes, Canada. Foreign trust: no.

| Line | Expected |
|---|---|
| line 1 face | rows 1-10: the first 10 payers (1,235; 90; 400; Sample Bank 01-07 at 10); row 11 "See attached statement" 70; row 12 "Subtotal" 1,865; row 13 "Nominee Distribution" -200; row 14 "Accrued Interest" -34 |
| statement | Sample Bank 08-14, 10 each, total 70 |
| 2 | 1,631 |
| 3 | 150 |
| 4 | 1,481 -> Form 1040 line 2b |
| 5 | 1,501; 250; 100 |
| 6 | 1,851 -> Form 1040 line 3b |
| 7a / FinCEN / 7b / 8 | Yes / Yes / Canada / No |
| Form 1040 line 2a | 280 (tax-exempt, not on Schedule B) |
| qualified dividends | 1,300 (1,299.50 added with cents) |
| `schedule_b_reasons` | over $1,500, accrued interest, Form 8815, nominee, foreign account (five) |

## Acceptance case S2 — Form 8949 + Schedule D, TY2025, married filing separately

| id | description | acquired | sold | proceeds | basis | reported | basis to IRS | adj. / choice | route |
|---|---|---|---|---|---|---|---|---|---|
| T1 | 50 sh FICT | 2025-01-10 | 2025-03-05 | 5,000.40 | 4,800.10 | 1099-B | yes | — | 1a |
| T2 | 20 sh EXMP | 2025-02-01 | 2025-06-30 | 1,000.00 | 1,500.00 | 1099-B | yes | — | 1a |
| T3-T4 | 10 sh SAME (2 lots) | 2025-02-03, 2025-02-04 | 2025-08-15 | 900.00 each | 1,000.00 each | 1099-B | yes | W 100 each | box A page 1 |
| T5-T14 | 10 sh SAME (10 lots) | 2025-02-05 .. 2025-02-14 | 2025-08-15 | 900.00 each | 1,000.00 each | 1099-B | yes | **`exception_1: false`** | box A: T5-T13 page 1, T14 page 2 |
| T15 | 10 sh SAME | 2024-08-14 | 2025-08-15 | 900.00 | 700.00 | 1099-B | yes | — | 8a (long: day after the anniversary) |
| T16 | 10 sh SAME | 2024-08-15 | 2025-08-15 | 900.00 | 1,000.00 | 1099-B (box 2 short) | yes | — | 1a (short: exactly one year) |
| T17 | 100 sh OLDCO | VARIOUS (term long) | 2025-11-20 | 3,000.00 | 9,000.00 | 1099-B | no | — | box E |
| T18 | Gifted shares ZERO | 2010-05-01 | 2025-12-01 | 500.00 | 0 (explicit) | none | — | — | box F, confirm |

Prior-year carryover: short-term 500, long-term 0. Capital gain distributions (1099-DIV 2a): 300. QOF: no.
Qualified dividends: none (`has_qualified_dividends: false`). Taxable income before the capital loss: 40,000.
The call default `exception_1` stays true; T5-T14 opt out one by one.

| Item | Expected |
|---|---|
| 8949 box A page 1 (T3-T13) | d 9,900 · e 11,000 · g 200 · h -900 |
| 8949 box A page 2 (T14) | d 900 · e 1,000 · g 0 · h -100 |
| 8949 box E (T17) / box F (T18) | d 3,000 · e 9,000 · h -6,000 / d 500 · e 0 · h 500 |
| copies | f8949 = A p1 + E; f8949_2 = A p2 + F |
| `exception_1_ids` | T1, T2, T15, T16 |
| Sch D 1a | d 6,900 (6,900.40) · e 7,300 (7,300.10) · h -400 |
| Sch D 1b | d 10,800 · e 12,000 · g 200 · h -1,000 |
| Sch D 6 / 7 | 500 / -1,900 |
| Sch D 8a / 9 / 10 / 13 | d 900 · e 700 · h 200 / h -6,000 / h 500 / 300 |
| Sch D 15 / 16 | -5,000 / -6,900 |
| Sch D 21 | 1,500 (MFS cap), entered positive; Form 1040 line 7a = -1,500 |
| Sch D 22 | No |
| carryover to 2026 | short-term 400, long-term 5,000 (worksheet lines 8 and 13) |

**S2 with the call default (no per-lot `exception_1`).** Every eligible lot goes to line 1a, so T5-T14 join T1, T2
and T16 there; Form 8949 keeps only the coded and the not-eligible lots. Lines 7 onward do not change.

| Item | Expected |
|---|---|
| 8949 box A, one page (T3-T4) | d 1,800 · e 2,000 · g 200 · h 0 |
| copies | f8949 = A + E; f8949_2 = F |
| Sch D 1a (T1, T2, T5-T14, T16) | d 15,900 (15,900.40) · e 17,300 (17,300.10) · h -1,400 |
| Sch D 1b | d 1,800 · e 2,000 · g 200 · h 0 |
| Sch D 6 / 7 onward | 500 / -1,900; 8a h 200, 9 h -6,000, 10 h 500, 13 300, 15 -5,000, 16 -6,900, 21 1,500, line 7a -1,500, 22 No, carryover 400 / 5,000 |

## Acceptance case S3 — TY2026 rehearsal (cross-year)

S2's carryover enters 2026 Schedule D lines 6 (400) and 14 (5,000); one 2026 1099-B lot, box D (Exception 1 sends it
to 8a), proceeds 2,000, basis 1,200, acquired 2023-05-01, sold 2026-03-02, filing single, `qof_disposed: false`,
**`has_qualified_dividends: false`** (line 16 is a loss, so line 22 is reached). Expected: 8a d 2,000 · e 1,200 ·
h 800; 7 = -400; 15 = 800 - 5,000 = -4,200; 16 = -4,600; 21 = 3,000; Form 1040 line 7a = -3,000; 22 No. The result
carries `provisional`, and both `form_8949` and `schedule_d` name the Form 8949 2026 draft in `confirm`. With
`taxable_income_before_capital_loss` 20,000 the carryover to 2027 is short-term 0, long-term 1,600 (worksheet: 1 =
17,000, 4 = 3,000, 5 = 400, 8 = 0, 9 = 4,200, 11 = 2,600, 13 = 1,600); without it, `None` with a confirm.

## Anomaly cases (each REFUSED, no number)

Form 8949: T17 re-imported under a new id; a basis of `null`; a sale dated 2024 on a 2025 call; acquired after sold;
a 1099-DA lot on a 2024 call; W 150 on a 100 loss; W -5; an unknown code; codes M, P, Y, Z (and F on a 2026 call);
negative proceeds; VARIOUS without `term`; INHERITED with `term: short`; acquired 2024-02-29, sold 2025-02-28 or
2025-03-01 without `term`; acquired 2023-02-28, sold 2024-02-29 without `term`; `exception_1: true` on a box B lot.
Schedule B: no foreign-account answer; FinCEN Yes with 7a No; Form 8815 exclusion on a separate return or without a
filing status; seller-financed interest without `buyer_identified`; a dividend nominee subtraction without
`qualified`; a row without a source; two identical rows without `allow_identical`; bond premium above the
tax-exempt interest. Schedule D: no `qof_disposed`; `qof_disposed: true` with only line 1a; transaction T1 both on an
8949 page and in `direct["1a"]`; the same source and amounts on two pages without `distinct`; `direct["1a"]` with an
`h` that is not `d - e`, or with a `g`; `nonresident_alien: true`; a negative Form 4797 gain on line 11; a line 11
Form 4797 gain with lines 15 and 16 both gains and no `unrecaptured_1250_gain`; S3 without `has_qualified_dividends`.

Accepted (not anomalies): code W with -0- in column (g) (with a confirm); acquired 2023-02-28, sold 2024-02-29 with
`term: long`; two identical rows with `allow_identical` on both; two pages with the same source and amounts with
`distinct: true` on both; `rate_28_gain: 0` and `unrecaptured_1250_gain: 0`.

## Changes after build (2026-12-17)

What the build and the two blind calculators found, and the contract as it now reads. Each IRS quote was read
2026-12-17 from the official PDFs listed above.

1. **Official basis, Form 8949 instructions TY2026.** irs-dft/i8949--dft.pdf was listed as the 2026 draft. It is
   the 2025 edition's draft: "2025 Instructions for Form 8949" and "Instructions for Form 8949 (2025) Catalog Number
   59421Z ... Oct 15, 2025". No TY2026 i8949 exists. The 2026 draft Schedule D instructions (Dec 2, 2026) announce
   "New Code F. Use Code F to represent the end of the temporary deferral period for a QOF. See Form 8949
   instructions for additional information."
2. **S2 routing is a per-lot choice (lead decision D1).** The table kept T5-T14 on box A, which the call's
   `exception_1` rule alone would send to line 1a. The Schedule D instructions make the choice per transaction: "You
   can report on line 1a (for short-term transactions) or line 8a (for long-term transactions) the aggregate totals
   from any transactions (except sales of collectibles) for which: ...". `form_8949` takes a per-lot `exception_1`;
   S2 marks T5-T14 `exception_1: false`, and the call-default variant is tabled (1a d 15,900 e 17,300 h -1,400; box
   A = T3-T4 on one page, d 1,800 e 2,000 g 200 h 0; lines 7 onward unchanged).
3. **Code W with -0- is accepted (D2).** The contract refused "a code W amount that is not positive". i8949 (2023,
   2024 and 2025 alike): "If no part of the loss is a nondeductible loss from a wash sale transaction, enter -0- in
   column (g)." A negative W, or W above the row's loss, is still refused; W -0- adds a confirm ("If the amount of
   the nondeductible loss is less than the amount shown on Form 1099-B ... attach a statement explaining the
   difference").
4. **A second leap-day sale needs `term`.** Acquired Feb 28 and sold on the next year's Feb 29: the anniversary
   reading says long, but Pub 550 says "begin counting on the date after the day you acquired the property", and a
   year counted from Mar 1 ends on Feb 29, which says short. Refused without `term`, like the Feb 29 acquisitions.
5. **Codes M, P, Y, Z and 2026's F are refused as out of scope.** M: "You report multiple transactions on a single
   row, as described in Exception 2 ..." (Exception 2 is unsupported). P: "a nonresident alien individual, foreign
   trust, foreign estate, or foreign corporation who sold or exchanged an interest in a partnership engaged in a U.S.
   trade or business" (1040-NR). Z: "In column (a), enter only the employer identification number (EIN) of the QOF
   ... Leave columns (c), (d), and (e) blank" (not a sale row); Y reports previously deferred QOF gain; F is item 1's
   QOF code with no 2026 Form 8949 instructions to say how to enter it.
6. **Form 8949 result fields.** Added `year`, `transactions` and `pages[].form_key`; `lines` and `independent` are
   per copy ("Complete as many copies of Part I as you need to report all transactions of each type"; "Check only one
   box on each Part I"), and `schedule_d_input.direct` is in whole dollars, rounded once from the cents ("include
   cents when adding the amounts and round off only the total").
7. **Schedule B extensions.** `allow_identical` on payer rows (a re-imported statement otherwise doubles the
   income). `dividend_adjustments[].qualified` is required: Pub 550 (2023-2025), "Do not include any of the
   following on Form 1040 or 1040-SR, line 3a. ... Qualified dividends you received as a nominee." Line 3 also takes
   `{amount, source}` to keep Form 8815's provenance. An adjustment may name its payer, which must be on line 1 / 5:
   "report the total on line 1. Do this even if you later distributed some or all of this income to others. Under
   your last entry on line 1, put a subtotal". Extra refusals: a row with no payer or source; FinCEN Yes or countries
   with 7a No (7b: "If you are required to file FinCEN Form 114, list the name(s) of the foreign country(ies)"); line 3
   without a filing status (Form 8815: "3. Your filing status is any status except married filing separately");
   premium above the tax-exempt interest (only "the excess of the tax-exempt interest received during the year over
   the amortized bond premium for the year" is reported). Extra result fields: `schedule_b_reasons`,
   `part_iii_required`, `rows_per_part`, `sources` and the four destinations as fields. The 7b overflow is measured
   on the cached pinned blank ("Attach a separate statement if you need more space").
8. **Schedule D extensions.** `distinct` lets two real statements share a source and totals ("same source total
   twice" is otherwise a re-import). A page may come in `form_8949`'s `totals {}` shape. A `direct` h is checked, not
   trusted (the column (h) head: "Subtract column (e) from column (d) and combine the result with column (g)").
   `nonresident_alien` gives the contract's 1040-NR refusal an input. Lines 18 / 19 are also refused when only a
   POSSIBLE source is present (line 11 Forms 2439 / 4684 / 4797 / 6252 / 6781 / 8824, a line 12 K-1), since both
   worksheets take them: line 18 "If you checked 'Yes' on line 17, complete the 28% Rate Gain Worksheet"; leaving it
   blank would make line 20 falsely Yes. `qof_disposed: true` needs a Form 8949 page ("If 'Yes,' attach Form 8949");
   a gain-only form on line 11 cannot be negative ("Gain from Form 4797, Part I; long-term gain from Forms 2439 and
   6252"). Extra result fields: `net_short_term`, `net_long_term`, `inputs`, `citation`.
9. **Carryover gate (D3).** `calc._CAPITAL_LOSS_VERIFIED_REVISIONS` now runs to 2026, since the 2026 Schedule D face
   is final (sha256 740d5abb…): a TY2026 loss carries to 2027 (S3: 0 / 1,600 at taxable income 20,000). The 2025
   carryover's citation says the worksheet that carries it into 2026 was read only on the DRAFT 2026 instructions
   (irs-dft/i1040sd--dft.pdf, Dec 2, 2026), whose "Capital Loss Carryover Worksheet—Lines 6 and 14" lines 1-13 read
   word for word as 2025's, and asks for a re-check against the final.
10. **S3 answers line 22 (D4).** The face: "If line 16 is a loss, skip lines 17 through 20 below. Then, go to line
    21. Also be sure to complete line 22", and line 22 asks "Do you have qualified dividends on Form 1040, 1040-SR, or
    1040-NR, line 3a?". S3 passes `has_qualified_dividends: false`; without it the op refuses.
11. **TY2026 is a rehearsal (D5).** No TY2026 Form 8949 or its instructions are final ("Caution: DRAFT—NOT FOR
    FILING", "Form 8949 (2026) Created 4/1/26"): calc stamps `provisional`, and fill / verify need `rehearsal=True`.
12. **Verify: the line 21 cap and the extra FAIL / SKIPPED cases.** Beyond the two bullets the contract had, line 21
    is checked against "the smaller of: • The loss on line 16; or • ($3,000), or if married filing separately,
    ($1,500)" ("Note: When figuring which amount is smaller, treat both amounts as positive numbers"), and must be
    blank on a gain or zero ("If line 16 is zero, skip lines 17 through 21 below"; line 17 "No. Skip lines 18 through
    21"). Without it a loss with line 21 and line 7a both blank, or a separate return capped at 3,000 throughout,
    would pass. Two boxes on one part FAIL ("Check only one box"), as do a Form 8949 or Form 1040 of another year, a
    page attached twice and a second Form 1040. A nonzero Schedule D row with no Form 8949 is SKIPPED with a caution
    (the contract named only the reverse case). The relation strings are tabled above.
