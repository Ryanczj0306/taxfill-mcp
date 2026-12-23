"""Repo-wide P-007 invariant: which packs may bind an AcroForm ReadOnly widget.

Pitfall P-007 started as one pack's bug (Schedule D mapped the two shaded
no-adjustment (g) cells) and the fix shipped two sched_d-shaped tests. This
file is the generic version: it sweeps **every** discovered pack — federal
AND state, 172 of them (111 federal + 61 state) — reads each pack's own blank,
and asserts that a mapped field binds a ReadOnly widget (/Ff bit 1) only where
an explicit, per-entry-justified table says it may.

Why a flag scan is not enough, and why the tables carry prose. "ReadOnly"
means four different things on real tax PDFs, and only the printed row text
tells them apart (P-007's DISCRIMINATOR):

1. **The widget already HOLDS the form's own printed constant.** Schedule SE
   lines 7 and 14 ship the wage base and the optional-method cap ($176,100 /
   $7,240 for 2025) inside the widget; Form 1040-ES's four voucher rows ship
   the printed due dates. Mapping one would let the filler OVERWRITE an
   IRS-printed figure. Never mapped, never allowlisted.
2. **The printed text makes a correct entry impossible.** Schedule D rows
   1a/8a print "...leave this line blank and go to line 1b" right where
   column (g) sits; Schedule E's four "Totals" rows are read by a following
   line that names only the *other* columns; Schedule NEC's loss cells print
   "Losses aren't allowed". No value can be right, so the LINE KEY must not
   exist — fill_form has to raise instead of writing a locked grey box.
   Pinned by ``RESERVED_LINES_UNMAPPED`` here and, for sched_d/sched_e, by
   the form-specific tests in test_formpacks_federal.py.
3. **A printed, numbered line that merely reads "Reserved for future use".**
   Both treatments are defensible and the repo ships BOTH, which is why the
   tables below are two-sided. Keeping the key addressable is what makes the
   revision where the line goes live a widget swap instead of an API change
   (f1040 line 30 became "Refundable adoption credit" in 2025; f1040-X line
   4a became the QBI deduction in Rev. 12-2025 — and the IRS CLEARED the
   ReadOnly bit on the very same widgets both times). What is never
   defensible is the flag-only rationale "the widget is ReadOnly, so it is
   intentionally unfillable": that is the premise P-007 overturned, and
   several pack headers still state it.
4. **A state DOR field whose value the form's own JavaScript owns.** The
   majority of this repo's ReadOnly bindings by far. taxfill never executes
   that JavaScript, so a running total, a page-2/3/4 name+SSN mirror or a
   carried subtotal that the pack does NOT map ships BLANK on the filed
   return. Those bindings are correct and there are 1,390 of them across 11
   packs (re-summed 2026-09-23; 68 of the 1,390 are DOR captions the AL-40
   and MO-1040 rows still count as named debt), so they are pinned by COUNT
   per pack (``STATE_COMPUTED_READONLY``) rather than per widget — a list
   of 1,390 names would be a rubber stamp, while the count still fails the
   moment a port grows it. What class 4 never covers is a DOR banner or
   caption whose text the blank already holds: that is class 1, never mapped.
   Note that not every row is a *computed* field, and the mechanism is not
   always JavaScript:

   - the OH rows include ReadOnly bits Ohio set on boxes its own printed face
     tells the filer to complete, plus a THIRD sub-shape worth naming — a
     ReadOnly bit that is a JS-GATED UI DEFAULT rather than a computed value
     or an authoring slip. IT 1040 lines 17/19 are filer-entry cells the
     form's own script UNLOCKS on ``CHK_AMD == "Yes"`` while simultaneously
     LOCKING lines 25/26a-g, matching the printed "Amended return only" vs
     "Original return only" captions. The discriminator: look for
     ``getField("<name>").readonly = false`` in the document JavaScript, and
     compare the widget's ``/AA`` against an UNFLAGGED neighbour on an
     adjacent printed line (L17/L19 are identical to L18/L20).
   - the RI rows are not JavaScript at all. RI-1040 is an XFA form whose
     identity mirrors propagate by declarative ``<bind match="global"/>`` with
     ZERO ``<script>`` elements; the per-page ``access="protected"`` attribute
     is what LiveCycle emits as the ReadOnly bit. The renderer's pdfium build
     has no XFA support, so no XFA form's bindings will ever propagate in this
     pipeline — a durable reason, not a per-form one.

   What never settles the question is the flag, or a JavaScript *count*:
   ``pdfinfo``'s "JavaScript: yes" is satisfied by ``AFNumber_Format`` /
   ``AFSpecial_Keystroke`` FORMATTING scripts and says nothing about whether a
   form computes. Only an ``/AA /C`` action or membership in a DISCRIMINATING
   AcroForm ``/CO`` does — and see the OH 2024 row for why ``/CO`` membership
   often discriminates nothing at all.

Layers, following the house pattern (test_formpacks_federal.py):

- **offline** (always run): the tables are pinned against the packs
  themselves — every keep row really is mapped to the widget it names, every
  unmapped row really is absent and fill_form really refuses it, the two
  tables agree about which years keep and which exclude a line, and the flag
  reader is proven on a synthetic PDF.
- **@pytest.mark.network**: the blanks. Reads the pack's own blank from the
  shared cache (fetch_blank returns the cached copy without touching the
  network), asserts the mapped-∩-ReadOnly set equals the table exactly, and
  re-reads the PRINTED ROW TEXT of every keep row so the allowlist stays an
  adjudication rather than a rubber stamp: when the IRS un-reserves the line,
  the row is forced out.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import pytest

from pdf_fixtures import make_acroform_pdf
from taxfill_core.fetch import OfflineFetchError, fetch_pack_blank
from taxfill_core.filler import fill_form
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import pdf_field_dicts

from test_formpacks_federal import _read_only_widget_names

REPO_ROOT = Path(__file__).resolve().parents[3]
FORMPACKS = REPO_ROOT / "formpacks"
ALL_PACK_PATHS = sorted(FORMPACKS.glob("**/pack.yaml"))
FEDERAL_PACK_PATHS = [path for path in ALL_PACK_PATHS if path.parts[-4] == "federal"]
STATE_PACK_PATHS = [path for path in ALL_PACK_PATHS if "states" in path.parts]

RESERVED_TEXT = "Reserved for future use"


def _key(pack_path: Path) -> str:
    """Pack identity used by every table here: path relative to formpacks/.

    Same key shape as tests/fixtures/filer_address_lines.json, e.g.
    "federal/2025/sched_a/pack.yaml", "states/wi/2023/wi_form1/pack.yaml".
    """
    return str(pack_path.relative_to(FORMPACKS))


def _pack_id(pack_path: Path) -> str:
    return _key(pack_path).removesuffix("/pack.yaml").replace("/", "-")


# ---------------------------------------------------------------------------
# Table 1 — reserved printed lines that are deliberately KEPT MAPPED
# ---------------------------------------------------------------------------


class ReservedKeep(NamedTuple):
    """One mapped field that legitimately binds a ReadOnly widget."""

    pack: str  # path relative to formpacks/
    line: str  # the pack's line id
    widget: str  # the pack's `field:` value (acroform_root NOT prefixed)
    why: str  # per-entry justification — read this before adding a row


# Every one of these prints "Reserved for future use" on a NUMBERED or
# LETTERED line of the form's own ladder, carries /Ff = 8388609
# (DoNotScroll|ReadOnly), and is mapped with a leave-blank comment in its
# pack. Verified against each pack's sha-pinned blank on 2026-08-20 by the
# repo-wide sweep this file automates: those 13 bindings are the COMPLETE
# federal set — no other federal pack maps a ReadOnly widget.
#
# Adding a row is an adjudication, not a formality: read the row's printed
# text off the blank, confirm no printed instruction makes the cell
# necessarily blank (that is case 2 in the module docstring — exclude
# instead), and write down what the line becomes when it goes live.
RESERVED_LINE_KEEPS: tuple[ReservedKeep, ...] = (
    # Schedule 1 line 22 — reserved in every shipped year. The printed line-26
    # sum ("Add lines 11 through 23, and 25") ENUMERATES 22, so the key must
    # stay addressable for the relation to evaluate it blank-as-zero.
    ReservedKeep("federal/2022/sched_1/pack.yaml", "22", "Page2[0].f2_14[0]", "named by the printed line-26 sum"),
    ReservedKeep("federal/2023/sched_1/pack.yaml", "22", "Page2[0].f2_14[0]", "named by the printed line-26 sum"),
    ReservedKeep("federal/2024/sched_1/pack.yaml", "22", "Page2[0].f2_14[0]", "named by the printed line-26 sum"),
    ReservedKeep("federal/2025/sched_1/pack.yaml", "22", "Page2[0].f2_14[0]", "named by the printed line-26 sum"),
    ReservedKeep("federal/2026/sched_1/pack.yaml", "22", "Page2[0].f2_14[0]", "named by the printed line-26 sum (2026 draft)"),
    # Form 1040 line 30 — the load-bearing proof of the keep rationale: the
    # 2025 revision un-reserved this exact line ("Refundable adoption credit
    # from Form 8839, line 13"), cleared the ReadOnly bit, and named it in
    # "32 == 27a + 28 + 29 + 30 + 31". Keeping the key made that a widget
    # swap instead of a namespace change.
    ReservedKeep("federal/2023/f1040/pack.yaml", "30", "Page2[0].f2_19[0]", "went live in the 2025 revision"),
    ReservedKeep("federal/2024/f1040/pack.yaml", "30", "Page2[0].f2_19[0]", "went live in the 2025 revision"),
    # Form 1040-NR 2025 — four reserved rows of the printed income/payments
    # ladders. Line 6 has been reserved since at least 2022 (the NR has no
    # social-security line; SSA benefits are Schedule NEC income) and 27 is
    # the EIC line a nonresident can never claim, but both are printed and
    # numbered, and their neighbour line 30 went live in this same revision.
    ReservedKeep("federal/2025/f1040nr/pack.yaml", "1i", "Page1[0].f1_51[0]", "printed row of the 1a-1z wage ladder"),
    ReservedKeep("federal/2025/f1040nr/pack.yaml", "1j", "Page1[0].f1_52[0]", "printed row of the 1a-1z wage ladder"),
    ReservedKeep("federal/2025/f1040nr/pack.yaml", "6", "Page1[0].f1_65[0]", "printed row of the income ladder"),
    ReservedKeep("federal/2025/f1040nr/pack.yaml", "27", "Page2[0].f2_29[0]", "printed row of the payments ladder"),
    # The 2026 draft (Phase J JT5c) prints the same four "Reserved for future use" rows with /Ff 8388609;
    # line 27's widget moved to f2_32 with the new page-2 lines above it.
    ReservedKeep("federal/2026/f1040nr/pack.yaml", "1i", "Page1[0].f1_51[0]", "printed row of the 1a-1z wage ladder (2026 draft)"),
    ReservedKeep("federal/2026/f1040nr/pack.yaml", "1j", "Page1[0].f1_52[0]", "printed row of the 1a-1z wage ladder (2026 draft)"),
    ReservedKeep("federal/2026/f1040nr/pack.yaml", "6", "Page1[0].f1_65[0]", "printed row of the income ladder (2026 draft)"),
    ReservedKeep("federal/2026/f1040nr/pack.yaml", "27", "Page2[0].f2_32[0]", "printed row of the payments ladder (2026 draft)"),
    # Schedule 2 2025 line 10 — ENUMERATED by the printed line-21 sum
    # ("Add lines 4, 7 through 16, 18, and 19"), same shape as sched_1 22.
    ReservedKeep("federal/2025/sched_2/pack.yaml", "10", "Page1[0].f1_21[0]", "named by the printed line-21 sum"),
    # Schedule 8812 2025 line 15 — printed, numbered, reserved. Note the
    # 2023/2024 packs have a line "15" too, but it is an ordinary checkbox on a
    # different face; there is no cross-year split here.
    ReservedKeep(
        "federal/2025/sched_8812/pack.yaml",
        "15",
        "Page2[0].f2_1[0]",
        "printed numbered line of Part II-A, reserved in this revision only",
    ),
    # The 2026 draft (Phase J JT5b) keeps the same face: "15 Reserved for future use . . . 15", the same
    # widget, /Ff 8388609.
    ReservedKeep(
        "federal/2026/sched_8812/pack.yaml",
        "15",
        "Page2[0].f2_1[0]",
        "printed numbered line of Part II-A, still reserved on the 2026 draft",
    ),
    # Schedule A 2025 line 8d — printed LETTERED line of the line-8
    # mortgage-interest ladder. Note the 2023/2024 packs EXCLUDE the same
    # line: that split is recorded in RESERVED_LINES_UNMAPPED below.
    ReservedKeep("federal/2025/sched_a/pack.yaml", "8d", "Page1[0].f1_19[0]", "printed lettered line of the line-8 ladder"),
)


# ---------------------------------------------------------------------------
# Table 2 — ReadOnly widgets whose LINE KEY must not exist at all
# ---------------------------------------------------------------------------


class ReservedUnmapped(NamedTuple):
    """One line id that must stay out of a pack's map, and why."""

    pack: str  # path relative to formpacks/
    lines: tuple[str, ...]  # line ids (all columns/suffixes) that must be absent
    survivors: tuple[str, ...]  # neighbouring lines that must SURVIVE (over-reach guard)
    contested_with: str | None  # form_key whose OTHER year keeps this line, or None
    why: str


# The exclusions this pitfall's adjudication shipped or confirmed, plus the
# pre-existing ones that share the same printed facts. `contested_with` is the
# open debt: a non-None value means another year of the SAME form keeps the
# line mapped, so the repo currently answers one printed face two ways.
#
# sched_d (1a.g/8a.g) and sched_e (its nine "Totals" cells) are the same class
# but already have dedicated tests in test_formpacks_federal.py — they are
# deliberately not duplicated here.
RESERVED_LINES_UNMAPPED: tuple[ReservedUnmapped, ...] = (
    # Form 1040-X line 4a: NO row (JK27, 2026-10-16). The 2023 and 2024 packs
    # excluded it from 2026-08-20 while they pinned Rev. 2-2024 (sha256
    # a4bed38a...), whose 4a printed "Reserved for future use" on ReadOnly
    # widgets that nothing named. JK27 re-pointed both to Rev. 12-2025 — the
    # Instructions for Form 1040-X (Rev. December 2025), p.2: "These
    # instructions can be used with the December 2025 and later revisions of
    # Form 1040-X" — where the 2025 pack already maps 4a: that revision
    # RELABELLED the line "Qualified business income deduction", CLEARED the
    # ReadOnly bit on the same three widgets and names 4a in the line-5
    # formula. So all three years map 4a now (test_formpacks_federal.py's
    # JK27 tests pin it). (P-007 once claimed "the 2025 f1040x already
    # excludes 4a" — it never did; test_reserved_line_tables_agree below is
    # what makes that claim uncheckable-in-prose impossible.)
    # Form 1040-X lines 9/24/26/28/29, all three columns each, in ALL years
    # (the 15 ReadOnly widgets of Rev. 12-2025, the blank the 2023, 2024 and
    # 2025 packs all pin since JK27). Each prints "Reserved for future use"
    # and none is named by a printed sum.
    *(
        ReservedUnmapped(
            f"federal/{year}/f1040x/pack.yaml",
            tuple(
                f"{line}{suffix}"
                for line in ("9", "24", "26", "28", "29")
                for suffix in ("", ".original", ".net_change")
            ),
            ("5", "10", "11"),
            None,
            "five printed 'Reserved for future use' lines, no printed sum names any of them",
        )
        for year in (2023, 2024, 2025)
    ),
    # Form 1040-X Rev. 12-2026 (the draft, Phase J JT5f, pinned by the 2026 pack): line 9 alone is still
    # "Reserved for future use" (its A/B/C cells f1_63-f1_65, ReadOnly); Part I renumbered to 24/25, so the
    # 2025 reserved 24/26/28/29 no longer print. Line 11a "Add lines 8 and 10" skips 9.
    ReservedUnmapped(
        "federal/2026/f1040x/pack.yaml",
        ("9", "9.original", "9.net_change"),
        ("8", "8.original", "10", "10.net_change", "11a"),
        None,
        "line 9 prints 'Reserved for future use'; 11a adds lines 8 and 10",
    ),
    # Schedule 3 line 6e, every shipped year. Printed "Reserved for future
    # use"; the printed line-7 instruction is the RANGE "Add lines 6a through
    # 6z", which already tolerates gaps, and the pack's "7 == sum(6a..6z)"
    # evaluates unmapped letters blank-as-zero. CONTESTED: sched_a 2025 keeps
    # its own reserved LETTERED line (8d) under the opposite rule, and this
    # pack's stated rationale ("its amount box is ReadOnly ... so it is
    # intentionally unfillable") is the flag-only premise P-007 overturned.
    *(
        ReservedUnmapped(
            f"federal/{year}/sched_3/pack.yaml",
            ("6e",),
            ("6d", "6f", "7"),
            None,
            "range sum 'Add lines 6a through 6z' tolerates the gap; rationale in the pack "
            "header is still the overturned flag-only one and needs rewording",
        )
        for year in (2023, 2024, 2025)
    ),
    # Schedule 3 2026 (the draft, Phase J JT3c): 6e as in every year, plus 5b, which
    # the 2026 draft reserves ("5b Reserved for future use"; 2025's energy efficient home
    # improvement credit) and drops from the printed line-8 sum ("Add lines 1 through
    # 4, 5a, and 7"). Neither is named by a printed sum, so neither key exists.
    # Form 8962 2026 (the draft, Phase J JT5e): lines 28 and 29 print "Reserved for future use" on ReadOnly
    # widgets (f1_94 / f1_95) — OBBBA §71305 removed the repayment limitation, and line 27 carries to
    # Schedule 2 line 1a itself. No printed sum names either line, and the 2025 keys meant something else
    # (28 the Table 5 cap, 29 the repayment), so the keys do not exist and a stale caller gets an error.
    ReservedUnmapped(
        "federal/2026/f8962/pack.yaml",
        ("28", "29"),
        ("26", "27"),
        None,
        "28/29 print 'Reserved for future use'; line 27 carries to Schedule 2 line 1a directly",
    ),
    # Schedule E 2026 (the draft, Phase J JT5d): the new "13 Interest (see instructions)" header row's three
    # shaded ReadOnly cells (f1_58-f1_60) — its amounts go on 13a (vehicle loan) / 13b (other).
    ReservedUnmapped(
        "federal/2026/sched_e/pack.yaml",
        ("13.a", "13.b", "13.c"),
        ("12.a", "13a.a", "13b.a", "13b.c", "14.a"),
        None,
        "the line-13 header row is shaded; 13a/13b take the amounts",
    ),
    # Schedule A 2026 (the draft re-created "Created 12/9/26", Phase K drift re-map 2026-12-21): line 13 now prints
    # "13 Reserved" (the 5/12/26 draft: "Enter the amount from line 6 of the Charitable Contribution Limitation
    # Worksheet") and its box f2_03 became ReadOnly (/Ff 8388609, tooltip "13. Reserved."). Line 15 is no longer
    # "Add lines 13 and 14" but "Enter the amount from line 7 of the Charitable Contribution Limitation Worksheet",
    # and line 18 adds the far-right column only, so no printed line names 13; the old key meant something else, so
    # it does not exist and a stale caller gets an error (the f8962 2026 shape).
    ReservedUnmapped(
        "federal/2026/sched_a/pack.yaml",
        ("13",),
        ("11", "12", "14", "15", "16"),
        None,
        "13 prints 'Reserved' on the 12/9/26 draft; line 15 is the worksheet's line 7 and names no line",
    ),
    ReservedUnmapped(
        "federal/2026/sched_3/pack.yaml",
        ("5b", "6e"),
        ("5a", "6a", "6d", "6f", "7", "8"),
        None,
        "5b and 6e print 'Reserved for future use'; line 8 no longer lists 5b and the line-7 "
        "range 'Add lines 6a through 6z' tolerates the 6e gap",
    ),
    # Schedule 2 2023 line 19 — reserved and excluded. contested_with stays
    # None because that field means strictly "another year keeps THIS line",
    # and 2023 line 19 is not 2025 line 10. The inconsistency is real all the
    # same and is the wider debt recorded in P-007: the SAME form answers the
    # same printed sentence one way in 2023 (exclude line 19) and the other in
    # 2025 (keep line 10).
    ReservedUnmapped(
        "federal/2023/sched_2/pack.yaml",
        ("19",),
        ("18", "20", "21"),
        None,
        "reserved printed line excluded here, while sched_2 2025 keeps its own reserved "
        "line 10 mapped — same form, same printed sentence, opposite treatment",
    ),
    # Schedule C 2022 line 27b — reserved and excluded.
    ReservedUnmapped(
        "federal/2022/sched_c/pack.yaml",
        ("27b",),
        ("27a", "28"),
        None,
        "reserved printed line, no other shipped sched_c year keeps it",
    ),
    # Form 1040-NR 2022/2023/2024 — the SAME printed reserved rows the 2025
    # pack keeps mapped, excluded here under headings that additionally call
    # these ReadOnly widgets "fillable". By the discriminator the earlier
    # years are the deviants. Reproduced: fill_form(f1040nr 2023, {"1i": 111})
    # raises "unknown line key" while the 2025 pack writes f1_51[0].
    ReservedUnmapped(
        "federal/2022/f1040nr/pack.yaml",
        ("1i", "6", "27"),
        ("1h", "1z", "5b", "8", "9"),
        "f1040nr",
        "f1040nr 2025 keeps the same printed reserved rows mapped — cross-year split",
    ),
    *(
        ReservedUnmapped(
            f"federal/{year}/f1040nr/pack.yaml",
            ("1i", "1j", "6", "27"),
            ("1h", "1z", "5b", "8", "9"),
            "f1040nr",
            "f1040nr 2025 keeps the same printed reserved rows mapped — cross-year split",
        )
        for year in (2023, 2024)
    ),
    # Schedule A 2023/2024 line 8d — excluded on the explicitly flag-only
    # rationale "the PDF field is read-only (/Ff bit 1 set) and the printed
    # line takes no entry", which is exactly the premise P-007 overturned,
    # while the 2025 pack keeps the identical printed line.
    *(
        ReservedUnmapped(
            f"federal/{year}/sched_a/pack.yaml",
            ("8d",),
            ("8a", "8b", "8c", "8e"),
            "sched_a",
            "sched_a 2025 keeps the identical printed reserved line — cross-year split, and "
            "the stated rationale here is the overturned flag-only one",
        )
        for year in (2023, 2024)
    ),
)


# ---------------------------------------------------------------------------
# Table 3 — state packs: DOR-computed / JS-mirrored ReadOnly fields
# ---------------------------------------------------------------------------


class StateComputed(NamedTuple):
    """Pinned count of mapped ReadOnly widgets in one state pack."""

    pack: str
    count: int  # mapped pack FIELDS whose widget carries /Ff bit 1
    why: str


# State DOR PDFs set ReadOnly on fields whose value the FORM owns rather than
# the filer: running totals, carried subtotals, header mirrors of the filer's
# name and SSN repeated on later pages, and cells the form only unlocks on some
# other answer. taxfill NEVER runs that propagation — no embedded JavaScript,
# and no XFA binding engine either — so the engine computes the numbers itself
# (calc.py) and writes them, and a pack that omitted these would file a return
# with blank totals or a blank page header. Mapping them is correct; what needs
# a gate is DRIFT, hence a pinned count per pack.
#
# Counts are mapped pack FIELDS, measured 2026-08-20 against each pack's
# sha-pinned cached blank, and re-measured 2026-08-21 for the ten-pack state
# tranche (ar 2024/2025, nc/nj/oh/ri/ut/va 2024, or/pa 2025). Two of those ten
# intersect — oh/2024 (6) and ri/2024 (6) — and the other eight measure an
# EMPTY intersection against their own blanks and therefore take no row; nc,
# nj, ut, va, or and pa were each confirmed at zero rather than assumed. The
# same 2026-08-21 sweep also moved two existing rows: oh/2023 2 -> 5 and
# oh/2024 3 -> 6, as the blocking P-007 class-4 fixes landed. The 2026-09-23
# re-measure moved three rows DOWN — al40 580 -> 568, mo1040 2023 262 -> 256,
# 2024 260 -> 254 — when the DOR banners, captions and one checkbox frame those
# counts had silently absorbed were unmapped (each row says which). Both readers
# agree on every figure below: walking page /Annots and walking the AcroForm
# /Fields tree to its terminals give identical mapped-∩-ReadOnly sets, in both
# cases resolving /Ff up the /Parent chain.
#
# Two OTHER ways of counting the same thing give different numbers, so state the
# metric or the next audit will "fix" a non-bug: distinct WIDGET names run lower
# where several option lines share one /Btn (GA: 193 fields, 191 widgets), and
# raw ANNOTATION counts run higher where a read-only header widget repeats
# across pages under one /T (WV pages 2, 8, 17, 18; and OH's TP_SSN1, which is
# ONE field with 12 widget kids).
#
# Every other state pack is absent from this table and therefore pinned at
# ZERO — states/ms/2023/f80105 included (measured 2026-09-23 from its cached,
# sha-pinned blank).
STATE_COMPUTED_READONLY: tuple[StateComputed, ...] = (
    StateComputed(
        "states/al/2023/al40/pack.yaml",
        555,
        "566 -> 555 on 2026-10-02 (P-031 pass): the UltraForms barcode helpers UF_InfoA-K "
        "(script-written stream length / viewer version, no printed box, never printed) are unmapped, "
        "as the TY2025 port did. "
        "the pack's own header states it: 'AL marks many running totals ReadOnly, but they "
        "remain mapped so a filer can carry the computed value'. The dominant flag value is "
        "/Ff 12582913 (DoNotScroll|DoNotSpellCheck|ReadOnly). 580 -> 568 on 2026-09-23: the "
        "old count silently included TWELVE ReadOnly DOR banners that are not lines at all — "
        "the multiline instruction panels Instructions, Instructions1-5 and Instructions7-11 "
        "(no /TU; 652-753 characters opening '-This form has been enhanced to complete all "
        "calculations...' baked into the blank; the blank has no Instructions6) and the "
        "white NonDriver checkbox caption. Mapped, the baked-in text FAILed verify's P-001 "
        "scan on every real one-line fill; they are unmapped now (class 1: the widget already "
        "holds the form's own text). 568 -> 566 on 2026-09-28 (Phase J JEa, the CONVENTIONS "
        "banner rule): the two same-shape white captions txtMultiScheduleD/E ('Check here if "
        "you have more than one Schedule D/E', baked into the blank) are unmapped too",
    ),
    StateComputed(
        "states/al/2024/al40/pack.yaml",
        583,
        "the 2023 row re-measured field by field on the 2024 blank (Phase J JS5): 566 - 11 - 1 - 1 + 30 (566 is the "
        "2023 row as this port found it; once the 2023 pack's own P-031 pass unmapped the barcode helpers it reads "
        "555 - 1 - 1 + 30). MINUS 11: the UltraForms barcode helpers UF_InfoA-UF_InfoK are unmapped here (the blank's "
        "UF_SetStream() writes the barcode stream length / viewer version into them; no /TU, no Print flag, no printed "
        "box: P-007 class 2, not a line). MINUS 1: SCHOCLINE9PR, a ReadOnly 2023 line the 2024 blank no longer has. "
        "MINUS 1: SCHOCPRTYLINE1 lost the bit (Part Y is now the filer-entry Volunteer First Responder Mileage credit). "
        "PLUS 30 new form-computed fields: Schedule OC Part R row R7e columns 3-5 and the R7f sum (4), Part X line X6, "
        "its X7a-X7e columns 3-5 and the X7f sum (17), Part AA line AA1 (the Capital Credit the form copies from "
        "Schedule KRCC-I) (1) and Section C rows C26 / C27 columns 3-6 (8). Each sits on a printed box the form's script "
        "computes. The DOR banners and captions stay unmapped as in 2023",
    ),
    StateComputed(
        "states/al/2025/al40/pack.yaml",
        625,
        "the 2023 row re-measured field by field on the 2025 blank (Phase J JS5): 566 - 11 - 7 - 1 + 78. MINUS 11: "
        "the UltraForms barcode helpers UF_InfoA-UF_InfoK the 2023 pack maps are unmapped here, with the new UF_InfoL "
        "(the blank's UF_SetStream() writes the barcode stream length / viewer version into them; no /TU, no Print "
        "flag, no printed box: P-007 class 2, not a line). MINUS 7: "
        "ReadOnly widgets of 2023 lines the 2025 blank no longer has (SCHOCLINE3PT, SCHOCLINE3PX-5PX, SCHOCLINE9PR, "
        "SCHOCPG5SECC2C24 / 7C24); MINUS 1: SCHOCPRTYLINE1 lost the bit (Part Y is now the filer-entry Preceptor "
        "credit). PLUS 78 new form-computed fields: Schedule A 11c (VEHICLEVIN, which the script fills from VLIW8); "
        "Schedule OC Part R row R7e columns 3-5 and the R7f sum, Part W lines W3-W6, its W7a-W7e columns 3-5 and the "
        "W7f sum, the Z3 / AA3 / AB3 / AC3 credit-allowable lines, Section C row C23 columns 2 / 7 and rows C26-C30, "
        "Section F F5 / F6; the second Schedule RS's name / SSN mirrors, line 8-11 totals, Part IV 1-2 and Part V 1 "
        "(15); the Vehicle Loan Interest Spreadsheet line 21 total; and all eight Qualified "
        "Vehicle Loan Interest Worksheet lines. Each sits on a printed white box the form's script computes. The DOR "
        "banners and captions (Instructions, Instructions1-5 / 7-12, NonDriver, txtMultiScheduleD/E and the new "
        "VEHICLE 'check the box' caption) stay unmapped",
    ),
    StateComputed(
        "states/al/2023/al40nr/pack.yaml",
        522,
        "Form 40NR 2023 (Phase J JS6, a new pack; measured on its sha-pinned blank): the same AL "
        "UltraForms bundle shape as al40 — the page-1 running totals (lines 5-21, 23, 25, 26, 28, 29, 31, "
        "33), the page-2 part totals, every schedule total / carried amount and the schedule-page "
        "name / SSN mirrors carry /Ff ReadOnly and are filled by the blank's JavaScript, which taxfill "
        "never runs (class 4). Unmapped and NOT counted: the nine Instructions* banners (ten widgets), "
        "the ITCTB / NonDriver / NonDriverSP / ITEMIZEDTP captions and the ten UF_Info* stamps",
    ),
    StateComputed(
        "states/de/2023/pit_res/pack.yaml",
        16,
        "the eight two-column computed lines (4a/4b, 9a/9b, 10a/10b, 16a/16b, 18a/18b, "
        "21a/21b, 22a/22b, 25a/25b) — DE's JS totals; taxfill computes and writes them",
    ),
    StateComputed(
        "states/de/2024/pit_res/pack.yaml",
        22,
        "the eleven two-column computed lines of the 2024 revision (4, 9, 10, 17, 19, 22, 23, 26, "
        "33, 41, 42; Columns A and B, /Ff 8388609, each with its own /AA /C calculate script and a "
        "seat in the 25-entry /CO) — the 2023 set renumbered +1 after the inserted line 16 plus the "
        "newly flagged 33 (balance), 41 (balance due) and 42 (overpayment); line 12 carries a "
        "calculate script but no ReadOnly flag here. DE's JS totals, taxfill computes and writes "
        "them (Phase J JS5, 2026-10-02)",
    ),
    StateComputed(
        "states/de/2025/pit_res/pack.yaml",
        22,
        "the eleven two-column computed lines of the 2025 revision (4, 9, 10, 12, 17, 19, 22, 26, "
        "33, 41, 42; Columns A and B, /Ff 8388609, each with its own /AA /C calculate script and a "
        "seat in the 23-entry /CO) — the 2023 set renumbered +1 after the inserted line 16 plus the "
        "newly flagged 12 (DE AGI), 33 (balance), 41 (balance due) and 42 (overpayment); DE's JS "
        "totals, taxfill computes and writes them (Phase J JS5, 2026-10-01)",
    ),
    StateComputed(
        "states/de/2023/pit_non/pack.yaml",
        40,
        "the NON-RESIDENT return's JS-computed cells (Phase J JS6, measured on the sha-pinned blank): lines 15, 17, 20, "
        "21, 27, 28 in both columns (FEDERAL / DELAWARE SOURCE); 30a and 30b; 34, 36, 40, 41; line 42's Box A / Box B "
        "copies of 30a / 30b and its prorated amount; 43a's 'x $110 =' amount, '( x ___ )' proration copy and line amount; "
        "43b's boxes-checked count, 'x $110 =' amount, proration copy and line amount; 46, 47, 53, 54, 55, 59, 60; and "
        "amended 61, 63, 66, 67, 68. /Ff 12582913, each with its own /AA /C calculate script and a seat in the 41-entry "
        "/CO (these 40 plus ln37ColA, which is not ReadOnly); no blank /V. Re-measured 2026-12-23 on the October 2026 "
        "re-issue: the same 40 cells, and the unmapped ReadOnly machPrintID margin id is gone",
    ),
    StateComputed(
        "states/ga/2023/ga500/pack.yaml",
        190,
        "GA 500's JS-computed totals and mirrors (the ReadOnly SCANLINE voucher barcode is correctly NOT "
        "mapped). 189 -> 190 on 2026-10-23 (Phase K JK28): SSN_COPY, the 'YOUR SOCIAL SECURITY NUMBER' "
        "header on pages 2-5 and 7-28 that the JS copies from TP_SSN, was unmapped and so printed blank; it "
        "is now the declared mirror tp_ssn_page_header, as in 2024 and 2025. 193 -> 189 on 2026-09-28 (Phase J JEa): "
        "the Schedule 1 worksheet constants TP/SP_S1L4 ('Maximum Earned Income', 4000) and "
        "TP/SP_S1L2_P3 ('Base Military Exclusion', 17500) hold their value in the blank with no "
        "calculate script — class 1, unmapped. 190 fields but 188 widgets: the three "
        "s3.10_deduction.* option lines share the radio field CB_DEDUCTION_TYPE, which — "
        "like Ohio's two boxes — carries a bare /Ff = 1 on a selector the printed face "
        "requires the filer to answer",
    ),
    StateComputed(
        "states/ga/2024/ga500/pack.yaml",
        177,
        "the 2025 row re-measured field by field on the 2024 blank (Phase J JS5): 181 + 1 - 5. PLUS 1: "
        "CRP12L1C (IND-CR 212 C1) is still ReadOnly here (/Ff 12582913, as in 2023) and the live JS sets it "
        "(SV('CRP12L1C',GN('CRP12L3A')+GN('CRP12L3B'))); 2025 cleared the bit. MINUS 5 (2 unmapped options + "
        "3 dropped Hidden ReadOnly keys): s3.9_time_ratio (S3L9_TimeRatio) and s3.10_deduction.georgia "
        "(CB_DEDUCTION_TYPE's /G kid) are unmapped — the 2024 face prints neither option, both widgets are "
        "Hidden with no JS display setter, and S3L9_TimeRatio lies on line 9's printed caption; and three "
        "Hidden ReadOnly widgets the 2025 pack maps, SUML5 (IND-CR Summary line 5, printed 'Reserved' over a "
        "hatched box) and PhysicianNumber / AssistantNumber (IND-CR 212, an uncaptioned box, export lines "
        "commented out), whose keys are dropped so fill_form refuses them (the non-ReadOnly CRP13L2, IND-CR 213 "
        "line 2 over a hatched box, is dropped too). The page-1 / Schedule 1 dates of birth and the page-5 "
        "deceased boxes are not ReadOnly. SCANLINE and the class-1 constants TP/SP_S1L4 (5000) and "
        "TP/SP_S1L2_P3 (17500) stay "
        "unmapped. 177 fields but 175 widgets: CB_DEDUCTION_TYPE's two option lines and CB_DD_TYPE's two "
        "share one field each",
    ),
    StateComputed(
        "states/ga/2025/ga500/pack.yaml",
        180,
        "181 -> 180 on 2026-12-21 (freshness issue #3): the pack was re-pinned to the 2005eee0 build the official "
        "FillableFormsV2 URL serves, on which AMOUNT (525-TV Amount Paid, voucher.amount_paid) has /Ff 12582914, "
        "the ReadOnly bit off (12582915 on the c7d56d97 build this row was measured on). No other mapped widget's "
        "ReadOnly bit changed, so the measurement below otherwise stands, 180 fields but 177 widgets. (Its "
        "annotation /F did change: AMOUNT and 12 more 525-TV widgets are /F 4, shown, on 2005eee0 against /F 6 on "
        "c7d56d97, the state the form's JavaScript sets on its balance-due path, which also clears AMOUNT's "
        "ReadOnly bit; the pack's start_hidden keeps all 13 Hidden until written, test_dec21_ga_voucher_hidden.py.) "
        "The 2023 row re-measured field by field on the 2025 blank (Phase J JS5): 189 - 27 + 19. "
        "MINUS 27: the 21 bindings of 2023 lines this port drops (6c; 11a-11c and the 11b count; "
        "14a-14c and both counts; Schedule 3 10b, its count and four age / blind boxes, 11a / 11b "
        "and both counts; Schedule 4 Part I line 5, now 'Reserved' and Hidden) and six surviving "
        "widgets that lost the bit: L19 / L21 / L26 / L44, which now sit on the filer-entry lines "
        "19 (Eligible Itemizer credit), 21 (Schedule 2 credits), 26 (estimated tax) and 44 "
        "(interest), plus CRP12L1C and CRP13L2. PLUS 19: the new JS-set L11, L14 / L14_7C, L46 "
        "and S3L11 / S3L11_7C; L7C (AFSimple_Calculate SUM of L7A, L7B); L20 / L23 / L30, the "
        "renumbered IND-CR total, balance and overpayment; the 46a lines on CB_DD_TYPE (two) / "
        "RTNUMBER / ACCNUMBER, which checkDirectDeposit() unlocks only when GN('L46') > 0; the "
        "Schedule 4 name copies TP_FIRSTNAME / MIDINIT / LASTNAME / SUFFIX_COPY; and SSN_COPY "
        "(tp_ssn_page_header), the page-header SSN the JS copies from TP_SSN onto 26 pages, "
        "which the 2023 pack left unmapped when this row was measured (it maps it since Phase K JK28). SCANLINE and the class-1 constants TP/SP_S1L4 "
        "(now 5000) and TP/SP_S1L2_P3 (17500) stay unmapped. 181 fields but 178 widgets: "
        "CB_DEDUCTION_TYPE's three option lines and CB_DD_TYPE's two share one field each",
    ),
    StateComputed(
        "states/mo/2023/mo1040/pack.yaml",
        223,
        "MO-1040's JS-computed totals; the ReadOnly 'do calculations' UI toggles and the "
        "CRP2023 banner are correctly NOT mapped. 262 -> 256 on 2026-09-23: five ReadOnly "
        "checkbox/worksheet CAPTIONS, not lines, were unmapped — Texto7 'Carry amount to "
        "1040 Line 14', Texto8 'Carry amounts to MO-1040, Line 1Y and 1S.', Texto9 'Check if "
        "you owned and occupied your home for the entire year', MOAText 'Use data from "
        "worksheet' and lblNRI 'Use worksheet values in NRI, Part C, Line 1' (no /TU; the "
        "text is baked into the blank), whose text FAILed verify's P-001 scan on every real "
        "fill (class 1) — and so was Text1, an empty ReadOnly 21x22pt /Tx that only draws "
        "the black border (/MK /BC) of the c.ownfullyear checkbox sitting inside it (no "
        "value can be right; the round trip's sentinel in it FAILed the widened scan). 256 -> "
        "223 on 2026-09-28 (Phase J JEa, the CONVENTIONS banner rule): the 33 other ReadOnly "
        "helper/label strings, each holding DOR text baked into the blank, are unmapped — the "
        "28 printlid.* lids ('PLEASE, USE THE PRINT BUTTON ON THE FORM ...'), ProtectBarcode "
        "('THIS IS A 2-D BARCODE ...'), vendorid ('006'), amendedTXT ('These fields are "
        "locked ...'), line51txt ('TRUST FUNDS') and 1040_30Text ('Check boxes to carry "
        "amount to MO-1040 ...')",
    ),
    StateComputed(
        "states/mo/2024/mo1040/pack.yaml",
        221,
        "the 2023 row's JS-computed totals carried over, with the 2024 delta measured "
        "field by field (then 262 -> 260; 256 -> 254 since the 2026-09-23 unmap below; "
        "254 -> 221 on 2026-09-28 with the 2023 row's 33 caption strings): "
        "MINUS the 20 ReadOnly bindings the re-authored "
        "MO-A Part 3/Part 5 ladder removed with its 25 dead field names; PLUS 2 "
        "survivors newly flagged (/Ff 12582912 -> 12582913, the only /Ff changes on any "
        "surviving field): line44, quoted by name in the 2024 document JS "
        "(getField(\"line44\").value = getField(\"wftc_line10\").value — class 4), and "
        "line20, printed as a reserved line and additionally /F Hidden (mapped but "
        "leave-blank; anything written there is invisible on paper and line 25's "
        "printed sum treats it as 0); PLUS 16 of the 36 new 2024 fields, all mapped: "
        "the Section A/C ladder totals and wftc_line6..10 (each verified by quoted "
        "getField name in the document JS — class 4, taxfill must write the values or "
        "they print blank) and moa_pt5_1y/1s (JS-gated UI defaults unlocked by the "
        "age-62/65 boxes — the OH IT-1040 L17/L19 shape, filer data that must stay "
        "mapped). No surviving field LOST the bit; class 1 ruled out for all 16 new "
        "cells (each /V holds the calculator's factory '0', not a printed constant). "
        "The CRP banner (CRP2024 this year) stays correctly NOT mapped. 260 -> 254 on "
        "2026-09-23: the 2023 row's five ReadOnly captions (Texto7, Texto8, Texto9, MOAText, "
        "lblNRI) and the Text1 checkbox frame — same names, values and pages on the 2024 "
        "blank — were unmapped here too, and the same 33 helper/label strings stay counted "
        "as debt",
    ),
    StateComputed(
        "states/mo/2025/mo1040/pack.yaml",
        227,
        "the 2024 row's 221 re-measured field by field on the 2025 blank (Phase J JS5; the bundle "
        "re-ordered its pages, so bindings were compared after the page map): MINUS 2 for line22a/"
        "line22b, gone with the First time home buyers deduction (line 22 now prints '22. Reserved "
        "A. B.'); MINUS 3 survivors that LOST the bit (/Ff 12582913 -> 12582912) because their "
        "printed rows became filer entries — moa_18y/moa_18s ('18. Capital Gain', 2024's line-18 "
        "total) and moa_wks6 ('6. Enter the amount from Federal Schedule A, Line 5e', 2024's "
        "$10,000 cap); PLUS 1 survivor that GAINED it, line23, printed '23. Reserved' and /F "
        "Hidden like line20 and line22 (mapped but leave-blank; line 25's printed sum still names "
        "all three); PLUS 10 new fields, all mapped and each assigned by quoted getField name in "
        "the 2025 document JS (class 4): moa_19y/moa_19s (MO-A '19. Total Subtractions', the sum of "
        "moa_8..moa_18, also written to line4-Y/S) and mocrsch1-2_1y/1s, 3y/3s, 4y/4s, 5y/5s on the "
        "new second MO-CR Schedule 1 (page 21; copies of line5-Y/S and line30Y/S, the Line 2 / "
        "Line 1 percentage and Line 4 x Line 3). Class 1 ruled out for every new cell (blank /V "
        "'0' or empty). The six AGI-worksheet keys re-keyed 16/17/18 -> 9/10/11 bind the same "
        "fields, so they do not move the count. The same 39 captions, lids and the Text1 frame "
        "stay unmapped, and the CRP banner (CRP2025) stays correctly NOT mapped",
    ),
    StateComputed(
        "states/oh/2023/it1040_oh/pack.yaml",
        12,
        "TWELVE widgets, none of them a computed total: the five below plus the SEVEN "
        "page-13 Ohio Universal Payment Coupon filer-data cells mapped 2026-08-24 "
        "(UPC_FName, 40P_MI, UPC_LName, UPC_address1, UPC_CityStateZip, UPC_1st3LName, "
        "UPC_Identifier — the coupon's payer name/address block, first-3-of-last-name box "
        "and 'Taxpayer's SSN' box, each fed in a viewer by an /AA /C copy from the page-1 "
        "return fields that taxfill never runs, so unmapped they mailed a coupon whose "
        "name, address and SSN printed BLANK under their captions and whose city line "
        "printed the junk factory /V ',  '). The coupon's OTHER 53 ReadOnly cells — the "
        "37 scan-line/check-digit cells, 12 hidden carriers and 4 DOR-owned cells — stay "
        "deliberately UNMAPPED; the cell-by-cell mechanism record is the pack header's "
        "OUPC PAGE-13 ADJUDICATION. The original five: (a) CHK_AMD ('AMENDED RETURN - Check "
        "here') and CHK_SP_NON_RES_STMT are /Btn boxes the printed face tells the filer to "
        "CHECK, each carrying a bare /Ff = 1 while its own sibling (CHK_NOL, "
        "CHK_PRIM_NON_RES_STMT) carries no /Ff at all — an asymmetry that reads as a DOR "
        "authoring slip, not an instruction. (b) L17 and L19 are the JS-GATED UI DEFAULT "
        "shape: the document script unlocks both on CHK_AMD == 'Yes' and locks L25/L26A-G "
        "in the same branch, which is exactly what the printed 'Amended return only' vs "
        "'Original return only' captions say, so the bit is the default for an ORIGINAL "
        "return and not an instruction. Their /AA is identical to unflagged L18/L20 "
        "(/F + /K + /V + /C dsRound()), which is the check that tells the shapes apart. "
        "(c) TP_SSN1 is the page-header SSN mirror, a SEPARATE AcroForm field from the "
        "page-1 TP_SSN with 12 widget kids, 11 of them on document pages 2-12 (the 12th "
        "is parented to a /Type /Template object outside the page tree). Every one of "
        "pages 2-12 prints an SSN caption, so unmapped it ships a BLANK header on 11 "
        "pages; its own /AA /C copies TP_SSN in a viewer, which taxfill never runs. All "
        "three (b)/(c) bindings were added 2026-08-21",
    ),
    StateComputed(
        "states/oh/2024/it1040_oh/pack.yaml",
        13,
        "the 2023 row's CHK_AMD, L17, L19 and TP_SSN1 carry over unchanged — and so do "
        "its seven OUPC coupon filer-data cells (mapped 2026-08-24; the page-13 split of "
        "60 ReadOnly non-pushbutton fields into 7 mapped / 53 unmapped is identical in "
        "the 2024 blank, re-verified against it, with the cell-by-cell record in the 2023 "
        "base pack's OUPC PAGE-13 ADJUDICATION) — plus the two "
        "joint-filing-credit cells Ohio newly flagged for 2024 (/Ff 0 -> 1): SchedC_L12 "
        "(/MaxLen 3) and SchedC_L12_JFC (/MaxLen 2). Printed line 12 of the Schedule of "
        "Credits reads 'Joint filing credit (see instructions for table). ___% times line "
        "11, up to $650' — a numbered line a joint filer claiming the credit must "
        "complete, so unmapping either would file a BLANK joint-filing credit. "
        "CHK_SP_NON_RES_STMT LEFT the ReadOnly set in 2024 (/Ff 1 -> 0), which is why the "
        "count is 13 and not 14. CORRECTION, 2026-08-21: this row used to say 'SchedC_L12 is "
        "class 4 exactly: it sits in the AcroForm /CO calculate order and carries an /AA /C "
        "action, i.e. the form's own JavaScript computes it'. The blank does not support "
        "that and the claim is the kind P-007's own history says propagates. Re-measured "
        "against the sha-pinned blanks: /CO holds 325 entries in 2024 (321 in 2023) and "
        "includes L18 and L20 — the UNFLAGGED neighbours — so /CO membership discriminates "
        "nothing; SchedC_L12's /C is only dsRound(), byte-identical to unflagged L18's; and "
        "SchedC_L12_JFC has NO /C at all (only /F + /K) and is absent from /CO in BOTH "
        "years. The real mechanism is the JS-gated unlock that 2024 BROKE: the 2023 "
        "'case \"CHK_FILING_STATUS\"' branch unlocks both cells on value '2' (MFJ) and "
        "re-locks on '1'/'3' — 12 quoted references, 6 per name — while the static /Ff is "
        "absent; for 2024 that branch was rewritten around new hideAndClear()/"
        "showEditable() helpers and every SchedC_L12 line was DELETED (ZERO occurrences of "
        "either name in the whole 2024 JavaScript) while /Ff went absent -> 1. So the 2024 "
        "cells can never be unlocked in a viewer at all: a DOR authoring regression, not a "
        "computation. Either way taxfill must write the rate and the credit itself",
    ),
    StateComputed(
        "states/oh/2025/it1040_oh/pack.yaml",
        10,
        "Phase J JS5 (2026-09-30), measured against the sha-pinned 2025 blank: the 2024 row's "
        "CHK_AMD and TP_SSN1 and its seven OUPC coupon filer-data cells carry over (the "
        "page-13 set of 60 ReadOnly non-pushbutton fields is the same names, /FT, /Ff, "
        "/MaxLen, /DA and annotation /F as 2024; only three /V values changed), plus L18, "
        "newly flagged (/Ff 0 -> 1). 2025 deleted printed line 17 and renumbered the page, "
        "so L18 is now 'Amended return only - overpayment previously requested on original "
        "and/or amended 2025 return', a line an amended filer must complete; no readonly "
        "assignment in the file's JavaScript targets it (the CHK_AMD branch still toggles "
        "L17/L19 and the deleted L25/L26A-G), the 2024 SchedC_L12 shape, so it stays mapped "
        "or an amended return prints a blank line 18. Four fields LEFT the set: L17 and L19 "
        "(/Ff 1 -> 0; now total payments and 'Line 17 minus line 18') and SchedC_L12 / "
        "SchedC_L12_JFC (/Ff 1 -> 0) - all still mapped, so the count is 13 - 4 + 1 = 10. "
        "The one other new ReadOnly widget, Date_Gen (page 1, /F Print|NoView, written only "
        "by setToday() with the viewer's current date), is a print-date stamp like the "
        "coupon's `today` and is correctly NOT mapped",
    ),
    StateComputed(
        "states/ri/2023/ri1040/pack.yaml",
        6,
        "the page-2 and page-3 halves of the twelve-widget identity banner mirror "
        "(Page2[0]/Page3[0] PrimFirstName + PrimLastName at /Ff 8388609 = "
        "DoNotScroll|ReadOnly, PrimTaxpayerSSN at /Ff 1). All four pages print "
        "'Name(s) shown on Form RI-1040 or RI-1040NR' + 'Your social security number', so "
        "unmapped they ship a BLANK banner. The mechanism is NOT JavaScript: the XFA "
        "template gives all fifteen instances (page-1 originals + twelve mirrors) exactly "
        "one <bind match=\"global\"/> and ZERO <script> elements, and gives only these six "
        "access=\"protected\" — which is what LiveCycle emits as the ReadOnly bit and why "
        "the Page4/Page5 six are NOT ReadOnly and must NOT appear in this count. taxfill "
        "never runs the XFA binding engine (the renderer's pdfium build is compiled "
        "without XFA support), so every mirror must be written explicitly. Added 2026-08-21",
    ),
    StateComputed(
        "states/ri/2024/ri1040/pack.yaml",
        6,
        "the same six as the 2023 base — byte-identical widget names, /Ff values, XFA "
        "bind/access attributes and printed captions on the 2024 blank",
    ),
    StateComputed(
        "states/ri/2025/ri1040/pack.yaml",
        6,
        "the same six as 2024 — same names, /Ff 8388609 / 1, access=\"protected\" only on the "
        "page-2/3 instances and <bind match=\"global\"/> on every mirror in the 2025 template, "
        "under the same printed banner captions (Phase J JS5)",
    ),
    StateComputed(
        "states/wi/2023/wi_form1/pack.yaml",
        15,
        "the page-2/3/4 name + SSN header MIRRORS (fnamepg2..4, lnamepg2..4, "
        "ss3/ss2/ss4 per page) that WI's JS propagates from page 1. Unmapped they would "
        "file blank. These maxlen 3/2/4 SSN cells are the shape the P-001 check exists for, "
        "and verify's clipping scan skipped every ReadOnly widget until 2026-09-11; it now "
        "scans a mapped ReadOnly widget whenever the fill changed its value "
        "(test_verify_readonly_scan.py)",
    ),
    StateComputed(
        "states/wi/2024/wi_form1/pack.yaml",
        17,
        "the same 17 mirror fields as the 2025 pack: the 15 page-2/3/4 name + SSN header "
        "mirrors plus page 5's lnamepg5 / fnamepg5 (the 2024 Form 1 is the first five-page "
        "year, Schedule 3 on page 5); the page-5 SSN cells are second widgets of ss3pg4 / "
        "ss2pg4 / ss4pg4. Measured 2026-10-02 against the sha-pinned 2024 blank (Phase J JS5)",
    ),
    StateComputed(
        "states/wi/2025/wi_form1/pack.yaml",
        17,
        "the same 15 page-2/3/4 name + SSN header mirrors as 2023 plus the NEW page 5's "
        "lnamepg5 / fnamepg5 (the 2025 Form 1 adds a fifth page, Schedule 3); the page-5 SSN "
        "cells are second widgets of ss3pg4 / ss2pg4 / ss4pg4, not new fields. Measured "
        "2026-10-01 against the sha-pinned 2025 blank (Phase J JS5)",
    ),
    StateComputed(
        "states/wv/2023/it140/pack.yaml",
        51,
        "IT-140's JS-computed totals and read-only header repeaters; the validate/timestamp "
        "helper fields are correctly NOT mapped",
    ),
    StateComputed(
        "states/wv/2024/it140/pack.yaml",
        54,
        "the 2023 set re-bound to the renumbered 2024 lines (page 2 lines 12-28, Schedule M 29-61), "
        "plus the new line-21 total (sum of 21A/21B/21C) and the newly ReadOnly Schedule M 34 pair "
        "(34(c), or 35% of it over the AGI limit), Schedule M 52 and RECAP 2 (= FTC-1 line 8); minus "
        "line 19 and Schedule M 51 column B, which the 2024 blank made writable. Each of the 54 carries "
        "its own /AA calculate script. Measured 2026-10-04 against the sha-pinned 2024 blank (Phase J JS5)",
    ),
)


def _keeps_by_pack() -> dict[str, dict[str, ReservedKeep]]:
    by_pack: dict[str, dict[str, ReservedKeep]] = {}
    for row in RESERVED_LINE_KEEPS:
        by_pack.setdefault(row.pack, {})[row.line] = row
    return by_pack


# A mapped ReadOnly text widget whose blank already holds a NONZERO value is class 4 only when the form
# recomputes or re-picks that value (a JS calculate or a filer's selection); a value the blank simply carries
# is a printed constant, class 1, never mapped (Phase J JEa adjudicated the list below field by field against
# the printed row and the widget's own /AA scripts). Keyed (pack, line) -> why the default is not a constant.
NONZERO_READONLY_DEFAULTS: dict[tuple[str, str], str] = {
    ("states/al/2023/al40nr/pack.yaml", "10"):
        "line 10 'Alabama percentage of adjusted total income. Divide line 9, col. C, by line 9, col. B (not over "
        "100%)' — the blank holds the formatted zero '000.00'; the form recomputes it from line 9",
    **{("states/al/2023/al40nr/pack.yaml", f"SchNOL85ALN19{suffix}"):
        "NOL-85A Part III line 19 'Divide the amount on line 18 by the amount on line 17 and enter percentage "
        "here (but not over 100%)' — the blank holds the formatted zero '000.00'; the form recomputes it"
       for suffix in ("", "-1", "-2", "-3", "-4")},
    ("states/al/2025/al40/pack.yaml", "VLIW4"):
        "'Enter $100,000 ($200,000 if married filing jointly)' — the blank's script sets 200000 when MFJ is checked, "
        "else 100000 (the shipped value)",
    ("states/ga/2023/ga500/pack.yaml", "voucher.type_of_return"): "a /Ch dropdown (TAXTYPE) defaulted to '09'",
    ("states/ga/2023/ga500/pack.yaml", "voucher.tax_year"): "a /Ch dropdown (YY) defaulted to '2023'",
    ("states/ga/2023/ga500/pack.yaml", "s1mil.tp.7"):
        "'Total additional Military Exclusion allowed' — 35000 only with Georgia earned income (line 6)",
    ("states/ga/2023/ga500/pack.yaml", "s1mil.sp.7"): "the spouse column of s1mil.tp.7",
    ("states/ga/2024/ga500/pack.yaml", "voucher.type_of_return"): "a /Ch dropdown (TAXTYPE) defaulted to '09'",
    ("states/ga/2024/ga500/pack.yaml", "voucher.tax_year"):
        "a /Ch dropdown (YY) defaulted to '2024' (options 2024, 2023, 2022)",
    ("states/ga/2024/ga500/pack.yaml", "s1mil.tp.7"):
        "'Total additional Military Exclusion allowed' — 35000 only with Georgia earned income (line 6)",
    ("states/ga/2024/ga500/pack.yaml", "s1mil.sp.7"): "the spouse column of s1mil.tp.7",
    ("states/ga/2025/ga500/pack.yaml", "voucher.type_of_return"): "a /Ch dropdown (TAXTYPE) defaulted to '09'",
    ("states/ga/2025/ga500/pack.yaml", "voucher.tax_year"): "a /Ch dropdown (YY) defaulted to '2025', its only option",
    ("states/ga/2025/ga500/pack.yaml", "s1mil.tp.7"):
        "'Total additional Military Exclusion allowed' — 35000 only with Georgia earned income (line 6)",
    ("states/ga/2025/ga500/pack.yaml", "s1mil.sp.7"): "the spouse column of s1mil.tp.7",
    **{(f"states/mo/{y}/mo1040/pack.yaml", line): why for y in (2023, 2024) for line, why in (
        ("line32Y", "the document JavaScript assigns it (getField('line32Y').value = ...)"),
        ("line32S", "the document JavaScript assigns it"),
        ("moa_wks6", "'Enter $10,000 ($5,000 if married filing separately)' — the filing status decides it"),
        ("moa_pt4_4", "the document JavaScript assigns it"),
    )},
    ("states/mo/2023/mo1040/pack.yaml", "moa_pt3_4"): "the document JavaScript assigns it",
    ("states/mo/2023/mo1040/pack.yaml", "moa_pt5_2"): "the document JavaScript assigns it",
    # 2025 (Phase J JS5): the same three minus moa_wks6, which the 2025 blank turned into a filer entry
    # ('6. Enter the amount from Federal Schedule A, Line 5e': no ReadOnly bit, no default).
    ("states/mo/2025/mo1040/pack.yaml", "line32Y"):
        "the 2025 document JavaScript sets it to 100, or to nri_line3Y when UseNRI01 is checked",
    ("states/mo/2025/mo1040/pack.yaml", "line32S"):
        "the 2025 document JavaScript sets it to 100, or to nri_line3S when UseNRI02 is checked",
    ("states/mo/2025/mo1040/pack.yaml", "moa_pt4_4"):
        "the 2025 document JavaScript picks 32000 / 16000 / 25000 from the c.married / c.marrfilingsep boxes",
    ("states/oh/2023/it1040_oh/pack.yaml", "upc_city_state_zip"): "a JS-composed mirror (', ' placeholder)",
    ("states/oh/2024/it1040_oh/pack.yaml", "upc_city_state_zip"): "a JS-composed mirror (', ' placeholder)",
    ("states/oh/2025/it1040_oh/pack.yaml", "upc_city_state_zip"): "a JS-composed mirror (', ' placeholder)",
    ("states/wv/2023/it140/pack.yaml", "6"):
        "its /C script: exemptions x 2000, else 500 (the WV zero-exemption amount)",
    ("states/wv/2024/it140/pack.yaml", "6"):
        "its /C script: exemptions x 2000, else 500 (the WV zero-exemption amount), unchanged in 2024",
}


def _state_counts() -> dict[str, StateComputed]:
    return {row.pack: row for row in STATE_COMPUTED_READONLY}


# ---------------------------------------------------------------------------
# Offline layer — the tables pinned against the packs themselves
# ---------------------------------------------------------------------------


def test_the_reserved_flag_marks_exactly_the_kept_reserved_lines():
    """JEa: PackField.reserved (fill_form warns, audit_pack skips) is set on exactly the RESERVED_LINE_KEEPS rows."""
    flagged = {(_key(p), f.line) for p in sorted(FORMPACKS.glob("**/pack.yaml")) for f in load_pack(p).fields
               if f.reserved}
    kept = {(row.pack, row.line) for row in RESERVED_LINE_KEEPS}
    assert flagged == kept, (f"reserved: true without a RESERVED_LINE_KEEPS row: {sorted(flagged - kept)}; "
                             f"a kept reserved line without the flag: {sorted(kept - flagged)}")


@pytest.mark.parametrize("row", RESERVED_LINE_KEEPS, ids=lambda row: f"{_pack_id(FORMPACKS / row.pack)}-{row.line}")
def test_reserved_keep_row_is_really_mapped_to_the_widget_it_names(row: ReservedKeep):
    """P-007: every allowlist row must still describe the pack, or be deleted.

    This is what makes the allowlist self-clearing. A row survives only while
    the pack really maps that line to that widget: unmap the line (or move it
    to another widget) and this fails, forcing the stale row out.
    """
    pack_path = FORMPACKS / row.pack
    assert pack_path.is_file(), (
        f"RESERVED_LINE_KEEPS names {row.pack}, which does not exist — the pack was "
        f"renamed or removed, so delete the row (P-007)"
    )
    pack = load_pack(pack_path)
    by_line = {pf.line: pf.field for pf in pack.fields}
    assert row.line in by_line, (
        f"{row.pack} no longer maps line '{row.line}'. If that was deliberate — the line "
        f"stopped being a printed line, or you decided to EXCLUDE it — delete this "
        f"RESERVED_LINE_KEEPS row and add the pack/line to RESERVED_LINES_UNMAPPED with "
        f"the printed-text reason instead. Kept here because: {row.why} (P-007)"
    )
    assert by_line[row.line] == row.widget, (
        f"{row.pack} line '{row.line}' now binds '{by_line[row.line]}', not the "
        f"allowlisted '{row.widget}'. Re-read the blank's /Ff for the NEW widget before "
        f"trusting this row: a revision can move a reserved line onto an ordinary "
        f"fillable widget (Form 1040 line 30 did exactly that in 2025), in which case the "
        f"row belongs deleted, not updated (P-007)"
    )


@pytest.mark.parametrize(
    "row", RESERVED_LINES_UNMAPPED, ids=lambda row: f"{_pack_id(FORMPACKS / row.pack)}-{row.lines[0]}"
)
def test_reserved_unmapped_row_stays_unmapped_and_the_filler_refuses_it(row: ReservedUnmapped, tmp_path: Path):
    """P-007: the excluded keys must not exist, and fill_form must say so."""
    pack_path = FORMPACKS / row.pack
    assert pack_path.is_file(), f"RESERVED_LINES_UNMAPPED names {row.pack}, which does not exist — delete the row"
    pack = load_pack(pack_path)
    by_line = {pf.line: pf.field for pf in pack.fields}
    for line in row.lines:
        assert line not in by_line, (
            f"{row.pack} now maps '{line}' -> '{by_line[line]}', which this table says must "
            f"stay unmapped because of the PRINTED FACE: {row.why}. If the revision changed "
            f"the printed line (that is exactly what happened to Form 1040-X line 4a in "
            f"Rev. 12-2025), delete this row and add one to RESERVED_LINE_KEEPS quoting the "
            f"new printed text — and re-read the blank's /Ff for the widget while you are "
            f"there, since a line going live usually clears the bit. Never re-map on the "
            f"strength of the flag alone, in either direction (P-007)"
        )
    for line in row.survivors:
        assert line in by_line, (
            f"{row.pack} lost neighbouring line '{line}' — P-007 over-reach. Only the "
            f"specific reserved/shaded cells come out of the map; the rest of the row and "
            f"the lines around it are ordinary fillable boxes"
        )
    # The keys are hard errors now, not silent writes into a locked box.
    # fill_form validates line keys before it opens the blank, so no PDF needed.
    # A rehearsal-only pack (JT0a/JT3d) fills only in rehearsal mode; without it the planning-only
    # year is refused before any key is read.
    from taxfill_core.filler import rehearsal_only  # noqa: PLC0415

    rehearsal = rehearsal_only(pack)
    for line in row.lines:
        with pytest.raises(ValueError, match=r"unknown line key"):
            fill_form(pack, {line: 99999}, tmp_path / "absent-blank.pdf", tmp_path / "out.pdf", rehearsal=rehearsal)


def test_reserved_line_tables_agree_about_every_contested_line():
    """A `contested_with` claim must be checkable, not prose.

    P-007's own text once asserted that "the 2025 f1040x already excludes line
    4a". It never did — it maps it, correctly, because Rev. 12-2025 un-reserved
    the line. That false claim propagated out of the registry and into an
    agent's task briefing. This test makes the cross-year story data: an
    exclusion row may only claim a split when some OTHER year of the same form
    really does keep that line mapped.
    """
    kept: set[tuple[str, str]] = set()
    for row in RESERVED_LINE_KEEPS:
        form_key = Path(row.pack).parent.name
        kept.add((form_key, row.line))
    for row in RESERVED_LINES_UNMAPPED:
        if row.contested_with is None:
            continue
        form_key = Path(row.pack).parent.name
        assert row.contested_with == form_key, (
            f"{row.pack}: contested_with={row.contested_with!r} but the pack's form is "
            f"{form_key!r} — the split is always between YEARS of one form"
        )
        overlap = sorted(line for line in row.lines if (form_key, line) in kept)
        assert overlap, (
            f"{row.pack} claims lines {list(row.lines)} are a cross-year split, but no "
            f"other year of '{form_key}' keeps any of them in RESERVED_LINE_KEEPS. Either "
            f"the sibling year stopped keeping it (the debt is settled — set "
            f"contested_with=None and say why) or the claim was never true. Do not restate "
            f"a cross-year claim in prose without a row that carries it (P-007)"
        )


def test_reserved_line_tables_are_disjoint_and_free_of_duplicates():
    """No line may be both kept and excluded in the same pack, and no row twice."""
    keep_rows = [(row.pack, row.line) for row in RESERVED_LINE_KEEPS]
    assert len(keep_rows) == len(set(keep_rows)), (
        f"RESERVED_LINE_KEEPS has duplicate (pack, line) rows: "
        f"{sorted({row for row in keep_rows if keep_rows.count(row) > 1})}"
    )
    unmapped_rows = [(row.pack, line) for row in RESERVED_LINES_UNMAPPED for line in row.lines]
    assert len(unmapped_rows) == len(set(unmapped_rows)), (
        f"RESERVED_LINES_UNMAPPED has duplicate (pack, line) rows: "
        f"{sorted({row for row in unmapped_rows if unmapped_rows.count(row) > 1})}"
    )
    both = sorted(set(keep_rows) & set(unmapped_rows))
    assert not both, f"line(s) {both} are listed as BOTH kept and excluded — decide which (P-007)"
    state_packs = [row.pack for row in STATE_COMPUTED_READONLY]
    assert len(state_packs) == len(set(state_packs)), "STATE_COMPUTED_READONLY has duplicate packs"


def test_every_table_row_names_a_discovered_pack_of_the_right_jurisdiction():
    """Stale table rows must surface; and the two tables must not cross lanes."""
    discovered = {_key(path) for path in ALL_PACK_PATHS}
    federal_rows = {row.pack for row in RESERVED_LINE_KEEPS} | {row.pack for row in RESERVED_LINES_UNMAPPED}
    missing = sorted((federal_rows | {row.pack for row in STATE_COMPUTED_READONLY}) - discovered)
    assert not missing, f"table row(s) name packs that no longer exist: {missing} — delete them (P-007)"
    not_federal = sorted(pack for pack in federal_rows if not pack.startswith("federal/"))
    assert not not_federal, (
        f"{not_federal} are state packs in a federal table. State ReadOnly bindings are "
        f"JS-computed fields pinned BY COUNT in STATE_COMPUTED_READONLY, not per widget"
    )
    not_state = sorted(row.pack for row in STATE_COMPUTED_READONLY if not row.pack.startswith("states/"))
    assert not not_state, f"{not_state} are federal packs in STATE_COMPUTED_READONLY"


def test_every_table_row_carries_a_justification():
    """Per-entry justification is the whole point of an allowlist — enforce it."""
    thin = [
        f"{row.pack}:{getattr(row, 'line', None) or row.lines[0]}"
        for row in (*RESERVED_LINE_KEEPS, *RESERVED_LINES_UNMAPPED, *STATE_COMPUTED_READONLY)
        if len(row.why.split()) < 4
    ]
    assert not thin, (
        f"row(s) {thin} have no real justification. An allowlist entry records an "
        f"ADJUDICATION: what the row's printed text says, and why that makes the mapping "
        f"(or the exclusion) right. A flag value is not a reason (P-007)"
    )


def test_readonly_flag_reader_sees_inherited_flags_through_the_field_tree(tmp_path: Path):
    """Prove the mechanism the network layer depends on, offline.

    Real IRS AcroForms keep /Ff on the terminal FIELD dict, not on the widget
    annotation, so a scanner that reads the annotation alone finds nothing —
    and would report an empty ReadOnly set for every pack, turning every
    network assertion in this file into a silent pass.
    """
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, NumberObject

    root = "topmostSubform[0]"
    blank = make_acroform_pdf(
        tmp_path / "readonly_probe.pdf",
        [
            {"name": f"{root}.Page1[0].f1_1[0]", "hierarchical": True},
            {"name": f"{root}.Page1[0].f1_2[0]", "hierarchical": True},
        ],
    )
    # /Ff = 8388609 (DoNotScroll|ReadOnly — the exact value every IRS reserved
    # line carries) on the FIRST field's terminal dict only.
    writer = PdfWriter(clone_from=str(blank))
    for page in writer.pages:
        for annot_ref in page.get("/Annots", []):
            parent = annot_ref.get_object().get("/Parent")
            terminal = parent.get_object() if parent is not None else None
            if terminal is not None and str(terminal.get("/T")) == "f1_1[0]":
                terminal[NameObject("/Ff")] = NumberObject(8388609)
    probe = tmp_path / "readonly_probe_flagged.pdf"
    with probe.open("wb") as handle:
        writer.write(handle)

    names = _read_only_widget_names(probe)
    assert names == {f"{root}.Page1[0].f1_1[0]"}, (
        f"the flag reader returned {sorted(names)} — it must find /Ff bit 1 on the "
        f"TERMINAL FIELD dict by walking /Parent (the real IRS shape), report the FULLY "
        f"QUALIFIED name (that is what gets compared against acroform_root + the pack's "
        f"`field:` value), and must not report the unflagged sibling. Every network "
        f"assertion in this file rests on it"
    )


# ---------------------------------------------------------------------------
# Network layer — the blanks themselves
# ---------------------------------------------------------------------------


@pytest.mark.network
@pytest.mark.parametrize("pack_path", FEDERAL_PACK_PATHS, ids=_pack_id)
def test_federal_pack_maps_no_readonly_widget_outside_the_allowlist(pack_path: Path):
    """P-007, repo-wide: mapped ∩ ReadOnly must equal the allowlist exactly."""
    pack = load_pack(pack_path)
    try:
        blank = fetch_pack_blank(pack)
    except OfflineFetchError as exc:
        pytest.skip(f"cache empty and network unreachable: {exc}")

    prefix = f"{pack.acroform_root}." if pack.acroform_root else ""
    read_only = _read_only_widget_names(Path(blank))
    mapped = {prefix + pf.field: pf.line for pf in pack.fields}
    actual = {name: line for name, line in mapped.items() if name in read_only}

    keeps = _keeps_by_pack().get(_key(pack_path), {})
    expected = {prefix + row.widget: line for line, row in keeps.items()}

    unexpected = sorted(f"line {actual[name]!r} -> {name}" for name in set(actual) - set(expected))
    assert not unexpected, (
        f"{_key(pack_path)} maps ReadOnly widget(s) that no allowlist row covers:\n  "
        + "\n  ".join(unexpected)
        + "\n\nThe flag does NOT settle this — read the row's own printed text off the "
        "blank and pick the class (pitfall P-007):\n"
        "  * the widget already HOLDS an IRS-printed constant (sched_se's wage base, an "
        "f1040es voucher due date) -> never map it; writing would overwrite the form;\n"
        "  * the printed text makes a correct entry IMPOSSIBLE (sched_d 1a/8a 'leave this "
        "line blank and go to line 1b'; sched_e's 'Totals' rows read only by a line that "
        "names the OTHER columns) -> drop the line key so fill_form raises;\n"
        "  * the line is printed and numbered and merely reads 'Reserved for future use' "
        "-> it may stay mapped with a leave-blank comment, so the key survives the "
        "revision that un-reserves it (f1040 line 30 went live in 2025) — then add a row "
        "to RESERVED_LINE_KEEPS quoting the printed text.\n"
        "Also note what will NOT catch a mistake here: fill_form writes ReadOnly widgets "
        "with no warning, and verify's clipping scan checks only that a value FITS the "
        "widget, never that the line should have been mapped."
    )
    stale = sorted(f"line {expected[name]!r} -> {name}" for name in set(expected) - set(actual))
    assert not stale, (
        f"{_key(pack_path)}: allowlisted widget(s) are no longer ReadOnly in the blank:\n  "
        + "\n  ".join(stale)
        + "\n\nThat is how a reserved line goes LIVE — the IRS clears the bit and gives "
        "the line a real label (Rev. 12-2025 did it to Form 1040-X line 4a). Re-read the "
        "printed row text, wire the line into whatever printed sum now names it, and "
        "DELETE the RESERVED_LINE_KEEPS row (P-007)"
    )
    assert actual == expected, f"{_key(pack_path)}: {actual} != {expected}"


@pytest.mark.network
@pytest.mark.parametrize(
    "row", RESERVED_LINE_KEEPS, ids=lambda row: f"{_pack_id(FORMPACKS / row.pack)}-{row.line}"
)
def test_reserved_keep_rows_still_print_reserved_for_future_use(row: ReservedKeep):
    """The assertion that keeps the allowlist honest: read the printed row.

    A flag-only allowlist is a rubber stamp — it would happily keep a row
    after the IRS turned the line into a real, computed one. So re-extract the
    printed text on the widget's own baseline and require the reserved wording.
    """
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    pack = load_pack(FORMPACKS / row.pack)
    try:
        blank = fetch_pack_blank(pack)
    except OfflineFetchError as exc:
        pytest.skip(f"cache empty and network unreachable: {exc}")

    prefix = f"{pack.acroform_root}." if pack.acroform_root else ""
    target = prefix + row.widget
    reader = PdfReader(str(blank))
    document = pdfium.PdfDocument(str(blank))
    found: str | None = None
    for index, page in enumerate(reader.pages):
        for annot_ref in page.get("/Annots") or []:
            annot = annot_ref.get_object()
            if annot.get("/Subtype") != "/Widget" or _qualified_name(annot) != target:
                continue
            rect = [float(value) for value in annot["/Rect"]]
            middle = (min(rect[1], rect[3]) + max(rect[1], rect[3])) / 2
            # A 4pt band on the widget's own baseline. A naive full-rect band
            # straddles two printed rows and mis-attributes the text by one row.
            raw = document[index].get_textpage().get_text_bounded(
                left=0, bottom=middle - 2.0, right=max(rect[0], rect[2]) + 8, top=middle + 2.0
            )
            found = " ".join(raw.split())
            break
        if found is not None:
            break

    assert found is not None, (
        f"{row.pack}: widget '{target}' is not in the blank at all — the revision moved or "
        f"renamed it, so re-derive the binding before trusting this row (P-007)"
    )
    assert RESERVED_TEXT in found, (
        f"{row.pack} line '{row.line}' is allowlisted as a reserved printed line, but its "
        f"printed row now reads {found!r} — it is no longer '{RESERVED_TEXT}'. The line has "
        f"a real meaning now: map it properly, wire it into the printed sum that names it, "
        f"and DELETE the RESERVED_LINE_KEEPS row. Kept until now because: {row.why} (P-007)"
    )


@pytest.mark.network
@pytest.mark.parametrize("pack_path", STATE_PACK_PATHS, ids=_pack_id)
def test_state_pack_readonly_mapped_count_matches_the_pinned_audit(pack_path: Path):
    """State packs: the JS-computed ReadOnly bindings are pinned by count."""
    pack = load_pack(pack_path)
    try:
        blank = fetch_pack_blank(pack)
    except OfflineFetchError as exc:
        pytest.skip(f"cache empty and network unreachable: {exc}")

    prefix = f"{pack.acroform_root}." if pack.acroform_root else ""
    read_only = _read_only_widget_names(Path(blank))
    hits = sorted(
        f"line {pf.line!r} -> {prefix + pf.field}"
        for pf in pack.fields
        if prefix + pf.field in read_only
    )
    key = _key(pack_path)
    pinned = _state_counts().get(key)
    expected = pinned.count if pinned is not None else 0
    assert len(hits) == expected, (
        f"{key} maps {len(hits)} ReadOnly widget(s); the pinned audit says {expected}.\n"
        + ("sample:\n  " + "\n  ".join(hits[:12]) + "\n" if hits else "")
        + "\nA state DOR sets ReadOnly on fields its own JavaScript owns — running totals "
        "and page-2/3/4 name/SSN mirrors — and taxfill never runs that JavaScript, so "
        "those fields MUST stay mapped or they ship blank. That makes growth here "
        "plausible but never silent: re-run the sweep, confirm each NEW binding is a "
        "computed/mirrored field on a white printed box (not a shaded 'no entry' cell, and "
        "not a widget that already holds a DOR-printed constant), then update the count and "
        "its justification in STATE_COMPUTED_READONLY. A DOR banner or caption whose text "
        "is baked into the blank is NOT a computed field — never map one (the AL-40 / "
        "MO-1040 banners unmapped 2026-09-23 FAILed P-001 on every real fill). verify's "
        "clipping scan covers a mapped ReadOnly widget only once a fill changes its value, "
        "so it checks that values fit, never that a binding is right (P-007, P-001)."
    )


def _qualified_name(node) -> str:
    """Fully qualified AcroForm name of a widget, by walking /Parent."""
    parts: list[str] = []
    hops = 0
    while node is not None and hops < 64:
        title = node.get("/T")
        if title:
            parts.append(str(title))
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
        hops += 1
    return ".".join(reversed(parts))


def _nonzero_readonly_defaults(pack_path: Path) -> dict[str, str]:
    """Mapped ReadOnly text lines whose blank carries a value other than blank / zero -> that value."""
    from pypdf import PdfReader  # noqa: PLC0415

    pack = load_pack(pack_path)
    try:
        blank = fetch_pack_blank(pack)
    except OfflineFetchError as exc:
        pytest.skip(f"cache empty and network unreachable: {exc}")
    # pdf_field_dicts: get_fields(), or a walk where pypdf cannot read the blank (AZ 140NR / 140PY 2023 /AP-less radios)
    fields = pdf_field_dicts(PdfReader(str(blank)))
    prefix = f"{pack.acroform_root}." if pack.acroform_root else ""
    out = {}
    for f in pack.fields:
        field = fields.get(prefix + f.field)
        if f.type == "checkbox" or field is None or not int(field.get("/Ff", 0) or 0) & 1:
            continue
        value = str(field.get("/V") or "").strip()
        if value and value.lstrip("$").rstrip("%") not in ("0", "0.0", "0.00", ".00"):
            out[f.line] = value
    return out


@pytest.mark.network
@pytest.mark.parametrize("pack_path", sorted(FORMPACKS.glob("states/**/pack.yaml")), ids=_pack_id)
def test_every_nonzero_readonly_default_is_adjudicated_class_4(pack_path: Path):
    """JEa: a mapped ReadOnly widget whose blank holds a nonzero value is a printed constant unless adjudicated."""
    found = {line for line in _nonzero_readonly_defaults(pack_path)}
    adjudicated = {line for (pack, line) in NONZERO_READONLY_DEFAULTS if pack == _key(pack_path)}
    assert found == adjudicated, (
        f"{_key(pack_path)}: unadjudicated nonzero ReadOnly defaults {sorted(found - adjudicated)} — read the "
        f"printed row and the widget's /AA: a constant the blank carries is class 1 (unmap it), a value the form "
        f"recomputes or the filer picks is class 4 (add a NONZERO_READONLY_DEFAULTS row); stale rows "
        f"{sorted(adjudicated - found)}")
