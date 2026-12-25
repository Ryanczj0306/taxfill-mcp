"""The packet against the finished paper of nonresidents, split years and a corrected return, worked by hand by somebody who
had not seen the program (``data/paper_keys/nonresidents``, and its README).

Each person's packet is made from the facts of the key, or of the hand case it names, with the key's answers to what only
the paper asks. Then everything is held against the key: the sheets and their order, every cell both ways, pages of our own,
what is left for the pen, papers to attach, signatures, payment, address and days. Nothing is made alike to pass. Where the
key tells something in sentences, a table here says it in the program's words and quotes the sentence, and the quotation is
looked up in the key. Every difference was settled from the official text; where one side was wrong it was
corrected, a key with a note in it. What is left is in :data:`BOTH_ALLOWED`: what the program says, and why that is as good.

The official texts named there were read on 2026-12-23: Instructions for Form 1040-NR, 1040 (2025), 1040-X (Rev. December
2025) and 8233 (Rev. December 2025), Pub. 519 (2025), the forms, and irs.gov, File an amended return."""
import copy
import re
import tempfile
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import pytest
import test_checkup as filed_before
from paper_keys_support import (
    KEYS,
    compare_cells,
    compare_forms,
    for_the_pen,
    hand_case_cells,
    load,
    on_paper,
    personal,
    unsettled,
    waiting,
)

import hand_cases
from taxfill_core.checkup import FilingHistory, amendment_draft
from taxfill_core.compute.models import Outcome
from taxfill_core.compute_return import compute_return, facts_from_workspace
from taxfill_core.filing_steps import filing_steps
from taxfill_core.packet import CELL_RULES, build_packet
from taxfill_core.packet_models import PacketError, PaperAnswers
from taxfill_core.packet_pdf import _laid_out, typeset  # _laid_out: private in core, the words of a page of our own
from taxfill_core.paper_questions import PAPER_QUESTIONS, read_paper_answer
from taxfill_core.schemas.profile import Profile

ALL = load("nonresidents")
NOT_COVERED = {"pk_fica_claim"}  # Forms 843 and 8316: a claim of its own, and no packet has them
PEOPLE = [name for name in ALL if name not in NOT_COVERED]
TREATY = ["pk_nr_china_h1b", "pk_nr_two_jobs"]
SPLIT = ["pk_split_arrival", "pk_split_choice"]
AMENDED = "pk_amended_nr"

# ── the facts of the key that no hand case has ───────────────────────────────
# Day of mailing. The key names it for two of them; the others are in time, and nothing on their paper goes by the day.
MAILED = {"pk_split_choice": date(2026, 6, 10), AMENDED: date(2027, 1, 11)}
# "left on June 10, came back on July 1", where the hand case has only a number of days; and the trips of the amended return.
TRIPS = {"pk_nr_gains": [{"left": "2025-06-10", "returned": "2025-07-01"}],
         AMENDED: [{"left": "2023-12-20", "returned": "2024-01-14"}]}
# "sale 1", "sale 2": what was sold, and when. The hand case has the prices.
SALES = [{"box_1a": "100 sh. Sample Motors Inc.", "box_1b": "03/11/2024", "box_1c": "08/20/2025"},
         {"box_1a": "50 sh. Example Foods Corp.", "box_1b": "01/15/2025", "box_1c": "09/05/2025"}]
PAYERS = {"pk_nr_china_h1b": ["Example Robotics LLC"], "pk_nr_two_jobs": ["Example State University", "Sample Holdings Inc."]}


def _school(where, area, program):
    place = {"address": f"1 Campus Way, {where}", "phone": f"{area}-555-0110"}
    return {"school": [{"name": "Example State University", **place}],
            "program_director": [{"name": f"Dr. Alex Sample, Director, {program}", **place, "phone": f"{area}-555-0111"}]}


# ``paper_facts`` as answers. "No" is what all of them say to these.
NO = dict.fromkeys(("digital_assets", "green_card_applied", "us_citizen_before", "green_card_before", "green_card_steps",
                    "presidential_fund", "treaty_taxed_abroad", "treaty_competent_authority"), False) | {
    "other_citizenships": []}
LAST_YEAR = {"last_return": [{"year": 2024, "form": "1040-NR"}]}
ANSWERS = {
    "pk_nr_opt": {"tax_residence": "Brazil", **LAST_YEAR, **_school("Atlanta, GA 30302", 404, "M.S. in Analytics")},
    "pk_nr_china_h1b": {
        "tax_residence": "China", "passport_country": "China", **LAST_YEAR,
        "treaty_months_claimed": 16,  # "September to December, 4 months" of 2023 and "all 12 months" of 2024
        "services_described": "Software engineer, practical training in my field of study (OPT, then the cap-gap extension)",
        **_school("San Jose, CA 95112", 408, "M.S. in Software Engineering")},
    "pk_nr_two_jobs": {
        "tax_residence": "China", "passport_country": "China", "last_return": [], "treaty_months_claimed": 0,
        "services_described": "Assistant in the library of Example State University",
        **_school("Los Angeles, CA 90015", 213, "M.S. in Finance")},
    "pk_nr_dividends": {
        "tax_residence": "Brazil", **LAST_YEAR, **_school("College Station, TX 77843", 979, "B.S. in Biology")},
    "pk_nr_gains": {"tax_residence": "India", **LAST_YEAR, **_school("Dallas, TX 75205", 214, "M.S. in Data Science")},
    "pk_split_arrival": {"tax_residence": "Brazil", "last_return": [], "main_home_in_us": True},
    "pk_split_choice": {"tax_residence": "Brazil", "last_return": []},
    AMENDED: {"tax_residence": "China", **LAST_YEAR, **_school("San Jose, CA 95112", 408, "M.S. in Software Engineering")},
}
# The first return of the amended one: ``filed_before`` of the key, line by line.
FIRST_RETURN = {**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), 84000), "12e": 15750, "14": 15750, "15": 68250,
                **dict.fromkeys(("16", "18", "22", "24"), 9935), **dict.fromkeys(("25a", "25d", "33"), 10500), "34": 565,
                "35a": 565}


def _case(name):
    """The facts as ``hand_cases`` reads them."""
    key = ALL[name]
    if key["case"]:
        case = copy.deepcopy(hand_cases.load(key["case"]))
        if name == "pk_nr_gains":
            for sale, more in zip(case["facts"]["documents"][1]["sales"], SALES, strict=True):
                sale.update(more)
        return case
    facts = copy.deepcopy(key["facts"])
    for person in facts["people"]:
        del person["trips"]  # TRIPS
        person |= {"born": "1998-01-01", "blind": False}  # the key does not say; nothing on a Form 1040-NR goes by either
    for document in facts["documents"]:
        del document["payer_ein"], document["payer_address"]
    del facts["answers"]["treaty_benefit_claimed"]  # "do_not_claim" is what ORDINARY answers
    return {"scope": "nonresident_wages", "facts": facts}


def _facts(name, day):
    with tempfile.TemporaryDirectory() as folder:
        _, _, ws = hand_cases.settle(_case(name), Path(folder))
        if name in TRIPS:
            presence = {"taxpayer": {"trips": TRIPS[name], "no_trips": False, "day_counts": {}}}
            ws.save_answers(profile=ws.load_profile(), interview={**ws.load_interview(), "presence": presence},
                            expected_revision=None)
        return facts_from_workspace(ws, today=day), Profile.model_validate(ws.load_profile())


@lru_cache
def person(name, own_words=None):
    """(the packet, what it brings or costs, the days of filing for ``filing_steps``)."""
    day = MAILED.get(name, date(2026, 4, 1))
    found, profile = _facts(name, day)
    assert found.problems == []
    facts = found.facts
    if name in PAYERS:
        facts = facts.model_copy(update={"documents": [
            d.model_copy(update={"payer": payer}) for d, payer in zip(facts.documents, PAYERS[name], strict=True)]})
    said = NO | ANSWERS[name]
    if "treaty_months_claimed" in said:
        said["treaty_months_claimed"] = [{"article": "20", "months": said["treaty_months_claimed"]}]
    paper = PaperAnswers(answers={
        f"taxpayer.{id_}": read_paper_answer(PAPER_QUESTIONS[id_], value) for id_, value in said.items()})
    extended = ALL[name]["paper_facts"].get("asked for more time to file", "no") != "no"
    if ALL[name]["goal"] == "file":
        done = compute_return(facts)
        return build_packet("file", facts, done, paper=paper, profile=profile), done.outcome, {
            "today": day, "history": FilingHistory(extended=extended)}
    before = ALL[name]["facts"]["filed_before"]
    was = filed_before.filed(**{f"l{line}": amount for line, amount in FIRST_RETURN.items()})
    told = FilingHistory(**filed_before.PLAIN, filed_on=date.fromisoformat(before["filed_on"]),
                         refund_received=before["refund"], payments=[])
    checked = filed_before.run(was, facts, told, today=day)
    draft = amendment_draft(checked, was, told)
    assert draft.missing == []
    left = draft.result.bottom_line
    return (build_packet("amend", facts, checked.computed, paper=paper, profile=profile, amendment=draft, filed=was,
                         explanation=own_words),
            Outcome(kind="owed" if left < 0 else "refund", amount=abs(left)),
            {"today": day, "history": told.model_copy(update={"extended": extended})})


def details(name):
    """With the address for line 4 of Form 8233: "address in China: none any more; the treaty statement gives the U.S.
    address". Form 8233's instructions (Rev. 12-2025), p. 4: "you can provide a U.S. address on line 4"."""
    typed = personal(ALL[name])
    if name in TREATY:
        at = typed.address
        typed = typed.model_copy(update={"home_address": f"{at.street}, Apt. {at.apt}, {at.city}, {at.state} {at.zip}"})
    return typed


@lru_cache
def steps(name, online):
    packet, outcome, days = person(name)
    done = filing_steps(packet, stamp=[], outcome=outcome, state=ALL[name]["contact"]["state"], foreign=False,
                        paid_online=online, deposit=bool(ALL[name]["bank"]), **days)
    return {step.code: step for _, section in done for step in section}


# ── what the key tells in sentences ──────────────────────────────────────────
def _in_key(name, *quotes):
    """The words stand in the key, whatever its line breaks."""
    text = " ".join((KEYS / "nonresidents" / f"{name}.yaml").read_text(encoding="utf-8").split())
    for quote in quotes:
        assert quote in text or quote.replace("'", "''") in text, (name, quote)


UNSIGNED_8843 = "the signature on page 2 belongs only to a form that is filed by itself"
SIGNED = {  # {form or page: signed or not}, and the words
    "pk_nr_opt": ({"f1040nr": True, "f8843": False}, "Ravi signs and dates Form 1040-NR.", UNSIGNED_8843),
    "pk_nr_china_h1b": ({"f1040nr": True, "f8843": False}, "Wei signs and dates Form 1040-NR. Nothing else in the packet is "
                        "signed."),
    "pk_nr_two_jobs": ({"f1040nr": True, "f8843": False}, "Ning signs and dates Form 1040-NR. Nothing else in the packet is "
                       "signed."),
    "pk_nr_dividends": ({"f1040nr": True, "f8843": False}, "Ade signs and dates Form 1040-NR. Form 8843 is not signed"),
    "pk_nr_gains": ({"f1040nr": True, "f8843": False}, "Farah signs and dates Form 1040-NR. Form 8843 is not signed"),
    "pk_split_arrival": ({"f1040": True, "f1040nr": False}, "Igor signs and dates only Form 1040."),
    "pk_split_choice": ({"f1040": True, "f1040nr": False, "first_year_choice": True},
                        "Karl signs and dates Form 1040 and the statement of the First-Year Choice.",
                        "Do not sign the Form 1040-NR."),
    AMENDED: ({"f1040x": True, "f1040nr": True, "f8843": False}, "The person signs and dates Form 1040-X",
              "is signed and dated too; Form 8843 behind it is not"),
}
_FRONT = "One copy of Form W-2 (Copy B) to the front of Form"
ATTACHED = {  # {kind of document: the sheet whose front it goes to, None: kept at home}
    "pk_nr_opt": ({"W-2": "f1040nr"}, 'One copy of Form W-2 ("Copy B, To Be Filed With'),
    "pk_nr_china_h1b": ({"W-2": "f1040nr"}, f"{_FRONT} 1040-NR"),
    "pk_nr_two_jobs": ({"W-2": "f1040nr"}, "One copy (Copy B) of each of the two Forms W-2"),
    "pk_nr_dividends": ({"W-2": "f1040nr", "1042-S": "f1040nr"}, f"{_FRONT} 1040-NR",
                        "One copy of Form 1042-S (Copy C,"),
    "pk_nr_gains": ({"W-2": "f1040nr", "1099-B": None}, f"{_FRONT} 1040-NR", "Form 1099-B is not attached."),
    "pk_split_arrival": ({"W-2": "f1040", "1099-INT": None}, f"{_FRONT} 1040, at", "Form 1099-INT is not attached"),
    "pk_split_choice": ({"W-2": "f1040", "1099-INT": None}, f"{_FRONT} 1040, at", "Form 1099-INT is not attached"),
    AMENDED: ({"W-2": "f1040x"}, "One copy of Form W-2 to the front of Form 1040-X, not to the Form 1040-NR behind it"),
}


def _owes(amount, form):
    return {"owed": amount, "payee": "United States Treasury", "on_check": f"2025 Form {form}", "voucher": True}


PAID = {
    "pk_nr_opt": (_owes(357, "1040-NR"), "Amount 357, due April 15, 2026", 'payable to "United States Treasury"',
                  '"2025 Form 1040-NR"', "fill in the voucher Form 1040-V (2025)"),
    "pk_nr_china_h1b": ({"refund": 687, "to_account": True}, "The refund of 687 goes to the account"),
    "pk_nr_two_jobs": ({"refund": 751, "to_account": True}, "The refund of 751 goes to the account"),
    "pk_nr_dividends": ({"refund": 35, "to_account": True, "months": 6}, "The refund of 35 goes to the account",
                        "Allow up to 6 months"),
    "pk_nr_gains": (_owes(768, "1040-NR"), "Amount 768, due April 15, 2026", 'payable to "United States Treasury"',
                    '"2025 Form 1040-NR"', "fill in the voucher Form 1040-V (2025)"),
    "pk_split_arrival": (_owes(884, "1040"), "Amount 884, due April 15, 2026", 'payable to "United States Treasury"',
                         '"2025 Form 1040"', "fill in the voucher Form 1040-V (2025)"),
    "pk_split_choice": ({"refund": 673, "to_account": True}, "The refund of 673 goes to the account"),
    AMENDED: (_owes(2607, "1040-X"), "Amount 2,607", 'payable to "United States Treasury"', '"2025 Form 1040-X"',
              "Fill in the voucher Form 1040-V (2025)"),
}
BY_HAND = {  # beside signatures and the voucher: {what: its places}
    **dict.fromkeys(PEOPLE, ({},)),
    **dict.fromkeys(TREATY, ({"statement_details": {"passport_number", "status_expires"}},
                             "put in the real passport number and the real end date of the status")),
    "pk_nr_gains": ({"india_standard_deduction": {"12"}},
                    'Write "Standard Deduction Allowed Under U.S.-India Income Tax Treaty" in the space to the left of line 12'),
}
# {page: {point: (words of the key's ``must_say``, what has to stand on our page)}}
_WAGES = {
    "whose": ("Name, address and social security number on the page",
              ["{name}", "{number}", "Address in the United States (5): {street}, Apt. {apt}, {city}, {state} {zip}"]),
    "treaty": ("The treaty and the article: United States and China, Article 20(c)",
               ["income tax treaty between the United States and the People's Republic of China",
                "Country of residence (12d): China"]),
    "paragraph": ("The treaty and the article: United States and China, Article 20(c)", ["20(c)"]),
    "at_arrival": ("on the date of arrival", ["I was a resident of the People's Republic of China on the date of my arrival in the "
                                              "United States. I am not a U.S. citizen."]),
    "solely": ("solely for the purpose of education or training", ["solely for the purpose of my education or training"]),
    "limit": ("in an amount not over 5,000 for the tax year", ["not in excess of $5,000 for any tax year"]),
    "only_as_long": ("only for the time reasonably necessary", ["reasonably necessary to complete the education or training"]),
    "status": ("Visa when the pay was earned: F-1, student.", ["F-1; H-1B since October 1, 2025", "current status expires",
                                                              "Country issuing passport (7a): China", "Passport number (7b):"]),
    "no_address": ("so the U.S. address is given", ["Permanent residence address (4): {street}, Apt. {apt}, {city}, {state} {zip}"]),
    "form_8233_not_given": ("no Form 8233 was given to the", ["did not give"]),
    "no_foreign_number": ("o foreign tax number", ["no foreign tax"]),
    "state_tax": ("The same for the state tax", ["state income tax"]),
}
POINTS = {
    "pk_nr_china_h1b": {"treaty_wages": {
        **_WAGES,
        "amounts": ("The exempt amount, 5,000, and the pay it comes from, 72,000",
                    ["(11b): $72,000", "(12c): $5,000", "Employer: Example Robotics LLC"]),
        "period": ("72,000 earned January 1 to September 30, 2025", ["September 30, 2025"]),
        "work": ("software engineer, practical training in the field of study", ["Software engineer, practical training"]),
        "arrived": ("He arrived in the United States on August 15, 2021", ["August 15, 2021"]),
        "bridge": ("98,000 less 5,000 is 93,000 on line 1a", ["93,000"]),
    }},
    "pk_nr_two_jobs": {"treaty_wages": {
        **_WAGES,
        "amounts": ("The exempt amount, 4,100, which is all of the pay of the campus job",
                    ["(11b): $4,100", "(12c): $4,100", "Employer: Example State University"]),
        "period": ("January to May 2025", ["May"]),
        "work": ("assistant in the university library", ["Assistant in the library"]),
        "arrived": ("Arrived in the United States on August 17, 2022", ["August 17, 2022"]),
        "bridge": ("less 4,100 is 26,000 on line 1a", ["26,000"]),
    }},
    "pk_split_arrival": {"nonresident_part": {}},
    "pk_split_choice": {"nonresident_part": {}, "first_year_choice": {
        "whose": ("Name and address (Pub. 519 (2025) p. 11", ["{name}", "{number}", "{street}, Apt. {apt}, {city}, {state} {zip}"]),
        "choice": ("he is making the first-year choice for 2025, as a signed declaration",
                   ["I declare that I am making the first-year choice", "Your signature"]),
        "before": ("That he was not a resident in 2024.", ["I was not a resident of the United States in 2024."]),
        "after": ("he is a resident under the substantial presence test in 2026",
                  ["I am a resident of the United States under the substantial presence test in 2026."]),
        "days": ("161 days from January 1 through June 10, 2026", ["2026: 161 (through June 10, 2026)"]),
        "periods": ("October 1 through October 31, 2025. The period of continuous presence: October 1 through December 31, 2025",
                    ["October 1, 2025 through October 31, 2025", "October 1, 2025 through December 31, 2025"]),
        "absences": ("that he treats as days of presence: none", ["treating as days of presence: none."]),
    }},
}
EXPLAINED = {  # Form 1040-X, Part II: what the key says there, and what the program's draft has to say of it
    "reason": ("I was a nonresident alien for all of 2025.", ["I was a nonresident alien for 2025"]),
    "replaced": ("The correct return, Form 1040-NR marked", ["Form 1040-NR attached, in place of the original Form 1040"]),
    "figures": ("Taxable income goes from $68,250 to $80,100 and tax from $9,935 to $12,542",
                ["15,750 -> 3,900", "68,250 -> 80,100", "9,935 -> 12,542", "0 -> 2,042"]),
    "days_not_counted": ("Only 92 days count, fewer than 183.", ["92"]),
    "refund_goes_back": ("so I owe $2,042 plus $565, which is $2,607", ["owe 2,607"]),
}


# ── the comparisons: {place: (program, key)} of what differs ─────────────────
def _differ(ours, theirs):
    return {place: (ours.get(place), theirs.get(place)) for place in sorted({*ours, *theirs})
            if ours.get(place) != theirs.get(place)}


def _whole(name):
    """The key with the amounts of its hand case among its cells. Two names there are none of the pack: 16(f) and 16(g) of
    Schedule NEC are the sums of the columns, and the rows, which the key has, add up to them. Line 17(f) is printed inside
    ( ), so the cell takes the size without the sign."""
    key = copy.deepcopy(ALL[name])
    if not key["case"]:
        return key
    amounts, blank = hand_case_cells(key["case"])
    assert blank == {}
    sheets = {sheet["form"]: sheet for sheet in key["packet"]}
    if nec := amounts.get("sched_nec"):
        for column in "fg":
            rows = [amount for line, amount in sheets["sched_nec"]["cells"].items() if re.fullmatch(rf"16\.row\d\.{column}", line)]
            assert sum(rows) == nec.pop(f"16{column}", 0)
        if "17f" in nec:
            nec["17f"] = abs(nec["17f"])
    for form, lines in amounts.items():
        cells = sheets[form]["cells"]
        assert not {str(line) for line in cells} & lines.keys()
        cells |= lines
    return key | {"case": None}


def _forms(name):
    return compare_forms(person(name)[0], ALL[name])


def _cells(name):
    return compare_cells(person(name)[0], _whole(name))[0]


def _open_places(name):
    """No cell of a form may wait: the key answers every question, and its pen has other work (BY_HAND)."""
    packet = person(name)[0]
    return {place: (why, None) for place, why in (for_the_pen(packet) | waiting(packet)).items()}


def _words_of(name, code):
    packet = person(name)[0]
    page = next((page for page in packet.statements if page.code == code), None)
    if page is None:
        return None
    return " ".join(word for paper in _laid_out(page, packet, details(name), False) for *_, word in paper.words)


def _said(name, points, text):
    who, at = ALL[name]["people"]["taxpayer"], ALL[name]["contact"]
    data = {**at, "name": f"{who['first']} {who['last']}", "number": who["ssn"].replace("-", "")}
    return {point: ("missing", quote) for point, (quote, wanted) in points.items()
            if not all(words.format(**data) in text for words in wanted)}


def _statements(name):
    ours, theirs = {page.code for page in person(name)[0].statements}, POINTS.get(name, {})
    out = {code: (code in ours or None, code in theirs or None) for code in ours ^ theirs.keys()}
    for code in ours & theirs.keys():
        out |= {f"{code}.{point}": sides for point, sides in _said(name, theirs[code], _words_of(name, code)).items()}
    if name == AMENDED:
        out |= {f"explanation.{point}": sides for point, sides in _said(name, EXPLAINED, person(name)[0].explanation).items()}
    return out


def _by_hand(name):
    def places(entries):
        return {f"{code}.{place}": True for code, at in entries.items() for place in at or {"yes"}}

    packet = person(name)[0]
    ours = {entry.code: {at.line for at in entry.at} for entry in packet.by_hand if entry.code != "signature"}
    return _differ(places(ours), places(BY_HAND[name][0]))


def _signed(name):
    found = steps(name, True)
    signs = found["sign_by_hand"].params
    assert signs["people"] == ["taxpayer"] and signs["page"] == 2
    ours = {signs["form"]: True} | dict.fromkeys(found["leave_unsigned"].params["forms"], False)
    if "sign_statement" in found:
        ours[found["sign_statement"].params["statement"]] = True
    if "updated_return_signature" in found:
        assert not found["updated_return_signature"].needed
        ours[found["updated_return_signature"].params["form"]] = "not asked for"
    return _differ(ours, SIGNED[name][0])


def _attached(name):
    """A step names every kind of paper that goes to the front. Which of them there are, the documents say."""
    told = steps(name, True)["attach_income_forms"].params
    front = {entry["form"]: entry["copy"] for entry in told["front"]}
    if_withheld = {entry["form"] for entry in told["if_withheld"]}
    ours = {}
    for document in person(name)[0].facts.documents:
        withheld = float(document.boxes.get("7a" if document.kind == "1042-S" else "4") or 0) > 0
        goes = document.kind in front or withheld and document.kind.partition("-")[0] in if_withheld
        ours[document.kind] = told["form"] if goes else None
    assert (front["W-2"], front["1042-S"]) == ("B", "C")
    return {kind: sides for kind, sides in _differ(ours, ATTACHED[name][0]).items()}


def _pay(name):
    _, outcome, _ = person(name)
    ours, found = {outcome.kind: outcome.amount}, steps(name, False)
    if outcome.kind == "owed":
        check = found["pay_by_check"].params
        assert check["amount"] == steps(name, True)["pay_online"].params["amount"] == outcome.amount
        ours |= {"payee": check["payee"], "on_check": check["note"], "voucher": "voucher" in found}
        assert "voucher" not in steps(name, True)  # "Then no voucher"
    else:
        ours |= {"to_account": "refund_deposit" in found, "months": found["follow_refund"].params["most_months"]}
    return _differ(ours, PAID[name][0])


def _mail(name):
    """The program writes the last line of an address outside a table of states "U.S.A.", the instructions "USA"."""
    key = ALL[name]["mail"]
    ways = {"no_payment": True} | ({"with_payment": False} if person(name)[1].kind == "owed" else {})
    if len(ways) == 1:
        assert key["use"].startswith("no_payment")
    ours = {}
    for way, online in ways.items():
        ours[way] = [line.replace("U.S.A.", "USA") for line in steps(name, online)["mail_to"].params["address"]]
    # steps_nonresidents.yaml, mailing: "A split-year return for 2025 goes only on paper."
    return _differ(ours | {"only_on_paper": "paper_only" in steps(name, True)},
                   {way: key[way] for way in ways} | {"only_on_paper": name in SPLIT})


def _dates(name):
    key, found = ALL[name], steps(name, True)
    day = {code: found[code].params["date"] for code in ("return_due", "extended_due", "refund_claim")
           if code in found}
    ours = {"due": day.get("refund_claim" if name == AMENDED else "extended_due" if person(name)[2]["history"].extended else "return_due")}
    theirs = {"due": key["due"] and str(key["due"])}
    if "not_before" in key:
        theirs["not_before"], first = str(key["not_before"]), key["not_before"]
        first = first if isinstance(first, date) else date.fromisoformat(first)
        early, in_time = (_facts(name, on)[0].problems for on in (first - timedelta(days=1), first))
        assert [problem.code for problem in early] == ["first_year_choice_not_available"]
        ours["not_before"] = theirs["not_before"] if not in_time else None
    if name not in SPLIT:  # steps_nonresidents.yaml, last_days: "first return of a nonresident who wants deductions"
        code = "deductions_day_corrected" if name == AMENDED else "deductions_last_day"
        ours["deductions"], theirs["deductions"] = found[code].params["date"], "2027-08-15"
        assert found[code].needed == (name != AMENDED)  # the key's doubt: no text says that it holds for a corrected return
    if person(name)[1].kind == "refund" and name not in SPLIT:  # the same list: "first return that only brings money back"
        ours["refund_claim"], theirs["refund_claim"] = day.get("refund_claim"), "2029-04-17"
    return _differ(ours, theirs)


def _keep(name):
    kept = steps(name, True)["keep_copy"].params
    ours = {"years": kept["years"], "years_from_payment": kept["years_from_payment"], "papers": {"return", "documents",
            "mailing_receipt"} <= set(kept["what"])}
    return _differ(ours, {"years": 3, "years_from_payment": 2, "papers": True})


ASPECTS = {"forms": _forms, "cells": _cells, "open": _open_places, "statements": _statements, "by_hand": _by_hand,
           "sign": _signed, "attach": _attached, "pay": _pay, "mail": _mail, "dates": _dates, "keep": _keep}

# ── what is not the same and need not be ─────────────────────────────────────
# {(person, aspect, place): (what the program says there, why that is as good as the key)}
DESIGNEE = (None, "nothing is ticked: the form has a box No, and i1040gi p. 65 asks for a tick only for Yes")
VISA = "'enter your visa type'; the examples have the words too, 'F-1 Academic Student' (i1040nr p. 45, Item E)"
CHANGE = ("Changed status from F-1 to H-1B on 10/01/25",
          "the date and the nature of the change (i1040nr p. 45, Item F); the model sentence begins like this")
ARTICLE = ("20", "'Enter the number of the treaty article', in the example '20' (i1040nr p. 46); the key's 20(c) says more, and so "
                 "does the statement behind it")
ZERO = (0, "the key calls a 0 as good on lines 1z and 9; no text says that a line without an amount stays empty")
SPLIT_PAGE = (None, "the key itself calls this page not required (Pub. 519 p. 48: Form 1040-NR is the statement)")
SELF_SAID = ("missing", "more than Form 8233 asks for, and the key says so of its bridges between the papers")
NO_NUMBER = "'Foreign tax identification number, if any' (Form 8233 line 3): the key says none, the page has a line for it"
BOTH_ALLOWED = {
    **{(name, "cells", f"{'f1040' if name in SPLIT else 'f1040nr'}.third_party_designee.no"): DESIGNEE for name in PEOPLE},
    **{(name, "cells", "sched_oi.e"): ("F-1" if name in ("pk_nr_opt", "pk_nr_dividends", "pk_nr_gains") else "H-1B", VISA)
       for name in PEOPLE},
    **{(name, "cells", "sched_oi.f.details"): CHANGE for name in (*TREATY, AMENDED)},
    **{(name, "cells", "sched_oi.treaty_1.article"): ARTICLE for name in TREATY},
    **{(name, "cells", f"f1040nr.{line}"): ZERO for name in SPLIT for line in ("1a", "1z", "9", "11a", "11b", "14", "15")},
    ("pk_nr_dividends", "cells", "f1040nr.14"): (0, "'Add lines 12 through 13c' of nothing: 0 or empty"),
    (AMENDED, "cells", "f1040x.explanation"): (
        "Form 1040-NR attached, in place of the original Form 1040: I was a nonresident alien for 2025. Total deductions (line "
        "14): 15,750 -> 3,900 (-11,850). Taxable income: 68,250 -> 80,100 (+11,850). Tax (line 16): 9,935 -> 12,542 (+2,607). "
        "Total tax (line 24): 9,935 -> 12,542 (+2,607). Overpaid (line 34): 565 -> 0 (-565). Amount you owe (line 37): 0 -> "
        "2,042 (+2,042). Counting the overpayment of 565 on the original return, I owe 2,607 with this amended return.",
        "a draft, which the person's own words replace; EXPLAINED holds its facts against the key's"),
    **{(name, "statements", "nonresident_part"): SPLIT_PAGE for name in SPLIT},
    **{(name, "statements", f"treaty_wages.{point}"): SELF_SAID for name in TREATY
       for point in ("period", "form_8233_not_given", "bridge", "state_tax")},
    **{(name, "statements", "treaty_wages.no_foreign_number"): ("missing", NO_NUMBER) for name in TREATY},
    **{(name, "by_hand", "statement_details.foreign_tax_id"): (True, NO_NUMBER) for name in TREATY},
    (AMENDED, "statements", "explanation.days_not_counted"): ("missing", "'the reason you are filing' (i1040x p. 2) is there"),
    (AMENDED, "sign", "f1040nr"): (
        "not asked for", "i1040x p. 11 asks for a signature on Form 1040-X; the key calls the second one the safe way, and a step "
                         "names it as good to have"),
}

# ── the tests ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("name", PEOPLE)
def test_the_packet_is_the_key(name, aspect):
    allowed = {place: said for (who, what, place), said in BOTH_ALLOWED.items() if (who, what) == (name, aspect)}
    assert unsettled(ASPECTS[aspect](name), allowed) == {}


def test_the_tables_quote_the_key():
    for table in (SIGNED, ATTACHED, PAID, BY_HAND):
        assert table.keys() == set(PEOPLE)
        for name, (_, *quotes) in table.items():
            _in_key(name, *quotes)
    for name, pages in POINTS.items():
        for points in pages.values():
            _in_key(name, *(quote for quote, _ in points.values()))
        assert len(pages) == len(ALL[name]["statements"])
    assert {name for name in PEOPLE if ALL[name]["statements"]} == POINTS.keys()
    _in_key(AMENDED, *(quote for quote, _ in EXPLAINED.values()))
    for name in PEOPLE:
        _in_key(name, "3 years from the due date or the filing date, or 2 years from the payment")


@pytest.mark.parametrize("name", PEOPLE)
def test_the_key_answers_what_is_asked(name):
    """No question is left, and none of the answers is one that nobody asked for."""
    packet = person(name)[0]
    assert {q.key for q in packet.questions if q.state != "answered"} == set()
    assert ANSWERS[name].keys() <= {q.id for q in packet.questions}


def test_the_persons_own_explanation():
    """Part II in the key's words: they fit, stand there unchanged, and change nothing else."""
    words = next(sheet for sheet in ALL[AMENDED]["packet"] if sheet["form"] == "f1040x")["cells"]["explanation"]
    packet = person(AMENDED, words)[0]
    ours, draft = (on_paper(each, details(AMENDED)) for each in (packet, person(AMENDED)[0]))
    assert packet.statements == [] and ours["f1040x"].pop("explanation") == words != draft["f1040x"]["explanation"]
    assert ours == {form: {line: said for line, said in cells.items() if line != "explanation"} for form, cells in draft.items()}


@pytest.mark.parametrize("name", PEOPLE)
def test_the_printed_sheets_say_what_was_compared(name, tmp_path):
    """The official blanks filled: the same cells, and every check of the forms holds."""
    packet = person(name)[0]
    try:
        done = typeset(packet, details(name), folder=tmp_path / "work")
    except PacketError as error:
        if error.code != "blank_needed":
            raise
        pytest.skip(f"blanks are not cached: {error.params['forms']}")
    assert done.packet == packet
    for key, cells in on_paper(packet, details(name)).items():
        printed = done.sheets[key].printed
        assert printed.keys() == cells.keys()
        for line, value in cells.items():
            if isinstance(value, bool) or not isinstance(value, int):
                assert printed[line] == value or printed[line] == " ".join(str(value).split()), (key, line)
            else:
                assert int(printed[line].replace(",", "")) == value, (key, line)
    assert [check for check in done.checks if check.status == "FAIL"] == []


def test_what_no_packet_covers():
    """Taking one of them off is progress. pk_fica_claim: Forms 843 and 8316, a claim apart from every return. Form 4868 of
    pk_split_choice went out two months before the return."""
    forms = {sheet["form"] for name in NOT_COVERED for sheet in ALL[name]["packet"]}
    forms.add(ALL["pk_split_choice"]["earlier_mailing"]["form"])
    assert forms == {"f843", "f8316", "f4868"} and not forms & CELL_RULES[2025].keys()
