"""Jurisdiction knowledge loader — dev plan sections 3, 7 and 10.

Per-year tax math data (rate schedules, Tax Table parameters, standard
deduction, SE tax) lives in knowledge packs under
``knowledge/<jurisdiction>/<year>.yaml`` as DATA with citations, never
hardcoded in engine code (the no-LLM-arithmetic rule, dev plan section 10).
This module loads and validates those packs; :mod:`taxfill_core.calc`
consumes them.

Freshness protocol (dev plan section 7): a missing pack is not a silent
fallback. For any tax year newer than the newest shipped pack the agent must
resolve numbers via the official sources in ``knowledge/sources.yaml``
(irs.gov only), cite them, and author a pack — the loader's error message
says exactly that.

Validation errors are intentionally prescriptive (dev plan section 11):
every failure tells the pack author exactly what to fix.
"""

from __future__ import annotations

import pickle
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from taxfill_core.datadir import DATA_DIR_ENV, display_path, knowledge_dir


_STATE_GOV_US_RE = re.compile(r"\.state\.[a-z]{2}\.us$")


def is_official_gov_host(hostname: str) -> bool:
    """True only for official US government hosts.

    Accepted: ``.gov``, ``.mil``, and the STATE-GOVERNMENT ``.us`` namespace
    (``*.state.<xx>.us``, e.g. revenue.state.mn.us — several state Departments
    of Revenue publish there). Bare second-level ``.us`` hosts are REJECTED:
    .us is an open registry anyone can buy into (evil.us), so it is not a
    government signal by itself.
    """
    h = (hostname or "").lower()
    if h == "gov" or h.endswith(".gov") or h == "mil" or h.endswith(".mil"):
        return True
    return bool(_STATE_GOV_US_RE.search(h))


def validate_gov_url(value: str) -> str:
    """Validate a citation/source URL: http(s) scheme AND an official US gov host.

    Knowledge data and the source registry cite official government documents
    only: federal ``.gov`` (irs.gov, congress.gov, treasury.gov, ...), ``.mil``,
    and the state-government ``.us`` namespace (e.g. revenue.state.mn.us).
    Blogs/commercial sites are never authority. Scheme and host failures raise
    distinct messages.
    """
    if not value.startswith(("https://", "http://")):
        raise ValueError(
            "url must be the full official document URL starting with https:// "
            "(knowledge data is cited to official government sources only)"
        )
    hostname = (urlparse(value).hostname or "").lower()
    if not is_official_gov_host(hostname):
        raise ValueError(
            f"url must point to an official US government host — a federal/.gov site "
            f"(irs.gov, treasury.gov), a .mil site, or a state-government .us host "
            f"(*.state.<xx>.us, e.g. revenue.state.mn.us), got host {hostname!r}. "
            f"Bare .us domains are an open registry and blogs/commercial sites are "
            f"never authority for tax data."
        )
    return value

# The four federal filing statuses every tax block must cover. (A qualifying
# surviving spouse uses the married_filing_jointly column — the alias is
# resolved in calc.py, not stored in packs.)
FilingStatus = Literal[
    "single",
    "married_filing_jointly",
    "married_filing_separately",
    "head_of_household",
]

FILING_STATUSES: tuple[str, ...] = (
    "single",
    "married_filing_jointly",
    "married_filing_separately",
    "head_of_household",
)

_JURISDICTION_RE = re.compile(r"^(federal|states/[a-z]{2})$")


def _repo_knowledge_dir() -> Path:
    """Default pack location: the repo ``knowledge/`` (checkout) or the
    wheel-packaged ``_data/knowledge`` — see :mod:`taxfill_core.datadir`."""
    return knowledge_dir()


def _as_exact_decimal(value: object) -> object:
    """Convert YAML floats to Decimal via str() so 0.22 stays exactly 0.22."""
    if isinstance(value, float):
        return Decimal(str(value))
    return value


class Citation(BaseModel):
    """Pinpoint citation to the official document a data block came from."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(
        description="Document title plus pinpoint (section / table / page / line), e.g. 'Rev. Proc. 2022-38, Section 3.01, Tables 1-4'."
    )
    url: str = Field(description="Official document URL (irs.gov / .gov only; see knowledge/sources.yaml).")

    @field_validator("url")
    @classmethod
    def _url_is_gov(cls, value: str) -> str:
        return validate_gov_url(value)


class RateBracket(BaseModel):
    """One bracket of a section 1(j)(2) rate schedule: over / but_not_over / rate."""

    model_config = ConfigDict(extra="forbid")

    over: int = Field(ge=0, description="Taxable income must exceed this amount (0 for the bottom bracket).")
    but_not_over: int | None = Field(
        default=None,
        description="Upper bound of the bracket (income == bound is still in this bracket); null for the top bracket.",
    )
    rate: Decimal = Field(description="Marginal rate as a decimal fraction, e.g. 0.22.")

    _coerce_rate = field_validator("rate", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_bracket(self) -> "RateBracket":
        if not (Decimal("0") < self.rate < Decimal("1")):
            raise ValueError(
                f"bracket rate must be a fraction strictly between 0 and 1 (e.g. 0.22 for 22%), got {self.rate}"
            )
        if self.but_not_over is not None and self.but_not_over <= self.over:
            raise ValueError(
                f"bracket but_not_over ({self.but_not_over}) must be greater than over ({self.over}) — "
                f"copy the bounds exactly from the published rate table"
            )
        return self


class RateSchedules(BaseModel):
    """Per-filing-status ordered bracket lists, with one citation for the block."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    schedules: dict[FilingStatus, list[RateBracket]]

    @model_validator(mode="after")
    def _check_schedules(self) -> "RateSchedules":
        missing = [s for s in FILING_STATUSES if s not in self.schedules]
        if missing:
            raise ValueError(
                f"rate_schedules.schedules must define all four filing statuses; missing: {', '.join(missing)} — "
                f"add them from the published rate tables (one table per status)"
            )
        for status, brackets in self.schedules.items():
            if not brackets:
                raise ValueError(f"rate_schedules.schedules['{status}'] is empty — add the published brackets")
            if brackets[0].over != 0:
                raise ValueError(
                    f"rate_schedules.schedules['{status}']: the first bracket must start at over=0 "
                    f"('Not over $X' row), got over={brackets[0].over}"
                )
            for i, bracket in enumerate(brackets):
                is_last = i == len(brackets) - 1
                if is_last and bracket.but_not_over is not None:
                    raise ValueError(
                        f"rate_schedules.schedules['{status}']: the last bracket must have but_not_over: null "
                        f"(the published 'Over $X' top row has no upper bound)"
                    )
                if not is_last:
                    if bracket.but_not_over is None:
                        raise ValueError(
                            f"rate_schedules.schedules['{status}']: bracket {i} has but_not_over: null but is not "
                            f"the last bracket — only the top bracket is unbounded"
                        )
                    nxt = brackets[i + 1]
                    if nxt.over != bracket.but_not_over:
                        raise ValueError(
                            f"rate_schedules.schedules['{status}']: bracket {i + 1} must start exactly where "
                            f"bracket {i} ends (over={bracket.but_not_over}), got over={nxt.over} — brackets must "
                            f"be contiguous with no gaps or overlaps"
                        )
        return self


class TaxTableBand(BaseModel):
    """One run of equal-width Tax Table rows, e.g. $50-wide rows from 3,000 to 100,000."""

    model_config = ConfigDict(extra="forbid")

    at_least: int = Field(ge=0, description="Lower bound of the band (inclusive).")
    below: int = Field(description="Upper bound of the band (exclusive).")
    row_width: int = Field(ge=1, description="Width of each row in the band, in whole dollars.")

    @model_validator(mode="after")
    def _check_band(self) -> "TaxTableBand":
        if self.below <= self.at_least:
            raise ValueError(
                f"tax_table band: below ({self.below}) must be greater than at_least ({self.at_least})"
            )
        if (self.below - self.at_least) % self.row_width != 0:
            raise ValueError(
                f"tax_table band [{self.at_least}, {self.below}): span {self.below - self.at_least} is not a "
                f"multiple of row_width {self.row_width} — rows would not tile the band; check the published "
                f"table's row boundaries"
            )
        return self


class TaxTable(BaseModel):
    """Parameters that reproduce the published IRS Tax Table (mandatory below the cutoff)."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    applies_below: int = Field(gt=0, description="The Tax Table is mandatory for taxable income below this amount.")
    rounding: Literal["half_up"] = Field(
        description="Row tax = rate schedule at the row midpoint, rounded to the nearest dollar with 50 cents up."
    )
    row_bands: list[TaxTableBand] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_bands_tile_table(self) -> "TaxTable":
        if self.row_bands[0].at_least != 0:
            raise ValueError(
                f"tax_table.row_bands must start at 0 (the published table's first row is 'at least 0'), "
                f"got at_least={self.row_bands[0].at_least}"
            )
        for i in range(1, len(self.row_bands)):
            prev, cur = self.row_bands[i - 1], self.row_bands[i]
            if cur.at_least != prev.below:
                raise ValueError(
                    f"tax_table.row_bands: band {i} must start exactly where band {i - 1} ends "
                    f"({prev.below}), got at_least={cur.at_least} — bands must tile the table with no gaps"
                )
        if self.row_bands[-1].below != self.applies_below:
            raise ValueError(
                f"tax_table.row_bands must end exactly at applies_below ({self.applies_below}), "
                f"got below={self.row_bands[-1].below} on the last band"
            )
        return self


class TaxComputationWorksheet(BaseModel):
    """The schedule-method region (at/above the Tax Table cutoff)."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    applies_at_or_above: int = Field(gt=0)


class AdditionalAgedOrBlind(BaseModel):
    """Additional standard deduction per 65-or-older / blind condition, per person."""

    model_config = ConfigDict(extra="forbid")

    married: int = Field(gt=0, description="Per condition per person for married statuses (and surviving spouses).")
    unmarried: int = Field(gt=0, description="Per condition for unmarried, not-a-surviving-spouse taxpayers.")


class StandardDeduction(BaseModel):
    """Base standard deduction per filing status plus aged/blind additions."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    amounts: dict[FilingStatus, int]
    additional_aged_or_blind: AdditionalAgedOrBlind

    @model_validator(mode="after")
    def _check_all_statuses(self) -> "StandardDeduction":
        missing = [s for s in FILING_STATUSES if s not in self.amounts]
        if missing:
            raise ValueError(
                f"standard_deduction.amounts must define all four filing statuses; missing: {', '.join(missing)}"
            )
        for status, amount in self.amounts.items():
            if amount <= 0:
                raise ValueError(
                    f"standard_deduction.amounts['{status}'] must be a positive whole-dollar amount, got {amount}"
                )
        return self


class SeTaxParams(BaseModel):
    """Schedule SE parameters (Part I lines 4a-13)."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    net_earnings_factor: Decimal = Field(description="Line 4a factor, 0.9235 (92.35%).")
    ss_rate: Decimal = Field(description="Line 10 social security rate, 0.124 (12.4%).")
    medicare_rate: Decimal = Field(description="Line 11 Medicare rate, 0.029 (2.9%).")
    ss_wage_base: int = Field(gt=0, description="Line 7 maximum earnings subject to social security tax.")
    minimum_net_earnings: int = Field(
        ge=0, description="Line 4c threshold: below this net-earnings amount no SE tax is owed."
    )

    _coerce_decimals = field_validator("net_earnings_factor", "ss_rate", "medicare_rate", mode="before")(
        _as_exact_decimal
    )

    @model_validator(mode="after")
    def _check_fractions(self) -> "SeTaxParams":
        for name in ("net_earnings_factor", "ss_rate", "medicare_rate"):
            value = getattr(self, name)
            if not (Decimal("0") < value < Decimal("1")):
                raise ValueError(
                    f"se_tax.{name} must be a fraction strictly between 0 and 1 (e.g. 0.9235), got {value}"
                )
        return self


# The five threshold keys Forms 8959/8960 use. Qualifying surviving spouse is listed
# EXPLICITLY (not aliased to the MFJ column like the bracket tables) because the two
# forms bucket it differently: Form 8959 groups QSS with single/HoH at $200,000 while
# Form 8960 groups it with MFJ at $250,000 — an alias would silently get one form wrong.
_THRESHOLD_STATUSES: tuple[str, ...] = FILING_STATUSES + ("qualifying_surviving_spouse",)


class _SurtaxParams(BaseModel):
    """Shared shape for the two high-income surtaxes: a flat rate over a status threshold."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    rate: Decimal = Field(description="Flat surtax rate as a fraction, e.g. 0.009 (0.9%) or 0.038 (3.8%).")
    thresholds: dict[str, int] = Field(
        description="Threshold in whole dollars per filing status — all five statuses explicit."
    )

    _coerce_rate = field_validator("rate", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_rate_and_thresholds(self) -> "_SurtaxParams":
        if not (Decimal("0") < self.rate < Decimal("1")):
            raise ValueError(f"rate must be a fraction strictly between 0 and 1 (e.g. 0.009), got {self.rate}")
        missing = [s for s in _THRESHOLD_STATUSES if s not in self.thresholds]
        unknown = [s for s in self.thresholds if s not in _THRESHOLD_STATUSES]
        if missing or unknown:
            raise ValueError(
                f"thresholds must contain exactly the five filing statuses "
                f"{list(_THRESHOLD_STATUSES)} — missing {missing}, unknown {unknown}. "
                f"(qualifying_surviving_spouse is explicit: Form 8959 buckets it at the "
                f"single/$200,000 level, Form 8960 at the MFJ/$250,000 level)"
            )
        bad = {s: v for s, v in self.thresholds.items() if v <= 0}
        if bad:
            raise ValueError(f"thresholds must be positive whole-dollar amounts, got {bad}")
        return self


class AdditionalMedicareTaxParams(_SurtaxParams):
    """Form 8959 parameters: 0.9% Additional Medicare Tax on Medicare wages + SE
    earnings above the filing-status threshold (statutory since 2013, not indexed).

    Phase K P1-09 (calc op ``form_8959``) adds two optional figures, each read off the year's Form 8959 face or
    its instructions: ``regular_medicare_withholding_rate`` is the Part V rate ("Multiply line 20 by 1.45%
    (0.0145). This is your regular Medicare tax withholding on Medicare wages"), and ``single_w2_filing_trigger``
    the instructions' Who Must File amount ("Your Medicare wages and tips on any single Form W-2 (box 5) are
    greater than $200,000"; the same for RRTA compensation in box 14). A year without them still loads; the op
    refuses that year."""

    regular_medicare_withholding_rate: Decimal | None = Field(
        default=None, description="Form 8959 Part V: the regular Medicare tax withholding rate (0.0145)."
    )
    single_w2_filing_trigger: int | None = Field(
        default=None, gt=0,
        description="Who Must File: one Form W-2's box 5 (or RRTA box 14) above this requires Form 8959 ($200,000).",
    )

    _coerce_regular_rate = field_validator("regular_medicare_withholding_rate", mode="before")(_as_exact_decimal)

    @field_validator("regular_medicare_withholding_rate")
    @classmethod
    def _check_regular_rate(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and not (Decimal("0") < value < Decimal("1")):
            raise ValueError(f"regular_medicare_withholding_rate must be a fraction between 0 and 1, got {value}")
        return value


class NiitParams(_SurtaxParams):
    """Form 8960 parameters: 3.8% Net Investment Income Tax on the lesser of net
    investment income or MAGI above the filing-status threshold (statutory, not indexed)."""


class QbiDeductionParams(_SurtaxParams):
    """Form 8995 parameters (Phase K JW2d): ``rate`` is the 20% (0.20) the face multiplies lines 4, 8 and 13 by
    (lines 5, 9 and 14), and ``thresholds`` the taxable income before the QBI deduction AT OR BELOW which Form 8995
    may be used, per filing status ("Use this form if your taxable income, before your qualified business income
    deduction, is at or below ..."). Above it the filer uses Form 8995-A, which calc does not compute. The
    thresholds are indexed every year; all five statuses are explicit (only married filing jointly takes the
    higher figure: "$394,600 if married filing jointly, and $197,300 for all other returns", 2025)."""


class ScheduleAParams(BaseModel):
    """Schedule A (Form 1040) figures the face and its sources print, for calc op ``schedule_a_deductions``
    (Phase K P1-09). The SALT limit itself stays in ``tax.salt_cap`` (the worksheet's data); this block carries
    the rest, each quoted in the year's YAML:

    * ``medical_agi_floor_rate``: line 3, "Multiply line 2 by 7.5% (0.075)".
    * ``charitable_lowest_limit_rate`` (0.20) and ``charitable_cash_limit_rate`` (0.60): Pub 526, Limits on
      Deductions — "If your total contributions for the year are 20% or less of your AGI, you don't need to read
      the rest of this section", and "Your deduction for cash contributions is limited to 60% of your AGI minus
      your deductions for all other contributions". The op computes no Pub 526 Worksheet 2: past these it refuses.
    * ``acquisition_debt_limit`` / ``_mfs`` and ``grandfathered_debt_limit`` / ``_mfs``: the instructions' Limits
      on home mortgage interest ($750,000 / $375,000 after December 15, 2017; $1,000,000 / $500,000 on or
      before). The op computes no Pub 936 worksheet: it asks the filer to confirm the debt is within them.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    charitable_citation: Citation
    medical_agi_floor_rate: Decimal = Field(description="Schedule A line 3: the share of AGI medical costs must pass.")
    charitable_lowest_limit_rate: Decimal = Field(description="Pub 526: total gifts at or below this share of AGI "
                                                              "meet every limit.")
    charitable_cash_limit_rate: Decimal = Field(description="Pub 526: the limit on cash gifts to 60%-limit "
                                                            "organizations, as a share of AGI.")
    form_8283_over: int | None = Field(default=None, gt=0, description="Gifts of property over this need Form 8283.")
    acquisition_debt_limit: int = Field(gt=0)
    acquisition_debt_limit_mfs: int = Field(gt=0)
    grandfathered_debt_limit: int = Field(gt=0)
    grandfathered_debt_limit_mfs: int = Field(gt=0)

    _coerce_rates = field_validator(
        "medical_agi_floor_rate", "charitable_lowest_limit_rate", "charitable_cash_limit_rate", mode="before"
    )(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_rates(self) -> "ScheduleAParams":
        for name in ("medical_agi_floor_rate", "charitable_lowest_limit_rate", "charitable_cash_limit_rate"):
            value = getattr(self, name)
            if not (Decimal("0") < value < Decimal("1")):
                raise ValueError(f"{name} must be a fraction strictly between 0 and 1, got {value}")
        if self.charitable_lowest_limit_rate >= self.charitable_cash_limit_rate:
            raise ValueError("charitable_lowest_limit_rate must be below charitable_cash_limit_rate (20% < 60%)")
        return self


# ── Phase F tax blocks: preferential rates, SS benefits, adjustments, education
#    credits, PTC. Each block is DATA with a citation; the worksheet mechanics the
#    calc ops must reproduce are recorded in the model docstrings. ──────────────


class CapitalGainsBrackets(BaseModel):
    """Maximum capital gains rate breakpoints (IRC section 1(h), indexed under
    section 1(j)(5)): TAXABLE-INCOME ceilings for the 0% and 15% rates on
    adjusted net capital gain / qualified dividends — 20% applies above the 15%
    ceiling. These are the Qualified Dividends and Capital Gain Tax Worksheet
    line 6 / line 13 amounts (ordinary income stacks first). Post-TCJA they are
    indexed separately from the ordinary brackets and are NOT equal to bracket
    boundaries — never derive them from the rate schedules."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    max_zero_rate_amount: dict[str, int] = Field(
        description="Taxable-income ceiling for the 0% rate, per filing status (all five explicit)."
    )
    max_15_percent_rate_amount: dict[str, int] = Field(
        description="Taxable-income ceiling for the 15% rate, per filing status; 20% applies above it."
    )

    @model_validator(mode="after")
    def _check_statuses_and_ordering(self) -> "CapitalGainsBrackets":
        for name, amounts in (
            ("max_zero_rate_amount", self.max_zero_rate_amount),
            ("max_15_percent_rate_amount", self.max_15_percent_rate_amount),
        ):
            missing = [s for s in _THRESHOLD_STATUSES if s not in amounts]
            unknown = [s for s in amounts if s not in _THRESHOLD_STATUSES]
            if missing or unknown:
                raise ValueError(
                    f"capital_gains_brackets.{name} must contain exactly the five filing statuses "
                    f"{list(_THRESHOLD_STATUSES)} — missing {missing}, unknown {unknown}. "
                    f"(qualifying_surviving_spouse is explicit — every Rev. Proc. section 3.03 groups it "
                    f"with joint returns; estates/trusts amounts do not belong in this block)"
                )
            bad = {s: v for s, v in amounts.items() if v <= 0}
            if bad:
                raise ValueError(f"capital_gains_brackets.{name} must be positive whole-dollar amounts, got {bad}")
        misordered = {
            s: (self.max_zero_rate_amount[s], self.max_15_percent_rate_amount[s])
            for s in _THRESHOLD_STATUSES
            if self.max_zero_rate_amount[s] >= self.max_15_percent_rate_amount[s]
        }
        if misordered:
            raise ValueError(
                f"capital_gains_brackets: max_zero_rate_amount must be strictly below max_15_percent_rate_amount "
                f"for every status, violated for {misordered} — copy both ceilings from the Rev. Proc. "
                f"section 3.03 tables"
            )
        return self


class MagiPhaseoutRange(BaseModel):
    """A linear MAGI phase-out: full benefit at or below ``start``, fully
    eliminated at MAGI >= ``end``, reduced pro rata in between."""

    model_config = ConfigDict(extra="forbid")

    start: int = Field(gt=0, description="MAGI at which the phase-out begins (full benefit at or below this).")
    end: int = Field(gt=0, description="MAGI at or above which the benefit is fully eliminated.")

    @model_validator(mode="after")
    def _check_range(self) -> "MagiPhaseoutRange":
        if self.end <= self.start:
            raise ValueError(
                f"phase-out end ({self.end}) must be greater than start ({self.start}) — "
                f"copy both bounds from the published phase-out range"
            )
        return self


# The taxable-Social-Security worksheet buckets MFS by BEHAVIOR, not just status:
# lived-apart-all-year uses the single thresholds (explicit key below); lived with
# the spouse at any time gets $0 for both tiers (mfs_living_with_spouse_base).
_TAXABLE_SS_STATUSES: tuple[str, ...] = (
    "single",
    "married_filing_jointly",
    "head_of_household",
    "qualifying_surviving_spouse",
    "married_filing_separately_lived_apart_all_year",
)


class TaxableSocialSecurityParams(BaseModel):
    """Social Security Benefits Worksheet parameters (Form 1040 line 6b; line 5b
    in 2019). Statutory under IRC section 86(c), never indexed — identical every
    supported year.

    MFS who lived WITH the spouse at any time during the year is a RULE, not a
    threshold column: both tiers are ``mfs_living_with_spouse_base`` ($0), the
    worksheet skips lines 8-15, and taxable benefits =
    min(0.85 x provisional income, 0.85 x benefits). The published worksheet
    prints the second tier as the line-10 gap (adjusted base minus base:
    $9,000, or $12,000 for MFJ); this block stores the explicit IRC 86(c)(2)
    adjusted base amounts — the two forms are arithmetically identical."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    base_amount: dict[str, int] = Field(
        description="First-tier provisional-income threshold (worksheet line 8), per status."
    )
    adjusted_base_amount: dict[str, int] = Field(
        description="Second-tier threshold (IRC 86(c)(2)); the worksheet encodes it as the line-10 gap."
    )
    mfs_living_with_spouse_base: int = Field(
        default=0,
        ge=0,
        description="Both tiers for MFS who lived with the spouse at any time during the year — $0 by rule.",
    )
    inclusion_rate_tier1: Decimal = Field(description="Worksheet line 2 factor, 0.50.")
    inclusion_rate_tier2: Decimal = Field(description="Worksheet lines 15/17 factor, 0.85.")
    max_taxable_share_of_benefits: Decimal = Field(
        description="Taxable benefits never exceed this share of total benefits (line 17 cap), 0.85."
    )

    _coerce_rates = field_validator(
        "inclusion_rate_tier1", "inclusion_rate_tier2", "max_taxable_share_of_benefits", mode="before"
    )(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_amounts_and_rates(self) -> "TaxableSocialSecurityParams":
        for name, amounts in (
            ("base_amount", self.base_amount),
            ("adjusted_base_amount", self.adjusted_base_amount),
        ):
            missing = [s for s in _TAXABLE_SS_STATUSES if s not in amounts]
            unknown = [s for s in amounts if s not in _TAXABLE_SS_STATUSES]
            if missing or unknown:
                raise ValueError(
                    f"taxable_social_security.{name} must contain exactly {list(_TAXABLE_SS_STATUSES)} — "
                    f"missing {missing}, unknown {unknown}. (MFS living WITH the spouse is not a map key: "
                    f"both of its tiers are $0 by rule — mfs_living_with_spouse_base)"
                )
        misordered = {
            s: (self.base_amount[s], self.adjusted_base_amount[s])
            for s in _TAXABLE_SS_STATUSES
            if self.adjusted_base_amount[s] <= self.base_amount[s]
        }
        if misordered:
            raise ValueError(
                f"taxable_social_security: adjusted_base_amount must exceed base_amount for every status "
                f"(IRC 86(c): 34,000 over 25,000; 44,000 over 32,000), violated for {misordered}"
            )
        for name in ("inclusion_rate_tier1", "inclusion_rate_tier2", "max_taxable_share_of_benefits"):
            value = getattr(self, name)
            if not (Decimal("0") < value <= Decimal("1")):
                raise ValueError(
                    f"taxable_social_security.{name} must be a fraction in (0, 1] (0.50 / 0.85), got {value}"
                )
        return self


class EmployeeSocialSecurityParams(BaseModel):
    """Employee social security (OASDI) withholding parameters — the excess-SS /
    tier 1 RRTA credit on Schedule 3 (line 11 in 2019 and 2021-2024; line 10 on
    the 2020 schedule).

    ``max_withholding`` (rate x wage base, exact to the cent) is PER PERSON: on a
    joint return each spouse's withholding is compared to the cap separately,
    never combined. The credit exists only when MULTIPLE employers together
    over-withheld; a single employer's excess must be adjusted by that employer
    (Form 843 if it refuses) and is never claimable on the return."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    rate: Decimal = Field(description="Employee OASDI rate under IRC 3101(a), 0.062 (6.2%).")
    ss_wage_base: int = Field(gt=0, description="Social security wage base limit for the year.")
    max_withholding: Decimal = Field(
        description="Maximum employee withholding for the year, in dollars and cents (rate x wage base)."
    )
    # Employee-side Medicare withholding (Pub 15 section 9) — optional so packs
    # predating the H4 projection work still load; calc.employee_fica fails
    # closed prescriptively when a year lacks them. Medicare has NO wage base;
    # the 0.9% Additional Medicare Tax WITHHOLDING trigger is $200,000 of wages
    # from one employer in the calendar year, with no filing-status qualifier
    # (the status-based thresholds belong to the Form 8959 TAX, a different
    # block — reconciliation happens on the return).
    medicare_rate: Decimal | None = Field(
        default=None, description="Employee Medicare rate (1.45%), no wage base limit."
    )
    additional_medicare_withholding_rate: Decimal | None = Field(
        default=None, description="Additional Medicare Tax withholding rate (0.9%)."
    )
    additional_medicare_withholding_threshold: int | None = Field(
        default=None,
        description="Wages from one employer in a calendar year above which the 0.9% withholding starts ($200,000).",
    )

    _coerce_decimals = field_validator(
        "rate", "max_withholding", "medicare_rate", "additional_medicare_withholding_rate", mode="before"
    )(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_rate_and_cap(self) -> "EmployeeSocialSecurityParams":
        if not (Decimal("0") < self.rate < Decimal("1")):
            raise ValueError(
                f"employee_social_security.rate must be a fraction strictly between 0 and 1 (e.g. 0.062), "
                f"got {self.rate}"
            )
        expected = self.rate * self.ss_wage_base
        if self.max_withholding != expected:
            raise ValueError(
                f"employee_social_security.max_withholding ({self.max_withholding}) must equal "
                f"rate x ss_wage_base ({self.rate} x {self.ss_wage_base} = {expected}) — the published "
                f"per-person cap is exactly that product; fix whichever value was mistranscribed"
            )
        return self


# Statuses that may take the student-loan-interest deduction. MFS is deliberately
# NOT here: the deduction is disallowed entirely for married filing separately.
_SLI_STATUSES: tuple[str, ...] = (
    "single",
    "married_filing_jointly",
    "head_of_household",
    "qualifying_surviving_spouse",
)


class StudentLoanInterestParams(BaseModel):
    """Section 221 student-loan-interest deduction (Schedule 1).

    ``married_filing_separately`` is deliberately ABSENT from ``phaseout``: an
    MFS filer may not take the deduction at all (IRC 221(e)(2)), so the calc op
    treats a status missing from the map as NOT ALLOWED — never as unlimited.
    Reduction = tentative deduction (min(max_deduction, interest paid)) x
    (MAGI - start) / (end - start); the span is $15,000 ($30,000 MFJ) every
    supported year."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    max_deduction: int = Field(
        gt=0, description="Statutory cap (IRC 221(b)(1)), $2,500 — not inflation-indexed."
    )
    phaseout: dict[str, MagiPhaseoutRange]

    @model_validator(mode="after")
    def _check_statuses(self) -> "StudentLoanInterestParams":
        if "married_filing_separately" in self.phaseout:
            raise ValueError(
                "student_loan_interest.phaseout must NOT contain married_filing_separately — the deduction "
                "is disallowed entirely for MFS (IRC 221(e)(2)); a missing status means not-allowed, so "
                "adding a range here would wrongly grant the deduction"
            )
        missing = [s for s in _SLI_STATUSES if s not in self.phaseout]
        unknown = [s for s in self.phaseout if s not in _SLI_STATUSES]
        if missing or unknown:
            raise ValueError(
                f"student_loan_interest.phaseout must contain exactly {list(_SLI_STATUSES)} — "
                f"missing {missing}, unknown {unknown}"
            )
        return self


class MfjOtherPhaseout(BaseModel):
    """Per-status MAGI phase-outs where the source distinguishes only joint
    returns vs everyone else. ``other`` = single / head_of_household /
    qualifying_surviving_spouse; MFS has no key because it is barred from the
    education credits entirely."""

    model_config = ConfigDict(extra="forbid")

    married_filing_jointly: MagiPhaseoutRange
    other: MagiPhaseoutRange


class AotcParams(BaseModel):
    """American opportunity credit: 100% of the first ``first_dollar_cap`` of
    qualified expenses PER STUDENT plus ``second_rate`` of the next
    ``first_dollar_cap``, up to ``per_student_cap``. ``refundable_fraction`` of
    the allowed credit is refundable — unless the Form 8863 line 7 under-age-24
    exception applies, which makes the whole credit nonrefundable."""

    model_config = ConfigDict(extra="forbid")

    per_student_cap: int = Field(gt=0)
    first_dollar_cap: int = Field(gt=0)
    second_rate: Decimal
    refundable_fraction: Decimal
    phaseout: MfjOtherPhaseout

    _coerce_rates = field_validator("second_rate", "refundable_fraction", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_fractions(self) -> "AotcParams":
        for name in ("second_rate", "refundable_fraction"):
            value = getattr(self, name)
            if not (Decimal("0") < value < Decimal("1")):
                raise ValueError(
                    f"education_credits.aotc.{name} must be a fraction strictly between 0 and 1 "
                    f"(0.25 / 0.40), got {value}"
                )
        return self


class LlcParams(BaseModel):
    """Lifetime learning credit: ``rate`` of up to ``per_return_expense_cap`` of
    qualified expenses PER RETURN (regardless of student count); nonrefundable.
    The same student cannot get both the AOTC and the LLC in one year."""

    model_config = ConfigDict(extra="forbid")

    per_return_expense_cap: int = Field(gt=0)
    rate: Decimal
    phaseout: MfjOtherPhaseout

    _coerce_rate = field_validator("rate", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_rate(self) -> "LlcParams":
        if not (Decimal("0") < self.rate < Decimal("1")):
            raise ValueError(
                f"education_credits.llc.rate must be a fraction strictly between 0 and 1 (0.20), got {self.rate}"
            )
        return self


class EducationSsnRequirement(BaseModel):
    """IRC 25A(g)(1) as amended by P.L. 119-21 §70606 (taxable years beginning after December 31, 2025) — JT1e,
    P-024: an education credit needs a valid SSN, issued before the return's due date including extensions."""

    model_config = ConfigDict(extra="forbid")

    statute: str = Field(description="IRC 25A(g)(1)(A) and (C), quoted.")
    effective: str = Field(description="P.L. 119-21 §70606(c), quoted.")
    instructions: str = Field(description="The Form 8863 instructions' reading (valid SSN, due date, joint return), quoted.")
    one_spouse_suffices_on_joint_return: bool = Field(
        description="The instructions: 'only one spouse is required to have a valid SSN'.")
    dependent_student_needs_ssn: bool = Field(
        description="The instructions: a dependent student 'must also have a valid SSN'.")


class EducationCreditsParams(BaseModel):
    """Form 8863 education credits (AOTC + LLC).

    married_filing_separately may claim NEITHER credit in any year — a RULE,
    not a phase-out (the calc op returns zero for MFS regardless of MAGI).
    Phase-out is linear: tentative credit x (end - MAGI) / (end - start)."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    aotc: AotcParams
    llc: LlcParams
    ssn_requirement: EducationSsnRequirement | None = Field(
        default=None, description="JT1e: the 2026-onward SSN rule; a federal pack from 2026 must carry it.")


class PtcApplicablePercentageBand(BaseModel):
    """One row of the Form 8962 Table 2 band table. For integer FPL percentage
    ``p`` with fpl_pct_at_least <= p < fpl_pct_less_than, the applicable figure
    is the linear interpolation from ``initial`` to ``final`` across the band,
    rounded HALF-UP to 4 decimal places (0.07225 -> 0.0723)."""

    model_config = ConfigDict(extra="forbid")

    fpl_pct_at_least: int = Field(ge=0, description="Inclusive lower bound of the band, in integer FPL percent.")
    fpl_pct_less_than: int | None = Field(
        description="Exclusive upper bound; null on an open top ('400 or more') band. With the cliff (2026: 'At "
                    "least 300% but not more than 400%') the top band ends at 401 — above it no band applies."
    )
    initial: Decimal = Field(description="Applicable figure at the bottom of the band, as a DECIMAL (0.02 = 2%).")
    final: Decimal = Field(description="Applicable figure approached at the top of the band, as a DECIMAL.")

    _coerce_figures = field_validator("initial", "final", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_band(self) -> "PtcApplicablePercentageBand":
        if not (Decimal("0") <= self.initial <= self.final < Decimal("1")):
            raise ValueError(
                f"ptc applicable-percentage band [{self.fpl_pct_at_least}, {self.fpl_pct_less_than}): "
                f"initial/final must be DECIMAL fractions with 0 <= initial <= final < 1 (write 2.00% as 0.02, "
                f"8.5% as 0.085 — normalize the Rev. Proc.'s percent-form numbers), got "
                f"initial={self.initial}, final={self.final}"
            )
        if self.fpl_pct_less_than is not None and self.fpl_pct_less_than <= self.fpl_pct_at_least:
            raise ValueError(
                f"ptc applicable-percentage band: fpl_pct_less_than ({self.fpl_pct_less_than}) must exceed "
                f"fpl_pct_at_least ({self.fpl_pct_at_least})"
            )
        return self


class PtcFplTable(BaseModel):
    """Federal poverty line amounts by household size (1-8), plus the increment
    for each person above 8 (Form 8962 Tables 1-1 / 1-2 / 1-3)."""

    model_config = ConfigDict(extra="forbid")

    household_size: dict[int, int]
    per_additional_person: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_sizes(self) -> "PtcFplTable":
        if sorted(self.household_size) != list(range(1, 9)):
            raise ValueError(
                f"ptc federal_poverty_line household_size must have exactly the keys 1-8 (the published "
                f"tables list sizes 1-8, then a per-additional-person increment), got {sorted(self.household_size)}"
            )
        if any(v <= 0 for v in self.household_size.values()):
            raise ValueError("ptc federal_poverty_line amounts must be positive whole-dollar amounts")
        return self


class PtcFederalPovertyLine(BaseModel):
    """FPL guidelines used on Form 8962 line 4. A tax year uses the PRIOR
    calendar year's HHS guidelines (``guidelines_year``): TY2023 uses the 2022
    guidelines, TY2024 the 2023 guidelines. Taxpayers who lived in both AK/HI
    and elsewhere during the year (or spouses in different states) use the
    table with the HIGHER amounts."""

    model_config = ConfigDict(extra="forbid")

    guidelines_year: int = Field(ge=1990, le=2100)
    contiguous_48_and_dc: PtcFplTable
    alaska: PtcFplTable
    hawaii: PtcFplTable


class PtcRepaymentLimitationRow(BaseModel):
    """One Form 8962 Table 5 row, keyed by line 5 (integer FPL%): the row
    applies when line 5 < ``fpl_band_lt``. The last row (fpl_band_lt: null =
    '400 or more') has null caps: NO limitation — the full excess APTC is
    repaid (line 28 is left blank)."""

    model_config = ConfigDict(extra="forbid")

    fpl_band_lt: int | None = Field(description="Exclusive FPL% upper bound of the row; null = 400 or more.")
    single: int | None
    other: int | None = Field(
        description="Every non-single filing status (MFJ, MFS, HoH, QSS) uses this column."
    )

    @model_validator(mode="after")
    def _check_row(self) -> "PtcRepaymentLimitationRow":
        if self.fpl_band_lt is None:
            if self.single is not None or self.other is not None:
                raise ValueError(
                    "ptc repayment_limitation: the 400-or-more row (fpl_band_lt: null) must have null "
                    "single/other — at 400% FPL or more there is NO repayment limitation (full excess "
                    "APTC is repaid)"
                )
        elif self.single is None or self.other is None or self.single <= 0 or self.other <= 0:
            raise ValueError(
                f"ptc repayment_limitation row for FPL% below {self.fpl_band_lt} must carry positive "
                f"dollar caps in both columns, got single={self.single}, other={self.other}"
            )
        return self


class PtcParams(BaseModel):
    """Form 8962 Premium Tax Credit parameters. 2023-2025: the ARPA applicable-percentage
    table as extended by IRA section 12001(a) — open top band, Table 5 repayment caps.
    2026: that regime has EXPIRED — Rev. Proc. 2025-25's table ends at "not more than
    400%" (``no_400_pct_cliff: false``) and the repayment limitation is gone
    (``repayment_limitation: []``). Never extrapolate one year's parameters to another.

    Applicable-figure mechanics the calc op must reproduce exactly (Worksheet 2
    + Table 2): line 5 = household income / FPL x 100 TRUNCATED to an integer
    (drop decimals, never round — 3.997 becomes 399; enter literally 401 when
    over 400%); the figure for the integer is the band's linear interpolation
    rounded HALF-UP to 4 decimals (349 -> 0.0723, 399 -> 0.0848); at or above
    400 the figure stays 0.0850 — there is NO eligibility cliff
    (``no_400_pct_cliff``), but the repayment LIMITATION does vanish at 400%
    (the last ``repayment_limitation`` row). Do not conflate the two."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    applicable_percentage_table: list[PtcApplicablePercentageBand] = Field(min_length=1)
    federal_poverty_line: PtcFederalPovertyLine
    repayment_limitation: list[PtcRepaymentLimitationRow] = Field(
        description="Form 8962 Table 5. EMPTY = no limitation at any FPL: for taxable years beginning after "
                    "December 31, 2025 OBBBA §71305 removes IRC 36B(f)(2)(B) (Rev. Proc. 2025-32 §2.04), and the "
                    "draft 2026 Form 8962 prints lines 28 and 29 'Reserved for future use'.",
    )
    no_400_pct_cliff: bool = Field(
        description="True (2023-2025): the top band is open. False (2026): the top band is bounded and household "
                    "income over 400% of the FPL is not eligible (the draft 2026 Form 8962 line 6: 'Did you enter "
                    "401% on line 5?' — 'Yes. You are not eligible to take the PTC').",
    )

    @model_validator(mode="after")
    def _check_tables(self) -> "PtcParams":
        bands = self.applicable_percentage_table
        if bands[0].fpl_pct_at_least != 0:
            raise ValueError(
                "ptc.applicable_percentage_table must start at fpl_pct_at_least: 0 — the 'less than 150%' "
                "row also covers below-100%-FPL filers who qualify through an exception"
            )
        for i, band in enumerate(bands):
            is_last = i == len(bands) - 1
            if is_last and self.no_400_pct_cliff and band.fpl_pct_less_than is not None:
                raise ValueError(
                    "ptc.applicable_percentage_table: the last band must have fpl_pct_less_than: null "
                    "(the '400 or more' row has no upper bound) while no_400_pct_cliff is true"
                )
            if is_last and not self.no_400_pct_cliff and band.fpl_pct_less_than is None:
                raise ValueError(
                    "ptc.applicable_percentage_table: with the 400% cliff (no_400_pct_cliff: false) the top band is "
                    "bounded — 'At least 300% but not more than 400%' is fpl_pct_less_than: 401 on the integer "
                    "line 5, and above it the filer is not eligible"
                )
            if not is_last:
                if band.fpl_pct_less_than is None:
                    raise ValueError(
                        f"ptc.applicable_percentage_table: band {i} has fpl_pct_less_than: null but is not "
                        f"the last band — only the top band is unbounded"
                    )
                if bands[i + 1].fpl_pct_at_least != band.fpl_pct_less_than:
                    raise ValueError(
                        f"ptc.applicable_percentage_table: band {i + 1} must start exactly where band {i} "
                        f"ends ({band.fpl_pct_less_than}), got {bands[i + 1].fpl_pct_at_least} — bands must "
                        f"be contiguous with no gaps or overlaps"
                    )
        rows = self.repayment_limitation
        if not rows:
            return self   # no limitation at any FPL (2026 onward)
        if rows[-1].fpl_band_lt is not None:
            raise ValueError(
                "ptc.repayment_limitation must end with the unlimited row (fpl_band_lt: null — 400% FPL "
                "or more repays the full excess APTC)"
            )
        bounds = [row.fpl_band_lt for row in rows[:-1]]
        if any(b is None for b in bounds) or bounds != sorted(bounds):
            raise ValueError(
                "ptc.repayment_limitation rows must be in ascending fpl_band_lt order, with null only on "
                "the last row"
            )
        return self


# ── Phase G item G2: Form 2441 child & dependent care credit parameters ──────


class DependentCareExpenseCap(BaseModel):
    """The IRC 21(c) qualified-expense caps by qualifying-person count (Form 2441
    lines 3/27): statutory $3,000 / $6,000 (2021 ARPA: $8,000 / $16,000)."""

    model_config = ConfigDict(extra="forbid")

    one_qualifying_person: int = Field(gt=0)
    two_or_more_qualifying_persons: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_ordering(self) -> "DependentCareExpenseCap":
        if self.two_or_more_qualifying_persons < self.one_qualifying_person:
            raise ValueError(
                f"dependent_care.expense_cap: two_or_more_qualifying_persons "
                f"({self.two_or_more_qualifying_persons}) must be at least one_qualifying_person "
                f"({self.one_qualifying_person}) — copy both caps from the year's Form 2441 lines 3/27"
            )
        return self


class DependentCarePhaseDown(BaseModel):
    """One leg of the Form 2441 line-8 applicable-percentage slide.

    ``from_rate`` is reduced by ``points_per_step`` for each ``per_agi_step``
    dollars — OR FRACTION THEREOF — of AGI above ``starts_above_agi``, never
    below ``to_rate``. The 'or fraction thereof' wording (IRC 21(a)(2) and, for
    2021, 21(g)(4)) means the excess is rounded UP to the next step FIRST, so
    AGI exactly at a published bracket boundary keeps the HIGHER percentage
    (the printed tables' 'Over X — but not over Y' rows encode the same rule:
    AGI of exactly $15,000 is still 35%, exactly $43,000 is still 21%).

    Standard years ship ONE leg (0.35 -> 0.20 above $15,000). 2021 (ARPA)
    ships TWO: 0.50 -> 0.20 above $125,000, then 0.20 -> 0.00 above $400,000 —
    the 0.20 plateau between them and the zero point at AGI over $438,000 both
    FOLLOW from this rule (the .01 bracket is $436,000-$438,000, matching the
    2021 i2441 Phaseout Schedule exactly); they are never stored separately.
    """

    model_config = ConfigDict(extra="forbid")

    starts_above_agi: int = Field(ge=0, description="The slide reduces the rate only for AGI ABOVE this amount.")
    from_rate: Decimal = Field(description="Applicable percentage at or below starts_above_agi, as a decimal (0.35).")
    to_rate: Decimal = Field(description="The floor this leg cannot go below (0.20; the 2021 second leg's 0.00).")
    per_agi_step: int = Field(default=2000, gt=0, description="Dollars of AGI per reduction step ($2,000).")
    points_per_step: Decimal = Field(
        default=Decimal("0.01"), description="Rate reduction per step (1 percentage point = 0.01)."
    )
    applies_to: Literal["all", "joint", "non_joint"] = Field(
        default="all",
        description="JT1b: which returns the leg applies to. 2026's second leg depends on the filing status: IRC "
                    "21(a)(2)(B) reduces the rate 'by 1 percentage point for each $2,000 ($4,000 in the case of a "
                    "joint return) or fraction thereof by which the taxpayer's adjusted gross income for the taxable "
                    "year exceeds $75,000 ($150,000 in the case of a joint return)'.",
    )

    _coerce_rates = field_validator("from_rate", "to_rate", "points_per_step", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_rates(self) -> "DependentCarePhaseDown":
        if not (Decimal("0") <= self.to_rate < self.from_rate < Decimal("1")):
            raise ValueError(
                f"dependent_care phase-down leg: rates must satisfy 0 <= to_rate < from_rate < 1 "
                f"(decimals, e.g. from 0.35 to 0.20), got from_rate={self.from_rate}, to_rate={self.to_rate}"
            )
        if self.points_per_step <= 0:
            raise ValueError(f"dependent_care phase-down leg: points_per_step must be positive, got {self.points_per_step}")
        span_steps = (self.from_rate - self.to_rate) / self.points_per_step
        if span_steps != span_steps.to_integral_value():
            raise ValueError(
                f"dependent_care phase-down leg: (from_rate - to_rate) must be a whole number of "
                f"points_per_step steps (the printed table steps 1 point per $2,000), got "
                f"{self.from_rate} -> {self.to_rate} in {self.points_per_step} steps"
            )
        return self

    def floor_reached_above_agi(self) -> int:
        """The AGI above which this leg has fully phased down to ``to_rate``."""
        steps = int((self.from_rate - self.to_rate) / self.points_per_step)
        return self.starts_above_agi + self.per_agi_step * steps


class DependentCareDeemedIncome(BaseModel):
    """IRC 21(d)(2) deemed monthly earned income for a spouse (or taxpayer) who
    was a full-time student or incapable of self-care: $250 / $500 per month by
    qualifying-person count. Statutory, identical every supported year."""

    model_config = ConfigDict(extra="forbid")

    one_qualifying_person: int = Field(gt=0)
    two_or_more_qualifying_persons: int = Field(gt=0)


class DependentCareBenefitsExclusion(BaseModel):
    """Dependent care benefits exclusion ceilings (Form 2441 line 21): $5,000
    ($2,500 MFS); 2021 ARPA: $10,500 ($5,250 MFS). ``note`` carries year quirks
    (2021: 2020 FSA carryovers add to the max; 2022: 2021 carryovers likewise)."""

    model_config = ConfigDict(extra="forbid")

    exclusion_max: int = Field(gt=0)
    exclusion_max_mfs: int = Field(gt=0)
    note: str | None = None


class DependentCareParams(BaseModel):
    """Form 2441 / IRC 21 child & dependent care credit parameters (Phase G, G2).

    Credit mechanics the calc op reproduces (Form 2441 Part II, with the Part III
    cap reduction): allowed expenses = smallest of (expense cap minus employer
    dependent care benefits, qualified expenses minus those benefits, the
    taxpayer's earned income, and — MFJ — the spouse's earned income); credit =
    the AGI-driven applicable percentage x allowed expenses. The percentage comes
    from ``phase_downs`` (see :class:`DependentCarePhaseDown`); the deemed
    $250/$500 student/disabled-spouse income rule and the MFS treated-as-unmarried
    exception stay TEXT (they are facts-and-judgment rules, not engine math).
    ``refundable_if_us_abode`` is 2021-only (IRC 21(g)(1)) and requires
    ``refundable_condition`` quoting the abode test.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    expense_cap: DependentCareExpenseCap
    phase_downs: list[DependentCarePhaseDown] = Field(min_length=1)
    refundable_if_us_abode: bool = Field(
        default=False,
        description="2021 ARPA only: the credit is refundable when the US-principal-abode test is met.",
    )
    refundable_condition: str | None = Field(
        default=None, description="The abode test wording (required when refundable_if_us_abode is true)."
    )
    earned_income_limitation: str = Field(
        description="The line 4-6 smallest-of rule, as text (credit base limited by each spouse's earned income)."
    )
    deemed_income_per_month: DependentCareDeemedIncome
    student_spouse_rule: str = Field(
        description="The deemed $250/$500-per-month full-time-student / incapable-of-self-care rule, as text."
    )
    married_filing_separately_note: str = Field(
        description="MFS generally-ineligible rule + the three treated-as-unmarried conditions, as text."
    )
    dependent_care_benefits: DependentCareBenefitsExclusion

    def legs_for(self, filing_status: str) -> list["DependentCarePhaseDown"]:
        """The legs one return uses (JT1b): the 'all' legs plus the joint or the non-joint leg."""
        view = "joint" if filing_status == "married_filing_jointly" else "non_joint"
        return [leg for leg in self.phase_downs if leg.applies_to in ("all", view)]

    @model_validator(mode="after")
    def _check_legs_and_refundability(self) -> "DependentCareParams":
        for status in ("married_filing_jointly", "single"):
            self._check_one_slide(self.legs_for(status))
        if self.refundable_if_us_abode and not self.refundable_condition:
            raise ValueError(
                "dependent_care.refundable_if_us_abode: true requires refundable_condition — quote the "
                "IRC 21(g)(1) principal-place-of-abode test (Form 2441 line B) so the caller judgment "
                "carries its authority"
            )
        return self

    @staticmethod
    def _check_one_slide(legs: list["DependentCarePhaseDown"]) -> None:
        if not legs:
            raise ValueError("dependent_care.phase_downs: every return (joint and non-joint) needs at least one leg")
        for i in range(1, len(legs)):
            prev, cur = legs[i - 1], legs[i]
            if cur.from_rate != prev.to_rate:
                raise ValueError(
                    f"dependent_care.phase_downs: leg {i} must start at the rate leg {i - 1} floors to "
                    f"({prev.to_rate}), got from_rate={cur.from_rate} — the slide is one continuous "
                    f"piecewise function (2021: 0.50->0.20 then 0.20->0.00)"
                )
            if cur.starts_above_agi < prev.floor_reached_above_agi():
                raise ValueError(
                    f"dependent_care.phase_downs: leg {i} starts at AGI {cur.starts_above_agi} but leg "
                    f"{i - 1} only reaches its floor above AGI {prev.floor_reached_above_agi()} — legs "
                    f"must not overlap (the 2021 second leg starts at $400,000, well past the first "
                    f"leg's $183,000 floor point)"
                )


# ── OBBBA Schedule 1-A "Additional Deductions" (P.L. 119-21, TY2025-2028) ─────
# Typed models for the tax.obbba_schedule_1a block, shaped to fit the SHIPPED
# YAML exactly (the block was two-pass verified against the published 2025
# Schedule 1-A before any op consumed it — the models adapt to the data, never
# the reverse). Every threshold is keyed married_filing_jointly vs other
# because each statute says "in the case of a JOINT return": a qualifying
# surviving spouse files a NON-joint return and therefore takes the `other`
# column here, even though the rate schedules map QSS to the MFJ column.


class Sched1aAmountByStatus(BaseModel):
    """A dollar figure that doubles on a joint return: {married_filing_jointly, other}."""

    model_config = ConfigDict(extra="forbid")

    married_filing_jointly: int = Field(gt=0)
    other: int = Field(gt=0, description="Every non-joint status, INCLUDING qualifying surviving spouse.")

    def for_status(self, filing_status: str) -> int:
        return self.married_filing_jointly if filing_status == "married_filing_jointly" else self.other

    @model_validator(mode="after")
    def _joint_at_least_other(self) -> "Sched1aAmountByStatus":
        if self.married_filing_jointly < self.other:
            raise ValueError(
                f"obbba_schedule_1a: the joint-return figure ({self.married_filing_jointly}) must be >= "
                f"the other-status figure ({self.other}) — check the transcription against the form"
            )
        return self


class Sched1aStepPhaseout(BaseModel):
    """The tips/overtime/car-loan phase-out shape: $X per whole $1,000 of excess MAGI.

    ``excess_rounding`` is an asymmetry that is a money trap:
    Schedule 1-A lines 11 and 19 round the excess/$1,000 quotient DOWN to the next
    lower whole number, line 28 rounds it UP to the next higher — the direction is
    DATA copied from the form, never a branch in calc.py.
    """

    model_config = ConfigDict(extra="forbid")

    magi_threshold: Sched1aAmountByStatus
    reduction_per_1000_of_excess: int = Field(gt=0)
    excess_rounding: Literal["down", "up"]


class Sched1aRatePhaseout(BaseModel):
    """The senior-deduction phase-out shape: a flat rate times the excess MAGI, per person."""

    model_config = ConfigDict(extra="forbid")

    magi_threshold: Sched1aAmountByStatus
    rate: Decimal = Field(gt=0, le=1, description="Schedule 1-A line 34: 6% (0.06) of MAGI over the threshold.")

    _rate_exact = field_validator("rate", mode="before")(_as_exact_decimal)


class Sched1aTipsParams(BaseModel):
    """Part II — 'No Tax on Tips' (lines 4-13)."""

    model_config = ConfigDict(extra="forbid")

    deduction_cap: int = Field(gt=0)
    cap_is_per_return: bool = Field(
        description="True: the cap applies to COMBINED qualified tips on a joint return (MFJ does not double it)."
    )
    phaseout: Sched1aStepPhaseout
    mfs_allowed: bool = Field(description="False: a married filer must file JOINTLY to claim it (forfeited on MFS).")


class Sched1aOvertimeParams(BaseModel):
    """Part III — 'No Tax on Overtime' (lines 14-21). The deduction covers the FLSA premium HALF only."""

    model_config = ConfigDict(extra="forbid")

    deduction_cap: Sched1aAmountByStatus
    phaseout: Sched1aStepPhaseout
    mfs_allowed: bool = Field(description="False: a married filer must file JOINTLY to claim it (forfeited on MFS).")


class Sched1aCarLoanParams(BaseModel):
    """Part IV — qualified passenger vehicle loan interest (lines 22-30).

    Deliberately carries NO ``mfs_allowed`` field: unlike tips/overtime/senior,
    the statute imposes no joint-filing requirement, so a married-filing-
    separately filer keeps this deduction (at the `other` MAGI threshold).
    """

    model_config = ConfigDict(extra="forbid")

    deduction_cap: int = Field(gt=0)
    phaseout: Sched1aStepPhaseout
    loan_originated_after: str = Field(description="Loans originated after this date qualify (2024-12-31).")
    new_vehicle_only: bool
    us_final_assembly_required: bool
    vin_required_on_return: bool


class Sched1aSeniorParams(BaseModel):
    """Part V — the senior deduction (lines 31-37): $6,000 per qualifying individual."""

    model_config = ConfigDict(extra="forbid")

    amount_per_qualifying_individual: int = Field(gt=0)
    birth_date_requirement: str = Field(description="The form's printed text, e.g. 'born before January 2, 1962'.")
    born_before: date = Field(
        description="JF8: the same rule as a date — IRC 151(d)(5)(C)(ii) 'attained age 65 before the close of the "
                    "taxable year', i.e. January 2 of tax_year - 64 (test-pinned to the pack's year and to "
                    "birth_date_requirement). 1961-01-02 for 2025, 1962-01-02 for 2026."
    )
    phaseout: Sched1aRatePhaseout
    mfs_allowed: bool = Field(description="False: a married filer must file JOINTLY to claim it (forfeited on MFS).")


class ObbbaSchedule1aParams(BaseModel):
    """The ``tax.obbba_schedule_1a`` block: the four OBBBA Schedule 1-A deductions.

    Consumed by :func:`taxfill_core.calc.schedule_1a_deductions`. The Part VI
    total (form_lines sched1a.total) flows to the Form 1040 / 1040-NR line named
    by form_lines f1040.sched_1a / f1040nr.sched_1a, and reduces taxable income
    whether the filer itemizes or takes the standard deduction.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    effective_years: str
    magi_definition: str
    tips: Sched1aTipsParams
    overtime: Sched1aOvertimeParams
    car_loan_interest: Sched1aCarLoanParams
    senior_deduction: Sched1aSeniorParams


class CharitableNonitemizerParams(BaseModel):
    """IRC 170(p) — the deduction for an individual who does not itemize (P.L. 119-21 §70424, JF9)."""

    model_config = ConfigDict(extra="forbid")

    cap: Sched1aAmountByStatus = Field(description="'not in excess of $1,000 ($2,000 in the case of a joint return)'.")
    cash_only: bool = Field(description="Only 'contributions made in cash during such taxable year' count.")
    eligible_teos_codes: list[str] = Field(
        description="TEOS deductibility codes of 170(b)(1)(A) organizations 170(p) does not exclude: the '50% (60% "
                    "for cash contributions)' rows other than the supporting organizations.",
    )
    excluded_teos_codes: list[str] = Field(
        description="170(p)(1): an organization described in section 509(a)(3) — TEOS SO, SONFI and SOUNK.",
    )
    excludes_donor_advised_funds: bool = Field(description="170(p)(2): a gift to a donor advised fund never counts.")


class CharitableInsubstantialBenefitParams(BaseModel):
    """Rev. Proc. 2025-32 §4.33(2): the Rev. Proc. 90-12 $5 / $25 / $50 guidelines, as adjusted for 2026."""

    model_config = ConfigDict(extra="forbid")

    token_item_cost_max: Decimal = Field(description="The $5 guideline: a token item's cost ($13.90 for 2026).")
    token_item_minimum_payment: Decimal = Field(description="The $25 guideline: the payment a token item needs ($69.50).")
    two_percent_rate: Decimal = Field(description="Benefits worth not more than 2% of the payment ...")
    two_percent_dollar_cap: Decimal = Field(description="... or the $50 guideline, whichever is less ($139).")

    _exact = field_validator(
        "token_item_cost_max", "token_item_minimum_payment", "two_percent_rate", "two_percent_dollar_cap", mode="before"
    )(_as_exact_decimal)


class CharitableContributionsParams(BaseModel):
    """The ``charitable_contributions`` block (JF9): the 2026 charitable rules calc op charitable_deduction reads.

    Top-level on purpose (the contribution_limits precedent): the sources-coverage meta-test walks top-level keys.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    effective: str
    nonitemizer: CharitableNonitemizerParams
    itemizer_floor_rate: Decimal = Field(
        description="170(b)(1)(I): a gift is 'allowed only to the extent that the aggregate of such contributions "
                    "exceeds 0.5 percent of the taxpayer's contribution base'.",
    )
    insubstantial_benefit: CharitableInsubstantialBenefitParams
    membership_disregard_max_annual_payment: int = Field(
        gt=0, description="Pub 526: membership benefits 'in return for an annual payment of $75 or less'.",
    )
    quid_pro_quo_statement_over: int = Field(
        gt=0, description="IRC 6115(a): the donee's written statement for 'a quid pro quo contribution in excess of $75'.",
    )
    written_acknowledgment_at: int = Field(
        gt=0, description="IRC 170(f)(8)(A): 'any contribution of $250 or more' needs a contemporaneous written "
                          "acknowledgment.",
    )

    _exact_floor = field_validator("itemizer_floor_rate", mode="before")(_as_exact_decimal)


class QualifiedAlienCategory(BaseModel):
    """One 8 U.S.C. 1641 category (JT1c): its paragraph and the statute's words."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="The profile's identity.qualified_alien_status value for this category.")
    cite: str = Field(description="The paragraph, e.g. '8 U.S.C. 1641(b)(1)'.")
    text: str = Field(description="The statute's words, quoted.")


class FederalPublicBenefitParams(BaseModel):
    """The ``federal_public_benefit`` block (JT1c, P-023): Schedule 3-A (2026) and the PRWORA rule behind it.

    The refunded portion of four refundable credits is a "Federal public benefit" (8 U.S.C. 1611(c)) that an alien
    who is not a qualified alien (8 U.S.C. 1641) may not receive. Top-level for the sources-coverage meta-test. The
    rule is FINAL (T.D. 10064) and the estimator takes the forfeiture off the point (ledger slot
    ``public_benefit_held_back``), which is why ``rule_status`` admits only 'final': a year whose rule is a proposal
    again needs an estimator that keeps it out of the point first.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    rule_status: Literal["final"]
    applicability: str = Field(description="When the rule applies: a sentence the estimate prints, with the rule's words.")
    affected_credits: list[Literal["eitc", "actc_refundable", "aotc_refundable", "adoption_refundable"]] = Field(
        min_length=1,
        description="The credits whose refunded portion is the benefit, by the estimator's ledger slot names "
                    "(adoption_refundable has no slot: the estimator does not model the adoption credit).",
    )
    refunded_portion: str = Field(description="How the refunded portion is measured, quoted.")
    form_flow: str = Field(description="The schedule's own lines, quoted.")
    qualified_alien_definition: str = Field(description="The rule's definition, quoted.")
    joint_return_rule: str = Field(description="One qualifying spouse on a joint return, quoted.")
    status_date_rule: str = Field(description="The date status is judged on, quoted.")
    qualified_categories: list[QualifiedAlienCategory] = Field(
        min_length=1, description="8 U.S.C. 1641(b)(1)-(8).")
    statute_also_includes: list[QualifiedAlienCategory] = Field(
        default_factory=list,
        description="8 U.S.C. 1641(c): 'For purposes of this chapter, the term \"qualified alien\" includes' these "
                    "— the final definition cites all of 1641, so they count; a battered alien only if the IRS "
                    "finds the connection 1641(c) asks for.",
    )

    @model_validator(mode="after")
    def _ids_unique(self) -> "FederalPublicBenefitParams":
        ids = [c.id for c in (*self.qualified_categories, *self.statute_also_includes)]
        if len(ids) != len(set(ids)):
            raise ValueError(f"federal_public_benefit category ids must be unique, got {ids}")
        return self


class WithholdingRow(BaseModel):
    """One row of a Pub 15-T Annual Percentage Method table: at least A, less than B -> C plus D% of the excess over E."""

    model_config = ConfigDict(extra="forbid")

    at_least: int = Field(ge=0, description="Column A.")
    below: int | None = Field(description="Column B; None on the open top row.")
    tentative: Decimal = Field(description="Column C, the tentative amount to withhold (exact cents).")
    rate: Decimal = Field(description="Column D as a decimal fraction (0.12 = 12%).")
    over: int = Field(ge=0, description="Column E, the amount the Adjusted Annual Wage exceeds.")

    _exact = field_validator("tentative", "rate", mode="before")(_as_exact_decimal)


class WithholdingTables(BaseModel):
    """One Pub 15-T table set: a status's rows (single_or_mfs is ONE table for both)."""

    model_config = ConfigDict(extra="forbid")

    married_filing_jointly: list[WithholdingRow] = Field(min_length=2)
    single_or_mfs: list[WithholdingRow] = Field(min_length=2)
    head_of_household: list[WithholdingRow] = Field(min_length=2)

    @model_validator(mode="after")
    def _contiguous(self) -> "WithholdingTables":
        for name in ("married_filing_jointly", "single_or_mfs", "head_of_household"):
            rows = getattr(self, name)
            if rows[0].at_least != 0 or rows[-1].below is not None:
                raise ValueError(f"withholding table {name} must start at $0 and end with an open row")
            for a, b in zip(rows, rows[1:]):
                if a.below != b.at_least or a.over != a.at_least:
                    raise ValueError(f"withholding table {name}: row {a.at_least} must end where {b.at_least} begins "
                                     f"(column B = the next column A) and take the excess over its own column A")
        return self


class PayrollWithholdingParams(BaseModel):
    """The ``payroll_withholding`` block (JP1b): Pub 15-T's percentage method for automated payroll (Worksheet 1A),
    transcribed — the tables are data, never computed from the rate schedules (the test derives them as a check).
    Top-level for the sources-coverage meta-test."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    worksheet_1a_line_1g: dict[Literal["married_filing_jointly", "other"], int] = Field(
        description="Line 1g, when the Step 2 box is NOT checked: '$12,900 if the taxpayer is married filing jointly or "
                    "$8,600 otherwise' (2026); 0 when it is checked.")
    allowance_value: int = Field(gt=0, description="Line 1k: each allowance on a 2019 or earlier Form W-4.")
    pay_periods: dict[str, int] = Field(description="Worksheet 1A Table 3: pay periods per year.")
    standard: WithholdingTables = Field(
        description="STANDARD Withholding Rate Schedules — a 2019-or-earlier W-4, or a 2020+ W-4 without the Step 2 box.")
    step2_checkbox: WithholdingTables = Field(
        description="Form W-4, Step 2, Checkbox, Withholding Rate Schedules — a 2020+ W-4 with the Step 2 box checked.")
    nonresident_alien_addon: dict[Literal["w4_2020_or_later", "pre_2020"], dict[str, Decimal]] = Field(
        description="Tables 1 and 2 of 'Withholding Adjustment for Nonresident Alien Employees': added to wages per "
                    "payroll period for the withholding computation only.")
    rounding: str = Field(description="The rounding rule, quoted.")


class PenaltyRatePeriod(BaseModel):
    """One rate period of the Form 2210 penalty worksheet: the IRC 6621 underpayment rate from start to end."""

    model_config = ConfigDict(extra="forbid")

    start: date = Field(description="First day priced at this rate.")
    end: date = Field(description="Last day priced at this rate (inclusive).")
    rate: Decimal | None = Field(
        description="The IRC 6621(a)(2) underpayment rate as a decimal (0.07). None: the Secretary has not announced "
                    "it yet — a computation that reaches this period FAILS CLOSED, never borrows a neighbour.")
    source: str = Field(description="Where the rate is printed (the worksheet, a revenue ruling, the IRS rate page).")

    _exact = field_validator("rate", mode="before")(_as_exact_decimal)


class ScheduleAiParams(BaseModel):
    """Form 2210 Schedule AI's printed constants for one year (JP5b), read off that year's face."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    source_status: Literal["final", "draft"] = Field(description="draft: read off the early-release draft face.")
    period_ends: list[date] = Field(min_length=4, max_length=4, description="The column headings' period ends.")
    annualization: list[Decimal] = Field(min_length=4, max_length=4, description="Lines 2 and 5: 4, 2.4, 1.5, 1.")
    applicable_percentages: list[Decimal] = Field(min_length=4, max_length=4, description="Line 20: 22.5% ... 90%.")
    se_ss_limits: list[int] = Field(min_length=4, max_length=4, description="Line 29: the prorated wage base.")
    se_factors_ss: list[Decimal] = Field(min_length=4, max_length=4, description="Line 32.")
    se_factors_medicare: list[Decimal] = Field(min_length=4, max_length=4, description="Line 34.")
    additional_deductions: Literal["line_9b", "line_14_adjustment"] = Field(
        description="Where the Schedule 1-A deductions enter: 2026 prints line 9b 'Additional deductions'; the 2025 "
                    "instructions for line 14 say 'You may adjust your 2025 taxable income here'.")

    _exact = field_validator("annualization", "applicable_percentages", "se_factors_ss", "se_factors_medicare",
                             mode="before")(lambda v: [_as_exact_decimal(x) for x in v] if isinstance(v, list) else v)


class EstimatedTaxPenaltyParams(BaseModel):
    """The IRC 6654 underpayment penalty's calendar for one taxable year (JP5a): the four installment due dates,
    the end of the period of underpayment and the rate periods (Form 2210 Part III Section B's worksheet)."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    installment_due_dates: list[date] = Field(
        min_length=4, max_length=4,
        description="IRC 6654(c)(2): April 15, June 15, September 15 and January 15 of the following year, as the "
                    "Form 2210 worksheet columns (a)-(d) print them.")
    period_end: date = Field(
        description="IRC 6654(b)(2)(A): 'the 15th day of the 4th month following the close of the taxable year'.")
    day_count: int = Field(gt=0, description="The worksheet's divisor ('Number of days ... / 365').")
    rate_periods: list[PenaltyRatePeriod] = Field(min_length=1)
    schedule_ai: ScheduleAiParams | None = Field(default=None, description="JP5b: Schedule AI's constants.")

    @model_validator(mode="after")
    def _periods_tile_the_window(self) -> "EstimatedTaxPenaltyParams":
        from datetime import timedelta  # noqa: PLC0415

        dues = self.installment_due_dates
        if dues != sorted(dues):
            raise ValueError("estimated_tax_penalty: installment_due_dates must be in order")
        periods = self.rate_periods
        if periods[0].start != dues[0] + timedelta(days=1) or periods[-1].end != self.period_end:
            raise ValueError("estimated_tax_penalty: rate_periods must run from the day after the first due date "
                             "to period_end")
        for a, b in zip(periods, periods[1:]):
            if b.start != a.end + timedelta(days=1):
                raise ValueError(f"estimated_tax_penalty: rate period {a.end} -> {b.start} leaves a gap or overlaps")
        return self


class EstimatedTaxSafeHarborParams(BaseModel):
    """IRC 6654(d) required-annual-payment parameters (Form 1040-ES, 'General Rule').

    The safe harbor is the smaller of the current-year prong (90% of the tax to
    be shown on this year's return) and the prior-year prong (100% of the prior
    year's tax — 110% when the PRIOR year's AGI exceeded the threshold, tested
    against the CURRENT year's filing status for the MFS variant). The
    prior-year prong exists only when the prior return covered all 12 months —
    caller judgment, quoted in the op's work. Farmers/fishermen substitute
    66 2/3% for the 90% prong and are exempt from the 110% rule — disclosed as
    text, never computed.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    current_year_pct: Decimal = Field(description="The 90% current-year prong (General Rule item 2a).")
    prior_year_pct: Decimal = Field(description="The 100% prior-year prong (General Rule item 2b).")
    high_income_prior_year_pct: Decimal = Field(description="110% — replaces 100% for higher-income filers.")
    high_income_agi_threshold: int = Field(gt=0, description="PRIOR-year AGI above which 110% applies ($150,000).")
    high_income_agi_threshold_mfs: int = Field(
        gt=0, description="The threshold when the CURRENT year's status is married filing separately ($75,000)."
    )
    underpayment_de_minimis: int = Field(
        gt=0,
        description="No estimated tax is due when the expected balance after withholding is under this ($1,000).",
    )
    farmers_fishermen_note: str = Field(
        description="The 66 2/3% substitution rule, quoted — it replaces the 90% prong ONLY and disables the 110% rule."
    )

    _coerce_decimals = field_validator(
        "current_year_pct", "prior_year_pct", "high_income_prior_year_pct", mode="before"
    )(_as_exact_decimal)

    @model_validator(mode="after")
    def _sane(self) -> "EstimatedTaxSafeHarborParams":
        if not (Decimal(0) < self.current_year_pct <= self.prior_year_pct <= self.high_income_prior_year_pct):
            raise ValueError(
                "estimated_tax_safe_harbor: expected current_year_pct <= prior_year_pct <= "
                "high_income_prior_year_pct (0.90 <= 1.00 <= 1.10) — check the transcription"
            )
        if self.high_income_agi_threshold_mfs > self.high_income_agi_threshold:
            raise ValueError(
                "estimated_tax_safe_harbor: the MFS threshold must not exceed the general threshold "
                "($75,000 vs $150,000) — check the transcription"
            )
        return self


class FlatRateCondition(BaseModel):
    """One Treas. Reg. 31.3402(g)-1(a)(7)(i) precondition for OPTIONAL flat-rate withholding, verbatim."""

    model_config = ConfigDict(extra="forbid")

    paragraph: str = Field(description="The pinpoint, e.g. '31.3402(g)-1(a)(7)(i)(B)'.")
    quote: str = Field(description="The regulation's own words for the condition, transcribed verbatim.")

    @field_validator("paragraph")
    @classmethod
    def _is_a_7_i_paragraph(cls, value: str) -> str:
        if not value.startswith("31.3402(g)-1(a)(7)(i)("):
            raise ValueError(
                f"flat_rate_conditions paragraph {value!r} must pinpoint a Treas. Reg. "
                f"31.3402(g)-1(a)(7)(i) condition, e.g. '31.3402(g)-1(a)(7)(i)(B)' — the flat rate's "
                f"preconditions live there and nowhere else"
            )
        return value

    @field_validator("quote")
    @classmethod
    def _quote_nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("flat_rate_conditions quote must not be empty — transcribe the regulation's words")
        return value


class SupplementalWithholdingParams(BaseModel):
    """Pub 15 section 7 / Treas. Reg. 31.3402(g)-1: withholding on supplemental wages (bonuses).

    The N-12 trap has TWO halves (P-017). The flat rate is OPTIONAL and
    CONDITIONAL: an employer "may" use it only when every Treas. Reg.
    31.3402(g)-1(a)(7)(i) condition holds — the bonus is not paid concurrently
    with regular wages or is separately stated on the payroll records, and
    income tax was withheld from the employee's regular wages in the calendar
    year of the payment or the one before. Otherwise (a)(6)(i) REQUIRES the
    aggregate procedure (Pub 15 section 7: "use method 1b"), which withholds on
    bonus + regular wages as one payment under the employee's Form W-4. Only
    the excess of a year's supplemental wages over $1,000,000 is withheld at
    the mandatory rate, whatever the W-4 says ((a)(2)). When the flat rate IS
    used, a filer whose marginal rate is above it under-withholds on every
    bonus and the gap surfaces as an April balance due. The conditions are
    REQUIRED fields: a pack cannot ship the flat rate without them, so no use
    site can quote the rate without its preconditions.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    flat_rate: Decimal = Field(description="The optional flat rate on separately-identified supplemental wages (22%).")
    high_rate: Decimal = Field(
        description="The MANDATORY rate on supplemental wages over the threshold (37%), applied without regard to Form W-4."
    )
    high_threshold: int = Field(gt=0, description="Supplemental wages to one employee in the year ($1,000,000).")
    flat_rate_optional: Literal[True] = Field(
        description="The flat rate is the employer's OPTION (31.3402(g)-1(a)(7)(i): 'The employer may'), never a rule."
    )
    flat_rate_conditions: list[FlatRateCondition] = Field(
        min_length=1,
        description="The (a)(7)(i) preconditions the use sites quote, verbatim; the flat rate is unavailable unless all hold.",
    )
    conditions_citation: Citation = Field(
        description="Where the conditions, the aggregate fallback and the mandatory rate are written (eCFR 31.3402(g)-1)."
    )
    method_if_conditions_fail: Literal["aggregate"] = Field(
        description="(a)(6)(i): the aggregate procedure is REQUIRED when (a)(7) may not be used."
    )
    aggregate_rule: str = Field(
        description="The (a)(6)(i) sentence that makes the aggregate procedure mandatory, verbatim."
    )
    employer_fallback: str = Field(
        description="Pub 15 section 7's own statement of the fallback to the employer ('use method 1b'), verbatim."
    )
    mandatory_rate_rule: str = Field(
        description="The (a)(2) mandatory-flat-rate sentence for the excess over $1,000,000, verbatim."
    )

    _coerce_decimals = field_validator("flat_rate", "high_rate", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _conditions_cover_b_and_c(self) -> "SupplementalWithholdingParams":
        paragraphs = {c.paragraph for c in self.flat_rate_conditions}
        required = {"31.3402(g)-1(a)(7)(i)(B)", "31.3402(g)-1(a)(7)(i)(C)"}
        missing = sorted(required - paragraphs)
        if missing:
            raise ValueError(
                f"supplemental_withholding.flat_rate_conditions is missing {missing} — both the "
                f"separately-stated condition (B) and the regular-wage-withholding condition (C) must be "
                f"quoted, or a use site will state the flat rate without its precondition (P-017)"
            )
        return self


# ── Tax-advantaged account contribution limits (Phase H, H8) ─────────────────
# The insight the block exists to carry is the SCOPING, not the amounts: the
# typical planning question is "is the 401(k) limit one per person?", and
# the interesting answer is that the four big limits are scoped
# four different ways. Scope is a closed Literal per bucket — machine-readable,
# never prose. The block is TOP-LEVEL (not under `tax`) deliberately: nested
# blocks evade the sources-coverage meta-test, and this one must not.

ContributionScope = Literal[
    "per_person_all_employers",   # 402(g): traditional + Roth deferrals share ONE limit across every job
    "per_employer_plan",          # 415(c): each unrelated employer's plan has its own — the mega-backdoor door
    "per_person_all_accounts",    # IRA: traditional + Roth share one limit
    "per_coverage_tier",          # HSA: the limit follows the HDHP tier — two self-only people can beat one family
    "per_employee_per_employer",  # 125(i) health FSA
    "per_month",                  # 132(f) commuter benefits
]


class MagiRange(BaseModel):
    """One MAGI phase-out range: full benefit at/below start, none at/above end."""

    model_config = ConfigDict(extra="forbid")

    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> "MagiRange":
        if self.end <= self.start:
            raise ValueError(f"phase-out range must have end > start, got {self.start}..{self.end}")
        return self


class RothIraPhaseouts(BaseModel):
    """Roth IRA MAGI phase-out ranges by filing status (the eligibility guard's data)."""

    model_config = ConfigDict(extra="forbid")

    single_hoh: MagiRange
    married_filing_jointly: MagiRange = Field(description="Also qualifying surviving spouse.")
    married_filing_separately: MagiRange = Field(
        description="$0-$10,000, STATUTORY and never indexed — an MFS filer who lived with their spouse "
        "is phased out almost immediately (lived-apart-all-year MFS uses the single range instead)."
    )


class DeductibleIraPhaseouts(BaseModel):
    """Traditional-IRA DEDUCTION phase-outs when covered by an employer plan."""

    model_config = ConfigDict(extra="forbid")

    single_hoh: MagiRange
    married_filing_jointly_covered: MagiRange = Field(description="The CONTRIBUTOR is the covered spouse.")
    married_filing_jointly_spouse_covered: MagiRange = Field(
        description="The contributor is NOT covered but their spouse is — a much higher range."
    )
    married_filing_separately: MagiRange


class IraWorksheetRules(BaseModel):
    """The Pub 590-A reduced-limit worksheet mechanics (round-up + minimum)."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    round_up_to: int = Field(gt=0, description="Round the reduced limit UP to the nearest multiple ($10).")
    minimum_if_partial: int = Field(
        gt=0, description="If the reduced limit is above $0 but below this, use this instead ($200)."
    )


class ElectiveDeferral402g(BaseModel):
    """IRC 402(g): the employee elective-deferral limit."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    limit: int = Field(gt=0)
    catch_up_50: int | None = Field(default=None, description="Age-50 catch-up, where published.")
    catch_up_60_63: int | None = Field(default=None, description="SECURE 2.0 age-60-63 higher catch-up, where published.")
    roth_catch_up_wage_threshold: int | None = Field(
        default=None,
        description="IRC 414(v)(7)(A) as indexed: prior-year FICA wages from the plan's employer above this make "
        "the year's catch-ups Roth-only (JP2); None where the pack does not carry it.",
    )
    scope: Literal["per_person_all_employers"] = "per_person_all_employers"
    shared_by_roth: bool = Field(
        default=True, description="Traditional AND Roth deferrals share this one limit — a split changes AGI, never the cap."
    )
    payroll_fica_exempt: bool = Field(
        default=False, description="False: a 401(k) dollar still pays FICA — unlike cafeteria-plan HSA/FSA/commuter dollars."
    )


class AnnualAdditions415c(BaseModel):
    """IRC 415(c): the per-plan annual-additions limit (employee + employer + after-tax)."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    limit: int = Field(gt=0)
    scope: Literal["per_employer_plan"] = "per_employer_plan"


class IraLimits(BaseModel):
    """IRA contribution limit + both MAGI phase-out families + the excess excise."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    limit: int = Field(gt=0)
    catch_up_50: int | None = None
    scope: Literal["per_person_all_accounts"] = "per_person_all_accounts"
    roth_magi_phaseout: RothIraPhaseouts
    deduction_magi_phaseout_active: DeductibleIraPhaseouts
    worksheet: IraWorksheetRules
    excess_excise_rate: Decimal = Field(
        description="IRC 4973: 6% of the excess, charged again EVERY year until withdrawn/absorbed."
    )
    eligibility_tested_at: str = Field(
        description="When eligibility is measured — year-end status/MAGI, contributions allowed to the filing deadline."
    )

    _rate_exact = field_validator("excess_excise_rate", mode="before")(_as_exact_decimal)


class HsaLimits(BaseModel):
    """IRC 223: HSA limits — scoped by COVERAGE TIER, not by household."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    self_only: int = Field(gt=0)
    family: int = Field(gt=0)
    catch_up_55: int | None = Field(default=None, description="Age-55 catch-up (statutory $1,000, IRC 223(b)(3)).")
    scope: Literal["per_coverage_tier"] = "per_coverage_tier"
    payroll_fica_exempt: bool = Field(
        default=True, description="True when contributed through a cafeteria plan — the dollar also avoids FICA."
    )


class HealthFsa125i(BaseModel):
    """IRC 125(i): the health-FSA salary-reduction cap."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    limit: int = Field(gt=0)
    carryover: int | None = Field(default=None, description="The maximum unused-amount carryover, where published.")
    scope: Literal["per_employee_per_employer"] = "per_employee_per_employer"
    payroll_fica_exempt: bool = True


class Commuter132f(BaseModel):
    """IRC 132(f): qualified transportation fringe — monthly, transit and parking separately."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    transit_monthly: int = Field(gt=0)
    parking_monthly: int = Field(gt=0)
    scope: Literal["per_month"] = "per_month"
    payroll_fica_exempt: bool = True


# ── Foreign-account / foreign-asset reporting (Phase I4) ──────────────────────
# The two duties are SEPARATE filings with different thresholds, different
# filing addresses, different measuring periods and different asset scopes, and
# neither substitutes for the other. Modelled as one block because the question
# a filer actually asks ("I have an account back home — do I have to tell
# anyone?") spans both, and answering only half of it is how the penalty lands.


class ForeignAssetThreshold(BaseModel):
    """One Form 8938 bucket: the year-end test and the any-time-during-the-year test.

    Treas. Reg. 1.6038D-2(a) joins them with "or", so EITHER one triggers the
    filing. The any-time figure is always the larger; a filer who empties the
    account before the last day of the year still files.
    """

    model_config = ConfigDict(extra="forbid")

    year_end: int = Field(gt=0, description="Aggregate value on the LAST DAY of the taxable year that the filer must exceed.")
    any_time: int = Field(gt=0, description="Maximum aggregate value AT ANY TIME during the taxable year that the filer must exceed.")

    @model_validator(mode="after")
    def _any_time_is_not_lower(self) -> "ForeignAssetThreshold":
        if self.any_time < self.year_end:
            raise ValueError(
                f"any_time ({self.any_time}) must be at least year_end ({self.year_end}) — every "
                f"Treas. Reg. 1.6038D-2(a) bucket sets the any-time-during-the-year figure at 1.5x "
                f"the last-day figure, and inverting them would make the year-end test unreachable"
            )
        return self


class Form8938Thresholds(BaseModel):
    """Form 8938 reporting thresholds by residence and filing status.

    Only married-filing-jointly is a distinct bucket in the regulation
    (paragraphs (a)(2) and (a)(4) are the only joint-return paragraphs); every
    other status falls in the (a)(1)/(a)(3) general rule and is spelled out
    explicitly in the pack so no caller has to derive it.
    """

    model_config = ConfigDict(extra="forbid")

    in_us: dict[str, ForeignAssetThreshold]
    abroad: dict[str, ForeignAssetThreshold]
    specified_domestic_entity: ForeignAssetThreshold

    @model_validator(mode="after")
    def _cover_every_status(self) -> "Form8938Thresholds":
        needed = set(FILING_STATUSES) | {"qualifying_surviving_spouse"}
        for where in ("in_us", "abroad"):
            have = set(getattr(self, where))
            missing = sorted(needed - have)
            if missing:
                raise ValueError(
                    f"foreign_account_reporting.form_8938.thresholds.{where} must cover every filing "
                    f"status — missing {missing}. Single/MFS/HoH/QSS all take the Treas. Reg. "
                    f"1.6038D-2(a)(1) (or (a)(3) abroad) general-rule amounts; only MFJ differs"
                )
            extra = sorted(have - needed)
            if extra:
                raise ValueError(
                    f"foreign_account_reporting.form_8938.thresholds.{where} has unknown status "
                    f"key(s) {extra} — use the four federal statuses plus qualifying_surviving_spouse"
                )
        return self


class Form8938Penalties(BaseModel):
    """IRC 6038D(d)/(g) and 6662(j) exposure for a missing or wrong Form 8938."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    failure_to_file: int = Field(gt=0)
    continuing_failure_per_30_days: int = Field(gt=0)
    continuing_failure_grace_days_after_notice: int = Field(gt=0)
    continuing_failure_additional_cap: int = Field(gt=0)
    maximum_per_year: int = Field(gt=0)
    accuracy_related_rate_undisclosed_foreign_asset: Decimal = Field(gt=0, le=1)
    fraud_rate: Decimal = Field(gt=0, le=1)
    reasonable_cause_exception: bool
    statute_of_limitations_note: str

    @model_validator(mode="after")
    def _maximum_reconciles(self) -> "Form8938Penalties":
        expected = self.failure_to_file + self.continuing_failure_additional_cap
        if self.maximum_per_year != expected:
            raise ValueError(
                f"maximum_per_year ({self.maximum_per_year}) must equal failure_to_file + "
                f"continuing_failure_additional_cap ({expected}) — IRC 6038D(d)(2) caps the "
                f"CONTINUING penalty at $50,000 'in addition to the penalties under paragraph (1)'"
            )
        return self


class FbarPenalties(BaseModel):
    """31 U.S.C. 5321(a)(5) exposure, with the 31 CFR 1010.821 inflation adjustment.

    Two things here are easy to get wrong and are therefore typed:
    the adjusted maxima track the ASSESSMENT date, not the tax year; and the
    non-willful penalty accrues PER REPORT, not per account
    (Bittner v. United States, 598 U.S. 85 (2023)).
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    inflation_adjustment_url: str
    non_willful_statutory_maximum: int = Field(gt=0)
    non_willful_adjusted_maximum: int = Field(gt=0)
    willful_statutory_minimum_maximum: int = Field(gt=0)
    willful_adjusted_minimum_maximum: int = Field(gt=0)
    willful_alternative_share_of_balance: Decimal = Field(gt=0, le=1)
    adjusted_amounts_effective: str
    adjusted_by_assessment_date_not_tax_year: bool
    reasonable_cause_exception_non_willful_only: bool
    non_willful_unit: Literal["per_report", "per_account"]
    willful_unit: Literal["per_report", "per_account"]
    bittner_citation: Citation

    @field_validator("inflation_adjustment_url")
    @classmethod
    def _url_is_gov(cls, value: str) -> str:
        return validate_gov_url(value)

    @model_validator(mode="after")
    def _adjusted_is_not_below_statutory(self) -> "FbarPenalties":
        # The FCPIA Act only ever raises a statutory maximum, so an adjusted
        # amount BELOW the statute is a transcription error, not a real figure.
        for adj, stat, label in (
            (self.non_willful_adjusted_maximum, self.non_willful_statutory_maximum, "non_willful"),
            (self.willful_adjusted_minimum_maximum, self.willful_statutory_minimum_maximum, "willful"),
        ):
            if adj < stat:
                raise ValueError(
                    f"{label} adjusted maximum ({adj}) is below the statutory amount ({stat}) — the "
                    f"31 CFR 1010.821 inflation adjustment only raises a maximum; re-read Table 1"
                )
        if self.non_willful_unit != "per_report":
            raise ValueError(
                "non_willful_unit must be 'per_report': Bittner v. United States, 598 U.S. 85 (2023) "
                "held that the BSA's maximum penalty for a nonwillful failure to file a compliant "
                "report accrues on a per-report, not a per-account, basis"
            )
        return self


class Form8938Reporting(BaseModel):
    """The IRC 6038D duty: Form 8938, attached to the income tax return."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    form: str
    form_key: str
    statute: str
    statute_url: str
    instructions_url: str
    filed_with: str
    measured_over: Literal["taxable_year"]
    comparison: Literal["exceeds"]
    inflation_indexed: bool
    thresholds: Form8938Thresholds
    abroad_test: str
    us_territories_count_as_us: bool
    aggregate_includes_assets_excepted_on_other_forms: bool
    penalties: Form8938Penalties

    @field_validator("statute_url", "instructions_url")
    @classmethod
    def _urls_are_gov(cls, value: str) -> str:
        return validate_gov_url(value)


class FbarReporting(BaseModel):
    """The 31 U.S.C. 5314 duty: FinCEN Form 114, filed with FinCEN and e-file only."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    form: str
    form_key: str
    statute: str
    statute_url: str
    regulation: str
    regulation_url: str
    filed_with: str
    efile_only: bool
    printed_form_not_accepted: bool
    efile_url: str
    measured_over: Literal["calendar_year"]
    comparison: Literal["exceeds"]
    aggregate_threshold: int = Field(gt=0)
    threshold_is_aggregate: bool
    threshold_is_maximum_value: bool
    threshold_varies_by_filing_status: bool
    inflation_indexed: bool
    us_territories_count_as_us: bool
    covers_signature_authority_only: bool
    threshold_note: str
    due_date_rule: str
    due_date_month_day: str
    automatic_extension_month_day: str
    extension_request_required: bool
    regulation_due_date_is_stale: bool
    recordkeeping_years: int = Field(gt=0)
    penalties: FbarPenalties

    @field_validator("statute_url", "regulation_url", "efile_url")
    @classmethod
    def _urls_are_gov(cls, value: str) -> str:
        return validate_gov_url(value)

    @model_validator(mode="after")
    def _threshold_shape(self) -> "FbarReporting":
        # The three facts about the $10,000 that callers get wrong, pinned so a
        # pack cannot ship a year-end or per-account reading of it.
        if not (self.threshold_is_aggregate and self.threshold_is_maximum_value):
            raise ValueError(
                "the FBAR threshold is an AGGREGATE across all foreign financial accounts AND a "
                "MAXIMUM-value test (31 CFR 1010.306(c); FinCEN FBAR instructions, 'Who Must File "
                "an FBAR') — both flags must be true"
            )
        if self.threshold_varies_by_filing_status:
            raise ValueError(
                "the FBAR threshold does not vary by filing status: 31 CFR 1010.306(c) states one "
                "flat figure ('exceeding $10,000') and neither 31 CFR 1010.350 nor FinCEN's "
                "line-item instructions carry a joint, separate or head-of-household amount "
                "anywhere — the authority is the regulation's SILENCE, not a sentence asserting it. "
                "Do NOT cite irs.gov's 'Income tax filing status, such as married-filing-jointly "
                "and married-filing-separately, has no effect on your qualification for this "
                "exception' here: read in place it governs the jointly-owned-accounts SPOUSAL "
                "EXCEPTION, not the threshold (pitfall P-012)"
            )
        if not self.efile_only:
            raise ValueError(
                "FinCEN Form 114 is e-file only through the BSA E-Filing System — irs.gov: 'IRS will "
                "not accept paper filings on TD F 90-22.1 (obsolete) or a printed FinCEN Form 114 "
                "(for e-filing only)'; a pack claiming otherwise would license a paper filing that "
                "will be rejected"
            )
        return self


class ForeignReportingScope(BaseModel):
    """Which of the two filings reaches which asset — neither is a superset."""

    model_config = ConfigDict(extra="forbid")

    fbar_only: list[str] = Field(min_length=1)
    form_8938_only: list[str] = Field(min_length=1)
    neither: list[str] = Field(min_length=1)
    both: list[str] = Field(min_length=1)
    exchange_rate_note: str


class ForeignAccountReportingParams(BaseModel):
    """The top-level ``foreign_account_reporting`` block: two duties, cited per year."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    form_8938: Form8938Reporting
    fbar: FbarReporting
    scope_differences: ForeignReportingScope


class ContributionLimitsParams(BaseModel):
    """The top-level ``contribution_limits`` block: every bucket with its SCOPING."""

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    elective_deferral_402g: ElectiveDeferral402g
    annual_additions_415c: AnnualAdditions415c
    ira: IraLimits
    hsa: HsaLimits
    health_fsa_125i: HealthFsa125i
    commuter_132f: Commuter132f


# ── Form line numbers (Phase J JF6a, pitfall P-015) ──────────────────────────
# A printed line number is a per-year published fact, exactly like a dollar
# figure: the IRS renumbers and re-letters lines between revisions. Schedule 1's
# other-income line prints "8" on the 2019/2020 faces and "8z" from 2021; the
# Form 1040-NR treaty-exempt line prints 22 (2019), 1c (2020-2021), then 1k. So
# the numbers live in the pack, one entry per (year, key), each read off that
# year's printed face and cited to it, and engine text renders them through
# form_line() — never as a literal, where one string silently serves every
# year. Top-level for the same reason as contribution_limits (a nested block
# evades the sources-coverage meta-test), and data rather than a Python table
# because the entries need the draft / second-pass discipline: a 2026 entry read
# off an IRS draft says so, and JT6 re-reads every draft entry at final.

_FORM_LINE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
# The bare designator as printed: '8', '8z', '25c', '1k', or a Part numeral
# ('V'). No spaces, so "line 8" or "Part V" can never be stored as the value.
_FORM_LINE_VALUE_RE = re.compile(r"^[0-9A-Za-z]{1,6}$")
_LINE_SOURCE_RE = re.compile(r"^(final|draft Created \d{1,2}/\d{1,2}/\d{2})$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Phase K JK24 (2026-10-24): the quote discipline FormLineEntry.printed started (the face's own text, short, showing
# the designator) is shared with the state schema v2 Quote (taxfill_core.knowledge_v2), so one rule governs every
# verbatim span a pack stores. ADR-0001: "New text is a verbatim quote with a source ref, or a pointer".
QUOTE_MAX_CHARS = 400


def check_quote_text(value: str, *, what: str = "quote") -> str:
    """A verbatim span as a pack may store it: non-empty, no edge whitespace, at most QUOTE_MAX_CHARS characters.

    A longer span is a copy of the document, not a quote: quote the operative sentence and point at the rest
    (a source ref with a page or section pinpoint).
    """
    if not value or not value.strip():
        raise ValueError(f"{what} must not be empty: copy the source's own words, or drop the {what} and keep the pointer")
    if value != value.strip():
        raise ValueError(f"{what} must not start or end with whitespace: copy the span exactly, trimmed, got {value[:40]!r}")
    if len(value) > QUOTE_MAX_CHARS:
        raise ValueError(
            f"{what} is {len(value)} characters; a quote holds at most {QUOTE_MAX_CHARS}: quote the operative "
            f"sentence and point at the rest with the source ref's pinpoint (page, section or line)"
        )
    return value


def check_printed_designator(line: str, printed: str | None, *, what: str = "printed") -> None:
    """``line`` is a bare printed designator ('8', '25c', 'V') and ``printed`` quotes the face showing it."""
    if not _FORM_LINE_VALUE_RE.fullmatch(line):
        raise ValueError(
            f"line must be the bare printed designator ('8z', '25c', 'V'), got {line!r} — the "
            f"words 'line' / 'Part' belong to the rendering text, not the value"
        )
    if not printed or not re.search(rf"(?<![0-9A-Za-z]){re.escape(line)}(?![0-9A-Za-z])", printed):
        raise ValueError(f"{what} must quote the face's text at line {line!r} and show that designator — got {printed!r}")


class FormLineEntry(BaseModel):
    """One printed line (or Part) designator, read off one year's form face.

    Exactly one of ``line`` / ``absent`` is set: a form or line that does not
    exist in a year is recorded as such, with the reason, rather than left out.
    Frozen, because form_line() serves entries from a cache shared by callers.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    line: str | None = Field(
        description="The designator exactly as printed ('8', '8z', '25c'); a *_part key carries the Part "
        "numeral ('V'). None only together with `absent`."
    )
    line_source: str = Field(
        description="'final', or 'draft Created <M/D/YY>' copied from the draft's own footer stamp."
    )
    url: str = Field(
        description="The face that was read: irs-prior/<form>--<year>.pdf for a final (never the moving "
        "irs-pdf/<form>.pdf), irs-dft/<form>--dft.pdf for a draft."
    )
    read: str = Field(description="ISO date the face was read.")
    printed: str | None = Field(
        default=None,
        description="The face's own text at the line, quoted — required with `line`, and it must show the designator.",
    )
    absent: str | None = Field(
        default=None,
        description="Why the form or line does not exist in this year (required when `line` is None).",
    )
    note: str = ""

    @field_validator("url")
    @classmethod
    def _url_is_gov(cls, value: str) -> str:
        return validate_gov_url(value)

    @field_validator("printed")
    @classmethod
    def _printed_is_a_quote(cls, value: str | None) -> str | None:
        return None if value is None else check_quote_text(value, what="printed")

    @field_validator("line_source")
    @classmethod
    def _check_line_source(cls, value: str) -> str:
        if not _LINE_SOURCE_RE.fullmatch(value):
            raise ValueError(
                f"line_source must be 'final' or 'draft Created <M/D/YY>' (the stamp printed in the draft's "
                f"footer, e.g. 'draft Created 4/24/26'), got {value!r}"
            )
        return value

    @field_validator("read")
    @classmethod
    def _check_read(cls, value: str) -> str:
        if not _ISO_DATE_RE.fullmatch(value):
            raise ValueError(f"read must be the ISO date the face was read (YYYY-MM-DD), got {value!r}")
        return value

    @model_validator(mode="after")
    def _check_shape(self) -> "FormLineEntry":
        if (self.line is None) == (self.absent is None):
            raise ValueError(
                "a form_lines entry sets exactly one of `line` (the printed designator) and `absent` (why the "
                "form or line does not exist this year) — never both, never neither"
            )
        if self.line is not None:
            check_printed_designator(self.line, self.printed)
        draft_url = "/pub/irs-dft/" in self.url
        if self.is_draft != draft_url:
            raise ValueError(
                f"line_source {self.line_source!r} disagrees with url {self.url}: a draft entry cites the "
                f"irs-dft face it was read from, and a final entry never does"
            )
        return self

    @property
    def is_draft(self) -> bool:
        return self.line_source.startswith("draft")


class TaxKnowledge(BaseModel):
    """The ``tax`` block of a knowledge pack: everything calc.py needs for one year.

    Extra keys are allowed so later milestones can add blocks (EITC/CTC
    phase-outs, credits, ...) without breaking older engine versions.
    """

    model_config = ConfigDict(extra="allow")

    rate_schedules: RateSchedules
    tax_table: TaxTable
    tax_computation_worksheet: TaxComputationWorksheet
    standard_deduction: StandardDeduction
    se_tax: SeTaxParams
    # High-income surtaxes (Schedule 2 lines 11/12). Optional so packs predating the
    # blocks still load; calc raises a prescriptive error when a year lacks them.
    additional_medicare_tax: AdditionalMedicareTaxParams | None = None
    niit: NiitParams | None = None
    # Phase K JW2d: Form 8995, the simplified QBI deduction (calc op qbi_deduction). TY2025 only so far.
    qbi_deduction: QbiDeductionParams | None = None
    # Phase K P1-09: Schedule A's own figures (calc op schedule_a_deductions), TY2023-2025; 2026 declares it
    # deliberately absent until the 2026 Schedule A instructions (and their worksheets) post.
    schedule_a: ScheduleAParams | None = None
    # Phase F blocks — also optional so older packs still load; calc raises a
    # prescriptive error when a year lacks a block an operation needs.
    capital_gains_brackets: CapitalGainsBrackets | None = None
    taxable_social_security: TaxableSocialSecurityParams | None = None
    employee_social_security: EmployeeSocialSecurityParams | None = None
    student_loan_interest: StudentLoanInterestParams | None = None
    education_credits: EducationCreditsParams | None = None
    # Premium Tax Credit: shipped only for years whose ARPA/IRA table regime is
    # verified (2023-2024; the regime runs through TY2025 and then expires).
    ptc: PtcParams | None = None
    # Phase G item G2: Form 2441 child & dependent care credit (all shipped years;
    # 2021 carries the ARPA caps/slide/refundability). Optional so packs predating
    # the block still load; calc raises a prescriptive error when a year lacks it.
    dependent_care: DependentCareParams | None = None
    # Phase H item H6: the OBBBA Schedule 1-A deductions (P.L. 119-21, TY2025-2028
    # only — earlier packs never carry it; 2026 declares it deliberately absent
    # until the 2026 form publishes). calc.schedule_1a_deductions consumes it.
    obbba_schedule_1a: ObbbaSchedule1aParams | None = None
    # Phase H item H4: projection-mode parameters. Optional so earlier packs
    # still load; the ops fail closed prescriptively when a year lacks them.
    estimated_tax_safe_harbor: EstimatedTaxSafeHarborParams | None = None
    # Phase J item JP5a: the IRC 6654 penalty calendar (calc op underpayment_penalty).
    estimated_tax_penalty: EstimatedTaxPenaltyParams | None = None
    supplemental_withholding: SupplementalWithholdingParams | None = None

    @model_validator(mode="after")
    def _check_table_worksheet_boundary(self) -> "TaxKnowledge":
        if self.tax_computation_worksheet.applies_at_or_above != self.tax_table.applies_below:
            raise ValueError(
                f"tax_computation_worksheet.applies_at_or_above "
                f"({self.tax_computation_worksheet.applies_at_or_above}) must equal tax_table.applies_below "
                f"({self.tax_table.applies_below}) — the table and the worksheet must meet at one boundary "
                f"with no gap (the IRS boundary is $100,000)"
            )
        return self


# ── M3 blocks: filing logistics & benefits, each cited (dev plan sections 3, 9) ──


class FilingThresholds(BaseModel):
    """Gross-income filing-requirement amounts by status (Pub 501 Chart A).

    Sub-keys vary by status (``under_65`` / ``age_65_or_older`` for single & HoH;
    ``both_under_65`` / ``one_spouse_65_or_older`` / ``both_spouses_65_or_older``
    for MFJ; ``any_age`` for MFS — which is $5 regardless of age), so the inner
    map is left open rather than forced into one shape.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    # Keyed by status name. The four base FILING_STATUSES are required;
    # 'qualifying_surviving_spouse' may appear too (it uses the MFJ column, so
    # it is an alias in the calc data but a real, distinct row on Chart A).
    amounts: dict[str, dict[str, int]]

    @model_validator(mode="after")
    def _check_statuses(self) -> "FilingThresholds":
        missing = [s for s in FILING_STATUSES if s not in self.amounts]
        if missing:
            raise ValueError(f"filing_thresholds.amounts must cover all statuses; missing: {', '.join(missing)}")
        return self


class CheckPayment(BaseModel):
    """How to pay by check/money order (payee + memo line), per the 1040 instructions."""

    model_config = ConfigDict(extra="forbid")

    payee: str = Field(description="Exact payee — the 2023 instructions say 'United States Treasury'.")
    memo: str = Field(description="What to write on the payment (tax year + form + name/SSN; attach Form 1040-V).")


class ElectronicPayment(BaseModel):
    """One electronic payment channel."""

    model_config = ConfigDict(extra="allow")

    name: str
    fee: bool = Field(description="Whether the channel charges a processing fee (card processors do; Direct Pay/EFTPS do not).")
    url: str


class PaymentOptions(BaseModel):
    """Federal payment channels for a balance due (dev plan section 9)."""

    model_config = ConfigDict(extra="allow")

    citation: Citation
    check: CheckPayment
    electronic: list[ElectronicPayment]


class StateMailingGroup(BaseModel):
    """One where-to-file row: a set of states and their two addresses."""

    model_config = ConfigDict(extra="allow")

    states: list[str]
    no_payment: str | None = Field(
        description="Address when requesting a refund / not enclosing payment. None only in a planning pack whose "
                    "year's Form 1040 instructions are not posted (JT2b) — never guessed from another year.")
    with_payment: str = Field(description="Address when enclosing a check or money order.")


class MailingAddressPair(BaseModel):
    """A fixed (non-state-dependent) no-payment / with-payment address pair."""

    model_config = ConfigDict(extra="forbid")

    no_payment: str | None = Field(default=None, description="None: the IRS has not printed it for this year (a planning pack only, JT2b).")
    with_payment: str | None = Field(default=None, description="None: the IRS has not printed it for this year (a planning pack only, JT2b).")


class MailingAddresses(BaseModel):
    """Where to file paper returns — 1040 is state-dependent, 1040-NR is fixed."""

    model_config = ConfigDict(extra="allow")

    citation: Citation
    f1040_groups: list[StateMailingGroup]
    f1040nr: MailingAddressPair

    def f1040_for_state(self, state: str) -> MailingAddressPair:
        """Resolve the 1040 address pair for a state name (case-insensitive)."""
        want = state.strip().casefold()
        for group in self.f1040_groups:
            if any(s.casefold() == want for s in group.states):
                return MailingAddressPair(no_payment=group.no_payment, with_payment=group.with_payment)
        raise KeyError(
            f"no where-to-file group lists state {state!r} — check the spelling (full state name, "
            f"e.g. 'California'), or use the foreign/territory row"
        )


class RefundStatuteOfLimitations(BaseModel):
    """IRC 6511(a): claim a refund within the later of 3 years of filing / 2 of payment."""

    model_config = ConfigDict(extra="allow")

    years_from_filing: int = Field(gt=0)
    years_from_payment: int = Field(gt=0)
    authority: str


class Deadlines(BaseModel):
    """Filing due dates and the refund statute of limitations for the year."""

    model_config = ConfigDict(extra="allow")

    citation: Citation
    filing_due_date: str = Field(description="ISO date the return is due (e.g. '2024-04-15' for tax year 2023).")
    refund_statute_of_limitations: RefundStatuteOfLimitations


class Credits(BaseModel):
    """Common credits with their parameters/eligibility (CTC, EITC, ...).

    Inner structures are rich and grow per credit, so they are kept open
    (``extra='allow'``) — the citation requirement is the firm contract.
    """

    model_config = ConfigDict(extra="allow")

    citation: Citation


class EffectiveLawChange(BaseModel):
    """One enacted-law delta relevant to the filing year (dev plan section 7(2)).

    Each entry MUST carry a citation (to the enacting public law / official
    guidance) and a status tracking how far the change has matured:
    ``enacted`` (law passed) -> ``irs_guidance_pending`` (no final IRS numbers
    yet) -> ``final_form_published`` (figures are final and citeable).

    Numbers without final IRS guidance are NEVER hardcoded; for a not-yet-final
    figure the entry records ``lookup_path`` (the sources.yaml by_topic key /
    URL to resolve it from) instead of a value — so the pack stores the lookup
    path, not an invented number.
    """

    model_config = ConfigDict(extra="forbid")

    description: str = Field(description="What changed (e.g. 'OBBBA car-loan interest deduction, effective 2025').")
    citation: Citation
    status: Literal["enacted", "irs_guidance_pending", "final_form_published"] = Field(
        description="Maturity of the change: enacted -> irs_guidance_pending -> final_form_published."
    )
    lookup_path: str | None = Field(
        default=None,
        description="For a figure not yet final: the sources.yaml by_topic key / .gov URL to resolve it from "
        "(never a hardcoded number). Required while status is not final_form_published if a figure is needed.",
    )
    source_topic: str | None = Field(
        default=None, description="Optional sources.yaml by_topic key this change feeds into."
    )
    affects: list[str] = Field(
        default_factory=list,
        description="Pack blocks / form surfaces the change touches, e.g. ['starts_from', 'RI Schedule HR1'].",
    )
    modeled: bool = Field(
        default=False,
        description="True when the pack's own blocks already reflect the change; False (the safe default) "
        "means the engine does NOT compute it and consumers (state_scope) surface the delta as a warning.",
    )


class LawChangesChecked(BaseModel):
    """The record that a state year's law-change sweep read the year's own booklet (Phase J JS2).

    An empty ``effective_law_changes`` list alone cannot tell "nobody looked" from "somebody read the What's New
    section and found no delta", so a TY2024+ state pack whose list is empty must carry this record (gate:
    packages/core/tests/test_state_law_change_sweep.py). The citation is a document the pack already cites.
    """

    model_config = ConfigDict(extra="forbid")

    checked: date = Field(description="The date the section was read.")
    finding: str = Field(description="What the section says, quoted — and why no entry (or no further entry) applies.")
    citation: Citation


class ProvisionalSecondPass(BaseModel):
    """The independent second source a provisional pack was checked against.

    DEV_PLAN section 7 requires two-pass verification for year-varying numbers.
    A planning pack is authored before the year's forms publish, so pass 2 has
    to come from whatever official 2026-dated artifact DOES exist (for the 2026
    pack that was Form 1040-ES (2026), which prints the rate schedules and the
    standard-deduction chart months before Form 1040 itself).
    """

    model_config = ConfigDict(extra="allow")

    date: str
    source: str
    url: str
    verified_blocks: list[str] = Field(
        default_factory=list,
        description=(
            "Paths relative to the pack's `tax` mapping. A bare name ('rate_schedules') is a whole "
            "block; a dotted name ('se_tax.ss_wage_base') is one field inside a block — split on '.' "
            "before resolving. This differs from blocks_deliberately_absent, which is bare names only."
        ),
    )
    result: str = ""
    source_status: Literal["final", "draft"] = Field(
        default="final", description="JT0a: whether this pass read a FINAL document or an IRS draft."
    )
    draft_created: str | None = Field(default=None, description="The draft's 'Created <date>' stamp, drafts only.")


class Provisional(BaseModel):
    """The ``provisional`` marker: this pack is PLANNING-GRADE, not filing-grade.

    A pack carries this when it was authored before its year's authority fully
    published — the annual inflation Rev. Proc. and Circular E exist, the forms,
    instructions and Tax Table booklet do not. Such a pack is sufficient for
    projections ("what will I owe", "what should I set aside", married-vs-separate
    comparisons) and INSUFFICIENT for filing.

    Typed (rather than left in ``model_extra``) as of 2026-08-07 so the guard in
    :func:`assert_filing_grade` can be enforced by the engine instead of by YAML
    comments. Before that, the only thing standing between a planning pack and a
    filed return was prose.
    """

    model_config = ConfigDict(extra="allow")

    status: Literal["planning_only"]
    authored: str
    reason: str = ""
    blocks_deliberately_absent: list[str] = Field(
        default_factory=list,
        description=(
            "Blocks whose authority does not exist yet. Declared rather than guessed: calc raises its "
            "prescriptive 'no block for this year' error instead of returning a fabricated figure."
        ),
    )
    second_pass: ProvisionalSecondPass | None = Field(
        default=None, description="DEPRECATED alias of second_passes[0] (JT0a); read second_passes."
    )
    second_passes: list[ProvisionalSecondPass] = Field(
        default_factory=list,
        description="JT0a: every independent second pass, each with its source_status — a draft pass is not final.",
    )
    still_assumed: str = ""

    @model_validator(mode="after")
    def _alias_second_pass(self) -> "Provisional":
        if self.second_pass is not None and not self.second_passes:
            self.second_passes = [self.second_pass]
        elif self.second_pass is None and self.second_passes:
            self.second_pass = self.second_passes[0]
        return self

    def draft_only_blocks(self) -> list[str]:
        """Blocks verified ONLY by a draft pass (JT0a) — the marker may not come off while any remain."""
        final = {b for p in self.second_passes if p.source_status == "final" for b in p.verified_blocks}
        draft = {b for p in self.second_passes if p.source_status == "draft" for b in p.verified_blocks}
        return sorted(draft - final)

    def removal_blockers(self) -> list[str]:
        """Why this marker cannot come off yet (JT0a): blocks still absent, and blocks verified only by a draft."""
        out = [f"block {b!r} is deliberately absent" for b in self.blocks_deliberately_absent]
        out += [f"block {b!r} is verified only against a DRAFT" for b in self.draft_only_blocks()]
        return out


class ProvisionalPackError(RuntimeError):
    """Raised when a provisional (planning-only) pack is asked to back a filed return."""


class KnowledgePack(BaseModel):
    """One ``knowledge/<jurisdiction>/<year>.yaml`` file, validated.

    The ``tax`` block (M1) is required; the M3 filing-logistics blocks are
    optional so a year can ship calc data before its logistics data.
    """

    model_config = ConfigDict(extra="allow")

    jurisdiction: str
    tax_year: int = Field(ge=1990, le=2100)
    tax: TaxKnowledge
    provisional: Provisional | None = Field(
        default=None,
        description="Present only on planning-grade packs; see Provisional and assert_filing_grade.",
    )
    effective_law_changes: list[EffectiveLawChange] = Field(
        default_factory=list,
        description="Enacted-law deltas relevant to this filing year (DEV_PLAN §7.2), each cited with status.",
    )
    filing_thresholds: FilingThresholds | None = None
    payment_options: PaymentOptions | None = None
    mailing_addresses: MailingAddresses | None = None
    deadlines: Deadlines | None = None
    credits: Credits | None = None
    # Phase H item H8: tax-advantaged account limits with machine-readable
    # SCOPING. Top-level on purpose — see the block comment on the models.
    contribution_limits: ContributionLimitsParams | None = None
    # Phase I item I4: the FBAR / Form 8938 REPORTING duties. Top-level for the
    # same reason (a nested block evades the sources-coverage meta-test) and
    # because neither is tax math — both exist even when no tax is owed.
    foreign_account_reporting: ForeignAccountReportingParams | None = None
    # Phase J item JF9: the 2026 charitable rules (IRC 170(p), the 0.5% floor, the characterization
    # thresholds). Top-level for the sources-coverage meta-test, like contribution_limits.
    charitable_contributions: CharitableContributionsParams | None = None
    # Phase J item JT1c: Schedule 3-A (2026) — the refunded portion of four refundable credits as a
    # PRWORA federal public benefit. Top-level for the sources-coverage meta-test.
    federal_public_benefit: FederalPublicBenefitParams | None = None
    # Phase J item JP1b: Pub 15-T's percentage method (Worksheet 1A) — the paycheck side of withholding.
    payroll_withholding: PayrollWithholdingParams | None = None
    # Phase J item JF6a: printed line numbers, per key, read off this year's
    # faces. Engine text reaches them only through form_line() (P-015).
    form_lines: dict[str, FormLineEntry] | None = None

    @field_validator("jurisdiction")
    @classmethod
    def _check_jurisdiction(cls, value: str) -> str:
        if not _JURISDICTION_RE.fullmatch(value):
            raise ValueError(
                f"jurisdiction must be 'federal' or 'states/<two-letter lowercase code>' "
                f"(e.g. 'states/ca'), got {value!r}"
            )
        return value

    @model_validator(mode="after")
    def _unpublished_addresses_only_while_planning(self) -> "KnowledgePack":
        # JT2b: a where-to-file address the year's instructions have not printed stays None — only in a planning
        # pack; a filing-grade pack states every address.
        ma = self.mailing_addresses
        if ma is None or self.provisional is not None:
            return self
        gaps = [", ".join(g.states[:2]) for g in ma.f1040_groups if g.no_payment is None]
        if ma.f1040nr.no_payment is None or ma.f1040nr.with_payment is None:
            gaps.append("Form 1040-NR")
        if gaps:
            raise ValueError(
                f"the federal {self.tax_year} mailing_addresses block leaves addresses unstated ({gaps}) but the "
                f"pack is filing-grade — read them off the {self.tax_year} Form 1040 / 1040-NR instructions"
            )
        return self

    @model_validator(mode="after")
    def _education_ssn_rule_from_2026(self) -> "KnowledgePack":
        # JT1e (P-024): IRC 25A(g)(1) as amended by P.L. 119-21 §70606 applies "to taxable years beginning after
        # December 31, 2025" — a federal education-credit block from 2026 without the rule would price a credit
        # an ITIN filer cannot take.
        edu = self.tax.education_credits
        if self.jurisdiction == "federal" and self.tax_year >= 2026 and edu is not None and edu.ssn_requirement is None:
            raise ValueError(
                f"the federal {self.tax_year} tax.education_credits block has no ssn_requirement — from 2026 IRC "
                f"25A(g)(1) (P.L. 119-21 §70606) allows the AOTC and the LLC only with a valid SSN issued before the "
                f"return's due date: author it (knowledge/federal/2026.yaml is the template)"
            )
        return self

    @model_validator(mode="after")
    def _public_benefit_rides_with_credits(self) -> "KnowledgePack":
        # JT1c (P-023): from 2026 a refundable credit's refunded portion is a federal public benefit
        # (Schedule 3-A), so a federal credits block without the block that says so would price the refund
        # without the question the schedule asks.
        if (self.jurisdiction == "federal" and self.tax_year >= 2026 and self.credits is not None
                and self.federal_public_benefit is None):
            raise ValueError(
                f"the federal {self.tax_year} pack carries a credits block but no federal_public_benefit block — "
                f"from 2026 Schedule 3-A holds back the refunded portion of the EIC, the ACTC, the refundable AOTC "
                f"and the refundable adoption credit from a filer who is not qualified (T.D. 10064; 8 U.S.C. "
                f"1611, 1641): author the block (knowledge/federal/2026.yaml is the template) before the credits"
            )
        return self

    @model_validator(mode="after")
    def _check_form_lines(self) -> "KnowledgePack":
        # irs-prior only: irs-pdf/<form>.pdf serves whatever revision is current,
        # so a citation to it names no year and silently becomes the next year's
        # face. irs-prior carries the current revision too (fw4--2026.pdf).
        final_url = re.compile(rf"^https://www\.irs\.gov/pub/irs-prior/[a-z0-9]+--{self.tax_year}\.pdf$")
        for key, entry in (self.form_lines or {}).items():
            if not _FORM_LINE_KEY_RE.fullmatch(key):
                raise ValueError(
                    f"form_lines key {key!r} must be '<form>.<role>' in lowercase snake case "
                    f"(e.g. 'sched1.other_income', 'f8959.withholding_part')"
                )
            if entry.is_draft and self.provisional is None:
                raise ValueError(
                    f"form_lines.{key} was read off a DRAFT ({entry.line_source}) but the {self.tax_year} pack "
                    f"is filing-grade — re-read the final face and set line_source: final before the pack "
                    f"loses its provisional marker"
                )
            if not entry.is_draft and not final_url.fullmatch(entry.url):
                raise ValueError(
                    f"form_lines.{key} is marked final but cites {entry.url} — a final entry cites the "
                    f"{self.tax_year} face itself: https://www.irs.gov/pub/irs-prior/<form>--{self.tax_year}.pdf "
                    f"(not irs-pdf/<form>.pdf, which moves to the next revision when it posts)"
                )
        return self


@lru_cache(maxsize=16)
def _parsed(path: Path, mtime_ns: int, size: int) -> bytes:
    """One version of a pack's file, parsed. An estimate loads the same pack for every reading of its range, and the parsing is
    nearly all of the time. As bytes, so that every caller gets a pack of its own."""
    return pickle.dumps(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_knowledge(
    jurisdiction: str,
    year: int,
    base_dir: str | Path | None = None,
) -> KnowledgePack:
    """Load and validate ``<base_dir>/<jurisdiction>/<year>.yaml``.

    ``base_dir`` defaults to the repo's ``knowledge/`` directory (resolved
    relative to this source file, which assumes a source checkout — pass
    ``base_dir`` explicitly when running from an installed wheel).

    Raises:
        ValueError: bad jurisdiction string, non-mapping YAML, or a pack
            whose declared jurisdiction/tax_year disagrees with its path.
        FileNotFoundError: missing base directory or missing pack, with the
            exact path looked for and the freshness protocol to follow.
        pydantic.ValidationError: the pack violates the schema.
    """
    if not _JURISDICTION_RE.fullmatch(jurisdiction):
        raise ValueError(
            f"jurisdiction must be 'federal' or 'states/<two-letter lowercase code>' "
            f"(e.g. 'states/ca'), got {jurisdiction!r}"
        )
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    if not base.is_dir():
        raise FileNotFoundError(
            f"knowledge base directory not found: {display_path(base)} (set ${DATA_DIR_ENV} to a directory holding "
            f"knowledge/ and formpacks/) — pass base_dir=<path to the repo's knowledge/ "
            f"directory> (the default only works from a source checkout of taxfill-mcp)"
        )
    path = base / jurisdiction / f"{year}.yaml"
    if not path.is_file():
        raise FileNotFoundError(
            f"no knowledge pack for jurisdiction '{jurisdiction}', tax year {year} — looked for {display_path(path, base)}. "
            f"If this year should be supported, author that file (copy the schema of knowledge/federal/2023.yaml). "
            f"For a year newer than the newest shipped pack, follow the freshness protocol "
            f"(docs/dev/DEV_PLAN.md section 7): resolve every number from the official sources listed in "
            f"knowledge/sources.yaml (irs.gov only) and cite each block — never fill a line whose authority "
            f"you cannot cite."
        )
    stat = path.stat()
    raw = pickle.loads(_parsed(path, stat.st_mtime_ns, stat.st_size))
    if not isinstance(raw, dict):
        raise ValueError(
            f"{display_path(path, base)}: a knowledge pack must be a YAML mapping (key: value pairs), got "
            f"{type(raw).__name__} — see knowledge/federal/2023.yaml for the schema"
        )
    pack = KnowledgePack.model_validate(raw)
    if pack.jurisdiction != jurisdiction or pack.tax_year != year:
        raise ValueError(
            f"{display_path(path, base)}: file declares jurisdiction '{pack.jurisdiction}', tax_year {pack.tax_year} but was "
            f"loaded as jurisdiction '{jurisdiction}', year {year} — fix the file's jurisdiction/tax_year "
            f"fields or move the file to knowledge/{pack.jurisdiction}/{pack.tax_year}.yaml"
        )
    return pack


def provisional_marker(
    jurisdiction: str,
    year: int,
    base_dir: str | Path | None = None,
) -> Provisional | None:
    """The pack's planning-only marker, or ``None`` if it is filing-grade.

    Also returns ``None`` when no pack exists for that jurisdiction/year at all:
    a missing pack is a different failure, already reported prescriptively by
    :func:`load_knowledge` at the point the caller actually needs the data. This
    helper answers one question only — "may this year's numbers back a filed
    return?" — and must never be the thing that turns a missing pack into a
    confusing error at fill time.

    A state has no marker of its own: a state return is filed on the same year's federal return, so it takes the
    FEDERAL year's marker (JS7a, 2026-12-22). A TY2026 state pack is read off the state's own final documents and is
    still not ready to file while the federal 2026 pack is planning-only.
    """
    if jurisdiction != "federal":
        base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
        try:
            stat = (base / "federal" / f"{year}.yaml").stat()
        except OSError:
            return None
        return _federal_marker(str(base), year, stat.st_mtime_ns, stat.st_size)
    try:
        return load_knowledge(jurisdiction, year, base_dir=base_dir).provisional
    except (FileNotFoundError, ValueError):
        return None


@lru_cache(maxsize=32)
def _federal_marker(base: str, year: int, mtime_ns: int, size: int) -> Provisional | None:
    """The federal year's marker, cached per file version: state_tax asks for it on every call."""
    return provisional_marker("federal", year, base_dir=base)


def state_planning_note(year: int, base_dir: str | Path | None = None) -> str | None:
    """The line a state's filing output carries while the same year's federal pack is planning-only, else None."""
    if provisional_marker("federal", year, base_dir=base_dir) is None:
        return None
    return (
        f"NOT READY TO FILE: the federal {year} knowledge pack is planning-only, and this state return is filed on "
        f"the federal {year} return's figures. Treat it as a PROJECTION; fill_form and verify_form refuse the state "
        f"form for {year} until the federal year is filing-grade."
    )


def assert_pack_filing_grade(pack, action: str = "file") -> None:
    """:func:`assert_filing_grade` for a form pack: a pack whose ``filing_grade_basis`` is
    ``own_final_revision`` (JT0c; allowlisted and validated at load) rests on its own final form, not on
    the year's knowledge pack."""
    if getattr(pack, "filing_grade_basis", "year_knowledge") == "own_final_revision":
        return
    assert_filing_grade(pack.jurisdiction, pack.tax_year, action=action)


def assert_filing_grade(
    jurisdiction: str,
    year: int,
    action: str = "file",
    base_dir: str | Path | None = None,
) -> None:
    """Refuse to let a planning-only pack back a filed return.

    Until 2026-08-07 the ``provisional`` marker was read by exactly one eval and
    by no engine code, so the ONLY thing stopping a projection pack from backing
    a real filing was a YAML comment saying not to. That is the precise failure
    the freshness protocol (DEV_PLAN section 7) exists to prevent, and it gets
    materially riskier as soon as planning mode (H4) starts driving traffic at
    the current-year pack.

    Raises:
        ProvisionalPackError: the year's pack is planning-only, with the reason,
            what is still assumed, and the two honest ways forward.
    """
    marker = provisional_marker(jurisdiction, year, base_dir=base_dir)
    if marker is None:
        return
    if jurisdiction != "federal":
        raise ProvisionalPackError(
            f"refusing to {action} for {jurisdiction} {year}: a state return is filed on the same year's federal "
            f"return, and the federal {year} knowledge pack is marked '{marker.status}' (authored {marker.authored}), "
            f"so its figures must not back a filed return. Use calc(op=state_tax) for a PROJECTION only. To file for "
            f"{year}, wait until the federal {year} pack is filing-grade (docs/dev/DEV_PLAN.md section 7), or file "
            f"for a year whose pack is."
        )
    still = f" Still resting on a carried-forward assumption: {marker.still_assumed}." if marker.still_assumed else ""
    raise ProvisionalPackError(
        f"refusing to {action} against the {jurisdiction} {year} knowledge pack: it is marked "
        f"'{marker.status}' (authored {marker.authored}) and must not back a filed return. "
        f"{marker.reason.strip()}{still} "
        f"Use it for PROJECTIONS only (what will I owe / what should I set aside / "
        f"married-vs-separate comparisons). To file for {year}, either wait for the year's "
        f"final forms and instructions to publish and re-author the pack under the two-pass "
        f"freshness protocol (docs/dev/DEV_PLAN.md section 7), or file for a year whose pack is "
        f"filing-grade. Blocks deliberately absent from this pack (calc fails closed on each "
        f"rather than inventing a figure): {', '.join(marker.blocks_deliberately_absent) or 'none'}."
    )


# ── Form-line lookup (Phase J JF6a, pitfall P-015) ───────────────────────────


class FormLineError(LookupError):
    """A form line the engine asked for is not recorded, or does not exist, for that year.

    A LookupError rather than a ValueError on purpose: estimate.py catches
    ValueError around whole computations, and a missing line number must stay
    loud rather than degrade into a silent fallback.
    """


@lru_cache(maxsize=32)
def _federal_form_lines(
    base: str, year: int, mtime_ns: int, size: int
) -> MappingProxyType[str, FormLineEntry] | None:
    # Keyed on the file's mtime and size as well as its path, so an edited or
    # replaced pack is re-read; the full pack is validated on every miss.
    lines = load_knowledge("federal", year, base_dir=base).form_lines
    return None if lines is None else MappingProxyType(dict(lines))


def _form_lines_of(
    pack_or_year: KnowledgePack | int, base_dir: str | Path | None
) -> tuple[int, str, Mapping[str, FormLineEntry] | None]:
    if isinstance(pack_or_year, KnowledgePack):
        return pack_or_year.tax_year, pack_or_year.jurisdiction, pack_or_year.form_lines
    if isinstance(pack_or_year, bool) or not isinstance(pack_or_year, int):
        raise TypeError(
            f"form_line takes a KnowledgePack or a tax year (int), got {type(pack_or_year).__name__}"
        )
    year = pack_or_year
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    try:
        stat = (base / "federal" / f"{year}.yaml").stat()
    except FileNotFoundError:
        try:
            pack = load_knowledge("federal", year, base_dir=base)  # raises its own prescriptive not-found error
        except FileNotFoundError as exc:
            raise FormLineError(f"no form lines for federal tax year {year}: {exc}") from exc
        return year, "federal", pack.form_lines
    return year, "federal", _federal_form_lines(str(base.resolve()), year, stat.st_mtime_ns, stat.st_size)


def form_line_entry(
    pack_or_year: KnowledgePack | int, key: str, *, base_dir: str | Path | None = None
) -> FormLineEntry:
    """The recorded ``form_lines`` entry for ``key`` in that year, absent-by-face entries included.

    Use this to branch on whether a line exists in a year (``entry.line is None``)
    or to key data by the bare designator (``entry.line``). For text a filer or
    agent reads, use :func:`form_line`, which carries the draft marker.

    Raises:
        FormLineError: no pack for the year, a pack without a ``form_lines``
            block, or no entry for ``key``.
    """
    year, jurisdiction, lines = _form_lines_of(pack_or_year, base_dir)
    where = f"knowledge/{jurisdiction}/{year}.yaml"
    if lines is None:
        raise FormLineError(
            f"{where} has no form_lines block, so no {key!r} line for {year} — add the block, reading each "
            f"line off the {year} face (never type a line number into engine text; P-015)"
        )
    entry = lines.get(key)
    if entry is None:
        raise FormLineError(
            f"{where} form_lines has no {key!r} — read the {year} face "
            f"(https://www.irs.gov/pub/irs-prior/<form>--{year}.pdf, or irs-dft/<form>--dft.pdf for a draft), "
            f"then add the entry with line, line_source, url, read and printed (P-015). "
            f"Keys recorded for {year}: {', '.join(sorted(lines)) or 'none'}"
        )
    return entry


def form_line(pack_or_year: KnowledgePack | int, key: str, *, base_dir: str | Path | None = None) -> str:
    """The printed line (or Part) designator for ``key`` in that year's form, ready to embed in text.

    ``pack_or_year`` is a loaded federal :class:`KnowledgePack` (what calc ops
    already hold) or a tax year (the pack is loaded and its block cached).
    ``form_line(2020, 'sched1.other_income')`` is ``'8'``; for 2021 it is
    ``'8z'``. An entry read off a draft renders with the year's draft marker,
    e.g. ``'25c (2026 DRAFT form — re-verify at final)'``; the bare designator
    is ``form_line_entry(...).line``.

    Raises:
        FormLineError: the key is not recorded for that year (see
            :func:`form_line_entry`), or the year's face does not have the line
            (the entry's ``absent`` reason is quoted).
    """
    entry = form_line_entry(pack_or_year, key, base_dir=base_dir)
    year = pack_or_year.tax_year if isinstance(pack_or_year, KnowledgePack) else pack_or_year
    if entry.line is None:
        raise FormLineError(f"{key!r} does not exist on the {year} form: {entry.absent} (face read: {entry.url})")
    if entry.is_draft:
        return f"{entry.line} ({year} DRAFT form — re-verify at final)"
    return entry.line


# ── State knowledge (dev plan section 6) ─────────────────────────────────────


# The three starting bases the shipped flat-rate states use. The caller of
# calc.state_tax must supply the taxable_base already adjusted per this kind
# (see that op's docstring) — the base kind here just names which federal/state
# figure the state's form starts from.
StateTaxBase = Literal["federal_agi", "federal_taxable_income", "state_gross_income", "state_taxable_income"]
# Backwards-compatible alias from the flat-only first tranche.
StateFlatTaxBase = StateTaxBase


class StateExemption(BaseModel):
    """One state exemption kind: a verified per-item dollar amount + its pinpoint note.

    Only VERIFIED amounts ship — an exemption the research could not confirm is
    left out of the pack entirely (with a YAML comment naming where to resolve
    it), never guessed.
    """

    model_config = ConfigDict(extra="forbid")

    amount: int = Field(ge=0, description="Per-item whole-dollar amount, exactly as published.")
    note: str = Field(description="Pinpoint (form line + who it covers), transcribed from the cited instructions.")

    @field_validator("note")
    @classmethod
    def _note_nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError(
                "exemption note must not be empty — record the form line and who the exemption covers, "
                "transcribed from the cited state instructions"
            )
        return value


_STATE_EXEMPTION_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class StateRateBracket(BaseModel):
    """One bracket of a state's graduated rate schedule: over / but_not_over / rate.

    Unlike the federal :class:`RateBracket`, a ZERO rate is allowed — several
    states print a 0% floor as the bottom row of the schedule (Ohio's
    $0–$26,050, Mississippi's first $10,000, ...).
    """

    model_config = ConfigDict(extra="forbid")

    over: int = Field(ge=0, description="Income must exceed this amount (0 for the bottom bracket).")
    but_not_over: int | None = Field(
        default=None,
        description="Upper bound of the bracket (income == bound is still in this bracket); null for the top bracket.",
    )
    rate: Decimal = Field(description="Marginal rate as a decimal fraction, e.g. 0.0575; 0 for a zero-rate floor.")

    _coerce_rate = field_validator("rate", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_bracket(self) -> "StateRateBracket":
        if not (Decimal("0") <= self.rate < Decimal("1")):
            raise ValueError(
                f"state bracket rate must be a fraction in [0, 1) (e.g. 0.0575 for 5.75%), got {self.rate}"
            )
        if self.but_not_over is not None and self.but_not_over <= self.over:
            raise ValueError(
                f"bracket but_not_over ({self.but_not_over}) must be greater than over ({self.over}) — "
                f"copy the bounds exactly from the published state rate schedule"
            )
        return self


def _check_per_status(table: dict | None, where: str, *, minimum: int) -> None:
    """A per-filing-status table must define all four statuses, each at least ``minimum`` whole dollars/items."""
    if table is None:
        return
    missing = [s for s in FILING_STATUSES if s not in table]
    if missing:
        raise ValueError(
            f"{where} must define all four filing statuses; missing: {', '.join(missing)} — copy each value from "
            f"the cited form/instructions (qualifying surviving spouse resolves to the married_filing_jointly "
            f"column in calc)"
        )
    bad = {s: v for s, v in table.items() if v < minimum}
    if bad:
        raise ValueError(f"{where} values must be at least {minimum}, got {bad}")


class StateExemptionCredit(BaseModel):
    """One exemption-CREDIT kind: a verified per-item credit against TAX + the form line it is entered on.

    Phase K JK28 (2026-10-16). The counterpart of :class:`StateExemption` for a state whose per-person
    "exemptions" are credits: the amount comes off the TAX the rate schedule produced and never reduces
    the base. California's Form 540 prints the shape on its face: "For line 7, line 8, line 9, and line 10:
    Multiply the number you enter in the box by the pre-printed dollar amount for that line."
    """

    model_config = ConfigDict(extra="forbid")

    amount: int = Field(gt=0, description="Per-item whole-dollar credit, exactly as pre-printed on the form.")
    line: str = Field(description="The form line the count x amount is entered on, e.g. '7'.")
    max_count: dict[FilingStatus, int] | None = Field(
        default=None,
        description="The largest count the form's own instruction allows, per filing status (CA line 7: 'If you "
        "checked box 1, 3, or 4 above, enter 1 in the box. If you checked box 2 or 5, enter 2 in the box.'); "
        "0 where the form offers the credit to no filer of that status (AR line 7A's head-of-household/surviving-"
        "spouse box, 'Filing status 3 only' / 'Filing status 6 only'); null when the form prints no maximum "
        "(dependents).",
    )
    max_count_qualifying_surviving_spouse: int | None = Field(
        default=None,
        ge=0,
        description="Phase K JK28 (2026-10-23): the maximum for a qualifying surviving spouse where the form's own "
        "rule differs from the married-filing-jointly column calc resolves that status to (IA Step 3 line a: 'Enter "
        "1 (enter 2 if filing status 2 or 4)', status 5 being qualifying surviving spouse); null = the "
        "married_filing_jointly maximum applies.",
    )
    note: str = Field(description="Who the credit covers, transcribed from the cited form and instructions.")

    @field_validator("line", "note")
    @classmethod
    def _text_nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError(
                "exemption credit line/note must not be empty — record the form line and who the credit covers, "
                "transcribed from the cited state form and instructions"
            )
        return value

    @model_validator(mode="after")
    def _check_max_count(self) -> "StateExemptionCredit":
        # Phase K JK28 (2026-10-23): 0 is a valid maximum (the form offers the credit to no filer of that status).
        _check_per_status(self.max_count, "exemption credit max_count", minimum=0)
        if self.max_count_qualifying_surviving_spouse is not None and self.max_count is None:
            raise ValueError(
                "exemption credit max_count_qualifying_surviving_spouse needs max_count — it overrides the "
                "married_filing_jointly maximum for a qualifying surviving spouse, so ship the per-status maximum first"
            )
        return self


class StateExemptionCreditLimitation(BaseModel):
    """An AGI limitation on exemption credits, as CITED data (Phase K JK28, 2026-10-16).

    The shape California's Form 540 line 32 instructions print ("If your federal AGI on line 13 is more
    than the amount shown below for your filing status, your credits will be limited") and its AGI
    Limitation Worksheet computes: the AGI over the filing status's ``threshold`` is divided by ``step``
    ("If the result is not a whole number, round it to the next higher whole number"), every credit
    counted in a group loses ``reduction_per_step`` times that number, and each group's dollar total is
    floored at zero on its own ("If zero or less, enter -0-").
    """

    model_config = ConfigDict(extra="forbid")

    agi: str = Field(description="The AGI the test reads, as the instructions name it (CA: Form 540 line 13).")
    threshold: dict[FilingStatus, int] = Field(
        description="Per-status AGI above which the credits are limited (AGI equal to it is not limited)."
    )
    step: dict[FilingStatus, int] = Field(
        description="Per-status AGI step; the excess over the threshold is divided by it and rounded UP."
    )
    reduction_per_step: int = Field(gt=0, description="Reduction of EACH credit counted, per step.")
    groups: list[list[str]] = Field(
        description="The credit kinds whose dollar totals the worksheet reduces and floors at zero together, "
        "in worksheet order; every kind of the block appears in exactly one group."
    )
    worksheet: str = Field(description="The limitation worksheet, transcribed from the cited instructions.")

    @model_validator(mode="after")
    def _check_limitation(self) -> "StateExemptionCreditLimitation":
        _check_per_status(self.threshold, "exemption_credits.agi_limitation.threshold", minimum=1)
        _check_per_status(self.step, "exemption_credits.agi_limitation.step", minimum=1)
        if not self.groups or any(not group for group in self.groups):
            raise ValueError("exemption_credits.agi_limitation.groups must list at least one non-empty group")
        if not self.agi.strip() or not self.worksheet.strip():
            raise ValueError(
                "exemption_credits.agi_limitation needs the AGI line it reads and the worksheet text, transcribed "
                "from the cited instructions"
            )
        return self


class StateExemptionCreditCeiling(BaseModel):
    """An AGI CEILING on exemption credits, as CITED data (Phase K JK28, 2026-10-23).

    The shape Oregon's 2025 Form OR-40 instructions print (p. 17, line 25 "Exemption credit worksheet"): above a
    per-filing-status federal AGI the credit for a kind is not reduced but DENIED — "If your federal AGI is more
    than $100,000 and your filing status is single or married filing separately, or more than $200,000 for all
    others, enter 0". ``ceilings`` maps each limited credit kind to its per-status ceiling; AGI equal to the
    ceiling keeps the credit, AGI more than it zeroes that kind. A kind not listed has no ceiling.
    """

    model_config = ConfigDict(extra="forbid")

    agi: str = Field(description="The AGI the test reads, as the instructions name it (OR: Form OR-40 line 7).")
    ceilings: dict[str, dict[FilingStatus, int]] = Field(
        description="Credit kind -> per-status AGI above which that kind's credit is 0 (AGI equal to it is allowed)."
    )
    worksheet: str = Field(description="The worksheet or rule, transcribed from the cited instructions.")

    @model_validator(mode="after")
    def _check_ceiling(self) -> "StateExemptionCreditCeiling":
        if not self.ceilings:
            raise ValueError("exemption_credits.agi_ceiling.ceilings must list at least one credit kind")
        for kind, table in self.ceilings.items():
            _check_per_status(table, f"exemption_credits.agi_ceiling.ceilings.{kind}", minimum=1)
        if not self.agi.strip() or not self.worksheet.strip():
            raise ValueError(
                "exemption_credits.agi_ceiling needs the AGI line it reads and the worksheet text, transcribed from "
                "the cited instructions"
            )
        return self


class StateExemptionCredits(BaseModel):
    """The ``tax.exemption_credits`` block: a state's per-person exemption CREDITS against tax.

    Phase K JK28 (2026-10-16), California first (Form 540 lines 7-11, 32 and 33). calc.state_tax applies
    the block only when the caller passes ``exemption_credit_counts`` — then it reproduces the per-kind
    lines (count x amount), the total before any limitation (CA line 11 "Exemption amount: Add line 7
    through line 10"), the credits after the AGI limitation (CA line 32) and the tax after them (CA line
    33 "Subtract line 32 from line 31. If less than zero, enter -0-"). The state's ``tax`` line stays the
    rate-schedule tax. A state whose exemptions are credits but whose pack ships no block keeps refusing
    counts: the block ships only once its amounts and limitation are verified.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    form: str = Field(description="The form the lines below belong to, e.g. 'Form 540'.")
    credits: dict[str, StateExemptionCredit] = Field(
        description="Verified credit kinds by snake_case key (personal, blind, senior, dependent, ...), in form order."
    )
    exemption_amount_line: str = Field(description="The line totaling the credits before any limitation (CA: '11').")
    credit_line: str = Field(description="The line holding the credits subtracted from tax (CA: '32').")
    tax_after_line: str = Field(description="The line holding the tax after the credits (CA: '33').")
    agi_limitation: StateExemptionCreditLimitation | None = Field(
        default=None, description="The AGI limitation on the credits; null when the state has none."
    )
    agi_ceiling: StateExemptionCreditCeiling | None = Field(
        default=None,
        description="Phase K JK28 (2026-10-23): an AGI ceiling above which a credit kind is denied outright (OR "
        "line 25); null when the state has none. A block ships at most one of agi_limitation and agi_ceiling.",
    )
    limited_to_tax_line: str | None = Field(
        default=None,
        description="Phase K JK28 (2026-10-23): the tax line the credit line may not exceed, when the form limits "
        "it there (DE PIT-RES instructions p. 10, Line 32: 'The total of all non-refundable credits (Lines 27a "
        "through 31) is limited to the amount of your Delaware tax liability on Line 26.'); null when the form "
        "prints no such limit (CA line 32 is not limited; line 33 floors at zero instead).",
    )
    notes: list[str] = Field(
        default_factory=list,
        description="Cited rules the calc op quotes beside the credits (the form's own line text, who may claim).",
    )

    @model_validator(mode="after")
    def _check_credits(self) -> "StateExemptionCredits":
        if not self.credits:
            raise ValueError("tax.exemption_credits.credits must list at least one verified credit kind")
        bad_keys = [k for k in self.credits if not _STATE_EXEMPTION_KEY_RE.fullmatch(k)]
        if bad_keys:
            raise ValueError(
                f"tax.exemption_credits.credits keys must be lowercase snake_case identifiers (personal, blind, "
                f"senior, dependent, ...), got {bad_keys}"
            )
        if self.limited_to_tax_line is not None and not self.limited_to_tax_line.strip():
            raise ValueError(
                "tax.exemption_credits.limited_to_tax_line must not be empty — copy the tax line from the cited "
                "instruction, or leave the field out when the form prints no limit"
            )
        for name in ("form", "exemption_amount_line", "credit_line", "tax_after_line"):
            if not getattr(self, name).strip():
                raise ValueError(f"tax.exemption_credits.{name} must not be empty — copy it from the cited form")
        if self.agi_limitation is not None:
            listed = [kind for group in self.agi_limitation.groups for kind in group]
            if len(listed) != len(set(listed)) or set(listed) != set(self.credits):
                raise ValueError(
                    f"tax.exemption_credits.agi_limitation.groups must list every credit kind exactly once "
                    f"(credits: {sorted(self.credits)}; groups: {self.agi_limitation.groups})"
                )
        if self.agi_ceiling is not None:
            if self.agi_limitation is not None:
                raise ValueError(
                    "tax.exemption_credits ships at most one of agi_limitation (a stepped reduction, CA line 32) and "
                    "agi_ceiling (a cliff, OR line 25) — no verified state prints both; model a new shape before "
                    "shipping one"
                )
            unknown = sorted(set(self.agi_ceiling.ceilings) - set(self.credits))
            if unknown:
                raise ValueError(
                    f"tax.exemption_credits.agi_ceiling.ceilings names credit kind(s) the block does not ship: "
                    f"{unknown} (credits: {sorted(self.credits)})"
                )
        return self


class StateTaxParams(BaseModel):
    """The ``tax`` block of a state pack: the state's income-tax computation data.

    Phase G item G4, now COMPLETE for every adopted jurisdiction: flat-rate
    states set ``flat_rate``, graduated states set per-filing-status
    ``brackets`` (exactly ONE of the two must be set). Which state is which
    is DATA, not a constant — and it moves by year (GA converted to flat for
    2024; IA and LA for 2025), so never hardcode a roster against this model.
    Consumed by :func:`taxfill_core.calc.state_tax`,
    which applies ONLY the ``personal`` / ``dependent`` exemption keys (times
    the caller's counts) and the per-status ``standard_deduction``. Every
    other exemption key (age_65, blind, ...) is verified DATA the op discloses
    but does not apply — those lines are computed on the state form itself.
    ``exemption_credits`` (Phase K JK28) holds a state's per-person CREDITS
    against tax — California's Form 540 lines 7-11 and 32-33 — which the op
    applies past the tax line when the caller passes their counts.
    ``notes`` carries the pack's disclosures (county/city add-on taxes not
    modeled, tax-table mandates, surcharges/recaptures outside the schedule,
    PA's eight-class no-deduction system, ...) and the calc op quotes them in
    its work string.
    """

    model_config = ConfigDict(extra="forbid")

    citation: Citation
    flat_rate: Decimal | None = Field(
        default=None,
        description="The flat rate as an exact decimal fraction, e.g. 0.0495; null for graduated states.",
    )
    brackets: dict[FilingStatus, list[StateRateBracket]] | None = Field(
        default=None,
        description="Per-filing-status ordered marginal brackets, copied exactly from the published "
        "2023 rate schedule; null for flat-rate states. Qualifying surviving spouse resolves to the "
        "married_filing_jointly schedule in calc.",
    )
    base: StateTaxBase = Field(
        description="Which figure the state's form starts from: federal_agi, federal_taxable_income, "
        "state_gross_income (PA-style own-class income, never federal AGI), or state_taxable_income "
        "(the form's own taxable-income line — used when the state's deductions are income-dependent "
        "and must be computed on the form)."
    )
    tax_line: str = Field(description="The state form's tax line, quoted from the cited instructions/form.")
    exemptions: dict[str, StateExemption] = Field(
        default_factory=dict,
        description="Verified exemption kinds by snake_case key; calc applies only 'personal' and 'dependent'.",
    )
    standard_deduction: dict[FilingStatus, int] | None = Field(
        default=None,
        description="Per-filing-status standard deduction where the state has one (NC/KY/AZ); None otherwise.",
    )
    notes: list[str] = Field(
        default_factory=list,
        description="Cited disclosures/quirks the calc op must surface (not-modeled add-ons, special rules).",
    )
    exemption_credits: StateExemptionCredits | None = Field(
        default=None,
        description="Per-person exemption CREDITS against tax (CA 2023-2025 Form 540 lines 7-11, 32-33; for 2025 "
        "also AR, DE, IA, NE and OR), applied by calc.state_tax past the tax line when the caller passes "
        "exemption_credit_counts; null = none modeled.",
    )

    _coerce_rate = field_validator("flat_rate", mode="before")(_as_exact_decimal)

    @model_validator(mode="after")
    def _check_params(self) -> "StateTaxParams":
        if (self.flat_rate is None) == (self.brackets is None):
            raise ValueError(
                "tax must set exactly ONE of flat_rate (flat-rate state) or brackets (graduated state) — "
                f"got flat_rate={self.flat_rate!r}, brackets={'set' if self.brackets is not None else None!r}"
            )
        if self.flat_rate is not None and not (Decimal("0") < self.flat_rate < Decimal("1")):
            raise ValueError(
                f"tax.flat_rate must be a fraction strictly between 0 and 1 (e.g. 0.0495 for 4.95%), "
                f"got {self.flat_rate} — copy the exact decimal from the state instructions"
            )
        if self.brackets is not None:
            missing = [s for s in FILING_STATUSES if s not in self.brackets]
            if missing:
                raise ValueError(
                    f"tax.brackets must define all four filing statuses; missing: {', '.join(missing)} — "
                    f"copy each status's published 2023 schedule (duplicate a shared schedule per status "
                    f"rather than omitting one)"
                )
            for status, brackets in self.brackets.items():
                if not brackets:
                    raise ValueError(f"tax.brackets['{status}'] is empty — add the published brackets")
                if brackets[0].over != 0:
                    raise ValueError(
                        f"tax.brackets['{status}']: the first bracket must start at over=0, "
                        f"got over={brackets[0].over}"
                    )
                if all(b.rate == 0 for b in brackets):
                    raise ValueError(
                        f"tax.brackets['{status}']: every rate is 0 — a no-income-tax state ships no tax "
                        f"block at all (see knowledge/states/no_income_tax.yaml)"
                    )
                for i, bracket in enumerate(brackets):
                    is_last = i == len(brackets) - 1
                    if is_last and bracket.but_not_over is not None:
                        raise ValueError(
                            f"tax.brackets['{status}']: the last bracket must have but_not_over: null "
                            f"(the published top row has no upper bound)"
                        )
                    if not is_last:
                        if bracket.but_not_over is None:
                            raise ValueError(
                                f"tax.brackets['{status}']: bracket {i} has but_not_over: null but is not "
                                f"the last bracket — only the top bracket is unbounded"
                            )
                        nxt = brackets[i + 1]
                        if nxt.over != bracket.but_not_over:
                            raise ValueError(
                                f"tax.brackets['{status}']: bracket {i + 1} must start exactly where "
                                f"bracket {i} ends (over={bracket.but_not_over}), got over={nxt.over} — "
                                f"brackets must be contiguous with no gaps or overlaps"
                            )
        bad_keys = [k for k in self.exemptions if not _STATE_EXEMPTION_KEY_RE.fullmatch(k)]
        if bad_keys:
            raise ValueError(
                f"tax.exemptions keys must be lowercase snake_case identifiers (personal, dependent, "
                f"age_65, blind, ...), got {bad_keys}"
            )
        if self.standard_deduction is not None:
            missing = [s for s in FILING_STATUSES if s not in self.standard_deduction]
            if missing:
                raise ValueError(
                    f"tax.standard_deduction must define all four filing statuses; missing: "
                    f"{', '.join(missing)} — copy each amount from the state's published chart "
                    f"(qualifying surviving spouse resolves to the married_filing_jointly column in calc)"
                )
            bad = {s: v for s, v in self.standard_deduction.items() if v <= 0}
            if bad:
                raise ValueError(f"tax.standard_deduction amounts must be positive whole dollars, got {bad}")
        return self


class ConvenienceRule(BaseModel):
    """A state's convenience-of-the-employer wage-sourcing rule, as CITED data.

    The remote-work trap H3 wired into ``state_scope``: some states source a
    nonresident's remote-work wages to the EMPLOYER's location unless the
    out-of-state work is a NECESSITY of the job. Until 2026-08-10 the scope
    answer could only say "verify at the DOR"; a pack that carries this block
    upgrades the warning to the state's actual rule with its citation. The
    rule text is verbatim-verified from the named authority — never edit the
    summary without re-verifying against the citation.
    """

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(description="The operative sourcing rule, faithful to the cited authority.")
    trigger: str = Field(description="When the rule applies (e.g. NY: assigned/primary office at a bona fide employer office in-state).")
    exceptions: str = Field(
        default="",
        description="The outs the authority itself names (bona fide employer office factors, requirement-of-employment, day/dollar thresholds).",
    )
    citation: Citation


# ── State adjustments and assembly (Phase K-W JW2b, 2026-11-16) ───────────────────────────────────────────────────
#
# The first end-to-end walkthrough (finding P1-08) prepared a California return whose numbers came out right only
# because the agent read the FTB booklet itself: the California pack carried no word of the Schedule CA (540) entries
# a health savings account needs, and calc.state_tax took California AGI from the caller without saying what it must
# include. Finding P1-03: file_and_pay gave every state the same one-line assembly step, so the California checklist
# never said when to attach the federal return. Both are cited, optional blocks: a pack without them loads and
# behaves exactly as before. Every line number and column lives in the pack (P-015: no form line typed into engine
# text), and each entry carries the source's words.

StateAdjustmentEffect = Literal["raises_state_agi", "lowers_state_agi", "figured_on_schedule", "itemized_deduction"]
_ADJUSTMENT_ROLE = Literal["resident", "part_year", "nonresident"]


class StateAdjustmentItem(BaseModel):
    """One entry of a state's federal-to-state adjustment schedule, as the state's instructions direct it."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="Stable name, unique in the block.")
    subject: str = Field(description="What the entry is for, e.g. 'Employer HSA contribution (W-2 box 12, code W)'.")
    part: str = Field(description="Where on the schedule, e.g. 'Part I, Section A'.")
    line: str = Field(description="The schedule line the instructions name, e.g. '1h'.")
    column: str | None = Field(
        default=None, description="The column the instructions name ('B', 'C'); None when they name none."
    )
    effect: StateAdjustmentEffect = Field(
        description="What the entry does to the state AGI line, read off the schedule's arithmetic (the column alone "
        "is not the direction: a subtraction-column entry on an adjustments-to-income line raises the AGI)."
    )
    quote: str = Field(description="The instructions' own words for the entry.")
    pinpoint: str = Field(description="Page and line heading the quote was read under.")
    tags: list[str] = Field(default_factory=list, description="Subjects a consumer selects entries by, e.g. 'hsa'.")

    @model_validator(mode="after")
    def _column_matches_effect(self) -> StateAdjustmentItem:
        if self.effect == "figured_on_schedule":
            if self.column is not None:
                raise ValueError(f"adjustments item {self.id}: figured_on_schedule names no column; drop `column`")
        elif self.column is None:
            raise ValueError(f"adjustments item {self.id}: effect {self.effect} needs the `column` the source names")
        return self


class StateAdjustments(BaseModel):
    """A state's adjustment-schedule entries the walkthrough found missing (JW2b): line, column, effect and quote each.

    Not exhaustive: ``scope`` says which entries the block carries and where the rest are. ``roles`` limits it to the
    filers whose schedule was read (California: the resident Schedule CA (540), not the 540NR's).
    """

    model_config = ConfigDict(extra="forbid")

    form: str = Field(description="The state return the schedule attaches to, e.g. '540'.")
    schedule: str = Field(description="The adjustment schedule, e.g. 'Schedule CA (540)'.")
    roles: list[_ADJUSTMENT_ROLE] = Field(min_length=1, description="The filing roles whose schedule was read.")
    agi_line: str = Field(description="The state AGI line on the return, e.g. '17'.")
    scope: str = Field(description="Which entries the block carries, and where the others are.")
    mechanics: list[str] = Field(
        default_factory=list, description="The schedule's own words for how its columns reach the return."
    )
    items: list[StateAdjustmentItem] = Field(min_length=1)
    citation: Citation
    citations: list[Citation] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ids_unique(self) -> StateAdjustments:
        ids = [item.id for item in self.items]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"adjustments: item id(s) {dupes} used twice")
        return self

    def _effect_text(self, item: StateAdjustmentItem, st: str) -> str:
        return {
            "raises_state_agi": f"raises {st} AGI",
            "lowers_state_agi": f"lowers {st} AGI",
            "figured_on_schedule": "the amount is figured as the quote directs",
            "itemized_deduction": f"an itemized-deduction entry, not part of {st} AGI",
        }[item.effect]

    def entry_text(self, item: StateAdjustmentItem, st: str, *, quoted: bool) -> str:
        """One entry: subject, where it goes, what it does, and (``quoted``) the source's words with the pinpoint."""
        where = f"{self.schedule}, {item.part}, line {item.line}" + (f", column {item.column}" if item.column else "")
        text = f"{item.subject}: {where} ({self._effect_text(item, st)})"
        return f"{text}. {item.quote} ({item.pinpoint})" if quoted else text

    def tagged(self, tag: str) -> list[StateAdjustmentItem]:
        return [item for item in self.items if tag in item.tags]

    def scope_warning(self, st: str, year: int) -> str:
        """state_scope's line: every entry with its quote, the schedule's mechanics, and the block's scope."""
        entries = " ".join(f"({n}) {self.entry_text(item, st, quoted=True)}" for n, item in enumerate(self.items, 1))
        return (
            f"{st} adjustments ({self.schedule}, verified on the {year} {self.schedule} instructions): {st} AGI, Form "
            f"{self.form} line {self.agi_line}, is federal AGI with these entries applied wherever they apply to "
            f"the filer. {entries} How the columns reach Form {self.form}: {' '.join(self.mechanics)} {self.scope}"
        )

    def base_text(self, st: str, year: int) -> str:
        """calc.state_tax's line: what the AGI it is given must already carry (no quotes; state_scope has them).

        An itemized-deduction entry is left out: it is not part of the AGI the op starts from.
        """
        entries = "; ".join(
            self.entry_text(item, st, quoted=False) for item in self.items if item.effect != "itemized_deduction"
        )
        return (
            f"{st} AGI (Form {self.form} line {self.agi_line}) must already carry the {self.schedule} entries that "
            f"apply, including (verified on the {year} {self.schedule} instructions): {entries}. {self.scope} "
            f"[{self.citation.source.strip()} — {self.citation.url}]"
        )


class StateFederalCopyRule(BaseModel):
    """When the state return must carry a copy of the federal return: the state's question, word for word.

    file_and_pay answers it from the federal item in the same manifest: the federal return's attached forms, less
    the ones the question names as not counting (``not_counted``), decide it.
    """

    model_config = ConfigDict(extra="forbid")

    notice: str | None = Field(default=None, description="What the return itself prints about it, verbatim.")
    question: str = Field(description="The state's question, verbatim.")
    if_no: str = Field(description="The state's direction for a No, verbatim.")
    if_yes: str = Field(description="The state's direction for a Yes, verbatim.")
    exception: str | None = Field(default=None, description="An exception the manifest cannot decide, verbatim.")
    federal_forms: list[str] = Field(min_length=1, description="The federal returns the question names, e.g. '1040'.")
    not_counted: list[str] = Field(
        default_factory=list, description="Attachments the question excepts, e.g. 'Schedule A', as the source names them."
    )
    pinpoint: str


class StateAssembly(BaseModel):
    """How a state return is put together (JW2b, finding P1-03): file_and_pay's assembly lines for this state.

    ``lines`` each quote the source; ``federal_copy`` is the federal-return rule file_and_pay decides per filing. A
    state pack without the block keeps the generic assembly line.
    """

    model_config = ConfigDict(extra="forbid")

    form: str = Field(description="The return the lines are for, e.g. '540'.")
    lines: list[str] = Field(min_length=1, description="The assembly steps, in order, each quoting its source.")
    federal_copy: StateFederalCopyRule | None = None
    citation: Citation
    citations: list[Citation] = Field(default_factory=list)


class StateSourceEntry(BaseModel):
    """One row of a state pack's ``sources`` table (Phase K JK20, 2026-10-24).

    A distinct (registry topic, url) the pack cites inline, with every distinct inline description of it. The source
    registry is built from these rows (taxfill_core.state_sources.state_block), so a citation outlives the block that
    carried it. Generated once by scripts/hoist_state_sources.py; a new citation goes inline AND here.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        pattern=r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$",
        description="Short stable name, unique in the pack, e.g. 'forms-1' (<topic prefix>-<n>).",
    )
    topic: str = Field(description="The registry topic: a BLOCK_TO_TOPIC value or FALLBACK_TOPIC (state_sources).")
    url: str = Field(description="Official document URL (.gov / state .us only), as the inline citations give it.")
    descriptions: list[str] = Field(
        min_length=1,
        description="Each distinct inline `source` text for this (topic, url), verbatim, first-cited first.",
    )

    @field_validator("topic")
    @classmethod
    def _known_topic(cls, value: str) -> str:
        from taxfill_core.state_sources import BLOCK_TO_TOPIC, FALLBACK_TOPIC  # state_sources imports this module

        known = sorted(set(BLOCK_TO_TOPIC.values()) | {FALLBACK_TOPIC})
        if value not in known:
            raise ValueError(f"sources topic {value!r} is not a registry topic; use one of {known}")
        return value

    @field_validator("url")
    @classmethod
    def _url_is_gov(cls, value: str) -> str:
        return validate_gov_url(value)

    @field_validator("descriptions")
    @classmethod
    def _descriptions_non_empty(cls, value: list[str]) -> list[str]:
        if any(not text.strip() for text in value):
            raise ValueError("every sources description must be non-empty: copy the inline citation's `source` text")
        return value


class StateKnowledge(BaseModel):
    """One ``knowledge/states/<st>/<year>.yaml`` — a state's filing knowledge.

    Unlike the federal :class:`KnowledgePack`, a state pack has NO mandatory
    ``tax`` computation block: the OPTIONAL typed :class:`StateTaxParams`
    ships only for the states whose tax line calc.state_tax computes
    (Phase G item G4 — flat-rate first tranche IL/PA/IN/MI/NC/CO/KY/AZ, then
    the graduated-bracket second tranche); everywhere else
    scoping, rules, credits, and logistics are the pack's job. Extra cited
    blocks (residency, credits, mailing_addresses, payment, deadlines,
    filing_requirement, forms) are allowed and grow per state. None is required:
    Phase K JK22 (2026-10-24) dropped the never-read ones (residency,
    filing_requirement, starts_from, credit amount/income limit fields) from the
    TY2025 packs, whose ``sources`` table keeps their citations; TY2023/2024 keep them.

    The one firm, typed contract is ``conforms_to_federal_treaties`` — California
    does NOT, so a treaty-exempt-federally amount is still taxable to CA, which
    must never be silently assumed.
    """

    model_config = ConfigDict(extra="allow")

    jurisdiction: str
    tax_year: int = Field(ge=1990, le=2100)
    income_tax: bool = Field(default=True, description="Whether the state levies a broad personal income tax.")
    conforms_to_federal_treaties: bool = Field(
        description="False means federal treaty-exempt income is still taxable by this state (e.g. California)."
    )
    citation: Citation | None = None
    # Phase G item G4: income-tax computation data — flat-rate states via flat_rate,
    # graduated states via per-status brackets, both two-pass verified. COMPLETE for
    # all 42 income-tax jurisdictions in 2023 and 2024, and 41 of 42 in 2025 (RI
    # pending). Stays Optional so an in-flight or future-year pack still loads;
    # calc.state_tax raises a prescriptive error naming the shipped states when a
    # pack lacks the block.
    tax: StateTaxParams | None = Field(
        default=None,
        description="Tax computation block (flat rate or graduated brackets, base, exemptions, "
        "standard deduction); None = state tax math is not shipped for this state/year.",
    )
    effective_law_changes: list[EffectiveLawChange] = Field(
        default_factory=list,
        description="Enacted-law deltas relevant to this filing year (DEV_PLAN §7.2), each cited with status.",
    )
    law_changes_checked: LawChangesChecked | None = Field(
        default=None,
        description="JS2: which section of which booklet the law-change sweep read, and when; required when the "
        "list above is empty on a TY2024+ pack.",
    )
    convenience_rule: ConvenienceRule | None = Field(
        default=None,
        description="The state's convenience-of-the-employer wage-sourcing rule, cited; None = no rule "
        "researched for this state/year (state_scope falls back to the generic verify-at-DOR warning).",
    )
    adjustments: StateAdjustments | None = Field(
        default=None,
        description="JW2b: cited federal-to-state adjustment entries (line, column, effect, quote) that state_scope "
        "names and calc.state_tax's work says the base must carry; None = none researched for this state/year.",
    )
    assembly: StateAssembly | None = Field(
        default=None,
        description="JW2b: the state's cited assembly steps and federal-copy rule for file_and_pay; None = the "
        "generic assembly line.",
    )
    sources: list[StateSourceEntry] = Field(
        default_factory=list,
        description="Phase K JK20: the pack's citation table, one row per distinct (registry topic, url) of its .gov "
        "inline citations; the source registry is built from it when present. Empty on TY2023 / TY2024 packs.",
    )

    # Phase K JK24 (2026-10-24): a schema v2 pack loads as this v1 projection (what today's consumers read); the
    # validated v2 model it was built from rides here, None for a v1 pack. See :attr:`schema_v2`.
    _v2: object | None = PrivateAttr(default=None)

    @property
    def schema_v2(self):
        """The :class:`taxfill_core.knowledge_v2.StateKnowledgeV2` this pack was projected from, or None (a v1 pack)."""
        return self._v2

    @model_validator(mode="after")
    def _sources_rows_are_unique(self) -> StateKnowledge:
        check_sources_rows(self.sources)
        return self

    @field_validator("jurisdiction")
    @classmethod
    def _check_state_jurisdiction(cls, value: str) -> str:
        return check_state_jurisdiction(value)


def check_sources_rows(rows: list[StateSourceEntry]) -> None:
    """A ``sources`` table names each row once: no id twice, no (topic, url) twice (v1 and v2 packs)."""
    seen_ids: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    for row in rows:
        if row.id in seen_ids:
            raise ValueError(f"sources: id {row.id!r} is used twice; give each row its own id")
        if (row.topic, row.url) in seen_pairs:
            raise ValueError(f"sources: ({row.topic}, {row.url}) has two rows; merge their descriptions into one row")
        seen_ids.add(row.id)
        seen_pairs.add((row.topic, row.url))


def check_state_jurisdiction(value: str) -> str:
    if not value.startswith("states/") or not _JURISDICTION_RE.fullmatch(value):
        raise ValueError(
            f"state knowledge jurisdiction must be 'states/<two-letter lowercase code>' (e.g. 'states/ca'), got {value!r}"
        )
    return value


# Phase K JK24 (2026-10-24): the state knowledge schema versions. A pack without ``schema_version`` (or with 1) is v1;
# 2 is the pointer-first v2 shape (taxfill_core.knowledge_v2). TY2023 and TY2024 are frozen in v1 and never migrate.
STATE_SCHEMA_VERSIONS = (1, 2)
STATE_V2_FIRST_TAX_YEAR = 2025


def _read_state_pack(state: str, year: int, base_dir: str | Path | None) -> tuple[dict, int, str]:
    """The pack's raw mapping, its schema version and its display path (shared by both loaders)."""
    state = state.lower()
    if not re.fullmatch(r"[a-z]{2}", state):
        raise ValueError(f"state must be a two-letter lowercase code (e.g. 'ca'), got {state!r}")
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    path = base / "states" / state / f"{year}.yaml"
    if not path.is_file():
        raise FileNotFoundError(
            f"no state knowledge pack for '{state}', tax year {year} — looked for {display_path(path, base)}. "
            f"State packs ship per dev plan section 6 (CA first); resolve any figure from the state DOR "
            f"(.gov) and cite it — never invent a state rule or amount."
        )
    shown = display_path(path, base)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{shown}: a state knowledge pack must be a YAML mapping, got {type(raw).__name__}")
    version = raw.get("schema_version", 1)
    # bool is an int subclass: `schema_version: true` must not read as version 1
    if type(version) is not int or version not in STATE_SCHEMA_VERSIONS:
        raise ValueError(
            f"{shown}: schema_version {version!r} is not a state knowledge schema this engine reads — write "
            f"`schema_version: 2` for the pointer-first shape (taxfill_core.knowledge_v2, TY{STATE_V2_FIRST_TAX_YEAR}+), "
            f"or leave the key out for v1"
        )
    if version == 2 and year < STATE_V2_FIRST_TAX_YEAR:
        raise ValueError(
            f"{shown}: TY{year} state packs are frozen in schema v1 (Phase K: TY2023 and TY2024 never migrate), so "
            f"schema_version 2 is refused here — remove `schema_version` and write the v1 shape, or put v2 content "
            f"in a TY{STATE_V2_FIRST_TAX_YEAR}+ pack"
        )
    return raw, version, shown


def _check_pack_path(pack, state: str, year: int, shown: str) -> None:
    if pack.jurisdiction != f"states/{state}" or pack.tax_year != year:
        raise ValueError(
            f"{shown}: file declares jurisdiction '{pack.jurisdiction}', tax_year {pack.tax_year} but was loaded "
            f"as state '{state}', year {year} — fix the file or move it to knowledge/states/{state}/{year}.yaml"
        )


def load_state_knowledge(
    state: str,
    year: int,
    base_dir: str | Path | None = None,
) -> StateKnowledge:
    """Load ``<base_dir>/states/<state>/<year>.yaml`` as a :class:`StateKnowledge`.

    Dual-version (Phase K JK24): a v1 pack (no ``schema_version``, or 1) validates as :class:`StateKnowledge`
    directly; a v2 pack (``schema_version: 2``) validates as
    :class:`taxfill_core.knowledge_v2.StateKnowledgeV2` and is returned as its v1 projection, the
    StateKnowledge every consumer reads today, with the v2 model on ``.schema_v2``. Use
    :func:`load_state_knowledge_v2` to read the v2 model itself.

    Args:
        state: two-letter lowercase code, e.g. ``'ca'``.
        year: tax year.
        base_dir: defaults to the repo's ``knowledge/`` directory.

    Raises:
        ValueError: bad state code, a pack whose declared jurisdiction/year disagrees with its path, an
            unknown ``schema_version``, or ``schema_version: 2`` on a frozen TY2023/TY2024 pack.
        FileNotFoundError: no pack for that state/year (lists the freshness path).
    """
    state = state.lower()
    raw, version, shown = _read_state_pack(state, year, base_dir)
    if version == 2:
        from taxfill_core.knowledge_v2 import StateKnowledgeV2  # knowledge_v2 imports this module

        v2 = StateKnowledgeV2.model_validate(raw)
        _check_pack_path(v2, state, year, shown)
        return v2.to_v1()
    raw.pop("schema_version", None)
    pack = StateKnowledge.model_validate(raw)
    _check_pack_path(pack, state, year, shown)
    return pack


def load_state_knowledge_v2(state: str, year: int, base_dir: str | Path | None = None):
    """Load a ``schema_version: 2`` state pack as :class:`taxfill_core.knowledge_v2.StateKnowledgeV2` (Phase K JK24).

    For consumers written against v2. A v1 pack is refused with the way forward: today's consumers read every pack
    through :func:`load_state_knowledge`, and JK26 migrates TY2025 to v2.
    """
    state = state.lower()
    raw, version, shown = _read_state_pack(state, year, base_dir)
    if version != 2:
        raise ValueError(
            f"{shown}: a schema v1 state pack — read it with load_state_knowledge (TY2025 migrates to v2 in "
            f"Phase K JK26; TY2023 and TY2024 stay v1)"
        )
    from taxfill_core.knowledge_v2 import StateKnowledgeV2

    v2 = StateKnowledgeV2.model_validate(raw)
    _check_pack_path(v2, state, year, shown)
    return v2


# ── Treaty knowledge (Phase G item G1) ────────────────────────────────────────
#
# Per-country income-tax-treaty benefit parameters for individual NRA filers,
# under ``knowledge/treaties/<country>.yaml``. Dollar amounts are TREATY-FIXED
# (written into the treaty text, never inflation-indexed), so treaty packs are
# per-country, not per-year. Consumed by :func:`taxfill_core.calc.treaty_benefit`,
# which VALIDATES articles/limits — final eligibility judgment stays with the
# agent (each pack carries a top-level ``disclaimer`` saying exactly what the
# engine does not check).


class TreatyStudentArticle(BaseModel):
    """The treaty's student/trainee article parameters.

    ``compensation_limit`` is the treaty-fixed USD-per-taxable-year cap on
    exempt personal-services income (China $5,000 / Korea $2,000); ``null``
    means the treaty has NO student dollar exclusion (India/Canada/Mexico —
    India instead gets the Art. 21(2) deduction-parity rule in
    ``special_rule``, and Canada's practical wage relief is the separate
    ``employment_de_minimis`` block).
    """

    model_config = ConfigDict(extra="forbid")

    article: str = Field(description="The student article, e.g. 'Art. 20 (Students and Trainees)'.")
    compensation_limit: int | None = Field(
        default=None,
        gt=0,
        description="Treaty-fixed USD cap on exempt personal-services income per period; null = no dollar exclusion.",
    )
    compensation_limit_period: Literal["per_taxable_year"] | None = Field(
        default=None, description="Period the compensation limit applies to (the shipped treaties are all per taxable year)."
    )
    compensation_limit_ref: str | None = Field(
        default=None, description="Pinpoint reference of the dollar limit, e.g. 'Art. 20(c)'."
    )
    compensation_limit_text: str | None = Field(
        default=None, description="The treaty wording the limit was transcribed from."
    )
    payments_from_abroad_exempt: bool = Field(
        description="Whether payments from abroad for maintenance/education/training are exempt."
    )
    payments_from_abroad_text: str | None = Field(
        default=None, description="The treaty wording, including any source/purpose conditions."
    )
    scholarship_exempt: bool = Field(
        description="Whether scholarship/fellowship grants are exempt as such (independent of foreign source)."
    )
    scholarship_text: str | None = Field(default=None, description="The treaty wording or why there is no grant exclusion.")
    special_rule: str | None = Field(
        default=None,
        description="A benefit that is not a dollar exclusion (India Art. 21(2) standard-deduction parity).",
    )
    time_limit_taxable_years: int | None = Field(
        default=None, gt=0,
        description="The most taxable years from the date of arrival (Korea: 5); null = the treaty counts no years.",
    )
    time_limit_text: str = Field(description="How long the student benefits last, exactly as the treaty states it.")
    saving_clause_exception: bool = Field(
        description="Whether the saving clause excepts this article (benefit can survive becoming a US resident)."
    )
    saving_clause_exception_text: str | None = Field(
        default=None, description="The exception's pinpoint text, including who stays taxable (citizens/immigrants)."
    )
    citation: Citation

    @model_validator(mode="after")
    def _check_limit_fields(self) -> "TreatyStudentArticle":
        if self.compensation_limit is not None and (
            self.compensation_limit_period is None or self.compensation_limit_ref is None
        ):
            raise ValueError(
                "student.compensation_limit requires compensation_limit_period and compensation_limit_ref "
                "(the pinpoint, e.g. 'Art. 20(c)') — transcribe both from the treaty text"
            )
        return self


class TreatyTeacherArticle(BaseModel):
    """The treaty's teacher/professor/researcher article parameters.

    ``retroactive_loss`` is the India trap: when True, exceeding the year
    window loses the exemption for the ENTIRE visit (earlier years included),
    not just the excess years — ``retroactive_loss_text`` carries the Pub 901
    wording. When False the loss is prospective only.
    """

    model_config = ConfigDict(extra="forbid")

    article: str
    years: int = Field(gt=0, description="Length of the exemption window in years.")
    years_basis: str = Field(
        description="How the years are counted (aggregate vs from arrival vs from first visit), per the treaty text."
    )
    retroactive_loss: bool = Field(
        description="True = exceeding the window loses the WHOLE exemption retroactively (India Art. 22)."
    )
    retroactive_loss_text: str | None = Field(
        default=None, description="The authority for the clawback (or for its absence)."
    )
    conditions: str = Field(description="Institution/invitation/public-interest conditions, per the treaty text.")
    saving_clause_exception: bool
    saving_clause_exception_text: str | None = None
    citation: Citation

    @model_validator(mode="after")
    def _check_retroactive_text(self) -> "TreatyTeacherArticle":
        if self.retroactive_loss and not self.retroactive_loss_text:
            raise ValueError(
                "teacher_researcher.retroactive_loss: true requires retroactive_loss_text (the Pub 901 / "
                "treaty wording for the clawback) — a whole-visit exemption loss must carry its authority"
            )
        return self


class TreatyEmploymentDeMinimis(BaseModel):
    """A dependent-personal-services de-minimis rule (Canada Art. XV / Mexico Art. 15).

    ``amount`` is ALL-OR-NOTHING, not a cap: total US employment remuneration
    at or under it is taxable only in the residence state; over it, only the
    ``alternative_test`` (183-day/employer/PE) can exempt the income. ``null``
    means NO dollar threshold exists (Mexico — verified against the full text).
    """

    model_config = ConfigDict(extra="forbid")

    article: str
    amount: int | None = Field(
        default=None, gt=0, description="The all-or-nothing calendar-year threshold; null = no dollar threshold."
    )
    amount_text: str = Field(description="The treaty wording (or the verified absence of any threshold).")
    alternative_test: str = Field(description="The 183-day/employer/permanent-establishment test, per the treaty text.")
    citation: Citation


class TreatyExtraProvision(BaseModel):
    """One additional cited provision (e.g. Korea Art. 21(2)/21(3)) kept as free text."""

    model_config = ConfigDict(extra="forbid")

    name: str
    text: str
    citation: Citation


class TreatyOtherIncomeArticle(BaseModel):
    """The treaty's Other Income article — or its VERIFIED absence (H9/P-005).

    The article that decides whether a US-arising item not covered by any
    named article (the bank-bonus / 1099-MISC box 3 corner) gets a treaty
    rate: in every shipped treaty the answer is NO shelter — China Art. 21(3),
    India Art. 23(3) and Canada Art. XXII(1) carve US-arising items back to
    source-state taxation, Mexico Art. 23 is source-state-only in form, and
    Korea (1976) has no Other Income article at all (Article 4's general
    source rule applies). ``article: null`` therefore means VERIFIED ABSENT,
    the same convention as ``teacher_researcher: null``. Every ``rule_text``
    is transcribed verbatim from the irs.gov treaty PDF — never edit without
    re-verifying.
    """

    model_config = ConfigDict(extra="forbid")

    article: str | None = Field(
        description="e.g. 'Art. 21 (Other Income)'; None = the treaty verifiably has NO other-income article."
    )
    rule_text: str = Field(
        description="Verbatim operative rule from the treaty text (or, for a missing article, the verified statement of what applies instead)."
    )
    us_source_other_income_taxable_by_us: bool = Field(
        description="The Schedule NEC punchline: True when the article (or its absence) leaves the US free "
        "to tax US-arising other income of a treaty-country resident — i.e. NO treaty rate reduction."
    )
    notes: str = ""
    citation: Citation


class TreatyKnowledge(BaseModel):
    """One ``knowledge/treaties/<country>.yaml`` — a treaty's benefit parameters.

    ``disclaimer`` is mandatory: it states that eligibility depends on facts
    the engine checks only partially (visa category/period, purpose of visit,
    prior residence) plus the saving-clause analysis — the calc op validates
    articles and dollar limits, and the final judgment stays with the agent.
    ``teacher_researcher: null`` is a real, verified shape (Canada/Mexico have
    NO teacher/professor article), not missing data.
    """

    model_config = ConfigDict(extra="allow")

    country: str
    treaty: str = Field(description="The treaty's identity: signing place/date and protocols.")
    disclaimer: str
    citation: Citation = Field(description="Top-level citation to the treaty document itself (irs.gov PDF).")
    student: TreatyStudentArticle | None = None
    teacher_researcher: TreatyTeacherArticle | None = None
    employment_de_minimis: TreatyEmploymentDeMinimis | None = None
    other_income: TreatyOtherIncomeArticle | None = Field(
        default=None,
        description="The Other Income article (or its verified absence); None = not researched for this pack.",
    )
    extra_provisions: list[TreatyExtraProvision] = Field(default_factory=list)
    notes: str | None = None

    @field_validator("country")
    @classmethod
    def _check_country(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z][a-z_]*", value):
            raise ValueError(
                f"treaty country must be a lowercase snake_case key matching the filename "
                f"(e.g. 'china', 'korea'), got {value!r}"
            )
        return value


# Common alternative names normalized onto the shipped file keys.
_TREATY_COUNTRY_ALIASES = {
    "peoples_republic_of_china": "china",
    "people_s_republic_of_china": "china",
    "pr_china": "china",
    "prc": "china",
    "south_korea": "korea",
    "republic_of_korea": "korea",
    "korea_south": "korea",
    "republic_of_india": "india",
    "bharat": "india",
}


def normalize_treaty_country(country: str) -> str:
    """Normalize a country name to its treaty-pack key: lowercase snake_case plus aliases."""
    key = re.sub(r"[^a-z0-9]+", "_", country.strip().lower()).strip("_")
    return _TREATY_COUNTRY_ALIASES.get(key, key)


def list_treaty_countries(base_dir: str | Path | None = None) -> list[str]:
    """The treaty-pack country keys shipped under ``<base_dir>/treaties/``."""
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    treaties = base / "treaties"
    if not treaties.is_dir():
        return []
    return sorted(p.stem for p in treaties.glob("*.yaml"))


def load_treaty(country: str, base_dir: str | Path | None = None) -> TreatyKnowledge:
    """Load ``<base_dir>/treaties/<country>.yaml`` as a :class:`TreatyKnowledge`.

    ``country`` is normalized (case/spacing/aliases: 'South Korea' -> 'korea',
    'PRC' -> 'china'). ``base_dir`` defaults to the repo's ``knowledge/``
    directory (or the wheel-staged copy), like :func:`load_knowledge`.

    Raises:
        FileNotFoundError: no pack for that country, listing the shipped
            countries and the freshness path (never invent a treaty amount).
        ValueError: non-mapping YAML or a pack whose declared country
            disagrees with its filename.
        pydantic.ValidationError: the pack violates the schema (including the
            gov-host citation rule).
    """
    key = normalize_treaty_country(str(country))
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    path = base / "treaties" / f"{key}.yaml"
    if not path.is_file():
        available = list_treaty_countries(base)
        raise FileNotFoundError(
            f"no treaty knowledge pack for country {country!r} — looked for {display_path(path, base)}. "
            f"Shipped treaty countries: {', '.join(available) if available else '(none)'}. "
            f"For any other treaty country, resolve the article and limits from the official treaty "
            f"text and Pub 901 via get_sources (irs.gov only), cite them, and decide the position with "
            f"the user — never invent a treaty amount or article."
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(
            f"{display_path(path, base)}: a treaty knowledge pack must be a YAML mapping, got {type(raw).__name__} — "
            f"see knowledge/treaties/china.yaml for the schema"
        )
    pack = TreatyKnowledge.model_validate(raw)
    if pack.country != key:
        raise ValueError(
            f"{display_path(path, base)}: file declares country '{pack.country}' but was loaded as '{key}' — fix the file's "
            f"country field or move it to knowledge/treaties/{pack.country}.yaml"
        )
    return pack
