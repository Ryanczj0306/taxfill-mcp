"""List, create and delete returns."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict

router = APIRouter()


class ReturnIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    year: int
    kind: Literal["new", "checkup", "amend"]


@router.get("/api/returns")
def list_returns(request: Request) -> list[dict]:
    return request.app.state.library.rows()


@router.post("/api/returns", status_code=201)
def create_return(body: ReturnIn, request: Request) -> dict:
    return request.app.state.library.create(body.year, body.kind)


@router.delete("/api/returns/{row_id}", status_code=204)
def delete_return(row_id: str, request: Request) -> Response:
    try:
        request.app.state.library.delete(row_id)
    finally:
        if all(row["id"] != row_id for row in request.app.state.library.rows()):
            request.app.state.packets.forget(row_id)
            request.app.state.history.forget(row_id)
    return Response(status_code=204)


@router.delete("/api/data", status_code=204)
def delete_all(request: Request) -> Response:
    """Everything that TaxFill keeps in the workspace. What cannot be deleted stays, and the answer says why."""
    library = request.app.state.library
    before = [row["id"] for row in library.rows()]
    try:
        library.delete_all()
    finally:
        left = {row["id"] for row in library.rows()}
        for row_id in before:
            if row_id not in left:
                request.app.state.packets.forget(row_id)
                request.app.state.history.forget(row_id)
    return Response(status_code=204)
