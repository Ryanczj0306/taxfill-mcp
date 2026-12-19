"""``taxfill demo``: synthetic example scenarios, run offline through the real tool registry.

Each scenario is ONE JSON file in this package's ``examples/`` folder (``<id>.json``), documented by one row and
one section in docs/EXAMPLES.md (a test holds every figure the page quotes). Every person, number, employer and
address in them is fictitious: SSNs in the never-issued 999-88-xxxx range, "Example ..." employers and payers.

A scenario lists tool calls (``steps``) and the outcomes they must produce (``expect``). The runner calls each tool
exactly as ``taxfill call`` does, with these guarantees:

* offline: no step downloads anything. A step marked ``needs_blank`` (a fill and its verify) runs only when the
  pinned official blank is already in the blank cache, digest-checked; otherwise it is reported as skipped;
* the user's workspace is never touched: every tool that takes a workspace ``root`` gets a fresh temporary folder,
  deleted afterwards unless ``--keep`` is given (a scenario may not name a root of its own);
* output is a review draft: the scenarios show what the tools compute, not advice for any real person.

Scenario format (``"format": 1``)::

    {"format": 1, "id": "w2-single", "order": 1, "title": ..., "persona": ..., "shows": ..., "tax_year": 2025,
     "data": {"profile": {...}, ...},                 # objects the steps reuse: {"$data": "profile"}
     "steps": [{"id": "estimate", "tool": "estimate_refund", "note": "...", "args": {...},
                "expect_error": "...",               # optional: the step must be refused with this text
                "needs_blank": {"form": "f1040", "year": 2025}}],   # optional: run only from a cached blank
     "expect": [{"label": "Estimated refund", "at": "estimate.point", "equals": 1076, "format": "money"}]}

Inside ``args``: ``{"$data": NAME}`` inserts a ``data`` object; ``{"$from": "STEP.PATH"}`` an earlier step's
result; ``{"$merge": [A, B]}`` merges objects; a string starting with ``$workdir`` names a file in the temporary
folder. A PATH is dotted keys with ``[N]`` (list index), ``[key=value]`` (the first list item whose ``key`` equals
``value``) and ``["literal.key"]`` (a key with a dot in it), e.g. ``estimate.composition[slot=agi].amount``. An
expectation compares the value at ``at`` with ``equals``, ``startswith`` or ``contains`` (a substring, or a list
item equal to or containing the text); ``"format": "money"`` prints it as dollars.
"""
from __future__ import annotations

import copy
import json
import re
import shlex
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from importlib import resources
from pathlib import Path
from typing import Any

__all__ = [
    "FORMAT", "ScenarioError", "UnknownScenario", "StepResult", "CheckResult", "DemoResult",
    "scenario_ids", "load_scenario", "scenario_problems", "run_scenario", "blank_cached", "display",
    "render_step", "render_report", "call_line", "to_json",
]

FORMAT = 1
WORKDIR = "$workdir"
_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
_STEP_ID = re.compile(r"[a-z][a-z0-9_]*")
_OPS = ("equals", "startswith", "contains")
_TOKEN = re.compile(
    r'\.([A-Za-z_][A-Za-z0-9_]*)|\[(-?\d+)\]|\[([A-Za-z_][A-Za-z0-9_]*)=([^\]]*)\]|\["([^"\]]+)"\]')
_REF = re.compile(r"([a-z][a-z0-9_]*)(.*)", re.DOTALL)
DISCLAIMER = "Synthetic data only. A review draft, not tax advice; paper filing only."


class ScenarioError(ValueError):
    """A scenario file is malformed (a bug in the scenario, not in the tools)."""


class UnknownScenario(LookupError):
    """No scenario with that id ships in ``examples/``."""


# ── loading ──────────────────────────────────────────────────────────────────────────────────────────────────


def _examples():
    return resources.files("taxfill_mcp").joinpath("examples")


def _load_raw(scenario_id: str) -> dict:
    if not _ID.fullmatch(scenario_id or ""):
        raise UnknownScenario(scenario_id)
    path = _examples().joinpath(f"{scenario_id}.json")
    if not path.is_file():
        raise UnknownScenario(scenario_id)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScenarioError(f"examples/{scenario_id}.json is not valid JSON: {exc}") from None
    if not isinstance(raw, dict):
        raise ScenarioError(f"examples/{scenario_id}.json must hold a JSON object")
    return raw


def scenario_ids() -> list[str]:
    """Every shipped scenario id, in the order ``--list`` shows them (each file's ``order``, then id)."""
    ids = [entry.name[: -len(".json")] for entry in _examples().iterdir() if entry.name.endswith(".json")]
    return sorted(ids, key=lambda sid: (_load_raw(sid).get("order", 999), sid))


def load_scenario(scenario_id: str) -> dict:
    """The scenario ``examples/<scenario_id>.json``, checked for shape; :class:`UnknownScenario` if none ships."""
    raw = _load_raw(scenario_id)
    problems = scenario_problems(raw)
    if raw.get("id") != scenario_id:
        problems.insert(0, f"its id {raw.get('id')!r} is not its file name {scenario_id!r}")
    if problems:
        raise ScenarioError(f"examples/{scenario_id}.json: " + "; ".join(problems))
    return raw


def _refs(value: Any, key: str) -> list[Any]:
    """Every ``{key: X}`` reference inside ``value``."""
    if isinstance(value, dict):
        if len(value) == 1 and key in value:
            return [value[key]]
        return [ref for v in value.values() for ref in _refs(v, key)]
    if isinstance(value, list):
        return [ref for v in value for ref in _refs(v, key)]
    return []


def scenario_problems(scenario: dict, tools: dict[str, set[str]] | None = None) -> list[str]:
    """What is wrong with a scenario's shape (empty when nothing is). ``tools`` maps each registered tool to its
    argument names; given, every step must call a registered tool."""
    out: list[str] = []
    if scenario.get("format") != FORMAT:
        out.append(f"format must be {FORMAT}")
    if not _ID.fullmatch(str(scenario.get("id", ""))):
        out.append("id must be lowercase letters, digits and dashes")
    for key in ("title", "persona", "shows"):
        if not isinstance(scenario.get(key), str) or not scenario[key].strip():
            out.append(f"{key} must be a non-empty string")
    if not isinstance(scenario.get("tax_year"), int):
        out.append("tax_year must be a year")
    data = scenario.get("data", {})
    if not isinstance(data, dict):
        out.append("data must be an object")
        data = {}
    steps = scenario.get("steps")
    if not isinstance(steps, list) or not steps:
        return out + ["steps must be a non-empty list"]
    seen: list[str] = []
    for i, step in enumerate(steps, 1):
        where = f"step {i}"
        if not isinstance(step, dict):
            out.append(f"{where} must be an object")
            continue
        sid = step.get("id")
        if not isinstance(sid, str) or not _STEP_ID.fullmatch(sid) or sid in seen:
            out.append(f"{where}: id must be a unique snake_case name")
        where = f"step {sid!r}"
        if not isinstance(step.get("tool"), str):
            out.append(f"{where}: tool must be a tool name")
        elif tools is not None and step["tool"] not in tools:
            out.append(f"{where}: no tool {step['tool']!r} is registered")
        if not isinstance(step.get("args"), dict):
            out.append(f"{where}: args must be an object")
        elif "root" in step["args"]:
            out.append(f"{where}: a scenario never names a workspace root (the demo passes its temporary folder)")
        if "expect_error" in step and not isinstance(step["expect_error"], str):
            out.append(f"{where}: expect_error must be text")
        needs = step.get("needs_blank")
        if needs is not None and not (isinstance(needs, dict) and isinstance(needs.get("form"), str)
                                      and isinstance(needs.get("year"), int)):
            out.append(f"{where}: needs_blank must be {{form, year[, jurisdiction]}}")
        for name in _refs(step.get("args"), "$data"):
            if name not in data:
                out.append(f"{where}: $data {name!r} is not in data")
        for ref in _refs(step.get("args"), "$from"):
            m = _REF.fullmatch(ref) if isinstance(ref, str) else None
            if not m or m.group(1) not in seen:
                out.append(f"{where}: $from {ref!r} must name an earlier step")
            else:
                try:
                    _parse(m.group(2))
                except ScenarioError as exc:
                    out.append(f"{where}: {exc}")
        seen.append(sid)
    expect = scenario.get("expect")
    if not isinstance(expect, list):
        return out + ["expect must be a list"]
    for i, exp in enumerate(expect, 1):
        where = f"expectation {i}"
        if not isinstance(exp, dict) or not isinstance(exp.get("label"), str):
            out.append(f"{where} needs a label")
            continue
        ops = [op for op in _OPS if op in exp]
        if len(ops) != 1:
            out.append(f"{where} ({exp['label']}): give exactly one of {', '.join(_OPS)}")
        m = _REF.fullmatch(exp.get("at", "")) if isinstance(exp.get("at"), str) else None
        if not m or m.group(1) not in seen:
            out.append(f"{where} ({exp['label']}): at must start with a step id")
        else:
            try:
                _parse(m.group(2))
            except ScenarioError as exc:
                out.append(f"{where} ({exp['label']}): {exc}")
        if exp.get("format") not in (None, "money"):
            out.append(f"{where} ({exp['label']}): format is 'money' or absent")
    return out


# ── paths and references ─────────────────────────────────────────────────────────────────────────────────────


def _parse(path: str) -> list[tuple[str, Any]]:
    tokens: list[tuple[str, Any]] = []
    pos = 0
    while pos < len(path):
        m = _TOKEN.match(path, pos)
        if not m:
            raise ScenarioError(f"cannot read the path {path!r} at {path[pos:]!r}")
        if m.group(1) is not None:
            tokens.append(("key", m.group(1)))
        elif m.group(2) is not None:
            tokens.append(("index", int(m.group(2))))
        elif m.group(3) is not None:
            tokens.append(("select", (m.group(3), m.group(4))))
        else:
            tokens.append(("key", m.group(5)))
        pos = m.end()
    return tokens


class _Missing(LookupError):
    pass


def _get(obj: Any, path: str) -> Any:
    cur = obj
    for kind, arg in _parse(path):
        if kind == "key":
            if not isinstance(cur, dict) or arg not in cur:
                raise _Missing(f"no key {arg!r}")
            cur = cur[arg]
        elif kind == "index":
            if not isinstance(cur, list) or not -len(cur) <= arg < len(cur):
                raise _Missing(f"no item [{arg}]")
            cur = cur[arg]
        else:
            key, want = arg
            hits = [x for x in cur if isinstance(x, dict) and str(x.get(key)) == want] if isinstance(cur, list) else []
            if not hits:
                raise _Missing(f"no item with {key}={want}")
            cur = hits[0]
    return cur


class _Unavailable(Exception):
    """A ``$from`` names a step that has no result (skipped, refused or failed)."""

    def __init__(self, step: str, status: str) -> None:
        super().__init__(step)
        self.step, self.status = step, status


@dataclass
class _Context:
    data: dict
    workdir: Path
    steps: dict[str, StepResult]

    def lookup(self, ref: str) -> Any:
        step_id, path = _REF.fullmatch(ref).groups()
        done = self.steps.get(step_id)
        if done is None or done.status != "ok":
            raise _Unavailable(step_id, done.status if done else "not run")
        try:
            return copy.deepcopy(_get(done.result, path))
        except _Missing as exc:
            raise ScenarioError(f"$from {ref!r}: {exc} in the result of step {step_id!r}") from None


def _resolve(value: Any, ctx: _Context) -> Any:
    if isinstance(value, dict):
        if len(value) == 1:
            ((key, arg),) = value.items()
            if key == "$data":
                return _resolve(copy.deepcopy(ctx.data[arg]), ctx)
            if key == "$from":
                return ctx.lookup(arg)
            if key == "$merge":
                merged: dict = {}
                for part in arg:
                    part = _resolve(part, ctx)
                    if not isinstance(part, dict):
                        raise ScenarioError("$merge takes objects only")
                    merged.update(part)
                return merged
        return {k: _resolve(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, ctx) for v in value]
    if isinstance(value, str) and (value == WORKDIR or value.startswith(WORKDIR + "/")):
        rest = value[len(WORKDIR) + 1:]
        return str(ctx.workdir / rest) if rest else str(ctx.workdir)
    return value


# ── running ──────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class StepResult:
    n: int
    id: str
    tool: str
    note: str
    status: str = "ok"  # ok | refused (the expected refusal) | skipped | error | not run
    args: dict | None = None
    result: Any = None
    error: str | None = None
    reason: str | None = None
    root_injected: bool = False


@dataclass
class CheckResult:
    label: str
    at: str
    op: str
    expected: Any
    got: Any = None
    status: str = "ok"  # ok | mismatch | skipped
    format: str | None = None
    detail: str | None = None


@dataclass
class DemoResult:
    scenario: dict
    steps: list[StepResult] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)
    workdir: Path | None = None

    @property
    def ok(self) -> bool:
        return (all(s.status in ("ok", "refused", "skipped") for s in self.steps)
                and all(c.status in ("ok", "skipped") for c in self.checks))


def blank_cached(needs: dict) -> bool:
    """Whether the pinned official blank for ``needs`` ({form, year[, jurisdiction]}) is already in the blank cache,
    digest-checked. Never downloads."""
    from taxfill_core.discovery import load_form_pack
    from taxfill_core.fetch import cached_blank_path

    try:
        pack = load_form_pack(needs["form"], int(needs["year"]), needs.get("jurisdiction", "federal"))
    except (FileNotFoundError, ValueError):
        return False
    return cached_blank_path(pack.source_url, pack.pdf_sha256) is not None


def _number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return None


def _same(got: Any, want: Any) -> bool:
    if isinstance(want, bool) or isinstance(got, bool):
        return got is want
    if isinstance(want, (int, float)) and not isinstance(got, str):
        number = _number(got)
        return number is not None and number == _number(want)
    return got == want


def _holds(op: str, got: Any, want: Any) -> bool:
    if op == "equals":
        return _same(got, want)
    if op == "startswith":
        return isinstance(got, str) and isinstance(want, str) and got.startswith(want)
    if isinstance(got, str):
        return isinstance(want, str) and want in got
    if isinstance(got, list):
        return any(_same(item, want) or (isinstance(item, str) and isinstance(want, str) and want in item)
                   for item in got)
    return False


def run_scenario(scenario: dict, *, invoke: Callable[[str, dict], Any], workdir: Path,
                 root_tools: set[str] | frozenset[str] = frozenset(),
                 blank_ready: Callable[[dict], bool] = blank_cached,
                 on_step: Callable[[StepResult, int], None] | None = None) -> DemoResult:
    """Run every step of ``scenario`` through ``invoke(tool, args)`` and check its expectations.

    ``invoke`` raises on a tool error (its ``detail``, else its text, is what ``expect_error`` is matched against).
    A tool in ``root_tools`` gets ``root=workdir``. ``blank_ready(needs_blank)`` gates the steps that need a
    cached blank. ``on_step`` is called after each step (for live output).
    """
    result = DemoResult(scenario=scenario, workdir=workdir)
    ctx = _Context(data=scenario.get("data", {}), workdir=Path(workdir), steps={})
    steps = scenario["steps"]
    ready: dict[str, bool] = {}
    for n, step in enumerate(steps, 1):
        sr = StepResult(n=n, id=step["id"], tool=step["tool"], note=step.get("note", ""))
        needs = step.get("needs_blank")
        key = json.dumps(needs, sort_keys=True) if needs else ""
        if needs and key not in ready:
            ready[key] = bool(blank_ready(needs))
        if needs and not ready[key]:
            sr.status = "skipped"
            sr.reason = (f"the {needs['year']} {needs['form']} blank is not cached, and the demo never downloads "
                         f"(a first real fill_form caches it, or `taxfill seed-blank`)")
        else:
            try:
                args = _resolve(step["args"], ctx)
            except _Unavailable as gone:
                sr.status = "skipped" if gone.status == "skipped" else "not run"
                sr.reason = f"needs step {gone.step!r}, which was {gone.status}"
            except ScenarioError as exc:  # a $from path the earlier result does not have
                sr.status, sr.reason = "error", str(exc)
            else:
                if step["tool"] in root_tools:
                    args["root"] = str(workdir)
                    sr.root_injected = True
                sr.args = args
                want = step.get("expect_error")
                try:
                    sr.result = invoke(step["tool"], args)
                except Exception as exc:  # a tool error: the expected refusal, or a failure
                    sr.error = str(getattr(exc, "detail", None) or exc)
                    if want is not None and want in sr.error:
                        sr.status = "refused"
                    else:
                        sr.status = "error"
                        if want is not None:
                            sr.reason = f"expected a refusal saying {want!r}"
                else:
                    if want is not None:
                        sr.status = "error"
                        sr.reason = f"expected a refusal saying {want!r}, but the tool answered"
        ctx.steps[sr.id] = sr
        result.steps.append(sr)
        if on_step is not None:
            on_step(sr, len(steps))

    for exp in scenario.get("expect", []):
        op = next(o for o in _OPS if o in exp)
        check = CheckResult(label=exp["label"], at=exp["at"], op=op, expected=exp[op], format=exp.get("format"))
        step_id, path = _REF.fullmatch(exp["at"]).groups()
        done = ctx.steps[step_id]
        if done.status == "skipped":
            check.status, check.detail = "skipped", f"step {step_id!r} was skipped"
        elif done.status != "ok":
            check.status, check.detail = "mismatch", f"step {step_id!r} {done.status}"
        else:
            try:
                check.got = _get(done.result, path)
            except _Missing as exc:
                check.status, check.detail = "mismatch", f"{exc} in the result"
            else:
                if not _holds(op, check.got, check.expected):
                    check.status = "mismatch"
        result.checks.append(check)
    return result


# ── output ───────────────────────────────────────────────────────────────────────────────────────────────────


def display(value: Any, fmt: str | None = None) -> str:
    """A value as the demo prints it and docs/EXAMPLES.md quotes it: money as ``$1,076`` / ``-$185`` /
    ``$1,836.00``, booleans as yes / no."""
    if fmt == "money":
        number = _number(value)
        if number is not None:
            sign = "-" if number < 0 else ""
            number = abs(number)
            cents = isinstance(value, (float, Decimal)) or (isinstance(value, str) and "." in value)
            return f"{sign}${number:,.2f}" if cents else f"{sign}${int(number):,}"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value is None:
        return "none"
    if isinstance(value, list):
        return ", ".join(display(v) for v in value) or "(none)"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _short(text: str, limit: int = 160) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def call_line(step: StepResult, workdir: Path | None = None, command: str = "taxfill") -> str:
    """``step`` as a ``taxfill call`` command line a user can run by hand (POSIX shell quoting). ``command`` is how
    this install starts ``taxfill`` (doctor.taxfill_command(): ``uv run taxfill`` from a source checkout, where a
    bare ``taxfill`` is not on PATH; ONB-8), already shell-quoted."""
    args = dict(step.args or {})
    words = []
    if step.root_injected:
        args.pop("root", None)
        words += ["--root", str(workdir) if workdir is not None else "DEMO_FOLDER"]
    return " ".join([command, shlex.join([*words, "call", step.tool, json.dumps(args, ensure_ascii=False)])])


_TOOL_ERROR_PREFIX = re.compile(r"^Error executing tool [a-z_]+: ")


def render_step(step: StepResult, total: int) -> str:
    word = {"ok": "ok", "refused": "refused", "skipped": "skip", "error": "ERROR", "not run": "NOT RUN"}[step.status]
    width = len(str(total))
    line = f"  {step.n:>{width}}/{total} {word:<7} {step.tool:<26} {step.note}"
    error = _TOOL_ERROR_PREFIX.sub("", step.error or "")
    if step.status == "refused":
        line += f"\n{'':>{2 * width + 12}}refused as expected: {_short(error)}"
    elif step.status == "error":
        line += f"\n{'':>{2 * width + 12}}{_short(step.reason or '')}" if step.reason else ""
        line += f"\n{'':>{2 * width + 12}}tool error: {_short(error, 400)}" if error else ""
    elif step.reason:
        line += f"\n{'':>{2 * width + 12}}{step.reason}"
    return line


def render_report(result: DemoResult) -> str:
    """The expectations and the result line (the steps were printed as they ran)."""
    lines = ["", "Expected outcomes:"]
    for c in result.checks:
        want = display(c.expected, c.format)
        if c.status == "ok":
            got = display(c.got, c.format)
            full = c.op == "startswith" and got != want
            lines.append(f"  [ok] {c.label}: {want}" + (f" (in full: {_short(got)})" if full else ""))
        elif c.status == "skipped":
            lines.append(f"  [skip] {c.label}: {c.detail}")
        else:
            got = c.detail or display(c.got, c.format)
            verb = {"equals": "expected", "startswith": "expected text starting", "contains": "expected text with"}[c.op]
            lines.append(f"  [MISMATCH] {c.label}: {verb} {want!r}, got {_short(got)}")
    bad_steps = [s for s in result.steps if s.status in ("error", "not run")]
    held = sum(c.status == "ok" for c in result.checks)
    failed = sum(c.status == "mismatch" for c in result.checks)
    skipped = sum(c.status == "skipped" for c in result.checks)
    skipped_steps = sum(s.status == "skipped" for s in result.steps)
    if result.ok:
        head = f"Result: all {held} expected outcomes hold"
    else:
        head = (f"Result: {failed} of {len(result.checks)} expected outcomes do not hold"
                + (f", {len(bad_steps)} step(s) failed" if bad_steps else ""))
    extras = []
    if skipped:
        extras.append(f"{skipped} not checked")
    if skipped_steps:
        extras.append(f"{skipped_steps} step(s) skipped: no blank download in a demo")
    lines.append("")
    lines.append(head + (f" ({'; '.join(extras)})" if extras else "") + ".")
    lines.append(DISCLAIMER)
    return "\n".join(lines)


def to_json(result: DemoResult, *, kept: bool) -> dict:
    """The machine-readable result ``taxfill demo --json`` prints."""
    sc = result.scenario
    return {
        "demo": FORMAT,
        "scenario": {k: sc.get(k) for k in ("id", "title", "persona", "shows", "tax_year")},
        "ok": result.ok,
        "workdir": str(result.workdir) if kept and result.workdir is not None else None,
        "steps": [{k: v for k, v in asdict(s).items() if k != "root_injected"} for s in result.steps],
        "checks": [asdict(c) for c in result.checks],
        "disclaimer": DISCLAIMER,
    }
