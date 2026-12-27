"""Shares from an employer over HTTP: the questions about one sale, and what the checkup says of a return that was sent with the
broker's cost. All data is invented."""
from __future__ import annotations

from checkup_client import SENT as HISTORY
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
    page = story.settle(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", taxed_as_pay=None, replacement_shares=None)
    asked = {q["id"]: q for q in page["questions"] if q["person"] == sale}
    assert asked["adjusted_cost"]["value"] == "12000.00" and asked["taxed_as_pay"]["state"] == "open"
    before = story.get("checkup")
    assert before["computed"] is None and before["line_diffs"] == []  # nothing is claimed while a question of the sale is open

    assert story.answer("taxed_as_pay", "12000", person=sale).status_code == 200
    page = story.get("return-questions")
    others = next(q for q in page["questions"] if q["id"] == "replacement_shares")
    assert (others["control"], others["person"], others["state"]) == ("number", sale, "open")
    assert "first" in others and "last" in others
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
    # TaxFill has the reason for Part II, and the steps do not ask for one.
    story.history(**HISTORY)
    draft = story.ok("POST", "checkup/amendment")
    assert draft["result"] is not None and draft["explained"] is True


def test_who_sold_no_such_shares_is_asked_nothing_more(tmp_path):
    story, sale = started(tmp_path)
    page = story.settle()
    assert next(q for q in page["questions"] if q["id"] == "sold_employer_stock")["value"] is False
    assert not [q for q in page["questions"] if q["person"] == sale]


def test_two_sales_of_one_broker_each_say_which_one_they_are(tmp_path):
    story, first = started(tmp_path)
    second = story.document({**SALE, "1a": "40  sh Example Systems", "1c": "VARIOUS"}, kind="1099-B", payer="Example Broker")["id"]
    story.settle(sold_employer_stock=True, share_source=None)
    named = {d["id"]: d.get("sale") for d in story.get("checkup")["documents"]}
    assert named[first] == {"what": "100 sh Example Systems", "came": "2025-03-14", "gone": "2025-06-03", "price": "11900.00"}
    assert named[second] == {"what": "40 sh Example Systems", "came": "2025-03-14", "gone": None, "price": "11900.00"}
    assert [sale for id_, sale in named.items() if id_ not in (first, second)] == [None]


def test_a_question_about_a_sale_names_its_days_the_year_and_the_amount(tmp_path):
    story, first = started(tmp_path)
    later = {**SALE, "1b": "02/14/2025", "1c": "06/20/2025"}
    second = story.document(later, kind="1099-B", payer="Example Broker")["id"]
    said = dict(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", replacement_shares="50", replacement_in_ira=False)
    page = story.settle(**said, taxed_as_pay=None, replacement_counted=None)
    asked = {(q["person"], q["id"]): q for q in page["questions"]}
    around = asked[first, "replacement_shares"]
    assert (around["first"], around["last"], around["documents"]) == ("2025-05-04", "2025-07-03", [first])
    counted = asked[second, "replacement_counted"]
    assert (counted["first"], counted["documents"], counted["state"]) == ("2025-05-21", [second, first], "open")

    page = story.settle(**said, taxed_as_pay=None, replacement_counted="50")
    pay = next(q for q in page["questions"] if (q["person"], q["id"]) == (first, "taxed_as_pay"))
    assert (pay["year"], pay["amount"], pay["variant"]) == (2025, "12000.00", "with_amount")


def test_what_a_paper_can_settle_leads_back_to_its_answer(tmp_path):
    story, sale = started(tmp_path)
    page = story.settle(sold_employer_stock=True, share_source="rsu", adjusted_cost="0")
    [found] = [p for p in story.get("checkup")["problems"] if p["code"] == "share_cost_not_shown"]
    assert found["kind"] == "missing" and found["because"][0] == {"place": "questions", "person": sale, "question": "adjusted_cost"}
    assert page["questions"]


def test_zero_is_no_answer_about_a_split(tmp_path):
    story, sale = started(tmp_path)
    said = dict(sold_employer_stock=True, share_source="rsu", share_value="120", share_split=None, adjusted_cost=None)
    story.settle(**said)
    assert story.answer("adjusted_cost", person=sale, state="unknown").status_code == 200
    story.settle(**said)
    refused = story.answer("share_split", "0", person=sale)
    assert refused.status_code == 422
