"""The 2026 facts a return calculator reads (web P4, read 2026-12-22): every block 2025 has is there, in the same shape,
some of them in ``return_calculator`` while output freeze KG8 holds, and each figure that another source also fixes agrees with it. The arithmetic below is done here by hand rules, not by
the engine. All values are IRS figures; there is no taxpayer in this file."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

import taxfill_core
from taxfill_core.calc import standard_deduction
from taxfill_core.knowledge import (
    Citation, FilingThresholds, FormLineEntry, FormLineError, ScheduleAParams, form_line, load_knowledge,
)

OLD, NEW = load_knowledge("federal", 2025), load_knowledge("federal", 2026)
ONLY = NEW.model_extra["return_calculator"]
_CREDIT_BLOCKS = ("savers_credit", "alternative_minimum_tax", "child_unearned_income", "dependent_standard_deduction")


def _shape(value):
    return {k: _shape(v) for k, v in value.items()} if isinstance(value, dict) else type(value).__name__


def test_the_year_is_still_for_planning_and_the_absent_blocks_are_absent():
    """The refusals print this list (KG8), so it may not change, and it must be true."""
    names = NEW.provisional.blocks_deliberately_absent
    assert names == ["filing_thresholds", "nonresident_income", "return_sources", "qbi_deduction", "schedule_a"]
    assert NEW.provisional.status == "planning_only" and NEW.filing_thresholds is None
    assert NEW.tax.qbi_deduction is None and NEW.tax.schedule_a is None
    assert not set(names) & (set(NEW.model_extra) | set(NEW.tax.model_extra))


def test_only_the_calculator_reads_its_block():
    """Whatever an MCP tool or the CLI can reach must not: its output is frozen (KG8)."""
    root = Path(taxfill_core.__file__).parent
    server = Path(__file__).resolve().parents[2] / "mcp-server" / "src"
    readers = {p.relative_to(root).as_posix() if root in p.parents else p.name
               for p in [*root.rglob("*.py"), *server.rglob("*.py")]
               if "return_calculator" in p.read_text(encoding="utf-8") and "compute" not in p.relative_to(
                   root if root in p.parents else server).parts and "_data" not in p.parts}
    assert readers == {"schedule_a.py"}                # work_schedule_a, behind the op's refusal
    with pytest.raises(FormLineError):
        form_line(2026, "sched_a.total")


def test_the_lines_of_the_block_are_form_line_entries_and_new_keys():
    entries = {k: FormLineEntry.model_validate(e) for k, e in ONLY["form_lines"].items()}
    assert not set(entries) & set(NEW.form_lines)
    assert all(e.printed.startswith(e.line) for e in entries.values())
    assert {k for k, e in entries.items() if e.line_source == "final"} == {"f1040.qbi_deduction"}


def test_return_sources_has_the_keys_of_2025_and_marks_every_draft():
    old, new = OLD.model_extra["return_sources"], ONLY["return_sources"]
    assert list(new) == list(old)
    for key, entry in new.items():
        c = Citation.model_validate(entry)
        assert "2026" in c.source and "2025)" not in c.source, key
        assert ("irs-dft/" in c.url) == ("DRAFT" in c.source), key
        assert "irs-dft/" in c.url or c.url.endswith("--2026.pdf"), key


@pytest.mark.parametrize("name", _CREDIT_BLOCKS)
def test_the_credit_blocks_have_the_shape_of_2025(name):
    assert _shape(getattr(NEW.credits, name)) == _shape(getattr(OLD.credits, name))


def test_nonresident_income_has_the_shape_and_the_statutory_figures_of_2025():
    old, new = OLD.tax.model_extra["nonresident_income"], ONLY["nonresident_income"]
    assert _shape(new) == _shape(old)
    assert {k: v for k, v in new.items() if k != "citation"} == {k: v for k, v in old.items() if k != "citation"}


def test_the_filing_thresholds_are_the_standard_deduction_plus_the_amount_for_age_65():
    amounts = FilingThresholds.model_validate(ONLY["filing_thresholds"]).amounts
    for status, row in amounts.items():
        if status == "married_filing_separately":
            assert row == {"any_age": 5}
            continue
        expected = [standard_deduction(status, 2026, age_65_plus=n).amount for n in range(len(row))]
        assert list(row.values()) == expected, status
    assert amounts["single"] == {"under_65": 16_100, "age_65_or_older": 18_150}


def test_the_minimum_tax_exemption_ends_where_the_revenue_procedure_says():
    """Rev. Proc. 2025-32 section 4.10 prints both ends: $680,200, $1,280,400 and $640,200 are the start plus the
    exemption divided by 50%."""
    amt = NEW.credits.alternative_minimum_tax
    for status, end in (("single", 680_200), ("married_filing_jointly", 1_280_400),
                        ("married_filing_separately", 640_200)):
        start, exemption = amt["exemption_phaseout_begins"][status], amt["exemption"][status]
        assert start + exemption / amt["exemption_phaseout_rate"] == end
    addition = amt["mfs_addition"]                     # the draft instructions: $70,100 from $780,400
    assert addition["over"] + addition["maximum"] / addition["rate"] == 780_400


def test_the_limit_on_itemized_deductions_starts_at_the_37_percent_bracket():
    limit = NEW.tax.model_extra["itemized_limitation"]
    schedules = NEW.tax.rate_schedules.schedules
    for status, start in limit["bracket_starts_over"].items():
        top = schedules["married_filing_jointly" if status == "qualifying_surviving_spouse" else status][-1]
        assert (top.over, top.rate) == (start, Decimal("0.37")), status
    assert limit["schedule_a_screen_over"] == min(limit["bracket_starts_over"].values())
    # The worksheet prints 5.4%, the statute 2/37: the same to the third decimal.
    share = Decimal(limit["reduction_numerator"]) / limit["reduction_denominator"]
    assert round(share, 3) == Decimal(str(limit["worksheet_rate"]))


def test_the_dates_move_by_one_year():
    age_old = OLD.credits.earned_income_tax_credit["childless_age"]
    age_new = NEW.credits.earned_income_tax_credit["childless_age"]
    for key in ("born_after", "born_before"):
        assert date.fromisoformat(age_new[key]).year == date.fromisoformat(age_old[key]).year + 1
    assert NEW.credits.savers_credit["not_born_after"] == "2009-01-01"


def test_the_additional_child_tax_credit_and_the_dependent_amounts():
    ctc = NEW.credits.child_tax_credit
    assert (ctc["additional_ctc_earned_income_over"], ctc["additional_ctc_social_security_from"]) == (2_500, 5_100)
    dependent, child = NEW.credits.dependent_standard_deduction, NEW.credits.child_unearned_income
    assert (dependent["least"], dependent["added_to_earned_income"]) == (1_350, 450)
    assert child["over"] == 2 * dependent["least"]     # IRC 1(g)(4)(A)(ii): the same amount, twice


def test_two_rules_that_2025_has_no_fact_for():
    """Rev. Proc. 2025-32 sections 4.12 and 4.23; nothing reads them yet."""
    assert NEW.tax.model_extra["educator_expenses"]["limit_per_educator"] == 350
    assert NEW.credits.qualifying_relative["gross_income_less_than"] == 5_300
    for block in (NEW.tax.model_extra["educator_expenses"], NEW.credits.qualifying_relative):
        assert Citation.model_validate(block["citation"]).url.endswith("rp-25-32.pdf")


def test_the_schedule_a_figures_have_the_typed_shape_of_2025():
    old = OLD.tax.schedule_a.model_dump(exclude={"citation", "charitable_citation"})
    assert ScheduleAParams.model_validate(ONLY["schedule_a"]).model_dump(exclude={"citation", "charitable_citation"}) == old


def test_who_may_receive_the_refunded_credits_is_the_final_rule():
    """The older block says "proposed" until the user decides (KG8); this one is what an estimate may promise."""
    old, new = NEW.federal_public_benefit, ONLY["refunded_credits"]
    assert (old.rule_status, new["rule_status"]) == ("proposed", "final")
    assert "2026-26208" in Citation.model_validate(new["citation"]).url
    assert new["affected_credits"] == old.affected_credits
    categories = new["qualified_categories"]           # 1641(b) as before, and 1641(c), which the final rule counts
    assert [c["id"] for c in categories] == [c.id for c in (*old.qualified_categories, *old.statute_also_includes)]
    assert [c["id"] for c in categories if c.get("agency_decides")] == ["battered_alien"]
