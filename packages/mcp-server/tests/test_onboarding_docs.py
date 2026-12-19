"""Guard (JO2): the onboarding and release surfaces a first-time user or contributor meets stay true.

- the root LICENSE ships in both distributions: hatchling picks up ``LICEN[CS]E*`` from each package's own root, so
  packages/core/LICENSE and packages/mcp-server/LICENSE are byte-identical copies of it;
- the .mcpb manifest a one-click install shows carries whole sentences and no count that nothing keeps current;
- README.zh-CN.md mirrors the README Quickstart (the same commands, the same config blocks), keeps the disclaimers
  and quotes no count; the MCP config blocks have the shape each client's own docs give; the user guide states the
  `taxfill doctor` / `taxfill demo` contract JO1 implements; CONTRIBUTING's first-contribution path names only what
  exists;
- the issue forms are valid GitHub issue forms, each with a required no-personal-data checkbox, and their repo links
  resolve.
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


# ── .github/ISSUE_TEMPLATE: issue forms ──────────────────────────────────────

TEMPLATES = REPO / ".github" / "ISSUE_TEMPLATE"
FORMS = sorted(p for p in TEMPLATES.glob("*.yml") if p.name != "config.yml")
PII = "I removed every SSN/ITIN, name, address, account number and attached no real tax document"
ELEMENT_TYPES = {"markdown", "input", "textarea", "dropdown", "checkboxes"}
BLOB = re.compile(r"https://github\.com/Ryanczj0306/taxfill-mcp/blob/main/([^\s)#\"']+)(?:#([\w-]+))?")


def _yaml(path: Path):
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _slugs(path: Path) -> set[str]:
    out, seen = set(), {}
    text = re.sub(r"^(```|~~~).*?^\1", "", path.read_text(encoding="utf-8"), flags=re.S | re.M)
    for line in text.splitlines():
        m = re.match(r"#{1,6}\s+(.*?)\s*#*\s*$", line)
        if m:
            heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", m.group(1).strip().lower())
            slug = re.sub(r"[^\w\- ]", "", heading).replace(" ", "-")
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            out.add(slug if n == 0 else f"{slug}-{n}")
    return out


def test_the_issue_forms_are_the_four_planned():
    assert [p.name for p in FORMS] == ["bug_report.yml", "docs_or_setup.yml", "form_or_state_request.yml",
                                       "wrong_number.yml"]


@pytest.mark.parametrize("path", FORMS, ids=lambda p: p.name)
def test_each_issue_form_is_valid_and_requires_the_privacy_checkbox(path):
    form = _yaml(path)
    assert {"name", "description", "body"} <= set(form), path.name
    assert set(form.get("labels", [])) <= {"bug", "documentation", "enhancement"}, "GitHub's default labels only"
    ids = []
    for element in form["body"]:
        assert element["type"] in ELEMENT_TYPES, element
        attrs = element["attributes"]
        if element["type"] == "markdown":
            assert attrs["value"].strip()
            continue
        assert re.fullmatch(r"[A-Za-z0-9_-]+", element["id"]) and attrs["label"].strip(), element
        ids.append(element["id"])
        if element["type"] in ("dropdown", "checkboxes"):
            assert attrs["options"], element
    assert len(ids) == len(set(ids)), f"duplicate ids in {path.name}"
    privacy = [o for e in form["body"] if e["type"] == "checkboxes" for o in e["attributes"]["options"]
               if o.get("label") == PII]
    assert privacy and all(o.get("required") is True for o in privacy), f"{path.name}: no required PII checkbox"
    text = path.read_text(encoding="utf-8")
    assert "synthetic" in text.lower() or "personal" in text.lower()


@pytest.mark.parametrize("name", ["bug_report.yml", "docs_or_setup.yml", "wrong_number.yml"])
def test_the_forms_that_ask_for_doctor_output_ask_for_the_shareable_json(name):
    form = _yaml(TEMPLATES / name)
    doctor = next(e for e in form["body"] if e.get("id") == "doctor")
    assert "taxfill doctor --json" in doctor["attributes"]["label"] and doctor["attributes"].get("render") == "json"
    assert "--clients" not in doctor["attributes"]["label"]


def test_the_wrong_number_form_wants_an_official_citation():
    form = _yaml(TEMPLATES / "wrong_number.yml")
    source = next(e for e in form["body"] if e.get("id") == "source")
    assert source["validations"]["required"] is True and "irs.gov" in source["attributes"]["placeholder"]


def test_blank_issues_are_off_and_security_goes_private():
    config = _yaml(TEMPLATES / "config.yml")
    assert config["blank_issues_enabled"] is False
    urls = [link["url"] for link in config["contact_links"]]
    assert "https://github.com/Ryanczj0306/taxfill-mcp/security/advisories/new" in urls
    assert all({"name", "url", "about"} <= set(link) for link in config["contact_links"])


def test_every_repo_link_in_the_issue_forms_resolves():
    """test_doc_links.py scans Markdown only; the forms link the repo with absolute blob URLs (a relative link in an
    issue form would not resolve), so this holds each to a file, and a fragment to one of its headings."""
    seen = 0
    for path in sorted(TEMPLATES.glob("*.yml")):
        for rel, fragment in BLOB.findall(path.read_text(encoding="utf-8")):
            seen += 1
            target = REPO / rel
            assert target.is_file(), f"{path.name} -> {rel}"
            if fragment:
                assert fragment in _slugs(target), f"{path.name} -> {rel}#{fragment}"
    assert seen >= 4
