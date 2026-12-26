"""What happened to each return, from what is on disk: when it was made, changed, checked, exported and sent, and the
amounts apart. What cannot be read is said by its code, and nothing stands in its place."""
from __future__ import annotations

from datetime import date
from typing import Any

from taxfill_core.checkup import Checkup
from taxfill_core.filed_return import FiledReturnError
from taxfill_core.return_review import Review, ReviewError, forms_revision, load_review
from taxfill_core.workspace import Workspace, WorkspaceMissingError, WorkspaceVersionError
from taxfill_web.checkup_view import _return_totals, money
from taxfill_web.errors import ApiError
from taxfill_web.interview import readable
from taxfill_web.library import Library, _meta, _when, goals, outdated
from taxfill_web.packets import read, work_out

# What an event can be, and its params. Every one has ``at``: a moment, or the day the person gave for it.
EVENT_CODES: dict[str, tuple[str, ...]] = {
    "made": (), "changed": (), "checked": ("items",), "exported": ("goal", "stamp", "sheets", "outdated"),
    "sent": (), "paid": ("amount", "interest", "kind")}
AMOUNTS = ("as_filed", "irs_adjusted", "recomputed", "paid", "interest", "refund_received", "refund_offset")
MOST_KEPT = 200


class History:
    """``kept``: the amounts of each return by what they rest on, because working them out takes a tenth of a second."""

    def __init__(self, library: Library) -> None:
        self.library = library
        self.kept: dict[tuple[str, str], dict[str, Any]] = {}
        self._gone: set[str] = set()  # deleted returns: one that was still being read is not kept afterwards

    def rows(self, today: date) -> list[dict[str, Any]]:
        out = []
        for ws, row in self.library.each():
            try:
                out.append(self._one(ws, row, today))
            except WorkspaceMissingError:  # deleted since the list was read
                pass
        return out

    def forget(self, row_id: str) -> None:
        self._gone.add(row_id)
        for key in [k for k in list(self.kept) if k[0] == row_id]:
            self.kept.pop(key, None)

    def _one(self, ws: Workspace, row: dict[str, Any], today: date) -> dict[str, Any]:
        out: dict[str, Any] = {"return": row, "events": [], "amounts": None, "problems": []}
        key = given = None
        with ws.locked():
            if not ws.exists():
                raise WorkspaceMissingError
            if ws.links():
                return {**out, "problems": ["folder_is_link"]}
            events = _of_the_folder(_meta(ws))
            try:
                with readable(ws):
                    pass
                events += _of_the_review(ws, load_review(ws))
                key = (row["id"], forms_revision(ws, today=today).figures)
            except ReviewError:
                out["problems"].append("review_damaged")
            except WorkspaceVersionError:
                out["problems"].append("newer_schema")
            except ApiError as error:
                out["problems"].append(error.code)
            if goals(row["kind"], ws.year) and key not in self.kept and not {"newer_schema", "answers_damaged"} & {*out["problems"]}:
                try:
                    given = read(ws, row["kind"], today)
                except ApiError as error:
                    out["problems"].append(error.code)
                except FiledReturnError:
                    out["problems"].append("filed_damaged")
                except WorkspaceVersionError:
                    out["problems"].append("newer_schema")
        found = self.kept.get(key) if key else None
        if given is not None:
            found = _amounts(row["kind"], ws.year, given, today)
            if key and row["id"] not in self._gone:
                while len(self.kept) >= MOST_KEPT:
                    self.kept.pop(next(iter(self.kept)), None)
                self.kept[key] = found
                if row["id"] in self._gone:  # just now
                    self.kept.pop(key, None)
        if found is not None:
            events += found["events"]
            out["amounts"] = found["amounts"]
        return {**out, "events": sorted(events, key=lambda e: _moment(e["at"]), reverse=True)}


def _moment(at: str) -> float:
    found = _when(at)
    return found.timestamp() if found else 0.0


def _event(code: str, at: Any, **params: Any) -> list[dict[str, Any]]:
    return [{"code": code, "at": at, "params": params}] if _when(at) else []


def _of_the_folder(meta: dict[str, Any]) -> list[dict[str, Any]]:
    created, updated = meta.get("created"), meta.get("updated")
    return _event("made", created) + (_event("changed", updated) if updated != created else [])


def _of_the_review(ws: Workspace, stored: Review) -> list[dict[str, Any]]:
    """``outdated``: of a file that could be signed. Nobody mails the others."""
    looked = [cell.at for lines in stored.checked.values() for cell in lines.values() if _when(cell.at)]
    return (_event("checked", max(looked, key=_moment), items=len(looked)) if looked else []) + [
        event for made in stored.exports for event in _event(
            "exported", made.at, goal=made.goal, stamp=made.reasons, sheets=made.sheets,
            outdated=not made.reasons and outdated(ws, stored, made))]


def _amounts(kind: str, year: int, given: Any, today: date) -> dict[str, Any]:
    made = work_out(kind, "compare" if kind != "new" else goals(kind, year)[0], year, given, today)
    if kind == "new":
        done = made.computed
        recomputed = None if done is None else {"outcome": {"kind": done.outcome.kind, "amount": money(done.outcome.amount)}}
        return {"events": [], "amounts": {**dict.fromkeys(AMOUNTS), "recomputed": recomputed}}
    told = given.record.history
    events = _event("sent", told.filed_on)
    for paid in told.payments or ():
        events += _event("paid", paid.paid_on, amount=paid.amount, interest=paid.interest, kind=paid.kind)
    return {"events": events, "amounts": _apart(made.checked)}


def _apart(result: Checkup) -> dict[str, Any]:
    totals = result.totals
    return {**{name: _return_totals(getattr(totals, name)) for name in AMOUNTS[:3]},
            **{name: money(getattr(totals, name)) for name in AMOUNTS[3:]}}


__all__ = ["AMOUNTS", "EVENT_CODES", "History"]
