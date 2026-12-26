"""Typed-in documents over HTTP. What a box may hold and which checks run is tested in core; here: the routes, their
refusals, and the list of what the engine still wants. All data is invented."""
from __future__ import annotations

import json
from datetime import date

import pytest
from web_client import WRITE, Answers, client_for, code

SECRET = "ZZ-secret-ZZ"
W2 = {"kind": "W-2", "owner": "taxpayer", "payer": "Example LLC", "boxes": {"1": "68,000.00", "2": "6800"}}


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def answers(root):
    return Answers(client_for(root, today=lambda: date(2026, 12, 21)))


def post(answers, **change):
    return answers.client.post(f"{answers.url}/documents", json={**W2, **change}, headers=WRITE)


def listed(answers):
    response = answers.client.get(f"{answers.url}/documents")
    assert response.status_code == 200, response.text
    return response.json()


def rows(root):
    return json.loads((root / "2025" / "profile.json").read_text(encoding="utf-8")).get("income_documents", [])


def test_the_kinds_come_without_tax_ids(answers):
    kinds = answers.client.get("/api/document-kinds").json()
    assert [k["kind"] for k in kinds[:5]] == ["W-2", "1042-S", "1099-INT", "1099-DIV", "1099-B"]
    assert set(kinds[0]) == {"kind", "title", "source_url", "owners", "covered", "more_boxes", "boxes"}
    assert {k["kind"]: k["covered"] for k in kinds}.items() >= {"W-2": True, "1098-T": True, "1099-NEC": False, "K-1": False}.items()
    # Whether the paper has boxes with amounts that the list leaves out. The W-2's second state line has its own hint.
    assert [k["more_boxes"] for k in kinds[:5]] == [False, True, True, True, True]


def test_enter_change_and_delete(answers, root):
    made = post(answers)
    assert made.status_code == 201
    doc = made.json()
    assert doc["boxes"] == {"1": "68000.00", "2": "6800.00"} and doc["payer"] == "Example LLC"
    assert listed(answers)["documents"] == [doc]
    assert {"kind": "W-2", "status": "have"} in listed(answers)["required"]
    assert [(r["kind"], r["status"], r["owner"]) for r in rows(root)] == [("W-2", "have", "taxpayer")]
    url = f"{answers.url}/documents/{doc['id']}"
    change = {"revision": doc["revision"], "owner": "taxpayer", "payer": None, "boxes": {"1": "70000"}}
    changed = answers.client.put(url, json=change, headers=WRITE)
    assert changed.status_code == 200 and changed.json()["boxes"] == {"1": "70000.00"}
    again = answers.client.put(url, json=change, headers=WRITE)
    assert (again.status_code, code(again)) == (409, "changed_elsewhere")
    assert answers.client.delete(url, headers=WRITE).status_code == 204
    assert listed(answers)["documents"] == [] and rows(root) == []
    for gone in (answers.client.delete(url, headers=WRITE), answers.client.put(url, json=change, headers=WRITE)):
        assert (gone.status_code, code(gone)) == (404, "not_found")


def test_a_refusal_names_every_box_and_no_value(answers, root):
    r = post(answers, boxes={"1": SECRET, "2": "-", SECRET: "1"}, payer="999-88-6789")
    error = r.json()["error"]
    assert r.status_code == 422 and error["code"] == error["params"]["problems"][0]["code"]
    assert {p["code"] for p in error["params"]["problems"]} >= {"box_invalid", "looks_like_tax_id", "unknown_box"}
    assert SECRET not in r.text and "6789" not in r.text
    assert listed(answers)["documents"] == []
    for change in ({"boxes": [SECRET]}, {"kind": 3}, {SECRET: 1}):
        r = post(answers, **change)
        assert (r.status_code, code(r)) == (422, "invalid_request") and SECRET not in r.text
    assert code(post(answers, kind=SECRET)) == "kind_not_available"


def test_the_list_of_returns_counts_the_documents(answers):
    assert [r["documents"] for r in answers.client.get("/api/returns").json()] == [0]
    assert post(answers, kind="W-2", boxes={"1": "100.00"}).status_code == 201
    assert [r["documents"] for r in answers.client.get("/api/returns").json()] == [1]


def test_an_entered_document_answers_for_itself(answers):
    answers.say("us_status", "citizen")
    assert answers.question("hsa_coverage") is None
    revision = answers.page["revision"]
    post(answers, boxes={**W2["boxes"], "12a": "W 1,200.00"})
    assert answers.read()["revision"] != revision  # an answer given on the old page is refused
    assert answers.question("hsa_coverage") is None  # code W stops the calculation: months and plan would change nothing


def test_a_pay_stub_gives_way_to_the_form_of_its_employer(answers):
    stub = post(answers, kind="paystub", payer="EXAMPLE, LLC", boxes={"pay_date": "2025-11-14", "gross_ytd": "60000"}).json()
    other = post(answers, kind="paystub", payer="Another LLC", boxes={"pay_date": "2025-11-14", "gross_ytd": "900"}).json()
    assert listed(answers)["replaced"] == []
    post(answers)
    assert listed(answers)["replaced"] == [stub["id"]] and other["id"] != stub["id"]


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_the_papers_that_no_return_is_worked_out_with(root, year):
    answers = Answers(client_for(root, today=lambda: date(2027, 2, 1)), year)
    client = post(answers, kind="1099-NEC", payer="Example Client", boxes={"1": "500"}).json()["id"]
    grants = {code: post(answers, kind="1042-S", payer=f"Example College {code}", boxes={"1": "16", "2": "500", "3a": code}).json()["id"]
              for code in ("04", "15")}
    post(answers)
    assert listed(answers)["not_covered"] == [client, grants["15"]]


def test_the_marketplace_answer_gives_way_to_the_form(answers):
    answers.say("us_status", "citizen")
    answers.say("marketplace_insurance", True)
    assert {"kind": "1095-A", "status": "missing"} in listed(answers)["required"]
    kinds = {k["kind"] for k in answers.client.get("/api/document-kinds").json()}
    if "1095-A" in kinds:
        assert post(answers, kind="1095-A", boxes={}).status_code == 201
        assert [d["status"] for d in listed(answers)["required"] if d["kind"] == "1095-A"] == ["have"]


def test_a_damaged_file_is_named_and_can_be_deleted(answers, root):
    doc = post(answers).json()
    path = next((root / "2025" / "documents" / "entered").glob("*.json"))
    path.write_text("{", encoding="utf-8")
    r = answers.client.get(f"{answers.url}/documents")
    assert (r.status_code, code(r)) == (422, "document_damaged") and r.json()["error"]["params"]["id"] == doc["id"]
    assert answers.client.delete(f"{answers.url}/documents/{doc['id']}", headers=WRITE).status_code == 204
    assert listed(answers)["documents"] == []


def test_nothing_is_written_through_a_linked_folder(answers, root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    folder = root / "2025" / "documents" / "entered"
    if folder.exists():
        folder.rmdir()
    folder.symlink_to(outside, target_is_directory=True)
    r = post(answers)
    assert (r.status_code, code(r)) == (409, "folder_is_link") and not list(outside.iterdir())


def test_a_damaged_profile_stops_a_document(answers, root):
    answers.say("us_status", "citizen")
    (root / "2025" / "profile.json").write_text("{", encoding="utf-8")
    assert code(post(answers)) == "answers_damaged"
    assert not list((root / "2025" / "documents").rglob("*.json"))
