"""Money as text and as whole dollars: one reading and one writing for every op.

A text amount is read only when it is written the one way that cannot be misread: a comma between thousands groups, a dot
before the cents. "1.234,56" is 1,234.56 in much of the world and would become 1.23 with its comma dropped, so it is refused."""
from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

__all__ = ["AMOUNT_TEXT", "fmt_dollars", "read_amount", "whole_dollars"]

AMOUNT_TEXT = re.compile(r"^-?\$?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?$")


def read_amount(value: Any, name: str, error: Callable[[str], Exception] = ValueError, *, not_a: str = "got",
                end: str = "", example: str = "a dot before cents, e.g. 1,234.56") -> Decimal:
    """An int, Decimal or finite float as it is, or a well-formed text. ``error`` makes the caller's own refusal;
    ``not_a``, ``end`` and ``example`` keep the words each op has always used."""
    if isinstance(value, bool) or value is None:
        raise error(f"{name} must be a number, {not_a} {value!r}{end}")
    if isinstance(value, str):
        text = value.strip()
        if not AMOUNT_TEXT.match(text):
            raise error(f"{name} is not a well-formed amount: '{value}' (digits, optional comma thousands groups, "
                        f"{example}){end}")
        return Decimal(text.replace(",", "").replace("$", ""))
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise error(f"{name} must be a number, got {value!r}{end}") from None
    if not number.is_finite():
        raise error(f"{name} must be a finite number, got {value!r}{end}")
    return number


def whole_dollars(value: Decimal | int) -> int:
    """IRS whole-dollar rounding: 50 cents or more rounds away from zero."""
    from taxfill_core.verify import irs_round  # noqa: PLC0415  # verify imports the ops

    return irs_round(value)


def fmt_dollars(n: int) -> str:
    return f"-${-n:,}" if n < 0 else f"${n:,}"
