"""Two TY2026 drafts the IRS re-created at their own URLs (Phase K drift re-map, 2026-12-21).

The weekly freshness run of 2026-12-21 went red on the checksums of two pinned drafts:

* Schedule A (Form 1040) 2026, irs-dft/f1040sa--dft.pdf, re-created "Created 12/9/26" (sha256 cb9d9e8da952e486...,
  replacing the "Created 5/12/26" draft d49acff9afc2faa1...). The same 47 widgets under the same names, but line 13
  ("Enter the amount from line 6 of the Charitable Contribution Limitation Worksheet") now prints "13 Reserved" on a
  ReadOnly box (f2_03), and line 15 ("Add lines 13 and 14") now prints "Enter the amount from line 7 of the
  Charitable Contribution Limitation Worksheet". The 21 page-2 widgets from line 13 down moved up 12 pt. So the key
  "13" is withdrawn (no printed line names the reserved box) and so is the relation "15 == 13 + 14".
* Form 4868 (2026), irs-dft/f4868--dft.pdf, re-created "Created 12/1/26" (sha256 e8a27f8384db51a1..., replacing
  "Created 5/13/26" 4514e0c42b609c39...). The same 18 widgets, flags and rects; only instruction words changed
  (EFTPS left the page-4 payment list). Pins only. Its FINAL posted 2026-12-23 (irs-prior/f4868--2026.pdf, sha256
  e04fba59dd856bb8..., "Created 12/18/26"): the same widgets once more, one page lower (no cover sheet), with the
  boxes of lines 4-7 at 9 pt (draft 8). The pack pins it; formpacks/federal/repins.yaml keeps the draft's stamp.

TY2026 stays planning-only: both packs are rehearsal-only, and Schedule A's remains ``source_status: draft``.
Schedule A 2023-2025 keep their own line 13 / 14 arithmetic, and calc op schedule_a_deductions still refuses 2026.

The offline half pins the packs; the network half (served from the shared blank cache by digest, so it does not
reach the IRS when the cache holds the blanks) fills each pack against the blank it pins and reads it back. All
values are fictitious.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfReader

from repins import draft_created, draft_sha256
from taxfill_core.fetch import OfflineFetchError, fetch_pack_blank
from taxfill_core.filler import fill_form, rehearsal_only
from taxfill_core.schedule_a import schedule_a_deductions
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import relations, verify_form

REPO = Path(__file__).resolve().parents[3]
SCHED_A = {y: REPO / "formpacks" / "federal" / str(y) / "sched_a" / "pack.yaml" for y in (2023, 2024, 2025, 2026)}
F4868_2026 = REPO / "formpacks" / "federal" / "2026" / "f4868" / "pack.yaml"

SCHED_A_DRAFT_URL = "https://www.irs.gov/pub/irs-dft/f1040sa--dft.pdf"
SCHED_A_12_9_26_SHA256 = "cb9d9e8da952e486d1e024a3b713021d63728a4b67b209290458f87a6aab6631"
SCHED_A_5_12_26_SHA256 = "d49acff9afc2faa178b7bf1f70d826d03c2c6def43700880f8ae5bb8bb5a0ffa"
F4868_12_1_26_SHA256 = "e8a27f8384db51a1e45f009e32fe8f0c9d3b59ad557ee75b46dd552bd317646c"
F4868_FINAL_URL = "https://www.irs.gov/pub/irs-prior/f4868--2026.pdf"
F4868_FINAL_SHA256 = "e04fba59dd856bb8d430567053836f5c1d290749f7bc68d3e9e8848d660568b5"

# The form's page 2 (PDF page 3) as the 5/12/26 map bound it, minus line 13: every binding keeps its widget name on
# the re-created draft (the names did not change; 21 of these boxes moved up 12 pt).
SCHED_A_2026_PAGE2 = {
    "11": "Page2[0].Line11_ReadOrder[0].f2_01[0]",
    "12": "Page2[0].f2_02[0]",
    "14": "Page2[0].f2_04[0]",
    "15": "Page2[0].f2_05[0]",
    "16": "Page2[0].f2_06[0]",
    "17a": "Page2[0].Line17_ReadOrder[0].f2_07[0]",
    "17a.winnings_on_sched_c_or_e": "Page2[0].IfYou_ReadOrder[0].c1_2[0]",
    **{f"17{letter}": f"Page2[0].f2_{n:02d}[0]" for letter, n in zip("bcdefghijk", range(8, 18))},
    "17z": "Page2[0].f2_18[0]",
    "18.not_limited": "Page2[0].c2_1[0]",
    "18.may_be_limited": "Page2[0].c2_1[1]",
    "18": "Page2[0].f2_19[0]",
    "19": "Page2[0].Line19_ReadOrder[0].c2_2[0]",
}
RESERVED_13 = "Page2[0].f2_03[0]"

F4868_2026_BINDINGS = [
    ("fiscal_year.beginning", "Page1[0].VoucherHeader[0].f1_1[0]"),
    ("fiscal_year.ending", "Page1[0].VoucherHeader[0].f1_2[0]"),
    ("fiscal_year.ending_year", "Page1[0].VoucherHeader[0].f1_3[0]"),
    ("name", "Page1[0].PartI_ReadOrder[0].f1_4[0]"),
    ("mailing_address.street", "Page1[0].PartI_ReadOrder[0].f1_5[0]"),
    ("mailing_address.city", "Page1[0].PartI_ReadOrder[0].f1_6[0]"),
    ("mailing_address.state", "Page1[0].PartI_ReadOrder[0].f1_7[0]"),
    ("mailing_address.zip", "Page1[0].PartI_ReadOrder[0].f1_8[0]"),
    ("identifying_number", "Page1[0].PartI_ReadOrder[0].f1_9[0]"),
    ("spouse.identifying_number", "Page1[0].PartI_ReadOrder[0].f1_10[0]"),
    ("4", "Page1[0].f1_11[0]"),
    ("5", "Page1[0].f1_12[0]"),
    ("6", "Page1[0].f1_13[0]"),
    ("7", "Page1[0].f1_14[0]"),
    ("8", "Page1[0].c1_1[0]"),
    ("9", "Page1[0].c1_2[0]"),
    ("10.disaster", "Page1[0].c1_3[0]"),
]


def _sa(year: int):
    return load_pack(SCHED_A[year])


# ── offline: the pins and the map ────────────────────────────────────────────────────────────────────────────────


def test_schedule_a_2026_pins_the_re_created_draft_and_stays_a_rehearsal_draft():
    pack = _sa(2026)
    assert (draft_sha256(pack), draft_created(pack)) == (SCHED_A_12_9_26_SHA256, "12/9/26")
    assert pack.pdf_sha256 != SCHED_A_5_12_26_SHA256
    assert (pack.source_url, pack.source_status, pack.tax_year) == (SCHED_A_DRAFT_URL, "draft", 2026)
    assert rehearsal_only(pack)


def test_form_4868_2026_moved_from_the_re_created_draft_to_the_final_and_keeps_every_binding():
    pack = load_pack(F4868_2026)
    assert (draft_sha256(pack), draft_created(pack)) == (F4868_12_1_26_SHA256, "12/1/26")
    assert (pack.source_url, pack.pdf_sha256) == (F4868_FINAL_URL, F4868_FINAL_SHA256)
    assert (pack.source_status, pack.draft_created, pack.tax_year) == ("final", None, 2026)
    assert rehearsal_only(pack)  # a final form in a planning-only year
    # The re-created draft and the final have the same 18 widgets, flags and rects: the map is unchanged (the
    # instructions-page confirmation-number box f3_1 stays unmapped).
    assert [(f.line, f.field) for f in pack.fields] == F4868_2026_BINDINGS
    assert pack.relations == ["6 == max(0, 4 - 5)"] and pack.cross_form == []


def test_schedule_a_2026_line_13_is_reserved_and_unmapped():
    pack = _sa(2026)
    by_line = {f.line: f.field for f in pack.fields}
    assert "13" not in by_line and RESERVED_13 not in by_line.values()
    assert len(pack.fields) == 46  # 47 widgets, the reserved line-13 box unmapped
    assert {line: by_line[line] for line in SCHED_A_2026_PAGE2} == SCHED_A_2026_PAGE2


def test_schedule_a_2026_refuses_a_value_for_line_13(tmp_path):
    """The 5/12/26 key "13" meant the worksheet's line 6; a caller still sending it gets an error, not a write into
    the locked "Reserved" box. fill_form checks keys before it opens the blank, so no PDF is needed."""
    pack = _sa(2026)
    with pytest.raises(ValueError, match="unknown line key"):
        fill_form(pack, {"13": 1_200}, tmp_path / "absent.pdf", tmp_path / "out.pdf", rehearsal=True)


def test_schedule_a_2026_line_15_is_the_worksheet_result_not_a_sum():
    pack = _sa(2026)
    assert not any(r.startswith("15 ==") or " 13 " in f" {r} " for r in pack.relations)
    # A worksheet line 7 below the carryover (the worksheet limits the gifts) is a correct return: nothing fails.
    values = {"11": 3_000, "12": 400, "14": 2_500, "15": 4_100, "17a": 0, "17z": 0}
    assert [c.relation for c in relations(pack, values) if c.status == "FAIL"] == []
    # The face sums that remain still bite.
    assert [c.relation for c in relations(pack, {"17a": 100, "17b": 50, "17z": 175}) if c.status == "FAIL"] == [
        "17z == sum(17a..17k)"]


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_schedule_a_2023_to_2025_keep_their_own_line_13_and_14_arithmetic(year):
    """The re-map is TY2026 only: in 2023-2025 line 13 is the carryover and line 14 adds 11, 12 and 13."""
    pack = _sa(year)
    assert "13" in {f.line for f in pack.fields}
    assert "14 == 11 + 12 + 13" in pack.relations
    bad = {"11": 1_000, "12": 200, "13": 300, "14": 1_400}
    assert "14 == 11 + 12 + 13" in [c.relation for c in relations(pack, bad) if c.status == "FAIL"]


def test_schedule_a_deductions_still_refuses_2026_and_keys_2025_by_its_own_lines():
    with pytest.raises(ValueError, match="REFUSED: the 2026 Schedule A renumbers its lines"):
        schedule_a_deductions(100_000, "single", 2026, gifts_cash=1_000)
    r = schedule_a_deductions(100_000, "single", 2025, gifts_cash=1_000, gifts_carryover=500)
    assert (r.lines["11"], r.lines["13"], r.lines["14"]) == (1_000, 500, 1_500)


# ── network (cache-served): the re-created blanks ────────────────────────────────────────────────────────────────


def _blank(pack) -> Path:
    try:
        return Path(fetch_pack_blank(pack))
    except OfflineFetchError as exc:
        pytest.skip(f"cache empty and network unreachable: {exc}")


def _widgets(pdf: Path) -> dict[str, tuple[int, int, str]]:
    """Fully qualified field name -> (page, /Ff resolved up the /Parent chain, /V) for every widget."""
    out: dict[str, tuple[int, int, str]] = {}
    for page_no, page in enumerate(PdfReader(pdf).pages, 1):
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            if annot.get("/Subtype") != "/Widget":
                continue
            names, value, flags, node = [], None, None, annot
            while node is not None:
                if "/T" in node:
                    names.append(str(node["/T"]))
                if value is None and "/V" in node:
                    value = str(node["/V"])
                if flags is None and "/Ff" in node:
                    flags = int(node["/Ff"])
                parent = node.get("/Parent")
                node = parent.get_object() if parent is not None else None
            out[".".join(reversed(names))] = (page_no, flags or 0, value or "")
    return out


@pytest.mark.network
def test_schedule_a_2026_re_created_blank_has_one_readonly_box_and_it_is_unmapped():
    pack = _sa(2026)
    widgets = _widgets(_blank(pack))
    prefix = f"{pack.acroform_root}."
    read_only = {name for name, (_, ff, _) in widgets.items() if ff & 1}
    assert read_only == {prefix + RESERVED_13}
    mapped = {prefix + f.field for f in pack.fields}
    assert set(widgets) - mapped == {prefix + RESERVED_13}


@pytest.mark.network
def test_schedule_a_2026_page_2_values_land_beside_their_printed_lines(tmp_path):
    """Each page-2 money line is written into its own widget, which the pack-blind anchor reads beside the printed
    line the key names; the reserved line-13 box stays empty."""
    from taxfill_core import anchor as A  # noqa: PLC0415

    pack = _sa(2026)
    blank = _blank(pack)
    money = {line: 1_000 + i for i, (line, _) in enumerate(SCHED_A_2026_PAGE2.items())
             if next(f for f in pack.fields if f.line == line).type == "money"}
    filled = tmp_path / "sched_a_2026.pdf"
    fill_form(pack, money, blank, filled, rehearsal=True)
    widgets = _widgets(filled)
    prefix = f"{pack.acroform_root}."
    anchors = {a.field: a for a in A.raw_anchors(blank) if a.widget_index == 0}
    misplaced = []
    for line, value in money.items():
        name = prefix + SCHED_A_2026_PAGE2[line]
        page, _, written = widgets[name]
        if (page, written, anchors[name].printed_line) != (3, str(value), line):
            misplaced.append((line, page, written, anchors[name].printed_line))
    assert misplaced == []
    assert widgets[prefix + RESERVED_13][2] == ""
    assert anchors[prefix + RESERVED_13].printed_line == "13" and "Reserved" in (anchors[prefix + RESERVED_13].label
                                                                                   or "")


@pytest.mark.network
def test_form_4868_2026_final_round_trips_every_line_and_cuts_nothing(tmp_path):
    pack = load_pack(F4868_2026)
    blank = _blank(pack)
    values = {
        "name": "ALEX SAMPLE", "mailing_address.street": "1 DEMO WAY", "mailing_address.city": "SAMPLETOWN",
        "mailing_address.state": "TX", "mailing_address.zip": "75001", "identifying_number": "999-88-1234",
        "spouse.identifying_number": "999-88-5678",
        # Ten digits each: the final prints these four boxes at 9 pt, the draft at 8.
        "4": 9_888_888_888, "5": 8_555_555_555, "6": 1_333_333_333, "7": 1_222_222_222,
        "10.disaster": True,
    }
    filled = tmp_path / "f4868_2026.pdf"
    fill_form(pack, values, blank, filled, rehearsal=True)
    widgets = _widgets(filled)
    prefix = f"{pack.acroform_root}."
    field_of = {f.line: prefix + f.field for f in pack.fields}
    for line, value in values.items():
        page, _, written = widgets[field_of[line]]
        assert page == 1, line  # the voucher; the draft's cover sheet, which made it PDF page 2, is gone
        assert written == ("/1" if value is True else str(value)), line
    report = verify_form(pack, filled, expected=values, rehearsal=True)
    assert report.ok and report.clipping and {c.status for c in report.clipping} == {"PASS"}
    # 18 widgets: the 17 mapped and the instructions-page confirmation-number box.
    assert len(widgets) == 18 and set(widgets) - set(field_of.values()) == {prefix + "Page3[0].Col4[0].f3_1[0]"}
