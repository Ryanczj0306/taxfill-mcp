"""The engine's readings, questions and comparison as JSON for the page: codes, ids, decimal strings and citations.

Nothing is decided here. Money becomes a decimal string, a citation a title and an address, and what the page has to sort
or fold gets a flag. No sentence of the engine is passed on, with one exception: the explanation of an amendment draft,
which goes onto an official form in English."""
from __future__ import annotations

import functools
from collections.abc import Container, Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core.checkup import (
    TOTAL_NOTES,
    UNABLE_CODES,
    AmendmentDraft,
    Checkup,
    CheckupFacts,
    LineDiff,
    Reason,
    ReturnTotals,
    Totals,
    Unable,
)
from taxfill_core.compute.models import STATUS_OF_BOX, ComputedReturn, Note, Problem, Ref, Source
from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.filed_return import ADJUSTED_LINES, FiledRecord, SavedReturn, from_reading, to_confirm
from taxfill_core.form_1040x import Form1040XResult
from taxfill_core.form_1040x_nr import AmendNRResult
from taxfill_core.knowledge import Citation
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import BLOCKING_CODES, COUNT_LINES, KEY_LINES, MAIN_FORMS, FiledReturn
from taxfill_core.return_answers import FILING_STATUS, ReturnQuestion, ReturnQuestions
from taxfill_web.countries import code_of
from taxfill_web.errors import ApiError
from taxfill_web.questions import BY_KEY

SUMMARY_CODES = ("differences_found", "already_changed", "none_found", "not_finished")
FICA_SUMMARY_CODES = ("found", "possible", "none_found", "not_checked")
CHECKED_CODES = ("form", "documents", "arithmetic", "lines", "fica")
PLACES = ("questionnaire", "documents")

# Every reason the reader refuses a file, as an error of this app. The reason itself goes along as ``params.reason``.
READER_ERRORS: dict[str, str] = {
    "file_missing": "pdf_not_readable", "not_a_pdf": "pdf_not_readable", "damaged": "pdf_not_readable",
    "too_complex": "pdf_not_readable", "too_much_memory": "pdf_not_readable", "reader_failed": "pdf_not_readable",
    "needs_adobe": "pdf_not_readable", "draft": "pdf_not_readable", "layout_unknown": "pdf_not_readable",
    "not_a_return": "pdf_not_readable", "empty_form": "pdf_not_readable",
    "encrypted": "pdf_encrypted",
    "too_big": "pdf_too_large", "too_many_pages": "pdf_too_large",
    "scanned": "pdf_no_text",
    "too_slow": "reader_timeout",
    "year_not_supported": "wrong_year", "other_year": "wrong_year",
    "transcript": "form_not_supported", "amended_return": "form_not_supported", "form_not_supported": "form_not_supported",
    "two_returns": "two_returns",
    "blank_needed": "blank_needed",
}
# These come from typed lines, never from a file.
TYPED_REASONS = frozenset({"unknown_form", "unknown_line", "not_an_amount", "amount_too_large", "unknown_filing_status",
                           "nothing_entered"})
assert set(READER_ERRORS) == BLOCKING_CODES - TYPED_REASONS

# The params that are amounts, wherever the engine names them.
_MONEY = frozenset({"expected", "amount", "limit", "paid", "refund", "short_term", "long_term"})


# ── small pieces ─────────────────────────────────────────────────────────────
def money(amount: int | Decimal | None) -> str | None:
    return None if amount is None else f"{amount:.2f}"


def _day(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _params(params: Mapping[str, Any]) -> dict[str, Any]:
    return {k: money(v) if k in _MONEY and isinstance(v, (int, Decimal)) else v for k, v in params.items()}


def _said(found: Note | Problem | Reason | Unable | Any) -> dict[str, Any]:
    return {"code": found.code, "params": _params(found.params)}


def problem(found: Problem) -> dict[str, Any]:
    return {**_said(found), "kind": found.kind}


def _cited(citations: Iterable[Citation]) -> list[dict[str, str]]:
    return [{"title": c.source, "url": c.url} for c in citations]


def _refs(refs: Iterable[Ref]) -> list[dict[str, str]]:
    return [r.model_dump(exclude_none=True) for r in refs]


def _source(source: Source | None) -> dict[str, Any] | None:
    return None if source is None else {
        "kind": source.kind, "op": source.op, "inputs": _refs(source.inputs), "citations": _cited(source.citations)}


# ── the filed return ─────────────────────────────────────────────────────────
def _key_line(form: str) -> list[dict[str, Any]]:
    return [{"form": form, "line": k.line, "label": k.label, "first": k.first} for k in KEY_LINES[form]]


def key_lines() -> dict[str, list[dict[str, Any]]]:
    """What to ask for when a return is typed: by main form, and by form key for each schedule."""
    return {**{name: _key_line(form) for form, name in MAIN_FORMS.items()},
            **{form: _key_line(form) for form, rows in KEY_LINES.items() if form not in MAIN_FORMS and rows}}


def count_lines() -> dict[str, list[str]]:
    """The boxes among the money lines that hold a number of children or steps, shown without a dollar sign."""
    return {form: sorted(lines) for form, lines in COUNT_LINES.items()}


@functools.lru_cache(maxsize=1)
def filing_statuses() -> dict[str, list[str]]:
    """The filing statuses each main form prints a box for."""
    boxes = {name: {f.line for f in federal_pack(form, RETURN_YEARS[-1]).fields} for form, name in MAIN_FORMS.items()}
    return {name: [long for short, long in STATUS_OF_BOX.items()
                   if {f"filing_status.{short}", f"filing_status.{long}"} & lines] for name, lines in boxes.items()}


def _lines(saved: SavedReturn) -> dict[str, Any]:
    return {**saved.model_dump(mode="json"), "to_confirm": [{"form": f, "line": n} for f, n in to_confirm(saved)]}


def filed(record: FiledRecord) -> dict[str, Any]:
    return {"revision": record.revision, "filed": None if record.filed is None else _lines(record.filed),
            "history": record.history.model_dump(mode="json"), "key_lines": key_lines(), "count_lines": count_lines(),
            "adjusted_lines": list(ADJUSTED_LINES), "filing_statuses": filing_statuses()}


def preview(read: FiledReturn) -> dict[str, Any]:
    """What a file says, saved nowhere; or the refusal. ``confirmed`` is empty: only the person can say it."""
    if not read.ok:
        found = next(p for p in read.problems if p.blocking)
        code = READER_ERRORS[found.code]
        raise ApiError(413 if found.code == "too_big" else 422, code, reason=found.code, **found.params)
    return {**_lines(from_reading(read)), "year": read.year,
            "notices": [{"code": p.code, "params": p.params} for p in read.problems]}


# ── the questions ────────────────────────────────────────────────────────────
def _question(q: ReturnQuestion) -> dict[str, Any]:
    out = q.model_dump(mode="json", exclude={"treaty", "year", "problem", "note"})
    for name in ("year", "problem", "note"):
        if getattr(q, name) is not None:
            out[name] = getattr(q, name)
    if q.treaty is not None:
        out["treaty"] = {"country": code_of(q.treaty.country), "citations": _cited([q.treaty.citation])}
    return out


def _elsewhere(problems: Iterable[Problem], here: Container[str]) -> list[dict[str, Any]]:
    """What only the questionnaire or the documents can settle, once each, with where to go. ``here``: the questions that
    are asked on the page itself, by their keys."""
    out: list[dict[str, Any]] = []

    def add(**entry: Any) -> None:
        if entry not in out:
            out.append(entry)

    for p in problems:
        if p.kind == "out_of_scope":
            continue
        params = p.params
        asked = params.get("questions") or ([params["question"]] if "question" in params else [])
        for question in asked:
            person = params.get("person", "taxpayer")
            if f"{person}.{question}" in here:
                continue
            if person.startswith("dependent_"):  # a fact of the list of dependents
                question, person = "dependents", "taxpayer"
            found = BY_KEY.get(f"{person}.{question}")
            if found is not None:
                add(place="questionnaire", code=p.code, step=found.step, question=question, person=person,
                    **({"year": params["year"]} if "year" in params else {}))
        about = {k: params[k] for k in ("document_id", "document_kind", "owner", "box", "boxes") if k in params}
        if p.code == "document_damaged":
            about = {"document_id": params["id"]}
        elif p.code == "same_document_entered_twice":
            about = {"documents": params["documents"]}
        if about:
            add(place="documents", code=p.code, **about)
    return out


def questions(found: ReturnQuestions) -> dict[str, Any]:
    return {"revision": found.revision, "questions": [_question(q) for q in found.questions],
            "elsewhere": _elsewhere(found.problems, {q.key for q in found.questions}),
            "problems": [problem(p) for p in found.problems]}


# ── the comparison ───────────────────────────────────────────────────────────
def _totals(t: ReturnTotals | None) -> dict[str, Any] | None:
    return None if t is None else {
        **{name: money(getattr(t, name)) for name in ("total_tax", "total_payments", "overpaid", "applied", "owed", "penalty")},
        "outcome": {"kind": t.outcome.kind, "amount": money(t.outcome.amount)}}


def _computed(done: ComputedReturn | None) -> dict[str, Any] | None:
    return None if done is None else {
        "form": done.form, "filing_status": done.filing_status,
        "outcome": {"kind": done.outcome.kind, "amount": money(done.outcome.amount)},
        "forms": {form: [{"line": name, "amount": money(line.amount), "source": _source(line.source)}
                         for name, line in lines.items()] for form, lines in done.forms.items()},
        "notes": [_said(n) for n in done.notes]}


def _diff(d: LineDiff) -> dict[str, Any]:
    return {
        "form": d.form, "line": d.line, "as_filed": money(d.as_filed), "recomputed": money(d.recomputed),
        "difference": money(d.difference), "root": any(r.code != "follows" for r in d.reasons),
        "reasons": [{**_said(r), "caused_by": _refs(r.caused_by)} for r in d.reasons], "source": _source(d.source),
        "confirm": d.confirm}


def _fica(result: Checkup) -> dict[str, Any]:
    fica = result.fica
    return {
        "findings": [{
            "document_id": f.document_id, "code": f.code, "params": _params(f.params),
            "exempt": [{"start": _day(p.start), "end": _day(p.end), "status": p.name} for p in f.exempt],
            **{name: money(getattr(f, name)) for name in (
                "social_security", "medicare", "additional_medicare", "repaid", "amount", "at_most")},
            "conditions": f.conditions} for f in fica.findings],
        "amount": money(fica.amount), "route": fica.route, "citations": _cited(fica.citations)}


_COMPARED = ("matches", "return_lower", "return_higher")
_FORM_JUDGED = ("same_form", "other_form", "dual_status_statement")


def _checked(result: Checkup, given: FiledReturn) -> list[dict[str, Any]]:
    """What was really looked at, for the sentence that nothing was found in it."""
    out: list[dict[str, Any]] = []
    if result.form_check.code in _FORM_JUDGED:
        out.append({"code": "form"})
    compared = [c.check for c in result.document_checks if c.code in _COMPARED]
    if compared:
        out.append({"code": "documents", "checks": compared})
    if result.arithmetic_checked:
        out.append({"code": "arithmetic", "count": result.arithmetic_checked})
    if result.computed is not None and result.computed.form == given.form:
        count = sum(len(form.lines) for key, form in given.forms.items() if key in result.computed.forms)
        if count:
            out.append({"code": "lines", "count": count})
    if _fica_summary(result) in ("found", "none_found"):
        out.append({"code": "fica"})
    return out


def _fica_summary(result: Checkup) -> str:
    codes = [f.code for f in result.fica.findings]
    if any(f.code == "withheld_while_exempt" and f.amount for f in result.fica.findings):
        return "found"
    if {"split_needed", "split_over_boxes", "document_box_missing"} & set(codes):
        return "possible"
    return "none_found" if codes else "not_checked"


# A form, a copy or a document nobody has looked at: the return as a whole was not compared.
_PARTS_LEFT = frozenset({"form_not_given", "form_not_recomputed", "several_copies", "documents_incomplete"})
assert _PARTS_LEFT <= UNABLE_CODES


def _summary(result: Checkup, checked: list[dict[str, Any]], waiting: bool) -> str:
    """``none_found`` only when the whole return was worked again, line by line, and ends on the same amount. ``waiting``:
    a line could not be read or is not confirmed. ``already_changed``: what differs is the return as first sent, and its
    totals after the change of the IRS or the person are the recomputed ones."""
    if result.form_check.code == "other_form" or "other_filing_status" in result.form_check.conditions or result.totals.difference:
        return "differences_found"
    if (any(c.code in ("return_lower", "return_higher") for c in result.document_checks)
            or result.arithmetic or result.line_diffs):
        settled = any(n.code.startswith("already_") for n in result.totals.notes)
        return "already_changed" if settled else "differences_found"
    whole = any(c["code"] == "lines" for c in checked) and result.totals.code == "no_difference"
    left = waiting or any(u.code in _PARTS_LEFT for u in result.unable)
    return "none_found" if whole and not left else "not_finished"


def checkup(result: Checkup, saved: SavedReturn | None, given: FiledReturn, facts: CheckupFacts) -> dict[str, Any]:
    """``CheckupView``. ``given`` is what was compared: ``saved`` without the lines nobody confirmed."""
    if result.residency is None and (result.computed or result.line_diffs or result.totals.recomputed):
        raise RuntimeError("figures without a settled residency")  # ADR-0003; the engine gives none
    check, totals, waiting = result.form_check, result.totals, to_confirm(saved) if saved is not None else []
    checked = _checked(result, given)
    unread = [] if saved is None else [
        {"form": f, "line": n} for f, rows in saved.lines.items() for n, line in rows.items() if line.state == "unread"]
    diffs = sorted((_diff(d) for d in result.line_diffs), key=lambda d: not d["root"])
    return {
        "year": result.year,
        "summary": {"income_tax": _summary(result, checked, bool(waiting or unread)), "fica": _fica_summary(result)},
        "checked": checked,
        "filed": None if saved is None else {"form": saved.form, "filing_status": saved.filing_status},
        "to_confirm": [{"form": f, "line": n} for f, n in waiting],
        "unread": unread,
        "residency": None if result.residency is None else {
            "status": result.residency.status, "starting_date": _day(result.residency.starting_date),
            "first_year_choice": facts.first_year_choice},
        "documents": [{"id": d.id, "kind": d.kind, "payer": d.payer, "owner": d.owner} for d in facts.documents],
        "form_check": {
            "code": check.code, "filed": check.filed, "expected": check.expected, "residency": check.residency,
            "conditions": check.conditions, "filed_status": check.filed_status, "expected_status": check.expected_status,
            "statement": check.statement, "test_met_on": _day(check.test_met_on),
            "problems": [problem(p) for p in check.problems], "citations": _cited(check.citations)},
        "document_checks": [{
            "check": c.check, "code": c.code, "params": _params(c.params), "lines": _refs(c.lines), "boxes": _refs(c.boxes),
            "not_entered": _refs(c.not_entered), "as_filed": money(c.as_filed), "documents": money(c.documents),
            "difference": money(c.difference), "hints": [_said(h) for h in c.hints], "confirm": c.confirm,
            "citations": _cited(c.citations)} for c in result.document_checks],
        "totals": {
            "federal_only": totals.federal_only, "as_filed": _totals(totals.as_filed), "assumed_blank": totals.assumed_blank,
            "irs_adjusted": _totals(totals.irs_adjusted), "recomputed": _totals(totals.recomputed),
            "paid": money(totals.paid), "refund_received": money(totals.refund_received),
            "difference": money(totals.difference), "code": totals.code, "still_open": money(totals.still_open),
            "direction": totals.direction,
            "notes": [_said(n) for n in totals.notes], "citations": _cited(totals.citations)},
        "line_diffs": diffs,
        "arithmetic": [{"form": a.form, "line": a.line, "as_filed": money(a.as_filed), "expected": money(a.expected),
                        "relation": a.relation, "confirm": a.confirm} for a in result.arithmetic],
        "fica": _fica(result),
        "deadlines": [{"code": d.code, "date": _day(d.date), "passed": d.passed, "params": _params(d.params),
                       "amount_limit": money(d.amount_limit), "citations": _cited(d.citations)} for d in result.deadlines],
        "unable": [_said(u) for u in result.unable],
        "problems": [problem(p) for p in result.problems],
        "computed": _computed(result.computed),
        "count_lines": count_lines(),
    }


# ── an amendment draft ───────────────────────────────────────────────────────
_DRAFT_NOTES = frozenset({"claim_time_passed", "claim_limited", "refund_not_arrived"})
assert _DRAFT_NOTES <= TOTAL_NOTES


def amendment(draft: AmendmentDraft, totals: Totals) -> dict[str, Any]:
    """``AmendmentView``. The op's advice to whoever drives it (``confirm``, ``work``) is not for the page. ``notes``: what
    the figures of the draft do not know, the time to claim and a refund that has not come."""
    found, result = draft.result, None
    if isinstance(found, Form1040XResult):
        rows = {"16": sum(found.line_16.values()), "17": found.total_payments, "18": found.original_overpayment,
                "19": found.line_19, "20": found.amount_owed, "21": found.overpaid, "22": found.refund,
                "23": found.applied_to_estimated_tax}
        result = {
            "columns": [{"line": c.line, "label": c.label, "original": money(c.original), "net_change": money(c.net_change),
                         "correct": money(c.correct)} for c in found.columns],
            "lines": [{"line": n, "amount": money(a)} for n, a in rows.items()],
        }
    elif isinstance(found, AmendNRResult):
        corrected, settled = found.printable_corrected, found.review_only["reconciliation"]
        result = {
            "corrected": {"form": corrected.form, "lines": [
                {"line": n, "amount": money(a)} for n, a in corrected.independent.items()]},
            "comparison": [{"role": r["role"], "original": money(r["original"]), "corrected": money(r["corrected"]),
                            "change": money(r["change"])} for r in found.review_only["comparison"]],
            "settlement": {k: money(v) for k, v in settled.items() if k != "work"},
        }
    if result is not None:
        result |= {"bottom_line": money(found.bottom_line), "explanation": found.explanation_points,
                   "citations": _cited(found.citations)}
    return {"op": draft.op, "form": draft.form, "switch": draft.switch, "missing": [_said(m) for m in draft.missing],
            "direction": totals.direction, "notes": [_said(n) for n in totals.notes if n.code in _DRAFT_NOTES], "result": result}


__all__ = ["CHECKED_CODES", "FICA_SUMMARY_CODES", "FILING_STATUS", "PLACES", "READER_ERRORS", "SUMMARY_CODES", "amendment",
           "checkup", "count_lines", "filed", "key_lines", "money", "preview", "problem", "questions"]
