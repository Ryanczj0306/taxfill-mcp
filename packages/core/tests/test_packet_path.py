"""The whole way onto paper: facts, figures, a packet, its own questions, the forms with a person's details, what that
person checks, one file to sign, and what to do with it. The hand cases that compute, amended returns of both kinds, and
returns with a form or a page that none of these has; each also with nothing checked. ``read_return`` reads the finished
file too, which knows nothing of the rest. It takes three or four minutes: -k "not envelope" leaves it out. All data is
invented."""
import io
import re
from datetime import date
from decimal import Decimal

import pytest
from pypdf import PdfReader, PdfWriter
from test_packet import AMENDED, COMPUTED, _read_the_law_once, answer, answered, material  # noqa: F401
from test_packet_pdf import PERSONAL, typeset, words

import hand_cases
from taxfill_core.compute.models import Outcome
from taxfill_core.compute_return import compute_return, facts_from_workspace
from taxfill_core.entered_documents import list_documents, update_document
from taxfill_core.filing_steps import filing_steps
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import PaperAnswers
from taxfill_core.packet_pdf import COMPARISON_STAMP, DRAFT_STAMP, bind
from taxfill_core.paper_questions import load_paper, save_paper_answer
from taxfill_core.read_return import PARENTHESES_LINES, READABLE_FORMS, read_return, read_return_bytes
from taxfill_core.return_answers import questions_revision
from taxfill_core.return_review import acknowledge, forms_revision, load_review, mark, review
from taxfill_core.schemas.profile import Profile
from taxfill_core.stamp import stamp_check
from taxfill_core.verify import parse_money
from taxfill_core.workspace import Workspace

YEAR = 2025
# Form 1040-X with its columns, then with an explanation alone: a Form 1040-NR, and the wrong form before.
ON_1040X = ["withholding", "state_tax_limit", "applied", "adjusted", "gain_and_wages", "low_income", "another_line",
            "credits_taken_away", "with_an_extension", "much_to_explain", "children_before", "students_before",
            "nonresident_return", "wrong_form", "back_to_form_1040"]
MORE = ["care_and_more", "three_students", "not_the_first_credit", "high_income", "sales_of_two_kinds", "twelve_sales",
        "wages_and_dividends", "widowed", "spouse_abroad", "child_of_the_other_parent", "accounts_abroad", "savings_abroad", "many_payers",
        "paid_by_somebody_long", "scholar", "scholar_before", "two_residencies", "green_card", "dual_treaty_rate",
        "many_visits", "beyond_the_limits", "supported_by_several", "not_every_one_a_dependent", "child_released", "lower_limits",
        "older_spouse", "spouse_abroad_itemizes", "real_estate_fund", "shares_from_the_employer", "lots_and_a_smaller_wash_sale",
        "nonresident_overtime",
        "gift_from_abroad"]
# Schedule 3 is as it was filed and stays out of the amended return (i1040x p. 1), so nothing here can hold line 31 against
# it. The line is one of the items instead.
NOT_HELD = dict.fromkeys(("with_an_extension", "extension_and_refund"), [("f1040", "31 == sched_3.15")])
# Head of household and still married: half of the loss counts, and no box of the forms says who is married.
NOT_HELD["lower_limits"] = [("sched_d", None)]
# 100 of the overpayment had gone to the next year, and stays there (i1040x p. 10).
APPLIED = {"applied": {"35a": 285, "36": 100}}
# What nobody here has.
NONE_HERE = {"bank.savings", "address.foreign_country", "address.foreign_province", "address.foreign_postal"}


def items(done):
    return [{"sheet": sheet, "line": line} for sheet, lines in done.states.items() for line, state in lines.items()
            if state.state in ("open", "changed")]


def looked_at(ws, packet, checks):
    """Every item confirmed, and every entry for the pen."""
    seen = load_review(ws)
    seen = mark(ws, packet, checks, items(review(packet, checks, seen)), checked=True, revision=seen.revision)
    return acknowledge(ws, packet, packet.by_hand, revision=seen.revision)


def todo(name, packet, stamp):
    """For somebody in New York who pays by check. The first return went out when the filing history says."""
    first, outcome = {}, material(name)[2].outcome
    if name in AMENDED:
        told, line = AMENDED[name]()[2], material(name)[3]["amendment"].result.bottom_line
        outcome = Outcome(kind="refund" if line > 0 else "owed" if line < 0 else "even", amount=abs(line))
        first = {"history": told}
    return outcome, filing_steps(packet, stamp=stamp, outcome=outcome, state="NY", foreign=False, paid_online=False,
                                 deposit=True, today=date(2026, 12, 22) if first else date(2026, 3, 2), **first)


def test_form_2120_and_form_3520_in_the_steps():
    """Attachment Sequence No. 114 comes behind Schedule 8812, 47, and nothing of this return is behind it."""
    steps = by_code(todo("supported_by_several", answered("supported_by_several")[0], [])[1])
    assert [(entry["code"], entry["params"], entry["before"]) for entry in steps["stack"]["by_hand"]] == [
        ("form_2120", {"people": ["dependent_1", "dependent_2"], "sequence": "114"}, None)]
    steps = by_code(todo("gift_from_abroad", answered("gift_from_abroad")[0], [])[1])
    assert steps["leave_out"] == {"what": ["form_3520", "correspondence"]}


def test_form_8938_and_the_fbar_in_the_steps():
    """Attachment Sequence No. 938 is behind every other form, and the FBAR goes to FinCEN alone."""
    steps = by_code(todo("savings_abroad", answered("savings_abroad")[0], [])[1])
    assert [(entry["code"], entry["params"], entry["before"]) for entry in steps["stack"]["by_hand"]] == [("form_8938", {"sequence": "938"}, None)]
    assert steps["leave_out"] == {"what": ["fbar", "correspondence"]}
    # 600,000 yuan / 6.998 = 85,738.8, and dollars of a balance are rounded up.
    assert steps["form_8938"] == {
        "year": 2025, "url": "https://www.irs.gov/pub/irs-prior/f8938--2021.pdf", "sequence": "938", "highest": 85739, "year_end": 85739, "at_least": False,
        "instructions": "https://www.irs.gov/pub/irs-prior/i8938--2021.pdf"}
    report = {"year": 2025, "date": "2026-04-15", "until": "2026-10-15", "each": False, "child": False, "amended": False,
              "url": "https://bsaefiling.fincen.gov/", "accounts": [
                  {"person": "taxpayer", "total": 85739, "accounts": [{"bank": "Payer 1", "country": "China", "amount": 85739, "until": None}]}]}
    assert {name: value for name, value in steps["fbar"].items() if name != "time"} == report
    # The report is no part of the return, so it waits for no page of it.
    stamped = todo("savings_abroad", answered("savings_abroad")[0], ["not_checked"])[1]
    assert [step.code for step in stamped.beside] == ["fbar"] and stamped.assemble == []
    # The balance is over the limit by what was answered, and no account is entered: nothing to copy.
    assert by_code(todo("accounts_abroad", answered("accounts_abroad")[0], [])[1])["fbar"]["accounts"] == []


@pytest.mark.parametrize(("today", "time"), [
    (date(2026, 4, 15), "open"), (date(2026, 4, 16), "extended"), (date(2026, 10, 15), "extended"), (date(2026, 10, 16), "late")])
def test_the_day_of_the_fbar(today, time):
    packet, _ = answered("savings_abroad")
    steps = filing_steps(packet, stamp=[], outcome=packet.computed.outcome, state="NY", foreign=False, paid_online=False, deposit=True,
                         today=today)
    assert by_code(steps)["fbar"]["time"] == time
    source = answered("savings_abroad")[0].sheet("sched_b").cells["7a.fincen.yes"].source
    assert [(ref.box, ref.question) for ref in source.inputs] == [("highest_balance", None), (None, "taxpayer.foreign_accounts_all_entered")]


def by_code(steps):
    return {step.code: step.params for section in type(steps).model_fields for step in getattr(steps, section)}


# ── one return after the other ───────────────────────────────────────────────
@pytest.mark.parametrize("name", [*COMPUTED, *ON_1040X, *MORE])
def test_from_the_facts_to_the_envelope(name, tmp_path):
    packet, _ = answered(name)
    given = typeset(packet, PERSONAL, folder=tmp_path / "work")
    assert given.packet is packet  # every word fits as the packet counted, and none was left for the pen on the way
    assert [check for check in given.checks if check.status != "PASS"] == []
    assert [(check.form, check.relation) for check in given.not_checked] == NOT_HELD.get(name, [])
    ws = Workspace.open(tmp_path / "return", YEAR)

    # With nothing checked it is a draft, which nobody takes for a return and nobody is told to send.
    before = review(packet, given.checks, load_review(ws))
    assert before.stamp == ["not_checked", "by_hand_open"]
    draft = bind(given, stamp=DRAFT_STAMP)
    assert [problem.code for problem in read_return_bytes(draft).problems] == ["draft"]
    _, steps = todo(name, packet, before.stamp)
    assert by_code(steps.model_copy(update={"dates": [], "beside": []})) == {"finish_first": {"reasons": before.stamp}}

    # The person has looked at each item. There is no reason left, so no stamp.
    after = review(packet, given.checks, looked_at(ws, packet, given.checks))
    assert after.stamp == [] and after.progress.checked == after.progress.items == before.progress.items
    assert {state.state for lines in after.states.values() for state in lines.values()} <= {"checked", "follows"}
    data = bind(given, stamp=None)
    assert len(PdfReader(io.BytesIO(data)).pages) == len(PdfReader(io.BytesIO(draft)).pages) == (
        sum(sheet.pages for sheet in given.sheets.values()) + len(given.papers))

    on_the_page(packet, given, data)
    as_the_reader_finds_it(name, packet, given, data)
    outcome, steps = todo(name, packet, after.stamp)
    what_to_do(packet, outcome, by_code(steps))


def on_the_page(packet, given, data):
    """Every cell and every detail in its place, in the order of the packet."""
    start = 0
    for sheet in packet.sheets:
        filled = given.sheets[sheet.key]
        for line, cell in sheet.cells.items():
            if cell.kind == "box":
                assert filled.printed[line] is True  # ``bind`` has looked for the ink
                continue
            said = words(data, start + filled.boxes[line].page - 1, filled.boxes[line])
            if cell.kind == "text":  # the date of a death stands over a pale "MM", "DD" and "YYYY"
                assert (line, re.sub("^(MM|DD|YYYY) ", "", said)) == (line, " ".join(cell.value.split()))
            else:  # the form prints the parentheses of some lines
                shown = abs(cell.value) if line in PARENTHESES_LINES.get(sheet.pack, ()) else cell.value
                assert (line, parse_money(said)) == (line, shown)
        asked = {blank.field for blank in sheet.blanks.values() if blank.field}
        left = {blank.field for line, blank in sheet.blanks.items() if blank.field and line not in filled.printed}
        assert left == asked if packet.goal == "estimate" else left <= NONE_HERE, sheet.key  # nobody files an estimate
        assert not filled.printed.keys() & set(sheet.not_asked), sheet.key
        start += filled.pages


def as_the_reader_finds_it(name, packet, given, data):
    """The same amounts and ticks as the calculator's. The reader takes one return at a time, and no Form 1040-X."""
    shown = [sheet.key for sheet in packet.sheets for _ in range(given.sheets[sheet.key].pages)]
    own = {"f1040nr", "sched_a_nr", "sched_nec", "sched_oi"} if {"f1040", "f1040nr"} <= set(shown) else set()
    for keys in filter(None, (set(shown) - own - {"f1040x"}, set(shown) & own)):
        part = data
        if keys != set(shown):
            writer = PdfWriter()
            for key, page in zip(shown, PdfReader(io.BytesIO(data)).pages):  # without the pages of our own
                if key in keys:
                    writer.add_page(page)
            out = io.BytesIO()
            writer.write(out)
            part = out.getvalue()
        for sheet, form in read(part, [sheet for sheet in packet.sheets if sheet.key in keys], given):
            money = {field.line for field in federal_pack(sheet.pack, YEAR).fields if field.type == "money"}
            worked = material(name)[2].forms.get(sheet.key, {})
            figures = {line: found.amount for line, found in worked.items() if line in money}
            figures |= APPLIED.get(name, {}) if sheet.key == "f1040" else {}
            amounts = {line: found.amount for line, found in form.lines.items()}
            assert {line: amount for line, amount in amounts.items() if amount is not None} == figures, sheet.key
            assert {line for line, box in form.boxes.items() if box.checked} == {
                line for line, cell in sheet.cells.items() if cell.kind == "box"} | {
                line for line, blank in sheet.blanks.items() if blank.field == "bank.checking"}, sheet.key


def read(data, sheets, given):
    """Each sheet with the form that the reader makes of it. It goes by pdfium's boxes of the letters, which depend on what a
    process has drawn before. In the app it therefore has a process of its own; here, where that takes a second, only if it
    leaves an amount or a box of a shown page open. Words it does not always repeat."""
    for reader in (read_return_bytes, read_return):
        filed = reader(data, YEAR)
        assert filed.ok and filed.form == {"f1040": "1040", "f1040nr": "1040-NR"}[sheets[0].key], filed.problems
        copies = {key: [form, *filed.copies.get(key, [])] for key, form in filed.forms.items()}
        pairs = [(sheet, copies[sheet.pack][sheet.copy_no - 1]) for sheet in sheets if sheet.pack in READABLE_FORMS]
        left = [(sheet.key, line) for sheet, form in pairs for line in form.unread
                if line in given.sheets[sheet.key].boxes and (line not in sheet.cells or sheet.cells[line].kind != "text")]
        if not left:
            return pairs
    raise AssertionError(left)


def what_to_do(packet, outcome, steps):
    """The steps are about this paper: who signs which form, its sheets in their order, its balance."""
    lead, behind = packet.sheets[0], packet.sheets[1:]
    assert steps["sign_by_hand"] == {"form": lead.pack, "page": 2, "people": packet.signers}
    assert steps["stack"]["sheets"] == [sheet.key for sheet in packet.sheets]
    assert steps["stack"]["statements"] == list(dict.fromkeys(page.code for page in packet.statements))
    assert ("sign_statement" in steps) == any(page.signed for page in packet.statements)
    empty = {sheet.pack for sheet in behind if federal_pack(sheet.pack, YEAR).signature} - {
        sheet.pack for sheet in behind if sheet.role == "return"}
    assert set(steps.get("leave_unsigned", {"forms": []})["forms"]) == empty
    assert ("updated_return_signature" in steps) == (lead.pack == "f1040x" and "12" in lead.cells and "f1040" in {sheet.pack for sheet in behind if sheet.role == "return"}) and "mark_top" not in steps
    assert steps["mail_to"]["with_payment"] == (outcome.kind == "owed") and "look_up_address" not in steps
    ways = {"owed": "pay_by_check", "refund": "refund_deposit" if packet.goal == "file" else "refund_by_check",
            "even": "nothing_to_pay"}
    assert {code for code in ways.values() if code in steps} == {ways[outcome.kind]}
    paid = steps["pay_by_check"]["amount"] if outcome.kind == "owed" else 0
    if lead.pack != "f1040x":
        assert paid == amount(lead, "37") and (outcome.kind == "refund") == (amount(lead, "35a") > 0)
    elif "12" in lead.cells:
        assert paid == amount(lead, "20") and (outcome.kind == "refund") == (amount(lead, "22") > 0)
    # else the paper procedure, which has the balance on no line


def amount(sheet, line):
    return sheet.cells[line].value if line in sheet.cells else 0


# ── in the return's own folder ───────────────────────────────────────────────
def in_the_folder(ws):
    """The packet as the app puts it together, from nothing but the files of the return."""
    facts = facts_from_workspace(ws, today=hand_cases.TODAY).facts
    return build_packet("file", facts, compute_return(facts), paper=load_paper(ws),
                        profile=Profile.model_validate(ws.load_profile()))


@pytest.mark.parametrize("name", ["rc02_hoh_interest_above_threshold", "nw03b_china_5000_not_on_1042s",
                                  "ds03_first_year_choice"])
def test_answers_and_checks_are_kept_with_the_return(name, tmp_path):
    ws, today = hand_cases.settle(hand_cases.load(name), tmp_path / "return")[2], hand_cases.TODAY
    while waiting := [question for question in in_the_folder(ws).questions if question.state == "open"]:
        save_paper_answer(ws, question=waiting[0].id, person=waiting[0].person, state="answered", value=answer(waiting[0]),
                          revision=questions_revision(ws))
    packet, other = in_the_folder(ws), answered(name)[0]
    assert [(sheet.key, values(sheet)) for sheet in packet.sheets] == [(sheet.key, values(sheet)) for sheet in other.sheets]
    assert [page.text for page in packet.statements] == [page.text for page in other.statements]
    checks = typeset(packet, folder=tmp_path / "work").checks
    before = forms_revision(ws, today=today)
    assert review(packet, checks, looked_at(ws, packet, checks)).stamp == []
    after = forms_revision(ws, today=today)
    assert after.figures == before.figures and after.revision != before.revision  # nothing has to be printed again

    # A corrected Form W-2: its line, and what no printed step proves, are to be looked at again. The rest is not.
    paper = next(each for each in list_documents(ws) if each.kind == "W-2")
    wages = Decimal(paper.boxes["1"]) + 1000
    update_document(ws, paper.id, revision=paper.revision, owner=paper.owner, payer=paper.payer,
                    boxes={**paper.boxes, "1": str(wages)})
    packet = in_the_folder(ws)
    done = review(packet, typeset(packet, folder=tmp_path / "work").checks, load_review(ws))
    main = done.states[packet.sheets[0].key]
    assert done.stamp == ["not_checked"] and forms_revision(ws, today=today).figures != after.figures
    assert [main[line].state for line in ("1a", "16", "25a")] == ["changed", "changed", "checked"]
    assert 0 < len(items(done)) < done.progress.items / 2


def values(sheet):
    return {line: cell.value for line, cell in sheet.cells.items()}


# ── what is never for filing ─────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["withholding", "nonresident_return"])
def test_a_comparison_is_stamped_whatever_was_checked(name, tmp_path):
    _, facts, computed, more = material(name)
    packet = build_packet("compare", facts, computed, paper=PaperAnswers(answers=answered(name)[1]), filed=more["filed"])
    given = typeset(packet, PERSONAL, folder=tmp_path / "work")
    ws = Workspace.open(tmp_path / "return", YEAR)
    after = review(packet, given.checks, looked_at(ws, packet, given.checks))
    assert after.stamp == ["comparison"]
    data = bind(given, stamp=None)
    assert stamp_check(data, COMPARISON_STAMP)["ok"]
    assert [problem.code for problem in read_return_bytes(data).problems] == ["draft"]
    assert by_code(todo(name, packet, after.stamp)[1]) == {"not_for_filing": {"goal": "compare"}}
