"""The filed return as it is stored: three kinds of a line, one revision, and nothing that names a person. Invented data."""
from __future__ import annotations

import json
import os
import stat
from datetime import date
from decimal import Decimal

import pytest

from taxfill_core.checkup import FilingHistory
from taxfill_core.entered_documents import create_document, delete_document
from taxfill_core.filed_return import (
    ADJUSTED_LINES,
    FILED_CODES,
    FiledReturnError,
    History,
    as_filed,
    delete_filed_return,
    from_reading,
    load_filed_return,
    read_filed,
    read_history,
    save_filed_return,
    save_history,
    to_confirm,
)
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import FiledBox, FiledForm, FiledLine, FiledReturn, filed_from_entries
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError

SECRET, SSN = "ZZ-secret-ZZ", "999-88-4586"


@pytest.fixture
def ws(tmp_path):
    return Workspace.open(tmp_path, 2025)


def amount(text, **more):
    return {"state": "amount", "amount": text, "how": "typed", **more}


def typed(lines=None, form="1040", **more):
    key = {"1040": "f1040", "1040-NR": "f1040nr"}.get(form, "f1040")
    return {"form": form, "filing_status": "single", "lines": {key: lines or {"1a": amount("68,000")}}, **more}


def refused(raw):
    with pytest.raises(FiledReturnError) as caught:
        read_filed(raw, 2025)
    text = json.dumps(caught.value.problems) + str(caught.value)
    assert SECRET not in text and SSN not in text
    assert {p["code"] for p in caught.value.problems} <= FILED_CODES
    return caught.value.problems


# ── the lines ────────────────────────────────────────────────────────────────
def test_a_line_is_an_amount_or_blank_or_unknown():
    saved = read_filed(typed({
        "1a": amount("68,000"), "2b": {"state": "blank"}, "25a": {"state": "unread", "how": "field"}}), 2025)
    filed = as_filed(saved, 2025)
    form = filed.forms["f1040"]
    assert filed.ok and (filed.form, filed.filing_status) == ("1040", "single")
    assert {n: line.amount for n, line in form.lines.items()} == {"1a": 68000, "2b": None}
    # Not read and never looked at: neither is 0, and neither is blank.
    money = {f.line for f in federal_pack("f1040", 2025).fields if f.type == "money"}
    assert set(form.unread) == money - {"1a", "2b"} and "25a" in form.unread


def test_a_line_to_confirm_counts_once_it_is_confirmed():
    lines = {"1a": amount("68,000", how="position", page=1), "25a": amount("6,200", how="field", confirm=True),
             "2b": {"state": "blank", "how": "position"}, "24": amount("100", how="typed", confirm=True)}
    saved = read_filed(typed(lines, confirmed={"f1040": ["1a", "24", "33", SECRET]}), 2025)
    assert saved.confirmed == {"f1040": ["1a"]}                 # only what is there and has to be confirmed
    assert to_confirm(saved) == [("f1040", "2b"), ("f1040", "25a")]
    form = as_filed(saved, 2025).forms["f1040"]
    assert set(form.lines) == {"1a", "24"} and {"2b", "25a"} <= set(form.unread)
    assert not any(line.confirm for line in form.lines.values())
    draft = as_filed(saved, 2025, unconfirmed=True).forms["f1040"]
    assert {n for n, line in draft.lines.items() if line.confirm} == {"2b", "25a"}


def test_a_filing_status_read_from_an_unconfirmed_box_does_not_count():
    box = {"checked": True, "how": "position", "page": 1}
    raw = typed(boxes={"f1040": {"filing_status.single": box, "filing_status.mfj": {**box, "checked": False}}})
    saved = read_filed(raw, 2025)
    assert to_confirm(saved) == [("f1040", "filing_status.single")]
    found = as_filed(saved, 2025)
    assert found.filing_status is None and "filing_status_missing" in {p.code for p in found.problems}
    saved = read_filed({**raw, "confirmed": {"f1040": ["filing_status.single"]}}, 2025)
    assert to_confirm(saved) == [] and as_filed(saved, 2025).filing_status == "single"
    # Another status chosen by hand is the person's own, so the box behind the reading does not matter.
    assert to_confirm(read_filed({**raw, "filing_status": "head_of_household"}, 2025)) == []


def test_a_reading_keeps_its_three_kinds_and_its_cents():
    read = FiledReturn(ok=True, form="1040", year=2025, filing_status="mfj", copies={"f1040": [FiledForm()]}, forms={
        "f1040": FiledForm(
            lines={"1a": FiledLine(raw="52,300.49", amount=52300, page=1, how="field"), "2b": FiledLine(raw="", page=1, how="field"),
                   "name.first": FiledLine(raw=SECRET, page=1, how="field"),
                   "25a": FiledLine(raw="6,2OO", page=2, how="position", confirm=True)},
            boxes={"filing_status.mfj": FiledBox(checked=True, page=1, how="field")}, unread=["37", "12c"])})
    saved = from_reading(read)
    lines = saved.lines["f1040"]
    assert (lines["1a"].state, lines["1a"].amount) == ("amount", "52300.49") and lines["2b"].state == "blank"
    assert lines["25a"].state == lines["37"].state == lines["24"].state == "unread"
    assert saved.boxes["f1040"]["12c"].checked is None and saved.filing_status == "married_filing_jointly"
    assert saved.copies == ["f1040"] and SECRET not in saved.model_dump_json()
    again = read_filed(saved.model_dump(mode="json"), 2025)     # what a page sends back is what it got
    assert again == saved and as_filed(again, 2025).forms["f1040"].lines["1a"].amount == 52300
    assert "cents" in {p.code for p in as_filed(again, 2025).problems}


@pytest.mark.parametrize("text, stored", [("68,000", "68000.00"), ("$1,204.5", "1204.50"), ("(3,000)", "-3000.00"),
                                          ("-3000", "-3000.00"), ("６８，０００", "68000.00"), ("-0-", "0.00")])
def test_amounts_as_people_type_them(text, stored):
    assert read_filed(typed({"7a": amount(text)}), 2025).lines["f1040"]["7a"].amount == stored


def test_every_wrong_entry_is_named_at_once_and_no_value_is():
    found = refused({**typed({"1a": amount("sixty"), "2b": amount(SSN.replace("-", "")), SECRET: amount("1"), "24": amount("1"),
                              "9": {"state": "blank", "amount": "5"}}), "filing_status": SECRET})
    assert {(p["code"], p["params"].get("line")) for p in found} == {
        ("not_an_amount", "1a"), ("amount_too_large", "2b"), ("unknown_line", "?"), ("not_an_amount", "9"),
        ("unknown_filing_status", None)}


@pytest.mark.parametrize("change, code", [
    ({"form": "1040-SR"}, "unknown_form"), ({"form": SECRET}, "unknown_form"), ({"form": []}, "unknown_form"),
    ({"form": {}}, "unknown_form"), ({"form": [[1]]}, "unknown_form"), ({"form": None}, "unknown_form"), ({"lines": {SECRET: {}}}, "unknown_form"),
    ({"lines": {"f1040": {"1a": {"state": "blank"}}}}, "nothing_entered"), ({"lines": {}}, "nothing_entered"),
    ({"lines": {"f1040": {"1a": amount("1")}, "f1040nr": {"1a": amount("1")}}}, "two_returns"),
    ({"lines": [SECRET]}, "invalid"), ({"boxes": {"f1040": [SECRET]}}, "invalid"), ({"copies": [SECRET]}, "invalid"),
    ({"boxes": {"f1040": {SECRET: {"checked": True}}}}, "unknown_line"),
    ({"boxes": {"f1040": {"12c": {"checked": SECRET}}}}, "invalid"),
    ({"confirmed": {"f1040": SECRET}}, "invalid"),
    ({"form": "1040-NR", "filing_status": "head_of_household", "lines": {"f1040nr": {"1a": amount("1")}}}, "unknown_filing_status"),
])
def test_what_cannot_be_stored(change, code):
    assert code in {p["code"] for p in refused({**typed(), **change})}


# ── the history ──────────────────────────────────────────────────────────────
def test_the_history_becomes_the_engines():
    said = read_history({
        "filed_on": "2026-04-10", "extended": False, "refund_received": "1,204.50", "irs_changed": True,
        "payments": [{"kind": "with_return", "amount": "215", "paid_on": "2026-04-10"}],
        "irs_adjusted": {"total_tax": "6,000", "overpaid": "200", "columns": {"1": "-12", "2": "0"}},
        "fica_parts": {"d_0123456789abcdef": {"social_security": "10.55", "medicare": "2"}},
        "fica_repaid": {"d_0123456789abcdef": "3.05"}})
    facts = said.facts()
    assert (facts.filed_on, facts.refund_received, facts.payments[0].amount) == (date(2026, 4, 10), 1205, 215)
    assert facts.amended_before is None                           # not answered stays not answered
    assert (facts.irs_adjusted.overpaid, facts.irs_adjusted.columns) == (200, None)   # half a column is no column
    assert facts.fica_repaid == {"d_0123456789abcdef": Decimal("3.05")}
    whole = read_history({"irs_adjusted": {"owed": "0", "columns": dict.fromkeys(ADJUSTED_LINES, "1")}}).facts()
    assert set(whole.irs_adjusted.columns) == set(ADJUSTED_LINES)
    typed = read_history({"irs_adjusted": {"total_tax": "13,345", "total_payments": "11,400", "owed": "4,050"}}).facts()
    assert (typed.irs_adjusted.overpaid, typed.irs_adjusted.owed) == (None, 4050)    # as the paper has it, and what it has not
    assert read_history({}).facts().payments is None and read_history({"payments": []}).facts().payments == []
    for answer in ("extended", "irs_changed", "amended_before", "spouse_filed", "joint_statement"):
        assert [getattr(read_history({answer: v}).facts(), answer) for v in (True, False, None)] == [True, False, None]
    assert set(History.model_fields) == set(FilingHistory.model_fields)     # nothing the engine asks for is lost on the way


@pytest.mark.parametrize("raw, field", [
    ({"filed_on": "2026-02-30"}, "history.filed_on"), ({"refund_received": 5}, "history.refund_received"),
    ({"refund_received": "-5"}, "history.refund_received"), ({"refund_received": "6800,00"}, "history.refund_received"),
    ({SECRET: 1}, "history.*"), ({"fica_repaid": {SECRET: "1"}}, "history.fica_repaid.*.[key]"),
    ({"payments": [{"kind": "x", "amount": "1", "paid_on": "2026-01-01"}]}, "history.payments.0.kind"),
    # No payment has more interest in it than it is.
    ({"payments": [{"kind": "after_filing", "amount": "540.87", "paid_on": "2026-05-01", "interest": "540.88"}]},
     "history.payments.0.interest"),
    ({"irs_adjusted": {"columns": {"18": "0"}}}, "history.irs_adjusted.columns.*"),   # worked out, never asked
    ([SECRET], "history"),
])
def test_a_wrong_history_names_the_field_only(raw, field):
    with pytest.raises(FiledReturnError) as caught:
        read_history(raw)
    fields = caught.value.problems[0]["params"]["fields"]
    assert any(f.startswith(field.partition(".*")[0]) for f in fields) and SECRET not in str(caught.value.problems)


def test_a_tax_id_is_no_amount_of_the_history_either(ws):
    number, document = SSN.replace("-", ""), "d_0123456789abcdef"
    for raw, field in [
        ({"refund_received": number}, "refund_received"),
        ({"payments": [{"kind": "after_filing", "amount": number, "paid_on": "2026-05-01", "interest": number}]}, "payments.0.amount"),
        ({"irs_adjusted": {"total_tax": f"{number}.00"}}, "irs_adjusted.total_tax"),
        ({"irs_adjusted": {"columns": {"1": f"-{number}"}}}, "irs_adjusted.columns.1"),
        ({"fica_parts": {document: {"social_security": number, "medicare": "1"}}}, "fica_parts.*.social_security"),
        ({"fica_repaid": {document: "999,884,586"}}, "fica_repaid.*"),
    ]:
        with pytest.raises(FiledReturnError) as caught:
            save_history(ws, raw, revision="")
        assert f"history.{field}" in caught.value.problems[0]["params"]["fields"] and "4586" not in str(caught.value.problems)
    assert load_filed_return(ws).revision == ""
    assert read_history({"refund_received": "99,999,999.99"}).refund_received == "99999999.99"


@pytest.mark.parametrize("amount, interest, tax, rest", [
    ("540.87", "23.87", 517, 24), ("790.50", "25.50", 765, 26), ("63.40", "63.40", 0, 63), ("600", "0", 600, 0),
    ("600", None, 600, None),        # not answered is not 0, also once it is stored
])
def test_the_interest_in_a_payment(ws, amount, interest, tax, rest):
    """The tax in it is a line of the return and rounded like one. The interest is the rest of the payment's whole dollars."""
    raw = {"payments": [{"kind": "after_filing", "amount": amount, "paid_on": "2026-05-01", "interest": interest}]}
    save_history(ws, raw, revision="", today=date(2026, 12, 22))
    paid, = load_filed_return(ws).history.facts().payments
    assert (paid.tax, paid.interest, paid.amount) == (tax, rest, tax + (rest or 0))


@pytest.mark.parametrize("day, fits", [
    ("2026-01-01", True), ("2026-12-22", True), ("2026-12-23", False), ("2025-12-31", False), ("2062-04-10", False),
    ("9999-12-31", False),
])
def test_a_payment_on_a_day_that_cannot_be_is_refused(ws, day, fits):
    raw = {"payments": [{"kind": "with_return", "amount": "5", "paid_on": "2026-04-10"},
                        {"kind": "after_filing", "amount": "600", "paid_on": day}]}
    if fits:
        save_history(ws, raw, revision="", today=date(2026, 12, 22))
        return
    with pytest.raises(FiledReturnError) as caught:
        save_history(ws, raw, revision="", today=date(2026, 12, 22))
    assert caught.value.problems == [{"code": "invalid", "params": {"fields": ["history.payments.1.paid_on"]}}]
    assert load_filed_return(ws).revision == ""
    read_history(raw)  # one that is stored already can still be read, and corrected


def test_amounts_about_a_document_go_with_it(ws):
    first, second = (create_document(ws, kind="W-2", payer=name, boxes={"1": "100", "4": "6.20"}).id for name in ("One", "Two"))
    split = {"social_security": "1", "medicare": "1"}
    saved = save_history(ws, {"amended_before": False, "fica_parts": {first: split, second: split, "d_0123456789abcdef": split},
                              "fica_repaid": {first: "3", "d_0123456789abcdef": "4"}}, revision="")
    assert set(saved.history.fica_parts) == {first, second} and set(saved.history.fica_repaid) == {first}
    delete_document(ws, first)
    left = load_filed_return(ws).history
    assert set(left.fica_parts) == {second} and left.fica_repaid == {} and left.amended_before is False
    assert first not in ws.filed_path.read_text(encoding="utf-8")
    # A file nobody can read does not keep a document from being deleted, and is not touched.
    ws.filed_path.write_text("{", encoding="utf-8")
    delete_document(ws, second)
    assert ws.entered_ids() == [] and ws.filed_path.read_text(encoding="utf-8") == "{"


# ── the store ────────────────────────────────────────────────────────────────
def test_lines_and_history_share_one_revision(ws):
    empty = load_filed_return(ws)
    assert (empty.revision, empty.filed) == ("", None)
    first = save_filed_return(ws, typed(), revision="")
    second = save_history(ws, {"amended_before": False}, revision=first.revision)
    assert second.filed == first.filed and second.history.amended_before is False
    with pytest.raises(WorkspaceConflictError):
        save_filed_return(ws, typed({"1a": amount("1")}), revision=first.revision)
    with pytest.raises(WorkspaceConflictError):
        save_history(ws, {}, revision="")
    third = save_filed_return(ws, typed({"1a": amount("70,000")}), revision=second.revision)
    assert load_filed_return(ws) == third and third.history.amended_before is False
    if os.name == "posix":
        assert stat.S_IMODE(ws.filed_path.stat().st_mode) == 0o600
    assert delete_filed_return(ws) and not ws.filed_path.exists() and not delete_filed_return(ws)


def test_a_refused_change_keeps_what_was_stored(ws):
    first = save_filed_return(ws, typed(), revision="")
    with pytest.raises(FiledReturnError):
        save_filed_return(ws, typed({"1a": amount(SECRET)}), revision=first.revision)
    assert load_filed_return(ws) == first


@pytest.mark.parametrize("text", ["{", "[1]", '{"schema": 1, "filed": {"form": "1040"}}', '{"schema": 1, "history": 5}',
                                  '{"schema": 1, "filed": {"form": "1040", "lines": {"f1040": {"1a": {"state": "amount"}}}}}'])
def test_a_damaged_file_is_said_and_can_be_deleted(ws, text):
    ws.filed_path.write_text(text, encoding="utf-8")
    for call in (lambda: load_filed_return(ws), lambda: save_history(ws, {}, revision=ws.filed_revision())):
        with pytest.raises(FiledReturnError) as caught:
            call()
        assert caught.value.problems == [{"code": "filed_damaged", "params": {}}]
    assert delete_filed_return(ws) and load_filed_return(ws).filed is None


def test_a_file_that_cannot_be_opened_is_a_damaged_one(ws):
    ws.filed_path.mkdir()
    with pytest.raises(FiledReturnError) as caught:
        load_filed_return(ws)
    assert caught.value.problems == [{"code": "filed_damaged", "params": {}}]
    with pytest.raises(WorkspaceConflictError):  # it is there, so whoever saw no file does not write over it
        ws.save_filed({}, expected_revision="")
    delete_document(ws, create_document(ws, kind="W-2", boxes={"1": "68000"}).id)  # it stands in nobody's way
    assert delete_filed_return(ws) and load_filed_return(ws).filed is None


def test_a_file_of_a_newer_program_is_not_touched(ws):
    ws.filed_path.write_text('{"schema": 99}', encoding="utf-8")
    for call in (lambda: load_filed_return(ws), lambda: save_filed_return(ws, typed(), revision=ws.filed_revision())):
        with pytest.raises(WorkspaceVersionError):
            call()
    assert ws.filed_path.read_text(encoding="utf-8") == '{"schema": 99}'


@pytest.mark.skipif(os.name != "posix", reason="links need rights on Windows")
def test_a_link_is_neither_read_nor_written(ws, tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    ws.filed_path.symlink_to(target)
    with pytest.raises(FiledReturnError):
        load_filed_return(ws)
    with pytest.raises(ValueError):
        ws.save_filed({}, expected_revision=ws.filed_revision())
    assert target.read_text(encoding="utf-8") == "{}"


def test_a_purge_removes_it_with_what_a_killed_write_left(ws):
    save_filed_return(ws, typed(), revision="")
    (ws.root / ".filed.json.4242.tmp").write_text("68000", encoding="utf-8")
    ws.purge_return()
    left = [p for p in ws.root.parent.rglob("*") if p.is_file() and b"68000" in p.read_bytes()]
    assert not ws.filed_path.exists() and left == []


def test_typed_lines_are_the_readers(ws):
    ours = as_filed(read_filed(typed({"1a": amount("68,000"), "24": amount("6,415")}), 2025), 2025)
    theirs = filed_from_entries("1040", {"1a": "68,000", "24": "6,415"}, filing_status="single")
    assert {n: line.amount for n, line in ours.forms["f1040"].lines.items()} == {
        n: line.amount for n, line in theirs.forms["f1040"].lines.items()}
