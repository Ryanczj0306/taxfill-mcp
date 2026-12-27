"""The workspace shared by an agent, the CLI and the local web app: atomic, locked, private, UTF-8."""
import errno
import json
import os
import subprocess
import sys
import threading

import pytest

from taxfill_core import workspace as wsmod
from taxfill_core.workspace import Workspace, WorkspaceBusyError, WorkspaceConflictError

posix = pytest.mark.skipif(os.name == "nt", reason="POSIX modes")


def _pos(topic):
    return {"topic": topic, "value": "1", "status": "open"}


@posix
def test_the_year_is_owner_only_and_the_base_keeps_its_mode(tmp_path):
    base = tmp_path / "taxes"
    base.mkdir(mode=0o755)
    base.chmod(0o755)
    (base / "2025").mkdir(mode=0o755)  # as an earlier release left it
    ws = Workspace.open(base, 2025)
    ws.save_profile({"a": 1})
    assert ws.root.stat().st_mode & 0o777 == 0o700
    assert ws.profile_path.stat().st_mode & 0o777 == 0o600
    assert base.stat().st_mode & 0o777 == 0o755


def test_a_failed_save_keeps_the_old_file_and_leaves_no_temp(tmp_path, monkeypatch):
    ws = Workspace.open(tmp_path, 2025)
    ws.save_profile({"a": 1})
    monkeypatch.setattr(wsmod.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        ws.save_profile({"a": 2})
    monkeypatch.undo()
    assert ws.load_profile() == {"a": 1}
    assert not list(ws.root.glob(".*.tmp"))


def test_a_process_killed_mid_save_leaves_a_readable_profile(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    ws.save_profile({"a": 1})
    code = (
        "import os,sys\nfrom taxfill_core import workspace as w\n"
        "w.os.replace=lambda *a: os._exit(9)\n"
        "w.Workspace.open(sys.argv[1],2025).save_profile({'a':2})\n"
    )
    assert subprocess.run([sys.executable, "-c", code, str(tmp_path)]).returncode == 9
    assert ws.load_profile() == {"a": 1}
    ws.save_profile({"a": 3})  # the dead process's lock is gone
    assert ws.load_profile() == {"a": 3}


def test_processes_and_threads_lose_no_position(tmp_path):
    Workspace.open(tmp_path, 2025)
    code = (
        "import sys\nfrom taxfill_core.workspace import Workspace\n"
        "ws=Workspace.open(sys.argv[1],2025)\n"
        "for i in range(15): ws.record_position({'topic':f'{sys.argv[2]}-{i}','value':'1','status':'open'})\n"
    )
    procs = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path), f"p{n}"]) for n in range(3)]

    def work(n):
        ws = Workspace.open(tmp_path, 2025)
        for i in range(15):
            ws.record_position(_pos(f"t{n}-{i}"))

    threads = [threading.Thread(target=work, args=(n,)) for n in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [p.wait() for p in procs] == [0, 0, 0]
    assert len(Workspace.open(tmp_path, 2025).positions()) == 90


def test_a_held_lock_times_out_with_a_plain_message(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    seen = []

    def other():
        try:
            with Workspace(tmp_path, 2025).locked(timeout=0.1):
                pass
        except WorkspaceBusyError as exc:
            seen.append(str(exc))

    with ws.locked():
        t = threading.Thread(target=other)
        t.start()
        t.join()
    assert seen and "try again" in seen[0]


def test_a_stale_revision_never_overwrites_a_newer_profile(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    assert ws.profile_revision() == ""
    ws.save_profile({"a": 1}, expected_revision="")
    seen = ws.profile_revision()
    ws.save_profile({"a": 2})
    with pytest.raises(WorkspaceConflictError):
        ws.save_profile({"a": 3}, expected_revision=seen)
    assert ws.load_profile() == {"a": 2}


def test_text_is_utf8_and_an_older_code_page_file_still_reads(tmp_path, monkeypatch):
    ws = Workspace.open(tmp_path, 2025)
    ws.save_profile({"name": "测试"})
    assert json.loads(ws.profile_path.read_bytes().decode("utf-8")) == {"name": "测试"}
    ws.profile_path.write_bytes(json.dumps({"name": "José"}, ensure_ascii=False).encode("cp1252"))
    monkeypatch.setattr(wsmod.locale, "getpreferredencoding", lambda *_: "cp1252")
    assert ws.load_profile() == {"name": "José"}


def test_returns_of_one_year_are_separate_and_purge_together(tmp_path):
    main = Workspace.open(tmp_path, 2025)
    filed = Workspace.open(tmp_path, 2025, return_id="as-filed")
    main.save_profile({"a": 1})
    filed.save_profile({"a": 2})
    assert (main.load_profile(), filed.load_profile()) == ({"a": 1}, {"a": 2})
    assert main.return_ids() == ["default", "as-filed"]
    filed.purge()
    assert main.load_profile() == {"a": 1} and main.return_ids() == ["default"]
    Workspace.open(tmp_path, 2025, return_id="as-filed").save_profile({"a": 2})
    main.purge()
    assert not main.year_root.exists()
    again = Workspace.open(tmp_path, 2025)
    again.save_profile({"a": 4})
    assert again.load_profile() == {"a": 4}


@pytest.mark.parametrize("bad", ["", "..", "a/b", "A", "-x", "a" * 65, None, "x\n"])
def test_a_return_id_is_a_plain_slug(tmp_path, bad):
    with pytest.raises(ValueError):
        Workspace.open(tmp_path, 2025, return_id=bad)


def test_a_newer_schema_is_refused_untouched(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    meta = json.loads(ws.meta_path.read_text())
    ws.meta_path.write_text(json.dumps({**meta, "schema_version": 2}))
    before = ws.meta_path.read_bytes()
    with pytest.raises(ValueError, match="newer TaxFill"):
        Workspace.open(tmp_path, 2025)
    assert ws.meta_path.read_bytes() == before


def _other(code, *args):
    """Run code in a second process, as another program would."""
    head = "import sys\nfrom taxfill_core.workspace import Workspace\n"
    return subprocess.run([sys.executable, "-c", head + code, *map(str, args)], check=True)


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("return_id", ["default", "as-filed"])
def test_a_save_right_after_a_purge_is_kept(tmp_path, monkeypatch, return_id, windows):
    """Once the lock is released, or its file is gone, another program may save here again."""
    ws = Workspace.open(tmp_path, 2025, return_id=return_id)
    ws.save_profile({"old": 1})
    monkeypatch.setattr(wsmod, "_WINDOWS", windows)
    save = "Workspace.open(sys.argv[1], 2025, return_id=sys.argv[2]).save_profile({'new': 1})"
    real_close, real_rmdir, saved = os.close, wsmod.Path.rmdir, []

    def once():
        if not saved:
            saved.append(True)
            _other(save, tmp_path, return_id)

    lock = ws.year_root / ".lock"

    def close(fd):
        held = lock.exists() and os.fstat(fd).st_ino == lock.stat().st_ino
        real_close(fd)
        if held:
            once()

    def rmdir(path):
        once()  # the lock file has just been removed
        real_rmdir(path)

    monkeypatch.setattr(wsmod.os, "close", close)
    monkeypatch.setattr(wsmod.Path, "rmdir", rmdir)
    ws.purge()
    monkeypatch.undo()
    if not saved:
        once()
    assert ws.load_profile() == {"new": 1}


@pytest.mark.parametrize("windows", [False, True])
def test_a_purge_leaves_no_folder(tmp_path, monkeypatch, windows):
    monkeypatch.setattr(wsmod, "_WINDOWS", windows)
    ws = Workspace.open(tmp_path, 2025)
    Workspace.open(tmp_path, 2025, return_id="as-filed").save_profile({"a": 1})
    assert ws.purge() == 3
    assert list(tmp_path.iterdir()) == []


def test_purging_the_default_return_alone_keeps_the_others(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    ws.save_profile({"mine": 1})
    (ws.documents_dir / "w2.txt").write_text("mine")
    filed = Workspace.open(tmp_path, 2025, return_id="as-filed")
    filed.save_profile({"filed": 1})
    (ws.root / "web.sqlite3").write_bytes(b"shared")
    assert ws.purge_return() == 3
    assert ws.return_ids() == ["as-filed"] and filed.load_profile() == {"filed": 1}
    assert sorted(p.name for p in ws.root.iterdir()) == [".lock", "returns", "web.sqlite3"]
    assert (ws.root / "web.sqlite3").read_bytes() == b"shared"
    filed.purge_return()
    assert not filed.root.exists() and ws.year_root.exists()
    Workspace.open(tmp_path, 2025).purge_return()  # the only one left: the year goes
    assert not ws.year_root.exists()


@pytest.mark.parametrize("write", ["write_reconciliation", "write_checklist"])
def test_a_generated_file_is_never_older_than_the_positions(tmp_path, monkeypatch, write):
    slow, other = Workspace.open(tmp_path, 2025), Workspace.open(tmp_path, 2025)
    real, threads = Workspace.positions, []

    def newer():
        other.record_position(_pos("NEWER"))
        getattr(other, write)()

    def positions(self):
        found = real(self)
        if self is slow and not threads:
            threads.append(threading.Thread(target=newer))
            threads[0].start()
            threads[0].join(0.3)  # with the lock held it cannot finish yet
        return found

    monkeypatch.setattr(Workspace, "positions", positions)
    path = getattr(slow, write)()
    threads[0].join()
    assert "NEWER" in path.read_text(encoding="utf-8")


def test_a_newer_schema_is_refused_without_open_too(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    ws.save_profile({"a": 1})
    meta = json.loads(ws.meta_path.read_text(encoding="utf-8"))
    ws.meta_path.write_text(json.dumps({**meta, "schema_version": 2}), encoding="utf-8")
    before = {p: p.read_bytes() for p in ws.root.rglob("*") if p.is_file()}
    direct = Workspace(tmp_path, 2025)
    for call in (direct.load_profile, lambda: direct.save_profile({}), lambda: direct.record_position(_pos("t")),
                 lambda: direct.save_scenario_set("s", {}), direct.write_reconciliation, direct.write_checklist):
        with pytest.raises(wsmod.WorkspaceVersionError, match="newer TaxFill"):
            call()
    assert {p: p.read_bytes() for p in ws.root.rglob("*") if p.is_file()} == before
    direct.purge()  # deleting stays allowed
    assert not ws.root.exists()


def test_a_damaged_meta_does_not_hide_the_profile(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    ws.save_profile({"a": 1})
    for broken in ("{", "[]"):
        ws.meta_path.write_text(broken, encoding="utf-8")
        assert Workspace(tmp_path, 2025).load_profile() == {"a": 1}


def test_a_program_that_works_while_another_purges_gets_a_plain_answer(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    ws.purge()
    with pytest.raises(wsmod.WorkspaceMissingError, match="purged"):
        ws.save_profile({"a": 1})
    named = Workspace.open(tmp_path, 2025, return_id="as-filed")
    Workspace.open(tmp_path, 2025, return_id="other")
    named.purge()
    with pytest.raises(wsmod.WorkspaceMissingError, match="purged"):
        named.save_profile({"a": 1})
    code = "import time\nend = time.time() + 1.5\nwhile time.time() < end: Workspace(sys.argv[1], 2025).purge()"
    head = "import sys\nfrom taxfill_core.workspace import Workspace\n"
    purging = subprocess.Popen([sys.executable, "-c", head + code, str(tmp_path)])
    opened = 0
    while purging.poll() is None:
        again = Workspace.open(tmp_path, 2025)  # never fails
        opened += 1
        try:
            again.save_profile({"n": 1})
        except wsmod.WorkspaceMissingError:
            pass
    assert purging.returncode == 0 and opened


def test_a_folder_being_removed_is_tried_again(tmp_path, monkeypatch):
    """macOS answers EINVAL, not ENOENT, for a file opened in a folder that is going away."""
    ws = Workspace.open(tmp_path, 2025)
    real, refused = os.open, []

    def opened(path, *args, **kwargs):
        if str(path).endswith(".lock") and len(refused) < 2:
            refused.append(path)
            raise OSError(errno.EINVAL, "Invalid argument")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(wsmod.os, "open", opened)
    ws.save_profile({"a": 1})
    assert ws.load_profile() == {"a": 1} and len(refused) == 2


@pytest.mark.parametrize("error", [FileNotFoundError, FileExistsError])
def test_a_folder_that_another_program_makes_or_removes_meanwhile_is_tried_again(tmp_path, monkeypatch, error):
    """Two programs create the same workspace at once, or one of them deletes it."""
    real, refused = wsmod.Path.mkdir, []

    def mkdir(path, *args, **kwargs):
        if path.name == "2025" and len(refused) < 2:
            refused.append(path)
            raise error(errno.ENOENT, "gone")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(wsmod.Path, "mkdir", mkdir)
    Workspace.open(tmp_path / "new", 2025).save_profile({"a": 1})
    assert Workspace(tmp_path / "new", 2025).load_profile() == {"a": 1} and len(refused) == 2


@pytest.mark.parametrize("dead_link", [False, True])
def test_a_file_or_a_dead_link_in_the_place_of_the_folder_is_said_at_once(tmp_path, monkeypatch, dead_link):
    place = tmp_path / "2025"
    if dead_link:
        place.symlink_to(tmp_path / "nowhere")
    else:
        place.write_text("mine", encoding="utf-8")
    monkeypatch.setattr(wsmod.time, "sleep", lambda _s: pytest.fail("no second try can help"))
    with pytest.raises(FileExistsError):
        Workspace.open(tmp_path, 2025)


@pytest.mark.parametrize("name", ["documents", "drafts", "meta.json"])
def test_a_dead_link_inside_the_folder_is_said_at_once(tmp_path, monkeypatch, name):
    """Such as a link to a drive that is not connected."""
    (tmp_path / "2025").mkdir()
    (tmp_path / "2025" / name).symlink_to(tmp_path / "nowhere" / name)
    monkeypatch.setattr(wsmod.time, "sleep", lambda _s: pytest.fail("no second try can help"))
    with pytest.raises((FileExistsError, FileNotFoundError)):
        Workspace.open(tmp_path, 2025)


@pytest.mark.parametrize("name", ["documents", "drafts"])
def test_a_file_in_the_place_of_a_folder_inside_is_said_at_once(tmp_path, monkeypatch, name):
    (tmp_path / "2025").mkdir()
    (tmp_path / "2025" / name).write_text("mine", encoding="utf-8")
    monkeypatch.setattr(wsmod.time, "sleep", lambda _s: pytest.fail("no second try can help"))
    with pytest.raises(FileExistsError):
        Workspace.open(tmp_path, 2025)


def test_programs_that_create_the_same_workspace_at_once_all_get_it(tmp_path):
    code = ("import sys, time\nfrom taxfill_core.workspace import Workspace\n"
            "print('ready', flush=True); sys.stdin.readline()\n"
            "for n in range(60): Workspace.open(sys.argv[1] + f'/{n}', 2025).save_profile({'n': n})\n")
    running = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True) for _ in range(3)]
    for p in running:
        assert p.stdout.readline() == "ready\n"
    for p in running:
        p.stdin.write("go\n")
        p.stdin.flush()
    assert [p.communicate(timeout=60)[0] for p in running] == ["", "", ""]
    assert [p.returncode for p in running] == [0, 0, 0]
    assert all(Workspace(tmp_path / str(n), 2025).load_profile() == {"n": n} for n in range(60))


def test_windows_retries_a_replace_that_a_reader_blocks(tmp_path, monkeypatch):
    ws = Workspace.open(tmp_path, 2025)
    real, refused = os.replace, []

    def replace(source, target):
        if len(refused) < 3:
            refused.append(target)
            raise PermissionError("in use")
        real(source, target)

    monkeypatch.setattr(wsmod.os, "replace", replace)
    with pytest.raises(PermissionError):
        ws.save_profile({"a": 1})  # elsewhere a refusal is final
    refused.clear()
    monkeypatch.setattr(wsmod, "_WINDOWS", True)
    ws.save_profile({"a": 2})
    assert ws.load_profile() == {"a": 2} and len(refused) == 3
    monkeypatch.setattr(wsmod, "_REPLACE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(wsmod.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError("in use")))
    with pytest.raises(PermissionError):
        ws.save_profile({"a": 3})
