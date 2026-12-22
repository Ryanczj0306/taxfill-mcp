"""`taxfill demo` (JO1): synthetic scenarios run offline through the real tool registry, in a temporary workspace.

Each scenario must hold every expected outcome with no network and a cold blank cache (the fill and verify steps are
skipped, never downloaded); every workspace a tool opens must be the demo's temporary folder, which is gone
afterwards. docs/EXAMPLES.md quotes every expected figure, and the scenarios carry only synthetic data.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import shlex
import socket
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from test_release_surfaces import COUNT_CLAIM, PRE_RELEASE

import taxfill_mcp.server as server
from taxfill_core.workspace import Workspace
from taxfill_mcp import demo, doctor
from taxfill_mcp.cli import main

REPO = Path(__file__).resolve().parents[3]
EXAMPLES_DIR = REPO / "packages" / "mcp-server" / "src" / "taxfill_mcp" / "examples"
EXAMPLES_MD = REPO / "docs" / "EXAMPLES.md"
IDS = demo.scenario_ids()
CONTRACT_IDS = ["w2-single", "f1-opt", "opt-to-h1b", "investor", "married", "amendment"]


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    """A cold blank cache, a decoy user workspace, temp folders under tmp_path, the sockets shut, and a record of
    every workspace root a tool opens."""
    monkeypatch.setenv("TAXFILL_WORKSPACE", str(tmp_path / "users-workspace"))
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "cold-cache"))
    temp = tmp_path / "tmp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    monkeypatch.chdir(tmp_path)

    def refuse(*_a, **_k):
        raise AssertionError("taxfill demo opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)

    roots: list[Path] = []
    original = Workspace.__init__

    def recording(self, base, year, *args, **kwargs):
        roots.append(Path(base))
        original(self, base, year, *args, **kwargs)

    monkeypatch.setattr(Workspace, "__init__", recording)

    class Box:
        pass

    box = Box()
    box.temp, box.roots, box.users_workspace = temp, roots, tmp_path / "users-workspace"
    return box


def _run(capsys, *argv: str) -> tuple[int, str, str]:
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _planted(monkeypatch, scenario_id: str, edit) -> None:
    """Serve an edited copy of a shipped scenario (the shipped file is never touched)."""
    real = demo._load_raw

    def load(sid: str) -> dict:
        raw = real(sid)
        if sid != scenario_id:
            return raw
        raw = copy.deepcopy(raw)
        edit(raw)
        return raw

    monkeypatch.setattr(demo, "_load_raw", load)


def _step(raw: dict, step_id: str) -> dict:
    return next(s for s in raw["steps"] if s["id"] == step_id)


# ── every scenario holds, offline, in its own temporary workspace ────────────────────────────────────────────


def test_the_contract_scenarios_ship():
    assert set(CONTRACT_IDS) <= set(IDS)
    assert IDS[: len(CONTRACT_IDS)] == CONTRACT_IDS  # --list order (each file's "order")
    assert sorted(p.stem for p in EXAMPLES_DIR.glob("*.json")) == sorted(IDS)


@pytest.mark.parametrize("scenario_id", IDS)
def test_every_scenario_holds_offline_in_a_temporary_workspace(sandbox, capsys, scenario_id):
    code, out, err = _run(capsys, "demo", "--scenario", scenario_id)
    assert code == 0, out + err
    assert re.search(r"^Result: all \d+ expected outcomes hold", out, re.M), out
    assert "[MISMATCH]" not in out and "ERROR" not in out and "NOT RUN" not in out
    assert out.rstrip().endswith(demo.DISCLAIMER)
    temp = sandbox.temp.resolve()
    assert all(root.resolve().is_relative_to(temp) for root in sandbox.roots), sandbox.roots
    assert Path(server.WORKSPACE_ROOT) not in sandbox.roots
    assert list(sandbox.temp.iterdir()) == []  # the temporary workspace is deleted
    assert not sandbox.users_workspace.exists()


def test_the_fill_steps_are_skipped_not_downloaded_with_a_cold_cache(sandbox, capsys):
    code, out, _ = _run(capsys, "demo", "--scenario", "w2-single")
    assert code == 0
    assert out.count("the 2025 f1040 blank is not cached, and the demo never downloads") == 2
    assert "[skip] Verify gate passes (cached blank only)" in out
    assert sandbox.roots and all(root.name.startswith("taxfill-demo-") for root in sandbox.roots)


def test_keep_leaves_the_temporary_workspace_and_says_where(sandbox, capsys):
    code, out, _ = _run(capsys, "demo", "--scenario", "w2-single", "--keep")
    assert code == 0
    kept = Path(re.search(r"a temporary workspace kept at (.+)\.$", out, re.M).group(1))
    assert kept.parent.resolve() == sandbox.temp.resolve()
    for name in ("profile.json", "RECONCILIATION.md", "CHECKLIST.md"):
        assert (kept / "2025" / name).is_file(), name
    code, out, _ = _run(capsys, "demo", "--scenario", "w2-single", "--keep", "--json")
    assert Path(json.loads(out)["workdir"]).is_dir()


def test_json_output(sandbox, capsys):
    code, out, _ = _run(capsys, "demo", "--scenario", "investor", "--json")
    report = json.loads(out)
    scenario = demo.load_scenario("investor")
    assert code == 0 and report["demo"] == demo.FORMAT and report["ok"] is True
    assert set(report) == {"demo", "scenario", "ok", "workdir", "steps", "checks", "disclaimer"}
    assert report["workdir"] is None and report["disclaimer"] == demo.DISCLAIMER
    assert report["scenario"]["id"] == "investor" and report["scenario"]["tax_year"] == 2025
    assert [s["id"] for s in report["steps"]] == [s["id"] for s in scenario["steps"]]
    assert all(s["status"] == "ok" for s in report["steps"])
    assert [c["label"] for c in report["checks"]] == [e["label"] for e in scenario["expect"]]
    assert all(c["status"] == "ok" for c in report["checks"])


def test_list(sandbox, capsys):
    code, out, _ = _run(capsys, "demo", "--list")
    assert code == 0
    listed = [line.split()[0] for line in out.splitlines() if line and not line.startswith(("Run", " "))]
    assert listed == IDS
    code, out, _ = _run(capsys, "demo", "--list", "--json")
    assert [s["id"] for s in json.loads(out)] == IDS
    assert sandbox.roots == []  # listing runs nothing


def test_steps_prints_commands_that_run_by_hand(sandbox, capsys):
    code, out, _ = _run(capsys, "demo", "--scenario", "w2-single", "--steps", "--keep")
    assert code == 0
    lines = [line[4:] for line in out.splitlines() if line.startswith("  $ ")]
    scenario = demo.load_scenario("w2-single")
    ran = [s for s in scenario["steps"] if "needs_blank" not in s]  # the fill steps are skipped: no line
    assert len(lines) == len(ran)
    # ONB-8: each line starts the way this install runs `taxfill`. From this source checkout, with the working
    # directory outside it, that is `uv run --project <checkout> taxfill` (a bare `taxfill` is not on PATH there).
    command = doctor.taxfill_command()
    assert command.startswith("uv run --project ~/") or command.startswith("uv run --project /"), command
    assert all(line.startswith(command + " ") for line in lines)
    argvs = [shlex.split(line[len(command) + 1:]) for line in lines]  # the taxfill arguments
    assert [argv[argv.index("call") + 1] for argv in argvs] == [s["tool"] for s in ran]
    kept = re.search(r"a temporary workspace kept at (.+)\.$", out, re.M).group(1)
    for argv in argvs:
        tool = argv[argv.index("call") + 1]
        args = json.loads(argv[-1])
        assert "root" not in args  # the root travels as --root
        assert (argv[0:2] == ["--root", kept]) == (tool in {"workspace_save", "workspace_record_position",
                                                            "workspace_reconcile"})

    by_tool = {argv[argv.index("call") + 1]: argv for argv in argvs}
    code, out, _ = _run(capsys, *by_tool["estimate_refund"])  # the printed line, run as typed
    assert code == 0 and json.loads(out)["point"] == 1076
    code, out, _ = _run(capsys, *by_tool["workspace_reconcile"])
    assert code == 0 and Path(kept, "2025", "RECONCILIATION.md").is_file()


# ── the exit codes ───────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("scenario_id", ["no-such-scenario", "../examples/w2-single", "W2-SINGLE", ""])
def test_an_unknown_scenario_exits_2(sandbox, capsys, scenario_id):
    code, out, err = _run(capsys, "demo", "--scenario", scenario_id)
    assert code == 2 and out == ""
    error = json.loads(err)
    assert error["error"] == "unknown scenario" and error["available"] == IDS


def test_a_planted_mismatch_exits_1(sandbox, capsys, monkeypatch):
    def edit(raw):
        next(e for e in raw["expect"] if e["at"] == "estimate.point")["equals"] = 1077

    _planted(monkeypatch, "w2-single", edit)
    code, out, _ = _run(capsys, "demo", "--scenario", "w2-single")
    assert code == 1
    assert "[MISMATCH] Estimated refund: expected '$1,077', got $1,076" in out
    assert re.search(r"^Result: 1 of \d+ expected outcomes do not hold", out, re.M)
    assert list(sandbox.temp.iterdir()) == []  # cleaned up on failure too


def test_a_refusal_with_other_words_or_an_answer_instead_of_a_refusal_exits_1(sandbox, capsys, monkeypatch):
    def edit(raw):
        _step(raw, "treaty")["expect_error"] = "some other refusal"
        _step(raw, "residency")["expect_error"] = "a refusal that never comes"

    _planted(monkeypatch, "f1-opt", edit)
    code, out, _ = _run(capsys, "demo", "--scenario", "f1-opt", "--json")
    steps = {s["id"]: s for s in json.loads(out)["steps"]}
    assert code == 1
    assert steps["treaty"]["status"] == "error" and "some other refusal" in steps["treaty"]["reason"]
    assert steps["residency"]["status"] == "error" and "but the tool answered" in steps["residency"]["reason"]


def test_a_tool_error_fails_the_step_and_what_depends_on_it(sandbox, capsys, monkeypatch):
    def edit(raw):
        _step(raw, "estimate")["args"]["year"] = 1900

    _planted(monkeypatch, "investor", edit)
    code, out, _ = _run(capsys, "demo", "--scenario", "investor")
    assert code == 1
    assert re.search(r"^\s+\d+/\d+ ERROR\s+estimate_refund", out, re.M), out
    assert re.search(r"^\s+\d+/\d+ NOT RUN\s+calc", out, re.M)  # qdcg reads the estimate's taxable income
    assert "[MISMATCH] Estimated bottom line" in out


def test_a_reference_to_a_missing_result_key_fails_the_step_without_a_traceback(sandbox, capsys, monkeypatch):
    def edit(raw):
        _step(raw, "qdcg")["args"]["args"]["qualified_dividends"] = {"$from": "schedule_b.no_such_key"}

    _planted(monkeypatch, "investor", edit)
    code, out, _ = _run(capsys, "demo", "--scenario", "investor")
    assert code == 1
    assert "$from 'schedule_b.no_such_key': no key 'no_such_key' in the result of step 'schedule_b'" in out
    assert "[MISMATCH] Tax with the preferential rates (calc)" in out
    assert list(sandbox.temp.iterdir()) == []


def test_a_scenario_that_names_a_root_is_refused_before_any_tool_runs(sandbox, capsys, monkeypatch):
    def edit(raw):
        _step(raw, "save")["args"]["root"] = str(sandbox.users_workspace)

    _planted(monkeypatch, "w2-single", edit)
    code, out, err = _run(capsys, "demo", "--scenario", "w2-single")
    assert code == 1 and out == ""
    error = json.loads(err)
    assert error["error"] == "invalid scenario" and "root" in " ".join(error["problems"])
    assert sandbox.roots == [] and not sandbox.users_workspace.exists()


def test_every_shipped_scenario_is_valid_against_the_registry():
    import asyncio

    tools = {t.name: set((t.inputSchema or {}).get("properties") or {}) for t in asyncio.run(server.mcp.list_tools())}
    for scenario_id in IDS:
        scenario = demo.load_scenario(scenario_id)
        assert scenario["format"] == demo.FORMAT and scenario["id"] == scenario_id
        assert demo.scenario_problems(scenario, tools) == [], scenario_id
    orders = [demo.load_scenario(sid)["order"] for sid in IDS]
    assert len(set(orders)) == len(orders)


def test_scenario_problems_names_each_mistake():
    good = demo.load_scenario("w2-single")
    tools = {"intake_checklist": {"tax_year", "profile"}}
    cases = {
        "an unknown tool": lambda r: r["steps"].__setitem__(0, {**r["steps"][0], "tool": "no_such_tool"}),
        "a $from to a later step": lambda r: _step(r, "estimate")["args"].__setitem__("year", {"$from": "summary.x"}),
        "an unknown $data name": lambda r: _step(r, "estimate")["args"].__setitem__("profile", {"$data": "nope"}),
        "two operators": lambda r: r["expect"][0].__setitem__("contains", "x"),
        "an expectation on no step": lambda r: r["expect"][0].__setitem__("at", "nostep.value"),
    }
    for what, edit in cases.items():
        raw = copy.deepcopy(good)
        edit(raw)
        assert demo.scenario_problems(raw, tools if what == "an unknown tool" else None), what


# ── synthetic data only ──────────────────────────────────────────────────────────────────────────────────────


def _strings(obj, trail=()):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield from _strings(value, trail + (str(key),))
    elif isinstance(obj, list):
        for value in obj:
            yield from _strings(value, trail)
    elif isinstance(obj, str):
        yield trail, obj


FICTITIOUS_PEOPLE = {"Jordan Q. Taxpayer"}  # the docs/samples W-2's persona; everyone else is "<First> Example"
FICTITIOUS_TICKERS = {"EXAMPLECO", "SAMPLEFUND", "DEMOTECH", "DEMOCORP", "OLDCO"}


@pytest.mark.parametrize("scenario_id", IDS)
def test_examples_carry_only_synthetic_data(scenario_id):
    text = (EXAMPLES_DIR / f"{scenario_id}.json").read_text(encoding="utf-8")
    for ssn in re.findall(r"\b\d{3}-\d{2}-\d{4}\b", text):
        assert ssn.startswith("999-88-"), ssn  # never issued
    for nine in re.findall(r"(?<![\d-])\d{9}(?![\d-])", text):
        assert nine.startswith("99988"), nine
    assert set(re.findall(r"\b\d{2}-\d{7}\b", text)) <= {"00-1234567"}  # EINs: the sample W-2's placeholder only
    assert "/Users/" not in text and "/home/" not in text and "~/" not in text and "C:\\\\" not in text
    for trail, value in _strings(json.loads(text)):
        last = trail[-1] if trail else ""
        if trail[-2:] == ("name", "value") or last == "employee_name":
            assert value in FICTITIOUS_PEOPLE or re.fullmatch(r"[A-Z][a-z]+ Example", value), value
        if last in ("employer", "payer", "employer_name", "broker", "institution"):
            assert value.startswith("Example "), value
        if last == "description" and re.fullmatch(r"\d+ sh \S+", value):
            assert value.split()[-1] in FICTITIOUS_TICKERS, value
        if last == "source":
            assert value.startswith("Example "), value


def _make_sample_w2():
    spec = importlib.util.spec_from_file_location("make_sample_w2", REPO / "scripts" / "make_sample_w2.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_w2_single_reads_the_sample_w2():
    """The demo's W-2 is docs/samples' W-2, box for box; its income is the same boxes in whole dollars."""
    make = _make_sample_w2()
    data = demo.load_scenario("w2-single")["data"]
    boxes = make.w2_boxes()
    assert data["w2_reading"] == boxes
    w2 = data["income"]["w2s"][0]

    def dollars(text: str) -> int:
        return int(Decimal(text.split()[-1]).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    for n in ("1", "2", "3", "4", "5", "6"):
        assert w2[f"box{n}"] == dollars(boxes[n]), n
    assert [(b["code"], b["amount"]) for b in w2["box12"]] == [
        (boxes[k].split()[0], dollars(boxes[k])) for k in ("12a", "12b")]
    assert make.PERSONA["employee_ssn"] == data["profile"]["identity"]["tax_id"]["value"]


# ── docs/EXAMPLES.md holds every figure ──────────────────────────────────────────────────────────────────────


def _sections(md: str) -> dict[str, str]:
    parts = re.split(r"^### `([a-z0-9-]+)`.*$", md, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def _cell(op: str, shown: str) -> set[str]:
    return {"equals": {shown}, "startswith": {f'starts with "{shown}"'},
            "contains": {f"includes {shown}", f'includes "{shown}"'}}[op]


def test_examples_md_has_a_row_and_a_section_per_scenario():
    md = EXAMPLES_MD.read_text(encoding="utf-8")
    assert re.findall(r"^\| \[`([a-z0-9-]+)`\]\(#", md, re.M) == IDS
    assert list(_sections(md)) == IDS


@pytest.mark.parametrize("scenario_id", IDS)
def test_examples_md_quotes_every_expected_figure(scenario_id):
    section = _sections(EXAMPLES_MD.read_text(encoding="utf-8"))[scenario_id]
    scenario = demo.load_scenario(scenario_id)
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 2 and not set(cells[1]) <= {"-"}:
            rows[cells[0]] = cells[1]
    rows.pop("Expected outcome", None)
    expected = {}
    for exp in scenario["expect"]:
        op = next(o for o in demo._OPS if o in exp)
        expected[exp["label"]] = (op, demo.display(exp[op], exp.get("format")))
    assert set(rows) == set(expected), "EXAMPLES.md's outcome rows differ from the scenario's expectations"
    for label, (op, shown) in expected.items():
        assert rows[label] in _cell(op, shown), (label, rows[label], shown)
    for step in scenario["steps"]:
        if "expect_error" in step:
            assert f"> {step['expect_error']}\n" in section, step["id"]
    assert scenario["persona"].split(" (fictitious)")[0].split(" and ")[0] in section


# ── frozen-surface wording: the module docstrings and the scenarios ship in the wheel ────────────────────────


@pytest.mark.parametrize("path", [
    REPO / "packages" / "mcp-server" / "src" / "taxfill_mcp" / "demo.py",
    REPO / "packages" / "mcp-server" / "src" / "taxfill_mcp" / "doctor.py",
    *sorted(EXAMPLES_DIR.glob("*.json")),
], ids=lambda p: p.name)
def test_wheel_files_carry_no_counts_or_pre_release_wording(path):
    text = path.read_text(encoding="utf-8")
    assert not COUNT_CLAIM.findall(text), COUNT_CLAIM.findall(text)
    assert not PRE_RELEASE.search(text), PRE_RELEASE.search(text)


# ── with a cached blank: the fill and the verify gate ────────────────────────────────────────────────────────


@pytest.mark.network
@pytest.mark.parametrize(("scenario_id", "form", "recomputed"), [("w2-single", "f1040", 2), ("amendment", "f1040x", 26)])
def test_the_fill_steps_fill_and_verify_from_a_cached_blank(tmp_path, monkeypatch, capsys, scenario_id, form,
                                                            recomputed):
    """The demo paths that need an official blank: cache it first (network), then the demo runs offline."""
    from taxfill_core.discovery import load_form_pack
    from taxfill_core.fetch import OfflineFetchError, fetch_pack_blank

    monkeypatch.setenv("TAXFILL_WORKSPACE", str(tmp_path / "users-workspace"))
    monkeypatch.setenv("TAXFILL_BLANKS_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    try:
        fetch_pack_blank(load_form_pack(form, 2025, "federal"))
    except OfflineFetchError as exc:
        pytest.skip(f"the 2025 {form} blank is not cached and cannot be downloaded: {exc}")
    code, out, _ = _run(capsys, "demo", "--scenario", scenario_id)
    assert code == 0, out
    assert "[skip]" not in out
    assert "[ok] Verify gate passes (cached blank only): yes" in out
    assert f"[ok] Lines recomputed independently (cached blank only): {recomputed}" in out
