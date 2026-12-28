"""Interest from banks abroad, from the forms to the file and the steps after it: what the pages show is read back from every
file. All data is invented."""
from __future__ import annotations

import io
import re

import pypdfium2 as pdfium
import pytest
from checkup_client import SENT, W2
from forms_client import BANK, BANK_ABROAD, ENTERED, SAVINGS, Forms, banks_abroad, spouse_abroad, student
from pypdf import PdfReader


def read_back(story: Forms, goal: str | None = None) -> tuple[dict, list[str]]:
    """The view of the forms, and the pages of its file, after every amount and word of the view was found in its cell."""
    story.answer_the_paper(goal)
    view = story.check_all(goal)
    made = story.export(view)
    assert made.status_code == 200, made.text
    assert made.headers["X-TaxFill-Stamp"] == "none"
    pdf, start = pdfium.PdfDocument(made.content), 0
    try:
        for sheet in view["sheets"]:
            letters = [_letters(pdf[start + n]) for n in range(sheet["pages"])]
            for cell in view["cells"][sheet["key"]]:
                if cell["kind"] != "box" and cell["page"] is not None:
                    found = "".join(c for c, x, y in letters[cell["page"] - 1] if any(
                        r["left"] <= x <= r["left"] + r["width"] and r["top"] <= y <= r["top"] + r["height"] for r in cell["rects"]))
                    assert _same(cell, found), (sheet["key"], cell["line"], cell["value"], found)
            start += sheet["pages"]
    finally:
        pdf.close()
    pages = [flat(page.extract_text()) for page in PdfReader(io.BytesIO(made.content)).pages]
    for statement in view["statements"]:
        assert any(all(flat(text) in page for text in statement["text"] if "___" not in text) for page in pages[start:]), statement["code"]
    return view, pages


def _letters(page: pdfium.PdfPage) -> list[tuple[str, float, float]]:
    """Each letter with the middle of its box, as parts of the page from its upper left."""
    (width, height), text = page.get_size(), page.get_textpage()
    out = []
    for i in range(text.count_chars()):
        left, bottom, right, top = text.get_charbox(i)
        out.append((text.get_text_range(i, 1), (left + right) / 2 / width, 1 - (bottom + top) / 2 / height))
    return out


def _same(cell: dict, found: str) -> bool:
    if cell["kind"] == "amount":
        digits = re.sub(r"[^\d]", "", found)
        return digits != "" and int(digits) == abs(int(float(cell["value"])))
    return "".join(str(cell["value"]).split()) in "".join(found.split())


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def values(view: dict, sheet: str) -> dict:
    return {cell["line"]: cell["value"] for cell in view["cells"].get(sheet, [])}


def steps_of(story: Forms, goal: str = "file") -> dict[str, dict]:
    after = story.steps(goal).json()
    return {step["code"]: step["params"] for part in ("assemble", "mail", "beside") for step in after[part]}


def test_a_bank_abroad_on_the_forms_and_the_report_beside_them(tmp_path):
    """4,562.56 / 7.129 = 640.00. 276,000 / 6.998 = 39,439.8, rounded up. Form 8938 begins above 50,000."""
    story = banks_abroad(tmp_path)
    story.forms()  # skipped without the blanks
    # The report waits for no page of the return: nothing is checked yet.
    before = story.steps("file").json()
    assert before["stamp"] and [step["code"] for step in before["beside"]] == ["fbar"]
    view, _ = read_back(story)
    found = values(view, "sched_b")
    assert (found["interest_1.payer"], found["interest_1.amount"], found["4"], found["7b"]) == (
        "Example Bank of Hangzhou (China)", "640.00", "640.00", "China")
    assert values(view, "f1040")["2b"] == "640.00"
    assert [entry["code"] for entry in view["by_hand"] if entry["needed"]] == ["signature"]
    steps = steps_of(story)
    assert "form_8938" not in steps and "fbar" in steps["leave_out"]["what"]
    assert steps["fbar"]["accounts"] == [{"person": "taxpayer", "total": "39440.00", "accounts": [
        {"bank": "Example Bank of Hangzhou", "country": "CN", "amount": "39440.00", "until": None}]}]
    assert (steps["fbar"]["date"], steps["fbar"]["until"], steps["fbar"]["each"]) == ("2026-04-15", "2026-10-15", False)


def test_form_8938_has_to_be_added_before_the_file_is_one_to_send(tmp_path):
    """7,129 / 7.129 = 1,000.00 and 87,133 / 87.133 = 1,000.00. On December 31: 420,000 / 6.998 = 60,017.1 and 1,700,000 / 89.854 =
    18,919.6; the highest of the second bank, 1,800,000 / 89.854 = 20,032.5. Each is rounded up."""
    story = banks_abroad(tmp_path, SAVINGS)
    story.answer_the_paper()
    view = story.check_all()
    # The page of the figures names it too, long before the paper.
    due = [n["params"] for n in story.get("calculation")["computed"]["notes"] if n["code"] == "form_8938_due"]
    assert [(d["year_end"], d["highest"]) for d in due] == [("78938.00", "80051.00")]
    # Whoever does not say that the form will be added has a draft.
    assert story.export(view, acknowledged=[]).headers["X-TaxFill-Stamp"] == "by_hand_open"
    view, _ = read_back(story)
    assert "form_8938" in [entry["code"] for entry in view["by_hand"] if entry["needed"]]
    assert values(view, "sched_b")["7b"] == "China, India"
    steps = steps_of(story)
    assert steps["form_8938"] == {
        "year": 2025, "sequence": "938", "highest": "80051.00", "year_end": "78938.00", "at_least": False,
        "url": "https://www.irs.gov/pub/irs-prior/f8938--2021.pdf", "instructions": "https://www.irs.gov/pub/irs-prior/i8938--2021.pdf"}
    assert [entry["code"] for entry in steps["stack"]["by_hand"]] == ["form_8938"]


def test_more_banks_than_rows_and_more_countries_than_line_7b_has_room_for(tmp_path):
    """Sixteen banks with 100 dollars each: the last row has 14 to 16, and a page of our own names them."""
    countries = ["CH", "LI", "KR", "SG", "UY", "PT", "NZ", "ZA", "BA", "TT", "SA", "CR", "DO", "LK", "AE", "PG"]
    banks = [(f"Example Bank {n}", {"country": code, "currency": "USD", "interest": "100", "highest_balance": "2000"})
             for n, code in enumerate(countries, 1)]
    view, pages = read_back(banks_abroad(tmp_path, banks))
    found = values(view, "sched_b")
    assert (found["interest_13.amount"], found["interest_14.payer"], found["interest_14.amount"], found["2"]) == (
        "100.00", "See attached statement", "300.00", "1600.00")
    assert found["7b"] == "See attached statement"
    more, where = view["statements"]
    assert (more["code"], more["params"], more["text"][-1]) == ("more_payers", {"count": 3}, "Total: $300.00")
    assert (where["code"], where["params"]) == ("foreign_accounts", {"count": 16})
    assert "Example Bank 16 (Papua New Guinea): $100.00" in pages[-2] and "Papua New Guinea" in pages[-1]


def test_the_amended_return_says_why(tmp_path):
    """The numbers of test_web_foreign_interest.py: 640 more interest, 132 more tax."""
    from test_web_foreign_interest import SENT as LINES

    story = Forms(tmp_path, kind="checkup")
    story.say("us_status", "citizen")
    story.household()
    story.document(W2)
    story.document(BANK, BANK_ABROAD, payer="Example Bank of Hangzhou")
    story.file(LINES)
    story.finish(**ENTERED)
    story.history(**SENT, refund_received="385", abroad_before="no")
    view, pages = read_back(story, "amend")
    assert [values(view, "f1040x")[line] for line in ("1.original", "1.net_change", "1", "11.net_change", "20")] == ["68000.00", "640.00", "68640.00", "132.00", "132.00"]
    assert {"f1040x", "f1040", "sched_b"} <= {sheet["key"] for sheet in view["sheets"]}
    assert "I left out interest of $640 (4,562.56 CNY at 7.129) from a bank account in China." in view["explanation"]["text"]
    assert "I left out interest of $640" in pages[1]
    assert steps_of(story, "amend")["fbar"]["amended"] is True


def test_no_draft_when_form_8938_was_due_with_the_first_return(tmp_path):
    from test_web_foreign_interest import SENT as LINES

    story = Forms(tmp_path, kind="checkup")
    story.say("us_status", "citizen")
    story.household()
    story.document(W2)
    story.document({**BANK, "highest_balance": "600000", "balance_december_31": "600000"}, BANK_ABROAD, payer="Example Bank")
    story.file(LINES)
    story.finish(**ENTERED)
    for more, code in (({}, "form_8938_unknown"), ({"form_8938_sent": "no"}, "form_8938_left_out")):
        story.history(**SENT, refund_received="385", abroad_before="no", **more)
        assert [reason["code"] for reason in story.ok("POST", "checkup/amendment")["missing"]] == [code]


def test_a_nonresident_has_none_of_it(tmp_path):
    story = student(tmp_path)
    story.document(BANK, BANK_ABROAD, payer="Example Bank of Hangzhou")
    story.finish()
    view, pages = read_back(story)
    assert {"f1040nr", "sched_a_nr", "sched_oi", "f8843"} == {sheet["key"] for sheet in view["sheets"]}
    assert not any("Hangzhou" in page for page in pages)
    assert "foreign_interest_not_taxed_here" in [note["code"] for note in view["notes"]]
    assert story.steps("file").json()["beside"] == []


@pytest.mark.parametrize("owner", ["taxpayer", "spouse"])
def test_a_joint_return_by_choice(owner, tmp_path):
    """The interest of both counts. The report is for citizens and for residents by the usual tests: the spouse abroad sends none
    (31 CFR 1010.350(b)(2))."""
    story = spouse_abroad(tmp_path)
    story.document(BANK, BANK_ABROAD, payer="Example Bank of Hangzhou", owner=owner)
    story.finish(**ENTERED, foreign_accounts_over_10000=False)
    view, _ = read_back(story)
    assert values(view, "f1040")["2b"] == "640.00"
    beside = story.steps("file").json()["beside"]
    if owner == "spouse":
        assert beside == []
        assert values(view, "sched_b")["7a.fincen.no"] is True
    else:
        assert [(a["person"], a["total"]) for a in beside[0]["params"]["accounts"]] == [("taxpayer", "39440.00")]
        assert beside[0]["params"]["each"] is False
