"""A filed return against the facts. Every expected figure is worked by hand beside it. All data is invented."""
from datetime import date
from decimal import Decimal

import pytest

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
from taxfill_core.compute import engine
from taxfill_core.compute.models import ComputedReturn, Outcome, Problem, Ref
from taxfill_core.compute.sheet import Sheet
from taxfill_core.compute_return import FactDocument, Residency, ReturnFacts, compute_return
from taxfill_core.entered_documents import create_document
from taxfill_core.read_return import READABLE_FORMS, FiledReturn, combine, filed_from_entries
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
    assert (t.difference, t.code, t.paid, t.still_open) == (600, "in_your_favour", 215, 600)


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


def test_a_printed_limit_is_not_a_calculation(monkeypatch):
    # Schedule A line 5e is "the smaller of line 5d or $40,000": a limit in the form pack, a step in the computed return.
    given, done = facts(), compute_return(facts())
    s = Sheet(2025)
    s.put("sched_a", "5a", 9000, "answer", "entered", [Ref(question="taxpayer.itemized_amounts")])
    s.put("sched_a", "5d", 9000, "calculation", "add", [Ref(form="sched_a", line="5a")])
    s.put("sched_a", "5e", 9000, "calculation", "smaller_of", [Ref(form="sched_a", line="5d")])
    monkeypatch.setattr(module, "compute_return", lambda f: done.model_copy(update={"forms": {**done.forms, **s.forms}}))
    found = run(filed(schedules={"sched_a": {"5a": 9000, "5d": 9000, "5e": 9500}}, **as_computed_lines(done)), given)
    assert why(found)["sched_a.5e"] == ["amount_differs"]
    assert ("5e", 9500, 9000) in [(a.line, a.as_filed, a.expected) for a in found.arithmetic]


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
    assert [(r.code, r.params) for r in line.reasons] == [("schedule_not_on_return", {"form": "sched_3", "lines": ["11"]})]
    assert why(result)["34"] == why(result)["37"] == [("follows", ["31"])] and result.arithmetic == []
    assert why(run(filed(schedules={"sched_3": {}}, **{**lines, "l31": 0}), given))["sched_3.11"] == ["credit_not_claimed"]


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
    given = facts()
    result = run(filed(**as_computed(given, l36=85, l35a=300)), given)
    assert why(result) == {"35a": [("follows", ["36"])], "36": ["persons_choice"]} and result.totals.difference == 0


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
        w2(kind="1042-S", id_="s", b1="06", b2="50", b7a="7"),
        w2(kind="1042-S", id_="t", b1="19", b2="5000", b3a="04"), w2(kind="1098-T", id_="x"),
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
        w2(b1="40000", b2="4000"), w2(kind="1042-S", id_="t", b1="19", b2="5000", b3a="4", b7a="0"),
        w2(kind="1042-S", id_="d", b1="06", b2="300", b7a="30"), w2(kind="1099-INT", id_="i", b1="80")])
    lines = dict(form="1040-NR", l1a=40000, l1k=5000, l25a=4000, l25g=30, l23a=30)
    result = run(filed(schedules={"sched_nec": {"1a.a": 300, "13a": 300, "14a": 30, "15": 30}}, **lines), given)
    assert {c.check: c.code for c in result.document_checks} == dict.fromkeys(
        ("wages", "dividends", "withheld_w2", "withheld_other"), "matches")
    assert "nonresident_interest_not_compared" in unable(result)
    assert check(run(filed(**lines), given), "dividends").code == "line_not_read"  # Schedule NEC was not given
    assert check(run(filed(**{**lines, "l23a": 0}), given), "dividends").code == "return_lower"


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
    # Pub. 519 (2025) p. 10: the choice makes the nonresident year a dual-status one that ends on Form 1040.
    away = Residency(status="nonresident")
    given = CheckupFacts(year=2025, residency=away, facts=facts(first_year_choice="make").model_copy(update={"residency": away}))
    for form, code in (("1040", "dual_status_statement"), ("1040-NR", "other_form")):
        found = module._form_check(filed(form=form, l1a=100), given)
        assert (found.code, found.expected, found.residency, found.conditions) == (code, "1040", "dual_status", [])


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
    joint = run(filed(status="mfj", l1a=100), CheckupFacts(year=2025, residency=Residency(status="nonresident")))
    assert joint.form_check.conditions == ["joint_election_not_recorded"]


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
    assert repaid.fica.amount == Decimal("3000.00")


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
    assert only.params == {"exempt_until": "2025-09-30"} and only.exempt[0].end == date(2025, 9, 30)
    part = FilingHistory(fica_parts={"w0": FicaPart(social_security=Decimal("2300"), medicare=Decimal("540"))})
    assert fica("nonresident", [OPT, H1B], history=part).fica.amount == Decimal("2840")
    over = FilingHistory(fica_parts={"w0": FicaPart(social_security=Decimal("3200"), medicare=Decimal("540"))})
    assert fica("nonresident", [OPT, H1B], history=over).fica.findings[0].code == "split_over_boxes"
    # The job ended before the change: the whole of it is exempt.
    assert fica("nonresident", [OPT, H1B], jobs=[(JAN1, date(2025, 8, 31))]).fica.amount == Decimal("3825.00")


def test_a_dual_status_year_and_a_dependant():
    found = fica("dual_status", [("J-1", date(2023, 1, 5), None)], starting=date(2025, 7, 1)).fica.findings[0]
    assert found.code == "split_needed" and found.params == {"exempt_until": "2025-06-30"}
    assert fica("nonresident", [("F-2", date(2023, 1, 5), None)]).fica.findings == []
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
    found, result = dates(FilingHistory(filed_on=date(2026, 3, 1)))
    assert found == {"return_due": date(2026, 4, 15), "extended_due": date(2026, 10, 15), "refund_claim": date(2029, 4, 17)}
    assert not next(d for d in result.deadlines if d.code == "refund_claim").passed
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


def test_a_payment_opens_its_own_two_years():
    paid = [TaxPayment(kind="with_return", amount=300, paid_on=date(2026, 4, 15)),
            TaxPayment(kind="after_filing", amount=200, paid_on=date(2028, 6, 1))]
    result = run(filed(l1a=100), CheckupFacts(year=2025), FilingHistory(filed_on=date(2026, 4, 1), payments=paid),
                 today=date(2029, 5, 1))
    late = [d for d in result.deadlines if d.code == "refund_claim_payment"]
    assert [(d.date, d.amount_limit, d.passed) for d in late] == [(date(2030, 6, 3), 200, False)]  # June 1, 2030: Saturday
    assert next(d for d in result.deadlines if d.code == "refund_claim").passed


def test_a_nonresident_without_wages_is_due_in_june():
    found, _ = dates(FilingHistory(filed_on=date(2026, 5, 1)), form="1040-NR", l24=30)
    assert (found["return_due"], found["extended_due"], found["refund_claim"]) == (
        date(2026, 6, 15), date(2026, 12, 15), date(2029, 6, 15))


# ── the amounts ──────────────────────────────────────────────────────────────
def test_what_is_still_open():
    given = facts()
    wrong = filed(**as_computed(given, l25a=7000, l25d=7000, l33=7000, l34=585, l35a=585))  # 200 too much back
    assert run(wrong, given).totals.still_open is None
    assert "refund_received_unknown" in unable(run(wrong, given))
    t = run(wrong, given, FilingHistory(**PLAIN, refund_received=585)).totals
    assert (t.difference, t.code, t.still_open) == (-200, "in_the_irs_favour", -200)
    assert "refund_difference_unexplained" in unable(run(wrong, given, FilingHistory(refund_received=385)))
    assert "later_changes_unknown" in unable(run(wrong, given, FilingHistory(refund_received=585)))
    again = run(wrong, given, FilingHistory(amended_before=True, irs_changed=False, refund_received=585))
    assert again.totals.difference is None and "adjusted_figures_missing" in unable(again)
    offset = FilingHistory(**PLAIN, refund_received=0, refund_difference="treasury_offset")
    assert run(wrong, given, offset).totals.still_open == -200
    # The IRS already took the 200 off: four amounts, nothing open.
    fixed = run(wrong, given, FilingHistory(refund_received=385, irs_changed=True, irs_adjusted=IrsAdjusted(overpaid=385))).totals
    assert (fixed.as_filed.overpaid, fixed.irs_adjusted.overpaid, fixed.recomputed.overpaid) == (585, 385, 385)
    assert (fixed.difference, fixed.still_open) == (0, 0)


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


# ── an amendment ─────────────────────────────────────────────────────────────
def test_a_draft_on_form_1040x():
    given = facts()
    wrong = filed(**as_computed(given, **WRONG_WITHHOLDING))
    history = FilingHistory(**PLAIN, payments=[TaxPayment(kind="with_return", amount=215, paid_on=date(2026, 4, 10))])
    draft = amendment_draft(run(wrong, given, history), wrong, history)
    assert (draft.op, draft.switch, draft.missing) == ("form_1040x", False, [])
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
    assert (draft.op, draft.switch, draft.missing, draft.result.bottom_line) == ("amend_1040nr", True, [], -1710)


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


# ── the codes ────────────────────────────────────────────────────────────────
def test_every_code_is_declared_and_used():
    source = open(module.__file__).read()
    body = source[source.index("# ── the sources"):]
    for name in (n for n in module.__all__ if n.isupper() and n != "FICA_ROUTE"):
        for code in getattr(module, name):
            assert f'"{code}"' in body, f"{name}: {code} is never said"


def test_only_declared_codes_come_out(monkeypatch):
    seen = run(filed(**as_computed(facts(), l9=1, l16=2, l36=5)), facts(), FilingHistory(filed_on=date(2026, 9, 1)))
    assert unable(seen) <= module.UNABLE_CODES and {d.code for d in seen.deadlines} <= module.DEADLINE_CODES
    assert seen.totals.code is None or seen.totals.code in module.TOTAL_CODES
    assert seen.model_validate_json(seen.model_dump_json()) == seen
