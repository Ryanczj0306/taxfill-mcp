"""One person, or one couple, with shares from an employer and interest from a bank abroad. All people and amounts are invented,
and the figures beside each test are worked by hand from the 2025 tables."""
from __future__ import annotations

from decimal import Decimal

import pytest
from checkup_client import ABROAD, OF_THE_COUPLE, ORDINARY, SENT, a_couple
from forms_client import BANK_ABROAD, ENTERED, Forms
from test_web_foreign_pages import read_back, steps_of, values

# 60 RSU that were worth 4,200, taxed as pay on the Form W-2: a loss of 600, 10 a share. 20 new shares came six days later: 200 of it do not count.
SALE = {"1a": "60 sh Exemplar Robotics", "1b": "03/03/2025", "1c": "06/10/2025", "1d": "3600", "1e": "0", "2_short_term": True, "5": True}
BANK = {"country": "CN", "currency": "CNY", "interest": "9000", "highest_balance": "276000"}
SAID = {"sold_employer_stock": True, "share_source": "rsu", "adjusted_cost": "4200", "taxed_as_pay": "4200", "split_in_the_year": False,
        "replacement_shares": [{"day": "2025-06-16", "shares": "20"}], "replacement_in_ira": False, **ENTERED}


def compared(root, sale: str, bank: str) -> dict[str, dict]:
    """The ways of a couple with the choice, whose papers belong to ``sale`` and ``bank``."""
    story = a_couple(root, ABROAD, of=Forms)
    story.document(SALE, "1099-B", payer="Example Broker", owner=sale)
    story.document(BANK, BANK_ABROAD, payer="Example Bank of Hangzhou", owner=bank)
    story.settle(**{**ORDINARY, **OF_THE_COUPLE, **SAID}, foreign_accounts_over_10000=True, joint_choice=None, filing_status=None)
    return {w["way"]: w for w in story.get("joint-choice")["ways"]}


@pytest.mark.parametrize("sale", ["taxpayer", "joint"])
def test_a_couple_with_both(sale, tmp_path):
    """Joint: 68,000 + 1,262 - 400 = 68,862, less 31,500 is 37,362: 2,385 + 12% x (37,375 - 23,850) = 4,008. Alone with half of the
    interest, 4,500 / 7.129 = 631.22: 68,000 + 631 - 400 = 68,231."""
    ways = compared(tmp_path / "ws", sale, "joint")
    together, apart = ways["joint_by_choice"], ways["without_choice"]
    assert (together["problems"], together["amounts"]["income"], together["amounts"]["total_tax"]) == ([], "68862.00", "4008.00")
    if sale == "taxpayer":
        assert (apart["problems"], apart["amounts"]["income"]) == ([], "68231.00")
    else:  # the boxes of the form can be halved, but not what the person said about the shares: 1,800 less 4,200 would be a loss of 2,400
        assert [(p["code"], p["params"]) for p in apart["problems"]] == [
            ("cannot_be_divided", {"question": "sold_employer_stock", "person": "taxpayer"})]


def test_answers_about_shares_that_did_not_come_from_an_employer_after_all(tmp_path):
    """The person changes the first answer. The others stay on file, and do not keep the sale from being divided."""
    story = a_couple(tmp_path / "ws", ABROAD, of=Forms)
    story.document({**SALE, "1e": "4200"}, "1099-B", payer="Example Broker", owner="joint")
    said = {**ORDINARY, **OF_THE_COUPLE}
    story.settle(**{**said, **SAID, "foreign_accounts": False}, joint_choice=None, filing_status=None)
    apart = lambda: [p["code"] for w in story.get("joint-choice")["ways"] if w["way"] == "without_choice" for p in w["problems"]]  # noqa: E731
    assert "cannot_be_divided" in apart()
    assert story.answer("sold_employer_stock", False).status_code == 200
    story.settle(**said, joint_choice=None, filing_status=None)
    assert "cannot_be_divided" not in apart()


# Sent with the cost of the Form 1099-B and without the interest: 100,000 + 3,600 - 15,750 = 87,850, and
# 5,578.50 + 22% x (87,875 - 48,475) = 14,246.50, rounded up. 14,247 - 14,000 = 247.
LINES = {**dict.fromkeys(("1a", "1z"), "100,000"), "7a": "3,600", **dict.fromkeys(("9", "11a", "11b"), "103,600"),
         **dict.fromkeys(("12e", "14"), "15,750"), "15": "87,850", **dict.fromkeys(("16", "18", "22", "24"), "14,247"),
         **dict.fromkeys(("25a", "25d", "33"), "14,000"), "37": "247"}


def somebody(root, kind="checkup", lines=LINES, us_bank=None, paid="247") -> Forms:
    """A citizen with 100,000 of wages and 14,000 withheld, the sale and the bank."""
    story = Forms(root, kind=kind)
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "100000", "2": "14000"})
    story.document(SALE, "1099-B", payer="Example Broker")
    story.document(BANK, BANK_ABROAD, payer="Example Bank of Hangzhou")
    if us_bank:
        story.document({"1": us_bank}, "1099-INT", payer="Example Savings")
    if kind == "checkup":
        story.file(lines)
    story.finish(**SAID)
    if kind == "checkup":
        story.history(**{**SENT, "payments": [{"kind": "with_return", "amount": paid, "paid_on": "2026-04-10"}]}, abroad_before="no")
    return story


def test_part_ii_names_every_reason_of_both_parts(tmp_path):
    """Besides, 500 of a bank in the U.S. was left out and 1,000 of the withholding. Income 100,000 + 1,762 - 400 = 101,362, less 15,750
    is 85,612: 5,578.50 + 22% x (85,625 - 48,475) = 13,751.50, rounded up. 14,000 - 13,752 = 248, and 1,247 was paid."""
    story = somebody(tmp_path, lines={**LINES, **dict.fromkeys(("25a", "25d", "33"), "13,000"), "37": "1,247"}, us_bank="500", paid="1247")
    draft = story.ok("POST", "checkup/amendment")
    assert (draft["missing"], story.get("checkup")["totals"]["difference"]) == ([], "1495.00")
    told = "\n".join(draft["result"]["explanation"])
    for part in ("I left out interest of $1,262", "$500", "My cost is $4,200", "Wash sales (section 1091)", "My Form W-2 shows $14,000"):
        assert part in told, part
    assert draft["explained"] is False  # the withholding and the U.S. bank need words of the person


def amounts_on(view: dict, sheet: str, *lines: str) -> list[int]:
    """Every one of them was found in its cell by :func:`read_back`."""
    found = values(view, sheet)
    return [int(Decimal(found[line])) for line in lines]


def test_a_new_return_with_both_on_paper(tmp_path):
    """9,000 / 7.129 = 1,262.45. 3,600 - 4,200 + 200 = -400. 100,000 + 1,262 - 400 = 100,862, less 15,750 is 85,112:
    5,578.50 + 22% x (85,125 - 48,475) = 13,641.50, rounded up. 14,000 - 13,642 = 358. 276,000 / 6.998 = 39,439.8, rounded up."""
    story = somebody(tmp_path, kind="new")
    view, _ = read_back(story)
    assert amounts_on(view, "f1040", "2b", "7a", "9", "15", "16", "24", "34") == [1262, -400, 100862, 85112, 13642, 13642, 358]
    assert amounts_on(view, "f8949", *(f"short_term.1.row01.{c}" for c in "degh")) == [3600, 4200, 200, -400]
    notes = {n["code"]: n["params"] for n in story.get("calculation")["computed"]["notes"]}
    assert notes["fbar_accounts"]["total"] == "39440.00" and "wash_sales_worked_out" in notes
    assert "fbar" in steps_of(story)


def test_a_return_that_was_sent_without_both(tmp_path):
    """14,247 - 13,642 = 605 in the person's favour: the shares take off 4,000 of income, and the interest adds 1,262."""
    story = somebody(tmp_path)
    view = story.get("checkup")
    assert view["totals"]["difference"] == "605.00"
    causes = {(d["form"], d["line"]): {r["code"] for r in d["reasons"]} - {"follows"} for d in view["line_diffs"]}
    assert {at: codes for at, codes in causes.items() if codes} == {
        ("f1040", "2b"): {"foreign_interest_left_out"}, ("f1040", "7a"): {"share_cost_as_printed", "wash_sale_not_on_return"}}


def test_form_1040x_has_both_reasons_on_paper(tmp_path):
    """Nothing else changed, so nobody is asked for words of their own, and Part II is long enough for a page behind the form."""
    story = somebody(tmp_path)
    draft = story.ok("POST", "checkup/amendment")
    assert (draft["missing"], draft["explained"]) == ([], True)
    told = "\n".join(text for text in draft["result"]["explanation"] if not text.startswith("1040-X line "))
    assert told == (
        "I left out interest of $1,262 (9,000.00 CNY at 7.129) from a bank account in China. The corrected return includes it, with Schedule B.\n"
        "I sold shares that I received from my employer. The original return used the cost shown on Form 1099-B, $0. My cost is $4,200, of which "
        "$4,200 was taxed as pay. The attached statement explains it sale by sale.\n"
        "Wash sales (section 1091): losses of $200 on shares are not allowed now, because I got other shares of the same company within 30 days "
        "before or after the sales. They are in the cost of those other shares. The original return has $0.")
    view, _ = read_back(story, "amend")
    assert [sheet["key"] for sheet in view["sheets"]] == ["f1040x", "f1040", "sched_b", "sched_d", "f8949"]
    assert [s["code"] for s in view["statements"]] == ["share_cost"]
    # Column A as sent, B the change, C as it should have been.
    assert amounts_on(view, "f1040x", "1.original", "1.net_change", "1") == [103600, -2738, 100862]
    assert amounts_on(view, "f1040x", "11.original", "11.net_change", "11") == [14247, -605, 13642]


def why(story) -> list[str]:
    draft = story.ok("POST", "checkup/amendment")
    assert draft["missing"] == []
    return draft["result"]["explanation"]


SHARES = ["I sold shares that I received from my employer. My cost is $4,200, of which $4,200 was taxed as pay. The attached statement explains it "
          "sale by sale.",
          "Wash sales (section 1091): losses of $200 on shares are not allowed now, because I got other shares of the same company within 30 days "
          "before or after the sales. They are in the cost of those other shares."]


def test_a_resident_who_sent_form_1040nr_with_both(tmp_path):
    """Tax 13,642 as above. Sent: 100,000 without a standard deduction, 5,578.50 + 22% x (100,000 - 48,475) = 16,914, and 30% of 3,600."""
    story = Forms(tmp_path, kind="checkup")
    story.stay("H-1B", "2021-10-01", None, country="BR")
    story.household()
    story.document({"1": "100000", "2": "14000"})
    story.document(SALE, "1099-B", payer="Example Broker")
    story.document(BANK, BANK_ABROAD, payer="Example Bank of Hangzhou")
    story.file({**dict.fromkeys(("1a", "1z", "9", "11a", "11b", "15"), "100,000"), **dict.fromkeys(("16", "18", "22"), "16,914"),
                **dict.fromkeys(("23a", "23d"), "1,080"), "24": "17,994", **dict.fromkeys(("25a", "25d", "33"), "14,000"), "37": "3,994"}, "1040-NR")
    story.finish(**SAID)
    story.history(**{**SENT, "payments": [{"kind": "with_return", "amount": "3994", "paid_on": "2026-04-10"}]}, abroad_before="no")
    assert story.get("checkup")["totals"]["difference"] == "4352.00"
    told = why(story)
    assert told[1:4] == ["As a U.S. resident I also report interest of $1,262 from a bank account in China.", *SHARES]


def test_a_nonresident_who_sent_form_1040_with_the_shares(tmp_path):
    """Schedule NEC has 3,000 of gain: the cost is 600 and no loss is left, so no wash sale is named."""
    story = Forms(tmp_path, kind="checkup")
    story.stay("F-1", "2023-08-15", "student", country="BR")
    story.household()
    story.document({"1": "60000", "2": "7000", "17": "2000"})
    story.document(SALE, "1099-B", payer="Example Broker")
    # 60,000 + 3,600 - 15,750 = 47,850: 1,192.50 + 12% x (47,875 - 11,925) = 5,506.50, rounded up.
    story.file({**dict.fromkeys(("1a", "1z"), "60,000"), "7a": "3,600", **dict.fromkeys(("9", "11a", "11b"), "63,600"),
                **dict.fromkeys(("12e", "14"), "15,750"), "15": "47,850", **dict.fromkeys(("16", "18", "22", "24"), "5,507"),
                **dict.fromkeys(("25a", "25d", "33"), "7,000"), **dict.fromkeys(("34", "35a"), "1,493")})
    story.finish(**{**SAID, "adjusted_cost": "600", "taxed_as_pay": "600"}, grant_work_abroad=False, tax_home_in_us=True)
    story.history(**SENT, refund_received="1493")
    # 60,000 - 2,000 = 58,000: 7,680, and 30% of 3,000 = 900. 8,580 - 5,507 = 3,073.
    assert story.get("checkup")["totals"]["difference"] == "-3073.00"
    assert why(story)[1] == ("I sold shares that I received from my employer. My cost is $600, of which $600 was taxed as pay. The attached statement "
                             "explains it sale by sale.")
