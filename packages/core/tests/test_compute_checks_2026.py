"""What three independent checks of the 2026 calculator found, each worked by hand from the text it is quoted from. Four of the
rules hold for 2025 in the same words and are tested for it here too, on returns worked by hand. All data is invented."""

import pytest
import test_compute_abroad_2026 as abroad
import test_compute_common as common
import test_compute_nonresident as nonresident
from test_compute_abroad_2026 import gave
from test_compute_common import HEAD, HOME, JOINT, amounts, child, codes, form, of, some, w2
from test_compute_facts import WORK, alien, on_the_filing_day, plain_2026, save  # noqa: F401 - a fixture
from test_compute_facts import a as told
from test_compute_paystubs import GOES_ON, STUB, answered, saved  # noqa: F401 - a fixture
from test_compute_residents_2026 import ALL_MONEY, HOUSE, NUMBER, computed, facts, noted, paid
from test_compute_return_2026 import computed as plain_return
from test_compute_return_2026 import facts as plain_facts

import hand_cases
from taxfill_core.calc import eitc
from taxfill_core.compute_return import compute_return

NOBODY_SAID = "main_home_not_answered"
SOLD = {"sales_adjustments": False, "sold_employer_stock": False, "eic_child_of_another": False, "eic_disallowed_before": False, "main_home_in_us": True,
        "citizen_or_qualified_alien": True}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def of_2025(given):
    return given.model_copy(update={"year": 2025})


def computed_2025(*documents, **said):
    done = compute_return(common.facts(*documents, **said))
    hand_cases.check_inputs(done)
    return done


def ticked(done, form="f1040"):
    return "main_home_in_us" in done.boxes[form]


# ── the box beside the address ───────────────────────────────────────────────
@pytest.mark.parametrize("mine, spouse, box, open_", [
    (True, True, True, False), (True, False, False, False), (False, True, False, False),
    (True, None, False, True), (None, True, False, True), (None, None, False, True),
    (False, None, False, False), (None, False, False, False)])  # one "no" settles it, whatever the other would say
def test_the_main_home_of_both(mine, spouse, box, open_):
    # Form 1040 (2025) and (2026), p. 1: "Check here if your main home, and your spouse's if filing a joint return, was in the
    # U.S. for more than half of" the year. The instructions of 2025 say so on pp. 6 and 13.
    given = facts(w2("60000", "5000"), w2("40000", "3000", "spouse"), status=JOINT,
                  **{"main_home_in_us": mine, "spouse.main_home_in_us": spouse})
    for done in (compute_return(given), compute_return(of_2025(given))):
        assert ticked(done) is box and (NOBODY_SAID in {n.code for n in done.notes}) is open_


@pytest.mark.parametrize("papers", [(w2("68000", "6800"),), (w2("68000", "6800"), form("1099-INT", b1="60"))])
@pytest.mark.parametrize("said, box, open_", [(True, True, False), (False, False, False), (None, False, True)])
def test_the_main_home_of_one(said, box, open_, papers):
    # The box is not only for somebody with a credit in reach: "If your main home ... was in the U.S. for over half of 2025, check
    # the box on the front of Form 1040" (Instructions for Form 1040 (2025), p. 6).
    given = facts(*papers, main_home_in_us=said, interest_adjustments=False)
    for done in (compute_return(given), compute_return(of_2025(given))):
        assert done.scope_id == ("resident_w2" if len(papers) == 1 else "resident_common")
        told = [n.params for n in done.notes if n.code == NOBODY_SAID]
        assert ticked(done) is box and told == ([{"questions": ["taxpayer.main_home_in_us"]}] if open_ else [])


@pytest.mark.parametrize("computed", [computed, computed_2025])
def test_a_child_says_it_for_a_single_parent_only(computed):
    here = {"kids": [child()], **of("each", 1, **HOME, lived_with_you_in_us=True), **common.NUMBERS, **common.EIC,
            "citizen_or_qualified_alien": True, "unlisted_child": False, "main_home_in_us": None}
    assert ticked(computed(w2("30000", "1000"), status=HEAD, married_at_year_end=False, **here))
    assert not ticked(computed(w2("30000", "1000"), status=JOINT, **here))


# ── Social Security tax over the limit ───────────────────────────────────────
def test_the_cents_of_a_couple_are_added_before_they_are_rounded():
    # 11,439.00 + 5,161.50 = 16,600.50 and 10,704.30 + 7,225.29 = 17,929.59, each less 11,439.00: 5,161.50 + 6,490.59 =
    # 11,652.09. Rounded one by one they are 5,162 + 6,491 = 11,653. "Include cents when adding the amounts and round off
    # only the total" (Instructions for Form 1040 (2026), draft, p. 26).
    papers = [w2(wages, "20000", owner, b3=taxed, b4=tax) for owner, wages, taxed, tax in (
        ("taxpayer", "184500", "184500", "11439.00"), ("taxpayer", "83250", "83250", "5161.50"),
        ("spouse", "172650", "172650", "10704.30"), ("spouse", "116537", "116537", "7225.29"))]
    assert some(computed(*papers, status=JOINT), "sched_3", "11") == (11652,)


@pytest.mark.parametrize("second_job, tax, excess, owed", [
    ("83250", "5161.50", 10323, 22125), ("40006.50", "2480.40", 4961, None)])
def test_the_cents_of_a_couple_in_2025(second_job, tax, excess, owed):
    # The most of 2025 is 10,918.20, and "figure this amount separately for you and your spouse" (Instructions for Form 1040
    # (2025), p. 117). Each has it from one job, and the tax of the second job is too much: 2 x 5,161.50 = 10,323.00, not
    # 2 x 5,162, and 2 x 2,480.40 = 4,960.80, not 2 x 2,480. Cents are added first (p. 23).
    papers = [w2(wages, "20000", owner, b4=held) for owner in ("taxpayer", "spouse")
              for wages, held in (("176100", "10918.20"), (second_job, tax))]
    done = computed_2025(*papers, status=JOINT)
    assert some(done, "sched_3", "11", "15") == (excess, excess)
    if owed:
        # Wages 518,700 less 31,500: 487,200. Tax 2,385 + 8,772 + 24,145 + 45,096 + 32% of 92,600 = 110,030. Additional
        # Medicare Tax 0.9% of 268,700 = 2,418. 112,448 less 80,000 withheld and 10,323.
        assert some(done, "f1040", "1a", "15", "16", "23", "24", "25d", "31", "33", "37") == (
            518700, 487200, 110030, 2418, 112448, 80000, excess, 90323, owed)


# ── gifts on Form 1040-NR above 20% of the income ────────────────────────────
@pytest.mark.parametrize("wages, gifts, counted", [("4000", "1000", 1000), ("3000", "1000", 1000), ("1000", "900", 600)])
def test_a_small_income_and_a_gift_on_line_12b(wages, gifts, counted):
    # Line 12b: up to 1,000 of money to public charities, and 60% of the income at most, IRC 170(b)(1)(G)(i). The limits
    # from 20% on are those of other gifts. On Schedule A the same gifts are 0.5% of the income less.
    given = abroad.facts("Germany", nonresident.w2(b1=wages, b2="100"), **gave(gifts))
    assert some(abroad.computed(given), "f1040nr", "12a", "12b", "14") == (None, counted, counted)
    assert nonresident.codes(of_2025(given)) == {"charity_limit_not_covered"}  # there only Schedule A takes gifts


def test_gifts_above_20_percent_that_schedule_a_would_deduct():
    # 4,000 and a gift of 2,000: Schedule A would have 1,980 of it, more than line 12b, and its limits are not worked here.
    given = abroad.facts("Germany", nonresident.w2(b1="4000", b2="100"), **gave("2000"))
    assert nonresident.codes(given) == {"charity_limit_not_covered"}


# ── the row in which the earned income credit ends ───────────────────────────
@pytest.mark.parametrize("children, status, first, end, credit", [
    (0, "single", 19500, 19540, 2), (0, JOINT, 26800, 26820, 1), (1, HEAD, 51550, 51593, 3), (1, JOINT, 58850, 58863, 1),
    (2, HEAD, 58600, 58629, 3), (2, JOINT, 65850, 65899, 5), (3, HEAD, 62950, 62974, 2), (3, JOINT, 70200, 70244, 5)])
def test_the_notes_under_the_eic_table(children, status, first, end, credit):
    # Publication 1040 (2026), pp. 19 and 24 to 27: "at least $19,500 but less than $19,540, ... your credit is $2. If the
    # amount ... is $19,540 or more, you can't take the credit."
    def due(earned, agi=None):
        return eitc(earned, agi or earned, children, status, 2026).eitc
    assert (due(first), due(end - 1), due(end), due(end + 5)) == (credit, credit, 0, 0) and due(first - 1) > credit
    # EIC Worksheet A, line 5: look up the adjusted gross income too, and take the smaller.
    assert due(first - 3000, first) == credit and due(first - 3000, end) == 0


def test_the_last_row_on_a_return():
    said = {"ssn_valid_for_work": True, "main_home_in_us": True, "eic_child_of_another": False, "eic_disallowed_before": False,
            "citizen_or_qualified_alien": True}
    assert some(plain_return(("19510", "400"), **said), "f1040", "27a") == (2,)
    assert "27a" not in amounts(plain_return(("19540", "400"), **said))


@pytest.mark.parametrize("wages, credit, refund", [("50399", 9, 2336), ("50410", 3, 2330), ("50433", 3, 2324), ("50434", None, 2321)])
def test_the_last_row_on_a_return_of_2025(wages, credit, refund):
    # A parent with one child, 3,000 withheld. "At least $50,400 but less than $50,434, and you have one qualifying child ...,
    # your credit is $3. If the amount ... is $50,434 or more, ... you can't take the credit" (Instructions for Form 1040
    # (2025), p. 57). Wages of 50,410 less 23,625: 26,785. Tax Table row 26,750, head of household: 1,700 + 12% of 9,775 =
    # 2,873, less 2,200 for the child: 673. 3,000 + 3 - 673 = 2,330. The row before, p. 56: 9. From 50,425 on the tax is 679.
    here = {"kids": [child()], **of("each", 1, **HOME, lived_with_you_in_us=True), **common.EIC, **NUMBER,
            "credits_disallowed_before": False, "married_at_year_end": False}
    done = computed_2025(w2(wages, "3000"), status=HEAD, **here)
    assert some(done, "f1040", "27a") == (credit,) and done.outcome.amount == refund


def test_the_last_row_without_a_child_in_2025():
    # A couple, p. 53: "at least $26,200 but less than $26,214, ... your credit is $1". No tax below 31,500.
    done = computed_2025(w2("26205", "300"), status=JOINT, **common.EIC, **common.NUMBERS, **{"spouse.main_home_in_us": True})
    assert some(done, "f1040", "15", "27a", "33", "34") == (0, 1, 301, 301)


@pytest.mark.parametrize("wages, interest, status, credit, box", [
    ("19099", None, "single", 2, False), ("19100", None, "single", None, True), ("19103", None, "single", None, True),
    ("19104", None, "single", None, False), ("19101", "1", "single", None, True), ("15000", "4100", "single", None, False),
    ("57549", None, JOINT, 5, False), ("57550", None, JOINT, None, True), ("57553", None, JOINT, None, True),
    ("57554", None, JOINT, None, False), ("50000", "7550", JOINT, None, False)])
def test_a_note_of_0_dollars_checks_line_27c(wages, interest, status, credit, box):
    # EIC Worksheet A of 2025, line 2, the table on the earned income: "If line 2 is zero, ... You can't take the credit. Check the
    # box on Form 1040 or 1040-SR, line 27c" (p. 46). Two notes say $0: "at least $19,100 but less than $19,104", no child
    # (p. 52), and "at least $57,550 but less than $57,554", a couple with one child (p. 58). The rows before them:
    # 649 - 7.65% x (19,075 - 10,620) = 2 and 4,328 - 15.98% x (57,525 - 30,470) = 5. From the end on, Step 1 (p. 40) names no
    # box. Nor does line 5, the table on the adjusted gross income: 15,000 of wages have 312 on line 2, and 50,000 have 1,203.
    kids = {"kids": [child()], **of("each", 1, **HOME, lived_with_you_in_us=True), **common.NUMBERS,
            "spouse.main_home_in_us": True} if status == JOINT else NUMBER
    papers = [w2(wages, "500"), *([form("1099-INT", b1=interest)] if interest else [])]
    done = computed_2025(*papers, status=status, interest_adjustments=False, foreign_trust=False, **common.EIC, **kids)
    assert some(done, "f1040", "27a") == (credit,) and ("27c" in done.boxes["f1040"]) is box


# ── itemized deductions beside a negative income ─────────────────────────────
def loss(year=2026):
    """9,000 lost on shares held a short time. 3,000 of it counts."""
    return common.sale(-9000, long=False, **{"1b": f"01/02/{year}", "1c": f"06/03/{year}"})


def test_a_negative_income_takes_nothing_from_state_tax_and_mortgage_interest():
    # A loss of 3,000 beside wages of 2,000: line 11b is -1,000. No line of Schedule A that is filled reads it. 20,000 of
    # interest is more than 16,100.
    said = {**paid(mortgage_interest=20000), **HOUSE, **NUMBER, **SOLD}
    done = compute_return(facts(w2("2000", "100"), loss(), **said))
    assert some(done, "f1040", "11b", "12e", "15", "16") == (-1000, 20000, 0, 0)
    assert some(done, "sched_a", "8a", "10", "18") == (20000, 20000, 20000)
    # 2025: 20,000 is more than 15,750, and Schedule A ends on line 17. EIC Table row 2,000: 2,025 x 7.65% = 155 (p. 49).
    done = computed_2025(w2("2000", "100"), loss(2025), **said)
    assert some(done, "f1040", "7a", "11b", "12e", "15", "16", "27a", "33", "34") == (-3000, -1000, 20000, 0, 0, 155, 255, 255)
    assert some(done, "sched_a", "8a", "8e", "10", "17") == (20000, 20000, 20000, 20000)


@pytest.mark.parametrize("year, standard", [(2025, 15750), (2026, 16100)])
@pytest.mark.parametrize("item, amount, refuses", [
    ("state_local_tax", 9000, False), ("charity", 9000, False), ("medical", 9000, False), ("charity", 17000, True),
    ("medical", 17000, True)])
def test_each_item_counts_once_beside_the_standard_deduction(item, amount, refuses, year, standard):
    given = facts(w2("2000", "100"), loss(year), **paid(**{item: amount}), **ALL_MONEY, **NUMBER, **SOLD).model_copy(
        update={"year": year})
    if refuses:  # 7.5% of it is no floor for medical costs, and Pub 526 (2025), p. 27, sends all of the gifts to later years
        assert "itemized_deductions_not_covered" in codes(given)
    else:
        assert some(compute_return(given), "f1040", "12e", "15") == (standard, 0)


# ── before the employers send the forms ──────────────────────────────────────
def test_in_december_the_question_is_about_the_job():
    # Everybody would say "no" to "is a Form W-2 missing?", and be told that this is a year without pay.
    for given, codes_of in ((plain_facts(), codes), (abroad.facts("Brazil"), nonresident.codes)):
        def told_about(said, given=given, codes_of=codes_of):
            return codes_of(given.model_copy(update={"answers": {**given.answers, "taxpayer.any_job": said}}))
        assert told_about(True) == {"pay_paper_missing"} and told_about(False) == {"pay_without_w2_not_covered"}
        assert codes_of(given) & {"any_job", "any_w2", "question_open"} in ({"any_job"}, {"question_open"})


@pytest.mark.parametrize("item, w2_note, stub_note", [
    ("overtime_pay", "overtime_not_on_the_w2", "overtime_on_the_w2_to_come"),
    ("tip_income", "tips_not_on_the_w2", "tips_on_the_w2_to_come")])
def test_a_pay_stub_has_no_code_for_tips_or_overtime(saved, item, w2_note, stub_note):  # noqa: F811
    profile, interview = plain_2026()
    interview["return_answers"]["taxpayer.other_items"] = [item]
    ws, id_ = saved(profile, interview, "paystub", **STUB)
    told_with_it = {n.code for n in compute_return(answered(ws, id_, **GOES_ON).facts).notes}
    assert stub_note in told_with_it and w2_note not in told_with_it
    # A Form W-2 without the code is another matter.
    assert [code for code, _ in noted(computed(w2("60000", "5000"), other_items=[item]))] == [w2_note]


# ── state tax and gifts in the minimum tax ───────────────────────────────────
@pytest.mark.parametrize("year", [2025, 2026])
def test_the_taxes_of_schedule_a_decide_the_minimum_tax(year):
    # Form 6251 line 2a adds the taxes of Schedule A line 7 back. A parent with one child, 240,000 of wages, and 40,000 of
    # state tax (2026, at 28% above the exemption of 90,100: 38,974, and the regular tax is 38,787. 2025: 39,494 and 39,324).
    # At 250,000 the regular tax is the larger.
    def given(wages):
        return facts(w2(wages, "60000", b3="176100", b4="10918.20"), status=HEAD, married_at_year_end=False, kids=[child()],
                     **of("each", 1, **HOME), **paid(state_local_tax=40000), **NUMBER,
                     credits_disallowed_before=False).model_copy(update={"year": year})
    assert "alternative_minimum_tax_not_covered" in codes(given("240000"))
    assert amounts(compute_return(given("250000")))["12e"] == 40000


def test_gifts_beside_the_standard_deduction_are_not_added_back():
    # 210,000 of wages, 350,000 of long-term gain, a gift of 1,000 on line 12f. Regular tax 91,394. The tentative minimum tax
    # is 91,084, and with the gift added back it would be 91,474. Form 6251 (2026) line 2a has the standard deduction alone.
    done = computed(w2("210000", "90000", b3="184500", b4="11439"), form("1099-DIV", b1a="0", b2a="350000"),
                    dividend_adjustments=False, **paid(charity=1000), **ALL_MONEY)
    assert some(done, "f1040", "11b", "12e", "12f", "16") == (560000, 16100, 1000, 91394)


# ── the rest ─────────────────────────────────────────────────────────────────
def test_2025_has_no_box_14b():
    # The occupation code is new on the Form W-2 of 2026. On this form of 2025 the interest leads to the wider scope.
    papers = w2("60000", "5000", b14b="101"), form("1099-INT", b1="100")
    assert "box_not_covered" in codes(common.facts(*papers, interest_adjustments=False))


def test_a_green_card_that_begins_after_today(save):  # noqa: F811
    profile, interview = plain_2026()
    alien(profile, interview, [("H-1B", None, "2020-01-10", None)])
    profile["identity"] |= {"us_person": told(True), "lpr_start": told("2027-03-01")}
    interview["us_status"] = {"taxpayer": "green_card"}
    said, _, offered = on_the_filing_day(save, profile, interview)  # on February 1
    assert (said, offered) == (None, True) and WORK == "taxpayer.citizen_or_work_authorized"
