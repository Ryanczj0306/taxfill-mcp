"""What is missing or refused in every state of the joint return by choice (IRC 6013(g), (h)): one table. While a couple decides, only
the decision and the answers that it takes are named, never what belongs to the return without the choice.

Three invented couples, each with one Form W-2: "child" was on F-1 and F-2 until June 14 and has a child, so both are residents at the
end of the year (h); "autumn" came on October 1, so each needs a First-Year Choice, which waits for the days of the next year (Pub. 519
(2025) p. 11); "abroad" is a resident with a spouse who came on December 20 (g)."""
from datetime import date, timedelta

import pytest
from hand_cases import _a
from joint_cases import quietly
from test_joint_choice import pair, pay

from taxfill_core.compute.joint_choice import Sent
from taxfill_core.compute.joint_compare import compare_choice
from taxfill_core.compute_return import facts_from_workspace
from taxfill_core.entered_documents import create_document

ME, SPOUSE = "taxpayer.joint_choice", "spouse.joint_choice"
BEFORE = "taxpayer.earlier_joint_choice"
MINE, THEIRS = "taxpayer.first_year_choice", "spouse.first_year_choice"
YES = {ME: "choose", SPOUSE: "choose"}
MAKE = {MINE: "make", THEIRS: "make"}
NONE = {BEFORE: "none"}
STARTS = {"autumn": ("{y}-10-01", "{y}-10-01"), "abroad": ("2023-01-01", "{y}-12-20"), "child": ("{b}-02-01", "{b}-02-01")}


def the_couple(root, name, year):
    """The couple with every answer that the return by the choice takes, on the day before and on the day when it can be sent."""
    ws = pair(root, *(day.format(y=year, b=year - 1) for day in STARTS[name]), year=year)
    profile, interview = ws.load_profile(), ws.load_interview()
    household = profile["household"]
    if name == "child":
        for person, status in ((profile, "F-1"), (household["spouse"], "F-2")):
            [work] = person["immigration"]["visa_timeline"]
            person["immigration"]["visa_timeline"] = [
                {**work, "status": status, "sub_status": "student" if status == "F-1" else "dependent", "end": f"{year}-06-14"},
                {**work, "start": f"{year}-06-15"}]
        household["dependents"] = [{
            "name": "Example Three", "relationship": "child", "dob": f"{year - 3}-03-03", "has_ssn": True, "provenance": {"kind": "user_stated"},
            "is_us_citizen_national_or_resident": True, "only_resident_of_canada_or_mexico": False}]
        interview["no_dependents"] = False
    profile["income_documents"] = [{"kind": kind, "status": "not_applicable", "provenance": {"kind": "user_stated"}}
                                   for kind in ("1095-A", "foreign account statement", "dependent care statement")]
    profile["deductions_and_payments"] = {str(year): {word: _a("none") for word in (
        "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied")}}
    interview["return_answers"] = {"taxpayer.other_items": []}
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", owner="taxpayer", payer="Example Systems", boxes=pay(90000))
    look = lambda ws: ((r := facts_from_workspace(ws, today=date(year + 1, 3, 1))), r.problems)  # noqa: E731
    say(ws, {ME: "do_not_choose"}, None)
    quietly(ws, look)  # what only the return without the choice asks is answered too, but for the parts of the year
    say(ws, {**NONE, **YES, **(MAKE if name == "autumn" else {})})
    found = quietly(ws, look)[0]
    assert found.problems == [] and found.facts.by_choice is not None
    first = found.facts.by_choice.day or date(year + 1, 4, 2)
    return ws, first - timedelta(days=1), first


def say(ws, answers, status="married_filing_jointly", unknown=()):
    """What the couple says about the choice, in place of all it said about it before."""
    profile, interview = ws.load_profile(), ws.load_interview()
    about = {ME, SPOUSE, BEFORE, MINE, THEIRS}
    interview["return_answers"] = {k: v for k, v in interview["return_answers"].items() if k not in about} | answers
    interview["unknown"] = list(unknown)
    profile["household"]["filing_status"] = _a(status) if status else None
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)


def named(result):
    """The problems as the pages name them: the question, or the code of a refusal."""
    return [(p.code, f"{p.params['person']}.{p.params['question']}" if "person" in p.params else None) for p in result.problems]


def open_(*keys):
    return [("question_open", key) for key in keys]


UNKNOWN = [("question_unknown", SPOUSE)]
STATUS = open_("taxpayer.filing_status")
PARTS = open_("taxpayer.nonresident_period_wages", "taxpayer.nonresident_period_withholding")
CHILD = [("dependents_not_covered", None)]
YEAR = [("first_year_choice_year_not_covered", None)]
WAITS = [("first_year_choice_waits", None)]
CONTRADICT = [("facts_contradict", None)]
JOINT, APART = "by the choice", "without it"

# couple, state, what they said: (answers, filing status, "I don't know"), what is named, and which return is worked when nothing is.
# A pair of lists: before the first possible day, and from it on. A dict: by year.
TABLE = [
    # open, and nobody has decided
    ("abroad", "a joint return is wanted", ({}, "married_filing_jointly", ()), open_(ME, SPOUSE, BEFORE), None),
    ("child", "a joint return is wanted", ({}, "married_filing_jointly", ()), open_(ME, SPOUSE, BEFORE), None),
    ("autumn", "a joint return is wanted", ({}, "married_filing_jointly", ()), open_(ME, SPOUSE, BEFORE, MINE, THEIRS), None),
    # Where both ways are open, the filing status is where they begin. A nonresident who has to wait has only a separate return.
    ("abroad", "nothing said", ({}, None, ()), STATUS, None),
    ("child", "nothing said", ({}, None, ()), STATUS, None),
    ("autumn", "nothing said", ({}, None, ()), ([], STATUS), {"early": APART, "in time": None}),
    ("autumn", "only a First-Year Choice", ({MINE: "make"}, None, ()), (open_(ME, SPOUSE), STATUS), None),
    ("child", "one of them chose", ({ME: "choose"}, None, ()), open_(SPOUSE), None),
    ("autumn", "one of them chose", ({ME: "choose"}, None, ()), open_(SPOUSE), None),
    ("abroad", "one of them chose", ({ME: "choose"}, None, ()), open_(SPOUSE), None),
    # one of them does not know
    ("abroad", "one does not know", ({ME: "choose", **NONE}, "married_filing_jointly", (SPOUSE,)), UNKNOWN, None),
    ("child", "one does not know", ({ME: "choose", **NONE}, "married_filing_jointly", (SPOUSE,)), UNKNOWN, None),
    ("child", "one does not know, no status", ({ME: "choose", **NONE}, None, (SPOUSE,)), UNKNOWN, None),
    ("autumn", "one does not know", ({ME: "choose", **NONE, **MAKE}, "married_filing_jointly", (SPOUSE,)), UNKNOWN, None),
    ("autumn", "one does not know, no status", ({ME: "choose", **NONE, **MAKE}, None, (SPOUSE,)), UNKNOWN, None),
    # both chose, and an answer about the choice is missing
    ("abroad", "earlier choice open", (YES, None, ()), open_(BEFORE), None),
    ("child", "earlier choice open", (YES, None, ()), open_(BEFORE), None),
    ("autumn", "earlier choice open", ({**YES, **MAKE}, None, ()), open_(BEFORE), None),
    ("child", "earlier choice unknown", (YES, None, (BEFORE,)), [("question_unknown", BEFORE)], None),
    ("autumn", "a First-Year Choice open", ({**YES, **NONE, MINE: "make"}, None, ()), open_(THEIRS), None),
    ("autumn", "no First-Year Choice", ({**YES, **NONE, MINE: "do_not_make", THEIRS: "do_not_make"}, None, ()), CONTRADICT, None),
    # chosen and settled
    ("abroad", "chosen", ({**YES, **NONE}, None, ()), [], JOINT),
    ("child", "chosen", ({**YES, **NONE}, None, ()), [], JOINT),
    ("autumn", "chosen", ({**YES, **NONE, **MAKE}, None, ()), [], JOINT),
    # turned down: one of them is enough, whatever the other says
    ("abroad", "turned down", ({ME: "choose", SPOUSE: "do_not_choose"}, None, ()), [], APART),
    ("abroad", "turned down, the other does not know", ({ME: "do_not_choose"}, None, (SPOUSE,)), [], APART),
    ("abroad", "separate returns, one does not know", ({ME: "choose"}, "married_filing_separately", (SPOUSE,)), [], APART),
    ("abroad", "turned down, earlier choice unknown", ({ME: "do_not_choose"}, None, (BEFORE,)), [], APART),
    ("abroad", "separate returns, earlier choice unknown", ({}, "married_filing_separately", (BEFORE,)), [], APART),
    ("child", "turned down", ({ME: "do_not_choose"}, "married_filing_jointly", (SPOUSE,)), CHILD, None),
    ("autumn", "turned down", ({SPOUSE: "do_not_choose"}, "married_filing_jointly", ()), [], APART),
    ("autumn", "turned down, a First-Year Choice alone", ({SPOUSE: "do_not_choose", **MAKE}, None, ()),
     {2025: (WAITS, PARTS), 2026: (YEAR, YEAR)}, None),
    # a choice of an earlier year
    ("abroad", "in force", ({BEFORE: "g_in_force"}, "married_filing_jointly", ()), [], JOINT),
    ("abroad", "in force, one does not know", ({BEFORE: "g_in_force"}, "married_filing_jointly", (SPOUSE,)), [], JOINT),
    ("child", "in force", ({BEFORE: "g_in_force"}, "married_filing_jointly", ()), [], JOINT),
    ("child", "used up", ({**YES, BEFORE: "h_used"}, None, ()), CHILD, None),
    # sent with the statement of both, and without it. A First-Year Choice is made with the return and never after it.
    ("child", "sent with the statement", (NONE, "married_filing_jointly", (), True), [], JOINT),
    ("child", "sent with it, earlier choice open", ({}, "married_filing_jointly", (), True), open_(BEFORE), None),
    ("child", "sent, statement unknown", ({**YES, **NONE}, "married_filing_jointly", (), None), [("joint_statement_unknown", None)], None),
    ("abroad", "sent, statement unknown", ({}, "married_filing_jointly", (), None), [("joint_statement_unknown", None)], None),
    ("child", "sent without the statement", (NONE, "married_filing_jointly", (), False), open_(ME, SPOUSE), None),
    ("child", "sent without it, one does not know", ({ME: "choose", **NONE}, "married_filing_jointly", (SPOUSE,), False), UNKNOWN, None),
    ("abroad", "sent without the statement", (NONE, "married_filing_jointly", (), False), open_(ME, SPOUSE), None),
    ("autumn", "sent with the statement", ({**NONE, **MAKE}, "married_filing_jointly", (), True), [], {"early": APART, "in time": JOINT}),
    ("autumn", "sent without the statement", (NONE, "married_filing_jointly", (), False), [], APART),
]


@pytest.mark.parametrize("year", [2025, 2026])
@pytest.mark.parametrize("name, state, said, names, worked", TABLE, ids=[f"{name}: {state}" for name, state, *_ in TABLE])
def test_only_what_is_missing_or_refused_is_named(name, state, said, names, worked, year, tmp_path):
    ws, early, first = the_couple(tmp_path, name, year)
    answers, status, unknown, *statement = said
    say(ws, answers, status, unknown)
    names = names[year] if isinstance(names, dict) else names
    for i, (when, today) in enumerate((("early", early), ("in time", first))):
        sent = Sent("1040", today, statement[0], joint=True) if statement else None
        found = facts_from_workspace(ws, today=today, sent=sent)
        assert named(found) == (names[i] if isinstance(names, tuple) else names), when
        way = worked[when] if isinstance(worked, dict) else worked
        assert (found.facts is None) == (way is None), when
        if way is not None:
            assert (found.facts.by_choice is not None) == (way == JOINT), when


@pytest.mark.parametrize("name", ["child", "autumn", "abroad"])
def test_an_earlier_choice_on_record_is_asked_about_first(name, tmp_path):
    """Until it is known whether it still holds, nobody knows which return this is."""
    ws, _, today = the_couple(tmp_path, name, 2025)
    say(ws, {})
    profile = ws.load_profile()
    profile["prior_filings"] = {"return_forms": {"2024": _a("1040_with_6013_election")}}
    ws.save_answers(profile=profile, interview=ws.load_interview(), expected_revision=None)
    assert named(facts_from_workspace(ws, today=today)) == open_(BEFORE)


def test_what_is_refused_either_way_is_named_while_they_decide(tmp_path):
    """The decision changes nothing about it, and neither does it about a question that both ways ask."""
    ws, _, today = the_couple(tmp_path, "abroad", 2025)
    say(ws, {ME: "choose", **NONE}, unknown=(SPOUSE,))
    interview = ws.load_interview()
    interview["return_answers"]["taxpayer.other_items"] = ["alimony"]
    del interview["return_answers"]["taxpayer.blind"]
    ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    found = facts_from_workspace(ws, today=today)
    assert set(named(found)) == {*UNKNOWN, ("item_not_covered", None), *open_("taxpayer.blind")}


def test_the_day_that_the_choice_of_one_alone_waits_for(tmp_path):
    ws, early, first = the_couple(tmp_path, "autumn", 2025)
    say(ws, {SPOUSE: "do_not_choose", **MAKE}, None)
    waits = facts_from_workspace(ws, today=early).problems
    assert [(p.code, p.kind, p.params) for p in waits] == [("first_year_choice_waits", "missing", {"day": first.isoformat(), "by": None})]
    waits = facts_from_workspace(ws, today=date(2026, 4, 15)).problems  # Form 4868 can still be sent
    assert [p.params for p in waits] == [{"day": first.isoformat(), "by": "2026-04-15"}]


@pytest.mark.parametrize("day, sent, way", [
    (day, sent, way) for sent, way in (("the day before", APART), ("the first day", JOINT))
    for day in (date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1))])
def test_what_was_sent_too_early_stays_so_after_the_year(day, sent, way, tmp_path):
    """On December 31 the year whose days count is over, and the day that its test was met does not go away."""
    ws, early, first = the_couple(tmp_path, "autumn", 2025)
    say(ws, {**NONE, **MAKE})
    on = first if way == JOINT else early
    found = facts_from_workspace(ws, today=day, sent=Sent("1040", on, True, joint=True))
    assert (found.facts.by_choice is not None) == (way == JOINT)
    assert found.joint.reasons == ([] if way == JOINT else ["sent_before_the_day"])


def test_no_choice_waits_for_days_that_can_no_longer_come(tmp_path):
    """Gone on January 15, 2026: the days that are left of 2026 have to be enough, or the choice is not open."""
    ws, _, first = the_couple(tmp_path, "autumn", 2025)
    say(ws, {SPOUSE: "do_not_choose", **MAKE}, None)
    interview = ws.load_interview()
    for person in ("taxpayer", "spouse"):
        interview["presence"][person] |= {"trips": [{"left": "2026-01-15", "returned": None}], "no_trips": False}
    ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    seen = {}
    for today in (date(2026, 3, 1), date(2026, 10, 16), date(2027, 1, 1)):
        found = facts_from_workspace(ws, today=today)
        seen[today] = (found.joint.state, found.joint.reasons, "first_year_choice_waits" in {p.code for p in found.problems})
    assert seen == {date(2026, 3, 1): ("open", [], True), date(2026, 10, 16): ("not_open", ["nobody_a_resident"], False),
                    date(2027, 1, 1): ("not_open", ["nobody_a_resident"], False)}


@pytest.mark.parametrize("today, late", [(date(2026, 10, 15), False), (date(2026, 10, 16), True)])
def test_a_first_year_choice_that_comes_too_late_says_so(today, late, tmp_path):
    """The choice goes on a return in time, with Form 4868 until October 15, 2026: Pub. 519 (2025) p. 11."""
    ws, _, _ = the_couple(tmp_path, "autumn", 2025)
    say(ws, {**NONE, **MAKE})
    found = compare_choice(ws, today=today)
    assert found.option.first_year_choices
    assert ("first_year_choice_after_the_time" in {n.code for n in found.ways[0].notes}) == late


def test_what_both_ways_refuse_is_named_without_a_filing_status(tmp_path):
    ws, _, today = the_couple(tmp_path, "abroad", 2025)
    say(ws, {ME: "choose", **NONE}, None, (SPOUSE,))
    interview = ws.load_interview()
    interview["return_answers"]["taxpayer.other_items"] = ["alimony"]
    ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    assert named(facts_from_workspace(ws, today=today)) == [*UNKNOWN, ("item_not_covered", None)]


@pytest.mark.parametrize("status", ["married_filing_jointly", None])
def test_that_no_way_leads_to_a_return_is_said(status, tmp_path):
    """The child is not worked without the choice, and pay that was taxed abroad not with it: each way for a reason of its own."""
    ws, _, today = the_couple(tmp_path, "child", 2025)
    say(ws, {ME: "choose", **NONE}, status, (SPOUSE,))
    assert named(facts_from_workspace(ws, today=today)) == UNKNOWN
    interview = ws.load_interview()
    interview["return_answers"] |= {"taxpayer.foreign_pay": 5000, "taxpayer.foreign_pay_taxed": True}
    ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    assert named(facts_from_workspace(ws, today=today)) == [*UNKNOWN, ("neither_way_covered", None)]
