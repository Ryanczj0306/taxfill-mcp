"""Returns, settings, the app route and the built page, on a temporary workspace with synthetic content."""
from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest
from web_client import WRITE, client_for, code

from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.workspace import Workspace
from taxfill_web import __version__, notices
from taxfill_web.store import YearStore

posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX modes")


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def client(root):
    return client_for(root)


def create(client, year=2025, kind="new"):
    response = client.post("/api/returns", json={"year": year, "kind": kind}, headers=WRITE)
    assert response.status_code == 201, response.text
    return response.json()


def rows(client):
    return {(r["year"], r["return_id"]): r for r in client.get("/api/returns").json()}


def files(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def fill(ws, text):
    ws.save_profile({"identity": {"name": text}})
    (ws.documents_dir / "w2.pdf").write_text(text, encoding="utf-8")
    (ws.drafts_dir / "f1040.pdf").write_text(text, encoding="utf-8")
    ws.record_position({"topic": text, "value": "1"})
    ws.write_checklist()


# ── app and settings ─────────────────────────────────────────────────────────
def test_app_info(client, root, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    info = client.get("/api/app").json()
    assert info["version"] == __version__ and info["workspace"] == "~/ws"
    status = {y["year"]: y["status"] for y in info["years"]}
    assert status[2025] == "filing" and set(status.values()) <= {"filing", "planning_only"}
    assert list(status) == sorted(status, reverse=True)
    assert [y["year"] for y in info["years"] if y["checkup"]] == list(RETURN_YEARS)


def test_the_provisional_year_is_planning_only(client, planning_year):
    assert {"year": planning_year, "status": "planning_only", "checkup": False, "goal": "estimate"} in client.get("/api/app").json()["years"]
    for kind in ("checkup", "amend"):
        response = client.post("/api/returns", json={"year": planning_year, "kind": kind}, headers=WRITE)
        assert response.status_code == 422 and code(response) == "kind_not_available"
    assert create(client, planning_year)["kind"] == "new"


def test_reading_writes_nothing(client, root):
    for path in ("/", "/api/app", "/api/returns", "/api/settings", "/api/practice"):
        client.get(path)
    assert not root.exists()


def test_settings_round_trip(client, root):
    assert client.get("/api/settings").json() == {"language": None}
    for language in ("zh", "en", None):
        assert client.put("/api/settings", json={"language": language}, headers=WRITE).json() == {"language": language}
        assert client_for(root).get("/api/settings").json() == {"language": language}
    assert [p.name for p in root.iterdir()] == [".web-settings.json"]
    assert client.put("/api/settings", json={}, headers=WRITE).status_code == 422
    for broken in ("{", "[]", '{"language": "fr"}', '{"language": []}'):
        (root / ".web-settings.json").write_text(broken, encoding="utf-8")
        assert client.get("/api/settings").json() == {"language": None}


# ── create and list ──────────────────────────────────────────────────────────
def test_create_takes_the_default_return_only_for_a_new_one(client, root):
    assert create(client, kind="checkup")["return_id"] == "checkup-1"
    assert create(client)["return_id"] == "default"
    assert create(client)["return_id"] == "new-1"
    assert create(client, kind="checkup")["return_id"] == "checkup-2"
    assert create(client, 2025, "amend")["return_id"] == "amend-1"
    listed = rows(client)
    assert {k: r["kind"] for k, r in listed.items()} == {
        (2025, "checkup-1"): "checkup", (2025, "default"): "new", (2025, "new-1"): "new",
        (2025, "checkup-2"): "checkup", (2025, "amend-1"): "amend"}
    assert Workspace(root, 2025).return_ids() == ["default", "amend-1", "checkup-1", "checkup-2", "new-1"]
    row = listed[2025, "default"]
    assert set(row) == {"id", "year", "return_id", "kind", "stage", "exported", "outdated", "documents", "updated"} and row["stage"] == "empty"
    assert row["documents"] == 0
    assert datetime.fromisoformat(row["updated"]).tzinfo is not None
    assert row["id"].startswith("r_") and "2025" != row["id"] and len({r["id"] for r in listed.values()}) == 5
    assert rows(client_for(root)) == listed  # ids and kinds outlive the server


@pytest.mark.parametrize("year", [1999, 2018, 2099, 0, -1, 10**30])
def test_unsupported_years(client, root, year):
    assert code(client.post("/api/returns", json={"year": year, "kind": "new"}, headers=WRITE)) == "year_not_supported"
    assert not root.exists()


@pytest.mark.parametrize("body", [{}, {"year": "2025", "kind": "new"}, {"year": True, "kind": "new"},
                                  {"year": 2025.0, "kind": "other"}, {"year": 2025, "kind": "new", "return_id": "../x"}])
def test_bad_bodies(client, root, body):
    assert code(client.post("/api/returns", json=body, headers=WRITE)) == "invalid_request"
    assert not root.exists()


def test_returns_made_elsewhere_are_listed(client, root):
    Workspace.open(root, 2024, now="2026-06-18 10:00")  # the CLI's and the MCP server's timestamp format
    Workspace.open(root, 2024, now="", return_id="as-filed")
    (root / "2022").mkdir()  # no return in it
    (root / "notes").mkdir()
    (root / "2021").write_text("a file", encoding="utf-8")
    listed = rows(client)
    assert set(listed) == {(2024, "default"), (2024, "as-filed")}
    assert listed[2024, "default"]["kind"] == "new"
    assert listed[2024, "default"]["updated"].startswith("2026-06-18T10:00:00")
    assert listed[2024, "as-filed"]["updated"] is None
    assert not (root / "2024" / "web.sqlite3").exists()  # listing wrote nothing


def test_a_damaged_file_does_not_hide_the_list(client, root):
    create(client, 2025, "checkup")
    create(client, 2024)
    (root / "2025" / "web.sqlite3").write_bytes(b"not a database, long enough to be read as one" * 40)
    (root / "2024" / "meta.json").write_text("{", encoding="utf-8")
    listed = rows(client)
    assert listed[2025, "checkup-1"]["kind"] == "checkup" and listed[2024, "default"]["updated"] is None


@pytest.mark.parametrize("name, content", [
    ("positions.json", "null"), ("positions.json", "5"), ("positions.json", "[" * 100_000), ("positions.json", "{}"),
    ("meta.json", "[" * 100_000), ("meta.json", "[]"), ("meta.json", "null")],
    ids=["positions-null", "positions-5", "positions-deep", "positions-object", "meta-deep", "meta-list", "meta-null"])
def test_an_unreadable_json_file_affects_its_own_row_only(client, root, name, content):
    create(client, 2024)
    create(client, 2025)
    (root / "2025" / name).write_text(content, encoding="utf-8")
    listed = rows(client)
    assert set(listed) == {(2024, "default"), (2025, "default")} and listed[2025, "default"]["stage"] == "empty"
    assert client.delete(f"/api/returns/{listed[2025, 'default']['id']}", headers=WRITE).status_code == 204


def _broken(path, how):
    if how == "garbage":
        path.write_bytes(b"not a database, long enough to be read as one" * 100)
    elif how == "truncated":
        path.write_bytes(path.read_bytes()[:4096])
    else:
        path.unlink()
        db = sqlite3.connect(path)
        db.execute("PRAGMA user_version = 1")
        if how == "another table":
            db.execute("CREATE TABLE returns (x)")
        db.commit()
        db.close()


@pytest.mark.parametrize("how", ["garbage", "truncated", "no table", "another table"])
def test_a_broken_state_file_is_replaced_by_the_next_create(client, root, how):
    create(client, kind="checkup")
    _broken(root / "2025" / "web.sqlite3", how)
    assert rows(client)[2025, "checkup-1"]["kind"] == "checkup"  # meta.json says it
    assert create(client, kind="amend")["kind"] == "amend"
    db = sqlite3.connect(root / "2025" / "web.sqlite3")
    assert db.execute("SELECT return_id, kind FROM returns").fetchall() == [("amend-1", "amend")]
    db.close()


def without_kind(root, return_id):
    """``meta.json`` as an earlier version of the app left it."""
    path = Workspace(root, 2025, return_id).meta_path
    kept = json.loads(path.read_text(encoding="utf-8"))
    assert kept.pop("kind")
    path.write_text(json.dumps(kept), encoding="utf-8")


@pytest.mark.parametrize("lost", ["the database", "the database and the kind", "meta.json", "a hot journal"])
def test_a_checkup_stays_one_when_the_database_or_meta_is_lost(client, root, lost):
    row = create(client, kind="checkup")
    base = root / "2025" / "web.sqlite3"
    if lost.startswith("the database"):
        base.unlink()
    if lost == "meta.json":
        Workspace(root, 2025, "checkup-1").meta_path.write_text("{", encoding="utf-8")
    if lost in ("the database and the kind", "a hot journal"):
        without_kind(root, "checkup-1")
    if lost == "a hot journal":
        _killed_in_a_write(base)
        assert YearStore(base.parent).kinds() == {}  # read-only, SQLite cannot undo the half write
    listed = rows(client)[2025, "checkup-1"]
    assert listed["kind"] == "checkup"
    for method, body in (("GET", None), ("PUT", {"form": "1040", "lines": {}, "revision": ""}), ("DELETE", None)):
        r = client.request(method, f"/api/returns/{listed['id']}/filed", json=body, headers=WRITE)
        if lost == "meta.json":  # nothing is written into a return whose version cannot be read
            assert (r.status_code, code(r)) == (409, "answers_damaged")
        else:
            assert r.status_code in (200, 204) or code(r) == "nothing_entered"
    if lost == "a hot journal":
        assert not base.with_name("web.sqlite3-journal").exists()
        assert YearStore(base.parent).kinds() == {("checkup-1", row_created(root)): "checkup"}
    assert (listed["id"] == row["id"]) == (lost != "meta.json")


def row_created(root):
    return json.loads(Workspace(root, 2025, "checkup-1").meta_path.read_text(encoding="utf-8"))["created"]


def _killed_in_a_write(path):
    """The database as a kill in the middle of a commit leaves it: some pages written, the journal still there."""
    code = ("import os, sqlite3, sys\n"
            "db = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
            "db.execute('PRAGMA cache_size = 1')\n"
            "db.execute('BEGIN IMMEDIATE')\n"
            "db.executemany('INSERT INTO returns VALUES (?, ?, ?)', ((f'checkup-{n}', 'checkup', 'x' * 900) for n in range(5, 60)))\n"
            "os._exit(9)\n")
    assert subprocess.run([sys.executable, "-c", code, str(path)]).returncode == 9
    assert path.with_name(path.name + "-journal").stat().st_size


@pytest.mark.parametrize("how", ["garbage", "no table"])
def test_a_broken_state_file_does_not_stop_a_delete(client, root, how):
    create(client)
    row = create(client, kind="checkup")
    _broken(root / "2025" / "web.sqlite3", how)
    assert client.delete(f"/api/returns/{row['id']}", headers=WRITE).status_code == 204
    assert set(rows(client)) == {(2025, "default")}


def test_a_state_file_of_a_newer_version_is_kept(client, root):
    create(client)
    db = sqlite3.connect(root / "2025" / "web.sqlite3")
    db.execute("PRAGMA user_version = 2")
    db.close()
    before = (root / "2025" / "web.sqlite3").read_bytes()
    assert create(client, kind="checkup")["kind"] == "checkup"  # meta.json has it
    assert rows(client)[2025, "checkup-1"]["kind"] == "checkup" and (root / "2025" / "web.sqlite3").read_bytes() == before


@pytest.mark.parametrize("how", ["held", pytest.param("read-only", marks=posix_only), pytest.param("no permission", marks=posix_only),
                                 "a folder", pytest.param("a link", marks=posix_only), pytest.param("a dangling link", marks=posix_only)])
def test_a_state_file_that_cannot_be_written_stops_nothing(client, root, tmp_path, how):
    """It is a copy: the kind of a return is in its meta.json."""
    create(client)
    path, outside = root / "2025" / "web.sqlite3", tmp_path / "outside"
    holder = None
    if how == "held":
        holder = sqlite3.connect(path, isolation_level=None)
        holder.execute("BEGIN EXCLUSIVE")
    elif how in ("read-only", "no permission"):
        path.chmod(0o400 if how == "read-only" else 0)
    else:
        path.rename(outside)
        if how == "a folder":
            path.mkdir()
        elif how == "a link":
            path.symlink_to(outside)
        else:
            path.symlink_to(tmp_path / "nothing")
    kept = outside.read_bytes() if how == "a link" else None
    started = time.monotonic()
    row = create(client, kind="checkup")
    assert row["kind"] == rows(client)[2025, "checkup-1"]["kind"] == "checkup"
    assert client.delete(f"/api/returns/{row['id']}", headers=WRITE).status_code == 204
    assert set(rows(client)) == {(2025, "default")}
    assert time.monotonic() - started < 9  # each request waits a second at most for whoever holds it
    if holder is not None:
        holder.close()
    # Nothing is written behind a link.
    assert not (tmp_path / "nothing").exists() and (kept is None or outside.read_bytes() == kept)


def test_listing_never_creates_or_writes_the_state_file(client, root, monkeypatch):
    """A list takes no lock, so writing here could undo a purge that is running."""
    create(client)
    path = root / "2025" / "web.sqlite3"
    path.write_bytes(b"")  # as a purge or a crash could leave it
    client.get("/api/returns")
    assert path.read_bytes() == b""
    real = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda p: (real(p), p.unlink(missing_ok=True))[0] if p == path else real(p))
    assert client.get("/api/returns").status_code == 200
    assert not path.exists()


def test_the_kind_of_a_purged_return_is_not_inherited(client, root):
    create(client)
    create(client, kind="checkup")
    base = root / "2025" / "web.sqlite3"
    db = sqlite3.connect(base)
    db.execute("INSERT INTO returns VALUES ('as-filed', 'checkup', 'the time it was made')")
    db.commit()
    db.close()
    Workspace.open(root, 2025, now="2026-06-18 10:00", return_id="as-filed")  # another program's, made later under this name
    assert rows(client)[2025, "as-filed"]["kind"] == "new"


def test_stage_follows_the_disk(client, root):
    create(client)
    ws = Workspace(root, 2025)

    def now():
        return rows(client)[2025, "default"]["stage"]

    assert now() == "empty"
    (ws.documents_dir / ".DS_Store").write_text("", encoding="utf-8")
    assert now() == "empty"
    ws.save_profile({})
    assert now() == "profile"
    (ws.documents_dir / "w2.pdf").write_text("x", encoding="utf-8")
    assert now() == "documents"
    ws.record_position({"topic": "t", "value": "1"})
    assert now() == "positions"
    (ws.drafts_dir / "f1040.pdf").write_text("x", encoding="utf-8")
    assert now() == "drafts"
    (ws.drafts_dir / "f1040.pdf").unlink()
    ws.positions_path.write_text("{broken", encoding="utf-8")
    assert now() == "documents"
    looked = {"checked": {"f1040": {"1a": {"value": 1}}}}
    ws.save_review(looked, expected_revision="")
    assert now() == "checked"
    drafted = {"at": "2026-03-01T10:00:00+00:00", "goal": "file", "sheets": ["f1040"], "stamp": "DRAFT", "reasons": ["not_checked"]}
    ready = {"at": "2026-03-02T10:00:00+00:00", "goal": "file", "sheets": ["f1040"]}
    for exports, last in ([drafted], None), ([ready, drafted], ready["at"]):
        ws.save_review({**looked, "exports": exports}, expected_revision=ws.review_revision())
        [row] = client.get("/api/returns").json()
        assert (row["stage"], row["exported"]) == ("exported", last)  # a draft is no file to sign
        assert row["outdated"] == (last is not None)  # nothing says what this file was made from
    ws.review_path.write_text("{broken", encoding="utf-8")
    assert now() == "documents"


def test_concurrent_creates_are_all_kept(client, root):
    kinds = ["new", "checkup", "amend"] * 8
    with ThreadPoolExecutor(12) as pool:
        made = list(pool.map(lambda k: create(client, kind=k), kinds))
    assert len({m["id"] for m in made}) == len({m["return_id"] for m in made}) == 24
    listed = rows(client)
    assert len(listed) == 24 and [m["return_id"] for m in made].count("default") == 1
    assert {m["return_id"]: m["kind"] for m in made} == {rid: r["kind"] for (_, rid), r in listed.items()}


def test_creates_from_two_servers_are_all_kept(root):
    clients = [client_for(root), client_for(root)]
    with ThreadPoolExecutor(8) as pool:
        made = list(pool.map(lambda n: create(clients[n % 2], kind="checkup"), range(16)))
    assert len({m["return_id"] for m in made}) == 16 == len(rows(clients[0]))


# ── delete ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("victim", ["default", "checkup-1", "amend-1"])
def test_delete_leaves_every_sibling_as_it_was(client, root, victim):
    for kind in ("new", "checkup", "amend"):
        create(client, kind=kind)
    create(client, 2024)
    spaces = {rid: Workspace(root, 2025, rid) for rid in ("default", "checkup-1", "amend-1")}
    for rid, ws in spaces.items():
        fill(ws, f"synthetic-{rid}")
    before = {rid: files(ws.root) for rid, ws in spaces.items() if rid not in ("default", victim)}
    default_before = {p: b for p, b in files(root / "2025").items() if not p.startswith(("returns", "web.sqlite3", ".lock"))}
    listed = rows(client)

    assert client.delete(f"/api/returns/{listed[2025, victim]['id']}", headers=WRITE).status_code == 204

    after = rows(client)
    assert after == {k: r for k, r in listed.items() if k != (2025, victim)}
    for rid, content in before.items():
        assert files(spaces[rid].root) == content
    left = files(root / "2025")
    if victim == "default":
        assert {p.split("/")[0] for p in left} == {"returns", "web.sqlite3", ".lock"}
    else:
        assert {p: b for p, b in left.items() if not p.startswith(("returns", "web.sqlite3", ".lock"))} == default_before
        assert not spaces[victim].root.exists()
    assert not [p for p, b in left.items() if f"synthetic-{victim}".encode() in b]
    assert client.delete(f"/api/returns/{listed[2025, victim]['id']}", headers=WRITE).status_code == 404


def test_deleting_the_only_return_removes_the_year(client, root):
    row = create(client)
    fill(Workspace(root, 2025), "synthetic")
    assert client.delete(f"/api/returns/{row['id']}", headers=WRITE).status_code == 204
    assert not (root / "2025").exists() and root.is_dir()
    assert client.get("/api/returns").json() == []


@pytest.fixture
def full(client, root, monkeypatch):
    """Two years, three returns, the settings, and blank forms where an installation without a checkout keeps them."""
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(root / ".cache" / "blanks"))
    for year, kind in ((2025, "new"), (2025, "checkup"), (2026, "new")):
        create(client, year, kind)
    assert client.put("/api/settings", json={"language": "zh"}, headers=WRITE).status_code == 200
    (root / ".cache" / "blanks").mkdir(parents=True)
    (root / ".cache" / "blanks" / "f1040.pdf").write_bytes(b"%PDF")
    return client


def test_deleting_all_data_leaves_nothing(full, root):
    lone = create(full, 2025, "amend")  # after the year's own return is gone, its notes would stay behind
    assert full.delete("/api/data", headers=WRITE).status_code == 204
    assert not root.exists() and full.get("/api/returns").json() == []
    assert full.delete("/api/data", headers=WRITE).status_code == 204  # nothing there, no error
    assert create(full)["id"] != lone["id"]  # and one can begin again


def test_a_lone_checkup_leaves_no_notes_either(client, root):
    create(client, 2025, "checkup")
    assert client.delete("/api/data", headers=WRITE).status_code == 204 and not root.exists()


def test_deleting_all_data_keeps_what_is_not_of_taxfill(full, root, tmp_path, monkeypatch):
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(root))  # whatever this says, only the usual place is emptied
    (root / "mine.txt").write_text("mine", encoding="utf-8")
    (root / "2019").mkdir()
    (root / "2019" / "scan.pdf").write_text("mine", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    (other / "far.txt").write_text("mine", encoding="utf-8")
    (root / "2018").symlink_to(other)
    far = Workspace(tmp_path / "far", 2017)  # a year of somebody else's, with nothing in it but what TaxFill writes itself
    far.year_root.mkdir(parents=True)
    (far.year_root / ".lock").touch()
    (root / "2017").symlink_to(far.year_root)
    assert full.delete("/api/data", headers=WRITE).status_code == 204
    assert set(files(root)) == {"mine.txt", "2019/scan.pdf", ".cache/blanks/f1040.pdf"}
    assert files(other) == {"far.txt": b"mine"} and (far.year_root / ".lock").is_file()


@pytest.mark.parametrize("linked", [".cache", ".cache/blanks"])
def test_deleting_all_data_follows_no_link_to_the_blank_forms(full, root, tmp_path, linked):
    (root / linked).rename(tmp_path / "elsewhere")
    (root / linked).symlink_to(tmp_path / "elsewhere")
    assert full.delete("/api/data", headers=WRITE).status_code == 204
    assert list(files(tmp_path / "elsewhere").values()) == [b"%PDF"]


def test_a_return_that_cannot_be_deleted_is_named_and_the_others_go(full, root, tmp_path):
    kept = root / "2025" / "returns" / "checkup-1"
    meta = json.loads((kept / "meta.json").read_text(encoding="utf-8"))
    (kept / "meta.json").write_text(json.dumps({**meta, "updated": "2099-01-01T00:00:00"}), encoding="utf-8")
    assert next(iter(rows(full))) == (2025, "checkup-1")  # its turn comes before the others
    (tmp_path / "far.json").write_text("{}", encoding="utf-8")
    (kept / "filed.json").symlink_to(tmp_path / "far.json")
    response = full.delete("/api/data", headers=WRITE)
    assert response.status_code == 409 and code(response) == "folder_is_link"
    assert set(rows(full)) == {(2025, "checkup-1")}
    assert (root / ".web-settings.json").is_file() and (tmp_path / "far.json").is_file()


def test_an_old_id_does_not_delete_the_return_made_since(client):
    old = create(client)
    client.delete(f"/api/returns/{old['id']}", headers=WRITE)
    new = create(client)
    assert new["return_id"] == old["return_id"] and new["id"] != old["id"]
    assert client.delete(f"/api/returns/{old['id']}", headers=WRITE).status_code == 404
    assert len(client.get("/api/returns").json()) == 1


@pytest.mark.parametrize("removed", range(7))
def test_an_interrupted_delete_can_be_finished(client, root, monkeypatch, removed):
    """Stop the delete of a default return after any number of files: it stays listed and a retry removes the rest."""
    create(client)
    create(client, kind="checkup")
    fill(Workspace(root, 2025), "synthetic-default")
    fill(Workspace(root, 2025, "checkup-1"), "synthetic-sibling")
    sibling = files(root / "2025" / "returns" / "checkup-1")
    real, done = Path.unlink, []

    def unlink(path, missing_ok=False):
        if len(done) == removed:
            raise KeyboardInterrupt
        done.append(path.name)
        real(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    target = rows(client)[2025, "default"]["id"]
    if removed < 6:
        with pytest.raises(KeyboardInterrupt):
            client.app.state.library.delete(target)
    else:  # all of them: profile, positions, checklist, document, draft and, last, meta.json
        client.app.state.library.delete(target)
        assert done[-1] == "meta.json"
    monkeypatch.undo()

    listed = rows(client)
    assert ((2025, "default") in listed) == (removed < 6)
    if removed < 6:
        assert client.delete(f"/api/returns/{listed[2025, 'default']['id']}", headers=WRITE).status_code == 204
    assert set(rows(client)) == {(2025, "checkup-1")}
    assert files(root / "2025" / "returns" / "checkup-1") == sibling
    assert not [p for p, b in files(root / "2025").items() if b"synthetic-default" in b]


def test_a_return_replaced_while_the_delete_waits_is_kept(client, root, monkeypatch):
    for kind in ("new", "checkup"):
        create(client, kind=kind)
        row = next(r for r in rows(client).values() if r["kind"] == kind)
        ws = Workspace(root, 2025, row["return_id"])
        real = Workspace.locked

        @contextlib.contextmanager
        def locked(self, *args, **kwargs):
            monkeypatch.setattr(Workspace, "locked", real)
            ws.purge()  # another program, just before this one gets the lock
            Workspace.open(root, 2025, now="2026-12-21 10:00", return_id=ws.return_id).save_profile({"new": 1})
            with real(self, *args, **kwargs):
                yield

        monkeypatch.setattr(Workspace, "locked", locked)
        assert code(client.delete(f"/api/returns/{row['id']}", headers=WRITE)) == "not_found"
        assert ws.load_profile() == {"new": 1}


@posix_only
@pytest.mark.parametrize("link", ["2024", "2025/returns", "2025/returns/linked"])
def test_a_linked_folder_is_neither_listed_nor_deleted(client, root, tmp_path, link):
    create(client)
    outside = tmp_path / "outside"
    for folder in (outside, outside / "checkup-1"):  # looks like a year, a return, and a folder of returns
        folder.mkdir()
        (folder / "meta.json").write_text('{"tax_year": 2024, "created": "x"}', encoding="utf-8")
        (folder / "important.txt").write_text("keep", encoding="utf-8")
    before = files(outside)
    (root / link).parent.mkdir(exist_ok=True)
    (root / link).symlink_to(outside, target_is_directory=True)
    assert set(rows(client)) == {(2025, "default")}
    if link != "2025/returns/linked":
        made = client.post("/api/returns", json={"year": int(link[:4]), "kind": "checkup"}, headers=WRITE)
        assert made.status_code == 409 and code(made) == "folder_is_link"
    assert client.delete(f"/api/returns/{rows(client)[2025, 'default']['id']}", headers=WRITE).status_code == 204
    assert files(outside) == before and rows(client) == {}


@posix_only
def test_a_delete_waits_for_what_is_still_in_use(client, root, monkeypatch):
    """Something that was being written while the files went is there once more, and is gone at the next look."""
    made = client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers=WRITE).json()
    left = [True, False]
    monkeypatch.setattr("taxfill_web.library._left", lambda ws: left.pop(0))
    assert client.delete(f"/api/returns/{made['id']}", headers=WRITE).status_code == 204 and left == []
    made = client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers=WRITE).json()
    monkeypatch.setattr("taxfill_web.library._left", lambda ws: True)
    monkeypatch.setattr("taxfill_web.library.time.sleep", lambda seconds: None)
    r = client.delete(f"/api/returns/{made['id']}", headers=WRITE)
    assert (r.status_code, code(r)) == (500, "storage_unavailable")


def test_a_delete_that_fails_says_so(client, root):
    create(client)
    row = create(client, kind="checkup")
    ws = Workspace(root, 2025, "checkup-1")
    fill(ws, "synthetic")
    ws.documents_dir.chmod(0o500)
    try:
        response = client.delete(f"/api/returns/{row['id']}", headers=WRITE)
        assert response.status_code == 500 and code(response) == "storage_unavailable"
    finally:
        ws.documents_dir.chmod(0o700)


# ── what is on disk ──────────────────────────────────────────────────────────
@posix_only
def test_files_are_owner_only(client, root):
    old = os.umask(0)
    try:
        create(client)
        create(client, kind="checkup")
        client.put("/api/settings", json={"language": "zh"}, headers=WRITE)
    finally:
        os.umask(old)

    def mode(path):
        return stat.S_IMODE(path.stat().st_mode)

    assert mode(root) == mode(root / "2025") == 0o700
    checked = [p for p in root.rglob("*") if p.is_file()]
    assert {p.name for p in checked} >= {"web.sqlite3", ".web-settings.json", "meta.json", ".lock"}
    assert {str(p.relative_to(root)): oct(mode(p)) for p in checked if mode(p) != 0o600} == {}


def test_sqlite_holds_interface_state_only(client, root):
    create(client)
    create(client, kind="checkup")
    for rid in ("default", "checkup-1"):
        fill(Workspace(root, 2025, rid), "Synthetic Person 999-88-6789")
    client.get("/api/returns")
    db = sqlite3.connect(root / "2025" / "web.sqlite3")
    tables = [n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert tables == ["returns"]
    assert [c[1] for c in db.execute("PRAGMA table_info(returns)")] == ["return_id", "kind", "created"]
    for return_id, kind, created in db.execute("SELECT * FROM returns"):
        assert re.fullmatch(r"default|checkup-1", return_id) and kind in ("new", "checkup")
        datetime.fromisoformat(created)
    db.close()
    raw = (root / "2025" / "web.sqlite3").read_bytes()
    assert b"Synthetic" not in raw and b"999-88-6789" not in raw
    assert json.loads((root / "2025" / "profile.json").read_text(encoding="utf-8"))["identity"]


# ── the built page ───────────────────────────────────────────────────────────
def test_the_page_and_its_routes(root, tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!DOCTYPE html><title>built</title>", encoding="utf-8")
    (static / "assets" / "app.js").write_text("1", encoding="utf-8")
    client = client_for(root, signed_in=False, static_dir=static)
    for path in ("/", "/index.html", "/returns", "/returns/", "/returns/r_1/lines"):
        response = client.get(path)
        assert response.status_code == 200 and "built" in response.text
        assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert client.get("/assets/app.js").headers["content-type"].startswith("text/javascript")
    for path in ("/assets/none.js", "/favicon.ico", "/returns/a.b"):
        response = client.get(path)
        assert response.status_code == 404 and code(response) == "not_found"


def test_the_licenses(root, tmp_path, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    client = client_for(root, static_dir=static)
    text = client.get("/api/notices").json()["text"]
    assert "## fastapi - " in text and "Permission is hereby granted" in text and "## taxfill" not in text
    (static / notices.PAGE_NOTICES).write_text("## react - 19 (MIT)", encoding="utf-8")
    assert client.get("/api/notices").json()["text"].startswith("## react - 19 (MIT)\n\n# Python packages")
    # The desktop app has one file for all of it, beside its Python.
    (tmp_path / notices.APP_NOTICES).write_text("all of it", encoding="utf-8")
    monkeypatch.setattr(notices.sys, "prefix", str(tmp_path / "python"))
    assert client.get("/api/notices").json() == {"text": "all of it"}


def test_the_page_says_when_it_is_not_built(root, tmp_path):
    client = client_for(root, static_dir=tmp_path / "none")
    for path in ("/", "/returns"):
        response = client.get(path)
        assert response.status_code == 503 and "has not been built" in response.text
        assert response.headers["content-type"].startswith("text/html")
        assert "<style" not in response.text and "<script" not in response.text and "style=" not in response.text
    assert client.get("/app.js").status_code == 404


def test_unknown_api_paths(client):
    for method, path in (("GET", "/api"), ("GET", "/api/"), ("GET", "/api/none"), ("POST", "/api/none"), ("GET", "/api/app/")):
        response = client.request(method, path, headers=WRITE)
        assert response.status_code == 404 and code(response) == "not_found", path
    for method, path in (("POST", "/api/app"), ("DELETE", "/api/returns"), ("GET", "/api/session")):
        response = client.request(method, path, headers=WRITE)
        assert response.status_code == 405 and code(response) == "method_not_allowed"
