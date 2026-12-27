"""The joint return by choice (IRC 6013(g) and (h)): the hand-worked couples with the choice and without it, when which choice is open, a
choice of an earlier year, and the check of a joint return that was sent."""
from datetime import date, timedelta

import joint_cases as couples
import pytest
from hand_cases import DAY, TOLD, _a, _money, amounts, compare

from taxfill_core.checkup import TaxPayment, amendment_draft, checkup, checkup_facts, days_of, left_after, return_sent
from taxfill_core.compute import joint_choice, joint_compare
from taxfill_core.compute.models import FactDocument, Residency
from taxfill_core.compute_return import compare_choice, compute_return, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.filed_return import as_filed, load_filed_return, save_filed_return, save_history
from taxfill_core.return_answers import return_questions, save_return_answer
from taxfill_core.workspace import Workspace

IDS = [i.split("_")[0] for i in couples.ids()]
FORMS = ("schedule_1", "schedule_2", "schedule_3", "schedule_a", "schedule_a_1040nr", "schedule_b", "schedule_8812", "schedule_oi", "form_8959",
         "form_8960")
# Facts of the without-side that a case tells in words: what was earned, withheld and paid before the move.
BEFORE_THE_MOVE = {
    "jc05": {"taxpayer.nonresident_period_wages": 38000, "taxpayer.nonresident_period_withholding": 7000,
             "taxpayer.nonresident_period_state_tax": 2000, "spouse.nonresident_period_wages": 24000,
             "spouse.nonresident_period_withholding": 3100, "spouse.nonresident_period_state_tax": 1100,
             "spouse.nonresident_period_interest": 1500},
    "jc07": {"mortgage_within_separate_limit": False},
}
IN_TIME = date(2026, 4, 10)  # before the return for 2025 is due
NRA_BOX = "filing_status.nra_spouse_election"


def key(expected):
    """What the case says about one return, as hand_cases.compare reads it."""
    out = {"form": expected["form"].split(" ")[0], "lines": expected["lines"], **{k: dict(expected[k]) for k in FORMS if k in expected}}
    out |= {k: expected[k] for k in ("refund", "amount_owed") if k in expected}
    if expected.get("marked", "").startswith("Dual-Status Return"):
        out["marked"] = expected["marked"]
    for part in out.values():
        if isinstance(part, dict):
            for words in ("8z_text", "fincen_114_required"):
                part.pop(words, None)
    return out


def ticked(done, form="f1040"):
    return set(done.boxes.get(form, ()))


def beside(id_, root, case=None, today=None, **answers):
    case = case or couples.load(id_)
    ws = couples.workspace(case, root, **answers)
    said = {"country_of_citizenship": case["facts"]["people"][1]["citizen_and_resident_of"].split(" (")[0], **BEFORE_THE_MOVE.get(id_, {})}

    def look(ws):
        found = compare_choice(ws, today=today or DAY[ws.year])
        return found, [p for way in found.ways for p in way.problems] if found is not None else []

    return couples.quietly(ws, look, said)[0], case["expected"], ws


# ── the return ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("id_", [i for i in IDS if i != "jc03"])
def test_every_line_of_a_couples_return(id_, tmp_path):
    case = couples.load(id_)
    found, _, _ = couples.settle(case, tmp_path)
    assert found.problems == []
    done, expected = compute_return(found.facts), case["expected"]
    if id_ == "jc07":  # "Attach Form 8960 ... if your [MAGI] is greater than the applicable threshold amount": Andres alone is
        expected["form_8960"] = {"13": 420000, "14": 125000, "15": 295000}
    compare(done, key(expected))
    if done.form == "1040":
        assert ticked(done) >= {NRA_BOX, "filing_status.mfj"}
        choice, names = found.facts.by_choice, expected["choice"]["name_in_the_box"].split(" and ")
        said = {"taxpayer": case["facts"]["people"][0]["name"], "spouse": case["facts"]["people"][1]["name"]}
        assert (f"6013({choice.section})", [said[n] for n in choice.names]) == (expected["choice"]["section"][:7], names)
        needs = expected["choice"].get("first_year_choice_needed") or []
        assert [said[p] for p in choice.first_year] == needs
        assert ("27c" in ticked(done)) == expected.get("line_27c_checked", False)
        if "fincen_114_required" in expected.get("schedule_b", {}):
            assert "7a.fincen.no" in ticked(done, "sched_b")
    else:
        assert found.facts.by_choice is None and NRA_BOX not in ticked(done)


def test_foreign_tax_on_pay_stops_the_joint_return(tmp_path):
    # jc03: an exclusion or a credit for the tax paid in India would lower the tax, and this program has neither form.
    found, _, _ = couples.settle(couples.load("jc03"), tmp_path)
    assert found.facts is None and [(p.code, p.params) for p in found.problems] == [
        ("foreign_tax_on_pay_not_covered", {"person": p}) for p in ("taxpayer", "spouse")]


def test_foreign_pay_without_foreign_tax_is_wages_of_the_whole_year(tmp_path):
    # Pub. 519 (2025) p. 11: "You and your spouse are treated as U.S. residents for the entire year" - 95,000 as in jc03, no relief.
    found, _, _ = couples.settle(couples.load("jc03"), tmp_path, taxpayer__foreign_pay_taxed=False, spouse__foreign_pay_taxed=False)
    done = compute_return(found.facts)
    assert (amounts(done, "f1040")["1a"], done.outcome.amount) == (95000, 9900 - 7146)
    assert "foreign_pay_exclusion_not_checked" in {n.code for n in done.notes}


# ── with the choice and without it ───────────────────────────────────────────
@pytest.mark.parametrize("id_", [i for i in IDS if i != "jc09"])
def test_the_ways_beside_each_other(id_, tmp_path):
    found, expected, _ = beside(id_, tmp_path, today=IN_TIME if id_ == "jc10" else None)
    ways = {w.way: w for w in found.ways}
    assert list(ways) == ["joint_by_choice", *(["separate_by_choice"] if id_ == "jc10" else []), "without_choice"]
    if id_ != "jc03":
        assert [r.computed.outcome.amount for r in ways["joint_by_choice"].returns] == [expected["refund"]]
    without = expected.get("without_choice") or expected["if_the_choice_were_revoked_for_2025"]
    pairs = [(ways["without_choice"], without)]
    if id_ == "jc10":
        pairs.append((ways["separate_by_choice"], expected["two_separate_returns"]))
    for way, told in pairs:
        if id_ == "jc07":    # half of the limit for the mortgage: line 8a is not worked out here
            assert [(p.code, p.params) for p in way.problems] == [("mortgage_interest_limit_not_covered", {"person": "taxpayer"})]
            assert (way.tax, way.back) == (None, None)
            continue
        if id_ == "jc05":    # Additional Medicare Tax beside a nonresident part of the year: the other return is still shown
            assert [(p.code, p.params) for p in way.problems] == [("dual_status_not_covered", {"person": "taxpayer"})]
            assert way.tax is None
        else:
            assert way.problems == []
            assert way.tax == told.get("total_tax", 0)
        for got, told_return in zip(way.returns, told["returns"], strict=True):
            if told_return["form"] == "none":
                assert (got.computed, got.why) == (None, "no_income")
            elif (id_, got.person) == ("jc05", "spouse"):  # her statement for January to April has figures, so the lines alone
                assert {n: a for n, a in amounts(got.computed, "f1040").items() if a} == told_return["lines"]
                assert got.computed.outcome.amount == told_return["amount_owed"]
            elif "lines" in told_return and got.computed is not None:
                if id_ == "jc10" and got.person == "taxpayer":  # the question about accounts abroad was asked for both
                    told_return = {**told_return, "schedule_b": {"2": 180, "4": 180, "7a": "Yes", "8": "No"}}
                compare(got.computed, key(told_return))
                assert NRA_BOX not in ticked(got.computed) or way.way == "separate_by_choice" and got.person == "taxpayer"


def test_no_way_beside_a_joint_return_that_nobody_can_choose(tmp_path):
    assert beside("jc09", tmp_path)[0] is None


@pytest.mark.parametrize("id_, tax, paid, to_pay", [("jc02", 15094, 15300, 0), ("jc06", 6360, 6000, 360), ("jc22", 14892, 15100, 0)])
def test_what_an_extension_takes(id_, tax, paid, to_pay, tmp_path):
    got = beside(id_, tmp_path, today=None if id_ == "jc22" else IN_TIME)[0].extension
    assert (got.tax, got.paid, got.to_pay) == (tax, paid, to_pay)
    if id_ != "jc22":  # Form 4868 is sent by the due date
        assert beside(id_, tmp_path / "late", today=date(2026, 4, 16))[0].extension is None


def test_without_a_first_year_choice_nothing_has_to_wait(tmp_path):
    assert beside("jc01", tmp_path, today=IN_TIME)[0].extension is None


def test_estimated_tax_counts_as_paid_on_the_extension(tmp_path):
    # Form 4868 (2025), line 5: "the total payments you expect to report on your 2025 ... line 33 (excluding Schedule 3, line 10)".
    # jc06 without the choice: 6,360 of tax, 6,000 withheld and 2,000 of estimated tax.
    case = couples.load("jc06")
    case["facts"]["answers"]["estimated_tax_paid"] = 2000
    got = beside("jc06", tmp_path, case, IN_TIME)[0]
    assert got.ways[-1].back == 1640 and (got.extension.paid, got.extension.to_pay) == (8000, 0)


def test_the_way_without_a_choice_in_force_ends_with_the_last_day(tmp_path):
    # 26 CFR 1.6013-6(b)(1)(iii): a revocation counts for a year "if it is filed on or before the last day prescribed by section
    # 6072(a) and 6081(a)".
    for day, open_ in ((date(2026, 10, 15), True), (date(2026, 10, 16), False)):
        ways = beside("jc10", tmp_path / str(day), today=day)[0].ways
        assert [w.way for w in ways] == ["joint_by_choice", "separate_by_choice", *(["without_choice"] if open_ else [])]
        assert [n.params for w in ways for n in w.notes if n.code == "choice_can_be_ended_until"] == (
            [{"date": "2026-04-15", "extended": "2026-10-15"}] if open_ else [])


def test_the_comparison_does_not_need_a_decision(tmp_path):
    # jc01 before anybody has said a word about the choice: the same figures, and the couple's own return is still open.
    case = couples.load("jc01")
    ws = couples.workspace(case, tmp_path, taxpayer__joint_choice=None, spouse__joint_choice=None, taxpayer__spouse_no_income_not_filing=True,
                           taxpayer__blind=False, spouse__blind=False, taxpayer__treaty_residence_abroad=False,
                           **{f"{p}__{q}": said for p in ("taxpayer", "spouse") for q, said in (("foreign_pay", 0), ("other_foreign_income", False))})
    found = facts_from_workspace(ws, today=DAY[2025])
    asked = {(p.params["person"], p.params["question"]) for p in found.problems}  # and nothing else: no refusal
    assert found.facts is None and asked == {
        ("taxpayer", "joint_choice"), ("spouse", "joint_choice"), ("spouse", "first_year_choice")}
    ways = compare_choice(ws, today=DAY[2025]).ways
    assert [(w.tax, w.back) for w in ways] == [(6786, 4014), (11695, -895)]


def test_what_only_the_comparison_needs_can_be_asked_and_answered(tmp_path):
    ws = couples.workspace(couples.load("jc05"), tmp_path, spouse__foreign_pay=0)
    round_ = return_questions(ws, today=DAY[2025], sent=False, compare=True)
    asked = {f"{q.person}.{q.id}": q for q in round_.questions if q.note == "for_the_comparison"}
    assert asked and all(not q.needed for q in asked.values())
    assert asked.keys() & {f"{q.person}.{q.id}" for q in return_questions(ws, today=DAY[2025], sent=False).questions} == set()
    first = next(iter(asked.values()))
    value = {"money": "0", "words": "Nigeria"}.get(first.control, False)
    after = save_return_answer(ws, question=first.id, person=first.person, state="answered", value=value, revision=round_.revision,
                               today=DAY[2025], sent=False, compare=True)
    assert next(q for q in after.questions if (q.id, q.person) == (first.id, first.person)).state == "answered"


# ── which choice is open ─────────────────────────────────────────────────────
TODAY = DAY[2025]
RR, NR, NN = "2023-01-01", "2025-02-01", "2025-12-20"  # first day on H-1B


def two(root, first, second, **more):
    """What is open to two whose H-1B or other status began on these days."""
    return facts_from_workspace(pair(root, first, second, **more), today=more.get("today", TODAY)).joint


def pair(root, first, second, *, statuses=("H-1B", "H-1B"), year=2025, before=None, today=TODAY, answers=None, **more):
    ws = Workspace.open(root, year)

    def person(status, start):
        return {"first_us_entry": {"value": start, "provenance": {"kind": "user_stated"}}, "visa_timeline": [
            {"status": status, "sub_status": "employment", "start": start, "end": None, "provenance": {"kind": "user_stated"}}]}

    def a(value):
        return {"value": value, "provenance": {"kind": "user_stated"}}

    profile = {"identity": {"name": a("Example One"), "dob": a("1990-01-01"), "us_person": a(False), "citizenship_country": a("Brazil")},
               "immigration": person(statuses[0], first),
               "household": {"marital_status": a("married"), "filing_status": a("married_filing_jointly"), "spouse": {
                   "name": a("Example Two"), "dob": a("1990-01-01"), "us_person": a(False), "immigration": person(statuses[1], second)}},
               **more}
    interview = {"us_status": {"taxpayer": "neither", "spouse": "neither"}, "no_dependents": True, "unknown": [],
                 "return_answers": {**({"taxpayer.earlier_joint_choice": before} if before else {}), **(answers or {})},
                 "presence": {p: {"trips": [], "no_trips": True, "day_counts": {}} for p in ("taxpayer", "spouse")}}
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    return ws


def worked(root, first, second, *, status="married_filing_jointly", died=None, recorded=None, wages=90000, papers=(), edit=None, today=TODAY,
           **more):
    """The whole of such a couple's return with one Form W-2 of the taxpayer and ``papers``: the result, and the folder."""
    ws = pair(root, first, second, today=today, **more)
    profile, interview = ws.load_profile(), ws.load_interview()
    profile["household"]["filing_status"] = _a(status)
    if died:
        profile["household"] |= {"marital_status": _a("widowed"), "spouse_death_year": _a(died)}
    if recorded:
        profile["prior_filings"] = {"return_forms": {str(recorded): _a("1040_with_6013_election")}}
    profile["income_documents"] = [{"kind": kind, "status": "not_applicable", "provenance": TOLD}
                                   for kind in ("1095-A", "foreign account statement", "dependent care statement")]
    profile["deductions_and_payments"] = {str(ws.year): {name: _a("none") for name in (
        "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied")}}
    interview["return_answers"]["taxpayer.other_items"] = []
    if edit:
        edit(profile, interview)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    for kind, owner, boxes in (("W-2", "taxpayer", pay(wages)), *papers):
        create_document(ws, kind=kind, owner=owner, payer=f"Example {kind} {owner}", boxes=boxes)

    def look(ws):
        result = facts_from_workspace(ws, today=today)
        return result, result.problems

    return couples.quietly(ws, look)[0], ws


def pay(wages, **more):
    capped = min(wages, 176100)
    return {"1": _money(wages), "2": _money(12000), "3": _money(capped), "4": _money(capped * 0.062), "5": _money(wages),
            "6": _money(wages * 0.0145), **more}


def said(result):
    return [(p.code, p.params.get("question")) for p in result.problems]


@pytest.mark.parametrize("first, second, state, section, names", [
    (RR, RR, "not_needed", None, None), (RR, NN, "open", "g", ["spouse"]), (NN, RR, "open", "g", ["taxpayer"]),
    (RR, NR, "open", "h", ["spouse"]), (NR, NR, "open", "h", ["taxpayer", "spouse"]), (NR, NN, "open", "g", ["spouse"]),
    (NN, NN, "not_open", None, None),
])
def test_the_table_of_the_rules(first, second, state, section, names, tmp_path):
    letters = {RR: "RR", NR: "NR", NN: "NN"}
    row = next(r for r in couples.rules()["decision_table"]["rows"] if sorted((r["spouse_1"], r["spouse_2"])) == sorted(
        (letters[first], letters[second])))
    found = two(tmp_path, first, second)
    assert found.state == state and [(o.section, o.names) for o in found.options] == ([(section, names)] if section else [])
    assert (f"6013({section})" in row["result"]) if section else ("6013" not in row["result"])
    assert found.reasons == (["nobody_a_resident"] if state == "not_open" else [])


@pytest.mark.parametrize("year", [2025, 2026])
@pytest.mark.parametrize("row", couples.rules()["waiting_table"]["rows"], ids=lambda r: r["first_counted_day"])
def test_the_first_day_for_a_return_with_a_first_year_choice(row, year, tmp_path):
    day = date.fromisoformat(row[f"for_tax_year_{year}"])
    start = f"{year}-{row['first_counted_day']}"
    waiting = two(tmp_path / "a", "2020-01-01", start, year=year, today=day - timedelta(days=1))
    option = next(o for o in waiting.options if o.first_year_choices)
    assert (option.section, option.first_year_choices, option.met, option.day) == ("h", ["spouse"], False, day)
    # The other way, without a First-Year Choice, stands beside it.
    assert [(o.section, o.first_year_choices) for o in waiting.options if o is not option] == [("g", [])]
    over = two(tmp_path / "b", "2020-01-01", start, year=year, today=day + timedelta(days=1))
    assert next(o for o in over.options if o.first_year_choices).met


@pytest.mark.parametrize("start, options", [("2025-07-02", [("h", [])]), ("2025-12-02", [("g", [])])])
def test_no_first_year_choice_is_needed_or_possible(start, options, tmp_path):
    found = two(tmp_path, "2020-01-01", start)
    assert [(o.section, o.first_year_choices) for o in found.options] == options


def test_a_spouse_whose_residency_is_open_has_no_choice(tmp_path):
    ws = couples.workspace(couples.load("jc01"), tmp_path)
    interview = ws.load_interview()
    interview["presence"]["spouse"]["no_trips"] = False
    ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    found = facts_from_workspace(ws, today=TODAY)
    assert found.facts is None and found.joint.state == "not_settled" and found.joint.options == [] and found.joint.problems


# ── a choice of an earlier year ──────────────────────────────────────────────
@pytest.mark.parametrize("before, first, second, state, reasons", [
    ("g_in_force", RR, NN, "in_force", []), ("g_in_force", RR, NR, "in_force", []), ("g_in_force", NN, NN, "not_open", ["choice_rests"]),
    ("g_ended", RR, NN, "not_open", ["choice_ended"]), ("g_ended", RR, NR, "open", []), ("h_used", RR, NR, "not_open", ["choice_used"]),
    ("h_used", RR, NN, "open", []), ("g_ended_and_h_used", RR, NN, "not_open", ["choice_ended"]),
    ("g_ended_and_h_used", RR, NR, "not_open", ["choice_used"]), ("g_in_force", RR, RR, "not_needed", []),
])
def test_an_earlier_choice(before, first, second, state, reasons, tmp_path):
    # Pub. 519 (2025) pp. 12 to 14, 26 CFR 1.6013-6(b) and 1.6013-7(b)
    found = two(tmp_path, first, second, before=before)
    assert (found.state, found.reasons) == (state, reasons)
    if state == "in_force":
        assert [(o.section, o.names) for o in found.options] == [("g", ["spouse"])]


# ── a spouse who died ────────────────────────────────────────────────────────
AFTER_DEATH = [("joint_choice_after_death_not_covered", None)]


@pytest.mark.parametrize("status", ["married_filing_jointly", "married_filing_separately"])
def test_a_choice_in_force_holds_for_the_year_of_the_death(status, tmp_path):
    # 26 CFR 1.6013-6(b)(2): it ends "as of the first taxable year of the surviving spouse following the taxable year in which the
    # death occurred". So nobody files Form 1040-NR for that year. First the choice on record is asked about.
    asked = facts_from_workspace(worked(tmp_path / "a", NN, RR, died=2025, recorded=2024, status=status)[1], today=TODAY)
    assert asked.facts is None and said(asked) == [("question_open", "earlier_joint_choice")]
    found, _ = worked(tmp_path / "b", NN, RR, died=2025, recorded=2024, status=status, before="g_in_force")
    assert found.facts is None and said(found) == AFTER_DEATH and found.joint.reasons == ["spouse_died"]


@pytest.mark.parametrize("died", [2025, 2026])
def test_a_choice_for_a_spouse_who_died_is_not_worked(died, tmp_path):
    # 26 CFR 1.6013-6(a)(4)(ii): the statement names, and is signed by, the person who acts for the dead spouse. Nobody is told that the
    # law closes the choice, and a couple that wants a joint return gets no separate one instead.
    found, ws = worked(tmp_path / "a", RR, NN, died=died)
    assert found.facts is None and said(found) == AFTER_DEATH and found.joint.reasons == ["spouse_died"]
    assert "married_filing_jointly" in found.statuses and {q.id for q in return_questions(ws, today=TODAY).questions}.isdisjoint({"joint_choice"})
    alone, _ = worked(tmp_path / "b", RR, NN, died=died, status="married_filing_separately")
    assert alone.problems == [] and (alone.facts.form, alone.facts.filing_status) == ("1040", "married_filing_separately")


def test_a_death_opens_no_choice_to_two_nonresidents(tmp_path):
    assert two(tmp_path, NN, NN).reasons == ["nobody_a_resident"]
    found, _ = worked(tmp_path / "a", NN, NN, died=2025)
    assert found.problems == [] and found.joint.reasons == ["nobody_a_resident"] and found.facts.form == "1040-NR"


def test_a_choice_made_with_the_return_stands_after_a_later_death(tmp_path):
    ws = worked(tmp_path, RR, NN, died=2026)[1]
    found = facts_from_workspace(ws, today=TODAY, sent=joint_choice.Sent("1040", date(2026, 4, 2), True))
    assert found.joint.state == "open" and "joint_choice_after_death_not_covered" not in {p.code for p in found.problems}


@pytest.mark.parametrize("recorded, asked", [(2022, True), (2023, True), (2024, True), (2021, False)])
def test_a_choice_on_record_is_asked_about(recorded, asked, tmp_path):
    ws = worked(tmp_path / "a", RR, NN, recorded=recorded, answers=BOTH)[1]
    found = facts_from_workspace(ws, today=TODAY)
    assert found.joint.state == ("not_settled" if asked else "open") and said(found) == [("question_open", "earlier_joint_choice")]
    if asked:  # "none" does not go with the record
        found = worked(tmp_path / "b", RR, NN, recorded=recorded, before="none", answers=BOTH)[0]
        assert [p.params for p in found.problems if p.code == "facts_contradict"] == [{"questions": ["earlier_joint_choice", "filed_forms"]}]


# ── the First-Year Choice before it ──────────────────────────────────────────
AUTUMN = "2025-10-01"  # a nonresident in 2025 who can make the First-Year Choice
BOTH = {f"{p}.joint_choice": "choose" for p in ("taxpayer", "spouse")}


def test_who_made_it_the_year_before_cannot_make_it_again(tmp_path):
    # Pub. 519 (2025) p. 10: only somebody who was no resident in the year before.
    found = two(tmp_path / "a", RR, AUTUMN, answers={"spouse.first_year_choice_last_year": True})
    assert [(o.section, o.first_year_choices) for o in found.options] == [("g", [])]
    found = two(tmp_path / "b", AUTUMN, AUTUMN, answers={f"{p}.first_year_choice_last_year": True for p in ("taxpayer", "spouse")})
    assert (found.state, found.reasons) == ("not_open", ["first_year_choice_closed"])


def test_a_resident_of_the_year_before_makes_no_first_year_choice(tmp_path):
    def two_stays(profile, interview):
        row = profile["household"]["spouse"]["immigration"]["visa_timeline"][0]
        profile["household"]["spouse"]["immigration"]["visa_timeline"] = [
            {**row, "start": "2024-05-01", "end": "2024-12-15"}, {**row, "start": "2025-11-05"}]
        interview["presence"]["spouse"] |= {"trips": [{"left": "2024-12-15", "returned": "2025-11-05"}], "no_trips": False}

    # 2025: 57 days and a third of 229 are less than 183. 2024 alone had more.
    found = worked(tmp_path, RR, "2024-05-01", edit=two_stays)[0].joint
    assert found.sides[1].december_31 == "nonresident" and [(o.section, o.first_year_choices) for o in found.options] == [("g", [])]


def test_a_spouse_who_was_a_resident_the_year_before_is_one_from_january_1(tmp_path):
    # 26 CFR 301.7701(b)-4(e)(1): a resident of the preceding year who is one in this year too has no gap at its beginning.
    def back_in_february(profile, interview):
        interview["presence"]["spouse"] |= {"trips": [{"left": "2024-12-20", "returned": "2025-02-01"}], "no_trips": False}

    found = worked(tmp_path, RR, RR, edit=back_in_february)[0].joint
    assert (found.state, found.sides[1].residency.status) == ("not_needed", "resident")


def test_the_return_that_was_sent_leaves_or_closes_the_first_year_choice(tmp_path):
    ws, day = pair(tmp_path, AUTUMN, AUTUMN), two(tmp_path / "b", AUTUMN, AUTUMN).options[0].day

    def after(*sent):
        found = facts_from_workspace(ws, today=TODAY, sent=joint_choice.Sent(*sent)).joint
        return found.state, found.reasons

    assert after("1040", day, True) == ("open", [])  # on the very day on which the test is met
    assert after("1040", day - timedelta(days=1), True) == ("not_open", ["sent_before_the_day"])
    assert after("1040-NR", day) == ("not_open", ["first_year_choice_not_made"])


def test_one_of_the_two_alone_chooses_nothing(tmp_path):
    found = worked(tmp_path / "a", RR, NN, before="none", answers={"taxpayer.joint_choice": "choose"})[0]
    assert found.facts is None and [(p.code, p.params) for p in found.problems] == [("question_open", {"question": "joint_choice", "person": "spouse"})]
    # A joint return was wanted, one of them says no, and a separate one is what is left: that is said.
    found = worked(tmp_path / "b", RR, NN, before="none", answers={"taxpayer.joint_choice": "choose", "spouse.joint_choice": "do_not_choose"})[0]
    assert found.facts.filing_status == "married_filing_separately" and found.facts.by_choice is None
    assert [n.params for n in found.facts.notes if n.code == "joint_return_not_open"] == [{"reasons": []}]


def test_every_part_of_the_first_year_choice_is_asked(tmp_path):
    def asked(root, **answers):
        ws = worked(root, AUTUMN, AUTUMN)[1]
        interview = ws.load_interview()
        interview["return_answers"] = {"taxpayer.other_items": [], "taxpayer.earlier_joint_choice": "none", **BOTH,
                                       **{k.replace("__", "."): v for k, v in answers.items()}}
        ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
        return facts_from_workspace(ws, today=TODAY).problems

    make = {f"{p}__first_year_choice": "make" for p in ("taxpayer", "spouse")}
    open_ = [p.params["person"] for p in asked(tmp_path / "a", **make) if p.params.get("question") == "first_year_choice_last_year"]
    assert open_ == ["taxpayer", "spouse"]
    # Both choose the joint return, and neither makes the choice that it needs.
    refused = asked(tmp_path / "b", taxpayer__first_year_choice="do_not_make", spouse__first_year_choice="do_not_make")
    assert {"questions": ["first_year_choice", "joint_choice"]} in [p.params for p in refused if p.code == "facts_contradict"]


# ── what this program does not work, and what is in doubt ────────────────────
def codes(items):
    return {i.code for i in items}


@pytest.mark.parametrize("answer, code", [
    ("taxpayer__treaty_residence_abroad", "treaty_residence_abroad_not_covered"), ("spouse__other_foreign_income", "other_foreign_income_not_covered")])
def test_what_stops_the_joint_return(answer, code, tmp_path):
    found, _, _ = couples.settle(couples.load("jc01"), tmp_path, **{answer: True})
    assert found.facts is None and codes(found.problems) == {code}


def test_the_treaty_of_a_spouse_who_studied_is_named(tmp_path):
    ws = couples.workspace(couples.load("jc02"), tmp_path)
    look = lambda ws: ((r := facts_from_workspace(ws, today=TODAY)), r.problems)  # noqa: E731
    assert "spouse_treaty_not_checked" not in codes(compute_return(couples.quietly(ws, look)[0].facts).notes)
    create_document(ws, kind="W-2", owner="spouse", payer="Example Campus", boxes={**dict.fromkeys("3456", "0.00"), "1": "900.00", "2": "0.00"})
    assert "spouse_treaty_not_checked" in codes(compute_return(couples.quietly(ws, look)[0].facts).notes)


def test_whose_name_goes_beside_the_box_can_be_in_doubt(tmp_path):
    notes = {}
    for name, first in (("dual", NR), ("resident", RR)):
        notes[name] = [n.params for n in worked(tmp_path / name, first, NN, before="none", answers=BOTH)[0].facts.notes if n.code == "joint_choice_name_not_settled"]
    assert notes == {"dual": [{"names": ["spouse"]}], "resident": []}


def test_the_accounts_of_who_is_no_us_person_do_not_count_for_the_fbar(tmp_path):
    # 31 CFR 1010.350(b)(2): "a resident alien under 26 U.S.C. 7701(b)". The choice of the couple makes nobody one, a First-Year Choice does.
    def look(root, first, second, **answers):
        def accounts(profile, interview):
            profile["income_documents"][1]["status"] = "missing"
        ws = worked(root, first, second, before="none", edit=accounts, answers={**BOTH, "taxpayer.foreign_accounts_over_10000": True, **answers})[1]
        row = next(q for q in return_questions(ws, today=TODAY).questions if q.id == "foreign_accounts_over_10000")
        found = facts_from_workspace(ws, today=TODAY)
        return row.variant, [n.params for n in compute_return(found.facts).notes if n.code == "fbar_without_accounts_of"]

    assert look(tmp_path / "a", RR, NN) == ("only_taxpayer", [{"person": "spouse"}])
    assert look(tmp_path / "b", NN, RR) == ("only_spouse", [{"person": "taxpayer"}])
    assert look(tmp_path / "c", RR, NR) == ("joint", [])
    made = {"spouse.first_year_choice": "make", "spouse.first_year_choice_last_year": False}
    assert look(tmp_path / "d", RR, AUTUMN, **made) == ("joint", [])


@pytest.mark.parametrize("mine, theirs, alone", [
    ("F-1", "F-2", []), ("H-1B", "F-2", ["spouse"]), ("F-2", "H-1B", ["taxpayer"]), ("H-1B", "H-4", [])])
def test_days_as_family_of_nobody_with_such_a_status_are_in_doubt(mine, theirs, alone, tmp_path):
    # 26 CFR 301.7701(b)-3(b)(8): "derived from and dependent on the visa classification of the exempt individual"
    found = two(tmp_path, RR, RR, statuses=(mine, theirs))
    assert [s.person for s in found.sides if s.family_alone] == alone


def test_every_reason_is_listed():
    assert {"nobody_a_resident", "choice_rests", "choice_ended", "choice_used", "first_year_choice_not_made", "sent_before_the_day"
            } <= joint_choice.REASONS


# ── the tax on investment income ─────────────────────────────────────────────
@pytest.mark.parametrize("together, tax", [(False, None), (True, 171)])
def test_the_second_election_is_the_couples(together, tax, tmp_path):
    # jc05: each alone is under 125,000 or without such income, so there is no tax. Together 334,500 is 84,500 over 250,000: 3.8% of
    # the 4,500 of interest is 171 (IRC 1411; 26 CFR 1.1411-2(a)(2)).
    found, _, _ = couples.settle(couples.load("jc05"), tmp_path, taxpayer__investment_tax_together=together)
    done = compute_return(found.facts)
    assert amounts(done, "sched_2").get("12") == tax
    assert ("investment_tax_election_made" in {n.code for n in done.notes}) == together
    assert ("elections.section_6013h" in ticked(done, "f8960")) == together and "elections.section_6013g" not in ticked(done, "f8960")


def interest(owner, amount=5000):
    return "1099-INT", owner, {"1": _money(amount)}


@pytest.mark.parametrize("second", [False, True])
def test_no_second_election_where_the_resident_owes_no_such_tax(second, tmp_path):
    # 26 CFR 1.1411-2(a)(2)(iii)(B)(2): it is made for the first year "in which the United States taxpayer is subject to tax under section
    # 1411 ... without regard to the effect of the section 6013(g) election". 102,500 is under 125,000, and a nonresident is not under it.
    couple = {"wages": 100000, "papers": [interest("joint")]}
    answers = {**BOTH, "spouse.foreign_pay": 200000, "taxpayer.investment_tax_together": second, "taxpayer.investment_tax_together_before": second}
    done = compute_return(worked(tmp_path / "a", RR, NN, before="none", answers=answers, **couple)[0].facts)
    assert amounts(done, "f1040")["11a"] == 305000 and amounts(done, "sched_2").get("12") is None
    assert "investment_tax_election_goes_on" not in codes(done.notes)
    # One of an earlier year goes on with the choice: 3.8% of 5,000, because 305,000 is over the 250,000 of both.
    done = compute_return(worked(tmp_path / "b", RR, NN, before="g_in_force", answers=answers, **couple)[0].facts)
    assert amounts(done, "sched_2").get("12") == (190 if second else None)


@pytest.mark.parametrize("before, made, owed, asked, tax", [
    # A choice of this year: the year has to be the first in which the resident is under the tax, whatever came of it then.
    ("none", None, None, "investment_tax_owed_before", None),
    ("none", None, True, None, 190),
    ("none", None, False, "investment_tax_together", None),
    # One in force: the second one can be in force as well, and then nobody is asked for it again.
    ("g_in_force", None, None, "investment_tax_together_before", None),
    ("g_in_force", True, None, None, 1900),
    ("g_in_force", False, None, "investment_tax_owed_before", None),
    ("g_in_force", False, True, None, 190),
    ("g_in_force", False, False, "investment_tax_together", None),
])
def test_the_second_election_only_in_its_year(before, made, owed, asked, tax, tmp_path):
    # 26 CFR 1.1411-2(a)(2)(iii)(B)(2) and (3). The resident has 200,000 of pay and 5,000 of interest: 190 alone. With the interest of
    # the spouse, 45,000, it is 1,900 for both together: 3.8% of 50,000 (305,000 is 55,000 over).
    said = {**BOTH, "spouse.foreign_pay": 55000, "taxpayer.investment_tax_together_before": made, "taxpayer.investment_tax_owed_before": owed}
    _, ws = worked(tmp_path, RR, NN, before=before, answers={k: v for k, v in said.items() if v is not None}, wages=200000,
                   papers=[interest("taxpayer"), interest("spouse", 45000)])
    interview = ws.load_interview()
    for name, value in (("before", made), ("owed", owed), ("together", None)):
        if value is None:
            interview["return_answers"].pop({"before": "taxpayer.investment_tax_together_before", "owed": "taxpayer.investment_tax_owed_before",
                                             "together": "taxpayer.investment_tax_together"}[name], None)
    ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    found = facts_from_workspace(ws, today=TODAY)
    assert [p.params["question"] for p in found.problems] == ([asked] if asked else [])
    if tax is not None:
        done = compute_return(found.facts)
        assert amounts(done, "sched_2")["12"] == tax
        assert ("investment_tax_election_too_late" in codes(done.notes), "investment_tax_election_goes_on" in codes(done.notes)) == (bool(owed), bool(made))


@pytest.mark.parametrize("made", [None, False, True])
def test_the_second_election_reaches_a_separate_return_of_the_nonresident(made, tmp_path):
    # Example of 26 CFR 1.1411-2(a)(2)(iii): without it a nonresident is not under the tax (IRC 1411(e)(1)); with it both are residents for it.
    answers = {"taxpayer.investment_tax_together_before": made} if made is not None else {}
    _, ws = worked(tmp_path, NN, RR, before="g_in_force", status="married_filing_separately", answers=answers, wages=200000, papers=[interest("taxpayer")])
    if made is None:
        interview = ws.load_interview()
        interview["return_answers"].pop("taxpayer.investment_tax_together_before", None)
        ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    found = facts_from_workspace(ws, today=TODAY)
    assert [(p.code, p.params.get("question")) for p in found.problems] == {
        None: [("question_open", "investment_tax_together_before")], False: [], True: [("investment_tax_apart_not_covered", None)]}[made]
    if made is False:
        assert amounts(compute_return(found.facts), "sched_2").get("12") is None


def test_pay_from_abroad_counts_for_the_tax_on_investment_income(tmp_path):
    answers = {**BOTH, "taxpayer.foreign_pay": 100000}
    done = compute_return(worked(tmp_path, RR, NN, before="none", answers=answers, wages=100000, papers=[interest("taxpayer")])[0].facts)
    assert amounts(done, "f8960")["13"] == 205000 and amounts(done, "sched_2")["12"] == 190


@pytest.mark.parametrize("first, second, wages, papers, people", [
    (NR, NR, 200000, [("W-2", "spouse", pay(200000)), interest("taxpayer"), interest("spouse")], ["taxpayer", "spouse"]),
    (RR, NR, 200000, [("W-2", "spouse", pay(200000)), interest("taxpayer"), interest("spouse")], ["taxpayer", "spouse"]),
    (NR, NN, 200000, [interest("taxpayer")], ["taxpayer"]),         # only the income after the move is under it, and that is not told apart
    (RR, NN, 126000, [interest("taxpayer"), ("1098-E", "taxpayer", {"1": "1000.00"})], ["taxpayer"]),  # whose deduction it is
])
def test_the_tax_on_investment_income_that_is_not_worked(first, second, wages, papers, people, tmp_path):
    found = worked(tmp_path, first, second, before="none", answers=BOTH, wages=wages, papers=papers)[0]
    assert [p.params for p in found.problems if p.code == "investment_tax_of_each_not_covered"] == [{"people": people}]


# ── how the two returns divide what both have ────────────────────────────────
def test_no_cent_of_a_joint_account_is_lost():
    account = FactDocument(id="a", kind="1099-INT", owner="joint", payer="Example Bank", boxes={"1": "100.01", "payer_tin": "x"})
    halves = [joint_compare._halves([account], p)[0].boxes["1"] for p in ("taxpayer", "spouse")]
    assert sorted(halves) == ["50.00", "50.01"]


def test_pay_from_abroad_of_a_resident_stops_a_return_of_ones_own(tmp_path):
    ways = beside("jc01", tmp_path, taxpayer__foreign_pay=1000)[0].ways
    assert ways[0].problems == [] and [(p.code, p.params) for p in ways[1].problems] == [
        ("other_foreign_income_not_covered", {"person": "taxpayer"})]


def test_what_nobody_divided_stops_the_two_returns(tmp_path):
    case = couples.load("jc05")
    case["facts"]["answers"]["estimated_tax_paid"] = 1000
    ways = beside("jc05", tmp_path, case)[0].ways
    assert ways[0].problems == [] and ways[1].tax is None and ("cannot_be_divided", "estimated_tax_paid") in [
        (p.code, p.params.get("question")) for p in ways[1].problems]


def test_if_one_itemizes_the_other_must_too(tmp_path):
    # Instructions for Form 1040 (2025), line 12: with the choice in force both are residents, and each has a return.
    ws = worked(tmp_path, RR, NN, before="g_in_force", answers=BOTH, today=IN_TIME, papers=[
        ("W-2", "spouse", pay(50000)), ("W-2", "taxpayer", pay(60000, **{"15_state": "CA", "17": "20000.00"}))])[1]

    def look(ws):
        found = compare_choice(ws, today=IN_TIME)
        return found, [p for way in found.ways for p in way.problems]

    ways = {w.way: w for w in couples.quietly(ws, look, {"country_of_citizenship": "Brazil"})[0].ways}
    mine, theirs = (r.computed for r in ways["separate_by_choice"].returns)
    assert "sched_a" in mine.forms and amounts(theirs, "f1040").get("12e", 0) == 0 and amounts(theirs, "f1040")["15"] == 50000


# ── a joint return that was sent ─────────────────────────────────────────────
def sent(id_, root, statement, choose=True, filed_return=None, today=TODAY, **facts_of_the_case):
    ws, given, filed, history = was_sent(id_, root, statement, choose, filed_return, today, **facts_of_the_case)
    result = checkup(filed, given, history, today=today)
    return result, amendment_draft(result, filed, history)


def was_sent(id_, root, statement, choose=True, filed_return=None, today=TODAY, answers=None, status="married_filing_jointly", said=None,
             **facts_of_the_case):
    """The folder of the return, what the checkup is given, the return and its history. ``said``: what else the history has."""
    case = couples.load(id_)
    case["facts"]["answers"] |= facts_of_the_case
    facts = filed_return or case["facts"].pop("filed_return")
    ws = couples.workspace(case, root, **(answers or {}), **{f"{p}__joint_choice": "choose" if choose else "do_not_choose" for p in ("taxpayer", "spouse")})
    names = [f"{n}" for n in ("1a", "2b", "9", "11a", "12e", "14", "15", "16", "18", "22", "24", "25a", "25d", "26", "33", "34", "35a", "36", "38")]
    record = save_filed_return(ws, {"form": "1040", "filing_status": status, "lines": {"f1040": {
        n: {"state": "amount", "amount": str(facts["lines"][n])} if n in facts["lines"] else {"state": "blank"} for n in dict.fromkeys([*names, *facts["lines"]])}}}, revision="")
    save_history(ws, {"filed_on": facts["sent_on"], "extended": False, "payments": [], "refund_received": str(facts["refund_received"]),
                      "irs_changed": False, "amended_before": False, "spouse_filed": False, "joint_statement": statement, **(said or {})},
                 revision=record.revision, today=today)

    def look(ws):
        given = checkup_facts(ws, today=today)
        return given, given.problems

    given, _ = couples.quietly(ws, look)
    record = load_filed_return(ws)
    return ws, given, as_filed(record.filed, 2025), record.history.facts()


def test_a_joint_return_without_the_statement_is_repaired_with_it(tmp_path):
    result, draft = sent("jc08", tmp_path, False)
    compare(result.computed, key(couples.load("jc08")["expected"]))
    form = result.form_check
    assert (form.code, form.conditions, form.by_choice) == ("same_form", ["joint_return_without_statement"], "h")
    assert form.joint_choice_until == date(2029, 4, 15) and any("1.6013-6" in c.source or "519" in c.source for c in form.citations)
    # 1,894 came and 1,882 is right: 12 goes back.
    assert (result.totals.difference, result.totals.still_open, result.totals.direction) == (-12, -12, "pay")
    assert draft.missing == [] and draft.op == "form_1040x" and any("6013(h)" in t for t in draft.explanation)


def test_a_later_payment_leaves_more_time_for_the_choice(tmp_path):
    # 26 CFR 1.6013-6(a)(4)(ii) and IRC 6511(a): three years from the return or two from the payment, whichever is later.
    today = date(2027, 7, 1)
    _, given, filed, history = was_sent("jc08", tmp_path, False, today=today)
    for day, until in ((date(2027, 3, 1), date(2029, 4, 15)), (date(2027, 6, 1), date(2029, 6, 1))):
        paid = history.model_copy(update={"payments": [TaxPayment(kind="after_filing", amount=100, paid_on=day)]})
        assert checkup(filed, given, paid, today=today).form_check.joint_choice_until == until


def test_the_same_return_for_a_couple_that_does_not_choose(tmp_path):
    result, draft = sent("jc08", tmp_path, False, choose=False, foreign_accounts=False)
    assert (result.computed.form, result.computed.filing_status) == ("1040", "married_filing_separately")
    assert result.totals.recomputed.total_tax == 11376 and result.totals.still_open == -6270
    assert result.form_check.conditions[0] == "joint_return_without_statement" and result.form_check.joint_choice_until == date(2029, 4, 15)
    assert "joint_return_not_open" in {u.code for u in draft.missing} or "dual_status_not_covered" in {u.code for u in draft.missing}


@pytest.mark.parametrize("more", [{"1a": 30000, "9": 30000}, {"25a": 2500, "25d": 2500}, {"26": 500}, {"2b": 200, "9": 200}])
def test_income_that_nobody_entered_leaves_the_amount_open(more, tmp_path):
    # The joint return of jc08 with pay, tax held back, estimated tax or interest beyond the taxpayer's papers: what was paid and
    # refunded on it is not the taxpayer's alone.
    was = couples.load("jc08")["facts"]["filed_return"]
    lines = {**was["lines"], **{n: was["lines"].get(n, 0) + amount for n, amount in more.items()}}
    result, _ = sent("jc08", tmp_path, False, choose=False, filed_return={**was, "lines": lines}, foreign_accounts=False)
    assert result.computed.filing_status == "married_filing_separately"
    assert result.totals.still_open is None and "separate_beside_joint" in codes(result.totals.notes)


def with_pay_abroad(root, **more):
    case = couples.load("jc08")
    was = case["facts"]["filed_return"]
    lines = {**was["lines"], **{n: was["lines"][n] + more.get("on_it", 0) for n in ("1a", "9")}}
    answers = {"spouse__foreign_pay": 5400, "spouse__foreign_pay_taxed": False}
    ws, given, filed, history = was_sent("jc08", root, False, filed_return={**was, "lines": lines}, answers=answers)
    result = checkup(filed, given, history, today=TODAY)
    return result, amendment_draft(result, filed, history)


def test_pay_from_abroad_that_was_left_out_is_no_rounding(tmp_path):
    # Pub. 519 (2025) p. 11: "You and your spouse are taxed on worldwide income."
    result, draft = with_pay_abroad(tmp_path)
    row = next(d for d in result.line_diffs if d.line == "1a")
    assert (row.difference, [(r.code, r.params) for r in row.reasons]) == (
        5400, [("foreign_pay_left_out", {"amount": 5400, "questions": ["spouse.foreign_pay"]})])
    assert "Pay of $5,400 for work outside the United States was left off the original return." in draft.explanation


def test_pay_from_abroad_that_is_on_the_return_explains_the_wages(tmp_path):
    check = next(c for c in with_pay_abroad(tmp_path, on_it=5400)[0].document_checks if c.check == "wages")
    assert [(h.code, h.params) for h in check.hints] == [("foreign_pay_on_return", {"amount": 5400})]


def test_each_way_after_the_refund_that_came(tmp_path):
    # jc08 got 1,894 back. 1,882 is right with the choice, and 4,376 is owed without it.
    ws, _, filed, history = was_sent("jc08", tmp_path, False)
    assert left_after(filed, history, 2025, [1882, -4376, None]) == [-12, -6270, None]
    assert left_after(filed, history.model_copy(update={"irs_changed": True}), 2025, [1882]) == [None]
    assert left_after(filed, history.model_copy(update={"refund_received": None}), 2025, [1882]) == [None]


def test_an_account_abroad_in_a_year_of_two_parts(tmp_path):
    # The return of a year with two parts has the questions about the account on Schedule B. The comparison leaves them out.
    result, _ = sent("jc08", tmp_path / "a", False, choose=False)
    assert result.problems == [] and "7a.yes" in result.computed.boxes["sched_b"]
    without = beside("jc08", tmp_path / "b")[0].ways[-1]
    assert (without.tax, without.back - 1894) == (11376, -6270) and "foreign_accounts_left_out" in {n.code for n in without.notes}
    assert {(d.form, d.line): d.recomputed for d in result.line_diffs}["f1040", "24"] == 11376


def test_with_the_statement_the_choice_counts_as_made(tmp_path):
    result, _ = sent("jc08", tmp_path, True, choose=False)
    assert (result.form_check.conditions, result.form_check.by_choice, result.form_check.joint_choice_until) == ([], "h", None)
    assert (result.computed.filing_status, result.totals.still_open) == ("married_filing_jointly", -12)


def test_before_the_statement_is_known_nothing_is_concluded(tmp_path):
    result, _ = sent("jc08", tmp_path, None)
    assert result.computed is None and result.form_check.code == "joint_statement_unknown"
    assert [p.code for p in result.problems] == ["joint_statement_unknown"]


@pytest.mark.parametrize("statement", [None, False, True])
def test_a_joint_return_of_two_who_have_no_choice(statement, tmp_path):
    result, _ = sent("jc09", tmp_path, statement)
    compare(result.computed, key(couples.load("jc09")["expected"]))
    form = result.form_check
    assert (form.code, form.expected, form.conditions[0], form.joint_choice_until) == (
        "other_form", "1040-NR", "joint_return_of_two_nonresidents", None)
    assert form.joint_reasons == ["nobody_a_resident"] and form.by_choice is None
    assert result.totals.still_open == -3623


def test_a_first_year_choice_after_the_return_is_promised_to_nobody(tmp_path):
    # jc02 as a joint return of April 10, 2026: the test for 2026 was met only on June 2 (IRC 7701(b)(4)(E)).
    was = {"lines": couples.load("jc02")["expected"]["lines"], "sent_on": "2026-04-10", "refund_received": 8010}
    early, _ = sent("jc02", tmp_path / "a", True, filed_return=was)
    without, _ = sent("jc02", tmp_path / "b", False, filed_return=was)
    assert early.form_check.conditions[0] == without.form_check.conditions[0] == "joint_choice_not_settled"
    assert early.form_check.joint_reasons == ["sent_before_the_day"] and without.form_check.joint_reasons == ["first_year_choice_not_made"]
    assert early.form_check.joint_choice_until is None and early.form_check.expected == "1040-NR"


@pytest.mark.parametrize("today", [date(2026, 12, 26), date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 1)])
def test_a_joint_return_sent_too_early_never_becomes_good(today, tmp_path):
    # The year whose days count is over on December 31, and the day the test was met stays June 2, 2026.
    was = {"lines": couples.load("jc02")["expected"]["lines"], "sent_on": "2026-04-10", "refund_received": 8010}
    early, _ = sent("jc02", tmp_path / "a", True, filed_return=was, today=today)
    assert early.form_check.joint_reasons == ["sent_before_the_day"] and early.form_check.by_choice is None
    in_time, _ = sent("jc02", tmp_path / "b", True, filed_return={**was, "sent_on": "2026-06-02"}, today=today)
    assert in_time.form_check.by_choice == "h" and in_time.form_check.conditions == []


def test_a_couples_first_year_choice_on_a_late_return(tmp_path):
    # As of one person: the statement goes with a return in time (26 CFR 301.7701(b)-4(c)(3)(v)). There was no more time than April 15.
    was = {"lines": couples.load("jc02")["expected"]["lines"], "sent_on": "2026-06-02", "refund_received": 8010}
    result, _ = sent("jc02", tmp_path / "a", True, filed_return=was)
    assert "first_year_choice_may_be_late" in codes(result.unable)
    result, _ = sent("jc08", tmp_path / "b", True, choose=False)  # no First-Year Choice in it
    assert not {"first_year_choice_late", "first_year_choice_may_be_late"} & set(codes(result.unable))


@pytest.mark.parametrize("missing", ["the stays", "the day it was sent"])
def test_a_couple_is_told_that_the_day_is_not_known(missing, tmp_path):
    # Another program recorded 250 days for 2026, and nobody can say when the test was met.
    was = {"lines": couples.load("jc02")["expected"]["lines"], "sent_on": "2026-04-10", "refund_received": 8010}
    ws, given, filed, history = was_sent("jc02", tmp_path, True, filed_return=was, today=date(2027, 1, 1))
    if missing == "the stays":
        profile = ws.load_profile()
        for person in (profile, profile["household"]["spouse"]):
            person["residency_facts"] = {"days_in_us": {"2026": _a(250)}}
        ws.save_answers(profile=profile, interview=ws.load_interview(), expected_revision=None)
    else:
        history = save_history(ws, {"extended": False, "joint_statement": True, "refund_received": "8010"}, revision=ws.filed_revision(),
                               today=date(2027, 1, 1)).history.facts()

    def look(ws):
        given = checkup_facts(ws, today=date(2027, 1, 1))
        return given, given.problems

    given, _ = couples.quietly(ws, look, {"first_year_choice": "make"})
    form = checkup(filed, given, history, today=date(2027, 1, 1)).form_check
    assert (form.by_choice, form.conditions) == ("h", ["first_year_choice_day_unknown"])
    assert form.test_met_on == (None if missing == "the stays" else date(2026, 6, 2))


SEPARATE = {"1a": 92000, "9": 92000, "11a": 92000, "12e": 15750, "14": 15750, "15": 76250, "16": 11692, "18": 11692, "22": 11692, "24": 11692,
            "25a": 10800, "25d": 10800, "33": 10800, "37": 892}


def apart(root, sent_on, id_="jc01", today=TODAY, **said):
    was = {"lines": SEPARATE, "sent_on": sent_on, "refund_received": 0}
    return was_sent(id_, root, None, filed_return=was, today=today, status="married_filing_separately", said=said)


@pytest.mark.parametrize("sent_on, more, today", [
    ("2026-10-10", {"extended": True}, date(2026, 12, 22)),
    ("2026-04-10", {"payments": [{"kind": "after_filing", "amount": "100", "paid_on": "2027-12-01"}]}, date(2028, 1, 10)),
])
def test_a_joint_return_after_a_separate_one_has_three_years_from_the_due_date(sent_on, more, today, tmp_path):
    # IRC 6013(b)(2)(A): "without regard to any extension of time granted to either spouse", and no payment makes it longer.
    _, given, filed, history = apart(tmp_path, sent_on, today=today, **more)
    calendar, days = days_of(filed, given, history, today, compute_return(given.facts))
    assert calendar.choice() == date(2029, 4, 15)
    claims = [d for d in days if d.code.startswith("refund_claim")]
    assert [(d.code, d.date, d.params["counted_from"], d.later) for d in claims] == [("refund_claim_joint", date(2029, 4, 15), "2026-04-15", [])]
    assert calendar.claimable(calendar.latest, None) is None
    # April 15, 2029 is a Sunday and April 16 a holiday in D.C.: for sure it is over on the 18th (26 CFR 301.7503-1(a)).
    for day, for_sure in ((date(2029, 4, 16), False), (date(2029, 4, 17), False), (date(2029, 4, 18), True)):
        after, days = days_of(filed, given, history, day, compute_return(given.facts))
        assert (after.claimable(after.known, None), after.claimable(after.latest, None)) == (0, 0 if for_sure else None)
        [claim] = [d for d in days if d.code == "refund_claim_joint"]
        assert (claim.date, claim.passed, claim.unsure) == (date(2029, 4, 15), for_sure, not for_sure)
        assert [(x.why, x.until) for x in claim.later] == ([] if for_sure else [("joint_day", date(2029, 4, 17))])


def test_a_couple_of_two_residents_has_the_same_last_day_for_a_joint_return(tmp_path):
    # The law speaks of every couple. This one needs no choice.
    today = date(2026, 12, 22)
    _, given, filed, history = apart(tmp_path, "2026-10-10", today=today, extended=True)
    joint = compute_return(given.facts).model_copy(update={"filing_status": "married_filing_jointly"})
    plain = given.model_copy(update={"facts": given.facts.model_copy(update={"by_choice": None}), "joint": None, "spouse": "resident"})
    assert [d.date for d in days_of(filed, plain, history, today, joint)[1] if d.code.startswith("refund_claim")] == [date(2029, 4, 15)]


@pytest.mark.parametrize("today, spouse_filed, reasons", [
    (date(2026, 10, 15), False, []), (date(2026, 10, 16), False, ["first_year_choice_not_made"]), (date(2026, 10, 16), True, []),
    (date(2026, 10, 16), None, []),
])
def test_the_first_year_choice_of_a_spouse_who_sent_nothing_ends_with_the_time(today, spouse_filed, reasons, tmp_path):
    # A resident with a spouse who came on August 1, 2025. The separate return of the one says nothing about the other's choice, which
    # goes on a return in time: 26 CFR 301.7701(b)-4(c)(3)(v) and (vi).
    ws = pair(tmp_path, RR, "2025-08-01", before="none")
    filed = joint_choice.Sent("1040", date(2026, 10, 10), None, True, joint=False, spouse_filed=spouse_filed)
    joint = facts_from_workspace(ws, today=today, sent=filed).joint
    ways = [(o.section, o.first_year_choices) for o in joint.options]
    assert ways == [("g", []), *([] if reasons else [("h", ["spouse"])])]


def test_the_separate_column_goes_by_the_last_day_on_record(tmp_path):
    # Two whose joint return of April 10, 2026 had the statement, and a notice of the IRS gave until August 3, 2026.
    ws, *_ = was_sent("jc08", tmp_path, True, today=date(2026, 5, 1), said={"disaster": True, "disaster_until": "2026-08-03"})
    for today, ways in ((date(2026, 5, 1), 2), (date(2026, 8, 3), 2), (date(2026, 8, 4), 1)):
        found = compare_choice(ws, today=today, sent=return_sent(ws))
        assert len(found.ways) == ways, today
        if ways == 2:
            [note] = [n for n in found.ways[-1].notes if n.code == "joint_return_can_be_changed_until"]
            assert note.params == {"date": "2026-08-03", "extended": None}


def test_the_separate_column_stays_two_months_longer_for_who_lived_abroad(tmp_path):
    # 26 CFR 1.6081-5(a)(5): until June 15, 2026 without Form 4868. 1.6013-1(a)(1) goes by the time for filing.
    ws, *_ = was_sent("jc08", tmp_path, True, today=date(2026, 5, 1), said={"extended": False, "abroad": True})
    for today, ways in ((date(2026, 4, 10), 2), (date(2026, 5, 1), 2), (date(2026, 6, 15), 2), (date(2026, 6, 16), 1)):
        found = compare_choice(ws, today=today, sent=return_sent(ws))
        assert len(found.ways) == ways, today
        if ways == 2:
            [note] = [n for n in found.ways[-1].notes if n.code == "joint_return_can_be_changed_until"]
            assert note.params == {"date": "2026-04-15", "extended": "2026-06-15"}


def test_the_last_day_for_a_joint_return_is_there_before_its_figures(tmp_path):
    # Nothing can be worked out yet, so nobody knows whether the new return is a joint one: both days are said.
    today = date(2026, 12, 22)
    _, given, filed, history = apart(tmp_path, "2026-10-10", today=today, extended=True)
    for married, expected in ((True, {"refund_claim": date(2029, 10, 10), "refund_claim_joint": date(2029, 4, 15)}),
                              (False, {"refund_claim": date(2029, 10, 10)})):
        _, days = days_of(filed, given.model_copy(update={"facts": None, "married": married}), history, today)
        assert {d.code: d.date for d in days if d.code.startswith("refund_claim")} == expected


@pytest.mark.parametrize("today, late", [(date(2029, 4, 15), False), (date(2029, 4, 16), False), (date(2029, 4, 17), False), (date(2029, 4, 18), True)])
def test_no_joint_return_is_offered_once_its_time_is_over(today, late, tmp_path):
    # IRC 6013(b)(2)(A): three years from April 15, 2026, without any extension. April 15, 2029 is a Sunday, and the 16th a holiday.
    ws, given, filed, history = apart(tmp_path, "2026-10-10", today=today, extended=True)
    asked = {q.id for q in return_questions(ws, today=today, sent=True).questions}
    assert (compare_choice(ws, today=today, sent=return_sent(ws)) is None) == late
    assert ("married_filing_jointly" in given.open_statuses) != late
    assert ("joint_choice" in asked) != late
    assert (given.facts.filing_status, given.facts.by_choice is None) == (("married_filing_separately", True) if late else (
        "married_filing_jointly", False))
    if late:
        assert (given.joint.state, given.joint.reasons) == ("not_open", ["too_late_after_separate"])
        assert [n.params for n in given.facts.notes if n.code == "joint_return_not_open"] == [{"reasons": ["too_late_after_separate"]}]
        assert checkup(filed, given, history, today=today).form_check.expected_status == "married_filing_separately"
    safe_day_over = [n.params for n in given.facts.notes if n.code == "joint_return_safe_day_over"]
    assert safe_day_over == ([{"day": "2029-04-15"}] if today in (date(2029, 4, 16), date(2029, 4, 17)) else [])
    if not late:
        together = compare_choice(ws, today=today, sent=return_sent(ws)).ways[0]
        assert ("joint_return_safe_day_over" in codes(together.notes)) == bool(safe_day_over)


@pytest.mark.parametrize("couple, before, state", [((RR, RR), None, "not_needed"), ((RR, NN), "g_in_force", "in_force"),
                                                   ((RR, NN), None, "not_open")])
def test_the_time_ends_for_every_couple(couple, before, state, tmp_path):
    ws = worked(tmp_path, *couple, before=before)[1]
    for sent, today, open_ in ((joint_choice.Sent("1040", joint=False), date(2029, 4, 17), True),
                               (joint_choice.Sent("1040", joint=False), date(2029, 4, 18), False),
                               (joint_choice.Sent("1040", joint=True, statement=True), date(2029, 4, 18), True), (None, date(2029, 4, 18), True)):
        found = facts_from_workspace(ws, today=today, sent=sent)
        assert ("married_filing_jointly" in found.statuses) == open_, (sent, today)
        if not open_:
            assert (found.statuses, found.joint.state) == (["married_filing_separately"], state)
            assert found.joint.reasons == ["too_late_after_separate"]
            assert not {"joint_choice", "earlier_joint_choice", "filing_status"} & {p.params.get("question") for p in found.problems}
            assert compare_choice(ws, today=today, sent=sent) is None


@pytest.mark.parametrize("wages, last", [(None, date(2029, 6, 15)), (False, date(2029, 6, 15)), (True, date(2029, 4, 17))])
def test_a_nonresident_without_wages_has_until_june(wages, last, tmp_path):
    """IRC 6072(c) names June 15 for a nonresident without wages under withholding, and is no extension. June 15, 2029 is a Friday."""
    ws = worked(tmp_path, NN, RR)[1]
    sent = joint_choice.Sent("1040-NR", joint=False, wages=wages)
    for today, open_ in ((last, True), (last + timedelta(days=1), False)):
        found = facts_from_workspace(ws, today=today, sent=sent)
        assert ("married_filing_jointly" in found.statuses, "too_late_after_separate" in found.joint.reasons) == (open_, not open_)


@pytest.mark.parametrize("year, own, wages, last", [
    (2025, "resident", None, date(2029, 4, 17)), (2025, "dual_status", None, date(2029, 4, 17)), (2025, "nonresident", None, date(2029, 6, 15)),
    (2025, None, None, date(2029, 6, 15)), (2025, None, True, date(2029, 4, 17)),
    (2026, "resident", None, date(2030, 4, 15)), (2026, "nonresident", False, date(2030, 6, 17))])  # June 15, 2030 is a Saturday
def test_the_latest_day_that_the_law_can_mean(year, own, wages, last):
    assert joint_choice.joint_closed(year, own and Residency(status=own), wages) == last


@pytest.mark.parametrize("line, wages", [({"state": "blank"}, False), ({"state": "amount", "amount": "500.00"}, True), ({"state": "unread"}, None)])
def test_the_return_that_was_sent_says_whether_there_were_wages(line, wages, tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    save_filed_return(ws, {"form": "1040-NR", "filing_status": "married_filing_separately", "lines": {"f1040nr": {
        "1a": line, "9": {"state": "amount", "amount": "500.00"}, "25a": {"state": "blank"}}}}, revision="")
    assert return_sent(ws).wages is wages


def test_two_residents_are_told_that_the_safe_day_is_over(tmp_path):
    ws = worked(tmp_path, RR, RR, status="married_filing_separately", today=date(2029, 4, 16))[1]
    save_filed_return(ws, {"form": "1040", "filing_status": "married_filing_separately", "lines": {"f1040": {
        "1a": {"state": "amount", "amount": "90000.00"}}}}, revision="")
    for today, note in ((date(2029, 4, 15), None), (date(2029, 4, 16), "joint_return_safe_day_over"), (date(2029, 4, 17), "joint_return_safe_day_over"),
                        (date(2029, 4, 18), "joint_return_too_late")):
        [asked] = [q for q in return_questions(ws, today=today, sent=True).questions if q.id == "filing_status"]
        assert (asked.note, "married_filing_jointly" in asked.options) == (note, note != "joint_return_too_late")


def test_the_list_of_statuses_says_that_the_time_is_over(tmp_path):
    ws, *_ = apart(tmp_path, "2026-04-10", today=date(2029, 4, 18))
    profile = ws.load_profile()
    profile["household"]["filing_status"] = _a("married_filing_separately")
    ws.save_answers(profile=profile, interview=ws.load_interview(), expected_revision=None)
    for today, note in ((date(2029, 4, 15), "joint_return_needs_choice"), (date(2029, 4, 17), "joint_return_needs_choice"), (date(2029, 4, 18), "joint_return_too_late")):
        [asked] = [q for q in return_questions(ws, today=today, sent=True).questions if q.id == "filing_status"]
        assert (asked.note, "married_filing_jointly" in asked.options) == (note, note == "joint_return_needs_choice")


def test_the_joint_figure_says_that_an_earlier_choice_can_stand_in_the_way(tmp_path):
    for i, said in enumerate(("none", None)):
        ws = pair(tmp_path / str(i), RR, NN, before=said)
        joint = compare_choice(ws, today=TODAY).ways[0]
        assert ("earlier_choice_not_answered" in codes(joint.notes)) == (said is None)


def test_nothing_beside_the_statement_is_asked_while_it_is_not_known(tmp_path):
    ws, *_ = was_sent("jc08", tmp_path, None, choose=False)
    found = compare_choice(ws, today=TODAY, sent=return_sent(ws))
    assert found.joint.state == "open" and found.ways == []


def test_a_choice_in_force_needs_no_new_statement(tmp_path):
    case = couples.load("jc10")
    assert case["expected"]["choice"]["new_statement_needed"] is False
    found, _, _ = couples.settle(case, tmp_path)
    assert found.facts.by_choice.in_force and found.joint.state == "in_force"


def test_the_ways_of_a_couple_in_a_community_property_state(tmp_path):
    # Pay belongs to the one who worked for it while a spouse is a nonresident without the choice: IRC 879(a)(1). Under the choice
    # that rule ends (879(b)), and half of the pay of both belongs on each separate return: that is not worked.
    ways = beside("jc01", tmp_path / "a", taxpayer__community_property_state=True)[0].ways
    assert [w.tax for w in ways] == [6786, 11695]
    joint, separate, _ = beside("jc10", tmp_path / "b", today=IN_TIME, taxpayer__community_property_state=True)[0].ways
    assert joint.tax == 9072 and separate.tax is None and "community_property_not_covered" in {p.code for p in separate.problems}


@pytest.mark.parametrize("years", ["a day before", "on the day"])
def test_the_day_that_a_first_year_choice_waits_for(years, tmp_path):
    # jc22: the figures are worked before the day, with the day beside them (June 2, 2027).
    day = date(2027, 6, 2) if years == "on the day" else date(2027, 6, 1)
    found, _, _ = couples.settle(couples.load("jc22"), tmp_path, today=day + timedelta(days=years == "on the day"))
    done = compute_return(found.facts)
    waits = [n.params for n in done.notes if n.code == "joint_return_not_before"]
    assert done.outcome.amount == 7913 and waits == ([] if years == "on the day" else [{"day": "2027-06-02"}])


def rich(root, owner="taxpayer", **answers):
    """jc01 with 200,000 of pay and 5,000 of interest."""
    case = couples.load("jc01")
    case["facts"]["documents"][0] |= {"box_1": 200000, "box_3": 176100, "box_4": 10918.20, "box_5": 200000, "box_6": 2900.0}
    name = {"taxpayer": case["facts"]["people"][0]["name"], "joint": "joint account"}[owner]
    case["facts"]["documents"].append({"form": "1099-INT", "for": name, "box_1": 5000, "payer": "Example Bank"})
    return compute_return(couples.settle(case, root, **answers)[0].facts)


@pytest.mark.parametrize("owner, together, tax, note", [
    ("taxpayer", False, 190, "investment_tax_each_alone"),   # 205,000 less 125,000 is more than the 5,000: 3.8% of 5,000
    ("joint", False, 95, "investment_tax_each_alone"),       # half of the interest; the spouse is a nonresident without the choice
    ("taxpayer", True, None, "investment_tax_election_goes_on"),  # 205,000 is under the 250,000 of both
])
def test_the_tax_on_investment_income_of_one_alone(owner, together, tax, note, tmp_path):
    # Instructions for Form 8960 (2025), pp. 2-3; 26 CFR 1.1411-2(a)(2)(iii)
    done = rich(tmp_path, owner, taxpayer__investment_tax_together=together)
    assert amounts(done, "sched_2").get("12") == tax and note in {n.code for n in done.notes}
    assert ("elections.section_6013g" in ticked(done, "f8960")) == together
