"""Interest from a bank abroad over HTTP: the entry, what is asked about it, and the checkup and the draft of a return that was
sent without it. All data is invented."""
from __future__ import annotations

from checkup_client import SENT as HISTORY
from checkup_client import WRITE, Checkup

BANK = {"country": "CN", "currency": "CNY", "interest": "4562.56", "highest_balance": "276000"}
KIND = "Foreign bank interest"
# 68,000 - 15,750 = 52,250: 5,578.50 + 22% x (52,275 - 48,475) = 6,414.50, rounded up. 6,800 - 6,415 = 385.
SENT = {"1a": "68,000", "1z": "68,000", "9": "68,000", "11a": "68,000", "11b": "68,000", "12e": "15,750", "14": "15,750", "15": "52,250",
        "16": "6,415", "18": "6,415", "22": "6,415", "24": "6,415", "25a": "6,800", "25d": "6,800", "33": "6,800", "34": "385", "35a": "385"}
SAID = {"foreign_account_products": "bank_interest", "foreign_accounts_all_entered": True}


def started(root, kind="checkup") -> Checkup:
    story = Checkup(root, kind=kind)
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "68000", "2": "6800"})
    return story


def test_the_entry_has_its_own_boxes_and_refuses_what_it_cannot_use(tmp_path):
    story = started(tmp_path)
    kinds = {k["kind"]: k for k in story.client.get("/api/document-kinds").json()}
    assert kinds[KIND]["covered"] and kinds["Foreign bank deposit"]["covered"] and "CNY" in kinds[KIND]["currencies"]
    assert "currencies" not in kinds["1099-INT"] and "rates" not in kinds["1099-INT"]
    assert kinds[KIND]["rates"]["2025"]["CNY"] == ["7.129", "6.998"]  # for the dollars beside what is typed
    for boxes, code in (({"currency": "ZZZ"}, "currency_not_offered"), ({"country": "US"}, "country_not_readable"),
                        ({"highest_balance": "123456789"}, "amount_needs_commas")):
        sent = story.send("POST", "documents", {"kind": KIND, "owner": "taxpayer", "payer": "Example Bank", "boxes": {**BANK, **boxes}})
        assert (sent.status_code, sent.json()["error"]["code"]) == (422, code)
    assert story.document({**BANK, "highest_balance": "123,456,789"}, kind=KIND)["boxes"]["highest_balance"] == "123456789.00"


def test_nobody_without_an_account_abroad_is_asked_more(tmp_path):
    page = started(tmp_path).settle()
    assert not [q["id"] for q in page["questions"] if q["id"].startswith("foreign_") or q["id"] == "interest_credits"]


def test_the_interest_left_out_is_found_and_the_draft_adds_it(tmp_path):
    story = started(tmp_path)
    entry = story.document(BANK, kind=KIND, payer="Example Bank")["id"]
    story.file(SENT)
    asked = {q["id"] for q in story.settle(**SAID)["questions"]}
    assert {"foreign_account_products", "foreign_accounts_all_entered"} <= asked
    view = story.get("checkup")
    causes = [(d["form"], d["line"], r["params"]) for d in view["line_diffs"] for r in d["reasons"] if r["code"] == "foreign_interest_left_out"]
    assert causes == [("f1040", "2b", {"amount": "640.00", "documents": [entry]})]
    # 68,640 - 15,750 = 52,890: 5,578.50 + 22% x (52,875 - 48,475) = 6,546.50, rounded up; 6,547 - 6,415 = 132.
    assert view["totals"]["difference"] == "-132.00"
    assert "file_fbar" in [step["code"] for step in view["next"]]  # 276,000 / 6.998 is more than 10,000

    story.history(**HISTORY, refund_received="385")
    assert "abroad_before_unknown" in [u["code"] for u in story.ok("POST", "checkup/amendment")["missing"]]
    story.history(**HISTORY, refund_received="385", abroad_before="not_sure")
    assert "abroad_before_not_covered" in [u["code"] for u in story.ok("POST", "checkup/amendment")["missing"]]
    story.history(**HISTORY, refund_received="385", abroad_before="no")
    draft = story.ok("POST", "checkup/amendment")
    assert draft["result"] is not None and draft["explained"] is True


def test_in_a_year_of_two_parts_the_days_of_the_credits_decide(tmp_path):
    story = Checkup(tmp_path, kind="new")
    # In the U.S. for the first time on June 1, 2025, with an H-1B: a resident from that day on.
    story.household()
    story.stay("H-1B", "2025-06-01", country="CN", y2025=214, y2024=0, y2023=0)
    story.document({"1": "68000", "2": "6800"})
    entry = story.document({**BANK, "interest": "25050"}, kind=KIND, payer="Example Bank")["id"]
    page = story.settle(**SAID, interest_credits=None)
    asked = next(q for q in page["questions"] if q["id"] == "interest_credits")
    assert (asked["person"], asked["control"], asked["currency"], asked["total"]) == (entry, "credits", "CNY", "25050.00")
    assert (asked["first"], asked["last"]) == ("2025-01-01", "2025-12-31")
    days = [{"day": "2025-12-18", "amount": "12600"}, {"day": "2025-03-18", "amount": "12450"}]
    assert story.answer("interest_credits", [{"day": "2025-12-18"}], person=entry).status_code == 422
    saved = story.answer("interest_credits", days, person=entry).json()
    assert next(q for q in saved["questions"] if q["id"] == "interest_credits")["value"] == [
        {"day": "2025-03-18", "amount": "12450.00"}, {"day": "2025-12-18", "amount": "12600.00"}]


DEPOSIT = {"country": "CN", "currency": "CNY", "deposit_amount": "60000", "first_day": "2025-06-18", "last_day": "2028-06-18", "interest_at_end": "4680"}


def test_a_long_deposit_that_shows_no_interest_yet(tmp_path):
    """The person types 0, because the app shows none. The answer about what is in the account brings the entry that is missing."""
    story = started(tmp_path, kind="new")
    account = story.document({**BANK, "interest": "0", "highest_balance": "60000"}, kind=KIND, payer="Example Bank")["id"]
    page = story.settle(**{**SAID, "foreign_account_products": "long_deposit"})
    assert "long_deposit_not_entered" in [p["code"] for p in page["problems"]]
    story.document(DEPOSIT, kind="Foreign bank deposit", payer="Example Bank")
    page = story.settle(deposit_ended_early=False, foreign_interest_left_out=False, deposit_in_balance=None, foreign_accounts_all_entered=True)
    # 60,000 yuan are 8,574 dollars. In both entries they would be over the $10,000 of the FBAR.
    assert (account, "deposit_in_balance") in [(q["person"], q["id"]) for q in page["questions"]]


def test_what_was_said_of_all_accounts_is_asked_again_with_another_entry(tmp_path):
    story = started(tmp_path, kind="new")
    story.document(BANK, kind=KIND, payer="Example Bank")

    def state():
        page = story.settle(foreign_accounts_all_entered=None, foreign_interest_left_out=None)
        return {q["id"]: q["state"] for q in page["questions"]}

    story.settle(foreign_account_products="bank_interest", foreign_accounts_all_entered=False, foreign_interest_left_out=False)
    assert (state()["foreign_accounts_all_entered"], state()["foreign_interest_left_out"]) == ("answered", "answered")
    second = story.document({**BANK, "interest": "300"}, kind=KIND, payer="Another Bank")["id"]
    assert state()["foreign_accounts_all_entered"] == "open"
    story.settle(foreign_accounts_all_entered=True)
    assert state()["foreign_accounts_all_entered"] == "answered"
    # Without an entry, a yes from before says nothing any more.
    assert story.client.delete(f"{story.url}/documents/{second}", headers=WRITE).status_code == 204
    assert state()["foreign_accounts_all_entered"] == "open"
