"""Guard (JO2): the onboarding and release surfaces a first-time user or contributor meets stay true.

- the root LICENSE ships in both distributions: hatchling picks up ``LICEN[CS]E*`` from each package's own root, so
  packages/core/LICENSE and packages/mcp-server/LICENSE are byte-identical copies of it;
- the .mcpb manifest a one-click install shows carries whole sentences and no count that nothing keeps current.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MANIFEST = json.loads((REPO / "packages" / "mcp-server" / "bundle" / "manifest.json").read_text(encoding="utf-8"))
# a number followed by what it counts ("41 income-tax states", "23 tools"); years and "50 states + DC" are scope
COUNT = re.compile(r"\b(?!(?:19|20)\d\d\b)(?!50 states)\d+\s+(?:[a-z-]+\s+){0,2}?"
                   r"(?:states?|jurisdictions?|tools?|ops|packs?|forms?|kinds|tests)\b", re.IGNORECASE)


# ── the LICENSE in every distribution ────────────────────────────────────────


@pytest.mark.parametrize("package", ["core", "mcp-server"])
def test_each_package_carries_the_root_license_byte_for_byte(package):
    copy = REPO / "packages" / package / "LICENSE"
    assert copy.is_file(), f"packages/{package}/LICENSE is missing: its wheel and sdist would ship no license text"
    assert copy.read_bytes() == (REPO / "LICENSE").read_bytes(), (
        f"packages/{package}/LICENSE drifted from the root LICENSE: copy it again (cp LICENSE packages/{package}/)")


# ── the bundle manifest ──────────────────────────────────────────────────────


def test_no_manifest_description_stops_mid_sentence():
    texts = {"description": MANIFEST["description"], "long_description": MANIFEST["long_description"],
             **{f"tools.{t['name']}": t["description"] for t in MANIFEST["tools"]}}
    cut = {k: v[-30:] for k, v in texts.items() if v.rstrip().endswith(("+", ",", ":", "—", "("))}
    assert not cut, f"manifest description(s) cut off mid-sentence: {cut}"


def test_the_manifest_quotes_no_count_outside_the_synced_calc_entry():
    """The calc entry's op count is rewritten by scripts/sync_bundle_manifest.py; any other number drifts (the
    long description said "all 41 income-tax states + DC" with nothing to keep it true)."""
    texts = {"description": MANIFEST["description"], "long_description": MANIFEST["long_description"],
             **{f"tools.{t['name']}": t["description"] for t in MANIFEST["tools"] if t["name"] != "calc"}}
    hits = {k: COUNT.findall(v) for k, v in texts.items() if COUNT.search(v)}
    assert not hits, f"unsynced count(s) in the manifest: {hits}"
    assert COUNT.search("all 41 income-tax states + DC") and not COUNT.search("all 50 states + DC, 2019-2026")
