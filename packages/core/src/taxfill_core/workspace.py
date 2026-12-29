"""Resumable on-disk workspace — dev plan section 2.

A filing spans days and tools; the workspace makes it durable and auditable
without any account or cloud. Everything lives under one directory the user owns:

    <root>/<year>/
      profile.json          the intake Profile (answers + provenance)
      positions.json        every decided position with its authority (the audit data)
      interview.json        the questionnaire's answers the profile has no field for (trips, "I don't know")
      filed.json            the return as it was filed, and what happened to it afterwards (filed_return.py)
      review.json           what the person has checked on the finished forms (return_review.py)
      states.json           the answers that only a state's return asks (compute/states/answers.py)
      documents/            source docs the user provided (W-2s, 1099s, …)
      documents/entered/    box values the user typed in, one JSON file per document (entered_documents.py)
      drafts/               filled PDFs produced for review
      RECONCILIATION.md     generated: every position and the source backing it
      CHECKLIST.md          generated: what is still open / unverified
      meta.json             tax year, created/updated timestamps, and what the web app made the return for ("kind")

Two invariants carry the project ethos onto disk:

* **No position without authority.** :class:`Position` requires a citation; one
  recorded without a confirmed source is forced to ``status="unverified"`` and
  called out in both generated files — never silently treated as settled.
* **Purge on demand.** :meth:`Workspace.purge` overwrites every file's bytes
  before unlinking so a user can wipe a return's PII. This is best-effort: on
  copy-on-write filesystems (APFS/Btrfs/ZFS) and wear-leveled SSDs the original
  blocks may survive — see :meth:`Workspace.purge` for the honest guarantee.

Several programs may have one workspace open (an MCP agent, the CLI, the local web
app), so every write is atomic (a reader sees the old file or the new one, never half
of one), every read-modify-write holds the workspace lock and refuses a workspace that a
newer TaxFill wrote, text is UTF-8 on every platform, and the year directory is readable
by its owner only. A second return for the
same year (say, the return as filed beside the recomputed one) lives in
``<root>/<year>/returns/<id>/`` with this same layout; purging the year purges it too.

Timestamps are caller-supplied (``now`` strings) so the module stays pure and the
MCP layer / CLI can pass the wall clock.
"""
from __future__ import annotations

import contextlib
import errno
import functools
import hashlib
import json
import locale
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from taxfill_core.datadir import user_path
from taxfill_core.knowledge import Citation

__all__ = [
    "Position",
    "WorkspaceMeta",
    "Workspace",
    "WorkspaceBusyError",
    "WorkspaceConflictError",
    "WorkspaceMissingError",
    "WorkspaceVersionError",
    "default_workspace_root",
    "scrub_file",
]


WORKSPACE_ROOT_ENV = "TAXFILL_WORKSPACE"

SCHEMA_VERSION = 1
INTERVIEW_SCHEMA = 1  # interview.json and documents/entered/*.json carry their own "schema"
ENTERED_SCHEMA = 1
FILED_SCHEMA = 1  # filed.json
REVIEW_SCHEMA = 1  # review.json
STATES_SCHEMA = 1  # states.json
DEFAULT_RETURN = "default"
_RETURN_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_ENTERED_ID = re.compile(r"d_[0-9a-f]{16}")
# _write_text's temporary names, for the files written under the year's lock.
_LEFTOVER = re.compile(r"\.(?:meta|profile|positions|interview|scenarios|filed|review|d_[0-9a-f]{16})\.json\.[^.]+\.tmp")
_LOCK_NAME = ".lock"
_LOCK_TIMEOUT_S = 10.0
WEB_STATE_NAME = "web.sqlite3"  # the web app's interface state for the whole year; SQLite adds suffixes to the name
_WINDOWS = os.name == "nt"
_REPLACE_TIMEOUT_S = 2.0


class WorkspaceBusyError(RuntimeError):
    """Another program held the workspace lock for the whole wait."""


class WorkspaceConflictError(RuntimeError):
    """The profile on disk is not the revision the caller read, so saving would drop someone's change."""


class WorkspaceMissingError(FileNotFoundError):
    """The return's folder is not there: never opened, or purged by another program since."""


class WorkspaceVersionError(ValueError):
    """A newer TaxFill wrote this workspace."""


# ── file primitives ──────────────────────────────────────────────────────────
def scrub_file(path: Path) -> None:
    """Overwrite a file, then remove it: best effort, see :meth:`Workspace.purge`. Of a link only the link goes."""
    try:
        size = path.stat().st_size if path.is_file() and not path.is_symlink() else 0
        if size:
            with open(path, "r+b", buffering=0) as fh:
                fh.write(os.urandom(size))
                fh.flush()
                os.fsync(fh.fileno())
    except OSError:
        pass
    path.unlink(missing_ok=True)


def _read_text(path: Path) -> str:
    """UTF-8 text. A file an earlier release wrote in the platform's own encoding (it named
    none, so a Windows code page) is still read; the next save rewrites it as UTF-8."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False))


def _replace(source: str, target: Path) -> None:
    """``os.replace``. Windows refuses it while another program has the target open for a read, so there it is retried."""
    deadline = time.monotonic() + _REPLACE_TIMEOUT_S
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if not _WINDOWS or time.monotonic() >= deadline:
                raise
        time.sleep(0.02)


def _write_text(path: Path, text: str) -> None:
    """Replace ``path`` atomically with owner-only UTF-8 text, through a symlink if it is one."""
    target = Path(os.path.realpath(path))
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")  # mode 0600
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(text.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        _replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _try_lock(fd: int) -> bool:
    """One non-blocking try at an exclusive lock. True also where the filesystem has no locks."""
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import errno
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
            return False
        if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOLCK, errno.ENOSYS):
            return True
        raise
    return True


class _LockState:
    """This process's hold on one lock file: a re-entrant thread lock and the open descriptor."""

    def __init__(self) -> None:
        self.thread = threading.RLock()
        self.depth = 0
        self.fd = -1
        self.purged = False  # the whole year was purged under this hold


_LOCKS: dict[str, _LockState] = {}
_LOCKS_GUARD = threading.Lock()


def _acquire_file(path: Path, deadline: float) -> int:
    while True:
        try:
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as exc:
            # macOS answers EINVAL while the folder is being removed; the next try finds it gone or made again.
            if exc.errno != errno.EINVAL or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)
            continue
        try:
            if _try_lock(fd):
                # A purge may have unlinked the file while this call waited: a lock on the old inode guards nothing.
                try:
                    current = os.stat(path)
                except FileNotFoundError:
                    current = None
                held = os.fstat(fd)
                if current is not None and (current.st_dev, current.st_ino) == (held.st_dev, held.st_ino):
                    return fd
        except BaseException:
            os.close(fd)
            raise
        os.close(fd)
        if time.monotonic() >= deadline:
            raise WorkspaceBusyError("another program is saving to this tax workspace; try again in a moment")
        time.sleep(0.02)


def default_workspace_root() -> Path:
    """Where the workspace lives when the caller does not say.

    Resolution order:

    1. the ``TAXFILL_WORKSPACE`` environment variable, when set;
    2. ``./taxfill-workspace`` — ONLY when it already exists (backward
       compatibility: earlier releases resolved the relative default against
       whatever the process cwd happened to be, and existing users' data must
       stay findable);
    3. ``~/taxfill-workspace`` — an ABSOLUTE, visible, user-owned location.

    Why 3 matters: the MCP server's cwd is chosen by the CLIENT (Claude
    Desktop, an IDE), not the user. A relative default meant SSN-bearing
    profile.json files landed wherever the client happened to launch from —
    unfindable by the user, missed by ``taxfill purge``, and a hard crash on a
    read-only cwd. The server, the CLI and ``purge`` all resolve through THIS
    function, so what one writes the other can always wipe. Deliberately NOT a
    hidden dotdir: the product's promise is "you keep your data", so the data
    lives somewhere the user can see.
    """
    env = os.environ.get(WORKSPACE_ROOT_ENV)
    if env:
        # An MCP client's JSON `env` block passes "~/taxes" through unexpanded (Phase K JK28).
        return user_path(env)
    legacy = Path("taxfill-workspace")
    if legacy.is_dir():
        return legacy.absolute()  # results name absolute paths (Phase K JK28 final review, 2026-10-23)
    return Path.home() / "taxfill-workspace"



class Position(BaseModel):
    """One decided line/topic and the authority that backs it — a reconciliation row."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(description="What was decided, e.g. 'Form 1040 standard deduction' or 'Treaty Art. 20(c)'.")
    value: str = Field(description="The figure or decision, as it will appear on the return.")
    citation: Citation | None = Field(default=None, description="The authoritative source. Absent => unverified.")
    rationale: str = Field(default="", description="Why this position (one or two sentences).")
    references: list[str] = Field(default_factory=list, description="Forms/lines this touches, e.g. ['f1040.12', 'sched_a'].")
    status: str = Field(default="decided", description="decided | open | unverified")

    @field_validator("status")
    @classmethod
    def _known_status(cls, v: str) -> str:
        if v not in ("decided", "open", "unverified"):
            raise ValueError(f"status must be decided|open|unverified, got {v!r}")
        return v

    def model_post_init(self, _ctx) -> None:
        # The ethos on disk: a position with no citation is never "decided".
        if self.citation is None and self.status == "decided":
            object.__setattr__(self, "status", "unverified")


class WorkspaceMeta(BaseModel):
    """``extra``: what a front end keeps here about the return as a whole, the web app its ``kind``."""

    model_config = ConfigDict(extra="allow")

    tax_year: int
    created: str = ""
    updated: str = ""
    schema_version: int = 1


def _writes(method):
    """Run the whole method under :meth:`Workspace._writing`."""
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        with self._writing():
            return method(self, *args, **kwargs)
    return run


class Workspace:
    """A filing workspace for one tax year. Create/open, then save/record/generate/purge."""

    def __init__(self, base: Path, year: int, return_id: str = DEFAULT_RETURN):
        # Bound the year to an integer so str(year) can never carry a path separator
        # or '..' — the workspace dir name is then always a safe, local component.
        try:
            year = int(year)
        except (TypeError, ValueError):
            raise ValueError(f"year must be an integer, got {year!r}")
        if not 1900 <= year <= 2100:
            raise ValueError(f"year out of range (1900–2100): {year}")
        self.year = year
        # A tool's or the CLI's `root` may be "~/..." (Phase K JK28): a JSON argument is never shell-expanded.
        self.year_root = user_path(base) / str(year)
        # The id becomes a directory name, so only a plain lowercase slug is accepted.
        if not isinstance(return_id, str) or not _RETURN_ID.fullmatch(return_id):
            raise ValueError("return_id must be 1-64 lowercase letters, digits, '-' or '_', starting with a letter or digit")
        self.return_id = return_id
        self.root = self.year_root if return_id == DEFAULT_RETURN else self.year_root / "returns" / return_id

    # ── lifecycle ──────────────────────────────────────────────────────────
    @classmethod
    def open(cls, base: str | Path, year: int, *, now: str = "", return_id: str = DEFAULT_RETURN,
             kind: str | None = None) -> "Workspace":
        """Open the workspace for ``year`` under ``base``, creating the layout if new; a new one keeps ``kind``.

        The year directory is made owner-only (0700), an older one included; ``base`` itself is the
        user's folder and keeps its mode.
        """
        ws = cls(Path(base), year, return_id)
        deadline = time.monotonic() + _LOCK_TIMEOUT_S
        while True:
            try:
                ws.year_root.parent.mkdir(parents=True, exist_ok=True)
                ws.year_root.mkdir(mode=0o700, exist_ok=True)
                with ws.locked():
                    ws._create(now, kind)
                return ws
            except (FileNotFoundError, FileExistsError):
                # Another program made or removed one of the folders in between: start again. mkdir(exist_ok=True) answers
                # FileExistsError for a folder that was there and is gone when it looks.
                if ws._cannot_be_made() or time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)

    def _cannot_be_made(self) -> bool:
        """What no second try changes: a file or a dead link where a folder is to be, or a drive that is not there."""
        folders = (self.root, self.documents_dir, self.drafts_dir, self.year_root, *self.year_root.parents)
        return not Path(self.year_root.anchor).exists() or any(p.is_file() for p in folders) or any(
            p.is_symlink() and not p.exists() for p in (*folders, self.meta_path))

    def _create(self, now: str, kind: str | None = None) -> None:
        """The layout, where it is missing. The caller holds the lock, so no purge is half done."""
        for sub in (self.root, self.documents_dir, self.drafts_dir):
            sub.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            if self.year_root.stat().st_mode & 0o077:
                self.year_root.chmod(0o700)
        if not self.meta_path.exists():
            more = {} if kind is None else {"kind": kind}
            self._write_json(self.meta_path, WorkspaceMeta(tax_year=self.year, created=now, updated=now, **more).model_dump())
        self._check_version()

    def _check_version(self) -> None:
        if not self.meta_path.exists():
            return
        version = self._read_json(self.meta_path).get("schema_version", SCHEMA_VERSION)
        if isinstance(version, int) and version > SCHEMA_VERSION:
            raise WorkspaceVersionError(
                f"the {self.year} workspace was written by a newer TaxFill (schema {version}); update TaxFill to open it"
            )

    def return_ids(self) -> list[str]:
        """The returns saved for this year: the default one, when it exists, then the others by id."""
        try:
            entries = list((self.year_root / "returns").iterdir())
        except (FileNotFoundError, NotADirectoryError):
            entries = []
        named = sorted(p.name for p in entries if _RETURN_ID.fullmatch(p.name) and (p / "meta.json").exists())
        return ([DEFAULT_RETURN] if (self.year_root / "meta.json").exists() else []) + named

    @contextlib.contextmanager
    def locked(self, timeout: float = _LOCK_TIMEOUT_S) -> Iterator[None]:
        """Hold the year's lock across a read-modify-write. Re-entrant within a thread.

        One lock covers every return of the year, so a purge excludes them all. Raises
        :class:`WorkspaceMissingError` when the year has no folder.
        """
        path = self.year_root / _LOCK_NAME
        key = os.path.realpath(path)
        with _LOCKS_GUARD:
            state = _LOCKS.setdefault(key, _LockState())
        deadline = time.monotonic() + timeout
        if not state.thread.acquire(timeout=timeout):
            raise WorkspaceBusyError("another program is saving to this tax workspace; try again in a moment")
        try:
            if state.depth == 0:
                try:
                    state.fd = _acquire_file(path, deadline)
                except FileNotFoundError:
                    raise WorkspaceMissingError(self._missing()) from None
            state.depth += 1
            try:
                yield
            finally:
                state.depth -= 1
                if state.depth == 0:
                    purged, state.purged = state.purged, False
                    if purged and not _WINDOWS:
                        self._remove_empty_year()
                    os.close(state.fd)  # closing releases the lock
                    state.fd = -1
                    if purged and _WINDOWS:  # which cannot remove the lock file while it is open
                        self._remove_empty_year()
        finally:
            state.thread.release()

    def _remove_empty_year(self) -> None:
        """Remove the lock file and then the folder, never a tree: another program may already be saving here again."""
        with contextlib.suppress(OSError):
            (self.year_root / _LOCK_NAME).unlink()
            self.year_root.rmdir()

    @contextlib.contextmanager
    def _writing(self) -> Iterator[None]:
        """The lock, for a write into a return that is still there and that this version can write."""
        with self.locked():
            if not self.root.is_dir():
                raise WorkspaceMissingError(self._missing())
            self._check_version()
            self._scrub_leftovers()
            yield

    def _scrub_leftovers(self) -> None:
        """What a killed write left behind: a whole copy of an answer or document file under a temporary name. The caller
        holds the lock, so no write of this kind is under way."""
        folders = [self.root] if self.documents_dir.is_symlink() or self.entered_dir.is_symlink() else [
            self.root, self.entered_dir]
        found = []
        for folder in folders:
            with contextlib.suppress(OSError):
                found += [p for p in folder.iterdir() if _LEFTOVER.fullmatch(p.name)]
        if found:
            self._scrub(found)

    def _missing(self) -> str:
        return (f"the {self.year} tax workspace is not there; if it was open, another program has purged it. "
                "Nothing was saved. Open it again to start a new one")

    def exists(self) -> bool:
        return self.meta_path.exists()

    # ── paths ──────────────────────────────────────────────────────────────
    @property
    def meta_path(self) -> Path: return self.root / "meta.json"
    @property
    def profile_path(self) -> Path: return self.root / "profile.json"
    @property
    def positions_path(self) -> Path: return self.root / "positions.json"
    @property
    def documents_dir(self) -> Path: return self.root / "documents"
    @property
    def entered_dir(self) -> Path: return self.documents_dir / "entered"
    @property
    def interview_path(self) -> Path: return self.root / "interview.json"
    @property
    def filed_path(self) -> Path: return self.root / "filed.json"
    @property
    def review_path(self) -> Path: return self.root / "review.json"
    @property
    def states_path(self) -> Path: return self.root / "states.json"
    @property
    def drafts_dir(self) -> Path: return self.root / "drafts"
    @property
    def reconciliation_path(self) -> Path: return self.root / "RECONCILIATION.md"
    @property
    def checklist_path(self) -> Path: return self.root / "CHECKLIST.md"
    @property
    def scenarios_path(self) -> Path: return self.root / "scenarios.json"

    def links(self) -> list[Path]:
        """The files of a person's answers, and the folders they are in, that are links. A purge removes a link and not
        what it leads to, so a program that promises to delete what it wrote uses none of them."""
        own = [self.meta_path, self.profile_path, self.interview_path, self.filed_path, self.review_path, self.states_path, self.documents_dir,
               self.entered_dir, self.drafts_dir]
        return [p for p in (*own, *(self.entered_path(i) for i in self.entered_ids())) if p.is_symlink()]

    # ── profile ──────────────────────────────────────────────────────────────
    def save_profile(self, profile: dict | BaseModel, *, now: str = "", expected_revision: str | None = None) -> None:
        """Save the whole profile. With ``expected_revision`` (from :meth:`profile_revision`, read
        before the edit) a profile someone else saved meanwhile is kept and this raises instead."""
        data = profile.model_dump(mode="json") if isinstance(profile, BaseModel) else profile
        with self._writing():
            if expected_revision is not None and self.profile_revision() != expected_revision:
                raise WorkspaceConflictError("the saved profile changed since it was read; reload it and apply the edit again")
            self._write_json(self.profile_path, data)
            self._touch(now)

    def profile_revision(self) -> str:
        """An opaque id of the profile file as it is now; "" when there is none."""
        return self._revision(self.profile_path)

    def load_profile(self) -> dict | None:
        if not self.profile_path.exists():
            return None
        self._check_readable()
        return self._read_json(self.profile_path)

    # ── the questionnaire (interview.json) ───────────────────────────────────
    def load_interview(self) -> dict | None:
        """The questionnaire's own file, or None. One a newer TaxFill wrote is refused."""
        return self._read_own(self.interview_path, INTERVIEW_SCHEMA)

    def answers_revision(self) -> str:
        """An opaque id of the profile and the questionnaire file together; "" when there is neither. Take it under
        :meth:`locked` with the two loads, so that it names what was read."""
        both = [self._revision(self.profile_path), self._revision(self.interview_path)]
        return hashlib.sha256(":".join(both).encode()).hexdigest() if any(both) else ""

    def save_answers(
        self, *, profile: dict | BaseModel | None = None, interview: dict | None = None,
        expected_revision: str | None = None, now: str = "",
    ) -> str:
        """Save either file or both under one lock and return the new :meth:`answers_revision`. A stale
        ``expected_revision`` changes neither. A kill between the two leaves the new questionnaire file beside the old
        profile, each whole."""
        with self._writing():
            if expected_revision is not None and self.answers_revision() != expected_revision:
                raise WorkspaceConflictError("the saved answers changed since they were read; reload them and answer again")
            if interview is not None:
                self._refuse_newer(self.interview_path, INTERVIEW_SCHEMA)
                self._write_json(self.interview_path, {**interview, "schema": INTERVIEW_SCHEMA})
            if profile is not None:
                self.save_profile(profile)
            self._touch(now)
            return self.answers_revision()

    # ── files that are replaced as a whole by who names their revision ───────
    def _refuse_link(self, path: Path) -> None:
        """A purge does not follow a link, so the file is neither read nor written through one."""
        if path.is_symlink():
            raise ValueError(f"{path.name} is a link; nothing was changed")

    def _load_whole(self, path: Path, schema: int) -> dict | None:
        self._refuse_link(path)
        return self._read_own(path, schema)

    def _save_whole(self, path: Path, schema: int, data: dict, what: str, expected_revision: str, now: str) -> str:
        with self._writing():
            self._refuse_link(path)
            if self._revision(path) != expected_revision:
                raise WorkspaceConflictError(f"{what} changed since it was read; reload it and apply the edit again")
            self._refuse_newer(path, schema)
            self._write_json(path, {**data, "schema": schema})
            self._touch(now)
            return self._revision(path)

    def _delete_whole(self, path: Path, now: str) -> bool:
        with self._writing():
            if not path.exists() and not path.is_symlink():
                return False
            self._scrub([path])
            if path.is_dir():  # as damaged as a file can be: nothing else is to have this name
                shutil.rmtree(path)
            self._touch(now)
            return True

    # the return as filed (filed.json; the rules are in filed_return.py)
    def load_filed(self) -> dict | None:
        return self._load_whole(self.filed_path, FILED_SCHEMA)

    def filed_revision(self) -> str:
        """An opaque id of ``filed.json`` as it is now; "" when there is none."""
        return self._revision(self.filed_path)

    def save_filed(self, data: dict, *, expected_revision: str, now: str = "") -> str:
        """Replace the file and return its new :meth:`filed_revision`. A stale ``expected_revision`` changes nothing."""
        return self._save_whole(self.filed_path, FILED_SCHEMA, data, "the filed return", expected_revision, now)

    def delete_filed(self, *, now: str = "") -> bool:
        """Scrub and remove the file, a damaged one too; False when it is not there."""
        return self._delete_whole(self.filed_path, now)

    # what the person has checked (review.json; the rules are in return_review.py)
    def load_review(self) -> dict | None:
        return self._load_whole(self.review_path, REVIEW_SCHEMA)

    def review_revision(self) -> str:
        """An opaque id of ``review.json`` as it is now; "" when there is none."""
        return self._revision(self.review_path)

    def save_review(self, data: dict, *, expected_revision: str, now: str = "") -> str:
        """As :meth:`save_filed`."""
        return self._save_whole(self.review_path, REVIEW_SCHEMA, data, "the review", expected_revision, now)

    def delete_review(self, *, now: str = "") -> bool:
        return self._delete_whole(self.review_path, now)

    # what only a state's return asks (states.json). Apart from interview.json, so that an answer about a state does not make
    # the finished federal forms look out of date.
    def load_states(self) -> dict | None:
        return self._load_whole(self.states_path, STATES_SCHEMA)

    def states_revision(self) -> str:
        """An opaque id of ``states.json`` as it is now; "" when there is none."""
        return self._revision(self.states_path)

    def save_states(self, data: dict, *, expected_revision: str, now: str = "") -> str:
        """As :meth:`save_filed`."""
        return self._save_whole(self.states_path, STATES_SCHEMA, data, "the answers about the state", expected_revision, now)

    # ── typed-in documents (documents/entered/; the rules are in entered_documents.py) ──
    def entered_path(self, doc_id: str) -> Path:
        if not isinstance(doc_id, str) or not _ENTERED_ID.fullmatch(doc_id):  # it becomes a file name
            raise ValueError("not an entered document's id")
        return self.entered_dir / f"{doc_id}.json"

    def entered_ids(self) -> list[str]:
        try:
            names = [p.name for p in self.entered_dir.iterdir()]
        except (FileNotFoundError, NotADirectoryError):
            return []
        return sorted(n[:-5] for n in names if n.endswith(".json") and _ENTERED_ID.fullmatch(n[:-5]))

    def load_entered(self, doc_id: str) -> dict | None:
        return self._read_own(self.entered_path(doc_id), ENTERED_SCHEMA)

    def entered_revision(self, doc_id: str) -> str:
        return self._revision(self.entered_path(doc_id))

    def save_entered(self, doc_id: str, data: dict, *, now: str = "") -> None:
        path = self.entered_path(doc_id)
        with self._writing():
            self._refuse_newer(path, ENTERED_SCHEMA)
            self._refuse_entered_link()
            self.entered_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._write_json(path, {**data, "schema": ENTERED_SCHEMA})
            self._touch(now)

    def _refuse_entered_link(self) -> None:
        """A purge does not follow links, so nothing personal may be written behind one, or scrubbed there."""
        if self.documents_dir.is_symlink() or self.entered_dir.is_symlink():
            raise ValueError("the documents folder is a link; nothing was changed")

    def delete_entered(self, doc_id: str, *, now: str = "") -> bool:
        """Scrub and remove one document's file; False when it is not there."""
        path = self.entered_path(doc_id)
        with self._writing():
            self._refuse_entered_link()
            if not path.exists() and not path.is_symlink():
                return False
            self._scrub([path])
            with contextlib.suppress(OSError):  # not empty: other documents are left
                self.entered_dir.rmdir()
            self._touch(now)
            return True

    # ── scenario sets (H7: persisted, re-runnable what-ifs) ──────────────────
    def save_scenario_set(self, name: str, payload: dict, *, now: str = "") -> None:
        """Store a named scenario set (base income + specs) so a revised fact is
        one re-run, not a rebuild — N-15's actual interaction. The stored set is
        INPUTS, never results: results are recomputed on every load, so a set
        saved before a pack correction silently picks the correction up."""
        if not name.strip():
            raise ValueError("scenario set name must be non-empty")
        with self._writing():
            sets = self._read_scenario_sets()
            entry = {"saved_at": sets.get(name, {}).get("saved_at") or now, "updated_at": now, **payload}
            sets[name] = entry
            self._write_json(self.scenarios_path, sets)
            self._touch(now)

    def load_scenario_set(self, name: str) -> dict:
        sets = self._read_scenario_sets()
        if name not in sets:
            raise ValueError(
                f"no scenario set named {name!r} in the {self.year} workspace — saved sets: "
                f"{sorted(sets) or '(none)'}"
            )
        return sets[name]

    def scenario_set_names(self) -> list[str]:
        return sorted(self._read_scenario_sets())

    def _read_scenario_sets(self) -> dict:
        if not self.scenarios_path.exists():
            return {}
        return self._read_json(self.scenarios_path)

    # ── positions (the audit trail) ─────────────────────────────────────────
    def positions(self) -> list[Position]:
        if not self.positions_path.exists():
            return []
        return [Position.model_validate(p) for p in self._read_json(self.positions_path)]

    def record_position(self, position: Position | dict, *, now: str = "") -> Position:
        """Append (or replace by topic) a position and persist it."""
        pos = position if isinstance(position, Position) else Position.model_validate(position)
        with self._writing():
            existing = [p for p in self.positions() if p.topic != pos.topic]
            existing.append(pos)
            self._write_json(self.positions_path, [p.model_dump(mode="json") for p in existing])
            self._touch(now)
        return pos

    # ── generated artifacts ──────────────────────────────────────────────────
    @_writes
    def write_reconciliation(self, *, now: str = "") -> Path:
        """Generate RECONCILIATION.md from the recorded positions."""
        positions = self.positions()
        decided = [p for p in positions if p.status == "decided"]
        unverified = [p for p in positions if p.status == "unverified"]
        open_ = [p for p in positions if p.status == "open"]
        lines = [
            f"# Reconciliation — tax year {self.year}",
            "",
            "Every figure on the return and the authority that backs it. This is a **review "
            "draft** record, not tax advice. Confirm each source before signing.",
            "",
            f"_Generated{(' ' + now) if now else ''} from positions.json — do not edit by hand._",
            "",
            f"- Decided (cited): **{len(decided)}**  ·  Unverified: **{len(unverified)}**  ·  Open: **{len(open_)}**",
            "",
        ]

        def _table(title: str, rows: list[Position], note: str = "") -> None:
            lines.append(f"## {title}")
            if note:
                lines.append(note)
            if not rows:
                lines.append("\n_None._\n")
                return
            lines.append("")
            lines.append("| Topic | Value | Authority | Rationale | Refs |")
            lines.append("|---|---|---|---|---|")
            def _cell(s: str) -> str:
                return str(s).replace("|", "\\|").replace("\n", " ")

            for p in rows:
                auth = f"[{_cell(p.citation.source)}]({p.citation.url})" if p.citation else "**— none —**"
                refs = _cell(", ".join(p.references)) if p.references else ""
                lines.append(f"| {_cell(p.topic)} | {_cell(p.value)} | {auth} | {_cell(p.rationale)} | {refs} |")
            lines.append("")

        _table("Decided positions", decided)
        _table(
            "Unverified — confirm before filing", unverified,
            "These have no confirmed authority yet. Resolve each from an official source or remove it; "
            "the return is not ready while any remain.",
        )
        _table("Open questions", open_)
        _write_text(self.reconciliation_path, "\n".join(lines))
        self._touch(now)
        return self.reconciliation_path

    @_writes
    def write_checklist(self, *, gaps: list[str] | None = None, now: str = "") -> Path:
        """Generate CHECKLIST.md: open/unverified positions plus any caller-supplied gaps."""
        positions = self.positions()
        open_ = [p for p in positions if p.status in ("open", "unverified")]
        lines = [
            f"# Checklist — tax year {self.year}",
            "",
            f"_Generated{(' ' + now) if now else ''}. What still needs attention before filing._",
            "",
            "## Open / unverified positions",
        ]
        if open_:
            lines += [f"- [ ] **{p.topic}** — {p.status}: {p.value or p.rationale or 'needs an authoritative source'}" for p in open_]
        else:
            lines.append("- [x] All recorded positions are decided and cited.")
        # A recorded §6013(g)/(h) position — or the election recorded as the profile's
        # residency fact (P-018: residency_facts.section_6013_election, its one home) —
        # means the joint election is in play: the election is only VALID with a
        # statement signed by both spouses attached to the joint return, so the
        # checklist carries that last-mile item (the two choices take different
        # declarations — Pub 519 ch. 1, How To Make the Choice / Choosing Resident Alien
        # Status — so both are named).
        if any("6013" in p.topic.lower() for p in positions) or self._election_recorded():
            lines += [
                "",
                "## §6013(g)/(h) election — required attachment",
                "- [ ] Attach the ELECTION STATEMENT to the joint return, SIGNED BY BOTH SPOUSES, with each "
                "spouse's full name, address, and SSN/ITIN "
                "(https://www.irs.gov/individuals/international-taxpayers/nonresident-spouse). IRC 6013(g) "
                "(one spouse a nonresident alien on the last day of the year) — on the first joint return, "
                "declaring that one spouse was a nonresident alien and the other a U.S. citizen or resident on "
                "the last day of the tax year, and that both choose to be treated as U.S. residents for the "
                "entire year. IRC 6013(h) (both U.S. citizens or residents on the last day, one a nonresident "
                "on the first — a dual-status year) — on the return for the year of the choice, declaring that "
                "you both qualify to make the choice and choose to be treated as U.S. residents for the entire "
                "tax year. In a LATER year of an IRC 6013(g) election still in effect there is no new statement: "
                "\"Also, check the box and enter their name if you and your nonresident spouse made the choice to "
                "be treated as residents in a prior year and the choice remains in effect\" (Pub 519 ch. 1). A "
                "joint return with a nonresident-alien spouse is not valid without the election.",
            ]
        lines += ["", "## Missing inputs"]
        if gaps:
            lines += [f"- [ ] {g}" for g in gaps]
        else:
            lines.append("- [x] No outstanding inputs recorded.")
        lines.append("")
        _write_text(self.checklist_path, "\n".join(lines))
        self._touch(now)
        return self.checklist_path

    def _election_recorded(self) -> bool:
        """True when the saved profile records residency_facts.section_6013_election as true on a
        household that is not recorded as unmarried (the choice needs a spouse at year end)."""
        try:
            data = self.load_profile()
        except (OSError, ValueError):
            return False
        data = data if isinstance(data, dict) else {}
        rf = data.get("residency_facts") or {}
        answer = rf.get("section_6013_election") if isinstance(rf, dict) else None
        hh = data.get("household") or {}
        marital = hh.get("marital_status") if isinstance(hh, dict) else None
        unmarried = isinstance(marital, dict) and marital.get("value") == "unmarried"
        return isinstance(answer, dict) and answer.get("value") is True and not unmarried

    # ── purge (privacy) ────────────────────────────────────────────────────
    def purge(self) -> int:
        """Best-effort secure wipe: overwrite every file's bytes, then remove the tree.

        Returns the number of files scrubbed. After this the year's directory is gone.

        Honest threat model: the in-place overwrite reliably removes the data on a
        traditional overwrite-in-place filesystem, but does NOT guarantee the
        original blocks are destroyed on copy-on-write filesystems (APFS, Btrfs,
        ZFS), SSDs with wear-leveling, or where snapshots / journaling / Time
        Machine retain prior versions. For a hard guarantee use full-disk
        encryption (so deletion is effectively crypto-erase) or vendor secure-erase.
        """
        return self._purge(alone=False)

    def purge_return(self) -> int:
        """:meth:`purge` for this return alone. The default return shares the year's folder with the other returns and
        the year's own files, so those stay; when there is no other return, the whole year goes."""
        return self._purge(alone=True)

    def _purge(self, *, alone: bool) -> int:
        if not self.root.exists():
            return 0
        try:
            with self.locked():
                own = list(self.root.iterdir())
                whole_year = False
                if self.root == self.year_root:
                    others = self.root / "returns"
                    whole_year = not (alone and others.is_dir() and any(others.iterdir()))
                    own = [p for p in own if p.name != _LOCK_NAME
                           and (whole_year or not (p == others or p.name.startswith(WEB_STATE_NAME)))]
                scrubbed = self._scrub(own)
                for path in own:
                    if path.is_dir():
                        shutil.rmtree(path, ignore_errors=True)
                if whole_year:  # the lock file and the folder go when the lock is released
                    _LOCKS[os.path.realpath(self.root / _LOCK_NAME)].purged = True
                elif self.root != self.year_root:
                    shutil.rmtree(self.root, ignore_errors=True)
                return scrubbed
        except WorkspaceMissingError:  # another program purged it first
            return 0

    def _scrub(self, tops: list[Path]) -> int:
        paths = [p for top in tops for p in (top, *(top.rglob("*") if top.is_dir() and not top.is_symlink() else ()))]
        scrubbed = 0
        # meta.json last: a purge that is cut short leaves a return that is still listed and can be purged again.
        for path in sorted(paths, key=lambda p: (p != self.meta_path, len(p.parts)), reverse=True):
            if path.is_file() or path.is_symlink():
                scrub_file(path)
                scrubbed += 1
        return scrubbed

    # ── status ───────────────────────────────────────────────────────────────
    def status(self) -> dict:
        positions = self.positions()
        entered = self.entered_ids()
        return {
            "year": self.year,
            "root": str(self.root),
            "exists": self.exists(),
            "has_profile": self.profile_path.exists(),
            "documents": sorted([p.name for p in self.documents_dir.glob("*") if not (entered and p == self.entered_dir)]
                                + [f"entered/{i}.json" for i in entered]),
            "drafts": sorted(p.name for p in self.drafts_dir.glob("*")) if self.drafts_dir.exists() else [],
            "positions": {
                "total": len(positions),
                "decided": sum(p.status == "decided" for p in positions),
                "unverified": sum(p.status == "unverified" for p in positions),
                "open": sum(p.status == "open" for p in positions),
            },
            "reconciliation": self.reconciliation_path.exists(),
            "scenario_sets": self.scenario_set_names(),
        }

    # ── internals ──────────────────────────────────────────────────────────
    def _write_json(self, path: Path, data) -> None:
        _write_text(path, json.dumps(data, indent=2, ensure_ascii=False))

    def _read_json(self, path: Path):
        return json.loads(_read_text(path))

    @staticmethod
    def _revision(path: Path) -> str:
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        except FileNotFoundError:
            return ""
        except OSError:  # it is there and cannot be opened; what reads it says so, and it can still be deleted
            return "?"

    def _check_readable(self) -> None:
        """:meth:`_check_version`, but a damaged meta.json does not hide the other files."""
        try:
            self._check_version()
        except WorkspaceVersionError:
            raise
        except (OSError, ValueError, AttributeError):
            pass

    def _read_own(self, path: Path, schema: int) -> dict | None:
        """A JSON object that carries its own ``schema``; None when there is none, ValueError when it is damaged."""
        if not path.exists():
            return None
        self._check_readable()
        data = self._read_json(path)
        if not isinstance(data, dict):
            raise ValueError(f"{path.name} is damaged")
        found = data.get("schema")
        if isinstance(found, int) and found > schema:
            raise WorkspaceVersionError(f"{path.name} was written by a newer TaxFill (schema {found}); update TaxFill to open it")
        return data

    def _refuse_newer(self, path: Path, schema: int) -> None:
        """Before a write: a newer file is kept, a damaged one may be replaced."""
        try:
            self._read_own(path, schema)
        except WorkspaceVersionError:
            raise
        except ValueError:
            pass

    def _touch(self, now: str) -> None:
        with self.locked():
            if not self.meta_path.exists():
                return
            meta = self._read_json(self.meta_path)
            if now:
                meta["updated"] = now
            self._write_json(self.meta_path, meta)
