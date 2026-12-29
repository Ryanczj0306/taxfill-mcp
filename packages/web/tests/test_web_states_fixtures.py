"""What the route of the states really answers, for the page's tests.

``frontend/tests/states-routes.fixture.json`` holds one answer for each story. Here each is asked for again and compared. After a
change, write them again and run ``npx vitest run``:

    python packages/web/tests/test_web_states_fixtures.py --write
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest
from forms_client import SECRETS, Forms
from test_web_forms_fixtures import answer as told
from test_web_states import CALIFORNIA, NEW_YORK, living, say
from web_client import WRITE

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "states-routes.fixture.json"
CA_BOXES, NY_BOXES = {"17": "2900"}, {"17": "3000", "19": "1900", "20": "NYC"}


def _said(story: Forms, state: str, **answers) -> dict:
    for question, value in answers.items():
        assert say(story, state, question, value).status_code == 200, question
    return story.get("states")


def california_open(root: Path) -> dict:
    return living(root, "CA", CA_BOXES).get("states")


def california(root: Path) -> dict:
    return _said(living(root, "CA", CA_BOXES), "CA", **CALIFORNIA)


def california_with_everything(root: Path) -> dict:
    """Interest on Treasury bonds, dividends, use tax and tax paid ahead, over the line of the credit phaseout."""
    story = living(root, "CA", {"1": "290000", "2": "60000", "3": "176100", "4": "10918.20", "5": "290000", "6": "5015",
                                "16": "290000", "17": "9000"})
    story.document({"1": "900", "3": "400"}, "1099-INT", payer="Example Bank")
    story.document({"1a": "2600", "1b": "2000"}, "1099-DIV", payer="Example Fund")
    story.finish()
    return _said(story, "CA", **{**CALIFORNIA, "us_dividends": "300", "use_tax": "40", "paid_ahead": "1000"})


def california_ticked(root: Path) -> dict:
    return _said(living(root, "CA", CA_BOXES), "CA", **{**CALIFORNIA, "state_items": ["health_savings", "stock_options"]})


def new_york_city(root: Path) -> dict:
    return _said(living(root, "NY", NY_BOXES), "NY", **NEW_YORK)


def new_york_yonkers(root: Path) -> dict:
    return _said(living(root, "NY", {"17": "3000", "19": "300", "20": "YONKERS"}), "NY", **{
        **{k: v for k, v in NEW_YORK.items() if k != "yonkers_work"}, "city": "yonkers", "retirement_414h": "2000", "college_savings": "7000", "use_tax": "25", "paid_ahead": "100"})


def another_state(root: Path) -> dict:
    return living(root, "NJ", CA_BOXES).get("states")


def two_states(root: Path) -> dict:
    return living(root, "CA", CA_BOXES, worked="NY").get("states")


def nothing_yet(root: Path) -> dict:
    return Forms(root).get("states")


STORIES = (california_open, california, california_with_everything, california_ticked, new_york_city, new_york_yonkers, another_state,
           two_states, nothing_yet)


@pytest.mark.parametrize("story", STORIES, ids=lambda s: s.__name__)
def test_the_pages_fixture_is_what_the_route_answers(story, tmp_path):
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(saved) == {s.__name__ for s in STORIES}
    assert told(story, tmp_path) == saved[story.__name__], "write the fixtures again (see the top of this file)"


def test_the_fixtures_show_what_their_names_say():
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    text = FIXTURE.read_text(encoding="utf-8")
    assert not [secret for secret in SECRETS if secret in text] and WRITE["Origin"] not in text
    saved = {name: view["states"][0]["result"] if view["states"] else None for name, view in json.loads(text).items()}
    assert {n for n, r in saved.items() if r and r["computed"]} == {
        "california", "california_with_everything", "new_york_city", "new_york_yonkers"}
    assert {p["kind"] for p in saved["california_open"]["problems"]} == {"missing"}
    assert {p["code"] for p in saved["california_ticked"]["problems"]} == {"state_item_not_covered"}
    assert {p["code"] for p in saved["another_state"]["problems"]} == {"state_not_covered"}


if __name__ == "__main__" and "--write" in sys.argv:
    out = []
    for story in STORIES:
        with tempfile.TemporaryDirectory() as folder:
            out.append(f"{json.dumps(story.__name__)}: {json.dumps(told(story, Path(folder)), ensure_ascii=False)}")
    FIXTURE.write_text("{\n" + ",\n".join(out) + "\n}\n", encoding="utf-8")
