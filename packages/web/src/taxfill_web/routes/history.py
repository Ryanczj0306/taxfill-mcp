"""What happened to every return, the last changed first."""
from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/api/history")
def get_history(request: Request) -> list[dict]:
    state = request.app.state
    return state.history.rows(state.today())
