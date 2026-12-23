"""The TY2026 state cohort as a whole (ROADMAP JS7a, 2026-12-22): what the tools say about a year whose state packs land
one by one while the federal year is still planning-only. Per-form tests: test_az140_2026 / _nj1040_ / _va760_2026."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import taxfill_mcp.server as server
from taxfill_core.file_and_pay import file_and_pay
from taxfill_core.filing_summary import FilingManifestItem, filing_summary
from taxfill_core.filler import fill_form
from taxfill_core.knowledge import ProvisionalPackError, provisional_marker
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.sources import get_sources
from taxfill_core.state_sources import PARTIAL_STATE_YEARS, registry_year
from taxfill_core.verify import verify_filing, verify_form

REPO = Path(__file__).resolve().parents[3]
KNOWLEDGE = REPO / "knowledge"
FORMS = {"az": "az140", "nj": "nj1040", "va": "va760"}
STATES = sorted(FORMS)

planning = pytest.mark.skipif(provisional_marker("federal", 2026) is None,
                              reason="the federal 2026 pack is filing-grade: a 2026 state return may be filed")


def _pack(st: str, year: int = 2026):
    return load_pack(REPO / "formpacks" / "states" / st / str(year) / FORMS[st] / "pack.yaml")


def test_the_cohort_is_these_states():
    assert set(STATES) == PARTIAL_STATE_YEARS[2026]


# ── planning-only: a state return is filed on the federal return of its year ──────────────────────────────────


@planning
@pytest.mark.parametrize("st", STATES)
def test_a_2026_state_form_is_refused_outside_rehearsal(st, tmp_path):
    pack, out = _pack(st), tmp_path / "out.pdf"
    with pytest.raises(ProvisionalPackError, match=f"refusing to fill a form for states/{st} 2026.*federal 2026"):
        fill_form(pack, {}, tmp_path / "missing.pdf", out)
    assert not out.exists()
    with pytest.raises(ProvisionalPackError, match="refusing to verify a form"):
        verify_form(pack, {})
    with pytest.raises(ProvisionalPackError, match="refusing to verify a filing"):
        verify_filing([{"form_key": FORMS[st], "pack": pack, "fields": {}}])


@planning
@pytest.mark.parametrize("st", STATES)
def test_a_2026_state_figure_and_filing_steps_say_projection(st):
    got = server.calc("state_tax", {"state": st, "year": 2026, "taxable_base": 80000, "filing_status": "single"})
    assert got["provisional"]["status"] == "planning_only" and "PROJECTION" in got["provisional"]["meaning"]
    for amended in (False, True):
        item = FilingManifestItem(form="state return", tax_year=2026, jurisdiction=f"states/{st}", bottom_line=100,
                                  amended=amended)
        assert filing_summary([item]).items[0].notes[0].startswith("NOT READY TO FILE")
        assert file_and_pay([item]).returns[0].notes[0].startswith("NOT READY TO FILE")


@pytest.mark.parametrize("st", STATES)
def test_a_2025_state_return_is_unchanged(st):
    assert provisional_marker(f"states/{st}", 2025) is None
    got = server.calc("state_tax", {"state": st, "year": 2025, "taxable_base": 80000, "filing_status": "single"})
    assert "provisional" not in got
    item = FilingManifestItem(form="state return", tax_year=2025, jurisdiction=f"states/{st}", bottom_line=100)
    assert not any("NOT READY" in n for n in filing_summary([item]).items[0].notes + file_and_pay([item]).returns[0].notes)


def test_the_marker_follows_the_federal_pack_of_the_knowledge_dir(tmp_path):
    assert provisional_marker("states/va", 2026, base_dir=tmp_path) is None  # no federal pack at all
    (tmp_path / "federal").mkdir()
    text = (KNOWLEDGE / "federal" / "2026.yaml").read_text(encoding="utf-8")
    (tmp_path / "federal" / "2026.yaml").write_text(text, encoding="utf-8")
    federal = provisional_marker("federal", 2026, base_dir=tmp_path)
    assert (provisional_marker("states/va", 2026, base_dir=tmp_path) is None) == (federal is None)
    # Kept by the version of the file, and read again when it changes: a server runs on while a year becomes final.
    law = {key: value for key, value in yaml.safe_load(text).items() if key != "provisional"}
    for marked in (law | {"provisional": {"status": "planning_only", "authored": "2026-12-23"}}, law):
        (tmp_path / "federal" / "2026.yaml").write_text(yaml.safe_dump(marked), encoding="utf-8")
        for jurisdiction in ("federal", "states/va"):
            assert (provisional_marker(jurisdiction, 2026, base_dir=tmp_path) is None) == (marked is law)


# ── get_sources: the year asked for, never last year's documents ──────────────────────────────────────────────


@pytest.mark.parametrize("st", STATES)
@pytest.mark.parametrize("topic", ["credits", "tax_rates_and_brackets", "forms_and_instructions", "law_changes",
                                   "due date", "mailing address", "payment"])
def test_get_sources_2026_is_built_from_the_2026_pack(st, topic):
    own = {row["url"] for row in yaml.safe_load((KNOWLEDGE / "states" / st / "2026.yaml").read_text())["sources"]}
    got = get_sources(topic, 2026, f"states/{st}", base_dir=KNOWLEDGE)
    assert got.matched and not got.notes
    assert {s.url for s in got.sources} <= own
    assert all("2025" not in s.url and "covers 2026" in s.cadence for s in got.sources)
    assert "TY2026" in got.change_channels[0].answers


@pytest.mark.parametrize("st", STATES)
def test_a_year_after_the_partial_one_gets_the_newest_pack_and_says_so(st):
    got = get_sources("credits", 2027, f"states/{st}", base_dir=KNOWLEDGE)
    assert got.matched and all("2025" not in s.url for s in got.sources)
    assert f"sources of the {st.upper()} 2026 pack" in got.notes[0]


def test_the_registry_file_leaves_a_partial_year_out():
    assert registry_year("va", [2023, 2024, 2025, 2026]) == 2025
    assert registry_year("ca", [2023, 2024, 2025]) == 2025
    assert registry_year("ca", [2025, 2026]) == 2026     # not on the list, so not partial
    assert registry_year("va", [2026]) == 2026 and registry_year("va", []) is None


def test_the_packs_are_exactly_what_the_assembler_writes_from_the_kept_facts(tmp_path):
    """The assembler's rule: a cohort's input file is kept, so the packs can be rebuilt and are never hand-edited."""
    done = subprocess.run([sys.executable, str(REPO / "scripts" / "assemble_state_knowledge.py"), "--year", "2026",
                           "--input", str(REPO / "scripts" / "worklists" / "state_knowledge_ty2026_facts.json"),
                           "--knowledge-dir", str(tmp_path)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    for st in STATES:
        rel = Path("states") / st / "2026.yaml"
        assert (tmp_path / rel).read_bytes() == (KNOWLEDGE / rel).read_bytes(), st
