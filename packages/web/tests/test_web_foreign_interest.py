"""Interest from a bank abroad over HTTP: the entry, what is asked about it, and the checkup and the draft of a return that was
sent without it. All data is invented."""
from __future__ import annotations

from checkup_client import SENT as HISTORY
from checkup_client import ABROAD, OF_THE_COUPLE, ORDINARY, WRITE, Checkup, a_couple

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


def test_a_deposit_that_ended_into_the_account_leads_to_a_figure(tmp_path):
    """Each stop is walked to its end. 60,000 yuan for three years, 64,680 paid into the account of the same bank on June 18, 2025:
    736.08 yuan of this year and 20 of the account, 756.08 / 7.129 = 106.06."""
    story = started(tmp_path, kind="new")
    story.document({**DEPOSIT, "first_day": "2022-06-18", "last_day": "2025-06-18"}, kind="Foreign bank deposit", payer="Example Bank")
    account = story.document({**BANK, "interest": "20", "highest_balance": "3000"}, kind=KIND, payer="Example Bank")["id"]
    said = {"foreign_account_products": "long_deposit", "foreign_accounts_all_entered": True, "deposit_ended_early": False,
            "deposit_earlier_years": "declared", "deposit_money_after": "account", "foreign_interest_left_out": False}
    page = story.settle(**said)
    assert [(p["code"], p["params"]["said"], p["params"]["foreign"]) for p in page["problems"]] == [("deposit_money_not_entered", "account", "64680.00")]
    entry = next(d for d in story.get("documents")["documents"] if d["id"] == account)
    story.ok("PUT", f"documents/{account}", {"owner": "taxpayer", "payer": "Example Bank", "revision": entry["revision"],
                                             "boxes": {**BANK, "interest": "20", "highest_balance": "64700"}})
    page = story.settle(**said)
    assert page["problems"] == [] and "deposit_in_balance" not in [q["id"] for q in page["questions"]]
    done = story.get("calculation")["computed"]
    assert next(n["params"]["total"] for n in done["notes"] if n["code"] == "fbar_accounts") == "18489.00"  # 9,243 and 9,246


def test_the_interest_of_a_deposit_that_ended_counts_once(tmp_path):
    """As above, but the 4,680 yuan of the deposit are in the interest of the account too. The question, the stop and the way out."""
    story = started(tmp_path, kind="new")
    story.document({**DEPOSIT, "first_day": "2022-06-18", "last_day": "2025-06-18"}, kind="Foreign bank deposit", payer="Example Bank")
    boxes = {**BANK, "interest": "4700", "highest_balance": "64700"}
    account = story.document(boxes, kind=KIND, payer="Example Bank")["id"]
    said = {"foreign_account_products": "long_deposit", "foreign_accounts_all_entered": True, "deposit_ended_early": False,
            "deposit_earlier_years": "declared", "deposit_money_after": "account", "foreign_interest_left_out": False}
    page = story.settle(**said, deposit_interest_in_account=True)
    assert [(p["code"], p["params"]["document_id"]) for p in page["problems"]] == [("deposit_interest_counted_twice", account)]
    entry = next(d for d in story.get("documents")["documents"] if d["id"] == account)
    story.ok("PUT", f"documents/{account}", {"owner": "taxpayer", "payer": "Example Bank", "revision": entry["revision"],
                                             "boxes": {**boxes, "interest": "20"}})
    page = story.settle(**said)
    assert page["problems"] == [] and "deposit_interest_in_account" not in [q["id"] for q in page["questions"]]
    lines = {row["line"]: row["amount"] for row in story.get("calculation")["computed"]["forms"]["f1040"]}
    assert lines["2b"] == "106.00"  # 756.08 / 7.129 = 106.06, and not the 763 with 4,680 yuan more


def test_a_deposit_that_ended_on_december_31_into_the_account(tmp_path):
    """216,000 yuan are 30,866 dollars. Counted in both entries they are over the 50,000 of Form 8938, and once they are not."""
    story = started(tmp_path, kind="new")
    story.document({**DEPOSIT, "deposit_amount": "200000", "first_day": "2022-12-31", "last_day": "2025-12-31", "interest_at_end": "16000"},
                   kind="Foreign bank deposit", payer="Example Bank")
    boxes = {**BANK, "interest": "500", "highest_balance": "216000", "balance_december_31": "216000"}
    account = story.document(boxes, kind=KIND, payer="Example Bank")["id"]
    said = {"foreign_account_products": "long_deposit", "foreign_accounts_all_entered": True, "deposit_ended_early": False,
            "deposit_earlier_years": "declared", "foreign_interest_left_out": False}
    page = story.settle(**said, deposit_in_balance=True)
    asked = next(q for q in page["questions"] if q["id"] == "deposit_in_balance")
    assert (asked["person"], asked["variant"]) == (account, "ended")
    assert [(p["code"], p["params"]["which"]) for p in page["problems"]] == [("deposit_counted_twice", "ended")]
    entry = next(d for d in story.get("documents")["documents"] if d["id"] == account)
    story.ok("PUT", f"documents/{account}", {"owner": "taxpayer", "payer": "Example Bank", "revision": entry["revision"],
                                             "boxes": {**boxes, "balance_december_31": "0"}})
    assert story.settle(**said)["problems"] == []
    codes = [n["code"] for n in story.get("calculation")["computed"]["notes"]]
    assert "form_8938_due" not in codes and "fbar_due" in codes


def test_a_couple_is_compared_without_the_question_about_the_deposit(tmp_path):
    """Half of a joint deposit has 2,340 yuan of interest, and the account of one of them 3,000: only on the return of that one it
    looks as if the deposit were in it. Joint 736.08 and 3,000: 103.25 + 420.81 = 524; alone 368.04 and 3,000: 51.63 + 420.81 = 472."""
    story = a_couple(tmp_path / "ws", ABROAD)
    story.document({**DEPOSIT, "first_day": "2022-06-18", "last_day": "2025-06-18"}, kind="Foreign bank deposit", payer="Example Bank", owner="joint")
    story.document({**BANK, "interest": "3000", "highest_balance": "150000"}, kind=KIND, payer="Example Bank")
    page = story.settle(**{**ORDINARY, **OF_THE_COUPLE, **SAID}, foreign_accounts_over_10000=False, deposit_ended_early=False,
                        deposit_earlier_years="declared", deposit_money_after="left", joint_choice=None, filing_status=None)
    assert "deposit_interest_in_account" not in [q["id"] for q in page["questions"]]
    found = {w["way"]: (w["amounts"]["income"], w["problems"]) for w in story.get("joint-choice")["ways"]}
    assert found == {"joint_by_choice": ("68524.00", []), "without_choice": ("68472.00", [])}


def test_dollars_typed_as_yuan_are_named_before_the_draft(tmp_path):
    """The return has 1,262 of interest, and the entry 1,262 yuan: 1,262 / 7.129 = 177.02. 80,000 + 1,262 - 15,750 = 65,512:
    5,578.50 + 22% x (65,525 - 48,475) = 9,329.50, rounded up. With 177 it is 64,427: + 22% x (64,425 - 48,475) = 9,087.50, rounded up."""
    story = Checkup(tmp_path, kind="checkup")
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "80000", "2": "9330"})
    entry = story.document({**BANK, "interest": "1262", "highest_balance": "60000"}, kind=KIND, payer="Example Bank")["id"]
    story.file({**dict.fromkeys(("1a", "1z"), "80,000"), "2b": "1,262", **dict.fromkeys(("9", "11a", "11b"), "81,262"),
                **dict.fromkeys(("12e", "14"), "15,750"), "15": "65,512", **dict.fromkeys(("16", "18", "22", "24"), "9,330"),
                **dict.fromkeys(("25a", "25d", "33"), "9,330"), "34": "0", "37": "0"})
    story.settle(**SAID)
    view = story.get("checkup")
    assert view["totals"]["difference"] == "242.00"
    said = [r["params"] for d in view["line_diffs"] for r in d["reasons"] if r["code"] == "same_number_in_dollars"]
    assert said == [{"amount": "1262.00", "currency": "CNY", "documents": [entry]}]
    steps = [step["code"] for step in view["next"]]
    assert "check_entries" in steps and "read_draft" not in steps[:steps.index("check_entries")]


def filing_alone(root, *entries, kind="new") -> Checkup:
    """A citizen, married to a citizen, on a separate return, with accounts of (owner, interest, highest balance) in yuan."""
    story = started(root, kind=kind)
    story.say("marital_status", "married")
    story.say("us_status", "citizen", person="spouse")
    for owner, interest, highest in entries:
        story.document({**BANK, "interest": interest, "highest_balance": highest}, kind=KIND, payer=f"Example Bank {owner}", owner=owner)
    return story


ALONE = {**OF_THE_COUPLE, **SAID, "spouse_no_income_not_filing": False, "filing_status": "married_filing_separately"}


def test_a_joint_account_on_a_separate_return_counts_in_full(tmp_path):
    """9,000 / 7.129 = 1,262.45. 68,000 + 1,262 - 15,750 = 53,512: 5,578.50 + 22% x (53,525 - 48,475) = 6,689.50, rounded up.
    The highest balance is 80,000 / 6.998 = 11,431.84."""
    story = filing_alone(tmp_path, ("joint", "9000", "80000"))
    assert story.settle(**ALONE)["problems"] == []
    computed = story.get("calculation")["computed"]
    lines = {n["line"]: n for n in computed["forms"]["f1040"]}
    assert (lines["2b"]["amount"], lines["24"]["amount"]) == ("1262.00", "6690.00")
    notes = {n["code"]: n["params"] for n in computed["notes"]}
    assert "foreign_money_of_others" in notes and "fbar_due" in notes
    assert (notes["fbar_accounts"]["person"], notes["fbar_accounts"]["total"]) == ("taxpayer", "11432.00")


def test_an_own_and_a_joint_account_on_a_separate_return(tmp_path):
    """(9,000 + 200) / 7.129 = 1,290.503, rounded up. 100,000 and 10,000 / 6.998 are 14,290 and 1,429: neither the own account nor the joint one may be lost."""
    story = filing_alone(tmp_path, ("joint", "9000", "100000"), ("taxpayer", "200", "10000"))
    assert story.settle(**ALONE)["problems"] == []
    computed = story.get("calculation")["computed"]
    assert next(n["amount"] for n in computed["forms"]["f1040"] if n["line"] == "2b") == "1291.00"
    found = next(n["params"] for n in computed["notes"] if n["code"] == "fbar_accounts")
    assert (found["total"], len(found["accounts"])) == ("15719.00", 2)


def test_an_account_of_the_spouse_still_stops_a_separate_return(tmp_path):
    story = filing_alone(tmp_path, ("spouse", "9000", "80000"))
    assert [p["code"] for p in story.settle(**ALONE)["problems"]] == ["document_owner_not_covered"]


def test_a_separate_return_that_was_sent_without_the_joint_account(tmp_path):
    """The tax is 6,690 instead of 6,415: 275 more."""
    story = filing_alone(tmp_path, ("joint", "9000", "80000"), kind="checkup")
    story.file(SENT, status="married_filing_separately")
    assert story.settle(**ALONE)["problems"] == []
    view = story.get("checkup")
    causes = [r["params"]["amount"] for d in view["line_diffs"] for r in d["reasons"] if r["code"] == "foreign_interest_left_out"]
    assert (causes, view["totals"]["difference"]) == (["1262.00"], "-275.00")
    assert "document_owner_not_compared" not in [u["code"] for u in view["unable"]]


def test_a_separate_return_that_was_sent_with_half_of_the_joint_account(tmp_path):
    """Half of 1,262.45 is 631. 68,631 - 15,750 = 52,881: 5,578.50 + 22% x (52,875 - 48,475) = 6,546.50, rounded up. In full it is 6,690."""
    story = filing_alone(tmp_path, ("joint", "9000", "80000"), kind="checkup")
    entry = story.get("documents")["documents"][-1]["id"]
    story.file({**SENT, "2b": "631", **dict.fromkeys(("9", "11a", "11b"), "68,631"), "15": "52,881", **dict.fromkeys(("16", "18", "22", "24"), "6,547"),
                **dict.fromkeys(("34", "35a"), "253")}, status="married_filing_separately")
    assert story.settle(**ALONE)["problems"] == []
    view = story.get("checkup")
    assert view["totals"]["difference"] == "-143.00"
    said = [(d["line"], r["params"]) for d in view["line_diffs"] for r in d["reasons"] if r["code"] == "half_of_joint_account"]
    assert said == [("2b", {"amount": "631.00", "documents": [entry]})]


def test_a_us_bank_and_a_bank_abroad_were_both_left_out(tmp_path):
    """9,000 / 7.129 = 1,262.45, and 500 of a bank in the U.S. The question about earlier years is there, whatever was sent."""
    story = started(tmp_path)
    abroad = story.document({**BANK, "interest": "9000", "highest_balance": "300000"}, kind=KIND, payer="Example Bank")["id"]
    here = story.document({"1": "500"}, kind="1099-INT", payer="Example Savings")["id"]
    story.file(SENT)
    story.settle(**SAID)
    view = story.get("checkup")
    assert view["interest_abroad_in_doubt"] is True
    causes = {r["code"]: r["params"] for d in view["line_diffs"] for r in d["reasons"] if r["code"].endswith("interest_left_out")}
    assert causes == {"foreign_interest_left_out": {"amount": "1262.00", "documents": [abroad]},
                      "other_interest_left_out": {"amount": "500.00", "documents": [here]}}
    story.history(**HISTORY, refund_received="385")
    assert "abroad_before_unknown" in [u["code"] for u in story.ok("POST", "checkup/amendment")["missing"]]


def test_a_return_that_used_another_exchange_rate_has_no_mistake(tmp_path):
    """16,000 / 7.129 = 2,244.35, and at 7.25 it is 2,206.90. 900,000 / 6.998 is over every limit of Form 8938."""
    story = started(tmp_path)
    story.document({**BANK, "interest": "16000", "highest_balance": "900000", "balance_december_31": "900000"}, kind=KIND, payer="Example Bank")
    # 68,000 + 2,207 - 15,750 = 54,457: 5,578.50 + 22% x (54,475 - 48,475) = 6,898.50, rounded up. 6,899 - 6,800 = 99.
    story.file({**SENT, "2b": "2,207", "9": "70,207", "11a": "70,207", "11b": "70,207", "15": "54,457", "16": "6,899", "18": "6,899",
                "22": "6,899", "24": "6,899", "34": "0", "35a": "0", "37": "99"})
    story.settle(**SAID)
    view = story.get("checkup")
    assert (view["other_rate"], view["interest_abroad_in_doubt"], view["line_diffs"]) == ("used", False, [])
    assert view["totals"]["notes"][0] == {"code": "other_rate_used", "params": {"on_return": "2207.00", "expected": "2244.00"}}
    assert view["totals"]["difference"] == "0.00"
    paid = [{"kind": "with_return", "amount": "99", "paid_on": "2026-04-10"}]
    story.history(**HISTORY | {"payments": paid})
    view = story.get("checkup")  # over $1,500 that return had a Schedule B, and nobody has entered it
    assert view["summary"]["income_tax"] == "not_finished" and [u["code"] for u in view["unable"]] == ["form_not_given"]
    assert [m["code"] for m in story.ok("POST", "checkup/amendment")["missing"]] == ["nothing_to_correct"]
    # The person knows better: interest is missing. Then earlier years and Form 8938 are asked about, to the end.
    missing = []
    for more in ({}, {"abroad_before": "no"}, {"abroad_before": "no", "form_8938_sent": "no"}, {"abroad_before": "no", "form_8938_sent": "yes"}):
        story.history(**HISTORY | {"payments": paid}, interest_in_full=False, **more)
        draft = story.ok("POST", "checkup/amendment")
        missing.append([m["code"] for m in draft["missing"]])
    assert missing == [["abroad_before_unknown", "form_8938_unknown"], ["form_8938_unknown"], ["form_8938_left_out"], []]
    assert draft["result"] is not None


def test_interest_that_a_missing_form_would_explain_too_is_asked_about(tmp_path):
    """2,244.35 and 37 of a bank in the U.S.: 2,281. 2,244 on the return can lack the 37, or have 2,207 from abroad."""
    story = started(tmp_path)
    story.document({**BANK, "interest": "16000", "highest_balance": "300000"}, kind=KIND, payer="Example Bank")
    story.document({"1": "37"}, kind="1099-INT", payer="Example Savings")
    # 68,000 + 2,244 - 15,750 = 54,494: the row 54,450 - 54,500 as above, 6,899.
    story.file({**SENT, "2b": "2,244", "9": "70,244", "11a": "70,244", "11b": "70,244", "15": "54,494", "16": "6,899", "18": "6,899",
                "22": "6,899", "24": "6,899", "34": "0", "35a": "0", "37": "99"})
    story.settle(**SAID)
    paid = [{"kind": "with_return", "amount": "99", "paid_on": "2026-04-10"}]
    story.history(**HISTORY | {"payments": paid})
    view = story.get("checkup")
    assert view["other_rate"] == "asked" and "add_history" in [step["code"] for step in view["next"]]
    assert [m["code"] for m in story.ok("POST", "checkup/amendment")["missing"]] == ["interest_in_full_unknown"]
    story.history(**HISTORY | {"payments": paid}, interest_in_full=True)
    assert story.get("checkup")["other_rate"] == "used"
    story.history(**HISTORY | {"payments": paid}, interest_in_full=False)
    assert story.ok("POST", "checkup/amendment")["result"] is not None


def test_whether_a_deposit_is_in_the_balance_is_asked_again_with_another_deposit(tmp_path):
    story = started(tmp_path, kind="new")
    story.document(DEPOSIT, kind="Foreign bank deposit", payer="Example Bank")
    story.document({**BANK, "highest_balance": "62000"}, kind=KIND, payer="Example Bank")
    said = {"foreign_account_products": "long_deposit", "foreign_accounts_all_entered": True, "deposit_ended_early": False}

    def state():
        return {q["id"]: q["state"] for q in story.settle(**said, deposit_in_balance=None)["questions"]}["deposit_in_balance"]

    story.settle(**said, deposit_in_balance=False)
    assert state() == "answered"
    story.document({**DEPOSIT, "first_day": "2025-03-01", "last_day": "2027-03-01", "interest_at_end": "3000"}, kind="Foreign bank deposit", payer="Example Bank")
    assert state() == "open"
