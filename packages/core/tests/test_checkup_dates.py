"""The last days of a filed return, worked by hand from the law before the program was read (2026-12-23).

IRC 6072(a) and (c), 6511(a) and (b)(2)(A), 6513(a) and (b), 7503; 26 CFR 1.6081-5(a)(5) and 301.7508A-1(b)(4); Rev. Rul.
2003-41; Notices 2020-23, 2021-21 and 2023-21."""
from datetime import date

import pytest
from test_checkup import _read_the_law_once, filed  # noqa: F401  the law files are read once

from taxfill_core.checkup import (
    CheckupFacts, FicaCheck, FilingHistory, Residency, TaxPayment, _claimable, _deadlines, _Filed, _Unables, checkup)
from taxfill_core.filed_return import History

LATER = date(2032, 1, 1)


def days(year, form="1040", today=LATER, wages=True, **history):
    lines = {"l24": 30, **({"l1a": 100} if wages else {"l1a": 0, "l25a": 0})}
    unable = _Unables()
    return _deadlines(_Filed(filed(form=form, **lines), year), form, FilingHistory(**history), FicaCheck(), year, today, unable)


def day(found, code):
    return next((d.date.isoformat() for d in found if d.code == code), None)


@pytest.mark.parametrize("year, filed_on, claim, withheld", [
    # Filed by April 15: counts from April 15, whatever a notice did to the due date.
    (2019, "2020-03-01", "2023-04-18", None), (2020, "2021-03-01", "2024-04-15", None),
    # Filed after it and by the postponed day: from the day it came in.
    (2019, "2020-07-15", "2023-07-17", None), (2020, "2021-05-17", "2024-05-17", None),
    # Filed late: the claim reaches the tax withheld for three years from the postponed day (Notice 2023-21), and not later.
    (2019, "2020-09-14", "2023-09-14", "2023-07-15"), (2020, "2021-07-16", "2024-07-16", "2024-05-17"),
    # A weekend moves neither of the two.
    (2022, "2023-03-01", "2026-04-15", None), (2022, "2023-04-18", "2026-04-20", None),
    (2025, "2026-04-15", "2029-04-17", None), (2025, "2026-06-20", "2029-06-20", "2029-04-15"),
])
def test_what_a_claim_counts_from(year, filed_on, claim, withheld):
    found = days(year, filed_on=date.fromisoformat(filed_on), extended=False)
    assert (day(found, "refund_claim"), day(found, "refund_claim_prepaid")) == (claim, withheld)


def test_a_nonresident_without_wages():
    # Notice 2020-23 put the return for 2019 on July 15, 2020 like every other. An early one still counts from June 15.
    found = days(2019, "1040-NR", wages=False, filed_on=date(2020, 5, 1), extended=False)
    assert (day(found, "filed_on_time"), day(found, "refund_claim")) == ("2020-07-15", "2023-06-15")
    found = days(2025, "1040-NR", wages=False, filed_on=date(2026, 5, 1), extended=False)
    assert (day(found, "filed_on_time"), day(found, "refund_claim")) == ("2026-06-15", "2029-06-15")


def test_two_more_months_for_somebody_who_lives_abroad():
    """An extension of time to file: on time until June 15, and the tax withheld is in reach for two months more."""
    on_time = dict(filed_on=date(2026, 6, 10), extended=False)
    assert day(days(2025, **on_time), "filed_on_time") is None
    assert day(days(2025, abroad=True, **on_time), "filed_on_time") == "2026-06-15"
    assert day(days(2025, abroad=True, **on_time), "interest_from") == "2026-04-15"  # it is none for paying without interest
    late = dict(filed_on=date(2026, 8, 3), extended=False)
    assert day(days(2025, **late), "refund_claim_prepaid") == "2029-04-15"
    assert day(days(2025, abroad=True, **late), "refund_claim_prepaid") == "2029-06-15"
    # Form 4868 runs to October 15 for them too, and an early return counts from April 15.
    asked = days(2025, abroad=True, filed_on=date(2026, 9, 1), extended=True)
    assert (day(asked, "filed_on_time"), day(asked, "refund_claim_prepaid")) == ("2026-10-15", None)
    assert day(days(2025, abroad=True, filed_on=date(2026, 3, 1)), "refund_claim") == "2029-04-17"
    assert day(days(2025, "1040-NR", abroad=True, **on_time), "filed_on_time") is None  # for citizens and residents
    # Tax paid beside withholding on May 4, 2026: in reach for three years and those two months.
    today = date(2029, 6, 20)
    for abroad, back in ((None, 0), (True, 90)):
        history = FilingHistory(abroad=abroad, payments=[TaxPayment(kind="after_filing", amount=90, paid_on=date(2026, 5, 4))],
                                **late)
        found = days(2025, today=today, **dict(history))
        assert _claimable(found, history, 2025, today) == back
    assert History(filed_on="2026-06-10", abroad=True).facts().abroad is True


def test_no_two_months_for_a_nonresident_who_sent_form_1040():
    """Nothing official says that they count for somebody who had to send Form 1040-NR: the earlier day is named."""
    history = FilingHistory(filed_on=date(2026, 8, 3), extended=False, abroad=True)
    for status, last in (("resident", "2029-06-15"), (None, "2029-06-15"), ("nonresident", "2029-04-15")):
        given = CheckupFacts(year=2025, residency=Residency(status=status) if status else None)
        result = checkup(filed(l1a=100), given, history, today=date(2026, 12, 24))
        assert day(result.deadlines, "refund_claim_prepaid") == last
