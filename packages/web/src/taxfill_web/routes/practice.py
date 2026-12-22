"""GET /api/practice: the synthetic practice run. It reads the engine and writes nothing."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from taxfill_web.practice import practice_run

router = APIRouter()


@router.get("/api/practice")
def get_practice() -> dict[str, Any]:
    return practice_run()
