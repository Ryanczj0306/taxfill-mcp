"""dual_status_wages. Figures are worked by hand. All data is invented."""
from datetime import date
from decimal import Decimal

from test_compute_nonresident import (  # noqa: F401 - the fixture works by being imported
    _read_the_law_once,
    amounts,
    codes,
    noted,
    person,
    w2,
)

from taxfill_core import residency
from taxfill_core.compute_return import Residency, ReturnFacts, compute_return

ANSWERS = {
    "birth_date": date(1998, 3, 1), "other_items": [], "marketplace_insurance": False, "foreign_accounts": False,
    "itemizable_items": "none", "estimated_payments": "none", "extension": "no", "prior_year_overpayment_applied": "none",
    "worked_outside_us": False, "nonresident_period_wages": Decimal(20000), "nonresident_period_withholding": Decimal(2000),
}


def arrival():
    """A student until May 31, 2025, then H-1B: June 1 to December 31 is 214 days, a resident from June 1."""
    result = residency.classify(
        [{"status": "F-1", "start": "2022-08-15", "end": "2025-05-31"}, {"status": "H-1B", "start": "2025-06-01", "end": None}],
        {2022: 139, 2023: 365, 2024: 366, 2025: 365}, 2025, first_us_entry="2022-08-15",
        stays=[(date(2022, 8, 15), date(2025, 12, 31))])
    assert result.classification == "dual_status_candidate" and result.definitive
    return Residency(status="dual_status", starting_date=date.fromisoformat(result.residency_starting_date), country="Brazil",
                     statuses_in_year=["F-1", "H-1B"], result=result.model_dump(mode="json"))


def facts(*documents, who=None, status="single", **answers):
    who = who or arrival()
    said = {k: v for k, v in {**ANSWERS, **answers}.items() if v is not None}
    return ReturnFacts(year=2025, form="1040-NR" if who.status == "nonresident" else "1040", filing_status=status,
                       residency=who, documents=list(documents), answers={f"taxpayer.{k}": v for k, v in said.items()})


PAID = w2(b1="60000", b2="6000", b17="2000")


def test_both_forms():
    # The whole year: 60,000 - 2,000 of state tax = 58,000, no standard deduction. Row 58,000-58,050 at 58,025:
    # 5,578.50 + 22% x (58,025 - 48,475) = 5,578.50 + 2,101 = 7,679.50 -> 7,680. Withheld 6,000: 1,680 owed.
    done = compute_return(facts(PAID, nonresident_period_state_tax=Decimal(500)))
    got = amounts(done)
    assert {k: v for k, v in amounts(done, "f1040").items() if v} == {
        "1a": 60000, "1z": 60000, "9": 60000, "11a": 60000, "11b": 60000, "12e": 2000, "14": 2000, "15": 58000,
        "16": 7680, "18": 7680, "22": 7680, "24": 7680, "25a": 6000, "25d": 6000, "33": 6000, "37": 1680}
    # The statement stops at that part's taxable income and withholding.
    assert got == {"1a": 20000, "1z": 20000, "9": 20000, "11a": 20000, "11b": 20000, "12": 500, "14": 500, "15": 19500,
                   "25a": 2000, "25d": 2000}
    assert (done.form, done.scope_id, done.outcome.kind, done.outcome.amount) == ("1040", "dual_status_wages", "owed", 1680)
    assert "12c" in done.boxes["f1040"]
    assert {form: e["special_processing.other_text"] for form, e in done.entries.items()} == {
        "f1040": "Dual Status Return", "f1040nr": "Dual Status Stmt"}
    assert {"dual_status_paper_only", "dual_status_statement_withholding", "form_8843_goes_with_it"} <= noted(done)


def test_the_split_is_asked():
    assert codes(facts(PAID, nonresident_period_wages=None, nonresident_period_withholding=None)) == {
        "nonresident_period_wages", "nonresident_period_withholding", "nonresident_period_state_tax"}
    assert codes(facts(w2(b1="60000", b2="6000"), nonresident_period_wages=Decimal(60001))) == {"facts_contradict"}


def test_refusals():
    plain = w2(b1="60000", b2="6000")
    assert compute_return(facts(plain)).outcome.kind == "owed"
    assert codes(facts(plain, treaty_exemption="claim")) == {"treaty_claim_not_covered"}
    assert codes(facts(plain, status="married_filing_jointly")) == {"filing_status_not_covered"}
    assert codes(facts(plain, itemizable_items="x", itemized_amounts={"charity": Decimal(5)})) == {"item_not_covered"}
    assert codes(facts(w2(b1="210000", b2="6000", b5="210000", b6="3135"))) == {"dual_status_not_covered"}


def test_the_first_year_choice_is_the_persons():
    periods, stays = [{"status": "H-1B", "start": "2025-08-01", "end": None}], (("2025-08-01", "2025-12-31"),)
    who = person("Brazil", periods, (0, 0, 153), stays, following_year_days=300, prior_year_resident=False)
    plain = w2(b1="60000", b2="6000")
    none = {"nonresident_period_wages": Decimal(0), "nonresident_period_withholding": Decimal(0)}
    done = compute_return(facts(plain, who=who, nonresident_period_wages=None, nonresident_period_withholding=None))
    assert (done.scope_id, done.form) == ("nonresident_wages", "1040-NR") and "first_year_choice_available" in noted(done)
    assert codes(facts(plain, who=who, first_year_choice="make", **none)) == {"first_year_choice_last_year"}
    # Resident from August 1. 60,000 taxable, row at 60,025: 5,578.50 + 22% x 11,550 = 8,119.50 -> 8,120. 2,120 owed.
    done = compute_return(facts(plain, who=who, first_year_choice="make", first_year_choice_last_year=False, **none))
    assert (done.scope_id, done.form, done.outcome.amount) == ("dual_status_wages", "1040", 2120)
    assert "first_year_choice_statement_needed" in noted(done)
    early = person("Brazil", periods, (0, 0, 153), stays, following_year_days=20, prior_year_resident=False)
    assert codes(facts(plain, who=early, first_year_choice="make", first_year_choice_last_year=False, **none)) == {
        "first_year_choice_not_available"}


def test_the_choice_from_the_recorded_days():
    work = {"status": "H-1B", "start": "2025-10-01", "end": None}
    visit = {"status": "B-2 visitor", "start": "2023-03-01", "end": "2024-06-30"}
    said = dict(first_year_choice="make", first_year_choice_last_year=False,
                nonresident_period_wages=Decimal(0), nonresident_period_withholding=Decimal(0))
    paid = w2(b1="30000", b2="3900")

    def who(until, *days, periods=(work,)):
        return person("Brazil", list(periods), days, (("2025-10-01", until),))

    # The day test of 2026 must be met first (Pub. 519 (2025) ch. 1): its own days and a third of the 92 make 183.
    done = compute_return(facts(paid, who=who("2026-07-31", 0, 0, 92), **said))
    assert (done.scope_id, done.form) == ("dual_status_wages", "1040")
    assert codes(facts(paid, who=who("2026-01-20", 0, 0, 92), **said)) == {"first_year_choice_not_available"}
    # Days in 2024 with 2022 not recorded do not settle whether 2024 was a resident year.
    assert codes(facts(paid, who=who("2026-07-31", 100, 90, 92, periods=(visit, work)), **said)) == {"filed_forms"}
