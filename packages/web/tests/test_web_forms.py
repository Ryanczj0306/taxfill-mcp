"""The forms over HTTP: what is on them, what was checked, the paper's own questions, the steps, and every refusal. That the
figures and the paper itself are right is core's to test. People and numbers are invented."""
from __future__ import annotations

import json
from contextlib import contextmanager

import pytest
from checkup_client import GATE, SENT, TODAY, W2
from forms_client import Forms, filed_wrong, investing, items, student, working
from web_client import WRITE, client_for, code

from taxfill_core import packet_pdf
from taxfill_core.packet_models import PacketError
from taxfill_core.packet_pdf import page_png
from taxfill_web import packets
from taxfill_web.countries import COUNTRIES

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def printed(monkeypatch):
    """How often a packet was typeset. The blanks must be on this computer."""
    calls, real = [], packet_pdf.typeset

    def counted(packet, personal=None, **kwargs):
        calls.append(packet.goal)
        return real(packet, personal, **kwargs)

    monkeypatch.setattr(packet_pdf, "typeset", counted)
    return calls


def forms(story: Forms, goal: str | None = None) -> dict:
    """GET /forms, or skipped where the official blanks are not cached."""
    response = story.send("GET", f"forms{f'?goal={goal}' if goal else ''}")
    if response.status_code == 422 and code(response) == "blank_needed":
        pytest.skip(f"not cached: {response.json()['error']['params']['forms']}")
    assert response.status_code == 200, response.text
    return response.json()


def cell(view: dict, sheet: str, line: str) -> dict:
    return next(c for c in view["cells"][sheet] if c["line"] == line)


# ── what is on the forms ─────────────────────────────────────────────────────
def test_a_new_return_from_the_figures_to_the_steps(root, printed):
    story = working(root)
    figures = story.get("calculation")
    assert (figures["goal"], figures["computed"]["form"], figures["computed"]["outcome"]) == (
        "file", "1040", {"kind": "refund", "amount": "385.00"})
    assert figures["due"] == {"date": "2026-04-15", "passed": True}
    view = forms(story)
    assert (view["goal"], view["goals"], view["year"], view["revision"]) == ("file", ["file"], 2025, figures["revision"])
    assert view["sheets"] == [{"key": "f1040", "form": "f1040", "copy": 1, "role": "return", "sequence": None, "pages": 2}]
    wages = cell(view, "f1040", "1a")
    (paper,) = view["documents"]
    assert (wages["kind"], wages["value"], wages["page"], wages["state"]) == ("amount", "68000.00", 1, "open")
    assert wages["source"]["kind"] == "document" and wages["source"]["inputs"] == [{"document_id": paper["id"], "box": "1"}]
    assert all(0 < r[name] < 1 for r in wages["rects"] for name in ("left", "top", "width", "height"))
    # Every amount is the calculator's own, line by line.
    lines = {line["line"]: line["amount"] for line in figures["computed"]["forms"]["f1040"]}
    assert {c["line"]: c["value"] for c in view["cells"]["f1040"] if c["kind"] == "amount"} == lines
    assert view["stamp"] == ["not_checked", "question_open", "by_hand_open"] and view["questions_open"] == 2
    assert {"taxpayer.first", "taxpayer.tax_id", "address.zip", "bank.routing"} <= set(view["personal"])
    why = {(b["why"], b["what"]) for b in view["blanks"]["f1040"]}
    assert {("personal", "taxpayer.tax_id"), ("question", "taxpayer.digital_assets")} <= why
    assert [(e["code"], e["at"], e["acknowledged"]) for e in view["by_hand"]] == [
        ("signature", [{"sheet": "f1040", "line": "signature"}], False)]
    assert view["names"] == {"taxpayer": "Quillon Zyzzyva"}

    story.answer_the_paper()
    view = story.check_all()
    assert view["progress"]["checked"] == view["progress"]["items"] > 0 and view["stamp"] == ["by_hand_open"]
    file = story.export(view)
    assert (file.status_code, file.headers["x-taxfill-stamp"]) == (200, "none") and file.content.startswith(b"%PDF")
    after = story.forms()
    assert after["stamp"] == [] and after["revision"] == file.headers["x-taxfill-revision"] != view["revision"]
    assert [entry["acknowledged"] for entry in after["by_hand"]] == [True]
    steps = story.steps("file").json()
    assert steps["stamp"] == [] and [s["code"] for s in steps["sign"]][:2] == ["print_one_side", "sign_by_hand"]
    (due,) = [s["params"] for s in steps["dates"] if s["code"] == "return_due"]
    # December: over, but for a letter that only the person has.
    assert (due["passed"], due["unsure"], [item["why"] for item in due["later"]]) == (False, True, ["form_2350", "disaster"])


@pytest.mark.parametrize("said", [
    {}, {"extended": True}, {"abroad": True}, {"disaster": True, "disaster_until": "2026-07-08"}, {"disaster": True}, {"filed_on": None},
    {"extended": False, "abroad": False, "disaster": False}, {"filed_on": "2026-10-20", "abroad": True, "extended": True}])
def test_the_steps_and_the_checkup_name_the_same_days(root, said):
    """For the refund of an amended return, with everything that was answered about the first one."""
    story = filed_wrong(root, "amend")
    story.history(**{**SENT, "payments": [], "extended": None, "filed_on": "2026-05-20", **said})
    forms(story)
    there = {d["code"]: d for d in story.get("checkup")["deadlines"] if d["code"].startswith("refund_claim")}
    mine = {s["code"]: s["params"] for s in story.steps("amend").json()["dates"]}
    if said.get("filed_on", "") is None:    # the checkup names no day then, the steps that of a return sent in time
        assert not there and mine["refund_claim"]["if_on_time"] and mine["refund_claim"]["date"] == "2029-04-17"
        return
    assert there and mine.keys() == there.keys()
    for claim, day in there.items():
        assert {name: mine[claim][name] for name in ("date", "passed", "unsure", "later")} == {
            name: day[name] for name in ("date", "passed", "unsure", "later")}


def test_what_is_checked_prints_nothing_again(root, printed):
    """Twenty items are twenty clicks. A person must not wait for twenty typesettings."""
    story = investing(root)
    view = forms(story)
    assert len(view["sheets"]) == 8 and printed == ["file"]
    for item in items(view)[:20]:
        response = story.mark(view, [item])
        assert response.status_code == 200, response.text
        assert response.json()["figures"] == view["figures"]
        view = response.json()
        assert cell(view, item["sheet"], item["line"])["state"] == "checked"
    assert view["progress"]["checked"] == 20 and printed == ["file"]
    taken_back = story.mark(view, items(view, "checked")[:1], checked=False).json()
    assert taken_back["progress"]["checked"] == 19 and printed == ["file"]
    # Plain arithmetic follows from its lines, without a click.
    whole = story.check_all()
    assert cell(whole, "f1040", "9")["state"] == "follows" and whole["progress"]["items"] < sum(map(len, whole["cells"].values()))


def test_a_corrected_document_is_seen_on_every_cell_it_reaches(root):
    story = working(root)
    forms(story)
    story.check_all()
    (paper,) = story.get("documents")["documents"]
    story.ok("PUT", f"documents/{paper['id']}", {
        "owner": "taxpayer", "payer": "Example Systems", "boxes": {**W2, "2": "6900"}, "revision": paper["revision"]})
    view = story.forms()
    tax = cell(view, "f1040", "25a")
    assert (tax["state"], tax["before"], tax["value"]) == ("changed", "6800.00", "6900.00")
    assert tax["changes"] == [{"ref": {"document_id": paper["id"], "box": "2"}, "how": "value", "before": "6800.00", "now": "6900.00"}]
    assert view["progress"]["changed"] >= 1 and "not_checked" in view["stamp"]


def test_a_picture_is_of_the_page_that_is_shown(root):
    story = working(root)
    view = forms(story)
    first, again = story.picture(view, "f1040"), story.picture(view, "f1040")
    assert first.headers["content-type"] == "image/png" and first.headers["cache-control"] == "no-store"
    assert first.content.startswith(PNG) and first.content == again.content
    assert int.from_bytes(first.content[16:20], "big") == 1200
    assert int.from_bytes(story.picture(view, "f1040", 2, width=600).content[16:20], "big") == 600
    for sheet, page in (("f1040", 3), ("f1040", 0), ("sched_1", 1), ("..", 1)):
        r = story.picture(view, sheet, page)
        assert r.status_code == 404, (sheet, page)
    assert code(story.picture(view, "f1040", 3)) == code(story.picture(view, "sched_1")) == "sheet_not_found"
    for wrong, name in ({"width": 599}, "width"), ({"width": 5000}, "width"), ({"goal": "all"}, "goal"):
        r = story.picture(view, "f1040", **wrong)
        assert r.status_code == 422 and r.json()["error"]["params"]["fields"] == [f"query.{name}"]
    # A page that loads while an item is confirmed still comes: nothing on it has changed.
    story.mark(view, items(view)[:1])
    assert story.picture(view, "f1040").status_code == 200
    story.reply("digital_assets", False)
    assert code(story.picture(view, "f1040")) == "changed_elsewhere"


def test_a_nonresident_has_the_schedules_and_form_8843(root):
    story = student(root)
    view = forms(story)
    assert [s["key"] for s in view["sheets"]] == ["f1040nr", "sched_a_nr", "sched_oi", "f8843"]
    assert view["sheets"][-1]["role"] == "attachment"
    page = story.answer_the_paper()
    lives = next(q for q in page["questions"] if q["id"] == "tax_residence")
    assert lives["value"] == "CN"  # a code, as every country in this app
    text = {c["value"] for c in story.forms()["cells"]["sched_oi"] if c["kind"] == "text"}
    assert "China" in text  # and the English name on the paper


def test_a_checkup_compares_and_amends(root):
    story = filed_wrong(root)
    view = forms(story)
    assert (view["goal"], view["goals"]) == ("compare", ["compare", "amend"])
    assert "comparison" in view["stamp"] and [s["key"] for s in view["sheets"]] == ["f1040"]
    paid = cell(view, "f1040", "25a")
    assert (paid["value"], paid["filed"]) == ("6800.00", {"as_filed": "6200.00", "difference": "600.00"})
    assert cell(view, "f1040", "1a")["filed"] == {"as_filed": "68000.00", "difference": "0.00"}
    # A sheet that is in both is checked once.
    story.mark(view, [{"sheet": "f1040", "line": "25a"}])
    amended = story.forms("amend")
    assert [s["key"] for s in amended["sheets"]] == ["f1040x", "f1040"] and amended["sheets"][0]["role"] == "amended_return"
    assert cell(amended, "f1040", "25a")["state"] == "checked" and "comparison" not in amended["stamp"]
    assert story.steps("compare").json()["mail"][0]["code"] == "not_for_filing"
    assert [s["code"] for s in story.steps("amend").json()["mail"]] == ["finish_first"]


def test_the_persons_own_words_for_part_two(root):
    story = filed_wrong(root)
    forms(story, "amend")
    story.answer_the_paper("amend")
    draft = story.forms("amend")
    assert draft["explanation"]["own"] is False and "withheld" in draft["explanation"]["text"]
    put = lambda text, view: story.send("PUT", "forms/explanation", {"text": text, "revision": view["revision"]})  # noqa: E731
    own = put("I typed the wrong amount from my Form W-2.", draft).json()
    assert own["explanation"] == {"text": "I typed the wrong amount from my Form W-2.", "own": True} and own["goal"] == "amend"
    assert code(put("again", draft)) == "changed_elsewhere"
    for text, wrong in (("我填错了", "not_printable"), ("My number is 999-88-4586", "looks_like_tax_id"), ("long " * 2000, "too_long")):
        r = put(text, own)
        assert (r.status_code, code(r)) == (422, wrong) and text not in r.text
    assert put(None, own).json()["explanation"] == draft["explanation"]


def test_an_amend_return_has_every_part_of_a_checkup(root):
    story = filed_wrong(root, "amend")
    assert story.get("checkup")["totals"]["difference"] == "600.00"
    assert story.ok("POST", "checkup/amendment")["result"]["bottom_line"] == "600.00"
    view = forms(story)
    assert (view["goal"], view["goals"]) == ("amend", ["amend", "compare"]) and view["sheets"][0]["key"] == "f1040x"
    assert forms(story, "compare")["sheets"][0]["key"] == "f1040"
    assert story.get("return-questions")["questions"]


# ── without figures ──────────────────────────────────────────────────────────
def test_a_return_without_figures_says_why(root):
    story = Forms(root)
    view = story.forms()
    assert view["sheets"] == [] == view["statements"] and view["cells"] == {} and view["stamp"] == []
    assert {"any_w2"} & {p["params"].get("question") for p in view["problems"]} or view["elsewhere"]
    assert {e["place"] for e in view["elsewhere"]} == {"questionnaire"}
    figures = story.get("calculation")
    assert figures["computed"] is None and figures["problems"] == view["problems"] and figures["elsewhere"] == view["elsewhere"]
    assert story.get("paper-questions")["questions"] == []
    for response in (story.export(view, acknowledged=[]), story.steps("file"), story.mark(view, []), story.picture(view, "f1040")):
        assert (response.status_code, code(response)) == (422, "nothing_to_export")
        assert response.json()["error"]["params"]["problems"] == view["problems"]
    assert code(story.reply("digital_assets", False)) == "question_not_available"


def test_an_amended_return_waits_for_the_history(root):
    story = Forms(root, kind="checkup")
    story.say("us_status", "citizen")
    story.household()
    story.document(W2)
    story.finish()
    view = story.forms("amend")
    assert view["sheets"] == [] and "amendment" in {p["kind"] for p in view["problems"]}
    assert "filed_return_not_read" in {p["code"] for p in view["problems"]}
    story.file(GATE)
    view = story.forms("amend")
    assert view["sheets"] == [] and "amended_before_unknown" in {p["code"] for p in view["problems"]}


def test_out_of_scope_is_a_reason_too(root):
    story = working(root)
    story.document({"1": "5000", "7": "1"}, "1099-R", payer="Example Pension")
    view = story.forms()
    assert view["sheets"] == [] and {p["kind"] for p in view["problems"]} == {"out_of_scope"}


# ── kinds, goals and years ───────────────────────────────────────────────────
ROUTES = [
    ("GET", "calculation", None), ("GET", "forms", None), ("GET", "forms/f1040/1?figures=x", None),
    ("PUT", "forms/checked", {"goal": "file", "items": [], "checked": True, "revision": ""}), ("DELETE", "forms/checked", None),
    ("PUT", "forms/explanation", {"text": None, "revision": ""}), ("GET", "paper-questions", None),
    ("PUT", "paper-answers", {"question": "digital_assets", "state": "clear", "revision": ""}),
    ("POST", "export", {"goal": "file", "personal": {}, "acknowledged": [], "revision": ""}),
    ("POST", "filing-steps", {"goal": "file", "foreign": False, "paid_online": False, "deposit": False})]


def test_what_a_kind_does_not_have(root):
    client = client_for(root, today=lambda: TODAY)
    new, checkup, amend = (Forms(root, client, kind) for kind in ("new", "checkup", "amend"))
    refused = {new: ["filed", "checkup"], checkup: ["calculation"], amend: ["calculation"]}
    for story, paths in refused.items():
        for path in paths:
            r = story.send("GET", path)
            assert (r.status_code, code(r)) == (422, "kind_not_available"), path
    for r in (new.send("POST", "checkup/amendment"), new.send("PUT", "forms/explanation", {"text": "x", "revision": ""})):
        assert (r.status_code, code(r)) == (422, "kind_not_available")
    for story, goals in ((new, ("compare", "amend", "estimate")), (checkup, ("file", "estimate")), (amend, ("file", "estimate"))):
        for goal in goals:
            for r in (story.send("GET", f"forms?goal={goal}"), story.send("GET", f"paper-questions?goal={goal}"), story.steps(goal)):
                assert (r.status_code, code(r)) == (422, "goal_not_available"), goal
    assert new.send("GET", "forms?goal=everything").json()["error"]["params"] == {"fields": ["query.goal"]}
    assert new.send("GET", "return-questions").status_code == amend.send("GET", "return-questions").status_code == 200


def test_a_year_nobody_works_out(root):
    client = client_for(root, today=lambda: TODAY)
    made = client.post("/api/returns", json={"year": 2023, "kind": "new"}, headers=WRITE).json()
    for method, path, body in ROUTES:
        if path != "forms/explanation":  # of a checkup alone
            r = client.request(method, f"/api/returns/{made['id']}/{path}", json=body, headers=WRITE)
            assert (r.status_code, code(r)) == (422, "year_not_supported"), path
    years = {y["year"]: y["goal"] for y in client.get("/api/app").json()["years"]}
    assert years[2025] == "file" and years[2023] is None
    r = client.post("/api/returns", json={"year": 2023, "kind": "amend"}, headers=WRITE)
    assert (r.status_code, code(r)) == (422, "year_not_supported")


def test_a_year_that_is_only_estimated(root):
    client = client_for(root, today=lambda: TODAY)
    made = client.post("/api/returns", json={"year": 2026, "kind": "new"}, headers=WRITE).json()
    assert {y["year"]: y["goal"] for y in client.get("/api/app").json()["years"]}[2026] == "estimate"
    r = client.get(f"/api/returns/{made['id']}/forms?goal=file")
    assert (r.status_code, code(r)) == (422, "goal_not_available")


def test_an_unknown_return_and_a_link(root, tmp_path):
    story = working(root)
    for method, path, body in ROUTES:
        r = story.client.request(method, f"/api/returns/r_nobody/{path}", json=body, headers=WRITE)
        assert (r.status_code, code(r)) == (404, "not_found"), path
    folder = next(root.rglob("interview.json")).parent
    (tmp_path / "elsewhere.json").write_text("{}")
    (folder / "review.json").symlink_to(tmp_path / "elsewhere.json")
    for method, path, body in ROUTES:
        r = story.send(method, path, body)
        if path != "forms/explanation":
            assert (r.status_code, code(r)) == (409, "folder_is_link"), path
    assert (tmp_path / "elsewhere.json").read_text() == "{}"


# ── two windows ──────────────────────────────────────────────────────────────
def test_two_windows(root):
    story = working(root)
    here = there = forms(story)
    here = story.mark(here, items(here)[:1]).json()
    old = {"revision": there["revision"]}
    for r in (story.mark(there, items(there)[1:2]), story.export(there), story.reply("digital_assets", False, **old)):
        assert (r.status_code, code(r)) == (409, "changed_elsewhere")
    assert story.forms()["progress"] == here["progress"] and story.client.get("/api/history").json()[0]["events"][0]["code"] != "exported"


def test_what_is_marked_is_what_was_shown(root, monkeypatch):
    """The document is corrected between the reading and the writing of one click."""
    story = working(root)
    view = forms(story)
    real, changed = packets.forms_opened, []

    @contextmanager
    def interrupted(*args, **kwargs):
        if len(changed) == 1:
            changed.append("now")
            monkeypatch.setattr("taxfill_web.routes.forms.forms_opened", real)
            story.document({"1": "1000"}, payer="Second Example")
        elif not changed:
            changed.append("read")
        with real(*args, **kwargs) as ws:
            yield ws

    monkeypatch.setattr("taxfill_web.routes.forms.forms_opened", interrupted)
    r = story.mark(view, items(view)[:1])
    assert (r.status_code, code(r)) == (409, "changed_elsewhere") and changed == ["read", "now"]
    assert story.forms()["progress"]["checked"] == 0


# ── refusals ─────────────────────────────────────────────────────────────────
def test_items_that_cannot_be_checked(root):
    story = working(root)
    view = forms(story)
    for item, shown in (({"sheet": "f1040", "line": "99"}, {"sheet": "f1040", "line": "99"}),
                        ({"sheet": "<b>", "line": "999-88-4586"}, {"sheet": "?", "line": "?"})):
        r = story.mark(view, [items(view)[0], item])
        assert (r.status_code, code(r)) == (422, "cell_not_there") and "999-88" not in r.text
        assert r.json()["error"]["params"] == {**shown, "problems": [{"code": "cell_not_there", "params": shown}]}
    assert story.forms()["progress"]["checked"] == 0  # not even the one that was fine
    r = story.export(view, acknowledged=["schedule_eic"])
    assert (r.status_code, code(r)) == (422, "by_hand_not_there")
    r = story.send("PUT", "forms/checked", {"goal": "file", "items": [{"sheet": 1}], "checked": "yes", "revision": "", "x": 1})
    assert r.status_code == 422 and r.json()["error"]["params"]["fields"] == [
        "body.*", "body.checked", "body.items.0.line", "body.items.0.sheet"]


def test_a_damaged_review_is_said_and_can_be_deleted(root):
    story = working(root)
    forms(story)
    story.check_all()
    (path,) = root.rglob("review.json")
    path.write_text("{", encoding="utf-8")
    for r in (story.send("GET", "forms"), story.send("GET", "calculation"), story.send("GET", "paper-questions"), story.steps("file")):
        assert (r.status_code, code(r)) == (409, "review_damaged")
    assert story.send("DELETE", "forms/checked").status_code == 204 and not path.exists()
    assert story.forms()["progress"]["checked"] == 0
    assert story.send("DELETE", "forms/checked").status_code == 204  # nothing there is fine too


def test_other_damaged_files(root):
    story = filed_wrong(root)
    forms(story)
    (filed,) = root.rglob("filed.json")
    kept = filed.read_bytes()
    filed.write_text("{", encoding="utf-8")
    assert code(story.send("GET", "forms")) == "filed_damaged"
    filed.write_bytes(kept)
    (answers,) = root.rglob("interview.json")
    kept = answers.read_bytes()
    for broken in ("{", json.dumps({**json.loads(kept), "paper_answers": [1]})):
        answers.write_text(broken, encoding="utf-8")
        assert code(story.send("GET", "forms")) == "answers_damaged"
    answers.write_text(json.dumps({**json.loads(kept), "schema": 99}), encoding="utf-8")
    assert code(story.send("GET", "forms")) in ("newer_schema", "answers_damaged")


def test_a_blank_that_is_not_here_is_named_and_never_fetched(root, tmp_path, monkeypatch):
    story = student(root)
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "none"))
    asked = []
    monkeypatch.setattr("taxfill_core.packet_pdf.fetch_pack_blank", lambda *a, **k: asked.append(a))
    r = story.send("GET", "forms")
    assert (r.status_code, code(r)) == (422, "blank_needed") and asked == []
    needed = r.json()["error"]["params"]["forms"]
    assert needed == ["f1040nr", "f8843", "sched_a_nr", "sched_oi"]
    # Each of them can be asked for, though the reader of filed returns knows no Form 8843.
    fetched = []
    monkeypatch.setattr("taxfill_web.routes.filed.fetch_pack_blank", lambda pack, **k: fetched.append(pack.form))
    r = story.client.post("/api/blanks", json={"forms": needed, "year": 2025}, headers=WRITE)
    assert (r.status_code, code(r)) == (503, "blank_unavailable") and len(fetched) == 4
    r = story.client.post("/api/blanks", json={"forms": needed, "year": 1999}, headers=WRITE)
    assert code(r) == "year_not_supported"
    assert story.get("calculation")["computed"] is not None  # the figures need no paper


@pytest.mark.parametrize(("name", "status"), sorted(packets.PAPER_ERRORS.items()))
def test_every_refusal_of_the_paper(root, monkeypatch, name, status):
    story = working(root)

    def refuse(*args, **kwargs):
        raise PacketError(name, form="f1040", line="1a")

    monkeypatch.setattr(packet_pdf, "typeset", refuse)
    r = story.send("GET", "forms")
    assert (r.status_code, code(r)) == (status, name) and r.json()["error"]["params"] == {"form": "f1040", "line": "1a"}


# ── the paper's own questions ────────────────────────────────────────────────
def test_an_answer_for_the_paper(root):
    story = working(root)
    page = story.get("paper-questions")
    asked = {q["id"]: q for q in page["questions"]}
    assert asked["digital_assets"]["state"] == "open" and asked["digital_assets"]["citations"]
    assert asked["presidential_fund"]["optional"] is True
    page = story.reply("digital_assets", True).json()
    assert next(q for q in page["questions"] if q["id"] == "digital_assets")["value"] is True
    page = story.reply("digital_assets", state="by_hand").json()
    assert next(q for q in page["questions"] if q["id"] == "digital_assets")["state"] == "by_hand"
    page = story.reply("digital_assets", state="clear").json()
    assert next(q for q in page["questions"] if q["id"] == "digital_assets")["state"] == "open"
    for question, value, wrong in (("digital_assets", "yes", "invalid_request"), ("tax_residence", "CN", "question_not_available"),
                                   ("nothing", 1, "question_not_available")):
        r = story.reply(question, value)
        assert (r.status_code, code(r)) == (422, wrong)
    assert code(story.reply("main_home_in_us", True, person="spouse")) == "question_not_available"


def test_countries_are_codes_on_the_way_in_and_out(root):
    story = student(root)
    for value in ("US", "China", "XX", 5, None, ["CN"]):
        r = story.reply("tax_residence", value)
        assert (r.status_code, code(r)) == (422, "invalid_request"), value
    page = story.reply("other_citizenships", [{"country": "CN"}, {"country": "FR"}]).json()
    said = {q["id"]: q for q in page["questions"]}
    assert said["other_citizenships"]["value"] == [{"country": "CN"}, {"country": "FR"}]
    assert said["other_citizenships"]["params"]["country"] == "BR"
    refused = [c for c in COUNTRIES if story.reply("tax_residence", c).status_code != 200]
    assert refused == ["US"]


# ── the engine's numbers are not the page's ──────────────────────────────────
def test_the_server_sends_what_core_drew(root):
    """The picture comes from the sheet that the checks were run on."""
    story = working(root)
    view = forms(story)
    (made,) = story.client.app.state.packets._kept.values()
    assert story.picture(view, "f1040", width=600).content == page_png(made.typeset, "f1040", 1, width=600)


def test_no_more_than_four_packets_are_kept(root):
    client = client_for(root, today=lambda: TODAY)
    kept = client.app.state.packets._kept
    stories = [working(root, client, boxes={"1": f"{n}0000", "2": "1000"}) for n in range(4, 9)]
    for story in stories:
        forms(story)
    assert len(kept) == packets.MOST_KEPT and all(made.typeset for made in kept.values())
    assert stories[0].id not in {key[0] for key in kept}
    story = stories[-1]
    story.reply("digital_assets", False)
    story.forms()
    assert [key[0] for key in kept].count(story.id) == 1  # the one before it has gone
    assert client.delete(story.url, headers=WRITE).status_code == 204
    assert story.id not in {key[0] for key in kept}

