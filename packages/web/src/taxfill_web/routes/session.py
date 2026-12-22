"""Exchange the launch token for the session cookie and the session key."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict

from taxfill_web.errors import ApiError

router = APIRouter()


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    token: str


@router.post("/api/session")
def open_session(body: SessionIn, request: Request, response: Response) -> dict:
    session = request.app.state.session
    opened = session.exchange(body.token)
    if opened is None:
        raise ApiError(401, "token_invalid")
    cookie, key = opened
    # No Secure flag: the app is plain http on loopback, where some browsers would drop the cookie.
    response.set_cookie(session.cookie_name, cookie, httponly=True, samesite="strict", path="/")
    return {"key": key}
