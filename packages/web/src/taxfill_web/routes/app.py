"""What the page needs to know about the installation."""
from __future__ import annotations

from fastapi import APIRouter, Request

from taxfill_core.datadir import home_display
from taxfill_web import __version__
from taxfill_web.notices import notices

router = APIRouter()


@router.get("/api/app")
def app_info(request: Request) -> dict:
    state = request.app.state
    return {"version": __version__, "years": state.library.supported_years(), "workspace": home_display(state.root)}


@router.get("/api/notices")
def third_party_notices(request: Request) -> dict:
    return {"text": notices(request.app.state.static_dir)}
