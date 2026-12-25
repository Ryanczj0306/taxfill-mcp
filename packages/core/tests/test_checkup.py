"""A filed return against the facts. Every expected figure is worked by hand beside it. All data is invented."""
from datetime import date
from decimal import Decimal

import pytest
import test_compute_common as common
import test_compute_dual_status as split
import test_compute_nonresident as abroad

from hand_cases import load, settle
from taxfill_core import calc, checkup as module, form_8959, residency
from taxfill_core.checkup import (
    CheckupFacts,
    FicaPart,
    FilingHistory,
    IrsAdjusted,
    Period,
    TaxPayment,
    amendment_draft,
    checkup,
    checkup_facts,
)
from taxfill_core.compute import engine, residence
from taxfill_core.compute.models import ComputedReturn, Outcome, Problem, Ref
from taxfill_core.compute.sheet import Sheet
from taxfill_core.compute_return import FactDocument, Residency, ReturnFacts, compute_return
from taxfill_core.entered_documents import create_document
from taxfill_core.read_return import KEY_LINES, READABLE_FORMS, FiledReturn, combine, filed_from_entries
from taxfill_core.workspace import Workspace

TODAY = date(2026, 12, 22)
PLAIN = dict(amended_before=False, irs_changed=False)
JAN1, DEC31 = date(2025, 1, 1), date(2025, 12, 31)


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    for owner in (calc, form_8959):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(owner, name):
                monkeypatch.setattr(owner, name, lambda *a, **k: engine.law(2025))


ANSWERS = {
    "birth_date": date(1995, 3, 1), "blind": False, "claimed_as_dependent": False, "other_items": [],
    "marketplace_insurance": False, "foreign_accounts": False, "itemizable_items": "none",
    "estimated_payments": "none", "extension": "no", "prior_year_overpayment_applied": "none",
}


def w2(id_="w0", payer="Example Systems", kind="W-2", owner="taxpayer", **boxes):
    return FactDocument(id=id_, kind=kind, payer=payer, owner=owner, boxes={k.removeprefix("b"): v for k, v in boxes.items()})


def facts(*documents, **answers):
    said = {k: v for k, v in {**ANSWERS, **answers}.items() if v is not None}
    return ReturnFacts(
        year=2025, form="1040", filing_status="single", residency=Residency(status="resident", citizen=True),
        documents=list(documents) or [w2(b1="68000.00", b2="6800.00")], answers={f"taxpayer.{k}": v for k, v in said.items()})


def blanks(form):
    return {f.line: "0" for f in module._pack(form, 2025).fields if f.type == "money"}


def filed(status="single", form="1040", whole=True, schedules=None, **lines):
    """A return as filed; ``whole``: every line not named was read as blank."""
    named = {k.removeprefix("l"): v for k, v in lines.items()}
    key = {"1040": "f1040", "1040-NR": "f1040nr"}[form]
    parts = [filed_from_entries(form, {**(blanks(key) if whole else {}), **named}, filing_status=status)]
    parts += [filed_from_entries(k, {**blanks(k), **v}) for k, v in (schedules or {}).items()]
    done = combine(parts)
    assert done.ok, done.problems
    return done


def as_computed(given, **changes):
    """The computed return's own lines, some of them changed."""
    return as_computed_lines(compute_return(given), **changes)


def as_computed_lines(done, **changes):
    lines = {n: line.amount for n, line in done.forms["f1040"].items()}
    return {f"l{n}": a for n, a in {**lines, **{k.removeprefix("l"): v for k, v in changes.items()}}.items()}


# $68,000 of wages with $6,200 on line 25a: tax 6,415, so 215 owed. The W-2 shows 6,800: 385 back.
WRONG_WITHHOLDING = {"l25a": 6200, "l25d": 6200, "l33": 6200, "l34": 0, "l35a": 0, "l37": 215}


def run(return_, given, history=None, today=TODAY):
    return checkup(return_, given, history, today=today)


def why(result):
    return {f"{d.form}.{d.line}" if d.form != "f1040" else d.line: [
        (r.code, [x.line for x in r.caused_by]) if r.caused_by else r.code for r in d.reasons] for d in result.line_diffs}


def unable(result):
    return {u.code for u in result.unable}


# ── differences and their causes ─────────────────────────────────────────────
def test_a_return_that_agrees():
    given = facts()
    result = run(filed(**as_computed(given)), given)
    assert result.line_diffs == [] and result.arithmetic == [] and result.form_check.code == "same_form"
    assert [(c.check, c.code) for c in result.document_checks] == [("wages", "matches"), ("withheld_w2", "matches")]
    assert (result.totals.code, result.totals.difference) == ("no_difference", 0)


def test_a_withholding_mistake_is_one_cause():
    given = facts()
    result = run(filed(**as_computed(given, **WRONG_WITHHOLDING)), given,
                 FilingHistory(**PLAIN, payments=[TaxPayment(kind="with_return", amount=215, paid_on=date(2026, 4, 10))]))
    follows = ("follows", ["25a"])
    assert why(result) == {
        "25a": ["documents_differ"], "25d": [follows], "33": [follows], "34": [follows], "35a": [follows], "37": [follows]}
    assert result.arithmetic == []
    line = next(d for d in result.line_diffs if d.line == "25a")
    assert (line.as_filed, line.recomputed, line.difference) == (6200, 6800, 600)
    assert line.reasons[0].params == {"documents": ["w0"], "boxes": ["2"]} and line.source.inputs[0].box == "2"
    # 385 back instead of 215 owed: 600. The 215 were paid, so all 600 are still open.
    t = result.totals
    assert (t.as_filed.outcome.kind, t.as_filed.outcome.amount) == ("owed", 215)
    assert (t.recomputed.outcome.kind, t.recomputed.outcome.amount) == ("refund", 385)
    assert (t.difference, t.code, t.paid, t.still_open, t.direction) == (600, "in_your_favour", 215, 600, "claim")


def test_two_causes_at_once_and_an_error_of_the_return_itself():
    # Wages 58,000 for 68,000 and withholding 6,200 for 6,800. Line 15 is written 42,500 where 58,000 - 15,750 is 42,250.
    # Tax on 42,500: row 42,500-42,550 at 42,525: 1,192.50 + 12% x 30,600 = 4,864.50 -> 4,865. 6,200 - 4,865 = 1,335.
    given = facts()
    lines = as_computed(given, l1a=58000, l1z=58000, l9=58000, l11a=58000, l11b=58000, l15=42500, l16=4865, l18=4865, l22=4865,
                        l24=4865, l25a=6200, l25d=6200, l33=6200, l34=1335, l35a=1335)
    result = run(filed(**lines), given)
    found = why(result)
    assert found["11b"] == [("follows", ["1a"])] and found["15"] == ["arithmetic", ("follows", ["1a"])]
    assert found["24"] == [("follows", ["15", "1a"])] and set(found["34"][0][1]) == {"15", "1a", "25a"}
    assert [(a.line, a.as_filed, a.expected) for a in result.arithmetic] == [("15", 42500, 42250)]
    assert next(d for d in result.line_diffs if d.line == "15").reasons[0].params["expected"] == 42250


def test_a_dual_status_statement_has_no_totals_of_its_own():
    # Withholding is listed on the attached Form 1040-NR and added up on Form 1040 only.
    given = CheckupFacts(year=2025, residency=Residency(status="dual_status"))
    alone = filed(form="1040-NR", l25a=2000, l25d=2000, l33=0)
    assert [a.line for a in run(alone, given).arithmetic] == ["33"]
    whole = filed()
    whole.forms["f1040nr"] = alone.forms["f1040nr"]
    assert run(whole, given).arithmetic == []


def test_the_tax_line():
    given = facts()
    # Taxable 52,250. The rate schedule on 52,250 itself: 5,578.50 + 22% x 3,775 = 6,409.00; the table row says 6,415.
    change = {"l18": 6409, "l22": 6409, "l24": 6409, "l34": 391, "l35a": 391}
    result = run(filed(**as_computed(given, l16=6409, **change)), given)
    line = next(d for d in result.line_diffs if d.line == "16")
    assert [(r.code, r.params) for r in line.reasons] == [("tax_from_rate_schedule", {"expected": 6415})]
    wrong = run(filed(**as_computed(given, l16=6000)), given)
    assert why(wrong)["16"] == ["tax_lookup_differs"]


def test_the_tax_line_of_a_surviving_spouse(monkeypatch):
    # Joint brackets on 52,250: 2,385 + 12% x 28,400 = 5,793; the table row, at 52,275, 5,796.
    given, done = facts(), compute_return(facts())
    s = Sheet(2025)
    s.put("f1040", "15", 52250, "document", "sum_boxes")
    s.put("f1040", "16", 5796, "calculation", "tax_table", [Ref(form="f1040", line="15")])
    monkeypatch.setattr(module, "compute_return", lambda f: done.model_copy(
        update={"filing_status": "qualifying_surviving_spouse", "forms": s.forms}))
    found = why(run(filed(status="qss", whole=False, l15=52250, l16=5793), given))
    assert found["16"] == ["tax_from_rate_schedule"]


def itemized(**changes):
    """14,000 of state tax and 9,500 on a home: 23,500, all within the 2025 limit of $40,000. With 12,000 of interest: 35,500."""
    given = common.facts(common.w2("180000", "30000", b17="14000"), itemizable_items="yes", mortgage_fully_deductible=True,
                         itemized_amounts={"real_estate_tax": Decimal(9500), "mortgage_interest": Decimal(12000)})
    done = compute_return(given)
    lines = {n: line.amount for n, line in done.forms["sched_a"].items()}
    assert (lines["5d"], lines["5e"], lines["17"]) == (23500, 23500, 35500)
    return given, filed(schedules={"sched_a": {**lines, **changes}}, **as_computed_lines(done, l12e=(lines | changes)["17"]))


def test_the_limit_on_state_and_local_tax():
    # The limit of the years to 2024, 10,000, on line 5e of a 2025 return.
    given, old = itemized(**{"5e": 10000, "7": 10000, "17": 22000})
    result = run(old, given)
    line = next(d for d in result.line_diffs if (d.form, d.line) == ("sched_a", "5e"))
    assert [(r.code, r.params) for r in line.reasons] == [("state_tax_limit_old", {"limit": 40000, "old": 10000})]
    assert (line.source.op, [i.line for i in line.source.inputs]) == ("smaller_of", ["5d", "11b"])
    assert why(result)["sched_a.7"] == why(result)["sched_a.17"] == why(result)["12e"] == [("follows", ["5e"])]
    # More than line 5d is wrong on the paper too.
    given, over = itemized(**{"5e": 24000, "7": 24000, "17": 36000})
    assert ("5e", 24000, 23500) in [(a.line, a.as_filed, a.expected) for a in run(over, given).arithmetic]
    assert why(run(over, given))["sched_a.5e"] == ["state_tax_limit"]


def test_another_filing_status():
    # Head of household: 23,625; 68,000 - 23,625 = 44,375.
    given = facts()
    tax = calc.tax_from_taxable_income(44375, "head_of_household", 2025).tax
    lines = as_computed(given, l12e=23625, l14=23625, l15=44375, l16=tax, l18=tax, l22=tax, l24=tax, l34=6800 - tax, l35a=6800 - tax)
    found = why(run(filed(status="hoh", **lines), given))
    assert found["12e"] == ["filing_status_differs"] and found["16"] == ["filing_status_differs", ("follows", ["12e"])]


@pytest.mark.parametrize("amount,schedules,code", [
    (17750, None, "age_or_blindness"),  # 15,750 + 2,000
    (20000, {"sched_a": {"17": 20000}}, "itemized_on_return"),
    (15000, None, "standard_deduction_differs"),
])
def test_the_deduction(amount, schedules, code):
    result = run(filed(schedules=schedules, **as_computed(facts(), l12e=amount)), facts())
    assert why(result)["12e"] == [code]
    assert ("form_not_recomputed" in unable(result)) == bool(schedules)


def test_an_amount_the_facts_do_not_know():
    given = facts()
    result = run(filed(schedules={"sched_1": {"8z": 500, "9": 500, "10": 500}},
                       **as_computed(given, l8=500, l9=68500, l2a=40)), given)
    found = why(result)
    assert found["sched_1.8z"] == ["not_in_facts"] and found["8"] == [("follows", ["8z"])] and found["2a"] == ["not_in_facts"]
    bare = run(filed(**as_computed(given, l8=500, l9=68500)), given)  # Schedule 1 itself was not given
    assert why(bare)["8"] == ["schedule_not_given"] and why(bare)["9"] == [("follows", ["8"])]


def test_a_credit_left_out_with_its_schedule():
    # Two employers over the limit: 2 x 6,200 of Social Security tax against 10,918.20, so 1,481.80 -> 1,482.
    given = facts(*(w2(f"w{i}", f"Employer {i}", b1="100000", b2="18000", b3="100000", b4="6200", b5="100000", b6="1450")
                    for i in (0, 1)), ssn_valid_for_work=True)
    lines = as_computed(given)
    # Taxable 184,250: 17,651 + 24% x 80,900 = 37,067. With the credit 37,482 - 37,067 = 415 back; without, 1,067 owed.
    assert (lines["l31"], lines["l24"], lines["l34"]) == (1482, 37067, 415)
    result = run(filed(**{**lines, "l31": 0, "l32": 0, "l33": 36000, "l34": 0, "l35a": 0, "l37": 1067}), given)
    line = next(d for d in result.line_diffs if d.line == "31")
    assert [(r.code, r.params) for r in line.reasons] == [("schedule_not_on_return", {
        "form": "sched_3", "line": "15", "documents": ["w0", "w1"], "boxes": ["4"], "questions": [],
        "about": "excess_social_security"})]
    assert why(result)["34"] == why(result)["37"] == [("follows", ["31"])] and result.arithmetic == []
    assert why(run(filed(schedules={"sched_3": {}}, **{**lines, "l31": 0}), given))["sched_3.11"] == ["credit_not_claimed"]


def test_a_deduction_left_out_with_its_schedule():
    # 1,900 of student loan interest on Form 1098-E, no Schedule 1 with the return: line 10 is blank.
    given = common.facts(common.w2("60000", "6000"), common.form("1098-E", b1="1900"))
    lines = {f"l{n}": line.amount for n, line in compute_return(given).forms["f1040"].items()}
    assert lines["l10"] == 1900
    line = next(d for d in run(filed(**{**lines, "l10": 0}), given).line_diffs if d.line == "10")
    assert [(r.code, r.params) for r in line.reasons] == [("schedule_not_on_return", {
        "form": "sched_1", "line": "26", "documents": ["d1"], "boxes": ["1"], "questions": [], "about": "student_loan_interest"})]


def test_income_that_does_not_belong_on_the_front_of_form_1040nr():
    # Bank interest of 200 and dividends of 500 on lines 2b and 3b, and no Schedule NEC. The interest is not taxed, and the
    # dividends go on Schedule NEC: 500 x 30% = 150 on line 23a.
    given = abroad.facts(
        "Brazil", abroad.w2(b1="40000", b2="4500", b17="1200"), w2("i", "Example Bank", "1099-INT", b1="200"),
        w2("d", "Example Broker", "1099-DIV", b1a="500"), dividends_from_us_companies=True, interest_from_bank_deposits=True)
    lines = {f"l{n}": line.amount for n, line in compute_return(given).forms["f1040nr"].items()}
    assert lines["l23a"] == 150 and not {"l2b", "l3b"} & set(lines)
    result = run(filed(form="1040-NR", **{**lines, "l2b": 200, "l3b": 500, "l9": 40700, "l23a": 0}), given)
    found = {d.line: [(r.code, r.params) for r in d.reasons] for d in result.line_diffs}
    assert found["2b"] == [("not_taxed_here", {"documents": ["i"], "boxes": ["1"]})]
    assert found["3b"] == [("belongs_on_form", {"documents": ["d"], "boxes": ["1a"], "form": "sched_nec", "lines": ["1a.c"]})]
    (code, params), = found["23a"]
    assert (code, params["form"], params["line"], params["documents"], params["boxes"], params["about"]) == (
        "schedule_not_on_return", "sched_nec", "15", ["d"], ["1a"], None)


def asked_for(result):
    return {u.params["form"] for u in result.unable if u.code == "form_not_given"}


B, BOTH, NEITHER = {"sched_b"}, {"documents": ["a", "z"], "boxes": ["1"]}, set()
ASK = [("schedule_not_given", {"form": "sched_b"})]


@pytest.mark.parametrize("on_2b, abroad, asked, reasons", [
    # The interest was forgotten, so there was no Schedule B: nothing to enter.
    (0, False, NEITHER, [("schedule_not_on_return", {"form": "sched_b", "line": "4", **BOTH, "questions": [], "about": None})]),
    # The second bank was forgotten. A Schedule B is needed for "over $1,500" only: the documents say what is missing.
    (800, False, NEITHER, [("documents_differ", BOTH), ("one_document_left_out", {"documents": ["z"]})]),
    (1500, False, NEITHER, [("documents_differ", BOTH)]),
    (1501, False, B, ASK),
    (2050, False, B, None),
    (None, False, B, None),         # nobody looked at the line
    (800, True, B, ASK),            # an account abroad needs one whatever the amount
])
def test_a_schedule_is_asked_for_when_the_return_can_have_had_it(on_2b, abroad, asked, reasons):
    given = facts(w2(b1="88000.00", b2="10050.00"), w2("a", "Example Bank", "1099-INT", b1="800.00"),
                  w2("z", "Second Bank", "1099-INT", b1="1250.00"), foreign_accounts=abroad,
                  interest_adjustments=False, foreign_trust=False, foreign_account_income=False, foreign_accounts_over_10000=False)
    lines = {**as_computed(given), "l2b": on_2b}
    if on_2b is None:
        del lines["l2b"]
    result = run(filed(whole=on_2b is not None, **lines), given)
    assert asked_for(result) == asked
    assert next(([(r.code, r.params) for r in d.reasons] for d in result.line_diffs if d.line == "2b"), None) == reasons


def test_a_schedule_behind_a_schedule(monkeypatch):
    # 0.9% of 60,000 over 200,000: 540, on Form 8959 and through Schedule 2 on line 23, and withheld on line 25c.
    given = facts(w2(b1="260000.00", b2="60000.00", b5="260000.00", b6="4310.00"))
    both = {"sched_2", "f8959"}
    for on_23, on_25c, asked in ((0, 0, set()), (540, 540, both), (0, 540, {"f8959"}), (540, 0, both), (None, 0, both)):
        lines = {k: v for k, v in as_computed(given, l23=on_23, l25c=on_25c).items() if v is not None}
        assert asked_for(run(filed(whole=on_23 is not None, **lines), given)) == asked, (on_23, on_25c)
    # Itemized here, and the standard deduction on the return: there was no Schedule A. Any other amount came from one.
    given, _ = itemized()
    assert asked_for(run(filed(**as_computed(given, l12e=15750)), given)) == set()
    assert asked_for(run(filed(**as_computed(given, l12e=22000)), given)) == {"sched_a"}
    # A sale that was forgotten. Line 16 is not blank, but only its rates come from Schedule D.
    given = common.facts(common.w2("50000", "5000"), common.sale(5000), sales_adjustments=False)
    done = compute_return(given)
    assert {"sched_d"} == {r.form for r in done.forms["f1040"]["16"].source.inputs} - {"f1040"}
    assert asked_for(run(filed(**as_computed_lines(done, l7a=0)), given)) == set()
    assert "sched_d" in asked_for(run(filed(**as_computed_lines(done)), given))
    # A form that no line takes an amount from: nothing on the return says that it was not there.
    done.forms["f8863"] = {"1": done.forms["f1040"]["1a"]}
    monkeypatch.setattr(module, "compute_return", lambda f: done)
    assert asked_for(run(filed(**as_computed_lines(done, l7a=0)), given)) == {"f8863"}


def test_the_standard_deduction_of_a_split_year():
    # The computed return itemizes 2,000 of state tax (test_compute_dual_status). Filed with 15,750 on line 12e.
    given = split.facts(split.PAID, nonresident_period_state_tax=Decimal(500))
    result = run(filed(**as_computed(given, l12e=15750)), given)
    assert why(result)["12e"] == ["no_standard_deduction_split_year"]
    # Another amount is no standard deduction.
    assert "no_standard_deduction_split_year" not in why(run(filed(**as_computed(given, l12e=1234)), given))["12e"]
    # The Form 1040-NR is a statement that no figure of the return comes from: nothing asks for it.
    said = unable(result)
    assert "statement_not_compared" in said and ("form_not_given", {"form": "f1040nr"}) not in [
        (u.code, u.params) for u in result.unable]


def test_the_standard_deduction_on_form_1040nr():
    def reason(country, **answers):
        given = abroad.facts(country, abroad.w2(b1="40000", b2="4500", b17="1200"), **answers)
        lines = {f"l{n}": line.amount for n, line in compute_return(given).forms["f1040nr"].items()}
        found, = [d for d in run(filed(form="1040-NR", **{**lines, "l12": 15750}), given).line_diffs if d.line == "12"]
        return [(r.code, r.params) for r in found.reasons]

    assert reason("Brazil") == [("no_standard_deduction_nonresident", {})]
    assert reason("China", treaty_exemption="do_not_claim") == [("no_standard_deduction_nonresident", {})]
    # A student from India can have it by the treaty, and said that they do not claim it.
    assert reason("India", treaty_standard_deduction="do_not_claim") == [
        ("treaty_standard_deduction_not_claimed", {"answered": True})]


def test_a_child_who_does_not_count_is_named():
    # Tara, 10, has a Social Security number. Dev, 7, has an ITIN: no child tax credit, the credit for other dependents.
    kids = [common.child(name="Tara"), common.child(date(2018, 4, 4), name="Dev", has_ssn=False)]
    given = common.facts(common.w2("70000", "3000"), common.w2("10000", "100", "spouse"), status=common.JOINT, kids=kids,
                         **common.NUMBERS, **common.of("each", 2, **common.HOME, lived_with_you_in_us=True),
                         **{"dependent_2.has_itin_or_atin": True})
    done = compute_return(given)
    children = {n: line.amount for n, line in done.forms["sched_8812"].items()}
    assert (children["4"], children["6"]) == (1, 1)
    lines = {f"l{n}": line.amount for n, line in done.forms["f1040"].items()}
    result = run(filed("mfj", schedules={"sched_8812": {**children, "4": 2, "6": 0}}, **lines), given)
    found = {d.line: [(r.code, r.params) for r in d.reasons] for d in result.line_diffs if d.form == "sched_8812"}
    assert found["4"] == [("person_not_counted", {"questions": ["dependent_2.has_ssn"]})]
    assert found["6"] == [("answers_differ", {"questions": ["dependent_2.has_ssn"]})]
    # The other way around: Tara was left out.
    result = run(filed("mfj", schedules={"sched_8812": {**children, "4": 0}}, **lines), given)
    found = {d.line: [(r.code, r.params) for r in d.reasons] for d in result.line_diffs if d.form == "sched_8812"}
    assert found["4"] == [("answers_differ", {"questions": ["dependent_1.can_be_claimed", "dependent_1.lived_with_you"]})]


def test_the_earned_income_credit_left_out():
    given = facts(w2(b1="8000", b2="0"), ssn_valid_for_work=True, main_home_in_us=True, eic_child_of_another=False,
                  eic_disallowed_before=False)
    result = run(filed(**as_computed(given, l27a=0, l32=0, l33=0, l34=0, l35a=0)), given)
    assert why(result)["27a"] == ["credit_not_claimed"] and why(result)["34"] == [("follows", ["27a"])]


def test_a_credit_lost_because_of_a_document_left_out():
    # 12,000 and the 10,000 that was left out: 22,000, over the 19,104 where the credit without a child ends. As filed,
    # 12,000: 7.65% x (19,104 - 12,025) = 541.54 -> 542. The claim on 27a is a consequence of line 1a, not a second cause.
    given = facts(w2("w0", b1="12000", b2="300"), w2("w1", "Example Two", b1="10000", b2="900"), ssn_valid_for_work=True,
                  main_home_in_us=True, eic_child_of_another=False, eic_disallowed_before=False)
    done = checkup(filed(l1a=12000, l1z=12000, l9=12000, l11a=12000, l11b=12000, l12e=15750, l14=15750, l25a=300, l25d=300,
                         l27a=542, l32=542, l33=842, l34=842, l35a=842), given, today=TODAY)
    lines = {d.line: d for d in done.line_diffs if d.form == "f1040"}
    assert lines["27a"].recomputed == 0 and lines["27a"].source.op == "not_due"
    assert [(r.code, [c.line for c in r.caused_by], r.params["checked"]) for r in lines["27a"].reasons] == [
        ("follows", ["1a"], False)]
    for name in ("33", "34", "35a"):
        assert {c.line for r in lines[name].reasons for c in r.caused_by} == {"1a", "25a"}, name
    assert "not_in_facts" not in {r.code for d in done.line_diffs for r in d.reasons}


def test_no_consequence_is_called_unexplained():
    """Filed: the return as it comes out with one document left out. Every credit or limit it claims and the right return
    leaves blank (f1040 19, 27a, 28; Schedule 8812 16a to 27; Schedule D 21) follows from that document."""
    import test_compute_common as common

    home = common.of("each", 1, **common.HOME, lived_with_you_in_us=True)
    couple = dict(status=common.JOINT, kids=[common.child()], **common.NUMBERS, eic_disallowed_before=False, **home)
    lone = common.w2("20000", "500")
    seen = set()
    for documents, said in (
            ([lone, common.w2("40000", "2000", "spouse")], couple), ([common.w2("45000", "2000"), common.w2("600000", "90000", "spouse")], couple),
            ([common.w2("50000"), common.sale(-5000), common.sale(9000)], {"sales_adjustments": False})):
        given = common.facts(*documents, **said)
        done = compute_return(given.model_copy(update={"documents": given.documents[:-1]}))
        main, *_ = parts = {form: amounts for form in done.forms if form in READABLE_FORMS
                            and (amounts := {n: line.amount for n, line in done.forms[form].items()})}
        return_ = filed(status=given.filing_status, schedules={k: v for k, v in parts.items() if k != main},
                        **{f"l{n}": a for n, a in parts[main].items()})
        result = checkup(return_, given, today=TODAY)
        assert result.line_diffs
        for diff in result.line_diffs:
            assert "not_in_facts" not in {r.code for r in diff.reasons}, (diff.form, diff.line)
            if diff.source is not None and diff.source.op == "not_due":
                seen.add((diff.form, diff.line))
    assert seen >= {("f1040", "19"), ("f1040", "27a"), ("f1040", "28"), ("sched_8812", "27"), ("sched_d", "21")}


def test_a_credit_the_answers_do_not_allow():
    # 12,000 is in reach, but the number is not valid for work: line 27a stays blank because of that answer.
    done = checkup(filed(l1a=12000, l1z=12000, l9=12000, l11a=12000, l11b=12000, l12e=15750, l14=15750, l27a=542, l32=542,
                         l33=542, l34=542, l35a=542), facts(w2(b1="12000", b2="0"), ssn_valid_for_work=False), today=TODAY)
    reason, = next(d for d in done.line_diffs if d.line == "27a").reasons
    assert reason.code == "answers_differ" and "taxpayer.ssn_valid_for_work" in reason.params["questions"]


def test_key_lines_only():
    # Typed: the lines nobody typed are not known, and never zero. A chain through them still finds its cause.
    given = facts()
    typed = dict(whole=False, l1a=68000, l9=68000, l11a=68000, l12e=15750, l15=52250, l16=6415, l24=6415)
    result = run(filed(**typed, l25a=6200, l25d=6200, l33=6200, l37=215), given)
    assert why(result) == {"25a": ["documents_differ"], "25d": [("follows", ["25a"])], "33": [("follows", ["25a"])],
                           "37": [("follows", ["25a"])]}
    assert result.arithmetic == [] and result.totals.assumed_blank == ["34", "36", "38"]
    # Total income 500 over the wages: something on a line that was not typed.
    more = run(filed(**{**typed, "l9": 68500}, l25a=6800, l25d=6800, l33=6800, l34=385), given)
    reason = next(d for d in more.line_diffs if d.line == "9").reasons[0]
    assert reason.code == "lines_not_given" and {"form": "f1040", "line": "2b"} in reason.params["lines"]


def test_rounding_is_a_cause_of_its_own_kind():
    # 20,000.40 twice: 40,000.80 -> 40,001 on the form's rule; each rounded first gives 40,000.
    given = facts(w2("w0", "A", b1="20000.40", b2="1000"), w2("w1", "B", b1="20000.40", b2="1000"))
    result = run(filed(**as_computed(given, l1a=40000, l1z=40000, l9=40000, l11a=40000, l11b=40000, l15=24250)), given)
    assert result.document_checks[0].code == "matches" and why(result)["1a"] == ["rounding"]


def test_the_applied_overpayment_is_a_choice():
    # Line 36 "can't be changed later" and line 38 is a figure of the person or the IRS (Instructions for Form 1040 (2025),
    # pp. 63 and 65). Both are carried over, line 35a is 385 - 85 - 20, and neither is a difference or a cause of one.
    given = facts()
    result = run(filed(**as_computed(given, l36=85, l38=20, l35a=280)), given)
    assert why(result) == {} and result.totals.difference == 0
    assert [(n.form, n.line, n.code) for n in result.not_compared] == [
        ("f1040", "36", "persons_choice"), ("f1040", "38", "penalty_not_figured")]
    lines = result.computed.forms["f1040"]
    assert [(n, lines[n].amount, lines[n].source.op) for n in ("35a", "36", "38")] == [
        ("35a", 280, "calculate"), ("36", 85, "as_filed"), ("38", 20, "as_filed")]
    assert (result.computed.outcome.kind, result.computed.outcome.amount) == ("refund", 280)
    # The penalty is more than what is left over: 400 - 385 are owed (p. 65).
    more = run(filed(**as_computed(given, l38=400, l35a=0, l37=15)), given)
    assert why(more) == {} and (more.computed.outcome.kind, more.computed.outcome.amount) == ("owed", 15)
    assert [(n.line, n.code) for n in more.not_compared] == [("38", "penalty_not_figured")]
    # A refund that does not follow from them is still found.
    wrong = run(filed(**as_computed(given, l36=85, l35a=385)), given)
    assert why(wrong) == {"35a": ["arithmetic"]} and [a.line for a in wrong.arithmetic] == ["35a"]
    assert run(filed(**as_computed(given)), given).not_compared == []


def test_every_line_has_a_reason_and_every_cause_is_listed():
    given = facts()
    computed = as_computed(given)
    for line in computed:
        result = run(filed(**{**computed, line: computed[line] + 1000}), given)
        listed = {(d.form, d.line) for d in result.line_diffs}
        assert (("f1040", line[1:]) in listed) and all(d.reasons for d in result.line_diffs)
        for d in result.line_diffs:
            for r in d.reasons:
                assert r.code in module.REASON_CODES and all((c.form, c.line) in listed for c in r.caused_by)


# ── the documents ────────────────────────────────────────────────────────────
def check(result, name):
    return next(c for c in result.document_checks if c.check == name)


@pytest.mark.parametrize("amount,code,hints", [
    (50000, "return_lower", [("one_document_left_out", {"documents": ["w1"]})]),
    (90000, "return_higher", [("one_document_twice", {"documents": ["w1"]})]),
    (72000, "return_higher", [("other_box_used", {"boxes": ["5"]})]),
    (0, "return_lower", []),
])
def test_wages_against_the_forms(amount, code, hints):
    given = facts(w2("w0", "A", b1="50000", b2="4000", b5="52000"), w2("w1", "B", b1="20000", b2="1000", b5="20000"))
    found = check(run(filed(l1a=amount), given), "wages")
    assert (found.code, [(h.code, h.params) for h in found.hints]) == (code, hints)
    assert found.difference == 70000 - amount


def test_other_documents_on_a_resident_return():
    given = CheckupFacts(year=2025, residency=Residency(status="resident"), documents=[
        w2(kind="1099-INT", id_="i", b1="120.40", b3="30.20", b8="15"),
        w2(kind="1099-DIV", id_="d", b1a="200", b1b="150", b4="20"),
        w2(kind="1042-S", id_="s", b1="06", b2="50", b7a="7", b10="7"),
        w2(kind="1042-S", id_="t", b1="19", b2="5000", b3a="04", b10="0"), w2(kind="1098-T", id_="x"),
        w2(b1="1000", b2="10", id_="sp", owner="spouse")])
    result = run(filed(l2b=151, l2a=15, l3a=150, l3b=250, l25b=0, l25c=7), given)
    assert {c.check: c.code for c in result.document_checks} == {
        "interest": "matches", "tax_exempt_interest": "matches", "qualified_dividends": "matches", "dividends": "matches",
        "withheld_1099": "return_lower", "withheld_other": "matches"}
    said = {(u.code, u.params.get("document_id")) for u in result.unable}
    assert {("income_code_not_compared", "t"), ("document_kind_not_compared", "x"), ("document_owner_not_compared", "sp"),
            ("not_recomputed", None)} <= said


def test_documents_on_a_nonresident_return():
    # Wages 40,000 in box 1 with the 5,000 of a treaty on a Form 1042-S: line 1a 40,000 and line 1k 5,000.
    given = CheckupFacts(year=2025, residency=Residency(status="nonresident"), documents=[
        w2(b1="40000", b2="4000"), w2(kind="1042-S", id_="t", b1="19", b2="5000", b3a="4", b7a="0", b10="0"),
        w2(kind="1042-S", id_="d", b1="06", b2="300", b7a="30", b10="30"), w2(kind="1099-INT", id_="i", b1="80")])
    lines = dict(form="1040-NR", l1a=40000, l1k=5000, l25a=4000, l25g=30, l23a=30)
    result = run(filed(schedules={"sched_nec": {"1a.a": 300, "13a": 300, "14a": 30, "15": 30}}, **lines), given)
    assert {c.check: c.code for c in result.document_checks} == dict.fromkeys(
        ("wages", "dividends", "withheld_w2", "withheld_other"), "matches")
    assert "nonresident_interest_not_compared" in unable(result)
    assert check(run(filed(**lines), given), "dividends").code == "line_not_read"  # Schedule NEC was not given
    assert check(run(filed(**{**lines, "l23a": 0}), given), "dividends").code == "return_lower"


def test_the_credit_of_a_1042_s_is_box_10():
    # Instructions for Form 1040-NR (2025), Line 25g: "The withholding credit should be shown in box 10 of your Form(s) 1042-S".
    # Withheld 700 in box 7a, 500 of it repaid in the year (box 9): box 10 is 200.
    def told(credit, **boxes):
        given = CheckupFacts(year=2025, residency=Residency(status="nonresident"), documents=[
            w2(kind="1042-S", id_="s", b1="16", b2="5000", b7a="700", **boxes)])
        found = check(run(filed(form="1040-NR", l25g=credit), given), "withheld_other")
        return found.code, found.difference

    assert told(200, b10="200") == ("matches", 0)
    assert told(700, b10="200") == ("return_higher", -500)
    assert told(850, b10="850") == ("matches", 0)       # 150 more withheld by another agent (box 8)
    assert told(700)[0] == "document_box_missing"


def test_a_box_or_a_line_that_is_not_known_is_never_zero():
    given = facts(w2(b1="68000"))
    result = run(filed(whole=False, l1a=68000, l24=6415), given)
    assert (check(result, "wages").code, check(result, "withheld_w2").code) == ("matches", "document_box_missing")
    assert result.computed is None and result.line_diffs == [] and "not_recomputed" in unable(result)
    assert check(run(filed(whole=False, l24=6415), facts()), "wages").code == "line_not_read"
    none = CheckupFacts(year=2025, residency=Residency(status="resident"))
    assert [h.code for h in check(run(filed(l1a=500), none), "wages").hints] == ["no_document_entered"]


# ── the form ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("status,form,code,expected", [
    ("resident", "1040", "same_form", "1040"), ("nonresident", "1040", "other_form", "1040-NR"),
    ("nonresident", "1040-NR", "same_form", "1040-NR"), ("resident", "1040-NR", "other_form", "1040"),
    ("dual_status", "1040", "dual_status_statement", "1040"), ("dual_status", "1040-NR", "other_form", "1040"),
])
def test_the_form(status, form, code, expected):
    result = run(filed(form=form, l1a=100), CheckupFacts(year=2025, residency=Residency(status=status)))
    assert (result.form_check.code, result.form_check.expected) == (code, expected)


def test_the_form_after_a_first_year_choice():
    # Pub. 519 (2025) p. 10: the choice makes the nonresident year a dual-status one that ends on Form 1040. "You must attach
    # a statement to Form 1040 or 1040-SR to make the first-year choice" (p. 11): whoever sent Form 1040-NR did not make it.
    who = Residency(status="nonresident", next_year_test_met_on=date(2026, 6, 3))
    given = CheckupFacts(year=2025, residency=who, first_year_choice="make")
    for form, found in (("1040", ("dual_status_statement", "1040", "dual_status", [])), ("1040-NR", ("same_form", "1040-NR", "nonresident", []))):
        said = run(filed(form=form, l1a=100), given, FilingHistory(filed_on=date(2026, 7, 1))).form_check
        assert (said.code, said.expected, said.residency, said.conditions) == found


@pytest.mark.parametrize("choice, filed_on, code, conditions", [
    (None, None, "other_form", ["first_year_choice_not_recorded"]),
    (None, date(2026, 6, 3), "other_form", ["first_year_choice_not_recorded"]),
    (None, date(2026, 3, 20), "other_form", ["first_year_choice_too_early"]),
    # The answer "no" is an answer: nobody has to look for the statement, whatever day it was sent on.
    ("do_not_make", date(2026, 3, 20), "other_form", ["first_year_choice_not_made"]),
    ("do_not_make", None, "other_form", ["first_year_choice_not_made"]),
    # Sent too early it does not count: "you will be treated as a nonresident alien for all of 2025" (p. 11).
    ("make", date(2026, 3, 20), "other_form", ["first_year_choice_too_early"]),
    ("make", date(2026, 6, 3), "dual_status_statement", []), ("make", None, "dual_status_statement", ["first_year_choice_day_unknown"]),
])
def test_form_1040_before_the_choice_could_be_made(choice, filed_on, code, conditions):
    # Pub. 519 (2025) ch. 1: no Form 1040 with the choice before the test for 2026 is met, on June 3, 2026 here.
    who = Residency(status="nonresident", result={"first_year_choice": {"available": True}}, next_year_test_met_on=date(2026, 6, 3))
    found = run(filed(l1a=100), CheckupFacts(year=2025, residency=who, first_year_choice=choice),
                FilingHistory(filed_on=filed_on)).form_check
    assert (found.code, found.conditions) == (code, conditions)
    named = {"first_year_choice_too_early", "first_year_choice_day_unknown"} & set(conditions)
    assert found.test_met_on == (date(2026, 6, 3) if named else None)


@pytest.mark.parametrize("deduction, schedules, whole, said", [
    (15750, None, True, True), (4300, None, True, True), (None, None, False, True),   # the last: line 12e is not known
    (0, None, True, False), (4300, {"sched_a": {"17": 4300}}, True, False),           # nothing deducted, or itemized
])
def test_a_nonresident_who_sent_form_1040_lost_the_standard_deduction(deduction, schedules, whole, said):
    lines = {"l1a": 60000} | ({} if deduction is None else {"l12e": deduction})
    found = run(filed(whole=whole, schedules=schedules, **lines), CheckupFacts(year=2025, residency=Residency(status="nonresident")))
    assert found.form_check.conditions == (["no_standard_deduction_nonresident"] if said else [])


@pytest.mark.parametrize("claim, said", [("claim", []), ("do_not_claim", ["no_standard_deduction_nonresident"])])
def test_the_treaty_with_india_keeps_the_standard_deduction(claim, said):
    given = abroad.facts("India", abroad.w2(b1="40000", b2="4500"), treaty_standard_deduction=claim, blind=False,
                         claimed_as_dependent=False)
    found = run(filed(l1a=40000, l12e=15750), given)
    assert found.computed is not None and found.computed.form == "1040-NR"
    assert (found.form_check.code, found.form_check.conditions) == ("other_form", said)


# ── a couple ─────────────────────────────────────────────────────────────────
RESIDENT, AWAY, PART = Residency(status="resident"), Residency(status="nonresident"), Residency(
    status="dual_status", starting_date=date(2025, 6, 1))


def couple(own, spouse, statement=None, form="1040", status="mfj", **more):
    given = CheckupFacts(year=2025, residency=own, spouse=spouse, documents=[
        w2(b1="60000", b2="6000"), w2("i", "Example Bank", "1099-INT", b1="100")], **more)
    return run(filed(status, form, l1a=60000, l25a=6000), given, FilingHistory(joint_statement=statement))


@pytest.mark.parametrize("own, spouse, code", [
    (RESIDENT, "nonresident", "same_form"), (RESIDENT, "dual_status", "same_form"), (AWAY, "resident", "other_form"),
    (AWAY, "dual_status", "other_form"), (PART, "resident", "dual_status_statement"),
])
def test_a_joint_return_with_a_spouse_who_was_no_resident(own, spouse, code):
    # Whatever form the facts lead to, such a joint return needs the statement that both spouses signed. Until the person
    # has said whether it was there, nothing is concluded about the form, and nothing is worked again.
    asked = couple(own, spouse)
    assert (asked.form_check.code, asked.form_check.expected, asked.form_check.statement) == ("joint_statement_unknown", None, True)
    assert [(p.code, p.kind) for p in asked.problems] == [("joint_statement_unknown", "missing")]
    with_it = couple(own, spouse, True)
    assert (with_it.form_check.code, with_it.form_check.expected, with_it.form_check.conditions) == ("joint_choice_not_covered", None, [])
    assert [p.code for p in with_it.problems] == ["section_6013_election_not_covered"] and with_it.computed is None
    assert (with_it.totals.difference, with_it.line_diffs) == (None, [])
    # Residents all year by the choice: the whole year's documents count, also in a year that was split without it.
    assert check(with_it, "interest").code == "return_lower"
    without = couple(own, spouse, False)
    assert without.form_check.code == code and "joint_return_without_statement" in without.form_check.conditions
    assert without.form_check.statement and any("6013" in c.source for c in without.form_check.citations)


def test_a_joint_return_that_no_statement_opens():
    # Neither spouse was a citizen or resident: IRC 6013(g)(2). What the person says about a statement changes nothing.
    for said in (None, True, False):
        found = couple(AWAY, "nonresident", said).form_check
        assert (found.code, found.expected, found.statement) == ("other_form", "1040-NR", False)
        assert found.conditions[0] == "joint_return_of_two_nonresidents"


def test_a_couple_with_nothing_to_ask():
    assert couple(RESIDENT, "resident").form_check.conditions == []
    assert couple(RESIDENT, None).form_check.code == "same_form"                          # the spouse's residency is not known
    assert couple(RESIDENT, "nonresident", status="mfs").form_check.code == "same_form"   # a separate return needs no choice
    assert couple(AWAY, "resident", form="1040-NR", status="mfs").form_check.code == "same_form"


def test_a_choice_of_an_earlier_year_goes_on():
    # It makes both residents in later years too, jointly or separately filed, until it ends: nothing says "wrong form".
    for form, status in (("1040", "mfj"), ("1040", "mfs"), ("1040-NR", "mfs")):
        found = couple(AWAY, "resident", form=form, status=status, choice_continues=True)
        assert (found.form_check.code, found.form_check.expected, found.form_check.statement) == ("joint_choice_not_covered", None, False)
        assert [p.code for p in found.problems] == ["section_6013_election_not_covered"] and found.computed is None


def test_a_joint_return_that_was_not_open_gets_its_own_words_on_the_draft_page(monkeypatch):
    # Separate Forms 1040-NR instead of the joint return. "After the due date the law does not allow the change" is about
    # joint returns that were open to the couple: Reg. 1.6013-1(a)(1).
    monkeypatch.setattr(module, "compute_return", lambda f: nonresident_result().model_copy(
        update={"filing_status": "married_filing_separately"}))
    given = CheckupFacts(year=2025, residency=AWAY, spouse="nonresident", facts=facts())
    joint = filed("mfj", l1a=40000)
    draft = amendment_draft(run(joint, given), joint, FilingHistory(**PLAIN, payments=[]))
    codes = {u.code for u in draft.missing}
    assert "joint_return_not_open" in codes and "joint_to_separate_not_covered" not in codes
    given = given.model_copy(update={"residency": RESIDENT, "spouse": "resident"})
    codes = {u.code for u in amendment_draft(run(joint, given), joint, FilingHistory(**PLAIN, payments=[])).missing}
    assert "joint_to_separate_not_covered" in codes and "joint_return_not_open" not in codes


def first_year_choice(wages="60000"):
    """H-1B from August 1, 2025 with the choice made: 4,000 of the dividends and 300 of the interest came before."""
    result = residency.classify(
        [{"status": "H-1B", "start": "2025-08-01", "end": None}], {2023: 0, 2024: 0, 2025: 153}, 2025,
        first_us_entry="2025-08-01", stays=[(date(2025, 8, 1), DEC31)], following_year_days=300, prior_year_resident=False)
    who = Residency(status="nonresident", country="Brazil", statuses_in_year=["H-1B"], result=result.model_dump(mode="json"))
    given = facts(
        w2(b1=wages, b2="6000", b17="1500"), w2("d", "Example Broker", "1099-DIV", b1a="5000"),
        w2("i", "Example Bank", "1099-INT", b1="400"), blind=None, claimed_as_dependent=None, worked_outside_us=False,
        first_year_choice="make", first_year_choice_last_year=False, interest_adjustments=False, dividend_adjustments=False,
        foreign_trust=False, dividends_from_us_companies=True, interest_from_bank_deposits=True,
        **{f"nonresident_period_{k}": Decimal(v) for k, v in {
            "wages": 0, "withholding": 0, "state_tax": 0, "dividends": 4000, "interest": 300}.items()})
    return given.model_copy(update={"form": "1040-NR", "residency": who})


def test_the_choice_counts_while_a_question_is_open():
    # Without the facts of the return the comparison still knows whose year it is: a Form 1040 with a statement, and
    # documents of the whole year that are no measure for lines 2b and 3b.
    whole = first_year_choice()
    lines = as_computed(whole)
    open_ = [Problem(code="question_open", params={"question": "worked_outside_us", "person": "taxpayer"}, kind="missing")]
    given = CheckupFacts(year=2025, residency=whole.residency, documents=whole.documents, problems=open_, first_year_choice="make")
    found = run(filed(**lines), given)
    assert (found.form_check.code, found.form_check.residency) == ("dual_status_statement", "dual_status")
    assert "interest" not in {c.check for c in found.document_checks} and "dual_status_amounts_not_compared" in unable(found)
    # Not made, or found impossible by the calculator: a nonresident year.
    refused = [Problem(code="first_year_choice_not_available", params={}, kind="missing")]
    for other in ({"first_year_choice": "do_not_make"}, {"first_year_choice": None}, {"problems": refused}):
        found = run(filed(**lines), given.model_copy(update=other))
        assert (found.form_check.code, found.form_check.expected) == ("other_form", "1040-NR")


def test_a_workspace_passes_the_recorded_choice_on(tmp_path):
    _, _, ws = settle(load("ds08_first_year_choice_w2_only"), tmp_path)
    interview = ws.load_interview()
    del interview["return_answers"]["taxpayer.other_items"]
    ws.save_answers(interview=interview)
    given = checkup_facts(ws, today=TODAY)
    assert given.facts is None and given.first_year_choice == "make"
    assert run(filed(l1a=1), given).form_check.code == "dual_status_statement"


def test_the_documents_after_a_first_year_choice():
    # Lines 2b and 3b have the resident part, 100 and 1,000. The Forms 1099 are of the whole year, so they are no measure.
    given = first_year_choice()
    lines = as_computed(given)
    assert (lines["l2b"], lines["l3b"]) == (100, 1000)
    found = run(filed(**lines), given)
    assert found.form_check.code == "dual_status_statement" and found.line_diffs == []
    assert {(c.check, c.code) for c in found.document_checks} == {("wages", "matches"), ("withheld_w2", "matches")}
    assert "dual_status_amounts_not_compared" in unable(found)


def test_a_filing_status_that_changes_no_amount():
    # Separate and single share the deduction and, at this income, the tax.
    found = run(filed(status="mfs", **as_computed(facts())), facts())
    assert found.line_diffs == [] and found.form_check.conditions == ["other_filing_status"]
    assert (found.form_check.filed_status, found.form_check.expected_status) == ("married_filing_separately", "single")
    assert "filing_status_unknown" in unable(run(filed(status=None, l1a=1), facts()))


def test_a_form_nobody_can_judge():
    open_ = [Problem(code="question_open", params={"question": "presence"}, kind="missing")]
    result = run(filed(l1a=100), CheckupFacts(year=2025, residency_problems=open_, documents=[w2(b1="100", b2="0", b4="6", b6="1")]))
    assert (result.form_check.code, result.form_check.expected, result.form_check.problems) == ("residency_not_settled", None, open_)
    assert "fica_not_settled" in unable(result) and result.fica.findings == []
    # Without any such tax on the Form W-2 there is nothing to settle.
    result = run(filed(l1a=100), CheckupFacts(year=2025, residency_problems=open_, documents=[w2(b1="100", b2="0")]))
    assert "fica_not_settled" not in unable(result)


def test_an_unreadable_return_still_gets_what_needs_no_return():
    given = CheckupFacts(year=2025, residency=Residency(status="nonresident"), documents=[W2_FICA],
                         statuses=[Period(start=date(2023, 8, 1), name="F-1")])
    result = run(FiledReturn(ok=False), given)
    assert result.fica.amount == Decimal("3825.00") and result.form_check.expected == "1040-NR"
    assert "filed_return_not_read" in unable(result) and result.document_checks == []


# ── Social Security and Medicare tax ─────────────────────────────────────────
W2_FICA = w2(b1="50000", b2="4000", b3="50000", b4="3100.00", b5="50000", b6="725.00")  # 6.2% and 1.45%


def fica(residency, periods, document=W2_FICA, jobs=(), history=None, starting=None):
    given = CheckupFacts(
        year=2025, residency=Residency(status=residency, starting_date=starting), documents=[document],
        statuses=[Period(start=s, end=e, name=n) for n, s, e in periods],
        jobs=[Period(start=s, end=e, name="Example Systems") for s, e in jobs])
    return run(filed(l1a=50000), given, history)


OPT = ("F-1", date(2022, 8, 1), date(2025, 9, 30))
H1B = ("H-1B", date(2025, 10, 1), None)


def test_withheld_from_a_nonresident_student():
    found = fica("nonresident", [("F-1", date(2022, 8, 1), None)])
    only = found.fica.findings[0]
    assert (only.code, only.amount, found.fica.amount) == ("withheld_while_exempt", Decimal("3825.00"), Decimal("3825.00"))
    assert found.fica.route == ["ask_employer_first", "form_843_with_form_8316"] and only.conditions == ["work_fits_the_visa"]
    assert [(p.start, p.end) for p in only.exempt] == [(JAN1, DEC31)]
    assert [d.date for d in found.deadlines if d.code == "fica_claim"] == [date(2029, 4, 17)]
    repaid = fica("nonresident", [("F-1", date(2022, 8, 1), None)], history=FilingHistory(fica_repaid={"w0": Decimal("825")}))
    assert repaid.fica.amount == Decimal("3000.00") and repaid.fica.route == found.fica.route
    assert [d for d in repaid.deadlines if d.code == "fica_claim"]


def test_all_of_it_was_given_back():
    # Nothing to ask for and nothing to claim: no steps, and no last day for a claim.
    done = fica("nonresident", [("F-1", date(2022, 8, 1), None)], history=FilingHistory(fica_repaid={"w0": Decimal("3825")}))
    only = done.fica.findings[0]
    assert (only.code, only.amount, only.repaid, done.fica.amount) == ("withheld_while_exempt", 0, Decimal("3825"), 0)
    assert done.fica.route == ["keep_the_letter"] and not [d for d in done.deadlines if d.code == "fica_claim"]


@pytest.mark.parametrize("boxes", [{}, {"b4": "0", "b6": "0.00"}, {"b4": "0"}])
def test_empty_boxes_4_and_6_are_what_a_student_should_have(boxes):
    paid = w2(b1="50000", b2="4000", **boxes)
    found = fica("nonresident", [("F-1", date(2022, 8, 1), None)], document=paid)
    assert [(f.code, f.params) for f in found.fica.findings] == [("nothing_withheld", {})]
    assert (found.fica.amount, found.fica.route) == (0, []) and not [d for d in found.deadlines if d.code == "fica_claim"]
    # One of the two shows tax and the other is empty: that is a box somebody did not copy.
    half = fica("nonresident", [("F-1", date(2022, 8, 1), None)], document=w2(b1="50000", b2="4000", b6="725")).fica
    assert [(f.code, f.params) for f in half.findings] == [("document_box_missing", {"box": "4"})] and half.amount is None


@pytest.mark.parametrize("residency,periods,code", [
    ("resident", [("F-1", date(2018, 8, 1), None)], "resident_not_exempt"),
    ("nonresident", [("F-1", date(2022, 8, 1), date(2025, 1, 31)), ("H-1B", date(2025, 2, 1), None)], "status_not_exempt"),
])
def test_tax_that_was_owed(residency, periods, code):
    found = fica(residency, periods, jobs=[(date(2025, 3, 1), None)])
    assert found.fica.findings[0].code == code and found.fica.amount == 0 and found.fica.route == []
    assert not [d for d in found.deadlines if d.code == "fica_claim"]


def test_a_change_of_status_needs_the_pay_statements():
    found = fica("nonresident", [OPT, H1B]).fica
    only = found.findings[0]
    assert (only.code, only.amount, only.at_most, found.amount) == ("split_needed", None, Decimal("3825.00"), None)
    assert only.params == {"periods": [{"start": "2025-01-01", "end": "2025-09-30"}]} and only.exempt[0].end == date(2025, 9, 30)
    # The exempt time can also begin during the year.
    later = fica("nonresident", [("H-4", date(2023, 5, 1), date(2025, 1, 31)), ("F-1", date(2025, 2, 1), None)]).fica
    assert later.findings[0].params == {"periods": [{"start": "2025-02-01", "end": "2025-12-31"}]}
    part = FilingHistory(fica_parts={"w0": FicaPart(social_security=Decimal("2300"), medicare=Decimal("540"))})
    assert fica("nonresident", [OPT, H1B], history=part).fica.amount == Decimal("2840")
    over = FilingHistory(fica_parts={"w0": FicaPart(social_security=Decimal("3200"), medicare=Decimal("540"))})
    assert fica("nonresident", [OPT, H1B], history=over).fica.findings[0].code == "split_over_boxes"
    # The job ended before the change: the whole of it is exempt.
    assert fica("nonresident", [OPT, H1B], jobs=[(JAN1, date(2025, 8, 31))]).fica.amount == Decimal("3825.00")


def test_a_dual_status_year_and_a_dependant():
    found = fica("dual_status", [("J-1", date(2023, 1, 5), None)], starting=date(2025, 7, 1)).fica.findings[0]
    assert found.code == "split_needed" and found.params == {"periods": [{"start": "2025-01-01", "end": "2025-06-30"}]}
    # Pub. 519 (2025) ch. 8: work by an F-2, J-2, M-2 or Q-3 family member is covered by Social Security.
    for status in ("F-2", "J-2 dependent of a J-1 student", "M-2", "Q-3"):
        family = fica("nonresident", [(status, date(2023, 1, 5), None)]).fica
        assert [(f.code, f.amount) for f in family.findings] == [("family_not_exempt", None)] and (family.amount, family.route) == (0, [])
    # Covered means due: a Form W-2 without these taxes is a question for the employer. It is no longer passed over in silence.
    empty = fica("nonresident", [("J-2", date(2023, 1, 5), None)], document=w2(b1="50000", b2="4000")).fica
    assert [(f.code, f.params) for f in empty.findings] == [("nothing_withheld_while_due", {"because": "family_not_exempt"})]
    # Days with no status on record count against the whole: the person may have worked then.
    assert fica("nonresident", [("F-1", date(2022, 8, 1), date(2025, 5, 31))]).fica.findings[0].code == "split_needed"
    arrived = fica("nonresident", [("F-1", date(2025, 8, 15), None)]).fica
    assert arrived.amount == Decimal("3825.00") and arrived.findings[0].exempt[0].start == date(2025, 8, 15)


def test_additional_medicare_tax_is_not_for_form_843():
    # 250,000: Medicare 3,625 + 0.9% x 50,000 = 450. Social Security 6.2% x 176,100 = 10,918.20.
    big = w2(b1="250000", b2="50000", b3="176100", b4="10918.20", b5="250000", b6="4075.00")
    found = fica("nonresident", [("F-1", date(2022, 8, 1), None)], document=big).fica.findings[0]
    assert (found.amount, found.additional_medicare) == (Decimal("14543.20"), Decimal("450.00"))
    assert "additional_medicare_on_return" in found.conditions
    unknown = fica("nonresident", [("F-1", date(2022, 8, 1), None)], document=w2(b1="50000", b2="1", b4="3100")).fica
    assert (unknown.findings[0].code, unknown.findings[0].params, unknown.amount) == ("document_box_missing", {"box": "6"}, None)


# ── deadlines ────────────────────────────────────────────────────────────────
def dates(history, form="1040", **lines):
    result = run(filed(form=form, **(lines or {"l1a": 100})), CheckupFacts(year=2025), history)
    return {d.code: d.date for d in result.deadlines}, result


def test_a_return_filed_in_time():
    # April 15, 2029 is a Sunday and April 16 Emancipation Day in DC: April 17.
    # Who filed in time is told so, and not that a day is over that did no harm.
    found, result = dates(FilingHistory(filed_on=date(2026, 3, 1)))
    assert found == {"filed_on_time": date(2026, 4, 15), "refund_claim": date(2029, 4, 17)}
    assert result.deadlines[0].params == {"filed_on": "2026-03-01"}
    assert not next(d for d in result.deadlines if d.code == "refund_claim").passed
    # The later day is there only for who has an extension.
    assert dates(FilingHistory(filed_on=date(2026, 9, 1), extended=True))[0]["filed_on_time"] == date(2026, 10, 15)
    for extended in (None, False):
        assert dates(FilingHistory(filed_on=date(2026, 9, 1), extended=extended))[0].keys() & {
            "filed_on_time", "return_due", "extended_due"} == {"return_due"}
    assert dates(FilingHistory(extended=True))[0] == {"return_due": date(2026, 4, 15), "extended_due": date(2026, 10, 15)}
    assert "filed_date_unknown" in unable(dates(None)[1])
    assert "filed_date_impossible" in unable(dates(FilingHistory(filed_on=date(2027, 1, 1)))[1])


def test_a_late_return():
    # Filed August 3, 2026 without an extension: three years to August 3, 2029 (a Friday), but withholding counts as paid
    # April 15, 2026, and a claim after April 15, 2029 no longer reaches it.
    found, _ = dates(FilingHistory(filed_on=date(2026, 8, 3), extended=False))
    assert (found["refund_claim"], found["refund_claim_prepaid"]) == (date(2029, 8, 3), date(2029, 4, 15))
    # With an extension the look-back is six months longer.
    assert "refund_claim_prepaid" not in dates(FilingHistory(filed_on=date(2026, 8, 3), extended=True))[0]
    assert "extension_unknown" in unable(dates(FilingHistory(filed_on=date(2026, 8, 3)))[1])


@pytest.mark.parametrize("filed_on, extended, said", [
    (date(2026, 4, 15), False, False), (date(2026, 4, 16), False, True), (date(2026, 4, 20), None, True),
    (date(2026, 4, 21), False, False), (date(2026, 4, 16), True, False),
])
def test_a_filing_date_that_may_be_the_day_of_acceptance(filed_on, extended, said):
    # Sent on April 15, accepted on April 16: on time (Pub. 17 (2025) ch. 1), and the last day is April 17, 2029, not April 16.
    _, result = dates(FilingHistory(filed_on=filed_on, extended=extended))
    assert [u.params for u in result.unable if u.code == "filed_just_after_due"] == (
        [{"filed_on": filed_on.isoformat(), "due": "2026-04-15"}] if said else [])


def test_interest_runs_on_tax_that_is_still_to_be_paid():
    wrong, given = one_form_left_out()                                  # 4,050 too little
    day = {d.code: (d.date, d.passed) for d in run(wrong, given).deadlines}
    assert day["interest_from"] == (date(2026, 4, 15), True)
    settled = FilingHistory(irs_changed=True, amended_before=False, refund_received=2105, payments=[after_filing(4050)],
                            irs_adjusted=IrsAdjusted(total_tax=13345, total_payments=11400))
    for return_, facts_, history in ((wrong, given, settled), (filed(**as_computed(facts(), **WRONG_WITHHOLDING)), facts(), None),
                                     (filed(**as_computed(facts())), facts(), None)):
        assert "interest_from" not in {d.code for d in run(return_, facts_, history).deadlines}
    # The return is as it should be, and its 215 were never paid.
    due = facts(w2(b1="68000.00", b2="6200.00"))
    unpaid = run(filed(**as_computed(due)), due, FilingHistory(**PLAIN, payments=[]))
    assert (unpaid.totals.difference, unpaid.totals.still_open) == (0, -215)
    assert "interest_from" in {d.code for d in unpaid.deadlines}


def test_a_payment_opens_its_own_two_years():
    paid = [TaxPayment(kind="with_return", amount=300, paid_on=date(2026, 4, 15)),
            TaxPayment(kind="after_filing", amount=200, paid_on=date(2028, 6, 1))]
    result = run(filed(l1a=100), CheckupFacts(year=2025), FilingHistory(filed_on=date(2026, 4, 1), payments=paid),
                 today=date(2029, 5, 1))
    late = [d for d in result.deadlines if d.code == "refund_claim_payment"]
    assert [(d.date, d.amount_limit, d.passed) for d in late] == [(date(2030, 6, 3), 200, False)]  # June 1, 2030: Saturday
    assert next(d for d in result.deadlines if d.code == "refund_claim").passed


@pytest.mark.parametrize("year, form, filed_on, extended, due, longer, claim, prepaid", [
    # June 15, 2025 was a Sunday. "If your regular due date is June 16, 2025, this will extend the due date to December 15,
    # 2025" (Pub. 519 (2024), ch. 7). A return before June 15 counts as filed on June 15 (IRC 6513(a)), one on June 16 as of then.
    (2024, "1040-NR", date(2025, 6, 2), False, date(2025, 6, 16), date(2025, 12, 15), date(2028, 6, 15), None),
    (2024, "1040-NR", date(2025, 6, 16), False, date(2025, 6, 16), date(2025, 12, 15), date(2028, 6, 16), None),
    # June 15, 2024 was a Saturday, December 15, 2024 a Sunday.
    (2023, "1040-NR", date(2024, 6, 1), False, date(2024, 6, 17), date(2024, 12, 16), date(2027, 6, 15), None),
    # April 15, 2023 was a Saturday and April 17 Emancipation Day; October 15, 2023 a Sunday. Rev. Rul. 2003-41: situation 1,
    # a return before the weekend counts as of April 15; situation 3, one on the next working day as of that day (April 18,
    # 2026 is a Saturday); situation 2, tax withheld is out of reach three years after April 15, and with an extension after
    # October 15.
    (2022, "1040", date(2023, 4, 1), False, date(2023, 4, 18), date(2023, 10, 16), date(2026, 4, 15), None),
    (2022, "1040", date(2023, 4, 18), False, date(2023, 4, 18), date(2023, 10, 16), date(2026, 4, 20), None),
    (2022, "1040", date(2023, 8, 1), False, date(2023, 4, 18), date(2023, 10, 16), date(2026, 8, 3), date(2026, 4, 15)),
    (2022, "1040", date(2023, 11, 1), True, date(2023, 4, 18), date(2023, 10, 16), date(2026, 11, 2), date(2026, 10, 15)),
])
def test_a_weekend_moves_the_last_day_and_not_what_is_counted_from_it(year, form, filed_on, extended, due, longer, claim, prepaid):
    lines = module._Filed(filed(form=form, l24=30, **({"l1a": 100} if form == "1040" else {})), year)
    found = {d.code: d.date for d in module._deadlines(
        lines, form, FilingHistory(filed_on=filed_on, extended=extended), module.FicaCheck(), year, date(2026, 12, 23),
        module._Unables())}
    assert (found["return_due"], found["extended_due"], found["refund_claim"], found.get("refund_claim_prepaid")) == (
        due, longer, claim, prepaid)


def test_a_nonresident_without_wages_is_due_in_june():
    found, _ = dates(FilingHistory(filed_on=date(2026, 5, 1)), form="1040-NR", l24=30)
    assert found == {"filed_on_time": date(2026, 6, 15), "refund_claim": date(2029, 6, 15)}
    assert dates(FilingHistory(extended=True), form="1040-NR", l24=30)[0] == {
        "return_due": date(2026, 6, 15), "extended_due": date(2026, 12, 15)}


# ── the amounts ──────────────────────────────────────────────────────────────
def test_what_is_still_open():
    given = facts()
    wrong = filed(**as_computed(given, l25a=7000, l25d=7000, l33=7000, l34=585, l35a=585))  # 200 too much back
    assert (run(wrong, given).totals.still_open, run(wrong, given).totals.direction) == (None, "pay")
    assert "refund_received_unknown" in unable(run(wrong, given))
    t = run(wrong, given, FilingHistory(**PLAIN, refund_received=585)).totals
    assert (t.difference, t.code, t.still_open, t.direction) == (-200, "in_the_irs_favour", -200, "pay")
    assert "refund_difference_unexplained" in unable(run(wrong, given, FilingHistory(refund_received=385)))
    assert "later_changes_unknown" in unable(run(wrong, given, FilingHistory(refund_received=585)))
    again = run(wrong, given, FilingHistory(amended_before=True, irs_changed=False, refund_received=585))
    assert again.totals.difference is None and "adjusted_figures_missing" in unable(again)
    offset = FilingHistory(**PLAIN, refund_received=0, refund_difference="treasury_offset")
    assert run(wrong, given, offset).totals.still_open == -200
    # The IRS already took the 200 off: four amounts, nothing open.
    after = IrsAdjusted(total_tax=6415, total_payments=6800)
    fixed = run(wrong, given, FilingHistory(refund_received=385, irs_changed=True, irs_adjusted=after)).totals
    assert (fixed.as_filed.overpaid, fixed.irs_adjusted.overpaid, fixed.recomputed.overpaid) == (585, 385, 385)
    assert (fixed.difference, fixed.still_open) == (0, 0)
    # The outcome a paper prints is not enough: it can settle an earlier refund.
    half = run(wrong, given, FilingHistory(refund_received=385, irs_changed=True, irs_adjusted=IrsAdjusted(overpaid=385)))
    assert half.totals.difference is None and "adjusted_figures_missing" in unable(half)


def notes(result):
    return [(n.code, n.params) for n in result.totals.notes]


def after_filing(amount, day=date(2026, 9, 1), interest=None):
    return TaxPayment(kind="after_filing", amount=amount, paid_on=day, interest=interest)


def one_form_left_out():
    """61,000 / 7,300 on the return, 38,500 / 4,100 left out. As filed: 45,250 taxable, tax 5,195, so 2,105 back. With both:
    99,500 - 15,750 = 83,750, row 83,750-83,800 at 83,775: 1,192.50 + 4,386 + 22% x 35,300 = 13,344.50 -> 13,345. Withheld
    11,400: 1,945 short, and the 2,105 have to go back: 4,050. That is the bill of the IRS notice CP2000, and line 20 of
    Form 1040-X: 11C 13,345 - (17: 11,400 - 18: 2,105)."""
    first = w2(b1="61000.00", b2="7300.00")
    given = facts(first, w2("w1", "Second Employer", b1="38500.00", b2="4100.00"))
    return filed(**as_computed(facts(first))), given


@pytest.mark.parametrize("changed_by", ["the IRS", "an amendment"])
@pytest.mark.parametrize("typed, explained", [
    (4050, [("bill_includes_refund", {"refund": 2105})]),   # as CP2000 and line 20 of Form 1040-X print it
    (1945, []), (None, []),                                 # tax less payments, or nothing typed
    (4210, [("bill_not_explained", {})]),                   # 160 more than that: in a letter it is interest and a penalty,
])                                                          # and Form 1040-X has none
def test_a_bill_that_takes_the_refund_back_is_settled_once_it_is_paid(changed_by, typed, explained):
    wrong, given = one_form_left_out()
    by_irs = changed_by == "the IRS"
    if by_irs and typed == 4210:
        explained = [("bill_includes_interest", {"amount": 160})]
    said = dict(irs_changed=by_irs, amended_before=not by_irs, refund_received=2105, irs_adjusted=IrsAdjusted(
        total_tax=13345, total_payments=11400, owed=typed))
    result = run(wrong, given, FilingHistory(**said, payments=[after_filing(4050)]))
    t = result.totals
    assert (t.as_filed.outcome.amount, t.irs_adjusted.outcome.kind, t.irs_adjusted.outcome.amount) == (2105, "owed", 1945)
    assert (t.difference, t.code, t.still_open) == (0, "no_difference", 0)
    assert notes(result) == [*explained, ("already_changed_by_irs" if by_irs else "already_amended", {})]
    assert "refund_difference_unexplained" not in unable(result)
    # Nothing is left for a Form 1040-X, whatever its columns are.
    draft = amendment_draft(result, wrong, FilingHistory(**said, payments=[after_filing(4050)]))
    assert ([u.code for u in draft.missing], draft.result) == (["already_changed"], None)
    # Not paid yet, or not said.
    assert run(wrong, given, FilingHistory(**said, payments=[])).totals.still_open == -4050
    unsaid = run(wrong, given, FilingHistory(**said))
    assert unsaid.totals.still_open is None and "payment_with_return_unknown" in unable(unsaid)


def test_a_change_that_left_something_out():
    # The IRS added the wages and not the 4,100 withheld: 13,345 - 7,300 + 2,105 = 8,150, paid. The 4,100 are open.
    wrong, given = one_form_left_out()
    columns = {**dict.fromkeys(["4a", "4b", "7", "10", "13", "14", "15"], 0), "1": 99500, "2": 15750, "6": 13345, "12": 7300}
    history = FilingHistory(irs_changed=True, amended_before=False, refund_received=2105, payments=[after_filing(8150)],
                            irs_adjusted=IrsAdjusted(total_tax=13345, total_payments=7300, owed=8150, columns=columns))
    result = run(wrong, given, history)
    assert (result.totals.difference, result.totals.still_open) == (4100, 4100)
    assert notes(result) == [("bill_includes_refund", {"refund": 2105})]
    # Line 18 is the refund that was sent: 11,400 + 8,150 - 2,105 - 13,345 = 4,100.
    draft = amendment_draft(result, wrong, history)
    assert (draft.missing, draft.result.original_overpayment, draft.result.refund) == ([], 2105, 4100)


# $92,300 and 12,780 withheld, typed as 12,870. 76,550 taxable, tax 11,761: 1,109 back as filed, 1,019 by the W-2.
def typing_mistake():
    given = facts(w2(b1="92300.00", b2="12780.00"))
    return filed(**as_computed(given, l25a=12870, l25d=12870, l33=12870, l34=1109, l35a=1109)), given


CHANGED = dict(irs_changed=True, amended_before=False, irs_adjusted=IrsAdjusted(total_tax=11761, total_payments=12780))


@pytest.mark.parametrize("history, difference, still_open, direction, told", [
    # The notice came first: the refund is the changed one.
    (dict(CHANGED, refund_received=1019), 0, 0, None, ["already_changed_by_irs"]),
    # The refund came as on the return, the bill of 90 later.
    (dict(CHANGED, refund_received=1109, payments=[after_filing(90)]), 0, 0, None, ["already_changed_by_irs"]),
    (dict(CHANGED, refund_received=1109, payments=[]), 0, -90, None, ["already_changed_by_irs"]),
    # Nothing has come, with and without a notice: the IRS still has the money, so no interest runs.
    (dict(CHANGED, refund_received=0, refund_difference="not_yet_issued"), 0, 1019, None,
     ["refund_not_arrived", "already_changed_by_irs"]),
    (dict(PLAIN, refund_received=0, refund_difference="not_yet_issued"), -90, 1019, "pay", ["refund_not_arrived"]),
    # Part of it went to another debt: it left the IRS all the same.
    (dict(PLAIN, refund_received=600, refund_difference="treasury_offset"), -90, -90, "pay", []),
])
def test_the_refund_that_was_really_sent(history, difference, still_open, direction, told):
    # The direction is that of an amendment, so without a difference there is none. A day for paying needs open tax.
    wrong, given = typing_mistake()
    result = run(wrong, given, FilingHistory(**history))
    assert (result.totals.difference, result.totals.still_open, result.totals.direction) == (difference, still_open, direction)
    assert ("interest_from" in [d.code for d in result.deadlines]) is (still_open < 0)
    assert [n.code for n in result.totals.notes] == told
    assert not {"refund_difference_unexplained", "refund_offset_unclear"} & unable(result)


# He has 68,000 / 6,800, she 20,000 / 1,000. Alone each: tax 6,415, so 385 back, and 20,000 - 15,750 = 4,250, row
# 4,250-4,300 at 4,275: 427.50 -> 428, so 572 back. Together 88,000 - 31,500 = 56,500, row 56,500-56,550 at 56,525:
# 2,385 + 12% x 32,675 = 6,306, 7,800 withheld: 1,494 back.
HE, SHE = common.w2("68000", "6800"), common.w2("20000", "1000", owner="spouse")


def together(*documents):
    return common.facts(*documents, status=common.JOINT, **common.NUMBERS, **common.EIC)


def apart(*documents):
    return common.facts(*documents, status=common.APART, **common.SEPARATE, **common.EIC)


@pytest.mark.parametrize("she_filed, difference, told, missing", [
    (False, 1109, [], []),                                  # 1,494 - 385: all of it is still to come to them
    (True, None, ["spouse_return_left_out"], ["spouse_return_left_out"]),   # 1,494 - 385 - 572 = 537, by a return not entered
    (None, None, [], ["spouse_return_unknown"]),
])
def test_a_couple_beside_the_return_of_one_of_them(she_filed, difference, told, missing):
    his, given = filed("mfs", **as_computed(apart(HE))), together(HE, SHE)
    history = FilingHistory(**PLAIN, refund_received=385, spouse_filed=she_filed)
    result = run(his, given, history)
    t = result.totals
    assert (t.as_filed.overpaid, t.recomputed.overpaid, [n.code for n in t.notes]) == (385, 1494, told)
    assert (t.difference, t.still_open, t.code, t.direction) == (difference, difference, *(
        ("in_your_favour", "claim") if difference else (None, None)))
    assert bool(t.connection) is bool(difference) and ("spouse_return_unknown" in unable(result)) is (she_filed is None)
    draft = amendment_draft(result, his, history)
    assert [m.code for m in draft.missing] == missing and (draft.result is None) is bool(missing)
    if not missing:
        assert draft.result.refund == 1109
    # What her Form W-2 brings to a line is no rounding, and no paper that he left out.
    assert why(result)["1a"] == why(result)["25a"] == ["filing_status_differs"]


def test_an_amendment_to_the_joint_return_that_was_already_made():
    history = FilingHistory(amended_before=True, irs_changed=False, refund_received=1494, spouse_filed=True,
                            irs_adjusted=IrsAdjusted(total_tax=6306, total_payments=7800))
    t = run(filed("mfs", **as_computed(apart(HE))), together(HE, SHE), history).totals
    assert (t.difference, t.still_open, [n.code for n in t.notes]) == (0, None, ["already_amended", "spouse_return_left_out"])


@pytest.mark.parametrize("couple, refund, difference", [
    # Only he earned: 68,000 - 31,500 = 36,500, row 36,500-36,550 at 36,525: 2,385 + 12% x 12,675 = 3,906, so 2,894 back.
    ((HE,), 2894, -2509),
    # Both did. By his figures alone 1,109 would seem to be missing, and with hers it is 1,494 - 385 - 572 = 537.
    ((HE, SHE), 1494, None),
])
def test_one_of_a_couple_beside_their_joint_return(couple, refund, difference):
    joint, given = filed("mfj", **as_computed(together(*couple))), apart(HE)
    result = run(joint, given, FilingHistory(**PLAIN, filed_on=date(2026, 4, 10), refund_received=refund))
    t = result.totals
    assert (t.as_filed.overpaid, t.recomputed.overpaid, t.difference) == (refund, 385, difference)
    assert t.code == (difference and "in_the_irs_favour")
    # A comparison is no bill: no amount is open, and no interest runs.
    assert (t.still_open, t.connection, t.direction, [n.code for n in t.notes]) == (None, [], None, ["separate_beside_joint"])
    assert "interest_from" not in [d.code for d in result.deadlines]


def test_the_papers_of_a_spouse_who_was_not_on_the_return():
    own, hers = (common.form("1099-INT", owner=o, b1=a) for o, a in (("taxpayer", "100"), ("spouse", "500")))
    more = {"interest_adjustments": False}
    his = as_computed(apart(HE))
    found = run(filed("mfs", **his), together(HE, hers).model_copy(update={"answers": {
        **together(HE).answers, **{f"taxpayer.{k}": v for k, v in more.items()}}}), FilingHistory(**PLAIN))
    assert why(found)["2b"] == ["filing_status_differs"]        # nothing of his is missing
    both = together(HE, own, hers)
    found = run(filed("mfs", **his), both.model_copy(update={"answers": {
        **both.answers, **{f"taxpayer.{k}": v for k, v in more.items()}}}), FilingHistory(**PLAIN))
    line = next(d for d in found.line_diffs if d.line == "2b")
    assert [(r.code, r.params.get("documents")) for r in line.reasons] == [("documents_differ", ["d1"]), ("filing_status_differs", None)]


def test_a_refund_nobody_can_explain():
    wrong, given = typing_mistake()
    result = run(wrong, given, FilingHistory(**CHANGED, refund_received=700))
    assert result.totals.still_open is None and "refund_difference_unexplained" in unable(result)
    # Another debt took part of a refund: of the 1,109 on the return, or of the 1,019 after the change?
    result = run(wrong, given, FilingHistory(**CHANGED, refund_received=700, refund_difference="treasury_offset"))
    assert result.totals.still_open is None and "refund_offset_unclear" in unable(result)
    assert "refund_difference_unexplained" not in unable(result)


def test_what_the_return_used_of_its_overpayment_itself():
    # 385 over: 100 applied to 2026 on line 36 and a penalty of 20 on line 38, so 265 came. Nothing differs, nothing is open.
    given = facts()
    result = run(filed(**as_computed(given, l35a=265, l36=100, l38=20)), given, FilingHistory(**PLAIN, refund_received=265))
    assert (result.totals.difference, result.totals.still_open) == (0, 0)
    assert not {"refund_difference_unexplained", "payment_with_return_unknown"} & unable(result)


@pytest.mark.parametrize("filed_on, payments, today, told", [
    (date(2026, 4, 10), [], date(2029, 4, 1), []),                              # until April 17, 2029
    (date(2026, 4, 10), [], date(2029, 6, 1), [("claim_time_passed", {})]),
    # Four months late: the 215 paid with the return can come back until August 20, 2029, the tax withheld no longer.
    (date(2026, 8, 20), [TaxPayment(kind="with_return", amount=215, paid_on=date(2026, 8, 20))], date(2029, 6, 1),
     [("claim_limited", {"limit": 215})]),
    # Two years from a later payment, after the three years are over: 300 of the 385 + 300. The interest in a payment is not
    # tax that a claim here brings back.
    (date(2026, 4, 10), [after_filing(300, date(2028, 5, 2), 0)], date(2029, 6, 1), [("claim_limited", {"limit": 300})]),
    (date(2026, 4, 10), [after_filing(340, date(2028, 5, 2), 40)], date(2029, 6, 1), [("claim_limited", {"limit": 300})]),
    (date(2026, 4, 10), [after_filing(900, date(2028, 5, 2), 0)], date(2029, 6, 1), [("claim_limited", {"limit": 900})]),
    (None, [], date(2029, 6, 1), []),                                           # not known, and said so
])
def test_a_claim_that_comes_too_late(filed_on, payments, today, told):
    given = facts()
    lines = as_computed(given, l25a=6200, l25d=6200, l33=6200, l34=0, l35a=0, l37=215)
    result = run(filed(**lines), given, FilingHistory(**PLAIN, filed_on=filed_on, extended=False, payments=payments), today)
    assert result.totals.difference == 600 and notes(result) == told


@pytest.mark.parametrize("day", [date(2062, 4, 10), date(9999, 12, 31), date(2025, 6, 1), date(2026, 12, 23)])
def test_an_impossible_payment_date_gives_no_deadline(day):
    given = facts()
    history = FilingHistory(**PLAIN, filed_on=date(2026, 4, 10), payments=[after_filing(600, day)])
    result = run(filed(**as_computed(given, **WRONG_WITHHOLDING)), given, history)
    assert not [d for d in result.deadlines if d.code == "refund_claim_payment"]
    assert ("payment_date_impossible", {"paid_on": day.isoformat()}) in [(u.code, u.params) for u in result.unable]


def test_further_copies_of_a_form_are_not_matched_up(monkeypatch):
    given = facts()
    done = compute_return(given)
    monkeypatch.setattr(module, "compute_return", lambda f: done.model_copy(update={"forms": {**done.forms, "f8949_2": {}}}))
    result = run(filed(**as_computed(given)), given)
    assert ("several_copies", {"form": "f8949"}) in [(u.code, u.params) for u in result.unable]


def test_no_figure_when_the_calculator_refuses():
    given = facts(other_items=["rental"])
    result = run(filed(**as_computed(facts(), **WRONG_WITHHOLDING)), given)
    assert result.computed is None and result.totals.recomputed is None and result.totals.difference is None
    assert result.problems and check(result, "withheld_w2").code == "return_lower"
    # Nothing that could be entered would bring a draft.
    assert [m.code for m in amendment_draft(result, filed()).missing] == ["return_not_covered"]


# ── an amendment ─────────────────────────────────────────────────────────────
def test_a_draft_on_form_1040x():
    given = facts()
    wrong = filed(**as_computed(given, **WRONG_WITHHOLDING))
    history = FilingHistory(**PLAIN, payments=[TaxPayment(kind="with_return", amount=215, paid_on=date(2026, 4, 10))])
    draft = amendment_draft(run(wrong, given, history), wrong, history)
    assert (draft.op, draft.form, draft.switch, draft.missing) == ("form_1040x", "1040", False, [])
    # Line 12: 6,200 -> 6,800; line 16: 215; 6,800 + 215 - 6,415 = 600.
    assert (draft.result.lines["12.original"], draft.result.lines["12"], draft.result.refund) == (6200, 6800, 600)


def test_a_draft_says_what_is_missing():
    given = facts()
    wrong = filed(**as_computed(given, **WRONG_WITHHOLDING))
    assert {u.code for u in amendment_draft(run(wrong, given), wrong).missing} == {
        "amended_before_unknown", "irs_change_unknown", "payment_with_return_unknown"}
    history = FilingHistory(**PLAIN, payments=[])
    typed = filed(whole=False, l1a=68000, l24=6415, l33=6200, l37=215)
    missing = amendment_draft(run(typed, given, history), typed, history).missing
    assert {u.code for u in missing} == {"line_not_given"} and {"form": "f1040", "line": "16"} in [u.params for u in missing]
    same = filed(**as_computed(given))
    history = FilingHistory(**PLAIN, refund_received=385)
    assert [u.code for u in amendment_draft(run(same, given, history), same, history).missing] == ["nothing_to_correct"]
    broken = filed(**as_computed(given, l15=52000))
    assert "original_arithmetic" in {u.code for u in amendment_draft(run(broken, given, history), broken, history).missing}
    refused = run(same, facts(blind=None))
    assert [u.code for u in amendment_draft(refused, same).missing] == ["not_recomputed"]


def test_no_draft_after_a_first_year_choice():
    # form_1040x takes no dual-status return, whether the days or the choice made it one.
    given = first_year_choice()
    wrong = filed(**as_computed(first_year_choice("59000")))
    history = FilingHistory(**PLAIN, payments=[])
    found = run(wrong, given, history)
    assert found.line_diffs
    draft = amendment_draft(found, wrong, history)
    assert [u.code for u in draft.missing] == ["dual_status_not_covered"] and draft.result is None


def nonresident_result():
    """A computed Form 1040-NR until its scope exists: 40,000 of wages, 1,500 of state tax, 4,300 withheld."""
    # 40,000 - 1,500 = 38,500; row 38,500-38,550 at 38,525: 1,192.50 + 12% x 26,600 = 4,384.50 -> 4,385. 85 owed.
    s = Sheet(2025)
    for line, amount in (("1a", 40000), ("12", 1500), ("16", 4385), ("25a", 4300)):
        s.put("f1040nr", line, amount, "document", "sum_boxes")
        for after in {"1a": ("1z", "9", "11a", "11b"), "12": ("14", "15"), "16": ("18", "22", "24"),
                      "25a": ("25d", "33", "37")}[line]:
            s.derive("f1040nr", after)
    s.finish()
    return ComputedReturn(year=2025, form="1040-NR", filing_status="single", scope_id="test", forms=s.forms,
                          outcome=Outcome(kind="owed", amount=85))


def test_every_line_a_draft_starts_from_can_be_typed():
    # A line that is asked for and has no box to type it in would leave no way to a draft.
    for form, lines in {**module._X_LINES, "sched_3": module._S3_LINES}.items():
        assert set(lines) <= {key.line for key in KEY_LINES[form]}, form


def test_a_switch_of_form(monkeypatch):
    monkeypatch.setattr(module, "compute_return", lambda f: nonresident_result())
    result = {"target_year": 2025, "definitive": True, "return_form": "1040-NR"}
    given = facts(w2(b1="40000", b2="4300")).model_copy(
        update={"form": "1040-NR", "residency": Residency(status="nonresident", result=result)})
    # As filed on Form 1040: 40,000 - 15,750 = 24,250; tax 2,675 (row 24,250-24,300); 4,300 - 2,675 = 1,625 back.
    wrong = filed(l1a=40000, l1z=40000, l9=40000, l11a=40000, l11b=40000, l12e=15750, l14=15750, l15=24250, l16=2675,
                  l18=2675, l22=2675, l24=2675, l25a=4300, l25d=4300, l33=4300, l34=1625, l35a=1625)
    history = FilingHistory(**PLAIN, refund_received=1625)
    found = checkup(wrong, given, history, today=TODAY)
    assert found.form_check.code == "other_form" and found.line_diffs == [] and "other_form_not_compared" in unable(found)
    assert (found.totals.difference, found.totals.still_open) == (-1710, -1710)  # 1,625 back and 85 owed
    draft = amendment_draft(found, wrong, history)
    assert (draft.op, draft.form, draft.switch, draft.missing, draft.result.bottom_line) == ("amend_1040nr", "1040-NR", True, [], -1710)
    rows = {r["role"]: (r["original"], r["corrected"]) for r in draft.result.review_only["comparison"]}
    assert rows["deductions"] == (15750, 1500)  # the standard deduction that a nonresident does not get


def test_a_switch_back_to_form_1040_names_that_form():
    # The gate person filed Form 1040-NR: 68,000 less 2,000 of state tax is 66,000; row 66,000-66,050 at 66,025:
    # 5,578.50 + 22% x 17,550 = 9,439.50 -> 9,440. 6,800 were withheld, so 2,640 were owed, and paid.
    # On Form 1040 the tax is 6,415: 6,800 + 2,640 - 6,415 = 3,025 back.
    given = facts().model_copy(update={"residency": Residency(
        status="resident", result={"target_year": 2025, "definitive": True, "return_form": "1040"})})
    wrong = filed(form="1040-NR", l1a=68000, l1z=68000, l9=68000, l11a=68000, l11b=68000, l12=2000, l14=2000, l15=66000,
                  l16=9440, l18=9440, l22=9440, l24=9440, l25a=6800, l25d=6800, l33=6800, l37=2640)
    history = FilingHistory(**PLAIN, payments=[TaxPayment(kind="with_return", amount=2640, paid_on=date(2026, 4, 10))])
    draft = amendment_draft(run(wrong, given, history), wrong, history)
    assert (draft.op, draft.form, draft.switch, draft.missing, draft.result.bottom_line) == ("amend_1040nr", "1040", True, [], 3025)
    assert draft.result.printable_corrected.form == "1040" and "Form 1040 attached" in draft.result.explanation_points[0]
    # The residency tool has nothing to work out for a citizen, or for a green card held all year. The figures are the same,
    # and no citizen signs that they were a resident alien.
    for citizen, who in ((True, "I was a U.S. citizen or resident for all of 2025."), (False, "I was a resident alien for all of 2025.")):
        given = facts().model_copy(update={"residency": Residency(status="resident", citizen=citizen)})
        draft = amendment_draft(run(wrong, given, history), wrong, history)
        assert (draft.missing, draft.result.bottom_line) == ([], 3025)
        assert draft.explanation[0] == f"Form 1040 attached, in place of the original Form 1040-NR: {who}"


# ── from a workspace ─────────────────────────────────────────────────────────
def test_a_workspace_that_cannot_be_computed_is_still_checked(tmp_path):
    def a(value):
        return {"value": value, "provenance": {"kind": "user_stated"}}

    ws = Workspace.open(tmp_path, 2025)
    assert run(filed(l1a=1), checkup_facts(ws, today=TODAY)).form_check.code == "residency_not_settled"
    ws = Workspace.open(tmp_path / "b", 2025)
    ws.save_answers(expected_revision=None, profile={
        "identity": {"us_person": a(False), "citizenship_country": a("Brazil")},
        "immigration": {"first_us_entry": a("2023-08-10"), "visa_timeline": [
            {"status": "F-1", "sub_status": "student", "start": "2023-08-10", "end": None,
             "provenance": {"kind": "user_stated"}}]}},
        interview={"us_status": {"taxpayer": "neither"},
                   "presence": {"taxpayer": {"trips": [], "no_trips": True, "day_counts": {}}}})
    doc = create_document(ws, kind="W-2", payer="Example Systems", boxes=dict(W2_FICA.boxes))
    given = checkup_facts(ws, today=TODAY)
    assert given.facts is None and given.residency.status == "nonresident"
    result = run(filed(l1a=50000, l25a=4000), given)
    assert result.form_check.code == "other_form" and result.fica.amount == Decimal("3825.00")
    assert [(c.check, c.code) for c in result.document_checks] == [("wages", "matches"), ("withheld_w2", "matches")]
    assert result.fica.findings[0].document_id == doc.id and result.computed is None and result.problems


def test_a_year_that_is_only_an_estimate_is_not_compared(tmp_path):
    """The calculator works 2026 too, on forms that are drafts in part. A filed return is not judged by it."""
    for given in (checkup_facts(Workspace.open(tmp_path, 2026), today=TODAY), facts().model_copy(update={"year": 2026})):
        result = run(filed(l1a=68000), given)
        assert [(p.code, p.params) for p in result.problems] == [("year_not_covered", {"year": 2026})]
        assert unable(result) == {"year_differs", "not_recomputed"}
        assert (result.computed, result.line_diffs, result.deadlines, result.totals.difference) == (None, [], [], None)


# ── the codes ────────────────────────────────────────────────────────────────
def test_every_code_is_declared_and_used():
    source = open(module.__file__).read()
    body = source[source.index("# ── the sources"):] + open(residence.__file__).read()  # CHOICE_CLOSED
    for name in (n for n in module.__all__ if n.isupper() and n not in ("FICA_ROUTE", "FICA_REPAID")):
        for code in getattr(module, name):
            assert f'"{code}"' in body, f"{name}: {code} is never said"


def test_only_declared_codes_come_out(monkeypatch):
    seen = run(filed(**as_computed(facts(), l9=1, l16=2, l36=5)), facts(), FilingHistory(filed_on=date(2026, 9, 1)))
    assert unable(seen) <= module.UNABLE_CODES and {d.code for d in seen.deadlines} <= module.DEADLINE_CODES
    assert seen.totals.code is None or seen.totals.code in module.TOTAL_CODES
    assert seen.model_validate_json(seen.model_dump_json()) == seen.model_copy(update={"facts": None})


def test_the_facts_behind_the_new_figures_come_along_and_are_in_no_dump():
    given = facts()
    found = run(filed(l1a=68000), given)
    assert found.facts == given and "facts" not in found.model_dump() and "1995" not in found.model_dump_json() + repr(found)
    assert run(filed(l1a=1), CheckupFacts(year=2025, residency=Residency(status="resident"))).facts is None
    # A choice that the return that was sent did not make: its forms are put together from what the figures say.
    who = split.person("Brazil", [{"status": "H-1B", "start": "2025-08-01", "end": None}], (0, 0, 153), (("2025-08-01", "2025-12-31"),),
                       following_year_days=300, prior_year_resident=False)
    chosen = split.facts(split.w2(b1="60000", b2="6000"), who=who, first_year_choice="make", first_year_choice_last_year=False,
                         **{**split.ORDINARY, **split.part(wages=0, withholding=0)})
    assert run(filed(l1a=60000), chosen, FilingHistory(filed_on=date(2026, 7, 1))).facts == chosen
    late = run(filed("single", "1040-NR", l1a=60000), chosen, FilingHistory(filed_on=date(2026, 3, 20)))
    assert late.computed is None or late.facts != chosen and compute_return(late.facts).forms.keys() == late.computed.forms.keys()
    assert late.computed is not None and late.computed.form == "1040-NR"
