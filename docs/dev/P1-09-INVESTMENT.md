# P1-09b — Schedule B, Schedule D and Form 8949: interface and acceptance cases

Status: interface frozen 2026-12-17 for independent acceptance and brought in line with the implementation the same
day (commits 98f31ae..0944114 on branch `feat/investment-forms`), then with the fixes from the adversarial review,
the blind cross-checks and the end-to-end run (items 13-39). Every change is listed with its IRS text in
[Changes after build](#changes-after-build-2026-12-17). Accept against this version.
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

* Decimal throughout. An amount is a number (int, Decimal, finite float) or a string that, after `strip()`, matches
  `^-?\$?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?$`: ASCII digits, optional comma thousands groups (the
  first group not starting with 0), a dot before the cents
  (`"1,234.56"`, `"$1,234.56"`, `"-$1,200.40"`). Any other string (`"1.234,56"`, `"12,34.50"`, `"1e3"`,
  `"$ 1,234.56"`, `"(1,234)"`, `".50"`, `"0,500"`, `"NaN"`, fullwidth digits) is refused as "`<name>` is not a well-formed amount: '`<value>`' (digits,
  optional comma thousands groups, a dot before cents, e.g. 1,234.56)", in all three ops alike; bools, NaN and
  infinities are refused too.
* Whole dollars on every face (IRS rounding: 50 cents or more away from zero). An **entry row** (a Schedule B
  payer row, a Form 8949 transaction row) is rounded on its own; a **total line** adds the rows as entered
  (the face's "Add the amounts ..."). A Schedule D line 1a/8a total (no Form 8949 behind it) adds the lots with
  cents and rounds once, then `h = d - e`. Qualified dividends add with cents and round once, and are entered as
  line 6 when rounding alone puts them above it. On a Form 8949 row, d, e and g are each rounded and h is figured
  from the rounded columns; on a coded row g takes up the rounding difference (with a confirm) when the exact h is
  0 (h prints 0), or when the rounded columns would print h with the opposite sign, or nonzero for an exact h that
  rounds to 0 (h prints the exact h rounded) — but only when one of the row's codes leaves column (g) free and the
  printed g keeps every sign its codes print: a row whose codes all print -0- (T, C, B on box B/E/H/K, W of -0-)
  keeps g 0, and an H/Q/R/X row never prints g 0 or above (L/S/W never 0 or below, D never above 0).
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
  wrong type, an unknown key or kind, an amount string that is not well-formed) and an unknown `filing_status` in
  `schedule_d` raise a plain `ValueError` without the prefix. Unsupported: Form 1040-NR filers, Form 6781 / 4797 /
  6252 / 4684 / 8824 / 2439 computation (their RESULTS enter Schedule D as inputs), Form 8815 computation (its line
  14 enters Schedule B line 3), the 28% Rate Gain Worksheet, the Unrecaptured Section 1250 Gain Worksheet and the
  Schedule D Tax Worksheet (lines 18 and 19 are inputs; the tax worksheet is only named), Form 8949 Exception 2
  (summary statements, code M), QOF rows (codes Y, Z and 2026's F), code P (1040-NR partnership-interest sellers).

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
                                         #   (or with holding_period_start)
    reported_term?,                      # 1099-B box 2 / 1099-DA box 6 as printed: "short" | "long" | "ordinary"
                                         #   (ordinary only with a code O); differing from `term` or from
                                         #   holding_period_start's term -> code T; differing from the dates with
                                         #   neither given -> REFUSED (see Routing)
    holding_period_start?,               # "YYYY-MM-DD", on or before date_acquired: a tacked holding period (Pub 550:
                                         #   wash sale, gift with the donor's basis, nontaxable trade, stock dividend
                                         #   or spin-off, stock rights, QSB rollover); the term counts from it, column
                                         #   (b) still prints date_acquired; not on VARIOUS / INHERITED. For a wash
                                         #   sale: date_acquired moved back by the days the OLD shares were held
                                         #   ("includes the period you held the old stock"), not the old purchase
                                         #   date (the days between the sale and the repurchase do not count)
    holding_period_basis?,               # REQUIRED with holding_period_start (and only with it): why; the confirm
                                         #   quotes the Pub 550 rule it names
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
long; counting a year from Mar 1 ends on Feb 29, which says short). A tacked holding period counts from
`holding_period_start` by the same rules (a confirm quotes Pub 550's rule for the case `holding_period_basis` names,
or asks for the rule when it names none). A `reported_term` short/long that differs from the term the caller states
(`term`, or `holding_period_start`'s) adds code T with -0- on the correct Part; one that differs from the dates when
the caller states neither is REFUSED, naming both ways out (`holding_period_start` when box 2 says long, `term` with
code T when box 2 is wrong); INHERITED is long-term by rule, so its box 2 "short" takes code T. Box: 1099-B with
basis reported A/D, not reported B/E, not on a 1099-B C/F; TY2025+: 1099-DA with basis reported G/J, not reported
H/K, a digital asset on neither I/L (a digital asset on a 1099-B follows the face's 1099-B boxes, with a confirm).
Rows per page and the boxes come from the year's f8949 pack (14 / A-F in 2023-2024, 11 / A-L in 2025-2026). Column
(f) lists every code, alphabetical; column (g) is the net of the amounts. Exception 1 is a per-lot choice (i1040sd:
line 1a may hold "the aggregate totals from any transactions" meeting it): the call's `exception_1` sets the
default and a lot's own
`exception_1` overrides it; a term whose eligible lots are split between line 1a / 8a and Form 8949 gets a confirm
("Exception 1 split (<term>-term): ..."), since the face's line 1a / 8a speaks of "all" of them. From TY2025 a
basis-reported 1099-DA lot with no code qualifies too (box G / J); a box G / J lot acquired before 2026, on VARIOUS
dates or INHERITED gets a confirm that its Form 1099-DA box 2 is really checked.

Column (g) per code, as the year's table prints it: C and T -0-; D negative or -0-; E and O either sign; H, Q, R, X
negative; L and S positive (L + S no more than the row's loss after its other adjustments); W positive, or -0- when
no part of the loss is a wash-sale loss (W no more than the row's loss after its other adjustments); N brings column
(h) to exactly 0; B is -0- on box B/E/H/K, the worksheet amount (either sign) on box A/D/G/J, refused on box
C/F/I/L (no statement to correct). The printed g of a coded row may differ from g rounded alone (the rounding
residue, see Conventions); the row's confirm names both values.

Result: `year`; `rows_per_page`; `pages` (each a Part I or II page: `part`, `box`, `page_of_box`, `pages_of_box`,
`form_key`, `transaction_ids`, `codes`, `totals {d, e, g, h}`), every Part I page (face box order, then page) before
every Part II page; `copies` (fill-ready: `form_key` "f8949", "f8949_2", ..., `short_term_box`, `long_term_box`,
`lines` (the checked box, each row with columns f and g only when the row has a code, line 2 with g only when a row
on the page has one), `independent`; copy *n* holds the *n*-th short-term page and the *n*-th long-term page; no name
or SSN: the caller adds them); `exception_1_ids` (input order); `transactions` (per id: `term`, `route` "form_8949" |
"1a" | "8a", `box`, `form_key`, `row`, `codes`, `columns`); `schedule_d_input` (`form_8949_pages`, each with a unique
`source` such as "Form 8949 (2025) f8949, Part I, box A, page 1 of 2", and `direct`, whose `d` and `e` are whole
dollars already rounded once from the cents sums; every entry carries `"year": <year>`: the exact arguments
`schedule_d` takes, which it refuses on another year's return); `confirm`, `inputs` (each transaction echoes
`holding_period_start` and `holding_period_basis`), `work`, citations (2026 also cites irs-dft/i8949--dft.pdf as
"titled 2025, Oct 15, 2025").

REFUSED: missing or null basis (every such id in one refusal); negative basis; an amount string that is not
well-formed; a repeated `id`; two rows equal in description, both dates, term, proceeds, basis, reporting and
adjustments without `allow_identical` on both (a re-imported statement; a VARIOUS block split into a Part I and a
Part II row with equal amounts is not one); a sale outside `year`; an acquisition after the sale; negative proceeds;
1099-DA before TY2025; an unknown code for the year or a multi-letter code entry; codes M (Exception 2 summary
rows), P (1040-NR partnership-interest seller), Y and Z (QOF rows) and, in 2026, F (QOF end of deferral) as outside
the op; a code amount against the column (g) rules above (among them a negative W, or W above the row's loss); N
that leaves column (h) nonzero; T on a "none" row, or T while `reported_term` agrees with the true term;
`reported_term` on a "none" row; `reported_term: "ordinary"` without code O; a short/long `reported_term` that contradicts the dates with
neither `term` nor `holding_period_start`; VARIOUS without `term`; INHERITED with `term: short`; a `term` that
contradicts concrete dates, or `holding_period_start`'s term; `holding_period_start` after `date_acquired`, not
written YYYY-MM-DD, without a non-blank `holding_period_basis`, or on a VARIOUS / INHERITED row;
`holding_period_basis` without `holding_period_start`; the three leap-day sales without `term`; a lot's
`exception_1: true` on a lot that is not box A/D/G/J or has a code; `basis_reported_to_irs` missing with a 1099-B /
1099-DA, or true with "none"; an unknown transaction key; no f8949 pack or code table for the year.

## Op `schedule_d`

```
calc schedule_d {
  year, filing_status,
  qof_disposed,                          # REQUIRED: the header QOF question is never guessed
  form_8949_pages?: [{box, d, e, g?, h, transaction_ids?, source?, codes?, distinct?, year?}
                     | {box, totals: {d, e, g, h}, part?, page_of_box?, pages_of_box?, form_key?,
                        transaction_ids?, source?, codes?, distinct?, year?}],            # each page's line 2 totals
  direct?: {"1a": {d, e, h?, transaction_ids? | source, distinct?, year?}, "8a": {...}}, # Exception 1 totals
                                         # year: the tax year form_8949 stamps; another year is REFUSED
  other_forms?: [{line: "4" | "11", form, amount, source, distinct?}],                    # Forms 6252, 4684, 6781, 8824, 4797, 2439
  k1?: [{line: "5" | "12", amount, source, distinct?}],
  capital_gain_distributions?: [{amount, source, unrecaptured_1250?, section_1202?, collectibles_28?, distinct?}],  # 1099-DIV 2a-2d
  carryover?: {short_term, long_term, source}                                             # last year's worksheet lines 8 and 13
             | <last year's carryover_to_next_year, as returned>,                        # its to_year must be `year`
  rate_28_gain?, unrecaptured_1250_gain?,                                                 # lines 18 and 19, from their worksheets
  form_4952_filed?, has_qualified_dividends?,                                             # lines 20 and 22 when reached
                                         # form_4952_filed: line 20 with 18 and 19 both zero or blank; line 22 Yes
  taxable_income_before_capital_loss?,                                                    # next year's carryover worksheet
  nonresident_alien? = false                                                              # true -> REFUSED (Form 1040-NR)
}
```

Rows: 1b = boxes A + G, 2 = B + H, 3 = C + I, 8b = D + J, 9 = E + K, 10 = F + L (2023-2024: A-F only). A page comes
flat (`g` blank = 0) or in `form_8949`'s `totals {}` shape, never both. Each page must satisfy `h = d - e + g` and
carry no cents: this op takes Form 8949 pages kept in whole dollars, each row rounded as `form_8949` builds them (its
convention; the IRS also allows a Form 8949 kept in cents). A page or a `direct` total stamped with a `year` other
than the call's is refused. `direct` has no column g; an `h` given there is checked against `d - e`, never
trusted. Line 7 = 1a-5 (h) less line 6; line 15 = 8a-13 (h) less line 14; 16 = 7 + 15; line 21 = the smaller of
the loss and $3,000 ($1,500 married filing separately), entered positive; the Form 1040 capital gain line = 16 when
a gain, -21 when a loss, 0 when zero. Lines 7, 15 and 16 are always filled (zero included); column g only
when nonzero; lines 18 and 19 only when above 0. Lines 17-22 follow the printed skip paths. Line 20 is No when line
18 or 19 is above 0, whatever Form 4952 says; only with both zero or blank does it need `form_4952_filed`. A line 20
No only because Form 4952 is filed names the Schedule D Tax Worksheet with a confirm that its heading needs an amount
on Form 4952 line 4g. Line 22 Yes with `form_4952_filed: true` also names the Schedule D Tax Worksheet
(`tax_with_preferential_rates` null, the same line 4g confirm and the "no calc op computes it" confirm quoting the
whole heading); line 22 Yes without a `form_4952_filed` answer stays with the Qualified Dividends and Capital Gain Tax
Worksheet, with a confirm quoting the heading's Form 4952 clause; `false` changes nothing.

Carryover to next year: `calc.capital_loss_limitation` works the Capital Loss Carryover Worksheet (lines 1-13) for
every year in `calc._CAPITAL_LOSS_VERIFIED_REVISIONS`, 2022-2026. The worksheet that carries a TY2025 loss into
TY2026 was read only on the 2026 DRAFT instructions (irs-dft/i1040sd--dft.pdf, Dec 2, 2026), whose lines 1-13 read
word for word as the 2025 worksheet; the citation says so and asks for a re-check against the final. TY2026 into
TY2027 uses the same worksheet (the 2027 instructions are not published). The basis and the confirms follow calc's
tables, not a typed year: a next year in `calc._CAPITAL_LOSS_DRAFT_ONLY` gets a DRAFT confirm and basis ("which were
read only on the IRS DRAFT at <url>, dated <date>: not final"), a next year not in
`calc._CAPITAL_LOSS_VERIFIED_REVISIONS` a "which are not posted" confirm and basis (2026 into 2027), and any other a
basis "read on the final revision, i1040sd--<Y+1>.pdf" and no confirm. Without `taxable_income_before_capital_loss`
the carryover is `None` with a confirm; line 16 not a loss gives 0 / 0. The result's `carryover_to_next_year` goes
back in as next year's `carryover` as it came back: its keys must be the result's own, its `to_year` must be the
call's year, and `sources["6"]` / `sources["14"]` read "calc schedule_d carryover_to_next_year from TY<year-1>:
<its basis>".

`schedule_d_required` is false only on Form 1040's Exception 1 (capital gain distributions only, no box 2b-2d
amount, no carryover, no QOF); a `rate_28_gain` or `unrecaptured_1250_gain` above 0 rules it out, with a confirm that
with distributions alone it can only come from a box 2b-2d amount. The Exception 1 confirm names the "Schedule D not
required" box where the year's Form 1040 prints it, read off the f1040 pack: on the capital gain line itself in
2023-2024 (fill_form key `7.not_required`), on line 7b beside it from 2025 (`7b.schedule_d_not_required`).

Result: `lines`, `independent`, `destinations` (`f1040.capital_gain`), `net_short_term`, `net_long_term`,
`net_capital`, `deduction`, `tax_computation` (`worksheet`: "qualified_dividends_and_capital_gain" |
"schedule_d_tax_worksheet" | null, the `tax_with_preferential_rates` arguments it implies, and `reason`),
`carryover_to_next_year` (`to_year`, `short_term`, `long_term`, `taxable_income_before_capital_loss`,
`taxable_income`, `loss_absorbed`, `worksheet_lines`, `basis`), `sources` (per line, the ids it adds),
`schedule_d_required`, `confirm`, `inputs`, `work`, `citation`, `citations`.

REFUSED: `qof_disposed` missing or not a boolean; `qof_disposed` true with no Form 8949 page (the face: "If 'Yes,'
attach Form 8949"); `nonresident_alien` true; a year outside TY2023-2026; nothing passed; a box not on the year's form
(G-L before TY2025) or a `part` that does not match the box; a page in both shapes, with d / e / h missing, negative
d or e, `h != d - e + g`, or a total with cents (the op's whole-dollar convention); a page or `direct` total whose
`year` is not the call's; `direct` with a key other than 1a / 8a, a column g, no provenance, negative d or e, or an
`h` that is not `d - e`; the same transaction id twice across pages and `direct` (double counting); the same
non-empty source with the same amounts on two entries without ids bound for the same place (a page's box, line 1a /
8a, an other form's or K-1's line 4, 5, 11 or 12, line 13), unless every copy carries `distinct: true` (a
re-imported statement; one K-1 with equal amounts on lines 5 and 12 is two entries); an amount string that is not
well-formed (a `"NaN"` or `"Infinity"` string is refused as not finite); an `other_forms` line other than 4 / 11, a
form the line does not print, or a negative amount from a gain-only form (6252, 4797, 2439); a `k1` line other than
5 / 12; a missing source; a negative box 2a, or a box 2b / 2c / 2d below 0 or above 2a; a negative carryover, or a
nonzero one with no source; a `carryover_to_next_year` passed as `carryover` whose `to_year` is not the call's
year, with keys it does not have, or without `short_term` / `long_term`; a negative `rate_28_gain` /
`unrecaptured_1250_gain`; line 17 Yes with a known source of line 18 / 19 (a Part II
page with code C or Q, a 1099-DIV box 2b / 2c / 2d amount) **or a possible one** (line 11 Form 2439 / 4684 / 4797 /
6252 / 6781 / 8824, a line 12 Schedule K-1) and the value not given (pass 0 when the worksheet gives none); line 20
reached with lines 18 and 19 both zero or blank and no `form_4952_filed`; line 22 reached without
`has_qualified_dividends`.

## Op `schedule_b`

```
calc schedule_b {
  year, filing_status?,
  interest?: [{payer, amount, source, seller_financed?, buyer_identified?, allow_identical?}],
  interest_adjustments?: [{kind: "nominee" | "accrued_interest" | "oid" | "abp"
                                | "savings_bond_previously_reported" | "frozen_deposits",       # the last two: Pub 550
                            amount, payer?, source?}],                                  # payer REQUIRED for oid and abp; 0 is REFUSED
  excludable_savings_bond_interest?,     # Form 8815 line 14 -> line 3: a number or {amount, source}
  tax_exempt_interest?: [{payer?, amount, source, allow_identical?}],                     # 1099-INT box 8, 1099-OID box 2, 1099-DIV box 12
  tax_exempt_adjustments?: [{kind: "bond_premium" | "acquisition_premium", amount, source?}],
  dividends?: [{payer, amount, qualified?, source, allow_identical?}],                    # 1099-DIV box 1a (1b)
  dividend_adjustments?: [{kind: "nominee", amount, qualified, payer?, source?}],         # qualified REQUIRED (0 when none)
  foreign_accounts,                      # REQUIRED {has_interest_or_signature_authority, fincen_114_required?, countries?}
  foreign_trust                          # REQUIRED (line 8)
}
```

Layout: seller-financed mortgage interest first; when there are adjustments, a "Subtotal" row and one row per kind
("Nominee Distribution", "Accrued Interest", "OID Adjustment", "ABP Adjustment", then Pub 550's "U.S. Savings Bond
Interest Previously Reported" and "Frozen Deposits") under the last entry, subtracted (negative); each kind is the
total of that kind, added with cents and rounded once. The two Pub 550 kinds match no bullet of the instructions'
who-must-file list, but Pub 550 lays them out on Schedule B, so they make `schedule_b_required` true with a reason
that says so (not a bullet), plus a confirm and a Pub 550 citation each. An adjustment of exactly 0 is refused.
An adjustment that names a `payer` must name one listed on line 1 / line 5 and cannot exceed that payer's amount;
OID and ABP belong to one bond ("no reduction ... is permitted on Schedule B for the bond"), so they must name their
payer, and an ABP Adjustment above that payer's interest is refused with Pub 550's "Bond premium amortization more
than interest" rule (the excess is an itemized deduction). When the subtractions fit the interest (or dividends)
listed with cents but their rows, each kind rounded once, come to more than the "Subtotal" (whose payer rows are
rounded each), the largest row is reduced by the excess (then the next largest) so line 2 / 6 is 0, with a confirm.
When the rows do not fit (14 interest, 15 dividend rows on every 2023-2026 face, read off the pack), the last payer
row that fits reads "See attached statement" with the statement's total, and `statements` lists the rest in the line
1 / line 5 format, headed with the [NAME] and [SSN] placeholders. Line 2 = the rows as entered (subtotal less
adjustments), 4 = 2 - 3, 6 the same for dividends. Tax-exempt interest never enters Schedule B: its net goes to Form
1040 line 2a. Qualified dividends are box 1b less the qualified part of any nominee subtraction (Pub 550), added
with cents and rounded once, and entered as line 6 when only rounding puts them above it (rows rounded each, the
qualified total rounded once), with a confirm; a dividend row without `qualified` reads 0, with a confirm naming the
payer. Line 3 above line 2 only because the line 1 rows are rounded each (two rows of 100.49 give line 2 200; an
exclusion of 200.98 rounds to 201) is entered as line 2 (line 4 = 0), with a confirm. A cached blank that cannot be
measured gets its own confirm (the error named; verify_form's clipping check measures after `fill_form`), not the
"not cached" one. Part III: "over $1,500" is tested on line 4 and on line 6 separately; both members of each
answered yes / no group are given (True / False); with 7a Yes and FinCEN No, any countries given stay off 7b, with a
confirm. 7b's countries fill its two write-in lines (`7b`, `7b.continued`) and the rest go to a statement; the fit
is measured as `fill_form` measures (taxfill_core.textfit) on the year's pinned blank when it is cached (the 2026
widgets print at 9 pt against 8 pt in 2023-2025, so fewer countries fit), and when it is not, every country goes on
7b's first line with a confirm. A payer name too wide for its box is a confirm, not a refusal.

Result: `lines`, `independent`, `statements` (`line` "1" | "5" | "7b", `face_row`, `title`, `rows` [{`text`,
`amount`, `source`}], `total`, `text`), `destinations` (`f1040.taxable_interest` = 4, `f1040.ordinary_dividends` =
6, `f1040.tax_exempt_interest`, `f1040.qualified_dividends`), the same four as `taxable_interest`,
`ordinary_dividends`, `tax_exempt_interest`, `qualified_dividends`; `schedule_b_required` and `schedule_b_reasons`
(the instructions' bullets, verbatim, with the figures); `part_iii_required`; `rows_per_part` {interest, dividends};
`sources` (per line and destination); `confirm`, `inputs` (everything given, with each adjustment's `source` and
line 3 as `{amount, source}` with its cents: `schedule_b(**inputs)` replays the call), `work`, citations. TY2026
(face and instructions final, knowledge pack planning-only) fills and verifies only with `rehearsal=True`.

REFUSED: `foreign_accounts` or `foreign_trust` missing, or 7a's first answer missing (Part III is never guessed);
7a "Yes" without the FinCEN answer; FinCEN "Yes" without a country; FinCEN "Yes", or countries, with 7a "No" (a
contradiction); seller-financed interest without `buyer_identified: true`; line 3 above line 2 both rounded and
with cents (a whole-dollar 201 against two rows of 100.49, 200.98 with cents), line 3 on a separate return, or line 3
without `filing_status`; a negative amount where the instructions give none; an adjustment of 0; an interest or
dividend row with no payer, or any row with no source (a tax-exempt row may omit its payer); an OID or ABP adjustment
naming no payer; subtractions larger than the interest or dividends listed with cents (an excess from rounding alone
is capped, with a confirm); an adjustment naming a payer not on line 1 / 5, or more than that payer's amount (an ABP
Adjustment above its payer's interest quotes Pub 550); for dividends, a nominee whose qualified part is above the
payer's qualified dividends, or whose non-qualified part (amount less qualified) is above the payer's non-qualified
dividends (box 1a less 1b), per named payer and, for rows naming none, on the totals; two rows identical in payer,
amount and source (dividends: and qualified) without `allow_identical` on both; a dividend nominee subtraction
without its `qualified` part, or with one above its amount or above the qualified dividends listed; a row's
qualified above its ordinary dividends; amortized tax-exempt premium above the tax-exempt interest; a year outside
TY2023-2026. A malformed amount (not well-formed, a bool, NaN or an infinity) is a plain `ValueError`.

Not refused: qualified dividends above line 6 by rounding alone. Three fully qualified rows of 100.49 give line 6
300 and qualified dividends 301.47 rounded to 301 (the rows round each, the qualified total once): the qualified
dividends are entered as 300, line 6, with a confirm (item 21).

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
| `<sd>.21 == min(-<sd>.16, 3000; 1500 if married filing separately)` (no Form 1040, or no single status checked) | PASS when min(loss, 1,500) == min(loss, 3,000) == line 21 (a loss of 1,500 or less); SKIPPED when line 21 equals one of the two; FAIL otherwise (a value between them included) |
| `<sd>.21 == 0 when <sd>.16 >= 0` | PASS / FAIL (line 21 filled on a gain or zero) |
| `<f8949_key>.<part>.box` | FAIL: a part with amounts and no box, two boxes ("Check only one box"), or a box the face does not print on that part |
| `<f8949_key>.tax_year == <sd or f1040>.tax_year`; `Form 8949 items of one tax year` (several years, no reference form) | FAIL; the page is not counted |
| `<dup>.<part> != <first>.<part>` | SKIPPED with a caution: the part repeats another (same part, box and rows), which may be a statement attached twice; CONFIRM at review that the sales are separate. The page IS counted toward its Schedule D row, so a re-import Schedule D counted once FAILs that row |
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
re-paginated or re-ordered re-import (only a repeated page is named, with a caution; `form_8949`'s identical-row
refusal and the Schedule D row sums cover the rest). Identity: an SSN line (`identifying_number`, or any line a pack
in the filing formats as an SSN) compares by its 9 digits when every value is 9 digits once spaces and hyphens are
dropped, so `999-88-1234` on Schedule D matches `999881234` on Form 8949 (the PASS detail says "compared as SSN
digits"); other identity lines compare as written.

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
The call default `exception_1` stays true; T5-T14 opt out one by one, so the result carries the "Exception 1 split
(short-term): T1, T2, T16 on Schedule D line 1a, while T5, ..., T14, also eligible ..." confirm. Every
`schedule_d_input` entry carries `"year": 2025`.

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

Form 8949: T17 re-imported under a new id; a basis of `null`; an amount `"1.234,56"`; a sale dated 2024 on a 2025
call; a box 2 "long" on a lot held exactly one year with neither `term` nor `holding_period_start`; acquired after
sold;
a 1099-DA lot on a 2024 call; W 150 on a 100 loss; W -5; an unknown code; codes M, P, Y, Z (and F on a 2026 call);
negative proceeds; VARIOUS without `term`; INHERITED with `term: short`; acquired 2024-02-29, sold 2025-02-28 or
2025-03-01 without `term`; acquired 2023-02-28, sold 2024-02-29 without `term`; `exception_1: true` on a box B lot.
Schedule B: no foreign-account answer; FinCEN Yes with 7a No; Form 8815 exclusion on a separate return or without a
filing status; seller-financed interest without `buyer_identified`; a dividend nominee subtraction without
`qualified`; a row without a source; two identical rows without `allow_identical`; bond premium above the
tax-exempt interest; an OID Adjustment naming no payer; a nominee split that leaves qualified dividends above
ordinary ones. Schedule D: a TY2024 `form_8949` page on a TY2025 call; a TY2024 `carryover_to_next_year` on a TY2026
call; no `qof_disposed`; `qof_disposed: true` with only line 1a; transaction T1 both on an
8949 page and in `direct["1a"]`; the same source and amounts on two pages without `distinct`; `direct["1a"]` with an
`h` that is not `d - e`, or with a `g`; `nonresident_alien: true`; a negative Form 4797 gain on line 11; a line 11
Form 4797 gain with lines 15 and 16 both gains and no `unrecaptured_1250_gain`; S3 without `has_qualified_dividends`.

Accepted (not anomalies): code W with -0- in column (g) (with a confirm); acquired 2023-02-28, sold 2024-02-29 with
`term: long`; two identical rows with `allow_identical` on both; two pages with the same source and amounts with
`distinct: true` on both; `rate_28_gain: 0` and `unrecaptured_1250_gain: 0`; a wash-sale replacement bought
2025-03-20, sold 2025-11-14, box 2 long, with `holding_period_start` (Part II, no code T); a VARIOUS block split into
equal Part I and Part II rows; one Schedule K-1 with equal amounts on lines 5 and 12; last year's
`carryover_to_next_year` passed straight back as `carryover`; two identical Form 8949 pages from 22 confirmed
identical lots (verify_filing counts both, with a caution).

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
    page attached twice (changed by item 37: now SKIPPED with a caution, and counted) and a second Form 1040. A
    nonzero Schedule D row with no Form 8949 is SKIPPED with a caution (the contract named only the reverse case).
    The relation strings are tabled above. Line 21 with no filing status: changed by item 38.

Review fixes (2026-12-17). The adversarial review, the blind cross-checks and the end-to-end run found the items
below; the lead decided each, and each has a regression test named for what it pins. IRS text is quoted from the
official PDFs, with the line numbers of their text extracts (`irs-prior_p550--2025.txt` is irs-prior/p550--2025.pdf,
and so on; `sd2025.txt` is the 2025 Schedule D face).

13. **Form 8949: tacked holding periods, and a box 2 that disagrees with the dates (F8949-1).** Column (b) is "the
    date you acquired the property", but Pub 550 (2025), Holding Period, starts some holding periods earlier: "Wash
    sales. Your holding period for substantially identical stock or securities you acquire in a wash sale includes
    the period you held the old stock or securities" (irs-prior_p550--2025.txt:6052-6054; also :6321-6323), and
    likewise a gift with the donor's basis (:6017-6023; digital assets :6038-6045), a nontaxable trade (:6010-6015),
    a nontaxable stock dividend or spin-off (:6022-6029), nontaxable stock rights (:6031-6035) and a qualified small
    business stock rollover (:6056-6060). New `holding_period_start` / `holding_period_basis`: the term counts from
    the start, column (b) keeps `date_acquired`, and a confirm quotes the rule the basis names. Code T is for a box 2
    that "is incorrect" ("the type of gain (or loss) shown in box 2 on Form 1099-B or box 6 on Form 1099-DA is
    incorrect": "Report the transaction on the correct part of Form 8949", irs-prior_i8949--2025.txt:656-660), so a
    box 2 that disagrees with the dates is no longer taken as wrong: with neither `term` nor `holding_period_start`
    it is REFUSED, naming both ways out. The exactly-one-year lot the broker calls long (E4) now passes `term:
    "short"` and takes code T as before; a wash-sale replacement with `holding_period_start` lands in Part II with
    no code T.
14. **Form 8949: column (g) takes the rounding residue on every coded row (F8949-2).** "If you do round to whole
    dollars, round all amounts" (irs-prior_i8949--2025.txt:191-192) and column (h) is "Subtract column (e) from
    column (d) and combine the result with column (g)" (the 2025 face): with each column rounded alone a wholly
    disallowed wash sale printed h +1 or -1, and code L on a Form 1099-K row must give "the amount of the adjustment
    that will result in $0 as the gain or loss in column (h)". Now an exact h of 0 prints 0 on any coded row (not
    only N), a printed h of the wrong sign, or nonzero for an exact h that rounds to 0, prints the exact h rounded,
    and each such row gets a confirm naming both g values.
15. **Form 8949: an Exception 1 split gets a confirm (F8949-3).** The face's line 1a reads "Totals for all
    short-term transactions reported on Form 1099-B or Form 1099-DA for which basis was reported to the IRS and for
    which you have no adjustments (see instructions). However, if you choose to report all these transactions on
    Form 8949, leave this line blank and go to line 1b" (sd2025.txt:22-27; 8a :47-52), while the instructions let
    you report there "the aggregate totals from any transactions (except sales of collectibles)"
    (irs-prior_i1040sd--2025.txt:839-843). A term whose eligible lots are split between the two now carries a
    confirm naming both sets and saying the split rests on the instructions' wording; S2 itself carries it.
16. **Form 8949: the box G / J covered-security confirm covers VARIOUS and INHERITED lots (F8949-4).** The
    instructions list "A digital asset acquired after 2025" among covered securities
    (irs-prior_i8949--2025.txt:482). A VARIOUS block can hold lots bought before 2026, and an INHERITED lot's column
    (b) does not show the decedent's acquisition, so both now get the confirm the dated lots got.
17. **Form 8949: the duplicate key includes the term (F8949-5).** "You may report the sale on one row and enter
    'VARIOUS' in column (b). However, you must still report the short-term gain (or loss) on the sale on Part I and
    the long-term gain (or loss) on Part II" (irs-prior_i8949--2025.txt:403-405). The two rows of such a split can
    carry equal amounts; they were refused as a re-import and are now accepted.
18. **Strict amount strings, in all three ops (SB-9).** "1,23.00" was read as 123 and "1.234,56" as 1.23456: the
    old parser dropped every comma. No IRS rule says how an input string is read; the statements print dollars and
    cents ("To round, drop cent amounts under 50 cents and increase cent amounts over 49 cents to the next dollar",
    irs-prior_i8949--2025.txt:192-194), so a string must now be digits with optional comma thousands groups and a
    dot before the cents (Conventions), and anything else is refused with the field and the value named.
19. **Every `schedule_d_input` entry carries its year; `schedule_d` refuses another year's (e2e).** "File Form 8949
    with the Schedule D for the return you are filing" (irs-prior_i8949--2025.txt:37). A TY2024 page passed to a
    TY2025 Schedule D was accepted and caught only by `verify_filing`'s tax_year check on paper; `form_8949` now
    stamps `"year"` on every page and line 1a / 8a total, and `schedule_d` refuses one from another year.
20. **Schedule B: a nominee split may not leave qualified dividends above ordinary ones (SB-1).** Pub 550 (2025):
    "The amount in Form 1099-DIV, box 1b is already included in box 1a. ... Do not include any of the following on
    Form 1040 or 1040-SR, line 3a. • Qualified dividends you received as a nominee" (irs-prior_p550--2025.txt:
    2541-2548; 2024 :2591-2595; 2023 :2448-2453). A nominee whose non-qualified part (amount less qualified) is
    above the payer's non-qualified dividends is now refused, per named payer and, for rows naming none, on the
    totals; the qualified-part refusals quote the same text.
21. **Schedule B: qualified dividends capped at line 6 when rounding alone puts them above (SB-2).** Same Pub 550
    sentence: box 1b is part of box 1a. Rows rounded each against a qualified total rounded once made Form 1040
    line 3a $1 above line 3b in about one return in eight with two fully qualified Forms 1099-DIV (100.30 and
    1,500.30: line 6 1,600, qualified 1,600.60 -> 1,601). The qualified dividends are now entered as line 6, with a
    confirm; the "Not refused" example above follows.
22. **Schedule B: excesses that come only from rounding are capped (SB-3).** "If you have to add two or more amounts
    to figure the amount to enter on a line, include cents when adding the amounts and round off only the total"
    (Rounding Off to Whole Dollars; irs-prior_i1040sd--2025.txt:776-780 prints the same words). Line 3 above line 2,
    and subtractions above the subtotal, are refused only when they are above with cents too; when only the rounding
    puts them above, line 3 is entered as line 2 and the largest subtraction row is reduced (then the next largest),
    each with a confirm.
23. **Schedule B: OID and ABP name their payer; an ABP above its payer's interest is refused (SB-4).** The
    instructions tie both to one bond ("no reduction ... is permitted on Schedule B for the bond",
    irs-prior_i1040sb--2025.txt:91-93), and Pub 550 (2025): "Bond premium amortization more than interest. If the
    amount of your bond premium amortization for an accrual period is more than the qualified stated interest for
    the period, you can include the difference in Other Itemized Deductions on Schedule A (Form 1040)"
    (irs-prior_p550--2025.txt:3789-3792). An unnamed ABP could exceed its bond's interest and silently reduce other
    payers'; now an OID or ABP without a payer is refused, and an ABP above the payer's interest is refused with that
    rule.
24. **Schedule B: Pub 550's "U.S. Savings Bond Interest Previously Reported" and "Frozen Deposits" (SB-5).** Pub 550
    (2025): "Below the subtotal, enter 'U.S. Savings Bond Interest Previously Reported' and enter amounts previously
    reported or interest accrued before you received the bond" (irs-prior_p550--2025.txt:1936-1946) and "Below this
    subtotal, enter 'Frozen Deposits' and show the amount of interest that you are excluding" (:2035-2049; 2023 and
    2024 print both). New kinds `savings_bond_previously_reported` and `frozen_deposits`, laid out after the
    instructions' four, each with a confirm and a Pub 550 citation and no who-must-file bullet (the instructions
    list none for them). Pub 550's Example 1 (413.60 less 406.40) gives Subtotal 414, -406, line 2 8.
25. **Schedule B: an adjustment of 0 is refused (SB-6).** A 0 row prints nothing true and added a who-must-file
    reason such as "You are reporting original issue discount (OID) of less than the amount shown on Form 1099-OID"
    (irs-prior_i1040sb--2025.txt:24-25) that was false. Leave the entry out.
26. **Schedule B: a cached blank that cannot be measured is told apart from one not cached (SB-7).** No IRS text: a
    tool diagnostic. The width confirm now names the error and leaves the measuring to `verify_form`'s clipping check
    after `fill_form`, instead of advising `fetch_blank` for a blank already cached.
27. **Schedule B: `inputs` echo everything given (SB-8).** No IRS text: provenance. Line 3 was echoed as the rounded
    number without its source, and `buyer_identified` and `allow_identical` were dropped; `inputs` now carry them,
    each adjustment's `source`, and line 3 as `{amount, source}` with its cents, so `schedule_b(**inputs)` replays
    the call.
28. **Schedule B: a tax-exempt row may omit its payer (blind cross-check).** "List each payer's name and the amount.
    Don't report on line 1 any tax-exempt interest" (irs-prior_i1040sb--2025.txt:18-19): the payer name is asked for
    the rows listed on line 1, and tax-exempt interest never prints on Schedule B. Its `source` is still required.
29. **Schedule D: line 22 Yes with Form 4952 filed names the Schedule D Tax Worksheet (SD-1).** Its heading:
    "Complete this worksheet only if line 18 or line 19 of Schedule D is more than zero and lines 15 and 16 of
    Schedule D are gains or if you file Form 4952 and you have an amount on line 4g, even if you don't need to file
    Schedule D. Otherwise, complete the Qualified Dividends and Capital Gain Tax Worksheet"
    (irs-prior_i1040sd--2025.txt:1073-1075; 2023 :1076-1078, 2024 :1078-1080, 2026 draft
    irs-dft_i1040sd--dft.txt:1214-1216). Line 22 Yes went to the Qualified Dividends and Capital Gain Tax Worksheet
    even with `form_4952_filed: true`; it now names the Schedule D Tax Worksheet with the line 4g confirm, and
    without a `form_4952_filed` answer it stays with the QDCG worksheet and quotes the clause.
30. **Schedule D: a line 18 or 19 amount rules out "Schedule D not required" (SD-2).** Form 1040 instructions
    (2025), Line 7a, Exception 1, condition 2: "None of the Form(s) 1099-DIV (or substitute statements) have an
    amount in box 2b (unrecaptured section 1250 gain), box 2c (section 1202 gain), or box 2d (collectibles (28%)
    gain)" (irs-prior/i1040gi--2025.pdf). With distributions alone, a `rate_28_gain` or `unrecaptured_1250_gain`
    above 0 can only come from such a box: `schedule_d_required` is now true, with a confirm. The line 20 No reason
    names Form 4952 only when Form 4952 is filed.
31. **Schedule D: the re-import key includes the destination line (SD-3).** The face's "5 Net short-term gain or
    (loss) from partnerships, S corporations, estates, and trusts from Schedule(s) K-1" and "12 Net long-term gain or
    (loss) from partnerships, S corporations, estates, and trusts from Schedule(s) K-1" (sd2025.txt:35, :61) take
    one K-1's two results; equal amounts with one source were refused as a re-import. The key is now (source,
    destination, amounts). Side effect: a source-only Form 8949 page and a source-only line 1a / 8a total with the
    same source and amounts are no longer refused (transaction ids still are).
32. **Schedule D: line 20 is No without Form 4952 when line 18 or 19 is above 0 (SD-4).** The face: "20 Are lines
    18 and 19 both zero or blank and you are not filing Form 4952? ... No. Complete the Schedule D Tax Worksheet in
    the instructions" (sd2025.txt:91-95). The answer was refused without `form_4952_filed` even when it could not
    change it.
33. **Schedule D: the "Schedule D not required" box is named where each year prints it (SD-5).** 2023-2024: "7
    Capital gain or (loss). Attach Schedule D if required. If not required, check here" (irstxt/f1040_2023.txt:65,
    f1040_2024.txt:67); 2025-2026: "7a Capital gain or (loss). Attach Schedule D if required" / "b Check if: Schedule
    D not required" (irstxt/f1040_2025.txt:77-78, f1040_2026.txt:81-82). The confirm said line 7a in 2025-2026; it
    now reads the box's line and fill_form key off the year's f1040 pack.
34. **Schedule D: the cents refusal is this op's convention, not an IRS rule (SD-6).** "You can round off cents to
    whole dollars on Form 8949. If you do round to whole dollars, round all amounts" (irs-prior_i8949--2025.txt:
    191-192; 2023 :167-168, 2024 :154-155). The refusal of a page total with cents now says the op takes pages kept
    in whole dollars, as `form_8949` builds them, and that the IRS also allows cents.
35. **Schedule D: the carryover's re-verify confirms follow calc's tables (SD-7).** The worksheet that carries a
    year-Y loss is printed in the Y+1 instructions ("Use this worksheet to figure your capital loss carryovers from
    2025 to 2026 if your 2025 Schedule D, line 21, is a loss", irs-dft_i1040sd--dft.txt:903). A 2026 loss into 2027
    had no confirm once 2026 joined `calc._CAPITAL_LOSS_VERIFIED_REVISIONS`; the confirm and the basis now come from
    `calc._CAPITAL_LOSS_DRAFT_ONLY` (2026: DRAFT) and `_CAPITAL_LOSS_VERIFIED_REVISIONS` (2027: not posted).
36. **Schedule D: last year's `carryover_to_next_year` passes straight back in (e2e).** The face: "6 Short-term
    capital loss carryover. Enter the amount, if any, from line 8 of your Capital Loss Carryover Worksheet in the
    instructions" and "14 Long-term capital loss carryover. Enter the amount, if any, from line 13" (sd2025.txt:36,
    :63). The result's dump was refused and had to be reshaped; it is now taken when its `to_year` is the call's
    year (another year is refused: "wrong year"), and the source names the year and the worksheet basis.
37. **verify_filing: a repeated Form 8949 page is counted, with a caution (V1).** "You and your spouse may list your
    transactions on separate forms or you may combine them. However, you must include on your Schedule D the totals
    from all Forms 8949 for both you and your spouse" (irs-prior_i8949--2025.txt:33-37), and `form_8949` itself lays
    out two identical pages for 22 identical sales confirmed with `allow_identical`, so a correct filing could never
    pass. The repeat is now SKIPPED with a caution to CONFIRM at review and counted; a re-import that Schedule D
    counted once FAILs the Schedule D row instead.
38. **verify_filing: line 21 with no filing status is one of two amounts (V2).** "21 If line 16 is a loss, enter here
    and on Form 1040, 1040-SR, or 1040-NR, line 7a, the smaller of: • The loss on line 16; or • ($3,000), or if
    married filing separately, ($1,500)" (sd2025.txt:98-101). Any value between the two caps was SKIPPED, and a loss
    of 1,500 or less, where both caps give the loss, was SKIPPED too. Now: PASS when both amounts are equal and
    match, SKIPPED when line 21 equals one of them, FAIL otherwise.
39. **verify_filing: an SSN compares by its digits (e2e).** Schedule D's "Your social security number" (sd2025.txt:9)
    and Form 8949's "Social security number or taxpayer identification number" (irs-prior_f8949--2025.txt:9) are the
    same filer's number, but the f8949 and f1040 packs write `999-88-1234` as `999881234` and sched_d / sched_b as
    typed, so one SSN typed the usual way FAILed the identity check. An SSN line now compares by its 9 digits when
    every value is 9 digits once spaces and hyphens are dropped; a different number, 8 or 10 digits or "NRA" still
    differ.
40. **Lead review of the fix round (2026-12-17).** (a) Form 8949: the rounding residue (item 14) no longer goes into a
    column (g) the codes print as -0- ("enter -0- in column (g)": T, C, B on box B/E/H/K, W of -0-) or against a code's
    printed sign ("as a negative number (in parentheses) in column (g)": H, Q, R, X); such a row keeps g rounded on
    its own. (b) Schedule D: a box A / G page and a line 1a total (D / J and 8a) with the same source and amounts are
    the same sales twice again ("Totals for all short-term transactions reported on Form 1099-B for which basis was
    reported to the IRS ... However, if you choose to report all these transactions on Form 8949, leave this line
    blank"), refused unless both say `distinct`. (c) Form 8949: for a wash sale, `holding_period_start` is
    date_acquired moved back by the days the old shares were held (Pub 550: "includes the period you held the old
    stock or securities", irs-prior_p550--2025.txt:6052-6054), and the tacking words match whole words ("exchange-
    traded fund" names no nontaxable exchange). (d) Schedule B: a Pub 550 subtraction makes `schedule_b_required`
    true. (e) Amount strings: the first thousands group cannot start with 0 (`"0,500"`), only ASCII digits, and
    schedule_d words `"NaN"` / `"Infinity"` strings like the other two ops.
