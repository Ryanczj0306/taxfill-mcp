## Summary

<!-- What does this PR change, and why? Link related issues. -->

## Checklist

- [ ] Tests pass locally (`uv run python -m pytest -m "not network" -n auto`), `uvx ruff check .` is clean, and new behavior is covered by tests (after adding tests: `uv run python scripts/sync_test_count.py --write`)
- [ ] **No real taxpayer data anywhere** — tests, evals, fixtures, examples, screenshots and pasted logs use synthetic identities only (fictitious names, SSNs in `999-88-xxxx`, "Example ..." employers); no `taxfill doctor --clients` output (it holds your home-folder path)
- [ ] All content is in English (code, comments, docs, examples)
- [ ] **Bug fix?** Added an entry to `knowledge/pitfalls.yaml` **plus a regression test** (and an intake-question fix if the bug traces to an intake answer) — CI fails if a pitfall lacks a test (`packages/core/tests/test_pitfall_coverage.py`)
- [ ] **New knowledge topic or position-relevant rule?** Added a backing entry in `knowledge/sources.yaml` (official .gov `url`, `answers`, `cadence`; state topics regenerate `knowledge/sources_states.yaml` via `scripts/assemble_state_sources.py`) — no topic without a source
- [ ] **Form pack added/changed?** `source_url` points to the official .gov PDF and `pdf_sha256` matches it; **no blank PDFs committed** (they are fetched at runtime and checksum-verified)
- [ ] No numbers hardcoded that lack final IRS guidance (store the lookup path; track via `effective_law_changes` status)
- [ ] Does not weaken the safety framing: no e-filing, not tax advice, output is a review draft the human reviews, signs, and files

## Notes for reviewers

<!-- Anything that needs extra scrutiny? Sources consulted? -->
