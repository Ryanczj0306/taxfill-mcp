"""A packet on paper: what is printed where, and what is refused. A page is changed after it was filled, and nothing may
leave. That every hand case comes out right is in ``test_packet_path.py``. All data is invented."""
import dataclasses
import io
import logging
import re
import stat
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from ctypes import byref, c_double
from datetime import date
from functools import lru_cache, partial
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest
from PIL import Image, ImageChops
from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, StreamObject

import hand_cases
import test_checkup
from taxfill_core import calc, form_8949, form_8959, knowledge, packet_pdf, schedule_a, schedule_b, schedule_d
from taxfill_core.checkup import FilingHistory, TaxPayment, amendment_draft
from taxfill_core.compute import engine
from taxfill_core.compute_return import compute_return
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import PLANNING_STAMP, REHEARSAL_STAMP
from taxfill_core.line_boxes import federal_pack
from taxfill_core.overlay import _overlay_page
from taxfill_core.packet import CELL_RULES, build_packet
from taxfill_core.packet_models import (
    Address,
    Bank,
    Blank,
    ByHand,
    Cell,
    CellAt,
    CellSource,
    Packet,
    PacketError,
    PaperAnswers,
    PersonLine,
    Personal,
    Sheet,
    Statement,
)
from taxfill_core.packet_pdf import COMPARISON_STAMP, DRAFT_STAMP, bind, clear_work, has_plain_form, page_png, stamp_of, unprintable
from taxfill_core.stamp import stamp_check
from taxfill_core.textfit import BORDER_PT
from taxfill_core.workspace import Workspace, WorkspaceMissingError

SOURCE = CellSource(kind="calculation")
MAIN = {"1040": "f1040", "1040-NR": "f1040nr"}
LAW = lru_cache(knowledge.load_knowledge)

PERSONAL = Personal(
    people={"taxpayer": PersonLine(first="José A.", last="Muñoz", tax_id="999-88-4501", occupation="Baker", ip_pin="314159"),
            "spouse": PersonLine(first="Zoë", last="D\u2019Arçy", tax_id="999-88-4502", occupation="Nurse", ip_pin="271828"),
            **{f"dependent_{n}": PersonLine(first=f"Kid{n}", last="Muñoz", tax_id=f"999-88-451{n}") for n in range(1, 6)}},
    address=Address(street="12 Example Street", apt="4B", city="Springfield", state="IL", zip="62704"),
    home_address="1 Example Road\nMaputo, Mozambique", phone="555-0142", email="jose@example.com",
    bank=Bank(routing="123456780", account="999 555 0142", kind="checking"))
SECRETS = ("999884501", "999-88-4501", "Muñoz", "José", "Arçy", "Example Street", "555-0142", "9995550142", "jose@", "31415",
           "271828")

# Which detail each identity cell of a pack takes.
DETAILS = {
    "name.first": "taxpayer.first", "name.last": "taxpayer.last", "name": "couple.full",
    **dict.fromkeys(("identifying_number", "ssn_area", "ssn_group", "ssn_serial"), "taxpayer.tax_id"),
    "occupation": "taxpayer.occupation", "identity_protection_pin": "taxpayer.ip_pin", "phone": "phone", "email": "email",
    "35b": "bank.routing", "35c.checking": "bank.checking", "35c.savings": "bank.savings", "35d": "bank.account",
    "home_country_address": "home_address", "mailing_address": "address.line",
    **{f"mailing_address.{part}": f"address.{part}" for part in ("street", "apt", "city", "state", "zip")},
}
SPOUSE = {"spouse.first_name": "spouse.first", "spouse.last_name": "spouse.last",
          "spouse.identifying_number": "spouse.tax_id"}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    monkeypatch.setattr(knowledge, "load_knowledge", LAW)
    for module in (calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(2025))


def typeset(packet, personal=None, **kwargs):
    """The real one, where the official blanks are cached. Elsewhere the test is skipped, as others that print forms are."""
    for pack in {each.pack: federal_pack(each.pack, packet.year) for each in packet.sheets}.values():
        if cached_blank_path(pack.source_url, pack.pdf_sha256) is None:
            pytest.skip(f"the {pack.tax_year} {pack.form} blank is not cached: fetch_blank({pack.source_url})")
    return packet_pdf.typeset(packet, personal, **kwargs)


# ── packets ──────────────────────────────────────────────────────────────────
def cell(value):
    return Cell(kind="box" if value is True else "text" if isinstance(value, str) else "amount", value=value, source=SOURCE)


def sheet(key, cells, *, year=2025, joint=False, role="schedule", pack=None):
    fields = federal_pack(pack or key, year).fields
    blanks = {line: Blank(field=field) for line, field in {**DETAILS, **(SPOUSE if joint else {})}.items()
              if line in {f.line for f in fields} and line not in cells}
    blanks |= {f.line: Blank(question="taxpayer.open") for f in fields if f.group and f.required and f.line not in cells}
    return Sheet(key=key, pack=pack or key, role=role, cells={line: cell(v) for line, v in cells.items()}, blanks=blanks)


@lru_cache
def computed(id_):
    with tempfile.TemporaryDirectory() as folder:
        return compute_return(hand_cases.settle(hand_cases.load(id_), Path(folder))[0].facts)


@lru_cache
def on_paper(id_):
    """A hand case with all personal details. For tests that only look at it."""
    with tempfile.TemporaryDirectory() as folder:
        return typeset(packet_of(computed(id_)), PERSONAL, folder=Path(folder) / "work")


def packet_of(done, *statements, goal="file"):
    """The calculator's sheets and nothing else, to be changed at will."""
    joint = any("filing_status.mfj" in boxes for boxes in done.boxes.values())
    sheets = []
    for key in dict.fromkeys([*done.forms, *done.boxes, *done.entries]):  # Schedule OI can have words and boxes alone
        cells = {line: found.amount for line, found in done.forms.get(key, {}).items()}
        cells |= {line: True for line in done.boxes.get(key, ())} | done.entries.get(key, {})
        role = "return" if key == MAIN[done.form] else "statement" if key in MAIN.values() else "schedule"
        pack = re.sub(r"_\d$", "", key) if key not in ("sched_1", "sched_2", "sched_3") else key
        sheets.append(sheet(key, cells, joint=joint, role=role, pack=pack))
    sign = ByHand(code="signature", params={"people": ["taxpayer", "spouse"][:1 + joint]})
    return Packet(goal=goal, year=2025, sheets=sheets, by_hand=[sign], statements=list(statements))


def with_cells(packet, key="f1040", **cells):
    """The packet with other cells on one sheet: ``l1a=1``, or ``l1a=None`` for an empty one."""
    packet = packet.model_copy(deep=True)
    for name, value in cells.items():
        line = name.removeprefix("l").replace("__", ".")
        packet.sheet(key).cells.pop(line, None)
        if value is not None:
            packet.sheet(key).cells[line] = cell(value)
    return packet


@pytest.fixture
def printed(tmp_path):
    """``typeset`` in a folder of the test."""
    return lambda packet, personal=PERSONAL: typeset(packet, personal, folder=tmp_path / "work")


def results(given, *statuses):
    return [(c.part, c.form, c.lines, c.relation) for c in given.checks + given.not_checked if c.status in statuses]


@lru_cache(maxsize=16)
def letters_of(data, number):
    """Each letter of a page, and where it starts."""
    found, x, y = [], c_double(), c_double()
    with pdfium.PdfDocument(data) as document:
        page = document[number]
        text = page.get_textpage()
        for index in range(text.count_chars()):
            pdfium_c.FPDFText_GetCharOrigin(text.raw, index, byref(x), byref(y))
            found.append((text.get_text_range(index, 1), x.value, y.value))
        text.close()
        page.close()
    return found


def words(data, number, box):
    """What stands in a cell of the finished file."""
    rects = [rect.pdf for rect in box.rects]
    return " ".join("".join(letter for letter, x, y in letters_of(data, number) if any(
        left <= x <= right and bottom <= y <= top for left, bottom, right, top in rects)).split())


def refused(call, *args, **kwargs):
    with pytest.raises(PacketError) as error:
        call(*args, **kwargs)
    told = "".join(traceback.format_exception(error.value)) + repr(error.value) + str(error.value.params)
    assert not [secret for secret in SECRETS if secret in told]
    assert error.value.__cause__ is None
    return error.value.code, error.value.params


# ── the order ────────────────────────────────────────────────────────────────
def test_the_sheets_follow_the_packet_and_the_statements_come_last(printed):
    done = computed("rc10_wash_sale")
    packet = packet_of(done, Statement(code="note", title="A note", text=["One line."]))
    packet.sheets = [packet.sheet(key) for key in ("f1040", "sched_d", "f8949")]
    given = printed(packet)
    data = bind(given, stamp=None)
    reader = PdfReader(io.BytesIO(data))
    heads = [page.extract_text() for page in reader.pages]
    for text, found in zip(["Individual Income Tax Return", "Page 2", "Capital Gains and Losses", "Page 2", "Form 8949",
                            "Form 8949 (2025)", "A note"], heads, strict=True):
        assert text in " ".join(found.split())
    # Another library finds the amounts too, a negative one in the form's own brackets.
    loss = done.forms["f1040"]["7a"].amount
    assert loss < 0 and re.search(rf"\b{done.forms['f1040']['1a'].amount}\b", heads[0]) and str(-loss) in heads[0]


def test_the_file_asks_for_one_side_at_its_own_size():
    """Two sides are a usual setting, and "it is unacceptable to intermingle forms" on them (Pub. 1167, 6.2.6, p. 28)."""
    with pdfium.PdfDocument(bind(on_paper("rw01_single_68000"), stamp=None)) as document:
        assert pdfium_c.FPDF_VIEWERREF_GetDuplex(document) == pdfium_c.Simplex
        assert not pdfium_c.FPDF_VIEWERREF_GetPrintScaling(document)


# ── personal details ─────────────────────────────────────────────────────────
def test_each_detail_in_the_form_its_cell_takes(printed):
    packet = packet_of(computed("rc01_joint_interest_below_threshold"))
    packet.sheets += [sheet("f8863", {}, joint=True), sheet("f8949", {}, joint=True), sheet("f8843", {}, role="attachment")]
    given = printed(packet)
    data, start, said = bind(given, stamp=None), 0, {}
    for key, filled in given.sheets.items():
        said |= {f"{key}.{line}": words(data, start + box.page - 1, box) for line, box in filled.boxes.items()}
        start += filled.pages
    both = "José A. Muñoz & Zoë D'Arçy"
    for at, text in {
        "f1040.name.first": "José A.", "f1040.spouse.last_name": "D'Arçy", "f1040.identifying_number": "999884501",
        "f1040.spouse.identifying_number": "999884502", "f1040.mailing_address.street": "12 Example Street",
        "f1040.mailing_address.apt": "4B", "f1040.mailing_address.state": "IL", "f1040.35b": "123456780",
        "f1040.35d": "9995550142", "f1040.identity_protection_pin": "314159", "f1040.phone": "555-0142",
        "f8863.name": both, "f8863.ssn_area": "999", "f8863.ssn_group": "88", "f8863.ssn_serial": "4501",
        "f8863.name_p2": both, "f8863.ssn_p2_serial": "4501", "f8949.page2_name": both,
        "f8949.page2_identifying_number": "999884501",
        "f8843.home_country_address": "1 Example Road Maputo, Mozambique",
        "f8843.mailing_address": "12 Example Street, Apt. 4B, Springfield, IL 62704",
    }.items():
        assert (at, said[at].replace(" ", "")) == (at, text.replace(" ", ""))  # a comb spreads its digits
    assert given.sheets["f1040"].printed["35c.checking"] is True and "35c.savings" not in given.sheets["f1040"].printed


@pytest.mark.parametrize("id_, key", [("rw01_single_68000", "f1040"), ("nw02_india_standard_deduction", "f1040nr")])
def test_the_banks_numbers_are_written_as_they_were_typed(id_, key, printed):
    """"The account number can be up to 17 characters (both numbers and letters). Include hyphens but omit spaces and special
    symbols." (i1040gi (2025) p. 63, line 35d) The packs would refuse the hyphen on one form and drop it on the other."""
    def typed(**bank):
        given = printed(packet_of(computed(id_)), PERSONAL.model_copy(update={"bank": Bank(kind="savings", **bank)}))
        data, boxes = bind(given, stamp=None), given.sheets[key].boxes
        assert next(iter(given.sheets)) == key
        return [words(data, boxes[line].page - 1, boxes[line]).replace(" ", "") for line in ("35b", "35d")]

    for account in ("2020-2086", "AB20202086", "12345-67", "ABCDEFGH-12345678", "00012345678901234"):
        assert typed(routing="123456780", account=account) == ["123456780", account]
    assert typed(routing="1234 56780", account="AB 20\u201120 2086")[1] == "AB20-202086"  # a hyphen from a web page
    for account in ("12.345", "1234/5", "#12345", "12_345"):
        assert refused(typed, routing="123456780", account=account) == ("not_printable", {"field": "bank.account"})
    assert refused(typed, routing="123456780", account="1" * 18) == ("does_not_fit", {"form": key, "line": "35d"})
    # A routing number has nine digits and nothing else (line 35b, same page). None is made of what was typed.
    for routing in ("12-345678", "12345678O", "NRA"):
        assert refused(typed, routing=routing, account="1") == ("fill_refused", {"form": key, "lines": ["35b"]})


def test_nothing_that_was_typed_is_written_otherwise(printed):
    """In no cell that takes one detail, apart from the hyphens of a tax ID."""
    odd = Personal(
        people={who: PersonLine(first=f"J.-P. {who[0]}", last="O'Neil-Smith/Jr.", tax_id="999-88-4501", ip_pin="314159",
                                occupation="R&D, 2nd (B-12)") for who in ("taxpayer", "spouse")},
        address=Address(street="12-14 Main St. #3", apt="4-B", city="St. Paul's", state="IL", zip="62704-1234"),
        home_address="Rua 25, no. 4-A", phone="+1 (555) 555-0142", email="a.b-c+d@example.com",
        bank=Bank(routing="123456780", account="AB-12-345", kind="checking"))
    typed = {f"{who}.{name}": value for who, person in odd.people.items() for name, value in person}
    typed |= {f"address.{name}": value for name, value in odd.address} | {f"bank.{name}": value for name, value in odd.bank}
    typed |= {name: getattr(odd, name) for name in ("home_address", "phone", "email")}
    packet = packet_of(computed("rc01_joint_interest_below_threshold"))
    packet.sheets += [sheet(key, {}, joint=True) for key in ("f1040nr", "f8843", "f1040x")]
    given, seen = printed(packet, odd), set()
    for key, filled in given.sheets.items():
        for line, blank in packet.sheet(key).blanks.items():
            if blank.field in typed and line in filled.printed:
                due = typed[blank.field].replace("-", "") if blank.field.endswith(".tax_id") else typed[blank.field]
                assert (key, line, filled.printed[line]) == (key, line, due)
                seen.add(blank.field)
    assert seen == {field for field in [*DETAILS.values(), *SPOUSE.values()] if field in typed}


def test_two_names_on_one_line():
    """i8959 (2025) p. 3: "Enter your name (and your spouse's name if filing a joint return) exactly as it is entered on your
    return", where each has a first and a last name."""
    def head(*names, joint=True, short=False):
        people = {who: PersonLine(first=first, last=last) for who, (first, last) in zip(("taxpayer", "spouse"), names)}
        return packet_pdf._detail(Personal(people=people), "couple.full", "name", joint, short=short)

    assert head(("Ana", "Example"), ("Luis", "Example")) == "Ana Example & Luis Example"
    assert head(("Ana", "Example"), ("Luis", "Example"), short=True) == "Ana & Luis Example"
    assert head(("Ana", "Example"), ("Luis", "Sample"), short=True) == "Ana Example & Luis Sample"
    assert head(("Ana", "Example"), ("Luis", "Sample")) == "Ana Example & Luis Sample"
    assert head(("Ana", "Example"), ("Luis", "Example"), joint=False) == "Ana Example"
    assert head(("Ana", "Example"), ("", "")) == ""  # one name alone would look like both


def test_a_shared_last_name_once_where_both_names_are_too_long(printed):
    """Only in a cell that would cut them off. Every other sheet keeps both names as on Form 1040."""
    packet = packet_of(computed("rc01_joint_interest_below_threshold"))
    packet.sheets += [sheet(key, {}, joint=True) for key in ("f8959", "sched_2")]
    seen = set()
    for last in ("Example", "Featherstonehaugh", "Featherstonehaugh-Exampleton"):
        who = PERSONAL.model_copy(update={"people": {**PERSONAL.people, **{
            role: PersonLine(first=first, last=last, tax_id=PERSONAL.people[role].tax_id)
            for role, first in (("taxpayer", "Bartholomew Montgomery"), ("spouse", "Wilhelmina Marguerite"))}}})
        given = printed(packet, who)
        for key, filled in given.sheets.items():
            for line, blank in packet.sheet(key).blanks.items():
                if blank.field == "couple.full":
                    full = f"Bartholomew Montgomery {last} & Wilhelmina Marguerite {last}"
                    assert filled.printed[line] in (full, f"Bartholomew Montgomery & Wilhelmina Marguerite {last}")
                    seen.add((last, filled.printed[line] == full))
    assert ("Example", False) not in seen and ("Example", True) in seen
    assert ("Featherstonehaugh-Exampleton", False) in seen


def test_no_details_no_failure(printed):
    packet = packet_of(computed("rc10_wash_sale"))
    given = printed(packet, None)
    assert not [c for c in given.checks if c.part == "identity"] and results(given, "FAIL", "SKIPPED") == []
    data = bind(given, stamp=None)
    assert words(data, 0, given.sheets["f1040"].boxes["name.last"]) == ""


# ── what the checks say ──────────────────────────────────────────────────────
def test_a_detail_that_differs_between_sheets_fails(printed):
    given = on_paper("rc08_stock_gains")
    assert ("identity", "f1040", ["identifying_number"], None) in results(given, "PASS")
    given = printed(with_cells(given.packet, "sched_d", identifying_number="999884599"))
    assert results(given, "FAIL") == [("identity", "f1040", ["identifying_number"], None)]


def test_two_people_with_a_form_8843_each(printed):
    packet = packet_of(computed("nw04_married_nonresident"))
    own, other = sheet("f8843", {}, role="attachment"), sheet("f8843_2", {}, role="attachment", pack="f8843")
    for line, blank in other.blanks.items():
        blank.field = blank.field and blank.field.replace("taxpayer.", "spouse.")
    packet.sheets += [own, other]
    given = printed(packet)
    assert results(given, "FAIL") == []
    data, first = bind(given, stamp=None), given.sheets["f1040nr"].pages + sum(
        given.sheets[key].pages for key in given.sheets if key not in ("f1040nr", "f8843", "f8843_2"))
    box = given.sheets["f8843"].boxes["identifying_number"]
    assert [words(data, first + n, box).replace(" ", "") for n in (0, 2)] == ["999884501", "999884502"]


def test_a_form_that_is_not_needed_is_not_reported_and_one_that_is_needed_is(printed):
    given = on_paper("rw01_single_68000")
    assert given.not_checked == [] and not [c for c in given.checks if c.part == "cross_form"]
    # $1,000 of additional income and no Schedule 1 to come from.
    given = printed(with_cells(given.packet, l8=1000))
    assert [(c.part, c.form, c.lines, c.relation, c.status) for c in given.not_checked] == [
        ("cross_form", "f1040", ["8"], "8 == sched_1.10", "SKIPPED")]
    assert {c.status for c in given.checks} == {"PASS", "FAIL"}


def test_relations_say_which_lines_and_which_formula(printed):
    given = printed(with_cells(packet_of(computed("rc09_stock_loss_over_3000")), l14=1, l7a=-2000))
    failed = results(given, "FAIL")
    assert ("relations", "f1040", ["12e", "13a", "13b", "14"], "14 == 12e + 13a + 13b") in failed
    assert ("cross_form", "f1040", ["7a"], None) in failed  # the engine's own rule about Schedule D, half English
    packs = [federal_pack(key, 2025) for key in given.sheets]
    assert {c.relation for c in given.checks if c.relation} <= {r for p in packs for r in [*p.relations, *p.cross_form]}


def test_a_question_that_waits_is_no_failure_and_a_forgotten_one_is(printed):
    packet, group = packet_of(computed("rw01_single_68000")), ["digital_assets.yes", "digital_assets.no"]
    for line in group:
        packet.sheet("f1040").cells.pop(line, None)
        packet.sheet("f1040").blanks[line] = Blank(question="taxpayer.digital_assets")
    assert not [r for r in results(printed(packet), "FAIL", "SKIPPED", "PASS") if r[2] == group]
    for line in group:
        packet.sheet("f1040").cells.pop(line, None)
        packet.sheet("f1040").blanks.pop(line, None)
    assert results(printed(packet), "FAIL") == [("checkboxes", "f1040", group, None)]


def test_each_cell_with_words_was_looked_at_and_no_tick(printed):
    given = printed(packet_of(computed("ds01_arrival")), None)
    assert given.sheets["f1040"].printed["filing_status.single"] is True
    for key, filled in given.sheets.items():
        lines = [line for line, text in filled.printed.items() if text is not True]
        looked = [check for check in given.checks if check.form == key and check.part in ("clipping", "read_back")]
        assert [(check.part, check.lines, check.status) for check in looked] == [
            ("clipping", lines, "PASS"), ("read_back", lines, "PASS")]
    ticks = printed(Packet(goal="file", year=2025, sheets=[sheet("f8843", {"13.no": True})]), None)
    assert not [c for c in ticks.checks if c.part in ("clipping", "read_back")]


def test_what_a_sheet_is_not_asked_is_no_failure(printed):
    """Part III of Form 8843 is a student's: "complete Parts I and II" (p. 4, teachers and trainees)."""
    part, front = ["12.yes", "12.no"], packet_of(computed("rw01_single_68000")).sheets
    teacher = sheet("f8843", {"5": "Example College"}, role="attachment")
    for line in ("9", "10", *part, "13.yes", "13.no"):
        teacher.blanks.pop(line, None)
    given = printed(Packet(goal="file", year=2025, sheets=[*front, teacher]))
    assert ("checkboxes", "f8843", part, None) in results(given, "FAIL")
    left = [line for line in given.sheets["f8843"].boxes if re.match(r"(9|1[0-4])\b", line)]
    given = printed(given.packet.model_copy(update={
        "sheets": [*front, teacher.model_copy(update={"not_asked": left})]}))
    assert results(given, "FAIL", "SKIPPED") == [] and given.sheets["f8843"].pages == 2  # Parts I and IV are there


def test_a_further_copy_has_the_pages_it_is_used_for(printed):
    """"Use additional copies of page 2 as needed for each student" (Form 8863 (2025) p. 2)."""
    front = [field.line for field in federal_pack("f8863", 2025).fields if field.field.startswith("Page1[")]
    first, more = (sheet(key, {"27": 4000, "28": 2000, "29": 500, "30": 2500}, pack="f8863") for key in ("f8863", "f8863_2"))
    more.not_asked = front
    more.blanks = {line: blank for line, blank in more.blanks.items() if line not in front} | {
        "name_p2": Blank(field="couple.full"), **{f"ssn_p2_{part}": Blank(field="taxpayer.tax_id")
                                                   for part in ("area", "group", "serial")}}
    given = printed(Packet(goal="file", year=2025, sheets=[first, more]))
    filled, data = given.sheets["f8863_2"], bind(given, stamp=None)
    assert (filled.numbers, filled.pages, {box.page for box in filled.boxes.values()}) == ((2,), 1, {1})
    assert not set(front) & filled.boxes.keys() and [n.pages for n in given.sheets.values()] == [2, 1]
    assert not [r for r in results(given, "FAIL", "SKIPPED") if r[1] == "f8863_2" and set(r[2]) & set(front)]
    assert len(PdfReader(io.BytesIO(data)).pages) == 3
    assert [words(data, 2, filled.boxes[line]) for line in ("name_p2", "30")] == ["José A. Muñoz", "2500"]
    assert page_png(given, "f8863_2", 1, width=700) == page_png(given, "f8863", 2, width=700)
    with pytest.raises(IndexError):
        page_png(given, "f8863_2", 2, width=700)


def test_the_statement_of_a_split_year_is_not_held_against_the_schedules_of_the_return(printed):
    """$1,000 of student loan interest, paid after the residency started: Schedule 1 belongs to the Form 1040 alone."""
    packet = packet_of(computed("ds01_arrival"))
    lines = packet.sheet("f1040").cells
    less = {line: lines[line].value - 1000 for line in ("11a", "11b", "15")}
    packet = with_cells(packet, l10=1000, **{f"l{line}": value for line, value in less.items()})
    packet.sheets.append(sheet("sched_1", {"21": 1000, "26": 1000}))
    given = printed(packet)
    assert results(given, "FAIL") == [] and ("cross_form", "f1040", ["10"], "10 == sched_1.26") in results(given, "PASS")
    assert not [c for c in given.checks + given.not_checked if c.form == "f1040nr" and c.part == "cross_form"]
    # The return's own line still has to agree.
    assert ("cross_form", "f1040", ["10"], "10 == sched_1.26") in results(printed(with_cells(packet, l10=900)), "FAIL")


def test_the_calculators_figures_are_never_their_own_proof(printed, monkeypatch):
    """The engine is given the files and nothing to compare them with."""
    seen, engine_ = [], packet_pdf.verify_filing
    monkeypatch.setattr(packet_pdf, "verify_filing", lambda items, **kw: (seen.append((items, kw)), engine_(items, **kw))[1])
    printed(packet_of(computed("rc08_stock_gains")))
    (items, given), = seen
    assert [(item.form_key, item.values, item.fields) for item in items] == [("f1040", {}, None), ("sched_d", {}, None)]
    assert given == {"rehearsal": False}


# ── a page that says anything else ───────────────────────────────────────────
def test_nothing_rests_on_pdfiums_boxes_of_letters(printed, monkeypatch):
    """They depend on what was drawn before, in any file: what is refused now and then would be a matter of luck."""
    monkeypatch.setattr(pdfium.PdfTextPage, "get_charbox", None)
    assert bind(printed(packet_of(computed("rc08_stock_gains"), CHOICE)), stamp=None)


def behind(given, key, pdf, **more):
    """What ``bind`` gets when the page of a sheet is not the one its packet asked for."""
    return dataclasses.replace(given, sheets={**given.sheets, key: dataclasses.replace(given.sheets[key], pdf=pdf, **more)})


@pytest.mark.parametrize("id_, key, cells, line", [
    ("rw01_single_68000", "f1040", {"l1a": 68001}, "1a"),
    ("rw01_single_68000", "f1040", {"l1a": 6800}, "1a"),
    ("rw01_single_68000", "f1040", {"l25a": None}, "25a"),
    ("rw01_single_68000", "f1040", {"l1b": 500}, "1b"),
    ("rw01_single_68000", "f1040", {"l1b": 0}, "1b"),
    ("rw01_single_68000", "f1040", {"l1a": None, "l1b": 68000}, "1b"),
    ("rw01_single_68000", "f1040", {"presidential_campaign__you": True}, "presidential_campaign.you"),
    ("rw01_single_68000", "f1040", {"filing_status__single": None}, "filing_status.single"),
    ("rw01_single_68000", "f1040", {"filing_status__single": None, "filing_status__hoh": True}, "filing_status.single"),
    ("rc09_stock_loss_over_3000", "f1040", {"l7a": 3000}, "7a"),
    ("rc09_stock_loss_over_3000", "sched_d", {"l16": 5000}, "16"),
    ("ds01_arrival", "f1040", {"special_processing__other_text": "Dual StatusReturn"}, "special_processing.other_text"),
    ("ds01_arrival", "f1040", {"special_processing__other_text": "Dual Status Retum"}, "special_processing.other_text"),
    ("ds01_arrival", "f1040nr", {"special_processing__other_text": None}, "special_processing.other_text"),
    ("ni01_dividends_30_percent", "sched_nec", None, None),
])
def test_a_changed_entry_is_refused(id_, key, cells, line, printed):
    given = on_paper(id_)
    if cells is None:  # the landscape page: one amount, a dollar more
        line, amount = next((n, c.value) for n, c in given.packet.sheet(key).cells.items() if c.kind == "amount" and c.value)
        cells = {f"l{line}": amount + 1}
    other = printed(with_cells(given.packet, key, **cells))
    assert refused(bind, behind(given, key, other.sheets[key].pdf), stamp=DRAFT_STAMP) == (
        "read_back_failed", {"form": key, "line": line})
    assert bind(other, stamp=None)  # and the same page is right for its own packet


def written(writer):
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def drawn_over(filled, content, number=0):
    writer = PdfWriter(clone_from=io.BytesIO(filled.pdf))
    page = writer.pages[number]
    page.merge_page(_overlay_page(page, content))
    return written(writer)


def test_marks_that_are_no_entry_are_refused():
    given = on_paper("rw01_single_68000")
    filled = given.sheets["f1040"]
    (x0, y0, x1, y1), free, tick = (filled.boxes[line].rects[0].pdf for line in ("1a", "1c", "filing_status.single"))
    blot, patch = b"q 0 0 0 rg %.1f %.1f %.1f %.1f re f Q\n", b"q 1 1 1 rg %.1f %.1f %.1f %.1f re f Q\n"
    for content, line in [
        (patch % (x0, y0, x1 - x0, y1 - y0), "1a"),                          # the amount is covered
        (blot % (free[0] + 9, free[1] + 2, 6, 6), "1c"),                     # a blot in an empty cell
        (blot % (x1 + 2, y0 + 3, 3, 3), None),                               # and close beside a filled one
        (blot % (tick[0], tick[1], 8, 8), "filing_status.single"),           # a ticked box that is all black
        (b"BT /F1 9 Tf 300 30 Td (not from the packet) Tj ET\n", None),       # words beside every cell
        (b"BT 3 Tr /F1 9 Tf 300 30 Td (999884501) Tj ET\n", None),           # that nobody sees, and that can be copied
        (patch % (100, 700, 200, 60), None),                                 # the form's own print is gone
    ]:
        assert refused(bind, behind(given, "f1040", drawn_over(filled, content)), stamp=None) == (
            "read_back_failed", {"form": "f1040", "line": line})


def test_marks_inside_a_filled_cell_are_refused(printed):
    """What a person reads there would be another entry, though every letter of the right one still stands in its place."""
    given = on_paper("rw01_single_68000")
    filled, bare = given.sheets["f1040"], printed(with_cells(given.packet, filing_status__single=None))
    x0, y0, x1, y1 = filled.boxes["1a"].rects[0].pdf
    digits = [(x, y) for letter, x, y in letters_of(filled.pdf, filled.numbers[0] - 1) if x0 < x < x1 and y0 < y < y1]
    (left, base), right = digits[0], digits[-1][0]
    line, patch = b"q 0 0 0 RG 0.7 w %.1f %.1f m %.1f %.1f l S Q\n", b"q 1 1 1 rg %.1f %.1f %.1f %.1f re f Q\n"
    for content in (
        line % (left - 3, base, left - 3, base + 6),            # a 1 before 68000
        line % (left - 5, base + 2.5, left - 2, base + 2.5),    # a minus
        line % (left, base + 3, right, base + 3),               # struck through
        line % (left + 8.9, base, left + 8.9, base + 0.7),      # a decimal point
        patch % (left - 1, base + 1, right - left + 3, 4.5),    # covered but for the edges
        patch % (left + 4.2, base - 0.5, 4.7, 7),               # one digit covered
        line % (x0 + 0.5, y0 + 2, x0 + 0.5, y1 - 2),            # along the border, where a letter may be cut or not
        line % (x1 - 0.5, y0 + 2, x1 - 0.5, y1 - 2),
    ):
        assert refused(bind, behind(given, "f1040", drawn_over(filled, content)), stamp=None) == (
            "read_back_failed", {"form": "f1040", "line": "1a"}), content
    tick = filled.boxes["filing_status.single"].rects[0].pdf
    x, y = (tick[0] + tick[2]) / 2, (tick[1] + tick[3]) / 2
    for content in (b"q %.1f %.1f 2.2 2.2 re f Q\n" % (x - 1.1, y - 1.1), line % (x - 2.5, y, x + 2.5, y)):  # a dot, a minus
        assert refused(bind, behind(given, "f1040", drawn_over(bare.sheets["f1040"], content)), stamp=None) == (
            "read_back_failed", {"form": "f1040", "line": "filing_status.single"})


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_letter_that_reaches_the_edge_of_its_cell(side, printed, monkeypatch):
    """It is cut 1 pt from the border, or not, by what pdfium drew before in any file. Which of the two it does here nobody
    can tell, so both are drawn: a stroke that goes on to the border, or ends at the inner edge. A stroke is the colour of
    the last two pixels inside, of those between, and of the one at the border."""
    name = "Example Savings Holdings of Example Savings Company Series B of Example City Ltd"  # as long as the cell
    given = printed(Packet(goal="file", year=2025, sheets=[sheet("sched_b", {"interest_2.payer": name})]))
    place, real = given.sheets["sched_b"].boxes["interest_2.payer"].rects[0].pdf, packet_pdf._print

    def bound(*strokes):
        turns = iter((strokes[0], None, strokes[1]))  # the file, the empty form, and the one that the filler wrote

        def drawn(page):
            paper = real(page)
            if (stroke := next(turns)) is not None:
                (left, top, right, bottom), (first, _, last, _) = paper.area(place), paper.area(place, -BORDER_PT)
                outwards = range(last - 2, right) if side == "right" else range(first + 1, left - 1, -1)
                inside, between, border = stroke
                row = bytearray(paper.rows[(top + bottom) // 2])
                for x, pixel in zip(outwards, [inside] * 2 + [between] * (len(outwards) - 3) + [border], strict=True):
                    row[x] = pixel
                paper.rows[(top + bottom) // 2] = bytes(row)
            return paper

        monkeypatch.setattr(packet_pdf, "_print", drawn)
        return bind(given, stamp=None)

    whole, cut, broken, outside, none = (0, 0, 0), (0, 255, 255), (0, 255, 0), (255, 0, 0), (255, 255, 255)
    assert bound(cut, whole) and bound(whole, cut) and bound(whole, whole)
    for file, form in ((broken, cut), (cut, broken), (outside, none), (none, outside)):  # no letter does that
        assert refused(bound, file, form) == ("read_back_failed", {"form": "sched_b", "line": "interest_2.payer"})


@pytest.mark.parametrize("pack", ["f1040", "sched_a", "sched_oi"])
def test_letters_that_reach_out_of_their_place(pack, printed):
    """These do most, to the left, down and up. It is a pixel more or less by where a cell stands, so every cell has them."""
    cells = {field.line: "j|\u00fe\u00c5" for field in federal_pack(pack, 2025).fields
             if field.type == "text" and not field.comb and not field.format and (field.maxlen or 9) > 3}
    given = printed(Packet(goal="file", year=2025, sheets=[sheet(pack, cells)]))
    assert given.packet.sheets[0].cells.keys() == cells.keys() and bind(given, stamp=None)


def test_nothing_hides_under_the_stamp():
    given = on_paper("rw01_single_68000")
    x0, y0, x1, y1 = stamp_check(bind(given, stamp=DRAFT_STAMP), DRAFT_STAMP)["pages"][0]["box"]
    for content in (b"BT /F1 5 Tf %.1f %.1f Td (Jo) Tj ET\n" % (x0 + 9, y0 + 2),
                    b"BT 3 Tr /F1 5 Tf %.1f %.1f Td (999884501) Tj ET\n" % (x0 + 9, y0 + 2),  # to be copied, not to be seen
                    b"q 0 0 0 rg %.1f %.1f 2 2 re f Q\n" % (x0 + 9, y0 + 2),
                    b"q 0 0 0 rg %.1f %.1f 3 3 re f Q\n" % (x1 + 3, y0)):
        changed = drawn_over(given.sheets["f1040"], content)
        assert refused(bind, behind(given, "f1040", changed), stamp=DRAFT_STAMP) == (
            "read_back_failed", {"form": "f1040", "line": None}), content


@pytest.mark.parametrize("ink", [b"1 1 1 rg", b"3 Tr"])
def test_letters_that_nobody_sees_are_no_entry(ink, printed):
    """Even if the filler itself had written them so. The rule under the cell lies in the place of the letters."""
    given, bare = (printed(Packet(goal="file", year=2025, sheets=[sheet("f1040", cells)]), None)
                   for cells in ({"1a": 68000}, {}))
    x, y, *_ = given.sheets["f1040"].boxes["1a"].rects[0].pdf

    def drawn(ink):
        return drawn_over(bare.sheets["f1040"], b"q BT %s /F1 9 Tf %.1f %.1f Td (68000) Tj ET Q\n" % (ink, x + 20, y + 1))

    assert bind(behind(given, "f1040", drawn(b"0 g"), form=drawn(b"0 g")), stamp=None)
    assert refused(bind, behind(given, "f1040", drawn(ink), form=drawn(ink)), stamp=None) == (
        "read_back_failed", {"form": "f1040", "line": "1a"})


def test_what_the_filler_itself_did_wrong_is_refused(printed):
    """The file is compared with the filled form, so that has to show each entry and nothing beside it."""
    given = on_paper("rw01_single_68000")
    filled, bare = (each.sheets["f1040"] for each in (given, printed(with_cells(given.packet, filing_status__single=None))))
    (x, y, *_), tick = (filled.boxes[line].rects[0].pdf for line in ("1a", "filing_status.single"))
    blot = b"q 0 0 0 rg %.1f %.1f %.1f %.1f re f Q\n"
    for pdf, line in ((bare.pdf, "filing_status.single"),  # no tick at all
                      (drawn_over(filled, blot % (tick[0], tick[1], 8, 8)), "filing_status.single"),
                      (drawn_over(filled, blot % (x + 5, y + 3, 1, 6)), "1a")):  # a 1 before 68000
        assert refused(bind, behind(given, "f1040", pdf, form=pdf), stamp=None) == (
            "read_back_failed", {"form": "f1040", "line": line})


def a_note(writer):
    writer.pages[0][NameObject("/Annots")] = ArrayObject([writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Square"),
        NameObject("/Rect"): ArrayObject(map(NumberObject, (500, 300, 580, 340)))}))])


@pytest.mark.parametrize("change, form", [
    (a_note, "f1040"),
    (lambda writer: writer.pages[0].__setitem__(NameObject("/UserUnit"), NumberObject(2)), "f1040"),  # twice as large
    (lambda writer: writer.pages[-1].__setitem__(NameObject("/AA"), DictionaryObject()), "sched_d"),
    (lambda writer: writer.pages[0].rotate(90), "f1040"), (lambda writer: writer.pages[0].rotate(180), "f1040"),
    (lambda writer: writer.pages[0].__setitem__(NameObject("/CropBox"), ArrayObject(map(NumberObject, (0, 0, 612, 700)))),
     "f1040"),
    (lambda writer: writer.add_js("app.alert('x')"), "sched_d"), (lambda writer: writer.add_metadata({"/Title": "x"}), None),
    (lambda writer: writer.add_page(writer.pages[0]), "sched_d"),  # one page too many
])
def test_a_finished_file_that_was_changed_is_refused(change, form, monkeypatch):
    """What some viewers show and others do not is in no picture of the page, so it may not be there at all."""
    given, real = on_paper("rc08_stock_gains"), packet_pdf._read_back

    def changed(data, *others):
        writer = PdfWriter(clone_from=io.BytesIO(data))
        change(writer)
        return real(written(writer), *others)

    monkeypatch.setattr(packet_pdf, "_read_back", changed)
    if form is None:
        assert bind(given, stamp=None)
    else:
        assert refused(bind, given, stamp=None) == ("read_back_failed", {"form": form, "line": None})


def test_the_edges_of_an_area_belong_to_it():
    page = packet_pdf._Print([bytes([0, 200, 200, 0])] * 4, (0, 0, 0.96, 0.96), 0)  # four by four pixels at 300 dpi
    assert page.area((0, 0, 0.96, 0.96)) == (0, 0, 4, 4) and page.area((-9, -9, 0.96, 0.96))[:2] == (0, 0)
    assert page.ink((0, 0, 0.96, 0.96)) == 0.5
    letter = packet_pdf._Letter("x", 100.0, 100.0, 10.0)
    x, y = (letter.area[0] + letter.area[2]) / 2, (letter.area[1] + letter.area[3]) / 2
    for rect, inside in (((x, y, x + 1, y + 1), True), ((x - 1, y - 1, x, y), True), ((x + 0.01, y, x + 1, y + 1), False),
                         ((x, y - 1, x + 1, y - 0.01), False)):
        assert packet_pdf._within(letter, [rect]) is inside


@pytest.mark.parametrize("key, line, value, up, right, wrong", [
    ("f1040", "1a", 68000, 3, b"[(6)(8)(000)] TJ", b"[(6) 1112 (8) -556 (000)] TJ"),  # the 8 goes back before the 6
    ("f1040x", "explanation", "One. Two.", 90, b"(One.) Tj 0 -20 Td (Two.) Tj", b"(One.) Tj 0 20 Td (Two.) Tj"),
])
def test_the_order_on_the_page_counts_and_not_that_in_the_file(key, line, value, up, right, wrong, printed):
    given, empty = (printed(Packet(goal="file", year=2025, sheets=[sheet(key, cells)]), None)
                    for cells in ({line: value}, {}))
    box = given.sheets[key].boxes[line]
    x, y, *_ = box.rects[0].pdf

    def drawn(text):
        content = b"BT /F1 9 Tf %.1f %.1f Td %s ET\n" % (x + 20, y + up, text)
        pdf = drawn_over(empty.sheets[key], content, box.page - 1)
        return behind(given, key, pdf, form=pdf)  # as if the filler had written it so: the letters alone decide

    assert bind(drawn(right), stamp=None)
    assert refused(bind, drawn(wrong), stamp=None) == ("read_back_failed", {"form": key, "line": line})


def test_pages_in_the_wrong_order_or_lost_are_refused(monkeypatch):
    given = on_paper("rw01_single_68000")
    writer = PdfWriter()
    for page in reversed(PdfReader(io.BytesIO(given.sheets["f1040"].pdf)).pages):
        writer.add_page(page)
    assert refused(bind, behind(given, "f1040", written(writer)), stamp=None)[0] == "read_back_failed"
    add, seen = packet_pdf._add_page, []
    monkeypatch.setattr(packet_pdf, "_add_page", lambda out, page: seen.append(page) or (len(seen) == 1 and add(out, page)))
    assert refused(bind, given, stamp=None) == ("read_back_failed", {"form": "f1040", "line": None})


# ── what does not go on paper ────────────────────────────────────────────────
@pytest.mark.parametrize("change, field", [
    ({"people": {"taxpayer": PersonLine(first="José", last="小明")}}, "taxpayer.last"),
    ({"people": {"spouse": PersonLine(occupation="👩‍🏫")}}, "spouse.occupation"),
    ({"address": Address(street="上海路 1")}, "address.street"),
    ({"address": Address(city="Kraków", state="ł")}, "address.state"),
    ({"home_address": "Αθήνα"}, "home_address"),
    ({"phone": "555\u260e0142"}, "phone"),
    ({"bank": Bank(account="99九")}, "bank.account"),
    # pdfium has these from a font of the computer, which the file would name and not contain.
    ({"people": {"taxpayer": PersonLine(first="Aleš", last="Muñoz")}}, "taxpayer.first"),
    ({"address": Address(street="5 Ÿork Row")}, "address.street"),
])
def test_letters_the_form_cannot_print_are_named_before_anything_is_filled(change, field, tmp_path, monkeypatch):
    monkeypatch.setattr(packet_pdf, "fill_form", None)
    packet, personal = packet_of(computed("rw01_single_68000")), PERSONAL.model_copy(update=change)
    assert refused(packet_pdf.typeset, packet, personal, folder=tmp_path / "work") == ("not_printable", {"field": field})
    assert not (tmp_path / "work").exists()


def test_letters_in_the_packets_own_words(tmp_path):
    def field(packet):
        code, params = refused(packet_pdf.typeset, packet, folder=tmp_path)
        assert code == "not_printable"
        return params["field"]

    packet = packet_of(computed("ds01_arrival"))
    assert field(with_cells(packet, special_processing__other_text="Dual Status 返回")) == (
        "f1040.special_processing.other_text")
    packet.statements.append(Statement(code="note", title="Note", text=["fine", "nicht schön, aber ≥ 1"]))
    assert field(packet) == "statement.note"
    assert unprintable("José “Pepe” Muñoz – Straße 5…") == [] and unprintable("李 Li ě") == ["ě", "李"]
    assert [has_plain_form(text) for text in ("Šimek", "Œuvre", "Wałęsa", "Jose", "李", "Š 李")] == [
        True, True, True, True, False, False]


def test_full_width_details_are_written_plain(printed):
    """A Chinese keyboard types them, in a name as in an address."""
    wide = PERSONAL.model_copy(update={"people": {"taxpayer": PersonLine(first="Ａｄａ", last="Ｌｉｎ", tax_id="999-88-4501")},
                                       "address": Address(street="１２　Ｏａｋ　Ｓｔ．")})
    given = printed(packet_of(computed("rw01_single_68000")), wide)
    said = given.sheets["f1040"].printed
    assert (said["name.first"], said["name.last"], said["mailing_address.street"]) == ("Ada", "Lin", "12 Oak St.")
    assert bind(given, stamp=None)


def test_every_letter_that_is_allowed_is_printed(printed):
    """All of them in the wrapped cell of Form 1040-X and in a statement; ``bind`` reads each one back."""
    letters = " ".join(sorted(packet_pdf._LETTERS - {" "}))
    packet = Packet(goal="amend", year=2025, sheets=[sheet("f1040x", {"explanation": letters}, role="amended_return")],
                    statements=[Statement(code="note", title="Letters", text=[letters])])
    given = printed(packet)
    data = bind(given, stamp=None)
    assert words(data, 1, given.sheets["f1040x"].boxes["explanation"]) == letters
    assert " ".join(PdfReader(io.BytesIO(data)).pages[2].extract_text().split()).count("ý þ ÿ € ™") == 1
    # None of them brings a font of this computer into the file.
    plain = Packet(goal="amend", year=2025, sheets=[sheet("f1040x", {"explanation": "abc"}, role="amended_return")])
    assert fonts(data) == fonts(bind(printed(plain), stamp=None)) | {"/Helvetica"}


def fonts(data):
    return {str(font.get_object()["/BaseFont"]) for page in PdfReader(io.BytesIO(data)).pages
            for font in page["/Resources"].get("/Font", {}).values()}


def test_an_amount_below_zero_has_parentheses(printed):
    """Pub. 17 (2025) p. 16: "put the amount in parentheses rather than using a minus sign". Schedule D, line 21, has them on
    the form."""
    packet = packet_of(computed("rw01_single_68000"))
    packet.sheets.append(sheet("sched_d", {"7": -5749, "16": -5749, "21": 3000}))
    packet.sheets.append(sheet("f8949", {"short_term.2.h": -110, "short_term.2.d": 90}))
    given = printed(packet)
    for key, texts in {"sched_d": {"7": "(5749)", "16": "(5749)", "21": "3000"},
                       "f8949": {"short_term.2.h": "(110)", "short_term.2.d": "90"}}.items():
        assert texts.items() <= given.sheets[key].printed.items()
    data = bind(given, stamp=None)
    assert words(data, 2, given.sheets["sched_d"].boxes["7"]) == "(5749)"


@pytest.mark.parametrize("personal, name", [(PERSONAL, "Zoë D'Arçy"), (None, "_" * 30)])
def test_the_line_across_the_top_of_form_1040x(personal, name, printed):
    """For a spouse who died (i1040x (Rev. December 2025) p. 5). The stamp stands beside it and not on it."""
    amended = sheet("f1040x", {}, role="amended_return", joint=True)
    amended.top = "Deceased: {spouse.full}, June 9, 2025"
    packet = Packet(goal="amend", year=2025, sheets=[amended])
    given = printed(packet, personal)
    box = given.sheets["f1040x"].boxes["top"]
    for stamp in (None, DRAFT_STAMP):
        assert words(bind(given, stamp=stamp), 0, box) == f"Deceased: {name}, June 9, 2025"
    amended.top = "Deceased: {spouse.full}, {}"
    assert printed(packet, personal).sheets["f1040x"].printed["top"] == f"Deceased: {name}, {'_' * 30}"
    # Another line there than the packet's is no line of the packet.
    amended.top = ""
    assert refused(bind, behind(printed(packet, personal), "f1040x", given.sheets["f1040x"].pdf), stamp=None)[0] == "read_back_failed"


def test_typographic_marks_are_written_plain(printed):
    typed = "My employer\u2019s \u201cW\u20112\u201d \u2014 2024\u20132025\u2026\u00a0Jose\u0301 \u202a555-0142\u202c"
    given = printed(Packet(goal="amend", year=2025, sheets=[sheet("f1040x", {"explanation": typed}, role="amended_return")]))
    box = given.sheets["f1040x"].boxes["explanation"]
    assert words(bind(given, stamp=None), 1, box) == "My employer's \"W-2\" - 2024-2025... José 555-0142"


def test_a_line_break(printed):
    """Kept where the cell has several lines; elsewhere a space, or the words around it would run together."""
    packet = packet_of(computed("ds01_arrival"))
    given = printed(with_cells(packet, special_processing__other_text="Dual\nStatus Return"))
    box = given.sheets["f1040"].boxes["special_processing.other_text"]
    assert words(bind(given, stamp=None), 0, box) == "Dual Status Return"
    given = printed(Packet(goal="amend", year=2025, sheets=[sheet("f1040x", {"explanation": "My Form W-\n2.\n\nTwo."})]))
    place = given.sheets["f1040x"].boxes["explanation"].rects[0].pdf
    with pdfium.PdfDocument(bind(given, stamp=None)) as document:
        found = document[1].get_textpage().get_text_bounded(*place)
    assert found.split()[-1] == "Two." and "\n" in found  # pdfium itself joins "W-" and "2"


def test_what_does_not_fit_is_named_and_never_cut(printed):
    packet = packet_of(computed("rc08_stock_gains"))

    def named(**line):
        return printed(packet, Personal(people={"taxpayer": PersonLine(**line)}))

    assert bind(named(last="W" * 28), stamp=None)  # to the edge of its cell; then one letter more, of which most is seen
    assert refused(named, last="W" * 28 + "i") == ("does_not_fit", {"form": "f1040", "line": "name.last"})
    assert refused(named, first="Maria " * 12) == ("does_not_fit", {"form": "f1040", "line": "name.first"})
    assert refused(named, ip_pin="3141592") == ("does_not_fit", {"form": "f1040", "line": "identity_protection_pin"})


@pytest.mark.parametrize("key, line, words_, fits", [
    ("f1040x", "explanation", "Line 12: the Form W-2 of my employer shows more tax withheld than my return did. ", 26),
    ("f1040x", "explanation", "Mm" + "m" * 38 + " ", 17),   # the engine would let an 18th line pass
    ("f8843", "home_country_address", "a bc ", 60),         # and finds this too much
])
def test_the_last_line_of_a_long_text(key, line, words_, fits, printed):
    """The engine measures one line exactly and estimates several. There the page decides: the last line has to be whole.
    Words of the packet that are not go to the pen, and the rest of the file is not lost over them."""
    def long(times):
        packet = Packet(goal="file", year=2025, sheets=[sheet(key, {line: (words_ * times).strip()})])
        return printed(packet, None), packet

    given, packet = long(fits)
    assert bind(given, stamp=None) and given.packet == packet and line in given.sheets[key].printed
    given, packet = long(fits + 1)
    assert bind(given, stamp=None) and line not in given.sheets[key].printed
    assert line in packet.sheets[0].cells and packet.by_hand == []  # what the caller has is as it was
    due = packet.model_copy(deep=True)
    del due.sheets[0].cells[line]
    due.sheets[0].blanks[line] = Blank(by_hand="not_printed")
    due.by_hand = [ByHand(code="not_printed", at=[CellAt(sheet=key, line=line)])]
    assert given.packet == due


def test_words_for_the_pen_are_one_entry(printed):
    """However many cells they are for, and beside those that were for the pen before."""
    before, long = CellAt(sheet="f1040", line="1z"), "Example " * 12
    packet = Packet(goal="file", year=2025, sheets=[sheet("sched_oi", {"a": long, "b": "Brazil", "e": long})],
                    by_hand=[ByHand(code="signature"), ByHand(code="not_printed", at=[before])])
    given = printed(packet, None)
    assert [entry.code for entry in given.packet.by_hand] == ["signature", "not_printed"]
    assert given.packet.by_hand[1].at == [before, CellAt(sheet="sched_oi", line="a"), CellAt(sheet="sched_oi", line="e")]
    assert given.sheets["sched_oi"].printed == {"b": "Brazil"}


def test_an_address_abroad_that_is_too_long(printed):
    """What the person typed is refused, for them to write it shorter. Nothing else can."""
    packet = Packet(goal="file", year=2025, sheets=[sheet("f8843", {})])
    assert bind(printed(packet, Personal(home_address="a bc " * 60)), stamp=None)
    assert refused(printed, packet, Personal(home_address="a bc " * 61)) == (
        "does_not_fit", {"form": "f8843", "line": "home_country_address"})


def test_a_name_too_long_for_the_page_that_repeats_it(printed, monkeypatch):
    """The filler leaves that place blank. What does not fit is the name, which the person typed."""
    real = packet_pdf.fill_form
    monkeypatch.setattr(packet_pdf, "fill_form", lambda pack, *args, **kwargs: real(
        pack.model_copy(update={"mirrors": {}}), *args, **kwargs))
    assert refused(printed, packet_of(computed("rc10_wash_sale"))) == ("does_not_fit", {"form": "f8949", "line": "name"})


@pytest.mark.parametrize("written", [{"1a": 68001}, {}])
def test_a_filler_that_writes_something_else(written, printed, monkeypatch):
    real, packet = packet_pdf.fill_form, packet_of(computed("rw01_single_68000"))
    monkeypatch.setattr(packet_pdf, "fill_form", lambda pack, values, *args, **kwargs: real(
        pack, {line: value for line, value in values.items() if line != "1a"} | written, *args, **kwargs))
    assert refused(printed, packet) == ("read_back_failed", {"form": "f1040", "line": "1a"})


@pytest.mark.parametrize("cells, lines", [
    ({"no_such_line": "999884501"}, ["no_such_line"]),
    ({"filing_status__mfj": True}, ["filing_status.mfj", "filing_status.single"]),  # two answers to one question
])
def test_what_the_filler_would_refuse(cells, lines, printed):
    """Its text names lines, and beside them what it was given. The lines at fault go on, and nothing else."""
    assert refused(printed, with_cells(packet_of(computed("rw01_single_68000")), **cells)) == (
        "fill_refused", {"form": "f1040", "lines": lines})


def test_a_blank_that_is_not_here(tmp_path, monkeypatch):
    packet = packet_of(computed("rc08_stock_gains"))
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "none"))
    assert refused(packet_pdf.typeset, packet, folder=tmp_path / "work") == ("blank_needed", {"forms": ["f1040", "sched_d"]})
    monkeypatch.undo()
    asked = []

    def fetch(pack):
        asked.append(pack.form)
        return packet_pdf.cached_blank_path(pack.source_url, pack.pdf_sha256)

    monkeypatch.setattr(packet_pdf, "fetch_pack_blank", fetch)
    assert typeset(packet, folder=tmp_path / "work", download=True).sheets and len(asked) == 2


# ── the work folder and what may be said ─────────────────────────────────────
def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_the_work_folder_is_private_and_gone_afterwards(tmp_path, monkeypatch):
    work, packet = tmp_path / ".work", packet_of(computed("rc08_stock_gains"))
    work.mkdir(mode=0o755)
    (work / "left.pdf").write_text("999-88-4501")  # by a call that was killed
    held, seen, engine_ = [(work / "left.pdf").open("rb")], [], packet_pdf.verify_filing

    def look(items, **kwargs):
        seen.append((mode(work), sorted((path.name, mode(path)) for path in work.iterdir())))
        held.extend(path.open("rb") for path in sorted(work.iterdir()))
        return engine_(items, **kwargs)

    monkeypatch.setattr(packet_pdf, "verify_filing", look)
    typeset(packet, PERSONAL, folder=work)
    assert seen == [(0o700, [(".lock", 0o600), ("f1040.pdf", 0o600), ("sched_d.pdf", 0o600)])] and not work.exists()
    for file in held:  # what was in the files is overwritten, not only no longer listed
        with file:
            content = file.read()
        assert (len(content) >= 11 or file.name.endswith(".lock")) and content[:5] not in (b"999-8", b"%PDF-")


@pytest.mark.parametrize("step", [
    "fill_form", "_flat", "line_boxes", "verify_filing", "_check_fit", "_paper_checks", "_laid_out"])
def test_a_failure_in_the_middle_leaves_nothing(step, tmp_path, monkeypatch):
    packet = packet_of(computed("rc08_stock_gains"), Statement(code="note", title="Note", text=["Text."]))
    real, calls = getattr(packet_pdf, step), []

    def fails(*args, **kwargs):
        calls.append(step)
        if len(calls) == 2 or step in ("verify_filing", "_paper_checks", "_laid_out"):
            raise RuntimeError("on purpose")
        return real(*args, **kwargs)

    monkeypatch.setattr(packet_pdf, step, fails)
    with pytest.raises(RuntimeError, match="on purpose"):
        typeset(packet, PERSONAL, folder=tmp_path / "work")
    assert not (tmp_path / "work").exists() and logging.getLogger("pypdf").level == logging.NOTSET


@pytest.mark.parametrize("step", ["_empty", "fill_form", "read_bytes", "verify_filing", "_check_fit", None])
def test_a_deleted_return_does_not_come_back(step, tmp_path, monkeypatch):
    """The filler makes the folder of what it writes, and with it the folder of a return that is gone."""
    packet, home = packet_of(computed("rc08_stock_gains")), Workspace.open(tmp_path, 2025, return_id="r1")
    home.save_answers(profile=None, interview={"return_answers": {}}, expected_revision=None)
    packet_pdf._empty.cache_clear()
    owner = Path if step == "read_bytes" else packet_pdf
    real = getattr(owner, step) if step else None

    def deleted(*args, **kwargs):
        if home.root.exists():
            home.purge_return()
        return real(*args, **kwargs)

    if step:
        monkeypatch.setattr(owner, step, deleted)
    else:
        home.purge_return()  # before it starts, while it waited for the lock
    with pytest.raises(WorkspaceMissingError) as gone:
        typeset(packet, PERSONAL, folder=home.root / ".work")
    assert not home.root.exists() and str(tmp_path) not in "".join(traceback.format_exception_only(gone.value))


def test_a_file_that_is_missing_for_another_reason_is_no_deleted_return(tmp_path, monkeypatch):
    monkeypatch.setattr(packet_pdf, "line_boxes", lambda *_, **__: open(tmp_path / "none"))
    with pytest.raises(FileNotFoundError) as error:
        typeset(packet_of(computed("rw01_single_68000")), PERSONAL, folder=tmp_path / ".work")
    assert not isinstance(error.value, WorkspaceMissingError) and not (tmp_path / ".work").exists()


def test_only_a_work_folder_is_emptied(tmp_path):
    packet = packet_of(computed("rw01_single_68000"))
    for name in ("meta.json", "documents/w2.pdf"):
        there = tmp_path / name.partition("/")[0] / "return" / name
        there.parent.mkdir(parents=True)
        there.write_text("kept")
        for call in (partial(typeset, packet), clear_work):
            with pytest.raises(ValueError, match="no work folder"):
                call(folder=tmp_path / name.partition("/")[0] / "return")
        assert there.read_text() == "kept"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "photo.jpg").write_text("kept")
    link, inner = tmp_path / "link", tmp_path / "work"
    link.symlink_to(elsewhere)
    typeset(packet, folder=link)
    inner.mkdir()
    (inner / "f1040.pdf").symlink_to(elsewhere / "photo.jpg")
    typeset(packet, folder=inner)
    assert (elsewhere / "photo.jpg").read_text() == "kept" and [p.name for p in elsewhere.iterdir()] == ["photo.jpg"]
    assert not link.is_symlink() and not link.exists() and not inner.exists()


def test_what_a_killed_call_left_is_cleared_at_the_start_of_the_app(tmp_path):
    work = tmp_path / ".work"
    clear_work(work)  # nothing there
    work.mkdir()
    (work / "f1040.pdf").write_text("999-88-4501")
    with (work / "f1040.pdf").open("rb") as held:
        clear_work(work)
        assert not work.exists() and b"999-88-4501" not in held.read()


def test_no_value_in_an_error_a_warning_or_a_log(printed, caplog, capfd, recwarn, monkeypatch):
    caplog.set_level(0)
    packet = packet_of(computed("rw01_single_68000"), CHOICE)
    given, real = printed(packet), packet_pdf.fill_form

    def loud(pack, values, *args, **kwargs):  # pypdf's own words, generic/_appearance_stream.py
        logging.getLogger("pypdf.generic._appearance_stream").warning(
            "Text string '%s' contains characters not supported by font encoding.", values.get("name.last"))
        logging.getLogger("pypdfium2._helpers").error("%s", values.get("identifying_number"))
        return real(pack, values, *args, **kwargs)

    monkeypatch.setattr(packet_pdf, "fill_form", loud)
    bind(printed(packet), stamp=DRAFT_STAMP)
    pin = PERSONAL.model_copy(update={"people": {"taxpayer": PersonLine(last="Muñoz", tax_id="999884501", ip_pin="31415x")}})
    assert refused(printed, packet, pin) == ("fill_refused", {"form": "f1040", "lines": ["identity_protection_pin"]})
    assert given.papers
    for shown in (repr(given), repr(given.sheets), repr(given.papers), caplog.text, *capfd.readouterr(),
                  " ".join(str(w.message) for w in recwarn)):
        assert not [secret for secret in SECRETS if secret in shown]
    logging.getLogger("pypdf").warning("heard again")
    assert "heard again" in caplog.text


@pytest.mark.parametrize("typed, where", [
    ({"people": {"taxpayer": {"tax_id": 999884501}}}, ("people", "taxpayer", "tax_id")),
    ({"people": {"taxpayer": {"999884501": ""}}}, ("people", "taxpayer", "*")),
    ({"people": {"taxpayer": "999884501"}}, ("people", "taxpayer")),
    ({"people": {"999884501": {}}}, ("people",)), ({"people": {"dependent_0": {"last": "999884501"}}}, ("people",)),
    ({"bank": {"kind": "999884501"}}, ("bank", "kind")), ({"999884501": ""}, ("*",)), ("999884501", ()),
])
def test_an_error_about_personal_details_says_where_and_nothing_more(typed, where):
    with pytest.raises(ValidationError) as refused:
        Personal.model_validate(typed)
    error = refused.value
    assert [found["loc"] for found in error.errors()] == [where]
    assert "999884501" not in f"{error} {error!r} {error.errors()} {error.json()}" and error.__context__ is None


# ── statements ───────────────────────────────────────────────────────────────
CHOICE = Statement(code="first_year_choice", title="First-Year Choice Statement under Section 7701(b)(4)", signed=True,
                   text=["I choose to be treated as a U.S. resident for part of 2025. " * 14] * 12)


def test_a_statement_of_several_pages(printed):
    given = printed(packet_of(computed("rc01_joint_interest_below_threshold"), CHOICE))
    data = bind(given, stamp=None)
    pages = [" ".join(page.extract_text().split()) for page in PdfReader(io.BytesIO(data)).pages][2:]
    assert len(pages) == 3 and all("José A. Muñoz & Zoë D'Arçy" in page and "999884501" in page for page in pages)
    for number, page in enumerate(pages, 1):
        assert "Statement attached to Form 1040, tax year 2025" in page and f"Page {number} of 3" in page
        assert (CHOICE.title in page) and ("(continued)" in page) == (number > 1)
    assert sum(page.count("choose") for page in pages) == 14 * 12
    assert all("Address 12 Example Street, Apt. 4B, Springfield, IL 62704" in page for page in pages)
    assert [page.count("signature") for page in pages] == [0, 0, 2] and pages[2].count("Date") == 2
    for paper in given.papers:  # real widths: nothing runs past the right margin, and nothing off the page
        assert all(x + packet_pdf.text_width(text, size) <= 558.01 for x, _, size, text in paper.words)
        assert min(y for _, y, _, _ in paper.words) == 40 and min(y for _, y, _ in paper.rules) >= 66


def test_a_statement_without_details_has_lines_to_write_on(printed):
    given = printed(packet_of(computed("rw01_single_68000"), Statement(code="note", title="Note", text=["W" * 90])), None)
    assert bind(given, stamp=None)
    paper, = given.papers
    assert [text for x, y, _, text in paper.words if y == 728] == ["", ""] and len(paper.rules) == 3  # and one for the address
    assert "".join(text for _, _, _, text in paper.words if set(text) == {"W"}) == "W" * 90  # broken, not cut


TREATY = Statement(code="treaty_rates", title="Statement", details={0: "home_address", 2: "address.us_line"},
                   text=[f"Permanent address: {'_' * 60}", "2.", f"Here: {'_' * 60}"])


def test_a_statement_takes_the_address_in_place_of_the_line_to_write_on(printed):
    def paragraphs(personal):
        given = printed(packet_of(computed("rw01_single_68000"), TREATY), personal)
        assert bind(given, stamp=None)
        return [text for _, _, size, text in given.papers[0].words if size == 10.5]

    here = "Here: 12 Example Street, Apt. 4B, Springfield, IL 62704"
    assert paragraphs(PERSONAL) == ["Permanent address: 1 Example Road Maputo, Mozambique", "2.", here]
    assert paragraphs(None) == TREATY.text
    # An address abroad is none "in the United States": the line stays, to write one or nothing on it.
    abroad = PERSONAL.model_copy(update={"address": Address(street="1 Example Road", city="Maputo",
                                                            foreign_country="Mozambique")})
    assert paragraphs(abroad) == ["Permanent address: 1 Example Road Maputo, Mozambique", "2.", TREATY.text[2]]


def test_a_statement_is_signed_by_those_who_sign_the_return(printed):
    """"your spouse must also sign" a joint return (i1040gi (2025) p. 65), but one who died does not (p. 12)."""
    packet = packet_of(computed("rc01_joint_interest_below_threshold"), CHOICE)
    for people, lines in ((["taxpayer", "spouse"], ["Your signature", "Spouse's signature"]),
                          (["taxpayer"], ["Your signature"])):
        packet.by_hand = [ByHand(code="signature", params={"people": people})]
        said = [text for paper in printed(packet).papers for *_, text in paper.words]
        assert [text for text in said if "signature" in text] == lines
        assert said.count("José A. Muñoz & Zoë D'Arçy") == 3  # whose return it is does not change


def test_the_layout_of_a_statement():
    """Half an inch between the last words and the line to sign on, and the lines clear of each other."""
    note = Statement(code="note", title="Note", text=["One.", "Two."], signed=True)
    paper, = packet_pdf._laid_out(note, packet_of(computed("rw01_single_68000")), Personal(), False)
    assert [(x, y, text) for x, y, _, text in paper.words[7:-1]] == [
        (54, 645, "Note"), (54, 619, "One."), (54, 597, "Two."), (54, 529, "Your signature"), (390, 529, "Date")]
    assert paper.rules == [(54, 723, 372), (390, 723, 558), (54, 692, 558), (54, 539, 372), (390, 539, 558)]
    # One that has the address among its lines does not say it twice.
    note.details = {0: "address.line"}
    paper, = packet_pdf._laid_out(note, packet_of(computed("rw01_single_68000")), Personal(), False)
    assert [(x, y, text) for x, y, _, text in paper.words[5:6]] == [(54, 676, "Note")] and "Address" not in {
        text for *_, text in paper.words}


def test_a_signature_never_falls_off_its_page():
    packet = packet_of(computed("rc01_joint_interest_below_threshold"))
    for lines in range(20, 32):  # of 27 that a page holds
        statement = Statement(code="note", title="Note", signed=True, text=["Text."] * lines)
        papers = packet_pdf._laid_out(statement, packet, PERSONAL, True)
        assert [text for paper in papers for *_, text in paper.words].count("Date") == 2
        assert min(y for paper in papers for _, y, _ in paper.rules) >= 66


@pytest.mark.parametrize("change", [
    lambda text: text.replace("2025. ", "2024. ", 1), lambda text: text.replace("resident", "", 1),
    lambda text: text + " also",
])
def test_a_changed_statement_is_refused(change, printed, monkeypatch):
    given = printed(packet_of(computed("rw01_single_68000"), CHOICE))
    real = packet_pdf._drawn

    def other(papers, stamp, *, words=True):
        x, y, size, text = papers[0].words[8]
        papers[0].words[8] = (x, y, size, change(text) if words else text)
        try:
            return real(papers, stamp, words=words)
        finally:
            papers[0].words[8] = (x, y, size, text)

    monkeypatch.setattr(packet_pdf, "_drawn", other)
    code, params = refused(bind, given, stamp=None)
    assert (code, params["form"]) == ("read_back_failed", "first_year_choice")


# ── stamps ───────────────────────────────────────────────────────────────────
def test_every_page_has_the_stamp(printed):
    packet = packet_of(computed("ni01_dividends_30_percent"), CHOICE)
    packet.sheets.append(sheet("f8843", {}, role="attachment"))
    given = printed(packet)
    data = bind(given, stamp=DRAFT_STAMP)
    found = stamp_check(data, DRAFT_STAMP)
    assert found["ok"] and len(found["pages"]) == sum(s.pages for s in given.sheets.values()) + len(given.papers)
    sizes = {tuple(round(float(v)) for v in page.mediabox[2:]) for page in PdfReader(io.BytesIO(data)).pages}
    assert sizes == {(612, 792), (792, 612)}  # US Letter; Schedule NEC lies on its side
    assert not stamp_check(bind(given, stamp=None), DRAFT_STAMP)["ok"]


def test_the_stamp_keeps_clear_of_the_cells(monkeypatch):
    """Its place is looked for on the empty form, so it is told where the cells are. In 2025 it is always the margin."""
    given = on_paper("rw01_single_68000")
    filled = given.sheets["f1040"]
    form = packet_pdf._empty(filled.blank, federal_pack("f1040", 2025).pdf_sha256)
    for number, fields in enumerate(form.fields, 1):
        cells = [rect.pdf for box in filled.boxes.values() if box.page == number for rect in box.rects]
        assert cells and {tuple(map(round, cell)) for cell in cells} <= {tuple(map(round, rect)) for rect in fields}
    usual = stamp_check(bind(given, stamp=DRAFT_STAMP), DRAFT_STAMP)["pages"][0]["box"]
    assert usual[0] >= 13.5 and usual[3] <= 792 - 13.5  # an ordinary printer leaves the outer 12 pt white
    monkeypatch.setattr(packet_pdf, "_empty", lambda *_: form._replace(fields=([*form.fields[0], usual], form.fields[1])))
    monkeypatch.setattr(packet_pdf, "_empty_stamped", packet_pdf._empty_stamped.__wrapped__)  # nothing from before
    first, second = (page["box"] for page in stamp_check(bind(given, stamp=DRAFT_STAMP), DRAFT_STAMP)["pages"])
    assert second == usual and (first[0] > usual[2] or first[3] < usual[1])


def test_a_page_without_its_stamp_is_refused(printed, monkeypatch):
    given = printed(packet_of(computed("rw01_single_68000"), Statement(code="note", title="Note", text=["Text."])))
    real = packet_pdf._drawn
    monkeypatch.setattr(packet_pdf, "_drawn", lambda papers, stamp, **kw: real(papers, None, **kw))
    assert refused(bind, given, stamp=DRAFT_STAMP) == ("stamp_failed", {"form": "note", "page": 1})
    monkeypatch.setattr(packet_pdf, "draw_stamp", lambda *a, **k: [])
    assert refused(bind, given, stamp=DRAFT_STAMP) == ("stamp_failed", {"form": "f1040", "page": 1})

    def no_room(*args, **kwargs):
        raise packet_pdf.StampRefused("page 2 of f1040 has no free place")

    monkeypatch.setattr(packet_pdf, "draw_stamp", no_room)
    assert refused(bind, given, stamp=DRAFT_STAMP) == ("stamp_failed", {"form": "f1040", "page": 2})


@pytest.mark.parametrize("goal, own", [("compare", COMPARISON_STAMP), ("estimate", PLANNING_STAMP)])
def test_a_comparison_and_an_estimate_never_leave_without_their_stamp(goal, own, printed):
    given = printed(packet_of(computed("rw01_single_68000"), goal=goal))
    for stamp in (None, DRAFT_STAMP):
        assert stamp_of(given, stamp) == own and stamp_check(bind(given, stamp=stamp), own)["ok"]


def everything(key, year):
    """A value for every line of a form. A number is that of its line, so that a pair in each other's cells shows."""
    cells, taken = {}, set()
    for number, field in enumerate(federal_pack(key, year).fields, 1):
        if field.field in taken or (field.type == "checkbox" and field.group in taken):
            continue
        taken |= {field.field, field.group} - {None}
        digits = field.comb or (field.format or "").startswith("ssn")
        cells[field.line] = True if field.type == "checkbox" else (
            (-1 if number % 7 == 0 else 1) * (1000 + number) if field.type == "money"
            else ("123456789012345678" if digits else f"A{number}")[:field.maxlen or 9])
    return cells


PAGES_2026 = {
    "f1040": 2, "f1040nr": 2, "sched_1": 2, "sched_1a": 3, "sched_2": 2, "sched_3": 1, "sched_3a": 1, "sched_a": 2,
    "sched_a_nr": 1, "sched_nec": 1, "sched_oi": 1, "sched_b": 1, "sched_d": 2, "f8949": 2, "f2441": 2, "sched_8812": 2,
    "f8863": 2, "f8959": 1, "f8995": 1, "f8960": 1, "f8843": 2}


def test_every_form_of_an_estimate_is_typed_whole():
    assert PAGES_2026.keys() == CELL_RULES[2026].keys()


@pytest.mark.parametrize("key, year, pages", [
    ("f1040", 2025, 2), ("f1040nr", 2025, 2), ("f1040x", 2025, 2), ("f8843", 2025, 2), ("f8863", 2025, 2),
    ("f8949", 2025, 2), ("sched_nec", 2025, 1), ("sched_oi", 2025, 1), ("f1040x", 2026, 2),
    *((key, 2026, pages) for key, pages in PAGES_2026.items())])
def test_every_line_of_a_form_at_once(key, year, pages, printed):
    """The narrowest neighbours of each form. Pages without a field stay out: the instructions of Form 8843, the cover of a
    draft. A form of a year that is planning-only has the engine's stamp, whatever is asked for."""
    given = printed(Packet(goal="file", year=year, sheets=[sheet(key, everything(key, year), year=year)]), None)
    data = bind(given, stamp=DRAFT_STAMP)
    own = DRAFT_STAMP if year == 2025 else REHEARSAL_STAMP if federal_pack(key, year).source_status == "draft" else PLANNING_STAMP
    assert given.sheets[key].pages == len(PdfReader(io.BytesIO(data)).pages) == pages
    assert stamp_check(data, own)["ok"]
    assert {box.page for box in given.sheets[key].boxes.values()} == set(range(1, pages + 1))
    if year == 2026:
        assert stamp_check(bind(given, stamp=None), own)["ok"]


def test_a_draft_form_is_called_one_beside_final_forms(printed, monkeypatch):
    """A packet of a planning-only year: each sheet has the filler's words, and what TaxFill adds has the packet's."""
    status = {"f1040": "final", "sched_a": "draft"}
    real = packet_pdf.federal_pack
    monkeypatch.setattr(packet_pdf, "federal_pack",
                        lambda key, year: real(key, year).model_copy(update={"source_status": status[key]}))
    packet = Packet(goal="estimate", year=2026, sheets=[sheet(key, everything(key, 2026), year=2026) for key in status],
                    statements=[Statement(code="note", title="Note", text=["Text."])])
    given = printed(packet, None)
    data = bind(given, stamp=None)
    assert [sheet.stamped for sheet in given.sheets.values()] == [True, True]
    found = {stamp: [page["ok"] for page in stamp_check(data, stamp)["pages"]] for stamp in (PLANNING_STAMP, REHEARSAL_STAMP)}
    assert found == {PLANNING_STAMP: [True, True, False, False, True], REHEARSAL_STAMP: [False, False, True, True, False]}


# ── an amended return ────────────────────────────────────────────────────────
def test_an_amended_return(printed):
    """Form 1040-X as the op works it out, then the corrected return. Column C is checked against that return."""
    facts = test_checkup.facts()
    wrong = test_checkup.filed(**test_checkup.as_computed(facts, **test_checkup.WRONG_WITHHOLDING))
    paid = TaxPayment(kind="with_return", amount=215, paid_on=date(2026, 4, 10))
    history = FilingHistory(**test_checkup.PLAIN, payments=[paid])
    draft = amendment_draft(test_checkup.run(wrong, facts, history), wrong, history)
    why = "Line 12: box 2 of my employer\u2019s Form W-2 shows $6,800 withheld. My return had $6,200."
    packet = build_packet("amend", facts, compute_return(facts), paper=PaperAnswers(), amendment=draft, filed=wrong,
                          explanation=why)
    packet.statements.append(CHOICE)
    given = printed(packet)
    assert list(given.sheets) == ["f1040x", "f1040"]
    assert results(given, "FAIL", "SKIPPED") == []
    assert ("cross_form", "f1040x", ["12"], None) in results(given, "PASS")
    data, boxes = bind(given, stamp=None), given.sheets["f1040x"].boxes
    printed_ = {line: words(data, 0, boxes[line]) for line in ("12.original", "12.net_change", "12", "22")}
    assert printed_ == {"12.original": "6200", "12.net_change": "600", "12": "6800", "22": "600"}
    assert words(data, 1, boxes["explanation"]) == why.replace("\u2019", "'")
    assert "Statement attached to Form 1040-X, tax year 2025" in PdfReader(io.BytesIO(data)).pages[4].extract_text()
    # The amended form says another figure than the return behind it.
    given = printed(with_cells(packet, "f1040x", l12=6900))
    assert ("cross_form", "f1040x", ["12"], None) in results(given, "FAIL")


# ── the file ─────────────────────────────────────────────────────────────────
def test_the_file_has_pages_and_nothing_else(printed):
    given = printed(packet_of(computed("rc08_stock_gains"), CHOICE))
    assert PdfReader(str(given.sheets["f1040"].blank)).get_fields()  # what must not come along
    data = bind(given, stamp=DRAFT_STAMP)
    reader = PdfReader(io.BytesIO(data))
    root = reader.trailer["/Root"]
    assert data.startswith(b"%PDF-1.7") and set(root) == {"/Type", "/Pages", "/ViewerPreferences"}
    assert root["/ViewerPreferences"] == {"/Duplex": "/Simplex", "/PrintScaling": "/None"}  # for the print dialog, no more
    assert reader.metadata is None and "/ID" not in reader.trailer
    assert reader.attachments == {} and not reader.outline and reader.get_fields() is None
    allowed = {"/Type", "/Parent", "/MediaBox", "/CropBox", "/Rotate", "/Resources", "/Contents", "/Group"}
    assert all(set(page) <= allowed for page in reader.pages)
    never = {"/Annots", "/AcroForm", "/JavaScript", "/JS", "/AA", "/OpenAction", "/EmbeddedFiles", "/Metadata", "/URI", "/A",
             "/StructTreeRoot", "/PieceInfo"}
    for number in range(1, reader.trailer["/Size"]):
        found = reader.get_object(number)
        if isinstance(found, (DictionaryObject, StreamObject)):
            assert not never & set(found) and found.get(NameObject("/Type")) != "/Annot"


# ── pictures ─────────────────────────────────────────────────────────────────
def test_a_picture_of_a_page():
    given = on_paper("rw01_single_68000")
    for asked, width in ((1000, 1000), (1, 600), (10**6, 2400), (813, 813)):
        picture = Image.open(io.BytesIO(page_png(given, "f1040", 1, width=asked)))
        assert picture.size[0] == width and abs(picture.size[1] - width * 792 / 612) <= 1
        assert (picture.format, picture.mode) == ("PNG", "P") and len(picture.getcolors()) <= 256
    # Against the page in full colour: no shade is far from its own, and the amount stands in its cell.
    document = pdfium.PdfDocument(given.sheets["f1040"].pdf)
    full = document[0].render(scale=999.5 / 612, prefer_bgrx=True).to_pil().convert("RGB")
    picture = Image.open(io.BytesIO(page_png(given, "f1040", 1, width=1000))).convert("RGB")
    assert max(high for _, high in ImageChops.difference(full, picture).getextrema()) <= 32
    place, (width, height) = given.sheets["f1040"].boxes["1a"].rects[0], picture.size
    amount = picture.crop([round(v) for v in (place.left * width, place.top * height, (place.left + place.width) * width,
                                              (place.top + place.height) * height)])
    assert amount.convert("L").getextrema()[0] < 100
    assert page_png(given, "f1040", 1, width=1000) != page_png(given, "f1040", 2, width=1000)


def test_a_picture_that_does_not_exist():
    given = on_paper("rw01_single_68000")
    for page in (0, 3, -1):
        with pytest.raises(IndexError):
            page_png(given, "f1040", page, width=800)
    with pytest.raises(KeyError):
        page_png(given, "sched_d", 1, width=800)


# ── two at a time ────────────────────────────────────────────────────────────
def test_pdfium_opens_nothing_without_the_lock(printed, monkeypatch):
    """The functions of other modules that are called here included. A crash of two threads would only come now and then."""
    held = []

    class Watched(pdfium.PdfDocument):
        def __init__(self, *args, **kwargs):
            held.append(packet_pdf.LOCK._is_owned())
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(pdfium, "PdfDocument", Watched)
    packet_pdf._empty.cache_clear()
    given = printed(packet_of(computed("rw01_single_68000"), CHOICE))
    after = len(held)
    bind(given, stamp=DRAFT_STAMP)
    bound = len(held)
    page_png(given, "f1040", 1, width=600)
    assert 0 < after < bound < len(held) and all(held)


def test_several_threads_at_once(tmp_path):
    packets = [packet_of(computed(id_)) for id_ in ("rw01_single_68000", "rc08_stock_gains")]

    def work(n):
        given = typeset(packets[n % 2], PERSONAL, folder=tmp_path / str(n))
        return bind(given, stamp=DRAFT_STAMP), page_png(given, "f1040", 2, width=700)

    alone = [work(0), work(1)]
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(work, range(6))) == [alone[n % 2] for n in range(6)]
