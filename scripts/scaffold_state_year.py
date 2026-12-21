#!/usr/bin/env python
"""Scaffold a state form-pack year tranche: derive + probe candidate blank-PDF URLs.

The D2a blocker named in the ROADMAP: state form packs were TY2023-only, and the
pipeline made a new year expensive — ``fetch_blank`` takes a literal URL+digest,
only some state URLs carry a substitutable year token, and there was no tool
that turned "46 packs for TY<year>" into a managed work-list.

This script does the mechanical half. For every state pack of a BASE year it:

1. reads the pack's ``source_url``;
2. derives a candidate URL for the TARGET year by substituting every year token
   it can prove is a year token: 4-digit years (the base year AND the base+1
   upload-folder year, mapped together — AL files its TY2023 Form 40 under
   ``uploads/2024/01/23f40.pdf``), 2-digit form-year prefixes like ``23f40.pdf``,
   and MMYY revision suffixes like CT's ``ct-1040_1223.pdf``. A basename carrying
   a revision DATE (DC's ``…_01222024.pdf``, ID's ``…_08-23-2023.pdf``) cannot be
   derived and is reported as ``revision-dated``;
3. optionally probes each candidate with an HTTP HEAD/GET (``--probe``) and
   records found / redirect / 404 / no-token;
4. emits a work-list JSON + a human table.

Phase J JS3a added:

* ``--base newest`` — each form's base is the NEWEST shipped year below the
  target (UT 2025 triages against UT 2024, not 2023);
* ``--rows <json>`` — recorded discovery rows (``scripts/state_discovery_rows.json``:
  state, form_dir, year, url, sha256, verdict) replace the derived candidate for
  their (state, form, year), and the triage reports whether it reproduces the
  recorded verdict;
* a cache-first triage: a blank already in ``--cache-dir`` (or in the shared
  blank cache, when the row pins a digest) is triaged without a download, a
  digest mismatch is reported instead of trusted, and ``--offline`` never touches
  the network (an uncached candidate is ``NOT-CACHED``).

What it deliberately does NOT do: download-and-trust, introspect, or author
packs. Every candidate that probes OK still goes through the full quality gate
(fetch_blank with a human-confirmed digest -> taxfill introspect -> vision
field-map -> adversarial audit -> golden tests) — see docs/dev/CONTRIBUTING-PACKS.md.
A no-token or 404 row is REAL WORK (find the year's URL on the DOR forms index;
MA additionally needs a digest-verified Wayback mirror) and the work-list makes
that visible instead of silently truncating the tranche.

Usage:
    python scripts/scaffold_state_year.py --base-year 2023 --target-year 2025
    python scripts/scaffold_state_year.py --base newest --target-year 2025 --triage \\
        --rows scripts/state_discovery_rows.json
    python scripts/scaffold_state_year.py --base newest --target-year 2025 --triage --offline
    python scripts/scaffold_state_year.py --base newest --target-year 2026 --probe --tier1 \\
        --out scripts/worklists/tier1_ty2026_<date>.json

Phase K JK9 (2026-10-24) added ``--tier1 [PATH]``: only the tier-1 states of ``scripts/tier1_states.yaml`` (the
income-tax jurisdictions ranked by IRS SOI return count, cut to 12). JS7a's TY2026 sprint and JK8's state-blank watch
work from that list; dated work-lists go in ``scripts/worklists/``.

Phase K JK10 (2026-10-24) added two checks to ``--triage``, because identical field NAMES carried two base-pack
mis-binds forward (P-031: AL Form 40 2023 keyed one line high; P-032: ME 1040ME 2023's lines 21-23 rotated):

* primary — the label-adjacency guard (scripts/label_adjacency.py) on the BASE pack a port starts from: every
  numbered key must equal the line printed beside its widget on the base pack's own blank. A base with an unexcused
  disagreement is ``BASE-MISBOUND``: fix the base before porting it (``base_label_adjacency`` says which keys).
  The guard checks only line-bearing keys the anchor can read beside their widget, so the verdict carries the
  coverage: ``OK (n/m ...)`` at or above the floor of formpacks/label_adjacency_coverage.yaml, else ``UNCHECKED``
  (none checked) or ``PARTIAL n/m`` and the row is ``BASE-UNCHECKED``: vision-check the base's line binding by hand
  (``base_label_reason`` gives the ledger's reason). Both overrides apply whatever the candidate blank's state
  (no-year-token, NOT-CACHED, URL-DEAD ...); ``port_status`` keeps the status they replaced. A handfill.yaml base
  binds no AcroForm field, so it is ``NOT-APPLICABLE`` and keeps its port status (vision-check its overlay boxes on
  port: the gate reads none of them);
* secondary — each mapped widget's /Rect on the candidate blank against the base blank: a widget that moved (another
  page, or any edge more than MOVE_TOLERANCE pt away) turns a PORTABLE or NEAR-PORT verdict into ``RE-MAP``
  (``moved`` / ``moved_sample``).

``names_status`` keeps the field-name verdict alone, and a recorded row's ``reproduces`` compares that (the recorded
verdicts were measured by names).

Freshness issue #3 (2026-12-21) added the rotating-slot table (``slots`` in ``scripts/state_discovery_rows.json``,
read on every run, with or without ``--rows``). A state that posts the year in progress at a year-agnostic "current"
path and moves it to a dated archive path only after the next year arrives (NJ ``/pdf/current/1040.pdf`` ->
``/pdf/other_forms/tgi-ee/<year>/1040.pdf``; OK ``individuals/current/511-Pkt.pdf`` ->
``individuals/past-year/<year>/511-Pkt-<year>.pdf``) breaks the derivation once a pack is re-pointed at its archive
path: rolling the year in ``tgi-ee/2025`` gives ``tgi-ee/2026``, a URL that only exists after 2026 has itself rotated
out, so the TY2026 states watch would 404 quietly while the blank sat in the slot. In ``--base newest`` mode (the
forward-looking work-list the watch reads) a recorded slot is the candidate for every form whose base pack is NOT
already on that slot (``source: "slot"``, read by content like any rotating slot). A base pack ON the slot keeps the
old path (``no-year-token``, the watch reads the base URL by content), a recorded row still wins, and a fixed
``--base <year>`` census never uses a slot (the slot now serves a later year than the one it measures).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
STATES = REPO / "formpacks" / "states"
DEFAULT_ROWS = REPO / "scripts" / "state_discovery_rows.json"
DEFAULT_TIER1 = REPO / "scripts" / "tier1_states.yaml"
# Phase K JK10 (2026-10-24): a mapped widget whose /Rect edge moved by more than this (pt) between the base blank
# and the candidate forces a re-map; a whole-point rounding difference does not.
MOVE_TOLERANCE = 1.0
# Phase K JK10 (2026-10-24), fixer round 3: the label-adjacency verdict of a handfill.yaml base (never BASE-UNCHECKED)
# (fixer round 4 wording: the overlay boxes are not checked by the gate either, so the port's vision check covers them)
HANDFILL_BASE = "NOT-APPLICABLE (handfill base: no AcroForm binding; vision-check the overlay boxes on port)"

# A revision DATE in a basename: MMDDYY / MMDDYYYY / MM-DD-YYYY (DC 01222024, 011525; ID 08-23-2023). Month and day
# are range-checked so a form number next to a year (SC1040_2023) is not mistaken for one.
_REVISION_DATE = re.compile(r"(?<!\d)(0[1-9]|1[0-2])[-_]?(0[1-9]|[12]\d|3[01])[-_]?(?:20)?\d{2}(?!\d)")


def _candidate_url(url: str, base_year: int, target_year: int) -> tuple[str, bool]:
    """Substitute year tokens; returns (candidate, changed)."""
    shift = target_year - base_year
    head, _, tail = url.rpartition("/")
    # 4-digit years: the base year and the base+1 upload/publication year move together (AL: uploads/2024/01/23f40.pdf
    # -> uploads/2025/01/24f40.pdf). One pass, so base+1 -> target+1 cannot collide with base -> target.
    years = {str(base_year): str(target_year), str(base_year + 1): str(base_year + 1 + shift)}
    four = r"(?:(?<=%20)|(?<!\d))(\d{4})(?!\d)"      # a URL-encoded space (%20) separates, it does not join digits
    out_head = re.sub(four, lambda m: years.get(m.group(1), m.group(1)), head)
    out_tail = re.sub(four, lambda m: years.get(m.group(1), m.group(1)), tail)
    by2, ty2 = f"{base_year % 100:02d}", f"{target_year % 100:02d}"
    # Two-digit form-year prefixes in the basename only (e.g. 23f40.pdf -> 25f40.pdf),
    # guarded to the digit pair followed by a letter so we never touch route numbers.
    out_tail = re.sub(rf"(?<![0-9]){by2}(?=[A-Za-z])", ty2, out_tail)
    # MMYY revision suffixes at the end of the basename (CT: ct-1040_1223.pdf -> ct-1040_1224.pdf).
    def _mmyy(m: re.Match) -> str:
        yy = int(m.group(2))
        if yy in (base_year % 100, (base_year + 1) % 100):
            return f"{m.group(1)}{(yy + shift) % 100:02d}"
        return m.group(0)
    out_tail = re.sub(r"(?<=[_-])(0[1-9]|1[0-2])(\d{2})(?=\.pdf$)", _mmyy, out_tail)
    out = f"{out_head}/{out_tail}" if head else out_tail
    return out, out != url


def _revision_dated(url: str) -> bool:
    """True when the basename carries a revision DATE (MMDDYY / MMDDYYYY / MM-DD-YYYY) — not derivable."""
    return bool(_REVISION_DATE.search(urllib.parse.unquote(url.rpartition("/")[2])))


def _probe(url: str, timeout: float = 20.0) -> str:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "taxfill-scaffold/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (https .gov URLs from packs)
            ctype = resp.headers.get("Content-Type", "")
            return f"ok ({resp.status}, {ctype.split(';')[0] or 'unknown type'})"
    except Exception as exc:  # noqa: BLE001 — every failure is a work-list row, not a crash
        return f"unreachable ({type(exc).__name__}: {str(exc)[:60]})"


def _cached_blank(url: str, cache: Path, sha256: str | None) -> tuple[bytes | None, str | None]:
    """(bytes, None) from the triage cache or the shared blank cache; (None, reason) when absent or not the pin."""
    if cache.is_file():
        data = cache.read_bytes()
        if sha256 and hashlib.sha256(data).hexdigest() != sha256:
            return None, f"DIGEST-MISMATCH (cached {hashlib.sha256(data).hexdigest()[:12]}…, recorded {sha256[:12]}…)"
        return data, None
    if sha256:
        sys.path.insert(0, str(REPO / "packages" / "core" / "src"))
        from taxfill_core.fetch import cached_blank_path  # noqa: PLC0415

        shared = cached_blank_path(url, sha256)
        if shared is not None:
            return shared.read_bytes(), None
    return None, None


def _triage(url: str, mapped: set[str], cache: Path, timeout: float = 45.0, *, sha256: str | None = None,
            offline: bool = False, base_sha256: str | None = None, base_blank: Path | None = None) -> tuple[str, dict]:
    """Classify the port cost of the candidate blank against the base pack — cache first, digest-checked.

    This is the measurement that string-derivation alone CANNOT give (and whose
    absence made this script's first version over-optimistic: 39 of 46 URLs
    *derive*, but only 16 of 42 actually resolve to a PDF for TY2025). A blank
    whose AcroForm carries every field name the base pack maps is a cheap port
    — the f1040nr path; anything else is real vision-mapping work.
    """
    data, problem = _cached_blank(url, cache, sha256)
    if problem:
        return problem, {}
    if data is None:
        if offline:
            return "NOT-CACHED (offline)", {}
        try:
            data = _download(url, timeout)
        except Exception as exc:  # noqa: BLE001
            return f"URL-DEAD ({type(exc).__name__})", {}
        if not data.startswith(b"%PDF"):
            return "URL-DEAD (not a PDF)", {}
        if sha256 and hashlib.sha256(data).hexdigest() != sha256:
            return f"DIGEST-MISMATCH (downloaded {hashlib.sha256(data).hexdigest()[:12]}…, recorded {sha256[:12]}…)", {}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
    elif not data.startswith(b"%PDF"):
        return "URL-DEAD (not a PDF)", {}
    if base_sha256 and hashlib.sha256(data).hexdigest() == base_sha256:
        # JS5: NM TRD's gateway names a file by the GUID in its path, so a year swapped into the file name still
        # serves the BASE year's blank — once triaged as a print-only candidate for 2024 and 2025.
        return "SAME-AS-BASE (the candidate URL serves the base year's own blank)", {}
    try:
        from pypdf import PdfReader

        sys.path.insert(0, str(REPO / "packages" / "core" / "src"))
        # get_fields(), or the field-tree walk where pypdf raises KeyError('/AP') (AZ 140NR 2023's radio kids)
        from taxfill_core.verify import pdf_field_dicts  # noqa: PLC0415

        names = set(pdf_field_dicts(PdfReader(str(cache) if cache.is_file() else _spool(data, cache))))
    except Exception as exc:  # noqa: BLE001
        return f"UNREADABLE ({type(exc).__name__})", {}
    if not names:
        return "NO-ACROFORM (print-only that year?)", {}
    missing = [n for n in mapped if n not in names and not any(f.endswith("." + n) for f in names)]
    detail = {"blank_fields": len(names), "mapped": len(mapped), "missing": len(missing),
              "missing_sample": sorted(missing)[:5]}
    if not missing:
        status = "PORTABLE (identical topology)"
    elif len(missing) <= max(2, 0.05 * len(mapped)):
        status = f"NEAR-PORT ({len(missing)} fields moved)"
    else:
        status = f"RE-MAP ({len(missing)}/{len(mapped)} fields gone)"
    detail["names_status"] = status
    if base_blank is not None:
        moved = moved_widgets(mapped, widget_rects(base_blank), widget_rects(cache))
        detail.update({"moved": len(moved), "moved_sample": moved[:5]})
        if moved and not status.startswith("RE-MAP"):
            status = f"RE-MAP ({len(moved)} mapped widgets moved on the page)"
    return status, detail


# ── Phase K JK10 (2026-10-24): the secondary signal — a mapped widget that moved ──


def widget_rects(pdf: Path) -> dict[str, list[tuple[int, tuple[float, ...]]]]:
    """Qualified field name -> its widgets' (page, rect), in document order."""
    sys.path.insert(0, str(REPO / "packages" / "core" / "src"))
    from taxfill_core.packbuild import extract_fields  # noqa: PLC0415

    out: dict[str, list[tuple[int, tuple[float, ...]]]] = {}
    for w in extract_fields(pdf):
        out.setdefault(w["name"], []).append((w["page"], tuple(float(v) for v in w["rect"])))
    return out


def _widgets_of(rects: dict, name: str) -> list | None:
    if name in rects:
        return rects[name]
    hits = [k for k in rects if k.endswith("." + name)]
    return rects[hits[0]] if len(hits) == 1 else None


def moved_widgets(mapped: set[str], base: dict, candidate: dict, tolerance: float = MOVE_TOLERANCE) -> list[str]:
    """Mapped fields present on both blanks whose widgets changed page, count, or moved an edge > ``tolerance`` pt.

    A field missing from either blank is the name check's finding, not a move."""
    moved = []
    for name in sorted(mapped):
        a, b = _widgets_of(base, name), _widgets_of(candidate, name)
        if a is None or b is None:
            continue
        if len(a) != len(b) or any(pa != pb or max(abs(u - v) for u, v in zip(ra, rb, strict=True)) > tolerance
                                   for (pa, ra), (pb, rb) in zip(a, b, strict=True)):
            moved.append(name)
    return moved


# ── Phase K JK10 (2026-10-24): the primary check — the label-adjacency guard on the base pack ──


def _label_adjacency():
    import importlib.util  # noqa: PLC0415

    if "label_adjacency" not in sys.modules:
        spec = importlib.util.spec_from_file_location("label_adjacency", REPO / "scripts" / "label_adjacency.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["label_adjacency"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["label_adjacency"]


def base_blank(raw: dict, *, offline: bool) -> tuple[Path | None, str | None]:
    """The base pack's own pinned blank (shared cache first; fetched unless ``offline``), or (None, why not)."""
    url, sha = raw.get("source_url") or "", raw.get("pdf_sha256") or ""
    if not url or not sha:
        return None, "NO-BLANK (the base pack pins no source_url + pdf_sha256)"
    sys.path.insert(0, str(REPO / "packages" / "core" / "src"))
    from taxfill_core.fetch import cached_blank_path, fetch_blank  # noqa: PLC0415

    path = cached_blank_path(url, sha)
    if path is not None:
        return path, None
    if offline:
        return None, "NOT-CACHED (offline)"
    try:
        return fetch_blank(url, sha256=sha, mirrors=raw.get("mirror_urls") or ()), None
    except Exception as exc:  # noqa: BLE001 — a work-list row, not a crash
        return None, f"NO-BLANK ({type(exc).__name__})"


def base_label_check(pack_id: str, raw: dict, blank: Path) -> dict:
    """The label-adjacency guard on the base pack: {"checked", "lines", "off" (unexcused keys), "verdict"}.

    Phase K JK10 (2026-10-24): the verdict is OK only at or above the coverage ledger's floor
    (formpacks/label_adjacency_coverage.yaml): a base whose line-bearing keys the gate mostly cannot compare is
    ``UNCHECKED`` (none checked) or ``PARTIAL n/m``, never OK — 0 checked is not a pass; so is a base with an
    undeclared key family of 5+ keys the gate compares on no widget (fixer round 4), and so is one holding an
    undeclared key the anchor reads a printed line beside (fixer round 5, the declare-me rule). ``reason`` is the
    ledger's recorded reason for a shipped base below the floor."""
    la = _label_adjacency()
    keys = [{"key": e["line"], "field": e["field"], "on_state": e.get("on_state")}
            for e in (raw.get("fields") or []) if isinstance(e, dict) and "line" in e and "field" in e]
    res = la.check_blank(pack_id, blank, keys, raw.get("acroform_root") or "")
    bad = res.unexcused(la.load_exceptions())
    off = sorted({k for r in bad for k in r.claims}, key=la.B.line_sort_key)
    checked, lines = res.coverage
    ledger = la.load_ledger()
    verdict = la.coverage_verdict(checked, lines, ledger.floor, res.dark, res.declare) if not off else (
        f"OFF ({len(off)} key(s) off the line printed beside their widget: {', '.join(off[:8])}"
        f"{', ...' if len(off) > 8 else ''})")
    row = ledger.rows.get(pack_id)
    reason = f"{row.reason}: {row.note}" if row is not None and row.reason else ""
    return {"checked": checked, "lines": lines, "off": off, "verdict": verdict, "reason": reason}


def base_override(status: str, detail: dict, base_year: int) -> str:
    """Phase K JK10 (2026-10-24): the base pack's label-adjacency verdict overrides the port status, whatever the
    candidate blank's state (no-year-token, NOT-CACHED, URL-DEAD, revision-dated ...): ``OFF`` makes the row
    ``BASE-MISBOUND`` (fix the base first) and ``UNCHECKED`` / ``PARTIAL`` makes it ``BASE-UNCHECKED`` (check the
    base's line binding by hand: the gate could not). The status it replaced is kept as ``port_status``."""
    verdict = str(detail.get("base_label_adjacency") or "")
    if verdict.startswith("OFF ("):
        new = f"BASE-MISBOUND (fix the {base_year} pack first: {verdict[5:-1]})"
    elif verdict.startswith(("UNCHECKED", "PARTIAL")):
        new = (f"BASE-UNCHECKED (check the {base_year} pack's line binding by hand before porting; the "
               f"label-adjacency gate could not: {verdict})")
    else:
        return status
    detail["port_status"] = status
    return new


# The browser User-Agent taxfill_core.fetch uses: CO's host 403s a non-browser agent (JS3a, 2026-09-28).
_BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/124.0.0.0 Safari/537.36")


def _download(url: str, timeout: float) -> bytes:
    """GET with the browser User-Agent. A host with an incomplete TLS chain (tax.idaho.gov: Python's store lacks the
    intermediate a browser fetches by AIA) is retried through curl, which verifies against the system store — the
    bytes are still classified and, for a recorded row, digest-checked before they are used."""
    import ssl  # noqa: PLC0415
    import subprocess  # noqa: PLC0415

    req = urllib.request.Request(url, headers={"User-Agent": _BROWSER_UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return resp.read()
    except urllib.error.URLError as exc:
        if not isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
            raise
        done = subprocess.run(["curl", "-sSfL", "--max-time", str(int(timeout)), "-A", _BROWSER_UA, url],
                              capture_output=True, check=True)
        return done.stdout


def _spool(data: bytes, cache: Path) -> str:
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return str(cache)


def base_packs(target_year: int, base: str, states_dir: Path = STATES) -> list[tuple[int, Path]]:
    """(base year, pack path) for every form to triage: one fixed ``base`` year, or each form's newest year below target."""
    found: dict[tuple[str, str], tuple[int, Path]] = {}
    for pack_path in sorted(states_dir.glob("*/*/*/pack.yaml")) + sorted(states_dir.glob("*/*/*/handfill.yaml")):
        state, year_dir, form = pack_path.parts[-4], pack_path.parts[-3], pack_path.parts[-2]
        if not year_dir.isdigit():
            continue
        year = int(year_dir)
        if base == "newest":
            if year >= target_year:
                continue
            key = (state, form)
            if key not in found or year > found[key][0]:
                found[key] = (year, pack_path)
        elif year == int(base):
            found[(state, form)] = (year, pack_path)
    return [found[k] for k in sorted(found)]


def load_rows(path: Path | None) -> dict[tuple[str, str, int], dict]:
    if path is None or not path.is_file():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    return {(r["state"], r["form_dir"], int(r["year"])): r for r in rows}


def load_slots(path: Path = DEFAULT_ROWS) -> dict[tuple[str, str], dict]:
    """The rotating "current" slots (freshness issue #3, 2026-12-21): (state, form_dir) -> the slot row."""
    if not path.is_file():
        return {}
    slots = json.loads(path.read_text(encoding="utf-8")).get("slots") or []
    return {(s["state"], s["form_dir"]): s for s in slots}


def load_tier1(path: Path = DEFAULT_TIER1) -> list[str]:
    """The tier-1 state codes (lower case, in rank order) from the JK9 triage table; refuses a table whose tier-1 rows
    are not the top ``cut.size`` of its ranking, since the filter would then silently drop or add a state."""
    table = yaml.safe_load(path.read_text(encoding="utf-8"))
    tier1 = [r["state"] for r in table["tier1"]]
    ranked = [r["state"] for r in table["ranking"]][: table["cut"]["size"]]
    if tier1 != ranked:
        raise SystemExit(f"{path}: tier1 rows {tier1} are not the top {table['cut']['size']} of the ranking {ranked}; "
                         f"fix the table (packages/core/tests/test_tier1_states.py says where) before filtering on it")
    return [s.lower() for s in tier1]


def scaffold(target_year: int, base: str, *, rows_path: Path | None = None, probe: bool = False, triage: bool = False,
             offline: bool = False, cache_dir: Path | None = None, states_dir: Path = STATES,
             states: set[str] | None = None, slots_path: Path = DEFAULT_ROWS) -> list[dict]:
    """``states`` (lower-case codes) limits the work-list to those states; None means every state. ``slots_path``
    names the file whose ``slots`` table gives the rotating "current" slots (used in ``--base newest`` mode only)."""
    cache_dir = cache_dir or (REPO / ".cache" / "triage-blanks")
    rows = load_rows(rows_path)
    slots = load_slots(slots_path) if base == "newest" else {}
    out = []
    for base_year, pack_path in base_packs(target_year, base, states_dir):
        state, form = pack_path.parts[-4], pack_path.parts[-2]
        if states is not None and state not in states:
            continue
        raw = yaml.safe_load(pack_path.read_text(encoding="utf-8")) or {}
        url = raw.get("source_url") or ""
        row = {"state": state, "form": form, "kind": pack_path.name, "base_year": base_year, "base_url": url}
        shipped = states_dir / state / str(target_year) / form / pack_path.name
        if base == "newest" and shipped.is_file():
            # Nothing to port: the newest-base work-list is the OPEN work (a fixed --base keeps the old census).
            out.append({**row, "status": f"shipped ({target_year} pack exists)", "candidate_url": ""})
            continue
        # Phase K JK10 (2026-10-24): the label-adjacency guard on the base pack, for every form a port starts from
        base_detail: dict = {}
        base_pdf = None
        if triage and pack_path.name == "handfill.yaml":
            # fixer round 3: a handfill base binds no AcroForm field (its lines carry overlay coordinates), so there
            # is no binding for the gate to check and the port is a fresh map; its port status stands
            base_detail["base_label_adjacency"] = HANDFILL_BASE
        elif triage:
            base_pdf, why = base_blank(raw, offline=offline)
            check = base_label_check(f"states/{state}/{base_year}/{form}", raw, base_pdf) if base_pdf else None
            base_detail["base_label_adjacency"] = check["verdict"] if check else why
            if check and check["reason"]:
                base_detail["base_label_reason"] = check["reason"]
        recorded = rows.get((state, form, target_year))
        slot = slots.get((state, form))
        if recorded:
            candidate, changed, source = recorded["url"], True, "recorded"
        elif slot and url and slot["url"] != url:
            # freshness issue #3: the base pack sits on its dated archive path; the year in progress is in the slot
            candidate, changed, source = slot["url"], True, "slot"
        elif not url:
            out.append({**row, "status": base_override("no-source-url", base_detail, base_year), "candidate_url": "",
                        **base_detail})
            continue
        else:
            candidate, changed = _candidate_url(url, base_year, target_year)
            source = "derived"
        if source == "derived" and changed and _revision_dated(url):
            out.append({**row, "status": base_override("revision-dated (needs a recorded row)", base_detail, base_year),
                        "candidate_url": candidate, "source": source, **base_detail})
            continue
        status = "candidate" if changed else "no-year-token"
        detail: dict = dict(base_detail)
        if changed and triage:
            mapped = {e["field"] for e in (raw.get("fields") or []) if isinstance(e, dict) and "field" in e}
            status, more = _triage(candidate, mapped, cache_dir / f"{state}-{form}-{target_year}.pdf",
                                   sha256=(recorded or {}).get("sha256"), offline=offline,
                                   base_sha256=raw.get("pdf_sha256"), base_blank=base_pdf)
            detail.update(more)
        elif changed and probe and not offline:
            status = _probe(candidate)
        status = base_override(status, detail, base_year)
        if recorded:
            detail["recorded_verdict"] = recorded["verdict"]
            names = detail.get("names_status", detail.get("port_status", status))
            detail["reproduces"] = names.split(" (")[0] == recorded["verdict"] if triage else None
        out.append({**row, "candidate_url": candidate if changed else "", "source": source, "status": status,
                    **detail})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-year", type=int, default=None, help="the base year (same as --base <year>)")
    ap.add_argument("--base", default=None, help="a base year, or 'newest' (each form's newest year below the target)")
    ap.add_argument("--target-year", type=int, required=True)
    ap.add_argument("--rows", type=Path, default=None,
                    help=f"recorded discovery rows (JSON), e.g. {DEFAULT_ROWS.relative_to(REPO)}")
    ap.add_argument("--probe", action="store_true", help="HTTP HEAD each candidate (network)")
    ap.add_argument("--triage", action="store_true",
                    help="classify the port cost against the base pack's field map, cache first (downloads a "
                         "missing candidate unless --offline). This is the number that matters — string "
                         "derivation alone over-reports by ~2x.")
    ap.add_argument("--offline", action="store_true", help="never touch the network: triage only cached blanks")
    ap.add_argument("--cache-dir", type=Path, default=None, help="where --triage looks for and stores blanks")
    ap.add_argument("--out", type=Path, default=None, help="work-list JSON path (default: stdout summary only)")
    ap.add_argument("--tier1", type=Path, nargs="?", const=DEFAULT_TIER1, default=None,
                    help=f"only the tier-1 states of the JK9 triage table (default {DEFAULT_TIER1.relative_to(REPO)})")
    args = ap.parse_args()
    base = args.base or (str(args.base_year) if args.base_year else None)
    if base is None:
        ap.error("pass --base <year|newest> (or --base-year <year>)")

    states = set(load_tier1(args.tier1)) if args.tier1 else None
    rows = scaffold(args.target_year, base, rows_path=args.rows, probe=args.probe, triage=args.triage,
                    offline=args.offline, cache_dir=args.cache_dir, states=states)
    n_shipped = sum(1 for r in rows if r["status"].startswith("shipped"))
    n_candidates = sum(1 for r in rows if r["candidate_url"])
    n_blocked = len(rows) - n_candidates - n_shipped
    for r in rows:
        mark = "" if r.get("reproduces") in (None, True) else f"  [recorded {r['recorded_verdict']}]"
        print(f"{r['state']:>3} {r['form']:<16} {r['base_year']} {r['status']:<44} "
              f"{r['candidate_url'] or r['base_url']}{mark}")
    print(f"\n{len(rows)} packs: {n_shipped} already shipped, {n_candidates} with a candidate URL, {n_blocked} needing "
          f"manual URL research "
          f"(no year token / no source_url) — none are done until they pass fetch_blank + introspect + vision audit "
          f"+ golden tests.")
    if args.triage:
        buckets: dict[str, int] = {}
        for r in rows:
            buckets[r["status"].split(" (")[0]] = buckets.get(r["status"].split(" (")[0], 0) + 1
        print("Triage verdicts (this is the real cost breakdown):")
        for verdict, count in sorted(buckets.items(), key=lambda kv: -kv[1]):
            print(f"  {count:>3}  {verdict}")
        recorded = [r for r in rows if r.get("recorded_verdict")]
        if recorded:
            print(f"  recorded rows reproduced: {sum(1 for r in recorded if r['reproduces'])}/{len(recorded)}")
        off = [f"{r['state']}/{r['form']} {r['base_year']}" for r in rows
               if str(r.get("base_label_adjacency", "")).startswith("OFF")]
        print(f"  base packs with a key off its printed line (label-adjacency, P-031/P-032): {len(off)}"
              + (f" — {', '.join(off)}" if off else ""))
        unchecked = [f"{r['state']}/{r['form']} {r['base_year']} ({r['base_label_adjacency'].split(' (')[0]})"
                     for r in rows if str(r.get("base_label_adjacency", "")).startswith(("UNCHECKED", "PARTIAL"))]
        print(f"  base packs the label-adjacency gate mostly cannot check (BASE-UNCHECKED: vision-check the base's "
              f"line binding by hand): {len(unchecked)}" + (f" — {', '.join(unchecked)}" if unchecked else ""))
        print("  PORTABLE/NEAR-PORT = the cheap path (swap URL+digest, then STILL vision-audit every "
              "page: identical field NAMES do not prove the state kept its line NUMBERING).")
    if args.out:
        listing = {"base": base, "target_year": args.target_year, "packs": rows}
        if states is not None:
            listing["tier1"] = load_tier1(args.tier1)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(listing, indent=2) + "\n", encoding="utf-8")
        print(f"work-list written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
