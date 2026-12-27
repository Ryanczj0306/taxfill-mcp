"""What stands on the sheets of a packet. The computing hand cases, more returns that none of them has, and amended ones are
put together and read cell by cell: no amount changed, nothing without a source, no place open without a reason. What a
single place has to say is worked by hand from the forms and their instructions. The lists are those of every year; the
returns of 2026 are in test_packet_2026.py. All data is invented."""
import json
import random
import re
import tempfile
from collections import defaultdict
from datetime import date
from decimal import Decimal as D
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

import pypdfium2 as pdfium
import pytest
import test_checkup as filed_before
import test_compute_common as common
import test_compute_dual_status as split
import test_compute_nonresident as abroad
from pypdf import PdfReader

import hand_cases
from taxfill_core import calc, form_8949, form_8959, knowledge, packet_pdf, residency, schedule_a, schedule_b, schedule_d
from taxfill_core import packet as packet_module
from taxfill_core.checkup import FilingHistory, IrsAdjusted, TaxPayment, Unable, amendment_draft
from taxfill_core.compute import engine, nonresident, resident_treaty, shared
from taxfill_core.compute.lines import count_lines
from taxfill_core.compute.years import ESTIMATE_YEARS
from taxfill_core.compute_return import OPS, FactDocument, OutOfScope, Residency, compute_return
from taxfill_core.fetch import cached_blank_path
from taxfill_core.knowledge import list_treaty_countries, load_treaty
from taxfill_core.line_boxes import federal_pack, line_boxes
from taxfill_core.packet import (
    _DOCUMENTS,
    _EIC_SEQUENCE,
    _INCOME_WORDS,
    _PAGES,
    ON_PAPER,
    _SIZE,
    _TREATY_FACTS,
    _X_STEPS,
    BY_HAND_CODES,
    CELL_RULES,
    NEVER_CODES,
    PACKET_NOTES,
    ROOM,
    SCOPE_FACTS,
    SEQUENCE,
    STATEMENT_CODES,
    _advance,
    _fits,
    _wrapped,
    build_packet,
    cell_rules,
)
from taxfill_core.foreign_papers import INTEREST
from taxfill_core.packet_models import (
    Address,
    Cell,
    CellAt,
    CellSource,
    Packet,
    PacketError,
    PaperAnswers,
    PersonLine,
    Personal,
    Sheet,
)
from taxfill_core.paper_questions import PAPER_QUESTIONS, read_paper_answer
from taxfill_core.read_return import FiledBox, FiledLine
from taxfill_core.schemas.profile import Profile
from taxfill_core.textfit import advance

YEAR = 2025
LAW, TREATY = lru_cache(knowledge.load_knowledge), lru_cache(knowledge.load_treaty)
COMPUTED = [id_ for id_ in hand_cases.ids() if "calculator" not in hand_cases.load(id_)]
TOLD = {"provenance": {"kind": "user_stated"}}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    monkeypatch.setattr(knowledge, "load_knowledge", LAW)
    for module in (calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(YEAR))
    for module in (calc, nonresident, packet_module, resident_treaty, shared):
        monkeypatch.setattr(module, "load_treaty", TREATY)


# ── returns that no hand case has ────────────────────────────────────────────
def profile(**household):
    return Profile.model_validate({"household": household})


def student(country="Brazil", periods=abroad.STUDENT, days=(139, 366, 365), stays=(("2023-08-15", "2025-12-31"),), who=None):
    """40,000 of wages and 1,000 of state tax."""
    who = who or abroad.person(country, periods, days, stays)
    return abroad.facts(country, abroad.w2(b1="40000", b2="4500", b17="1000"), residency=who)


def settled_on(periods, days, **more):
    """A residency by the days of any years: {year: days}."""
    found = residency.classify(periods, days, YEAR, first_us_entry=periods[0]["start"] if periods else None, **more)
    start = found.residency_starting_date
    return Residency(
        status="dual_status" if start else "nonresident", starting_date=start and date.fromisoformat(start),
        country="Brazil", statuses_in_year=[p["status"] for p in periods if (p["end"] or "2025") >= "2025"],
        result=found.model_dump(mode="json"))


def split_in_two(periods, days, **more):
    return split.facts(split.PAID, who=settled_on(periods, days, **more), nonresident_period_state_tax=D(500))


def period(status, start, end=None):
    return {"status": status, "start": start, "end": end}


def care_and_more():
    return common.care(
        common.w2("90000", "9000", b10="5000", b17="6000"), common.w2("60000", "6000", "spouse"),
        common.form("1099-INT", b1="1600"), common.form("1099-DIV", b1a="50", b1b="40"), common.sale(-500, reported=False),
        common.form("1098-E", b1="100"), kids=4,
        sales_adjustments=False, sold_employer_stock=False, foreign_trust=False, **common.BANK,
        **common.NO_HELP)


def three_students():
    """Both children and the spouse: three copies of Form 8863. The spouse is in a fifth year, for the other credit."""
    child = common.child(date(2005, 5, 5))
    given = common.facts(
        common.w2("150000", "15000"), common.form("1098-T", b1="3000"), status=common.JOINT, kids=[child, child],
        other_items=["education_costs"], **common.NUMBERS, **common.of("each", 2, **common.HOME, **common.AOTC,
                                                                      full_time_student=True, education_expenses=D(4000)),
        **{"education_expenses": D(0), "spouse.education_expenses": D(3000), "spouse.half_time_toward_degree": True,
           "spouse.aotc_claimed_four_years": False, "spouse.finished_four_years": True, "spouse.drug_felony": False,
           "spouse.eligible_school": True})
    given.answers["dependent_1.education_expenses"] = D(3000)
    return given


def own_studies(wages="85000", **answers):
    """Income in the range where the credits shrink."""
    return common.facts(common.w2(wages, "9000"), other_items=["education_costs"], education_expenses=D(4000),
                        estimated_payments="500 in April", estimated_tax_paid=D(500), **{
                            **common.AOTC, **common.NUMBERS, **answers})


def high_income():
    """Over 200,000: Forms 8959 and 8960."""
    return common.facts(common.w2("260000", "50000"), common.form("1099-INT", b1="5000"), **common.BANK, foreign_trust=False)


DISTANT = {"lived_all_year": True, "income_under_limit": True, "paid_most_support": True}


def five_children():
    """The first and the last without a word that a questionnaire offers, and an answer instead."""
    words_ = "Foster Child", None, "Ward", "great-grandniece of my late husband's aunt", None
    asked_ = {2: "niece_or_nephew", 3: "distant_relative", 4: "distant_relative", 5: "child"}
    return common.facts(
        common.w2("150000", "15000"), status=common.JOINT, kids=[common.child(relationship=word) for word in words_],
        **common.NUMBERS, **common.of("each", 5, **common.HOME),
        **{f"dependent_{i}.relation": relation for i, relation in asked_.items()},
        **{"dependent_1.lived_with_you_in_us": True, "dependent_2.lived_with_you_in_us": False,
           "dependent_1.placed_by_agency": True}, **common.of("dependent_3", **DISTANT), **common.of("dependent_4", **DISTANT))


def accounts_abroad():
    return common.facts(common.w2("68000", "7000"), foreign_accounts=True, foreign_accounts_over_10000=True,
                        foreign_trust=False, foreign_account_income=False)


def savings_abroad():
    """600,000 yuan are more than $75,000, so Form 8938 goes along, which has no pack."""
    return common.facts(common.w2("68000", "7000"), (INTEREST, "taxpayer", {
        "country": "China", "currency": "CNY", "interest": "7129", "highest_balance": "600000", "balance_december_31": "600000"}),
        foreign_accounts=True, foreign_trust=False, foreign_account_products="bank_interest", foreign_accounts_all_entered=True)


def many_payers():
    """Sixteen that paid interest, three of them banks abroad, and seventeen that paid dividends. 7,129 yuan / 7.129 = 1,000.00;
    8,713.30 rupees / 87.133 = 100.00; 77.96 Hong Kong dollars / 7.796 = 10.00."""
    banks = [(INTEREST, "taxpayer", {"country": country, "currency": currency, "interest": interest, "highest_balance": "700"})
             for country, currency, interest in (("China", "CNY", "7129"), ("India", "INR", "8713.30"), ("Hong Kong", "HKD", "77.96"))]
    return common.facts(
        common.w2("68000", "7000"), *[common.form("1099-INT", b1="100.40")] * 13, *banks, *[common.form("1099-DIV", b1a="50.30")] * 17,
        foreign_accounts=True, foreign_trust=False, foreign_account_products="bank_interest", foreign_accounts_all_entered=True,
        foreign_interest_checked=True, interest_adjustments=False, dividend_adjustments=False,
        **{f"d{i}.foreign_interest_checked": True for i in (14, 15, 16)})


def long_words():
    """A security with more letters than its cell. The days as another program writes them."""
    kind, owner, boxes = common.sale(500, reported=False)
    return common.facts(
        common.w2("68000", "7000"), (kind, owner, {**boxes, "1a": "1,000 sh " + "Example " * 8, "1b": "2020-01-02"}),
        (kind, owner, {**boxes, "1b": "various", "1c": "6/3/25"}), sales_adjustments=False, sold_employer_stock=False)


def paid_by_somebody_long():
    given = common.facts(common.w2("68000", "7000"), common.form("1099-INT", b1="900"), common.form("1099-INT", b1="800"),
                         foreign_trust=False, interest_adjustments=False)
    return given.model_copy(update={"documents": [
        d if d.id != "d1" else d.model_copy(update={"payer": "First Example Bank " * 5}) for d in given.documents]})


def head_and_married():
    """Apart from a spouse, with a child, and with too much income for the credit that would have asked for it."""
    return common.facts(
        common.w2("90000", "9000"), status=common.HEAD, kids=[common.child()], married_at_year_end=True,
        **common.SEPARATE, **common.NUMBERS, **common.of("each", 1, **common.HOME))


# Boxes that no other return ticks, each named in the comment.
def spouse_itemizes():  # Form 1040, 12b
    return common.facts(common.w2("68000", "7000"), status=common.APART, **common.SEPARATE | {"spouse_itemizes": True})


def one_can_be_claimed():  # 12a and 12d of the spouse
    return common.facts(common.w2("6000", "100"), common.w2("4000", "0", "spouse"), status=common.JOINT, **{
        "birth_date": date(2004, 1, 5), "spouse.birth_date": date(2004, 6, 5), "spouse.claimed_as_dependent": True,
        "spouse.blind": True, "ssn_valid_for_work": True, "spouse.ssn_valid_for_work": True})


def small_account_abroad():  # Form 1040, 7b, and the second "No" of Schedule B, 7a
    return common.facts(common.w2("70000", "7000"), common.form("1099-DIV", b1a="900", b2a="300"), foreign_accounts=True,
                        foreign_accounts_over_10000=False, foreign_trust=False, foreign_account_income=False,
                        dividend_adjustments=False)


def three_children(wages="4000", kids=3):  # Form 1040, 27c, and below line 20 of Schedule 8812 a "Yes"
    return common.facts(common.w2(wages), status=common.JOINT, kids=[common.child()] * kids, **common.of(
        "each", kids, **common.HOME, lived_with_you_in_us=True), **common.NUMBERS | {
            "spouse.ssn_valid_for_work": False, "spouse.has_itin_or_atin": True})


def small_wages():  # Schedule 8812, 19 "No"
    return three_children("2400", 1)


def young_student():  # Form 8863, 7
    return own_studies("30000", birth_date=date(2005, 3, 1), full_time_student=True, earned_over_half_support=False,
                       parent_alive=True)


def not_the_first_credit():  # Form 8863, 23 "Yes", 24 "No" and 26 "Yes"
    given = three_students()
    given.answers |= {"spouse.aotc_claimed_four_years": True, "dependent_1.half_time_toward_degree": False,
                      "dependent_2.drug_felony": True}
    return given


def surviving():
    return common.facts(common.w2("100000", "8000"), status=common.WIDOW)


def short_and_long():  # Form 8949, boxes B and D, and Schedule D, 17 "No"
    return common.facts(common.w2("68000", "7000"), common.sale(900, long=False, reported=False),
                        common.sale(-400, **{"1g": "100"}), sales_adjustments=False, sold_employer_stock=False)


def sales_of_two_kinds():
    """One with its basis reported and a wash sale, one without: a page 1 of Form 8949 for each box."""
    return common.facts(common.w2("68000", "7000"), common.sale(-400, long=False, **{"1g": "100"}),
                        common.sale(900, long=False, reported=False), sales_adjustments=False, sold_employer_stock=False)


def twelve_sales():
    """Page 2 of Form 8949 has eleven rows."""
    return common.facts(common.w2("68000", "7000"), *[common.sale(100 * n, reported=False) for n in range(12)],
                        sales_adjustments=False, sold_employer_stock=False)


def another_rate():  # Schedule NEC, the head of column (d)
    paid = FactDocument(id="d", kind="1099-DIV", payer="Example Fund", boxes={"1a": "1000"})
    return abroad.facts("India", paid, dividends_from_us_companies=True, treaty_investment_rates="claim")


def wages_and_dividends():  # Schedules OI, A and NEC and Form 8843: a job on campus and a few shares
    paid = FactDocument(id="d", kind="1099-DIV", payer="Example Fund", boxes={"1a": "1000"})
    return abroad.facts("Brazil", abroad.w2(b1="40000", b2="4500", b17="1000"), paid, dividends_from_us_companies=True)


def scholar_again():  # Form 8843, 7 for an earlier year
    return student(who=settled_on(
        [period("J-1 research scholar", "2019-08-15", "2019-12-20"), period("J-1 research scholar", "2025-01-10")],
        {2019: 128, 2023: 0, 2024: 0, 2025: 356}, stays=[
            (date(2019, 8, 15), date(2019, 12, 20)), (date(2025, 1, 10), date(2025, 12, 31))]))


def alone():
    return common.facts(common.w2("68000", "7000"), status=common.APART, **common.SEPARATE)


def spouse_abroad():
    """A spouse who has no number and needs none. A profile says so with "NRA"."""
    return alone(), profile(spouse={"tax_id": {"value": "NRA", **TOLD}})


def widowed():
    return common.facts(common.w2("60000", "5000"), common.w2("40000", "3000", "spouse"), status=common.JOINT), profile(
        spouse_death_year={"value": YEAR, **TOLD})


def child_of_the_other_parent():
    """Head of household for a child whom the other parent claims (Form 8332): the child is on no line of the return."""
    return common.facts(common.w2("68000", "9000"), status=common.HEAD, married_at_year_end=False, **common.NUMBERS)


def scholar():
    return student(periods=[period("J-1 research scholar", "2024-08-15")], days=(0, 139, 365),
                   stays=(("2024-08-15", "2025-12-31"),))


def trainee():
    return student(periods=[period("J-1 trainee", "2025-02-01")], days=(0, 0, 334), stays=(("2025-02-01", "2025-12-31"),))


def beyond_the_limits(years=range(2020, 2026)):
    """The residency test leaves no days out after the fifth year, so its records are changed here."""
    given = student()
    result = {**given.residency.result, "exempt_years": {**given.residency.result["exempt_years"], "records": [
        {"year": year, "exempt": True, "categories": ["student", "teacher_trainee"], "reason": ""} for year in years]}}
    return given.model_copy(update={"residency": given.residency.model_copy(update={"result": result})})


def many_visits():
    """In February to November ten days a month: eleven visits with the one of 2023, and the form has eight rows."""
    stays = [("2023-08-15", "2025-01-11"), *((f"2025-{m:02d}-01", f"2025-{m:02d}-10") for m in range(2, 12))]
    return student(days=(139, 366, 111), stays=stays)


def scholar_before():
    """Exempt in 2018, as a student and then as a scholar, and in 2019, but not in the two years after. With the student's
    three years they are five: not more."""
    return student(who=settled_on(
        [period("F-1", "2018-01-10", "2018-08-31"), period("J-1 research scholar", "2018-09-01", "2021-01-01"),
         period("F-1", "2023-08-15")],
        {2018: 356, 2019: 365, 2020: 366, 2021: 1, 2023: 139, 2024: 366, 2025: 365}, stays=[
            (date(2018, 1, 10), date(2021, 1, 1)), (date(2023, 8, 15), date(2025, 12, 31))]))


def two_changes():
    """Another visa on the way from the first year to the last: a page of its own on Schedule OI and on Form 8843."""
    return student(periods=[period("J-1 student", "2023-08-15", "2023-12-20"), period("F-1", "2023-12-21", "2025-12-30"),
                            period("H-1B", "2025-12-31")])


def days_only():
    """Without a trip list, from Mexico."""
    return student("Mexico", stays=None)


def another_status():
    return student(periods=[period("F-1", "2023-08-15", "2025-03-31"), period("Other", "2025-04-01")], days=(139, 366, 150),
                   stays=(("2023-08-15", "2025-05-30"),))


def visa_waiver():
    return student("Japan", periods=[period("VWP", "2025-04-01")], days=(0, 0, 60), stays=(("2025-04-01", "2025-05-30"),))


def well_paid():
    """Schedule OI, item K: 250,000 or more."""
    return abroad.facts("Brazil", abroad.w2(b1="260000", b2="50000", b5="0", b6="0"))


def here_before():
    """A student from China who had come for a visit three years earlier."""
    who = abroad.person("China", [period("B-2", "2022-06-01", "2022-06-20"), period("F-1", "2023-08-15")])
    return abroad.facts("China", abroad.w2(b1="30000", b2="2500", b16="30000", b17="900"), treaty_exemption="claim",
                        residency=who)


def days_unknown():
    given = student()
    asked = {**given.residency.result["inputs"], "days_by_year": {"2024": 366, "2025": 365}}
    return given.model_copy(update={"residency": given.residency.model_copy(update={
        "result": {**given.residency.result, "inputs": asked}})})


def never_here():
    """Dividends of somebody who has not been in the United States."""
    paid = FactDocument(id="d", kind="1099-DIV", payer="Example Fund", boxes={"1a": "1000", "4": "300"})
    return abroad.facts("Brazil", paid, residency=settled_on([], dict.fromkeys((2023, 2024, 2025), 0)),
                        dividends_from_us_companies=True)


def canadian():
    """Here since November, and again in the next year, which is not about this return."""
    who = abroad.person("Canada", [period("H-1B", "2025-11-01")], (0, 0, 61), (
        ("2025-11-01", "2025-12-31"), ("2026-01-10", "2026-02-01")))
    loan = FactDocument(id="l", kind="1098-E", payer="Example Lender", boxes={"1": "100"})
    return abroad.facts("Canada", abroad.w2(b1="9000", b2="900"), loan, residency=who, treaty_exemption="claim",
                        claimed_as_dependent=False)


def korean():
    return abroad.facts("South Korea", abroad.w2(b1="30000", b2="2000", b16="30000", b17="900"), treaty_exemption="claim")


def two_treaty_rows():
    """Wages and a scholarship, both exempt under the one article for students."""
    return abroad.facts("China", abroad.w2(b1="27000", b2="2000", b16="27000", b17="900"),
                        abroad.slip(b1="16", b2="9000", b3a="04", b3b="0"), treaty_exemption="claim")


def two_residencies(stays=(("2022-08-15", "2025-12-31"),)):
    """A student until May 31, and then H-1B."""
    who = split.arrival()
    asked_ = {**who.result["inputs"], "stays": [list(stay) for stay in stays]}
    who = who.model_copy(update={"result": {**who.result, "inputs": asked_}})
    return split.facts(split.PAID, who=who, nonresident_period_state_tax=D(500))


def green_card(here=300):
    """A student until June 30, 2025, and a lawful permanent resident from July 1. ``here``: the days of 2025, without the
    trips."""
    days = {2023: 139, 2024: 366, 2025: here}
    return split_in_two([period("F-1", "2023-08-15", "2025-06-30")], {year: n for year, n in days.items() if n is not None},
                        is_lawful_permanent_resident=True, lpr_start="2025-07-01")


def dual_treaty_rate():
    """A student from China until May 31, with dividends in both parts of the year and the treaty's 10% for the first."""
    who = split.arrival().model_copy(update={"country": "China"})
    return split.facts(
        split.PAID, split.interest(b1="400"), split.dividends(b1a="1000", b1b="600", b4="240"), who=who,
        treaty_investment_rates="claim",
        **{**split.ORDINARY, **split.part(interest=150, dividends=300, qualified_dividends=200, other_withholding=72)})


def card(day):
    """What the questionnaire knows of a green card."""
    return Profile.model_validate({"identity": {"us_person": {"value": True, **TOLD}, "lpr_start": {"value": day, **TOLD}}})


def card_after_the_year():
    """A student in all of 2025, and a lawful permanent resident since February 1, 2026, before the return is filed."""
    return student(), card("2026-02-01")


def bitcoin_by_a_broker():
    """Digital assets on a Form 1099-B that was typed in, so nothing beside the documents was ticked."""
    return common.facts(common.w2("68000", "7000"), common.sale(900, reported=False, **{"1a": "0.5 BTC (Bitcoin)"}),
                        sales_adjustments=False, sold_employer_stock=False)


# What the tests of a dependent, of a status and of a sale bring onto the paper.
NO_CHILD = {"income_under_limit": True, "paid_most_support": True}


def friend(born=date(1992, 4, 4), **more):
    return common.child(born, relationship="other", **more)


def supported_by_several():  # Form 2120, for a mother and an aunt
    kids = [common.child(date(1950, 1, 2), relationship=word) for word in ("parent", "aunt_uncle_or_in_law")]
    return common.facts(common.w2("64000", "6000"), kids=kids, **common.NUMBERS, **common.of(
        "each", 2, can_be_claimed=True, lived_with_you=True, ssn_valid_for_work=True, income_under_limit=True,
        paid_most_support=False, multiple_support=True))


def not_every_one_a_dependent():
    """A friend who moved in during the year stands first on the list, and in the third place a brother who earns too much:
    the two children have rows 1 and 2."""
    kids = [friend(), common.child(), common.child(date(1995, 4, 4), relationship="sibling"), common.child(date(2017, 7, 7))]
    return common.facts(
        common.w2("60000", "5500"), status=common.HEAD, kids=kids, married_at_year_end=False, **common.NUMBERS,
        **common.of("dependent_1", lived_with_you=True, lived_all_year=False),
        **common.of("dependent_2", **common.HOME, full_time_student=True),
        **common.of("dependent_3", lived_with_you=True, permanently_disabled=False, income_under_limit=False),
        **common.of("dependent_4", **common.HOME), paid_home_cost=True)


def child_released():
    """Head of household for a child on the list whom the other parent claims by Form 8332, with the cost of care."""
    return common.facts(
        common.w2("52000", "5000"), status=common.HEAD, kids=[common.child()], married_at_year_end=False, child_care=True,
        paid_home_cost=True, **common.NUMBERS, **common.NO_HELP, **common.of(
            "dependent_1", lived_with_you=True, can_be_claimed=False, released_to_other_parent=True, ssn_valid_for_work=True,
            care_expenses=D(3000), care_paid_to_family=D(0)))


def married_head(wages, *more, **answers):
    """Beside a spouse who is a nonresident: the household is the filer's, and the limits are those of a married person."""
    boxes = {f"b{box}": amount for box, amount in {"5": wages, "6": f"{int(wages) * 0.0145:.2f}"}.items()}
    return common.facts(
        common.w2(wages, "25000", **boxes), *more, status=common.HEAD, kids=[common.child()], married_at_year_end=True,
        paid_home_cost=True, apart_last_six_months=False, separated_from_spouse=False, **{
            **common.SEPARATE, **common.NUMBERS, **common.BANK, **common.of("each", 1, **common.HOME),
            "spouse.resident_all_year": False, "sales_adjustments": False, "sold_employer_stock": False, "foreign_trust": False,
            **answers})


def lower_limits():
    """A loss of 1,500 at most, 125,000 on Forms 8959 and 8960, half of the limit for state taxes, and Schedule A."""
    return married_head("150000", common.sale(-5000), common.form("1099-INT", b1="20000"),
                        itemizable_items="a home", mortgage_fully_deductible=True,
                        itemized_amounts={"real_estate_tax": D(28000), "mortgage_interest": D(12000)})


def older_spouse():
    """Form 1040, 12d: the boxes for the spouse of a head of household, who has no income and files no return."""
    return married_head("60000", **{
        "spouse_no_income_not_filing": True, "spouse.birth_date": date(1955, 1, 1), "spouse.blind": True,
        "spouse.claimed_as_dependent": False})


def spouse_abroad_itemizes():  # 12b and a zero on 12e, for a head of household
    return married_head("60000", spouse_itemizes=True)


def real_estate_fund():  # Form 8995
    return common.facts(common.w2("110000", "15000"), common.form("1099-DIV", b1a="900", b1b="250", b5="500"),
                        dividend_adjustments=False)


def shares_from_the_employer():
    """Form 8949, column (f): B for a cost that the broker told the IRS without the pay, BW with a wash sale too, W alone, and
    nothing where the cost on the paper is only a wrong one that the IRS has not."""
    given = common.facts(
        common.w2("110000", "15000"), common.sale(6000, long=False), common.sale(300, long=False, **{"1g": "100"}),
        common.sale(-400, long=False, **{"1a": "10 sh Other Inc", "1g": "100"}), common.sale(3000, long=False, reported=False),
        sales_adjustments=False, sold_employer_stock=True)
    for id_, cost, pay in (("d1", 25000, 25000), ("d2", 24000, 24000), ("d4", 23000, 23000)):
        given.answers |= {f"{id_}.share_source": "rsu", f"{id_}.adjusted_cost": D(cost), f"{id_}.taxed_as_pay": D(pay)}
    given.answers |= {"d2.replacement_shares": [{"day": "2025-05-20", "shares": "1"}], "d2.replacement_in_ira": False,
                      "d1.split_in_the_year": False, "d3.share_source": "own_money"}
    return given


def lots_and_a_smaller_wash_sale():
    """A total of many lots with code M, and a sale of 10 shares of which one was replaced. By the broker's cost of 20,000 the loss
    was 400 and box 1g has 400; by the right cost of 20,100 it is 500, and a tenth of it does not count."""
    given = common.facts(
        common.w2("110000", "15000"), common.sale(-400, long=False, **{"1g": "400"}),
        common.sale(3000, long=False, reported=False, **{"1b": "VARIOUS", "1c": "VARIOUS"}),
        sales_adjustments=False, sold_employer_stock=True)
    given.answers |= {f"{id_}.{name}": said for id_, cost, pay in (("d1", 20100, 20100), ("d2", 23000, 23000)) for name, said in {
        "share_source": "rsu", "adjusted_cost": D(cost), "taxed_as_pay": D(pay)}.items()}
    given.answers |= {"d1.replacement_shares": [{"day": "2025-05-20", "shares": "1"}], "d1.replacement_in_ira": False,
                      "d1.split_in_the_year": False, "d2.loss_in_a_lot": False}
    return given


def nonresident_overtime():  # Schedule 1-A beside Form 1040-NR
    return abroad.facts("Brazil", abroad.w2(b1="60000", b2="7000"), other_items=["overtime_pay"], qualified_overtime=D(4000),
                        ssn_valid_for_work=True)


def gift_from_abroad():  # Form 3520, in an envelope of its own
    return common.facts(common.w2("110000", "15000"), other_items=["gift_from_abroad"])


RETURNS = {make.__name__: make for make in (
    care_and_more, three_students, own_studies, high_income, five_children, accounts_abroad, savings_abroad, many_payers, long_words,
    paid_by_somebody_long, head_and_married, alone, spouse_abroad, widowed, child_of_the_other_parent, scholar, trainee,
    beyond_the_limits, many_visits, scholar_before, two_changes, days_only, days_unknown, another_status, visa_waiver,
    well_paid, here_before, never_here, canadian, korean, two_treaty_rows, two_residencies, green_card, spouse_itemizes,
    one_can_be_claimed, small_account_abroad, three_children, small_wages, young_student, not_the_first_credit, surviving,
    short_and_long, sales_of_two_kinds, twelve_sales, another_rate, wages_and_dividends, scholar_again, dual_treaty_rate,
    card_after_the_year, bitcoin_by_a_broker, supported_by_several, not_every_one_a_dependent, child_released, lower_limits,
    older_spouse, spouse_abroad_itemizes, real_estate_fund, shares_from_the_employer,
    lots_and_a_smaller_wash_sale, nonresident_overtime, gift_from_abroad)}


# ── amended returns ──────────────────────────────────────────────────────────
PAID = [TaxPayment(kind="with_return", amount=215, paid_on=date(2026, 4, 10))]


def history(refund=None, paid=(), **more):
    return FilingHistory(**{**filed_before.PLAIN, "refund_received": refund, **more}, payments=list(paid))


def withholding():
    """Line 25a says 6,200 and the Form W-2 6,800: 600 back."""
    given = filed_before.facts()
    return given, filed_before.filed(**filed_before.as_computed(given, **filed_before.WRONG_WITHHOLDING)), history(paid=PAID)


def state_tax_limit():
    """Schedule A with the limit of the years before, 10,000. 180,000 - 22,000 = 158,000."""
    given, _ = filed_before.itemized()
    done = compute_return(given)
    tax = calc.tax_from_taxable_income(158000, "single", YEAR).tax
    was = {line: found.amount for line, found in done.forms["sched_a"].items()} | {"5e": 10000, "7": 10000, "17": 22000}
    wrong = filed_before.filed(schedules={"sched_a": was}, **filed_before.as_computed_lines(
        done, l12e=22000, l14=22000, l15=158000, l16=tax, l18=tax, l22=tax, l24=tax, l34=0, l35a=0, l37=tax - 30000))
    return given, wrong, history(paid=[TaxPayment(kind="with_return", amount=tax - 30000, paid_on=date(2026, 4, 10))])


def head_of_household():
    """Filed as single and without the child. 68,000 - 15,750 = 52,250: 6,415 of tax."""
    given = common.facts(
        common.w2("68000", "9000"), status=common.HEAD, kids=[common.child()], married_at_year_end=False, **common.NUMBERS,
        **common.EIC, **common.of("each", 1, **common.HOME, lived_with_you_in_us=True))
    lines = {"1a": 68000, "1z": 68000, "9": 68000, "11a": 68000, "11b": 68000, "12e": 15750, "14": 15750, "15": 52250,
             "16": 6415, "18": 6415, "22": 6415, "24": 6415, "25a": 9000, "25d": 9000, "33": 9000, "34": 2585, "35a": 2585}
    return given, filed_before.filed(**{f"l{line}": amount for line, amount in lines.items()}), history(refund=2585)


def sales_as_before(read=("sched_d", "f8949"), *more):
    """A gain of 500, right on both returns, and 600 of withholding left out. ``read``: the forms known with their boxes."""
    given = common.facts(common.w2("68000", "6800"), common.sale(500, reported=False), *more,
                         sales_adjustments=False, sold_employer_stock=False)
    done = compute_return(given)
    owed = done.forms["f1040"]["24"].amount - 6200
    lines = filed_before.as_computed_lines(done, l25a=6200, l25d=6200, l33=6200, l34=0, l35a=0, l37=owed)
    same = {form: {n: line.amount for n, line in done.forms[form].items()} for form in read}
    was = filed_before.filed(schedules=same, **lines)
    for form in read:
        was.forms[form].boxes = {field.line: FiledBox(checked=field.line in done.boxes[form], how="field")
                                 for field in federal_pack(form, YEAR).fields if field.type == "checkbox"}
    return given, was, history(paid=[TaxPayment(kind="with_return", amount=owed, paid_on=date(2026, 4, 10))])


def applied():
    """285 too much, of which 185 came back and 100 went to the next year."""
    given = filed_before.facts()
    lines = filed_before.as_computed(given, l25a=6700, l25d=6700, l33=6700, l34=285, l35a=185, l36=100)
    return given, filed_before.filed(**lines), history(refund=185)


def adjusted():
    """The IRS had already found 100 of the 600, and sent them."""
    given, wrong, _ = withholding()
    lines = {**dict.fromkeys(("4a", "4b", "7", "10", "13", "14", "15"), 0), "1": 68000, "2": 15750, "6": 6415, "12": 6300}
    return given, wrong, history(refund=100, paid=PAID, irs_changed=True, irs_adjusted=IrsAdjusted(
        total_tax=6415, total_payments=6300, owed=115, columns=lines))


def gain_and_wages():
    """10,000 of wages left out, on a return with a long-term gain of 500: another tax, by the gains worksheet."""
    was, given = (common.facts(common.w2(wages, "9000"), common.sale(500, reported=False),
                               sales_adjustments=False, sold_employer_stock=False)
                  for wages in ("58000", "68000"))
    done = compute_return(was)
    return given, filed_before.filed(**filed_before.as_computed_lines(done)), history(refund=done.outcome.amount)


def low_income():
    """2,000 of wages left out by somebody who has no taxable income either way, and a smaller earned income credit."""
    alone_ = {"ssn_valid_for_work": True, **common.EIC}
    was, given = (common.facts(common.w2(wages, "400"), **alone_) for wages in ("10000", "12000"))
    done = compute_return(was)
    return given, filed_before.filed(**filed_before.as_computed_lines(done)), history(refund=done.outcome.amount)


def another_line():
    """900 of interest that stood on the line for dividends: no line of Form 1040-X changes."""
    given = common.facts(common.w2("68000", "9000"), common.form("1099-INT", b1="900"), foreign_trust=False,
                         interest_adjustments=False)
    done = compute_return(given)
    was = filed_before.filed(**filed_before.as_computed_lines(done, l2b=0, l3b=900))
    return given, was, history(refund=done.outcome.amount)


def credit_left_out(line="27a"):
    """The earned income credit of a parent. ``line`` 25a: right on that return, and 100 of withholding left out."""
    given = common.facts(
        common.w2("20000", "500"), status=common.HEAD, kids=[common.child()], married_at_year_end=False, **common.NUMBERS,
        **common.EIC, **common.of("each", 1, **common.HOME, lived_with_you_in_us=True))
    done = compute_return(given)
    left_out = {"27a": done.forms["f1040"]["27a"].amount, "25a": 100}[line]
    changed = {"27a": ("27a", "32", "33", "34", "35a"), "25a": ("25a", "25d", "33", "34", "35a")}[line]
    lines = filed_before.as_computed_lines(done, **{
        f"l{name}": done.forms["f1040"][name].amount - left_out for name in changed})
    return given, filed_before.filed(status="hoh", **lines), history(refund=lines["l35a"])


def less_withheld(given, status):
    """The return as it is right, but for 100 of withholding that was left out."""
    done = compute_return(given)
    lines = {f"l{line}": done.forms["f1040"][line].amount - 100 for line in ("25a", "25d", "33", "34", "35a")}
    return given, filed_before.filed(status=status, **filed_before.as_computed_lines(done, **lines)), history(
        refund=lines["l35a"])


def children_before():
    return less_withheld(five_children(), "mfj")


def apart_before():
    return less_withheld(alone(), "mfs")


def surviving_before():
    return less_withheld(surviving(), "qss")


def students_before():
    return less_withheld(own_studies("60000"), "single")


def credits_taken_away():
    """300 of the premium tax credit, 40 for fuel, 60 of a Form 2439 and 120 for an adoption, which the facts know nothing
    of."""
    given = filed_before.facts()
    lines = filed_before.as_computed(given, l30=120, l31=400, l32=520, l33=7320, l34=905, l35a=905)
    return given, filed_before.filed(schedules={"sched_3": {"9": 300, "12": 40, "13a": 60, "14": 60, "15": 400}},
                                     **lines), history(refund=905)


def with_an_extension(owed=True):
    """1,000 paid with Form 4868, and 600 of withholding left out. ``owed``: with two employers that took too much Social
    Security tax between them, and tax to pay; else a refund."""
    wages = [common.w2("120000", "20000")] * 2 if owed else [common.w2("68000", "6800")]
    given = common.facts(*wages, extension="until October", extension_paid=D(1000))
    done = compute_return(given)
    lines = {name: line.amount for name, line in done.forms["f1040"].items()}
    left_out = {**dict.fromkeys(("25a", "25d", "33"), -600), **({"37": 600} if owed else {"34": -600, "35a": -600})}
    was = filed_before.filed(
        schedules={"sched_3": {name: line.amount for name, line in done.forms["sched_3"].items()}},
        **{f"l{name}": amount + left_out.get(name, 0) for name, amount in lines.items()})
    if not owed:
        return given, was, history(refund=lines["35a"] - 600)
    return given, was, history(paid=[TaxPayment(kind="with_return", amount=lines["37"] + 600, paid_on=date(2026, 10, 1))])


def extension_and_refund():
    return with_an_extension(owed=False)


def much_to_explain():
    return *withholding(), "Because of this. " * 200


def nonresident_return():
    given = student()
    done = compute_return(given)
    lines = {f"l{line}": found.amount for line, found in done.forms["f1040nr"].items()}
    owed = lines["l24"] - 4000
    wrong = filed_before.filed(form="1040-NR", **{**lines, "l25a": 4000, "l25d": 4000, "l33": 4000, "l34": 0, "l35a": 0,
                                                  "l37": owed})
    return given, wrong, history(paid=[TaxPayment(kind="with_return", amount=owed, paid_on=date(2026, 4, 10))])


def treaty_missed():
    """A student from China who had sent Form 1040-NR without the exemption of Article 20: 5,000 of 30,000."""
    def year(claim):
        return abroad.facts("China", abroad.w2(b1="30000", b2="2500", b16="30000", b17="900"), treaty_exemption=claim)

    lines = {f"l{line}": found.amount for line, found in compute_return(year("do_not_claim")).forms["f1040nr"].items()}
    return year("claim"), filed_before.filed(form="1040-NR", **lines), history(
        paid=[TaxPayment(kind="with_return", amount=lines["l37"], paid_on=date(2026, 4, 10))])


def wrong_form():
    """A nonresident who had sent Form 1040 with its standard deduction: 40,000 - 15,750 = 24,250, tax 2,675."""
    lines = {"1a": 40000, "1z": 40000, "9": 40000, "11a": 40000, "11b": 40000, "12e": 15750, "14": 15750, "15": 24250,
             "16": 2675, "18": 2675, "22": 2675, "24": 2675, "25a": 4500, "25d": 4500, "33": 4500, "34": 1825, "35a": 1825}
    return student(), filed_before.filed(**{f"l{line}": amount for line, amount in lines.items()}), history(refund=1825)


def back_to_form_1040():
    """Form 1040-NR from a resident: 68,000 - 2,000 = 66,000, tax 9,440, of which 6,800 were withheld."""
    given = filed_before.facts().model_copy(update={"residency": Residency(
        status="resident", result={"target_year": YEAR, "definitive": True, "return_form": "1040"})})
    lines = {"1a": 68000, "1z": 68000, "9": 68000, "11a": 68000, "11b": 68000, "12": 2000, "14": 2000, "15": 66000,
             "16": 9440, "18": 9440, "22": 9440, "24": 9440, "25a": 6800, "25d": 6800, "33": 6800, "37": 2640}
    return given, filed_before.filed(form="1040-NR", **{f"l{line}": amount for line, amount in lines.items()}), history(
        paid=[TaxPayment(kind="with_return", amount=2640, paid_on=date(2026, 4, 10))])


AMENDED = {make.__name__: make for make in (
    withholding, state_tax_limit, head_of_household, sales_as_before, applied, adjusted, gain_and_wages, low_income,
    another_line, credit_left_out, credits_taken_away, with_an_extension, extension_and_refund, much_to_explain,
    nonresident_return, treaty_missed, wrong_form, back_to_form_1040, children_before, students_before, apart_before,
    surviving_before)}
EVERY = [*COMPUTED, *RETURNS, *AMENDED]


@lru_cache
def material(name):
    """(goal, facts, the calculator's return, more arguments)."""
    if name in AMENDED:
        given, was, told, *said = AMENDED[name]()
        found = filed_before.run(was, given, told)
        draft = amendment_draft(found, was, told)
        assert draft.missing == []
        return "amend", given, found.computed, {"amendment": draft, "filed": was, "explanation": said[0] if said else None}
    if name in RETURNS:
        given = RETURNS[name]()
        given, told = given if isinstance(given, tuple) else (given, None)
        return "file", given, compute_return(given), {"profile": told}
    with tempfile.TemporaryDirectory() as folder:
        found, _, ws = hand_cases.settle(hand_cases.load(name), Path(folder))
        return "file", found.facts, compute_return(found.facts), {"profile": Profile.model_validate(ws.load_profile())}


def packet(name, said=None, *, by_hand=(), **more):
    goal, given, done, arguments = material(name)
    return build_packet(goal, given, done, paper=PaperAnswers(answers=said or {}, by_hand=list(by_hand)),
                        **{**arguments, **more})


PLACE = {"name": "Example College", "address": "1 College Road, Springfield, IL 62704-1234"}
ANSWERS = {
    "relationship_word": "Cousin", "tax_residence": "Brazil", "visa_on_last_day": "H-4", "passport_country": "Brazil",
    "services_described": "Software engineer", "arrived_to_study_on": "2023-08-20", "spouse_died_on": "2025-06-30",
    "green_card_steps_explained": "My employer filed Form I-140 in 2025.",
    "change_reason": "My employer corrected my Form W-2.",
    "foreign_account_countries": [{"country": "Brazil"}, {"country": "Japan"}],
    "schools": [{**PLACE, "form_1098t": True, "form_1098t_before": False}],
    "other_citizenships": [{"country": "Portugal"}], "last_return": [{"year": 2024, "form": "1040-NR"}],
    "visa_changes": [{"before": "F-1", "after": "H-4", "on": "2025-04-01"}],
    "visits": [{"entered": "2024-08-01", "departed": "2025-02-01"}, {"entered": "2025-03-01"}],
    "last_entry": [{"visa": "F-1", "entered": "2024-08-20"}],
    **dict.fromkeys(("school", "program_director", "teaching_institution"), [{**PLACE, "phone": "(217) 555-0101"}])}


def later(value, years=1):
    """The same words with each year in them so many later."""
    return json.loads(re.sub(r"\b20\d\d\b", lambda year: str(int(year[0]) + years), json.dumps(value)))


def answer(question):
    """An ordinary answer; to a yes or no question the one with consequences."""
    if question.id == "days_present":
        return [{"year": year, "days": 100} for year in question.params["years"]]
    if question.id == "days_excluded":
        return question.params["between"][0]
    if question.id == "treaty_months_claimed":
        return [{"article": article, "months": 24} for article in question.params["articles"]]
    if question.control == "yes_no":
        return question.id != "regular_commuter"
    return later(ANSWERS[question.id], question.params["year"] - YEAR)


def answered(name, *, make=packet, **more):
    """The packet when nothing is open any more, and the answers. One answer can bring another question."""
    said = {}
    for _ in range(4):
        given = make(name, said, **more)
        still_open = [q for q in given.questions if q.state == "open"]
        if not still_open:
            return given, said
        said |= {q.key: read_paper_answer(q, answer(q)) for q in still_open}
    raise AssertionError([q.key for q in still_open])


# ── reading a packet ─────────────────────────────────────────────────────────
def words(given, key):
    """What stands on a sheet besides figures: {line: words}, and True for a tick."""
    return {line: cell.value for line, cell in given.sheet(key).cells.items() if cell.kind in ("box", "text")}


def ticks(given, key, start=""):
    return {line for line, value in words(given, key).items() if value is True and line.startswith(start)}


def waits(given, key):
    """The places of a sheet that wait for a question or for the pen."""
    return {line: blank.question or blank.by_hand for line, blank in given.sheet(key).blanks.items() if not blank.field}


def details(given, key):
    return {line: blank.field for line, blank in given.sheet(key).blanks.items() if blank.field}


def amounts(given, key):
    return {line: cell.value for line, cell in given.sheet(key).cells.items() if cell.kind in ("amount", "count")}


def by_hand(given):
    return {entry.code: entry for entry in given.by_hand}


def page(given, code):
    return next(each for each in given.statements if each.code == code)


def keys(given):
    return [sheet.key for sheet in given.sheets]


def asked(given, state="open"):
    return {q.key for q in given.questions if q.state == state}


# ── the lists ────────────────────────────────────────────────────────────────
WITH_ROOM = [(pack, year) for year, packs in ROOM.items() for pack in packs]


def test_every_cell_of_every_form_has_one_rule():
    for year, packs in CELL_RULES.items():
        for pack, patterns in packs.items():
            types = {field.line: field.type for field in federal_pack(pack, year).fields}
            names = [name for group in patterns for name in group.split()]
            assert len(names) == len(set(names)), pack
            wanted = {line for line, type_ in types.items() if type_ != "money"}
            fitting = {line: [name for name in names if fnmatchcase(line, name)] for line in types}
            assert {line for line in wanted if len(fitting[line]) != 1} == set(), pack  # none, or two that disagree
            assert [name for name in names if not any(fnmatchcase(line, name) for line in wanted)] == [], pack
            assert cell_rules(year, pack).keys() == wanted


def test_rules_name_only_what_there_is():
    # The details of a person, "" for the one a row is about, and the others, as Personal has them.
    own = dict.fromkeys(("taxpayer", "spouse", ""), {*PersonLine.model_fields, "full"}) | {
        "couple": {"full"}, "address": {*Address.model_fields, "line"},
        "bank": {"routing", "account", "checking", "savings"}}
    all_rules = [rule for packs in CELL_RULES.values() for patterns in packs.values() for rules in patterns.values()
                 for rule in rules]
    assert {rule.what for rule in all_rules if rule.how == "never"} == NEVER_CODES
    for year, packs in CELL_RULES.items():
        lines = {pack: {field.line for field in federal_pack(pack, year).fields} for pack in packs}
        for pack, patterns in packs.items():
            for rule in (rule for rules in patterns.values() for rule in rules):
                known = {"question": PAPER_QUESTIONS, "by_hand": BY_HAND_CODES, "scope": SCOPE_FACTS, "never": NEVER_CODES}
                if rule.how in known:
                    assert rule.what in known[rule.how], (pack, rule)
                elif rule.how == "personal":
                    who, dot, what = rule.what.partition(".")
                    assert what in own[who] if dot else who in Personal.model_fields, (pack, rule)
                    assert set(rule.when.split()) <= {"joint", "separate", "number", "signed", "refund"}
                else:
                    for name in rule.what.split():
                        form, _, line = name.partition(".")
                        if form in lines:
                            assert line in lines[form], (pack, name)
                        else:
                            assert name == "explanation" or re.fullmatch(
                                r"@\w+|(taxpayer|spouse|dependent_\*)?\.\w+", name), (pack, name)


# What only the forms of 2026 ask or need, and what only an amended return does, which there is none of for 2026.
ONLY_2026 = {"citizen_or_work_authorized", "employer_number", "tips_by_employer", "information_on_1040nr"}
OF_A_CHOICE = {"citizenship", "form_w7", "joint_choice"}  # the joint return by choice: test_packet_joint.py
ONLY_AMENDED = {"dependents_changed", "change_reason", "explanation", "tax_year", "amended_return", "dependent_counts"}


def test_all_that_changes_with_the_year_is_there_for_each_year():
    assert CELL_RULES.keys() == {2025, 2026}
    for table in (SEQUENCE, ROOM, _SIZE, _EIC_SEQUENCE, _DOCUMENTS, _PAGES):
        assert table.keys() == CELL_RULES.keys()
    for year, packs in CELL_RULES.items():
        assert SEQUENCE[year].keys() == packs.keys() - {"f1040", "f1040nr", "f1040x"}  # the main forms have no number
        assert _SIZE[year].keys() == ROOM[year].keys() <= packs.keys()
        assert _PAGES[year].keys() == (PAPER_QUESTIONS.keys() | STATEMENT_CODES - {"visits"} | SCOPE_FACTS.keys()) - (
            ONLY_2026 if year == 2025 else ONLY_AMENDED)


def test_every_code_is_used_and_every_form_seen():
    seen = defaultdict(set)
    for name in EVERY:
        first, (full, _) = packet(name), answered(name)
        for given in (first, full, packet(name, by_hand=[q.key for q in first.questions])):
            seen["forms"] |= {sheet.pack for sheet in given.sheets}
            seen["questions"] |= {q.id for q in given.questions}
            seen["pen"] |= {entry.code for entry in given.by_hand}
            seen["pages"] |= {each.code for each in given.statements}
            seen["notes"] |= {note.code for note in given.notes}
            seen["scope"] |= {cell.source.code for sheet in given.sheets for cell in sheet.cells.values()}
    seen["pages"] |= {each.code for each in packet("accounts_abroad", {
        "taxpayer.foreign_account_countries": [{"country": "Brazil"}] * 40}).statements}
    seen["notes"] |= {note.code for note in packet("green_card", {"taxpayer.green_card_steps": False}).notes}
    assert seen["forms"] == CELL_RULES[YEAR].keys()
    assert seen["questions"] == PAPER_QUESTIONS.keys() - ONLY_2026 - OF_A_CHOICE
    assert seen["pen"] == BY_HAND_CODES - ONLY_2026 - OF_A_CHOICE
    assert seen["pages"] == STATEMENT_CODES - OF_A_CHOICE
    assert PACKET_NOTES <= seen["notes"] and not ON_PAPER & seen["notes"]
    assert SCOPE_FACTS.keys() == seen["scope"] - {None}


def blank_of(pack, year=YEAR):
    form = federal_pack(pack, year)
    path = cached_blank_path(form.source_url, form.pdf_sha256)
    if path is None:
        pytest.skip(f"the {year} {form.form} blank is not cached: fetch_blank({form.source_url})")
    return path


@pytest.mark.parametrize("pack, year", [(pack, year) for year, packs in CELL_RULES.items() for pack in packs])
def test_the_sequence_number_is_the_one_printed_on_the_form(pack, year):
    first = federal_pack(pack, year).source_status == "draft"  # the IRS puts a cover before a draft
    text = PdfReader(blank_of(pack, year)).pages[int(first)].extract_text()
    printed = set(re.findall(r"Sequence\s*No\.?\s*(\d+[A-Z]?)", text))
    assert printed == ({SEQUENCE[year][pack]} if pack in SEQUENCE[year] else set())


@pytest.mark.parametrize("pack, year", WITH_ROOM)
def test_words_that_fit_a_cell_here_fit_it_on_paper(pack, year, tmp_path):
    boxes = line_boxes(pack, year, blank=blank_of(pack, year), download=False)
    texts, seen = [line for line, box in boxes.items() if box.type == "text"], set()
    longest, height = {}, _SIZE[year][pack] + 2  # a line of 8 pt takes 10, and one of 9 pt takes 11 where another follows
    for names, (width, lines) in ROOM[year][pack].items():
        own = [line for line in texts if line not in seen and any(fnmatchcase(line, name) for name in names.split())]
        seen |= set(own)
        areas = [boxes[line].rects[0].pdf for line in own]
        assert min(round(right - left, 1) for left, _, right, _ in areas) == width, names
        assert {max(1, int((top - bottom) // height)) for _, bottom, _, top in areas} == {lines}, names
        for line in own:
            count = next(n for n in range(1, 500) if not _fits(year, pack, line, " ".join(["Example"] * (n + 1))))
            longest[line] = " ".join(["Example"] * count)
    assert left_for_the_pen(pack, longest, tmp_path, year) == {}


def on_paper(pack, texts, folder, year=YEAR):
    cells = {line: Cell(kind="text", value=text, source=CellSource(kind="answer")) for line, text in texts.items()}
    sheet = Sheet(key=pack, pack=pack, role="attachment", cells=cells)
    return packet_pdf.typeset(Packet(goal="file", year=year, sheets=[sheet]), folder=folder / "work")


def left_for_the_pen(pack, texts, folder, year=YEAR):
    given = on_paper(pack, texts, folder, year)
    assert packet_pdf.bind(given, stamp=None)
    return {at.line: texts[at.line] for entry in given.packet.by_hand for at in entry.at}


@pytest.mark.parametrize("pack, year", WITH_ROOM)
def test_any_words_up_to_the_limit_of_a_cell_stand_in_it(pack, year, tmp_path):
    """Letters of all widths and the marks at which a line is not broken: "TRUST - CLASS C", "4 ( 5", "O'Neil"."""
    blank_of(pack, year)
    some = random.Random(pack)
    kinds = ["abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "mwMW@%", "0123456789", "-./,;:!?()[]'\"&#",
             "".join(sorted(packet_pdf._LETTERS - {" "}))]

    def word():
        letters, most = some.choices(kinds, [8, 3, 2, 2, 5, 2])[0], some.choice([1, 1, 4, 9, 14])
        return "".join(some.choice(letters) for _ in range(some.randint(1, most)))

    def fill(line):
        text = ""
        while _fits(year, pack, line, longer := f"{text} {word()}".strip()):
            text = longer
        for letter in some.choices("il.,'-ab1", k=20):
            text += letter if _fits(year, pack, line, text + letter) else ""
        return text

    lines = [field.line for field in federal_pack(pack, year).fields if field.type == "text" and any(
        fnmatchcase(field.line, name) for names in ROOM[year][pack] for name in names.split())]
    assert left_for_the_pen(pack, {line: text for line in lines if (text := fill(line))}, tmp_path, year) == {}


def explained(text, folder):
    """The letters of Form 1040-X, Part II, as they stand on the page, and where."""
    blank_of("f1040x")
    given = on_paper("f1040x", {"explanation": text}, folder).sheets["f1040x"]
    box = given.boxes["explanation"]
    left, bottom, right, top = box.rects[0].pdf
    with pdfium.PdfDocument(given.pdf) as document:
        page = document[given.numbers[box.page - 1] - 1].get_textpage()
        return [place for _, place in packet_pdf._places(page) if left < place[1] < right and bottom < place[2] < top]


def test_no_letter_is_wider_than_it_is_counted(tmp_path):
    letters = packet_pdf._LETTERS - {" ", "n"}
    found = explained(" ".join(f"{letter}n" for letter in sorted(letters)), tmp_path)
    wide = {letter: after - x for (letter, x, y), (n, after, below) in zip(found, found[1:]) if (n, below) == ("n", y)}
    assert wide.keys() - {" "} == letters
    assert {letter: x for letter, x in wide.items() if x > _advance(letter) + 0.1} == {}  # places are rounded to 0.1


def test_lines_are_counted_as_the_page_breaks_them(tmp_path):
    """Each mark where a line would end, and each letter that comes out wider than its font says. Whoever breaks a line at
    every blank, and goes by the font, counts one too few in each of these paragraphs."""
    width = ROOM[YEAR]["f1040x"]["explanation"][0] - 6

    def simply(text):
        lines, used = 1, ""
        for word in text.split():
            if used and advance(f"{used} {word}", 8, bold=True) > width:
                lines, used = lines + 1, ""
            used = f"{used} {word}".strip()
        return lines

    def filled(text, lines, *more):
        for each in more:
            while simply(text + each) <= lines:
                text += each
        return text

    line = filled("Example", 1, " Example", "i")
    texts = [filled(f"{line} {mark}Example", 2, " Example", "i") for mark in "-'\"./,;:!?)]}\u00b4\u00b8"]
    for bracket in "([{":
        before = next(line[:n] for n in range(len(line), 0, -1) if simply(f"{line[:n]} {bracket}") == 1)
        texts.append(filled(f"{before} {bracket} Example", 2, " Example", "i"))
    texts += [filled(letter * 3, 1, f" {letter * 3}") for letter in "\u00b2\u00b9\u00b3"]
    assert [_wrapped(text, width) for text in texts] == [simply(text) + 1 for text in texts]
    for some in (texts[n:n + 5] for n in range(0, len(texts), 5)):  # as many as the cell holds
        lines = {y for _, _, y in explained("\n".join(some), tmp_path)}
        assert len(lines) == sum(_wrapped(text, width) for text in some), some


def test_words_in_lines():
    word, gap = (advance(text, 8, bold=True) for text in ("Example", " "))
    for text, width, lines in (
            ("Example", word, 1), ("Example", word - 0.1, 1000), ("Example Example", 2 * word + gap, 1),
            ("Example Example", 2 * word + gap - 0.1, 2), ("Example " * 3, word, 3), ("Example\nExample", 500, 2)):
        assert _wrapped(text, width) == lines, (text, width)
    # A word comes along to the next line with the mark behind it, and an opening bracket with the word behind that.
    both = 2 * word + gap + 0.1
    for text, lines in (("Example Example Example Example", 2), ("Example Example - Example", 3),
                        ("Example Example + Example", 2), ("Example ( Example Example", 3),
                        ("Example < Example Example", 2), ("Example Example 'Example", 1000)):
        assert _wrapped(text, both) == lines, text
    wide = "m" + "\u00b2" * 9
    assert _wrapped(wide, advance(wide, 8, bold=True)) == 1000  # wider than it is said to be


def test_words_a_cell_has_no_room_for():
    assert _fits(YEAR, "f1040", "dependent_1.relationship", "Niece or nephew")
    assert _fits(YEAR, "f8843", "9", "Example " * 20) and not _fits(YEAR, "f8843", "9", "Example " * 30)  # two lines
    assert not _fits(YEAR, "f1040", "dependent_1.relationship", "Grandmother of my first wife")
    assert not _fits(YEAR, "f8843", "9", "W" * 200)  # no place to break it
    # 15 letters are the form's own limit there, and 104 points. These take 80 by the font, and 120 on the page.
    assert [_fits(YEAR, "f1040", "dependent_1.relationship", letter * 15) for letter in ("Y", "\u0178")] == [True, False]
    assert not _fits(YEAR, "sched_oi", "b", "\u4e2d\u56fd")  # letters that the form's font lacks
    assert _fits(YEAR, "f8843", "11.2024", "F") and not _fits(YEAR, "f8843", "11.2024", "F1")  # the form's own limit


def test_every_treaty_claim_and_every_kind_of_income_has_its_words():
    """A country whose treaty exempts wages needs the facts that justify it, or the statement cannot be written."""
    exempt = set()
    for country in list_treaty_countries():
        treaty = load_treaty(country)
        if treaty.student and treaty.student.compensation_limit or treaty.employment_de_minimis:
            exempt.add(country)
    claims = {"china", "korea"} | {"canada"}
    assert _TREATY_FACTS.keys() == claims <= exempt
    kinds = {*nonresident._NEC_CODES.values(), "dividends", "interest"}
    assert kinds == _INCOME_WORDS.keys()
    # The statement for rates is about these kinds, whose rates are all below 30%. For gains there is no lower one, or none
    # is due, and that the calculator refuses.
    for country in list_treaty_countries():
        if "investment_income" in (load_treaty(country).model_extra or {}):
            rates = nonresident.investment_rates(country)
            assert all(getattr(rates, kind).rate is None or getattr(rates, kind).rate < D("0.3") for kind in kinds), country
            assert rates.capital_gains.rate in (0, D("0.3")), country


# ── every return ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", EVERY)
def test_every_packet(name):
    given = packet(name)
    goal, facts, done, arguments = material(name)
    assert (given.goal, given.year, given.facts, given.computed, given.filed) == (
        goal, YEAR, facts, done, arguments.get("filed"))
    as_computed(given)
    if name in COMPUTED:
        assert not any(re.search(rf"\b{person['name']}\b", given.model_dump_json())
                       for person in hand_cases.load(name)["facts"]["people"])


def as_computed(given):
    """The forms, amounts, ticks and words of the calculator, and nothing else of its own."""
    done = given.computed
    own = {"f1040x", "f8843"} | ({"sched_oi"} if any(sheet.role == "statement" for sheet in given.sheets) else set())
    left_out = {form for note in given.notes if note.code == "schedules_not_changed" for form in note.params["forms"]}
    made = {*done.forms, *done.boxes, *done.entries}
    assert set(keys(given)) - own == made - left_out and left_out <= made
    for sheet in given.sheets:
        types = {field.line: field.type for field in federal_pack(sheet.pack, given.year).fields}
        assert {line for line, cell in sheet.cells.items() if types[line] == "money"} == set(amounts(given, sheet.key))
        assert {line for line, cell in sheet.cells.items() if cell.kind == "count"} == (
            sheet.cells.keys() & count_lines(sheet.pack, given.year))
        if sheet.key != "f1040x":
            assert amounts(given, sheet.key) == {line: f.amount for line, f in done.forms.get(sheet.key, {}).items()}
        # Its ticks and words too, but for a place that needs more facts than it looks at.
        assert set(done.boxes.get(sheet.key, ())) - ticks(given, sheet.key) <= {
            "main_home_in_us", "digital_assets.no", "f.yes", "f.no"}
        for line, text in done.entries.get(sheet.key, {}).items():
            assert sheet.cells[line].value == text if line in sheet.cells and line not in ("e", "f.details") else (
                line in sheet.blanks or line in ("e", "f.details"))
    look_at(given)
    in_order(given)
    # By this name return_review.forget_deleted knows that a number for the pen can come from a document.
    assert {what for entry in given.by_hand for what, value in entry.params.items() if type(value) is int} <= {
        "amount", "count", "page"}


def one_thing_less(facts):
    """The facts without an answer, without something the residency was settled on, and without a payer or a box."""
    for key in facts.answers:
        yield key, {"answers": {name: said for name, said in facts.answers.items() if name != key}}
    result = facts.residency.result or {}
    for key in (result.get("inputs") or {}).keys() - {"visa_periods", "days_by_year"}:  # these two are always there
        yield key, {"residency": facts.residency.model_copy(update={
            "result": {**result, "inputs": {**result["inputs"], key: None}}})}
    for i, document in enumerate(facts.documents):
        for box in (None, *document.boxes):
            less = {"payer": ""} if box is None else {"boxes": {n: v for n, v in document.boxes.items() if n != box}}
            yield (i, box), {"documents": [
                each.model_copy(update=less) if each is document else each for each in facts.documents]}


@pytest.mark.parametrize("name, taken", [
    ("rw04_over_100k_worksheet", "first_us_entry"), ("care_and_more", (4, "2_long_term")), ("two_residencies", "stays"),
    ("many_visits", "prior_year_return_form")])
def test_what_the_calculator_does_without_may_be_missing(name, taken):
    goal, facts, _, more = material(name)
    done = {}
    for gone, less in one_thing_less(facts):
        given = facts.model_copy(update=less)
        try:
            done[gone] = compute_return(given)
        except OutOfScope:
            continue
        look_at(build_packet(goal, given, done[gone], paper=PaperAnswers(), **more))
    assert taken in done


def look_at(given):
    """Every cell has its source, every open place its one reason, and both are among the rules of the place."""
    questions, pen = {q.key: q for q in given.questions}, by_hand(given)
    assert len(questions) == len(given.questions) and len(pen) == len(given.by_hand)
    assert pen.keys() <= BY_HAND_CODES and {each.code for each in given.statements} <= STATEMENT_CODES
    signed = ("first_year_choice", "joint_choice") if given.year not in ESTIMATE_YEARS else ()
    assert all(each.signed == (each.code in signed) for each in given.statements)
    for sheet in given.sheets:
        assert sheet.copy_no == (1 if sheet.key == sheet.pack else int(sheet.key.removeprefix(f"{sheet.pack}_")))
        if any((blank.field or "").startswith("bank.") for blank in sheet.blanks.values()):  # for a refund, and only there
            assert sheet.role == "return" and given.goal != "amend" and given.computed.outcome.kind == "refund"
        rules = cell_rules(given.year, sheet.pack)
        types = {field.line: field.type for field in federal_pack(sheet.pack, given.year).fields}
        never = {line for line, found in rules.items() if found[0].how == "never"}
        assert not never & (sheet.cells.keys() | sheet.blanks.keys()) and not sheet.cells.keys() & sheet.blanks.keys()
        for line, cell in sheet.cells.items():
            source = cell.source
            assert source.inputs or source.kind in ("scope", "law") or cell.value == 0, (sheet.key, line)
            assert source.op in ("", *OPS)
            assert all(sum(map(bool, (r.form, r.document_id, r.question))) == 1 for r in source.inputs)
            if types[line] == "money":
                continue
            assert cell.kind == ("box" if types[line] == "checkbox" else "text"), (sheet.key, line)
            assert cell.value is True if cell.kind == "box" else cell.value.strip()
            assert by_a_rule(given, sheet, line, cell, rules[line]), (sheet.key, line, source, rules[line])
            lines = {(ref.form, ref.line) for ref in source.inputs if ref.form}
            if lines and source.kind not in ("scope", "law", "filed"):
                # Of the lines that the rule names, those that have something in them; if none has, all of them.
                named = [name.partition(".") for rule in rules[line] if rule.how in ("calculator", "facts")
                         for name in rule.what.split() if name.partition(".")[0] in CELL_RULES[given.year]]
                named = {(sheet.key if form == sheet.pack else form, name) for form, _, name in named}
                there = {(form, name) for form, name in named if name in given.computed.forms.get(form, {})}
                assert not named or lines == (there or named), (sheet.key, line)
        for line, blank in sheet.blanks.items():
            assert [blank.field, blank.question, blank.by_hand].count(None) == 2
            ways = {(rule.how, rule.what) for rule in rules.get(line, ())}
            if line.partition(".")[0] in ("25", "27") and sheet.key == "f1040x":  # figures: who is counted, before and now
                ways = {("question", "dependents_changed"), ("by_hand", "dependent_counts")}
            if blank.field:
                assert any(rule.how == "personal" and blank.field.endswith(rule.what) for rule in rules[line])
            elif blank.question:
                assert questions[blank.question].state == "open" and ("question", questions[blank.question].id) in ways
                assert CellAt(sheet=sheet.key, line=line) in questions[blank.question].at
            else:
                assert ("by_hand", blank.by_hand) in ways or blank.by_hand in (
                    "not_printed", "not_on_document", "paper_question") or types[line] == "money" and blank.by_hand in (
                    "care_providers", "tips_by_employer")
                assert CellAt(sheet=sheet.key, line=line) in pen[blank.by_hand].at
        fields, left = federal_pack(sheet.pack, given.year).fields, set(sheet.not_asked)
        assert len(left) == len(sheet.not_asked) and left <= types.keys()
        assert not left & (sheet.cells.keys() | sheet.blanks.keys())
        for name in {field.group for field in fields if field.required and field.group}:
            group = {field.line for field in fields if field.group == name}
            assert bool(group & (sheet.cells.keys() | sheet.blanks.keys())) != bool(group & left), (sheet.key, group)
    for_a_page = [all(given.sheet(at.sheet) is None for at in question.at) for question in given.questions]
    assert for_a_page == sorted(for_a_page)  # they come last, as the pages do
    for entry in given.by_hand:
        for at in entry.at:
            if sheet := given.sheet(at.sheet):  # beside something, or it is why the place is empty
                assert entry.code in ("withholding_beside_25d", "india_standard_deduction", "spouse_without_number") or (
                    at.line == "signature" or (at.sheet, at.line) in (
                        ("sched_oi", "a"), ("f8843", "2"), ("f1040x", "explanation")) or (
                        sheet.blanks[at.line].by_hand == entry.code)), at
    for question in given.questions:
        assert question.at and question.citations
        for at in question.at:
            if (sheet := given.sheet(at.sheet)) is None:
                assert at.sheet in {each.code for each in given.statements}
            elif at.line == "top":  # words over the form, where it has no cell
                assert sheet.top.endswith("{}") == (question.state != "answered")
            elif question.state == "open" and (at.line in sheet.blanks or question.id != "other_citizenships"):
                assert questions[sheet.blanks[at.line].question].id == question.id  # a box can wait for both spouses


def by_a_rule(given, sheet, line, cell, rules):
    """Whether a cell comes from where CELL_RULES says that its line comes from."""
    source, questions = cell.source, {q.key: q.id for q in given.questions if q.state == "answered"}
    ways = {(rule.how, rule.what) for rule in rules}
    if source.kind == "scope":
        return ("scope", source.code) in ways and source.citations
    if source.kind == "filed":  # a tick on the front of the return that is amended
        return sheet.pack == "f1040x" or [(r.form, r.line) for r in source.inputs] == [("f1040", line)]
    named = {name for how, what in ways if how in ("calculator", "facts") for name in what.split()}
    for ref in source.inputs:
        if ref.question in questions:
            fine = ("question", questions[ref.question]) in ways
        elif ref.question:
            person, _, what = ref.question.partition(".")
            fine = {ref.question, f".{what}", f"{re.sub(r'[0-9]', '*', person)}.{what}"} & named or (
                ("question", what) in ways or ref.question == "explanation")
        elif ref.document_id:
            fine = f"@{ref.box}" in named
        else:
            form = re.sub(r"^(f\d+)_\d+$", r"\1", ref.form)  # its own copy
            fine = f"{form}.{ref.line}" in named or line == "explanation"
        if not fine:
            return False
    return True


def in_order(given):
    main, statement = ([s.key for s in given.sheets if s.role == role] for role in ("return", "statement"))
    order = keys(given)
    assert len(main) == 1 and order[0] == ("f1040x" if given.goal == "amend" else main[0])
    assert order.index(main[0]) == (given.goal == "amend")
    end = order.index(statement[0]) if statement else len(order)
    for part in (given.sheets[order.index(main[0]) + 1:end], given.sheets[end + 1:]):
        numbers = [(int(re.match(r"\d+", sheet.sequence)[0]), sheet.sequence, sheet.copy_no) for sheet in part]
        assert numbers == sorted(numbers)
        assert all(sheet.sequence == SEQUENCE[given.year][sheet.pack] for sheet in part)


@pytest.mark.parametrize("name", EVERY)
def test_questions_go_when_they_are_answered(name):
    as_answered(name, packet)


def as_answered(name, make):
    first, (full, said) = make(name), answered(name, make=make)
    look_at(full)
    in_order(full)
    # Where somebody lives can settle whether they commute from Mexico.
    assert keys(full) == keys(first) and asked(full) == set() and asked(full, "answered") >= said.keys() - {
        "taxpayer.regular_commuter"}
    for sheet in first.sheets:
        now = full.sheet(sheet.key)
        assert amounts(full, sheet.key) == amounts(first, sheet.key)
        assert {line for line, cell in sheet.cells.items() if now.cells.get(line) != cell} <= (
            {"sched_oi": {"a"}, "f8843": {"2"}}.get(sheet.key, set()))  # another citizenship is added to the first
        assert not any(blank.question for blank in now.blanks.values())
        for question in full.questions:  # what was said stands in each place that waited for it
            places = {at.line for at in question.at if at.sheet == sheet.key}
            if places and question.value not in (False, []):
                empty = places - now.cells.keys() - now.blanks.keys()
                assert empty < places and all(line.endswith((".yes", ".no")) or line == "7b.continued" for line in empty)
    # Whoever would sooner write all of it has one job for it, and nothing is open either.
    pen = make(name, by_hand=[q.key for q in first.questions])
    look_at(pen)
    assert asked(pen) == set() and asked(pen, "by_hand") == asked(first)
    if first.questions:
        entry = by_hand(pen)["paper_question"]
        assert sorted(entry.params["questions"]) == sorted(asked(first))  # each once
        assert entry.needed == (pen.year not in ESTIMATE_YEARS and any(not q.optional for q in first.questions))


# What stands in the packet instead of the note.
SETTLED = {
    "schedule_oi_open": "sched_oi", "form_8843_goes_with_it": "f8843",
    "first_year_choice_statement_needed": "first_year_choice", "treaty_statement_for_w2_wages": "treaty_wages",
    "schedule_eic_needed": "schedule_eic",
    "care_provider_needed": "care_providers", "care_statement_needed": "care_persons_statement",
    "dependents_statement_needed": "dependents_statement", "form_2120_needed": "form_2120", "form_8938_due": "form_8938", "school_details_needed": "schools",
    "vehicle_number_needed": "vehicle_number", "dual_status_statement_withholding": "withholding_beside_25d",
    "main_home_not_answered": "main_home_in_us", "list_of_lots_needed": "list_of_lots",
    "wash_sale_smaller_than_box_1g": "share_cost"}
SETTLED_2026 = {
    "employer_number_needed": "employer_number", "tips_by_employer_needed": "tips_by_employer",
    "work_authorization_not_answered": "citizen_or_work_authorized"}


def test_a_note_of_the_calculator_that_the_packet_settles():
    """It asks for a sheet, a page or a job, and that is in the packet instead."""
    assert SETTLED.keys() | SETTLED_2026.keys() == ON_PAPER
    assert settled_in(map(packet, [*COMPUTED, *RETURNS])) == SETTLED.keys()


def settled_in(packets):
    seen = set()
    for given in packets:
        there = {*keys(given), *by_hand(given), *(q.id for q in given.questions), *(each.code for each in given.statements)}
        came = (given.facts.residency.result or {}).get("inputs", {}).get("first_us_entry") or ""
        if came > f"{given.year}-07-02":  # less than half of the year was left, so nobody is asked about the main home
            there.add("main_home_in_us")
        for note in given.computed.notes:
            if note.code in ON_PAPER:
                assert (SETTLED | SETTLED_2026)[note.code] in there, note.code
                seen.add(note.code)
            else:
                assert note in given.notes
    return seen


# ── a resident's return, place by place ──────────────────────────────────────
NAMES = {"name.first": "taxpayer.first", "name.last": "taxpayer.last", "identifying_number": "taxpayer.tax_id"}
SPOUSE = {"spouse.first_name": "spouse.first", "spouse.last_name": "spouse.last",
          "spouse.identifying_number": "spouse.tax_id"}
WHERE = {f"mailing_address.{part}": f"address.{part.removesuffix('_code')}" for part in (
    "street", "apt", "city", "state", "zip", "foreign_country", "foreign_province", "foreign_postal_code")}
SIGNER = {"occupation": "taxpayer.occupation", "identity_protection_pin": "taxpayer.ip_pin", "phone": "phone",
          "email": "email"}
SPOUSE_SIGNS = {"spouse.occupation": "spouse.occupation", "spouse.identity_protection_pin": "spouse.ip_pin"}
BANK = {"35b": "bank.routing", "35c.checking": "bank.checking", "35c.savings": "bank.savings", "35d": "bank.account"}
DIGITAL = dict.fromkeys(("digital_assets.yes", "digital_assets.no"), "taxpayer.digital_assets")


def test_a_return_with_one_form_w2():
    given = packet("rw01_single_68000")  # a refund
    assert keys(given) == ["f1040"] and given.statements == given.notes == []
    assert words(given, "f1040") == {"filing_status.single": True, "main_home_in_us": True}
    assert waits(given, "f1040") == DIGITAL | {"presidential_campaign.you": "taxpayer.presidential_fund"}
    assert details(given, "f1040") == NAMES | WHERE | BANK | SIGNER
    signature, = given.by_hand
    assert (signature.code, signature.params, signature.needed) == ("signature", {"people": ["taxpayer"], "page": 2}, True)
    assert signature.at == [CellAt(sheet="f1040", line="signature")]
    # Three dollars for the fund: a "no" leaves the box empty, and it is settled.
    yes, no = (packet("rw01_single_68000", {"taxpayer.presidential_fund": said}) for said in (True, False))
    assert "presidential_campaign.you" in ticks(yes, "f1040") and asked(yes) == asked(no) == {"taxpayer.digital_assets"}
    assert words(no, "f1040") == words(given, "f1040") and waits(no, "f1040") == DIGITAL


def test_the_question_about_digital_assets():
    """"You must answer 'Yes' or 'No'" (i1040 p. 16). A list that nobody ticked anything in is no answer: its own words leave
    out what is on a document, and a sale by a broker or pay in them on a Form W-2 is a "Yes"."""
    key = "taxpayer.digital_assets"
    for name, form in (("bitcoin_by_a_broker", "f1040"), (CHINA, "f1040nr"), ("withholding", "f1040")):
        assert "digital_assets.no" in material(name)[2].boxes[form]  # what the calculator makes of that list
        given = packet(name)
        assert waits(given, form).items() >= DIGITAL.items() and not ticks(given, form, "digital_assets")
        for said, box in ((True, "digital_assets.yes"), (False, "digital_assets.no")):
            now = packet(name, {key: said})
            assert ticks(now, form, "digital_assets") == {box}
            assert [ref.question for ref in now.sheet(form).cells[box].source.inputs] == [key]
            # What was sold or received has to be among the figures too, and nothing here can see whether it is.
            assert ("digital_assets_in_figures" in {note.code for note in now.notes}) == said
    # One answer for both forms of a year with two residencies, and one for both spouses.
    both = packet("two_residencies", {key: False})
    assert all(ticks(both, form, "digital_assets") == {"digital_assets.no"} for form in ("f1040", "f1040nr"))
    for name, joint in (("care_and_more", True), ("alone", False)):
        assert [q.params for q in packet(name).questions if q.id == "digital_assets"] == [{"year": YEAR, "joint": joint}]


def test_a_joint_return_has_two_signers_and_no_bank_without_a_refund():
    given = packet("rc01_joint_interest_below_threshold")  # tax is owed
    assert details(given, "f1040") == NAMES | SPOUSE | WHERE | SIGNER | SPOUSE_SIGNS
    assert by_hand(given)["signature"].params["people"] == ["taxpayer", "spouse"]
    assert waits(given, "f1040") == DIGITAL | {
        "presidential_campaign.you": "taxpayer.presidential_fund",
        "presidential_campaign.spouse": "spouse.presidential_fund"}
    # The box for the main home is for both of them.
    asks = {f"{person}.main_home_in_us" for person in ("taxpayer", "spouse")}
    assert asks <= asked(packet("care_and_more"))
    for one, other in ((True, True), (True, False), (False, True)):
        said = dict(zip(sorted(asks), (one, other)))
        assert ("main_home_in_us" in ticks(packet("care_and_more", said), "f1040")) == (one and other)
    assert asks - asked(packet("care_and_more", {"taxpayer.main_home_in_us": True})) == {"taxpayer.main_home_in_us"}


def test_the_box_for_the_main_home_needs_more_than_half_of_the_year():
    assert packet("rc07_eic_one_child").sheet("f1040").cells["main_home_in_us"].source.inputs[0].question == (
        "dependent_1.lived_with_you_in_us")  # it is where the child lived with the parent
    came = packet("ds08_first_year_choice_w2_only")  # on September 15
    assert "main_home_in_us" not in came.sheet("f1040").cells | came.sheet("f1040").blanks
    # From July 2 on it is 183 days of 365, and from July 3 on 182. Who has been here for long may not have said since when.
    goal, facts, done, _ = material("care_and_more")
    for day, state in (("2025-07-02", "open"), ("2025-07-03", ""), (None, "open")):
        found = residency.classify([period("H-1B", "2020-01-10")], {2025: 365}, YEAR, first_us_entry=day and "2020-01-10")
        who = Residency(status="resident", result={"inputs": {**found.inputs, "first_us_entry": day}})
        came = facts.model_copy(update={"residency": who})
        given = build_packet(goal, came, done, paper=PaperAnswers())
        assert ("taxpayer.main_home_in_us" in asked(given)) == bool(state), day
    # Of two spouses each has to say it, also with a child at home here: it may have lived with one of them.
    home = {f"{person}.main_home_in_us": True for person in ("taxpayer", "spouse")}
    child = common.NUMBERS | common.of("each", 1, **common.HOME, lived_with_you_in_us=True)
    for said, ticked in ((home, True), (home | {"spouse.main_home_in_us": False}, False), ({}, False)):
        couple = common.facts(common.w2("68000", "7000"), status=common.JOINT, kids=(common.child(),), **child, **said)
        done = compute_return(couple)
        given = build_packet("file", couple, done, paper=PaperAnswers())
        assert ("main_home_in_us" in done.boxes["f1040"], "main_home_in_us" in ticks(given, "f1040")) == (ticked, ticked)
        assert asked(given) & set(home) == (set() if said else set(home))


def test_dependents():
    given = packet("five_children")
    assert {line: text for line, text in words(given, "f1040").items() if "relationship" in line} == {
        "dependent_1.relationship": "Foster child", "dependent_2.relationship": "Niece or nephew",
        "dependent_3.relationship": "Ward"}
    assert waits(given, "f1040")["dependent_4.relationship"] == "dependent_4.relationship_word"  # too long as it was typed
    # Row (5)(b) with an answer from another day: this income is too high for the credit that asks for it.
    assert ticks(given, "f1040", "dependent_1") == {"dependent_1.lived_with_you", "dependent_1.lived_with_you_in_us",
                                                    "dependent_1.child_tax_credit"}
    assert ticks(given, "f1040", "dependent_2") == {"dependent_2.lived_with_you", "dependent_2.child_tax_credit"}
    assert {line for line in details(given, "f1040") if line.startswith("dependent_4")} == {
        "dependent_4.first_name", "dependent_4.last_name", "dependent_4.ssn"}
    assert "dependents.more_than_four" in ticks(given, "f1040")
    assert by_hand(given)["dependents_statement"].params == {"count": 1}  # the fifth
    # What a questionnaire offers for all others is no word for the paper.
    goal, facts, done, _ = material("five_children")
    for choice in ("other_relative", "Other relative", "distant_relative"):
        others = [d.model_copy(update={"relationship": choice}) for d in facts.dependents]
        others = build_packet(goal, facts.model_copy(update={"dependents": others}), done, paper=PaperAnswers())
        assert waits(others, "f1040")["dependent_3.relationship"] == "dependent_3.relationship_word"
    said = {"dependent_1.full_time_student": True, "dependent_2.full_time_student": False,
            "dependent_3.permanently_disabled": True, "dependent_4.relationship_word": "Grandniece"}
    now = packet("five_children", said)
    assert ticks(now, "f1040") - ticks(given, "f1040") == {
        "dependent_1.full_time_student", "dependent_3.permanently_disabled"}
    assert words(now, "f1040")["dependent_4.relationship"] == "Grandniece"
    # The calculator asks a student of 19 to 23, and so nobody else has to.
    child = packet("three_students")
    assert {"dependent_1.full_time_student", "dependent_2.full_time_student"} <= ticks(child, "f1040")
    assert {q for q in asked(child) if q.startswith("dependent")} == {
        f"dependent_{i}.{question}" for i in (1, 2) for question in ("permanently_disabled", "schools")}


def test_the_box_for_spouses_who_live_apart():
    """i1040 p. 44: for a separate return, and for a head of household who is married."""
    line, key = "mfs_hoh_lived_apart", "taxpayer.separated_from_spouse"
    assert waits(packet("head_and_married"), "f1040")[line] == key
    assert line in ticks(packet("head_and_married", {key: True}), "f1040")
    assert key not in asked(packet("rc07_eic_one_child"))  # unmarried


def test_the_spouse_of_somebody_who_files_alone():
    """Name and number go on the return; without a number "NRA" goes behind the name (i1040 p. 14)."""
    given = packet("alone")
    assert waits(given, "f1040") == DIGITAL | {
        "spouse.identifying_number": "taxpayer.spouse_has_tax_id", "mfs_hoh_lived_apart": "taxpayer.separated_from_spouse",
        "main_home_in_us": "taxpayer.main_home_in_us", "presidential_campaign.you": "taxpayer.presidential_fund"}
    assert "spouse.first_name" not in details(given, "f1040")
    yes = packet("alone", {"taxpayer.spouse_has_tax_id": True, "taxpayer.separated_from_spouse": True})
    assert details(yes, "f1040").items() >= {
        "filing_status.mfs_spouse_name": "spouse.full", "spouse.identifying_number": "spouse.tax_id"}.items()
    assert "mfs_hoh_lived_apart" in ticks(yes, "f1040")
    no, known = packet("alone", {"taxpayer.spouse_has_tax_id": False}), packet("spouse_abroad")
    for none in (no, known):
        assert details(none, "f1040")["filing_status.mfs_spouse_name"] == "spouse.full"
        assert "spouse.identifying_number" not in details(none, "f1040") | waits(none, "f1040")
        assert by_hand(none)["spouse_without_number"].at == [CellAt(sheet="f1040", line="filing_status.mfs_spouse_name")]
    assert "taxpayer.spouse_has_tax_id" not in asked(known)
    assert "taxpayer.spouse_has_tax_id" in asked(packet("alone", profile=Profile()))
    number = profile(spouse={"tax_id": {"value": "999-88-1234", **TOLD}})
    assert "spouse.identifying_number" in details(packet("alone", profile=number), "f1040")
    # Form 1040-X has one space for this name and that of a child (i1040x p. 6).
    own, entry = common.facts(common.w2("68000", "6800"), status=common.APART, **common.SEPARATE), CellAt(
        sheet="f1040x", line="filing_status.spouse_or_qualifying_person_name")
    was = filed_before.filed(status="mfs", **filed_before.as_computed(own, **filed_before.WRONG_WITHHOLDING))
    for spouse, codes in ((number, set()), (spouse_abroad()[1], {"spouse_without_number"})):
        front = amended(own, was, history(paid=PAID), profile=spouse)
        assert details(front, entry.sheet)[entry.line] == "spouse.full"
        assert ("spouse.identifying_number" in details(front, entry.sheet)) == (not codes)
        assert {code for code, each in by_hand(front).items() if entry in each.at} == codes
    front = amended(*less_withheld(child_of_the_other_parent(), "hoh"))
    assert waits(front, entry.sheet)[entry.line] == "qualifying_child_name"


def test_who_is_no_dependent_has_no_row():
    """i1040 p. 17: the list is of the dependents. Somebody else can stand between them in the questionnaire."""
    given = packet("not_every_one_a_dependent", {"dependent_4.full_time_student": True, "dependent_2.permanently_disabled": True})
    names = {line: field for line, field in details(given, "f1040").items() if line.startswith("dependent_")}
    assert names == {f"dependent_{row}.{line}": f"dependent_{person}.{part}" for row, person in ((1, 2), (2, 4)) for line, part in (
        ("first_name", "first"), ("last_name", "last"), ("ssn", "tax_id"))}
    # Every tick stands in the row of the one it is about.
    assert ticks(given, "f1040", "dependent_1") == {f"dependent_1.{box}" for box in (
        "lived_with_you", "child_tax_credit", "full_time_student", "permanently_disabled")}
    assert "dependent_2.full_time_student" in ticks(given, "f1040") and not {
        q.key for q in given.questions if q.key.startswith(("dependent_1", "dependent_3"))}
    assert [note.params["person"] for note in given.notes if note.code == "not_a_dependent"] == ["dependent_1", "dependent_3"]
    # Five dependents and a friend: the page has room for four, and one is left for the page behind it.
    five = five_children()
    five = five.model_copy(update={"dependents": [*five.dependents, friend()], "answers": {
        **five.answers, "dependent_6.lived_with_you": True, "dependent_6.lived_all_year": False}})
    six = build_packet("file", five, compute_return(five), paper=PaperAnswers())
    assert by_hand(six)["dependents_statement"].params == {"count": 1}


def test_somebody_whom_several_support():
    """Pub. 501 (2025), p. 21: "must attach Form 2120"; "Attachment Sequence No. 114" on that form (Rev. December 2025)."""
    given = packet("supported_by_several")
    entry = by_hand(given)["form_2120"]
    assert (entry.params, entry.at, entry.needed) == ({"people": ["dependent_1", "dependent_2"], "sequence": "114"}, [], True)
    assert "filing_status.single" in ticks(given, "f1040")  # Test 1, i1040 p. 14: such a dependent never opens another one
    assert {"dependent_1.credit_for_other_dependents", "dependent_2.credit_for_other_dependents"} <= ticks(given, "f1040")


def test_the_child_of_a_head_of_household_who_is_no_dependent():
    """i1040 p. 14: "enter the child's name in the entry space" when the qualifying person is a child and no dependent."""
    line = "filing_status.hoh_qss_child_name"
    given = packet("child_released")
    assert details(given, "f1040")[line] == "dependent_1.full" and "qualifying_child_name" not in by_hand(given)
    assert not [name for name in (*words(given, "f1040"), *details(given, "f1040")) if name.startswith("dependent_")]
    assert details(given, "f2441")["qualifying_person_1.first_name"] == "dependent_1.first"  # care counts for this child
    for name in ("not_every_one_a_dependent", "head_and_married", "supported_by_several"):
        assert line not in details(packet(name), "f1040") | waits(packet(name), "f1040")
    assert waits(packet("child_of_the_other_parent"), "f1040")[line] == "qualifying_child_name"  # the list does not say who


def test_the_limits_of_a_married_head_of_household():
    """IRC 1211(b)(1), 164(b)(6)(B), 3101(b)(2)(B) and 1411(b)(2); test_compute_household.py has the figures."""
    given = packet("lower_limits")
    assert [amounts(given, sheet)[line] for sheet, line in (
        ("sched_d", "21"), ("f1040", "7a"), ("sched_a", "5e"), ("f8959", "5"), ("f8960", "14"))] == [
        1500, -1500, 20000, 125000, 125000]
    assert {"capital_loss_limit_while_married", "itemized_limits_while_married", "medicare_tax_limit_while_married",
            "investment_tax_limit_while_married"} <= {note.code for note in given.notes}


def test_the_spouse_of_a_head_of_household_in_the_deduction():
    older = packet("older_spouse")
    boxes = {"12d.spouse_born_before_jan_2_1961": "spouse.birth_date", "12d.spouse_blind": "spouse.blind"}
    assert ticks(older, "f1040", "12") == boxes.keys() and amounts(older, "f1040")["12e"] == 26825  # 23,625 + 2 x 1,600
    for line, question in boxes.items():
        assert {ref.question for ref in older.sheet("f1040").cells[line].source.inputs} == {
            question, "taxpayer.spouse_no_income_not_filing"}
    itemizes = packet("spouse_abroad_itemizes")
    assert ticks(itemizes, "f1040", "12") == {"12b"} and amounts(itemizes, "f1040")["12e"] == 0


def test_dividends_of_real_estate_funds():
    """20% of 500, on Form 1040, line 13a, from Form 8995. Of that form nothing is about a business."""
    given = packet("real_estate_fund")
    assert keys(given) == ["f1040", "f8995"] and given.sheet("f8995").sequence == "55"
    assert (amounts(given, "f1040")["13a"], amounts(given, "f8995")["15"], amounts(given, "f8995")["6"]) == (100, 100, 500)
    assert words(given, "f8995") == {} and details(given, "f8995").keys() == {"name", "identifying_number"}


def test_the_codes_for_shares_from_the_employer():
    """i8949 (2025) p. 8: "enter all the codes that apply in alphabetical order", and "-0- in column (g)" where the cost was not
    reported and stands corrected in column (e)."""
    given = packet("shares_from_the_employer")
    row = "short_term.1.row0{}.{}".format
    first, second = given.sheet("f8949").cells, given.sheet("f8949_2").cells
    assert [[first[row(n, column)].value for column in "defgh"] for n in (1, 2, 3)] == [
        [26000, 20000, "B", -5000, 1000], [20300, 20000, "BW", -3630, -3330], [19600, 20000, "W", 100, -300]]
    assert [second[row(1, column)].value for column in "defgh"] == [23000, 23000, "B", 0, 0]
    # What each amount rests on, and nothing that is not on the paper of the broker.
    def rests(cell):
        return {ref.question or ref.box for ref in cell.source.inputs}
    assert rests(first[row(1, "e")]) == {"1e"} and rests(first[row(1, "g")]) == {
        "1e", "d1.adjusted_cost", "d1.taxed_as_pay"} == {"1e"} | rests(first[row(1, "f")])
    assert rests(first[row(2, "g")]) == {
        "1e", "1g", "d2.adjusted_cost", "d2.taxed_as_pay", "d2.replacement_shares", "d1.split_in_the_year"} == {"1e", "d1.split_in_the_year"} | rests(
        first[row(2, "f")])
    assert rests(first[row(3, "g")]) == {"1g"} == rests(first[row(3, "f")])
    assert rests(second[row(1, "e")]) == {"d4.adjusted_cost", "d4.taxed_as_pay"} == rests(second[row(1, "g")]) - {"1e"}


def test_overtime_beside_form_1040nr():
    given = packet("nonresident_overtime")
    assert keys(given)[:2] == ["f1040nr", "sched_1a"]
    assert amounts(given, "f1040nr")["13c"] == amounts(given, "sched_1a")["38"] == 4000


def test_a_spouse_who_died():
    given = packet("widowed")
    assert by_hand(given)["signature"].params["people"] == ["taxpayer"]
    assert by_hand(given)["surviving_spouse"].at == [CellAt(sheet="f1040", line="signature")]
    said = packet("widowed", {"taxpayer.spouse_died_on": "2025-06-09"})
    assert {line: text for line, text in words(said, "f1040").items() if line.startswith("special")} == {
        "special_processing.deceased": True, "special_processing.spouse_deceased_month": "06",
        "special_processing.spouse_deceased_day": "09", "special_processing.spouse_deceased_year": "2025"}
    # The questionnaire has the year, and another one contradicts it.
    assert "taxpayer.spouse_died_on" in asked(packet("widowed", {"taxpayer.spouse_died_on": "2024-06-09"}))
    apart = packet("alone", profile=profile(spouse_death_year={"value": YEAR, **TOLD}))
    assert "surviving_spouse" not in by_hand(apart) and "taxpayer.spouse_died_on" not in asked(apart)
    assert "surviving_spouse" not in by_hand(packet("widowed", profile=Profile()))
    # In 2026, before the return is filed, is the same (i1040 p. 12). A year earlier there is no joint return.
    for year, dead in ((2026, True), (2027, False)):
        told = packet("widowed", profile=profile(spouse_death_year={"value": year, **TOLD}))
        assert ("surviving_spouse" in by_hand(told)) == dead


def test_names_of_payers_and_of_what_was_sold():
    given = packet("care_and_more")
    assert words(given, "sched_b") == {
        "interest_1.payer": "Payer 2", "dividend_1.payer": "Payer 3", "7a.no": True, "8.no": True}
    assert words(given, "f8949") == {
        "long_term.box.e": True, "long_term.1.row01.a": "10 sh Example", "long_term.1.row01.b": "01/02/2020",
        "long_term.1.row01.c": "06/03/2025"}
    assert given.sheet("f8949").cells["long_term.1.row01.b"].source.inputs[0].box == "1b"
    # A broker need not say what is long-term. Then the dates do, and the box names them.
    bare = common.facts(common.w2("68000", "7000"), common.sale(500, reported=False, **{"2_long_term": False}),
                        sales_adjustments=False, sold_employer_stock=False)
    box = build_packet("file", bare, compute_return(bare), paper=PaperAnswers()).sheet("f8949").cells["long_term.box.e"]
    assert [ref.box for ref in box.source.inputs] == ["1b", "1c"]
    sold = words(packet("rc10_wash_sale"), "f8949")
    assert sold["short_term.1.row01.f"] == "W" and sold["short_term.box.a"] is True  # i8949 p. 10
    days = words(packet("long_words"), "f8949")
    assert [days[f"long_term.1.row0{row}.{column}"] for row in (1, 2) for column in "bc"] == [
        "01/02/2020", "06/03/2025", "VARIOUS", "06/03/2025"]
    # What does not fit is written by hand, never cut.
    for name, sheet, line in (("long_words", "f8949", "long_term.1.row01.a"),
                              ("paid_by_somebody_long", "sched_b", "interest_1.payer")):
        assert waits(packet(name), sheet) == {line: "not_printed"}
        assert by_hand(packet(name))["not_printed"].at == [CellAt(sheet=sheet, line=line)]


def test_countries_of_accounts():
    key = "taxpayer.foreign_account_countries"
    given = packet("accounts_abroad")
    assert ticks(given, "sched_b") == {"7a.yes", "7a.fincen.yes", "8.no"}
    assert waits(given, "sched_b") == {"7b": key, "7b.continued": key}

    def lines(*names):
        now = packet("accounts_abroad", {key: [{"country": name} for name in names]})
        cells = words(now, "sched_b")
        return cells.get("7b"), cells.get("7b.continued"), now.statements

    assert lines("Brazil", "Japan") == ("Brazil, Japan", None, [])
    some = ["Brazil", "Japan", "Portugal", "Switzerland", "Liechtenstein", "South Korea", "Singapore", "Uruguay"]
    first, more, pages = lines(*some)
    assert f"{first}, {more}" == ", ".join(some) and pages == []
    assert not _fits(YEAR, "sched_b", "7b", f"{first}, {more.partition(',')[0]}")  # as many as the first line takes
    first, more, (more_pages,) = lines(*some * 4)
    assert (first, more) == ("See attached statement", None)
    many = packet("accounts_abroad", {key: [{"country": name} for name in some * 4]})
    assert many.sheet("sched_b").cells["7b"].statement == "foreign_accounts"
    assert more_pages.text == ["\n".join(some * 4)] and more_pages.params == {"count": 32}


def test_more_payers_than_rows():
    """The last row stands for a page of our own, which has them with cents. 1,000.00 + 100.00 + 10.00 = 1,110.00, and
    3 x 50.30 = 150.90. Line 2: 13 x 100.40 + 1,110.00 = 2,415.20. Line 6: 14 x 50 + 151 = 851, the rows as printed."""
    given = packet("many_payers")
    cells = given.sheet("sched_b").cells
    assert [cells[line].value for line in ("interest_13.payer", "interest_13.amount", "interest_14.payer", "interest_14.amount", "2",
                                           "dividend_14.amount", "dividend_15.payer", "dividend_15.amount", "6")] == [
        "Payer 13", 100, "See attached statement", 1110, 2415, 50, "See attached statement", 151, 851]
    assert {line for line, cell in cells.items() if cell.statement} == {"interest_14.payer", "dividend_15.payer"}
    (page,) = given.statements
    assert (page.code, page.params, page.signed) == ("more_payers", {"count": 6}, False)
    assert page.text == [
        "Line 1, interest:", "Payer 14 (China): $1,000.00", "Payer 15 (India): $100.00", "Payer 16 (Hong Kong): $10.00", "Total: $1,110.00",
        "Line 5, ordinary dividends:", "Payer 31: $50.30", "Payer 32: $50.30", "Payer 33: $50.30", "Total: $150.90"]
    assert waits(given, "sched_b") == {}


def test_a_bank_whose_name_the_forms_cannot_print():
    """The font of the forms has no Chinese letters: the row waits for the pen, on the page of our own as well."""
    facts = many_payers()
    facts = facts.model_copy(update={"documents": [
        d.model_copy(update={"payer": "中国示例银行"}) if d.id == "d14" else d for d in facts.documents]})
    computed = compute_return(facts)
    given = build_packet("file", facts, computed, paper=PaperAnswers())
    assert by_hand(given)["statement_details"].at == [CellAt(sheet="more_payers", line="payer")]
    assert given.statements[0].text[1].endswith("___: $1,000.00")


def test_care_for_children():
    given = packet("care_and_more")
    # 150,000 less adjustments is over $43,000: 20% (Form 2441, line 8).
    assert words(given, "f2441") == {"8": "20", "22.no": True, "qualifying_persons.more_than_three": True}
    assert details(given, "f2441").items() >= {
        "name": "couple.full", "qualifying_person_1.first_name": "dependent_1.first",
        "qualifying_person_3.ssn": "dependent_3.tax_id"}.items()
    assert by_hand(given)["care_persons_statement"].params == {"count": 4}
    provider = {at.line.removeprefix("care_provider_1.") for at in by_hand(given)["care_providers"].at}
    assert provider == {"name", "address", "tin", "household_employee.yes", "household_employee.no", "amount_paid"}
    # Benefits that paid for all of it leave nothing for Part II, so no rate either.
    goal, facts, *_ = material("care_and_more")
    paid = {key: D(5000) if key == "dependent_1.care_expenses" else D(0)
            for key in facts.answers if key.endswith("care_expenses")}
    given = facts.model_copy(update={"answers": {**facts.answers, **paid}})
    sheet = build_packet(goal, given, compute_return(given), paper=PaperAnswers()).sheet("f2441")
    assert (sheet.cells["12"].value, sheet.cells["25"].value) == (5000, 5000)
    assert not {"3", "8", "9a"} & (sheet.cells.keys() | sheet.blanks.keys())


def test_the_earned_income_of_a_couple_adds_up():
    """Form 2441, lines 4 and 5, are of Form 1040, line 1z, taxed benefits included (i2441 p. 4). 5,000 in box 10 and 1,000
    carried in are 1,000 more than can be left out of the income, and they go to whoever got the benefits: 91,000."""
    goal, facts, done, _ = material("care_and_more")
    ref = lambda each: (each.form, each.line) if each.form else (each.document_id, each.box)  # noqa: E731
    for carried, line_4, more in ((0, 90000, []), (1000, 91000, [("d0", "10"), ("f1040", "1e")])):
        given = facts.model_copy(update={"answers": {**facts.answers, "taxpayer.care_benefits_carried_in": D(carried)}})
        cells = build_packet(goal, given, compute_return(given), paper=PaperAnswers()).sheet("f2441").cells
        assert (cells["4"].value, cells["5"].value) == (line_4, 60000)
        assert [ref(each) for each in cells["4"].source.inputs] == [("d0", "1"), *more]
        assert [ref(each) for each in cells["5"].source.inputs] == [("d1", "1")]  # no benefits, so nothing of line 1e
        assert cells["4"].source.op == ("calculate" if more else "sum_boxes")


def test_the_schools_of_students():
    key, place = "taxpayer.schools", {"name": "Example College", "address": "1 College Road, Springfield, IL 62704"}
    given = packet("own_studies")
    # 90,000 - 85,000 = 5,000 of 10,000: 0.500 on line 6.
    assert words(given, "f8863") == {
        "6.units": "0", "6.decimal": "500", "23.no": True, "24.yes": True, "25.no": True, "26.no": True}
    assert set(waits(given, "f8863").values()) == {key, "school_ein"} and len(by_hand(given)["school_ein"].at) == 9
    # 90,000 - 85,433 = 4,567, and 2,500 x 0.4567 = 1,141.75, a dollar less than with 0.457. So with 800 of the lifetime
    # learning credit, on line 17: 365.36. "Rounded to at least three places", says the form.
    for line, last_year in (("6", False), ("17", True)):
        shrunk = own_studies("85433", finished_four_years=last_year)
        shrunk = build_packet("file", shrunk, compute_return(shrunk), paper=PaperAnswers())
        assert {n: text for n, text in words(shrunk, "f8863").items() if n.startswith(f"{line}.")} == {
            f"{line}.units": "0", f"{line}.decimal": "4567"}
    school = {**place, "form_1098t": True, "form_1098t_before": False}
    now = packet("own_studies", {key: [school, {**school, "name": "Example University"}]})
    assert words(now, "f8863").items() >= {
        "22a.name": "Example College", "22a.address": place["address"], "22a.q2.yes": True, "22a.q3.no": True,
        "22b.name": "Example University"}.items()
    assert len(by_hand(now)["school_ein"].at) == 18
    # A copy each, with Part III about its own student. The lifetime learning credit needs a school's number only with a
    # Form 1098-T (i8863 p. 8), and the student of that copy is the spouse.
    given = packet("three_students")
    assert [details(given, f"f8863{copy}").get("20") for copy in ("", "_2", "_3")] == [
        "dependent_1.full", "dependent_2.full", "spouse.full"]
    assert {at.sheet for at in by_hand(given)["school_ein"].at} == {"f8863", "f8863_2"}
    people = [given.sheet(key).people[""] for key in ("f8863", "f8863_2")]  # whose Part III each one has
    assert len(set(people)) == 2 and all(person.startswith("dependent_") for person in people)
    # "Use additional copies of page 2 as needed for each student" (the form, p. 2): Parts I and II are there once.
    front = [field.line for field in federal_pack("f8863", YEAR).fields if field.field.startswith("Page1[")]
    assert [given.sheet(f"f8863{copy}").not_asked for copy in ("", "_2", "_3")] == [[], front, front]
    assert details(given, "f8863").keys() - details(given, "f8863_2").keys() == {
        "name", "ssn_area", "ssn_group", "ssn_serial"}
    assert next(q for q in given.questions if q.key == "spouse.schools").params["payers"] == ["Payer 1"]
    for now, before, number in ((True, False, True), (False, True, True), (False, False, False)):
        given = packet("three_students", {"spouse.schools": [{**place, "form_1098t": now, "form_1098t_before": before}]})
        assert ("f8863_3" in {at.sheet for at in by_hand(given)["school_ein"].at}) == number


def test_a_further_form_8949_is_one_more_page():
    """The form, p. 1: "complete a separate Form 8949, page 1, for each applicable box". Page 2 says the same of itself."""
    for name, page_, empty in (("sales_of_two_kinds", "short_term", "Page2["), ("twelve_sales", "long_term", "Page1[")):
        given = packet(name)
        assert keys(given)[-2:] == ["f8949", "f8949_2"]
        for key, left in (("f8949", ""), ("f8949_2", empty)):
            sheet = given.sheet(key)
            assert sheet.cells and all(line.startswith(f"{page_}.") for line in sheet.cells)
            assert sheet.not_asked == [field.line for field in federal_pack("f8949", YEAR).fields
                                       if left and field.field.startswith(left)]
        assert details(given, "f8949_2") == (
            {"name": "couple.full", "identifying_number": "taxpayer.tax_id"} if page_ == "short_term" else
            {"page2_name": "couple.full", "page2_identifying_number": "taxpayer.tax_id"})


def test_words_of_the_calculator_that_do_not_fit():
    goal, facts, done, _ = material(CHINA)
    entries = {**done.entries, "sched_oi": {**done.entries["sched_oi"], "treaty_1.country": "\u4e2d\u56fd", "b": ""}}
    given = build_packet(goal, facts, done.model_copy(update={"entries": entries}), paper=PaperAnswers())
    assert waits(given, "sched_oi")["treaty_1.country"] == "not_printed"
    assert waits(given, "sched_oi")["b"] == "taxpayer.tax_residence"  # and no words are none
    look_at(given)


def test_what_has_no_form_or_no_field_is_for_the_pen():
    child = packet("rc07_eic_one_child")
    assert by_hand(child)["schedule_eic"].params == {"sequence": "43"}  # its number stands on the schedule's own face
    assert by_hand(packet("rc15_overtime_and_car_loan"))["vehicle_number"].at == [CellAt(sheet="sched_1a", line="22a.i")]
    assert by_hand(packet("nw02_india_standard_deduction"))["india_standard_deduction"].at == [
        CellAt(sheet="f1040nr", line="12")]
    assert not by_hand(packet("own_studies"))["former_spouse_number"].needed
    assert by_hand(packet("child_of_the_other_parent"))["qualifying_child_name"].at == [
        CellAt(sheet="f1040", line="filing_status.hoh_qss_child_name")]
    unnamed = packet("ni06_capital_gain_183_days_or_more")  # the broker's form does not say what was sold or since when
    assert {at.line for at in by_hand(unnamed)["not_on_document"].at} == {
        "16.row1.a", "16.row1.b", "16.row2.a", "16.row2.b"}


# ── a nonresident's return, item by item ─────────────────────────────────────
CHINA = "nw03b_china_5000_not_on_1042s"  # F-1 since August 20, 2023, never away; 5,000 of 32,000 exempt
DIRECTOR = "Sam Example, 1 College Road, Springfield, IL 62704-1234, (217) 555-0102"
SAID = {f"taxpayer.{question}": said for question, said in {
    "digital_assets": False, "tax_residence": "China", "green_card_applied": False, "us_citizen_before": False,
    "green_card_before": False,
    "last_return": [{"year": 2024, "form": "1040-NR"}], "treaty_months_claimed": [{"article": "20", "months": 17}],
    "treaty_taxed_abroad": False, "treaty_competent_authority": False, "green_card_steps": False,
    "school": ANSWERS["school"],
    "program_director": [{**ANSWERS["school"][0], "name": "Sam Example", "phone": "(217) 555-0102"}],
    "passport_country": "China", "services_described": "Research assistant"}.items()}


def test_a_student_from_china():
    given = packet(CHINA, SAID)
    assert keys(given) == ["f1040nr", "sched_a_nr", "sched_oi", "f8843"] and asked(given) == {"taxpayer.other_citizenships"}
    assert details(given, "f1040nr") == NAMES | WHERE | BANK | SIGNER
    assert words(given, "sched_oi") == {
        "a": "China", "b": "China", "c.no": True, "d1.no": True, "d2.no": True, "e": "F-1", "f.no": True,
        "g.visit_1.entered": "01/01/25",  # here on January 1 and on December 31
        "h.2023": "134", "h.2024": "366", "h.2025": "365", "i.yes": True, "i.details": "2024, Form 1040-NR", "j.no": True,
        "k.no": True, "l2.no": True, "l3.no": True,
        "treaty_1.country": "China", "treaty_1.article": "20", "treaty_1.months_claimed": "17"}
    # Lines 1a to 4a are on Schedule OI (Form 8843, p. 3), all 365 days are left out of the test, and these are the third
    # year's: line 12 asks for more than five.
    assert words(given, "f8843") == {
        "1a": "Information provided on Form 1040-NR", "4b": "365",
        "9": "Example College, 1 College Road, Springfield, IL 62704-1234, (217) 555-0101", "10": DIRECTOR,
        "11.2023": "F", "11.2024": "F", "12.no": True, "13.no": True}
    assert set(by_hand(given)) == {"statement_details", "signature"}


def test_item_l_is_for_an_exemption():
    """"If you are claiming exemption from income tax under a U.S. income tax treaty ... complete (1) through (3)" (Schedule
    OI, item L). A lower rate and India's standard deduction are treaty benefits, and no exemption."""
    both = {"l2.yes", "l2.no", "l3.yes", "l3.no"}
    for name, exempt in ((CHINA, True), ("canadian", True), ("ni02_dividends_treaty_no_withholding", False),
                         ("nw02_india_standard_deduction", False), ("ni01_dividends_30_percent", False)):
        given = packet(name)
        assert (waits(given, "sched_oi").keys() & both) == (both if exempt else set()), name
        assert ({"taxpayer.treaty_taxed_abroad", "taxpayer.treaty_competent_authority"} <= asked(given)) is exempt, name


def test_each_row_of_item_l_has_the_months_of_its_article():
    """Column (c): "the number of months in prior tax years for which you claimed an exemption from U.S. tax based on the
    specified treaty article" (i1040nr p. 46). It is asked once for an article, and that can have two rows."""
    lines = [f"treaty_{i}.months_claimed" for i in (1, 2)]
    question, = (q for q in packet("two_treaty_rows").questions if q.id == "treaty_months_claimed")
    assert question.params["articles"] == ["20"] and question.at == [CellAt(sheet="sched_oi", line=line) for line in lines]
    given = packet("two_treaty_rows", {"taxpayer.treaty_months_claimed": [{"article": "20", "months": 17}]})
    assert [words(given, "sched_oi")[line] for line in lines] == ["17", "17"]
    assert [amounts(given, "sched_oi")[f"treaty_{i}.exempt_amount"] for i in (1, 2)] == [5000, 9000]


def test_a_yes_on_schedule_oi_and_form_8843():
    yes = {f"taxpayer.{question}": True for question in (
        "green_card_applied", "green_card_before", "treaty_taxed_abroad", "treaty_competent_authority", "green_card_steps")}
    given = packet(CHINA, SAID | yes)
    assert {"c.yes", "d1.no", "d2.yes", "l2.yes", "l3.yes"} <= ticks(given, "sched_oi")
    assert "expatriation_rules" in {note.code for note in given.notes}
    assert "competent_authority_letter" in by_hand(given)  # its copy goes along
    assert waits(given, "f8843") == {"14": "taxpayer.green_card_steps_explained"}
    said = {"taxpayer.green_card_steps_explained": "My employer filed Form I-140 in 2025."}
    assert words(packet(CHINA, SAID | yes | said), "f8843")["14"] == said["taxpayer.green_card_steps_explained"]


@pytest.mark.parametrize("name, country, claimed", [
    ("nw03a_china_5000_on_1042s", "China", True),  # exempt wages: Schedule OI, item L
    ("ni02_dividends_treaty_no_withholding", "China", True),  # only the rate, which item L does not have
    ("nw02_india_standard_deduction", "India", True),
    ("ni01_dividends_30_percent", "China", False)])
def test_a_treaty_and_the_country_of_residence(name, country, claimed):
    """A treaty is for the residents of its country. Item B with another one contradicts the claim."""
    def notes(*lives):
        given = packet(name, {"taxpayer.tax_residence": each for each in lives})
        return [note.params for note in given.notes if note.code == "treaty_residence_differs"]

    assert notes("Mozambique") == ([{"treaty": country, "residence": "Mozambique"}] if claimed else [])
    assert notes("People's Republic of China" if country == "China" else country) == notes() == []  # or not said yet


def test_citizenships():
    more = {"taxpayer.other_citizenships": [{"country": "Portugal"}, {"country": "China"}]}
    two = packet(CHINA, more).sheet("sched_oi").cells["a"]
    assert two.value == "China, Portugal" and [ref.question for ref in two.source.inputs] == [
        "taxpayer.citizenship", "taxpayer.other_citizenships"]
    # The first stands there while the question is open, and "none" answers it.
    for said, state in (({}, "open"), ({"taxpayer.other_citizenships": []}, "answered")):
        given = packet(CHINA, said)
        one = given.sheet("sched_oi").cells["a"]
        assert (one.value, [ref.question for ref in one.source.inputs]) == ("China", ["taxpayer.citizenship"])
        assert "taxpayer.other_citizenships" in asked(given, state)
    # Too many for the line: all are written by hand, and not some of them.
    many = [{"country": name} for name in ("Portugal", "Brazil", "Liechtenstein", "Switzerland", "South Korea", "Japan")]
    given = packet(CHINA, {"taxpayer.other_citizenships": many})
    assert "a" not in words(given, "sched_oi") and waits(given, "sched_oi")["a"] == "not_printed"


def test_visits():
    # Only those that reach into the year, and none of somebody who was not here.
    away = student(days=(139, 355, 356), stays=(("2023-08-15", "2024-12-20"), ("2025-01-10", "2025-12-31")))
    away = words(build_packet("file", away, compute_return(away), paper=PaperAnswers()), "sched_oi")
    assert {line: text for line, text in away.items() if line[0] == "g"} == {"g.visit_1.entered": "01/10/25"}
    gone = student(days=(139, 200, 0), stays=None)
    gone = build_packet("file", gone, compute_return(gone), paper=PaperAnswers())
    assert words(gone, "sched_oi")["h.2025"] == "-0-" and "taxpayer.visits" not in asked(gone)
    given = packet("many_visits")
    row = {line: text for line, text in words(given, "sched_oi").items() if line.startswith("g.")}
    assert len(row) == 16 and row["g.visit_1.entered"] == "01/01/25" and row["g.visit_1.departed"] == "01/11/25"
    assert (row["g.visit_8.entered"], row["g.visit_8.departed"]) == ("08/01/25", "08/10/25")
    rest = page(given, "visits")
    assert rest.params == {"count": 3} and rest.text == [
        "Date entered: 09/01/25    Date departed: 09/10/25\nDate entered: 10/01/25    Date departed: 10/10/25\n"
        "Date entered: 11/01/25    Date departed: 11/10/25"]
    entered = {line: day for line, day in words(packet("canadian"), "sched_oi").items() if line.startswith("g.")}
    assert entered == {"g.visit_1.entered": "11/01/25"}  # what came after the year is not on it
    # Without a trip list. Who comes over the border for work has a box instead of the dates (i1040nr p. 45).
    mexico, key = {"taxpayer.tax_residence": "Mexico"}, "taxpayer.visits"
    assert waits(packet("days_only", mexico), "sched_oi")["g.mexico"] == "taxpayer.regular_commuter"
    commutes = packet("days_only", mexico | {"taxpayer.regular_commuter": True})
    assert "g.mexico" in ticks(commutes, "sched_oi") and key not in asked(commutes)
    for none in (mexico | {"taxpayer.regular_commuter": False}, {"taxpayer.tax_residence": "Brazil"}):
        assert asked(packet("days_only", none)) & {"taxpayer.regular_commuter", key} == {key}

    def dates(*rows):
        now = packet("days_only", {"taxpayer.tax_residence": "Brazil", key: rows and [
            dict(zip(("entered", "departed"), row)) for row in rows]})
        return {line: text for line, text in words(now, "sched_oi").items() if line.startswith("g.")}, now

    found, now = dates(("2025-03-01",), ("2024-08-01", "2025-02-01"))
    assert found == {"g.visit_1.entered": "01/01/25", "g.visit_1.departed": "02/01/25", "g.visit_2.entered": "03/01/25"}
    assert [ref.question for ref in now.sheet("sched_oi").cells["g.visit_2.entered"].source.inputs] == [key]
    found, _ = dates(("2024-08-01", "2025-01-01"), ("2025-12-31",))  # one day at each end
    assert found == {"g.visit_1.entered": "01/01/25", "g.visit_1.departed": "01/01/25", "g.visit_2.entered": "12/31/25"}
    twice = student(days=(139, 366, 2), stays=(("2023-08-15", "2025-01-01"), ("2025-12-31", "2025-12-31")))
    twice = words(build_packet("file", twice, compute_return(twice), paper=PaperAnswers()), "sched_oi")
    assert {line: text for line, text in twice.items() if line[0] == "g"} == found
    for elsewhere in (("2024-08-01", "2024-12-20"), ("2026-01-05",)):  # not in this year
        found, now = dates(elsewhere)
        assert found == {} and key in asked(now)


def test_days_of_three_years():
    assert {year: words(packet("scholar"), "sched_oi")[f"h.{year}"] for year in (2023, 2024, 2025)} == {
        2023: "-0-", 2024: "139", 2025: "365"}
    given, key = packet("days_unknown"), "taxpayer.days_present"
    assert waits(given, "sched_oi")["h.2023"] == key
    assert next(q for q in given.questions if q.key == key).params["years"] == [2023]
    for days, words_ in ((139, "139"), (0, "-0-")):
        now = packet("days_unknown", {key: [{"year": 2023, "days": days}, {"year": 2024, "days": 7}]})  # that one is known
        assert words(now, "sched_oi")["h.2023"] == words_ and words(now, "sched_oi")["h.2024"] == "366"
        cells = now.sheet("sched_oi").cells
        assert [cells[f"h.{year}"].source.inputs[0].question for year in (2023, 2024)] == [key, "taxpayer.presence"]
    assert key in asked(packet("days_unknown", {key: [{"year": 2022, "days": 5}]}))


def test_the_visa_and_its_changes():
    assert words(packet("visa_waiver"), "sched_oi")["e"] == "VWP Japan" and "f8843" not in keys(packet("visa_waiver"))
    assert words(packet("scholar"), "sched_oi")["e"] == "J-1"  # the type, without what it is for
    renewed = student(periods=[period("F-1", "2023-08-15", "2024-05-31"), period("F-1", "2024-06-01")])
    renewed = words(build_packet("file", renewed, compute_return(renewed), paper=PaperAnswers()), "sched_oi")
    assert renewed["f.no"] and "f.details" not in renewed  # the same type twice is no change
    changed = words(packet("here_before"), "sched_oi")
    assert changed["f.yes"] and changed["f.details"] == "Changed status from B-2 to F-1 on 08/15/23"
    # "Other" in the questionnaire is no visa.
    assert waits(packet("another_status"), "sched_oi").items() >= {
        "e": "taxpayer.visa_on_last_day", "f.details": "taxpayer.visa_changes"}.items()
    phrase = PAPER_QUESTIONS["visa_on_last_day"].options[0]
    now = words(packet("another_status", {"taxpayer.visa_on_last_day": phrase, "taxpayer.visa_changes": [
        {"before": "F-1", "after": "B-2", "on": "2025-12-31"}]}), "sched_oi")
    assert now["e"] == "Present in U.S.-No U.S. immigration status"
    assert now["f.yes"] and now["f.details"] == "Changed status from F-1 to B-2 on 12/31/25"
    none = packet("another_status", {"taxpayer.visa_changes": []})
    assert "f.no" in ticks(none, "sched_oi") and "f.details" not in words(none, "sched_oi") | waits(none, "sched_oi")
    # "Ever" goes up to the day of the signature, and the visa to the last day of the year. Whether a status of a later year
    # has begun is known from the time spent here, which is counted up to today.
    for until, details_ in (("2026-02-28", None), ("2026-03-01", "Changed status from F-1 to H-1B on 03/01/26")):
        later = student(periods=[period("F-1", "2023-08-15", "2026-02-28"), period("H-1B", "2026-03-01")],
                        stays=(("2023-08-15", until),))
        later = build_packet("file", later, compute_return(later), paper=PaperAnswers())
        assert ticks(later, "sched_oi", "f.") == {"f.yes" if details_ else "f.no"}
        assert (words(later, "sched_oi").get("f.details"), words(later, "sched_oi")["e"]) == (details_, "F-1")
        assert "visa_types" not in {each.code for each in later.statements}
    # Of somebody who was never here nothing is known, but no visit is asked for.
    never = packet("never_here")
    assert waits(never, "sched_oi").items() >= {
        "e": "taxpayer.visa_on_last_day", "f.yes": "taxpayer.visa_changes", "f.no": "taxpayer.visa_changes"}.items()
    assert "taxpayer.visits" not in asked(never) and "f8843" not in keys(never)
    # A name that the forms' font lacks, as another program may have stored it.
    typed = student(periods=[period("F-1", "2023-08-15", "2025-10-31"), period("\u5de5\u4f5c", "2025-11-01")])
    typed = build_packet("file", typed, compute_return(typed), paper=PaperAnswers())
    assert waits(typed, "sched_oi").items() >= {"e": "taxpayer.visa_on_last_day", "f.details": "not_printed"}.items()
    assert typed.statements == []
    # Shorter words where the whole sentence does not fit.
    moved = student(periods=[period("J-1 student", "2023-08-15", "2025-11-30"), period("tourist visa", "2025-12-01")])
    moved = words(build_packet("file", moved, compute_return(moved), paper=PaperAnswers()), "sched_oi")
    assert moved["f.details"] == "J-1 to tourist visa on 12/01/25"
    # A student who became a scholar still has a J-1, so there the words behind the type say what changed.
    moved = student(
        periods=[period("J-1 student", "2024-08-15", "2025-05-31"), period("J-1 research scholar", "2025-06-01")],
        days=(0, 139, 365), stays=(("2024-08-15", "2025-12-31"),))
    assert page(build_packet("file", moved, compute_return(moved), paper=PaperAnswers()), "status_changes").text == [
        "Changed status from J-1 student to J-1 research scholar on 06/01/25"]
    # Two changes are too long for the line. Form 8843 wants a page for the one in the years before.
    given = packet("two_changes")
    assert words(given, "sched_oi")["f.details"] == "See attached statement"
    assert given.sheet("sched_oi").cells["f.details"].statement == "status_changes"
    assert page(given, "status_changes").text == [
        "Changed status from J-1 to F-1 on 12/21/23", "Changed status from F-1 to H-1B on 12/31/25"]
    assert page(given, "visa_types").text == ["F-1, acquired on December 21, 2023 (before: J-1)"]
    exempt = words(given, "f8843")
    assert (exempt["11.2023"], exempt["11.2024"], exempt["4b"]) == ("J", "F", "364")  # until December 30


def test_the_last_return():
    def told(**forms):
        return Profile.model_validate({"prior_filings": {"return_forms": {
            int(year.removeprefix("y")): {"value": form, **TOLD} for year, form in forms.items()}}})

    for profile_, tick, details_ in (
            (told(y2024="1040-NR"), "i.yes", "2024, Form 1040-NR"),
            (told(y2024="1040_with_6013_election"), "i.yes", "2024, Form 1040"),
            (told(y2024="not_filed", y2023="1040"), "i.yes", "2023, Form 1040")):
        given = packet("days_only", profile=profile_)
        assert tick in ticks(given, "sched_oi") and words(given, "sched_oi")["i.details"] == details_
    for unknown in (told(y2024="not_filed"), told(y2023="1040"), told(y2024="dual_status"), None):
        assert "taxpayer.last_return" in asked(packet("days_only", profile=unknown))
    never = packet("days_only", {"taxpayer.last_return": []})
    assert "i.no" in ticks(never, "sched_oi") and "i.details" not in words(never, "sched_oi") | waits(never, "sched_oi")
    assert "taxpayer.last_return" in asked(packet("days_only", {"taxpayer.last_return": [{"year": 2025, "form": "1040"}]}))


def test_form_8843_of_a_scholar_and_of_a_trainee():
    """Part II, and nothing of Part III, which is a student's."""
    teacher, trainee_ = packet("scholar"), packet("trainee")
    assert waits(teacher, "f8843") == {"5": "taxpayer.teaching_institution"}
    assert waits(trainee_, "f8843") == {"6": "taxpayer.program_director"}
    assert words(teacher, "f8843") == {
        "1a": "Information provided on Form 1040-NR", "4b": "365", "7.2024": "J", "8.no": True}
    assert words(trainee_, "f8843") == {"1a": "Information provided on Form 1040-NR", "4b": "334", "8.no": True}
    # P. 4: a teacher or trainee completes "Parts I and II", and a student "Parts I and III".
    parts = {"5": 2, "6": 2, "7": 2, "8": 2, **dict.fromkeys(("9", "10", "11", "12", "13", "14"), 3)}
    for given, left in ((teacher, 3), (trainee_, 3), (packet(CHINA), 2), (packet("beyond_the_limits"), None)):
        assert given.sheet("f8843").not_asked == [
            line for line in cell_rules(YEAR, "f8843") if left and parts.get(line.partition(".")[0]) == left]
    # A student who becomes a scholar has the same type of visa.
    same = student(periods=[period("J-1 student", "2024-01-10", "2024-05-31"), period("J-1 research scholar", "2024-06-01")],
                   days=(0, 357, 365), stays=(("2024-01-10", "2025-12-31"),))
    same = build_packet("file", same, compute_return(same), paper=PaperAnswers())
    assert words(same, "f8843")["7.2024"] == "J" and "visa_types" not in {each.code for each in same.statements}
    # With a "Q" visa line 6 in any case (p. 4).
    exchange = student(periods=[period("Q-1 exchange teacher", "2025-02-01")], days=(0, 0, 334),
                       stays=(("2025-02-01", "2025-12-31"),))
    exchange = build_packet("file", exchange, compute_return(exchange), paper=PaperAnswers())
    assert waits(exchange, "f8843") == {"6": "taxpayer.program_director"}
    # A student under a "Q" visa completes "only lines 10 through 14" (p. 4), so no school.
    studies = student(periods=[period("Q-1 student", "2025-02-01")], days=(0, 0, 334), stays=(("2025-02-01", "2025-12-31"),))
    studies = build_packet("file", studies, compute_return(studies), paper=PaperAnswers())
    assert {line for line in waits(studies, "f8843")} == {"10", "13.yes", "13.no"}


def test_how_many_years_were_exempt():
    """Form 8843, lines 8 and 12: two years of the six before, or more than five in all, are a "Yes", with facts to show."""
    over = packet("beyond_the_limits")
    assert {"8.yes", "12.yes"} <= ticks(over, "f8843")
    assert by_hand(over)["exempt_years_statement"].params == {"lines": ["8", "12"]}
    for years, eight, twelve in (((2019, 2024, 2025), "yes", "no"), ((2018, 2024, 2025), "no", "no"),
                                 ((2016, 2017, 2018, 2024, 2025), "no", "no"),
                                 ((2015, 2016, 2017, 2018, 2024, 2025), "no", "yes")):
        given = beyond_the_limits(years)
        given = build_packet("file", given, compute_return(given), paper=PaperAnswers())
        assert {f"8.{eight}", f"12.{twelve}"} <= ticks(given, "f8843"), years
    before = packet("scholar_before")
    assert "12.no" in ticks(before, "f8843")
    assert {line: visa for line, visa in words(before, "f8843").items() if line.startswith("11.")} == {
        "11.2019": "J", "11.2020": "J", "11.2021": "J", "11.2023": "F", "11.2024": "F"}
    # A page for the change within the six years, and not for the one before them.
    assert page(before, "visa_types").text == ["F-1, acquired on August 15, 2023 (before: J-1)"]
    # The lines ask for "F, J, M, or Q". Another visa is only the one before.
    worked = student(periods=[period("H-1B", "2020-01-10", "2022-12-31"), period("F-1", "2023-08-15")])
    worked = build_packet("file", worked, compute_return(worked), paper=PaperAnswers())
    assert [line for line in words(worked, "f8843") if line.startswith("11.")] == ["11.2023", "11.2024"]
    assert page(worked, "visa_types").text == ["F-1, acquired on August 15, 2023 (before: H-1B)"]


def test_the_days_that_are_left_out():
    """Form 8843, line 4b: those as a student. From January 1 to June 30 are 181, and 184 follow with the green card."""
    def line(here, **said):
        given = green_card(here)
        given = build_packet("file", given, compute_return(given), paper=PaperAnswers(answers={
            f"taxpayer.{question}": value for question, value in said.items()}))
        look_at(given)
        return words(given, "f8843").get("4b") or waits(given, "f8843")["4b"], given

    found, given = line(365)
    assert found == "181" and words(given, "f8843")["1b"] == "Lawful permanent resident, changed from F-1 on 07/01/2025"
    assert "taxpayer.green_card_since" in [ref.question for ref in given.sheet("f8843").cells["4b"].source.inputs]
    # Of 300 days between 116 and 181 were in the first half of the year.
    found, given = line(300)
    asks = next(q for q in given.questions if q.key == found)
    assert (asks.id, asks.params) == (
        "days_excluded", {"year": 2025, "spans": [["2025-01-01", "2025-06-30"]], "between": [116, 181]})
    for days, now in ((116, "116"), (181, "181"), (115, found), (182, found)):
        assert line(300, days_excluded=days)[0] == now
    # A green card makes somebody a resident however many days there were, so they may not be known.
    found, given = line(None)
    assert found == waits(given, "f8843")["4a.2025"] == "taxpayer.days_present"
    for days, now in ((365, "181"), (300, "taxpayer.days_excluded")):
        found, given = line(None, days_present=[{"year": 2025, "days": days}])
        assert found == now and words(given, "f8843")["4a.2025"] == str(days)
    counted = line(None, days_present=[{"year": 2025, "days": 365}])[1].sheet("f8843").cells["4b"]
    assert "taxpayer.days_present" in [ref.question for ref in counted.source.inputs]
    # The day itself stays with the days known, and with those that were asked.
    for year, asks in ((2023, False), (2025, True)):
        known = green_card(365)
        del known.residency.result["inputs"]["days_by_year"][str(year)]
        known = build_packet("file", known, compute_return(known), paper=PaperAnswers(answers={
            "taxpayer.days_present": [{"year": year, "days": 365}]}))
        four = known.sheet("f8843").cells["4b"]
        assert four.value == "181" and ("taxpayer.days_present" in [ref.question for ref in four.source.inputs]) == asks
    # Of 100 days all can have been later.
    assert next(q for q in line(100)[1].questions if q.id == "days_excluded").params["between"] == [0, 100]
    # 200 days of a year with 90 as a student, 92 as a visitor and 183 as a student again.
    twice = student(periods=[period("F-1", "2023-08-15", "2025-03-31"), period("B-2", "2025-04-01", "2025-07-01"),
                             period("F-1", "2025-07-02")], days=(139, 366, 200), stays=None)
    twice = build_packet("file", twice, compute_return(twice), paper=PaperAnswers())
    assert next(q.params for q in twice.questions if q.id == "days_excluded") == {
        "year": 2025, "between": [108, 200], "spans": [["2025-01-01", "2025-03-31"], ["2025-07-02", "2025-12-31"]]}
    # Two trips are counted day by day: 10 days of January, and 20 days of December with another visa.
    trips = student(periods=[period("F-1", "2023-08-15", "2025-11-30"), period("H-1B", "2025-12-01")], days=(139, 366, 30),
                    stays=(("2023-08-15", "2025-01-10"), ("2025-12-12", "2025-12-31")))
    trips = build_packet("file", trips, compute_return(trips), paper=PaperAnswers())
    assert words(trips, "f8843")["4b"] == "10"


def test_a_year_with_two_residencies():
    given = packet("two_residencies", {"taxpayer.last_entry": [{"visa": "F-1", "entered": "2024-01-10"}]})
    assert [(sheet.key, sheet.role) for sheet in given.sheets] == [
        ("f1040", "return"), ("sched_a", "schedule"), ("f8843", "attachment"), ("f1040nr", "statement"),
        ("sched_a_nr", "schedule"), ("sched_oi", "schedule")]
    marks = [words(given, form)["special_processing.other_text"] for form in ("f1040", "f1040nr")]
    assert marks == ["Dual Status Return", "Dual Status Stmt"]
    # "Don't sign the Form 1040-NR" (i1040nr p. 13), and its withholding is written beside line 25d of the return.
    assert details(given, "f1040nr") == NAMES | WHERE and by_hand(given)["signature"].at[0].sheet == "f1040"
    beside = by_hand(given)["withholding_beside_25d"]
    assert (beside.params, beside.at) == ({"amount": 2000}, [CellAt(sheet="f1040", line="25d")])
    # There the payments are added up (i1040nr p. 14), so the statement ends with line 25g.
    assert [each.not_asked for each in given.sheets if each.role in ("return", "statement")] == [
        [], ["33", "34", "35a", "37"]]
    # Form 8843 goes with the return, a Form 1040, so it says itself what Schedule OI has. Until May 31 are 151 days.
    assert words(given, "f8843") == {
        "1a": "F-1, 01/10/2024", "1b": "H-1B, changed from F-1 on 06/01/2025", "2": "Brazil", "4a.2023": "365",
        "4a.2024": "366", "4a.2025": "365", "4b": "151", "11.2022": "F", "11.2023": "F", "11.2024": "F", "12.no": True}
    assert waits(given, "f8843") == {
        "3a": "taxpayer.passport_country", "3b": "passport_number", "9": "taxpayer.school",
        "10": "taxpayer.program_director", "13.yes": "taxpayer.green_card_steps", "13.no": "taxpayer.green_card_steps"}
    # Back from a trip in January, and that is the last entry, whatever came after the year. Who comes back with the new
    # visa, or after the change, has changed nothing since (p. 3: "without leaving").
    changed = "H-1B, changed from F-1 on 06/01/2025"
    for left, came, first, then in (("2024-12-20", "2025-01-10", "F-1, 01/10/2025", changed),
                                    ("2025-05-20", "2025-06-01", "H-1B, 06/01/2025", "H-1B"),
                                    ("2025-12-20", "2025-12-31", "H-1B, 12/31/2025", "H-1B"),
                                    ("2025-11-20", "2025-12-10", "H-1B, 12/10/2025", "H-1B")):
        given = two_residencies(stays=(("2022-08-15", left), (came, "2025-12-31"), ("2026-01-10", "2026-02-01")))
        given = build_packet("file", given, compute_return(given), paper=PaperAnswers())
        assert (words(given, "f8843")["1a"], words(given, "f8843")["1b"]) == (first, then)
        assert "taxpayer.last_entry" not in asked(given)
        look_at(given)
    given = packet("two_residencies", {"taxpayer.last_entry": [{"visa": "H-1B", "entered": "2025-12-31"}]})
    assert (words(given, "f8843")["1a"], words(given, "f8843")["1b"]) == ("H-1B, 12/31/2025", "H-1B")
    # The status of the last day, if the questionnaire has a name for it. The type is the same for a student and a scholar.
    days = {2023: 139, 2024: 366, 2025: 365}
    for later, line in (([period("Other", "2025-06-01")], None), ([], None),
                        ([period("J-1 research scholar", "2025-06-01")], "J-1"),
                        # renewed since the change, or after it only another kind of student
                        ([period("H-1B", "2025-06-01", "2025-09-30"), period("H-1B", "2025-10-01")],
                         "H-1B, changed from J-1 on 06/01/2025"),
                        ([period("F-1", "2025-06-01", "2025-08-31"), period("F-1 student", "2025-09-01")],
                         "F-1, changed from J-1 on 06/01/2025"),
                        # on the last day, and after it, which is another year's
                        ([period("F-1", "2025-06-01", "2025-12-30"), period("H-1B", "2025-12-31")],
                         "H-1B, changed from F-1 on 12/31/2025"),
                        ([period("F-1", "2025-06-01", "2025-12-31"), period("H-1B", "2026-01-01")],
                         "F-1, changed from J-1 on 06/01/2025"),
                        # a visa in between, which is over
                        ([period("J-1 student", "2025-06-01"), period("B-2", "2025-07-01", "2025-07-31")], "J-1")):
        given = split_in_two([period("J-1 student", "2023-08-15", "2025-05-31"), period("H-1B", "2025-06-01")], days)
        given.residency.result["inputs"]["visa_periods"][1:] = later
        given = build_packet("file", given, compute_return(given), paper=PaperAnswers())
        assert (words(given, "f8843").get("1b"), waits(given, "f8843").get("1b")) == (
            line, None if line else "taxpayer.visa_on_last_day")


def test_schedule_oi_of_a_dual_status_statement():
    """"You will need to complete the applicable items on Schedule OI ... and include that schedule with your Form 1040-NR"
    (i1040nr p. 2), here for a student until May 31 who then had an H-1B. As in the example of Pub. 519 (2009), pp. 36 and
    45, the days, the visits and the status are those of the whole year. Item L is for an exemption, and such a year has
    none."""
    said = {f"taxpayer.{question}": value for question, value in {
        "tax_residence": "Brazil", "green_card_applied": False, "us_citizen_before": False, "green_card_before": False,
        "last_return": [{"year": 2024, "form": "1040-NR"}]}.items()}
    given = packet("two_residencies", said)
    assert words(given, "sched_oi") == {
        "a": "Brazil", "b": "Brazil", "c.no": True, "d1.no": True, "d2.no": True, "e": "H-1B", "f.yes": True,
        "f.details": "Changed status from F-1 to H-1B on 06/01/25", "g.visit_1.entered": "01/01/25",
        "h.2023": "365", "h.2024": "366", "h.2025": "365", "i.yes": True, "i.details": "2024, Form 1040-NR", "j.no": True,
        "k.no": True}
    assert waits(given, "sched_oi") == {} and details(given, "sched_oi") == {
        "name": "couple.full", "identifying_number": "taxpayer.tax_id"}
    # Item K is about the whole year's pay, and not about that of the statement.
    pay = split.facts(split.w2(b1="260000", b2="60000", b4="0", b5="0", b6="0"))
    pay = build_packet("file", pay, compute_return(pay), paper=PaperAnswers())
    assert amounts(pay, "f1040nr")["1a"] == 20000 and {"k.yes", "k.alt_method.no"} == ticks(pay, "sched_oi", "k")
    # Whoever came in the year has one entry, and no days before it. Here since May 1, for 245 days.
    came = words(packet("ds01_arrival"), "sched_oi")
    assert {line: text for line, text in came.items() if line[0] in "gh"} == {
        "g.visit_1.entered": "05/01/25", "h.2023": "-0-", "h.2024": "-0-", "h.2025": "245"}


def test_a_green_card_is_an_answer_too():
    """"Have you ever applied to be a green card holder", were you ever one, and what the status is and was: whoever has a
    green card has said so (Schedule OI, items C to F; i1040nr p. 45)."""
    asks = {"taxpayer.green_card_applied", "taxpayer.green_card_before"}
    for name, day, status in (("green_card", "07/01/25", "Lawful permanent resident"),
                              ("card_after_the_year", "02/01/26", "F-1")):  # the status is that of the last day of the year
        given = packet(name)
        assert not asks & {q.key for q in given.questions}
        found = words(given, "sched_oi")
        assert {"c.yes", "d2.yes", "f.yes"} <= ticks(given, "sched_oi") and "f.no" not in found
        assert (found["e"], found["f.details"]) == (status, f"F-1 to lawful permanent resident on {day}")
        for line in ("c.yes", "d2.yes", "f.yes"):
            assert "taxpayer.green_card_since" in {ref.question for ref in given.sheet("sched_oi").cells[line].source.inputs}
        # Nothing for a former holder. Who was a citizen before still has to look.
        for citizen in (False, True):
            now = packet(name, {"taxpayer.us_citizen_before": citizen})
            assert ("expatriation_rules" in {note.code for note in now.notes}) == citizen
        # A green card, and no step toward one in the year: that wants another look (Form 8843, line 13).
        for steps in (False, True):
            now = packet(name, {"taxpayer.green_card_steps": steps})
            assert [note.params for note in now.notes if note.code == "green_card_without_steps"] == (
                [] if steps else [{"since": f"20{day[-2:]}-{day[:2]}-{day[3:5]}"}])
    assert words(packet("card_after_the_year"), "f8843")["4b"] == "365"
    # It ends every other status. So a period that begins with it, listed for the green card itself, is no change of its own.
    goal, facts, done, _ = material("green_card")
    listed = facts.model_copy(deep=True)
    listed.residency.result["inputs"]["visa_periods"] += [period("Other", "2025-07-01")]
    given = build_packet(goal, listed, done, paper=PaperAnswers())
    assert words(given, "sched_oi") == words(packet("green_card"), "sched_oi")
    # It is no visa of a student either. One with a "Q" visa before it completes "only lines 10 through 14" of Form 8843
    # (p. 4).
    assert "9" in waits(packet("green_card"), "f8843")
    listed.residency.result["inputs"]["visa_periods"][0]["status"] = "Q-1 student"
    assert "9" not in waits(build_packet(goal, listed, done, paper=PaperAnswers()), "f8843")
    # Without one it is asked, also when the profile says no more than that somebody is no U.S. person.
    none = Profile.model_validate({"identity": {"us_person": {"value": False, **TOLD}}})
    for told in (None, none):
        given = packet("days_only", {"taxpayer.green_card_steps": False}, profile=told)
        assert asks <= asked(given) and "green_card_without_steps" not in {note.code for note in given.notes}


def test_who_is_a_resident_all_year_leaves_no_day_out():
    goal, facts, done, _ = material("rw01_single_68000")
    exempt = facts.model_copy(update={"residency": student().residency.model_copy(update={"status": "resident"})})
    assert keys(build_packet(goal, exempt, done, paper=PaperAnswers())) == ["f1040"]


def test_the_first_year_choice():
    """Pub. 519 (2025) p. 11 lists what the statement says, and the regulation wants it declared: signed. Here since
    September 15, 2025; 31 days are over on October 15. 2026 is not over: December 22 is its day 356."""
    choice = page(packet("ds08_first_year_choice_w2_only"), "first_year_choice")
    assert choice.signed and choice.params == {"year": 2025}
    assert [each.source for each in choice.citations] == ["Pub. 519 (2025), p. 11", "26 CFR 301.7701(b)-4(c)(3)(v)(C)"]
    assert choice.text[1:] == [
        "I declare that I am making the first-year choice under section 7701(b)(4) of the Internal Revenue Code for 2025.",
        "I was not a resident of the United States in 2024.",
        "I am a resident of the United States under the substantial presence test in 2026.",
        "Number of days of presence in the United States during 2026: 356 (through December 22, 2026).",
        "31-day period of presence during 2025: September 15, 2025 through October 15, 2025.",
        "Period of continuous presence during 2025: September 15, 2025 through December 31, 2025.",
        "Dates of absence from the United States during 2025 that I am treating as days of presence: none."]
    assert re.fullmatch(r"Address: _+", choice.text[0]) and choice.details == {0: "address.line"}
    assert "statement_details" not in by_hand(packet("ds08_first_year_choice_w2_only"))  # it is typed for the export
    # Away from October 21 to November 18: 79 of 108 days, and three quarters are 81. So two of the days away count.
    goal, facts, _, _ = material("ds08_first_year_choice_w2_only")
    given = {**facts.residency.result["inputs"], "following_year_days": None, "days_by_year": {
        "2025": 79, "2024": 0, "2023": 0}}
    for left, days in (("2026-12-31", "365"), ("2026-12-30", "364 (through December 30, 2026)")):
        given["stays"] = [["2025-09-15", "2025-10-20"], ["2025-11-19", left]]
        away = facts.model_copy(update={"residency": facts.residency.model_copy(update={
            "result": {**facts.residency.result, "inputs": given}})})
        away = page(build_packet(goal, away, compute_return(away), paper=PaperAnswers()), "first_year_choice").text
        assert away[4] == f"Number of days of presence in the United States during 2026: {days}."
        assert away[6].endswith("September 15, 2025 through October 20, 2025.")
        assert away[7].endswith("as days of presence: October 21, 2025; October 22, 2025.")
    assert by_hand(packet("ds08_first_year_choice_w2_only"))["signature"].at == [
        CellAt(sheet="f1040", line="signature"), CellAt(sheet="first_year_choice", line="signature")]


def lines_of(statement):
    """The lines of a statement with a number of an IRS form, by it: "11a": the words."""
    return {found[1]: found[2] for line in statement.text if (found := re.fullmatch(
        r"[^(\n]*(?:\([^()]*\) )*?[^(\n]*\((\d+[a-z]?(?:, \d+[a-z])*)\)[^:\n]*: ([^\n]*)", line))}


def test_the_statement_for_wages_that_a_treaty_exempts():
    """i1040nr p. 18: what Form 8233 would have said. The number is that of its line. 12b (i8233, Rev. 12-2025,
    p. 5): "the specific article of the treaty ... (for example, 'Article 14, paragraph 2'"."""
    given = page(packet(CHINA, SAID), "treaty_wages")
    found = lines_of(given)
    assert "$5,000 of the wages" in given.text[0] and "line 1a" in given.text[0]
    assert {n: words_ for n, words_ in found.items() if not words_.startswith("___")} == {
        "6, 9a": "F-1", "7a": "China", "8": "August 20, 2023", "11a": "Research assistant", "11b": "$32,000",
        "12a": "income tax treaty between the United States and the People's Republic of China", "12b": "20(c)",
        "12c": "$5,000", "12d": "China"}
    assert {at.line for at in by_hand(packet(CHINA, SAID))["statement_details"].at} == {
        "foreign_tax_id", "status_expires", "passport_number"}
    assert {given.text[at].rstrip("_"): field for at, field in given.details.items()} == {
        "Permanent residence address (4): ": "home_address", "Address in the United States (5): ": "address.us_line"}
    assert by_hand(packet(CHINA))["statement_details"] == by_hand(packet(CHINA, SAID))["statement_details"]  # no question's
    facts = given.text[-1].split("\n")
    assert facts[0] == "Facts that justify the exemption (14):"
    assert [line[:2] for line in facts[1:]] == ["1.", "2.", "3.", "4."]
    assert "not in excess of $5,000 for any tax year" in facts[3]
    # A payer whose name the page's font cannot print is written by hand too.
    goal, facts, done, _ = material(CHINA)
    documents = [document.model_copy(update={"payer": "\u5927\u5b66"}) for document in facts.documents]
    named = build_packet(goal, facts.model_copy(update={"documents": documents}), done, paper=PaperAnswers(answers=SAID))
    assert "employer" in {at.line for at in by_hand(named)["statement_details"].at}
    assert "\u5927" not in "".join(page(named, "treaty_wages").text)
    # One payer of two without a name: both are written by hand, and not the one that is known.
    first = next(document for document in facts.documents if document.kind == "W-2")
    second = first.model_copy(update={"id": "second", "payer": "", "boxes": {"1": "1000.00", "2": "100.00"}})
    half = facts.model_copy(update={"documents": [*facts.documents, second]})
    half = build_packet(goal, half, compute_return(half), paper=PaperAnswers(answers=SAID))
    assert "Employer: " + "_" * 60 in page(half, "treaty_wages").text
    # A status since the first day of the year was that of the whole year too, and the day says more.
    who = abroad.person("Canada", [period("H-1B", "2025-01-01")], (0, 0, 60), (("2025-01-01", "2025-03-01"),))
    whole = abroad.facts("Canada", abroad.w2(b1="9000", b2="900"), residency=who, treaty_exemption="claim",
                         claimed_as_dependent=False)
    whole = build_packet("file", whole, compute_return(whole), paper=PaperAnswers())
    assert lines_of(page(whole, "treaty_wages"))["6, 9a"] == "H-1B since January 1, 2025"
    # Studies, then practical training: two periods of one status, as item F of Schedule OI says.
    who = abroad.person("China", [period("F-1", "2023-08-15", "2025-06-15"), period("F-1", "2025-06-16")], (139, 366, 365),
                        (("2023-08-15", "2025-12-31"),))
    both = abroad.facts("China", abroad.w2(b1="40000", b2="4500", b16="40000", b17="1000"), residency=who,
                        treaty_exemption="claim")
    both = build_packet("file", both, compute_return(both), paper=PaperAnswers())
    assert lines_of(page(both, "treaty_wages"))["6, 9a"] == "F-1" and words(both, "sched_oi")["f.no"] is True
    assert {ref.question for ref in page(both, "treaty_wages").inputs} >= {"taxpayer.visa_periods", "taxpayer.citizenship"}
    # For Canada: 10,000 in all, no passport line, and no student.
    canada = page(packet("canadian", SAID | {"taxpayer.tax_residence": "Canada"}), "treaty_wages")
    assert {"7a", "7b"}.isdisjoint(lines_of(canada)) and lines_of(canada)["12b"] == "XV(2)(a)"
    assert lines_of(canada)["6, 9a"] == "H-1B since November 1, 2025" and lines_of(canada)["8"] == "November 1, 2025"
    assert "not more than $10,000" in canada.text[-1]
    assert "Employer: Example Systems" in canada.text  # and not who sent the Form 1098-E
    two = page(packet("nw13_china_two_w2_campus_job_then_h1b", SAID), "treaty_wages")
    assert "Employer: Example Payer 1" in two.text  # and not that of the time after the studies
    # Korea: the school, and whether the treaty was used before this stay.
    for said, word in ((True, "Yes"), (False, "No")):
        korea = packet("korean", SAID | {"taxpayer.treaty_claimed_before": said})
        text = page(korea, "treaty_wages").text
        assert "School: Example College" in text
        assert any(line.endswith(f"before the date of my arrival: {word}") for line in text)
    assert next(q for q in korea.questions if q.id == "school").params["family"] is False  # the own one
    assert lines_of(page(korea, "treaty_wages"))["12b"] == "21(1)(b)(iii)"
    # An earlier visit is not the arrival to study.
    before = packet("here_before", SAID)
    assert "taxpayer.arrived_to_study_on" in asked(before) and lines_of(page(before, "treaty_wages"))["8"].startswith("___")
    now = packet("here_before", SAID | {"taxpayer.arrived_to_study_on": "2023-08-15"})
    assert lines_of(page(now, "treaty_wages"))["8"] == "August 15, 2023"


def test_the_statement_for_treaty_rates():
    """i1040nr p. 46: what Form W-8BEN would have said, for a payer that had none."""
    given = page(packet("ni02_dividends_treaty_no_withholding"), "treaty_rates")
    assert "Dividends, article 9(2), rate of 10% (10), paid by: Example Payer 1" in given.text
    assert "Date of birth (8): February 22, 2002" in given.text and "Country of citizenship (2): China" in given.text
    assert {given.text[at].rstrip("_"): field for at, field in given.details.items()} == {
        "Permanent residence address (3): ": "home_address", "Mailing address, if different (4): ": "address.line"}
    # 30% withheld from 2,000 on a Form 1042-S: nothing told the broker of the treaty. With 10% withheld it knew.
    given = packet("ni03_1042s_over_withheld")
    assert "Dividends, article 9(2), rate of 10% (10), paid by: Example Payer 1" in page(given, "treaty_rates").text
    slip, = given.facts.documents
    for boxes, count in (({"3b": "10.00", "7a": "200.00"}, 0), ({"3b": "10.00", "7a": "201.00"}, 1),
                         ({"3b": "00.00", "7a": None}, 0)):
        knew = given.facts.model_copy(update={"documents": [slip.model_copy(update={"boxes": {**slip.boxes, **boxes}})]})
        assert len(build_packet("file", knew, compute_return(knew), paper=PaperAnswers()).statements) == count, boxes
    # Of two payers one has no name here. The other alone would look like all of them.
    for other, words_ in (("Another Payer", "Example Payer 1; Another Payer"), ("", "_" * 60)):
        both = [slip, slip.model_copy(update={"id": "other", "payer": other, "boxes": {**slip.boxes, "2": "500.00"}})]
        both = given.facts.model_copy(update={"documents": both})
        both = build_packet("file", both, compute_return(both), paper=PaperAnswers())
        assert f"Dividends, article 9(2), rate of 10% (10), paid by: {words_}" in page(both, "treaty_rates").text


def test_no_page_says_that_a_resident_lives_abroad():
    """"Tax treaty provisions apply only to the part of the year you were a nonresident" (Pub. 519 (2025) p. 45). The
    statement of a dual-status year goes in with a Form 1040, on which the same person is a resident of the United States."""
    here = ("resident of China within the meaning of the income tax treaty between the United States and the People's "
            "Republic of China (9).")
    whole, split_ = (page(packet(name), "treaty_rates").text for name in (
        "ni02_dividends_treaty_no_withholding", "dual_treaty_rate"))
    assert f"I am a {here}" in whole
    assert ("From January 1 through May 31, 2025, when I received this income, I was a nonresident alien and a "
            f"{here}") in split_ and not any(line.startswith("I am a") for line in split_)


def test_the_deductions_of_a_year_with_two_residencies():
    """Line 12e says "itemized deductions (from Schedule A)", and the calculator adds those of the statement to it. A page
    tells the two apart: "Any statement must have your name, address, and TIN on it" (Pub. 519 (2025) p. 48)."""
    def pages_of(before):
        given = split.facts(split.PAID, nonresident_period_state_tax=D(before))  # of 2,000 of state tax in the year
        given = build_packet("file", given, compute_return(given), paper=PaperAnswers())
        assert amounts(given, "f1040")["12e"] == 2000
        return [each for each in given.statements if each.code == "deductions_by_period"]

    assert pages_of(0) == []  # then line 12e is what Schedule A says
    first = "I was a nonresident alien from January 1 through May 31, 2025, and a resident alien from June 1, 2025, through "
    for before, parts in ((500, ["Schedule A (Form 1040), line 17, for the time as a resident alien: $1,500",
                                 "Schedule A (Form 1040-NR), line 8, for the time as a nonresident alien: $500"]),
                          (2000, ["Schedule A (Form 1040-NR), line 8, for the time as a nonresident alien: $2,000"])):
        given, = pages_of(before)
        assert given.details == {0: "address.line"} and not given.signed
        assert given.text[1:] == [f"{first}December 31, 2025.", "Form 1040, line 12e, has the itemized deductions of both "
                                                                "parts of the year: $2,000.", *parts]


def test_answers_that_do_not_fit_any_more():
    """Kept by an older version, or about something the facts say otherwise: asked again."""
    for value in ("perhaps", 1, None, [True]):
        assert "taxpayer.green_card_applied" in asked(packet(CHINA, {"taxpayer.green_card_applied": value}))
    other = {"taxpayer.treaty_months_claimed": [{"article": "21(1)", "months": 3}]}
    assert "taxpayer.treaty_months_claimed" in asked(packet(CHINA, other))
    # An answer to a question that this packet does not ask is not on it.
    assert "taxpayer.school" not in {q.key for q in packet("rw01_single_68000", SAID).questions}


# ── an amended return ────────────────────────────────────────────────────────
BY_PROCEDURE = {"nonresident_return": "f1040nr", "treaty_missed": "f1040nr", "wrong_form": "f1040nr",
                "back_to_form_1040": "f1040"}
ON_1040X = [name for name in AMENDED if name not in BY_PROCEDURE]
WHY = "taxpayer.change_reason"


def amended(given, was, told, said=None, **more):
    """The packet of a return that is in no list."""
    found = filed_before.run(was, given, told)
    draft = amendment_draft(found, was, told)
    assert draft.missing == []
    made = build_packet("amend", given, found.computed, paper=PaperAnswers(answers=said or {}), amendment=draft, filed=was,
                        **more)
    look_at(made)
    return made


def test_form_1040x_of_withholding_that_was_left_out():
    given = packet("withholding")
    assert [(sheet.key, sheet.role) for sheet in given.sheets] == [("f1040x", "amended_return"), ("f1040", "return")]
    # Paid are 6,800 withheld and 215 with the return, 7,015; no refund came; the tax is 6,415: 600 too much.
    unchanged = {"1": 68000, "2": 15750, "3": 52250, "5": 52250, "6": 6415, "8": 6415, "11": 6415}
    same = {f"{line}{column}": amount for line, amount in unchanged.items() for column in ("", ".original")}
    assert amounts(given, "f1040x") == {
        **same, "12.original": 6200, "12.net_change": 600, "12": 6800, "16": 215, "17": 7015, "18": 0, "19": 7015, "21": 600,
        "22": 600}
    assert words(given, "f1040x") == {"amended_year": "2025", "filing_status.single": True, "6.method": "Table"}
    assert waits(given, "f1040x") == {"explanation": WHY}
    # A refund comes as a check: no bank on either sheet. The front sheet is signed.
    assert details(given, "f1040x") == details(given, "f1040") == NAMES | WHERE | SIGNER
    assert by_hand(given)["signature"].at == [CellAt(sheet="f1040x", line="signature")]
    assert asked(given) == {WHY, "taxpayer.main_home_in_us", "taxpayer.digital_assets"}  # and for no three dollars again


def test_a_sum_that_nobody_typed_on_form_1040x():
    """Who types the main lines of the filed return leaves sums out, and the draft has them from the printed arithmetic. The
    source names what was typed, or the line itself where the amount follows from the lines below it."""
    given, _, told = withholding()
    typed = {"11a": 68000, "12e": 15750, "15": 52250, "16": 6415, "17": 0, "21": 0, "23": 0, "24": 6415, "25a": 6200, "25b": 0,
             "25c": 0, "33": 6200, "37": 215}
    whole = amounts(packet("withholding"), "f1040x")
    for left_out, added, line, at in (("25d", {}, "12.original", "25a"), ("25d", {}, "6.original", "16"),
                                      ("16", {"22": 6415, "25d": 6200}, "6.original", "18")):
        lines = {f"l{n}": amount for n, amount in {**typed, **added}.items() if n != left_out}
        made = amended(given, filed_before.filed(whole=False, **lines), told)
        assert amounts(made, "f1040x") == whole
        source = made.sheet("f1040x").cells[line].source
        assert (source.kind, source.op, [(ref.form, ref.line) for ref in source.inputs]) == ("filed", "copy", [("f1040", at)])


@pytest.mark.parametrize("name", ON_1040X)
def test_every_figure_of_form_1040x_is_what_its_source_says(name):
    _, _, done, arguments = material(name)
    front, was = packet(name).sheet("f1040x").cells, arguments["filed"]
    work = {"copy": lambda one: one, "add": lambda *all_: sum(all_), "subtract": lambda first, *rest: first - sum(rest),
            "subtract_not_below_zero": lambda first, *rest: max(0, first - sum(rest))}
    work["calculate"] = work["subtract"]
    adjusted_ = arguments["amendment"].result.inputs["previously_adjusted"]
    for line, cell in front.items():
        if cell.kind != "amount" or cell.source.kind == "answer":
            continue
        before = line.endswith(".original") or line == "18"
        kind = "filed" if before and cell.source.inputs[0].form != "f1040x" else "calculation"
        assert cell.source.kind == kind, line
        values = []
        for ref in cell.source.inputs:
            if ref.form == "f1040x":
                values.append(front[ref.line].value if ref.line in front else 0)  # no tax is a blank line 11
            elif kind == "filed":
                values.append(was.forms[ref.form].lines[ref.line].amount)
            else:
                found = done.forms[ref.form].get(ref.line)
                values.append(found.amount if found else 0)
        assert work[cell.source.op](*values) == cell.value, (line, cell.source, values)
        assert (cell.source.op == "copy") == (len(values) == 1), line
    assert not adjusted_ or "filed" not in {cell.source.kind for cell in front.values()}  # the IRS changed what was filed
    told = {line for line, cell in front.items() if cell.kind == "amount" and cell.source.kind == "answer"}
    paid = arguments["amendment"].result.line_16
    assert told == ({"16"} if sum(paid.values()) > paid["extension_payment"] else set()) | (
        {"1.original", "2.original", "6.original", "12.original", "18"} if adjusted_ else set())


def test_the_steps_of_form_1040x_are_those_it_prints():
    printed = federal_pack("f1040x", YEAR).relations
    for line, (op, *reads) in _X_STEPS.items():
        text = (" + " if op == "add" else " - ").join(reads)
        text = f"{line} == max(0, {text})" if op == "subtract_not_below_zero" else f"{line} == {text}"
        assert (text if line != "22" else "21 == 22 + 23") in printed, line


def test_what_goes_behind_form_1040x():
    """The corrected Form 1040 in any case (i1040x pp. 1 and 11), and the schedules that are new or changed (p. 11)."""
    assert keys(packet("state_tax_limit")) == ["f1040x", "f1040", "sched_a"]
    assert keys(packet("head_of_household")) == ["f1040x", "f1040", "sched_8812"]
    for read, there, left_out in (
            (("sched_d", "f8949"), [], ["f8949", "sched_d"]), (("f8949",), ["sched_d"], ["f8949"]),
            (("sched_d",), ["sched_d", "f8949"], []),  # "File with your Schedule D", says Form 8949
            ((), ["sched_d", "f8949"], [])):  # not known, so they go along
        given = amended(*sales_as_before(read))
        assert keys(given) == ["f1040x", "f1040", *there]
        assert [note.params for note in given.notes if note.code == "schedules_not_changed"] == (
            [{"forms": left_out}] if left_out else [])
    # A second Form 8949, for the other box: only the first of the two is known.
    wash_sale = common.sale(-300, **{"1g": "100"})
    assert keys(amended(*sales_as_before(("sched_d", "f8949"), wash_sale))) == [
        "f1040x", "f1040", "sched_d", "f8949", "f8949_2"]
    # Another figure on it, or another box, is a change.
    given, was, told = sales_as_before()
    for change in ("line", "box"):
        other = was.model_copy(deep=True)
        if change == "line":
            other.forms["sched_d"].lines["6"] = FiledLine(raw="7", amount=7, how="field")
        else:
            other.forms["sched_d"].boxes["qof.no"] = FiledBox(checked=False, how="field")
        assert "sched_d" in keys(amended(given, other, told))
    twice = was.model_copy(update={"copies": {"f8949": [was.forms["f8949"]]}})  # and here only the filed return has two
    assert keys(amended(given, twice, told)) == ["f1040x", "f1040", "sched_d", "f8949"]
    # Schedule 1-A goes along with its deductions (p. 8), and Schedule EIC only with a new or changed credit (p. 9).
    _, overtime, done, _ = material("rc15_overtime_and_car_loan")
    same = {n: line.amount for n, line in done.forms["sched_1a"].items()}
    lines = filed_before.as_computed_lines(done, **{  # 100 of withholding left out, and paid
        f"l{n}": done.forms["f1040"][n].amount - 100 for n in ("25a", "25d", "33")} | {
        "l37": done.forms["f1040"]["37"].amount + 100})
    was, paid = filed_before.filed(schedules={"sched_1a": same}, **lines), TaxPayment(
        kind="with_return", amount=lines["l37"], paid_on=date(2026, 4, 10))
    assert keys(amended(overtime, was, history(paid=[paid]))) == ["f1040x", "f1040", "sched_1a"]
    assert "schedule_eic" in by_hand(packet("credit_left_out"))
    assert "schedule_eic" not in by_hand(amended(*credit_left_out("25a")))


def test_the_method_and_the_credits_on_form_1040x():
    """i1040x pp. 8 and 9: how line 6 was worked, and a box for each refundable credit in line 15."""
    for name, method in (("state_tax_limit", "TCW"), ("head_of_household", "Table"), ("gain_and_wages", "QDCGTW"),
                         ("withholding", "Table"), ("sales_as_before", "QDCGTW")):  # and with the same tax as before
        assert words(packet(name), "f1040x")["6.method"] == method
    assert not {"6", "6.method"} & set(packet("low_income").sheet("f1040x").cells)
    now, was = (packet(name).sheet("f1040x").cells for name in ("credit_left_out", "credits_taken_away"))
    assert was["15.other_specify"].value == "Form 8839"  # the credit for an adoption
    for source, kind, place in (
            (now["15.schedule_8812"].source, "calculation", ("f1040", "28")),
            (packet("students_before").sheet("f1040x").cells["15.form_8863"].source, "calculation", ("f1040", "29")),
            (was["15.form_8962"].source, "filed", ("sched_3", "9")),
            (was["15.form_4136"].source, "filed", ("sched_3", "12")),
            (was["15.form_2439"].source, "filed", ("sched_3", "13a")), (was["15.other"].source, "filed", ("f1040", "30")),
            (was["15.other_specify"].source, "filed", ("f1040", "30"))):
        assert (source.kind, [(ref.form, ref.line) for ref in source.inputs]) == (kind, [place])


@pytest.mark.parametrize("line,adoption,words_", [
    ("13b", 0, "Section 1341 credit"), ("13z", 0, None), ("13b", 100, None)])
def test_a_credit_without_a_box_is_named(line, adoption, words_):
    """i1040x p. 9: "list all of your refundable credits for which there is not a checkbox". Two do not fit the cell."""
    given = filed_before.facts()
    more = {"l30": adoption} if adoption else {}
    lines = filed_before.as_computed(given, l31=60, l32=60 + adoption, l33=6860 + adoption, l34=445 + adoption,
                                     l35a=445 + adoption, **more)
    now = amended(given, filed_before.filed(schedules={"sched_3": {line: 60, "14": 60, "15": 60}}, **lines),
                  history(refund=445 + adoption))
    box = now.sheet("f1040x").cells["15.other"].source
    assert (box.kind, [(ref.form, ref.line) for ref in box.inputs]) == (
        "filed", [*([("f1040", "30")] if adoption else []), ("sched_3", line)])
    assert (words(now, "f1040x").get("15.other_specify"), waits(now, "f1040x").get("15.other_specify")) == (
        words_, None if words_ else "not_printed")
    assert {name for name in ticks(now, "f1040x") if name.startswith("15.")} == {"15.other"}


def test_taxable_income_below_zero():
    """i1040x p. 8, line 5: "the actual taxable income instead of $0". 10,000 and then 12,000, less 15,750."""
    front = packet("low_income").sheet("f1040x").cells
    assert [front[line].value for line in ("5.original", "5.net_change", "5")] == [-5750, 2000, 0]
    change = front["5.net_change"].source
    assert (change.op, [ref.line for ref in change.inputs]) == ("calculate", ["3", "5.original"])


def test_what_was_paid_already():
    """Line 16: with the extension, with the return and after it. 17,651 + 24% and 32% of 224,250 are 48,823, and 360 of
    Additional Medicare Tax 49,183. Paid: 40,000 withheld, 3,962 of Social Security tax over 10,918.20, and the 1,000."""
    given = packet("with_an_extension")
    front = given.sheet("f1040x").cells
    assert [front[line].value for line in ("11", "12.original", "12", "16")] == [49183, 43362, 43962, 1000 + 49183 - 44362]
    assert [(ref.form, ref.line) for ref in front["12"].source.inputs] == [("f1040", "25d"), ("sched_3", "11")]
    paid = front["16"].source
    assert (paid.op, [(ref.form, ref.line, ref.question) for ref in paid.inputs]) == (
        "add", [("sched_3", "10", None), (None, None, "history.payments")])
    paid = packet("extension_and_refund").sheet("f1040x").cells["16"]
    paid_by, = paid.source.inputs
    assert (paid.value, paid.source.op, paid_by.form, paid_by.line) == (1000, "copy", "sched_3", "10")


def test_part_two_says_why():
    """"The IRS needs to know why you are filing Form 1040-X" (i1040x p. 10). Figures do not say it, so the reason is asked,
    and what changed goes behind it. More than its space holds goes on a page of its own (p. 7)."""
    asks = packet("withholding")
    draft = asks.explanation  # the figures, beside the question
    assert "$6,200 -> $6,800 (+$600)" in draft and "explanation" not in words(asks, "f1040x")
    told = packet("withholding", {WHY: "My employer corrected my Form W-2."})
    cell = told.sheet("f1040x").cells["explanation"]
    assert told.explanation == cell.value == f"My employer corrected my Form W-2.\n{draft}"
    assert (cell.source.kind, [(ref.form, ref.line, ref.question) for ref in cell.source.inputs]) == (
        "answer", [(None, None, WHY), ("f1040x", "12.net_change", None)])
    # Whoever writes the reason by hand finds the figures printed, and one job with this place.
    pen = packet("withholding", by_hand=[WHY])
    cell = pen.sheet("f1040x").cells["explanation"]
    assert (cell.value, cell.source.kind) == (draft, "calculation")
    assert by_hand(pen)["paper_question"].at == [CellAt(sheet="f1040x", line="explanation")]
    assert by_hand(pen)["paper_question"].needed
    # The person's own text is the whole of it, and nothing is asked.
    own = packet("withholding", explanation="  I left out the second page of my Form W-2.\n")
    cell = own.sheet("f1040x").cells["explanation"]
    assert own.explanation == cell.value == "I left out the second page of my Form W-2." and WHY not in {
        q.key for q in own.questions}
    assert cell.source.kind == "answer" and cell.source.inputs[0].question == "explanation"
    # "In Part II of Form 1040-X, you should state 'Changing the filing status'" (p. 6), once.
    status = "Changing the filing status"
    assert packet("head_of_household").explanation.startswith(f"{status}\n")
    for said, printed in (("I can file as head of household.", f"{status}\nI can file as head of household."),
                          (f"{status}: my son lives with me.", f"{status}: my son lives with me.")):
        assert packet("head_of_household", explanation=said).explanation == printed
        assert packet("head_of_household", {WHY: said}).explanation.startswith(f"{printed}\nI am changing my filing status ")
    # Without a line that changes there are no figures either.
    none = packet("another_line", {WHY: "The interest stood on the line for dividends."})
    cell = none.sheet("f1040x").cells["explanation"]
    assert none.explanation == cell.value and none.explanation.startswith(
        "The interest stood on the line for dividends.\nTaxable interest of $900 from a Form 1099-INT was left off ")
    assert [(ref.form, ref.line) for ref in cell.source.inputs[1:]] == [
        ("f1040", line) for line in ("11a", "15", "24", "33")]
    long = packet("much_to_explain")
    assert words(long, "f1040x")["explanation"] == "See attached statement"
    assert long.sheet("f1040x").cells["explanation"].statement == "explanation"
    assert page(long, "explanation").text == [long.explanation] and long.explanation.count("Because of this.") == 200
    foreign = packet("withholding", explanation="\u6211\u6f0f\u4e86\u4e00\u5f20\u8868")  # letters that the font lacks
    assert waits(foreign, "f1040x") == {"explanation": "not_printed"} and foreign.statements == []


@pytest.mark.parametrize("name", AMENDED)
def test_part_two_has_the_sentences_that_the_draft_shows(name):
    """The person reads them there before the forms are filled."""
    draft = material(name)[3]["amendment"].explanation
    assert packet(name, explanation=None).explanation.endswith("\n".join(draft) or "The corrected return is attached.")


def test_part_two_names_the_treaty_after_a_change_of_form():
    """A Form 1040 that becomes a Form 1040-NR: without it nothing explains why the income is less."""
    given = abroad.facts("China", abroad.w2(b1="40000", b2="4500", b16="40000", b17="1000"), treaty_exemption="claim")
    made = amended(given, *wrong_form()[1:])
    assert re.search(r"I claim the exemption of \$[\d,]+ of income under Article 20", words(made, "f1040x")["explanation"])


def test_a_spouse_who_died_stands_across_the_top_of_form_1040x():
    """i1040x p. 5: "Deceased," the name and the date of death."""
    given, told = widowed()
    was, history = less_withheld(given, "mfj")[1:]
    for said, top in (({}, "Deceased: {spouse.full}, {}"),
                      ({"taxpayer.spouse_died_on": "2025-06-09"}, "Deceased: {spouse.full}, June 9, 2025")):
        made = amended(given, was, history, said, profile=told)
        assert made.sheet("f1040x").top == top and made.sheet("f1040").top == ""
        question, = (q for q in made.questions if q.id == "spouse_died_on")
        assert CellAt(sheet="f1040x", line="top") in question.at
    assert packet("widowed", {"taxpayer.spouse_died_on": "2025-06-09"}).sheet("f1040").top == ""


def test_reasons_to_pick_from():
    """The examples of i1040x p. 10 where the lines that changed suggest one. More than one can be true; none is taken."""
    w2, other, child = ("I received another Form W-2 after I filed my return.",
                        "I received another Form 1099 after I filed my return.",
                        "I forgot to claim the child tax credit or the credit for other dependents.")
    for name, reasons in (
            ("withholding", [w2]), ("gain_and_wages", [w2]), ("another_line", [other]), ("state_tax_limit", []),
            ("head_of_household", ["Changing the filing status", child]), ("nonresident_return", [w2]),
            ("credits_taken_away", []), ("treaty_missed", [
                "I did not claim the exemption under article 20 of the income tax treaty between the United States and the "
                "People's Republic of China on my original return."])):
        asks = next(q for q in packet(name).questions if q.key == WHY)
        assert (asks.options, asks.control, asks.optional) == (reasons, "text", False), name
        for said in reasons:
            assert packet(name, {WHY: said}).explanation.split("\n")[:2].count(said) == 1
    assert PAPER_QUESTIONS["change_reason"].options == []


def test_dependents_on_form_1040x():
    """Its Part I is for a change in them: then all are listed again, and lines 25 and 27 count them (i1040x p. 10)."""
    key = "taxpayer.dependents_changed"
    first = packet("head_of_household")
    assert waits(first, "f1040x") == {"25": key, "27": key, "explanation": WHY}
    assert key not in asked(packet("withholding"))  # none then and none now
    given, was, told = withholding()
    claimed = was.model_copy(deep=True)
    for on in (False, True):
        claimed.forms["f1040"].boxes = {"dependent_1.child_tax_credit": FiledBox(checked=on, how="field")}
        assert (key in asked(amended(given, claimed, told))) == on
    no, yes = (packet("head_of_household", {key: said}) for said in (False, True))
    assert waits(no, "f1040x") == {"explanation": WHY}
    assert not {line for line in words(no, "f1040x") if line.startswith("dependent")}
    row = {line: value for line, value in words(yes, "f1040").items() if line.startswith("dependent")}
    assert row == {line: value for line, value in words(yes, "f1040x").items() if line.startswith("dependent")}
    assert row["dependent_1.relationship"] == "Child" and row["dependent_1.child_tax_credit"] is True
    assert details(yes, "f1040x")["dependent_1.first_name"] == "dependent_1.first"
    assert {at.line for at in by_hand(yes)["dependent_counts"].at} == {
        f"{line}{column}" for line in ("25", "27") for column in (".original", ".net_change", "")}
    # With the box for a couple that lived apart, which this income does not decide.
    for said in (False, True):
        apart = amended(*less_withheld(head_and_married(), "hoh"), {key: said, "taxpayer.separated_from_spouse": True})
        assert ["mfs_hoh_lived_apart" in ticks(apart, form) for form in ("f1040", "f1040x")] == [True, said]
    student = next(q for q in yes.questions if q.key == "dependent_1.full_time_student")
    assert {at.sheet for at in student.at} == {"f1040", "f1040x"}  # one answer for both places
    pen = packet("head_of_household", {key: True}, by_hand=[student.key])
    assert {(at.sheet, at.line) for at in by_hand(pen)["paper_question"].at} == {
        (sheet, student.key) for sheet in ("f1040", "f1040x")}


def test_an_overpayment_that_went_to_the_next_year_stays_there():
    """"You can't reverse" it (i1040x p. 10): 6,800 - 6,415 = 385, of which 100 are gone, and 285 are left."""
    behind = packet("applied").sheet("f1040").cells
    assert (behind["34"].value, behind["36"].value, behind["35a"].value) == (385, 100, 285)
    election, = behind["36"].source.inputs
    assert (behind["36"].source.kind, election.form, election.line) == ("filed", "f1040", "36")
    assert (behind["35a"].source.op, [(ref.form, ref.line) for ref in behind["35a"].source.inputs]) == (
        "subtract", [("f1040", "34"), ("f1040", "36")])


@pytest.mark.parametrize("form, was, withheld, now", [
    # 39,000 of taxable income: 4,445 of tax. 4,700 withheld and 255 too much; 4,900 were withheld, so 455, less 100.
    ("1040-NR", {"25a": 4700, "25d": 4700, "33": 4700, "34": 255, "35a": 155}, "4900", (455, 100, 355)),
    # Form 1040 had 15,750 of standard deduction and 2,675 of tax: 3,325 too much. It is 1,555.
    ("1040", {"12e": 15750, "14": 15750, "15": 24250, "16": 2675, "18": 2675, "22": 2675, "24": 2675, "25a": 6000,
              "25d": 6000, "33": 6000, "34": 3325, "35a": 3225}, "6000", (1555, 100, 1455))])
def test_what_went_to_the_next_year_from_either_form(form, was, withheld, now):
    given = abroad.facts("Brazil", abroad.w2(b1="40000", b2=withheld, b17="1000"), residency=student().residency)
    lines = {line: found.amount for line, found in compute_return(given).forms["f1040nr"].items()}
    if form == "1040":
        del lines["12"]
    filed = filed_before.filed(form=form, **{f"l{line}": amount for line, amount in {**lines, **was, "36": 100}.items()})
    cells = amended(given, filed, history(refund=was["35a"])).sheet("f1040nr").cells
    assert tuple(cells[line].value for line in ("34", "36", "35a")) == now
    election, = cells["36"].source.inputs
    assert (election.form, election.line) == ("f1040nr" if form == "1040-NR" else "f1040", "36")  # where it was made


def test_ticks_that_only_the_filed_return_has():
    given, was, told = withholding()
    ticked = was.model_copy(deep=True)
    for on in (False, True):
        ticked.forms["f1040"].boxes = {line: FiledBox(checked=on, how="field") for line in (
            "main_home_in_us", "presidential_campaign.you")}
        now = amended(given, ticked, told)
        assert ("main_home_in_us" in ticks(now, "f1040")) == on
    assert {"main_home_in_us", "presidential_campaign.you"} <= ticks(now, "f1040")
    assert asked(now) == {WHY, "taxpayer.digital_assets"}  # what was filed may be the mistake
    assert now.sheet("f1040").cells["main_home_in_us"].source.kind == "filed"
    told_now = given.model_copy(update={"answers": {**given.answers, "taxpayer.main_home_in_us": True}})
    assert amended(told_now, ticked, told).sheet("f1040").cells["main_home_in_us"].source.kind == "answer"
    _, _, done, _ = material("withholding")  # to compare the two, it is asked as for a new return
    assert asked(build_packet("compare", given, done, paper=PaperAnswers(), filed=ticked)) == {
        "taxpayer.main_home_in_us", "taxpayer.presidential_fund", "taxpayer.digital_assets"}


@pytest.mark.parametrize("name,form", BY_PROCEDURE.items())
def test_the_paper_procedure(name, form):
    """i1040x p. 2: of Form 1040-X only name, address, number and Part II, and "Amended" across the top of the return. Why
    the other form was the wrong one is a reason, and the draft has it; for the same form again it is asked."""
    other, given = name in ("wrong_form", "back_to_form_1040"), packet(name)
    assert (WHY in asked(given)) != other
    if not other:
        assert waits(given, "f1040x") == {"explanation": WHY}
        given = packet(name, {WHY: "My Form W-2 was corrected."})
        assert given.explanation.startswith("My Form W-2 was corrected.\nAmending Form 1040-NR for 2025: ")
    else:
        assert re.match(r"Form 1040(-NR)? attached, in place of the original Form 1040(-NR)?: I was a (non)?resident alien ",
                        given.explanation)
    assert keys(given)[:2] == ["f1040x", form]
    front = given.sheet("f1040x")
    assert front.cells.keys() == {"explanation"} and details(given, "f1040x") == NAMES | WHERE | SIGNER == (
        {line: blank.field for line, blank in front.blanks.items()})
    assert front.not_asked == ["amended_year", *(f"filing_status.{one}" for one in ("single", "mfj", "mfs", "hoh", "qss")),
                               "filing_status.spouse_or_qualifying_person_name"]
    marked = given.sheet(form).cells
    assert marked["special_processing.other"].value is True and marked["special_processing.other_text"].value == "Amended"
    assert marked["special_processing.other_text"].source.code == "amended_return"
    assert details(given, form) == NAMES | WHERE | SIGNER and by_hand(given)["signature"].at[0].sheet == "f1040x"
    assert "->" in given.explanation
    assert packet(name, explanation="My Form W-2 was corrected.").explanation == "My Form W-2 was corrected."


def test_no_packet():
    goal, given, done, arguments = material("withholding")
    draft = arguments["amendment"]
    open_ = draft.model_copy(update={"result": None, "missing": [Unable(code="refund_received_unknown")]})
    for changes, missing in (({"amendment": open_}, [{"code": "refund_received_unknown", "params": {}}]),
                             ({"amendment": None}, []), ({"filed": None}, [])):
        with pytest.raises(PacketError) as refused:
            build_packet(goal, given, done, paper=PaperAnswers(), **{**arguments, **changes})
        assert (refused.value.code, refused.value.params) == ("amendment_incomplete", {"missing": missing})
    # Where nothing could be recomputed there is no return to look at, and the draft still says why.
    with pytest.raises(PacketError) as refused:
        build_packet(goal, given, None, paper=PaperAnswers(), **{**arguments, "amendment": open_})
    assert refused.value.params == {"missing": [{"code": "refund_received_unknown", "params": {}}]}
    with pytest.raises(PacketError) as refused:
        build_packet("file", given, done.model_copy(update={"year": 2026}), paper=PaperAnswers())
    assert (refused.value.code, refused.value.params) == ("year_not_covered", {"year": 2026})
    # To compare or to estimate, it is the recomputed return alone.
    alone_ = build_packet("file", given, done, paper=PaperAnswers())
    for other in ("compare", "estimate"):
        same = build_packet(other, given, done, paper=PaperAnswers(), **{**arguments, "explanation": "Because."})
        assert (keys(same), same.explanation) == (["f1040"], None)
        assert same.model_dump() == {**alone_.model_dump(), "goal": other}


def test_a_student_below_half_time_has_an_answer_on_line_23_too():
    """Form 8863 (2025), p. 2: line 23 "No. Go to line 24", and there "No. Stop! Go to line 31 for this student"."""
    ticked = [{name for name in s.cells if name[:2] in ("23", "24", "25", "26")} for s in packet("not_the_first_credit").sheets
              if s.pack == "f8863"]
    assert {"23.no", "24.no"} in ticked and {"23.yes"} in ticked and {"23.no", "24.yes", "25.no", "26.yes"} in ticked
