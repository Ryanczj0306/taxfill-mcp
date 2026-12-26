"""The joint return by choice (IRC 6013(g) and (h)) on paper: every hand-worked couple that has a return, from its facts to the
bound file and the steps after it. What each has to bring is the ``attach`` list of the case; the words of the pages come from
Pub. 519 (2025) pp. 11-13 and 26 CFR 1.6013-6(a)(4)(ii). All data is invented."""
import io
import re
from datetime import date

import pytest
from joint_cases import load, quietly, settle
from pypdf import PdfReader
from test_filing_steps import OF_A_CHOICE as STEPS_OF_A_CHOICE
from test_filing_steps import VALUES_OF_A_CHOICE
from test_joint_choice import apart, was_sent
from test_packet import (  # noqa: F401
    OF_A_CHOICE,
    _read_the_law_once,
    answer,
    by_hand,
    details,
    in_order,
    look_at,
    ticks,
    waits,
    words,
)
from test_packet_path import by_code, looked_at, on_the_page, read
from test_packet_pdf import typeset

from taxfill_core.checkup import FilingHistory, amendment_draft, checkup
from taxfill_core.compute.joint_compare import WithTheExtension, compare_choice
from taxfill_core.compute_return import compute_return
from taxfill_core.filing_steps import STEP_CODES, FilingSteps, filing_steps
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import Address, Bank, PaperAnswers, PersonLine, Personal
from taxfill_core.packet_pdf import DRAFT_STAMP, bind, stamp_of
from taxfill_core.paper_questions import load_paper, read_paper_answer, save_paper_answer
from taxfill_core.return_answers import questions_revision
from taxfill_core.return_review import load_review, review
from taxfill_core.schemas.profile import Profile
from taxfill_core.stamp import stamp_check
from taxfill_core.workspace import Workspace

ME, SPOUSE, BOTH = "taxpayer", "spouse", ["taxpayer", "spouse"]
LATE = date(2026, 12, 22)
BOX, NAMES = "filing_status.nra_spouse_election", "filing_status.nra_spouse_name"
# id: the section (None: made before), whose names stand beside the box, who makes a First-Year Choice, whose Form 8843 goes along, and
# whether the wife or husband still has to apply for a number.
COUPLES = {
    "jc01": ("g", [SPOUSE], [], [], True), "jc02": ("h", BOTH, BOTH, BOTH, True), "jc04": ("g", [SPOUSE], [], [], True),
    "jc05": ("h", BOTH, [], BOTH, False), "jc06": ("h", BOTH, BOTH, BOTH, True), "jc07": ("g", [SPOUSE], [], [], True),
    "jc08": ("h", BOTH, [], [], False), "jc10": (None, [SPOUSE], [], [SPOUSE], False), "jc21": ("g", [SPOUSE], [], [], True),
    "jc22": ("h", BOTH, BOTH, BOTH, True)}
AMENDED = {"jc08"}
SCHEDULES = {"jc04": ["sched_8812"], "jc05": ["sched_2", "sched_b", "f8959"], "jc06": ["sched_1", "sched_3"],
             "jc07": ["sched_2", "sched_a", "f8959", "f8960"], "jc08": ["sched_b"], "jc10": ["sched_b"]}


class Couple:
    """One case on its way to paper. ``today`` moves the day on which the program is used."""

    def __init__(self, id_, root, today=None, choose=True, separate=None):
        """``separate``: the taxpayer has sent a return alone, {sent_on, and what else its history has}."""
        case, self.id, self.more, self.history, self.given = load(id_), id_, {}, None, None
        self.year = case["facts"]["tax_year"]
        self.today = today or (LATE if self.year == 2025 else date(2026, 12, 24))
        self.goal = "estimate" if self.year == 2026 else "file"
        # Whoever has sent a joint return has a number.
        self.number = id_ in AMENDED or not case["facts"]["people"][1]["ssn"].startswith("none")
        if separate:
            self.goal, self.number = "amend", False
            self.ws, self.given, filed, self.history = apart(root, id_=id_, today=self.today, **separate)
            result = checkup(filed, self.given, self.history, today=self.today)
            draft = amendment_draft(result, filed, self.history)
            assert draft.missing == []
            self.facts, self.done, self.more = self.given.facts, result.computed, {"amendment": draft, "filed": filed}
        elif id_ in AMENDED or not choose:
            self.goal = "amend" if choose else "compare"  # nobody drafts separate returns out of a joint one
            self.ws, self.given, filed, self.history = was_sent(id_, root, False, choose, today=self.today)
            result = checkup(filed, self.given, self.history, today=self.today)
            draft = amendment_draft(result, filed, self.history)
            assert (draft.missing == []) == choose
            self.facts, self.done, self.more = self.given.facts, result.computed, {"amendment": draft if choose else None, "filed": filed}
        else:
            found, _, self.ws = settle(case, root, today=self.today)
            assert found.problems == []
            self.facts = found.facts
            self.done = compute_return(self.facts)
        # The app never stores a number, so it does not know that somebody has one.
        self.profile = Profile.model_validate(self.ws.load_profile())
        self.profile.household.spouse.tax_id = None

    def packet(self, said=None, **more):
        return build_packet(more.pop("goal", self.goal), self.facts, self.done, profile=self.profile,
                            paper=PaperAnswers(answers=said or {}, **more), **self.more)

    def says(self, question):
        if question.id == "spouse_has_tax_id":
            return self.number
        return "India" if question.id == "citizenship" else answer(question)

    def answered(self, **changes):
        said = {}
        for _ in range(5):
            given = self.packet(said)
            look_at(given)
            in_order(given)
            if not (waiting := [q for q in given.questions if q.state == "open"]):
                return given
            said |= {q.key: read_paper_answer(q, changes.get(q.id, self.says(q))) for q in waiting}
        raise AssertionError([q.key for q in waiting])

    def steps(self, packet, stamp=(), **more):
        outcome = self.done.outcome
        if self.goal == "amend":
            line = self.more["amendment"].result.bottom_line
            outcome = outcome.model_copy(update={"kind": "refund" if line > 0 else "owed", "amount": abs(line)})
        done = filing_steps(packet, **{
            "stamp": list(stamp), "outcome": outcome, "state": "NY", "foreign": False, "paid_online": False, "deposit": True,
            "history": self.history, "facts": self.given, "today": self.today, **more})
        for section in FilingSteps.model_fields:
            for step in getattr(done, section):
                assert set(step.params) == set(STEP_CODES[step.code]) and (step.citations or step.code in (
                    "not_for_filing", "finish_first", "look_again")), step.code
        return done


@pytest.fixture
def couple(tmp_path):
    folders = (tmp_path / f"return{n}" for n in range(99))
    return lambda id_, *args, **more: Couple(id_, next(folders), *args, **more)


def people(number=True):
    """The names of the case are first names; every number is one that nobody has."""
    return Personal(people={
        ME: PersonLine(first="Mateo Q", last="Example-One", tax_id="999-88-4501", occupation="Engineer", ip_pin="314159"),
        SPOUSE: PersonLine(first="Elena R", last="Example-Two", tax_id="999-88-4502" if number else "", occupation="Teacher",
                           ip_pin="271828"),
        "dependent_1": PersonLine(first="Nico", last="Example-One", tax_id="999-88-4503")},
        address=Address(street="100 Example Street", apt="4B", city="Example City", state="NY", zip="10001"),
        spouse_address="7 Example Road, Example Town, Example Land", phone="555-0142", email="mateo@example.org",
        home_address="1 Example Road\nExample Town, Example Land", bank=Bank(routing="123456780", account="999 555 0142", kind="checking"))


def codes(given):
    return [page.code for page in given.statements]


def full(who):
    return "couple.full" if who == BOTH else f"{who[0]}.full"


def test_every_code_of_a_choice_comes_up(couple, tmp_path):
    """The ones that test_packet.py and test_filing_steps.py leave to this file."""
    seen, values, steps = set(), {name: set() for name in VALUES_OF_A_CHOICE}, set()
    for id_, days in (("jc02", [date(2026, 3, 2), LATE]), ("jc08", [date(2027, 3, 1)]), ("jc10", [date(2026, 3, 2)])):
        for day in days:
            this = couple(id_, day)
            this.facts.by_choice.own[SPOUSE].country = None
            packet = this.answered()
            stamp = ["too_early"] if day < date(2026, 6, 2) and id_ == "jc02" else []
            seen |= {q.id for q in packet.questions} | by_hand(packet).keys() | set(codes(packet))
            for section in (done := this.steps(packet, stamp)).model_fields_set | FilingSteps.model_fields.keys():
                for step in getattr(done, section):
                    steps.add(step.code)
                    for name, value in step.params.items():
                        name = f"{step.code}.{name}" if f"{step.code}.{name}" in values else name
                        if name in values:
                            values[name] |= set(value if isinstance(value, list) else [value])
    separate = couple("jc01", separate={"sent_on": "2026-04-10"})
    steps |= by_code(separate.steps(separate.answered())).keys()
    assert seen >= OF_A_CHOICE and steps >= STEPS_OF_A_CHOICE
    assert all(values[name] >= known for name, known in VALUES_OF_A_CHOICE.items())


# ── what goes together ───────────────────────────────────────────────────────
@pytest.mark.parametrize("id_", COUPLES)
def test_what_a_couple_puts_together(id_, couple):
    section, names, makers, students, applies = COUPLES[id_]
    this = couple(id_)
    given = this.answered()
    front = ["f1040x"] if id_ in AMENDED else []
    forms = [sheet.pack for sheet in given.sheets]
    assert forms == [*front, "f1040", *SCHEDULES.get(id_, []), *["f8843"] * len(students)]
    assert [sheet.people[""] for sheet in given.sheets if sheet.pack == "f8843"] == students
    assert [(page.code, page.people) for page in given.statements] == [
        *(("first_year_choice", [person]) for person in makers), *([("joint_choice", [])] if section else [])]
    assert all(page.signed == (this.year == 2025) for page in given.statements)
    if section:
        assert given.statements[-1].params == {"section": section, "year": this.year}
    # The box and the names, and no word of a year with two residencies.
    assert BOX in ticks(given, "f1040") and details(given, "f1040")[NAMES] == full(names)
    assert not re.search("dual.status", given.model_dump_json(include={"sheets": True, "statements": True}), re.IGNORECASE)
    assert words(given, "f1040").get("special_processing.other_text") == ("Amended" if id_ in AMENDED else None)
    # Both sign the return, and nobody signs the estimate of a year that is not over.
    assert given.signers == (BOTH if this.year == 2025 else [])
    # Whoever has no number leaves the place empty and puts Form W-7 in front.
    assert ("form_w7" in by_hand(given)) == applies
    assert ("spouse.identifying_number" in given.sheet("f1040").not_asked) == applies
    assert ("spouse.identifying_number" in given.sheet("f1040").blanks) != applies
    if section:
        assert ("SSN or ITIN: applied for with the attached Form W-7" in given.statements[-1].text) == applies


# ── the whole way ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("id_", COUPLES)
def test_from_the_facts_to_the_envelope(id_, couple, tmp_path):
    this = couple(id_)
    packet = this.answered()
    given = typeset(packet, people(this.number), folder=tmp_path / "work")
    assert given.packet is packet
    assert [check for check in given.checks if check.status != "PASS"] == [] == given.not_checked
    ws = Workspace.open(tmp_path / "checks", this.year)
    after = review(packet, given.checks, looked_at(ws, packet, given.checks))
    data = bind(given, stamp=None)
    papers = PdfReader(io.BytesIO(data)).pages
    assert len(papers) == sum(sheet.pages for sheet in given.sheets.values()) + len(given.papers)
    on_the_page(packet, given, data)
    if this.goal == "estimate":
        assert after.stamp == ["estimate"] and stamp_check(data, stamp_of(given, None))["ok"]
        return
    assert after.stamp == []  # every day of the next year that the choices of 2025 wait for is over
    if this.goal == "file":
        for sheet, form in read(data, [s for s in packet.sheets if s.pack != "f8843"], given):
            money = {f.line for f in federal_pack(sheet.pack, 2025).fields if f.type == "money"}
            assert {line: found.amount for line, found in form.lines.items() if found.amount is not None} == {
                line: found.amount for line, found in this.done.forms[sheet.key].items() if line in money}
            if sheet.key == "f1040":
                assert form.boxes[BOX].checked
    # A page for each statement, with the name and the number of its people and a line for each who signs it.
    for page, paper in zip(packet.statements, list(papers)[-len(packet.statements):] if packet.statements else [], strict=True):
        text = paper.extract_text()
        signing = {ME: "Your signature", SPOUSE: "Spouse's signature"}
        assert {who for who, line in signing.items() if line in text} == set(page.people or BOTH)
        assert "____" not in text


def test_the_two_names_beside_the_box(couple, tmp_path):
    """"enter the name of the nonresident spouse or dual-status spouse(s)": Instructions for Form 1040 (2025), p. 14."""
    for id_, said in (("jc01", "Elena R Example-Two"), ("jc05", "Mateo Q Example-One & Elena R Example-Two")):
        given = typeset(couple(id_).answered(), people(), folder=tmp_path / id_)
        assert given.sheets["f1040"].printed[NAMES] == said


def test_each_has_their_own_form_8843(couple, tmp_path):
    packet = couple("jc02").answered()
    given = typeset(packet, people(False), folder=tmp_path / "work")
    mine, theirs = given.sheets["f8843"].printed, given.sheets["f8843_2"].printed
    assert (mine["name.first"], mine["identifying_number"]) == ("Mateo Q", "999884501")
    assert theirs["name.first"] == "Elena R" and "identifying_number" not in theirs
    # F-1 and F-2 until September 30 ("Changes in your visa status": Form 8843, line 1b), 273 days of 2025 left out.
    assert mine["1b"] == "H-1B, changed from F-1 on 10/01/2025" and theirs["1b"] == "H-4, changed from F-2 on 10/01/2025"
    assert mine["4b"] == theirs["4b"] == "273" and mine["4a.2025"] == theirs["4a.2025"] == "365"
    # The school of an F-2 is that of the husband or wife: asked once.
    asked = {q.key for q in packet.questions if q.id in ("school", "program_director")}
    assert mine["9"] == theirs["9"] and asked == {"taxpayer.school", "taxpayer.program_director"}
    assert {q.person for q in packet.questions if q.id in ("passport_country", "green_card_steps")} == {*BOTH}


# ── the pages ────────────────────────────────────────────────────────────────
def test_no_form_8843_of_who_was_a_resident_all_year_anyway(couple):
    this = couple("jc10")
    assert "f8843" in {sheet.key for sheet in this.packet().sheets}
    this.facts.by_choice.own[SPOUSE].status = "resident"
    assert "f8843" not in {sheet.key for sheet in this.packet().sheets}


def test_the_words_of_the_choice(couple):
    page = couple("jc01").answered().statements[0]
    assert page.title == "Statement of the Choice under Section 6013(g) for 2025"
    line = "_" * 60
    assert page.text == [
        f"Name: {line}", f"SSN or ITIN: {line}", f"Address: {line}",
        f"Name: {line}", "SSN or ITIN: applied for with the attached Form W-7", f"Address: {line}",
        "We were married to each other on December 31, 2025.",
        f"On December 31, 2025, this spouse was a nonresident alien: {line}",
        f"On December 31, 2025, this spouse was a resident alien of the United States: {line}",
        "The requirements of 26 CFR 1.6013-6(a)(1) are met.",
        "We make the election under section 6013(g) of the Internal Revenue Code and choose to be treated as U.S. residents for the entire "
        "tax year 2025."]
    assert page.details == {0: "taxpayer.full", 1: "taxpayer.tax_id", 2: "address.line", 3: "spouse.full", 5: "spouse_address",
                            7: "spouse.full", 8: "taxpayer.full"}
    page = couple("jc05").answered().statements[0]
    assert page.text[6:] == [
        "We were married to each other on December 31, 2025.", "On January 1, 2025, each of us was a nonresident alien.",
        "On December 31, 2025, both of us were resident aliens of the United States.",
        "We both qualify to make this choice, and neither of us has made it before.",
        "We make the election under section 6013(h) of the Internal Revenue Code and choose to be treated as U.S. residents for the entire "
        "tax year 2025."]


def test_the_first_year_choice_of_each(couple):
    mine, theirs, _ = couple("jc02").answered().statements
    line = "_" * 60
    assert mine.text[:3] == [f"Name: {line}", f"SSN or ITIN: {line}", f"Address: {line}"]
    assert theirs.details == {0: "spouse.full", 2: "spouse_address"}
    assert mine.text[3:] == theirs.text[3:] == [
        "I declare that I am making the first-year choice under section 7701(b)(4) of the Internal Revenue Code for 2025.",
        "I was not a resident of the United States in 2024.",
        "I am a resident of the United States under the substantial presence test in 2026.",
        # January 1 through December 22: 365 less the last 9 days
        "Number of days of presence in the United States during 2026: 356 (through December 22, 2026).",
        "31-day period of presence during 2025: October 1, 2025 through October 31, 2025.",
        "Period of continuous presence during 2025: October 1, 2025 through December 31, 2025.",
        "Dates of absence from the United States during 2025 that I am treating as days of presence: none."]
    assert {ref.question for ref in theirs.inputs} == {"spouse.presence", "spouse.visa_periods"}


def test_an_estimate_leaves_the_days_of_a_year_that_has_not_begun(couple):
    page = couple("jc22").answered().statements[0]
    assert "Number of days of presence in the United States during 2027: " + "_" * 60 in page.text


def test_an_address_that_nobody_typed_for_the_spouse_is_that_of_the_return(couple, tmp_path):
    packet = couple("jc01").answered()
    alone = people(False).model_copy(update={"spouse_address": ""})
    for personal, there in ((people(False), "7 Example Road"), (alone, "100 Example Street")):
        given = typeset(packet, personal, folder=tmp_path / "work")
        text = PdfReader(io.BytesIO(bind(given, stamp=None))).pages[-1].extract_text()
        assert text.count("100 Example Street") == (1 if there != "100 Example Street" else 2) and there in text
        # No page has an address in its head beside those of its text.
        assert not any("Address\n" in page.extract_text() for page in PdfReader(io.BytesIO(bind(given, stamp=None))).pages[-1:])


# ── too early ────────────────────────────────────────────────────────────────
def test_nothing_is_signed_before_the_day(couple, tmp_path):
    """jc02 on March 2, 2026: no return before June 2 (Pub. 519 (2025) p. 11), and Form 4868 by April 15 with nothing to pay."""
    early = couple("jc02", date(2026, 3, 2))
    packet = early.answered()
    given = typeset(packet, people(False), folder=tmp_path / "work")
    after = review(packet, given.checks, looked_at(early.ws, packet, given.checks))
    assert after.stamp == ["too_early"]
    assert stamp_check(bind(given, stamp=DRAFT_STAMP), DRAFT_STAMP)["ok"]
    extension = quietly(early.ws, _without_the_choice, {"country_of_citizenship": "Nepal"})[0].extension
    steps = early.steps(packet, after.stamp, extension=extension)
    assert [step.code for step in steps.mail] == ["finish_first", "wait_to_send", "ask_for_more_time"]
    found = by_code(steps)
    assert found["wait_to_send"] == {"day": "2026-06-02", "people": BOTH}
    assert found["ask_for_more_time"] == {
        "by": "2026-04-15", "until": "2026-10-15", "url": "https://www.irs.gov/extensions", **extension.model_dump()}
    assert extension.to_pay == 0
    # Without the figures, and once the person has asked or the day is over.
    assert by_code(early.steps(packet, after.stamp))["ask_for_more_time"]["tax"] is None
    for more in ({"today": date(2026, 4, 16)}, {"history": FilingHistory(extended=True)}):
        assert [step.code for step in early.steps(packet, after.stamp, **more).mail] == ["finish_first", "wait_to_send"]


def _without_the_choice(ws):
    found = compare_choice(ws, today=date(2026, 3, 2))
    return found, [problem for way in found.ways for problem in way.problems]


def test_an_estimate_says_when_it_can_be_sent(couple):
    this = couple("jc22")
    steps = this.steps(this.answered(), ["estimate"], extension=WithTheExtension(tax=1, paid=2, to_pay=0))
    found = by_code(steps)
    assert found["wait_to_send"] == {"day": "2027-06-02", "people": BOTH}
    assert (found["ask_for_more_time"]["by"], found["ask_for_more_time"]["until"]) == ("2027-04-15", "2027-10-15")
    this = couple("jc21")
    assert not {"wait_to_send", "ask_for_more_time"} & by_code(this.steps(this.answered(), ["estimate"])).keys()


# ── the steps ────────────────────────────────────────────────────────────────
def test_the_steps_of_a_couple_with_an_application_for_a_number(couple):
    this = couple("jc02")
    steps = this.steps(packet := this.answered())
    found = by_code(steps)
    assert [step.params for step in steps.sign if step.code == "sign_statement"] == [
        {"statement": "first_year_choice", "people": [ME]}, {"statement": "first_year_choice", "people": [SPOUSE]},
        {"statement": "joint_choice", "people": BOTH}]
    assert found["sign_by_hand"] == {"form": "f1040", "page": 2, "people": BOTH} and found["leave_unsigned"] == {"forms": ["f8843"]}
    assert found["stack"]["sheets"] == ["f1040", "f8843", "f8843_2"] and found["stack"]["statements"] == codes(packet)
    assert [(entry["code"], entry["params"], entry["before"]) for entry in found["stack"]["by_hand"]] == [
        ("form_w7", {"people": [SPOUSE]}, "f1040")]
    # Instructions for Form W-7 (Rev. December 2024), p. 6: "don't use the mailing address in the instructions for your tax return"
    assert found["with_form_w7"]["address"] == [
        "Internal Revenue Service", "ITIN Operation", "P.O. Box 149342", "Austin, TX 78714-9342"]
    assert not {"mail_to", "private_delivery", "look_up_address", "efile_possible", "mark_top"} & found.keys()
    assert found["paper_only"] == {"why": "form_w7"} and found["after_the_choice"] == {"section": "h", "year": 2025}
    assert "first_year_choice_late" in found  # sent on December 22, 2026, after October 15


def test_the_steps_with_and_without_a_statement(couple):
    this = couple("jc05")
    found = by_code(this.steps(this.answered()))
    assert found["efile_not_settled"] == {"form": "f1040"} and "mail_to" in found and "efile_possible" not in found
    this = couple("jc10", date(2026, 3, 2))
    found = by_code(this.steps(this.answered()))
    assert found["efile_possible"] == {"form": "f1040"} and "sign_statement" not in found
    assert found["after_the_choice"] == {"section": "g", "year": 2025}
    assert found["revoke_choice_by"] == {"year": 2025, "date": "2026-04-15", "extended": "2026-10-15"}
    assert "revoke_choice_by" not in by_code(this.steps(this.answered(), today=LATE))


def test_the_statement_that_a_sent_return_lacked(couple):
    """jc08: Form 1040-X, the corrected Form 1040 with "Amended" across the top, the statement, 12 to pay."""
    this = couple("jc08")
    packet = this.answered()
    assert packet.explanation.startswith("My spouse and I choose under section 6013(h)")
    assert "change_reason" not in {question.id for question in packet.questions}
    assert {"special_processing.other", BOX} <= ticks(packet, "f1040") and codes(packet) == ["joint_choice"]
    found = by_code(this.steps(packet))
    assert found["sign_by_hand"]["form"] == "f1040x" and found["sign_by_hand"]["people"] == BOTH and "mark_top" not in found
    assert found["pay_by_check"]["amount"] == 12
    assert found["joint_choice_by"] == {"date": "2029-04-15", "passed": False}
    assert "amend_later_years" not in found
    assert by_code(this.steps(packet, today=date(2027, 3, 1)))["amend_later_years"] == {"year": 2025}


@pytest.mark.parametrize("today, separate", [
    (LATE, {"sent_on": "2026-10-10", "extended": True}),
    (date(2028, 1, 10), {"sent_on": "2026-04-10", "payments": [{"kind": "after_filing", "amount": "100", "paid_on": "2027-12-01"}]})])
def test_the_last_day_for_a_joint_return_after_a_separate_one(today, separate, couple):
    """IRC 6013(b)(2)(A): three years from the due date, and neither an extension nor a later payment adds to them."""
    this = couple("jc01", today, separate=separate)
    found = by_code(this.steps(this.answered()))
    assert found["joint_choice_by"] == {"date": "2029-04-15", "passed": False}
    assert found["refund_claim_joint"] == {
        "date": "2029-04-15", "passed": False, "unsure": False, "later": [], "counted_from": "2026-04-15"}
    assert not {"refund_claim", "refund_claim_payment"} & found.keys()


def test_a_couple_without_the_choice(couple, tmp_path):
    """jc09: two nonresidents. A Form 1040-NR beside the joint return that was sent, the Form 8843 of the filer, and no choice."""
    this = couple("jc09", choose=False)
    packet = this.answered()
    assert packet.sheets[0].pack == "f1040nr" and [
        sheet.key for sheet in packet.sheets if sheet.pack == "f8843"] == ["f8843"]
    assert "joint_choice" not in codes(packet) and packet.signers == [ME]
    given = typeset(packet, people(), folder=tmp_path / "work")
    on_the_page(packet, given, bind(given, stamp=None))
    assert by_code(this.steps(packet)) == {"not_for_filing": {"goal": "compare"}}


# ── what is open ─────────────────────────────────────────────────────────────
def test_the_country_of_a_spouse_is_asked_once(couple):
    this = couple("jc10")
    this.facts.by_choice.own[SPOUSE].country = None
    first = this.packet()
    assert waits(first, "f8843")["2"] == "spouse.citizenship"
    given = this.answered(citizenship="Vietnam", other_citizenships=[{"country": "Portugal"}])
    assert words(given, "f8843")["2"] == "Vietnam, Portugal"


def test_the_number_of_the_spouse_waits_for_an_answer(couple):
    first = couple("jc01").packet()
    assert waits(first, "f1040")["spouse.identifying_number"] == "spouse.spouse_has_tax_id".replace("spouse.", "taxpayer.", 1)
    question = next(q for q in first.questions if q.id == "spouse_has_tax_id")
    assert question.params == {"year": 2025, "joint": True} and not by_hand(first).get("form_w7")


def test_the_box_for_the_main_home_goes_by_the_day_each_came(couple):
    """jc01: the wife came in November, so her main home was here for less than half of the year."""
    this = couple("jc01")
    this.facts.answers.pop("spouse.main_home_in_us")  # so that only her first day here can say it
    given = this.answered()
    assert "main_home_in_us" not in ticks(given, "f1040") and "main_home_in_us" not in {q.id for q in given.questions}
    assert "main_home_in_us" in ticks(couple("jc05").answered(), "f1040")


def test_answers_about_the_spouse_are_kept_and_a_corrected_visa_is_seen(couple, tmp_path):
    this = couple("jc10")
    while waiting := [q for q in this.packet(load_paper(this.ws).answers).questions if q.state == "open"]:
        save_paper_answer(this.ws, question=waiting[0].id, person=waiting[0].person, state="answered", value=this.says(waiting[0]),
                          revision=questions_revision(this.ws))
    packet = this.packet(load_paper(this.ws).answers)
    checks = typeset(packet, folder=tmp_path / "work").checks
    looked_at(this.ws, packet, checks)
    assert review(packet, checks, load_review(this.ws)).stamp == []
    this.facts.by_choice.own[SPOUSE].result["inputs"]["stays"][0][0] = "2024-08-02"
    packet = this.packet(load_paper(this.ws).answers)
    states = review(packet, checks, load_review(this.ws)).states["f8843"]
    assert states["1a"].state == "changed" and states["2"].state == "checked"
