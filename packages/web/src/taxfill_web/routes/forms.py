"""The figures of a new return, the filled forms of every return, what was checked on them, the file to sign, and what to do
with it. A page that acts on what it shows names the ``revision`` it shows; another one is 409 ``changed_elsewhere``."""
from __future__ import annotations

import threading
from datetime import datetime
from functools import partial
from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from taxfill_core import packet_pdf
from taxfill_core.compute.joint_compare import WithTheExtension, compare_choice
from taxfill_core.filing_steps import filing_steps
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet_models import ByHand, PacketError, Personal
from taxfill_core.packet_pdf import COMPARISON_STAMP, DRAFT_STAMP, PNG_WIDTHS, page_png
from taxfill_core.paper_questions import save_paper_answer
from taxfill_core.return_answers import ReturnAnswerError, questions_revision
from taxfill_core.return_review import acknowledge, delete_review, mark, review, save_explanation
from taxfill_web import forms_view as view
from taxfill_web import personal as details
from taxfill_web.errors import ApiError
from taxfill_web.packets import Made, State, forms_opened, made_from, on_paper, paper_error, state, typeset, while_it_is_there
from taxfill_web.routes.filed import CHECKED_KINDS, now, opened
from taxfill_web.store import KINDS
from taxfill_web.work import in_thread

router = APIRouter()
GoalName = Literal["file", "estimate", "compare", "amend"]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ItemIn(_Body):
    sheet: str
    line: str


class CheckedIn(_Body):
    goal: GoalName
    items: list[ItemIn]
    checked: bool
    revision: str


class ExplanationIn(_Body):
    text: str | None
    revision: str


class PaperAnswerIn(_Body):
    question: str
    person: str = "taxpayer"
    state: Literal["answered", "by_hand", "clear"]
    value: Any = None  # core reads it: each control has its own shape
    goal: GoalName | None = None
    revision: str


class EntryIn(_Body):
    """What the person will do by hand, as the page showed it to them."""

    code: str
    params: dict[str, Any]


class ExportIn(_Body):
    goal: GoalName
    personal: Any = None  # read by hand: a refusal of FastAPI's would carry what was typed
    acknowledged: list[EntryIn]
    revision: str


class StepsIn(_Body):
    goal: GoalName
    state: str | None = None
    foreign: bool
    paid_online: bool
    deposit: bool


def _state(request: Request, row_id: str, goal: str | None, kinds: tuple[str, ...] = KINDS, **seen: str | None) -> State:
    with forms_opened(request, row_id, kinds) as ws:
        return state(request, row_id, ws, goal, **seen)


async def _printed(request: Request, found: State) -> Made:
    """With its forms, or 422 ``nothing_to_export`` with the reasons."""
    made = await typeset(request, found)
    if made.typeset is None:
        raise ApiError(422, "nothing_to_export", problems=made.problems, elsewhere=made.elsewhere, form_8843=made.form_8843)
    return made


async def _forms(request: Request, found: State) -> dict:
    made = await typeset(request, found)
    return await run_in_threadpool(view.forms, found, made, request.app.state.today())


# ── the figures and the forms ────────────────────────────────────────────────
@router.get("/api/returns/{row_id}/calculation")
def get_calculation(row_id: str, request: Request) -> dict:
    found = _state(request, row_id, None, ("new",))
    return view.calculation(found, made_from(request, found), request.app.state.today())


@router.get("/api/returns/{row_id}/forms")
async def get_forms(row_id: str, request: Request, goal: GoalName | None = None) -> dict:
    return await _forms(request, await run_in_threadpool(_state, request, row_id, goal))


@router.get("/api/returns/{row_id}/forms/{sheet}/{page}")
async def get_picture(row_id: str, sheet: str, page: int, request: Request, figures: str, goal: GoalName | None = None,
                      width: int = Query(default=1200, ge=PNG_WIDTHS[0], le=PNG_WIDTHS[1])) -> Response:
    """By ``figures`` and not by the revision: a person who confirms an item while a page loads gets that page."""
    found = await run_in_threadpool(partial(_state, request, row_id, goal, figures=figures))
    made = await _printed(request, found)
    return Response(await run_in_threadpool(_picture, made, sheet, page, width), media_type="image/png")


def _picture(made: Made, sheet: str, page: int, width: int) -> bytes:
    key = (sheet, page, width)
    if key not in made.pictures:
        try:
            drawn = page_png(made.typeset, sheet, page, width=width)
        except (KeyError, IndexError):
            raise ApiError(404, "sheet_not_found") from None
        made.pictures = {k: png for k, png in made.pictures.items() if k[:2] != key[:2]} | {key: drawn}  # one width of each
    return made.pictures[key]


# ── what the person has checked ──────────────────────────────────────────────
@router.put("/api/returns/{row_id}/forms/checked")
async def put_checked(row_id: str, body: CheckedIn, request: Request) -> dict:
    """The forms are the ones the page has, so nothing is typeset again."""
    made = await _printed(request, await run_in_threadpool(partial(_state, request, row_id, body.goal, revision=body.revision)))

    def store() -> State:
        with forms_opened(request, row_id) as ws:
            before = state(request, row_id, ws, body.goal, revision=body.revision)
            mark(ws, made.typeset.packet, made.typeset.checks, [item.model_dump() for item in body.items], checked=body.checked,
                 revision=before.stored.revision, now=now())
            return state(request, row_id, ws, body.goal)

    return await _forms(request, await run_in_threadpool(store))


@router.delete("/api/returns/{row_id}/forms/checked", status_code=204)
def remove_checked(row_id: str, request: Request) -> Response:
    with forms_opened(request, row_id) as ws:
        delete_review(ws, now=now())
    return Response(status_code=204)


@router.put("/api/returns/{row_id}/forms/explanation")
async def put_explanation(row_id: str, body: ExplanationIn, request: Request) -> dict:
    """Part II of Form 1040-X, so the answer is about the amended return."""
    def store() -> State:
        with forms_opened(request, row_id, CHECKED_KINDS) as ws:
            before = state(request, row_id, ws, "amend", revision=body.revision)
            save_explanation(ws, body.text, revision=before.stored.revision, now=now())
            return state(request, row_id, ws, "amend")

    return await _forms(request, await run_in_threadpool(store))


# ── what only the paper asks ─────────────────────────────────────────────────
@router.get("/api/returns/{row_id}/paper-questions")
def get_paper_questions(row_id: str, request: Request, goal: GoalName | None = None) -> dict:
    found = _state(request, row_id, goal)
    return view.paper_questions(found, made_from(request, found))


@router.put("/api/returns/{row_id}/paper-answers")
def put_paper_answer(row_id: str, body: PaperAnswerIn, request: Request) -> dict:
    found = _state(request, row_id, body.goal, revision=body.revision)
    made = made_from(request, found)
    asked = {(q.person, q.id): q for q in (made.packet.questions if made.packet is not None else ())}
    question = asked.get((body.person, body.question))
    if question is None:
        raise ApiError(422, "question_not_available")
    with forms_opened(request, row_id) as ws:
        state(request, row_id, ws, body.goal, revision=body.revision)
        try:
            save_paper_answer(ws, question=body.question, person=body.person, state=body.state,
                              value=view.from_codes(question, body.value), revision=questions_revision(ws), now=now())
        except ReturnAnswerError as exc:
            if exc.code == "question_not_available":
                raise ApiError(422, "question_not_available") from None
            raise ApiError(422, "invalid_request", fields=["body.value"]) from None
        found = state(request, row_id, ws, body.goal)
    return view.paper_questions(found, made_from(request, found))


# ── the file ─────────────────────────────────────────────────────────────────
@router.post("/api/returns/{row_id}/export")
async def post_export(row_id: str, body: ExportIn, request: Request) -> Response:
    """One PDF, with the details that were typed for it. They are in this answer and nowhere else. A refusal stores nothing, so
    the page can ask again with the revision it has."""
    personal = details.read({} if body.personal is None else body.personal)
    if body.goal == "estimate" and personal != Personal():  # nobody files it, so nothing of a person is on it
        raise ApiError(422, "invalid_request", fields=[details.FIELD])
    found = await run_in_threadpool(partial(_state, request, row_id, body.goal, revision=body.revision))
    made = await _printed(request, found)
    asked = [(view.asked(entry), entry) for entry in made.packet.by_hand]
    said = [next((entry for shown, entry in asked if shown == read.model_dump()), ByHand(code=read.code)) for read in body.acknowledged]

    async def turn() -> tuple[bytes, dict[str, Any]]:
        stop = threading.Event()
        return await in_thread(partial(_file, made, personal, found, said, stop), stop.set)

    async with while_it_is_there(request, found):
        data, entry = await request.app.state.printing.run(request, turn)
    at = now()

    def note() -> str:
        """From here on the steps know what the person will do by hand."""
        with forms_opened(request, row_id) as ws:
            before = state(request, row_id, ws, body.goal, revision=body.revision)  # what is printed is what is on the screen
            acknowledge(ws, made.typeset.packet, said, revision=before.stored.revision, export=entry, now=at)
            return state(request, row_id, ws, body.goal).revision

    revision = await run_in_threadpool(note)
    return Response(data, media_type="application/pdf", headers={
        "X-TaxFill-Stamp": ",".join(entry["reasons"]) or "none", "X-TaxFill-Revision": revision,
        "Content-Disposition": f'attachment; filename="{_name(made, entry["stamp"], at)}"'})


def _name(made: Made, stamp: str | None, at: str) -> str:
    """Two files of one return have two names, and one that is not to be sent says so."""
    form, moment = federal_pack(made.packet.sheets[0].pack, made.year).form, datetime.fromisoformat(at)
    return "-".join(["TaxFill", str(made.year), *(["ESTIMATE"] if made.goal == "estimate" else []), "Form", form,
                     *([stamp.split()[0]] if stamp in (DRAFT_STAMP, COMPARISON_STAMP) else []), f"{moment:%Y-%m-%d-%H%M}.pdf"])


def _file(made: Made, personal: Personal, found: State, by_hand: list[ByHand], stop: threading.Event) -> tuple[bytes, dict[str, Any]]:
    """The bytes, and what the log of exports says about them. What the person will do by hand is what they say now."""
    said = found.stored.model_copy(update={"by_hand": by_hand})
    refused: ApiError | None = None
    with packet_pdf.LOCK:
        done = on_paper(made.packet, personal, found.folder, stop)
        reasons = review(done.packet, done.checks, said).stamp
        stamp = packet_pdf.stamp_of(done, DRAFT_STAMP if reasons else None)
        try:
            data = packet_pdf.bind(done, stamp=stamp)
        except PacketError as error:
            refused = paper_error(error, done.packet)
    if refused is not None:  # raised out here, so that nothing with the details travels along
        raise refused
    sheets = [*(sheet.key for sheet in done.packet.sheets), *dict.fromkeys(page.code for page in done.packet.statements)]
    return data, {"goal": made.goal, "sheets": sheets, "stamp": stamp, "reasons": reasons}


# ── afterwards ───────────────────────────────────────────────────────────────
@router.post("/api/returns/{row_id}/filing-steps")
async def post_steps(row_id: str, body: StepsIn, request: Request) -> dict:
    if body.state is not None and body.state not in details.ADDRESS_STATES:
        raise ApiError(422, "invalid_request", fields=["body.state"])
    found = await run_in_threadpool(_state, request, row_id, body.goal)
    made = await _printed(request, found)
    extension = await run_in_threadpool(_extension, request, row_id, made)
    return await run_in_threadpool(_steps, body, found, made, extension, request.app.state.today())


def _extension(request: Request, row_id: str, made: Made) -> WithTheExtension | None:
    """What Form 4868 takes of a couple whose first return has to wait for a First-Year Choice."""
    choice = made.packet.facts.by_choice if made.packet.facts is not None else None
    if made.kind != "new" or choice is None or choice.met:
        return None
    with opened(request, row_id, ("new",)) as ws:
        found = compare_choice(ws, today=request.app.state.today())
    return None if found is None else found.extension


def _steps(body: StepsIn, state: State, made: Made, extension: WithTheExtension | None, today: Any) -> dict:
    stamp = view.reviewed(made, state.stored).stamp
    found = filing_steps(made.typeset.packet, stamp=stamp, outcome=view.outcome(made), state=body.state, foreign=body.foreign,
                         paid_online=body.paid_online, deposit=body.deposit, facts=made.given, extension=extension,
                         history=None if made.record is None else made.record.history.facts(), today=today)
    return view.steps(found, stamp, made, state.exported)
