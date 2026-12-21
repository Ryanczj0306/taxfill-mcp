# TY2025 federal code review — original / late / amended / paid / refund, tax, estimates, residency, FICA

Date: 2026-12-17. Synthetic facts only. The 15 test functions in `test_ty2025_audit.py` (18 cases with the parametrized ones) pass locally. No tax rules were added: the one fix reuses an anchor rule the repo already encodes and cites
(`file_and_pay._refund_window_anchor`, Form 1040-X instructions "When To File").

## Scope

Read in full or in the relevant span:

| Area | Code path |
| --- | --- |
| Residency (SPT, exempt years, F-1/OPT/STEM OPT, H-1B, dual status, §6013) | `packages/core/src/taxfill_core/residency.py` (`classify`, `_exempt_individual_years`, `_dual_status_triggers`) |
| FICA vs income tax | `packages/core/src/taxfill_core/calc.py:3557-3834` (`_fica_exempt_reason`, `employee_fica`) |
| Estimate safe harbor | `calc.py:3902-4124` (`estimated_tax_safe_harbor`) |
| Bottom line: withholding, payments, refundable credits | `packages/core/src/taxfill_core/estimate.py:4777-4907`, `estimate.py:3118-3133`, `estimate.py:612-642` |
| Underpayment penalty (Form 2210) | `packages/core/src/taxfill_core/penalty.py:132-335` |
| Original vs late vs 1040-X filing checklist, refund window | `packages/core/src/taxfill_core/file_and_pay.py:541-830`, `:1086-1370` |
| Plain-language summary, refund window open/closed | `packages/core/src/taxfill_core/filing_summary.py:95-190` |
| TY2025 pack values spot-checked | `knowledge/federal/2025.yaml` (due 2026-04-15; SOL 3y/2y; SS base 176,100, max 10,918.20; 2210 dates) |

Not reviewed (out of the 35-call budget): bracket/table tax internals (`tax_from_taxable_income`,
`tax_with_preferential_rates`), credits (CTC/EITC/AOTC/PTC), Schedule 1-A, state code, intake/MCP surfaces.

## Findings (prioritized)

### F1 — P1 — FIXED: original/late-return refund window used the weekend-shifted due date

* **Where:** `file_and_pay.py:_federal_return` (refund SOL line, now ~`:792-798`) and
  `filing_summary.py:_federal_item` (now ~`:125-127`).
* **Bug:** expiry = `filing_due_date + 3y`. For years whose due date a weekend/holiday moved (TY2021
  `2022-04-18`, TY2022 `2023-04-18`) the original-return checklist printed 2025-04-18 / 2026-04-18, while
  the Form 1040-X path of the *same module* (`_refund_window_anchor`) prints 2025-04-15 / 2026-04-15
  ("considered filed on the due date (generally April 15)"). `filing_summary` used the shifted date to decide
  **open vs CLOSED**, so on 2026-04-16..18 a late TY2022 original-return refund was reported "open".
* **Repro (pre-fix):** `filing_summary([FilingManifestItem(form="1040", tax_year=2022, bottom_line=900)],
  today=date(2026,4,16))` → "Refund claim window is open until ~2026-04-18".
* **Fix:** both sites now call `_refund_window_anchor(tax_year, due)`; postponed years (TY2019 2020-07-15,
  TY2020 2021-05-17) are unchanged because the anchor keeps a due date later than April 18.
* **TY2025 impact:** the anchor is April 15 either way (due 2026-04-15, a Wednesday); the fix matters for
  late prior-year filers and keeps the original and 1040-X answers consistent.
* **Tests:** `test_late_original_refund_window_ignores_weekend_shift_like_the_1040x_path`,
  `test_filing_summary_closes_a_weekend_shifted_window_on_april_15`,
  `test_postponed_due_date_still_moves_the_original_refund_window`,
  `test_ty2025_original_refund_window_runs_to_tuesday_april_17_2029`.
* **Uncertainty:** the 2-year-from-payment and extension-lookback branches (IRC 6511(b)(2)(A)) are still
  text only; no filing date or payment date is an input to the original-return checklist (see F4).

### F1b — P2 — FIXED (found by the review of F1): the window's END ignored IRC 7503

* **Bug:** the expiry was anchor + 3 years with no weekend/holiday roll. TY2025's window ends 2029-04-15, a
  **Sunday**, and Monday 2029-04-16 is DC Emancipation Day; IRC 7503 makes a claim filed Tuesday 2029-04-17 timely,
  but `filing_summary` reported it CLOSED on the 16th and 17th.
* **Fix:** `file_and_pay._refund_window_expiry` (anchor + years, rolled by `calc._roll_7503`) at every site: the
  original-return checklist, the Form 1040-X checklist and both `filing_summary` items. The rationale text now says
  the return is treated as filed on April 15 (IRC 6513(a)) and that a weekend or holiday end moves (IRC 7503).
* **Limit:** `_roll_7503` knows weekends and DC Emancipation Day only, the one
  holiday an April deadline meets (2029 meets it).
* **Test:** `test_refund_window_ending_on_a_weekend_or_holiday_rolls_under_irc_7503`.

### F2 — P2 — FIXED: estimated payments were folded into "withholding"

* **Was:** `IncomeSnapshot.federal_withholding` meant "withheld + estimated payments", and
  `safe_harbor_inputs_from_estimate` passed the whole amount as `expected_withholding`, which
  `estimated_tax_safe_harbor` treats as section 31 withholding deemed paid ratably (IRC 6654(g)(1)) and nets
  against the IRC 6654(e)(1) $1,000 balance. Repro: W-2 box 2 = 4,000 plus 8,000 of 1040-ES payments said no
  estimated payments were required.
* **Fix:** a new input `estimated_payments` (Form 1040 line 26 and a Form 4868 payment; the name the intake profile
  and `SafeHarborResult.estimated_payments_required` already use, in place of this report's suggested
  `estimated_tax_payments`); `federal_withholding` is section 31 withholding only; the ledger gets its own
  `estimated_payments` row; MFJ sums both spouses', MFS keeps each spouse's own. `safe_harbor_inputs_from_estimate`
  keeps its keys and reads the withholding row only; the calc op is unchanged. A caller who still folds estimates into
  `federal_withholding` gets the same bottom line plus an assumption note when it exceeds W-2 box 2 + 1099-R box 4
  (W-2 filers only: a self-employed filer with no W-2 has nothing to compare against).
* **Tests:** `test_f2_*` in test_tax_calc.py, test_estimate_ledger.py and test_estimate.py. Reviewed adversarially:
  the spouse note fired for a spouse left out of an unmarried filer's estimate (fixed, tested).

### F3 — P3 — OPEN (documented in code): 2210 installment on a weekend

`penalty.py:328-329` keeps 2025-06-15 (a Sunday) as the column date and tells callers to date a
next-business-day payment on the due date (IRC 7503). A payment dated 2025-06-16 is otherwise priced as one
day late. Documented in `not_modeled`; low dollar impact. No change.

### F4 — P3 — OPEN: late original return has no filing/payment date input

`FilingManifestItem` carries no `filed_on` / `paid_on`, so the original-return checklist cannot say whether a
**late** TY2025 return is inside the refund lookback, nor compute failure-to-file/pay amounts; it prints the
on-time window plus a generic penalty warning (`file_and_pay.py:~809-815`). Correct but incomplete; adding
dates would need new rules text (6511(b)(2)(A) lookback, 6651) — not invented here.

## Verified as correct (with regression tests)

* **F-1 OPT → H-1B on 2025-10-01, 5th exempt calendar year** (first entry 2021): 2025 partially exempt (273
  exempt days), counted min(340, 92) = 92, 2023/2024 fully exempt → SPT not met, **definitive nonresident**
  (`residency.py:1397-1478`). Test: `test_f1_opt_to_h1b_oct1_in_fifth_exempt_year_is_a_definitive_nonresident`.
* **Exemption used up before 2025** (first entry 2019): 2024/2025 count, resident; the Oct 1 status change is
  explained as **not** splitting the year (`residency.py:1580-1589`). Test:
  `test_stem_opt_after_five_exempt_years_is_resident_and_oct1_change_does_not_split`.
* **STEM OPT all of 2025 in exempt year #5**: fully exempt, nonresident, FICA $0. Test:
  `test_stem_opt_all_2025_in_fifth_exempt_year_stays_nonresident_and_fica_exempt`.
* **FICA distinct from income-tax residency**: §6013 election → `classification="resident"` but
  `classification_without_election="nonresident"`; FICA on the H-1B segment only (6.2% / 1.45% of 30,000 =
  1,860.00 / 435.00). A *resident* claiming the F/J/M/Q exemption on STEM OPT wages is refused
  (`calc.py:3582-3593`). TY2025 SS base cap 10,918.20. Tests:
  `test_section_6013_election_changes_income_tax_residency_but_not_fica`,
  `test_resident_stem_opt_wages_cannot_claim_the_fjmq_fica_exemption`,
  `test_ty2025_wage_base_caps_social_security_per_employer`.
* **Amended (1040-X) TY2025**: refund by paper check, window 2029-04-17 open, direct-deposit note; balance paid
  online → no check step. Tests: `test_ty2025_1040x_refund_is_paper_check_and_window_open`,
  `test_ty2025_1040x_balance_already_paid_online_has_no_check_step`.
* **Amended TY2025 after the original's refund was paid**: the f1040x pack checks the arithmetic of lines 17-22
  (and, since JX1, columns A + B = C and 21 = 22 + 23). Test: `test_2025_amendment_settles_only_the_difference`
  (3 cases: an increment refunded, the original balance already paid, a negative line 19). *Correction (JX1):* this
  entry used to say the original's refund "is subtracted, never counted twice". The pack relations do not check
  that: a line 18 that double-counts the original overpayment, or a line 16 that books the refund as a payment,
  passed them. Only `calc` `form_1040x` puts the original overpayment on line 18, and `verify_form` /
  `verify_filing` catch a wrong line 16 or 18 only through its `independent` (see "JX1" below).
* **Estimates TY2025**: overpayment applied dated 2025-04-15 plus timely installments → all columns paid by due
  date, penalty 0. Test: `test_ty2025_overpayment_applied_and_timely_installments_owe_no_penalty`.
* Safe harbor (`calc.py:3988-4027`): refundable credits and Additional Medicare withheld come off the tax,
  excess SS is withholding, 110% tier on prior AGI with the current-year MFS threshold — consistent with the
  quoted IRC 6654/31 text. Bottom line (`estimate.py:4904`) = payments − total tax, reconciled by `_reconcile`.

## Uncertainty

* "Treasury offset" (IRC 6402 refund offsets for federal/state debts) is **not modeled anywhere** in
  `taxfill_core` (grep finds only unrelated "offset" uses); a refund figure is the return's, not the amount
  received. No code added — a note would need sourced wording.
* Residency scenarios assume substantial visa compliance and complete day counts, as the module documents.

## Changed files

* `packages/core/src/taxfill_core/file_and_pay.py` — F1 fix (original-return refund window anchor).
* `packages/core/src/taxfill_core/filing_summary.py` — F1 fix (open/closed window anchor).
* `packages/core/tests/test_ty2025_audit.py` — new regression tests (14 cases incl. the 2 parametrized).
* `docs/dev/TY2025_AUDIT.md` — this report.

## JX1 — Form 1040-X recompute

The 1040-X packs checked column C's arithmetic only. A 1040-X whose columns did not add (C ≠ A + B), whose
column A did not add, whose line 21 was not 22 + 23, whose line 18 counted the original overpayment twice or whose
line 16 booked the original refund as a payment, whose column C did not match the attached corrected return, or
whose header named another year all verified; a federal Form 1040-X with `amended: false` got the original return's
checklist, and line 23 was not in the manifest.

* `calc` `form_1040x` (`packages/core/src/taxfill_core/form_1040x.py`): columns A/B/C and lines 16-23 from the
  original and corrected Form 1040 lines (knowledge `form_lines` keys), TY2023-2025 on the December 2025 revision.
  Every rule quotes the Instructions for Form 1040-X (Rev. December 2025), https://www.irs.gov/pub/irs-pdf/i1040x.pdf:
  line 16 ("The amount you paid with your original return ... However, don't include payments of interest or
  penalties", p. 9), line 18 ("Enter the overpayment from your original return", p. 10; that this includes an
  amount applied to estimated tax or taken by the penalty is the op's reading of Form 1040's overpayment line),
  line 19 ("If line 18 is larger than line 17, line 19 will be negative", p. 10), line 23 ("You can't change your
  election to apply part or all of the overpayment on line 21 to next year's estimated tax", p. 10). Refused with no
  number: Form 1040-NR,
  a 1040 / 1040-NR switch and dual status (the p. 2 paper procedure, quoted), TY2026 and earlier than 2023, a change
  between joint and separate returns, carrybacks, cents, inconsistent returns, unexplained refund differences and an
  earlier amendment without its figures. Tests: `packages/core/tests/test_form_1040x.py`.
* f1040x packs 2023-2025: C = A + B, column A arithmetic, 21 = 22 + 23, negative amounts in parentheses
  (`format: money_parentheses`, Columns A Through C, p. 7).
* `verify_filing` (`verify._amended_return_checks`): column C tied to the corrected Form 1040 and Schedule 3; the
  header year; a 1040-X with amounts beside a Form 1040-NR FAILs; two corrected returns FAIL; none is SKIPPED with
  the face's attach caution. Tests: `packages/core/tests/test_amended_verify.py` (R1-R9).
* `FilingManifestItem`: `applied_to_estimated_tax` (line 23) and the refusal of `amended: false` on a federal
  Form 1040-X. Tests: `packages/core/tests/test_amended_returns.py`.
* Form 1040 / 1040-NR line 37 now includes the line 38 penalty in the 2023-2026 packs (Instructions for Form 1040,
  Line 38; P-045).

Not covered: Part I (dependents), the numbers of a 1040-NR or dual-status amendment (the paper procedure has none
on page 1), carrybacks, a joint-to-separate change after the due date, and a refund offset or IRS adjustment
without the figures the person gives.

### JX1 — independent review fixes (three rounds)

An independent review of the integrated branch, with adversarial re-verification after each round, found these;
each is fixed with a regression test.

* **TX1040X-1 (high): a spouse's refund paid twice.** Only MFJ <-> MFS was gated, so HOH or single -> MFJ put the
  spouse's withholding into column C while line 18 held only the filer's own overpayment. Now MFJ -> any other
  status is refused (i1040x p. 6: "In general, you can't change your filing status from a joint return to separate
  returns after the due date of the original return"; the due-date case, Pub. 501 (2025) p. 8's personal
  representative and p. 6's annulled marriages are named, not worked), and MFS / HOH / single (and, as the op's own
  limit, QSS) -> MFJ is figured only with `spouse_filed_original: false` (p. 7 steps; Pub. 501 p. 8: "A separate
  return includes a return filed by you or your spouse claiming married filing separately, single, or head of
  household filing status").
* **TX1040X-2: the 1040-NR paper procedure.** A 1040-X filled exactly as i1040x p. 2 says ("Don't enter any other
  information on page 1") verifies ok in `verify_filing` beside its Form 1040-NR: the blank year and the unanswered
  filing status are SKIPPED with that caution. Amounts on page 1, a wrong year entered and two boxes still FAIL.
* **TX1040X-3: the "which lines to complete" chart (p. 7).** `verify._f1040x_chart` reads the 1040-X from its first
  filled line: the lines above a chart row's first line (4a, 5, 6 or 11, also $0 and blank) are SKIPPED with the
  chart quoted. A change the row leaves out FAILs (`lines above line N`): the first filled line changes though the
  row starting there leaves it as filed, or, under the row at 4a, line 5 moves by more than lines 4a and 4b explain
  (round 3).
* **TX1040X-4: column A line 5.** The op validates `previously_adjusted['5']`, and a new engine check ties column A
  line 5 to max(0, 3A - 4aA - 4bA), or to the actual negative amount under the p. 8 Line 5 rule.
* **TX1040X-5 / -6 / -7.** Part I column B prints a decrease in parentheses; a 2024 Schedule 3 `13z.type_continued`
  joins line 15; a TY2026 rehearsal reports SKIPPED ties instead of raising.
* **TX1040X-8 (pre-existing, wrong value).** TY2023 `sched3.section_1341_credit` is line 13b (the 2023 face:
  "b Credit for repayment of amounts included in income from earlier years"; 13d is the deferred net 965 tax).
  P-025 now reads 13d in 2021-2022, 13b from 2023.

Kept by design: an extension payment that differs between the two returns is refused (whether the IRS already
credited it is not an input); `verify_form` alone cannot tell an income change kept as lines 6-23 from a real
"tax before credits" change at taxable income $0 (`verify_filing` FAILs it on the line 5 tie).

## JR1 — residency gating

Workstream JR1 (pitfalls P-043 and P-046). Every rule below was read in the official text; the
synthetic scenarios are in `packages/core/tests/test_residency_gating_2025.py`.

* **Settled or not.** `residency.classify` returns `definitive`, `open_questions`, `return_form`
  and `supported`.
  * A nonresident answer is non-definitive only on POSITIVE evidence of a truncated timeline that
    could flip it. The evidence is either:
    * a `first_us_entry` before the first period; or
    * a first period that is OPT / STEM OPT / cap-gap, which follows study under immigration law —
      USCIS, "Optional practical training (OPT) is temporary employment that is directly related to
      an F-1 student’s major area of study."
  * Without that evidence, the "timeline assumed complete" contract stands, with a non-blocking
    `immigration.first_us_entry` question.
* **Arrival split.**
  * Pub 519 (2025) pp. 9-10: the residency starting date is "generally the first day you are present
    in the United States during that calendar year". The 10-day de minimis applies.
  * The split keys on the first covered day in the year, per IRS Example 9: "D's residency starting
    date is 08-01-2024".
  * The partial-exempt ordering follows Example 10.
  * Without `first_day_present` the answer is not definitive.
* **Green card.** A U.S. person is classified on the green card test (Pub 519 (2025) ch. 1: "You are
  a resident for tax purposes if you are a lawful permanent resident of the United States at any
  time during calendar year 2025.").
  * An `lpr_start` inside the year is a dual-status candidate (Pub 519 p. 10; IRS Example 7).
* **Prior year.**
  * The preceding year is derived from the same facts (Treas. Reg. 301.7701(b)-4(e)(1)).
  * IRS Example 6 ("Since the substantial presence test is applied on a year-to-year basis, R is a
    nonresident for calendar year 2024.") is no longer a CONTRADICTION.
  * The CHECK THE PRIOR-YEAR RETURN reason points to Form 1040-X (Instructions for Form 1040-X, Rev.
    December 2025: "Also use Form 1040-X if you should have filed Form 1040 instead of Form 1040-NR,
    or vice versa.").
* **Unsupported cases.**
  * A dual-status year is `supported: false`. Pub 519 (2025) ch. 6 and p. 48 are quoted: the
    "Other" checkbox, "Dual Status Return" / "Dual Status Stmt", and "Dual-status taxpayers cannot
    e-file their U.S. income tax return for tax year 2025."
  * The First-Year Choice is refused unless the following year's substantial presence test is met
    (Pub 519 pp. 10-11).
* **Gates.**
  * Intake blocks `ready_to_fill` (`residency.undetermined`, `residency.dual_status_unsupported`).
  * The estimate brackets the other reading and reports `federal_return` / `residency_definitive`.
  * `file_and_pay` leads a dual-status checklist with an UNSUPPORTED banner.
* **FICA (P-046).** The exemption follows the status and the residency:
  * Pub 519 (2025) p. 61: F-2 / J-2 / M-2 / Q-3 work is "covered under social security".
  * The IRS foreign-student FICA page: "The exemption does not apply to F-1, J-1, or M-1 students who
    change to another immigration status which is not exempt ...".
  * As a result, an F-1 -> H-1B year's H-1B FICA is owed, and `employee_fica` refuses an exempt F-2
    segment.
* **Citations corrected.**
  * Texas: Texas Comptroller, Publication #96-1774 (December 2025), p. 4: "Texans pay federal income
    taxes but not state or local income taxes." The state-knowledge goldens were regenerated for this
    citation (KG8: a wrong-source fix).
  * A late Form 8843: the IRS Substantial Presence Test page, "If you do not timely file Form 8843, you
    cannot exclude the days you were present in the U.S. as an exempt individual ...". This replaces
    "Form 8843 instructions", whose penalty paragraph names only athletes and the medical-condition
    days.

Not supported, by design (at JR1): dual-status returns, and the First-Year Choice return. These are
refused, and the user is handed off.

**Superseded in part (P-045 audit, 2026-12-21).** DS1, FY1 and NX1 added three bounded TY2025 calc ops, and
every surface now says the same bounded truth:

* `dual_status_return` prepares ONE kind of dual-status year — TY2025, one change of status, single or
  married filing separately, U.S.-source W-2 wages only, itemized deductions only, no credits or
  dependents. `residency`'s `unsupported_reason` lists those bounds for 2025 (any other year: "NOT
  SUPPORTED by taxfill"); intake blocks with `residency.dual_status_return` until the op's inputs are
  recorded (the W-2s, the paystubs that split them by pay date, the Form 1095-A and foreign-account
  answers, the first day present) and with `residency.dual_status_unsupported` outside the bounds, the
  hand-off question naming the failed bound; `estimate_refund` labels its figures "FULL-YEAR
  APPROXIMATION, not the dual-status return" inside the bounds and "NOT SUPPORTED: full-year
  approximation" outside them; `file_and_pay` and `filing_summary` say PREPARED or UNSUPPORTED and that
  the return is paper only. A TY2025 dual-status return mails to the address of the Instructions for
  Form 1040-NR (2025) p. 13, What and Where To File for a Dual-Status Year (Austin, TX 73301-0215;
  with a payment, P.O. Box 1303, Charlotte, NC 28201-1303) — the arrival-year Form 1040 too.
* `first_year_choice` works the choice and NEVER elects: only `elect=true` on an available result does.
  `residency` and intake report it as open, as a decision for the user; the dual-status return it makes
  carries `first_year_choice` in its manifest item, and `file_and_pay` then attaches the signed statement
  and leads its deadlines with Pub 519 (2025) p. 11: "You cannot file Form 1040 or 1040-SR or the
  statement until you meet the substantial presence test for 2026."
* `amend_1040nr` works the paper Form 1040-X for a TY2025 Form 1040-NR and for a switch either way. Its
  manifest item names the `original_form`, so a 1040-NR -> 1040 switch also gets the paper procedure.
* A 6th calendar year as a student counts the days. The STUDENT LIMIT reason quotes Pub 519 (2025) p. 7
  and asks whether the user means to make the two-part showing; the answer stays the counted one.

Everything else (other income, a joint or head-of-household dual-status return, credits, another year,
amending a dual-status return) is still refused, with the bound named.

### JR1 — independent review fixes (three rounds)

* **One residency view** (`taxfill_core/residency_profile.py`) for intake, `estimate_refund` and
  `compare_scenarios`: the gate, the per-year green-card reading and the I-94 day-count provenance
  (`classify(documented_days=...)`), so intake is ready exactly when the estimate is settled (TR-6).
* **Green card (TR-1, TR-2).** An `lpr_start` inside the year with no visa timeline is gated (intake asks the
  earlier status and prior-year days; the estimate reports dual status, not a full-year Form 1040). A card that
  starts after the year leaves that year a visa filer's year: undetermined and bracketed on Form 1040-NR rules.
* **Questions that settle (TR-3).** While a `residency.*` blocker holds, `next_questions` has a question whose answer
  can change classify's answer, or `residency.facts_check` naming classify's reasons; the home-country address
  does not count.
* **Prior year (TR-4, REG-2, TR-9).** A CHECK THE PRIOR-YEAR RETURN conflict, in either direction, is not
  definitive; the follow-up names the corrections in the right direction (round 3, for a recorded Form 1040-NR the
  facts contradict). When the prior year's own First-Year Choice was open (IRS Example 8), the question asks whether
  that return made the choice; every recorded value has an outcome ('not_filed' is no choice made: Pub 519, "If you
  do not follow the procedures discussed here for making the first-year choice, you will be treated as a nonresident
  alien for all of 2024"). The First-Year Choice screens the 31-day / 75% window (IRS Example 9 stays settled).
* **FICA (TR-7, TR-10).** A dual-status F/J year's intake note says FICA is owed from the residency starting date;
  `fica_status_change` pairs an F/J/M/Q period with the next non-visitor, non-exempt status that starts in the year,
  whatever the gap (the IRS FICA page sets no adjacency condition; round 2 removed an adjacency rule that dropped a
  1-day gap). Form 8843 is listed in a dual-status roadmap only with an exempt period; the India Art. 21(2) note
  matches "Republic of India".
* **compare_scenarios (REG-1)** carries `federal_return`, `residency_definitive` and the RESIDENCY NOT SETTLED note,
  and never recommends head of household on an unsettled residency.
* IRS Tax Residency Status Examples 1-10 are pinned in `test_residency_review_2025.py`.

Kept by design (TR-5): a resident answer at exactly 183 weighted days, or a nonresident one at 28-30 days in the
year, on remembered counts stays definitive with a DOUBLE-CHECK THE DAY COUNTS note — Pub 519's 31-day and 183-day
tests are bright lines, and only the nonresident band just under 183 asks for a recount.

