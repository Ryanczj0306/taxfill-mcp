"""The packets of nine residents against keys that somebody else wrote by hand from the 2025 forms and instructions
(``data/paper_keys/residents/``): the sheets, every cell both ways, what is left for the pen, statements, papers, signatures,
payment, address and last day.

Every difference was settled on 2026-12-23 from the official text: where one side was wrong it was corrected. ``BOTH_ALLOWED``
has what is left, with what the program says there and why that is as good as the key. A difference that is not in it fails,
and so does an entry that is no longer true. All data is invented."""
import re
from datetime import date
from functools import lru_cache
from types import SimpleNamespace

import pytest
import yaml
from test_checkup import _read_the_law_once  # noqa: F401  the law files are read once
from test_checkup import filed

import hand_cases
import paper_keys_support as keys
from taxfill_core.checkup import FilingHistory, TaxPayment, amendment_draft, checkup
from taxfill_core.compute.models import Outcome
from taxfill_core.compute_return import compute_return
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filing_steps import filing_steps
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet import _EIC_SEQUENCE, SEQUENCE, build_packet, cell_rules
from taxfill_core.packet_models import PaperAnswers
from taxfill_core.packet_pdf import typeset
from taxfill_core.paper_questions import PAPER_QUESTIONS, read_paper_answer
from taxfill_core.schemas.profile import Profile

KEYS = keys.load("residents")
AMENDED = "pk_amended_withholding"

# ── the facts that the paper key adds to its hand case ───────────────────────
# On the documents, in the order of the hand case: {number: (payer, boxes)}. The key's ``paper_facts``.
DOCUMENTS = {
    "pk_hoh_schedule_b": {2: ("Example Savings Bank", {})},
    "pk_seniors": {2: ("Example Federal Credit Union", {})},
    "pk_wash_sale": {
        2: ("Example Broker", {"1a": "120 sh. Nonesuch Widgets Inc.", "1b": "2025-02-10", "1c": "2025-06-16"}),
        3: ("Example Broker", {"1a": "75 sh. Imaginary Foods Corp.", "1b": "2025-03-04", "1c": "2025-09-08"})}}
# Everybody: "digital assets: no". The campaign fund, "enrolled full time", "permanently and totally disabled": as the key says.
ANSWERS = {
    "pk_single": {"taxpayer.presidential_fund": True},
    "pk_children": {"taxpayer.presidential_fund": False, "spouse.presidential_fund": True,
                    "dependent_1.full_time_student": True, "dependent_1.permanently_disabled": False,
                    "dependent_2.full_time_student": False, "dependent_2.permanently_disabled": False},
    "pk_eic_one_child": {"taxpayer.presidential_fund": False, "dependent_1.full_time_student": True,
                         "dependent_1.permanently_disabled": False},
    "pk_hoh_schedule_b": {"taxpayer.presidential_fund": False, "dependent_1.full_time_student": True,
                          "dependent_1.permanently_disabled": False},
    "pk_itemized": {"taxpayer.presidential_fund": False, "spouse.presidential_fund": False},
    "pk_overtime_car": {"taxpayer.presidential_fund": False},
    "pk_seniors": {"taxpayer.presidential_fund": True, "spouse.presidential_fund": True},
    "pk_wash_sale": {"taxpayer.presidential_fund": False},
    # "he misread box 2 of his Form W-2"
    AMENDED: {"taxpayer.change_reason": "I misread box 2 of my Form W-2."},
}

# ── what is not the same and need not be ─────────────────────────────────────
# {(person, aspect, place): (what the program says there, why that is as good as the key)}
_DESIGNEE = (None, "Nothing is ticked. The form has a box No, and i1040 (2025) p. 65 explains only Yes, which alone authorizes "
                   "anybody.")
_RELATION = ("Child", "Row (4) asks for the relationship, and i1040 (2025) pp. 17-22 prescribe no word. The questionnaire knows "
                      "'child' and no son or daughter.")
_PAGE_2 = 'Form 8949 (2025) p. 2: "not required if shown on other side". The filler repeats it.'
_CAR = "No document and no question has the number, so the cell is left for the pen; what is written there is the same."
BOTH_ALLOWED = {
    **{(name, "cells", "f1040.third_party_designee.no"): _DESIGNEE for name in KEYS},
    ("pk_children", "cells", "f1040.dependent_1.relationship"): _RELATION,
    ("pk_children", "cells", "f1040.dependent_2.relationship"): _RELATION,
    ("pk_eic_one_child", "cells", "f1040.dependent_1.relationship"): _RELATION,
    ("pk_hoh_schedule_b", "cells", "f1040.dependent_1.relationship"): _RELATION,
    ("pk_overtime_car", "cells", "sched_1a.18"): (
        None, "The hand case says 0. Schedule 1-A (2025) line 18 and i1040 p. 108 say only where to go on when it is zero or "
              "less."),
    ("pk_overtime_car", "cells", "sched_1a.22a.i"): (None, _CAR),
    ("pk_wash_sale", "cells", "f8949.page2_name"): ("Dot Marrowby", _PAGE_2),
    ("pk_wash_sale", "cells", "f8949.page2_identifying_number"): ("999885001", _PAGE_2),
    (AMENDED, "cells", "f1040x.18"): (0, 'Form 1040-X line 18: "Overpayment, if any", and there was none.'),
    (AMENDED, "cells", "f1040x.explanation"): (
        "I misread box 2 of my Form W-2.\nFederal income tax withheld: $6,200 on the original return. My Form W-2 shows $6,800.\n"
        "1040-X line 12 (Federal income tax withheld and excess social security and tier 1 RRTA "
        "tax withheld): $6,200 -> $6,800 (+$600)",
        "Part II is free text. test_the_explanation_says_what_the_key_wants holds its facts against the key's."),
}


@lru_cache
def material(name):
    """(the packet with nothing left open, the outcome, more for the filing steps)."""
    import tempfile
    from pathlib import Path

    key = KEYS[name]
    case = hand_cases.load(key["case"]) if key["case"] else _amended_case(key)
    with tempfile.TemporaryDirectory() as folder:
        found, _, ws = hand_cases.settle(case, Path(folder))
        profile = Profile.model_validate(ws.load_profile())
    assert found.problems == []
    facts = found.facts
    more = DOCUMENTS.get(name, {})
    documents = [d if n not in more else d.model_copy(update={"payer": more[n][0], "boxes": {**d.boxes, **more[n][1]}})
                 for n, d in enumerate(facts.documents, 1)]
    facts = facts.model_copy(update={"documents": documents})
    said = {question: read_paper_answer(PAPER_QUESTIONS[question.partition(".")[2]], value) for question, value in {
        "taxpayer.digital_assets": False, **ANSWERS[name]}.items()}
    paper = PaperAnswers(answers=said)
    if key["goal"] == "amend":
        was, history = _first_return(key)
        result = checkup(was, facts, history, today=hand_cases.TODAY)
        draft = amendment_draft(result, was, history)
        assert draft.missing == []
        packet = build_packet("amend", facts, result.computed, paper=paper, amendment=draft, filed=was, profile=profile)
        outcome = Outcome(kind="refund", amount=draft.result.bottom_line)
        told = {"history": history, "today": hand_cases.TODAY}
    else:
        done = compute_return(facts)
        packet, outcome = build_packet("file", facts, done, paper=paper, profile=profile), done.outcome
        told = {"today": date(2026, 4, 1)}
    assert {q.key: q.state for q in packet.questions} == dict.fromkeys(said, "answered")  # all are asked, and none is open
    return packet, outcome, told


def _amended_case(key):
    """This key has its facts itself. What ``hand_cases`` reads in other words: the first name, as the document has it; the
    country, which no form of a resident shows; and the days, "at least 330 of each year"."""
    (person,) = key["facts"]["people"]
    assert person["name"] == "Quillon Zyzzyva" and "H-1B since October 1, 2021" in person["status"]
    person = {**person, "name": "Quillon", "citizen_and_resident_of": "Brazil", "visa_timeline": ["H-1B from 2021-10-01 on"],
              "days_in_us": dict.fromkeys(("2023", "2024", "2025"), 330)}
    return {"scope": "resident_w2", "facts": {**key["facts"], "people": [person]}}


def _first_return(key):
    was = key["facts"]["original_return"]
    assert was["interest_or_penalty_paid"] == 0 and was["notice_from_the_irs_since_then"] == "none"
    lines = {"1a": was["line_11a"], "1z": was["line_11a"], "9": was["line_11a"], "11a": was["line_11a"],
             "11b": was["line_11a"], "12e": was["line_12e"], "14": was["line_12e"], "15": was["line_15"],
             **dict.fromkeys(("16", "18", "22", "24"), was["line_24_total_tax"]),
             **dict.fromkeys(("25a", "25d"), was["line_25a_withheld"]), "33": was["line_33"], "37": was["line_37_owed"]}
    paid = TaxPayment(kind="with_return", amount=was["paid_with_the_return"], paid_on=date.fromisoformat(was["paid_on"]))
    return filed(**{f"l{line}": amount for line, amount in lines.items()}), FilingHistory(
        filed_on=date.fromisoformat(was["filed_on"]), extended=False, amended_before=False, irs_changed=False,
        payments=[paid])


def steps(name, *, outcome=None, paid_online=False):
    """{code: step} of a packet without a stamp."""
    packet, ours, told = material(name)
    found = filing_steps(packet, stamp=[], outcome=outcome or ours, state=KEYS[name]["contact"]["state"], foreign=False,
                         paid_online=paid_online, deposit=KEYS[name]["bank"] is not None, **told)
    return SimpleNamespace(**{part: {step.code: step for step in getattr(found, part)} for part in type(found).model_fields})


def words(name, *parts):
    """What the key says there, as one text."""
    return " ".join(" ".join(str(line).split()) for part in parts for line in KEYS[name].get(part, ()))


# ── each aspect as {place: (program, key)} ───────────────────────────────────
def _forms(name):
    packet = material(name)[0]
    out = keys.compare_forms(packet, KEYS[name])
    for sheet in KEYS[name]["packet"]:
        ours = packet.sheet(sheet["form"])
        if ours is not None and (ours.sequence or "") != sheet["sequence"]:
            out[f"{sheet['form']}.sequence"] = ours.sequence, sheet["sequence"]
    return out


def _cells(name):
    return keys.compare_cells(material(name)[0], KEYS[name])[0]


BY_HAND = {  # what the key's sentences are about: the program's entry for the pen, or its step
    r"signature on page 2|signatures on page 2": "signature",
    r"date next to": "signature",  # the entry "signature" is "with the date"
    r"^Schedule EIC": "schedule_eic", r"^Form 1040-V": "voucher", r"^The check itself": "pay_by_check",
    r"^The paid preparer block": None,  # nothing to do: it stays empty, and the cells are compared
}


def _by_hand(name):
    """The key's list, and the program's: its entries and the two steps that are about paper of their own."""
    theirs = set()
    for text in KEYS[name]["by_hand"]:
        (code,) = {code for pattern, code in BY_HAND.items() if re.search(pattern, text, re.I)}
        theirs |= {code} - {None}
    packet = material(name)[0]
    ours = {entry.code for entry in packet.by_hand} | {"voucher", "pay_by_check"} & steps(name).pay.keys()
    in_a_cell = {why for place, why in keys.for_the_pen(packet).items() if (name, "cells", place) in BOTH_ALLOWED}
    return {code: (code in ours or None, code in theirs or None) for code in (ours - in_a_cell) ^ theirs}


def _statements(name):
    ours, theirs = [page.code for page in material(name)[0].statements], KEYS[name]["statements"]
    return {} if ours == theirs else {"statements": (ours, theirs)}


def _in_hand(text):
    kind, number = re.search(r"(Schedule|Form) (\d+-[A-Z]\b|\w+)", text).groups()
    return {"1040": "f1040", "1040-X": "f1040x"}.get(number) or (
        "schedule_eic" if number == "EIC" else f"sched_{number.replace('-', '').lower()}" if kind == "Schedule" else f"f{number}")


def _order(name):
    """The pile: the sheets and what is added by hand, by the sequence number. What lies loose is not in it."""
    stack, packet = steps(name).assemble["stack"].params, material(name)[0]
    number = {sheet.key: int(re.match(r"\d*", sheet.sequence or "")[0] or 0) for sheet in packet.sheets}
    ours = list(stack["sheets"])
    for entry in stack["by_hand"]:
        after = [n for n, sheet in enumerate(ours) if number[sheet] <= int(entry["params"]["sequence"])]
        ours.insert(after[-1] + 1, entry["code"])
    theirs = [_in_hand(text) for text in KEYS[name]["order_in_hand"] if not text.startswith("Loose")]
    out = {} if ours == theirs and stack["statements"] == [] else {"order": (ours, theirs)}
    loose = any(text.startswith("Loose") for text in KEYS[name]["order_in_hand"])
    if ("enclose_payment" in steps(name).assemble) != loose:
        out["loose"] = not loose, loose
    return out


def _papers(name):
    """The key's papers begin with what goes along, a copy B or a copy of each Form W-2, on the front of the first sheet."""
    step, text = steps(name).assemble["attach_income_forms"], words(name, "papers_to_attach")
    form = {"1040": "f1040", "1040-X": "f1040x"}[re.search(r"front of (?:page 1 of )?Form (1040(?:-X)?)", text)[1]]
    ours = {"form": step.params["form"], "W-2": "goes along" if step.needed else "if it supports a change",
            "copy": next(row["copy"] for row in step.params["front"] if row["form"] == "W-2")}
    theirs = {"form": form, "W-2": "goes along" if re.match(r"(Copy B|A copy) of .*Forms? W-2\b", text) else None, "copy": "B"}
    out = {part: (ours[part], theirs[part]) for part in ours if ours[part] != theirs[part]}
    # Nothing was withheld on any other document, and the keys leave them all at home.
    others = [row["form"] for row in step.params["front"] if row["form"] in ("1099", "1099-INT", "1099-B")]
    return out | ({"others": (others, None)} if others else {})


def _signing(name):
    step, text = steps(name).sign["sign_by_hand"], words(name, "sign")
    named = [who for who in ("taxpayer", "spouse") if who in KEYS[name]["people"] and "{first} {last} signs and dates".format(
        **KEYS[name]["people"][who]) in text]
    lead = KEYS[name]["packet"][0]["form"]
    page = int(re.search(r"signatures? on page (\d)", words(name, "by_hand"), re.I)[1])
    ours = {"people": step.params["people"], "form": step.params["form"], "page": step.params["page"],
            "packet": material(name)[0].signers}
    theirs = {"people": named, "form": lead, "page": page, "packet": named}
    return {part: (ours[part], theirs[part]) for part in ours if ours[part] != theirs[part]}


def _paying(name):
    """What the step says has to stand in the key's words, and one that the key does not speak of is a difference."""
    outcome, text = material(name)[1], words(name, "pay")
    out, found = {}, steps(name).pay
    if (owes := "Nothing to pay" not in text) != (outcome.kind == "owed"):
        out["kind"] = outcome.kind, "owed" if owes else "refund"
    case = hand_cases.load(KEYS[name]["case"])["expected"] if KEYS[name]["case"] else {"refund": 600}
    amount = case.get("amount_owed" if owes else "refund")
    if outcome.amount != amount or name == AMENDED and "He gets 600 back" not in text:
        out["outcome"] = outcome.amount, amount
    if owes:
        check, voucher = found["pay_by_check"].params, KEYS[name]["form_1040v_by_hand"]
        wanted = {"amount": f"Amount: {check['amount']:,}, all of it by April 15, 2026",
                  "payee": f"payable to {check['payee']}.", "note": f"the words {check['note']} ",
                  "written": f"$ {check['amount']:,}.00", "loose": "go loose into the same envelope",
                  "ways": "IRS Online Account, IRS Direct Pay", "plan": "monthly plan"}
        out |= {part: (said, None) for part, said in wanted.items() if said not in text}
        lines = [value for line, value in voucher.items() if line.startswith("line 3")]
        if lines != [f"{outcome.amount:,}.00"] or f"({found['voucher'].params['year']})" not in voucher["form"]:
            out["voucher"] = outcome.amount, lines
        assert "voucher" not in steps(name, paid_online=True).pay  # "needed: only with a check or money order"
    else:
        ways = {"refund_deposit", "refund_no_account", "refund_by_check"}
        theirs = ("refund_by_check" if "paper check" in text else
                  "refund_deposit" if KEYS[name]["bank"] else "refund_no_account")
        if ways & found.keys() != {theirs}:
            out["refund"] = sorted(ways & found.keys()), theirs
        if theirs == "refund_no_account":
            said, days = words(name, "refund_without_bank_account"), found[theirs].params
            if f"within {days['days']} days" not in said or "after six weeks" not in said or days["weeks"] != 6:
                out["notice"] = days, said
    return out


def _mailing(name):
    """Both rows of the table for the state: with a check in the envelope, and without."""
    out = {}
    for column, outcome in (("no_payment", Outcome(kind="refund", amount=1)), ("with_payment", Outcome(kind="owed", amount=1))):
        found = steps(name, outcome=outcome).mail
        ours, theirs = found["mail_to"].params["address"], KEYS[name]["mail"][column]
        if ours != theirs:
            out[column] = ours, theirs
        if column == "no_payment" and (street := re.search(r"Submission Processing Center, .*?, ([A-Z][\w ]+), [A-Z]{2} \d{5}",
                                                           words(name, "mail_notes"))):
            if found["private_delivery"].params["center"] != street[1]:
                out["private_delivery"] = found["private_delivery"].params["center"], street[1]
    return out


def _dates(name):
    found = steps(name).dates
    code = "refund_claim" if KEYS[name]["goal"] == "amend" else "return_due"
    ours, theirs = found[code].params["date"], KEYS[name]["due"].isoformat()
    out = {} if ours == theirs else {"due": (ours, theirs)}
    if "extended_due" in found and found["extended_due"].params["date"] != "2026-10-15":  # "six more months to file"
        out["extended"] = found["extended_due"].params["date"], "2026-10-15"
    return out


def _keeping(name):
    step, text = steps(name).keep["keep_copy"].params, words(name, "keep")
    out = {}
    if (step["years"], step["years_from_payment"]) != (3, 2) or not re.search(r"(3|three) years .*(2|two) years", text):
        out["years"] = (step["years"], step["years_from_payment"]), text
    if ("payment_proof" in step["what"]) != bool(re.search(r"copy of the check", text)):
        out["payment_proof"] = "payment_proof" in step["what"], text
    return out


ASPECTS = {"forms": _forms, "cells": _cells, "by_hand": _by_hand, "statements": _statements, "order": _order,
           "papers": _papers, "signing": _signing, "paying": _paying, "mailing": _mailing, "dates": _dates,
           "keeping": _keeping}


# ── the tests ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("name", KEYS)
def test_the_packet_is_the_key(name, aspect):
    allowed = {place: said for (who, what, place), said in BOTH_ALLOWED.items() if (who, what) == (name, aspect)}
    assert keys.unsettled(ASPECTS[aspect](name), allowed) == {}


def test_the_number_of_the_car_is_left_for_the_pen():
    ours, theirs = _cells("pk_overtime_car")["sched_1a.22a.i"]
    assert (ours, theirs) == (None, "1ZZFAKE03SZ000001")
    assert keys.for_the_pen(material("pk_overtime_car")[0]) == {"sched_1a.22a.i": "vehicle_number"}


def test_the_form_w2_goes_along_only_when_a_change_rests_on_it():
    """i1040x (Rev. 12-2025) p. 11: "a copy of any Form W-2 ... that supports changes made on this return"."""
    packet, outcome, told = material(AMENDED)
    was = packet.filed.forms["f1040"].lines
    right = {line: cell.amount for line, cell in packet.computed.forms["f1040"].items()}

    def needed(**changed):
        lines = {line: entry.model_copy(update={"amount": changed.get(f"l{line}", right.get(line, 0))})
                 for line, entry in was.items()}
        first = packet.filed.model_copy(update={"forms": {"f1040": packet.filed.forms["f1040"].model_copy(update={"lines": lines})}})
        found = filing_steps(packet.model_copy(update={"filed": first}), stamp=[], outcome=outcome, state="NY", foreign=False,
                             paid_online=False, deposit=False, **told)
        return next(step for step in found.assemble if step.code == "attach_income_forms").needed

    assert needed(l25a=6200, l25d=6200, l33=6200) and needed(l1a=10)  # box 2, box 1
    assert not needed(l12e=10, l14=10, l15=10, l16=10)  # the standard deduction, which no document has a part in
    assert not needed(l15=10)  # a slip in the arithmetic


@pytest.mark.parametrize("name", KEYS)
def test_no_cell_waits_for_an_answer(name):
    assert keys.waiting(material(name)[0]) == {}


def test_the_explanation_says_what_the_key_wants():
    """steps_residents.yaml, ``explain``: "which line changes, from which amount to which, why, and which paper proves it"."""
    ours, theirs = _cells(AMENDED)["f1040x.explanation"]
    for fact in ("line 12", "$6,200", "$6,800", "$600", "Form W-2", "box 2"):
        assert fact in ours and fact in theirs, fact


# ── the general rules of the same people ─────────────────────────────────────
RULES = yaml.safe_load((keys.KEYS / "residents" / "steps_residents.yaml").read_text(encoding="utf-8"))
CELLS = yaml.safe_load((keys.KEYS / "residents" / "cells_residents.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name, table", [("pk_single", "form_1040"), (AMENDED, "form_1040x")])
def test_every_state_has_the_address_of_the_key(name, table):
    packet, _, told = material(name)
    seen = []
    for row in RULES["mailing"][table]:
        for state in row["live_in"] if isinstance(row["live_in"], list) else [None]:
            for column, kind in (("no_payment", "refund"), ("with_payment", "owed")):
                found = filing_steps(packet, stamp=[], outcome=Outcome(kind=kind, amount=1), state=state, foreign=state is None,
                                     paid_online=False, deposit=True, **told)
                address = next(step.params["address"] for step in found.mail if step.code == "mail_to")
                assert address == row.get(column, row.get("any")), (state, column)
            seen.append(state)
    assert len(seen) == len(set(seen)) == 52  # 50 states, the District of Columbia, and abroad


def test_the_sequence_numbers_are_those_of_the_key():
    (rule,) = (rule["do"] for rule in RULES["putting_together"] if rule["id"] == "order_numbers")
    theirs = {_in_hand(text): text.rpartition(" = ")[2] for text in rule.partition(". Any other")[0].split(", ")}
    ours = {pack: number for pack, number in SEQUENCE[2025].items() if pack in theirs}
    assert {pack: theirs[pack] for pack in ours} == ours
    assert ours.keys() == CELLS.keys() - {"f1040", "f1040x"}
    assert theirs["schedule_eic"] == _EIC_SEQUENCE[2025]


@pytest.mark.parametrize("form", CELLS)
def test_the_key_and_the_program_know_the_same_cells(form):
    """Every text cell and checkbox of these forms has a line in the key's table and a rule in the program's."""
    shapes = [re.escape(name).replace("NN", r"\d\d").replace("_N", r"_\d+").replace(r"\.N", r"\.\d") for name in CELLS[form]]
    ours = cell_rules(2025, form)
    assert [line for line in ours if not any(re.fullmatch(shape, line) for shape in shapes)] == []
    assert [shape for shape in shapes if not any(re.fullmatch(shape, line) for line in ours)] == []


@pytest.mark.parametrize("name", KEYS)
def test_the_paper_has_what_was_compared(name, tmp_path):
    """Typeset on the official blanks: no cell more and none less than the comparison looked at."""
    packet = material(name)[0]
    packs = [federal_pack(sheet.pack, packet.year) for sheet in packet.sheets]
    if any(cached_blank_path(pack.source_url, pack.pdf_sha256) is None for pack in packs):
        pytest.skip("an official blank is not on this computer")
    done = typeset(packet, keys.personal(KEYS[name]), folder=tmp_path / "work")
    assert done.packet == packet
    compared = keys.on_paper(packet, keys.personal(KEYS[name]))
    assert {key: set(sheet.printed) for key, sheet in done.sheets.items()} == {k: set(v) for k, v in compared.items()}
    assert [(check.form, check.lines) for check in done.checks if check.status == "FAIL"] == []
