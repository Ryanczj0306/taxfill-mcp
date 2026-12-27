"""What the calculator still asks, the joint return by choice, and the filed return against the facts."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from taxfill_core.checkup import (
    AmendmentDraft,
    Checkup,
    CheckupFacts,
    amendment_draft,
    checkup,
    checkup_facts,
    known_facts,
    left_after,
    return_sent,
)
from taxfill_core.compute.joint_compare import compare_choice
from taxfill_core.filed_return import FiledRecord, as_filed, load_filed_return
from taxfill_core.return_answers import ReturnAnswerError, return_questions, save_return_answer
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace
from taxfill_web import checkup_view as view
from taxfill_web.errors import ApiError
from taxfill_web.interview import load
from taxfill_web.joint_view import joint_choice
from taxfill_web.routes.filed import now, opened
from taxfill_web.store import KINDS

router = APIRouter()


class ReturnAnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    question: str
    person: str = "taxpayer"
    state: Literal["answered", "unknown", "clear"]
    value: Any = None  # core reads it: each control has its own shape
    revision: str


def _sent(request: Request, ws: Workspace) -> bool:
    """Whether the return is behind the person. A new one still leaves its choices open."""
    return request.app.state.library.kind(ws) != "new"


@router.get("/api/returns/{row_id}/return-questions")
def get_questions(row_id: str, request: Request) -> dict:
    today = request.app.state.today()
    with opened(request, row_id, KINDS) as ws:
        load(ws, today)  # damaged answers are said as everywhere
        return view.questions(return_questions(ws, today=today, sent=_sent(request, ws), compare=True))


@router.put("/api/returns/{row_id}/return-answers")
def put_return_answer(row_id: str, body: ReturnAnswerIn, request: Request) -> dict:
    today = request.app.state.today()
    with opened(request, row_id, KINDS) as ws:
        load(ws, today)
        try:
            return view.questions(save_return_answer(
                ws, question=body.question, person=body.person, state=body.state, value=view.from_code(body.question, body.value),
                revision=body.revision, today=today, now=now(), sent=_sent(request, ws), compare=True))
        except ReturnAnswerError as exc:
            if exc.code == "question_not_available":
                raise ApiError(422, "question_not_available") from None
            raise ApiError(422, "invalid_request", fields=["body.value"]) from None


@router.get("/api/returns/{row_id}/joint-choice")
def get_joint_choice(row_id: str, request: Request) -> dict:
    """``joint`` is null for whoever is not married, or needs no choice. Worked out from the stored answers, and saved nowhere."""
    today = request.app.state.today()
    with opened(request, row_id, KINDS) as ws:
        load(ws, today)
        sent, still = return_sent(ws), None
        found = compare_choice(ws, today=today, sent=sent)
        if found is not None and sent is not None:
            record = load_filed_return(ws)
            still = left_after(as_filed(record.filed, ws.year), record.history.facts(), ws.year, [w.back for w in found.ways])
        return joint_choice(found.joint if found is not None else known_facts(ws, today=today).joint, found,
                            return_questions(ws, today=today, sent=_sent(request, ws)), ws.year, today,
                            sent=sent, still=still)


def _compare(request: Request, row_id: str) -> tuple[Checkup, FiledRecord, CheckupFacts, Profile]:
    """The lock is held to read; the comparison itself takes a moment and needs none."""
    today = request.app.state.today()
    with opened(request, row_id) as ws:
        profile = load(ws, today)[0].model()
        record, facts = load_filed_return(ws), checkup_facts(ws, today=today)
        filed = as_filed(record.filed, ws.year)
    return checkup(filed, facts, record.history.facts(), today=today), record, facts, profile


def _draft(result: Checkup, record: FiledRecord) -> AmendmentDraft:
    return amendment_draft(result, as_filed(record.filed, result.year, unconfirmed=True), record.history.facts())


@router.get("/api/returns/{row_id}/checkup")
def get_checkup(row_id: str, request: Request) -> dict:
    """Only whether a draft is possible goes into the answer (``next``). Its figures wait until the person asks."""
    result, record, facts, _ = _compare(request, row_id)
    return view.checkup(result, record, as_filed(record.filed, result.year), facts, _draft(result, record),
                         request.app.state.today())


@router.post("/api/returns/{row_id}/checkup/amendment")
def post_amendment(row_id: str, request: Request) -> dict:
    """A draft, worked out because the person asked, and saved nowhere."""
    result, record, facts, profile = _compare(request, row_id)
    return view.amendment(_draft(result, record), result, record.filed, facts, profile)
