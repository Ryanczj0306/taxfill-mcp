"""P-045 audit (2026-12-21): the TY2025 nonresident ops end to end — residency -> intake -> estimate -> the calc ops
(first_year_choice, dual_status_return, amend_1040nr) -> filing_summary / file_and_pay — say ONE bounded truth.

* Inside calc op dual_status_return's bounds (TY2025, one change of status, single or MFS, U.S.-source W-2 wages,
  itemized only, no credits or dependents) a dual-status year routes to that op; outside them every surface refuses
  and names the bound that failed. Pub. 519 (2025) p. 48: "Dual-status taxpayers cannot e-file their U.S. income tax
  return for tax year 2025."
* The First-Year Choice is the user's decision: nothing elects it but elect=true on an available result (Pub. 519
  (2025) p. 11: "You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence test
  for 2026").
* Missing facts are asked, never assumed.
* A paper Form 1040-X for a Form 1040-NR (or a 1040 <-> 1040-NR switch) reconciles prior refunds and payments the
  Form 1040-X lines 16-22 way (Instructions for Form 1040-X (Rev. December 2025), Lines 16 and 18).

Synthetic Texas controls only (fictitious names, SSNs 999-88-xxxx); no network, no blank needed.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from taxfill_core.calc import fica_status_change
from taxfill_core.dual_status import HANDOFF, PAPER_ONLY, SCOPE, dual_status_return, scope_check
from taxfill_core.estimate import IncomeSnapshot, estimate_refund
from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.filing_summary import filing_summary
from taxfill_core.first_year_choice import WAIT_FOR_SPT, first_year_choice
from taxfill_core.form_1040x_nr import amend_1040nr
from taxfill_core.intake import intake_checklist
from taxfill_core.residency import (
    STUDENT_LIMIT_PREFIX,
    classify,
    dual_status_unsupported_reason,
    first_year_choice_unsupported_reason,
)
from taxfill_core.schemas.profile import Profile

YEAR = 2025
US = {"kind": "user_stated"}
SRC = Path(__file__).resolve().parents[1] / "src" / "taxfill_core"


def _vp(status, sub, start, end=None):
    return {"status": status, "sub_status": sub, "start": start, "end": end}


# Control (i): an F-1 student since August 2021 (inside the 5-year exempt window through 2025), OPT June 1 - September
# 30, H-1B from October 1, 2025, present in Texas all year.
OPT_H1B = [_vp("F-1", "student", "2021-08-15", "2025-05-31"), _vp("F-1", "opt", "2025-06-01", "2025-09-30"),
           _vp("H-1B", "employment", "2025-10-01")]
# Control (ii): the same student on STEM OPT for the rest of 2025 (F-1 all year).
STEM = [_vp("F-1", "student", "2021-08-15", "2025-05-31"), _vp("F-1", "stem opt", "2025-06-01")]
DAYS = {2021: 139, 2022: 365, 2023: 365, 2024: 366, 2025: 365}
# Control (iii): F-1 since August 2020 — 2025 is the 6th calendar year as a student.
SIXTH = [_vp("F-1", "student", "2020-08-15", "2025-05-31"), _vp("F-1", "opt", "2025-06-01", "2025-09-30"),
         _vp("H-1B", "employment", "2025-10-01")]
SIXTH_DAYS = {2020: 139, **DAYS}
ALL_2025 = [{"arrive": "2025-01-01", "depart": None}]
WAGES = [{"label": "Example Widgets LLC W-2", "box1": 96_000, "box2": 10_800,
          "nonresident_period": {"wages": 72_000, "withholding": 8_100},
          "resident_period": {"wages": 24_000, "withholding": 2_700}}]


def _fyc(visa=OPT_H1B, **kw):
    args = dict(year=YEAR, visa_periods=visa, days_by_year=DAYS, presence=ALL_2025, prior_year_resident=False,
                prior_year_choice=False, first_us_entry="2021-08-15")
    args.update(kw)
    return first_year_choice(**args)


# ── the three synthetic Texas controls ───────────────────────────────────────────────────────────────────────────


def test_control_i_opt_to_h1b_on_october_1_is_a_form_1040nr_year_and_never_an_automatic_choice():
    r = classify(OPT_H1B, DAYS, YEAR, first_us_entry="2021-08-15", prior_year_resident=False)
    assert (r.classification, r.definitive, r.return_form) == ("nonresident", True, "1040-NR")
    assert (r.spt.days_current_year, r.spt.meets_spt) == (92, False)  # only the H-1B days count
    # The 2026 days are not recorded: the choice is refused for that reason alone — never assumed either way.
    assert r.first_year_choice is not None and r.first_year_choice.available is False
    assert "2026" in r.first_year_choice.refused_reason
    with_2026 = classify(OPT_H1B, DAYS, YEAR, first_us_entry="2021-08-15", prior_year_resident=False,
                         following_year_days=365)
    # Open now — and still a Form 1040-NR year: the residency engine reports the choice, it never makes it.
    assert with_2026.first_year_choice.available is True and with_2026.first_year_choice.supported is False
    assert (with_2026.classification, with_2026.return_form) == ("nonresident", "1040-NR")
    assert "NEVER elects" in with_2026.first_year_choice.unsupported_reason
    # FICA: owed on the wages from the change to H-1B (the F-1 exemption does not reach it).
    assert fica_status_change(OPT_H1B, YEAR) == ("F-1", "H-1B", date(2025, 10, 1))


def test_control_i_the_first_year_choice_waits_for_2026_and_elects_only_on_the_users_decision():
    pending = _fyc(as_of="2026-03-01")
    assert (pending.status, pending.elected) == ("pending_next_year_spt", False)
    assert any("file Form 4868 by 2026-04-15" in t for t in pending.timing)
    # elect=true before the 2026 test is met is refused, not honoured.
    early = _fyc(as_of="2026-03-01", elect=True)
    assert early.elected is False and early.election_refused_reason
    available = _fyc(following_year_days=365)
    assert (available.status, available.elected, available.statement_is_final) == ("available", False, False)
    assert (available.residency_starting_date, available.qualifying_period.window_days) == ("2025-10-01", 92)
    assert available.without_the_choice["return_form"] == "1040-NR"
    # A recorded 2026 count short of the test (150 + 92/3 < 183): not available, and elect=true changes nothing.
    short = _fyc(following_year_days=150, elect=True)
    assert short.status == "not_available" and not short.elected
    elected = _fyc(following_year_days=365, elect=True)
    assert elected.elected is True
    # dual_status_return refuses a choice that was not elected — the op never makes it for the user.
    with pytest.raises(ValueError, match="REFUSED"):
        dual_status_return(year=YEAR, direction="arrival", change_date="2025-10-01",
                           residency_basis="first_year_choice", filing_status="single", wages=WAGES,
                           first_year_choice=available.model_dump(mode="json"))


def test_control_i_elected_the_dual_status_return_goes_on_paper_with_the_choice_statement_and_the_wait():
    elected = _fyc(following_year_days=365, elect=True)
    dual = dual_status_return(year=YEAR, direction="arrival", change_date="2025-10-01",
                              residency_basis="first_year_choice", filing_status="single", wages=WAGES,
                              first_year_choice=elected.model_dump(mode="json"))
    assert (dual.combined["tax"], dual.bottom_line) == (16_040, -5_240)
    item = dict(dual.manifest_item)
    assert item["first_year_choice"] is True and item["dual_status_prepared_by"] == "dual_status_return"
    ret = file_and_pay([FilingManifestItem(**item, state="TX")]).returns[0]
    assert ret.notes[0].startswith("PREPARED by calc op dual_status_return") and PAPER_ONLY[-60:] in ret.notes[0]
    assert any(a.startswith("ATTACH THE SIGNED FIRST-YEAR CHOICE STATEMENT") for a in ret.assemble)
    assert ret.deadlines[0] == "First-Year Choice timing — " + WAIT_FOR_SPT
    # Instructions for Form 1040-NR (2025) p. 13: a dual-status return with a payment mails to Charlotte P.O. Box
    # 1303 — the arrival-year Form 1040 too, never the Form 1040 table for Texas.
    assert ret.mailing_address == "Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303, U.S.A."
    assert any("What and Where To File for a Dual-Status Year" in c.source for c in ret.citations)
    summary = filing_summary([FilingManifestItem(**item, state="TX")]).items[0]
    assert summary.notes[0].startswith("Dual-status 2025 return PREPARED by calc op dual_status_return")
    assert "cannot e-file" in summary.notes[0]
    assert summary.deadline_status.startswith("First-Year Choice timing — Pub. 519 (2025) p. 11")


def test_control_ii_stem_opt_all_year_is_exempt_with_no_choice_and_no_dual_status_year():
    r = classify(STEM, DAYS, YEAR, first_us_entry="2021-08-15", prior_year_resident=False, following_year_days=365)
    assert (r.classification, r.definitive, r.return_form) == ("nonresident", True, "1040-NR")
    assert r.spt.days_current_year == 0
    assert r.first_year_choice.available is False
    assert _fyc(STEM, following_year_days=365).status == "not_available"
    assert _fyc(STEM, following_year_days=365, elect=True).elected is False
    assert fica_status_change(STEM, YEAR) is None  # F-1 all year: no change of status


def test_control_iii_a_sixth_student_year_counts_the_days_and_asks_instead_of_exempting_them():
    r = classify(SIXTH, SIXTH_DAYS, YEAR, first_us_entry="2020-08-15", prior_year_resident=False)
    assert (r.classification, r.definitive, r.return_form) == ("resident", True, "1040")
    assert r.spt.days_current_year == 365  # counted: never silently treated as exempt
    limit = next(x for x in r.reasons if x.startswith(STUDENT_LIMIT_PREFIX))
    # Pub. 519 (2025) p. 7, quoted exactly; the answer stays the counted one and the user is ASKED.
    assert ("You will not be an exempt individual as a student in 2025 if you have been exempt as a teacher, "
            "trainee, or student for any part of more than 5 calendar years unless you meet both of the following "
            "requirements.") in limit
    assert "never treats those days as exempt on its own" in limit and "ASK the user" in limit
    assert "workspace_record_position" in limit
    assert not any(x.startswith(STUDENT_LIMIT_PREFIX) for x in classify(
        OPT_H1B, DAYS, YEAR, first_us_entry="2021-08-15", prior_year_resident=False).reasons)


# ── intake: the dual-status route inside and outside the bounds ───────────────────────────────────────────────────


def _a(v):
    return {"value": v, "provenance": US}


def _doc(kind, status="have"):
    return {"kind": kind, "status": status, "provenance": US}


_FULL = [_doc("W-2"), _doc("paystub"), _doc("1095-A", "not_applicable"), _doc("foreign bank account", "not_applicable")]


def _profile(docs=_FULL, *, year=YEAR, filing_status="single", marital="unmarried", first_day="03-01", deps=None,
             timeline=None, days=None, prior=None):
    timeline = timeline or [{"status": "H-1B", "start": f"{year}-03-01", "end": None, "provenance": US}]
    days = days or {year - 2: 0, year - 1: 0, year: 306}
    p = {"identity": {"name": _a("Alex Sample"), "tax_id": _a("999-88-0201"), "us_person": _a(False),
                      "mailing_address": _a("1 Sample Way, Austin, TX 78701")},
         "household": {"marital_status": _a(marital), "no_other_taxpayers": _a(True),
                       "filing_status": _a(filing_status)},
         "immigration": {"visa_timeline": timeline},
         "residency_facts": {"days_in_us": {str(y): _a(d) for y, d in days.items()}},
         "income_documents": list(docs),
         "deductions_and_payments": {str(year): {k: _a("none") for k in (
             "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied", "w2_box14",
             "hsa_coverage")}},
         "prior_filings": {"filed_years": _a([year - 1])}}
    if first_day:
        p["residency_facts"]["first_day_present"] = {str(year): _a(f"{year}-{first_day}")}
    if prior:
        p["prior_filings"]["return_forms"] = {str(year - 1): _a(prior)}
    if deps:
        p["household"]["dependents"] = deps
    return Profile.model_validate(p)


def _blockers(cl):
    return [b for b in cl.ready_to_fill_blockers if b.startswith("residency.")]


def test_intake_inside_the_bounds_routes_to_the_op_and_is_ready_only_when_its_inputs_are_recorded():
    cl = intake_checklist(_profile(), tax_year=YEAR)
    assert cl.ready_to_fill and _blockers(cl) == []
    note = next(n for n in cl.notes if n.startswith("2025 reads as a DUAL-STATUS year"))
    assert "calc op dual_status_return" in note and "residency_basis 'substantial_presence_test'" in note
    assert "ready_to_fill means: run that op" in note and PAPER_ONLY in note and HANDOFF in note
    # Each missing input is asked, never assumed: the paystub split, the 1095-A and foreign-account answers.
    for drop, needle in ((1, "paystub"), (2, "1095-a"), (3, "foreign-account")):
        cl = intake_checklist(_profile([d for i, d in enumerate(_FULL) if i != drop]), tax_year=YEAR)
        assert _blockers(cl) == ["residency.dual_status_return"] and not cl.ready_to_fill, needle
        q = next(q for q in cl.next_questions if q.id == "residency.dual_status_return")
        assert needle in q.prompt.lower(), (needle, q.prompt)


@pytest.mark.parametrize("label, kw, bound", [
    ("interest income", dict(docs=[*_FULL, _doc("1099-INT")]), "1099-INT"),
    ("married filing jointly", dict(filing_status="married_filing_jointly", marital="married"),
     "married_filing_jointly"),
    ("head of household", dict(filing_status="head_of_household"), "head_of_household"),
    ("a dependent", dict(deps=[{"name": "Sam Sample", "relationship": "child", "dob": "2019-01-01",
                                "provenance": US}]),
     "dependent"),
    ("TY2024", dict(year=2024), "TY2025"),
])
def test_intake_outside_the_bounds_refuses_and_names_the_bound(label, kw, bound):
    year = kw.get("year", YEAR)
    cl = intake_checklist(_profile(**kw), tax_year=year)
    assert "residency.dual_status_unsupported" in _blockers(cl) and not cl.ready_to_fill, label
    handoff = next(q for q in cl.next_questions if q.id == "residency.dual_status_handoff")
    assert bound in handoff.prompt, (label, handoff.prompt)
    assert handoff.why == dual_status_unsupported_reason(year)
    note = next(n for n in cl.notes if n.startswith(f"{year} reads as a DUAL-STATUS year"))
    assert "NOT SUPPORTED here" in note and "ready_to_fill stays false" in note


def test_intake_never_assumes_the_missing_residency_facts():
    # No first day present in 2025: the change date is asked, never taken from the visa period's start (Pub. 519
    # (2025) p. 9: "your residency starting date is generally the first day you are present in the United States
    # during that calendar year").
    cl = intake_checklist(_profile(first_day=None), tax_year=YEAR)
    assert _blockers(cl) == ["residency.dual_status_return"] and not cl.ready_to_fill
    q = next(q for q in cl.next_questions if q.id == "residency.dual_status_return")
    assert "residency_facts.first_day_present.2025" in q.prompt and "only the earliest it can be" in q.prompt
    # A green card later in the year does not settle it when the substantial presence test starts residency earlier
    # (Pub. 519 (2025) p. 10: the starting date is "the earlier of" the two): still asked, never the visa's start.
    green = _profile(first_day=None).model_dump(mode="json")
    green["identity"].update(us_person=_a(True), lpr_start=_a("2025-09-01"))
    cl = intake_checklist(Profile.model_validate(green), tax_year=YEAR)
    assert _blockers(cl) == ["residency.dual_status_return"] and not cl.ready_to_fill
    q = next(q for q in cl.next_questions if q.id == "residency.dual_status_return")
    assert "residency_facts.first_day_present.2025" in q.prompt
    # No visa timeline at all: residency is undetermined, and the timeline is asked.
    bare = _profile(timeline=None, first_day=None).model_copy(update={"immigration": None})
    cl = intake_checklist(bare, tax_year=YEAR)
    assert _blockers(cl)[0] == "residency.undetermined" and not cl.ready_to_fill
    # The First-Year Choice with the 2026 days missing: a note, never an election; the 1040-NR answer stands.
    tl = [{**p, "provenance": US} for p in OPT_H1B]
    cl = intake_checklist(_profile(timeline=tl, days=DAYS, first_day=None, prior="1040-NR"), tax_year=YEAR)
    note = next(n for n in cl.notes if n.startswith("FIRST-YEAR CHOICE"))
    assert "never made for you" in note and "residency_facts.days_in_us.2026" in note
    assert "pass elect=true ONLY after you decide" in note and WAIT_FOR_SPT in note
    assert "residency.dual_status_return" not in cl.ready_to_fill_blockers


def test_scope_check_reports_failed_pending_and_confirm_separately():
    ok = scope_check(YEAR, filing_status="single", documents=[("W-2", "have"), ("paystub", "have")])
    assert ok.in_scope and ok.failed == [] and ok.pending == []
    bad = scope_check(2026, filing_status="married_filing_jointly", dependents=1, other_income=["interest"])
    assert not bad.in_scope and len(bad.failed) == 4
    assert scope_check(YEAR, filing_status=None, documents=[("W-2", "have")]).pending
    assert "TY2025" in SCOPE and "taxfill does not prepare the dual-status return" in HANDOFF


# ── estimate: a full-year approximation either way, with the route named ─────────────────────────────────────────


def test_estimate_names_the_route_inside_and_the_failed_bound_outside():
    inside = estimate_refund(_profile(), YEAR, IncomeSnapshot(wages=60_000, federal_withholding=8_000))
    assert inside.federal_return == "dual_status"
    assert inside.residency_caveat.startswith("FULL-YEAR APPROXIMATION, not the dual-status return")
    medicare = estimate_refund(_profile(), YEAR, IncomeSnapshot(wages=260_000, federal_withholding=60_000))
    assert medicare.residency_caveat.startswith("NOT SUPPORTED: full-year approximation")
    assert "Additional Medicare Tax" in medicare.residency_caveat
    other = estimate_refund(_profile(), YEAR, IncomeSnapshot(wages=60_000, federal_withholding=8_000, dividends=90))
    assert "(dividends)" in other.residency_caveat and "NOT SUPPORTED" in other.roadmap.returns_and_forms[0]


# ── no auto-election anywhere ───────────────────────────────────────────────────────────────────────────────────


def test_nothing_sets_an_election_without_the_users_explicit_input():
    """Every source line that could set a First-Year Choice or a section 6013 election is gated on an explicit input:
    elected only from elect=true on an available result; the manifest's first_year_choice only from an op call whose
    residency_basis is 'first_year_choice' (which itself refuses an unelected result); section_6013_election only
    from a recorded or user-confirmed fact (estimate's P-018 pricing), never written back to the profile."""
    allowed = {
        "first_year_choice.py": [r'elected = elect and status == "available"'],
        "dual_status.py": [r'\*\*\(\{"first_year_choice": True\} if residency_basis == "first_year_choice" else \{\}\)'],
        "estimate.py": [r"section_6013_election=True\) if elected else None",
                        r"section_6013_election=True\) if election else base"],
    }
    pattern = re.compile(r'elected\s*=\s*(True|elect\b)|"first_year_choice":\s*True|section_6013_election\s*=\s*True'
                         r'|"section_6013_election":\s*True')
    hits = []
    for path in sorted(SRC.glob("*.py")):
        for line in path.read_text(encoding="utf-8").splitlines():
            code = re.sub(r"``[^`]*``", "", line.split("#", 1)[0])  # docstring examples are not code
            if pattern.search(code):
                if not any(re.search(ok, code) for ok in allowed.get(path.name, [])):
                    hits.append(f"{path.name}: {line.strip()}")
    assert hits == [], hits
    assert first_year_choice_unsupported_reason(2026).startswith("NOT SUPPORTED by taxfill: the First-Year Choice")


def test_file_and_pay_refuses_a_first_year_choice_flag_off_its_one_case():
    from pydantic import ValidationError
    for bad in (dict(form="1040", tax_year=2025, bottom_line=0, first_year_choice=True),  # not dual-status
                dict(form="1040-NR", tax_year=2025, bottom_line=0, dual_status=True, first_year_choice=True),
                dict(form="1040", tax_year=2024, bottom_line=0, dual_status=True, first_year_choice=True),
                dict(form="1040", tax_year=2025, bottom_line=0, original_form="1040-NR")):  # not amended
        with pytest.raises(ValidationError):
            FilingManifestItem(**bad)


def test_an_unprepared_or_amended_dual_status_item_gets_a_hand_off_banner_naming_the_one_prepared_case():
    plain = file_and_pay([FilingManifestItem(form="1040", tax_year=2025, bottom_line=10, state="TX",
                                             dual_status=True)]).returns[0]
    assert plain.notes[0].startswith("UNSUPPORTED — this dual-status return was not prepared by taxfill")
    assert "calc op dual_status_return's (TY2025, wage-only" in plain.notes[0]
    assert plain.mailing_address.startswith("Department of the Treasury, Internal Revenue Service, Austin, TX 73301-0215")
    amended = file_and_pay([FilingManifestItem(form="1040-X", tax_year=2025, bottom_line=10, state="TX",
                                               amended=True, dual_status=True,
                                               attached_forms=["1040"])]).returns[0]
    assert amended.notes[0].startswith("UNSUPPORTED — taxfill does not prepare the amendment of a dual-status return")
    summary = filing_summary([FilingManifestItem(form="1040", tax_year=2025, bottom_line=10, state="TX",
                                                 dual_status=True)]).items[0]
    assert summary.notes[0].startswith("Dual-status 2025 return NOT prepared by taxfill")


# ── amend_1040nr: prior refunds and payments, and the switches ─────────────────────────────────────────────────


_NR_OWED = {"form": "1040-NR", "filing_status": "single", "dual_status": False, "lines": {
    "1a": 40_000, "1z": 40_000, "9": 40_000, "11a": 40_000, "11b": 40_000, "15": 40_000, "16": 4_565, "18": 4_565,
    "22": 4_565, "24": 4_565, "25a": 3_000, "25d": 3_000, "33": 3_000, "37": 1_565}}
_NR_MORE_WITHHOLDING = {**_NR_OWED, "lines": {**_NR_OWED["lines"], "25a": 3_500, "25d": 3_500, "33": 3_500,
                                              "37": 1_065}}
_F1040_REFUND = {"form": "1040", "filing_status": "single", "dual_status": False, "lines": {
    "1a": 40_000, "1z": 40_000, "9": 40_000, "11a": 40_000, "11b": 40_000, "12e": 15_750, "14": 15_750, "15": 24_250,
    "16": 2_675, "18": 2_675, "22": 2_675, "24": 2_675, "25a": 3_000, "25d": 3_000, "33": 3_000, "34": 325,
    "35a": 325}}


def test_amend_1040nr_counts_the_tax_paid_with_the_original_and_never_assumes_it():
    # i1040x Line 16: the amount paid with the original counts; it is asked, never assumed.
    with pytest.raises(ValueError, match="paid_with_original .* is required"):
        amend_1040nr(YEAR, _NR_OWED, _NR_MORE_WITHHOLDING)
    with pytest.raises(ValueError, match="more than the tax the original showed owed"):
        amend_1040nr(YEAR, _NR_OWED, _NR_MORE_WITHHOLDING, payments={"paid_with_original": 1_600})
    r = amend_1040nr(YEAR, _NR_OWED, _NR_MORE_WITHHOLDING, payments={"paid_with_original": 1_565})
    rec = r.review_only["reconciliation"]
    # (3,500 corrected payments + 1,565 paid with the original) - 0 = 5,065 against 4,565: a further refund of 500.
    assert (rec["total_paid"], rec["further_refund"], r.bottom_line) == (5_065, 500, 500)
    after = amend_1040nr(YEAR, _NR_OWED, _NR_MORE_WITHHOLDING,
                         payments={"paid_with_original": 1_000, "paid_after_filing": 565})
    assert after.review_only["reconciliation"]["further_refund"] == 500
    item = dict(r.manifest_item)
    assert item["original_form"] == "1040-NR" and item["attached_forms"] == ["1040-NR"]
    ret = file_and_pay([FilingManifestItem(**item, state="TX")]).returns[0]
    assert "73301-0215" in ret.mailing_address and ret.assemble[0].startswith("Paper Form 1040-X amending a Form 1040-NR")


def test_amend_1040nr_switch_1040_to_1040nr_takes_back_the_refund_already_received():
    residency = classify([_vp("F-1", "student", "2023-08-15")], {2023: 139, 2024: 366, 2025: 365}, YEAR,
                         first_us_entry="2023-08-15", prior_year_resident=False).model_dump(mode="json")
    with pytest.raises(ValueError, match="refund_received is required"):
        amend_1040nr(YEAR, _F1040_REFUND, _NR_OWED, residency=residency)
    with pytest.raises(ValueError, match="refund_difference"):
        amend_1040nr(YEAR, _F1040_REFUND, _NR_OWED, residency=residency, payments={"refund_received": 300})
    offset = amend_1040nr(YEAR, _F1040_REFUND, _NR_OWED, residency=residency,
                          payments={"refund_received": 300, "refund_difference": "treasury_offset"})
    assert any("still counts in full (i1040x Line 18)" in c for c in offset.confirm)
    r = amend_1040nr(YEAR, _F1040_REFUND, _NR_OWED, residency=residency, payments={"refund_received": 325})
    assert (r.switch, r.review_only["reconciliation"]["tax_to_pay_now"], r.bottom_line) == ("1040_to_1040nr", 1_890,
                                                                                            -1_890)
    ret = file_and_pay([FilingManifestItem(**r.manifest_item, state="TX")]).returns[0]
    assert "73301-0215" in ret.mailing_address
    summary = filing_summary([FilingManifestItem(**r.manifest_item, state="TX")]).items[0]
    assert any("never written on page 1" in n for n in summary.notes)


def test_amend_1040nr_switch_1040nr_to_1040_follows_the_paper_procedure_and_the_state_chart():
    residency = classify(SIXTH, SIXTH_DAYS, YEAR, first_us_entry="2020-08-15",
                         prior_year_resident=False).model_dump(mode="json")
    assert residency["return_form"] == "1040"
    r = amend_1040nr(YEAR, _NR_OWED, _F1040_REFUND, residency=residency, payments={"paid_with_original": 1_565})
    # (3,000 + 1,565) - 0 = 4,565 kept against 2,675: a further refund of 1,890.
    assert (r.switch, r.bottom_line) == ("1040nr_to_1040", 1_890)
    assert r.manifest_item["original_form"] == "1040-NR" and r.manifest_item["attached_forms"] == ["1040"]
    ret = file_and_pay([FilingManifestItem(**r.manifest_item, state="TX")]).returns[0]
    assert ret.assemble[0].startswith("Paper Form 1040-X amending a Form 1040-NR")
    assert any(n.startswith("Switching from Form 1040-NR to Form 1040") for n in ret.notes)
    assert "73301-0215" not in (ret.mailing_address or "")  # the state chart for where the filer lives now
    # A switch without the residency answer is refused: never assumed from a visa label.
    with pytest.raises(ValueError, match="REFUSED"):
        amend_1040nr(YEAR, _NR_OWED, _F1040_REFUND, payments={"paid_with_original": 1_565})


def test_amend_1040nr_refuses_a_dual_status_return():
    with pytest.raises(ValueError, match="REFUSED"):
        amend_1040nr(YEAR, {**_NR_OWED, "dual_status": True}, _NR_MORE_WITHHOLDING,
                     payments={"paid_with_original": 1_565})
