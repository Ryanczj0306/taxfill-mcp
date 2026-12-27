"""Interest from banks abroad as the web app takes it: two kinds of entry that no U.S. form stands behind, and the rates that
turn them into dollars.

They are no kinds of :data:`taxfill_core.extract.DOC_SPECS`, because there is no paper to read them from: the person copies the
figures out of the bank's app. Amounts are in the currency of the account. No account number is asked for or kept.

Read 2026-12-24: irs.gov, "Yearly average currency exchange rates" (reviewed December 15, 2026); U.S. Treasury, Treasury
Reporting Rates of Exchange, record dates December 31, 2025, March 31, June 30 and September 30, 2026."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from taxfill_core.extract import BoxSpec, DocSpec
from taxfill_core.knowledge import Citation

__all__ = ["CURRENCIES", "DEPOSIT", "INTEREST", "KINDS", "SPECS", "WORLDWIDE", "Rates", "fund_word", "rates", "read_country", "read_currency", "read_day"]

# "Foreign bank" in the name is what intake.py reads as an account abroad.
INTEREST, DEPOSIT = "Foreign bank interest", "Foreign bank deposit"
KINDS = frozenset({INTEREST, DEPOSIT})
_IRS = "https://www.irs.gov/individuals/international-taxpayers/yearly-average-currency-exchange-rates"
_TREASURY = "https://fiscaldata.treasury.gov/datasets/treasury-reporting-rates-exchange/treasury-reporting-rates-of-exchange"


def _box(key: str, label: str, type_: str = "money", required: bool = False) -> BoxSpec:
    return BoxSpec(key=key, label=label, type=type_, required=required)


_WHERE = (_box("payer_name", "Name of the bank", "text"), _box("country", "Country or region of the account", "text", True),
          _box("currency", "Currency of the account", "text", True))
WORLDWIDE = Citation(source="Publication 525 (2025), p. 2, Foreign income", url="https://www.irs.gov/pub/irs-prior/p525--2025.pdf")
SPECS: dict[str, DocSpec] = {s.kind: s for s in (
    DocSpec(kind=INTEREST, title="Interest from a bank abroad", source_url=_IRS, boxes=[
        *_WHERE, _box("interest", "Interest credited in the year, before tax", required=True),
        _box("tax_withheld", "Tax the bank took off"), _box("highest_balance", "Highest balance in the year", required=True),
        _box("balance_december_31", "Balance on December 31")]),
    DocSpec(kind=DEPOSIT, title="Deposit abroad for more than one year, interest at the end", source_url=_IRS, boxes=[
        *_WHERE, _box("deposit_amount", "Amount paid in", required=True), _box("first_day", "First day", "text", True),
        _box("last_day", "Last day", "text", True), _box("interest_at_end", "Interest paid at the end, before tax", required=True)]),
)}

# Units of the currency for one dollar. "divide the foreign currency amount by the applicable yearly average exchange rate".
_AVERAGE_2025 = {
    "CNY": "7.129", "INR": "87.133", "HKD": "7.796", "TWD": "31.167", "JPY": "149.632", "KRW": "1421.779", "CAD": "1.398",
    "GBP": "0.759", "EUR": "0.886", "SGD": "1.307", "AUD": "1.551", "BRL": "5.593", "MXN": "19.212", "THB": "32.870"}
_DECEMBER_31_2025 = {
    "CNY": "6.998", "INR": "89.854", "HKD": "7.784", "TWD": "31.324", "JPY": "156.61", "KRW": "1443.75", "CAD": "1.369",
    "GBP": "0.743", "EUR": "0.851", "SGD": "1.285", "AUD": "1.495", "BRL": "5.477", "MXN": "17.956", "THB": "31.66"}
# March 31, June 30 and September 30, 2026. The IRS has no average for 2026 yet, so their mean stands in for it.
_QUARTERS_2026 = {
    "CNY": ("6.902", "6.785", "6.705"), "INR": ("93.924", "94.66", "95.83"), "HKD": ("7.839", "7.842", "7.846"),
    "TWD": ("32.002", "31.834", "31.864"), "JPY": ("159.41", "162.38", "157.09"), "KRW": ("1524.5", "1367.46", "1355.01"),
    "CAD": ("1.393", "1.424", "1.418"), "GBP": ("0.756", "0.756", "0.752"), "EUR": ("0.87", "0.877", "0.881"),
    "SGD": ("1.289", "1.295", "1.277"), "AUD": ("1.453", "1.451", "1.435"), "BRL": ("5.254", "5.174", "5.781"),
    "MXN": ("18.028", "17.454", "18.134"), "THB": ("32.79", "33.2", "33.58")}
CURRENCIES = ("USD", *_AVERAGE_2025)
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class Rates:
    """One currency in one year. ``average``: for income; ``last``: for balances, which the FBAR and Form 8938 take at the
    Treasury's rate of the last day of the year."""

    average: Decimal
    last: Decimal
    provisional: bool = False

    def income(self, amount: Decimal) -> Decimal:
        """Dollars with cents, so that several banks are added before anything is rounded."""
        return (amount / self.average).quantize(_CENT, ROUND_HALF_UP)

    def balance(self, amount: Decimal) -> int:
        """"record all amounts as U.S. Dollar amounts rounded up to the next whole dollar": FinCEN, FBAR Line Item Filing
        Instructions, p. 10."""
        return int((amount / self.last).to_integral_value(ROUND_CEILING))


def rates(currency: str, year: int) -> Rates | None:
    """None: there is no rate here for that currency and year."""
    if currency == "USD":
        return Rates(Decimal(1), Decimal(1))
    if year == 2025 and currency in _AVERAGE_2025:
        return Rates(Decimal(_AVERAGE_2025[currency]), Decimal(_DECEMBER_31_2025[currency]))
    if year == 2026 and currency in _QUARTERS_2026:
        known = [Decimal(rate) for rate in _QUARTERS_2026[currency]]
        mean = (sum(known, Decimal(0)) / len(known)).quantize(Decimal("0.001"), ROUND_HALF_UP)
        return Rates(mean, known[-1], provisional=True)
    return None


def citations(year: int) -> tuple[Citation, Citation]:
    """For income, and for balances."""
    treasury = "U.S. Treasury, Treasury Reporting Rates of Exchange, "
    if year == 2025:
        return (Citation(source='irs.gov, "Yearly average currency exchange rates", 2025', url=_IRS),
                Citation(source=f"{treasury}December 31, 2025", url=_TREASURY))
    return (Citation(source=f"{treasury}mean of March 31, June 30 and September 30, {year}: provisional", url=_TREASURY),
            Citation(source=f"{treasury}September 30, {year}: provisional", url=_TREASURY))


def read_currency(text: str) -> str | None:
    code = text.strip().upper()
    return code if code in CURRENCIES else None


_IN_THE_US = frozenset({
    "us", "usa", "united states", "united states of america", "puerto rico", "guam", "american samoa", "northern mariana islands",
    "virgin islands (us)", "u.s. virgin islands", "us virgin islands", "us minor outlying islands"})


def read_country(text: str) -> str | None:
    """A name in English, as Schedule B prints it. The branch of a foreign bank in the U.S. is no account abroad. A bank
    in Puerto Rico or Guam is none either: abroad is what is "outside of the United States as defined in 31 CFR 1010.100(hhh)"
    (1010.350(d)), and that has "the Territories and Insular Possessions" in it."""
    name = " ".join(text.split())
    known = re.fullmatch(r"[A-Za-z][A-Za-z .,'()-]{1,59}", name)
    return name if known and name.casefold() not in _IN_THE_US else None


def read_day(text: str) -> date | None:
    for pattern in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text.strip(), pattern).date()
        except ValueError:
            continue
    return None


# Words on the page of a product that a deposit never has. A money market fund pays dividends, and a fund abroad has rules of
# its own (IRC 1291 to 1298, Form 8621).
_FUND = re.compile(r"理财|理財|余额宝|餘額寶|零钱通|零錢通|基金|结构性|結構性|净值|淨值|七日年化|万份收益|业绩比较基准|"
                   r"(?<![a-z])(?:yu'?e ?bao|lingqiantong|mutual funds?|money market|nav|sip|ppf|epf|nps|provident fund|wealth management)(?![a-z])",
                   re.IGNORECASE)


def fund_word(name: str) -> str | None:
    found = _FUND.search(unicodedata.normalize("NFKC", name).replace("’", "'"))
    return found[0] if found else None
