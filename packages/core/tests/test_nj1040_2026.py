"""TY2026 NJ-1040: the form pack and the state knowledge ported on 2026-12-22.

NJ-1040 prints a dollar amount as a row of one-digit cells, so the pack can state no relation and verify_form cannot
see a key bound to the wrong row. The network tests read the pinned blank instead: the line number printed beside
every amount comb must be the number in its key (P-030, P-031, P-032). The URL is New Jersey's rolling
``pdf/current/`` slot, so they also read the edition off page 1.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from taxfill_core.calc import state_tax
from taxfill_core.knowledge import load_state_knowledge_v2
from taxfill_core.schemas.formpack import load_pack

REPO = Path(__file__).resolve().parents[3]
PACKS = REPO / "formpacks" / "states" / "nj"
SHA256 = "ff69d2f2f90195a297cfc67919b768c462ad2fecc217910e1c35c342b45c36a3"
NEW_KEYS = {"amended_return": "amended", "amended_return_other_state_audit": "amended other state"}
YEAR_KEYS = {  # the two year-of-death ovals kept their widgets and rolled their printed years
    "filing_status_qw_year_of_death::2023": "filing_status_qw_year_of_death::2024",
    "filing_status_qw_year_of_death::2024": "filing_status_qw_year_of_death::2025",
}
AMOUNT_KEY = re.compile(r"(?:line|exemption_)?(\d+[a-c]?)_\w*?d\d\d$")
NUMBER = re.compile(r"(?<![\w$,])(\d{1,2}[a-c]?|[bc])\.(?!\d)")


def _pack(year: int = 2026):
    return load_pack(PACKS / str(year) / "nj1040" / "pack.yaml")


def _combs(pack) -> dict[str, list]:
    """Printed line number -> its cells in key order, for every amount comb (codes and counts left out)."""
    out: dict[str, list] = {}
    for f in pack.fields:
        m = AMOUNT_KEY.match(f.line)
        if m and "_code_" not in f.line and "count" not in f.line:
            out.setdefault(m[1], []).append(f)
    return out


# ── offline: the pin, the map, the knowledge ────────────────────────────────────


def test_the_pack_pins_the_2026_blank():
    pack = _pack()
    assert (pack.tax_year, pack.pdf_sha256) == (2026, SHA256)
    assert str(pack.source_url) == "https://www.nj.gov/treasury/taxation/pdf/current/1040.pdf"
    assert pack.pdf_sha256 != _pack(2025).pdf_sha256


def test_the_map_is_the_2025_map_plus_the_amended_ovals_and_the_rolled_years():
    old = {YEAR_KEYS.get(f.line, f.line): f for f in _pack(2025).fields}
    new = {f.line: f for f in _pack().fields}
    assert set(new) - set(old) == set(NEW_KEYS)
    assert not set(old) - set(new)
    for line, field in NEW_KEYS.items():
        assert (new[line].field, new[line].type, new[line].on_state) == (field, "checkbox", "/Yes")
    for line, f in old.items():
        g = new[line]
        assert (g.field, g.type, g.on_state, g.maxlen) == (f.field, f.type, f.on_state, f.maxlen), line
    assert (len(new), len({f.field for f in new.values()})) == (842, 816)


def test_every_amount_line_of_the_form_has_a_comb():
    want = {"13", "15", "16a", "16b", *map(str, range(17, 20)), "20a", "20b", *map(str, range(21, 28)), "28a", "28b",
            "28c", *map(str, range(29, 37)), "37a", "37b", "37c", "38", "39", "40a", *map(str, range(41, 53)), "53c",
            *map(str, range(54, 81))}
    assert set(_combs(_pack())) == want


def test_the_2026_rates_and_exemptions():
    # (base, status, exemptions, dependents) -> tax by the printed "multiply, then subtract" schedule, page 63
    for base, status, n, deps, tax in [
        (130000, "single", 1, 0, 6091),
        (144000, "married_filing_jointly", 2, 2, 4905),
        (120000, "head_of_household", 1, 1, 3717),
        (600000, "married_filing_separately", 1, 0, 38604),
        (1205000, "married_filing_jointly", 2, 0, 94480),
    ]:
        got = state_tax("nj", base, year=2026, filing_status=status, exemptions_count=n, dependents_count=deps,
                        knowledge_dir=REPO / "knowledge")
        assert got.tax == tax, (base, status)


def test_state_tax_says_that_no_tax_is_due_at_or_below_the_filing_threshold():
    got = state_tax("nj", 9000, year=2026, filing_status="single", exemptions_count=1,
                    knowledge_dir=REPO / "knowledge")
    assert got.tax > 0  # the schedule alone; the booklet leaves lines 30 to 50 blank at this income
    assert "more than the filing threshold" in got.work and "$10,000 Single" in got.work
    assert "Do not complete lines 30 through 50" in got.work and "Not modeled: the filing threshold" in got.work


@pytest.mark.parametrize("home", ["PA", "CT", "NY"])
def test_the_convenience_rule_says_whom_it_does_not_reach(home):
    from datetime import date

    from taxfill_core.schemas.profile import (Answer, Identity, Profile, Provenance, ResidencePeriod,
                                              StateFootprintYear, WorkPeriod)
    from taxfill_core.statescope import state_scope

    us = Provenance.user_stated()
    span = {"start": date(2026, 1, 1), "end": date(2026, 12, 31), "provenance": us}
    profile = Profile(identity=Identity(us_person=Answer(value=True, provenance=us)), state_footprint={
        2026: StateFootprintYear(lived=[ResidencePeriod(state=home, **span)],
                                 worked=[WorkPeriod(state=home, remote=True, employer_state="NJ", **span)])})
    scope = state_scope(profile, 2026, base_dir=REPO / "knowledge")
    [warning] = [w for w in scope.notes if w.startswith("Remote-work trap")]
    assert "residents of states that also impose a similar test, such as Delaware, Nebraska, and New York" in warning
    assert "does not apply to Pennsylvania residents" in warning
    assert "an employee who works from home in Connecticut for a New Jersey employer will not be subject" in warning


def test_the_2026_knowledge_says_what_changed_and_what_is_absent():
    sk = load_state_knowledge_v2("nj", 2026, REPO / "knowledge")
    changes = " ".join(c.description for c in sk.law_changes.changes)
    for word in ("Child Tax Credit", "small business stock", "NJ-1040X"):
        assert word in changes
    assert str(sk.logistics.deadlines.filing_due_date) == "2027-04-15"
    assert sk.logistics.amended_return.form.startswith("Form NJ-1040 ")
    assert {"sources", "treaty", "tax", "credits"} <= {g.about for g in sk.gaps}
    assert not [s.url for s in sk.sources if "/2025/" in s.url], "no 2025 document may stand behind a 2026 fact"


# ── network: the pinned blank itself ────────────────────────────────────────────


@pytest.fixture(scope="module")
def blank():
    import pypdf
    import pypdfium2 as pdfium

    from taxfill_core.fetch import fetch_pack_blank

    path = fetch_pack_blank(_pack())
    widgets: dict[str, list] = {}
    for page_no, page in enumerate(pypdf.PdfReader(str(path)).pages):
        for annot in page.get("/Annots", []) or []:
            annot = annot.get_object()
            owner = annot if "/T" in annot else annot["/Parent"].get_object()
            a, b, c, d = (float(v) for v in annot["/Rect"])  # corners come in either order on this blank
            rect = (min(a, c), min(b, d), max(a, c), max(b, d))
            button = owner.get("/FT") == "/Btn"
            states = {k for k in annot["/AP"]["/N"] if k != "/Off"} if button else set()
            widgets.setdefault(str(owner["/T"]), []).append((page_no, rect, states))
    doc = pdfium.PdfDocument(str(path))
    return widgets, [doc[i].get_textpage() for i in range(len(doc))]


def _numbers(textpage) -> list[tuple[str, float, float]]:
    """Every printed line number on a page: (number, right edge, vertical centre)."""
    text = textpage.get_text_range()
    out = []
    for m in NUMBER.finditer(text):
        boxes = [textpage.get_charbox(i) for i in range(m.start(1), m.end(1))]
        out.append((m[1], max(b[2] for b in boxes), sum((b[1] + b[3]) / 2 for b in boxes) / len(boxes)))
    return out


def _printed_beside(numbers, rect) -> str | None:
    """The number nearest left of a cell on its row, level with the cell or just under its foot."""
    x0, y0, _, y1 = rect
    row = [(right, n) for n, right, mid in numbers if right <= x0 + 1 and y0 - 5 <= mid <= y1]
    return max(row)[1] if row else None


@pytest.mark.network
def test_page_1_prints_the_2026_edition(blank):
    _, pages = blank
    first = pages[0].get_text_range()
    assert "2026 NJ-1040" in first and "2025 NJ-1040" not in first
    assert len(pages) == 4


def _wrong_rows(combs: dict[str, list], blank) -> list[tuple[str, str | None]]:
    widgets, pages = blank
    numbers = [_numbers(p) for p in pages]
    wrong = []
    for line, cells in combs.items():
        page_no, rect, _ = widgets[cells[0].field][0]
        printed = _printed_beside(numbers[page_no], rect)
        if printed != (line[-1] if line in ("37b", "37c") else line):  # the face prints "b." and "c." beside 37a
            wrong.append((line, printed))
    return wrong


@pytest.mark.network
def test_every_amount_comb_stands_on_the_row_its_key_names(blank):
    widgets, _ = blank
    combs = _combs(_pack())
    assert not _wrong_rows(combs, blank)
    for line, cells in combs.items():
        page_no, (_, foot, _, _), _ = widgets[cells[0].field][0]
        # four fields have a second widget on another line's row: read the one on this comb's own row
        spots = [min(widgets[c.field], key=lambda w: abs(w[1][1] - foot)) for c in cells]
        lefts = [r[0] for _, r, _ in spots]
        assert {p for p, _, _ in spots} == {page_no} and lefts == sorted(set(lefts)), f"line {line}: cells out of order"
        assert all(abs(r[1] - foot) < 6 for _, r, _ in spots), f"line {line}: cells on two rows"
    # the reader sees a rotation: lines 15 and 16a with each other's cells
    assert _wrong_rows({**combs, "15": combs["16a"], "16a": combs["15"]}, blank) == [("15", "16a"), ("16a", "15")]


@pytest.mark.network
def test_the_blank_still_shares_four_cells_between_two_lines(blank):
    """The blank's own defect, disclosed in the pack: a repaired blank must be re-mapped, not re-pinned."""
    widgets, _ = blank
    keys = {f.field: f.line for f in _pack().fields if f.type != "checkbox"}
    twins = {name: len(spots) for name, spots in widgets.items() if len(spots) > 1 and name in keys}
    assert twins == {"undefined_114": 2, "Text176": 2, "Text177": 2, "Text178": 2}


@pytest.mark.network
def test_the_amended_and_year_of_death_ovals_stand_beside_their_labels(blank):
    widgets, pages = blank
    text = pages[0]
    field = {f.line: f for f in _pack().fields}

    def beside(line: str, side: str) -> str:
        spots = widgets[field[line].field]
        (_, (x0, y0, x1, y1), _), = [s for s in spots if len(spots) == 1 or field[line].on_state in s[2]]
        left, right = (x0 - 330, x0) if side == "left" else (x1, x1 + 45)
        return " ".join(text.get_text_bounded(left=max(left, 0), bottom=y0 - 3, right=right, top=y1 + 3).split())

    assert beside("amended_return", "left").endswith("if this is an amended return")
    assert beside("amended_return_other_state_audit", "left").endswith("as the result of an audit in another state.")
    for year in ("2024", "2025"):
        assert year in beside(f"filing_status_qw_year_of_death::{year}", "right")
