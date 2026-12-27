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


def sent(reported, *entries, rows=None, shared=(), **said):
    """(the checkup, the draft) of a return with this interest on line 2b, from whatever paper. ``rows``: the amounts on line 1 of its
    Schedule B, in this order; None: it had none. ``shared``: the accounts in both names, which count in full here."""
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
    given = CheckupFacts(year=2025, facts=facts, residency=facts.residency, documents=facts.documents, married=False,
                         shared_accounts=list(shared))
    refund = amounts(first).get("34", 0)

    def draft(**more):
        told = FilingHistory(**{"filed_on": date(2026, 3, 2), "irs_changed": False, "amended_before": False, "extended": False, "abroad": False,
                                "disaster": False, "refund_received": refund, "payments": [], "abroad_before": "no", **more})
        draft.found = checkup(paper, given, history=told, today=TODAY)
        return amendment_draft(draft.found, paper, told)

    return checkup(paper, given, today=TODAY), draft


def test_a_number_of_yuan_on_the_return_as_dollars():
    """9,000 yuan are 1,262 dollars. The return has 9,000 on its row, or the person typed the 1,262 dollars of the return as yuan: 177."""
    for typed, reported, right in (("9000", 9000, 1262), ("1262", 1262, 177)):
        found, _ = sent(reported, bank(typed), rows=[reported])
        assert found.computed.forms["f1040"]["2b"].amount == right
        assert named(found)["same_number_in_dollars"] == {"amount": reported, "currency": "CNY", "documents": ["d1"]}
        assert [d.line for d in found.line_diffs for r in d.reasons if r.code == "same_number_in_dollars"] == ["interest_1.amount"]
        found, _ = sent(reported, bank(typed))  # without a Schedule B only line 2b has it
        assert [d.line for d in found.line_diffs for r in d.reasons if r.code == "same_number_in_dollars"] == ["2b"]


def test_the_same_number_beside_other_interest():
    """300 of a bank in the U.S. and 9,000 yuan: 9,300 on line 2b. Two banks abroad with 2,000 and 3,000 yuan: 5,000."""
    found, _ = sent(9300, us("300"), bank("9000"))
    assert named(found)["same_number_in_dollars"] == {"amount": 9000, "currency": "CNY", "documents": ["d2"]}
    found, _ = sent(5000, bank("2000"), bank("3000"))
    assert named(found)["same_number_in_dollars"] == {"amount": 5000, "currency": "CNY", "documents": ["d1", "d2"]}


def test_the_same_number_where_other_interest_is_missing_too():
    """9,000 on line 2b, and beside the 9,000 yuan 500 of a bank in the U.S., or 3,000 yuan of a second bank, that the return lacks."""
    for other in (us("500"), bank("3000")):
        found, _ = sent(9000, bank("9000"), other)
        assert named(found)["same_number_in_dollars"] == {"amount": 9000, "currency": "CNY", "documents": ["d1"]}


def test_half_of_an_account_in_both_names():
    """9,000 yuan are 1,262.45 dollars, and 3,000 are 420.81: halves of 631.23 and 210.41, 841.63 together. The first case has an own
    account of 3,000 yuan beside the joint one, in full. The row of Schedule B is short, and not the lines that add it up."""
    joint = {"amount": 631, "documents": ["d1"]}
    for reported, rows, shared, said in (
            (1052, None, ["d1"], joint), (1052, [631, 421], ["d1"], joint),
            (842, None, ["d1", "d2"], {"amount": 841, "documents": ["d1", "d2"]}), (1052, None, [], None), (900, None, ["d1"], None)):
        found, _ = sent(reported, bank("9000"), bank("3000"), rows=rows, shared=shared)
        assert named(found).get("half_of_joint_account") == said, (reported, rows)
        if said:
            assert [d.line for d in found.line_diffs for r in d.reasons if r.code == "half_of_joint_account"] == ["interest_1.amount" if rows else "2b"]


def test_what_is_no_number_of_another_currency():
    """Another amount, an account in dollars, interest that was left out, and a bank whose difference is a dollar or two."""
    for reported, entry in ((1500, bank("9000")), (500, bank("400", currency="USD")), (0, bank("9000")), (2, bank("2"))):
        assert "same_number_in_dollars" not in named(sent(reported, entry)[0])


def test_part_ii_has_the_two_amounts_as_before():
    """1,262 instead of 9,000: the sentence of Part II does not guess how it came about."""
    _, draft = sent(9000, bank("9000"), rows=[9000])
    assert why(draft()) == ["Schedule B, line 1, Payer 1 (China): $9,000 on the original return. It should be $1,262."]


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
    # 2,207 as above, without the 500 dollars of the bank in the U.S. The only row of Schedule B is the bank abroad.
    found, draft = sent(2207, us("500"), bank("16000"), rows=[2207])
    assert found.other_rate == "used" and found.computed.forms["f1040"]["2b"].amount == 2707
    assert named(found) == {"other_interest_left_out": {"amount": 500, "documents": ["d1"]}} and not interest_abroad_in_doubt(found)
    assert why(draft(abroad_before=None)) == ["Taxable interest of $500 from a Form 1099-INT was left off the original return."]


@pytest.mark.parametrize(("reported", "papers", "right"), [
    (2207, [us("500"), bank("16000")], 2744),    # 2,244.35 + 500
    # 23,785 / 7.129 = 3,336.37. 55 for the 558 of the U.S. form: 3,391, which 23,785 yuan are at 7.014.
    (3391, [us("558"), bank("23785")], 3894)])
def test_without_schedule_b_no_form_is_said_to_be_missing_beside_another_rate(reported, papers, right):
    found, draft = sent(reported, *papers)
    assert found.other_rate is None and found.computed.forms["f1040"]["2b"].amount == right
    assert why(draft()) == [f"Taxable interest (line 2b): ${reported:,} on the original return. It should be ${right:,}."]


def test_without_schedule_b_a_wrong_us_amount_is_asked_about():
    # 70,000 / 7.129 = 9,819.05. 150 for the 500 of the U.S. form: 9,969. With the 500 it would be a rate of 7.393.
    found, draft = sent(9969, us("500"), bank("70000"))
    assert found.other_rate == "asked" and [m.code for m in draft(abroad_before=None).missing] == ["interest_in_full_unknown"]
    assert [m.code for m in draft(interest_in_full=True).missing] == ["nothing_to_correct"]
    assert why(draft(interest_in_full=False)) == ["Taxable interest (line 2b): $9,969 on the original return. It should be $10,319."]


def test_a_missing_paper_that_explains_it_too_is_asked_about():
    # 2,244 + 37 = 2,281. 2,244 on the return: the 37 are missing, or 16,000 yuan were 2,207, at 7.25.
    found, draft = sent(2244, us("37"), bank("16000", "900000"))
    assert found.other_rate == "asked" and not interest_abroad_in_doubt(found)
    assert not named(found).keys() & {"other_interest_left_out"}  # nobody has said yet that it is missing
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


@pytest.mark.parametrize(("yuan", "form", "rows", "right"), [
    ("70000", 500, [9819, 150], 10319), ("23785", 558, [55, 3336], 3894), ("40000", 1200, [5611, 1020], 6811),  # 40,000 / 7.129 = 5,610.89
    # At 7.25 the 16,000 yuan are 2,207, and the return keeps them.
    ("16000", 500, [2207, 50], 2707)])
def test_the_rows_of_the_banks_abroad_show_the_rate(yuan, form, rows, right):
    wrong = min(rows)
    found, draft = sent(sum(rows), us(str(form)), bank(yuan, "900000"), rows=rows)
    assert found.other_rate == ("used" if yuan == "16000" else None) and found.computed.forms["f1040"]["2b"].amount == right
    # Nothing from abroad is missing: no question about earlier years or Form 8938.
    assert not interest_abroad_in_doubt(found)
    text = why(draft(abroad_before=None))
    assert len(text) == 1 and text[0].endswith(f"${wrong:,} on the original return. It should be ${form:,}.")


@pytest.mark.parametrize(("papers", "reported", "rows", "rate"), [
    ([bank("9000"), bank("4000")], 1824, [1824], None), ([us("500"), bank("9000")], 1762, [300, 1262, 200], None),
    # 580.46 / 7.129 = 81.42 and 5,350.35 / 87.133 = 61.40. At 7.3 and 88.6: 79.52 and 60.39, 1,484.91 with the 1,345.
    ([us("1345"), bank("580.46"), bank("5350.35", "300000", "India", "INR")], 1484, [60, 80, 1345], "used"),
    ([us("1500")], 1500, [700, 800], None), ([us("900"), us("800")], 1700, [1700], None),
    # 12,565 / 7.129 = 1,762.52, and at 7.2: 1,250 + 495.14.
    ([bank("12565")], 1745, [1250, 495], "used"), ([us("500"), bank("12565")], 2245, [1250, 500, 495], "used"),
    # 9,000 and 4,000 at 7.2: 1,250 + 555.56.
    ([bank("9000"), bank("4000")], 1806, [1806], "used")])
def test_nothing_prescribes_how_many_rows_a_payer_has(papers, reported, rows, rate):
    accounts = {} if any(kind == INTEREST for kind, *_ in papers) else {"foreign_accounts": False}
    found, draft = sent(reported, *papers, rows=rows, **accounts)
    assert not found.line_diffs and found.other_rate == rate and found.totals.difference == 0
    assert [m.code for m in draft(abroad_before=None).missing] == ["nothing_to_correct"]


def test_one_row_that_is_one_bank_or_two_is_asked_about():
    # 56,289.25 / 7.129 = 7,895.81 and 974.75 / 7.129 = 136.73. 7,813 is the first at 7.2046, or both at 7.329.
    found, draft = sent(7813, bank("56289.25"), bank("974.75", "50000"), rows=[7813])
    assert found.other_rate == "asked" and [m.code for m in draft(abroad_before=None).missing] == ["interest_in_full_unknown"]


def test_a_bank_that_has_a_row_is_never_the_one_that_was_left_out():
    # 3,585.89 / 7.129 = 503.00, and 558 - 55 = 503 too.
    found, draft = sent(558, us("558"), bank("3585.89"), rows=[503, 55])
    assert "foreign_interest_left_out" not in named(found) and not interest_abroad_in_doubt(found)
    assert why(draft(abroad_before=None))[0].endswith("$55 on the original return. It should be $558.")
    # 14,128.12 / 87.133 = 162.14, and at 88.856 it is 159, as much as one of the U.S. forms: nobody can say which of them is there.
    found, draft = sent(2438, us("2279"), us("159"), bank("14128.12", "700000", "India", "INR"), rows=[159, 2279])
    assert not {"foreign_interest_left_out", "other_interest_left_out"} & set(named(found))


INDIA = bank("100000", "700000", "India", "INR")
ALPHA = "(China): $2,286 on the original return. It should be $2,244."
FORM_500 = "Taxable interest of $500 from a Form 1099-INT was left off the original return."


@pytest.mark.parametrize(("papers", "rows", "right", "first"), [
    # 16,000 / 6.998 = 2,286.37 on the return, and 2,244.35 here. With the 1,262.45 of the 9,000 yuan: 3,506.80.
    ([bank("9000", "50000")], [2286], 3507, ["$1,262 (9,000.00 CNY at 7.129) from a bank account in China"]),
    ([us("500"), bank("9000", "50000")], [2286, 500], 4007, ["$1,262 (9,000.00 CNY at 7.129) from a bank account in China"]),
    ([us("500"), bank("9000", "50000")], [2286], 4007, ["$1,262 (9,000.00 CNY at 7.129) from a bank account in China", FORM_500]),
    # 100,000 / 87.133 = 1,147.67.
    ([INDIA], [2286], 3392, ["$1,148 (100,000.00 INR at 87.133) from a bank account in India"])])
def test_a_bank_that_was_left_out_beside_another_rate_is_named_first(papers, rows, right, first):
    found, draft = sent(sum(rows), *papers, bank("16000", "50000"), rows=rows)
    assert found.other_rate is None and found.computed.forms["f1040"]["2b"].amount == right and interest_abroad_in_doubt(found)
    text = why(draft())
    assert text[0] == f"I left out interest of {first[0]}. The corrected return includes it, with Schedule B."
    assert text[1:-1] == first[1:] and text[-1].startswith("Schedule B, line 1, Payer ") and text[-1].endswith(ALPHA)


def test_a_row_that_does_not_make_up_the_difference_does_not_stand_alone():
    # As above, and 463 for the 500 of the U.S. form: which of two papers the 463 are is not certain.
    found, draft = sent(2749, us("500"), bank("16000", "50000"), bank("9000", "50000"), rows=[463, 2286])
    assert not {"foreign_interest_left_out", "other_interest_left_out"} & set(named(found))
    row, line = why(draft())
    assert row.endswith(ALPHA) and line == "Schedule B, line 2: $2,749 on the original return. It should be $4,007."


def test_a_row_that_can_hold_a_us_form_too_is_asked_about():
    # 9,744.47 / 7.066 = 1,379.06. At 7.245 it is 1,344.99, and 1,379 with the 34 of the U.S. form. 112.54 / 7.129 = 15.79.
    papers = us("1268"), us("34"), bank("112.54", "50000"), bank("9744.47", "50000")
    found, draft = sent(2663, *papers, rows=[1379, 1268, 16])
    assert found.other_rate == "asked" and "other_interest_left_out" not in named(found)
    assert [m.code for m in draft(abroad_before=None).missing] == ["interest_in_full_unknown"]
    assert [m.code for m in draft(interest_in_full=True, abroad_before=None).missing] == ["nothing_to_correct"]
    # 1,268 + 34 + 15.79 + 1,366.88 = 2,684.67.
    assert why(draft(interest_in_full=False)) == ["Schedule B, line 2: $2,663 on the original return. It should be $2,685."]


def test_a_bank_that_can_be_one_of_two_joined_rows_is_not_named():
    # 149 + 350 are nearly the 500 of the U.S. form, but 149 are 13,225.01 rupees at 88.76 too. At 87.133: 151.78. 500 + 151.78 = 651.78.
    found, _ = sent(499, us("500"), bank("13225.01", "700000", "India", "INR"), rows=[149, 350])
    assert "foreign_interest_left_out" not in named(found) and found.computed.forms["f1040"]["2b"].amount == 652


def test_where_two_rows_differ_no_payer_is_named():
    # Both are wrong and the sum is right, so nobody can say which row is which.
    found, _ = sent(1762, us("500"), bank("9000"), rows=[900, 862])
    assert {d.line: d.as_filed for d in found.line_diffs} == {"interest_1.amount": 862, "interest_2.amount": 900}
    assert [_payer_row(found, d) for d in found.line_diffs] == ["Schedule B, line 1"] * 2
