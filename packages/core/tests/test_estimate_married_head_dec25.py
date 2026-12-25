"""What estimate_refund counts for a head of household who is still married (2026-12-25), as the return calculator does.

A spouse who was a nonresident "at any time during the year" opens the filing status and nothing more (Pub. 501 (2025), p. 8).
Six months apart with an own child at home make somebody unmarried wherever section 7703 decides (7703(b)). Everybody is
fictional, every figure worked by hand first. The household used most: one child of 10, wages of 60,000, 6,000 withheld.
Head of household 2025: 60,000 - 23,625 = 36,375, tax 4,025, less 2,200 for the child: 4,175 back. 2026: 60,000 - 24,150 =
35,850, tax 3,951: 4,249 back."""
from __future__ import annotations

from datetime import date

import pytest
from test_estimate_facts_dec23 import _amount, _ans, _child, _estimate, _figures, _filer, _nonresident_spouse, _says, _spouse

from taxfill_core.estimate import IncomeSnapshot
from taxfill_core.schemas.profile import ResidencyFacts, Spouse

HOH = "head_of_household"
HOME = {"lived_with_you": True, "is_us_citizen_national_or_resident": True}
TOGETHER = {"apart_last_six_months": False}
APART = {"apart_last_six_months": True, "paid_home_cost": True}
AT_WORK = dict(wages=60_000, federal_withholding=6_000)
IDLE = IncomeSnapshot()  # a spouse without income


def _abroad(**facts):
    """A spouse who was never in the United States."""
    return Spouse(name=_ans("Sam Test"), us_person=_ans(False), dob=_ans(date(1990, 6, 1)), residency_facts=ResidencyFacts(
        days_in_us={y: _ans(0) for y in range(2022, 2027)})).model_copy(update={k: _ans(v) for k, v in facts.items()})


def _kid(year, age=10, **facts):
    return _child(f"{year - age}-05-05", **(HOME | facts))


def _head(year, *people, spouse=None, status=HOH, born="1985-06-01", me=(), **household):
    """Married, one child at home, in a home that the filer pays for."""
    return _filer(status, *(people or (_kid(year),)), born=born, spouse=spouse or _abroad(), me=me,
                  **(TOGETHER | {"paid_home_cost": True} | household))


# ── state and local taxes ────────────────────────────────────────────────────
@pytest.mark.parametrize("year, facts, point, said, high, half, whole", [
    # Wages 150,000, 25,000 withheld, 28,000 of property tax. 2025: 126,375 at 1,700 + 5,742 + 8,470 + 24% x 23,025 = 21,438,
    # less 2,200, and 0.9% x 25,000 = 225 on Form 8959: 19,463. With all 28,000 itemized 24% x 4,375 = 1,050 less, 20,388, but the
    # alternative minimum tax is 26% x (150,000 - 68,500) = 21,190, so 248 less. High end: the 1,050 and the 225 by all forms' words.
    (2025, {}, 5_537, 5_785, 6_812, "$20,000", "$40,000"),
    # 2026: 125,850 at 1,770 + 5,970 + 8,415 + 24% x 20,150 = 20,991, less 2,200, and 225. Itemized: 24% x 3,850 = 924 less, but
    # 26% x (150,000 - 70,100) = 20,774, so 217 less.
    (2026, {}, 5_984, 6_201, 7_133, "$20,200", "$40,400"),
    # After six months apart, also beside a citizen, the half stays (IRC 164(b)(6) does not refer to section 7703), the 225 go.
    (2025, dict(APART), 5_762, 6_812, 6_812, "$20,000", "$40,000"),
    (2025, dict(APART, spouse=_spouse()), 5_762, 6_812, 6_812, "$20,000", "$40,000"),
])
def test_half_the_limit_for_state_and_local_taxes(year, facts, point, said, high, half, whole):
    est = _estimate(_head(year, **facts), year, wages=150_000, federal_withholding=25_000, other_state_local_taxes=28_000,
                    spouse=IDLE)
    assert _figures(est) == (point, point, high) and est.filing_status_used == HOH
    found = est.itemizing_comparison
    assert (found.deductible, found.limit) == (int(half[1:].replace(",", "")),) * 2
    assert all(w in found.message for w in (f"limit of {half}", "IRC 164(b)(6)", f"By its words the limit is {whole}", f"about ${said:,}"))


def test_an_unmarried_head_of_household_has_the_whole_limit():
    est = _estimate(_filer(HOH, _kid(2025), born="1985-06-01"), 2025, wages=150_000, federal_withholding=25_000,
                    other_state_local_taxes=28_000)
    assert est.itemizing_comparison.limit == 40_000 and "164(b)(6)" not in est.itemizing_comparison.message


@pytest.mark.parametrize("spouse, said", [(_abroad(), True), (None, False)])
def test_an_itemized_total_comes_with_the_two_half_limits(spouse, said):
    # 60,000 - 45,000 = 15,000: tax 1,503 (row 15,000 to 15,050). The credit of 2,200 pays it, and the other 697 come back too.
    status = {} if spouse else {"marital_status": "unmarried"}
    profile = _filer(HOH, _kid(2025), born="1985-06-01", spouse=spouse, **(status | (TOGETHER if spouse else {})))
    est = _estimate(profile, 2025, **AT_WORK, itemized_deductions=45_000)
    assert _amount(est, "deduction") == -45_000 and est.point == 6_697
    assert _says(est, "$20,000 for 2025", "$375,000", "163(h)(3)", "$40,000 for you") == said


# ── the standard deduction beside a spouse who itemizes ──────────────────────
@pytest.mark.parametrize("year, facts, low, point", [
    # IRC 63(c)(6)(A): zero for "a married individual filing a separate return where either spouse itemizes deductions", and 63(g)
    # sends to section 7703. All of 60,000 taxed: 1,700 + 12% x 43,025 = 6,863 (row 60,000 to 60,050), less 2,200: 1,337 back.
    (2025, {}, 1_337, 4_175),
    # 2026: 1,770 + 12% x 42,325 = 6,849, less 2,200.
    (2026, {}, 1_351, 4_249),
    # Six months apart with an own child at home: not married there. Pub. 501 (2025), p. 8: the standard deduction stays.
    (2025, APART, 4_175, 4_175), (2025, dict(APART, spouse=_spouse()), 4_175, 4_175),
])
def test_nobody_said_whether_the_spouse_of_a_head_of_household_itemizes(year, facts, low, point):
    est = _estimate(_head(year, **facts), year, **AT_WORK)
    assert _figures(est) == (low, point, point)
    assert _says(est, "IRC 63(c)(6)(A)", "as head of household while you are still married", f"${point - low:,} lower") == (low != point)
    # The spouse's own amounts settle it.
    assert _figures(_estimate(_head(year, **facts), year, **AT_WORK, spouse=IDLE)) == (point,) * 3


@pytest.mark.parametrize("facts, figures, words", [
    # The spouse, here on an F-2 visa, has wages of 5,000 on a Form 1040-NR, which has no standard deduction: 503 owed. With 4,000 itemized,
    # 1,000 is taxed: 101. If both itemize: 1,337 - 101 = 1,236. If neither does: 4,175 - 503 = 3,672, the better one. By the
    # words of Form 1040, whose box asks only a married person filing separately, 4,175 - 101 = 4,074.
    ({}, (3_672, 3_672, 4_074), ("IRC 63(c)(6)(A) and (g)", "By its words you keep the standard deduction", "about $4,074")),
    (APART, (4_074,) * 3, ("You may take the standard deduction even if your spouse itemizes",)),
])
def test_a_spouse_who_itemizes_on_an_own_return(facts, figures, words):
    est = _estimate(_head(2025, spouse=_nonresident_spouse(), **facts), 2025, **AT_WORK,
                    spouse=IncomeSnapshot(wages=5_000, itemized_deductions=4_000))
    assert _figures(est) == figures and _says(est, *words)


# ── age and blindness ────────────────────────────────────────────────────────
OLD_ABROAD = _abroad(dob=date(1950, 1, 1), claimed_as_dependent=False)
CHART = ("The law gives each the amount of married people", "With the chart the result is")


@pytest.mark.parametrize("year, facts, spouse, figures, chart", [
    # The filer is 75. IRC 63(f)(3) has the higher amount for somebody "who is not married", by section 7703 (63(g)): 1,600 and
    # not 2,000. 60,000 - 25,225 = 34,775, tax 3,833 (row 34,750 to 34,800), less 2,200: 4,367. By the chart 34,375, 3,785: 4,415.
    (2025, dict(born="1950-01-01"), IDLE, (4_367, 4_367, 4_415), True),
    # 2026: 1,650 and 2,050. 34,200, tax 1,770 + 12% x 16,525 = 3,753: 4,447. By the chart 33,800, 3,705: 4,495.
    (2026, dict(born="1950-01-01"), IDLE, (4_447, 4_447, 4_495), True),
    # The spouse is 75 and has no income: "if an additional exemption is allowable ... for such spouse under section 151(b)"
    # (63(f)(1)(B)). The same 1,600. Pub. 501 (2025), p. 23, has it for a separate return; the instructions, p. 33, have none: 4,175.
    (2025, dict(spouse=OLD_ABROAD), IDLE, (4_175, 4_367, 4_367), True),
    # Blind as well: 3,200. 33,175, tax 3,641: 4,559.
    (2025, dict(spouse=_abroad(dob=date(1950, 1, 1), claimed_as_dependent=False, blind=True)), IDLE, (4_175, 4_559, 4_559), True),
    # Somebody can claim the spouse as a dependent: no exemption, so nothing is added.
    (2025, dict(spouse=_abroad(dob=date(1950, 1, 1), claimed_as_dependent=True)), IDLE, (4_175,) * 3, False),
    # Six months apart: unmarried there, so 2,000 for the filer and nothing for the spouse. The 6,000 of IRC 151(d)(5): 5,135.
    (2025, dict(APART, born="1950-01-01", spouse=OLD_ABROAD), IDLE, (5_135,) * 3, False),
])
def test_age_and_blindness_of_a_married_head_of_household(year, facts, spouse, figures, chart):
    est = _estimate(_head(year, **facts), year, **AT_WORK, spouse=spouse)
    assert _figures(est) == figures and _says(est, *CHART) == chart


def test_nobody_said_whether_the_old_spouse_has_income():
    # Low end: the spouse itemizes. High end: no income, so 1,600 more.
    est = _estimate(_head(2025, spouse=OLD_ABROAD), 2025, **AT_WORK)
    assert _figures(est) == (1_337, 4_175, 4_367) and _says(est, "had no income, files no return", "$192 higher")


# ── where a form has words that the law has not ──────────────────────────────
@pytest.mark.parametrize("year, facts, income, figures, words", [
    # IRC 221(e)(2): a married person needs a joint return. By the Instructions for Form 1040 (2025), p. 98, 2,000 x 12% = 240 more.
    (2025, {}, dict(AT_WORK, student_loan_interest_paid=2_000), (4_175, 4_175, 4_415), ("26 CFR 1.221-1(b)(3)", "$240 higher")),
    (2025, APART, dict(AT_WORK, student_loan_interest_paid=2_000), (4_415,) * 3, ()),
    # IRC 3101(b)(2)(B): 0.9% x (150,000 - 125,000) = 225. 126,375 taxed at 21,438, less 2,200, and 225: 5,537 of 25,000.
    (2025, {}, dict(wages=150_000, federal_withholding=25_000), (5_537, 5_537, 5_762), ("Form 8959 has $200,000", "$225 higher")),
    (2026, {}, dict(wages=150_000, federal_withholding=25_000), (5_984, 5_984, 6_209), ("Form 8959 has $200,000", "$225 higher")),
    (2025, APART, dict(wages=150_000, federal_withholding=25_000), (5_762,) * 3, ()),
    # Wages 130,000, interest 20,000, 25,000 withheld: the same 126,375. At home 3.8% x 20,000 = 760 and 0.9% x 5,000 = 45.
    (2025, {}, dict(wages=130_000, interest=20_000, federal_withholding=25_000), (4_957, 4_957, 5_002), ("Form 8959 has", "$45 higher")),
    # Apart: 26 CFR 1.1411-2(a)(2)(iii)(A) goes by the nonresident spouse, IRC 1411(b)(2) by section 7703.
    (2025, APART, dict(wages=130_000, interest=20_000, federal_withholding=25_000), (5_002, 5_762, 5_762), (
        "IRC 1411(b)(2) and 7703(b)", "$760 lower")),
])
def test_the_law_at_the_point_and_the_words_of_the_form_in_the_range(year, facts, income, figures, words):
    est = _estimate(_head(year, **facts), year, **income, spouse=IDLE)
    assert _figures(est) == figures and (not words or _says(est, *words))
    assert words or not _says(est, "still married")


# ── the alternative minimum tax ──────────────────────────────────────────────
@pytest.mark.parametrize("year, status, spouse, income, tax, more", [
    # IRC 55(d)(1): half of a couple's exemption "in the case of a married individual who files a separate return", by section
    # 7703. Wages 190,000. Form 6251 adds the standard deduction back: 190,000 - 68,500 = 121,500, x 28% - 2,391 = 31,629. The
    # regular tax on 166,375 is 15,912 + 24% x 63,025 = 31,038. 591 more. The form lists 88,100: 26,494, nothing to add.
    (2025, HOH, _abroad(), dict(wages=190_000, spouse=IDLE), 31_038, 591),
    # 2026: 190,000 - 70,100 = 119,900, x 26% = 31,174. 165,850: 16,155 + 24% x 60,150 = 30,591.
    (2026, HOH, _abroad(), dict(wages=190_000, spouse=IDLE), 30_591, 583),
    # From about 163,000 on (2025): 94,500 x 26% = 24,570 against 15,912 + 24% x 36,025 = 24,558. At 162,000 nothing.
    (2025, HOH, _abroad(), dict(wages=163_000, spouse=IDLE), 24_558, 12), (2025, HOH, _abroad(), dict(wages=162_000, spouse=IDLE), 24_318, 0),
    # Unmarried: the whole exemption.
    (2025, HOH, None, dict(wages=190_000), 31_038, 0),
    # Any status can meet it. Single, wages 100,000 and a long-term gain of 700,000. Line 4 is 800,000; the exemption is 88,100 -
    # 25% x (800,000 - 626,350) = 44,687, so 755,313 are left, 55,313 of them pay: 26% = 14,381. The regular tax on 84,250 of pay is
    # 5,578.50 + 22% x 35,800 = 13,455 (row 84,250 to 84,300). The gain bears 15% x 449,150 + 20% x 250,850 = 117,543 both ways.
    (2025, "single", None, dict(wages=100_000, capital_gain_long=700_000), 130_998, 926),
])
def test_the_alternative_minimum_tax_is_a_row_of_its_own(year, status, spouse, income, tax, more):
    if spouse is None:
        profile = _filer(status, _kid(year), born="1985-06-01")
    else:
        profile = _head(year, status=status, spouse=spouse)
    est = _estimate(profile, year, **{"federal_withholding": 40_000} | income)
    assert (_amount(est, "income_tax"), _amount(est, "alternative_minimum_tax")) == (tax, more)
    assert _says(est, "Form 6251 has $", "for every head of household", f"${more:,} higher") == (more > 0 and status == HOH)
    assert any("Form 6251" in entry for entry in est.roadmap.returns_and_forms) == (more > 0)


@pytest.mark.parametrize("told, more, low", [({"other_state_local_taxes": 45_000}, 332, 0), ({}, 0, -332)])
def test_state_tax_in_an_itemized_total_counts_for_the_alternative_minimum_tax(told, more, low):
    # Unmarried, wages 257,300, 60,000 itemized: 197,300 at 15,912 + 24% x 93,950 = 38,460. With the limit of 40,000 added back:
    # 237,300 - 88,100 = 149,200, x 26% = 38,792. When nobody said what the total holds, the range has it.
    est = _estimate(_filer(HOH, _kid(2025), born="1985-06-01"), 2025, wages=257_300, federal_withholding=50_000,
                    itemized_deductions=60_000, **told)
    assert (_amount(est, "income_tax"), _amount(est, "alternative_minimum_tax"), est.low - est.point) == (38_460, more, low)
    assert _says(est, "does not allow the deduction for state and local taxes", "$332 lower") == (not told)
