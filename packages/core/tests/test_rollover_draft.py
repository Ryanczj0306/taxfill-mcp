"""scripts/rollover_draft.py: next year's pack DRAFT from the prior pack and the new blank (docs/dev/ROLLOVER.md).

Two layers. The SYNTHETIC one always runs: a prior blank and its next-year blank are built with reportlab into
tmp_path in the IRS row layout the label anchor licenses at its top tier (gutter number, caption, leader dots, the
number again beside the box; checked first below), with a valid tmp prior pack. Each case changes ONE thing on the
new blank and asserts what the rollover makes of it. The CACHED one rolls the real 2025 packs onto the real 2026
blanks and scores the draft against the hand-made 2026 packs; it skips cleanly when a blank is not in the blank
cache (CI has none).
"""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from reportlab.pdfbase.pdfmetrics import stringWidth

from pdf_fixtures import make_acroform_pdf
from taxfill_core import anchor as A
from taxfill_core.fetch import cached_blank_path
from taxfill_core.schemas.formpack import load_pack

REPO = Path(__file__).resolve().parents[3]


def _script(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R = _script("rollover_draft")

ROOT = "topmostSubform[0]"
BOX_X = 470.0
TOP, PITCH = 700.0, 24.0

# (printed number, caption, widget, kind): one IRS-style row each, top-down. The year-keyed row's caption names
# the year; the "{year}" is filled per blank.
ROWS = [
    ("", "Your first name and middle initial", "f1_1[0]", "text"),
    ("1", "Wages, salaries, tips", "f1_2[0]", "text"),
    ("2", "Taxable interest", "f1_3[0]", "text"),
    ("3", "Ordinary dividends", "f1_4[0]", "text"),
    ("4", "Check if the statement is attached", "c1_1[0]", "checkbox"),
    ("5", "Add lines 1 through 3", "f1_5[0]", "text"),
    ("6", "Reserved for future use", "f1_6[0]", "text"),
    ("", "Days present in {year}", "f1_7[0]", "text"),
]

PACK = """\
form: "TEST"
jurisdiction: federal
tax_year: 2025
source_url: https://www.irs.gov/pub/irs-prior/ftest--2025.pdf
pdf_sha256: "{sha}"
acroform_root: "{root}"
fields:
  - {{ line: name, field: "Page1[0].f1_1[0]", type: text }}
  - {{ line: "1", field: "Page1[0].f1_2[0]", type: money }}
  - {{ line: "2", field: "Page1[0].f1_3[0]", type: money }}
  - {{ line: "3", field: "Page1[0].f1_4[0]", type: money, maxlen: 12 }}
  - {{ line: "4", field: "Page1[0].c1_1[0]", type: checkbox, on_state: "/1" }}
  - {{ line: "5", field: "Page1[0].f1_5[0]", type: money }}
  - {{ line: "6", field: "Page1[0].f1_6[0]", type: money }}
  - {{ line: "h.2025", field: "Page1[0].f1_7[0]", type: text }}
relations:
  - "5 == 1 + 2 + 3"
  - "1 == h.2025"
cross_form:
  - "5 == sched_x.L1e"
identity_fields: [name]
signature: {{ page: 1 }}
mailing: null
"""


def _leader(page: int, x: float, y: float, caption: str) -> tuple:
    start = x + stringWidth(caption, "Helvetica", 9) + 3
    dots = int((BOX_X - 22 - start) / stringWidth(".", "Helvetica", 9))
    return (page, start, y, "." * max(dots, 3))


def _blank(path: Path, *, year: int, root: str = ROOT, page: int = 1, cover: bool = False,
           change: dict | None = None) -> Path:
    """The synthetic blank. ``change`` maps a widget to its row on this blank: {"num", "caption", "row" (another row
    index: the widget and its printed row move there), "on" (a checkbox's on-state), "maxlen", "comb" (the comb
    /Ff flag), "name" (the widget renamed in place), "kind" (another widget kind, same name and row), "page" (the
    widget and its printed row move to that page, same place)}."""
    change = change or {}
    texts, fields = [], []
    for i, (num, caption, widget, kind) in enumerate(ROWS):
        c = change.get(widget, {})
        num, caption = c.get("num", num), c.get("caption", caption).format(year=year)
        kind, pg = c.get("kind", kind), c.get("page", page)
        y = TOP - c.get("row", i) * PITCH
        if num:
            texts += [(pg, 40, y, num), (pg, BOX_X - 18, y, num)]
        texts += [(pg, 60, y, caption), _leader(pg, 60, y, caption)]
        spec = {"name": f"{root}.Page1[0].{c.get('name', widget)}", "page": pg, "kind": kind, "hierarchical": True}
        if kind == "checkbox":
            spec |= {"x": BOX_X, "y": y - 3, "size": 10, "on_value": c.get("on", "/1")}
        else:
            spec |= {"x": BOX_X, "y": y - 4, "width": 90, "height": 14}
            if "maxlen" in c:
                spec["maxlen"] = c["maxlen"]
            if c.get("comb"):
                spec["comb"] = True
        fields.append(spec)
    if cover:
        texts += [(1, 72, 700, "Note: The draft you are looking for begins on the next page."),
                  (1, 72, 680, "Caution: DRAFT NOT FOR FILING")]
    return make_acroform_pdf(path, fields, texts=texts, draw_labels=False)


def _prior(tmp_path, change: dict | None = None, *, edit=lambda text: text) -> tuple[Path, Path]:
    """The prior blank and its valid pack; ``edit`` rewrites the pack text (one changed line or block per case)."""
    pdf = _blank(tmp_path / "prior.pdf", year=2025, change={"f1_4[0]": {"maxlen": 12}} | (change or {}))
    pack = tmp_path / "pack" / "pack.yaml"
    pack.parent.mkdir()
    text = PACK.format(sha=hashlib.sha256(pdf.read_bytes()).hexdigest(), root=ROOT)
    pack.write_text(edit(text), encoding="utf-8")
    load_pack(pack)  # the prior pack is itself valid
    return pack, pdf


@pytest.fixture
def prior(tmp_path):
    """(prior pack file, prior blank): the 2025 blank with /MaxLen 12 on line 3 and its valid pack."""
    return _prior(tmp_path)


def _roll(tmp_path, prior, name="new.pdf", url="https://www.irs.gov/pub/irs-prior/ftest--2026.pdf", **kw) -> dict:
    change = {"f1_4[0]": {"maxlen": 12}} | kw.pop("change", {})
    new = _blank(tmp_path / name, year=2026, change=change, **kw)
    return R.derive(prior[0], prior[1], new, source_url=url)


def _field(d: dict, key: str) -> dict:
    return next(f for f in d["fields"] if f["key"] == key)


def _items(d: dict, f: dict) -> list[dict]:
    return [i for i in d["items"] if i["id"] in f["review"]]


def _auto(d: dict) -> set[str]:
    return {f["key"] for f in d["fields"] if f["auto"]}


# ── the layout the cases rest on ─────────────────────────────────────────────


def test_the_synthetic_rows_are_what_the_anchor_licenses_at_its_top_tier(tmp_path):
    """Checked empirically first: the committed table gives these text rows the top tier, a checkbox at most med,
    and the name row no designator; every case below changes one thing from this."""
    amap = {a.field.rsplit(".", 1)[1]: a for a in A.anchor_widgets(_blank(tmp_path / "b.pdf", year=2026)).widgets}
    for widget, line in (("f1_2[0]", "1"), ("f1_3[0]", "2"), ("f1_4[0]", "3"), ("f1_5[0]", "5"), ("f1_6[0]", "6")):
        assert (amap[widget].printed_line, amap[widget].confidence) == (line, A.TOP), widget
    assert amap["c1_1[0]"].printed_line == "4" and amap["c1_1[0]"].confidence != A.TOP
    assert amap["f1_1[0]"].printed_line is None and amap["f1_7[0]"].printed_line is None
    assert amap["f1_3[0]"].label == "Taxable interest"


# ── (a)-(h): the acceptance rule ─────────────────────────────────────────────


def test_a_dual_agreement_is_accepted_and_only_it(tmp_path, prior):
    d = _roll(tmp_path, prior)
    assert _auto(d) == {"1", "2", "3", "5"}
    for key in ("1", "2", "3", "5"):
        f = _field(d, key)
        assert f["review"] == [] and f["field"] == f"Page1[0].{dict((r[0], r[2]) for r in ROWS)[key]}"
    assert d["summary"]["auto_accepted"] == 4 and d["summary"]["lost_bindings"] == 0
    rel = {r["prior"]: r for r in d["relations"]}
    assert rel["5 == 1 + 2 + 3"]["review"] is None          # every line it names was accepted
    assert d["header"]["acroform_root"] == ROOT and d["header"]["page_shift"] == 0


def test_b_the_anchor_disagreeing_with_carry_forward_is_critical(tmp_path, prior):
    """Name and place kept, but the line printed beside the box changed (3 -> 9)."""
    d = _roll(tmp_path, prior, change={"f1_4[0]": {"num": "9", "maxlen": 12}})
    f = _field(d, "3")
    assert not f["auto"] and f["field"] == "Page1[0].f1_4[0]"
    (item,) = _items(d, f)
    assert item["risk"] == "critical" and "reads line 9" in item["why"]
    assert _auto(d) == {"1", "2", "5"}
    assert next(r for r in d["relations"] if r["prior"] == "5 == 1 + 2 + 3")["review"]   # names line 3: open


def test_b_a_prior_binding_its_own_blank_does_not_confirm_is_not_accepted(tmp_path):
    """The prior pack says line 3, but the prior blank printed 8 beside that box; the new blank prints 3. B agrees on
    the new face only: the prior binding itself is unconfirmed, so nothing is accepted on its word."""
    prior = _prior(tmp_path, {"f1_4[0]": {"num": "8", "maxlen": 12}})
    d = _roll(tmp_path, prior)
    f = _field(d, "3")
    assert not f["auto"]
    (item,) = _items(d, f)
    assert item["risk"] == "high" and "on the prior blank the label anchor read line 8" in item["why"]


def test_c_same_line_number_with_a_new_caption_is_critical(tmp_path, prior):
    """Line 2 keeps its number, widget and place; its meaning changed (2026 Schedule 2 lines 6-12, Form 8959 10)."""
    d = _roll(tmp_path, prior, change={"f1_3[0]": {"caption": "Tax-exempt interest"}})
    f = _field(d, "2")
    assert not f["auto"]
    (item,) = _items(d, f)
    assert item["risk"] == "critical" and "caption changed" in item["why"] and "Tax-exempt interest" in item["why"]


def test_d_a_key_without_a_line_number_is_never_accepted(tmp_path, prior):
    d = _roll(tmp_path, prior)
    f = _field(d, "name")
    assert not f["auto"] and f["field"] == "Page1[0].f1_1[0]"
    (item,) = _items(d, f)
    assert item["kind"] == "non_line" and "no printed line designator" in item["why"]


def test_e_a_checkbox_is_never_accepted_and_a_missing_on_state_is_critical(tmp_path, prior):
    d = _roll(tmp_path, prior)
    f = _field(d, "4")
    assert not f["auto"]
    (item,) = _items(d, f)
    assert item["kind"] == "checkbox" and item["risk"] == "high" and "never accepted" in item["why"]
    d = _roll(tmp_path, prior, name="renumbered.pdf", change={"c1_1[0]": {"on": "/2"}})
    f = _field(d, "4")
    (item,) = _items(d, f)
    assert not f["auto"] and item["risk"] == "critical" and "on_state /1 is not a state" in item["why"]


def test_f_a_reserved_caption_is_refused_even_when_unchanged(tmp_path, prior):
    """Line 6 reads 'Reserved for future use' on both blanks: same number, same caption, top tier, and still refused."""
    d = _roll(tmp_path, prior)
    f = _field(d, "6")
    assert not f["auto"]
    (item,) = _items(d, f)
    assert item["risk"] == "critical" and "Reserved for future use" in item["why"]
    assert "caption changed" not in item["why"]


def test_g_a_reused_name_that_moved_is_lost_not_carried(tmp_path, prior):
    """f1_5 keeps its name but now sits three rows lower (72 pt > MOVE_LIMIT): a reused name, and nothing stands at
    its old place, so line 5 is lost (critical) and the moved widget is a new widget."""
    assert 3 * PITCH > R.MOVE_LIMIT
    d = _roll(tmp_path, prior, change={"f1_5[0]": {"row": 9}})
    f = _field(d, "5")
    assert f["field"] is None and not f["auto"]
    (item,) = _items(d, f)
    assert item["kind"] == "binding_lost" and item["risk"] == "critical" and "name reused" in item["why"]
    assert "line 5 beside Page1[0].f1_5[0]#0" in item["suggestion"]
    assert any(i["kind"] == "new_widget" and i["subject"].startswith("Page1[0].f1_5[0]#0") for i in d["items"])
    assert {x["key"] for x in d["lost"]} == {"5"}


def test_h_a_year_keyed_key_rolls_and_relations_follow(tmp_path, prior):
    d = _roll(tmp_path, prior)
    f = _field(d, "h.2026")
    assert f["prior_key"] == "h.2025" and f["field"] == "Page1[0].f1_7[0]" and not f["auto"]
    assert "year-keyed key rolled h.2025 -> h.2026" in _items(d, f)[0]["why"]
    rel = {r["prior"]: r for r in d["relations"]}
    assert rel["1 == h.2025"]["rule"] == "1 == h.2026" and rel["1 == h.2025"]["named"] == ["1", "h.2026"]
    assert rel["1 == h.2025"]["review"]
    cross = d["cross_form"][0]
    assert cross["rule"] == "5 == sched_x.L1e" and cross["named"] == ["5"] and cross["review"]


def test_relation_ranges_name_every_member():
    keys = ["1a", "1b", "1c", "1d", "1z", "f9_30", "f9_31", "f9_42", "2"]
    assert R.relation_lines("1z == sum(1a..1d)", keys) == {"1a", "1b", "1c", "1d", "1z"}
    assert R.relation_lines("2 == sum(f9_30..f9_42)", keys) == {"2", "f9_30", "f9_31", "f9_42"}
    assert R.relation_lines("2 == other.L1e + 1a", keys) == {"2", "1a"}


# ── structure: the root, the cover sheet, the join ───────────────────────────


def test_a_renamed_root_is_critical_and_bindings_follow_the_relative_name(tmp_path, prior):
    d = _roll(tmp_path, prior, root="form1[0]")
    assert d["header"]["acroform_root"] == "form1[0]" and d["header"]["prior_acroform_root"] == ROOT
    assert any(i["kind"] == "structure" and i["risk"] == "critical" and "form1[0]" in i["why"] for i in d["items"])
    assert _field(d, "2")["field"] == "Page1[0].f1_3[0]"


def test_a_draft_cover_sheet_shifts_pages_not_bindings(tmp_path, prior):
    d = _roll(tmp_path, prior, page=2, cover=True, url="https://www.irs.gov/pub/irs-dft/ftest--dft.pdf")
    assert d["header"]["page_shift"] == 1 and d["blocks"]["signature"] == {"page": 2}
    assert _auto(d) == {"1", "2", "3", "5"}
    assert d["header"]["source_status"] == "draft"
    assert any(i["subject"] == "draft_created" for i in d["items"])   # no footer stamp on this synthetic draft


def test_the_two_readers_must_agree_on_every_widget(tmp_path, prior, monkeypatch):
    real = A.anchor_widgets

    def shifted(path, **kw):
        amap = real(path, **kw)
        amap.widgets[2].rect = [v + 5 for v in amap.widgets[2].rect]
        return amap

    monkeypatch.setattr(R.A, "anchor_widgets", shifted)
    with pytest.raises(R.RolloverError, match="read_blank and the label anchor disagree"):
        _roll(tmp_path, prior)


def test_the_prior_blank_must_be_the_pinned_one(tmp_path, prior):
    other = _blank(tmp_path / "other.pdf", year=2024)
    with pytest.raises(R.RolloverError, match="not the prior pack's pinned blank"):
        R.derive(prior[0], other, other)


# ── (i)-(k): safety and determinism ──────────────────────────────────────────


@pytest.mark.parametrize("where", ["formpacks", "knowledge", "packages"])
def test_i_refuses_to_write_under_shipped_trees(tmp_path, where):
    (tmp_path / where).mkdir()
    with pytest.raises(R.RolloverError, match=f"under {where}/"):
        R.check_out_dir(tmp_path / where / "federal" / "2026" / "fx", repo=tmp_path)
    with pytest.raises(R.RolloverError):
        R.check_out_dir(REPO / where / "rollover-out")


def _case_insensitive(directory: Path) -> bool:
    probe = directory / "CaseProbe"
    probe.mkdir()
    try:
        return (directory / "caseprobe").exists()
    finally:
        probe.rmdir()


@pytest.mark.parametrize("where", ["FORMPACKS", "Formpacks", "Knowledge", "PACKAGES"])
def test_i_refuses_a_shipped_tree_in_another_letter_case(tmp_path, where):
    """macOS volumes are usually case-insensitive: FORMPACKS/ is formpacks/, and a guard comparing paths as typed
    once let a draft be written into the real tree."""
    for name in R.PROTECTED:
        (tmp_path / "other-checkout" / name).mkdir(parents=True)
    # Another checkout (not ``repo``): only the letter-case-blind name check can refuse it.
    with pytest.raises(R.RolloverError, match="refusing to write under"):
        R.check_out_dir(tmp_path / "other-checkout" / where / "federal" / "2027" / "fx", repo=tmp_path / "repo")
    if not _case_insensitive(tmp_path):
        pytest.skip("the tmp filesystem is case-sensitive: the variant is another directory (still refused by name)")
    with pytest.raises(R.RolloverError, match="refusing to write under"):
        R.check_out_dir(REPO / where / "federal" / "2027" / "fx")


def test_i_refuses_another_checkout_or_data_root(tmp_path, monkeypatch):
    """Any checkout's trees (the main repo seen from a worktree, a sibling worktree) and the data root
    taxfill_core.datadir resolves, even one whose tree is not named formpacks/ (compared by device and inode)."""
    other = tmp_path / "other-checkout"
    for name in ("formpacks", "knowledge", "packages"):
        (other / name).mkdir(parents=True)
        with pytest.raises(R.RolloverError, match=f"under {name}/"):
            R.check_out_dir(other / name / "x", repo=tmp_path / "repo")
    data = tmp_path / "data_root_trees"
    (data / "fp").mkdir(parents=True)
    (data / "kn").mkdir()
    assert R.check_out_dir(data / "fp" / "x", repo=tmp_path / "repo") == (data / "fp" / "x").resolve()
    monkeypatch.setattr(R.datadir, "formpacks_dir", lambda: data / "fp")
    monkeypatch.setattr(R.datadir, "knowledge_dir", lambda: data / "kn")
    for tree in ("fp", "kn"):
        with pytest.raises(R.RolloverError, match=f"under {tree}/"):
            R.check_out_dir(data / tree / "federal" / "2027" / "x", repo=tmp_path / "repo")
    alias = tmp_path / "alias"
    alias.symlink_to(other / "formpacks")
    with pytest.raises(R.RolloverError, match="under formpacks/"):
        R.check_out_dir(alias / "x", repo=tmp_path / "repo")


def test_i_refuses_a_non_empty_dir_and_never_touches_the_prior_pack(tmp_path, prior):
    out = tmp_path / "out"
    out.mkdir()
    (out / "keep.txt").write_text("x")
    with pytest.raises(R.RolloverError, match="never overwrites"):
        R.check_out_dir(out, repo=tmp_path / "repo")
    before = hashlib.sha256(prior[0].read_bytes()).hexdigest(), prior[0].stat().st_mtime_ns
    d = _roll(tmp_path, prior)
    with pytest.raises(R.RolloverError, match="never overwrites"):
        R.write(d, out)
    R.write(d, tmp_path / "fresh")
    assert (hashlib.sha256(prior[0].read_bytes()).hexdigest(), prior[0].stat().st_mtime_ns) == before
    assert sorted(p.name for p in (tmp_path / "fresh").iterdir()) == [
        "draft_pack.yaml", "evidence.json", "review.json", "review.md"]


def test_j_load_pack_refuses_the_draft(tmp_path, prior):
    d = _roll(tmp_path, prior)
    R.write(d, tmp_path / "out")
    draft = tmp_path / "out" / "draft_pack.yaml"
    text = draft.read_text(encoding="utf-8")
    assert text.startswith(f"# {R.DRAFT_MARK}") and "# REVIEW R" in text
    with pytest.raises(ValidationError, match="rollover_draft"):
        load_pack(draft)
    data = yaml.safe_load(text)
    assert data["tax_year"] == 2026 and data["source_status"] == "final"
    assert data["pdf_sha256"] == hashlib.sha256((tmp_path / "new.pdf").read_bytes()).hexdigest()
    assert data["identity_fields"] == ["name"] and data["signature"] == {"page": 1}


def test_k_two_runs_are_byte_identical(tmp_path, prior):
    new = _blank(tmp_path / "new.pdf", year=2026, change={"f1_4[0]": {"maxlen": 12}})
    for out in ("one", "two"):
        R.write(R.derive(prior[0], prior[1], new, source_url="https://www.irs.gov/pub/irs-prior/ftest--2026.pdf"),
                tmp_path / out)
    one = {p.name: p.read_bytes() for p in (tmp_path / "one").iterdir()}
    assert one == {p.name: p.read_bytes() for p in (tmp_path / "two").iterdir()} and len(one) == 4


def test_a_changed_maxlen_is_reviewed_and_carried(tmp_path, prior):
    d = _roll(tmp_path, prior, change={"f1_4[0]": {"maxlen": 14}})
    f = _field(d, "3")
    assert not f["auto"] and f["attrs"]["maxlen"] == 14
    assert "/MaxLen 12 -> 14" in _items(d, f)[0]["why"]


# ── one guard per case: each fails if its guard is loosened ────────────────


def _patched_anchor(monkeypatch, edit) -> None:
    """Run ``edit(widget_anchor)`` on every widget the label anchor returns, on both blanks."""
    real = A.anchor_widgets

    def patched(path, **kw):
        amap = real(path, **kw)
        for a in amap.widgets:
            edit(a)
        return amap

    monkeypatch.setattr(R.A, "anchor_widgets", patched)


def test_a_renamed_widget_at_the_same_place_is_a_position_match_never_accepted(tmp_path, prior):
    """f1_3 is renamed f1_30 in place, row text unchanged: B agrees at the top tier with the same caption, but A
    found the widget only by position, which never stands alone."""
    d = _roll(tmp_path, prior, change={"f1_3[0]": {"name": "f1_30[0]"}})
    f = _field(d, "2")
    assert f["field"] == "Page1[0].f1_30[0]" and not f["auto"]
    (item,) = _items(d, f)
    assert item["risk"] == "high" and "matched by position only" in item["why"]
    assert not any(i["kind"] == "new_widget" for i in d["items"])
    assert _auto(d) == {"1", "3", "5"}


def test_a_changed_field_flag_is_reviewed(tmp_path, prior):
    """Line 3's box keeps name, place, /MaxLen and caption, but turns comb (/Ff)."""
    d = _roll(tmp_path, prior, change={"f1_4[0]": {"maxlen": 12, "comb": True}})
    f = _field(d, "3")
    assert not f["auto"] and f["field"] == "Page1[0].f1_4[0]"
    (item,) = _items(d, f)
    assert item["risk"] == "high" and "/Ff" in item["why"]


def test_a_kept_name_whose_widget_kind_changed_is_critical(tmp_path, prior):
    """f1_3 keeps its name and row but is now a checkbox: the text binding of line 2 has no widget."""
    d = _roll(tmp_path, prior, change={"f1_3[0]": {"kind": "checkbox"}})
    f = _field(d, "2")
    assert f["field"] is None and not f["auto"]
    (item,) = _items(d, f)
    assert item["risk"] == "critical" and "name kept but the widget kind changed: text -> checkbox" in item["why"]


def test_the_anchor_below_its_top_tier_is_never_accepted(tmp_path, prior, monkeypatch):
    """Everything else agrees on line 2; only B's tier is med."""
    _patched_anchor(monkeypatch, lambda a: setattr(a, "confidence", A.MED) if a.field.endswith("f1_3[0]") else None)
    d = _roll(tmp_path, prior)
    f = _field(d, "2")
    assert not f["auto"]
    (item,) = _items(d, f)
    assert item["risk"] == "medium" and "below the top tier" in item["why"]
    assert _auto(d) == {"1", "3", "5"}


def test_a_checkbox_the_anchor_puts_at_its_top_tier_is_still_never_accepted(tmp_path, prior, monkeypatch):
    """The explicit checkbox guard, not the anchor's own cap, keeps line 4 out: B reads 4 at the top tier with the
    same caption on both blanks, and it is still reviewed."""
    _patched_anchor(monkeypatch, lambda a: setattr(a, "confidence", A.TOP) if a.field.endswith("c1_1[0]") else None)
    d = _roll(tmp_path, prior)
    f = _field(d, "4")
    assert not f["auto"]
    (item,) = _items(d, f)
    assert item["kind"] == "checkbox" and "never accepted" in item["why"] and "caption" not in item["why"]


def test_a_widget_moved_to_another_page_is_lost_and_what_names_it_is_raised(tmp_path, prior):
    """f1_1 (name) and f1_3 (line 2) move to page 2 at the same rectangle: a name on another page is not carried.
    The relation naming line 2 now names a line absent from the draft (critical), and identity_fields names a key the
    draft lost (high)."""
    d = _roll(tmp_path, prior, change={"f1_1[0]": {"page": 2}, "f1_3[0]": {"page": 2}})
    for key in ("2", "name"):
        f = _field(d, key)
        assert f["field"] is None and not f["auto"], key
        (item,) = _items(d, f)
        assert item["kind"] == "binding_lost" and "another page" in item["why"], key
    rel = next(r for r in d["relations"] if r["prior"] == "5 == 1 + 2 + 3")
    (item,) = [i for i in d["items"] if i["id"] == rel["review"]]
    assert item["risk"] == "critical" and "absent from the draft (its binding was lost): ['2']" in item["why"]
    (block,) = [i for i in d["items"] if i["kind"] == "block" and i["subject"] == "identity_fields"]
    assert block["risk"] == "high" and "['name']" in block["why"]
    assert next(i for i in d["items"] if i["subject"] == "signature")["risk"] == "low"


def test_the_join_refuses_a_kind_disagreement(tmp_path, prior, monkeypatch):
    _patched_anchor(monkeypatch, lambda a: setattr(a, "kind", "checkbox") if a.field.endswith("f1_3[0]") else None)
    with pytest.raises(R.RolloverError, match="kind text / checkbox"):
        _roll(tmp_path, prior)


def test_mirror_urls_of_the_prior_blank_are_dropped_with_an_item(tmp_path):
    url = "https://www.irs.gov/pub/irs-prior/ftest--2025.pdf"
    prior = _prior(tmp_path, edit=lambda t: t.replace(
        "acroform_root:", f"mirror_urls: [https://web.archive.org/web/20250101000000id_/{url}]\nacroform_root:"))
    assert load_pack(prior[0]).mirror_urls
    d = _roll(tmp_path, prior)
    assert "mirror_urls" not in d["blocks"]
    (item,) = [i for i in d["items"] if i["subject"] == "mirror_urls"]
    assert item["kind"] == "block" and item["risk"] == "medium" and "dropped" in item["why"]
    R.write(d, tmp_path / "out")
    assert "mirror_urls" not in yaml.safe_load((tmp_path / "out" / "draft_pack.yaml").read_text(encoding="utf-8"))


def test_the_oldest_column_of_a_six_year_line_rolls(tmp_path):
    """Form 8843 line 7 lists six years (7.2019..7.2024 on the 2025 form): every one rolls, the oldest included."""
    assert [R.roll_year_key(f"7.{y}", 2025, 1) for y in range(2019, 2025)] == [f"7.{y}" for y in range(2020, 2026)]
    assert R.roll_year_key("7.2014", 2025, 1) is None and R.roll_year_key("line_3", 2025, 1) is None
    prior = _prior(tmp_path, edit=lambda t: t.replace("h.2025", "h.2019"))
    d = _roll(tmp_path, prior)
    f = _field(d, "h.2020")
    assert f["prior_key"] == "h.2019" and not f["auto"]
    assert "year-keyed key rolled h.2019 -> h.2020" in _items(d, f)[0]["why"]


def test_a_caption_unreadable_on_both_blanks_is_critical_but_sorted_after_evidence(tmp_path):
    """Line 2 prints no caption on either blank: B reads line 2 at the top tier with no label, and nothing confirms
    the meaning held. It is critical with basis 'unconfirmed', after line 6's reserved caption (basis 'change')."""
    prior = _prior(tmp_path, {"f1_3[0]": {"caption": ""}})
    d = _roll(tmp_path, prior, change={"f1_3[0]": {"caption": ""}})
    f = _field(d, "2")
    assert not f["auto"]
    (item,) = _items(d, f)
    assert item["risk"] == "critical" and item["basis"] == "unconfirmed"
    assert "caption unreadable on both blanks" in item["why"]
    (reserved,) = _items(d, _field(d, "6"))
    assert reserved["basis"] == "change" and reserved["id"] < item["id"]


def test_a_caption_differing_only_in_its_designator_is_unconfirmed_not_a_change():
    """2026 Form 1040 line 1f: '... Form 8839, line 31 f' -> '... line 31 1 f'. A changed cited line is a change."""
    old, new = "from form 8839, line 31 f", "from form 8839, line 31 1 f"
    assert R._bare(old, "1f") == R._bare(new, "1f") == "from form 8839, line 31"
    assert R._bare("from form 8839, line 32 f", "1f") != R._bare(old, "1f")


def test_relation_ranges_expand_by_letter_not_by_pack_order():
    """Pack order 1d, 1a, 1c, 1b: only the digit+letter expansion names 1b and 1c."""
    assert R.relation_lines("1z == sum(1a..1d)", ["1d", "1a", "1c", "1b", "1z"]) == {"1a", "1b", "1c", "1d", "1z"}


def test_the_draft_is_checked_before_anything_is_written(tmp_path, prior, monkeypatch):
    d = _roll(tmp_path, prior)
    good = R.draft_pack_text(d)
    R.check_draft_text(good, d)
    bad = {
        "not yaml": good + "fields: [\n",
        "no block": good.replace("rollover_draft:", "rollover_note:"),
        "a field changed": good.replace("Page1[0].f1_3[0]", "Page1[0].f1_9[0]"),
        "a header value changed": good.replace("tax_year: 2026", "tax_year: 2027"),
    }
    for why, text in bad.items():
        with pytest.raises(R.RolloverError, match="internal"):
            R.check_draft_text(text, d)
    monkeypatch.setattr(R, "draft_pack_text", lambda _d: bad["a field changed"])
    with pytest.raises(R.RolloverError, match="does not read back"):
        R.write(d, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_header_values_are_quoted(tmp_path, prior):
    """A source URL holding ' #' or ': ' reads back whole (the header goes through the YAML dumper, and the read-back
    check compares it)."""
    url = "https://www.irs.gov/pub/irs-prior/ftest--2026.pdf #frag: x"
    d = _roll(tmp_path, prior, url=url)
    R.write(d, tmp_path / "out")
    assert yaml.safe_load((tmp_path / "out" / "draft_pack.yaml").read_text(encoding="utf-8"))["source_url"] == url


def test_write_never_overwrites_a_file_that_appeared_after_the_check(tmp_path, prior, monkeypatch):
    d = _roll(tmp_path, prior)
    out = tmp_path / "out"
    real = R.check_out_dir

    def racing(path, *a, **kw):
        checked = real(path, *a, **kw)
        checked.mkdir(parents=True, exist_ok=True)
        (checked / "review.md").write_text("someone else's", encoding="utf-8")
        return checked

    monkeypatch.setattr(R, "check_out_dir", racing)
    with pytest.raises(R.RolloverError, match="never overwrites"):
        R.write(d, out)
    assert (out / "review.md").read_text(encoding="utf-8") == "someone else's"


# ── the cached layer: the real 2025 -> 2026 rollover ────────────────────────


def _real(form: str) -> tuple[dict, dict]:
    prior_file = REPO / "formpacks" / "federal" / "2025" / form / "pack.yaml"
    truth_file = REPO / "formpacks" / "federal" / "2026" / form / "pack.yaml"
    blanks = []
    for f in (prior_file, truth_file):
        pack = load_pack(f)
        path = cached_blank_path(pack.source_url, pack.pdf_sha256)
        if path is None:
            pytest.skip(f"{pack.source_url} is not in the blank cache")
        blanks.append(path)
    d = R.derive(prior_file, blanks[0], blanks[1], source_url=load_pack(truth_file).source_url)
    return d, R.compare_truth(d, truth_file)


def _not_auto(d: dict, keys) -> None:
    by_key = {f["key"]: f for f in d["fields"]}
    for key in keys:
        assert key in by_key and not by_key[key]["auto"] and by_key[key]["review"], key


@pytest.mark.parametrize("form", ["sched_2", "f8959", "f5329", "f1040", "sched_3", "sched_oi", "sched_8812", "f8962"])
def test_real_2025_to_2026_has_no_wrong_auto_accept(form):
    d, truth = _real(form)
    assert truth["auto_accepted_wrong"] == []
    assert truth["proposed_wrong_all_in_review"] is True and truth["root_same"] is True
    assert all(f["review"] for f in d["fields"] if not f["auto"])


KNOWN_2026 = {
    "sched_2": ["6", "7", "8", "9", "10", "11", "12"],   # lines 6-12 repurposed under the same numbers
    "f8959": ["10", "15"],                               # lines 10 and 15 changed meaning
    "sched_8812": ["1"],                                 # line 1 now refers to Form 1040 line 11b
    "sched_3": ["5b"],                                   # 5b reads "Reserved for future use"
    "f8962": ["27", "28"],                               # 27 and 28 reserved
}


@pytest.mark.parametrize("form", sorted(KNOWN_2026))
def test_real_known_2026_changes_land_in_review(form):
    """One test per form, so a blank missing from the cache skips only its own form."""
    d, _ = _real(form)
    _not_auto(d, KNOWN_2026[form])
    if form == "sched_8812":
        f = next(f for f in d["fields"] if f["key"] == "1")
        assert any("caption changed" in i["why"] and i["risk"] == "critical" for i in _items(d, f))
    if form == "sched_3":
        f = next(f for f in d["fields"] if f["key"] == "5b")
        assert any("Reserved for future use" in i["why"] for i in _items(d, f))


def test_real_f5329_reused_preparer_names_land_in_review():
    d, _ = _real("f5329")        # f3_8..f3_13 went from the preparer block to lines 56-61
    reused = [f for f in d["fields"] if f["field"] and any(f["field"].endswith(f"f3_{n}[0]") for n in range(8, 14))]
    assert all(not f["auto"] for f in reused)
    assert all(not f["auto"] for f in d["fields"] if f["key"].startswith("preparer."))


def test_real_f1040_renumbered_filing_status_is_critical():
    d, _ = _real("f1040")        # c1_8 renumbered: the old mfj export value now names another box
    status = [f for f in d["fields"] if f["key"].startswith("filing_status.")]
    assert status and not any(f["auto"] for f in status)
    mfj = next(f for f in status if f["key"] == "filing_status.mfj")
    assert any(i["risk"] == "critical" for i in _items(d, mfj))


def test_real_sched_oi_year_keys_and_maxlen_land_in_review():
    d, _ = _real("sched_oi")     # h.2023..h.2025 roll to h.2024..h.2026; the date boxes went from 8 to 10 cells
    years = {f["key"]: f for f in d["fields"] if f["prior_key"].startswith("h.20")}
    assert set(years) == {"h.2024", "h.2025", "h.2026"} and not any(f["auto"] for f in years.values())
    dates = [f for f in d["fields"] if f["key"].startswith("g.visit_")]
    assert dates and not any(f["auto"] for f in dates)
    assert all("/MaxLen 8 -> 10" in _items(d, f)[0]["why"] for f in dates)


def test_real_f8843_every_year_column_rolls():
    d, _ = _real("f8843")        # lines 7 and 11 list six years: 7.2019..7.2024 -> 7.2020..7.2025
    keys = {f["key"] for f in d["fields"]}
    for line in ("7", "11"):
        assert {f"{line}.{y}" for y in range(2020, 2026)} <= keys and f"{line}.2019" not in keys, line
