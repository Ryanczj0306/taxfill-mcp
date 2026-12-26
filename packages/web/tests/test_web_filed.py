"""The filed return over HTTP: a PDF in, its lines out, nothing of the file left. People and numbers are invented."""
from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import zlib
from typing import get_args

import pytest
from checkup_client import (
    ABROAD,
    GATE,
    NAME,
    SSN,
    TODAY,
    TWO_NONRESIDENTS,
    Checkup,
    begin,
    filled_pdf,
    gate,
    printed_pdf,
    typed,
    typed_over,
)
from pypdf import PdfReader, PdfWriter
from test_web_launch import CODE, _call
from web_client import WRITE, client_for, code

from taxfill_core.checkup import DueDays
from taxfill_core.compute.models import FilingStatus
from taxfill_core.filed_return import ADJUSTED_LINES, FiledRecord, FiledReturnError, read_filed
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import BLOCKING_CODES, FiledReturn, ReadProblem
from taxfill_web import checkup_view, security
from taxfill_web.routes import filed as routes

SECRET = "ZZ-secret-ZZ"


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def temp(tmp_path, monkeypatch):
    """The folder of temporary files, to be found empty."""
    folder = tmp_path / "temp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    monkeypatch.setenv("TMPDIR", str(folder))
    return folder


@pytest.fixture
def story(root):
    return Checkup(root)


def files_with(folder, *words: bytes):
    # Times are left out: the microseconds of a moment can hold any four digits, and one run in 1,700 failed for that.
    text = {p: re.sub(rb"T\d\d:\d\d:\d\d\.\d+", b"", p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
    return [p for p, data in text.items() if any(w in data for w in words)]


# ── import ───────────────────────────────────────────────────────────────────
def test_a_pdf_is_read_shown_and_not_kept(story, root, temp, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    data = filled_pdf(tmp_path, {**GATE, "filing_status.single": True})
    before = sorted(root.rglob("*"))
    r = story.upload(data, name=f"{NAME} {SSN}.pdf")
    assert r.status_code == 200, r.text
    read = r.json()
    assert (read["form"], read["filing_status"], read["year"], read["to_confirm"]) == ("1040", "single", 2025, [])
    lines = read["lines"]["f1040"]
    assert lines["1a"] == {"state": "amount", "amount": "68000.00", "how": "field", "page": 1, "confirm": False}
    assert lines["2b"]["state"] == "blank" and lines["2b"]["amount"] is None
    assert sorted(root.rglob("*")) == before and list(temp.iterdir()) == []      # saved nowhere
    assert story.get("filed")["filed"] is None
    text = r.text + caplog.text
    assert not [w for w in (*NAME.split(), SSN, SSN.replace("-", ""), str(root)) if w in text]
    # What the page got is what it sends back.
    saved = story.ok("PUT", "filed", {k: read[k] for k in ("form", "filing_status", "lines", "boxes", "copies", "confirmed")} | {"revision": ""})
    assert saved["filed"]["lines"] == read["lines"] and saved["filed"]["boxes"] == read["boxes"]


def test_a_printed_copy_has_to_be_confirmed_line_by_line(story, tmp_path):
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "68000", "2": "6800"})
    data = printed_pdf(filled_pdf(tmp_path, {**GATE, "filing_status.single": True}))
    read = story.upload(typed_over(data, "25a", "999")).json()
    lines = read["lines"]["f1040"]
    assert lines["25a"]["state"] == "unread" and lines["25a"]["amount"] is None     # never 0, never the wrong amount
    waiting = {(x["form"], x["line"]) for x in read["to_confirm"]}
    assert {("f1040", "1a"), ("f1040", "2b"), ("f1040", "filing_status.single")} <= waiting and ("f1040", "25a") not in waiting
    assert read["confirmed"] == {} and {n["code"] for n in read["notices"]} >= {"needs_confirmation", "lines_unread"}

    body = {k: read[k] for k in ("form", "filing_status", "lines", "boxes", "copies")}
    saved = story.ok("PUT", "filed", {**body, "confirmed": {}, "revision": ""})
    view = story.get("checkup")
    assert view["document_checks"] == [] or all(c["as_filed"] is None for c in view["document_checks"])
    assert view["totals"]["as_filed"] is None and view["line_diffs"] == [] and view["arithmetic"] == []
    assert {"form": "f1040", "line": "25a"} in view["unread"] and len(view["to_confirm"]) == len(waiting)
    assert view["filed"] == {"form": "1040", "filing_status": "single"} and view["form_check"]["filed_status"] is None

    story.ok("PUT", "filed", {**body, "confirmed": {"f1040": ["1a", "filing_status.single"]}, "revision": saved["revision"]})
    view = story.get("checkup")
    assert [(c["check"], c["code"]) for c in view["document_checks"] if c["as_filed"] is not None] == [("wages", "matches")]
    assert view["form_check"]["filed_status"] == "single" and len(view["to_confirm"]) == len(waiting) - 2


def test_every_refusal_of_the_reader_has_its_error(story, monkeypatch):
    status = {"too_big": 413}
    params = {"blank_needed": {"forms": ["f1040"]}, "too_big": {"limit_mb": 20}}
    for reason in sorted(BLOCKING_CODES - checkup_view.TYPED_REASONS):
        refusal = FiledReturn(ok=False, problems=[ReadProblem(code=reason, blocking=True, params=params.get(reason, {}))])
        monkeypatch.setattr(routes, "read_return", lambda data, year, r=refusal, **_: r)
        r = story.upload(b"%PDF-1.7")
        assert (r.status_code, code(r)) == (status.get(reason, 422), checkup_view.READER_ERRORS[reason])
        assert r.json()["error"]["params"] == {"reason": reason, **params.get(reason, {})}


def encrypted() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.encrypt("a password")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_files_that_cannot_be_read(story, temp):
    empty_page = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.write(empty_page)
    for data, error in ((b"", "pdf_not_readable"), (b"hello" * 100, "pdf_not_readable"), (encrypted(), "pdf_encrypted"),
                        (b"%PDF-1.7\n" + bytes(range(256)) * 50, "pdf_not_readable"), (empty_page.getvalue(), "pdf_no_text")):
        r = story.upload(data, name=f"{SECRET}.pdf")
        assert (r.status_code, code(r)) == (422, error), r.text
        assert SECRET not in r.text and list(temp.iterdir()) == []


def bomb() -> bytes:
    """A page of six million drawing steps in a small file."""
    content = zlib.compress(b"BT /F1 9 Tf 40 765 Td (Form 1040 \\(2025\\)) Tj ET " + b"0 0 m 600 700 l S " * 6_000_000, 9)
    body = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1<</Type/Font/Subtype/Type1"
            b"/BaseFont/Helvetica>>>>>>>>", b"<</Length %d/Filter/FlateDecode>>stream\n" % len(content) + content + b"\nendstream"]
    out, offsets = b"%PDF-1.7\n", []
    for number, part in enumerate(body, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + part + b"\nendobj\n"
    return out + b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets) + \
        b"trailer\n<</Size 5/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out)


def test_a_slow_or_greedy_file_ends_in_a_code_and_holds_nothing_up(story, temp, monkeypatch):
    real = routes.read_return
    monkeypatch.setattr(routes, "read_return", lambda data, year, **more: real(data, year, timeout=1.0, **more))
    r = story.upload(bomb())
    assert r.status_code == 422 and r.json()["error"]["params"]["reason"] in ("too_slow", "too_much_memory", "damaged")
    monkeypatch.setattr(routes, "read_return", lambda data, year, **more: real(data, year, timeout=0.01, **more))
    r = story.upload(bomb())
    assert (r.status_code, code(r)) == (422, "reader_timeout")
    assert list(temp.iterdir()) == [] and story.get("filed")["revision"] == ""   # and the year is not locked


def test_the_upload_takes_one_pdf_of_20_mb(story, temp):
    big = b"%PDF-1.7" + b"\n" * (20 * 1024 * 1024)
    r = story.upload(big)
    assert (r.status_code, code(r), r.json()["error"]["params"]["limit_mb"]) == (413, "pdf_too_large", 20)
    r = story.upload(big * 2)
    assert (r.status_code, code(r)) == (413, "pdf_too_large")
    # Every other address keeps its small limit.
    for method, path in (("PUT", "filed"), ("PUT", "filed/import"), ("POST", "filed/import/")):
        r = story.client.request(method, f"{story.url}/{path}", content=b"x" * (security.MAX_BODY + 1), headers=WRITE)
        assert (r.status_code, code(r)) == (413, "body_too_large"), path
    url = f"{story.url}/filed/import"
    for kwargs in ({"json": {"path": f"/{SECRET}"}}, {"files": {"other": ("a.pdf", b"%PDF")}}, {"data": {"file": SECRET}},
                   {"files": [("file", ("a.pdf", b"%PDF")), ("file", ("b.pdf", b"%PDF"))]},
                   {"content": b"--x", "headers": {**WRITE, "Content-Type": "multipart/form-data"}},
                   {"content": SECRET.encode(), "headers": {**WRITE, "Content-Type": "multipart/form-data; boundary=x"}}):
        r = story.client.post(url, **{"headers": WRITE, **kwargs})
        assert (r.status_code, code(r)) == (422, "invalid_request") and SECRET not in r.text, kwargs
    assert list(temp.iterdir()) == []
    assert story.client.post(url, files={"file": ("a.pdf", b"%PDF")}).status_code == 403     # not from the page


def test_the_middleware_and_the_route_agree_on_the_address():
    assert security.UPLOAD.fullmatch(routes.router.url_path_for("import_filed", row_id="r_1"))


# ── a killed server ──────────────────────────────────────────────────────────
@pytest.mark.skipif(os.name != "posix", reason="SIGKILL")
def test_a_killed_server_leaves_no_part_of_the_file(tmp_path, temp):
    log = tmp_path / "stderr.txt"
    with log.open("wb") as err:
        process = subprocess.Popen([sys.executable, "-c", CODE, str(tmp_path / "ws")], stdout=subprocess.PIPE, stderr=err,
                                   text=True, encoding="utf-8", env={**os.environ, "TMPDIR": str(temp)})
    try:
        url = next(found for line in process.stdout if (found := re.search(r"http://127\.0\.0\.1:(\d+)/#t=(\S+)", line)))
        port = int(url[1])
        write = {"Origin": f"http://127.0.0.1:{port}", "X-TaxFill": "1"}
        signed_in, opened = _call(port, "POST", "/api/session", {"token": url[2]}, **write)
        write |= {"Cookie": signed_in.getheader("Set-Cookie").split(";")[0], "X-TaxFill-Key": json.loads(opened)["key"]}
        row = json.loads(_call(port, "POST", "/api/returns", {"year": 2025, "kind": "checkup"}, **write)[1])["id"]
        body = (b"--x\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.pdf\"\r\n\r\n" + bomb() +
                b"% PDF-MARK " + b"\n" * 3_000_000 + b"\r\n--x--\r\n")
        head = "".join(f"{k}: {v}\r\n" for k, v in {
            **write, "Host": f"127.0.0.1:{port}", "Content-Type": "multipart/form-data; boundary=x",
            "Content-Length": len(body)}.items())
        with socket.create_connection(("127.0.0.1", port), timeout=30) as half, \
                socket.create_connection(("127.0.0.1", port), timeout=30) as whole:
            start = f"POST /api/returns/{row}/filed/import HTTP/1.1\r\n{head}\r\n".encode()
            half.sendall(start + body[: len(body) // 2])
            whole.sendall(start + body)
            time.sleep(1.0)
            process.kill()
            process.wait(timeout=15)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=15)
        process.stdout.close()
    assert files_with(tmp_path, b"PDF-MARK", b"%PDF-") == [] and list(temp.iterdir()) == []


# ── the lines and the history ────────────────────────────────────────────────
def test_two_windows(story):
    first = story.file(GATE)
    body = {"form": "1040", "filing_status": "single", "lines": typed(GATE), "revision": first["revision"]}
    second = story.ok("PUT", "filed", {**body, "lines": typed({**GATE, "25a": "6,300"})})
    stale = story.send("PUT", "filed", body)
    assert (stale.status_code, code(stale)) == (409, "changed_elsewhere")
    stale = story.send("PUT", "filed/history", {"history": {}, "revision": first["revision"]})
    assert (stale.status_code, code(stale)) == (409, "changed_elsewhere")
    assert story.get("filed") == second
    story.say("us_status", "citizen")
    story.household()
    old = story.get("return-questions")["revision"]
    assert story.answer("blind", True, revision=old).status_code == 200
    stale = story.answer("blind", False, revision=old)
    assert (stale.status_code, code(stale)) == (409, "changed_elsewhere")


def test_wrong_lines_are_all_marked_and_no_value_comes_back(story):
    lines = typed({"1a": "sixty", "24": SSN.replace("-", "")})
    lines["f1040"][SECRET] = {"state": "blank"}
    r = story.send("PUT", "filed", {"form": "1040", "lines": lines, "revision": ""})
    found = r.json()["error"]["params"]["problems"]
    assert r.status_code == 422 and {(p["code"], p["params"]["line"]) for p in found} == {
        ("not_an_amount", "1a"), ("amount_too_large", "24"), ("unknown_line", "?")}
    assert SECRET not in r.text and "4586" not in r.text
    for body in ({"form": SECRET, "lines": {}, "revision": ""}, {"form": "1040", "lines": {SECRET: {}}, "revision": ""},
                 {"form": "1040", "lines": SECRET, "revision": ""}, {"form": "1040", "lines": {}, "revision": "", SECRET: 1},
                 {"form": "1040", "lines": {}, "revision": 5}):
        r = story.send("PUT", "filed", body)
        assert r.status_code == 422 and SECRET not in r.text, body
    r = story.send("PUT", "filed/history", {"history": {"payments": [{"amount": SECRET}], SECRET: 1}, "revision": ""})
    assert code(r) == "invalid_request" and SECRET not in r.text
    assert set(r.json()["error"]["params"]["fields"]) == {
        "body.history.*", "body.history.payments.0.amount", "body.history.payments.0.kind", "body.history.payments.0.paid_on"}


def test_a_payment_date_that_cannot_be_is_marked(story, root):
    """TODAY is December 22, 2026. The tax of 2025 was paid after 2025 and before tomorrow."""
    def sent(day):
        payments = [{"kind": "after_filing", "amount": "10", "paid_on": "2026-05-01"}, {"kind": "after_filing", "amount": "600", "paid_on": day}]
        return story.send("PUT", "filed/history", {"history": {"payments": payments}, "revision": story.get("filed")["revision"]})

    for day in ("2062-04-10", "2026-12-23", "2025-12-31", "9999-12-31", "0001-01-01"):
        r = sent(day)
        assert (r.status_code, r.json()["error"]) == (422, {"code": "invalid_request", "params": {"fields": ["body.history.payments.1.paid_on"]}})
        assert day not in r.text
    assert sent("2026-01-01").status_code == sent("2026-12-22").status_code == 200
    # One that an earlier version kept does no harm. It is named, and counts for no date.
    story.history(filed_on="2026-04-10", payments=[{"kind": "after_filing", "amount": "600", "paid_on": "2026-05-01"}])
    path = next(root.rglob("filed.json"))
    path.write_text(path.read_text(encoding="utf-8").replace("2026-05-01", "9999-12-31"), encoding="utf-8")
    view = story.get("checkup")
    assert {"code": "payment_date_impossible", "params": {"paid_on": "9999-12-31"}} in view["unable"]
    assert "refund_claim_payment" not in {d["code"] for d in view["deadlines"]}
    assert story.send("POST", "checkup/amendment").status_code == 200


def test_the_day_that_a_notice_about_a_disaster_gave(story):
    """After April 15, 2026, and a year at most after the last day of all (IRC 7508A(a)): no day of another kind is stored."""
    def sent(**said):
        return story.send("PUT", "filed/history", {"history": said, "revision": story.get("filed")["revision"]})

    for day in ("2026-04-15", "2028-01-01"):
        r = sent(disaster=True, disaster_until=day)
        assert (r.status_code, r.json()["error"]) == (422, {"code": "invalid_request", "params": {"fields": ["body.history.disaster_until"]}})
    assert sent(disaster="yes").json()["error"]["params"] == {"fields": ["body.history.disaster"]}
    assert sent(disaster=True, disaster_until="2026-11-02").status_code == 200
    said = story.get("filed")["history"]
    assert (said["disaster"], said["disaster_until"], said["abroad"]) == (True, "2026-11-02", None)


def test_the_days_that_the_questions_about_more_time_go_by(tmp_path):
    """IRC 6072(a) and (c), 26 CFR 1.6081-4 and 1.6081-5(a)(5). The page asks for more time when the return was sent after the last
    day the person had for certain, and about living abroad where the two months can be theirs."""
    def days(story):
        found = story.get("filed")
        return found["due"], found["due_abroad"], found["due_abroad_sure"], found["due_extended"]

    citizen = gate(tmp_path / "citizen")
    assert days(citizen) == ("2026-04-15", "2026-06-15", True, "2026-10-15")
    # What was answered before does not move them.
    citizen.history(filed_on="2026-10-01", extended=True, abroad=True, disaster=True, disaster_until="2026-11-02")
    assert days(citizen) == ("2026-04-15", "2026-06-15", True, "2026-10-15")
    # A student, a nonresident for tax. Form 1040-NR without wages: June 15. With wages, or on Form 1040: April 15 is certain.
    student = begin(tmp_path / "student", {k: v for k, v in TWO_NONRESIDENTS.items() if not k.startswith("spouse.")})
    assert days(student) == ("2026-04-15", None, False, "2026-10-15")
    student.file({"24": "300", "25g": "300", "33": "300"}, form="1040-NR", status="married_filing_separately")
    assert days(student) == ("2026-06-15", None, False, "2026-12-15")
    student.file({"1a": "9000", "24": "300", "25g": "300", "33": "300"}, form="1040-NR", status="married_filing_separately")
    assert days(student) == ("2026-04-15", None, False, "2026-10-15")
    # Pub. 54 (12-2025), p. 6: on a joint return one of the two is enough. Here the spouse is the citizen.
    couple = begin(tmp_path / "couple", {**{k: v for k, v in TWO_NONRESIDENTS.items() if not k.startswith("spouse.")},
                                         "spouse.us_status": "citizen"})
    couple.file(GATE, status="married_filing_jointly")
    assert days(couple) == ("2026-04-15", "2026-06-15", True, "2026-10-15")
    couple.file(GATE, status="married_filing_separately")
    assert days(couple) == ("2026-04-15", None, False, "2026-10-15")
    # On H-1B since 2021: a resident by days, so asked as well.
    assert days(begin(tmp_path / "resident", ABROAD))[1] == "2026-06-15"


@pytest.mark.parametrize("form", [[], {}, [[1]], 5, True, {SECRET: 1}])
def test_a_form_that_is_no_word_is_refused(story, form):
    r = story.send("PUT", "filed", {"form": form, "lines": typed(GATE), "revision": ""})
    assert (r.status_code, code(r)) == (422, "unknown_form") and SECRET not in r.text


def test_what_was_typed_about_a_deleted_w2_goes_with_it(story, root):
    kept, gone = (story.document({"1": "68000", "2": "6800", "4": "4216", "6": "986"}, payer=p)["id"] for p in ("One", "Two"))
    share = {"social_security": "100", "medicare": "23"}
    story.history(filed_on="2026-04-10", fica_parts={kept: share, gone: share}, fica_repaid={gone: "77.31"})
    assert story.send("DELETE", f"documents/{gone}").status_code == 204
    said = story.get("filed")["history"]
    assert set(said["fica_parts"]) == {kept} and said["fica_repaid"] == {} and said["filed_on"] == "2026-04-10"
    assert "77.31" not in next(root.rglob("filed.json")).read_text(encoding="utf-8")
    # A page opened before still has it, and what it sends back does not bring it back.
    story.history(fica_parts={kept: share, gone: share}, fica_repaid={gone: "77.31"})
    assert set(story.get("filed")["history"]["fica_parts"]) == {kept}


def test_the_boxes_that_hold_a_count_are_named(root):
    story = gate(root)
    named = story.get("filed")["count_lines"]
    assert named == story.get("checkup")["count_lines"] and set(named["sched_8812"]) >= {"4", "6"}
    for form, lines in named.items():
        fields = {f.line: f for f in federal_pack(form, 2025).fields}
        assert all(fields[line].type == "money" for line in lines), form


def test_a_new_return_has_only_the_questions_of_these_routes(root):
    client = client_for(root, today=lambda: TODAY)
    new = client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers=WRITE).json()["id"]
    for path in ("filed", "checkup", "return-questions"):
        r = client.get(f"/api/returns/{new}/{path}")
        assert r.status_code == 200 if path == "return-questions" else (r.status_code, code(r)) == (422, "kind_not_available")
        assert client.get(f"/api/returns/r_nope/{path}").status_code == 404
    assert client.post(f"/api/returns/{new}/filed/import", files={"file": ("a", b"%PDF")}, headers=WRITE).status_code == 422


def test_a_damaged_file_is_said_and_can_be_deleted(story, root):
    story.file(GATE)
    path = next(root.rglob("filed.json"))
    path.write_text('{"schema": 1, "filed": 5}', encoding="utf-8")
    for r in (story.send("GET", "filed"), story.send("GET", "checkup"), story.send("POST", "checkup/amendment"),
              story.send("PUT", "filed/history", {"history": {}, "revision": ""})):
        assert (r.status_code, code(r)) == (409, "filed_damaged")
    assert story.send("DELETE", "filed").status_code == 204 and story.get("filed")["revision"] == ""
    path.write_text('{"schema": 99}', encoding="utf-8")
    r = story.send("GET", "filed")
    assert (r.status_code, code(r)) == (409, "newer_schema")


@pytest.mark.skipif(os.name != "posix", reason="links need rights on Windows")
@pytest.mark.parametrize("name", ["filed.json", "interview.json", "profile.json", "meta.json", "documents", "documents/entered",
                                  "documents/entered/d_*.json", "drafts"])
def test_a_return_with_a_link_in_place_of_a_file_is_neither_used_nor_deleted(root, tmp_path, name):
    """What the app wrote through a link would survive the deletion, which removes the link alone."""
    story = gate(root)
    path = next(next(root.rglob("filed.json")).parent.glob(name))
    target = tmp_path / "elsewhere"
    path.rename(target)
    path.symlink_to(target)

    def kept():
        return {p: p.read_bytes() for p in (target, *target.rglob("*")) if p.is_file()}

    before = kept()
    for method, address, body in (
        ("GET", "/filed", None), ("DELETE", "/filed", None), ("PUT", "/filed/history", {"history": {}, "revision": ""}),
        ("GET", "/return-questions", None), ("GET", "/checkup", None), ("POST", "/checkup/amendment", None),
        ("GET", "/interview", None), ("GET", "/documents", None), ("DELETE", "", None),
        ("POST", "/documents", {"kind": "W-2", "owner": "taxpayer", "payer": None, "boxes": {}}),
    ):
        r = story.client.request(method, story.url + address, json=body, headers=WRITE)
        assert (r.status_code, code(r)) == (409, "folder_is_link"), (method, address)
    assert kept() == before and path.is_symlink()
    path.unlink()
    target.rename(path)  # put back, everything is there again
    assert story.get("checkup")["computed"] is not None


# ── what stays and what goes ─────────────────────────────────────────────────
def test_nothing_personal_in_answers_logs_or_the_database_and_a_purge_removes_all(root, caplog):
    caplog.set_level(logging.DEBUG)
    story = gate(root)
    story.history(filed_on="2026-04-10", refund_received="4321.09")
    answers = "".join(json.dumps(story.get(p)) for p in ("filed", "return-questions", "checkup"))
    answers += story.send("POST", "checkup/amendment").text
    assert [r["stage"] for r in story.client.get("/api/returns").json()]
    for word in (*NAME.split(), str(root), root.name + "/", SSN):
        assert word not in answers + caplog.text, word
    # No amount, line or name in the interface's own database.
    base = files_with(root, b"6200", b"6,200", b"4321", b"f1040", b"Quillon")
    assert base and not [p for p in base if "sqlite" in p.name]
    assert "6200" not in caplog.text and "4321" not in caplog.text
    assert story.client.delete(story.url, headers=WRITE).status_code == 204
    assert files_with(root, b"6200", b"6800", b"4321", b"Quillon", b"Example Systems", b"25a") == []


# ── official blanks ──────────────────────────────────────────────────────────
def test_blanks_are_downloaded_by_name_only(story, monkeypatch):
    asked, cached, answer = [], set(), {}

    def fetch(pack, *, timeout):
        assert timeout <= 10  # a silent server is given up after half a minute, not after three
        asked.append(pack.form)
        assert pack.source_url.startswith("https://www.irs.gov/")
        if pack.form in answer:
            raise answer[pack.form](f"no answer for {SECRET}")
        cached.add(pack.source_url)

    monkeypatch.setattr(routes, "fetch_pack_blank", fetch)
    monkeypatch.setattr(routes, "cached_blank_path", lambda url, digest: url if url in cached else None)
    post = lambda body: story.client.post("/api/blanks", json=body, headers=WRITE)  # noqa: E731
    assert post({"forms": ["f1040"]}).status_code == 204 and len(asked) == 1
    forms = ["f1040", "sched_1", "sched_2", "sched_3"]
    names = {form: federal_pack(form, 2025).form for form in forms}
    # One form is refused: the others are still asked for.
    answer[names["sched_1"]] = routes.FetchError
    r = post({"forms": forms})
    assert (r.status_code, r.json()["error"]) == (503, {"code": "blank_unavailable", "params": {"forms": ["sched_1"]}})
    # No connection: the first form says so, and nobody waits for the rest. One that is there already is not called missing.
    cached.discard(federal_pack("sched_2", 2025).source_url)
    asked.clear()
    answer[names["sched_1"]] = routes.OfflineFetchError
    r = post({"forms": forms})
    assert (r.status_code, r.json()["error"]["params"]) == (503, {"forms": ["sched_1", "sched_2"]})
    assert asked == [names["f1040"], names["sched_1"]] and SECRET not in r.text
    for body in ({"forms": ["https://evil.example/a.pdf"]}, {"forms": ["../f1040"]}, {"forms": []}, {}):
        r = post(body)
        assert (r.status_code, code(r)) == (422, "invalid_request") and "evil" not in r.text


def test_the_pdfs_of_these_tests_hold_a_name_and_a_number(tmp_path):
    """Otherwise the searches above would prove nothing."""
    text = "".join(str(f.get("/V")) for f in PdfReader(io.BytesIO(filled_pdf(tmp_path, GATE))).get_fields().values())
    assert "Quillon" in text and SSN.replace("-", "") in text.replace("-", "")


def test_the_page_gets_the_statuses_and_adjusted_lines_the_store_takes():
    """The page offers these; every one is accepted, and no other."""
    shown = checkup_view.filed(FiledRecord(revision=""), 2025, DueDays(TODAY, None, False, TODAY))
    assert shown["adjusted_lines"] == list(ADJUSTED_LINES)
    lines = {"1040": "f1040", "1040-NR": "f1040nr"}
    for form, statuses in shown["filing_statuses"].items():
        taken = []
        for status in get_args(FilingStatus):
            with contextlib.suppress(FiledReturnError):
                read_filed({"form": form, "filing_status": status,
                            "lines": {lines[form]: {"1a": {"state": "amount", "amount": "1"}}}}, 2025)
                taken.append(status)
        assert sorted(statuses) == sorted(taken)


def test_the_lines_asked_for_first_follow_the_facts(root):
    """A child is entered, so line 19 comes first. The page asks for these lines before the others."""
    story = Checkup(root)
    story.say("us_status", "citizen")
    story.household()

    def first(form="1040"):
        return {k["line"] for k in story.get("filed")["key_lines"][form] if k["first"]}

    before = first()
    assert "19" not in before and {"1a", "24", "33"} <= before
    story.say("dependents", [{"name": "Maya", "relationship": "child", "born": "2016-04-02", "has_ssn": True}])
    assert first() == before | {"19", "28"} and "19" in first("1040-NR")
    # The answer to a saved return and to a saved history has them too.
    saved = story.file(GATE)
    assert saved["key_lines"] == story.get("filed")["key_lines"] == story.history(filed_on="2026-04-10")["key_lines"]
