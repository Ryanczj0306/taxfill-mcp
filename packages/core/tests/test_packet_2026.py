"""A return of 2026 on the forms of 2026, some of them drafts: an estimate, with nothing to sign, to mail or to pay. The hand
cases of 2026, the returns of test_packet.py a year later, and returns with what only 2026 has. All data is invented."""
import copy
import re
import tempfile
from collections import defaultdict
from datetime import date
from decimal import Decimal as D
from functools import lru_cache, partial
from pathlib import Path

import pytest
import test_compute_abroad_2026 as abroad
import test_compute_common as common
import test_compute_residents_2026 as residents
import test_hand_cases_2026 as whole
import test_hand_cases_2026_refunds as refunds
import test_packet as before
from test_packet import (
    OF_A_CHOICE,
    ONLY_AMENDED,
    amounts,
    as_answered,
    as_computed,
    by_hand,
    details,
    keys,
    later,
    look_at,
    one_thing_less,
    page,
    settled_in,
    ticks,
    waits,
    words,
)
from test_packet_path import looked_at, on_the_page
from test_packet_pdf import PERSONAL, typeset

import hand_cases
from taxfill_core.compute_return import OutOfScope, Residency, compute_return, facts_from_workspace
from taxfill_core.entered_documents import list_documents, update_document
from taxfill_core.filing_steps import filing_steps
from taxfill_core.filler import PLANNING_STAMP, REHEARSAL_STAMP
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet import (
    ON_PAPER,
    BY_HAND_CODES,
    CELL_RULES,
    PACKET_NOTES,
    SCOPE_FACTS,
    STATEMENT_CODES,
    build_packet,
)
from taxfill_core.packet_models import CellAt, PacketError, PaperAnswers
from taxfill_core.packet_pdf import bind, stamp_of
from taxfill_core.paper_questions import PAPER_QUESTIONS, load_paper, save_paper_answer
from taxfill_core.read_return import read_return_bytes
from taxfill_core.return_answers import questions_revision
from taxfill_core.return_review import forms_revision, load_review, note_export, review
from taxfill_core.schemas.profile import Profile
from taxfill_core.stamp import stamp_check
from taxfill_core.workspace import Workspace

YEAR = 2026


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


# ── returns ──────────────────────────────────────────────────────────────────
def a_year_later(given):
    """Whoever came, worked and sold a year later. 2025 had a day less than 2024."""
    who = given.residency
    if who.result:
        result, start = later(who.result), who.starting_date
        days = result.get("inputs", {}).get("days_by_year") or {}
        days |= {year: min(count, 365) for year, count in days.items()}
        who = who.model_copy(update={"result": result, "starting_date": start and start.replace(year=start.year + 1)})
    papers = [d if d.kind != "1099-B" else d.model_copy(update={"boxes": {
        box: later(text.replace("/25", "/2025")) if box in ("1b", "1c") else text for box, text in d.boxes.items()}})
        for d in given.documents]
    answers = {key: later(it) if key.endswith(".replacement_shares") else it for key, it in given.answers.items()}
    return given.model_copy(update={"year": YEAR, "residency": who, "documents": papers, "answers": answers})


def moved(make, **said):
    def return_():
        given = make()
        given, told = given if isinstance(given, tuple) else (given, None)
        given = a_year_later(given)
        return given.model_copy(update={"answers": given.answers | {f"taxpayer.{name}": it for name, it in said.items()}}), (
            told and Profile.model_validate(later(told.model_dump(mode="json"))))
    return return_


def tips_overtime_and_a_car():
    return residents.facts(
        common.w2("102001", "15000", **residents.WAITS, b12a="TP 18000.40", b12b="TT 13000.40"), payers=("Example Diner",),
        other_items=["car_loan_interest"], qualified_tips=D("18000.40"), car_loan_interest=D(3000), **residents.NUMBER)


def tips_at_two_jobs():
    """1,500.60 of tips by the forms W-2, and 1,200 of them count. Which ones, nobody said."""
    return residents.facts(
        common.w2("30000", "2000", b7="1000", b12a="TP 1000", b14b="102"),
        common.w2("9000", "500", b7="500.60", b12a="TP 500.60", b14b="102"), qualified_tips=D(1200), **residents.NUMBER)


def names_of_employers():
    """Overtime at three jobs: one name is there, one is not, and one is longer than its cell."""
    return residents.facts(*(common.w2(f"{n}0000", "2000", b12a="TT 1000") for n in (1, 2, 3)), **residents.NUMBER, payers=(
        "Example Mill", "", "Example Company for the Making of Paper Bags and Boxes of Every Size and Colour, LLC"))


def gifts_of_a_couple():
    return residents.facts(common.w2("60000", "5000"), common.w2("40000", "3000", "spouse"), status=common.JOINT,
                           **residents.paid(charity=2500), **residents.ALL_MONEY)


def medical_expenses():
    """20,000 less 7.5% of 90,000 is 13,250; with 8,000 of property tax that is more than the standard deduction."""
    return residents.facts(common.w2("90000", "12000"), **residents.paid(medical=20000, real_estate_tax=8000))


def treaty_of_a_resident():
    who = Residency(status="resident", country="China", statuses_in_year=["F-1"])
    return residents.facts(common.w2("31000", "1900"), treaty_exemption="claim").model_copy(update={"residency": who})


def student_from_india():
    return abroad.facts("India", abroad.w2(b1="30000", b2="2000", b17="900"), treaty_standard_deduction="claim", blind=False,
                        claimed_as_dependent=False)


def commuter():
    return abroad.commuter("Canada", citizen_or_qualified_alien=False)


def nonresident_overtime():
    """Code TT says it on this Form W-2: Schedule 1-A beside Form 1040-NR."""
    return abroad.facts("Brazil", abroad.w2(b1="60000", b2="7000", b12a="TT 4000"), other_items=["overtime_pay"],
                        qualified_overtime=D(4000), ssn_valid_for_work=True)


def family_in_mexico():
    """Five on a Form 1040-NR, with the words of ``five_children``."""
    given = commuter()
    children = [given.dependents[0].model_copy(update={"relationship": word}) for word in (
        "Foster Child", None, "Ward", "great-grandniece of my late husband's aunt", None)]
    said = common.of("each", 5, **common.HOME) | {f"dependent_{i}.relation": relation for i, relation in {
        2: "niece_or_nephew", 3: "distant_relative", 4: "distant_relative", 5: "child"}.items()} | {
        "dependent_1.placed_by_agency": True, **common.of("dependent_3", **before.DISTANT), **common.of("dependent_4", **before.DISTANT)}
    return given.model_copy(update={"dependents": children, "answers": given.answers | said, "residency": Residency(
        status="nonresident", country="Mexico", statuses_in_year=["TN"])})


def two_schedules_a():
    """1,500 of state tax for the days as a resident and 500 for those before: together line 12e."""
    return abroad.dual_facts(abroad.PAID, nonresident_period_state_tax=D(500))


# What the calculator asks for 2026 and not for 2025.
MORE_ASKED = dict.fromkeys(("three_children", "not_every_one_a_dependent"), {"citizen_or_qualified_alien": True})
# The threshold of Form 8995 for 2026 is not in the knowledge, so that return stops (test_compute_other_facts.py has the reason).
LATER = {name: moved(make, **MORE_ASKED.get(name, {})) for name, make in before.RETURNS.items() if name != "real_estate_fund"}
RETURNS = LATER | {make.__name__: make for make in (
    tips_overtime_and_a_car, tips_at_two_jobs, names_of_employers, gifts_of_a_couple, medical_expenses,
    treaty_of_a_resident, student_from_india, commuter, family_in_mexico, two_schedules_a, nonresident_overtime)}
# r15, a commuter from Canada, is not told in days, so the test of the calculator has its facts: ``commuter``.
COMPUTED = [*whole.CASES, *(id_ for id_ in refunds.WORKED if refunds.CASES[id_]["facts"]["tax_year"] == YEAR)]
WAGES = {"form": "W-2", "box_1": 60000, "box_2": 7000, "box_5": 15000, "box_6": 217.5}


@lru_cache
def material(name):
    """(facts, the calculator's return, profile)."""
    if name in RETURNS:
        given = RETURNS[name]()
        given, told = given if isinstance(given, tuple) else (given, None)
        return given, compute_return(given), told
    with tempfile.TemporaryDirectory() as folder:
        if name in whole.CASES:
            case = copy.deepcopy(whole.CASES[name])
            case["facts"]["documents"] = case["facts"]["documents"] or [WAGES]  # e19a and e19b are only about the residency
            found, _, ws = hand_cases.settle(case, Path(folder))
            given = found.facts
        else:
            found, _, ws = refunds.settled(name, Path(folder), ["F-1 from 2023-08-15 on"] if name == "r24" else None)
            if name == "r24":  # nothing that is recorded answers these
                said = ws.load_interview()
                said["return_answers"] |= {refunds.QUESTION: False, "taxpayer.home_country": "other"}
                ws.save_answers(profile=ws.load_profile(), interview=said, expected_revision=None)
                found = facts_from_workspace(ws, today=date(2027, 2, 1))
            given = found.facts
        return given, compute_return(given), Profile.model_validate(ws.load_profile())


def packet(name, said=None, *, by_hand=(), goal="estimate"):
    given, done, told = material(name)
    return build_packet(goal, given, done, paper=PaperAnswers(answers=said or {}, by_hand=list(by_hand)), profile=told)


answered = partial(before.answered, make=packet)
EVERY = [*COMPUTED, *RETURNS]


# ── every return ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", EVERY)
def test_every_packet(name):
    facts, done, _ = material(name)
    given = packet(name)
    assert (given.goal, given.year, given.facts, given.computed) == ("estimate", YEAR, facts, done)
    as_computed(given)
    as_answered(name, packet)
    for each in (given, answered(name)[0]):
        nothing_to_sign_or_to_send(each)


def nothing_to_sign_or_to_send(given):
    """No signature, no detail that only a signed return in the mail has, and no job that must be done."""
    assert given.signers == [] and not {"signature", "surviving_spouse"} & by_hand(given).keys()
    assert not any(entry.needed for entry in given.by_hand) and not any(each.signed for each in given.statements)
    waiting = {blank.field for sheet in given.sheets for blank in sheet.blanks.values() if blank.field}
    assert not {name for name in waiting if re.search(r"^bank|occupation|ip_pin|^phone|^email", name)}


def test_every_code_is_used_and_every_form_seen():
    seen = defaultdict(set)
    packets = [given for name in EVERY for first in [packet(name)] for given in (
        first, answered(name)[0], packet(name, by_hand=[q.key for q in first.questions]))]
    packets += [packet("accounts_abroad", {"taxpayer.foreign_account_countries": [{"country": "Brazil"}] * 40}),
                packet("green_card", {"taxpayer.green_card_steps": False})]
    for given in packets:
        seen["forms"] |= {sheet.pack for sheet in given.sheets}
        seen["questions"] |= {q.id for q in given.questions}
        seen["pen"] |= {entry.code for entry in given.by_hand}
        seen["pages"] |= {each.code for each in given.statements}
        seen["notes"] |= {note.code for note in given.notes}
        seen["scope"] |= {cell.source.code for sheet in given.sheets for cell in sheet.cells.values()}
    assert seen["forms"] == CELL_RULES[YEAR].keys() - {"f8995"}  # stops for want of its threshold, see LATER
    assert seen["questions"] == PAPER_QUESTIONS.keys() - ONLY_AMENDED - OF_A_CHOICE
    # Nothing is signed, and the choice of 2026 waits for the days of 2027 (test_compute_abroad_2026.py).
    assert seen["pen"] == BY_HAND_CODES - ONLY_AMENDED - OF_A_CHOICE - {"signature", "surviving_spouse"}
    assert seen["pages"] == STATEMENT_CODES - ONLY_AMENDED - OF_A_CHOICE - {"first_year_choice"}
    assert PACKET_NOTES - {"schedules_not_changed"} <= seen["notes"] and not ON_PAPER & seen["notes"]
    # The words for line 1a of Form 8843 are too long for its cell: test_form_8843_beside_schedule_oi.
    assert seen["scope"] - {None} == SCOPE_FACTS.keys() - ONLY_AMENDED - {"on_schedule_oi"}
    assert settled_in(packets) == ON_PAPER - {"first_year_choice_statement_needed"}


@pytest.mark.parametrize("name, taken", [
    ("e32", "first_us_entry"), ("names_of_employers", (0, None)), ("tips_overtime_and_a_car", (0, None)),
    ("family_in_mexico", "citizen_or_work_authorized"), ("two_schedules_a", "stays")])
def test_what_the_calculator_does_without_may_be_missing(name, taken):
    facts, _, told = material(name)
    done = set()
    for gone, less in one_thing_less(facts):
        given = facts.model_copy(update=less)
        try:
            computed = compute_return(given)
        except OutOfScope:
            continue
        look_at(build_packet("estimate", given, computed, paper=PaperAnswers(), profile=told))
        done.add(gone.removeprefix("taxpayer.") if isinstance(gone, str) else gone)
    assert taken in done


@pytest.mark.parametrize("goal", ["file", "amend", "compare"])
def test_nobody_can_file_it_yet(goal):
    with pytest.raises(PacketError) as refused:
        packet("e01", goal=goal)
    assert (refused.value.code, refused.value.params) == ("year_not_covered", {"year": YEAR})


# ── what the forms of 2026 have and those of 2025 do not ─────────────────────
WORK = "citizen_or_work_authorized"


def test_the_question_about_work():
    """i1040 p. 19: "Yes" if "at the time you file the form" the filer is a citizen, a national or an "alien lawfully
    authorized to work in the U.S.". Each filer answers it, and nobody's silence is a "No"."""
    # Told in the questionnaire: a box, and nothing more to ask.
    for name, form, *boxes in (("e01", "f1040", "you.yes"), ("e03", "f1040", "you.yes", "spouse.yes"),
                               ("e30", "f1040", "you.no"), ("e16", "f1040nr", "yes")):
        given = packet(name)
        assert ticks(given, form, WORK) == {f"{WORK}.{box}" for box in boxes}, name
        assert WORK not in {q.id for q in given.questions}
    # Not told: a question to each of them.
    couple = {f"{WORK}.{box}.{said}": f"{person}.{WORK}" for box, person in (("you", "taxpayer"), ("spouse", "spouse"))
              for said in ("yes", "no")}
    assert waits(packet("gifts_of_a_couple"), "f1040").items() >= couple.items()
    said = packet("gifts_of_a_couple", {f"taxpayer.{WORK}": True, f"spouse.{WORK}": False})
    assert ticks(said, "f1040", WORK) == {f"{WORK}.you.yes", f"{WORK}.spouse.no"}
    # A spouse who files alone answers on their own return.
    assert [q.key for q in packet("alone").questions if q.id == WORK] == [f"taxpayer.{WORK}"]


def test_both_forms_of_a_year_with_two_residencies_say_the_same_about_work():
    """The calculator leaves the statement's question open."""
    assert not any(box.startswith(WORK) for box in material("two_schedules_a")[1].boxes["f1040nr"])
    for name, said, box in (("two_schedules_a", {}, "yes"), ("two_residencies", {f"taxpayer.{WORK}": False}, "no")):
        given = packet(name, said)
        for form, line in (("f1040", f"{WORK}.you.{box}"), ("f1040nr", f"{WORK}.{box}")):
            assert ticks(given, form, WORK) == {line}
            assert [ref.question for ref in given.sheet(form).cells[line].source.inputs] == [f"taxpayer.{WORK}"]
    question, = (q for q in packet("two_residencies").questions if q.id == WORK)
    assert {at.sheet for at in question.at} == {"f1040", "f1040nr"}


def test_a_row_for_each_employer_and_the_car():
    """Schedule 1-A, lines 4 and 16: "Name of employer" and "Employer's identification number (EIN) from Form W-2, box (b)",
    which nobody types here. Line 28a: the VIN, and "Yes" twice, which is what the calculator asks about."""
    given = packet("tips_overtime_and_a_car")
    assert words(given, "sched_1a") == {"4a.i": "Example Diner", "16a.i": "Example Diner", "28a.original_use.yes": True,
                                        "28a.us_final_assembly.yes": True}
    assert waits(given, "sched_1a") == {"4a.ii": "employer_number", "16a.ii": "employer_number", "28a.i": "vehicle_number"}
    given = packet("names_of_employers")
    assert words(given, "sched_1a") == {"16a.i": "Example Mill"}
    assert waits(given, "sched_1a") == {"16b.i": "not_on_document", "16c.i": "not_printed", **{
        f"16{row}.ii": "employer_number" for row in "abc"}}
    # Two jobs with tips, and only their sum is known: both rows are for the pen.
    given = packet("tips_at_two_jobs")
    assert waits(given, "sched_1a") == {
        f"4{row}.{column}": "tips_by_employer" for row in "ab" for column in ("i", "ii", "iii", "iv", "v")}
    assert words(given, "sched_1a") == {} and amounts(given, "sched_1a")["5"] == 1200


def test_dependents_on_form_1040nr():
    """i1040nr p. 18. Its rows are (1) to (6): no box for a home in the U.S., a student or a disability, and none below."""
    given, rows = packet("family_in_mexico"), {f"dependent_{i}." for i in range(1, 5)}
    assert {line: text for line, text in words(given, "f1040nr").items() if "relationship" in line} == {
        "dependent_1.relationship": "Foster child", "dependent_2.relationship": "Niece or nephew",
        "dependent_3.relationship": "Ward"}
    assert waits(given, "f1040nr")["dependent_4.relationship"] == "dependent_4.relationship_word"  # too long as it was typed
    assert ticks(given, "f1040nr", "dependent") == {
        "dependents.more_than_four", *(f"{row}lived_with_you" for row in rows), "dependent_1.child_tax_credit",
        "dependent_2.child_tax_credit", "dependent_3.credit_for_other_dependents", "dependent_4.credit_for_other_dependents"}
    assert {line for line in details(given, "f1040nr") if line.startswith("dependent")} == {
        f"{row}{detail}" for row in rows for detail in ("first_name", "last_name", "ssn")}
    assert by_hand(given)["dependents_statement"].params == {"count": 1}  # the fifth
    assert not {q.id for q in given.questions} & {"full_time_student", "permanently_disabled", "separated_from_spouse"}
    # In a year with two residencies the return has them, and that is Form 1040.
    assert not [line for line in given_or_empty(packet("two_residencies"), "f1040nr") if line.startswith("dependent")]


def given_or_empty(given, key):
    sheet = given.sheet(key)
    return [*sheet.cells, *sheet.blanks]


def test_the_standard_deduction_of_a_student_from_india_is_on_line_12a():
    given = packet("student_from_india")
    entry = by_hand(given)["india_standard_deduction"]
    assert entry.at == [CellAt(sheet="f1040nr", line="12a")] and amounts(given, "f1040nr")["12a"] == 16100


def test_form_8843_beside_schedule_oi():
    """Its p. 3: whoever files Form 1040-NR writes "Information provided on Form 1040-NR" on line 1a, and leaves the lines up
    to 4a empty. The words take 167 points in this form's letters, and the cell has 158."""
    given = answered("many_visits")[0]
    assert waits(given, "f8843") == {"1a": "information_on_1040nr"}
    assert words(given, "f8843").items() >= {"4b": "111", "11.2024": "F", "11.2025": "F", "12.no": True}.items()
    assert not [line for line in given_or_empty(given, "f8843") if line.startswith(("1b", "2", "3", "4a", "5", "6", "7", "8"))]
    assert words(answered("scholar")[0], "f8843").items() >= {"7.2025": "J", "8.no": True}.items()
    # Beside a Form 1040 there is nothing to refer to.
    given = answered("two_residencies")[0]
    assert words(given, "f8843").items() >= {
        "1a": "F-1, 08/20/2025", "1b": "H-1B, changed from F-1 on 06/01/2026", "4a.2024": "365", "4b": "151"}.items()
    assert waits(given, "f8843") == {"3b": "passport_number"}


@pytest.mark.parametrize("name", [id_ for id_, case in whole.CASES.items()
                                  if "f8843" in case["expected"].get("cells_by_pack_key", {})])
def test_form_8843_is_the_hand_case(name):
    """From line 4b on. The hand cases fill the lines up to 4a: p. 3 of the form allows that beside a Form 1040-NR as well."""
    key = whole.CASES[name]["expected"]["cells_by_pack_key"]["f8843"]
    assert words(packet(name, {"taxpayer.green_card_steps": False}), "f8843") == {
        line: said if said is True else str(said) for line, said in key.items()
        if not line.startswith(("1a", "1b", "2", "3", "4a"))}


def test_each_row_of_item_l_has_the_months_of_its_article():
    """A student from Korea with wages and a scholarship, both under article 21(1): column (c), i1040nr p. 50."""
    assert waits(packet("e32"), "sched_oi").items() >= {
        f"treaty_{i}.months_claimed": "taxpayer.treaty_months_claimed" for i in (1, 2)}.items()
    given = packet("e32", {"taxpayer.treaty_months_claimed": [{"article": "21(1)", "months": 17}]})
    assert [words(given, "sched_oi")[f"treaty_{i}.months_claimed"] for i in (1, 2)] == ["17", "17"]


def test_the_page_for_the_deductions_of_two_periods_names_the_lines_of_2026():
    given = packet("two_schedules_a")
    assert amounts(given, "f1040")["12e"] == 2000
    assert page(given, "deductions_by_period").text[-3:] == [
        "Form 1040, line 12e, has the itemized deductions of both parts of the year: $2,000.",
        "Schedule A (Form 1040), line 18, for the time as a resident alien: $1,500",
        "Schedule A (Form 1040-NR), line 9, for the time as a nonresident alien: $500"]


def test_schedule_a_without_medical_expenses():
    """Lines 1 to 4 stay empty, as e06 has them by hand. With such costs the income stands on line 2."""
    assert not {"1", "2", "3", "4"} & amounts(packet("e06"), "sched_a").keys()
    given = packet("medical_expenses")
    assert amounts(given, "sched_a")["2"] == amounts(given, "f1040")["11b"]


# ── on paper ─────────────────────────────────────────────────────────────────
# Returns with a form, a page or a row that no hand case has.
MORE = ["care_and_more", "three_students", "sales_of_two_kinds", "twelve_sales", "wages_and_dividends", "widowed",
        "spouse_abroad", "accounts_abroad", "savings_abroad", "paid_by_somebody_long", "scholar", "scholar_before", "dual_treaty_rate",
        "many_visits", "beyond_the_limits", "tips_overtime_and_a_car", "tips_at_two_jobs", "names_of_employers",
        "medical_expenses", "treaty_of_a_resident", "student_from_india", "commuter", "family_in_mexico", "two_schedules_a"]


@pytest.mark.parametrize("name", [*COMPUTED, *MORE])
def test_from_the_facts_to_a_stamped_file(name, tmp_path):
    """Typed, read back, looked through by the person, and out with a stamp on each page that nothing takes away."""
    given, _ = answered(name)
    typed = typeset(given, PERSONAL, folder=tmp_path / "work")
    assert typed.packet is given  # every word fits as the packet counted, and none was left for the pen on the way
    assert [check for check in typed.checks if check.status != "PASS"] == typed.not_checked == []
    ws = Workspace.open(tmp_path / "return", YEAR)
    first = review(given, typed.checks, load_review(ws))
    after = review(given, typed.checks, looked_at(ws, given, typed.checks))
    assert (first.stamp, after.stamp) == (["estimate", "not_checked"], ["estimate"])
    assert after.progress.checked == after.progress.items > 0

    data = bind(typed, stamp=None)
    on_the_page(given, typed, data)
    own = [REHEARSAL_STAMP if federal_pack(sheet.pack, YEAR).source_status == "draft" else PLANNING_STAMP
           for sheet in given.sheets for _ in range(typed.sheets[sheet.key].pages)] + [PLANNING_STAMP] * len(typed.papers)
    for stamp in (PLANNING_STAMP, REHEARSAL_STAMP):
        assert [found["ok"] for found in stamp_check(data, stamp)["pages"]] == [each == stamp for each in own]
    note_export(ws, {"goal": "estimate", "sheets": [*keys(given), *(each.code for each in given.statements)],
                     "stamp": stamp_of(typed, None), "reasons": after.stamp})
    assert load_review(ws).exports[-1].stamp == PLANNING_STAMP

    steps = filing_steps(given, stamp=after.stamp, outcome=given.computed.outcome, state="NY", foreign=False,
                         paid_online=False, deposit=True, today=date(2026, 12, 24))
    assert steps.sign == steps.assemble == steps.pay == steps.keep == []
    outcome = given.computed.outcome
    # Form 1040-ES (2026), p. 1: "You expect to owe at least $1,000", and what is withheld is "less than" 90% of the tax.
    much = outcome.kind == "owed" and outcome.amount >= 1000 and "underpayment_penalty_not_figured" in {
        note.code for note in given.computed.notes}
    assert [step.code for step in steps.mail if step.code != "wait_for_documents"] == [
        "not_for_filing", *(["pay_estimated_tax"] if much else []), "wait_for_final_forms", "look_again"]
    assert [step.code for step in steps.dates] == ["return_due"]


def test_answers_and_checks_are_kept_with_the_return(tmp_path):
    ws, today = hand_cases.settle(whole.CASES["e32"], tmp_path / "return")[2], hand_cases.DAY[YEAR]

    def in_the_folder():
        facts = facts_from_workspace(ws, today=today).facts
        return build_packet("estimate", facts, compute_return(facts), paper=load_paper(ws),
                            profile=Profile.model_validate(ws.load_profile()))

    while waiting := [question for question in in_the_folder().questions if question.state == "open"]:
        save_paper_answer(ws, question=waiting[0].id, person=waiting[0].person, state="answered",
                          value=before.answer(waiting[0]), revision=questions_revision(ws))
    given = in_the_folder()
    assert [(sheet.key, words(given, sheet.key)) for sheet in given.sheets] == [
        (sheet.key, words(answered("e32")[0], sheet.key)) for sheet in answered("e32")[0].sheets]
    checks = typeset(given, folder=tmp_path / "work").checks
    assert review(given, checks, looked_at(ws, given, checks)).stamp == ["estimate"]
    # The Form W-2 comes in January, and says 1,000 more than was expected: that is to be looked at again.
    figures, paper = forms_revision(ws, today=today).figures, next(d for d in list_documents(ws) if d.kind == "W-2")
    update_document(ws, paper.id, revision=paper.revision, owner=paper.owner, payer=paper.payer,
                    boxes={**paper.boxes, "1": str(D(paper.boxes["1"]) + 1000)})
    given = in_the_folder()
    done = review(given, typeset(given, folder=tmp_path / "work").checks, load_review(ws))
    assert done.stamp == ["estimate", "not_checked"] and forms_revision(ws, today=today).figures != figures
    assert done.states["f1040nr"]["1a"].state == "changed" and done.states["sched_oi"]["a"].state == "checked"


def test_an_estimate_is_no_return_that_somebody_filed(tmp_path):
    data = bind(typeset(answered("e01")[0], PERSONAL, folder=tmp_path / "work"), stamp=None)
    assert not read_return_bytes(data).ok
