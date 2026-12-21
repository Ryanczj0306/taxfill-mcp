"""Review fixes (2026-12-21) to the profile bounds of calc op dual_status_return (dual_status.profile_scope /
scope_check), each through intake_checklist and estimate_refund:

1. A green card that starts inside the year settles the change date only when the residency starting date IS the
   green card's start. Pub. 519 (2025) p. 10: "If you meet both the substantial presence test and the green card
   test, your residency starting date is the earlier of the first day during the year you are present in the United
   States under the substantial presence test or as a lawful permanent resident"; p. 9: under the substantial
   presence test "your residency starting date is generally the first day you are present in the United States
   during that calendar year". When the test starts residency earlier, the first day present is still asked —
   never the visa period's start.
2. A Form W-2, paystub or Form 1098 is recognised in every spelling intake accepts (intake._mentions_w2 and token
   tests on intake._kind_token), while other income (1099-*, 1042-S, K-1, W-2G, 1098-T, ...) still fails the bound
   with the document named.
3. Every Form W-2 answered 'not_applicable' is a FAILED bound (the op prepares only a year with U.S.-source W-2
   wages) and a hand-off — not a request for a W-2 that a truthful answer can never satisfy.

Synthetic Texas facts only (fictitious names, SSNs 999-88-xxxx); no network, no blank.
"""
from __future__ import annotations

import pytest

from taxfill_core.dual_status import HANDOFF, profile_scope, scope_check
from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.intake import intake_checklist
from taxfill_core.residency import classify
from taxfill_core.schemas.profile import Profile

YEAR = 2025
US = {"kind": "user_stated"}
INCOME = IncomeSnapshot(wages=60_000, federal_withholding=8_000)
FIRST_DAY_Q = "residency_facts.first_day_present.2025"
NO_W2_BOUND = "calc op dual_status_return prepares only a year with U.S.-source Form W-2 wages"


def _a(v):
    return {"value": v, "provenance": US}


def _doc(kind, status="have"):
    return {"kind": kind, "status": status, "provenance": US}


_REST = [_doc("paystub"), _doc("1095-A", "not_applicable"), _doc("foreign bank account", "not_applicable")]
_FULL = [_doc("W-2"), *_REST]
H1B_MARCH = [{"status": "H-1B", "start": "2025-03-01", "end": None, "provenance": US}]
H1B_DAYS = {2023: 0, 2024: 0, 2025: 306}           # present every day from March 1


def _profile(docs=_FULL, *, timeline=H1B_MARCH, days=H1B_DAYS, first_day="2025-03-01", lpr=None):
    p = {"identity": {"name": _a("Alex Sample"), "tax_id": _a("999-88-0301"), "us_person": _a(lpr is not None),
                      "mailing_address": _a("1 Sample Way, Austin, TX 78701")},
         "household": {"marital_status": _a("unmarried"), "no_other_taxpayers": _a(True),
                       "filing_status": _a("single")},
         "immigration": {"visa_timeline": timeline},
         "residency_facts": {"days_in_us": {str(y): _a(d) for y, d in days.items()}},
         "income_documents": list(docs),
         "deductions_and_payments": {str(YEAR): {k: _a("none") for k in (
             "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied", "w2_box14",
             "hsa_coverage")}},
         "prior_filings": {"filed_years": _a([YEAR - 1])}}
    if first_day:
        p["residency_facts"]["first_day_present"] = {str(YEAR): _a(first_day)}
    if lpr:
        p["identity"]["lpr_start"] = _a(lpr)
    return Profile.model_validate(p)


def _blockers(cl):
    return [b for b in cl.ready_to_fill_blockers if b.startswith("residency.")]


def _question(cl, qid):
    return next(q for q in cl.next_questions if q.id == qid)


def _note(cl):
    return next(n for n in cl.notes if n.startswith(f"{YEAR} reads as a DUAL-STATUS year"))


# ── 1. green card + an earlier substantial-presence start: the first day present is still asked ───────────────────


def test_a_green_card_after_an_earlier_spt_start_keeps_the_first_day_present_pending():
    # H-1B from March 1, present every day since; the green card follows on September 1. The engine starts residency
    # at the earlier substantial-presence date — on these facts only the earliest it can be (the visa period's start).
    r = classify([{"status": "H-1B", "start": "2025-03-01", "end": None}], H1B_DAYS, YEAR,
                 is_lawful_permanent_resident=True, lpr_start="2025-09-01")
    assert (r.classification, r.residency_starting_date) == ("dual_status_candidate", "2025-03-01")
    p = _profile(first_day=None, lpr="2025-09-01")
    cl = intake_checklist(p, tax_year=YEAR)
    assert _blockers(cl) == ["residency.dual_status_return"] and not cl.ready_to_fill
    q = _question(cl, "residency.dual_status_return")
    assert FIRST_DAY_Q in q.prompt and "only the earliest it can be" in q.prompt
    note = _note(cl)
    assert "ready_to_fill means: run that op" not in note
    assert "ready_to_fill stays false until these are recorded" in note and FIRST_DAY_Q in note
    # The estimate reads the same bounds (profile_scope reads the residency engine itself when not handed it).
    assert any(FIRST_DAY_Q in item for item in profile_scope(p, YEAR).pending)
    est = estimate_refund(p, YEAR, INCOME)
    assert est.residency_caveat.startswith("FULL-YEAR APPROXIMATION, not the dual-status return")
    assert "Before running it, record:" in est.residency_caveat and FIRST_DAY_Q in est.residency_caveat


def test_the_recorded_first_day_present_settles_the_green_card_and_spt_case_on_the_spt_date():
    cl = intake_checklist(_profile(lpr="2025-09-01"), tax_year=YEAR)
    assert cl.ready_to_fill and _blockers(cl) == []
    note = _note(cl)
    assert "change_date '2025-03-01', residency_basis 'substantial_presence_test'" in note
    assert "ready_to_fill means: run that op" in note


def test_a_green_card_start_that_is_the_residency_starting_date_needs_no_first_day_present():
    # IRS Tax residency status examples, Example 7: an F-1 student who became a lawful permanent resident on
    # 05-15-2025 — the residency starting date is the green card's (the student's days are exempt: no earlier SPT
    # start), so the first day present does not move it and is not asked.
    timeline = [{"status": "F-1", "start": "2023-08-25", "end": "2025-05-14", "provenance": US},
                {"status": "LPR", "start": "2025-05-15", "end": None, "provenance": US}]
    days = {2023: 129, 2024: 366, 2025: 365}
    p = _profile(timeline=timeline, days=days, first_day=None, lpr="2025-05-15")
    cl = intake_checklist(p, tax_year=YEAR)
    assert cl.ready_to_fill and _blockers(cl) == []
    note = _note(cl)
    assert "change_date '2025-05-15', residency_basis 'green_card'" in note
    assert not any(FIRST_DAY_Q in item for item in profile_scope(p, YEAR).pending)


# ── 2. the W-2 / paystub / Form 1098 spellings intake accepts are inside the wage-only scope ─────────────────────


@pytest.mark.parametrize("w2, stub", [
    ("W2 (Example Systems)", "paystub"),
    ("W2", "Paystub (Sep 26)"),
    ("Form W-2 (Example Widgets LLC)", "pay stub"),
    ("w-2", "payslip (Example Widgets LLC)"),
])
def test_every_w2_and_paystub_spelling_intake_accepts_is_inside_the_bounds(w2, stub):
    p = _profile([_doc(w2), _doc(stub), *_REST[1:]])
    cl = intake_checklist(p, tax_year=YEAR)
    assert cl.ready_to_fill and _blockers(cl) == [], (w2, stub, cl.ready_to_fill_blockers)
    assert "ready_to_fill means: run that op" in _note(cl)
    est = estimate_refund(p, YEAR, INCOME)
    assert est.residency_caveat.startswith("FULL-YEAR APPROXIMATION, not the dual-status return"), (w2, stub)
    assert "NOT SUPPORTED" not in est.residency_caveat


@pytest.mark.parametrize("mortgage", ["1098 (mortgage)", "Form 1098 (Example Bank)", "1098"])
def test_a_mortgage_form_1098_in_any_spelling_only_feeds_the_itemized_deductions(mortgage):
    p = _profile([*_FULL, _doc(mortgage)])
    assert profile_scope(p, YEAR).failed == [], mortgage
    assert _blockers(intake_checklist(p, tax_year=YEAR)) == [], mortgage


@pytest.mark.parametrize("other", ["1099-INT", "1042-S", "K-1 (Example Partners LP)", "W-2G", "1098-T", "1098-E",
                                   "1098 (tuition)", "1098-MA (mortgage assistance)", "1098-C (vehicle donation)",
                                   "W-2 and 1099-INT (Example Bank)", "W-2 and W-2G"])
def test_other_income_or_credit_documents_still_fail_the_bound_with_the_document_named(other):
    p = _profile([*_FULL, _doc(other)])
    cl = intake_checklist(p, tax_year=YEAR)
    assert _blockers(cl) == ["residency.dual_status_unsupported"] and not cl.ready_to_fill, other
    handoff = _question(cl, "residency.dual_status_handoff")
    assert f"income or credit documents beyond W-2 wages ({other})" in handoff.prompt, handoff.prompt
    est = estimate_refund(p, YEAR, INCOME)
    assert est.residency_caveat.startswith("NOT SUPPORTED: full-year approximation") and other in est.residency_caveat


def test_scope_check_classifies_with_intakes_token_matchers():
    ok = scope_check(YEAR, filing_status="single", documents=[
        ("W2 (Example Systems)", "have"), ("Paystub (Sep 26)", "have"), ("1098 (mortgage)", "have")])
    assert (ok.failed, ok.pending) == ([], [])
    bad = scope_check(YEAR, filing_status="single", documents=[("W2", "have"), ("paystub", "have"),
                                                               ("1099-NEC", "have")])
    assert bad.failed and "(1099-NEC)" in bad.failed[0]


# ── 3. every W-2 answered 'not_applicable': a failed bound and the hand-off, never an unanswerable request ────────


def test_every_w2_answered_not_applicable_is_a_failed_bound_and_the_hand_off():
    p = _profile([_doc("W-2", "not_applicable"), _doc("paystub", "not_applicable"), *_REST[1:]])
    cl = intake_checklist(p, tax_year=YEAR)
    assert _blockers(cl) == ["residency.dual_status_unsupported"] and not cl.ready_to_fill
    assert "residency.dual_status_return" not in {q.id for q in cl.next_questions}
    handoff = _question(cl, "residency.dual_status_handoff")
    assert NO_W2_BOUND in handoff.prompt and "outside taxfill" in handoff.prompt
    assert "status 'have')" not in handoff.prompt
    note = _note(cl)
    assert "NOT SUPPORTED here" in note and NO_W2_BOUND in note
    est = estimate_refund(p, YEAR, INCOME)
    assert est.residency_caveat.startswith("NOT SUPPORTED: full-year approximation")
    assert NO_W2_BOUND in est.residency_caveat
    assert "taxfill does not prepare the dual-status return" in HANDOFF


def test_a_w2_is_asked_only_while_none_is_recorded_or_one_is_still_missing():
    ask = "the Form W-2(s) (income_documents, kind 'W-2', status 'have')"
    for docs in ([*_REST], [_doc("W-2", "missing"), *_REST], [_doc("W-2", "missing"), _doc("W-2", "not_applicable"),
                                                             *_REST]):
        cl = intake_checklist(_profile(docs), tax_year=YEAR)
        assert _blockers(cl) == ["residency.dual_status_return"], [d["status"] for d in docs]
        assert ask in _question(cl, "residency.dual_status_return").prompt
    # A W-2 'not_applicable' beside one in hand is just the other job's answer: inside the bounds, ready.
    cl = intake_checklist(_profile([_doc("W-2", "not_applicable"), *_FULL]), tax_year=YEAR)
    assert cl.ready_to_fill and _blockers(cl) == []
    unit = scope_check(YEAR, filing_status="single", documents=[("W-2", "not_applicable"), ("paystub", "have")])
    assert any(NO_W2_BOUND in f for f in unit.failed) and not any(ask in item for item in unit.pending)
