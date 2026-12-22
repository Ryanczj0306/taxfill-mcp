"""State KNOWLEDGE citations and rotating "current" slots (freshness, 2026-12-21).

A TY2023-2025 state knowledge pack that cites a year-agnostic "current" path names a LATER year's document the day
the state posts it there: NJ (pdf/current/1040i.pdf and the NJ-1040NR pair) and OK (individuals/current/511-Pkt.pdf
and 511-NR-Pkt.pdf) did in Nov-Dec 2026, and scripts/check_quotes.py then failed 13 OK quotes against the 2026 packet.
Those packs cite the dated 2025 paths since 2026-12-21; every span re-checked VERBATIM there. The rest is a short,
explicit list of known latent cases, each with the reason it is not drift yet, so a new slot citation fails here
instead of silently rotting. UT 2025 is one: its /tax/forms/2025/ copies resolve, byte-identical to /current/, but
re-pointing merges two sources rows and moves three pinned get_sources routes (see its row).
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
STATES = REPO / "knowledge" / "states"

_ROTATING = re.compile(r"/(?:current|currentyear|current_forms|latest)/", re.IGNORECASE)

# (state/year) -> {url: why it is still allowed}. Shrink it; never grow it without a dated reason.
KNOWN_LATENT = {
    "il/2025": {
        url: "IL's currentyear/ folder still serves the 2025 documents (2026-12-21: il-1040-instr.pdf is the '2025 "
             "IL-1040 Instructions', built 2025-12-04); IL archives a year under taxarchive.illinois.gov once the next "
             "year posts — re-point then, as the IL 2023 citations were (freshness issue #3)"
        for url in (
            "https://tax.illinois.gov/content/dam/soi/en/web/tax/forms/incometax/documents/currentyear/individual/"
            f"{name}.pdf"
            for name in ("il-1040", "il-1040-instr", "il-1040-exemption-allowance-chart", "il-1040-schedule-icr-instr",
                         "il-1040-schedule-il-e-eic", "il-1040-schedule-il-e-eic-instr", "il-1040-schedule-nr",
                         "il-1040-schedule-nr-instr")
        )
    },
    "il/2023": {
        "https://tax.illinois.gov/forms/incometax/currentyear/individual/il-1040-instr/general-information.html":
            "a general-information web page cited for year-independent filing facts (pre-existing)",
    },
    "ut/2025": {
        url: "Utah's /tax/forms/current/ still serves the 2025 TC-40 and its instructions (2026-12-21: byte-identical to "
             "/tax/forms/2025/, every quoted span VERBATIM). Re-pointing now folds the booklet's description and the "
             "Who-Must-File role quote (already on the 2025 path) into one sources row, and get_sources('nonresident') "
             "then loses the role documents (test_state_source_routes.py); re-point with a routing fix when /current/ "
             "turns over (the pack's CITATION-URL CAVEAT)"
        for url in ("https://files.tax.utah.gov/tax/forms/current/tc-40inst.pdf",
                    "https://files.tax.utah.gov/tax/forms/current/tc-40.pdf")
    },
    "ny/2023": {
        "https://www.tax.ny.gov/pdf/current_forms/it/it201v_fill_in.pdf":
            "the IT-201-V voucher instructions (now 'Revised 12/26'); every span this pack quotes from it still reads "
            "VERBATIM there (scripts/check_quotes.py --pack, 2026-12-21) (pre-existing)",
    },
}

RE_POINTED = {
    "nj/2025": "https://www.nj.gov/treasury/taxation/pdf/other_forms/tgi-ee/2025/",
    "ok/2025": "https://oklahoma.gov/content/dam/ok/en/tax/documents/forms/individuals/past-year/2025/",
}


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def _urls(path: Path) -> set[str]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {m.rstrip(".,;)'\"") for s in _strings(raw) for m in re.findall(r"https?://[^\s'\"<>]+", s)}


def _slot_citations() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in sorted(STATES.glob("*/20*.yaml")):
        if int(path.stem) > 2025:
            continue
        rotating = {u for u in _urls(path) if _ROTATING.search(u)}
        if rotating:
            found[f"{path.parent.name}/{path.stem}"] = rotating
    return found


def test_no_2023_to_2025_state_knowledge_cites_a_rotating_slot_but_the_known_latent_ones():
    found = _slot_citations()
    unexpected = {k: sorted(v - set(KNOWN_LATENT.get(k, {}))) for k, v in found.items()}
    unexpected = {k: v for k, v in unexpected.items() if v}
    assert not unexpected, (
        f"cites a rotating 'current' slot: {unexpected} — it names a later year's document once the state posts it "
        f"there; cite the dated path that serves the same document (scripts/check_quotes.py --pack to re-check)")
    stale = {k: sorted(set(v) - found.get(k, set())) for k, v in KNOWN_LATENT.items()}
    assert not {k: v for k, v in stale.items() if v}, f"KNOWN_LATENT rows no longer cited — drop them: {stale}"


def test_the_nj_ok_2025_packs_cite_the_dated_2025_paths():
    for key, prefix in RE_POINTED.items():
        st, year = key.split("/")
        path = STATES / st / f"{year}.yaml"
        urls = _urls(path)
        dated = {u for u in urls if u.startswith(prefix)}
        assert dated, f"{key}: no citation names {prefix}"
        text = path.read_text(encoding="utf-8")
        assert "2026-12-21" in text, f"{key}: the re-point must be dated in the pack"
