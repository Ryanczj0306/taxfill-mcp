"""Typed-in documents: what is stored, what is refused, the profile rows, and the checks. All data is invented."""
import json
import os
import subprocess
import sys
import threading

import pytest

from taxfill_core import workspace as wsmod
from taxfill_core.entered_documents import (
    CHECK_CODES,
    DOCUMENT_SPECS,
    FIRST_KINDS,
    PROBLEM_CODES,
    EnteredDocumentError,
    EnteredDocumentNotFound,
    check_document,
    create_document,
    delete_document,
    document_kinds,
    list_documents,
    looks_like_tax_id,
    read_boxes,
    update_document,
)
from taxfill_core.knowledge import load_knowledge
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceMissingError, WorkspaceVersionError


def get_document(ws, doc_id):
    """One document out of the list, as the page finds it."""
    found = [d for d in list_documents(ws) if d.id == doc_id]
    if not found:
        raise EnteredDocumentNotFound("no such document")
    return found[0]


W2 = {"1": "68000.00", "2": "6800.00"}


@pytest.fixture
def ws(tmp_path):
    return Workspace.open(tmp_path, 2025)


def rows(ws):
    return (ws.load_profile() or {}).get("income_documents", [])


def problems(call, *args, **kw):
    with pytest.raises(EnteredDocumentError) as exc:
        call(*args, **kw)
    assert {p.code for p in exc.value.problems} <= set(PROBLEM_CODES)
    return [(p.code, p.params) for p in exc.value.problems]


def found(kind, boxes, year=2025):
    checks = check_document(kind, read_boxes(kind, boxes), year)
    assert {c.code for c in checks} <= set(CHECK_CODES)
    assert all(b in {x.key for x in DOCUMENT_SPECS[kind].boxes} for c in checks for b in c.boxes)
    return [(c.code, c.boxes) for c in checks]


# ── boxes ────────────────────────────────────────────────────────────────────
def test_the_kinds_never_offer_a_tax_id():
    kinds = document_kinds()
    assert [k["kind"] for k in kinds[:5]] == list(FIRST_KINDS) and {k["kind"] for k in kinds} == set(DOCUMENT_SPECS)
    assert not {b["type"] for k in kinds for b in k["boxes"]} & {"ssn", "tin", "ein"}
    assert {k["kind"]: k["more_boxes"] for k in kinds} == {kind: spec.more_boxes for kind, spec in DOCUMENT_SPECS.items()}


@pytest.mark.parametrize("typed,stored", [
    ("68000", "68000.00"), ("$68,000.00", "68000.00"), (" 0 ", "0.00"), ("-0.00", "0.00"), ("12.5", "12.50"),
    ("６８，０００．５０", "68000.50"), ("-120.10", "-120.10"), ("−5", "-5.00"),
])
def test_money_is_kept_as_a_decimal_string(typed, stored):
    assert read_boxes("W-2", {"1": typed}) == {"1": stored}


@pytest.mark.parametrize("typed", ["6800,00", "6.800,00", "1,23", "1.234", "NaN", "1e5", "abc", "-", "9" * 16, 68000, 6.8, True])
def test_an_unclear_amount_is_refused(typed):
    assert problems(read_boxes, "W-2", {"1": typed}) == [("box_invalid", {"box": "1", "type": "money"})]


def test_empty_is_not_zero():
    assert read_boxes("W-2", {"1": "", "2": None, "3": "  ", "4": "0"}) == {"4": "0.00"}
    assert read_boxes("W-2", {"13_retirement": False, "13_statutory": None}) == {"13_retirement": False}


def test_no_tax_id_is_stored(ws):
    assert problems(create_document, ws, kind="W-2", payer="Example 999-88-3456", boxes={
        "employee_ssn": "999-88-3456", "employer_ein": "00-1234567", "employer_name": "Example 00-1234567",
        "employee_name": "Alex ０００ １２ ３４５６", "14a": "000123456", "20": "000–12–3456"}) == [
        ("looks_like_tax_id", {"field": "payer"}),
        ("box_not_stored", {"box": "employee_ssn"}), ("box_not_stored", {"box": "employer_ein"}),
        *(("looks_like_tax_id", {"box": b}) for b in ("employer_name", "employee_name", "14a", "20"))]
    assert ws.entered_ids() == [] and ws.load_profile() is None
    # A masked number, a ZIP+4 and a phone number are not one.
    read_boxes("W-2", {"employer_name": "Example LLC, Springfield IL 62704-1234, 217-555-0100", "14a": "XXX-XX-1234"})


# The groupings and separators a person types. Three of the dashes are a Chinese or Japanese keyboard's.
@pytest.mark.parametrize("typed", [
    "Li 123——45——6789", "123 - 45 - 6789", "123.45.6789", "123 456 789", "123-456789", "12 3456789", "123ー45ー6789",
    "123⁃45⁃6789", "123-45 6789", "123 45 6789", "12-3456789", "123456789", "１２３．４５．６７８９",
])
def test_a_tax_id_is_recognized_however_it_is_typed(typed):
    assert looks_like_tax_id(typed)
    assert problems(read_boxes, "W-2", {"14a": typed}) == [("looks_like_tax_id", {"box": "14a"})]


@pytest.mark.parametrize("typed", [
    "CA SDI 480.00", "charity 600; property tax 3,200", "2025-04-15 1,200.00", "217-555-0100", "(217) 555 0100",
    "Springfield IL 62704-1234", "SDI 120.50 2025", "XXX-XX-6789", "データ ー 5", "acct 1234567890",
])
def test_other_numbers_are_kept_as_typed(typed):
    assert not looks_like_tax_id(typed)
    assert read_boxes("W-2", {"14a": typed})["14a"] == " ".join(typed.split())


@pytest.mark.parametrize("typed", ["999884586", "999884586.00", "$999,884,586", "-999884586", "９９９８８４５８６"])
def test_a_tax_id_is_no_amount_either(typed):
    assert problems(read_boxes, "W-2", {"1": typed}) == [("looks_like_tax_id", {"box": "1"})]
    assert read_boxes("W-2", {"1": "99,999,999.99"}) == {"1": "99999999.99"}


def test_a_cusip_belongs_in_the_description_of_a_sale():
    # The check digit of 037833100: 0 3 7 8 3 3 1 0 with every second digit doubled is 0+6+7+(1+6)+3+6+1+0 = 30, so 0.
    sold = "100 sh APPLE INC CUSIP 037833100"
    assert read_boxes("1099-B", {"1a": sold}) == {"1a": sold}
    refused = [("looks_like_tax_id", {"box": "1a"})]
    for text in ("100 sh 037833101", "100 sh 999-88-3456", "00-1234567", "037833100 999-88-3456"):
        assert problems(read_boxes, "1099-B", {"1a": text}) == refused
    assert problems(read_boxes, "W-2", {"14a": sold}) == [("looks_like_tax_id", {"box": "14a"})]


def test_other_refusals_repeat_no_value(ws):
    assert problems(create_document, ws, kind="W-9") == [("kind_not_available", {})]
    assert problems(create_document, ws, kind="W-2", owner="joint") == [("owner_not_available", {})]
    assert problems(read_boxes, "W-2", {"999-88-3456": "x"}) == [("unknown_box", {})]
    assert problems(read_boxes, "W-2", {"14": "a", "14a": "b"}) == [("box_given_twice", {"box": "14a"})]
    assert read_boxes("W-2", {"14": "a"}) == {"14a": "a"}


# ── store ────────────────────────────────────────────────────────────────────
def test_a_document_is_stored_listed_changed_and_deleted(ws):
    doc = create_document(ws, kind="W-2", owner="spouse", payer="Example Employer LLC", boxes=W2, now="t1")
    assert doc.boxes == W2 and doc.missing == [] and doc.checks == []
    second = create_document(ws, kind="1099-INT", owner="joint", payer="示例银行", boxes={})
    assert second.missing == ["1"] and second.boxes == {}
    assert list_documents(ws) == [doc, second] and get_document(ws, doc.id) == doc
    assert [(r["kind"], r["status"], r["owner"], r["file"]) for r in rows(ws)] == [
        ("W-2", "have", "spouse", f"documents/entered/{doc.id}.json"),
        ("1099-INT", "have", "taxpayer", f"documents/entered/{second.id}.json")]
    Profile.model_validate(ws.load_profile())
    changed = update_document(ws, doc.id, revision=doc.revision, owner="taxpayer", payer="", boxes={"2": "1"})
    assert (changed.boxes, changed.payer, changed.missing, changed.kind) == ({"2": "1.00"}, "", ["1"], "W-2")
    assert changed.revision != doc.revision and rows(ws)[0]["owner"] == "taxpayer"
    with pytest.raises(WorkspaceConflictError):
        update_document(ws, doc.id, revision=doc.revision, boxes=W2)
    assert get_document(ws, doc.id) == changed
    delete_document(ws, doc.id)
    assert list_documents(ws) == [second] and len(rows(ws)) == 1
    delete_document(ws, second.id)
    assert rows(ws) == [] and not ws.entered_dir.exists()
    for call in (get_document, delete_document):
        with pytest.raises(EnteredDocumentNotFound):
            call(ws, doc.id)
        with pytest.raises(EnteredDocumentNotFound):
            call(ws, "../../profile")


def test_what_other_programs_saved_is_kept(ws):
    theirs = {"kind": "W-2", "status": "missing", "owner": "taxpayer", "provenance": {"kind": "user_stated"}, "extra": 1}
    linked = {**theirs, "status": "have", "file": "documents/w2.pdf"}
    ws.save_profile({"identity": {"name": "kept"}, "later_field": [1], "income_documents": [theirs, linked]})
    doc = create_document(ws, kind="W-2", boxes=W2)
    update_document(ws, doc.id, revision=doc.revision, boxes={})
    profile = ws.load_profile()
    assert profile["income_documents"][:2] == [theirs, linked] and len(profile["income_documents"]) == 3
    delete_document(ws, doc.id)
    assert ws.load_profile() == {"identity": {"name": "kept"}, "later_field": [1], "income_documents": [theirs, linked]}


def test_status_names_the_file_and_not_the_folder(ws):
    (ws.documents_dir / "w2.pdf").write_text("x")
    assert ws.status()["documents"] == ["w2.pdf"]
    doc = create_document(ws, kind="W-2", boxes=W2)
    assert ws.status()["documents"] == [f"entered/{doc.id}.json", "w2.pdf"]


@pytest.mark.parametrize("step", [1, 2, 3, 4])
def test_a_kill_at_any_write_loses_nothing_and_heals(tmp_path, step):
    """The nth replace never happens. The profile never points at a file that is not there."""
    ws = Workspace.open(tmp_path, 2025)
    first = create_document(ws, kind="W-2", payer="First", boxes=W2)
    code = (
        "import os, sys\nfrom taxfill_core import workspace as w, entered_documents as e\n"
        "real, n = os.replace, [0]\n"
        "def replace(*a):\n    n[0] += 1\n    if n[0] == int(sys.argv[2]): os._exit(9)\n    real(*a)\n"
        "w.os.replace = replace\n"
        "e.create_document(w.Workspace(sys.argv[1], 2025), kind='1099-INT', boxes={'1': '5'})\n"
    )
    assert subprocess.run([sys.executable, "-c", code, str(tmp_path), str(step)]).returncode == 9
    listed = list_documents(ws)
    assert listed[0] == first and len(listed) == (1 if step == 1 else 2)
    assert all((ws.root / r["file"]).is_file() for r in rows(ws))
    create_document(ws, kind="1099-DIV", boxes={"1a": "1"})  # the dead process's lock is gone, and the row is added
    assert {r["file"] for r in rows(ws)} == {f"documents/entered/{d.id}.json" for d in list_documents(ws)}


def test_a_kill_while_deleting_leaves_it_listed(ws, monkeypatch):
    doc = create_document(ws, kind="W-2", boxes=W2)
    monkeypatch.setattr(Workspace, "delete_entered", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        delete_document(ws, doc.id)
    monkeypatch.undo()
    assert rows(ws) == [] and list_documents(ws) == [doc]
    delete_document(ws, doc.id)
    assert list_documents(ws) == []


def test_a_killed_writes_leftover_is_scrubbed(tmp_path):
    """The kill comes after the temporary file is whole and before it takes the real name."""
    ws = Workspace.open(tmp_path, 2025)
    doc = create_document(ws, kind="W-2", payer="First", boxes=W2)
    code = ("import os, sys\nfrom taxfill_core import workspace as w, entered_documents as e\n"
            "ws = w.Workspace(sys.argv[1], 2025)\nw.os.replace = lambda *a: os._exit(9)\n"
            "e.update_document(ws, sys.argv[2], revision=ws.entered_revision(sys.argv[2]), boxes={'1': '77'})\n")

    def leftovers():
        return [p for p in ws.root.rglob(".*.tmp")]

    def kill():
        assert subprocess.run([sys.executable, "-c", code, str(tmp_path), doc.id]).returncode == 9
        assert len(leftovers()) == 1 and "77.00" in leftovers()[0].read_text(encoding="utf-8")

    kill()
    delete_document(ws, doc.id)
    assert leftovers() == [] and not ws.entered_dir.exists()
    doc = create_document(ws, kind="W-2", boxes=W2)
    kill()
    theirs = ws.root / ".notes.tmp"
    theirs.write_text("x")
    ws.save_answers(interview={})  # any later change
    assert leftovers() == [theirs] and list_documents(ws) == [get_document(ws, doc.id)]


def test_programs_entering_at_once_lose_nothing(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    code = (
        "import sys\nfrom taxfill_core.workspace import Workspace\nfrom taxfill_core.entered_documents import *\n"
        "ws = Workspace.open(sys.argv[1], 2025)\n"
        "for i in range(6): create_document(ws, kind='1099-INT', payer=f'p{i}', boxes={'1': str(i)})\n"
    )
    procs = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path)]) for _ in range(3)]
    threads = [threading.Thread(target=lambda: [create_document(ws, kind="W-2", boxes=W2) for _ in range(6)])
               for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [p.wait() for p in procs] == [0, 0, 0]
    docs = list_documents(ws)
    assert len(docs) == 30 and {r["file"] for r in rows(ws)} == {f"documents/entered/{d.id}.json" for d in docs}
    assert len(rows(ws)) == 30


@pytest.mark.parametrize("return_id", ["default", "as-filed"])
def test_a_purge_removes_both_files(tmp_path, return_id):
    ws = Workspace.open(tmp_path, 2025, return_id=return_id)
    other = Workspace.open(tmp_path, 2025, return_id="other")
    kept = create_document(other, kind="W-2", boxes=W2)
    doc = create_document(ws, kind="W-2", boxes=W2)
    ws.save_answers(interview={"trips": []})
    ws.purge_return()
    assert not ws.interview_path.exists() and not ws.entered_dir.exists()
    assert list_documents(other) == [kept]
    with pytest.raises((WorkspaceMissingError, EnteredDocumentNotFound)):
        update_document(ws, doc.id, revision=doc.revision, boxes=W2)
    assert not ws.entered_dir.exists()


def _set_schema(path, n):
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "schema": n}), encoding="utf-8")


def test_a_newer_file_is_refused_and_untouched(ws):
    doc = create_document(ws, kind="W-2", boxes=W2)
    ws.save_answers(interview={"trips": []})
    _set_schema(ws.entered_path(doc.id), 2)
    _set_schema(ws.interview_path, 2)
    before = {p: p.read_bytes() for p in ws.root.rglob("*") if p.is_file()}
    for call in (lambda: list_documents(ws), lambda: get_document(ws, doc.id), lambda: delete_document(ws, doc.id),
                 lambda: create_document(ws, kind="W-2"), lambda: update_document(ws, doc.id, revision="", boxes={}),
                 ws.load_interview, lambda: ws.save_answers(profile={}, interview={})):
        with pytest.raises(WorkspaceVersionError, match="newer TaxFill"):
            call()
    assert {p: p.read_bytes() for p in ws.root.rglob("*") if p.is_file()} == before


def test_a_damaged_document_is_named_and_can_be_deleted(ws):
    bad, good = (create_document(ws, kind="W-2", boxes=W2) for _ in range(2))
    for broken in ("{", "[]", "[" * 100_000, '{"schema": 1, "kind": "W-2", "owner": "taxpayer", "boxes": {"employee_ssn": "x"}}'):
        ws.entered_path(bad.id).write_text(broken, encoding="utf-8")
        assert problems(list_documents, ws) == [("document_damaged", {"id": bad.id})]
    ws.entered_path(bad.id).unlink()
    ws.entered_path(bad.id).mkdir()  # there, and not to be opened
    assert problems(list_documents, ws) == [("document_damaged", {"id": bad.id})]
    ws.entered_path(bad.id).rmdir()
    ws.entered_path(bad.id).write_text("{", encoding="utf-8")
    update_document(ws, good.id, revision=good.revision, boxes={})
    assert len(rows(ws)) == 2  # its row stays until it is deleted
    delete_document(ws, bad.id)
    assert [d.id for d in list_documents(ws)] == [good.id] and len(rows(ws)) == 1


def test_a_damaged_profile_stops_the_change(ws):
    for broken in ("{", "[]", '{"income_documents": 5}'):
        ws.profile_path.write_text(broken, encoding="utf-8")
        with pytest.raises(ValueError):
            create_document(ws, kind="W-2", boxes=W2)
        assert ws.entered_ids() == [] and ws.profile_path.read_text(encoding="utf-8") == broken


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and links")
def test_the_files_are_private_and_never_behind_a_link(ws, tmp_path):
    doc = create_document(ws, kind="W-2", boxes=W2)
    ws.save_answers(interview={})
    assert ws.entered_path(doc.id).stat().st_mode & 0o777 == ws.interview_path.stat().st_mode & 0o777 == 0o600
    assert ws.entered_dir.stat().st_mode & 0o777 == 0o700
    outside = tmp_path / "outside"
    ws.entered_dir.rename(outside)
    ws.entered_dir.symlink_to(outside)
    before = (outside / f"{doc.id}.json").read_bytes()
    for call in (lambda: create_document(ws, kind="W-2"), lambda: ws.delete_entered(doc.id)):
        with pytest.raises(ValueError, match="link"):
            call()
    assert [p.name for p in outside.iterdir()] == [f"{doc.id}.json"] and (outside / f"{doc.id}.json").read_bytes() == before


# ── the questionnaire file ───────────────────────────────────────────────────
def test_answers_save_together_or_not_at_all(ws):
    assert ws.answers_revision() == "" and ws.load_interview() is None
    seen = ws.save_answers(profile={"a": 1}, interview={"trips": [1]}, expected_revision="")
    assert seen == ws.answers_revision() and ws.load_interview() == {"trips": [1], "schema": 1}
    ws.save_profile({"a": 2})  # another program
    with pytest.raises(WorkspaceConflictError):
        ws.save_answers(profile={"a": 3}, interview={"trips": []}, expected_revision=seen)
    assert ws.load_profile() == {"a": 2} and ws.load_interview()["trips"] == [1]


def test_a_kill_while_answers_save_leaves_whole_files(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile={"a": 1}, interview={"n": 1})
    code = ("import os, sys\nfrom taxfill_core import workspace as w\nw.os.replace = lambda *a: os._exit(9)\n"
            "w.Workspace(sys.argv[1], 2025).save_answers(profile={'a': 2}, interview={'n': 2})\n")
    assert subprocess.run([sys.executable, "-c", code, str(tmp_path)]).returncode == 9
    assert ws.load_profile() == {"a": 1} and ws.load_interview()["n"] == 1
    ws.interview_path.write_text("{", encoding="utf-8")
    ws.save_answers(interview={"n": 3})  # a damaged file can be replaced
    assert ws.load_interview()["n"] == 3
    assert wsmod.INTERVIEW_SCHEMA == 1


# ── checks ───────────────────────────────────────────────────────────────────
# 2025: 6.2% of 68,000 is 4,216.00; 1.45% of it is 986.00.
FULL = {**W2, "3": "68000", "4": "4216.00", "5": "68000", "6": "986.00"}


def test_an_ordinary_w2_raises_nothing():
    assert found("W-2", FULL) == []
    assert found("W-2", {**FULL, "4": "4216.26", "6": "985.74"}) == []  # payday rounding


@pytest.mark.parametrize("change,expected", [
    ({"4": "421.60"}, [("ss_tax_off_rate", ["4", "3"])]),
    ({"4": "0"}, [("ss_tax_off_rate", ["4", "3"])]),
    ({"6": "98.60"}, [("medicare_tax_off_rate", ["6", "5"])]),
    ({"2": "680000"}, [("withholding_over_income", ["2", "1"])]),
    ({"17": "500"}, []),  # box 16 is not entered: nothing to compare with
    ({"16": "100", "17": "500"}, [("withholding_over_income", ["17", "16"])]),
    ({"1": "-1"}, [("negative_amount", ["1"]), ("withholding_over_income", ["2", "1"])]),
    # Tips are in the same tax: 6.2% of 70,000 is 4,340.00 and 1.45% of it 1,015.00.
    ({"7": "2000", "4": "4340", "5": "70000", "6": "1015"}, []),
    ({"7": "2000", "4": "4340"}, [("medicare_wages_below_ss_wages", ["5", "3", "7"])]),
    # 176,100 is the 2025 base; the most box 4 can be is 10,918.20.
    ({"3": "176101", "5": "200000", "4": "10918.20", "6": "2900"}, [("ss_wages_over_base", ["3"])]),
    ({"3": "176100", "5": "200000", "4": "12400", "6": "2900"}, [("ss_tax_over_max", ["4"])]),
    # Above 200,000 the employer withholds 0.9% more: 1.45% of 300,000 is 4,350, 0.9% of 100,000 is 900: 5,250.
    ({"3": "176100", "4": "10918.20", "5": "300000", "6": "5250"}, []),
    ({"3": "176100", "4": "10918.20", "5": "300000", "6": "4350"}, [("medicare_tax_off_rate", ["6", "5"])]),
    # Code A: tax on tips the employer could not collect.
    ({"4": "4000", "12a": "A 216.00"}, []),
    ({"12a": "ZZ 5"}, [("box12_not_recognized", ["12a"])]),
    ({"12a": "D"}, [("box12_code_without_amount", ["12a"])]),
    ({"12a": "5,000.00", "12b": "D 5000"}, [("box12_amount_without_code", ["12a"])]),
    ({"15_state": "CA"}, []),
    ({"15_state": "ZQ"}, [("state_not_recognized", ["15_state"])]),
    ({"14b": "101"}, [("box14b_before_2026", ["14b"]), ("occupation_code_without_tips", ["14b"])]),
])
def test_w2_checks(change, expected):
    assert found("W-2", {**FULL, **change}) == expected


def test_the_params_carry_the_working():
    check = check_document("W-2", read_boxes("W-2", {**FULL, "4": "421.60"}), 2025)[0]
    assert check.params == {"expected": "4216.00", "entered": "421.60", "rate": "0.062"}


@pytest.mark.parametrize("year", range(2019, 2027))
def test_the_base_is_the_years_own(year):
    law = load_knowledge("federal", year).tax.employee_social_security
    at = {"3": str(law.ss_wage_base), "4": str(law.max_withholding)}
    assert found("W-2", at, year) == []
    assert found("W-2", {**at, "3": str(law.ss_wage_base + 1)}, year) == [("ss_wages_over_base", ["3"])]


def test_the_2026_tip_boxes():
    assert found("W-2", {"12a": "TP 500"}, 2026) == [("tips_code_without_occupation", ["12a"])]
    assert found("W-2", {"12a": "TP 500", "14b": "000"}, 2026) == [("occupation_code_not_qualified", ["14b"])]


@pytest.mark.parametrize("kind,boxes,expected", [
    # 14% of 5,000 is 700.
    ("1042-S", {"1": "16", "2": "5000", "3b": "14.00", "7a": "700"}, []),
    ("1042-S", {"1": "16", "2": "5000", "3b": "14.00", "7a": "1500"}, [("tax_off_printed_rate", ["7a", "2", "3b"])]),
    ("1042-S", {"1": "20", "2": "5000", "3a": "04", "3b": "00.00", "7a": "0"}, []),
    ("1042-S", {"2": "100", "3b": "see note", "7a": "200"}, [("withholding_over_income", ["7a", "2"])]),
    # Box 10 is the credit that is used: 700 typed as 7000.
    ("1042-S", {"1": "16", "2": "5000", "3b": "14.00", "7a": "700", "10": "7000"}, [("withholding_over_income", ["10", "2"])]),
    ("1099-INT", {"1": "10", "3": "100", "4": "24"}, []),
    ("1099-INT", {"1": "10", "4": "24"}, [("withholding_over_income", ["4", "1"])]),
    ("1099-DIV", {"1a": "100", "1b": "120", "5": "10"}, [("part_over_total", ["1b", "1a"])]),
    ("1099-DIV", {"1a": "100", "1b": "80", "5": "10"}, []),
    # Forms 1099-NEC, 1099-MISC and 1099-K for 2026: tips and overtime are "included in the amount reported in" the box.
    ("1099-NEC", {"1": "100", "1b": "120", "1d": "10"}, [("part_over_total", ["1b", "1"])]),
    ("1099-MISC", {"3": "100", "13a": "20", "14": "130"}, [("part_over_total", ["14", "3"])]),
    ("1099-K", {"1a": "100", "1c": "130"}, [("part_over_total", ["1c", "1a"])]),
    ("1099-B", {"1d": "100", "2_short_term": True, "2_long_term": True},
     [("both_terms_checked", ["2_short_term", "2_long_term"])]),
    ("1099-B", {"1d": "100", "12": True}, [("basis_reported_without_term", ["12"])]),
    ("1099-B", {"1d": "100", "12": True, "2_short_term": True, "applicable_8949_checkbox": "B"},
     [("form_8949_box_disagrees", ["applicable_8949_checkbox"])]),
    ("1099-B", {"1d": "100", "applicable_8949_checkbox": "X"}, []),
    ("1099-B", {"1d": "100", "2_long_term": True, "applicable_8949_checkbox": "X"}, []),
    ("1099-B", {"1d": "100", "12": True, "2_long_term": True, "applicable_8949_checkbox": "X"},
     [("form_8949_box_disagrees", ["applicable_8949_checkbox"])]),
    ("1095-A", {"void": True, "33a": "100"}, [("form_is_void", ["void"])]),
    ("1095-A", {"corrected": True, "33a": "100"}, []),
    ("paystub", {"gross_current": "100", "gross_ytd": "50"}, [("engine_finding", ["gross_current", "gross_ytd"])]),
])
def test_other_kinds(kind, boxes, expected):
    assert found(kind, boxes) == expected


def test_a_price_per_share_keeps_its_decimals():
    # Form 3922: 100 dollars of pay buy 5.3937 shares at 18.54 each. As money both were refused after two decimals.
    boxes = read_boxes("3922", {"3": "185.123456", "4": "1,023.40", "5": "18.5404", "6": "5.3937", "8": "$17.0001"})
    assert boxes == {"3": "185.123456", "4": "1023.40", "5": "18.5404", "6": "5.3937", "8": "17.0001"}
    assert read_boxes("K-1 (1120-S)", {"d_shares_end": "100,000,000", "h_shares_end": "33.333"}) == {
        "d_shares_end": "100000000", "h_shares_end": "33.333"}
    for typed, code in (("12,5", "box_invalid"), ("-3", "box_invalid"), ("5 shares", "box_invalid"),
                        ("999881234", "looks_like_tax_id"), ("999-88-1234", "looks_like_tax_id")):
        with pytest.raises(EnteredDocumentError) as refused:
            read_boxes("3922", {"6": typed})
        assert [(p.code, p.params["box"]) for p in refused.value.problems] == [(code, "6")], typed


def test_a_typed_paper_is_filed_under_the_lists_keys_whatever_number_its_year_prints():
    # Box 11 of a 2021 Form 1099-DIV is typed under the key "12": the page prints that year's number beside it. Read as a
    # printed number it would be the private activity bond box of that year.
    for year in range(2019, 2027):
        assert check_document("1099-DIV", {"1a": "10.00", "12": "900.00"}, year) == [], year
        assert check_document("1099-K", {"1a": "10.00", "6": "1.00", "8": "OH"}, year) == [], year


def test_every_kind_can_be_entered_empty(ws):
    for kind in DOCUMENT_SPECS:
        doc = create_document(ws, kind=kind)
        assert doc.boxes == {} and not set(doc.missing) & {b.key for b in DOCUMENT_SPECS[kind].boxes if b.type in ("ssn", "tin", "ein")}
        assert check_document(kind, {}, 2025) == doc.checks == []
    Profile.model_validate(ws.load_profile())
