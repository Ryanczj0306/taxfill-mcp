"""The returns of the states of a new return: the figures, the answers that only a state asks, and a draft to copy from."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict

from taxfill_core.compute.states import StateAnswerError, returns_from_workspace, save_state_answer
from taxfill_core.packet_models import PacketError
from taxfill_core.state_pdf import draft_pdf
from taxfill_web.errors import ApiError
from taxfill_web.interview import readable
from taxfill_web.routes.filed import now, opened
from taxfill_web.states_view import states as view
from taxfill_web.work import in_thread

router = APIRouter()


class StateAnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    state: str
    question: str
    value: Any = None  # core reads it. None takes the answer away
    revision: str


@router.get("/api/returns/{row_id}/states")
def get_states(row_id: str, request: Request) -> dict:
    today = request.app.state.today()
    with opened(request, row_id, ("new",)) as ws, readable(ws):
        return view(ws, returns_from_workspace(ws, today=today), today)


@router.put("/api/returns/{row_id}/state-answers")
def put_answer(row_id: str, body: StateAnswerIn, request: Request) -> dict:
    today = request.app.state.today()
    with opened(request, row_id, ("new",)) as ws:
        with readable(ws):
            ws.load_states()
        try:
            save_state_answer(ws, state=body.state, question=body.question, value=body.value, revision=body.revision, today=today, now=now())
        except StateAnswerError as exc:
            raise ApiError(422, exc.code) from None
        return view(ws, returns_from_workspace(ws, today=today), today)


@router.get("/api/returns/{row_id}/states/{state}/draft")
async def get_draft(row_id: str, state: str, request: Request) -> Response:
    """The filled forms, every page stamped as a draft and without personal details. 422 ``blank_needed`` with the forms that
    ``POST /api/blanks`` brings."""
    def read() -> tuple[Any, int]:
        with opened(request, row_id, ("new",)) as ws, readable(ws):
            found = returns_from_workspace(ws, today=request.app.state.today())
            return next((e.result for e in found.states if e.state == state), None), ws.year

    result, year = await in_thread(read)
    if result is None or result.computed is None:
        raise ApiError(422, "nothing_to_export", problems=[] if result is None else [p.model_dump() for p in result.problems])
    try:
        data = await in_thread(lambda: draft_pdf(result, year))
    except PacketError as exc:
        raise ApiError(500 if exc.code == "stamp_failed" else 422, exc.code, **exc.params) from None
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="TaxFill-{year}-{state}-draft.pdf"', "Cache-Control": "no-store"})
