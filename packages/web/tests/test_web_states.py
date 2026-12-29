"""The returns of the states over HTTP, the way the page does it. All people and numbers are invented."""
import io

import pytest
from forms_client import Forms
from pypdf import PdfReader
from web_client import WRITE

from taxfill_core.packet_pdf import DRAFT_STAMP


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


def living(root, state, boxes, *, worked=None):
    story = Forms(root)
    story.say("us_status", "citizen")
    story.household()
    whole = {"start": "2025-01-01", "end": "2025-12-31"}
    story.say("state_periods", {"lived": [{"state": state, **whole}], "worked": [{"state": worked or state, **whole}]})
    story.document({"1": "68000", "2": "6800", "15_state": state, "16": "68000", **boxes})
    story.finish()
    return story


def say(story, state, question, value, revision=None):
    return story.send("PUT", "state-answers", {"state": state, "question": question, "value": value,
                                               "revision": story.get("states")["revision"] if revision is None else revision})


def answer(story, state, **said):
    for question, value in said.items():
        response = say(story, state, question, value)
        assert response.status_code == 200, (question, response.text)
    return story.get("states")["states"][0]["result"]


CALIFORNIA = {"health_coverage": True, "use_tax": "0", "paid_ahead": "0", "state_items": []}
NEW_YORK = {"city": "nyc", "yonkers_work": False, "retirement_414h": "0", "college_savings": "0", "use_tax": "0", "paid_ahead": "0", "state_items": []}


def test_california_from_the_first_question_to_the_figure(root):
    story = living(root, "CA", {"17": "2900"})
    first = story.get("states")
    entry = first["states"][0]
    assert (first["year"], first["residence_known"], first["due"]["date"]) == (2025, True, "2026-04-15")
    assert (entry["state"], entry["role"], entry["result"]["form"], entry["result"]["computed"]) == ("CA", "resident", "form540", None)
    assert [q["id"] for q in entry["result"]["questions"]] == ["health_coverage", "use_tax", "paid_ahead", "state_items"]
    before = story.get("calculation")["revision"]
    done = answer(story, "CA", **CALIFORNIA)
    # 68,000 - 5,706 = 62,294: 2,368 by the table, less 153, less 2,900 withheld (test_compute_states.py)
    assert done["computed"]["outcome"] == {"kind": "refund", "amount": "685.00"} and done["problems"] == []
    line_31 = next(e for e in done["computed"]["forms"]["form540"] if e["line"] == "31")
    assert line_31["amount"] == "2368.00" and line_31["source"]["citations"][0]["url"].startswith("https://www.ftb.ca.gov/")
    # An answer about the state changes nothing on the federal forms.
    assert story.get("calculation")["revision"] == before


def test_new_york_city(root):
    story = living(root, "NY", {"17": "3000", "19": "1900", "20": "NYC"})
    done = answer(story, "NY", **NEW_YORK)
    # State 3,137 (test_compute_states.py). City, row at 60,025: 1,813 + 3.876% x 10,025 = 2,201.57: 5,339.
    # Paid 3,000 + 1,900 + 63 + 130 (21 + 0.228% x 48,000 = 130.44) = 5,093: 246 owed.
    assert done["computed"]["outcome"] == {"kind": "owed", "amount": "246.00"}
    assert {n["code"] for n in done["computed"]["notes"]} == {"state_it2_needed", "state_quarters_by_hand"}


def test_what_is_refused(root):
    story = living(root, "CA", {"17": "2900"})
    revision = story.get("states")["revision"]
    assert say(story, "CA", "use_tax", "5").status_code == 200
    for state, question, value, rev, status, code in (
            ("CA", "use_tax", "6", revision or "x", 409, "changed_elsewhere"), ("CA", "city", "nyc", None, 422, "question_not_available"),
            ("NY", "city", "nyc", None, 422, "question_not_available"), ("CA", "use_tax", "a lot", None, 422, "answer_not_readable"),
            ("CA", "use_tax", {"a": 1}, None, 422, "answer_not_readable")):
        response = say(story, state, question, value, rev)
        assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    response = story.send("GET", "states/CA/draft")
    assert (response.status_code, response.json()["error"]["code"]) == (422, "nothing_to_export")
    assert story.send("GET", "states/XX/draft").status_code == 422


def test_nothing_before_the_states_and_the_federal_figures(root):
    story = Forms(root)
    assert story.get("states") | {"documents": {}} == {
        "revision": "", "year": 2025, "residence_known": False, "due": {"date": "2026-04-15", "passed": True}, "documents": {}, "states": []}
    whole = {"start": "2025-01-01", "end": "2025-12-31"}
    story.say("state_periods", {"lived": [{"state": "CA", **whole}], "worked": [{"state": "CA", **whole}]})
    assert [p["code"] for p in story.get("states")["states"][0]["result"]["problems"]] == ["state_federal_first"]


def test_a_checkup_has_no_state_page(root):
    story = Forms(root, kind="checkup")
    response = story.send("GET", "states")
    assert (response.status_code, response.json()["error"]["code"]) == (422, "kind_not_available")


def test_a_damaged_file_is_said(root):
    story = living(root, "CA", {"17": "2900"})
    assert say(story, "CA", "use_tax", "5").status_code == 200
    next(root.rglob("states.json")).write_text("{")
    response = story.send("GET", "states")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "answers_damaged")


@pytest.mark.parametrize("state,boxes,said,pages", [("CA", {"17": "2900"}, CALIFORNIA, 6), ("NY", {"17": "3000", "19": "1900", "20": "NYC"}, NEW_YORK, 4)])
def test_the_draft(root, state, boxes, said, pages):
    story = living(root, state, boxes)
    answer(story, state, **said)
    response = story.send("GET", f"states/{state}/draft")
    if response.status_code == 422:
        pytest.skip(f"not cached: {response.json()['error']['params']['forms']}")
    assert response.headers["content-type"] == "application/pdf"
    texts = [page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages]
    assert len(texts) == pages and all(DRAFT_STAMP in text for text in texts)
    assert not any("Zyzzyva" in text for text in texts)


def test_blanks_of_a_state(root, monkeypatch, tmp_path):
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "none"))
    fetched = []
    monkeypatch.setattr("taxfill_web.routes.filed.fetch_pack_blank", lambda pack, **k: fetched.append(pack.source_url))
    story = living(root, "CA", {"17": "2900"})
    answer(story, "CA", **CALIFORNIA)
    response = story.send("GET", "states/CA/draft")
    assert response.json()["error"] == {"code": "blank_needed", "params": {"forms": ["form540"]}}

    def post(**body):
        return story.client.post("/api/blanks", json=body, headers=WRITE)
    assert post(forms=["form540"], year=2025, state="CA").status_code == 503  # the stand-in brought nothing
    assert fetched == ["https://www.ftb.ca.gov/forms/2025/2025-540.pdf"]
    for body in ({"forms": ["it201"], "state": "CA"}, {"forms": ["form540"]}, {"forms": ["form540"], "state": "TX"}, {"forms": ["form540"], "state": "../ca"}):
        assert post(year=2025, **body).status_code == 422
