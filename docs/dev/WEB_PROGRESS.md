# TaxFill web: progress

Resume here. Decisions: [ADR-0003](adr/ADR-0003-local-web.md). Branch: `feat/taxfill-web`. Since 2026-12-23 pushing and
merging into `main` are delegated, once every test passes; publishing to PyPI, version tags, issues and signing
certificates wait for the user. Synthetic data only. A phase starts only after the gate of the phase before it has passed.

| Phase | Content | State |
|---|---|---|
| P0 | Workspace hardening, shared `service.py` | **passed 2026-12-21** |
| P1 | `taxfill web`, security layer, home, zh / en, practice run | **passed 2026-12-21** |
| P2 | Identity questionnaire, document entry, saved progress | **passed 2026-12-22** |
| P3a | Checkup: right form, W-2 match, FICA, deadlines | **passed 2026-12-23** |
| P3b | Checkup: exact recompute, one return type at a time | **passed 2026-12-23** |
| P3c | Checkup: reasons, sources, amendment drafts | **passed 2026-12-23** |
| P4 | Form review with highlights, confirmation, export | core in progress |
| P5 | Clean install, Mac app | not started |
| State | TY2026 VA, NJ, AZ resident returns, planning-only | **passed 2026-12-22**, merged |
| Federal 2026 | Remaining finals; check at the start of each phase | waiting on the IRS |

## Gates

- **P0** full offline suite green; both golden checks byte-identical; crash and concurrent-write tests pass.
- **P1** forged Host, cross-site request, missing token and path traversal all refused; opens offline; no missing zh or
  en string; usable by keyboard.
- **P2** first F-1 entry in 2020, 2021 and 2022, Oct 1 H-1B change, STEM OPT, dual status and missing facts all give
  exactly the engine's answer; closing midway loses nothing.
- **P3** each return type has hand-worked expected values; $68,000 single, withholding corrected from $6,200 to $6,800,
  goes from $215 owed to $385 refunded; out-of-scope facts give no refund figure.
- **P4** highlight positions checked on screenshots for every form used; an exported PDF reads back as shown.
- **P5** the Mac package runs and uninstalls without developer tools; Windows is labelled unverified until tested.

## Log

- **2026-12-21, P0 passed** on `14883cb` plus the P0 change. Offline suite: 14,326 passed, 138 skipped, 2 expected
  failures, 0 failed (14,466 collected). The skips need a blank PDF that was not in the local cache, or tesseract.
  Both golden checks byte-identical (41 pack-path, 127 state-knowledge). Ruff clean. The network tests were not run.
- **2026-12-21, P1 passed.** Offline suite: 14,589 passed, 138 skipped, 2 expected failures, 0 failed. Both golden checks
  identical; ruff, tsc, 36 Vitest and 17 Playwright tests pass. Forged Host, cross-site writes, missing, wrong and
  replayed tokens and path traversal are refused. A browser walk in zh and en made no request off this computer and
  logged no error. An independent review of P0 and P1 confirmed 27 findings; 26 are fixed. Open: `os.replace` on Windows
  is tested by simulation only. Not tested: Windows, browsers other than Chromium, a real screen reader. The workflow
  changes have not run on GitHub.
- **For the user, before a first release:** `taxfill-web` needs its own PyPI Trusted Publisher.
- **2026-12-22, P2 passed.** Offline suite: 14,851 passed, 138 skipped, 2 expected failures, 0 failed. Both golden checks
  identical; 81 Vitest and 22 Playwright tests pass. A tax reviewer worked 54 fact patterns by hand from Pub. 519 before
  running the app: 46 matched, 7 of the 8 others were defects, now fixed. The largest was in the engine: days abroad
  between two visa periods could count as days in the US. 27 findings confirmed, 26 fixed. After the suite, one fix to
  the lock (macOS answers EINVAL for a folder being removed), with the web, MCP and workspace tests rerun.
- **Open from P2:** a W-2 holds one state line (the form says so); the MCP tools and the CLI reach only a year's own
  return, not a checkup or an amendment; a restored document draft can replace a version saved in another window.
- **2026-12-22, federal 2026:** Schedule A, 3-A, Schedule A (1040-NR), 1040-X, 2210, 4868, 8949, 8995, both instruction
  books and Pub. 501 are still not posted. TY2026 stays planning-only.
- **2026-12-22, P3 engine passed.** Offline suite: 15,795 collected, 0 failed, 140 skipped; both golden checks identical;
  ruff, tsc and 81 Vitest pass. 81 hand-worked cases in the repo; every one computes to its key or refuses. Corrected
  keys are recorded in their files. Random returns compared with separate programs: about 16,700 resident, 9,000
  nonresident and dual-status; what is left is $1 rounding or a different refusal. Three reviews' findings are fixed.
- **Open from the P3 engine:** a year of departure, Form 1042-S in a dual-status year and India's standard deduction in
  a change-of-status year refuse. No source settles the share of state tax tied to exempt pay, or whether OPT pay is
  student pay: both are the filer's position. While a First-Year Choice return has an open question, the checkup
  still compares its documents as if the year were nonresident. 2025 only; no OCR; Form 1040-SR is typed by hand.
- **2026-12-22, state lane passed** (merged from `feat/state-ty2026`): VA 760, NJ-1040, AZ 140 for 2026, each read box by
  box by a second reader. 15,881 offline tests, 0 failed; earlier output identical. Fill refuses until federal 2026 is
  filing-grade; then re-check the three blanks for re-issues. No 2026 nonresident or part-year packs. IL 2025 still
  points at a rotating address because no stable copy is posted yet.
- **2026-12-23, accuracy first (the user's decision):** a wrong figure found in an existing tool is corrected at once, with an
  official source, an independent check and a commit of its own, also during the output freeze (KG8 allows fixes to wrong
  values).
- **2026-12-23, P3 passed.** Offline suite: 16,684 tests, 0 failed, 121 skipped. Both golden checks identical; ruff, tsc,
  475 Vitest tests; 106 Playwright tests in Chromium and WebKit. The pages were reviewed twice: 38 findings, then 34, then
  46 when the repairs were checked; all are fixed but the rest of two. 170 fictional people were taken through the real
  pages in both languages: the figures equal the hand working or the difference is explained. Reading the year's rules
  with libyaml made an answer six times faster (0.55 s to 0.08 s of computing).
- **Open from P3:** gifts, deductible costs and the extension are asked in two places; at most four next steps are shown;
  the treaty claim of a green card holder who still studies is named, not computed. Not covered by design: a joint return
  when both spouses had filed, the spouse's own treaty claim, teachers' claims, Form 1042-S income code 16, the choice to be
  residents all year (IRC 6013), drafts for a dual-status year, state returns. Not settled by any source found: whether
  the IRS takes a First-Year Choice on a late return, and how state tax divides between taxed and exempt pay. Not tested:
  Safari itself, a real screen reader, zoom and print, scanned PDFs.
