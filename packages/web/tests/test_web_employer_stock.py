"""Shares from an employer over HTTP: the questions about one sale, and what the checkup says of a return that was sent with the
broker's cost. All data is invented."""
from __future__ import annotations

from checkup_client import Checkup

SALE = {"1a": "100 sh Example Systems", "1b": "03/14/2025", "1c": "06/03/2025", "1d": "11900", "1e": "0", "2_short_term": True, "5": True}
# 68,000 of wages, 12,000 of them in 100 shares of 120, and 11,900 of gain with a cost of 0: 79,900 - 15,750 = 64,150, tax 9,033
# (row of 64,150: 5,578.50 + 22% x (64,175 - 48,475) = 9,032.50, rounded up).
SENT = {"1a": "68,000", "1z": "68,000", "7a": "11,900", "9": "79,900", "11a": "79,900", "11b": "79,900", "12e": "15,750", "14": "15,750",
        "15": "64,150", "16": "9,033", "18": "9,033", "22": "9,033", "24": "9,033", "25a": "6,800", "25d": "6,800", "33": "6,800",
        "37": "2,233"}


def started(root) -> tuple[Checkup, str]:
    story = Checkup(root)
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "68000", "2": "6800"})
    sale = story.document(SALE, kind="1099-B", payer="Example Broker")
    return story, sale["id"]


def test_the_cost_left_at_zero_is_found_and_explained(tmp_path):
    story, sale = started(tmp_path)
    story.file(SENT)
    page = story.settle(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", taxed_as_pay=None)
    asked = {q["id"]: q for q in page["questions"] if q["person"] == sale}
    assert asked["adjusted_cost"]["value"] == "12000.00" and asked["taxed_as_pay"]["state"] == "open"
    before = story.get("checkup")
    assert before["computed"] is None and before["line_diffs"] == []  # nothing is claimed while a question of the sale is open

    assert story.answer("taxed_as_pay", "12000", person=sale).status_code == 200
    page = story.get("return-questions")
    others = next(q for q in page["questions"] if q["id"] == "replacement_shares")
    assert (others["control"], others["person"], others["state"]) == ("number", sale, "open")
    assert story.answer("replacement_shares", "-1", person=sale).status_code == 422
    saved = story.answer("replacement_shares", "0", person=sale).json()
    assert next(q for q in saved["questions"] if q["id"] == "replacement_shares")["value"] == "0"
    story.settle()

    view = story.get("checkup")
    causes = [(d["form"], d["line"], r["params"]) for d in view["line_diffs"] for r in d["reasons"] if r["code"] == "share_cost_as_printed"]
    assert causes == [("f1040", "7a", {"documents": [sale], "printed": "0.00", "cost": "12000.00", "pay": "12000.00"})]
    # 68,000 - 100 - 15,750 = 52,150: 5,578.50 + 22% x (52,175 - 48,475) = 6,392.50, rounded up; 9,033 - 6,393 = 2,640.
    assert view["totals"]["difference"] == "2640.00"
    notes = {n["code"]: n["params"] for n in view["computed"]["notes"]}
    assert notes["share_cost"]["cost"] == "12000.00" and notes["share_loss_rests_on_answer"]["amount"] == "100.00"


def test_who_sold_no_such_shares_is_asked_nothing_more(tmp_path):
    story, sale = started(tmp_path)
    page = story.settle()
    assert next(q for q in page["questions"] if q["id"] == "sold_employer_stock")["value"] is False
    assert not [q for q in page["questions"] if q["person"] == sale]
