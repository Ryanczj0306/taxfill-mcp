# TaxFill web: progress

The state of the local web app, phase by phase. Decisions: [ADR-0003](adr/ADR-0003-local-web.md). Every person in the tests
is invented. A phase starts only after the gate of the phase before it has passed.

| Phase | Content | State |
|---|---|---|
| P0 | Workspace hardening, shared `service.py` | **passed 2026-12-21** |
| P1 | `taxfill web`, security layer, home, zh / en, practice run | **passed 2026-12-21** |
| P2 | Identity questionnaire, document entry, saved progress | **passed 2026-12-22** |
| P3a | Checkup: right form, W-2 match, FICA, deadlines | **passed 2026-12-23** |
| P3b | Checkup: exact recompute, one return type at a time | **passed 2026-12-23** |
| P3c | Checkup: reasons, sources, amendment drafts | **passed 2026-12-23** |
| P4 | Form review with highlights, confirmation, export | **passed 2026-12-26** |
| P5 | Clean install, Mac app | passed 2026-12-26; the visible window has not been looked at by a person |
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

- **2026-12-21, P0 passed.** Offline suite: 14,326 passed, 138 skipped, 2 expected
  failures, 0 failed (14,466 collected). The skips need a blank PDF that was not in the local cache, or tesseract.
  Both golden checks byte-identical (41 pack-path, 127 state-knowledge). Ruff clean. The network tests were not run.
- **2026-12-21, P1 passed.** Offline suite: 14,589 passed, 138 skipped, 2 expected failures, 0 failed. Both golden checks
  identical; ruff, tsc, 36 Vitest and 17 Playwright tests pass. Forged Host, cross-site writes, missing, wrong and
  replayed tokens and path traversal are refused. A browser walk in zh and en made no request off this computer and
  logged no error. An independent review of P0 and P1 confirmed 27 findings; 26 are fixed. Open: `os.replace` on Windows
  is tested by simulation only. Not tested: Windows, browsers other than Chromium, a real screen reader. The workflow
  changes have not run on GitHub.
- **Before a first release:** `taxfill-web` needs its own PyPI Trusted Publisher.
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
- **2026-12-22, state lane passed** (merged from `feat/state-ty2026`): VA 760, NJ-1040, AZ 140 for 2026, each checked box by
  box a second time, independently. 15,881 offline tests, 0 failed; earlier output identical. Fill refuses until federal 2026 is
  filing-grade; then re-check the three blanks for re-issues. No 2026 nonresident or part-year packs. IL 2025 still
  points at a rotating address because no stable copy is posted yet.
- **2026-12-23, accuracy first:** a wrong figure found in an existing tool is corrected at once, with an official source,
  an independent check and a commit of its own, also during the output freeze (KG8 allows fixes to wrong values).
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
- **2026-12-23, federal 2026:** Form 4868's final posted, and its pack is on it (rehearsal only, like the year). The
  other seven forms of the 2026-12-22 list still answer 404.
- **2026-12-23, on GitHub:** the branch is pushed and merged into `main` after its tests are green there: five jobs, among
  them the first runs on Linux. What did not hold there was repaired before the merge.
- **2026-12-23 and 24, corrected in the tools and the app, each with its official source:** who is paid the refunded part of the
  credits of 2026 (T.D. 10064, 91 FR 85190) and who may take the EIC and the child tax credit, in `estimate_refund`; the last row
  of the EIC Table for 2019 to 2026; the cents of a couple's excess Social Security tax; the box about the main home; itemized
  deductions beside a negative income; last days that a weekend, a notice or two months abroad move; two checks between forms
  that failed a correct Schedule A.
- **2026-12-24, the return calculator works 2026 as an estimate,** also from a pay stub before the Form W-2 comes. 32 people were
  worked by hand from the 2026 forms and drafts first. Three independent checks; their findings are fixed. TY2026 stays
  planning-only: Schedule A, Schedule A (Form 1040-NR), Schedule 3-A, Form 8949 and the instructions are still drafts.
- **2026-12-24, P4 built and joined:** the forms of a 2025 return, new or amended, beside the explanation of every amount;
  confirmation item by item; the export; the steps after it. Seven stories run in both languages in Chromium and WebKit.
- **2026-12-24 and 25, more corrected figures, on `main`:** the whole official family tests, a head of household beside a
  nonresident spouse, the EIC of a child who supports themself or has no U.S. status, and `estimate_refund` for families,
  nonresidents, older and blind filers. Each has its source, a test and an independent check on people worked by hand.
- **Decision, the Code before the form's words:** for a head of household whose nonresident spouse lives at home, the limits
  "for married people" stay (IRC 2(b)(2)(B) lifts the marriage for the filing status only). A note names the form's amount.
- **2026-12-26, P4 passed.** Reviews before the gate had 112 findings, all fixed. The gate, by people who had not built it:
  2,894 of 2,894 places of 2025 and 2026 lie on their box of the official blank; 16 new people were worked by hand first, and
  528 amounts, 4 counts, 143 texts and 167 boxes read back from their PDFs equal the page. Nothing of 2026, no comparison and
  no unfinished return left without its stamp. 86 earlier findings were tried again: 84 hold, two in part. New: an exported
  PDF was still to be mailed after the return had changed (now called out of date everywhere), and 12 small ones.
- **2026-12-26, a date stopped before it reached `main`:** June 15 for a nonresident without wages was first taken from "no Form
  W-2". A second reader showed that it also met people with a job whose W-2 never came, with a First-Year Choice, or with
  tips: their day is April 15. June 15 now needs a "no" to the job itself; whatever is open shows April 15.
- **Tests at that point:** 21,922 offline, 0 failed, 31 skipped; 665 Vitest; Playwright in Chromium and WebKit; both golden
  checks identical. The 3,774 network tests were not run.
- **Open from P4:** no Form 1040-V, Schedule EIC or Form 2120 is made; Form 8843 alone comes later; Form 8995 stops for 2026;
  an amended return for a year with two residencies is not covered; about 1,300 rarely used places were seen only with made-up
  filling; no real screen reader, printer or Safari itself.
- **2026-12-26, federal 2026:** twelve documents still answer 404, among them 1040-X, 2210, 8949, 8995 and the instructions.
- **2026-12-26, P5 passed.** Three reviews had 19 findings, all fixed. The gate, by somebody who had not built it: from the dmg
  alone, in a sandbox without developer tools and with a new home, the app starts, works, quits and is removed. A made-up F-1
  student went from the questions to a 9-page PDF (1,525 refunded, 325 right, 1,200 to give back, worked by hand too), in
  Playwright's WebKit on the service inside the app. After that the last fix of P4 was merged and the app was built again; its 23
  tests pass on the new dmg.
- **Tests at that point:** 21,947 offline, 0 failed; 674 Vitest; 17 of the shell; both golden checks identical. The network tests
  ran before the last merge: 0 failed.
- **Open from P5:** nobody has looked at the visible window, menus, dialogs, print sheet, Finder or a dropped file; opening a
  downloaded copy past Gatekeeper; another Mac, an older macOS. Windows has a build flow only: not verified. No certificate, not
  notarized.
- **2026-12-26, the joint return by choice (IRC 6013(g) and (h)) passed.** 27 couples were worked by hand from the official texts
  before the program was run: every amount that it gives is equal, and what it cannot work it refuses with the reason. Five rounds
  of checks by people who had not built it. The heaviest findings, all repaired: a death in the year; reasons on the page that
  belonged to the other way; the last day for a joint return after a separate one (April 15, three years on, without any
  extension); the second election of Form 8960 without its condition; a joint return sent before the day test was met, which passed
  as good from December 31 of the next year on. The last one was also on `main` for one person's First-Year Choice.
- **Tests at that point:** 22,297 offline, 0 failed, 31 skipped; 706 Vitest; 212 Playwright in Chromium and WebKit; both golden
  checks identical. The network tests were not run.
- **Open from the joint choice:** a death in the year, foreign tax on pay (Forms 1116, 2555) and a treaty residence abroad are
  refused. The First-Year Choice of 2026 is not worked out. A notice of deficiency is not asked about.
- **One browser test failed once on GitHub, not explained:** WebKit, "FAMILY: a draft with places left open", waiting for "Saved on
  this computer". 176 runs here did not repeat it, the rerun passed. CI now prints what the page showed.
- **2026-12-27, shares from an employer and interest from banks abroad passed.** Rules and cases were written from the official
  texts before any code and worked again by a second person. Both parts then went through repair and a look by somebody new until
  nobody found a wrong tax from true answers: eight looks at the shares, six at the interest, one at both joined. Most findings
  about shares were wash sales: which new shares take a loss, and a loss that the broker had already put into the cost. In the last
  looks, 1,000 invented people with shares (924 the same gain, 64 stopped with a reason, 12 with a long-term gain taken as
  short-term, which can only make the tax too high) and 520 with accounts abroad (519 the same, one a dollar apart). Returns with
  neither part give the figures they gave before.
- **Open from these parts:** [WEB_LIMITS.md](WEB_LIMITS.md).
- **2026-12-27, why WebKit hung after many starts:** it is Playwright's WebKit (26.4, on a Mac), not the server. One browser stopped loading at
  about the 64th page that was opened in it one after another (somewhere from the 82nd to the 189th with a new browser context each time),
  with a plain Node server just as with TaxFill; no request reached the server any more. One page that loaded more than 6,000 times did not stop, and neither did a new browser for each start (144 and 197
  starts). So repeat tests in parts or with more workers. The Mac app keeps one page. Safari and the WebKit of macOS were not tried.
- **2026-12-27, a last round of small points passed.** A form named with another year than the tax year gets no address of either year; the missing
  mailing addresses of nonresident state returns of 2023 and 2024 were added from the states' own papers (Massachusetts, Colorado and Delaware
  still open: their sites refuse scripts); no joint return is offered once the time after a separate one is over; a stepparent without the child's
  parent on the return gets the benefits of the child only as far as the law gives them (IRC 152(c)(4), (d)(5) and (e), 21(e)(5)). Each correction
  was worked by hand by somebody who had not made it, or, for the last few, by the one who settled the check.
- **2026-12-29, state tax of California and New York for 2025.** Full-year residents with wages, interest and dividends only; everything else is
  refused with a reason. Technical choices: the calculators read a finished federal return and work out nothing federal; the answers are in a file
  of their own (`states.json`), so they make no federal form out of date; the law's figures are in `knowledge/state_returns/`, which no MCP tool
  reads (KG8); there is a stamped draft and no file to sign. Every row of the official tax tables (California 1,001, New York State and New York City
  1,302 each) was compared, and the hand cases stand beside the tests. The next states follow the same pattern: one module, one file of figures.
- **Open from state tax:** the credits with forms of their own, itemized deductions, part-year and nonresident returns, Form IT-2, 2026.
- **2026-12-31, the checkup comes first.** The owner found the app too much like any tax program, and agreed to put the check of a filed return
  first. The home page begins with it; a new return, an estimate, an amendment and the practice run stand below. In a checkup, and an
  amended return, the order is now: the return that was sent, what happened afterwards, the documents, the questions about the person, the
  calculator's questions, the results. The overview, the menu and the links from page to page (`next-part.tsx`) follow the same order, and each
  link leads to the first part that still lacks something. No route and no figure changed.
- **2026-12-31, countries and currencies are searched by typing** (`search-select.tsx`): the browser's own list cannot be searched in Chinese. Names in
  both languages, codes, pinyin for the common ones, and other names in use are found. China is called the same on every system.
- **2026-12-31, a typed amount could vanish.** Two browser tests failed on GitHub (WebKit) with box 2 of a W-2 empty. It was the app, not the test: React hears of an
  input twice and takes the value the second time; when an answer of the server drew the page in between, the old value was put back and nothing was
  noticed. `keep-input.ts` holds the value until React has it, for fields, lists and ticks. 1,250 forms filled by a test while the page was loading lost 19
  amounts before, 1,247 lost none after. The failure of the "FAMILY" test noted above may have been the same; that was not shown.
