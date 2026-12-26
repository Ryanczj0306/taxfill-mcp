"""nonresident_wages. Every expected figure is worked by hand beside it from the 2025 Form 1040-NR, its schedules and
instructions. All data is invented."""
import inspect
import re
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
    "sold_employer_stock": False,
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
    """Box 10, the credit, is box 7a when it is not given: boxes 8 and 9 are empty on that form."""
    given = {k.removeprefix("b"): v for k, v in boxes.items()}
    return FactDocument(id=id_, kind="1042-S", payer="Example University", boxes={"10": given.get("7a", "0"), **given})


def facts(country, *documents, residency=None, status="single", dependents=(), **answers):
    said = {k: v for k, v in {**ANSWERS, **answers}.items() if v is not None}
    return ReturnFacts(
        year=2025, form="1040-NR", filing_status=status, residency=residency or person(country), documents=list(documents),
        dependents=list(dependents), answers={f"taxpayer.{k}": v for k, v in said.items()} | {
            f"{d.id}.loan_in_own_name": True for d in documents if d.kind == "1098-E"})


def amounts(done, form="f1040nr"):
    return {name: line.amount for name, line in done.forms.get(form, {}).items()}


def codes(given):
    with pytest.raises(OutOfScope) as exc:
        compute_return(given)
    return {p.params.get("question") if p.code == "question_open" else p.code for p in exc.value.problems}


def noted(done):
    return {n.code for n in done.notes}


def left_open(done):
    """The questions the return was worked without, by the note that says so."""
    return {n.code: n.params["questions"] for n in done.notes if "questions" in n.params}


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
    # Not decided yet: the same figures, and the note says what they leave out.
    done = compute_return(facts("India", paid))
    assert (amounts(done)["12"], amounts(done)["16"]) == (900, 3257) and "treaty_exemption_not_claimed" not in noted(done)
    assert left_open(done) == {"treaty_not_claimed": ["taxpayer.treaty_standard_deduction"]}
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


def test_student_loan_interest_with_little_or_no_pay():
    # 1,000 - 2,500 is below zero. That is no gift over a limit, and the taxable income is zero.
    loan = FactDocument(id="l", kind="1098-E", boxes={"1": "3000"})
    done = compute_return(facts("Brazil", w2(b1="1000", b2="50"), loan, claimed_as_dependent=False))
    assert (amounts(done)["10"], amounts(done)["11a"], amounts(done).get("15", 0), done.outcome.amount) == (2500, -1500, 0, 50)
    # No pay: nothing connected with a U.S. business to take it from. 30% of 1,000 stays due.
    paid = FactDocument(id="d", kind="1099-DIV", payer="Example Fund", boxes={"1a": "1000"})
    done = compute_return(facts("Brazil", paid, loan, claimed_as_dependent=False, dividends_from_us_companies=True))
    assert "sched_1" not in done.forms and "10" not in amounts(done) and amounts(done)["24"] == 300
    assert "student_loan_interest_not_allowed" in noted(done)


def test_school_costs_bring_no_credit_and_stop_nothing():
    # i1040nr (2025) p. 37: "Persons filing Form 1040-NR cannot claim education credits". 9,000 - 150 of state tax = 8,850.
    # Row 8,850-8,900, middle 8,875: 887.50 -> 888. Withheld 500: 388 owed.
    paid = w2(b1="9000", b2="500", b17="150", b16="9000")

    def school(id_="t", **boxes):
        return FactDocument(id=id_, kind="1098-T", payer="Example University", boxes={k[1:]: v for k, v in boxes.items()})

    plain = compute_return(facts("Kazakhstan", paid))
    assert (amounts(plain)["16"], plain.outcome.amount, "education_credit_not_open" in noted(plain)) == (888, 388, False)
    costs = {"other_items": ["education_costs"], "education_expenses": Decimal(21000), "aotc_claimed_four_years": False,
             "half_time_toward_degree": True, "finished_four_years": False, "drug_felony": True, "credits_disallowed_before": True}
    for documents, said in (((school(b1="21000", b5="0"),), {}), ((), {"other_items": ["education_costs"]}), ((), costs),
                            ((school(b1="21000"), school("u", b1="21000")), {})):  # typed twice: no figure to count twice
        done = compute_return(facts("Kazakhstan", paid, *documents, **said))
        assert done.forms == plain.forms and "education_credit_not_open" in noted(done)
        assert "scholarship_above_tuition" not in noted(done)
    done = compute_return(facts("Kazakhstan", paid, school(b1="21000", b5="24000")))
    assert done.forms == plain.forms
    assert [n.params for n in done.notes if n.code == "scholarship_above_tuition"] == [{"document_id": "t"}]


def test_student_loan_interest_ticked_and_entered():
    loan = FactDocument(id="l", kind="1098-E", boxes={"1": "3000"})
    said = {"claimed_as_dependent": False, "other_items": ["student_loan_interest"]}
    done = compute_return(facts("Brazil", w2(b1="40000", b2="0"), loan, **said))
    assert (amounts(done)["10"], amounts(done)["11a"]) == (2500, 37500)
    assert codes(facts("Brazil", w2(b1="40000", b2="0"), **said)) == {"document_missing"}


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
def test_a_year_without_any_w2():
    # Nothing says that a Form W-2 is missing: the person is asked. A Form 1042-S that is not covered says why by itself.
    assert codes(facts("Brazil")) == {"any_w2"}
    assert codes(facts("Brazil", any_w2=True)) == {"document_missing"}
    # A form that never came does not say that there was no job, and the last day to file hangs on that: IRC 6072(c).
    assert codes(facts("Brazil", any_w2=False)) == {"any_job"}
    for job in (True, False):
        assert codes(facts("Brazil", any_w2=False, any_job=job)) == {"pay_without_w2_not_covered"}
    scholar = [{"status": "J-1 research scholar", "start": "2024-08-15", "end": None}]
    who = person("China", scholar, (0, 139, 365), (("2024-08-15", "2025-12-31"),))
    assert codes(facts("China", slip(b1="19", b2="40000", b3a="04"), residency=who)) == {"income_code_not_covered"}


def test_pay_that_was_told_of_is_not_left_out_of_a_return_on_investments():
    """Interest alone makes a return, due June 15. Somebody who told of pay has another one, due April 15."""
    interest = FactDocument(id="i", kind="1099-INT", payer="Example Bank", boxes={"1": "50"})
    said = {"interest_from_bank_deposits": True}
    assert compute_return(facts("Brazil", interest, **said))
    assert codes(facts("Brazil", interest, **said, any_w2=True)) == {"document_missing"}
    assert codes(facts("Brazil", interest, **said, any_w2=False, any_job=True)) == {"pay_without_w2_not_covered"}
    assert codes(facts("Brazil", interest, **said, other_items=["tip_income"])) == {"any_w2"}
    assert compute_return(facts("Brazil", interest, **said, any_w2=False, any_job=False))


@pytest.mark.parametrize(("year", "code", "boxes", "pay"), [
    (2025, "20", {}, True), (2025, "18", {}, True), (2025, "19", {}, True), (2025, "19", {"3a": "04"}, False), (2025, "17", {}, False),
    (2025, "16", {}, False), (2026, "20", {"3a": "04", "3b": "0"}, False)])
def test_which_form_1042_s_has_wages_of_an_employer(year, code, boxes, pay):
    """Code 17 is for independent services. What a treaty exempts "is excepted from wages": 26 CFR 31.3401(a)(6)-1(f)."""
    assert nonresident.pay_slip(year, FactDocument(id="s", kind="1042-S", boxes={"1": code, "2": "900", **boxes})) is pay


def test_a_treaty_is_the_persons_choice():
    paid = w2(b1="30000", b2="2000")
    done = compute_return(facts("China", paid, treaty_exemption="do_not_claim"))
    assert amounts(done)["1a"] == 30000 and "treaty_exemption_not_claimed" in noted(done) and not left_open(done)
    # No answer yet, or "I don't know": nothing is claimed for the person, and the figures are there.
    for unknown in ([], ["taxpayer.treaty_exemption"]):
        given = facts("China", paid)
        given.unknown += unknown
        without = compute_return(given)
        assert without.forms == done.forms and "treaty_exemption_not_claimed" not in noted(without)
        assert left_open(without) == {"treaty_not_claimed": ["taxpayer.treaty_exemption"]}
    # Pay that a Form 1042-S already shows as exempt belongs on line 1k or on line 1a: that needs the answer.
    assert codes(facts("China", paid, slip(b1="20", b2="500", b3a="04"))) == {"treaty_exemption"}
    assert codes(facts("Brazil", paid, **CHINA)) == {"treaty_claim_not_covered"}
    assert codes(facts("Brazil", paid, slip(b1="20", b2="500", b3a="04"))) == {"treaty_claim_not_covered"}
    assert codes(facts("China", paid, slip(b1="20", b2="500", b3a="04"), treaty_exemption="do_not_claim")) == {"facts_contradict"}
    assert codes(facts(None, paid, residency=person(None))) == {"citizenship"}


def test_the_student_article_is_for_the_student_not_for_the_family():
    # The residency test leaves the days of an F-2 or J-2 out like the student's. A treaty's student article does not reach
    # them: nothing is offered and nothing is asked.
    paid = w2(b1="8000", b2="700")
    for country, claim in (("China", "treaty_exemption"), ("India", "treaty_standard_deduction")):
        assert left_open(compute_return(facts(country, paid))) == {"treaty_not_claimed": [f"taxpayer.{claim}"]}
        for status in ("F-2", "J-2 dependent of a J-1 student"):
            family = person(country, [{"status": status, "start": "2023-08-15", "end": None}])
            assert "student" in nonresident._exempt_kinds(facts(country, paid, residency=family))
            done = compute_return(facts(country, paid, residency=family))
            assert amounts(done)["1a"] == 8000 and "treaty_exemption_not_claimed" not in noted(done) and not left_open(done)


def test_a_scholar_is_not_a_student():
    scholar = [{"status": "J-1 research scholar", "start": "2024-08-15", "end": None}]
    who = person("China", scholar, (0, 139, 365), (("2024-08-15", "2025-12-31"),))
    paid = w2(b1="30000", b2="2000")
    assert left_open(compute_return(facts("China", paid, residency=who))) == {"treaty_not_claimed": ["taxpayer.treaty_exemption"]}
    assert codes(facts("China", paid, residency=who, treaty_exemption="claim")) == {"treaty_claim_not_covered"}


WORKER = [{**STUDENT[0], "end": "2025-09-30"}, {"status": "H-1B", "start": "2025-10-01", "end": None}]


def test_a_change_of_status_asks_for_the_student_wages():
    who = person("China", WORKER).model_copy(update={"practical_training": True})
    paid = w2(b1="30000", b2="2000", b16="30000", b17="900")

    def given(*more, **answers):
        return facts("China", paid, *more, residency=who, **{**CHINA, **answers})

    assert codes(given()) == {"wages_while_student"}
    # 21,000 earned as a student, over the 5,000 of Article 20(c): the figures of test_chinese_student_all_in_the_w2. State
    # tax 900 x 25,000/30,000 = 750.
    done = compute_return(given(wages_while_student=Decimal(21000)))
    got = amounts(done)
    assert (got["1a"], got["1k"], got["12"], got["15"], got["16"], got["37"]) == (25000, 5000, 750, 24250, 2675, 675)
    assert {"treaty_student_work_is_your_position", "state_tax_on_exempt_wages_left_out"} <= noted(done)
    # That note is about OPT and STEM OPT. Without either there is nothing to say about them.
    who = person("China", WORKER)
    assert "treaty_student_work_is_your_position" not in noted(compute_return(given(wages_while_student=Decimal(21000))))
    assert "taxpayer.wages_while_student" in {
        ref.question for ref in done.forms["sched_oi"]["treaty_1.exempt_amount"].source.inputs}
    # 3,000 earned as a student: only that is exempt. 27,000 on line 1a; 900 x 27,000/30,000 = 810; 26,190 taxable. Row
    # 26,150-26,200 at 26,175: 1,192.50 + 12% x 14,250 = 2,902.50 -> 2,903. Withheld 2,000: 903 owed.
    got = amounts(compute_return(given(wages_while_student=Decimal(3000))))
    assert (got["1a"], got["1k"], got["12"], got["15"], got["16"], got["37"]) == (27000, 3000, 810, 26190, 2903, 903)
    # Nothing earned as a student: nothing is exempt, and all of the state tax counts.
    done = compute_return(given(wages_while_student=Decimal(0)))
    assert (amounts(done)["1a"], amounts(done)["12"]) == (30000, 900) and "1k" not in amounts(done)
    assert "treaty_student_work_is_your_position" not in noted(done)


def test_the_student_wages_must_fit_the_documents():
    who, paid, reported = person("China", WORKER), w2(b1="30000", b2="2000"), slip(b1="20", b2="3000", b3a="04")

    def given(earned, *more, **answers):
        return facts("China", paid, *more, residency=who, wages_while_student=Decimal(earned), **{**CHINA, **answers})

    assert codes(given(30001)) == {"facts_contradict"}
    # 3,000 of the 5,000 are on Form 1042-S and were earned as a student; 4,000 were in all, so 1,000 is in the W-2.
    got = amounts(compute_return(given(4000, reported)))
    assert (got["1a"], got["1k"]) == (29000, 4000)
    assert codes(given(2999, reported)) == {"facts_contradict"}
    # Not claimed: the answer is of no use, and nothing is asked.
    assert amounts(compute_return(given(4000, treaty_exemption="do_not_claim")))["1a"] == 30000
    # A grant has no date here.
    assert codes(given(4000, slip(b1="16", b2="9000", b3a="04"))) == {"treaty_status_changed"}
    asked = facts("China", paid, residency=who, **CHINA)
    asked.unknown.append("taxpayer.wages_while_student")
    assert codes(asked) == {"question_unknown"}


def test_korea_and_india_in_a_year_with_a_change_of_status():
    paid = w2(b1="30000", b2="2000")
    who = person("South Korea", WORKER)  # Article 21(1)(b)(iii): 2,000
    for earned, exempt in ((9000, 2000), (1500, 1500)):
        done = compute_return(facts("South Korea", paid, residency=who, wages_while_student=Decimal(earned), **CHINA))
        assert (amounts(done)["1a"], amounts(done)["1k"]) == (30000 - exempt, exempt)
    # No source says how Article 21(2) works for a part of the year. Without the claim the return is computed.
    claim = {"treaty_standard_deduction": "claim", "blind": False, "claimed_as_dependent": False}
    who = person("India", WORKER)
    assert codes(facts("India", paid, residency=who, **claim)) == {"treaty_status_changed"}
    done = compute_return(facts("India", paid, residency=who, treaty_standard_deduction="do_not_claim"))
    assert amounts(done)["15"] == 30000


CAMPUS, JOB = "campus.student_wages_on_w2", "w.student_wages_on_w2"


def _two_jobs(earned, by_form=(), *more, campus="4100", **answers):
    """A campus job with 41 of state tax, then an H-1B employer with 1,040."""
    first = FactDocument(id="campus", kind="W-2", payer="Example University", boxes={"1": campus, "2": "210", "16": "4100", "17": "41"})
    given = facts("China", first, w2(b1="26000", b2="3300", b16="26000", b17="1040"), *more, residency=person("China", WORKER),
                  wages_while_student=Decimal(earned), **{**CHINA, **answers})
    given.answers.update({key: Decimal(value) for key, value in by_form})
    return given


def test_state_tax_goes_with_the_w2_it_was_withheld_on():
    # 26 CFR 1.265-1(c): what is "directly allocable" to exempt or to taxed income goes there. 4,100 is exempt, all of it on
    # the campus form: its 41 stays out and the 1,040 counts, not 1,081 x 26,000/30,100 = 934.
    assert codes(_two_jobs(4100)) == {"student_wages_on_w2"}
    done = compute_return(_two_jobs(4100, ((CAMPUS, 4100), (JOB, 0))))
    assert (amounts(done)["1a"], amounts(done)["1k"], amounts(done)["12"]) == (26000, 4100, 1040)
    assert {CAMPUS, JOB} <= {ref.question for ref in done.forms["sched_a_nr"]["1a"].source.inputs}
    # 10,000 as a student, 5,900 of it on the second form. Exempt 5,000: 5,000 x 4,100/10,000 = 2,050 on the first, half of its
    # wages, and 2,950 on the second. 41 x 2,050/4,100 = 20.50 and 1,040 x 2,950/26,000 = 118 stay out: 942.50 -> 943.
    assert amounts(compute_return(_two_jobs(10000, ((CAMPUS, 4100), (JOB, 5900)))))["12"] == 943
    # Everything or nothing as a student: no one has to say which form it is on.
    assert amounts(compute_return(_two_jobs(0)))["12"] == 1081
    assert amounts(compute_return(_two_jobs(30100)))["12"] == 901  # 1,081 x 25,100/30,100 = 901.43
    # All student pay on Form 1042-S. The state taxed it on the campus form, whose box 1 is empty: 41 stays out.
    done = compute_return(_two_jobs(4100, (), slip(b1="20", b2="4100", b3a="04"), campus="0"))
    assert (amounts(done)["1a"], amounts(done)["1k"], amounts(done)["12"]) == (26000, 4100, 1040)


def test_the_student_wages_by_form_must_add_up():
    assert codes(_two_jobs(4100, ((CAMPUS, 4000), (JOB, 0)))) == {"facts_contradict"}
    assert codes(_two_jobs(5000, ((CAMPUS, 5000), (JOB, 0)))) == {"facts_contradict"}  # over its box 1
    assert codes(_two_jobs(4100, ((CAMPUS, 4100),))) == {"student_wages_on_w2"}


def test_an_answer_about_a_w2_that_was_deleted_is_ignored(tmp_path):
    ws = Workspace.open(tmp_path, 2025)
    kept = create_document(ws, kind="W-2", owner="taxpayer", payer="Example", boxes={"1": "100", "2": "0"}).id

    def unreadable(person):
        ws.save_answers(profile={}, interview={"return_answers": {f"{person}.student_wages_on_w2": "50"}}, expected_revision=None)
        return "answer_not_readable" in {p.code for p in facts_from_workspace(ws, today=date(2026, 12, 22)).problems}

    assert [unreadable(p) for p in (kept, "0" * 12, "taxpayer", f"{kept}+{kept}")] == [False, False, True, True]

    # "I don't know" about it too: a resident's return has no use for the question, so it would refuse.
    told = lambda value: {"value": value, "provenance": {"kind": "user_stated"}}  # noqa: E731
    profile = {**ws.load_profile(), "identity": {"us_person": told(True)},
               "household": {"marital_status": told("unmarried"), "hoh_qualifying_person": told(False)}}

    def unknown(person):
        ws.save_answers(profile=profile, expected_revision=None, interview={
            "us_status": {"taxpayer": "citizen"}, "no_dependents": True, "unknown": [f"{person}.student_wages_on_w2"]})
        problems = facts_from_workspace(ws, today=date(2026, 12, 22)).problems
        return [p.params["person"] for p in problems if p.params.get("question") == "student_wages_on_w2"]

    assert (unknown(kept), unknown("0" * 12)) == ([kept], [])


def test_a_scholar_who_became_a_student():
    # J-1 is not always a student: only the student's own pay is under Article 20(c).
    who = person("China", [{"status": "J-1 research scholar", "start": "2024-08-15", "end": "2025-08-14"},
                           {"status": "F-1", "start": "2025-08-15", "end": None}], (0, 139, 365), (("2024-08-15", "2025-12-31"),))
    assert codes(facts("China", w2(b1="30000", b2="2000"), residency=who, **CHINA)) == {"wages_while_student"}


def test_schedule_oi_names_the_change_of_status():
    who = person("China", WORKER)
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


def test_the_open_items_of_schedule_oi_are_the_listed_ones():
    # The page has words for these and for no others.
    found = re.findall(r"still_open(?: \+?= \[|\.append\()(.*)[\])]", inspect.getsource(nonresident._schedule_oi))
    said = {name.removeprefix("treaty_{i}.") for name in re.findall(r'"([^"]+)"', " ".join(found))}
    assert said == set(nonresident.OI_OPEN)
    done = compute_return(facts("China", w2(b1="30000", b2="2000"), residency=person("China", stays=None), **CHINA))
    items = next(n.params["items"] for n in done.notes if n.code == "schedule_oi_open")
    assert items == ["b", "c", "d1", "d2", "j", "g", "i", "treaty_1.months_claimed", "l2", "l3"]


def test_what_a_nonresident_cannot_deduct_is_said():
    done = compute_return(facts(
        "Brazil", w2(b1="30000", b2="2000"), itemizable_items="mortgage", itemized_amounts={"mortgage_interest": Decimal("9000")},
        dependents=[Dependent(name="A")], home_country="other"))
    assert "12" not in amounts(done)
    assert {"deductions_not_allowed_for_nonresident", "dependents_not_allowed_for_nonresident"} <= noted(done)
    assert "dependents_not_covered" in codes(facts("Mexico", w2(b1="30000", b2="2000"), dependents=[Dependent(name="A")], home_country="mexico"))


def test_social_security_taken_from_a_student():
    done = compute_return(facts("Brazil", w2(b1="30000", b2="2000", b4="1860", b5="30000", b6="435")))
    assert "social_security_withheld_while_exempt" in noted(done)


@pytest.mark.parametrize("change,code", [
    ({"status": "married_filing_jointly"}, "filing_status_not_covered"), ({"status": "head_of_household"}, "filing_status_not_covered"),
    ({"birth_date": date(1955, 1, 1)}, "age_65_not_covered"), ({"worked_outside_us": True}, "answer_not_covered"),
    ({"other_items": ["taxable_scholarship"]}, "item_not_covered"), ({"first_year_choice_last_year": True}, "answer_not_covered"),
    ({"itemizable_items": "x", "itemized_amounts": {"other": Decimal(5)}}, "item_not_covered"),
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
    for code, exemption in (("17", "04"), ("19", "04"), ("42", ""), ("20", "")):
        assert codes(facts("Brazil", paid, slip(b1=code, b2="500", b3a=exemption))) == {"income_code_not_covered"}, code
    for exemption in ("", "00", "02"):  # a grant that no treaty exempts
        assert codes(facts("Brazil", paid, slip(b1="16", b2="500", b3a=exemption))) == {"taxable_scholarship_not_covered"}, exemption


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
