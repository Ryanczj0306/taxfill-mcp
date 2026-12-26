"""estimate_refund for nonresidents (2026-12-23): what Form 1040-NR allows and how it taxes income in its own way.

Fictional households. Every figure is worked by hand from the official text named beside it, with the Tax Table (the tax on
the middle of each $50 band)."""
from __future__ import annotations

import pytest

from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.estimate_nra import GAIN_DAYS, STATUTORY_RATE
from taxfill_core.intake import intake_checklist
from taxfill_core.knowledge import load_knowledge
from taxfill_core.scenarios import compare_scenarios
from taxfill_core.schemas.profile import Profile

US = {"kind": "user_stated"}
CHILD = {"name": "Kid", "relationship": "child", "dob": "2018-05-01", "has_ssn": True, "provenance": US}


def a(value):
    return {"value": value, "provenance": US}


# No pay that a treaty leaves untaxed: a student from China, South Korea or Canada who does not say so has a range.
NO_TREATY = {"treaty_exempt_income": 0}

# Everybody is under 65: without a date of birth the range also holds the figure of a person of 65.
BORN = a("1990-06-01")

# A spouse in F-2 status since August 2023: a nonresident in 2025.
F2 = {"us_person": a(False), "dob": BORN, "immigration": {"visa_timeline": [{"start": "2023-08-14", "status": "F-2", "provenance": US}]},
      "residency_facts": {"days_in_us": {"2023": a(140), "2024": a(366), "2025": a(365)}}}


def nonresident(country=None, *, year=2025, visa="F-1", days=365, spouse=None, status=None, children=(), qualified="none_of_these",
                **more):
    """In F-1 status since August of two years before ``year``, so a nonresident all year; in another status since
    September of ``year``."""
    me = {"us_person": a(False), "dob": a("1996-01-01"), "qualified_alien_status": a(qualified)}
    if country is not None:
        me["citizenship_country"] = a(country)
    household = {"marital_status": a("married" if spouse is not None else "unmarried"), "dependents": list(children)}
    if spouse is not None:
        household["spouse"] = spouse
    household["filing_status"] = a(status or ("married_filing_separately" if spouse is not None else "single"))
    start = f"{year - 2}-08-14" if visa == "F-1" else f"{year}-09-23"
    counts = {str(year - 1): a(365), str(year - 2): a(140)} if visa == "F-1" else {str(year - 1): a(0), str(year - 2): a(0)}
    if days is not None:
        counts[str(year)] = a(days)
    return Profile.model_validate({
        "identity": me, "household": household, "residency_facts": {"days_in_us": counts},
        "immigration": {"visa_timeline": [{"start": start, "status": visa, "provenance": US}]}, **more})


def ends(est):
    return est.low, est.point, est.high


def amount(est, slot):
    return sum(line.amount for line in est.composition if line.slot == slot)


def note(est, words):
    """The one assumption that has these words."""
    found = [text for text in est.assumptions if words in text]
    assert len(found) == 1, (words, est.assumptions)
    return found[0]


def silent(est, words):
    return not any(words in text for text in (*est.assumptions, *est.what_would_change_it))


# ── B1: the credits for the dependents on Form 1040-NR ───────────────────────
# Instructions for Form 1040-NR (2025) p. 21, line 19: "To claim the child tax credit or the credit for other dependents on
# Form 1040-NR in full, you must be a U.S. national or a resident of Canada or Mexico. Residents of South Korea and India
# can claim the credits on Form 1040-NR to the extent described in chapter 5 of Pub. 519. No other persons filing Form
# 1040-NR can claim the child tax credit or the credit for other dependents." The same stands on 2019 to 2026 (draft).
CREDITS = "The credits for your dependents are"


@pytest.mark.parametrize("year,country,right", [
    # One child, wages 30,000, 3,000 withheld, no deduction. The tax on 30,000 by the Tax Table: 2019 970 + 12% of 20,325
    # = 3,409; 2021 995 + 2,409 = 3,404; 2024 1,160 + 2,211 = 3,371; 2025 1,192.50 + 2,172 = 3,365; 2026 1,240 + 2,115 =
    # 3,355. The child tax credit is 2,000, in 2021 3,600 (the child is 3), from 2025 2,200.
    (2019, "China", 3_000 - 3_409), (2019, "Mexico", 3_000 - 3_409 + 2_000),
    (2021, "China", 3_000 - 3_404), (2021, "Mexico", 3_000 - 3_404 + 3_600),
    (2024, "China", 3_000 - 3_371), (2024, "Canada", 3_000 - 3_371 + 2_000),
    (2025, "China", 3_000 - 3_365), (2025, "Mexico", 3_000 - 3_365 + 2_200),
    (2026, "China", 3_000 - 3_355), (2026, "Canada", 3_000 - 3_355 + 2_200),
])
def test_only_some_nonresidents_have_a_child_credit(year, country, right):
    est = estimate_refund(nonresident(country, year=year, children=[CHILD]), year,
                          IncomeSnapshot(wages=30_000, federal_withholding=3_000, **NO_TREATY))
    assert est.federal_return == "1040-NR" and ends(est) == (right, right, right)
    text = note(est, CREDITS)
    assert f"Your recorded citizenship, {country}, is taken as the country you are a resident of." in text
    if country == "China":
        assert text.startswith("The credits for your dependents are not counted on Form 1040-NR.")
        assert silent(est, "Child Tax Credit, EITC") and silent(est, "with a work-eligible SSN")
    else:
        # Not a resident of that country after all: the figure of the Chinese student of the same year.
        without = right - {2019: 2_000, 2021: 3_600, 2024: 2_000}.get(year, 2_200)
        assert text.endswith(f"If you are not a resident of {country}, this estimate is owing about ${-without:,}.")


@pytest.mark.parametrize("country,visa,answer,words", [
    # N2 of the sweep: wages 60,000, 8,000 withheld. Tax 5,578.50 + 22% of 11,550 = 8,119.50, so 8,120: 120 owed. With the
    # credit 2,080 back. A student from India may also take the standard deduction: 44,250, tax 5,075, so 5,125 back.
    ("South Korea", "F-1", (-120, -120, 2_080), "a child who lived with you in the United States at some time in 2025"),
    ("India", "F-1", (-120, -120, 5_125), "a student or business apprentice under Article 21(2) of the tax treaty"),
    ("India", "H-1B", (-120, -120, -120), "No student status is recorded for 2025."),
    (None, "F-1", (-120, -120, 5_125), "Record identity.citizenship_country, or residency_facts.home_country."),
    ("Brazil", "F-1", (-120, -120, -120), "only U.S. nationals and residents of Canada and Mexico"),
])
def test_what_is_not_recorded_about_the_child_credit_is_in_the_range(country, visa, answer, words):
    profile = nonresident(country, visa=visa, days=365 if visa == "F-1" else 100, children=[CHILD])
    est = estimate_refund(profile, 2025, IncomeSnapshot(wages=60_000, federal_withholding=8_000, **NO_TREATY))
    assert est.federal_return == "1040-NR" and ends(est) == answer
    text = note(est, CREDITS)
    assert words in text and ("With the credits this estimate is a refund of about $2,080." in text) == (answer[2] > 0)


def test_a_us_national_has_the_credits_of_a_citizen():
    est = estimate_refund(nonresident("China", children=[CHILD], qualified="us_national"), 2025,
                          IncomeSnapshot(wages=30_000, federal_withholding=3_000, **NO_TREATY))
    assert ends(est) == (1_835, 1_835, 1_835) and silent(est, CREDITS)


def test_the_refundable_part_and_the_household_of_the_premium_credit_follow_the_same_rule():
    # Wages 15,000, 500 withheld: tax 1,192.50 + 12% of 3,100 = 1,564.50, so 1,565. From Mexico the credit of 2,200 pays it
    # and 635 comes back (line 28; the limits are 1,700 and 15% of 12,500 = 1,875).
    income = IncomeSnapshot(wages=15_000, federal_withholding=500)
    mexico = estimate_refund(nonresident("Mexico", children=[CHILD]), 2025, income)
    assert mexico.point == 500 + 635 and amount(mexico, "actc_refundable") == -635
    assert estimate_refund(nonresident("Japan", children=[CHILD]), 2025, income).point == 500 - 1_565
    # Form 1040-NR instructions p. 2: the premium tax credit for dependents has the same limit, so the tax family is one.
    aca = IncomeSnapshot(wages=30_000, aca_premiums=6_000, aca_slcsp=6_000)
    alone = estimate_refund(nonresident("China"), 2025, aca)
    assert estimate_refund(nonresident("China", children=[CHILD]), 2025, aca).point == alone.point


def test_a_missing_birth_date_is_no_question_to_someone_without_the_credit():
    no_date = {**CHILD, "dob": None, "has_ssn": None}
    income = IncomeSnapshot(wages=30_000, federal_withholding=3_000)
    assert silent(estimate_refund(nonresident("China", children=[no_date]), 2025, income), "no date of birth on file")
    assert not silent(estimate_refund(nonresident("Canada", children=[no_date]), 2025, income), "no date of birth on file")


@pytest.mark.parametrize("year,spouse_status,right", [
    # You: wages 30,000, 3,000 withheld, tax 3,365 (2025) or 3,355 (2026). Your spouse files Form 1040 and can claim the
    # child: 2025 wages 40,000 less 15,750 = 24,250, tax 1,192.50 + 12% of 12,350 = 2,674.50, so 2,675 less 2,200 = 475
    # against 3,000 withheld. 2026 wages 20,000 less 16,100 = 3,900, tax 393 paid by the credit, 1,700 of it refundable,
    # and 500 withheld. Schedule 3-A pays the 1,700 to a U.S. citizen, not to a person in H-1B status.
    (2025, None, -365 + 3_000 - 475), (2026, None, -355 + 500 + 1_700), (2026, "H-1B", -355 + 500)])
def test_the_child_goes_on_the_separate_return_of_a_spouse_who_files_form_1040(year, spouse_status, right):
    spouse = {"us_person": a(spouse_status is None), "dob": BORN}
    if spouse_status:
        spouse |= {
            "immigration": {"visa_timeline": [{"start": "2021-10-01", "status": spouse_status, "provenance": US}]},
            "residency_facts": {"days_in_us": {str(y): a(365) for y in range(year - 2, year + 1)}}}
    theirs = IncomeSnapshot(wages=40_000, federal_withholding=3_000) if year == 2025 else (
        IncomeSnapshot(wages=20_000, federal_withholding=500))
    est = estimate_refund(nonresident("China", year=year, spouse=spouse, children=[CHILD]), year,
                          IncomeSnapshot(wages=30_000, federal_withholding=3_000, spouse=theirs))
    assert est.filing_status_used == "married_filing_separately" and est.point == right
    assert "are counted on your spouse's separate Form 1040, not on your Form 1040-NR" in note(est, "Your dependents are")
    assert silent(est, "allocated to the primary taxpayer")
    if year == 2025:
        assert "(household.spouse.tax_id)" in note(est, "No tax ID is recorded")
    elif spouse_status:
        assert "your spouse's recorded status, 'H-1B', is not on the list" in note(est, "Schedule 3-A lowers this estimate")
        assert not silent(est, "if your spouse is a U.S. citizen, a U.S. national or a qualified alien")
    else:
        assert "your spouse is recorded as a U.S. citizen" in note(est, "Schedule 3-A holds nothing back")


def test_a_spouse_without_a_form_1040_brings_no_credit_and_one_without_amounts_is_named():
    income = IncomeSnapshot(wages=30_000, federal_withholding=3_000, **NO_TREATY)
    both = estimate_refund(nonresident("China", spouse=F2, children=[CHILD]), 2025,
                           income.model_copy(update={"spouse": IncomeSnapshot()}))
    assert ends(both) == (-365, -365, -365) and silent(both, "separate Form 1040")
    citizen = estimate_refund(nonresident("China", spouse={"us_person": a(True), "dob": BORN}, children=[CHILD]), 2025, income)
    assert citizen.point == -365
    assert "Your spouse can claim them on a separate Form 1040 as a U.S. citizen or resident." in note(citizen, CREDITS)


def test_a_dual_status_year_and_a_year_as_a_resident_keep_the_credits():
    # Pub. 519 (2025) p. 47: "As a dual-status alien, you can generally claim tax credits using the same rules that apply to
    # resident aliens". H-1B from May 1, 245 days: wages 30,000 without a standard deduction, tax 3,365 less 2,200.
    profile = Profile.model_validate({
        "identity": {"us_person": a(False), "citizenship_country": a("China"), "dob": a("1996-01-01")},
        "household": {"marital_status": a("unmarried"), "filing_status": a("single"), "dependents": [CHILD]},
        "residency_facts": {"days_in_us": {"2025": a(245), "2024": a(0), "2023": a(0)}},
        "immigration": {"visa_timeline": [{"start": "2025-05-01", "status": "H-1B", "provenance": US}]}})
    est = estimate_refund(profile, 2025, IncomeSnapshot(wages=30_000, federal_withholding=3_000))
    assert amount(est, "ctc_odc_nonrefundable") == -2_200 and est.point == 1_835 and silent(est, CREDITS)


def test_a_residency_that_is_not_settled_has_the_credits_only_as_a_resident():
    # Nothing classifies the year: Form 1040 at the point (30,000 less 15,750 = 14,250, tax 1,192.50 + 12% of 2,350 =
    # 1,474.50, so 1,475, paid by the credit, and 725 of it back), Form 1040-NR without the credit at the low end.
    profile = Profile.model_validate({
        "identity": {"us_person": a(False), "citizenship_country": a("China"), "dob": a("1996-01-01")},
        "household": {"marital_status": a("unmarried"), "filing_status": a("single"), "dependents": [CHILD]}})
    est = estimate_refund(profile, 2025, IncomeSnapshot(wages=30_000, federal_withholding=3_000))
    assert est.federal_return == "undetermined" and est.low == -365 and amount(est, "actc_refundable") == -725
    assert "are not counted on Form 1040-NR" in note(est, CREDITS)


# ── B2: U.S. social security of a nonresident ────────────────────────────────
# IRC 871(a)(3): "85 percent of any social security benefit ... shall be included in gross income" at the 30% of 871(a)(1),
# and "section 86 shall not apply". Schedule NEC (Form 1040-NR), line 8. Pub. 915, Nonresident aliens: residents of nine
# countries are exempt; "If you are a resident of Switzerland, your total benefit amount will be taxed at a 15% rate."
BENEFITS = "social security benefits of $"


@pytest.mark.parametrize("country,withheld,right,words", [
    # Benefits of 12,000 (SSA-1042S box 5) and nothing else: 85% = 10,200, 30% of it 3,060. Switzerland 15% of 12,000 = 1,800.
    ("Philippines", 3_060, (0, 0, 0), "Your recorded citizenship, Philippines, is taken as"),
    ("Philippines", 0, (-3_060, -3_060, -3_060), "taxed at a flat 30% of 85% of them"),
    ("Chile", 3_060, (0, 0, 0), "taxed at a flat 30% of 85% of them"),   # taxed by the country that pays: Article 18(3)
    ("Germany", 3_060, (3_060, 3_060, 3_060), "For a resident of none of these countries the tax is $3,060."),
    ("GB", 3_060, (3_060, 3_060, 3_060), "are not taxed: tax treaties exempt residents of Canada, Egypt,"),
    ("Switzerland", 1_800, (0, 0, 0), "taxed at 15% of the full amount"),
    ("India", 3_060, (0, 0, 3_060), "only benefits for work for a government body in the United States are exempt"),
    (None, 3_060, (0, 0, 3_060), "The high end leaves the tax out: record identity.citizenship_country."),
])
def test_benefits_are_taxed_at_a_flat_rate_or_by_treaty(country, withheld, right, words):
    est = estimate_refund(nonresident(country, visa="B-2", days=60), 2025,
                          IncomeSnapshot(social_security_benefits=12_000, federal_withholding=withheld))
    assert est.federal_return == "1040-NR" and ends(est) == right
    assert words in note(est, BENEFITS) and silent(est, "benefits worksheet")
    assert amount(est, "nonresident_social_security_tax") == withheld - est.point


@pytest.mark.parametrize("year,tax", [
    # Wages 20,000 by the Tax Table: 2019 970 + 12% of 10,325 = 2,209; 2025 1,192.50 + 12% of 8,100 = 2,165; 2026 1,240 +
    # 12% of 7,625 = 2,155. Benefits 9,000: 85% = 7,650, 30% of it 2,295 in every year, and nothing in the brackets.
    (2019, 2_209), (2025, 2_165), (2026, 2_155)])
def test_benefits_stay_out_of_the_brackets_and_the_adjusted_gross_income(year, tax):
    est = estimate_refund(nonresident("Vietnam", year=year), year, IncomeSnapshot(wages=20_000, social_security_benefits=9_000))
    assert ends(est) == (-tax - 2_295,) * 3
    assert (amount(est, "agi"), amount(est, "income_tax"), amount(est, "nonresident_social_security_tax")) == (
        20_000, tax, 2_295)


def test_a_nonresident_spouses_benefits_are_open_because_no_country_is_recorded():
    # You, a U.S. citizen, file separately: 40,000 less 15,750 = 24,250, tax 2,675, withheld 3,000: 325 back. The spouse's
    # Form 1040-NR: 12,000 of benefits, tax 3,060 or, by a treaty, none.
    profile = Profile.model_validate({
        "identity": {"us_person": a(True), "dob": BORN}, "household": {
            "marital_status": a("married"), "filing_status": a("married_filing_separately"), "spouse": F2}})
    income = IncomeSnapshot(wages=40_000, federal_withholding=3_000, spouse=IncomeSnapshot(social_security_benefits=12_000))
    est = estimate_refund(profile, 2025, income)
    assert ends(est) == (325 - 3_060, 325 - 3_060, 325)
    text = note(est, BENEFITS)
    assert text.startswith("On your spouse's Form 1040-NR") and text.endswith("has no place for your spouse's country.")
    # The other way round: a resident's benefits keep the worksheet, and the sentence is not about them.
    own = estimate_refund(profile, 2025, income.model_copy(update={
        "social_security_benefits": 12_000, "spouse": IncomeSnapshot()}))
    assert amount(own, "taxable_social_security") == 10_200 and silent(own, BENEFITS) and not silent(own, "benefits worksheet")


# ── B3: dividends, interest and gains of a nonresident ───────────────────────
# IRC 871(a)(1)(A) and (a)(2): "a tax of 30 percent of the amount received" as interest, dividends and the like, and on the
# net gains of a person "present in the United States for a period or periods aggregating 183 days or more during the taxable
# year". Schedule NEC (Form 1040-NR) and its instructions (2025) pp. 42-44. Treaty rates: knowledge/treaties.
FLAT = "On Form 1040-NR your"
W20 = {"wages": 20_000, "federal_withholding": 2_500}   # 2025: tax 1,192.50 + 12% of 8,100 = 2,165, so 335 back


@pytest.mark.parametrize("country,year,person,income,right,flat", [
    # Wages 20,000 and dividends of 1,000 at 30% = 300. 2019: 970 + 12% of 10,325 = 2,209; 2025: 2,165. Payments 2,500.
    ("Brazil", 2019, {}, {**W20, "dividends": 1_000}, 2_500 - 2_209 - 300, 300),
    ("Brazil", 2025, {}, {**W20, "dividends": 1_000}, 2_500 - 2_165 - 300, 300),
    # 2026: wages 24,000: 1,240 + 12% of 11,625 = 2,635; dividends 1,200 at 30% = 360; withheld 2,500 + 360.
    ("Brazil", 2026, {}, {"wages": 24_000, "federal_withholding": 2_860, "dividends": 1_200}, -135, 360),
    # The treaty with China: 10% (Art. 9(2)), of qualified dividends too.
    ("China", 2025, {}, {"dividends": 640, "qualified_dividends": 500}, -64, 64),
    ("China", 2025, {}, {"dividends": 2_000, "federal_withholding": 600}, 400, 200),
    # India 25% (Art. 10(2)(b)). Wages 20,000 of 2024 less India's standard deduction of 14,600 = 5,400, tax 543.
    ("India", 2024, {}, {**W20, "dividends": 1_000, "itemized_deductions": 14_600}, 2_500 - 543 - 250, 250),
    # Interest on a bank deposit is free: wages 30,000: 1,192.50 + 12% of 18,100 = 3,365.
    ("Vietnam", 2025, {}, {"wages": 30_000, "federal_withholding": 3_500, "interest": 900, "bank_deposit_interest": 900}, 135, 0),
    # In H-1B status since September, 153 days: a gain of 4,000 is not taxed. Wages 45,000: 1,192.50 + 12% of 33,100 = 5,165.
    ("Brazil", 2025, {"visa": "H-1B", "days": 153},
     {"wages": 45_000, "federal_withholding": 5_000, "capital_gain_short": 4_000}, -165, 0),
    # 345 days, sales of +5,000 and -1,200: 30% of 3,800 = 1,140. 25,000 less India's standard deduction (Pub. 519 ch. 5) of
    # 15,750 = 9,250, tax 928.
    ("India", 2025, {"days": 345},
     {"wages": 25_000, "federal_withholding": 1_300, "capital_gain_short": 5_000, "capital_gain_long": -1_200,
      "itemized_deductions": 15_750}, -768, 1_140),
    # A net loss of 1,500 counts neither against the wages nor against the dividends.
    ("Brazil", 2025, {}, {**W20, "dividends": 1_000, "capital_gain_long": -2_000, "capital_gain_short": 500}, 35, 300),
])
def test_investments_are_taxed_at_the_flat_rate_of_schedule_nec(country, year, person, income, right, flat):
    est = estimate_refund(nonresident(country, year=year, **person), year, IncomeSnapshot(**income))
    assert ends(est) == (right,) * 3 and amount(est, "nonresident_investment_tax") == flat
    assert amount(est, "agi") == income.get("wages", 0)


@pytest.mark.parametrize("country,low,words", [
    # Interest of 500 that is not on a bank deposit: 30% = 150, China 10% = 50 (Art. 10(2)), Canada none (Art. XI(1)). Most
    # of it is free anyway (IRC 871(h)): the high end is 335 for all.
    ("Brazil", 185, "This estimate has no treaty rates for Brazil"),
    ("China", 285, "by the tax treaty with China (Art. 10(2)); without it the rate is 30%"),
    ("Canada", 335, "is not taxed, by the tax treaty with Canada (Art. XI(1))"),
])
def test_interest_that_is_no_bank_interest_is_taxed_at_the_point_and_free_at_the_high_end(country, low, words):
    est = estimate_refund(nonresident(country), 2025, IncomeSnapshot(**W20, interest=700, bank_deposit_interest=200, **NO_TREATY))
    assert ends(est) == (low, low, 335) and words in note(est, FLAT)
    assert ("record it in bank_deposit_interest" in note(est, FLAT)) is (low != 335)


@pytest.mark.parametrize("country,days,right,words", [
    # A gain of 2,000: 30% = 600 from 183 days on. The treaties with Canada and Mexico leave most gains to those countries.
    ("Brazil", 182, (335, 335, 335), "are not taxed: you were in the United States on 182 days of 2025"),
    ("Brazil", 183, (-265, -265, -265), "($600), without deductions (Schedule NEC): you were in the United States on 183 days"),
    ("Mexico", 365, (-265, -265, 335), "leaves most gains to that country (Art. 13(7)), so the high end leaves the tax out"),
])
def test_gains_are_taxed_from_183_days_on(country, days, right, words):
    est = estimate_refund(nonresident(country, days=days), 2025, IncomeSnapshot(**W20, capital_gain_long=2_000))
    assert ends(est) == right and words in note(est, FLAT)


def test_what_is_not_recorded_is_in_the_range_with_the_field_that_settles_it():
    income = IncomeSnapshot(**W20, dividends=1_000, capital_gain_long=2_000)
    # No country: 335 - 300 - 600. Better by treaty: 10%, the lowest rate here, and no tax on the gains: 335 - 100. Best for a
    # student from India, with the standard deduction: 20,000 - 15,750 = 4,250, tax 428; dividends 25%; gains 600.
    est = estimate_refund(nonresident(), 2025, income)
    assert ends(est) == (-565, -565, 2_500 - 428 - 250 - 600)
    assert "record identity.citizenship_country. The high end has 10%." in note(est, "your dividends of $1,000")
    assert "so the high end leaves it out: record identity.citizenship_country." in note(est, "your net gains of $2,000")
    # No days of 2025, the third year as a student: a nonresident on any count, but the gains are taxed from 183 days on:
    # 335 - 300 - 600, or 335 - 300.
    est = estimate_refund(nonresident("Brazil", days=None), 2025, income)
    assert est.federal_return == "1040-NR" and ends(est) == (-565, -565, 35)
    assert "record residency_facts.days_in_us" in note(est, "your net gains of $2,000")


def test_a_nonresident_spouses_dividends_have_the_flat_rate_and_the_citizens_do_not():
    # The citizen: 40,000 less 15,750 = 24,250, tax 2,675, withheld 3,000: 325 back. The spouse: 1,000 at 30% = 300, or at
    # 10%, the lowest treaty rate here.
    profile = Profile.model_validate({
        "identity": {"us_person": a(True), "dob": BORN}, "household": {
            "marital_status": a("married"), "filing_status": a("married_filing_separately"), "spouse": F2}})
    income = IncomeSnapshot(wages=40_000, federal_withholding=3_000, spouse=IncomeSnapshot(dividends=1_000))
    est = estimate_refund(profile, 2025, income)
    assert ends(est) == (25, 25, 225)
    assert "the profile has no place for your spouse's country" in note(est, "On your spouse's Form 1040-NR the dividends")
    # The citizen's own dividends of 1,000, not qualified, are in the brackets: 25,250, tax 2,795.
    own = estimate_refund(profile, 2025, IncomeSnapshot(
        wages=40_000, federal_withholding=3_000, dividends=1_000, qualified_dividends=0, spouse=IncomeSnapshot()))
    assert ends(own) == (3_000 - 2_795,) * 3 and silent(own, "Form 1040-NR your") and silent(own, "Form 1040-NR the")


def test_no_credit_reduces_the_flat_tax_but_it_counts_for_schedule_3_a_of_2026():
    # Form 1040-NR (2025), line 23a, comes after the credits. Mexico, one child, wages 5,000: tax 503, all of it taken by the
    # child tax credit; the additional child tax credit is 15% of 2,500 = 375. Dividends of 1,000 at 10% (Art. 10(2)(b)): 100.
    child = nonresident("Mexico", children=[CHILD])
    est = estimate_refund(child, 2025, IncomeSnapshot(wages=5_000, federal_withholding=500, dividends=1_000))
    assert ends(est) == (500 + 375 - 100,) * 3 and amount(est, "actc_refundable") == -375
    # 2026: tax on 20,000 = 2,155, credit 2,200, so 45 of additional credit. Schedule 3-A pays out only what is over the
    # income tax, and the 100 on the dividends is income tax: nothing is paid out, nothing is held back.
    est = estimate_refund(nonresident("Mexico", year=2026, children=[CHILD]), 2026,
                          IncomeSnapshot(wages=20_000, dividends=1_000))
    assert ends(est) == (45 - 100,) * 3 and amount(est, "public_benefit_held_back") == 0


@pytest.mark.parametrize("field,right,words", [
    # 20,000 + 1,000 in the brackets: 1,192.50 + 12% of 9,100 = 2,285.
    ("other_income", 215, "On prizes, gambling winnings, royalties and rents a flat 30% of the full amount is due instead"),
    ("retirement_income_taxable", 215, "On a pension for other work a flat 30% of the full amount is due instead"),
])
def test_other_income_and_pensions_stay_in_the_brackets_and_the_answer_names_the_exceptions(field, right, words):
    est = estimate_refund(nonresident("Brazil"), 2025, IncomeSnapshot(**W20, **{field: 1_000}))
    assert ends(est) == (right,) * 3 and words in note(est, FLAT)


@pytest.mark.parametrize("year", [2025, 2026])
def test_the_flat_rate_and_the_days_are_those_of_the_return_calculator(year):
    tax = load_knowledge("federal", year)
    rule = (tax.tax.model_extra or {}).get("nonresident_income") or tax.model_extra["return_calculator"]["nonresident_income"]
    assert (str(STATUTORY_RATE), GAIN_DAYS) == (f"{rule['statutory_rate']:.2f}", rule["capital_gain_days"])


# ── B7: pay a treaty exempts, on Form 1042-S or inside W-2 box 1 ─────────────
# Instructions for Form 1040-NR (2025) p. 18, line 1a, Examples 1 and 2, and p. 19, line 1k: "Do not include this exempt
# income on any other line of Form 1040-NR." The treaty with China: 5,000 a year of a student's pay (Art. 20(c)).
RECORD = "Record in treaty_exempt_on_1042s how much of it is on Form 1042-S and in no income entered here, 0 if none."


@pytest.mark.parametrize("year,income,on_1042s,right", [
    # Example 1: 27,000 in box 1 and 5,000 more on Form 1042-S. 27,000 less state tax 1,050 = 25,950: 1,192.50 + 12% of
    # 14,050 = 2,879, withheld 2,600.
    (2025, {"wages": 27_000, "federal_withholding": 2_600, "itemized_deductions": 1_050, "treaty_exempt_income": 5_000}, 5_000, -279),
    # Example 2: 32,000 in box 1 with the 5,000 inside it. 27,000 less 886 = 26,114: 1,192.50 + 12% of 14,200 = 2,897.
    (2025, {"wages": 32_000, "federal_withholding": 3_200, "itemized_deductions": 886, "treaty_exempt_income": 5_000}, 0, 303),
    # 49,000 less 2,450 = 46,550: 1,192.50 + 12% of 34,650 = 5,351, withheld 5,600; 5,000 more on Form 1042-S.
    (2025, {"wages": 49_000, "federal_withholding": 5_600, "itemized_deductions": 2_450, "treaty_exempt_income": 5_000}, 5_000, 249),
    # Of 5,000, 1,800 is on Form 1042-S and 3,200 inside box 1. 41,200 less 3,200 less 1,520 = 36,480: 1,192.50 + 12% of
    # 24,550 = 4,139, withheld 4,900.
    (2025, {"wages": 41_200, "federal_withholding": 4_900, "itemized_deductions": 1_520, "treaty_exempt_income": 5_000}, 1_800, 761),
    # 2026: 42,000 less 5,000 less 1,454 = 35,546: 1,240 + 12% of 23,125 = 4,015, withheld 4,900.
    (2026, {"wages": 42_000, "federal_withholding": 4_900, "itemized_deductions": 1_454, "treaty_exempt_income": 5_000}, 0, 885),
])
def test_exempt_pay_on_form_1042_s_is_not_taken_off_the_wages(year, income, on_1042s, right):
    est = estimate_refund(nonresident("China", year=year), year, IncomeSnapshot(**income, treaty_exempt_on_1042s=on_1042s))
    assert ends(est) == (right,) * 3 and silent(est, RECORD)
    assert amount(est, "treaty_exempt_exclusion") == -(5_000 - on_1042s)
    assert silent(est, "is on Form 1042-S and in no income entered here") is (on_1042s == 0)


def test_without_an_answer_the_low_end_subtracts_nothing_and_the_field_is_named():
    # Example 1 again, not told: 25,950 less 5,000 = 20,950 costs 1,192.50 + 12% of 9,050 = 2,279, so 321 back.
    income = IncomeSnapshot(wages=27_000, federal_withholding=2_600, itemized_deductions=1_050, treaty_exempt_income=5_000)
    est = estimate_refund(nonresident("China"), 2025, income)
    assert ends(est) == (-279, 321, 321)
    assert note(est, RECORD).startswith("Treaty-exempt income of $5,000 is subtracted from the income entered.")
    # A resident who keeps the benefit (Pub. 519 ch. 9) is asked the same: 27,000 less 15,750 = 11,250, tax 1,128; less
    # 5,000 more = 6,250, tax 628.
    resident = nonresident("China", visa="H-1B")
    resident = Profile.model_validate({**resident.model_dump(mode="json"), "residency_facts": {
        "days_in_us": {"2023": a(365), "2024": a(365), "2025": a(365)}},
        "immigration": {"visa_timeline": [{"start": "2019-08-14", "status": "H-1B", "provenance": US}]}})
    est = estimate_refund(resident, 2025, income.model_copy(update={"itemized_deductions": None}))
    assert est.federal_return == "1040" and ends(est) == (2_600 - 1_128, 2_600 - 628, 2_600 - 628) and not silent(est, RECORD)


def test_on_a_joint_return_each_spouse_is_told_or_not():
    # Both residents: wages 60,000 + 40,000, standard deduction 31,500, 5,000 of each exempt. Yours is on Form 1042-S (told):
    # never subtracted. Your spouse's is not told: 100,000 - 31,500 = 68,500, less 5,000 at the point = 63,500.
    # Tax: 2,385 + 12% of 39,675 = 7,146, or without that subtraction 2,385 + 12% of 44,675 = 7,746.
    couple = Profile.model_validate({
        "identity": {"us_person": a(True), "dob": BORN}, "household": {
            "marital_status": a("married"), "filing_status": a("married_filing_jointly"), "spouse": {"us_person": a(True), "dob": BORN}}})
    income = IncomeSnapshot(wages=60_000, federal_withholding=9_000, treaty_exempt_income=5_000, treaty_exempt_on_1042s=5_000,
                            spouse=IncomeSnapshot(wages=40_000, treaty_exempt_income=5_000))
    est = estimate_refund(couple, 2025, income)
    assert ends(est) == (9_000 - 7_746, 9_000 - 7_146, 9_000 - 7_146)
    assert note(est, RECORD).startswith("Treaty-exempt income of $5,000 is") and not silent(est, "and in no income entered here")


def test_the_part_on_form_1042_s_is_part_of_the_exempt_income():
    with pytest.raises(ValueError, match=r"treaty_exempt_on_1042s \(501\) cannot exceed treaty_exempt_income \(500\)"):
        IncomeSnapshot(treaty_exempt_income=500, treaty_exempt_on_1042s=501)
    assert IncomeSnapshot(treaty_exempt_income=500).treaty_exempt_on_1042s is None


# ── B8: self-employment tax of a nonresident ─────────────────────────────────
# IRC 1402(b): self-employment income is that of "an individual (other than a nonresident alien individual, except as provided
# by an agreement under section 233 of the Social Security Act)". Pub. 519 (2025) ch. 8: "Nonresident aliens are not subject
# to self-employment tax unless an international social security agreement in effect determines that they are covered".
NO_SE_TAX = "bears no self-employment tax"
COUPLE = {"identity": {"us_person": a(True), "dob": BORN}, "household": {"marital_status": a("married"), "spouse": F2}}


@pytest.mark.parametrize("year,right", [
    # Wages 15,000, a profit of 4,000, withheld 1,000. 2025: 19,000 less the QBI deduction of 20% of 4,000 = 18,200, tax
    # 1,192.50 + 12% of 6,300 = 1,949. No QBI figures in the packs of the other two years: 19,000, tax 2019 970 + 12% of
    # 9,325 = 2,089; 2026 1,240 + 12% of 6,625 = 2,035.
    (2019, -1_089), (2025, -949), (2026, -1_035)])
def test_a_nonresident_owes_no_self_employment_tax(year, right):
    income = IncomeSnapshot(wages=15_000, self_employment_net=4_000, federal_withholding=1_000, **NO_TREATY)
    est = estimate_refund(nonresident("China", year=year), year, income)
    assert ends(est) == (right,) * 3 and amount(est, "se_tax") == amount(est, "half_se_adjustment") == 0
    assert note(est, NO_SE_TAX).startswith("On Form 1040-NR your profit of $4,000 bears no self-employment tax (IRC 1402(b)).")
    assert "social security agreement" in note(est, NO_SE_TAX)
    assert silent(est, "Self-employment tax is included") and silent(est, "half of the self-employment tax")


def test_nor_the_additional_medicare_tax_on_the_profit():
    # 300,000: 1,192.50 + 4,386 + 12,072.50 + 22,548 + 17,032 + 35% of 49,475 = 74,547.25, and nothing on 100,000 of it.
    est = estimate_refund(nonresident("China"), 2025, IncomeSnapshot(self_employment_net=300_000, **NO_TREATY))
    assert ends(est) == (-74_547,) * 3 and amount(est, "additional_medicare_tax") == 0


def test_a_split_year_says_that_only_the_resident_part_owes_it():
    # In H-1B status since March 2025, so a resident from then on; Form 1040-NR for 2024. 10,000 x 92.35% x 15.3% = 1,413 on
    # the whole profit, half of it 707: 9,293 less 20% = 7,434, tax 743, with the 1,413: 2,156. No part of it earned as a
    # resident: 10,000 less 20% = 8,000, tax 803. No standard deduction in a split year.
    split = Profile.model_validate({
        **nonresident("China").model_dump(mode="json", exclude={"immigration", "residency_facts"}),
        "immigration": {"visa_timeline": [{"start": "2025-03-01", "status": "H-1B", "provenance": US}]},
        "residency_facts": {"days_in_us": {"2023": a(0), "2024": a(0), "2025": a(306)}},
        "prior_filings": {"return_forms": {"2024": a("1040-NR")}}})
    est = estimate_refund(split, 2025, IncomeSnapshot(self_employment_net=10_000))
    assert est.federal_return == "dual_status" and ends(est) == (-2_156, -2_156, -803) and silent(est, NO_SE_TAX)
    assert "only on what was paid while you were a resident of the United States" in note(est, "whole profit of $10,000")


def test_the_election_does_not_bring_it_to_a_nonresident_spouse():
    # Treas. Reg. 1.6013-6(a)(1): a resident "for purposes of chapters 1, 5, and 24"; the self-employment tax is chapter 2.
    # You: wages 60,000, withheld 5,000. Your nonresident spouse: a profit of 10,000, QBI deduction 2,000.
    # Joint: 70,000 - 31,500 - 2,000 = 36,500, tax 2,385 + 12% of 12,675 = 3,906: 1,094 back.
    # Separate: 60,000 - 15,750 = 44,250, tax 5,075: -75; the spouse's Form 1040-NR 8,000, tax 803.
    income = IncomeSnapshot(wages=60_000, federal_withholding=5_000, spouse=IncomeSnapshot(self_employment_net=10_000))
    est = estimate_refund(Profile.model_validate(COUPLE), 2025, income)
    assert {c.status: c.bottom_line for c in est.comparison.candidates} == {
        "married_filing_jointly": 1_094, "married_filing_separately": -878}
    text = note(est, NO_SE_TAX)
    assert text.startswith("On your spouse's Form 1040-NR the profit of $10,000") and "the election does not change that" in text
    # Separate returns under a recorded election: the spouse takes the standard deduction, 10,000 - 15,750, so only the -75.
    elected = Profile.model_validate({
        **COUPLE, "residency_facts": {"section_6013_election": a(True)},
        "household": {**COUPLE["household"], "filing_status": a("married_filing_separately")}})
    est = estimate_refund(elected, 2025, income)
    assert est.point == -75 and note(est, NO_SE_TAX).startswith("Your spouse's profit of $10,000 bears")


def h4(start, **days):   # a spouse in H-4 status, with the days of these years
    return {"us_person": a(False), "dob": BORN, "immigration": {"visa_timeline": [{"start": start, "status": "H-4", "provenance": US}]},
            "residency_facts": {"days_in_us": {year.strip("y"): a(n) for year, n in days.items()}}}


# The couple above on a joint return, 1,094 back without the tax. With it: 1,413, half of it 707. 70,000 - 707 - 31,500 =
# 37,793, less 20% of 9,293 = 1,859: 35,934, tax 2,385 + 12% of 12,075 = 3,834. 5,000 - 3,834 - 1,413 = -247.
@pytest.mark.parametrize("spouse,right,words", [
    ({"us_person": a(True), "dob": BORN}, (-247, -247, -247), None),
    ({"dob": BORN}, (-247, -247, -247), None),
    ({"us_person": a(False), "dob": BORN}, (-247, -247, 1_094), "If your spouse was a nonresident none is due"),
    (h4("2025-03-01", y2023=0, y2024=0, y2025=306), (-247, -247, 1_094), "while your spouse was a resident"),
    # 130 days in 2025, and those of 2023 and 2024 are not recorded: with them the spouse can be a resident.
    (h4("2023-08-01", y2025=130), (-247, 1_094, 1_094), "Your spouse's residency is not settled"),
])
def test_an_open_residency_of_the_spouse_keeps_both_figures(spouse, right, words):
    joint = Profile.model_validate({**COUPLE, "household": {
        "marital_status": a("married"), "filing_status": a("married_filing_jointly"), "spouse": spouse}})
    income = IncomeSnapshot(wages=60_000, federal_withholding=5_000, spouse=IncomeSnapshot(self_employment_net=10_000))
    est = estimate_refund(joint, 2025, income)
    assert ends(est) == right
    assert note(est, words) if words else silent(est, "IRC 1402(b)")


def test_with_one_snapshot_for_a_couple_nobody_said_whose_the_profit_is():
    joint = Profile.model_validate({
        **COUPLE, "household": {**COUPLE["household"], "filing_status": a("married_filing_jointly")}})
    yours = IncomeSnapshot(wages=60_000, federal_withholding=5_000, self_employment_net=10_000)
    est = estimate_refund(joint, 2025, yours)
    assert ends(est) == (-247, -247, 1_094)
    assert "record your spouse's own amounts in income.spouse" in note(est, "counted on the whole profit")
    est = estimate_refund(joint, 2025, yours.model_copy(update={"spouse": IncomeSnapshot()}))
    assert ends(est) == (-247,) * 3 and silent(est, "IRC 1402(b)")


# ── B4: the year of arrival ──────────────────────────────────────────────────
# IRC 7701(b)(1)(A): an alien is a resident "if (and only if)" by a green card, the substantial presence test or the first-year
# election, and the last two need 31 days of presence ((3)(A)(i); (4)(A)(iv)(I)). (2)(A): who "was not a resident of the United
# States at any time during the preceding calendar year" is one only from the day residency starts. Pub. 519 (2025) p. 46: no
# standard deduction in such a year.
def periods(*rows):
    return {"visa_timeline": [{"status": s, "start": b, "end": e, "provenance": US} for s, b, e in rows]}


def in_us(**days):   # y2024=0 is a recorded 0; a year left out is not recorded
    return {"days_in_us": {year.strip("y"): a(n) for year, n in days.items()}}


def arrival(immigration, days, *, form=None, married=False, **me):
    """An unmarried Brazilian, or a U.S. citizen (separate returns) whose spouse has these facts."""
    alien = {"us_person": a(False), "dob": a("1989-04-19"), "qualified_alien_status": a("none_of_these"), **me}
    if not married:
        alien.setdefault("citizenship_country", a("Brazil"))
    facts = {"immigration": immigration, "residency_facts": days}
    profile = {"identity": alien, "household": {"marital_status": a("unmarried"), "filing_status": a("single")}, **facts}
    if married:
        profile = {"identity": {"us_person": a(True), "dob": BORN}, "household": {
            "marital_status": a("married"), "filing_status": a("married_filing_separately"), "spouse": {**alien, **facts}}}
    if form is not None:
        profile["prior_filings"] = {"return_forms": {"2024": a(form)}}
    return Profile.model_validate(profile)


CAME_IN_MAY = periods(("H-1B", "2025-05-01", None))
STUDENT = periods(("F-1", "2021-08-20", "2025-03-31"), ("H-1B", "2025-04-01", None))
STUDENT_DAYS = in_us(y2021=134, y2022=365, y2023=365, y2024=366, y2025=365)
# ds01 of the hand cases: wages 90,000, 200 of interest, 13,000 withheld, 4,000 of state income tax. The split year:
# 90,200 - 4,000 = 86,200, tax 1,192.50 + 4,386 + 22% of 37,750 = 13,883.50, so 13,884: 884 owed. A resident all year:
# 90,200 - 15,750 = 74,450, tax 1,192.50 + 4,386 + 22% of 26,000 = 11,298.50, so 11,299: 1,701 back.
DS01 = IncomeSnapshot(wages=90_000, federal_withholding=13_000, interest=200, bank_deposit_interest=200, itemized_deductions=4_000)
LAST_YEAR = "you were a U.S. resident during 2024"


@pytest.mark.parametrize("immigration,days,more,why", [
    (CAME_IN_MAY, in_us(y2023=0, y2024=0, y2025=245), {}, "you were in the U.S. on 0 days of 2024 and no green card"),
    (CAME_IN_MAY, in_us(y2023=0, y2024=0, y2025=245), {"form": "not_filed"}, "on 0 days of 2024"),
    # The green card came with the arrival in 2025.
    (None, in_us(y2023=0, y2024=0, y2025=245), {"us_person": a(True), "dob": BORN, "lpr_start": a("2025-05-01")}, "on 0 days of 2024"),
    # A visit of 30 days, and one of 31: 31 days alone make 31 of the 183 of the substantial presence test, and the First-Year
    # Choice asks for days until December 31 (75% of the time from its first day).
    (periods(("B-2", "2024-03-01", "2024-03-30"), ("H-1B", "2025-05-01", None)), in_us(y2023=0, y2024=30, y2025=245), {},
     "on 30 days of 2024"),
    (periods(("B-2", "2024-03-01", "2024-03-31"), ("H-1B", "2025-05-01", None)), in_us(y2023=0, y2024=31, y2025=245), {},
     "the statuses and days recorded make 2024 a nonresident year"),
    # A student since August 2021: 2024 is the fourth of the five years whose days do not count ((3)(D)(i), (5)(E)(ii)).
    ({**STUDENT, "first_us_entry": a("2021-08-20")}, STUDENT_DAYS, {}, "the statuses and days recorded make 2024"),
])
def test_who_was_no_resident_the_year_before_has_one_figure(immigration, days, more, why):
    est = estimate_refund(arrival(immigration, days, **more), 2025, DS01)
    assert est.federal_return == "dual_status" and ends(est) == (-884, -884, -884)
    text = note(est, "No route to the standard deduction is open")
    assert why in text and silent(est, "if you were in fact a U.S. resident") and silent(est, LAST_YEAR)
    assert silent(est, "record the return you filed") and silent(est, "to settle it")


@pytest.mark.parametrize("immigration,days,more,ask", [
    (CAME_IN_MAY, in_us(y2025=245), {}, "record your days in the U.S. in 2024 (residency_facts.days_in_us), or the return you"),
    (CAME_IN_MAY, in_us(y2025=245), {"form": "not_filed"}, "record your days in the U.S. in 2024 (residency_facts.days_in_us) to"),
    # An earlier stay as a student could have used up the five years.
    (STUDENT, STUDENT_DAYS, {}, "record your first entry into the U.S. (immigration.first_us_entry), or the return you filed"),
    # A green card from 2019, given up since: a resident of 2024 without a day in the country.
    (CAME_IN_MAY, in_us(y2023=0, y2024=0, y2025=245), {"lpr_start": a("2019-01-01")}, "record the return you filed for 2024"),
    (CAME_IN_MAY, in_us(y2023=0, y2024=0, y2025=245), {"form": "1040_with_6013_election"},
     "if the election is still in effect for 2025, record residency_facts.section_6013_election true"),
])
def test_an_open_year_before_keeps_the_range_and_asks_only_for_what_is_missing(immigration, days, more, ask):
    est = estimate_refund(arrival(immigration, days, **more), 2025, DS01)
    assert ends(est) == (-884, -884, 1_701)
    assert ask in note(est, "The range ALSO prices the full-year-resident figure") and silent(est, "visa timeline and days in")


@pytest.mark.parametrize("year,split,resident", [
    # Wages 60,000, 8,000 withheld. 2019: tax on 60,000 is 970 + 3,573 + 22% of 20,550 = 9,064; on 47,800 it is 6,380.
    # 2026: 1,240 + 4,560 + 22% of 9,625 = 7,917.50, so 7,918; on 43,900 it is 1,240 + 12% of 31,525 = 5,023.
    (2019, -1_064, 1_620), (2026, 82, 2_977)])
def test_the_rule_is_the_same_in_every_year(year, split, resident):
    income = IncomeSnapshot(wages=60_000, federal_withholding=8_000)
    came = periods(("H-1B", f"{year}-03-01", None))
    settled = arrival(came, in_us(**{f"y{year}": 306, f"y{year - 1}": 0, f"y{year - 2}": 0}))
    assert ends(estimate_refund(settled, year, income)) == (split,) * 3
    assert ends(estimate_refund(arrival(came, in_us(**{f"y{year}": 306})), year, income)) == (split, split, resident)


@pytest.mark.parametrize("country,words", [
    # ds10 of the hand cases: 64,000 of wages, 800 of dividends, 2,400 of state tax, 7,940 withheld. All taxed as a resident:
    # 62,400, tax 1,192.50 + 4,386 + 22% of 13,950 = 8,647.50, so 8,648. Paid before the arrival (Treas. Reg. 1.871-13(a)(1)):
    # 61,600 at 8,471.50, so 8,472, and 30% of 800 = 240: 772 owed. With the 10% of the treaty with China 80: 612 owed.
    ("Brazil", "a flat 30% instead (or a lower rate by a tax treaty), without deductions (Treas. Reg. 1.871-13(a)(1)): if that "
               "is all of it, this estimate is owing about $772."),
    ("China", "a flat 10% instead (by the tax treaty with China), without deductions (Treas. Reg. 1.871-13(a)(1)): if that is "
              "all of it, this estimate is owing about $612.")])
def test_dividends_from_before_the_arrival_are_told_with_their_amount(country, words):
    profile = arrival(CAME_IN_MAY, in_us(y2023=0, y2024=0, y2025=234), citizenship_country=a(country))
    income = IncomeSnapshot(wages=64_000, federal_withholding=7_940, dividends=800, qualified_dividends=0, itemized_deductions=2_400)
    est = estimate_refund(profile, 2025, income)
    assert ends(est) == (-708,) * 3 and words in note(est, "The dividends of $800")
    assert silent(estimate_refund(profile, 2025, IncomeSnapshot(wages=64_000)), "The dividends of")


def test_a_residents_return_for_a_year_without_31_days_is_questioned():
    # The form is evidence, not the test ("if and only if"): with 20 days in 2024 a Form 1040 for it was the wrong form, or the
    # count is wrong. Both figures of ds01 stand in the range.
    days = in_us(y2023=0, y2024=20, y2025=245)
    visit = periods(("B-2", "2024-03-01", "2024-03-20"), ("H-1B", "2025-05-01", None))
    est = estimate_refund(arrival(visit, days, form="1040"), 2025, DS01)
    assert ends(est) == (-884, 1_701, 1_701) and est.residency_definitive is False
    assert "the 20 day(s) recorded for it are fewer than the 31" in note(est, "CHECK THE PRIOR-YEAR RETURN — a judgment")
    # 200 days in 2024 fit that return.
    days = in_us(y2023=0, y2024=200, y2025=245)
    est = estimate_refund(arrival(periods(("H-1B", "2024-06-15", None)), days, form="1040"), 2025, DS01)
    assert ends(est) == (1_701, 1_701, 1_701) and silent(est, "CHECK THE PRIOR-YEAR RETURN")


@pytest.mark.parametrize("immigration,days,form,high,words", [
    # You: 70,000 - 15,750 = 54,250, tax 1,192.50 + 4,386 + 22% of 5,800 = 6,854.50, so 6,855: 2,145 back. The spouse, in the
    # split year: 25,000 at 2,764.50, so 2,765, and 1,000 of qualified dividends at 0%: 265 owed. A resident all year: 9,250 at
    # 927.50, so 928: 1,572 back.
    (CAME_IN_MAY, in_us(y2023=0, y2024=0, y2025=245), None, 1_880, None),
    ({**STUDENT, "first_us_entry": a("2021-08-20")}, STUDENT_DAYS, None, 1_880, None),
    (CAME_IN_MAY, in_us(y2025=245), None, 3_717,
     "Record the spouse's days in the U.S. in 2024 (household.spouse.residency_facts.days_in_us) to settle it."),
    (STUDENT, STUDENT_DAYS, None, 3_717, "Record the spouse's first entry into the U.S. (household.spouse.immigration.first_us"),
])
def test_the_same_holds_for_a_spouse_who_came_in_the_year(immigration, days, form, high, words):
    income = IncomeSnapshot(wages=70_000, federal_withholding=9_000, spouse=IncomeSnapshot(
        wages=25_000, federal_withholding=2_500, dividends=1_000, qualified_dividends=1_000))
    est = estimate_refund(arrival(immigration, days, form=form, married=True), 2025, income)
    assert ends(est) == (1_880, 1_880, high)
    if words is None:
        assert silent(est, "The spouse's own facts show a DUAL-STATUS year") and silent(est, "The range also prices that return")
    else:
        assert words in note(est, "The spouse's own facts show a DUAL-STATUS year") and silent(est, "Under NONRESIDENT rules")


def test_the_choice_of_the_joint_return_before_goes_on_for_a_spouse_who_came_in_the_year():
    # The same couple with a joint return for 2024 under the section 6013 choice, which goes on (IRC 6013(g)(3)): the spouse is a
    # resident all year, 2,145 + 1,572 = 3,717. If the choice ended, the split year: 1,880.
    income = IncomeSnapshot(wages=70_000, federal_withholding=9_000, spouse=IncomeSnapshot(
        wages=25_000, federal_withholding=2_500, dividends=1_000, qualified_dividends=1_000))
    est = estimate_refund(arrival(CAME_IN_MAY, in_us(y2023=0, y2024=0, y2025=245), form="1040_with_6013_election", married=True), 2025, income)
    assert ends(est) == (1_880, 3_717, 3_717)
    assert "If the choice ended, this estimate comes to a refund of about $1,880" in est.residency_caveat


# ── B5: the year of a departure ──────────────────────────────────────────────
# IRC 7701(b)(2)(B): no resident "during a portion of any calendar year if (i) such portion is after the last day in such
# calendar year on which the individual was present in the United States", with a closer connection to another country and no
# residence "at any time during the next calendar year". Treas. Reg. 301.7701(b)-4(b): otherwise the residence ends on December
# 31; -8(a)(3)(ii): it takes a statement. Pub. 519 (2025) p. 46: no standard deduction, no joint return in such a split year.
LEFT = periods(("H-1B", "2021-10-01", "2025-06-30"))
LEFT_DAYS = in_us(y2023=365, y2024=366, y2025=181)
# ds02 of the hand cases: wages 60,000, 8,350 withheld, 220 of bank interest, 500 of dividends, 2,500 of state tax. A resident
# until December 31: 60,720 - 15,750 = 44,970, tax 1,192.50 + 12% of 33,050 = 5,158.50, so 5,159: 3,191 back.
DS02 = {"wages": 60_000, "federal_withholding": 8_350, "interest": 220, "bank_deposit_interest": 220, "dividends": 500,
        "qualified_dividends": 0, "itemized_deductions": 2_500}


@pytest.mark.parametrize("more,low,words", [
    # The year split, the 500 paid after the departure at 30%: 60,220 - 2,500 = 57,720, tax 5,578.50 + 22% of 9,250 = 7,613.50,
    # so 7,614, and 150: 586 back. With 120 of the interest from after it: 57,620 at 7,591.50, so 7,592, and 150: 608 back.
    ({}, 586, "bank interest not at all; dividends at a flat 30% (less by some tax treaties). The amount here counts the higher"),
    ({"bank_deposit_interest_nonresident_period": 100}, 608, "Then count on a refund of about $608 instead."),
])
def test_who_may_have_left_for_good_has_the_split_year_in_the_range(more, low, words):
    for form in ("1040", None):
        est = estimate_refund(arrival(LEFT, LEFT_DAYS, form=form), 2025, IncomeSnapshot(**DS02 | more))
        assert ends(est) == (low, 3_191, 3_191) and est.federal_return == "1040"
        text = note(est, "Your last recorded status ends on June 30, 2025.")
        assert words in text and "the year is split: no standard deduction (Pub. 519, chapter 6)" in text
        assert "no U.S. residence at any time in 2026" in text and "Form 1040-NR" in text and "301.7701(b)-8" in text
        assert silent(est, "Your last declared status period ends")


@pytest.mark.parametrize("immigration,days,more", [
    (periods(("H-1B", "2021-10-01", "2025-06-30"), ("O-1", "2025-07-01", None)), LEFT_DAYS, {}),
    (LEFT, in_us(y2023=365, y2024=366, y2025=365), {}),   # here all year
    # Back in February 2026 and a resident of that year: one of the whole of 2025 too (Treas. Reg. 301.7701(b)-4(e)(2)).
    (periods(("H-1B", "2021-10-01", "2025-06-30"), ("H-1B", "2026-02-01", None)),
     in_us(y2023=365, y2024=366, y2025=181, y2026=334), {}),
    (LEFT, LEFT_DAYS, {"us_person": a(True), "dob": BORN, "lpr_start": a("2024-05-01")}),
    (LEFT, LEFT_DAYS, {"us_person": a(True), "dob": BORN, "qualified_alien_status": a("us_citizen")}),
])
def test_who_stayed_has_one_figure(immigration, days, more):
    est = estimate_refund(arrival(immigration, days, form="1040", **more), 2025, IncomeSnapshot(**DS02))
    assert ends(est) == (3_191,) * 3 and silent(est, "last recorded status")


@pytest.mark.parametrize("year,split,resident", [(2019, -1_064, 1_620), (2026, 82, 2_977)])   # the figures of the B4 test
def test_a_departure_in_other_years(year, split, resident):
    immigration = periods(("H-1B", f"{year - 3}-10-01", f"{year}-06-30"), ("B-2", f"{year + 1}-07-01", f"{year + 1}-07-20"))
    days = in_us(**{f"y{year - 2}": 365, f"y{year - 1}": 365, f"y{year}": 181, f"y{year + 1}": 20})   # a visit the year after
    est = estimate_refund(arrival(immigration, days), year, IncomeSnapshot(wages=60_000, federal_withholding=8_000))
    assert ends(est) == (split, resident, resident)


@pytest.mark.parametrize("income,right,words", [
    # 100,000 of long-term gains, wages 60,000, 8,000 withheld. A resident: 44,250 at 5,074.50, so 5,075, and 15% of the 95,900
    # above 48,350 = 14,385: 11,460 owed. The year split: 60,000 at 8,119.50, so 8,120, and 15,000: 15,120 owed. Sold after the
    # departure the gains have their source abroad (IRC 865(a)(2)): 120 owed.
    ({"wages": 60_000, "federal_withholding": 8_000, "capital_gain_long": 100_000}, (-15_120, -11_460, -120),
     "gains from sales not at all. The amount here counts the higher tax."),
    # A profit of 40,000: tax for the self-employed 5,652, half of it 2,826. A resident: 37,174 - 15,750 = 21,424, less 20% =
    # 17,139, tax 1,816.50, so 1,817: 7,469 owed. The year split: 37,174 less 7,435 = 29,739, tax 3,328.50, so 3,329: 8,981. All
    # of it after the departure (IRC 1402(b)): 40,000 less 8,000 = 32,000, tax 3,604.50, so 3,605.
    ({"self_employment_net": 40_000}, (-8_981, -7_469, -3_605), "a business profit without self-employment tax."),
])
def test_what_came_in_after_the_departure_is_taxed_either_way(income, right, words):
    est = estimate_refund(arrival(LEFT, LEFT_DAYS), 2025, IncomeSnapshot(**income))
    assert ends(est) == right and words in note(est, "last recorded status")


# A couple: wages 60,000 and 20,000, 5,000 and 1,500 withheld, 100 of bank interest of the spouse, 2,500 and 800 of state tax.
# Jointly 80,100 - 31,500 = 48,600, tax 2,385 + 12% of 24,775 = 5,358: 1,142 back.
@pytest.mark.parametrize("mine,theirs,low,words", [
    # Both: 57,500 at 7,569.50, so 7,570, is 2,570 owed; 19,300 at 2,080.50, so 2,081, is 581 owed.
    (LEFT, periods(("H-4", "2021-10-01", "2025-06-30")), -3_151,
     "Your last recorded status and your spouse's end on June 30, 2025. This estimate treats you and your spouse as resident in "
     "the United States until December 31. If you and your spouse left for good, your residence ended on your last day here (IRC "
     "7701(b)(2)(B)) and the year is split: no standard deduction, no joint return (Pub. 519, chapter 6). Then count on owing "
     "about $3,151 instead."),
    # You alone, married to a U.S. citizen, nobody itemizes: 60,000 at 8,119.50, so 8,120, is 3,120 owed; 20,100 - 15,750 =
    # 4,350 at 437.50, so 438, is 1,062 back.
    (LEFT, None, -2_058,
     "no standard deduction on your return (Pub. 519, chapter 6). A joint return is then open only if one of you is a U.S. "
     "citizen or resident on December 31 and you both choose to have you taxed as a resident for the whole year, on income from "
     "all countries (IRC 6013(g)). Without that choice count on owing about $2,058 instead."),
    # Your spouse alone: 44,250 at 5,074.50, so 5,075, is 75 owed; 20,100 at 2,176.50, so 2,177, is 677 owed.
    (periods(("H-1B", "2021-10-01", None)), periods(("H-4", "2021-10-01", "2025-06-30")), -752,
     "no standard deduction on your spouse's return (Pub. 519, chapter 6). A joint return is then open only if one of you"),
])
def test_a_couple_of_whom_one_or_both_left(mine, theirs, low, words):
    here = in_us(y2023=365, y2024=366, y2025=365)
    spouse = {"us_person": a(theirs is None), "dob": BORN} | (
        {} if theirs is None else {"immigration": theirs, "residency_facts": LEFT_DAYS})
    profile = arrival(mine, LEFT_DAYS if mine is LEFT else here, form="1040").model_dump(mode="json", exclude_none=True)
    profile["household"] = {
        "marital_status": a("married"), "filing_status": a("married_filing_jointly"), "spouse": spouse}
    own = {"wages": 20_000, "federal_withholding": 1_500, "interest": 100, "bank_deposit_interest": 100,
           "itemized_deductions": 800}
    income = {"wages": 60_000, "federal_withholding": 5_000, "itemized_deductions": 2_500}
    est = estimate_refund(Profile.model_validate(profile), 2025, IncomeSnapshot(**income, spouse=IncomeSnapshot(**own)))
    assert ends(est) == (low, 1_142, 1_142) and words in note(est, "last recorded status")
    if theirs is None:
        return
    # Without your spouse's own amounts: separate returns put all of it on yours, and only a departure of yours has a figure.
    est = estimate_refund(Profile.model_validate(profile), 2025, IncomeSnapshot(**income))
    assert ends(est) == ((-2_570 if mine is LEFT else 2_054), 2_054, 2_054)
    assert ("Record your spouse's own amounts in income.spouse" in note(est, "last recorded status")) is (mine is not LEFT)
    # Under the election for the whole year (IRC 6013(g)) nothing is split.
    profile["residency_facts"]["section_6013_election"] = a(True)
    est = estimate_refund(Profile.model_validate(profile), 2025, IncomeSnapshot(**income))
    assert ends(est) == (2_054,) * 3 and silent(est, "last recorded status")


def test_the_departure_of_a_parent_names_what_else_is_lost():
    # Wages 30,000, 1,500 withheld, a child. Head of household: 6,375 - tax 638, child credits 2,200, earned income credit
    # 4,328 - 15.98% of 6,675 = 3,261: 6,323 back. The year split: single, 30,000 at 3,364.50, so 3,365, less 2,200: 335 back.
    profile = arrival(LEFT, LEFT_DAYS, form="1040").model_dump(mode="json", exclude_none=True)
    profile["household"] |= {"filing_status": a("head_of_household"), "dependents": [CHILD]}
    est = estimate_refund(Profile.model_validate(profile), 2025, IncomeSnapshot(wages=30_000, federal_withholding=1_500))
    assert ends(est) == (335, 6_323, 6_323)
    assert "no standard deduction, no head of household rates, no earned income credit (Pub. 519" in note(est, "last recorded")


# ── B6: the spouse's social security tax ─────────────────────────────────────
# IRC 3121(b)(19): free is work "performed by a nonresident alien individual for the period he is temporarily present in the
# United States as a nonimmigrant under subparagraph (F), (J), (M), or (Q)". Pub. 519 (2025) p. 61: "Social security and Medicare
# taxes will be withheld from your pay for these services if you are considered a resident alien", and work by "a spouse or minor
# child of nonimmigrant aliens with the classification of F-2, J-2, M-2, and Q-3" is "covered under social security".
F1 = periods(("F-1", "2023-08-14", None))
F1_DAYS = in_us(y2023=140, y2024=366, y2025=365)


@pytest.mark.parametrize("immigration,days,right,wrong", [
    # jc05 of the hand cases: a student until April 30, H-1B from May 1. Box 4 of 4,836.00 and box 6 of 1,131.00 stand on the W-2
    # for May to December alone: 78,000 at 6.2% and at 1.45%. All of it is owed, and nothing comes back.
    (periods(("F-1", "2021-08-15", "2025-04-30"), ("H-1B", "2025-05-01", None)),
     in_us(y2021=139, y2022=365, y2023=365, y2024=366, y2025=365),
     ["but only for the F-1 part of 2025", "after your spouse's change to H-1B on 2025-05-01 is OWED",
      "only the F-1-period part of box 4 + box 6 can have been withheld in error"], ["AT LEAST"]),
    # A student all year: 4,836.00 and 1,131.00 come back, 5,967.
    (F1, F1_DAYS, ["would recover AT LEAST the $4,836 PLUS the box-6 Medicare tax withheld, which is not recorded"], ["is OWED", "tax is owed"]),
    # A researcher who was here in 2019 and 2020 and came back in May 2025: two exempt years of the last six are used up, so the
    # residence began in May, before any of the pay.
    (periods(("J-1 research scholar", "2019-01-10", "2020-12-20"), ("J-1 research scholar", "2025-05-01", None)),
     in_us(y2019=350, y2020=350, y2021=0, y2022=0, y2023=0, y2024=0, y2025=245),
     ["only what was withheld for work before the residency began (box 4 + box 6): after it the tax is owed"], ["AT LEAST"]),
])
def test_the_spouse_gets_back_only_social_security_tax_that_was_not_owed(immigration, days, right, wrong):
    income = IncomeSnapshot(wages=90_000, spouse=IncomeSnapshot(wages=78_000, ss_withheld_by_employer=[4_836]))
    est = estimate_refund(arrival(immigration, days, married=True), 2025, income)
    text = note(est, "Your spouse's $4,836 of Social Security tax (W-2 box 4)")
    assert all(words in text for words in right) and not any(words in text for words in wrong)


@pytest.mark.parametrize("married", [True, False])
def test_the_work_of_an_f2_or_j2_spouse_bears_social_security_tax(married):
    own = {"wages": 20_000, "ss_withheld_by_employer": [1_240]}
    income = IncomeSnapshot(wages=90_000, spouse=IncomeSnapshot(**own)) if married else IncomeSnapshot(**own)
    j2 = periods(("J-2", "2023-08-14", None))
    est = estimate_refund(arrival(j2, F1_DAYS, married=married), 2025, income)
    assert silent(est, "FICA-EXEMPT")
    est = estimate_refund(arrival(F1, F1_DAYS, married=married), 2025, income)
    assert "FICA-EXEMPT" in note(est, "$1,240 of Social Security tax (W-2 box 4)")


# ── B9: two nonresidents and the First-Year Choice ───────────────────────────
# IRC 7701(b)(4)(B), (C): who elects is "a resident of the United States for the portion of the election year which begins on the
# 1st day of the earliest testing period", with 31 days in a row, 75% of the days from then on, and the substantial presence test
# of the year after ((A)(iii), (iv)). Both spouses: Treas. Reg. 1.6013-7(a)(1), "Two married individuals who are nonresident
# aliens at the beginning of a taxable year and who are U.S. citizens or residents on the last day of that taxable year qualify".
# One alone: IRC 6013(g)(2), a nonresident "at the close of the taxable year ... married to a citizen or resident".
def two(year, status=None, elect=None, spouse_changes=True, i_change=True, **days):
    """Students since August three years before ``year``; whoever changes has a work status from October 1 of ``year``."""
    def facts(changes, before, after):
        rows = [(before, f"{year - 3}-08-12", f"{year}-09-30"), (after, f"{year}-10-01", None)] if changes else [
            (before, f"{year - 3}-08-12", None)]
        here = {f"y{y}": 365 for y in range(year - 2, year + 1)} | {f"y{year - 3}": 142}
        return {"us_person": a(False), "dob": BORN, "immigration": periods(*rows), "residency_facts": in_us(**here)}
    me, spouse = facts(i_change, "F-1", "H-1B"), facts(spouse_changes, "F-2", "H-4")
    for person, name in ((me, "mine"), (spouse, "theirs")):
        if name in days:
            person["residency_facts"]["days_in_us"][str(year + 1)] = a(days[name])
    if elect is not None:
        me["residency_facts"]["section_6013_election"] = a(elect)
    household = {"marital_status": a("married"), "spouse": spouse}
    if status is not None:
        household["filing_status"] = a(status)
    identity = {"us_person": me.pop("us_person"), "dob": me.pop("dob"), "citizenship_country": a("Brazil")}
    return Profile.model_validate({"identity": identity, "household": household, **me})


# jc02 and jc22 of the hand cases. 2025, joint: 96,000 + 240 of interest - 31,500 = 64,740, tax 2,385 + 12% of 40,875 = 7,290:
# 15,300 - 7,290 = 8,010 back. Separate, without the interest: 96,000 - 4,300 = 91,700, tax 1,192.50 + 4,386 + 22% of 43,250 =
# 15,093.50, so 15,094: 206 back.
JC02 = IncomeSnapshot(wages=96_000, federal_withholding=15_300, interest=240, bank_deposit_interest=240,
                      itemized_deductions=4_300, spouse=IncomeSnapshot())
CLOSED = "the election is NOT available"


@pytest.mark.parametrize("more,words", [
    ({}, ["unless one or both of you make the First-Year Choice", "(IRC 6013(h)), for 2025 only", "by IRC 6013(g) instead",
          "Record your and your spouse's days in the U.S. in 2026"]),
    ({"mine": 365, "theirs": 365}, ["Your and your spouse's days recorded for 2026 meet that test."]),
    ({"mine": 365, "theirs": 100}, ["Your days recorded for 2026 meet that test. Your spouse's days recorded for 2026 do not"]),
    ({"spouse_changes": False}, ["unless you make the First-Year Choice", "(IRC 6013(g))", "Record your days in the U.S. in 2026"]),
    ({"i_change": False}, ["unless your spouse makes the First-Year Choice", "Record your spouse's days in the U.S. in 2026"]),
])
@pytest.mark.parametrize("status,elect,lead", [
    (None, None, "On the facts recorded both of you"),
    ("married_filing_jointly", None, "The confirmed filing status is married filing jointly, but a joint return is not open yet."),
    ("married_filing_separately", True, "The choice of a joint return is recorded (residency_facts.section_6013_election), but"),
    ("married_filing_separately", False, "The choice of a joint return is recorded as declined"),
])
def test_two_nonresidents_read_what_opens_a_joint_return(more, words, status, elect, lead):
    est = estimate_refund(two(2025, status, elect, **more), 2025, JC02)
    assert ends(est) == (206, 206, 206)   # the choice is never made for them
    text = est.residency_caveat
    assert text.startswith(lead) and all(part in text for part in words)
    assert "that return gives a refund of about $8,010." in text
    assert silent(est, CLOSED) and silent(est, "not a filing option")


def test_two_students_all_year_have_no_such_choice():
    est = estimate_refund(two(2025, "married_filing_jointly", spouse_changes=False, i_change=False), 2025, JC02)
    assert ends(est) == (206, 206, 206) and CLOSED in est.residency_caveat and silent(est, "$8,010")


# Wages 60,000, 8,000 withheld. 2019, joint: 60,000 - 24,400 = 35,600, tax 1,940 + 12% of 16,225 = 3,887: 4,113 back. Separate:
# 970 + 3,573 + 22% of 20,550 = 9,064: 1,064 owed. 2026, joint: 60,000 - 32,200 = 27,800, tax 2,480 + 12% of 3,025 = 2,843:
# 5,157 back. Separate: 1,240 + 4,560 + 22% of 9,625 = 7,917.50, so 7,918: 82 back.
@pytest.mark.parametrize("year,apart,joint", [(2019, -1_064, "$4,113"), (2026, 82, "$5,157")])
def test_the_first_year_choice_in_other_years(year, apart, joint):
    est = estimate_refund(two(year), year, IncomeSnapshot(wages=60_000, federal_withholding=8_000))
    assert ends(est) == (apart,) * 3
    assert f"a refund of about {joint}" in est.residency_caveat and f"the substantial presence test for {year + 1}" in (
        est.residency_caveat)


# A profit of 10,000 besides wages of 60,000 (5,000 withheld), the joint return of B8: 1,094 back without self-employment tax,
# 247 owed with it on the whole profit. After a First-Year Choice only the profit from then on bears it (IRC 1402(b)).
def test_the_joint_figure_of_a_business_has_both_ends():
    income = IncomeSnapshot(wages=60_000, federal_withholding=5_000, self_employment_net=10_000)
    est = estimate_refund(two(2025), 2025, income)
    assert "that return gives between owing about $247 and a refund of about $1,094." in est.residency_caveat


def test_the_intake_and_the_scenarios_say_the_same():
    couple = two(2025, "married_filing_jointly", True)
    notes = " ".join(intake_checklist(couple, tax_year=2025).notes)
    assert "unless one or both of you make the First-Year Choice" in notes and CLOSED not in notes
    specs = [{"name": "apart", "filing_status": "married_filing_separately", "us_resident_election": False},
             {"name": "together", "filing_status": "married_filing_jointly", "us_resident_election": True},
             {"name": "declined", "filing_status": "married_filing_jointly", "us_resident_election": False}]
    said = " ".join(compare_scenarios(couple, 2025, JC02, specs).assumptions)
    assert "and what the First-Year Choice can change" in said
    assert "unless one of you makes the First-Year Choice" in said
    said = " ".join(compare_scenarios(two(2025, spouse_changes=False, i_change=False), 2025, JC02, specs).assumptions)
    assert "First-Year Choice" not in said and "so no joint return exists for this couple." in said


# ── B10: a residency that is not determined ──────────────────────────────────
# IRC 7701(b)(3)(A)(ii) counts the days of the year and of the two before it, and (5)(E)(ii) ends a student's exemption after
# the fifth calendar year, so every year since the first F-1 day matters. nw01 of the hand cases: a student, wages 46,000, 4,700
# withheld, 1,900 of state tax. Nonresident: 44,100, tax 1,192.50 + 12% of 32,200 = 5,056.50, so 5,057: 357 owed. Resident:
# 46,000 - 15,750 = 30,250, tax 1,192.50 + 12% of 18,350 = 3,394.50, so 3,395: 1,305 back. For a student since August 2020
# the year 2025 is the sixth calendar year, or the fifth after a year without a day; since August 2022 it is at most the fourth.
NW01 = IncomeSnapshot(wages=46_000, federal_withholding=4_700, itemized_deductions=1_900)
SINCE_2020 = periods(("F-1", "2020-08-10", None))
SINCE_2022 = periods(("F-1", "2022-08-10", None))
NO_STATUS = {"visa_timeline": []}


@pytest.mark.parametrize("immigration,days,asks", [
    (SINCE_2020, in_us(y2021=365, y2022=365, y2023=365, y2024=366, y2025=365),
     "Record your days in the U.S. in 2020 (residency_facts.days_in_us)"),
    (SINCE_2020, in_us(y2020=144, y2021=365, y2022=365, y2025=365),
     "Record your days in the U.S. in 2023 and 2024 (residency_facts.days_in_us)"),
    (SINCE_2020, in_us(), "Record your days in the U.S. in 2020, 2021, 2022, 2023, 2024 and 2025 (residency_facts.days_in_us)"),
    (NO_STATUS, in_us(y2023=365, y2024=366, y2025=365),
     "Record every U.S. status you have held, with its dates (immigration.visa_timeline)"),
    (NO_STATUS, in_us(y2025=365), "Record your days in the U.S. in 2023 and 2024 (residency_facts.days_in_us) and every U.S. "
     "status you have held, with its dates (immigration.visa_timeline)"),
])
def test_an_undetermined_residency_asks_for_what_is_missing_and_nothing_else(immigration, days, asks):
    est = estimate_refund(arrival(immigration, days), 2025, NW01)
    assert ends(est) == (-357, 1_305, 1_305)
    assert asks + " to settle it." in note(est, "RESIDENCY NOT DETERMINED")
    assert silent(est, "the first U.S. entry") and silent(est, "Record your visa timeline")
    entry = next(form for form in est.roadmap.returns_and_forms if form.startswith("Undetermined"))
    assert ("immigration.visa_timeline" in entry) == (immigration is NO_STATUS)
    assert ("residency.days_in_us.2020" in entry) == ("2020" in asks) and "residency.days_in_us," not in entry


@pytest.mark.parametrize("days", [in_us(y2022=144, y2023=365, y2024=366, y2025=365), in_us(y2023=365), in_us()])
def test_a_student_in_the_fourth_year_is_asked_nothing(days):
    est = estimate_refund(arrival(SINCE_2022, days), 2025, NW01)
    assert ends(est) == (-357, -357, -357) and silent(est, "RESIDENCY NOT DETERMINED")


def test_the_same_for_a_spouse():
    income = IncomeSnapshot(wages=90_000, spouse=NW01)
    days = in_us(y2021=365, y2022=365, y2023=365, y2024=366, y2025=365)
    est = estimate_refund(arrival(SINCE_2020, days, married=True), 2025, income)
    assert "Record the spouse's days in the U.S. in 2020 (household.spouse.residency_facts.days_in_us) to settle it." in note(
        est, "The spouse's own residency is not settled")
    assert silent(est, "the spouse's visa timeline and days in the US")


# ── B11: gifts without itemizing on Form 1040-NR ─────────────────────────────
# IRC 170(p), from 2026: "if the individual does not elect to itemize deductions", cash gifts up to $1,000 ($2,000 on a joint
# return). IRC 873(b)(2): a nonresident has "the deduction for charitable contributions and gifts allowed by section 170". Draft
# Instructions for Form 1040-NR (2026), December 10, 2026, p. 22, line 12b: "If you are a nonresident alien, you may qualify to
# deduct up to $1,000 of qualifying cash contributions". Wages 60,000, 8,000 withheld; 1,240 + 4,560 of tax on the first 50,400:
@pytest.mark.parametrize("country,gifts,itemized,right,gift_line", [
    ("Brazil", 0, None, 82, 0),            # 22% of 9,625 = 2,117.50: 7,918
    ("Brazil", 600, None, 214, -600),      # 59,400: 22% of 9,025 = 1,985.50: 7,786
    ("Brazil", 1_500, None, 302, -1_000),  # 59,000: 22% of 8,625 = 1,897.50: 7,698
    ("Brazil", 600, 300, 214, -600),       # 600 is more than 300 of state tax
    ("Brazil", 600, 4_300, 1_028, 0),      # 55,700: 22% of 5,325 = 1,171.50: 6,972. Who itemizes has no line 12b
    # The standard deduction by the treaty with India: 60,000 - 16,100 = 43,900, 1,240 + 12% of 31,525 = 5,023. With the gift
    # 43,300: 1,240 + 12% of 30,925 = 4,951.
    ("India", 0, 16_100, 2_977, 0),
    ("India", 600, 16_100, 3_049, -600),
])
def test_a_nonresident_deducts_gifts_without_itemizing(country, gifts, itemized, right, gift_line):
    income = IncomeSnapshot(wages=60_000, federal_withholding=8_000, charitable_cash_nonitemizer=gifts,
                            itemized_deductions=itemized)
    est = estimate_refund(nonresident(country, year=2026), 2026, income)
    assert ends(est) == (right,) * 3
    assert amount(est, "nonitemizer_charitable_deduction") == gift_line
    if gift_line:
        text = note(est, "Cash gifts are deducted without itemizing")
        assert "up to $1,000" in text and "Form 1040-NR for 2026 is final" in text
        assert any("(Form 1040-NR line 12b; IRC 170(p))" in line.label for line in est.composition)
    else:
        assert silent(est, "Cash gifts are deducted")
    assert silent(est, "NOT ESTIMATED on this return") and silent(est, "awaits the 2026 instructions")


def test_before_2026_a_nonresidents_gift_counts_only_on_schedule_a():
    # 2025: 60,000 taxed: 1,192.50 + 4,386 + 22% of 11,550 = 8,119.50, so 8,120: 120 owed with or without the gift.
    est = estimate_refund(nonresident("Brazil"), 2025, IncomeSnapshot(
        wages=60_000, federal_withholding=8_000, charitable_cash_nonitemizer=600))
    assert ends(est) == (-120,) * 3 and note(est, "charitable_cash_nonitemizer is ignored for 2025")


def test_a_split_year_has_the_same_deduction():
    # The restrictions of such a year (the same draft, p. 15) name the standard deduction, not this one. Came in May 2026.
    came = Profile.model_validate({
        "identity": {"us_person": a(False), "dob": a("1989-04-19")}, "immigration": periods(("H-1B", "2026-05-01", None)),
        "household": {"marital_status": a("unmarried"), "filing_status": a("single")},
        "residency_facts": in_us(y2024=0, y2025=0, y2026=245)})
    est = estimate_refund(came, 2026, IncomeSnapshot(
        wages=60_000, federal_withholding=8_000, charitable_cash_nonitemizer=600))
    assert ends(est) == (214,) * 3
    assert any("(Form 1040 line 12f or Form 1040-NR line 12b; IRC 170(p))" in line.label for line in est.composition)


def test_a_nonresident_couple_has_one_limit_each():
    # Two separate returns: 302 as above, and the spouse's 20,000 less 600 = 19,400: 1,240 + 12% of 7,025 = 2,083, 2,500 - 2,083.
    f2 = {**F2, "residency_facts": in_us(y2024=140, y2025=365, y2026=365)}
    f2["immigration"] = periods(("F-2", "2024-08-14", None))
    est = estimate_refund(nonresident("Brazil", year=2026, spouse=f2), 2026, IncomeSnapshot(
        wages=60_000, federal_withholding=8_000, charitable_cash_nonitemizer=1_500, spouse=IncomeSnapshot(
            wages=20_000, federal_withholding=2_500, charitable_cash_nonitemizer=600)))
    assert ends(est) == (302 + 417,) * 3
