"""One reading of money written as text, for every op: what can be misread is refused, never read as another number."""
from __future__ import annotations

from decimal import Decimal

import pytest

from taxfill_core import calc, form_8959, qbi, schedule_a
from taxfill_core.amounts import fmt_dollars, read_amount

MISREAD = ["1.234,56", "12,34.50", "12,34", "1,2345", "1,23.00"]


@pytest.mark.parametrize("text", MISREAD)
@pytest.mark.parametrize("read", [form_8959._amount, qbi._amount, schedule_a._amount, calc._to_decimal, read_amount])
def test_a_comma_in_the_wrong_place_is_refused(read, text):
    with pytest.raises(ValueError, match="not a well-formed amount"):
        read(text, "wages")


@pytest.mark.parametrize("text,value", [("1,234.56", "1234.56"), (" $12,345,678 ", "12345678"), ("-1,234", "-1234"), ("6800.00", "6800.00")])
@pytest.mark.parametrize("read", [form_8959._amount, qbi._amount, schedule_a._amount, calc._to_decimal, read_amount])
def test_a_well_formed_amount_is_read(read, text, value):
    assert read(text, "wages") == Decimal(value)


def test_the_general_reader_still_takes_what_has_one_reading():
    assert calc.irs_round(".50") == 1 and calc.irs_round("5.") == 5


def test_dollars_are_written_with_their_sign_first():
    assert (fmt_dollars(1234), fmt_dollars(-1234), fmt_dollars(0)) == ("$1,234", "-$1,234", "$0")
