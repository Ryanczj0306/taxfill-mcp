"""Rollover draft: derive next year's form-pack DRAFT from the prior year's pack and the new year's blank.

    python scripts/rollover_draft.py --prior federal/2025/f8995 --new-blank PATH --out DIR [--source-url URL]
    python scripts/rollover_draft.py --prior federal/2025/sched_2 --truth federal/2026/sched_2 --out DIR   # backtest

It writes these files to DIR and nothing anywhere else:

* ``draft_pack.yaml``: the prior pack carried to the new blank. It is NOT a form pack: its ``rollover_draft`` block makes
  ``load_pack`` refuse it, every binding a person must check carries a ``# REVIEW Rnnn`` comment, and it is written only
  outside ``formpacks/``, ``knowledge/`` and ``packages/`` (of any checkout or data root, in any letter case). Nothing
  here promotes it; a person closes the review list, removes every REVIEW / LOST marker, deletes the block and moves
  the file (docs/dev/CONTRIBUTING-PACKS.md); test_pack_invariants refuses a file under formpacks/ with any of them.
* ``evidence.json``: per widget of the new blank, what each method saw (below), and the decision.
* ``review.md`` / ``review.json``: every item a person must decide, most dangerous first.
* ``truth.json`` (backtest only): the draft scored against the hand-made new-year pack.

The same inputs give byte-identical outputs (no clock, sorted everywhere; the inputs' sha256 are recorded).

Two independent methods per binding (the 2026-12-17 backtest, docs/dev/ROLLOVER.md):

* A, carry-forward: the prior pack's widget, found on the new blank by its name relative to the AcroForm root (a
  renamed root, 2025 Schedule 1 form1[0] -> topmostSubform[0], is a critical item) and its index; a name that moved
  more than MOVE_LIMIT points is treated as REUSED (the IRS renames nothing when it redesigns a row: 2026 Form 5329
  f3_13 went from the preparer's phone to line 61), and only then a same-kind widget at the same place on the same
  relative page is tried (position alone was wrong 50-67% of the time in the backtest, so it never stands alone).
  Pages are compared relative to the first page that carries a widget, so an IRS draft's cover sheet shifts nothing.
* B, label anchor: taxfill_core.anchor on both blanks: the printed line designator beside the widget, its tier and
  the caption beside it. The two readers (repin_final.read_blank, the anchor's packbuild.extract_fields) are joined
  per (qualified name, index in document order) and the join is CHECKED: any disagreement stops the rollover.

A binding is accepted without review only when ALL of these hold:
  1. its key is a printed line designator ("12", "5a", "line_7", "3.col_b": anchor_benchmark.key_line);
  2. A found the widget BY NAME within MOVE_LIMIT on the same relative page (a position match never qualifies), and
     its kind, /MaxLen and /Ff flags are unchanged; it is a text box (a checkbox or radio button never qualifies);
  3. B reads the SAME line at the top tier on the new blank (licensed for text boxes only), and B read that same line
     beside the prior widget on the prior blank (the prior binding itself is confirmed);
  4. the caption the anchor reads beside the widget is present on BOTH blanks and identical after normalising case,
     spacing and leader dots, digits kept (a line whose number held but whose meaning changed, 2026 Schedule 2
     lines 6-12, Form 8959 line 10, Schedule 8812 line 1 now citing 11b, has a different caption; a caption missing
     on either side cannot prove the meaning held). The anchor's caption is the text it reads beside the widget: a
     caption wrapped over several printed lines may be compared only in part (docs/dev/ROLLOVER.md, limits);
  5. the new caption is not "Reserved for future use";
  6. the key is not year-keyed (a rolled "h.2025" -> "h.2026" is always reviewed) and nothing else above raised a
     reason.
Everything else is carried as a proposal with a review item: names, SSNs, addresses and checkboxes (no printed
designator, so only A speaks for them; A alone was wrong 17-20% of the time there), A/B disagreements, changed
captions, moved or reused names, a missing on_state (critical), new widgets, removed lines, relations naming any line
not accepted (a ``sum(a..b)`` range names every member; one naming a lost line is critical), cross-form rules, and
every other top-level block of the prior pack (``mirror_urls`` is dropped: it pins the prior blank;
``signature.page`` follows a cover-sheet shift; a key list naming a lost key is high). Within critical, items with
evidence of a change (basis ``change``) sort before those critical only because nothing confirms them (basis
``unconfirmed``: a caption unreadable on a blank, or one differing only in its printed designator).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "packages" / "core" / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from anchor_benchmark import key_line  # noqa: E402
from repin_final import Blank, Widget, read_blank  # noqa: E402
from taxfill_core import anchor as A  # noqa: E402
from taxfill_core import datadir  # noqa: E402
from taxfill_core.fetch import cached_blank_path  # noqa: E402
from taxfill_core.packbuild import detect_acroform_root  # noqa: E402
from taxfill_core.schemas.formpack import load_pack  # noqa: E402
from taxfill_core.verify import _LETTER_RANGE_ENDPOINT_RE, _tokenize  # noqa: E402

MOVE_LIMIT = 12.0          # points: a name-matched widget further than this from its prior place is a reused name
PROTECTED = ("formpacks", "knowledge", "packages")
RISKS = ("critical", "high", "medium", "low")
_RESERVED_RE = re.compile(r"reserved\s+for\s+future\s+use", re.I)
_YEAR_RE = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
YEAR_WINDOW = 10           # years: a key naming a year this far back (or the form year) is year-keyed and rolls
DRAFT_MARK = "ROLLOVER DRAFT"
JOIN_TOL = 1.0             # points: the anchor reads /Rect rounded to whole points; read_blank keeps the floats
# Top-level blocks that list this pack's own line keys: a key the draft lost makes the block name a missing line.
KEY_BLOCKS = ("identity_fields", "identity_per_person", "identity_excluded_lines", "standalone_only_lines")
# Critical reasons that are evidence the binding changed (sorted first); the rest are critical because nothing
# confirms the binding held (a caption missing on a blank, or one that differs only in its printed designator).
EVIDENCE = ("caption changed:", "the label anchor reads line", "on_state", "prior on_state", "name reused",
            "name kept but", "the new caption reads")
# Top-level pack keys the draft writes itself (never carried): the new blank's own pin, and what only fits the old one.
OWN_KEYS = ("form", "jurisdiction", "tax_year", "source_url", "pdf_sha256", "acroform_root", "fields", "relations",
            "cross_form", "source_status", "draft_created")
DROPPED_KEYS = ("mirror_urls",)   # Wayback snapshots of the PRIOR blank's URL: wrong for the new blank by definition


class RolloverError(RuntimeError):
    """The draft cannot be made; the message says why."""


# ── inputs ───────────────────────────────────────────────────────────────────


def pack_path(pack_id: str, repo: Path = REPO) -> Path:
    path = repo / "formpacks" / pack_id / "pack.yaml"
    if not path.is_file():
        raise RolloverError(f"no pack at formpacks/{pack_id}/pack.yaml")
    return path


def cached_blank(pack_file: Path) -> Path:
    pack = load_pack(pack_file)
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        raise RolloverError(f"the blank of {pack_file} ({pack.source_url}) is not in the blank cache; fetch it first "
                            "(fetch_pack_blank) or pass its path")
    return path


def check_out_dir(out: Path, repo: Path = REPO) -> Path:
    """The output directory: never inside shipped data or code, never one that already holds files.

    Refused: any path with a component named formpacks, knowledge or packages in ANY letter case (macOS volumes are
    usually case-insensitive, so ``FORMPACKS/`` is ``formpacks/``; and this covers every checkout, sibling worktree
    and data root, not only the one this script runs from), and any path inside the same directory (same device and
    inode) as this repo's trees or ``taxfill_core.datadir``'s (``$TAXFILL_DATA_DIR``).
    """
    out = out.resolve()
    hit = next((part for part in out.parts if part.casefold() in PROTECTED), None)
    guarded: dict[tuple[int, int], str] = {}
    for tree in [repo / name for name in PROTECTED] + [datadir.formpacks_dir(), datadir.knowledge_dir()]:
        try:
            st = tree.stat()
        except OSError:
            continue
        guarded[(st.st_dev, st.st_ino)] = tree.name
    for parent in (out, *out.parents):
        if hit is not None:
            break
        try:
            st = parent.stat()
        except OSError:
            continue
        hit = guarded.get((st.st_dev, st.st_ino))
    if hit is not None:
        raise RolloverError(f"refusing to write under {hit}/: a rollover draft is never written where a pack or "
                            "shipped data lives (any checkout, any data root, any letter case)")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise RolloverError(f"{out} exists and is not an empty directory: a rollover never overwrites")
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ── normalisation helpers ────────────────────────────────────────────────────


def norm_caption(text: str | None) -> str | None:
    if not text:
        return None
    t = re.sub(r"[.\u2026]{2,}", " ", text)          # leader dots
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t or None


def qualified(root: str, field_name: str) -> str:
    if not root:
        return field_name
    return field_name if field_name.startswith(root + ".") or field_name == root else f"{root}.{field_name}"


def relative(root: str, name: str) -> str:
    return name[len(root) + 1:] if root and name.startswith(root + ".") else name


def under(root: str, name: str) -> bool:
    return not root or name.startswith(root + ".")


def kind_of(w: Widget) -> str:
    if w.ft == "/Btn":
        return "radio" if w.ff & (1 << 15) else ("pushbutton" if w.ff & (1 << 16) else "checkbox")
    return {"/Tx": "text", "/Ch": "choice", "/Sig": "signature"}.get(w.ft, w.ft or "unknown")


def is_entry(w: Widget) -> bool:
    x0, y0, x1, y1 = w.rect
    return kind_of(w) not in ("pushbutton", "signature") and (x1 - x0) > 0 and (y1 - y0) > 0


def first_widget_page(blank: Blank) -> int:
    """The first page that carries a widget: an IRS draft's cover sheet (no widget) is page 1 of the draft only, so
    pages are compared relative to this one (repin_final.page_offset reads the same cover sheet from the words)."""
    return min((w.page for w in blank.widgets), default=1)


def roll_year_key(key: str, prior_year: int, delta: int) -> str | None:
    """A key that names a year of the form ("h.2025", "4a.2025", "7.2019") rolls with the form; None when it names
    none. Every year from ``YEAR_WINDOW`` years back to the form year rolls: Form 8843 lines 7 and 11 span six years
    (7.2019..7.2024 on the 2025 form), and leaving the oldest column unrolled proposed a key the new form lacks."""
    def rolls(y: int) -> bool:
        return prior_year - YEAR_WINDOW <= y <= prior_year

    hits = [int(m.group(1)) for m in _YEAR_RE.finditer(key)]
    if not any(rolls(y) for y in hits):
        return None
    return _YEAR_RE.sub(lambda m: str(int(m.group(1)) + delta) if rolls(int(m.group(1))) else m.group(1), key)


def _bare(caption: str, designator: str | None) -> str:
    """A normalised caption without the designator tokens printed at its start or end ("f", "1 f", "(5a)")."""
    m = re.fullmatch(r"(?:line_?)?(\d*)([a-z]*)", (designator or "").lower())
    marks = {t for t in ((m.group(0), m.group(1), m.group(2)) if m else ()) if t}
    words = caption.split()
    while words and words[0].strip("().:") in marks:
        words.pop(0)
    while words and words[-1].strip("().:") in marks:
        words.pop()
    return " ".join(words)


# ── the derivation ───────────────────────────────────────────────────────────


@dataclass
class Item:
    risk: str
    kind: str
    subject: str
    why: str
    suggestion: str | None = None
    id: str = ""
    evidence: bool = True     # False: critical only because nothing confirms it (sorted after evidence of change)

    def sort_key(self) -> tuple:
        return (RISKS.index(self.risk), not self.evidence, self.kind, self.subject)


@dataclass
class Binding:
    key: str                  # the new-year key (a year-keyed key already rolled)
    prior_key: str
    attrs: dict               # the prior field entry's attributes, carried
    field: str | None         # relative field name on the new blank, None when A found nothing
    method: str               # name | position | none
    delta: float | None
    auto: bool = False
    reasons: list[str] = field(default_factory=list)
    item_ids: list = field(default_factory=list)


def _anchors(path: Path, blank: Blank) -> dict[tuple[str, int], A.WidgetAnchor]:
    """The label anchor per widget, joined to ``read_blank``'s widgets by (qualified name, index).

    Both readers index the widgets of one name in document order (page by page, /Annots order), but they are two
    readers: the join is checked, never assumed. A widget either reader has and the other has not, or one the two
    place on another page or another rectangle, stops the rollover (a silent mis-join would put one widget's printed
    line beside another's binding).
    """
    anchored = {(a.field, a.widget_index): a for a in A.anchor_widgets(path).widgets}
    named = {w.key: w for w in blank.widgets if w.name}
    problems = sorted({f"{k[0]}#{k[1]} only in read_blank" for k in named if k not in anchored}
                      | {f"{k[0]}#{k[1]} only in the anchor" for k in anchored if k not in named})
    for key, w in named.items():
        a = anchored.get(key)
        if a is None:
            continue
        if a.page != w.page or (len(a.rect) == 4 and _delta(tuple(a.rect), w.rect) > JOIN_TOL):
            problems.append(f"{key[0]}#{key[1]}: page {w.page} / {a.page}, rect {w.rect} / {a.rect}")
        elif kind_of(w) != a.kind:
            problems.append(f"{key[0]}#{key[1]}: kind {kind_of(w)} / {a.kind}")
    if problems:
        raise RolloverError(f"{path.name}: read_blank and the label anchor disagree on {len(problems)} widget(s), "
                            f"e.g. {problems[:3]}: the two methods cannot be joined")
    return anchored


def _delta(a: tuple, b: tuple) -> float:
    return max(abs(x - y) for x, y in zip(a, b))


def _prior_targets(entry: dict, root: str, prior: Blank) -> tuple[list[Widget], str | None]:
    """The prior blank's widgets of the entry's field (the one carrying its on_state first), and a problem or None."""
    name = qualified(root, entry["field"])
    widgets = [w for w in prior.widgets if w.name == name]
    on_state = entry.get("on_state")
    if widgets and on_state:
        carrying = [w for w in widgets if on_state in w.states]
        if not carrying:
            return widgets, f"prior on_state {on_state} is on no widget of {name} on the prior blank"
        return carrying, None
    return widgets, None


def new_root_of(root: str, new: Blank) -> str:
    """The new blank's AcroForm root: the prior one while every named widget still sits under it."""
    names = [w.name for w in new.widgets if w.name]
    if all(under(root, n) for n in names):
        return root
    depth = len(root.split("."))          # keep the prior root's depth ("topmostSubform[0]" -> "form1[0]")
    heads = {".".join(n.split(".")[:depth]) for n in names if n.count(".") >= depth}
    if len(heads) == 1 and all(n.count(".") >= depth for n in names):
        return heads.pop()
    return detect_acroform_root(names)


def relation_lines(rule: str, keys: list[str]) -> set[str]:
    """The pack keys a relation names, read with the verifier's own tokenizer; a ``sum(a..b)`` range names every
    member (verify expands digit+letter ranges) and, to be safe, every key the prior pack lists between its ends."""
    known = set(keys)
    try:
        tokens = _tokenize(rule)
    except ValueError:
        tokens = [("name", t) for t in re.findall(r"(?<![\w.])[\w]+(?:\.[\w]+)*", rule)]
    named: set[str] = set()
    for i, (kind, text) in enumerate(tokens):
        if kind not in ("lineid", "name"):
            continue
        if text in known:
            named.add(text)
        if tokens[i + 1:i + 2] == [("op", "..")] and i + 2 < len(tokens):
            end = tokens[i + 2][1]
            a, b = _LETTER_RANGE_ENDPOINT_RE.fullmatch(text), _LETTER_RANGE_ENDPOINT_RE.fullmatch(end)
            if a and b and a.group(1) == b.group(1):
                named.update(k for c in range(ord(a.group(2)), ord(b.group(2)) + 1)
                             if (k := f"{a.group(1)}{chr(c)}") in known)
            if text in known and end in known:
                lo, hi = sorted((keys.index(text), keys.index(end)))
                named.update(keys[lo:hi + 1])
    return named


def derive(prior_file: Path, prior_pdf: Path, new_pdf: Path, *, new_year: int | None = None,
           source_url: str | None = None) -> dict:
    """The whole rollover as plain data (written by ``write``)."""
    raw = yaml.safe_load(prior_file.read_text(encoding="utf-8"))
    load_pack(prior_file)  # the prior pack must itself be valid
    root = raw["acroform_root"]
    prior_year = int(raw["tax_year"])
    year = new_year or prior_year + 1
    delta_years = year - prior_year
    if sha256(prior_pdf) != raw["pdf_sha256"]:
        raise RolloverError(f"{prior_pdf} is not the prior pack's pinned blank (sha256 differs)")
    prior, new = read_blank(prior_pdf.read_bytes()), read_blank(new_pdf.read_bytes())
    old_anchor, new_anchor = _anchors(prior_pdf, prior), _anchors(new_pdf, new)
    old_first, new_first = first_widget_page(prior), first_widget_page(new)
    page_shift = new_first - old_first
    new_root = new_root_of(root, new)
    new_by_key = {w.key: w for w in new.widgets if w.name}
    items: list[Item] = []

    def add(risk: str, kind: str, subject: str, why: str, suggestion: str | None = None) -> Item:
        item = Item(risk, kind, subject, why, suggestion)
        items.append(item)
        return item

    if new_root != root:
        add("critical", "structure", "acroform_root",
            f"the new blank's widgets do not all sit under the prior root {root!r}; its root reads {new_root!r}: "
            "names were carried relative to the root, so every binding below rests on that rename")
    if not any(w.name and under(new_root, w.name) for w in new.widgets):
        add("critical", "structure", "acroform_root",
            f"no widget of the new blank sits under the root {new_root!r}: every binding below is suspect")

    def new_name(old_name: str) -> str:
        return qualified(new_root, relative(root, old_name))

    # A: claim new widgets by name first (all keys), then by position for what is left.
    rows: list[list] = []          # [binding, prior widget, new widget]
    claimed: set[tuple[str, int]] = set()
    for entry in raw.get("fields", []):
        targets, problem = _prior_targets(entry, root, prior)
        old_w = targets[0] if targets else None
        rolled = roll_year_key(entry["line"], prior_year, delta_years) or entry["line"]
        attrs = {k: v for k, v in entry.items() if k not in ("line", "field")}
        b = Binding(key=rolled, prior_key=entry["line"], attrs=attrs, field=None, method="none", delta=None)
        if problem:
            b.reasons.append(problem)
        if old_w is None:
            b.reasons.append("prior widget not on the prior blank")
            rows.append([b, None, None])
            continue
        cand = new_by_key.get((new_name(old_w.name), old_w.index))
        if cand is not None and kind_of(cand) != kind_of(old_w):
            b.reasons.append(f"name kept but the widget kind changed: {kind_of(old_w)} -> {kind_of(cand)}")
        elif cand is not None:
            same_page = (old_w.page - old_first) == (cand.page - new_first)
            moved = _delta(old_w.rect, cand.rect) if same_page else None
            if moved is not None and moved <= MOVE_LIMIT:
                b.field, b.method, b.delta = relative(new_root, cand.name), "name", round(moved, 2)
                claimed.add(cand.key)
                rows.append([b, old_w, cand])
                continue
            b.reasons.append("name reused: the same widget name sits elsewhere on the new blank"
                             + (f" ({moved:.1f} pt away)" if moved is not None else " (another page)"))
        rows.append([b, old_w, None])
    for row in rows:
        b, old_w, cand = row
        if cand is not None or old_w is None:
            continue
        best = None
        for w in new.widgets:
            if not w.name or w.key in claimed or kind_of(w) != kind_of(old_w):
                continue
            if (w.page - new_first) != (old_w.page - old_first):
                continue
            d = _delta(old_w.rect, w.rect)
            if d <= MOVE_LIMIT and (best is None or d < best[0]):
                best = (d, w)
        if best is not None:
            b.field, b.method, b.delta = relative(new_root, best[1].name), "position", round(best[0], 2)
            claimed.add(best[1].key)
            row[2] = best[1]

    # Decide each binding.
    widget_bindings: dict[tuple[str, int], list[str]] = {}
    for b, old_w, cand in rows:
        subject = f"{b.key} ({b.field or b.prior_key})"
        designator = key_line(b.key)
        if cand is None:
            why = "; ".join(b.reasons) or "no widget of the same kind at its place on the new blank"
            hints = sorted(f"{relative(new_root, w.name)}#{w.index}" for w in new.widgets
                           if w.name and designator and (a := new_anchor.get(w.key)) is not None
                           and a.printed_line == designator and (old_w is None or kind_of(w) == kind_of(old_w)))
            b.item_ids.append(add("critical", "binding_lost", subject,
                                  f"the prior binding {b.prior_key} -> {old_w.name if old_w else '?'} has no widget "
                                  f"on the new blank: {why}. Find the line on the new face or drop it",
                                  suggestion=(f"the anchor reads line {designator} beside {', '.join(hints[:4])}"
                                              + (" ..." if len(hints) > 4 else "")) if hints else None))
            continue
        widget_bindings.setdefault(cand.key, []).append(b.key)
        na, oa = new_anchor.get(cand.key), old_anchor.get(old_w.key)
        new_cap, old_cap = norm_caption(na.label if na else None), norm_caption(oa.label if oa else None)
        kind = kind_of(cand)
        if b.key != b.prior_key:
            b.reasons.append(f"year-keyed key rolled {b.prior_key} -> {b.key}")
        if b.method == "position":
            b.reasons.append(f"matched by position only ({b.delta} pt): the prior name {old_w.name} is gone or reused")
        if old_w.maxlen != cand.maxlen:
            b.reasons.append(f"/MaxLen {old_w.maxlen} -> {cand.maxlen}")
            if "maxlen" in b.attrs and cand.maxlen is not None:
                b.attrs["maxlen"] = cand.maxlen
        if old_w.ff != cand.ff:
            b.reasons.append(f"field flags /Ff {old_w.ff} -> {cand.ff} (comb, multiline, read-only ...)")
        if kind in ("checkbox", "radio"):
            b.reasons.append("a checkbox is never accepted unreviewed: its export value and its option carry no "
                             "printed designator the anchor can confirm")
        on_state = b.attrs.get("on_state")
        if on_state and on_state not in cand.states:
            b.reasons.append(f"on_state {on_state} is not a state of the new widget {list(cand.states)}")
        if new_cap and _RESERVED_RE.search(new_cap):
            b.reasons.append("the new caption reads 'Reserved for future use'")
        caps = f"{(oa.label if oa else None)!r} -> {(na.label if na else None)!r}"
        if new_cap is None or old_cap is None:
            side = "both blanks" if new_cap == old_cap else ("the new blank" if new_cap is None else "the prior blank")
            b.reasons.append(f"caption unreadable on {side}, so nothing confirms the meaning held: {caps}")
        elif new_cap != old_cap:
            if _bare(new_cap, designator) == _bare(old_cap, designator):
                b.reasons.append(f"caption differs only in its printed designator: {caps}")
            else:
                b.reasons.append(f"caption changed: {caps}")
        b_line = na.printed_line if na else None
        b_tier = na.confidence if na else A.NONE
        if designator is not None:
            if b_line is not None and b_line != designator:
                b.reasons.append(f"the label anchor reads line {b_line} ({b_tier}), not {designator}")
            elif b_tier != A.TOP:
                b.reasons.append(f"the label anchor is below the top tier ({b_tier})")
            old_line = oa.printed_line if oa else None
            if old_line != designator:
                b.reasons.append(f"on the prior blank the label anchor read line {old_line or '-'} beside this "
                                 f"widget, not {designator}: the prior binding itself is unconfirmed")
        else:
            b.reasons.append("no printed line designator: only carry-forward speaks for this binding")
        b.auto = (designator is not None and not b.reasons and b.method == "name" and kind not in ("checkbox", "radio")
                  and b_line == designator and b_tier == A.TOP)
        if b.auto:
            continue
        reasons = [r for r in b.reasons if not r.startswith("year-keyed")]
        evidence = any(r.startswith(EVIDENCE) for r in reasons)
        if evidence or any(r.startswith(("caption unreadable", "caption differs only")) for r in reasons):
            risk = "critical"
        elif kind in ("checkbox", "radio") or any(r.startswith(("matched by position", "/MaxLen", "field flags",
                                                                 "on the prior blank"))
                                                  for r in reasons):
            risk = "high"
        elif designator is None or any(r.startswith("the label anchor is below") for r in reasons):
            risk = "medium"
        else:
            risk = "low"
        item_kind = "checkbox" if kind in ("checkbox", "radio") else ("line" if designator else "non_line")
        item = add(risk, item_kind, subject, "; ".join(b.reasons),
                   suggestion=f"anchor: line {b_line or '-'} ({b_tier}), label {na.label if na else None!r}")
        item.evidence = risk != "critical" or evidence
        b.item_ids.append(item)

    # New widgets nobody carried.
    for w in new.widgets:
        if not w.name or not is_entry(w) or w.key in widget_bindings:
            continue
        na = new_anchor.get(w.key)
        add("high", "new_widget", f"{relative(new_root, w.name)}#{w.index} (page {w.page})",
            "a widget of the new blank no prior binding reaches: a new line, or a moved one whose binding was lost",
            suggestion=f"anchor: line {na.printed_line if na else '-'} ({na.confidence if na else A.NONE}), "
                       f"label {na.label if na else None!r}")

    # Relations and cross-form rules, with the year-keyed renames applied.
    accepted = {b.key for b, _, _ in rows if b.auto}
    drafted = {b.key for b, _, cand in rows if cand is not None}
    rename = {b.prior_key: b.key for b, _, _ in rows}
    prior_keys = list(rename)
    # A key is a token not glued to a word character on either side, nor to "<word>." before it (another form's
    # line, "sched_oi.L1e"); "1a..1h" still splits at the range operator.
    token_re = (re.compile(r"(?<![\w])(?<!\w\.)(" + "|".join(sorted((re.escape(k) for k in rename), key=len,
                                                                    reverse=True)) + r")(?![\w])")
                if rename else None)

    def carry(rule: str) -> tuple[str, list[str]]:
        named = relation_lines(rule, prior_keys)
        new_rule = token_re.sub(lambda m: rename[m.group(1)], rule) if token_re is not None else rule
        return new_rule, sorted({rename[n] for n in named})

    relations, cross = [], []
    for rule in raw.get("relations") or []:
        new_rule, named = carry(rule)
        open_ = [k for k in named if k not in accepted]
        absent = [k for k in named if k not in drafted]
        entry = {"rule": new_rule, "prior": rule, "named": named, "review": None}
        if absent:
            entry["review"] = add("critical", "relation", new_rule,
                                  f"names a line absent from the draft (its binding was lost): {absent}; "
                                  f"rewrite it against the new face (lines not accepted unreviewed: {open_})")
        elif open_ or not named:
            entry["review"] = add("high" if open_ else "medium", "relation", new_rule,
                                  f"names lines not accepted unreviewed: {open_}" if open_
                                  else "names no line of this pack: check it against the new face")
        relations.append(entry)
    for rule in raw.get("cross_form") or []:
        new_rule, named = carry(rule)
        cross.append({"rule": new_rule, "prior": rule, "named": named,
                      "review": add("medium", "cross_form", new_rule,
                                    "the other form's line is not checked here: confirm it on that form's new face")})

    carried_blocks = {}
    for key, value in raw.items():
        if key in OWN_KEYS:
            continue
        if key in DROPPED_KEYS:
            add("medium", "block", key, "dropped: it pins the PRIOR blank's URL; find the new blank's own (or none)")
            continue
        why = "carried verbatim from the prior pack: re-read it against the new face"
        risk = "low"
        if key == "signature" and isinstance(value, dict) and isinstance(value.get("page"), int) and page_shift:
            value = {**value, "page": value["page"] + page_shift}
            why = (f"carried, page moved by {page_shift:+d} (the first page with a widget moved: a draft cover sheet "
                   "added or dropped); re-read it against the new face")
        elif key in KEY_BLOCKS and isinstance(value, list):
            renamed = [rename.get(v, v) if isinstance(v, str) else v for v in value]
            if renamed != value:
                why = "carried with the year-keyed keys renamed; re-read it against the new face"
            missing = [v for v in renamed if isinstance(v, str) and v not in drafted]
            if missing:
                risk = "high"
                why = (f"names keys the draft does not bind (lost, or never a line of the prior pack): {missing}; "
                       f"load_pack refuses the pack until they are bound or removed. {why}")
            value = renamed
        carried_blocks[key] = value
        add(risk, "block", key, why)
    if source_url is None:
        add("critical", "structure", "source_url", "no --source-url: the draft has no official URL for the new blank")
    is_draft = bool(source_url) and "/pub/irs-dft/" in source_url
    if is_draft and not new.created:
        add("high", "structure", "draft_created",
            "the source_url is an IRS draft but its footer stamp ('Created <date>') was not read: set draft_created")

    items.sort(key=Item.sort_key)
    for n, item in enumerate(items, 1):
        item.id = f"R{n:03d}"
    for b, _, _ in rows:
        b.item_ids = [i.id for i in b.item_ids]
    for entry in relations + cross:
        entry["review"] = entry["review"].id if entry["review"] else None

    by_new: dict[tuple[str, int], list[Binding]] = {}
    for b, _, cand in rows:
        if cand is not None:
            by_new.setdefault(cand.key, []).append(b)
    evidence = []
    for w in new.widgets:
        na = new_anchor.get(w.key)
        evidence.append({
            "widget": relative(new_root, w.name), "index": w.index, "page": w.page, "kind": kind_of(w),
            "rect": [round(v, 2) for v in w.rect], "maxlen": w.maxlen, "states": list(w.states),
            "anchor": {"line": na.printed_line if na else None, "tier": na.confidence if na else A.NONE,
                       "label": na.label if na else None, "score": round(na.score, 3) if na else 0.0,
                       "evidence": sorted(na.evidence) if na else []},
            "bindings": [{"key": b.key, "prior_key": b.prior_key, "carry": b.method, "moved_pt": b.delta,
                          "auto_accepted": b.auto, "reasons": b.reasons, "review": b.item_ids}
                         for b in by_new.get(w.key, [])],
        })
    lost = [{"key": b.key, "prior_key": b.prior_key, "review": b.item_ids} for b, _, c in rows if c is None]

    try:
        prior_id = prior_file.resolve().relative_to((REPO / "formpacks").resolve()).parent.as_posix()
    except ValueError:
        prior_id = prior_file.name
    header = {
        "prior_pack": prior_id, "prior_pack_sha256": sha256(prior_file), "prior_blank_sha256": raw["pdf_sha256"],
        "new_blank_sha256": new.sha256, "new_year": year, "source_url": source_url,
        "acroform_root": new_root, "prior_acroform_root": root, "page_shift": page_shift,
        "source_status": "draft" if is_draft else "final", "draft_created": new.created if is_draft else None,
        "anchor": {k: v for k, v in A.anchor_basis().items() if k in ("table", "sha256", "method", "passed")},
        "generator": "scripts/rollover_draft.py", "generator_sha256": sha256(Path(__file__)),
    }
    summary = {
        "bindings": len(rows), "auto_accepted": sum(b.auto for b, _, _ in rows),
        "review_items": len(items), "by_risk": {r: sum(i.risk == r for i in items) for r in RISKS},
        "new_widgets": sum(i.kind == "new_widget" for i in items), "lost_bindings": len(lost),
        "relations": len(relations), "relations_open": sum(bool(e["review"]) for e in relations),
    }
    fields_out = [{"key": b.key, "prior_key": b.prior_key, "field": b.field, "attrs": b.attrs, "auto": b.auto,
                   "review": b.item_ids} for b, _, _ in rows]
    return {"header": header, "summary": summary, "raw": raw, "year": year, "fields": fields_out,
            "relations": relations, "cross_form": cross, "blocks": carried_blocks,
            "items": [{"id": i.id, "risk": i.risk, "basis": "change" if i.evidence else "unconfirmed", "kind": i.kind,
                       "subject": i.subject, "why": i.why, "suggestion": i.suggestion} for i in items],
            "evidence": evidence, "lost": lost}


# ── output ───────────────────────────────────────────────────────────────────


def _flow(value) -> str:
    """One value as single-line YAML (a bare scalar dumps with a document-end marker, which is dropped)."""
    text = yaml.safe_dump(value, default_flow_style=True, width=10_000, sort_keys=False, allow_unicode=True)
    text = text.strip()
    return text[:-3].rstrip() if text.endswith("\n...") else text


def draft_pack_text(d: dict) -> str:
    raw, h, s = d["raw"], d["header"], d["summary"]
    lines = [
        f"# {DRAFT_MARK} — NOT A FORM PACK. Generated by scripts/rollover_draft.py from {h['prior_pack']} and the new",
        f"# blank (sha256 {h['new_blank_sha256']}). {s['auto_accepted']} of {s['bindings']} bindings were accepted by",
        f"# both methods; {s['review_items']} review items are open (review.md). The `rollover_draft` block below makes",
        "# load_pack refuse this file: a person closes every item, removes every REVIEW and LOST marker, deletes the",
        "# block and only then moves the file into formpacks/ (test_no_rollover_draft_is_under_formpacks checks all",
        "# three). A line marked REVIEW is a proposal, not a finding.",
        "rollover_draft:",
        f"  prior_pack: {_flow(h['prior_pack'])}",
        f"  review_items: {s['review_items']}",
        f"  auto_accepted: {s['auto_accepted']}",
        f"form: {_flow(raw['form'])}",
        f"jurisdiction: {_flow(raw['jurisdiction'])}",
        f"tax_year: {d['year']}",
        f"source_url: {_flow(h['source_url'] or 'UNSET')}",
        f"pdf_sha256: {_flow(h['new_blank_sha256'])}",
        f"source_status: {_flow(h['source_status'])}",
        *([f"draft_created: {_flow(h['draft_created'])}"] if h["draft_created"] else []),
        f"acroform_root: {_flow(h['acroform_root'])}",
        "",
        "fields:",
    ]
    for f in d["fields"]:
        if f["field"] is None:
            lines.append(f"  # LOST {f['key']} (prior {f['prior_key']}): no widget found — REVIEW "
                         f"{', '.join(f['review'])}")
            continue
        entry = {"line": f["key"], "field": f["field"], **f["attrs"]}
        note = "auto: carry-forward + label anchor + same caption" if f["auto"] else f"REVIEW {', '.join(f['review'])}"
        lines.append(f"  - {_flow(entry)}   # {note}")
    for name, rules in (("relations", d["relations"]), ("cross_form", d["cross_form"])):
        if not rules:
            continue
        lines += ["", f"{name}:"]
        for r in rules:
            note = f"   # REVIEW {r['review']}" if r["review"] else "   # carried: every line it names was accepted"
            lines.append(f"  - {_flow(r['rule'])}{note}")
    if d["blocks"]:
        lines += ["", "# Carried verbatim from the prior pack (each is a low-risk review item):"]
        lines.append(yaml.safe_dump(d["blocks"], sort_keys=False, allow_unicode=True, width=120).rstrip())
    return "\n".join(lines) + "\n"


def review_md(d: dict) -> str:
    h, s = d["header"], d["summary"]
    out = [f"# Rollover review: {h['prior_pack']} -> TY{d['year']} (rollover_draft output, not a form pack)", "",
           f"New blank sha256 `{h['new_blank_sha256']}`; prior pack sha256 `{h['prior_pack_sha256'][:16]}`; anchor "
           f"table `{h['anchor'].get('sha256')}` ({h['anchor'].get('method')}).", "",
           f"- bindings: {s['bindings']}, accepted by both methods: {s['auto_accepted']}",
           f"- review items: {s['review_items']} — " + ", ".join(f"{r} {s['by_risk'][r]}" for r in RISKS),
           f"- new widgets: {s['new_widgets']}; lost bindings: {s['lost_bindings']}; relations open: "
           f"{s['relations_open']} of {s['relations']}", "",
           "Nothing here is accepted for filing. Work the list top-down; each item names what each method saw. "
           "Basis `change`: evidence the binding changed; `unconfirmed`: critical only because nothing confirms it "
           "held (sorted after the evidence within critical).", "",
           "| id | risk | basis | kind | subject | why | anchor suggestion |", "|---|---|---|---|---|---|---|"]
    for i in d["items"]:
        cells = [i["id"], i["risk"], i["basis"], i["kind"], i["subject"], i["why"], i["suggestion"] or ""]
        out.append("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in cells) + " |")
    return "\n".join(out) + "\n"


def compare_truth(d: dict, truth_file: Path) -> dict:
    """Backtest: the hand-made new-year pack against the draft.

    A draft binding is right when the truth binds the same key to the same widget (relative to each pack's own
    root) with the same on_state (a checkbox's export value is part of what it means). Independent of the draft's
    own decisions: it reads only the truth pack and the draft's fields.
    """
    truth = yaml.safe_load(truth_file.read_text(encoding="utf-8"))
    by_field: dict[str, set[tuple[str, str | None]]] = {}
    for e in truth.get("fields", []):
        by_field.setdefault(relative(truth["acroform_root"], e["field"]), set()).add((e["line"], e.get("on_state")))

    def right(f: dict) -> bool:
        return (f["key"], f["attrs"].get("on_state")) in by_field.get(f["field"], set())

    auto = [f for f in d["fields"] if f["auto"]]
    wrong = [{"key": f["key"], "field": f["field"], "truth": sorted(k for k, _ in by_field.get(f["field"], set()))}
             for f in auto if not right(f)]
    proposed = [f for f in d["fields"] if not f["auto"] and f["field"]]
    proposed_wrong = [f for f in proposed if not right(f)]
    drafted = {f["key"] for f in d["fields"]}
    truth_keys = sorted({e["line"] for e in truth.get("fields", [])})
    return {"truth": truth_file.parent.name, "auto_accepted": len(auto), "auto_accepted_wrong": wrong,
            "proposed": len(proposed), "proposed_right": len(proposed) - len(proposed_wrong),
            "proposed_wrong": len(proposed_wrong),
            "proposed_wrong_all_in_review": all(f["review"] for f in proposed_wrong),
            "root_same": truth["acroform_root"] == d["header"]["acroform_root"],
            "truth_keys_not_drafted": [k for k in truth_keys if k not in drafted],
            "reviewed_keys": sorted({f["key"] for f in proposed} | {x["key"] for x in d["lost"]})}


def check_draft_text(text: str, d: dict) -> None:
    """The draft must read back as the YAML it means to be, and ``load_pack``'s schema must refuse it."""
    from pydantic import ValidationError  # noqa: PLC0415
    from taxfill_core.schemas.formpack import FormPack  # noqa: PLC0415

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RolloverError(f"internal: the draft is not valid YAML ({exc})") from exc
    want = [{"line": f["key"], "field": f["field"], **f["attrs"]} for f in d["fields"] if f["field"] is not None]
    h = d["header"]
    head = {"form": d["raw"]["form"], "jurisdiction": d["raw"]["jurisdiction"], "tax_year": d["year"],
            "source_url": h["source_url"] or "UNSET", "pdf_sha256": h["new_blank_sha256"],
            "acroform_root": h["acroform_root"], "source_status": h["source_status"],
            "draft_created": h["draft_created"]}
    if (not isinstance(data, dict) or not isinstance(data.get("rollover_draft"), dict)
            or data["rollover_draft"].get("prior_pack") != h["prior_pack"]
            or {k: data.get(k) for k in head} != head or (data.get("fields") or []) != want):
        raise RolloverError("internal: the draft does not read back as written")
    try:
        FormPack.model_validate(data)
    except ValidationError as exc:
        if "rollover_draft" not in str(exc):
            raise RolloverError("internal: the schema refuses the draft, but not for its rollover_draft block") from exc
    else:
        raise RolloverError("internal: the schema accepts the draft; it must refuse it")


def write(d: dict, out: Path, truth: dict | None = None) -> list[Path]:
    out = check_out_dir(out)
    draft = draft_pack_text(d)
    check_draft_text(draft, d)
    out.mkdir(parents=True, exist_ok=True)   # check_out_dir: new or empty; each file below is created exclusively
    files = {
        "draft_pack.yaml": draft,
        "review.md": review_md(d),
        "review.json": json.dumps({"header": d["header"], "summary": d["summary"], "items": d["items"]},
                                  indent=1, sort_keys=True, ensure_ascii=False) + "\n",
        "evidence.json": json.dumps({"header": d["header"], "widgets": d["evidence"], "lost": d["lost"],
                                     "relations": d["relations"], "cross_form": d["cross_form"]},
                                    indent=1, sort_keys=True, ensure_ascii=False) + "\n",
    }
    if truth is not None:
        files["truth.json"] = json.dumps(truth, indent=1, sort_keys=True) + "\n"
    paths = []
    for name, text in files.items():
        path = out / name
        try:
            with path.open("x", encoding="utf-8") as fh:   # never overwrite a file that appeared since the check
                fh.write(text)
        except FileExistsError as exc:
            raise RolloverError(f"{path} appeared while the draft was being made: a rollover never overwrites") from exc
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--prior", required=True, help="prior pack id, e.g. federal/2025/f8995")
    p.add_argument("--prior-blank", type=Path, help="the prior pack's pinned blank (default: the blank cache)")
    p.add_argument("--new-blank", type=Path, help="the new year's blank PDF (local file; nothing is downloaded)")
    p.add_argument("--truth", help="backtest: a hand-made new-year pack id; its pinned blank is the new blank")
    p.add_argument("--new-year", type=int)
    p.add_argument("--source-url", help="the new blank's official URL, recorded in the draft")
    p.add_argument("--out", type=Path, required=True,
                   help="an empty or new directory outside formpacks/, knowledge/ and packages/")
    args = p.parse_args(argv)
    try:
        out = check_out_dir(args.out)
        prior_file = pack_path(args.prior)
        prior_pdf = args.prior_blank or cached_blank(prior_file)
        truth_file = pack_path(args.truth) if args.truth else None
        new_pdf = args.new_blank or (cached_blank(truth_file) if truth_file else None)
        if new_pdf is None:
            raise RolloverError("pass --new-blank (or --truth for a backtest)")
        source_url = args.source_url or (load_pack(truth_file).source_url if truth_file else None)
        d = derive(prior_file, Path(prior_pdf), Path(new_pdf), new_year=args.new_year, source_url=source_url)
        truth = compare_truth(d, truth_file) if truth_file else None
        paths = write(d, out, truth)
    except RolloverError as exc:
        print(f"rollover_draft: {exc}", file=sys.stderr)
        return 2
    s = d["summary"]
    risks = ", ".join(f"{r} {s['by_risk'][r]}" for r in RISKS)
    print(f"{args.prior} -> TY{d['year']}: {s['auto_accepted']}/{s['bindings']} accepted by both methods, "
          f"{s['review_items']} review items ({risks})")
    if truth is not None:
        print(f"backtest vs {truth['truth']}: {len(truth['auto_accepted_wrong'])} wrong auto-accepts, "
              f"{truth['proposed_wrong']} wrong proposals (all in review: {truth['proposed_wrong_all_in_review']})")
    for path in paths:
        print(f"  wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
