"""The questionnaire of a return: read it, and save one answer at a time."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from taxfill_web import interview

router = APIRouter()


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    question: str
    person: Literal["taxpayer", "spouse"] = "taxpayer"
    state: Literal["answered", "unknown", "clear"]
    value: Any = None  # questions.py reads it: each control has its own shape
    revision: str


@router.get("/api/returns/{row_id}/interview")
def get_interview(row_id: str, request: Request) -> dict:
    state = request.app.state
    with state.library.opened(row_id) as ws:
        return interview.interview(ws, state.today())


@router.put("/api/returns/{row_id}/answers")
def put_answer(row_id: str, body: AnswerIn, request: Request) -> dict:
    state = request.app.state
    with state.library.opened(row_id) as ws:
        return interview.answer(ws, state.today(), question=body.question, person=body.person, state=body.state,
                                value=body.value, revision=body.revision)
