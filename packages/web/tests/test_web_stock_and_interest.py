"""One person, or one couple, with shares from an employer and interest from a bank abroad. All people and amounts are invented,
and the figures beside each test are worked by hand from the 2025 tables."""
from __future__ import annotations

import pytest
from checkup_client import ABROAD, OF_THE_COUPLE, ORDINARY, a_couple
from forms_client import BANK_ABROAD, ENTERED, Forms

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
