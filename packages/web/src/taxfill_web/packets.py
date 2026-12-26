"""From a return on disk to its filled forms: read under the year's lock, worked out and typeset without it, and kept in
memory while nothing behind them changes. No personal detail is ever in what is kept."""
from __future__ import annotations

import contextlib
import os
import threading
from collections import OrderedDict
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from taxfill_core import packet_pdf
from taxfill_core.checkup import AmendmentDraft, Checkup, CheckupFacts, amendment_draft, checkup, checkup_facts
from taxfill_core.compute.models import ComputedReturn, FactDocument, Problem, ReturnFacts
from taxfill_core.compute.nonresident import as_family, pay_slip
from taxfill_core.compute.shared import PAYMENTS
from taxfill_core.compute_return import OutOfScope, compute_return, facts_from_workspace
from taxfill_core.entered_documents import EnteredDocumentError, list_documents
from taxfill_core.filed_return import FiledRecord, as_filed, load_filed_return
from taxfill_core.packet import build_packet, instructions
from taxfill_core.packet_models import PACKET_CODES, Packet, PacketError, PaperAnswers, Personal
from taxfill_core.packet_pdf import Typeset
from taxfill_core.paper_questions import load_paper
from taxfill_core.read_return import FiledReturn
from taxfill_core.return_answers import return_questions
from taxfill_core.return_review import Review, ReviewError, forms_revision, load_review
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace, WorkspaceMissingError
from taxfill_web import checkup_view as view
from taxfill_web.errors import ApiError
from taxfill_web.interview import interview, load, readable
from taxfill_web.library import WORK_FOLDER, goals, to_sign
from taxfill_web.personal import inputs
from taxfill_web.routes.filed import opened
from taxfill_web.store import KINDS
from taxfill_web.work import in_thread

MOST_KEPT = 4
# Why there is no paper. ``amendment_incomplete`` and ``year_not_covered`` are no errors: they stand among the problems.
PAPER_ERRORS = {"blank_needed": 422, "fill_refused": 422, "does_not_fit": 422, "not_printable": 422, "read_back_failed": 500,
                "stamp_failed": 500}
assert PAPER_ERRORS.keys() | {"amendment_incomplete", "year_not_covered"} == PACKET_CODES
Key = tuple[str, str, str]  # (return, figures, goal)


@dataclass(frozen=True, repr=False)
class Given:
    """What the files say."""

    profile: Profile
    facts: ReturnFacts | None
    problems: list[Problem]
    asked: frozenset[str]  # what is asked on the page of the calculator's questions, by key
    documents: list[FactDocument]
    paper: PaperAnswers
    explanation: str | None
    form_8843: dict[str, Any] | None = None
    record: FiledRecord | None = None  # of a checkup, as is the next
    checkup: CheckupFacts | None = None
    no_wages: bool = False  # a nonresident who had no job, by the answers and documents: due in June


@dataclass(repr=False)
class Made:
    """What was worked out from them for one goal. ``packet`` is None without figures, and ``problems`` says why."""

    kind: str
    goal: str
    year: int
    problems: list[dict[str, Any]]
    elsewhere: list[dict[str, Any]]
    documents: list[FactDocument]
    names: dict[str, str]
    form_8843: dict[str, Any] | None = None  # who files one, as the residency result has it; and :func:`_no_return`
    no_wages: bool = False
    computed: ComputedReturn | None = None
    packet: Packet | None = None
    record: FiledRecord | None = None
    filed: FiledReturn | None = None
    given: CheckupFacts | None = None  # what the checkup was worked out from
    checked: Checkup | None = None
    draft: AmendmentDraft | None = None
    typeset: Typeset | None = None
    pictures: dict[tuple[str, int, int], bytes] = field(default_factory=dict)


@dataclass(frozen=True, repr=False)
class State:
    """A return as it is on disk now: ``made`` if it is in memory, else ``given`` to make it from."""

    key: Key
    kind: str
    year: int
    folder: Path
    revision: str
    stored: Review
    made: Made | None
    given: Given | None
    exported: dict[str, Any] | None  # the last file that can be signed: {at, outdated}

    @property
    def figures(self) -> str:
        return self.key[1]

    @property
    def goal(self) -> str:
        return self.key[2]


class Packets:
    """The last few, by what they were made from. A change of the figures drops what was made before it."""

    def __init__(self) -> None:
        self._kept: OrderedDict[Key, Made] = OrderedDict()
        self._gone: set[str] = set()  # deleted returns: one that was still being worked out is not kept afterwards
        self._lock = threading.Lock()

    def get(self, key: Key) -> Made | None:
        with self._lock:
            if key in self._kept:
                self._kept.move_to_end(key)
            return self._kept.get(key)

    def keep(self, key: Key, made: Made) -> Made:
        """What is kept under ``key``: the first of two that were made at the same time."""
        with self._lock:
            if key[0] in self._gone:
                return made
            for old in [k for k in self._kept if k[0] == key[0] and k[1] != key[1]]:
                del self._kept[old]
            made = self._kept.setdefault(key, made)
            self._kept.move_to_end(key)
            while len(self._kept) > MOST_KEPT:
                self._kept.popitem(last=False)
            return made

    def forget(self, row_id: str) -> None:
        with self._lock:
            self._gone.add(row_id)
            for key in [k for k in self._kept if k[0] == row_id]:
                del self._kept[key]


# ── reading ──────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def forms_opened(request: Request, row_id: str, kinds: tuple[str, ...] = KINDS) -> Iterator[Workspace]:
    """:func:`opened`, with the refusals of what was checked."""
    with opened(request, row_id, kinds) as ws:
        try:
            yield ws
        except ReviewError as exc:
            raise _refused(exc) from None


def _refused(exc: ReviewError) -> ApiError:
    first = exc.problems[0]
    if first["code"] == "review_damaged":
        return ApiError(409, "review_damaged")
    if first["code"] == "invalid":
        return ApiError(422, "invalid_request", fields=[f"body.{f}" for f in first["params"]["fields"]])
    return ApiError(422, first["code"], **{**first["params"], "problems": exc.problems})


def goal_of(kind: str, year: int, goal: str | None) -> str:
    """``goal``, or that of the kind's own name."""
    allowed = goals(kind, year)
    if goal is not None and goal not in allowed:
        raise ApiError(422, "goal_not_available")
    return goal or allowed[0]


def state(request: Request, row_id: str, ws: Workspace, goal: str | None, *, revision: str | None = None,
          figures: str | None = None) -> State:
    """The caller holds the lock. ``revision`` or ``figures``: what the page has. 409 when that is not so any more."""
    kind, today = request.app.state.library.kind(ws), request.app.state.today()
    goal = goal_of(kind, ws.year, goal)
    now, stored = forms_revision(ws, today=today), load_review(ws)
    if revision not in (None, now.revision) or figures not in (None, now.figures):
        raise ApiError(409, "changed_elsewhere")
    key = (row_id, now.figures, goal)
    made = request.app.state.packets.get(key)
    return State(key=key, kind=kind, year=ws.year, folder=ws.root / f"{WORK_FOLDER}-{os.getpid()}", revision=now.revision, stored=stored, made=made,
                 exported=to_sign(ws, stored), given=None if made else read(ws, kind, today, stored.explanation))


def read(ws: Workspace, kind: str, today: date, explanation: str | None = None) -> Given:
    """Under the lock too."""
    profile = load(ws, today)[0].model()
    with readable(ws):
        paper = load_paper(ws)
    record = checked = None
    if kind == "new":
        found = facts_from_workspace(ws, today=today)
        facts, problems = found.facts, found.problems
    else:
        record, checked = load_filed_return(ws), checkup_facts(ws, today=today)
        facts, problems = checked.facts, checked.problems
    asked = frozenset() if facts else frozenset(q.key for q in return_questions(ws, today=today, sent=kind != "new").questions)
    try:
        documents = [FactDocument(id=d.id, kind=d.kind, owner=d.owner, payer=d.payer, boxes=d.boxes) for d in list_documents(ws)]
    except EnteredDocumentError:  # it is among the problems
        documents = []
    found = interview(ws, today)["conclusion"]
    no_wages = found["return_form"] == "1040-NR" and _without_wages(ws, documents, found["reason_codes"])
    form = found["form_8843"]
    # Nothing else is open or refused, and no paper is there.
    if kind == "new" and no_wages and not documents and [p.code for p in problems] == ["pay_without_w2_not_covered"]:
        form = _no_return(ws, profile, form)
    return Given(profile=profile, facts=facts, problems=problems, asked=asked, documents=documents, paper=paper,
                 explanation=explanation, form_8843=form, record=record, checkup=checked, no_wages=no_wages)


# Ticks that are, or can be, pay from an employer. Beside a "no" to the job they contradict it, and the earlier day stands.
_PAY_TICKS = {"tip_income", "overtime_pay", "unreported_tips", "inmate_wages", "clergy_or_church_wages", "medicaid_waiver_payments",
              "disability_pension"}
# While the First-Year Choice is open it can still make the person a resident on December 31, whose day is April 15.
_CHOICE_OPEN = {"first_year_choice_possible", "first_year_choice_waits"}


def _without_wages(ws: Workspace, documents: list[FactDocument], codes: list[str]) -> bool:
    """Whether the day in June is sure: "other than those whose wages are subject to withholding under chapter 24" (IRC 6072(c)).
    Only a "no" to the job says so. A Form W-2 that did not come leaves it open."""
    answers = (ws.load_interview() or {}).get("return_answers") or {}
    said = {name: answers.get(f"taxpayer.{name}") for name in (
        "any_job", "any_w2", "other_items", "foreign_pay_for_us_work", "first_year_choice")}
    ticked = {item for item in said["other_items"] or () if isinstance(item, str)}
    return (said["any_job"] is False and said["any_w2"] is not True and not ticked & _PAY_TICKS
            and not ("foreign_income" in ticked and said["foreign_pay_for_us_work"] is not False)
            and said["first_year_choice"] != "make"
            and not (said["first_year_choice"] is None and _CHOICE_OPEN & {*codes})
            and not any(d.kind in ("W-2", "paystub") or pay_slip(ws.year, d) for d in documents))


def _no_return(ws: Workspace, profile: Profile, form: dict[str, Any] | None) -> dict[str, Any] | None:
    """``form``, the note about Form 8843, with ``no_return`` for a person without income that is taxed here: "You don't need to
    file Form 1040-NR if ... You were a nonresident alien student, teacher, or trainee who was temporarily present in the United
    States under an 'F', 'J', 'M', or 'Q' visa, and you have no income that is subject to tax under section 871" (Instructions
    for Form 1040-NR (2025), p. 7). Their family is not named there; nothing in Table A (p. 8) asks a return of somebody without
    a business and without income here. Not for somebody who paid ahead, which only a return brings back, nor for one who had
    another status in the year."""
    year, answers = ws.year, (ws.load_interview() or {}).get("return_answers") or {}
    held = [p.status.strip().upper() for p in (profile.immigration.visa_timeline if profile.immigration else ())
            if p.start.year <= year and (p.end is None or p.end.year >= year)]
    if not (form and "taxpayer" in form["people"] and held and all(status[:1] in "FJMQ" for status in held)) or any(
            Decimal(answers.get(f"taxpayer.{paid}") or 0) for paid in PAYMENTS.values()):
        return form
    title, url = instructions("i1040nr", year)
    page = year == 2025  # the pages of a draft can still move
    places = ["Exceptions" + ", p. 7" * page, *(["Table A" + ", p. 8" * page] if any(map(as_family, held)) else [])]
    return {**form, "no_return": [{"title": f"{title}, {place}", "url": url} for place in places]}


# ── working out ──────────────────────────────────────────────────────────────
def _names(profile: Profile) -> dict[str, str]:
    """For the page to suggest. Another program may have kept a tax ID in the profile; it is not looked at."""
    house = profile.household
    said = {"taxpayer": profile.identity and profile.identity.name, "spouse": house and house.spouse and house.spouse.name}
    return {person: answer.value for person, answer in said.items() if answer and answer.value} | {
        f"dependent_{n}": d.name for n, d in enumerate(house.dependents if house else (), 1)}


def work_out(kind: str, goal: str, year: int, given: Given, today: date) -> Made:
    made = Made(kind=kind, goal=goal, year=year, problems=[], elsewhere=[], documents=given.documents, names=_names(given.profile),
                form_8843=given.form_8843, no_wages=given.no_wages, record=given.record, given=given.checkup)
    facts, problems, more = given.facts, given.problems, {}
    if kind == "new":
        if facts is not None:
            try:
                made.computed, problems = compute_return(facts), []
            except OutOfScope as exc:
                problems = exc.problems
    else:
        history = given.record.history.facts()
        made.filed = as_filed(given.record.filed, year)
        made.checked = found = checkup(made.filed, given.checkup, history, today=today)
        made.computed, facts, problems = found.computed, found.facts, found.problems
        if goal == "amend":
            made.draft = amendment_draft(found, as_filed(given.record.filed, year, unconfirmed=True), history)
            more = {"amendment": made.draft, "explanation": given.explanation}
        more["filed"] = made.filed
    made.problems, made.elsewhere = [view.problem(p) for p in problems], view._elsewhere(problems, given.asked)
    if made.computed is None and goal != "amend":
        return made
    try:
        made.packet = build_packet(goal, facts, made.computed, paper=given.paper, profile=given.profile, **more)
    except PacketError as error:
        if error.code == "year_not_covered":
            made.problems.append({"code": "year_not_covered", "params": {}, "kind": "out_of_scope"})
        else:  # the reasons of the draft, which has its own page
            made.problems += [{"code": m["code"], "params": view._params(m["params"]), "kind": "amendment"}
                              for m in error.params["missing"]]
    return made


def made_from(request: Request, found: State) -> Made:
    """What is kept, or worked out now. It takes a tenth of a second and no lock."""
    if found.made is not None:
        return found.made
    made = work_out(found.kind, found.goal, found.year, found.given, request.app.state.today())
    return request.app.state.packets.keep(found.key, made)


# ── onto paper ───────────────────────────────────────────────────────────────
def on_paper(packet: Packet, personal: Personal | None, folder: Path, stop: threading.Event) -> Typeset:
    """Core's refusals as this app's errors. Holds the lock on pdfium, which the pictures need as well."""
    refused: ApiError | None = None
    with packet_pdf.LOCK:
        if stop.is_set():  # nobody waits for it any more
            raise ApiError(503, "too_busy")
        try:
            return packet_pdf.typeset(packet, personal, folder=folder)
        except PacketError as error:
            refused = paper_error(error, packet)
        except WorkspaceMissingError:
            refused = ApiError(404, "not_found")
    raise refused


def paper_error(error: PacketError, packet: Packet) -> ApiError:
    params = dict(error.params)
    sheet = packet.sheet(params.get("form") or "")
    if error.code == "does_not_fit" and sheet is not None and (blank := sheet.blanks.get(params.get("line") or "")) and blank.field:
        params["field"] = inputs(blank.field)[0]  # the detail to shorten
    return ApiError(PAPER_ERRORS[error.code], error.code, **params)


async def typeset(request: Request, found: State) -> Made:
    """:func:`made_from`, and typeset if there is a packet. One at a time; a page that asks for what another one is waiting
    for gets the same."""
    made = await run_in_threadpool(made_from, request, found)
    if made.packet is None or made.typeset is not None:
        return made

    def work(stop: threading.Event) -> None:
        with packet_pdf.LOCK:
            if made.typeset is None:
                made.typeset = on_paper(made.packet, None, found.folder, stop)
                made.packet = made.typeset.packet  # words that did not fit after all are left for the pen there

    async def turn() -> None:
        stop = threading.Event()
        await in_thread(partial(work, stop), stop.set)

    async with while_it_is_there(request, found):
        await request.app.state.printing.run(request, turn)
    return made


@contextlib.asynccontextmanager
async def while_it_is_there(request: Request, found: State) -> AsyncIterator[None]:
    """A file that is missing because the return is being deleted right now is 404 ``not_found``, and no failure of ours."""
    def look() -> None:
        with request.app.state.library.opened(found.key[0]):  # waits for the lock of a deletion
            pass

    try:
        yield
    except FileNotFoundError:
        await run_in_threadpool(look)
        raise
