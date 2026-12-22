"""The workspace shared by an agent, the CLI and the local web app: atomic, locked, private, UTF-8."""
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
