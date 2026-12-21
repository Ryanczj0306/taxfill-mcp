"""P-027 `start_hidden` (2026-12-21): the GA 500 2025 voucher prints only once written, on the re-pinned build too.

The freshness re-pin of formpacks/states/ga/2025/ga500 (c7d56d97 -> 2005eee0) moved to a build of the same form that
was saved with the 525-TV voucher in its balance-due state: 13 voucher widgets (ACCOUNT NUMBER, ADDRESS 1, ADDRESS 1b,
ADDRESS 2, ADDRESS 3, AMOUNT, CITY1, PHONENUMBER, Paper Return, SPOUSESSN, STATE1, YY, ZIP1) carry /F 4 (Print, shown)
where c7d56d97, 2023 and 2024 carry /F 6 (Print|Hidden). The filler un-hides what it writes (P-027) and left every
other flag as the blank shipped it, so a refund return with only names printed page 6 with "Paper Return" pre-ticked
(/V /1, /AS /1), the Tax Year "2025" and empty voucher boxes, and fill_form said nothing.

The pack now lists those 13 under `start_hidden`; fill_form sets them Hidden before the P-027 pass, which is what the
form's own JavaScript does off the balance-due path. Offline: the GA cases read the pinned blank from the shared cache
(TAXFILL_BLANKS_CACHE) and skip, never download, when it is absent; the rest use synthetic blanks.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pdf_fixtures import make_acroform_pdf
from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject

from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import F_HIDDEN, F_NOVIEW, F_PRINT, fill_form
from taxfill_core.schemas.formpack import FormPack, load_pack
from taxfill_core.verify import verify_form

REPO = Path(__file__).resolve().parents[3]
FORMPACKS = REPO / "formpacks"
GA_2025 = FORMPACKS / "states" / "ga" / "2025" / "ga500" / "pack.yaml"
GA_2025_SHA = "2005eee0532dc6f0ed1dd5bb6f768867a8f915034aa036cfa80a6ba6d36c890b"

# The 13 widgets whose /F is 4 on 2005eee0 and 6 on c7d56d97 (measured 2026-12-21 with pypdf over every widget of both
# builds; no other widget's /F differs). The DOR's script sets display = 0 on exactly these when GN("L45") > GN("L46").
VOUCHER_SHOWN = frozenset({
    "ACCOUNT NUMBER", "ADDRESS 1", "ADDRESS 1b", "ADDRESS 2", "ADDRESS 3", "AMOUNT", "CITY1", "PHONENUMBER",
    "Paper Return", "SPOUSESSN", "STATE1", "YY", "ZIP1",
})
# The mapped widgets Hidden on the 2005eee0 blank itself (8). CB_DEDUCTION_TYPE counts once: only its /G kid is Hidden.
HIDDEN_ON_BLANK = frozenset({
    "Amended Return", "AssistantNumber", "CB_DEDUCTION_TYPE", "CRP13L2", "Electronically Filed", "PhysicianNumber",
    "S3L9_TimeRatio", "SUML5",
})
# The mapped widgets Hidden on the c7d56d97 blank (21), and so on every fill of this pack that writes none of them.
HIDDEN_AS_FILLED = HIDDEN_ON_BLANK | VOUCHER_SHOWN
NAMES = {"tp_first_name": "TESS", "tp_last_name": "TAXPAYER"}


def _qualified(annot) -> str:
    parts, node = [], annot
    while node is not None:
        if node.get("/T") is not None:
            parts.append(str(node["/T"]))
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
    return ".".join(reversed(parts))


def _widgets(pdf: Path) -> dict[str, list[tuple[int, str]]]:
    """qualified field name -> [(/F, /AS)] of each of its widgets."""
    out: dict[str, list[tuple[int, str]]] = {}
    for page in PdfReader(str(pdf)).pages:
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            if annot.get("/Subtype") == "/Widget":
                out.setdefault(_qualified(annot), []).append((int(annot.get("/F", 0)), str(annot.get("/AS", ""))))
    return out


def _hidden(widgets: dict[str, list[tuple[int, str]]], names) -> set[str]:
    return {n for n in names if any(flags & F_HIDDEN for flags, _ in widgets.get(n, []))}


def _shows(flags: int) -> bool:
    return not flags & (F_HIDDEN | F_NOVIEW) and bool(flags & F_PRINT)


# ── the key: declared once, validated ────────────────────────────────────────


def test_only_the_ga_2025_pack_declares_start_hidden_and_exactly_the_13_widgets_its_build_ships_shown():
    declaring = sorted(str(p.relative_to(FORMPACKS)) for p in FORMPACKS.rglob("pack.yaml")
                       if "start_hidden" in (yaml.safe_load(p.read_text(encoding="utf-8")) or {}))
    assert declaring == ["states/ga/2025/ga500/pack.yaml"], declaring
    pack = load_pack(GA_2025)
    assert pack.pdf_sha256 == GA_2025_SHA, "re-pinned: re-measure the voucher's /F on the new build and this file"
    assert len(pack.start_hidden) == 13 and set(pack.start_hidden) == VOUCHER_SHOWN
    assert {pf.field for pf in pack.fields} >= VOUCHER_SHOWN | HIDDEN_ON_BLANK
    for year in (2023, 2024):                     # their blanks ship the voucher Hidden: nothing to restore
        assert load_pack(FORMPACKS / "states" / "ga" / str(year) / "ga500" / "pack.yaml").start_hidden == []


def _pack(**extra) -> FormPack:
    return FormPack.model_validate({
        "form": "VOUCHER-1", "jurisdiction": "federal", "tax_year": 2025,
        "source_url": "https://www.irs.gov/pub/irs-pdf/voucher1.pdf", "pdf_sha256": "...", "acroform_root": "",
        "fields": [
            {"line": "name", "field": "name", "type": "text"},
            {"line": "voucher.amount", "field": "AMOUNT", "type": "money"},
            {"line": "voucher.name", "field": "ADDRESS 1", "type": "text"},
            {"line": "voucher.paper", "field": "Paper Return", "type": "checkbox", "on_state": "/1", "group": "medium"},
            {"line": "voucher.efile", "field": "Electronically Filed", "type": "checkbox", "on_state": "/1",
             "group": "medium"},
        ],
        **extra,
    })


def test_start_hidden_defaults_to_nothing_and_names_only_mapped_fields_once():
    assert _pack().start_hidden == []
    assert _pack(start_hidden=["AMOUNT", "Paper Return"]).start_hidden == ["AMOUNT", "Paper Return"]
    with pytest.raises(ValidationError, match=r"start_hidden \['AMOUNTS'\] name no field this pack maps "
                                              r"\(did you mean 'AMOUNT'"):
        _pack(start_hidden=["AMOUNTS"])
    with pytest.raises(ValidationError, match="name no field this pack maps"):   # a line key is not a field name
        _pack(start_hidden=["voucher.amount"])
    with pytest.raises(ValidationError, match=r"start_hidden lists \['AMOUNT'\] more than once"):
        _pack(start_hidden=["AMOUNT", "AMOUNT"])


# ── the filler, on a synthetic blank in the 2005eee0 voucher's shape ────────


@pytest.fixture
def shown_voucher(tmp_path: Path) -> Path:
    """Voucher widgets shown (/F 4), 'Paper Return' pre-ticked, 'Electronically Filed' Hidden: 2005eee0's page 6."""
    plain = make_acroform_pdf(tmp_path / "plain.pdf", [
        {"name": "name"}, {"name": "AMOUNT"}, {"name": "ADDRESS 1"},
        {"name": "Paper Return", "kind": "checkbox", "on_value": "/1"},
        {"name": "Electronically Filed", "kind": "checkbox", "on_value": "/1"},
    ])
    writer = PdfWriter(clone_from=str(plain))
    for page in writer.pages:
        for ref in page.get("/Annots", []):
            annot = ref.get_object()
            name = str(annot.get("/T"))
            annot[NameObject("/F")] = NumberObject(F_HIDDEN | F_PRINT if name == "Electronically Filed" else F_PRINT)
            if name == "Paper Return":
                annot[NameObject("/AS")] = NameObject("/1")
                annot[NameObject("/V")] = NameObject("/1")
    out = tmp_path / "shown_voucher.pdf"
    writer.write(out)
    return out


START = ["AMOUNT", "ADDRESS 1", "Paper Return"]


def test_an_unwritten_start_hidden_widget_stays_dark_and_a_written_one_prints(shown_voucher: Path, tmp_path: Path):
    pack = _pack(start_hidden=START)
    fill_form(pack, {"name": "Tess Taxpayer"}, shown_voucher, tmp_path / "names.pdf")
    widgets = _widgets(tmp_path / "names.pdf")
    for name in START:                                          # Hidden added, Print kept: /F 6, as c7d56d97 shipped
        assert widgets[name] == [(F_HIDDEN | F_PRINT, widgets[name][0][1])], (name, widgets[name])
    assert widgets["Paper Return"][0][1] == "/1"                # the pre-tick is untouched, and does not print
    assert _shows(widgets["name"][0][0]) and widgets["Electronically Filed"][0][0] == F_HIDDEN | F_PRINT
    assert verify_form(pack, tmp_path / "names.pdf", expected={"name": "Tess Taxpayer"}).ok

    values = {"name": "Tess Taxpayer", "voucher.amount": 125, "voucher.name": "TESS TAXPAYER"}
    result = fill_form(pack, values, shown_voucher, tmp_path / "voucher.pdf")
    widgets = _widgets(tmp_path / "voucher.pdf")
    assert _shows(widgets["AMOUNT"][0][0]) and _shows(widgets["ADDRESS 1"][0][0])
    assert widgets["Paper Return"] == [(F_HIDDEN | F_PRINT, "/1")]      # the group was not answered: still dark
    report = verify_form(pack, tmp_path / "voucher.pdf", expected=values)
    assert report.ok and [c.status for c in report.pitfall_checks if c.id == "P-027"] == ["PASS"]
    assert "Paper Return" not in result.written


def test_p028_still_clears_the_pre_tick_and_both_members_print_once_answered(shown_voucher: Path, tmp_path: Path):
    pack = _pack(start_hidden=START)
    result = fill_form(pack, {"voucher.efile": "yes"}, shown_voucher, tmp_path / "efile.pdf")
    assert result.written == {"Electronically Filed": "/1", "Paper Return": "/Off"}
    widgets = _widgets(tmp_path / "efile.pdf")
    assert widgets["Paper Return"][0][1] == "/Off" and _shows(widgets["Paper Return"][0][0])
    assert widgets["Electronically Filed"][0][1] == "/1" and _shows(widgets["Electronically Filed"][0][0])
    assert verify_form(pack, tmp_path / "efile.pdf", expected={"voucher.efile": "yes"}).ok


def test_without_start_hidden_the_filler_leaves_unwritten_flags_as_the_blank_ships_them(shown_voucher: Path,
                                                                                         tmp_path: Path):
    fill_form(_pack(), {"name": "Tess Taxpayer"}, shown_voucher, tmp_path / "plain.pdf")
    widgets = _widgets(tmp_path / "plain.pdf")
    assert [widgets[n][0][0] for n in START] == [F_PRINT] * 3     # another pack's blank is not touched


def test_a_start_hidden_name_the_blank_lacks_is_refused(tmp_path: Path):
    blank = make_acroform_pdf(tmp_path / "other_build.pdf", [{"name": "name"}, {"name": "AMOUNT"}])
    pack = _pack(start_hidden=["AMOUNT", "ADDRESS 1"])
    with pytest.raises(ValueError, match=r"start_hidden names field\(s\) \['ADDRESS 1'\] not found in other_build.pdf"):
        fill_form(pack, {"name": "Tess Taxpayer"}, blank, tmp_path / "out.pdf")
    assert not (tmp_path / "out.pdf").exists()


# ── the real 2005eee0 blank, from the shared cache ──────────────────────────


@pytest.fixture(scope="module")
def ga() -> tuple[FormPack, Path]:
    pack = load_pack(GA_2025)
    blank = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if blank is None:
        pytest.skip(f"the GA Form 500 2025 blank is not cached — warm it with fetch_blank({pack.source_url}); "
                    "this file never downloads")
    return pack, blank


def test_the_pinned_build_ships_the_13_voucher_widgets_shown_and_8_mapped_widgets_hidden(ga):
    pack, blank = ga
    widgets = _widgets(blank)
    mapped = {pf.field for pf in pack.fields}
    assert _hidden(widgets, mapped) == HIDDEN_ON_BLANK
    assert {n: [f for f, _ in widgets[n]] for n in VOUCHER_SHOWN} == {n: [F_PRINT] for n in VOUCHER_SHOWN}
    assert widgets["Paper Return"] == [(F_PRINT, "/1")]           # shown and pre-ticked on the blank


def test_a_names_only_fill_prints_no_voucher_with_the_old_builds_flags(ga, tmp_path: Path):
    pack, blank = ga
    out = tmp_path / "names.pdf"
    result = fill_form(pack, NAMES, blank, out)
    assert result.warnings == []
    on_blank, filled = _widgets(blank), _widgets(out)
    mapped = {pf.field for pf in pack.fields}
    assert _hidden(filled, mapped) == HIDDEN_AS_FILLED            # the c7d56d97 census: 21, nothing else
    assert filled["Paper Return"] == [(F_HIDDEN | F_PRINT, "/1")]  # ticked in the file, on no screen or paper
    assert filled["YY"][0][0] == F_HIDDEN | F_PRINT
    for name in mapped - set(result.written):                      # every other unwritten flag is the blank's own
        old_build = [(F_HIDDEN | F_PRINT if name in VOUCHER_SHOWN else f) for f, _ in on_blank[name]]
        assert [f for f, _ in filled[name]] == old_build, name
    for expected in (NAMES, None):
        report = verify_form(pack, out, expected=expected)
        assert report.ok and [c.status for c in report.pitfall_checks if c.id == "P-027"] == ["PASS"]


def test_a_voucher_fill_un_hides_exactly_what_it_writes(ga, tmp_path: Path):
    pack, blank = ga
    mapped = {pf.field for pf in pack.fields}
    values = {**NAMES, "voucher.name_address1": "TESS TAXPAYER", "voucher.amount_paid": 125,
              "voucher.tax_year": "2025"}
    out = tmp_path / "voucher.pdf"
    result = fill_form(pack, values, blank, out)
    filled = _widgets(out)
    assert set(result.written) & HIDDEN_AS_FILLED == {"ADDRESS 1", "AMOUNT", "YY"}
    assert _hidden(filled, mapped) == HIDDEN_AS_FILLED - {"ADDRESS 1", "AMOUNT", "YY"}
    assert all(_shows(f) for name in ("ADDRESS 1", "AMOUNT", "YY") for f, _ in filled[name])
    assert filled["Paper Return"] == [(F_HIDDEN | F_PRINT, "/1")]  # the return-medium question was not answered
    assert verify_form(pack, out, expected=values).ok

    efile = {**values, "voucher.electronically_filed": "yes"}      # P-028 clears the pre-tick; both boxes print
    result = fill_form(pack, efile, blank, tmp_path / "efile.pdf")
    filled = _widgets(tmp_path / "efile.pdf")
    assert result.written["Paper Return"] == "/Off" and result.written["Electronically Filed"] == "/1"
    assert _hidden(filled, mapped) == HIDDEN_AS_FILLED - {"ADDRESS 1", "AMOUNT", "YY", "Paper Return",
                                                          "Electronically Filed"}
    assert filled["Paper Return"][0][1] == "/Off" and filled["Electronically Filed"][0][1] == "/1"
    for expected in (efile, None):
        report = verify_form(pack, tmp_path / "efile.pdf", expected=expected)
        assert report.ok and [c.status for c in report.pitfall_checks if c.id == "P-027"] == ["PASS"]
