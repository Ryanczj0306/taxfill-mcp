"""What to do with a printed packet. The days, addresses and copies expected here were copied from the official texts named
beside them, not from the code. Below, what ``file_and_pay`` says in English is held against the codes. All data is
invented."""
import re
import sys
from datetime import date, timedelta
from itertools import product

import pytest
import test_checkup as filed_returns

from hand_cases import load, settle
from taxfill_core import checkup as home
from taxfill_core import filing_steps as module
from taxfill_core.checkup import CheckupFacts, FilingHistory, TaxPayment, _pack, amendment_draft
from taxfill_core.compute import engine
from taxfill_core.compute.models import Note, Outcome
from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.compute_return import FactDocument, Residency, ReturnFacts, compute_return
from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.filing_steps import STEP_CODES, STEP_VALUES, FilingSteps, filing_steps, return_due
from taxfill_core.knowledge import Citation, Provisional
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import ByHand, Cell, CellAt, CellSource, Packet, PaperAnswers, PaperQuestion, Sheet, Statement
from taxfill_core.read_return import FiledReturn
from test_checkup import _read_the_law_once  # noqa: F401  (a fixture that every test here uses)

SEASON, LATE = date(2026, 3, 2), date(2026, 12, 22)
REFUND, OWED, EVEN = Outcome(kind="refund", amount=385), Outcome(kind="owed", amount=620), Outcome(kind="even", amount=0)
ME, BOTH = ["taxpayer"], ["taxpayer", "spouse"]
W2, JOINT = {"1a": 68000, "25a": 6800}, {"filing_status.mfj": True}


def sheet(pack, role="schedule", cells=None, copy_no=1):
    """True is a ticked box, a string words, a number an amount."""
    def cell(value):
        kind = "box" if value is True else "text" if isinstance(value, str) else "amount"
        return Cell(kind=kind, value=value, source=CellSource(kind="calculation"))
    return Sheet(key=pack if copy_no == 1 else f"{pack}_{copy_no}", pack=pack, copy_no=copy_no, role=role,
                 cells={line: cell(value) for line, value in (cells or {}).items()})


def packet(*sheets, goal=None, year=2025, signers=None, **more):
    """Both spouses sign where a sheet says "jointly", as ``build_packet`` has it."""
    goal = goal or ("amend" if sheets and sheets[0].role == "amended_return" else "file")
    signers = signers or (BOTH if any("filing_status.mfj" in each.cells for each in sheets) else ME)
    sign = ByHand(code="signature", params={"people": signers}, at=[CellAt(sheet=sheets[0].key, line="signature")])
    return Packet(goal=goal, year=year, sheets=list(sheets), by_hand=[sign], **more)


def with_papers(what, *papers, **answers):
    """The packet with these papers entered: each a kind, or a kind with its boxes."""
    papers = [paper if isinstance(paper, tuple) else (paper, {}) for paper in papers]
    facts = ReturnFacts(year=what.year, form="1040", filing_status="single", residency=Residency(status="resident"), answers={
        f"taxpayer.{name}": value for name, value in answers.items()}, documents=[
        FactDocument(id=f"d{i}", kind=kind, payer=f"Payer {i}", boxes=boxes) for i, (kind, boxes) in enumerate(papers)])
    return what.model_copy(update={"facts": facts})


def mark(words):
    return {"special_processing.other": True, "special_processing.other_text": words}


F8843 = sheet("f8843", "attachment")
SINGLE = packet(sheet("f1040", "return", W2))
JOINTLY = packet(sheet("f1040", "return", W2 | JOINT), sheet("sched_b"), sheet("f8949"), sheet("f8949", copy_no=2))
NONRESIDENT = packet(sheet("f1040nr", "return", W2), sheet("sched_oi"), F8843)
NO_WAGES = packet(sheet("f1040nr", "return", {"25g": 600}), sheet("sched_nec"), sheet("sched_oi"), F8843)
ARRIVAL = packet(sheet("f1040", "return", W2 | mark("Dual Status Return")), sheet("sched_a"),
                 sheet("f1040nr", "statement", mark("Dual Status Stmt")))
DEPARTURE = packet(sheet("f1040nr", "return", W2 | mark("Dual Status Return")),
                   sheet("f1040", "statement", mark("Dual Status Stmt")), F8843)
AMENDED = packet(sheet("f1040x", "amended_return", {"1": 68000, "12": 6800}), sheet("f1040", "return", W2))
AMENDED_JOINTLY = packet(sheet("f1040x", "amended_return", {"1": 68000} | JOINT), sheet("f1040", "return", W2 | JOINT))
AMENDED_NR = packet(sheet("f1040x", "amended_return", {"explanation": "Form 1042-S was left out."}),
                    sheet("f1040nr", "return", W2 | mark("Amended")), sheet("sched_oi"), F8843)
SWITCHED = packet(sheet("f1040x", "amended_return", {"explanation": "Form 1040 in place of Form 1040-NR."}),
                  sheet("f1040", "return", W2 | JOINT | mark("Amended")))
PACKETS = {"single": SINGLE, "joint": JOINTLY, "nonresident": NONRESIDENT, "no wages": NO_WAGES, "arrival": ARRIVAL,
           "departure": DEPARTURE, "amended": AMENDED, "amended joint": AMENDED_JOINTLY, "amended nonresident": AMENDED_NR,
           "switched": SWITCHED}
FORM_X = {name for name in PACKETS if PACKETS[name].goal == "amend"}
CHOICE = Statement(
    code="first_year_choice", title="First-Year Choice Statement", text=["..."], signed=True,
    citations=[Citation(source="IRS Pub. 519 (2025), ch. 1", url="https://www.irs.gov/pub/irs-prior/p519--2025.pdf")])


def person(what, **more):
    """Whose packet it is: a resident by days, one who came during the year, or a nonresident on December 31."""
    status = "nonresident" if any(s.pack == "f1040nr" and s.role == "return" for s in what.sheets) else (
        "dual_status" if any(s.role == "statement" for s in what.sheets) else "resident")
    return CheckupFacts(year=what.year, residency=Residency(status=status, result={"is_lawful_permanent_resident": False}), **more)


def steps(what, outcome=REFUND, **given):
    history = FilingHistory(**{name: given.pop(name) for name in list(given) if name in FilingHistory.model_fields})
    return filing_steps(what, outcome=outcome, history=history, **{
        "stamp": [], "state": "NY", "foreign": False, "paid_online": False, "deposit": True, "today": SEASON,
        "facts": person(what), **given})


def every(done):
    return [step for section in FilingSteps.model_fields for step in getattr(done, section)]


def codes(section):
    return [step.code for step in (every(section) if isinstance(section, FilingSteps) else section)]


def one(done, code):
    found = [step for step in every(done) if step.code == code]
    assert len(found) == 1, (code, codes(done))
    return found[0]


def address(what, outcome=REFUND, **given):
    return one(steps(what, outcome, **given), "mail_to").params["address"]


# ── sign ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name, form, people, empty", [
    ("single", "f1040", ME, None),
    ("joint", "f1040", BOTH, None),
    # Form 8843, p. 2: "Sign here only if you are filing this form by itself".
    ("nonresident", "f1040nr", ME, ["f8843"]),
    # Form 1040-NR instructions, p. 13: "Don't sign the Form 1040-NR".
    ("arrival", "f1040", ME, ["f1040nr"]),
    ("departure", "f1040nr", ME, ["f1040", "f8843"]),
    ("amended", "f1040x", ME, None),
    ("amended joint", "f1040x", BOTH, None),
    ("amended nonresident", "f1040x", ME, ["f8843"]),
    ("switched", "f1040x", BOTH, None),                      # its page 1 is empty: the return behind it says "jointly"
])
def test_who_signs_what(name, form, people, empty):
    done = steps(PACKETS[name])
    assert codes(done.sign)[:2] == ["print_one_side", "sign_by_hand"] and done.sign[0].needed and done.sign[1].needed
    assert done.sign[1].params == {"form": form, "page": 2, "people": people}
    assert [s.params["forms"] for s in done.sign if s.code == "leave_unsigned"] == ([empty] if empty else [])
    assert [s.params for s in done.sign if s.code == "cannot_sign"] == ([{"who": "spouse"}] if people == BOTH else [])
    behind = [(s.params["form"], s.needed) for s in done.sign if s.code == "updated_return_signature"]
    assert behind == ([("f1040", False)] if name in ("amended", "amended joint") else [])


def test_the_parent_of_a_minor():
    """Form 1040 instructions, p. 66, Child's Return. Not said to everybody who signs alone."""
    for born, who in ((date(2008, 2, 1), ["child"]), (date(2008, 1, 31), []), (None, [])):
        done = steps(with_papers(SINGLE, birth_date=born), today=date(2026, 1, 31))
        assert [s.params["who"] for s in done.sign if s.code == "cannot_sign"] == who


def test_what_is_left_for_the_pen():
    at = CellAt(sheet="f1040", line="ssn")
    pen = [ByHand(code="write_words", params={"words": "NRA"}, at=[CellAt(sheet="f1040", line="1a")]),
           ByHand(code="add_form", params={"form": "4563"}),
           ByHand(code="paper_question", params={"questions": ["taxpayer.ip_pin", "taxpayer.phone"]}, needed=False,
                  at=[at, CellAt(sheet="f1040", line="phone")])]
    questions = [PaperQuestion(id="ip_pin", control="text", state="by_hand", at=[at]),
                 PaperQuestion(id="phone", control="text", state="by_hand", at=[CellAt(sheet="f1040", line="phone")])]
    given = SINGLE.model_copy(update={"by_hand": SINGLE.by_hand + pen, "questions": questions})
    done = steps(given)
    assert codes(done.sign)[:3] == ["print_one_side", "write_by_hand", "sign_by_hand"]
    assert one(done, "write_by_hand").params["places"] == [
        {"code": "write_words", "params": {"words": "NRA"}, "needed": True, "at": [{"sheet": "f1040", "line": "1a"}]},
        {"code": "paper_question", "params": {"questions": ["taxpayer.ip_pin"]}, "needed": False, "at": [{"sheet": "f1040", "line": "ssn"}]},
        {"code": "paper_question", "params": {"questions": ["taxpayer.phone"]}, "needed": False, "at": [{"sheet": "f1040", "line": "phone"}]}]


def test_the_lines_of_form_8843_that_stay_empty():
    """Form 8843 (2025), p. 3: "If you are attaching Form 8843 to Form 1040-NR, you are not required to complete lines 1b through
    4a of Form 8843 if you provide the requested information on the corresponding lines of Schedule OI"."""
    for name in ("nonresident", "departure", "amended nonresident"):
        assert one(steps(PACKETS[name]), "stays_empty").params == {"form": "f8843", "first": "1b", "last": "4a"}
    assert "stays_empty" not in codes(steps(packet(sheet("f1040", "return", W2), F8843)))


def test_the_packet_says_who_signs():
    """A joint return with a spouse who died has one signature (Form 1040 instructions, p. 12)."""
    for sheets in (JOINTLY.sheets, AMENDED_JOINTLY.sheets):
        done = steps(packet(*sheets, signers=ME, statements=[CHOICE]))
        assert [one(done, code).params["people"] for code in ("sign_by_hand", "sign_statement")] == [ME, ME]
        assert "cannot_sign" not in codes(done)
    with pytest.raises(ValueError):  # nobody is left out in silence
        steps(SINGLE.model_copy(update={"by_hand": []}))


def test_only_a_form_that_goes_alone_has_a_signature():
    # Printed on all three above the line: "Sign here only if you are filing this form by itself".
    done = steps(packet(sheet("f1040nr", "return", W2), sheet("sched_oi"), F8843, sheet("f8606", "attachment"),
                        sheet("f8606", "attachment", copy_no=2), sheet("f5329", "attachment")))
    empty = one(done, "leave_unsigned")
    assert empty.params == {"forms": ["f8843", "f8606", "f5329"]}
    assert [(c.source[:22], c.url.rsplit("/")[-1]) for c in empty.citations] == [
        ("Form 8843 (2025), p. 2", "f8843--2025.pdf"), ("Form 8606 (2025), p. 2", "f8606--2025.pdf"),
        ("Form 5329 (2025), p. 3", "f5329--2025.pdf")]
    # Form 843 is a claim of its own and is signed wherever it goes.
    assert "leave_unsigned" not in codes(steps(packet(sheet("f1040", "return", W2), sheet("f843", "attachment"))))


def test_a_statement_of_its_own_signature():
    other = Statement(code="treaty_wages", title="Wages exempt by treaty", text=["..."])
    done = steps(ARRIVAL.model_copy(update={"statements": [other, CHOICE]}))
    signed = one(done, "sign_statement")
    assert (signed.params, signed.citations) == ({"statement": "first_year_choice", "people": ME}, CHOICE.citations)
    assert one(done, "stack").params["statements"] == ["treaty_wages", "first_year_choice"]


def test_the_pin_is_that_of_the_year_of_filing():
    # Form 1040-X instructions, p. 11: "New IP PINs are generated every year."
    assert one(steps(SINGLE), "ip_pin").params == {"year": 2026}
    assert one(steps(AMENDED, today=date(2027, 2, 1)), "ip_pin").params == {"year": 2027}


# ── put together ─────────────────────────────────────────────────────────────
def test_the_order_is_that_of_the_packet():
    assert one(steps(JOINTLY), "stack").params == {
        "sheets": ["f1040", "sched_b", "f8949", "f8949_2"], "by_hand": [], "statements": []}
    # A form without a pack has no sheet, and must not be forgotten; words to write on a sheet are no form.
    added = [ByHand(code="add_form", params={"form": "4563"}),
             ByHand(code="write_words", at=[CellAt(sheet="f1040", line="1a")])]
    assert one(steps(SINGLE.model_copy(update={"by_hand": SINGLE.by_hand + added})), "stack").params["by_hand"] == [
        {"code": "add_form", "params": {"form": "4563"}, "before": None}]


def test_where_an_added_form_goes():
    """Form 1040 instructions, p. 67: "in the order of the Attachment Sequence No."; Schedule EIC has 43, Schedule 8812 47."""
    def order(*behind, number):
        sheets = [each.model_copy(update={"sequence": sequence}) for each, sequence in behind]
        entry = ByHand(code="add_form", params={"form": "EIC", "sequence": number})
        what = packet(sheet("f1040", "return", W2), *sheets)
        return one(steps(what.model_copy(update={"by_hand": what.by_hand + [entry]})), "stack").params["by_hand"][0]["before"]
    dividends, child = (sheet("sched_b"), "08"), (sheet("sched_8812"), "47")
    assert [order(dividends, child, number=n) for n in ("07", "43", "47", "55", None)] == [
        "sched_b", "sched_8812", None, None, None]
    # The sheets of the statement of a dual-status year are behind it.
    statement = sheet("f1040nr", "statement", mark("Dual Status Stmt")), None
    assert order(dividends, statement, (sheet("sched_nec"), "7B"), number="43") == "f1040nr"


@pytest.mark.parametrize("name, words", [
    ("single", []), ("nonresident", []), ("amended", []),    # with amounts on Form 1040-X the return behind it has no mark
    ("arrival", [("f1040", "Dual Status Return"), ("f1040nr", "Dual Status Stmt")]),    # Pub. 519 (2025), p. 48
    ("departure", [("f1040nr", "Dual Status Return"), ("f1040", "Dual Status Stmt")]),
    ("amended nonresident", [("f1040nr", "Amended")]),       # Pub. 519 (2025), p. 51; Form 1040-X instructions, p. 2
    ("switched", [("f1040", "Amended")]),
])
def test_the_words_at_the_top(name, words):
    printed = PACKETS[name]
    assert "mark_top" not in codes(steps(printed))
    note = sheet("f1040", cells={"write_in": "Something else"}).cells
    bare = [s.model_copy(update={"cells": note | {k: c for k, c in s.cells.items() if "special_processing" not in k}})
            for s in printed.sheets]
    asked = steps(printed.model_copy(update={"sheets": bare})).assemble
    assert [(s.params["form"], s.params["words"]) for s in asked if s.code == "mark_top"] == words


W2_FORM, S1042, HELD, FREE = ("W-2", {"1": "68000", "2": "6800"}), "1042-S", ("1099-INT", {"1": "90", "4": "9"}), "1099-DIV"


@pytest.mark.parametrize("name, papers, front", [
    # Form 1040 instructions, p. 39: W-2 always, 1099-R (and by Topic 301 any other) and 1042-S with tax withheld.
    ("single", [W2_FORM, S1042, FREE], ["W-2 B"]),
    ("single", [W2_FORM, ("1042-S", {"7a": "12"}), HELD], ["W-2 B", "1042-S C", "1099-INT B"]),
    ("single", [FREE], []),
    # Form 1040-NR instructions, p. 23: "Attach a copy of Forms W-2, 1042-S ... to the front of Form 1040-NR".
    ("nonresident", [W2_FORM, S1042, FREE], ["W-2 B", "1042-S C"]),
    ("no wages", [S1042, HELD], ["1042-S C", "1099-INT B"]),
    ("arrival", [W2_FORM, S1042], ["W-2 B", "1042-S C"]),
])
def test_the_copies_that_go_to_the_front(name, papers, front):
    step = one(steps(with_papers(PACKETS[name], *papers)), "attach_income_forms")
    assert [f"{f['form']} {f['copy']}" for f in step.params["front"]] == front and step.needed is bool(front)
    assert (step.params["form"], step.params["not_needed"]) == (PACKETS[name].sheets[0].pack, [])
    assert step.params["if_any"] == [{"form": "W-2c", "copy": "B"}]


def test_an_amended_return_has_only_the_copies_behind_a_change():
    """Form 1040-X instructions, pp. 11-12: a Form W-2, W-2c or 1042-S "that supports changes made on this return"."""
    given = filed_returns.facts()
    computed = compute_return(given)
    for wrong, front, rest in (({"l1a": 60000, "l1z": 60000}, ["W-2"], []), ({}, [], ["W-2"])):
        first = filed_returns.filed(**{**filed_returns.as_computed(given), **wrong})
        what = AMENDED.model_copy(update={"facts": given, "computed": computed, "filed": first})
        step = one(steps(what), "attach_income_forms")
        assert [[f["form"] for f in step.params[name]] for name in ("front", "not_needed")] == [front, rest]
        assert step.needed is bool(front)


def test_what_stays_out_of_the_envelope():
    assert one(steps(SINGLE), "leave_out").params == {"what": ["correspondence"]}
    assert one(steps(AMENDED), "leave_out").params == {"what": ["first_return", "state_return", "correspondence"]}
    # Form 3520 has an address of its own: its instructions (Rev. December 2025), p. 3.
    gift = steps(SINGLE.model_copy(update={"notes": [Note(code="form_3520_due")]}))
    assert one(gift, "leave_out").params == {"what": ["form_3520", "correspondence"]}
    fbar = steps(SINGLE.model_copy(update={"notes": [Note(code="fbar_due")]}))
    assert one(fbar, "leave_out").params == {"what": ["fbar", "correspondence"]}
    assert "P.O. Box 409101, Ogden, UT 84409" in one(gift, "leave_out").citations[-1].source
    # The box "Do not write or staple in this space" is on Forms 1040 and 1040-NR, not on Form 1040-X.
    assert one(steps(ARRIVAL), "no_staples_in_corner").params == {"forms": ["f1040", "f1040nr"]}
    assert one(steps(AMENDED_NR), "no_staples_in_corner").params == {"forms": ["f1040nr"]}


# ── pay ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name, note", [
    ("single", "2025 Form 1040"), ("nonresident", "2025 Form 1040-NR"), ("arrival", "2025 Form 1040"),
    ("amended", "2025 Form 1040-X"), ("amended nonresident", "2025 Form 1040-X"),
])
def test_a_balance_by_check(name, note):
    done = steps(PACKETS[name], OWED)
    check, voucher, online = (one(done, code) for code in ("pay_by_check", "voucher", "pay_online"))
    # Form 1040-V (2025), p. 1; for Form 1040-X the page "File an amended return".
    assert check.params == {"amount": 620, "payee": "United States Treasury", "note": note} and check.needed
    assert voucher.params == {"year": 2025, "url": "https://www.irs.gov/pub/irs-prior/f1040v--2025.pdf"} and voucher.needed
    assert online.params["amount"] == 620 and not online.needed
    assert one(done, "enclose_payment").needed and one(done, "mail_to").params["with_payment"]
    assert "payment_proof" in one(done, "keep_copy").params["what"]
    # Form 1040-NR instructions, p. 23: "must be drawn on a U.S. financial institution".
    assert ("no_us_bank" in codes(done)) == ("nonresident" in name)
    assert "no_us_bank" in codes(steps(PACKETS[name], OWED, foreign=True))


def test_a_balance_paid_online_leaves_no_check():
    for what in PACKETS.values():
        done = steps(what, OWED, paid_online=True)
        assert not {"pay_by_check", "voucher", "enclose_payment"} & set(codes(done))
        assert one(done, "pay_online").needed and not one(done, "mail_to").params["with_payment"]
        assert "payment_proof" in one(done, "keep_copy").params["what"]


def test_what_a_late_payment_costs():
    # Form 1040 instructions, p. 86: 5% and 1/2 of 1% a month, 25% at most, and $525 after 60 days.
    assert one(steps(SINGLE, OWED), "late_charges").params == {
        "since": "2026-04-15", "pay_by": "2026-04-15", "file_by": "2026-04-15", "extended": "2026-10-15", "abroad": None,
        "later": [], "disaster": True, "filing_percent": 5, "payment_percent": 0.5, "most_percent": 25, "minimum": 525,
        "minimum_after_days": 60}

    def when(what, **given):
        params = one(steps(what, OWED, **given), "late_charges").params
        return [params[name] for name in ("since", "pay_by", "file_by", "extended", "abroad")]
    june, december = "2026-06-15", "2026-12-15"
    assert when(NO_WAGES) == [june, june, june, december, None]
    # Form 4868 is no more time to pay (Form 1040 instructions, p. 8); the two months abroad are, but for the interest (Pub. 54
    # (12-2025), p. 6). A nonresident has no such months.
    assert when(SINGLE, extended=True) == ["2026-04-15", "2026-04-15", "2026-10-15", None, None]
    assert when(SINGLE, extended=False, foreign=True) == ["2026-04-15"] * 3 + [None, june]
    assert when(NO_WAGES, extended=True, foreign=True) == [june, june, december, None, None]
    # April 15, 2023 was a Saturday, and April 17 Emancipation Day: interest counts from the 15th, the penalties from the 18th.
    assert when(NONRESIDENT.model_copy(update={"year": 2022}), today=date(2023, 3, 1))[:3] == ["2023-04-15", "2023-04-18", "2023-04-18"]
    for day, late in ((15, False), (16, True)):
        assert one(steps(SINGLE, OWED, today=date(2026, 4, day)), "late_charges").needed is late
    # Form 1040-X instructions, p. 3: interest from the first due date, the penalty 21 days after the bill.
    assert one(steps(AMENDED, OWED), "amended_charges").params == {
        "since": "2026-04-15", "later": [], "disaster": True, "payment_percent": 0.5, "most_percent": 25, "days": 21}
    # A disaster is a question only while nobody has answered it.
    assert not one(steps(AMENDED, OWED, disaster=False), "amended_charges").params["disaster"]
    assert [one(steps(AMENDED, OWED, today=date(2026, 4, day)), "amended_charges").needed for day in (15, 16)] == [False, True]
    assert "late_charges" not in codes(steps(AMENDED, OWED))


def test_how_a_refund_comes():
    assert codes(steps(SINGLE).pay) == ["refund_deposit"]
    none = steps(SINGLE, deposit=False).pay                    # FS-2026-02, Q5: answer in 30 days, a check after six weeks
    assert [(s.code, s.params) for s in none] == [("refund_no_account", {"days": 30, "weeks": 6})]
    for deposit in (True, False):  # Form 1040-X instructions, p. 10: a paper Form 1040-X brings a check
        assert codes(steps(AMENDED, deposit=deposit).pay) == ["refund_by_check"]
    assert codes(steps(SINGLE, EVEN).pay) == codes(steps(AMENDED, EVEN).pay) == ["nothing_to_pay"]


# ── mail ─────────────────────────────────────────────────────────────────────
TREASURY = ["Department of the Treasury", "Internal Revenue Service"]
LOUISVILLE = ["Internal Revenue Service", "P.O. Box 931000", "Louisville, KY 40293-1000"]
CHARLOTTE = ["Internal Revenue Service", "P.O. Box 1214", "Charlotte, NC 28201-1214"]
INTERNATIONAL = ([*TREASURY, "Austin, TX 73301-0215"],
                 ["Internal Revenue Service", "P.O. Box 1303", "Charlotte, NC 28201-1303"])
# Instructions for Form 1040 (2025), p. 126: without and with a check.
TABLE_1040 = {
    "AL FL GA LA MS NC SC TN TX": ("Austin, TX 73301-0002", CHARLOTTE),
    "AK CA CO HI ID KS MI MT NE NV ND OH OR SD UT WA WY": ("Ogden, UT 84201-0002", LOUISVILLE),
    "AZ AR NM OK": ("Austin, TX 73301-0002", LOUISVILLE),
    "CT DE DC IL IN IA KY ME MD MA MN MO NH NJ NY PA RI VT VA WV WI": ("Kansas City, MO 64999-0002", LOUISVILLE),
}
# Instructions for Form 1040-X (Rev. December 2025), p. 12: the same with and without a check.
TABLE_1040X = {
    "AL AR FL GA LA MS OK TX": "Austin, TX 73301-0052",
    "AK AZ CA CO HI ID IA KS MI MT NE NV NM ND OH OR SD UT WA WY": "Ogden, UT 84201-0052",
    "CT DE DC IL IN KY ME MD MA MN MO NH NJ NY NC PA RI SC TN VT VA WV WI": "Kansas City, MO 64999-0052",
}
STATES = " ".join(TABLE_1040).split()


def test_the_address_of_every_state():
    assert len(set(STATES)) == 51 and sorted(STATES) == sorted(" ".join(TABLE_1040X).split())
    for states, (city, box) in TABLE_1040.items():
        for state in states.split():
            assert address(SINGLE, state=state) == address(SINGLE, OWED, state=state, paid_online=True) == [*TREASURY, city]
            assert address(SINGLE, OWED, state=state) == box, state
    for states, city in TABLE_1040X.items():
        for state in states.split():
            assert address(AMENDED, state=state) == address(AMENDED, OWED, state=state) == [*TREASURY, city], state
    for spelled in ("ny", " New York ", "new york"):
        assert address(SINGLE, state=spelled)[-1] == "Kansas City, MO 64999-0002"


def test_the_address_of_everybody_else():
    # Form 1040 instructions, p. 126, last row: a foreign country, a U.S. territory, an APO or FPO address, Form 2555, a
    # dual-status alien. Form 1040-NR instructions, pp. 12-13: Form 1040-NR and a dual-status year, wherever one lives.
    earned_abroad = packet(sheet("f1040", "return", W2), sheet("f2555", "attachment"))
    for what, where in ((SINGLE, dict(foreign=True, state=None)), (SINGLE, dict(foreign=True)), (SINGLE, dict(state=" pr ")),
                        (SINGLE, dict(state="ae")), (earned_abroad, {}), (ARRIVAL, {}), (DEPARTURE, {}), (NONRESIDENT, {}),
                        (NONRESIDENT, dict(foreign=True, state=None))):
        for outcome, expected in zip((REFUND, OWED), INTERNATIONAL):
            assert [line for line in address(what, outcome, **where) if line != "U.S.A."] == expected, where
    # Form 1040-X instructions, p. 12: the same people, and "with Form 1040-NR"; one address.
    dual = packet(AMENDED_NR.sheets[0], *DEPARTURE.sheets)
    for what, where in ((AMENDED, dict(foreign=True)), (AMENDED, dict(state="GU")), (AMENDED_NR, {}), (dual, {})):
        assert address(what, **where) == address(what, OWED, **where) == INTERNATIONAL[0]
    assert address(SWITCHED)[-1] == "Kansas City, MO 64999-0052"  # a Form 1040 now lies behind it


def test_an_address_the_tables_do_not_give():
    for what in (SINGLE, AMENDED):
        for state in (None, "", "Narnia"):
            done = steps(what, state=state)
            look = one(done, "look_up_address")
            assert look.needed and look.params == {"why": "state", "url": (
                "https://www.irs.gov/filing/where-to-file-paper-tax-returns-with-or-without-a-payment")}
            assert not {"mail_to", "private_delivery"} & set(codes(done))
    # Pub. 570: who lives in a territory all year may have to file there, not with the IRS.
    look = one(steps(SINGLE, state="PR"), "look_up_address")
    assert look.params["why"] == "territory" and not look.needed
    assert "look_up_address" not in codes(steps(SINGLE, state="AE"))
    assert "look_up_address" not in codes(steps(SINGLE)) + codes(steps(NONRESIDENT, state=None))


def test_the_address_is_that_of_the_year_of_mailing(monkeypatch):
    # Form 1040 instructions, p. 83: "if you are filing a 2022 return in 2026 use the address at the end of these
    # instructions". The 2024 table sends a payment from California to Cincinnati, the 2025 one to Louisville.
    back_filed = packet(sheet("f1040", "return", W2), year=2024)
    for year, city in ((2025, "Cincinnati, OH 45280-2501"), (2026, "Louisville, KY 40293-1000")):
        found = one(steps(back_filed, OWED, state="CA", today=date(year, 5, 1)), "mail_to").params
        assert (found["address"][-1], found["mailed_in"]) == (city, year)
    # P. 8: "The address for returns filed after 2026 may be different. See IRS.gov/Form1040 for any updates."
    for today in (date(2025, 12, 31), date(2026, 12, 31)):  # nobody files before the year is over
        assert one(steps(SINGLE, today=today), "mail_to").params["mailed_in"] == 2026
    for lacks in (dict(provisional=Provisional(status="planning_only", authored="2026-12-22")), dict(mailing_addresses=None),
                  dict(deadlines=None)):
        table = engine.law(2025).model_copy(update={"tax_year": 2026, **lacks})
        monkeypatch.setattr(module, "law", lambda year: table if year == 2026 else engine.law(year))
        for what, page in ((SINGLE, "Form1040"), (NONRESIDENT, "Form1040NR")):
            for today in (date(2027, 1, 1), date(2040, 1, 1)):  # a table that is no final one, and none at all
                done = steps(what, today=today)
                assert one(done, "look_up_address").params == {"why": "later_year", "url": f"https://www.irs.gov/{page}"}
                assert "mail_to" not in codes(done)
    # The instructions for Form 1040-X are for no year, and name none.
    assert one(steps(AMENDED, today=date(2027, 1, 1)), "mail_to").params["mailed_in"] is None


def test_who_may_carry_it():
    # Form 1040 instructions, p. 9: "Only the U.S. Postal Service can deliver to P.O. boxes."
    by_check = steps(SINGLE, OWED)
    assert one(by_check, "mail_to").params["post_only"] and "private_delivery" not in codes(by_check)
    for state, center in (("NY", "Kansas City"), ("TX", "Austin"), ("CA", "Ogden")):
        for what in (SINGLE, AMENDED):
            done = steps(what, state=state)
            assert not one(done, "mail_to").params["post_only"]
            assert one(done, "private_delivery").params["center"] == center and not one(done, "private_delivery").needed
    # "Using private delivery service may delay payment processing" (Pay by check or money order).
    assert "private_delivery" not in codes(steps(AMENDED, OWED))
    assert one(steps(SINGLE, foreign=True), "proof_of_mailing").params == {"foreign": True}


def test_an_amended_return_goes_alone_and_not_too_soon():
    done = steps(AMENDED, today=LATE)
    assert one(done, "envelope").params == {"amended": True} and one(done, "state_return").params["amended"] is True
    # Tax Tip 2023-47: who expects a refund waits until the first return is processed. Who owes does not.
    assert codes(done.mail)[0] == "wait_for_first_refund"
    assert "wait_for_first_refund" not in codes(steps(AMENDED, OWED)) + codes(steps(SINGLE))
    assert one(steps(SINGLE), "envelope").params == {"amended": False}
    w7 = one(done, "with_form_w7")  # Instructions for Form W-7, Where To Apply
    assert w7.params["address"] == ["Internal Revenue Service", "ITIN Operation", "P.O. Box 149342", "Austin, TX 78714-9342"]
    assert not w7.needed


@pytest.mark.parametrize("name, today, code, value", [
    ("single", SEASON, "efile_possible", "f1040"), ("nonresident", SEASON, "efile_possible", "f1040nr"),
    ("amended", SEASON, "efile_possible", "f1040x"),
    ("arrival", SEASON, "paper_only", "dual_status"),        # Pub. 519 (2025), p. 48: "cannot e-file ... for tax year 2025"
    ("departure", SEASON, "paper_only", "dual_status"),
    # Pub. 1345, p. 6: due "in the current year and two previous years". A 2025 return was due in 2026.
    ("single", date(2028, 6, 1), "efile_possible", "f1040"), ("single", date(2029, 2, 1), "paper_only", "too_old"),
    ("amended", date(2028, 6, 1), "efile_possible", "f1040x"), ("amended", date(2029, 2, 1), "paper_only", "too_old"),
])
def test_other_software_may_file_it(name, today, code, value):
    done = steps(PACKETS[name], today=today)
    assert list(one(done, code).params.values()) == [value] and not one(done, code).needed  # said, and nothing to do
    assert {"efile_possible", "paper_only"} & set(codes(done)) == {code}


# ── keep ─────────────────────────────────────────────────────────────────────
def test_what_to_keep_and_to_follow():
    # Form 1040 instructions, p. 82: three years from filing, two from paying; p. 62: four weeks after mailing.
    assert one(steps(SINGLE), "keep_copy").params == {
        "what": ["return", "documents", "mailing_receipt"], "years": 3, "years_from_payment": 2}
    follow = one(steps(SINGLE), "follow_refund").params
    assert follow == {"weeks": 4, "most_months": None, "url": "https://www.irs.gov/refunds"}
    # Form 1040-NR instructions, p. 23: up to 6 months for tax withheld on Form 1042-S, 8805 or 8288-A.
    assert one(steps(NONRESIDENT), "follow_refund").params["most_months"] is None
    for line in ("25e", "25f", "25g"):
        held = packet(sheet("f1040nr", "return", W2 | {line: 600}))
        follow = one(steps(held), "follow_refund")
        assert follow.params["most_months"] == 6
        assert [c.source.partition(", p. ")[0] for c in follow.citations] == [
            "Instructions for Form 1040 (2025), Refund", "Instructions for Form 1040-NR (2025), Lines 35a Through 35e"]
    assert codes(steps(SINGLE, OWED).keep) == ["keep_copy"]
    # Form 1040-X instructions, p. 5.
    assert one(steps(AMENDED, OWED), "follow_amendment").params == {
        "weeks": 3, "usual_weeks": [8, 12], "most_weeks": 16, "url": "https://www.irs.gov/filing/wheres-my-amended-return"}


# ── the last days ────────────────────────────────────────────────────────────
def days(done):
    return {s.code: s.params["date"] for s in done.dates}


@pytest.mark.parametrize("day, passed", [(14, False), (15, False), (16, True)])
def test_the_due_date_counts_to_its_end(day, passed):
    done = steps(SINGLE, OWED, today=date(2026, 4, day))
    more = {"abroad": "2026-06-15", "extension": "2026-10-15", "disaster": None}   # what would make it later
    assert one(done, "return_due").params == {"date": "2026-04-15", "passed": False, "unsure": passed, "no_wages": False,
                                              "later": [{"why": why, "until": until} for why, until in more.items()]}
    assert ("notice_address" in codes(done)) is passed  # a past due return may answer a letter, an amended one at any time
    assert "notice_address" in codes(steps(AMENDED, today=date(2026, 4, day)))


def test_the_due_date_alone_is_that_of_the_steps():
    # April 15, and June 15 for a nonresident without wages (Instructions for Form 1040-NR, p. 12).
    for what, day in ((SINGLE, date(2026, 4, 15)), (NONRESIDENT, date(2026, 4, 15)), (NO_WAGES, date(2026, 6, 15))):
        whose = ReturnFacts(year=2025, form="1040", filing_status="single", residency=person(what).residency)
        given = what.model_copy(update={"facts": whose})
        assert [(d.code, d.date, d.passed or d.unsure) for d in (return_due(given, today) for today in (day, LATE))] == [
            ("return_due", day, False), ("return_due", day, True)]
    # An estimate has no steps, but its day all the same.
    assert return_due(packet(sheet("f1040", "return", W2), goal="estimate"), SEASON).date == date(2026, 4, 15)


@pytest.mark.parametrize("name, given, expected", [
    # Form 1040 instructions, p. 8. April 15, 2029 is a Sunday and April 16 Emancipation Day in DC.
    ("single", {}, dict(return_due="2026-04-15", extended_due="2026-10-15", refund_claim="2029-04-17")),
    ("single", dict(extended=False), dict(return_due="2026-04-15", refund_claim="2029-04-17")),
    ("single", dict(extended=True), dict(return_due="2026-04-15", extended_due="2026-10-15", refund_claim="2029-10-15")),
    ("arrival", {}, dict(return_due="2026-04-15", extended_due="2026-10-15", refund_claim="2029-04-17")),
    # Pub. 519 (2025), p. 50: June 15 without wages subject to withholding, extended to December 15; 16 months more for
    # deductions.
    ("nonresident", {}, dict(return_due="2026-04-15", extended_due="2026-10-15", deductions_last_day="2027-08-15",
                             refund_claim="2029-04-17")),
    ("no wages", {}, dict(return_due="2026-06-15", extended_due="2026-12-15", deductions_last_day="2027-10-15",
                          refund_claim="2029-06-15")),
    # Pub. 54, p. 6: for citizens and residents who live abroad. Nobody else.
    ("single", dict(foreign=True), dict(return_due="2026-04-15", extended_due="2026-10-15", abroad_extension="2026-06-15",
                                        refund_claim="2029-04-17")),
    ("nonresident", dict(foreign=True, extended=False), dict(return_due="2026-04-15", deductions_last_day="2027-08-15",
                                                             refund_claim="2029-04-17")),
])
def test_the_days_of_a_first_return(name, given, expected):
    owed = {code: day for code, day in expected.items() if code != "refund_claim"}
    assert days(steps(PACKETS[name], OWED, **given)) == owed
    # Who owes nothing loses nothing by being late, and has no need of Form 4868 (Form 1040 instructions, p. 86).
    if not given.get("extended"):
        expected.pop("extended_due", None)
    assert days(steps(PACKETS[name], **given)) == expected
    assert days(steps(PACKETS[name], EVEN, **given)) == {code: day for code, day in expected.items() if code != "refund_claim"}


@pytest.mark.parametrize("year, due, extended_due, deductions, refund, refund_if_extended", [
    # June 15, 2024 was a Saturday, December 15, 2024 and June 15, 2025 Sundays. Pub. 519 (2024), p. 52: "If your regular due
    # date is June 16, 2025, this will extend the due date to December 15, 2025". Rev. Rul. 2003-41, situation 2: the days
    # that a weekend added to a due date are not added to the three years.
    (2023, "2024-06-17", "2024-12-16", "2025-10-15", "2027-06-15", "2027-12-15"),
    (2024, "2025-06-16", "2025-12-15", "2026-10-15", "2028-06-15", "2028-12-15"),
    (2025, "2026-06-15", "2026-12-15", "2027-10-15", "2029-06-15", "2029-12-17"),  # December 15, 2029 is a Saturday
])
def test_a_weekend_moves_a_day_but_not_the_count(year, due, extended_due, deductions, refund, refund_if_extended):
    late = NO_WAGES.model_copy(update={"year": year})
    for extended, last in ((None, refund), (True, refund_if_extended)):
        done = steps(late, extended=extended, today=LATE)
        asked = dict(extended_due=extended_due) if extended else {}     # nobody can ask for it any more
        assert days(done) == dict(return_due=due, deductions_last_day=deductions, refund_claim=last) | asked
        assert one(done, "refund_claim").params["counted_from"][5:] == ("12-15" if extended else "06-15")
    unknown = AMENDED_NR.model_copy(update={"year": year, "sheets": [AMENDED_NR.sheets[0], *NO_WAGES.sheets]})
    assert days(steps(unknown, today=LATE)) == {"refund_claim": refund}


def test_the_sixteen_months_of_a_corrected_form_1040nr():
    """Pub. 519 (2025), p. 50. Only in place of a Form 1040: whoever had filed a Form 1040-NR in time has met it. Without wages
    too, because no text says that the day in June holds for a return on Form 1040."""
    for sheets, day in ((AMENDED_NR.sheets, "2027-08-15"), ([AMENDED_NR.sheets[0], *NO_WAGES.sheets], "2027-08-15")):
        for form, outcome in product(("1040", "1040-NR"), (REFUND, OWED)):
            step = next((s for s in steps(corrected(form, sheets), outcome).dates if s.code == "deductions_day_corrected"), None)
            assert (step and (step.params["date"], step.needed)) == ((day, False) if form == "1040" else None)


def test_the_wages_of_either_part_of_a_split_year_count():
    # The wages came before the person left, so they stand on the statement, and the return was due in April.
    for before, due in (({}, "2026-06-15"), ({"1a": 900}, "2026-04-15"), ({"25a": 90}, "2026-04-15")):
        left = packet(sheet("f1040nr", "return", {"25g": 600}), sheet("f1040", "statement", before))
        assert days(steps(left))["return_due"] == due


def test_a_first_year_choice_that_comes_late():
    """Pub. 519 (2025), p. 11: "You must file Form 1040 or 1040-SR for the current year by the due date (including extensions) for
    filing your return", else "you will be treated as a nonresident alien for all of" it."""
    given = ARRIVAL.model_copy(update={"statements": [CHOICE]})

    def late(day, what=given, **history):
        found = [s.params for s in steps(what, today=day, **history).dates if s.code == "first_year_choice_late"]
        return found[0] if found else None
    april, may, december = date(2026, 4, 15), date(2026, 5, 20), date(2026, 12, 24)
    assert late(april) is None and late(december, ARRIVAL) is None
    assert late(may) == {"due": "2026-04-15", "sure": False, "extended": "2026-10-15"}        # an extension that nobody has told of
    assert late(may, extended=True) is None and late(date(2026, 10, 16), extended=True, disaster=False)["due"] == "2026-10-15"
    assert late(may, extended=False, abroad=False, disaster=False) == {"due": "2026-04-15", "sure": True, "extended": None}
    # What the calculator was told of Form 4868 counts too.
    assert late(may, with_papers(given, extension="none"), abroad=False, disaster=False)["sure"]
    assert late(may, with_papers(given, extension="$90 with Form 4868", extension_paid=90)) is None
    # Whoever makes the choice has to be in time, refund or not: the offer of more time stands.
    assert "extended_due" in codes(steps(given)) and "extended_due" not in codes(steps(ARRIVAL))


def test_what_the_days_say_beside_the_date():
    done = steps(SINGLE, foreign=True)
    asked = one(steps(SINGLE, OWED, foreign=True), "extended_due").params
    assert [asked[name] for name in ("date", "passed", "unsure", "ask_by")] == ["2026-10-15", False, False, "2026-04-15"]
    assert one(done, "abroad_extension").params == {"date": "2026-06-15", "extended": "2026-10-15"}
    # 26 CFR 1.6081-5 and Form 4868 are more time to file, so the tax stays in reach for as much longer: IRC 6511(b)(2)(A).
    assert one(done, "refund_claim").params == {
        "date": "2029-04-17", "passed": False, "unsure": False, "counted_from": "2026-04-15", "if_on_time": False, "weekend": True,
        "later": [{"why": "abroad", "until": "2029-06-15"}, {"why": "extension", "until": "2029-10-15"},
                  {"why": "disaster", "until": None}]}
    # Afterwards they are no offers any more, but may have been taken.
    for today, left in ((date(2026, 6, 15), ["abroad", "extension", "disaster"]), (date(2026, 6, 16), ["extension", "form_2350", "disaster"]),
                        (date(2026, 10, 16), ["abroad_letter", "form_2350", "disaster"]), (date(2026, 12, 16), ["form_2350", "disaster"])):
        done = steps(SINGLE, foreign=True, today=today)
        due = one(done, "return_due").params
        assert ([item["why"] for item in due["later"]], due["passed"], due["unsure"]) == (left, False, True)
        assert set(codes(done.dates)) == {"return_due", "refund_claim"} | ({"abroad_extension"} if today.day == 15 else set())
    assert [one(steps(SINGLE, OWED, extended=e), "extended_due").needed for e in (None, True)] == [False, True]
    for what, no_wages in ((NO_WAGES, True), (NONRESIDENT, False), (ARRIVAL, False)):
        assert one(steps(what), "return_due").params["no_wages"] is no_wages


@pytest.mark.parametrize("filed_on, extended, expected", [
    # Form 1040-X instructions, p. 3: a return sent early counts from the due date, one sent under an extension from its day.
    (date(2026, 3, 1), None, [("refund_claim", "2029-04-17", "2026-04-15", False)]),
    (date(2026, 7, 1), True, [("refund_claim", "2029-07-02", "2026-07-01", False)]),  # July 1, 2029 is a Sunday
    # Late: three years from that day, but tax withheld counts as paid on April 15 (IRC 6511(b)(2)(A), 6513(b)).
    (date(2026, 8, 3), False, [("refund_claim", "2029-08-03", "2026-08-03", False),
                               ("refund_claim_prepaid", "2029-04-15")]),
    (date(2026, 8, 3), None, [("refund_claim", "2029-08-03", "2026-08-03", False),
                              ("refund_claim_prepaid", "2029-04-15")]),
    # Nobody said when, or a day that cannot be: the last day if it was on time.
    (None, None, [("refund_claim", "2029-04-17", "2026-04-15", True)]),
    (None, True, [("refund_claim", "2029-04-17", "2026-04-15", True)]),
    (date(2025, 12, 31), None, [("refund_claim", "2029-04-17", "2026-04-15", True)]),
    (date(2026, 12, 23), None, [("refund_claim", "2029-04-17", "2026-04-15", True)]),
])
def test_the_last_day_of_a_claim(filed_on, extended, expected):
    done = steps(AMENDED, filed_on=filed_on, extended=extended, today=LATE)
    said = [[s.params[name] for name in ("date", "counted_from", "if_on_time") if name in s.params] for s in done.dates]
    assert [(s.code, *params) for s, params in zip(done.dates, said, strict=True)] == expected
    assert not any(s.params["passed"] for s in done.dates)
    for outcome in (OWED, EVEN):  # nothing to claim; what is owed has no last day, only interest
        assert steps(AMENDED, outcome, filed_on=filed_on, extended=extended, today=LATE).dates == []


def test_a_claim_after_the_day_has_passed():
    for today, passed in ((date(2029, 4, 17), False), (date(2029, 4, 18), True)):
        for what in (SINGLE, AMENDED):
            said = one(steps(what, extended=False, abroad=False, disaster=False, today=today), "refund_claim").params
            assert (said["passed"], said["unsure"]) == (passed, False)
    # Nobody said whether there was more time: over for some only.
    said = one(steps(SINGLE, today=date(2029, 4, 18)), "refund_claim").params
    assert (said["passed"], said["unsure"]) == (False, True) and "extension" in [item["why"] for item in said["later"]]
    # Tax paid later opens two years of its own, for that amount: June 1, 2030 is a Saturday.
    paid = (TaxPayment(kind="with_return", amount=300, paid_on=date(2026, 4, 15)),
            TaxPayment(kind="after_filing", amount=200, paid_on=date(2028, 6, 1)))
    later = one(steps(AMENDED, filed_on=date(2026, 4, 1), payments=paid, today=date(2029, 5, 1)), "refund_claim_payment")
    assert later.params == {"date": "2030-06-03", "passed": False, "unsure": False, "later": [], "counted_from": "2028-06-01", "amount": 200}
    assert not later.needed


# ── one calendar for the checkup and the steps ───────────────────────────────
def said(d):
    """A day of the checkup as a step has it."""
    later = [{"why": x.why, "until": x.until and x.until.isoformat()} for x in d.later]
    return {"date": d.date.isoformat(), "passed": d.passed, "unsure": d.unsure, "later": later}


def of_step(step, today):
    """A step's own, and what the checkup says: the steps leave out what would be over as well."""
    assert all(item["until"] is None or item["until"] >= today.isoformat() for item in step.params["later"]), step
    return {name: step.params[name] for name in ("date", "passed", "unsure", "later")}


def still_ahead(day, today):
    return day | {"later": [item for item in day["later"] if item["until"] is None or item["until"] >= today.isoformat()]}


BY_DAYS, GREEN_CARD = {"is_lawful_permanent_resident": False}, {"is_lawful_permanent_resident": True}
CITIZEN = Residency(status="resident", citizen=True)
IMMIGRANT, RESIDENT = (Residency(status="resident", result=result) for result in (GREEN_CARD, BY_DAYS))
SPLIT, AWAY = (Residency(status=status, result=BY_DAYS) for status in ("dual_status", "nonresident"))
WAGES, NONE, ON_1099 = {"1a": 100}, {"1a": 0, "25a": 0}, {"1a": 0, "25a": 0, "25b": 60}
SPOUSE = dict(status="mfj", spouse="resident")
# residency, the form that was sent, its lines, and more about a couple
PEOPLE = {
    "citizen": (CITIZEN, "1040", WAGES, {}), "citizen, no wages": (CITIZEN, "1040", NONE, {}),
    "green card": (IMMIGRANT, "1040", WAGES, {}), "H-1B": (RESIDENT, "1040", WAGES, {}),
    "came during the year": (SPLIT, "1040", WAGES, {}),
    "F-1 with wages": (AWAY, "1040-NR", WAGES, {}), "F-1, scholarship only": (AWAY, "1040-NR", NONE, {}),
    "F-1, a bank withheld": (AWAY, "1040-NR", ON_1099, {}),
    "couple, H-1B": (RESIDENT, "1040", WAGES, SPOUSE), "couple, one a citizen": (RESIDENT, "1040", WAGES, SPOUSE | {"spouse_us_person": True}),
    "F-1 on the wrong form": (AWAY, "1040", WAGES, {}), "F-1 on the wrong form, no wages": (AWAY, "1040", NONE, {}),
    "H-1B on the wrong form": (RESIDENT, "1040-NR", NONE, {}), "residency open": (None, "1040-NR", ON_1099, {}),
    "residency open, wages": (None, "1040", WAGES, {}),
}
RIGHT = [name for name, (who, form, _, _) in PEOPLE.items() if who and (form == "1040-NR") == (who.status == "nonresident")]
SENT = [date(2026, 3, 10), date(2026, 4, 15), date(2026, 4, 16), date(2026, 5, 20), date(2026, 6, 15), date(2026, 6, 16), date(2026, 8, 3),
        date(2026, 10, 15), date(2026, 10, 16), date(2026, 12, 15), date(2026, 12, 21)]
TIME = [dict(extended=e, abroad=a, disaster=d, disaster_until=date(2026, 11, 2) if d else None)
        for e, a, d in product((None, False, True), (None, False, True), (None, False, True))]


def sent_by(name, **more):
    who, form, lines, couple = PEOPLE[name]
    couple = dict(couple)
    first = filed_returns.filed(status=couple.pop("status", "single"), form=form, **{f"l{line}": n for line, n in ({"24": 30} | lines).items()})
    return first, CheckupFacts(year=2025, residency=who, **couple, **more)


@pytest.fixture
def owing(monkeypatch):
    """The checkup names the day of the interest only for a return that it has worked again. Here always."""
    those = home._that_concern
    monkeypatch.setattr(home, "_that_concern", lambda dates, history, claim, unpaid: those(dates, history, claim, unpaid=True))


@pytest.mark.parametrize("name", PEOPLE)
def test_an_amended_return_has_the_days_of_the_checkup(name, owing):
    """Whatever was answered, whenever it was sent, and whichever form is right: each day, whether it is over, and what would make
    it later."""
    first, facts = sent_by(name)
    paid = [TaxPayment(kind="after_filing", amount=90, paid_on=date(2026, 12, 22))]
    behind = AMENDED_NR if facts.residency and facts.residency.status == "nonresident" else AMENDED
    given, seen = behind.model_copy(update={"filed": first}), set()
    for n, (time, on) in enumerate(product(TIME, SENT)):    # each day of sending meets each of the three
        today = (LATE, date(2029, 4, 16), date(2029, 11, 20))[n % 3]
        history = FilingHistory(filed_on=on, payments=paid, **time)
        there = {(d.code, d.date.isoformat()): d for d in filed_returns.run(first, facts, history, today=today).deadlines}
        claim = steps(given, facts=facts, today=today, **history.model_dump())
        mine = {(s.code, s.params["date"]): of_step(s, today) for s in claim.dates if s.code.startswith("refund_claim")}
        assert mine == {key: still_ahead(said(d), today) for key, d in there.items() if key[0].startswith("refund_claim")}, (on, time)
        (interest,) = [d for (code, _), d in there.items() if code == "interest_from"]
        owed = one(steps(given, OWED, facts=facts, today=today, **history.model_dump()), "amended_charges").params
        assert (owed["since"], owed["later"], owed["disaster"]) == (
            interest.date.isoformat(), said(interest)["later"], "disaster" in interest.params)
        seen |= {code for code, _ in mine}
    assert seen >= {"refund_claim", "refund_claim_prepaid"}


@pytest.mark.parametrize("name", RIGHT)
def test_a_first_return_has_the_days_that_the_checkup_gives_once_it_was_sent_today(name, owing):
    first, facts = sent_by(name)
    form = "f1040nr" if first.form == "1040-NR" else "f1040"
    box = {f"filing_status.{first.filing_status}": True}
    what = packet(sheet(form, "return", PEOPLE[name][2] | box), signers=ME)
    for today, time in product(SENT, TIME):
        done = steps(what, OWED, facts=facts, today=today, **time)
        there = {d.code: d for d in filed_returns.run(first, facts, FilingHistory(filed_on=today, **time), today=today).deadlines}
        mine = {s.code: s for s in done.dates}
        code = "extended_due" if time["extended"] else "return_due"
        if in_time := there.get("filed_on_time"):
            assert mine[code].params["date"] == in_time.date.isoformat() and not (mine[code].params["passed"] or mine[code].params["unsure"])
        else:
            assert of_step(mine[code], today) == still_ahead(said(there[code]), today), (today, time)
        charges = one(done, "late_charges").params
        assert (charges["since"], charges["later"]) == (there["interest_from"].date.isoformat(), said(there["interest_from"])["later"])
        assert charges["file_by"] == (in_time or there[code]).date.isoformat()

        # The refund: what was withheld is in reach as long as for somebody who sent it today and claims it later. At the end
        # of the three years the next working day counts for a first return (IRM 25.6.1.8.5).
        claim = {s.code: s.params for s in steps(what, facts=facts, today=today, **time).dates if s.code.startswith("refund_claim")}
        if not in_time and "refund_claim_prepaid" in there:
            theirs = there["refund_claim_prepaid"]
            assert claim["refund_claim"]["date"] == _weekday(theirs.date).isoformat()
            assert not claim["refund_claim"]["passed"] and not theirs.passed
        assert ("refund_claim_1099" in claim) == (PEOPLE[name][2] is ON_1099)
        if "refund_claim_1099" in claim:    # April 15, or October 15 with Form 4868, and not that of a claim made later
            assert claim["refund_claim_1099"]["date"] == ("2029-10-15" if time["extended"] else "2029-04-17") or time["disaster"]
        if "refund_claim_1099" in claim and "refund_claim_1099" in there and not in_time:
            assert claim["refund_claim_1099"]["date"] == _weekday(there["refund_claim_1099"].date).isoformat()


def _weekday(day):
    """In 2029: April 16 is Emancipation Day and September 3 Labor Day."""
    while day.weekday() > 4 or day in (date(2029, 4, 16), date(2029, 9, 3)):
        day += timedelta(days=1)
    return day


# ── the same facts as file_and_pay ───────────────────────────────────────────
DUAL = dict(dual_status=True, dual_status_prepared_by="dual_status_return")
MANIFESTS = {
    "single": dict(form="1040"),
    "joint": dict(form="1040", filing_jointly=True),
    "nonresident": dict(form="1040-NR", attached_forms=["8843"]),
    "no wages": dict(form="1040-NR", attached_forms=["8843"]),
    "arrival": dict(form="1040", attached_forms=["1040-NR"], **DUAL),
    "departure": dict(form="1040-NR", attached_forms=["1040", "8843"], **DUAL),
    "amended": dict(form="1040-X", attached_forms=["1040"]),
    "amended joint": dict(form="1040-X", attached_forms=["1040"], filing_jointly=True),
    "amended nonresident": dict(form="1040-X", attached_forms=["1040-NR", "8843"], original_form="1040-NR"),
    "switched": dict(form="1040-X", attached_forms=["1040"], original_form="1040-NR", filing_jointly=True),
}


@pytest.fixture
def told(monkeypatch):
    """What ``file_and_pay`` says about one item, each file of knowledge read once."""
    home = sys.modules[file_and_pay.__module__]  # the package has the function under the module's name
    monkeypatch.setattr(home, "load_knowledge", lambda area, year, folder=None: engine.law(year))
    return lambda **item: file_and_pay([FilingManifestItem(tax_year=2025, **item)], today=SEASON).returns[0]


@pytest.fixture(params=[(name, *case) for name in MANIFESTS for case in (
    (REFUND, False), (OWED, False), (OWED, True), (EVEN, False))], ids=lambda p: f"{p[0]}-{p[1].kind}-{p[2]}")
def both(request, told):
    name, outcome, online = request.param
    theirs = told(bottom_line={"refund": 385, "owed": -620, "even": 0}[outcome.kind], state="NY", paid_online=online,
                  direct_deposit=True, **MANIFESTS[name])
    return name, outcome, online, steps(PACKETS[name], outcome, paid_online=online), theirs


def test_every_state_as_in_file_and_pay(told):
    for state, (outcome, line) in product(STATES, ((REFUND, 385), (OWED, -620))):
        for name in ("single", "amended"):
            theirs = told(bottom_line=line, state=state, **MANIFESTS[name])
            assert ", ".join(address(PACKETS[name], outcome, state=state)) == theirs.mailing_address


def test_the_same_envelope(both):
    _, _, _, done, theirs = both
    to, mail = one(done, "mail_to").params, " ".join(theirs.mail)
    assert ", ".join(to["address"]) == theirs.mailing_address and to["post_only"] == ("This is a P.O. Box address" in mail)
    assert "one envelope per" in mail and "envelope" in codes(done)
    assert "ask for a postmark" in mail and "proof_of_mailing" in codes(done)


def test_the_same_signatures(both):
    _, _, _, done, theirs = both
    sign, people = " ".join(theirs.sign), one(done, "sign_by_hand").params["people"]
    assert (people == BOTH) == ("BOTH spouses must sign" in sign or "your spouse must also sign" in sign)
    unsigned = {_pack(form, 2025).form for s in done.sign if s.code == "leave_unsigned" for form in s.params["forms"]}
    assert unsigned == set(re.findall(r"Form (\S+) is attached to this (?:amended )?return\W+do NOT sign it", sign))


def test_the_same_payment(both):
    name, outcome, online, done, theirs = both
    payment, assemble, amended = " ".join(theirs.payment), " ".join(theirs.assemble), name in FORM_X
    payee = re.search(r'payable to "([^"]+)"', payment)
    assert (payee is not None) == ("pay_by_check" in codes(done)) == (outcome is OWED and not online)
    assert ("enclose_payment" in codes(done)) == ("check on top" in assemble or "loose in the envelope" in assemble)
    if payee:
        check = one(done, "pay_by_check").params
        # Their short name for Form 1040-X is as official as the long one: "Pay by check or money order".
        assert check["payee"] == payee[1].replace("U.S.", "United States")
        assert check["note"] == re.search(r'"(\d{4} Form [^"]+)"', payment)[1]
        # They name no voucher for Form 1040-X. The IRS does: "File an amended return" (updated 2026-11-02).
        assert ("Form 1040-V" in assemble) != amended and "voucher" in codes(done)
    if amended and outcome is OWED:
        charges = one(done, "amended_charges").params
        assert f"original due date ({charges['since']})" in payment
        assert online or f"within {charges['days']} calendar days" in payment
    assert ("refund_by_check" in codes(done)) == ("The refund comes by check" in payment)


def test_the_same_papers(both):
    name, _, _, done, theirs = both
    assemble, papers = " ".join(theirs.assemble), one(done, "attach_income_forms").params
    front = {f["form"] for f in one(steps(with_papers(PACKETS[name], W2_FORM, S1042, HELD)), "attach_income_forms").params["front"]}
    assert "W-2" in assemble and "1099" in assemble and papers["if_any"] == [{"form": "W-2c", "copy": "B"}]
    assert front >= {"W-2", "1099-INT"} or name in FORM_X
    # They leave it out for Form 1040-X. The rule is for every form: Pub. 1167, 6.2.6.
    assert "print_one_side" in codes(done) and ("single-sided" in assemble) == (name not in FORM_X)
    # For the statement of an arrival they do not name Form 1042-S.
    assert ("1042-S" in assemble) == ("1042-S" in front) or name == "arrival" or name in FORM_X
    on_top, out = one(done, "stack").params["sheets"][0], one(done, "leave_out").params["what"]
    assert (on_top == "f1040x") == ("Behind the Form 1040-X put" in assemble) == (name in FORM_X)
    assert ("first_return" in out) == ("Don't attach a copy of your original return" in assemble)
    words = {cell.value for s in PACKETS[name].sheets for cell in s.cells.values() if cell.kind == "text"}
    for label in ("Dual Status Return", "Dual Status Stmt", "Amended"):  # printed on these packets already
        assert (label in words) == bool(re.search(f"[\"'“]{label}[.\"'”]", assemble)), label


def test_the_same_days_and_records(both):
    name, outcome, _, done, theirs = both
    last, records, mine = " ".join(theirs.deadlines), " ".join(theirs.records), days(done)
    if name not in FORM_X:
        assert mine["return_due"] in last
        assert "Form 4868" in last and ("extended_due" in mine) == (outcome is OWED)
    if outcome is REFUND:  # theirs is reckoned from April 15 for a June return too
        assert "2029-04-17" in last and mine["refund_claim"] == ("2029-06-15" if name == "no wages" else "2029-04-17")
    assert "at least 3 years" in records and one(done, "keep_copy").params["years"] == 3
    weeks = re.search(r"up to (\d+) weeks from the date.*allow (\d+) to (\d+) weeks.*up to (\d+) weeks", records)
    assert (weeks is not None) == ("follow_amendment" in codes(done)) == (name in FORM_X)
    if weeks:
        follow = one(done, "follow_amendment").params
        assert [follow["weeks"], *follow["usual_weeks"], follow["most_weeks"]] == [int(n) for n in weeks.groups()]


# ── returns that were worked ─────────────────────────────────────────────────
@pytest.mark.parametrize("id_, form, people, due, amount, last_line", [
    ("rw01_single_68000", "f1040", ME, "2026-04-15", 385, "Kansas City, MO 64999-0002"),
    ("rc01_joint_interest_below_threshold", "f1040", BOTH, "2026-04-15", -620, "Louisville, KY 40293-1000"),
    ("nw04_married_nonresident", "f1040nr", ME, "2026-04-15", 841, "Austin, TX 73301-0215"),
    ("ni02_dividends_treaty_no_withholding", "f1040nr", ME, "2026-06-15", -64, "Charlotte, NC 28201-1303"),
    ("ni03_1042s_over_withheld", "f1040nr", ME, "2026-06-15", 400, "Austin, TX 73301-0215"),
    ("ds04_arrival_w2_only", "f1040", ME, "2026-04-15", -1266, "Charlotte, NC 28201-1303"),
])
def test_a_worked_return(id_, form, people, due, amount, last_line, tmp_path):
    """The packet is the real one here, so the names of its lines, boxes and entries are too."""
    facts = settle(load(id_), tmp_path)[0].facts
    computed = compute_return(facts)
    done = steps(build_packet("file", facts, computed, paper=PaperAnswers()), computed.outcome)
    assert one(done, "sign_by_hand").params == {"form": form, "page": 2, "people": people}
    assert days(done)["return_due"] == due
    assert [line for line in one(done, "mail_to").params["address"] if line != "U.S.A."][-1] == last_line
    assert one(done, "attach_income_forms").needed is (not id_.startswith("ni02"))   # a Form 1099-DIV without tax withheld
    if amount < 0:
        assert one(done, "pay_by_check").params["amount"] == -amount
    else:
        assert one(done, "follow_refund").params["most_months"] == (6 if id_.startswith("ni03") else None)
    empty = [s.params["forms"] for s in done.sign if s.code == "leave_unsigned"]
    assert empty == ([["f1040nr"]] if id_.startswith("ds") else [["f8843"]] if form == "f1040nr" else [])


def test_an_amended_return_as_the_checkup_drafts_it():
    given = filed_returns.facts()
    wrong = filed_returns.filed(**filed_returns.as_computed(given, **filed_returns.WRONG_WITHHOLDING))
    history = FilingHistory(**filed_returns.PLAIN, payments=[])
    draft = amendment_draft(filed_returns.run(wrong, given, history), wrong, history)
    on_paper = packet(sheet("f1040x", "amended_return", draft.result.lines), sheet("f1040", "return", W2))
    done = steps(on_paper, Outcome(kind="refund", amount=draft.result.bottom_line))
    assert "mark_top" not in codes(done) and one(done, "sign_by_hand").params["people"] == ME

    # The paper procedure of a switch: nothing on page 1, "Amended" on the corrected return, where the op writes it.
    was = filed_returns.filed(form="1040-NR", l1a=68000, l1z=68000, l9=68000, l11a=68000, l11b=68000, l12=2000, l14=2000,
                              l15=66000, l16=9440, l18=9440, l22=9440, l24=9440, l25a=6800, l25d=6800, l33=6800, l37=2640)
    resident = given.model_copy(update={"residency": filed_returns.Residency(
        status="resident", result={"target_year": 2025, "definitive": True, "return_form": "1040"})})
    paid = TaxPayment(kind="with_return", amount=2640, paid_on=date(2026, 4, 10))
    history = FilingHistory(**filed_returns.PLAIN, payments=[paid])
    draft = amendment_draft(filed_returns.run(was, resident, history), was, history).result
    for values, marked in ((draft.printable_corrected.values, True),
                           ({k: v for k, v in draft.printable_corrected.values.items() if v != "Amended"}, False)):
        done = steps(packet(sheet("f1040x", "amended_return", draft.printable_1040x), sheet("f1040", "return", values)))
        assert [s.params for s in done.assemble if s.code == "mark_top"] == (
            [] if marked else [{"form": "f1040", "words": "Amended"}])


# ── the codes ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name, given, book, rules", [
    ("single", dict(extended=True), "Instructions for Form 1040 (2025), ",
     "sign_by_hand ip_pin stack attach_income_forms leave_out refund_deposit private_delivery envelope "
     "keep_copy follow_refund extended_due"),
    ("nonresident", {}, "Instructions for Form 1040-NR (2025), ", "sign_by_hand attach_income_forms"),
    ("nonresident", dict(extended=True), "IRS Pub. 519 (2025), ", "extended_due deductions_last_day"),
    ("departure", dict(extended=True), "IRS Pub. 519 (2025), ", "leave_unsigned paper_only extended_due deductions_last_day"),
    ("amended", {}, "Instructions for Form 1040-X (Rev. December 2025), ",
     "sign_by_hand updated_return_signature ip_pin stack attach_income_forms leave_out refund_by_check mail_to "
     "private_delivery notice_address follow_amendment refund_claim"),
    ("amended", dict(filed_on=date(2026, 3, 1)), "Instructions for Form 1040-X (Rev. December 2025), ", "refund_claim"),
])
def test_the_book_behind_a_rule(name, given, book, rules):
    done = steps(PACKETS[name], **given)
    assert {s.code for s in every(done) if any(c.source.startswith(book) for c in s.citations)} >= set(rules.split())
    if name == "amended":  # what the other book says about these is for a first return
        other = {s.code for s in every(done) if any("Form 1040 (2025), " in c.source for c in s.citations)}
        assert other == {"no_staples_in_corner", "envelope", "keep_copy"}


X, FIRST = "Instructions for Form 1040-X (Rev. December 2025), ", "Instructions for Form 1040 (2025), "
WHERE = '2025 Instructions for Forms 1040 and 1040-SR, "Where Do You File?", page 126'
SITES, FAQ = "IRS \u2014 State government websites", "IRS \u2014 Amended return frequently asked questions"
CHECK = "IRS \u2014 Pay by check or money order: "


@pytest.mark.parametrize("code, outcome, given, books", [
    # code, what the year brings, more; then the start of each source for a Form 1040, a Form 1040-NR and a Form 1040-X.
    ("cannot_sign", REFUND, {},
     ([f"{FIRST}Child's Return, p. 66"],) * 2 + ([f"{X}Signing your minor child's return, p. 5"],)),
    ("ip_pin", REFUND, {}, ([f"{FIRST}Identity Protection PIN, p. 66"],) * 2 + ([f"{X}Sign Your Return, p. 11"],)),
    ("leave_out", REFUND, {}, ([f"{FIRST}Assemble Your Return, p. 67"],) * 2 + (
        [f"{X}Assembling Your Return, pp. 11-12", "IRS, File an amended return"],)),
    ("enclose_payment", OWED, {}, (["Form 1040-V (2025), p. 1"],) * 2 + (
        ["Form 1040-V (2025), p. 1", f"{X}Assembling Your Return, pp. 11-12"],)),
    ("pay_online", OWED, {},
     (["IRS, Payments", f"{FIRST}Pay Online, p. 64"],) * 2 + (["IRS, Payments", f"{X}Line 20, p. 10"],)),
    ("pay_by_check", OWED, {}, (["Form 1040-V (2025), p. 1"],) * 2 + (["IRS, File an amended return", CHECK],)),
    ("voucher", OWED, {}, (["Form 1040-V (2025), p. 1"],) * 2 + (["IRS, File an amended return"],)),
    ("envelope", REFUND, {}, ([f"{FIRST}Where Do You File?, p. 126"],) * 2 + (
        [f"{FIRST}Where Do You File?, p. 126", "IRS Tax Tip 2018-118"],)),
    ("nothing_to_pay", EVEN, {}, ([f"{FIRST}Line 37, p. 63"],) * 2 + ([f"{X}Lines 20 and 22, p. 10"],)),
    ("notice_address", REFUND, dict(today=LATE),
     ([f"{FIRST}Past Due Returns, p. 83"],) * 2 + ([f"{X}Where To File, p. 12"],)),
    ("mail_to", REFUND, {}, ([WHERE], ["2025 Instructions for Form 1040-NR", WHERE], [f"{X}Where To File, p. 12"])),
    ("look_up_address", REFUND, dict(state="Narnia", today=date(2040, 1, 1)), (
        [f"{FIRST}Past Due Returns, p. 83"], ["Instructions for Form 1040-NR (2025), Where To File, p. 12"],
        [f"{X}Where To File, p. 12"])),
    ("proof_of_mailing", REFUND, {}, (["IRS Pub. 17 (2025), ch. 1"],) * 3),
    ("proof_of_mailing", REFUND, dict(foreign=True), (["IRS Pub. 17 (2025), ch. 1", "Rev. Rul. 2002-23"],) * 3),
    ("state_return", REFUND, {}, ([SITES],) * 2 + (["IRS, File an amended return", SITES],)),
    ("efile_possible", REFUND, {}, (["IRS Pub. 1345, ch. 2, p. 6"],) * 2 + ([FAQ],)),
    ("paper_only", REFUND, dict(today=date(2029, 2, 1)), (["IRS Pub. 1345, ch. 2, p. 6"],) * 2 + ([FAQ],)),
])
def test_the_page_behind_each_step(code, outcome, given, books):
    for what, book in zip((SINGLE, NONRESIDENT, AMENDED), books, strict=True):
        what = with_papers(what, birth_date=date(2015, 1, 1)) if code == "cannot_sign" else what
        found = [c.source for c in one(steps(what, outcome, **given), code).citations]
        assert len(found) == len(book) and all(map(str.startswith, found, book)), (what.sheets[0].key, found)


# Steps for a case that the person may not be in, and what is good to know. What is not here has to be done.
IF_SO = set("""cannot_sign updated_return_signature ip_pin nothing_to_pay refund_by_check cannot_pay_all no_us_bank
    stays_empty wait_for_first_refund notice_address with_form_w7 private_delivery proof_of_mailing
    state_return efile_possible paper_only follow_refund follow_amendment abroad_extension refund_claim_payment
    deductions_day_corrected""".split())


def test_what_has_to_be_done_and_what_only_in_some_cases():
    papers, seen = with_papers(SINGLE, W2_FORM), set()
    paid = TaxPayment(kind="after_filing", amount=9, paid_on=date(2028, 9, 1))
    for what, outcome, place, online, extended in product(
            [*PACKETS.values(), papers, corrected("1040", AMENDED_NR.sheets)], (REFUND, OWED, EVEN),
            (dict(state="NY"), dict(state="PR"), dict(state=None, foreign=True)), (True, False), (True, False, None)):
        for step in every(steps(what, outcome, paid_online=online, extended=extended, today=date(2028, 12, 1),
                                filed_on=date(2026, 8, 3), payments=[paid], **place)):
            needed = {"pay_online": online, "extended_due": extended is True, "late_charges": True,
                      "look_up_address": step.params.get("why") != "territory",
                      "attach_income_forms": what is papers}
            assert step.needed is needed.get(step.code, step.code not in IF_SO), (step.code, step.params, what.sheets[0].key)
            seen.add(step.code)
    assert seen | {"abroad_extension"} >= IF_SO and not one(steps(SINGLE, foreign=True), "abroad_extension").needed


def corrected(form, sheets):
    return AMENDED_NR.model_copy(update={"sheets": sheets, "filed": FiledReturn(ok=True, form=form, year=2025)})


def estimate(*papers, form="f1040", cells=W2, drafts=("f1040",), status="single", penalty=True):
    """The return of 2026 with these papers, each a kind and who sends it. ``penalty``: the calculator sees one that could come."""
    facts = ReturnFacts(year=2026, form={"f1040": "1040", "f1040nr": "1040-NR"}[form], filing_status=status,
                        residency=Residency(status="resident" if form == "f1040" else "nonresident"), documents=[
                            FactDocument(id=f"d{i}", kind=paper.split()[0].replace("paystub", "W-2"), payer=paper.partition(" ")[2],
                                         projected={"1": []} if paper.startswith("paystub") else {})
                            for i, paper in enumerate(papers)])
    return Packet(goal="estimate", year=2026, sheets=[sheet(form, "return", cells)], facts=facts,
                  notes=[*([Note(code="drafts_used", params={"forms": list(drafts)})] if drafts else []),
                         *([Note(code="underpayment_penalty_not_figured")] if penalty else [])])


def everything():
    yield steps(estimate("paystub"), Outcome(kind="owed", amount=1000))
    yield steps(estimate("paystub").model_copy(update={"notes": [Note(code="fbar_not_due", params={"total": 9918, "provisional": True})]}), EVEN)
    yield steps(with_papers(SINGLE.model_copy(update={"by_hand": [
        *SINGLE.by_hand, ByHand(code="write_words", at=[CellAt(sheet="f1040", line="1a")])]}), birth_date=date(2015, 1, 1)))
    for on in (SEASON, date(2026, 6, 1), date(2027, 2, 1)):
        yield steps(SINGLE.model_copy(update={"notes": [Note(code="form_3520_due"), Note(code="fbar_due")]}), today=on)
    yield steps(SINGLE.model_copy(update={"by_hand": [
        *SINGLE.by_hand, ByHand(code="list_of_lots", params={"forms": ["f8949"], "boxes": ["B"]})]}))
    yield steps(corrected("1040", AMENDED_NR.sheets))
    yield steps(SINGLE, stamp=["check_failed", "not_checked", "question_open", "by_hand_open"])
    more = [SINGLE.model_copy(update={"goal": goal}) for goal in ("compare", "estimate")]
    more += [ARRIVAL.model_copy(update={"statements": [CHOICE]}),
             packet(sheet("f1040", "return"), sheet("f1040nr", "statement"))]  # without the words at the top
    places = (dict(state="NY"), dict(state=None), dict(state="PR"), dict(state=None, foreign=True))
    days_ = (SEASON, date(2027, 2, 1), date(2029, 2, 1))
    paid = TaxPayment(kind="after_filing", amount=9, paid_on=date(2028, 9, 1))
    for what, outcome, place, on, today, first in product(
            [*PACKETS.values(), *more], (REFUND, OWED, EVEN), places, (True, False), days_,
            (dict(), dict(filed_on=date(2026, 8, 3), payments=[paid]))):
        yield steps(what, outcome, paid_online=on, deposit=on, today=today, **place, **first)


# What only the joint return by choice has: test_packet_joint.py.
OF_A_CHOICE = set("""wait_to_send ask_for_more_time efile_not_settled amend_later_years after_the_choice revoke_choice_by
    joint_choice_by refund_claim_joint""".split())
VALUES_OF_A_CHOICE = {"section": {"g", "h"}, "paper_only.why": {"form_w7"}, "reasons": {"too_early"}}


def test_every_code_comes_up_as_declared():
    seen, values = set(), {name: set() for name in STEP_VALUES}
    for done in everything():
        assert FilingSteps.model_validate_json(done.model_dump_json()) == done
        for step in every(done):
            seen.add(step.code)
            assert set(step.params) == set(STEP_CODES[step.code]), step.code
            assert all(c.url.startswith(("https://www.irs.gov/", "https://www.ecfr.gov/", "https://www.govinfo.gov/", "https://uscode.house.gov/", "https://www.fincen.gov/")) for c in step.citations), step.citations
            assert step.citations or step.code in ("not_for_filing", "finish_first", "look_again"), step.code
            for name, value in step.params.items():
                name = f"{step.code}.{name}" if f"{step.code}.{name}" in STEP_VALUES else name
                if name in STEP_VALUES:
                    values[name] |= set(value if isinstance(value, list) else [value])
        found = codes(done)
        assert all(found.count(code) == 1 for code in found if code not in ("mark_top", "look_up_address")), found
        # One place to send it to, or what to look up, and never both but for a territory.
        if not {"not_for_filing", "finish_first"} & set(found):
            instead = [s for s in done.mail if s.code == "look_up_address" and s.params["why"] != "territory"]
            assert ("mail_to" in found) + len(instead) == 1
    assert seen == STEP_CODES.keys() - OF_A_CHOICE - {"form_8938"}  # that one is in test_packet_path.py
    assert values == {name: set(known) - VALUES_OF_A_CHOICE.get(name, set()) for name, known in STEP_VALUES.items()}


def test_a_packet_that_is_not_to_be_filed():
    for goal in ("compare", "estimate"):
        done = steps(AMENDED.model_copy(update={"goal": goal}), OWED)
        assert [(s.code, s.params) for s in every(done)] == [("not_for_filing", {"goal": goal})] and len(done.mail) == 1
    with pytest.raises(ValueError, match="without a return"):
        steps(packet(F8843))


def test_the_estimate_of_a_year_that_nobody_can_file_yet():
    """No signature, envelope or payment, but what comes next: the papers of the year, the final forms, a new look at all of
    it, and the day the return is due."""
    done = steps(estimate("W-2 Example College", "paystub Example Lab", "1099-INT Example Bank", drafts=("f1040", "sched_a"), penalty=False), OWED, stamp=["estimate"], today=date(2026, 12, 24))
    assert codes(done.mail) == ["not_for_filing", "wait_for_documents", "wait_for_final_forms", "look_again"]
    assert codes(done) == [*codes(done.mail), "return_due"] and all(step.needed for step in every(done))
    assert one(done, "not_for_filing").params == {"goal": "estimate"}
    # Only for the job that a pay stub stands in for. "By February 1, 2027": General Instructions for Forms W-2 and W-3 (2026),
    # p. 7.
    assert one(done, "wait_for_documents").params["documents"] == [
        {"form": "W-2", "payer": "Example Lab", "by": "2027-02-01", "passed": False}]
    assert one(done, "wait_for_final_forms").params == {"forms": ["f1040", "sched_a"]}
    due = one(done, "return_due").params
    assert (due["date"], due["passed"], due["unsure"], due["no_wages"]) == ("2027-04-15", False, False, False)

    for day, passed in ((1, False), (2, True)):
        later = one(steps(estimate("paystub A"), today=date(2027, 2, day)), "wait_for_documents").params["documents"]
        assert later == [{"form": "W-2", "payer": "A", "by": "2027-02-01", "passed": passed}]
    # Every paper entered, and every form final. A nonresident without wages has until June (i1040nr (2026) p. 8).
    done = steps(estimate("1042-S", form="f1040nr", cells={"25g": 600}, drafts=()))
    assert codes(done) == ["not_for_filing", "look_again", "return_due"]
    due = one(done, "return_due").params
    assert (due["date"], due["passed"], due["unsure"], due["no_wages"]) == ("2027-06-15", False, False, True)


def test_a_last_payment_for_the_year_while_it_still_counts():
    """Form 1040-ES (2026), p. 1, General Rule: "You expect to owe at least $1,000 in tax for 2026, after subtracting your
    withholding and refundable credits", and these come to less than "90% of the tax to be shown on your 2026 tax return, or
    100% of the tax shown on your 2025 tax return"; after an income of more than $150,000 in 2025, "$75,000 if your filing
    status for 2026 is married filing separately", 110%. P. 4, Payment Due Dates: "4th payment ... Jan. 15, 2027", a Friday.
    Form 1040-ES (NR) (2026) says the same on pp. 1 and 3, and without wages "1/4 is due by January 15, 2027"."""
    much, day = Outcome(kind="owed", amount=1876), date(2026, 12, 24)
    done = steps(estimate("paystub A"), much, stamp=["estimate"], today=day)
    assert codes(done.mail) == ["not_for_filing", "pay_estimated_tax", "wait_for_documents", "wait_for_final_forms", "look_again"]
    offer = one(done, "pay_estimated_tax")
    assert not offer.needed and offer.params == {
        "amount": 1876, "by": "2027-01-15", "year": 2026, "minimum": 1000, "percent": 90, "last_year_percent": 100,
        "high_income": 150000, "high_income_percent": 110, "ways": ["irs_account", "direct_pay"],
        "url": "https://www.irs.gov/payments", "form": "1040-ES",
        "voucher_url": "https://www.irs.gov/pub/irs-prior/f1040es--2026.pdf"}

    apart = one(steps(estimate("W-2", status="married_filing_separately"), much, today=day), "pay_estimated_tax")
    assert apart.params == offer.params | {"high_income": 75000}
    for cells in (W2, {"25g": 600}):
        nonresident = one(steps(estimate(form="f1040nr", cells=cells), much, today=day), "pay_estimated_tax")
        assert nonresident.params == offer.params | {
            "form": "1040-ES (NR)", "voucher_url": "https://www.irs.gov/pub/irs-prior/f1040esn--2026.pdf"}
        assert nonresident.citations[0].url == nonresident.params["voucher_url"]

    def offered(outcome, on=day):
        return "pay_estimated_tax" in codes(steps(estimate("W-2"), outcome, today=on))
    assert module.pay_ahead_by(estimate("W-2", penalty=False), much, day) is None   # compute/shared.py has the rule
    assert not offered(Outcome(kind="refund", amount=1876)) and not offered(EVEN)
    assert offered(much, date(2027, 1, 15)) and not offered(much, date(2027, 1, 16))
    assert module.pay_ahead_by(estimate("W-2"), much, day) == date(2027, 1, 15)
    assert module.pay_ahead_by(estimate("W-2"), EVEN, day) is None


@pytest.mark.parametrize("name", PACKETS)
def test_a_draft_is_finished_first(name):
    """Nobody should sign, pay or mail what is stamped. The last days run all the same."""
    for outcome in (REFUND, OWED):
        done, whole = steps(PACKETS[name], outcome, stamp=["not_checked", "by_hand_open"]), steps(PACKETS[name], outcome)
        assert [(s.code, s.params) for s in done.mail] == [("finish_first", {"reasons": ["not_checked", "by_hand_open"]})]
        assert done.dates == whole.dates and codes(done) == ["finish_first", *codes(whole.dates)]
        assert done.dates or (name in FORM_X and outcome is OWED)


def test_the_lines_it_reads_are_on_the_forms():
    for form, lines in {"f1040": ("1a", "25a", "25b", "25c"), "f1040nr": ("1a", "25a", "25e", "25f", "25g")}.items():
        assert set(lines) <= {field.line for field in _pack(form, 2025).fields}, form


def test_the_texts_are_those_of_2025():
    # A year that joins needs its own texts read: the pages, the $525, the weeks, the ways to pay, dual status on paper.
    assert RETURN_YEARS == (2025,)
