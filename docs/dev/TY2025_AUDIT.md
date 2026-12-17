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

### F2 — P2 — OPEN: estimated payments are folded into "withholding"

* **Where:** `estimate.py:323` (`IncomeSnapshot.federal_withholding`: "Federal income tax withheld +
  estimated payments"), `estimate.py:603,631-634` (may exceed W-2 box 2), `estimate.py:4783`
  (one "withholding" composition slot), `estimate.py:3118-3133` (`safe_harbor_inputs_from_estimate` passes
  that slot as `expected_withholding`).
* **Risk:** `estimated_tax_safe_harbor` treats the whole amount as section 31 withholding — deemed paid
  ratably (IRC 6654(g)(1), quoted in its own work text) — and can report `estimated_payments_required=False`
  / a smaller `shortfall` when the "withholding" is really Form 1040-ES payments or a prior-year overpayment
  applied, which count only from the day paid (`penalty.py` handles this correctly when callers separate
  them). The bottom-line refund/owe figure is unaffected (both are payments on Form 1040).
* **Repro (synthetic):** snapshot with W-2 box 2 = 4,000 and `federal_withholding=12,000` (8,000 of
  estimates) → `safe_harbor_inputs_from_estimate(...)["expected_withholding"] == 12000`.
* **Why not fixed:** needs a schema split (withholding vs estimated payments vs applied overpayment, Form 1040
  lines 25 / 26) across estimate, intake and MCP surfaces — not a safe single-site change. Recommend: add
  `estimated_tax_payments` to `IncomeSnapshot`, keep `federal_withholding` = section 31 only, emit a separate
  composition slot, and have `safe_harbor_inputs_from_estimate` exclude it.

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
* **Amended TY2025 after the original's refund was paid**: Form 1040-X settles only the difference: the original's
  refund already received is subtracted, never counted twice. Test: `test_2025_amendment_settles_only_the_difference`
  (3 cases: an increment refunded, the original balance already paid, a negative line 19).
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
