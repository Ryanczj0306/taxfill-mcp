"""estimate_refund for nonresidents (2026-12-23): what Form 1040-NR allows and how it taxes income in its own way.

Fictional households. Every figure is worked by hand from the official text named beside it, with the Tax Table (the tax on
the middle of each $50 band)."""
from __future__ import annotations

import pytest

from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.schemas.profile import Profile

US = {"kind": "user_stated"}
CHILD = {"name": "Kid", "relationship": "child", "dob": "2018-05-01", "has_ssn": True, "provenance": US}


def a(value):
    return {"value": value, "provenance": US}


# A spouse in F-2 status since August 2023: a nonresident in 2025.
F2 = {"us_person": a(False), "immigration": {"visa_timeline": [{"start": "2023-08-14", "status": "F-2", "provenance": US}]},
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
                          IncomeSnapshot(wages=30_000, federal_withholding=3_000))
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
    # credit 2,080 back.
    ("South Korea", "F-1", (-120, -120, 2_080), "a child who lived with you in the United States at some time in 2025"),
    ("India", "F-1", (-120, -120, 2_080), "a student or business apprentice under Article 21(2) of the tax treaty"),
    ("India", "H-1B", (-120, -120, -120), "No student status is recorded for 2025."),
    (None, "F-1", (-120, -120, 2_080), "Record identity.citizenship_country."),
    ("Brazil", "F-1", (-120, -120, -120), "only U.S. nationals and residents of Canada and Mexico"),
])
def test_what_is_not_recorded_about_the_child_credit_is_in_the_range(country, visa, answer, words):
    profile = nonresident(country, visa=visa, days=365 if visa == "F-1" else 100, children=[CHILD])
    est = estimate_refund(profile, 2025, IncomeSnapshot(wages=60_000, federal_withholding=8_000))
    assert est.federal_return == "1040-NR" and ends(est) == answer
    text = note(est, CREDITS)
    assert words in text and ("With the credits this estimate is a refund of about $2,080." in text) == (answer[2] > 0)


def test_a_us_national_has_the_credits_of_a_citizen():
    est = estimate_refund(nonresident("China", children=[CHILD], qualified="us_national"), 2025,
                          IncomeSnapshot(wages=30_000, federal_withholding=3_000))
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
    spouse = {"us_person": a(spouse_status is None)}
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
    income = IncomeSnapshot(wages=30_000, federal_withholding=3_000)
    both = estimate_refund(nonresident("China", spouse=F2, children=[CHILD]), 2025,
                           income.model_copy(update={"spouse": IncomeSnapshot()}))
    assert ends(both) == (-365, -365, -365) and silent(both, "separate Form 1040")
    citizen = estimate_refund(nonresident("China", spouse={"us_person": a(True)}, children=[CHILD]), 2025, income)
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
        "identity": {"us_person": a(True)}, "household": {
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
