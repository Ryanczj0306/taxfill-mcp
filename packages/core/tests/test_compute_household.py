"""Who is on the list, and what follows for the status, the credits and the tax. Invented people, from the workspace to the return.

Each figure was worked by hand from the tables below; the brackets are those of Rev. Proc. 2024-40 (2025, with the higher
standard deduction of Pub. L. 119-21) and Rev. Proc. 2025-32 (2026).

                       2025                                      2026
  standard deduction   single 15,750, head 23,625, joint 31,500   16,100, 24,150, 32,200
  single, separate     10% to 11,925, 12% to 48,475, then 22%     10% to 12,400, 12% to 50,400, then 22%
  head of household    10% to 17,000, 12% to 64,850               10% to 17,700, 12% to 67,450
  joint                10% to 23,850, 12% to 96,950               10% to 24,800, 12% to 100,800
"""
from datetime import date

import pytest

from hand_cases import ORDINARY
from taxfill_core import calc
from taxfill_core.checkup import known_facts
from taxfill_core.compute import engine, people
from taxfill_core.compute_return import compute_return, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.return_answers import return_questions, save_return_answer
from taxfill_core.workspace import Workspace
from test_compute_facts import TOLD, a, alien, plain

DAY = {2025: date(2026, 4, 1), 2026: date(2027, 2, 1)}
MEXICO, HERE = "canada_mexico", "us"
QUICK = {**ORDINARY, "lived_with_you": True, "can_be_claimed": True, "blind": False, "citizen_or_work_authorized": True, "citizen_or_qualified_alien": True, "has_itin_or_atin": True,
         "full_time_student": False, "permanently_disabled": False, "income_under_limit": True, "paid_most_support": True, "multiple_support": False,
         "released_to_other_parent": False, "who_comes_first": "neither", "separated_from_spouse": False, "apart_last_six_months": False,
         "resident_all_year": True, "unlisted_child": False, "lived_with_you_in_us": True, "placed_by_agency": True,
         "earlier_joint_choice": "g_in_force", "foreign_pay": 0, "other_foreign_income": False, "treaty_residence_abroad": False}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    monkeypatch.setattr(calc, "_load_federal", lambda *a, **k: engine.law(next(x for x in a if isinstance(x, int))))


def row(relationship, born, us=HERE, ssn=True, name="K"):
    return {"name": name, "relationship": relationship, "dob": born, "has_ssn": ssn, "provenance": TOLD,
            "is_us_citizen_national_or_resident": us != "no", "only_resident_of_canada_or_mexico": us == MEXICO}


def person(*rows, year=2025, wages=70000, withheld=6000, marital="unmarried", born="1990-03-01", status=None, spouse=None,
           visa=False, says=None, w2=None, more=(), **household):
    """The files of one person. ``spouse``: "citizen", "abroad" (never in the US) or "open"."""
    profile, interview = plain()
    profile["identity"]["dob"] = a(born)
    if year != 2025:
        profile["deductions_and_payments"][str(year)] = profile["deductions_and_payments"].pop("2025")
    if visa:
        alien(profile, interview, [("H-1B", "employment", "2021-10-01", None)])
    profile["household"] = {"marital_status": a(marital), "dependents": list(rows), **{k: a(v) for k, v in household.items()}}
    if status:
        profile["household"]["filing_status"] = a(status)
    if spouse in ("citizen", "abroad"):
        profile["household"]["spouse"] = {"us_person": a(spouse == "citizen")}
        interview["us_status"]["spouse"] = "citizen" if spouse == "citizen" else "neither"
        if spouse == "abroad":
            interview["ever_in_us"] = {"spouse": False}
    if spouse_born := household.get("spouse_born"):
        del profile["household"]["spouse_born"]
        profile["household"].setdefault("spouse", {})["dob"] = a(spouse_born)
    interview["no_dependents"] = not rows
    if not rows:
        del profile["household"]["dependents"]
    interview["return_answers"] |= dict(says or {})
    boxes = {"1": f"{wages}.00", "2": f"{withheld}.00", **(w2 or {})}
    return profile, interview, year, [("W-2", boxes), *more]


def answered(tmp_path, given, stop=()):
    """The result once every question that comes up has an ordinary answer, and the keys that were asked."""
    profile, interview, year, documents = given
    ws = Workspace.open(tmp_path, year)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    for kind, boxes in documents:
        create_document(ws, kind=kind, payer="Example Systems", boxes=boxes)
    seen = []
    while True:
        result = facts_from_workspace(ws, today=DAY[year])
        open_ = [(p.params["person"], p.params["question"]) for p in result.problems if p.code == "question_open"]
        open_ = [q for q in open_ if q[1] not in stop]
        if not open_:
            return result, seen, ws
        for who, question in open_:
            seen.append(f"{who}.{question}")
            if question == "child_care":
                interview["child_care"] = False
                profile["income_documents"].append({"kind": "dependent care statement", "status": "not_applicable", "provenance": TOLD})
            else:
                interview["return_answers"][f"{who}.{question}"] = QUICK[question]
        ws.save_answers(profile=profile, interview=interview, expected_revision=ws.answers_revision())


def worked(tmp_path, given):
    result, seen, _ = answered(tmp_path, given)
    assert result.problems == [], result.problems
    done = compute_return(result.facts)
    out = done.outcome
    return done, {"refund": out.amount, "owed": -out.amount, "even": 0}[out.kind], seen


def notes(done):
    return {n.code for n in done.notes}


def both(first, second):
    return pytest.mark.parametrize("year,back", [(2025, first), (2026, second)])


# ── head of household comes from the people on the list ──────────────────────
@both(-15, 264)
def test_a_mother_abroad_makes_no_head_of_household(tmp_path, year, back):
    # 98,000 single: 82,250 -> 5,578.50 + 22% x 33,775 = 13,009; the table's row 82,250-82,300 gives 13,015. 2026: 81,900 ->
    # 5,800 + 22% x 31,500 = 12,730, row 12,736. The old yes to "a home for a relative" was to a part of the test.
    mother = row("parent", "1958-04-04", "no", False)
    done, got, seen = worked(tmp_path, person(mother, year=year, wages=98000, withheld=13000, hoh_qualifying_person=True))
    assert (done.filing_status, got) == ("single", back)
    assert not {q for q in seen if q.startswith("dependent_") or "home_cost" in q}


@both(-355, -76)
def test_a_brother_in_his_own_flat_is_a_dependent_and_no_home(tmp_path, year, back):
    # 70,000: 54,250 -> 6,855 by the table; less 500. 2026: 53,900 -> 5,800 + 770 = 6,570, row 6,576; less 500.
    done, got, seen = worked(tmp_path, person(row("sibling", "1995-04-04"), year=year, says={"dependent_1.lived_with_you": False}))
    assert (done.filing_status, got) == ("single", back) and "taxpayer.paid_home_cost" not in seen


@both(-855, -576)
def test_a_partner_who_moved_in_during_the_year(tmp_path, year, back):
    done, got, _ = worked(tmp_path, person(row("other", "1992-04-04"), year=year, says={"dependent_1.lived_all_year": False}))
    assert (done.filing_status, got) == ("single", back)
    assert ("not_a_dependent", {"person": "dependent_1", "question": "lived_all_year"}) in [(n.code, n.params) for n in done.notes]


@both(145, 424)
def test_a_partner_who_lived_there_all_year_opens_no_status(tmp_path, year, back):
    # "Related" to nobody (Pub. 501, Table 4, footnote 3): the credit of 500 and Single. 6,500 less 6,355.
    done, got, _ = worked(tmp_path, person(row("other", "1992-04-04"), year=year, withheld=6500))
    assert (done.filing_status, got) == ("single", back)


@both(1475, 1549)
def test_a_parent_counts_in_a_home_of_their_own(tmp_path, year, back):
    # 60,000 as head: 36,375 -> 1,700 + 12% x 19,375 = 4,025. 2026: 35,850 -> 1,770 + 12% x 18,150 = 3,948, row 3,951.
    # A home in Mexico makes her a dependent and brings no credit (Schedule 8812 instructions, p. 1).
    mother = row("parent", "1955-04-04", MEXICO, False)
    said = {"dependent_1.lived_with_you": False, "dependent_1.paid_home_cost": True}
    done, got, _ = worked(tmp_path, person(mother, year=year, wages=60000, withheld=5500, says=said))
    assert (done.filing_status, got) == ("head_of_household", back) and "sched_8812" not in done.forms


@both(425, 477)
def test_a_parent_in_mexico_without_a_home_that_was_paid_for(tmp_path, year, back):
    mother = row("parent", "1955-04-04", MEXICO, False)
    said = {"dependent_1.lived_with_you": False, "dependent_1.paid_home_cost": False}
    done, got, _ = worked(tmp_path, person(mother, year=year, wages=60000, withheld=5500, says=said))
    assert (done.filing_status, got) == ("single", back) and "sched_8812" not in done.forms


@both(-855, -576)
def test_three_who_fail_one_test_each(tmp_path, year, back):
    # A son of 22 and a mother with 9,000 each, a married daughter of 20 with a joint return.
    said = {"dependent_1.income_under_limit": False, "dependent_2.income_under_limit": False,
            "dependent_3.full_time_student": True, "dependent_3.joint_return": True}
    rows = [row("child", f"{year - 22}-04-04"), row("parent", "1955-04-04"), row("child", f"{year - 20}-04-04")]
    done, got, _ = worked(tmp_path, person(*rows, year=year, born="1975-03-01", says=said))
    assert (done.filing_status, got) == ("single", back)
    assert [n.params["question"] for n in done.notes if n.code == "not_a_dependent"] == [
        "income_under_limit", "income_under_limit", "joint_return"]


@both(945, 1021)
@pytest.mark.parametrize("lives_here", [True, False])
def test_a_mother_whom_brothers_and_sisters_support_together(tmp_path, year, back, lives_here):
    # A dependent by Form 2120, for 500, and no home for the status (Instructions for Form 1040 (2025), p. 14, Test 1 and Test 2,
    # 1c). 64,000 single: 48,250 -> 1,192.50 + 12% x 36,325 = 5,551.50, row 5,555; 5,055. 2026: 47,900 -> 1,240 + 12% x 35,500 =
    # 5,500, row 5,503; 5,003. 6,000 withheld (2026: 6,024).
    said = {"dependent_1.paid_most_support": False, "dependent_1.multiple_support": True, "dependent_1.lived_with_you": lives_here}
    given = person(row("parent", "1950-01-02"), year=year, wages=64000, withheld=6000 if year == 2025 else 6024, says=said)
    done, got, seen = worked(tmp_path, given)
    assert (done.filing_status, got) == ("single", back) and "form_2120_needed" in notes(done)
    assert not {q for q in seen if "home_cost" in q}


@both(445, 521)
def test_support_that_is_shared_without_a_paper(tmp_path, year, back):
    given = person(row("parent", "1950-01-02"), year=year, wages=64000, withheld=6000 if year == 2025 else 6024, says={
        "dependent_1.paid_most_support": False})
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("single", back)
    assert ("not_a_dependent", {"person": "dependent_1", "question": "paid_most_support"}) in [(n.code, n.params) for n in done.notes]


def test_a_young_child_at_home_brings_few_questions(tmp_path):
    _, _, seen = worked(tmp_path, person(row("child", "2015-05-05"), wages=98000))
    assert [q for q in seen if q.startswith("dependent_") or "home_cost" in q] == [
        "dependent_1.lived_with_you", "dependent_1.can_be_claimed", "taxpayer.paid_home_cost", "dependent_1.ssn_valid_for_work"]
    assert "taxpayer.ssn_valid_for_work" in seen and "taxpayer.has_itin_or_atin" not in seen


def test_another_tax_number_is_asked_about_after_a_no(tmp_path):
    # Any number will do for these credits (Instructions for Schedule 8812 (2025), p. 1), so only who has none for work is asked.
    given = person(row("child", "2015-05-05"), marital="married", spouse="citizen", spouse_born="1980-11-20",
                   status="married_filing_jointly", says={"spouse.ssn_valid_for_work": False})
    _, _, seen = worked(tmp_path, given)
    assert "spouse.has_itin_or_atin" in seen and "taxpayer.has_itin_or_atin" not in seen


def test_a_person_without_a_family_is_asked_nothing_about_one(tmp_path):
    _, _, seen = worked(tmp_path, person(wages=98000))
    assert not {q for q in seen if q.partition(".")[2] in {
        "paid_home_cost", "apart_last_six_months", "spouse_died_on", "resident_all_year", "married_at_year_end", "unlisted_child"}}


# ── a child's number, a foster child, a child of the other parent ────────────
@both(562, 612)
def test_a_child_whose_number_came_too_late(tmp_path, year, back):
    # 38,000 as head: 14,375 -> 1,438 less 500 = 938. 2026: 13,850 -> 1,388 less 500 = 888. No earned income credit either:
    # it falls to the one without children, whose limit is far below.
    said = {"dependent_1.ssn_valid_for_work": False}
    given = person(row("child", f"{year - 7}-04-04"), year=year, wages=38000, withheld=1500, says=said)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("head_of_household", back) and "27a" not in done.forms["f1040"]


@both(65, 117)
def test_a_foster_child_nobody_placed(tmp_path, year, back):
    # 38,000 single: 22,250 -> 1,192.50 + 12% x 10,325 = 2,431.50, row 2,435; less 500. 2026: 21,900 -> 2,380, row 2,383.
    said = {"dependent_1.placed_by_agency": False}
    given = person(row("foster_child", f"{year - 8}-04-04"), year=year, wages=38000, withheld=2000, says=said)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("single", back) and "27a" not in done.forms["f1040"]


@both(4721, 4960)
def test_a_child_the_other_parent_claims_by_form_8332(tmp_path, year, back):
    # 25,000 as head: 1,375 -> 138. 2026: 850 -> 86. No credit for the child on line 19, and the earned income credit stays:
    # 4,328 - 15.98% x (25,025 - 23,350) = 4,060 (the table), 2026: 4,427 less 15.98% x (25,025 - 23,890) = 4,246.
    said = {"dependent_1.can_be_claimed": False, "dependent_1.released_to_other_parent": True}
    given = person(row("child", f"{year - 5}-04-04"), year=year, wages=25000, withheld=800, says=said)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("head_of_household", back) and "19" not in done.forms["f1040"]
    assert not [b for b in done.boxes["f1040"] if b.startswith("dependent_")]


@both(-855, -576)
def test_a_child_somebody_else_claims_by_right(tmp_path, year, back):
    said = {"dependent_1.can_be_claimed": False, "dependent_1.who_comes_first": "other_parent_first"}
    done, got, _ = worked(tmp_path, person(row("child", f"{year - 5}-04-04"), year=year, says=said))
    assert (done.filing_status, got) == ("single", back)


@both(3135, 3209)
def test_a_father_who_lists_the_child_without_a_signature(tmp_path, year, back):
    # Instructions for Form 1040 (2025), p. 20: without Form 8332 the child stays with the parent at home. 52,000 as head:
    # 28,375 -> 1,700 + 12% x 11,375 = 3,065, less 2,200. 2026: 27,850 -> 1,770 + 12% x 10,150 = 2,988, row 2,991.
    given = person(row("child", f"{year - 10}-04-04"), year=year, wages=52000, withheld=4000, says={"dependent_1.can_be_claimed": False})
    done, got, seen = worked(tmp_path, given)
    assert (done.filing_status, got) == ("head_of_household", back) and "claim_stays_with_you" in notes(done)
    assert seen.index("dependent_1.released_to_other_parent") < seen.index("dependent_1.who_comes_first")


@both(-115, -63)
@pytest.mark.parametrize("why", ["other_parent_first", "relative_first"])
def test_a_child_at_home_who_goes_to_somebody_else(tmp_path, year, back, why):
    # 52,000 single: 36,250 -> 1,192.50 + 12% x 24,325 = 4,111.50, row 4,115. 2026: 35,900 -> 1,240 + 2,820 = 4,060, row 4,063.
    said = {"dependent_1.can_be_claimed": False, "dependent_1.who_comes_first": why}
    given = person(row("child", f"{year - 10}-04-04"), year=year, wages=52000, withheld=4000, says=said)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("single", back) and "claim_stays_with_you" not in notes(done)


def claim_words(tmp_path, *rows, **more):
    _, _, ws = answered(tmp_path, person(*rows, **more))
    return [w for _, w in sorted((q.person, q.variant) for q in return_questions(ws, today=DAY[2025]).questions if q.id == "can_be_claimed")]


def test_each_rule_about_the_claim_has_its_own_words(tmp_path):
    # Pp. 19-21: the tie between a parent and others, Form 8332, and "a qualifying child of any taxpayer" are three rules. A
    # stepparent alone is no "parent" there; on a joint return the other spouse is one.
    kid = "2015-04-04"
    assert claim_words(tmp_path / "a", row("child", kid), row("grandchild", kid), row("parent", "1950-04-04"), row("stepchild", kid)) == [
        "own_child", "other_child", "relative", "other_child"]
    assert claim_words(tmp_path / "b", row("stepchild", kid), marital="married", spouse="citizen", spouse_born="1980-11-20",
                       status="married_filing_jointly") == ["own_child"]
    assert claim_words(tmp_path / "c", row("child", kid), says={"dependent_1.lived_with_you": False, "dependent_1.can_be_claimed": False}) == ["elsewhere"]


@both(1275, 1349)
def test_a_number_that_is_not_for_work_is_enough_for_500(tmp_path, year, back):
    # 70,000 as head: 46,375 -> 5,225 less 500 = 4,725. 2026: 45,850 -> 1,770 + 12% x 28,150 = 5,148, row 5,151; 4,651.
    said = {"dependent_1.full_time_student": True}
    done, got, seen = worked(tmp_path, person(row("child", f"{year - 19}-04-04", ssn=False), year=year, says=said))
    assert got == back and "dependent_1.has_itin_or_atin" in seen


def paid_for_care(year, *costs, **given):
    """Head of household with a child of 7 and a child of 6 who is no citizen, national or resident, and care for each."""
    kids = row("child", f"{year - 7}-05-05"), row("child", f"{year - 6}-05-05", "no", False)
    said = {f"dependent_{i}.{q}": x for i, cost in enumerate(costs, 1) for q, x in (("care_expenses", cost), ("care_paid_to_family", 0))}
    given = person(*kids, year=year, wages=60000, says={**said, "taxpayer.care_benefits_carried_in": 0, "taxpayer.care_benefits_not_used": 0},
                   **given)
    given[0]["income_documents"].append({"kind": "dependent care statement", "status": "missing", "provenance": TOLD})
    return given


def test_care_for_a_child_who_is_no_dependent(tmp_path):
    # "Your qualifying child who is your dependent and who was under age 13": Instructions for Form 2441 (2025), p. 1. 60,000 as
    # head: 4,025 less 2,200 = 1,825. For the first child 20% of 3,000 more; the 6,900 for the second bring nothing.
    done, got, _ = worked(tmp_path / "both", paid_for_care(2025, 3000, 6900))
    assert got == 4775 and done.forms["f2441"]["3"].amount == 3000
    done, got, _ = worked(tmp_path / "one", paid_for_care(2025, 0, 6900))
    assert got == 4175 and "care_costs_left_out" in notes(done)


def test_the_employers_care_benefits_for_a_child_who_is_no_dependent(tmp_path):
    # All 5,000 of box 10 are taxed: 65,000 leaves 41,375 -> 1,700 + 12% x 24,375 = 4,625, less 2,200 = 2,425.
    done, got, _ = worked(tmp_path / "one", paid_for_care(2025, 0, 6900, w2={"10": "5000.00"}))
    assert (got, done.forms["f1040"]["1e"].amount) == (3575, 5000)
    # With 3,000 for the first child as well, 2,000 are taxed: 38,375 -> 1,700 + 12% x 21,375 = 4,265, less 2,200 = 2,065.
    done, got, _ = worked(tmp_path / "both", paid_for_care(2025, 3000, 6900, w2={"10": "5000.00"}))
    assert (got, done.forms["f1040"]["1e"].amount) == (3935, 2000)


# ── married, and unmarried for one thing only ────────────────────────────────
@both(-15, 264)
def test_a_wife_abroad_and_nobody_else(tmp_path, year, back):
    given = person(year=year, wages=98000, withheld=13000, marital="married", spouse="abroad", status="married_filing_separately", visa=True,
                   says={"taxpayer.spouse_no_income_not_filing": False})
    done, got, seen = worked(tmp_path, given)
    assert (done.filing_status, got) == ("married_filing_separately", back)
    # Pay for work is the worker's own beside a nonresident spouse (IRC 879(a)(1)): the state does not matter.
    assert "taxpayer.community_property_state" not in seen


def test_head_of_household_goes_when_a_part_fails(tmp_path):
    given = person(row("child", "2015-05-05"), marital="married", spouse="citizen", status="head_of_household")
    result, _, ws = answered(tmp_path, given, stop=("filing_status",))
    assert [(p.code, p.params["question"]) for p in result.problems] == [("question_open", "filing_status")]
    asked = next(q for q in return_questions(ws, today=DAY[2025]).questions if q.id == "filing_status")
    assert asked.options == ["married_filing_jointly", "married_filing_separately"] and asked.note == "head_of_household_not_open"


@pytest.mark.parametrize(("says", "status", "answers"), [
    ({"taxpayer.paid_home_cost": False}, "head_of_household", ["taxpayer.paid_home_cost"]),
    ({"dependent_1.lived_with_you": False, "dependent_1.can_be_claimed": False}, "head_of_household", ["dependent_1.lived_with_you"]),
    ({}, "single", ["dependent_1.lived_with_you", "taxpayer.paid_home_cost"]),
    ({}, "married_filing_jointly", ["taxpayer.marital_status"]),
    ({}, "qualifying_surviving_spouse", ["taxpayer.marital_status"]),
])
def test_the_answers_that_keep_a_filing_status_out(tmp_path, says, status, answers):
    result, *_ = answered(tmp_path, person(row("child", "2015-05-05"), says=says))
    assert set(answers) <= set(result.status_rests_on[status])
    if len(answers) == 1:
        assert result.status_rests_on[status] == answers


def test_without_anybody_on_the_list_the_list_keeps_head_of_household_out(tmp_path):
    result, *_ = answered(tmp_path, person())
    assert result.status_rests_on["head_of_household"] == ["taxpayer.dependents"]


@both(1975, 2049)
def test_a_nonresident_spouse_leaves_somebody_married_for_the_rest(tmp_path, year, back):
    # 70,000 as head: 5,225 - 2,200 = 3,025; 2026: 5,151 - 2,200 = 2,951. No overtime deduction, no care or education credit.
    said = {"taxpayer.other_items": ["overtime_pay", "education_costs"], "taxpayer.qualified_overtime": 4000,
            "taxpayer.apart_last_six_months": False}
    given = person(row("child", f"{year - 6}-04-04"), year=year, withheld=5000, marital="married", spouse="abroad", visa=True,
                   status="head_of_household", says=said, w2={"12a": "TT 4000.00"} if year == 2026 else None)
    given[0]["income_documents"].append({"kind": "dependent care statement", "status": "missing", "provenance": TOLD})
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("head_of_household", back)
    assert {"deductions_need_a_joint_return", "care_credit_needs_a_joint_return", "education_credits_need_a_joint_return"} <= notes(done)


def head_beside_a_spouse_abroad(year, *more, says=None, spouse="abroad", kid=True, **given):
    kids = [row("child", f"{year - 9}-05-05")] if kid else [row("grandchild", f"{year - 9}-05-05")]
    return person(*kids, year=year, marital="married", spouse=spouse, status="head_of_household", more=more, says=says, **given)


APART = {"taxpayer.apart_last_six_months": True, "taxpayer.separated_from_spouse": True}


def lost(year, dollars=5000):
    return "1099-B", {"1a": "100 XYZ", "1b": f"{year - 1}-01-05", "1c": f"{year}-06-05", "1d": "5000.00", "1e": f"{5000 + dollars}.00",
                      "2_long_term": True, "12": True}


def told(done, code):
    return [n.params for n in done.notes if n.code == code]


def after_a_joint_choice(year, *rows, says=None, status="head_of_household", spouse="abroad"):
    """Last year's joint return treated the spouse, who is no resident, as one."""
    given = person(*rows, year=year, wages=80000, withheld=8000, marital="married", spouse=spouse, status=status, says=says)
    given[0]["prior_filings"] = {"return_forms": {str(year - 1): a("1040_with_6013_election")}}
    return given


@both(1145, 1424)
@pytest.mark.parametrize("kind", ["child", "parent"])
def test_an_earlier_choice_to_treat_the_spouse_as_a_resident_closes_head_of_household(tmp_path, year, back, kind):
    # "You are considered married if you choose to treat your spouse as a resident alien": Pub. 501 (2025), p. 9. The choice "remains
    # in effect in subsequent years until terminated": Instructions for Form 1040 (2025), p. 13. Separate: 64,250 -> 1,192.50 +
    # 4,386 + 22% x 15,800 = 9,055 with the row's middle. 2026: 63,900 -> 1,240 + 4,560 + 22% x 13,525 = 8,776. Less 2,200, or 500.
    rows = [row("child", f"{year - 5}-04-04") if kind == "child" else row("parent", "1950-04-04")]
    result, _, ws = answered(tmp_path / "head", after_a_joint_choice(year, *rows), stop=("filing_status",))
    assert result.statuses == ["married_filing_jointly", "married_filing_separately"]
    assert [p.params["question"] for p in result.problems] == ["filing_status"]
    asked = next(q for q in return_questions(ws, today=DAY[year]).questions if q.id == "filing_status")
    assert asked.options == result.statuses and asked.note == "head_of_household_not_open"
    # The spouse's own residency opens nothing here, so it is not named as a reason.
    assert result.status_rests_on["head_of_household"] == (
        ["taxpayer.apart_last_six_months"] if kind == "child" else ["taxpayer.dependents"])
    done, got, _ = worked(tmp_path / "separate", after_a_joint_choice(year, *rows, status="married_filing_separately"))
    assert (done.filing_status, got) == ("married_filing_separately", back if kind == "child" else back - 1700)


@both(6025, 6099)
@pytest.mark.parametrize("spouse", ["abroad", "open"])
def test_school_costs_after_an_earlier_choice_and_six_months_apart(tmp_path, year, back, spouse):
    # 56,375 as head: 1,700 + 12% x 39,400 = 6,425 with the row's middle. 2026: 55,850 -> 1,770 + 12% x 38,175 = 6,351. Less 2,200
    # and 1,350; 900 are paid out. No credit only where the nonresident "didn't elect to be treated as a resident alien":
    # Instructions for Form 8863 (2025), p. 3.
    says = {**APART, "taxpayer.other_items": ["education_costs"], "taxpayer.education_expenses": 3000,
            "taxpayer.aotc_claimed_four_years": False, "taxpayer.half_time_toward_degree": True, "taxpayer.finished_four_years": False,
            "taxpayer.drug_felony": False, "dependent_1.education_expenses": 0}
    if spouse == "open":  # nothing but the answer says it, and the answer is no
        says["spouse.resident_all_year"] = False
    given = after_a_joint_choice(year, row("child", f"{year - 5}-04-04"), says=says, spouse=spouse)
    result, _, ws = answered(tmp_path, given, stop=("resident_all_year",))
    assert result.problems == []
    assert not [q.key for q in return_questions(ws, today=DAY[year]).questions if q.needed]
    done = compute_return(result.facts)
    assert (done.filing_status, done.outcome.kind, done.outcome.amount) == ("head_of_household", "refund", back)


@both(4175, 4249)
def test_student_loan_interest_beside_a_nonresident_spouse(tmp_path, year, back):
    # 60,000 as head: 36,375 -> 1,700 + 12% x 19,375 = 4,025, less 2,200. 2026: 35,850 -> 1,770 + 12% x 18,150 = 3,948, row 3,951.
    # "Married as of the close of a taxable year ... only if the taxpayer and the taxpayer's spouse file a joint return":
    # 26 CFR 1.221-1(b)(3); IRC 221(e)(2) and (3). The 2,000 are what the words of the instructions would leave.
    loan = "1098-E", {"1": "2000.00"}
    done, got, _ = worked(tmp_path / "home", head_beside_a_spouse_abroad(year, loan, wages=60000))
    assert (done.filing_status, got) == ("head_of_household", back) and "21" not in done.forms.get("sched_1", {})
    assert told(done, "student_loan_interest_needs_a_joint_return") == [{"amount": 2000}]
    # Six months apart with the own child: not married under IRC 7703(b). 12% of 2,000 more.
    done, got, _ = worked(tmp_path / "apart", head_beside_a_spouse_abroad(year, loan, wages=60000, says=APART))
    assert got == back + 240 and not told(done, "student_loan_interest_needs_a_joint_return")


@both(4355, 4429)
@pytest.mark.parametrize("says,spouse", [({}, "abroad"), (APART, "abroad"), (APART, "citizen")])
def test_a_capital_loss_of_a_married_head_of_household(tmp_path, year, back, says, spouse):
    # "$3,000 ($1,500 if you are married and file a separate return)": Pub. 550 (2025), p. 101; IRC 1211(b)(1), which does not
    # refer to section 7703. 58,500: 34,875 -> 1,700 + 12% x 17,875 = 3,845. 2026: 34,350 -> 1,770 + 1,998 = 3,768, row 3,771.
    done, got, _ = worked(tmp_path, head_beside_a_spouse_abroad(year, lost(year), wages=60000, says=says, spouse=spouse))
    assert (done.filing_status, got, done.forms["f1040"]["7a"].amount) == ("head_of_household", back, -1500)
    assert done.forms["sched_d"]["21"].amount in (1500, -1500)
    assert told(done, "capital_loss_limit_while_married") == [{"amount": 3000}]
    assert told(done, "capital_loss_left_for_next_year") == [{"short_term": 0, "long_term": 3500}]


def test_a_small_loss_of_a_married_person_and_a_loss_of_somebody_unmarried(tmp_path):
    done, *_ = worked(tmp_path / "small", head_beside_a_spouse_abroad(2025, lost(2025, 1500), wages=60000))
    assert done.forms["f1040"]["7a"].amount == -1500 and not told(done, "capital_loss_limit_while_married")
    done, *_ = worked(tmp_path / "alone", person(row("child", "2016-05-05"), wages=60000, more=[lost(2025)]))
    assert done.filing_status == "head_of_household" and done.forms["f1040"]["7a"].amount == -3000
    assert not told(done, "capital_loss_limit_while_married")


def itemizing(given, mortgage=0, taxes=0):
    """The same person with an own home."""
    profile, interview, year, _ = given
    profile["deductions_and_payments"][str(year)]["itemizable_items"] = a("costs of the home")
    amounts = {"real_estate_tax": f"{taxes}.00", "mortgage_interest": f"{mortgage}.00"}
    interview["return_answers"] |= {"taxpayer.itemized_amounts": {k: v for k, v in amounts.items() if v != "0.00"},
                                    "taxpayer.mortgage_fully_deductible": True}
    return given


SPLIT = pytest.mark.parametrize("says,spouse", [({}, "abroad"), (APART, "abroad"), (APART, "citizen")])


@SPLIT
@pytest.mark.parametrize("year,limit,mortgage,back,printed", [
    (2025, 20000, 0, 5537, 28000), (2026, 20200, 0, 5984, 28000), (2025, 20000, 10000, 7067, 38000), (2026, 20200, 10000, 7436, 38000)])
def test_state_taxes_of_a_married_head_of_household(tmp_path, year, limit, mortgage, back, printed, says, spouse):
    # "Half the applicable limitation amount in the case of a married individual filing a separate return": IRC 164(b)(6)(B), which
    # does not refer to section 7703. 150,000 of wages and 28,000 of property tax. 20,000 are less than the standard deduction:
    # 21,438 (2026: 20,991, as below) - 2,200 + 225. With 10,000 of mortgage interest: 120,000 -> 15,912 + 24% x 16,650 = 19,908;
    # 2026, 30,200: 119,800 -> 16,155 + 24% x 14,100 = 19,539. After six months apart Form 8959 starts at 200,000: 225 less.
    pay = {"wages": 150000, "withheld": 25000, "w2": {"5": "150000.00", "6": "2175.00"}}
    done, got, _ = worked(tmp_path, itemizing(head_beside_a_spouse_abroad(year, **pay, says=says, spouse=spouse), mortgage, 28000))
    assert (done.filing_status, got) == ("head_of_household", back + 225 * bool(says))
    assert ("sched_a" in done.forms) == bool(mortgage) and (not mortgage or done.forms["sched_a"]["5e"].amount == limit)
    assert told(done, "itemized_limits_while_married") == [{"amount": printed}]


def test_state_taxes_below_half_of_the_limit_and_of_somebody_unmarried(tmp_path):
    done, *_ = worked(tmp_path / "less", itemizing(head_beside_a_spouse_abroad(2025, wages=90000), 10000, 19000))
    assert done.forms["sched_a"]["5e"].amount == 19000 and not told(done, "itemized_limits_while_married")
    done, *_ = worked(tmp_path / "alone", itemizing(person(row("child", "2016-05-05"), wages=90000), 0, 28000))
    assert done.filing_status == "head_of_household" and done.forms["sched_a"]["5e"].amount == 28000
    assert not told(done, "itemized_limits_while_married")


def test_mortgage_insurance_of_a_married_head_of_household(tmp_path):
    # From 2026 on it is cut by 10% for each $500 above an income of $50,000 "in the case of a married individual filing a separate
    # return" (IRC 163(h)(3)(E)(ii)): 52,000 leaves 60% of 1,000. By the words of the instructions nothing is cut up to 100,000.
    given = head_beside_a_spouse_abroad(2026, wages=52000, says={"taxpayer.mortgage_insurance_premiums": "1000.00"})
    done, *_ = worked(tmp_path, itemizing(given, 25000))
    assert done.forms["sched_a"]["8d"].amount == 600 and done.forms["f1040"]["12e"].amount == 25600
    assert told(done, "itemized_limits_while_married") == [{"amount": 26000}]


def test_the_words_for_a_mortgage_over_the_limit(tmp_path):
    # "$375,000 ... in the case of a married individual filing a separate return": IRC 163(h)(3)(B)(ii) and (F)(i)(II), which do not
    # refer to section 7703. Schedule A, line 8, and Pub. 936 have it "if married filing separately".
    for name, given, code in (
            ("home", head_beside_a_spouse_abroad(2025, wages=90000), "mortgage_interest_limit_while_married"),
            ("apart", head_beside_a_spouse_abroad(2025, wages=90000, says=APART, spouse="citizen"), "mortgage_interest_limit_while_married"),
            ("alone", person(row("child", "2016-05-05"), wages=90000), "mortgage_interest_limit_not_covered")):
        given = itemizing(given, 25000)
        given[1]["return_answers"]["taxpayer.mortgage_fully_deductible"] = False
        result, *_ = answered(tmp_path / name, given)
        assert [p.code for p in result.problems] == [code], name


@both(-9463, -9016)
def test_medicare_tax_beside_a_nonresident_spouse(tmp_path, year, back):
    # 150,000 as head. 2025: 126,375 -> 1,700 + 5,742 + 22% x 38,500 + 24% x 23,025 = 21,438. 2026: 125,850 -> 1,770 + 5,970 +
    # 22% x 38,250 + 24% x 20,150 = 20,991. Less 2,200, and 0.9% of the 25,000 above 125,000 = 225: IRC 3101(b)(2)(B), "a married
    # taxpayer (as defined in section 7703) filing a separate return". The chart in the instructions has 200,000 and no tax.
    pay = {"wages": 150000, "withheld": 10000, "w2": {"5": "150000.00", "6": "2175.00"}}
    done, got, _ = worked(tmp_path / "home", head_beside_a_spouse_abroad(year, **pay))
    assert (done.filing_status, got, done.forms["f8959"]["5"].amount) == ("head_of_household", back, 125000)
    assert told(done, "medicare_tax_limit_while_married") == [{"amount": 225}]
    done, got, _ = worked(tmp_path / "apart", head_beside_a_spouse_abroad(year, **pay, says=APART))
    assert got == back + 225 and "f8959" not in done.forms and not told(done, "medicare_tax_limit_while_married")


def test_medicare_tax_over_both_limits(tmp_path):
    # 400,000: 0.9% of 275,000 = 2,475, and of 200,000 = 1,800.
    pay = {"wages": 400000, "withheld": 120000, "w2": {"5": "400000.00", "6": "7600.00"}}
    done, *_ = worked(tmp_path, head_beside_a_spouse_abroad(2025, **pay))
    assert done.forms["f8959"]["18"].amount == 2475 and told(done, "medicare_tax_limit_while_married") == [{"amount": 675}]


def alternative(tmp_path, year, wages, **given):
    pay = {"wages": wages, "withheld": 10000, "w2": {"5": f"{wages}.00", "6": f"{wages * 0.0145:.2f}"}}
    result, *_ = answered(tmp_path, head_beside_a_spouse_abroad(year, **pay, **given))
    return [(p.code, p.params) for p in result.problems if p.code.startswith("alternative_minimum_tax")]


@pytest.mark.parametrize("year,under,over", [(2025, 162000, 163000), (2026, 160000, 161000)])
def test_the_alternative_minimum_tax_beside_a_nonresident_spouse(tmp_path, year, under, over):
    # The exemption is 50 percent of a couple's "in the case of a married individual who files a separate return", and "marital
    # status shall be determined under section 7703": IRC 55(d)(1). Form 6251 lists 88,100 for every head of household.
    # 2025: 162,000 - 68,500 = 93,500 x 26% = 24,310, and 138,375 as head are 15,912 + 24% x 35,025 = 24,318. 1,000 more add 260
    # and 240: 24,570 and 24,558. 2026: 160,000 - 70,100 = 89,900 x 26% = 23,374, and 135,850 are 16,155 + 24% x 30,150 = 23,391;
    # then 23,634 and 23,631.
    assert not alternative(tmp_path / "under", year, under)
    # The reason is the smaller exemption, and somebody with Form 6251 in hand reads the other one there.
    assert alternative(tmp_path / "over", year, over) == [("alternative_minimum_tax_while_married", {
        2025: {"exemption": 68500, "amount": 88100}, 2026: {"exemption": 70100, "amount": 90100}}[year])]
    assert not alternative(tmp_path / "apart", year, over, says=APART)
    assert not alternative(tmp_path / "citizen", year, over, says=APART, spouse="citizen")


@pytest.mark.parametrize("year,wages,tax", [(2025, 123625, 60175), (2026, 124150, 59901)])
def test_a_gain_keeps_the_brackets_of_a_head_of_household_in_the_alternative_tax(tmp_path, year, wages, tax):
    # Both taxes take the rates on a gain from section 1(h) (IRC 55(b)(3)), so 15% goes up to 566,700 (579,600), not to the
    # 300,000 (306,850) of a separate return. 100,000 beside a gain of 300,000. 2025: 1,700 + 5,742 + 22% x 35,150 = 15,175, and
    # 45,000. The other tax: 26% x (423,625 - 68,500 - 300,000) = 14,333, and 45,000. 2026: 1,770 + 5,970 + 22% x 32,550 = 14,901;
    # 26% x (424,150 - 70,100 - 300,000) = 14,053.
    sale = "1099-B", {"1a": "100 XYZ", "1b": f"{year - 1}-01-05", "1c": f"{year}-06-05", "1d": "310000.00", "1e": "10000.00",
                      "2_long_term": True, "12": True}
    result, *_ = answered(tmp_path, head_beside_a_spouse_abroad(year, sale, wages=wages))
    assert result.problems == [] and compute_return(result.facts).forms["f1040"]["16"].amount == tax


def test_box_5_is_asked_for_above_the_lower_limit(tmp_path):
    result, *_ = answered(tmp_path, head_beside_a_spouse_abroad(2025, wages=150000))
    assert {p.params["box"] for p in result.problems if p.code == "document_box_missing"} >= {"5", "6"}


@both(-10043, -9596)
def test_investment_tax_beside_a_nonresident_spouse(tmp_path, year, back):
    # 130,000 and 20,000 of interest: 21,438 less 2,200, and in 2026 20,991 less 2,200, as above. 0.9% of 5,000 = 45; 3.8% of
    # 20,000 = 760, with the 125,000 of 26 CFR 1.1411-2(a)(2)(iii)(A) and of the instructions for Form 8960 (2025), line 14.
    pay = {"wages": 130000, "withheld": 10000, "w2": {"5": "130000.00", "6": "1885.00"}}
    interest = "1099-INT", {"1": "20000.00"}
    done, got, _ = worked(tmp_path / "home", head_beside_a_spouse_abroad(year, interest, **pay))
    assert (got, done.forms["f8960"]["14"].amount, done.forms["f8960"]["17"].amount) == (back, 125000, 760)
    assert told(done, "investment_tax_limit_while_married") == [{"amount": 760}]
    # Apart from July on: IRC 1411(b)(2) asks for "a married taxpayer (as defined in section 7703)". The note has the other words.
    done, got, _ = worked(tmp_path / "apart", head_beside_a_spouse_abroad(year, interest, **pay, says=APART))
    assert got == back + 805 and "f8960" not in done.forms
    assert told(done, "investment_tax_limit_after_living_apart") == [{"amount": 760}]
    done, *_ = worked(tmp_path / "citizen", head_beside_a_spouse_abroad(year, interest, **pay, says=APART, spouse="citizen"))
    assert not told(done, "investment_tax_limit_after_living_apart")


@pytest.mark.parametrize("year", [2025, 2026])
@pytest.mark.parametrize("wages,interest,tax", [(150000, 0, 0), (400000, 10000, 380)])
def test_the_lower_limits_are_explained_when_the_tax_is_the_same(tmp_path, year, wages, interest, tax):
    # Form 8960 goes along above $125,000 also without investment income (its instructions (2025), p. 1, Who Must File), and
    # 3.8% of 10,000 = 380 is due above either limit. Line 14 has 125,000 where the instructions list 200,000 for the status.
    code = "investment_tax_limit_while_married"
    pay = {"wages": wages, "withheld": 120000, "w2": {"5": f"{wages}.00", "6": f"{wages * 0.0145 + max(0, wages - 200000) * 0.009:.2f}"}}
    more = [("1099-INT", {"1": f"{interest}.00"})] if interest else []
    done, *_ = worked(tmp_path / "home", head_beside_a_spouse_abroad(year, *more, **pay))
    assert (done.forms["f8960"]["14"].amount, done.forms["f8960"]["17"].amount) == (125000, tax)
    assert told(done, f"{code}_same_tax") == [{}] and not told(done, code)
    done, *_ = worked(tmp_path / "apart", head_beside_a_spouse_abroad(year, *more, **pay, says=APART))
    assert not told(done, f"{code}_same_tax") and ("f8960" not in done.forms or done.forms["f8960"]["14"].amount == 200000)


def test_a_few_dollars_over_the_medicare_limit(tmp_path):
    # 0.9% of 40 dollars rounds to nothing, and Form 8959 goes along with 125,000 on line 5.
    code = "medicare_tax_limit_while_married"
    done, *_ = worked(tmp_path, head_beside_a_spouse_abroad(2025, wages=125040, withheld=10000, w2={"5": "125040.00", "6": "1813.08"}))
    assert (done.forms["f8959"]["5"].amount, done.forms["f8959"]["18"].amount) == (125000, 0)
    assert told(done, f"{code}_same_tax") == [{}] and not told(done, code)


@both(1337, 1351)
def test_a_nonresident_spouse_who_itemizes_leaves_no_standard_deduction(tmp_path, year, back):
    # Zero for "a married individual filing a separate return where either spouse itemizes deductions", and "marital status shall be
    # determined under section 7703": IRC 63(c)(6)(A) and (g). 60,000 as head: 1,700 + 12% x 43,025 = 6,863 with the row's middle.
    # 2026: 1,770 + 12% x 42,325 = 6,849. Less 2,200. The form names married filing separately alone: 23,625 (24,150).
    theirs = {"taxpayer.spouse_itemizes": True}
    done, got, seen = worked(tmp_path / "home", head_beside_a_spouse_abroad(year, wages=60000, says=theirs))
    assert (done.filing_status, got, done.forms["f1040"]["12e"].amount) == ("head_of_household", back, 0)
    assert "12b" in done.boxes["f1040"] and "taxpayer.apart_last_six_months" in seen
    assert told(done, "standard_deduction_while_married") == [{"amount": {2025: 23625, 2026: 24150}[year]}]
    # Their own costs count then, however small: 20,000 of mortgage interest leave 40,000 -> 1,700 + 12% x 23,025 = 4,463; 2026:
    # 1,770 + 12% x 22,325 = 4,449.
    done, got, _ = worked(tmp_path / "costs", itemizing(head_beside_a_spouse_abroad(year, wages=60000, says=theirs), 20000))
    assert (got, done.forms["f1040"]["12e"].amount) == ({2025: 3737, 2026: 3751}[year], 20000)
    # Six months apart with the own child: not married for this rule.
    done, got, _ = worked(tmp_path / "apart", head_beside_a_spouse_abroad(year, wages=60000, says={**theirs, **APART}))
    assert got == {2025: 4175, 2026: 4249}[year] and "12b" not in done.boxes["f1040"]
    assert not told(done, "standard_deduction_while_married")


def test_how_the_spouse_deducts_is_asked_only_where_it_counts(tmp_path):
    _, _, seen = worked(tmp_path / "home", head_beside_a_spouse_abroad(2025, wages=60000))
    assert "taxpayer.spouse_itemizes" in seen and "taxpayer.apart_last_six_months" not in seen
    for name, given in (("apart", head_beside_a_spouse_abroad(2025, wages=60000, says=APART)),
                        ("citizen", head_beside_a_spouse_abroad(2025, wages=60000, says=APART, spouse="citizen")),
                        ("alone", person(row("child", "2016-05-05"), wages=60000))):
        assert "taxpayer.spouse_itemizes" not in worked(tmp_path / name, given)[2], name


@both(2367, 2447)
def test_a_senior_with_a_husband_abroad(tmp_path, year, back):
    # 60,000 at 67, with a grandchild: 23,625 + 1,600 leaves 34,775 -> 1,700 + 12% x 17,775 = 3,833, less 2,200. 2026: 24,150 +
    # 1,650 leaves 34,200 -> 1,770 + 12% x 16,500 = 3,750, row 3,753, less 2,200. The higher 2,000 (2,050) is for somebody "who is
    # not married", by section 7703: IRC 63(f)(3) and (g). Nothing of the 6,000 for seniors: six months apart make somebody
    # unmarried only for an own child.
    given = person(row("grandchild", f"{year - 9}-04-04"), year=year, wages=60000, withheld=4000, marital="married", spouse="abroad",
                   status="head_of_household", born=f"{year - 67}-02-02")
    done, got, seen = worked(tmp_path, given)
    assert got == back
    assert "taxpayer.apart_last_six_months" not in seen and "deductions_need_a_joint_return" in notes(done)
    assert told(done, "age_amount_while_married") == [{"amount": {2025: 25625, 2026: 26200}[year]}]


@both(4055, 4126)
def test_a_blind_parent_beside_a_nonresident_spouse(tmp_path, year, back):
    # 70,000 less 25,225 -> 44,775: 1,700 + 12% x 27,775 = 5,033. 2026: 70,000 less 25,800 -> 44,200: 1,770 + 12% x 26,500 =
    # 4,950, row 4,953. Less 2,200, and 6,888 (6,879) withheld. With 2,000 (2,050) for somebody unmarried 48 less.
    given = {"withheld": {2025: 6888, 2026: 6879}[year], "says": {"taxpayer.blind": True}}
    done, got, _ = worked(tmp_path / "home", head_beside_a_spouse_abroad(year, **given))
    assert got == back and told(done, "age_amount_while_married") == [{"amount": {2025: 25625, 2026: 26200}[year]}]
    given["says"] = {**given["says"], **APART}
    done, got, _ = worked(tmp_path / "apart", head_beside_a_spouse_abroad(year, **given))
    assert got == back + 48 and not told(done, "age_amount_while_married")


def grown_child(year, *more, says=None, spouse="abroad", people=(), status="head_of_household", **given):
    """60,000 of wages, six months apart, and at home a child of 30 without income, whom the filer supports."""
    return person(row("child", f"{year - 30}-05-05"), *people, year=year, wages=60000, marital="married", spouse=spouse, status=status,
                  more=more, says={**APART, **(says or {})}, **given)


@both(2475, 2549)
@pytest.mark.parametrize("spouse", ["citizen", "abroad"])
def test_a_grown_child_who_is_a_dependent_makes_a_parent_unmarried_after_six_months_apart(tmp_path, year, back, spouse):
    # IRC 7703(b)(1) asks for "a child (within the meaning of section 152(f)(1)) with respect to whom such individual is entitled to a
    # deduction ... under section 151", not for a qualifying child: "You can claim this child as your dependent", Instructions for
    # Form 1040 (2025), p. 15. 36,375 as head: 4,025, less 500. 2026: 35,850 -> 3,951, less 500.
    result, *_ = answered(tmp_path / "open", grown_child(year, spouse=spouse, status=None), stop=("filing_status",))
    assert "head_of_household" in result.statuses
    done, got, _ = worked(tmp_path / "head", grown_child(year, spouse=spouse, says={"taxpayer.spouse_itemizes": True}))
    assert (done.filing_status, got) == ("head_of_household", back) and "12b" not in done.boxes["f1040"]
    # Unmarried for student loan interest too: 12% of 2,000 more.
    done, got, _ = worked(tmp_path / "loan", grown_child(year, ("1098-E", {"1": "2000.00"}), spouse=spouse))
    assert got == back + 240 and not told(done, "student_loan_interest_needs_a_joint_return")


@pytest.mark.parametrize("says", [
    {"dependent_1.income_under_limit": False}, {"dependent_1.lived_with_you": False}, {"dependent_1.can_be_claimed": False},
    {"taxpayer.paid_home_cost": False}, {"taxpayer.apart_last_six_months": False},
    {"dependent_1.paid_most_support": False, "dependent_1.multiple_support": True}])
def test_a_grown_child_who_leaves_the_parent_married(tmp_path, says):
    result, *_ = answered(tmp_path, grown_child(2025, spouse="citizen", says=says), stop=("filing_status",))
    assert [p.params["question"] for p in result.problems] == ["filing_status"]
    assert result.statuses == ["married_filing_jointly", "married_filing_separately"]


@pytest.mark.parametrize("nephew", [False, True])
def test_a_child_supported_by_several_beside_a_nephew(tmp_path, nephew):
    # The deduction of section 151 is the filer's by the agreement (IRC 152(d)(3)), so the child makes the filer unmarried. The
    # household for the status needs somebody else: IRC 2(b)(3)(B)(ii).
    several = {"dependent_1.paid_most_support": False, "dependent_1.multiple_support": True}
    kin = [row("niece_or_nephew", "2016-05-05")] if nephew else []
    result, *_ = answered(tmp_path, grown_child(2025, spouse="citizen", says=several, people=kin), stop=("filing_status",))
    assert [p.params["question"] for p in result.problems] == ([] if nephew else ["filing_status"])
    assert ("head_of_household" in result.statuses) == nephew


@pytest.mark.parametrize("year,back", [(2025, 4775), (2026, 5299)])
def test_care_for_a_grandchild_after_six_months_apart(tmp_path, year, back):
    # "The principal place of abode of a qualifying individual", who need not be an own child: IRC 21(e)(4). As head 4,175 (4,249)
    # and 20% of 3,000; for 2026 35%: 50% less one point for each 2,000 above 15,000, but not below 35% (IRC 21(a)(2)).
    says = {"dependent_1.care_expenses": 3000, "dependent_1.care_paid_to_family": 0, **APART}
    for name, more, right in (("apart", {}, back), ("home", {"taxpayer.apart_last_six_months": False}, {2025: 4175, 2026: 4249}[year])):
        given = head_beside_a_spouse_abroad(year, wages=60000, kid=False, says={**says, **more})
        given[0]["income_documents"].append({"kind": "dependent care statement", "status": "missing", "provenance": TOLD})
        done, got, _ = worked(tmp_path / name, given)
        assert got == right and ("care_credit_needs_a_joint_return" in notes(done)) == (name == "home")


def through_a_parent(year, kin, *, says=None, care=0, **given):
    """60,000 of wages, a nonresident spouse who itemizes, six months apart. Head of household through a parent in the parent's own
    home; the filer's own home is another one, with ``kin`` in it as dependent_1."""
    said = {**APART, "taxpayer.spouse_itemizes": True, "dependent_2.lived_with_you": False, "dependent_2.paid_home_cost": True}
    if care:
        said |= {"dependent_1.care_expenses": care, "dependent_1.care_paid_to_family": 0}
    out = person(kin, row("parent", "1950-04-04"), year=year, wages=60000, marital="married", spouse="abroad",
                 status="head_of_household", says={**said, **(says or {})}, **given)
    if care:
        out[0]["income_documents"].append({"kind": "dependent care statement", "status": "missing", "provenance": TOLD})
    return out


SEVERAL = {"dependent_1.paid_most_support": False, "dependent_1.multiple_support": True}


@both(2975, 3049)
def test_the_cost_of_the_own_home_decides_whether_somebody_is_unmarried(tmp_path, year, back):
    # "Furnishes over one-half of the cost of maintaining such household": IRC 7703(b)(2); Instructions for Form 1040 (2025), p. 15.
    # A child whom several support brings no question about the own home by itself. 36,375 as head: 4,025, less 2 x 500; without a
    # standard deduction 6,863. 2026: 35,850 -> 3,951; 6,849. 6,000 withheld.
    child = row("child", f"{year - 30}-05-05")
    done, got, seen = worked(tmp_path / "yes", through_a_parent(year, child, says=SEVERAL))
    assert (done.filing_status, got) == ("head_of_household", back)
    assert "taxpayer.paid_home_cost" in seen and "12b" not in done.boxes["f1040"]
    done, got, _ = worked(tmp_path / "no", through_a_parent(year, child, says={**SEVERAL, "taxpayer.paid_home_cost": False}))
    assert (done.filing_status, got, done.forms["f1040"]["12e"].amount) == ("head_of_household", {2025: 137, 2026: 151}[year], 0)
    assert "12b" in done.boxes["f1040"]
    # The page has the question, and takes the answer.
    given = through_a_parent(year, child, says=SEVERAL)
    result, _, ws = answered(tmp_path / "page", given, stop=("paid_home_cost",))
    assert [(p.params["person"], p.params["question"]) for p in result.problems] == [("taxpayer", "paid_home_cost")]
    asked = return_questions(ws, today=DAY[year])
    assert "paid_home_cost" in {q.id for q in asked.questions}
    save_return_answer(ws, question="paid_home_cost", person="taxpayer", state="answered", value=False, revision=asked.revision, today=DAY[year])
    assert compute_return(facts_from_workspace(ws, today=DAY[year]).facts).forms["f1040"]["12e"].amount == 0


@pytest.mark.parametrize("year,without,credit", [(2025, 2975, 600), (2026, 3049, 1050)])
def test_care_in_a_home_somebody_else_pays_for(tmp_path, year, without, credit):
    # "Furnishes over half of the cost of maintaining such household": IRC 21(e)(4)(A)(ii); Instructions for Form 2441 (2025), Married
    # Persons Filing Separately. 20% (2026: 35%) of 3,000 for a brother who cannot look after themselves, supported by several.
    kin = row("sibling", f"{year - 30}-05-05")
    says = {**SEVERAL, "taxpayer.spouse_itemizes": False, "dependent_1.unable_to_care_for_self": True}
    done, got, seen = worked(tmp_path / "yes", through_a_parent(year, kin, says=says, care=3000))
    assert got == without + credit and "taxpayer.paid_home_cost" in seen
    done, got, _ = worked(tmp_path / "no", through_a_parent(year, kin, says={**says, "taxpayer.paid_home_cost": False}, care=3000))
    assert got == without and "care_credit_needs_a_joint_return" in notes(done)


@both(4675, 4749)
def test_care_for_a_young_child_in_a_home_somebody_else_pays_for(tmp_path, year, back):
    # The same with a child of 9: 4,025 (3,951) less 2,200 and 500, and no credit for care.
    says = {"taxpayer.paid_home_cost": False, "taxpayer.spouse_itemizes": False}
    done, got, _ = worked(tmp_path, through_a_parent(year, row("child", f"{year - 9}-05-05"), says=says, care=3000))
    assert (done.filing_status, got) == ("head_of_household", back)
    assert "care_credit_needs_a_joint_return" in notes(done) and "f2441" not in done.forms


@both(-1620, -1418)
def test_a_separate_return_names_the_law_after_six_months_apart(tmp_path, year, back):
    # By IRC 7703(b) with 152(d)(3) they are not married for 63(c)(6)(A) and (g) or 221(e)(3), and 2(b)(3)(B)(ii) closes Head of
    # household. Line 12b and Schedule 1, line 21, go by the box Married filing separately, and so do the figures: 60,000 ->
    # 1,192.50 + 4,386 + 22% x 11,550 = 8,120, less 500. 2026: 1,240 + 4,560 + 22% x 9,625 = 7,918, less 500. 6,000 withheld.
    code, separate = "unmarried_by_law_on_separate_return", "married_filing_separately"
    theirs = {**SEVERAL, "taxpayer.spouse_itemizes": True}
    done, got, _ = worked(tmp_path / "itemizes", grown_child(year, spouse="citizen", says=theirs, status=separate))
    assert (done.filing_status, got, done.forms["f1040"]["12e"].amount) == (separate, back, 0) and told(done, code) == [{}]
    loan = "1098-E", {"1": "2000.00"}
    done, *_ = worked(tmp_path / "loan", grown_child(year, loan, spouse="citizen", says=SEVERAL, status=separate))
    assert {code, "student_loan_interest_not_on_separate_return"} <= notes(done)
    # Not where nothing hangs on it, where the home was not theirs to pay, or where Head of household is open.
    nephew = [row("niece_or_nephew", "2016-05-05")]
    for name, given in (("nothing", {"says": SEVERAL}), ("cost", {"says": {**theirs, "taxpayer.paid_home_cost": False}}),
                        ("together", {"says": {**theirs, "taxpayer.apart_last_six_months": False}}),
                        ("nephew", {"says": theirs, "people": nephew}), ("alone", {"says": {"taxpayer.spouse_itemizes": True}})):
        done, *_ = worked(tmp_path / name, grown_child(year, spouse="citizen", status=separate, **given))
        assert not told(done, code), name


ALONE = {"taxpayer.spouse_no_income_not_filing": True, "spouse.claimed_as_dependent": False}


@pytest.mark.parametrize("year,blind,back", [(2025, False, 4367), (2026, False, 4447), (2025, True, 4559), (2026, True, 4645)])
def test_an_older_or_blind_nonresident_spouse_without_income(tmp_path, year, blind, back):
    # The amount for the spouse is due where "an additional exemption is allowable ... under section 151(b)": no joint return, no
    # gross income, nobody's dependent (IRC 63(f)(1)(B) and (2)(B)). Pub. 501 (2025), p. 23, allows it on "a separate return", which
    # "includes a return claiming ... head of household" (p. 8). The instructions, p. 33: "Don't check any boxes for your spouse if
    # your filing status is head of household." 23,625 + 1,600 leaves 34,775 -> 1,700 + 12% x 17,775 = 3,833; blind too 33,175 ->
    # 1,700 + 1,941 = 3,641. 2026: 24,150 + 1,650 leaves 34,200 -> 3,753; blind too 32,550 -> 1,770 + 12% x 14,875 = 3,555.
    given = {"wages": 60000, "spouse_born": f"{year - 70}-03-03"}
    done, got, seen = worked(tmp_path / "home", head_beside_a_spouse_abroad(year, **given, says={**ALONE, "spouse.blind": blind}))
    assert got == back and "taxpayer.apart_last_six_months" in seen
    assert [b for b in done.boxes["f1040"] if b.startswith("12d.")] == [
        f"12d.spouse_born_before_jan_2_{year - 64}", *(["12d.spouse_blind"] if blind else [])]
    assert told(done, "spouse_age_as_head_of_household") == [{"amount": {2025: 23625, 2026: 24150}[year]}]
    # With an income, as somebody's dependent, or after six months apart (63(g), 7703(b): no longer married) nothing is added.
    for name, more in (("income", {"taxpayer.spouse_no_income_not_filing": False}), ("claimed", {"spouse.claimed_as_dependent": True}),
                       ("apart", APART)):
        done, got, _ = worked(tmp_path / name, head_beside_a_spouse_abroad(year, **given, says={**ALONE, "spouse.blind": blind, **more}))
        assert got == {2025: 4175, 2026: 4249}[year] and not told(done, "spouse_age_as_head_of_household"), name


def test_two_older_people_and_two_reasons_for_no_question(tmp_path):
    # 23,625 + 2 x 1,600 = 26,825. The instructions have 23,625 + 2,000 for the filer alone.
    given = {"kid": False, "wages": 60000, "born": "1958-02-02"}
    done, *_ = worked(tmp_path / "both", head_beside_a_spouse_abroad(2025, **given, spouse_born="1955-03-03", says={**ALONE, "spouse.blind": False}))
    assert done.forms["f1040"]["12e"].amount == 26825 and told(done, "spouse_age_as_head_of_household") == [{"amount": 25625}]
    assert not told(done, "age_amount_while_married")
    for name, more in (("young", {"spouse_born": "1985-03-03", "says": {"spouse.blind": False}}), ("itemizes", {"says": {"taxpayer.spouse_itemizes": True}})):
        _, _, seen = worked(tmp_path / name, head_beside_a_spouse_abroad(2025, wages=60000, **more))
        assert "taxpayer.spouse_no_income_not_filing" not in seen, name


@both(1762, 1812)
def test_the_box_on_line_27c_beside_a_nonresident_spouse_in_the_home(tmp_path, year, back):
    # Married and not apart: no credit without a joint return (IRC 32(d)). The spouse's residency brings the box (p. 44).
    # 38,000 as head: 1,438 (2026: 1,388), all of it taken by the child tax credit of 2,200. Line 28 pays the 762 (812) left.
    given = person(row("child", f"{year - 6}-04-04"), year=year, wages=38000, withheld=1000, marital="married", spouse="abroad",
                   status="head_of_household")
    done, got, _ = worked(tmp_path, given)
    assert got == back and "27c" in done.boxes["f1040"] and "27a" not in done.forms["f1040"]


@both(-1855, -1576)
def test_the_visa_rows_of_the_spouse_come_before_an_old_yes(tmp_path, year, back):
    # "Resident all year" was said of a wife who was never here: no joint return without the choice, so both are asked for it.
    given = person(year=year, withheld=5000, marital="married", spouse="abroad", spouse_born="1992-01-05", visa=True, status="married_filing_jointly",
                   says={"spouse.resident_all_year": True, "taxpayer.earlier_joint_choice": "none"})
    result, _, _ = answered(tmp_path / "joint", given, stop=("joint_choice",))
    assert [(p.code, p.params) for p in result.problems] == [
        ("question_open", {"question": "joint_choice", "person": p}) for p in ("taxpayer", "spouse")]
    given = person(year=year, withheld=5000, marital="married", spouse="abroad", visa=True, status="married_filing_separately")
    assert worked(tmp_path / "apart", given)[1] == back


# ── a death ──────────────────────────────────────────────────────────────────
@both(2766, 2875)
@pytest.mark.parametrize("day,older", [("05-05", False), ("11-19", True)])
def test_a_wife_who_died_before_65(tmp_path, year, back, day, older):
    # He is 67. Born November 20, she reached 65 on the 19th. 2025: 31,500 + 1,600, less 6,000: 30,900 -> 3,234 (2,385 +
    # 12% x 7,050 = 3,231). 2026: 32,200 + 1,650, less 6,000: 30,150 -> 2,480 + 642 = 3,122, row 3,125.
    # At 65 another 1,600 and 6,000: 23,300 -> 2,330 (row 2,333). 2026: 1,650 and 6,000: 22,500 -> 2,250 (row 2,253).
    given = person(year=year, marital="widowed", spouse_death_year=year, spouse_born=f"{year - 65}-11-20", born=f"{year - 67}-02-02",
                   status="married_filing_jointly", says={"taxpayer.spouse_died_on": f"{year}-{day}"})
    _, got, _ = worked(tmp_path, given)
    assert got == (back if not older else {2025: 3667, 2026: 3747}[year])


def test_a_couple_is_asked_in_words_that_fit(tmp_path):
    # Blind "as of the time of such death": IRC 63(f)(2). A joint return ends most claims by a parent (Pub. 501 (2025), Joint
    # Return Test), so the help about living with a parent is not the one for a couple.
    given = person(marital="widowed", spouse_death_year=2025, spouse_born="1970-11-20", status="married_filing_jointly")
    _, _, ws = answered(tmp_path, given)
    words = {q.key: q.variant for q in return_questions(ws, today=DAY[2025]).questions}
    assert (words["spouse.blind"], words["taxpayer.blind"]) == ("until_death", None)
    assert words["spouse.claimed_as_dependent"] == words["taxpayer.claimed_as_dependent"] == "joint"


def test_the_day_is_asked_only_where_an_age_hangs_on_it(tmp_path):
    given = person(marital="widowed", spouse_death_year=2025, spouse_born="1970-11-20", status="married_filing_jointly")
    assert "taxpayer.spouse_died_on" not in worked(tmp_path, given)[2]


@both(949, 964)
def test_the_age_for_the_earned_income_credit_at_the_death(tmp_path, year, back):
    # He is 67, she died at 64: together they still have an age between 25 and 65 (Pub. 596, Rule 11, Example 1). 15,000 of
    # wages: the joint column without children. 2025: 649 + 300. 2026: 664 + 300.
    given = person(year=year, wages=15000, withheld=300, marital="widowed", spouse_death_year=year, spouse_born=f"{year - 65}-11-20",
                   born=f"{year - 67}-02-02", status="married_filing_jointly", says={"taxpayer.spouse_died_on": f"{year}-08-08"})
    assert worked(tmp_path, given)[1] == back


@both(654, 757)
def test_a_spouse_who_died_after_the_year_was_married_in_it(tmp_path, year, back):
    # 80,000 joint: 48,500 -> 2,385 + 12% x 24,650 = 5,343, row 5,346. 2026: 47,800 -> 2,480 + 2,760 = 5,240, row 5,243.
    given = person(year=year, wages=80000, marital="widowed", spouse_death_year=year + 1, spouse_born="1980-11-20", status="married_filing_jointly")
    assert worked(tmp_path, given)[1] == back


@pytest.mark.parametrize("year", [2025, 2026])
def test_a_spouse_who_died_after_the_year_was_a_citizen_in_it(tmp_path, year):
    # "You were married at the end of 2025 and your spouse died in 2026 before filing a 2025 return": Instructions for Form 1040
    # (2025), p. 13. The two more months abroad look at one of the couple (Pub. 54 (12-2025), p. 6): checkup.py, _two_months.
    for marital, more in (("married", {}), ("widowed", {"spouse_death_year": year + 1})):
        given = person(year=year, wages=60000, marital=marital, spouse="citizen", spouse_born="1991-01-01", visa=True,
                       status="married_filing_jointly", **more)
        _, _, ws = answered(tmp_path / marital, given)
        known = known_facts(ws, today=DAY[year])
        assert (known.married, known.spouse, known.spouse_us_person) == (True, "resident", True), marital


@both(1775, 1849)
def test_a_widower_with_a_grandchild_is_no_surviving_spouse(tmp_path, year, back):
    # 80,000 as head: 56,375 -> 1,700 + 12% x 39,375 = 6,425 - 2,200 = 4,225. 2026: 55,850 -> 6,348, row 6,351; 4,151.
    given = person(row("grandchild", f"{year - 8}-04-04"), year=year, wages=80000, marital="widowed", spouse_death_year=year - 1,
                   maintained_home_for_dependent_child=True)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("head_of_household", back)


@both(-3055, -2776)
def test_a_widower_alone(tmp_path, year, back):
    given = person(year=year, wages=80000, marital="widowed", spouse_death_year=year - 1, maintained_home_for_dependent_child=True)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("single", back)


@both(2854, 2957)
def test_a_widower_with_a_child_at_home(tmp_path, year, back):
    # 5,346 - 2,200 = 3,146, and 5,243 - 2,200 = 3,043.
    given = person(row("stepchild", f"{year - 8}-04-04"), year=year, wages=80000, marital="widowed", spouse_death_year=year - 2)
    done, got, _ = worked(tmp_path, given)
    assert (done.filing_status, got) == ("qualifying_surviving_spouse", back)


@both(2774, 2857)
def test_a_widow_with_a_baby_of_the_year(tmp_path, year, back):
    # "A child is considered to have lived with you for all of 2025 if the child was born ... in 2025" (p. 15). 64,000 with the
    # rates of a couple: 32,500 -> 2,385 + 12% x 8,650 = 3,423, row 3,426, less 2,200. 2026: 31,800 -> 2,480 + 840 = 3,320, row
    # 3,323, less 2,200. The question gives this status as its reason, not that of a person who is no relative.
    given = person(row("child", f"{year}-01-20"), year=year, wages=64000, withheld=4000 if year == 2025 else 3980, marital="widowed",
                   spouse_death_year=year - 1)
    done, got, _ = worked(tmp_path / "a", given)
    assert (done.filing_status, got) == ("qualifying_surviving_spouse", back)
    _, _, ws = answered(tmp_path / "b", given)
    assert [q.variant for q in return_questions(ws, today=DAY[year]).questions if q.id == "lived_all_year"] == ["own_child"]


# ── what another program wrote, and what the questionnaire once asked ─────────
def test_a_home_that_another_program_recorded_keeps_its_meaning(tmp_path):
    # The stored field is the whole test in its description. 70,000 as head with a mother: 5,225 less 500.
    profile, interview, year, documents = person(row("parent", "1955-04-04"), hoh_qualifying_person=True)
    interview = {k: v for k, v in interview.items() if k not in {"us_status", "no_dependents", "presence"}}
    ws = Workspace.open(tmp_path, year)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    for kind, boxes in documents:
        create_document(ws, kind=kind, payer="Example Systems", boxes=boxes)
    result = facts_from_workspace(ws, today=DAY[year])
    assert "paid_home_cost" not in {p.params.get("question") for p in result.problems} and result.statuses == ["head_of_household"]


def test_an_old_yes_to_two_questions_in_one_is_asked_again(tmp_path):
    # "Citizen or resident, or lives in Canada or Mexico" was one question. Only the first of the two brings a credit.
    old = {k: v for k, v in row("child", "2015-05-05").items() if k != "only_resident_of_canada_or_mexico"}
    result, _, _ = answered(tmp_path, person(old), stop=("us_status",))
    open_ = [p.params for p in compute_return(result.facts).problems] if result.facts else [p.params for p in result.problems]
    assert {"question": "us_status", "person": "dependent_1"} in open_


def test_the_income_limits_are_the_years_own():
    # Rev. Proc. 2024-40 sec. 2.24 and Rev. Proc. 2025-32 sec. 4.23.
    assert people.income_limit(2025) == 5200
    kept = engine.law(2026).model_dump()["credits"]["qualifying_relative"]["gross_income_less_than"]
    assert people.income_limit(2026) == kept == 5300


# ── school costs ─────────────────────────────────────────────────────────────
SCHOOL = {"taxpayer.other_items": ["education_costs"], "taxpayer.half_time_toward_degree": False, "taxpayer.aotc_claimed_four_years": False,
          "taxpayer.finished_four_years": False, "taxpayer.drug_felony": False}
FIRST_YEARS = {**SCHOOL, "taxpayer.half_time_toward_degree": True}


@both(3500, 3500)
def test_a_term_that_begins_after_new_year(tmp_path, year, back):
    # 30,000: 14,250 -> 1,475 (2026: 13,900 -> 1,423). 4,000 of tuition: 2,500, of it 1,000 on line 29 and 1,500 against the
    # tax, which is less. All 2,500 withheld and the 1,000 come back.
    said = {**FIRST_YEARS, "taxpayer.education_expenses": 4000}
    assert worked(tmp_path, person(year=year, wages=30000, withheld=2500, born=f"{year - 26}-03-01", says=said))[1] == back


@both(1525, 1577)
def test_books_from_a_shop_count_for_one_credit_only(tmp_path, year, back):
    # 60,000 single: 44,250 -> 5,075 (2026: 43,900 -> 5,023). 20% of 8,000 of tuition; the 800 of books are not asked for.
    given = person(year=year, wages=60000, withheld=5000, says={**SCHOOL, "taxpayer.education_expenses": 8000})
    _, got, seen = worked(tmp_path, given)
    assert got == back and "taxpayer.education_books" not in seen


def test_books_from_a_shop_count_in_the_first_four_years(tmp_path):
    # 2,000 + 25% x (2,000 + 800 - 2,000) = 2,200.
    said = {**FIRST_YEARS, "taxpayer.education_expenses": 2000, "taxpayer.education_books": 800}
    done, _, _ = worked(tmp_path, person(says=said))
    assert (done.forms["f8863"]["27"].amount, done.forms["f8863"]["30"].amount) == (2800, 2200)


@both(-75, -23)
def test_a_course_of_a_company(tmp_path, year, back):
    said = {**SCHOOL, "taxpayer.education_expenses": 4000, "taxpayer.eligible_school": False}
    done, got, _ = worked(tmp_path, person(year=year, wages=60000, withheld=5000, says=said))
    assert got == back and "school_not_eligible" in notes(done) and "f8863" not in done.forms


@both(1475, 1549)
def test_a_daughter_at_a_school_abroad(tmp_path, year, back):
    # As head, 4,025 (3,951), less 500 for her: 5,000 withheld.
    said = {"taxpayer.other_items": ["education_costs"], "taxpayer.education_expenses": 0, "dependent_1.education_expenses": 6000,
            "dependent_1.full_time_student": True, "dependent_1.eligible_school": False}
    given = person(row("child", f"{year - 20}-04-04"), year=year, wages=60000, withheld=5000, says=said)
    assert worked(tmp_path, given)[1] == back


@both(-46, 57)
def test_a_student_without_any_number(tmp_path, year, back):
    # 90,000 joint: 58,500 -> 6,543, row 6,546. 2026: 57,800 -> 2,480 + 3,960 = 6,440, row 6,443.
    said = {"taxpayer.other_items": ["education_costs"], "taxpayer.education_expenses": 0, "spouse.education_expenses": 0,
            "dependent_1.education_expenses": 12000, "dependent_1.full_time_student": True, "dependent_1.has_itin_or_atin": False,
            "dependent_1.half_time_toward_degree": True, "dependent_1.aotc_claimed_four_years": False,
            "dependent_1.finished_four_years": False, "dependent_1.drug_felony": False}
    given = person(row("child", f"{year - 19}-04-04", ssn=False), year=year, wages=90000, withheld=6500, marital="married",
                   spouse="citizen", spouse_born="1980-11-20", status="married_filing_jointly", says=said)
    done, got, _ = worked(tmp_path, given)
    assert got == back and notes(done) & {"student_needs_a_number", "student_needs_a_work_number"}


# ── the earned income credit of somebody who lives with a parent ─────────────
@both(6328, 6427)
def test_a_young_mother_whose_own_mother_files_nothing(tmp_path, year, back):
    # 15,000 of wages: the credit's most, 4,328 (4,427), and 1,700 of the child tax credit: 15% x 12,500 = 1,875 is more.
    # With the 300 withheld.
    given = person(row("child", f"{year - 2}-04-04"), year=year, wages=15000, withheld=300, born=f"{year - 22}-03-01", says={
        "taxpayer.eic_child_of_another": True, "taxpayer.eic_other_has_to_file": False, "taxpayer.full_time_student": True,
        "taxpayer.paid_home_cost": False})
    assert worked(tmp_path, given)[1] == back
    given[1]["return_answers"]["taxpayer.eic_other_has_to_file"] = True
    done, got, _ = worked(tmp_path / "files", given)
    assert got == 2000 and "27c" in done.boxes["f1040"]


# ── the day the return is filed ──────────────────────────────────────────────
@pytest.mark.parametrize("card,back", [("2027-01-10", 10591), ("2027-03-10", 900)])
def test_the_green_card_of_a_spouse_after_new_year(tmp_path, card, back):
    # 36,000 joint: 3,800 -> 380 of tax, taken by the child tax credit. Line 28: 1,700 for each child, 3,400. The earned income
    # credit for two: 7,316 less 21.06% x (36,025 - 31,160) = 6,291. With the 900 withheld. Filed on February 1, 2027.
    given = person(row("child", "2018-04-04"), row("child", "2020-04-04"), year=2026, wages=36000, withheld=900, visa=True,
                   marital="married", spouse="abroad", spouse_born="1991-05-05", status="married_filing_jointly", says={
                       "spouse.resident_all_year": True, "taxpayer.citizen_or_qualified_alien": False})
    given[1]["us_status"]["spouse"] = "green_card"
    given[1]["green_card_since"] = {"spouse": card}
    given[1].pop("ever_in_us")
    assert worked(tmp_path, given)[1] == back


# ── care ─────────────────────────────────────────────────────────────────────
def with_care(*rows, cost, **more):
    given = person(*rows, **more)
    given[0]["income_documents"].append({"kind": "dependent care statement", "status": "missing", "provenance": TOLD})
    given[1]["return_answers"] |= {f"dependent_{i}.care_expenses": cost for i in range(1, len(rows) + 1)}
    return given


@both(3675, 3749)
def test_care_by_an_own_daughter_of_17(tmp_path, year, back):
    # 60,000 as head: 4,025 (3,951), less 2,200 for the son. Nothing for the care: 1,825 (1,751), with 5,500 withheld.
    given = with_care(row("child", f"{year - 4}-04-04"), cost=6000, year=year, wages=60000, withheld=5500,
                      says={"dependent_1.care_paid_to_family": 6000})
    done, got, _ = worked(tmp_path, given)
    assert got == back and "f2441" not in done.forms


@both(425, 477)
def test_care_of_a_partners_child(tmp_path, year, back):
    # The child is a qualifying relative: 500, and for the care only if unable to look after itself. The partner's own income
    # is not on this return. 5,075 - 500 (5,023 - 500) with 5,000 withheld.
    given = with_care(row("other", f"{year - 5}-04-04"), cost=5000, year=year, wages=60000, withheld=5000,
                      says={"dependent_1.unable_to_care_for_self": False})
    result, _, _ = answered(tmp_path, given)
    done = compute_return(result.facts) if not result.problems else None
    assert done is not None and done.outcome.amount == back and done.outcome.kind == "refund" and "f2441" not in done.forms


@both(1375, 1899)
def test_care_of_a_child_the_other_parent_claims(tmp_path, year, back):
    # 70,000 as head: 5,225, less 20% of 3,000 = 600: 4,625. 2026: 5,151 less 35% x 3,000 = 1,050: 4,101.
    said = {"dependent_1.can_be_claimed": False, "dependent_1.released_to_other_parent": True}
    given = with_care(row("child", f"{year - 5}-04-04"), cost=5000, year=year, says=said)
    assert worked(tmp_path, given)[1] == back
