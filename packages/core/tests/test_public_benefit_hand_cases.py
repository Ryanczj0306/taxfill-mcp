"""The rule on refunded credits (T.D. 10064, pitfall P-023) against hand cases: data/hand_cases_2026/r*.yaml and rule.yaml,
written on 2026-12-23 from the official texts, before any program of TaxFill was opened. Fictional people.

Every whole return runs through estimate_refund once for each status that rule.yaml lists, recorded as an answer and as a
visa history. What a return pays comes from its file; whether a status counts comes from rule.yaml.
"""
from __future__ import annotations

import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
import yaml

from taxfill_core import calc, estimate, knowledge
from taxfill_core.benefit_status import refunded_part
from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.knowledge import load_knowledge
from taxfill_core.schemas.profile import (
    Answer, Dependent, Household, Identity, Immigration, Profile, Provenance, ResidencyFacts, Spouse, VisaPeriod,
)

US = Provenance.user_stated()
DATA = Path(__file__).parent / "data/hand_cases_2026"
RULE = yaml.safe_load((DATA / "rule.yaml").read_text(encoding="utf-8"))
CASES = {p.name.split("_")[0]: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(DATA.glob("r[0-9]*.yaml"))}
# r16, r21 and r22 are the rule alone. The estimate has no input for Form 8919 (r11) and no adoption credit (r20).
RETURNS = [k for k in CASES if k not in ("r11", "r16", "r20", "r21", "r22")]
JOINT, FEBRUARY = "married_filing_jointly", date(2027, 2, 10)

# ── what a profile records for each row of rule.yaml's status_list ───────────
Fact = tuple[str, Any]     # ("us", True), ("answer", a qualified_alien_status) or ("visa", a line of the visa history)


def _visas(*names: str) -> list[Fact]:
    return [("visa", n) for n in names]


ROWS: dict[str, list[Fact]] = {
    "U.S. citizen": [("us", True), ("answer", "us_citizen")],
    "U.S. national": [("answer", "us_national")],
    "lawful permanent resident": [("answer", "lpr"), *_visas("LPR", "Green card", "Conditional permanent resident")],
    "asylum granted": [("answer", "asylee"), *_visas("Asylee", "Asylum granted")],
    "refugee": [("answer", "refugee"), *_visas("Refugee")],
    "parole of at least 1 year": [("answer", "parolee_1yr")],
    "withholding of": [("answer", "deportation_withheld")],
    "conditional entrant": [("answer", "conditional_entrant")],
    "Cuban or Haitian entrant": [("answer", "cuban_haitian_entrant")],
    "citizen of Micronesia": [("answer", "cofa_resident")],
    "battered person": [("answer", "battered_alien")],
    "T status": [("answer", "t_nonimmigrant"), *_visas("T-1")],
    "H-1B": _visas("H-1B"),
    "H-4, L-1": [("answer", "none_of_these"), *_visas(
        "H-4", "L-1", "L-2", "F-1", "F-1 OPT", "F-2", "J-1 student", "J-2 (dependent of J-1 student)", "O-1", "O-3", "TN",
        "TD", "E-1", "E-2", "E-3", "R-1", "K-1", "B-2")],   # the row's A and G are nonresidents: another return
    "U status": _visas("U-1"),
    "Temporary Protected Status": _visas("TPS", "Temporary Protected Status"),
    "DACA": _visas("DACA"),
    "asylum applied for": _visas("Asylum pending", "asylum applicant with a work permit"),
    "green card applied for": _visas("I-485 pending", "Green card applied for"),
    "parole of less than 1 year": [("answer", "none_of_these")],
    "no lawful status": _visas("no lawful status"),
}
ANSWERS = {fact: {"yes": "yes", "no": "no"}.get(row["qualifies"], "the IRS decides")
           for row in RULE["status_list"] for start, facts in ROWS.items() if row["status"].startswith(start)
           for fact in facts}
AMERICAN: list[Fact] = [("us", True), ("answer", "us_citizen"), ("answer", "lpr")]
NO: Fact = ("visa", "H-1B")


# ── a hand case as the estimate's input ──────────────────────────────────────


def _ans(v):
    return Answer(value=v, provenance=US)


def _filers(case: dict) -> list[dict]:
    return [p for p in case["facts"]["people"] if "relationship" not in p]


def _income(case: dict) -> IncomeSnapshot:
    names = [p["name"] for p in _filers(case)]
    own: list[dict] = [{"federal_withholding": 0} for _ in names]
    answers = case["facts"]["answers"]
    for doc in case["facts"]["documents"]:
        mine = own[names.index(doc["for"])] if doc["for"] in names else own[0]
        if doc["form"] == "W-2":
            boxes = {m[1]: v for k, v in doc.items() if (m := re.match(r"box_(\d+)", k))}
            mine.setdefault("w2s", []).append({f"box{n}": v for n, v in boxes.items()})
            mine["federal_withholding"] += doc["box_2"]
        elif doc["form"] == "Schedule C":
            mine["self_employment_net"] = doc["net_profit"]
        elif doc["form"] == "1098-T":
            mine.update(aotc_qualified_expenses=[doc["box_1"]], aotc_students_ssn_ok=[True])
        elif doc["form"] == "1095-A":
            mine.update(aca_premiums=doc["annual_premium"], aca_slcsp=doc["annual_slcsp"], aca_aptc=doc["annual_advance"])
        else:
            assert doc["form"] == "1099-R"
            mine["retirement_distributions"] = [
                {"gross": doc["box_1"], "taxable_amount": doc["box_2a"], "codes": doc["box_7"]}]
            mine["federal_withholding"] += doc["box_4"]
    me, *spouse = own
    if "itemized_deductions" in answers:       # "state income tax 500 (Schedule A (Form 1040-NR))"
        me["itemized_deductions"] = int(re.search(r"\d+", answers["itemized_deductions"])[0])
    if case["facts"]["filing_status"] == "married filing separately" and answers["spouse_itemizes_separately"] is False:
        spouse = [{"wages": 1}]                # the other spouse files a return too, with the standard deduction
    valid = [not p["ssn"].startswith("none") for p in _filers(case)]
    me["treaty_exempt_income"] = 0             # no file has pay that a treaty leaves untaxed
    return IncomeSnapshot(**me, estimated_payments=answers["estimated_tax_paid"], education_ssn_taxpayer=valid[0],
                          education_ssn_spouse=valid[1] if valid[1:] else None, spouse=IncomeSnapshot(**spouse[0]) if spouse else None)


def _person(facts: dict, fact: Fact | None, year: int) -> dict[str, Any]:
    """identity / spouse fields for a person whose status is recorded as ``fact`` (None: nothing is recorded). In the U.S.
    since 2019, so a student or a scholar is a resident alien too; the nonresidents of r05 and r15 were never here."""
    kind, value = fact or ("", None)
    away = "nonresident alien" in facts["status"]
    days = {y: _ans(0 if away else 365) for y in range(2019, year + 1)}
    out: dict[str, Any] = {"dob": _ans(date.fromisoformat(facts["born"])), "residency_facts": ResidencyFacts(days_in_us=days)}
    if fact is None:
        return out
    out["us_person"] = _ans(fact in AMERICAN)
    if kind == "answer":        # the person's own answer decides, whatever the visa history says
        out["qualified_alien_status"] = _ans(value)
    if fact not in AMERICAN:
        out["immigration"] = Immigration(visa_timeline=[
            VisaPeriod(status=value if kind == "visa" else "H-1B", start=date(2019, 1, 2), provenance=US)])
    return out


def _profile(case: dict, *facts: Fact | None) -> Profile:
    year, status = case["facts"]["tax_year"], case["facts"]["filing_status"].split(" (")[0].replace(" ", "_")
    filers = [_person(p, f, year) for p, f in zip(_filers(case), facts)]
    history = {k: filers[0].pop(k, None) for k in ("immigration", "residency_facts")}
    country = re.search(r"citizen (?:and resident )?of (\w+)", _filers(case)[0]["status"])
    if "election_6013g" in case["facts"]["answers"]:
        history["residency_facts"].section_6013_election = _ans(True)
    return Profile(
        household=Household(
            marital_status=_ans("married" if status.startswith("married") else "unmarried"), filing_status=_ans(status),
            hoh_qualifying_person=_ans(True) if status == "head_of_household" else None,
            dependents=[Dependent(name=p["name"], relationship="child", dob=p["born"], has_ssn=True, provenance=US,
                                  lived_with_you=True, full_time_student="full-time" in p["relationship"])
                        for p in case["facts"]["people"] if "relationship" in p],
            spouse=Spouse(**filers[1]) if len(filers) > 1 else None),
        identity=Identity(**filers[0], citizenship_country=_ans(country[1] if country else "Honduras") if facts[0] else None),
        **history)


@pytest.fixture(autouse=True, scope="module")
def _one_reading_of_each_pack():
    """An estimate reads the year's pack ten times, a second in all; the 2,000 estimates here share one copy."""
    with pytest.MonkeyPatch.context() as patch:
        shared = lru_cache(load_knowledge)
        for module in (calc, estimate, knowledge):
            patch.setattr(module, "load_knowledge", shared)
        yield


def _money(entry: dict) -> int:
    return entry["refund"] if "refund" in entry else -entry["owes"]


# ── every return, every answer ───────────────────────────────────────────────


def test_every_row_of_the_rule_s_status_list_is_recorded():
    rows = [r["status"] for r in RULE["status_list"]]
    assert [sum(r.startswith(start) for start in ROWS) for r in rows] == [1] * len(rows)
    assert len(rows) == len(ROWS)


def _answer(facts: tuple[Fact | None, ...]) -> str:
    """rule.yaml, 'answers': one yes is enough on a joint return, and it takes two to be a no."""
    kinds = [ANSWERS[f] if f else "not recorded" for f in facts]
    if len(facts) == 2 and facts[1] in ROWS["asylum applied for"]:
        kinds[1] = "doubtful"   # a spouse has no field for the citizenship, and a Cuban or Haitian applicant is a yes
    return next((k for k in ("yes", "the IRS decides") if k in kinds), kinds[0] if len(set(kinds)) == 1 else "doubtful")


def _amounts(name: str) -> tuple[int, int]:
    """(without, with) the refunded part of the credits, as the file states them."""
    by_status = CASES[name]["expected"]["by_status"]
    sure, full = (_money(by_status["not_recorded"][k]) for k in ("count_on", "at_most"))
    assert (sure, full) == tuple(
        _money(by_status[k]) for k in ("all_recorded_as_not_qualified", "citizen_national_or_qualified_alien"))
    return sure, full


@pytest.mark.parametrize("name", RETURNS)
def test_a_hand_case_pays_what_each_status_allows(name):
    case, (sure, full) = CASES[name], _amounts(name)
    figures = {"yes": (full,) * 3, "no": (sure,) * 3, "not recorded": (sure, full, full), "the IRS decides": (sure, full, full),
               "doubtful": (sure, sure, full)}
    answers = [*ANSWERS, None]
    if name == "r15":           # Form 1040-NR: with a green card, or with nothing on record, the estimate is a Form 1040.
        answers = [f for f in ANSWERS if f not in AMERICAN + ROWS["lawful permanent resident"]]
    everyone = [(fact, *([NO] * (len(_filers(case)) - 1))) for fact in answers]
    if len(_filers(case)) == 2:
        everyone += [pair for fact in answers for pair in ((NO, fact), (fact, None), (None, fact))]
    income, wrong = _income(case), {}
    for facts in everyone:
        est = estimate_refund(_profile(case, *facts), case["facts"]["tax_year"], income, today=FEBRUARY)
        answer = _answer(facts)
        got = (est.low, est.point, est.high)
        # rule.yaml R26: an amount that is not settled never stands alone. The answer names the refunded part and the other
        # figure: the one to count on, or, where the point leaves the money out already, the one that is possible.
        other = abs(full if answer == "doubtful" else sure)
        named = [a for a in est.assumptions
                 if a.startswith(f"Schedule 3-A may hold back ${full - sure:,} of") and f"${other:,}: count on that" in a]
        if got != figures[answer] or len(named) != (sure != full and answer not in ("yes", "no")):
            wrong[facts] = (got, figures[answer], named)
    assert not wrong, f"{len(wrong)} of {len(everyone)}: {list(wrong.items())[:6]}"


# The filers' own status where it is not H-1B, from each file's status_when_filing.
OWN: dict[str, tuple[Fact, ...]] = {
    "r04": (NO, ("visa", "LPR")), "r05": (NO, ("answer", "none_of_these")), "r06b": (("visa", "LPR"),),
    "r06c": (NO, ("visa", "LPR")), "r08": (("visa", "Asylum pending"),), "r09": (("visa", "TPS"),),
    "r12a": (("visa", "DACA"),), "r13a": (("visa", "Asylum pending"),) * 2, "r14a": (("visa", "TPS"),),
    "r14b": (("visa", "TPS"),), "r15": (("visa", "TN"),), "r17": (("us", True),), "r25": (("visa", "T-1"),),
    **{k: (("visa", "F-1"),) for k in ("r07", "r13c", "r13d")},
}


@pytest.mark.parametrize("name", [k for k in RETURNS if k != "r24"])   # r24: the status is not recorded
def test_a_hand_case_as_its_file_tells_it(name):
    case, expected = CASES[name], CASES[name]["expected"]
    est = estimate_refund(_profile(case, *OWN.get(name, (NO, NO))), case["facts"]["tax_year"], _income(case), today=FEBRUARY)
    assert est.point == _money(expected)
    if name != "r23":
        ledger = {slot: sum(c.amount for c in est.composition if c.slot == slot) for slot in (
            "total_tax", "eitc", "actc_refundable", "aotc_refundable", "public_benefit_held_back")}
        if case["facts"]["tax_year"] == 2025:
            expected["lines"]["24a"] = expected["lines"]["24"]
        lines = [expected["lines"].get(k, 0) for k in ("24a", "27a", "28", "29", "32b")]
        assert [abs(v) for v in ledger.values()] == lines


# ── the rule alone ───────────────────────────────────────────────────────────


def test_the_measure_on_the_examples_of_the_regulation_and_on_every_schedule():
    examples = CASES["r16"]["expected"]["examples"]
    assert len(examples) == 12
    for e in examples:
        tax = e["subtitle_a_tax_after_nonrefundable_credits"]
        assert refunded_part(e["sum"], tax, 0) == e["refunded_part"], (e["section"], e["example"])
    schedules = {k: c["expected"]["schedule_3a"] for k, c in CASES.items() if "schedule_3a" in c["expected"]}
    schedules |= {k: v["schedule_3a"] for k, v in CASES["r22"]["expected"].items()}      # which tax counts: Schedule 2
    lines = {k: tuple(s[n] for n in ("2", "3", "4", "6")) for k, s in schedules.items() if "6" in s}
    assert {"r11", "r20", "counts", "does_not_count", "one_of_each"} <= set(lines)
    for name, (credits, line_24a, section_b, line_6) in lines.items():
        assert refunded_part(credits, line_24a, section_b) == line_6, name


@pytest.mark.parametrize("situation,filed,history", [
    (0, "2027-02-10", {"H-1B": "2021-10-01"}),
    (2, "2027-02-10", {"H-1B": "2021-10-01", "Green card": "2027-01-20"}),
    (3, "2027-10-01", {"H-1B": "2021-10-01", "Asylum granted": "2027-09-01"}),
    (5, "2027-07-01", {"H-1B": "2021-10-01", "Green card": "2027-06-01"}),
    (6, "2027-07-01", {"H-1B": "2021-10-01"}),
])
def test_the_status_on_the_day_of_filing_counts(situation, filed, history):
    """r21: r01's return on other days. Its other situations are no input of the estimate: a return already filed, a filer
    who declines the money, an old debt."""
    row = CASES["r21"]["expected"]["situations"][situation]
    profile = _profile(CASES["r01"], NO)
    profile.immigration.visa_timeline = [
        VisaPeriod(status=s, start=date.fromisoformat(d), provenance=US) for s, d in history.items()]
    est = estimate_refund(profile, 2026, _income(CASES["r01"]), today=date.fromisoformat(filed))
    assert (est.low, est.point, est.high) == (row["refund"],) * 3, row["what"]
    assert row["qualifies"] == (est.point == 3_219)
