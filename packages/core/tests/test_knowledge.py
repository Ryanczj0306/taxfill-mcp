"""Knowledge pack loader tests (knowledge.py, M1).

Offline by design: tests load the real shipped pack
(knowledge/federal/2023.yaml) from disk and build broken variants in
memory / tmp_path. No real taxpayer data is involved — knowledge packs
contain only published IRS figures.
"""

import copy
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from taxfill_core.knowledge import EffectiveLawChange, KnowledgePack, load_knowledge

REPO_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
FEDERAL_2023 = KNOWLEDGE_DIR / "federal" / "2023.yaml"


@pytest.fixture(scope="module")
def pack_2023() -> KnowledgePack:
    return load_knowledge("federal", 2023, base_dir=KNOWLEDGE_DIR)


@pytest.fixture()
def raw_2023() -> dict:
    return yaml.safe_load(FEDERAL_2023.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Loading the real shipped pack
# ---------------------------------------------------------------------------


def test_real_pack_loads_and_identifies_itself(pack_2023):
    assert pack_2023.jurisdiction == "federal"
    assert pack_2023.tax_year == 2023


def test_default_base_dir_resolves_source_checkout():
    pack = load_knowledge("federal", 2023)
    assert pack.tax_year == 2023


def test_rate_schedules_match_rev_proc_2022_38(pack_2023):
    schedules = pack_2023.tax.rate_schedules.schedules
    assert set(schedules) == {
        "single",
        "married_filing_jointly",
        "married_filing_separately",
        "head_of_household",
    }
    for brackets in schedules.values():
        assert len(brackets) == 7  # seven rates: 10/12/22/24/32/35/37
        assert brackets[0].over == 0
        assert brackets[-1].but_not_over is None
    # Spot-check published boundaries (Rev. Proc. 2022-38, Section 3.01).
    single = schedules["single"]
    assert [b.but_not_over for b in single[:-1]] == [11000, 44725, 95375, 182100, 231250, 578125]
    assert single[2].rate == Decimal("0.22")
    mfj = schedules["married_filing_jointly"]
    assert [b.but_not_over for b in mfj[:-1]] == [22000, 89450, 190750, 364200, 462500, 693750]
    mfs = schedules["married_filing_separately"]
    assert mfs[-1].over == 346875
    hoh = schedules["head_of_household"]
    assert [b.but_not_over for b in hoh[:-1]] == [15700, 59850, 95350, 182100, 231250, 578100]


def test_rates_are_exact_decimals_not_float_artifacts(pack_2023):
    rates = [b.rate for b in pack_2023.tax.rate_schedules.schedules["single"]]
    assert rates == [
        Decimal("0.1"),
        Decimal("0.12"),
        Decimal("0.22"),
        Decimal("0.24"),
        Decimal("0.32"),
        Decimal("0.35"),
        Decimal("0.37"),
    ]


def test_tax_table_structure_matches_published_booklet(pack_2023):
    table = pack_2023.tax.tax_table
    assert table.applies_below == 100000
    assert table.rounding == "half_up"
    bands = [(b.at_least, b.below, b.row_width) for b in table.row_bands]
    # The published bottom rows: [0,5), [5,15), [15,25), then $25-wide rows
    # to 3,000, then $50-wide rows to 100,000.
    assert bands == [(0, 5, 5), (5, 25, 10), (25, 3000, 25), (3000, 100000, 50)]
    assert pack_2023.tax.tax_computation_worksheet.applies_at_or_above == 100000


def test_standard_deduction_matches_rev_proc(pack_2023):
    spec = pack_2023.tax.standard_deduction
    assert spec.amounts == {
        "single": 13850,
        "married_filing_jointly": 27700,
        "married_filing_separately": 13850,
        "head_of_household": 20800,
    }
    assert spec.additional_aged_or_blind.married == 1500
    assert spec.additional_aged_or_blind.unmarried == 1850


def test_se_tax_params_match_schedule_se(pack_2023):
    se = pack_2023.tax.se_tax
    assert se.net_earnings_factor == Decimal("0.9235")
    assert se.ss_rate == Decimal("0.124")
    assert se.medicare_rate == Decimal("0.029")
    assert se.ss_wage_base == 160200
    assert se.minimum_net_earnings == 400


def test_every_block_carries_an_official_citation(pack_2023):
    tax = pack_2023.tax
    for block in (
        tax.rate_schedules,
        tax.tax_table,
        tax.tax_computation_worksheet,
        tax.standard_deduction,
        tax.se_tax,
    ):
        assert block.citation.url.startswith("https://www.irs.gov/")
        assert block.citation.source.strip()


# ---------------------------------------------------------------------------
# Prescriptive loader errors
# ---------------------------------------------------------------------------


def test_missing_year_names_exact_path_and_freshness_protocol():
    with pytest.raises(FileNotFoundError) as excinfo:
        load_knowledge("federal", 2099, base_dir=KNOWLEDGE_DIR)
    message = str(excinfo.value)
    # The path is named relative to the knowledge tree, never absolutely (Phase K JK27: the message reaches the
    # agent's transcript, and an installed copy's absolute path holds the user's home folder).
    assert "knowledge/federal/2099.yaml" in message
    assert str(KNOWLEDGE_DIR) not in message
    assert "freshness protocol" in message
    assert "sources.yaml" in message


def test_bad_jurisdiction_rejected_prescriptively():
    for bad in ("Federal", "states/CA", "california", "states/cali"):
        with pytest.raises(ValueError, match="two-letter lowercase"):
            load_knowledge(bad, 2023, base_dir=KNOWLEDGE_DIR)


def test_missing_base_dir_tells_caller_what_to_pass(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"base_dir=<path"):
        load_knowledge("federal", 2023, base_dir=tmp_path / "does-not-exist")


def test_non_mapping_yaml_rejected(tmp_path):
    pack_dir = tmp_path / "federal"
    pack_dir.mkdir()
    (pack_dir / "2023.yaml").write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_knowledge("federal", 2023, base_dir=tmp_path)


def test_year_mismatch_between_filename_and_content(tmp_path, raw_2023):
    pack_dir = tmp_path / "federal"
    pack_dir.mkdir()
    # The real 2023 content saved under the wrong filename must not load.
    (pack_dir / "2024.yaml").write_text(yaml.safe_dump(raw_2023), encoding="utf-8")
    with pytest.raises(ValueError, match=r"declares jurisdiction 'federal', tax_year 2023"):
        load_knowledge("federal", 2024, base_dir=tmp_path)


# ---------------------------------------------------------------------------
# Schema validation (broken in-memory variants of the real pack)
# ---------------------------------------------------------------------------


def test_bracket_gap_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["rate_schedules"]["schedules"]["single"][1]["over"] = 12000  # gap after 11,000
    with pytest.raises(ValidationError, match="contiguous"):
        KnowledgePack.model_validate(raw)


def test_missing_filing_status_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    del raw["tax"]["rate_schedules"]["schedules"]["head_of_household"]
    with pytest.raises(ValidationError, match="missing: head_of_household"):
        KnowledgePack.model_validate(raw)


def test_unbounded_middle_bracket_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["rate_schedules"]["schedules"]["single"][2]["but_not_over"] = None
    with pytest.raises(ValidationError, match="only the top bracket is unbounded"):
        KnowledgePack.model_validate(raw)


def test_row_band_not_tiling_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["tax_table"]["row_bands"][3]["row_width"] = 30  # 97,000 span not divisible
    with pytest.raises(ValidationError, match="multiple of row_width"):
        KnowledgePack.model_validate(raw)


def test_row_band_gap_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["tax_table"]["row_bands"][2]["at_least"] = 50  # gap after 25 (span stays divisible)
    with pytest.raises(ValidationError, match="no gaps"):
        KnowledgePack.model_validate(raw)


def test_table_worksheet_boundary_mismatch_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["tax_computation_worksheet"]["applies_at_or_above"] = 50000
    with pytest.raises(ValidationError, match="must equal tax_table.applies_below"):
        KnowledgePack.model_validate(raw)


def test_non_gov_citation_url_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["se_tax"]["citation"]["url"] = "somewhere/on/disk.pdf"
    with pytest.raises(ValidationError, match="https://"):
        KnowledgePack.model_validate(raw)


# ---------------------------------------------------------------------------
# effective_law_changes — typed, cited, status-enforced (dev plan section 7(2))
# ---------------------------------------------------------------------------


def _law_change(**overrides) -> dict:
    base = {
        "description": "OBBBA car-loan interest deduction, effective 2025",
        "citation": {"source": "Pub. L. 119-21, sec. 70203", "url": "https://www.congress.gov/bill/119th-congress"},
        "status": "irs_guidance_pending",
        "lookup_path": "credits_energy",
    }
    base.update(overrides)
    return base


def test_effective_law_changes_empty_list_is_valid(raw_2023):
    # The shipped 2023 pack ships `effective_law_changes: []` — must stay valid.
    assert raw_2023["effective_law_changes"] == []
    pack = KnowledgePack.model_validate(raw_2023)
    assert pack.effective_law_changes == []


def test_effective_law_change_well_formed_validates():
    change = EffectiveLawChange.model_validate(_law_change())
    assert change.status == "irs_guidance_pending"
    assert change.citation.url.startswith("https://")


def test_effective_law_change_bogus_status_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["effective_law_changes"] = [_law_change(status="rumored")]
    with pytest.raises(ValidationError):
        KnowledgePack.model_validate(raw)


def test_effective_law_change_missing_citation_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    bad = _law_change()
    del bad["citation"]
    raw["effective_law_changes"] = [bad]
    with pytest.raises(ValidationError):
        KnowledgePack.model_validate(raw)


def test_effective_law_change_citation_url_without_scheme_rejected(raw_2023):
    # A url lacking an http(s) scheme fails on the SCHEME check (message names https://),
    # distinct from the .gov host check below.
    raw = copy.deepcopy(raw_2023)
    raw["effective_law_changes"] = [_law_change(citation={"source": "a blog", "url": "blog.example/post"})]
    with pytest.raises(ValidationError, match="https://"):
        KnowledgePack.model_validate(raw)


def test_effective_law_change_non_gov_https_citation_rejected(raw_2023):
    # A genuinely non-.gov but well-formed https url must be REJECTED on the HOST
    # check ('.gov only' promise) — not silently accepted just because it is https.
    raw = copy.deepcopy(raw_2023)
    raw["effective_law_changes"] = [
        _law_change(citation={"source": "a blog", "url": "https://blog.example.com/post"})
    ]
    with pytest.raises(ValidationError, match=r"\.gov"):
        KnowledgePack.model_validate(raw)


def test_gov_https_citation_accepted(raw_2023):
    # A .gov https citation is the happy path and must validate cleanly.
    raw = copy.deepcopy(raw_2023)
    raw["effective_law_changes"] = [
        _law_change(citation={"source": "Pub. L. 119-21", "url": "https://www.congress.gov/bill/119th-congress"})
    ]
    pack = KnowledgePack.model_validate(raw)
    assert pack.effective_law_changes[0].citation.url == "https://www.congress.gov/bill/119th-congress"


def test_extra_top_level_blocks_tolerated(raw_2023):
    # KnowledgePack is extra="allow" so a NEW block a future milestone adds (one
    # this engine version doesn't model yet) must not make an older engine choke.
    # (filing_thresholds et al. are now typed fields, so use an unmodeled name.)
    raw = copy.deepcopy(raw_2023)
    raw["some_future_block_v9"] = {"hello": "world"}
    pack = KnowledgePack.model_validate(raw)
    assert pack.tax_year == 2023


# ---------------------------------------------------------------------------
# Last-mile address/citation entries consumed by file_and_pay / filing_summary
# ---------------------------------------------------------------------------

ALL_PACK_YEARS = (2019, 2020, 2021, 2022, 2023, 2024)


@pytest.mark.parametrize("year", ALL_PACK_YEARS)
def test_itin_w7_and_standalone_8843_entries_ship_with_gov_citations(year):
    # itin_w7_with_return: a return filed with Form W-7 goes to the Austin ITIN
    # Operation; f8843_standalone: a standalone 8843 always mails to Austin.
    # Both are open extras on the mailing_addresses block, each cited to its
    # form's instructions (the drift checker re-fetches these URLs nightly).
    pack = load_knowledge("federal", year, base_dir=KNOWLEDGE_DIR)
    itin = getattr(pack.mailing_addresses, "itin_w7_with_return", None)
    assert isinstance(itin, dict), f"{year}: mailing_addresses.itin_w7_with_return missing"
    assert itin["address"] == "Internal Revenue Service, ITIN Operation, P.O. Box 149342, Austin, TX 78714-9342"
    assert itin["citation"]["url"] == "https://www.irs.gov/instructions/iw7"
    assert "W-7" in itin["citation"]["source"]

    standalone = getattr(pack.mailing_addresses, "f8843_standalone", None)
    assert isinstance(standalone, dict), f"{year}: mailing_addresses.f8843_standalone missing"
    assert standalone["address"] == "Department of the Treasury, Internal Revenue Service Center, Austin, TX 73301-0215"
    assert standalone["citation"]["url"] == "https://www.irs.gov/forms-pubs/about-form-8843"
    assert "8843" in standalone["citation"]["source"]


# ---------------------------------------------------------------------------
# Phase G item G2: the tax.dependent_care block (Form 2441 / IRC 21 parameters)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("year", ALL_PACK_YEARS)
def test_dependent_care_block_ships_for_every_year_with_i2441_citation(year):
    pack = load_knowledge("federal", year, base_dir=KNOWLEDGE_DIR)
    dc = pack.tax.dependent_care
    assert dc is not None, f"{year}: tax.dependent_care missing"
    assert dc.citation.url == f"https://www.irs.gov/pub/irs-prior/i2441--{year}.pdf"
    # Statutory caps (2021 = ARPA) and the slide's start rate.
    if year == 2021:
        assert dc.expense_cap.one_qualifying_person == 8000
        assert dc.expense_cap.two_or_more_qualifying_persons == 16000
        assert [(leg.starts_above_agi, leg.from_rate, leg.to_rate) for leg in dc.phase_downs] == [
            (125000, Decimal("0.5"), Decimal("0.2")),
            (400000, Decimal("0.2"), Decimal("0.0")),
        ]
        assert dc.refundable_if_us_abode is True
        assert dc.refundable_condition and "abode" in dc.refundable_condition
        assert dc.dependent_care_benefits.exclusion_max == 10500
        assert dc.dependent_care_benefits.exclusion_max_mfs == 5250
    else:
        assert dc.expense_cap.one_qualifying_person == 3000
        assert dc.expense_cap.two_or_more_qualifying_persons == 6000
        assert [(leg.starts_above_agi, leg.from_rate, leg.to_rate) for leg in dc.phase_downs] == [
            (15000, Decimal("0.35"), Decimal("0.2")),
        ]
        assert dc.refundable_if_us_abode is False
        assert dc.dependent_care_benefits.exclusion_max == 5000
        assert dc.dependent_care_benefits.exclusion_max_mfs == 2500
    # The or-fraction-thereof step parameters (IRC 21(a)(2)/(g)(4)) are uniform.
    for leg in dc.phase_downs:
        assert leg.per_agi_step == 2000
        assert leg.points_per_step == Decimal("0.01")
    # The judgment rules ship as text.
    assert dc.deemed_income_per_month.one_qualifying_person == 250
    assert dc.deemed_income_per_month.two_or_more_qualifying_persons == 500
    assert "$250" in dc.student_spouse_rule and "$500" in dc.student_spouse_rule
    assert "joint return" in dc.married_filing_separately_note
    assert "last 6 months" in dc.married_filing_separately_note


def test_dependent_care_2022_notes_the_2021_fsa_carryover_addition():
    # Verifier MINOR note (f2441--2022, line 21): 2022 also adds permitted 2021
    # FSA carryovers to the $5,000/$2,500 exclusion ceiling.
    dc = load_knowledge("federal", 2022, base_dir=KNOWLEDGE_DIR).tax.dependent_care
    assert dc.dependent_care_benefits.note is not None
    assert "2021" in dc.dependent_care_benefits.note and "carryover" in dc.dependent_care_benefits.note
    raw_text = (KNOWLEDGE_DIR / "federal" / "2022.yaml").read_text(encoding="utf-8")
    assert "2021 FSA-carryover" in raw_text  # the yaml comment carries the verifier note too


def test_dependent_care_misordered_leg_rates_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["dependent_care"]["phase_downs"][0]["to_rate"] = 0.40  # above from_rate
    with pytest.raises(ValidationError, match="to_rate < from_rate"):
        KnowledgePack.model_validate(raw)


def test_dependent_care_discontinuous_legs_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["dependent_care"]["phase_downs"].append(
        {"starts_above_agi": 400000, "from_rate": 0.25, "to_rate": 0.0}  # 0.25 != prior leg's 0.20 floor
    )
    with pytest.raises(ValidationError, match="piecewise"):
        KnowledgePack.model_validate(raw)


def test_dependent_care_overlapping_legs_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    # A second leg starting before the first leg reaches its floor (above $43,000).
    raw["tax"]["dependent_care"]["phase_downs"].append(
        {"starts_above_agi": 30000, "from_rate": 0.20, "to_rate": 0.0}
    )
    with pytest.raises(ValidationError, match="must not overlap"):
        KnowledgePack.model_validate(raw)


def test_dependent_care_refundable_without_condition_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["dependent_care"]["refundable_if_us_abode"] = True  # no refundable_condition
    with pytest.raises(ValidationError, match="refundable_condition"):
        KnowledgePack.model_validate(raw)


def test_dependent_care_cap_ordering_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["dependent_care"]["expense_cap"]["two_or_more_qualifying_persons"] = 2000
    with pytest.raises(ValidationError, match="at least one_qualifying_person"):
        KnowledgePack.model_validate(raw)


def test_dependent_care_fractional_step_span_rejected(raw_2023):
    raw = copy.deepcopy(raw_2023)
    raw["tax"]["dependent_care"]["phase_downs"][0]["to_rate"] = 0.205  # 0.145 is not a whole step count
    with pytest.raises(ValidationError, match="whole number"):
        KnowledgePack.model_validate(raw)


@pytest.mark.parametrize("year", ALL_PACK_YEARS)
def test_deadlines_citation_is_form_family_aware(year):
    # The primary deadlines citation is the plain-1040 authority (never the
    # 1040-NR booklet URL); NR items get their own citation_1040nr extra naming
    # the 1040-NR instructions.
    pack = load_knowledge("federal", year, base_dir=KNOWLEDGE_DIR)
    d = pack.deadlines
    assert "i1040nr" not in d.citation.url
    assert "1040" in d.citation.source
    nr = getattr(d, "citation_1040nr", None)
    assert isinstance(nr, dict), f"{year}: deadlines.citation_1040nr missing"
    assert "1040-NR" in nr["source"]
    assert nr["url"].startswith("https://www.irs.gov/") and "i1040nr" in nr["url"]


def test_jf8_federal_effective_law_changes_never_share_a_citation():
    # G28: the 2026 pack's Schedule 1-A entry once carried a COPY of the Pub 15 supplemental-wage
    # citation of the entry above it — a citation that says nothing about Schedule 1-A. A federal
    # law-change entry cites its own law. (State packs are the declared exception: one booklet's
    # "What's New" page legitimately lists several changes, so their entries share its citation.)
    import yaml as _yaml  # noqa: PLC0415

    root = Path(__file__).resolve().parents[3] / "knowledge" / "federal"
    offenders = []
    for path in sorted(root.glob("*.yaml")):
        entries = (_yaml.safe_load(path.read_text()) or {}).get("effective_law_changes") or []
        sources = [((e.get("citation") or {}).get("source") or "").strip() for e in entries]
        offenders += [f"{path.name}: {s[:60]}" for s in set(sources) if s and sources.count(s) > 1]
    assert not offenders, offenders


def test_a_pack_is_parsed_once_and_never_shared(tmp_path, monkeypatch):
    # An estimate loads the federal pack for every reading of its range; the parsing took nearly all of its time.
    from taxfill_core import knowledge  # noqa: PLC0415

    (tmp_path / "federal").mkdir()
    file = tmp_path / "federal" / "2023.yaml"
    text = FEDERAL_2023.read_text(encoding="utf-8")
    file.write_text(text, encoding="utf-8")
    parsed, real = [], yaml.safe_load
    monkeypatch.setattr(knowledge.yaml, "safe_load", lambda stream: parsed.append(1) or real(stream))
    first, second = (load_knowledge("federal", 2023, base_dir=tmp_path) for _ in range(2))
    assert len(parsed) == 1 and first == second
    # What one caller does to its pack no other caller sees.
    first.credits.child_tax_credit["per_qualifying_child"] = 1
    assert load_knowledge("federal", 2023, base_dir=tmp_path).credits.child_tax_credit["per_qualifying_child"] == 2_000
    # A file that changed is read again.
    file.write_text(text.replace("per_qualifying_child: 2000", "per_qualifying_child: 12000", 1), encoding="utf-8")
    assert load_knowledge("federal", 2023, base_dir=tmp_path).credits.child_tax_credit["per_qualifying_child"] == 12_000
