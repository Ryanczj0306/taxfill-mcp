# Rollover drafts: next year's pack from last year's (scripts/rollover_draft.py)

- **Status:** built and backtested 2026-12-17 (ROADMAP K-T, JK33). An authoring aid only: it writes a DRAFT and a
  review list, never a form pack, and nothing promotes the draft for you.
- **Tests:** `packages/core/tests/test_rollover_draft.py` (a synthetic layer that always runs, one case per guard of
  the rule, each checked to fail when its guard is removed; and a cached layer on the real 2025 -> 2026 blanks, one
  test per form, each skipping on its own when the blank cache lacks its blanks) and
  `test_pack_invariants.py::test_no_rollover_draft_is_under_formpacks`.

## What it does

Given the prior year's pack and the new year's blank PDF, it carries every binding (line key -> AcroForm widget) to
the new blank and says, per binding, whether two independent methods agree that the binding still holds:

- **A, carry-forward.** The prior widget is looked up on the new blank by its name relative to the AcroForm root, and
  its index among widgets of that name. A widget that kept its name but moved more than `MOVE_LIMIT` (12 pt) is a
  **reused name**: the IRS does not rename widgets when it redesigns a row (2026 Form 5329 `f3_8`..`f3_13` went from
  the preparer block to lines 56-61). Only then is a same-kind widget at the old place tried, by position. A
  position match is never accepted on its own (it was wrong 50-67% of the time in the first backtest). Pages are
  compared relative to the first page with a widget, so an IRS draft's cover sheet shifts nothing.
- **B, the label anchor** (`taxfill_core.anchor`, JK15) on both blanks: the printed line number beside the widget,
  its confidence tier, and the caption beside it.

The two readers of a blank (`repin_final.read_blank` for A, `packbuild.extract_fields` inside the anchor for B) both
index the widgets of one name in document order. The join between them is checked on every widget (same page, same
rectangle within 1 pt, same kind): any disagreement stops the run, because a silent mis-join would put one widget's
printed line beside another widget's binding. All 100 cached federal blanks of 2024-2026 join cleanly.

## The acceptance rule

A binding is accepted without review only when ALL of these hold:

1. its key is a printed line designator (`12`, `5a`, `line_7`, `3.col_b`: `anchor_benchmark.key_line`);
2. A found the widget **by name**, within `MOVE_LIMIT`, on the same relative page, with unchanged kind, `/MaxLen` and
   `/Ff` flags, and it is a text box (a checkbox or a radio button is never accepted);
3. B reads the **same** line at the top tier on the new blank (licensed for text boxes only), and B read that same
   line beside the prior widget on the prior blank (the prior binding itself is confirmed);
4. the caption B reads beside the widget is present on **both** blanks and identical after normalising case, spacing
   and runs of leader dots, digits kept. A line that kept its number but changed meaning (2026 Schedule 2 lines
   6-12, Form 8959 line 10, Schedule 8812 line 1 now citing line 11b) has a different caption; a caption missing on
   either side cannot prove that the meaning held. This is the caption B reads beside the box, which for a caption
   wrapped over several printed lines may be only part of it (see the limits below);
5. the new caption is not "Reserved for future use";
6. the key is not year-keyed (`h.2025` rolls to `h.2026`, and is always reviewed), and no other reason was raised.
   Every year from 10 years back to the form year rolls: Form 8843 lines 7 and 11 list six years, and all six
   columns roll (`7.2019`..`7.2024` -> `7.2020`..`7.2025`).

Everything else is carried as a proposal with a review item, most dangerous first:

| risk | raised by |
|---|---|
| critical | a lost binding (no widget found); a reused name; a kind change; a changed or unreadable caption; B reading another line; a missing `on_state` on the new widget; a reserved caption; a relation naming a line whose binding was lost; a renamed AcroForm root; no `--source-url` |
| high | a checkbox; a position-only match; a `/MaxLen` or `/Ff` change; B on the prior blank not confirming the prior binding; a new widget no binding reaches; a relation naming a line not accepted; a key list (`identity_fields`, `identity_per_person`, `identity_excluded_lines`, `standalone_only_lines`) naming a key the draft does not bind; an IRS draft whose footer stamp was not read |
| medium | a key with no designator (names, SSNs, addresses); B below the top tier; a cross-form rule; a dropped `mirror_urls` |
| low | every other top-level block carried from the prior pack (`signature`, `mailing`, `identity_fields`, ...) |

Within critical, items are split by **basis** (a column of `review.md`, a key of `review.json`) and sorted with
`change` first: `change` is evidence that the binding changed (a different caption, B reading another line, a
reserved caption, a missing `on_state`, a reused or lost name, a kind change); `unconfirmed` is critical only
because nothing confirms the binding held (a caption unreadable on one or both blanks, or a caption that differs
only in its printed designator, as 2026 Form 1040 line 1f's "... line 31 f" -> "... line 31 1 f"). Both stay
critical: in the 2024 -> 2025 backtest the `unconfirmed` proposals were still wrong 32% of the time.

A relation is carried without review only when every line it names was accepted; a `sum(1a..1h)` range names every
member (as the verifier expands it) and, to be safe, every key the prior pack lists between its two ends. A lost
binding's item names the new-blank widgets beside which B reads that line, as a hint.

## Safety

- It writes only into `--out`, which must be new or empty. It refuses any `--out` with a path component named
  `formpacks`, `knowledge` or `packages` in **any letter case** (macOS volumes are usually case-insensitive, so
  `FORMPACKS/` is `formpacks/`), which covers every checkout, sibling worktree and data root, not only the one the
  script runs from; and any path inside the same directory (device and inode) as this repo's trees or the data root
  `taxfill_core.datadir` resolves (`$TAXFILL_DATA_DIR`). Each output file is created exclusively, so a file that
  appears after the check is never overwritten. It never writes anywhere else, and it only reads the prior pack.
- `draft_pack.yaml` starts with a `# ROLLOVER DRAFT — NOT A FORM PACK` header and carries a `rollover_draft:` block,
  which `load_pack` refuses (the schema forbids unknown keys). Before writing, the script checks that the draft reads
  back as the YAML it means (the fields and every header value) and that the schema refuses it for that block. Every
  binding a person must check carries `# REVIEW Rnnn`; a lost one is a `# LOST <key> (prior <key>): no widget
  found` comment.
- Deleting only the header and the block gives a file `load_pack` accepts, review markers and all, so the markers are
  what guard promotion: `test_no_rollover_draft_is_under_formpacks` fails if any file under `formpacks/` still says
  `rollover_draft` or `ROLLOVER DRAFT`, or carries a `# REVIEW Rnnn` marker, a `# LOST ... no widget found` marker,
  the `auto: carry-forward + label anchor` note, or a `review.md` title (`Rollover review:`).
- To promote a draft: work `review.md` top-down, resolve and remove every `# REVIEW` and `# LOST` marker (and the
  `auto:` notes), delete the header and the `rollover_draft` block, move the file to
  `formpacks/<jurisdiction>/<year>/<form>/pack.yaml`, and then follow [CONTRIBUTING-PACKS.md](CONTRIBUTING-PACKS.md)
  from Step 3 (the label-adjacency gate, the audit and the golden test all still apply).
- Outputs are byte-identical across runs: no clock, everything sorted, and the inputs' and the script's sha256
  recorded in the header.

## How to run

```sh
export TAXFILL_BLANKS_CACHE=...   # the blank cache that holds the pinned prior blank
# a real rollover: the new blank is a local file you downloaded from irs.gov and checked yourself
uv run python scripts/rollover_draft.py --prior federal/2026/f8995 --new-blank ~/Downloads/f8995--2027.pdf \
    --source-url https://www.irs.gov/pub/irs-prior/f8995--2027.pdf --out /tmp/rollover/f8995
# a backtest: the hand-made next-year pack is the truth, and its pinned blank is the new blank
uv run python scripts/rollover_draft.py --prior federal/2025/sched_2 --truth federal/2026/sched_2 --out /tmp/bt/sched_2
```

It writes `draft_pack.yaml`, `review.md` / `review.json` (the items), `evidence.json` (per widget of the new blank:
what A and B saw, and the decision) and, in a backtest, `truth.json`. Nothing is downloaded; `--prior-blank` overrides
the cache lookup. A backtest over a whole year is a shell loop over `formpacks/federal/<year>/*`.

## The 2026-12-17 backtest

Every federal pack present in both years: 35 forms for 2024 -> 2025 (all but FinCEN 114, which has no pack) and 36
for 2025 -> 2026. **Skipped: 2026 Schedule A and Form 4868**, which were then pinned to IRS drafts whose
`irs-dft` URL had come to serve a different file (sha256 `cb9d9e8d...` and `e8a27f83...`, not the pinned digests;
re-checked after the review fixes, same result), so their truth blanks could not be obtained. They needed JT6's
re-pin, not a change here (done since: both on 2026-12-21, Form 4868 to its final on 2026-12-23). The other 56 blanks
missing from the cache were downloaded from their pinned irs.gov URLs, checked against the packs' sha256 and seeded.

| rollover | forms | bindings | auto-accepted | wrong auto-accepts | review items (critical / high / medium / low) | lost bindings | new widgets | relations open |
|---|---|---|---|---|---|---|---|---|
| 2024 -> 2025 | 35 | 2,799 | 277 (9.9%) | **0** | 3,505 (1,570 / 1,177 / 659 / 99) | 445 | 591 | 242 of 287 |
| 2025 -> 2026 | 36 | 3,042 | 162 (5.3%) | **0** | 4,526 (2,113 / 1,861 / 451 / 101) | 749 | 1,135 | 355 of 385 |

(Re-run after the review fixes; two runs byte-identical. The auto-accepts did not move. Critical rose from 1,467 and
2,012: 103 and 101 relations that name a lost line moved up from high. 7 key-list blocks naming a lost key moved
from low to high.)

- **Proposals** (carried, not accepted): 2,077 in 2024 -> 2025, of which 397 bind a key the truth puts elsewhere; 2,131
  in 2025 -> 2026, of which 348 do (350 before Form 8843's oldest year column rolled). Every one of them carries a
  review item, and every wrong one is critical. Scored independently from the YAML (each proposal by its most
  severe item):

  | rollover | critical, basis `change` | critical, basis `unconfirmed` | high | medium |
  |---|---|---|---|---|
  | 2024 -> 2025 | 475, 220 wrong (46%) | 545, 177 wrong (32%) | 443, 0 wrong | 614, 0 wrong |
  | 2025 -> 2026 | 646, 314 wrong (49%) | 617, 34 wrong (6%) | 469, 0 wrong | 399, 0 wrong |
- **Designators:** 1,120 of 2,799 and 1,174 of 3,042 bindings have a printed line designator; 60.0% and 61.4% have
  none (names, SSNs, addresses, checkboxes, table cells) and can never be accepted.
- **Every known change lands in review, none in auto:** 2026 Schedule 2 lines 6-12 and Form 8959 lines 10 and 15
  (lost or critical), Schedule 8812 line 1 (caption now cites 11b: critical), Form 5329 `f3_8`..`f3_13` (reused
  preparer names: lost, or critical on a changed caption), Form 1040 `c1_8` filing status (on-state renumbered:
  critical), Schedule 3 5b and Form 8962 27/28 (reserved: critical or lost), Schedule OI `h.2023`..`h.2025` and
  Form 8843 `4a.<year>` (rolled, reviewed), Schedule OI's date boxes (`/MaxLen` 8 -> 10: reviewed).
- **Real-data structure cases exercised:** renamed roots (2025 Schedule 1 `form1[0]` -> `topmostSubform[0]`,
  Schedule A the reverse), IRS draft cover sheets (2026 Forms 1040-X, 2210, 8949, 8995, Schedule A (1040-NR):
  page shift 1, `draft_created` read from the footer and equal to the hand-made pack's, 1040-X's `signature.page`
  2 -> 3 as in the hand-made pack), and Form 1040-ES (first widget page moves by 4).

**Independent re-check.** A separate scratch audit that shares no code with the script re-read the 439 auto-accepts
from the `draft_pack.yaml` text: it compared each against the hand-made pack via `load_pack` (0 wrong), found the
widget via `packbuild.extract_fields` (439 of 439 present, all text boxes) and read the text printed in the widget's
row with pypdfium2's bounded text, not the anchor (439 of 439 rows print the line number; 438 of 439 rows read the
same on both blanks; the one exception, 2026 Form 2210 line 2, differs only by a DRAFT-banner glyph and its caption
is unchanged). It also found 525 truth bindings whose widget the prior pack bound under another key (reused or
repurposed widgets); none was auto-accepted.

**Bugs the backtest found and fixed** (2026-12-17): a renamed AcroForm root lost every binding (root now carried by
relative name, with a critical item); `draft_pack.yaml` was not valid YAML (a scalar dumped with a `...`
document-end marker); a missing `on_state` on the new widget raised nothing when the new widget had no states; an
`on_state` absent from the prior blank silently fell back to the first widget; relations missed the members of
`sum(a..b)` ranges (and the range's right end); `source_status: draft` was written for final blanks (and without
`draft_created`); prior-blank `mirror_urls` were carried; `signature.page` ignored a cover-sheet shift; a flat root
(`""`) qualified names as `.f1`. The rule was made stricter in three places: position matches, checkboxes and an
unconfirmed prior binding are now explicit refusals. Before the fixes the same backtest auto-accepted 265 and 162
bindings, also with 0 wrong.

## Honest limits

- **The truth is not independent.** Many 2025 packs were ported from their 2023 packs by the same process, and
  several 2026 packs were checked with the same label anchor (the JK10 gate), so a mistake shared by the prior pack,
  the truth pack and the anchor is invisible here. "0 wrong" means 0 disagreements with the hand-made packs.
- **The anchor was tuned on the 2026 blanks**: JK15's DEV / TEST sets (knowledge/anchor/selection.yaml) take 26
  federal families from their 2026 packs, so B's precision on the 2026 side is optimistic; the 2024 -> 2025 side is
  the fairer estimate.
- **Low automation.** About 60% of bindings carry no designator and are never accepted; of the rest, 25% (2025) and
  14% (2026) were accepted. The value is the ranked review list and the evidence, not automation: a person still
  reads every new face.
- The caption is what the anchor reads beside the box (its row label); a meaning change printed elsewhere (a
  column heading, the instructions) is not seen. Nor is one in the part of a **wrapped caption** the anchor does
  not read: 2024 -> 2025 Form 5329 line 41 was accepted while its full printed caption changed from "December 31,
  2024 (including 2024 contributions made in 2025)" to the 2025 years (an independent full-row read showed it; the
  anchor's caption held only the unchanged part). That accept is right (the normal year roll), but caption
  identity covers only what the anchor reads. Federal packs only: no state pack has been backtested.
- `MOVE_LIMIT` (12 pt) and the relation rule were set from this backtest, not from an independent set.
