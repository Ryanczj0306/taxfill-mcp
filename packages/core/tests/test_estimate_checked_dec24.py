"""What two independent checks of estimate_refund found (2026-12-24): residents, and the estimate beside the calculator.

Everybody is fictional. Every figure is worked by hand first; the comment beside it is that working, from the forms and the
instructions of its year. The Tax Table prints the tax at the middle of each row of $50, the EIC Table the credit at the
middle of each row of $50."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_facts_dec23 import CLAIMABLE, SUPPORTED, US, _amount, _ans, _child, _estimate, _figures, _filer, _living_in, _says, _spouse
from test_estimate_nonresidents_dec23 import arrival, in_us, nonresident, periods

from taxfill_core import residency
from taxfill_core.estimate import IncomeSnapshot, RetirementDistribution, W2Facts, estimate_refund
from taxfill_core.schemas.profile import Dependent, Immigration, ResidencyFacts, Spouse, VisaPeriod


def _w2(pay, withheld=0, *, box6=None, box5=None, employer="Mill"):
    """A Form W-2 with 1.45% in box 6, unless the test gives another amount."""
    box5 = pay if box5 is None else box5
    return W2Facts(employer=employer, box1=pay, box2=withheld, box3=min(box5, 100_000), box4=min(box5, 100_000) * 62 / 1000,
                   box5=box5, box6=round(box5 * 0.0145, 2) if box6 is None else box6)


def _forms(est):
    return " ".join(est.roadmap.returns_and_forms)


# ── Form 8959: the credit for Medicare tax withheld above 1.45% ──────────────
@pytest.mark.parametrize("year, status, pay, withheld, box6, tax, extra, refund", [
    # Form 8959 (2019), lines 19 to 22: 3,605 - 1.45% x 230,000 (3,335) = 270. 230,000 - 12,200 = 217,800: 46,628.50 + 35% x
    # 13,700 = 51,423.50. The additional tax: 0.9% x 30,000 = 270.
    (2019, "single", 230_000, 48_000, 3_605, 51_424, 270, -3_424),
    # 2020, a couple under its $250,000: no additional tax, but one employer withheld 0.9% of 10,000 = 90. 210,000 - 24,800 =
    # 185,200: 29,211 + 24% x 14,150 = 32,607.
    (2020, "married_filing_jointly", 210_000, 30_000, 3_135, 32_607, 0, -2_517),
    # 2022: 4,075 - 3,625 = 450. 250,000 - 12,950 = 237,050: 49,335.50 + 35% x 21,100 = 56,720.50. 0.9% x 50,000 = 450.
    (2022, "single", 250_000, 50_000, 4_075, 56_721, 450, -6_721),
])
def test_medicare_tax_withheld_above_the_regular_rate_is_credited_in_every_year(
    year, status, pay, withheld, box6, tax, extra, refund,
):
    spouse = _spouse() if status.startswith("married") else None
    est = _estimate(_filer(status, spouse=spouse), year, w2s=[_w2(pay, withheld, box6=box6)])
    assert _figures(est) == (refund,) * 3
    assert _amount(est, "income_tax") == tax and _amount(est, "additional_medicare_tax") == extra
    assert not _says(est, "Medicare", "NOT ESTIMATED")


def test_the_child_tax_credit_and_the_medicare_credit_of_2021():
    # Head of household, a child of 9, one job: 232,000 - 18,800 = 213,200: 46,385 + 35% x 3,800 = 47,715. Schedule 8812: the
    # $2,000 credit less 5% of 32,000 is 400. Form 8959: 0.9% x 32,000 = 288 of tax and 288 withheld (3,652 - 3,364).
    est = _estimate(_filer("head_of_household", _child("2012-02-02", lived_with_you=True)), 2021,
                    w2s=[_w2(232_000, 45_000, box6=3_652)])
    assert _figures(est) == (-2_315,) * 3


def test_the_rounding_of_box_6_alone_is_no_medicare_tax_withheld_above_the_rate():
    # Single, 68,724 with 996.50 in box 6: 1.45% is 996.498. Line 19 rounds to 997 and line 21 to 996, but nobody withheld a
    # dollar more, and nobody under $200,000 has to file the form. 68,724 - 15,750 = 52,974, row 52,950-53,000: 5,578.50 + 22%
    # x 4,500 = 6,568.50, so 6,569. 5,497 withheld.
    est = _estimate(_filer("single"), 2025, w2s=[_w2(68_724, 5_497, box6=996.50)])
    assert _figures(est) == (-1_072,) * 3
    assert "Form 8959" not in _forms(est) and _says(est, "Form 8959", "is $0 on these amounts.")
    # Two forms, 580.30 + 290.40 = 870.70 for 870.00: the same. 60,000 - 15,750 = 44,250: 5,075. 5,000 withheld.
    two = _estimate(_filer("single"), 2025, w2s=[_w2(40_000, 3_000, box6=580.30), _w2(20_000, 2_000, box6=290.40, employer="Dock")])
    assert _figures(two) == (-75,) * 3 and "Form 8959" not in _forms(two)
    # An employer that withheld too much is claimed on the form: 996.50 + 13.50 is 1,010, less 996.
    more = _estimate(_filer("single"), 2025, w2s=[_w2(68_724, 5_497, box6=1_010)])
    assert _figures(more) == (-1_058,) * 3 and "Form 8959" in _forms(more)


def test_a_couple_under_its_threshold_is_not_told_that_it_owes_additional_medicare_tax():
    # 2025, joint, one job of 212,300: under 250,000, so no additional tax; 0.9% x 12,300 = 110.70 was withheld. Line 19:
    # 3,189.05, so 3,189, less 3,078 (3,078.35) is 111. 212,300 - 31,500 = 180,800: 11,157 + 22% x 83,850 = 29,604. 30,000
    # withheld.
    joint = _filer("married_filing_jointly", spouse=_spouse())
    est = _estimate(joint, 2025, w2s=[_w2(212_300, 30_000, box6=3_189.05)])
    assert _figures(est) == (507,) * 3
    assert _says(est, "Form 8959", "is $0 on these amounts.", "is credited with your federal withholding")
    # Over the threshold the tax is in the figure, and the sentence says so.
    assert _says(_estimate(joint, 2025, w2s=[_w2(262_300, 50_000, box6=4_364.05)]), "Form 8959", "is in this figure.")


def test_only_a_deduction_that_counts_is_named_as_not_checked():
    # 2026, separate return: tips bring no deduction (IRC 224(f)), the interest on the car loan does. 50,000 - 16,100 - 3,000 =
    # 30,900, row 30,900-30,950: 1,240 + 12% x 18,525 = 3,463. 4,000 withheld. The spouse has no income and no deductions.
    income = dict(wages=50_000, federal_withholding=4_000, qualified_tips=5_000, car_loan_interest=3_000)
    separate = _estimate(_filer("married_filing_separately", spouse=_spouse(), spouses_lived_apart_all_year=False), 2026,
                         spouse=IncomeSnapshot(), **income)
    assert _figures(separate) == (537,) * 3
    assert _says(separate, "Not checked: that the car was new") and not _says(separate, "tipped occupations")
    # The joint return deducts both: 50,000 - 32,200 - 8,000 = 9,800, tax 983.
    joint = _estimate(_filer("married_filing_jointly", spouse=_spouse()), 2026, **income)
    assert _figures(joint) == (3_017,) * 3 and _says(joint, "Not checked: that the tips come from an occupation")


# ── cash gifts without itemizing in 2020 (Form 1040 line 10b) and 2021 (line 12b) ─
@pytest.mark.parametrize("year, status, income, gift, refund", [
    # 2020, above the AGI: 18,000 - 250 - 12,400 = 5,350, tax 538.
    (2020, "single", dict(wages=18_000, federal_withholding=700, charitable_cash_nonitemizer=250), -250, 162),
    # At most $150 on a separate return: 40,000 - 150 - 12,400 = 27,450: 987.50 + 12% x 17,600 = 3,099.50, so 3,100. If the
    # spouse itemizes, only the gift is left, and it still counts for somebody who itemizes nothing: 39,850, tax 4,588.
    (2020, "married_filing_separately", dict(wages=40_000, federal_withholding=4_000, charitable_cash_nonitemizer=300), -150, 900),
    # At most $300 on a joint return: 60,000 - 300 - 24,800 = 34,900: 1,975 + 12% x 15,175 = 3,796.
    (2020, "married_filing_jointly", dict(wages=60_000, federal_withholding=5_000, charitable_cash_nonitemizer=800), -300, 1_204),
    # Itemized deductions win only over the standard deduction and the gift together, 12,700. 47,300: 4,617.50 + 22% x 7,200 =
    # 6,201.50, so 6,202. 47,200: 6,180.
    (2020, "single", dict(wages=60_000, federal_withholding=7_000, charitable_cash_nonitemizer=300, itemized_deductions=12_650),
     -300, 798),
    (2020, "single", dict(wages=60_000, federal_withholding=7_000, charitable_cash_nonitemizer=300, itemized_deductions=12_800),
     0, 820),
    # 2021, below the AGI and $600 for a couple: 60,000 - 25,100 - 600 = 34,300: 1,990 + 12% x 14,425 = 3,721.
    (2021, "married_filing_jointly", dict(wages=60_000, federal_withholding=5_000, charitable_cash_nonitemizer=800), -600, 1_279),
    # 40,000 - 12,550 - 300 = 27,150: 995 + 12% x 17,225 = 3,062.
    (2021, "single", dict(wages=40_000, federal_withholding=4_000, charitable_cash_nonitemizer=300), -300, 938),
])
def test_cash_gifts_count_without_itemizing_in_2020_and_2021(year, status, income, gift, refund):
    spouse = _spouse() if status.startswith("married") else None
    est = _estimate(_filer(status, spouse=spouse, spouses_lived_apart_all_year=False), year, **income)
    assert _figures(est) == (-588 if status == "married_filing_separately" else refund, refund, refund)
    assert _amount(est, "nonitemizer_charitable_deduction") == gift
    assert _says(est, "cash gifts", "public charity" if gift else "itemizing is better here")
    assert not _says(est, "ignored for") and not _says(est, "2026")


def test_the_gift_of_2020_comes_off_before_the_worksheets_that_read_the_income():
    # Born 1950, benefits 20,000, an IRA payment of 20,000, a gift of 300. Social Security Benefits Worksheet (2020): line 5
    # 30,000, line 6 (with Form 1040 line 10b) 300, line 9 29,700 - 25,000 = 4,700, half is 2,350. AGI 20,000 + 2,350 - 300 =
    # 22,050, less 14,050 = 8,000: 802.50, so 803.
    est = _estimate(_filer("single", born="1950-06-01"), 2020, retirement_income_taxable=20_000, social_security_benefits=20_000,
                    federal_withholding=1_000, charitable_cash_nonitemizer=300)
    assert _amount(est, "taxable_social_security") == 2_350 and _amount(est, "agi") == 22_050
    assert _figures(est) == (197,) * 3
    # Student Loan Interest Deduction Worksheet (2020): line 3 has line 10b too. 75,300 - 300 = 75,000 is 5,000 over 70,000:
    # a third of 2,400 is lost, 1,600 left. 75,000 - 1,600 - 12,400 = 61,000: 4,617.50 + 22% x 20,900 = 9,215.50, so 9,216.
    loan = _estimate(_filer("single"), 2020, wages=75_300, federal_withholding=9_000, student_loan_interest_paid=2_400,
                     charitable_cash_nonitemizer=300)
    assert _amount(loan, "student_loan_interest_deduction") == -1_600 and _figures(loan) == (-216,) * 3


@pytest.mark.parametrize("year, country, itemized, gift, refund", [
    # Form 1040-NR (2021) line 12b: only a student from India with the standard deduction. 21,000 - 12,550 - 300 = 8,150:
    # 817.50, so 818. Without the gift 8,450: 848.
    (2021, "India", 12_550, -300, 1_100 - 818),
    # Form 1040-NR (2020) line 10b. 21,000 - 300 - 12,400 = 8,300: 833.
    (2020, "India", 12_400, -300, 1_100 - 833),
    # Anybody else itemizes a gift or has nothing for it. 21,000: 995 + 12% x 11,075 = 2,324.
    (2021, "Brazil", None, 0, 1_100 - 2_324),
])
def test_on_form_1040_nr_only_a_student_from_india_has_the_gift_of_2020_and_2021(year, country, itemized, gift, refund):
    est = estimate_refund(nonresident(country, year=year), year, IncomeSnapshot(
        wages=21_000, federal_withholding=1_100, charitable_cash_nonitemizer=300, itemized_deductions=itemized))
    assert _figures(est) == (refund,) * 3 and _amount(est, "nonitemizer_charitable_deduction") == gift
    assert _says(est, "cash gifts", "India", "deducted without itemizing" if gift else "not in this estimate")


# ── Form 8962 line 4: the federal poverty line of the home ───────────────────
ALASKAN = dict(wages=70_000, federal_withholding=8_000, aca_premiums=12_000, aca_slcsp=12_500, aca_aptc=5_000)


@pytest.mark.parametrize("year, status, states, income, refund", [
    # Draft Instructions for Form 8962 (2026), Table 1-2: 19,550 for one person in Alaska. 358% of it: 9.96% of 70,000 is
    # 6,972, the credit 12,500 - 6,972 = 5,528, 528 more than the advance. 70,000 - 16,100 = 53,900: 6,576. 8,000 - 6,576 + 528.
    (2026, "single", ["AK"], ALASKAN, 1_952),
    # "If you moved during 2026 and you lived in Alaska and/or Hawaii ... use the table with the higher dollar amounts".
    (2026, "single", ["WA", "AK"], ALASKAN, 1_952),
    # In the other states 70,000 is over 400% of 15,650: no credit, and all of the advance goes back. 8,000 - 6,576 - 5,000.
    (2026, "single", ["WA", "CA"], ALASKAN, -3_576),
    # Instructions for Form 8962 (2023), Table 1-2: 22,890 for two in Alaska. 270%: 4.80% of 62,000 is 2,976, the credit 17,024,
    # 2,024 more than the advance. 62,000 - 27,700 = 34,300: 3,679. 5,000 - 3,679 + 2,024.
    (2023, "married_filing_jointly", ["AK"], dict(wages=62_000, federal_withholding=5_000, aca_premiums=21_000, aca_slcsp=20_000,
                                                  aca_aptc=15_000), 3_345),
    # 2026, Table 1-3: 24,320 for two in Hawaii. 287%: 9.56% of 70,000 is 6,692, the credit 8,308 of 11,000: 2,692 go back.
    # 70,000 - 32,200 = 37,800: 4,043. 5,000 - 4,043 - 2,692.
    (2026, "married_filing_jointly", ["HI"], dict(wages=70_000, federal_withholding=5_000, aca_premiums=16_000, aca_slcsp=15_000,
                                                  aca_aptc=11_000), -1_735),
])
def test_the_home_picks_the_poverty_line_of_the_premium_credit(year, status, states, income, refund):
    spouse = _spouse() if status.startswith("married") else None
    est = _estimate(_living_in(_filer(status, spouse=spouse), year, *states), year, **income)
    assert _figures(est) == (refund,) * 3
    line = {"AK": "poverty line of Alaska", "HI": "poverty line of Hawaii"}.get(states[-1], "poverty line of the 48 states")
    assert _says(est, line) and _says(est, "Form 8962 then takes the higher line") == (states == ["WA", "AK"])
    assert not _says(est, "No home is recorded")


def test_a_home_that_is_not_recorded_leaves_the_poverty_line_open():
    est = _estimate(_filer("single"), 2026, **ALASKAN)
    assert _figures(est) == (-3_576, -3_576, 1_952)
    assert _says(est, "No home is recorded for 2026", "with a home in Alaska the result is $5,528 higher", "state_footprint")


# ── a widowed person with a child at home, no filing status chosen ───────────
def _widowed(year, *children, **household):
    """Both born in 1990. ``household``: the year of the death and the home of the child, where they are recorded."""
    return _filer(None, *children, spouse=_spouse(), marital_status="widowed", **household)


# Wages 60,000 and 6,000 withheld, a child born in 2018 at home. Instructions for Form 1040 (2025), Filing Status.
AT_WORK = dict(wages=60_000, federal_withholding=6_000)
WIDOWED = {
    # 2025: single 44,250, tax 5,075; head of household 60,000 - 23,625 = 36,375: 1,700 + 12% x 19,375 = 4,025; surviving spouse
    # or joint 28,500: 2,385 + 12% x 4,675 = 2,946. Less 2,200 each.
    2025: dict(single=3_125, home=4_175, joint=5_254),
    # 2020: 47,600, 6,268; 41,350: 1,410 + 12% x 27,275 = 4,683; 35,200: 1,975 + 12% x 15,475 = 3,832. Less 2,000 each.
    2020: dict(single=1_732, home=3_317, joint=4_168),
}


@pytest.mark.parametrize("year", [2020, 2025])
@pytest.mark.parametrize("died, home, low, point, high, status", [
    (3, True, "single", "home", "home", "head_of_household"),     # Head of household from the third year on
    (3, None, "single", "single", "home", "single"),
    (3, False, "single", "single", "single", "single"),
    (1, True, "single", "joint", "joint", "qualifying_surviving_spouse"),   # the two years after the death
    (2, None, "single", "single", "joint", "single"),
    (None, True, "single", "home", "joint", "head_of_household"),
    (None, None, "single", "single", "joint", "single"),
])
def test_the_home_of_a_child_opens_head_of_household_to_a_widowed_person(year, died, home, low, point, high, status):
    facts = {"spouse_death_year": year - died if died else None, "maintained_home_for_dependent_child": home}
    est = _estimate(_widowed(year, _child("2018-05-01"), **{k: v for k, v in facts.items() if v is not None}), year, **AT_WORK)
    assert _figures(est) == tuple(WIDOWED[year][end] for end in (low, point, high)) and est.filing_status_used == status
    asked = _says(est, "household.spouse_death_year", f"If it was {year}, you can still file a joint return",
                  f"${WIDOWED[year]['joint']:,}")
    assert asked == (died is None)
    assert _says(est, "household.maintained_home_for_dependent_child", f"${WIDOWED[year]['joint']:,}") == (died == 2)


def test_a_widowed_person_without_a_child_may_still_have_a_joint_return():
    # 60,000 - 31,500 = 28,500: 2,946, without a child. The year of the death alone decides.
    est = _estimate(_widowed(2025), 2025, **AT_WORK)
    assert _figures(est) == (925, 925, 3_054) and _says(est, "household.spouse_death_year", "$3,054")
    assert not _says(est, "qualifying surviving spouse")
    assert _figures(_estimate(_widowed(2025, spouse_death_year=2019), 2025, **AT_WORK)) == (925,) * 3
    # A dependent mother makes a head of household too, also where no child has its home with the filer.
    mother = Dependent(name="Ma", relationship="mother", dob=date(1955, 3, 3), has_ssn=True, provenance=US, **SUPPORTED)
    est = _estimate(_widowed(2025, mother, spouse_death_year=2019, maintained_home_for_dependent_child=False), 2025, **AT_WORK)
    assert _figures(est) == (925 + 500, 925 + 500, 1_975 + 500)


# ── the earned income credit of a parent whose child has no Social Security number ─
@pytest.mark.parametrize("born", [70, 23])
@pytest.mark.parametrize("year, credit", [
    # Until 2020 only from 25 to 64: Instructions for Form 1040 (2020), p. 42, Step 3 question 1 and Step 4 question 2.
    (2020, 0),
    # From 2021 whoever has a qualifying child skips Step 4, also when the child has no number: Instructions for Form 1040
    # (2021), p. 39, and (2025), p. 41, Step 3; IRC 32(c)(1)(A)(i); Pub. L. 117-2, sec. 9622(a). The credit is that of somebody
    # without a child: 15.3% x 8,025 = 1,227.83 in 2021; 560, the most in 2022; 7.65% x 8,025 = 613.91 in 2025.
    (2021, 1_228), (2022, 560), (2025, 614),
])
def test_a_child_without_a_number_ends_the_age_limits_from_2021(born, year, credit):
    child = _child(f"{year - 10}-05-05", ssn=False, lived_with_you=True)
    est = _estimate(_filer("head_of_household", child, born=f"{year - born}-06-01"), year, wages=8_000)
    assert _figures(est) == (credit,) * 3
    assert ("Schedule EIC" in _forms(est)) == bool(credit)
    assert _says(est, "at any age only because the child lived with you", f"${credit:,}") == (year > 2021)   # 2021: 19 or older


@pytest.mark.parametrize("status", ["married_filing_separately", "head_of_household"])
@pytest.mark.parametrize("year, credit", [(2021, 1_228), (2025, 614)])
def test_separated_spouses_have_the_small_credit_with_such_a_child(status, year, credit):
    # IRC 32(d)(2)(B) asks for a qualifying child at home, not for its number; Instructions for Form 1040 (2025), p. 41, Step 3,
    # questions 3 to 6.
    child = _child(f"{year - 10}-05-05", ssn=False, lived_with_you=True)
    spouse = dict(spouse=IncomeSnapshot()) if status == "married_filing_separately" else {}   # and no itemized deductions
    est = _estimate(_filer(status, child, spouse=_spouse(), spouses_lived_apart_all_year=True), year, wages=8_000, **spouse)
    assert _figures(est) == (credit,) * 3 and _says(est, "without a joint return only because", "IRC 32(d)(2)(B)")
    # Not recorded where the child lived: the credit stays, and the answer asks.
    child = _child(f"{year - 10}-05-05", ssn=False)
    est = _estimate(_filer("head_of_household", child, spouse=_spouse()), year, wages=8_000)
    assert _figures(est) == (credit,) * 3
    assert _says(est, "without a joint return only because", "Where the child lived is not recorded", "lived_with_you")


def test_before_2021_the_law_gave_a_parent_of_such_a_child_no_credit():
    # EIC Table (2020), no children, 8,000-8,050: 538. IRC 32(c)(1)(F) as it read until 2020: "No credit shall be allowed ... to
    # any eligible individual who has one or more qualifying children if no qualifying child ... is taken into account".
    child = _child("2010-05-05", ssn=False, lived_with_you=True)
    est = _estimate(_filer("head_of_household", child, born="1980-06-01"), 2020, wages=8_000)
    assert _figures(est) == (0, 538, 538)
    assert _says(est, "the IRS instructions for 2020 allow", "IRC 32(c)(1)(F)", "the result is $538 lower")
    # With a number the child counts: 34% x 8,025 = 2,728.50 and 15% x 5,500 = 825.
    est = _estimate(_filer("head_of_household", _child("2010-05-05", lived_with_you=True), born="1980-06-01"), 2020, wages=8_000)
    assert _figures(est) == (2_729 + 825,) * 3 and not _says(est, "IRC 32(c)(1)(F)")


# ── a child who is neither a U.S. citizen, national nor resident ─
@pytest.mark.parametrize("year, tax, credit", [
    # Head of household, wages 30,000, 1,000 withheld. IRC 32(c)(3)(A) takes a qualifying child from section 152(c); the test of
    # citizenship is in 152(b)(3) and is about dependents. So the earned income credit, and no other for this child.
    # 2025: 6,375 taxable, 638; EIC 4,328 - 15.98% x (30,025 - 23,350) = 3,261.
    (2025, 638, 3_261),
    # 2019: 30,000 - 18,350 = 11,650, 1,168; EIC 3,526 - 15.98% x (30,025 - 19,030) = 1,769.
    (2019, 1_168, 1_769),
])
def test_the_earned_income_credit_asks_no_citizenship_of_a_child(year, tax, credit):
    def ask(**facts):
        child = _child(f"{year - 10}-05-05", **facts)
        child.is_us_citizen_national_or_resident = False
        est = _estimate(_filer("head_of_household", child), year, wages=30_000, federal_withholding=1_000)
        return _figures(est), _says(est, "does not ask whether a child is a U.S. citizen")
    without, with_it = 1_000 - tax, 1_000 - tax + credit
    assert ask(ssn=True, lived_with_you=True) == ((with_it,) * 3, True)
    # A child who is no U.S. resident may well live abroad: an open home or number stays in the range.
    assert ask(ssn=True) == ask(ssn=None) == ask(ssn=None, lived_with_you=True) == ((without, without, with_it), True)
    assert ask(ssn=True, lived_with_you=False) == ask(ssn=False, lived_with_you=True) == ((without,) * 3, False)


# ── the cost of care for a child who is no qualifying person ─
@pytest.mark.parametrize("year, cost, without_form, with_form", [
    # Single, wages 60,000, 6,000 withheld, a child of 5 who lives with the other parent. IRC 21(e)(5): such a child "shall not be
    # treated as a qualifying individual with respect to the noncustodial parent"; Instructions for Form 2441 (2025), p. 2. The
    # child tax credit needs Form 8332, so the low end is without it.
    # 2025: 44,250, tax 5,075; 925, and 2,200 more. The estimate counted 20% of 3,000 = 600 as well.
    (2025, 3_000, 925, 3_125),
    # 2021: 47,450, tax 6,193; 193 owed, and 3,600 more. It counted 50% of 8,000 = 4,000 as well.
    (2021, 8_000, -193, 3_407),
])
def test_care_counts_only_for_the_parent_with_whom_the_child_lives(year, cost, without_form, with_form):
    def ask(*children, persons=1, **more):
        return _estimate(_filer("single", *children), year, wages=60_000, federal_withholding=6_000,
                         dependent_care_expenses=cost, dependent_care_persons=persons, **more)
    away = _child(f"{year - 5}-05-05", lived_with_you=False)
    est = ask(away)
    assert _figures(est) == (without_form, with_form, with_form)
    assert _says(est, "Nobody recorded here is such a person", "no child and dependent care credit")
    # A brother of 7 at home: his cost counts. A cost for both counts as his, and the low end is without it.
    home = _child(f"{year - 7}-05-05", lived_with_you=True)
    his, theirs = ask(away, home), ask(away, home, persons=2)
    assert his.point == theirs.point and theirs.low < his.low and not _says(his, "The cost of care counts only")
    assert _says(theirs, "enter only what you paid for them", "The range holds that figure")


def test_benefits_for_the_care_of_a_child_who_lives_elsewhere_are_taxed():
    # Form 2441 (2025) line 16 asks for the costs of a qualifying person: none, so all of box 10 goes on Form 1040 line 1e.
    # 65,000 - 15,750 = 49,250, tax 1,192.50 + 12% x 36,550 + 22% x 800 = 5,755 (Tax Table 49,250-49,300). 6,000 - 5,755 = 245,
    # and 2,445 with the child tax credit. The point was 3,125 with the benefits untaxed.
    est = _estimate(_filer("single", _child("2020-05-05", lived_with_you=False)), 2025, wages=60_000, federal_withholding=6_000,
                    dependent_care_benefits=5_000)
    assert _figures(est) == (245, 2_445, 2_445)
    assert _says(est, "$5,000 of the $5,000", "no cost of care counts here") and not _says(est, "no cost is recorded")


def test_care_of_a_child_who_is_no_dependent_brings_no_credit():
    # IRC 21(b)(1)(A): "a dependent of the taxpayer (as defined in section 152(a)(1)) who has not attained age 13", and 152(b)(3)
    # leaves out who is neither a U.S. citizen, national nor resident. 925 as above, and not 1,525.
    child = _child("2020-05-05", lived_with_you=True, is_us_citizen_national_or_resident=False)
    est = _estimate(_filer("single", child), 2025, wages=60_000, federal_withholding=6_000,
                    dependent_care_expenses=3_000, dependent_care_persons=1)
    assert _figures(est) == (925,) * 3 and _says(est, "Nobody recorded here is such a person")


# ── a head of household who lives apart from a nonresident spouse ─
def _f2_spouse(year):
    """In F-2 status since August of the year before, so a nonresident all year."""
    day = {"provenance": US}
    return Spouse.model_validate({
        "us_person": {"value": False} | day,
        "immigration": {"visa_timeline": [{"status": "F-2", "start": f"{year - 1}-08-15"} | day]},
        "residency_facts": {"days_in_us": {str(year - 1): {"value": 139} | day, str(year): {"value": 365} | day}}})


@pytest.mark.parametrize("year, born, amounts, low, married, unmarried", [
    # IRC 7703(b): who files separately with a child at home for more than half of the year, and whose spouse was not in that
    # home in its last six months, "shall not be considered as married". 2025, wages 60,000, 6,000 withheld: 36,375 taxable,
    # 4,025, less 2,200 for the child: 4,175. Overtime of 5,000 (IRC 225(e) asks 7703): 31,375, 3,425: 4,775.
    (2025, 1985, {"qualified_overtime_premium": 5_000}, 1_337, 4_175, 4_775),
    # 70 years old: 1,600 more of standard deduction while married (63(f)(3) and (g)), 34,775, 3,833: 4,367. Unmarried 2,000, and
    # the 6,000 of IRC 151(d)(5): 28,375, 3,065: 5,135.
    (2025, 1955, {}, 1_337, 4_367, 5_135),
    # Care: 20% of 3,000 = 600 (IRC 21(e)(4)). Student loan interest: 2,000 x 12% = 240 (IRC 221(e)(3)).
    (2025, 1985, {"dependent_care_expenses": 3_000, "dependent_care_persons": 1}, 1_337, 4_175, 4_775),
    (2025, 1985, {"student_loan_interest_paid": 2_000}, 1_337, 4_175, 4_415),
    # 166,375 taxable: 15,912 + 24% x 63,025 = 31,038; 0.9% above 125,000 = 585, and above 200,000 nothing (IRC 3101(b)(2)).
    (2025, 1985, {"wages": 190_000, "federal_withholding": 40_000}, 4_907, 9_986, 11_162),
    # While married also the alternative minimum tax with half the exemption (IRC 55(d)(1)): 121,500 x 28% - 2,391 = 31,629, 591 more.
    # The earned income credit before 2021 asked 7703 too (IRC 32(d) as it read then). 2019: 6,650 taxable, 668; the child
    # brings 668 and 1,332; EIC 3,526 - 15.98% x (25,025 - 19,030) = 2,568. 2020: 3,584 - 15.98% x (25,025 - 19,330) = 2,674.
    (2019, 1985, {"wages": 25_000, "federal_withholding": 1_000}, 274, 2_332, 4_900),
    (2020, 1985, {"wages": 25_000, "federal_withholding": 1_000}, 279, 2_362, 5_036),
    # The low end while married: no standard deduction if the spouse itemizes (IRC 63(c)(6)(A) and (g)). 60,000: 6,863, less
    # 2,200, 1,337 back. 190,000: 36,708, less 2,200, and 585: 4,907 back. 25,000: 2,726 less 2,000 (2019), 2,721 less 2,000.
])
def test_apart_from_a_nonresident_spouse_a_parent_is_unmarried_where_section_7703_decides(
        year, born, amounts, low, married, unmarried):
    def ask(relationship="child", home=True, **household):
        child = Dependent(name="Kid", relationship=relationship, dob=date(year - 7, 5, 5), has_ssn=True, provenance=US,
                          lived_with_you=home)
        return _estimate(_filer("head_of_household", child, born=f"{born}-01-01", spouse=_f2_spouse(year), **household), year,
                         **{"wages": 60_000, "federal_withholding": 6_000} | amounts)
    apart = ask(spouses_lived_apart_all_year=True)
    assert _figures(apart) == (unmarried,) * 3 and not _says(apart, "still read you as filing separately")
    # Not recorded, or only that they did not live apart the whole year: both figures, and what decides.
    for est in (ask(), ask(home=None, spouses_lived_apart_all_year=True), ask(spouses_lived_apart_all_year=False)):
        assert _figures(est) == (low, married, unmarried)
        assert _says(est, "did not live in your home in the last six months", f"${unmarried - married:,} higher")
    # A nephew is no child in the meaning of that rule (IRC 152(f)(1)); but the earned income credit has its own from 2021.
    assert _figures(ask("nephew", spouses_lived_apart_all_year=True)) == (
        low, married, 4_415 if born == 1955 else unmarried if amounts.keys() & {"student_loan_interest_paid", "wages"} and year > 2020
        else married)   # by the words of the forms: 2,000 for age, the loan interest, 200,000 on Form 8959


def test_the_nonresident_spouse_ends_the_education_credit_also_for_who_lives_apart():
    # Treas. Reg. 1.25A-1(h): "If a taxpayer or the taxpayer's spouse is a nonresident alien for any portion of the taxable year,
    # no education tax credit is allowed" without an election.
    child = _child("2018-05-05", lived_with_you=True)
    est = _estimate(_filer("head_of_household", child, spouse=_f2_spouse(2025), spouses_lived_apart_all_year=True), 2025,
                    wages=60_000, federal_withholding=6_000, aotc_qualified_expenses=[4_000])
    assert _figures(est) == (4_175,) * 3
    assert _says(est, "you do not count as married (IRC 7703(b))", "no education credit", "Treas. Reg. 1.25A-1(h)")


# ── the limit of a capital loss for a married head of household ─
@pytest.mark.parametrize("year, nonresident_spouse, by_law, by_form", [
    # Wages 60,000, 5,000 withheld, one child, a net loss of 5,000. IRC 1211(b)(1): $1,500 "in the case of a married individual
    # filing a separate return"; Schedule D (2025), line 21: "($3,000), or if married filing separately, ($1,500)".
    # 2025: 58,500 - 23,625 = 34,875, tax 3,845, less 2,200; with 3,000: 33,375, 3,665, less 2,200.
    (2025, False, 3_355, 3_535),
    # 2019, the spouse a nonresident alien: 58,500 - 18,350 = 40,150, 4,544, less 2,000; with 3,000: 38,650, 4,364.
    (2019, True, 2_456, 2_636),
])
def test_the_range_holds_both_limits_of_a_loss_for_a_married_head_of_household(year, nonresident_spouse, by_law, by_form):
    child = _child(f"{year - 7}-05-05", lived_with_you=True)
    couple = dict(spouse=_f2_spouse(year) if nonresident_spouse else _spouse(), spouses_lived_apart_all_year=True)
    income = dict(wages=60_000, federal_withholding=5_000)
    est = _estimate(_filer("head_of_household", child, **couple), year, capital_gain_long=-5_000, **income)
    assert _figures(est) == (by_law, by_law, by_form)
    assert _says(est, "The law and the form give different limits", f"With $3,000 the result is ${by_form - by_law:,} higher")
    # A loss within $1,500, and a head of household without a spouse: one figure, and no word.
    small = _estimate(_filer("head_of_household", child, **couple), year, capital_gain_long=-1_500, **income)
    alone = _estimate(_filer("head_of_household", child), year, capital_gain_long=-5_000, **income)
    assert _figures(small) == (by_law,) * 3 and _figures(alone) == (by_form,) * 3
    assert not _says(small, "different limits") and not _says(alone, "different limits")


# ── a married parent who lives apart, and has not chosen a status ─
def _statuses(est):
    return {c.status: c.bottom_line for c in est.comparison.candidates}


@pytest.mark.parametrize("year, joint, separate, head", [
    # Pay of 25,000 (1,000 withheld) and 60,000 (6,000 withheld), a child of 7 at home with the first of them.
    # 2025. Joint: 53,500 taxable, 5,946, less 2,200. Separate: 9,250, 928; the child brings 928 and 1,272, the earned income
    # credit 4,060 (IRC 32(d)(2)(B)); the other return 44,250, 5,075: 6,332 + 925. Head of household: 1,375, 139; the child 139
    # and 1,700; 4,060: 6,760 + 925.
    (2025, 3_254, 7_257, 7_685),
    # 2020. Joint: 60,200, 6,832, less 2,000. Separate: 12,600, 1,318, the child 1,318 and 682: 1,682; the other 47,600, 6,268:
    # 268 owed. Head of household: 6,350, 638, the child 638 and 1,362, the earned income credit 2,674: 5,036 - 268.
    (2020, 2_168, 1_414, 4_768),
])
def test_a_separated_couple_sees_the_head_of_household_figure(year, joint, separate, head):
    def ask(home=True, **household):
        child = _child(f"{year - 7}-05-05", lived_with_you=home)
        return _estimate(_filer(None, child, spouse=_spouse(), **household), year, wages=25_000, federal_withholding=1_000,
                         spouse=IncomeSnapshot(wages=60_000, federal_withholding=6_000))
    est = ask(spouses_lived_apart_all_year=True)
    assert _statuses(est) == {"married_filing_jointly": joint, "married_filing_separately": separate, "head_of_household": head}
    assert (est.point, est.high) == (joint, head)
    assert _says(est, "without your spouse if your child lived in your home", f"${head:,}", "household.filing_status")
    # IRC 2(c) with 7703(b): not when the child lived elsewhere, and not when the filer says that there is no such home.
    for other in (ask(home=False, spouses_lived_apart_all_year=True), ask(),
                  ask(spouses_lived_apart_all_year=True, hoh_qualifying_person=False)):
        assert "head_of_household" not in _statuses(other) and not _says(other, "without your spouse if")


def test_a_married_filer_who_says_that_a_person_qualifies_is_told_when_head_of_household_is_open():
    # 2025, wages 45,000, 3,500 withheld: 45,000 - 23,625 = 21,375, tax 2,225, less 2,200; EIC 4,328 - 15.98% x 21,675 = 864.
    child = _child("2016-05-05", lived_with_you=True)
    est = _estimate(_filer(None, child, spouse=_spouse(), hoh_qualifying_person=True), 2025, wages=45_000,
                    federal_withholding=3_500)
    assert _statuses(est)["head_of_household"] == 4_339 and est.low <= 4_339 <= est.high
    assert _says(est, "your spouse did not live there in the last six months", "$4,339")


@pytest.mark.parametrize("nonresident_spouse, words", [
    (False, "your spouse did not live there in the last six months"), (True, "Your spouse is a nonresident alien, so you can")])
def test_who_chose_a_separate_return_hears_of_the_head_of_household_figure(nonresident_spouse, words):
    # 2025, wages 60,000, 6,000 withheld, a child at home. Separate: 44,250, 5,075, less 2,200: 3,125, and that stays the figure.
    # Head of household: 36,375, 4,025, less 2,200: 4,175.
    child = _child("2018-05-05", lived_with_you=True)
    couple = dict(spouse=_f2_spouse(2025)) if nonresident_spouse else dict(spouse=_spouse(), spouses_lived_apart_all_year=True)
    # If the spouse itemizes: 60,000, tax 8,120, less 2,200: 80.
    income = dict(wages=60_000, federal_withholding=6_000)
    est = _estimate(_filer("married_filing_separately", child, **couple), 2025, **income)
    assert _figures(est) == (80, 3_125, 3_125) and _says(est, words, "$4,175", "household.filing_status")
    for other in (_filer("married_filing_separately", child, spouse=_spouse()),
                  _filer("married_filing_separately", child, hoh_qualifying_person=False, **couple)):
        assert not _says(_estimate(other, 2025, **income), "you can file as head of household")


# ── days in the U.S. that are not recorded ───────────────────────────────────
# IRC 7701(b)(3)(A): at least 31 days in the year, and 183 with a third of the days of the year before and a sixth of those of
# the year before that. 300 days in each of them are 150, so 33 days of the year itself are enough.
@pytest.mark.parametrize("year, as_nonresident, as_resident", [
    # Wages 60,000, 6,000 withheld. 2025, Form 1040-NR: 5,578.50 + 22% x 11,550 = 8,119.50, so 8,120. Form 1040: 44,250:
    # 1,192.50 + 12% x 32,350 = 5,074.50, so 5,075.
    (2025, -2_120, 925),
    # 2022: 4,807.50 + 22% x 18,250 = 8,822.50, so 8,823. 47,050: 4,807.50 + 22% x 5,300 = 5,973.50, so 5,974.
    (2022, -2_823, 26),
    # 2019: 4,543 + 22% x 20,550 = 9,064. 47,800: 4,543 + 22% x 8,350 = 6,380.
    (2019, -3_064, -380),
])
def test_a_missing_count_of_the_year_itself_leaves_both_returns_open(year, as_nonresident, as_resident):
    worker = periods(("H-1B", f"{year - 5}-01-01", None))
    before = {f"y{year - 1}": 300, f"y{year - 2}": 300}
    pay = IncomeSnapshot(wages=60_000, federal_withholding=6_000)
    est = estimate_refund(arrival(worker, in_us(**before)), year, pay)
    assert _figures(est) == (as_nonresident, as_resident, as_resident)
    assert (est.federal_return, est.residency_definitive) == ("undetermined", None)
    assert _says(est, "either a Form 1040 (resident alien) or a Form 1040-NR (nonresident alien) year.",
                 f"Record your days in the U.S. in {year} (residency_facts.days_in_us) to settle it.")
    for days, right in ((32, as_nonresident), (33, as_resident)):
        known = estimate_refund(arrival(worker, in_us(**before, **{f"y{year}": days})), year, pay)
        assert known.point == right
    # Without any count a third return is open: somebody who came back during the year has a dual-status year.
    est = estimate_refund(arrival(worker, in_us()), year, pay)
    assert _figures(est) == (as_nonresident, as_resident, as_resident) and _says(est, "a dual-status year (single: ")


def test_the_residency_tool_asks_for_the_count_of_the_year_when_it_can_matter():
    worker = [{"status": "H-1B", "start": "2020-01-01"}]
    with pytest.raises(ValueError, match="days_by_year has no entry for 2025"):
        residency.classify(worker, {2023: 300, 2024: 300}, 2025)
    # 22 days from December 10 are under 31, and 153 from August 1 under 183: no count changes the answer.
    for start in ("2025-12-10", "2025-08-01"):
        answer = residency.classify([{"status": "H-1B", "start": start}], {2024: 0}, 2025)
        assert (answer.classification, answer.definitive) == ("nonresident", True)
        assert answer.reasons[0].startswith("No count for 2025 was given, and none is needed")


def _since_2022(*rows):
    return {**periods(*rows), "first_us_entry": {"value": "2022-08-15", "provenance": US}}


WITH_INTEREST = IncomeSnapshot(wages=60_000, federal_withholding=6_000, interest=2_000, bank_deposit_interest=2_000)


def test_a_count_that_cannot_change_the_answer_is_not_waited_for():
    # A student's days do not count (IRC 7701(b)(5)(D)), so those of 2024 change nothing: 211 days from June 4 are over 183, and
    # 2025 is a dual-status year. 62,000 without a standard deduction: 5,578.50 + 22% x 13,550 = 8,559.50, so 8,560. The figure
    # was a full year's resident: 46,250, 5,315.
    worker = _since_2022(("F-1", "2022-08-15", "2025-06-03"), ("H-1B", "2025-06-04", None))
    for days in (in_us(y2022=139, y2023=365, y2025=365), in_us(y2022=139, y2023=365, y2024=366, y2025=365), in_us(y2022=139, y2023=365, y2024=0, y2025=365)):
        est = estimate_refund(arrival(worker, days), 2025, WITH_INTEREST)
        assert _figures(est) == (-2_560,) * 3
        assert (est.federal_return, est.residency_definitive) == ("dual_status", True)
    # 240 days in all of 2025, up to 211 of them after June 3: over or under 183, so Form 1040-NR, 8,120, is open too.
    for days in (in_us(y2022=139, y2023=365, y2024=366, y2025=240), in_us(y2025=240)):
        est = estimate_refund(arrival(worker, days), 2025, WITH_INTEREST)
        assert _figures(est) == (-2_560, -2_560, -2_120) and est.residency_definitive is False
        assert _says(est, "RESIDENCY NOT SETTLED", "The point prices a dual-status year; the range ALSO prices the same inputs as a "
                     "full-year NONRESIDENT (Form 1040-NR rules; single: -$2,120")
    # A student in the fourth calendar year is a nonresident on any day count (section 7701(b)(5)(E)(ii)), and so is somebody
    # whose work visa began on October 1: at most 92 days count. The bank interest is free (section 871(i)): 8,120.
    for status in (_since_2022(("F-1", "2022-08-15", None)),
                   _since_2022(("F-1", "2022-08-15", "2025-09-30"), ("H-1B", "2025-10-01", None))):
        est = estimate_refund(arrival(status, in_us(y2022=139, y2023=365, y2024=366)), 2025, WITH_INTEREST)
        assert _figures(est) == (-2_120,) * 3
        assert (est.federal_return, est.residency_definitive) == ("1040-NR", True)
        assert not _says(est, "RESIDENCY NOT")


def test_an_arrival_in_the_year_is_never_priced_as_a_full_years_resident():
    # 2025, H-1B from March 23, the days not recorded: a dual-status year, 8,560, or with too few days Form 1040-NR, 8,120.
    # Not a refund of 685, the figure of somebody who was here all year.
    est = estimate_refund(arrival(periods(("H-1B", "2025-03-23", None)), in_us(y2023=0, y2024=0)), 2025, WITH_INTEREST)
    assert _figures(est) == (-2_560, -2_560, -2_120)
    assert (est.federal_return, est.residency_definitive) == ("undetermined", None)
    assert _says(est, "either a dual-status or a Form 1040-NR (nonresident alien) year. The point prices a dual-status year",
                 "Form 1040-NR rules (single: -$2,120", "Record your days in the U.S. in 2025")


def test_a_spouse_whose_days_of_the_year_are_missing():
    # The citizen: 925. The spouse, wages 30,000, bank interest 2,000, 2,500 withheld. Resident: 16,250, 1,715. Form 1040-NR:
    # 30,000, 3,365. A dual-status year: 32,000, 3,605.
    income = IncomeSnapshot(wages=60_000, federal_withholding=6_000, spouse=IncomeSnapshot(
        wages=30_000, federal_withholding=2_500, interest=2_000, bank_deposit_interest=2_000))
    def ask(start, **days):
        return estimate_refund(arrival(periods(("H-1B", start, None)), in_us(**days), married=True), 2025, income)
    years = ask("2020-01-01", y2023=300, y2024=300)
    assert _figures(years) == (925 - 865, 925 + 785, 925 + 785)
    assert _says(years, "The spouse's own residency is not settled", "Record the spouse's days in the U.S. in 2025")
    came = ask("2025-06-01", y2024=0)
    assert _figures(came) == (925 - 1_105, 925 - 1_105, 925 - 865)
    assert _says(came, "right if your spouse was here on too few days. Record the spouse's days in the U.S. in 2025")
    nothing = ask("2020-01-01")
    assert _figures(nothing) == (925 - 1_105, 925 + 785, 925 + 785)
    assert _says(nothing, "or -$180 with a dual-status year of your spouse")


def test_two_students_have_no_joint_return_with_or_without_the_days_of_the_year():
    # IRC 6013(g)(3): the choice of a joint return needs a citizen or resident. Both are nonresidents on any count of 2025.
    f2 = {"us_person": False, "immigration": periods(("F-2", "2023-08-14", None))}
    for days in (in_us(y2023=140, y2024=365), in_us(y2023=140, y2024=365, y2025=365)):
        couple = nonresident("Brazil", days=days["days_in_us"].get("2025", {}).get("value"), spouse={
            **f2, "us_person": {"value": False, "provenance": US}, "residency_facts": days})
        couple.household.filing_status = None
        est = estimate_refund(couple, 2025, IncomeSnapshot(wages=60_000, federal_withholding=6_000))
        assert _figures(est) == (-2_120,) * 3 and "neither" in est.residency_caveat


# ── money out of a Roth IRA ──────────────────────────────────────────────────
# Instructions for Forms 1099-R and 5498, box 2a: "For a distribution from a Roth IRA, report the total distribution in box 1 and
# leave box 2a blank", with code J or T. Form 8606, Part III: the owner's own contributions come out first (IRC 408A(d)(4)(B)).
def _roth(gross, codes="J", **more):
    return RetirementDistribution(gross=gross, codes=codes, **more)


ROTH = "money from a Roth IRA and leaves open how much of it is taxed"


@pytest.mark.parametrize("box_2a", [{}, {"taxable_not_determined": True}, {"taxable_amount": 8_000, "taxable_not_determined": True}])
def test_a_roth_payment_is_taxed_somewhere_between_all_and_nothing(box_2a):
    # 2023, wages 40,000, 3,000 withheld, 8,000 out of a Roth IRA before the age of 59 1/2. All taxed: 34,150, 3,881 and 10% of
    # 8,000. Nothing taxed: 26,150, 2,921.
    def ask(**more):
        return _estimate(_filer("single"), 2023, wages=40_000, federal_withholding=3_000,
                         retirement_distributions=[_roth(8_000, **more)])
    est = ask(**box_2a)
    assert _figures(est) == (-1_681, -1_681, 79)
    assert _says(est, ROTH, "If nothing is taxed, the result is $1,760 higher", "taxable_override") and not _says(est, "Simplified Method")
    assert "Form 8606" in _forms(est)
    # 2,500 of it are more than the contributions: 28,650, 3,221 and 250.
    est = ask(**box_2a, taxable_override=2_500)
    assert _figures(est) == (-471,) * 3 and not _says(est, ROTH) and "Form 8606" in _forms(est)


def test_a_roth_payment_in_other_years_and_on_two_returns():
    # 2026, a joint return, code T (no additional tax): 67,800, 2,480 + 12% x 43,025 = 7,643, or 57,800, 6,443.
    est = _estimate(_filer("married_filing_jointly", spouse=_spouse()), 2026, wages=90_000, federal_withholding=8_000,
                    retirement_distributions=[_roth(10_000, "T")])
    assert _figures(est) == (357, 357, 1_557) and _says(est, ROTH, "$1,200 higher")
    # 2019, separate returns, the spouse's payment. The filer: 27,800, 3,145, so 355. The spouse: 22,800, 2,545 and 500, or
    # 17,800, 1,945.
    est = _estimate(_filer("married_filing_separately", spouse=_spouse()), 2019, wages=40_000, federal_withholding=3_500,
                    spouse=IncomeSnapshot(wages=30_000, federal_withholding=2_500, retirement_distributions=[_roth(5_000)]))
    assert _figures(est) == (355 - 545, 355 - 545, 355 + 555) and _says(est, ROTH, "$1,100 higher")


@pytest.mark.parametrize("item", [
    _roth(8_000, "Q"), _roth(8_000, rolled_over=8_000), _roth(7_300, "J8", taxable_amount=300),
    _roth(8_000, "1", taxable_amount=8_000)])
def test_a_roth_payment_that_the_form_settles_is_not_open(item):
    est = _estimate(_filer("single"), 2025, wages=40_000, federal_withholding=3_000, retirement_distributions=[item])
    assert est.low == est.high and not _says(est, ROTH) and "Form 8606" not in _forms(est)


# ── Marketplace insurance and an income below the poverty line ───────────────
# Instructions for Form 8962, line 5: below 100% of the poverty line there is a credit if "The Marketplace estimated at the time
# of enrollment that your household income would be at least 100%" and advance payments were made, or until 2025 for an "Alien
# lawfully present in the United States" who is not eligible for Medicaid. Otherwise "you are not eligible to take the PTC".
@pytest.mark.parametrize("year, wages, withheld, plan, with_credit, without", [
    # 2026: 14,000 is 89% of 15,650. EIC 422. Credit: 7,200 less 2.1% of 14,000 = 6,906, so 1,906 besides the 5,000 paid in
    # advance: 300 + 422 + 1,906. Without it all 5,000 go back: 300 + 422 - 5,000.
    (2026, 14_000, 300, (7_000, 7_200, 5_000), 2_628, -4_278),
    # 2025: EIC 389, the credit 7,000, so 2,000 more. Table 5, under 200%: no more than 375 goes back.
    (2025, 14_000, 300, (7_000, 7_200, 5_000), 2_689, 314),
    # 2024: 12,000 is 82% of 14,580. EIC 502. 100 + 502 + 3,000, or 100 + 502 - 375.
    (2024, 12_000, 100, (6_000, 6_200, 3_000), 3_602, 227),
])
def test_below_the_poverty_line_the_range_holds_the_return_without_the_premium_credit(
    year, wages, withheld, plan, with_credit, without,
):
    premiums, slcsp, advance = plan
    est = _estimate(_filer("single"), year, wages=wages, federal_withholding=withheld, aca_premiums=premiums, aca_slcsp=slcsp,
                    aca_aptc=advance)
    assert _figures(est) == (without, with_credit, with_credit)
    assert _says(est, "expected an income of at least 100%", f"the result is ${with_credit - without:,} lower")


def test_below_the_poverty_line_somebody_without_citizenship_can_have_the_credit():
    # No advance payments, 14,000 of wages, 300 withheld, EIC 389. The credit would be the whole 7,000.
    plan = dict(wages=14_000, federal_withholding=300, aca_premiums=7_000, aca_slcsp=7_200)
    card = {"lpr_start": date(2023, 3, 3)}
    est = _estimate(_filer("single", me=card), 2025, **plan)
    assert _figures(est) == (689, 689, 7_689) and _says(est, "cannot get Medicaid because of their immigration status", "$7,000 higher")
    # A student on Form 1040-NR: 14,000, tax 1,192.50 + 12% x 2,100 = 1,444.50, so 1,445. 300 withheld.
    est = estimate_refund(nonresident("Brazil"), 2025, IncomeSnapshot(**plan))
    assert _figures(est) == (-1_145, -1_145, 5_855)
    # The exception ended with 2025 (P.L. 119-21, sec. 71302), and it never was one for citizens. EIC of 2026: 422.
    assert _figures(_estimate(_filer("single", me=card), 2026, **plan)) == (722,) * 3
    assert _figures(_estimate(_filer("single"), 2025, **plan)) == (689,) * 3


# ── rules of past years, named with what they can bring ──────────────────────
LATER = date(2026, 12, 24)


def _past(profile, year, *, today=LATER, **income):
    return estimate_refund(profile, year, IncomeSnapshot(**income), today=today)


@pytest.mark.parametrize("year, filer, pay, extra, worth", [
    # 2020: 1,200 + 600. 2021: 1,400.
    (2020, ("single",), 18_000, {}, 1_800),
    (2021, ("single",), 45_000, {}, 1_400),
    # Head of household, 120,000: 5% of 7,500 is 375, off each payment of 2020: 1,700 - 375 = 1,325 and 1,200 - 375 = 825.
    (2020, ("head_of_household", _child("2010-02-02")), 120_000, {}, 2_150),
    # 2021, single, 78,000: (80,000 - 78,000) / 5,000 x 1,400 = 560.
    (2021, ("single",), 78_000, {}, 560),
    # 2021, a couple with a child and a parent, 155,000: (160,000 - 155,000) / 10,000 x 5,600 = 2,800. A parent counts in 2021 ...
    (2021, ("married_filing_jointly", _child("2010-02-02"),
            Dependent(name="Mum", relationship="parent", dob=date(1950, 1, 5), has_ssn=True, provenance=US, **SUPPORTED)),
     155_000, {"spouse": _spouse()}, 2_800),
    # ... and not in 2020, where a child counts under 17 only: 2,400 + 1,200 and 500 + 600 for the younger one.
    (2020, ("married_filing_jointly", _child("2010-02-02"), _child("2003-02-02")), 60_000, {"spouse": _spouse()}, 4_700),
])
def test_the_stimulus_payments_that_somebody_did_not_get_are_named(year, filer, pay, extra, worth):
    est = _past(_filer(*filer, **extra), year, wages=pay, federal_withholding=pay // 8)
    assert _says(est, "recovery rebate credit", f"up to ${worth:,}, less what you were paid")
    assert est.low == est.point == est.high   # in words only
    assert not _says(_past(_filer(*filer, **extra), 2022, wages=pay), "recovery rebate credit")


def test_the_stimulus_payments_go_to_people_with_a_number_whom_nobody_can_claim():
    single = dict(wages=18_000, federal_withholding=700)
    assert not _says(_past(_filer("single", me=CLAIMABLE), 2020, **single), "recovery rebate")
    assert not _says(_past(_filer("single", me={"tax_id": "999-88-0001"}), 2020, **single), "recovery rebate")
    assert not _says(_past(_filer("single"), 2021, wages=80_000), "recovery rebate")   # nothing left from 80,000 on
    # A couple with one number: one share, 1,200 + 600 and 1,400. Two separate returns: each its own.
    one = _filer("married_filing_jointly", spouse=_spouse().model_copy(update={"tax_id": _ans("999-88-0002")}))
    assert _says(_past(one, 2020, **single), "recovery rebate credit", "up to $1,800,")
    assert _says(_past(one, 2021, **single), "recovery rebate credit", "up to $1,400,")
    apart = _filer("married_filing_separately", spouse=_spouse())
    assert _says(_past(apart, 2020, spouse=IncomeSnapshot(wages=20_000), **single), "recovery rebate credit", "up to $3,600,")
    # A student on Form 1040-NR has none, but is told that the refund cannot be claimed any more.
    student = _past(nonresident("Brazil", year=2021), 2021, wages=15_000, federal_withholding=2_000)
    assert student.point > 0 and not _says(student, "recovery rebate")
    assert student.assumptions[0].startswith("The time to claim a refund for 2021 is over")


@pytest.mark.parametrize("year, today, last", [
    (2019, LATER, "July 17, 2023"), (2020, LATER, "May 17, 2024"), (2021, LATER, "April 15, 2025"), (2022, LATER, "April 15, 2026"),
    (2021, date(2025, 4, 15), None), (2022, date(2026, 4, 15), None), (2023, LATER, None), (2025, LATER, None),
])
def test_a_refund_that_cannot_be_claimed_any_more_is_said_first(year, today, last):
    # IRC 6511(a) and (b)(2)(A), 6513(b): three years after the day the withheld tax counts as paid. Notice 2023-21 for the two
    # years whose due date moved.
    est = _past(_filer("single"), year, today=today, wages=100_000, federal_withholding=30_000)
    assert est.point > 0 and est.assumptions[0].startswith("The time to claim a refund") == (last is not None)
    assert last is None or last in est.assumptions[0]
    if year in (2019, 2022):   # tax due, and nothing else to claim: no word
        assert not _says(_past(_filer("single"), year, today=today, wages=100_000), "The time to claim a refund")


def test_what_was_earned_in_2019_can_raise_two_credits():
    # 2020, head of household, a child of 10, 9,000 earned: earned income credit 34% x 9,025 = 3,069 (at most 3,584), additional
    # child tax credit 15% x 6,500 = 975 (at most 1,400). 200 withheld.
    kid = _filer("head_of_household", _child("2010-02-02", lived_with_you=True))
    est = _past(kid, 2020, wages=9_000, federal_withholding=200)
    assert _figures(est) == (4_244,) * 3
    assert _says(est, "earn more in 2019 than in 2020",
                 "the earned income credit and the additional child tax credit", "up to $940 more")
    # Three children, 10,000 earned. One amount of 2019 for both: with 19,330, where the first credit starts to fall, 6,660 -
    # 4,511 (45% x 10,025) = 2,149 and 15% x 16,830 = 2,525 - 1,125 = 1,400.
    three = _filer("head_of_household", *(_child(f"201{n}-02-02", lived_with_you=True) for n in (0, 2, 4)))
    assert _says(_past(three, 2020, wages=10_000), "in 2019", "up to $3,549 more")
    # 2021: the earned income credit only. No child, 5,000 earned: 15.3% x 5,025 = 769 of at most 1,502.
    assert _says(_past(_filer("single"), 2021, wages=5_000), "in 2019 for the earned income credit (Pub.", "up to $733 more")
    # Nothing to win at the full credit, and no such choice in 2022.
    assert not _says(_past(_filer("single"), 2021, wages=11_000), "in 2019") and not _says(
        _past(kid, 2022, wages=9_000), "in 2019")


def test_unemployment_pay_of_2020_is_partly_free_of_tax():
    # A couple with two children, 62,000 of wages and 8,000 of other income. 70,000 - 24,800 = 45,200, row 45,200-45,250: 1,975 +
    # 12% x 25,475 = 5,032. Without the 8,000: 37,200, row 37,200-37,250: 1,975 + 12% x 17,475 = 4,072. 4,000 of child tax
    # credit, 3,800 withheld.
    joint = _filer("married_filing_jointly", _child("2013-04-04"), _child("2016-04-04"), spouse=_spouse())
    est = _past(joint, 2020, wages=62_000, federal_withholding=3_800, other_income=8_000)
    assert _figures(est) == (2_768,) * 3
    assert _says(est, "$8,000 of other income", "$10,200 for each person", "up to $960 more")
    # Single, 30,000 and 20,000: only 10,200 is free. 37,600: 987.50 + 12% x 27,750 = 4,318; 27,400: 3,094.
    assert _says(_past(_filer("single"), 2020, wages=30_000, other_income=20_000), "other income", "up to $1,224 more")
    # The income without that pay is 150,000 or more, or the year is another one: nothing.
    assert not _says(_past(_filer("single"), 2020, wages=150_000, other_income=8_000), "unemployment")
    assert not _says(_past(_filer("single"), 2021, wages=30_000, other_income=8_000), "unemployment")


def test_benefits_paid_for_an_earlier_year_can_be_taxed_less():
    # Single, 64, benefits 24,000 and 30,000 from an IRA: 11,300 is taxed. 41,300 - 15,750 = 25,550: 1,192.50 + 12% x 13,650 =
    # 2,831. Without: 14,250, row 14,250-14,300: 1,192.50 + 12% x 2,350 = 1,475. 1,356 less.
    ira = [RetirementDistribution(gross=30_000, taxable_amount=30_000, codes="7", ira_sep_simple=True)]
    filer = _filer("single", born="1961-01-02")
    est = _past(filer, 2025, retirement_distributions=ira, social_security_benefits=24_000, federal_withholding=2_500)
    assert _figures(est) == (-331,) * 3 and _says(est, "$11,300 of the Social Security benefits", "Pub. 915", "up to $1,356 more")
    assert not _says(_past(filer, 2025, wages=5_000, social_security_benefits=12_000), "paid for an earlier year")


@pytest.mark.parametrize("pay, credit", [(232_000, 400), (260_000, 0)])
def test_advance_child_tax_credit_payments_above_the_credit_are_owed(pay, credit):
    # 2021, head of household, a child of 9: 2,000 less 5% of what is over 200,000. Up to half of 3,000 was paid in advance.
    est = _past(_filer("head_of_household", _child("2012-02-02", lived_with_you=True)), 2021, wages=pay, federal_withholding=50_000)
    assert _amount(est, "ctc_refundable_2021") == -credit
    assert _says(est, "Letter 6419", "up to $1,500 for the children", "you owe the difference", "Part III")
    two = _past(_filer("married_filing_jointly", _child("2012-02-02"), _child("2017-02-02"), spouse=_spouse()), 2021, wages=90_000)
    assert _says(two, "Letter 6419", "up to $3,300 for the children")
    assert not _says(_past(_filer("head_of_household", _child("2002-02-02")), 2021, wages=50_000), "Letter 6419")


# ── a dependent who may be no U.S. citizen, national or resident ─────────────
def _relative(relationship="child", born="2015-05-05", ssn=None, lived=None, us=None):
    return Dependent(name="Lee", relationship=relationship, dob=born and date.fromisoformat(born), has_ssn=ssn, lived_with_you=lived,
                     is_us_citizen_national_or_resident=us, provenance=US)


@pytest.mark.parametrize("person, figures", [
    # Head of household, 60,000 of pay, 6,000 withheld: 36,375 taxable, tax 1,700 + 12% x 19,375 = 4,025, so 1,975 back.
    # The credit for other dependents is 500, the child tax credit 2,200.
    (_relative(ssn=False), (1_975, 2_475, 2_475)),
    (_relative(), (1_975, 2_475, 4_175)),
    (_relative("parent", None, ssn=False, lived=False), (1_975, 2_475, 2_475)),
    # What is recorded of the person settles it: the answer itself, a number valid for work, a home with the filer.
    (_relative(ssn=False, us=True), (2_475,) * 3), (_relative(ssn=False, us=False), (1_975,) * 3),
    (_relative(ssn=True), (4_175,) * 3), (_relative(ssn=False, lived=True), (2_475,) * 3),
])
def test_a_dependent_whose_status_is_open_is_in_the_range_both_ways(person, figures):
    est = _estimate(_filer("head_of_household", person), 2025, wages=60_000, federal_withholding=6_000)
    assert _figures(est) == figures
    assert _says(est, "neither a U.S. citizen, national nor resident", "is_us_citizen_national_or_resident", "$1,975") == (
        figures[0] == 1_975 != figures[1])


def test_two_parents_abroad_bring_no_credit():
    # 2019, a couple with 90,000, 6,000 withheld: 65,600 taxable, tax 7,487 (1,940 + 12% x 46,225 = 7,487), 1,000 of credit.
    parents = [_relative("mother", "1950-05-05", ssn=False, lived=False), _relative("father", "1949-05-05", ssn=False, lived=False)]
    est = _estimate(_filer("married_filing_jointly", *parents, spouse=_spouse()), 2019, wages=90_000, federal_withholding=6_000)
    assert _figures(est) == (-1_487, -487, -487) and _says(est, "For 2 dependents that is not recorded", "$1,487")


# ── the standard deduction of students from India (Pub. 519, ch. 5; treaty, Art. 21(2)) ──
@pytest.mark.parametrize("country, visa, year, figures", [
    # Wages 15,000, 1,000 withheld, no deduction. 2025: 1,192.50 + 12% x 3,100 = 1,565; less 15,750 nothing is taxed.
    ("India", "F-1", 2025, (-565, -565, 1_000)), (None, "F-1", 2025, (-565, -565, 1_000)), ("Brazil", "F-1", 2025, (-565,) * 3),
    ("India", "H-1B", 2025, (-565,) * 3), ("India", "F-2", 2025, (-565,) * 3),
    # 2024: 1,160 + 12% x 3,425 = 1,571; 15,000 - 14,600 = 400, tax 41. 2019: 970 + 12% x 5,325 = 1,609; 2,800, tax 281.
    ("India", "J-1 student", 2024, (-571, -571, 959)), ("India", "F-1", 2019, (-609, -609, 719)),
    # 2026: 1,240 + 12% x 2,625 = 1,555; 16,100 is more than the pay.
    ("India", "F-1", 2026, (-555, -555, 1_000)),
])
def test_the_standard_deduction_of_a_student_from_india_is_the_high_end(country, visa, year, figures):
    est = _past(nonresident(country, visa=visa, days=40 if visa == "H-1B" else 365, year=year), year, today=date(year + 1, 3, 1),
                wages=15_000, federal_withholding=1_000)
    assert _figures(est) == figures
    named = _says(est, "a student or business apprentice from India may take the standard deduction", f"${figures[2]:,}")
    assert named == (figures[2] > 0) and _says(est, "Your citizenship is not recorded") == (country is None)


def test_the_deduction_of_a_student_from_india_that_is_entered_is_no_itemized_one():
    income = dict(wages=15_000, federal_withholding=1_000, itemized_deductions=15_750)
    est = _estimate(nonresident("India"), 2025, **income)
    assert _figures(est) == (1_000,) * 3
    assert _says(est, "This estimate takes the standard deduction of $15,750 for you.")
    assert not _says(est, "cannot take the standard deduction") and not _says(est, "To count it, enter")
    assert [line.label for line in est.composition if line.slot == "deduction"] == [
        "Less: standard deduction (Form 1040-NR, tax treaty with India, Art. 21(2))"]
    # Real itemized deductions of another amount stay, with the better one named.
    assert _figures(_estimate(nonresident("India"), 2025, **income | {"itemized_deductions": 700})) == (-481, -481, 1_000)


def _student_spouse(visa="F-1"):
    student = nonresident("Brazil", visa=visa)
    return Spouse(name=_ans("Sam Test"), us_person=_ans(False), dob=_ans(date(1991, 2, 2)), immigration=student.immigration,
                  residency_facts=student.residency_facts)


def test_a_couple_with_a_student_from_india_keeps_both_standard_deductions():
    # Two separate returns of 2025: 60,000, 6,000 withheld: 44,250, tax 5,075, 925 back. The student: -565, or 1,000.
    citizen = dict(wages=60_000, federal_withholding=6_000)
    student = dict(wages=15_000, federal_withholding=1_000)
    couple = _filer("married_filing_separately", spouse=_student_spouse())
    est = _estimate(couple, 2025, spouse=IncomeSnapshot(**student), **citizen)
    assert _figures(est) == (360, 360, 1_925) and _says(est, "If your spouse is one", "$1,925", "no place for your spouse's country")
    entered = _estimate(couple, 2025, spouse=IncomeSnapshot(**student, itemized_deductions=15_750), **citizen)
    assert _figures(entered) == (1_925,) * 3 and _says(entered, "standard deduction by the tax treaty with India")
    assert not _says(entered, "$0 of the spouse's itemized deductions")
    # The other way round, entered: it was lost beside the citizen's standard deduction (360).
    mine = nonresident("India", spouse=_spouse().model_dump(mode="json", exclude_none=True))
    est = _estimate(mine, 2025, spouse=IncomeSnapshot(**citizen), itemized_deductions=15_750, **student)
    assert est.point == 1_925
    # The spouse of a student is no student.
    assert _figures(_estimate(_filer("married_filing_separately", spouse=_student_spouse("F-2")), 2025,
                              spouse=IncomeSnapshot(**student), **citizen)) == (360,) * 3


# ── a separate return and the other spouse's itemized deductions (IRC 63(c)(6)(A)) ──
ITEMIZES = "You cannot take it if your spouse itemizes deductions on a separate return"


@pytest.mark.parametrize("year, itemized, figures", [
    # Instructions for Form 1040 (2025), Married Filing Separately: "You also can't take the standard deduction if your spouse
    # itemizes deductions." Wages 60,000, 6,000 withheld. 2025: 44,250, tax 5,075; without it 60,000, tax 5,578.50 + 22% x
    # 11,550 = 8,119.50, so 8,120.
    (2025, None, (-2_120, 925, 925)),
    # Own itemized deductions of 9,000 then count: 51,000, tax 6,140. With 17,000 it makes no difference.
    (2025, 9_000, (-140, 925, 925)), (2025, 17_000, (1_075,) * 3),
    # 2019: 47,800, 4,543 + 22% x 8,350 = 6,380; 60,000: 9,064. 2024: 45,400: 5,219; 60,000: 5,426 + 22% x 12,875 = 8,259.
    (2019, None, (-3_064, -380, -380)), (2024, None, (-2_259, 781, 781)),
    # 2026: 43,900, 1,240 + 12% x 31,525 = 5,023; 60,000: 5,800 + 22% x 9,625 = 7,918.
    (2026, None, (-1_918, 977, 977)),
])
def test_the_range_of_a_separate_return_holds_a_spouse_who_itemizes(year, itemized, figures):
    income = dict(wages=60_000, federal_withholding=6_000) | ({} if itemized is None else dict(itemized_deductions=itemized))
    couple = _filer("married_filing_separately", spouse=_spouse())
    est = _past(couple, year, today=date(year + 1, 3, 1), **income)
    assert _figures(est) == figures
    lower = figures[1] - figures[0]
    assert _says(est, ITEMIZES, f"${lower:,} lower", "$9,000 recorded" if itemized else "none are recorded") == bool(lower)
    # A spouse without income and deductions settles it.
    told = _past(couple, year, today=date(year + 1, 3, 1), spouse=IncomeSnapshot(), **income)
    assert _figures(told) == (figures[1],) * 3 and not _says(told, ITEMIZES)


def test_only_a_separate_return_asks_what_the_spouse_deducts():
    child, income = _child("2015-05-05", lived_with_you=True), dict(wages=60_000, federal_withholding=6_000)
    for profile in (_filer("single"), _filer("married_filing_jointly", spouse=_spouse()), _filer(None, spouse=_spouse()),
                    # Pub. 501: head of household "allows you to choose the standard deduction even if your spouse chooses to itemize".
                    _filer("head_of_household", child, spouse=_spouse(), spouses_lived_apart_all_year=True)):
        assert not _says(_estimate(profile, 2025, **income), ITEMIZES)
    # The deduction of a student from India needs it too: 15,000 without it, tax 1,565; 1,000 withheld.
    mine = nonresident("India", spouse=_spouse().model_dump(mode="json", exclude_none=True))
    est = _estimate(mine, 2025, wages=15_000, federal_withholding=1_000, itemized_deductions=15_750)
    assert _figures(est) == (-565, 1_000, 1_000) and _says(est, ITEMIZES, "none are recorded", "$1,565 lower")
    # The spouse itemizes 40,000 of 90,000, 9,000 withheld: 50,000, tax 5,920. The student has nothing left to deduct.
    theirs = IncomeSnapshot(wages=90_000, federal_withholding=9_000, itemized_deductions=40_000)
    est = _estimate(mine, 2025, wages=15_000, federal_withholding=1_000, itemized_deductions=15_750, spouse=theirs)
    assert est.point == 3_080 - 565


def test_a_cash_gift_of_2026_counts_beside_a_spouse_who_itemizes():
    # IRC 170(p) asks only that one does not elect to itemize. 60,000 - 1,000 = 59,000: 5,800 + 22% x 8,625 = 7,698, 6,000
    # withheld: -1,698. The spouse: 150,000 - 40,000 = 110,000: 17,966 + 24% x 4,300 = 18,998, and 0.9% of the pay above 125,000,
    # 225; 28,000 withheld: 8,777. With two standard deductions 5,736 more tax on the one and 2,795 less on the other.
    est = _estimate(_filer("married_filing_separately", spouse=_spouse()), 2026, wages=60_000, federal_withholding=6_000,
                    charitable_cash_nonitemizer=1_000,
                    spouse=IncomeSnapshot(wages=150_000, federal_withholding=28_000, itemized_deductions=40_000))
    assert _figures(est) == (7_079,) * 3 and _amount(est, "nonitemizer_charitable_deduction") == -1_000


# ── boxes 3 to 6 that a Form W-2 was given without ───────────────────────────
BOXES = "(W-2 boxes 4 and 6) is not recorded, or not for every form"


def _two_jobs(boxes=False, names=("First Test Co", "Second Test Co")):
    """150,000 and 90,000 with 45,000 of income tax withheld; with ``boxes`` also the 6.2% and 1.45%."""
    return [dict(employer=name, box1=pay, box2=held) | (dict(box3=pay, box4=pay * 0.062, box5=pay, box6=pay * 0.0145) if boxes else {})
            for name, pay, held in zip(names, (150_000, 90_000), (30_000, 15_000))]


@pytest.mark.parametrize("year, low, high", [
    # 2025: 224,250, tax 40,199 + 32% x 26,950 = 48,823. Additional Medicare Tax, 0.9% x 40,000 = 360. The two employers took 9,300
    # and 5,580, 3,961.80 more than the 10,918.20 of the year (Schedule 3 line 11).
    (2025, 45_000 - 48_823 - 360, -221),
    # 2019: 227,800, tax 46,628.50 + 35% x 23,700 = 54,923.50. 8,239.80 from the first employer, 5,580 too much from the second.
    (2019, 45_000 - 54_924 - 360, -4_704),
])
def test_missing_boxes_of_a_form_are_no_zeros(year, low, high):
    est = _past(_filer("single"), year, today=date(year + 1, 3, 1), w2s=_two_jobs())
    assert _figures(est) == (low, low, high) and _amount(est, "additional_medicare_tax") == 360
    assert _says(est, BOXES, "If your employers took the usual amounts, the result is", f"${high - low:,} higher")
    assert _says(est, "Box 1 wages stood in for box 5", "box 5 of every form")
    # With the boxes there is one figure, and nothing to ask.
    if year == 2025:
        est = _estimate(_filer("single"), year, w2s=_two_jobs(boxes=True))
        assert _figures(est) == (high,) * 3 and not _says(est, BOXES)
    # From one employer nothing comes back.
    est = _past(_filer("single"), year, today=date(year + 1, 3, 1), w2s=_two_jobs(names=("One Test Co",) * 2))
    assert _figures(est) == (low,) * 3 and not _says(est, BOXES)


def test_the_medicare_tax_of_a_high_pay_may_be_withheld():
    # IRC 3102(f): the employer takes 0.9% of what it pays above 200,000. 240,000 with 50,000 withheld: 48,823 and 360.
    form = dict(box1=240_000, box2=50_000)
    est = _estimate(_filer("single"), 2025, w2s=[form])
    assert _figures(est) == (1_177,) * 3 and _says(est, "the employer itself withholds the 0.9%")
    # A total without forms can be the pay of several employers.
    est = _estimate(_filer("single"), 2025, wages=240_000, federal_withholding=50_000)
    assert _figures(est) == (817, 817, 1_177) and _says(est, BOXES, "one employer gave you all this pay", "$360 higher")
    full = form | dict(box3=176_100, box4=10_918.20, box5=240_000, box6=3_840)
    assert _figures(_estimate(_filer("single"), 2025, w2s=[full])) == (1_177,) * 3


def test_box_6_without_box_5_is_no_refund():
    # Form 8959 credits what is above 1.45% of box 5. 60,000 with 870 in box 6: 44,250, tax 5,075, 925 back. It was 1,795.
    est = _estimate(_filer("single"), 2025, w2s=[dict(box1=60_000, box2=6_000, box6=870)])
    assert _figures(est) == (925,) * 3


def test_box_1_takes_up_the_wage_base_of_a_profit():
    # Pay 150,000, profit 50,000. Social Security tax on 176,100 - 150,000 = 26,100: 3,236.40; Medicare 2.9% x 46,175 = 1,339.08.
    form = dict(box1=150_000, box2=30_000)
    est = _estimate(_filer("single"), 2025, w2s=[form], self_employment_net=50_000)
    assert _amount(est, "se_tax") == 4_575 and _says(est, "box 1 wages stood in for them")


def test_the_forms_of_a_couple_may_be_one_person_s():
    est = _estimate(_filer("married_filing_jointly", spouse=_spouse()), 2025, w2s=_two_jobs())
    assert est.high == est.point + 3_962 and _says(est, BOXES, "from different employers of one person", "$3,962 higher")


# ── Form 1095-A without the second lowest cost silver plan (Form 8962) ───────
GAP = "The premium tax credit needs columns A and B of Form 1095-A"


@pytest.mark.parametrize("year, amounts, figures, words", [
    # Single, 40,000, 4,000 withheld. 2025: tax on 24,250 2,675; of 4,000 paid in advance the table lets 975 be repaid (265% of the
    # poverty line). The credit is never more than the premium of one's own plan (Form 8962 line 11e).
    (2025, dict(aca_premiums=7_200, aca_aptc=4_000), (350, 350, 1_325 + 7_200 - 4_000), "silver plan (column B, aca_slcsp) is not"),
    (2025, dict(aca_premiums=7_200), (1_325, 1_325, 1_325 + 7_200), "silver plan (column B, aca_slcsp) is not"),
    # The advance payments alone: a credit of the same amount repays nothing.
    (2025, dict(aca_aptc=4_000), (350, 350, 1_325), "are not recorded"),
    # The silver plan alone: 7,800 less 4.6% of 40,000, 1,840.
    (2025, dict(aca_slcsp=7_800), (1_325, 1_325, 1_325 + 5_960), "your own premium (column A, aca_premiums) is not"),
    # 2026 repays everything: tax on 23,900 2,623. 2024: tax on 25,400 2,819.
    (2026, dict(aca_premiums=7_200, aca_aptc=4_000), (-2_623, -2_623, 1_377 + 3_200), "silver plan (column B, aca_slcsp) is not"),
    (2024, dict(aca_premiums=7_200), (1_181, 1_181, 1_181 + 7_200), "silver plan (column B, aca_slcsp) is not"),
])
def test_a_missing_column_of_form_1095a_leaves_the_credit_open(year, amounts, figures, words):
    est = _past(_living_in(_filer("single"), year, "CA"), year, today=date(year + 1, 3, 1), wages=40_000,
                federal_withholding=4_000, **amounts)
    assert _figures(est) == figures and _says(est, GAP, words, f"${figures[2] - figures[1]:,} higher")
    assert not _says(est, "Premium tax credit reconciled with")


def test_nobody_else_is_asked_for_the_columns_of_form_1095a():
    income = dict(wages=40_000, federal_withholding=4_000)

    def ask(profile, **more):
        return _estimate(_living_in(profile, 2025, "CA"), 2025, **income, **more)

    # Everything given, 7,800 - 1,840 = 5,960 of credit, 1,960 above the advance payments.
    est = ask(_filer("single"), aca_premiums=7_200, aca_slcsp=7_800, aca_aptc=4_000)
    assert _figures(est) == (3_285,) * 3 and not _says(est, GAP) and _says(est, "Premium tax credit reconciled with")
    # No credit on a separate return, and none for somebody whom another person can claim.
    est = ask(_filer("married_filing_separately", spouse=_spouse()), aca_premiums=7_200, spouse=IncomeSnapshot())
    assert not _says(est, GAP) and _says(est, "MFS filers are generally not eligible for the premium tax credit")
    assert not _says(ask(_filer("single", me=CLAIMABLE), aca_premiums=7_200), GAP)
    # Years without the figures of the form say so for a premium alone too.
    assert _says(_past(_filer("single"), 2022, aca_premiums=7_200, **income), "the premium tax credit is NOT computed for 2022")


# ── pay that a tax treaty leaves untaxed (Pub. 901; the treaty files) ────────
UNTAXED = "Nothing is recorded in treaty_exempt_income, so this estimate taxes all of the pay entered"


@pytest.mark.parametrize("country, visa, year, pay, figures, words", [
    # Treaty with China, Art. 20(c): up to 5,000. 15,000 of pay, 1,000 withheld: tax 1,565 in 2025 (above); 10,000: 1,003.
    ("China", "F-1", 2025, 15_000, (-565, -565, -3), "up to $5,000 a year of the pay of a student or trainee"),
    # 2019: 1,609 and 970 + 12% x 325 = 1,009. 2026: 1,555 and 1,003.
    ("China", "J-1 student", 2019, 15_000, (-609, -609, -9), "Art. 20(c)"),
    ("China", "F-1", 2026, 15_000, (-555, -555, -3), "Art. 20(c)"),
    # South Korea, Art. 21(1): 2,000. 13,000: 1,192.50 + 12% x 1,100 = 1,325.
    ("South Korea", "F-1", 2025, 15_000, (-565, -565, -325), "up to $2,000 a year"),
    # Canada, Art. XV: all pay of at most 10,000, and nothing of more. 8,000: 803. 10,001: 1,003.
    ("Canada", "F-1", 2025, 8_000, (197, 197, 1_000), "at most $10,000 in all"),
    ("Canada", "F-1", 2025, 10_001, (-3, -3, -3), None),
    # Teachers and researchers: China 3 years (Art. 19), India 2 (Art. 22), Canada none.
    ("China", "J-1 researcher", 2025, 15_000, (-565, -565, 1_000), "not taxed for up to 3 years"),
    ("India", "J-1 professor", 2025, 15_000, (-565, -565, 1_000), "Whoever stays longer loses this for the whole time"),
    ("Canada", "J-1 researcher", 2025, 15_000, (-565,) * 3, None),
    # No such pay in the treaty with Mexico, and an H-1B holder does not study.
    ("Mexico", "F-1", 2025, 15_000, (-565,) * 3, None), ("China", "H-1B", 2025, 15_000, (-565,) * 3, None),
])
def test_pay_that_a_treaty_may_leave_untaxed_is_the_high_end(country, visa, year, pay, figures, words):
    est = _past(nonresident(country, visa=visa, days=40 if visa == "H-1B" else 365, year=year), year, today=date(year + 1, 3, 1),
                wages=pay, federal_withholding=1_000)
    assert _figures(est) == figures
    assert _says(est, UNTAXED, words, f"${figures[2] - figures[1]:,} higher") if words else not _says(est, UNTAXED)


def test_the_limit_for_a_student_s_pay_is_one_for_all_work():
    # 3,000 as an employee and 4,000 on one's own, 500 withheld, 2025: 7,000 less 20% of 4,000 = 6,200, tax 623. Without the
    # 3,000 and 2,000 of the profit: 2,000 less 20% = 1,600, tax 161 (10% of 1,612.50, a row of $25).
    est = _estimate(nonresident("China"), 2025, wages=3_000, self_employment_net=4_000, federal_withholding=500)
    assert _figures(est) == (-123, -123, 339) and _says(est, UNTAXED, "$462 higher")
    assert not _says(_estimate(nonresident("Canada"), 2025, self_employment_net=4_000), UNTAXED)


def test_exempt_pay_that_is_recorded_is_not_asked_for():
    pay = dict(wages=15_000, federal_withholding=1_000)
    for recorded, refund in ((0, -565), (5_000, -3)):
        est = _estimate(nonresident("China"), 2025, treaty_exempt_income=recorded, treaty_exempt_on_1042s=0, **pay)
        assert _figures(est) == (refund,) * 3 and not _says(est, UNTAXED)


def test_a_student_who_has_become_a_resident_keeps_the_treaty_with_china():
    # In the United States since 2018, so a resident of 2025: 30,000, 2,000 withheld: 14,250, tax 1,475; with 25,000 9,250, 928.
    def student(country):
        days = {year: _ans(365) for year in range(2018, 2026)}
        profile = nonresident(country)
        stay = profile.immigration.visa_timeline[0].model_copy(update={"start": date(2018, 1, 10)})
        return profile.model_copy(update={
            "immigration": profile.immigration.model_copy(update={"visa_timeline": [stay], "first_us_entry": _ans(stay.start)}),
            "residency_facts": profile.residency_facts.model_copy(update={"days_in_us": days})})
    pay = dict(wages=30_000, federal_withholding=2_000)
    est = _estimate(student("China"), 2025, **pay)
    assert _figures(est) == (525, 525, 1_072) and _says(est, UNTAXED, "$547 higher")
    # The treaty with South Korea ends after five years (Art. 21(1)(a)).
    assert _figures(_estimate(student("South Korea"), 2025, **pay)) == (525,) * 3


def test_who_is_told_to_look_up_a_treaty_that_has_no_file_here():
    pay, words = dict(wages=15_000, federal_withholding=1_000), "(IRS Publication 901)"
    est = _estimate(nonresident("Germany"), 2025, **pay)
    assert _figures(est) == (-565,) * 3 and _says(est, "no amounts of the tax treaty with Germany", words, "in treaty_exempt_income")
    couple = _filer("married_filing_separately", spouse=_student_spouse())
    est = _estimate(couple, 2025, wages=60_000, spouse=IncomeSnapshot(**pay))
    assert _says(est, "no place for your spouse's country", words, "in income.spouse.treaty_exempt_income")
    assert not _says(_estimate(nonresident("Germany", visa="H-1B", days=40), 2025, **pay), words)
    assert not _says(_estimate(nonresident("Germany"), 2025, interest=100), words)


# ── the limit on investment income of the earned income credit (Pub. 596, Rule 6) ──
@pytest.mark.parametrize("year, pay, withheld, interest, with_credit, without", [
    # Head of household, child of 10. 2025: 30,000 + 11,940 - 23,625 = 18,315, tax 1,859, all paid by the credit of 2,200, 341
    # of it back; earned income credit at 41,925: 4,328 - 15.98% x 18,575 = 1,360. With 11,951 the tax is the same.
    (2025, 30_000, 1_000, 11_940, 1_000 + 341 + 1_360, 1_000 + 341),
    # 2019, limit 3,600: 23,600 - 18,350 = 5,250, tax 528; of 2,000 1,400 back; 3,526 - 15.98% x 4,595 = 2,792.
    (2019, 20_000, 0, 3_600, 1_400 + 2_792, 1_400),
])
def test_investment_income_above_the_limit_ends_the_earned_income_credit_with_a_word(
        year, pay, withheld, interest, with_credit, without):
    parent = _filer("head_of_household", _child(f"{year - 10}-05-05"))
    limit = {2019: 3_600, 2025: 11_950}[year]
    said = (f"interest, dividends and net gains come to ${limit + 1:,}, and above ${limit:,} there is none for {year}",)
    est = _past(parent, year, today=date(year + 1, 3, 1), wages=pay, federal_withholding=withheld, interest=interest)
    assert _figures(est) == (with_credit,) * 3 and not _says(est, *said)
    # Tax-exempt interest counts too, and nobody was asked for it.
    assert _says(est, f"tax-exempt interest of more than ${limit - interest:,} (Form 1099-INT, box 8")
    est = _past(parent, year, today=date(year + 1, 3, 1), wages=pay, federal_withholding=withheld, interest=limit + 1)
    assert _figures(est) == (without,) * 3 and _says(est, *said) and not _says(est, "tax-exempt interest of more than")


def test_the_limit_on_investment_income_is_named_only_where_it_takes_a_credit():
    # A joint return adds up both spouses: 7,000 each is more than the 11,600 of 2024.
    couple = _filer("married_filing_jointly", _child("2014-05-05"), spouse=_spouse())
    est = _past(couple, 2024, today=date(2025, 3, 1), wages=20_000, interest=7_000, spouse=IncomeSnapshot(wages=10_000, interest=7_000))
    assert _says(est, "come to $14,000, and above $11,600 there is none for 2024")
    # Single without a child, 40 years, 35,000 in all: no credit with or without the limit.
    est = _estimate(_filer("single"), 2025, wages=15_000, interest=20_000)
    assert not _says(est, "No earned income credit") and not _says(est, "tax-exempt interest of more than")


# ── dividends without box 1b of Form 1099-DIV ────────────────────────────────
BOX_1B = "which part of yours is qualified is not recorded (Form 1099-DIV, box 1b)"


@pytest.mark.parametrize("year, none, all_of_them", [
    # Single, 60,000 of pay, 6,000 withheld, dividends 10,000. 2025: 54,250, tax 5,578.50 + 22% x 5,800 = 6,855; all qualified:
    # 44,250 at 5,075, 4,100 up to 48,350 free, 15% of 5,900 = 885.
    (2025, 6_000 - 6_855, 6_000 - 5_960),
    # 2019: 57,800, 4,543 + 22% x 18,350 = 8,580; 47,800 at 4,543 + 22% x 8,350 = 6,380 and 15% of 10,000.
    (2019, 6_000 - 8_580, 6_000 - 7_880),
])
def test_dividends_that_may_be_qualified_are_in_the_range(year, none, all_of_them):
    income, today = dict(wages=60_000, federal_withholding=6_000, dividends=10_000), date(year + 1, 3, 1)
    est = _past(_filer("single"), year, today=today, **income)
    assert _figures(est) == (none, none, all_of_them) and _says(est, BOX_1B, f"${all_of_them - none:,} higher")
    assert _figures(_past(_filer("single"), year, today=today, **income, qualified_dividends=0)) == (none,) * 3


def test_who_is_asked_for_box_1b():
    # Of a couple only the one without it. 120,000 of pay, 2,000 of qualified dividends and 10,000 of the spouse: 98,500 at
    # 11,157 + 22% x 1,575 = 11,504, and 15% of 2,000. If the 10,000 are qualified too: 88,500 at 10,146, 8,200 up to 96,700
    # free, 15% of 3,800 = 570.
    couple, mine = _filer("married_filing_jointly", spouse=_spouse()), dict(wages=90_000, dividends=2_000, qualified_dividends=2_000)
    est = _estimate(couple, 2025, spouse=IncomeSnapshot(wages=30_000, dividends=10_000), **mine)
    assert _figures(est) == (-11_804, -11_804, -10_716) and _says(est, BOX_1B, "$1,088 higher")
    given = _estimate(couple, 2025, spouse=IncomeSnapshot(wages=30_000, dividends=10_000, qualified_dividends=10_000), **mine)
    assert _figures(given) == (est.high,) * 3
    # A nonresident's dividends have one flat rate, and income without a tax has nothing to win.
    assert not _says(_estimate(nonresident("Brazil"), 2025, wages=20_000, dividends=1_000), BOX_1B)
    assert not _says(_estimate(_filer("single"), 2025, wages=9_000, dividends=500), BOX_1B)


# ── what a student exempt from Social Security tax can claim back ────────────
@pytest.mark.parametrize("boxes, taken, claim", [
    # 10,000 at 6.2% and at 1.45%.
    ({"box4": 620, "box6": 145}, "$765 of Social Security and Medicare tax (W-2 boxes 4 and 6)", "would recover the $765."),
    ({"box4": 0, "box6": 145}, "$145 of Medicare tax (W-2 box 6)", "would recover the $145."),
    ({"box4": 620, "box6": 0}, "$620 of Social Security tax (W-2 box 4)", "would recover the $620."),
    ({"box4": 620}, "$620 of Social Security tax (W-2 box 4)", "AT LEAST the $620 PLUS the box-6 Medicare tax"),
    ({"box6": 145}, "$145 of Medicare tax (W-2 box 6)", "AT LEAST the $145 PLUS the box-4 Social Security tax"),
])
def test_the_claim_for_tax_withheld_by_mistake_counts_box_6(boxes, taken, claim):
    form = W2Facts(employer="College", box1=10_000, box2=900, box3=10_000, box5=10_000, **boxes)
    assert _says(_estimate(nonresident("Brazil"), 2025, w2s=[form]), taken, "Form 843", claim)
    # The same for a spouse who is the student. 60,000 of pay of a citizen beside it.
    couple = _filer("married_filing_separately", spouse=_spouse().model_copy(update={
        "us_person": _ans(False), **{k: getattr(nonresident("Brazil"), k) for k in ("immigration", "residency_facts")}}))
    assert _says(_estimate(couple, 2025, wages=60_000, spouse=IncomeSnapshot(w2s=[form])), f"Your spouse's {taken}", claim)


def test_a_student_from_whom_nothing_was_withheld_has_no_claim():
    form = W2Facts(employer="College", box1=10_000, box2=900, box3=0, box4=0, box5=0, box6=0)
    assert not _says(_estimate(nonresident("Brazil"), 2025, w2s=[form]), "Form 843")


# ── itemized deductions entered, and nobody said whether the filer is blind ──
def test_blindness_is_named_beside_itemized_deductions_too():
    # Single, 60,000 of pay: 44,250 at 5,075. Blind, the deduction is 15,750 + 2,000: 42,250 at 4,835, 1,165 back.
    income = dict(wages=60_000, federal_withholding=6_000)
    low = _estimate(_filer("single"), 2025, itemized_deductions=9_000, **income)
    assert _figures(low) == (925,) * 3
    assert _says(low, "takes the standard deduction of $15,750", "itemized deductions of $9,000 you entered")
    assert _says(low, "identity.blind", "a refund of about $1,165")
    # 17,000 itemized is more than 15,750 and less than 17,750: 43,000 at 4,925.
    high = _estimate(_filer("single"), 2025, itemized_deductions=17_000, **income)
    assert _figures(high) == (1_075,) * 3 and not _says(high, "takes the standard deduction of")
    assert _says(high, "identity.blind", "a refund of about $1,165")
    # 20,000 is more in any case, and an answer ends the question.
    assert not _says(_estimate(_filer("single"), 2025, itemized_deductions=20_000, **income), "Blindness")
    assert not _says(_estimate(_filer("single", me={"blind": False}), 2025, itemized_deductions=9_000, **income), "Blindness")


def test_the_blindness_of_a_spouse_beside_itemized_deductions():
    # Joint, 90,000: 58,500, row 58,500-58,550: 2,385 + 12% of 34,675 = 6,546. A blind spouse adds 1,600: 56,900, 6,354.
    couple = _filer("married_filing_jointly", me={"blind": False}, spouse=_spouse())
    est = _estimate(couple, 2025, wages=90_000, federal_withholding=9_000, itemized_deductions=9_000)
    assert _figures(est) == (2_454,) * 3 and _says(est, "If your spouse is blind", "a refund of about $2,646")


# ── a dependent without a Social Security number needs another number ────────
@pytest.mark.parametrize("year, refund, without", [
    # Head of household, 30,000 of pay, 1,000 withheld, a child of 10: the credit for other dependents is 500. 2025: 6,375 at
    # 638. 2019: 30,000 - 18,350 = 11,650 at 1,168.
    (2025, 862, "a refund of about $362"), (2019, 332, "owing about $168"),
])
def test_the_credit_for_a_dependent_without_a_number_names_its_condition(year, refund, without):
    kid = _child(f"{year - 10}-05-05", ssn=False, lived_with_you=True, is_us_citizen_national_or_resident=True)
    est = _estimate(_filer("head_of_household", kid), year, wages=30_000, federal_withholding=1_000)
    assert est.point == refund and _says(est, "an ITIN or ATIN", f"due date of your {year} return", without)
    numbered = _child(f"{year - 10}-05-05", lived_with_you=True, is_us_citizen_national_or_resident=True)
    assert not _says(_estimate(_filer("head_of_household", numbered), year, wages=30_000), "an ITIN or ATIN")


# ── who files is not recorded ────────────────────────────────────────────────
def test_nobody_recorded_whether_the_filer_is_a_citizen_or_resident():
    # Single, 60,000 of pay, 6,000 withheld: 925 back. A nonresident has no standard deduction: tax on 60,000 is 8,120.
    unknown = _filer("single")
    unknown.identity.us_person = None
    est = _estimate(unknown, 2025, wages=60_000, federal_withholding=6_000)
    assert _figures(est) == (925,) * 3 and _says(est, "identity.us_person", "owing about $2,120")
    assert any("identity.us_person" in line for line in est.what_would_change_it)
    assert not _says(_estimate(_filer("single"), 2025, wages=60_000), "identity.us_person")


# ── pay without a word on the tax withheld ───────────────────────────────────
def test_pay_without_the_tax_withheld_from_it_is_told():
    silent, given = _filer("single"), "federal income tax withheld from your pay is not recorded"
    assert _says(_estimate(silent, 2025, wages=60_000), given) and not _says(_estimate(silent, 2025, wages=60_000, federal_withholding=0), given)
    forms = [W2Facts(employer="Mill", box1=40_000, box2=4_000), W2Facts(employer="Dock", box1=20_000)]
    assert _says(_estimate(silent, 2025, w2s=forms), given) and not _says(_estimate(silent, 2025, w2s=forms[:1]), given)
    assert not _says(_estimate(silent, 2025, w2s=forms, federal_withholding=6_000), given)
    assert not _says(_estimate(silent, 2025, interest=5_000), given)
    couple = _filer("married_filing_jointly", spouse=_spouse())
    est = _estimate(couple, 2025, wages=60_000, federal_withholding=6_000, spouse=IncomeSnapshot(wages=20_000))
    assert _says(est, "withheld from your spouse's pay is not recorded")


# ── the conditions of the American opportunity credit ────────────────────────
def test_the_american_opportunity_credit_names_its_conditions():
    # Single, 60,000 of pay, 6,000 withheld: 925 and the credit for 4,000 of expenses, 2,000 + 25% of 2,000.
    income = dict(wages=60_000, federal_withholding=6_000, aotc_qualified_expenses=[4_000])
    est = _estimate(_filer("single"), 2025, **income)
    assert est.point == 3_425
    assert _says(est, "American opportunity credit ($2,500 here)", "first four years of college", "a refund of about $925")
    # No credit on a separate return, so no conditions.
    assert not _says(_estimate(_filer("married_filing_separately", spouse=_spouse()), 2025, **income), "first four years of college")
    # A couple with the expenses on the spouse's side: 80,000 - 31,500 = 48,500 at 5,346, 654 back without the credit.
    couple = _filer("married_filing_jointly", spouse=_spouse())
    est = _estimate(couple, 2025, wages=60_000, federal_withholding=6_000,
                    spouse=IncomeSnapshot(wages=20_000, federal_withholding=0, aotc_qualified_expenses=[4_000]))
    assert est.point == 3_154 and _says(est, "first four years of college", "a refund of about $654")


# ── a child without a number in the family of somebody on a visa ─────────────
def test_a_home_with_a_visa_holder_does_not_make_a_child_a_resident():
    # Head of household, 60,000 of pay, 6,000 withheld: 36,375 at 4,025, 1,975 back, and 500 for a child without a number. The
    # parent is a resident in H-1B status; the child may be here in F-2 or J-2 status, whose days do not count (7701(b)(5)).
    kid, income = _child("2015-05-05", ssn=False, lived_with_you=True), dict(wages=60_000, federal_withholding=6_000)
    on_visa = _filer("head_of_household", kid, me={"us_person": False}).model_copy(update={
        "immigration": Immigration(visa_timeline=[VisaPeriod(status="H-1B", start=date(2020, 3, 1), provenance=US)]),
        "residency_facts": ResidencyFacts(days_in_us={y: _ans(350) for y in (2023, 2024, 2025)})})
    est = _estimate(on_visa, 2025, **income)
    assert _figures(est) == (1_975, 2_475, 2_475) and _says(est, "neither a U.S. citizen, national nor resident", "about $1,975")
    # At home with a U.S. citizen the days of the year make a resident of the child.
    assert _figures(_estimate(_filer("head_of_household", kid), 2025, **income)) == (2_475,) * 3
