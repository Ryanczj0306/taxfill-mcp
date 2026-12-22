"""What every scope checks the same way. The figures in the comments are what the mistake would have cost, worked by hand
from the 2025 forms. All data is invented."""
import re
from datetime import date
from pathlib import Path

import pytest
import test_compute_common as common
import test_compute_dual_status as dual
import test_compute_nonresident as nonresident
from test_compute_nonresident import _read_the_law_once, amounts, codes, person, slip, w2  # noqa: F401 - a fixture

from taxfill_core.compute import shared, years
from taxfill_core.compute.engine import Check, law
from taxfill_core.compute.shared import NO_FIGURES, SAME_DOCUMENT, student_time
from taxfill_core.compute_return import FactDocument, OutOfScope, compute_return, scopes
from taxfill_core.read_return import SUPPORTED_YEARS

COMPUTE = Path(shared.__file__).parent
US = {"dividends_from_us_companies": True}
KINDS = sorted({(s.id, kind) for s in scopes() for kind in s.documents})
FILLED = {  # any figures that a check of the kind compares
    "W-2": {"1": "30000", "2": "3000"}, "1042-S": {"1": "06", "2": "1000", "7a": "300"}, "1098-E": {"1": "1000"},
    "1098-T": {"1": "4000", "5": "0"}, "1099-DIV": {"1a": "1000"}, "1099-INT": {"1": "50"}, "1099-MISC": {"2": "100"},
    "1099-B": {"1a": "9 sh EXMP", "1b": "01/05/2024", "1c": "03/04/2025", "1d": "9000", "1e": "4000"},
}


def twice(kind, payers=("Example Payer", "EXAMPLE  PAYER"), owners=("taxpayer", "taxpayer"), **changed):
    boxes = FILLED[kind]
    return [FactDocument(id="a", kind=kind, payer=payers[0], owner=owners[0], boxes=boxes),
            FactDocument(id="b", kind=kind, payer=payers[1], owner=owners[1],
                         boxes={**boxes, **{k[1:]: v for k, v in changed.items()}})]


def facts_of(scope, documents):
    if scope.startswith("nonresident"):
        return nonresident.facts("Brazil", *documents, **US)
    if scope == "dual_status_wages":
        return dual.facts(*documents)
    given = common.facts()
    return given.model_copy(update={"documents": documents})


def pairs(scope, documents):
    found = next(s for s in scopes() if s.id == scope)
    check = Check(facts_of(scope, documents))
    found.check(check)
    return [p.params["documents"] for p in check.problems if p.code == "possible_duplicate_document"]


@pytest.mark.parametrize(("scope", "kind"), KINDS)
def test_no_scope_adds_one_document_twice(scope, kind):
    if kind in NO_FIGURES:
        return
    assert kind in SAME_DOCUMENT, f"{kind}: say in shared.py what makes two of them the same"
    assert pairs(scope, twice(kind)) == [["a", "b"]]


def test_two_documents_that_are_not_the_same():
    check = lambda *args, **kw: pairs("nonresident_income", twice(*args, **kw))  # noqa: E731
    assert check("1099-DIV", payers=("One Fund", "Other Fund")) == []
    assert check("1099-DIV", b1a="1000.01") == []
    assert check("1042-S", b1="29") == [] and check("1042-S", b7a="100") == []
    assert check("1042-S", b1="6") == [["a", "b"]]                  # code 06 without its zero
    assert check("1099-B", b1c="03/05/2025") == [] and check("1099-B", b1c="2025-03-04") == [["a", "b"]]
    assert check("1099-DIV", payers=("One Fund", "")) == [["a", "b"]]  # no name tells nothing apart
    assert pairs("resident_common", twice("1099-INT", owners=("taxpayer", "spouse"))) == []


def dividend(id_, amount, payer="Example Broker"):
    return FactDocument(id=id_, kind="1099-DIV", payer=payer, boxes={"1a": amount})


def test_a_nonresidents_dividend_typed_twice():
    # Wages 30,000. One dividend of 1,000 x 30% = 300 on line 23a; typed twice it was 600.
    paid = w2(b1="30000", b2="3000")
    given = lambda *docs: nonresident.facts("Brazil", paid, *docs, **US)  # noqa: E731
    assert amounts(compute_return(given(dividend("a", "1000"))))["23a"] == 300
    assert codes(given(dividend("a", "1000"), dividend("b", "1000"))) == {"possible_duplicate_document"}
    # Two copies of one Form 1042-S: 2,000 on Schedule NEC and 600 of withholding on line 25g, for 1,000 and 300.
    one, two = (slip(i, b1="06", b2="1000", b7a="300") for i in "ab")
    assert (amounts(compute_return(given(one)))["23a"], amounts(compute_return(given(one)))["25g"]) == (300, 300)
    assert codes(given(one, two)) == {"possible_duplicate_document"}


def test_a_sale_and_exempt_wages_typed_twice():
    # 9,000 - 4,000 = 5,000 x 30% = 1,500 of tax; twice, 3,000.
    one, two = twice("1099-B")
    given = lambda *docs: nonresident.facts("Brazil", *docs, tax_home_in_us=True)  # noqa: E731
    assert amounts(compute_return(given(one)))["23a"] == 1500
    assert codes(given(one, two)) == {"possible_duplicate_document"}
    # China, Article 20(c): two copies of a slip of 2,500 looked like the whole 5,000.
    slips = [slip(i, b1="20", b2="2500", b3a="04") for i in "ab"]
    paid = w2(b1="25000", b2="2000")
    assert amounts(compute_return(nonresident.facts("China", paid, slips[0], treaty_exemption="claim")))["1a"] == 22500
    assert codes(nonresident.facts("China", paid, *slips, treaty_exemption="claim")) == {"possible_duplicate_document"}


def test_the_same_dividend_on_two_kinds_of_form():
    # i1042s (2025) p. 24: "You must round off cents to whole dollars", so 1,000.40 is the 1,000 of the slip.
    reported = FactDocument(id="s", kind="1042-S", payer="Example Broker", boxes={"1": "06", "2": "1000", "7a": "300"})
    given = lambda *docs: nonresident.facts("Brazil", *docs, **US)  # noqa: E731
    assert codes(given(reported, dividend("d", "1000.40"))) == {"possible_duplicate_document"}
    assert codes(given(dividend("d", "1000.40"), reported)) == {"possible_duplicate_document"}
    assert amounts(compute_return(given(reported, dividend("d", "1000", "Other Broker"))))["23a"] == 600
    assert amounts(compute_return(given(reported, dividend("d", "1002"))))["23a"] == 601
    # The exempt part on Form 1042-S and as much again on Form W-2 is a split, not a copy.
    paid = FactDocument(id="w", kind="W-2", payer="Example University", boxes={"1": "5000", "2": "0"})
    assert "possible_duplicate_document" not in nonresident.noted(compute_return(
        nonresident.facts("China", paid, slip(b1="20", b2="5000", b3a="04"), treaty_exemption="claim")))


def test_a_loan_statement_typed_twice():
    # 40,000 of wages, 1,000 of interest: 40,000 - 1,000 - 15,750 = 23,250. Middle 23,275: 1,192.50 + 12% x 11,350 =
    # 2,554.50 -> 2,555. Typed twice the interest took off 2,000.
    loan = common.form("1098-E", b1="1000")
    more = {"other_items": ["student_loan_interest"]}
    done = compute_return(common.facts(common.w2("40000", "2000"), loan, **more))
    assert common.some(done, "f1040", "10", "16") == (1000, 2555)
    given = common.facts(common.w2("40000", "2000"), loan, loan, **more)
    given.documents[2].payer = given.documents[1].payer
    assert common.codes(given) == {"possible_duplicate_document"}


# ── the years a treaty counts ────────────────────────────────────────────────
def student(since, days, first=None):
    """In F-1 status since a day, with the days here of each year up to 2025."""
    from taxfill_core import residency
    from taxfill_core.compute_return import Residency

    by_year = dict(zip(range(2026 - len(days), 2026), days))
    result = residency.classify([{"status": "F-1", "start": since, "end": None}], by_year, 2025, first_us_entry=first or since)
    assert result.classification == "nonresident"
    return Residency(status="nonresident", country="South Korea", result=result.model_dump(mode="json"), statuses_in_year=["F-1"])


def korean(who, **answers):
    return nonresident.facts("South Korea", w2(b1="12000", b2="100"), residency=who, **answers)


CLAIM = {"treaty_exemption": "claim"}


def test_koreas_five_taxable_years():
    # U.S.-Korea, Art. 21(1): 5 taxable years "from the date of his arrival". 2021 to 2025 are five; from 2020, 2025 is the
    # sixth. Here since 2017 the 2,000 would have been taken off in the ninth year.
    assert amounts(compute_return(korean(student("2021-08-15", (139, 365, 365, 366, 365)), **CLAIM)))["1k"] == 2000
    late = student("2017-08-15", (139, 365, 365, 366, 365, 60, 60, 60, 90))
    assert codes(korean(late, **CLAIM)) == {"treaty_time_limit_over"}
    # Nothing to claim, so nothing to ask: 12,000 of wages in full.
    done = compute_return(korean(late))
    assert amounts(done)["1a"] == 12000 and "treaty_exemption_not_claimed" not in nonresident.noted(done)
    # China's Article 20 counts no years.
    assert law(2025) and student_time(korean(late).model_copy(update={"residency": late.model_copy(
        update={"country": "China"})})) is None


def test_an_arrival_nobody_can_tell_is_asked():
    # Here before as a visitor, a student since 2023; or a student since 2017 with whole years away.
    for who in (student("2023-08-15", (139, 366, 365), first="2015-07-01"), student("2017-08-15", (139, 365, 0, 0, 0, 0, 0, 0, 90))):
        with pytest.raises(OutOfScope) as exc:
            compute_return(korean(who, **CLAIM))
        assert [(p.code, p.params["question"], p.params["year"]) for p in exc.value.problems] == [
            ("question_open", "student_arrival_in_time", 2021)]
        assert amounts(compute_return(korean(who, student_arrival_in_time=True, **CLAIM)))["1k"] == 2000
        assert codes(korean(who, student_arrival_in_time=False, **CLAIM)) == {"treaty_time_limit_over"}
        given = korean(who, **CLAIM)
        given.unknown.append("taxpayer.student_arrival_in_time")
        assert codes(given) == {"question_unknown"}


# ── one place for each rule ──────────────────────────────────────────────────
def test_one_list_of_years():
    assert SUPPORTED_YEARS == years.RETURN_YEARS
    for year in years.RETURN_YEARS:
        assert law(year).model_extra["return_sources"]


def test_the_law_of_a_year_is_not_in_the_code():
    """The document of a rule and the date on a checkbox change each year: they come from ``knowledge`` and the form pack."""
    for path in COMPUTE.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"irs\.gov|--20[0-9]{2}\.pdf|_before_[a-z]{3}_[0-9]", text), path.name


def test_someone_born_on_january_1_is_65_the_day_before():
    assert shared.born_65(2025, date(1961, 1, 1)) and not shared.born_65(2025, date(1961, 1, 2)) and not shared.born_65(2025, None)
