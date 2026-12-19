"""Guard (integration of JO1 and JO2): what the docs say about the ``taxfill`` CLI is what the CLI does.

JO2 wrote the onboarding docs from the planned contract while JO1 wrote the code; this holds the two together:

- every ``taxfill <subcommand> [--option ...]`` the user-facing docs show (in a code span or a code block) names a
  real subcommand and real options of it, read off the real argparse parser (``taxfill_mcp.cli.build_parser``);
- every bare ``--option`` in a passage about ``taxfill doctor`` / ``taxfill demo`` is an option of that command;
- the doctor header, the two footer forms, the check ids, the usage exit code, the ``--version`` text and the
  demo's default scenario that the docs quote are the implementation's;
- the MCP config blocks ``taxfill doctor --clients`` prints have exactly the documented shape: with the docs'
  placeholder launch command they equal the README's blocks, key for key.
"""
from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path

import pytest

from taxfill_mcp import demo, doctor
from taxfill_mcp.cli import build_parser, main

REPO = Path(__file__).resolve().parents[3]
DOCS = ["README.md", "README.zh-CN.md", "docs/USER_GUIDE.md", "docs/TOOLS.md", "docs/EXAMPLES.md", "docs/CHANGELOG.md",
        "docs/README.md", ".github/CONTRIBUTING.md", "skills/codex/AGENTS.md",
        *sorted(p.relative_to(REPO).as_posix() for p in (REPO / ".github" / "ISSUE_TEMPLATE").glob("*.yml"))]
FENCE = re.compile(r"^[ \t]*```(\w*)\n(.*?)^[ \t]*```", re.S | re.M)
SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
PLACEHOLDER = "/ABSOLUTE/PATH/TO/taxfill-mcp"
LAUNCH = ["uv", "run", "--project", PLACEHOLDER, "taxfill-mcp"]


def _text(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _parser() -> tuple[set[str], dict[str, set[str]]]:
    """The global options and, per subcommand, its options, from the real parser."""
    parser = build_parser()
    global_opts = {s for a in parser._actions for s in a.option_strings}
    subs = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices
    return global_opts, {name: {s for a in sp._actions for s in a.option_strings} for name, sp in subs.items()}


GLOBAL, SUBCOMMANDS = _parser()


def _snippets(text: str) -> list[str]:
    """The code a doc shows: each line of each fenced block, then each code span outside them."""
    out = [line for m in FENCE.finditer(text) for line in m.group(2).splitlines()]
    out += [m.group(2) for m in SPAN.finditer(FENCE.sub("", text))]
    return out


def _yaml_snippets(text: str) -> list[str]:
    """An issue form: its code spans, and the lines of its block scalars that are a shell command."""
    return [m.group(2) for m in SPAN.finditer(text)] + [ln.strip() for ln in text.splitlines()
                                                       if ln.strip().startswith(("uv run taxfill", "taxfill "))]


def _invocations(snippet: str) -> list[tuple[str, list[str], list[str]]]:
    """Each ``taxfill`` command line in ``snippet``: (subcommand, its --options, the global --options before it).

    ``taxfill`` counts as the command when it starts the snippet or follows ``uv run [--project PATH]`` or ``$``;
    elsewhere it is a server name (``claude mcp add ... taxfill -- ...``) or prose. A comment ends the command."""
    tokens = snippet.split()
    found = []
    for i, tok in enumerate(tokens):
        if tok != "taxfill":
            continue
        prev = tokens[i - 1] if i else None
        if prev not in (None, "$", "run") and not (prev or "").startswith(("/", "~")):
            continue
        rest, global_opts = tokens[i + 1:], []
        while rest and rest[0].startswith("--"):
            global_opts.append(rest.pop(0))
            if global_opts[-1] == "--root" and rest:
                rest.pop(0)
        if not rest or not re.fullmatch(r"[a-z][a-z-]*", rest[0]):
            continue  # "taxfill <version> (taxfill-core <version>)": the --version text, not a command
        sub, options = rest[0], []
        for t in rest[1:]:
            if t.startswith("#") or t in ("|", "&&", ";", "\\"):
                break
            t = t.strip("[](),.;:`'\"")
            if t.startswith("--") and len(t) > 2:
                options.append(t.split("=", 1)[0])
        found.append((sub, options, global_opts))
    return found


def _all_invocations() -> dict[str, list[tuple[str, list[str], list[str]]]]:
    out = {}
    for rel in DOCS:
        text = _text(rel)
        snippets = _yaml_snippets(text) if rel.endswith(".yml") else _snippets(text)
        out[rel] = [inv for s in snippets for inv in _invocations(s)]
    return out


INVOCATIONS = _all_invocations()


@pytest.mark.parametrize("rel", DOCS)
def test_every_taxfill_command_in_the_docs_is_a_real_subcommand_with_real_options(rel):
    for sub, options, global_opts in INVOCATIONS[rel]:
        assert sub in SUBCOMMANDS, f"{rel}: `taxfill {sub}` is not a taxfill subcommand ({sorted(SUBCOMMANDS)})"
        for opt in global_opts:
            assert opt in GLOBAL, f"{rel}: `taxfill {opt}` is not a global option ({sorted(GLOBAL)})"
        for opt in options:
            assert opt in SUBCOMMANDS[sub] | GLOBAL, f"{rel}: `taxfill {sub}` has no option {opt}"


def test_the_scan_sees_the_onboarding_commands():
    """The scanner is not vacuous: the commands and options the onboarding docs teach are all found."""
    seen = {(sub, opt) for invs in INVOCATIONS.values() for sub, opts, _ in invs for opt in [None, *opts]}
    for sub in ("doctor", "demo", "call", "tools", "purge", "seed-blank"):
        assert (sub, None) in seen, sub
    for sub, opt in (("doctor", "--json"), ("doctor", "--clients"), ("demo", "--list"), ("demo", "--scenario"),
                     ("demo", "--steps"), ("demo", "--keep"), ("demo", "--json")):
        assert (sub, opt) in seen, (sub, opt)
    assert any("--root" in g for invs in INVOCATIONS.values() for _, _, g in invs)
    assert _invocations("claude mcp add --scope user taxfill -- uv run --project /X taxfill-mcp") == []
    assert _invocations("taxfill <version> (taxfill-core <version>)") == []


# ── the bare options in the doctor and demo passages ─────────────────────────────────────────────────────────


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    level = len(heading) - len(heading.lstrip("#"))
    nxt = re.search(rf"^#{{1,{level}}} ", text[start + len(heading):], re.M)
    return text[start:start + len(heading) + nxt.start()] if nxt else text[start:]


def _bullet(text: str, opening: str) -> str:
    start = text.index(opening)
    nxt = re.search(r"^(?:- |#)", text[start + len(opening):], re.M)
    return text[start:start + len(opening) + nxt.start()] if nxt else text[start:]


def _bare_options(passage: str) -> set[str]:
    return {m.group(2).split()[0] for m in SPAN.finditer(FENCE.sub("", passage))
            if re.match(r"--[a-z]", m.group(2))}


DOCTOR, DEMO = SUBCOMMANDS["doctor"] | GLOBAL, SUBCOMMANDS["demo"] | GLOBAL
PASSAGES = [
    ("docs/USER_GUIDE.md", lambda t: _section(t, "### Check your setup: `taxfill doctor`"), DOCTOR),
    ("docs/USER_GUIDE.md", lambda t: _section(t, "### Try it offline: `taxfill demo`"), DEMO),
    ("docs/TOOLS.md", lambda t: _section(t, "### Checking the setup and trying it offline"), DOCTOR | DEMO),
    ("docs/EXAMPLES.md", lambda t: _section(t, "## Running an example"), DEMO),
    ("docs/CHANGELOG.md", lambda t: _bullet(t, "- **`taxfill doctor`"), DOCTOR),
    ("docs/CHANGELOG.md", lambda t: _bullet(t, "- **`taxfill demo`"), DEMO),
    ("README.md", lambda t: t[t.index("`taxfill doctor` never goes online"):t.index("**2. Connect your agent**")],
     DOCTOR | DEMO),
    (".github/CONTRIBUTING.md", lambda t: t[t.index("2. **Check your setup:**"):t.index("4. **Run one focused test**")],
     DOCTOR | DEMO),
]


@pytest.mark.parametrize(("rel", "cut", "allowed"), PASSAGES,
                         ids=[f"{rel}#{n}" for n, (rel, _, _) in enumerate(PASSAGES)])
def test_every_bare_option_in_a_doctor_or_demo_passage_exists(rel, cut, allowed):
    passage = cut(_text(rel))
    options = _bare_options(passage)
    assert options <= allowed, f"{rel}: {sorted(options - allowed)} are not options of the command it describes"


def test_the_guide_names_every_doctor_and_demo_option():
    guide = _text("docs/USER_GUIDE.md")
    doctor_section = _section(guide, "### Check your setup: `taxfill doctor`")
    demo_section = _section(guide, "### Try it offline: `taxfill demo`")
    for opt in SUBCOMMANDS["doctor"] - {"-h", "--help"}:
        assert opt in doctor_section, opt
    for opt in SUBCOMMANDS["demo"] - {"-h", "--help"}:
        assert opt in demo_section, opt


# ── header, footer, check ids, exit codes, --version, the default scenario ───────────────────────────────────


GUIDE_DOCTOR = _section(_text("docs/USER_GUIDE.md"), "### Check your setup: `taxfill doctor`")


def test_the_quoted_header_is_doctors_first_line():
    report = doctor.DoctorReport(checks=[doctor.Check("python", "ok", "x")])
    assert doctor.render_text(report).splitlines()[0] == doctor.HEADER
    assert f"\n{doctor.HEADER}\n" in GUIDE_DOCTOR


def test_the_quoted_footers_are_doctors_last_line():
    ok = doctor.DoctorReport(checks=[doctor.Check("python", "ok", "x")])
    failing = doctor.DoctorReport(checks=[doctor.Check("python", "fail", "x", "f"), doctor.Check("uv", "fail", "y")])
    ready, problems = doctor.render_text(ok).splitlines()[-1], doctor.render_text(failing).splitlines()[-1]
    assert ready == "Result: ready (0 problems, 0 warnings)"
    assert problems == "Result: 2 problems — fix the [FAIL] lines above, then run `taxfill doctor` again"
    for line in (ready, problems):
        assert line in GUIDE_DOCTOR, line


def test_the_guide_names_doctors_checks_in_order(tmp_path, monkeypatch):
    monkeypatch.setenv("TAXFILL_WORKSPACE", str(tmp_path / "workspace"))
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "cache"))
    passage = GUIDE_DOCTOR[GUIDE_DOCTOR.index("named by its id:"):GUIDE_DOCTOR.index("A check with something")]
    named = [m.group(2) for m in SPAN.finditer(passage) if re.fullmatch(r"[a-z][a-z-]*", m.group(2))]
    report = doctor.run_doctor(None, which=lambda _name: None)  # uv "not found": the ids do not change
    assert named == [c.id for c in report.checks]


def test_a_mistyped_doctor_option_exits_2(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["doctor", "--no-such-option"])
    assert stop.value.code == 2 and "**2** on a mistyped option" in GUIDE_DOCTOR
    capsys.readouterr()


def test_version_prints_the_documented_text(capsys):
    from taxfill_core import __version__ as core_version

    from taxfill_mcp import __version__ as mcp_version

    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    out = capsys.readouterr().out.strip()
    assert out == f"taxfill {mcp_version} (taxfill-core {core_version})"
    template = "taxfill <version> (taxfill-core <version>)"
    for rel in ("docs/USER_GUIDE.md", "docs/TOOLS.md"):
        assert f"`{template}`" in _text(rel) or f"# {template}" in _text(rel), rel
    assert re.fullmatch(re.escape(template).replace(re.escape("<version>"), r"\S+"), out)


def test_the_default_scenario_is_the_documented_one():
    demo_parser = build_parser()._subparsers._group_actions[0].choices["demo"]
    default = next(a.default for a in demo_parser._actions if "--scenario" in a.option_strings)
    assert default == "w2-single" == demo.scenario_ids()[0]
    assert "uv run taxfill demo                          # the first scenario (w2-single)" in _text("docs/EXAMPLES.md")
    assert "Without `--scenario` it runs `w2-single`." in _text("docs/TOOLS.md")
    assert "the `w2-single` scenario, unless `--scenario` names another" in _text("docs/USER_GUIDE.md")


# ── doctor --clients prints the documented config blocks ─────────────────────────────────────────────────────


def _blocks(text: str, lang: str) -> list[str]:
    out = []
    for m in FENCE.finditer(text):
        if m.group(1) == lang:
            lines = m.group(2).splitlines()
            indent = min((len(ln) - len(ln.lstrip()) for ln in lines if ln.strip()), default=0)
            out.append("\n".join(ln[indent:] for ln in lines).strip())
    return out


def _printed_block(text: str, heading: str) -> str:
    """The indented lines printed under the line that starts with ``heading``."""
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith(heading)) + 1
    block = []
    for line in lines[start:]:
        if not line.startswith("    "):
            break
        block.append(line[4:])
    return "\n".join(block)


QUICKSTART = _section(_text("README.md"), "## Quickstart")
DOCUMENTED = [json.loads(b) for b in _blocks(QUICKSTART, "json")]
SNIPPETS = doctor.client_snippets(LAUNCH, checkout=Path(PLACEHOLDER))
PRINTED = doctor.render_text(doctor.DoctorReport(connect=SNIPPETS))


def test_the_snippets_equal_the_documented_blocks():
    desktop = next(b for b in DOCUMENTED if "type" not in b["mcpServers"]["taxfill"])
    vscode = next(b for b in DOCUMENTED if "type" in b["mcpServers"]["taxfill"])
    assert SNIPPETS["claude_desktop"] == desktop
    assert SNIPPETS["vscode_copilot"] == vscode
    [toml] = _blocks(QUICKSTART, "toml")
    assert tomllib.loads(SNIPPETS["codex_toml"]) == tomllib.loads(toml)
    commands = [ln.split("#", 1)[0].strip() for b in _blocks(QUICKSTART, "bash") for ln in b.splitlines()]
    assert SNIPPETS["claude_code"] in commands


def test_the_printed_snippets_parse_to_the_documented_blocks():
    desktop = json.loads(_printed_block(PRINTED, "Claude Desktop / Cowork"))
    vscode = json.loads(_printed_block(PRINTED, "VS Code / GitHub Copilot"))
    legacy = json.loads(_printed_block(PRINTED, "  only for an existing .vscode/mcp.json"))
    codex = tomllib.loads(_printed_block(PRINTED, "Codex CLI"))
    claude_code = _printed_block(PRINTED, "Claude Code")
    assert desktop in DOCUMENTED and vscode in DOCUMENTED
    assert codex == tomllib.loads(_blocks(QUICKSTART, "toml")[0])
    assert claude_code == SNIPPETS["claude_code"]
    # the legacy block is the deprecated "servers" form of the same entry, printed after the native one
    assert legacy == {"servers": {"taxfill": {k: v for k, v in vscode["mcpServers"]["taxfill"].items()
                                              if k != "tools"}}}
    assert PRINTED.index("VS Code / GitHub Copilot") < PRINTED.index(".vscode/mcp.json")


def test_doctor_and_the_docs_name_the_same_copilot_files():
    heading = next(ln for ln in PRINTED.splitlines() if ln.startswith("VS Code / GitHub Copilot"))
    for name in ("~/.copilot/mcp-config.json", ".mcp.json"):
        assert name in heading
        for rel in ("README.md", "README.zh-CN.md", "docs/USER_GUIDE.md"):
            assert name in _text(rel), (rel, name)
    assert "deprecated" in PRINTED and "February 2027" in PRINTED


# ── the commands the CLI suggests, and doctor's privacy claim, as the docs state them ─────────────────────────


def test_the_docs_name_the_taxfill_command_each_checkout_location_prints(tmp_path):
    """ONB-8: `uv run` does not put `taxfill` on PATH, so the demo's --steps lines, doctor's "Next:" line and the
    server's terminal hint start the way the install runs it; the guide and the examples page say which."""
    inside = " ".join(doctor.cli_words("checkout", REPO, cwd=REPO))
    outside = " ".join(doctor.cli_words("checkout", Path("<checkout>"), cwd=tmp_path))
    assert (inside, outside) == ("uv run taxfill", "uv run --project <checkout> taxfill")
    steps = _section(_text("docs/USER_GUIDE.md"), "### Try it offline: `taxfill demo`")
    for text in (steps, _section(_text("docs/EXAMPLES.md"), "## Running an example")):
        assert f"`{inside}`" in text and f"`{outside}`" in text
    assert "`uv run taxfill call …`" in _text(".github/CONTRIBUTING.md")


def test_the_docs_make_only_the_accurate_doctor_privacy_claim():
    """ONB-7: from an installed package the blank cache sits in the workspace, and doctor opens the cached blanks
    there by name; "its contents are never read" was not true. The claim is: it never lists the workspace or reads
    your files, and checks only the cached public blank forms, by name. (docs/CHANGELOG.md is the orchestrator's.)"""
    stale = re.compile(r"contents (?:are|were) (?:never|not)|never its contents|workspace is never read|"
                       r"never reads the workspace|goes online or reads your workspace")
    for rel in [d for d in DOCS if d != "docs/CHANGELOG.md"] + ["packages/mcp-server/src/taxfill_mcp/cli.py",
                                                                 "packages/mcp-server/src/taxfill_mcp/doctor.py"]:
        assert not stale.search(_text(rel)), rel
    guide = " ".join(_section(_text("docs/USER_GUIDE.md"), "### Check your setup: `taxfill doctor`").split())
    assert "never lists your workspace and never reads your files" in guide and "looked up by name" in guide
    tools = " ".join(_text("docs/TOOLS.md").split())
    assert "never lists the workspace or reads your files; it only checks the cached public blank forms by name" in tools
