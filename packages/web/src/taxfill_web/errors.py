"""The one error shape: ``{"error": {"code": ..., "params": {...}}}``, with no input value, path or message in it."""
from __future__ import annotations

import sqlite3
import sys
import traceback
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from taxfill_core.workspace import WorkspaceBusyError

_HTTP_CODES = {400: "bad_request", 404: "not_found", 405: "method_not_allowed", 413: "body_too_large"}


class ApiError(Exception):
    """A refusal a route chose: a stable code the page translates, and safe parameters."""

    def __init__(self, status: int, code: str, /, **params: object) -> None:
        super().__init__(code)
        self.status, self.code, self.params = status, code, params


def error_response(status: int, code: str, params: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "params": params or {}}}, status_code=status)


def _field(err: dict) -> str:
    """The path of a rejected field. An unknown key and a JSON offset come from the client, so neither is repeated."""
    loc = list(err["loc"])
    if err["type"] == "extra_forbidden":
        loc[-1] = "*"
    elif err["type"] == "json_invalid":
        loc = loc[:1]
    return ".".join(str(part) for part in loc)


def log_internal(exc: BaseException) -> None:
    """Type and place only: a message can quote a path or what the user typed."""
    frames = traceback.extract_tb(exc.__traceback__)
    where = f" at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else ""
    print(f"taxfill web: internal error {type(exc).__name__}{where}", file=sys.stderr, flush=True)


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.params)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(422, "invalid_request", {"fields": sorted({_field(e) for e in exc.errors()})})

    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException) -> JSONResponse:
        return error_response(exc.status_code, _HTTP_CODES.get(exc.status_code, f"http_{exc.status_code}"))

    @app.exception_handler(WorkspaceBusyError)
    async def _busy(_: Request, exc: WorkspaceBusyError) -> JSONResponse:
        return error_response(503, "workspace_busy")

    @app.exception_handler(OSError)
    @app.exception_handler(sqlite3.Error)
    async def _storage(_: Request, exc: Exception) -> JSONResponse:
        log_internal(exc)
        return error_response(500, "storage_unavailable")
