"""A return that was sent with too little interest, beside banks abroad: what the checkup names, what Part II of Form 1040-X says,
and when earlier years and Form 8938 matter. The amounts are worked beside each test; all data is invented."""
from datetime import date
from decimal import Decimal as D

import pytest

import test_compute_common as common
from taxfill_core.checkup import CheckupFacts, FilingHistory, amendment_draft, checkup, interest_abroad_in_doubt
from taxfill_core.compute_return import compute_return
from taxfill_core.foreign_papers import INTEREST
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import combine, filed_from_entries
from test_compute_common import _read_the_law_once, amounts, w2  # noqa: F401

SAID = {"foreign_accounts": True, "foreign_trust": False, "foreign_account_products": "bank_interest", "foreign_accounts_all_entered": True,
        "interest_adjustments": False}
TODAY = date(2026, 11, 30)


def bank(interest, highest="300000", country="China"):
    return (INTEREST, "taxpayer", {"country": country, "currency": "CNY", "interest": interest, "highest_balance": highest,
                                   "balance_december_31": highest})


def us(amount):
    return ("1099-INT", "taxpayer", {"1": amount})


def sent(reported, *entries, **said):
    """(the checkup, the draft) of a return with this interest on line 2b, from whatever paper, and no account abroad."""
    facts = common.facts(w2("68000", "6800"), *entries, **{**SAID, **said})
    first = compute_return(common.facts(w2("68000", "6800"), *([us(str(reported))] if reported else []), foreign_accounts=False, foreign_trust=False,
                                        interest_adjustments=False))
    lines = {f.line: 0 for f in federal_pack("f1040", 2025).fields if f.type == "money"}
    paper = combine([filed_from_entries("1040", lines | {k: v for k, v in amounts(first).items() if k in lines}, filing_status="single")])
    assert paper.ok and amounts(first).get("2b", 0) == reported
    given = CheckupFacts(year=2025, facts=facts, residency=facts.residency, documents=facts.documents, married=False)
    refund = amounts(first).get("34", 0)

    def draft(**more):
        told = FilingHistory(**{"filed_on": date(2026, 3, 2), "irs_changed": False, "amended_before": False, "extended": False, "abroad": False,
                                "disaster": False, "refund_received": refund, "payments": [], "abroad_before": "no", **more})
        return amendment_draft(checkup(paper, given, history=told, today=TODAY), paper, told)

    return checkup(paper, given, today=TODAY), draft


def named(found):
    return {r.code: r.params for d in found.line_diffs for r in d.reasons if r.code != "follows"}


def why(draft):
    assert draft.missing == []
    return [text for text in draft.explanation if not text.startswith("1040-X line ")]


def test_a_us_bank_and_a_bank_abroad_are_named_each_for_itself():
    # 9,000 / 7.129 = 1,262.45, and 500: 1,762 on line 2b.
    found, draft = sent(0, us("500"), bank("9000"))
    assert named(found) == {"foreign_interest_left_out": {"amount": 1262, "documents": ["d2"]},
                            "other_interest_left_out": {"amount": 500, "documents": ["d1"]}}
    assert why(draft()) == [
        "I left out interest of $1,262 (9,000.00 CNY at 7.129) from a bank account in China. The corrected return includes it, with Schedule B.",
        "Taxable interest of $500 from a Form 1099-INT was left off the original return."]


@pytest.mark.parametrize(("reported", "codes", "sentence"), [
    (500, {"foreign_interest_left_out"}, "I left out interest of $1,262 (9,000.00 CNY at 7.129) from a bank account in China. "
                                         "The corrected return includes it, with Schedule B."),
    (1000, {"schedule_not_given"}, "Taxable interest (line 2b): $1,000 on the original return. It should be $1,762."),
    (50, {"schedule_not_given"}, "Taxable interest (line 2b): $50 on the original return. It should be $1,762."),
    (1786, {"schedule_not_given"}, "Taxable interest (line 2b): $1,786 on the original return. It should be $1,762."),
])
def test_whatever_was_reported_earlier_years_and_form_8938_matter(reported, codes, sentence):
    found, draft = sent(reported, us("500"), bank("9000"))
    assert set(named(found)) == codes and interest_abroad_in_doubt(found)
    assert why(draft()) == [sentence]
    assert [m.code for m in draft(abroad_before=None).missing] == ["abroad_before_unknown"]
    assert [m.code for m in draft(abroad_before="yes").missing] == ["abroad_before_not_covered"]
    # 420,000 / 6.998 = 60,018 dollars on December 31, over 50,000.
    _, draft = sent(reported, us("500"), bank("9000", "420000"))
    assert [m.code for m in draft().missing] == ["form_8938_left_out"]


def test_where_only_the_us_bank_was_forgotten_nobody_is_asked_about_earlier_years():
    found, draft = sent(1262, us("500"), bank("9000"))
    assert named(found) == {"other_interest_left_out": {"amount": 500, "documents": ["d1"]}}
    assert not interest_abroad_in_doubt(found) and draft(abroad_before=None).missing == []
    assert why(draft()) == ["Taxable interest of $500 from a Form 1099-INT was left off the original return."]


def test_three_of_seven_banks():
    # 7,129 yuan are 1,000 dollars: 10, 20, 40, 80, 160, 320 and 640 dollars, 1,270 together. Without 10, 40 and 320: 900.
    banks = [bank(str(D("71.29") * 2 ** i), "30000") for i in range(7)]
    found, _ = sent(900, *banks)
    assert named(found) == {"foreign_interest_left_out": {"amount": 370, "documents": ["d1", "d3", "d6"]}}


def test_where_two_papers_fit_none_is_named():
    # 3,564.50 / 7.129 = 500.00, as much as the bank in the U.S. paid.
    found, draft = sent(500, us("500"), bank("3564.50"))
    assert "foreign_interest_left_out" not in named(found) and interest_abroad_in_doubt(found)
    assert why(draft()) == ["Taxable interest (line 2b): $500 on the original return. It should be $1,000."]


def test_interest_that_was_on_the_return_brings_no_question():
    found, _ = sent(1762, us("500"), bank("9000"))
    assert not named(found) and not interest_abroad_in_doubt(found)


def test_a_spouses_papers_were_no_part_of_a_return_that_was_sent_alone():
    """Single by mistake: the joint return has the interest of both, and nobody left it out."""
    kind, _, boxes = bank("9000")
    found, draft = sent(0, us("500"), (kind, "spouse", boxes), status=common.JOINT)
    assert "foreign_interest_left_out" not in named(found)
    assert why(draft(spouse_filed=False))[1:] == [
        "Taxable interest: $0 on the original return. My Form 1099-INT and my bank account in China show $1,762."]


def test_a_resident_who_sent_form_1040nr_had_no_place_for_the_interest():
    facts = common.facts(w2("68000", "6800"), bank("9000"), **SAID)
    lines = {f.line: 0 for f in federal_pack("f1040nr", 2025).fields if f.type == "money"} | {"1a": 68000, "1z": 68000}
    paper = combine([filed_from_entries("1040-NR", lines, filing_status="single")])
    found = checkup(paper, CheckupFacts(year=2025, facts=facts, residency=facts.residency, documents=facts.documents, married=False), today=TODAY)
    assert not found.line_diffs and interest_abroad_in_doubt(found)
