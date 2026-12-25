"""P1-09 (P-040): calc op schedule_a_deductions, Schedule A (Form 1040) for TY2023-2025, and its 2026 working.

Every expected figure is worked by hand below from the printed Schedule A lines and the 2025 Instructions for
Schedule A's State and Local Tax Deduction Worksheet (quoted in taxfill_core/schedule_a.py). All names and numbers
are fictitious.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from taxfill_core.calc import standard_deduction
from taxfill_core.estimate import _salt_limit
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.knowledge import form_line, load_knowledge
from taxfill_core.schedule_a import _GAMBLING_RE, salt_limit, schedule_a_deductions, work_schedule_a
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import relations, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKS = {y: load_pack(REPO_ROOT / f"formpacks/federal/{y}/sched_a/pack.yaml") for y in (2023, 2024, 2025)}
MORTGAGE_OK = {"acquisition_debt_within_limit": True, "mortgage_all_for_home": True}


def _sa1(**over):
    args = dict(agi=180_000, filing_status="single", year=2025, medical_expenses=15_000,
                state_local_income_taxes=12_345, real_estate_taxes=8_000, personal_property_taxes=455,
                mortgage_interest_1098=14_200, gifts_cash=3_000, gifts_noncash=400, **MORTGAGE_OK)
    args.update(over)
    return schedule_a_deductions(**args)


# ── the worked return ─────────────────────────────────────────────────────────────────────────────────────────────


def test_p040_sa1_every_line_of_a_2025_single_return():
    r = _sa1()
    # 3 = 7.5% of 180,000 = 13,500; 4 = 15,000 - 13,500; 5d = 12,345 + 8,000 + 455 = 20,800 (under $40,000);
    # 10 = 8e = 8a; 14 = 3,000 + 400; 17 = 1,500 + 20,800 + 14,200 + 3,400 = 39,900.
    assert r.lines == {"1": 15_000, "2": 180_000, "3": 13_500, "4": 1_500, "5a": 12_345, "5b": 8_000, "5c": 455,
                       "5d": 20_800, "5e": 20_800, "7": 20_800, "8a": 14_200, "8e": 14_200, "10": 14_200,
                       "11": 3_000, "12": 400, "14": 3_400, "17": 39_900}
    assert r.itemized_total == 39_900 and r.standard_deduction == 15_750 == standard_deduction("single", 2025).amount
    assert (r.better, r.deduction, r.must_itemize) == ("itemized", 39_900, False)
    assert r.independent == r.lines
    assert (r.salt.paid, r.salt.limit, r.salt.deductible, r.salt.reduced, r.salt.magi) == (20_800, 40_000, 20_800,
                                                                                            False, 180_000)
    assert f"Form 1040 line {form_line(2025, 'f1040.deduction')} = $39,900" in r.work
    checks = relations(PACKS[2025], r.lines)
    assert checks and all(c.status == "PASS" for c in checks), [c.detail for c in checks if c.status != "PASS"]


def test_p040_the_medical_floor_and_no_medical_lines_without_expenses():
    r = schedule_a_deductions(86_000, "single", 2025, medical_expenses=7_000)
    assert (r.lines["2"], r.lines["3"], r.lines["4"]) == (86_000, 6_450, 550)        # 86,000 x 7.5% = 6,450
    r = schedule_a_deductions(86_000, "single", 2025, state_local_income_taxes=5_000)
    assert not {"1", "2", "3", "4"} & set(r.lines)
    # A floor above the expenses leaves line 4 at zero (the face: "If line 3 is more than line 1, enter -0-").
    r = schedule_a_deductions(86_000, "single", 2025, medical_expenses=6_000)
    assert (r.lines["3"], r.lines["4"]) == (6_450, 0)


# ── the SALT limit ────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status,magi,limit", [
    ("married_filing_jointly", 550_000, 25_000),   # 40,000 - 30% x 50,000
    ("married_filing_jointly", 600_000, 10_000),   # 40,000 - 30,000 = 10,000, the floor
    ("married_filing_jointly", 700_000, 10_000),   # below the floor: the floor
    ("single", 500_000, 40_000),                   # "more than $500,000" only
    ("single", 500_001, 40_000),                   # 30% x 1 = 0.30 -> 0
    ("single", 500_002, 39_999),                   # 0.60 -> 1
    ("single", 500_005, 39_998),                   # 1.50 -> 2 (half a dollar rounds up)
    ("head_of_household", 520_000, 34_000),
    ("qualifying_surviving_spouse", 520_000, 34_000),
    ("married_filing_separately", 250_000, 20_000),
    ("married_filing_separately", 300_000, 12_500),   # (40,000 - 15,000) / 2
    ("married_filing_separately", 350_000, 5_000),    # max(10,000, 10,000) / 2
])
def test_p040_the_2025_phase_down(status, magi, limit):
    r = schedule_a_deductions(magi, status, 2025, state_local_income_taxes=50_000)
    assert (r.salt.limit, r.lines["5e"]) == (limit, limit)
    assert r.salt.reduced == (limit < (20_000 if status == "married_filing_separately" else 40_000))


def test_p040_each_worksheet_step_is_rounded_before_the_next():
    # MFS at 250,003: the cut 30% x 3 = 0.90 rounds to 1, 40,000 - 1 = 39,999, half = 19,999.50 rounds up to 20,000.
    r = schedule_a_deductions(250_003, "married_filing_separately", 2025, state_local_income_taxes=50_000)
    # The limit is the full separate-return cap again, so nothing was reduced (P1-09 review: `reduced` is read off
    # the final limit, not off line 9).
    assert r.lines["5e"] == 20_000 and not r.salt.reduced
    assert r.salt.steps[-1] == "married filing separately: half of $39,999 = $20,000"


def test_p040_the_worksheet_adds_the_excluded_income_to_agi():
    r = schedule_a_deductions(490_000, "single", 2025, state_local_income_taxes=50_000,
                              salt_magi_additions={"form_2555": 20_000})
    assert (r.salt.magi, r.salt.limit, r.lines["5e"]) == (510_000, 37_000, 37_000)   # 40,000 - 30% x 10,000
    assert any("modified AGI adds $20,000" in c for c in r.confirm)
    with pytest.raises(ValueError, match="unknown keys"):
        schedule_a_deductions(490_000, "single", 2025, salt_magi_additions={"foreign": 1})


def test_p040_a_5d_under_the_floor_is_not_limited():
    # The worksheet: "If the amount on Schedule A, line 5d is $10,000 ($5,000 if married filing separately) or less,
    # enter the amount from Schedule A, line 5d on Schedule A, line 5e."
    r = schedule_a_deductions(900_000, "married_filing_separately", 2025, state_local_income_taxes=4_900)
    assert r.lines["5e"] == 4_900


@pytest.mark.parametrize("year,status,paid,expected", [
    (2023, "married_filing_separately", 9_000, 5_000),
    (2024, "married_filing_separately", 9_000, 5_000),
    (2024, "married_filing_jointly", 25_000, 10_000),
    (2023, "single", 8_000, 8_000),
    (2024, "single", 900_000, 10_000),
])
def test_p040_2023_and_2024_take_the_printed_cap_with_no_phase_down(year, status, paid, expected):
    r = schedule_a_deductions(2_000_000, status, year, state_local_income_taxes=paid)
    assert r.lines["5e"] == expected and r.salt.magi is None and not r.salt.reduced
    # The face's rule is now an upper bound, so the correct separate return passes it (the old equality failed it).
    checks = relations(PACKS[year], r.lines)
    assert all(c.status == "PASS" for c in checks), [c.detail for c in checks if c.status != "PASS"]


def test_p040_the_upper_bound_relations_still_catch_an_overstated_5e():
    for year, cap in ((2023, 10_000), (2024, 10_000), (2025, 40_000)):
        bad = {"5a": cap + 5_000, "5d": cap + 5_000, "5e": cap + 1, "7": cap + 1, "17": cap + 1}
        failed = [c.relation for c in relations(PACKS[year], bad) if c.status == "FAIL"]
        assert failed == [f"5e == min(5e, 5d, {cap})"], (year, failed)
        # 5e above 5d fails too.
        bad = {"5a": 3_000, "5d": 3_000, "5e": 3_001, "7": 3_001, "17": 3_001}
        assert [c.relation for c in relations(PACKS[year], bad) if c.status == "FAIL"] == [
            f"5e == min(5e, 5d, {cap})"]


def test_p040_the_2025_medical_floor_relation():
    assert "3 == 2 * 0.075" in PACKS[2025].relations
    bad = {"1": 7_000, "2": 86_000, "3": 6_000, "4": 1_000, "17": 1_000}
    assert [c.relation for c in relations(PACKS[2025], bad) if c.status == "FAIL"] == ["3 == 2 * 0.075"]


def test_p040_salt_limit_is_the_estimates_limit():
    for year in (2023, 2024, 2025, 2026):
        block = load_knowledge("federal", year).tax.salt_cap
        for status in ("single", "married_filing_jointly", "married_filing_separately"):
            for magi in (100_000, 250_003, 500_005, 600_000, 5_000_000):
                limit, reduced, steps = salt_limit(block, magi, status)
                assert _salt_limit(block, magi, status) == (limit, reduced) and steps


# ── line 5a, the write-ins and the comparison ─────────────────────────────────────────────────────────────────────


def test_p040_the_general_sales_tax_election():
    r = schedule_a_deductions(120_000, "single", 2025, state_local_income_taxes=1_000, general_sales_taxes=2_400,
                              elect_general_sales_tax=True, real_estate_taxes=3_000)
    assert (r.lines["5a"], r.lines["5a.general_sales_tax"], r.lines["5d"]) == (2_400, True, 5_400)
    assert "5a.general_sales_tax" not in r.independent
    unelected = schedule_a_deductions(120_000, "single", 2025, state_local_income_taxes=1_000,
                                      general_sales_taxes=2_400)
    assert unelected.lines["5a"] == 1_000 and "5a.general_sales_tax" not in unelected.lines
    assert "elect_general_sales_tax=true" in unelected.work
    with pytest.raises(ValueError, match="needs general_sales_taxes"):
        schedule_a_deductions(120_000, "single", 2025, elect_general_sales_tax=True)


def test_p040_the_write_in_rows_follow_the_years_pack():
    others = [{"type": "Foreign income tax", "amount": 300}, {"type": "GST", "amount": 50},
              {"type": "Extra", "amount": 25}]
    r23 = schedule_a_deductions(100_000, "single", 2023, other_taxes=others)
    assert (r23.lines["6"], r23.lines["6.type"], r23.lines["6.type_cont"]) == (375, "Foreign income tax $300",
                                                                               "GST $50; Extra $25")
    r25 = schedule_a_deductions(100_000, "single", 2025, other_taxes=others)
    assert r25.lines["6.type"] == "Foreign income tax $300; GST $50; Extra $25" and "6.type_cont" not in r25.lines
    with pytest.raises(ValueError, match="needs a 'type'"):
        schedule_a_deductions(100_000, "single", 2025, other_taxes=[{"amount": 5}])


def test_p040_below_the_standard_deduction_and_the_two_ways_to_itemize_anyway():
    r = schedule_a_deductions(60_000, "married_filing_jointly", 2025, state_local_income_taxes=4_000)
    assert (r.itemized_total, r.better, r.deduction) == (4_000, "standard", 31_500)
    assert "18" not in r.lines
    elected = schedule_a_deductions(60_000, "married_filing_jointly", 2025, state_local_income_taxes=4_000,
                                    elect_itemize=True)
    assert (elected.deduction, elected.lines["18"]) == (4_000, True)
    mfs = schedule_a_deductions(60_000, "married_filing_separately", 2025, state_local_income_taxes=4_000,
                                spouse_itemizes=True)
    assert (mfs.standard_deduction, mfs.deduction, mfs.must_itemize, mfs.better) == (0, 4_000, True, "itemized")
    with pytest.raises(ValueError, match="married filing separately only"):
        schedule_a_deductions(60_000, "single", 2025, spouse_itemizes=True)
    older = schedule_a_deductions(60_000, "single", 2025, state_local_income_taxes=4_000, age_65_plus=1)
    assert older.standard_deduction == standard_deduction("single", 2025, age_65_plus=1).amount
    passed = schedule_a_deductions(60_000, "single", 2025, state_local_income_taxes=4_000,
                                   standard_deduction_amount=1_350)
    assert (passed.standard_deduction, passed.better) == (1_350, "itemized")


def test_p040_inputs_are_whole_dollars_and_never_negative():
    r = schedule_a_deductions("180,000.49", "single", 2025, state_local_income_taxes="1234.50")
    assert r.lines["5a"] == 1_235 and r.inputs["agi"] == 180_000
    with pytest.raises(ValueError, match="cannot be negative"):
        schedule_a_deductions(100_000, "single", 2025, real_estate_taxes=-1)
    with pytest.raises(ValueError, match="unknown filing_status"):
        schedule_a_deductions(100_000, "joint", 2025)


# ── the refusals ──────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("flags", [{}, {"acquisition_debt_within_limit": True},
                                   {"mortgage_all_for_home": True},
                                   {"acquisition_debt_within_limit": False, "mortgage_all_for_home": True}])
def test_p040_mortgage_interest_needs_both_confirmations(flags):
    with pytest.raises(ValueError, match=r"REFUSED: .*Pub 936.*No number is given here") as exc:
        schedule_a_deductions(150_000, "single", 2025, mortgage_interest_1098=9_000, **flags)
    assert "$750,000" in str(exc.value) and "$1,000,000" in str(exc.value)
    with pytest.raises(ValueError, match=r"\$375,000.*\$500,000"):
        schedule_a_deductions(150_000, "married_filing_separately", 2025, points_not_1098=900, **flags)


def test_p040_interest_paid_to_the_seller_needs_the_payee():
    with pytest.raises(ValueError, match="REFUSED: interest not on Form 1098 .*line 8b"):
        schedule_a_deductions(150_000, "single", 2025, mortgage_interest_not_1098=6_000, **MORTGAGE_OK)
    r = schedule_a_deductions(150_000, "single", 2025, mortgage_interest_not_1098=6_000,
                              seller_financed_payee="Jordan Example, 999-00-1111, 1 Example Way, Springfield",
                              **MORTGAGE_OK)
    assert (r.lines["8b"], r.lines["8b.payee"], r.lines["8e"], r.lines["10"]) == (
        6_000, "Jordan Example, 999-00-1111, 1 Example Way, Springfield", 6_000, 6_000)
    r = schedule_a_deductions(150_000, "single", 2025, mortgage_interest_not_1098=6_000,
                              mortgage_paid_to_seller=False, **MORTGAGE_OK)
    assert "8b.payee" not in r.lines


def test_p040_gifts_past_pub_526s_shortcut():
    # 20% of 100,000 = 20,000: at it, any mix is fine.
    r = schedule_a_deductions(100_000, "single", 2025, gifts_cash=10_000, gifts_noncash=6_000, gifts_carryover=4_000)
    assert r.lines["14"] == 20_000
    # One dollar over with a noncash gift or a carryover: Pub 526 Worksheet 2.
    for extra in ({"gifts_noncash": 6_001}, {"gifts_carryover": 4_001}):
        args = {"gifts_cash": 10_000, "gifts_noncash": 6_000, "gifts_carryover": 4_000, **extra}
        with pytest.raises(ValueError, match="REFUSED: .*Worksheet 2"):
            schedule_a_deductions(100_000, "single", 2025, cash_gifts_all_to_60_percent_organizations=True, **args)
    # Cash alone up to 60%, only with the 60%-organization confirmation.
    with pytest.raises(ValueError, match="REFUSED"):
        schedule_a_deductions(100_000, "single", 2025, gifts_cash=50_000)
    r = schedule_a_deductions(100_000, "single", 2025, gifts_cash=60_000,
                              cash_gifts_all_to_60_percent_organizations=True)
    assert r.lines["11"] == r.lines["14"] == 60_000 and "within 60% of AGI" in r.work
    with pytest.raises(ValueError, match="REFUSED"):
        schedule_a_deductions(100_000, "single", 2025, gifts_cash=60_001,
                              cash_gifts_all_to_60_percent_organizations=True)


def test_p040_the_noncash_gift_confirmations():
    r = schedule_a_deductions(100_000, "single", 2025, gifts_noncash=501)
    assert any("Form 8283" in c for c in r.confirm)
    assert not any("Form 8283" in c for c in schedule_a_deductions(100_000, "single", 2025, gifts_noncash=500).confirm)


def test_p040_gambling_losses_are_capped_at_the_winnings():
    loss = [{"type": "Gambling losses", "amount": 5_000}, {"type": "Federal estate tax on IRD", "amount": 700}]
    with pytest.raises(ValueError, match=r"REFUSED: gambling losses .*IRC 165\(d\)"):
        schedule_a_deductions(100_000, "single", 2025, other_itemized=loss)
    r = schedule_a_deductions(100_000, "single", 2025, other_itemized=loss, gambling_winnings=3_200)
    assert r.lines["16"] == 3_900 and "Gambling losses $3,200" in r.lines["16.type"]
    assert "capped at the winnings" in r.work
    r = schedule_a_deductions(100_000, "single", 2025, other_itemized=loss, gambling_winnings=9_000)
    assert r.lines["16"] == 5_700


@pytest.mark.parametrize("year,match", [
    (2026, r"REFUSED: the 2026 Schedule A renumbers its lines .*IRC 68"),
    (2022, r"REFUSED: the 2022 federal knowledge pack carries no Schedule A block"),
    (2018, r"REFUSED: there is no federal knowledge pack for 2018"),
])
def test_p040_years_without_the_op(year, match):
    with pytest.raises(ValueError, match=match):
        schedule_a_deductions(100_000, "single", year, state_local_income_taxes=5_000)


def test_p040_a_nonresident_alien_is_sent_to_schedule_a_1040nr():
    with pytest.raises(ValueError, match=r"REFUSED: .*Schedule A \(Form 1040-NR\).*sched_a_nr"):
        schedule_a_deductions(100_000, "single", 2025, state_local_income_taxes=5_000, nonresident_alien=True)


def test_p040_2026_declares_the_block_deliberately_absent():
    pack = load_knowledge("federal", 2026)
    assert pack.tax.schedule_a is None and "schedule_a" in pack.provisional.blocks_deliberately_absent
    for year in (2023, 2024, 2025):
        block = load_knowledge("federal", year).tax.schedule_a
        assert (block.medical_agi_floor_rate, block.charitable_lowest_limit_rate,
                block.charitable_cash_limit_rate) == (Decimal("0.075"), Decimal("0.20"), Decimal("0.60"))


# ── fill -> verify_form with the recompute (the cached 2025 blank) ────────────────────────────────────────────────


def _cached_blank(year: int):
    pack = PACKS[year]
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {year} Schedule A blank is not cached — warm it with fetch_blank({pack.source_url})")
    return path


@pytest.mark.parametrize("case", ["sa1", "sales_tax_elected", "phase_down_mfs", "below_standard_elected"])
def test_p040_the_op_output_fills_the_pack_and_verifies_with_the_recompute(case, tmp_path):
    if case == "sa1":
        r = _sa1(other_taxes=[{"type": "Foreign income tax", "amount": 150}], investment_interest=200,
                 casualty_theft_loss=1_000, other_itemized=[{"type": "Federal estate tax on IRD", "amount": 75}])
    elif case == "sales_tax_elected":
        r = schedule_a_deductions(120_000, "single", 2025, state_local_income_taxes=1_000, general_sales_taxes=2_400,
                                  elect_general_sales_tax=True, real_estate_taxes=3_000, gifts_cash=900)
    elif case == "phase_down_mfs":
        r = schedule_a_deductions(300_000, "married_filing_separately", 2025, state_local_income_taxes=30_000)
    else:
        r = schedule_a_deductions(60_000, "married_filing_jointly", 2025, state_local_income_taxes=4_000,
                                  elect_itemize=True)
    values = {"name": "Avery Example", "identifying_number": "999-88-1234", **r.lines}
    out = tmp_path / "sched_a.pdf"
    fill_form(PACKS[2025], values, _cached_blank(2025), out)
    report = verify_form(PACKS[2025], out, expected=values, independent=r.independent)
    fails = [c.detail for section in (report.assertions, report.relations, report.recompute, report.clipping)
             for c in section if c.status == "FAIL"]
    assert report.ok, fails
    assert {c.line for c in report.recompute if c.status == "PASS"} == set(r.independent)


def test_p040_the_recompute_catches_a_wrong_limit_the_relations_cannot(tmp_path):
    # MFS at 300,000 of MAGI: the limit is 12,500. 15,000 is under the printed $40,000 bound and under 5d, so every
    # relation passes; only the op's recompute knows the worksheet.
    r = schedule_a_deductions(300_000, "married_filing_separately", 2025, state_local_income_taxes=30_000)
    wrong = {**r.lines, "5e": 15_000, "7": 15_000, "17": 15_000}
    assert all(c.status == "PASS" for c in relations(PACKS[2025], wrong))
    out = tmp_path / "sched_a_wrong.pdf"
    fill_form(PACKS[2025], {"name": "Avery Example", "identifying_number": "999881234", **wrong},
              _cached_blank(2025), out)
    report = verify_form(PACKS[2025], out, independent=r.independent)
    assert not report.ok
    assert sorted(c.line for c in report.recompute if c.status == "FAIL") == ["17", "5e", "7"]


@pytest.mark.parametrize("year", [2023, 2024])
def test_p040_a_2023_and_2024_separate_return_fills_and_verifies(year, tmp_path):
    r = schedule_a_deductions(90_000, "married_filing_separately", year, state_local_income_taxes=9_000,
                              medical_expenses=8_000, gifts_cash=500)
    values = {"name": "Avery Example", "identifying_number": "999-88-1234", **r.lines}
    out = tmp_path / f"sched_a_{year}.pdf"
    fill_form(PACKS[year], values, _cached_blank(year), out)
    report = verify_form(PACKS[year], out, expected=values, independent=r.independent)
    assert report.ok, [c.detail for s in (report.assertions, report.relations, report.recompute) for c in s
                       if c.status == "FAIL"]
    assert r.lines["5e"] == 5_000 and r.lines["3"] == 6_750


# ── through the MCP server's calc, as an agent calls it ───────────────────────────────────────────────────────────


def test_p040_the_server_calc_op_and_its_describe_text():
    from taxfill_mcp.server import calc  # noqa: PLC0415

    out = calc("schedule_a_deductions", {
        "agi": 180_000, "filing_status": "single", "year": 2025, "medical_expenses": 15_000,
        "state_local_income_taxes": 12_345, "real_estate_taxes": 8_000, "personal_property_taxes": 455,
        "mortgage_interest_1098": 14_200, "acquisition_debt_within_limit": True, "mortgage_all_for_home": True,
        "gifts_cash": 3_000, "gifts_noncash": 400})
    assert out["itemized_total"] == out["lines"]["17"] == out["independent"]["17"] == 39_900
    assert out["better"] == "itemized" and out["salt"]["limit"] == 40_000 and "provisional" not in out
    with pytest.raises(ValueError, match="REFUSED.*No number is given here"):
        calc("schedule_a_deductions", {"agi": 180_000, "filing_status": "single", "year": 2025,
                                       "mortgage_interest_1098": 14_200})
    with pytest.raises(ValueError, match="REFUSED: the 2026 Schedule A"):
        calc("schedule_a_deductions", {"agi": 180_000, "filing_status": "single", "year": 2026})
    text = calc("describe", {"op": "schedule_a_deductions"})["text"]
    assert "salt_magi_additions" in text and "REFUSES" in text


# ── P1-09 review follow-ups (2026-12-17) ──────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["Nonwinning lottery tickets", "Bingo losses", "Raffle tickets", "Wagering losses",
                                  "Casino losses", "Sports betting losses", "Poker tournament buy-ins"])
def test_p040_every_gambling_loss_needs_the_winnings(kind):
    # The 2025 Instructions for Schedule A, line 16: "Gambling losses (gambling losses include, but aren't limited
    # to, the cost of nonwinning bingo, lottery, and raffle tickets) but only to the extent of gambling winnings".
    # Before the review only a type containing 'gambl' was capped: a $900 lottery loss went on line 16 in full.
    with pytest.raises(ValueError, match=r"REFUSED: gambling losses .*nonwinning bingo, lottery, and raffle"):
        schedule_a_deductions(90_000, "single", 2025, other_itemized=[{"type": kind, "amount": 900}])
    r = schedule_a_deductions(90_000, "single", 2025, other_itemized=[{"type": kind, "amount": 900}],
                              gambling_winnings=100)
    assert (r.lines["16"], r.lines["17"], r.lines["16.type"]) == (100, 100, "Gambling losses $100")


def test_p040_gambling_and_raffle_losses_share_one_cap():
    # 500 + 800 = 1,300 of losses, 600 of winnings: line 16 = min(1,300, 600) = 600 (the op gave 1,300 before).
    r = schedule_a_deductions(90_000, "single", 2025, gambling_winnings=600, other_itemized=[
        {"type": "Gambling losses", "amount": 500}, {"type": "Raffle tickets", "amount": 800}])
    assert r.lines["16"] == r.itemized_total == 600 and "capped at the winnings" in r.work
    # The separate gambling_losses argument joins the same cap, and a non-gambling item stays as it is.
    r = schedule_a_deductions(90_000, "single", 2025, gambling_losses=700, gambling_winnings=1_000, other_itemized=[
        {"type": "Lottery tickets", "amount": 500}, {"type": "Federal estate tax on IRD", "amount": 75}])
    assert r.lines["16"] == 1_075 and r.inputs["gambling_losses"] == 700
    with pytest.raises(ValueError, match=r"REFUSED: gambling losses \(gambling_losses \$700\)"):
        schedule_a_deductions(90_000, "single", 2025, gambling_losses=700)


def test_p040_the_instructions_other_line_16_items_are_not_read_as_gambling():
    for kind in ("Casualty and theft losses of income-producing property", "Federal estate tax on income in respect "
                 "of a decedent", "Amortizable bond premium", "Ordinary loss on a contingent payment debt instrument",
                 "Claim of right repayment over $3,000", "Unrecovered investment in a pension",
                 "Impairment-related work expenses of a disabled person", "Alphabet Inc. bond premium"):
        assert not _GAMBLING_RE.search(kind), kind


def test_p040_a_negative_agi_with_medical_expenses_is_refused():
    # The face's line 3 ("Multiply line 2 by 7.5%") would be -1,500 and line 4 4,500, more than the 3,000 spent; the
    # op used to write line 3 = 0, which the pack's own `3 == 2 * 0.075` then failed.
    with pytest.raises(ValueError, match=r"REFUSED: AGI -\$20,000 is negative, so line 3"):
        schedule_a_deductions(-20_000, "single", 2025, medical_expenses=3_000)
    r = schedule_a_deductions(-20_000, "single", 2025, state_local_income_taxes=2_000)
    assert not {"1", "2", "3", "4"} & set(r.lines) and r.itemized_total == 2_000


def test_p040_the_medical_floor_is_rounded_not_truncated():
    # 86,007 x 7.5% = 6,450.525 -> 6,451 (half a dollar rounds up); truncating would give 6,450.
    r = schedule_a_deductions(86_007, "single", 2025, medical_expenses=7_000)
    assert (r.lines["3"], r.lines["4"]) == (6_451, 549)
    assert [c.status for c in relations(PACKS[2025], r.lines) if c.relation == "3 == 2 * 0.075"] == ["PASS"]


def test_p040_reduced_means_the_limit_is_below_the_returns_cap():
    # MFS 250,002: line 6 = 2, line 7 = 0.6 -> 1, line 9 = 39,999, half = 19,999.50 -> 20,000: the full separate cap.
    r = schedule_a_deductions(250_002, "married_filing_separately", 2025, state_local_income_taxes=30_000)
    assert (r.salt.limit, r.lines["5e"], r.salt.reduced) == (20_000, 20_000, False)
    # MFS 250,005: 30% x 5 = 1.50 -> 2, line 9 = 39,998, half = 19,999: below the separate cap, so reduced.
    r = schedule_a_deductions(250_005, "married_filing_separately", 2025, state_local_income_taxes=30_000)
    assert (r.salt.limit, r.salt.reduced) == (19_999, True)


@pytest.mark.parametrize("status,magi,limit,reduced", [
    ("single", 500_005, 39_998, True),     # 30% x 5 = 1.50 -> 2 (the old estimate figure was 39,999)
    ("single", 500_001, 40_000, False),    # 0.30 -> 0 (the old estimate said reduced)
    ("married_filing_separately", 250_002, 20_000, False),
])
def test_p040_the_estimates_salt_limit_rounds_each_worksheet_line(status, magi, limit, reduced):
    block = load_knowledge("federal", 2025).tax.salt_cap
    assert _salt_limit(block, magi, status) == (limit, reduced)


def test_p040_a_long_seller_payee_is_refused_with_the_limit():
    payee = "Jordan Q. Sellerperson, SSN 999-00-1234, 1234 Long Meadow Lane Apt 56, Springfield Township, ST 99999"
    with pytest.raises(ValueError, match=r"REFUSED: .*are 1\d\d characters and the 2025 pack's field holds at most 79"):
        schedule_a_deductions(90_000, "single", 2025, mortgage_interest_not_1098=5_000, seller_financed_payee=payee,
                              **MORTGAGE_OK)
    short = "J. Sellerperson 999-00-1234 1234 Long Meadow Ln 56, Springfield ST 99999"
    r = schedule_a_deductions(90_000, "single", 2025, mortgage_interest_not_1098=5_000, seller_financed_payee=short,
                              **MORTGAGE_OK)
    assert r.lines["8b.payee"] == short
    with pytest.raises(ValueError, match=r"REFUSED: the line 6 write-in '6.type' would be \d+ characters"):
        schedule_a_deductions(90_000, "single", 2025, other_taxes=[
            {"type": "Foreign income tax paid to the Republic of Examplestan on dividends", "amount": 150},
            {"type": "Generation-skipping tax on an income distribution", "amount": 90}])


def test_p040_line_16_items_too_long_for_the_row_go_on_a_statement(tmp_path):
    items = [{"type": "Federal estate tax on income in respect of a decedent", "amount": 500},
             {"type": "Unrecovered investment in a pension (annuity started 2010)", "amount": 800}]
    r = schedule_a_deductions(90_000, "single", 2025, other_itemized=items)
    assert (r.lines["16"], r.lines["16.type"]) == (1_300, "See attached statement")
    assert any("attach a statement showing the type and amount of each expense (Federal estate tax on income in "
               "respect of a decedent $500; Unrecovered investment in a pension (annuity started 2010) $800; total "
               "$1,300)" in c for c in r.confirm)
    values = {"name": "Avery Example", "identifying_number": "999-88-1234", **r.lines}
    out = tmp_path / "sched_a_statement.pdf"
    fill_form(PACKS[2025], values, _cached_blank(2025), out)
    report = verify_form(PACKS[2025], out, expected=values, independent=r.independent)
    assert report.ok, [c.detail for sec in (report.assertions, report.relations, report.recompute) for c in sec
                       if c.status == "FAIL"]
    # One short item still goes on the row itself.
    assert schedule_a_deductions(90_000, "single", 2025, other_itemized=items[:1]).lines["16.type"] == (
        "Federal estate tax on income in respect of a decedent $500")


def test_p040_the_describe_text_lists_every_refusal():
    from taxfill_mcp.server import calc  # noqa: PLC0415

    text = " ".join(calc("describe", {"op": "schedule_a_deductions"})["text"].split())
    for refusal in ("2026", "TY2022 and earlier", "line 8b interest to the seller without the payee",
                    "a negative AGI with medical expenses", "gambling losses", "gambling_losses"):
        assert refusal in text, refusal


# ── 2026, worked by hand from the drafts read 2026-12-22 (Schedule A Created 12/9/26; its instructions, Dec 8) ──


def _work_2026(agi, status, **given):
    """The working only compute/ calls; the calc op refuses 2026 (output freeze KG8)."""
    return work_schedule_a(load_knowledge("federal", 2026), agi, status, **given)


def test_2026_the_working_answers_and_the_op_in_front_of_it_refuses():
    assert _work_2026(180_000, "single", state_local_income_taxes=20_000).itemized_total == 20_000
    with pytest.raises(ValueError, match="REFUSED: the 2026 Schedule A renumbers its lines"):
        schedule_a_deductions(180_000, "single", 2026, state_local_income_taxes=20_000)
    with pytest.raises(TypeError, match="mortgage_insurance_premiums"):
        schedule_a_deductions(180_000, "single", 2026, mortgage_insurance_premiums=1)


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_the_op_is_the_working_in_its_own_years(year):
    given = dict(state_local_income_taxes=20_000, gifts_cash=500, mortgage_interest_1098=9_000, **MORTGAGE_OK)
    assert (work_schedule_a(load_knowledge("federal", year), 180_000, "single", **given)
            == schedule_a_deductions(180_000, "single", year, **given))


def test_2026_a_joint_return_over_the_37_percent_bracket():
    """AGI 900,000. 5e: 40,400 less 30% of 395,000 is below zero, so 10,000. 15: 20,000 - 0.5% x 900,000 = 15,500.
    Worksheet, line 18: (1) 10,000 + 24,000 + 15,500 = 49,500; (4) 900,000 - 0; (5) 768,700; (6) 131,300; (7) 49,500;
    (8) 49,500 x 5.4% = 2,673; (9) 46,827. The standard deduction is 32,200."""
    r = _work_2026(900_000, "married_filing_jointly", state_local_income_taxes=45_000,
                              mortgage_interest_1098=24_000, gifts_cash=20_000, schedule_1a_deduction=0,
                              qbi_deduction=0, **MORTGAGE_OK)
    assert r.lines == {"5a": 45_000, "5d": 45_000, "5e": 10_000, "7": 10_000, "8a": 24_000, "8e": 24_000,
                       "10": 24_000, "11": 20_000, "15": 15_500, "18": 46_827, "18.may_be_limited": True}
    assert (r.itemized_total, r.standard_deduction, r.deduction, r.better) == (46_827, 32_200, 46_827, "itemized")
    assert "f1040sa--dft.pdf" in r.citations[1].url and any("Line 18, p. 14" in c.source for c in r.citations)


def test_2026_the_worksheet_takes_the_smaller_excess_and_lines_13a_and_13b():
    """Single, AGI 650,000, line 13b 0: excess 9,400 x 5.4% = 507.60, so 508 off 30,000. With 10,000 on lines 13a and
    13b the excess is gone, and the face's question (over 384,350) is still yes."""
    base = dict(state_local_income_taxes=45_000, mortgage_interest_1098=20_000, **MORTGAGE_OK)
    r = _work_2026(650_000, "single", schedule_1a_deduction=0, qbi_deduction=0, **base)
    assert r.itemized_total == 30_000 - 508
    r = _work_2026(650_000, "single", schedule_1a_deduction=4_000, qbi_deduction=6_000, **base)
    assert r.itemized_total == 30_000 and r.lines["18.may_be_limited"] is True
    with pytest.raises(ValueError, match="REFUSED: AGI .*lines 13a .*and 13b .*Pass schedule_1a_deduction"):
        _work_2026(650_000, "single", **base)


@pytest.mark.parametrize("status,agi,deductible", [
    ("single", 100_000, 1_500), ("single", 102_500, 1_050), ("single", 109_001, 0),
    ("married_filing_separately", 52_500, 750)])
def test_2026_mortgage_insurance_premiums(status, agi, deductible):
    """Line 8d worksheet, 1,500 of premiums: 2,500 over 100,000 counts as 3,000, so 30% is lost; on a separate return
    2,500 over 50,000 is 5 steps of 500, so 50%."""
    r = _work_2026(agi, status, mortgage_insurance_premiums=1_500, **MORTGAGE_OK)
    assert r.lines.get("8d", 0) == deductible and r.lines.get("8e", 0) == deductible


@pytest.mark.parametrize("winnings,allowed", [(9_000, 4_500), (4_000, 4_000)])
def test_2026_gambling_losses_count_at_90_percent_up_to_the_winnings(winnings, allowed):
    r = _work_2026(60_000, "single", gambling_losses=5_000, gambling_winnings=winnings)
    assert r.lines["17a"] == r.lines["17z"] == r.lines["18"] == allowed


def test_2026_other_deductions_go_on_their_own_lines():
    r = _work_2026(60_000, "single", gifts_cash=400, other_itemized=[
        {"type": "Amortizable bond premium", "amount": 200}, {"type": "17e", "amount": 50}])
    assert r.lines == {"11": 400, "15": 100, "17e": 50, "17f": 200, "17z": 250, "18": 350, "18.not_limited": True}
    for kind in ("miscellaneous", "net qualified disaster loss"):
        with pytest.raises(ValueError, match="has a line for each kind"):
            _work_2026(60_000, "single", other_itemized=[{"type": kind, "amount": 200}])
    with pytest.raises(ValueError, match="gambling_winnings"):
        _work_2026(60_000, "single", other_itemized=[{"type": "17a", "amount": 200}])


def test_the_2026_inputs_are_refused_in_an_earlier_year():
    with pytest.raises(ValueError, match="REFUSED: mortgage insurance premiums"):
        work_schedule_a(load_knowledge("federal", 2025), 60_000, "single", mortgage_insurance_premiums=100, **MORTGAGE_OK)
    with pytest.raises(ValueError, match="from 2026"):
        work_schedule_a(load_knowledge("federal", 2025), 60_000, "single", qbi_deduction=100)


@pytest.mark.parametrize("case,given", [
    ("e06_joint_itemized_state_tax_at_2026_limit", dict(state_local_income_taxes=16_700, real_estate_taxes=25_000,
                                                       mortgage_interest_1098=14_275, gifts_cash=6_400)),
    ("e06b_joint_itemized_state_tax_below_limit", dict(state_local_income_taxes=16_700, real_estate_taxes=23_550,
                                                      mortgage_interest_1098=14_275, gifts_cash=6_400)),
    ("e07_joint_state_tax_limit_cut", dict(state_local_income_taxes=31_000, real_estate_taxes=14_000,
                                           mortgage_interest_1098=17_990))])
def test_2026_the_working_gives_the_hand_cases_of_another_author(case, given):
    data = yaml.safe_load((Path(__file__).parent / f"data/hand_cases_2026/{case}.yaml").read_text(encoding="utf-8"))
    expected, agi = data["expected"]["schedule_a"], data["expected"]["lines"]["11b"]
    r = _work_2026(agi, "married_filing_jointly", **given, **MORTGAGE_OK)
    assert {k: v for k, v in r.lines.items() if not isinstance(v, bool)} == {
        k: v for k, v in expected.items() if isinstance(v, int) and not isinstance(v, bool)}
