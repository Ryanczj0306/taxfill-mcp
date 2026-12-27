"""The return calculator and its first scope, resident_w2. Every expected figure is worked by hand beside it from the
2025 forms and instructions. All data is invented."""
import re
from datetime import date
from decimal import Decimal

import pytest

from taxfill_core import calc, form_8959
from taxfill_core.compute import engine, sheet
from taxfill_core.compute.questions import ABOUT_PAYSTUBS
from taxfill_core.compute_return import (
    OPS,
    OTHER_ITEMS,
    Dependent,
    FactDocument,
    OutOfScope,
    Residency,
    ReturnFacts,
    all_questions,
    compute_return,
    is_none,
    read_answer,
    scopes,
)



@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    """calc reads the year's knowledge file on every call, a tenth of a second each."""
    for module in (calc, form_8959):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(2025))


@pytest.fixture
def only_resident_w2(monkeypatch):
    """What this one scope refuses. A wider scope may compute the same facts."""
    all_questions()
    monkeypatch.setattr(engine, "scopes", lambda: tuple(s for s in scopes() if s.id == "resident_w2"))

ANSWERS = {
    "birth_date": date(1995, 3, 1), "blind": False, "claimed_as_dependent": False, "other_items": [],
    "marketplace_insurance": False, "foreign_accounts": False, "itemizable_items": "none",
    "estimated_payments": "none", "extension": "no", "prior_year_overpayment_applied": "none",
}
EIC = {"ssn_valid_for_work": True, "main_home_in_us": True, "eic_child_of_another": False, "eic_disallowed_before": False}
# The box beside the address on page 1 stays empty while its question is open.
MAIN_HOME = ("main_home_not_answered", {"questions": ["taxpayer.main_home_in_us"]})


def facts(*w2s, documents=(), residency=None, unknown=(), status="single", dependents=(), **answers):
    """W-2s as box dicts (or (box 1, box 2)); answers replace the plain ones, None takes one away."""
    said = {k: v for k, v in {**ANSWERS, **answers}.items() if v is not None}
    forms = [FactDocument(id=f"w{i}", kind="W-2", payer=f"Employer {i}", boxes=b if isinstance(b, dict) else {"1": b[0], "2": b[1]})
             for i, b in enumerate(w2s)]
    return ReturnFacts(
        year=2025, form="1040", filing_status=status, residency=residency or Residency(status="resident", citizen=True),
        documents=[*forms, *documents], dependents=list(dependents), answers={f"taxpayer.{k}": v for k, v in said.items()},
        unknown=[f"taxpayer.{k}" for k in unknown])


def amounts(computed, form="f1040"):
    return {name: line.amount for name, line in computed.forms.get(form, {}).items()}


def refused(given):
    with pytest.raises(OutOfScope) as exc:
        compute_return(given)
    return [(p.code, p.params) for p in exc.value.problems]


def codes(given):
    return {code for code, _ in refused(given)}


def noted(computed):
    return [(n.code, n.params) for n in computed.notes]


def asked(given):
    return {params["question"] for code, params in refused(given) if code == "question_open"}


# ── figures ──────────────────────────────────────────────────────────────────
def test_68000_of_wages_whole_form():
    # 68,000 - 15,750 standard deduction = 52,250 taxable. Tax Table row 52,250-52,300, at its middle 52,275:
    # 5,578.50 + 22% x (52,275 - 48,475) = 5,578.50 + 836.00 = 6,414.50, printed 6,415. Withheld 6,800: 385 back.
    done = compute_return(facts(("68000.00", "6800.00")))
    assert amounts(done) == {
        "1a": 68000, "1z": 68000, "9": 68000, "11a": 68000, "11b": 68000, "12e": 15750, "14": 15750, "15": 52250,
        "16": 6415, "18": 6415, "22": 6415, "24": 6415, "25a": 6800, "25d": 6800, "33": 6800, "34": 385, "35a": 385}
    assert (done.outcome.kind, done.outcome.amount, done.scope_id, noted(done)) == ("refund", 385, "resident_w2", [MAIN_HOME])
    assert list(done.forms) == ["f1040"] and done.boxes == {"f1040": ["filing_status.single", "digital_assets.no"]}


def test_the_same_wages_with_6200_withheld_owe_215():
    done = compute_return(facts(("68000.00", "6200.00")))  # 6,415 - 6,200
    assert (done.outcome.kind, done.outcome.amount) == ("owed", 215)
    assert amounts(done)["37"] == 215 and "34" not in amounts(done)


def test_nothing_either_way():
    done = compute_return(facts(("68000.00", "6415.00")))
    assert (done.outcome.kind, done.outcome.amount) == ("even", 0)
    assert not {"34", "35a", "37"} & set(amounts(done))


def test_cents_are_added_before_rounding():
    # 20,000.40 + 20,000.40 = 40,000.80 -> 40,001, where rounding each first gives 40,000. Withheld 1,000.30 + 1,000.30
    # = 2,000.60 -> 2,001. Taxable 40,001 - 15,750 = 24,251; row 24,250-24,300 at 24,275:
    # 1,192.50 + 12% x (24,275 - 11,925) = 1,192.50 + 1,482.00 = 2,674.50 -> 2,675. Owed 674.
    done = amounts(compute_return(facts(("20000.40", "1000.30"), ("20000.40", "1000.30"))))
    assert (done["1a"], done["25a"], done["15"], done["16"], done["37"]) == (40001, 2001, 24251, 2675, 674)


@pytest.mark.parametrize("born,blind,deduction", [
    (date(1961, 1, 2), False, 15750),   # 65 on January 2, 2026: too late
    (date(1961, 1, 1), False, 17750),   # born before January 2, 1961: 15,750 + 2,000
    (date(1990, 5, 5), True, 17750),
    (date(1950, 5, 5), True, 19750),    # both: 15,750 + 2 x 2,000
])
def test_age_and_blindness(born, blind, deduction):
    # Without a number valid for work there is no Schedule 1-A deduction, so line 14 is line 12e.
    done = compute_return(facts(("50000", "5000"), birth_date=born, blind=blind, ssn_valid_for_work=False))
    assert (amounts(done)["12e"], amounts(done)["14"]) == (deduction, deduction) and "sched_1a" not in done.forms
    assert ("12d.you_blind" in done.boxes["f1040"]) == blind
    assert ("12d.you_born_before_jan_2_1961" in done.boxes["f1040"]) == (born < date(1961, 1, 2))


def test_65_with_a_number_valid_for_work_takes_schedule_1a():
    # MAGI 80,000 - 75,000 = 5,000 x 6% = 300; 6,000 - 300 = 5,700. Taxable 80,000 - 17,750 - 5,700 = 56,550. Row
    # 56,550-56,600 at 56,575: 5,578.50 + 22% x 8,100 = 5,578.50 + 1,782.00 = 7,360.50 -> 7,361.
    done = compute_return(facts(("80000", "7361"), birth_date=date(1955, 6, 1), ssn_valid_for_work=True))
    assert amounts(done, "sched_1a") == {
        "1": 80000, "3": 80000, "31": 80000, "32": 75000, "33": 5000, "34": 300, "35": 5700, "36a": 5700, "37": 5700,
        "38": 5700}
    assert (amounts(done)["13b"], amounts(done)["14"], amounts(done)["16"]) == (5700, 23450, 7361)
    assert done.outcome.kind == "even"


@pytest.mark.parametrize("wages,deduction", [
    ("75000", 6000), ("75008", 6000),   # 8 x 6% = 0.48 -> 0
    ("174999", 0), ("175000", 0),       # 99,999 x 6% = 5,999.94 -> 6,000; 100,000 x 6% = 6,000
])
def test_the_senior_deduction_at_its_ends(wages, deduction):
    done = compute_return(facts((wages, "9000"), birth_date=date(1955, 6, 1), ssn_valid_for_work=True))
    assert amounts(done).get("13b", 0) == deduction and ("sched_1a" in done.forms) == bool(deduction)
    if wages == "75000":  # "If zero or less, enter $6,000 on line 35": 33 and 34 stay blank
        assert amounts(done, "sched_1a").get("33") is None and amounts(done, "sched_1a")["35"] == 6000


def test_two_employers_over_every_threshold():
    # Line 1a 260,000; taxable 244,250. Rate Schedule X: 40,199 + 32% x (244,250 - 197,300) = 40,199 + 15,024 = 55,223.
    # Form 8959: (260,000 - 200,000) x 0.9% = 540. Medicare withheld 2,175 + 1,595 + code N 3.00 = 3,773; 260,000 x
    # 1.45% = 3,770; the other 3 is Additional Medicare Tax withheld (line 24, Form 1040 line 25c).
    # Schedule 2: line 11 540, line 13 12.40 + 3.00 = 15.40 -> 15, line 21 555. Total tax 55,778.
    # Schedule 3 line 11: 9,300 + 6,820 - 10,918.20 = 5,201.80 -> 5,202.
    # Payments 50,000 + 3 + 5,202 = 55,205. Owed 573.
    done = compute_return(facts(
        {"1": "150000", "2": "30000", "3": "150000", "4": "9300", "5": "150000", "6": "2175", "12a": "D 20000"},
        {"1": "110000", "2": "20000", "3": "110000", "4": "6820", "5": "110000", "6": "1595", "12a": "M 12.40",
         "12b": "N 3.00"}))
    top = amounts(done)
    assert {k: top[k] for k in ("15", "16", "23", "24", "25a", "25c", "25d", "31", "32", "33", "37")} == {
        "15": 244250, "16": 55223, "23": 555, "24": 55778, "25a": 50000, "25c": 3, "25d": 50003, "31": 5202, "32": 5202,
        "33": 55205, "37": 573}
    assert amounts(done, "sched_2") == {"11": 540, "13": 15, "21": 555}
    assert amounts(done, "sched_3") == {"11": 5202, "15": 5202}
    assert {k: amounts(done, "f8959")[k] for k in ("1", "6", "7", "18", "19", "21", "22", "24")} == {
        "1": 260000, "6": 60000, "7": 540, "18": 540, "19": 3773, "21": 3770, "22": 3, "24": 3}


def test_one_employer_over_the_social_security_limit_is_no_credit():
    # Two forms of one employer: 9,000 + 3,000 = 12,000 > 10,918.20, but only the employer can give it back (p. 117).
    row = {"1": "90000", "2": "15000", "3": "90000", "5": "90000", "6": "1305"}
    given = facts({**row, "4": "9000"}, {**row, "1": "30000", "3": "30000", "4": "3000"}, main_home_in_us=True)
    given.documents[0].payer, given.documents[1].payer = "Example Systems, Inc.", "EXAMPLE SYSTEMS INC"
    done = compute_return(given)
    assert "sched_3" not in done.forms
    assert [n.code for n in done.notes] == ["one_employer_withheld_too_much_social_security"]


def test_the_earned_income_credit_without_a_child():
    # Wages 9,000, no taxable income. EIC Table row 9,000-9,050, no child: the maximum, 649 (flat from 8,490 to 10,620).
    # Withheld 100: 749 back.
    done = compute_return(facts(("9000", "100"), **EIC))
    assert (amounts(done)["27a"], amounts(done)["32"], amounts(done)["16"]) == (649, 649, 0)
    assert (done.outcome.kind, done.outcome.amount) == ("refund", 749)
    assert "main_home_in_us" in done.boxes["f1040"] and "27c" not in done.boxes["f1040"]
    # Wages 15,000: row 15,000-15,050 at 15,025: 649 - 7.65% x (15,025 - 10,620) = 649 - 336.98 = 312.02 -> 312.
    assert amounts(compute_return(facts(("15000", "0"), **EIC)))["27a"] == 312


@pytest.mark.parametrize("change", [
    {"ssn_valid_for_work": False}, {"main_home_in_us": False}, {"eic_child_of_another": True, "eic_other_has_to_file": True}])
def test_line_27c_says_the_credit_is_not_for_them(change):
    done = compute_return(facts(("9000", "100"), **{**EIC, **change}))
    assert "27a" not in amounts(done) and "27c" in done.boxes["f1040"]


@pytest.mark.parametrize("wages,born,open_", [
    ("19103", date(1995, 3, 1), True), ("19104", date(1995, 3, 1), False),
    ("9000", date(1961, 1, 1), True), ("9000", date(1960, 12, 31), False),
    ("9000", date(2001, 1, 1), True), ("9000", date(2001, 1, 2), False),
])
def test_the_credit_is_asked_about_only_when_it_is_in_reach(wages, born, open_):
    # "born after December 31, 1960, and before January 2, 2001" (p. 41); earned income less than $19,104 (p. 42).
    given = facts((wages, "0"), birth_date=born)
    if open_:
        assert set(EIC) <= asked(given)
        return
    if wages == "9000":  # below the limit the number comes before the age: Step 1, question 2 (p. 40)
        assert asked(given) == {"ssn_valid_for_work"}
        given = facts((wages, "0"), birth_date=born, ssn_valid_for_work=True)
    done = compute_return(given)
    assert "27a" not in amounts(done) and "27c" not in done.boxes["f1040"]


def test_a_form_without_wages_has_the_box_on_line_27c():
    # Worksheet A, line 2 (p. 46): the table gives nothing for no earned income, and "Check the box on ... line 27c."
    assert asked(facts(("0", "0"))) == set(EIC) - {"eic_disallowed_before"}  # no credit, so Form 8862 is no matter
    done = compute_return(facts(("0", "0"), **EIC))
    assert "27a" not in amounts(done) and "27c" in done.boxes["f1040"]


def test_other_payments():
    # 6,800 withheld + 500.50 + 200.25 = 700.75 -> 701 on line 26 + 100 with Form 4868 = 7,601; 7,601 - 6,415 = 1,186.
    done = compute_return(facts(
        ("68000", "6800"), estimated_payments="April", estimated_tax_paid=Decimal("500.50"), extension="Form 4868",
        extension_paid=Decimal("100"), prior_year_overpayment_applied="yes", overpayment_applied=Decimal("200.25")))
    assert (amounts(done)["26"], amounts(done, "sched_3")["10"], amounts(done)["31"]) == (701, 100, 100)
    assert (done.outcome.kind, done.outcome.amount) == ("refund", 1186)
    assert [r.question for r in done.forms["f1040"]["26"].source.inputs] == [
        "taxpayer.estimated_tax_paid", "taxpayer.overpayment_applied"]


def test_a_large_balance_says_the_penalty_is_not_figured():
    assert noted(compute_return(facts(("68000", "5415"), main_home_in_us=True))) == [("underpayment_penalty_not_figured", {})]
    assert compute_return(facts(("68000", "5416"), main_home_in_us=True)).notes == []  # owed 999
    # Tax on 104,250 (120,000 less 15,750): 24% less 7,153, so 17,867, and 90% of it is 16,080.30. Form 2210 (2025), lines 5, 6 and
    # 9: no penalty when that much was withheld, though more than $1,000 is owed. Estimated tax is not withholding.
    for withheld, estimated, told in (("16080", 0, True), ("16081", 0, False), ("15000", 1100, True)):
        done = compute_return(facts(("120000", withheld), main_home_in_us=True, estimated_payments="yes", estimated_tax_paid=estimated))
        assert done.outcome.amount == 17867 - int(withheld) - estimated > 1000
        assert (noted(done) == [("underpayment_penalty_not_figured", {})]) is told and (told or done.notes == [])


def test_the_minimum_tax_never_reaches_wages_with_the_standard_deduction():
    # The reason the scope gives for leaving Form 6251 out. 2025 Form 6251 for single: exemption 88,100 less 25% of
    # AMTI over 626,350; 26% to 239,100, then 28%. The standard deduction is added back, so AMTI is the wages.
    for wages in range(16000, 3_000_000, 7000):
        base = wages - max(0, 88100 - max(0, wages - 626350) * 0.25)
        minimum = 0 if base <= 0 else 0.26 * base if base <= 239100 else 0.28 * base - 0.02 * 239100
        assert minimum < calc.tax_from_taxable_income(wages - 15750, "single", 2025).tax + 1, wages


# ── sources ──────────────────────────────────────────────────────────────────
def test_every_figure_says_where_it_came_from():
    given = facts({"1": "210000", "2": "40000", "3": "176100", "4": "10918.20", "5": "210000", "6": "3135"},
                  {"1": "9000", "2": "10", "3": "9000", "4": "558", "5": "9000", "6": "130.50", "12a": "A 5.00"},
                  extension="paid", extension_paid=Decimal("5"))
    done = compute_return(given)
    known = {"documents": {d.id: d for d in given.documents}, "answers": given.answers}
    for form, lines in done.forms.items():
        for name, line in lines.items():
            source = line.source
            assert source.op in OPS and (source.inputs or source.op == "fixed_amount"), (form, name)
            assert source.kind == "calculation" or source.op == "sum_boxes" or source.citations, (form, name)
            for ref in source.inputs:
                if ref.document_id:
                    assert ref.box in known["documents"][ref.document_id].boxes
                elif ref.question:
                    assert ref.question in known["answers"]
                else:
                    assert ref.line in done.forms[ref.form], (form, name, ref)


def test_a_broken_line_never_leaves_the_sheet():
    s = sheet.Sheet(2025)
    s.put("f1040", "1a", 100, "answer", "entered")
    s.put("f1040", "1z", 90, "answer", "entered")
    with pytest.raises(OutOfScope) as exc:
        s.finish()
    assert exc.value.problems[0].code == "internal_check_failed"
    s = sheet.Sheet(2025)
    s.put("sched_3", "10", 5, "answer", "entered")
    s.derive("sched_3", "15")
    s.put("f1040", "31", 4, "answer", "entered")
    s.derive("f1040", "32")
    s.derive("f1040", "33")
    s.derive("f1040", "34")
    s.derive("f1040", "35a")
    with pytest.raises(OutOfScope) as exc:  # Schedule 3 line 15 is 5
        s.finish()
    assert "sched_3.15" in exc.value.problems[0].params["relation"] or "f1040.31" in exc.value.problems[0].params["relation"]


# ── refusals ─────────────────────────────────────────────────────────────────
def test_every_reason_at_once_and_no_figure(only_resident_w2):
    found = refused(facts({"1": "68000", "8": "20.00", "12a": "W 500"}, blind=None, other_items=["tip_income"],
                          estimated_payments="April 500", foreign_accounts=True, unknown=["blind"]))
    assert found == [
        ("box_not_covered", {"document_id": "w0", "document_kind": "W-2", "box": "8"}),
        ("question_unknown", {"question": "blind", "person": "taxpayer"}),
        ("document_box_missing", {"document_id": "w0", "box": "2"}),
        ("w2_code_not_covered", {"document_id": "w0", "box": "12a", "w2_code": "W"}),
        ("answer_not_covered", {"question": "foreign_accounts", "person": "taxpayer"}),
        ("item_not_covered", {"item": "tip_income"}),
        ("question_open", {"question": "estimated_tax_paid", "person": "taxpayer"}),
    ]


@pytest.mark.parametrize("question", sorted(set(ANSWERS)))
def test_every_question_it_rests_on_is_asked_when_it_is_open(question):
    assert asked(facts(("68000", "6800"), **{question: None})) == {question}
    given = facts(("68000", "6800"), **{question: None}, unknown=[question])
    if question == "foreign_accounts":  # tax depends on what they paid. Without income, only the report stays open
        assert asked(given) == {"foreign_account_income"}
        given.answers["taxpayer.foreign_account_income"] = False
        done = compute_return(given)
        assert done.outcome.amount == 385
        assert noted(done) == [("fbar_not_decided", {"questions": ["taxpayer.foreign_accounts"]}), MAIN_HOME]
    else:
        assert refused(given) == [("question_unknown", {"question": question, "person": "taxpayer"})]


PASSING = {"state_tax_refund", "gift_from_abroad", "roth_ira_contribution"}  # test_compute_other_facts.py
OWN_REASON = {"property_sale": "property_sale_not_covered", "registered_partner": "community_property_not_covered"}


@pytest.mark.parametrize("item", [i for i in OTHER_ITEMS if i not in PASSING])
def test_every_other_item_refuses(item, only_resident_w2):
    assert refused(facts(("68000", "6800"), other_items=[item])) == [
        (OWN_REASON[item], {}) if item in OWN_REASON else ("item_not_covered", {"item": item})]


@pytest.mark.parametrize("code", ["H", "K", "Q", "R", "S", "T", "W", "Z", "II", "TA", "TP", "TT", "XX"])
def test_codes_that_change_the_return_refuse(code):
    assert refused(facts({"1": "68000", "2": "6800", "12c": f"{code} 10.00"})) == [
        ("w2_code_not_covered", {"document_id": "w0", "box": "12c", "w2_code": code})]


@pytest.mark.parametrize("code", ["C", "D", "E", "F", "G", "J", "L", "P", "V", "Y", "AA", "BB", "DD", "EE", "FF", "GG", "HH"])
def test_codes_that_change_nothing_do_not(code):
    assert compute_return(facts({"1": "68000", "2": "6800", "12a": f"{code} 100.00"})).outcome.amount == 385


@pytest.mark.parametrize("boxes,born,ok", [
    ({"12a": "D 23500"}, 1995, True), ({"12a": "D 23500.01"}, 1995, False),
    ({"12a": "D 20000", "12b": "AA 3500.01"}, 1995, False),        # one limit for both
    ({"12a": "D 23500", "12b": "G 23500"}, 1995, True),            # 457(b) has its own
    ({"12a": "D 31000"}, 1975, True), ({"12a": "D 31000"}, 1976, False),    # 50 in 2025: + 7,500
    ({"12a": "D 34750"}, 1965, True), ({"12a": "D 34750"}, 1966, False),    # 60 to 63: + 11,250
    ({"12a": "D 34750"}, 1961, False),
])
def test_deferrals_over_the_limit(boxes, born, ok):
    given = facts({"1": "90000", "2": "9000", **boxes}, birth_date=date(born, 6, 1))
    assert compute_return(given) if ok else codes(given) == {"excess_deferral_possible"}


@pytest.mark.parametrize("boxes,problem", [
    ({"7": "10"}, "box_not_covered"), ({"8": "10"}, "box_not_covered"), ({"10": "10"}, "box_not_covered"),
    ({"11": "10"}, "box_not_covered"), ({"13_statutory": True}, "box_not_covered"), ({"14b": "101"}, "box_not_covered"),
    ({"12a": "D"}, "document_box_missing"), ({"12a": "5 D"}, "box_not_readable"), ({"14a": "500.00"}, "box_not_readable"),
    ({"14a": "OVERTIME 500.00"}, "box_14_not_covered"), ({"14a": "SDI 10; RRTA 5"}, "box_14_not_covered"),
    ({"2": "-5.00"}, "negative_amount"),
])
def test_boxes_that_refuse(boxes, problem, only_resident_w2):
    assert codes(facts({"1": "68000", "2": "6800", **boxes})) == {problem}


@pytest.mark.parametrize("boxes", [
    {"7": "0.00", "8": "0.00", "13_statutory": False, "13_retirement": True, "14a": "CA SDI 700.10, S125: 1,200.00"},
    {"14a": "NY-PFL $354.53\nRSU 10,000"}, {"15_state": "CA", "16": "68000", "17": "3000", "20": "XX"},
])
def test_boxes_that_do_not(boxes):
    assert compute_return(facts({"1": "68000", "2": "6800", **boxes})).outcome.amount == 385


def test_an_empty_box_matters_only_where_it_could_change_a_line():
    assert compute_return(facts(("68000", "6800"), ("20000", "2000")))
    # Together over the 176,100 wage base: each box 4 could make a credit. Over 200,000: boxes 5 and 6 too.
    found = refused(facts(("170000", "30000"), ("40000", "4000")))
    assert {(p["document_id"], p["box"]) for c, p in found if c == "document_box_missing"} == {
        (w, b) for w in ("w0", "w1") for b in ("4", "5", "6")}
    for taxed in ({"6": "986"}, {"12a": "N 40.00"}):  # 40 on Form 8959 line 24 against no wages would be a refund
        assert refused(facts({"1": "68000", "2": "6800", **taxed})) == [
            ("document_box_missing", {"document_id": "w0", "box": "5"})]


def test_the_same_form_twice():
    given = facts(("68000", "6800"), ("68000", "6800"))
    given.documents[1].payer = "employer 0"
    assert refused(given) == [("possible_duplicate_document", {
        "documents": ["w0", "w1"], "question": "same_document", "person": "w0+w1"})]


def test_itemizing_that_could_be_larger(only_resident_w2):
    # State tax 10,000 (box 17) + SDI 1,000 + 4,750 of gifts = 15,750: not more than the standard deduction.
    w2 = {"1": "150000", "2": "30000", "17": "10000", "14a": "CASDI 1000"}
    given = {"itemizable_items": "gifts", "itemized_amounts": {"charity": Decimal("4750")}}
    assert compute_return(facts(w2, **given))
    given["itemized_amounts"] = {"charity": Decimal("4750.01")}
    assert codes(facts(w2, **given)) == {"itemizing_may_be_larger"}
    # Medical counts over 7.5% of 150,000 = 11,250: 16,000 leaves 4,750.
    assert compute_return(facts(w2, itemizable_items="x", itemized_amounts={"medical": Decimal("16000")}))
    assert codes(facts(w2, itemizable_items="x", itemized_amounts={"medical": Decimal("16000.01")})) == {"itemizing_may_be_larger"}
    assert asked(facts(w2, itemizable_items="gifts, about 200")) == {"itemized_amounts"}


def test_savers_credit_is_raised_not_ignored():
    # AGI at most 39,500, a deferral, tax to reduce, not a student and born by January 1, 2008 (p. 116).
    w2 = {"1": "39500", "2": "2000", "12a": "D 500"}
    assert asked(facts(w2)) == {"full_time_student"}
    assert codes(facts(w2, full_time_student=False)) == {"savers_credit_may_be_due"}
    assert compute_return(facts(w2, full_time_student=True))
    assert compute_return(facts({**w2, "1": "39501"}))
    assert compute_return(facts({**w2, "1": "39500", "12a": "DD 500"}))


def test_a_treaty_exemption_is_the_persons_choice():
    def student(country, *statuses):
        return Residency(status="resident", country=country, statuses_in_year=list(statuses))

    def told(residency, **answers):
        done = compute_return(facts(("68000", "6800"), residency=residency, main_home_in_us=True, **answers))
        assert done.outcome.amount == 385  # the figures of test_68000_of_wages_whole_form: no treaty is in them
        return noted(done)

    open_ = [("treaty_not_claimed", {"questions": ["taxpayer.treaty_exemption"]})]
    assert told(student("China", "F-1", "H-1B")) == open_  # nobody decided: worked without it, and the note says so
    assert told(student("China", "F-1", "H-1B"), treaty_exemption="do_not_claim") == [("treaty_exemption_not_claimed", {})]
    assert asked(facts(("68000", "6800"), residency=student(None, "F-1"))) == {"citizenship"}
    scholar = student("India", "J-1 research scholar")
    assert told(scholar) == open_
    assert codes(facts(("68000", "6800"), residency=scholar, treaty_exemption="claim")) == {"treaty_claim_not_covered"}
    for residency, notes in ((student("India", "F-1"), []), (student("Brazil", "F-1"), [("treaty_not_checked", {})]),
                             (student("Brazil", "H-1B"), []), (student("China", "F-2"), []), (student("Canada", "H-1B"), [])):
        assert told(residency) == notes
    # India's and China's treaties are on file, and an H-1B or O-1 does not say who teaches. Most of them do not: the note
    # is for the one who says so.
    for teacher in (student("India", "H-1B"), student("China", "O-1")):
        assert told(teacher) == told(teacher, taught_or_researched=False) == []
        assert told(teacher, taught_or_researched=True) == [("treaty_teacher_not_checked", {})]


def test_who_is_outside(only_resident_w2):
    w2 = ("68000", "6800")
    assert codes(facts(w2, residency=Residency(status="nonresident"))) == {"residency_not_covered"}
    assert codes(facts(w2, status="head_of_household")) == {"filing_status_not_covered"}
    assert codes(facts(w2, dependents=[Dependent(name="A")])) == {"dependents_not_covered"}
    # No Form W-2 at all: only the person knows whether one is missing or there never was one.
    assert asked(facts()) == {"any_w2"}
    for said, code in ((True, "document_missing"), (False, "pay_without_w2_not_covered")):
        given = facts()
        given.answers["taxpayer.any_w2"] = said
        assert codes(given) == {code}
    given = facts(w2)
    given.documents[0].owner = "spouse"
    assert codes(given) == {"document_owner_not_covered"}
    given = facts(w2)
    given.year = 2024
    assert codes(given) == {"year_not_covered"}


def test_an_unplanned_fact_is_noticed():
    # Every kind that can be entered, and every question, is either declared by the scope or refuses.
    from taxfill_core.extract import DOC_SPECS

    for kind in DOC_SPECS:
        given = facts(("68000", "6800"), documents=[FactDocument(id="x", kind=kind, payer="Employer 0")])
        if kind == "W-2":
            continue
        if kind in scopes()[0].documents or kind in {k for s in scopes() for k in s.documents}:
            continue
        assert "document_kind_not_covered" in codes(given), kind
    resident_w2 = next(s for s in scopes() if s.id == "resident_w2")
    for id_, question in all_questions().items():
        if id_ in resident_w2.answers or len(question.neutral) == 2 or id_ in ABOUT_PAYSTUBS:
            continue  # compute/paystubs.py reads the answers about a pay stub, before any scope
        check = engine.Check(facts(("68000", "6800"), **{id_: "something"}))
        engine._coverage(resident_w2, check)
        assert [p.code for p in check.problems] == ["answer_not_covered"], id_
    check = engine.Check(facts(("68000", "6800"), a_new_question=False))
    engine._coverage(resident_w2, check)
    assert [p.code for p in check.problems] == ["answer_not_covered"]


# ── answers ──────────────────────────────────────────────────────────────────
def test_words_that_say_nothing():
    assert all(is_none(w) for w in ("none", "No", " NONE. ", "0", "n/a", "ＮＯＮＥ"))
    assert not any(is_none(w) for w in ("", "no idea", "none on W-2 one", "unknown", None, 0))


@pytest.mark.parametrize("id_,value,stored", [
    ("blind", True, True), ("estimated_tax_paid", "1,200.5", Decimal("1200.50")), ("extension_paid", 0, Decimal("0")),
    ("other_items", ["tip_income", "overtime_pay"], ["overtime_pay", "tip_income"]),
    ("itemized_amounts", {"charity": "5"}, {"charity": Decimal("5.00")}), ("treaty_exemption", "claim", "claim"),
    ("blind", "yes", None), ("blind", 1, None), ("estimated_tax_paid", True, None), ("estimated_tax_paid", "-5", None),
    ("estimated_tax_paid", "1e5", None), ("other_items", ["lottery"], None), ("other_items", "none", None),
    # Nine digits are a tax ID in the wrong field.
    ("estimated_tax_paid", "99,999,999.99", Decimal("99999999.99")), ("estimated_tax_paid", "999884586", None),
    ("extension_paid", "999,884,586.00", None), ("itemized_amounts", {"charity": "999884586"}, None),
    ("itemized_amounts", {"rent": "5"}, None), ("treaty_exemption", "maybe", None), ("birth_date", "1995-01-01", None),
    ("job_last_day", "2026-11-20", date(2026, 11, 20)), ("job_last_day", "2026-02-30", None), ("job_last_day", "20261120", None),
])
def test_reading_a_stored_answer(id_, value, stored):
    question = all_questions()[id_]
    if stored is not None:
        assert read_answer(question, value) == stored
        return
    with pytest.raises(ValueError) as exc:
        read_answer(question, value)
    assert not re.search(r"yes|lottery|maybe|1e5|rent|586", str(exc.value))
