"""facts_from_workspace: what a saved return says, what is missing, what is unknown and what is outside. Invented data."""
import json
from datetime import date, timedelta

import pytest

from taxfill_core import calc
from taxfill_core.compute import engine, residence
from taxfill_core.compute.facts import allowed_statuses
from taxfill_core.compute_return import Residency, all_questions, compute_return, facts_from_workspace, scopes
from taxfill_core.entered_documents import create_document
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace

TODAY = date(2026, 12, 22)
TOLD = {"kind": "user_stated"}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    monkeypatch.setattr(calc, "_load_federal", lambda *a, **k: engine.law(2025))


@pytest.fixture
def only_resident_w2(monkeypatch):
    """What this one scope refuses. A wider scope may compute the same facts."""
    all_questions()
    monkeypatch.setattr(engine, "scopes", lambda: tuple(s for s in scopes() if s.id == "resident_w2"))

def a(value):
    return {"value": value, "provenance": TOLD}


def plain():
    """A single citizen, every question answered."""
    profile = {
        "identity": {"dob": a("1995-03-01"), "us_person": a(True)},
        "household": {"marital_status": a("unmarried"), "hoh_qualifying_person": a(False)},
        "income_documents": [
            {"kind": "1095-A", "status": "not_applicable", "provenance": TOLD},
            {"kind": "foreign account statement", "status": "not_applicable", "provenance": TOLD}],
        "deductions_and_payments": {"2025": {k: a("none") for k in (
            "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied")}},
    }
    interview = {"us_status": {"taxpayer": "citizen"}, "no_dependents": True, "return_answers": {
        "taxpayer.blind": False, "taxpayer.claimed_as_dependent": False, "taxpayer.other_items": []}}
    return profile, interview


def alien(profile, interview, periods, trips=(), entry=None, **extra):
    """A person on a visa: ``periods`` are (status, sub_status, start, end)."""
    profile["identity"] |= {"us_person": a(False), "citizenship_country": a("Brazil")}
    profile["immigration"] = {
        "first_us_entry": a(entry or periods[0][2]),
        "visa_timeline": [{"status": s, "sub_status": sub, "start": b, "end": e, "provenance": TOLD} for s, sub, b, e in periods]}
    interview["us_status"] = {"taxpayer": "neither"}
    interview["presence"] = {"taxpayer": {
        "trips": [{"left": x, "returned": y} for x, y in trips], "no_trips": not trips, "day_counts": {}, **extra}}


@pytest.fixture
def save(tmp_path):
    def run(profile, interview, *w2s, year=2025, today=TODAY):
        ws = Workspace.open(tmp_path, year)
        ws.save_answers(profile=profile, interview=interview, expected_revision=None)
        for boxes in w2s:
            create_document(ws, kind="W-2", payer="Example Systems", boxes=boxes)
        return facts_from_workspace(ws, today=today)
    return run


W2 = {"1": "68000", "2": "6800"}


def said(result):
    assert result.facts is None and result.problems
    return [(p.kind, p.code, p.params) for p in result.problems]


def open_questions(result):
    return {p.params["question"] for p in result.problems if p.code == "question_open"}


def test_a_whole_return_from_a_workspace(save):
    result = save(*plain(), W2)
    assert result.problems == [] and result.scope_id == "resident_w2"
    assert (result.facts.filing_status, result.facts.form, result.facts.residency.citizen) == ("single", "1040", True)
    assert compute_return(result.facts).outcome.amount == 385  # worked in test_compute_return.py


def test_an_empty_workspace_asks_and_never_assumes(save):
    result = save({}, {})
    assert {p.kind for p in result.problems} == {"missing"}
    assert {"us_status", "marital_status"} <= open_questions(result)
    assert "dependents" not in open_questions(result)  # the questionnaire has the list once the marital status is known


def test_the_list_of_dependents_is_open_once_the_marital_status_is_known(save):
    profile, interview = plain()
    del interview["no_dependents"]
    assert "dependents" in open_questions(save(profile, interview, W2))


def test_everything_open_is_listed_at_once(save):
    profile, interview = plain()
    del profile["deductions_and_payments"]["2025"]["extension"]
    profile["income_documents"] = profile["income_documents"][:1] + [
        {"kind": "1099-INT", "status": "missing", "provenance": TOLD},
        {"kind": "1099-DIV", "status": "have", "file": "documents/dividends.pdf", "provenance": TOLD}]
    interview["unknown"] = ["taxpayer.foreign_accounts", "taxpayer.birth_date", "taxpayer.first_entry"]
    del profile["identity"]["dob"]
    interview["return_answers"]["taxpayer.other_items"] = ["gambling_or_prizes"]
    found = said(save(profile, interview, W2))
    assert sorted(found, key=str) == sorted([
        ("missing", "document_missing", {"document_kind": "1099-INT", "owner": "taxpayer"}),
        ("missing", "document_not_entered", {"document_kind": "1099-DIV", "owner": "taxpayer"}),
        ("unknown", "question_unknown", {"question": "birth_date", "person": "taxpayer"}),
        ("missing", "question_open", {"question": "extension", "person": "taxpayer"}),
        ("missing", "question_open", {"question": "foreign_account_income", "person": "taxpayer"}),
        ("out_of_scope", "item_not_covered", {"item": "gambling_or_prizes"}),
    ], key=str)  # not among them: the accounts abroad themselves. What they paid is, because tax depends on it.


def test_accounts_abroad_that_nobody_is_sure_of_do_not_stop_the_figures(save):
    profile, interview = plain()
    del profile["income_documents"][1]
    result = save(profile, interview, W2)
    assert open_questions(result) == {"foreign_accounts"}  # never asked yet is something else than "I don't know"
    interview["unknown"] = ["taxpayer.foreign_accounts"]
    assert open_questions(save(profile, interview)) == {"foreign_account_income"}
    interview["return_answers"]["taxpayer.foreign_account_income"] = False
    result = save(profile, interview)
    assert result.problems == [] and result.offered == ["taxpayer.foreign_accounts", "taxpayer.main_home_in_us"]
    done = compute_return(result.facts)
    assert done.outcome.amount == 385  # as in test_a_whole_return_from_a_workspace
    assert [(n.code, n.params) for n in done.notes] == [
        ("fbar_not_decided", {"questions": ["taxpayer.foreign_accounts"]}),
        ("main_home_not_answered", {"questions": ["taxpayer.main_home_in_us"]})]


def test_answers_that_change_the_return_are_noticed(save, tmp_path):
    profile, interview = plain()
    profile["income_documents"][0]["status"] = "missing"  # yes, there was Marketplace coverage
    profile["retirement_contributions"] = {"2025": {"traditional_ira": a(3000), "roth_ira": a(0)}}
    profile["deductions_and_payments"]["2025"] |= {"hsa_coverage": a("family, all year"), "ira_basis": a("none")}
    assert {(p["question"]) for _, code, p in said(save(profile, interview, W2)) if code == "answer_not_covered"} == {
        "marketplace_insurance", "traditional_ira", "hsa_coverage"}


def test_an_unknown_in_words_is_unknown(save):
    profile, interview = plain()
    profile["deductions_and_payments"]["2025"]["estimated_payments"] = a("unknown")
    assert said(save(profile, interview, W2)) == [
        ("unknown", "question_unknown", {"question": "estimated_payments", "person": "taxpayer"})]


def test_a_stored_answer_that_cannot_be_read(save):
    profile, interview = plain()
    interview["return_answers"] |= {"taxpayer.blind": "maybe", "taxpayer.never_heard_of": 1}
    codes = [(c, p.get("question")) for _, c, p in said(save(profile, interview, W2))]
    assert codes == [("answer_not_readable", "blind"), ("answer_not_readable", "never_heard_of"), ("question_open", "blind")]


def test_a_document_nobody_planned_for(save, tmp_path, only_resident_w2):
    save(*plain(), W2)
    ws = Workspace.open(tmp_path, 2025)
    added = create_document(ws, kind="1099-INT", payer="Example Bank", boxes={"1": "3.10"})
    assert said(facts_from_workspace(ws, today=TODAY)) == [
        ("out_of_scope", "document_kind_not_covered", {"document_id": added.id, "document_kind": "1099-INT"})]


def test_a_form_that_cannot_be_typed_in_is_outside_not_missing(save):
    profile, interview = plain()
    rows = profile["income_documents"]
    rows += [{"kind": "1099-LTC", "status": "have", "provenance": TOLD}, {"kind": "1098", "status": "missing", "provenance": TOLD}]
    assert [f for f in said(save(profile, interview, W2)) if f[0] == "out_of_scope"] == [
        ("out_of_scope", "document_kind_not_covered", {"document_kind": k, "owner": "taxpayer"}) for k in ("1099-LTC", "1098")]
    rows[-2:] = [{"kind": "W-2 from the library", "status": "missing", "provenance": TOLD}]
    assert "document_kind_not_covered" not in {c for _, c, _ in said(save(profile, interview))}


def test_a_damaged_document_is_never_left_out(save, tmp_path):
    save(*plain(), W2)
    ws = Workspace.open(tmp_path, 2025)
    path = next((tmp_path / "2025" / "documents" / "entered").glob("*.json"))
    path.write_text("{")
    assert said(facts_from_workspace(ws, today=TODAY)) == [("missing", "document_damaged", {"id": path.stem})]


def test_more_jobs_than_forms(save):
    profile, interview = plain()
    profile["employment"] = {"2025": [{"employer": n, "provenance": TOLD} for n in ("Example Systems", "Other Co")]}
    assert [c for _, c, _ in said(save(profile, interview, W2))] == ["document_missing"]


def test_the_year(save):
    assert said(save(*plain(), W2, today=date(2025, 12, 31))) == [("out_of_scope", "year_not_over", {"year": 2025})]
    assert said(save(*plain(), year=2024)) == [("out_of_scope", "year_not_covered", {"year": 2024})]


# ── the forms from 2026 on ask about the day the return is filed ─────────────
WORK, BENEFIT = "taxpayer.citizen_or_work_authorized", "taxpayer.citizen_or_qualified_alien"


def plain_2026():
    profile, interview = plain()
    profile["deductions_and_payments"] = {"2026": profile["deductions_and_payments"]["2025"]}
    return profile, interview


def on_the_filing_day(save, profile, interview, today=date(2027, 2, 1)):
    given = save(profile, interview, W2, year=2026, today=today)
    assert given.problems == []
    return given.facts.answers.get(WORK), given.facts.answers.get(BENEFIT), WORK in given.offered


def test_an_extension_is_a_question_once_the_year_is_over(save):
    profile, interview = plain_2026()
    del profile["deductions_and_payments"]["2026"]["extension"]
    asked = [{p.params.get("question") for p in save(profile, interview, W2, year=2026, today=day).problems if p.code == "question_open"}
             for day in (date(2026, 12, 31), date(2027, 1, 1))]
    assert "extension" not in asked[0] and "extension" in asked[1]


def test_a_citizen_is_asked_neither(save):
    assert on_the_filing_day(save, *plain_2026()) == (True, True, False)
    # 2025 has no such questions, and nothing is settled there that no form asks.
    given = save(*plain(), W2)
    assert not {WORK, BENEFIT} & set(given.facts.answers) and WORK not in given.offered


@pytest.mark.parametrize("unknown", [[], [BENEFIT, WORK]])  # "I don't know" stands only where the record is silent
def test_a_visa_settles_who_is_paid_the_credit_and_not_who_may_work(save, unknown):
    profile, interview = plain_2026()
    alien(profile, interview, [("H-1B", None, "2020-01-10", None)])
    interview["unknown"] = unknown
    assert on_the_filing_day(save, profile, interview) == (None, False, True)


def test_a_green_card_counts_from_its_first_day(save):
    profile, interview = plain_2026()
    alien(profile, interview, [("H-1B", None, "2020-01-10", None)])
    profile["identity"] |= {"us_person": a(True), "lpr_start": a("2026-06-01")}
    interview["us_status"] = {"taxpayer": "green_card"}
    assert on_the_filing_day(save, profile, interview) == (True, True, False)


ROW = {"name": "K", "relationship": "child", "dob": "2015-05-05", "has_ssn": True, "provenance": TOLD,
       "is_us_citizen_national_or_resident": True, "only_resident_of_canada_or_mexico": False}


# ── filing status ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("household,status,open_", [
    ({"marital_status": a("unmarried")}, "single", None),  # nobody on the list: nothing to ask
    # The questionnaire's yes from before 2026-12-25 was to a part of the test. With nobody on the list it opens nothing.
    ({"marital_status": a("unmarried"), "hoh_qualifying_person": a(True)}, "single", None),
    ({"marital_status": a("unmarried"), "hoh_qualifying_person": a(True), "filing_status": a("single")}, "single", None),
    ({"marital_status": a("married")}, None, "filing_status"),
    ({"marital_status": a("married"), "filing_status": a("married_filing_separately")}, "married_filing_separately", None),
    ({"marital_status": a("widowed")}, None, "spouse_death_year"),
    ({"marital_status": a("widowed"), "spouse_death_year": a(2025)}, None, "filing_status"),  # married for the whole year
    ({"marital_status": a("widowed"), "spouse_death_year": a(2026)}, None, "filing_status"),  # i1040 (2025), p. 12
    ({"marital_status": a("widowed"), "spouse_death_year": a(2023)}, "single", None),
    ({"marital_status": a("widowed"), "spouse_death_year": a(2023), "maintained_home_for_dependent_child": a(True)},
     "single", None),
    ({"marital_status": a("widowed"), "spouse_death_year": a(2022)}, "single", None),  # the two years are over
    ({"marital_status": a("unmarried"), "hoh_qualifying_person": a(False), "filing_status": a("married_filing_jointly")},
     None, None),
])
def test_filing_status(save, household, status, open_, only_resident_w2):
    profile, interview = plain()
    profile["household"] = household
    result = save(profile, interview, W2)
    if status == "single":
        assert result.facts.filing_status == "single"
    elif status:
        assert {"filing_status": status} in [p.params for p in result.problems if p.code == "filing_status_not_covered"]
    elif open_:
        assert open_questions(result) == {open_}
    else:
        assert [p.code for p in result.problems] == ["facts_contradict"]


@pytest.mark.parametrize("household, joint, resident, abroad", [
    # Pub. 519 (2025) p. 37: "You cannot file as head of household if you are a nonresident alien at any time during the tax year."
    ({"marital_status": a("unmarried")}, None, ("single",), ("single",)),
    ({"marital_status": a("unmarried"), "hoh_qualifying_person": a(True)}, None, ("head_of_household",), ("single",)),
    ({"marital_status": a("married")}, "not_open", ("married_filing_separately",), ("married_filing_separately",)),
    ({"marital_status": a("married"), "dependents": [ROW]}, "needs_choice",
     ("married_filing_jointly", "married_filing_separately", "head_of_household"),
     ("married_filing_jointly", "married_filing_separately")),
    # Form 1040-NR has a box for a qualifying surviving spouse.
    ({"marital_status": a("widowed"), "spouse_death_year": a(2023), "maintained_home_for_dependent_child": a(True)}, None,
     ("qualifying_surviving_spouse",), ("qualifying_surviving_spouse",)),
    ({"marital_status": a("widowed"), "spouse_death_year": a(2021)}, None, ("single",), ("single",)),
])
def test_nobody_who_was_a_nonresident_is_head_of_household(household, joint, resident, abroad):
    profile = Profile.model_validate({**plain()[0], "household": household})
    assert allowed_statuses(profile, 2025, joint) == resident and allowed_statuses(profile, 2025, joint, True) == abroad


@pytest.mark.parametrize("relationship,status", [
    ("child", "qualifying_surviving_spouse"), ("stepchild", "qualifying_surviving_spouse"), ("Daughter", "qualifying_surviving_spouse"),
    ("foster_child", "head_of_household"), ("grandchild", "head_of_household"),
])
def test_a_yes_about_the_home_of_a_foster_child_makes_no_surviving_spouse(relationship, status):
    # "A child or stepchild (not a foster child)": Pub. 501 (2025), p. 11; IRC 2(a)(1)(B)(i). Another program wrote this profile.
    profile = Profile.model_validate({**plain()[0], "household": {
        "marital_status": a("widowed"), "spouse_death_year": a(2024), "maintained_home_for_dependent_child": a(True),
        "dependents": [{**ROW, "relationship": relationship, "dob": "2016-05-05"}]}})
    said = {"dependent_1.lived_with_you": True, "dependent_1.placed_by_agency": True, "dependent_1.can_be_claimed": True,
            "taxpayer.paid_home_cost": True}
    assert allowed_statuses(profile, 2025, answers=said) == (status,)


def test_a_nonresidents_status_needs_no_answer_about_a_home(save):
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2022-08-15", None)], entry="2022-08-15")
    for household in ({"marital_status": a("unmarried")}, {
            "marital_status": a("unmarried"), "hoh_qualifying_person": a(True), "filing_status": a("head_of_household")}):
        profile["household"] = household
        result = save(profile, interview, W2)
        assert not {"paid_home_cost", "filing_status"} & open_questions(result)
        assert "facts_contradict" not in {p.code for p in result.problems}


# ── a couple, when one of them is no resident of the U.S. ────────────────────
STUDENT, WORKER = ("F-1", "student", "2022-08-15", None), ("H-1B", "employment", "2022-10-01", None)
FAMILY = ("F-2", "dependent", "2022-08-15", None)


def couple(mine, theirs, before=None, **household):
    """``mine`` and ``theirs``: a visa period, "citizen", or for the spouse "never here". ``before``: earlier returns."""
    profile, interview = plain()
    if mine != "citizen":
        alien(profile, interview, [mine], entry=mine[2])
    spouse = {"us_person": a(theirs == "citizen")}
    if isinstance(theirs, tuple):
        status, sub, start, end = theirs
        spouse |= {"immigration": {"first_us_entry": a(start), "visa_timeline": [
            {"status": status, "sub_status": sub, "start": start, "end": end, "provenance": TOLD}]},
            "residency_facts": {"days_in_us": {"2022": a(139), "2023": a(365), "2024": a(366), "2025": a(365)}}}
    elif theirs == "never here":
        interview["ever_in_us"] = {"spouse": False}
    profile["household"] = {"marital_status": a("married"), "spouse": spouse, **household}
    if before:
        profile["prior_filings"] = {"return_forms": {y: a(form) for y, form in before.items()}}
    return profile, interview


@pytest.mark.parametrize("mine, theirs, terms", [
    ("citizen", "citizen", "open"), (WORKER, WORKER, "open"),
    (WORKER, "never here", "needs_choice"), (STUDENT, "citizen", "needs_choice"),
    (STUDENT, FAMILY, "not_open"), (STUDENT, "never here", "not_open"),
])
def test_on_what_terms_a_couple_can_file_jointly(save, mine, theirs, terms):
    # IRC 6013(a)(1), (g) and (h); Pub. 519 (2025) ch. 1: one of them has to be a citizen or resident at the end of the year.
    profile, interview = couple(mine, theirs)
    model = Profile.model_validate(profile)
    own, problems, _ = residence.settle(model, interview, 2025, TODAY)
    assert problems == []
    assert residence.joint_return(own, residence.spouse_residency(model, interview, 2025), None) == terms
    # What is not open is not offered. Where one status is left the return has it, and says why it is not the joint one.
    profile["household"]["filing_status"] = a("married_filing_jointly")
    result = save(profile, interview, W2)
    assert not any(p.code == "facts_contradict" for p in result.problems)
    if terms == "not_open":
        assert result.statuses == ["married_filing_separately"] and result.facts.filing_status == "married_filing_separately"
        assert [n.params for n in result.facts.notes if n.code == "joint_return_not_open"] == [{"reasons": ["nobody_a_resident"]}]
    elif terms == "needs_choice":
        assert {("joint_choice", "taxpayer"), ("joint_choice", "spouse")} <= {
            (p.params.get("question"), p.params.get("person")) for p in result.problems}


@pytest.mark.parametrize("theirs, status, before, known", [
    ("never here", "married_filing_separately", None, False),
    (WORKER, "married_filing_separately", None, True), ("citizen", "married_filing_separately", None, True),
    ("never here", "married_filing_separately", {"2024": "1040_with_6013_election"}, True),     # still treated as a resident
])
def test_a_separate_return_knows_of_a_spouse_who_was_no_resident(save, theirs, status, before, known):
    profile, interview = couple("citizen", theirs, before)
    if theirs == "citizen":
        interview["us_status"]["spouse"] = "citizen"
    profile["household"]["filing_status"] = a(status)
    interview["return_answers"] |= {"taxpayer.spouse_itemizes": False, "taxpayer.community_property_state": False,
                                    "taxpayer.spouse_no_income_not_filing": False, "taxpayer.treaty_residence_abroad": False,
                                    **{f"{p}.{q}": said for p in ("taxpayer", "spouse") for q, said in (
                                        ("foreign_pay", 0), ("other_foreign_income", False))}}
    result = save(profile, interview, W2)
    if before:  # another program recorded the choice; whether it still holds is for the couple to say
        assert [p.params["question"] for p in result.problems] == ["earlier_joint_choice"]
        interview["return_answers"]["taxpayer.earlier_joint_choice"] = "g_in_force"
        result = save(profile, interview)
    assert result.problems == [] and result.facts.answers.get("spouse.resident_all_year") is known


def test_the_first_year_choice_can_open_a_joint_return():
    # It makes the end of the year a resident's, and IRC 6013(h) asks for that.
    result = {"first_year_choice": {"available": True}}
    own = Residency(status="nonresident", result=result)
    assert residence.joint_return(own, "nonresident", None) == residence.joint_return(own, "nonresident", "make") == "needs_choice"
    assert residence.joint_return(own, "nonresident", "do_not_make") == "not_open"
    assert residence.joint_return(None, None, None) is residence.joint_return(Residency(status="resident"), None, None) is None


CHOICE = "1040_with_6013_election"


@pytest.mark.parametrize("mine, theirs, before, goes_on", [
    # i1040 (2025), p. 13: "This choice remains in effect in subsequent years until terminated."
    (STUDENT, "citizen", {"2024": CHOICE}, True), (WORKER, "never here", {"2024": CHOICE}, True),
    (WORKER, "never here", {"2023": CHOICE, "2024": "1040"}, True),                 # Form 1040 is what it leads to
    (WORKER, "never here", {"2023": CHOICE, "2024": "dual_status"}, False),         # a return that shows it had ended
    (STUDENT, "citizen", {"2023": CHOICE, "2024": "1040-NR"}, False),
    (WORKER, "never here", {"2024": "1040"}, False), (STUDENT, "citizen", None, False),
    (WORKER, WORKER, {"2024": CHOICE}, False),                                      # two residents: nothing hangs on it
    (STUDENT, FAMILY, {"2024": CHOICE}, False),     # Pub. 519 ch. 1: suspended while neither is a citizen or resident
])
def test_the_choice_to_be_treated_as_residents_goes_on(mine, theirs, before, goes_on):
    profile, interview = couple(mine, theirs, before)
    model = Profile.model_validate(profile)
    own, problems, _ = residence.settle(model, interview, 2025, TODAY)
    assert residence.choice_continues(model, interview, 2025, own) is goes_on
    # The person's own residency stays known: it decides about Social Security and Medicare tax (IRC 3121(b)(19)).
    assert own.status == ("nonresident" if mine == STUDENT else "resident")
    assert problems == []


def test_a_recorded_choice_is_asked_about_and_never_taken_for_granted(save):
    def asked(before):
        return "earlier_joint_choice" in {p.params.get("question") for p in save(*couple(STUDENT, "citizen", before), W2).problems}
    assert asked({"2024": CHOICE}) and not asked(None)


def test_the_day_the_next_years_test_was_met():
    # H-1B from August 1, 2025: 153 days, a third of them 51. 183 - 51 = 132 days of 2026, met on May 12, 2026.
    profile, interview = plain()
    alien(profile, interview, [("H-1B", "employment", "2025-08-01", None)], entry="2025-08-01")
    own = residence.settle(Profile.model_validate(profile), interview, 2025, TODAY)[0]
    assert (own.status, own.next_year_test_met_on) == ("nonresident", date(2026, 5, 12))
    # Ten days away in March put it off by ten days: March 2 and 11 are days of travel, so March 3 to 12 are missing.
    interview["presence"]["taxpayer"] |= {"trips": [{"left": "2026-03-02", "returned": "2026-03-13"}], "no_trips": False}
    own = residence.settle(Profile.model_validate(profile), interview, 2025, TODAY)[0]
    assert own.next_year_test_met_on == date(2026, 5, 22)
    # Asked before the test is met, the choice is not open yet.
    assert residence.settle(Profile.model_validate(profile), interview, 2025, date(2026, 4, 1))[0].next_year_test_met_on is None


@pytest.mark.parametrize("first, then, day, found", [
    ("student", "student", "2025-06-01", False), ("student", None, "2025-06-01", False),
    ("student", "opt", "2025-06-01", True), ("student", "stem_opt", "2025-06-01", True), ("student", "cap_gap", "2025-06-01", True),
    ("student", "opt", "2026-06-01", False), ("opt", "student", "2025-01-01", False), ("opt", "student", "2025-01-02", True),
])
def test_practical_training_in_the_year_is_told_from_the_studies(first, then, day, found):
    profile, interview = plain()
    before = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    alien(profile, interview, [("F-1", "student", "2022-08-15", "2023-05-31"), ("F-1", first, "2023-06-01", before),
                               ("F-1", then, day, None)], entry="2022-08-15")
    own, problems, _ = residence.settle(Profile.model_validate(profile), interview, 2025, TODAY)
    assert problems == [] and own.practical_training is found


# ── the home, and the number ─────────────────────────────────────────────────
@pytest.mark.parametrize("footprint,home", [
    ({"lived": [{"state": "CA", "start": "2024-06-01", "provenance": TOLD}]}, True),
    ({"lived": [{"state": "CA", "start": "2025-07-03", "provenance": TOLD}]}, None),   # 182 of 365 days, the rest not said
    ({"lived": [{"state": "CA", "start": "2025-07-02", "provenance": TOLD}]}, True),   # 183
    ({"lived": [{"state": "ABROAD", "start": "2025-01-01", "end": "2025-08-01", "provenance": TOLD},
                {"state": "CA", "start": "2025-08-02", "provenance": TOLD}]}, False),
    ({"lived": [{"state": "PR", "start": "2024-01-01", "provenance": TOLD}]}, False),  # not the 50 states or DC
    ({"no_us_residence": True}, False),
])
def test_the_main_home_comes_from_the_state_periods(save, footprint, home):
    profile, interview = plain()
    profile["state_footprint"] = {"2025": footprint}
    result = save(profile, interview, W2)
    assert result.facts.answers.get("taxpayer.main_home_in_us") is home


def test_an_itin_is_no_number_for_work(save):
    profile, interview = plain()
    profile["identity"]["tax_id"] = a("999-88-0001")
    assert save(profile, interview, W2).facts.answers["taxpayer.ssn_valid_for_work"] is False


# ── residency ────────────────────────────────────────────────────────────────
def counted(result):
    """The days the residency answer rests on."""
    return {str(y): n for y, n in result.facts.residency.result["inputs"]["days_by_year"].items()}


def test_an_f1_student_who_has_become_a_resident(save):
    # First here 2019-08-15 on F-1: 2019 to 2023 are the five exempt years, so 2024 and 2025 count. 365 + 366/3 = 487.
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2019-08-15", "2024-05-31"), ("F-1", "opt", "2024-06-01", None)])
    result = save(profile, interview, W2)
    assert result.facts.residency.status == "resident" and result.facts.residency.statuses_in_year == ["F-1"]
    assert [n.code for n in compute_return(result.facts).notes] == ["main_home_not_answered", "treaty_not_checked"]


def test_an_f1_student_in_the_exempt_years_is_a_nonresident(save):
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2022-08-15", None)])
    # Here on every day of 2025, so no part of the pay can be for work abroad, and nobody is asked.
    result = save(profile, interview, W2)
    assert (result.facts.residency.status, result.facts.form) == ("nonresident", "1040-NR") and result.scope_id == "nonresident_wages"
    interview["return_answers"]["taxpayer.worked_outside_us"] = True  # said all the same: then it stands
    assert "answer_not_covered" in {p.code for p in save(profile, interview).problems}
    del interview["return_answers"]["taxpayer.worked_outside_us"]
    alien(profile, interview, [("F-1", "student", "2022-08-15", None)], trips=[("2025-06-01", "2025-07-10")])
    assert open_questions(save(profile, interview)) == {"worked_outside_us"}


def test_an_october_change_is_a_dual_status_year_or_not_by_the_days(save):
    # 2021 to 2025 are the exempt years, so only Oct 1 to Dec 31, 2025 counts, 92 days: a nonresident all year.
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2021-08-15", "2025-09-30"), ("H-1B", None, "2025-10-01", None)])
    interview["return_answers"]["taxpayer.worked_outside_us"] = False
    result = save(profile, interview, W2)
    assert (result.facts.residency.status, result.scope_id) == ("nonresident", "nonresident_wages")
    # First here on H-1B on March 1, 2025: 306 days, a resident from that day.
    profile, interview = plain()
    alien(profile, interview, [("H-1B", None, "2025-03-01", None)])
    interview["return_answers"] |= {"taxpayer.worked_outside_us": False, "taxpayer.nonresident_period_wages": "0",
                                    "taxpayer.nonresident_period_withholding": "0"}
    result = save(profile, interview)
    assert (result.facts.residency.status, result.scope_id) == ("dual_status", "dual_status_wages")
    assert result.facts.residency.starting_date == date(2025, 3, 1)


def test_the_first_year_choice_is_open_once_the_next_years_days_so_far_meet_its_test(save):
    # 92 days count in 2025 and none in 2024, so 2026 needs 183 - 92/3 = 152 1/3: the 153rd day of 2026, June 2.
    for today, met in ((date(2025, 12, 31), None), (date(2026, 6, 1), None), (date(2026, 6, 2), True), (TODAY, True)):
        profile, interview = plain()
        alien(profile, interview, [("F-1", "student", "2021-08-15", "2025-09-30"), ("H-1B", None, "2025-10-01", None)])
        interview["return_answers"]["taxpayer.worked_outside_us"] = False
        found = residence.settle(Profile.model_validate(profile), interview, 2025, today)[0]
        choice = found.result["first_year_choice"]
        assert (found.status, choice["available"], choice["following_year_spt_met"]) == ("nonresident", bool(met), met), today
    # A total the person typed for 2026 is the count, also when it is too small.
    interview["presence"]["taxpayer"]["day_counts"] = {"2026": 100}
    choice = residence.settle(Profile.model_validate(profile), interview, 2025, TODAY)[0].result["first_year_choice"]
    assert (choice["available"], choice["following_year_spt_met"]) == (False, False)


def test_leaving_before_the_year_ends_is_refused(save):
    profile, interview = plain()
    alien(profile, interview, [("H-1B", None, "2020-01-10", None)], trips=[("2025-10-05", None)])
    assert ("out_of_scope", "left_before_year_end", {"last_day": "2025-10-05"}) in said(save(profile, interview, W2))


def test_a_trip_that_comes_back_is_not_leaving(save):
    # Away over the New Year and back in January: 2026 is a resident year too, so residency did not end.
    profile, interview = plain()
    alien(profile, interview, [("H-1B", None, "2020-01-10", None)], trips=[("2025-12-20", "2026-01-05")])
    assert save(profile, interview, W2).facts.residency.status == "resident"


def test_a_count_from_a_running_year_is_taken_again(save):
    # Saved on March 1, 2025, when the year had 60 days; the trips are the record, so 2025 is whole now.
    profile, interview = plain()
    alien(profile, interview, [("H-1B", None, "2025-01-01", None)], entry="2025-01-01",
          written={"days_in_us": {"2025": a(60)}, "first_day_present": {}})
    profile["residency_facts"] = {"days_in_us": {"2025": a(60), "2024": a(0), "2023": a(0)}}
    interview["presence"]["taxpayer"]["written"]["days_in_us"] |= {"2024": a(0), "2023": a(0)}
    assert counted(save(profile, interview, W2))["2025"] == 365


def test_another_programs_count_stays(save):
    profile, interview = plain()
    alien(profile, interview, [("H-1B", None, "2020-01-10", None)])
    profile["residency_facts"] = {"days_in_us": {"2025": {"value": 300, "provenance": {"kind": "computed"}}}}
    assert counted(save(profile, interview, W2))["2025"] == 300


@pytest.mark.parametrize("change,found", [
    (lambda p, i: p["identity"].pop("us_person"), {"us_status"}),
    (lambda p, i: i["us_status"].update(taxpayer="green_card"), {"green_card_since"}),
    (lambda p, i: (p["identity"].update(us_person=a(False)), i["us_status"].update(taxpayer="neither")), {"visa_periods", "presence"}),
])
def test_what_residency_still_needs(save, change, found):
    profile, interview = plain()
    change(profile, interview)
    assert found <= open_questions(save(profile, interview, W2))


def test_answers_that_contradict_each_other(save):
    profile, interview = plain()
    profile["identity"]["lpr_start"] = a("2025-06-01")  # beside "citizen"
    assert [c for _, c, _ in said(save(profile, interview, W2))] == ["facts_contradict"]


def test_nothing_is_written_and_no_answer_is_repeated(save, tmp_path):
    profile, interview = plain()
    interview["return_answers"]["taxpayer.other_items"] = ["PRIVATE-WORDS"]
    profile["deductions_and_payments"]["2025"]["extension"] = a("PRIVATE-WORDS")
    result = save(profile, interview, W2)
    ws = Workspace.open(tmp_path, 2025)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert facts_from_workspace(ws, today=TODAY) == result
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert "PRIVATE" not in json.dumps(result.model_dump(mode="json"))


@pytest.mark.parametrize(("words", "sold"), [("none", False), ("RSUs sold in May", True)])
def test_employer_stock_told_in_words_answers_the_question(save, words, sold):
    # Another program keeps it in words: which sales, or "none".
    profile, interview = plain()
    profile["deductions_and_payments"]["2025"]["employer_stock_sales"] = a(words)
    result = save(profile, interview, W2)
    assert result.problems == [] and result.facts.answers["taxpayer.sold_employer_stock"] is sold
