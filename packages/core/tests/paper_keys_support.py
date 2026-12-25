"""What the comparers of ``data/paper_keys/`` share: a key, the cells of a packet as the person gets them on paper, and what
differs between the two.

A comparison gives ``{place: (program, key)}`` and never decides who is right. A place is '<sheet>.<line>', and None stands
for an empty cell. What a test lets pass it names in a table of its own, with the reason."""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

import hand_cases
from hand_cases import FORMS, line_key
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet_models import Address, Bank, Packet, Personal, PersonLine
from taxfill_core.packet_pdf import _detail  # private in core: a personal detail as it is written into its cell

KEYS = Path(__file__).parent / "data" / "paper_keys"
Differences = dict[str, tuple[Any, Any]]


def load(group: str) -> dict[str, dict[str, Any]]:
    """The people of 'residents' and 'nonresidents' (2025) or of '2026', by the name of their key."""
    found = {path.stem: yaml.safe_load(path.read_text(encoding="utf-8")) for path in sorted((KEYS / group).glob("pk*.yaml"))}
    assert found and all(key["id"] == name for name, key in found.items())
    return found


# ── the key ──────────────────────────────────────────────────────────────────
def personal(key: Mapping[str, Any]) -> Personal:
    """What the person types for the export."""
    def line(who: Mapping[str, str]) -> PersonLine:
        return PersonLine(first=who["first"], last=who["last"], tax_id=who.get("ssn") or "", occupation=who.get("occupation", ""))

    people = {name: line(who) for name, who in key["people"].items() if name != "dependents"}
    people |= {f"dependent_{i}": line(who) for i, who in enumerate(key["people"].get("dependents", ()), 1)}
    contact, bank = key["contact"], key.get("bank") or {}
    return Personal(
        people=people, phone=contact["phone"], email=contact["email"],
        address=Address(**{part: contact[part] for part in Address.model_fields if part in contact}),
        bank=Bank(routing=bank.get("routing", ""), account=bank.get("account", ""), kind=bank.get("type")))


def hand_case_cells(id_: str) -> tuple[dict[str, dict[str, Any]], dict[str, set[str]]]:
    """The amounts of the hand case that a paper key names, under the lines of the packs: (cells, places that stay blank).

    Some things stand there in another way. The sum of the payers on Schedule B has no cell, so its amounts are the paper
    key's; and line 21 of Schedule D and line 17(f) of Schedule NEC are printed inside ( ), so the cell takes the size alone."""
    expected = hand_cases.load(id_)["expected"]
    main = {"1040": "f1040", "1040-NR": "f1040nr"}[expected["form"]]
    parts = {main: expected["lines"], **{FORMS[name]: part for name, part in expected.items() if name in FORMS}}
    cells: dict[str, dict[str, Any]] = {}
    blank: dict[str, set[str]] = {}
    for form, lines in parts.items():
        here = cells.setdefault(form, {})
        for name, value in lines.items():
            if form == "sched_b" and name in ("1", "5"):
                continue
            if name == "box":
                here[f"short_term.box.{value.lower()}"] = True
            elif value in ("Yes", "No"):
                here[f"{name}.{value.lower()}"] = True
            elif value == "blank":
                blank.setdefault(form, set()).add(line_key(form, name))
            elif (form, line_key(form, name)) in {("sched_d", "21"), ("sched_nec", "17f")}:
                here[line_key(form, name)] = abs(value)
            else:
                here[line_key(form, name)] = value
    return cells, blank


def key_cells(key: Mapping[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, set[str]]]:
    """(what stands in the cells, what stays blank on purpose), by form: the paper key, and the amounts of its hand case. The
    two never say different things about one cell, and a cell where more than one entry is right is in neither."""
    cells, blank = hand_case_cells(key["case"]) if key.get("case") else ({}, {})
    for sheet in key["packet"]:
        here, empty = cells.setdefault(sheet["form"], {}), blank.setdefault(sheet["form"], set())
        for line, value in sheet.get("cells", {}).items():
            assert here.get(str(line), value) == value, (sheet["form"], line)
            here[str(line)] = value
        empty |= {str(line) for line in sheet.get("left_blank_on_purpose", {})}
        assert not empty & here.keys(), (sheet["form"], empty & here.keys())
        either = {str(line) for line in sheet.get("either_way") or {}}
        assert not either & (here.keys() | empty), (sheet["form"], either)
    return cells, blank


def either_way(key: Mapping[str, Any]) -> dict[str, list[Any]]:
    """{place: what may stand there} of the cells where the key takes more than one entry. None is an empty cell."""
    return {f"{sheet['form']}.{line}": [None if said == "" else said for said in entries]
            for sheet in key["packet"] for line, entries in (sheet.get("either_way") or {}).items()}


# ── the packet ───────────────────────────────────────────────────────────────
def on_paper(packet: Packet, details: Personal) -> dict[str, dict[str, Any]]:
    """Every filled cell of every sheet, with the personal details in their places, as ``packet_pdf`` fills them in."""
    joint = any("filing_status.mfj" in sheet.cells for sheet in packet.sheets)
    out = {}
    for sheet in packet.sheets:
        out[sheet.key] = {line: cell.value for line, cell in sheet.cells.items()} | {
            line: said for line, blank in sheet.blanks.items()
            if blank.field and (said := _detail(details, blank.field, line, joint))}
    return out


def for_the_pen(packet: Packet) -> dict[str, str]:
    """{place: why} of the cells that somebody has to fill by hand."""
    return {f"{sheet.key}.{line}": blank.by_hand for sheet in packet.sheets for line, blank in sheet.blanks.items()
            if blank.by_hand}


def waiting(packet: Packet) -> dict[str, str]:
    """{place: question} of the cells that wait for an answer."""
    return {f"{sheet.key}.{line}": blank.question for sheet in packet.sheets for line, blank in sheet.blanks.items()
            if blank.question}


# ── the comparison ───────────────────────────────────────────────────────────
def _said(line: str, value: Any) -> Any:
    """Social security numbers go by their digits (README); nothing else is made alike."""
    return re.sub(r"\D", "", value) if isinstance(value, str) and re.search(r"(identifying_number|ssn)$", line) else value


def compare_forms(packet: Packet, key: Mapping[str, Any]) -> Differences:
    """Which sheets go along, and in which order."""
    ours, theirs = [sheet.key for sheet in packet.sheets], [sheet["form"] for sheet in key["packet"]]
    out: Differences = {form: ("in the packet", None) for form in ours if form not in theirs}
    out |= {form: (None, "in the packet") for form in theirs if form not in ours}
    both = [form for form in ours if form in theirs], [form for form in theirs if form in ours]
    return out | ({"order": both} if both[0] != both[1] else {})


def compare_cells(packet: Packet, key: Mapping[str, Any]) -> tuple[Differences, dict[str, int]]:
    """Both ways, on the sheets that both have: a value the key does not have is a difference too, a zero as well. And how
    many cells were held against each other: with a value in the key, and blank there on purpose."""
    printed, (cells, blank), either = on_paper(packet, personal(key)), key_cells(key), either_way(key)
    out: Differences = {}
    count = {"values": 0, "equal": 0, "blank_on_purpose": 0, "blank": 0}
    for form in printed.keys() & cells.keys():
        lines = {field.line for field in federal_pack(packet.sheet(form).pack, packet.year).fields}
        more = {line for place in either for sheet, _, line in [place.partition(".")] if sheet == form}
        unknown = (cells[form].keys() | blank.get(form, set()) | more) - lines
        assert not unknown, (form, unknown)  # a name of the key that the pack does not have needs a mapping
        for line in sorted(printed[form].keys() | cells[form].keys() | blank.get(form, set()) | more):
            ours, theirs = (_said(line, side.get(line)) for side in (printed[form], cells[form]))
            right = either.get(f"{form}.{line}", [theirs])
            same = any(type(ours) is type(each) and ours == each for each in right)
            if line in cells[form]:
                count["values"] += 1
                count["equal"] += same
            elif line in blank.get(form, set()):
                count["blank_on_purpose"] += 1
                count["blank"] += same
            if not same:
                out[f"{form}.{line}"] = (ours, theirs if line not in more else right)
    return out, count


def unsettled(found: Differences, allowed: Mapping[str, tuple[Any, str]]) -> dict[str, Any]:
    """What is not as the table of a test has it, {place: (what the program says there, why that is as good as the key)}:
    a difference that it does not name, one that says something else by now, and one that is gone."""
    return {place: (found.get(place, "as in the key"), allowed.get(place, ("not in the table",))[0])
            for place in found.keys() | allowed.keys()
            if place not in found or place not in allowed or found[place][0] != allowed[place][0]}
