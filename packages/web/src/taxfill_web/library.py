"""The returns of a workspace: what is on disk, joined with the web app's own state.

A return the CLI or an MCP agent made is listed like any other. The ids given out are looked up in this list and never
become part of a path.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from taxfill_core.compute.years import ESTIMATE_YEARS, RETURN_YEARS
from taxfill_core.datadir import knowledge_dir
from taxfill_core.fetch import default_cache_dir
from taxfill_core.knowledge import provisional_marker
from taxfill_core.packet_pdf import clear_work
from taxfill_core.return_review import Export, Review, export_grounds
from taxfill_core.workspace import (
    DEFAULT_RETURN,
    WEB_STATE_NAME,
    Workspace,
    WorkspaceBusyError,
    WorkspaceMissingError,
    scrub_file,
)
from taxfill_web.errors import ApiError
from taxfill_web.store import KINDS, SETTINGS_NAME, YearStore, make_root

_YEAR = re.compile(r"(19|20)[0-9]{2}|2100")
WORK_FOLDER = ".work"  # in a return's folder, with the number of this app, for as long as its forms are typeset


def goals(kind: str, year: int) -> tuple[str, ...]:
    """What the forms of a return can be for, the usual one first. None: nothing is worked out for that year."""
    if kind == "new":
        return ("file",) if year in RETURN_YEARS else ("estimate",) if year in ESTIMATE_YEARS else ()
    return () if year not in RETURN_YEARS else ("amend", "compare") if kind == "amend" else ("compare", "amend")


def _meta(ws: Workspace) -> dict:
    try:
        data = json.loads(ws.meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _when(value: object) -> datetime | None:
    """The CLI and the MCP server write local time without a zone; anything unreadable is no date."""
    try:
        return datetime.fromisoformat(value).astimezone()  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _has_files(folder: Path) -> bool:
    try:
        return any(not p.name.startswith(".") for p in folder.iterdir())
    except OSError:
        return False


def _kinds(ws: Workspace) -> dict[tuple[str, str], str]:
    """What the year's SQLite file says, after a killed write was undone, which needs the year's lock."""
    store = YearStore(ws.year_root)
    if store.interrupted():
        with contextlib.suppress(WorkspaceBusyError, WorkspaceMissingError), ws.locked(timeout=1.0):
            store.recover()
    return store.kinds()


def _kind(ws: Workspace, meta: dict, kinds: dict[tuple[str, str], str]) -> str:
    """What the person made this return for. ``meta.json`` says it. For a return made before it did, or whose file is
    damaged, the SQLite file may, and the id does: it starts with the kind. Only a checkup has a filed return."""
    said = meta.get("kind")
    if said in KINDS:
        return said
    known = kinds.get((ws.return_id, str(meta.get("created", ""))))
    by_id = next((kind for kind in KINDS if ws.return_id.startswith(f"{kind}-")), "checkup" if ws.filed_path.is_file() else "new")
    return known or by_id


def _reviewed(ws: Workspace) -> Review:
    """What was looked at and exported, read without the year's lock: a list of returns waits for no other program. A damaged
    file affects its own row only."""
    try:
        data = None if ws.links() else ws.load_review()
        return Review.model_validate({key: value for key, value in (data or {}).items() if key != "schema"})
    except (OSError, ValueError, AttributeError, TypeError, RecursionError):
        return Review()


def stage(ws: Workspace, stored: Review) -> str:
    """The furthest thing on disk. It says what exists, never that it is right."""
    if _has_files(ws.drafts_dir):
        return "drafts"
    try:
        if ws.positions():
            return "positions"
    except (OSError, ValueError, TypeError, RecursionError):  # a damaged file affects its own row only
        pass
    if stored.exports:
        return "exported"
    if stored.checked:
        return "checked"
    if ws.filed_path.is_file():
        return "filed"
    if _has_files(ws.documents_dir):
        return "documents"
    return "profile" if ws.profile_path.is_file() else "empty"


def outdated(ws: Workspace, stored: Review, made: Export) -> bool:
    """Whether something it was printed from is another now, so that nobody mails it. True too where that cannot be told."""
    try:
        return made.grounds != export_grounds(ws, stored)
    except (OSError, ValueError):
        return True


def to_sign(ws: Workspace, stored: Review) -> dict | None:
    """The last file that a person can sign, no page of which is marked: when it was made, and whether it is out of date."""
    made = max((made for made in stored.exports if not made.reasons), key=lambda made: _when(made.at) or datetime.min.astimezone(), default=None)
    return None if made is None else {"at": made.at, "outdated": outdated(ws, stored, made)}


class Library:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._writing = threading.Lock()  # one create or delete at a time; other programs meet the year's lock
        self._years: list[dict] | None = None

    def supported_years(self) -> list[dict]:
        if self._years is None:
            found = sorted((int(p.stem) for p in (knowledge_dir() / "federal").glob("[0-9][0-9][0-9][0-9].yaml")),
                           reverse=True)
            if not found:  # an empty list would say that no year is supported
                raise FileNotFoundError("the rules of the years are not there")
            self._years = [{"year": y, "status": "filing" if provisional_marker("federal", y) is None
                            else "planning_only", "checkup": y in RETURN_YEARS,
                            "goal": next(iter(goals("new", y)), None)} for y in found]
        return self._years

    # ── reading ──────────────────────────────────────────────────────────────
    def _in_place(self, folder: Path) -> bool:
        """False when the folder, or one between it and the workspace, is a link. What it points to is not this app's
        to list, and a purge would destroy it."""
        return os.path.realpath(folder) == os.path.join(os.path.realpath(self.root), folder.relative_to(self.root))

    def _found(self) -> list[tuple[Workspace, dict]]:
        try:
            years = [int(p.name) for p in self.root.iterdir() if _YEAR.fullmatch(p.name) and p.is_dir()]
        except FileNotFoundError:
            return []
        rows = []
        for year in years:
            default = Workspace(self.root, year)
            if not self._in_place(default.year_root):
                continue
            kinds = _kinds(default)
            for return_id in default.return_ids():
                ws = Workspace(self.root, year, return_id)
                if self._in_place(ws.root):
                    rows.append((ws, self._row(ws, kinds)))
        return rows

    def each(self) -> list[tuple[Workspace, dict]]:
        """The returns with their rows, the last changed first. The caller takes the lock of each year."""
        def order(found: tuple[Workspace, dict]) -> tuple[float, int]:
            updated = _when(found[1]["updated"])
            return (updated.timestamp() if updated else 0.0, found[1]["year"])

        return sorted(self._found(), key=order, reverse=True)

    def clear_work(self) -> None:
        """What a killed export left in a return's work folder: forms with the person's details."""
        with contextlib.suppress(OSError):
            for ws, _ in self._found():
                for folder in ws.root.glob(f"{WORK_FOLDER}*"):
                    with contextlib.suppress(OSError, ValueError):  # one that is no work folder stays as it is
                        clear_work(folder)

    def _row(self, ws: Workspace, kinds: dict[tuple[str, str], str]) -> dict:
        meta = _meta(ws)
        created = str(meta.get("created", ""))
        # `created` is in the id, so an old page cannot delete a later return that took the same place.
        digest = hashlib.sha256(f"{ws.year}\0{ws.return_id}\0{created}".encode("utf-8", "replace")).hexdigest()
        updated, stored = _when(meta.get("updated")), _reviewed(ws)
        signed = to_sign(ws, stored)
        return {
            "id": f"r_{digest[:24]}",
            "year": ws.year,
            "return_id": ws.return_id,
            "kind": _kind(ws, meta, kinds),
            "stage": stage(ws, stored),
            "exported": signed and signed["at"],
            "outdated": signed is not None and signed["outdated"],
            "documents": len(ws.entered_ids()),
            "updated": updated.isoformat(timespec="seconds") if updated else None,
        }

    def rows(self) -> list[dict]:
        return [row for _, row in self.each()]

    # ── writing ──────────────────────────────────────────────────────────────
    def create(self, year: int, kind: str) -> dict:
        status = {y["year"]: y["status"] for y in self.supported_years()}.get(year)
        if status is None:
            raise ApiError(422, "year_not_supported")
        if status == "planning_only" and kind != "new":  # nothing has been filed for it yet
            raise ApiError(422, "kind_not_available")
        if kind == "amend" and year not in RETURN_YEARS:  # its forms could never be made
            raise ApiError(422, "year_not_supported")
        with self._writing:
            make_root(self.root)
            default = Workspace(self.root, year)
            if not self._in_place(default.year_root / "returns"):
                raise ApiError(409, "folder_is_link")
            default.year_root.mkdir(mode=0o700, exist_ok=True)  # the lock file needs the folder
            with default.locked():
                return_id = self._free_id(default, kind)
                created = datetime.now().astimezone().isoformat()
                YearStore(default.year_root).remember(return_id, kind, created)  # first: a row with no return is ignored
                return self._row(Workspace.open(self.root, year, now=created, return_id=return_id, kind=kind), {})

    @staticmethod
    def _free_id(default: Workspace, kind: str) -> str:
        """``default`` is the return the CLI and the MCP server open, so only a new return may take it."""
        if kind == "new" and not default.exists():
            return DEFAULT_RETURN
        n = 1
        while (default.year_root / "returns" / f"{kind}-{n}").exists():
            n += 1
        return f"{kind}-{n}"

    @contextlib.contextmanager
    def opened(self, row_id: str) -> Iterator[Workspace]:
        """The return with this id, under its year's lock, for reading, changing or deleting it. One with a link in the place
        of a file or folder of its own is refused: what is written through it would survive the deletion."""
        ws = next((ws for ws, row in self._found() if row["id"] == row_id), None)
        if ws is None:
            raise ApiError(404, "not_found")
        try:
            with ws.locked():
                # Another program may have replaced the return while this waited for the lock.
                if not (ws.exists() and self._in_place(ws.root) and self._row(ws, {})["id"] == row_id):
                    raise ApiError(404, "not_found")
                if ws.links():
                    raise ApiError(409, "folder_is_link")
                yield ws
        except WorkspaceMissingError:
            raise ApiError(404, "not_found") from None

    @staticmethod
    def kind(ws: Workspace) -> str:
        """What the person made this return for. The caller holds the lock."""
        return _kind(ws, _meta(ws), _kinds(ws))

    def delete(self, row_id: str) -> None:
        with self._writing, self.opened(row_id) as ws:
            for pause in (0, 0.05, 0.2, 0.5, 1):  # its forms may be in the making, which ends when it finds the return gone
                time.sleep(pause)
                ws.purge_return()
                if not _left(ws):
                    break
            else:  # the core purge skips a folder it cannot remove; do not call that deleted
                raise OSError("the return could not be removed completely")
            YearStore(ws.year_root).forget(ws.return_id)

    def delete_all(self) -> None:
        """Every return, then what is left of TaxFill itself: the notes about the years, the settings and the official blank
        forms. A file that is none of these is the person's own and stays, with the folder it is in. The first return that
        cannot be deleted is raised at the end; the others are gone by then."""
        failed: Exception | None = None
        for row in self.rows():
            try:
                self.delete(row["id"])
            except (ApiError, OSError, WorkspaceBusyError) as exc:
                failed = failed or exc
        with self._writing, contextlib.suppress(FileNotFoundError):
            for folder in [p for p in self.root.iterdir() if _YEAR.fullmatch(p.name) and p.is_dir() and self._in_place(p)]:
                if all(p.name in (".lock", ".DS_Store") or p.name.startswith(WEB_STATE_NAME) or _empty_returns(p) for p in folder.iterdir()):
                    Workspace(self.root, int(folder.name)).purge()
            if failed is None:
                scrub_file(self.root / SETTINGS_NAME)
                blanks = self.root / ".cache" / "blanks"
                if default_cache_dir() == blanks and self._in_place(blanks):  # elsewhere it is not only this workspace's
                    shutil.rmtree(blanks, ignore_errors=True)
                for folder in (blanks.parent, self.root):
                    with contextlib.suppress(OSError):  # not empty: something in it is the person's own
                        folder.rmdir()
        if failed is not None:
            raise failed


def _empty_returns(path: Path) -> bool:
    return path.name == "returns" and path.is_dir() and not path.is_symlink() and not any(path.iterdir())


def _left(ws: Workspace) -> bool:
    """Whether anything of the return is still there. The default return's folder also holds what belongs to the year."""
    if ws.return_id != DEFAULT_RETURN:
        return ws.root.exists()
    return any(p.name not in (".lock", "returns") and not p.name.startswith(WEB_STATE_NAME) for p in ws.root.iterdir())
