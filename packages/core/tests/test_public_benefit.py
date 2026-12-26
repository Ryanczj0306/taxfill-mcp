"""Schedule 3-A (2026): the refunded portion of four refundable credits as a PRWORA federal public benefit
(Phase J JT1c, pitfall P-023). All data synthetic: hypothetical demo households, demo figures.

The rule is final (T.D. 10064) and covers calendar year 2026. While it was a proposal (REG-119882-25) the point counted
the money and only the low end left it out; a test that said so says in its first lines what it was.
The estimator cases run on the shipped 2026 pack (its credits block landed in JT1d), all on one day of the filing season:
a status counts on the day the return is filed.
"""
from __future__ import annotations

import typing
from datetime import date
from functools import partial
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from taxfill_core import estimate, scenarios
from taxfill_core.benefit_status import benefit_view, read_status
from taxfill_core.datadir import knowledge_dir
from taxfill_core.estimate import IncomeSnapshot, safe_harbor_inputs_from_estimate
from taxfill_core.knowledge import KnowledgePack, load_knowledge
from taxfill_core.schemas.profile import (
    Answer,
    Dependent,
    Household,
    Identity,
    Immigration,
    Profile,
    Provenance,
    QualifiedAlienStatus,
    ResidencyFacts,
    Spouse,
    VisaPeriod,
)

US = Provenance.user_stated()
TODAY = date(2027, 2, 1)
estimate_refund = partial(estimate.estimate_refund, today=TODAY)
compare_scenarios = partial(scenarios.compare_scenarios, today=TODAY)


def _ans(v):
    return Answer(value=v, provenance=US)


# Without a date of birth the range also holds the figure of a person of 65.
_BORN = _ans(date(1990, 6, 1))


def _kids():
    return [Dependent(name=f"Child {i}", relationship="child", dob=date(2018 + i, 3, 1), has_ssn=True, provenance=US)
            for i in (1, 2)]


def _resident_visa(status: str = "H-1B", year: int = 2026):
    """A hypothetical visa holder in the U.S. all year for several years — a resident alien for tax."""
    first = year - 4
    return (Immigration(visa_timeline=[VisaPeriod(status=status, start=date(first, 1, 2), provenance=US)]),
            ResidencyFacts(days_in_us={y: _ans(365) for y in range(first, year + 1)}))


def _period(status: str, start: str, end: str | None = None) -> VisaPeriod:
    return VisaPeriod(status=status, start=date.fromisoformat(start), end=end and date.fromisoformat(end), provenance=US)


def _kind(profile: Profile, today: date = TODAY) -> str:
    return benefit_view(profile, 2026, today)[0].kind


def _single_parent(*, us_person=False, status: str = "H-1B", answer: str | None = None) -> Profile:
    imm, rf = _resident_visa(status)
    return Profile(
        household=Household(marital_status=_ans("unmarried"), filing_status=_ans("single"), dependents=_kids()),
        identity=Identity(us_person=_ans(us_person), dob=_BORN,
                          qualified_alien_status=_ans(answer) if answer is not None else None),
        immigration=None if us_person else imm,
        residency_facts=None if us_person else rf,
    )


def _couple(spouse: Spouse | None, status: str | None = "married_filing_jointly", **identity) -> Profile:
    """An H-1B parent, unless ``identity`` says otherwise, and ``spouse``, with the two children."""
    imm, rf = _resident_visa()
    return Profile(
        household=Household(marital_status=_ans("married"), filing_status=_ans(status) if status else None,
                            dependents=_kids(), spouse=spouse),
        identity=Identity(**{"us_person": _ans(False), "dob": _BORN, **identity}), immigration=imm, residency_facts=rf)


def _visa_spouse() -> Spouse:
    imm, rf = _resident_visa()
    return Spouse(us_person=_ans(False), dob=_BORN, immigration=imm, residency_facts=rf)


_INCOME = IncomeSnapshot(wages=30_000, federal_withholding=1_500)
_BOTH = IncomeSnapshot(wages=30_000, federal_withholding=1_500,
                       spouse=IncomeSnapshot(wages=12_000, federal_withholding=300))
# By hand. Single, two children, wages 30,000: EIC 7,316 - 21.06% x (30,025 - 23,890) = 6,024; tax on 13,900 = 1,423, so
# the ACTC is 4,400 - 1,423 = 2,977. Nothing of the two is needed for tax: 9,001 is refunded.
_SINGLE_REFUNDED = 9_001


def _amount(est, slot: str) -> int:
    return sum(c.amount for c in est.composition if c.slot == slot)


def _figures(est) -> tuple[int, int, int]:
    return est.low, est.point, est.high


def _benefit(est, section_b: int = 0) -> int:
    """Schedule 3-A lines 1a-6, from the estimate's own ledger: the affected credits over the total tax less
    ``section_b`` (Schedule 2 line 20)."""
    affected = -sum(_amount(est, s) for s in ("eitc", "actc_refundable", "aotc_refundable"))
    return max(0, affected - max(0, _amount(est, "total_tax") - section_b))


def _held(est) -> int:
    """What the estimate leaves out, a ledger row of its own; the composition adds up with it."""
    assert sum(c.effect for c in est.composition) == est.point
    return _amount(est, "public_benefit_held_back")


def _schedule_3a_note(est) -> str:
    notes = [a for a in est.assumptions if a.startswith("Schedule 3-A")]
    assert len(notes) == 1, est.assumptions
    return notes[0]


def test_p023_the_2026_block_reads_its_sources():
    # Was: rule_status 'proposed', the proposal's applicability and a definition that cited 1641(b) only.
    block = load_knowledge("federal", 2026).federal_public_benefit
    assert block is not None and block.rule_status == "final"
    assert '"applies to taxable years ending on or after December 23, 2026"' in block.applicability
    assert "calendar year 2026" in block.applicability
    assert block.affected_credits == ["eitc", "actc_refundable", "aotc_refundable", "adoption_refundable"]
    assert "subtitle A of the Code" in block.refunded_portion
    assert "one spouse" in block.joint_return_rule and "on the date the taxpayer files" in block.status_date_rule
    assert "8 U.S.C. 1641" in block.qualified_alien_definition and "1641(b)" not in block.qualified_alien_definition
    assert block.citation.url.endswith("/FR-2026-12-23/pdf/2026-26208.pdf") and "T.D. 10064" in block.citation.source
    assert "91 FR 85190" in block.citation.source
    # The profile's answers are the block's categories, plus the three that are not 1641 categories.
    categories = {c.id for c in (*block.qualified_categories, *block.statute_also_includes)}
    assert categories | {"us_citizen", "us_national", "none_of_these"} == set(typing.get_args(QualifiedAlienStatus))
    assert {c.cite for c in block.statute_also_includes} == {"8 U.S.C. 1641(c)(1)-(3)", "8 U.S.C. 1641(c)(4)"}
    # Every category is a yes by itself but one: the IRS has to find that a battered alien's case counts.
    kinds = {v: _kind(_single_parent(answer=v)) for v in typing.get_args(QualifiedAlienStatus)}
    assert {v: k for v, k in kinds.items() if k != "qualified"} == {
        "battered_alien": "agency_decides", "none_of_these": "not_listed"}
    # No block before the schedule exists.
    assert load_knowledge("federal", 2025).federal_public_benefit is None


def test_p023_a_2026_credits_block_needs_the_public_benefit_block():
    base = knowledge_dir() / "federal"
    data = yaml.safe_load((base / "2026.yaml").read_text(encoding="utf-8"))
    assert data["credits"]                                   # the shipped pack: credits AND the block
    KnowledgePack.model_validate(data)
    data.pop("federal_public_benefit")
    with pytest.raises(ValidationError, match="no federal_public_benefit block"):
        KnowledgePack.model_validate(data)
    # Was: 'final' refused. The estimator takes the money out of the point now, which a proposal would not justify.
    data = yaml.safe_load((base / "2026.yaml").read_text(encoding="utf-8"))
    data["federal_public_benefit"]["rule_status"] = "proposed"
    with pytest.raises(ValidationError):
        KnowledgePack.model_validate(data)


def test_p023_an_h1b_household_is_not_paid_the_refunded_part():
    # Was: the point kept the money and only the low end left it out.
    est = estimate_refund(_single_parent(), 2026, _INCOME)
    citizen = estimate_refund(_single_parent(us_person=True), 2026, _INCOME)
    assert _figures(citizen) == (1_500 + _SINGLE_REFUNDED,) * 3 and _held(citizen) == 0
    assert _figures(est) == (1_500,) * 3
    assert _held(est) == _benefit(est) == _SINGLE_REFUNDED
    # As on the form, the credits keep their full lines: only the new row and the bottom line differ.
    assert [c for c in est.composition if c.slot not in ("public_benefit_held_back", "bottom_line")] == [
        c for c in citizen.composition if c.slot != "bottom_line"]
    note = _schedule_3a_note(est)
    assert note.startswith("Schedule 3-A lowers this estimate by $9,001: the refunded part of the credits is not paid")
    assert "your recorded status, 'H-1B', is not on the list of 8 U.S.C. 1641" in note
    assert any(c.startswith("This estimate rises by $9,001 if you are") and "A green card" in c
               and "identity.qualified_alien_status" in c for c in est.what_would_change_it)


def test_p023_the_answer_carries_the_rule_in_plain_words():
    est = estimate_refund(_single_parent(), 2026, _INCOME)
    rule = [a for a in est.assumptions if a.startswith("The rule behind Schedule 3-A")]
    assert len(rule) == 1 and "proposed" not in rule[0]
    for words in ("is final (T.D. 10064", load_knowledge("federal", 2026).federal_public_benefit.applicability,
                  "Your status on the day you file the return that first claims the credit counts",
                  "a green card that comes before that day brings the money back",
                  "On a joint return one spouse is enough", "Tax residency is not the test",
                  # The groups by name: "a few others" told nobody that they are meant.
                  "green-card holders", "granted asylum", "refugees", "paroled into the U.S. for at least one year",
                  "removal is withheld", "conditional entrants", "Cuban and Haitian entrants",
                  "Micronesia, the Marshall Islands and Palau", "T status", "battered family members",
                  "An application for asylum or for a green card is not enough",
                  # 1.32-4(e), Examples 4 and 5.
                  "an amended return does not, except for a credit that return claims for the first time"):
        assert words in rule[0], words
    assert any("2026-26208" in c.url for c in est.citations)


@pytest.mark.parametrize("case,filing_status,born,child,income,us_person", [
    ("e04b_hoh_one_child_refundable", "head_of_household", date(1994, 10, 8), date(2020, 3, 2), (27_500, 400), True),
    ("e04c_hoh_h1b_refunded_part_held_back", "head_of_household", date(1994, 10, 8), date(2020, 3, 2), (27_500, 400),
     False),
    ("e12_eic_no_child", "single", date(1998, 4, 30), None, (17_000, 300), True),
])
def test_p023_the_hand_cases_of_another_author(case, filing_status, born, child, income, us_person):
    data = yaml.safe_load((Path(__file__).parent / f"data/hand_cases_2026/{case}.yaml").read_text(encoding="utf-8"))
    lines, schedule = data["expected"]["lines"], data["expected"]["schedule_3a"]
    profile = _single_parent(us_person=us_person)
    profile.identity.dob = _ans(born)
    profile.household.filing_status = _ans(filing_status)
    profile.household.hoh_qualifying_person = _ans(True) if child else None
    profile.household.dependents = [Dependent(name="Child", relationship="child", dob=child, has_ssn=True,
                                              provenance=US)] if child else []
    wages, withheld = income
    est = estimate_refund(profile, 2026, IncomeSnapshot(wages=wages, federal_withholding=withheld))
    assert (_amount(est, "total_tax"), -_amount(est, "eitc"), -_amount(est, "actc_refundable")) == (
        lines["24a"], lines["27a"], lines.get("28", 0))
    assert (_benefit(est), _held(est)) == (schedule["6"], lines["32b"])
    assert _figures(est) == (data["expected"]["refund"],) * 3
    if case.startswith("e12"):  # its doubts work the other answer: "line 32b = 101 ... and a refund of 300"
        profile.identity.us_person, profile.identity.qualified_alien_status = _ans(False), _ans("none_of_these")
        profile.immigration, profile.residency_facts = _resident_visa()
        est = estimate_refund(profile, 2026, IncomeSnapshot(wages=wages, federal_withholding=withheld))
        assert _held(est) == 101 and _figures(est) == (300,) * 3


def test_p023_an_lpr_household_is_unchanged():
    est = estimate_refund(_single_parent(us_person=True), 2026, _INCOME)
    assert _benefit(est) > 0
    assert est.low == est.point == est.high
    note = _schedule_3a_note(est)
    assert "holds nothing back: you are recorded as a U.S. citizen or green-card holder" in note
    # A recorded answer decides, whatever the visa timeline says.
    est = estimate_refund(_single_parent(answer="refugee"), 2026, _INCOME)
    assert est.low == est.point == est.high and "you are recorded as a refugee" in _schedule_3a_note(est)


def test_p023_t_status_qualifies_and_a_battered_alien_waits_for_the_irs():
    # Was: both 1641(c) groups an open reading, because the proposed definition cited 1641(b) only. The final one cites
    # all of 1641: T status is a yes, and a battered alien's case rests on a finding only the IRS can make.
    for profile in (_single_parent(answer="t_nonimmigrant"), _single_parent(status="T-1")):
        est = estimate_refund(profile, 2026, _INCOME)
        assert _figures(est) == (1_500 + _SINGLE_REFUNDED,) * 3 and "holds nothing back" in _schedule_3a_note(est)
    est = estimate_refund(_single_parent(answer="battered_alien"), 2026, _INCOME)
    assert _figures(est) == (1_500, 10_501, 10_501) and _held(est) == 0
    note = _schedule_3a_note(est)
    assert "counts only if the IRS finds" in note and "$1,500: count on that figure until the IRS has decided" in note
    assert any(c.startswith("The IRS decides whether a battered alien's case counts") for c in est.what_would_change_it)
    # A citizen or green-card holder is a yes, whatever the IRS would find.
    est = estimate_refund(_single_parent(us_person=True, answer="battered_alien"), 2026, _INCOME)
    assert _figures(est) == (10_501,) * 3
    # Beside a filer whose status is not recorded the row asks for it, and promises no amount: a no would leave the
    # spouse's case open.
    couple = _nothing_recorded("married_filing_jointly")
    couple.household.spouse.qualified_alien_status = _ans("battered_alien")
    est = estimate_refund(couple, 2026, _INCOME)
    row = next(c for c in est.what_would_change_it if c.startswith("Record identity.qualified_alien_status"))
    assert "household.spouse.qualified_alien_status" not in row and row.endswith("(one spouse is enough on a joint return).")


def test_p023_a_joint_return_needs_only_one_qualifying_spouse():
    # By hand, wages 30,000: no tax under the 32,200 standard deduction, EIC 7,316 and ACTC 3,400.
    one = estimate_refund(_couple(Spouse(us_person=_ans(True))), 2026, _INCOME)
    assert _benefit(one) == 10_716 and _figures(one) == (12_216,) * 3
    assert "your spouse is recorded as a U.S. citizen or green-card holder" in _schedule_3a_note(one)
    assert _figures(estimate_refund(_couple(_visa_spouse(), qualified_alien_status=_ans("lpr")), 2026, _INCOME)) == (
        12_216,) * 3
    # Was: the point kept the money when neither spouse qualifies.
    neither = estimate_refund(_couple(_visa_spouse()), 2026, _INCOME)
    assert _held(neither) == 10_716 and _figures(neither) == (1_500,) * 3
    assert any("you or your spouse is" in c for c in neither.what_would_change_it)
    # A spouse whose answer is missing could still be the one who qualifies: the high end alone counts the money. Was: the
    # point counted it too, although the only recorded answer is a no. A spouse abroad (us_person False) is no different.
    for spouse in (Spouse(), None, Spouse(us_person=_ans(False))):
        est = estimate_refund(_couple(spouse), 2026, _INCOME)
        assert _held(est) == 10_716 and _figures(est) == (1_500, 1_500, 12_216)
        assert "$12,216: count on that only once your status is settled" in _schedule_3a_note(est)
        assert any("household.spouse.qualified_alien_status" in c and "one spouse is enough" in c
                   and c.endswith("If one of you qualifies, this estimate rises by $10,716.")
                   for c in est.what_would_change_it)
        # One yes settles the return, recorded spouse or not.
        assert _figures(estimate_refund(_couple(spouse, us_person=_ans(True)), 2026, _INCOME)) == (12_216,) * 3


def test_p023_a_separate_return_counts_its_own_filer_only():
    # By hand, wages 30,000 and 12,000: separate, no EIC, ACTC 2,977 on the parent's return and nothing on the other.
    status = "married_filing_separately"
    est = estimate_refund(_couple(Spouse(us_person=_ans(True)), status), 2026, _BOTH)
    assert _held(est) == 2_977 and _figures(est) == (1_800,) * 3          # the citizen spouse is on another return
    est = estimate_refund(_couple(_visa_spouse(), status, qualified_alien_status=_ans("asylee")), 2026, _BOTH)
    assert _held(est) == 0 and _figures(est) == (4_777,) * 3


def test_p023_every_status_in_the_range_follows_its_own_answer():
    # Unmarried and no status recorded: each candidate loses its refunded part.
    profile = _single_parent()
    profile.household.filing_status = None
    est = estimate_refund(profile, 2026, _INCOME)
    assert _figures(est) == (1_500,) * 3
    assert {c.status: c.bottom_line for c in est.comparison.candidates} == {"single": 1_500, "head_of_household": 1_500}
    # Married to a citizen: the joint return is paid, the parent's separate return is not. By hand, joint: tax 983 paid
    # by the child credit, EIC 5,028 and ACTC 3,400.
    est = estimate_refund(_couple(Spouse(us_person=_ans(True)), None), 2026, _BOTH)
    assert _figures(est) == (1_800, 10_228, 10_228)
    assert {c.status: c.bottom_line for c in est.comparison.candidates} == {
        "married_filing_jointly": 10_228, "married_filing_separately": 1_800}
    assert "On another filing status or reading in this range up to $2,977" in _schedule_3a_note(est)


def _nothing_recorded(status: str | None = None) -> Profile:
    return Profile(
        identity=Identity(dob=_BORN),
        household=Household(marital_status=_ans("married"), filing_status=_ans(status) if status else None,
                            dependents=_kids(), spouse=Spouse(dob=_BORN)))


def test_p023_an_open_answer_lowers_every_figure_of_the_range():
    # By hand, wages 30,000 each, 1,500 withheld from one. Joint: tax 2,843 paid by the child credit, EIC 1,237 and ACTC
    # 1,557 on top. Separate: ACTC 2,977 on one return, 1,423 owed on the other. Without the refunded part the joint
    # figure is 1,500 and the separate one 77, so the low end is not the headline's.
    income = _INCOME.model_copy(update={"spouse": IncomeSnapshot(wages=30_000)})
    est = estimate_refund(_nothing_recorded(), 2026, income)
    assert est.filing_status_used == "married_filing_jointly"
    assert _figures(est) == (77, 4_294, 4_294) and _held(est) == 0
    note = _schedule_3a_note(est)
    assert note.startswith("Schedule 3-A may hold back $2,794")
    assert "about $1,500: count on that figure until your status is recorded" in note
    # The row that asks names what this estimate loses, 2,794. It named the separate return's 2,977.
    ask = next(c for c in est.what_would_change_it if "Record identity.qualified_alien_status" in c)
    assert ask.endswith("With 'none_of_these' for both this estimate falls by $2,794.") and "2,977" not in ask


def test_p023_the_amount_that_is_asked_for_is_the_estimate_s_own():
    # By hand, one child, wages 40,000 and 10,000, 2,000 and 500 withheld. Joint: tax on 17,800 = 1,783, paid by the child
    # credit; ACTC 2,200 - 1,783 = 417 and EIC 4,427 - 15.98% x (50,025 - 31,160) = 1,412, so 1,829 of 4,329. Separate:
    # tax on 23,900 = 2,623 - 2,200 = 423, so 2,000 + 500 - 423 = 2,077 whatever the status is.
    profile = _nothing_recorded()
    profile.household.dependents = _kids()[:1]
    income = IncomeSnapshot(wages=40_000, federal_withholding=2_000,
                            spouse=IncomeSnapshot(wages=10_000, federal_withholding=500))
    est = estimate_refund(profile, 2026, income)
    assert _figures(est) == (2_077, 4_329, 4_329)
    ask = next(c for c in est.what_would_change_it if "Record identity.qualified_alien_status" in c)
    assert "low end" not in ask and ask.endswith("falls by $1,829.")


def test_p023_the_deduction_method_of_two_returns_follows_what_is_paid():
    # By hand, no withholding. Both standard: the parent's ACTC is 2,977, the spouse owes 2,623. Both itemized (IRC
    # 63(c)(6)(A)): the parent has nothing to deduct, so the ACTC falls to 1,045, but the spouse owes 1,003. With the
    # refunded credits the first is better, 354 to 42; without them the second is, -1,003 to -2,623.
    income = IncomeSnapshot(wages=30_000, spouse=IncomeSnapshot(wages=40_000, itemized_deductions=30_000))
    status = "married_filing_separately"
    est = estimate_refund(_nothing_recorded(status), 2026, income)
    assert _figures(est) == (-1_003, 354, 354)
    est = estimate_refund(_couple(_visa_spouse(), status), 2026, income)
    assert _figures(est) == (-1_003,) * 3 and _held(est) == 1_045
    # What the rule costs the couple is the way from 354 to -1,003, more than the 1,045 on the ledger.
    note = _schedule_3a_note(est)
    assert note.startswith("Schedule 3-A lowers this estimate by $1,357") and "the other deduction method" in note
    # While the status is open both rows say the same amount, and why it is not the 2,977 of the credits.
    est = estimate_refund(_nothing_recorded(status), 2026, income)
    note = _schedule_3a_note(est)
    assert "may hold back $2,977" in note and "Without it and with the other deduction method" in note
    assert "owing about $1,003: count on that figure until your status is recorded" in note
    assert any(c.endswith("With 'none_of_these' this estimate falls by $1,357.") for c in est.what_would_change_it)
    # With 45,000 of wages the itemized return has tax for the whole credit: nothing is left to hold back, and the
    # answer still names what the rule costs. By hand, standard: tax 3,223, ACTC 1,177, the spouse owes 2,623. Itemized:
    # tax 5,155 less 4,400 = 755, the spouse owes 1,003.
    income = income.model_copy(update={"wages": 45_000})
    est = estimate_refund(_couple(_visa_spouse(), status), 2026, income)
    assert _figures(est) == (-1_758,) * 3 and _held(est) == 0
    assert _schedule_3a_note(est).startswith("Schedule 3-A lowers this estimate by $312")


def test_p023_the_high_end_itemizes_the_known_state_tax_when_the_status_is_in_doubt():
    # By hand, single, two children, wages 45,000, 1,500 withheld. EIC 7,316 - 21.06% x (45,025 - 23,890) = 2,865.
    # Standard: tax on 28,900 = 3,223, ACTC 1,177. State tax of 30,000 itemized: tax on 15,000 = 1,555, ACTC 2,845.
    # Without the refunded part both come to the 1,500 that was withheld. Was: a high end of 5,542 for the parent in doubt.
    income = IncomeSnapshot(wages=45_000, federal_withholding=1_500, other_state_local_taxes=30_000)
    assert _figures(estimate_refund(_single_parent(status="Parole"), 2026, income)) == (1_500, 1_500, 7_210)
    assert _figures(estimate_refund(_nothing_recorded("single"), 2026, income)) == (1_500, 5_542, 7_210)
    assert _figures(estimate_refund(_single_parent(us_person=True), 2026, income)) == (5_542, 5_542, 7_210)
    assert _figures(estimate_refund(_single_parent(), 2026, income)) == (1_500,) * 3


@pytest.mark.parametrize("status,kind", [
    *((s, "listed") for s in (
        "LPR", "lpr (conditional)", "Green card", "Green card holder", "Lawful permanent resident", "Permanent resident",
        "conditional permanent resident", "Asylee", "asylum granted", "refugee", "T-1", "t2", "T-1 nonimmigrant")),
    *((s, "unlisted") for s in (
        "H-1B", "h1b", "H1B1", "H-1B, I-485 pending", "F-1", "F-1 OPT", "STEM OPT", "J-1", "H-4", "H-4 EAD", "L-1A", "TN",
        "O-1", "E-3", "U-1", "K-1", "B-2", "ESTA", "Undocumented", "No status", "Out of status")),
    # Neither ends an earlier status by itself, and neither is one of the groups: the law says "granted asylum" and
    # "lawfully admitted for permanent residence".
    *((s, "beside") for s in ("TPS", "DACA", "Green card pending", "AOS pending", "I-485", "I-485 pending")),
    *((s, "asylum") for s in ("Asylum pending", "Asylum applicant", "I-589 filed", "F-1, asylum pending")),
    # Any text that began with a green card, T-1 or a letter and a digit was taken for that status. What fits no whole
    # expression settles nothing. U4U is parole for Ukrainians, A5 the work permit of a person granted asylum.
    *((s, "unclear") for s in (
        "Green card in 2028", "Green card expected 2027", "Green card denied", "Green card lottery winner",
        "Green card sponsored by employer", "Green card revoked", "Green card abandoned", "LPR - expired",
        "LPR surrendered (I-407)", "Permanent resident (abandoned 2025)", "Permanent resident of Canada", "T1 denied",
        "T4 slip", "T7", "T-1 pending (I-914)", "U4U", "U4U parole", "U9", "A5", "A5 (asylum granted)", "(a)(5) EAD", "E11",
        "Parolee", "Parole (2 years, U4U)", "H-1B, green card since 2026", "F-1, granted asylum",
        "H-1B, VAWA petition pending", "VAWA self-petition", "other")),
])
def test_p023_a_status_is_read_as_a_whole_expression(status, kind):
    assert read_status(status)[0] == kind
    profile = _single_parent(status=status)
    profile.identity.citizenship_country = _ans("India")
    assert _kind(profile) == {"listed": "qualified", "unclear": "doubtful"}.get(kind, "not_listed")


def test_p023_words_that_settle_nothing_promise_nothing():
    # Both were a firm 10,501. "Green card denied" is no green card, and U4U may be parole of a year or more.
    for status in ("Green card denied", "U4U"):
        est = estimate_refund(_single_parent(status=status), 2026, _INCOME)
        assert _figures(est) == (1_500, 1_500, 10_501) and _held(est) == _SINGLE_REFUNDED
        note = _schedule_3a_note(est)
        assert f"your recorded status, '{status}', does not say whether you are on the list" in note
        assert "This estimate leaves that money out. With it the result is a refund of about $10,501" in note
        assert any(c.startswith("Record identity.qualified_alien_status")
                   and c.endswith("If you qualify, this estimate rises by $9,001.") for c in est.what_would_change_it)


@pytest.mark.parametrize("periods,card,kind", [
    # In force on the day of filing: a change before that day counts, 1.32-4(e), Example 3.
    ([("H-1B", "2022-01-02", "2026-11-14"), ("LPR", "2026-11-15", None)], None, "qualified"),
    ([("H-1B", "2022-01-02", None), ("LPR", "2026-11-15", None)], None, "qualified"),
    ([("LPR", "2026-11-15", None), ("H-1B", "2022-01-02", None)], None, "qualified"),    # whatever the order
    ([("Refugee", "2020-05-01", None), ("LPR", "2022-05-01", "2027-12-31")], None, "qualified"),
    ([("Asylee", "2020-05-01", None), ("TPS", "2026-05-01", None)], None, "qualified"),  # TPS ends nothing
    ([("H-1B", "2022-01-02", None)], "2026-11-15", "qualified"),                         # identity.lpr_start
    # Not begun yet: it counts only if it has begun on that day. These were a firm yes.
    ([("H-1B", "2022-01-02", "2027-12-31"), ("LPR", "2028-01-01", None)], None, "doubtful"),
    ([("F-1", "2022-01-02", None), ("Asylee", "2027-12-01", None)], None, "doubtful"),
    ([("H-1B", "2022-01-02", None)], "2028-01-01", "doubtful"),
    # Over: these were a firm yes too.
    ([("T-1", "2018-01-02", "2020-06-30")], None, "doubtful"),
    ([("LPR", "2019-01-02", "2024-05-31"), ("H-1B", "2024-06-01", None)], None, "not_listed"),
    # A visa from the same day or later speaks against a listed status that was left without an end date.
    ([("LPR", "2024-06-01", None), ("H-1B", "2024-06-01", None)], None, "doubtful"),
    ([("H-1B", "2024-06-01", None), ("LPR", "2024-06-01", None)], None, "doubtful"),
    ([("Green card", "2019-01-02", None), ("B-2", "2026-01-02", None)], None, "doubtful"),
    # An earlier parole is still in force beside TPS; its length is not known. This was a firm no.
    ([("Parolee", "2023-05-01", None), ("TPS", "2024-05-01", None)], None, "doubtful"),
])
def test_p023_only_a_status_in_force_on_the_day_of_filing_counts(periods, card, kind):
    profile = _single_parent()
    profile.immigration.visa_timeline = [_period(*p) for p in periods]
    profile.identity.lpr_start = _ans(date.fromisoformat(card)) if card else None
    assert _kind(profile) == kind


def test_p023_us_person_alone():
    # The field says "a U.S. citizen or green-card holder": a yes, but not before the green card has begun, and a no says
    # nothing about the other groups on the list. Was: a firm yes whatever the date, and "nothing recorded" for the no.
    profile = _single_parent(us_person=True)
    assert _kind(profile) == "qualified"
    profile.identity.lpr_start = _ans(date(2028, 1, 1))
    assert _kind(profile) == "doubtful" and _kind(profile, date(2028, 1, 1)) == "qualified"
    profile = _single_parent()
    profile.immigration = None
    assert _kind(profile) == "doubtful"
    profile.identity.us_person = None
    assert _kind(profile) == "unknown"


def test_p023_a_green_card_of_next_year_is_named_and_not_counted():
    profile = _single_parent()
    profile.immigration.visa_timeline = [_period("H-1B", "2022-01-02", "2027-12-31"), _period("LPR", "2028-01-01")]
    est = estimate_refund(profile, 2026, _INCOME)
    assert _figures(est) == (1_500, 1_500, 10_501)
    assert "starts on 2028-01-01 and counts only if it has begun on the day you file" in _schedule_3a_note(est)
    # The same profile on a day after the green card has come: a return filed late is paid, Example 3.
    est = estimate.estimate_refund(profile, 2026, _INCOME, today=date(2028, 1, 2))
    assert _figures(est) == (10_501,) * 3
    # A return for 2026 is not filed before 2027: a status that ends in December is over by then, whatever day it is now.
    profile.immigration.visa_timeline = [_period("T-1", "2024-01-02", "2026-12-31")]
    assert _kind(profile, date(2026, 11, 1)) == "doubtful"


def test_p023_the_recorded_answer_decides_and_a_contradiction_does_not():
    profile = _single_parent(answer="none_of_these")
    assert _kind(profile) == "not_listed"
    # "None of these" next to a citizen, or to a green card in force: one of the two is wrong. Was: the point counted it.
    for contradiction in (_single_parent(us_person=True, answer="none_of_these"),
                          _single_parent(status="LPR", answer="none_of_these")):
        assert _kind(contradiction) == "doubtful"
        assert "contradict each other" in _schedule_3a_note(estimate_refund(contradiction, 2026, _INCOME))


def test_p023_a_citizenship_that_can_put_a_person_on_the_list_stays_open():
    # 1641(b)(7) takes the Cuban and Haitian entrants of section 501(e) of Pub. L. 96-422, among them nationals of Cuba or
    # Haiti with an asylum application pending; (b)(8) the citizens of three Compact states.
    for country, status, kind in (
        ("Haiti", "TPS", "doubtful"), ("CU", "Asylum pending", "doubtful"), ("Palau", "No status", "doubtful"),
        ("Nepal", "TPS", "not_listed"), ("Ethiopia", "Asylum pending", "not_listed"),
        (None, "Asylum pending", "doubtful"), (None, "TPS", "not_listed"),
    ):
        profile = _single_parent(status=status)
        profile.identity.citizenship_country = _ans(country) if country else None
        assert _kind(profile) == kind, (country, status)


def test_p023_an_unrecorded_answer_asks_for_it():
    profile = Profile(household=Household(marital_status=_ans("unmarried"), filing_status=_ans("single"),
                                          dependents=_kids()))
    est = estimate_refund(profile, 2026, _INCOME)
    lost = _benefit(est)
    assert lost > 0 and est.low == est.point - lost
    assert "is not recorded" in _schedule_3a_note(est)
    assert any("identity.qualified_alien_status" in c and f"${lost:,}" in c for c in est.what_would_change_it)


def test_p023_the_liability_leaves_out_the_section_b_wage_tax():
    # Was: the point kept the money; what is measured has not changed.
    # Hypothetical demo figures: box 5 Medicare wages far above box 1 put 0.9% of them in the Additional Medicare
    # Tax, which Schedule 2 files in Section B — outside subtitle A, so it does not absorb the credits.
    income = IncomeSnapshot(wages=30_000, medicare_wages=230_000, federal_withholding=1_500)
    est = estimate_refund(_single_parent(), 2026, income)
    addmed = _amount(est, "additional_medicare_tax")
    assert addmed == 270                                   # 0.9% x (230,000 - 200,000)
    assert _held(est) == _benefit(est, section_b=addmed) == _SINGLE_REFUNDED
    assert _figures(est) == (1_500 - 270, 1_500 - 270, 1_500)   # 1,500 if the employer withheld the 270 (box 6, not given)
    # Nothing of the credits pays a tax here, and the answer says why there still is one.
    note = _schedule_3a_note(est)
    assert "pays your own tax" not in note and "cannot pay the Additional Medicare Tax on wages" in note


def test_p023_the_liability_leaves_out_the_excise_on_ira_excess_contributions():
    # IRC 4973 is subtitle D and Schedule 2 (2026) line 18, Section B: the credits do not pay it.
    income = _INCOME.model_copy(update={"roth_ira_excess": 5_000, "roth_ira_dec31_value": 60_000})
    est = estimate_refund(_single_parent(), 2026, income)
    assert _amount(est, "ira_excess_contribution_excise") == 300 == _amount(est, "total_tax")
    assert _held(est) == _benefit(est, section_b=300) == _SINGLE_REFUNDED
    assert _figures(est) == (1_500 - 300,) * 3
    assert "the 6% tax on excess IRA contributions, so that part comes out of your withholding" in _schedule_3a_note(est)


def test_p023_the_credits_still_pay_the_self_employment_tax():
    # The preamble counts it: chapter 2 is in subtitle A. A filer who does not qualify gets back what was paid in, and
    # owes nothing as long as the credits cover the tax.
    income = IncomeSnapshot(self_employment_net=20_000, estimated_payments=700)
    est = estimate_refund(_single_parent(answer="none_of_these"), 2026, income)
    credits = -(_amount(est, "eitc") + _amount(est, "actc_refundable"))
    assert _amount(est, "total_tax") == _amount(est, "se_tax") == 2_826    # 20,000 x 92.35% x 15.3%
    assert _held(est) == _benefit(est) == credits - 2_826 > 0
    assert _figures(est) == (700,) * 3
    assert "The part of the credits that pays your own tax stays." in _schedule_3a_note(est)


def test_p023_a_dual_status_year_and_both_head_of_household_routes():
    # By hand, H-1B from March 1, 2026: no standard deduction and no EIC, tax on 30,000 = 3,355, so the ACTC is
    # 4,400 - 3,355 = 1,045. All of it is refunded.
    profile = _single_parent()
    profile.immigration.visa_timeline = [_period("H-1B", "2026-03-01")]
    profile.immigration.first_us_entry = _ans(date(2026, 3, 1))
    profile.residency_facts = ResidencyFacts(days_in_us={2024: _ans(0), 2025: _ans(0), 2026: _ans(306)})
    est = estimate_refund(profile, 2026, _INCOME)
    assert est.federal_return == "dual_status" and _amount(est, "actc_refundable") == -1_045
    assert _held(est) == 1_045 and _figures(est) == (1_500,) * 3
    # Head of household beside a spouse whose residency is open is priced both ways: apart from the spouse with the EIC of
    # 6,024, or on the nonresident-spouse route without it. Tax on 5,850 = 588, ACTC 3,400. The low end is the second one beside
    # a spouse who itemizes, without a standard deduction (IRC 63(c)(6)(A) and (g)): tax on 30,000 = 3,249, ACTC 4,400 - 3,249 =
    # 1,151, so 1,500 + 1,151 = 2,651 come back.
    profile = _couple(Spouse(us_person=_ans(False)), "head_of_household")
    profile.household.hoh_qualifying_person = _ans(True)
    est = estimate_refund(profile, 2026, _INCOME)
    assert _held(est) == 9_424 and _figures(est) == (1_500,) * 3
    profile.identity.qualified_alien_status = _ans("lpr")
    assert _figures(estimate_refund(profile, 2026, _INCOME)) == (2_651, 10_924, 10_924)


@pytest.mark.parametrize("wages,refunded", [
    # By hand, 4,000 of expenses: a credit of 2,500, of which 1,000 is refundable. Tax on 13,900 = 1,423, all paid by the
    # other 1,500, so the 1,000 is refunded. Tax on 23,900 = 2,623: 1,123 is left after the 1,500 and takes the 1,000.
    (30_000, 1_000), (40_000, 0)])
def test_p023_the_american_opportunity_credit_of_a_visa_holder(wages, refunded):
    income = IncomeSnapshot(wages=wages, federal_withholding=1_500, aotc_qualified_expenses=[4_000],
                            aotc_students_ssn_ok=[True], education_ssn_taxpayer=True)
    paid, est = (_single_parent(us_person=True), _single_parent(status="H-4"))
    paid.household.dependents = est.household.dependents = []
    paid, est = (estimate_refund(p, 2026, income) for p in (paid, est))
    assert _amount(est, "aotc_refundable") == _amount(paid, "aotc_refundable") == -1_000
    assert _held(est) == _benefit(est) == refunded and _held(paid) == 0
    assert paid.point == (2_500 if refunded else 1_377) and _figures(est) == (paid.point - refunded,) * 3


def test_p023_compare_scenarios_counts_only_money_that_is_paid():
    specs = [{"name": "separate", "filing_status": "married_filing_separately"},
             {"name": "joint", "filing_status": "married_filing_jointly"}]

    def run(spouse, **identity):
        r = compare_scenarios(_couple(spouse, **identity), 2026, _BOTH, specs)
        assert sum(ln.delta for ln in r.deltas[0].ledger_deltas) == r.deltas[0].delta
        return r, [o.bottom_line for o in r.outcomes], [a for a in r.assumptions if "Schedule 3-A" in a]

    r, bottoms, notes = run(Spouse(us_person=_ans(True)))
    assert bottoms == [1_800, 10_228] and r.recommended == "joint"
    assert len(notes) == 2 and notes[0].startswith("Scenario 'separate': Schedule 3-A lowers this estimate by $2,977")
    assert any(ln.slot == "public_benefit_held_back" for ln in r.deltas[0].ledger_deltas)
    _, bottoms, notes = run(_visa_spouse())
    assert bottoms == [1_800, 1_800] and len(notes) == 3
    # A scenario has one figure and no range. While an answer is open the other figure stands in the row, in the work and
    # beside the recommendation. Was: the point alone, with a word about a low end that is not shown.
    r, bottoms, notes = run(Spouse())
    other = "With the credits that Schedule 3-A may hold back: +10,228."
    assert bottoms == [1_800, 1_800] and [o.note for o in r.outcomes] == ["", other]
    assert f"* joint: +1,800 (married_filing_jointly, 2026). {other}" in r.work
    better = "With the credits that Schedule 3-A may hold back it is 'joint': +10,228 against +1,800."
    assert r.recommended == "separate" and r.work.endswith(f"separate. {better}")
    assert any(a.startswith("The recommendation is not settled while a status is open.") and better in a
               for a in r.assumptions)
    assert any(n.startswith("Scenario 'joint': Schedule 3-A may hold back $8,428") for n in notes)
    assert not any("low end" in n for n in notes)
    _, bottoms, notes = run(Spouse(us_person=_ans(True)), qualified_alien_status=_ans("lpr"))
    assert bottoms == [4_777, 10_228] and not notes


def test_p023_scenarios_say_when_the_best_one_rests_on_open_money():
    # By hand, head of household, one child, nothing recorded. Wages 46,000, 2,400 withheld: tax on 21,850 = 2,271 less
    # the child credit of 2,200 = 71, EIC 890: 819 refunded of 3,219. Wages 30,000, 1,500 withheld: tax 588, ACTC 1,612, EIC
    # 3,447: 5,059 of 6,559. The lower wage wins with that money only.
    profile = Profile(household=Household(marital_status=_ans("unmarried"), filing_status=_ans("head_of_household"),
                                          hoh_qualifying_person=_ans(True), dependents=_kids()[:1]))
    specs = [{"name": "46k", "filing_status": "head_of_household"},
             {"name": "30k", "filing_status": "head_of_household", "note": "part time",
              "income_overrides": {"wages": 30_000, "federal_withholding": 1_500}}]
    r = compare_scenarios(profile, 2026, IncomeSnapshot(wages=46_000, federal_withholding=2_400), specs)
    assert [(o.bottom_line, o.note) for o in r.outcomes] == [
        (3_219, "Without the credits that Schedule 3-A may hold back: +2,400."),
        (6_559, "part time Without the credits that Schedule 3-A may hold back: +1,500.")]
    assert r.recommended == "30k" and r.work.endswith(
        "30k. Without the credits that Schedule 3-A may hold back it is '46k': +2,400 against +1,500.")


def test_p023_the_safe_harbor_inputs_keep_the_full_credits():
    # Form 2210 line 3 (2025 instructions): "Include refundable credits and the refundable portions of other credits you
    # took on your current year tax return here"; IRC 6654(f)(4) subtracts "the credits against tax". Schedule 3-A changes
    # who is paid, not the credit.
    held, paid = (safe_harbor_inputs_from_estimate(estimate_refund(p, 2026, _INCOME))
                  for p in (_single_parent(), _single_parent(us_person=True)))
    assert held == paid and held["refundable_credits"] == _SINGLE_REFUNDED


@pytest.mark.parametrize("year", [2021, 2024, 2025])
def test_p023_before_2026_nothing_changes(year):
    imm, rf = _resident_visa(year=year)

    def dump(answer: str | None) -> str:
        profile = Profile(
            household=Household(marital_status=_ans("unmarried"), filing_status=_ans("single"), dependents=_kids()),
            identity=Identity(us_person=_ans(False), dob=_BORN, qualified_alien_status=_ans(answer) if answer else None),
            immigration=imm, residency_facts=rf)
        est = estimate_refund(profile, year, _INCOME)
        assert _amount(est, "eitc") < 0 and est.low == est.point == est.high
        return est.model_dump_json()

    recorded_as_none = dump("none_of_these")
    assert recorded_as_none == dump(None) == dump("lpr")
    assert "3-A" not in recorded_as_none and "public_benefit" not in recorded_as_none
