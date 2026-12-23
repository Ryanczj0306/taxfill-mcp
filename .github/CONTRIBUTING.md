# Contributing to taxfill-mcp

Thanks for your interest in contributing! taxfill-mcp is an open-source (MIT) execution
layer for AI tax prep: guided intake, deterministic form filling, mandatory verification,
and file-and-pay instructions, consumable by any MCP client.

**Project status:** pre-release. Everything runs today from a source checkout (see the
[README quickstart](../README.md#quickstart)); nothing is published to PyPI yet. The design spec is
[docs/dev/DEV_PLAN.md](../docs/dev/DEV_PLAN.md), and the remaining work is planned in
[docs/dev/ROADMAP.md](../docs/dev/ROADMAP.md).

A few ground rules up front:

- **Repo language is English only** — code, docs, comments, examples, commit messages.
  (Community translations of user-facing docs, like [`README.zh-CN.md`](../README.zh-CN.md), are welcome.)
- **This project is not tax advice and not a tax preparer.** It produces a review
  draft; the human reviews, signs, and files on paper. There is no e-filing, by design.
  Contributions must never weaken this framing.
- **Privacy is a feature:** 100% local, no telemetry, the only outbound traffic is
  downloading blank forms from the tax agencies' own sites (or, when a state site blocks scripted downloads, an exact Internet Archive copy of that same URL), checksum-verified either way for a form with a pack (a form with no pack has its checksum recorded, not pinned).
- Be kind. Reviews focus on correctness and data quality, not on people.

## Your first contribution

A path from a fresh clone to a pull request, with synthetic data only:

1. **Set up:**
   ```bash
   git clone https://github.com/Ryanczj0306/taxfill-mcp
   cd taxfill-mcp
   uv sync
   ```
2. **Check your setup:** `uv run taxfill doctor`. It runs offline and reads nothing about you; no line should read
   `[FAIL]` (`[warn]` and `[info]` lines are fine; a `[FAIL]` prints its fix under it), and the last line says
   `Result: ready`. Stuck? Open an issue with its `--json` output.
3. **See it work:** `uv run taxfill demo` runs a fictitious taxpayer through the real tools and exits 0 when every
   expected result holds (`--list` shows the other scenarios); `uv run taxfill demo --steps` prints each step as a
   ready `uv run taxfill call …` command you can rerun in the checkout.
4. **Run one focused test** before you change anything:
   ```bash
   uv run python -m pytest -m "not network" -p no:cacheprovider packages/mcp-server/tests/test_cli.py
   ```
5. **Pick a starter task** (one pull request each):
   - a docs or troubleshooting fix: a step that confused you is worth fixing (docs/USER_GUIDE.md, "Troubleshooting");
   - a translation of a user-facing doc, next to the English one with a language suffix.
     [`README.zh-CN.md`](../README.zh-CN.md) is the model: the same commands, no counts (nothing keeps a translated
     count current), links to the English docs. `docs/INTAKE_WORKSHEET.zh-CN.md` is generated from
     `taxfill_core.worksheet`: change that module, not the file;
   - a new synthetic example for `taxfill demo`: one JSON file under
     `packages/mcp-server/src/taxfill_mcp/examples/` plus its entry in [docs/EXAMPLES.md](../docs/EXAMPLES.md);
   - an eval scenario in `packages/core/tests/evals/test_scenarios.py`: a synthetic taxpayer and the behaviour the
     engine must show for it ([the evals README](../packages/core/tests/evals/README.md));
   - a regression test for an entry in `knowledge/pitfalls.yaml` (see [the pitfall rule](#the-pitfall-rule-every-bug-fix)).
6. **Synthetic data only** ([the PII rule](#pii-rule-hard-rule)): fictitious names, SSNs in the never-issued
   `999-88-xxxx` range, "Example ..." employers, payers and brokerages. Never a real document, a screenshot of one,
   or your own numbers — not in code, tests, issues or pull requests.
7. **Keep the quoted numbers true.** After adding tests, run `uv run python scripts/sync_test_count.py --write`;
   after adding a tool, a calc op or a form pack, `uv run python scripts/sync_doc_counts.py --write`. CI runs both
   with `--check`.
8. **Run what CI runs** — the full offline suite and the linter:
   ```bash
   uv run python -m pytest -m "not network" -n auto
   uvx ruff check .
   ```
   For a change to the web app's page, also `(cd packages/web/frontend && npm ci && npm run build && npm test)`; CI adds
   its [browser tests](../packages/web/frontend/README.md).
9. **Open the pull request** and work through the [template](PULL_REQUEST_TEMPLATE.md)'s checklist. A bug fix
   also needs its pitfall entry and regression test (below).

## Ways to contribute (ordered by leverage)

1. **Form packs** — new forms or new tax years (`formpacks/`). Each pack is pure data;
   the engine is form- and jurisdiction-agnostic, so a new pack extends coverage with
   zero engine changes. Highest-impact contribution.
2. **State knowledge packs** — thresholds, residency rules, credits, treaty
   conformity, payment portals, mailing addresses for a state
   (`knowledge/states/<st>/<year>.yaml`, a citation on every block; then regenerate
   `knowledge/sources_states.yaml` with `scripts/assemble_state_sources.py`).
3. **Pitfall reports from real filings** — a bug or near-miss you hit while actually
   filing is gold. Report it (redact all PII); it becomes a permanent verifier rule,
   a regression test, and often an intake-question fix.
4. **Eval scenarios** — synthetic taxpayer scenarios with expected line values
   (`packages/core/tests/evals/`). These keep agents honest across releases.
5. **Docs and translations** — README improvements, troubleshooting entries,
   community translations of user-facing docs.

## Authoring a form pack

Form packs live at `formpacks/<jurisdiction>/<year>/<form>/pack.yaml`. Federal and
state forms use the **same schema** — see [docs/dev/DEV_PLAN.md §5](../docs/dev/DEV_PLAN.md) for
the authoritative spec. Annotated example:

```yaml
form: 1040-NR
jurisdiction: federal            # or: states/ca
tax_year: 2022
source_url: https://www.irs.gov/pub/irs-prior/f1040nr--2022.pdf
pdf_sha256: "..."                # checksum of the official blank PDF
acroform_root: "topmostSubform[0]"   # varies per form (Sched OI: form1040-NR[0])
fields:
  - line: "identifying_number"   # logical line name agents fill against
    field: "Page1[0].f1_7[0]"    # AcroForm field path under acroform_root
    type: text
    maxlen: 9
    comb: true                   # comb cells take digits only
    format: ssn_digits_only      # dashes overflow comb cells (pitfall P-001); an 11-cell comb whose printed face
                                 # puts dashes in cells 4 and 7 is ssn_dash_cells instead (formpacks/CONVENTIONS.md,
                                 # "Comb boxes and their printed separators")
  - line: "filing_status.single"
    field: "Page1[0].c1_1[0]"
    type: checkbox
    on_state: "/1"               # the widget's actual "on" export value
  - line: "1a"
    field: "Page1[0].f1_28[0]"
    type: money
relations:                       # math enforced by the verifier
  - "1z == sum(1a..1h)"
  - "11 == 9 - 10"
cross_form:                      # consistency across forms in one filing
  - "1k == sched_oi.L1e"
  - "8 == sched_1.10"
identity_fields: [name, identifying_number, mailing_address]  # must match across the filing
signature: { page: 2, standalone_only: false }  # e.g. 8843: sign only when filed alone
mailing:
  no_payment: "Department of the Treasury, IRS, Austin, TX 73301-0215"
  with_payment: "IRS, P.O. Box 1303, Charlotte, NC 28201-1303"
  verify_url: "https://www.irs.gov/filing/..."
```

Pack-authoring checklist:

- **`source_url` + `pdf_sha256` are mandatory.** `source_url` must point to the
  official government URL (irs.gov, state DOR/FTB) for that exact form revision —
  use `irs.gov/pub/irs-prior/` for prior years. `pdf_sha256` is the checksum of
  that blank PDF.
- **Never commit blank PDFs.** Official PDFs are downloaded at runtime from their
  `source_url` and checksum-verified against `pdf_sha256` — they are never vendored
  in the repo. PRs containing form PDFs will be rejected.
- **Map every line you support** to its AcroForm field, with `type`
  (`text` / `checkbox` / `money`), and `maxlen` / `comb` / `format` where the form
  uses comb cells or constrained boxes. Checkboxes need the real `on_state` export
  value (set `/V` and widget `/AS`).
- **Encode the form's math as `relations`** and its links to other forms as
  `cross_form` — these are what the verifier enforces, so the more you encode,
  the safer every filing gets.
- **Declare `identity_fields`**, the **`signature`** location (and whether the form
  is signed only when filed standalone), and the **`mailing`** block with both
  with-payment and no-payment addresses plus an official `verify_url`.
- Add a golden-file test with a **synthetic** taxpayer (see Testing below).

## Knowledge packs and sources

Jurisdiction knowledge ships as data in `knowledge/`. Rules from
[docs/dev/DEV_PLAN.md §7](../docs/dev/DEV_PLAN.md):

- **No topic without a source.** Every topic in a knowledge pack — and anything a
  position decision can rely on — must be backed by an entry in
  `knowledge/sources.yaml` with `url` (official .gov source), `answers` (what
  questions it resolves), and `cadence` (when it updates). State sources are generated
  from each state pack's own citations into `knowledge/sources_states.yaml` by
  `scripts/assemble_state_sources.py` (CI fails when that file is stale).
- **A new state citation goes in two places** (TY2025 and later). Cite it inline on
  the block it backs, as always, AND add it to the pack's top-level `sources` table:
  the row for its (registry topic, url) gets the citation's `source` text as one more
  of its `descriptions`, or a new row `{id, topic, url, descriptions}` when the pair is
  new. The topic is the one the block maps to (`BLOCK_TO_TOPIC` in
  `taxfill_core.state_sources`, else `forms_and_instructions`). The registry is built
  from the table, so a citation outlives a block that is later dropped;
  `test_state_sources_table.py` fails when the table and the inline citations
  disagree. TY2023 / TY2024 packs have no table. Then regenerate
  `knowledge/sources_states.yaml` and check `test_state_source_routes.py`: a longer
  description can move where `get_sources` routes a query.
- **State knowledge schema v2 is for TY2026+ packs; TY2023-2025 stay v1 until JK26.**
  A pack that starts with `schema_version: 2` is the pointer-first shape
  (`taxfill_core/knowledge_v2.py`, whose docstring is the design). It cites by
  reference, never inline: a `SourceRef` is `{id, description, pinpoint}`, a `sources`
  row id, which of that row's descriptions it uses, and an optional page or section.
  New text is a `Quote` (`{quote, ref}`, verbatim, at most 400 characters) or a pointer.
  The treaty note and a credit's eligibility are quotes. A tax caveat is a quote or, for
  something the calc does not compute, `{not_modeled, ref}` (printed "Not modeled: ...",
  at most 200 characters, no figure: no dollar amount or percentage in signs or words
  ("$300", "USD 300", "300 dollars", "80%", "80 percent"), no separated number, decimal
  or bare number of four or more digits; a designator such as "Line 15b", "Form 8949" or
  "IT-201" is fine). The pack's own prose, `{text}`,
  is refused from TY2026: only a TY2025 conversion carries it, capped at 2,400
  characters and owned up to in a `gaps` entry with `about: migration`. Credits are
  `refundable` or `nonrefundable`, and `law_changes` needs `changes` or `checked`.
  A `SourceRef`'s description is an index, so append to a row's descriptions and
  never insert or reorder them. The blocks are
  typed and closed: `treaty`, `base_line` (the quoted line the computation starts from),
  `tax` (the v1 figures, with `caveats` in place of `notes`), `credits` (pointers, no
  amounts), `law_changes`, `convenience_rule`, `forms`, `logistics` (mailing, deadlines,
  payment, amended return), `gaps` (what the pack knowingly does not cover) and
  `sources`. `load_state_knowledge` reads both versions. It hands today's tools a v2
  pack as its v1 projection, which is why a v2 pack must give the same tool output as
  the v1 data it replaces. `load_state_knowledge_v2` returns the v2 model. v2 is refused
  for TY2023 and TY2024, which stay frozen in v1. `scripts/convert_state_pack_v2.py`
  converts a TY2025 v1 pack, and `test_state_knowledge_v2.py` holds four such
  conversions to the JK21 goldens byte for byte.
- **TY2026+ packs are written as v2 by `scripts/assemble_state_knowledge.py`**
  (Phase K JK25), which hands each state's cited fact set to
  `scripts/state_knowledge_v2_writer.py`:
  `uv run python scripts/assemble_state_knowledge.py --year 2026 --input facts.json
  [--tax-dir DIR] [--credits FILE]`. The input shape is in the writer's docstring: inline
  citations `{source, url, pinpoint}` (the writer builds the `sources` table from them,
  numbered per topic as JK20 does), quotes `{quote, citation}`, tax caveats as quotes or
  `{not_modeled, citation}`, credits as pointers. `--tax-dir` takes the tax-block
  workflow's verified JSON (its `notes` written as `caveats`) and `--credits` the credits
  research. The pack is written whole and gated (StateKnowledgeV2, the loader's v1
  projection, exact rates, the tax JSON's test vectors through `calc.state_tax`), so
  `assemble_state_tax_blocks.py`, `assemble_state_credits.py` and
  `hoist_state_sources.py` do not run after it (the first two refuse TY2026+). A v1
  field is refused with what to drop or reword: `residency_summary`,
  `filing_requirement_note` and `starts_from` (JK22 dropped those blocks; quote the
  starting line as `base_line`), `treaty_basis` and `tax.notes` (prose), a credit
  `amount` or `income_limit_<year>`. Then run `scripts/check_quotes.py --pack` on each
  new pack. TY2025 and earlier keep the v1 scripts, byte for byte.
- **Never hardcode numbers that lack final IRS guidance.** When a law is enacted but
  the IRS has not published final caps/phase-outs/form lines, the pack stores the
  *lookup path* (which source answers it), not a guessed number. Agents resolve it
  at runtime via the freshness protocol.
- **`effective_law_changes` lifecycle.** Enacted-law deltas relevant to a filing
  year live in `knowledge/<jurisdiction>/<year>.yaml`, each with a citation and a
  status that moves through `enacted` → `irs_guidance_pending` →
  `final_form_published`. Update the status (and only then any hardcoded numbers)
  as official guidance lands.
- **A quote is checked against its source** (Phase K JK23). `scripts/check_quotes.py`
  collects every quoted span ('...', "...", curly quotes) in the state packs' prose
  (`tax.notes`, credit eligibility, the other prose fields), every federal `form_lines`
  `printed` caption and every v2 `Quote`, reads each candidate source once (cached by
  url + sha256) and reports each span VERBATIM, MISMATCH (with the closest source passage
  and a class: wording, citation, punctuation, case) or UNCHECKED (with the reason: a host
  that refuses scripts, a quarantined URL, a garbled text layer). The weekly freshness
  workflow runs it in **report mode** (it never fails the job; the summary is in the run
  and the JSON report is an artifact). When you write a quote, run it on your pack:
  `uv run python scripts/check_quotes.py --pack knowledge/states/<st>/<year>.yaml`. **A MISMATCH is not fixed in place.** It goes to a
  JK27-style fix tranche that follows JS2c's procedure (docs/dev/HISTORY.md, "JS2c"):
  re-read the span at the pack's own cited source; restore the source's exact words (or
  drop the quote marks where the text is the pack's own summary); fix the citation for a
  `citation`-class span; record what the source prints in the commit; regenerate
  `knowledge/sources_states.yaml` and the JK21 goldens if output moved. JK26 turns on
  `--strict` (any MISMATCH fails) once the TY2025 packs are migrated.
- Blogs and forum posts are never authority — at most a lead to a .gov citation.

## The pitfall rule (every bug fix)

Per [docs/dev/DEV_PLAN.md §10](../docs/dev/DEV_PLAN.md), every bug found compounds
into permanent protection. **Every bug-fix PR must include:**

1. An entry in `knowledge/pitfalls.yaml` (id, incident description with PII redacted,
   permanent countermeasure);
2. A **regression test** covering it — CI fails if a pitfall lacks one:
   `packages/core/tests/test_pitfall_coverage.py` requires every `knowledge/pitfalls.yaml` id to
   appear in at least one test file (a deferral must be allowlisted there with its reason);
3. Where applicable, an **intake-question fix** (if the bug traces back to a question
   users predictably answer wrong, fix the question's built-in disambiguation too).

This is enforced by the PR template and by that CI gate — not on the honor system.

## Development setup

The packages are not on PyPI yet, but local development works today:

```bash
git clone https://github.com/Ryanczj0306/taxfill-mcp
cd taxfill-mcp
uv sync                                        # install dependencies
uv run python -m pytest -m "not network" -n auto   # the offline suite CI runs on every push
uv run python -m pytest -m network -n auto         # the live-.gov layer (the weekly freshness job)
```

The repo layout is sketched in [docs/README.md](../docs/README.md#repository-layout); the architecture
and milestones are in [docs/dev/DEV_PLAN.md](../docs/dev/DEV_PLAN.md) — read it before making non-trivial
changes; it is the single source of truth for the design.

## Testing

- Golden round trips fill every pack from synthetic values, re-read every field and run the
  verifier (assertions, relations, the clipping scan, the checkbox audit). There are NO render
  snapshot or perceptual-hash tests: visual review is the agent's `render_form` pass.
- Pack schema validation and the repo-wide pack invariants run in CI on every push.
- The CI environment is pinned, not floating (`.github/workflows/*.yml`): every job runs on
  `ubuntu-24.04` (never the floating `latest` image, which moves under the suite), every action
  is pinned to a commit SHA with the release tag in a trailing comment, and `astral-sh/setup-uv`
  installs one named uv version. Dependabot (`.github/dependabot.yml`) proposes the bumps
  weekly; review them like any other PR and let the suite rerun before merging.
- Freshness runs WEEKLY (`.github/workflows/freshness.yml`, Mondays, plus on demand): it
  re-fetches the official sources, blanks and addresses, and a red opens a `freshness red`
  issue; known reds wait in `scripts/freshness_quarantine.yaml` with an expiry. `finals.yml`
  watches for a planning year's final forms, and `check_watches.py` (same workflow) for the named JK8 triggers:
  weekly in October and November, daily from mid-December to March 15.
- Every pitfall in `knowledge/pitfalls.yaml` must have a regression test (the gate above).
- After adding tests, run `uv run python scripts/sync_test_count.py --write` so README and the
  ROADMAP carry the real count.

## PII rule (hard rule)

**Never commit real taxpayer data.** No real names, SSNs/ITINs, addresses, account
numbers, or document scans — anywhere, including tests, evals, fixtures, golden
files, issue reports, and screenshots. All test and eval data uses **synthetic
identities only**. If you are reporting a pitfall from a real filing, redact every
identifying detail first.

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](../LICENSE).
