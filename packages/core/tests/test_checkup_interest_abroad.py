"""A return that was sent with too little interest, beside banks abroad: what the checkup names, what Part II of Form 1040-X says,
and when earlier years and Form 8938 matter. The amounts are worked beside each test; all data is invented."""
from datetime import date
from decimal import Decimal as D

import pytest

import test_compute_common as common
from taxfill_core.checkup import CheckupFacts, FilingHistory, _payer_row, amendment_draft, checkup, interest_abroad_in_doubt
from taxfill_core.compute_return import compute_return
from taxfill_core.foreign_papers import INTEREST
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import combine, filed_from_entries
from test_compute_common import _read_the_law_once, amounts, w2  # noqa: F401

SAID = {"foreign_accounts": True, "foreign_trust": False, "foreign_account_products": "bank_interest", "foreign_accounts_all_entered": True,
        "interest_adjustments": False}
TODAY = date(2026, 11, 30)


def bank(interest, highest="300000", country="China", currency="CNY"):
    return (INTEREST, "taxpayer", {"country": country, "currency": currency, "interest": interest, "highest_balance": highest,
                                   "balance_december_31": highest})


def us(amount):
    return ("1099-INT", "taxpayer", {"1": amount})


def sent(reported, *entries, rows=None, **said):
    """(the checkup, the draft) of a return with this interest on line 2b, from whatever paper. ``rows``: the amounts on line 1 of its
    Schedule B, in this order; None: it had none."""
    facts = common.facts(w2("68000", "6800"), *entries, **{**SAID, **said})
    first = compute_return(common.facts(w2("68000", "6800"), *([us(str(reported))] if reported else []), foreign_accounts=False, foreign_trust=False,
                                        interest_adjustments=False))
    lines = {f.line: 0 for f in federal_pack("f1040", 2025).fields if f.type == "money"}
    paper = [filed_from_entries("1040", lines | {k: v for k, v in amounts(first).items() if k in lines}, filing_status="single")]
    if rows is not None:
        blank = {f.line: 0 for f in federal_pack("sched_b", 2025).fields if f.type == "money"}
        paper.append(filed_from_entries("sched_b", blank | {f"interest_{n}.amount": a for n, a in enumerate(rows, 1)} | {"2": reported, "4": reported}))
    paper = combine(paper)
    assert paper.ok and amounts(first).get("2b", 0) == reported
    given = CheckupFacts(year=2025, facts=facts, residency=facts.residency, documents=facts.documents, married=False)
    refund = amounts(first).get("34", 0)

    def draft(**more):
        told = FilingHistory(**{"filed_on": date(2026, 3, 2), "irs_changed": False, "amended_before": False, "extended": False, "abroad": False,
                                "disaster": False, "refund_received": refund, "payments": [], "abroad_before": "no", **more})
        draft.found = checkup(paper, given, history=told, today=TODAY)
        return amendment_draft(draft.found, paper, told)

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
    (1850, {"schedule_not_given"}, "Taxable interest (line 2b): $1,850 on the original return. It should be $1,762."),
])
def test_whatever_was_reported_earlier_years_and_form_8938_matter(reported, codes, sentence):
    found, draft = sent(reported, us("500"), bank("9000"))
    assert set(named(found)) == codes and interest_abroad_in_doubt(found)
    assert why(draft()) == [sentence]
    assert [m.code for m in draft(abroad_before=None).missing] == ["abroad_before_unknown"]
    assert [m.code for m in draft(abroad_before="yes").missing] == ["abroad_before_not_covered"]
    # 420,000 / 6.998 = 60,018 dollars on December 31, over 50,000.
    _, draft = sent(reported, us("500"), bank("9000", "420000"))
    assert [m.code for m in draft().missing] == ["form_8938_unknown"]
    for answer in ("no", "not_sure"):
        assert [(m.code, m.params) for m in draft(form_8938_sent=answer).missing] == [("form_8938_left_out", {"said": answer})]
    assert why(draft(form_8938_sent="yes")) == [sentence]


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
    lines = {f.line: 0 for f in federal_pack("f1040nr", 2025).fields if f.type == "money"} | dict.fromkeys(("1a", "1z", "9", "11a", "11b", "15"), 68000)
    paper = combine([filed_from_entries("1040-NR", lines, filing_status="single")])
    found = checkup(paper, CheckupFacts(year=2025, facts=facts, residency=facts.residency, documents=facts.documents, married=False), today=TODAY)
    assert not found.line_diffs and interest_abroad_in_doubt(found)
    told = FilingHistory(filed_on=date(2026, 3, 2), irs_changed=False, amended_before=False, extended=False, abroad=False, disaster=False,
                         refund_received=0, payments=[], abroad_before="no")
    draft = amendment_draft(checkup(paper, CheckupFacts(year=2025, facts=facts, residency=facts.residency, documents=facts.documents, married=False),
                                    history=told, today=TODAY), paper, told)
    assert draft.missing == [] and "As a U.S. resident I also report interest of $1,262 from a bank account in China." in draft.explanation


# ── another exchange rate ────────────────────────────────────────────────────
@pytest.mark.parametrize(("interest", "currency", "reported", "average"), [
    # 16,000 / 7.129 = 2,244.35. At 7.25: 2,206.90. At 7.04: 2,272.73. At 6.998, the Treasury's rate of December 31: 2,286.37.
    ("16000", "CNY", 2207, 2244), ("16000", "CNY", 2273, 2244), ("16000", "CNY", 2286, 2244),
    # 400,000 / 87.133 = 4,590.68. At 85.5: 4,678.36.
    ("400000", "INR", 4678, 4591)])
def test_another_posted_rate_is_no_mistake(interest, currency, reported, average):
    for highest in ("300000", "900000"):  # yuan: 900,000 / 6.998 = 128,608 dollars, over the limits of Form 8938
        found, draft = sent(reported, bank(interest, highest, currency=currency))
        assert found.other_rate == "used" and not found.line_diffs and not interest_abroad_in_doubt(found)
        assert found.computed.forms["f1040"]["2b"].amount == reported and found.totals.code == "no_difference"
        assert [(n.code, n.params) for n in found.totals.notes] == [("other_rate_used", {"on_return": reported, "expected": average})]
        assert next(c for c in found.document_checks if c.check == "interest").code == "matches"
        assert [m.code for m in draft(abroad_before=None).missing] == ["nothing_to_correct"]


@pytest.mark.parametrize("reported", [2133, 2353])  # at 7.50 and 6.80, which nobody posted in 2025
def test_no_posted_rate_explains_such_an_amount(reported):
    found, draft = sent(reported, bank("16000"))
    assert found.other_rate is None and interest_abroad_in_doubt(found)
    assert why(draft()) == [f"Taxable interest (line 2b): ${reported:,} on the original return. It should be $2,244."]


def test_dollars_have_no_other_rate():
    found, _ = sent(2207, bank("2244", currency="USD"))
    assert found.other_rate is None and interest_abroad_in_doubt(found)


def test_another_rate_and_a_forgotten_us_form():
    # 2,207 as above, without the 500 dollars of the bank in the U.S.
    found, draft = sent(2207, us("500"), bank("16000"))
    assert found.other_rate == "used" and found.computed.forms["f1040"]["2b"].amount == 2707
    assert named(found) == {"other_interest_left_out": {"amount": 500, "documents": ["d1"]}} and not interest_abroad_in_doubt(found)
    assert why(draft(abroad_before=None)) == ["Taxable interest of $500 from a Form 1099-INT was left off the original return."]


def test_a_missing_paper_that_explains_it_too_is_asked_about():
    # 2,244 + 37 = 2,281. 2,244 on the return: the 37 are missing, or 16,000 yuan were 2,207, at 7.25.
    found, draft = sent(2244, us("37"), bank("16000", "900000"))
    assert found.other_rate == "asked" and not interest_abroad_in_doubt(found)
    assert [m.code for m in draft(abroad_before=None).missing] == ["interest_in_full_unknown"]
    assert [m.code for m in draft(interest_in_full=True).missing] == ["nothing_to_correct"] and draft.found.other_rate == "used"
    assert why(draft(interest_in_full=False)) == ["Taxable interest of $37 from a Form 1099-INT was left off the original return."]
    assert draft.found.other_rate is None


def test_the_answer_that_interest_is_missing_counts_more_than_a_rate():
    _, draft = sent(2207, bank("16000"))
    assert [m.code for m in draft(interest_in_full=False, abroad_before=None).missing] == ["abroad_before_unknown"]


def test_the_rows_of_schedule_b_say_whether_a_paper_is_missing():
    # The same amounts as above. Two rows: every paper is there, one at another rate. One row: the bank in the U.S. is missing.
    assert sent(2244, us("37"), bank("16000"), rows=[37, 2207])[0].other_rate == "used"
    found, _ = sent(2244, us("37"), bank("16000"), rows=[2244])
    assert found.other_rate is None and set(named(found)) == {"other_interest_left_out"}


# ── the rows of Schedule B ───────────────────────────────────────────────────
@pytest.mark.parametrize(("papers", "reported", "rows"), [
    ([us("500"), bank("9000")], 1762, [1262, 500]),
    # 4,000 / 7.129 = 561.09, and 1,262.45: together 1,823.54.
    ([bank("9000"), bank("4000")], 1824, [561, 1262]),
    ([us("500"), us("700")], 1200, [700, 500]), ([us("900"), us("800")], 1700, [800, 900])])
def test_nothing_prescribes_the_order_of_the_payers(papers, reported, rows):
    accounts = {} if any(kind == INTEREST for kind, *_ in papers) else {"foreign_accounts": False}
    found, draft = sent(reported, *papers, rows=rows, **accounts)
    assert not found.line_diffs
    assert [m.code for m in draft().missing] == ["nothing_to_correct"]


def test_one_of_three_banks_has_no_row():
    # 500 + 1,262.45 + 3,921 / 7.129 = 550.01: 2,312.46. The return has the last and the first.
    found, draft = sent(1050, us("500"), bank("9000", "50000"), bank("3921", "50000"), rows=[550, 500])
    assert not [d for d in found.line_diffs if d.line.startswith("interest_")]
    assert why(draft()) == ["I left out interest of $1,262 (9,000.00 CNY at 7.129) from a bank account in China. The corrected return includes it, "
                            "with Schedule B."]


def test_a_row_with_another_amount_goes_by_the_name_of_the_payer():
    found, draft = sent(1500, us("500"), bank("9000"), rows=[1000, 500])
    assert [d.as_filed for d in found.line_diffs if d.line.startswith("interest_")] == [1000]
    assert why(draft()) == ["Schedule B, line 1, Payer 2 (China): $1,000 on the original return. It should be $1,262."]


def test_where_two_rows_differ_no_payer_is_named():
    # Both are wrong and the sum is right, so nobody can say which row is which.
    found, _ = sent(1762, us("500"), bank("9000"), rows=[900, 862])
    assert {d.line: d.as_filed for d in found.line_diffs} == {"interest_1.amount": 862, "interest_2.amount": 900}
    assert [_payer_row(found, d) for d in found.line_diffs] == ["Schedule B, line 1"] * 2
