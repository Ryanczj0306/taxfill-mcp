"""Answers that decide a figure although they are easily given wrong: each has the official test in its words or beside it."""

import test_compute_nonresident as abroad
from test_compute_common import codes, facts, w2




def on_opt(*documents, **answers):
    """From Brazil, on OPT all year, without a treaty: 90,000 of pay and 14,000 withheld."""
    return abroad.facts("Brazil", abroad.w2(b1="90000", b2="14000"), *documents, **answers)


# ── a home that was sold ─────────────────────────────────────────────────────
def test_a_home_that_was_sold_stops_with_its_own_reason():
    for given in (facts(w2("110000", "15000"), other_items=["property_sale"]), on_opt(other_items=["property_sale"])):
        assert codes(given) == {"property_sale_not_covered"}
