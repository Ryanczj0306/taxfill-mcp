"""The estimates of 2026 against eight keys that somebody who had not seen the program worked by hand from the forms and
instructions of 2026 (``data/paper_keys/2026/``, and the README there).

Each packet is made from the facts of the key, or of the hand case it names, on the day the key was written, with the key's
answers to what only the paper asks. Held against the key: the sheets and their order, every cell both ways, what only the
person can say, what is left for the pen, the page of our own, the stamp on every page, and what comes before the real
return. Every difference was settled on 2026-12-24 from the official text; where one side was wrong it was corrected.
:data:`BOTH_ALLOWED` has what is left: what the program says there, and why that is as good as the key. A difference that is
not in it fails, and so does an entry that is no longer true. All data is invented."""
import re
import tempfile
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import pytest
import test_packet_2026 as estimates

import hand_cases
from paper_keys_support import (
    KEYS,
    compare_cells,
    compare_forms,
    either_way,
    for_the_pen,
    load,
    on_paper,
    personal,
    unsettled,
    waiting,
)
from taxfill_core.compute_return import compute_return, facts_from_workspace
from taxfill_core.filing_steps import filing_steps
from taxfill_core.filler import PLANNING_STAMP, REHEARSAL_STAMP
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import PacketError, PaperAnswers
from taxfill_core.packet_pdf import _laid_out, bind, typeset  # _laid_out: private in core, the words of a page of our own
from taxfill_core.paper_questions import PAPER_QUESTIONS, read_paper_answer
from taxfill_core.schemas.profile import Profile
from taxfill_core.stamp import stamp_check

ALL = load("2026")
SINGLE, FAMILY, ITEMIZERS, TIPS, ACCOUNT, CHINA, INDIA, H1B = (f"pk26_{name}" for name in (
    "single", "family_held_back", "itemizers", "tips_overtime", "h1b_foreign_account", "china_student",
    "india_student_dividends", "f1_to_h1b"))
ABROAD = (CHINA, INDIA, H1B)

# ── the facts ────────────────────────────────────────────────────────────────
# What the key tells in sentences, in the words of ``hand_cases``: people, how the return is filed, more answers. Only of the
# four that have no hand case; names, birth dates and documents are the key's own.
_YEARS = {"2024": 366, "2025": 365, "2026": 365}
_ASHA = {"status": "citizen of India, H-4"}  # an H-4 that nobody typed in: line 8 of Schedule 3-A stays a question
TOLD = {
    FAMILY: ("married filing jointly", {"status": "citizen of India, H-1B", "visa_timeline": ["H-1B from 2019-10-01 on"],
                                        "days_in_us": _YEARS}, {}),
    TIPS: ("single", {"status": "U.S. citizen"}, {"tips_customers_chose_to_give": 12600 + 8600}),
    ACCOUNT: ("single", {"status": "citizen of India, H-1B", "days_in_us": _YEARS, "visa_timeline": [
        "F-1 from 2021-08-15 to 2023-09-30", "H-1B from 2023-10-01 on"]}, {}),
    INDIA: ("single", {"citizen_and_resident_of": "India", "visa_timeline": ["F-1 from 2024-08-10 on"],
                       "days_in_us": {"2024": 144, "2025": 365, "2026": 365}},
            {"claims_india_article_21_2_standard_deduction": True}),
}
# And what ``hand_cases`` has no words for: answers to the calculator, and a trip whose days are known.
SAID = {
    FAMILY: {"citizen_or_qualified_alien": False},
    ACCOUNT: {"foreign_accounts_over_10000": True, "foreign_account_income": False},
    INDIA: {"treaty_investment_rates": "claim", "worked_outside_us": False},
}
TRIPS = {INDIA: [{"left": "2026-05-20", "returned": "2026-08-10"}]}
PAYERS = {CHINA: ["Example Triangle University"], H1B: ["Example Lakefront Software LLC", "Example Prairie Systems Inc"]}


def _school(name, where, area, program):
    place = f"1 Campus Way, {where}"
    return {"school": [{"name": name, "address": place, "phone": f"{area}-555-0190"}], "program_director": [
        {"name": f"Dr. Alex Sample, Director, {program}", "address": f"{name}, {place}", "phone": f"{area}-555-0191"}]}


# ``paper_facts`` as answers. "No" is what all of them say to these.
_STUDENT = dict.fromkeys(("green_card_applied", "us_citizen_before", "green_card_before", "green_card_steps"), False) | {
    "other_citizenships": []}
ANSWERS = {
    SINGLE: {"presidential_fund": False},
    FAMILY: {"presidential_fund": False, "spouse.presidential_fund": False,
             **{f"dependent_{i}.full_time_student": True for i in (2, 3)},  # of the first, who is 20, the calculator asks it
             **{f"dependent_{i}.permanently_disabled": False for i in (1, 2, 3)}},
    ITEMIZERS: {"presidential_fund": False, "spouse.presidential_fund": True},
    TIPS: {"presidential_fund": True},
    ACCOUNT: {"presidential_fund": False, "foreign_account_countries": [{"country": "India"}]},
    CHINA: {**_STUDENT, "tax_residence": "China", "passport_country": "China", "last_return": [],
            "treaty_months_claimed": [{"article": "20", "months": 0}], "treaty_taxed_abroad": False,
            "treaty_competent_authority": False, "services_described": "Research assistant in the laboratory of my doctoral program",
            **_school("Example Triangle University", "Raleigh, NC 27695", 919, "Ph.D. in Materials Science")},
    INDIA: {**_STUDENT, "tax_residence": "India", "last_return": [{"year": 2025, "form": "1040-NR"}],
            **_school("Example North Lakes University", "Denton, TX 76203", 940, "M.S. in Information Science")},
    H1B: {**_STUDENT, "tax_residence": "Brazil", "last_return": [],
          **_school("Example Great Lakes University", "Chicago, IL 60616", 312, "B.S. in Computer Science")},
}


def _case(name):
    """The facts as ``hand_cases`` reads them: of the hand case, or of the key itself."""
    key = ALL[name]
    if key["case"]:
        return hand_cases.load(key["case"])
    status, me, more = TOLD[name]
    who = key["people"]
    grown = [(who["taxpayer"], me), *([(who["spouse"], _ASHA)] if "spouse" in who else [])]
    people = [{"name": each["first"], "born": each["born"], "blind": False, "ssn": "valid for work, issued before the due date",
               **told} for each, told in grown]
    people += [{"name": child["first"], "born": child["born"], "relationship": "child, dependent, 12 months, U.S. citizen, SSN "
                f"valid for work{', full-time college student' if child['born'] < '2008' else ''}"}
               for child in who.get("dependents", ())]
    return {"scope": "nonresident" if key["form"] == "1040-NR" else "resident", "facts": {
        "tax_year": 2026, "filing_status": status, "people": people,
        "documents": [_document(paper) for paper in key["facts"]["documents"]],
        "answers": {"can_be_claimed_as_dependent": False, "main_home_in_us_more_than_half_of_2026": True,
                    "citizen_or_work_authorized_when_filing": True, **more}}}


def _document(paper):
    """The interest from India comes on no Form 1099, and is entered as if it did: there is no other place for it."""
    boxes = {name: said for name, said in paper.items() if re.fullmatch(r"box_\d+[a-z]?(_income_code)?", name)}
    if "box_12" in boxes:
        boxes["box_12"] = [{"code": code, "amount": amount} for code, amount in boxes["box_12"].items()]
    form = paper["form"]
    if "no Form 1099" in form:
        form, boxes = "1099-INT", {"box_1": paper["interest_in_dollars"]}
    payer, = (paper[name] for name in ("employer", "payer", "withholding_agent") if name in paper)
    return {"form": form, "for": paper.get("for"), "payer": payer, **boxes}


@lru_cache
def material(name):
    """(facts, the calculator's return, profile), on the day the key was written."""
    with tempfile.TemporaryDirectory() as folder:
        _, _, ws = hand_cases.settle(_case(name), Path(folder))
        profile, interview = ws.load_profile(), ws.load_interview()
        interview["return_answers"] |= {f"taxpayer.{question}": answer for question, answer in SAID.get(name, {}).items()}
        if name in TRIPS:
            interview["presence"] = {"taxpayer": {"trips": TRIPS[name], "no_trips": False, "day_counts": {}}}
        for row in profile["income_documents"]:
            if name == ACCOUNT and row["kind"] == "foreign account statement":
                row["status"] = "have"
        ws.save_answers(profile=profile, interview=interview, expected_revision=None)
        found = facts_from_workspace(ws, today=date.fromisoformat(ALL[name]["written_on"]))
        told = Profile.model_validate(ws.load_profile())
    assert found.problems == []
    facts = found.facts
    if name in PAYERS:
        facts = facts.model_copy(update={"documents": [
            d.model_copy(update={"payer": payer}) for d, payer in zip(facts.documents, PAYERS[name], strict=True)]})
    return facts, compute_return(facts), told


@lru_cache
def packet(name, answered=True):
    facts, done, told = material(name)
    said = {key if "." in key else f"taxpayer.{key}": value for key, value in {"digital_assets": False, **ANSWERS[name]}.items()}
    paper = PaperAnswers(answers={key: read_paper_answer(PAPER_QUESTIONS[key.partition(".")[2]], value)
                                  for key, value in said.items()} if answered else {})
    return build_packet("estimate", facts, done, paper=paper, profile=told)


@lru_cache
def typed(name):
    """The official blanks filled."""
    with tempfile.TemporaryDirectory() as folder:
        try:
            return typeset(packet(name), personal(ALL[name]), folder=Path(folder) / "work")
        except PacketError as error:
            if error.code != "blank_needed":
                raise
            pytest.skip(f"blanks are not cached: {error.params['forms']}")


# ── what the key tells in sentences ──────────────────────────────────────────
# {point: (words of the key's ``must_say``, what has to stand on our page)}
POINTS = {CHINA: {
    "whose": ("Name, address and social security number on the page.",
              ["Xinyi Maplecroft", "999882606", "Address in the United States (5): 31 Nonesuch Court, Apt. 6, Raleigh, NC 27601"]),
    "treaty": ("United States and China, Article 20(c).",
               ["income tax treaty between the United States and the People's Republic of China", "Treaty article (12b): 20(c)"]),
    "amounts": ("The exempt amount, 5,000, and the pay it comes from, 42,000 in 2026.",
                ["(11b): $42,000", "(12c): $5,000", "Employer: Example Triangle University"]),
    "work": ("research assistant in the program of study.", ["Research assistant in the laboratory of my doctoral program"]),
    "at_arrival": ("She was a resident of China on the day she came and is not a U.S. citizen",
                   ["on the date of my arrival in the United States. I am not a U.S. citizen."]),
    "solely": ("solely for her education or training", ["solely for the purpose of my education or training"]),
    "limit": ("is not over 5,000 for the tax year", ["not in excess of $5,000 for any tax year"]),
    "arrived": ("She came on August 15, 2024 and claims the exemption only for the time reasonably necessary",
                ["August 15, 2024", "reasonably necessary to complete the education or training"]),
    "status": ("Status F-1; passport of China with its number; no foreign tax number, if that is so.",
               ["nonimmigrant status in 2026 (6, 9a): F-1", "Country issuing passport (7a): China", "Passport number (7b):",
                "Foreign tax identification number, if any (3):"]),
    "whole_pay": ("so box 1 holds the whole pay.", ["$5,000 of the wages in box 1 of my Form W-2 is exempt"]),
    "form_8233_not_given": ("no Form 8233 was given to the employer", ["did not give"]),
    "bridge": ("42,000 less 5,000 is 37,000 on line 1a", ["37,000"]),
    "state_tax": ("The share of the state tax that is not deducted. No rule asks for this sentence either.", ["state income tax"]),
}}
# The days on which the papers come, in the key's words.
COMES = {"W-2": r"provide or send Form W-2 to you no later than (\w+ \d+, \d{4})", "1042-S": r"Form 1042-S comes later than the W-2: by (\w+ \d+, \d{4})"}


def _text(name):
    """The key as one line, without the line breaks of the file."""
    return " ".join((KEYS / "2026" / f"{name}.yaml").read_text(encoding="utf-8").split()).replace("''", "'")


# ── each aspect as {place: (program, key)} of what differs ───────────────────
def _differ(ours, theirs):
    return {place: (ours.get(place), theirs.get(place)) for place in sorted({*ours, *theirs})
            if ours.get(place) != theirs.get(place)}


def _forms(name):
    ours = {sheet.key: sheet.sequence or "" for sheet in packet(name).sheets}
    return compare_forms(packet(name), ALL[name]) | {f"{sheet['form']}.sequence": (ours[sheet["form"]], sheet["sequence"])
                                                    for sheet in ALL[name]["packet"] if ours[sheet["form"]] != sheet["sequence"]}


def _cells(name):
    return compare_cells(packet(name), ALL[name])[0]


def _asked(name):
    """The key lists the cells that only the person can fill. Ours that wait for another one are a difference, and so is a tick
    or a word in one of them that comes from no answer and no document."""
    before = packet(name, answered=False)
    listed = {f"{form}.{line}" for ask in ALL[name]["waits_for_your_word"] for form, lines in ask["cells"].items() for line in lines}
    out = {place: ("asked", None) for place in waiting(before) if place not in listed}
    for sheet in before.sheets:
        for line, cell in sheet.cells.items():
            known = any(ref.question or ref.document_id for ref in cell.source.inputs)
            if f"{sheet.key}.{line}" in listed and cell.kind in ("box", "text") and not known:
                out[f"{sheet.key}.{line}"] = cell.value, "asked"
    return out


def _by_hand(name):
    """Our jobs for the pen. The key has the sheet and the words that no cell takes; whatever else we leave, it fills in."""
    key = ALL[name]
    ours = {f"{entry.code}.{place}": True for entry in packet(name).by_hand
            for place in [f"{at.sheet}.{at.line}" for at in entry.at] or [entry.params["sequence"]]}
    theirs = {f"schedule_eic.{key['schedule_eic_by_hand']['sequence']}": True} if "schedule_eic_by_hand" in key else {}
    for words in key.get("words_without_a_cell", ()):
        assert "Standard Deduction Allowed Under U.S.-India Income Tax Treaty" in words["words_to_write"]
        theirs[f"india_standard_deduction.f1040nr.{words['where'].rpartition('line ')[2]}"] = True
    return _differ(ours, theirs)


def _statements(name):
    ours, theirs = {page.code: page for page in packet(name).statements}, ALL[name]["statements"]
    if len(ours) != len(theirs):
        return {"pages": (sorted(ours), len(theirs))}
    out = {}
    for page in ours.values():
        text = " ".join(word for paper in _laid_out(page, packet(name), personal(ALL[name]), False) for *_, word in paper.words)
        out |= {point: ("missing", quote) for point, (quote, wanted) in POINTS[name].items()
                if not all(words in text for words in wanted)}
    return out


def _stamped(name):
    """The pages of each form, and which of the forms are drafts: read off the stamps of the finished file."""
    done, key = typed(name), ALL[name]["stamp"]
    data = bind(done, stamp=None)
    says = {stamp: [page["ok"] for page in stamp_check(data, stamp)["pages"]] for stamp in (PLANNING_STAMP, REHEARSAL_STAMP)}
    places = [sheet.key for sheet in done.packet.sheets for _ in range(done.sheets[sheet.key].pages)]
    places += ["statement"] * len(done.papers)
    assert len(places) == len(says[PLANNING_STAMP]) and all(map(bool.__xor__, *says.values()))  # each page has one of the two
    drafts = {place for place, draft in zip(places, says[REHEARSAL_STAMP]) if draft}
    theirs = set(key.get("draft_forms_in_this_packet", {"forms": []})["forms"])
    return _differ({f"{place}.pages": places.count(place) for place in places} | {f"{place}.draft": True for place in drafts},
                   {f"{form}.pages": count for form, count in key["pages"].items()} | {f"{form}.draft": True for form in theirs})


def _steps(name):
    """What comes before the real return: the papers and their days, the final forms, and the day it is due."""
    given = packet(name)
    found = filing_steps(given, stamp=["estimate"], outcome=given.computed.outcome, state=ALL[name]["contact"]["state"],
                         foreign=False, paid_online=False, deposit=True, today=date.fromisoformat(ALL[name]["written_on"]))
    steps = {step.code: step.params for _, part in found for step in part}
    ours = {paper["form"]: paper["by"] for paper in steps["wait_for_documents"]["documents"]}
    ours |= {"due": steps["return_due"]["date"], "drafts": "wait_for_final_forms" in steps}
    theirs = {paper: datetime.strptime(day[1], "%B %d, %Y").date().isoformat() for paper, words in COMES.items()
              if (day := re.search(words, _text(name)))}
    theirs |= {"due": ALL[name]["real_return"]["due"], "drafts": any("DRAFT" in words for words in ALL[name]["documents"].values())}
    return _differ(ours, theirs)


ASPECTS = {"forms": _forms, "cells": _cells, "asked": _asked, "by_hand": _by_hand, "statements": _statements,
           "stamp": _stamped, "steps": _steps}

# ── what is not the same and need not be ─────────────────────────────────────
# {(person, aspect, place): (what the program says there, why that is as good as the key)}. Pages of the drafts of November 24
# (Form 1040) and December 10 (Form 1040-NR), 2026.
DESIGNEE = (None, "nothing is ticked: the form has a box No, and i1040 pp. 69-70 explain only Yes, which alone authorizes anybody")
SIGNING = (None, "it stands beside the signature and goes with it: 'Be sure to date your return and enter your occupation(s)' "
                 "(i1040 p. 70), and phone and e-mail are an 'option' (p. 71). Nobody signs an estimate, so nobody is asked")
RELATION = ("Child", "row (4) asks for the relationship, and i1040 pp. 19-24 prescribe no word. The questionnaire knows 'child' and "
                     "no son or daughter")
VISA = "'enter your visa type'; the examples have the words too, 'F-1 Academic Student' (i1040nr p. 49, Item E)"
NUMBER = "the EIN is in box b of Form W-2 and nobody types it here, so the cell is left for the pen; what is written there is the same"
NOT_PRINTED = "the words that Form 8843 p. 3 asks for are 167 points wide in the letters of its cell, which has 158"
ON_THE_PAGE = "Form 8233 asks for it, TaxFill does not: the page has a line for it"
SELF_SAID = ("missing", "more than Form 8233 asks for, and the key says so of its bridges between the papers")
BOTH_ALLOWED = {
    **{(name, "cells", f"{'f1040nr' if name in ABROAD else 'f1040'}.{line}"): why for name in ALL for line, why in {
        "third_party_designee.no": DESIGNEE, **dict.fromkeys(("occupation", "phone", "email"), SIGNING)}.items()},
    **{(name, "cells", "f1040.spouse.occupation"): SIGNING for name in (FAMILY, ITEMIZERS)},
    **{(FAMILY, "cells", f"f1040.dependent_{i}.relationship"): RELATION for i in (1, 2, 3)},
    **{(name, "cells", "sched_oi.e"): ("H-1B" if name == H1B else "F-1", VISA) for name in ABROAD},
    (H1B, "cells", "sched_oi.f.details"): (
        "F-1 to H-1B on 10/01/2026", "'indicate the date and nature of the change' (Schedule OI, item F). The key's word before it, "
                                     "'Changed from', is too much for the cell"),
    (CHINA, "cells", "sched_oi.treaty_1.article"): (
        "20", "'Enter the number of the treaty article' (i1040nr p. 50); the key's 20(c) says more, and so does the page behind it"),
    (CHINA, "cells", "f8843.10"): (
        "Dr. Alex Sample, Director, Ph.D. in Materials Science, Example Triangle University, 1 Campus Way, Raleigh, NC 27695, "
        "919-555-0191", "'the name, address, and telephone number of the director' (Form 8843, line 10). The key has 'Doctoral "
                        "Program' for 'Ph.D.', and the question takes 60 letters for the name"),
    **{(TIPS, "cells", f"sched_1a.{line}.ii"): (None, NUMBER) for line in ("4a", "4b", "16a", "16b")},
    **{(TIPS, "by_hand", f"employer_number.sched_1a.{line}.ii"): (True, NUMBER) for line in ("4a", "4b", "16a", "16b")},
    **{(name, "cells", "f8843.1a"): (None, NOT_PRINTED) for name in ABROAD},
    **{(name, "by_hand", "information_on_1040nr.f8843.1a"): (True, NOT_PRINTED) for name in ABROAD},
    **{(name, "stamp", "f8843.pages"): (2, "the key: 'A packet with pages 1 and 2 only is right too.' The other two are its "
                                           "instructions") for name in ABROAD},
    **{(CHINA, "by_hand", f"statement_details.treaty_wages.{detail}"): (True, ON_THE_PAGE)
       for detail in ("foreign_tax_id", "passport_number", "status_expires")},
    **{(CHINA, "statements", point): SELF_SAID for point in ("form_8233_not_given", "bridge", "state_tax")},
    (FAMILY, "asked", "sched_3a.7.yes"): (
        True, "'If you want to receive your federal public benefit ... check Yes' (i1040 p. 124). Nobody is asked: the estimate counts "
              "what the law pays to somebody who wants it, and with No on line 8 the amount is the same after No here"),
    (ACCOUNT, "asked", "sched_b.7b.continued"): ("asked", "the second line for more countries; the key lists the first"),
    (ACCOUNT, "steps", "1099-INT"): ("2027-02-01", "Pub. 1099 (2026) p. 30: January 31, which is a Sunday; the key names the W-2 alone"),
}


# ── the tests ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("name", ALL)
def test_the_packet_is_the_key(name, aspect):
    allowed = {place: said for (who, what, place), said in BOTH_ALLOWED.items() if (who, what) == (name, aspect)}
    assert unsettled(ASPECTS[aspect](name), allowed) == {}


def test_how_much_was_compared():
    counts = [compare_cells(packet(name), ALL[name])[1] for name in ALL]
    assert sum(count["values"] for count in counts) == 505
    assert sum(count["blank_on_purpose"] for count in counts) == sum(count["blank"] for count in counts) == 418
    assert sum(len(either_way(key)) for key in ALL.values()) == 38


@pytest.mark.parametrize("name", ALL)
def test_the_key_answers_what_is_asked(name):
    """No question is left, none of the answers is one that nobody asked for, and nothing is to be signed or sent."""
    given = packet(name)
    assert {q.key: q.state for q in given.questions} == dict.fromkeys(
        (key if "." in key else f"taxpayer.{key}" for key in ("digital_assets", *ANSWERS[name])), "answered")
    assert waiting(given) == {} and set(for_the_pen(given).values()) <= {"employer_number", "information_on_1040nr"}
    estimates.nothing_to_sign_or_to_send(given)


@pytest.mark.parametrize("name", ALL)
def test_the_printed_sheets_say_what_was_compared(name):
    """The same cells, and every check of the forms holds."""
    done = typed(name)
    assert done.packet == packet(name)
    for key, cells in on_paper(packet(name), personal(ALL[name])).items():
        printed = done.sheets[key].printed
        assert printed.keys() == cells.keys()
        for line, value in cells.items():
            if type(value) is int:
                assert int(printed[line].replace(",", "")) == value, (key, line)
            else:
                assert printed[line] == value, (key, line)
    assert [check for check in done.checks if check.status != "PASS"] == done.not_checked == []


def test_the_tables_quote_the_key():
    for name, points in POINTS.items():
        for quote, _ in points.values():
            assert quote in _text(name), quote
        assert len(ALL[name]["statements"]) == 1
    assert {name for name in ALL if ALL[name]["statements"]} == POINTS.keys()
    # What the pages of the tables above stand for in the keys.
    assert all("no later than February 1, 2027" in _text(name) for name in ALL)
