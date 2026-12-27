"""A child at home whom somebody else lists, on the return of a person who is no parent: who has head of household, the earned income
credit and the credit for care. The cases and their figures are in data/hand_cases_stepparent, worked from the instructions."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml
from test_compute_household import DAY, answered, person, row, with_care, worked
from test_estimate_facts_dec23 import US, _amount, _estimate, _figures, _filer, _says, _spouse

from taxfill_core.intake import intake_checklist
from taxfill_core.return_answers import return_questions
from taxfill_core.schemas.profile import Dependent

CASES = {c["id"][:4]: c for c in yaml.safe_load(
    (Path(__file__).parent / "data" / "hand_cases_stepparent" / "cases.yaml").read_text(encoding="utf-8"))}
CASE = pytest.mark.parametrize("case", CASES.values(), ids=lambda c: c["id"])
YEARS = pytest.mark.parametrize("year", [2025, 2026])


def _apart(case):
    return case["child"] == "stepchild" and bool(case.get("apart"))


def _given(case, year, says=None):
    """The files of the calculator."""
    said = {f"dependent_1.{q}": v for q, v in (says or case["says"]).items()}
    couple = {}
    if case.get("joint") or _apart(case):
        couple = dict(marital="married", spouse="citizen", spouse_born="1991-05-05", status=case["status"])
        said |= {f"taxpayer.{q}": _apart(case) for q in ("apart_last_six_months", "separated_from_spouse")}
    return person(row(case["child"], f"{year - 10}-05-05"), year=year, wages=20000, withheld=0, says=said, **couple)


def _told(case, year, status=None, **facts):
    """The profile of the estimate."""
    kid = Dependent(name="Lee", relationship=case["child"], dob=date(year - 10, 5, 5), has_ssn=True, provenance=US,
                    is_us_citizen_national_or_resident=True, lived_with_you=True, **(case["says"] | facts))
    couple = dict(spouse=_spouse(), apart_last_six_months=_apart(case)) if case.get("joint") or _apart(case) else {}
    return _filer(status, kid, paid_home_cost=True, **couple)


@YEARS
@CASE
def test_the_return(tmp_path, case, year):
    done, back, _ = worked(tmp_path, _given(case, year))
    assert (done.filing_status, back) == (case["status"], case["back"][year])
    assert ("27a" in done.forms["f1040"]) == (back > 0)


@YEARS
@CASE
def test_who_comes_first_is_asked_only_of_a_stepparent_alone(tmp_path, case, year):
    says = {q: v for q, v in case["says"].items() if q != "who_comes_first"}
    result, _, ws = answered(tmp_path, _given(case, year, says), stop=("who_comes_first",))
    asked = [q.variant for q in return_questions(ws, today=DAY[year]).questions if q.key == "dependent_1.who_comes_first"]
    assert asked == ["not_a_parent"] * case["asked"]
    left = [p.params["question"] for p in result.problems if p.code == "question_open"]
    assert left == ["who_comes_first"] * case["asked"]  # and so there is no figure


@YEARS
@CASE
def test_the_estimate(case, year):
    est = _estimate(_told(case, year, case["status"]), year, wages=20_000, federal_withholding=0)
    back = case["back"][year]
    assert (est.point, est.high, est.filing_status_used) == (back, back, case["status"])
    # The low end of a separate return is the spouse who itemizes, which nobody recorded.
    assert (est.low == back) == (case["status"] != "married_filing_separately")


@pytest.mark.parametrize("no", [False, None])  # the form alone says that the stepparent cannot list the child
@pytest.mark.parametrize("year, owed, back", [(2025, -428, 4_328), (2026, -393, 4_427)])
def test_the_estimate_gives_nothing_until_it_is_recorded_who_comes_first(year, owed, back, no):
    case, said = CASES["st01"], dict(who_comes_first=None, can_be_claimed=no)
    est = _estimate(_told(case, year, **said), year, wages=20_000, federal_withholding=0)
    assert (_figures(est), est.filing_status_used, _amount(est, "eitc")) == ((owed, owed, back), "single", 0)
    assert _says(est, "a parent comes before a stepparent", "152(c)(4)", "who_comes_first", f"${back:,} as head of household")
    # With the confirmed status the range holds the return without it, and the first note says what is missing.
    est = _estimate(_told(case, year, case["status"], **said), year, wages=20_000, federal_withholding=0)
    assert (est.low, est.high, _amount(est, "eitc")) == (owed, back, 0)
    assert _says(est, "CHECK YOUR FILING STATUS", "who_comes_first", f"${-owed:,} as single")
    # Nothing is open once it is recorded.
    est = _estimate(_told(case, year), year, wages=20_000, federal_withholding=0)
    assert est.point == back and not _says(est, "a parent comes before a stepparent")


@pytest.mark.parametrize("year, separate, without_deduction, back", [(2025, -428, -2_165, 4_328), (2026, -393, -2_155, 4_427)])
def test_the_range_of_a_married_person_holds_the_separate_return(year, separate, without_deduction, back):
    # Apart for six months, head of household confirmed. If a parent comes first the return is a separate one, st11. Its low end is
    # the spouse who itemizes, without a standard deduction: 1,192.50 + 12% x (20,025 - 11,925); 1,240 + 12% x (20,025 - 12,400).
    told = _told(CASES["st10"], year, "head_of_household", who_comes_first=None)
    est = _estimate(told, year, wages=20_000, federal_withholding=0)
    assert _figures(est) == (without_deduction, 0, back) and est.low <= separate
    assert _says(est, "CHECK YOUR FILING STATUS", f"${-separate:,} as married filing separately")
    # At 60,000 a joint return owes less than any other here: 2,946 and 2,843. The note names it, so the range holds it too.
    assert _estimate(told, year, wages=60_000, federal_withholding=0).high == {2025: -2_946, 2026: -2_843}[year]


def test_an_own_child_opens_the_status_whoever_comes_first_for_the_stepchild():
    told = _told(CASES["st10"], 2025, "head_of_household", who_comes_first=None)
    told.household.dependents.append(told.household.dependents[0].model_copy(update=dict(
        name="Ann", relationship="child", can_be_claimed=True, released_to_other_parent=False)))
    # Nothing is owed in either case: 4,328 + 1,700, or with the stepchild 7,152 + 1,700.
    est = _estimate(told, 2025, wages=20_000, federal_withholding=0)
    assert _figures(est) == (6_028, 6_028, 8_852)


@pytest.mark.parametrize("what", ["grandchild", "sister", "nephew", "foster child"])
@pytest.mark.parametrize("year, owed", [(2025, -428), (2026, -393)])
def test_the_form_alone_gives_no_other_relative_the_credit(year, owed, what):
    # Nobody recorded whether the filer can claim the child. The form says that a parent does, and the earned income credit was given.
    case = CASES["st07"] | {"child": what}
    est = _estimate(_told(case, year, can_be_claimed=None, released_to_other_parent=True), year, wages=20_000, federal_withholding=0)
    assert (_figures(est), est.filing_status_used) == ((owed,) * 3, "single") and _says(est, "somebody else has the claim")


def test_the_intake_asks_it_in_words_for_a_stepparent():
    def asked(case, **facts):
        place = "household.dependents[0].who_comes_first"
        return [q for q in intake_checklist(_told(CASES[case], 2025, **facts), tax_year=2025).next_questions if q.id == place]

    question, = asked("st01", who_comes_first=None)
    assert "come before you" in question.prompt and "same AGI as you or a higher one" in question.disambiguation
    # Pub. 596 (2025), Example 7: a parent whose own income is too high for the credit still comes first.
    assert "whether that parent would get any of these does not matter" in question.disambiguation
    assert "or could" not in question.disambiguation
    assert not asked("st01") and not asked("st06") and not asked("st07") and not asked("st09")


@pytest.mark.parametrize("year, back", [(2025, 775), (2026, 849)])
def test_a_stepparent_has_no_credit_for_the_care_of_a_released_child(tmp_path, year, back):
    # 70,000 as head of household: 46,375 and 45,850 of taxable income, 5,225 and 5,151 of tax, 6,000 withheld. A parent would
    # have 600 or 1,050 more: "You were the child's custodial parent" (Instructions for Form 2441 (2025), p. 1; IRC 21(e)(5)).
    says = {f"dependent_1.{q}": v for q, v in CASES["st01"]["says"].items()}
    done, got, _ = worked(tmp_path, with_care(row("stepchild", f"{year - 5}-04-04"), cost=5000, year=year, says=says))
    assert (done.filing_status, got) == ("head_of_household", back) and "f2441" not in done.forms
    young = dict(dob=date(year - 5, 4, 4))
    lee = _told(CASES["st01"], year, "head_of_household")
    lee.household.dependents[0] = lee.household.dependents[0].model_copy(update=young)
    care = dict(wages=70_000, federal_withholding=6_000, dependent_care_expenses=3_000, dependent_care_persons=1)
    est = _estimate(lee, year, **care)
    assert est.point == back
    assert _says(est, "One parent let the other claim your stepchild by Form 8332", "The credit for care is the parent's alone (IRC 21(e)(5))")
    assert not _says(est, "the child care credit still go")


def test_the_sentence_about_the_form_names_the_credit_for_care_to_a_parent_only():
    def said(case):
        return _estimate(_told(CASES[case], 2025), 2025, wages=20_000, federal_withholding=0)

    for case in ("st06", "st09"):  # a parent, and a joint return with one
        assert _says(said(case), "the child care credit still go by the child who lived with you")
        assert not _says(said(case), "the parent's alone")
    assert not _says(said("st01"), "the child care credit still go") and _says(said("st01"), "the parent's alone")


def test_a_parent_who_would_get_nothing_still_comes_first_in_the_words_of_the_estimate():
    est = _estimate(_told(CASES["st01"], 2025, who_comes_first=None), 2025, wages=20_000, federal_withholding=0)
    assert _says(est, "Whether that parent would get any of these does not matter") and not _says(est, "or who could")
    words = Dependent.model_fields["who_comes_first"].description
    assert "whether that parent would get any of these does not matter" in words and "or could" not in words
