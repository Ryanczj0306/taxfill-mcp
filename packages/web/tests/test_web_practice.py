"""The practice run against figures worked by hand from the published 2025 documents.

The working (single, one W-2, nothing else on the return):

    Wages, W-2 box 1 -> lines 1a, 1z, 9, 11a, 11b                                   68,000
    Standard deduction, single, 2025 Form 1040 line 12e -> line 14                  15,750
    Taxable income, line 15 = 68,000 - 15,750                                       52,250
    Tax, line 16: under 100,000, so the 2025 Tax Table. The row is "at least 52,250 but less than 52,300" and the
    table gives the tax on the middle of the row, 52,275. Rates for single (Rev. Proc. 2024-40, section 2.01):
        10% of the first 11,925                              1,192.50
        12% of 11,925 to 48,475 = 12% x 36,550               4,386.00
        22% of 48,475 to 52,275 = 22% x 3,800                  836.00
                                                             6,414.50, 50 cents rounds up -> 6,415
    No credits or other taxes -> lines 18, 22, 24                                    6,415
    As filed:   withheld 6,200;  6,415 - 6,200 = 215 owed      (line 37)
    From the W-2: withheld 6,800;  6,800 - 6,415 = 385 refund  (lines 34 and 35a)
    From owing 215 to getting 385 back is 600, which is also 6,800 - 6,200.

    Residency: 350 + 345/3 + 340/6 = 350 + 115 + 56 2/3 = 521 2/3 days, over 183, and 350 days in 2025, over 31.
"""

from __future__ import annotations

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from taxfill_core.discovery import load_form_pack
from taxfill_core.knowledge import form_line_entry
from taxfill_core.verify import relations
from taxfill_web.practice import practice_run

# line: (as filed, recomputed, difference)
BY_HAND = {
    "1a": ("68000.00", "68000.00", "0.00"),
    "1z": ("68000.00", "68000.00", "0.00"),
    "9": ("68000.00", "68000.00", "0.00"),
    "11a": ("68000.00", "68000.00", "0.00"),
    "11b": ("68000.00", "68000.00", "0.00"),
    "12e": ("15750.00", "15750.00", "0.00"),
    "14": ("15750.00", "15750.00", "0.00"),
    "15": ("52250.00", "52250.00", "0.00"),
    "16": ("6415.00", "6415.00", "0.00"),
    "18": ("6415.00", "6415.00", "0.00"),
    "22": ("6415.00", "6415.00", "0.00"),
    "24": ("6415.00", "6415.00", "0.00"),
    "25a": ("6200.00", "6800.00", "600.00"),
    "25d": ("6200.00", "6800.00", "600.00"),
    "33": ("6200.00", "6800.00", "600.00"),
    "34": ("0.00", "385.00", "385.00"),
    "35a": ("0.00", "385.00", "385.00"),
    "37": ("215.00", "0.00", "-215.00"),
}


@pytest.fixture(scope="module")
def run() -> dict:
    return practice_run()


@pytest.fixture(scope="module")
def pack():
    return load_form_pack("f1040", 2025, "federal")


def test_every_line_matches_the_hand_working(run):
    got = {row["line"]: (row["as_filed"], row["recomputed"], row["difference"]) for row in run["lines"]}
    assert got == BY_HAND
    assert list(got) == list(BY_HAND)  # the order of the form


def test_totals_and_finding(run):
    assert run["totals"] == {
        "federal_only": True,
        "as_filed": {"kind": "owed", "amount": "215.00"},
        "recomputed": {"kind": "refund", "amount": "385.00"},
        "difference": "600.00",
    }
    assert run["findings"] == [{"code": "withholding_mismatch", "line": "25a", "document_id": "w2-1", "box": "2"}]


def test_identity(run):
    assert run["identity"]["answers"] == [
        {"id": "status_2025", "value": "h1b"},
        {"id": "status_2024", "value": "h1b"},
        {"id": "status_2023", "value": "h1b"},
        {"id": "first_entry_year", "value": 2017},
        {"id": "days_2025", "value": 350},
        {"id": "days_2024", "value": 345},
        {"id": "days_2023", "value": 340},
    ]
    result = dict(run["identity"]["result"])
    citations = result.pop("citations")
    assert result == {
        "status": "resident",
        "return_form": "1040",
        "definitive": True,
        "reason_codes": ["substantial_presence_met"],
    }
    assert any(c["url"].endswith("/substantial-presence-test") for c in citations)


def test_no_figures_when_residency_is_not_settled(monkeypatch):
    monkeypatch.setattr("taxfill_web.practice.classify_person", lambda *a, **k: None)
    with pytest.raises(RuntimeError):
        practice_run()


def test_shape_is_the_contracts(run):
    assert list(run) == ["synthetic", "year", "person", "identity", "documents", "lines", "totals", "findings"]
    assert (run["synthetic"], run["year"], run["person"]) == (True, 2025, {"name": "Alex Sample"})
    assert run["documents"] == [
        {
            "id": "w2-1",
            "type": "W-2",
            "issuer": "Example Employer LLC",
            "boxes": [{"box": "1", "amount": "68000.00"}, {"box": "2", "amount": "6800.00"}],
        }
    ]
    extra = {"document": {"document_id", "box"}, "calculation": {"formula"}, "law": set()}
    for row in run["lines"]:
        assert set(row) == {"line", "key", "as_filed", "recomputed", "difference", "source"}
        source = row["source"]
        assert set(source) == {"kind", "citations"} | extra[source["kind"]]
        assert source["citations"]
        for citation in source["citations"]:
            assert set(citation) == {"title", "url"}
            assert citation["title"] and citation["url"].startswith("https://www.irs.gov/")
        for column in ("as_filed", "recomputed", "difference"):
            assert re.fullmatch(r"-?\d+\.\d\d", row[column])
    sources = {row["line"]: row["source"] for row in run["lines"]}
    assert (sources["1a"]["document_id"], sources["1a"]["box"]) == ("w2-1", "1")
    assert (sources["25a"]["document_id"], sources["25a"]["box"]) == ("w2-1", "2")
    assert sources["12e"]["kind"] == "law"


def test_each_formula_gives_its_line(run):
    """What the page shows under "how was this worked out" leads to the number beside it, in both columns."""
    ops = set()
    for column in ("as_filed", "recomputed"):
        seen: dict[str, Decimal] = {}
        for row in run["lines"]:
            amount = Decimal(row[column])
            formula = row["source"].get("formula")
            if formula:
                (op,) = {step["op"] for step in formula}
                reads = [seen[step["line"]] for step in formula]  # only lines already shown
                ops.add(op)
                if op == "copy":
                    assert reads == [amount]
                elif op == "subtract":
                    first, second = reads
                    assert amount == max(Decimal(0), first - second)
                else:
                    assert (op, row["line"], [step["line"] for step in formula]) == ("tax_table", "16", ["15"])
            seen[row["line"]] = amount
    assert ops == {"copy", "subtract", "tax_table"}


def test_lines_are_those_printed_on_the_2025_form(run, pack):
    money = {field.line for field in pack.fields if field.type == "money"}
    assert {row["line"] for row in run["lines"]} <= money
    # The knowledge file records these designators from the printed face, apart from the form pack.
    recorded = {"wages": "wages", "agi": "agi", "standard_deduction": "deduction", "taxable_income": "taxable_income",
                "tax": "tax", "tax_before_credits": "tax_before_credits", "tax_after_credits": "tax_after_credits",
                "total_tax": "total_tax", "total_withholding": "withholding", "total_payments": "total_payments",
                "overpaid": "overpaid", "refund": "refund", "amount_owed": "amount_owed"}
    by_key = {row["key"]: row["line"] for row in run["lines"]}
    assert len(by_key) == len(run["lines"])
    for key, name in recorded.items():
        assert by_key[key] == form_line_entry(2025, f"f1040.{name}").line


@pytest.mark.parametrize("column", ["as_filed", "recomputed"])
def test_columns_satisfy_every_relation_on_the_form(run, pack, column):
    checks = relations(pack, {row["line"]: Decimal(row[column]) for row in run["lines"]})
    assert checks
    assert [c.detail for c in checks if c.status != "PASS"] == []


# An audit hook cannot be removed, so it records only while this is a list.
_writes: list[str] | None = None


def _record_writes(event: str, args: tuple) -> None:
    if _writes is None:
        return
    if event == "open":
        path, mode, flags = args
        if (isinstance(mode, str) and set(mode) & set("wax+")) or (isinstance(flags, int) and flags & 0b11):
            _writes.append(f"open {path}")
    elif event in ("os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.link", "os.symlink", "os.truncate",
                   "sqlite3.connect"):
        _writes.append(f"{event} {args}")


def test_route_returns_the_run_and_writes_no_file(run, tmp_path, monkeypatch):
    global _writes
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from taxfill_web.routes.practice import router

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    sys.addaudithook(_record_writes)
    _writes = []
    try:
        (tmp_path / "probe").write_text("x")
        assert len(_writes) == 1  # the hook sees a write
        _writes.clear()
        response = client.get("/api/practice")
        assert _writes == []
    finally:
        _writes = None
    (tmp_path / "probe").unlink()
    assert list(tmp_path.iterdir()) == []
    assert response.status_code == 200
    assert response.json() == run
    assert client.post("/api/practice").status_code == 405


def test_the_frontend_fixture_is_this_output(run):
    """The page's own tests read a saved copy. When this fails, save the new output there and look at the page."""
    fixture = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "practice.fixture.json"
    if not fixture.is_file():
        pytest.skip("the frontend is not in the sdist")
    assert json.loads(fixture.read_text(encoding="utf-8")) == run
