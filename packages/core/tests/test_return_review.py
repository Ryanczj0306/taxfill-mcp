"""What the person has checked on the forms, and what has to be looked at again. Invented data; the whole returns are the
hand-worked ones."""
from __future__ import annotations

import json
import os
import random
import re
import stat
from datetime import date, timedelta
from decimal import Decimal

import pytest

import hand_cases
import test_checkup as filing
from taxfill_core import calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d
from taxfill_core.compute import engine, sheet
from taxfill_core.compute.models import Dependent, OutOfScope, Ref
from taxfill_core.compute_return import compute_return
from taxfill_core.entered_documents import create_document, delete_document, update_document
from taxfill_core.filed_return import delete_filed_return, save_history
from taxfill_core.filler import PLANNING_STAMP
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet_models import (
    STAMP_REASONS,
    ByHand,
    Cell,
    CellAt,
    CellSource,
    Packet,
    PaperCheck,
    PaperQuestion,
    Sheet,
    Statement,
    source_of,
)
from taxfill_core.packet_pdf import COMPARISON_STAMP, DRAFT_STAMP
from taxfill_core.read_return import FiledBox
from taxfill_core.return_review import (
    ARITHMETIC,
    REVIEW_CODES,
    CellState,
    CheckedCell,
    Review,
    ReviewError,
    ReviewRef,
    acknowledge,
    delete_review,
    export_grounds,
    forget_deleted,
    forms_revision,
    load_review,
    mark,
    note_export,
    review,
    save_explanation,
)
from taxfill_core.verify import expected_rendering, qualified_field_name, relations, verify_filing
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError

TODAY = date(2026, 12, 22)
NOW = "2026-12-22T20:00:00+00:00"
SETTLED = ("checked", "follows")
CASES = [i for i in hand_cases.ids() if "calculator" not in hand_cases.load(i)]


@pytest.fixture(scope="module", autouse=True)
def _read_the_law_once():
    with pytest.MonkeyPatch.context() as patch:
        for module in (calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d):
            for name in ("load_knowledge", "_load_federal"):
                if hasattr(module, name):
                    patch.setattr(module, name, lambda *a, **k: engine.law(2025))
        patch.setattr(sheet, "load_form_pack", lambda form, year, _: federal_pack(form, year))
        yield


@pytest.fixture
def ws(tmp_path):
    return Workspace.open(tmp_path, 2025)


@pytest.fixture
def look(tmp_path):
    """Confirm every item, or those in ``only``, on top of ``stored``: with ``mark``, as the page does it."""
    ws = Workspace.open(tmp_path / "looked", 2025)

    def confirm(packet, checks, stored=None, only=None):
        ws.delete_review()
        if stored is not None:
            ws.save_review(stored.model_dump(mode="json", exclude={"revision"}), expected_revision="")
        if only is None:
            only = named(review(packet, checks, stored or Review()), "open", "changed")
        return mark(ws, packet, checks, at(*only), checked=True, revision=ws.review_revision())

    return confirm


@pytest.fixture(scope="module")
def returns(_read_the_law_once, tmp_path_factory):
    """Every hand-worked return that computes: its facts and its figures."""
    out = {}
    for name in CASES:
        settled = hand_cases.settle(hand_cases.load(name), tmp_path_factory.mktemp(name))[0]
        out[name] = (settled.facts, compute_return(settled.facts))
    return out


# ── packets and checks, made here because packet.py and packet_pdf.py are not what is tested ─────
def packet_of(facts, computed=None, goal="file") -> Packet:
    computed = computed or compute_return(facts)
    sheets = []
    for key in dict.fromkeys([*computed.forms, *computed.boxes, *computed.entries]):
        copy = re.fullmatch(r"(f[0-9]+)_([0-9]{1,2})", key)
        cells = {n: Cell(kind="count" if x.source.op == "count" else "amount", value=x.amount, source=source_of(x.source))
                 for n, x in computed.forms.get(key, {}).items()}
        for name in computed.boxes.get(key, []):
            asked = name.startswith("filing_status.")
            cells[name] = Cell(kind="box", value=True, source=CellSource(
                kind="answer" if asked else "scope", inputs=[ref("?taxpayer.filing_status")] if asked else []))
        for name, text in computed.entries.get(key, {}).items():
            cells[name] = Cell(kind="text", value=text, source=CellSource(kind="scope"))
        sheets.append(Sheet(key=key, pack=copy[1] if copy else key, copy_no=int(copy[2]) if copy else 1, role="schedule",
                            cells=cells))
    return Packet(goal=goal, year=computed.year, sheets=sheets, facts=facts)


def amounts(part):
    return {n: c.value for n, c in part.cells.items() if c.kind in ("amount", "count")}


def checks_of(packet) -> list[PaperCheck]:
    """What ``verify_filing`` finds about the figures, without its slow parts. The engine's rule for Schedule D from Form
    8949 is no relation of a pack, so packet_pdf gives only the line of it. The statement of a dual-status year does not
    total the payments, and what fails there is skipped."""
    by_key = {s.key: amounts(s) for s in packet.sheets}
    out = []
    for part in packet.sheets:
        pack, statement = federal_pack(part.pack, packet.year), part.key == "f1040nr" and "f1040" in by_key
        out += [PaperCheck(part="relations", form=part.key, relation=r.relation,
                           status="SKIPPED" if statement and r.status == "FAIL" else r.status)
                for r in relations(pack, by_key[part.key])]
        for rule in pack.cross_form:
            sides = [side.partition(".") for side in rule.split(" == ")]
            (one, name), (other, line) = ((form, line) if line else (part.key, form) for form, _, line in sides)
            if {one, other} <= set(by_key):
                same = by_key[one].get(name, 0) == by_key[other].get(line, 0)
                out.append(PaperCheck(part="cross_form", form=part.key, relation=rule, status="PASS" if same else "FAIL"))
        for name, cell in part.cells.items():
            if part.key == "sched_d" and any((i.form or "").startswith("f8949") for i in cell.source.inputs):
                same = cell.value == sum(by_key[i.form][i.line] for i in cell.source.inputs)
                out.append(PaperCheck(part="cross_form", form=part.key, lines=[name], status="PASS" if same else "FAIL"))
            if (part.key, name) == ("sched_a_nr", "1b"):  # the limit of the year, a rule of the engine as well
                same = cell.value <= by_key[part.key]["1a"]
                out.append(PaperCheck(part="cross_form", form=part.key, lines=["1a", "1b"], status="PASS" if same else "FAIL"))
    return out


def ref(text) -> Ref:
    """'f1040.1a', 'w0:1' for a box, '?taxpayer.blind'."""
    if text.startswith("?"):
        return Ref(question=text[1:])
    if ":" in text:
        return Ref(document_id=text.partition(":")[0], box=text.partition(":")[2])
    return Ref(form=text.partition(".")[0], line=text.partition(".")[2])


def cell(value, source, *inputs) -> Cell:
    """``source``: 'calculation copy', 'document sum_boxes', 'scope'."""
    kind, _, op = source.partition(" ")
    shape = "box" if value is True else "text" if isinstance(value, str) else "amount"
    return Cell(kind=shape, value=value, source=CellSource(kind=kind, op=op, inputs=[ref(i) for i in inputs]))


def made(facts=None, **sheets) -> Packet:
    parts = [Sheet(key=key, pack=re.sub(r"^(f[0-9]+)_[0-9]+$", r"\1", key), role="schedule", cells=cells)
             for key, cells in sheets.items()]
    return Packet(goal="file", year=2025, sheets=parts, facts=facts)


def passed(form, *texts, part="relations", status="PASS") -> list[PaperCheck]:
    return [PaperCheck(part=part, form=form, relation=text, status=status) for text in texts]


def entries(packet, *codes) -> list[ByHand]:
    return [entry for entry in packet.by_hand if entry.code in codes]


def at(*names):
    return [{"sheet": name.partition(".")[0], "line": name.partition(".")[2]} for name in names]


def states(done) -> dict[str, str]:
    return {f"{key}.{name}": state.state for key, lines in done.states.items() for name, state in lines.items()}


def named(done, *wanted) -> set[str]:
    return {name for name, state in states(done).items() if state in wanted}


def why(done, name):
    """The changes of a cell as (what, how, before, now)."""
    form, _, line = name.partition(".")
    return [(c.ref.line or c.ref.question or f"{c.ref.document_id}:{c.ref.box}", c.how, c.before, c.now)
            for c in done.states[form][line].changes]


def edited(facts, *boxes, **update):
    """Other facts: ``boxes`` as (document, box, value), None to clear it."""
    new = facts.model_copy(deep=True)
    for number, name, value in boxes:
        new.documents[number].boxes.pop(name, None)
        if value is not None:
            new.documents[number].boxes[name] = value
    return new.model_copy(update=update)


def with_interest(amount="1600.00", wages="w0", bank="i0"):
    """A Form W-2 and a bank's Form 1099-INT; without ``amount`` the second is not there."""
    papers = [filing.w2(id_=wages, b1="68000.00", b2="6800.00")]
    papers += [filing.w2(id_=bank, kind="1099-INT", payer="Bank", b1=amount)] if amount else []
    return filing.facts(*papers, interest_adjustments=False, foreign_accounts=False, foreign_trust=False)


SIMPLE = {"f1040.1a", "f1040.12e", "f1040.16", "f1040.25a", "f1040.filing_status.single", "f1040.digital_assets.no"}


# ── the states ───────────────────────────────────────────────────────────────
def test_what_a_person_looks_at_and_what_follows(look):
    # One Form W-2: wages, the standard deduction, the tax from the table, the withholding and two checkboxes are looked at.
    # The other 13 amounts are printed sums, differences and copies.
    packet = packet_of(filing.facts())
    checks = checks_of(packet)
    first = review(packet, checks, Review())
    assert named(first, "open") == SIMPLE and len(named(first, "waits")) == 13 and set(first.states) == {"f1040"}
    assert first.progress.model_dump() == {"items": 6, "checked": 0, "changed": 0, "failed": 0}
    assert first.stamp == ["not_checked"]

    some = review(packet, checks, look(packet, checks, only={"f1040.1a"}))
    assert named(some, "checked") == {"f1040.1a"}
    assert named(some, "follows") == {f"f1040.{n}" for n in ("1z", "9", "11a", "11b")}
    assert "f1040.15" in named(some, "waits") and some.progress.checked == 1  # line 14 is not settled yet

    done = review(packet, checks, look(packet, checks))
    assert named(done, "checked") == SIMPLE and len(named(done, "follows")) == 13
    assert done.stamp == [] and done.progress.model_dump() == {"items": 6, "checked": 6, "changed": 0, "failed": 0}


def test_a_changed_box_comes_back_with_the_earlier_value_and_the_reason(look):
    facts = filing.facts()
    packet = packet_of(facts)
    stored = look(packet, checks_of(packet))
    new = packet_of(edited(facts, (0, "1", "69000.00")))
    done = review(new, checks_of(new), stored)
    assert named(done, "changed") == {"f1040.1a", "f1040.16"} and named(done, "open") == set()
    assert {"f1040.25a", "f1040.12e", "f1040.filing_status.single"} <= named(done, "checked")
    assert {"f1040.1z", "f1040.15", "f1040.34", "f1040.35a"} <= named(done, "waits")
    assert "f1040.33" in named(done, "follows")  # the withholding is what it was
    assert done.states["f1040"]["1a"].before == 68000
    assert why(done, "f1040.1a") == [("w0:1", "value", "68000.00", "69000.00")]
    # Tax on 52,250 is 6,415. The reasons come nearest first: line 15, and in the end the box on the form.
    reasons = why(done, "f1040.16")
    assert done.states["f1040"]["16"].before == 6415 and reasons[0] == ("15", "value", 52250, 53250)
    assert reasons[-1] == ("w0:1", "value", "68000.00", "69000.00")
    assert done.stamp == ["not_checked"] and done.progress.changed == 2 and done.progress.checked == 4


def test_a_change_that_leaves_every_amount_alone_is_seen(look):
    # 40 cents more in box 1 change no line. The person looked at another box, and at a tax that rests on it.
    facts = filing.facts()
    packet = packet_of(facts)
    new = packet_of(edited(facts, (0, "1", "68000.40")))
    assert amounts(new.sheets[0]) == amounts(packet.sheets[0])
    done = review(new, checks_of(new), look(packet, checks_of(packet)))
    assert named(done, "changed") == {"f1040.1a", "f1040.16"} and "f1040.1z" in named(done, "waits")
    assert why(done, "f1040.16") == [("w0:1", "value", "68000.00", "68000.40")]


def test_a_limit_does_not_hide_a_line_three_steps_before(look):
    # Schedule A line 5e stops at $40,000: it and all after it stay when the state tax goes from 45,000 to 46,000.
    def itemized(tax):
        return made(filing.facts(filing.w2(b17=f"{tax}.00")), sched_a={
            "5a": cell(tax, "document sum_boxes", "w0:17"), "5d": cell(tax, "calculation copy", "sched_a.5a"),
            "5e": cell(40000, "law smaller_of", "sched_a.5d"), "7": cell(40000, "calculation copy", "sched_a.5e"),
            "17": cell(40000, "calculation copy", "sched_a.7")},
            f1040={"12e": cell(40000, "calculation itemized_deductions", "sched_a.17")})

    rules = passed("sched_a", "5d == 5a + 5b + 5c", "5e == min(5e, 5d, 40000)", "7 == 5e + 6",
                   "17 == 4 + 7 + 10 + 14 + 15 + 16")
    stored = look(itemized(45000), rules)
    assert set(states(review(itemized(45000), rules, stored)).values()) == set(SETTLED)
    done = review(itemized(46000), rules, stored)
    assert states(done) == {"sched_a.5a": "changed", "sched_a.5d": "waits", "sched_a.5e": "changed",
                            "sched_a.7": "waits", "sched_a.17": "waits", "f1040.12e": "changed"}
    assert done.states["f1040"]["12e"].before == 40000
    assert why(done, "f1040.12e") == [("5d", "value", 45000, 46000), ("5a", "value", 45000, 46000),
                                      ("w0:17", "value", "45000.00", "46000.00")]


def test_a_filing_status_with_the_same_amounts_is_another_ground(look):
    # 2025: the standard deduction of single and married filing separately is the same, 15,750. The person read "single".
    packet = packet_of(filing.facts())
    stored = look(packet, checks_of(packet))
    other = packet.model_copy(update={"facts": edited(packet.facts, filing_status="married_filing_separately")})
    done = review(other, checks_of(other), stored)
    assert named(done, "changed") == {"f1040.12e", "f1040.16", "f1040.filing_status.single"}
    assert why(done, "f1040.12e") == [("taxpayer.filing_status", "value", "single", "married_filing_separately")]


def test_the_country_of_a_treaty_is_a_ground(look):
    def packet(country):
        facts = filing.facts()
        facts.residency.country = country
        return made(facts, f1040nr={
            "1k": cell(5000, "law treaty_exemption", "w0:1"), "15": cell(500, "calculation times_rate", "w0:2"),
            "1a": cell(68000, "document sum_boxes", "w0:1")})

    done = review(packet("India"), [], look(packet("China"), []))
    assert states(done) == {"f1040nr.1k": "changed", "f1040nr.15": "changed", "f1040nr.1a": "checked"}


def test_dependent_1_is_a_place_in_the_list_and_not_a_person(look):
    # Two children of one age: their lines read the same, and are about somebody else once the list is in another order.
    ann, ben = (Dependent(name=n, relationship="child", born=date(2015, 5, 1), has_ssn=True) for n in ("Ann", "Ben"))

    def packet(*people):
        return made(edited(filing.facts(), dependents=list(people)), f1040={
            "dependent_1.relation": cell("Child", "answer", "?dependent_1.relation"),
            "13": cell(1, "calculation count", "?dependent_2.birth_date")})

    stored = look(packet(ann, ben), [])
    assert states(review(packet(ann, ben), [], stored)) == {"f1040.dependent_1.relation": "checked", "f1040.13": "checked"}
    for people in ((ben, ann), (ann,), (ann, ben.model_copy(update={"us_status": False}))):
        assert states(review(packet(*people), [], stored))["f1040.13"] == "changed", people
    # Nothing else says which of them the lines were about: with one left it can be the other one.
    assert states(review(packet(ann), [], stored))["f1040.dependent_1.relation"] == "changed"


def test_the_file_knows_a_dependent_only_by_a_digest(ws):
    """A name and a birth date would stay in it after the person took a child off the list."""
    def packet(*people):
        return made(edited(filing.facts(), dependents=[Dependent(name=n, relationship=r, born=b, has_ssn=True)
                                                       for n, r, b in people]), f1040={
            "27a": cell(True, "answer", "?taxpayer.dependents"), "1a": cell(68000, "document sum_boxes", "w0:1"),
            **{f"dependent_{n}.child_tax_credit": cell(True, "law", f"?dependent_{n}.birth_date", f"?dependent_{n}.relation")
               for n in range(1, 1 + len(people))}})

    ann, ben = ("Ann Example", "child", date(2015, 5, 1)), ("Ben Example", "child", date(2018, 2, 3))
    both = packet(ann, ben)
    stored = mark(ws, both, [], at(*named(review(both, [], Review()), "open")), checked=True, revision="")
    file = ws.review_path.read_text(encoding="utf-8")
    assert not re.search("Example|Ann|Ben|2015-05-01|2018-02-03", file)
    assert set(states(review(both, [], stored)).values()) == {"checked"}
    # The same child with a corrected name.
    assert named(review(packet(("Anne Example", *ann[1:]), ben), [], stored), "checked") == {
        "f1040.27a", "f1040.1a", "f1040.dependent_1.child_tax_credit", "f1040.dependent_2.child_tax_credit"}
    # Another child: the page learns that it is another one, and has no digest to show.
    done = review(packet(ann, ("Ben Example", "child", date(2019, 2, 3))), [], stored)
    assert named(done, "checked") == {"f1040.1a", "f1040.dependent_1.child_tax_credit"}
    assert why(done, "f1040.dependent_2.child_tax_credit") == [
        ("dependent_2.birth_date", "value", None, None), ("dependent_2", "value", None, None)]
    assert why(done, "f1040.27a") == [("taxpayer.dependents", "value", None, None)]
    # What says nothing about who it is, the page may show. And it is about nobody else.
    for n, people in ((1, [("Ann Example", "foster child", ann[2]), ben]),
                      (2, [ann, ("Ben Example", "foster child", ben[2])])):
        done = review(packet(*people), [], stored)
        assert why(done, f"f1040.dependent_{n}.child_tax_credit") == [
            (f"dependent_{n}.birth_date", "value", None, None),
            (f"dependent_{n}.relation", "value", "child", "foster child"), (f"dependent_{n}", "value", None, None)]
        assert named(done, "changed") == {"f1040.27a", f"f1040.dependent_{n}.child_tax_credit"}
    # One is taken off the list: with the next click nothing of what was confirmed about them is left, for any form.
    alone = packet(ann)
    left = mark(ws, alone, [], at("f1040.1a"), checked=True, revision=stored.revision)
    assert left.checked["f1040"].keys() == {"27a", "1a", "dependent_1.child_tax_credit"}
    assert named(review(alone, [], left), "checked") == {"f1040.1a", "f1040.dependent_1.child_tax_credit"}


def test_an_input_more_or_less_is_a_change(look):
    one = filing.facts(filing.w2(b1="68000.00", b2="6800.00"))
    shop = filing.w2(id_="w1", payer="Shop", b1="0.00", b2="6800.00")
    few, many = packet_of(one), packet_of(edited(one, documents=[*one.documents, shop]))
    done = review(many, checks_of(many), look(few, checks_of(few)))
    wages = done.states["f1040"]["1a"]
    assert (wages.state, wages.before, many.sheets[0].cells["1a"].value) == ("changed", 68000, 68000)
    assert why(done, "f1040.1a") == [("w1:1", "added", None, "0.00")]
    back = review(few, checks_of(few), look(many, checks_of(many)))
    assert why(back, "f1040.1a") == [("w1:1", "removed", "0.00", None)]


def test_a_blank_line_that_is_filled_later_is_a_change(look):
    def packet(**more):
        return made(filing.facts(), f1040={"16": cell(100, "law tax_table", "f1040.15"), **more})

    stored = look(packet(), [])
    assert states(review(packet(), [], stored)) == {"f1040.16": "checked"}
    done = review(packet(**{"15": cell(0, "document sum_boxes", "w0:1")}), [], stored)
    assert why(done, "f1040.16") == [("15", "value", None, 0), ("w0:1", "added", None, "68000.00")]


def test_words_and_boxes_are_looked_at_and_true_is_not_one(look):
    def packet(payer, abroad):
        return made(filing.facts(filing.w2(payer=payer), foreign_accounts=abroad), sched_b={
            "interest_1.payer": cell("Acme Bank", "document", "w0:payer_name"), "8.no": cell(True, "scope"),
            "7a.no": cell(True, "answer", "?taxpayer.foreign_accounts")})

    stored = look(packet("Acme Bank", False), [])
    assert set(states(review(packet("Acme Bank", False), [], stored)).values()) == {"checked"}
    assert states(review(packet("Acme Bank Inc", True), [], stored)) == {
        "sched_b.interest_1.payer": "changed", "sched_b.7a.no": "changed", "sched_b.8.no": "checked"}
    stored.checked["sched_b"]["8.no"].value = 1
    assert review(packet("Acme Bank", False), [], stored).states["sched_b"]["8.no"].state == "changed"


def test_an_answer_of_the_paper_counts_and_so_does_a_fact_that_is_no_answer(look):
    def packet(visa, *held):
        facts = filing.facts()
        facts.residency.statuses_in_year = list(held)
        packet = made(facts, sched_oi={"E.visa": cell("H-1B", "answer", "?taxpayer.oi_visa"),
                                       "F": cell("No", "answer", "?taxpayer.visa_history")})
        packet.questions = [PaperQuestion(id="oi_visa", control="text", state="answered", value=visa)]
        return packet

    stored = look(packet("H-1B", "F-1"), [])
    for given, visa, history in ((("H-1B", "F-1"), "checked", "checked"), (("H1B", "F-1"), "changed", "checked"),
                                 (("H-1B", "F-1", "H-1B"), "checked", "changed")):
        assert states(review(packet(*given), [], stored)) == {"sched_oi.E.visa": visa, "sched_oi.F": history}


def test_another_day_is_no_change_and_another_trip_is(look):
    # classify ends a stay that goes on today, and counts the days of the year after. The forms of 2025 show neither.
    def packet(today="2026-12-22", left="2026-12-22", visa="F-1", counted=365, later=(), card=None, **after):
        facts = filing.facts()
        facts.residency.result = {"inputs": {
            "visa_periods": [{"status": visa, "start": "2023-08-20", "end": None}], "following_year_days": 356,
            "stays": [["2023-08-20", min(left, today)], *later], "days_by_year": {"2024": 366, "2025": counted, **after},
            "is_lawful_permanent_resident": bool(card), "lpr_start": card}}
        return made(facts, sched_oi={"e": cell("F-1", "answer", "?taxpayer.visa_periods"),
                                     "h.2025": cell(365, "answer", "?taxpayer.presence"),
                                     "c.no": cell(True, "answer", "?taxpayer.green_card_since")},
                    f8843={"2": cell("China", "answer", "?taxpayer.a_name_nobody_told_us")})

    stored = look(packet(), [])
    for other in (packet("2026-12-23", "2026-12-23"), packet("2027-02-03", "2027-02-03", **{"2026": 365}),
                  packet(left="2026-06-01", later=[["2026-07-01", "2026-12-22"]])):
        assert named(review(other, [], stored), "checked") >= {"sched_oi.e", "sched_oi.h.2025"}
    assert set(states(review(packet("2026-12-23", "2026-12-23"), [], stored)).values()) == {"checked"}
    for other, line in ((packet(left="2025-12-31"), "sched_oi.h.2025"), (packet(counted=364), "sched_oi.h.2025"),
                        (packet(visa="J-1"), "sched_oi.e"), (packet(card="2025-07-01"), "sched_oi.c.no")):
        # A name that is not known here counts any change to the person's history as its own.
        assert named(review(other, [], stored), "changed") == {line, "f8843.2"}
    # The day itself counts, and so does a trip that ended on the last day of the year.
    for one, other, line in ((packet(card="2025-07-01"), packet(card="2025-08-01"), "sched_oi.c.no"),
                             (packet(left="2025-12-01"), packet(left="2025-12-01", later=[["2025-12-31", "2026-12-22"]]),
                              "sched_oi.h.2025")):
        assert named(review(other, [], look(one, [])), "changed") == {line, "f8843.2"}


def test_part_ii_rests_on_its_text_also_when_that_is_on_a_page_of_its_own(look):
    def packet(text):
        packet = made(f1040x={"explanation": cell("See attached statement", "answer")})
        return packet.model_copy(update={"explanation": text})

    stored = look(packet("I left out a Form W-2."), [])
    assert states(review(packet("I left out a Form W-2."), [], stored)) == {"f1040x.explanation": "checked"}
    assert why(review(packet("I left out two."), [], stored), "f1040x.explanation") == [
        ("explanation", "value", "I left out a Form W-2.", "I left out two.")]


def test_without_the_facts_nothing_is_guessed(ws, look):
    packet = packet_of(filing.facts())
    stored = look(packet, checks_of(packet))
    bare = packet.model_copy(update={"facts": None})
    assert named(review(bare, checks_of(bare), Review()), "open") == SIMPLE  # nothing to compare yet
    with pytest.raises(ValueError, match="build it with its facts"):
        review(bare, checks_of(bare), stored)
    with pytest.raises(ValueError, match="build it with its facts"):
        mark(ws, bare, checks_of(bare), at("f1040.1a"), checked=True, revision="")
    assert load_review(ws) == Review()
    assert "facts" not in packet.model_dump() and "Example Systems" not in repr(packet)


def test_a_question_nobody_asked_is_a_blank_and_a_name_nobody_knows_is_everything(look):
    def packet(withheld="6800.00", **said):
        return made(filing.facts(filing.w2(b2=withheld), **said), f1040={
            "27c": cell(True, "answer", "?taxpayer.eic_disallowed_before"),
            "28": cell(1, "answer", "?taxpayer.no_such_name"), "19": cell(1, "answer", "?dependent_1.no_such_name")})

    stored = look(packet(), [])
    assert named(review(packet("6900.00"), [], stored), "changed") == {"f1040.28", "f1040.19"}
    done = review(packet(eic_disallowed_before=False), [], stored)
    assert named(done, "changed") == {"f1040.27c", "f1040.28", "f1040.19"}
    assert why(done, "f1040.27c") == [("taxpayer.eic_disallowed_before", "value", None, False)]


# ── what the paper proves ────────────────────────────────────────────────────
def test_arithmetic_is_the_forms_own():
    assert ARITHMETIC == set(sheet.OPS[:6])
    assert ARITHMETIC == {"copy", "add", "subtract", "subtract_not_below_zero", "multiply", "calculate"}


SUM = "1z == sum(1a..1h)"
WAGES = {"1a": cell(60, "document sum_boxes", "w0:1"), "1b": cell(40, "document sum_boxes", "w0:2")}
ADDED = cell(100, "calculation add", "f1040.1a", "f1040.1b")
COPIED = cell(60, "calculation copy", "f1040.1a")


@pytest.mark.parametrize("line, checks", [
    (ADDED, []),
    (ADDED, passed("f1040", SUM, status="SKIPPED")),
    (ADDED, passed("f1040", SUM, part="clipping")),
    # Of another packet: it does not fit these amounts.
    (ADDED.model_copy(update={"value": 101}), passed("f1040", SUM)),
    (ADDED.model_copy(update={"value": 105}), passed("f1040", SUM)),
    # Without line 1b, one of its inputs.
    (ADDED, passed("f1040", "1z == 1a + 40")),
    # True of other amounts as well: of a line 1z that is too low, or too high, and of any while line 9 is blank.
    (COPIED, passed("f1040", "1z == min(1z, 1a, 40000)")),
    (COPIED, passed("f1040", "1a == min(1z, 60)")),
    (COPIED, passed("f1040", "1z * 9 == 1a * 9")),
    # Nothing that can be worked.
    (COPIED, passed("f1040", "1z over 1a", "1z == 1a / 9", "1z == == 1a", "1z")),
    # Not arithmetic, whatever is printed beside it.
    (cell(100, "law smaller_of", "f1040.1a", "f1040.1b"), passed("f1040", SUM)),
    (cell(60, "calculation smaller_of", "f1040.1a"), passed("f1040", "1z == 1a")),
    (cell(100, "document sum_boxes", "f1040.1a", "f1040.1b"), passed("f1040", SUM)),
    (cell(60, "calculation copy", "w0:1"), passed("f1040", "1z == 1a")),
])
def test_a_line_without_a_proof_is_an_item(line, checks):
    found = review(made(filing.facts(), f1040={**WAGES, "1z": line}), checks, Review())
    assert states(found) == {"f1040.1a": "open", "f1040.1b": "open", "f1040.1z": "open"} and found.progress.items == 3


@pytest.mark.parametrize("text", [SUM, "1z == 1a + 1b unless 1z.box", "1a + 1b == 1z", "1z + 9 == 1a + 1b"])
def test_a_relation_that_settles_a_line_proves_it(look, text):
    packet, checks = made(filing.facts(), f1040={**WAGES, "1z": ADDED}), passed("f1040", text)
    assert states(review(packet, checks, Review()))["f1040.1z"] == "waits"
    assert states(review(packet, checks, look(packet, checks, only={"f1040.1a"})))["f1040.1z"] == "waits"
    assert states(review(packet, checks, look(packet, checks)))["f1040.1z"] == "follows"


def test_a_line_waits_for_everything_in_its_relation(look):
    # The source names line 34 only. Line 36 is in the relation, and a wrong one would make line 35a wrong too.
    packet = made(filing.facts(), f1040={
        "34": cell(500, "document sum_boxes", "w0:2"), "36": cell(100, "answer entered", "?taxpayer.blind"),
        "35a": cell(400, "calculation subtract", "f1040.34")})
    checks = passed("f1040", "35a + 36 == max(0, 34 - 38)")
    assert states(review(packet, checks, look(packet, checks, only={"f1040.34"})))["f1040.35a"] == "waits"
    stored = look(packet, checks)
    assert states(review(packet, checks, stored))["f1040.35a"] == "follows"
    del packet.sheets[0].cells["36"]
    packet.sheets[0].cells["35a"].value = 500
    assert why(review(packet, checks, stored), "f1040.35a") == [("36", "removed", 100, None)]


def test_a_circle_is_looked_at_and_ends(look):
    # Three lines that each come from the other two, and line 5 from one of them.
    packet = made(f1040x={
        "1": cell(300, "calculation add", "f1040x.3", "f1040x.2"), "5": cell(200, "calculation copy", "f1040x.3"),
        "2": cell(100, "calculation subtract", "f1040x.1", "f1040x.3"),
        "3": cell(200, "calculation subtract", "f1040x.1", "f1040x.2")})
    checks = passed("f1040x", "3 == 1 - 2", "5 == max(0, 3 - 4a - 4b)")
    circle = {"f1040x.1", "f1040x.2", "f1040x.3"}
    first, stored = review(packet, checks, Review()), look(packet, checks)
    assert named(first, "open") == circle and named(first, "waits") == {"f1040x.5"}
    assert named(review(packet, checks, stored), "checked") == circle
    for line, amount in (("2", 50), ("3", 250), ("5", 250)):
        packet.sheets[0].cells[line].value = amount
    done = review(packet, checks, stored)
    assert named(done, "changed") == circle and named(done, "waits") == {"f1040x.5"}


def test_two_lines_that_prove_each_other_are_both_looked_at(look):
    # Neither names the other as its source, and one relation has both.
    packet = made(filing.facts(), f1040={
        "34": cell(500, "document sum_boxes", "w0:2"), "35a": cell(400, "calculation subtract", "f1040.34"),
        "36": cell(100, "calculation subtract", "f1040.34")})
    checks = passed("f1040", "35a + 36 == 34")
    assert set(states(review(packet, checks, Review())).values()) == {"open"}
    assert review(packet, checks, look(packet, checks)).stamp == []


def test_a_line_is_not_worked_from_what_comes_after_it(look):
    # Nothing was withheld: line 33 is a sum of blanks, and "37 == 24 - 33" says as much about line 37 as about line 33.
    def packet(tax, withheld):
        lines = {"24": cell(tax, "document sum_boxes", "w0:1")}
        lines |= {"25d": cell(withheld, "document sum_boxes", "w0:2")} if withheld else {}
        lines["33"] = cell(withheld, "calculation add", *(["f1040.25d"] if withheld else []))
        if tax > withheld:
            lines["37"] = cell(tax - withheld, "calculation subtract", "f1040.24", "f1040.33")
        else:
            lines["34"] = cell(withheld - tax, "calculation subtract", "f1040.33", "f1040.24")
        return made(filing.facts(), f1040=lines)

    checks = passed("f1040", "33 == 25d + 26 + 32", "37 == max(0, 24 - 33)", "34 == max(0, 33 - 24)")
    stored = look(packet(300, 0), checks)
    assert states(review(packet(300, 0), checks, stored)) == {
        "f1040.24": "checked", "f1040.33": "follows", "f1040.37": "follows"}
    done = review(packet(300, 900), checks, stored)
    assert states(done) == {"f1040.24": "checked", "f1040.25d": "open", "f1040.33": "waits", "f1040.34": "waits"}


def test_a_long_chain_is_followed_to_its_end(look):
    # Longer than Python's recursion goes, the checks in the unhelpful order.
    names = [f"a{n}" for n in range(1200)]
    steps = list(zip(names, names[1:]))
    cells = {after: cell(7, "calculation copy", f"f1040.{before}") for before, after in steps}
    cells |= {"a0": cell(7, "document sum_boxes", "w0:1"), "16": cell(1, "law tax_table", "f1040.a1199")}
    packet = made(filing.facts(), f1040=cells)
    checks = passed("f1040", *(f"{after} == {before}" for before, after in reversed(steps[:299])))
    first = review(packet, checks, Review())
    assert first.progress.items == 1201 - 299 and len(named(first, "waits")) == 299
    stored = look(packet, checks, only={"f1040.a0", "f1040.16"})
    assert named(review(packet, checks, stored), "follows") == {f"f1040.{n}" for n in names[1:300]}
    packet.facts = filing.facts(filing.w2(b1="7.10"))
    assert named(review(packet, checks, stored), "changed") == {"f1040.a0", "f1040.16"}


def sold(first, second=None):
    """One Form 8949 or two, and Schedule D line 1b from both. The engine's check names only that line."""
    rows = {"f8949": first} | ({"f8949_2": second} if second else {})
    parts = {key: {"short_term.1.row01.d": cell(amount, "document sum_boxes", f"b_{key}:1d"),
                   "short_term.2.d": cell(amount, "calculation copy", f"{key}.short_term.1.row01.d")}
             for key, amount in rows.items()}
    papers = [filing.w2(id_=f"b_{key}", kind="1099-B", b1d=f"{amount}.00") for key, amount in rows.items()]
    total = cell(sum(rows.values()), "calculation add", *(f"{key}.short_term.2.d" for key in rows))
    checks = [c for key in rows for c in passed(key, "short_term.2.d == short_term.1.row01.d + short_term.1.row02.d")]
    return made(filing.facts(*papers), **parts, sched_d={"1b.d": total}), [
        *checks, PaperCheck(part="cross_form", form="sched_d", lines=["1b.d"], status="PASS")]


def test_further_copies_are_sheets_of_their_own(look):
    stored = look(*sold(400, 50))
    assert set(stored.checked) == {"f8949", "f8949_2"}
    assert named(review(*sold(400, 50), stored), "follows") == {
        "f8949.short_term.2.d", "f8949_2.short_term.2.d", "sched_d.1b.d"}
    done = review(*sold(400, 60), stored)
    assert named(done, "changed") == {"f8949_2.short_term.1.row01.d"}
    assert named(done, "waits") == {"f8949_2.short_term.2.d", "sched_d.1b.d"}
    assert "f8949.short_term.2.d" in named(done, "follows")
    alone = review(*sold(400), stored)
    assert alone.states["sched_d"]["1b.d"].before == 450
    assert why(alone, "sched_d.1b.d") == [("short_term.2.d", "removed", 50, None)]


@pytest.mark.parametrize("op, comes_to", [
    ("add", 450), ("subtract", 350), ("subtract_not_below_zero", 350), ("copy", None), ("multiply", None)])
def test_a_line_that_does_not_come_to_its_inputs_is_no_proof(op, comes_to):
    packet, checks = sold(400, 50)
    line = packet.sheets[-1].cells["1b.d"]
    line.source.op = op
    for amount in (350, 450, 451, 20_000):  # the check gives the line, not what it compared
        line.value = amount
        assert states(review(packet, checks, Review()))["sched_d.1b.d"] == ("waits" if amount == comes_to else "open")
    line.value, line.source.op = 0, "subtract_not_below_zero"
    line.source.inputs.reverse()
    assert states(review(packet, checks, Review()))["sched_d.1b.d"] == "waits"
    line.value, line.source.op = 400, "copy"
    line.source.inputs[:] = line.source.inputs[1:]
    assert states(review(packet, checks, Review()))["sched_d.1b.d"] == "waits"
    packet.sheets[0].cells["short_term.2.d"] = cell("400", "document")
    assert states(review(packet, checks, Review()))["sched_d.1b.d"] == "open"


def test_a_box_is_no_amount_in_a_relation():
    packet = made(filing.facts(), f1040={"1a": cell(True, "answer", "?taxpayer.blind"),
                                         "1z": cell(1, "calculation copy", "f1040.1a")})
    assert states(review(packet, passed("f1040", "1z == 1a"), Review()))["f1040.1z"] == "open"


def amended(filed, wages=68000):
    """Lines 1 and 12 of Form 1040-X and the return behind it: column A as filed, C from the new return, B between them."""
    new = packet_of(filing.facts(filing.w2(b1=f"{wages}.00", b2="6800.00")))
    x = {"1.original": cell(68000, "filed", "f1040.11a"), "1": cell(wages, "calculation copy", "f1040.11a"),
         "12.original": cell(6200, "filed", "f1040.25d"), "12": cell(6800, "calculation add", "f1040.25d"),
         "12.net_change": cell(600, "calculation subtract", "f1040x.12", "f1040x.12.original")}
    if wages != 68000:
        x["1.net_change"] = cell(wages - 68000, "calculation subtract", "f1040x.1", "f1040x.1.original")
    first = Sheet(key="f1040x", pack="f1040x", role="amended_return", cells=x)
    packet = new.model_copy(update={"goal": "amend", "sheets": [first, *new.sheets], "filed": filed})
    columns = [r.relation for r in relations(federal_pack("f1040x", 2025), amounts(first))
               if r.status == "PASS" and re.match(r"(1|12) == .*net_change", r.relation)]
    assert len(columns) == 2
    return packet, [*checks_of(new), *passed("f1040x", *columns),
                    *(PaperCheck(part="cross_form", form="f1040x", lines=[n], status="PASS") for n in ("1", "12"))]


def test_form_1040x_rests_on_both_returns(look):
    given = filing.facts()
    filed = filing.filed(**filing.as_computed(given, **filing.WRONG_WITHHOLDING))
    packet, checks = amended(filed)
    first = review(packet, checks, Review())
    assert named(first, "open") == SIMPLE | {"f1040x.1.original", "f1040x.12.original"}  # what was filed is compared too
    assert {"f1040x.1", "f1040x.12", "f1040x.12.net_change"} <= named(first, "waits")
    stored = look(packet, checks)
    assert review(packet, checks, stored).stamp == []
    # "f1040.11a" is a line of two returns here. Each column rests on its own.
    assert stored.checked["f1040x"]["1.original"].inputs == [(ReviewRef(form="f1040", line="11a", filed=True), "68000")]

    typed = filing.filed(**filing.as_computed(given, **{**filing.WRONG_WITHHOLDING, "l25d": "6200.40"}))
    done = review(amended(typed)[0], checks, stored)
    assert named(done, "changed") == {"f1040x.12.original"} and named(done, "waits") == {"f1040x.12.net_change"}
    assert "1.original" not in stored.worked["f1040x"]  # line 11a of the new return is not where it is from
    gone = packet.model_copy(update={"filed": filed.model_copy(update={"forms": {}})})
    assert why(review(gone, checks, stored), "f1040x.1.original") == [("11a", "value", "68000", None)]
    raised, checks = amended(filed, wages=70000)
    done = review(raised, checks, stored)
    assert named(done, "changed") == {"f1040.1a", "f1040.16"} and "f1040x.1.original" in named(done, "checked")
    assert {"f1040x.1", "f1040x.1.net_change"} <= named(done, "waits") and "f1040x.12" in named(done, "follows")
    with pytest.raises(ValueError, match="the filed return"):
        review(packet.model_copy(update={"filed": None}), checks, stored)


def test_a_box_of_the_filed_return_is_a_ground_too(look):
    def packet(ticked):
        filed = filing.filed(l1a="68000")
        filed.forms["f1040"].boxes["12a.you_dependent"] = FiledBox(checked=ticked, how="typed")
        given = made(f1040x={"explanation": cell("Somebody could claim me.", "filed", "f1040.12a.you_dependent")})
        return given.model_copy(update={"filed": filed})

    stored = look(packet(True), [])
    assert states(review(packet(True), [], stored)) == {"f1040x.explanation": "checked"}
    assert why(review(packet(False), [], stored), "f1040x.explanation") == [("12a.you_dependent", "value", True, False)]


def test_a_change_of_the_history_is_seen_in_the_amount_and_nothing_else_disturbs_it(look):
    """Payments, and what the IRS made of the return, are in no fact the packet has. Form 1040-X shows the amounts."""
    def packet(paid=215, withheld="6800.00"):
        return made(filing.facts(filing.w2(b2=withheld)), f1040x={
            "16": cell(paid, "answer", "?history.payments"), "12.original": cell(6200, "answer", "?history.irs_adjusted")})

    stored = look(packet(), [])
    assert named(review(packet(withheld="6900.00"), [], stored), "checked") == {"f1040x.16", "f1040x.12.original"}
    done = review(packet(paid=300), [], stored)
    assert named(done, "changed") == {"f1040x.16"} and done.states["f1040x"]["16"].before == 215


# ── a page of our own ────────────────────────────────────────────────────────
def test_a_page_of_our_own_is_one_item(ws):
    """Its text goes to the IRS over a signature, so nothing leaves without a stamp before the person has read it."""
    def packet(*texts, title="Statement of Wages"):
        pages = [Statement(code=code, title=title, text=list(text)) for code, *text in texts]
        return packet_of(filing.facts()).model_copy(update={"statements": pages})

    wages = ("treaty_wages", "Employer: Example Systems", "Compensation (11b): $32,000")
    visa = ("visa_types", "F-1, from J-1")
    first = packet(wages, visa)
    checks = checks_of(first)
    before = review(first, checks, Review())
    assert named(before, "open") == SIMPLE | {"treaty_wages.text", "visa_types.text"}
    assert before.progress.items == len(SIMPLE) + 2
    stored = mark(ws, first, checks, at(*SIMPLE), checked=True, revision="")
    assert review(first, checks, stored).stamp == ["not_checked"]
    stored = mark(ws, first, checks, at("treaty_wages.text", "visa_types.text"), checked=True, revision=stored.revision)
    assert review(first, checks, stored).stamp == []
    # The file has neither the amount nor the payer, which may be those of a document that is deleted.
    file = ws.review_path.read_text(encoding="utf-8")
    assert "Example Systems" not in file and "32,000" not in file
    for other, name in ((packet(wages[:2] + ("Compensation (11b): $33,000",), visa), "treaty_wages"),
                        (packet(wages, ("visa_types", "F-1, from M-1"), visa), "visa_types"),  # two pages of one code
                        (packet(wages[:1] + wages[:0:-1], visa), "treaty_wages")):
        done = review(other, checks, stored)
        assert named(done, "changed") == {f"{name}.text"} and done.stamp == ["not_checked"]
        assert done.states[name]["text"] == CellState(state="changed")  # there is no earlier text to show
    assert named(review(packet(wages, visa, title="Statement of Pay"), checks, stored), "changed") == {
        "treaty_wages.text", "visa_types.text"}
    assert review(packet(wages), checks, stored).states.keys() == {"f1040", "treaty_wages"}


def test_a_count_that_goes_on_is_not_to_be_read_again_every_morning(look):
    """The First-Year Choice has the days of the year after, up to the day of printing."""
    def packet(days, through, left_out=0, name="China"):
        text = [f"I am a citizen of {name}.", f"I was here on {days} days from January 1 through {through}, 2026."]
        page = Statement(code="first_year_choice", title="First-Year Choice", text=text, running={1: left_out})
        return made(filing.facts()).model_copy(update={"statements": [page]})

    stored = look(packet(356, "December 22"), [])
    for page, state in ((packet(357, "December 23"), "checked"), (packet(356, "December 23", left_out=1), "changed"),
                        (packet(356, "December 22", name="India"), "changed")):
        assert states(review(page, [], stored)) == {"first_year_choice.text": state}


# ── a sum that has lost a line ───────────────────────────────────────────────
def test_a_line_that_is_gone_is_told_where_it_was_added(look):
    # Without the bank's form line 2b is blank, and a blank adds up as zero: the paper's arithmetic is right, everything that
    # is left was confirmed, and still 1,600 are missing.
    whole, less = packet_of(with_interest()), packet_of(with_interest(None))
    stored = look(whole, checks_of(whole))
    done = review(less, checks_of(less), stored)
    assert named(done, "changed") == {"f1040.9", "f1040.16"} and done.states["f1040"]["9"].before == 69600
    assert why(done, "f1040.9") == [("2b", "removed", 1600, None)]
    assert "f1040.1z" in named(done, "follows") and "f1040.11a" in named(done, "waits")
    assert done.progress.items == len(SIMPLE) + 1

    looked = look(less, checks_of(less), stored)
    assert review(less, checks_of(less), looked).stamp == [] and looked.worked["f1040"]["9"].value == 68000
    # The form is found again. What the person had confirmed is there, and the sum follows from it.
    back = review(whole, checks_of(whole), looked)
    assert "f1040.9" in named(back, "follows") and named(back, "changed") == {"f1040.16"}


def test_only_a_line_that_was_looked_at_is_missed(look):
    whole, less = packet_of(with_interest()), packet_of(with_interest(None))
    wages = look(whole, checks_of(whole), only={"f1040.1a"})
    assert states(review(less, checks_of(less), wages))["f1040.9"] == "follows"
    # It changed, something else was confirmed meanwhile, and then it went: the person has seen line 2b all the same.
    more = packet_of(with_interest("1700.00"))
    stored = look(more, checks_of(more), look(whole, checks_of(whole)), only={"f1040.25a"})
    done = review(less, checks_of(less), stored)
    assert why(done, "f1040.9") == [("2b", "removed", 1700, None)]
    # Confirming other cells does not answer the question about this one.
    others = look(less, checks_of(less), stored, only={"f1040.16", "f1040.1a"})
    done = review(less, checks_of(less), others)
    assert named(done, "changed") == {"f1040.9"} and done.states["f1040"]["9"].before == 69700


def test_taking_back_the_check_of_a_sum_does_not_settle_what_it_lost(ws, look):
    whole, less = packet_of(with_interest()), packet_of(with_interest(None))
    seen = look(whole, checks_of(whole))
    first = ws.save_review(seen.model_dump(mode="json", exclude={"revision"}), expected_revision="")
    stored = mark(ws, less, checks_of(less), at("f1040.9"), checked=True, revision=first)
    assert "f1040.9" in named(review(less, checks_of(less), stored), "follows")  # looked at without the interest
    ws.delete_review()
    seen.checked["f1040"]["9"] = CheckedCell(value=69600)  # it was confirmed once, when nothing proved it
    first = ws.save_review(seen.model_dump(mode="json", exclude={"revision"}), expected_revision="")
    back = mark(ws, less, checks_of(less), at("f1040.9"), checked=False, revision=first)
    assert why(review(less, checks_of(less), back), "f1040.9") == [("2b", "removed", 1600, None)]


def test_a_line_that_was_an_item_before_is_missed_a_line_too(look):
    # No check proved line 9, so the person confirmed 69,600. Then a check does, of an amount they have not seen.
    whole, less = packet_of(with_interest()), packet_of(with_interest(None))
    stored = look(whole, [], only={"f1040.9", "f1040.1a"})
    done = review(less, checks_of(less), stored)
    assert states(done)["f1040.9"] == "changed" and done.states["f1040"]["9"].before == 69600


# ── a check that failed ──────────────────────────────────────────────────────
def test_a_failed_check_names_both_sides_and_cannot_be_confirmed(ws, look):
    packet = made(filing.facts(), f1040={
        "8": cell(50, "calculation copy", "sched_1.10"), "9": cell(50, "calculation copy", "f1040.8"),
        "25a": cell(6800, "document sum_boxes", "w0:2")},
        sched_1={"10": cell(60, "document sum_boxes", "w0:1"), "8z": cell(5, "document sum_boxes", "w0:3")})
    checks = [*passed("f1040", "8 == sched_1.10", part="cross_form", status="FAIL"), *passed("f1040", "9 == 1z + 2b + 8"),
              PaperCheck(part="read_back", form="sched_1", lines=["8z", "10b"], status="FAIL")]
    done = review(packet, checks, look(packet, []))
    assert states(done) == {"f1040.8": "failed", "f1040.9": "waits", "f1040.25a": "checked", "sched_1.10": "failed",
                            "sched_1.8z": "failed"}
    assert done.progress.model_dump() == {"items": 4, "checked": 1, "changed": 0, "failed": 3}
    assert done.stamp == ["check_failed", "not_checked"]
    with pytest.raises(ReviewError) as caught:
        mark(ws, packet, checks, at("f1040.25a", "sched_1.10"), checked=True, revision="")
    assert caught.value.problems == [{"code": "cell_failed", "params": {"sheet": "sched_1", "line": "10"}}]
    assert not ws.review_path.exists()  # line 25a neither: all or nothing
    before = mark(ws, packet, [], at("sched_1.10"), checked=True, revision="")
    assert mark(ws, packet, checks, at("sched_1.10"), checked=False, revision=before.revision).checked == {}


def test_a_failed_check_without_a_cell_keeps_the_stamp(look):
    packet = packet_of(filing.facts())
    checks = checks_of(packet)
    stored = look(packet, checks)
    for check in (PaperCheck(part="checkboxes", form="f1040", lines=["digital_assets.yes"], status="FAIL"),
                  PaperCheck(part="relations", form="sched_z", relation="1 == 2", status="FAIL")):
        done = review(packet, [*checks, check], stored)
        assert done.stamp == ["check_failed"] and done.progress.failed == 0


# ── cells that go and come back, and two goals ───────────────────────────────
def test_a_cell_that_comes_back_the_same_is_still_checked(look):
    whole = packet_of(with_interest())
    stored = look(whole, checks_of(whole))
    assert "sched_b" in stored.checked
    less = packet_of(with_interest("900.00"))  # no Schedule B up to $1,500 of interest
    done = review(less, checks_of(less), stored)
    # Line 2b was a copy of Schedule B line 4, and now it comes from the bank's form, which nobody has compared yet.
    assert "sched_b" not in done.states and named(done, "open") == {"f1040.2b"}
    after = look(less, checks_of(less), stored)
    assert after.checked["sched_b"] == stored.checked["sched_b"]
    back = review(whole, checks_of(whole), after)  # Schedule B is what the person looked at
    assert not named(back, "open") and {n for n in named(back, *SETTLED) if n.startswith("sched_b.")} == {
        f"sched_b.{n}" for n in whole.sheet("sched_b").cells}
    more = packet_of(with_interest("1700.00"))
    assert "sched_b.interest_1.amount" in named(review(more, checks_of(more), after), "changed")


def test_a_sheet_of_two_goals_is_checked_once(ws):
    filed = filing.filed(**filing.as_computed(filing.facts(), **filing.WRONG_WITHHOLDING))
    amend, checks = amended(filed)
    compare = packet_of(filing.facts(), goal="compare")
    stored = mark(ws, compare, checks_of(compare), at(*SIMPLE), checked=True, revision="")
    done = review(amend, checks, stored)
    assert named(done, "open") == {"f1040x.1.original", "f1040x.12.original"} and SIMPLE <= named(done, "checked")
    stored = mark(ws, amend, checks, at("f1040x.1.original"), checked=True, revision=stored.revision)
    stored = mark(ws, compare, checks_of(compare), at("f1040.1a"), checked=False, revision=stored.revision)
    assert named(review(amend, checks, stored), "open") == {"f1040x.12.original", "f1040.1a"}


def test_a_schedule_that_an_amendment_leaves_out_is_still_known(look):
    # Nothing in Schedule B is another than on the filed return, so it does not go with Form 1040-X.
    def packet(interest, *left_out):
        facts = with_interest(interest)
        done = compute_return(facts)
        whole = packet_of(facts, done)
        return whole.model_copy(update={"computed": done, "sheets": [s for s in whole.sheets if s.key not in left_out]})

    whole, less = packet("1600.00"), packet("1600.00", "sched_b")
    stored = look(whole, checks_of(whole))
    done = review(less, checks_of(less), stored)
    assert "sched_b" not in done.states and named(done, "changed") == set()
    assert named(done, "open") == {"f1040.2b"}  # nothing in this packet shows what line 2b was copied from
    settled = look(less, checks_of(less), stored)
    assert review(less, checks_of(less), settled).stamp == review(whole, checks_of(whole), settled).stamp == []
    # Whatever was once worked from the schedule has lost nothing: its lines are not gone, they stay as they were filed.
    settled.worked["f1040"]["9"].inputs.append((ReviewRef(form="sched_b", line="4"), 1600))
    assert "f1040.9" in named(review(less, checks_of(less), settled), "follows")
    # 30 cents more move no line. The tax still rests on another box, by way of the schedule that is not there.
    other = packet("1600.30", "sched_b")
    assert amounts(other.sheet("f1040")) == amounts(less.sheet("f1040"))
    done = review(other, checks_of(other), settled)
    assert named(done, "changed") == {"f1040.2b", "f1040.16"}
    assert why(done, "f1040.2b") == [("i0:1", "value", "1600.00", "1600.30")]
    with pytest.raises(ValueError, match="the computed and the filed return"):
        review(less.model_copy(update={"computed": None}), checks_of(less), settled)


# ── the stamp ────────────────────────────────────────────────────────────────
def question(**more):
    return PaperQuestion(id="occupation", control="text", **more)


SIGN = ByHand(code="signature", at=[CellAt(sheet="f1040", line="signature")])
CHILD = ByHand(code="qualifying_child_name", needed=False,
               at=[CellAt(sheet="f1040", line="filing_status.hoh_qss_child_name")])


@pytest.mark.parametrize("change, reasons", [
    ({}, []),
    ({"goal": "amend"}, []),
    ({"goal": "compare"}, ["comparison"]),
    ({"goal": "estimate"}, ["estimate"]),
    ({"year": 2026}, ["estimate"]),
    ({"questions": [question()]}, ["question_open"]),
    ({"questions": [question(state="answered", value="Engineer"), question(state="by_hand"), question(optional=True)]}, []),
    ({"by_hand": [SIGN]}, ["by_hand_open"]),
    ({"by_hand": [CHILD]}, []),
    ({"goal": "compare", "questions": [question()], "by_hand": [SIGN]}, ["comparison", "question_open", "by_hand_open"]),
])
def test_why_the_paper_is_stamped(look, change, reasons):
    packet = packet_of(filing.facts())
    checks = checks_of(packet) if "year" not in change else []  # the forms of 2026 have other lines
    stored = look(packet, checks)
    changed = packet.model_copy(update=change)
    assert review(changed, checks, stored).stamp == reasons
    said = stored.model_copy(update={"by_hand": [SIGN]})
    assert review(changed, checks, said).stamp == [r for r in reasons if r != "by_hand_open"]
    failed = PaperCheck(part="read_back", form="f1040", lines=["1a"], status="FAIL")
    assert review(changed, [*checks, failed], Review()).stamp == [
        r for r in STAMP_REASONS if r in (*reasons, "check_failed", "not_checked")]


def test_what_the_person_will_do_by_hand(ws):
    packet = packet_of(filing.facts()).model_copy(update={"by_hand": [SIGN, CHILD]})
    first = acknowledge(ws, packet, entries(packet, "signature"), revision="", now=NOW)
    assert first.by_hand == [SIGN] and load_review(ws) == first
    assert "by_hand_open" not in review(packet, [], first).stamp
    # The same words for another place are another task.
    elsewhere = SIGN.model_copy(update={"at": [CellAt(sheet="f1040nr", line="signature")]})
    moved = packet.model_copy(update={"by_hand": [elsewhere]})
    assert "by_hand_open" in review(moved, [], first).stamp
    both = acknowledge(ws, moved, entries(moved, "signature"), revision=first.revision)
    assert both.by_hand == [SIGN, elsewhere] and "by_hand_open" not in review(moved, [], both).stamp
    # The codes are the whole list for a packet, so the signature is open again there.
    back = acknowledge(ws, packet, entries(packet, "qualifying_child_name"), revision=both.revision)
    assert back.by_hand == [elsewhere, CHILD] and "by_hand_open" in review(packet, [], back).stamp
    with pytest.raises(ReviewError) as caught:
        acknowledge(ws, packet, [*entries(packet, "signature"), ByHand(code="schedule_eic"), ByHand(code="999-88-1234")], revision=back.revision)
    assert caught.value.problems == [{"code": "by_hand_not_there", "params": {"code": c}} for c in ("?", "schedule_eic")]


def test_an_entry_is_said_with_what_it_asks_for(ws):
    """Not by its code: the amount that was read is another one now."""
    read, now_ = (ByHand(code="withholding_beside_25d", params={"amount": n}, at=[CellAt(sheet="f1040", line="25d")]) for n in (500, 900))
    packet = packet_of(filing.facts()).model_copy(update={"by_hand": [now_]})
    with pytest.raises(ReviewError):
        acknowledge(ws, packet, [read], revision="")
    assert not ws.review_path.exists() and acknowledge(ws, packet, [now_], revision="").by_hand == [now_]


def test_what_is_said_and_the_file_are_one_write(ws, monkeypatch):
    packet = packet_of(filing.facts()).model_copy(update={"by_hand": [SIGN]})
    file = {"goal": "file", "sheets": ["f1040"]}
    writes, real = [], Workspace.save_review
    monkeypatch.setattr(Workspace, "save_review", lambda self, *a, **k: writes.append(1) or real(self, *a, **k))
    done = acknowledge(ws, packet, [SIGN], revision="", export=file, now=NOW)
    assert (len(writes), done.by_hand, len(done.exports)) == (1, [SIGN], 1) and load_review(ws) == done
    with pytest.raises(ReviewError):  # a file that is none of ours leaves the ticks alone too
        acknowledge(ws, packet, [], revision=done.revision, export={**file, "sheets": ["x"]})
    assert load_review(ws) == done


# ── marking ──────────────────────────────────────────────────────────────────
def test_what_is_stored_for_an_item(ws):
    packet = packet_of(filing.facts())
    checks = checks_of(packet)
    stored = mark(ws, packet, checks, at("f1040.12e", "f1040.16"), checked=True, revision="", now=NOW)
    file = json.loads(ws.review_path.read_text(encoding="utf-8"))
    assert file["schema"] == 1 and set(file) == {"schema", "checked", "worked"} and file["checked"] == {"f1040": {
        "12e": {"value": 15750, "at": NOW, "inputs": [
            [{"question": "taxpayer.birth_date"}, "1995-03-01"], [{"question": "taxpayer.blind"}, False],
            [{"question": "taxpayer.filing_status"}, "single"]]},
        "16": {"value": 6415, "at": NOW, "inputs": [
            [{"form": "f1040", "line": "15"}, 52250], [{"question": "taxpayer.filing_status"}, "single"],
            [{"form": "f1040", "line": "11b"}, 68000], [{"form": "f1040", "line": "14"}, 15750],
            [{"form": "f1040", "line": "11a"}, 68000], [{"form": "f1040", "line": "12e"}, 15750],
            [{"form": "f1040", "line": "9"}, 68000], [{"question": "taxpayer.birth_date"}, "1995-03-01"],
            [{"question": "taxpayer.blind"}, False], [{"form": "f1040", "line": "1z"}, 68000],
            [{"form": "f1040", "line": "1a"}, 68000], [{"document_id": "w0", "box": "1"}, "68000.00"]]}}}
    # Line 15 is line 11b less line 14, and only what line 14 comes from has been looked at.
    assert file["worked"]["f1040"]["15"] == {"value": 52250, "inputs": [[{"form": "f1040", "line": "14"}, 15750]]}
    assert "9" not in file["worked"]["f1040"]
    assert stored == load_review(ws) and named(review(packet, checks, stored), "checked") == {"f1040.12e", "f1040.16"}


def test_many_at_once_are_one_write_and_can_be_taken_back(ws, monkeypatch):
    packet = packet_of(filing.facts())
    checks, writes, save = checks_of(packet), [], Workspace.save_review
    monkeypatch.setattr(Workspace, "save_review", lambda self, *a, **k: writes.append(1) or save(self, *a, **k))
    stored = mark(ws, packet, checks, at(*SIMPLE), checked=True, revision="")
    assert review(packet, checks, stored).stamp == [] and len(writes) == 1
    stored = mark(ws, packet, checks, at("f1040.1a", "f1040.25a", "f1040.1a"), checked=False, revision=stored.revision)
    assert len(writes) == 2 and named(review(packet, checks, load_review(ws)), "open") == {"f1040.1a", "f1040.25a"}
    # A line that follows can be named as well. It counts once nothing proves it any more.
    stored = mark(ws, packet, checks, at("f1040.1z"), checked=True, revision=stored.revision)
    assert "f1040.1z" in named(review(packet, checks, stored), "waits")
    assert "f1040.1z" in named(review(packet, [], stored), "checked")
    # What is gone can be taken back while it is stored, and then it is not there.
    bare = made(filing.facts(), f1040={})
    stored = mark(ws, bare, [], at("f1040.1z"), checked=False, revision=stored.revision)
    with pytest.raises(ReviewError):
        mark(ws, bare, [], at("f1040.1z"), checked=False, revision=stored.revision)
    mark(ws, packet, checks, at(*SIMPLE), checked=False, revision=stored.revision)
    assert json.loads(ws.review_path.read_text(encoding="utf-8")) == {"schema": 1}


def test_what_cannot_be_confirmed_is_said_without_repeating_the_request(ws):
    packet = packet_of(filing.facts())
    wanted = at("f1040.1a", "f1040.99", "sched_q.1", "f1040.999-88-1234", "f1040.John Doe", "f1040.999881234")
    with pytest.raises(ReviewError) as caught:
        mark(ws, packet, [], wanted, checked=True, revision="")
    assert caught.value.problems == [{"code": "cell_not_there", "params": {"sheet": s, "line": n}} for s, n in (
        ("f1040", "99"), ("sched_q", "1"), ("f1040", "?"), ("f1040", "?"), ("f1040", "?"))]
    with pytest.raises(ReviewError) as caught:
        mark(ws, packet, [], [{"sheet": "f1040", "name": "x"}], checked=True, revision="")
    assert caught.value.problems == [{"code": "invalid", "params": {"fields": ["*", "line"]}}]
    assert not ws.review_path.exists()


def test_only_who_has_read_it_changes_it(ws):
    packet = packet_of(filing.facts())
    first = mark(ws, packet, [], at("f1040.1a"), checked=True, revision="")
    second = save_explanation(ws, "I had left out a form.", revision=first.revision)
    for change in (lambda: mark(ws, packet, [], at("f1040.99"), checked=True, revision=first.revision),
                   lambda: mark(ws, packet, [], at("f1040.1a"), checked=False, revision=""),
                   lambda: save_explanation(ws, "Another text.", revision=first.revision),
                   lambda: acknowledge(ws, packet, [], revision=first.revision)):
        with pytest.raises(WorkspaceConflictError):
            change()
    assert load_review(ws) == second and set(second.checked["f1040"]) == {"1a"}


# ── the store ────────────────────────────────────────────────────────────────
def test_the_file_is_the_owners_and_goes_with_the_return(ws):
    assert load_review(ws) == Review() and ws.review_revision() == "" and not delete_review(ws)
    mark(ws, packet_of(filing.facts()), [], at("f1040.1a"), checked=True, revision="", now=NOW)
    if os.name == "posix":
        assert stat.S_IMODE(ws.review_path.stat().st_mode) == 0o600
    killed = ws.root / ".review.json.4242.tmp"
    killed.write_text("68000", encoding="utf-8")
    save_explanation(ws, None, revision=ws.review_revision())
    assert not killed.exists()
    killed.write_text("68000", encoding="utf-8")
    ws.purge_return()
    left = [p for p in ws.root.parent.rglob("*") if p.is_file() and b"68000" in p.read_bytes()]
    assert not ws.review_path.exists() and left == []


@pytest.mark.parametrize("text", [
    "{", "[1]", '{"schema": 1, "checked": 5}', '{"schema": 1, "ssn": "999-88-1234"}',
    '{"schema": 1, "checked": {"f1040": {"1a": {"value": 1.5}}}}',
    '{"schema": 1, "checked": {"f1040": {"1a": {"value": 1, "inputs": [[{"form": "f1040"}]]}}}}',
    '{"schema": 1, "exports": [{"goal": "file", "sheets": ["f1040"], "amount": 12}]}'])
def test_a_damaged_file_is_said_and_can_be_deleted(ws, text):
    ws.review_path.write_text(text, encoding="utf-8")
    packet, revision = packet_of(filing.facts()), ws.review_revision()
    for call in (lambda: load_review(ws), lambda: save_explanation(ws, None, revision=revision),
                 lambda: mark(ws, packet, [], at("f1040.1a"), checked=True, revision=revision),
                 lambda: note_export(ws, {"goal": "file", "sheets": []}), lambda: forms_revision(ws, today=TODAY)):
        with pytest.raises(ReviewError) as caught:
            call()
        assert caught.value.problems == [{"code": "review_damaged", "params": {}}]
    forget_deleted(ws)
    assert ws.review_path.read_text(encoding="utf-8") == text
    assert delete_review(ws) and load_review(ws) == Review()


def test_a_file_of_a_newer_program_is_not_touched(ws):
    ws.review_path.write_text('{"schema": 99}', encoding="utf-8")
    packet, revision = packet_of(filing.facts()), ws.review_revision()
    for call in (lambda: load_review(ws), lambda: ws.save_review({}, expected_revision=revision),
                 lambda: mark(ws, packet, [], at("f1040.1a"), checked=True, revision=revision),
                 lambda: note_export(ws, {"goal": "file", "sheets": []})):
        with pytest.raises(WorkspaceVersionError):
            call()
    forget_deleted(ws)
    assert ws.review_path.read_text(encoding="utf-8") == '{"schema": 99}'


def test_a_file_that_cannot_be_opened_is_a_damaged_one(ws):
    ws.review_path.mkdir()
    (ws.review_path / "inside.txt").write_text("68000", encoding="utf-8")
    for call in (lambda: load_review(ws), lambda: forms_revision(ws, today=TODAY)):
        with pytest.raises(ReviewError) as caught:
            call()
        assert caught.value.problems == [{"code": "review_damaged", "params": {}}]
    document = create_document(ws, kind="W-2", payer="One", boxes={"1": "68000"})
    delete_document(ws, document.id)  # it stands in nobody's way
    assert delete_review(ws) and not ws.review_path.exists() and load_review(ws) == Review()


@pytest.mark.skipif(os.name != "posix", reason="links need rights on Windows")
def test_a_link_is_neither_read_nor_written(ws, tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    ws.review_path.symlink_to(target)
    assert ws.links() == [ws.review_path]
    with pytest.raises(ReviewError):
        load_review(ws)
    with pytest.raises(ValueError, match="review.json is a link"):
        ws.save_review({}, expected_revision=ws.review_revision())
    assert target.read_text(encoding="utf-8") == "{}"


def test_what_rested_on_a_deleted_document_goes_with_it(ws):
    one, two = (create_document(ws, kind=kind, payer=payer, boxes={"1": amount}).id
                for kind, payer, amount in (("W-2", "One", "68000"), ("1099-INT", "Bank", "4321")))
    packet = packet_of(with_interest("4321.00", wages=one, bank=two))
    items = named(review(packet, checks_of(packet), Review()), "open")
    stored = mark(ws, packet, checks_of(packet), at(*items), checked=True, revision="")
    stored = save_explanation(ws, "One more form came.", revision=stored.revision)
    delete_document(ws, two, now=NOW)
    left = load_review(ws)
    # The tax came from it too. The wages, the deduction and the boxes did not.
    assert left.checked["f1040"].keys() == stored.checked["f1040"].keys() - {"2b", "16"}
    assert left.explanation == stored.explanation
    text = ws.review_path.read_text(encoding="utf-8")
    assert two not in text and "4321" not in text and "72321" not in text
    # Line 9 has still lost a line. By how much is forgotten with the document.
    less = packet_of(with_interest(None, wages=one))
    done = review(less, checks_of(less), left)
    assert why(done, "f1040.9") == [("2b", "removed", None, None)] and done.states["f1040"]["9"].before is None
    # Where nothing was checked, nothing is written.
    delete_review(ws)
    delete_document(ws, one, now=NOW)
    assert not ws.review_path.exists()


def test_an_amount_that_the_person_said_they_would_write_goes_with_a_document(ws):
    """Tax withheld beside line 25d: which document it is from is not written down."""
    beside = ByHand(code="withholding_beside_25d", params={"amount": 4321}, at=[CellAt(sheet="f1040", line="25d")])
    one, two = (create_document(ws, kind="1099-INT", payer=payer, boxes={"1": "5"}).id for payer in ("One", "Two"))
    packet = packet_of(filing.facts()).model_copy(update={"by_hand": [SIGN, beside]})
    acknowledge(ws, packet, entries(packet, "signature", beside.code), revision="")
    delete_document(ws, one)
    assert load_review(ws).by_hand == [SIGN] and "4321" not in ws.review_path.read_text(encoding="utf-8")
    before = ws.review_revision()
    delete_document(ws, two)  # nothing more to forget
    assert ws.review_revision() == before


@pytest.mark.parametrize("what", ["delete_entered", "delete_filed"])
def test_a_kill_while_something_is_deleted_leaves_no_amount_of_it(ws, monkeypatch, what):
    """What was checked goes first. With the file gone and its amounts still here nobody could delete them any more."""
    document = create_document(ws, kind="W-2", payer="One", boxes={"1": "68000", "4": "4321"}).id
    save_history(ws, {"fica_repaid": {document: "4321"}}, revision="")
    packet = made(filing.facts(filing.w2(id_=document, b4="4321")), f1040={
        "1a": cell(4321, "document sum_boxes", f"{document}:4")}, f1040x={"1.original": cell(67321, "filed", "f1040.1a")})
    packet.filed = filing.filed(l1a="67321")
    mark(ws, packet, [], at("f1040.1a", "f1040x.1.original"), checked=True, revision="")
    delete = (lambda: delete_document(ws, document)) if what == "delete_entered" else lambda: delete_filed_return(ws)

    def killed(*_, **__):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Workspace, what, killed)
        with pytest.raises(KeyboardInterrupt):
            delete()
    gone, kept = ("4321", "67321") if what == "delete_entered" else ("67321", "4321")
    left = ws.review_path.read_text(encoding="utf-8")
    assert gone not in left and kept in left and ws.entered_ids() == [document] and ws.filed_path.exists()
    if what == "delete_entered":
        assert gone not in ws.filed_path.read_text(encoding="utf-8")
    delete()  # and it can be deleted again
    assert ws.filed_path.exists() is (what == "delete_entered") and bool(ws.entered_ids()) is (what == "delete_filed")


def test_what_was_checked_against_a_deleted_return_goes_with_it(ws):
    ws.save_filed({}, expected_revision="")
    create_document(ws, kind="W-2", payer="One", boxes={"1": "68000"})
    packet, checks = amended(filing.filed(**filing.as_computed(filing.facts(), **filing.WRONG_WITHHOLDING)))
    items = {"f1040.12e", "f1040.digital_assets.no", "f1040x.1.original", "f1040x.12.original"}
    mark(ws, packet, checks, at(*items), checked=True, revision="")
    assert "6200" in ws.review_path.read_text(encoding="utf-8")
    assert delete_filed_return(ws) and not delete_filed_return(ws)
    assert load_review(ws).checked.keys() == {"f1040"} and len(load_review(ws).checked["f1040"]) == 2
    assert "6200" not in ws.review_path.read_text(encoding="utf-8")


# ── Part II of Form 1040-X ───────────────────────────────────────────────────
@pytest.mark.parametrize("typed, stored", [
    ("I left out a Form W-2.", "I left out a Form W-2."),
    ("  Line 1:\twages.\r\n\r\nLine 25a:  6,800\u00a0dollars. \n", "Line 1: wages.\n\nLine 25a: 6,800 dollars."),
    ("Ｌｉｎｅ　１，　ｗａｇｅｓ：６８，０００。", "Line 1, wages:68,000."),
    ("Caf\u00e9 \u00d1and\u00fa \u2013 \u201cas is\u201d\u200b", "Caf\u00e9 \u00d1and\u00fa \u2013 \u201cas is\u201d"),
    ("", None), (" \n\t ", None), (None, None),
])
def test_the_text_is_kept_as_it_can_be_printed(ws, typed, stored):
    first = save_explanation(ws, "Before.", revision="")
    assert save_explanation(ws, typed, revision=first.revision).explanation == stored == load_review(ws).explanation


@pytest.mark.parametrize("text, code", [
    ("漏报了一张 W-2 表", "not_printable"), ("Sum: ∑", "not_printable"), ("ok \U0001F600", "not_printable"),
    ("bell \x07", "not_printable"),
    ("My number is 999-88-1234.", "looks_like_tax_id"), ("999\n88\n1234", "looks_like_tax_id"),
    ("a" * 3600, "too_long"), ("a\n" * 41, "too_long"), ("word " * 900, "too_long"),
], ids=range(9))
def test_a_text_that_cannot_go_on_the_paper(ws, text, code):
    with pytest.raises(ReviewError) as caught:
        save_explanation(ws, text, revision="")
    params = {"too_long": {"lines": 40, "letters": 90}, "not_printable": {"plain": text == "bell \x07"}}.get(code, {})
    assert caught.value.problems == [{"code": code, "params": {"field": "explanation", **params}}]
    assert "1234" not in str(caught.value) and not ws.review_path.exists()


def test_one_attached_page_fits(ws):
    text = "\n".join(["a" * 89] * 40)
    assert save_explanation(ws, text, revision="").explanation == text


# ── the exports ──────────────────────────────────────────────────────────────
def test_an_export_is_noted_without_amounts(ws):
    first = {"goal": "file", "sheets": ["f1040", "f8949_2"], "stamp": DRAFT_STAMP, "reasons": ["not_checked"]}
    note_export(ws, first, now=NOW)
    done = note_export(ws, {"goal": "amend", "sheets": ["f1040x"]}, now=NOW)
    assert [e.model_dump(exclude={"grounds"}) for e in load_review(ws).exports] == [
        {"at": NOW, **first}, {"at": NOW, "goal": "amend", "sheets": ["f1040x"], "stamp": None, "reasons": []}]
    assert {e.grounds for e in load_review(ws).exports} == {export_grounds(ws, load_review(ws))}
    assert done.revision == ws.review_revision()
    for stamp in (COMPARISON_STAMP, PLANNING_STAMP):  # whatever ``stamp_of`` can give
        done = note_export(ws, {"goal": "file", "sheets": ["f1040", "sched_2", "explanation"], "stamp": stamp})
        assert load_review(ws).exports[-1].stamp == stamp
    for wrong, fields in (({"refund": 385}, ["*"]), ({"sheets": ["Jane Doe"]}, ["sheets"]), ({"at": "by Jane"}, ["at"]),
                          ({"reasons": ["x"], "goal": "print"}, ["goal", "reasons"]), ({"stamp": "Due 385"}, ["stamp"]),
                          # Shaped like ours, and none of them.
                          ({"sheets": ["f1040", "999881234"]}, ["sheets"]), ({"sheets": ["jose_example"]}, ["sheets"]),
                          ({"stamp": "JOSE EXAMPLE"}, ["stamp"]),
                          ({"sheets": ["f9999"], "stamp": "X"}, ["sheets", "stamp"])):
        with pytest.raises(ReviewError) as caught:
            note_export(ws, {"goal": "file", "sheets": ["f1040"], **wrong})
        assert caught.value.problems == [{"code": "invalid", "params": {"fields": fields}}]
    assert load_review(ws) == done
    # The log of a version with one form more is not damaged.
    ws.save_review({"exports": [{"goal": "file", "sheets": ["f9999"], "stamp": "NOT YET"}]}, expected_revision=done.revision)
    assert load_review(ws).exports[0].sheets == ["f9999"]


# ── the revision a page shows ────────────────────────────────────────────────
def test_the_revision_changes_with_everything_the_page_shows(ws):
    document = create_document(ws, kind="W-2", payer="One", boxes={"1": "68000", "2": "6800"})
    packet = packet_of(filing.facts()).model_copy(update={"by_hand": [SIGN]})
    seen = [forms_revision(ws, today=TODAY)]

    def after(change, figures):
        """``figures``: whether a typeset sheet can be another now."""
        change()
        seen.append(forms_revision(ws, today=TODAY))
        assert seen[-1].revision not in {s.revision for s in seen[:-1]} | {s.figures for s in seen}
        assert (seen[-1].figures != seen[-2].figures) is figures

    def rewritten(**change):
        ws.save_review({**ws.load_review(), **change}, expected_revision=ws.review_revision())

    after(lambda: ws.save_answers(interview={"return_answers": {"taxpayer.blind": False}}), True)
    after(lambda: ws.save_answers(interview={"paper_answers": {"taxpayer.occupation": "Engineer"}}), True)
    after(lambda: ws.save_answers(interview={"paper_by_hand": ["taxpayer.occupation"]}), True)
    after(lambda: ws.save_profile({"household": {}}), True)
    after(lambda: update_document(ws, document.id, revision=document.revision, payer="One", boxes={"1": "68000.40"}), True)
    after(lambda: save_history(ws, {"amended_before": False}, revision=ws.filed_revision()), True)
    after(lambda: mark(ws, packet, [], at("f1040.25a"), checked=True, revision=ws.review_revision()), False)
    after(lambda: rewritten(checked={}), False)
    after(lambda: acknowledge(ws, packet, entries(packet, "signature"), revision=ws.review_revision()), False)
    after(lambda: rewritten(worked={"f1040": {"9": {"inputs": []}}}), False)
    after(lambda: save_explanation(ws, "A form came late.", revision=ws.review_revision()), True)
    after(lambda: delete_document(ws, document.id), True)
    assert forms_revision(ws, today=TODAY) == seen[-1]
    note_export(ws, {"goal": "file", "sheets": ["f1040"]}, now=NOW)  # its page does not have to be read again
    assert forms_revision(ws, today=TODAY) == seen[-1]
    assert forms_revision(ws, today=TODAY + timedelta(days=1)).figures != seen[-1].figures


# ── every hand-worked return, against a second opinion ───────────────────────
class Slow:
    """The states worked out in another way: from the calculator's figures instead of a packet, by plain recursion, and from
    the words of a relation instead of its numbers. A relation proves the line that stands first on its left side; a rule
    between two forms proves either side."""

    def __init__(self, facts, computed, checks):
        self.facts, self.computed, self.found = facts, computed, {}
        self.lines = {(f, n): x for f, lines in computed.forms.items() for n, x in lines.items()}
        self.words = {(f, n): t for f, lines in computed.entries.items() for n, t in lines.items()}
        self.boxes = {(f, n) for f, names in computed.boxes.items() for n in names}
        self.rules = [self._names(c) for c in checks if c.status == "PASS" and c.relation]
        self.engine = {(c.form, n) for c in checks if c.status == "PASS" and not c.relation for n in c.lines}

    def _names(self, check):
        """[the lines on the left], [the lines on the right], ranges written out."""
        text = re.sub(r"sum\((\d+)([a-z])\.\.\d+([a-z])\)", lambda m: " ".join(
            f"{m[1]}{chr(c)}" for c in range(ord(m[2]), ord(m[3]) + 1)), check.relation)
        sides = []
        for side in text.split(" unless ")[0].split(" == "):
            names = [n.partition(".") for n in re.findall(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*", side)]
            sides.append([(a, c) if a in self.computed.forms else (check.form, a + b + c) for a, b, c in names])
        return sides

    def picture(self, place):
        """What a person sees who follows a cell to its end: its value, and everything it comes from."""
        return self.value(place), self.behind(place)

    def value(self, place):
        return self.lines[place].amount if place in self.lines else True if place in self.boxes else self.words.get(place)

    def behind(self, place):
        if place not in self.found:
            source, out = self.lines[place].source if place in self.lines else None, {}
            if place in self.boxes and place[1].startswith("filing_status."):
                out["status"] = self.facts.filing_status
            for i in source.inputs if source else ():
                if i.form:
                    out[f"line {i.form} {i.line}"] = self.value((i.form, i.line))
                    out |= self.behind((i.form, i.line))
                elif i.document_id:
                    paper = {d.id: d for d in self.facts.documents}.get(i.document_id)
                    out[f"box {i.document_id} {i.box}"] = paper.boxes.get(i.box) if paper else "gone"
                elif i.question.startswith("dependent_"):
                    out[f"person {i.question}"] = repr(self.facts.dependents[int(i.question[10:].split(".")[0]) - 1])
                else:
                    out[f"answer {i.question}"] = repr(self.facts.answers.get(i.question))
            if source and source.kind in ("law", "calculation") and source.op not in sheet.OPS[:6]:
                out["status"] = self.facts.filing_status
            if source and source.op in ("treaty_exemption", "times_rate"):
                out["country"] = self.facts.residency.country
            self.found[place] = out
        return self.found[place]

    def ways(self, place):
        """For each passed relation that has this line as its result, the other lines in it."""
        source = self.lines[place].source if place in self.lines else None
        if source is None or source.kind != "calculation" or source.op not in sheet.OPS[:6]:
            return []
        inputs = {(i.form, i.line) for i in source.inputs}
        found = [inputs] if place in self.engine else []
        for left, right in self.rules:
            names = {*left, *right} - {place}
            two_forms = len(left) == len(right) == 1 and left[0][0] != right[0][0]
            if inputs <= names and (left[0] == place and place not in right or two_forms and right[0] == place):
                found.append(names)
        return [{n for n in names if n in self.lines} for names in found]

    def states(self, seen, old=None):
        """``seen``: the picture of each confirmed cell when it was confirmed. ``old``: the return it was confirmed in."""
        was = old.states(seen) if old else {}
        out = {}

        def missed(place):
            """A line this one was worked from, which the person had looked at, and which is not there now."""
            near = {(i.form, i.line) for i in old.lines[place].source.inputs}.union(*old.ways(place))
            gone = [n for n in near if n in old.lines and n not in self.lines]
            return any(place in seen or was[".".join(n)] in SETTLED for n in gone)

        def state(place):
            if place not in out:
                if not (ways := self.ways(place)):
                    same = place in seen and seen[place] == self.picture(place)
                    out[place] = "checked" if same else "changed" if place in seen else "open"
                elif old and place in old.lines and missed(place):
                    out[place] = "changed"
                else:
                    out[place] = "follows" if any(all(state(n) in SETTLED for n in way) for way in ways) else "waits"
            return out[place]

        return {".".join(place): state(place) for place in {*self.lines, *self.boxes, *self.words}}


def changes(facts, rnd):
    """Other facts, one thing at a time: a box, a document, an answer, the filing status, the country, a dependent."""
    money = [(d, b) for d, paper in enumerate(facts.documents) for b, v in paper.boxes.items()
             if isinstance(v, str) and re.fullmatch(r"-?\d+\.\d\d", v)]
    answers = [k for k, v in facts.answers.items() if isinstance(v, (bool, Decimal, date))]
    while True:
        kind = rnd.choice(["box"] * 3 + ["answer", "clear", "drop"] * 2 + ["again", "payer", "status", "country", "child"])
        new = facts.model_copy(deep=True)
        if kind in ("box", "clear"):
            d, b = rnd.choice(money)
            value = new.documents[d].boxes.pop(b)
            if kind == "box":
                new.documents[d].boxes[b] = str(Decimal(value) + rnd.choice([Decimal("0.30"), 1, 10, 1000]))
        elif kind == "answer" and answers:
            key = rnd.choice(answers)
            old = new.answers[key]
            new.answers[key] = not old if isinstance(old, bool) else old + (
                timedelta(days=366) if isinstance(old, date) else 25)
        elif kind == "drop" and len(new.documents) > 1:
            new.documents.pop(rnd.randrange(len(new.documents)))
        elif kind == "again":
            new.documents.append(rnd.choice(new.documents).model_copy(update={"id": "d_00000000000000ff"}, deep=True))
        elif kind == "payer":
            rnd.choice(new.documents).payer = "Another Name"
        elif kind == "status":
            statuses = {"single", "married_filing_separately", "head_of_household"} - {facts.filing_status}
            new = new.model_copy(update={"filing_status": rnd.choice(sorted(statuses))})
        elif kind == "country" and new.residency.country:
            new.residency.country = "Canada" if new.residency.country != "Canada" else "India"
        elif kind == "child" and new.dependents:
            rnd.choice(new.dependents).us_status = False
        else:
            continue
        yield kind, new


@pytest.mark.parametrize("name", CASES)
def test_nothing_stays_checked_that_rests_on_something_else(returns, look, name):
    facts, computed = returns[name]
    packet, rnd = packet_of(facts, computed), random.Random(name)
    checks = checks_of(packet)
    old = Slow(facts, computed, checks)
    first = review(packet, checks, Review())
    assert states(first) == old.states({})
    items = sorted(named(first, "open"))
    everything = look(packet, checks)
    assert review(packet, checks, everything).stamp == []

    for turn, (kind, new) in zip(range(3), changes(facts, rnd)):
        try:
            figures = compute_return(new)
        except OutOfScope:
            continue
        other = packet_of(new, figures)
        found = checks_of(other)
        part = rnd.sample(items, len(items) // 2) if turn == 1 else items  # not everything was confirmed before
        stored = look(packet, checks, only=part) if turn == 1 else everything
        places = {tuple(n.split(".", 1)) for n in part}
        seen, slow = {p: old.picture(p) for p in places}, Slow(new, figures, found)
        was, done = states(review(packet, checks, stored)), review(other, found, stored)
        assert states(done) == slow.states(seen, old), (name, kind)
        for form, lines in done.states.items():
            for line, state in lines.items():
                before, now = old.picture((form, line)), slow.picture((form, line))
                if state.state in SETTLED and was.get(f"{form}.{line}") in SETTLED:  # the rule itself, word for word
                    assert before == now, (name, kind, form, line)
                if state.state == "changed":
                    assert state.before == before[0] and (state.changes or before[0] != now[0]), (name, kind, form, line)

        # Whatever is asked can be answered, and going back is a change like any other.
        again = named(done, "open", "changed")
        stored = look(other, found, stored)
        assert review(other, found, stored).stamp == [], (name, kind)
        seen |= {p: slow.picture(p) for p in (tuple(n.split(".", 1)) for n in again)}
        assert states(review(packet, checks, stored)) == old.states(seen, slow), (name, kind)


def test_how_much_there_is_to_look_at(returns, look):
    """No cell is lost between the states, and a person looks at less than half of them."""
    cells = items = arithmetic = follow = 0
    for name, (facts, computed) in returns.items():
        packet = packet_of(facts, computed)
        checks = checks_of(packet)
        found = states(review(packet, checks, Review()))
        assert set(found) == {f"{s.key}.{n}" for s in packet.sheets for n in s.cells}
        done = review(packet, checks, look(packet, checks))
        after = list(states(done).values())
        assert done.progress.items == after.count("checked") == list(found.values()).count("open") <= 30, name
        assert len(after) == done.progress.items + after.count("follows") and done.stamp == []
        cells, items, follow = cells + len(after), items + done.progress.items, follow + after.count("follows")
        arithmetic += sum(c.source.op in ARITHMETIC for s in packet.sheets for c in s.cells.values())
        # Only a sum of blank lines is settled before anything was looked at.
        for place in (n.split(".", 1) for n, state in found.items() if state == "follows"):
            assert packet.sheet(place[0]).cells[place[1]].value == 0, (name, place)
    assert len(returns) == 75 and items < cells * 0.45 and follow > arithmetic * 0.95, (cells, items, arithmetic, follow)


@pytest.mark.parametrize("name", ["rc06_two_children_refundable", "rc09_stock_loss_over_3000", "nw03a_china_5000_on_1042s",
                                  "rc11_itemized_salt_under_40000", "ds01_arrival"])
def test_the_engines_own_checks_prove_the_same_lines(returns, name):
    """``verify_filing``'s results in the shape packet_pdf gives them: a relation of a pack with its text, a rule of the
    engine with its line alone."""
    facts, computed = returns[name]
    if name == "ds01_arrival":  # tax withheld before the move is on the statement, and its payments are not totaled
        facts, computed = edited(facts, answers={
            **facts.answers, "taxpayer.nonresident_period_withholding": Decimal("700.00")}), None
    packet, items = packet_of(facts, computed), []
    for part in packet.sheets:
        pack = federal_pack(part.pack, 2025)
        fields = {f.line: f for f in pack.fields}
        items.append({"form_key": part.key, "pack": pack, "fields": {
            qualified_field_name(pack, fields[n]): expected_rendering(fields[n], c.value) for n, c in part.cells.items()}})
    report = verify_filing(items)
    checks = [PaperCheck(part="relations", form=form, relation=text, status=c.status)
              for c in report.relations for form, _, text in [c.relation.partition(": ")]]
    for c in report.cross_form:
        own = c.relation in federal_pack(packet.sheet(c.form_key).pack, 2025).cross_form
        lines = [] if own else re.findall(rf"\b{c.form_key}\.([\w.]*\w)", c.relation)
        checks.append(PaperCheck(part="cross_form", form=c.form_key, lines=lines, relation=c.relation if own else None,
                                 status=c.status))
    assert not any(c.status == "FAIL" for c in [*checks, *checks_of(packet)])
    assert states(review(packet, checks, Review())) == states(review(packet, checks_of(packet), Review()))


def test_every_code_is_one_of_the_list(ws):
    seen = set()
    packet = packet_of(filing.facts())
    failed = [PaperCheck(part="read_back", form="f1040", lines=["1a"], status="FAIL")]
    for call in (lambda: mark(ws, packet, failed, at("f1040.1a", "f1040.zz"), checked=True, revision=""),
                 lambda: mark(ws, packet, [], [{}], checked=True, revision=""),
                 lambda: acknowledge(ws, packet, [ByHand(code="x")], revision=""),
                 lambda: save_explanation(ws, "\u5b57 999-88-1234 " * 400, revision=""),
                 lambda: ws.review_path.write_text("{") and load_review(ws)):
        with pytest.raises(ReviewError) as caught:
            call()
        seen |= {p["code"] for p in caught.value.problems}
    assert seen == REVIEW_CODES
