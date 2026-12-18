"""P1-09b (P-041): calc op form_8949, every Form 8949 row, page and copy for TY2023-2026, and Schedule D's inputs.

Every expected figure is worked by hand from the printed Form 8949 columns ("(h) ... Subtract column (e) from column
(d) and combine the result with column (g)"; line 2 "Add the amounts in columns (d), (e), (g), and (h)") and the
instructions quoted in taxfill_core/form_8949.py. All names, payers and numbers are fictitious.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.form_8949 import form_8949
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import relations, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKS = {y: load_pack(REPO_ROOT / f"formpacks/federal/{y}/f8949/pack.yaml") for y in (2023, 2024, 2025, 2026)}
IDENTITY = {"name": "Avery Example", "identifying_number": "999-88-1234"}


def lot(tid: str, acquired: str, proceeds, basis, *, sold: str = "2025-08-15", desc: str = "10 sh SAME",
        reported_on: str = "1099-B", basis_reported: bool | None = True, **extra) -> dict:
    tx = {"id": tid, "source": f"Fictional Brokerage 1099-B, acct ..0001, {tid}", "description": desc,
          "date_acquired": acquired, "date_sold": sold, "proceeds": proceeds, "cost_basis": basis,
          "reported_on": reported_on}
    if reported_on != "none":
        tx["basis_reported_to_irs"] = basis_reported
    tx.update(extra)
    return tx


def s2_transactions(*, keep_t5_t14_on_8949: bool = True) -> list[dict]:
    """Acceptance case S2 (docs/dev/P1-09-INVESTMENT.md), TY2025."""
    txs = [lot("T1", "2025-01-10", "5,000.40", "4800.10", sold="2025-03-05", desc="50 sh FICT"),
           lot("T2", "2025-02-01", "1000.00", "1500.00", sold="2025-06-30", desc="20 sh EXMP")]
    for k in range(3, 15):
        tx = lot(f"T{k}", f"2025-02-{k:02d}", "900.00", "1000.00")
        if k in (3, 4):
            tx["adjustments"] = [{"code": "W", "amount": 100}]
        elif keep_t5_t14_on_8949:
            tx["exception_1"] = False
        txs.append(tx)
    txs += [lot("T15", "2024-08-14", "900.00", "700.00"),
            lot("T16", "2024-08-15", "900.00", "1000.00", reported_term="short"),
            lot("T17", "VARIOUS", "3000.00", "9000.00", sold="2025-11-20", desc="100 sh OLDCO", basis_reported=False,
                term="long"),
            lot("T18", "2010-05-01", "500.00", 0, sold="2025-12-01", desc="Gifted shares ZERO", reported_on="none",
                source="Gift letter from a fictional donor")]
    return txs


def _relations_pass(year: int, lines: dict) -> None:
    checks = relations(PACKS[year], lines)
    assert checks and all(c.status == "PASS" for c in checks), [c.detail for c in checks if c.status != "PASS"]


def _cached_blank(year: int):
    pack = PACKS[year]
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {year} Form 8949 blank is not cached — warm it with fetch_blank({pack.source_url})")
    return path


# ── acceptance case S2: the Form 8949 half ────────────────────────────────────────────────────────────────────────


def test_s2_pages_copies_and_schedule_d_input_exactly_as_the_table():
    r = form_8949(2025, s2_transactions())
    assert r.rows_per_page == 11
    pages = [(p.part, p.box, p.page_of_box, p.pages_of_box, p.form_key, p.transaction_ids, p.totals) for p in r.pages]
    assert pages == [
        # T3-T13: d 11 x 900 = 9,900; e 11 x 1,000 = 11,000; g W 100 + W 100 = 200; h 2 x 0 + 9 x (-100) = -900.
        ("I", "A", 1, 2, "f8949", [f"T{k}" for k in range(3, 14)], {"d": 9_900, "e": 11_000, "g": 200, "h": -900}),
        ("I", "A", 2, 2, "f8949_2", ["T14"], {"d": 900, "e": 1_000, "g": 0, "h": -100}),
        ("II", "E", 1, 1, "f8949", ["T17"], {"d": 3_000, "e": 9_000, "g": 0, "h": -6_000}),
        ("II", "F", 1, 1, "f8949_2", ["T18"], {"d": 500, "e": 0, "g": 0, "h": 500}),
    ]
    assert r.pages[0].codes == ["W"] and r.pages[1].codes == []
    # copies: f8949 = A p1 + E; f8949_2 = A p2 + F
    assert [(c.form_key, c.short_term_box, c.long_term_box) for c in r.copies] == [
        ("f8949", "A", "E"), ("f8949_2", "A", "F")]
    # Schedule D 1a: 5,000.40 + 1,000.00 + 900.00 = 6,900.40 -> 6,900; 4,800.10 + 1,500 + 1,000 = 7,300.10 -> 7,300.
    assert r.schedule_d_input["direct"] == {
        "1a": {"year": 2025, "d": 6_900, "e": 7_300, "transaction_ids": ["T1", "T2", "T16"]},
        "8a": {"year": 2025, "d": 900, "e": 700, "transaction_ids": ["T15"]},
    }
    assert all(p["year"] == 2025 for p in r.schedule_d_input["form_8949_pages"])
    sd_pages = r.schedule_d_input["form_8949_pages"]
    assert [(p["box"], p["d"], p["e"], p["g"], p["h"]) for p in sd_pages] == [
        ("A", 9_900, 11_000, 200, -900), ("A", 900, 1_000, 0, -100), ("E", 3_000, 9_000, 0, -6_000),
        ("F", 500, 0, 0, 500)]
    # Schedule D line 1b = both box A pages: d 10,800, e 12,000, g 200, h -1,000 (the contract's table).
    box_a = [p for p in sd_pages if p["box"] == "A"]
    assert {c: sum(p[c] for p in box_a) for c in "degh"} == {"d": 10_800, "e": 12_000, "g": 200, "h": -1_000}
    assert len({p["source"] for p in sd_pages}) == len(sd_pages)            # one source per page: no double count
    assert all(p["h"] == p["d"] - p["e"] + p["g"] for p in sd_pages)
    assert r.exception_1_ids == ["T1", "T2", "T15", "T16"]
    route = {t.id: (t.route, t.box, t.form_key, t.term) for t in r.transactions}
    assert route["T15"] == ("8a", "D", None, "long")     # acquired 2024-08-14: sold the day after the anniversary
    assert route["T16"] == ("1a", "A", None, "short")    # acquired 2024-08-15: held exactly one year
    assert route["T17"] == ("form_8949", "E", "f8949", "long")
    assert route["T18"] == ("form_8949", "F", "f8949_2", "long")
    assert any(c.startswith("T18: cost basis 0") for c in r.confirm)


def test_s2_copy_lines_use_the_pack_keys():
    r = form_8949(2025, s2_transactions())
    first, second = (c.lines for c in r.copies)
    assert first["short_term.box.a"] is True and first["long_term.box.e"] is True
    assert {k: first[k] for k in first if k.startswith("short_term.1.row01.")} == {
        "short_term.1.row01.a": "10 sh SAME", "short_term.1.row01.b": "02/03/2025",
        "short_term.1.row01.c": "08/15/2025", "short_term.1.row01.d": 900, "short_term.1.row01.e": 1_000,
        "short_term.1.row01.f": "W", "short_term.1.row01.g": 100, "short_term.1.row01.h": 0}
    # a row with no code leaves (f) and (g) blank: "Leave columns (f) and (g) blank"
    assert "short_term.1.row03.f" not in first and "short_term.1.row03.g" not in first
    assert first["short_term.1.row03.h"] == -100
    assert "short_term.1.row12.a" not in first                  # 2025 prints 11 rows
    assert first["long_term.1.row01.b"] == "VARIOUS" and first["long_term.1.row01.c"] == "11/20/2025"
    # line 2 column (g) only on a page with an adjustment
    assert first["short_term.2.g"] == 200 and "long_term.2.g" not in first
    assert "short_term.2.g" not in second and second["long_term.2.h"] == 500
    assert not ({"name", "identifying_number", "page2_name"} & set(first))     # no identity in a calc result
    for copy in r.copies:
        assert set(copy.independent) <= set(copy.lines)
        assert all(isinstance(v, int) and not isinstance(v, bool) for v in copy.independent.values())
        assert {k for k, v in copy.lines.items() if isinstance(v, int) and not isinstance(v, bool)} == set(
            copy.independent)
        _relations_pass(2025, copy.lines)


def test_s2_under_the_contracts_call_level_rule_sends_t5_t14_to_line_1a():
    # Without the per-transaction opt-out, T5-T14 (box A, basis reported, no code) qualify for Exception 1 like T1:
    # 1a d 6,900.40 + 10 x 900 = 15,900.40 -> 15,900; e 7,300.10 + 10 x 1,000 = 17,300.10 -> 17,300; h -1,400.
    # Box A keeps only T3 and T4: d 1,800, e 2,000, g 200, h 0. Schedule D line 7 is unchanged: -1,400 + 0 = -1,400
    # here and -400 + (-1,000) = -1,400 in the table.
    r = form_8949(2025, s2_transactions(keep_t5_t14_on_8949=False))
    assert r.schedule_d_input["direct"]["1a"] == {
        "year": 2025, "d": 15_900, "e": 17_300,
        "transaction_ids": ["T1", "T2"] + [f"T{k}" for k in range(5, 15)] + ["T16"]}
    assert [(p.box, p.transaction_ids, p.totals) for p in r.pages if p.part == "I"] == [
        ("A", ["T3", "T4"], {"d": 1_800, "e": 2_000, "g": 200, "h": 0})]
    assert [(c.form_key, c.short_term_box, c.long_term_box) for c in r.copies] == [
        ("f8949", "A", "E"), ("f8949_2", None, "F")]


@pytest.mark.parametrize("copy_index", [0, 1])
def test_s2_copies_fill_the_2025_blank_and_verify_with_the_recompute(copy_index, tmp_path):
    r = form_8949(2025, s2_transactions())
    copy = r.copies[copy_index]
    values = {**IDENTITY, **copy.lines}
    out = tmp_path / f"{copy.form_key}.pdf"
    fill_form(PACKS[2025], values, _cached_blank(2025), out)
    report = verify_form(PACKS[2025], out, expected=values, independent=copy.independent)
    fails = [c.detail for section in (report.assertions, report.relations, report.recompute, report.clipping)
             for c in section if c.status == "FAIL"]
    assert report.ok, fails
    assert {c.line for c in report.recompute if c.status == "PASS"} == set(copy.independent)


def test_the_recompute_catches_a_hand_figured_row(tmp_path):
    # A row's (h) from the unrounded figures (900.40 - 1,000.00 = -99.60 -> -100 is right; -99 written by hand) with
    # line 2 made consistent by hand: the relations hold, the recompute does not.
    r = form_8949(2025, [lot("X1", "2025-01-02", "900.40", "1000.00", sold="2025-05-01", desc="9 sh CENTS",
                             basis_reported=False)])
    copy = r.copies[0]
    assert copy.lines["short_term.1.row01.h"] == -100 and copy.lines["short_term.1.row01.d"] == 900
    wrong = {**copy.lines, "short_term.1.row01.e": 999, "short_term.1.row01.h": -99, "short_term.2.e": 999,
             "short_term.2.h": -99}
    out = tmp_path / "f8949_wrong.pdf"
    fill_form(PACKS[2025], {**IDENTITY, **wrong}, _cached_blank(2025), out)
    report = verify_form(PACKS[2025], out, independent=copy.independent)
    assert not report.ok
    assert sorted(c.line for c in report.recompute if c.status == "FAIL") == [
        "short_term.1.row01.e", "short_term.1.row01.h", "short_term.2.e", "short_term.2.h"]


# ── pages: rows per page come from the pack ───────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("year", [2023, 2024])
def test_fifteen_box_b_rows_make_two_pages_of_14_and_1(year):
    txs = [lot(f"B{k:02d}", f"{year}-01-{k:02d}", f"{100 + k}.25", "50.00", sold=f"{year}-06-30",
               desc=f"{k} sh FICTB", basis_reported=False) for k in range(1, 16)]
    r = form_8949(year, txs)
    assert r.rows_per_page == 14 == len({f.line.split(".")[2] for f in PACKS[year].fields if ".row" in f.line})
    assert [(p.box, p.page_of_box, p.pages_of_box, len(p.transaction_ids)) for p in r.pages] == [
        ("B", 1, 2, 14), ("B", 2, 2, 1)]
    # Each (d) rounds on its own: 101.25..114.25 -> 101..114, sum 1,505; e 14 x 50 = 700; h 805.
    assert r.pages[0].totals == {"d": 1_505, "e": 700, "g": 0, "h": 805}
    # B15: 115.25 -> 115; h 65.
    assert r.pages[1].totals == {"d": 115, "e": 50, "g": 0, "h": 65}
    first, second = r.copies
    assert first.lines["short_term.box.b"] is True and first.lines["short_term.1.row14.a"] == "14 sh FICTB"
    assert second.lines["short_term.1.row01.a"] == "15 sh FICTB" and second.long_term_box is None
    assert not any(k.startswith("long_term") for k in first.lines)
    assert r.schedule_d_input == {"form_8949_pages": [
        {"year": year, "box": "B", "d": 1_505, "e": 700, "g": 0, "h": 805,
         "transaction_ids": [f"B{k:02d}" for k in range(1, 15)], "codes": [],
         "source": f"Form 8949 ({year}) f8949, Part I, box B, page 1 of 2"},
        {"year": year, "box": "B", "d": 115, "e": 50, "g": 0, "h": 65, "transaction_ids": ["B15"], "codes": [],
         "source": f"Form 8949 ({year}) f8949_2, Part I, box B, page 2 of 2"}]}
    _relations_pass(year, first.lines)


def test_a_full_14_row_2024_page_fills_and_verifies(tmp_path):
    txs = [lot(f"B{k:02d}", f"2024-01-{k:02d}", f"{100 + k}.25", "50.00", sold="2024-06-30", desc=f"{k} sh FICTB",
               basis_reported=False) for k in range(1, 15)]
    copy = form_8949(2024, txs).copies[0]
    values = {**IDENTITY, **copy.lines}
    out = tmp_path / "f8949_2024.pdf"
    fill_form(PACKS[2024], values, _cached_blank(2024), out)
    report = verify_form(PACKS[2024], out, expected=values, independent=copy.independent)
    assert report.ok, [c.detail for s in (report.assertions, report.recompute, report.clipping) for c in s
                       if c.status == "FAIL"]


def test_copies_pair_the_nth_part_i_page_with_the_nth_part_ii_page_in_face_box_order():
    txs = [lot("L1", "2020-01-02", 10, 5, sold="2025-03-03", reported_on="none", desc="Land parcel F"),
           lot("S1", "2025-01-02", 10, 5, sold="2025-03-03", reported_on="none", desc="Painting C"),
           lot("S2", "2025-01-02", 10, 5, sold="2025-03-03", basis_reported=False, desc="1 sh FICTB"),
           lot("L2", "2020-01-02", 10, 5, sold="2025-03-03", basis_reported=False, desc="1 sh FICTE")]
    r = form_8949(2025, txs)
    # Part I: B before C (the face prints A, B, C, G, H, I); Part II: E before F.
    assert [(c.form_key, c.short_term_box, c.long_term_box) for c in r.copies] == [
        ("f8949", "B", "E"), ("f8949_2", "C", "F")]


# ── term ──────────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("acquired,sold,term", [
    ("2024-08-15", "2025-08-15", "short"),     # exactly one year: "1 year or less"
    ("2024-08-14", "2025-08-15", "long"),      # the day after the anniversary
    ("2024-01-31", "2025-01-29", "short"),     # Pub. 550's own example
    ("2024-01-31", "2025-02-06", "long"),      # ... "If you sold it on February 6, 2025 ... long-term"
    ("2025-03-01", "2025-03-01", "short"),     # sold the day it was bought
    ("2024-02-29", "2025-02-27", "short"),     # a leap-day lot away from the ambiguous days
    ("2024-02-29", "2025-03-02", "long"),
    ("2023-02-28", "2024-02-28", "short"),
    ("2023-02-28", "2024-03-01", "long"),
])
def test_the_term_is_read_off_the_dates(acquired, sold, term):
    year = int(sold[:4])
    r = form_8949(year, [lot("H1", acquired, 1000, 400, sold=sold, basis_reported=False)])
    assert r.transactions[0].term == term
    assert r.transactions[0].box == ("B" if term == "short" else "E")


@pytest.mark.parametrize("acquired,sold", [("2024-02-29", "2025-02-28"), ("2024-02-29", "2025-03-01"),
                                           ("2023-02-28", "2024-02-29")])
def test_the_leap_day_needs_an_explicit_term(acquired, sold):
    year = int(sold[:4])
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: transaction H1: acquired .* the leap day"):
        form_8949(year, [lot("H1", acquired, 1000, 400, sold=sold)])
    for term in ("short", "long"):
        r = form_8949(year, [lot("H1", acquired, 1000, 400, sold=sold, term=term)])
        assert r.transactions[0].term == term
        assert any("leap day" in c and "taken as stated" in c for c in r.confirm)


def test_a_term_that_contradicts_the_dates_is_refused():
    with pytest.raises(ValueError, match=r"REFUSED: transaction H1: term 'long' contradicts the dates"):
        form_8949(2025, [lot("H1", "2024-08-15", 1000, 400, term="long")])
    assert form_8949(2025, [lot("H1", "2024-08-15", 1000, 400, term="short")]).transactions[0].term == "short"


def test_inherited_is_long_term_with_inherited_in_column_b():
    r = form_8949(2025, [lot("I1", "INHERITED", "2500.00", "2000.00", sold="2025-04-01", desc="20 sh HEIR",
                             reported_on="none")])
    t = r.transactions[0]
    assert (t.term, t.box) == ("long", "F")
    assert r.copies[0].lines["long_term.1.row01.b"] == "INHERITED"
    assert r.copies[0].lines["long_term.1.row01.h"] == 500
    with pytest.raises(ValueError, match=r"REFUSED: transaction I1: INHERITED with term \"short\""):
        form_8949(2025, [lot("I1", "INHERITED", 2500, 2000, sold="2025-04-01", term="short")])


def test_inherited_shares_the_broker_calls_short_term_take_code_t_on_part_ii():
    r = form_8949(2025, [lot("I2", "INHERITED", "2500.00", "2000.00", sold="2025-04-01", reported_term="short")])
    t = r.transactions[0]
    # Box D, code T with -0-: "Report the transaction on the correct part of Form 8949, and enter -0- in column (g)".
    assert (t.term, t.route, t.box, t.codes, t.columns) == (
        "long", "form_8949", "D", "T", {"d": 2_500, "e": 2_000, "g": 0, "h": 500})
    assert r.exception_1_ids == [] and "direct" not in r.schedule_d_input
    lines = r.copies[0].lines
    assert (lines["long_term.1.row01.f"], lines["long_term.1.row01.g"], lines["long_term.2.g"]) == ("T", 0, 0)
    assert any("box 2 says short-term but the holding period is long-term" in c for c in r.confirm)


def test_various_needs_a_term_and_prints_various():
    r = form_8949(2025, [lot("V1", "VARIOUS", 700, 900, sold="2025-07-01", basis_reported=False, term="short")])
    assert (r.transactions[0].box, r.copies[0].lines["short_term.1.row01.b"]) == ("B", "VARIOUS")
    assert r.copies[0].lines["short_term.1.row01.h"] == -200


def test_reported_term_that_agrees_adds_nothing_and_a_stray_t_is_refused():
    r = form_8949(2025, [lot("A1", "2025-01-02", 1000, 400, sold="2025-03-03", reported_term="short")])
    assert r.exception_1_ids == ["A1"]
    with pytest.raises(ValueError, match=r"REFUSED: transaction A1: code T, but reported_term 'short' agrees"):
        form_8949(2025, [lot("A1", "2025-01-02", 1000, 400, sold="2025-03-03", reported_term="short",
                             adjustments=[{"code": "T"}])])


# ── Exception 1 ───────────────────────────────────────────────────────────────────────────────────────────────────


def test_exception_1_false_puts_every_box_a_and_d_row_on_form_8949():
    txs = [lot("A1", "2025-01-10", "5000.40", "4800.10", sold="2025-03-05"),
           lot("D1", "2020-01-10", "900.00", "700.00", sold="2025-03-05")]
    r = form_8949(2025, txs, exception_1=False)
    assert r.exception_1_ids == [] and "direct" not in r.schedule_d_input
    # 5,000.40 -> 5,000 and 4,800.10 -> 4,800 on the row: h 200.
    assert [(p.box, p.totals) for p in r.pages] == [("A", {"d": 5_000, "e": 4_800, "g": 0, "h": 200}),
                                                    ("D", {"d": 900, "e": 700, "g": 0, "h": 200})]
    # ... and a transaction can still opt in on its own
    r2 = form_8949(2025, [txs[0], {**txs[1], "exception_1": True}], exception_1=False)
    assert r2.exception_1_ids == ["D1"] and r2.schedule_d_input["direct"] == {
        "8a": {"year": 2025, "d": 900, "e": 700, "transaction_ids": ["D1"]}}


def test_line_1a_adds_the_cents_and_rounds_once_while_form_8949_rounds_each_row():
    txs = [lot(f"C{k}", "2025-01-02", "100.50", "10.00", sold="2025-03-03", desc=f"{k} sh HALF") for k in (1, 2, 3)]
    # Line 1a: 3 x 100.50 = 301.50 -> 302; 30.00 -> 30.
    assert form_8949(2025, txs).schedule_d_input["direct"]["1a"]["d"] == 302
    # Form 8949: each row 100.50 -> 101, line 2 = 303.
    assert form_8949(2025, txs, exception_1=False).pages[0].totals == {"d": 303, "e": 30, "g": 0, "h": 273}


def test_a_1099_da_lot_with_basis_reported_qualifies_for_exception_1_from_2025():
    da = lot("DA1", "2025-01-02", "1200.00", "1000.00", sold="2025-06-01", desc="0.01 FICTCOIN",
             reported_on="1099-DA")
    r = form_8949(2025, [da])
    assert (r.transactions[0].box, r.exception_1_ids) == ("G", ["DA1"])
    assert r.schedule_d_input["direct"] == {"1a": {"year": 2025, "d": 1_200, "e": 1_000, "transaction_ids": ["DA1"]}}
    assert any("box G/J" in c and "acquired after 2025" in c for c in r.confirm)
    on_8949 = form_8949(2025, [da], exception_1=False)
    assert on_8949.copies[0].lines["short_term.box.g"] is True


@pytest.mark.parametrize("year,reported_on,basis_reported,digital,box", [
    (2025, "1099-DA", False, False, "H"), (2025, "none", None, True, "I"), (2025, "none", None, False, "C"),
    (2024, "none", None, True, "C"), (2023, "none", None, True, "C"), (2026, "1099-DA", False, True, "H"),
])
def test_the_box_follows_the_statement_and_the_year(year, reported_on, basis_reported, digital, box):
    tx = lot("X1", f"{year}-01-02", 300, 100, sold=f"{year}-02-03", reported_on=reported_on,
             basis_reported=basis_reported, digital_asset=digital, desc="1 FICTCOIN")
    r = form_8949(year, [tx])
    assert r.transactions[0].box == box
    assert r.copies[0].lines[f"short_term.box.{box.lower()}"] is True


def test_a_digital_asset_on_a_1099_b_keeps_the_faces_box_with_a_confirm_from_2025():
    tx = lot("DB", "2025-01-02", 300, 100, sold="2025-02-03", digital_asset=True, desc="1 FICTCOIN")
    r = form_8949(2025, [tx], exception_1=False)
    assert r.transactions[0].box == "A"
    assert any("Applicable checkbox on Form 8949" in c for c in r.confirm)
    old = form_8949(2024, [{**tx, "date_acquired": "2024-01-02", "date_sold": "2024-02-03"}], exception_1=False)
    assert old.transactions[0].box == "A" and not any("Applicable checkbox" in c for c in old.confirm)


# ── codes and column (g) ──────────────────────────────────────────────────────────────────────────────────────────


def test_codes_are_alphabetical_and_column_g_is_their_net():
    # Instructions: "enter all the codes that apply in alphabetical order"; column (g) "the net adjustment".
    # d 1,000, e 1,500 (reported), B +200 (worksheet line 4: reported 1,500 > correct 1,300), W 300: g 500, h 0.
    r = form_8949(2025, [lot("M1", "2025-01-02", 1000, 1500, sold="2025-03-03",
                             adjustments=[{"code": "W", "amount": 300}, {"code": "b", "amount": "200"}])])
    assert r.transactions[0].codes == "BW"
    assert r.transactions[0].columns == {"d": 1_000, "e": 1_500, "g": 500, "h": 0}


def test_selling_expenses_and_a_main_home_exclusion():
    # The instructions' own example: proceeds 320,000, basis 100,000, "EH", g -220,000, h -0-; box F, Part II.
    r = form_8949(2025, [lot("HOME", "2015-06-01", 320_000, 100_000, sold="2025-07-01", desc="Main home",
                             reported_on="none", adjustments=[{"code": "E", "amount": -20_000},
                                                              {"code": "H", "amount": -200_000}])])
    assert (r.transactions[0].box, r.transactions[0].codes, r.transactions[0].columns) == (
        "F", "EH", {"d": 320_000, "e": 100_000, "g": -220_000, "h": 0})


def test_collectibles_take_code_c_with_zero_and_never_exception_1():
    r = form_8949(2025, [lot("GOLD", "2020-01-02", 5000, 3000, sold="2025-03-03", desc="1 oz gold coin",
                             adjustments=[{"code": "C", "amount": 0}])])
    assert (r.transactions[0].route, r.transactions[0].box, r.transactions[0].columns) == (
        "form_8949", "D", {"d": 5_000, "e": 3_000, "g": 0, "h": 2_000})
    assert any("28% Rate Gain Worksheet" in c for c in r.confirm)


def test_nominee_rounding_keeps_column_h_at_zero():
    # d 100.60 -> 101, e 50.20 -> 50, gain 50.40; code N -50.40 -> -50 would leave h = 1. "should be zero": g -51.
    r = form_8949(2025, [lot("NOM", "2025-01-02", "100.60", "50.20", sold="2025-03-03", basis_reported=False,
                             adjustments=[{"code": "N", "amount": "-50.40"}])])
    assert r.transactions[0].columns == {"d": 101, "e": 50, "g": -51, "h": 0}


def test_wash_sale_zero_is_accepted_with_the_statement_confirm():
    # "If no part of the loss is a nondeductible loss from a wash sale transaction, enter -0- in column (g)."
    r = form_8949(2025, [lot("W0", "2025-01-02", 900, 1000, sold="2025-03-03",
                             adjustments=[{"code": "W", "amount": 0}])])
    assert r.transactions[0].columns == {"d": 900, "e": 1_000, "g": 0, "h": -100}
    assert any("attach a statement explaining the difference" in c for c in r.confirm)


def test_wash_sale_after_another_adjustment():
    # d 900, e 1,000, E -50 (selling expense): loss 150; W 150 allowed, W 151 refused.
    ok = form_8949(2025, [lot("W1", "2025-01-02", 900, 1000, sold="2025-03-03",
                              adjustments=[{"code": "E", "amount": -50}, {"code": "W", "amount": 150}])])
    assert ok.transactions[0].columns == {"d": 900, "e": 1_000, "g": 100, "h": 0}
    with pytest.raises(ValueError, match=r"code W \$151 is more than the row's loss"):
        form_8949(2025, [lot("W1", "2025-01-02", 900, 1000, sold="2025-03-03",
                             adjustments=[{"code": "E", "amount": -50}, {"code": "W", "amount": 151}])])


@pytest.mark.parametrize("box_kw,code,amount,match", [
    ({}, "C", 5, r"code C amount \$5 must be 0"),
    ({}, "T", 1, r"code T amount \$1 must be 0"),
    ({}, "H", 5, r"code H amount \$5 must be a negative number"),
    ({}, "Q", 0, r"code Q amount \$0 must be a negative number"),
    ({}, "L", -5, r"code L amount -\$5 must be a positive number"),
    ({}, "D", 5, r"code D amount \$5 must be negative or 0"),
    ({}, "W", -5, r"code W amount -\$5: the nondeductible wash-sale loss"),
    ({"basis_reported": False}, "B", 50, r"code B on box B: \"enter the correct basis in column \(e\)"),
    ({"reported_on": "none"}, "B", 50, r"code B corrects the basis shown on a Form 1099-B"),
    ({}, "M", 0, r"code M marks a summary row"),
    ({}, "P", 0, r"code P is for \"a nonresident alien"),
    ({}, "Y", 10, r"code Y reports gain previously deferred"),
    ({}, "Z", -10, r"code Z is a QOF deferral election row"),
    ({}, "F", 0, r"code 'F' is not in the 2025 column \(f\) table"),
    ({}, "K", 0, r"code 'K' is not in the 2025 column \(f\) table \(BCDEHLMNOPQRSTWXYZ\)"),
    ({}, "BW", 0, r"must be ONE column \(f\) letter"),
    ({}, "O", None, r"code O needs its column \(g\) amount"),
])
def test_column_g_rules_per_code(box_kw, code, amount, match):
    adj = {"code": code} if amount is None else {"code": code, "amount": amount}
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: transaction R1: .*" + match):
        form_8949(2025, [lot("R1", "2025-01-02", 900, 1000, sold="2025-03-03", adjustments=[adj], **box_kw)])


def test_2026_code_f_is_known_but_outside_the_op():
    with pytest.raises(ValueError, match=r"REFUSED: transaction R1: code F is new for 2026"):
        form_8949(2026, [lot("R1", "2026-01-02", 900, 1000, sold="2026-03-03",
                             adjustments=[{"code": "F", "amount": 0}])])


def test_nominee_must_zero_the_row_and_l_s_cannot_exceed_the_loss():
    with pytest.raises(ValueError, match=r"code N \(nominee\) must bring column \(h\) to zero"):
        form_8949(2025, [lot("N1", "2025-01-02", 900, 700, sold="2025-03-03", adjustments=[{"code": "N", "amount": -100}])])
    with pytest.raises(ValueError, match=r"codes L/S remove \$150 of loss, more than the row's loss"):
        form_8949(2025, [lot("L1", "2025-01-02", 900, 1000, sold="2025-03-03", adjustments=[{"code": "L", "amount": 150}])])
    # Section 1244 (Schedule D instructions' example): 1,000 / 60,000, S 50,000 claimed on Form 4797: h -9,000.
    r = form_8949(2025, [lot("S1", "2020-01-02", 1000, 60000, sold="2025-03-03", reported_on="none",
                             adjustments=[{"code": "S", "amount": 50_000}])])
    assert r.transactions[0].columns == {"d": 1_000, "e": 60_000, "g": 50_000, "h": -9_000}


def test_the_ordinary_box_needs_code_o():
    with pytest.raises(ValueError, match=r"the Ordinary box in box 2 is checked"):
        form_8949(2025, [lot("O1", "2025-01-02", 900, 1000, sold="2025-03-03", reported_term="ordinary")])
    r = form_8949(2025, [lot("O1", "2025-01-02", 1100, 1000, sold="2025-03-03", reported_term="ordinary",
                             adjustments=[{"code": "O", "amount": -100}])])
    assert r.transactions[0].columns == {"d": 1_100, "e": 1_000, "g": -100, "h": 0}


# ── basis ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_missing_or_null_basis_is_refused_listing_every_id():
    absent = lot("Q2", "2025-01-02", 900, 0, sold="2025-03-03")
    del absent["cost_basis"]
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: no cost basis for transaction\(s\) \['Q1', 'Q2'\]"):
        form_8949(2025, [lot("Q1", "2025-01-02", 900, None, sold="2025-03-03"), absent,
                         lot("Q3", "2025-01-02", 900, 100, sold="2025-03-03")])


def test_zero_basis_is_taken_and_a_box_b_zero_gets_the_rsu_warning():
    r = form_8949(2025, [lot("RSU1", "2025-01-02", 4000, 0, sold="2025-03-03", basis_reported=False,
                             desc="40 sh FICTRSU")])
    assert r.transactions[0].columns == {"d": 4_000, "e": 0, "h": 4_000}
    warning = next(c for c in r.confirm if c.startswith("RSU1: cost basis 0 on a box B/E/H/K sale"))
    assert "taxes that income twice" in warning
    a = form_8949(2025, [lot("A0", "2025-01-02", 4000, 0, sold="2025-03-03")])
    assert any(c.startswith("A0: cost basis 0, taken as given") for c in a.confirm)
    assert not any("taxes that income twice" in c for c in a.confirm)


# ── duplicates ────────────────────────────────────────────────────────────────────────────────────────────────────


def test_t17_re_imported_under_a_new_id_is_refused():
    t17 = next(t for t in s2_transactions() if t["id"] == "T17")
    again = {**t17, "id": "T17-reimport", "source": "Fictional Brokerage 1099-B (second download)",
             "description": "100  sh  oldco"}
    with pytest.raises(ValueError, match=r"transactions \[\['T17', 'T17-reimport'\]\] are identical"):
        form_8949(2025, s2_transactions() + [again])


def test_distinct_lots_are_not_duplicates_and_identical_sales_need_allow_identical_on_both():
    a = lot("P1", "2025-01-02", 900, 1000, sold="2025-03-03")
    assert len(form_8949(2025, [a, {**a, "id": "P2", "date_acquired": "2025-01-03"}]).exception_1_ids) == 2
    assert len(form_8949(2025, [a, {**a, "id": "P2", "cost_basis": "1000.01"}]).exception_1_ids) == 2
    with pytest.raises(ValueError, match=r"are identical"):
        form_8949(2025, [{**a, "allow_identical": True}, {**a, "id": "P2"}])
    both = form_8949(2025, [{**a, "allow_identical": True}, {**a, "id": "P2", "allow_identical": True}])
    assert both.schedule_d_input["direct"]["1a"] == {"year": 2025, "d": 1_800, "e": 2_000,
                                                     "transaction_ids": ["P1", "P2"]}
    with pytest.raises(ValueError, match=r"transaction id\(s\) \['P1'\] appear more than once"):
        form_8949(2025, [a, {**a, "date_acquired": "2025-01-03"}])


# ── the contract's anomaly cases and other refusals ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("year,tx,match", [
    (2025, lot("X", "2024-01-02", 900, 1000, sold="2024-12-31"), r"sold 2024-12-31, outside tax year 2025"),
    (2025, lot("X", "2025-09-02", 900, 1000, sold="2025-03-03"), r"acquired 2025-09-02 after it was sold"),
    (2024, lot("X", "2024-01-02", 900, 1000, sold="2024-03-03", reported_on="1099-DA"),
     r"a Form 1099-DA on a 2024 return"),
    (2025, lot("X", "2025-01-02", 900, 1000, sold="2025-03-03", adjustments=[{"code": "W", "amount": 150}]),
     r"code W \$150 is more than the row's loss after its other adjustments \(\$100"),
    (2025, lot("X", "2025-01-02", 900, 1000, sold="2025-03-03", adjustments=[{"code": "J", "amount": 1}]),
     r"code 'J' is not in the 2025 column \(f\) table"),
    (2025, lot("X", "2025-01-02", -1, 1000, sold="2025-03-03"), r"proceeds cannot be negative"),
    (2025, lot("X", "2025-01-02", 1, -1, sold="2025-03-03"), r"cost_basis cannot be negative"),
    (2025, lot("X", "VARIOUS", 900, 1000, sold="2025-03-03"), r"date_acquired VARIOUS needs term"),
    (2025, lot("X", "2025-01-02", 900, 1000, sold="2025-03-03", basis_reported=None),
     r"basis_reported_to_irs \(true/false\) is required with a Form 1099-B"),
    (2025, lot("X", "2025-01-02", 900, 1000, sold="2025-03-03", reported_on="1099-S"),
     r"reported_on must be .*\(a sale on a Form 1099-S or 1099-K, or on no statement, is \"none\""),
    (2025, {**lot("X", "2025-01-02", 900, 1000, sold="2025-03-03"), "basis": 5}, r"unknown key\(s\) \['basis'\]"),
    (2025, lot("X", "2025-01-02", 900, 1000, sold="2025-3-3"), r"date_sold must be a date written YYYY-MM-DD"),
    (2025, lot("X", "2025-02-30", 900, 1000, sold="2025-03-03"), r"is not a calendar date"),
    (2025, lot("X", "2025-01-02", True, 1000, sold="2025-03-03"), r"proceeds must be a number"),
    (2025, lot("X", "2025-01-02", float("nan"), 1000, sold="2025-03-03"), r"proceeds must be a finite number"),
    (2025, lot("X", "2025-01-02", "NaN", 1000, sold="2025-03-03"), r"proceeds is not a well-formed amount: 'NaN'"),
    (2025, {**lot("X", "2025-01-02", 900, 1000, sold="2025-03-03", reported_on="none"),
            "basis_reported_to_irs": True}, r"basis_reported_to_irs is true but reported_on is \"none\""),
    (2025, lot("X", "2025-01-02", 900, 1000, sold="2025-03-03", reported_on="none", reported_term="short"),
     r"reported_term is box 2 of a Form 1099-B"),
    (2025, lot("X", "2025-01-02", 900, 1000, sold="2025-03-03", basis_reported=False, exception_1=True),
     r"exception_1 is true, but Exception 1 covers only"),
    (2025, {**lot("X", "2025-01-02", 900, 1000, sold="2025-03-03"), "source": " "}, r"source .* is required"),
    (2025, {**lot("X", "2025-01-02", 900, 1000, sold="2025-03-03"), "description": ""}, r"description .* required"),
])
def test_anomalies_are_refused_without_a_number(year, tx, match):
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: .*" + match) as info:
        form_8949(year, [tx])
    assert info.value.args[0].endswith("No number is given here.")


@pytest.mark.parametrize("year", [2022, 2019])
def test_a_year_without_an_f8949_pack_is_refused(year):
    with pytest.raises(ValueError, match=rf"REFUSED: no Form 8949 pack ships for {year}"):
        form_8949(year, [lot("X", f"{year}-01-02", 900, 1000, sold=f"{year}-03-03")])


def test_bad_call_arguments():
    with pytest.raises(ValueError, match=r"REFUSED: transactions must be a non-empty list"):
        form_8949(2025, [])
    with pytest.raises(ValueError, match=r"REFUSED: exception_1 must be true or false"):
        form_8949(2025, [lot("X", "2025-01-02", 1, 1, sold="2025-03-03")], exception_1="yes")
    with pytest.raises(ValueError, match=r"REFUSED: year must be an int"):
        form_8949("2025", [lot("X", "2025-01-02", 1, 1, sold="2025-03-03")])
    with pytest.raises(ValueError, match=r"REFUSED: no federal knowledge pack for 2010"):
        form_8949(2010, [lot("X", "2010-01-02", 1, 1, sold="2010-03-03")])


# ── TY2026: the draft face, a rehearsal ───────────────────────────────────────────────────────────────────────────


def test_s3_2026_lot_is_box_d_exception_1_and_names_the_draft():
    r = form_8949(2026, [lot("S3", "2023-05-01", 2000, 1200, sold="2026-03-02", desc="10 sh FICT26")])
    assert r.schedule_d_input == {"direct": {"8a": {"year": 2026, "d": 2_000, "e": 1_200, "transaction_ids": ["S3"]}}}
    assert r.rows_per_page == 11 and r.copies == [] and r.pages == []
    draft_note = r.confirm[0]
    assert draft_note.startswith("REHEARSAL ONLY: the 2026 Form 8949 is the IRS DRAFT")
    assert "Created 4/1/26" in draft_note and "irs-dft/i8949--dft.pdf is the 2025 edition's draft" in draft_note
    urls = [c.url for c in r.citations]
    assert "https://www.irs.gov/pub/irs-dft/f8949--dft.pdf" in urls
    assert "https://www.irs.gov/pub/irs-dft/i8949--dft.pdf" in urls
    assert "https://www.irs.gov/pub/irs-dft/i1040sd--dft.pdf" in urls


def test_2026_copy_fills_the_draft_blank_in_rehearsal(tmp_path):
    r = form_8949(2026, [lot("S3", "2023-05-01", 2000, 1200, sold="2026-03-02", desc="10 sh FICT26")],
                  exception_1=False)
    copy = r.copies[0]
    assert copy.lines["long_term.box.d"] is True and copy.independent["long_term.2.h"] == 800
    values = {**IDENTITY, **copy.lines}
    out = tmp_path / "f8949_2026.pdf"
    fill_form(PACKS[2026], values, _cached_blank(2026), out, rehearsal=True)
    report = verify_form(PACKS[2026], out, expected=values, independent=copy.independent, rehearsal=True)
    assert report.ok, [c.detail for s in (report.assertions, report.recompute) for c in s if c.status == "FAIL"]


@pytest.mark.parametrize("year,instructions", [
    (2023, "https://www.irs.gov/pub/irs-prior/i8949--2023.pdf"),
    (2024, "https://www.irs.gov/pub/irs-prior/i8949--2024.pdf"),
    (2025, "https://www.irs.gov/pub/irs-prior/i8949--2025.pdf"),
])
def test_filing_years_cite_their_own_face_and_instructions(year, instructions):
    r = form_8949(year, [lot("X", f"{year}-01-02", 900, 1000, sold=f"{year}-03-03")])
    urls = [c.url for c in r.citations]
    assert urls[:2] == [f"https://www.irs.gov/pub/irs-prior/f8949--{year}.pdf", instructions]
    assert r.citation.url == instructions
    assert not any("REHEARSAL" in c for c in r.confirm)


# ── the result travels as JSON (the MCP server dumps it) ──────────────────────────────────────────────────────────


def test_the_result_dumps_to_json_with_sources_kept():
    r = form_8949(2025, s2_transactions())
    dumped = r.model_dump(mode="json")
    assert dumped["copies"][0]["lines"]["short_term.box.a"] is True
    assert [t["source"] for t in dumped["inputs"]["transactions"]][-1] == "Gift letter from a fictional donor"
    assert dumped["inputs"]["transactions"][0]["proceeds"] == "5000.40"
    assert Decimal(dumped["inputs"]["transactions"][0]["cost_basis"]) == Decimal("4800.10")
    assert {t["id"]: t["source"] for t in dumped["transactions"]}["T1"].endswith("T1")


# ── review fixes (F8949-1..5, strict amounts, the year on Schedule D's inputs) ───────────────────────────────────────

WASH = {"holding_period_start": "2019-04-01",
        "holding_period_basis": "wash-sale replacement for shares of the same stock bought 2019-04-01"}


def test_f8949_1_a_tacked_wash_sale_with_box_2_long_goes_to_part_ii_without_code_t():
    # Replacement shares bought 2025-03-15 in a wash sale, sold 2025-09-02: column (b) gives short, the tacked
    # holding period (Pub. 550: "includes the period you held the old stock or securities") gives long, and the
    # broker's box 2 says long. The statement is right: Part II, box D, no code T.
    tx = lot("R1", "2025-03-15", "1500", "1300", sold="2025-09-02", reported_term="long", **WASH)
    r = form_8949(2025, [tx], exception_1=False)
    t = r.transactions[0]
    assert (t.term, t.box, t.codes, t.columns) == ("long", "D", "", {"d": 1_500, "e": 1_300, "h": 200})
    assert r.copies[0].lines["long_term.1.row01.b"] == "03/15/2025"          # column (b) keeps date_acquired
    note = next(c for c in r.confirm if c.startswith("R1: the holding period runs from holding_period_start 2019-04-01"))
    assert "the dates alone give short-term" in note and "Column (b) still prints 03/15/2025" in note
    assert ("Your holding period for substantially identical stock or securities you acquire in a wash sale includes "
            "the period you held the old stock or securities.") in note
    assert "includes the holding period of the stock or securities sold." in note
    assert r.inputs["transactions"][0]["holding_period_start"] == "2019-04-01"
    # Exception 1 still applies to it (basis reported, no code): line 8a.
    assert form_8949(2025, [tx]).schedule_d_input["direct"]["8a"]["transaction_ids"] == ["R1"]


@pytest.mark.parametrize("acquired,reported,dates_term,tacking_hint", [
    ("2025-03-15", "long", "short", "pass holding_period_start (YYYY-MM-DD, the date the holding period runs from; for a wash sale"),
    ("2020-01-02", "short", "long", "A holding_period_start cannot give short-term"),
])
def test_f8949_1_box_2_against_the_dates_with_neither_term_nor_holding_period_start_is_refused(
        acquired, reported, dates_term, tacking_hint):
    with pytest.raises(ValueError, match=rf"^form_8949 REFUSED: transaction R1: reported_term says {reported}-term "
                                         rf"\(box 2 of the Form 1099-B\), but the dates .* give {dates_term}-term, "
                                         rf"and the op does not guess which is right") as info:
        form_8949(2025, [lot("R1", acquired, 1500, 1300, sold="2025-09-02", reported_term=reported)])
    text = info.value.args[0]
    assert tacking_hint in text
    assert f"If the statement's box is wrong, pass term \"{dates_term}\" (the dates' term)" in text
    assert text.endswith("No number is given here.")


def test_f8949_1_a_1099_da_box_6_against_the_dates_names_box_6():
    with pytest.raises(ValueError, match=r"reported_term says long-term \(box 6 of the Form 1099-DA\)"):
        form_8949(2025, [lot("D1", "2025-03-15", 1500, 1300, sold="2025-09-02", reported_on="1099-DA",
                             reported_term="long", desc="0.01 FICTCOIN")])


def test_f8949_1_box_2_wrong_with_term_given_keeps_code_t():
    # term agrees with the dates and box 2 disagrees: the caller says the statement is wrong, so code T, -0-.
    r = form_8949(2025, [lot("R1", "2025-03-15", 1500, 1300, sold="2025-09-02", reported_term="long", term="short")])
    t = r.transactions[0]
    assert (t.term, t.route, t.box, t.codes, t.columns) == (
        "short", "form_8949", "A", "T", {"d": 1_500, "e": 1_300, "g": 0, "h": 200})
    assert any("box 2 says long-term but the holding period is short-term" in c for c in r.confirm)


def test_f8949_1_a_cross_account_wash_sale_box_2_short_takes_code_t_on_part_ii():
    # The broker did not tack (box 2 short); the filer's holding_period_start gives long: Part II with code T, and
    # the self-figured wash-sale basis adjustment is code B on box D ("enter ... as a negative number").
    r = form_8949(2025, [lot("R1", "2025-03-15", 1500, 1300, sold="2025-09-02", reported_term="short",
                             adjustments=[{"code": "B", "amount": "-250"}], **WASH)])
    t = r.transactions[0]
    assert (t.term, t.box, t.codes, t.columns) == ("long", "D", "BT", {"d": 1_500, "e": 1_300, "g": -250, "h": -50})
    assert r.copies[0].lines["long_term.1.row01.b"] == "03/15/2025"
    # the same with term given as long (it agrees with holding_period_start): the same row
    same = form_8949(2025, [lot("R1", "2025-03-15", 1500, 1300, sold="2025-09-02", reported_term="short",
                                term="long", adjustments=[{"code": "B", "amount": "-250"}], **WASH)])
    assert same.transactions[0].columns == t.columns and same.transactions[0].codes == "BT"


def test_f8949_1_holding_period_start_whose_term_equals_box_2_adds_no_code_t():
    r = form_8949(2025, [lot("R1", "2025-03-15", 1500, 1300, sold="2025-09-02", reported_term="long", **WASH)])
    assert (r.transactions[0].term, r.transactions[0].codes, r.exception_1_ids) == ("long", "", ["R1"])
    assert not any("code T" in c for c in r.confirm)


@pytest.mark.parametrize("term", ["short", "long"])
def test_f8949_1_a_term_contradicting_holding_period_start_is_refused(term):
    if term == "short":     # agrees with column (b) but not with the tacked holding period
        tx = lot("R1", "2025-03-15", 1500, 1300, sold="2025-09-02", term="short", **WASH)
        match = (r"term 'short' contradicts the dates \(holding period from 2019-04-01 .*: long-term.* A tacked "
                 r"holding period runs from holding_period_start")
    else:                   # contradicts both: the dates and holding_period_start give short
        tx = lot("R1", "2025-03-15", 1500, 1300, sold="2025-09-02", term="long",
                 holding_period_start="2025-01-02", holding_period_basis="nontaxable stock dividend")
        match = r"term 'long' contradicts the dates \(holding period from 2025-01-02 .*: short-term"
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: transaction R1: " + match):
        form_8949(2025, [tx])


@pytest.mark.parametrize("extra,match", [
    ({"holding_period_start": "2025-03-16", "holding_period_basis": "wash sale"},
     r"holding_period_start 2025-03-16 is after date_acquired 2025-03-15"),
    ({"holding_period_start": "2019-04-01"}, r"holding_period_start needs holding_period_basis"),
    ({"holding_period_start": "2019-04-01", "holding_period_basis": "  "}, r"holding_period_start needs "
                                                                           r"holding_period_basis"),
    ({"holding_period_basis": "wash sale"}, r"holding_period_basis without holding_period_start"),
    ({"holding_period_start": "04/01/2019", "holding_period_basis": "wash sale"},
     r"holding_period_start must be a date written YYYY-MM-DD"),
    ({"date_acquired": "VARIOUS", "term": "long", **WASH}, r"holding_period_start with date_acquired VARIOUS"),
    ({"date_acquired": "INHERITED", **WASH}, r"holding_period_start with date_acquired INHERITED\. Inherited"),
])
def test_f8949_1_holding_period_start_refusals(extra, match):
    tx = {**lot("R1", "2025-03-15", 1500, 1300, sold="2025-09-02"), **extra}
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: transaction R1: " + match):
        form_8949(2025, [tx])


def test_f8949_1_holding_period_start_on_a_leap_day_needs_term_like_date_acquired():
    tx = lot("R1", "2025-01-10", 1500, 1300, sold="2025-02-28", holding_period_start="2024-02-29",
             holding_period_basis="gift; basis is the donor's adjusted basis")
    with pytest.raises(ValueError, match=r"holding period from 2024-02-29 .* the leap day"):
        form_8949(2025, [tx])
    r = form_8949(2025, [{**tx, "term": "long"}])
    assert r.transactions[0].term == "long"
    assert any("holding period from 2024-02-29" in c and "taken as stated" in c for c in r.confirm)


def test_f8949_1_the_confirm_quotes_the_rule_the_basis_names():
    def note(basis: str, **kw) -> str:
        r = form_8949(2025, [lot("G1", "2025-03-15", 1500, 1300, sold="2025-09-02", holding_period_start="2018-06-01",
                                 holding_period_basis=basis, **kw)])
        return next(c for c in r.confirm if c.startswith("G1: the holding period runs from"))
    gift = note("gift from a donor; basis is the donor's adjusted basis")
    assert "your holding period is considered to have started on the same day the donor's holding period started" in gift
    assert "virtual currency" not in gift
    coin = note("gift", reported_on="none", digital_asset=True, desc="0.01 FICTCOIN")
    assert "Your holding period in virtual currency received as a gift includes the time" in coin
    assert "begins on the day following the date you acquired the old property" in note("nontaxable exchange")
    spin = note("spin-off from the parent")
    assert "This rule also applies to stock acquired in a spin-off" in spin
    assert "includes the holding period of the underlying stock" in note("nontaxable stock rights")
    assert "tax-free rollover of gain from a sale of qualified small business stock" in note("section 1045 QSB")
    unknown = note("broker said so")
    assert "The basis names none of the cases Pub. 550 (2025), Holding Period, lists" in unknown


@pytest.mark.parametrize("tid,d,e,code,amount,reported_on,columns", [
    # exact h 0 -> printed h 0 (g = e - d), the review's three rows
    ("W1", "900.50", "1,000.49", "W", "99.99", "1099-B", {"d": 901, "e": 1_000, "g": 99, "h": 0}),
    ("W2", "900.49", "1,000.50", "W", "100.01", "1099-B", {"d": 900, "e": 1_001, "g": 101, "h": 0}),
    ("K1", "100.50", "200.49", "L", "99.99", "none", {"d": 101, "e": 200, "g": 99, "h": 0}),
    # exact h -0.01 rounds to 0, the columns rounded one by one give +1 -> g so h prints 0
    ("W3", "900.50", "1,000.49", "W", "99.98", "1099-B", {"d": 901, "e": 1_000, "g": 99, "h": 0}),
    # a gain row with a selling expense: exact h -0.01, columns one by one +1 (the opposite sign) -> h 0
    ("E1", "100.50", "50.49", "E", "-50.02", "1099-B", {"d": 101, "e": 50, "g": -51, "h": 0}),
])
def test_f8949_2_rounding_residue_goes_into_column_g(tid, d, e, code, amount, reported_on, columns):
    r = form_8949(2025, [lot(tid, "2025-02-01", d, e, reported_on=reported_on,
                             adjustments=[{"code": code, "amount": amount}])])
    assert r.transactions[0].columns == columns
    g_alone = int(Decimal(amount).quantize(Decimal(1), rounding="ROUND_HALF_UP"))
    note = next(c for c in r.confirm if c.startswith(f"{tid}: column (g) prints"))
    assert f"not ${abs(g_alone)}" in note or f"not -${abs(g_alone)}" in note
    assert "\"If you do round to whole dollars, round all amounts\"" in note
    assert "\"Subtract column (e) from column (d) and combine the result with column (g)\"" in note
    page = r.pages[0].totals
    assert page["h"] == page["d"] - page["e"] + page["g"] == columns["h"]


def test_f8949_2_no_residue_confirm_when_g_rounds_cleanly_and_the_nominee_row_now_gets_one():
    r = form_8949(2025, s2_transactions())
    assert not any(": column (g) prints" in c for c in r.confirm)            # T3/T4: W 100 on a loss of 100
    nom = form_8949(2025, [lot("NOM", "2025-01-02", "100.60", "50.20", sold="2025-03-03", basis_reported=False,
                               adjustments=[{"code": "N", "amount": "-50.40"}])])
    assert nom.transactions[0].columns == {"d": 101, "e": 50, "g": -51, "h": 0}
    assert any(c.startswith("NOM: column (g) prints -$51, not -$50") for c in nom.confirm)
    # Outside the two rules the row stays as rounded: d 900.50 -> 901, e 1,000.49 -> 1,000, W 99.39 -> 99 print h 0
    # for an exact h of -0.60 (not 0, and a printed 0 is not the opposite sign): no change, no confirm.
    part = form_8949(2025, [lot("W4", "2025-02-01", "900.50", "1000.49", adjustments=[{"code": "W", "amount": "99.39"}])])
    assert part.transactions[0].columns == {"d": 901, "e": 1_000, "g": 99, "h": 0}
    assert not any(c.startswith("W4: column (g) prints") for c in part.confirm)


@pytest.mark.parametrize("tid,d,e,extra,columns", [
    # code T: "enter -0- in column (g)"; exact h 0.01 rounds to 0, printed d - e is 1: (g) stays -0-
    ("T1", "900.50", "900.49", {"reported_term": "long", "term": "short"}, {"d": 901, "e": 900, "g": 0, "h": 1}),
    # code B on box B: "enter the correct basis in column (e), and enter -0- in column (g)"
    ("B1", "900.50", "900.49", {"basis_reported": False, "adjustments": [{"code": "B", "amount": 0}]},
     {"d": 901, "e": 900, "g": 0, "h": 1}),
    # W of -0-: "If no part of the loss is a nondeductible loss from a wash sale transaction, enter -0-"
    ("W0", "900.49", "900.50", {"adjustments": [{"code": "W", "amount": 0}]}, {"d": 900, "e": 901, "g": 0, "h": -1}),
    # H ("as a negative number"): exact h is 0 (899.80 basis, 900.40 proceeds, H -0.60), but taking the residue
    # would print g 0, which is not negative: (g) keeps -1 rounded on its own
    ("H1", "900.40", "899.80", {"adjustments": [{"code": "H", "amount": "-0.60"}]},
     {"d": 900, "e": 900, "g": -1, "h": -1}),
])
def test_f8949_2_the_residue_never_breaks_a_codes_printed_rule(tid, d, e, extra, columns):
    """Lead review (2026-12-17): only an amount the codes leave free takes the rounding residue."""
    r = form_8949(2025, [lot(tid, "2025-02-01", d, e, **extra)])
    assert r.transactions[0].columns == columns
    assert not any(c.startswith(f"{tid}: column (g) prints") for c in r.confirm)


def test_f8949_3_a_split_of_exception_1_lots_gets_a_confirm_naming_both_sets():
    a1, a2 = lot("A1", "2025-01-02", 1000, 900), lot("A2", "2025-01-03", 1000, 900, exception_1=False)
    r = form_8949(2025, [a1, a2])
    assert r.exception_1_ids == ["A1"] and [(p.box, p.transaction_ids) for p in r.pages] == [("A", ["A2"])]
    split = next(c for c in r.confirm if c.startswith("Exception 1 split (short-term)"))
    assert "A1 on Schedule D line 1a, while A2, also eligible" in split
    assert ("However, if you choose to report all these transactions on Form 8949, leave this line blank and go to "
            "line 1b") in split
    assert "the aggregate totals from any transactions" in split
    assert "The split relies on the instructions' wording" in split
    # long-term: 8a / 8b; the call-level false with one lot opting in is the same split
    d1, d2 = lot("D1", "2020-01-02", 1000, 900), lot("D2", "2020-01-03", 1000, 900, exception_1=True)
    long_split = form_8949(2025, [d1, d2], exception_1=False)
    note = next(c for c in long_split.confirm if c.startswith("Exception 1 split (long-term)"))
    assert "D2 on Schedule D line 8a, while D1" in note and "go to line 8b" in note
    # no split: all on line 1a, all on Form 8949, or only an ineligible lot (box B, code W) on Form 8949
    assert not any("Exception 1 split" in c for c in form_8949(2025, [a1, {**a2, "exception_1": True}]).confirm)
    assert not any("Exception 1 split" in c for c in form_8949(2025, [a1, a2], exception_1=False).confirm)
    other = [a1, lot("B1", "2025-01-03", 1000, 900, basis_reported=False),
             lot("W1", "2025-01-04", 900, 1000, adjustments=[{"code": "W", "amount": 100}])]
    assert not any("Exception 1 split" in c for c in form_8949(2025, other).confirm)
    # S2 itself splits box A: T1, T2, T16 on 1a, T5-T14 kept on Form 8949
    s2 = next(c for c in form_8949(2025, s2_transactions()).confirm if c.startswith("Exception 1 split (short-term)"))
    assert "T1, T2, T16 on Schedule D line 1a, while T5, T6" in s2


@pytest.mark.parametrize("acquired,extra,words", [
    ("2025-01-02", {}, "on a digital asset acquired before 2026. "),
    ("VARIOUS", {"term": "short"}, "on a digital asset bought on VARIOUS dates, any of them possibly before 2026 (DA1)"),
    ("INHERITED", {}, "on a digital asset INHERITED (DA1), where the decedent's acquisition governs"),
])
def test_f8949_4_the_box_g_j_covered_security_confirm_covers_various_and_inherited(acquired, extra, words):
    r = form_8949(2025, [lot("DA1", acquired, 1000, 900, reported_on="1099-DA", desc="0.01 FICTCOIN", **extra)])
    assert r.transactions[0].box in ("G", "J")
    note = next(c for c in r.confirm if "acquired after 2025" in c)
    assert note.startswith("DA1: box G/J (Form 1099-DA, basis reported to the IRS)") and words in note


def test_f8949_4_one_covered_security_confirm_names_dated_various_and_inherited_lots_together():
    txs = [lot("G1", "2025-01-02", 1000, 900, reported_on="1099-DA", desc="0.01 FICTCOIN"),
           lot("G2", "VARIOUS", 1000, 900, reported_on="1099-DA", desc="0.02 FICTCOIN", term="short"),
           lot("J1", "INHERITED", 1000, 900, reported_on="1099-DA", desc="0.03 FICTCOIN")]
    (note,) = [c for c in form_8949(2025, txs).confirm if "acquired after 2025" in c]
    assert note.startswith("G1, G2, J1: box G/J") and "acquired before 2026 (G1)" in note
    assert "VARIOUS dates, any of them possibly before 2026 (G2)" in note and "INHERITED (J1)" in note


def test_f8949_4_a_2026_dated_lot_acquired_in_2026_gets_no_covered_security_confirm():
    r = form_8949(2026, [lot("DA1", "2026-01-05", 1000, 900, sold="2026-03-02", reported_on="1099-DA",
                             desc="0.01 FICTCOIN")])
    assert not any("acquired after 2025" in c for c in r.confirm)


def test_f8949_5_a_various_block_split_into_part_i_and_part_ii_with_equal_amounts_is_not_a_re_import():
    v = lot("V1", "VARIOUS", "5000", "4000", desc="100 sh SAMPLECO", basis_reported=False, term="short")
    r = form_8949(2025, [v, {**v, "id": "V2", "term": "long"}])
    assert [(p.part, p.box, p.transaction_ids) for p in r.pages] == [("I", "B", ["V1"]), ("II", "E", ["V2"])]
    with pytest.raises(ValueError, match=r"transactions \[\['V1', 'V2'\]\] are identical in description, dates, term"):
        form_8949(2025, [v, {**v, "id": "V2"}])


@pytest.mark.parametrize("bad", ["1.234,56", "12,34.50", "1e3", "$ 1,234.56", "(1,234)", "12,34", "1,23.00", "NaN",
                                 "Infinity", "", ".50", "1,234.", "$-5", "+5", "1 234"])
@pytest.mark.parametrize("field", ["proceeds", "cost_basis", "amount"])
def test_strict_amount_strings_refuse_every_ambiguous_spelling(bad, field):
    tx = lot("X1", "2025-01-02", 900, 1000, sold="2025-03-03", adjustments=[{"code": "O", "amount": 5}])
    if field == "amount":
        tx["adjustments"] = [{"code": "O", "amount": bad}]
        name = "code O amount"
    else:
        tx[field] = bad
        name = field
    message = (f"form_8949 REFUSED: transaction X1: {name} is not a well-formed amount: '{bad}' (digits, optional "
               f"comma thousands groups, a dot before cents, e.g. 1,234.56). No number is given here.")
    with pytest.raises(ValueError) as info:
        form_8949(2025, [tx])
    assert info.value.args[0] == message


@pytest.mark.parametrize("good,dollars", [
    ("1,234.56", 1_235), ("$1,234.56", 1_235), (" 1234.5 ", 1_235), ("1234", 1_234), ("1,234,567", 1_234_567),
    (1234, 1_234), (Decimal("1234.49"), 1_234), (1234.5, 1_235),
])
def test_strict_amount_strings_take_the_well_formed_ones_and_numbers(good, dollars):
    r = form_8949(2025, [lot("X1", "2025-01-02", good, 0, sold="2025-03-03", basis_reported=False)])
    assert r.transactions[0].columns["d"] == dollars
    neg = form_8949(2025, [lot("X1", "2025-01-02", 900, 1000, sold="2025-03-03",
                               adjustments=[{"code": "O", "amount": "-$1,000.40"}])])
    assert neg.transactions[0].columns["g"] == -1_000


@pytest.mark.parametrize("value,match", [(True, r"proceeds must be a number"),
                                         (float("inf"), r"proceeds must be a finite number"),
                                         (Decimal("NaN"), r"proceeds must be a finite number"),
                                         (None, r"proceeds must be a number")])
def test_strict_amounts_still_refuse_bools_nan_and_infinities(value, match):
    with pytest.raises(ValueError, match=r"^form_8949 REFUSED: transaction X1: " + match):
        form_8949(2025, [lot("X1", "2025-01-02", value, 1000, sold="2025-03-03")])


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_every_schedule_d_input_entry_carries_the_calls_year(year):
    txs = [lot("A1", f"{year}-01-02", 1000, 900, sold=f"{year}-03-03"),
           lot("D1", f"{year - 3}-01-02", 1000, 900, sold=f"{year}-03-03"),
           lot("B1", f"{year}-01-02", 1000, 900, sold=f"{year}-03-03", basis_reported=False),
           lot("F1", f"{year - 3}-01-02", 1000, 900, sold=f"{year}-03-03", reported_on="none")]
    sd = form_8949(year, txs).schedule_d_input
    entries = list(sd["form_8949_pages"]) + list(sd["direct"].values())
    assert len(entries) == 4 and all(e["year"] == year for e in entries)
