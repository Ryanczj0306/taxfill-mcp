"""What the web app keeps for itself: a small SQLite file per year folder and a settings file in the workspace root.

Interface state only, never a name, an SSN, a bank number or an amount: the returns stay in the workspace files that
the CLI and the MCP server read too. Purging the year removes the SQLite file with it.
"""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from taxfill_core.workspace import WEB_STATE_NAME, _write_text

SETTINGS_NAME = ".web-settings.json"
SCHEMA_VERSION = 1
KINDS = ("new", "checkup", "amend")
LANGUAGES = ("zh", "en")


def make_root(root: Path) -> None:
    """The workspace folder, owner-only when this creates it; an existing one is the user's and keeps its mode."""
    root.mkdir(mode=0o700, parents=True, exist_ok=True)


# What SQLite reports for a file that is damaged, is not a database, or lacks our table or one of its columns.
_UNUSABLE = {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_ERROR}
# Seconds to wait for another program that holds the file. TaxFill's own writes meet at the year's lock.
_WAIT = 1.0


class YearStore:
    """The interface state of one year. Callers that write hold the year's workspace lock; reading needs no lock."""

    def __init__(self, year_root: Path) -> None:
        self.path = year_root / WEB_STATE_NAME

    @contextlib.contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        # Created here, not by SQLite, for the mode; SQLite gives its journal the mode of the database. Never behind a link.
        os.close(os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600))
        db = sqlite3.connect(self.path, timeout=_WAIT, isolation_level=None)
        try:
            db.execute("PRAGMA secure_delete = ON")
            db.execute("BEGIN IMMEDIATE")  # the table, its version and the row are committed together; close() rolls back
            if db.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                raise sqlite3.DatabaseError("written by a newer TaxFill")
            # `created` is the return's own timestamp: a row left behind by a purge elsewhere no longer matches a later
            # return with the same id.
            db.execute("CREATE TABLE IF NOT EXISTS returns (return_id TEXT PRIMARY KEY, "
                       "kind TEXT NOT NULL CHECK (kind IN ('new', 'checkup', 'amend')), "
                       "created TEXT NOT NULL)")
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            yield db
            db.execute("COMMIT")
        finally:
            db.close()

    def interrupted(self) -> bool:
        """A write that was killed left its journal. SQLite undoes that write before it reads the file again, which it
        cannot do for :meth:`kinds`."""
        return self.path.is_file() and self.path.with_name(self.path.name + "-journal").is_file()

    def recover(self) -> None:
        """Open the file once as SQLite wants it for that. The caller holds the year's lock."""
        if self.interrupted():
            with contextlib.suppress(sqlite3.Error, OSError):
                db = sqlite3.connect(f"{self.path.absolute().as_uri()}?mode=rw", uri=True, timeout=_WAIT)
                try:
                    db.execute("SELECT count(*) FROM sqlite_master").fetchone()
                finally:
                    db.close()

    def kinds(self) -> dict[tuple[str, str], str]:
        """``{(return_id, created): kind}``. A missing or unreadable file means nothing is known, not an error.

        Opened read-only: a list must not create or write a file that a purge is removing.
        """
        if not self.path.is_file():
            return {}
        try:
            db = sqlite3.connect(f"{self.path.absolute().as_uri()}?mode=ro", uri=True, timeout=_WAIT)
            try:
                return {(rid, created): kind for rid, created, kind in
                        db.execute("SELECT return_id, created, kind FROM returns")}
            finally:
                db.close()
        except (sqlite3.Error, OSError):
            return {}

    def remember(self, return_id: str, kind: str, created: str) -> None:
        """Best effort, for ``meta.json`` has the kind too. A file that cannot be used is replaced: it holds nothing but this.
        One that is held, locked away or of a newer version is left as it is."""
        with contextlib.suppress(sqlite3.Error, OSError):
            try:
                self._insert(return_id, kind, created)
            except sqlite3.DatabaseError as exc:
                if getattr(exc, "sqlite_errorcode", 0) & 0xFF not in _UNUSABLE:
                    raise
                for suffix in ("-journal", "-wal", "-shm", ""):
                    self.path.with_name(self.path.name + suffix).unlink(missing_ok=True)
                self._insert(return_id, kind, created)

    def _insert(self, return_id: str, kind: str, created: str) -> None:
        with self._writing() as db:
            db.execute("INSERT OR REPLACE INTO returns (return_id, kind, created) VALUES (?, ?, ?)",
                       (return_id, kind, created))

    def forget(self, return_id: str) -> None:
        """Best effort, after the return itself is gone: a row that is left matches no return."""
        if self.path.is_file():
            with contextlib.suppress(sqlite3.Error, OSError), self._writing() as db:
                db.execute("DELETE FROM returns WHERE return_id = ?", (return_id,))


class Settings:
    """Settings of the workspace, not of a year, so they live beside the year folders."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.path = root / SETTINGS_NAME

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            data = None
        language = data.get("language") if isinstance(data, dict) else None
        return {"language": language if language in LANGUAGES else None}

    def save(self, language: str | None) -> dict:
        make_root(self.root)
        _write_text(self.path, json.dumps({"language": language}))
        return {"language": language}
