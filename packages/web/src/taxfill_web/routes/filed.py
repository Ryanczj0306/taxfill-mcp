"""The return as filed: import a PDF, type or correct its lines, say what happened afterwards."""
from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from datetime import datetime
from functools import partial
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartException, MultiPartParser

from taxfill_core.checkup import due_days, known_facts
from taxfill_core.compute.states import COVERED_YEARS, STATE_FORMS
from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.compute_return import likely_lines
from taxfill_core.discovery import load_form_pack
from taxfill_core.fetch import FetchError, OfflineFetchError, cached_blank_path, fetch_pack_blank
from taxfill_core.filed_return import (
    FiledRecord,
    FiledReturnError,
    as_filed,
    delete_filed_return,
    load_filed_return,
    save_filed_return,
    save_history,
)
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet import CELL_RULES
from taxfill_core.read_return import READABLE_FORMS, FiledReturn, read_return
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError
from taxfill_web import checkup_view as view
from taxfill_web.errors import ApiError
from taxfill_web.interview import readable
from taxfill_web.library import goals
from taxfill_web.security import MAX_PDF_MB, MAX_UPLOAD
from taxfill_web.work import in_thread

router = APIRouter()
CHECKED_KINDS = ("checkup", "amend")  # those with a filed return
DOWNLOAD_TIMEOUT = 10.0  # seconds without a byte from the IRS, for each of a few tries


@contextlib.contextmanager
def opened(request: Request, row_id: str, kinds: tuple[str, ...] = CHECKED_KINDS) -> Iterator[Workspace]:
    """A return of one of ``kinds`` under its year's lock, and core's refusals as this app's errors. ``problems`` has every
    reason, the code is the first."""
    library = request.app.state.library
    with library.opened(row_id) as ws:
        kind = library.kind(ws)
        if kind not in kinds:
            raise ApiError(422, "kind_not_available")
        if not goals(kind, ws.year):
            raise ApiError(422, "year_not_supported")
        with readable(ws):
            pass
        try:
            yield ws
        except FiledReturnError as exc:
            raise _refused(exc) from None
        except WorkspaceConflictError:
            raise ApiError(409, "changed_elsewhere") from None
        except WorkspaceVersionError:
            raise ApiError(409, "newer_schema") from None


def _refused(exc: FiledReturnError) -> ApiError:
    first = exc.problems[0]
    if first["code"] == "filed_damaged":
        return ApiError(409, "filed_damaged")
    if first["code"] == "invalid":
        return ApiError(422, "invalid_request", fields=[f"body.{f}" for f in first["params"]["fields"]])
    return ApiError(422, first["code"], **{**first["params"], "problems": exc.problems})


def now() -> str:
    return datetime.now().astimezone().isoformat()


class FiledIn(BaseModel):
    """Core reads the parts. Checked here, a refusal would name a form or a line, which is the client's own text."""

    model_config = ConfigDict(extra="forbid", strict=True)
    form: Any
    filing_status: Any = None
    lines: Any
    boxes: Any = None
    copies: Any = None
    confirmed: Any = None
    revision: str


class HistoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    history: Any
    revision: str


class BlanksIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    forms: list[str]
    year: int = RETURN_YEARS[-1]  # that of the return: each year has blanks of its own
    state: str | None = None  # "CA": the forms are that state's


def _shown(ws: Workspace, record: FiledRecord, request: Request) -> dict:
    today = request.app.state.today()
    days = due_days(as_filed(record.filed, ws.year), known_facts(ws, today=today), record.history.facts())
    return view.filed(record, ws.year, days, likely_lines(ws, today=today))


@router.get("/api/returns/{row_id}/filed")
def get_filed(row_id: str, request: Request) -> dict:
    with opened(request, row_id) as ws:
        return _shown(ws, load_filed_return(ws), request)


@router.put("/api/returns/{row_id}/filed")
def put_filed(row_id: str, body: FiledIn, request: Request) -> dict:
    with opened(request, row_id) as ws:
        saved = save_filed_return(ws, body.model_dump(exclude={"revision"}), revision=body.revision, now=now())
        return _shown(ws, saved, request)


@router.delete("/api/returns/{row_id}/filed", status_code=204)
def remove_filed(row_id: str, request: Request) -> Response:
    with opened(request, row_id) as ws:
        delete_filed_return(ws, now=now())
    return Response(status_code=204)


@router.put("/api/returns/{row_id}/filed/history")
def put_history(row_id: str, body: HistoryIn, request: Request) -> dict:
    today = request.app.state.today()
    with opened(request, row_id) as ws:
        return _shown(ws, save_history(ws, body.history, revision=body.revision, now=now(), today=today), request)


# ── a PDF ────────────────────────────────────────────────────────────────────
class _InMemory(MultiPartParser):
    """Starlette moves a larger file to the disk. This one never does: the middleware has already capped the body."""

    spool_max_size = MAX_UPLOAD + 1


async def _one_file(request: Request) -> bytes:
    """The bytes of the one part, named ``file``. Its file name and type are not looked at."""
    bad = ApiError(422, "invalid_request", fields=["body.file"])
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise bad
    try:
        form = await _InMemory(request.headers, request.stream(), max_files=1, max_fields=0).parse()
    except (MultiPartException, KeyError, ValueError):
        raise bad from None
    try:
        parts = form.multi_items()
        if len(parts) != 1 or parts[0][0] != "file" or isinstance(parts[0][1], str):
            raise bad
        return await parts[0][1].read()
    finally:
        await form.close()


@router.post("/api/returns/{row_id}/filed/import")
async def import_filed(row_id: str, request: Request) -> dict:
    """Read one PDF and save nothing. It is only ever in memory: this process gives it to the reader through a pipe. One
    file at a time, because a reader may use a gigabyte, and without the year's lock, because it can take a while."""
    def year() -> int:
        with opened(request, row_id) as ws:
            return ws.year

    found = await run_in_threadpool(year)
    data = await _one_file(request)
    if len(data) > MAX_PDF_MB * 1024 * 1024:
        raise ApiError(413, "pdf_too_large", reason="too_big", limit_mb=MAX_PDF_MB)

    async def read() -> FiledReturn:
        stop = threading.Event()
        return await in_thread(partial(read_return, data, found, stop=stop), stop.set)

    return view.preview(await request.app.state.reading.run(request, read))


@router.post("/api/blanks", status_code=204)
async def get_blanks(body: BlanksIn, request: Request) -> Response:
    """Download official blanks of the IRS or of a state. The page asks the person first; this is the app's only request to
    another computer."""
    of_packets = CELL_RULES.get(body.year, {})
    if not (of_packets or body.year in RETURN_YEARS) or (body.state is not None and body.year not in COVERED_YEARS):
        raise ApiError(422, "year_not_supported")
    if body.state is not None and body.state not in STATE_FORMS:
        raise ApiError(422, "invalid_request", fields=["body.state"])
    known = {*READABLE_FORMS, *of_packets} if body.state is None else {*STATE_FORMS[body.state]}
    if not body.forms or not {*body.forms} <= known:
        raise ApiError(422, "invalid_request", fields=["body.forms"])
    packs = [(form, federal_pack(form, body.year) if body.state is None else
              load_form_pack(form, body.year, f"states/{body.state.lower()}")) for form in dict.fromkeys(body.forms)]

    async def download() -> None:
        for _, pack in packs:
            try:
                await in_thread(partial(fetch_pack_blank, pack, timeout=DOWNLOAD_TIMEOUT))
            except OfflineFetchError:  # no connection: the other forms would only take as long to say so
                return
            except FetchError:
                pass

    await request.app.state.downloading.run(request, download)
    missing = [form for form, pack in packs if cached_blank_path(pack.source_url, pack.pdf_sha256) is None]
    if missing:
        raise ApiError(503, "blank_unavailable", forms=missing)
    return Response(status_code=204)
