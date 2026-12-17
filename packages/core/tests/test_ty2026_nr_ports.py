"""Compare TY2026 Schedule NEC, Schedule OI and Form 8995 bindings with the previous year."""

from __future__ import annotations

import re
from pathlib import Path

from taxfill_core.schemas.formpack import FormPack, load_pack

FED = Path(__file__).resolve().parents[3] / "formpacks" / "federal"


def _pack(year: int, key: str) -> FormPack:
    return load_pack(FED / str(year) / key / "pack.yaml")


def _bindings(pack: FormPack) -> dict[str, dict]:
    return {f.line: f.model_dump(exclude={"line"}) for f in pack.fields}


def test_sched_nec_2026_is_the_2025_map_on_the_final():
    old, new = _pack(2025, "sched_nec"), _pack(2026, "sched_nec")
    assert (new.tax_year, new.source_status, new.draft_created) == (2026, "final", None)
    assert new.source_url == "https://www.irs.gov/pub/irs-prior/f1040nrn--2026.pdf"
    assert new.pdf_sha256 == "07ca2b168191e2e91af52dc19d4c6fd510b01ca7494f0b152b38f7e562bbe59a"
    assert new.acroform_root == old.acroform_root
    assert _bindings(new) == _bindings(old)  # f1040nrn.txt: 137 -> 137 widgets, empty name diff
    assert new.relations == old.relations
    assert new.cross_form == ["15 == f1040nr.23a"]
    assert "23a" in {f.line for f in _pack(2026, "f1040nr").fields}
    assert (new.signature, new.mailing) == (None, None)


def test_sched_oi_2026_rolls_item_h_and_expands_item_g_dates():
    old, new = _pack(2025, "sched_oi"), _pack(2026, "sched_oi")
    assert (new.tax_year, new.source_status, new.draft_created) == (2026, "final", None)
    assert new.source_url == "https://www.irs.gov/pub/irs-prior/f1040nro--2026.pdf"
    assert new.pdf_sha256 == "11eb73f0687abd3d3f5712732e66d752dc54c6d70436cb03d98a6e2299b1813b"
    rolled = {"h.2023": "h.2024", "h.2024": "h.2025", "h.2025": "h.2026"}  # "2024 , 2025 , and 2026"
    expected = {rolled.get(line, line): b for line, b in _bindings(old).items()}
    visits = [b for line, b in expected.items() if line.startswith("g.visit_")]
    assert len(visits) == 16
    for binding in visits:
        binding["maxlen"] = 10
    assert _bindings(new) == expected
    assert new.relations == old.relations
    assert new.cross_form == []
    # The 1040-NR leg that names this pack now resolves.
    assert "1k == sched_oi.1e" in _pack(2026, "f1040nr").cross_form
    assert "1e" in {f.line for f in new.fields}


def _f8995_2026_field(field: str) -> str:
    field = re.sub(r"\.f1_0(\d)\[0\]$", r".f1_\1[0]", field)
    return field.replace("Line2_ReadOrder[0].", "").replace("Line6_ReadOrder[0].", "")


def test_f8995_2026_draft_bindings():
    old, new = _pack(2025, "f8995"), _pack(2026, "f8995")
    assert (new.tax_year, new.source_status, new.draft_created) == (2026, "draft", "5/1/26")
    assert new.source_url == "https://www.irs.gov/pub/irs-dft/f8995--dft.pdf"
    assert new.pdf_sha256 == "d698390e2990de21b8df9ccb485f9309b817707d4871581118337bf7c1b14fd8"
    was, now = _bindings(old), _bindings(new)
    carried = [line for line in was if line not in {"16", "17"}]
    for line in carried:  # name, TIN, the line-1 table and lines 2-15: renamed widgets only
        assert now[line] == {**was[line], "field": _f8995_2026_field(was[line]["field"])}, line
    assert {line: now[line]["field"] for line in ("16", "17", "18", "19", "20")} == {
        "16": "Page1[0].f1_32[0]",   # NEW minimum deduction (f1_32 held the 2025 line 16 carryforward)
        "17": "Page1[0].f1_33[0]",   # NEW deduction line
        "18": "Page1[0].f1_34[0]",   # 2025 line 16
        "19": "Page1[0].f1_35[0]",   # 2025 line 17
        "20": "Page1[0].Checkbox8pt[0]",
    }
    assert now["20"]["type"] == "checkbox" and now["20"]["on_state"]
    assert len(new.fields) == 36  # f8995.txt: 36 widgets on the draft
    assert {"17 == max(15, 16)", "15 == min(10, 14)", "11 == min(11, 403500)",
            "max(18, -18) == max(0, max(3, -3) - 2)", "max(19, -19) == max(0, max(7, -7) - 6)"} <= set(new.relations)
    assert not any(re.search(r"\b394600\b|max\(1[67], -1[67]\)", r) for r in new.relations)
    assert new.cross_form == ["17 == f1040.13b", "17 == f1040nr.13b"]
    for parent in ("f1040", "f1040nr"):
        assert "13b" in {f.line for f in _pack(2026, parent).fields}
