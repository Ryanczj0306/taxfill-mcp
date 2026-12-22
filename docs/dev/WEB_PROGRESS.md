# TaxFill web: progress

Resume here. Decisions: [ADR-0003](adr/ADR-0003-local-web.md). Branch: `feat/taxfill-web`. Local commits only: pushing,
publishing, issues and signing certificates wait for the user. Synthetic data only. A phase starts only after the gate
of the phase before it has passed.

| Phase | Content | State |
|---|---|---|
| P0 | Workspace hardening, shared `service.py` | **passed 2026-12-21** |
| P1 | `taxfill web`, security layer, home, zh / en, practice run | **passed 2026-12-21** |
| P2 | Identity questionnaire, document entry, saved progress | **passed 2026-12-22** |
| P3a | Checkup: right form, W-2 match, FICA, deadlines | in progress |
| P3b | Checkup: exact recompute, one return type at a time | in progress |
| P3c | Checkup: reasons, sources, amendment drafts | not started |
| P4 | Form review with highlights, confirmation, export | not started |
| P5 | Clean install, Mac app | not started |
| State | TY2026 VA, NJ, AZ (after P2, own worktree) | not started |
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
