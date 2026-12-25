"""The calculator against r01 to r25 of ``data/hand_cases_2026/``: whole returns about the refunded part of the credits
(T.D. 10064), worked by hand by someone who had not seen it. Every line of every form is compared, both ways, with the status
the case tells, and the refund with every other answer to the question on Schedule 3-A line 8."""
import copy
from datetime import date

import pytest
import test_compute_common as common
import yaml

import hand_cases
from taxfill_core.compute_return import OutOfScope, compute_return, facts_from_workspace

CASES = {p.name.split("_")[0]: yaml.safe_load(p.read_text(encoding="utf-8"))
         for p in sorted((hand_cases.DATA / "hand_cases_2026").glob("r[0-9]*.yaml"))}
# No return at all: the rule in single figures (test_public_benefit_hand_cases.py).
RULE_ALONE = {"r16", "r21", "r22"}
# With something that is not worked for 2025 either, so each has to refuse: what the person enters or ticks, and the reason.
SELF_EMPLOYED = {"other_items": ["self_employment"]}, ("item_not_covered", {"item": "self_employment"})
MARKETPLACE = {"marketplace_insurance": True}, (
    "answer_not_covered", {"question": "marketplace_insurance", "person": "taxpayer"})
REFUSED = {
    # A spouse abroad, treated as a resident by the election of section 6013(g)
    "r05": ({"status": common.JOINT, "spouse.resident_all_year": False}, ("spouse_not_resident_all_year", {})),
    "r09": SELF_EMPLOYED, "r12a": SELF_EMPLOYED, "r13a": SELF_EMPLOYED, "r14a": MARKETPLACE, "r14b": MARKETPLACE,
    "r11": (common.form("1099-NEC", b1="30000"), ("document_kind_not_covered", {"document_kind": "1099-NEC", "document_id": "d1"})),
    "r19": (common.form("1099-R", b1="8000"), ("document_kind_not_covered", {"document_kind": "1099-R", "document_id": "d1"})),
    "r20": ({"other_items": ["adoption"]}, ("item_not_covered", {"item": "adoption"})),
}
# r15 is a Form 1040-NR.
WORKED = [id_ for id_ in CASES if id_ not in RULE_ALONE | {*REFUSED, "r15"}]
QUESTION = "taxpayer.citizen_or_qualified_alien"
# The visa history where the words of the case leave the days open.
STUDENT = ["F-1 from 2020-08-17 on"]
HISTORY = {"r07": STUDENT, "r13c": STUDENT, "r13d": STUDENT, "r08": ["Asylum pending from 2023-02-01 on"],
           "r25": ["T-1 from 2023-11-01 on"]}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def settled(id_, tmp_path, history=None):
    """The facts as the app makes them of the case. r24 records no status; here it has one, and the test asks about both."""
    case = copy.deepcopy(CASES[id_])
    me = case["facts"]["people"][0]
    if id_ == "r24":
        me["citizen_and_resident_of"] = "Honduras"
    if history or id_ in HISTORY:
        me["visa_timeline"] = history or HISTORY[id_]
    return hand_cases.settle(case, tmp_path)


def outcome(facts, answer=None, unknown=False):
    said = {k: v for k, v in facts.answers.items() if k != QUESTION} | ({} if answer is None else {QUESTION: answer})
    done = compute_return(facts.model_copy(update={"answers": said, "unknown": [QUESTION] if unknown else []}))
    return {"refund" if done.outcome.kind == "refund" else "owes": done.outcome.amount}


def test_every_case_is_here():
    assert len(CASES) == 33 and len(WORKED) == 20


@pytest.mark.parametrize("id_", [id_ for id_ in WORKED if id_ != "r24"])
def test_every_line(id_, tmp_path):
    result, *_ = settled(id_, tmp_path)
    assert result.problems == []
    expected = CASES[id_]["expected"]
    done = compute_return(result.facts)
    # In two cases words stand where a schedule would: there is none.
    hand_cases.compare(done, {k: v for k, v in expected.items() if not isinstance(v, str)} | {
        "form": expected["form"].removesuffix(" (2025)")})
    held_back = [n.params["amount"] for n in done.notes if n.code == "federal_public_benefit_not_paid"]
    assert sum(held_back) == expected["refund_without_rule"] - expected["refund"]


@pytest.mark.parametrize("id_", WORKED)
def test_the_refund_for_every_status(id_, tmp_path):
    facts, by_status = settled(id_, tmp_path)[0].facts, CASES[id_]["expected"]["by_status"]
    sure, most, ask = (by_status["not_recorded"][k] for k in ("count_on", "at_most", "ask"))
    assert outcome(facts, True) == by_status["citizen_national_or_qualified_alien"] == most
    assert outcome(facts, False) == by_status["all_recorded_as_not_qualified"] == sure
    if not ask:  # the answer decides nothing, so nobody is asked
        assert outcome(facts) == sure == most
        return
    with pytest.raises(OutOfScope) as exc:
        outcome(facts)
    assert [(p.code, p.params["question"]) for p in exc.value.problems] == [("question_open", QUESTION.partition(".")[2])]
    with pytest.raises(OutOfScope) as exc:  # "I don't know"
        outcome(facts, unknown=True)
    assert [p.code for p in exc.value.problems] == ["question_unknown", "federal_public_benefit_undecided"]
    assert exc.value.problems[1].params == {"amount": most["refund"] - sure["refund"]}


def test_a_status_nobody_recorded(tmp_path):
    """r24: neither the tax residency nor the Social Security number answers the question, so it is asked."""
    result, _, ws = settled("r24", tmp_path, ["Other from 2022-01-10 on"])
    assert result.facts is None and [(p.code, p.params) for p in result.problems] == [
        ("question_open", {"question": "citizen_or_qualified_alien", "person": "taxpayer"})]
    for answer, refund in ((True, 5946), (False, 400)):
        saved = ws.load_interview()
        saved["return_answers"][QUESTION] = answer
        ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)
        assert outcome(facts_from_workspace(ws, today=date(2027, 2, 1)).facts, answer) == {"refund": refund}


@pytest.mark.parametrize("id_", REFUSED)
def test_what_is_not_worked_says_so(id_):
    more, problem = REFUSED[id_]
    papers, said = ([more], {}) if isinstance(more, tuple) else ([], more)
    given = common.facts(common.w2("20000", "900"), *papers, **said, ssn_valid_for_work=True).model_copy(update={"year": 2026})
    assert problem in common.refused(given)
