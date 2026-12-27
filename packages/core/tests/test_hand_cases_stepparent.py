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
    assert _estimate(lee, year, **care).point == back
