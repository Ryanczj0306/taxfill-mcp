"""JR1 — residency gating for TY2025 (pitfalls P-043 and P-046).

P-043: a residency answer the recorded facts cannot settle is never treated as settled. classify says
whether its answer is ``definitive``, what settles it (``open_questions``) and which return it leads to
(``return_form``); a dual-status year is ``supported=False`` and every surface routes it safely — to calc op
dual_status_return inside its TY2025 wage-only bounds, refused with the failed bound outside them (P-045 audit).
P-046: the FICA exemption is read off the status and the residency, never off the visa label alone.

Synthetic facts only ("Example" names, timelines invented for the test); every rule is quoted in the
module under test (residency.py, calc.py, intake.py, estimate.py, file_and_pay.py).
"""

from __future__ import annotations

from datetime import date

import pytest

from taxfill_core.calc import employee_fica, fica_status_change
from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.intake import intake_checklist
from taxfill_core.residency import (
    DUAL_STATUS_UNSUPPORTED,
    MAY_FLIP_PREFIX,
    dual_status_unsupported_reason,
    certain_nonresident,
    classify,
    first_year_choice_status,
    material_reasons,
    timeline_completeness,
)
from taxfill_core.schemas.profile import (
    Answer,
    Household,
    Identity,
    Immigration,
    Profile,
    Provenance,
    ResidencyFacts,
    VisaPeriod,
)

US = Provenance(kind="user_stated")
I94 = Provenance(kind="document", file="i94-history.pdf")


def _ans(value, provenance=US):
    return Answer(value=value, provenance=provenance)


def P(status: str, start: str, end: str | None = None) -> dict:
    return {"status": status, "start": start, "end": end}


def _full(entry_year: int) -> dict[int, int]:
    """An F-1 who arrived on August 15 of entry_year and stayed every day since."""
    days = {entry_year: (date(entry_year, 12, 31) - date(entry_year, 8, 15)).days + 1}
    for y in range(entry_year + 1, 2026):
        days[y] = 366 if y % 4 == 0 else 365
    return days


def _f1_opt_h1b(entry_year: int) -> list[dict]:
    return [P("F-1", f"{entry_year}-08-15", "2024-12-31"), P("F-1 OPT", "2025-01-01", "2025-09-30"),
            P("H-1B", "2025-10-01")]


# ── P-043: definitive or not ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("entry_year, classification, definitive, form", [
    (2019, "resident", True, "1040"),          # the 5 calendar student years are used up (2019-2023)
    (2020, "resident", True, "1040"),          # 2020-2024 used up: 2025's OPT days count
    (2021, "nonresident", True, "1040-NR"),    # 2025 still exempt (the 5th year): 92 H-1B days
    (2023, "nonresident", True, "1040-NR"),
])
def test_p043_a_complete_f1_opt_h1b_timeline_is_settled(entry_year, classification, definitive, form):
    r = classify(_f1_opt_h1b(entry_year), _full(entry_year), 2025)
    assert (r.classification, r.definitive, r.return_form, r.supported) == (classification, definitive, form, True)
    if classification == "nonresident":
        # No positive evidence of a truncated timeline: the contract holds, with a NON-blocking question.
        assert "immigration.first_us_entry" in r.open_questions
        assert certain_nonresident(_f1_opt_h1b(entry_year), _full(entry_year), 2025)


def test_p043_a_timeline_that_starts_on_opt_is_not_settled():
    # OPT follows F-1 study (immigration law, USCIS): the study years are missing and could flip 2025.
    timeline = [P("F-1 OPT", "2025-01-01", "2025-09-30"), P("H-1B", "2025-10-01")]
    r = classify(timeline, {2025: 365}, 2025)
    assert r.classification == "nonresident" and r.nonresident_may_flip
    assert (r.definitive, r.return_form) == (False, "undetermined")
    assert {"immigration.visa_timeline", "immigration.first_us_entry"} <= set(r.open_questions)
    assert r.reasons[0].startswith(MAY_FLIP_PREFIX)
    assert "provably incomplete" in r.reasons[0] and "USCIS" in " ".join(c.source for c in r.citations)
    assert not certain_nonresident(timeline, {2025: 365}, 2025)
    # The same through the profile's sub_status, with the status written plainly as F-1.
    by_sub = classify([{"status": "F-1", "sub_status": "opt", "start": "2025-01-01", "end": "2025-09-30"},
                       P("H-1B", "2025-10-01")], {2025: 365}, 2025)
    assert by_sub.nonresident_may_flip and not by_sub.definitive


def test_p043_a_first_entry_before_the_timeline_unsettles_a_nonresident_answer():
    timeline = _f1_opt_h1b(2021)
    assert classify(timeline, _full(2021), 2025).definitive
    late = classify(timeline, _full(2021), 2025, first_us_entry="2019-08-10")
    assert late.classification == "nonresident" and not late.definitive and late.nonresident_may_flip
    assert late.return_form == "undetermined"
    assert not certain_nonresident(timeline, _full(2021), 2025, first_us_entry="2019-08-10")
    completeness = timeline_completeness(timeline, 2025, first_us_entry="2019-08-10")
    assert completeness  # positive evidence, named


def test_p043_a_count_near_183_needs_a_recount():
    r = classify([P("H-1B", "2024-10-01")], {2025: 150, 2024: 92}, 2025)
    assert r.classification == "nonresident" and not r.definitive
    assert "residency.days_in_us.2025" in r.open_questions
    assert any("183" in m for m in material_reasons(r))


@pytest.mark.parametrize("days_2025, first_day, classification, definitive, start", [
    (365, None, "resident", True, None),                      # present all year: no question
    (345, None, "resident", False, None),                     # the first day present is not known
    (345, "2025-01-21", "dual_status_candidate", True, "2025-01-21"),
])
def test_p043_the_residency_starting_date_is_the_first_day_present(days_2025, first_day, classification,
                                                                  definitive, start):
    # Pub 519 (2025) pp. 9-10: the starting date is "generally the first day you are present in the
    # United States during that calendar year" in which the substantial presence test is met.
    timeline = [P("F-1", "2020-08-15", "2024-12-31"), P("F-1 STEM OPT", "2025-01-01")]
    days = _full(2020)
    days[2025] = days_2025
    r = classify(timeline, days, 2025, first_day_present=first_day)
    assert (r.classification, r.definitive, r.residency_starting_date) == (classification, definitive, start)
    if first_day is None and days_2025 < 365:
        assert "residency.first_day_present" in r.open_questions


def test_p043_irs_example_9_the_split_keys_on_the_first_day_in_the_year():
    # IRS, Tax residency status examples, Example 9: "D's residency starting date is 08-01-2024".
    timeline = [P("F-1", "2018-08-15", "2023-06-30"), P("J-1 researcher", "2024-08-01")]
    days = {2018: 139, 2019: 365, 2020: 366, 2021: 365, 2022: 365, 2023: 181, 2024: 153, 2025: 365}
    r = classify(timeline, days, 2024)
    assert r.classification == "dual_status_candidate" and r.residency_starting_date == "2024-08-01"
    # P-045 audit: a dual-status 2024 stays NOT SUPPORTED (calc op dual_status_return works TY2025 only).
    assert not r.supported and r.unsupported_reason == dual_status_unsupported_reason(2024)
    assert r.unsupported_reason.startswith("NOT SUPPORTED by taxfill: a dual-status 2024")
    assert "works TY2025 only" in r.unsupported_reason and DUAL_STATUS_UNSUPPORTED != r.unsupported_reason
    assert r.return_form == "dual_status"
    assert classify(timeline, days, 2025).classification == "resident"


def test_p043_irs_example_6_is_an_ordinary_nonresident_year_not_a_contradiction():
    # Example 6: "Since the substantial presence test is applied on a year-to-year basis, R is a
    # nonresident for calendar year 2024."
    timeline = [P("B-2", "2023-03-15", "2023-11-14"), P("F-1", "2023-11-15")]
    days = {2023: 292, 2024: 366, 2025: 365}
    assert classify(timeline, days, 2023).classification == "dual_status_candidate"
    r = classify(timeline, days, 2024, prior_year_resident=True)
    assert r.classification == "nonresident" and r.definitive
    assert not r.reasons[0].startswith("CONTRADICTION")
    assert any(x.startswith("AN ORDINARY NONRESIDENT YEAR") for x in r.reasons)


def test_p043_a_green_card_during_the_year_is_dual_status_and_unknown_start_is_unsettled():
    timeline = [P("F-1", "2023-08-25", "2025-05-14")]
    days = {2023: 129, 2024: 366, 2025: 365}
    mid = classify(timeline, days, 2025, is_lawful_permanent_resident=True, lpr_start="2025-05-15")
    assert mid.classification == "dual_status_candidate" and mid.residency_starting_date == "2025-05-15"
    assert not mid.supported
    unknown = classify(timeline, days, 2025, is_lawful_permanent_resident=True)
    assert unknown.classification == "resident" and not unknown.definitive
    assert "immigration.lpr_start" in unknown.open_questions
    settled = classify(timeline, days, 2025, is_lawful_permanent_resident=True, lpr_start="2020-01-01")
    assert (settled.classification, settled.definitive, settled.return_form) == ("resident", True, "1040")


def test_p043_the_first_year_choice_is_refused_until_the_following_year_qualifies():
    # Pub 519 (2025) pp. 10-11: "You cannot file Form 1040 or 1040-SR or the statement until you meet the
    # substantial presence test for 2026."
    arrival = [P("H-1B", "2024-08-15")]
    refused = first_year_choice_status(arrival, {2024: 139}, 2024)
    assert not refused.available and refused.refused_reason
    allowed = first_year_choice_status(arrival, {2024: 139}, 2024, following_year_days=365)
    assert allowed.available and allowed.following_year_spt_met
    assert not allowed.supported and allowed.unsupported_reason.startswith("NOT SUPPORTED")  # a dual-status year
    assert "you may not revoke it without the approval of the IRS" in allowed.conditions
    # Through classify too: the result carries the choice, refused without the following year's days.
    assert classify(arrival, {2024: 139}, 2024).first_year_choice.available is False


# ── P-043: intake, the estimate and file_and_pay refuse safely ─────────────────────────────────

def _visa_profile(timeline: list[VisaPeriod], days: dict[int, int], *, us_person: bool | None = False,
                  lpr_start: date | None = None, first_entry: date | None = None, provenance=US) -> Profile:
    return Profile(
        identity=Identity(
            name=_ans("Avery Example"), us_person=_ans(us_person) if us_person is not None else None,
            lpr_start=_ans(lpr_start) if lpr_start is not None else None,
        ),
        immigration=Immigration(visa_timeline=timeline,
                                first_us_entry=_ans(first_entry) if first_entry is not None else None),
        residency_facts=ResidencyFacts(days_in_us={y: _ans(d, provenance) for y, d in days.items()}),
        household=Household(marital_status=_ans("unmarried"), filing_status=_ans("single")),
    )


def _vp(status: str, start: date, end: date | None = None, sub_status=None) -> VisaPeriod:
    return VisaPeriod(status=status, start=start, end=end, sub_status=sub_status, provenance=US)


def test_p043_intake_blocks_readiness_on_an_unsettled_or_dual_status_answer():
    opt_first = _visa_profile([_vp("F-1", date(2023, 6, 1), sub_status="opt")], {2023: 200, 2024: 350, 2025: 350})
    cl = intake_checklist(opt_first, tax_year=2025)
    assert cl.ready_to_fill_blockers[0] == "residency.undetermined" and not cl.ready_to_fill
    assert "immigration.visa_timeline" in {q.id for q in cl.next_questions}
    arrival = _visa_profile([_vp("H-1B", date(2025, 3, 1))], {2023: 0, 2024: 0, 2025: 300},
                            first_entry=date(2025, 3, 1))
    cl = intake_checklist(arrival, tax_year=2025)
    # P-045 audit: inside calc op dual_status_return's bounds the year routes to that op (no dead end), and readiness
    # waits for the op's inputs (no W-2 or paystub recorded here).
    assert "residency.dual_status_return" in cl.ready_to_fill_blockers and not cl.ready_to_fill
    assert any(n.startswith("2025 reads as a DUAL-STATUS year") and "inside calc op dual_status_return's bounds" in n
               for n in cl.notes)
    no_days = _visa_profile([_vp("H-1B", date(2025, 3, 1))], {})
    assert "residency.undetermined" in intake_checklist(no_days, tax_year=2025).ready_to_fill_blockers


def test_p043_intake_settles_a_recount_once_the_counts_come_from_a_document():
    stated = _visa_profile([_vp("H-1B", date(2024, 1, 1))], {2023: 0, 2024: 0, 2025: 180},
                           first_entry=date(2024, 1, 1))
    cl = intake_checklist(stated, tax_year=2025)
    assert "residency.undetermined" in cl.ready_to_fill_blockers
    assert "residency.days_in_us.recount" in {q.id for q in cl.next_questions}
    documented = _visa_profile([_vp("H-1B", date(2024, 1, 1))], {2023: 0, 2024: 0, 2025: 180},
                               first_entry=date(2024, 1, 1), provenance=I94)
    assert "residency.undetermined" not in intake_checklist(documented, tax_year=2025).ready_to_fill_blockers


def test_p043_a_green_card_holder_with_f1_history_is_asked_the_card_start_never_routed_to_1040nr():
    f1 = [_vp("F-1", date(2022, 8, 1), date(2025, 5, 1))]
    days = {2022: 150, 2023: 330, 2024: 330, 2025: 330}
    no_date = _visa_profile(f1, days, us_person=True)
    cl = intake_checklist(no_date, tax_year=2025)
    assert "residency.undetermined" in cl.ready_to_fill_blockers
    assert "identity.lpr_start" in {q.id for q in cl.next_questions}
    est = estimate_refund(no_date, 2025, IncomeSnapshot(wages=60_000, federal_withholding=8_000))
    assert est.federal_return == "undetermined" and est.residency_definitive is False
    assert est.roadmap.returns_and_forms[0].startswith("Undetermined: Form 1040 (resident alien) or Form 1040-NR")
    assert est.assumptions[0].startswith("RESIDENCY NOT SETTLED") and est.low < est.high
    dated = _visa_profile(f1, days, us_person=True, lpr_start=date(2019, 1, 1))
    est = estimate_refund(dated, 2025, IncomeSnapshot(wages=60_000, federal_withholding=8_000))
    assert (est.federal_return, est.residency_definitive) == ("1040", True)
    assert est.roadmap.returns_and_forms[0] == "Form 1040"
    assert not intake_checklist(dated, tax_year=2025).ready_to_fill_blockers[:1] == ["residency.undetermined"]


def test_p043_an_unknown_residency_is_bracketed_never_routed_to_1040nr():
    # 2025 is the sixth calendar year as a student, or the fifth after a year without a day (IRC 7701(b)(5)(E)(ii)).
    unknown = Profile(identity=Identity(us_person=_ans(False)),
                      immigration=Immigration(visa_timeline=[_vp("F-1", date(2020, 8, 20))]),
                      household=Household(marital_status=_ans("unmarried"), filing_status=_ans("single")))
    est = estimate_refund(unknown, 2025, IncomeSnapshot(wages=40_000, federal_withholding=4_000))
    assert est.federal_return == "undetermined" and est.residency_definitive is None
    assert est.roadmap.returns_and_forms[:2] == [est.roadmap.returns_and_forms[0], "Form 8843"]
    assert est.roadmap.returns_and_forms[0].startswith("Undetermined:")
    assert est.low < est.high and any(a.startswith("RESIDENCY NOT DETERMINED") for a in est.assumptions)


def test_p043_a_settled_nonresident_without_an_exempt_year_files_no_form_8843():
    h1b = _visa_profile([_vp("H-1B", date(2025, 3, 1))], {2023: 0, 2024: 0, 2025: 120},
                        first_entry=date(2025, 3, 1))
    est = estimate_refund(h1b, 2025, IncomeSnapshot(wages=30_000, federal_withholding=3_000))
    assert est.federal_return == "1040-NR" and est.roadmap.returns_and_forms == ["Form 1040-NR"]


def test_p043_dual_status_figures_and_checklists_are_labelled_unsupported():
    arrival = _visa_profile([_vp("H-1B", date(2025, 3, 1))], {2023: 0, 2024: 0, 2025: 300},
                            first_entry=date(2025, 3, 1))
    # P-045 audit: other income puts the year outside calc op dual_status_return's bounds — NOT SUPPORTED, with why.
    est = estimate_refund(arrival, 2025, IncomeSnapshot(wages=60_000, federal_withholding=8_000, interest=40))
    assert est.federal_return == "dual_status"
    assert est.residency_caveat.startswith("NOT SUPPORTED: full-year approximation")
    assert "(interest)" in est.residency_caveat
    assert est.roadmap.returns_and_forms[0].startswith("Form 1040 — NOT SUPPORTED by taxfill")
    assert "Dual Status Return" in est.roadmap.returns_and_forms[0]
    # Wages only: a full-year approximation still, but the route is the op, not a hand-off.
    wages = estimate_refund(arrival, 2025, IncomeSnapshot(wages=60_000, federal_withholding=8_000))
    assert wages.residency_caveat.startswith("FULL-YEAR APPROXIMATION, not the dual-status return")
    assert wages.roadmap.returns_and_forms[0].startswith("Form 1040 — the dual-status RETURN, prepared by calc op")
    out = file_and_pay([FilingManifestItem(form="1040", jurisdiction="federal", tax_year=2025, bottom_line=500,
                                           dual_status=True)])
    ret = out.returns[0]
    assert ret.notes[0].startswith("UNSUPPORTED — this dual-status return was not prepared by taxfill")
    assert '"Other" checkbox' in ret.assemble[0] and '"Dual-Status Return"' in ret.assemble[0]
    assert "Dual Status Stmt" in ret.assemble[1]
    assert any("p519.pdf" in c.url for c in ret.citations)


def test_p043_a_late_form_8843_cites_the_substantial_presence_test_page():
    out = file_and_pay([FilingManifestItem(form="8843", jurisdiction="federal", tax_year=2025, bottom_line=0)])
    text = " ".join(out.returns[0].deadlines)
    assert "If you do not timely file Form 8843, you cannot exclude the days" in text
    assert "irs.gov/individuals/international-taxpayers/substantial-presence-test" in text
    assert "(Form 8843 instructions)" not in text


# ── P-046: FICA follows the status and the residency ───────────────────────────────────────────

def test_p046_an_f1_to_h1b_year_owes_fica_on_the_h1b_part():
    timeline = [P("F-1", "2023-08-01", "2025-09-30"), P("H-1B", "2025-10-01")]
    assert fica_status_change(timeline, 2025) == ("F-1", "H-1B", date(2025, 10, 1))
    assert fica_status_change([P("F-1", "2023-08-01", "2024-09-30"), P("F-1 OPT", "2024-10-01")], 2025) is None
    profile = _visa_profile([_vp("F-1", date(2023, 8, 1), date(2025, 9, 30)), _vp("H-1B", date(2025, 10, 1))],
                            {2023: 150, 2024: 330, 2025: 330}, first_entry=date(2023, 8, 1))
    note = next(n for n in intake_checklist(profile, tax_year=2025).notes if "FICA" in n)
    assert "is OWED, not withheld in error" in note and "H-1B on 2025-10-01" in note
    assert "The exemption does not apply to F-1, J-1, or M-1 students who change" in note
    est = estimate_refund(profile, 2025, IncomeSnapshot(wages=50_000, federal_withholding=5_000,
                                                         ss_withheld_by_employer=[3_100]))
    fica = next(a for a in est.assumptions if "Social Security tax (W-2 box 4)" in a)
    assert "is OWED, not withheld in error" in fica and "only the F-1-period part" in fica
    assert "AT LEAST the" not in fica


def test_p046_a_dependant_class_is_covered_and_refused_as_exempt():
    # Pub 519 (2025) p. 61: F-2 / J-2 / M-2 / Q-3 services "are covered under social security".
    with pytest.raises(ValueError, match="F-2 / J-2 / M-2 / Q-3") as exc:
        employee_fica([{"wages": 20_000, "fica_exempt": True, "visa_status": "F-2"}], year=2025,
                      residency_classification="nonresident")
    assert "No number is given here." in str(exc.value) and "covered under social security" in str(exc.value)
    with pytest.raises(ValueError, match="F-2 / J-2 / M-2 / Q-3"):
        employee_fica([{"wages": 20_000, "fica_exempt": True, "label": "J-2 wages"}], year=2025)
    hint, why = VisaPeriod(status="J-2", start=date(2024, 1, 1), provenance=US).fica_exempt_hint()
    assert hint is False and "covered under social security" in why
    profile = _visa_profile([_vp("F-2", date(2024, 1, 1))], {2024: 300, 2025: 300})
    assert not any("FICA" in n and "EXEMPT" in n for n in intake_checklist(profile, tax_year=2025).notes)


def test_p046_a_non_fjmq_status_is_flagged_and_a_missing_residency_answer_too():
    r = employee_fica([{"wages": 10_000, "fica_exempt": True, "visa_status": "H-1B"}], year=2025,
                      residency_classification="nonresident")
    assert r.segments[0].exempt_reason.startswith("fica_exempt per your judgment. CHECK: visa_status 'H-1B'")
    with pytest.raises(ValueError, match="not an F, J, M or Q status"):
        employee_fica([{"wages": 10_000, "fica_exempt": True, "visa_status": "H-1B",
                        "exempt_basis": "fjmq_nonresident"}], year=2025)
    unchecked = employee_fica([{"wages": 10_000, "fica_exempt": True, "visa_status": "F-1"}], year=2025)
    assert "CHECK: residency_classification was not given" in unchecked.work
    assert "immigration law" in unchecked.segments[0].exempt_reason and "USCIS" in unchecked.segments[0].exempt_reason


def test_p046_a_resident_with_opt_wages_is_told_fica_is_owed():
    # Pub 519 ch. 8: withheld "if you are considered a resident alien ... even though your nonimmigrant
    # classification ... remains the same"; the FICA page: not for students "who become resident aliens".
    profile = _visa_profile([_vp("F-1", date(2019, 8, 15), date(2024, 12, 31)),
                             _vp("F-1", date(2025, 1, 1), sub_status="opt")],
                            _full(2019), first_entry=date(2019, 8, 15))
    note = next(n for n in intake_checklist(profile, tax_year=2025).notes if "FICA" in n)
    assert note.startswith("FICA: because your residency result is RESIDENT alien")
    assert "become resident aliens" in note and "owed, not withheld in error" in note
