"""The file to sign: which details are taken, when it is stamped, and that nothing of what was typed for it stays anywhere.
People and numbers are invented."""
from __future__ import annotations

import copy
import gc
import io
import logging
import re
import threading
from pathlib import Path

import pytest
from forms_client import ACCOUNT, PERSONAL, SECRETS, SSN, Forms, filed_wrong, items, student, working
from pypdf import PdfReader
from test_web_forms import forms
from web_client import WRITE, client_for, code

from taxfill_core import packet_pdf
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import PacketError, PaperCheck, Personal
from taxfill_core.packet_pdf import COMPARISON_STAMP, DRAFT_STAMP, Typeset
from taxfill_core.return_review import load_review
from taxfill_core.workspace import Workspace
from taxfill_web import history
from taxfill_web import personal as details
from taxfill_web.errors import ApiError


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


def ready(story: Forms, goal: str | None = None) -> dict:
    """Everything answered and checked."""
    forms(story, goal)
    story.answer_the_paper(goal)
    return story.check_all(goal)


def words(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)


def name_of(form: str, year: str = "2025") -> str:
    """With the day and the minute, so that an older file is not taken for the new one."""
    return rf'attachment; filename="TaxFill-{year}-{form}-20\d\d-\d\d-\d\d-\d{{4}}\.pdf"'


def changed(**paths) -> dict:
    """PERSONAL with other details: ``taxpayer__tax_id="…"``."""
    out = copy.deepcopy(PERSONAL)
    for path, value in paths.items():
        *names, last = path.split("__")
        at = out
        for name in names:
            at = at["people"].setdefault(name, {}) if name in ("taxpayer", "spouse", "dependent_1") else at.setdefault(name, {})
        at[last] = value
    return out


# ── the file ─────────────────────────────────────────────────────────────────
def test_a_file_without_a_stamp_only_when_nothing_is_open(root):
    story = working(root)
    draft = story.export(forms(story), acknowledged=[])
    assert (draft.status_code, draft.headers["x-taxfill-stamp"]) == (200, "not_checked,question_open,by_hand_open")
    assert words(draft.content).count(DRAFT_STAMP) == 2 and re.fullmatch(name_of("Form-1040-DRAFT"), draft.headers["content-disposition"])
    view = ready(story)
    file = story.export(view)
    assert file.headers["x-taxfill-stamp"] == "none" and DRAFT_STAMP not in words(file.content)
    assert file.headers["content-type"] == "application/pdf" and file.headers["cache-control"] == "no-store"
    assert re.fullmatch(name_of("Form-1040"), file.headers["content-disposition"])
    assert "Zyzzyva" in words(file.content) and "Springfield" in words(file.content)
    # What is left empty is written by hand, and is no reason for a stamp.
    empty = story.export(story.forms(), {})
    assert empty.headers["x-taxfill-stamp"] == "none" and "Zyzzyva" not in words(empty.content)
    assert story.export(story.forms(), None).status_code == 200


def test_nothing_of_a_file_stays_in_memory_when_all_data_is_deleted(root):
    """What was typed for the file, such as the SSN, is in no file; the finished forms are in the memory of the service."""
    story = working(root)
    assert story.export(ready(story)).status_code == 200
    state = story.client.app.state
    assert story.client.get("/api/history").status_code == 200
    assert {key[0] for key in state.packets._kept} == {key[0] for key in state.history.kept} == {story.id}
    assert story.client.delete("/api/data", headers=WRITE).status_code == 204
    assert not state.packets._kept and not state.history.kept


def test_an_amended_return_and_a_comparison(root):
    story = filed_wrong(root)
    view = ready(story, "amend")
    file = story.export(view)
    assert file.headers["x-taxfill-stamp"] == "none" and re.fullmatch(name_of("Form-1040-X"), file.headers["content-disposition"])
    compared = story.export(story.forms("compare"))
    assert compared.headers["x-taxfill-stamp"] == "comparison" and COMPARISON_STAMP in words(compared.content)
    assert re.fullmatch(name_of("Form-1040-COMPARISON"), compared.headers["content-disposition"])
    steps = story.steps("amend").json()
    assert steps["stamp"] == [] and "follow_amendment" in [s["code"] for s in steps["keep"]]
    events = [e["params"] for e in story.client.get("/api/history").json()[0]["events"] if e["code"] == "exported"]
    with story.client.app.state.library.opened(story.id) as ws:
        log = load_review(ws).exports
    assert [(entry.goal, entry.stamp) for entry in log] == [("amend", None), ("compare", COMPARISON_STAMP)]
    assert events == [{"goal": "compare", "stamp": ["comparison"], "sheets": ["f1040"], "outdated": False},
                      {"goal": "amend", "stamp": [], "sheets": ["f1040x", "f1040"], "outdated": False}]


def test_a_refusal_leaves_the_page_the_version_it_has(root, monkeypatch):
    """The page asks again with the same revision, once the detail is shorter."""
    story = working(root)
    view = ready(story)

    def refuse(*args, **kwargs):
        raise PacketError("read_back_failed", form="f1040", line="1a")

    too_long = story.export(view, changed(taxpayer__occupation="Beekeeper and " * 12))
    with monkeypatch.context() as patch:
        patch.setattr(packet_pdf, "bind", refuse)
        broken = story.export(view)
    assert [(r.status_code, code(r)) for r in (too_long, broken)] == [(422, "does_not_fit"), (500, "read_back_failed")]
    assert story.forms() == view and not view["by_hand"][0]["acknowledged"]
    assert "exported" not in {e["code"] for e in story.client.get("/api/history").json()[0]["events"]}
    file = story.export(view)
    assert (file.status_code, file.headers["x-taxfill-stamp"]) == (200, "none")
    after = story.forms()
    assert after["revision"] == file.headers["x-taxfill-revision"] != view["revision"]
    assert after["stamp"] == [] and after["by_hand"][0]["acknowledged"]
    # What the person says now counts, not what they said before.
    assert story.export(after, acknowledged=[]).headers["x-taxfill-stamp"] == "by_hand_open"
    assert not story.forms()["by_hand"][0]["acknowledged"]


REASONS = ("not_checked", "question_open", "by_hand_open", "check_failed")


@pytest.mark.parametrize("reason", REASONS)
def test_each_reason_alone_stamps_every_page(root, monkeypatch, reason):
    """By the pages of the file: the header could say one thing and the paper another."""
    story = working(root)
    view, said = ready(story), None
    if reason == "not_checked":
        assert story.mark(view, items(view, "checked")[:1], checked=False).status_code == 200
    elif reason == "question_open":
        assert story.reply("digital_assets", state="clear").status_code == 200
        story.check_all()
    elif reason == "by_hand_open":
        said = []
    else:
        real = packet_pdf._paper_checks

        def failing(*args):
            checks, rest = real(*args)
            return [*checks, PaperCheck(part="identity", form="f1040", status="FAIL")], rest

        monkeypatch.setattr(packet_pdf, "_paper_checks", failing)
    file = story.export(story.forms(), acknowledged=said)
    assert (file.status_code, file.headers["x-taxfill-stamp"]) == (200, reason)
    pages = [page.extract_text() for page in PdfReader(io.BytesIO(file.content)).pages]
    assert len(pages) == 2 and all(DRAFT_STAMP in page for page in pages)


def test_a_tick_counts_for_what_was_read(root, monkeypatch):
    """The page showed another amount than the one that is asked for now: no file, and nothing is ticked."""
    story = working(root)
    view = ready(story)
    read = {"code": "signature", "params": {**view["by_hand"][0]["params"], "page": 9}}
    r = story.export(view, acknowledged=[read])
    assert (r.status_code, code(r)) == (422, "by_hand_not_there")
    assert story.forms() == view


def test_a_file_that_cannot_be_noted_changes_nothing(root, monkeypatch):
    story = working(root)
    view = ready(story)

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr("taxfill_core.workspace.Workspace.save_review", full)
        r = story.export(view)
    assert (r.status_code, code(r)) == (500, "storage_unavailable") and story.forms() == view
    assert story.export(view).headers["x-taxfill-stamp"] == "none"


def test_an_answer_that_changes_while_the_file_is_made(root, monkeypatch):
    """No file: what is printed would not be what is on the screen."""
    story = working(root)
    view, real = ready(story), packet_pdf.bind

    def slowly(*args, **kwargs):
        other = threading.Thread(target=lambda: story.document({"1": "1000"}, payer="Second Example"))
        other.start()
        other.join(20)  # nobody holds the year's lock while a file is made
        assert not other.is_alive()
        return real(*args, **kwargs)

    monkeypatch.setattr(packet_pdf, "bind", slowly)
    r = story.export(view)
    assert (r.status_code, code(r)) == (409, "changed_elsewhere")
    assert "exported" not in {e["code"] for e in story.client.get("/api/history").json()[0]["events"]}


def test_a_return_deleted_while_its_forms_are_made(root, monkeypatch):
    story = working(root)
    view, real = ready(story), packet_pdf.verify_filing

    def and_delete(*args, **kwargs):
        assert story.client.delete(story.url, headers=WRITE).status_code == 204
        return real(*args, **kwargs)

    monkeypatch.setattr(packet_pdf, "verify_filing", and_delete)
    r = story.export(view)
    assert (r.status_code, code(r)) == (404, "not_found")
    assert not list(root.rglob(".work*")) and not list(root.rglob("review.json"))


def test_a_return_that_is_going_while_its_forms_are_made(root, monkeypatch):
    """The files go first and meta.json last, so the forms can miss one before the return is gone. The deletion waits until
    they have ended, and says that it worked."""
    story = working(root)
    forms(story)
    app, real = story.client.app, packet_pdf.verify_filing
    app.state.packets._kept.clear()
    going = threading.Thread(target=lambda: seen.append(story.client.delete(story.url, headers=WRITE).status_code))
    seen, purge = [], Workspace.purge_return

    def slowly(self):
        for path in self.root.glob(".work*/*.pdf"):
            path.unlink()
        started.set()
        ended.wait(5)
        return purge(self)

    started, ended = threading.Event(), threading.Event()

    def meanwhile(*args, **kwargs):
        going.start()
        assert started.wait(5)
        threading.Timer(0.2, ended.set).start()
        return real(*args, **kwargs)

    monkeypatch.setattr(Workspace, "purge_return", slowly)
    monkeypatch.setattr(packet_pdf, "verify_filing", meanwhile)
    r = story.client.get(f"{story.url}/forms")
    going.join(10)
    assert (r.status_code, code(r), seen) == (404, "not_found", [204])
    assert not app.state.packets._kept and not list(root.rglob(".work*"))


def test_nothing_of_a_deleted_return_is_kept(root, monkeypatch):
    """It was read before it was deleted, and worked out after."""
    story = working(root)
    app, real = story.client.app, build_packet

    def and_delete(*args, **kwargs):
        assert story.client.delete(story.url, headers=WRITE).status_code == 204
        return real(*args, **kwargs)

    monkeypatch.setattr("taxfill_web.packets.build_packet", and_delete)
    assert story.client.get(f"{story.url}/calculation").status_code in (200, 404)
    assert not app.state.packets._kept
    monkeypatch.undo()
    other = filed_wrong(root, client=story.client)
    read = history.read

    def and_go(*args, **kwargs):
        found = read(*args, **kwargs)
        app.state.history.forget(other.url.rsplit("/")[-1])
        return found

    monkeypatch.setattr(history, "read", and_go)
    assert story.client.get("/api/history").status_code == 200 and not app.state.history.kept


def test_a_second_app_leaves_the_forms_in_the_making_alone(root, monkeypatch):
    """It clears at its start what a killed one left, and only that."""
    story = working(root)
    real, seen = packet_pdf.verify_filing, []
    left = Path(next(root.rglob("meta.json"))).parent / ".work-1"
    left.mkdir()
    (left / "f1040.pdf").write_text(SSN)
    (left / ".lock").touch()

    def and_start(*args, **kwargs):
        client_for(root)
        seen.extend(sorted(p.name.partition("-")[0] for p in root.rglob(".work*")))
        return real(*args, **kwargs)

    monkeypatch.setattr(packet_pdf, "verify_filing", and_start)
    assert story.export(forms(story)).status_code == 200
    assert seen and set(seen) == {".work"} and not left.exists() and not list(root.rglob(".work*"))


# ── the details ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(("wrong", "fields"), [
    *(({"taxpayer__tax_id": wrong}, ["taxpayer.tax_id"]) for wrong in (
        "123-45-678", "none", *(f"{area}-{group}-3456" for area, group in (("000", 12), (666, 12), (999, 49), (999, 89))))),
    ({"spouse__tax_id": SSN}, ["spouse.tax_id"]), ({"taxpayer__ip_pin": "12345"}, ["taxpayer.ip_pin"]),
    ({"taxpayer__first": "小明", "address__city": "北京"}, ["address.city", "taxpayer.first"]),
    ({"address__state": "Illinois"}, ["address.state"]), ({"address__state": "XX", "address__zip": "6270"}, ["address.state", "address.zip"]),
    ({"address__foreign_country": "CN"}, ["address.state", "address.zip"]), ({"address__foreign_postal": "100000"}, ["address.foreign_postal"]),
    ({"address__state": "", "address__zip": "", "address__foreign_country": "US"}, ["address.foreign_country"]),
    ({"email": "quillon"}, ["email"]), ({"bank__routing": "123456789"}, ["bank.routing"]), ({"bank__routing": "990000006"}, ["bank.routing"]),
    ({"bank__account": "12 34/56"}, ["bank.account"]), ({"bank__account": "1" * 18}, ["bank.account"]),
    ({"bank__kind": "gold"}, ["bank.kind"]), ({"phone": "5" * 300}, ["phone"]), ({"phone": 5550142}, ["phone"]),
    ({"nickname": "Q"}, ["*"]), ({"taxpayer__nickname": "Q"}, ["taxpayer.*"])])
def test_a_wrong_detail_is_named_and_nothing_is_printed(root, monkeypatch, wrong, fields):
    monkeypatch.setattr(packet_pdf, "typeset", lambda *a, **k: pytest.fail("typeset"))
    story = Forms(root)
    r = story.export({"by_hand": [], "goal": "file", "revision": ""}, changed(**wrong))
    assert (r.status_code, code(r)) == (422, "invalid_request")
    assert r.json()["error"]["params"]["fields"] == [f"body.personal.{name}" for name in fields]
    for value in (*wrong.values(), *SECRETS):
        assert len(str(value)) < 3 or str(value) not in r.text


def test_letters_that_have_a_plain_form(root):
    """What a Chinese keyboard types in full width is taken; a letter that the form's font lacks is named, with the hint."""
    typed = details.read({"people": {"taxpayer": {"first": "Ｑｕｉｌｌｏｎ", "tax_id": "９９９－８８－４５８６"}}, "phone": "５５５　０１４２"})
    assert (typed.people["taxpayer"].first, typed.people["taxpayer"].tax_id, typed.phone) == ("Quillon", SSN, "555 0142")
    r = Forms(root).export({"by_hand": [], "goal": "file", "revision": ""}, changed(taxpayer__first="Jiří Šimon", address__city="北京"))
    assert r.json()["error"]["params"] == {"fields": ["body.personal.address.city", "body.personal.taxpayer.first"],
                                           "plain": ["body.personal.taxpayer.first"]}


def test_other_shapes(root):
    story = Forms(root)
    for personal in ("x", 5, ["x"], {"people": {"999-88-4586": {}}}, {"people": 5}):
        r = story.export({"by_hand": [], "goal": "file", "revision": ""}, personal)
        assert (r.status_code, code(r)) == (422, "invalid_request") and "999-88" not in r.text
        assert all(f.startswith("body.personal") for f in r.json()["error"]["params"]["fields"])


def test_what_is_a_number_of_the_right_form():
    good = [SSN, "123-45-6789", *(f"912{gap}{group}{gap}1234" for group, gap in ((50, ""), (93, " ")))]
    assert all(details._tax_id(details._digits(n)) for n in good)
    assert not details._routing("133456787")  # 3x(1+4+7) + 7x(3+5+8) + (3+6+7) = 164; and no bank has a number from 13 to 20
    assert not details._routing("133456783")  # 160, so the check digit is right
    assert details._routing("123456780")  # by hand: 3x(1+4+7) + 7x(2+5+8) + (3+6+0) = 150
    assert not any(map(details._routing, ("123456781", "12345678", "1234567890", "003456780", "")))
    abroad = details.read({"address": {"street": "1 Example Road", "foreign_country": "MZ", "foreign_postal": "1100"}})
    assert abroad.address.foreign_country == "Mozambique"
    with pytest.raises(ApiError) as error:
        details.read({"bank": {"account": ACCOUNT + "!"}})
    assert error.value.__context__ is None and ACCOUNT not in repr(error.value.params)


def test_a_detail_that_is_longer_than_its_cell(root):
    story = working(root)
    view = ready(story)
    r = story.export(view, changed(taxpayer__occupation="Beekeeper and " * 12))
    assert (r.status_code, code(r)) == (422, "does_not_fit") and "Beekeeper" not in r.text
    assert r.json()["error"]["params"]["field"] == "taxpayer.occupation"


# ── what stays ───────────────────────────────────────────────────────────────
def _alive() -> dict[int, object]:
    """What could hold a detail. Whoever keeps this keeps the objects too, so none of the numbers is given again."""
    return {id(o): o for o in gc.get_objects() if type(o) in (Personal, Typeset)}


def test_nothing_of_it_stays(root, caplog, capfd, monkeypatch):
    """Not after a file, and not after a refusal: in no file, no log, no answer, no database and no object."""
    caplog.set_level(logging.DEBUG)
    of_others = _alive()  # apps of the tests before, constants of the tests of core
    story = student(root)
    view = ready(story)
    seen, real = [], packet_pdf.fill_form

    def watched(*args, **kwargs):
        out = real(*args, **kwargs)
        seen.append(oct(args[3].parent.stat().st_mode & 0o777))
        return out

    monkeypatch.setattr(packet_pdf, "fill_form", watched)
    file = story.export(view)
    assert file.status_code == 200 and set(seen) == {"0o700"}  # it did pass through a folder, its owner's alone
    assert SSN.replace("-", "") in words(file.content).replace(" ", "").replace("\n", "")
    refused = [story.export(story.forms(), changed(taxpayer__occupation="Beekeeper " * 30)),
               story.export(story.forms(), changed(bank__routing="123456789")),
               story.export(view), story.export(story.forms(), acknowledged=[{"code": "schedule_eic", "params": {}}])]
    assert [r.status_code for r in refused] == [422, 422, 409, 422]
    said = "".join(r.text for r in refused) + "".join(
        story.send(*call).text for call in (("GET", "forms"), ("GET", "paper-questions"), ("GET", "calculation")))
    said += story.client.get("/api/history").text + str(file.headers) + caplog.text + "".join(capfd.readouterr())
    files = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert len(files) > 5 and not list(root.rglob(".work*"))
    for secret in SECRETS:
        assert secret not in said, secret
        assert not [p for p, data in files.items() if secret.encode() in data], secret
    assert not [p for p, data in files.items() if b"%PDF" in data or b"\x89PNG" in data]
    gc.collect()
    left = {number: o for number, o in _alive().items() if number not in of_others}
    assert not [o for o in left.values() if type(o) is Personal and o.people]
    kept = [made.typeset for made in story.client.app.state.packets._kept.values()]
    assert {number for number, o in left.items() if type(o) is Typeset} <= {id(t) for t in kept}
    assert not any(SSN.encode() in sheet.form or SSN.replace("-", "").encode() in sheet.form for t in kept for sheet in t.sheets.values())


def test_a_killed_export_is_cleared_when_the_app_starts(root):
    working(root)
    folder = next(root.rglob("interview.json")).parent / ".work"
    folder.mkdir()
    (folder / "f1040.pdf").write_text(SSN)
    client = client_for(root)
    assert not folder.exists() and len(client.get("/api/returns").json()) == 1
    # A folder that holds something else is not this app's to clear.
    (folder / "mine").mkdir(parents=True)
    client_for(root)
    assert (folder / "mine").is_dir()


def test_items_and_details_have_a_cap(root):
    story = working(root)
    r = story.mark(forms(story), [{"sheet": "f1040", "line": "1a"}] * 40_000)
    assert (r.status_code, code(r)) == (413, "body_too_large")
    assert story.mark(story.forms(), items(story.forms())).status_code == 200


# ── after the file ───────────────────────────────────────────────────────────
def test_a_change_after_the_file_to_sign_is_said_wherever_the_file_is(root):
    """Also when the new figures were looked at since, so that nothing is open or marked as changed any more."""
    story = working(root)

    def said() -> set:
        [row] = [r for r in story.client.get("/api/returns").json() if r["id"] == story.id]
        [past] = [r for r in story.client.get("/api/history").json() if r["return"]["id"] == story.id]
        made = [e for e in past["events"] if e["code"] == "exported" and not e["params"]["stamp"]]
        view, steps = story.forms(), story.steps("file").json()
        assert view["exported"] == steps["exported"] and view["exported"]["at"] == row["exported"]
        newest = max(made, key=lambda e: e["at"])
        return {row["outdated"], view["exported"]["outdated"], newest["params"]["outdated"]}

    assert forms(story)["exported"] is None
    assert story.export(ready(story)).headers["x-taxfill-stamp"] == "none"
    assert said() == {False}
    story.document({"1": "4000"}, "1099-INT", payer="Example Bank")
    story.finish()
    assert ready(story)["stamp"] == []  # looked at again
    assert said() == {True}
    draft = story.export(story.forms(), acknowledged=[])  # a draft is no file to sign
    assert draft.headers["x-taxfill-stamp"] != "none" and said() == {True}
    assert story.export(ready(story)).headers["x-taxfill-stamp"] == "none"
    assert said() == {False}


def test_an_answer_for_the_paper_makes_the_file_out_of_date_and_looking_does_not(root):
    story = working(root)
    view = ready(story)
    story.export(view)
    story.mark(story.forms(), [{"sheet": "f1040", "line": "1a"}], checked=False)
    assert story.forms()["exported"]["outdated"] is False
    assert story.reply("digital_assets", True).status_code == 200
    assert story.forms()["exported"]["outdated"] is True
    assert story.reply("digital_assets", False).status_code == 200  # as it was: the file says it again
    assert story.forms()["exported"]["outdated"] is False


def test_the_order_in_which_the_pen_was_chosen_does_not_make_a_file_out_of_date(root):
    story = student(root)
    forms(story)
    by_pen = ["green_card_steps", "tax_residence"]
    for question in by_pen:
        assert story.reply(question, state="by_hand").status_code == 200
    story.answer_the_paper()
    assert story.export(story.check_all()).headers["x-taxfill-stamp"] == "none"
    assert story.reply(by_pen[0], False).status_code == 200
    assert story.forms()["exported"]["outdated"] is True
    assert story.reply(by_pen[0], state="by_hand").status_code == 200  # now the last of the two
    assert story.forms()["exported"]["outdated"] is False
