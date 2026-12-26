"""What only the paper asks: facts that change no amount, as questions, and the answers to them.

Schedule OI, Form 8843 and the boxes on the front of a return ask for things no figure rests on: the country that issued a
passport, the school a student attends, whether somebody ever applied for a green card. Here is what each question is, what
counts as an answer to it, and where that is kept. Which of them are open for one packet, and which cells wait for them,
comes out of putting the sheets together (:func:`taxfill_core.packet.build_packet`).

Answers go into ``interview.json`` as ``paper_answers``, "I will write it on the paper myself" into ``paper_by_hand``, both
by "<person>.<question>", with the workspace's own lock, revision and atomic write. They lie apart from ``return_answers``
because the calculator refuses an answer that none of its scopes declares, and nothing kept here may reach it.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any, Literal

from taxfill_core.compute import residence
from taxfill_core.compute.models import ComputedReturn, ReturnFacts
from taxfill_core.countries import is_countries
from taxfill_core.entered_documents import _plain, looks_like_tax_id  # _plain: private in core, how typed words are read
from taxfill_core.packet_models import PaperAnswers, PaperQuestion
from taxfill_core.return_answers import ReturnAnswerError, questions_revision
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace, WorkspaceConflictError

__all__ = ["PAPER_QUESTIONS", "load_paper", "paper_questions", "read_paper_answer", "save_paper_answer"]

_LETTERS = 200  # of a text that no cell limits more
# Every country here is a foreign one: "the foreign country in which you claimed residence" (Instructions for Form 1040-NR
# (2025), p. 45, Item B), "the foreign country(-ies) where the financial account(s) are located" (Schedule B (2025), line
# 7b). Somebody who was a U.S. citizen that year writes it by hand.
_HERE = frozenset({"us", "usa", "america", "unitedstates", "unitedstatesofamerica"})


def _q(id_: str, control: str, *columns: PaperQuestion, **more: Any) -> PaperQuestion:
    return PaperQuestion(id=id_, control=control, columns=list(columns), **more)  # type: ignore[arg-type]


_COUNTRY = _q("country", "country")
_PLACE = (_q("name", "text", most=60), _q("address", "text", most=90))
_WHERE = (*_PLACE, _q("phone", "text", most=25))
_NONE = {"options": ["none"]}  # rows: an empty list is an answer too, "never" or "no other"

# The words of the questions are the page's. Which cell takes which answer is in packet.CELL_RULES.
PAPER_QUESTIONS: dict[str, PaperQuestion] = {q.id: q for q in (
    # Form 1040 and Form 1040-NR
    # Once for the return, and of both spouses on a joint one (``joint``). What the documents show counts too.
    _q("digital_assets", "yes_no"),
    # From 2026 on, each filer: a U.S. citizen or national, or lawfully authorized to work, on the day the return is filed.
    _q("citizen_or_work_authorized", "yes_no"),
    _q("main_home_in_us", "yes_no"),  # each filer: more than half of the year
    _q("presidential_fund", "yes_no", optional=True),  # each filer: $3 for the campaign fund
    _q("separated_from_spouse", "yes_no"),  # the box below the dependents: lived apart, or legally separated
    _q("spouse_has_tax_id", "yes_no"),  # of a spouse who files separately, or whom a choice makes a resident (``joint``)
    _q("spouse_died_on", "date"),
    _q("relationship_word", "text", most=15),  # a dependent whose relationship the form has no usual word for
    # The boxes decide something only where age alone does not make a qualifying child, and there the calculator asks.
    _q("full_time_student", "yes_no", optional=True),
    _q("permanently_disabled", "yes_no", optional=True),
    # Schedule B, line 7b
    _q("foreign_account_countries", "rows", _COUNTRY),
    # Form 8863, line 22: Form 1098-T for this year, and for last year with box 7 checked
    _q("schools", "rows", *_PLACE, _q("form_1098t", "yes_no"), _q("form_1098t_before", "yes_no"), most=2),
    # Schedule OI, items A to L
    _q("other_citizenships", "rows", _COUNTRY, optional=True, **_NONE),
    _q("tax_residence", "country"),
    _q("green_card_applied", "yes_no"),
    _q("us_citizen_before", "yes_no"),
    _q("green_card_before", "yes_no"),
    # The options are the two official phrases for somebody without a status; a type of visa is typed.
    _q("visa_on_last_day", "text", most=60, options=[
        "Present in U.S.-No U.S. immigration status", "Not present in U.S.-No U.S. immigration status"]),
    _q("visa_changes", "rows", _q("before", "text", most=30), _q("after", "text", most=30), _q("on", "date"), **_NONE),
    _q("visits", "rows", _q("entered", "date"), _q("departed", "date", optional=True)),
    _q("regular_commuter", "yes_no", optional=True),
    _q("days_present", "rows", _q("year", "number", most=2100), _q("days", "number", most=366)),
    _q("last_return", "rows", _q("year", "number", most=2100), _q("form", "choice", options=[
        "1040", "1040-SR", "1040-NR", "1040-NR-EZ", "1040-A", "1040-EZ"]), most=1, **_NONE),
    _q("treaty_months_claimed", "rows", _q("article", "text", most=20), _q("months", "number", most=999)),
    _q("treaty_taxed_abroad", "yes_no"),
    _q("treaty_competent_authority", "yes_no"),
    # Form 8843
    _q("last_entry", "rows", _q("visa", "text", most=30), _q("entered", "date"), most=1),  # line 1a
    _q("passport_country", "country"),
    _q("citizenship", "country"),  # of a spouse who is treated as a resident by choice, if nobody has said
    # Line 4b, if the days of two statuses are known only together: how many of them were within the ``spans``.
    _q("days_excluded", "number", most=366),
    _q("school", "rows", *_WHERE, most=1),  # line 9
    _q("program_director", "rows", *_WHERE, most=1),  # line 10, of a trainee line 6
    _q("teaching_institution", "rows", *_WHERE, most=1),  # line 5
    _q("green_card_steps", "yes_no"),
    _q("green_card_steps_explained", "text", most=_LETTERS),
    # The statement for treaty-exempt wages on Form W-2
    _q("arrived_to_study_on", "date"),
    _q("treaty_claimed_before", "yes_no"),  # the treaty with Korea: as a teacher, researcher or student, before this stay
    _q("services_described", "text", most=_LETTERS),
    # Form 1040-X, Parts I and II
    _q("dependents_changed", "yes_no"),
    _q("change_reason", "text", most=400),  # why the return is changed; the options are sentences that what changed suggests
)}


# ── what counts as an answer ─────────────────────────────────────────────────
def read_paper_answer(question: PaperQuestion, value: Any) -> Any:
    """The answer as it is stored: JSON, dates as '2025-08-21'. Raises ValueError, and its text never holds the value."""
    try:
        return _READ[question.control](question, value)
    except (AttributeError, TypeError, ValueError):
        pass
    # Out here, because an error that is raised above keeps the one it came from as its context, and that one quotes a date.
    raise ValueError(f"{question.id}: not an answer to this question")


def _yes_no(question: PaperQuestion, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError
    return value


def _choice(question: PaperQuestion, value: Any) -> str:
    if value not in question.options:
        raise ValueError
    return value


def _date(question: PaperQuestion, value: Any) -> str:
    day = date.fromisoformat(value)
    if not 1900 <= day.year <= 2100:
        raise ValueError
    return day.isoformat()


def _number(question: PaperQuestion, value: Any) -> int:
    if type(value) is not int or not 0 <= value <= question.most:  # a bool is an int too
        raise ValueError
    return value


def _text(question: PaperQuestion, value: Any) -> str:
    from taxfill_core.packet_pdf import unprintable  # it loads pdfium, which nothing else here needs

    text = _plain(value)
    if not text or len(text) > (question.most or _LETTERS) or unprintable(text) or looks_like_tax_id(text):
        raise ValueError
    return text


def _country(question: PaperQuestion, value: Any) -> str:
    text = _text(question, value)
    names = (re.sub(r"[^a-z]", "", name) for name in re.split(r"[,;/&]| and ", text.casefold()))
    if not is_countries(text) or not _HERE.isdisjoint(names):
        raise ValueError
    return text


def _rows(question: PaperQuestion, value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not (value or "none" in question.options) or len(value) > (question.most or 100):
        raise ValueError
    columns = {column.id: column for column in question.columns}
    out = []
    for row in value:
        given = {name: said for name, said in row.items() if said is not None}
        if given.keys() - columns.keys() or any(not c.optional and c.id not in given for c in columns.values()):
            raise ValueError
        read = {name: read_paper_answer(columns[name], given[name]) for name in columns if name in given}
        days = [read[name] for name in read if columns[name].control == "date"]
        if days != sorted(days):  # left before they came
            raise ValueError
        out.append(read)
    if question.id == "visits":  # one after the other: only the last can go on, and nobody comes back before they have left
        stays = sorted((row["entered"], row.get("departed", "9999")) for row in out)
        if any(came < left for (_, left), (came, _) in zip(stays, stays[1:])):
            raise ValueError
    return out


_READ = {"yes_no": _yes_no, "choice": _choice, "date": _date, "number": _number, "text": _text, "country": _country,
         "rows": _rows}


# ── what is open ─────────────────────────────────────────────────────────────
def paper_questions(facts: ReturnFacts, computed: ComputedReturn, paper: PaperAnswers, **packet: Any) -> list[PaperQuestion]:
    """Every question of the packet, answered ones with their answer. ``packet``: ``goal`` ("file" without one) and the other
    arguments of :func:`~taxfill_core.packet.build_packet`."""
    from taxfill_core.packet import build_packet  # it asks them, and reads the answers with this module

    return build_packet(packet.pop("goal", "file"), facts, computed, paper=paper, **packet).questions


# ── storage ──────────────────────────────────────────────────────────────────
def load_paper(ws: Workspace) -> PaperAnswers:
    return _stored(ws.load_interview() or {})


def _stored(interview: Mapping[str, Any]) -> PaperAnswers:
    return PaperAnswers(answers=interview.get("paper_answers") or {}, by_hand=interview.get("paper_by_hand") or [])


def save_paper_answer(
    ws: Workspace, *, question: str, person: str, state: Literal["answered", "by_hand", "clear"], value: Any = None,
    revision: str, now: str = "",
) -> PaperAnswers:
    """Store one answer and return all of them. ``revision`` is :func:`~taxfill_core.return_answers.questions_revision` as it
    was read. Raises :class:`~taxfill_core.return_answers.ReturnAnswerError` (``question_not_available``,
    ``answer_not_readable``) or :class:`~taxfill_core.workspace.WorkspaceConflictError`."""
    if state not in ("answered", "by_hand", "clear"):  # taken for "clear" it would delete the answer
        raise ReturnAnswerError("answer_not_readable")
    with ws.locked():
        if questions_revision(ws) != revision:
            raise WorkspaceConflictError("the answers or documents changed since they were read; reload and answer again")
        if question not in PAPER_QUESTIONS or person not in _people(ws):
            raise ReturnAnswerError("question_not_available")
        read = None
        if state == "answered":
            try:
                read = read_paper_answer(PAPER_QUESTIONS[question], value)
            except ValueError:
                raise ReturnAnswerError("answer_not_readable") from None
        key, interview = f"{person}.{question}", ws.load_interview() or {}
        kept = _stored(interview)
        answers = {k: v for k, v in kept.answers.items() if k != key} | ({key: read} if state == "answered" else {})
        by_hand = [k for k in kept.by_hand if k != key] + ([key] if state == "by_hand" else [])
        ws.save_answers(profile=None, interview={**interview, "paper_answers": answers, "paper_by_hand": by_hand}, now=now)
        return PaperAnswers(answers=answers, by_hand=by_hand)


def _people(ws: Workspace) -> set[str]:
    profile = Profile.model_validate(ws.load_profile() or {})
    dependents = profile.household.dependents if profile.household is not None else []
    return {"taxpayer", *(["spouse"] if residence.married_for_year(profile, ws.year) else []),
            *(f"dependent_{i}" for i in range(1, len(dependents) + 1))}
