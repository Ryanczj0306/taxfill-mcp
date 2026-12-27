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
    assert (others["control"], others["person"], others["state"]) == ("lots", sale, "open")
    assert "first" in others and "last" in others
    for refused in ("0", [{"day": "2025-05-20", "shares": "0"}], [{"day": "05/20/2025", "shares": "4"}], [{"day": "2025-05-20"}]):
        assert story.answer("replacement_shares", refused, person=sale).status_code == 422
    saved = story.answer("replacement_shares", [], person=sale).json()
    assert next(q for q in saved["questions"] if q["id"] == "replacement_shares")["value"] == []
    story.settle()

    view = story.get("checkup")
    causes = [(d["form"], d["line"], r["params"]) for d in view["line_diffs"] for r in d["reasons"] if r["code"] == "share_cost_as_printed"]
    assert causes == [("f1040", "7a", {"documents": [sale], "printed": "0.00", "cost": "12000.00", "pay": "12000.00", "added": "0.00"})]
    # 68,000 - 100 - 15,750 = 52,150: 5,578.50 + 22% x (52,175 - 48,475) = 6,392.50, rounded up; 9,033 - 6,393 = 2,640.
    assert view["totals"]["difference"] == "2640.00"
    notes = {n["code"]: n["params"] for n in view["computed"]["notes"]}
    assert notes["share_cost"]["cost"] == "12000.00" and notes["share_loss_rests_on_answer"]["amount"] == "100.00"
    # TaxFill has the reason for Part II, and the steps do not ask for one.
    story.history(**HISTORY)
    draft = story.ok("POST", "checkup/amendment")
    assert draft["result"] is not None and draft["explained"] is True
    assert draft["papers"] == ["W-2"]  # its pay is what the cost was missing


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
    said = dict(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", replacement_shares=[{"day": "2025-06-10", "shares": "50"}],
                replacement_in_ira=False)
    page = story.settle(**said, taxed_as_pay=None)
    asked = {(q["person"], q["id"]): q for q in page["questions"]}
    around = asked[first, "replacement_shares"]
    assert (around["first"], around["last"], around["documents"]) == ("2025-05-04", "2025-07-03", [first])
    assert around["on_papers"] == []
    assert (asked[second, "replacement_shares"]["first"], asked[second, "replacement_shares"]["documents"]) == ("2025-05-21", [second])
    pay = asked[first, "taxed_as_pay"]
    assert (pay["year"], pay["amount"], pay["variant"]) == (2025, "12000.00", "with_amount")


def test_a_split_is_asked_about_once_and_its_day_after_a_yes(tmp_path):
    story, first = started(tmp_path)
    said = dict(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", taxed_as_pay="12000",
                replacement_shares=[{"day": "2025-06-10", "shares": "50"}], replacement_in_ira=False)
    asked = {q["id"]: q for q in story.settle(**said, split_in_the_year=None)["questions"] if q["person"] == first}
    split = asked["split_in_the_year"]
    assert (split["control"], split["first"], split["last"]) == ("yes_no", "2025-05-04", "2025-07-03") and "split_day" not in asked
    asked = {q["id"]: q for q in story.settle(**said, split_in_the_year=True, split_day=None)["questions"] if q["person"] == first}
    assert (asked["split_day"]["control"], asked["split_day"]["first"]) == ("date", "2025-05-04")
    page = story.settle(**said, split_in_the_year=True, split_day="2025-06-05")
    assert "split_around_loss_not_covered" in {p["code"] for p in page["problems"]}


def test_new_shares_of_january_are_asked_about_a_loss_of_the_year_before(tmp_path):
    story, first = started(tmp_path)
    second = story.document({**SALE, "1b": "08/14/2024", "1c": "01/16/2025"}, kind="1099-B", payer="Example Broker")["id"]
    said = dict(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", taxed_as_pay="12000", replacement_in_ira=False,
                replacement_shares=None, taken_last_year=None)
    story.settle(**said)
    assert story.answer("replacement_shares", [], person=first).status_code == 200
    assert story.answer("replacement_shares", [{"day": "2025-01-15", "shares": "50"}], person=second).status_code == 200
    page = story.settle(**said)
    [asked] = [q for q in page["questions"] if q["id"] == "taken_last_year"]
    assert (asked["control"], asked["state"], asked["person"], asked["first"], asked["last"]) == ("lots", "open", second, "2024-12-17", "2025-01-30")
    assert story.answer("taken_last_year", [{"day": "2025-01-15", "shares": "50"}], person=second).status_code == 200
    assert "taken_last_year" not in {p["params"].get("question") for p in story.settle(**said)["problems"]}


def test_new_shares_on_a_paper_stand_beside_the_question(tmp_path):
    """The lot of May 20 was sold in September. Whoever is asked for other shares sees that it is counted."""
    story, first = started(tmp_path)
    story.document({**SALE, "1a": "40 sh Example Systems", "1b": "05/20/2025", "1c": "09/20/2025", "1d": "6000"}, kind="1099-B", payer="Example Broker")
    page = story.settle(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", replacement_shares=None, taxed_as_pay="0")
    around = next(q for q in page["questions"] if (q["person"], q["id"]) == (first, "replacement_shares"))
    assert around["on_papers"] == [{"day": "2025-05-20", "shares": "40"}]


def test_with_a_pay_stub_nobody_is_asked_about_a_form_w2_that_has_not_come(tmp_path):
    story = Checkup(tmp_path, kind="new", year=2026)
    story.say("us_status", "citizen")
    story.household(extension=None)
    story.document({"pay_date": "12/18/2026", "gross_ytd": "68000", "federal_withholding_ytd": "6800"}, kind="paystub")
    sale = story.document({**SALE, "1b": "03/13/2026", "1c": "06/03/2026"}, kind="1099-B", payer="Example Broker")["id"]
    page = story.settle(sold_employer_stock=True, share_source="rsu", adjusted_cost="12000", taxed_as_pay=None, replacement_shares=[],
                        job_goes_on=True, pay_frequency="semimonthly", citizen_or_work_authorized=True)
    pay = next(q for q in page["questions"] if (q["person"], q["id"]) == (sale, "taxed_as_pay"))
    assert pay["variant"] == "paystub_with_amount" and pay["amount"] == "12000.00"
    saved = story.answer("taxed_as_pay", "0", person=sale).json()
    [left] = [p for p in saved["problems"] if p["code"] == "share_pay_not_on_w2"]
    assert left["params"]["paystub"] is True and left["params"]["amount"] == "12000.00"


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


def test_two_names_that_begin_alike_are_asked_about(tmp_path):
    """Bought shares of one company at a loss, and shares of another one from the employer. The question has both names as printed."""
    story, first = started(tmp_path)
    bought = {"1a": "50 sh Example Systematic Trading Co", "1b": "02/03/2025", "1c": "04/01/2025", "1d": "4000", "1e": "5000", "2_short_term": True, "12": True}
    second = story.document(bought, kind="1099-B", payer="Example Broker")["id"]
    said = dict(sold_employer_stock=True, adjusted_cost="12000", taxed_as_pay="12000", replacement_shares=[], share_source="rsu")
    story.settle(**{**said, "share_source": None})
    assert story.answer("share_source", "rsu", person=first).status_code == 200
    assert story.answer("share_source", "own_money", person=second).status_code == 200
    page = story.settle(**said, same_company=None)
    [asked] = [q for q in page["questions"] if q["id"] == "same_company"]
    assert (asked["control"], asked["state"], sorted(asked["companies"])) == ("yes_no", "open", ["Example Systematic Trading Co", "Example Systems"])
    assert asked["person"] in (first, second)
    assert story.answer("same_company", False, person=asked["person"]).status_code == 200
    story.settle(**said)
    done = story.get("checkup")["computed"]
    notes = {n["code"]: n["params"] for n in done["notes"]}
    assert notes["bought_loss_without_wash_sale"] == {"documents": [second], "amount": "1000.00"}


def test_a_loss_of_the_year_before_in_the_cost(tmp_path):
    story = Checkup(tmp_path)
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "68000", "2": "6800", "3": "67280", "5": "67280"})
    story.document({"1": "07/01/2024", "2": "12/31/2024", "3": "36", "4": "45", "5": "30.60", "6": "50", "8": "30.60",
                    "corporation_name": "Example Systems"}, kind="3922", payer="Example Systems")
    sale = story.document({"1a": "50 sh Example Systems", "1b": "12/31/2024", "1c": "07/10/2025", "1d": "2000", "1e": "1830", "2_short_term": True,
                           "12": True}, kind="1099-B", payer="Example Broker")["id"]
    said = dict(share_source="espp", share_split="1", taxed_as_pay="720", replacement_shares=[])
    page = story.settle(**said, earlier_wash_sale=None)
    [asked] = [q for q in page["questions"] if q["id"] == "earlier_wash_sale"]
    assert (asked["control"], asked["person"], asked["state"]) == ("money", sale, "open")
    story.settle(**said, earlier_wash_sale="300")
    cost = next(n["params"] for n in story.get("checkup")["computed"]["notes"] if n["code"] == "share_cost")
    assert (cost["cost"], cost["added"]) == ("2550.00", "300.00")
    # New shares come ten days later: then it matters whether each of the 50 holds a part of the 300.
    assert story.answer("replacement_shares", [{"day": "2025-07-20", "shares": "10"}], person=sale).status_code == 200
    more = dict(replacement_in_ira=False, last_year_loss_in_every_share=None)
    [asked] = [q for q in story.settle(**said, **more)["questions"] if q["id"] == "last_year_loss_in_every_share"]
    assert (asked["control"], asked["person"], asked["state"]) == ("yes_no", sale, "open")
    assert story.answer("last_year_loss_in_every_share", False, person=sale).status_code == 200
    assert "last_year_loss_in_some_shares" in {p["code"] for p in story.settle(**said, **more)["problems"]}
