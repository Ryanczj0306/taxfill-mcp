"""A stepchild on the return of the stepparent alone, and a foster child, who did not live with the filer.

IRC 152(c)(1)(B): a qualifying child has the same home for more than half of the year. 152(e) excuses the noncustodial parent alone, and
"parent" does not "include a stepparent or foster parent" (Instructions for Form 1040 (2025), p. 21). What is left is the qualifying
relative (p. 19, Step 4): the credit of 500, no child tax credit, no earned income credit, and no head of household (IRC 2(b)(1)(A)).

60,000 of wages, 5,000 withheld, single. 2025: 44,250 at 5,075, so 75 owed, or 425 back with the 500. 2026: 43,900, row 43,900 to 43,950:
1,240 + 12% x (43,925 - 12,400) = 5,023, so 23 owed, or 477 back."""
from __future__ import annotations

from datetime import date

import pytest
from test_compute_household import answered, person, row, worked
from test_estimate_facts_dec23 import SUPPORTED, US, _amount, _estimate, _figures, _filer, _says, _spouse

from taxfill_core.intake import intake_checklist
from taxfill_core.return_answers import return_questions
from taxfill_core.schemas.profile import Dependent

PAY = dict(wages=60_000, federal_withholding=5_000)
YEARS = pytest.mark.parametrize("year, nothing, credit", [(2025, -75, 425), (2026, -23, 477)])
OUTSIDERS = pytest.mark.parametrize("what", ["stepchild", "wife's son", "foster child"])
SHARED = dict(income_under_limit=True, paid_most_support=False, multiple_support=True)


def _lee(what, year=2025, age=10, **facts):
    return Dependent(name="Lee", relationship=what, dob=date(year - age, 5, 5), has_ssn=True, provenance=US,
                     **(dict(lived_with_you=False, is_us_citizen_national_or_resident=True) | facts))


@OUTSIDERS
@YEARS
def test_all_that_is_recorded_brings_the_credit_for_other_dependents(year, nothing, credit, what):
    for facts in (SUPPORTED, SHARED):
        est = _estimate(_filer("single", _lee(what, year, can_be_claimed=True, **facts)), year, **PAY)
        assert _figures(est) == (credit,) * 3
        assert _says(est, "did not live with you", "152(c)(1)(B)", "counts the $500 credit for other dependents, by what you recorded")
        assert not _says(est, "only if that parent signs Form 8332")
    # Who is no more than a resident of Canada or Mexico brings no credit, and no sentence says so.
    est = _estimate(_filer("single", _lee(what, year, can_be_claimed=True, only_resident_of_canada_or_mexico=True, **SUPPORTED)), year, **PAY)
    assert _figures(est) == (nothing,) * 3 and not _says(est, "counts the $500 credit")


@OUTSIDERS
@YEARS
@pytest.mark.parametrize("facts", [
    dict(can_be_claimed=False), dict(can_be_claimed=True, income_under_limit=False), dict(can_be_claimed=True, paid_most_support=False),
    dict(released_to_other_parent=True), dict(can_be_claimed=False, **SUPPORTED),
])
def test_a_recorded_no_brings_nothing(year, nothing, credit, what, facts):
    est = _estimate(_filer("single", _lee(what, year, **facts)), year, **PAY)
    assert _figures(est) == (nothing,) * 3 and _says(est, "Not counted as your dependent: one person")


@OUTSIDERS
@YEARS
@pytest.mark.parametrize("facts, missing", [
    ({}, "can_be_claimed, income_under_limit and paid_most_support"),
    (dict(can_be_claimed=True), "income_under_limit and paid_most_support"),
    (SUPPORTED, "can_be_claimed"), (dict(can_be_claimed=True, income_under_limit=True), "paid_most_support"),
])
def test_what_is_not_recorded_stays_in_the_range(year, nothing, credit, what, facts, missing):
    est = _estimate(_filer("single", _lee(what, year, **facts)), year, **PAY)
    assert _figures(est) == (nothing, nothing, credit)
    under = {2025: "$5,200", 2026: "$5,300"}[year]
    assert _says(est, f"(household.dependents, {missing})", f"under {under},", f"a refund of about ${credit}", "The range holds that figure")
    assert _says(est, "Form 8332 does not change that")


def test_on_a_joint_return_the_form_counts_for_the_parent_of_the_two():
    # 28,500 at 2,946 for the couple: 2,054 back, and 2,200 for the child.
    def figures(what, **facts):
        return _figures(_estimate(_filer("married_filing_jointly", _lee(what, **facts), spouse=_spouse()), 2025, **PAY))
    assert figures("stepchild", can_be_claimed=True) == (4_254,) * 3
    assert figures("stepchild") == (2_054, 4_254, 4_254)  # as for an own child: whether the form was signed is open
    assert figures("foster child", can_be_claimed=True, **SUPPORTED) == (2_554,) * 3  # and no foster parent is a parent


@pytest.mark.parametrize("what", ["grandchild", "sister", "nephew"])
def test_the_other_relatives_never_had_the_child_tax_credit(what):
    assert _figures(_estimate(_filer("single", _lee(what, can_be_claimed=True, **SUPPORTED)), 2025, **PAY)) == (425,) * 3


def test_a_grown_stepchild_is_a_relative_as_before():
    grown = _lee("stepchild", age=30, can_be_claimed=True)
    est = _estimate(_filer("single", grown), 2025, **PAY)
    assert _figures(est) == (-75, 425, 425) and not _says(est, "Form 8332 does not change that")


def test_nobody_is_head_of_household_or_has_the_earned_income_credit_for_the_child():
    lee = _lee("stepchild", can_be_claimed=True, **SUPPORTED)
    est = _estimate(_filer(None, lee, paid_home_cost=True), 2025, wages=30_000, federal_withholding=1_000)
    assert est.filing_status_used == "single" and not _amount(est, "eitc")
    assert _figures(est) == (25,) * 3  # 14,250 at 1,475 less 500


def test_two_open_children_have_a_sentence_and_a_figure_each():
    released = _lee("stepchild", lived_with_you=True, can_be_claimed=False, released_to_other_parent=True)
    est = _estimate(_filer(None, _lee("stepchild"), released, paid_home_cost=True), 2025, **PAY)
    # Head of household for the released child: 36,375 at 4,025, 975 back. With the other child as a relative 1,475.
    assert _figures(est) == (-75, -75, 1_475)
    assert _says(est, "a parent comes before a stepparent", "$975 as head of household")
    assert _says(est, "Form 8332 does not change that", "it comes to a refund of about $425")


@pytest.mark.parametrize("facts", [dict(can_be_claimed=True), {}])
def test_two_children_elsewhere_are_counted_in_one_sentence(facts):
    est = _estimate(_filer("single", _lee("stepchild", **facts), _lee("foster child", age=8, **facts)), 2025, **PAY)
    assert _figures(est) == (-75, -75, 925) and _says(est, "2 of your stepchildren and foster children did not live with you")


# ── the return calculator reads the same rule ────────────────────────────────
def _given(what, year, **says):
    return person(row(what, f"{year - 10}-05-05"), year=year, wages=60_000, withheld=5_000,
                  says={f"dependent_1.{q}": v for q, v in (dict(lived_with_you=False) | says).items()})


FOSTER = dict(placed_by_agency=True)


@pytest.mark.parametrize("what, more", [("stepchild", {}), ("foster_child", FOSTER)])
@YEARS
def test_the_return_has_the_same_figures(tmp_path, year, nothing, credit, what, more):
    done, back, _ = worked(tmp_path / "yes", _given(what, year, can_be_claimed=True, **SUPPORTED, **more))
    assert (done.filing_status, back) == ("single", credit)
    for i, no in enumerate((dict(can_be_claimed=False), dict(can_be_claimed=True, income_under_limit=False))):
        done, back, _ = worked(tmp_path / str(i), _given(what, year, **no, **more))
        assert (done.filing_status, back) == ("single", nothing)


def test_the_return_asks_first_whose_child_it_is_and_in_the_words_for_a_relative(tmp_path):
    result, _, ws = answered(tmp_path, _given("stepchild", 2025), stop=("can_be_claimed",))
    assert [p.params["question"] for p in result.problems if p.code == "question_open"] == ["can_be_claimed"]
    asked, = [q for q in return_questions(ws).questions if q.key == "dependent_1.can_be_claimed"]
    assert asked.variant == "no_parent_elsewhere"


def test_an_own_child_elsewhere_is_still_not_worked_out(tmp_path):
    result, _, _ = answered(tmp_path, _given("child", 2025, can_be_claimed=True))
    assert "child_elsewhere_not_covered" in [p.code for p in result.problems]


# ── married, without the spouse on the return ────────────────────────────────
# "In the case of the remarriage of a parent, support of a child received from the parent's spouse shall be treated as received from the
# parent": IRC 152(d)(5)(A)(ii). The stepparent alone has not paid for more than half then. A separate return has the figures of a single one.
AWAY, GROWN = {}, dict(age=25, lived_with_you=True, full_time_student=False, permanently_disabled=False)


@YEARS
@pytest.mark.parametrize("facts", [AWAY, GROWN, dict(age=30)])
def test_what_a_stepparent_pays_counts_as_paid_by_the_parent(year, nothing, credit, facts):
    lee = _lee("stepchild", year, can_be_claimed=True, **SUPPORTED, **facts)
    est = _estimate(_filer("married_filing_separately", lee, spouse=_spouse()), year, **PAY)
    assert (est.point, est.high) == (nothing, credit)
    assert _says(est, "152(d)(5)(A)(ii)", "If your spouse is not the parent", f"a refund of about ${credit}", "The range holds that figure")
    assert not _says(est, "counts the $500 credit")


@pytest.mark.parametrize("no", [dict(can_be_claimed=False), dict(income_under_limit=False), dict(paid_most_support=False)])
def test_with_another_no_nothing_hangs_on_whose_child_it_is(no):
    lee = _lee("stepchild", **(dict(can_be_claimed=True) | SUPPORTED | no))
    est = _estimate(_filer("married_filing_separately", lee, spouse=_spouse()), 2025, **PAY)
    assert (est.point, est.high) == (-75, -75) and not _says(est, "If your spouse is not the parent")


def test_a_recorded_yes_outweighs_a_form_that_says_nothing_about_a_grown_child():
    lee = _lee("stepchild", age=30, can_be_claimed=True, released_to_other_parent=True, **SUPPORTED)
    est = _estimate(_filer("married_filing_separately", lee, spouse=_spouse()), 2025, **PAY)
    assert (est.point, est.high) == (-75, 425)


def test_a_foster_child_of_a_married_person_has_no_such_rule():
    lee = _lee("foster child", can_be_claimed=True, **SUPPORTED)
    est = _estimate(_filer("married_filing_separately", lee, spouse=_spouse()), 2025, **PAY)
    assert (est.point, est.high) == (425, 425)


@pytest.mark.parametrize("year, head", [(2025, 3_175), (2026, 3_249)])
def test_head_of_household_after_six_months_apart_through_another_child(year, head):
    # The own child at home: 36,375 at 4,025 less 2,200. 2026: 35,850 at 3,951 less 2,200. The spouse is still the stepchild's parent.
    kid = _lee("child", year, lived_with_you=True, can_be_claimed=True)
    lee = _lee("stepchild", year, can_be_claimed=True, **SUPPORTED)
    est = _estimate(_filer("head_of_household", kid, lee, spouse=_spouse(), apart_last_six_months=True, paid_home_cost=True), year, **PAY)
    assert (est.point, est.high) == (head, head + 500)


@pytest.mark.parametrize("year, separate, joint", [(2025, -75, 4_254), (2026, -23, 4_357)])
def test_a_couple_without_a_status_has_the_child_on_the_joint_return_alone(year, separate, joint):
    est = _estimate(_filer(None, _lee("stepchild", year, can_be_claimed=True), spouse=_spouse()), year, **PAY)
    assert _figures(est) == (separate, joint, joint)
    assert {c.status: c.bottom_line for c in est.comparison.candidates} == {
        "married_filing_jointly": joint, "married_filing_separately": separate}
    assert _says(est, "Your stepchild counts here only on a joint return", "152(d)(5)(A)(ii)")


def _separate(year, facts, **says):
    return person(row("stepchild", f"{year - facts.get('age', 10)}-05-05"), year=year, wages=60_000, withheld=5_000, marital="married",
                  spouse="citizen", status="married_filing_separately",
                  says={f"dependent_1.{q}": v for q, v in (dict(lived_with_you=False, can_be_claimed=True) | SUPPORTED | says).items()})


@YEARS
@pytest.mark.parametrize("facts, says", [(AWAY, {}), (GROWN, dict(lived_with_you=True)), (dict(age=30), {})])
def test_the_separate_return_has_no_credit_and_asks_nothing_more(tmp_path, year, nothing, credit, facts, says):
    done, back, _ = worked(tmp_path / "told", _separate(year, facts, **says))
    assert (done.filing_status, back) == ("married_filing_separately", nothing)
    assert ("not_a_dependent", {"person": "dependent_1", "question": "relation"}) in [(n.code, n.params) for n in done.notes]
    given = _separate(year, facts, **says)
    for question in ("can_be_claimed", *SUPPORTED):
        del given[1]["return_answers"][f"dependent_1.{question}"]
    _, back, seen = worked(tmp_path / "asked", given)
    assert back == nothing and not {f"dependent_1.{q}" for q in ("can_be_claimed", *SUPPORTED)} & set(seen)


def test_the_intake_does_not_send_a_stepparent_to_form_8332():
    def words(what):
        place = "household.dependents[0].can_be_claimed"
        question, = [q for q in intake_checklist(_filer("single", _lee(what)), tax_year=2025).next_questions if q.id == place]
        return question.disambiguation
    for what in ("stepchild", "foster child"):
        assert "Form 8332 counts only for a parent" in words(what) and not words(what).startswith("Yes if")
    assert words("child").startswith("Yes if the parent with whom Lee lived signed Form 8332 for you")
