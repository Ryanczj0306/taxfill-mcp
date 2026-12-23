"""Every code, question, step and line the checkup can show has words on the page.

As in test_web_text_codes.py, but for what comes from the engine: the page's tests read
``frontend/tests/checkup.fixture.json`` and fail on anything without a text in both languages, and on a text that uses a
parameter its code does not always send. Here the list is compared with the engine. After a change, write it again and
run ``npm test``:

    python packages/web/tests/test_web_checkup_codes.py --write
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path
from typing import get_args

import pytest

import taxfill_core
from taxfill_core import checkup, filed_return, form_1040x, form_1040x_nr, read_return, return_answers
from taxfill_core.compute import codes as compute_codes
from taxfill_core.compute import nonresident, sheet
from taxfill_core.compute.engine import all_questions
from taxfill_core.compute.questions import ITEMIZED, OTHER_ITEMS
from taxfill_core.discovery import load_form_pack
from taxfill_web import checkup_view

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "checkup.fixture.json"
CORE = Path(taxfill_core.__file__).parent
YEAR = 2025
# What can be read, and two forms the calculator fills that are not read back.
FORMS = (*read_return.READABLE_FORMS, "f2441", "f8863")
# Amounts, and the numbers a form prints that are no amounts of money: rates, shares and counts.
OTHER_LINES = {"f2441": ("8",), "f8863": ("6", "17")}
# Codes built from a variable, so that the search below cannot see their parameters.
FROM_VARIABLES = {
    "facts_contradict": ["places"],  # {questions} or {document_id, boxes}: the page writes either as {places}
    "possible_duplicate_document": ["documents"], "same_document_entered_twice": ["documents"],
    "document_missing": ["document_kind", "owner"], "document_not_entered": ["document_kind", "owner"],
    "residency_not_covered": ["residency"], "question_unknown": ["person", "question"], "one_document_left_out": ["documents"], "one_document_twice": ["documents"],
    "documents_differ": ["boxes", "documents"], "not_taxed_here": ["boxes", "documents"],
    "belongs_on_form": ["boxes", "documents", "form", "lines"],
    "schedule_not_on_return": ["about", "boxes", "documents", "form", "line", "questions"],
}
# Where an area's codes are said, and by what. The checks of checkup.py say theirs with ``say`` or a model.
SAID_IN = {
    "problem": (("compute/**/*.py",), {"add", "say", "refuse", "_out", "_missing", "Problem"}),
    "note": (("compute/**/*.py",), {"note", "Note"}),
    "read": (("read_return.py",), {"_problem", "_Refused"}),
    "doccheck": (("checkup.py",), {"DocumentCheck"}),
    "fica": (("checkup.py",), {"FicaFinding"}),
    "deadline": (("checkup.py",), {"add"}),
}


def _constants(node: ast.AST | None) -> set[str]:
    if isinstance(node, ast.IfExp):
        return _constants(node.body) | _constants(node.orelse)
    return {node.value} if isinstance(node, ast.Constant) and isinstance(node.value, str) else set()


def params(area: str, known: set[str]) -> dict[str, list[str]]:
    """The parameters each code always comes with: those of every place that says it."""
    files, callers = SAID_IN.get(area, (("checkup.py",), {"say", "Reason", "Hint"}))
    found: dict[str, set[str]] = {}
    for path in (p for name in files for p in sorted(CORE.glob(name))):
        for call in (n for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Call)):
            name = getattr(call.func, "id", getattr(call.func, "attr", ""))
            if name not in callers:
                continue
            words = {k.arg: k.value for k in call.keywords if k.arg}
            said = set().union(*(_constants(a) for a in (*call.args, words.get("code")))) & known
            given = words.get("params")
            if isinstance(given, ast.Dict):  # a model, with its parameters in one dict
                sent = set().union(*(_constants(k) for k in given.keys if k))
            else:
                sent = set(words) - {"code", "kind", "params", *(("cites", "limit") if area == "deadline" else ())}
                sent = set() if name[0].isupper() else sent
            for code in said:
                found[code] = found[code] & sent if code in found else sent
    return {code: sorted(found.get(code, set()) | set(FROM_VARIABLES.get(code, ()))) for code in sorted(known)}


def _literals(model: type, field: str) -> set[str]:
    """The codes of a field that is one of them or None."""
    return {code for option in get_args(model.model_fields[field].annotation) for code in get_args(option)}


def codes() -> dict:
    kinds = {
        "problem": compute_codes.PROBLEM_CODES | checkup.CHECKUP_PROBLEMS, "note": compute_codes.NOTE_CODES,
        "formcheck": checkup.FORM_CODES, "formcheck.condition": checkup.FORM_CONDITIONS,
        "doccheck": checkup.DOCUMENT_CODES, "dochint": checkup.DOCUMENT_HINTS,
        "diff": checkup.REASON_CODES - checkup.DOCUMENT_HINTS,  # a hint among the reasons has the words of a hint
        "fica": checkup.FICA_CODES, "fica.condition": checkup.FICA_CONDITIONS, "fica.route": {*checkup.FICA_ROUTE, *checkup.FICA_REPAID},
        "deadline": checkup.DEADLINE_CODES, "total": checkup.TOTAL_CODES, "total.note": checkup.TOTAL_NOTES, "unable": checkup.UNABLE_CODES,
        "amend": checkup.AMENDMENT_CODES, "read": read_return.BLOCKING_CODES | read_return.NOTICE_CODES,
    }
    return {
        "codes": {area: params(area, set(names)) for area, names in kinds.items()},
        "steps": list(sheet.OPS),
        "questions": [{"id": q.id, "control": q.control, "options": list(q.options), "stored": q.stored}
                      for q in sorted(all_questions().values(), key=lambda q: q.id)],
        "other_items": list(OTHER_ITEMS),
        "itemized": list(ITEMIZED),
        "treaty_income": [name for name, field in nonresident.InvestmentIncome.model_fields.items()
                          if field.annotation is nonresident.Rate],
        "key_lines": {form: [k.line for k in lines] for form, lines in read_return.KEY_LINES.items()},
        "lines": {form: [*(f.line for f in load_form_pack(form, YEAR, "federal").fields if f.type == "money"),
                         *OTHER_LINES.get(form, ())] for form in FORMS} | {
            "f1040x": [*form_1040x._COLUMN_LINES, *(str(n) for n in range(16, 24))]},
        "forms": [*FORMS, "f1040x"],
        # What a request of these pages can be refused with, besides the errors of every page.
        "errors": sorted({*checkup_view.READER_ERRORS.values(), "blank_unavailable", "too_busy", *filed_return.FILED_CODES - {"invalid"},
                          *return_answers.ANSWER_CODES, "document_damaged"}),
        "summary": list(checkup_view.SUMMARY_CODES),
        "fica_summary": list(checkup_view.FICA_SUMMARY_CODES),
        "checked": list(checkup_view.CHECKED_CODES),
        "places": list(checkup_view.PLACES),
        "question_notes": sorted(_literals(return_answers.ReturnQuestion, "note")),
        "about": sorted(checkup._ABOUT.values()),          # what a schedule that was not with the return is for
        "oi_items": list(nonresident.OI_OPEN),
        "roles": [role for role, *_ in form_1040x_nr._ROLES],
        "settlement": re.findall(r'"(\w+)": ', re.search(
            r"reconciliation = \{(.*?)\"work\"", (CORE / "form_1040x_nr.py").read_text(encoding="utf-8"), re.S)[1]),
    }


def test_the_frontend_fixture_lists_every_code():
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
    now = json.loads(json.dumps(codes()))
    changed = [name for name in now if saved.get(name) != now[name]]
    assert not changed and saved.keys() == now.keys(), f"write the fixture again (see the top of this file): {changed}"


def test_the_searches_above_still_find_something():
    found = codes()["codes"]
    assert found["problem"]["box_not_covered"] == ["box", "document_id", "document_kind"]
    assert found["problem"]["treaty_rate_not_covered"] == ["income"]
    assert found["problem"]["question_open"] == ["person", "question"]  # year only for some questions
    assert found["note"]["dual_status_statement_withholding"] == ["amount"]
    assert found["diff"]["not_carried"] == ["expected", "form", "line"]
    assert found["diff"]["schedule_not_on_return"] == ["about", "boxes", "documents", "form", "line", "questions"]
    assert found["total.note"]["bill_includes_refund"] == ["refund"] and found["fica"]["split_needed"] == ["periods"]
    assert found["unable"]["filed_just_after_due"] == ["due", "filed_on"]
    assert found["unable"]["income_code_not_compared"] == ["document_id", "income_code"]
    assert found["read"]["page_missing"] == ["form", "page"]
    assert {"net_payments_kept", "further_refund"} <= set(codes()["settlement"])
    assert codes()["question_notes"] == ["joint_return_needs_choice", "joint_return_not_open"]


if __name__ == "__main__" and "--write" in sys.argv:
    FIXTURE.write_text(json.dumps(codes(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
