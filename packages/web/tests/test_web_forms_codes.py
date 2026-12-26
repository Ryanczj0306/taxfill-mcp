"""Every code the forms, the paper's questions, the export, the steps and the history can show has words on the page.

As in test_web_checkup_codes.py: the page's tests read ``frontend/tests/forms.fixture.json`` and fail on anything without a
text in both languages. Here the list is compared with the code. After a change, write it again and run ``npx vitest run``:

    python packages/web/tests/test_web_forms_codes.py --write
"""
from __future__ import annotations

import ast
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import get_args

import pytest

from taxfill_core import packet, packet_models, return_review
from taxfill_core.compute.codes import NOTE_CODES
from taxfill_core.compute.engine import law
from taxfill_core.filing_steps import STEP_CODES, STEP_VALUES
from taxfill_core.paper_questions import PAPER_QUESTIONS
from taxfill_core.read_return import federal_pack
from taxfill_web import history, packets
from taxfill_web.personal import inputs

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "forms.fixture.json"
YEARS = sorted(packet.CELL_RULES)
# What a call of the packet's builder is given that is no parameter of the code.
OWN = {"hand": {"needed", "key"}, "ask": {"person", "fits", "options"}, "statement": {"signed"}, "note": set()}
# Given as ``**`` something, or with a code in a variable, so that the search below cannot see it.
SPREAD = {"withholding_beside_25d": {"amount"}, "treaty_wages": {"article", "country", "limit"},
          **dict.fromkeys(("school", "program_director", "teaching_institution"), {"family"})}
# The amounts of these forms are in checkup.fixture.json, for both years.
NAMED = {"f1040", "f1040nr", "sched_1", "sched_1a", "sched_2", "sched_3", "sched_a", "sched_a_nr", "sched_b", "sched_d", "sched_nec",
         "sched_8812", "f8949", "f8959", "f8960", "f2441", "f8863"}


def test_the_most_social_security_tax_that_a_text_names():
    """6.2% of the year's wage base: $176,100 and $184,500 (SSA, Contribution and Benefit Base)."""
    for year, most in ((2025, "$10,918.20"), (2026, "$11,439")):
        rule = law(year).tax.employee_social_security
        assert f"${Decimal(rule.ss_wage_base) * Decimal(str(rule.rate)):,.2f}".removesuffix(".00") == most
        for language in ("en", "zh"):
            texts = (FIXTURE.parents[1] / "src/i18n" / language / "forms.ts").read_text(encoding="utf-8")
            (said,) = [line for line in texts.splitlines() if f'"about.sched_3.11.{year}"' in line]
            assert most in said


def params(kind: str, known: set[str]) -> dict[str, list[str]]:
    """The parameters a code can come with: those of every place in packet.py that says it."""
    found: dict[str, set[str]] = {code: set(SPREAD.get(code, ())) for code in known}
    for call in ast.walk(ast.parse(Path(packet.__file__).read_text(encoding="utf-8"))):
        if isinstance(call, ast.Call) and getattr(call.func, "attr", "") == kind and call.args:
            code = getattr(call.args[0], "value", None)
            if code in found:
                found[code] |= {k.arg for k in call.keywords if k.arg} - OWN[kind]
    return {code: sorted(found[code]) for code in sorted(known)}


def lines(form: str, year: int) -> dict[str, list[str]]:
    """``cells``: what can be filled and looked at. ``pen``: what is named as a place to write by hand."""
    ways = {line: {rule.how for rule in rules} for line, rules in packet.cell_rules(year, form).items()}
    money = [] if form in NAMED else [field.line for field in federal_pack(form, year).fields if field.type == "money"]
    return {"cells": [*(line for line, how in ways.items() if how & {"calculator", "facts", "question", "scope"}), *money],
            "pen": [line for line, how in ways.items() if "by_hand" in how]}


def personal() -> set[str]:
    """The names of the details that somebody types only for the paper."""
    rules = [rule for year in YEARS for form in packet.CELL_RULES[year] for of in packet.cell_rules(year, form).values() for rule in of]
    whose = [f"dependent_1{rule.what}" if rule.what.startswith(".") else rule.what for rule in rules if rule.how == "personal"]
    return {"home_address", "spouse_address", *(name for what in whose for name in inputs(what))}


def codes() -> dict:
    asked = params("ask", set(PAPER_QUESTIONS))
    return {
        "forms": {str(year): {form: lines(form, year) for form in packet.CELL_RULES[year]} for year in YEARS},
        "personal": sorted(personal()),
        "paper_questions": [
            {"id": q.id, "control": q.control, "options": list(q.options), "optional": q.optional,
             "params": ["year", *asked[q.id]], "columns": [
                {"id": c.id, "control": c.control, "options": list(c.options), "optional": c.optional} for c in q.columns]}
            for q in PAPER_QUESTIONS.values()],
        "reasons": [packet._NEW_STATUS, packet._NO_TREATY, *packet._REASONS.values()],  # to pick from for Form 1040-X, Part II
        "by_hand": params("hand", set(packet.BY_HAND_CODES)),
        "statements": params("statement", set(packet.STATEMENT_CODES)),
        "packet_notes": params("note", set(packet.PACKET_NOTES)) | {
            "first_year_choice_late": sorted(STEP_CODES["first_year_choice_late"])},  # a step that the forms say as well
        "scope": sorted(packet.SCOPE_FACTS),
        "calculator_notes": sorted(NOTE_CODES - packet.ON_PAPER),  # they have words already: area ``note``
        "stamp": list(packet_models.STAMP_REASONS),
        "checks": {name: list(get_args(packet_models.PaperCheck.model_fields[name].annotation)) for name in ("part", "status")},
        "sources": list(get_args(packet_models.CellSource.model_fields["kind"].annotation)),
        "states": list(get_args(return_review.CellState.model_fields["state"].annotation)),
        "steps": {code: list(names) for code, names in STEP_CODES.items()},
        "step_values": {name: list(values) for name, values in STEP_VALUES.items()},
        "events": {code: list(names) for code, names in history.EVENT_CODES.items()},
        "amounts": list(history.AMOUNTS),
        # What a request of these pages can be refused with, besides the errors of every page.
        "errors": sorted({*packets.PAPER_ERRORS, *return_review.REVIEW_CODES - {"invalid"}, "nothing_to_export", "goal_not_available",
                          "question_not_available", "sheet_not_found", "too_busy", "year_not_supported"}),
    }


def test_the_frontend_fixture_lists_every_code():
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
    now = json.loads(json.dumps(codes()))
    changed = [name for name in now if saved.get(name) != now[name]]
    assert not changed and saved.keys() == now.keys(), f"write the fixture again (see the top of this file): {changed}"


def test_the_searches_above_still_find_something():
    found = codes()
    assert found["by_hand"]["signature"] == ["page", "people"] and found["by_hand"]["withholding_beside_25d"] == ["amount"]
    assert found["by_hand"]["paper_question"] == ["questions"] and found["by_hand"]["schedule_eic"] == ["sequence"]
    assert found["statements"]["treaty_wages"] == ["article", "country", "limit"] and found["statements"]["explanation"] == []
    assert found["packet_notes"]["treaty_residence_differs"] == ["residence", "treaty"]
    asked = {q["id"]: q for q in found["paper_questions"]}
    assert asked["other_citizenships"]["params"] == ["year", "country"] and len(asked["last_return"]["columns"]) > 1
    last, now = found["forms"]["2025"], found["forms"]["2026"]
    assert "25a" not in last["f1040"]["cells"] and "digital_assets.no" in last["f1040"]["cells"]
    assert "a" in last["sched_oi"]["cells"] and last["f8843"]["pen"] == ["3b"]
    assert "4a.i" in now["sched_1a"]["cells"] and "8.yes" in now["sched_3a"]["cells"] and "sched_3a" not in last
    assert "f1040x" in last and "f1040x" not in now  # nothing of 2026 was sent that could be corrected
    assert {"taxpayer.tax_id", "address.zip", "bank.account"} <= set(found["personal"])
    assert found["states"][0] == "open" and set(found["events"]) >= {"made", "sent", "paid", "exported"}


if __name__ == "__main__" and "--write" in sys.argv:
    FIXTURE.write_text(json.dumps(codes(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
