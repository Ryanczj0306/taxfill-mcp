"""Whole households, each worked by hand from the official text and the tables at the top of ``test_compute_household.py``.
Invented people; where nothing else is said, a citizen born in 1990 with a Form W-2, in 2025.

Each row has what the hand calculation came to: filing status, taxable income, tax on it, and the refund (or, with a minus,
what is owed). Tax up to $100,000 is the Tax Table's, at the middle of its $50 step. The credits stand beside the row.

Child tax credit $2,200, up to $1,700 of it paid out, 15% of the wages above $2,500; other dependents $500. Earned income
credit with one child 2025: $4,328 at most, less 15.98% of what is above $23,350; without a child $649, less 7.65% of what is
above $10,620; the credit is read at the middle of a $50 step as well."""
from datetime import date

import pytest

from taxfill_core.checkup import STATUS_OF_BOX, _pack, checkup, checkup_facts
from taxfill_core.read_return import combine, filed_from_entries
from test_compute_household import MEXICO, _read_the_law_once, answered, person, row, worked  # noqa: F401

TODAY = date(2026, 4, 1)
BOX = {status: box for box, status in STATUS_OF_BOX.items()}

SINGLE, HEAD, JOINT, SEPARATE, SURVIVING = ("single", "head_of_household", "married_filing_jointly",
                                            "married_filing_separately", "qualifying_surviving_spouse")
KID = row("child", "2017-05-05")
APART = {"taxpayer.apart_last_six_months": True, "taxpayer.separated_from_spouse": True}
WIDOW = {"marital": "widowed", "born": "1975-03-01"}
COUPLE = {"marital": "married", "spouse": "citizen", "status": JOINT, "spouse_born": "1991-01-01"}


def one(**said):
    return {f"dependent_1.{k}": v for k, v in said.items()}


CASES = {
    # Pub. 501 (2025), Example of a daughter with a child: both are hers. 2,700 of credits, 2,225 of them against the tax
    # and 475 paid out; EIC 864.
    "a grandmother with a daughter of 22 and her child": (person(
        row("child", "2003-05-05"), row("grandchild", "2023-05-05"), wages=45000, withheld=3000, born="1975-03-01"), HEAD, 21375, 2225, 4339),
    # The income of the child does not matter for the status: i1040 (2025), p. 15. No credit.
    "a widow whose son of 20 earns too much": (person(
        row("child", "2005-05-05"), wages=60000, withheld=5000, **WIDOW, spouse_death_year=2024, says=one(income_under_limit=False)),
        SURVIVING, 28500, 2946, 2054),
    # Form 8332 gives away the child tax credit alone: i1040 (2025), pp. 14, 20 and 44.
    "a child released to the father": (person(
        KID, wages=30000, withheld=1500, says=one(can_be_claimed=False, released_to_other_parent=True)), HEAD, 6375, 638, 4123),
    # A child whose number is not for work: 500 at most, and the credit for a worker without a child, 312.
    "a child without a number for work": (person(
        KID, wages=15000, withheld=200, says=one(ssn_valid_for_work=False)), HEAD, 0, 0, 512),
    # Separate returns bring the earned income credit after six months apart: i1040 (2025), line 27a, Step 3.
    "a mother apart from her husband, in a home her sister pays": (person(
        KID, wages=30000, withheld=1500, marital="married", spouse="citizen", status=SEPARATE,
        says={**APART, "taxpayer.paid_home_cost": False}), SEPARATE, 14250, 1475, 5486),
    # Born February 14, 1960: 65 on February 13, 2025. i1040 (2025), line 12d, Death of spouse in 2025.
    "a wife who died the day she counted as 65": (person(
        wages=60000, withheld=3000, marital="widowed", born="1959-03-01", spouse="citizen", spouse_born="1960-02-14", spouse_death_year=2025,
        status=JOINT, says={"taxpayer.spouse_died_on": "2025-02-13"}), JOINT, 13300, 1333, 1667),
    "a wife who died a day before that": (person(
        wages=60000, withheld=3000, marital="widowed", born="1959-03-01", spouse="citizen", spouse_born="1960-02-14", spouse_death_year=2025,
        status=JOINT, says={"taxpayer.spouse_died_on": "2025-02-12"}), JOINT, 20900, 2093, 907),
    # Permanently disabled: no age limit. 500 of no tax; EIC with a child 4,328.
    "a disabled daughter of 30": (person(
        row("child", "1995-05-05"), wages=20000, withheld=500, born="1970-03-01", says=one(permanently_disabled=True)), HEAD, 0, 0, 4828),
    # 66, wife never in the US: head of household for the grandchild, no deduction for seniors, IRC 151(d)(5)(C)(v), and 1,600 for
    # the age, not the 2,000 of somebody unmarried, IRC 63(f)(3) and (g).
    "a senior with a wife abroad and a grandchild": (person(
        row("grandchild", "2015-05-05"), wages=60000, withheld=5000, born="1959-03-01", marital="married", spouse="abroad", status=HEAD),
        HEAD, 34775, 3833, 3367),
    # The same age, apart from his wife with his own child: not married under IRC 7703(b), so the 6,000 are his.
    "a senior apart from his wife, with a daughter": (person(
        row("child", "2010-05-05"), wages=60000, withheld=5000, born="1959-03-01", marital="married", spouse="citizen", status=HEAD,
        says=APART), HEAD, 28375, 3065, 4135),
    # At home for eight months only: no surviving spouse, but head of household.
    "a widow whose son lived elsewhere for a while": (person(
        row("child", "2010-05-05"), wages=70000, withheld=4000, **WIDOW, spouse_death_year=2023,
        says=one(lived_all_year=False)), HEAD, 46375, 5225, 975),
    "an uncle with a niece of 10": (person(
        row("other_relative", "2015-05-05"), wages=28000, withheld=1000, says=one(relation="niece_or_nephew")), HEAD, 4375, 438, 6281),
    # Placed by nobody: a member of the household and no foster child. 500, Single, EIC without a child is used up.
    "the child of friends": (person(
        row("foster_child", "2016-05-05"), wages=28000, withheld=1000, says=one(placed_by_agency=False)), SINGLE, 12250, 1235, 265),
    # Pub. 501 (2025), Table 4 with Citizen or Resident Test: the status, and no dependent.
    "a resident father whose child is no resident": (person(
        row("child", "2017-05-05", us="no", ssn=False), wages=60000, withheld=5000, visa=True), HEAD, 36375, 4025, 975),
    "a son of 17 in the year his father has been dead for two": (person(
        row("child", "2009-05-05"), year=2026, wages=70000, withheld=4000, **WIDOW, spouse_death_year=2024), SURVIVING, 37800, 4043, 457),
    # The spouse was a nonresident in the year of death: no joint return was open then.
    "a widow who could not have filed jointly": (person(
        row("child", "2015-05-05"), wages=70000, withheld=4000, **WIDOW, spouse_death_year=2024,
        says={"taxpayer.joint_return_was_open": False}), HEAD, 46375, 5225, 975),
    # Both need a number for work for the EIC. The child has one, and so has one spouse: enough for 2,200.
    "a couple of whom one has an ITIN": (person(
        row("child", "2019-05-05"), wages=30000, withheld=500, **COUPLE,
        says={"spouse.ssn_valid_for_work": False, "spouse.has_itin_or_atin": True}), JOINT, 0, 0, 2200),
    # A grandparent is not "your father or mother", and lives in Mexico: a dependent without a credit.
    "a grandmother in a home of her own": (person(
        row("grandparent", "1950-04-04", us=MEXICO, ssn=False), wages=70000, withheld=8000,
        says=one(lived_with_you=False, paid_home_cost=True)), SINGLE, 54250, 6855, 1145),
    # EIC on a joint return: 4,328 less 15.98% of what is above 30,470, 2,801.
    "a widower in the year of the death": (person(
        row("child", "2020-05-05"), wages=40000, withheld=1000, marital="widowed", spouse="citizen", spouse_born="1991-05-05",
        spouse_death_year=2025, status=JOINT), JOINT, 8500, 853, 5148),
    "a mother of 76 at home": (person(
        row("parent", "1950-04-04"), year=2026, wages=90000, withheld=9000, visa=True), HEAD, 65850, 7551, 1949),
    "a daughter of 17": (person(
        row("child", "2008-12-30"), wages=60000, withheld=5000, born="1970-03-01"), HEAD, 36375, 4025, 1475),
    "a student of 20 with wages of 9,000": (person(
        row("child", "2005-04-04"), wages=90000, withheld=6000, born="1974-03-01",
        **{**COUPLE, "spouse_born": "1975-01-01"}, says=one(full_time_student=True, income_under_limit=False)), JOINT, 58500, 6546, -46),
    "a son of 25 with an income of 6,000": (person(
        row("child", "2000-04-04"), wages=55000, withheld=5000, born="1974-03-01", says=one(income_under_limit=False)), SINGLE, 39250, 4475, 525),
    # 26 years old, his sister 17: a child for the EIC. 500 of 438 tax; EIC 3,581.
    "a brother who raises his sister": (person(
        row("sibling", "2008-04-04"), wages=28000, withheld=1000, born="1999-03-01"), HEAD, 4375, 438, 4581),
    # Only the filer's own number is missing: 500 for the child instead of 2,200, and no EIC.
    "a father with an ITIN": (person(
        KID, wages=45000, withheld=3000, visa=True, says={"taxpayer.ssn_valid_for_work": False, "taxpayer.has_itin_or_atin": True}),
        HEAD, 21375, 2225, 1275),
    "a husband who moved out in August": (person(
        KID, wages=52000, withheld=4000, marital="married", spouse="citizen", status=SEPARATE), SEPARATE, 36250, 4115, 2085),
    "a wife apart since April": (person(
        KID, wages=32000, withheld=1500, marital="married", spouse="citizen", status=HEAD, says=APART), HEAD, 8375, 838, 5804),
    "a widow three years after": (person(
        row("child", "2014-05-05"), year=2026, wages=62000, withheld=4000, **WIDOW, spouse_death_year=2023), HEAD, 37850, 4191, 2009),
}


@pytest.mark.parametrize("name", CASES)
def test_a_household_worked_by_hand(tmp_path, name):
    given, status, taxable, tax, refund = CASES[name]
    done, back, _ = worked(tmp_path, given)
    lines = done.forms["f1040"]
    assert (done.filing_status, lines["15"].amount, lines["16"].amount, back) == (status, taxable, tax, refund)


# ── a return that was sent ───────────────────────────────────────────────────
MOTHER = one(lived_with_you=False, paid_home_cost=True)
# (who, status sent, taxable income, tax, credit for the people on line 19, and the refund on the paper; the refund here; what
# the answers say of the status sent). Married people who live apart may choose, so the last one said "separately".
SENT = {
    # 71,375 as head: 1,700 + 12% x 47,850 + 22% x 6,525 = 8,877.50. Single 79,250: 12,354.50.
    "head of household for a mother in India": (person(
        row("parent", "1958-04-04", us="no", ssn=False), wages=95000, withheld=12000, visa=True, says=MOTHER),
        HEAD, 71375, 8878, 0, 3122, -355),
    # 44,250 as single: 1,192.50 + 12% x 32,350 = 5,074.50. As head with the credit of 500: 4,025 - 500.
    "single, with a brother at home": (person(row("sibling", "1995-04-04"), wages=60000, withheld=5000),
        SINGLE, 44250, 5075, 0, -75, 1475),
    "the credit of 500 for a father in Mexico": (person(
        row("parent", "1957-04-04", us=MEXICO, ssn=False), wages=70000, withheld=8000, says=MOTHER), HEAD, 46375, 5225, 500, 3275, 2775),
    "head of household after a move in August": (person(
        KID, wages=52000, withheld=4000, marital="married", spouse="citizen", status=SEPARATE, says={"taxpayer.apart_last_six_months": False}),
        HEAD, 28375, 3065, 2200, 3135, 2085),
    # Nothing to find: a father in a home of his own that she pays, for whom she took the status and no credit.
    "head of household for a father in Mexico": (person(
        row("parent", "1957-04-04", us=MEXICO, ssn=False), wages=70000, withheld=8000, says=MOTHER), HEAD, 46375, 5225, 0, 2775, 2775),
}


@pytest.mark.parametrize("name", SENT)
def test_a_return_that_was_sent(tmp_path, name):
    given, status, taxable, tax, credit, sent, here = SENT[name]
    _, _, ws = answered(tmp_path, given)
    boxes = given[3][0][1]
    wages, withheld = (round(float(boxes[b])) for b in ("1", "2"))
    lines = {"1a": wages, "1z": wages, "9": wages, "11a": wages, "11b": wages, "12e": wages - taxable, "14": wages - taxable,
             "15": taxable, "16": tax, "18": tax, "19": credit, "21": credit, "22": tax - credit, "24": tax - credit, "25a": withheld,
             "25d": withheld, "33": withheld, "34": max(sent, 0), "35a": max(sent, 0), "37": max(-sent, 0)}
    assert withheld - tax + credit == sent
    zero = {f.line: "0" for f in _pack("f1040", 2025).fields if f.type == "money"}
    paper = combine([filed_from_entries("1040", {**zero, **lines}, filing_status=BOX[status])])
    facts = checkup_facts(ws, today=TODAY)
    found = checkup(paper, facts, None, today=TODAY)
    outcome = found.totals.recomputed.outcome
    assert {"refund": 1, "owed": -1, "even": 0}[outcome.kind] * outcome.amount == here
    assert found.totals.difference == here - sent and bool(found.line_diffs) == (here != sent)
    other = facts.facts.filing_status != status
    assert ("other_filing_status" in found.form_check.conditions) == other and bool(found.form_check.status_answers) == other
