"""P1-09 / P1-11 (P-040): calc op form_8959, the whole Form 8959 for TY2023-2026.

Every expected figure is worked by hand from the printed Form 8959 lines (quoted in the packs) and the Instructions
for Form 8959 (quoted in taxfill_core/form_8959.py). All names and numbers are fictitious.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from taxfill_core.calc import additional_medicare_tax
from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.form_8959 import form_8959
from taxfill_core.knowledge import form_line, form_line_entry, load_knowledge
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.schemas.profile import Answer, Household, Profile, Provenance
from taxfill_core.verify import relations, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKS = {y: load_pack(REPO_ROOT / f"formpacks/federal/{y}/f8959/pack.yaml") for y in (2023, 2024, 2025, 2026)}
TWO_W2S = [{"box5": 150_000, "box6": 2_175}, {"box5": 90_000, "box6": 1_305}]


def _passes(year: int, lines: dict) -> None:
    checks = relations(PACKS[year], lines)
    assert checks and all(c.status == "PASS" for c in checks), [c.detail for c in checks if c.status != "PASS"]


# ── Part I and Part V ─────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_p040_two_employers_neither_over_200000(year):
    r = form_8959("single", year, w2s=TWO_W2S)
    # 1 = 4 = 240,000; 6 = 40,000; 7 = 360; 18 = 360. Part V: 19 = 3,480; 21 = 1.45% x 240,000 = 3,480; 22 = 0.
    assert r.lines == {"1": 240_000, "4": 240_000, "5": 200_000, "6": 40_000, "7": 360, "18": 360, "19": 3_480,
                       "20": 240_000, "21": 3_480, "22": 0, "24": 0}
    assert (r.additional_medicare_tax, r.additional_medicare_withholding, r.file_required) == (360, 0, True)
    assert r.independent == r.lines
    assert r.destinations == {"sched2.additional_medicare": 360, "f1040.additional_medicare_withholding": 0}
    _passes(year, r.lines)


def test_p040_a_joint_return_with_the_employer_withholding():
    r = form_8959("married_filing_jointly", 2025, w2s=[{"box5": 300_000, "box6": 5_250}])
    # box 6 = 1.45% x 300,000 + 0.9% x 100,000 = 4,350 + 900.
    assert (r.lines["7"], r.lines["21"], r.lines["22"], r.lines["24"]) == (450, 4_350, 900, 900)
    assert r.threshold == 250_000 and any("BOTH spouses" in c for c in r.confirm)
    _passes(2025, r.lines)


def test_p040_a_separate_return():
    r = form_8959("married_filing_separately", 2025, w2s=[{"box5": 150_000, "box6": 2_175}])
    assert (r.lines["5"], r.lines["6"], r.lines["7"]) == (125_000, 25_000, 225)
    assert any("community property" in c for c in r.confirm)


@pytest.mark.parametrize("box5,tax", [(200_055, 0), (200_056, 1), (200_000, 0), (200_111, 1)])
def test_p040_line_7_rounds_half_a_dollar_up(box5, tax):
    # 55 x 0.009 = 0.495 -> 0; 56 x 0.009 = 0.504 -> 1; 111 x 0.009 = 0.999 -> 1.
    assert form_8959("single", 2025, w2s=[{"box5": box5, "box6": 0}]).lines["7"] == tax


def test_p040_cents_are_kept_until_the_line_is_rounded():
    r = form_8959("single", 2025, w2s=[{"box5": "100000.40", "box6": "1450.01"}, {"box5": 100_000.40, "box6": 1_450}])
    assert (r.lines["1"], r.lines["6"], r.lines["19"], r.lines["21"]) == (200_001, 1, 2_900, 2_900)


def test_p040_line_21_rounds_the_regular_rate():
    # 1.45% x 250,010 = 3,625.145 -> 3,625.
    r = form_8959("single", 2025, w2s=[{"box5": 250_010, "box6": 3_625.15}])
    assert (r.lines["21"], r.lines["22"]) == (3_625, 0)


def test_p040_box_12_codes_b_and_n_join_line_19():
    r = form_8959("single", 2025, w2s=[{"box5": 210_000, "box6": 3_135, "uncollected_medicare": 40}])
    assert (r.lines["19"], r.lines["21"], r.lines["22"]) == (3_175, 3_045, 130)
    assert not any("codes B and N" in c for c in r.confirm)
    assert any("codes B and N" in c for c in form_8959("single", 2025, w2s=[{"box5": 1, "box6": 1}]).confirm)


def test_p040_below_every_threshold_nothing_to_file():
    r = form_8959("single", 2025, w2s=[{"box5": 120_000, "box6": 1_740}])
    assert (r.additional_medicare_tax, r.additional_medicare_withholding, r.file_required) == (0, 0, False)
    assert any("need not be filed" in c for c in r.confirm)


def test_p040_one_w2_over_200000_must_file_even_without_tax():
    # MFJ: 201,000 is under the $250,000 threshold, but one Form W-2's box 5 is over $200,000 (Who Must File).
    r = form_8959("married_filing_jointly", 2025, w2s=[{"box5": 201_000, "box6": 2_923.50}])
    assert r.additional_medicare_tax == 0 and r.file_required
    assert (r.lines["21"], r.lines["22"], r.lines["24"]) == (2_915, 9, 9)


# ── self-employment ───────────────────────────────────────────────────────────────────────────────────────────────


def test_p040_wages_and_self_employment_match_the_additional_medicare_tax_op():
    # Schedule SE line 6 of 46,175 is 50,000 of profit x 92.35%.
    r = form_8959("single", 2025, w2s=[{"box5": 180_000, "box6": 2_610}], se_income=46_175)
    assert {k: r.lines[k] for k in ("8", "9", "10", "11", "12", "13", "18")} == {
        "8": 46_175, "9": 200_000, "10": 180_000, "11": 20_000, "12": 26_175, "13": 236, "18": 236}
    other = additional_medicare_tax(180_000, "single", 2025, se_net_profit=50_000)
    assert other.additional_medicare_tax == r.additional_medicare_tax == r.lines["7"] + r.lines["13"]
    _passes(2025, r.lines)


@pytest.mark.parametrize("year", [2023, 2024, 2025, 2026])
@pytest.mark.parametrize("wages,profit,status", [
    (230_000, 40_000, "single"), (120_000, 160_000, "married_filing_jointly"),
    (260_000, 0, "married_filing_separately"), (0, 250_000, "head_of_household"),
])
def test_p040_the_total_equals_the_additional_medicare_tax_op(year, wages, profit, status):
    se = additional_medicare_tax(wages, status, year, se_net_profit=profit)
    line6 = load_knowledge("federal", year).tax.se_tax.net_earnings_factor * profit
    r = form_8959(status, year, w2s=[{"box5": wages, "box6": 0}] if wages else None, se_income=line6 if profit else None)
    assert r.additional_medicare_tax == se.additional_medicare_tax
    _passes(year, r.lines)


def test_p040_a_self_employment_loss_counts_as_zero():
    r = form_8959("single", 2025, w2s=[{"box5": 220_000, "box6": 3_370}], se_income=-5_000)
    assert (r.lines["8"], r.lines["13"], r.lines["7"], r.lines["18"]) == (0, 0, 180, 180)
    assert "a loss counts as zero" in r.work
    _passes(2025, r.lines)


def test_p040_a_joint_return_does_not_net_one_spouses_loss_against_the_others_profit():
    # Instructions for Form 8959 (2025): "Combine amounts from this line if you have multiple Schedules SE" and
    # "negative amounts shouldn't be considered for purposes of Form 8959": 60,000 and -3,000 make 60,000, not 57,000.
    r = form_8959("married_filing_jointly", 2025, w2s=[{"box5": 230_000, "box6": 3_335}], se_income=[60_000, -3_000])
    assert (r.lines["8"], r.lines["11"], r.lines["12"], r.lines["13"]) == (60_000, 20_000, 40_000, 360)
    both = form_8959("married_filing_jointly", 2025, w2s=[{"box5": 230_000, "box6": 0}], se_income=[30_000, 30_000])
    assert both.lines["8"] == 60_000


def test_p040_a_wage_only_return_leaves_part_ii_blank_and_passes_line_10():
    # P1-11: the old `10 == 4` failed this return; `10 * 8 == 4 * 8` holds with Part II blank.
    r = form_8959("single", 2025, w2s=TWO_W2S)
    assert not {"8", "9", "10", "11", "12", "13"} & set(r.lines)
    for year in (2023, 2024, 2025):
        assert "10 * 8 == 4 * 8" in PACKS[year].relations and "10 == 4" not in PACKS[year].relations
        _passes(year, form_8959("single", year, w2s=TWO_W2S).lines)
    # ... and the copy is still checked when Part II is filled.
    bad = {**form_8959("single", 2025, w2s=[{"box5": 180_000, "box6": 0}], se_income=46_175).lines, "10": 170_000}
    assert "10 * 8 == 4 * 8" in [c.relation for c in relations(PACKS[2025], bad) if c.status == "FAIL"]
    assert "15 * 13 == 4 * 13" in PACKS[2026].relations
    bad26 = {**form_8959("single", 2026, w2s=[{"box5": 180_000, "box6": 0}], se_income=46_175).lines, "15": 170_000}
    assert "15 * 13 == 4 * 13" in [c.relation for c in relations(PACKS[2026], bad26) if c.status == "FAIL"]


# ── RRTA ──────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_p040_rrta_is_compared_to_the_threshold_on_its_own():
    r = form_8959("single", 2025, rrta=[{"compensation": 230_000, "additional_medicare_withheld": 270}])
    assert r.lines == {"14": 230_000, "15": 200_000, "16": 30_000, "17": 270, "18": 270, "23": 270, "24": 270}
    _passes(2025, r.lines)
    # Instructions, Example 6: wages 190,000 and RRTA 150,000 on a joint return owe nothing (not combined).
    r = form_8959("married_filing_jointly", 2025, w2s=[{"box5": 190_000, "box6": 0}], rrta=[{"compensation": 150_000}])
    assert r.additional_medicare_tax == 0


# ── 2026: the renumbered face and the provisional pack ────────────────────────────────────────────────────────────


def test_p040_2026_renumbers_the_parts():
    r = form_8959("married_filing_jointly", 2026, w2s=[{"box5": 230_000, "box6": 3_335}], se_income=[60_000, -3_000],
                  rrta=[{"compensation": 260_000, "additional_medicare_withheld": 540}])
    # RRTA is Part II (8-11), line 12 adds wages and RRTA, self-employment is Part IV (13-18).
    assert r.lines == {"1": 230_000, "4": 230_000, "5": 250_000, "6": 0, "7": 0, "8": 260_000, "9": 250_000,
                       "10": 10_000, "11": 90, "12": 90, "13": 60_000, "14": 250_000, "15": 230_000, "16": 20_000,
                       "17": 40_000, "18": 360, "19": 3_335, "20": 230_000, "21": 3_335, "22": 0, "23": 540,
                       "24": 540}
    assert r.destinations == {"sched2.additional_medicare": 90, "sched2.additional_medicare_se": 360,
                              "f1040.additional_medicare_withholding": 540}
    assert r.additional_medicare_tax == 450
    assert form_line_entry(2026, "f8959.total_tax").line is None and form_line(2026, "f8959.wage_rrta_tax") == "12"
    _passes(2026, r.lines)


@pytest.mark.parametrize("year,se_line", [(2023, "8"), (2024, "8"), (2025, "8"), (2026, "13")])
def test_p040_the_roles_are_read_off_each_face(year, se_line):
    assert form_line(year, "f8959.se_income") == se_line
    assert form_line(year, "f8959.withholding_total") == "24" and form_line(year, "f8959.medicare_wages") == "1"


def test_p040_years_without_the_form_s_lines_are_refused():
    with pytest.raises(ValueError, match=r"REFUSED: the 2022 federal knowledge pack carries no Form 8959 lines .*TY2023-2026"):
        form_8959("single", 2022, w2s=TWO_W2S)
    with pytest.raises(ValueError, match=r"REFUSED: no federal knowledge pack for 2018"):
        form_8959("single", 2018, w2s=TWO_W2S)


def test_p040_bad_inputs():
    with pytest.raises(ValueError, match="cannot be negative"):
        form_8959("single", 2025, w2s=[{"box5": -1, "box6": 0}])
    with pytest.raises(ValueError, match="w2s\\[0\\] must be a mapping"):
        form_8959("single", 2025, w2s=[{"box1": 5}])
    with pytest.raises(ValueError, match="rrta\\[0\\] must be a mapping"):
        form_8959("single", 2025, rrta=[{"additional_medicare_withheld": 5}])
    with pytest.raises(ValueError, match="unknown filing_status"):
        form_8959("joint", 2025)


# ── the estimate's Part V figure ──────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("year", [2023, 2024, 2025, 2026])
@pytest.mark.parametrize("box5s,box6s", [([300_000], [5_250]), ([240_000], [3_840]), ([210_000], [3_135]),
                                         ([85_901, 191_976], [2_145, 2_784]), ([218_184], [4_063])])
def test_p040_the_estimates_part_v_figure_is_the_ops_line_24(year, box5s, box6s):
    # P1-09 review: 2023 and 2024 carry no employee_social_security.medicare_rate, so the estimate gave no Part V
    # credit there (op line 24 = 900 and 899 for the two cross-check returns); it now reads Form 8959's own rate.
    single = Profile(household=Household(marital_status=Answer(value="unmarried", provenance=Provenance.user_stated()),
                                         filing_status=Answer(value="single", provenance=Provenance.user_stated())))
    wages = sum(box5s)
    est = estimate_refund(single, year, IncomeSnapshot(wages=wages, federal_withholding=40_000, medicare_wages=wages,
                                                       medicare_tax_withheld=box6s))
    withheld = next(ln.amount for ln in est.composition if ln.slot == "additional_medicare_withholding")
    op = form_8959("single", year, w2s=[{"box5": b5, "box6": b6} for b5, b6 in zip(box5s, box6s)])
    assert -withheld == op.lines["24"] > 0
    assert not any(a.startswith("NOT ESTIMATED — Additional Medicare Tax withholding") for a in est.assumptions)


# ── fill -> verify_form with the recompute (the cached blanks) ────────────────────────────────────────────────────


def _cached_blank(year: int):
    pack = PACKS[year]
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {year} Form 8959 blank is not cached — warm it with fetch_blank({pack.source_url})")
    return path


@pytest.mark.parametrize("year,case", [(2025, "wages"), (2025, "all"), (2025, "loss"), (2024, "all"),
                                       (2023, "wages")])
def test_p040_the_op_output_fills_the_pack_and_verifies_with_the_recompute(year, case, tmp_path):
    if case == "wages":
        r = form_8959("single", year, w2s=TWO_W2S)
    elif case == "all":
        r = form_8959("married_filing_jointly", year, w2s=[{"box5": 230_000, "box6": 3_335}], unreported_tips=1_200,
                      form_8919_wages=2_500, se_income=[60_000, 4_000],
                      rrta=[{"compensation": 260_000, "additional_medicare_withheld": 540}])
    else:
        r = form_8959("single", year, w2s=[{"box5": 220_000, "box6": 3_370}], se_income=-5_000)
    values = {"name": "Avery Example", "identifying_number": "999-88-1234", **r.lines}
    out = tmp_path / "f8959.pdf"
    fill_form(PACKS[year], values, _cached_blank(year), out)
    report = verify_form(PACKS[year], out, expected=values, independent=r.independent)
    fails = [c.detail for section in (report.assertions, report.relations, report.recompute, report.clipping)
             for c in section if c.status == "FAIL"]
    assert report.ok, fails
    assert {c.line for c in report.recompute if c.status == "PASS"} == set(r.independent)


def test_p040_the_recompute_catches_a_hand_figured_part_v(tmp_path):
    # The walkthrough's hand arithmetic: line 22 from the UNROUNDED 1.45% product, one dollar off, with 24 = 22 + 23
    # still consistent. The relation `22 == max(0, 19 - 21)` holds on the face's lines, but the recompute does not.
    r = form_8959("single", 2025, w2s=[{"box5": 210_000, "box6": 3_135}])
    wrong = {**r.lines, "22": r.lines["22"] + 1, "24": r.lines["24"] + 1, "19": r.lines["19"] + 1}
    out = tmp_path / "f8959_wrong.pdf"
    fill_form(PACKS[2025], {"name": "Avery Example", "identifying_number": "999881234", **wrong},
              _cached_blank(2025), out)
    report = verify_form(PACKS[2025], out, independent=r.independent)
    assert not report.ok
    assert sorted(c.line for c in report.recompute if c.status == "FAIL") == ["19", "22", "24"]


# ── through the MCP server's calc, as an agent calls it ───────────────────────────────────────────────────────────


def test_p040_the_server_calc_op_and_its_describe_text():
    from taxfill_mcp.server import calc  # noqa: PLC0415

    out = calc("form_8959", {"filing_status": "single", "year": 2025, "w2s": TWO_W2S})
    assert (out["additional_medicare_tax"], out["lines"]["21"], out["independent"]["24"]) == (360, 3_480, 0)
    assert "provisional" not in out
    out26 = calc("form_8959", {"filing_status": "single", "year": 2026, "w2s": TWO_W2S})
    assert out26["additional_medicare_tax"] == 360 and out26.get("provisional")
    text = calc("describe", {"op": "form_8959"})["text"]
    assert "se_income" in text and "rrta" in text


# ── P1-09 review follow-ups (2026-12-17) ──────────────────────────────────────────────────────────────────────────


def test_p040_schedule_se_amounts_are_added_with_cents_and_rounded_once():
    # 120,000.40 + 130,000.40 = 250,000.80 -> 250,001 (rounding each first gave 250,000, no excess and no filing).
    r = form_8959("married_filing_jointly", 2025, se_income=["120000.40", "130000.40"])
    assert (r.lines["8"], r.lines["11"], r.lines["12"], r.lines["13"]) == (250_001, 250_000, 1, 0)
    assert r.file_required          # Who Must File: wages plus self-employment income more than $250,000
    assert form_8959("head_of_household", 2024, se_income=["35417.61", "182342.63"]).lines["8"] == 217_760
    assert form_8959("married_filing_separately", 2026, se_income=["229850.19", "107313.36"]).lines["13"] == 337_164
    # A loss still counts as zero before the amounts are added.
    assert form_8959("married_filing_jointly", 2025, se_income=["60000.30", "-3000.90", "0.30"]).lines["8"] == 60_001


def test_p040_a_w2_without_box_6_is_refused():
    # Box 6 is Part V's first line: an entry without it used to read as $0 withheld, dropping the Part V credit.
    with pytest.raises(ValueError, match=r"w2s\[0\] must be a mapping with box5, box6 .*Part V's first line"):
        form_8959("single", 2025, w2s=[{"box5": 250_000}])
    with pytest.raises(ValueError, match=r"w2s\[1\] must be a mapping"):
        form_8959("single", 2025, w2s=[{"box5": 1, "box6": 0}, {"box6": 5}])
    assert form_8959("single", 2025, w2s=[{"box5": 250_000, "box6": 0}]).lines["19"] == 0


def test_p040_schedule_se_under_400_is_flagged():
    r = form_8959("single", 2025, se_income=399)
    assert any("If less than $400, stop" in c and "church employee income" in c for c in r.confirm)
    assert not any("If less than $400" in c for c in form_8959("single", 2025, se_income=400).confirm)
    assert not any("If less than $400" in c for c in form_8959("single", 2025, se_income=-200).confirm)


@pytest.mark.parametrize("year,se_line", [(2023, "8"), (2025, "8"), (2026, "13")])
def test_p040_the_instructions_citation_names_the_years_se_line(year, se_line):
    r = form_8959("single", year, w2s=TWO_W2S)
    source = r.citations[-1].source
    assert f"line {se_line} / self-employment income" in source and "Line 8" not in source


def test_p040_one_w2_over_200000_triggers_filing_with_no_tax_and_no_withholding():
    # Who Must File: one Form W-2's box 5 over $200,000 on a joint return under $250,000. Box 6 is exactly 1.45%
    # (2,914.50 -> 2,915 on line 19; 1.45% x 201,000 = 2,914.50 -> 2,915 on line 21), so line 24 is 0: only the
    # trigger makes the form required.
    r = form_8959("married_filing_jointly", 2025, w2s=[{"box5": 201_000, "box6": "2914.50"}])
    assert (r.additional_medicare_tax, r.lines["22"], r.lines["24"]) == (0, 0, 0)
    assert r.file_required
    # The same box 5 split over two employers is under the trigger: nothing to file.
    two = form_8959("married_filing_jointly", 2025, w2s=[{"box5": 100_500, "box6": "1457.25"},
                                                         {"box5": 100_500, "box6": "1457.25"}])
    assert (two.lines["24"], two.file_required) == (0, False)
    # The RRTA equivalent: box 14 compensation over $200,000, no tax, no withholding.
    rrta = form_8959("married_filing_jointly", 2025, rrta=[{"compensation": 201_000}])
    assert (rrta.additional_medicare_tax, rrta.lines["24"], rrta.file_required) == (0, 0, True)


@pytest.mark.parametrize("wages,status,profit,expected", [
    (200_055, "single", 0, 0),                              # line 7 = 0.495 -> 0 (cents first gave 0.50 -> 1)
    (125_000, "married_filing_separately", 130_000, 1_080),  # SE line 6 120,055: line 13 = 1,080.495 -> 1,080
    (250_000, "single", 50_000, 866),                       # 450 + 415.575 -> 416
])
def test_p040_additional_medicare_tax_rounds_each_line_like_the_form(wages, status, profit, expected):
    # P1-09 review: calc op additional_medicare_tax rounded each part to cents and then to dollars, $1 high at a
    # half cent. It now rounds each Form 8959 line once, as form_8959 does.
    calc = additional_medicare_tax(wages, status, 2025, se_net_profit=profit)
    se_line = load_knowledge("federal", 2025).tax.se_tax.net_earnings_factor * profit
    op = form_8959(status, 2025, w2s=[{"box5": wages, "box6": 0}], se_income=se_line if profit else None)
    assert calc.additional_medicare_tax == op.additional_medicare_tax == expected
    assert (calc.wage_portion, calc.se_portion) == (op.lines["7"], op.lines.get("13", 0))
