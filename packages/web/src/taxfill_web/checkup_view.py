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

from taxfill_core import share_pages
from taxfill_core.checkup import (
    AMENDMENT_CODES,
    TOTAL_NOTES,
    UNABLE_CODES,
    AmendmentDraft,
    Checkup,
    CheckupFacts,
    DueDays,
    LineDiff,
    Period,
    Reason,
    ReturnTotals,
    Totals,
    Unable,
    interest_abroad_in_doubt,
)
from taxfill_core.compute.codes import REFUSED_FOR
from taxfill_core.compute.engine import money as box_money
from taxfill_core.compute.joint_choice import COUNTRY
from taxfill_core.compute.lines import count_lines as counted
from taxfill_core.compute.models import STATUS_OF_BOX, ComputedReturn, FactDocument, Note, Problem, Ref, Source
from taxfill_core.compute.questions import ITEMIZED
from taxfill_core.compute.shared import read_day
from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.filed_return import ADJUSTED_LINES, FiledRecord, SavedReturn, from_reading, to_confirm
from taxfill_core.form_1040x import Form1040XResult
from taxfill_core.form_1040x_nr import AmendNRResult
from taxfill_core.knowledge import Citation
from taxfill_core.line_boxes import federal_pack
from taxfill_core.filing_steps import fbar_time
from taxfill_core.foreign_papers import DEPOSIT, KINDS
from taxfill_core.packet import ON_PAPER, reason_given, spouse_died_in
from taxfill_core.read_return import BLOCKING_CODES, COUNT_LINES, KEY_LINES, MAIN_FORMS, FiledReturn
from taxfill_core.return_answers import FILING_STATUS, ReturnQuestion, ReturnQuestions
from taxfill_core.schemas.profile import Profile
from taxfill_core.statescope import state_scope
from taxfill_web.countries import COUNTRIES, code_of
from taxfill_web.errors import ApiError
from taxfill_web.questions import BY_KEY

SUMMARY_CODES = ("differences_found", "already_changed", "balance_unpaid", "none_found", "not_finished")
FICA_SUMMARY_CODES = ("found", "possible", "none_found", "not_checked")
CHECKED_CODES = ("form", "documents", "arithmetic", "lines", "fica")
PLACES = ("questionnaire", "documents")
# What a person can do now, in this order, and the params of each.
NEXT_CODES: dict[str, tuple[str, ...]] = {
    "enter_return": (),             # nothing of the filed return is there
    "answer_irs": ("bill", "amount"),   # a letter of the IRS asks for ``bill``, and ``amount`` of it is not owed by the new figures
    "answer_questions": (),         # an open answer keeps the figures away, or could change them
    "settle_treaty": (),            # whether to claim a treaty is open, or not known, and it would change something
    "check_residency": (),          # another main form is expected: the visas and the days alone decide it
    "enter_trips": ("year",),       # a number of days does not tell the day that the First-Year Choice had to wait for
    "confirm_lines": (),            # lines of the filed return that do not count yet, or that the comparison needs
    "add_history": (),              # what happened after the return was sent, and what is open depends on it
    "check_scholarship": ("amount",),   # it was above the tuition, and the return shows no taxable part
    "check_extension_payment": ("on_return", "expected"),   # paid with Form 4868, by the return and by the answers
    "check_payments": ("amount",),  # so much more was paid than the return asks for
    "check_repayment": (),          # an employer gave back more than was withheld, by the entries
    "check_entries": (),            # a difference, or an entry that does not fit the others
    "read_draft": (),
    "pay_balance": ("amount",),
    "wait_for_refund": ("amount",),
    "ask_employer": (),             # Social Security and Medicare tax: held back without need, or not held back at all
    "fica_claim": (),               # the same amount from the IRS, once the employer was asked
    "ask_professional": (),         # what TaxFill does not work out for this person
    "file_fbar": ("time",),         # accounts abroad above $10,000: a duty of its own, so nothing pushes it off the list
    "check_fbar": (),               # the same while nobody has said how much they held
    "keep_papers": (),              # nothing to do: always alone
}
MOST_STEPS = 4
_OF_THEIR_OWN = ("file_fbar", "check_fbar")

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

# The params that are amounts, wherever the engine names them. ``income`` and ``expected`` can be words too.
_MONEY = frozenset({
    "expected", "amount", "limit", "paid", "refund", "short_term", "long_term", "owed", "before", "after", "old", "full", "income",
    "exemption", "threshold", "over", "cut", "lowest", "standard", "itemized", "each", "on_return", "child_amount", "other_amount", "used",
    "bill", "state_tax", "wages", "state_wages", "added", "adjusted", "cost", "pay", "price", "printed", "room", "value", "worked",
    "dollars", "taken_off", "at_most", "total", "highest", "year_end", "limit_year_end", "limit_any_day", "interest", "listed"})


_OF_THE_LIST = frozenset({"birth_date", "has_ssn", "us_status", "relationship"})  # what the list of dependents asks itself


# ── small pieces ─────────────────────────────────────────────────────────────
def money(amount: int | Decimal | None) -> str | None:
    return None if amount is None else f"{amount:.2f}"


def _day(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _params(params: Mapping[str, Any]) -> dict[str, Any]:
    out = {k: money(v) if k in _MONEY and isinstance(v, (int, Decimal)) else v for k, v in params.items()}
    return {**out, "country": code_of(out["country"]) or out["country"]} if isinstance(out.get("country"), str) else out


def _said(found: Note | Problem | Reason | Unable | Any) -> dict[str, Any]:
    return {"code": found.code, "params": _params(found.params)}


def document_name(d: FactDocument) -> dict[str, Any]:
    """What a sentence calls a paper. A broker sends one Form 1099-B for many sales, so each of them says which one it is."""
    sale = {} if d.kind != "1099-B" else {
        "what": " ".join(str(d.boxes.get("1a") or "").split()) or None,
        **{name: day if (day := read_day(d.boxes.get(box))) and day[0].isdigit() else None for name, box in (("came", "1b"), ("gone", "1c"))},
        "price": money(box_money(d, "1d"))}
    return {"id": d.id, "kind": d.kind, "payer": d.payer, "owner": d.owner, **({"sale": sale} if sale else {}),
            **({"until": read_day(d.boxes.get("last_day"))} if d.kind == DEPOSIT else {}),
            **({"country": d.boxes.get("country")} if d.kind in KINDS else {})}


def problem(found: Problem) -> dict[str, Any]:
    because = _because(found) if found.kind == "out_of_scope" or found.code in REFUSED_FOR else []
    return {**_said(found), "kind": found.kind, **({"because": because} if because else {})}


def _because(found: Problem) -> list[dict[str, Any]]:
    """The answers and the documents that TaxFill has no rule for, with where to look at them again."""
    params, person = found.params, found.params.get("person", "taxpayer")
    asked = [f"{person}.{q}" for q in params.get("questions") or ([params["question"]] if "question" in params else [])]
    if not asked and (key := REFUSED_FOR.get(found.code)):
        if params.get("item") in ITEMIZED:  # of the deductions, and not of the list of other things
            key = "taxpayer.itemized_amounts"
        asked = [key if "." in key else f"{person}.{key}"]
    return [_place(*key.split(".")) for key in asked] + (
        [{"place": "documents", "document_id": params["document_id"]}] if "document_id" in params else [])


def _place(person: str, question: str) -> dict[str, Any]:
    """Where a question is asked: in the questionnaire, or on the page with the calculator's own."""
    if person.startswith("dependent_") and question in _OF_THE_LIST:
        question, person = "dependents", "taxpayer"
    found = BY_KEY.get(f"{person}.{question}")
    return {"place": "questions" if found is None else "questionnaire", "question": question, "person": person,
            **({} if found is None else {"step": found.step})}


def _cited(citations: Iterable[Citation]) -> list[dict[str, str]]:
    return [{"title": c.source, "url": c.url} for c in citations]


def _refs(refs: Iterable[Ref]) -> list[dict[str, str]]:
    return [r.model_dump(exclude_none=True) for r in refs]


def _source(source: Source | None) -> dict[str, Any] | None:
    return None if source is None else {
        "kind": source.kind, "op": source.op, "inputs": _refs(source.inputs), "citations": _cited(source.citations)}


# ── the filed return ─────────────────────────────────────────────────────────
def _key_line(form: str, likely: Container[tuple[str, str]]) -> list[dict[str, Any]]:
    return [{"form": form, "line": k.line, "label": k.label, "first": k.first or (form, k.line) in likely} for k in KEY_LINES[form]]


def key_lines(likely: Container[tuple[str, str]] = ()) -> dict[str, list[dict[str, Any]]]:
    """What to ask for when a return is typed: by main form, and by form key for each schedule. First come the lines every
    return has and those that this person's facts make ``likely`` (compute_return.likely_lines)."""
    return {**{name: _key_line(form, likely) for form, name in MAIN_FORMS.items()},
            **{form: _key_line(form, likely) for form, rows in KEY_LINES.items() if form not in MAIN_FORMS and rows}}


def count_lines(year: int) -> dict[str, list[str]]:
    """The boxes among the money lines that hold a number of children or steps, shown without a dollar sign."""
    return {form: sorted(counted(form, year)) for form in COUNT_LINES}


@functools.lru_cache(maxsize=1)
def filing_statuses() -> dict[str, list[str]]:
    """The filing statuses each main form prints a box for."""
    boxes = {name: {f.line for f in federal_pack(form, RETURN_YEARS[-1]).fields} for form, name in MAIN_FORMS.items()}
    return {name: [long for short, long in STATUS_OF_BOX.items()
                   if {f"filing_status.{short}", f"filing_status.{long}"} & lines] for name, lines in boxes.items()}


def _lines(saved: SavedReturn) -> dict[str, Any]:
    return {**saved.model_dump(mode="json"), "to_confirm": [{"form": f, "line": n} for f, n in to_confirm(saved)]}


def filed(record: FiledRecord, year: int, days: DueDays, likely: Container[tuple[str, str]] = ()) -> dict[str, Any]:
    """``due`` to ``due_extended``: which questions about more time the day of sending raises."""
    return {"revision": record.revision, "filed": None if record.filed is None else _lines(record.filed),
            "history": record.history.model_dump(mode="json"), "key_lines": key_lines(likely), "count_lines": count_lines(year),
            "adjusted_lines": list(ADJUSTED_LINES), "filing_statuses": filing_statuses(),
            "due": _day(days.due), "due_abroad": _day(days.abroad), "due_abroad_sure": days.abroad_sure,
            "due_extended": _day(days.extended)}


def preview(read: FiledReturn) -> dict[str, Any]:
    """What a file says, saved nowhere; or the refusal. ``confirmed`` is empty: only the person can say it."""
    if not read.ok:
        found = next(p for p in read.problems if p.blocking)
        code = READER_ERRORS[found.code]
        raise ApiError(413 if found.code == "too_big" else 422, code, reason=found.code, **found.params)
    return {**_lines(from_reading(read)), "year": read.year,
            "notices": [{"code": p.code, "params": p.params} for p in read.problems]}


# ── the questions ────────────────────────────────────────────────────────────
def control_of(id_: str, control: str) -> str:
    """Core takes the name of a country in words. The page has a list, and sends and gets its code."""
    return "country" if id_ == COUNTRY else control


def from_code(id_: str, value: Any) -> Any:
    """The way back, for core. What is no code goes through as it is."""
    return COUNTRIES.get(value, value) if id_ == COUNTRY and isinstance(value, str) else value


def _question(q: ReturnQuestion) -> dict[str, Any]:
    named = ("year", "problem", "note", "variant", "amount", "first", "last")
    out = q.model_dump(mode="json", exclude={"treaty", *named})
    for name in named:
        if getattr(q, name) is not None:
            out[name] = getattr(q, name)
    if q.id == COUNTRY:
        out |= {"control": control_of(q.id, q.control), "value": code_of(q.value) if q.value else None}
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
def _return_totals(t: ReturnTotals | None) -> dict[str, Any] | None:
    return None if t is None else {
        **{name: money(getattr(t, name)) for name in ("total_tax", "total_payments", "overpaid", "applied", "owed", "penalty")},
        "outcome": {"kind": t.outcome.kind, "amount": money(t.outcome.amount)}}


def _totals(t: Totals) -> dict[str, Any]:
    """The same on the page of the results and on that of the draft."""
    return {
        "federal_only": t.federal_only, "assumed_blank": t.assumed_blank,
        **{name: _return_totals(getattr(t, name)) for name in ("as_filed", "irs_adjusted", "recomputed")},
        **{name: money(getattr(t, name)) for name in (
            "paid", "interest", "refund_received", "refund_offset", "difference", "still_open")},
        "code": t.code, "direction": t.direction, "connection": [_said(h) for h in t.connection],
        "notes": [_said(n) for n in t.notes], "citations": _cited(t.citations)}


def _with_treaty(result: Checkup) -> dict[str, Any] | None:
    """The amounts with a treaty claim that nobody has decided on, where they are others than without it."""
    claim = result.with_treaty
    return None if claim is None or claim.recomputed == result.totals.recomputed else {
        "questions": claim.questions, "recomputed": _return_totals(claim.recomputed), "difference": money(claim.difference),
        "code": claim.code, "still_open": money(claim.still_open)}


def _computed(done: ComputedReturn | None) -> dict[str, Any] | None:
    return None if done is None else {
        "form": done.form, "filing_status": done.filing_status,
        "outcome": {"kind": done.outcome.kind, "amount": money(done.outcome.amount)},
        "forms": {form: [{"line": name, "amount": money(line.amount), "source": _source(line.source)}
                         for name, line in lines.items()] for form, lines in done.forms.items()},
        "notes": [_said(n) for n in done.notes if n.code not in ON_PAPER or n.code == "form_8938_due"]}  # the forms have the others


def _diff(d: LineDiff) -> dict[str, Any]:
    return {
        "form": d.form, "line": d.line, "as_filed": money(d.as_filed), "recomputed": money(d.recomputed),
        "difference": money(d.difference), "root": any(r.code != "follows" for r in d.reasons),
        "reasons": [{**_said(r), "caused_by": _refs(r.caused_by)} for r in d.reasons], "source": _source(d.source),
        "confirm": d.confirm}


def _held(periods: Iterable[Period]) -> list[dict[str, Any]]:
    return [{"start": _day(p.start), "end": _day(p.end), "status": p.name} for p in periods]


def _fica(result: Checkup) -> dict[str, Any]:
    fica = result.fica
    return {
        "code": fica.code, "params": _params(fica.params),
        "findings": [{
            "document_id": f.document_id, "code": f.code, "params": _params(f.params), "exempt": _held(f.exempt), "due": _held(f.due),
            **{name: money(getattr(f, name)) for name in (
                "social_security", "medicare", "additional_medicare", "withheld", "repaid", "amount", "at_most")},
            "conditions": f.conditions} for f in fica.findings],
        **{name: money(getattr(fica, name)) for name in ("withheld", "repaid", "amount")},
        "route": fica.route, "citations": _cited(fica.citations)}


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
        count = sum(len(form.lines) for key, form in given.forms.items() if key in result.computed.forms) - len(result.not_compared)
        if count > 0:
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


def _claim_alone(result: Checkup) -> bool:
    """The return uses a treaty claim that the person is asked about and has not decided on, and by what is known nothing
    else differs."""
    if not any(n.code == "treaty_not_claimed" for n in (result.computed.notes if result.computed else ())):
        return False
    if result.with_treaty is not None:
        return bool(result.line_diffs) and result.with_treaty.fits
    causes = [r for d in result.line_diffs for r in d.reasons if r.code not in ("follows", "rounding")]
    return bool(causes) and all(r.params.get("answered") is False for r in causes)


def _summary(result: Checkup, checked: list[dict[str, Any]], waiting: bool) -> str:
    """``none_found`` only when the whole return was worked again, line by line, and ends on the same amount. ``waiting``:
    a line could not be read or is not confirmed. ``already_changed``: what differs is the return as first sent, and its
    totals after the change of the IRS or the person are the recomputed ones. ``balance_unpaid``: either of these two, and
    tax is still to be paid, which is then the first thing to say. ``not_finished`` too while the open answer about a treaty
    that the return uses alone makes the difference."""
    unpaid = (result.totals.still_open or 0) < 0
    if _claim_alone(result):
        return "not_finished"
    if result.form_check.code == "other_form" or "other_filing_status" in result.form_check.conditions or result.totals.difference:
        return "differences_found"
    if (any(c.code in ("return_lower", "return_higher") for c in result.document_checks)
            or result.arithmetic or result.line_diffs):
        settled = any(n.code.startswith("already_") for n in result.totals.notes)
        return "differences_found" if not settled else "balance_unpaid" if unpaid else "already_changed"
    whole = any(c["code"] == "lines" for c in checked) and result.totals.code == "no_difference"
    left = waiting or any(u.code in _PARTS_LEFT for u in result.unable)
    return "not_finished" if left or not whole else "balance_unpaid" if unpaid else "none_found"


# What the person can still enter, by the page that takes it.
_LINES_OPEN = frozenset({"totals_not_read", "filing_status_unknown", "due_date_depends_on_wages"})
_LINES_BESIDE = frozenset({"form_not_given", "document_line_not_read"})  # these change no amount here, and hold nothing back
_HISTORY_OPEN = frozenset({
    "filed_date_unknown", "filed_date_impossible", "extension_unknown", "abroad_unknown", "disaster_unknown",
    "first_year_choice_may_be_late", "payment_with_return_unknown", "refund_received_unknown",
    "refund_difference_unexplained", "refund_offset_unclear", "payment_date_impossible", "adjusted_figures_missing",
    "later_changes_unknown", "spouse_return_unknown"})
_INTEREST_OPEN = frozenset({"payment_may_hold_interest", "interest_not_answered"})
# Of what a draft misses: lines, which its own page settles, the history, and what rules it out for good.
_DRAFT_LINES = frozenset({"line_not_given", "line_not_confirmed", "original_arithmetic"})
_DRAFT_HISTORY = frozenset({
    "amended_before_unknown", "irs_change_unknown", "adjusted_columns_missing", "spouse_return_unknown", "payment_with_return_unknown",
    "refund_received_unknown", "refund_difference_unexplained", "refund_offset_unclear", "payment_interest_unknown",
    "abroad_before_unknown", "interest_in_full_unknown", "form_8938_unknown"})
_NO_DRAFT = frozenset({
    "return_not_covered", "dual_status_not_covered", "adjusted_return_not_covered", "joint_to_separate_not_covered",
    "joint_return_not_open", "applied_overpayment_over", "spouse_return_left_out", "engine_refused",
    "abroad_before_not_covered", "form_8938_left_out"})
assert _LINES_OPEN | _LINES_BESIDE | _HISTORY_OPEN <= UNABLE_CODES and _INTEREST_OPEN <= TOTAL_NOTES
assert _DRAFT_LINES | _DRAFT_HISTORY | _NO_DRAFT <= AMENDMENT_CODES


def _questions_open(result: Checkup, facts: CheckupFacts) -> bool:
    """An answer is missing without which there is no figure, or whether the return made the First-Year Choice."""
    if result.computed is None:
        open_ = [p for p in (*result.problems, *facts.problems) if p.code != "joint_statement_unknown"]  # that is history
        return bool(open_) and not any(p.kind == "out_of_scope" for p in open_)
    return "first_year_choice_not_recorded" in result.form_check.conditions and facts.first_year_choice is None


def _treaty_open(result: Checkup) -> list[str]:
    """The treaty questions without an answer, "I don't know" among them, where a claim would change something: the outcome,
    or a line on which the return makes this claim. A claim that takes more answers first may change it."""
    asked = [key for n in (result.computed.notes if result.computed else ()) if n.code == "treaty_not_claimed"
             for key in n.params["questions"]]
    used = any(r.params.get("answered") is False for d in result.line_diffs for r in d.reasons)
    return asked if used or result.with_treaty is None or result.with_treaty.recomputed != result.totals.recomputed else []


def _next(result: Checkup, record: FiledRecord, facts: CheckupFacts, draft: AmendmentDraft, summary: str,
          lines_wait: bool, today: date | None = None) -> list[dict[str, Any]]:
    """What the person can do now: the first few of ``NEXT_CODES``. What an open question or line would still change is not
    offered yet, but for a payment while a treaty claim is open: something may be due either way. A schedule that was not
    entered shows where a difference starts and changes no amount, so it holds nothing back. ``draft`` says whether there can
    be one, and what it misses."""
    totals, check, unable = result.totals, result.form_check, {u.code: u.params for u in result.unable}
    notes, blocked = {n.code: n.params for n in totals.notes}, {m.code: m.params for m in draft.missing}
    of_computed = {n.code for n in result.computed.notes} if result.computed is not None else set()
    findings, repaid = result.fica.findings, record.history.fica_repaid
    of_fica, still_open, awaited = {f.code for f in findings}, totals.still_open, notes.get("refund_not_arrived", {}).get("amount", 0)
    # A difference that is one reading of the instructions alone is nothing to look for in the papers, or to amend.
    entered, wrong = record.filed is not None, summary == "differences_found" and "only_a_reading" not in notes
    asked, choice_open = _questions_open(result, facts), "first_year_choice_day_unknown" in check.conditions
    treaty, said_unknown = _treaty_open(result), facts.facts.unknown if facts.facts is not None else ()
    # The return as it was sent has the new figures, and only the change of the IRS has not: the letter is answered, or the
    # money goes back. An amended return would be for money to claim alone.
    sent, new = ((t.total_tax, t.total_payments) if t is not None else None for t in (totals.as_filed, totals.recomputed))
    amend = wrong and not (record.history.irs_changed and record.history.amended_before is False
                           and sent is not None and sent == new and (still_open or 0) <= 0)
    lines = entered and (lines_wait or bool(unable.keys() & _LINES_OPEN))
    beside = unable.keys() & _LINES_BESIDE or any(r.code == "schedule_not_given" for d in result.line_diffs for r in d.reasons)
    history = entered and (
        bool(unable.keys() & _HISTORY_OPEN or notes.keys() & _INTEREST_OPEN or of_fica & {"split_needed", "split_over_boxes"})
        or any(p.code == "joint_statement_unknown" for p in result.problems) or (choice_open and record.history.filed_on is None)
        or (amend and bool(blocked.keys() & _DRAFT_HISTORY)))
    settled = entered and not (asked or choice_open or lines)
    left_over = (still_open or 0) - awaited if totals.difference == 0 else 0
    if any(code.startswith("already_") for code in notes):  # the change itself brings it, but for what was paid too much since
        since = sum(p.amount - (p.interest or 0) for p in record.history.facts().payments or () if p.kind == "after_filing")
        coming = max(0, left_over - since)
        awaited, left_over = awaited + coming, left_over - coming
    bill = next((h.params for h in totals.connection if h.code == "irs_bill_not_owed"), None)
    differs = blocked.get("extension_payment_differs") if wrong else None
    too_much = any("repaid_more_than_withheld" in f.conditions for f in findings)
    claims = [f for f in findings if f.amount]
    in_time = not any(d.code == "fica_claim" and d.passed for d in result.deadlines)
    too_late = "claim_time_passed" in notes
    owed = (still_open or 0) < 0
    if _claim_alone(result):  # only what is due with the claim as well
        owed = owed and result.with_treaty is not None and (result.with_treaty.still_open or 0) < 0
    steps: dict[str, dict[str, Any] | bool] = {
        "enter_return": not entered,
        "answer_irs": bill,
        "answer_questions": asked,
        "settle_treaty": entered and bool(treaty),
        "check_residency": check.code == "other_form" and not asked,
        "enter_trips": choice_open and check.test_met_on is None and {"year": result.year + 1},
        "confirm_lines": lines or entered and bool(beside),
        "add_history": history,
        "check_scholarship": "scholarship_above_tuition" in unable and {"amount": unable["scholarship_above_tuition"]["amount"]},
        "check_extension_payment": differs,
        "check_payments": left_over > 0 and {"amount": left_over},
        "check_repayment": too_much,
        "check_entries": wrong or "bill_not_explained" in notes or "document_box_missing" in of_fica,
        "read_draft": amend and settled and not too_late and all(key in said_unknown for key in treaty) and (
            draft.result is not None or blocked.keys() <= _DRAFT_LINES),
        "pay_balance": settled and owed and {"amount": -(still_open or 0)},
        "wait_for_refund": awaited > 0 and {"amount": awaited},
        "ask_employer": "nothing_withheld_while_due" in of_fica or in_time and any(f.document_id not in repaid for f in claims),
        "fica_claim": in_time and any(f.document_id in repaid for f in claims),
        # With an open claim the step about it names them already.
        "ask_professional": (result.computed is None and any(p.kind == "out_of_scope" for p in (*result.problems, *check.problems))
                             or wrong and settled and bool(
                                 blocked.keys() & _NO_DRAFT or "treaty_claim_left_out" in blocked and not treaty)
                             or too_late or "first_year_choice_late" in unable),
        "file_fbar": "fbar_due" in of_computed and {"time": fbar_time(result.year, today or date.today())},
        "check_fbar": "fbar_not_decided" in of_computed,
    }
    out = [{"code": code, "params": _params(found if isinstance(found, dict) else {})}
           for code in NEXT_CODES if (found := steps.get(code))]
    apart = [step for step in out if step["code"] in _OF_THEIR_OWN]
    rest = [step for step in out if step not in apart]
    # A part that nobody could compare, and nothing to enter: the person can still look at it.
    alone = "keep_papers" if summary in ("none_found", "already_changed") or "only_a_reading" in notes else "check_entries"
    return rest[:MOST_STEPS - len(apart)] + apart or [{"code": alone, "params": {}}]


def checkup(result: Checkup, record: FiledRecord, given: FiledReturn, facts: CheckupFacts, draft: AmendmentDraft,
            today: date | None = None) -> dict[str, Any]:
    """``CheckupView``. ``given`` is what was compared: the return in ``record`` without the lines nobody confirmed."""
    if result.residency is None and (result.computed or result.line_diffs or result.totals.recomputed):
        raise RuntimeError("figures without a settled residency")  # ADR-0003; the engine gives none
    saved = record.filed
    check, waiting = result.form_check, to_confirm(saved) if saved is not None else []
    checked = _checked(result, given)
    unread = [] if saved is None else [
        {"form": f, "line": n} for f, rows in saved.lines.items() for n, line in rows.items() if line.state == "unread"]
    diffs = sorted((_diff(d) for d in result.line_diffs), key=lambda d: not d["root"])
    summary = _summary(result, checked, bool(waiting or unread))
    return {
        "year": result.year,
        "summary": {"income_tax": summary, "fica": _fica_summary(result)},
        "next": _next(result, record, facts, draft, summary, bool(waiting or unread), today),
        "checked": checked,
        "filed": None if saved is None else {"form": saved.form, "filing_status": saved.filing_status},
        "to_confirm": [{"form": f, "line": n} for f, n in waiting],
        "unread": unread,
        "residency": None if result.residency is None else {
            "status": result.residency.status, "starting_date": _day(result.residency.starting_date),
            "first_year_choice": facts.first_year_choice},
        "documents": [document_name(d) for d in facts.documents],
        "form_check": {
            "code": check.code, "filed": check.filed, "expected": check.expected, "residency": check.residency,
            "conditions": check.conditions, "filed_status": check.filed_status, "expected_status": check.expected_status,
            "status_answers": check.status_answers, "statement": check.statement, "test_met_on": _day(check.test_met_on),
            "choice_closed": None if check.choice_closed is None else _said(check.choice_closed),
            "joint_choice_until": _day(check.joint_choice_until), "joint_reasons": check.joint_reasons,
            "by_choice": check.by_choice, "education_credit": money(check.education_credit),
            "problems": [problem(p) for p in check.problems], "citations": _cited(check.citations)},
        "document_checks": [{
            "check": c.check, "code": c.code, "params": _params(c.params), "lines": _refs(c.lines), "boxes": _refs(c.boxes),
            "not_entered": _refs(c.not_entered), "as_filed": money(c.as_filed), "documents": money(c.documents),
            "difference": money(c.difference), "hints": [_said(h) for h in c.hints], "confirm": c.confirm,
            "citations": _cited(c.citations)} for c in result.document_checks],
        "totals": _totals(result.totals),
        "with_treaty": _with_treaty(result),
        "line_diffs": diffs,
        "interest_abroad_in_doubt": interest_abroad_in_doubt(result),
        "other_rate": result.other_rate,
        "not_compared": [{"form": n.form, "line": n.line, "code": n.code} for n in result.not_compared],
        "arithmetic": [{"form": a.form, "line": a.line, "as_filed": money(a.as_filed), "expected": money(a.expected),
                        "relation": a.relation, "confirm": a.confirm} for a in result.arithmetic],
        "fica": _fica(result),
        "deadlines": [{"code": d.code, "date": _day(d.date), "passed": d.passed, "unsure": d.unsure,
                       "later": [{"why": x.why, "until": _day(x.until)} for x in d.later], "params": _params(d.params),
                       "amount_limit": money(d.amount_limit), "citations": _cited(d.citations)} for d in result.deadlines],
        "unable": [_said(u) for u in result.unable],
        "problems": [problem(p) for p in result.problems],
        "computed": _computed(result.computed),
        "count_lines": count_lines(result.year),
    }


# ── an amendment draft ───────────────────────────────────────────────────────
_DRAFT_NOTES = frozenset({"claim_time_passed", "claim_limited", "claim_may_be_late", "refund_not_arrived", "extension_payment_added",
                          "extension_payment_counted_once"})
# What is still open about the figures that the draft is made from.
_DRAFT_OPEN = ("first_year_choice_not_recorded", "first_year_choice_day_unknown")
# What goes in front of Form 1040-X when it supports a change, of the papers that are computed here.
_PAPERS = ("W-2", "1042-S")
# Forms without an amount of their own that belong to a Form 1040-NR, by the note that says so.
_BESIDE_1040NR = {"schedule_oi_open": "sched_oi", "form_8843_goes_with_it": "f8843"}
assert _DRAFT_NOTES <= TOTAL_NOTES


def _goes_with(draft: AmendmentDraft, checked: Checkup, saved: SavedReturn | None, facts: CheckupFacts) -> dict[str, Any]:
    """``attach``: the schedules and forms, each with its amounts; ``papers``: the kinds of documents. All of them for a whole
    new return, else what is new or changes. Instructions for Form 1040-X (12/2025), p. 2 and "Assembling Your Return", p. 11."""
    computed, given = checked.computed, saved.lines if saved is not None else {}
    if draft.result is None or computed is None:
        return {"attach": [], "papers": []}
    whole, main = draft.op == "amend_1040nr", [f for f, name in MAIN_FORMS.items() if name == computed.form][0]
    moved, todo = {d.form for d in checked.line_diffs}, [d.source for d in checked.line_diffs if d.source is not None]
    while todo:  # a schedule that nobody entered, behind an amount that changes
        for ref in todo.pop().inputs:
            if ref.form in computed.forms and ref.form not in {main, *given, *moved}:
                moved.add(ref.form)
                todo += [line.source for line in computed.forms[ref.form].values()]
    out = [{"form": form, "lines": [{"line": n, "amount": money(line.amount)} for n, line in lines.items() if line.amount]}
           for form, lines in computed.forms.items() if form != main and (whole or form in moved) and any(x.amount for x in lines.values())]
    notes = {n.code for n in computed.notes}
    if whole and computed.form == "1040-NR":
        out += [{"form": form, "lines": []} for code, form in _BESIDE_1040NR.items() if code in notes]
    named = {id_ for d in checked.line_diffs for r in d.reasons for id_ in r.params.get("documents", ())}
    if facts.facts is not None:  # the Form W-2 whose pay is in the cost of shares that changes
        pay = share_pages.pay_papers(facts.facts, computed)
        named |= {paper for sale in named & pay.keys() for paper in pay[sale]}
    kinds = {d.kind for d in facts.documents if draft.switch or d.id in named}
    return {"attach": out, "papers": [kind for kind in _PAPERS if kind in kinds]}


def _state_returns(profile: Profile, year: int) -> list[str] | None:
    """The states with an income tax where the person lived or worked, so where a return can have to change too. None: it is
    not said, or an employer elsewhere may bring another state in."""
    said = profile.state_footprint.get(year)
    if said is None:
        return None
    states = [s.state for s in state_scope(profile, year).states if s.must_file]
    whole = (said.lived or said.no_us_residence) and (said.worked or said.no_us_work) and all(
        w.employer_state in (None, w.state) for w in said.worked)
    return states if states or whole else None


def _open_lines(draft: AmendmentDraft, saved: SavedReturn | None) -> list[dict[str, Any]]:
    """The lines of the filed return that the draft waits for. ``not_given``: nobody looked at it, so it may be blank."""
    def state(form: str, line: str) -> str:
        entry = saved.lines.get(form, {}).get(line) if saved is not None else None
        return "unread" if entry is not None and entry.state == "unread" else "not_given"

    return [{**m.params, "state": "to_confirm" if m.code == "line_not_confirmed" else state(**m.params)}
            for m in draft.missing if m.code in ("line_not_given", "line_not_confirmed")]


def amendment(draft: AmendmentDraft, checked: Checkup, saved: SavedReturn | None, facts: CheckupFacts, profile: Profile) -> dict[str, Any]:
    """``AmendmentView``. The op's advice to whoever drives it (``confirm``, ``work``) is not for the page. ``notes``: what
    the figures of the draft do not know, the time to claim and a refund that has not come. ``totals`` and
    ``interest_from`` connect it with what was paid and refunded, and with what is open. ``open``: an answer about the First-Year
    Choice or a treaty that is still missing, and could make this draft void."""
    found, result, totals = draft.result, None, checked.totals
    interest = next((d for d in checked.deadlines if d.code == "interest_from"), None)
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
        result |= {"bottom_line": money(found.bottom_line), "explanation": draft.explanation, "citations": _cited(found.citations)}
    joint = checked.computed is not None and checked.computed.filing_status == "married_filing_jointly"
    alone = not joint or spouse_died_in(profile, checked.year) is not None
    return {"op": draft.op, "form": draft.form, "signers": ["taxpayer"] if alone else ["taxpayer", "spouse"], "switch": draft.switch, "filed_status": draft.filed_status,
            "expected_status": draft.expected_status, "further": draft.further,
            "explained": result is not None and reason_given(draft), "missing": [_said(m) for m in draft.missing],
            "open_lines": _open_lines(draft, saved), "blank_fits": draft.blank_fits, "direction": totals.direction,
            "notes": [_said(n) for n in totals.notes if n.code in _DRAFT_NOTES], "totals": _totals(totals),
            "open": [{"code": code, "params": {}} for code in _DRAFT_OPEN if code in checked.form_check.conditions] + (
                [{"code": "treaty_not_claimed", "params": {"questions": asked}}] if (asked := _treaty_open(checked)) else []),
            **_goes_with(draft, checked, saved, facts), "states": _state_returns(profile, checked.year),
            "count_lines": count_lines(checked.year),
            "interest_from": None if interest is None else {
                "date": _day(interest.date), "passed": interest.passed, "unsure": interest.unsure}, "result": result}


__all__ = ["CHECKED_CODES", "FICA_SUMMARY_CODES", "FILING_STATUS", "MOST_STEPS", "NEXT_CODES", "PLACES", "READER_ERRORS",
           "SUMMARY_CODES", "amendment", "checkup", "count_lines", "filed", "key_lines", "money", "preview", "problem", "questions"]
