# P1-09b — Schedule B, Schedule D and Form 8949: interface and acceptance cases

Status: interface frozen 2026-12-17 for independent acceptance; implementation on branch `feat/investment-forms`.
Scope: walkthrough finding P1-09's remaining figures ("the Schedule B and D totals" were the agent's own
arithmetic). Three calc ops, one `verify_filing` check family, TY2023-2025 filing-grade, TY2026 rehearsal.
Every name and number below is fictitious.

## Official basis (read 2026-12-17)

| Form | TY2023 | TY2024 | TY2025 | TY2026 |
|---|---|---|---|---|
| Schedule B face | final | final | final | **final** (irs-prior/f1040sb--2026.pdf, sha256 f4b1827b…, pinned) |
| Schedule B instructions | i1040sb--2023 | i1040sb--2024 | i1040sb--2025 | **final** i1040sb--2026 (= irs-pdf/i1040sb.pdf, sha256 cb1efb3d…) |
| Schedule D face | final | final | final | **final** (irs-prior/f1040sd--2026.pdf, sha256 740d5abb…, pinned) |
| Schedule D instructions | i1040sd--2023 | i1040sd--2024 | i1040sd--2025 | **draft only** (irs-dft/i1040sd--dft.pdf, sha256 19edf0b7…; irs-prior/i1040sd--2026.pdf 404) |
| Form 8949 face | final, 14 rows, boxes A-F | final, 14 rows, boxes A-F | final, 11 rows, boxes A-L | **draft only** (irs-dft/f8949--dft.pdf "Created 4/1/26", sha256 891d869c…; irs-prior/f8949--2026.pdf 404; irs-pdf/f8949.pdf is still the 2025 revision, sha256 27451389…) |
| Form 8949 instructions | i8949--2023 | i8949--2024 | i8949--2025 | **draft only** (irs-dft/i8949--dft.pdf, sha256 357c6bc4…; irs-prior/i8949--2026.pdf 404) |

**Form 8949 for TY2026 has no final.** The 2026 f8949 pack stays `source_status: draft`; every TY2026 result is
REHEARSAL / projection-grade (calc stamps `provisional`; `fill_form` and `verify_form` refuse it outside rehearsal).
The 2026 draft face prints the 2025 revision's words with the year changed (no line, box or row moved).

## Conventions shared by the three ops

* Decimal throughout; inputs accept numbers or numeric strings (`"1,234.56"`, `"$1,234.56"`); bools, NaN and
  infinities are refused.
* Whole dollars on every face (IRS rounding: 50 cents or more away from zero). An **entry row** (a Schedule B
  payer row, a Form 8949 transaction row) is rounded on its own; a **total line** adds the rows as entered
  (the face's "Add the amounts ..."). A Schedule D line 1a/8a total (no Form 8949 behind it) adds the lots with
  cents and rounds once, then `h = d - e`.
* Signs: losses and subtractions are negative numbers, except Schedule D **lines 6, 14 and 21**, whose boxes are
  printed inside parentheses: they are entered as positive amounts. Form 1040 line 7a (2023-2024: line 7)
  receives the loss as a negative number.
* Every result carries `lines` (keyed by the pack's own line keys, for `fill_form`), `independent` (the money
  lines, for `verify_form` / `verify_filing`), `destinations` (keyed by `form_lines` role), `confirm` (facts the
  filer must confirm), `inputs`, `work`, `citation`, `citations`. Source ids are carried through, never dropped.
* **Refusal** (a `ValueError` whose message starts `<op> REFUSED:` and gives no number) instead of a guess when
  a fact is missing, ambiguous or outside the op. Unsupported: Form 1040-NR filers, Form 6781 / 4797 / 6252 /
  4684 / 8824 / 2439 computation (their RESULTS enter Schedule D as inputs), Form 8815 computation (its line 14
  enters Schedule B line 3), the Unrecaptured Section 1250 Gain Worksheet and the Schedule D Tax Worksheet,
  Form 8949 Exception 2 (summary statements).

## Op `form_8949`

```
calc form_8949 {
  year,                                  # 2023-2026 (2026: draft pack, rehearsal)
  transactions: [{
    id,                                  # unique caller id (refused if repeated)
    source,                              # provenance, e.g. "Fictional Brokerage 1099-B 2025, acct ..0001, row 7"
    description,                         # column (a)
    date_acquired,                       # "YYYY-MM-DD" | "VARIOUS" | "INHERITED"
    date_sold,                           # "YYYY-MM-DD", inside `year`
    proceeds,                            # column (d), >= 0
    cost_basis,                          # column (e); key REQUIRED; null = unknown -> REFUSED; 0 is accepted (confirm)
    reported_on,                         # "1099-B" | "1099-DA" (TY2025+) | "none"
    basis_reported_to_irs?,              # required with 1099-B / 1099-DA
    term?,                               # "short" | "long"; required with VARIOUS; must agree with concrete dates
    reported_term?,                      # 1099-B box 2 as printed; a mismatch with the true term -> code T
    digital_asset?,                      # with reported_on "none": box I / L (TY2025+) instead of C / F
    adjustments?: [{code, amount}],      # column (f) letter and its column (g) amount, per the year's i8949 table
    allow_identical?                     # the caller confirms a row identical to another is a separate sale
  }],
  exception_1? = true                    # box A/D (TY2025+: also G/J) rows with no code -> Schedule D 1a / 8a
}
```

Routing: term from the dates (more than one year: sold after the anniversary of the acquisition date; Pub 550,
"start counting on the date after the day you acquired the property"); INHERITED is long-term; a Feb 29
acquisition sold within a day of its anniversary needs an explicit `term`. Box: 1099-B with basis reported A/D,
not reported B/E, not on a 1099-B C/F; TY2025+: 1099-DA with basis reported G/J, not reported H/K, a digital
asset on neither I/L. Rows per page and the boxes come from the year's f8949 pack (14 / A-F in 2023-2024, 11 /
A-L in 2025-2026). Column (f) lists every code, alphabetical; column (g) is the net of the amounts.

Result: `rows_per_page`; `pages` (each a Part I or II page: `part`, `box`, `page_of_box`, `pages_of_box`,
`transaction_ids`, `codes`, `totals {d, e, g, h}`); `copies` (fill-ready: `form_key` "f8949", "f8949_2", ...,
`short_term_box`, `long_term_box`, `lines`, `independent`; copy *n* holds the *n*-th short-term page and the
*n*-th long-term page); `exception_1_ids`; `schedule_d_input` (`form_8949_pages` and `direct`, the exact
arguments `schedule_d` takes); `confirm`, `inputs`, `work`, citations.

REFUSED: missing or null basis; a repeated `id`; two rows equal in description, both dates, proceeds, basis,
reporting and adjustments without `allow_identical` on both (a re-imported statement); a sale outside `year`; an
acquisition after the sale; negative proceeds; 1099-DA before TY2025; an unknown code for the year; a code W
amount that is not positive or exceeds the row's loss; VARIOUS without `term`; INHERITED with `term: short`; a
`term` that contradicts concrete dates; the Feb 29 ambiguity without `term`; no f8949 pack for the year.

## Op `schedule_d`

```
calc schedule_d {
  year, filing_status,
  qof_disposed,                          # REQUIRED: the header QOF question is never guessed
  form_8949_pages?: [{box, d, e, g, h, transaction_ids?, source?, codes?}],   # each page's line 2 totals
  direct?: {"1a": {d, e, transaction_ids? | source}, "8a": {...}},            # Exception 1 totals
  other_forms?: [{line: "4" | "11", form, amount, source}],                   # Forms 6252, 4684, 6781, 8824, 4797, 2439
  k1?: [{line: "5" | "12", amount, source}],
  capital_gain_distributions?: [{amount, source, unrecaptured_1250?, section_1202?, collectibles_28?}],  # 1099-DIV 2a-2d
  carryover?: {short_term, long_term, source},                                # last year's worksheet lines 8 and 13
  rate_28_gain?, unrecaptured_1250_gain?,                                     # lines 18 and 19, from their worksheets
  form_4952_filed?, has_qualified_dividends?,                                 # lines 20 and 22 when reached
  taxable_income_before_capital_loss?                                         # next year's carryover worksheet
}
```

Rows: 1b = boxes A + G, 2 = B + H, 3 = C + I, 8b = D + J, 9 = E + K, 10 = F + L (2023-2024: A-F only). Each page
must satisfy `h = d - e + g`. Line 7 = 1a-5 (h) less line 6; line 15 = 8a-13 (h) less line 14; 16 = 7 + 15; line
21 = the smaller of the loss and $3,000 ($1,500 married filing separately), entered positive; Form 1040 line 7a
(7 in 2023-2024) = 16 when a gain, -21 when a loss, 0 when zero. Lines 17-22 follow the printed skip paths.

Result: `lines`, `independent`, `destinations` (`f1040.capital_gain`), `net_capital`, `deduction`,
`tax_computation` (`worksheet`: "qualified_dividends_and_capital_gain" | "schedule_d_tax_worksheet" | null, and
the `tax_with_preferential_rates` arguments it implies), `carryover_to_next_year` (with the taxable income),
`sources` (per line, the ids it adds), `schedule_d_required`, `confirm`, `work`, citations.

REFUSED: `qof_disposed` missing; a box not on the year's form; a page whose `h != d - e + g`; the same
transaction id (or the same source total) twice across pages and `direct` (double counting); lines 18 / 19
needed (lines 15 and 16 both gains and a collectibles / section 1202 / section 1250 source present) but not
given; line 20 or 22 reached without its answer; a negative carryover; a 1040-NR filer.

## Op `schedule_b`

```
calc schedule_b {
  year, filing_status?,
  interest?: [{payer, amount, source, seller_financed?, buyer_identified?}],
  interest_adjustments?: [{kind: "nominee" | "accrued_interest" | "oid" | "abp", amount, payer?, source?}],
  excludable_savings_bond_interest?,     # Form 8815 line 14 -> line 3
  tax_exempt_interest?: [{payer, amount, source}],                            # 1099-INT box 8, 1099-OID box 2, 1099-DIV box 12
  tax_exempt_adjustments?: [{kind: "bond_premium" | "acquisition_premium", amount, source?}],
  dividends?: [{payer, amount, qualified?, source}],                          # 1099-DIV box 1a (1b)
  dividend_adjustments?: [{kind: "nominee", amount, payer?, source?}],
  foreign_accounts,                      # REQUIRED {has_interest_or_signature_authority, fincen_114_required?, countries?}
  foreign_trust                          # REQUIRED (line 8)
}
```

Layout: seller-financed mortgage interest first; when there are adjustments, a "Subtotal" row and one row per
kind ("Nominee Distribution", "Accrued Interest", "OID Adjustment", "ABP Adjustment") under the last entry,
subtracted (negative). When the rows do not fit (14 interest, 15 dividend rows on every 2023-2026 face), the
last payer row that fits reads "See attached statement" with the statement's total, and `statements` lists the
rest in the line 1 / line 5 format. Line 2 = the rows as entered (subtotal less adjustments), 4 = 2 - 3, 6 the
same for dividends. Tax-exempt interest never enters Schedule B: its net goes to Form 1040 line 2a.

Result: `lines`, `independent`, `statements`, `destinations` (`f1040.taxable_interest` = 4,
`f1040.ordinary_dividends` = 6, `f1040.tax_exempt_interest`, `f1040.qualified_dividends`),
`schedule_b_required` and its reasons, `confirm`, `work`, citations.

REFUSED: `foreign_accounts` or `foreign_trust` missing (Part III is never guessed); 7a "Yes" without the FinCEN
answer; FinCEN "Yes" without a country; seller-financed interest without `buyer_identified`; line 3 above
line 2, or line 3 on a separate return; a negative amount where the instructions give none.

## Verification (`verify_filing`)

* Schedule D rows 1b, 2, 3, 8b, 9, 10 (columns d, e, g, h) = the sum over **every** Form 8949 item in the filing
  of its Part I / Part II line 2 totals, by the box checked on that part (any form_key; one page per item). A part
  with amounts and no box is a FAIL; no Schedule D in the filing is SKIPPED with a caution.
* Form 1040 line 7a (7) = Schedule D line 16 when it is a gain, minus line 21 when it is a loss (line 21 read as
  an absolute value), 0 when zero.
* Schedule B 4 = 1040 2b and 6 = 1040 3b (pack `cross_form`, unchanged). Each op's `independent` runs the
  recompute per item.

## Acceptance case S1 — Schedule B, TY2025, single

Interest (rows as entered): First Fictional Bank 1,234.56 -> 1,235; Example Credit Union 89.50 -> 90; Treasury
Direct (fictional, series EE redeemed) 400.00 -> 400; Sample Bank 01-14 at 10.00 each. Adjustments: nominee
200.00 (part of First Fictional Bank's 1099-INT), accrued interest 34.49. Form 8815 line 14: 150. Tax-exempt:
Fictional Muni Fund 1099-INT box 8 300.00 less bond premium 20.00. Dividends: Fictional Index Fund 1,500.75
(qualified 1,200.00); Sample REIT 250.25 (qualified 0); Example Co 99.50 (qualified 99.50). Foreign account:
yes, FinCEN 114 yes, Canada. Foreign trust: no.

| Line | Expected |
|---|---|
| line 1 face | rows 1-10: the first 10 payers (1,235; 90; 400; seven of 10); row 11 "See attached statement" 70; row 12 "Subtotal" 1,865; row 13 "Nominee Distribution" -200; row 14 "Accrued Interest" -34 |
| statement | Sample Bank 08-14, 10 each, total 70 |
| 2 | 1,631 |
| 3 | 150 |
| 4 | 1,481 -> Form 1040 line 2b |
| 5 | 1,501; 250; 100 |
| 6 | 1,851 -> Form 1040 line 3b |
| 7a / FinCEN / 7b / 8 | Yes / Yes / Canada / No |
| Form 1040 line 2a | 280 (tax-exempt, not on Schedule B) |
| qualified dividends | 1,300 (1,299.50 added with cents) |

## Acceptance case S2 — Form 8949 + Schedule D, TY2025, married filing separately

| id | description | acquired | sold | proceeds | basis | reported | basis to IRS | adj. | route |
|---|---|---|---|---|---|---|---|---|---|
| T1 | 50 sh FICT | 2025-01-10 | 2025-03-05 | 5,000.40 | 4,800.10 | 1099-B | yes | — | 1a |
| T2 | 20 sh EXMP | 2025-02-01 | 2025-06-30 | 1,000.00 | 1,500.00 | 1099-B | yes | — | 1a |
| T3-T14 | 10 sh SAME (12 lots) | 2025-02-03 .. 2025-02-14 | 2025-08-15 | 900.00 each | 1,000.00 each | 1099-B | yes | T3, T4: W 100 | box A, 2 pages |
| T15 | 10 sh SAME | 2024-08-14 | 2025-08-15 | 900.00 | 700.00 | 1099-B | yes | — | 8a (long: day after the anniversary) |
| T16 | 10 sh SAME | 2024-08-15 | 2025-08-15 | 900.00 | 1,000.00 | 1099-B (box 2 short) | yes | — | 1a (short: exactly one year) |
| T17 | 100 sh OLDCO | VARIOUS (term long) | 2025-11-20 | 3,000.00 | 9,000.00 | 1099-B | no | — | box E |
| T18 | Gifted shares ZERO | 2010-05-01 | 2025-12-01 | 500.00 | 0 (explicit) | none | — | — | box F, confirm |

Prior-year carryover: short-term 500, long-term 0. Capital gain distributions (1099-DIV 2a): 300. QOF: no.
Qualified dividends: none. Taxable income before the capital loss: 40,000.

| Item | Expected |
|---|---|
| 8949 box A page 1 (T3-T13) | d 9,900 · e 11,000 · g 200 · h -900 |
| 8949 box A page 2 (T14) | d 900 · e 1,000 · g 0 · h -100 |
| 8949 box E (T17) / box F (T18) | d 3,000 · e 9,000 · h -6,000 / d 500 · e 0 · h 500 |
| copies | f8949 = A p1 + E; f8949_2 = A p2 + F |
| Sch D 1a | d 6,900 (6,900.40) · e 7,300 (7,300.10) · h -400 |
| Sch D 1b | d 10,800 · e 12,000 · g 200 · h -1,000 |
| Sch D 6 / 7 | 500 / -1,900 |
| Sch D 8a / 9 / 10 / 13 | h 200 / h -6,000 / h 500 / 300 |
| Sch D 15 / 16 | -5,000 / -6,900 |
| Sch D 21 | 1,500 (MFS cap), entered positive; Form 1040 line 7a = -1,500 |
| Sch D 22 | No |
| carryover to 2026 | short-term 400, long-term 5,000 (worksheet lines 8 and 13) |

## Acceptance case S3 — TY2026 rehearsal (cross-year)

S2's carryover enters 2026 Schedule D lines 6 (400) and 14 (5,000); one 2026 1099-B lot, box D, proceeds
2,000, basis 1,200, acquired 2023-05-01, sold 2026-03-02, filing single. Expected: 8a h 800; 7 = -400; 15 = 800
- 5,000 = -4,200; 16 = -4,600; 21 = 3,000; Form 1040 line 7a = -3,000; the result carries `provisional`, and
the Form 8949 2026 draft is named in `confirm`.

## Anomaly cases (each REFUSED, no number)

T17 re-imported under a new id; a basis of `null`; a sale dated 2024 on a 2025 call; acquired after sold; a
1099-DA lot on a 2024 call; W 150 on a 100 loss; an unknown code; negative proceeds; VARIOUS without `term`;
INHERITED with `term: short`; acquired 2024-02-29, sold 2025-02-28 or 2025-03-01 without `term`; Schedule B
without the foreign-account answer; Schedule D without `qof_disposed`; transaction T1 both on an 8949 page and
in `direct["1a"]`; Form 8815 exclusion on a separate return; seller-financed interest without
`buyer_identified`.
