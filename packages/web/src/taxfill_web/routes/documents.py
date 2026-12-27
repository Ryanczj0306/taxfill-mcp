"""The documents the user types in, and the ones the engine asks for."""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict

from taxfill_core.compute.engine import scopes
from taxfill_core.compute.models import FactDocument
from taxfill_core.compute.nonresident import taxed_scholarship
from taxfill_core.compute.paystubs import replaced
from taxfill_core.entered_documents import (
    EnteredDocument,
    EnteredDocumentError,
    EnteredDocumentNotFound,
    create_document,
    delete_document,
    document_kinds,
    list_documents,
    update_document,
)
from taxfill_core.foreign_papers import KINDS as BANKS_ABROAD
from taxfill_core.intake import intake_checklist
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError
from taxfill_web.countries import COUNTRIES, code_of
from taxfill_web.errors import ApiError
from taxfill_web.interview import load
from taxfill_web.questions import MARKERS

router = APIRouter()


class DocumentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    owner: str = "taxpayer"
    payer: str | None = None
    # Read by core. Checked here, a refusal would name the box, and a box name is the client's own text.
    boxes: dict[str, Any] = {}


class NewDocumentIn(DocumentIn):
    kind: str


class ChangedDocumentIn(DocumentIn):
    revision: str


@contextlib.contextmanager
def _opened(request: Request, row_id: str) -> Iterator[Workspace]:
    """The return, and core's refusals as this app's errors. ``problems`` has every reason, the code is the first."""
    with request.app.state.library.opened(row_id) as ws:
        try:
            yield ws
        except EnteredDocumentError as exc:
            problems = [p.model_dump() for p in exc.problems]
            raise ApiError(422, problems[0]["code"], **{**problems[0]["params"], "problems": problems}) from None
        except EnteredDocumentNotFound:
            raise ApiError(404, "not_found") from None
        except WorkspaceConflictError:
            raise ApiError(409, "changed_elsewhere") from None
        except WorkspaceVersionError:
            raise ApiError(409, "newer_schema") from None


def _from_page(kind: str, boxes: dict[str, Any]) -> dict[str, Any]:
    """The page has a list of countries and sends a code. What is stored is the English name, which Schedule B prints: the
    browsers do not agree on one ("China", "China mainland")."""
    code = boxes.get("country")
    return {**boxes, "country": COUNTRIES[code]} if kind in BANKS_ABROAD and isinstance(code, str) and code in COUNTRIES else boxes


def _to_page(document: EnteredDocument) -> dict[str, Any]:
    out = document.model_dump(mode="json")
    if document.kind in BANKS_ABROAD and (name := out["boxes"].get("country")):
        out["boxes"]["country"] = code_of(name) or name
    return out


def _now() -> str:
    return datetime.now().astimezone().isoformat()


@router.get("/api/document-kinds")
def get_kinds() -> list[dict]:
    """``covered``: whether TaxFill works out a return with one. A kind that it only keeps is said before anything is typed."""
    covered = _covered()
    return [{**kind, "covered": kind["kind"] in covered} for kind in document_kinds()]


def _covered() -> set[str]:
    return {kind for scope in scopes() for kind in scope.documents}


@router.get("/api/returns/{row_id}/documents")
def get_documents(row_id: str, request: Request) -> dict:
    with _opened(request, row_id) as ws:
        facts, _ = load(ws, request.app.state.today())
        entered, told = list_documents(ws), (ws.load_interview() or {}).get("return_answers") or {}
        required = intake_checklist(facts.model(), tax_year=ws.year).required_documents
    # "Yes, I had Marketplace insurance" is a row that says the form is missing. Once the form is there, it is not.
    have = {d.kind for d in required if d.status == "have"}
    answers = {kind for kind, _ in MARKERS.values()}
    papers = [FactDocument(id=d.id, kind=d.kind, owner=d.owner, payer=d.payer, boxes=d.boxes) for d in entered]
    covered = _covered()
    not_covered = [d.id for d in papers if d.kind not in covered or taxed_scholarship(ws.year, d)]
    return {"documents": [_to_page(d) for d in entered], "replaced": replaced(papers, told), "not_covered": not_covered, "required": [
        {"kind": d.kind, "status": d.status} for d in required
        if not (d.kind in answers and d.kind in have and d.status == "missing")]}


@router.post("/api/returns/{row_id}/documents", status_code=201)
def post_document(row_id: str, body: NewDocumentIn, request: Request) -> dict:
    with _opened(request, row_id) as ws:
        load(ws, request.app.state.today())  # a damaged profile stops the change
        return _to_page(create_document(ws, kind=body.kind, owner=body.owner, payer=body.payer,
                                        boxes=_from_page(body.kind, body.boxes), now=_now()))


@router.put("/api/returns/{row_id}/documents/{doc_id}")
def put_document(row_id: str, doc_id: str, body: ChangedDocumentIn, request: Request) -> dict:
    with _opened(request, row_id) as ws:
        load(ws, request.app.state.today())
        kind = next((d.kind for d in list_documents(ws) if d.id == doc_id), "")
        return _to_page(update_document(ws, doc_id, revision=body.revision, owner=body.owner, payer=body.payer,
                                        boxes=_from_page(kind, body.boxes), now=_now()))


@router.delete("/api/returns/{row_id}/documents/{doc_id}", status_code=204)
def remove_document(row_id: str, doc_id: str, request: Request) -> Response:
    with _opened(request, row_id) as ws:
        load(ws, request.app.state.today())
        delete_document(ws, doc_id, now=_now())
    return Response(status_code=204)
