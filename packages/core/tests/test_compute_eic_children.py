"""Children who count for the earned income credit although they are nobody's dependent. Invented people.

The credit takes a "qualifying child" as IRC 152(c) defines it, "determined without regard to paragraph (1)(D)", the support
test (IRC 32(c)(3)(A)), and never refers to 152(b)(3), citizenship. So Instructions for Form 1040 (2025), Line 27a, Step 3,
p. 41, asks for relationship, age, no joint return and a home in the United States alone. A married child has to be a dependent
(32(c)(3)(B); p. 44, Married child), and one child counts for one person (152(c)(4); p. 44).

Worked by hand, at the middle of the tables' $50 step:

                                        2025                          2026 (Rev. Proc. 2025-32 sec. 4.06)
  credit, one child                     4,328 less 15.98% of what     4,427 less 15.98% of what
                                        is above 23,350, joint 30,470 is above 23,890, joint 31,160
  25,000, not joint                     4,328 - 267.67 = 4,060        4,427 - 181.37 = 4,246
  25,000, joint, no child               649 - 7.65% x 7,295 = 91      664 - 7.65% x 6,885 = 137
  tax on 25,000 of pay, single          9,250: 928                    8,900: 893"""
from datetime import date

import pytest

from taxfill_core.checkup import _pack, checkup, checkup_facts
from taxfill_core.read_return import combine, filed_from_entries
from taxfill_core.return_answers import return_questions
from test_compute_family_cases import APART, BOX, COUPLE, HEAD, JOINT, SEPARATE, SINGLE, one
from test_compute_household import _read_the_law_once, answered, both, notes, person, row, worked  # noqa: F401

PAYS = {"dependent_1.supports_self": True, "dependent_1.married_at_year_end": False}
MOVED = {"dependent_1.can_be_claimed": False, "dependent_1.who_comes_first": "other_parent_first"}


def of_age(year, age, **more):
    return row("child", f"{year - age}-05-05", **more)


def foreign(year, age=10, **more):
    return of_age(year, age, us="no", **more)


def low(*rows, year, says=None, **more):
    return person(*rows, year=year, **{"wages": 25000, "withheld": 1000, "born": "1980-03-01", **more}, says=says)


def about(seen):
    return {q.partition(".")[2] for q in seen if q.startswith("dependent_1.")}


# ── a child who pays for most of their own support ───────────────────────────
@both(4132, 4353)
def test_a_child_who_pays_most_of_their_own_support(tmp_path, year, back):
    # 1,000 - 928 + 4,060. 2026: 1,000 - 893 + 4,246. Head of household keeps the support test, IRC 2(b)(1)(A)(i): Single.
    done, got, seen = worked(tmp_path, low(of_age(year, 17), year=year, says=PAYS))
    assert (done.filing_status, got) == (SINGLE, back)
    assert "27c" not in done.boxes["f1040"] and "main_home_in_us" in done.boxes["f1040"]
    assert not any(b.startswith("dependent_") for b in done.boxes["f1040"])  # not on the list of dependents
    assert {"schedule_eic_needed", "eic_child_not_listed", "not_a_dependent"} <= notes(done)
    assert "released_to_other_parent" not in about(seen)


@both(2948, 3227)
def test_a_student_of_twenty_who_pays_most_of_it_on_a_joint_return(tmp_path, year, back):
    # 40,000: 8,500 -> 853; 4,328 - 15.98% x 9,555 = 2,801. 2026: 7,800 -> 783; 4,427 - 15.98% x 8,865 = 3,010.
    given = low(of_age(year, 20), year=year, wages=40000, **COUPLE, says={**PAYS, "dependent_1.full_time_student": True})
    done, got, _ = worked(tmp_path, given)
    assert got == back and done.forms["f1040"]["27a"].amount == {2025: 2801, 2026: 3010}[year]


@both(72, 107)
@pytest.mark.parametrize("says,last", [
    ({"dependent_1.married_at_year_end": True}, "married_at_year_end"),  # 32(c)(3)(B)
    (MOVED, "who_comes_first"),  # 152(c)(4)(B): the other parent counts the child
    ({"dependent_1.lived_with_you_in_us": False}, None)])  # 32(c)(3)(C)
def test_what_still_ends_the_credit(tmp_path, year, back, says, last):
    # No credit without a child either: 25,000 is above 19,104, and 19,540 in 2026.
    done, got, _ = worked(tmp_path, low(of_age(year, 17), year=year, says={**PAYS, **says}))
    assert (done.filing_status, got) == (SINGLE, back) and "schedule_eic_needed" not in notes(done)
    if last:
        assert f"dependent_1.{last}" in {r.question for r in done.not_due["f1040"]["27a"].inputs}


@both(72, 107)
@pytest.mark.parametrize("age", [16, 17])
def test_a_joint_return_of_the_child_has_no_lowest_age(tmp_path, year, back, age):
    # IRC 152(c)(1)(E) and (b)(2); p. 17, Step 1. Single, and no credit: 1,000 - 928, and 1,000 - 893.
    says = {"dependent_1.supports_self": False, "dependent_1.joint_return": True}
    done, got, _ = worked(tmp_path, low(of_age(year, age), year=year, says=says))
    assert (done.filing_status, got) == (SINGLE, back) and "schedule_eic_needed" not in notes(done)


@both(4132, 4353)
def test_a_child_somebody_else_counted_without_the_right(tmp_path, year, back):
    says = {**PAYS, "dependent_1.can_be_claimed": False, "dependent_1.who_comes_first": "neither"}
    done, got, _ = worked(tmp_path, low(of_age(year, 17), year=year, says=says))
    assert got == back and "claim_stays_with_you" in notes(done)


# ── a child who is no citizen, national or resident ──────────────────────────
@both(5328, 5427)
def test_a_couple_with_a_child_who_is_no_resident(tmp_path, year, back):
    # No tax below 31,500: 1,000 + 4,328, and 1,000 + 4,427.
    done, got, seen = worked(tmp_path, low(foreign(year), year=year, **COUPLE))
    assert (done.filing_status, got) == (JOINT, back) and "sched_8812" not in done.forms
    assert about(seen) == {"lived_with_you", "can_be_claimed", "ssn_valid_for_work", "lived_with_you_in_us"}


@both(1091, 1137)
@pytest.mark.parametrize("says", [
    one(lived_with_you=False), one(lived_with_you_in_us=False), one(ssn_valid_for_work=False),
    one(can_be_claimed=False, who_comes_first="relative_first")])
def test_a_couple_whose_child_does_not_count(tmp_path, year, back, says):
    # The credit without a child: 91, and 137.
    assert worked(tmp_path, low(foreign(year), year=year, **COUPLE, says=says))[1] == back


@both(4132, 4353)
def test_separate_returns_after_six_months_apart(tmp_path, year, back):
    given = low(foreign(year), year=year, marital="married", spouse="citizen", status=SEPARATE, says=APART)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == (SEPARATE, back) and "mfs_hoh_lived_apart" in done.boxes["f1040"]


@both(72, 107)
def test_separate_returns_from_one_home_ask_nothing_about_the_child(tmp_path, year, back):
    given = low(foreign(year), year=year, marital="married", spouse="citizen", status=SEPARATE)
    done, got, seen = worked(tmp_path, given)
    assert got == back and not about(seen)
    assert "taxpayer.separated_from_spouse" in {r.question for r in done.not_due["f1040"]["27a"].inputs}


@both(749, 764)
def test_a_young_couple_with_a_child_without_a_number(tmp_path, year, back):
    # 23 years old: with a qualifying child, numbered or not, no age limit holds. 649 and 664, the most without a child.
    young = {**COUPLE, "spouse_born": f"{year - 23}-02-02", "born": f"{year - 23}-03-03"}
    given = low(foreign(year, ssn=False), year=year, wages=15000, withheld=100, **young)
    assert worked(tmp_path, given)[1] == back


@pytest.mark.parametrize("year", [2025, 2026])
def test_nothing_is_asked_where_the_income_is_too_high(tmp_path, year):
    assert not about(worked(tmp_path, low(foreign(year), year=year, wages=90000, **COUPLE))[2])


# ── head of household beside the same tests ──────────────────────────────────
@both(-75, -23)
@pytest.mark.parametrize("age,says", [
    (10, MOVED),  # "No other person can take any of the five tax benefits": p. 44, and 2(b)(1)(A)(i) with 152(c)(4)
    (17, {"dependent_1.married_at_year_end": True})])  # 2(b)(1)(A)(i): married, and no dependent by 152(b)(3)
def test_a_foreign_child_who_opens_no_status(tmp_path, year, back, age, says):
    # 60,000 as single: 44,250 -> 5,075. 2026: 43,900 -> 5,020, row 43,900-43,950: 5,023. Withheld 5,000.
    done, got, _ = worked(tmp_path, low(foreign(year, age, ssn=False), year=year, wages=60000, withheld=5000, says=says))
    assert (done.filing_status, got) == (SINGLE, back)


@pytest.mark.parametrize("year", [2025, 2026])
def test_a_foreign_child_the_other_parent_only_counted(tmp_path, year):
    says = one(can_be_claimed=False, who_comes_first="neither")
    assert worked(tmp_path, low(foreign(year), year=year, says=says))[0].filing_status == HEAD


@pytest.mark.parametrize("says", [{}, one(lived_with_you=True)])
def test_head_of_household_is_offered_while_the_foreign_child_is_open(tmp_path, says):
    # The spouse was never in the US, so the child at home can open the status: it is one of the answers from the start.
    given = low(foreign(2025), year=2025, marital="married", spouse="abroad", says=says)
    _, _, ws = answered(tmp_path, given, stop=("filing_status", "lived_with_you", "can_be_claimed"))
    assert HEAD in next(q for q in return_questions(ws).questions if q.id == "filing_status").options


# ── the words, and a return that was sent ────────────────────────────────────
@pytest.mark.parametrize("kind,words", [("child", "own_child_unlisted"), ("grandchild", "other_child_unlisted")])
def test_the_question_who_counts_the_child_has_its_own_words(tmp_path, kind, words):
    given = low(row(kind, "2015-05-05", us="no"), year=2025, says=one(can_be_claimed=False))
    _, _, ws = answered(tmp_path, given)
    found = {q.id: q.variant for q in return_questions(ws).questions if q.person == "dependent_1"}
    assert found["can_be_claimed"] == words and found.get("who_comes_first") == (words if kind == "child" else None)


def sent(ws, credit, *, joint=False):
    taxable, tax = (0, 0) if joint else (9250, 928)
    lines = {"1a": 25000, "1z": 25000, "9": 25000, "11a": 25000, "11b": 25000, "12e": 31500 if joint else 15750,
             "14": 31500 if joint else 15750, "15": taxable, "16": tax, "18": tax, "22": tax, "24": tax, "25a": 1000, "25d": 1000,
             "27a": credit, "32": credit, "33": 1000 + credit, "34": 1000 + credit - tax, "35a": 1000 + credit - tax}
    zero = {f.line: "0" for f in _pack("f1040", 2025).fields if f.type == "money"}
    paper = combine([filed_from_entries("1040", {**zero, **lines}, filing_status=BOX[JOINT if joint else SINGLE])])
    today = date(2026, 4, 1)
    found = checkup(paper, checkup_facts(ws, today=today), None, today=today)
    return found.totals.difference, [r for d in found.line_diffs if d.line == "27a" for r in d.reasons]


def test_a_return_that_took_the_credit_is_right(tmp_path):
    _, _, ws = answered(tmp_path, low(of_age(2025, 17), year=2025, says=PAYS))
    assert sent(ws, 4060) == (0, [])


def test_a_return_that_left_the_credit_out(tmp_path):
    _, _, ws = answered(tmp_path, low(foreign(2025), year=2025, **COUPLE))
    difference, reasons = sent(ws, 0, joint=True)
    assert difference == 4328 and [r.code for r in reasons] == ["credit_not_claimed"]


def test_a_return_that_took_it_for_a_child_of_the_other_parent(tmp_path):
    # The reason is who counts the child, and not who paid for the support.
    _, _, ws = answered(tmp_path, low(of_age(2025, 17), year=2025, says={**PAYS, **MOVED}))
    difference, reasons = sent(ws, 4060)
    assert difference == -4060
    assert "dependent_1.who_comes_first" in reasons[0].params["questions"]
    assert "dependent_1.supports_self" not in reasons[0].params["questions"]
