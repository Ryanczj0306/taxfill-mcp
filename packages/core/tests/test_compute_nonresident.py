"""nonresident_wages. Every expected figure is worked by hand beside it from the 2025 Form 1040-NR, its schedules and
instructions. All data is invented."""
from datetime import date
from decimal import Decimal

import pytest

from taxfill_core import calc, form_8959, residency
from taxfill_core.compute import engine, nonresident
from taxfill_core.compute_return import (
    Dependent,
    FactDocument,
    OutOfScope,
    Residency,
    ReturnFacts,
    compute_return,
    facts_from_workspace,
)
from taxfill_core.entered_documents import create_document
from taxfill_core.knowledge import list_treaty_countries
from taxfill_core.workspace import Workspace


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    for module in (calc, form_8959):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(2025))


ANSWERS = {
    "birth_date": date(2000, 3, 1), "other_items": [], "marketplace_insurance": False, "itemizable_items": "none",
    "estimated_payments": "none", "extension": "no", "prior_year_overpayment_applied": "none", "worked_outside_us": False,
}
STUDENT = [{"status": "F-1", "start": "2023-08-15", "end": None}]


def person(country, periods=STUDENT, days=(139, 366, 365), stays=(("2023-08-15", "2025-12-31"),), **more):
    result = residency.classify(
        periods, dict(zip((2023, 2024, 2025), days)), 2025, first_us_entry=periods[0]["start"],
        stays=[tuple(map(date.fromisoformat, s)) for s in stays] if stays else None, **more)
    assert result.classification == "nonresident"
    return Residency(status="nonresident", country=country, result=result.model_dump(mode="json"),
                     statuses_in_year=[p["status"] for p in periods if (p["end"] or "2025") >= "2025"])


def w2(**boxes):
    return FactDocument(id="w", kind="W-2", payer="Example Systems", boxes={k.removeprefix("b"): v for k, v in boxes.items()})


def slip(id_="s", **boxes):
    return FactDocument(id=id_, kind="1042-S", payer="Example University", boxes={k.removeprefix("b"): v for k, v in boxes.items()})


def facts(country, *documents, residency=None, status="single", dependents=(), **answers):
    said = {k: v for k, v in {**ANSWERS, **answers}.items() if v is not None}
    return ReturnFacts(
        year=2025, form="1040-NR", filing_status=status, residency=residency or person(country), documents=list(documents),
        dependents=list(dependents), answers={f"taxpayer.{k}": v for k, v in said.items()})


def amounts(done, form="f1040nr"):
    return {name: line.amount for name, line in done.forms.get(form, {}).items()}


def codes(given):
    with pytest.raises(OutOfScope) as exc:
        compute_return(given)
    return {p.params.get("question") if p.code == "question_open" else p.code for p in exc.value.problems}


def noted(done):
    return {n.code for n in done.notes}


# ── figures ──────────────────────────────────────────────────────────────────
def test_wages_with_state_tax_whole_form():
    # Schedule A: state tax 1,000 + gifts 200 = 1,200. 40,000 - 1,200 = 38,800, no standard deduction. Tax Table row
    # 38,800-38,850 at 38,825: 1,192.50 + 12% x (38,825 - 11,925) = 1,192.50 + 3,228 = 4,420.50 -> 4,421. Withheld 4,500.
    done = compute_return(facts(
        "Brazil", w2(b1="40000", b2="4500", b17="1000"), itemizable_items="gifts", charity_not_cash=Decimal(0),
        itemized_amounts={"charity": Decimal("200")}))
    assert amounts(done) == {
        "1a": 40000, "1z": 40000, "9": 40000, "11a": 40000, "11b": 40000, "12": 1200, "14": 1200, "15": 38800, "16": 4421,
        "18": 4421, "22": 4421, "24": 4421, "25a": 4500, "25d": 4500, "33": 4500, "34": 79, "35a": 79}
    assert amounts(done, "sched_a_nr") == {"1a": 1000, "1b": 1000, "2": 200, "5": 200, "8": 1200}
    assert (done.form, done.scope_id, done.outcome.kind, done.outcome.amount) == ("1040-NR", "nonresident_wages", "refund", 79)
    assert {"treaty_not_checked", "form_8843_goes_with_it", "schedule_oi_open"} == noted(done)


CHINA = {"treaty_exemption": "claim"}


def test_chinese_student_all_in_the_w2():
    # Article 20(c): 5,000 of 30,000 is exempt, so line 1a is 25,000 (i1040nr p. 18, Example 2). The state taxed all 30,000:
    # 5,000/30,000 of its 900 belongs to exempt wages, 750 stays. 24,250 taxable; row 24,250-24,300 at 24,275:
    # 1,192.50 + 12% x 12,350 = 1,192.50 + 1,482 = 2,674.50 -> 2,675. Withheld 2,000: 675 owed.
    done = compute_return(facts("China", w2(b1="30000", b2="2000", b16="30000", b17="900"), **CHINA))
    got = amounts(done)
    assert (got["1a"], got["1k"], got["12"], got["15"], got["16"], got["37"]) == (25000, 5000, 750, 24250, 2675, 675)
    assert amounts(done, "sched_oi") == {"treaty_1.exempt_amount": 5000, "1e": 5000}
    assert done.entries["sched_oi"]["treaty_1.country"] == "China"
    assert done.entries["sched_oi"]["treaty_1.article"].startswith("20")
    assert {"treaty_statement_for_w2_wages", "state_tax_on_exempt_wages_left_out"} <= noted(done)


def test_chinese_student_with_a_1042_s():
    # Example 1: the 5,000 is on Form 1042-S and already out of box 1. The state taxed only the 25,000, so all 750 counts.
    done = compute_return(facts(
        "China", w2(b1="25000", b2="2000", b16="25000", b17="750"), slip(b1="20", b2="5000", b3a="04"), **CHINA))
    got = amounts(done)
    assert (got["1a"], got["1k"], got["12"], got["16"], got["37"]) == (25000, 5000, 750, 2675, 675)
    assert not {"treaty_statement_for_w2_wages", "state_tax_on_exempt_wages_left_out"} & noted(done)


def test_the_1042_s_uses_the_exemption_first():
    # 3,000 on the 1042-S leaves 2,000 of the 5,000 for the W-2.
    done = compute_return(facts("China", w2(b1="10000", b2="0"), slip(b1="18", b2="3000", b3a="4"), **CHINA))
    assert (amounts(done)["1a"], amounts(done)["1k"]) == (8000, 5000)
    assert codes(facts("China", w2(b1="10000", b2="0"), slip(b1="18", b2="5001", b3a="04"), **CHINA)) == {"treaty_amount_over_limit"}


@pytest.mark.parametrize("country,wages,exempt", [
    ("South Korea", "12000", 2000), ("China", "4000", 4000),
    ("Canada", "10000", 10000), ("Canada", "10001", None), ("Mexico", "9000", None),  # Canada: all or nothing
])
def test_other_exemptions(country, wages, exempt):
    done = compute_return(facts(country, w2(b1=wages, b2="100"), treaty_exemption=exempt and "claim"))
    assert amounts(done).get("1k") == exempt
    assert amounts(done)["1a"] == int(wages) - (exempt or 0)


def test_indian_student_takes_the_standard_deduction():
    # 30,000 - 15,750 = 14,250. Row 14,250-14,300 at 14,275: 1,192.50 + 12% x 2,350 = 1,474.50 -> 1,475. 1,500 withheld.
    claim = {"treaty_standard_deduction": "claim", "blind": False, "claimed_as_dependent": False}
    paid = w2(b1="30000", b2="1500", b17="900", b16="30000")
    done = compute_return(facts("India", paid, **claim))
    assert (amounts(done)["12"], amounts(done)["16"], done.outcome.amount) == (15750, 1475, 25)
    assert "sched_a_nr" not in done.forms and "1k" not in amounts(done)
    # Not claimed: only the state tax. 29,100 at 29,125: 1,192.50 + 12% x 17,200 = 3,256.50 -> 3,257.
    done = compute_return(facts("India", paid, treaty_standard_deduction="do_not_claim"))
    assert (amounts(done)["12"], amounts(done)["16"]) == (900, 3257) and "treaty_exemption_not_claimed" in noted(done)
    assert codes(facts("India", paid)) == {"treaty_standard_deduction"}
    assert codes(facts("India", paid, **{**claim, "claimed_as_dependent": True})) == {"claimed_as_dependent_not_covered"}
    separate = {**claim, "spouse_itemizes": True}
    assert codes(facts("India", paid, status="married_filing_separately", **separate)) == {"treaty_claim_not_covered"}


def test_student_loan_interest():
    loan = FactDocument(id="l", kind="1098-E", boxes={"1": "3000"})
    paid = w2(b1="40000", b2="0")
    done = compute_return(facts("Brazil", paid, loan, claimed_as_dependent=False))  # at most 2,500
    assert (amounts(done)["10"], amounts(done)["11a"], amounts(done, "sched_1")["21"]) == (2500, 37500, 2500)
    done = compute_return(facts("Brazil", paid, loan, claimed_as_dependent=False, status="married_filing_separately"))
    assert "10" not in amounts(done) and "student_loan_interest_not_allowed" in noted(done)


def test_scholarship_exempt_by_treaty():
    given = [w2(b1="6000", b2="0"), slip(b1="16", b2="9000", b3a="04", b7a="10")]
    done = compute_return(facts("China", *given, **CHINA))
    assert (amounts(done)["1a"], amounts(done)["1k"], amounts(done)["25g"]) == (1000, 14000, 10)
    assert amounts(done, "sched_oi") == {"treaty_1.exempt_amount": 5000, "treaty_2.exempt_amount": 9000, "1e": 14000}


def test_other_taxes_and_payments():
    # Medicare wages 210,000: 0.9% x 10,000 = 90. Box 6: 1.45% x 210,000 + 90 = 3,135, so 90 was withheld beyond 1.45%.
    # Social Security 10,918.20 + 1,000 from two employers is 1,000 over the 10,918.20 limit.
    one = w2(b1="200000", b2="50000", b3="176100", b4="10918.20", b5="200000", b6="2900")
    two = FactDocument(id="x", kind="W-2", payer="Example Two",
                       boxes={"1": "10000", "2": "0", "3": "10000", "4": "1000", "5": "10000", "6": "235"})
    who = person("Brazil", [{"status": "H-1B", "start": "2025-09-01", "end": None}], (0, 0, 122), (("2025-09-01", "2025-12-31"),))
    got = amounts(compute_return(facts("Brazil", one, two, residency=who)))
    assert (got["23b"], got["25c"], got["31"], got["33"]) == (90, 90, 1000, 51090)
    assert got["24"] == got["22"] + 90


# ── choices, notes and refusals ──────────────────────────────────────────────
def test_a_treaty_is_the_persons_choice():
    paid = w2(b1="30000", b2="2000")
    assert codes(facts("China", paid)) == {"treaty_exemption"}
    done = compute_return(facts("China", paid, treaty_exemption="do_not_claim"))
    assert amounts(done)["1a"] == 30000 and "treaty_exemption_not_claimed" in noted(done)
    assert codes(facts("Brazil", paid, **CHINA)) == {"treaty_claim_not_covered"}
    assert codes(facts("Brazil", paid, slip(b1="20", b2="500", b3a="04"))) == {"treaty_claim_not_covered"}
    assert codes(facts("China", paid, slip(b1="20", b2="500", b3a="04"), treaty_exemption="do_not_claim")) == {"facts_contradict"}
    assert codes(facts(None, paid, residency=person(None))) == {"citizenship"}


def test_a_scholar_is_not_a_student():
    scholar = [{"status": "J-1 research scholar", "start": "2024-08-15", "end": None}]
    who = person("China", scholar, (0, 139, 365), (("2024-08-15", "2025-12-31"),))
    paid = w2(b1="30000", b2="2000")
    assert codes(facts("China", paid, residency=who)) == {"treaty_exemption"}
    assert codes(facts("China", paid, residency=who, treaty_exemption="claim")) == {"treaty_claim_not_covered"}


def test_a_change_of_status_leaves_the_student_wages_open():
    who = person("China", [{**STUDENT[0], "end": "2025-09-30"}, {"status": "H-1B", "start": "2025-10-01", "end": None}])
    assert codes(facts("China", w2(b1="30000", b2="2000"), residency=who, **CHINA)) == {"treaty_status_changed"}
    done = compute_return(facts("China", w2(b1="30000", b2="2000"), residency=who, treaty_exemption="do_not_claim"))
    assert done.entries["sched_oi"]["f.details"] == "Changed status from F-1 to H-1B on 10/01/25"
    assert "f.yes" in done.boxes["sched_oi"] and done.entries["sched_oi"]["e"] == "H-1B"


def test_schedule_oi_says_what_is_recorded_and_names_the_rest():
    who = person("Brazil", days=(139, 366, 346), stays=(("2023-08-15", "2025-06-10"), ("2025-06-30", "2025-12-31")),
                 prior_year_return_form="1040-NR")
    done = compute_return(facts("Brazil", w2(b1="30000", b2="2000"), residency=who))
    assert done.entries["sched_oi"] == {
        "a": "Brazil", "e": "F-1", "g.visit_1.entered": "01/01/25", "g.visit_1.departed": "06/10/25",
        "g.visit_2.entered": "06/30/25", "h.2023": "139", "h.2024": "366", "h.2025": "346", "i.details": "2024, Form 1040-NR"}
    assert done.boxes["sched_oi"] == ["f.no", "i.yes", "k.no"]
    assert next(n.params for n in done.notes if n.code == "schedule_oi_open") == {"items": ["b", "c", "d1", "d2", "j"]}


def test_what_a_nonresident_cannot_deduct_is_said():
    done = compute_return(facts(
        "Brazil", w2(b1="30000", b2="2000"), itemizable_items="mortgage", itemized_amounts={"mortgage_interest": Decimal("9000")},
        dependents=[Dependent(name="A")]))
    assert "12" not in amounts(done)
    assert {"deductions_not_allowed_for_nonresident", "dependents_not_allowed_for_nonresident"} <= noted(done)
    assert "dependents_not_covered" in codes(facts("Mexico", w2(b1="30000", b2="2000"), dependents=[Dependent(name="A")]))


def test_social_security_taken_from_a_student():
    done = compute_return(facts("Brazil", w2(b1="30000", b2="2000", b4="1860", b5="30000", b6="435")))
    assert "social_security_withheld_while_exempt" in noted(done)


@pytest.mark.parametrize("change,code", [
    ({"status": "married_filing_jointly"}, "filing_status_not_covered"), ({"status": "head_of_household"}, "filing_status_not_covered"),
    ({"birth_date": date(1955, 1, 1)}, "age_65_not_covered"), ({"worked_outside_us": True}, "answer_not_covered"),
    ({"other_items": ["taxable_scholarship"]}, "item_not_covered"), ({"first_year_choice_last_year": True}, "answer_not_covered"),
    ({"itemizable_items": "x", "itemized_amounts": {"state_local_tax": Decimal(5)}}, "item_not_covered"),
    ({"itemizable_items": "x", "charity_not_cash": Decimal(0), "itemized_amounts": {"charity": Decimal(6001)}}, "charity_limit_not_covered"),
    ({"itemizable_items": "x", "charity_not_cash": Decimal(5), "itemized_amounts": {"charity": Decimal(5)}}, "item_not_covered"),
])
def test_refusals(change, code):
    assert code in codes(facts("Brazil", w2(b1="30000", b2="2000"), **change))


def test_state_tax_limits():
    # 20,000 on a separate return; the reduction over 500,000 on a single one.
    paid = w2(b1="240000", b2="50000", b17="20001", b5="240000", b6="3840", b4="0")
    assert codes(facts("Brazil", paid, status="married_filing_separately")) == {"state_tax_limit_not_covered"}
    assert amounts(compute_return(facts("Brazil", paid)))["12"] == 20001


def test_income_codes_without_a_rule_refuse():
    paid = w2(b1="30000", b2="2000")
    for code, exemption in (("17", "04"), ("19", "04"), ("16", "02"), ("42", ""), ("20", "")):
        assert codes(facts("Brazil", paid, slip(b1=code, b2="500", b3a=exemption))) == {"income_code_not_covered"}, code


def test_alternative_minimum_tax_cannot_apply():
    # Form 6251 (2025): state tax is added back. Exemption 88,100 (68,650 separate), from 626,350 less 25%; 26%, and 28%
    # over 239,100 (119,550 separate). State tax above its limit refuses, so its most is 40,000 (20,000), and over 500,000
    # (250,000) of income no more than the reduced limit.
    from taxfill_core.schedule_a import salt_limit

    for status, exemption, first in (("single", 88100, 239100), ("married_filing_separately", 68650, 119550)):
        for wages in range(0, 700_000, 1000):
            most, *_ = salt_limit(engine.law(2025).tax.salt_cap, wages, status)
            for state in (0, min(most, wages * 15 // 100)):  # no state withholds more than 15%
                base = max(0, wages - max(0, exemption - max(0, wages - 626350) // 4))
                minimum = 0.26 * min(base, first) + 0.28 * max(0, base - first)
                regular = calc.tax_from_taxable_income(wages - state, status, 2025).tax
                assert regular >= minimum - 1, (status, wages, state)


# ── knowledge and the workspace ──────────────────────────────────────────────
def test_every_treaty_file_has_its_investment_rates():
    for country in list_treaty_countries():
        rates = nonresident.investment_rates(country)
        assert rates.citation.url.startswith("https://www.irs.gov/")
        for kind in ("dividends", "interest", "royalties_industrial", "royalties_film_tv", "royalties_copyright", "capital_gains"):
            found = getattr(rates, kind)
            assert found.rate is None or 0 <= found.rate <= Decimal("0.30"), (country, kind)


def test_from_a_workspace(tmp_path):
    told = {"kind": "user_stated"}

    def a(value):
        return {"value": value, "provenance": told}

    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(expected_revision=None, profile={
        "identity": {"dob": a("2000-03-01"), "us_person": a(False), "citizenship_country": a("China")},
        "immigration": {"first_us_entry": a("2023-08-15"), "visa_timeline": [
            {"status": "F-1", "start": "2023-08-15", "end": None, "provenance": told}]},
        "household": {"marital_status": a("unmarried"), "hoh_qualifying_person": a(False)},
        "income_documents": [{"kind": "1095-A", "status": "not_applicable", "provenance": told}],
        "deductions_and_payments": {"2025": {k: a("none") for k in (
            "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied")}},
    }, interview={
        "us_status": {"taxpayer": "neither"}, "no_dependents": True,
        "presence": {"taxpayer": {"trips": [], "no_trips": True, "day_counts": {}}},
        "return_answers": {"taxpayer.other_items": [], "taxpayer.treaty_exemption": "claim", "taxpayer.worked_outside_us": False}})
    create_document(ws, kind="W-2", payer="Example Systems", boxes={"1": "30000", "2": "2000", "16": "30000", "17": "900"})
    found = facts_from_workspace(ws, today=date(2026, 12, 22))
    assert found.problems == [] and found.scope_id == "nonresident_wages"
    done = compute_return(found.facts)
    assert (done.outcome.kind, done.outcome.amount) == ("owed", 675)
    assert done.entries["sched_oi"]["h.2025"] == "365"
