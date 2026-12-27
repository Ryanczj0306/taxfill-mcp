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
from taxfill_core.compute.engine import all_questions, scopes
from taxfill_core.compute.lines import LINES
from taxfill_core.compute.questions import ITEMIZED, OTHER_ITEMS
from taxfill_core.compute.years import RETURN_YEARS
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
    "projected_from_paystub": ["documents", "pay_days"], "newer_paystub_exists": ["documents", "pay_days"],
    "document_missing": ["document_kind", "owner"], "document_not_entered": ["document_kind", "owner"],
    # About one sale of shares: compute/employer_stock.py adds the document in one place for all of them.
    **{code: ["document_id"] for code in (
        "share_paper_not_clear", "share_cost_not_shown", "share_source_not_covered", "small_company_shares_not_covered",
        "section_83b_copy_needed", "option_kind_not_clear", "lot_with_a_loss_in_a_total", "share_lots_apart", "share_pay_not_on_w2",
        "share_costs_disagree", "share_pay_from_abroad_not_covered", "loss_replaced_in_ira_not_covered", "wash_sale_chain_not_covered",
        "other_shares_day_outside", "last_year_loss_in_some_shares")},
    **dict.fromkeys(("share_loss_rests_on_answer", "share_pay_rests_on_answer"), ["amount", "document_id", "first", "last"]),
    "share_cost_as_printed": ["added", "cost", "documents", "pay", "printed"],
    "wash_sale_not_on_return": ["amount", "documents", "printed"],
    "residency_not_covered": ["residency"], "question_unknown": ["person", "question"], "one_document_left_out": ["documents"], "one_document_twice": ["documents"],
    "documents_differ": ["boxes", "documents"], "not_taxed_here": ["boxes", "documents"],
    "belongs_on_form": ["boxes", "documents", "form", "lines"],
    "schedule_not_on_return": ["about", "boxes", "documents", "form", "line", "questions"],
    "line_left_out": ["about", "boxes", "documents", "form", "line", "questions"],
    **dict.fromkeys(("child_credit_lower", "child_credit_higher", "additional_child_credit_differs"),
                    ["children", "expected", "on_return", "persons", "used"]),
    **dict.fromkeys(("voluntary_plan_not_deducted", "flat_local_tax_not_deducted", "wa_cares_not_deducted", "new_york_insurance_not_deducted"),
                    ["amount", "box", "document_id"]),
    **dict.fromkeys(("wa_cares_deducted", "new_york_insurance_deducted"), ["amount", "boxes", "documents"]),
    "not_state_tax": ["amount", "boxes", "documents", "kinds"],
    **dict.fromkeys(("foreign_accounts_may_be_missing", "foreign_interest_looks_low", "foreign_interest_looks_high", "deposit_may_count_twice"), ["questions"]),
    **dict.fromkeys(("form_8938_due", "form_8938_under_limits", "form_8938_year_end_missing"), ["limit_any_day", "limit_year_end"]),
    "treaty_not_claimed": ["questions"], "fbar_not_decided": ["questions"], "work_visa": ["statuses"],
    "payment_interest_unknown": ["amount"],  # those of the note about the same payment
    "days_in_a_row": ["days", "needed"], "days_to_year_end": ["days", "needed", "window"],
}
# Where an area's codes are said, and by what. The checks of checkup.py say theirs with ``say`` or a model.
SAID_IN = {
    "problem": (("compute/**/*.py",), {"add", "say", "refuse", "lack", "_out", "_missing", "Problem"}),
    "note": (("compute/**/*.py",), {"note", "Note"}),
    "read": (("read_return.py",), {"_problem", "_Refused"}),
    "doccheck": (("checkup.py",), {"DocumentCheck"}),
    "fica": (("checkup.py",), {"FicaFinding"}),
    "deadline": (("checkup.py",), {"add"}), "deadline.later": ((), set()),
    # Lists of bare codes. A reason can have the name of one of them, and parameters.
    "formcheck.condition": ((), set()), "formcheck.choice_closed": ((), set()), "fica.condition": ((), set()),
    "not_compared": ((), set()),
}
# The parameters that are neither an amount nor a word.
NUMBERS = {"came", "children", "count", "days", "limit_mb", "needed", "others", "page", "people", "percent", "rate", "shares", "sold", "usual", "window", "year"}
WORDS = {
    "accounts", "at_least", "average", "counted", "country", "currency", "deposits", "foreign", "foreign_left", "not_counted", "provisional", "said", "short", "since", "word",
    "about", "answered", "because", "box", "boxes", "by", "check", "counted_from", "date", "day", "document_id", "document_kind", "documents", "due", "extended", "filed", "filed_on", "first",
    "filing_status", "form", "forms", "half", "income_code", "item", "items", "kind", "kinds", "last", "last_day", "line", "lines", "names", "op", "other", "owner", "pages",
    "paid_on", "pay_days", "periods", "person", "persons", "places", "question", "questions", "reasons", "relation", "residency", "seems", "statuses", "time", "until", "w2_code", "which", "why"}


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
                sent = set(words) - {"code", "kind", "params", *(("cites", "last", "limit", "on") if area == "deadline" else ())}
                sent = set() if name[0].isupper() else sent
            for code in said:
                found[code] = found[code] & sent if code in found else sent
    return {code: sorted(found.get(code, set()) | set(FROM_VARIABLES.get(code, ()))) for code in sorted(known)}


def _literals(model: type, field: str) -> set[str]:
    """The codes of a field that is one of them or None."""
    return {code for option in get_args(model.model_fields[field].annotation) for code in get_args(option)}


def _lines(form: str, year: int) -> list[str]:
    return [*(f.line for f in load_form_pack(form, year, "federal").fields if f.type == "money"), *OTHER_LINES.get(form, ())]


def codes() -> dict:
    kinds = {
        "problem": compute_codes.PROBLEM_CODES | checkup.CHECKUP_PROBLEMS, "note": compute_codes.NOTE_CODES,
        "formcheck": checkup.FORM_CODES, "formcheck.condition": checkup.FORM_CONDITIONS, "formcheck.choice_closed": checkup.CHOICE_CLOSED,
        "doccheck": checkup.DOCUMENT_CODES, "dochint": checkup.DOCUMENT_HINTS,
        "diff": checkup.REASON_CODES - checkup.DOCUMENT_HINTS,  # a hint among the reasons has the words of a hint
        "fica": checkup.FICA_CODES, "fica.condition": checkup.FICA_CONDITIONS, "fica.route": {*checkup.FICA_ROUTE, *checkup.FICA_REPAID},
        "fica.not_checked": checkup.FICA_NOT_CHECKED,
        "deadline": checkup.DEADLINE_CODES, "deadline.later": checkup.LATER_CODES,
        "total": checkup.TOTAL_CODES, "total.note": checkup.TOTAL_NOTES,
        "total.connection": checkup.CONNECTION_CODES, "not_compared": checkup.NOT_COMPARED_CODES, "unable": checkup.UNABLE_CODES,
        "amend": checkup.AMENDMENT_CODES, "read": read_return.BLOCKING_CODES | read_return.NOTICE_CODES,
    }
    return {
        "codes": {**{area: params(area, set(names)) for area, names in kinds.items()},
                  "next": {code: sorted(sent) for code, sent in checkup_view.NEXT_CODES.items()}},
        "steps": list(sheet.OPS),
        "questions": [{"id": q.id, "control": checkup_view.control_of(q.id, q.control), "options": list(q.options), "stored": q.stored}
                      for q in sorted(all_questions().values(), key=lambda q: q.id)],
        "other_items": list(OTHER_ITEMS),
        "itemized": list(ITEMIZED),
        "treaty_income": [name for name, field in nonresident.InvestmentIncome.model_fields.items()
                          if field.annotation is nonresident.Rate],
        "key_lines": {form: [k.line for k in lines] for form, lines in read_return.KEY_LINES.items()},
        "lines": {form: _lines(form, YEAR) for form in FORMS} | {
            "f1040x": [*form_1040x._COLUMN_LINES, *(str(n) for n in range(16, 24))]},
        "lines_2026": {form: _lines(form, 2026) for form in (*FORMS, "sched_3a")},
        "moved": {form: {name: row for name, row in rows.items() if None not in row} for form, rows in LINES.items()},
        "forms": [*FORMS, "f1040x", "sched_3a"],
        # What a request of these pages can be refused with, besides the errors of every page.
        "errors": sorted({*checkup_view.READER_ERRORS.values(), "blank_unavailable", "too_busy", *filed_return.FILED_CODES - {"invalid"},
                          *return_answers.ANSWER_CODES, "document_damaged"}),
        "summary": list(checkup_view.SUMMARY_CODES),
        "fica_summary": list(checkup_view.FICA_SUMMARY_CODES),
        "checked": list(checkup_view.CHECKED_CODES),
        "places": list(checkup_view.PLACES),
        "question_notes": sorted(_literals(return_answers.ReturnQuestion, "note")),
        # What a schedule that was not with the return is for, or what pay exempt by a treaty leaves open.
        "about": sorted({*checkup._ABOUT.values(), *(name for path in CORE.glob("compute/**/*.py") for name in re.findall(
            r'about="(\w+)"', path.read_text(encoding="utf-8")))}),
        "oi_items": list(nonresident.OI_OPEN),
        # The forms a return is worked out from, and for which years: the page says their boxes by the numbers on the paper.
        "documents": sorted({kind for scope in scopes() for kind in scope.documents}),
        "years": list(RETURN_YEARS),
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
    assert found["diff"]["child_credit_lower"] == [
        "child_amount", "children", "cut", "expected", "limit", "on_return", "other_amount", "others", "persons", "used"]
    assert found["total.note"]["bill_includes_refund"] == ["refund"] and found["fica"]["split_needed"] == ["periods"]
    assert found["total.note"]["payment_may_hold_interest"] == found["total.note"]["extension_payment_added"] == ["amount"]
    assert found["total.connection"]["refund_less"] == ["amount", "refund"] and found["total.connection"]["nothing_moves"] == []
    assert found["total.connection"]["lowers_what_is_owed"] == ["after", "before"]
    assert (found["next"]["pay_balance"], found["next"]["enter_trips"], found["next"]["keep_papers"]) == (["amount"], ["year"], [])
    assert found["formcheck.condition"]["education_credit_not_open"] == [] != found["diff"]["education_credit_not_open"]
    assert found["diff"]["treaty_rate_not_claimed"] == ["answered", "kind", "percent", "usual"]
    assert found["next"]["answer_irs"] == found["total.connection"]["irs_bill_not_owed"] == ["amount", "bill"]
    assert found["fica.not_checked"]["work_visa"] == ["statuses"] and found["amend"]["payment_interest_unknown"] == ["amount"]
    assert found["unable"]["filed_just_after_due"] == ["due", "filed_on"]
    assert found["unable"]["income_code_not_compared"] == ["document_id", "income_code"]
    assert found["read"]["page_missing"] == ["form", "page"]
    assert {"net_payments_kept", "further_refund"} <= set(codes()["settlement"])
    assert codes()["question_notes"] == [
        "for_the_comparison", "head_of_household_not_open", "joint_return_needs_choice", "joint_return_not_open", "joint_return_safe_day_over",
        "joint_return_too_late",
        "used_on_return"]
    assert {"earned_income_credit", "student_loan_interest"} <= set(codes()["about"])


def test_every_parameter_is_an_amount_a_number_or_a_word():
    """A new name has to be put somewhere: an amount that is not among the view's would stand on the page as a bare number."""
    money = checkup_view._MONEY
    sent = {name for by in codes()["codes"].values() for names in by.values() for name in names}
    assert sorted(sent - money - NUMBERS - WORDS) == [] == sorted((money | NUMBERS | WORDS) - sent)
    assert not money & (NUMBERS | WORDS)


if __name__ == "__main__" and "--write" in sys.argv:
    FIXTURE.write_text(json.dumps(codes(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
