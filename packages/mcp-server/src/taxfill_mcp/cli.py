"""`taxfill` CLI — local workspace management + a shell gateway to the MCP tools.

Subcommands:

    taxfill doctor [--json] [--clients]
                                 check this install offline: Python, packages, data, the server, the
                                 workspace folder (never listed, your files never read), the cached public
                                 blank forms (by name), uv; --clients
                                 prints the MCP config for Claude Code, Claude Desktop, Codex CLI, VS Code
    taxfill demo [--list] [--scenario ID] [--json] [--keep] [--steps]
                                 run a synthetic example end to end, offline, in a temporary workspace
                                 (docs/EXAMPLES.md); --steps prints each step as a `taxfill call` line
    taxfill status <year>        show what's in the workspace
    taxfill reconcile <year>     regenerate RECONCILIATION.md + CHECKLIST.md
    taxfill purge <year>         securely wipe a year's workspace (overwrite + delete)
    taxfill introspect <pdf>     emit a skeleton pack.yaml from a blank AcroForm PDF
    taxfill seed-blank <pdf>     cache a browser-saved blank, digest-checked (for a host that refuses fetchers)
    taxfill locate <pdf> --page N <needle>...
                                 print where labels sit on a print-only blank (overlay anchors)
    taxfill tools                list the callable MCP tools (name, description, args)
    taxfill call <name> [json]   invoke one MCP tool and print its JSON result
    taxfill web [--no-browser]   open the local web app (Chinese and English) on 127.0.0.1, until Ctrl+C;
                                 needs the taxfill-web package (the taxfill-mcp[web] extra)

The `tools`/`call` pair is a thin shell gateway over the same FastMCP tool
registry the stdio server exposes — so an agent that can run a shell command but
does not speak MCP (Codex CLI, a script, CI) can call every tool. It dispatches
through the live registry, so it always covers all tools with no per-tool code:

    taxfill call list_forms '{"jurisdiction": "federal", "year": 2023}'
    echo '{"year": 2023, "profile": {...}}' | taxfill call intake_checklist --stdin
    taxfill call render_form '{"form": "1040", "year": 2023, ...}' --out-dir ./pages

`call` prints the tool's structured JSON on stdout (image output — `render_form`
— is written to files and their paths returned). A global ``--root`` reaches every
tool that takes a workspace ``root`` (``taxfill --root ~/taxes call workspace_save
...``) unless the JSON names its own (P-044), and it is the call's workspace, so what
the other tools keep in the workspace (fetch_blank's ``local_blank`` storage) lands
there too. The blank cache does not move: the call uses the one it would use without
``--root``. ``taxfill --version`` prints both package versions.

Exit codes: 0 success; 1 a tool error, a failed doctor check or a demo outcome that
does not hold; 2 a usage error (bad arguments, an unknown tool or demo scenario) or
`web` without its package.

`locate` is the AUTHORING helper for hand-fill packs' ``overlay`` coordinates: it
searches the blank's text layer (pypdfium2) for each needle — a printed line number
such as ``5`` or a caption — and prints the tight box of every hit in PDF points,
user space, origin bottom-left (the frame ``overlay.x/y`` use; see
formpacks/CONVENTIONS.md). No OCR: the print-only blanks carry a text layer.

The workspace lives where the server puts it (``TAXFILL_WORKSPACE``, else an existing
``./taxfill-workspace``, else ``~/taxfill-workspace``; ``--root`` to override). `purge` is
destructive and PII-bearing, so it confirms interactively unless ``--yes`` is given.

Every path argument takes ``~/...`` even when the shell leaves it alone (quoted, or ``--root=~/x``),
and so does every path inside a ``call`` JSON argument (Phase K JK28).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

# _redact masks SSN/ITIN-like ids and long digit runs before an error prints to
# stderr — a shell agent may capture/log it. One shared implementation
# (taxfill_core.redact) serves the CLI AND the engine's own value-echoing
# errors, so the README's masking promise holds on the MCP path too.
from taxfill_core.datadir import home_display, user_path
from taxfill_core.redact import redact as _redact
from taxfill_core.workspace import (
    DEFAULT_RETURN,
    Workspace,
    WorkspaceBusyError,
    WorkspaceMissingError,
    WorkspaceVersionError,
    default_workspace_root,
)

# The SAME resolver the server uses — what the server writes, purge can wipe.
DEFAULT_ROOT = str(default_workspace_root())


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _cmd_status(args) -> int:
    ws = Workspace(args.root, args.year)
    st = ws.status()
    others = [r for r in ws.return_ids() if r != DEFAULT_RETURN]
    if not st["exists"] and others:
        print(f"Workspace {args.year} — {st['root']}")
        print(f"  no default return; other returns: {', '.join(others)}")
        return 0
    if not st["exists"]:
        print(f"No workspace for {args.year} under {home_display(args.root)!r}.")
        return 0
    print(f"Workspace {args.year} — {st['root']}")
    print(f"  profile: {'yes' if st['has_profile'] else 'no'}")
    print(f"  documents: {len(st['documents'])}  drafts: {len(st['drafts'])}")
    pos = st["positions"]
    print(f"  positions: {pos['total']} (decided {pos['decided']}, unverified {pos['unverified']}, open {pos['open']})")
    print(f"  RECONCILIATION.md: {'present' if st['reconciliation'] else 'not generated'}")
    if others:
        print(f"  other returns: {', '.join(others)}")
    if pos["unverified"]:
        print(f"  ⚠ {pos['unverified']} position(s) lack a confirmed source — not ready to file.")
    return 0


def _cmd_reconcile(args) -> int:
    ws = Workspace(args.root, args.year)
    if not ws.exists():
        print(f"No workspace for {args.year} under {home_display(args.root)!r}.", file=sys.stderr)
        return 1
    now = _now()
    r = ws.write_reconciliation(now=now)
    c = ws.write_checklist(now=now)
    print(f"Wrote {r}")
    print(f"Wrote {c}")
    return 0


def _cmd_purge(args) -> int:
    from taxfill_core.fetch import LOCAL_BLANKS_SUBDIR

    ws = Workspace(args.root, args.year)
    # A year folder taxfill wrote: a return's meta.json (the default return's or another's), or only fetch_blank's local_blank storage (`unmapped_blanks`, which
    # needs no saved profile; ONB-3). A folder of the year's name with neither is not ours and is never wiped.
    if not ws.return_ids() and not (ws.root / LOCAL_BLANKS_SUBDIR).is_dir():
        print(f"No workspace for {args.year} under {home_display(args.root)!r}.")
        return 0
    if not args.yes:
        print(f"This will PERMANENTLY wipe {ws.root} (profile, documents, drafts — all PII).")
        reply = input("Type the year to confirm: ").strip()
        if reply != str(args.year):
            print("Aborted — confirmation did not match.")
            return 1
    n = ws.purge()
    print(f"Purged {ws.root} ({n} file(s) scrubbed).")
    return 0


def _cmd_introspect(args) -> int:
    import yaml

    from taxfill_core.packbuild import build_skeleton, extract_fields, sentinel_sweep
    from taxfill_core.schemas.formpack import FormPack

    pdf = user_path(args.pdf)
    if not pdf.is_file():
        print(f"No such PDF: {home_display(pdf)}", file=sys.stderr)
        return 1
    out = user_path(args.out) if args.out else pdf.with_suffix("")
    out.mkdir(parents=True, exist_ok=True)
    skeleton = build_skeleton(pdf, form=args.form, jurisdiction=args.jurisdiction, tax_year=args.year, source_url=args.source_url)
    todo = skeleton.pop("_todo", [])
    # Prove the skeleton is structurally valid before handing it off.
    FormPack.model_validate(skeleton)
    (out / "pack.skeleton.yaml").write_text(
        "# SKELETON — line keys are raw field paths; rename them during vision mapping,\n"
        "# add relations/cross_form/identity_fields, then adversarially audit before shipping.\n"
        + yaml.dump(skeleton, sort_keys=False, allow_unicode=True, width=100)
    )
    # Every widget with its kind, flags, tooltip, /Opt, /DA, /Q and /AA actions (Phase K JK14, 2026-10-24): the
    # columns an author checks before mapping — a calculated or ReadOnly widget is usually the form's own total.
    widgets = extract_fields(pdf)
    (out / "fields.json").write_text(json.dumps(widgets, indent=1, ensure_ascii=False) + "\n")
    kinds = Counter(w["kind"] for w in widgets)
    n_calculated = sum(w["calculated"] for w in widgets)
    n_read_only = sum(w["read_only"] for w in widgets)
    (out / "MAPPING_TODO.md").write_text(
        f"# Mapping TODO — {args.form}\n\n"
        f"{len(skeleton['fields'])} fields, acroform_root = {skeleton['acroform_root']!r}.\n"
        f"Widgets by kind: {', '.join(f'{k} {n}' for k, n in sorted(kinds.items()))}; "
        f"{n_read_only} ReadOnly, {n_calculated} calculated (an /AA calculate or format script) — see fields.json.\n\n"
        "1. Rename each `line` from its raw field path to the printed line number/label "
        "(read them off the sentinel sweep render).\n"
        "2. Add `relations`, `cross_form`, `identity_fields`.\n"
        "3. Run the adversarial vision audit, fix, re-audit.\n\n"
        + ("## Needs attention\n" + "\n".join(f"- {t}" for t in todo) if todo else "## Needs attention\n- none detected\n")
    )
    if args.render:
        from taxfill_core.render import render_pdf
        sweep = sentinel_sweep(pdf, out / f"{pdf.stem}_sweep.pdf")
        pages = render_pdf(sweep, out, dpi=170)
        print(f"  sentinel sweep rendered: {len(pages)} page(s)")
    print(f"Skeleton pack for {args.form}: {len(skeleton['fields'])} fields, root={skeleton['acroform_root']!r}")
    if todo:
        print(f"  {len(todo)} field(s) need attention — see MAPPING_TODO.md")
    print(f"  widgets: {', '.join(f'{k} {n}' for k, n in sorted(kinds.items()))}; {n_read_only} ReadOnly, "
          f"{n_calculated} calculated")
    print(f"  wrote {out}/pack.skeleton.yaml + MAPPING_TODO.md + fields.json")
    return 0


def _pack_problems(exc: Exception) -> str:
    """What is wrong with a --pack file, PII-safe (Phase K JK28 final review, 2026-10-23).

    Field paths and messages for a schema error (input values never echoed, as the server's _validation_problems);
    the line and column for a YAML syntax error; the shape for a file that is not a mapping. Never the raw message,
    which may carry the expanded home path.
    """
    from pydantic import ValidationError  # noqa: PLC0415

    if isinstance(exc, ValidationError):
        problems = [
            f"{'.'.join(str(part) for part in err['loc']) or '(top level)'}: {err['msg']}"
            for err in exc.errors(include_url=False, include_input=False)
        ]
        return "; ".join(problems[:5]) + (f"; and {len(problems) - 5} more" if len(problems) > 5 else "")
    mark = getattr(exc, "problem_mark", None)
    if mark is not None:  # a yaml.MarkedYAMLError
        return f"YAML syntax error at line {mark.line + 1}, column {mark.column + 1}: {getattr(exc, 'problem', '')}"
    if "must be a YAML mapping" in str(exc):
        return "the file is not a YAML mapping of key: value pairs"
    return type(exc).__name__


def _cmd_seed_blank(args) -> int:
    from taxfill_core.fetch import FetchError, seed_blank

    url, sha256 = args.url, args.sha256
    if args.pack:
        import yaml  # noqa: PLC0415 - a pack.yaml that is not YAML raises yaml.YAMLError
        from taxfill_core.schemas.formpack import load_pack

        # A refusal names the pack as "~/..." (Phase K JK28): the raw error would print the expanded home path.
        try:
            pack = load_pack(args.pack)
        except OSError:
            print(f"not seeded: no readable pack at {home_display(args.pack)}", file=sys.stderr)
            return 1
        except (ValueError, yaml.YAMLError) as exc:  # pydantic's ValidationError is a ValueError
            print(f"not seeded: {home_display(args.pack)} is not a valid form pack ({_pack_problems(exc)}) — fix "
                  f"that pack.yaml, or pass --url and --sha256 instead of --pack", file=sys.stderr)
            return 1
        url, sha256 = url or pack.source_url, sha256 or pack.pdf_sha256
    if not url or not sha256:
        print("seed-blank needs --pack <pack.yaml>, or both --url and --sha256", file=sys.stderr)
        return 2
    try:
        path = seed_blank(args.pdf, url, sha256, cache_dir=args.cache_dir)
    except (FetchError, OSError, ValueError) as exc:
        # seed_blank's own refusals already say "~/..."; an OS error (an unwritable cache) carries the absolute path
        # in its filename, so that one is shown through home_display too.
        filename = getattr(exc, "filename", None) if isinstance(exc, OSError) else None
        filename = filename if isinstance(filename, (str, Path)) else None
        reason = f"{exc.strerror or type(exc).__name__}: {home_display(filename)}" if filename else str(exc)
        print(f"not seeded: {reason}", file=sys.stderr)
        return 1
    print(f"seeded {path} (sha256 {sha256.strip().lower()} verified) for {url}")
    return 0


def _cmd_locate(args) -> int:
    from taxfill_core.overlay import locate_labels, page_geometry

    pdf = user_path(args.pdf)
    if not pdf.is_file():
        print(f"No such PDF: {home_display(pdf)}", file=sys.stderr)
        return 1
    try:
        geom = page_geometry(pdf, args.page)
        hits = locate_labels(
            pdf, args.page, args.needles, match_case=args.match_case, whole_word=not args.substring
        )
    except ValueError as e:
        print(json.dumps({"error": "locate failed", "detail": _redact(str(e))}), file=sys.stderr)
        return 1
    total = sum(len(v) for v in hits.values())
    if args.json:
        payload = {
            "pdf": str(pdf),
            "page": geom,
            "frame": "PDF points, page user space, origin bottom-left (overlay.x / overlay.y frame)",
            "hits": {needle: [b.model_dump() for b in boxes] for needle, boxes in hits.items()},
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"{pdf.name} page {args.page}/{geom['pages']}: MediaBox {geom['width']:g} x {geom['height']:g} pt "
            f"(x0={geom['x0']:g}, y0={geom['y0']:g}), /Rotate {geom['rotation']}"
        )
        print("frame: PDF points, user space, origin bottom-left — y0 of a label is its baseline")
        print(f"{'needle':<24} {'x0':>8} {'y0':>8} {'x1':>8} {'y1':>8}  text")
        for needle, boxes in hits.items():
            if not boxes:
                print(f"{needle:<24} {'(no match)':>8}")
            for b in boxes:
                print(f"{needle:<24} {b.x0:>8.2f} {b.y0:>8.2f} {b.x1:>8.2f} {b.y1:>8.2f}  {b.text!r}")
        print(
            "\nauthor:  overlay: {page: N, x: <box left>, y: <label y0>, w: <box width>}  "
            "then fill_form -> render_form and vision-check the stamped page"
        )
    if total == 0:
        print(
            "no needle matched — check spelling/case (--match-case, --substring), or the page; a blank with NO "
            "text layer (scanned image) cannot be located and its coordinates must be estimated from a render",
            file=sys.stderr,
        )
        return 1
    return 0


def _server_mcp():
    """Lazily import the FastMCP server object (keeps status/purge/introspect light)."""
    from taxfill_mcp.server import mcp

    return mcp


def _cmd_tools(args) -> int:
    mcp = _server_mcp()
    tools = sorted(asyncio.run(mcp.list_tools()), key=lambda t: t.name)
    if args.json:
        payload = [
            {"name": t.name, "description": t.description, "inputSchema": t.inputSchema}
            for t in tools
        ]
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
        return 0
    for t in tools:
        schema = t.inputSchema or {}
        props = schema.get("properties", {}) or {}
        required = set(schema.get("required", []) or [])
        params = ", ".join(f"{k}*" if k in required else f"{k}?" for k in props) or "(none)"
        desc = (t.description or "").strip().splitlines()[0] if t.description else ""
        print(f"{t.name} — {desc}")
        print(f"    args: {params}")
    from taxfill_mcp.doctor import taxfill_command

    print(f"\n{len(tools)} tools ( * = required ). Invoke one with:")
    print(f"    {taxfill_command('call')} <name> '<json-args>'      (or pipe JSON with --stdin)")
    return 0


class ToolCallError(Exception):
    """A tool raised (bad arguments, an unmet precondition, a refusal): ``kind`` is the exception's type name and
    ``detail`` its message with SSN-like values masked (:func:`taxfill_core.redact.redact`)."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


def _takes_root(tool) -> bool:
    """Whether a registered tool takes the workspace ``root`` argument (the workspace_* tools, compare_scenarios)."""
    return "root" in ((getattr(tool, "inputSchema", None) or {}).get("properties") or {})


def _invoke(mcp, name: str, call_args: dict, *, out_dir: Path | None = None):
    """Call one tool through the live registry and return its payload as ``taxfill call`` prints it.

    Image blocks (render_form) are written to ``out_dir`` (a temp dir when None) and their paths returned under
    ``"images"``; FastMCP's ``{"result": X}`` envelope for a non-dict return is unwrapped. A tool that raises becomes
    :class:`ToolCallError`. ``taxfill call`` and ``taxfill demo`` share this, so the demo runs exactly what a shell
    user would.
    """
    try:
        res = asyncio.run(mcp.call_tool(name, call_args))
    except Exception as e:
        raise ToolCallError(type(e).__name__, _redact(str(e))) from e
    content, structured = res if isinstance(res, tuple) else (res, None)

    # peel off image blocks (render_form) -> write to disk, return their paths
    images: list[str] = []
    texts: list[str] = []
    for i, block in enumerate(content or []):
        btype = getattr(block, "type", None)
        if btype == "image":
            if out_dir is None:
                out_dir = Path(tempfile.mkdtemp(prefix="taxfill-render-"))
            out_dir.mkdir(parents=True, exist_ok=True)
            ext = {"image/png": "png", "image/jpeg": "jpg"}.get(getattr(block, "mimeType", ""), "png")
            path = out_dir / f"{name}_{i:02d}.{ext}"
            path.write_bytes(base64.b64decode(block.data))
            images.append(str(path))
        elif btype == "text":
            texts.append(block.text)

    # unwrap FastMCP's {"result": X} envelope (used for non-dict returns)
    payload = structured
    if isinstance(structured, dict) and list(structured.keys()) == ["result"]:
        payload = structured["result"]
    if payload is None and texts and not images:  # older SDK: no structured content
        try:
            payload = json.loads(texts[0])
        except (json.JSONDecodeError, IndexError):
            payload = {"text": texts}

    if images:
        base = payload if isinstance(payload, dict) else ({} if payload is None else {"result": payload})
        return {**base, "images": images}
    return payload if payload is not None else {}


@contextmanager
def _call_root(root: str | None) -> Iterator[None]:
    """``taxfill --root X call``: the call's workspace is X; its blank cache stays where it was (P-044, ONB-3).

    Tools without a ``root`` argument keep files in the workspace too: fetch_blank's ``local_blank`` (form='unmapped')
    stores the blank and its record under ``<workspace>/<year>/unmapped_blanks``, and get_form_map / fill_form /
    verify_form read them from there, all through the server's import-time ``WORKSPACE_ROOT``. That global and the
    ``TAXFILL_WORKSPACE`` environment variable point at X for this call only. The blank cache does not move with
    them: an installed package's default cache is ``<workspace>/.cache/blanks`` (fetch.default_cache_dir rule 3), so
    the cache this call would have used without --root is pinned through ``TAXFILL_BLANKS_CACHE`` (unless that is
    set already); the public blanks already downloaded are reused, not fetched again into X, and nothing of the
    cache lands under X. Everything is restored afterwards; with no --root nothing changes.
    """
    if root is None:
        yield
        return
    import taxfill_mcp.server as server
    from taxfill_core.fetch import CACHE_DIR_ENV, default_cache_dir
    from taxfill_core.workspace import WORKSPACE_ROOT_ENV

    saved_root = server.WORKSPACE_ROOT
    saved_env = {name: os.environ.get(name) for name in (WORKSPACE_ROOT_ENV, CACHE_DIR_ENV)}
    if not saved_env[CACHE_DIR_ENV]:
        os.environ[CACHE_DIR_ENV] = str(default_cache_dir())  # resolved before the workspace moves
    server.WORKSPACE_ROOT = os.environ[WORKSPACE_ROOT_ENV] = root
    try:
        yield
    finally:
        server.WORKSPACE_ROOT = saved_root
        for name, value in saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _cmd_call(args) -> int:
    mcp = _server_mcp()
    # 1. resolve the JSON arguments (positional string, --stdin, or none)
    try:
        if args.stdin:
            raw = sys.stdin.read().strip()
            call_args = json.loads(raw) if raw else {}
        elif args.args_json:
            call_args = json.loads(args.args_json)
        else:
            call_args = {}
    except json.JSONDecodeError as e:
        print(json.dumps({"error": "invalid JSON arguments", "detail": _redact(str(e))}), file=sys.stderr)
        return 2
    if not isinstance(call_args, dict):
        print(json.dumps({"error": "arguments must be a JSON object"}), file=sys.stderr)
        return 2

    # 2. validate the tool name against the live registry (nice error + discovery)
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    if args.name not in tools:
        print(
            json.dumps({"error": "unknown tool", "tool": args.name, "available": sorted(tools)}),
            file=sys.stderr,
        )
        return 2

    # 3. `taxfill --root X call <tool>` reaches the tool (P-044): a tool that takes `root` (the workspace_* tools,
    #    compare_scenarios) gets the --root the user typed unless the JSON names its own. Before this the server's
    #    import-time default (TAXFILL_WORKSPACE, ./taxfill-workspace or ~/taxfill-workspace) was used, so the
    #    SSN-bearing profile landed outside the folder the user chose and `taxfill --root X purge` missed it.
    if args.root_given and _takes_root(tools[args.name]) and "root" not in call_args:
        call_args = {**call_args, "root": str(user_path(args.root))}

    # 4. invoke; a tool that raises (bad args, unmet precondition) -> stderr + exit 1. A typed --root is also the
    #    workspace of the tools that take no `root` (ONB-3: fetch_blank's local_blank storage and its readers).
    try:
        with _call_root(str(user_path(args.root)) if args.root_given else None):
            out = _invoke(mcp, args.name, call_args, out_dir=user_path(args.out_dir) if args.out_dir else None)
    except ToolCallError as e:
        print(json.dumps({"error": e.kind, "detail": e.detail}), file=sys.stderr)
        return 1
    indent = None if args.indent is not None and args.indent < 0 else args.indent
    print(json.dumps(out, indent=indent, ensure_ascii=False, default=str))
    return 0


def _cmd_demo(args) -> int:
    import shutil

    from taxfill_mcp import demo
    from taxfill_mcp.doctor import taxfill_command

    def invalid(scenario_id: str, problems: list[str]) -> int:
        print(json.dumps({"error": "invalid scenario", "scenario": scenario_id, "problems": problems}),
              file=sys.stderr)
        return 1

    if args.list:
        try:
            scenarios = [demo.load_scenario(sid) for sid in demo.scenario_ids()]
        except demo.ScenarioError as exc:
            return invalid("*", [str(exc)])
        if args.json:
            print(json.dumps([{k: sc[k] for k in ("id", "title", "persona", "shows", "tax_year")} for sc in scenarios],
                             indent=2, ensure_ascii=False))
        else:
            for sc in scenarios:
                print(f"{sc['id']:<12} {sc['title']} (TY{sc['tax_year']})")
            print(f"\nRun one with:  {taxfill_command('demo', '--scenario')} <id>      (all synthetic, offline; "
                  f"docs/EXAMPLES.md)")
        return 0
    try:
        scenario = demo.load_scenario(args.scenario)
    except demo.UnknownScenario:
        print(json.dumps({"error": "unknown scenario", "scenario": args.scenario,
                          "available": demo.scenario_ids()}), file=sys.stderr)
        return 2
    except demo.ScenarioError as exc:
        return invalid(args.scenario, [str(exc)])

    mcp = _server_mcp()
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    problems = demo.scenario_problems(
        scenario, {name: set((t.inputSchema or {}).get("properties") or {}) for name, t in tools.items()})
    if problems:
        return invalid(args.scenario, problems)
    workdir = Path(tempfile.mkdtemp(prefix="taxfill-demo-"))

    command = taxfill_command()  # `uv run taxfill` from a checkout: a bare `taxfill` is not on PATH there (ONB-8)

    def on_step(step, total: int) -> None:
        if args.json:
            return
        if args.steps and step.args is not None:
            print(f"  $ {demo.call_line(step, workdir, command)}")
        print(demo.render_step(step, total), flush=True)

    if not args.json:
        print(f"taxfill demo — {scenario['id']}: {scenario['title']} (TY{scenario['tax_year']})")
        print(f"{scenario['persona']}")
        print("Offline; synthetic data; a temporary workspace "
              + ("kept at " + str(workdir) if args.keep else "deleted at the end") + ".\n")
    try:
        result = demo.run_scenario(
            scenario, invoke=lambda name, call_args: _invoke(mcp, name, call_args, out_dir=workdir / "pages"),
            workdir=workdir, root_tools={name for name, t in tools.items() if _takes_root(t)}, on_step=on_step)
    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)
    if args.json:
        print(json.dumps(demo.to_json(result, kept=args.keep), indent=2, ensure_ascii=False, default=str))
    else:
        print(demo.render_report(result))
    return 0 if result.ok else 1


def _cmd_doctor(args) -> int:
    from taxfill_mcp import doctor

    report = doctor.run_doctor(args.root, root_given=args.root_given, clients=args.clients)
    if args.json:
        print(json.dumps(doctor.to_json(report), indent=2, ensure_ascii=False))
    else:
        print(doctor.render_text(report))
    return 0 if report.ok else 1


def _cmd_web(args) -> int:
    """The local web app. Imported here only: the MCP server and the other commands never need its packages."""
    try:
        from taxfill_web.launch import run
    except ModuleNotFoundError as exc:
        print(f"The web app is not installed (no module {exc.name!r}). From a source checkout, run `uv sync` there. "
              "Otherwise install the extra: `pip install 'taxfill-mcp[web]'`.", file=sys.stderr)
        return 2
    run(user_path(args.root), open_browser=not args.no_browser, stop_with_stdin=args.stop_with_stdin)
    return 0


def _version() -> str:
    from taxfill_core import __version__ as core_version

    from taxfill_mcp import __version__ as mcp_version

    return f"taxfill {mcp_version} (taxfill-core {core_version})"


def build_parser() -> argparse.ArgumentParser:
    """The ``taxfill`` command line: every subcommand and option (the docs' CLI contract is tested against it)."""
    p = argparse.ArgumentParser(prog="taxfill", description="TaxFill local workspace management.")
    p.add_argument("--version", action="version", version=_version())
    p.add_argument("--root", default=None,
                   help=f"workspace root for status/reconcile/purge/doctor/web, and for `call`: passed to every tool that "
                        f"takes `root`, and the workspace of the call (the blank cache does not move) "
                        f"(default: {home_display(DEFAULT_ROOT)})")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, helptext in (
        ("status", _cmd_status, "show what's in the workspace"),
        ("reconcile", _cmd_reconcile, "regenerate RECONCILIATION.md + CHECKLIST.md"),
        ("purge", _cmd_purge, "securely wipe a year's workspace"),
    ):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("year", type=int)
        if name == "purge":
            sp.add_argument("--yes", action="store_true", help="skip the interactive confirmation")
        sp.set_defaults(_fn=fn)

    ip = sub.add_parser("introspect", help="emit a skeleton pack.yaml from a blank AcroForm PDF")
    ip.add_argument("pdf", help="path to the blank PDF")
    ip.add_argument("--form", required=True, help="form name, e.g. '1040-X' or '511'")
    ip.add_argument("--jurisdiction", default="federal", help="'federal' or 'states/<cc>'")
    ip.add_argument("--year", type=int, required=True)
    ip.add_argument("--source-url", required=True, dest="source_url", help="official URL of the blank PDF")
    ip.add_argument("--out", help="output dir (default: alongside the PDF)")
    ip.add_argument("--render", action="store_true", help="also render the sentinel sweep for vision mapping")
    ip.set_defaults(_fn=_cmd_introspect)

    sb = sub.add_parser("seed-blank", help="cache a browser-saved blank PDF after checking its sha256")
    sb.add_argument("pdf", help="the blank PDF saved from the official URL in a browser")
    sb.add_argument("--pack", help="a pack.yaml: take the URL and the digest from it")
    sb.add_argument("--url", help="the official URL the blank was saved from (a pack's source_url)")
    sb.add_argument("--sha256", help="the digest it must match (a pack's pdf_sha256)")
    sb.add_argument("--cache-dir", dest="cache_dir", help="blank cache (default: the workspace's .cache/blanks)")
    sb.set_defaults(_fn=_cmd_seed_blank)

    lp = sub.add_parser("locate", help="find printed labels on a print-only blank (hand-fill overlay anchors)")
    lp.add_argument("pdf", help="path to the blank PDF (fetch_blank's path)")
    lp.add_argument("--page", type=int, required=True, help="1-based page to search")
    lp.add_argument("needles", nargs="+", help="printed label text to find, e.g. 5 17 'Federal adjusted gross income'")
    lp.add_argument("--substring", action="store_true", help="match inside words too (default: whole words only)")
    lp.add_argument("--match-case", action="store_true", dest="match_case", help="case-sensitive search")
    lp.add_argument("--json", action="store_true", help="emit JSON (page geometry + hits)")
    lp.set_defaults(_fn=_cmd_locate)

    tp = sub.add_parser("tools", help="list the callable MCP tools (name, description, args)")
    tp.add_argument("--json", action="store_true", help="emit the full tool list + JSON input schemas")
    tp.set_defaults(_fn=_cmd_tools)

    cp = sub.add_parser("call", help="invoke one MCP tool and print its JSON result")
    cp.add_argument("name", help="tool name (see `taxfill tools`)")
    cp.add_argument("args_json", nargs="?", help="tool arguments as a JSON object string")
    cp.add_argument("--stdin", action="store_true", help="read the JSON arguments from stdin instead")
    cp.add_argument("--out-dir", dest="out_dir", help="dir for image output (render_form); default: a temp dir")
    cp.add_argument("--indent", type=int, default=2, help="JSON indent (default 2; negative = compact one line)")
    cp.set_defaults(_fn=_cmd_call)

    dr = sub.add_parser("doctor", help="check this install offline (no network; never lists your workspace or reads "
                                         "your files)")
    dr.add_argument("--json", action="store_true", help="emit the checks as JSON (home folder shown as ~)")
    dr.add_argument("--clients", action="store_true",
                    help="also print the MCP config for Claude Code, Claude Desktop, Codex CLI and VS Code "
                         "(absolute paths: contains your home-folder path)")
    dr.set_defaults(_fn=_cmd_doctor)

    dm = sub.add_parser("demo", help="run a synthetic example end to end, offline (never your workspace)")
    dm.add_argument("--scenario", default="w2-single", help="scenario id (default: w2-single; see --list)")
    dm.add_argument("--list", action="store_true", help="list the scenarios and exit")
    dm.add_argument("--json", action="store_true", help="emit the steps, their results and the checks as JSON")
    dm.add_argument("--keep", action="store_true", help="keep the temporary workspace folder (its path is printed)")
    dm.add_argument("--steps", action="store_true", help="print each step as a ready `taxfill call` command line")
    dm.set_defaults(_fn=_cmd_demo)

    wb = sub.add_parser("web", help="open the local web app in your browser (127.0.0.1 only; needs taxfill-mcp[web])")
    wb.add_argument("--no-browser", action="store_true", dest="no_browser",
                    help="only print the address, which works once")
    wb.add_argument("--stop-with-stdin", action="store_true", dest="stop_with_stdin",
                    help="for a program that starts this one: also stop when standard input closes")
    wb.set_defaults(_fn=_cmd_web)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # Whether --root was typed (P-044): `call` passes it on only then, so a call with no --root behaves exactly as
    # before (the server's own default, from the same resolver as DEFAULT_ROOT).
    args.root_given = args.root is not None
    if args.root is None:
        args.root = DEFAULT_ROOT
    try:
        return args._fn(args)
    except (WorkspaceBusyError, WorkspaceMissingError, WorkspaceVersionError) as exc:  # written for the user
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
