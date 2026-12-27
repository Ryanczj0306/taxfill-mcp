"""What the routes of the forms really answer, for the page's tests.

``frontend/tests/forms-routes.fixture.json`` holds one answer for each story. Here each is asked for again and compared. After a
change, write them again (the blank forms have to be in the cache) and run ``npx vitest run``:

    python packages/web/tests/test_web_forms_fixtures.py --write
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest
from checkup_client import BILL, BILL_PAID, SENT, TODAY, W2, with_a_w2_left_out
from forms_client import (
    SAVINGS,
    SECRETS,
    Forms,
    banks_abroad,
    both_from_october,
    filed_wrong,
    investing,
    items,
    shares_from_an_employer,
    spouse_abroad,
    student,
    treaty_student,
    working,
)
from test_web_forms import forms
from web_client import WRITE, client_for

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "forms-routes.fixture.json"


def forms_new(root: Path) -> dict:
    """Eight sheets, a few items checked, the paper's questions open."""
    story = investing(root)
    view = story.forms()
    return story.mark(view, items(view)[:3]).json()


def forms_new_checked(root: Path) -> dict:
    story = investing(root)
    story.answer_the_paper()
    return story.check_all()


def forms_new_changed(root: Path) -> dict:
    """Everything was checked, and then the Form W-2 corrected."""
    story = working(root)
    story.answer_the_paper()
    story.check_all()
    (paper,) = story.get("documents")["documents"]
    story.ok("PUT", f"documents/{paper['id']}", {
        "owner": "taxpayer", "payer": "Example Systems", "boxes": {**W2, "2": "6900"}, "revision": paper["revision"]})
    return story.forms()


def forms_compare(root: Path) -> dict:
    return filed_wrong(root).forms()


def forms_amend(root: Path) -> dict:
    story = filed_wrong(root)
    story.answer_the_paper("amend")
    return story.forms("amend")


def forms_nonresident(root: Path) -> dict:
    """With a treaty, a page of our own, and most of the paper's questions."""
    return treaty_student(root).forms()


def forms_nonresident_checked(root: Path) -> dict:
    story = treaty_student(root)
    story.answer_the_paper(days_excluded=260)
    return story.check_all()


def forms_spouse_abroad(root: Path) -> dict:
    """The joint return by choice, with a box and a page of our own that says so."""
    return spouse_abroad(root).forms()


def forms_both_from_october(root: Path) -> dict:
    """The same with a First-Year Choice of each: three pages of our own and two Forms 8843."""
    story = both_from_october(root)
    story.answer_the_paper(spouse_has_tax_id=False)
    return story.check_all()


def forms_shares(root: Path) -> dict:
    """Shares from an employer: a page about their cost, and a row with totals that needs a list."""
    return shares_from_an_employer(root).forms()


def forms_savings(root: Path) -> dict:
    """Two banks abroad with so much that Form 8938 has to go along, which TaxFill does not make."""
    return _savings(root).forms()


def _savings(root: Path) -> Forms:
    return banks_abroad(root, SAVINGS)


def steps_savings(root: Path) -> dict:
    return _finished(_savings(root), "file")


def steps_savings_stamped(root: Path) -> dict:
    return _savings(root).steps("file").json()


def forms_without_figures(root: Path) -> dict:
    return Forms(root).forms()


def forms_amend_missing(root: Path) -> dict:
    """The figures are there. What happened after the return was sent is not."""
    story = Forms(root, kind="checkup")
    story.say("us_status", "citizen")
    story.household()
    story.document(W2)
    story.finish()
    return story.forms("amend")


def calculation(root: Path) -> dict:
    return investing(root).get("calculation")


def calculation_nonresident(root: Path) -> dict:
    return treaty_student(root).get("calculation")


def calculation_without_figures(root: Path) -> dict:
    return Forms(root).get("calculation")


def paper_questions(root: Path) -> dict:
    return treaty_student(root).get("paper-questions")


def paper_questions_answered(root: Path) -> dict:
    story = treaty_student(root)
    story.answer_the_paper(days_excluded=260)
    return story.reply("passport_country", state="by_hand").json()


def paper_questions_couple(root: Path) -> dict:
    """What the two Forms 8843 of a couple ask of each."""
    return both_from_october(root).get("paper-questions")


def paper_questions_new(root: Path) -> dict:
    return working(root).get("paper-questions")


def paper_questions_amend(root: Path) -> dict:
    """Why the return changes: a sentence to choose, or one's own."""
    return filed_wrong(root).get("paper-questions?goal=amend")


def steps_refund(root: Path) -> dict:
    return _finished(working(root), "file")


def steps_owed(root: Path) -> dict:
    return _finished(investing(root), "file", deposit=False)


def steps_nonresident(root: Path) -> dict:
    return _finished(student(root), "file", state=None, foreign=True, deposit=False)


def steps_amend(root: Path) -> dict:
    return _finished(filed_wrong(root), "amend")


def steps_with_form_w7(root: Path) -> dict:
    story = spouse_abroad(root)
    story.answer_the_paper(spouse_has_tax_id=False)
    story.export(story.check_all())
    return story.steps("file").json()


def steps_too_early(root: Path) -> dict:
    story = both_from_october(root)
    story.answer_the_paper()
    story.export(story.check_all())
    return story.steps("file").json()


def steps_stamped(root: Path) -> dict:
    return working(root).steps("file").json()


def steps_compare(root: Path) -> dict:
    return filed_wrong(root).steps("compare").json()


def history(root: Path) -> list:
    """Each kind, one of another year, and one that cannot be read. Of the same day, so by year and folder."""
    client = client_for(root, today=lambda: TODAY)
    new = working(root, client)
    view = new.forms()
    new.mark(view, items(view)[:2])
    new.export(new.forms())
    story = with_a_w2_left_out(root, client=client)
    story.history(**{**SENT, "refund_received": "2105", "irs_changed": True, "payments": [BILL_PAID], **BILL})
    filed_wrong(root, "amend", client)
    client.post("/api/returns", json={"year": 2023, "kind": "new"}, headers=WRITE)
    broken = filed_wrong(root, client=client)
    (root / "2025" / "returns" / "checkup-2" / "filed.json").write_text("{", encoding="utf-8")
    assert broken.send("GET", "filed").status_code == 409
    rows = client.get("/api/history").json()
    return sorted(rows, key=lambda row: (-row["return"]["year"], row["return"]["return_id"]))


def steps_shares(root: Path) -> dict:
    return _finished(shares_from_an_employer(root), "file")


def _finished(story: Forms, goal: str, **said) -> dict:
    story.answer_the_paper(goal)
    view = story.check_all(goal)
    story.export(view)
    return story.steps(goal, **said).json()


STORIES = (
    forms_new, forms_new_checked, forms_new_changed, forms_compare, forms_amend, forms_nonresident, forms_nonresident_checked,
    forms_spouse_abroad, forms_both_from_october, forms_shares, forms_savings, steps_savings, steps_savings_stamped,
    forms_without_figures, forms_amend_missing, calculation, calculation_nonresident,
    calculation_without_figures, paper_questions, paper_questions_answered,
    paper_questions_couple, paper_questions_new, paper_questions_amend, steps_refund, steps_shares, steps_owed,
    steps_nonresident, steps_amend, steps_with_form_w7, steps_too_early, steps_stamped, steps_compare, history)


def answer(story, folder: Path) -> dict:
    """The answer, its random ids and revisions numbered in the order they appear, and its times on one day."""
    seen: dict[str, str] = {}

    def number(found: re.Match) -> str:
        return seen.setdefault(found[0], f"{found[1]}{len(seen) + 1:0{len(found[2])}x}")

    text = json.dumps(story(folder / "ws"), ensure_ascii=False)
    text = re.sub(r'"\d{4}-\d\d-\d\dT[^"]+"', '"2026-12-22T10:00:00+00:00"', text)
    return json.loads(re.sub(r"\b(d_|r_|)([0-9a-f]{64}|(?<=r_)[0-9a-f]{24}|(?<=d_)[0-9a-f]{16})\b", number, text))


@pytest.mark.parametrize("story", STORIES, ids=lambda s: s.__name__)
def test_the_pages_fixture_is_what_the_route_answers(story, tmp_path):
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    forms(working(tmp_path / "try"))  # skipped without the blanks
    saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(saved) == {s.__name__ for s in STORIES}
    assert answer(story, tmp_path) == saved[story.__name__], "write the fixtures again (see the top of this file)"


def test_the_fixtures_show_what_their_names_say():
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    text = FIXTURE.read_text(encoding="utf-8")
    assert not [secret for secret in SECRETS if secret in text] and WRITE["Origin"] not in text
    saved = json.loads(text)
    states = {name: {c["state"] for cells in view["cells"].values() for c in cells} for name, view in saved.items()
              if name.startswith("forms_")}
    assert states["forms_new"] == {"open", "checked", "waits", "follows"}
    assert states["forms_new_checked"] <= {"checked", "follows"} and "changed" in states["forms_new_changed"]
    assert len(saved["forms_new"]["sheets"]) == 8 and saved["forms_new"]["stamp"][0] == "not_checked"
    assert [s["key"] for s in saved["forms_amend"]["sheets"]] == ["f1040x", "f1040"] and saved["forms_amend"]["explanation"]["text"]
    assert {c["filed"]["difference"] for c in saved["forms_compare"]["cells"]["f1040"] if c["line"] == "25a"} == {"600.00"}
    assert [s["code"] for s in saved["forms_nonresident"]["statements"]] == ["treaty_wages", "status_changes", "visa_types"]
    assert saved["forms_without_figures"]["sheets"] == saved["forms_amend_missing"]["sheets"] == []
    assert saved["forms_without_figures"]["elsewhere"] and {p["kind"] for p in saved["forms_amend_missing"]["problems"]} == {"amendment"}
    asked = [q for name, view in saved.items() if name.startswith("paper_") for q in view["questions"]]
    assert {q["control"] for q in asked} == {"yes_no", "country", "rows", "date", "text", "number"}
    assert {q["state"] for q in asked} == {"open", "answered", "by_hand"} and any(q["options"] for q in asked)
    parts = {name: {s["code"] for part in ("sign", "assemble", "pay", "mail", "keep", "dates") for s in view[part]}
             for name, view in saved.items() if name.startswith("steps_")}
    assert "refund_deposit" in parts["steps_refund"] and "pay_online" in parts["steps_owed"]
    assert "follow_amendment" in parts["steps_amend"] and "finish_first" in parts["steps_stamped"]
    assert "efile_lots" in parts["steps_shares"] and [s["code"] for s in saved["forms_shares"]["statements"]] == ["share_cost"]
    assert "list_of_lots" in {entry["code"] for entry in saved["forms_shares"]["by_hand"]}
    assert parts["steps_compare"] == {"not_for_filing"}
    rows = {row["return"]["return_id"]: row for row in saved["history"] if row["return"]["year"] == 2025}
    assert {row["return"]["kind"] for row in saved["history"]} == {"new", "checkup", "amend"}
    assert [name for name, row in rows.items() if row["problems"]] == ["checkup-2"]
    assert {e["code"] for row in saved["history"] for e in row["events"]} == {"made", "changed", "checked", "exported", "sent", "paid"}
    assert date.fromisoformat(next(e["at"] for e in rows["checkup-1"]["events"] if e["code"] == "sent")[:10]) == date(2026, 4, 10)


if __name__ == "__main__" and "--write" in sys.argv:
    out = []
    for story in STORIES:
        with tempfile.TemporaryDirectory() as folder:
            out.append(f"{json.dumps(story.__name__)}: {json.dumps(answer(story, Path(folder)), ensure_ascii=False)}")
    FIXTURE.write_text("{\n" + ",\n".join(out) + "\n}\n", encoding="utf-8")
