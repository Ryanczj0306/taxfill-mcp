"""Children who can count although they are nobody's dependent. Invented people.

A child who is no citizen, national or resident can still open head of household (IRC 2(b)(1)(A)(i); Instructions for Form 1040
(2025), p. 14, Test 2). The child counts for one person (152(c)(4); p. 44, Qualifying child of more than one person)."""
import pytest

from taxfill_core.return_answers import return_questions
from test_compute_family_cases import HEAD, SINGLE, one
from test_compute_household import _read_the_law_once, answered, both, person, row, worked  # noqa: F401

MOVED = {"dependent_1.can_be_claimed": False, "dependent_1.who_comes_first": "other_parent_first"}


def of_age(year, age, **more):
    return row("child", f"{year - age}-05-05", **more)


def foreign(year, age=10, **more):
    return of_age(year, age, us="no", **more)


def low(*rows, year, says=None, **more):
    return person(*rows, year=year, **{"wages": 25000, "withheld": 1000, "born": "1980-03-01", **more}, says=says)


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


# ── the words ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind,words", [("child", "own_child_unlisted"), ("grandchild", "other_child_unlisted")])
def test_the_question_who_counts_the_child_has_its_own_words(tmp_path, kind, words):
    given = low(row(kind, "2015-05-05", us="no"), year=2025, says=one(can_be_claimed=False))
    _, _, ws = answered(tmp_path, given)
    found = {q.id: q.variant for q in return_questions(ws).questions if q.person == "dependent_1"}
    assert found["can_be_claimed"] == words and found.get("who_comes_first") == (words if kind == "child" else None)
