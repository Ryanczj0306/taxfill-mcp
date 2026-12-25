"""What a treaty still gives a U.S. resident who came to study. Every expected figure is worked by hand beside it, from
Pub. 519 (2025) ch. 9, pp. 66-68, Article 20(c) of the U.S.-China treaty (5,000 a year) and the 2025 Tax Table, which
prints the tax on the middle of its 50 dollars. All data is invented."""
from datetime import date
from decimal import Decimal as D

import pytest
from test_compute_common import (  # noqa: F401 - the fixture works by being imported
    AOTC,
    EIC,
    HOME,
    JOINT,
    NO_HELP,
    NUMBERS,
    _read_the_law_once,
    amounts,
    asked,
    child,
    codes,
    facts,
    form,
    notes,
    of,
    refused,
    some,
    w2,
)

from taxfill_core.compute.resident_treaty import treaty_state
from taxfill_core.compute_return import Residency, compute_return
from taxfill_core.discovery import load_form_pack

CLAIM = {"treaty_exemption": "claim"}
BEFORE = {"status": "F-1", "start": "2019-08-20", "end": "2024-06-30"}


def resident(*statuses, country="China", **more):
    return Residency(status="resident", country=country, statuses_in_year=list(statuses), **more)


def green_card(*visas, country="China"):
    """A green card before 2025, with the visas from before it."""
    given = {"is_lawful_permanent_resident": True, "visa_periods": list(visas)}
    return resident(country=country, result={"inputs": given}) if visas else resident(country=country)


def of_a(who, *documents, **answers):
    given = facts(*documents, **answers)
    given.residency = who
    return given


# ── Schedule 1 line 8z ───────────────────────────────────────────────────────
def test_pay_above_the_yearly_amount():
    # Line 1a keeps the W-2's 31,000. 31,000 - 5,000 = 26,000; less 15,750 is 10,250. Row 10,250-10,300, middle 10,275:
    # 10% is 1,027.50 -> 1,028. Withheld 1,900: 872 back.
    done = compute_return(of_a(resident("F-1"), w2("31000", "1900"), **CLAIM))
    assert amounts(done, "sched_1") == {"8z": -5000, "9": -5000, "10": -5000}
    assert some(done, "f1040", "1a", "1z", "8", "9", "11a", "12e", "15", "16", "24", "34") == (
        31000, 31000, -5000, 26000, 26000, 15750, 10250, 1028, 1028, 872)
    assert done.entries == {"sched_1": {"8z.type": "Exempt income, China, Article 20(c)"}}
    line = next(f for f in load_form_pack("sched_1", 2025, "federal").fields if f.line == "8z.type")
    assert line.type == "text" and len(done.entries["sched_1"]["8z.type"]) <= line.maxlen
    source = done.forms["sched_1"]["8z"].source
    assert source.op == "treaty_exemption" and [i.question or i.box for i in source.inputs] == ["1", "taxpayer.treaty_exemption"]
    assert "China" in source.citations[0].source and done.scope_id == "resident_common" and notes(done) == []


def test_the_claim_is_offered_and_never_made():
    # 31,000 - 15,750 = 15,250. Row 15,250-15,300, middle 15,275: 1,192.50 + 12% x 3,350 = 1,594.50 -> 1,595. 305 back.
    for said, told in (({}, "treaty_not_claimed"), ({"treaty_exemption": "do_not_claim"}, "treaty_exemption_not_claimed")):
        done = compute_return(of_a(resident("F-1"), w2("31000", "1900"), **said))
        assert some(done, "f1040", "8", "16", "34") == (None, 1595, 305) and notes(done) == [told] and "sched_1" not in done.forms
        assert [i.question for i in done.not_due["sched_1"]["8z"].inputs] == ["taxpayer.treaty_exemption"]


def test_pay_below_the_yearly_amount():
    # All of 4,200 is exempt, so nothing is left to tax and the 260 withheld comes back. Aged 24: no earned income credit.
    done = compute_return(of_a(resident("F-1"), w2("4200", "260"), birth_date=date(2001, 6, 1), ssn_valid_for_work=True, **CLAIM))
    assert some(done, "f1040", "1a", "8", "9", "15", "16", "24", "34") == (4200, -4200, 0, 0, 0, 0, 260)


def test_only_the_pay_of_a_student_counts():
    # H-1B from some day of 2025 on: 4,000 of the 68,000 was earned while in F-1 status. 68,000 - 4,000 - 15,750 = 48,250.
    # Row 48,250-48,300, middle 48,275: 1,192.50 + 12% x 36,350 = 5,554.50 -> 5,555.
    who, paid = resident("F-1", "H-1B"), w2("68000", "6800")
    assert asked(of_a(who, paid, **CLAIM)) == {("taxpayer", "wages_while_student")}
    done = compute_return(of_a(who, paid, wages_while_student=D(4000), **CLAIM))
    assert some(done, "sched_1", "8z") == (-4000,) and some(done, "f1040", "15", "16") == (48250, 5555)
    assert codes(of_a(who, paid, wages_while_student=D(68001), **CLAIM)) == {"facts_contradict"}
    # None of it was: the claim stands, and there is nothing to take off.
    done = compute_return(of_a(who, paid, wages_while_student=D(0), **CLAIM))
    assert "sched_1" not in done.forms and some(done, "f1040", "16") == (6415,)


def test_a_spouses_pay_is_no_part_of_it():
    # 4,000 of the student's own and 60,000 of the spouse: 64,000 - 4,000 - 31,500 = 28,500. Row 28,500-28,550, middle
    # 28,525: 2,385 + 12% x 4,675 = 2,946.
    done = compute_return(of_a(resident("F-1"), w2("4000"), w2("60000", owner="spouse"), status=JOINT, **CLAIM))
    assert some(done, "sched_1", "8z") == (-4000,) and some(done, "f1040", "1a", "15", "16") == (64000, 28500, 2946)


def test_practical_training_is_the_persons_position():
    done = compute_return(of_a(resident("F-1", practical_training=True), w2("31000", "1900"), **CLAIM))
    assert notes(done) == ["treaty_student_work_is_your_position"] and some(done, "f1040", "16") == (1028,)


# ── who ──────────────────────────────────────────────────────────────────────
def test_who_the_exception_reaches():
    school = form("1098-T", b1="9000", b5="9000")
    for who, documents, found in (
        (resident("F-1"), (), "student"), (resident("J-1 student intern"), (), "student"), (resident("F-1", "H-1B"), (), "student"),
        (resident("H-1B"), (), "teacher"), (resident("F-2"), (), None), (resident("J-1 research scholar"), (), "scholar"),
        (resident("F-1", country="India"), (), None),      # its article for students names no amount
        (resident("F-1", country="Brazil"), (), "unread"), (resident("F-1", country=None), (), "country"),
        # A green card: China's exception is for every resident (Pub. 519 p. 66), Korea's is not. And a student is somebody
        # who studies: a form from the school shows it.
        (green_card(), (school,), "student"), (green_card(), (), None), (green_card(BEFORE), (school,), "student"),
        (green_card(BEFORE, {**BEFORE, "status": "H-1B", "start": "2024-07-01"}), (school,), None),
        (green_card(country="South Korea"), (school,), None),
        (Residency(status="resident", country="China", citizen=True), (school,), None),
    ):
        assert treaty_state(of_a(who, w2("31000"), *documents)) == found, (who, documents)
    assert treaty_state(of_a(green_card(), w2("31000"), form("1098-T", "spouse", b1="9000"))) is None
    assert treaty_state(of_a(green_card(), w2("31000"), full_time_student=True)) == "student"


def test_a_green_card_holder_who_still_studies():
    # 28,000 for teaching at the university. 28,000 - 5,000 - 15,750 = 7,250. Row 7,250-7,300, middle 7,275: 727.50 -> 728.
    given = {"education_expenses": D(0), **CLAIM}
    school = form("1098-T", b1="9000", b5="9000")
    assert asked(of_a(green_card(BEFORE), w2("28000", "1500"), school, **given)) == {("taxpayer", "wages_while_student")}
    done = compute_return(of_a(green_card(BEFORE), w2("28000", "1500"), school, wages_while_student=D(28000), **given))
    assert some(done, "sched_1", "8z") == (-5000,) and some(done, "f1040", "15", "16", "34") == (7250, 728, 772)


def test_a_green_card_holder_whose_citizenship_nobody_asked():
    # Pub. 519 (2025), p. 66: China's exception to the saving clause is for all resident aliens. Somebody with a green card all
    # year is not asked for the citizenship, so a student among them reads that this was not looked at.
    school = form("1098-T", b1="9000", b5="9000")
    for who, documents, told in (
            (green_card(country=None), (w2("31000"), school), ["treaty_green_card_not_checked"]),
            (green_card(country=None), (w2("31000"),), []), (green_card(country="India"), (w2("31000"), school), []),
            (Residency(status="resident", citizen=True), (w2("31000"), school), [])):
        done = compute_return(of_a(who, *documents, education_expenses=D(0)))
        assert [n for n in notes(done) if n.startswith("treaty_")] == told, who


def test_someone_past_studying_has_no_claim():
    # H-1B in all of 2025: 1,595 as in test_the_claim_is_offered_and_never_made, and nothing about a claim.
    done = compute_return(of_a(resident("H-1B"), w2("31000", "1900")))
    assert some(done, "f1040", "16", "34") == (1595, 305) and notes(done) == [] and "sched_1" not in done.not_due
    assert codes(of_a(resident("H-1B"), w2("31000", "1900"), **CLAIM)) == {"treaty_claim_not_covered"}


def test_the_five_years_of_korea():
    # Article 21(1), its amount in (b)(iii): 2,000 a year for five taxable years from the arrival. 31,000 - 2,000 - 15,750 = 13,250. Row
    # 13,250-13,300, middle 13,275: 1,192.50 + 12% x 1,350 = 1,354.50 -> 1,355.
    periods = [{"status": "J-1 student", "start": "2021-08-20", "end": None}]
    who = resident("J-1 student", country="South Korea", result={"inputs": {"visa_periods": periods, "first_us_entry": "2021-08-20"}})
    done = compute_return(of_a(who, w2("31000", "1900"), **CLAIM))
    assert some(done, "sched_1", "8z") == (-2000,) and some(done, "f1040", "16") == (1355,)
    assert done.entries["sched_1"]["8z.type"] == "Exempt income, South Korea, Article 21(1)(b)(iii)"
    late = {"visa_periods": [{**periods[0], "start": "2019-08-20"}], "first_us_entry": "2019-08-20", "days_by_year": {"2020": 0}}
    who = resident("J-1 student", country="South Korea", result={"inputs": late})
    (code, params), = refused(of_a(who, w2("31000", "1900"), **CLAIM))
    assert (code, params["question"], params["year"]) == ("question_open", "student_arrival_in_time", 2021)
    assert codes(of_a(who, w2("31000", "1900"), student_arrival_in_time=False, **CLAIM)) == {"treaty_time_limit_over"}
    assert notes(compute_return(of_a(who, w2("31000", "1900")))) == ["treaty_not_claimed"]


# ── where the exempt pay meets another figure ────────────────────────────────
def test_the_earned_income_credit_is_not_guessed():
    # 4,200 earned by line 1z and 0 by Pub. 596: a credit or none. With 31,000 no reading reaches the credit's 19,104.
    who, answers = resident("F-1"), {**NUMBERS, **EIC, **CLAIM}
    assert refused(of_a(who, w2("4200", "260"), **answers)) == [
        ("treaty_exempt_pay_not_settled", {"about": "earned_income_credit"})]
    assert compute_return(of_a(who, w2("4200", "260"), **{**answers, "ssn_valid_for_work": False}))
    # 23,000 - 5,000 = 18,000 of taxed pay is below 19,104, and 23,000 is not.
    assert codes(of_a(who, w2("23000", "900"), **answers)) == {"treaty_exempt_pay_not_settled"}
    assert compute_return(of_a(who, w2("31000", "1900"), **CLAIM))


def test_the_additional_child_tax_credit_leaves_the_exempt_pay_out():
    # Schedule 8812 line 18a: 31,000 - 5,000 = 26,000; less 2,500 is 23,500; 15% is 3,525, below 3 x 1,700 = 5,100. With
    # three children line 21 is asked too: 31,000 x 7.65% = 2,371.50, less than line 20. A spouse without a number for work
    # has no earned income credit.
    kids = [child(name=n) for n in "ABC"]
    done = compute_return(of_a(
        resident("F-1"), w2("31000", "1900"), status=JOINT, kids=kids, **of("each", 3, **HOME, lived_with_you_in_us=True),
        **{**NUMBERS, "spouse.ssn_valid_for_work": False, "spouse.has_itin_or_atin": True}, **CLAIM))
    assert some(done, "sched_8812", "16b", "18a", "19", "20", "27") == (5100, 26000, 23500, 3525, 3525)
    assert some(done, "f1040", "16", "28", "34") == (0, 3525, 5425)


def test_the_care_credit_and_state_tax():
    cost = {"child_care": True, "dependent_1.care_expenses": D(3000), "dependent_1.care_paid_to_family": D(0), **of("each", **HOME, lived_with_you_in_us=True), **NUMBERS}

    def couple(pay):
        return of_a(resident("F-1"), w2(pay), w2("60000", owner="spouse"), status=JOINT, kids=[child()], **cost, **CLAIM)

    # Form 2441 line 4 is 7,000, and 2,000 without the exempt pay: less than the 3,000 the care cost.
    assert refused(couple("7000")) == [("treaty_exempt_pay_not_settled", {"about": "care_credit"})]
    assert some(compute_return(couple("8000")), "f2441", "4", "6") == (8000, 3000)
    # Itemized with state tax: IRC 265(a)(1) takes the part of the exempt pay out, and nothing says how much that is.
    items = {"itemizable_items": "x", "mortgage_fully_deductible": True, "itemized_amounts": {"mortgage_interest": D(20000)}}
    with_tax = of_a(resident("F-1"), w2("90000", "9000", b17="4000"), **items, **CLAIM)
    assert refused(with_tax) == [("treaty_exempt_pay_not_settled", {"about": "state_tax_deduction"})]
    done = compute_return(of_a(resident("F-1"), w2("90000", "9000"), **items, **CLAIM))
    assert some(done, "f1040", "11b", "12e") == (85000, 20000)


def test_a_dependents_deduction_counts_line_1z():
    # The worksheet for line 12e: earned income is "the total of the amount(s) you reported on Form 1040 or 1040-SR, line
    # 1z": 9,000 + 450 = 9,450. 9,000 - 5,000 leaves 4,000, and nothing to tax.
    done = compute_return(of_a(resident("F-1"), w2("9000", "300"), birth_date=date(2005, 6, 1), claimed_as_dependent=True,
                               ssn_valid_for_work=True, **CLAIM))
    assert some(done, "f1040", "12e", "15", "16", "34") == (9450, 0, 0, 300)


@pytest.mark.parametrize("answers", [AOTC, NO_HELP])
def test_answers_of_other_parts_do_not_matter(answers):
    assert compute_return(of_a(resident("F-1"), w2("31000", "1900"), **CLAIM, **answers))
