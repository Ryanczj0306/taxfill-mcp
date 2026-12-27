"""The resident_common scope. Every expected figure is worked by hand beside it from the 2025 forms and instructions.
All data is invented. "Middle of the row" is how the Tax Table prints: the tax on the middle of its 50 dollars."""
from datetime import date
from decimal import Decimal as D

import pytest

from taxfill_core import calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d
from taxfill_core.compute import engine
from taxfill_core.compute.deductions import tentative_minimum_tax
from taxfill_core.compute.scopes import resident_common, resident_w2
from taxfill_core.compute_return import (
    OPS,
    Dependent,
    FactDocument,
    OutOfScope,
    Residency,
    ReturnFacts,
    compute_return,
    facts_from_workspace,
)
from taxfill_core.workspace import Workspace


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    for module in (calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(2025))


JOINT, APART = "married_filing_jointly", "married_filing_separately"
HEAD, WIDOW = "head_of_household", "qualifying_surviving_spouse"
PERSON = {"birth_date": date(1985, 3, 1), "blind": False, "claimed_as_dependent": False}
PLAIN = {"other_items": [], "marketplace_insurance": False, "foreign_accounts": False, "itemizable_items": "none",
         "estimated_payments": "none", "extension": "no", "prior_year_overpayment_applied": "none", "child_care": False}
NUMBERS = {"ssn_valid_for_work": True, "spouse.ssn_valid_for_work": True, "credits_disallowed_before": False}
EIC = {"eic_disallowed_before": False, "eic_child_of_another": False, "main_home_in_us": True}
HOME = {"can_be_claimed": True, "lived_with_you": True, "ssn_valid_for_work": True, "supports_self": False,
        "joint_return": False}
NO_HELP = {"care_benefits_carried_in": D(0), "care_benefits_not_used": D(0)}
AOTC = {"half_time_toward_degree": True, "aotc_claimed_four_years": False, "finished_four_years": False, "drug_felony": False,
        "eligible_school": True, "education_books": D(0)}
SEPARATE = {"spouse_itemizes": False, "community_property_state": False, "spouse_no_income_not_filing": False}


def child(born=date(2015, 5, 5), **more):
    return Dependent(**{"name": "K", "relationship": "child", "born": born, "has_ssn": True, "us_status": True,
                        "only_canada_or_mexico": False, **more})


def w2(wages, withheld="0", owner="taxpayer", **more):
    """A Form W-2 with its Social Security and Medicare boxes. ``b10`` is box 10."""
    social = min(D(wages), D(176100))
    return ("W-2", owner, {"1": wages, "2": withheld, "3": str(social), "4": str(round(social * D("0.062"), 2)), "5": wages,
                           "6": str(round(D(wages) * D("0.0145"), 2)), **{k[1:]: v for k, v in more.items()}})


def form(kind, owner="taxpayer", **boxes):
    return (kind, owner, {k[1:]: v for k, v in boxes.items()})


def sale(gain, long=True, reported=True, **more):
    """A sale for 1,000 more or less than its cost of 20,000."""
    term = {"2_long_term": True} if long else {"2_short_term": True}
    return ("1099-B", "taxpayer", {"1a": "10 sh Example", "1b": "01/02/2020" if long else "01/02/2025", "1c": "06/03/2025",
                                   "1d": str(20000 + gain), "1e": "20000", "12": reported, **term, **more})


def of(prefix, count=1, **answers):
    return {f"dependent_{i}.{k}": v for i in range(1, count + 1) for k, v in answers.items()} if prefix == "each" else {
        f"{prefix}.{k}": v for k, v in answers.items()}


def facts(*documents, status="single", kids=(), unknown=(), **answers):
    said = {f"taxpayer.{k}": v for k, v in {**PERSON, **PLAIN}.items()}
    if status == JOINT:
        said |= {f"spouse.{k}": v for k, v in {**PERSON, "resident_all_year": True}.items()}
    said |= {k if "." in k else f"taxpayer.{k}": v for k, v in answers.items()}
    if status != JOINT:
        said = {k: v for k, v in said.items() if k != "spouse.ssn_valid_for_work"}
    return ReturnFacts(
        year=2025, form="1040", filing_status=status, residency=Residency(status="resident", citizen=True),
        documents=[FactDocument(id=f"d{i}", kind=k, owner=o, payer=f"Payer {i}", boxes=b)
                   for i, (k, o, b) in enumerate(documents)],
        dependents=list(kids), answers={k: v for k, v in said.items() if v is not None} | {
            f"d{i}.loan_in_own_name": True for i, (k, *_) in enumerate(documents) if k == "1098-E"}, unknown=list(unknown))


def amounts(done, name="f1040"):
    return {line: found.amount for line, found in done.forms.get(name, {}).items()}


def some(done, name, *lines):
    found = amounts(done, name)
    return tuple(found.get(line) for line in lines)


def notes(done):
    """Without the one about the box beside the address, which most cases here leave open (test_compute_checks_2026.py)."""
    return [n.code for n in done.notes if n.code != "main_home_not_answered"]


def refused(given):
    with pytest.raises(OutOfScope) as exc:
        compute_return(given)
    return [(p.code, p.params) for p in exc.value.problems]


def codes(given):
    return {code for code, _ in refused(given)}


def asked(given):
    return {(p["person"], p["question"]) for code, p in refused(given) if code == "question_open"}


# ── the five statuses ────────────────────────────────────────────────────────
def test_the_same_return_as_the_simplest_scope():
    # Two scopes, written apart, agree on wages alone. A zero that one leaves blank is the same line.
    for wages, born, blind in (("9000", 1985, False), ("68000", 1955, True), ("260000", 1985, False), ("80000", 1955, False)):
        given = facts(w2(wages, "5000"), w2("9000", "100"), birth_date=date(born, 6, 1), blind=blind, ssn_valid_for_work=True,
                      **EIC)
        one, other = resident_w2.SCOPE.compute(given), resident_common.SCOPE.compute(given)

        def lines(done):
            return {(f, n): line.amount for f, found in done.forms.items() for n, line in found.items() if line.amount}

        assert lines(one) == lines(other) and one.outcome == other.outcome
        assert {k: set(v) for k, v in one.boxes.items()} == {k: set(v) for k, v in other.boxes.items()}


def test_a_couple():
    # 60,000 + 40,000 - 31,500 = 68,500. Row 68,500-68,550, middle 68,525: 2,385 + 12% x (68,525 - 23,850) = 7,746.
    done = compute_return(facts(w2("60000", "5000"), w2("40000", "3000", "spouse"), status=JOINT))
    assert some(done, "f1040", "1a", "12e", "15", "16", "25a", "34") == (100000, 31500, 68500, 7746, 8000, 254)
    assert done.scope_id == "resident_common" and done.boxes["f1040"] == ["filing_status.mfj", "digital_assets.no"]


def test_a_surviving_spouse_uses_the_joint_schedule():
    done = compute_return(facts(w2("100000", "8000"), status=WIDOW))
    assert some(done, "f1040", "12e", "16", "34") == (31500, 7746, 254) and "filing_status.qss" in done.boxes["f1040"]


def test_a_separate_return():
    # Below the 37% bracket the schedule is the single one: 6,415 on 52,250 (worked in test_compute_return.py).
    done = compute_return(facts(w2("68000", "6800"), status=APART, **SEPARATE))
    assert some(done, "f1040", "12e", "16", "34") == (15750, 6415, 385) and "12b" not in done.boxes["f1040"]


def test_the_spouses_age_counts_on_a_separate_return_only_without_income():
    # 15,750 + 1,600 for the spouse, who was born before January 2, 1961, has no income, does not file and is nobody's
    # dependent (Lines 12b to 12e, p. 33).
    said = {**SEPARATE, "spouse_no_income_not_filing": True}
    assert asked(facts(w2("68000", "6800"), status=APART, **said)) == {
        ("spouse", "birth_date"), ("spouse", "blind"), ("spouse", "claimed_as_dependent")}
    said |= {"spouse.birth_date": date(1955, 1, 1), "spouse.blind": False, "spouse.claimed_as_dependent": False}
    done = compute_return(facts(w2("68000", "6800"), status=APART, **said))
    assert amounts(done)["12e"] == 17350 and "12d.spouse_born_before_jan_2_1961" in done.boxes["f1040"]
    said["spouse.claimed_as_dependent"] = True
    assert amounts(compute_return(facts(w2("68000", "6800"), status=APART, **said)))["12e"] == 15750


def test_when_the_spouse_itemizes_the_standard_deduction_is_zero():
    # Property tax 30,000, but the cap is 20,000 on a separate return. Taxable 140,000: 17,651 + 24% x (140,000 -
    # 103,350) = 26,447. Form 8959: (160,000 - 125,000) x 0.9% = 315.
    said = {**SEPARATE, "spouse_itemizes": True}
    done = compute_return(facts(w2("160000", "30000"), status=APART, **said, itemizable_items="property tax",
                                itemized_amounts={"real_estate_tax": D(30000)}))
    assert some(done, "sched_a", "5b", "5d", "5e", "7", "17") == (30000, 30000, 20000, 20000, 20000)
    assert some(done, "f1040", "12e", "16", "23", "24", "34") == (20000, 26447, 315, 26762, 3238)
    assert "12b" in done.boxes["f1040"]
    # Nothing to itemize: a zero all the same.
    done = compute_return(facts(w2("68000", "6800"), status=APART, **said))
    assert some(done, "f1040", "12e", "15") == (0, 68000)


def test_the_head_of_a_household_with_two_dependents():
    # 30,000 - 23,625 = 6,375; row 6,350-6,400, middle 6,375: 637.50 -> 638. Schedule 8812: 2,200 + 500 = 2,700, 638 used.
    # Line 16a 2,062; 16b 1,700; 15% x (30,000 - 2,500) = 4,125; so 1,700. EIC, one child, row 30,000-30,050, middle 30,025:
    # 4,328 - 15.98% x (30,025 - 23,350) = 4,328 - 1,066.67 = 3,261. 1,000 + 3,261 + 1,700 = 5,961 back.
    mother = child(date(1950, 1, 1), relationship="parent", has_ssn=False)
    done = compute_return(facts(
        w2("30000", "1000"), status=HEAD, kids=[child(), mother], married_at_year_end=False, **NUMBERS, **EIC,
        **of("dependent_1", **HOME, lived_with_you_in_us=True),
        **of("dependent_2", can_be_claimed=True, lived_with_you=False, has_itin_or_atin=True, income_under_limit=True, paid_most_support=True)))
    assert some(done, "f1040", "12e", "16", "19", "22", "27a", "28", "34") == (23625, 638, 638, 0, 3261, 1700, 5961)
    assert some(done, "sched_8812", "5", "7", "8", "14", "16a", "16b", "20", "27") == (
        2200, 500, 2700, 638, 2062, 1700, 4125, 1700)
    assert {"dependent_1.child_tax_credit", "dependent_2.credit_for_other_dependents", "dependent_1.lived_with_you",
            "dependent_1.lived_with_you_in_us"} <= set(done.boxes["f1040"])
    assert "schedule_eic_needed" in notes(done)


# ── interest and dividends ───────────────────────────────────────────────────
BANK = {"interest_adjustments": False, "dividend_adjustments": False}


def test_interest_dividends_and_a_capital_gain_distribution():
    # 70,000 + 400.40 + 900 + 300 = 71,600; taxable 55,850. The worksheet (p. 38): 800 + 300 = 1,100 at 15% = 165; on
    # 54,750 (middle 54,775) 5,578.50 + 22% x 6,300 = 6,964.50 -> 6,965. 7,130, less than 7,206 on the whole.
    done = compute_return(facts(w2("70000", "7000"), form("1099-INT", b1="400.40"),
                                form("1099-DIV", b1a="900", b1b="800", b2a="300"), **BANK))
    assert some(done, "f1040", "2b", "3a", "3b", "7a", "9", "15", "16", "37") == (400, 800, 900, 300, 71600, 55850, 7130, 130)
    assert "7b.schedule_d_not_required" in done.boxes["f1040"] and list(done.forms) == ["f1040"]
    assert done.forms["f1040"]["16"].source.op == "capital_gain_worksheet"


def test_schedule_b_adds_the_rows_as_printed():
    # 1,000.49 + 1,000.49 = 2,000.98: the rows print 1,000 and 1,000, so line 4 and line 2b are 2,000.
    # Penalty for early withdrawal 30, box 2, on Schedule 1 line 18.
    bank = facts(w2("68000", "7000"), form("1099-INT", b1="1000.49", b2="30", b4="10"), form("1099-INT", b1="1000.49"),
                 **BANK, foreign_trust=False)
    done = compute_return(bank)
    assert amounts(done, "sched_b") == {"interest_1.amount": 1000, "interest_2.amount": 1000, "2": 2000, "4": 2000}
    assert set(done.boxes["sched_b"]) == {"7a.no", "8.no"}
    assert some(done, "f1040", "2b", "10", "11a", "25b") == (2000, 30, 69970, 10)
    assert asked(facts(form("1099-INT", b1="2000"))) == {
        ("taxpayer", "interest_adjustments"), ("taxpayer", "foreign_trust"), ("taxpayer", "ssn_valid_for_work")}


def test_a_foreign_account_brings_schedule_b_at_any_amount():
    said = {"foreign_accounts": True, "foreign_trust": False, "foreign_account_income": False, "foreign_interest_left_out": False}
    done = compute_return(facts(w2("68000", "6800"), **said, foreign_accounts_over_10000=True))
    assert set(done.boxes["sched_b"]) == {"7a.yes", "7a.fincen.yes", "8.no"}
    assert notes(done) == ["fbar_due", "form_8938_not_checked"]
    assert codes(facts(w2("68000", "6800"), **{**said, "foreign_account_income": True},
                       foreign_account_products="something_else", foreign_accounts_over_10000=False)) == {"foreign_account_income_not_covered"}


# ── sales ────────────────────────────────────────────────────────────────────
def test_a_loss_over_the_limit():
    # -13,000 with a basis the broker did not report: Form 8949 box E. 3,000 is deducted, 10,000 is left. Taxable 90,000 -
    # 3,000 - 15,750 = 71,250; middle 71,275: 5,578.50 + 22% x 22,800 = 10,594.50 -> 10,595.
    done = compute_return(facts(w2("90000", "9000"), sale(-13000, reported=False), sales_adjustments=False, sold_employer_stock=False))
    assert some(done, "f8949", "long_term.2.d", "long_term.2.e", "long_term.2.h") == (7000, 20000, -13000)
    assert done.boxes["f8949"] == ["long_term.box.e"]
    assert some(done, "sched_d", "9.h", "15", "16", "21") == (-13000, -13000, -13000, 3000)
    assert some(done, "f1040", "7a", "15", "16") == (-3000, 71250, 10595)
    left = next(n for n in done.notes if n.code == "capital_loss_left_for_next_year")
    assert left.params == {"short_term": 0, "long_term": 10000}


def test_a_gain_against_last_years_loss():
    # Long 9,000 on line 8a, short -2,000 carried in: net capital gain 7,000. Taxable 68,000 + 7,000 - 15,750 = 59,250. On
    # 52,250: 6,415. 7,000 x 15% = 1,050. 7,465.
    given = {"other_items": ["capital_loss_carryover"], "capital_loss_carryover_short": D(2000), "sales_adjustments": False, "sold_employer_stock": False}
    done = compute_return(facts(w2("68000", "6800"), sale(9000), **given, capital_loss_carryover_long=D(0)))
    assert some(done, "sched_d", "6", "7", "8a.h", "15", "16") == (2000, -2000, 9000, 9000, 7000)
    assert some(done, "f1040", "7a", "15", "16") == (7000, 59250, 7465) and "f8949" not in done.forms
    assert asked(facts(w2("68000", "6800"), other_items=["capital_loss_carryover"])) == {
        ("taxpayer", "capital_loss_carryover_short"), ("taxpayer", "capital_loss_carryover_long")}


def test_losses_of_both_terms_are_carried_over():
    # The worksheet for lines 6 and 14 can leave both. Line 7: -1,000. Line 15: 20,000 - 8,000 = 12,000. Line 16: 11,000.
    # Taxable 91,000 + 11,000 - 15,750 = 86,250, of it 11,000 at 15% = 1,650. On 75,250 (middle 75,275): 5,578.50 + 22% x
    # 26,800 = 11,474.50 -> 11,475. 13,125.
    both = {"capital_loss_carryover_short": D(1000), "capital_loss_carryover_long": D(8000)}
    given = [w2("91000", "14000"), sale(20000)]
    said = {"other_items": ["capital_loss_carryover"], "sales_adjustments": False, "sold_employer_stock": False}
    done = compute_return(facts(*given, **said, **both))
    assert some(done, "sched_d", "6", "7", "14", "15", "16") == (1000, -1000, 8000, 12000, 11000)
    assert some(done, "f1040", "7a", "15", "16") == (11000, 86250, 13125)
    for name, amount in both.items():  # the second is still asked for when the first has an amount, or is all there is
        other = ("taxpayer", next(x for x in both if x != name))
        assert asked(facts(*given, **said, **{name: amount})) == {other}
        assert asked(facts(*given, sales_adjustments=False, sold_employer_stock=False, **{name: amount})) == {other}
    assert codes(facts(*given, **said, **dict.fromkeys(both, D(0)))) == {"facts_contradict"}


def test_the_printed_letter_and_the_term():
    # Form 8949: A and B are short-term, D and E long-term. The letter won over the ticked box and moved the tax.
    letter = lambda said, **kw: facts(  # noqa: E731
        w2("50000"), sale(5000, **kw, applicable_8949_checkbox=said), sales_adjustments=False, sold_employer_stock=False)
    for said, kw in (("A", {"long": True}), ("E", {"long": False})):
        assert "facts_contradict" in codes(letter(said, **kw))
    dates_only = letter("A")
    for name in ("2_long_term", "2_short_term"):
        dates_only.documents[1].boxes.pop(name, None)
    assert "facts_contradict" in codes(dates_only)          # held from 2020
    assert amounts(compute_return(letter("D")))["7a"] == 5000


def test_code_x_is_box_b_or_e_by_the_dates():
    # Instructions for Form 1099-B (2025), Code X: "if you cannot determine whether the recipient should check box B or box E
    # on Form 8949 because the holding period is unknown". Sold 06/03/2025; bought 01/02/2020 or 01/02/2025.
    def unknown(long=True, **more):
        kind, owner, boxes = sale(5000, long=long, reported=False, applicable_8949_checkbox="X", **more)
        return kind, owner, {k: v for k, v in boxes.items() if k not in ("2_long_term", "2_short_term", *(["12"] if long else []))}

    def given(document):
        return facts(w2("50000"), document, sales_adjustments=False, sold_employer_stock=False)

    for long, box_ in ((True, "long_term.box.e"), (False, "short_term.box.b")):
        done = compute_return(given(unknown(long)))
        assert done.boxes["f8949"] == [box_] and amounts(done)["7a"] == 5000
    # Bought on several days: neither the broker nor the dates tell the term, so the person is asked for it.
    several = unknown(**{"1b": "VARIOUS"})
    assert [(code, params["box"]) for code, params in refused(given(several))] == [("document_box_missing", "2_long_term")]
    several[2]["2_long_term"] = True
    assert compute_return(given(several)).boxes["f8949"] == ["long_term.box.e"]
    # A basis that was reported to the IRS would be code A or D.
    kind, owner, boxes = unknown()
    assert "facts_contradict" in codes(given((kind, owner, {**boxes, "12": True})))


def test_a_wash_sale_goes_on_form_8949():
    # -8,000 with 500 disallowed: -7,500, short term, box A, Schedule D line 1b.
    done = compute_return(facts(w2("90000", "9000"), sale(-8000, long=False, **{"1g": "500"}), sales_adjustments=False, sold_employer_stock=False))
    assert some(done, "sched_d", "1b.g", "1b.h", "7") == (500, -7500, -7500) and done.boxes["f8949"] == ["short_term.box.a"]


# ── deductions ───────────────────────────────────────────────────────────────
def test_schedule_a_with_forms_8959_and_8960():
    # Wages 400,000 and 20,000 of interest. State tax 38,000 (the cap is 40,000) + 15,000 + 4,000 = 57,000. Taxable 363,000:
    # 35,302 + 24% x (363,000 - 206,700) = 72,814. (400,000 - 250,000) x 0.9% = 1,350. 3.8% x 20,000 = 760.
    given = {"itemizable_items": "yes", "mortgage_fully_deductible": True, "charity_not_cash": D(0), "itemized_amounts": {
        "state_local_tax": D(38000), "mortgage_interest": D(15000), "charity": D(4000)}}
    done = compute_return(facts(w2("300000", "50000"), w2("100000", "12000", "spouse"), form("1099-INT", "joint", b1="20000"),
                                status=JOINT, interest_adjustments=False, foreign_trust=False, **given))
    assert some(done, "sched_a", "5a", "5e", "8a", "11", "14", "17") == (38000, 38000, 15000, 4000, 4000, 57000)
    assert some(done, "f1040", "12e", "15", "16", "23", "24", "37") == (57000, 363000, 72814, 2110, 74924, 12924)
    assert some(done, "sched_2", "11", "12", "21") == (1350, 760, 2110)
    assert some(done, "f8960", "1", "8", "13", "15", "17") == (20000, 20000, 420000, 170000, 760)


def test_the_cap_on_state_tax_goes_down_over_500000():
    # 40,000 - 30% x (560,000 - 500,000) = 22,000, + 20,000 = 42,000. Taxable 518,000: 114,462 + 35% x 16,950 = 120,394.50
    # -> 120,395. Form 6251: 560,000 - 20,000 - 137,000 = 403,000 x 28% - 4,782 = 108,058, less.
    given = {"itemizable_items": "yes", "mortgage_fully_deductible": True,
             "itemized_amounts": {"mortgage_interest": D(20000)}}
    done = compute_return(facts(w2("300000", "90000", b17="30000"), w2("260000", "60000", "spouse", b17="20000"),
                                status=JOINT, **given))
    assert some(done, "sched_a", "5a", "5d", "5e", "17") == (50000, 50000, 22000, 42000)
    assert some(done, "f1040", "12e", "15", "16") == (42000, 518000, 120395)


def test_what_itemizing_depends_on():
    def given(**amounts_):
        return {"itemizable_items": "yes", "itemized_amounts": {k: D(v) for k, v in amounts_.items()}}

    wages = w2("100000", "10000")
    assert "sched_a" not in compute_return(facts(wages, **given(mortgage_interest=10000, charity=5750))).forms  # 15,750
    assert asked(facts(wages, **given(mortgage_interest=10000, charity=5751))) == {
        ("taxpayer", "mortgage_fully_deductible"), ("taxpayer", "charity_not_cash")}
    said = {"mortgage_fully_deductible": True}
    big = given(mortgage_interest=10000, charity=6000)
    assert codes(facts(wages, **big, **said, charity_not_cash=D(501))) == {"gifts_of_property_not_covered"}
    assert codes(facts(wages, **big, mortgage_fully_deductible=False, charity_not_cash=D(0))) == {
        "mortgage_interest_limit_not_covered"}
    done = compute_return(facts(wages, **big, **said, charity_not_cash=D(500)))
    assert some(done, "sched_a", "11", "12", "14", "17") == (5500, 500, 6000, 16000)
    assert codes(facts(wages, **given(charity=20001), charity_not_cash=D(0))) == {"gifts_over_limit_not_covered"}
    assert codes(facts(wages, **given(other=15751))) == {"other_itemized_not_covered"}


def test_student_loan_interest():
    # Joint MAGI 185,000: 2,500 x (185,000 - 170,000) / 30,000 = 1,250 is taken off, 1,250 stays (worksheet, p. 99).
    loan = form("1098-E", b1="2600")
    done = compute_return(facts(w2("185000", "20000"), loan, status=JOINT))
    assert some(done, "sched_1", "21", "26") == (1250, 1250) and amounts(done)["11a"] == 183750
    assert amounts(compute_return(facts(w2("68000", "6800"), loan)))["10"] == 2500
    done = compute_return(facts(w2("68000", "6800"), loan, status=APART, **SEPARATE))
    assert "sched_1" not in done.forms and notes(done) == ["student_loan_interest_not_on_separate_return"]
    assert codes(facts(w2("68000", "6800"), other_items=["student_loan_interest"])) == {"document_missing"}


def test_schedule_1a():
    # MAGI 160,000 is 10,000 over: 1,000 off each. Tips 18,000 -> 17,000. Overtime 13,000, at most 12,500 -> 11,500. Car
    # loan 1,200 less 60 x 200: nothing. Taxable 160,000 - 15,750 - 28,500 = 115,750: 17,651 + 24% x 12,400 = 20,627.
    said = {"other_items": ["overtime_pay", "car_loan_interest"], "qualified_tips": D(18000), "qualified_overtime": D(13000),
            "car_loan_interest": D(1200), "ssn_valid_for_work": True}
    done = compute_return(facts(w2("160000", "30000", b7="20000"), **said))
    assert some(done, "sched_1a", "4a", "4c", "7", "12", "13", "14a", "15", "20", "21", "38") == (
        18000, 18000, 18000, 1000, 17000, 13000, 12500, 1000, 11500, 28500)
    assert some(done, "f1040", "13b", "15", "16") == (28500, 115750, 20627)
    assert codes(facts(w2("60000", "6000", b7="100"), **{**said, "other_items": []})) == {"tips_beyond_box_7_not_covered"}
    done = compute_return(facts(w2("60000", "6000", b7="20000"), **said | {"ssn_valid_for_work": False}))
    assert amounts(done, "sched_1a")["38"] == 1200  # the car loan alone needs no number


def test_overtime_named_in_box_14_is_asked_about():
    # i1040gi (2025) p. 106: an employer may give the qualified part in box 14, as "FLSA Overtime Premium".
    paid = w2("60000", "6000", b14a="FLSA overtime premium 1,200.00")
    assert asked(facts(paid, ssn_valid_for_work=True)) == {("taxpayer", "qualified_overtime")}
    done = compute_return(facts(paid, ssn_valid_for_work=True, qualified_overtime=D(1200)))
    assert some(done, "sched_1a", "14a", "21", "38") == (1200, 1200, 1200)


def test_form_8959_is_not_filed_for_a_rounding():
    # Box 5 12,827.59 x 1.45% = 186.00; the box says 186.50. Lines 19 and 21 would round to 187 and 186: no credit of 1.
    given = lambda box6: facts(w2("12827.59", "1000", b6=box6), ssn_valid_for_work=True, **EIC)  # noqa: E731
    done = compute_return(given("186.50"))
    assert "f8959" not in done.forms and not amounts(done).get("25c")
    # 86 really was withheld too much (Who Must File, p. 1): lines 19 less 21 = 272 - 186.
    assert amounts(compute_return(given("272.00")))["25c"] == 86


def test_car_loan_interest_loses_200_for_each_thousand_begun():
    # MAGI 102,001: 2.001 -> 3 x 200 = 600 off 3,000 (Schedule 1-A lines 27 to 30).
    done = compute_return(facts(w2("102001", "9000"), other_items=["car_loan_interest"], car_loan_interest=D(3000)))
    assert some(done, "sched_1a", "22a.iii", "24", "27", "28", "29", "30") == (3000, 3000, 2001, 3, 600, 2400)
    assert "vehicle_number_needed" in notes(done)


def test_two_seniors():
    # MAGI 170,000, 20,000 over: 6,000 - 1,200 = 4,800 each. The standard deduction is 31,500 + 2 x 1,600.
    old = {"birth_date": date(1955, 1, 1), "spouse.birth_date": date(1956, 1, 1), **NUMBERS}
    done = compute_return(facts(w2("170000", "20000"), status=JOINT, **{k: v for k, v in old.items() if "credits" not in k}))
    assert some(done, "sched_1a", "33", "34", "35", "36a", "36b", "37") == (20000, 1200, 4800, 4800, 4800, 9600)
    assert some(done, "f1040", "12e", "13b") == (34700, 9600)


# ── the child tax credit ─────────────────────────────────────────────────────
def test_three_children_and_the_earned_income_credit():
    # 35,000 - 31,500 = 3,500; middle 3,525: 352.50 -> 353. 6,600 of credit: 353 now; 16b 5,100; line 20 15% x 32,500 =
    # 4,875, under line 17, so Part II-B: 2,677.50 -> 2,678 withheld, less the EIC: nothing. 4,875.
    # EIC, three children, middle 35,025: 8,046 - 21.06% x (35,025 - 30,470) = 8,046 - 959.28 = 7,086.72 -> 7,087.
    given = facts(w2("30000", "1000"), w2("5000", "0", "spouse"), status=JOINT, kids=[child()] * 3, **NUMBERS,
                  eic_disallowed_before=False, **of("each", 3, **HOME, lived_with_you_in_us=True))
    done = compute_return(given)
    assert some(done, "sched_8812", "12", "14", "16b", "17", "20", "21", "24", "25", "26", "27") == (
        6600, 353, 5100, 5100, 4875, 2678, 7087, 0, 4875, 4875)
    assert some(done, "f1040", "16", "19", "27a", "28", "34") == (353, 353, 7087, 4875, 12962)


def test_part_two_b_can_be_the_larger():
    # Wages 4,000: 15% x 1,500 = 225, and 248 + 58 = 306 of Social Security and Medicare tax. The spouse has no number
    # valid for work: no EIC, box 27c; the child tax credit needs only one of the two (Schedule 8812 instructions, p. 1).
    given = facts(w2("4000"), status=JOINT, kids=[child()] * 3, **{**NUMBERS, "spouse.ssn_valid_for_work": False, "spouse.has_itin_or_atin": True},
                  **of("each", 3, **HOME, lived_with_you_in_us=True))
    done = compute_return(given)
    assert some(done, "sched_8812", "19", "20", "21", "25", "26", "27") == (1500, 225, 306, 306, 306, 306)
    assert amounts(done).get("27a") is None and "27c" in done.boxes["f1040"] and amounts(done)["28"] == 306


def test_the_credit_goes_down_50_for_each_thousand_begun():
    # MAGI 402,001: 2,001 over, 3,000 x 5% = 150 off 2,200.
    given = facts(w2("402001", "80000"), status=JOINT, kids=[child()], **NUMBERS, **of("each", 1, **HOME))
    assert some(compute_return(given), "sched_8812", "10", "11", "12", "14") == (3000, 150, 2050, 2050)


@pytest.mark.parametrize("born,number,credit", [
    (date(2009, 1, 1), True, "child_tax_credit"), (date(2008, 12, 31), True, "credit_for_other_dependents"),
    (date(2015, 5, 5), False, "credit_for_other_dependents")])
def test_which_credit_a_child_brings(born, number, credit):
    given = facts(w2("120000", "9000"), status=JOINT, kids=[child(born, has_ssn=number)], **NUMBERS,
                  **of("each", 1, **HOME, has_itin_or_atin=True))
    assert f"dependent_1.{credit}" in compute_return(given).boxes["f1040"]


# ── care ─────────────────────────────────────────────────────────────────────
def care(*w2s, kids=1, cost=4000, **more):
    return facts(*w2s, status=JOINT, kids=[child()] * kids, child_care=True, **{
        **NUMBERS, **of("each", kids, **HOME, care_expenses=D(cost), care_paid_to_family=D(0)), **more})


def test_care_without_benefits():
    # AGI 150,000: 20%. One child, 4,000, at most 3,000: 600. Tax on 118,500: 11,157 + 22% x 21,550 = 15,898.
    done = compute_return(care(w2("90000", "9000"), w2("60000", "6000", "spouse")))
    assert some(done, "f2441", "qualifying_person_1.expenses", "3", "4", "5", "6", "7", "9a", "10", "11") == (
        4000, 3000, 90000, 60000, 3000, 150000, 600, 15898, 600)
    assert some(done, "f1040", "16", "19", "20", "22") == (15898, 2200, 600, 13098) and "care_provider_needed" in notes(done)


def test_care_with_benefits():
    # Two children, 8,000. Box 10: 5,000, all excluded. 6,000 - 5,000 = 1,000 x 20% = 200.
    two = compute_return(care(w2("90000", "9000", b10="5000"), w2("60000", "6000", "spouse"), kids=2, **NO_HELP))
    assert some(two, "f2441", "12", "16", "20", "25", "26", "29", "31", "3", "11") == (
        5000, 8000, 5000, 5000, 0, 1000, 1000, 1000, 200)
    # Both employers paid, 5,000 + 4,000: 5,000 is excluded and 4,000 is income on line 1e.
    both = compute_return(care(w2("90000", "9000", b10="5000"), w2("60000", "6000", "spouse", b10="4000"), kids=2, **NO_HELP))
    assert some(both, "f2441", "15", "17", "25", "26") == (9000, 8000, 5000, 4000)
    assert some(both, "f1040", "1a", "1e", "1z") == (150000, 4000, 154000)
    # One child: 4,000 of care, so 4,000 is excluded and 1,000 is income. 3,000 - 4,000 leaves no credit: Part II is blank.
    one = compute_return(care(w2("90000", "9000", b10="5000"), w2("60000", "6000", "spouse"), **NO_HELP))
    assert some(one, "f2441", "25", "26", "7", "11") == (4000, 1000, None, None)


def test_care_and_a_spouse_who_earned_nothing():
    given = care(w2("90000", "9000"))
    assert asked(given) == {("spouse", "full_time_student"), ("spouse", "unable_to_care_for_self")}
    no = {"spouse.full_time_student": False, "spouse.unable_to_care_for_self": False}
    assert "f2441" not in compute_return(care(w2("90000", "9000"), **no)).forms
    assert codes(care(w2("90000", "9000"), **{**no, "spouse.full_time_student": True})) == {
        "student_or_disabled_spouse_not_covered"}


def test_care_on_a_separate_return():
    kid = {"kids": [child()], "child_care": True, **of("each", 1, **HOME), **NUMBERS}
    given = facts(w2("90000", "9000"), status=APART, **SEPARATE, **kid)
    assert asked(given) == {("taxpayer", "separated_from_spouse")}
    assert "f2441" not in compute_return(facts(w2("90000", "9000"), status=APART, separated_from_spouse=False, **SEPARATE,
                                               **kid)).forms


# ── school ───────────────────────────────────────────────────────────────────
def test_education_credits():
    # Two students with 3,000 and 4,000: 2,000 + 25% x 1,000 = 2,250, and 2,500: 4,750; 40% = 1,900 on line 29; 2,850. The
    # spouse, past four years: 20% x 3,000 = 600. 3,450 on Schedule 3 line 3. Tax 15,898; 1,000 for the two dependents.
    student = child(date(2005, 5, 5))
    given = facts(w2("150000", "15000"), status=JOINT, kids=[student, student], other_items=["education_costs"], **NUMBERS,
                  **{"education_expenses": D(0), "spouse.education_expenses": D(3000), "spouse.half_time_toward_degree": True,
                     "spouse.aotc_claimed_four_years": False, "spouse.finished_four_years": True, "spouse.drug_felony": False,
                     "spouse.eligible_school": True},
                  **of("each", 2, **HOME, **AOTC, full_time_student=True, education_expenses=D(4000)))
    given.answers["dependent_1.education_expenses"] = D(3000)
    done = compute_return(given)
    assert some(done, "f8863", "1", "7", "8", "9", "10", "12", "18", "19", "30") == (
        4750, 4750, 1900, 2850, 3000, 600, 600, 3450, 2250)
    assert amounts(done, "f8863_2")["30"] == 2500 and amounts(done, "f8863_3") == {"31": 3000}
    assert done.boxes["f8863_3"] == ["23.no", "24.yes", "25.yes"]
    assert some(done, "f1040", "16", "19", "20", "22", "29", "34") == (15898, 1000, 3450, 11448, 1900, 5452)


def test_no_line_about_a_student_is_printed_without_an_answer():
    # Form 8863: "No—Stop!" stands at line 24, but line 23 comes before it and is printed too. After the line that stops,
    # nothing is asked: the form skips to line 31.
    said = {"other_items": ["education_costs"], "education_expenses": D(4000), "eligible_school": True, "education_books": D(0), **NUMBERS}
    lines = [("aotc_claimed_four_years", True), ("half_time_toward_degree", False), ("finished_four_years", True),
             ("drug_felony", True)]
    assert asked(facts(w2("85000", "9000"), **said)) == {("taxpayer", name) for name, _ in lines}
    printed = [["23.yes"], ["23.no", "24.no"], ["23.no", "24.yes", "25.yes"], ["23.no", "24.yes", "25.no", "26.yes"]]
    for i, (name, stops) in enumerate(lines):
        before = lines[:i]
        if before:
            assert asked(facts(w2("85000", "9000"), **said, **{name: stops})) == {("taxpayer", n) for n, _ in before}
        done = compute_return(facts(w2("85000", "9000"), **said, **{n: not s for n, s in before}, **{name: stops}))
        assert done.boxes["f8863"] == printed[i] and amounts(done, "f8863")["31"] == 4000


def test_the_education_credits_phase_out():
    # Single, MAGI 85,000: (90,000 - 85,000) / 10,000 = 0.5. 2,500 -> 1,250; 40% = 500; 750.
    said = {"other_items": ["education_costs"], "education_expenses": D(4000), **AOTC, **NUMBERS}
    done = compute_return(facts(w2("85000", "9000"), **said))
    assert some(done, "f8863", "4", "5", "7", "8", "9") == (5000, 10000, 1250, 500, 750)
    assert notes(compute_return(facts(w2("90000", "13000"), **said))) == ["education_credits_income_too_high"]


def test_form_8863_multiplies_the_dollars_on_the_form():
    # Under 80,000 line 6 is 1.000, so line 7 is line 1, and line 8 is 40% of it. 2,705.96: line 27 is 2,706, line 30 is
    # 2,000 + 25% x 706 = 2,176.50 -> 2,177, line 8 is 870.80 -> 871. From the cents it was 2,176 and 870.
    for cost, seven, eight in (("2705.96", 2177, 871), ("2893.71", 2224, 890), ("3145.64", 2287, 915)):
        given = facts(w2("60000", "5000"), other_items=["education_costs"], education_expenses=D(cost), **AOTC,
                      **NUMBERS)
        assert some(compute_return(given), "f8863", "1", "7", "8") == (seven, seven, eight)


def test_a_student_under_24_gets_no_refundable_part():
    said = {"birth_date": date(2005, 3, 1), "other_items": ["education_costs"], "education_expenses": D(4000), **AOTC,
            **NUMBERS, "full_time_student": True, "earned_over_half_support": False, "parent_alive": True}
    done = compute_return(facts(w2("30000", "1000"), **said))
    # 30,000 - 15,750 = 14,250, middle 14,275: 1,192.50 + 12% x 2,350 = 1,474.50 -> 1,475. The credit stops there.
    assert some(done, "f8863", "7", "8", "9", "19") == (2500, None, 2500, 1475) and "7.box" in done.boxes["f8863"]
    assert some(done, "f1040", "16", "20", "22", "29") == (1475, 1475, 0, None)


# ── the earned income credit ─────────────────────────────────────────────────
def test_the_lower_of_two_columns():
    # Wages 12,000 less 300 of loan interest. On 12,000 (middle 12,025): 649 - 7.65% x 1,405 = 541.52 -> 542; on 11,700
    # (middle 11,725): 564.47 -> 564. The smaller.
    done = compute_return(facts(w2("12000", "100"), form("1098-E", b1="300"), **NUMBERS, **EIC))
    assert some(done, "f1040", "11b", "27a", "34") == (11700, 542, 642)


def test_a_separate_return_and_the_earned_income_credit():
    kid = {"kids": [child()], **of("each", 1, **HOME, lived_with_you_in_us=True), **NUMBERS, **EIC, **SEPARATE,
           "spouse.resident_all_year": True}
    apart = compute_return(facts(w2("20000", "0"), status=APART, separated_from_spouse=True, **kid))
    assert amounts(apart)["27a"] == 4328 and "mfs_hoh_lived_apart" in apart.boxes["f1040"]  # the flat part, one child
    together = compute_return(facts(w2("20000", "0"), status=APART, separated_from_spouse=False, **kid))
    assert "27a" not in amounts(together)


# Instructions for Form 1040 (2025), pp. 40-46, in their order: line 11b (no box), the number (box), the spouse's residency (box),
# investment income (no box), a separate return and the age (no box), the home (box), the table on no earned income (box). The
# draft for 2026 has the same steps. The limits: 19,104 without a child, 50,434 with one; for 2026 19,540.
NO_NUMBER = {**NUMBERS, "ssn_valid_for_work": False}
WAS_AWAY = {"spouse.resident_all_year": False}
KID = {"kids": [child()], **of("each", 1, **HOME, lived_with_you_in_us=True)}
YOUNG = {"birth_date": date(2003, 3, 1)}
INTEREST = {"interest_adjustments": False, "foreign_trust": False}
DEPENDENT = {"claimed_as_dependent": True, "claimant_has_to_file": True}
BOTH_HERE = {"spouse.main_home_in_us": True}
NEW = {"citizen_or_work_authorized": True, "citizen_or_qualified_alien": True}


@pytest.mark.parametrize("papers, said, box", [
    ([w2("15000")], {**NO_NUMBER, **YOUNG}, True),
    ([w2("15000")], {**NUMBERS, **YOUNG}, False),
    ([w2("15000")], {**NO_NUMBER, "status": APART, **SEPARATE}, True),
    ([w2("15000")], {**NUMBERS, "status": APART, **SEPARATE}, False),
    ([w2("15000")], {**NUMBERS, "status": APART, **SEPARATE, **WAS_AWAY}, True),
    ([w2("19104")], {**NO_NUMBER, "status": APART, **SEPARATE, **WAS_AWAY}, False),     # the income comes first
    ([w2("5000"), form("1099-INT", b1="12500")], {**NO_NUMBER, **INTEREST}, True),
    ([w2("5000"), form("1099-INT", b1="12500")], {**NUMBERS, **INTEREST}, False),       # over 11,950
    ([w2("20000")], {**NUMBERS, **YOUNG, "status": JOINT, "spouse.birth_date": date(2003, 5, 1), "spouse.ssn_valid_for_work": False}, True),
    ([form("1099-INT", b1="10000")], {**NUMBERS, **EIC, **INTEREST}, True),
    ([form("1099-INT", b1="10000")], {**NUMBERS, "birth_date": date(2001, 3, 1), **INTEREST}, False),          # stopped at the age, before the table
    # Married, one child, not apart from the spouse for the last six months.
    ([w2("30000")], {**NUMBERS, "status": APART, **SEPARATE, **KID, "separated_from_spouse": False}, False),
    ([w2("30000")], {**NUMBERS, "status": APART, **SEPARATE, **KID, "separated_from_spouse": False, **WAS_AWAY}, True),
    # One person alone, 40 unless it says otherwise.
    ([w2("40000")], {**NUMBERS, **EIC}, False),
    ([w2("19104")], NO_NUMBER, False),
    ([w2("12000")], {**NO_NUMBER, "birth_date": date(1955, 3, 1)}, True),
    ([w2("10000")], {**NUMBERS, **EIC, "main_home_in_us": False}, True),
    ([w2("10000")], {**NUMBERS, **EIC, **YOUNG, "main_home_in_us": False}, False),      # the age comes before the home
    ([w2("10000")], {**NUMBERS, **EIC, "eic_child_of_another": True, "eic_other_has_to_file": True}, True),
    ([w2("10000")], {**NUMBERS, **EIC, **DEPENDENT}, False),
    ([w2("10000")], {**NUMBERS, **EIC, **DEPENDENT, "main_home_in_us": False}, True),
    ([w2("0")], {**NUMBERS, **EIC}, True),
    # Interest and nothing earned.
    ([form("1099-INT", b1="5000")], {**NUMBERS, **EIC, **INTEREST, **DEPENDENT}, False),
    ([form("1099-INT", b1="5000")], {**NUMBERS, **EIC, **INTEREST, "main_home_in_us": False}, True),
    ([form("1099-INT", b1="12500")], {**NUMBERS, **EIC, **INTEREST}, False),
    ([form("1099-INT", b1="12500")], {**NO_NUMBER, **EIC, **INTEREST}, True),
    ([form("1099-INT", b1="12500")], {**NUMBERS, **INTEREST, "status": APART, **SEPARATE, **WAS_AWAY}, True),
    # A couple. The limit without a child is 26,214.
    ([w2("26214")], {**NUMBERS, **EIC, **BOTH_HERE, "status": JOINT, "spouse.ssn_valid_for_work": False}, False),
    ([w2("20000")], {**NUMBERS, **EIC, **BOTH_HERE, **YOUNG, "status": JOINT, "spouse.birth_date": date(2003, 5, 1)}, False),
    ([w2("20000")], {**NUMBERS, **EIC, "status": JOINT, "spouse.main_home_in_us": False}, True),
    # The head of a household: a child without a number brings no credit and no box, a child and nothing earned the box.
    ([w2("25000")], {**NUMBERS, **EIC, **KID, "kids": [child(has_ssn=False)], "dependent_1.has_itin_or_atin": True, "status": HEAD,
                     "married_at_year_end": False, "unlisted_child": False}, False),
    ([form("1099-INT", b1="5000")], {**NUMBERS, **EIC, **INTEREST, **KID, "status": HEAD, "married_at_year_end": False}, True),
])
def test_the_box_on_line_27c_in_the_order_of_the_instructions(papers, said, box):
    given = facts(*papers, **said)
    done = compute_return(given)
    assert ("27c" in done.boxes["f1040"]) is box and "27a" not in amounts(done)
    assert done.boxes["f1040"].count("27c") <= 1


def test_a_small_wage_brings_the_credit_and_no_box():
    done = compute_return(facts(w2("10000"), **NUMBERS, **EIC))
    assert amounts(done)["27a"] == 649 and "27c" not in done.boxes["f1040"]     # the largest without a child


@pytest.mark.parametrize("wages, box", [("15000", True), ("19539", True), ("19540", False)])
def test_the_same_order_in_the_draft_for_2026(monkeypatch, wages, box):
    monkeypatch.setattr(calc, "_load_federal", lambda *a, **k: engine.law(2026))
    given = facts(w2(wages), **NO_NUMBER, status=APART, **SEPARATE, **NEW).model_copy(update={"year": 2026})
    assert ("27c" in compute_return(given).boxes["f1040"]) is box


@pytest.mark.parametrize("status, more", [(APART, SEPARATE), (HEAD, {**SEPARATE, "married_at_year_end": True})])
def test_a_separated_parent_whose_spouse_was_a_nonresident(status, more):
    """IRC 32(c)(1)(D) and Pub. 596 (2025), Rule 4, ask about the filer's own residency; question 4 of the instructions names the
    spouse as well. Wages 30,000, one child: 4,328 - 15.98% x (30,025 - 23,350) = 4,328 - 1,066.67 = 3,261.33 -> 3,261."""
    given = {**NUMBERS, **EIC, **KID, **more, "status": status, "separated_from_spouse": True}
    for away in (WAS_AWAY, {}, {"spouse.resident_all_year": True}):
        done = compute_return(facts(w2("30000"), **given, **away))
        assert amounts(done)["27a"] == 3261 and "27c" not in done.boxes["f1040"]
        assert ("eic_spouse_was_nonresident" in notes(done)) is (away == WAS_AWAY)


def test_too_much_investment_income():
    # The limit is 11,950 (p. 41); 11,951 ends the credit without a question.
    given = {"kids": [child()], "status": HEAD, "married_at_year_end": False, "interest_adjustments": False,
             "foreign_trust": False, **NUMBERS, **of("each", 1, **HOME)}
    assert ("dependent_1", "lived_with_you_in_us") in asked(facts(w2("12000"), form("1099-INT", b1="11950"), **given))
    assert "27a" not in amounts(compute_return(facts(w2("12000"), form("1099-INT", b1="11951"), **given)))


# ── what refuses ─────────────────────────────────────────────────────────────
def test_the_minimum_tax_by_hand():
    rule, rates = engine.law(2025).credits.alternative_minimum_tax, engine.law(2025).tax.capital_gains_brackets
    # 500,000 - 88,100 = 411,900 x 28% - 4,782 = 110,550.
    assert tentative_minimum_tax(rule, rates, "single", 500000, 0, 460000) == 110550
    # Joint: 137,000 - 25% x (1,600,000 - 1,252,700) = 50,175; 1,549,825 taxed. 49,825 x 26% = 12,954.50 -> 12,955. Of
    # 1,500,000: 96,700 - 68,500 = 28,200 at 0; 600,050 - 96,700 = 503,350 at 15% = 75,502.50 -> 75,503; 968,450 at 20%
    # = 193,690. 282,148.
    assert tentative_minimum_tax(rule, rates, JOINT, 1600000, 1500000, 68500) == 282148
    # Separate: 25% x 99,650 = 24,912.50 -> 24,913 is added; no exemption; 1,024,913 x 28% - 2,391 = 284,584.64.
    assert tentative_minimum_tax(rule, rates, APART, 1000000, 0, 980000) == 284585


def test_a_large_gain_brings_the_minimum_tax():
    gain = form("1099-DIV", b1a="0", b2a="1500000")
    assert codes(facts(w2("100000", "300000"), gain, status=JOINT, dividend_adjustments=False)) == {
        "alternative_minimum_tax_not_covered"}


def test_a_childs_investment_income():
    said = {"birth_date": date(2005, 3, 1), "full_time_student": True, "earned_over_half_support": False, "parent_alive": True,
            "interest_adjustments": False, "foreign_trust": False}
    wages = w2("20000", "100")
    assert codes(facts(wages, form("1099-INT", b1="2701"), **said)) == {"child_unearned_income_tax_not_covered"}
    assert compute_return(facts(wages, form("1099-INT", b1="2700"), **said))
    assert compute_return(facts(wages, form("1099-INT", b1="2701"), **{**said, "earned_over_half_support": True}))


def test_the_savers_credit():
    # Joint: AGI at most 79,000 in 2025.
    given = {"status": JOINT, "spouse.full_time_student": False}
    assert codes(facts(w2("40000"), w2("39000", "0", "spouse", b12a="D 500"), **given)) == {"savers_credit_may_be_due"}
    assert compute_return(facts(w2("40000"), w2("39001", "0", "spouse", b12a="D 500"), **given))


@pytest.mark.parametrize("change,code", [
    ({"spouse.claimed_as_dependent": True, "spouse.claimant_has_to_file": True}, "dependents_of_a_dependent_not_covered"),
    ({"spouse.resident_all_year": False}, "spouse_not_resident_all_year"),
    ({"other_items": ["gambling_or_prizes"]}, "item_not_covered"),
    ({"marketplace_insurance": True}, "answer_not_covered"),
    ({"dependent_1.lived_with_you": False}, "child_elsewhere_not_covered"),
    ({"credits_disallowed_before": True}, "credit_after_disallowance_not_covered"),
])
def test_answers_that_refuse(change, code):
    given = facts(w2("120000", "9000"), status=JOINT, kids=[child()], **{**NUMBERS, **of("each", 1, **HOME), **change})
    assert codes(given) == {code}


@pytest.mark.parametrize("document,code", [
    (form("1099-INT", b1="10", b6="301"), "foreign_tax_credit_not_covered"),
    (form("1099-DIV", b1a="10", b7="301"), "foreign_tax_credit_not_covered"),
    (form("1099-DIV", b1a="10", b2b="1"), "box_not_covered"), (form("1099-INT", b1="-10"), "negative_amount"),
    (form("1099-DIV", b1a="-10"), "negative_amount"), (form("1099-DIV", b1a="10", b1b="11"), "facts_contradict"),
    (form("1099-R", b1="10"), "document_kind_not_covered"), (form("1099-INT"), "document_box_missing"),
    (sale(100, **{"1c": "01/05/2024"}), "sale_in_another_year"), (sale(100, **{"1b": "spring"}), "box_not_readable"),
    (sale(100, **{"7": True}), "box_not_covered"),
])
def test_documents_that_refuse(document, code):
    assert codes(facts(w2("68000", "6800"), document, **BANK, sales_adjustments=False, sold_employer_stock=False)) == {code}


@pytest.mark.parametrize("question", ["spouse.birth_date", "spouse.blind", "spouse.resident_all_year", "taxpayer.child_care",
                                      "dependent_1.can_be_claimed", "dependent_1.lived_with_you", "taxpayer.other_items",
                                      "taxpayer.credits_disallowed_before", "taxpayer.itemizable_items"])
def test_an_open_or_unknown_answer_never_gives_a_figure(question):
    person, id_ = question.split(".")
    given = facts(w2("120000", "9000"), status=JOINT, kids=[child()], **NUMBERS, **of("each", 1, **HOME))
    del given.answers[question]
    assert (person, id_) in asked(given)
    given.unknown = [question]
    assert ("question_unknown", {"question": id_, "person": person}) in refused(given)


def test_every_figure_says_where_it_came_from():
    given = care(w2("90000", "9000", b10="5000", b17="6000"), w2("60000", "6000", "spouse"), form("1099-INT", b1="1600"),
                 form("1099-DIV", b1a="50", b1b="40"), sale(-500, reported=False), form("1098-E", b1="100"), kids=2, **BANK,
                 **NO_HELP, sales_adjustments=False, sold_employer_stock=False, foreign_trust=False)
    done = compute_return(given)
    assert {"sched_1", "sched_3", "sched_b", "sched_d", "f8949", "f2441", "sched_8812"} <= set(done.forms)
    documents = {d.id: d for d in given.documents}
    said = {*given.answers, "taxpayer.filing_status", "dependent_1.birth_date", "dependent_2.birth_date"}
    for name, lines in done.forms.items():
        for number, found in lines.items():
            source = found.source
            assert source.op in OPS and (source.inputs or source.op == "fixed_amount"), (name, number)
            for ref in source.inputs:
                if ref.document_id:
                    assert ref.box in documents[ref.document_id].boxes
                elif ref.question:
                    assert ref.question in said
                else:
                    assert ref.line in done.forms[ref.form], (name, number, ref)


# ── answers from the workspace ───────────────────────────────────────────────
def test_answers_about_a_dependent(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    told = {"kind": "user_stated"}
    ws.save_answers(expected_revision=None, profile={"household": {
        "marital_status": {"value": "married", "provenance": told},
        "dependents": [{"name": "K", "relationship": "child", "provenance": told}]}}, interview={
        "us_status": {"taxpayer": "citizen", "spouse": "citizen"},
        "return_answers": {"dependent_1.lived_with_you": True, "dependent_2.lived_with_you": True}})
    found = facts_from_workspace(ws, today=date(2026, 12, 22)).problems
    unreadable = [p.params for p in found if p.code == "answer_not_readable"]
    assert [p["person"] for p in unreadable] == ["dependent_2"]  # there is one dependent


# ── employer stock ───────────────────────────────────────────────────────────
def vested(reported=False, **said):
    """Shares worth 20,000 that vested as pay, sold the same day; the broker prints a cost of 0."""
    letter = "A" if reported else "B"
    paper = ("1099-B", "taxpayer", {"1a": "100 sh EXMP", "1b": "05/05/2025", "1c": "05/05/2025", "1d": "20000", "1e": "0",
                                    "applicable_8949_checkbox": letter})
    given = facts(w2("110000", "15000"), paper, sales_adjustments=False, sold_employer_stock=True, foreign_trust=False, **NUMBERS, **said)
    given.answers |= {"d1.share_source": "rsu", "d1.adjusted_cost": D(20000), "d1.taxed_as_pay": D(20000)}
    return given


def test_the_pay_in_employer_stock_is_a_cost():
    # 110,000 - 15,750 = 94,250: 5,578.50 + 22% x (94,275 - 48,475) = 15,654.50, 15,655. Nothing is gained on the sale.
    done = compute_return(vested())
    assert amounts(done, "f8949")["short_term.1.row01.e"] == 20000 and not amounts(done, "f8949").get("short_term.1.row01.g")
    assert some(done, "f1040", "16", "37") == (15655, 655) and not amounts(done).get("7a")
    # A cost that the IRS has too stays in column (e) and is adjusted in column (g).
    done = compute_return(vested(reported=True))
    found = amounts(done, "f8949")
    assert (found.get("short_term.1.row01.e", 0), found["short_term.1.row01.g"]) == (0, -20000) and some(done, "f1040", "37") == (655,)


def test_the_pay_in_employer_stock_is_asked_for():
    given = vested()
    for question in ("taxed_as_pay", "adjusted_cost", "share_source"):
        del given.answers[f"d1.{question}"]
        assert asked(given) == {("d1", question)}
    del given.answers["taxpayer.sold_employer_stock"]
    assert asked(given) == {("taxpayer", "sold_employer_stock")}
