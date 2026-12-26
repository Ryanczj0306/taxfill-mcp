"""Form 1040-NR and the year with a change of status on the forms of 2026: what differs from 2025. Every expected figure is worked
by hand beside it from the 2026 forms, their (draft) instructions and the printed tables (Publication 1040 (2026)). The whole
returns e15 to e19b are in test_hand_cases_2026.py. All data is invented."""
from datetime import date
from decimal import Decimal

import pytest
from test_compute_dual_status import ORDINARY, PAID, dividends, interest, part, some
from test_compute_dual_status import facts as dual_facts_of_2025
from test_compute_facts import TOLD, a
from test_compute_nonresident import amounts, codes, left_open, noted, slip, w2
from test_compute_nonresident import facts as facts_of_2025
from test_compute_nonresident_income import dividends as fund

import hand_cases
from taxfill_core import calc, residency
from taxfill_core.compute import residence
from taxfill_core.compute.deductions import tentative_minimum_tax
from taxfill_core.compute.engine import block, law
from taxfill_core.compute_return import Dependent, Residency, compute_return
from taxfill_core.dual_status import dual_status_return, work_dual_status
from taxfill_core.knowledge import Citation
from taxfill_core.presence import counted_to
from taxfill_core.schedule_a import salt_limit
from taxfill_core.schemas.profile import Profile

WORK = "citizen_or_work_authorized"
STUDENT = [{"status": "F-1", "start": "2024-08-15", "end": None}]


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def person(country, periods=STUDENT, days=(139, 365, 365), stays=(("2024-08-15", "2026-12-31"),), **more):
    result = residency.classify(
        periods, dict(zip((2024, 2025, 2026), days)), 2026, first_us_entry=periods[0]["start"],
        stays=[tuple(map(date.fromisoformat, s)) for s in stays], **more)
    assert result.classification == "nonresident"
    return Residency(status="nonresident", country=country, result=result.model_dump(mode="json"),
                     statuses_in_year=[p["status"] for p in periods if (p["end"] or "2026") >= "2026"])


def facts(country, *documents, residency=None, **said):
    given = facts_of_2025(country, *documents, residency=residency or person(country), **{WORK: True, **said})
    return given.model_copy(update={"year": 2026})


def computed(given):
    done = compute_return(given)
    hand_cases.check_inputs(done)
    return done


def filled(done, form="f1040nr"):
    return {name: amount for name, amount in amounts(done, form).items() if amount}


# ── gifts of money: Schedule A or line 12b ───────────────────────────────────
def gave(dollars, not_public="0", **said):
    return {"itemizable_items": "gifts", "itemized_amounts": {"charity": Decimal(dollars)}, "charity_not_cash": Decimal(0),
            **({} if not_public is None else {"charity_not_public": Decimal(not_public)}), **said}


def test_gifts_on_schedule_a_whole_form():
    # The floor is 0.5% x 40,000 = 200. Schedule A: 300 + (900 - 200) = 1,000, more than the 900 of line 12b. 39,000 taxable:
    # Tax Table row 39,000-39,050, single: 4,435. Withheld 4,500: 65 back.
    done = computed(facts("Brazil", w2(b1="40000", b2="4500", b17="300"), **gave("900")))
    assert amounts(done, "sched_a_nr") == {"1a": 300, "1b": 300, "2": 900, "4": 700, "6": 700, "9": 1000}
    assert amounts(done) == {
        "1a": 40000, "1z": 40000, "9": 40000, "11a": 40000, "11b": 40000, "12a": 1000, "14": 1000, "15": 39000, "16": 4435,
        "18": 4435, "22": 4435, "24a": 4435, "24c": 4435, "25a": 4500, "25d": 4500, "33": 4500, "34": 65, "35a": 65}
    assert done.boxes["sched_a_nr"] == ["9.not_limited"] and "gifts_without_itemizing" not in noted(done)
    line_4 = done.forms["sched_a_nr"]["4"].source
    assert line_4.op == "gifts_floor" and {(r.form, r.line) for r in line_4.inputs} == {("sched_a_nr", "2"), ("f1040nr", "11b")}


@pytest.mark.parametrize(("state", "gifts", "not_public", "line_12a", "line_12b", "said"), [
    ("100", "900", "0", 0, 900, True),       # 100 + 700 = 800 is less than 900
    (None, "1500", "0", 1300, 0, False),     # line 12b stops at 1,000
    (None, "1150", "0", 0, 1000, True),      # 950 is less than 1,000
    (None, "1200", "0", 0, 1000, True),      # 1,000 either way: the shorter return
    (None, "500", "0", 0, 500, False),       # 300 is less than 500, and nothing is left out
    (None, "200", "0", 0, 200, False),       # Schedule A comes to 0
    ("100", "900", "900", 800, 0, False),    # all of it to a donor-advised fund
    ("100", "900", "150", 800, 0, False),    # 750 on line 12b
    ("100", "900", "50", 0, 850, True),
])
def test_the_way_that_deducts_more(state, gifts, not_public, line_12a, line_12b, said):
    done = computed(facts("Brazil", w2(b1="40000", b2="4500", **({"b17": state} if state else {})), **gave(gifts, not_public)))
    assert (done.forms["f1040nr"].get("12a") is not None, done.forms["f1040nr"].get("12b") is not None) == (
        bool(line_12a), bool(line_12b))
    assert some(done, "f1040nr", "14", "15") == (line_12a + line_12b, 40000 - line_12a - line_12b)
    assert ("sched_a_nr" in done.forms, "sched_a_nr" in done.boxes) == (bool(line_12a),) * 2
    assert ("gifts_without_itemizing" in noted(done)) is said


def test_where_the_gifts_went_is_asked_only_when_line_12b_would_win():
    paid = {"b1": "40000", "b2": "4500"}
    assert codes(facts("Brazil", w2(**paid, b17="100"), **gave("900", None))) == {"charity_not_public"}
    # Schedule A: 2,000 + 700. No part of 900 on line 12b beats that.
    assert amounts(computed(facts("Brazil", w2(**paid, b17="2000"), **gave("900", None))))["12a"] == 2700
    assert codes(facts("Brazil", w2(**paid), **gave("900", "901"))) == {"facts_contradict"}


def test_a_separate_return_has_the_same_1000():
    done = computed(facts("Brazil", w2(b1="40000", b2="4500"), status="married_filing_separately", **gave("1150")))
    assert some(done, "f1040nr", "12b", "15", "16") == (1000, 39000, 4435)


def test_a_student_from_india_deducts_gifts_beside_the_standard_deduction():
    # 30,000 - 16,100 - 500 = 13,400: row 13,400-13,450, single: 1,363. Schedule A would be 900 + 350.
    done = computed(facts("India", w2(b1="30000", b2="2000", b17="900"), treaty_standard_deduction="claim", blind=False,
                          claimed_as_dependent=False, **gave("500")))
    assert some(done, "f1040nr", "12a", "12b", "14", "15", "16", "34") == (16100, 500, 16600, 13400, 1363, 637)
    assert "sched_a_nr" not in done.forms and "gifts_without_itemizing" in noted(done)


# ── the 37% bracket ──────────────────────────────────────────────────────────
NO_FICA = {"b4": "0", "b5": "0", "b6": "0"}  # a student's pay


def test_the_cut_in_the_37_percent_bracket():
    # Over 640,600 the total loses 5.4% of the smaller of the 8,000 and the 59,400 over it: 432. 700,000 - 7,568 = 692,432.
    # 192,979.25 on 640,600 + 37% x 51,832 = 19,177.84: 212,157.09. The state tax limit is down to 10,000 there.
    done = computed(facts("Brazil", w2(b1="700000", b2="200000", b17="8000", **NO_FICA)))
    assert amounts(done, "sched_a_nr") == {"1a": 8000, "1b": 8000, "9": 7568}
    assert some(done, "f1040nr", "12a", "15", "16", "37") == (7568, 692432, 212157, 12157)
    assert done.boxes["sched_a_nr"] == ["9.may_be_limited"]
    total = done.forms["sched_a_nr"]["9"].source
    assert total.op == "itemized_deductions" and [r.line for r in total.inputs] == ["1b", "11b"]


def test_above_the_forms_own_question_but_below_the_bracket():
    # The box asks everybody about 384,350; for a single person the bracket starts at 640,600, so nothing is cut.
    # 400,000 - 20,000 = 380,000: 58,448 on 256,225 + 35% x 123,775 = 43,321.25: 101,769.25.
    done = computed(facts("Brazil", w2(b1="400000", b2="101769", b17="20000", **NO_FICA)))
    assert done.boxes["sched_a_nr"] == ["9.may_be_limited"] and done.outcome.kind == "even"
    assert (amounts(done, "sched_a_nr")["9"], amounts(done)["16"]) == (20000, 101769)
    # On a separate return it starts there. State tax counts up to 5,000 with this income: less 5.4% of it, 270.
    done = computed(facts("Brazil", w2(b1="400000", b2="110000", b17="5000", **NO_FICA), status="married_filing_separately"))
    assert (amounts(done, "sched_a_nr")["9"], amounts(done)["15"]) == (4730, 395270)


def test_alternative_minimum_tax_cannot_apply():
    # Form 6251 (2026): state tax is added back. State tax above its limit refuses, so that is the most of it, and the cut in
    # the 37% bracket, which only raises the regular tax, is left out here.
    rule, rates = law(2026).credits.alternative_minimum_tax, law(2026).tax.capital_gains_brackets
    for status in ("single", "married_filing_separately"):
        for wages in range(0, 1_500_000, 2500):
            most, *_ = salt_limit(law(2026).tax.salt_cap, wages, status)
            for state in (0, min(most, wages * 15 // 100)):  # no state withholds more than 15%
                regular = calc.tax_from_taxable_income(wages - state, status, 2026).tax
                assert regular >= tentative_minimum_tax(rule, rates, status, wages, 0, wages - state) - 1, (status, wages, state)


# ── page 1, Form 1042-S ──────────────────────────────────────────────────────
@pytest.mark.parametrize(("said", "box"), [(True, "yes"), (False, "no"), (None, None)])
def test_the_question_about_work_on_page_1(said, box):
    done = computed(facts("Brazil", w2(b1="40000", b2="4500"), **{WORK: said}))
    assert [b for b in done.boxes["f1040nr"] if b.startswith(WORK)] == ([f"{WORK}.{box}"] if box else [])
    assert left_open(done).get("work_authorization_not_answered") == (None if box else [f"taxpayer.{WORK}"])
    assert not any(b.startswith(WORK) for b in compute_return(facts_of_2025("Brazil", w2(b1="40000", b2="4500"))).boxes["f1040nr"])


CLAIM = {"treaty_investment_rates": "claim", "dividends_from_us_companies": True}


def test_code_04_beside_a_reduced_rate():
    # Until 2025 the code stood only where nothing was withheld. China, dividends at 10%: 1,000 x 10% = 100, all withheld.
    paid = {"b1": "06", "b2": "1000", "b7a": "100"}
    done = computed(facts("China", slip(**paid, b3a="04", b3b="10.00"), **CLAIM))
    assert amounts(done, "sched_nec") == {"1a.a": 1000, "13a": 1000, "14a": 100, "15": 100} and done.outcome.kind == "even"
    assert compute_return(facts("China", slip(**paid, b3a="", b3b="10.00"), **CLAIM)).forms.keys() == done.forms.keys()
    for rate, code in ((None, "document_box_missing"), ("see note", "box_not_readable")):
        assert codes(facts("China", slip(**paid, b3a="04", **({"b3b": rate} if rate else {})), **CLAIM)) == {code}
    # No treaty here frees dividends, so 04 at 0% is a payment with no rule, as in 2025.
    assert codes(facts("China", slip(**paid, b3a="04", b3b="0"), **CLAIM)) == {"income_code_not_covered"}
    assert codes(facts_of_2025("China", slip(**paid, b3a="04", b3b="10.00"), **CLAIM)) == {"income_code_not_covered"}


def test_interest_exempt_or_at_a_reduced_rate():
    free = computed(facts("Canada", slip(b1="1", b2="700", b3a="04", b3b="0.00"), **CLAIM))
    assert amounts(free)["1k"] == 700 and "sched_nec" not in free.forms
    # Korea's 12% on 1,000, and the bank interest of code 29 is not taxed at all.
    held = computed(facts("South Korea", slip(b1="01", b2="1000", b3a="4", b3b="12.00", b7a="120"),
                          slip("t", b1="29", b2="50", b3a="02", b3b="0"), **CLAIM))
    assert amounts(held, "sched_nec") == {"2c.d": 1000, "13d": 1000, "14d": 120, "15": 120} and "interest_not_taxed" in noted(held)


def test_the_new_facts_say_where_they_are_printed_and_what_is_a_draft():
    facts_ = block(2026, "nonresident_new_rules")
    for name, fact in facts_.items():
        cited = Citation.model_validate(fact.get("citation", fact))
        assert "2026" in cited.source and ("irs-dft/" in cited.url) == ("DRAFT" in cited.source), name


def test_the_forms_that_rest_on_a_draft_are_named():
    done = computed(facts("Brazil", w2(b1="40000", b2="4500", b17="1200"), fund(b1a="1000"), dividends_from_us_companies=True))
    assert [n.params for n in done.notes if n.code == "drafts_used"] == [{"forms": ["f1040nr", "sched_a_nr", "sched_nec"]}]
    # 38,800 taxable: 1,240 + 12% x 26,425 = 4,411. Line 23a: 30% of 1,000.
    assert some(done, "f1040nr", "16", "23a", "24a", "24c", "37") == (4411, 300, 4711, 4711, 211)


# ── a child on the Form 1040-NR of a resident of Canada or Mexico: case r15 ───
HOMES = {"Canada": "canada", "Mexico": "mexico", "South Korea": "korea", "India": "india"}


def commuter(country, home=None, **said):
    """A nurse who comes over the bridge to work: such days do not count. Her daughter is a U.S. citizen."""
    given = facts(country, w2(b1="15000", b2="1100", b3="15000", b4="930", b5="15000", b6="217.50", b17="500"),
                  residency=Residency(status="nonresident", country=country, statuses_in_year=["TN"]),
                  dependents=[Dependent(name="Zoe", relationship="child", born=date(2019, 8, 5), has_ssn=True, us_status=True,
                                        only_canada_or_mexico=False)],
                  claimed_as_dependent=False, ssn_valid_for_work=True, credits_disallowed_before=False,
                  home_country=home or HOMES.get(country, "other"), **said)
    return given.model_copy(update={"answers": {
        **given.answers, "dependent_1.can_be_claimed": True, "dependent_1.ssn_valid_for_work": True, "dependent_1.lived_with_you": True}})


@pytest.mark.parametrize("country", ["Canada", "Mexico"])
def test_a_child_on_this_return(country):
    """Every line of r15: 705 of the credit is left after the tax, and only somebody who qualifies is paid it."""
    # The case names Schedule A (Form 1040-NR) only in its facts.
    key = hand_cases.load("r15_nonresident_1040nr_additional_child_tax_credit")["expected"] | {
        "schedule_a_1040nr": {"1a": 500, "1b": 500, "9": 500}}
    assert codes(commuter(country)) == {"citizen_or_qualified_alien"}
    done = computed(commuter(country, citizen_or_qualified_alien=False))
    hand_cases.compare(done, key)
    assert [n.params for n in done.notes if n.code == "federal_public_benefit_not_paid"] == [{"amount": 705}]
    assert "dependents_not_allowed_for_nonresident" not in noted(done)
    done = computed(commuter(country, citizen_or_qualified_alien=True))
    assert (done.outcome.kind, done.outcome.amount, amounts(done, "sched_3a")["8"], amounts(done)["32c"]) == ("refund", 1805, 0, 705)
    unsure = commuter(country).model_copy(update={"unknown": ["taxpayer.citizen_or_qualified_alien"]})
    assert codes(unsure) == {"question_unknown", "federal_public_benefit_undecided"}


def test_the_tax_uses_up_the_child_credit():
    # 60,000 - 500 = 59,500: 5,800 + 22% x (59,525 - 50,400) = 7,807.50: 7,808, less 2,200. Nothing is left to ask about.
    given = commuter("Canada")
    paid = w2(b1="60000", b2="7000", b3="60000", b4="3720", b5="60000", b6="870", b17="500")
    done = computed(given.model_copy(update={"documents": [paid]}))
    found = amounts(done)
    assert (found["16"], found["19"], found["22"], found["35a"]) == (7808, 2200, 5608, 1392)
    assert "sched_3a" not in done.forms and "28" not in found


def test_who_has_no_such_child_credit():
    """Pub. 519 (2025), ch. 5: residents of South Korea and students from India have dependents on narrower terms, which are not
    worked; everybody else has none."""
    for country in ("South Korea", "India"):
        assert "dependents_not_covered" in codes(commuter(country))
    done = computed(commuter("Brazil"))
    assert "19" not in amounts(done) and "dependents_not_allowed_for_nonresident" in noted(done)
    assert "dependents_not_covered" in codes(commuter("Canada").model_copy(update={"year": 2025}))


def test_the_home_decides_and_not_the_passport():
    done = computed(commuter("Mexico", home="other"))  # a citizen of Mexico whose home was in Spain
    assert "19" not in amounts(done) and "dependents_not_allowed_for_nonresident" in noted(done)
    done = computed(commuter("China", home="canada", citizen_or_qualified_alien=True))
    assert amounts(done)["32c"] == 705
    without = commuter("Mexico").model_copy(deep=True)
    del without.answers["taxpayer.home_country"]
    assert codes(without) == {"home_country"}


# ── days of a year that still runs ───────────────────────────────────────────
@pytest.mark.parametrize(("trips", "left_for_good"), [
    ([("2026-12-26", "2027-01-10")], None),            # planned
    ([("2026-12-18", "2027-01-10")], None),            # away today
    ([("2026-12-24", "2026-12-30")], None),
    ([("2026-12-18", None)], date(2026, 12, 18)),      # no day to come back is recorded
    # Back for 51 days of 2027: 51 + 352/3 + 365/6 = 229, a resident in 2027 too. Back for 14: fewer than 31, so none.
    ([("2026-12-18", "2027-01-10"), ("2027-03-01", None)], None),
    ([("2026-12-18", "2027-01-10"), ("2027-01-23", None)], date(2026, 12, 18)),
    ([("2026-06-30", "2027-11-01")], date(2026, 6, 30)),  # 61 + 181/3 + 365/6 = 182
])
def test_a_trip_over_the_new_year_is_not_leaving(trips, left_for_good):
    profile = Profile.model_validate({
        "identity": {"us_person": a(False), "citizenship_country": a("India")},
        "immigration": {"first_us_entry": a("2022-01-10"), "visa_timeline": [
            {"status": "H-1B", "sub_status": "employment", "start": "2022-01-10", "end": None, "provenance": TOLD}]}})
    interview = {"us_status": {"taxpayer": "neither"}, "presence": {"taxpayer": {
        "trips": [{"left": left, "returned": back} for left, back in trips], "no_trips": False, "day_counts": {}}}}
    for today in (date(2026, 12, 23), date(2027, 2, 1)):  # facts.py counts a running year to its end
        found, problems, _ = residence.settle(profile, interview, 2026, counted_to(2026, today))
        assert [p.params["last_day"] for p in problems] == ([left_for_good.isoformat()] if left_for_good else []), today
        assert (found is None) == bool(left_for_good)


# ── the year with a change of status ─────────────────────────────────────────
def arrival(country="Brazil"):
    """A student until May 31, 2026, then H-1B: June 1 to December 31 is 214 days, a resident from June 1."""
    result = residency.classify(
        [{"status": "F-1", "start": "2023-08-15", "end": "2026-05-31"}, {"status": "H-1B", "start": "2026-06-01", "end": None}],
        {2023: 139, 2024: 366, 2025: 365, 2026: 365}, 2026, first_us_entry="2023-08-15",
        stays=[(date(2023, 8, 15), date(2026, 12, 31))])
    assert result.classification == "dual_status_candidate" and result.residency_starting_date == "2026-06-01"
    return Residency(status="dual_status", starting_date=date(2026, 6, 1), country=country, statuses_in_year=["F-1", "H-1B"],
                     result=result.model_dump(mode="json"))


def dual_facts(*documents, who=None, **said):
    return dual_facts_of_2025(*documents, who=who or arrival(), **{WORK: True, **said}).model_copy(update={"year": 2026})


@pytest.mark.parametrize("wages, box", [("19539", True), ("19540", False)])
def test_a_change_of_status_below_the_income_limit_of_the_credit(wages, box):
    # As in 2025 (test_compute_dual_status.py), with the limit of Publication 1040 (2026), p. 19: "$19,540 or more".
    done = computed(dual_facts(w2(b1=wages, b2="1500"), nonresident_period_wages=Decimal(5000), nonresident_period_withholding=Decimal(500)))
    assert ("27c" in done.boxes["f1040"]) is box and not filled(done, "f1040").get("27a")


def test_a_change_of_status_both_forms():
    # The whole year: 60,000 - 2,000 of state tax, all of it withheld after June 1. Row 58,000-58,050, single: 7,478.
    # Withheld 6,000: 1,478 owed.
    done = computed(dual_facts(PAID, nonresident_period_state_tax=Decimal(0)))
    assert filled(done, "f1040") == {
        "1a": 60000, "1z": 60000, "9": 60000, "11a": 60000, "11b": 60000, "12e": 2000, "14": 2000, "15": 58000, "16": 7478,
        "18": 7478, "22": 7478, "24a": 7478, "24c": 7478, "25a": 6000, "25d": 6000, "33": 6000, "37": 1478}
    assert filled(done) == {"1a": 20000, "1z": 20000, "9": 20000, "11a": 20000, "11b": 20000, "15": 20000, "25a": 2000, "25d": 2000}
    assert filled(done, "sched_a") == {"5a": 2000, "5d": 2000, "5e": 2000, "7": 2000, "18": 2000}
    assert (done.form, done.scope_id, done.outcome.kind, done.outcome.amount) == ("1040", "dual_status_wages", "owed", 1478)
    assert set(done.boxes["f1040"]) == {"filing_status.single", "special_processing.other", "12c", f"{WORK}.you.yes"}
    assert done.boxes["sched_a"] == ["18.not_limited"]
    assert not any(b.startswith(WORK) for b in done.boxes["f1040nr"])  # the unsigned statement
    assert {form: e["special_processing.other_text"] for form, e in done.entries.items()} == {
        "f1040": "Dual Status Return", "f1040nr": "Dual Status Stmt"}


def test_state_tax_before_the_change():
    done = computed(dual_facts(PAID, nonresident_period_state_tax=Decimal(2000)))
    assert some(done, "f1040", "12e", "16") == (2000, 7478) and some(done, "f1040nr", "12a", "14", "15") == (2000, 2000, 18000)
    assert amounts(done, "sched_a_nr") == {"1a": 2000, "1b": 2000, "9": 2000} and "sched_a" not in done.forms
    assert done.boxes["sched_a_nr"] == ["9.not_limited"]


def test_state_tax_in_both_parts():
    # 1,500 on Schedule A and 500 on Schedule A (Form 1040-NR) make 2,000 on Form 1040 line 12e, which 2025 works.
    split = {"nonresident_period_state_tax": Decimal(500)}
    done = computed(dual_facts(PAID, **split))
    assert (amounts(done, "sched_a")["18"], amounts(done, "sched_a_nr")["9"], amounts(done, "f1040")["12e"]) == (1500, 500, 2000)
    assert (amounts(done, "f1040")["16"], done.outcome.amount) == (7478, 1478)
    done = compute_return(dual_facts_of_2025(PAID, **split))
    assert (amounts(done, "sched_a")["17"], amounts(done, "sched_a_nr")["8"], amounts(done, "f1040")["12e"]) == (1500, 500, 2000)


def test_interest_and_dividends_in_both_parts_of_the_year():
    # Interest 400, 150 of it before June 1. Dividends 1,000 (600 qualified), 300 (200) of them before.
    # The return: 60,000 + 250 + 700 - 2,000 = 58,950. Row 58,550-58,600 on what is not qualified: 7,599; 15% of the other
    # 400: 60. 7,659. Schedule NEC: 300 x 30% = 90, on Schedule 2 line 13o. 7,749 in all; 6,000 withheld; 1,749 owed.
    done = computed(dual_facts(PAID, interest(b1="400"), dividends(b1a="1000", b1b="600"),
                               **{**ORDINARY, "nonresident_period_state_tax": Decimal(0)},
                               **part(interest=150, dividends=300, qualified_dividends=200)))
    assert some(done, "f1040", "1a", "2b", "3a", "3b", "9", "12e", "15", "16", "23", "24a", "24c", "25d", "37") == (
        60000, 250, 400, 700, 60950, 2000, 58950, 7659, 90, 7749, 7749, 6000, 1749)
    assert amounts(done, "sched_nec") == {"1a.c": 300, "13c": 300, "14c": 90, "15": 90}
    assert filled(done, "sched_2") == {"13o": 90, "14": 90, "15": 90, "21": 90}
    # The statement goes as far as its own arithmetic: line 24c is the sum of 24a and 24b.
    assert filled(done) == {
        "1a": 20000, "1z": 20000, "9": 20000, "11a": 20000, "11b": 20000, "15": 20000, "23a": 90, "23d": 90, "24a": 90,
        "24c": 90, "25a": 2000, "25d": 2000}


def test_no_deduction_is_cut_across_two_schedules():
    # Nothing says how two schedules share the cut of the 37% bracket. Without a deduction there is nothing to share:
    # 192,979.25 on 640,600 + 37% x 59,400 = 21,978: 214,957.25.
    paid = {"b1": "700000", "b2": "200000", **NO_FICA}
    assert codes(dual_facts(w2(**paid, b17="5000"), nonresident_period_state_tax=Decimal(0))) == {"itemized_deductions_not_covered"}
    assert some(computed(dual_facts(w2(**paid))), "f1040", "15", "16") == (700000, 214957)


def test_the_first_year_choice_of_2026_is_not_worked_yet():
    periods, stays = [{"status": "H-1B", "start": "2026-10-01", "end": None}], (("2026-10-01", "2026-12-31"),)
    who = person("Brazil", periods, (0, 0, 92), stays, prior_year_resident=False)
    given = dual_facts(w2(b1="30000", b2="3900"), who=who, first_year_choice="make", first_year_choice_last_year=False,
                       **part(wages=0, withholding=0))
    # The operation behind the choice has the rules of 2025 only: that is the reason, and not the days.
    assert codes(given) == {"first_year_choice_year_not_covered"}


def test_the_operation_still_takes_2025_only():
    """dual_status_return answers a tool call. It refuses 2026, whose instructions are drafts; the working behind it does not."""
    given = {"change_date": "2026-06-01", "residency_basis": "substantial_presence_test", "filing_status": "single",
             "wages": [{"label": "H-1B employer", "box1": 60_000, "box2": 6_000,
                        "resident_period": {"wages": 60_000, "withholding": 6_000}}], "residency": arrival().result}
    with pytest.raises(ValueError, match=r"worked for TY2025 only \(the 2025 forms carry the 'Other' box and line 12c it fills\); got 2026"):
        dual_status_return(2026, "arrival", **given)
    done = work_dual_status(2026, "arrival", **given)
    # 60,000 taxable, no standard deduction: row 60,000-60,050, single.
    assert (done.return_values["24a"], done.return_values["24c"], done.tax.tax) == (7918,) * 3
    assert any("irs-dft/i1040nr--dft.pdf" in c.url for c in done.citations)
    with pytest.raises(ValueError, match="does not settle a 2026 dual-status year"):
        work_dual_status(2026, "arrival", **{**given, "residency": {**given["residency"], "target_year": 2025}})


def test_overtime_in_box_12_of_a_nonresident():
    # Code TT 900: 90,000 - 900 = 89,100. Single, 2026: 5,800 + 22% x (89,125 - 50,400) = 14,319.50. It stopped the return.
    pay = w2(b1="90000", b2="14000", b12a="TT 900.00")
    done = compute_return(facts("Brazil", pay, ssn_valid_for_work=True))
    assert (amounts(done)["13a"], amounts(done)["16"], done.outcome.amount) == (900, 14320, 320)
