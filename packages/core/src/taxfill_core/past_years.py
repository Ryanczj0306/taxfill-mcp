"""Rules of past tax years that the estimate names, with the most they can bring, and does not count (read 2026-12-24).

What they bring depends on something the profile does not hold. ``_price`` in estimate.py takes one of them as if it applied
in full (``FilerFacts.past`` and ``FilerFacts.earned_2019``); the difference to the result is the amount in the sentence.

* The recovery rebate credit of 2020 and 2021, the stimulus payments that somebody never got (IRC 6428, 6428A, 6428B;
  Instructions for Form 1040 (2020) and (2021), line 30 with its worksheet).
* What somebody earned in 2019, for the earned income credit of 2020 and 2021 and the additional child tax credit of 2020
  (Pub. L. 116-260, div. EE, sec. 211; Pub. L. 117-2, sec. 9626; the same instructions, lines 27 and 28).
* Unemployment pay of 2020: $10,200 for each person is not taxed when the income without it is under $150,000 (IRC 85(c); the
  Unemployment Compensation Exclusion Worksheet in the instructions of 2020).
* The advance payments of the child tax credit of 2021 (IRC 24(j), 7527A; Schedule 8812 (2021), Part III).
* Social security benefits that were paid for an earlier year: the lump-sum election (IRC 86(e); Pub. 915). Every year.
* The last day to claim a refund (IRC 6511(a) and (b)(2), 6513(b)).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core.calc import irs_round
from taxfill_core.knowledge import load_knowledge

__all__ = ["BENEFITS", "REBATE", "UNEMPLOYMENT", "advance_note", "last_day", "notes", "recovery_rebate", "tax_at_the_trust_rates",
           "untaxed_unemployment"]

REBATE, UNEMPLOYMENT, BENEFITS = "recovery_rebate", "unemployment", "earlier_benefits"

# For each payment what it was for a filer and for a child under 17, in 2021 for a dependent of any age. The income over the
# limit takes 5% off each payment of 2020, and in 2021 brings the credit to zero within a fifteenth of the limit.
_PAYMENTS = {2020: ((1_200, 500), (600, 600)), 2021: ((1_400, 1_400),)}
_LIMITS = {"married_filing_jointly": 150_000, "qualifying_surviving_spouse": 150_000, "head_of_household": 112_500}
_LIMIT = 75_000
_UNTAXED, _UNTAXED_UNDER = 10_200, 150_000
_ANY_AMOUNT = 10**6


def recovery_rebate(year: int, status: str, agi: int, filers: int, persons: int) -> int:
    """The credit of a return with ``filers`` and ``persons`` who have a Social Security number, with no payment received."""
    limit = _LIMITS.get(status, _LIMIT)
    over, span = max(0, agi - limit), limit // 15
    whole = [own * filers + each * persons for own, each in _PAYMENTS[year]]
    if year == 2021:
        return irs_round(Decimal(whole[0]) * max(0, span - over) / span)
    return sum(max(0, payment - irs_round(Decimal(over) / 20)) for payment in whole) if filers else 0


def tax_at_the_trust_rates(own_tax: int, taxable: int, net: int, preferential: int, status: str, knowledge_dir=None) -> int:
    """Form 8615 of 2019 without the choice of the parents' rate: "all net unearned income over a threshold amount of $2,200
    for 2019 will be taxed using the brackets and rates for estates and trusts" (Instructions, Rev. 01-2020; IRC 1(j)(4),
    repealed from 2020). The rest of the taxable income keeps the filer's own rates and moves every limit up (2019 Line 7 Tax
    Computation Worksheet). ``net``: that income over the threshold."""
    rest = taxable - net
    ordinary = max(0, taxable - preferential)

    low = min(ordinary, rest + 2_600)
    own_rates = load_knowledge("federal", 2019, base_dir=knowledge_dir).tax.rate_schedules.schedules[status]
    tax = sum((row.rate * max(0, min(low, row.but_not_over or low) - row.over) for row in own_rates), Decimal(0)) + sum(
        Decimal(rate) * max(0, min(ordinary, rest + upper) - max(low, rest + lower))
        for lower, upper, rate in ((2_600, 9_300, "0.24"), (9_300, 12_750, "0.35"), (12_750, _ANY_AMOUNT * 100, "0.37")))
    # Qualified dividends and long-term gain on top: 0% up to 2,650, 15% up to 12,950, then 20%.
    tax += sum(Decimal(rate) * max(0, min(taxable, rest + upper) - max(ordinary, rest + lower))
               for lower, upper, rate in ((2_650, 12_950, "0.15"), (12_950, _ANY_AMOUNT * 100, "0.20")))
    return max(own_tax, irs_round(tax))


def untaxed_unemployment(agi: int, pay: Sequence[int], couple: bool) -> int:
    """How much of each person's unemployment ``pay`` leaves the income of 2020. ``couple``: one amount for two people."""
    if agi - sum(pay) >= _UNTAXED_UNDER:
        return 0
    return sum(min(amount, _UNTAXED * (1 + couple)) for amount in pay)


def last_day(year: int, deadlines: Any, today: date) -> str | None:
    """In words that the time to claim a refund is over, None while it runs."""
    from taxfill_core.file_and_pay import _refund_window_expiry  # noqa: PLC0415 - only for years that are long over

    window = getattr(deadlines, "refund_statute_of_limitations", None)
    if window is None or today.year - year <= window.years_from_filing:
        return None
    last = date.fromisoformat(_refund_window_expiry(year, deadlines.filing_due_date, window.years_from_filing))
    if today <= last:
        return None
    return (f"The time to claim a refund for {year} is over: in general the last day was {last:%B} {last.day}, {last.year} (IRC "
            "6511). A later claim counts only in special cases, for example when you filed with an extension or paid tax in the "
            "last two years.")


def advance_note(ages: Sequence[int]) -> str | None:
    """What the advance payments of 2021 do to a result that holds the whole child tax credit, for children of these ages. They
    come off the credit, and what is more than the credit is owed (Schedule 8812 (2021), Part III)."""
    most = sum(1_800 if age < 6 else 1_500 for age in ages if 0 <= age < 18)
    if not most:
        return None
    return (f"Take off this result what the IRS paid you from July to December 2021 as advance child tax credit (Letter 6419): up to "
            f"${most:,} for the children recorded here. The estimate counts the whole credit of 2021. If you were paid more than "
            "the credit, you owe the difference too, unless the repayment protection covers it (Schedule 8812 (2021), Part III). "
            "The credit is $3,600 for a child under 6 and $3,000 for one under 18, less at higher incomes. The estimate assumes "
            "that you lived in the United States for more than half of 2021.")


def notes(
    year: int, facts: Any, point: Any, price: Callable[[Any], Any], other_income: int, eitc: Mapping[str, Any] | None,
) -> list[str]:
    """One sentence for each rule that can bring something on the return at ``point``. ``price`` is that return on other
    facts, ``eitc`` the year's block of the earned income credit."""
    def more(**rule: Any) -> int:
        return price(facts._replace(**rule)).bottom - point.bottom

    said = []
    if year in _PAYMENTS and (worth := more(past=REBATE)):
        which = "stimulus payments of 2020" if year == 2020 else "stimulus payment of 2021 (the third one)"
        said.append(f"Not counted here: the {which} that you did not get. You claim that money on this return as the recovery "
                    f"rebate credit: up to ${worth:,}, less what you were paid. It takes a Social Security number valid for work.")
    if year in _PAYMENTS and eitc:
        # One amount of 2019 for both credits: where the earned income credit starts to fall, or any amount for the other one.
        agi = max(line.amount for line in point.lines if line.slot == "agi")
        starts = {row[key] for row in eitc["by_qualifying_children"].values() for key in row if key.startswith("phaseout_begins")}
        if worth := max(more(earned_2019=earned) for earned in (*starts, agi, _ANY_AMOUNT)):
            credits, law = ("earned income credit and the additional child tax credit", "116-260, sec. 211") if year == 2020 else (
                "earned income credit", "117-2, sec. 9626")
            said.append(f"Did you earn more in 2019 than in {year}? Then you may use what you earned in 2019 for the {credits} (Pub. "
                        f"L. {law}). This estimate uses what you earned in {year}. The choice can bring up to ${worth:,} more.")
    if year == 2020 and other_income and (worth := more(past=UNEMPLOYMENT)):
        said.append(f"The ${other_income:,} of other income is taxed here in full. If it is unemployment pay, up to ${_UNTAXED:,} "
                    f"for each person is not taxed in 2020 (IRC 85(c)). That can bring up to ${worth:,} more.")
    taxed = sum(line.amount for line in (*point.lines, *point.spouse_lines) if line.slot == "taxable_social_security")
    if taxed and (worth := more(past=BENEFITS)):
        said.append(f"${taxed:,} of the Social Security benefits is taxed here. If a part of them was paid for an earlier year (Form "
                    f"SSA-1099 shows it), less can be taxed: the lump-sum election, Pub. 915. That can bring up to ${worth:,} more.")
    return said
