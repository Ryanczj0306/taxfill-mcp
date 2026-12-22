"""The app, the CLI and the MCP tools work on the same files: each reads what the others saved. All data is invented."""
from __future__ import annotations

import json
from datetime import date

import pytest
from web_client import WRITE, Answers, client_for

server = pytest.importorskip("taxfill_mcp.server")
cli = pytest.importorskip("taxfill_mcp.cli")

SAID = {"kind": "user_stated"}
F1_TO_H1B = [
    {"status": "F-1", "activity": "student", "start": "2021-08-20", "end": "2023-06-14"},
    {"status": "F-1", "activity": "opt", "start": "2023-06-15", "end": "2024-06-14"},
    {"status": "F-1", "activity": "stem_opt", "start": "2024-06-15", "end": "2025-09-30"},
    {"status": "H-1B", "activity": None, "start": "2025-10-01", "end": None},
]
# In the U.S. from August 20, 2021: 134 days of 2021, then every day.
DAYS = {"2021": 134, "2022": 365, "2023": 365, "2024": 366, "2025": 365}


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def client(root):
    return client_for(root, today=lambda: date(2026, 12, 21))


def leaf(value):
    return {"value": value, "provenance": SAID}


def open_ids(profile):
    return {q["id"] for q in server.intake_checklist(profile, tax_year=2025)["next_questions"]}


def test_the_mcp_tools_read_what_the_app_saved(client, root):
    answers = Answers(client)
    before = open_ids(server.workspace_load(2025, root=str(root))["profile"])
    for question, value in (
        ("us_status", "neither"), ("citizenship", "CN"), ("visa_periods", F1_TO_H1B), ("first_entry", "2021-08-20"),
        ("presence", {"trips": [], "no_trips": True, "day_counts": {}}), ("marital_status", "unmarried"),
    ):
        answers.say(question, value)
    for kind, boxes in (("W-2", {"1": "68000.00", "2": "6800.00"}), ("1099-INT", {"1": "152.40"})):
        made = client.post(f"{answers.url}/documents", json={"kind": kind, "payer": "Example", "boxes": boxes}, headers=WRITE)
        assert made.status_code == 201, made.text
    loaded = server.workspace_load(2025, root=str(root))
    profile = loaded["profile"]
    assert [(p["status"], p["start"], p.get("end")) for p in profile["immigration"]["visa_timeline"]] == [
        (p["status"], p["start"], p["end"]) for p in F1_TO_H1B]
    assert {y: d["value"] for y, d in profile["residency_facts"]["days_in_us"].items()} == DAYS
    assert [(d["kind"], d["status"]) for d in profile["income_documents"]] == [("W-2", "have"), ("1099-INT", "have")]
    listed = {f"documents/{name}" for name in loaded["status"]["documents"]}
    assert {d["file"] for d in profile["income_documents"]} <= listed
    after = open_ids(profile)
    assert {"identity.us_person", "household.marital_status"} <= before - after
    assert not {i for i in after if i.startswith(("immigration.", "residency.days_in_us", "income_documents.inventory"))}
    assert not {"residency.undetermined", "residency.facts_check"} & after


def test_the_app_shows_what_the_mcp_tools_saved(client, root):
    server.workspace_save(2025, {
        "identity": {"us_person": leaf(False), "citizenship_country": leaf("China")},
        "immigration": {"first_us_entry": leaf("2021-08-20"), "visa_timeline": [
            {k: v for k, v in (("status", p["status"]), ("start", p["start"]), ("end", p["end"]), ("provenance", SAID)) if v}
            for p in F1_TO_H1B]},
        "residency_facts": {"days_in_us": {y: leaf(n) for y, n in DAYS.items()},
                            "first_day_present": {"2025": leaf("2025-01-01")}},
        "household": {"marital_status": leaf("unmarried")},
        "income_documents": [{"kind": "W-2", "status": "have", "file": "documents/w2.pdf", "provenance": SAID}],
    }, root=str(root))
    row, = client.get("/api/returns").json()
    answers = Answers(client, row_id=row["id"])
    assert answers.question("citizenship")["value"] == "CN"
    assert [p["start"] for p in answers.question("visa_periods")["value"]] == [p["start"] for p in F1_TO_H1B]
    computed = answers.question("presence")["computed"]
    assert {y: computed[y]["days"] for y in DAYS} == DAYS and computed["2025"]["source"] == "recorded"
    assert (answers.conclusion["status"], answers.conclusion["return_form"]) == ("nonresident", "1040-NR")
    assert answers.conclusion["facts"]["counted"] == 92
    assert {"kind": "W-2", "status": "have"} in client.get(f"{answers.url}/documents").json()["required"]

    # A tool saves again while the page is open: the page's next answer is refused, then shows the new state.
    profile = server.workspace_load(2025, root=str(root))["profile"]
    profile["household"]["marital_status"] = leaf("married")
    server.workspace_save(2025, profile, root=str(root))
    assert answers.put("name", "Test Student").status_code == 409
    answers.read()
    assert answers.question("marital_status")["value"] == "married"
    answers.say("name", "Test Student")
    assert server.workspace_load(2025, root=str(root))["profile"]["household"]["marital_status"]["value"] == "married"


def test_the_cli_reads_it_too(client, root, capsys):
    Answers(client).say("marital_status", "widowed")
    assert cli.main(["--root", str(root), "call", "workspace_load", '{"year": 2025}']) == 0
    assert json.loads(capsys.readouterr().out)["profile"]["household"]["marital_status"]["value"] == "widowed"


def test_the_tools_reach_the_years_own_return_only(client, root):
    """The tools take a year and no return, so a checkup beside it stays the app's. The contract says so."""
    row = client.post("/api/returns", json={"year": 2025, "kind": "checkup"}, headers=WRITE).json()
    Answers(client, row_id=row["id"]).say("marital_status", "widowed")
    assert not server.workspace_load(2025, root=str(root))["profile"]
