"""The file to sign: which details are taken, when it is stamped, and that nothing of what was typed for it stays anywhere.
People and numbers are invented."""
from __future__ import annotations

import copy
import gc
import io
import logging
import threading

import pytest
from forms_client import ACCOUNT, PERSONAL, SECRETS, SSN, Forms, filed_wrong, items, student, working
from pypdf import PdfReader
from test_web_forms import forms
from web_client import WRITE, client_for, code

from taxfill_core import packet_pdf
from taxfill_core.packet_models import PacketError, Personal
from taxfill_core.packet_pdf import COMPARISON_STAMP, DRAFT_STAMP, Typeset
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
    assert words(draft.content).count(DRAFT_STAMP) == 2
    view = ready(story)
    file = story.export(view)
    assert file.headers["x-taxfill-stamp"] == "none" and DRAFT_STAMP not in words(file.content)
    assert file.headers["content-type"] == "application/pdf" and file.headers["cache-control"] == "no-store"
    assert file.headers["content-disposition"] == 'attachment; filename="TaxFill-2025-Form-1040.pdf"'
    assert "Zyzzyva" in words(file.content) and "Springfield" in words(file.content)
    # What is left empty is written by hand, and is no reason for a stamp.
    empty = story.export(story.forms(), {})
    assert empty.headers["x-taxfill-stamp"] == "none" and "Zyzzyva" not in words(empty.content)
    assert story.export(story.forms(), None).status_code == 200


def test_an_amended_return_and_a_comparison(root):
    story = filed_wrong(root)
    view = ready(story, "amend")
    file = story.export(view)
    assert file.headers["x-taxfill-stamp"] == "none" and file.headers["content-disposition"].endswith('Form-1040-X.pdf"')
    compared = story.export(story.forms("compare"))
    assert compared.headers["x-taxfill-stamp"] == "comparison" and COMPARISON_STAMP in words(compared.content)
    steps = story.steps("amend").json()
    assert steps["stamp"] == [] and "follow_amendment" in [s["code"] for s in steps["keep"]]
    events = [e["params"] for e in story.client.get("/api/history").json()[0]["events"] if e["code"] == "exported"]
    assert events == [{"goal": "compare", "stamp": ["comparison"], "sheets": ["f1040"]},
                      {"goal": "amend", "stamp": [], "sheets": ["f1040x", "f1040"]}]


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
    assert not list(root.rglob(".work")) and not list(root.rglob("review.json"))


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


def test_other_shapes(root):
    story = Forms(root)
    for personal in ("x", 5, ["x"], {"people": {"999-88-4586": {}}}, {"people": 5}):
        r = story.export({"by_hand": [], "goal": "file", "revision": ""}, personal)
        assert (r.status_code, code(r)) == (422, "invalid_request") and "999-88" not in r.text
        assert all(f.startswith("body.personal") for f in r.json()["error"]["params"]["fields"])


def test_what_is_a_number_of_the_right_form():
    good = [SSN, "123-45-6789", *(f"912{gap}{group}{gap}1234" for group, gap in ((50, ""), (93, " ")))]
    assert all(details._tax_id(details._digits(n)) for n in good)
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
               story.export(view), story.export(story.forms(), acknowledged=["schedule_eic"])]
    assert [r.status_code for r in refused] == [422, 422, 409, 422]
    said = "".join(r.text for r in refused) + "".join(
        story.send(*call).text for call in (("GET", "forms"), ("GET", "paper-questions"), ("GET", "calculation")))
    said += story.client.get("/api/history").text + str(file.headers) + caplog.text + "".join(capfd.readouterr())
    files = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert len(files) > 5 and not list(root.rglob(".work"))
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
