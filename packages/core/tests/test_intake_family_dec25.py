"""The questions of intake_checklist about the family (2026-12-25): each part of the official test, only of whom it can concern.

Everybody is fictional. Pages are those of the Instructions for Form 1040 (2025)."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_checked_dec25 import _alien, _days, _stay
from test_estimate_facts_dec23 import SUPPORTED, _child, _filer, _spouse

from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.intake import intake_checklist

HOME = {"lived_with_you": True}
MINE = HOME | {"can_be_claimed": True}


def _asked(profile, start="household.dependents[0].", year=2025):
    return [q.id.removeprefix(start) for q in intake_checklist(profile, tax_year=year).next_questions if q.id.startswith(start)]


def _question(profile, id_, year=2025):
    return next(q for q in intake_checklist(profile, tax_year=year).next_questions if q.id == id_)


@pytest.mark.parametrize("born, relationship, facts, asked", [
    ("2015-05-05", None, {}, ["relationship", "lived_with_you"]),
    ("2015-05-05", "child", HOME, ["can_be_claimed"]), ("2015-05-05", "child", MINE, []),
    # Form 8332 (p. 20), and who comes first without it (p. 21).
    ("2015-05-05", "child", HOME | {"can_be_claimed": False}, ["released_to_other_parent"]),
    ("2015-05-05", "child", HOME | {"can_be_claimed": False, "released_to_other_parent": False}, ["who_comes_first"]),
    ("2015-05-05", "child", {"lived_with_you": False}, ["can_be_claimed"]),
    ("2015-05-05", "foster child", MINE, ["placed_by_agency"]),
    # Support and a joint return from 16 on, school from 19 to 23 (pp. 17-18).
    ("2010-05-05", "child", MINE, []), ("2009-05-05", "child", MINE, ["supports_self", "joint_return"]),
    # At 20 the likely answer is "no student": the questions of a relative follow, and the health of a child at any age.
    ("2005-05-05", "child", MINE | {"full_time_student": True}, ["supports_self", "joint_return"]),
    ("1995-05-05", "child", MINE | {"permanently_disabled": False}, ["joint_return", "income_under_limit", "paid_most_support"]),
    # A relative: income, support, Form 2120 (pp. 19 and 21); a friend: all year at home.
    ("1950-05-05", "mother", MINE, ["income_under_limit", "paid_most_support"]),
    ("1950-05-05", "mother", MINE | {"income_under_limit": True, "paid_most_support": False}, ["multiple_support"]),
    ("1950-05-05", "mother", MINE | {"income_under_limit": False}, []), ("1950-05-05", "mother", MINE | SUPPORTED, []),
    ("1990-05-05", "friend", MINE | SUPPORTED, ["lived_all_year"]),
    ("2020-05-05", "partner's child", HOME, ["lived_all_year", "income_under_limit", "paid_most_support", "can_be_claimed"]),
    ("2020-05-05", "other", MINE | SUPPORTED, ["lived_all_year"]),
    # A word that does not tell is asked again, and the rest follows from the answer.
    ("2020-05-05", "relative", HOME, ["relationship"]), ("2020-05-05", "ward", {}, ["relationship", "lived_with_you"]),
])
def test_each_person_is_asked_what_their_place_in_the_test_needs(born, relationship, facts, asked):
    child = _child(born, **facts).model_copy(update={"relationship": relationship})
    assert _asked(_filer("single", child)) == asked
    # Without a tax year no age is known, and nothing of it is asked.
    assert set(_asked(_filer("single", child), year=None)) <= {"has_ssn", "dob"}


def test_the_question_of_the_relationship_names_the_words_to_use():
    asked = _question(_filer("single", _child("2020-05-05").model_copy(update={"relationship": None})), "household.dependents[0].relationship")
    assert all(word in asked.disambiguation for word in ("stepchild", "partner's child", "aunt", "other"))
    asked = _question(_filer("single", _child("2020-05-05").model_copy(update={"relationship": "ward"})), "household.dependents[0].relationship")
    assert "\"ward\"" in asked.prompt
    # Of a partner's child: whether a parent has the claim (p. 19, Step 4).
    child = _child("2020-05-05", **HOME, lived_all_year=True, **SUPPORTED).model_copy(update={"relationship": "partner's child"})
    assert "qualifying child of another" in _question(_filer("single", child), "household.dependents[0].can_be_claimed").disambiguation


def test_a_couple_is_not_asked_whether_the_child_in_their_home_is_theirs_to_claim():
    child = _child("2015-05-05", **HOME)
    assert _asked(_filer("married_filing_jointly", child, spouse=_spouse())) == []
    assert _asked(_filer("married_filing_separately", child, spouse=_spouse(), spouses_lived_apart_all_year=True)) == ["can_be_claimed"]


def test_a_person_without_a_number_is_asked_for_the_u_s_status():
    child = _child("2015-05-05", **MINE).model_copy(update={"has_ssn": False, "is_us_citizen_national_or_resident": None})
    asked = _question(_filer("single", child), "household.dependents[0].is_us_citizen_national_or_resident")
    assert "Canada or Mexico" in asked.prompt


def test_head_of_household_is_not_asked_when_nobody_listed_can_open_it():
    def household(**facts):
        profile = _filer(None, _child("2015-05-05", **facts))
        return [i for i in _asked(profile, "household.") if i in ("hoh_qualifying_person", "filing_status")]
    assert household(**MINE) == ["hoh_qualifying_person"]
    # The child lived with the other parent (p. 14, Test 2): single, and the status is confirmed at once.
    away = _filer(None, _child("2015-05-05", lived_with_you=False, can_be_claimed=True))
    assert household(lived_with_you=False, can_be_claimed=True) == ["filing_status"]
    assert "you file as single" in _question(away, "household.filing_status").prompt
    kept = _filer(None, _child("2015-05-05", **MINE), paid_home_cost=True)
    assert "head of household" in _question(kept, "household.filing_status").prompt


def test_a_spouse_who_died():
    def widowed(born="1960-12-20", **facts):
        return _filer(None, spouse=_spouse(born), marital_status="widowed", **facts)
    # After the end of the year: married for it, and the home of a child decides nothing (p. 12).
    after = widowed(spouse_death_year=2026)
    assert "married for 2025" in _question(after, "household.filing_status").prompt
    assert "household.maintained_home_for_dependent_child" not in _asked(after, "")
    # The day is asked of a spouse who would have reached 65 in the year of death (p. 33), and of nobody else.
    assert "household.spouse_died_on" in _asked(widowed(spouse_death_year=2025), "")
    for other in (widowed("1950-05-05", spouse_death_year=2025), widowed(spouse_death_year=2024),
                  widowed(spouse_died_on=date(2025, 3, 1))):
        assert not {"household.spouse_died_on", "household.spouse_death_year"} & set(_asked(other, ""))


def test_a_widowed_person_whose_child_opens_no_status_of_a_surviving_spouse():
    # p. 15, item 2: a child by Form 8332 with the other parent opens head of household only, and one who supports themself nothing.
    def widowed(facts, **household):
        child = _child("2008-05-05", **HOME, lived_all_year=True, **facts)
        return _filer(None, child, spouse=_spouse(), marital_status="widowed", spouse_death_year=2024, **household)
    home, released, alone = "household.maintained_home_for_dependent_child", dict(can_be_claimed=False, released_to_other_parent=True), dict(supports_self=True)
    assert home in _asked(widowed({}), "") and home not in _asked(widowed(released), "") + _asked(widowed(alone), "")
    assert "household.paid_home_cost" in _asked(widowed(released), "") and "household.paid_home_cost" not in _asked(widowed(alone), "")

    def said(profile):
        return _question(profile, "household.filing_status").prompt
    assert "file as head of household" in said(widowed(released, paid_home_cost=True))
    assert "file as single" in said(widowed(released, paid_home_cost=False)) and "file as single" in said(widowed(alone))
    assert "file as single" in said(widowed(alone, maintained_home_for_dependent_child=True))
    assert "as a qualifying surviving spouse" in said(widowed({}, paid_home_cost=True))


def test_spouses_who_may_have_lived_apart():
    def asked(status=None, *people, **facts):
        ids = _asked(_filer(status, *people, spouse=_spouse(), **facts), "household.")
        return [i for i in ids if i in ("apart_last_six_months", "paid_home_cost")]
    child = _child("2015-05-05", **MINE)
    assert asked(None, child) == asked("married_filing_separately", child) == ["apart_last_six_months"]
    assert asked(None, child, apart_last_six_months=True) == ["paid_home_cost"]
    # A joint return, no child at home, or the answer no: nothing hangs on it.
    assert asked("married_filing_jointly", child) == asked() == asked(None, child, apart_last_six_months=False) == []


def test_a_filer_whom_a_parent_may_claim():
    def asked(born="2004-05-05", *people, **me):
        return _asked(_filer("single", *people, born=born, me=me), "identity.")
    assert "claimed_as_dependent" in asked() and "claimed_as_dependent" not in asked("1990-05-05")
    assert {"claimed_on_another_return", "claimant_has_to_file"} <= set(asked(claimed_as_dependent=True))
    assert "claimant_has_to_file" not in asked(claimed_as_dependent=True, claimed_on_another_return=True)
    # The earned income credit without a child begins at 25, so only a young parent is asked (IRC 32(c)(1)).
    child = _child("2023-05-05", **MINE)
    assert "eic_child_of_another" in asked("2004-05-05", child) and "eic_child_of_another" not in asked()
    assert "eic_other_has_to_file" in asked("2004-05-05", child, eic_child_of_another=True)


def test_the_home_country_of_a_nonresident_with_a_dependent():
    def asked(*people):
        return _asked(_alien("Brazil", _stay("H-1B", "2025-10-01"), days=_days(y2023=0, y2024=0, y2025=92), children=list(people)), "residency.")
    assert "home_country" in asked(_child("2015-05-05")) and "home_country" not in asked()


def test_the_words_about_accounts_care_and_state_tax():
    couple = _filer("married_filing_jointly", _child("2020-05-05", **MINE), spouse=_spouse())
    assert "did you or your spouse have any bank" in _question(couple, "income_documents.foreign_accounts").prompt
    assert "did you have any bank" in _question(_filer("single"), "income_documents.foreign_accounts").prompt
    assert "your own child under 19" in _question(couple, "household.dependent_care").disambiguation
    # Instructions for Schedule A (2025), line 5a: "State and local income taxes paid in 2025 for a prior year".
    assert "with a state return for 2024 or an earlier year" in _question(couple, "deductions_and_payments.itemizable_items").prompt
    assert "marked as an extension payment" in _question(couple, "deductions_and_payments.extension").prompt


def test_a_release_settles_who_counts_a_child_who_is_no_citizen():
    # The parent who signs Form 8332 is the one with whom the child lived (p. 20), so nobody has to say who comes first.
    def child(**facts):
        return _filer("single", _child("2015-05-05", **HOME, is_us_citizen_national_or_resident=False, **facts))
    assert _asked(child()) == ["can_be_claimed"] and _asked(child(can_be_claimed=False)) == ["who_comes_first"]
    asked = _question(child(), "household.dependents[0].can_be_claimed")
    assert asked.prompt == "Can you be the one for whom Kid counts as a child for 2025?" and "head of household" in asked.why
    assert _asked(child(released_to_other_parent=True)) == _asked(child(can_be_claimed=False, released_to_other_parent=True)) == []


def test_a_child_who_pays_their_own_support_and_whom_somebody_else_claims():
    # The earned income credit leaves out who pays for the child (IRC 32(c)(3)(A)), so the child of 17 is no dependent and still
    # brings it, unless somebody else has the claim by right: that hangs on the two answers.
    def child(**facts):
        return _filer("single", _child("2008-05-05", **HOME, supports_self=True, **facts))
    first = "who_comes_first"
    assert _asked(child()) == ["joint_return", "can_be_claimed"] and _asked(child(can_be_claimed=True, joint_return=False)) == []
    asked = _question(child(), "household.dependents[0].can_be_claimed")
    assert "earned income credit" in asked.why and "head of household" not in asked.why
    # Form 8332 is for a child who gets over half of the support from the parents (IRC 152(e)(1)(A); p. 20, condition 2), so nobody
    # is asked about it, and nobody can "list" this child.
    assert _asked(child(can_be_claimed=False, joint_return=False)) == [first]
    asked = _question(child(can_be_claimed=False), f"household.dependents[0].{first}")
    assert asked.prompt == "Why can Kid count for someone else for 2025?" and "list" not in asked.why + asked.disambiguation
    assert _asked(child(can_be_claimed=False, joint_return=False, released_to_other_parent=True)) == []
    assert _asked(child(can_be_claimed=False, joint_return=False, who_comes_first="neither")) == []
    # Not of a grandchild: Form 8332 is a matter of the parents.
    grandchild = child(can_be_claimed=False, joint_return=False)
    grandchild.household.dependents[0].relationship = "grandchild"
    assert _asked(grandchild) == []
    # The credit that hangs on it: 20,000 of wages, one child, 2025: the maximum of 4,328 (Rev. Proc. 2024-40, 4.06), with 1,000
    # withheld less the tax of 10% on 4,250, by the table 428: 4,900 back, and 572 without it.
    income = IncomeSnapshot(wages=20_000, federal_withholding=1_000)
    assert estimate_refund(child(can_be_claimed=False, released_to_other_parent=True), 2025, income).point == 4_900
    assert estimate_refund(child(can_be_claimed=False, released_to_other_parent=False, who_comes_first="other_parent_first"),
                           2025, income).point == 572
