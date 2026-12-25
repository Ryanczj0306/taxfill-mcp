"""The questionnaire itself: every engine question accounted for, answers saved without touching anyone else's facts,
refusals that name a place and never a value, and the codes behind the conclusion."""
from __future__ import annotations

import ast
import copy
import json
import os
import random
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from web_client import WRITE, Answers, client_for, code

from taxfill_core import intake
from taxfill_core.residency_profile import classify_person, prior_year_form, prior_year_resident
from taxfill_core.schemas.profile import Profile
from taxfill_web import questions
from taxfill_web.conclusion import OTHER_CODES, REASON_CODES, conclude
from taxfill_web.questions import LATER, QUESTIONS, SHOWN_ELSEWHERE, Extra, Facts, engine_id

TODAY = date(2026, 12, 21)
SAID = {"kind": "user_stated"}


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def client(root):
    return client_for(root, today=lambda: TODAY)


def stored(root, year=2025):
    return json.loads((root / str(year) / "profile.json").read_text(encoding="utf-8"))


def kept(root, year=2025):
    return json.loads((root / str(year) / "interview.json").read_text(encoding="utf-8"))


def write(root, profile, year=2025):
    """What another program saved."""
    (root / str(year) / "profile.json").write_text(json.dumps(profile), encoding="utf-8")


# ── every engine question has a place ────────────────────────────────────────
def intake_ids() -> set[str]:
    """Every id intake.py can ask: the first argument of its ``_q`` calls, rows written ``[]``, and the fields its one
    local helper ``ask`` puts under deductions_and_payments. An id written in a new way fails here, not silently."""
    found = set()
    for node in ast.walk(ast.parse(Path(intake.__file__).read_text(encoding="utf-8"))):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("_q", "ask")):
            continue
        arg = node.args[0]
        if isinstance(arg, ast.JoinedStr):
            text = "".join(p.value if isinstance(p, ast.Constant) else "*" for p in arg.values).replace("[*]", "[]")
            if text == "*.*":
                continue  # the helper's own f"{_DP}.{field}"
        elif isinstance(arg, ast.IfExp):
            found |= {arg.body.value, arg.orelse.value}
            continue
        elif isinstance(arg, ast.Name):
            text = getattr(intake, arg.id, f"*{arg.id}")  # a module constant
        else:
            text = arg.value
        assert "*" not in text, f"an id the walk cannot read: {text}"
        found.add(f"deductions_and_payments.{text}" if node.func.id == "ask" else text)
    return found


def test_every_engine_question_is_asked_shown_or_put_off_with_a_reason():
    asked = {i for q in QUESTIONS for i in q.engine}
    known = asked | set(LATER) | set(SHOWN_ELSEWHERE)
    ids = intake_ids()
    assert len(ids) > 45, "the walk no longer finds intake's questions"
    assert not ids - known, "in no question, LATER or SHOWN_ELSEWHERE"
    assert not known - ids, "mapped here, and not asked by intake"
    assert not asked & set(LATER) and all(reason for _, reason in LATER.values())


def test_the_ids_intake_really_asks_are_all_known():
    known = {i for q in QUESTIONS for i in q.engine} | set(LATER) | set(SHOWN_ELSEWHERE)
    rnd = random.Random(1)
    seen = set()
    for year in (2024, 2025, 2026):
        whole = intake.example_profile(year)
        for _ in range(12):
            part = {k: v for k, v in copy.deepcopy(whole).items() if rnd.random() < 0.7}
            for section in part.values():
                if isinstance(section, dict):
                    for key in list(section):
                        if rnd.random() < 0.3:
                            del section[key]
            seen |= {engine_id(q.id) for q in intake.intake_checklist(Profile.model_validate(part), tax_year=year).next_questions}
    assert len(seen) > 20 and seen <= known, seen - known


# ── the shape ────────────────────────────────────────────────────────────────
def test_an_empty_return(client, root):
    page = Answers(client).page
    assert set(page) == {"revision", "year", "steps", "questions", "conclusion", "handled_later"}
    assert [s["id"] for s in page["steps"]] == list(questions.STEPS) and {s["state"] for s in page["steps"]} == {"todo"}
    assert page["conclusion"]["reason_codes"] == ["us_status_missing"]
    assert page["conclusion"]["status"] == page["conclusion"]["return_form"] == "undetermined"
    assert page["conclusion"]["missing"] == [{"question": "us_status", "person": "taxpayer"}]
    assert set(page["handled_later"]) <= {code for code, _ in LATER.values()}
    # Reading writes nothing.
    assert not (root / "2025" / "profile.json").exists() and not (root / "2025" / "interview.json").exists()


def test_unknown_is_an_answer_and_clear_takes_it_back(client, root):
    answers = Answers(client)
    assert answers.question("us_status")["needed"]
    answers.say("us_status", state="unknown")
    q = answers.question("us_status")
    assert (q["state"], q["value"], q["needed"]) == ("unknown", None, False)
    assert answers.conclusion["missing"] == [{"question": "us_status", "person": "taxpayer"}]
    assert stored(root) == {} if (root / "2025" / "profile.json").exists() else True
    answers.say("us_status", state="clear")
    q = answers.question("us_status")
    assert (q["state"], q["needed"]) == ("open", True) and kept(root)["unknown"] == []
    answers.say("us_status", "citizen")
    assert stored(root) == {"identity": {"us_person": {"value": True, "provenance": SAID}}}
    answers.say("us_status", state="clear")
    assert stored(root) == {}


def test_a_hidden_question_keeps_its_answer(client):
    answers = Answers(client)
    answers.say("us_status", "neither")
    periods = [{"status": "H-1B", "activity": None, "start": "2022-10-01", "end": None}]
    answers.say("visa_periods", periods)
    answers.say("first_entry", "2022-10-01")
    answers.say("marital_status", "married")
    answers.say("us_status", "citizen", person="spouse")
    answers.say("marital_status", "unmarried")
    assert answers.question("us_status", "spouse") is None and answers.conclusion["spouse"] is None
    answers.say("marital_status", "married")
    assert answers.question("us_status", "spouse")["value"] == "citizen"


def test_the_deductions_the_documents_raise(client, root):
    answers = Answers(client)
    answers.say("us_status", "citizen")
    assert answers.question("hsa_coverage") is None
    write(root, {**stored(root), "income_documents": [{"kind": "W-2", "status": "have", "provenance": SAID}]})
    answers.read()
    assert answers.question("hsa_coverage")["needed"]
    # Answered or unknown, it stays on the page and is not asked again; the engine reads the words.
    answers.say("hsa_coverage", "none")
    assert stored(root)["deductions_and_payments"]["2025"]["hsa_coverage"]["value"] == "none"
    assert (answers.question("hsa_coverage")["state"], answers.question("hsa_coverage")["needed"]) == ("answered", False)
    answers.say("hsa_coverage", state="unknown")
    assert (answers.question("hsa_coverage")["state"], answers.question("hsa_coverage")["value"]) == ("unknown", None)


def test_yes_and_no_that_live_in_the_document_list(client, root):
    answers = Answers(client)
    for name, kind in (("marketplace_insurance", "1095-A"), ("foreign_accounts", "foreign account statement")):
        assert answers.question(name)["needed"]
        for value, status in ((True, "missing"), (False, "not_applicable")):
            answers.say(name, value)
            assert [d["status"] for d in stored(root)["income_documents"] if d["kind"] == kind] == [status]
            assert (answers.question(name)["value"], answers.question(name)["needed"]) == (value, False)
        answers.say(name, state="clear")
        assert "income_documents" not in stored(root)


def test_state_periods_and_their_flags(client, root):
    answers = Answers(client)
    value = {"lived": [{"state": "CA", "start": "2024-08-01", "end": "2025-05-31"}, {"state": "ABROAD", "start": "2025-06-01", "end": None}],
             "worked": [{"state": "CA", "start": "2025-01-01", "end": "2025-05-31", "remote": True, "employer_state": "NY"}],
             "no_us_home": False, "no_us_work": False}
    answers.say("state_periods", value)
    assert answers.question("state_periods")["value"] == value
    answers.say("state_periods", {"lived": value["lived"], "worked": [], "no_us_work": True})
    assert stored(root)["state_footprint"]["2025"]["no_us_work"] is True
    assert answers.question("state_periods")["value"]["no_us_work"] is True
    r = answers.put("state_periods", {"lived": [{"state": "CA", "start": "2023-01-01", "end": "2024-12-31"}], "worked": []})
    assert r.json()["error"]["params"]["fields"] == ["body.value.lived.0.end"]  # not in the tax year


def test_filed_forms_settle_the_filing_history_only_when_all_are_known(client, root):
    answers = Answers(client)
    answers.say("filed_forms", {"2024": "1040-NR", "2023": "not_filed", "2022": "unknown"})
    assert "filed_years" not in stored(root)["prior_filings"]
    assert answers.question("filed_forms")["value"] == {"2024": "1040-NR", "2023": "not_filed", "2022": "unknown"}
    answers.say("filed_forms", {"2024": "1040-NR", "2023": "not_filed", "2022": "1040-NR"})
    assert stored(root)["prior_filings"]["filed_years"]["value"] == [2022, 2024]
    answers.say("filed_forms", {"2024": "1040-NR"})
    assert "filed_years" not in stored(root)["prior_filings"]
    # A history another program recorded is not rewritten.
    profile = stored(root)
    profile["prior_filings"]["filed_years"] = {"value": [2019], "provenance": SAID}
    write(root, profile)
    answers.read()
    answers.say("filed_forms", {"2024": "1040-NR", "2023": "not_filed", "2022": "not_filed"})
    assert stored(root)["prior_filings"]["filed_years"]["value"] == [2019]


def test_an_answer_the_profile_cannot_hold_finishes_its_question(client):
    answers = Answers(client)
    answers.say("marital_status", "unmarried")
    for question, part, whole in (("dependents", None, []), ("other_filers", None, True), (
            "filed_forms", {"2024": "1040-NR"}, {"2024": "1040-NR", "2023": "not_filed", "2022": "unknown"})):
        if part is not None:
            answers.say(question, part)
        assert answers.question(question)["needed"]
        answers.say(question, whole)
        assert not answers.question(question)["needed"], question
    assert {"id": "earlier", "state": "done"} in answers.page["steps"]


# ── days ─────────────────────────────────────────────────────────────────────
def on_h1b(answers):
    answers.say("us_status", "neither")
    answers.say("visa_periods", [{"status": "H-1B", "activity": None, "start": "2023-10-01", "end": None}])
    answers.say("first_entry", "2023-10-01")


def test_a_count_from_another_program_is_never_replaced_by_trips(client, root):
    answers = Answers(client)
    on_h1b(answers)
    profile = stored(root)
    i94 = {"value": 300, "provenance": {"kind": "document", "file": "i94.pdf", "page": 1}}
    profile["residency_facts"] = {"days_in_us": {**profile.get("residency_facts", {}).get("days_in_us", {}), "2025": i94}}
    write(root, profile)
    answers.read()
    answers.say("presence", {"trips": [], "no_trips": True, "day_counts": {}})
    assert stored(root)["residency_facts"]["days_in_us"]["2025"] == i94
    q = answers.question("presence")
    assert (q["computed"]["2025"]["days"], q["computed"]["2025"]["source"]) == (300, "recorded")
    assert {"code": "recorded_elsewhere", "params": {"year": 2025}} in q["notes"]
    assert q["computed"]["2024"]["source"] == "trips" and q["computed"]["2024"]["days"] == 366
    answers.say("presence", state="clear")
    assert stored(root)["residency_facts"]["days_in_us"]["2025"] == i94
    assert "2024" not in stored(root)["residency_facts"]["days_in_us"]
    # The user's own count for the year is their decision.
    answers.say("presence", {"trips": [], "no_trips": True, "day_counts": {"2025": 310}})
    assert stored(root)["residency_facts"]["days_in_us"]["2025"]["value"] == 310


def test_a_later_visit_counts_up_to_its_own_day(root):
    on = client_for(root, today=lambda: date(2026, 3, 1))
    answers = Answers(on, year=2026)
    on_h1b(answers)
    answers.say("presence", {"trips": [], "no_trips": True, "day_counts": {}})
    assert answers.question("presence")["computed"]["2026"]["days"] == 60  # 31 + 28 + 1
    before = answers.page["revision"]
    later = Answers(client_for(root, today=lambda: date(2026, 3, 11)), row_id=answers.id)
    assert later.question("presence")["computed"]["2026"]["days"] == 70 and later.page["revision"] == before


def test_presence_refusals_carry_their_place(client):
    answers = Answers(client)
    on_h1b(answers)
    for trips, wanted in (
        ([{"left": "2025-03-10", "returned": "2025-03-01"}], 0),
        ([{"left": "2025-01-10", "returned": "2025-02-01"}, {"left": "2025-01-20", "returned": "2025-02-10"}], None),
    ):
        r = answers.put("presence", {"trips": trips, "no_trips": False, "day_counts": {}})
        assert r.status_code == 422 and "trip" in r.json()["error"]["params"]
        if wanted is not None:
            assert r.json()["error"]["params"]["trip"] == wanted
    # Leaving out what counts on it: a first entry after a recorded trip is refused on the first entry itself.
    answers.say("presence", {"trips": [{"left": "2024-01-10", "returned": "2024-02-01"}], "no_trips": False, "day_counts": {}})
    assert answers.put("first_entry", "2024-06-01").status_code == 422
    assert answers.read()["conclusion"]["definitive"]


# ── saving ───────────────────────────────────────────────────────────────────
def test_an_old_revision_is_refused(client, root):
    answers = Answers(client)
    old = answers.page["revision"]
    answers.say("us_status", "citizen")
    r = answers.put("us_status", "neither", revision=old or "stale")
    assert (r.status_code, code(r)) == (409, "changed_elsewhere")
    write(root, {**stored(root), "household": {"marital_status": {"value": "married", "provenance": SAID}}})
    r = answers.put("us_status", "neither")
    assert (r.status_code, code(r)) == (409, "changed_elsewhere")
    assert stored(root)["identity"]["us_person"]["value"] is True
    answers.read()
    answers.say("us_status", "neither")
    assert stored(root)["household"]["marital_status"]["value"] == "married"


SECRET = "ZZ-secret-ZZ"


@pytest.mark.parametrize(("question", "value", "field"), [
    ("us_status", SECRET, "body.value"),
    ("citizenship", "China", "body.value"),
    ("visa_periods", [], "body.value"),
    ("visa_periods", [{"status": SECRET, "start": "2024-01-01"}], "body.value.0.status"),
    ("visa_periods", [{"status": "H-1B", "activity": SECRET, "start": "2024-01-01"}], "body.value.0.activity"),
    ("visa_periods", [{"status": "H-1B", "start": "2024-02-30"}], "body.value.0.start"),
    ("visa_periods", [{"status": "H-1B", "start": "2024-02-03", "end": "2024-02-01"}], "body.value.0.end"),
    ("visa_periods", [{"status": "H-1B", "start": "2024-02-03", SECRET: 1}], "body.value.0"),
    ("first_entry", "2027-01-01", "body.value"),
    ("first_entry", 20240101, "body.value"),
    ("presence", {"trips": SECRET}, "body.value.trips"),
    ("presence", {"no_trips": True, "day_counts": {"2025": 400}}, "body.value.day_counts.2025"),
    ("presence", {"no_trips": True, "day_counts": {SECRET: 4}}, "body.value.day_counts"),
    ("dependents", [{"name": ""}], "body.value.0.name"),
    ("dependents", [{"name": "A", "relationship": SECRET}], "body.value.0.relationship"),
    ("filed_forms", {"2024": SECRET}, "body.value.2024"),
    ("filed_forms", {"2015": "1040"}, "body.value"),
    ("birth_date", "2030-01-01", "body.value"),
    ("name", " ", "body.value"),
])
def test_an_invalid_value_is_refused_by_its_place(client, root, question, value, field):
    answers = Answers(client)
    answers.say("us_status", "neither")
    answers.say("marital_status", "unmarried")
    before = (stored(root), kept(root))
    r = answers.put(question, value)
    assert (r.status_code, code(r)) == (422, "invalid_request"), r.text
    assert r.json()["error"]["params"] == {"fields": [field]} and SECRET not in r.text
    assert (stored(root), kept(root)) == before


def test_other_refusals(client):
    answers = Answers(client)
    answers.say("us_status", "neither")
    f1 = {"status": "F-1", "activity": "student", "start": "2022-08-20", "end": None}
    h1b = {"status": "H-1B", "activity": None, "start": "2024-10-01", "end": None}
    r = answers.put("visa_periods", [f1, h1b])
    assert (code(r), r.json()["error"]["params"]) == ("open_period_not_last", {"period": 0, "other": 1})
    r = answers.put("visa_periods", [h1b, {**f1, "end": "2024-10-01"}])
    assert (code(r), r.json()["error"]["params"]) == ("periods_overlap", {"period": 1, "other": 0})
    r = answers.put("name", "Test 999-88-6789")
    assert code(r) == "looks_like_tax_id" and "6789" not in r.text
    assert code(answers.put("no_such_question", 1)) == "question_not_available"
    assert code(answers.put("ever_in_us", False, person="spouse")) == "question_not_available"  # not married
    assert code(answers.put("us_status", "citizen", person="nobody")) == "invalid_request"
    assert client.get("/api/returns/2031-default/interview").status_code == 404


def test_a_damaged_or_newer_file_is_said_and_kept(client, root):
    answers = Answers(client)
    answers.say("us_status", "citizen")
    for name, text, wanted in (("profile.json", "{", "answers_damaged"), ("profile.json", '{"identity": 7}', "answers_damaged"),
                               ("interview.json", '{"schema": 99}', "newer_schema"),
                               ("interview.json", '{"schema": 1, "unknown": 3}', "answers_damaged")):
        path = root / "2025" / name
        whole = path.read_text(encoding="utf-8")
        path.write_text(text, encoding="utf-8")
        got = [client.get(f"{answers.url}/interview"), answers.put("us_status", "neither")]
        assert [(r.status_code, code(r)) for r in got] == [(409, wanted)] * 2, name
        assert path.read_text(encoding="utf-8") == text
        path.write_text(whole, encoding="utf-8")


def test_the_routes_need_the_page(client, root):
    answers = Answers(client)
    stranger = client_for(root, signed_in=False)
    assert stranger.get(f"{answers.url}/interview").status_code in (401, 403)
    assert client.put(f"{answers.url}/answers", json={}).status_code == 403  # no Origin header
    r = client.put(f"{answers.url}/answers", json={"question": "us_status", "state": "answered", "value": "citizen",
                                                   "revision": "", SECRET: 1}, headers=WRITE)
    assert r.status_code == 422 and SECRET not in r.text


# ── other programs' facts ────────────────────────────────────────────────────
def meaning(profile):
    return Profile.model_validate(profile).model_dump(mode="json")


def rich(year=2025):
    """A profile with things the questionnaire has no control for."""
    doc = {"kind": "document", "file": "form.pdf", "page": 2}
    return {
        "identity": {"name": {"value": "Test Person", "provenance": doc}, "us_person": {"value": False, "provenance": doc},
                     "citizenship_country": {"value": "Atlantis", "provenance": doc},
                     "tax_id": {"value": "999-88-0000", "provenance": doc}},
        "immigration": {"first_us_entry": {"value": "2019-08-01", "provenance": doc},
                        "visa_timeline": [{"status": "F-1 (CPT)", "start": "2019-08-01", "end": "2022-06-30", "provenance": doc},
                                          {"status": "H-1B", "start": "2022-07-01", "provenance": doc}]},
        "residency_facts": {"days_in_us": {str(y): {"value": 350, "provenance": {"kind": "computed"}} for y in range(2020, year + 1)}
                            | {"2019": {"value": 100, "provenance": doc}}},
        "household": {
            "marital_status": {"value": "unmarried", "provenance": doc},
            "dependents": [{"name": "Kid", "relationship": "cousin", "dob": "2015-02-03", "provenance": doc}],
            "other_taxpayers": [{"name": "Parent", "relationship": "relative", "provenance": doc}],
        },
        "income_documents": [{"kind": "W-2", "status": "have", "file": "w2.pdf", "provenance": doc},
                             {"kind": "1095-A", "status": "have", "file": "a.pdf", "provenance": doc}],
        "prior_filings": {"return_forms": {"2015": {"value": "1040-NR", "provenance": doc}}},
        "state_footprint": {str(year): {"lived": [{"state": "CA", "start": "2024-01-01", "provenance": doc}]}},
    }


def usable(profile):
    try:
        Profile.model_validate(profile)
    except ValueError as exc:
        pytest.fail(f"the fixture is not a profile: {exc}")
    return profile


@pytest.mark.parametrize("profile", [
    intake.example_profile(2025), intake.example_profile(2024), rich(),
    {"household": {"marital_status": {"value": "married", "provenance": SAID},
                   "spouse": {"name": {"value": "Spouse", "provenance": SAID}, "us_person": {"value": True, "provenance": SAID}}}},
])
def test_saying_again_what_is_there_changes_nothing(client, root, profile):
    answers = Answers(client)
    write(root, usable(profile))
    answers.read()
    seen = 0
    for q in list(answers.page["questions"]):
        if q["state"] != "answered" or (q["value"] is None and q.get("fixed")):
            continue
        answers.say(q["id"], q["value"], person=q["person"])
        seen += 1
        if q["id"] in ("filed_forms", "presence", "us_status"):
            continue  # these add their own record beside what is there; checked below
        assert answers.question(q["id"], q["person"])["value"] == q["value"]
    assert seen >= 2
    after, before = meaning(stored(root)), meaning(profile)
    after["prior_filings"] and after["prior_filings"].pop("filed_years", None)
    before["prior_filings"] and before["prior_filings"].pop("filed_years", None)
    assert after == before


@pytest.mark.parametrize("profile", [intake.example_profile(2025), rich()])
def test_a_change_leaves_every_other_fact_alone(client, root, profile):
    answers = Answers(client)
    write(root, usable(profile))
    answers.read()
    answers.say("birth_date", "1999-04-05")
    answers.say("extension", "none") if answers.question("extension") else None
    after = stored(root)
    assert after["identity"].pop("dob")["value"] == "1999-04-05"
    after.pop("deductions_and_payments", None)
    before = copy.deepcopy(profile)
    before["identity"].pop("dob", None)
    before.pop("deductions_and_payments", None)
    assert after == before  # the stored JSON itself, not only its meaning


def test_what_cannot_be_shown_is_marked_and_not_overwritten(client, root):
    answers = Answers(client)
    write(root, usable(rich()))
    answers.read()
    for id_ in ("citizenship", "marketplace_insurance", "other_filers"):
        q = answers.question(id_)
        assert q["fixed"] is True and q["state"] == "answered", id_
        for state in ("clear", "unknown"):
            assert code(answers.put(id_, state=state)) == "answered_elsewhere"
    assert code(answers.put("citizenship", "CN")) == "answered_elsewhere"
    # A visa status and a relationship in another program's words are shown as they are and survive a change beside them.
    shown = answers.question("visa_periods")["value"]
    assert shown[0]["status"] == "F-1 (CPT)"
    answers.say("visa_periods", [shown[0], {**shown[1], "start": "2022-07-02"}])
    timeline = stored(root)["immigration"]["visa_timeline"]
    assert timeline[0] == rich()["immigration"]["visa_timeline"][0] and timeline[1]["provenance"] == SAID
    kid = answers.question("dependents")["value"][0]
    answers.say("dependents", [{**kid, "has_ssn": True}, {"name": "New", "relationship": "child"}])
    rows = stored(root)["household"]["dependents"]
    assert (rows[0]["relationship"], rows[0]["has_ssn"], len(rows)) == ("cousin", True, 2)
    # A yes from when the question held two in one is asked again, and the page can say why.
    assert answers.question("dependents")["notes"] == []
    profile = stored(root)
    profile["household"]["dependents"][0] |= {"is_us_citizen_national_or_resident": True}
    write(root, profile)
    answers.read()
    q = answers.question("dependents")
    assert q["notes"] == [{"code": "us_status_split", "params": {"row": 0}}] and q["value"][0]["us_status"] is None
    answers.say("dependents", [{**q["value"][0], "us_status": "us"}, q["value"][1]])
    assert answers.question("dependents")["notes"] == []


# ── the codes ────────────────────────────────────────────────────────────────
def random_profile(rnd, year):
    def leaf(value, kind="user_stated"):
        return {"value": value, "provenance": {"kind": kind, **({"file": "x.pdf"} if kind == "document" else {})}}

    statuses = ["F-1", "H-1B", "J-1 student", "J-1 research scholar", "Q-1 trainee", "B-2", "J-1", "OPT", "G-4"]
    day = date(rnd.randint(year - 8, year), rnd.randint(1, 12), rnd.randint(1, 28))
    entry, timeline = day, []
    for _ in range(rnd.randint(0, 3)):
        end = None if rnd.random() < 0.4 else day + timedelta(rnd.randint(20, 1200))
        timeline.append({"status": rnd.choices(statuses, [8, 6, 3, 3, 1, 1, .3, .3, .3])[0], "start": str(day),
                         "end": end and str(end), "provenance": SAID})
        if end is None:
            break
        day = end + timedelta(rnd.choice([1, 1, 200]))
    us = rnd.random() < 0.25
    profile = {
        "identity": {"us_person": leaf(us), **({"lpr_start": leaf(str(date(rnd.randint(year - 2, year), 5, 6)))} if us else {})},
        "immigration": {"visa_timeline": timeline},
        "residency_facts": {"days_in_us": {
            str(y): leaf(rnd.choice([0, 20, rnd.randint(0, 365), 365, 365]), rnd.choice(["user_stated", "document"]))
            for y in range(year - 9, year + 2) if rnd.random() < 0.94}},
    }
    if rnd.random() < 0.7:
        profile["immigration"]["first_us_entry"] = leaf(str(entry - timedelta(rnd.choice([0, 0, 400]))))
    if rnd.random() < 0.4:
        profile["residency_facts"]["first_day_present"] = {str(year): leaf(f"{year}-01-{rnd.choice(['01', '20'])}")}
    if rnd.random() < 0.6:
        profile["prior_filings"] = {"return_forms": {str(year - 1): leaf(rnd.choice(["1040", "1040-NR", "dual_status", "not_filed"]))}}
    return profile


def test_the_conclusion_is_the_engines_on_any_facts():
    """On 1500 random histories: the result is classify_person's own, the page never says more than it, only listed codes
    appear, and an open answer always says what is missing or that it cannot say."""
    rnd = random.Random(20)
    outcomes = set()
    for _ in range(1500):
        year = rnd.choice([2024, 2025, 2026])
        facts = Facts(year, TODAY, random_profile(rnd, year), Extra())
        profile = facts.model()
        found = conclude(facts, profile, "taxpayer")
        shown = found.shown()
        assert found.codes and set(found.codes) <= set(REASON_CODES)
        engine = classify_person(profile.immigration, profile.residency_facts, year, person=profile.identity,
                                 prior_year_resident=prior_year_resident(profile, year),
                                 prior_year_return_form=prior_year_form(profile, year))
        if found.result is not None:
            assert found.result == engine
            if shown["definitive"]:
                assert engine.definitive and shown["return_form"] == engine.return_form
                assert shown["status"] in (engine.classification, "dual_status")
        outcomes.add(shown["status"])
        if not shown["definitive"]:
            assert shown["status"] == shown["return_form"] == "undetermined"
            assert shown["missing"] or set(OTHER_CODES) & set(found.codes)
    assert outcomes == {"resident", "nonresident", "dual_status", "undetermined"}


def test_a_citation_without_a_code_is_announced(monkeypatch):
    from taxfill_web import conclusion

    facts = Facts(2025, TODAY, intake.example_profile(2025), Extra())
    monkeypatch.setattr(conclusion, "_SAID_BY", {k: frozenset() for k in conclusion._SAID_BY})
    found = conclude(facts, facts.model(), "taxpayer")
    assert "other_rule_applies" in found.codes or found.result is None or not found.result.citations


def test_an_answer_takes_well_under_300_ms(client):
    answers = Answers(client)
    on_h1b(answers)
    spent = []
    for days in range(300, 312):
        start = time.perf_counter()
        answers.say("presence", {"trips": [], "no_trips": True, "day_counts": {"2025": days}})
        spent.append(time.perf_counter() - start)
    # GitHub's runner is two to four times slower: there the limit only finds a calculation that has gone wrong.
    assert sorted(spent)[len(spent) // 2] < (1.5 if os.environ.get("CI") else 0.3)
