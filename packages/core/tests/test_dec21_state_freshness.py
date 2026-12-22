"""Freshness issue #3, fixed at the source (2026-12-21): the state blanks and source URLs that moved, offline.

The freshness workflow (scripts/check_drift.py) reported these state blanks and source URLs; each was reproduced
against the agency's own host that day and is fixed where it lives, with no quarantine row:

* GA Form 500 2023 / 2024 / 2025: DOR moved its fillable forms from /FillableForms/ (404) to /FillableFormsV2/. 2023
  and 2024 serve the pinned bytes there; 2025 serves an OLDER build of the same form (2005eee0..., /ModDate
  2025-12-31) than the one pinned (c7d56d97..., 2026-05-05), so the 2025 pack is re-pinned to it and follows its 14
  widget differences: DL/STATE_ID /MaxLen 9 -> 8, and 13 525-TV voucher widgets saved shown (/F 6 -> 4, the form
  script's balance-due state), among them AMOUNT, no longer ReadOnly, and YY, which gained an appearance. The pack's
  start_hidden keeps those 13 Hidden until written, as on the old build (test_dec21_ga_voucher_hidden.py).
* ID Form 40 2023 / 2024 / 2025 and IL-1040 2024: appearance- / metadata-only re-saves at the same URLs: re-pinned.
* NJ-1040 2025 and OK Form 511 2025: their rotating current/ slots now serve the 2026 blanks; the dated archive paths
  serve the pinned 2025 bytes, so each pack points there. The TY2026 states watch must NOT follow that re-point to a
  dated path the state fills only after 2026 rotates out: scripts/state_discovery_rows.json ``slots`` keeps it on the
  current/ slot.
* The FBAR line-item instructions (FinCEN moved them), the KS 2025 K-40ES voucher (withdrawn; the citation now names
  the .gov forms page that published it and keeps the Wayback copy's link in its text, the JK27 New Mexico shape), the
  AL overtime notice (its HTML page) and the IL 2023 IL-1040 instructions (taxarchive).

The network half (the blanks themselves) is the pack suites' business: the golden round trip, the maxlen and
ReadOnly audits and the label-adjacency gate read each re-pinned blank from the shared cache.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from taxfill_core.schemas.formpack import load_pack

from test_check_watches import _blank, _Web, cw

REPO = Path(__file__).resolve().parents[3]
FORMPACKS = REPO / "formpacks"
STATES = FORMPACKS / "states"
KNOWLEDGE = REPO / "knowledge"
ROWS = REPO / "scripts" / "state_discovery_rows.json"



def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses resolve their module by name
    spec.loader.exec_module(mod)
    return mod


sc = cw.scaffold_state_year   # the module the states watch itself calls
check_quotes = _load("check_quotes")

GA_V2 = "https://apps.dor.ga.gov/FillableFormsV2/webpdf/examples/{y}GA500.pdf"
NJ_SLOT = "https://www.nj.gov/treasury/taxation/pdf/current/1040.pdf"
NJ_2025 = "https://www.nj.gov/treasury/taxation/pdf/other_forms/tgi-ee/2025/1040.pdf"
OK_SLOT = "https://oklahoma.gov/content/dam/ok/en/tax/documents/forms/individuals/current/511-Pkt.pdf"
OK_2025 = "https://oklahoma.gov/content/dam/ok/en/tax/documents/forms/individuals/past-year/2025/511-Pkt-2025.pdf"
IL_SLOT = ("https://tax.illinois.gov/content/dam/soi/en/web/tax/forms/incometax/documents/currentyear/individual/"
           "il-1040.pdf")

# pack -> (source_url, pdf_sha256) after the 2026-12-21 fixes; each digest is the file the URL served that day
PINS = {
    "ga/2023/ga500": (GA_V2.format(y=2023), "3f7d6e068976d865fc36738d14841982e5b7deab9a34b07c48724b64f1dd3ffc"),
    "ga/2024/ga500": (GA_V2.format(y=2024), "56251bd42f103e630588996c5c9da4384372b5f620f3d9ba33abde39000389ff"),
    "ga/2025/ga500": (GA_V2.format(y=2025), "2005eee0532dc6f0ed1dd5bb6f768867a8f915034aa036cfa80a6ba6d36c890b"),
    "id/2023/form40": ("https://tax.idaho.gov/wp-content/uploads/forms/EFO00089/EFO00089_08-23-2023.pdf",
                       "dbcefd16a5fb7ebc53c786a63ad6882f2ff6700f3463de4a2ed1521239ade166"),
    "id/2024/form40": ("https://tax.idaho.gov/wp-content/uploads/forms/EFO00089/EFO00089_09-04-2024.pdf",
                       "abcf5111e8b8770978fb2580883570256335a97ea078bbf9495ec3a9fbc9e581"),
    "id/2025/form40": ("https://tax.idaho.gov/wp-content/uploads/forms/EFO00089/EFO00089_03-02-2026.pdf",
                       "3b6c5eebad4bdc1c0eef4df2dcc476cd756e019817bc7d13dc01b096b8895a9e"),
    "il/2024/il1040": ("https://taxarchive.illinois.gov/content/dam/soi/en/web/taxarchive/forms/income-tax/2024/"
                       "individual/il-1040.pdf", "2e9d7bc6ac80b5b8fac8c0cc46c3663a5d461cf8c763378182d140e456728f49"),
    "nj/2025/nj1040": (NJ_2025, "3d15ad99f3ced62a38eb53c25bd53830a0b9e3927abcb75030ef06ec4c7eb6a3"),
    "ok/2025/form511": (OK_2025, "c90cf30381cca6262ec94050acde8db1ee58885360f0af4ec21e045d1cc5a572"),
}

# A 2023-2025 state pack pinned to a rotating "current" slot fails closed the day the state posts the next year there
# (NJ and OK did, 2026-12). The one left is a KNOWN latent risk, not drift yet: the states watch reads the IL slot
# still serving the 2025 blank, and the pack's banner names the taxarchive path to re-point to when it swaps.
KNOWN_LATENT_ROTATING = {
    "il/2025/il1040": "https://taxarchive.illinois.gov/content/dam/soi/en/web/taxarchive/forms/income-tax/2025/"
                      "individual/il-1040.pdf",
}
_ROTATING = re.compile(r"/(?:current|currentyear|latest)/", re.IGNORECASE)

DEAD = {
    "ga": "https://apps.dor.ga.gov/FillableForms/",
    "fbar": "https://www.fincen.gov/sites/default/files/shared/FBAR%20Line%20Item%20Filing%20Instructions.pdf",
    "ks": "https://www.ksrevenue.gov/pdf/k-40es25.pdf",
    "al": "https://www.revenue.alabama.gov/wp-content/uploads/2025/06/250529_NOTICE_IT_OvertimeExemptionSunset.pdf",
    "il": "https://tax.illinois.gov/content/dam/soi/en/web/tax/forms/incometax/documents/2023/individual/"
          "il-1040-instr.pdf",
}
FBAR = "https://www.fincen.gov/system/files/shared/FBAR%20Line%20Item%20Filing%20Instructions.pdf"
KS_WAYBACK = "https://web.archive.org/web/20260828052001/https://www.ksrevenue.gov/pdf/k-40es25.pdf"
KS_FORMS_PAGE = "https://www.ksrevenue.gov/forms-ii.html"
AL_NOTICE = "https://www.revenue.alabama.gov/notice-overtime-exemption-ends-june-30-2025/"
IL_2023_INSTR = ("https://taxarchive.illinois.gov/content/dam/soi/en/web/taxarchive/forms/income-tax/2023/individual/"
                 "il-1040-instr.pdf")


def _pack(rel: str):
    return load_pack(STATES / rel / "pack.yaml")


def _state_packs() -> list[Path]:
    return sorted(STATES.glob("*/*/*/pack.yaml")) + sorted(STATES.glob("*/*/*/handfill.yaml"))


def _urls(node) -> list[str]:
    """Every ``url`` value under a parsed YAML node."""
    if isinstance(node, dict):
        return [v for k, v in node.items() if k == "url" and isinstance(v, str)] + [
            u for k, v in node.items() if k != "url" for u in _urls(v)]
    if isinstance(node, list):
        return [u for v in node for u in _urls(v)]
    return []


# ── the re-pinned and re-pointed packs ─────────────────────────────────────────


@pytest.mark.parametrize("rel", sorted(PINS))
def test_each_fixed_pack_pins_the_file_its_url_serves(rel: str):
    pack = _pack(rel)
    assert (pack.source_url, pack.pdf_sha256) == PINS[rel]
    banner = (STATES / rel / "pack.yaml").read_text(encoding="utf-8").split("\nform:", 1)[0]
    assert "2026-12-21" in banner and "freshness issue #3" in banner, f"{rel}: the banner must date and source the fix"


def test_the_ga_2025_pack_follows_the_widgets_of_the_build_it_now_pins():
    fields = {f.line: f for f in _pack("ga/2025/ga500").fields}
    assert fields["dl_state_id"].field == "DL/STATE_ID" and fields["dl_state_id"].maxlen == 8   # /MaxLen 8 (was 9)
    assert (fields["voucher.amount_paid"].field, fields["voucher.amount_paid"].type) == ("AMOUNT", "money")
    assert fields["voucher.tax_year"].field == "YY"
    for year in (2023, 2024):      # their blanks did not change: the c7d56d97 / 2005eee0 difference is 2025's alone
        assert {f.line: f for f in _pack(f"ga/{year}/ga500").fields}["dl_state_id"].maxlen == 9
    from test_readonly_widget_mapping import _state_counts  # noqa: PLC0415 — the per-pack ReadOnly audit
    row = _state_counts()["states/ga/2025/ga500/pack.yaml"]
    assert row.count == 180 and "AMOUNT" in row.why and "2026-12-21" in row.why


def test_no_pack_or_journey_names_the_dead_ga_fillable_forms_folder():
    hits = [str(p.relative_to(REPO)) for p in sorted(FORMPACKS.rglob("*.yaml"))
            if f"source_url: {DEAD['ga']}" in p.read_text(encoding="utf-8")]
    assert not hits, hits
    journeys = (REPO / "packages" / "mcp-server" / "tests" / "test_journeys.py").read_text(encoding="utf-8")
    assert 'J5_500X = "https://apps.dor.ga.gov/FillableFormsV2/webpdf/examples/2024GA500X.pdf"' in journeys


def test_the_re_pinned_packs_records_elsewhere_follow_the_pin():
    # The discovery rows the recorded-row triage replays, and the anchor benchmark's frozen selection, name a digest
    # per pack; a re-pin that leaves them behind turns the replay into a DIGEST-MISMATCH.
    rows = {(r["state"], r["form_dir"], r["year"]): r for r in json.loads(ROWS.read_text(encoding="utf-8"))["rows"]}
    for year in (2024, 2025):
        row = rows[("id", "form40", year)]
        assert (row["url"], row["sha256"]) == PINS[f"id/{year}/form40"] and "2026-12-21" in row["resaved"]
    selection = yaml.safe_load((KNOWLEDGE / "anchor" / "selection.yaml").read_text(encoding="utf-8"))
    pinned = {i["pack"]: i["pdf_sha256"] for i in selection["dev"] + selection["test"]}
    for rel in ("ga/2025/ga500", "id/2025/form40"):
        assert pinned[f"states/{rel}"] == PINS[rel][1], rel


# ── the URL-volatility rule ────────────────────────────────────────────────────


def test_no_2023_to_2025_state_pack_pins_a_rotating_slot_but_the_known_latent_one():
    slots = {s["url"] for s in sc.load_slots().values()}
    rotating = {}
    for path in _state_packs():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        url = raw.get("source_url") or ""
        if int(path.parts[-3]) <= 2025 and (_ROTATING.search(url) or url in slots):
            rotating[str(path.parent.relative_to(STATES))] = url
    assert set(rotating) == set(KNOWN_LATENT_ROTATING), (
        f"pinned to a rotating slot: {sorted(set(rotating) - set(KNOWN_LATENT_ROTATING))} — it fails closed when the "
        f"state posts the next year there; pin the dated archive path once it serves the same digest")
    for rel, archive in KNOWN_LATENT_ROTATING.items():
        assert rotating[rel] == IL_SLOT
        banner = (STATES / rel / "pack.yaml").read_text(encoding="utf-8").split("\nform:", 1)[0]
        assert archive in banner, f"{rel}: the banner must name the archive path to re-point to"


def test_each_slot_row_names_its_state_s_slot_and_archive():
    slots = sc.load_slots()
    assert set(slots) == {("nj", "nj1040"), ("ok", "form511"), ("il", "il1040")}
    for (state, form), slot in slots.items():
        assert any(STATES.glob(f"{state}/*/{form}/pack.yaml")), (state, form)
        assert slot["url"].startswith("https://") and "<year>" in slot["archive"] and slot["evidence"]
        assert sc._candidate_url(slot["url"], 2025, 2026) == (slot["url"], False), "a slot carries no year token"
    assert slots[("nj", "nj1040")]["url"] == NJ_SLOT and slots[("ok", "form511")]["url"] == OK_SLOT
    assert slots[("il", "il1040")]["url"] == IL_SLOT
    # the 2025 packs that left their slot sit exactly on the slot row's archive path for 2025
    assert slots[("nj", "nj1040")]["archive"].replace("<year>", "2025") == NJ_2025
    assert slots[("ok", "form511")]["archive"].replace("<year>", "2025") == OK_2025
    assert slots[("il", "il1040")]["archive"].replace("<year>", "2025") == KNOWN_LATENT_ROTATING["il/2025/il1040"]
    for year in (2023, 2024):
        assert _pack(f"il/{year}/il1040").source_url == slots[("il", "il1040")]["archive"].replace("<year>", str(year))
        assert _pack(f"nj/{year}/nj1040").source_url == slots[("nj", "nj1040")]["archive"].replace("<year>", str(year))


# ── what the TY2026 states watch reads ─────────────────────────────────────────


def _before_the_2026_ports(tmp_path: Path) -> Path:
    """A states tree as it was before JS7a's first ports (2026-12-22): the newest pack of each form is TY2025's."""
    for rel in ("ga/2025/ga500", "nj/2025/nj1040", "ok/2025/form511", "il/2025/il1040"):
        shutil.copytree(STATES / rel, tmp_path / "states" / rel)
    return tmp_path / "states"


def test_the_ty2026_candidates_stay_where_the_2026_blanks_are_posted(tmp_path: Path):
    rows = {r["state"]: r for r in sc.scaffold(2026, "newest", states={"ga", "nj", "ok", "il"},
                                               states_dir=_before_the_2026_ports(tmp_path))}
    assert (rows["ga"]["candidate_url"], rows["ga"]["source"]) == (GA_V2.format(y=2026), "derived")
    # NJ posts the 2026 NJ-1040 at current/ (it serves it now); tgi-ee/2026 fills only once 2026 rotates out
    assert (rows["nj"]["candidate_url"], rows["nj"]["source"], rows["nj"]["base_url"]) == (NJ_SLOT, "slot", NJ_2025)
    assert (rows["ok"]["candidate_url"], rows["ok"]["source"], rows["ok"]["base_url"]) == (OK_SLOT, "slot", OK_2025)
    # IL's base pack is still ON its slot: the old no-year-token path, the watch reads the base URL by content
    assert (rows["il"]["status"], rows["il"]["candidate_url"], rows["il"]["base_url"]) == ("no-year-token", "", IL_SLOT)
    for row in rows.values():
        assert not re.search(r"tgi-ee/2026|past-year/2026|taxarchive.*/2026/", row["candidate_url"]), row


def test_the_watch_reads_the_tier1_slots_and_ga_s_new_folder():
    targets = {r["state"]: r for r in cw.state_targets(2026)}
    assert targets["ga"]["candidate_url"] == GA_V2.format(y=2026)
    # JS7a (2026-12-22): AZ, NJ and VA are ported, so the watch lists them as shipped and fetches nothing for them
    shipped = [r for r in cw.state_targets(2026) if r["status"] == "shipped (2026 pack exists)"]
    assert {(r["state"], r["form"]) for r in shipped} == {("az", "az140"), ("nj", "nj1040"), ("va", "va760")}
    web = _Web({})
    w = cw.watch_states(web, 2026, shipped)
    assert web.seen == [] and len(w.by(cw.QUIET)) == 3 and not w.should_file()
    assert "ok" not in targets       # OK is not tier 1 (rank 25): only the work-list reads its slot


def test_a_slot_candidate_fires_only_when_the_slot_serves_the_2026_blank(tmp_path: Path):
    [row] = sc.scaffold(2026, "newest", states={"nj"}, states_dir=_before_the_2026_ports(tmp_path))
    w = cw.watch_states(_Web({NJ_SLOT: cw.Reply(200, _blank(2025, "NJ-1040"))}), 2026, [row])
    [quiet] = w.by(cw.QUIET)
    assert "rotating slot still serves the 2025 blank" in quiet.detail and not w.should_file()
    w = cw.watch_states(_Web({NJ_SLOT: cw.Reply(200, _blank(2026, "NJ-1040"))}), 2026, [row])
    assert [(i.target, i.url) for i in w.by(cw.FIRED)] == [("NJ nj1040", NJ_SLOT)]
    web = _Web({NJ_SLOT: cw.Reply(200, _blank(2026, "NJ-1040"))})
    cw.watch_states(web, 2026, [row])
    assert web.seen == [NJ_SLOT]        # never the dated tgi-ee path the 2025 pack pins


def test_a_fixed_base_census_never_uses_a_slot():
    # --base <year> measures the year it names; the slot now serves a later one
    rows = {r["state"]: r for r in sc.scaffold(2025, "2024", states={"nj", "ok"})}
    assert rows["nj"]["candidate_url"] == NJ_2025 and rows["ok"]["candidate_url"] == OK_2025
    assert {r["source"] for r in rows.values()} == {"derived"}


def test_a_recorded_row_still_wins_over_a_slot(tmp_path: Path):
    pack = tmp_path / "states" / "nj" / "2025" / "nj1040" / "pack.yaml"
    pack.parent.mkdir(parents=True)
    pack.write_text(yaml.safe_dump({"source_url": NJ_2025, "fields": []}))
    recorded = tmp_path / "rows.json"
    url = "https://www.nj.gov/treasury/taxation/pdf/other_forms/tgi-ee/2026/1040.pdf"
    recorded.write_text(json.dumps({"rows": [{"state": "nj", "form_dir": "nj1040", "year": 2026, "url": url,
                                              "sha256": "0" * 64, "verdict": "PORTABLE"}]}))
    [row] = sc.scaffold(2026, "newest", rows_path=recorded, states_dir=tmp_path / "states")
    assert (row["candidate_url"], row["source"]) == (url, "recorded")
    [row] = sc.scaffold(2026, "newest", states_dir=tmp_path / "states")
    assert (row["candidate_url"], row["source"]) == (NJ_SLOT, "slot")
    [row] = sc.scaffold(2026, "newest", states_dir=tmp_path / "states", slots_path=tmp_path / "none.json")
    assert (row["candidate_url"], row["source"]) == (url, "derived")       # without the table: the dead-URL derivation


# ── the source registry and where-to-file URLs ─────────────────────────────────


def test_the_fbar_line_item_instructions_are_cited_where_fincen_serves_them():
    for year in range(2019, 2026):
        far = yaml.safe_load((KNOWLEDGE / "federal" / f"{year}.yaml").read_text(encoding="utf-8"))
        urls = _urls(far)
        assert DEAD["fbar"] not in urls and FBAR in urls, year
    for year in range(2023, 2027):
        raw = yaml.safe_load((FORMPACKS / "federal" / str(year) / "fincen114" / "handfill.yaml").read_text())
        assert raw["source_url"] == FBAR, year
        assert raw["pdf_sha256"] == "8a92baf0824e117225239aa33cc56b9608f22017fb357c0a8910daea89acb7d4"   # same file


def test_the_withdrawn_ks_voucher_is_cited_by_its_publishing_page_with_the_archived_copy_in_the_text():
    raw = yaml.safe_load((KNOWLEDGE / "states" / "ks" / "2025.yaml").read_text(encoding="utf-8"))
    assert DEAD["ks"] not in _urls(raw)
    [cite] = [c for c in raw["all_citations"] if "K-40ES" in c["source"]]
    assert cite["url"] == KS_FORMS_PAGE
    assert KS_WAYBACK in cite["source"] and "removed the 2025 voucher" in cite["source"]
    [row] = [r for r in raw["sources"] if r["url"] == KS_FORMS_PAGE]
    assert row["descriptions"] == [cite["source"]]
    assert KS_WAYBACK in raw["tax"]["citation"]["source"]
    # the quote checker still reads the archived voucher: an off-.gov link in a source text is a candidate (JK31)
    assert KS_WAYBACK in check_quotes.pack_urls(raw)


def test_the_al_notice_and_the_il_2023_instructions_are_cited_where_they_resolve():
    al = yaml.safe_load((KNOWLEDGE / "states" / "al" / "2025.yaml").read_text(encoding="utf-8"))
    al_urls = _urls(al)
    assert DEAD["al"] not in al_urls and al_urls.count(AL_NOTICE) == 4
    il = yaml.safe_load((KNOWLEDGE / "states" / "il" / "2023.yaml").read_text(encoding="utf-8"))
    il_urls = _urls(il)
    assert DEAD["il"] not in il_urls and il_urls.count(IL_2023_INSTR) == 8
    assert il["mailing_addresses"]["citation"]["url"] == IL_2023_INSTR
    assert il["deadlines"]["citation"]["url"] == IL_2023_INSTR and il["citation"]["url"] == IL_2023_INSTR


def test_the_generated_state_registry_carries_none_of_the_dead_urls():
    registry = yaml.safe_load((KNOWLEDGE / "sources_states.yaml").read_text(encoding="utf-8"))
    urls = set(_urls(registry))
    assert not urls & {DEAD["ks"], DEAD["al"], DEAD["il"]}
    assert {AL_NOTICE, KS_FORMS_PAGE} <= urls
