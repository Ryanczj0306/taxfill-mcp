"""Guard (JO2): the onboarding and release surfaces a first-time user or contributor meets stay true.

- the root LICENSE ships in every distribution: hatchling picks up ``LICEN[CS]E*`` from each package's own root, so
  packages/core/LICENSE, packages/mcp-server/LICENSE and packages/web/LICENSE are byte-identical copies of it;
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


@pytest.mark.parametrize("package", ["core", "mcp-server", "web"])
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


# ── README.md and README.zh-CN.md ────────────────────────────────────────────

README = (REPO / "README.md").read_text(encoding="utf-8")
README_ZH = (REPO / "README.zh-CN.md").read_text(encoding="utf-8")
GUIDE = (REPO / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
CONTRIBUTING = (REPO / ".github" / "CONTRIBUTING.md").read_text(encoding="utf-8")
FENCE = re.compile(r"^[ \t]*```(\w*)\n(.*?)^[ \t]*```", re.S | re.M)
PLACEHOLDER = "/ABSOLUTE/PATH/TO/taxfill-mcp"
LAUNCH = ["run", "--project", PLACEHOLDER, "taxfill-mcp"]


def _section(text: str, heading: str) -> str:
    """From ``heading`` to the next heading of the same or a higher level."""
    start = text.index(heading)
    level = len(heading) - len(heading.lstrip("#"))
    nxt = re.search(rf"^#{{1,{level}}} ", text[start + len(heading):], re.M)
    return text[start:start + len(heading) + nxt.start()] if nxt else text[start:]


def _blocks(text: str, lang: str) -> list[str]:
    """The fenced blocks of one language, dedented (a block inside a list item is indented)."""
    out = []
    for m in FENCE.finditer(text):
        if m.group(1) == lang:
            lines = m.group(2).splitlines()
            indent = min((len(ln) - len(ln.lstrip()) for ln in lines if ln.strip()), default=0)
            out.append("\n".join(ln[indent:] for ln in lines).strip())
    return out


def _commands(block: str) -> list[str]:
    return [ln.split("#", 1)[0].strip() for ln in block.splitlines() if ln.split("#", 1)[0].strip()]


def test_the_two_readmes_link_each_other():
    assert "English · [简体中文](README.zh-CN.md)" in README
    assert "[English](README.md) · 简体中文" in README_ZH


def test_the_quickstart_runs_doctor_demo_and_tools():
    quickstart = _section(README, "## Quickstart")
    commands = [c for b in _blocks(quickstart, "bash") for c in _commands(b)]
    for cmd in ("uv sync", "uv run taxfill doctor", "uv run taxfill demo", "uv run taxfill tools"):
        assert cmd in commands, cmd
    assert "uv run taxfill doctor --clients" in quickstart


def test_the_chinese_readme_carries_every_quickstart_command_and_config_block():
    quickstart, zh = _section(README, "## Quickstart"), _section(README_ZH, "## 快速开始")
    for cmd in (c for b in _blocks(quickstart, "bash") for c in _commands(b)):
        assert cmd in zh, f"README.zh-CN.md lacks the Quickstart command {cmd!r}"
    for lang in ("json", "toml"):
        assert _blocks(zh, lang) == _blocks(quickstart, lang), f"the {lang} config blocks differ"


def test_the_user_guide_gives_the_same_config_blocks():
    install = _section(GUIDE, "## Install and connect")
    for lang in ("json", "toml"):
        assert _blocks(install, lang) == _blocks(_section(README, "## Quickstart"), lang), lang
    assert [c for c in (c for b in _blocks(install, "bash") for c in _commands(b)) if "mcp add" in c] == \
        [c for c in (c for b in _blocks(_section(README, "## Quickstart"), "bash") for c in _commands(b)) if "mcp add" in c]


def test_each_client_config_has_the_shape_its_client_documents():
    """Claude Desktop: "mcpServers" (modelcontextprotocol.io, Connect to local MCP servers); VS Code / GitHub Copilot:
    the native destinations ~/.copilot/mcp-config.json or a workspace-root .mcp.json, "Both files use a top-level
    `mcpServers` object", with the portable stdio example's "type": "stdio" and "tools": ["*"], and "For new Copilot
    configurations, use these native destinations, not `.vscode/mcp.json` or profile `mcp.json`" (VS Code, MCP
    configuration reference, updated 12/15/2026); Codex CLI: [mcp_servers.<name>] with command and args in
    ~/.codex/config.toml (OpenAI Codex docs, MCP); Claude Code: `claude mcp add [options] <name> -- <command>
    [args...]` (Claude Code docs, MCP)."""
    import tomllib

    quickstart = _section(README, "## Quickstart")
    configs = [json.loads(b) for b in _blocks(quickstart, "json")]
    assert all(set(c) == {"mcpServers"} for c in configs), "no block uses VS Code's deprecated \"servers\" format"
    entries = [c["mcpServers"]["taxfill"] for c in configs]
    desktop = next(e for e in entries if "type" not in e)
    vscode = next(e for e in entries if "type" in e)
    assert desktop == {"command": "uv", "args": LAUNCH}
    assert vscode == {"type": "stdio", "command": "uv", "args": LAUNCH, "tools": ["*"]}
    [codex] = [tomllib.loads(b)["mcp_servers"]["taxfill"] for b in _blocks(quickstart, "toml")]
    assert codex == {"command": "uv", "args": LAUNCH}
    commands = [c for b in _blocks(quickstart, "bash") for c in _commands(b)]
    launch = "uv " + " ".join(LAUNCH)
    assert f"claude mcp add --scope user taxfill -- {launch}" in commands
    assert f"codex mcp add taxfill -- {launch}" in commands
    assert "~/.codex/config.toml" in quickstart and "~/.copilot/mcp-config.json" in quickstart
    assert "`.mcp.json`" in quickstart
    # the older .vscode/mcp.json is named only as the deprecated Local harness's format, with its removal date
    vscode_bullet = quickstart[quickstart.index("- **VS Code (GitHub Copilot)**"):quickstart.index("**3. Ask")]
    assert "deprecated" in vscode_bullet and "February 2027" in vscode_bullet
    assert vscode_bullet.index("~/.copilot/mcp-config.json") < vscode_bullet.index(".vscode/mcp.json")


ZH_DISCLAIMERS = ("不是税务建议", "不是报税代理", "不电子申报", "无担保")


def test_the_chinese_readme_keeps_the_disclaimers_and_quotes_no_count():
    for phrase in ZH_DISCLAIMERS:
        assert phrase in README_ZH, phrase
    assert not re.findall(r"\d+\s*(?:个|种|项|份)", README_ZH), "README.zh-CN.md is not count-synced: quote no count"
    assert not COUNT.findall(README_ZH), COUNT.findall(README_ZH)
    assert "docs/INTAKE_WORKSHEET.zh-CN.md" in README_ZH and "docs/COVERAGE.md" in README_ZH


def test_the_chinese_privacy_section_keeps_every_caveat_of_the_english_one():
    """ONB-4: README.zh-CN's privacy section said the data lives ONLY (只在) in the workspace and that purge clears it,
    and dropped the English caveats: filled PDFs go where fill_form's out_path points (another folder is yours to
    delete), delete the files you saved yourself, keep disk encryption on. Each English caveat has its Chinese one."""
    english = _section(GUIDE, "## Privacy, in plain words")
    chinese = _section(README_ZH, "## 隐私")
    pairs = [  # (the English guide's words, the Chinese section's)
        ("Your data lives in one place you own", "你的数据保存在一个你自己拥有的地方"),
        ("`fill_form` `out_path` points", "`fill_form` 时 `out_path` 指向的位置"),
        ("if you asked for another folder, delete those files yourself", "这些文件需要你自己删除"),
        ("keep OS disk encryption on (FileVault / BitLocker)", "磁盘加密处于开启状态（FileVault / BitLocker）"),
        ("also delete any files you saved yourself", "也请删除你自己另外保存的文件"),
        ("Errors are redacted.", "错误信息会脱敏。"),
        ("an exact Internet Archive copy of that same URL", "同一网址在 Internet Archive 上完全相同的存档副本"),
        ("a form with no pack has its checksum recorded, not pinned, and no archive copy is used",
         "没有表格包的表格只记录下载到的 checksum"),
        ("purge <year>`", "purge <year>`"),
    ]
    for en, zh in pairs:
        assert en in english, en
        assert zh in chinese, zh
    assert "只在" not in chinese
    assert english.count("\n- ") == chinese.count("\n- "), "one Chinese bullet per English bullet"


def test_the_chinese_readme_still_reads_pre_release_until_the_flip():
    """It is a repo-only surface (test_release_surfaces.REPO_ONLY_SURFACES): it flips with the English README after
    the upload, so it must carry a phrase the post-release grep finds."""
    from test_release_surfaces import PRE_RELEASE, REPO_ONLY_SURFACES

    assert "README.zh-CN.md" in REPO_ONLY_SURFACES
    assert PRE_RELEASE.search(README_ZH)


# ── the CLI contract, as the docs state it (JO1 implements and tests the commands) ──


def test_the_docs_state_the_doctor_and_demo_contract():
    for name, text in (("README.md", README), ("README.zh-CN.md", README_ZH), ("docs/USER_GUIDE.md", GUIDE),
                       (".github/CONTRIBUTING.md", CONTRIBUTING)):
        assert "taxfill doctor" in text and "taxfill demo" in text, name
    doctor = _section(GUIDE, "### Check your setup: `taxfill doctor`")
    assert "\ntaxfill doctor — offline check; no network, nothing about you is read\n" in doctor  # its header line
    for token in ("`[ok]`", "`[warn]`", "`[FAIL]`", "`[info]`", "`Result: …`", "--json", "--clients",
                  "`taxfill <version> (taxfill-core <version>)`", "**0**", "**1**", "**2**"):
        assert token in doctor, token
    demo = _section(GUIDE, "### Try it offline: `taxfill demo`")
    for token in ("--list", "--scenario", "--steps", "--json", "--keep", "`[skip]`", "taxfill call", "**0**",
                  "**1**", "**2**", "EXAMPLES.md"):
        assert token in demo, token


# ── .github/CONTRIBUTING.md: the first-contribution path ─────────────────────


def test_the_first_contribution_path_names_only_what_exists():
    section = _section(CONTRIBUTING, "## Your first contribution")
    for script in re.findall(r"scripts/([a-z_]+\.py)", section):
        assert (REPO / "scripts" / script).is_file(), script
    for path in re.findall(r"(packages/[\w/.-]+?\.py)\b", section):
        assert (REPO / path).is_file(), path
    for folder in ("packages/core/tests/evals/", "packages/mcp-server/src/taxfill_mcp/"):
        assert folder in section and (REPO / folder).is_dir(), folder
    for step in ("uv sync", "uv run taxfill doctor", "uv run taxfill demo", "999-88-xxxx", "sync_test_count.py",
                 "sync_doc_counts.py", '-m "not network" -n auto', "uvx ruff check .", "PULL_REQUEST_TEMPLATE.md"):
        assert step in section, step
    assert "README.zh.md" not in CONTRIBUTING and "README.zh-CN.md" in CONTRIBUTING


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
