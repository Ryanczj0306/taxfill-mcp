"""calc op first_year_choice (P-045, FY1): Pub. 519 (2025) pp. 10-11, TY2025. Every fact is synthetic.

The Texas F-1 OPT -> H-1B (cap-gap to October 1) case qualifies from October 1; the STEM OPT control (F-1 all year,
inside the 5-year student limit) does not; a visa label alone never decides anything. Pub. 519's own Examples 1 and 2
(Juan DaSilva) are regression tests, and the 75% boundary is tested at 40 / 39 counted days of a 60-day window.
"""

from __future__ import annotations

import pytest

from taxfill_core.first_year_choice import first_year_choice

F1_THEN_H1B = [{"status": "F-1", "start": "2021-08-10", "end": "2025-09-30"},
               {"status": "H-1B", "start": "2025-10-01", "end": None}]
STEM_OPT = [{"status": "F-1", "start": "2021-08-10", "end": "2024-05-31"},
            {"status": "F-1 STEM OPT", "start": "2024-06-01", "end": None}]
DAYS = {2021: 144, 2022: 365, 2023: 365, 2024: 366, 2025: 365}
ALL_YEAR = [{"arrive": "2025-01-01", "depart": None}]
FACTS = {"prior_year_resident": False, "prior_year_choice": False}


def _h1b(start: str) -> list[dict]:
    return [{"status": "H-1B", "start": start, "end": None}]


def test_texas_f1_opt_to_h1b_october_1_qualifies_from_october_1_and_is_not_elected_silently():
    r = first_year_choice(2025, F1_THEN_H1B, DAYS, presence=ALL_YEAR, following_year_days=365, **FACTS)
    assert r.status == "available" and r.eligible
    assert r.elected is False and r.statement_is_final is False          # never elected without elect=true
    assert r.residency_starting_date == "2025-10-01"
    q = r.qualifying_period
    assert (q.window_days, q.presence_days, q.required_days) == (92, 92, 69)   # Oct 1 - Dec 31; F-1 days not counted
    # Without the choice the year is a nonresident's (the H-1B label alone makes no one a resident).
    assert r.without_the_choice["classification"] == "nonresident"
    assert r.without_the_choice["return_form"] == "1040-NR"
    assert r.statement_draft.startswith("DRAFT — NOT AN ELECTION")
    assert "2025-10-01 through 2025-10-31" in r.statement_draft
    assert "during 2026: 365" in r.statement_draft and "[YOUR NAME]" in r.statement_draft
    assert "Pass elect=true only after the user decides" in r.next_step
    elected = first_year_choice(2025, F1_THEN_H1B, DAYS, presence=ALL_YEAR, following_year_days=365, elect=True,
                                **FACTS)
    assert elected.elected and elected.statement_is_final
    assert "dual_status_return" in elected.next_step and "first_year_choice" in elected.next_step


def test_stem_opt_control_has_no_counted_days_and_the_choice_is_not_available():
    r = first_year_choice(2025, STEM_OPT, DAYS, presence=ALL_YEAR, following_year_days=365, **FACTS)
    assert r.status == "not_available" and r.residency_starting_date is None
    assert any("no run of 31 counted days" in c.detail for c in r.conditions if c.id == "31_days_in_a_row")
    assert "365 day(s) present as an exempt individual are not counted" in r.conditions[4].detail
    assert r.without_the_choice["return_form"] == "1040-NR"
    refused = first_year_choice(2025, STEM_OPT, DAYS, presence=ALL_YEAR, following_year_days=365, elect=True, **FACTS)
    assert refused.elected is False and "nothing was elected" in refused.election_refused_reason


def test_a_visa_label_without_dates_is_missing_facts_not_residency():
    r = first_year_choice(2025, F1_THEN_H1B, DAYS, following_year_days=365)
    assert r.status == "missing_facts" and r.residency_starting_date is None
    assert {"first_year_choice.presence", "residency.prior_year_resident",
            "first_year_choice.prior_year_choice"} <= set(r.missing_facts)
    assert "[NOT DETERMINED]" in r.statement_draft


def test_pending_next_year_test_projects_the_earliest_date_and_the_extension():
    r = first_year_choice(2025, F1_THEN_H1B, DAYS, presence=ALL_YEAR, as_of="2026-03-01", **FACTS)
    assert r.status == "pending_next_year_spt" and r.missing_facts == ["residency.days_in_us.2026"]
    # 2026 days + 92/3 >= 183 -> 153 days -> June 2, 2026 if present from January 1 (a projection).
    assert (r.next_year_spt.days_needed, r.next_year_spt.projected_earliest_date) == (153, "2026-06-02")
    assert any("file Form 4868 by 2026-04-15" in t for t in r.timing)
    # The 2025 form at its permanent address: the IRS "about" page offers the 2026 form since 2026-12-23.
    assert [c.url for c in r.citations if "Form 4868 (2025)" in c.source] == [
        "https://www.irs.gov/pub/irs-prior/f4868--2025.pdf"]
    assert any("You cannot file Form 1040 or 1040-SR or the statement until" in t for t in r.timing)
    assert first_year_choice(2025, F1_THEN_H1B, DAYS, presence=ALL_YEAR, elect=True, **FACTS).elected is False


def test_a_late_arrival_projects_past_october_15_and_warns():
    r = first_year_choice(2025, _h1b("2025-11-01"), {2025: 61}, presence=[{"arrive": "2025-11-01", "depart": None}],
                          **FACTS)
    assert r.status == "pending_next_year_spt"
    assert r.next_year_spt.days_needed == 163 and r.next_year_spt.projected_earliest_date == "2026-06-12"
    late = first_year_choice(2025, _h1b("2025-12-01"), {2025: 31}, presence=[{"arrive": "2025-12-01", "depart": None}],
                             **FACTS)
    assert late.next_year_spt.projected_earliest_date == "2026-06-22"
    assert not any("TIMING RISK" in t for t in late.timing)


def test_next_year_test_not_met_makes_it_not_available():
    r = first_year_choice(2025, F1_THEN_H1B, DAYS, presence=ALL_YEAR, following_year_days=100, **FACTS)
    assert r.status == "not_available" and r.next_year_spt.status == "not_met"


def test_pub_519_example_1_juan_qualifies_from_november_1():
    stays = [{"arrive": "2025-11-01", "depart": "2025-12-01"}, {"arrive": "2025-12-17", "depart": None}]
    r = first_year_choice(2025, _h1b("2025-11-01"), {2025: 46}, presence=stays, following_year_days=365, **FACTS)
    assert r.status == "available" and r.residency_starting_date == "2025-11-01"
    q = r.qualifying_period
    assert (q.window_days, q.presence_days, q.absence_days_treated_as_presence) == (61, 46, [])  # 46/61 = 75.4%


def test_pub_519_example_2_five_absence_days_count_as_presence_and_a_sixth_fails():
    stays = [{"arrive": "2025-11-01", "depart": "2025-12-01"}, {"arrive": "2025-12-17", "depart": "2025-12-23"},
             {"arrive": "2025-12-26", "depart": "2025-12-28"}]       # absent Dec 24, 25, 29, 30, 31 too
    r = first_year_choice(2025, _h1b("2025-11-01"), {2025: 41}, presence=stays, following_year_days=365, **FACTS)
    assert r.status == "available" and r.residency_starting_date == "2025-11-01"
    assert len(r.qualifying_period.absence_days_treated_as_presence) == 5
    assert "treating as days of presence: 2025-12-02" in r.statement_draft
    stays[1] = {"arrive": "2025-12-17", "depart": "2025-12-22"}       # one more absence: 40 + 5 < 46
    r = first_year_choice(2025, _h1b("2025-11-01"), {2025: 40}, presence=stays, following_year_days=365, **FACTS)
    assert r.status == "not_available" and r.residency_starting_date is None


@pytest.mark.parametrize(("last_arrival", "days", "ok"), [("2025-12-23", 40, True), ("2025-12-24", 39, False)])
def test_the_75_percent_boundary(last_arrival, days, ok):
    # Window Nov 2 - Dec 31 = 60 days; "at least 75%" = 45; 5 absence days may count -> 40 counted days is enough.
    stays = [{"arrive": "2025-11-02", "depart": "2025-12-02"}, {"arrive": last_arrival, "depart": None}]
    r = first_year_choice(2025, _h1b("2025-11-02"), {2025: days}, presence=stays, following_year_days=365, **FACTS)
    assert (r.status == "available") is ok
    if ok:
        assert r.qualifying_period.required_days == 45 and r.qualifying_period.window_days == 60


def test_a_later_31_day_period_qualifies_when_the_first_fails_75_percent():
    stays = [{"arrive": "2025-03-01", "depart": "2025-04-05"}, {"arrive": "2025-10-01", "depart": None}]
    r = first_year_choice(2025, _h1b("2025-03-01"), {2025: 36 + 92}, presence=stays, following_year_days=365,
                          **FACTS)
    assert r.residency_starting_date == "2025-10-01"
    assert r.earlier_31_day_periods_failing_75_percent == ["2025-03-01"]


def test_prior_year_bars_and_records_are_checked():
    for kwargs, cid in (({"prior_year_resident": True, "prior_year_choice": False}, "prior_year_nonresident"),
                        ({"prior_year_resident": False, "prior_year_choice": True}, "no_prior_choice")):
        r = first_year_choice(2025, F1_THEN_H1B, DAYS, presence=ALL_YEAR, following_year_days=365, **kwargs)
        assert r.status == "not_available" and next(c for c in r.conditions if c.id == cid).met is False


def test_spt_met_in_the_year_is_not_a_first_year_choice_year():
    r = first_year_choice(2025, _h1b("2025-06-01"), {2025: 214}, presence=[{"arrive": "2025-06-01", "depart": None}],
                          following_year_days=365, **FACTS)
    assert r.status == "not_available" and r.without_the_choice["classification"] == "dual_status_candidate"


def test_refusals():
    with pytest.raises(ValueError, match="TY2025 only"):
        first_year_choice(2024, F1_THEN_H1B, DAYS)
    with pytest.raises(ValueError, match="records disagree"):
        first_year_choice(2025, F1_THEN_H1B, {**DAYS, 2025: 300}, presence=ALL_YEAR, **FACTS)
    with pytest.raises(ValueError, match="departs"):
        first_year_choice(2025, F1_THEN_H1B, DAYS, presence=[{"arrive": "2025-05-01", "depart": "2025-04-01"}])


def test_the_next_year_test_is_run_when_the_engine_stops_earlier():
    """Review (P-045): a prior-year resident with 365 days in 2026 is not told the 2026 test is unmet."""
    r = first_year_choice(2025, [{"status": "H-1B", "start": "2025-10-01", "end": None}], {2025: 92},
                          presence=[{"arrive": "2025-10-01", "depart": None}], following_year_days=365,
                          prior_year_resident=True, prior_year_choice=False, first_us_entry="2025-10-01")
    assert r.status == "not_available" and r.next_year_spt.status == "met"
    assert not any("not met on 365" in reason for reason in r.not_available_reasons)
