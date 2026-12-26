"""What happened to each return, from what is on disk. People and numbers are invented."""
from __future__ import annotations

import json

import pytest
from checkup_client import BILL, BILL_PAID, SENT, TODAY, Checkup, with_a_w2_left_out
from forms_client import Forms, filed_wrong, items, working
from test_web_forms import forms
from web_client import WRITE, client_for

from taxfill_web.history import AMOUNTS, EVENT_CODES


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ws"


def history(client) -> list[dict]:
    response = client.get("/api/history")
    assert response.status_code == 200, response.text
    return response.json()


def test_an_empty_workspace_has_none_and_gets_no_folder(root):
    assert history(client_for(root)) == [] and not root.exists()


def test_what_is_kept_has_a_limit(root, monkeypatch):
    client = client_for(root)
    for _ in range(3):
        working(root, client)
    monkeypatch.setattr("taxfill_web.history.MOST_KEPT", 2)
    assert len(history(client)) == 3 and len(client.app.state.history.kept) == 2


def test_every_kind_with_what_is_known_of_it(root):
    client = client_for(root, today=lambda: TODAY)
    story = working(root, client)
    Forms(root, client, "amend")
    filed_wrong(root, client=client)
    old = client.post("/api/returns", json={"year": 2023, "kind": "new"}, headers=WRITE).json()
    view = forms(story)
    story.mark(view, items(view)[:2])
    story.export(story.forms())
    rows = history(client)
    assert [r["return"] for r in rows] == client.get("/api/returns").json()  # the last changed first
    assert rows[0]["return"]["id"] == story.id and {r["return"]["kind"] for r in rows} == {"new", "checkup", "amend"}
    by_id = {r["return"]["id"]: r for r in rows}
    events = by_id[story.id]["events"]
    assert [e["code"] for e in events][-1] == "made" and {"checked", "exported"} <= {e["code"] for e in events}
    assert next(e for e in events if e["code"] == "checked")["params"] == {"items": 2}
    assert next(e for e in events if e["code"] == "exported")["params"]["stamp"] == ["not_checked", "question_open"]
    assert by_id[story.id]["amounts"] == {**dict.fromkeys(AMOUNTS), "recomputed": {"outcome": {"kind": "refund", "amount": "385.00"}}}
    assert (by_id[old["id"]]["amounts"], [e["code"] for e in by_id[old["id"]]["events"]]) == (None, ["made"])
    for row in rows:
        assert row["problems"] == [] and set(row) == {"return", "events", "amounts", "problems"}
        for event in row["events"]:
            assert set(event["params"]) == set(EVENT_CODES[event["code"]]) and event["at"]


def test_the_amounts_of_a_checkup_stand_apart(root):
    """By hand: sent with 2,105 back. The IRS made 13,345 less 11,400 of it, and with the 2,105 asks for 4,050, which was
    paid. The figures from the documents are the same 1,945 owed."""
    story: Checkup = with_a_w2_left_out(root)
    story.history(**{**SENT, "irs_changed": True, "payments": [BILL_PAID], **BILL})
    (row,) = history(story.client)
    amounts = row["amounts"]
    assert amounts["as_filed"]["outcome"] == {"kind": "refund", "amount": "2105.00"}
    assert amounts["irs_adjusted"]["total_tax"] == "13345.00"
    assert amounts["recomputed"]["outcome"] == {"kind": "owed", "amount": "1945.00"}
    assert (amounts["paid"], amounts["refund_received"], amounts["refund_offset"]) == ("4050.00", "2105.00", "0.00")
    events = [(e["code"], e["at"][:10]) for e in row["events"]]
    assert events[-2:] == [("paid", "2026-11-20"), ("sent", "2026-04-10")]
    assert next(e for e in row["events"] if e["code"] == "paid")["params"] == {
        "amount": "4050.00", "interest": None, "kind": "after_filing"}


def test_damaged_files_are_said_and_the_other_rows_stay(root):
    client = client_for(root, today=lambda: TODAY)
    good = working(root, client)
    broken = {}
    for name in ("review.json", "filed.json", "interview.json"):
        story = filed_wrong(root, client=client)
        view = forms(story)
        story.mark(view, items(view)[:1])
        folder = root / "2025" / "returns" / f"checkup-{len(broken) + 1}"
        (folder / name).write_text("{", encoding="utf-8")
        broken[story.id] = name
    rows = {r["return"]["id"]: r for r in history(client)}
    assert rows[good.id]["problems"] == []
    said = {broken[id_]: (rows[id_]["problems"], rows[id_]["amounts"] is None) for id_ in broken}
    assert said == {"review.json": (["review_damaged"], False), "filed.json": (["filed_damaged"], True),
                    "interview.json": (["answers_damaged"], True)}
    assert all("made" in {e["code"] for e in r["events"]} for r in rows.values())


def test_a_link_and_a_date_that_is_none(root, tmp_path):
    story = working(root)
    meta = next(root.rglob("meta.json"))
    data = json.loads(meta.read_text())
    meta.write_text(json.dumps({**data, "updated": "yesterday"}))
    (row,) = history(story.client)
    assert [e["code"] for e in row["events"]] == ["made"]
    profile = meta.parent / "profile.json"
    profile.rename(tmp_path / "profile.json")
    profile.symlink_to(tmp_path / "profile.json")
    (row,) = history(story.client)
    assert (row["problems"], row["events"], row["amounts"]) == (["folder_is_link"], [], None)


def test_it_reads_and_writes_nothing(root):
    story = filed_wrong(root)
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    first = history(story.client)
    assert history(story.client) == first and {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert story.client.app.state.history.kept
    assert story.client.delete(story.url, headers=WRITE).status_code == 204
    assert not story.client.app.state.history.kept and history(story.client) == []
