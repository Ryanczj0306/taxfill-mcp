"""JR1 review fixes — residency gating for TY2025 (pitfalls P-043 and P-046), surface by surface.

The JR1 review found the residency tool, intake_checklist, estimate_refund and compare_scenarios reading the same
profile differently (TR-1, TR-2, TR-3, TR-6, REG-1), a CHECK THE PRIOR-YEAR RETURN answer and a First-Year-Choice
prior year treated as settled (TR-4, REG-2, TR-9), and FICA / roadmap wording that pointed the wrong way (TR-7,
TR-10). These tests hold the fixes, each against the official text it rests on:

* Pub 519 (2025) p. 10, Residency starting date under green card test: "If you meet the green card test at any
  time during a calendar year, but do not meet the substantial presence test for that year, your residency
  starting date is the first day in the calendar year on which you are present in the United States as a lawful
  permanent resident."
* Pub 519 (2025) p. 10, Residency during the preceding year: "If you were a U.S. resident during any part of the
  preceding calendar year and you are a U.S. resident for any part of the current year, you will be considered a
  U.S. resident at the beginning of the current year. This applies whether you are a resident under the
  substantial presence test or green card test."
* Pub 519 (2025) p. 9, First Year of Residency: "you are a U.S. resident only for the part of the calendar year
  that begins on the residency starting date. You are a nonresident alien for the part of the year before that
  date."
* Pub 519 (2025) p. 10, First-Year Choice: "you can choose to be treated as a U.S. resident for part of 2025".
* IRS, Tax residency status examples (last reviewed 15-Dec-2026), Examples 1-10.
* IRS, Foreign student liability for Social Security and Medicare taxes: "The exemption does not apply to F-1,
  J-1, or M-1 students who become resident aliens."
* Pub 519 (2024) pp. 10-11, First-Year Choice: "You must attach a statement to Form 1040 or 1040-SR to make the
  first-year choice for 2024", and "If you do not follow the procedures discussed here for making the first-year
  choice, you will be treated as a nonresident alien for all of 2024"; Choosing Resident Alien Status (IRC
  6013(h)): "You are a resident alien or U.S. citizen at the end of the year."
* Pub 519 (2025) p. 5, Days of Presence in the United States: "You are treated as present in the United States on
  any day you are physically present in the country at any time during the day", and "Do not count ... Days you
  are an exempt individual."

Synthetic facts only: fictitious "Example" names, SSNs in 999-88-xxxx, invented timelines.
"""

from __future__ import annotations

from datetime import date

import pytest

from taxfill_core.calc import fica_status_change
from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.intake import intake_checklist
from taxfill_core import residency_profile
from taxfill_core.residency import (
    DOCUMENTED_DAYS_PREFIX,
    DOUBLE_CHECK_PREFIX,
    PRIOR_YEAR_CHOICE_PREFIX,
    PRIOR_YEAR_UNKNOWN_PREFIX,
    classify,
    prior_year_check,
)
from taxfill_core.scenarios import compare_scenarios
from taxfill_core.schemas.profile import Profile

US = {"kind": "user_stated"}
I94 = {"kind": "document", "file": "documents/i94-history.pdf"}
YEAR = 2025
INCOME = IncomeSnapshot(wages=80_000, federal_withholding=9_000, ss_withheld_by_employer=[4_960])


def a(value, provenance=US):
    return {"value": value, "provenance": provenance}


def vp(status: str, start: str, end: str | None = None, sub: str | None = None) -> dict:
    out = {"status": status, "start": start, "end": end, "provenance": US}
    if sub:
        out["sub_status"] = sub
    return out


def full(entry_year: int, end: int = YEAR) -> dict[int, int]:
    """Present from August 15 of entry_year through December 31 of ``end``."""
    days = {entry_year: (date(entry_year, 12, 31) - date(entry_year, 8, 15)).days + 1}
    for y in range(entry_year + 1, end + 1):
        days[y] = 366 if y % 4 == 0 else 365
    return days


def profile(timeline=None, days=None, *, us_person=False, lpr_start=None, first_day=None, prior_forms=None,
            days_prov=US, citizenship=None, dependents=None, marital="unmarried", filing_status="single"):
    """A Texas W-2 filer whose non-residency facts are all answered (fictitious)."""
    p = {
        "identity": {
            "name": a("Avery Example"), "tax_id": a("999-88-0101"), "dob": a("1997-03-03"),
            "us_person": a(us_person), "mailing_address": a("100 Example Street, Austin, TX 78701"),
        },
        "household": {"marital_status": a(marital), "no_other_taxpayers": a(True)},
        "state_footprint": {str(YEAR): {
            "lived": [{"state": "TX", "start": f"{YEAR}-01-01", "end": f"{YEAR}-12-31", "provenance": US}],
            "worked": [{"state": "TX", "remote": False, "start": f"{YEAR}-01-01", "end": f"{YEAR}-12-31",
                        "provenance": US}],
        }},
        "income_documents": [{"kind": "W-2", "status": "have", "file": "documents/w2.pdf",
                              "provenance": {"kind": "document", "file": "documents/w2.pdf", "page": 1}}],
        "deductions_and_payments": {str(YEAR): {
            "itemizable_items": a("none"), "estimated_payments": a("none"), "extension": a("none"),
            "prior_year_overpayment_applied": a("none"), "w2_box14": a("none"), "hsa_coverage": a("none"),
        }},
        "prior_filings": {"filed_years": a([YEAR - 1])},
    }
    if filing_status is not None:
        p["household"]["filing_status"] = a(filing_status)
    if dependents is not None:
        p["household"]["dependents"] = dependents
    if lpr_start:
        p["identity"]["lpr_start"] = a(lpr_start)
    if citizenship:
        p["identity"]["citizenship_country"] = a(citizenship)
    if timeline is not None:
        p["immigration"] = {"visa_timeline": timeline}
    rf: dict = {}
    if days is not None:
        rf["days_in_us"] = {str(y): a(d, days_prov) for y, d in days.items()}
    if first_day:
        rf["first_day_present"] = {str(YEAR): a(first_day)}
    if rf:
        p["residency_facts"] = rf
    if prior_forms:
        p["prior_filings"]["return_forms"] = {str(y): a(f) for y, f in prior_forms.items()}
    return Profile.model_validate(p)


def residency_blockers(checklist) -> list[str]:
    return [b for b in checklist.ready_to_fill_blockers if b.startswith("residency.")]


def qids(checklist) -> list[str]:
    return [q.id for q in checklist.next_questions]


def days_question_years(checklist) -> list[int]:
    q = next(q for q in checklist.next_questions if q.id == "residency.days_in_us")
    head = q.prompt.split(":", 1)[1].split("?", 1)[0]
    return [int(t) for t in head.replace(",", " ").split()]


# ── TR-1: a green card that starts inside the year, with no visa timeline ────────────────────────────────────────

def test_tr1_a_green_card_starting_mid_year_with_no_timeline_is_not_a_settled_form_1040():
    """P-043, TR-1. Pub 519 (2025) p. 10: "your residency starting date is the first day in the calendar year on
    which you are present in the United States as a lawful permanent resident" — unless "you were a U.S. resident
    during any part of the preceding calendar year", which the empty timeline cannot say. So classify, intake and
    the estimate all read a dual-status candidate that is NOT settled, and intake asks for the timeline and the
    prior-year days."""
    r = classify([], {}, YEAR, is_lawful_permanent_resident=True, lpr_start="2025-06-01")
    assert (r.classification, r.definitive, r.return_form) == ("dual_status_candidate", False, "dual_status")
    assert r.residency_starting_date == "2025-06-01"
    assert r.open_questions == ["immigration.visa_timeline", "residency.days_in_us.2024"]

    p = profile(None, None, us_person=True, lpr_start="2025-06-01")
    cl = intake_checklist(p, tax_year=YEAR)
    assert not cl.ready_to_fill
    # P-045 audit: a W-2-only filer is inside calc op dual_status_return's bounds — routed there, not handed off.
    assert residency_blockers(cl) == ["residency.undetermined", "residency.dual_status_return"]
    assert {"immigration.visa_timeline", "residency.days_in_us"} <= set(qids(cl))
    timeline_q = next(q for q in cl.next_questions if q.id == "immigration.visa_timeline")
    assert "2025-06-01" in timeline_q.prompt and "immigrant visa" in timeline_q.prompt
    assert 2024 in days_question_years(cl)

    est = estimate_refund(p, YEAR, INCOME)
    assert (est.federal_return, est.residency_definitive) == ("dual_status", False)
    assert est.low < est.high                          # bracketed, never a single full-year Form 1040 figure
    assert est.assumptions[0].startswith("RESIDENCY NOT SETTLED (federal return: dual_status)")
    assert not est.roadmap.returns_and_forms[0].startswith("Form 1040 ") or "NOT definitive" in (
        est.roadmap.returns_and_forms[0])


def test_tr1_a_prior_resident_year_on_the_timeline_makes_the_green_card_year_resident_from_january_1():
    """TR-1, the other reading. Pub 519 (2025) p. 10, Residency during the preceding year: "This applies whether
    you are a resident under the substantial presence test or green card test" — an H-1B resident in 2024 who
    becomes a lawful permanent resident on 2025-06-01 is a resident from January 1, a settled Form 1040."""
    timeline = [vp("H-1B", "2022-01-03", "2025-05-31")]
    days = {2022: 363, 2023: 365, 2024: 366, 2025: 365}
    r = classify(timeline, days, YEAR, is_lawful_permanent_resident=True, lpr_start="2025-06-01")
    assert (r.classification, r.definitive, r.return_form) == ("resident", True, "1040")
    p = profile(timeline, days, us_person=True, lpr_start="2025-06-01")
    assert residency_blockers(intake_checklist(p, tax_year=YEAR)) == []
    est = estimate_refund(p, YEAR, INCOME)
    assert (est.federal_return, est.residency_definitive) == ("1040", True)


# ── TR-2: a green card that starts AFTER the year ───────────────────────────────────────────────────────────────

def test_tr2_a_green_card_after_the_year_is_a_visa_filers_year_in_every_surface():
    """P-043, TR-2. Pub 519 (2025) ch. 1, Green Card Test: "You are a resident for tax purposes if you are a lawful
    permanent resident of the United States at any time during calendar year 2025" — a card that starts in 2026
    is not one in 2025, so the raw us_person answer never prices a settled Form 1040: the estimate is undetermined
    and bracketed on Form 1040-NR rules, as intake gates it. (A student since 2020: 2025 is the sixth calendar year, or
    the fifth after a year without a day, IRC 7701(b)(5)(E)(ii).)"""
    p = profile([vp("F-1", "2020-08-15", None, "student")], {YEAR: 365}, us_person=True, lpr_start="2026-02-01")
    est = estimate_refund(p, YEAR, INCOME)
    assert (est.federal_return, est.residency_definitive) == ("undetermined", None)
    assert est.low < est.high
    assert est.roadmap.returns_and_forms[0].startswith("Undetermined")
    assert "Form 1040" not in est.roadmap.returns_and_forms
    cl = intake_checklist(p, tax_year=YEAR)
    assert residency_blockers(cl) == ["residency.undetermined"]
    assert days_question_years(cl) == [2020, 2021, 2022, 2023, 2024]
    # On complete facts all surfaces agree: 2025 is the 5th exempt F-1 year — nonresident, Form 1040-NR.
    timeline = [vp("F-1", "2021-08-15", None, "student")]
    p_full = profile(timeline, full(2021), us_person=True, lpr_start="2026-02-01")
    est_full = estimate_refund(p_full, YEAR, INCOME)
    assert (est_full.federal_return, est_full.residency_definitive) == ("1040-NR", True)
    assert residency_blockers(intake_checklist(p_full, tax_year=YEAR)) == []


# ── TR-4 / REG-2: the CHECK THE PRIOR-YEAR RETURN conflict ──────────────────────────────────────────────────────

def test_tr4_a_prior_year_check_with_an_unknown_first_day_is_not_definitive():
    """P-043, TR-4. A recorded 2024 Form 1040 makes 2025 resident from January 1 (Treas. Reg. 301.7701(b)-4(e)(1)),
    but the timeline makes 2024 an exempt F-1 year; under that reading residency starts on the first day present
    (Pub 519 (2025) p. 9: "You are a nonresident alien for the part of the year before that date"), and 350 days
    leave room for one after January 1. So the answer stays resident but is not definitive until the prior return
    (or the timeline) and the first day are settled; with January 1 as the first day the two readings agree."""
    timeline = [vp("F-1", "2020-08-15", "2024-12-31", "student"), vp("F-1", "2025-01-01", None, "stem_opt")]
    days = {**full(2020, 2024), YEAR: 350}
    r = classify(timeline, days, YEAR, prior_year_resident=True)
    assert (r.classification, r.definitive) == ("resident", False)
    assert r.open_questions == ["prior_filings.return_form", "residency.first_day_present"]
    r_jan1 = classify(timeline, days, YEAR, prior_year_resident=True, first_day_present="2025-01-01")
    assert (r_jan1.classification, r_jan1.definitive) == ("resident", True)

    p = profile(timeline, days, prior_forms={2024: "1040"})
    cl = intake_checklist(p, tax_year=YEAR)
    assert residency_blockers(cl) == ["residency.undetermined"]
    assert {"prior_filings.return_form", "residency.first_day_present"} <= set(qids(cl))
    recheck = next(q for q in cl.next_questions if q.id == "prior_filings.return_form")
    assert "recorded as '1040'" in recheck.prompt
    est = estimate_refund(p, YEAR, INCOME)
    assert est.residency_definitive is False and est.low < est.high


def test_reg2_an_f1_to_h1b_split_year_under_a_recorded_prior_1040_blocks_and_brackets():
    """P-043, REG-2. The F-1 -> H-1B year splits at 2025-04-01 when 2024 was the exempt F-1 year it reads as; a
    recorded 2024 Form 1040 says resident from January 1. Which one holds is the open question — never a silent
    Form 1040."""
    timeline = [vp("F-1", "2021-08-20", "2025-03-31", "student"), vp("H-1B", "2025-04-01")]
    days = full(2021)
    r = classify(timeline, days, YEAR, prior_year_resident=True, first_us_entry="2021-08-20")
    assert (r.classification, r.definitive, r.return_form) == ("resident", False, "undetermined")
    assert r.open_questions == ["prior_filings.return_form"]
    p = profile(timeline, days, prior_forms={2024: "1040"})
    cl = intake_checklist(p, tax_year=YEAR)
    assert not cl.ready_to_fill and residency_blockers(cl) == ["residency.undetermined"]
    assert "prior_filings.return_form" in qids(cl)
    est = estimate_refund(p, YEAR, INCOME)
    assert (est.federal_return, est.residency_definitive) == ("undetermined", False)
    assert est.low < est.high
    assert est.assumptions[0].startswith("RESIDENCY NOT SETTLED")
    assert sum(a.startswith("CHECK THE PRIOR-YEAR RETURN — a judgment") for a in est.assumptions) == 1


# ── TR-9: a prior year whose own First-Year Choice was open ─────────────────────────────────────────────────────

def test_tr9_a_split_year_after_a_possible_first_year_choice_is_not_definitive():
    """P-043, TR-9. IRS Example 8: "S could make the first-year choice ... and qualify for a residency starting
    date of 08-15-2024" — then 2024 was a resident year and 2025 is a resident year from January 1 (Pub 519 (2025)
    p. 10). Whether S made it is the 2024 return, so a 2025 split at 01-10 is not definitive until it is known."""
    timeline = [vp("H-1B", "2024-08-15")]
    days = {2024: 139, YEAR: 350}
    r = classify(timeline, days, YEAR, first_day_present="2025-01-10")
    assert (r.classification, r.definitive) == ("dual_status_candidate", False)
    assert r.open_questions == ["prior_filings.return_form"]
    assert classify(timeline, days, YEAR, first_day_present="2025-01-10", prior_year_resident=False).definitive
    assert classify(timeline, days, YEAR, first_day_present="2025-01-10",
                    prior_year_resident=True).classification == "resident"


_EXAMPLE_8 = dict(timeline=[vp("H-1B", "2024-08-15")], days={2024: 139, YEAR: 350}, first_day="2025-01-10")
# P-045 audit: the W-2-only profile is inside calc op dual_status_return's bounds — the dual-status blocker routes to
# the op (its paystub and inventory answers still to record) instead of the old dead-end "unsupported".
_BOTH = ["residency.undetermined", "residency.dual_status_return"]


@pytest.mark.parametrize("form, blockers, federal_return, definitive", [
    (None, _BOTH, "dual_status", False),
    ("not_filed", ["residency.dual_status_return"], "dual_status", True),
    ("1040-NR", ["residency.dual_status_return"], "dual_status", True),
    ("dual_status", [], "1040", True),
    ("1040", [], "1040", True),
    ("1040_with_6013_election", _BOTH, "dual_status", False),
])
def test_tr9_every_prior_year_form_on_irs_example_8_facts_has_a_defined_outcome(form, blockers, federal_return,
                                                                                 definitive):
    """P-043, TR-9 (round 2). IRS Example 8 facts (H-1B from 08-15-2024; "S could make the first-year choice"),
    first day present in 2025 on 01-10. The prior-year question is worded around whether the 2024 return made the
    First-Year Choice, and every recordable answer has an outcome — it never comes back unchanged, and never as a
    CHECK THE PRIOR-YEAR RETURN question (no such check holds here):
    * 'dual_status' / '1040' — the choice made (Pub 519 (2024) p. 10: "You must attach a statement to Form 1040 or
      1040-SR to make the first-year choice for 2024"): 2024 a resident year, 2025 a resident year from January 1;
    * '1040-NR' / 'not_filed' — no choice made ("If you do not follow the procedures discussed here for making the
      first-year choice, you will be treated as a nonresident alien for all of 2024", p. 11): a settled split year,
      handed off;
    * a joint return under the §6013(g)/(h) election — which election it was decides it (6013(h) needs "a resident
      alien or U.S. citizen at the end of the year", p. 11) and the form does not say: not settled, and the
      residency.facts_check question names why instead of asking for the form again."""
    p = profile(**_EXAMPLE_8, prior_forms={2024: form} if form else None)
    cl = intake_checklist(p, tax_year=YEAR)
    assert residency_blockers(cl) == blockers
    est = estimate_refund(p, YEAR, INCOME)
    assert (est.federal_return, est.residency_definitive is True) == (federal_return, definitive)
    assert not any("CHECK THE PRIOR-YEAR RETURN" in q.prompt for q in cl.next_questions)
    if form is None:
        q = next(q for q in cl.next_questions if q.id == "prior_filings.return_form")
        assert "did it make the First-Year Choice" in q.prompt and "'dual_status'" in q.disambiguation
        return
    assert "prior_filings.return_form" not in qids(cl)
    if form == "not_filed":
        assert any(n.startswith(PRIOR_YEAR_CHOICE_PREFIX) and "'dual_status'" in n for n in cl.notes)
        assert any(x.startswith(PRIOR_YEAR_CHOICE_PREFIX) for x in est.assumptions)
    if form == "1040_with_6013_election":
        check = next(q for q in cl.next_questions if q.id == "residency.facts_check")
        assert PRIOR_YEAR_UNKNOWN_PREFIX in check.prompt and "Choosing Resident Alien Status" in check.prompt
        assert "the day counts it names" not in check.prompt
        # The estimate's route (i) names the same thing — never the timeline and days already recorded.
        assert not any("record the visa timeline and days in the U.S. for 2024" in x for x in est.assumptions)
        assert any("whether that joint return made the IRC 6013(h) choice" in x for x in est.assumptions)
        # The election still in effect for 2025 settles the year (IRC 6013(g)(3)).
        elected = classify(_EXAMPLE_8["timeline"], _EXAMPLE_8["days"], YEAR, first_day_present="2025-01-10",
                           prior_year_return_form=form, section_6013_election=True)
        assert (elected.classification, elected.definitive) == ("resident", True)


def test_tr4_the_prior_year_question_keeps_the_check_wording_only_when_the_check_holds():
    """TR-4 / TR-9 (round 2): the "recorded as ... CHECK THE PRIOR-YEAR RETURN" question is asked only when that
    judgment holds — a recorded 2024 Form 1040 the F-1 timeline cannot support, with the first day of 2025 unknown."""
    p = profile([vp("F-1", "2020-08-15", "2024-12-31", "student"), vp("F-1", "2025-01-01", None, "stem_opt")],
                {**full(2020, 2024), YEAR: 350}, prior_forms={2024: "1040"})
    q = next(q for q in intake_checklist(p, tax_year=YEAR).next_questions if q.id == "prior_filings.return_form")
    assert "recorded as '1040'" in q.prompt and "CHECK THE PRIOR-YEAR RETURN" in q.prompt
    assert "a year a resident's return cannot rest on" in q.prompt


def test_tr4_the_mirror_check_question_points_the_corrections_the_other_way():
    """JR1 review, round 3. The mirror CHECK: a 2024 Form 1040-NR recorded where the H-1B timeline and 300/300/300
    days make 2024 a resident year (substantial presence test, Pub 519 (2025) ch. 1). classify names it ("recorded as
    Form 1040-NR, but ... make 2024 a resident (or dual-status) year"); the intake question must say the same — not
    that 2024 is a year "a resident's return cannot rest on", whose fix (add F/J time) pushes the wrong way."""
    p = profile([vp("H-1B", "2023-01-01")], {2023: 300, 2024: 300, YEAR: 300}, prior_forms={2024: "1040-NR"},
                first_day="2025-01-10")
    r = classify([vp("H-1B", "2023-01-01")], {2023: 300, 2024: 300, YEAR: 300}, YEAR, prior_year_resident=False,
                 first_day_present="2025-01-10")
    assert "recorded as Form 1040-NR" in (prior_year_check(r) or "")
    q = next(q for q in intake_checklist(p, tax_year=YEAR).next_questions if q.id == "prior_filings.return_form")
    assert "recorded as '1040-NR'" in q.prompt and "a resident (or dual-status) year" in q.prompt
    assert "a nonresident's return cannot rest on" in q.prompt and "Form 1040-X" in q.prompt
    assert "a resident's return cannot rest on" not in q.prompt


def test_tr9_irs_example_9_stays_a_settled_split_year_because_2023_had_no_first_year_choice():
    """IRS Example 9: "D had not been present in the United States long enough to establish residency during 2023,
    nor to qualify for the first-year choice ... D was present in the United States for less than 75% of the days
    from 01-01-2023 ... to the last day of 2023." — 2024 stays a definitive dual-status year."""
    d = [{"status": "F-1", "start": "2018-08-15", "end": "2023-06-30"},
         {"status": "J-1 researcher", "start": "2024-08-01", "end": None}]
    dd = {2018: 139, 2019: 365, 2020: 366, 2021: 365, 2022: 365, 2023: 181, 2024: 153, 2025: 365}
    r = classify(d, dd, 2024)
    assert (r.classification, r.definitive, r.residency_starting_date) == ("dual_status_candidate", True, "2024-08-01")


# ── TR-6: a recount from I-94 history settles the answer everywhere ─────────────────────────────────────────────

@pytest.mark.parametrize("provenance, settled", [(I94, True), (US, False)])
def test_tr6_intake_is_ready_exactly_when_the_estimate_is_definitive(provenance, settled):
    """P-043, TR-6. 120/120/120 days is a weighted 180 — near the 183-day line, so a remembered count asks for a
    recount; counts from I-94 travel history are that recount (classify's documented_days), read the same way by
    intake, the estimate and compare_scenarios."""
    timeline = [vp("H-1B", "2023-01-01")]
    days = {2023: 120, 2024: 120, YEAR: 120}
    r = classify(timeline, days, YEAR, documented_days=[2023, 2024, 2025] if settled else None)
    assert (r.classification, r.definitive) == ("nonresident", settled)
    assert any(x.startswith(DOCUMENTED_DAYS_PREFIX) for x in r.reasons) is settled
    p = profile(timeline, days, days_prov=provenance)
    cl = intake_checklist(p, tax_year=YEAR)
    assert (residency_blockers(cl) == []) is settled
    est = estimate_refund(p, YEAR, INCOME)
    assert (est.residency_definitive is True) is settled
    assert est.federal_return == ("1040-NR" if settled else "undetermined")
    cmp = compare_scenarios(p, YEAR, INCOME, [{"name": "single", "filing_status": "single"},
                                              {"name": "raise", "filing_status": "single",
                                               "income_overrides": {"wages": 85_000}}])
    assert all((o.residency_definitive is True) is settled for o in cmp.outcomes)


# ── TR-5: a documented design choice — near-threshold answers say to double-check the counts ────────────────────

def test_tr5_exactly_183_weighted_days_and_the_31_day_minimum_carry_a_double_check_note():
    """TR-5 (design choice, unchanged behavior). IRC 7701(b)(3)(A): the test is met at "at least 31 days" and a
    weighted "183 days or more". On counts as stated, exactly 183 is a resident answer and 30 days a nonresident
    one; each says to double-check the counts. Counts from I-94 history need no such note."""
    timeline = [vp("H-1B", "2023-01-01")]
    at_183 = classify(timeline, {2023: 120, 2024: 120, YEAR: 123}, YEAR)
    assert at_183.classification == "resident"
    assert any(x.startswith(DOUBLE_CHECK_PREFIX) for x in at_183.reasons)
    documented = classify(timeline, {2023: 120, 2024: 120, YEAR: 123}, YEAR, documented_days=[2023, 2024, 2025])
    assert not any(x.startswith(DOUBLE_CHECK_PREFIX) for x in documented.reasons)
    thirty = classify([vp("H-1B", "2022-01-01")], {2023: 365, 2024: 366, YEAR: 30}, YEAR)
    assert thirty.classification == "nonresident"
    assert any(DOUBLE_CHECK_PREFIX in x and "at 31 days you would be a resident" in x for x in thirty.reasons)


# ── TR-3: next_questions never leaves a residency blocker without a question that clears it ─────────────────────

_GATED = {
    "TR-1 green card mid-year, no timeline": dict(us_person=True, lpr_start="2025-06-01"),
    "TR-1 green card mid-year, prior year abroad": dict(days={2024: 0}, us_person=True, lpr_start="2025-06-01"),
    "TR-3 green card mid-year, F-1 days 2025 only": dict(
        timeline=[vp("F-1", "2023-08-15", "2025-05-31", "student")], days={YEAR: 365}, us_person=True,
        lpr_start="2025-06-01"),
    "TR-2 green card 2026, no days": dict(
        timeline=[vp("F-1", "2020-08-15", None, "student")], us_person=True, lpr_start="2026-02-01"),
    "TR-2 green card 2026, days 2025 only": dict(
        timeline=[vp("F-1", "2020-08-15", None, "student")], days={YEAR: 365}, us_person=True,
        lpr_start="2026-02-01"),
    "U.S. person with visa history, no green-card date": dict(
        timeline=[vp("F-1", "2020-08-24", None, "student")], days={2023: 330, 2024: 330, YEAR: 330},
        us_person=True),
    "TR-4 prior 1040, unknown first day": dict(
        timeline=[vp("F-1", "2020-08-15", "2024-12-31", "student"), vp("F-1", "2025-01-01", None, "stem_opt")],
        days={**full(2020, 2024), YEAR: 350}, prior_forms={2024: "1040"}),
    "REG-2 F-1 to H-1B, prior 1040": dict(
        timeline=[vp("F-1", "2021-08-20", "2025-03-31", "student"), vp("H-1B", "2025-04-01")], days=full(2021),
        prior_forms={2024: "1040"}),
    "TR-6 remembered counts near 183": dict(timeline=[vp("H-1B", "2023-01-01")],
                                            days={2023: 120, 2024: 120, YEAR: 120}),
    "TR-7 dual-status F-1 year": dict(
        timeline=[vp("F-1", "2020-08-15", "2024-12-31", "student"), vp("F-1", "2025-01-01", None, "stem_opt")],
        days={**full(2020, 2024), YEAR: 350}, first_day="2025-01-16"),
    "TR-7 contradictory first day": dict(
        timeline=[vp("F-1", "2020-08-15", "2024-12-31", "student"), vp("F-1", "2025-01-01", None, "stem_opt")],
        days=full(2020), first_day="2025-01-16"),
    "TR-9 possible First-Year Choice": dict(timeline=[vp("H-1B", "2024-08-15")], days={2024: 139, YEAR: 350},
                                            first_day="2025-01-10"),
    "TR-10a H-1B arrival": dict(timeline=[vp("H-1B", "2025-03-01")], days={YEAR: 306}, first_day="2025-03-01"),
    "visa filer, no facts": dict(),
    "TR-9 joint election return for a First-Year-Choice year": dict(
        timeline=[vp("H-1B", "2024-08-15")], days={2024: 139, YEAR: 350}, first_day="2025-01-10",
        prior_forms={2024: "1040_with_6013_election"}),
    "TR-3 F-1 to H-1B, remembered 2025 count below the timeline's maximum": dict(
        timeline=[vp("F-1", "2023-08-15", "2025-05-15", "student"), vp("H-1B", "2025-05-16")],
        days={2023: 139, 2024: 300, YEAR: 120}),
}
# Questions whose answers classify (or the residency gate) reads. The home-country address and the first U.S. entry
# (a non-blocking question) settle nothing on their own (JR1 review, round 2), and the hand-off clears only the
# dual-status blocker.
_SETTLING_IDS = {"immigration.visa_timeline", "residency.days_in_us", "residency.days_in_us.recount",
                 "residency.first_day_present", "residency.facts_check", "identity.us_person", "identity.lpr_start",
                 "prior_filings.return_form", "household.section_6013_election"}


def _asks(cl, qid: str) -> bool:
    """Whether next_questions asks classify's open question ``qid``."""
    if qid.startswith("residency.days_in_us."):
        y = int(qid.rsplit(".", 1)[1])
        return "residency.days_in_us.recount" in qids(cl) or (
            "residency.days_in_us" in qids(cl) and y in days_question_years(cl))
    return {"immigration.lpr_start": "identity.lpr_start"}.get(qid, qid) in qids(cl)


@pytest.mark.parametrize("label", sorted(_GATED))
def test_tr3_a_residency_blocker_always_comes_with_a_question_that_can_clear_it(label):
    """P-043, TR-3: "Intake gates ready_to_fill ... and asks the open questions" — next_questions is never empty
    while a residency.* blocker holds, and it asks a question whose answer classify reads (never only the
    home-country address — JR1 review, round 2): for a non-definitive answer, one of classify's own open
    questions, or the residency.facts_check question that names its reasons; intake's undetermined blocker
    matches the estimate's answer."""
    kw = dict(_GATED[label])
    p = profile(kw.pop("timeline", None), kw.pop("days", None), **kw)
    cl = intake_checklist(p, tax_year=YEAR)
    blockers = residency_blockers(cl)
    assert blockers, label
    assert cl.next_questions
    asked = set(qids(cl))
    assert asked & (_SETTLING_IDS | {"residency.dual_status_handoff", "residency.dual_status_return"}), label
    if "residency.undetermined" in blockers:
        assert asked & _SETTLING_IDS, label
        result = residency_profile.classify_person(
            p.immigration, p.residency_facts, YEAR, person=p.identity,
            prior_year_resident=residency_profile.prior_year_resident(p, YEAR),
            prior_year_return_form=residency_profile.prior_year_form(p, YEAR),
        )
        if result is not None:
            assert "residency.facts_check" in asked or any(
                _asks(cl, q) for q in result.open_questions if q != "immigration.first_us_entry"), label
    est = estimate_refund(p, YEAR, INCOME)
    assert ("residency.undetermined" in blockers) == (est.residency_definitive is not True), label


def test_tr3_a_gap_between_the_f1_and_h1b_periods_is_settled_not_a_dead_end():
    """TR-3 (round 2): F-1 to 2025-05-15, H-1B from 2025-10-01, 120 days in 2025. classify said nonresident, not
    definitive, with NO open question ("another lookback year are not exempt" — but 2023 and 2024 are exempt): its
    recount bound took the whole non-exempt span of 2025 (230 days), including the uncovered gap. Pub 519 (2025)
    p. 5: "You are treated as present in the United States on any day you are physically present in the country at
    any time during the day", and "Do not count ... Days you are an exempt individual" — on a timeline assumed
    complete (as for every non-exempt year), the most a recount can count is the non-exempt days the periods cover
    (92) or the reported count if higher (120): under 183, so the nonresident answer is settled. Without the gap,
    a recount of 2025 could reach 230 non-exempt days, and the open question names 2025."""
    days = {2023: 139, 2024: 300, YEAR: 120}
    gap = [vp("F-1", "2023-08-15", "2025-05-15", "student"), vp("H-1B", "2025-10-01")]
    r = classify(gap, days, YEAR, first_us_entry="2023-08-15")
    assert (r.classification, r.definitive, r.open_questions) == ("nonresident", True, [])
    assert any("no recount can change it" in x for x in r.reasons)
    assert not any("another lookback year" in x for x in r.reasons)
    p = profile(gap, days, prior_forms={2024: "1040-NR"})
    assert residency_blockers(intake_checklist(p, tax_year=YEAR)) == []
    est = estimate_refund(p, YEAR, INCOME)
    assert (est.federal_return, est.residency_definitive) == ("1040-NR", True)
    no_gap = [vp("F-1", "2023-08-15", "2025-05-15", "student"), vp("H-1B", "2025-05-16")]
    r = classify(no_gap, days, YEAR, first_us_entry="2023-08-15")
    assert (r.classification, r.definitive, r.open_questions) == ("nonresident", False, ["residency.days_in_us.2025"])
    assert any("recount days present in 2025 from I-94 history" in x for x in r.reasons)
    assert classify(no_gap, days, YEAR, first_us_entry="2023-08-15", documented_days=[2023, 2024, 2025]).definitive
    cl = intake_checklist(profile(no_gap, days), tax_year=YEAR)
    assert residency_blockers(cl) == ["residency.undetermined"] and "residency.days_in_us.recount" in qids(cl)


def test_tr3_the_home_country_address_never_counts_as_the_clearing_question():
    """TR-3 (round 2): the facts_check question appears whenever nothing asked can settle a non-definitive answer —
    even with the home-country address still open — and names classify's material reasons, not a generic "the day
    counts it names"."""
    p = profile(**_EXAMPLE_8, prior_forms={2024: "1040_with_6013_election"})
    cl = intake_checklist(p, tax_year=YEAR)
    assert "residency.home_country_address" in qids(cl)
    check = next(q for q in cl.next_questions if q.id == "residency.facts_check")
    assert "joint Form 1040 under the §6013(g)/(h) election" in check.prompt
    assert "the day counts it names" not in check.prompt


def test_tr3_a_settled_dual_status_year_names_the_hand_off():
    """TR-3 for a settled dual-status year: outside calc op dual_status_return's bounds (P-045 audit: here a
    1099-INT) the one question left is the hand-off, which names the failed bound and the facts that could change it
    — Pub 519 (2025) p. 9: "You are a nonresident alien for the part of the year before that date." Inside the
    bounds the question is the op's inputs instead."""
    p = profile([vp("H-1B", "2025-03-01")], {2023: 0, 2024: 0, YEAR: 306}, first_day="2025-03-01")
    p.income_documents.append(p.income_documents[0].model_copy(update={"kind": "1099-INT", "file": None}))
    cl = intake_checklist(p, tax_year=YEAR)
    assert residency_blockers(cl) == ["residency.dual_status_unsupported"]
    handoff = next(q for q in cl.next_questions if q.id == "residency.dual_status_handoff")
    assert "does not prepare a dual-status return outside calc op dual_status_return" in handoff.prompt
    assert "2025-03-01" in handoff.prompt and "1099-INT" in handoff.prompt
    inside = profile([vp("H-1B", "2025-03-01")], {2023: 0, 2024: 0, YEAR: 306}, first_day="2025-03-01")
    cl = intake_checklist(inside, tax_year=YEAR)
    assert residency_blockers(cl) == ["residency.dual_status_return"]
    route = next(q for q in cl.next_questions if q.id == "residency.dual_status_return")
    assert "calc op dual_status_return can prepare it" in route.prompt and "paystub" in route.prompt


# ── TR-7: the FICA note in a dual-status or unsettled F/J year ──────────────────────────────────────────────────

def _fica_note(p) -> str:
    return next(n for n in intake_checklist(p, tax_year=YEAR).notes if "FICA" in n and "3121(b)(19)" in n)


def test_tr7_a_dual_status_f1_year_says_fica_is_owed_from_the_residency_starting_date():
    """P-046, TR-7. IRS, Foreign student liability for Social Security and Medicare taxes: "The exemption does not
    apply to F-1, J-1, or M-1 students who become resident aliens." Pub 519 (2025) p. 61: "Social security and
    Medicare taxes will be withheld from your pay for these services if you are considered a resident alien" —
    only the nonresident part before the residency starting date can have been withheld in error."""
    timeline = [vp("F-1", "2020-08-15", "2024-12-31", "student"), vp("F-1", "2025-01-01", None, "stem_opt")]
    note = _fica_note(profile(timeline, {**full(2020, 2024), YEAR: 350}, first_day="2025-01-16"))
    assert note.startswith("FICA in a DUAL-STATUS year")
    assert "from 2025-01-16 on is OWED" in note and "become resident aliens" in note
    assert "likely withheld in error" not in note
    assert "only the part of boxes 4 and 6 on wages before that date" in note


def test_tr7_an_unsettled_f1_year_never_calls_fica_likely_withheld_in_error():
    """TR-7: while residency is not settled, no "likely withheld in error" — the resident reading owes FICA."""
    timeline = [vp("F-1", "2020-08-15", "2024-12-31", "student"), vp("F-1", "2025-01-01", None, "stem_opt")]
    note = _fica_note(profile(timeline, {**full(2020, 2024), YEAR: 350}))
    assert "likely withheld in error" not in note
    assert "NOT SETTLED" in note and "become resident aliens" in note
    # A settled nonresident year keeps the original advice.
    settled = _fica_note(profile([vp("F-1", "2023-08-15", None, "student")], full(2023)))
    assert "likely withheld in error" in settled


# ── TR-10: Form 8843 in the dual-status roadmap, the India note, fica_status_change ─────────────────────────────

def _forms(p) -> list[str]:
    return estimate_refund(p, YEAR, INCOME).roadmap.returns_and_forms


def test_tr10a_the_dual_status_roadmap_lists_form_8843_only_with_an_exempt_period_in_the_year():
    """TR-10a. Form 8843 (2025), Who Must File: an alien individual "must file Form 8843 to explain the basis of
    your claim that you can exclude days of presence ... because you: • Were an exempt individual" — an H-1B
    arrival has no exempt days."""
    h1b = _forms(profile([vp("H-1B", "2025-03-01")], {2023: 0, 2024: 0, YEAR: 306}, first_day="2025-03-01"))
    assert not any(f.startswith("Form 8843") for f in h1b)
    # An F-1 student in the 5th exempt year who changes to H-1B on 2025-04-01: the nonresident part is exempt.
    f1 = _forms(profile([vp("F-1", "2021-08-20", "2025-03-31", "student"), vp("H-1B", "2025-04-01")], full(2021)))
    assert any(f.startswith("Form 8843") for f in f1)


@pytest.mark.parametrize("country", ["India", "Republic of India", "republic-of-india", "IN", "Bharat"])
def test_tr10b_the_india_article_21_2_note_matches_the_country_however_written(country):
    """TR-10b: the US-India treaty Art. 21(2) standard-deduction exception is named for an Indian national however
    the country is written."""
    p = profile([vp("F-1", "2023-08-15", None, "student")], full(2023), citizenship=country)
    est = estimate_refund(p, YEAR, IncomeSnapshot(wages=20_000, federal_withholding=1_500))
    assert any("Art. 21(2)" in x for x in est.assumptions)


def test_tr10b_another_country_gets_no_india_note():
    p = profile([vp("F-1", "2023-08-15", None, "student")], full(2023), citizenship="Indonesia")
    est = estimate_refund(p, YEAR, IncomeSnapshot(wages=20_000, federal_withholding=1_500))
    assert not any("Art. 21(2)" in x for x in est.assumptions)


def test_tr10c_fica_status_change_pairs_the_next_employment_period_whatever_the_gap():
    """TR-10c (round 2). IRS, Foreign student liability for Social Security and Medicare taxes (last reviewed
    18-Aug-2026): "The exemption does not apply to F-1, J-1, or M-1 students who change to another immigration
    status which is not exempt" — no adjacency condition. The change is to the next period that is not a visit
    (never a B-2 stay), whatever the gap before it, and only from an F/J/M/Q period that overlaps the tax year (an
    F-1 period that ended in 2023, or on 2024-12-31, leaves no 2025 'F-1 part')."""
    with_visit = [vp("F-1 OPT", "2024-06-01", "2025-03-31"), vp("B-2", "2025-04-01", "2025-04-30"),
                  vp("H-1B", "2025-05-01")]
    assert fica_status_change(with_visit, YEAR) == ("F-1 OPT", "H-1B", date(2025, 5, 1))
    ended_2023 = [vp("F-1", "2019-08-01", "2023-05-31"), vp("H-1B", "2025-03-01")]
    assert fica_status_change(ended_2023, YEAR) is None
    ended_2024 = [vp("F-1", "2020-08-01", "2024-12-31"), vp("H-1B", "2025-01-01")]
    assert fica_status_change(ended_2024, YEAR) is None
    adjacent = [vp("F-1", "2020-08-01", "2025-09-30"), vp("H-1B", "2025-10-01")]
    assert fica_status_change(adjacent, YEAR) == ("F-1", "H-1B", date(2025, 10, 1))
    for f1_end in ("2025-09-29", "2025-08-31", "2025-02-28"):   # a 1-day, a 30-day and a 7-month gap
        timeline = [vp("F-1", "2020-08-01", f1_end), vp("H-1B", "2025-10-01")]
        assert fica_status_change(timeline, YEAR) == ("F-1", "H-1B", date(2025, 10, 1)), f1_end


@pytest.mark.parametrize("f1_end", ["2025-09-29", "2025-08-31"], ids=["1-day gap", "30-day gap"])
def test_tr10c_a_gap_before_the_h1b_start_still_limits_the_fica_claim_to_the_f1_part(f1_end):
    """P-046, TR-10c (round 2): a settled Form 1040-NR filer whose F-1 period ends a day (or a month) before the
    H-1B start is told that only the F-1 part of W-2 boxes 4 and 6 can have been withheld in error — FICA on the
    H-1B wages is owed ("The exemption does not apply to F-1, J-1, or M-1 students who change to another
    immigration status which is not exempt") — in the intake note and in the estimate, never "likely withheld in
    error" or a claim for the whole of boxes 4 and 6."""
    p = profile([vp("F-1", "2023-08-15", f1_end, "student"), vp("H-1B", "2025-10-01")],
                {2023: 139, 2024: 300, YEAR: 300}, prior_forms={2024: "1040-NR"})
    cl = intake_checklist(p, tax_year=YEAR)
    assert residency_blockers(cl) == []
    note = _fica_note(p)
    assert "for the F-1 part only" in note and "change to H-1B on 2025-10-01 is OWED" in note
    assert "likely withheld in error" not in note and "the claim amount is W-2 box 4 + box 6" not in note
    est = estimate_refund(p, YEAR, INCOME)
    assert (est.federal_return, est.residency_definitive) == ("1040-NR", True)
    fica = [x for x in est.assumptions if "FICA-EXEMPT" in x]
    assert fica and all("only for the F-1 part of 2025" in x and "AT LEAST" not in x for x in fica)


# ── IRS Tax residency status examples 1-10 ──────────────────────────────────────────────────────────────────────

def _between(start: date, end: date) -> int:
    return (end - start).days + 1


_W = [{"status": "F-1", "start": "2020-08-15", "end": None}]
_WD = {2020: _between(date(2020, 8, 15), date(2020, 12, 31)), 2021: 365, 2022: 365, 2023: 365, 2024: 366, 2025: 365}
_L = [{"status": "F-2", "start": "2020-08-15", "end": "2022-06-14"},
      {"status": "TPS", "start": "2022-06-15", "end": "2023-09-14"},
      {"status": "LPR", "start": "2023-09-15", "end": None}]
_A = [{"status": "J-1 research scholar", "start": "2023-08-29", "end": None}]
_AD = {2023: _between(date(2023, 8, 29), date(2023, 12, 31)), 2024: 366, 2025: 365}
_G = [{"status": "L-1", "start": "2023-04-30", "end": None}]
_GD = {2023: 246, 2024: 366, 2025: 365}
_R = [{"status": "B-2 visitor", "start": "2023-03-15", "end": "2023-11-14"},
      {"status": "F-1", "start": "2023-11-15", "end": None}]
_RD = {2023: _between(date(2023, 3, 15), date(2023, 12, 31)), 2024: 366, 2025: 365}
_K = [{"status": "F-1", "start": "2023-08-25", "end": "2025-05-14"}, {"status": "LPR", "start": "2025-05-15", "end": None}]
_KD = {2023: _between(date(2023, 8, 25), date(2023, 12, 31)), 2024: 366, 2025: 365}
_S = [{"status": "H-1B", "start": "2024-08-15", "end": None}]
_SD = {2024: _between(date(2024, 8, 15), date(2024, 12, 31)), 2025: 365}
_D = [{"status": "F-1", "start": "2018-08-15", "end": "2023-06-30"},
      {"status": "J-1 researcher", "start": "2024-08-01", "end": None}]
_DD = {2018: 139, 2019: 365, 2020: 366, 2021: 365, 2022: 365, 2023: 181, 2024: 153, 2025: 365}
_M = [{"status": "J-1 researcher", "start": "2022-08-15", "end": "2024-08-09"},
      {"status": "F-1", "start": "2024-08-10", "end": None}]
_MD = {2022: _between(date(2022, 8, 15), date(2022, 12, 31)), 2023: 365, 2024: 366, 2025: 365}


@pytest.mark.parametrize("label, args, kwargs, expected", [
    # Ex 1: "residency starting date under IRC § 7701(b) is 01-01-2025"
    ("Ex1 W 2025", (_W, _WD, 2025), {}, ("resident", "1040", None)),
    ("Ex1 W 2024", (_W, _WD, 2024), {}, ("nonresident", "1040-NR", None)),
    # Ex 2: "residency starting date under IRC § 7701(b) is 06-15-2022"
    ("Ex2 L 2022", (_L, _WD, 2022), {}, ("dual_status_candidate", "dual_status", "2022-06-15")),
    ("Ex3 L 2024", (_L, _WD, 2024), {"is_lawful_permanent_resident": True, "lpr_start": "2023-09-15"},
     ("resident", "1040", None)),
    # Ex 4: "residency starting date under IRC § 7701(b) is 01-01-2025"
    ("Ex4 A 2024", (_A, _AD, 2024), {}, ("nonresident", "1040-NR", None)),
    ("Ex4 A 2025", (_A, _AD, 2025), {}, ("resident", "1040", None)),
    # Ex 5: "residency starting date under IRC § 7701(b) is 04-30-2023"
    ("Ex5 G 2023", (_G, _GD, 2023), {}, ("dual_status_candidate", "dual_status", "2023-04-30")),
    ("Ex5 G 2024", (_G, _GD, 2024), {}, ("resident", "1040", None)),
    # Ex 6: "residency starting date under IRC § 7701(b) is 03-15-2023"
    ("Ex6 R 2023", (_R, _RD, 2023), {}, ("dual_status_candidate", "dual_status", "2023-03-15")),
    ("Ex6 R 2024", (_R, _RD, 2024), {}, ("nonresident", "1040-NR", None)),
    # Ex 7: "residency starting date under IRC § 7701(b) is 05-15-2025, per both the green card test ... and the
    # substantial presence test"
    ("Ex7 K 2024", (_K, _KD, 2024), {}, ("nonresident", "1040-NR", None)),
    ("Ex7 K 2025", (_K, _KD, 2025), {"is_lawful_permanent_resident": True, "lpr_start": "2025-05-15"},
     ("dual_status_candidate", "dual_status", "2025-05-15")),
    # Ex 8: "residency starting date is 01-01-2025 (the first day of presence in United States during the calendar
    # year in which S met the substantial presence test)"
    ("Ex8 S 2025", (_S, _SD, 2025), {}, ("resident", "1040", None)),
    # Ex 9: "D is a dual-status individual" for 2024, "residency starting date is 08-01-2024"
    ("Ex9 D 2024", (_D, _DD, 2024), {}, ("dual_status_candidate", "dual_status", "2024-08-01")),
    ("Ex9 D 2025", (_D, _DD, 2025), {}, ("resident", "1040", None)),
    # Ex 10: "residency starting date is 01-01-2024 (first day present in the United States during the year M met
    # the substantial presence test)"
    ("Ex10 M 2023", (_M, _MD, 2023), {}, ("nonresident", "1040-NR", None)),
    ("Ex10 M 2024", (_M, _MD, 2024), {}, ("resident", "1040", None)),
])
def test_irs_tax_residency_status_examples_still_hold(label, args, kwargs, expected):
    """IRS, Tax residency status examples (last reviewed 15-Dec-2026), Examples 1-10, after the JR1 review fixes:
    each year's classification, return and residency starting date are the IRS answer, and each is settled."""
    r = classify(*args, **kwargs)
    assert (r.classification, r.return_form, r.residency_starting_date) == expected, label
    assert r.definitive, label


def test_irs_example_8_2024_first_year_choice_is_available_once_2025_is_met():
    """IRS Example 8: "S could make the first-year choice under IRC § 7701(b)(2)(A) and qualify for a residency
    starting date of 08-15-2024" — the FYC window screen (31 days in a row, 75% to December 31) lets it through."""
    r = classify(_S, {2024: _SD[2024]}, 2024, following_year_days=365)
    assert r.classification == "nonresident"
    assert r.first_year_choice is not None and r.first_year_choice.available
