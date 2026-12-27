"""The checkup of a sent return on which a stepparent alone used a stepchild whom one parent released to the other by Form 8332.
Head of household and the earned income credit stay open to the stepparent, but every parent comes first (IRC 152(c)(4); Instructions
for Form 1040 (2025), p. 21). All people are invented."""
from __future__ import annotations

import pytest
from checkup_client import Checkup

STEPCHILD = {"name": "Robin Example", "relationship": "stepchild", "born": "2015-02-03", "has_ssn": True, "us_status": "us"}
RELEASED = {"lived_with_you": True, "can_be_claimed": False, "released_to_other_parent": True, "paid_home_cost": True, "ssn_valid_for_work": True,
            "lived_with_you_in_us": True, "credits_disallowed_before": False, "unlisted_child": False}
# As head of household, 20,000 of wages: 20,000 - 23,625 < 0, no tax, and the largest earned income credit with one child.
AS_SENT = {**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), "20,000"), **dict.fromkeys(("12e", "14"), "23,625"),
           **dict.fromkeys(("27a", "32", "33", "34", "35a"), "4,328")}


@pytest.fixture
def story(tmp_path):
    story = Checkup(tmp_path / "ws")
    story.say("us_status", "citizen")
    story.household(dependents=[STEPCHILD])
    story.document({"1": "20000", "2": "0"})
    story.file(AS_SENT, status="head_of_household")
    return story


def _asked(story):
    return next((q for q in story.get("return-questions")["questions"] if q["id"] == "who_comes_first"), None)


def test_no_figure_before_it_is_said_who_comes_first(story):
    page = story.settle(**RELEASED, who_comes_first=None)
    question = _asked(story)
    assert (question["person"], question["variant"], question["needed"], question["state"]) == ("dependent_1", "not_a_parent", True, "open")
    assert question["options"] == ["other_parent_first", "relative_first", "neither"]
    assert next(q for q in page["questions"] if q["id"] == "released_to_other_parent")["variant"] == "not_a_parent"
    assert story.get("checkup")["computed"] is None


@pytest.mark.parametrize("first, outcome, lines", [
    ("neither", {"kind": "refund", "amount": "4328.00"}, set()),
    # 20,000 - 15,750 = 4,250: 428 of tax, and no earned income credit without a child above 19,104.
    ("other_parent_first", {"kind": "owed", "amount": "428.00"}, {"12e", "16", "27a"}),
    ("relative_first", {"kind": "owed", "amount": "428.00"}, {"12e", "16", "27a"}),
])
def test_the_checkup_holds_the_sent_return_against_the_answer(story, first, outcome, lines):
    story.finish(**RELEASED, who_comes_first=first)
    view = story.get("checkup")
    assert (view["problems"], view["totals"]["recomputed"]["outcome"]) == ([], outcome)
    assert lines <= {d["line"] for d in view["line_diffs"]} and bool(view["line_diffs"]) == bool(lines)
    assert view["summary"]["income_tax"] == ("differences_found" if lines else "none_found")


def test_a_parent_is_not_asked_and_an_own_child_keeps_the_words(story):
    story.say("dependents", [{**STEPCHILD, "relationship": "child"}])
    story.finish(**RELEASED)
    page = story.get("return-questions")
    assert _asked(story) is None
    assert next(q for q in page["questions"] if q["id"] == "released_to_other_parent").get("variant") is None
    assert story.get("checkup")["totals"]["recomputed"]["outcome"] == {"kind": "refund", "amount": "4328.00"}
