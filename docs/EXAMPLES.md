# Examples you can run offline

Each example is a fictitious person whose return taxfill works through end to end, with the same tools an agent
calls in a real session. Run one from a source checkout:

```bash
uv run taxfill demo                          # the first scenario (w2-single)
uv run taxfill demo --scenario investor      # any scenario below, by its ID
```

The demo is safe to run anywhere:

- **Synthetic data only.** Every name, number, employer and address is made up: SSNs are in the never-issued
  999-88-xxxx range, and employers, payers and brokerages are "Example ..." businesses.
- **Offline.** Nothing is downloaded. A fill step runs only when the official blank form is already in your blank
  cache (any earlier real `fill_form`, or `taxfill seed-blank`, puts it there); otherwise the step is skipped and
  says so.
- **Your workspace is never touched.** Every tool that saves to a workspace gets a fresh temporary folder, deleted
  when the demo ends.
- **A review draft, not tax advice.** The figures below are what the tools compute for these made-up people. They
  are not advice for anyone's real return.

## Running an example

| Command | What it does |
|---|---|
| `taxfill demo --list` | List the scenarios (`--json` for a machine-readable list) |
| `taxfill demo --scenario <id>` | Run one: each step's tool and result, then every expected outcome below as `[ok]`, `[skip]` or `[MISMATCH]` |
| `taxfill demo --scenario <id> --steps` | Also print each step as a ready `taxfill call` command, to repeat it by hand |
| `taxfill demo --scenario <id> --keep` | Keep the temporary workspace and say where it is (the saved profile, `RECONCILIATION.md`, `CHECKLIST.md`, any filled draft) |
| `taxfill demo --scenario <id> --json` | The whole run as JSON: each step's arguments and result, each expected outcome and whether it held |

Exit codes: `0` every expected outcome held (a skipped step is not a failure), `1` an outcome did not hold or a tool
failed, `2` an unknown scenario ID. From a source checkout, put `uv run` in front of each command (`uv run` does
not put `taxfill` on your `PATH`); the lines `--steps` prints already start the way your install runs it:
`uv run taxfill` in the checkout, `uv run --project <checkout> taxfill` anywhere else.

In the tables, money is shown in whole dollars as the tools return it. A bottom line is positive for a refund and
negative for an amount owed; in an estimate's ledger, amounts that reduce income or tax are negative too.

## Scenarios

| ID | Who | What it shows |
|---|---|---|
| [`w2-single`](#w2-single-one-w-2-single-washington) | Single, one W-2, Washington | The whole guided flow on a refund, from the intake checklist to where to mail the return; with a cached blank, also the Form 1040 fill and the verify gate |
| [`f1-opt`](#f1-opt-f-1-student-on-opt-florida) | F-1 student on OPT, Florida | Residency from the visa timeline, settled, Form 1040-NR with Form 8843, OPT wages without social security and Medicare, a refused treaty benefit |
| [`opt-to-h1b`](#opt-to-h1b-f-1-opt-to-h-1b-on-october-1-texas) | F-1 OPT, then H-1B from October 1, Texas | A mid-year status change that stays a settled nonresident year, with FICA owed on the H-1B wages; with an incomplete visa history, an answer that is not settled, an intake that is not ready, and both readings priced |
| [`investor`](#investor-w-2-plus-a-brokerage-account-nevada) | Single, W-2 plus a brokerage account, Nevada | Form 8949, Schedules D and B, the capital gain in the estimate, the qualified dividend and capital gain tax worksheet |
| [`married`](#married-married-filing-jointly-two-w-2s-illinois) | Married couple, two W-2s, Illinois | A joint return, joint versus separate, the Illinois return, both signatures |
| [`amendment`](#amendment-an-amended-return-after-a-missed-form-1099-int-tennessee) | Single, one W-2, Tennessee; the original refund already paid | Form 1040-X from the original and the corrected Form 1040: the refund already received on line 18, the amount owed on line 20, the amended filing summary and where to mail it; with a cached blank, also the Form 1040-X fill and the verify gate |
| [`first-year-choice`](#first-year-choice-first-year-choice-and-a-dual-status-return-texas) | F-1 OPT, then H-1B from October 1, Texas; present all of 2026 | The First-Year Choice: pending until the 2026 test is met, then available from October 1 but never elected until asked; the STEM OPT control; the wage-only dual-status Form 1040 with its Form 1040-NR statement; with cached blanks, both fills and the pair's verify gate |
| [`amend-1040nr`](#amend-1040nr-wrong-form-a-form-1040-switched-to-form-1040-nr-texas) | F-1 student who filed Form 1040, Texas; the refund already paid | The paper Form 1040-X for a Form 1040-NR: identity and Part II only, the corrected Form 1040-NR marked "Amended", the comparison and payment reconciliation kept review-only, a refused standard deduction; with cached blanks, both fills and the verify gate |

Each scenario is one JSON file in
[`packages/mcp-server/src/taxfill_mcp/examples/`](../packages/mcp-server/src/taxfill_mcp/examples/) and one row and
section on this page; a test runs every scenario and holds every figure quoted here. To add one, copy a file, keep
the data synthetic, and add its row and section (the format is described at the top of
[`demo.py`](../packages/mcp-server/src/taxfill_mcp/demo.py)).

### `w2-single`: one W-2, single, Washington

Jordan Q. Taxpayer, a single software engineer in Washington with one W-2 from Example Tech Corp: the same
synthetic W-2 as [`docs/samples/`](samples/). The demo walks the guided flow: the intake checklist, reading the W-2
(an agent shows each box to the user to confirm), saving the profile, which states need a return, the estimate, the
standard deduction and the tax recomputed by `calc` with their citations, a recorded position, the reconciliation
files, the filing summary and where to mail the return.

| Expected outcome | Value |
|---|---|
| Intake complete (ready to fill) | yes |
| W-2 boxes left unread | (none) |
| Washington return needed | no |
| Adjusted gross income | $168,100 |
| Standard deduction (calc) | $15,750 |
| Taxable income | $152,350 |
| Tax (calc, 2025 rate schedule) | $29,411 |
| Tax in the estimate | $29,411 |
| Estimated refund | $1,076 |
| Positions recorded with a citation | 1 |
| Filing summary headline | starts with "Federal 2025: refund $1,076" |
| Mail the return to | Department of the Treasury, Internal Revenue Service, Ogden, UT 84201-0002 |
| Verify gate passes (cached blank only) | yes |
| Lines recomputed independently (cached blank only) | 2 |

The last two rows need the 2025 Form 1040 blank in your cache: then the demo fills a draft Form 1040 in the
temporary folder and runs `verify_form` on it, with the standard deduction and the tax recomputed by `calc` passed
in as the independent check. Without the blank, both steps are skipped and the summary says so.

### `f1-opt`: F-1 student on OPT, Florida

Casey Example, a citizen of Brazil who entered the U.S. on an F-1 visa in August 2022 and has worked on OPT for
Example Widgets LLC since June 2025, living in Florida. `residency` classifies 2025 from the visa timeline, the first
U.S. entry and the day counts, and says whether that answer is settled; only a settled answer lets the intake call
the interview ready to fill. The estimate's roadmap names the return to file.

| Expected outcome | Value |
|---|---|
| Residency | nonresident |
| Residency settled (not a guess) | yes |
| Return the residency answer calls for | 1040-NR |
| Exempt student years | 2022, 2023, 2024, 2025 |
| Days counted toward the substantial presence test in 2025 | 0 |
| Intake complete (ready to fill) | yes |
| Return | includes Form 1040-NR |
| Attached statement | includes Form 8843 |
| Federal return in the estimate | 1040-NR |
| Bank deposit interest excluded | -$120 |
| Deduction in the estimate | $0 |
| Tax (calc) | $4,385 |
| Estimated bottom line | -$185 |
| Social security and Medicare on the F-1 OPT wages | $0.00 |
| Florida return needed | no |
| Filing summary headline | Federal 2025: you owe $185 |
| Mail the return to | Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303, U.S.A. |
| Signing | includes "Form 8843 is attached to this return" |

The demo also asks `calc` for a treaty benefit on the wages. taxfill ships treaty packs for a short list of
countries and refuses the rest instead of guessing; the step expects that refusal:

> no treaty knowledge pack for country 'brazil'

### `opt-to-h1b`: F-1 OPT to H-1B on October 1, Texas

Avery Example, a citizen of Brazil who entered on an F-1 visa in August 2021, worked on OPT, and changed to H-1B on
2025-10-01 with the same employer (Example Widgets LLC); lives in Texas all year. With the full visa history,
`residency` counts only the H-1B days of 2025 toward the substantial presence test, so 2025 is a nonresident year,
and a settled one: even counting every H-1B day, the test is not met. Social security and Medicare apply to the
H-1B wages only, and the estimate says that FICA is owed, not withheld in error.

| Expected outcome | Value |
|---|---|
| Residency | nonresident |
| Residency settled (not a guess) | yes |
| Return the residency answer calls for | 1040-NR |
| Days counted toward the substantial presence test in 2025 (the H-1B days) | 92 |
| Substantial presence test met | no |
| Partly exempt year | 2025 |
| Intake complete (ready to fill) | yes |
| Return | includes Form 1040-NR |
| Attached statement | includes Form 8843 |
| Federal return in the estimate | 1040-NR |
| Estimated bottom line | -$1,540 |
| Social security on the H-1B wages | $1,488.00 |
| Medicare on the H-1B wages | $348.00 |
| The estimate's FICA note for the H-1B part | includes "after your change to H-1B on 2025-10-01 is OWED, not withheld in error" |
| Texas return needed | no |
| Filing summary headline | Federal 2025: you owe $1,540 |
| Mail the return to | Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303, U.S.A. |

The last four steps show what happens when the history is incomplete: a visa timeline that starts on OPT in 2025,
while the first U.S. entry was in August 2020. Under the USCIS rules `residency` quotes, OPT comes after F-1 study,
so the timeline leaves out earlier U.S. time that could use up the exempt years and make 2025 a resident year. taxfill does not guess. The intake checklist is
not ready to fill and asks for the missing years, `residency` reports a nonresident count that is not settled and
names what settles it, and the estimate prices both readings: the nonresident one at the low end of its range and
the resident one at the high end, with the return left undetermined.

| Expected outcome | Value |
|---|---|
| Incomplete history: the interview asks for the day counts of | includes "2023, 2024" |
| Incomplete history: ready to fill | no |
| Incomplete history: what blocks it | includes "residency.undetermined" |
| Incomplete history: residency settled | no |
| Incomplete history: return the residency answer calls for | undetermined |
| Incomplete history: what settles it | includes "immigration.visa_timeline" |
| Incomplete history: federal return in the estimate | undetermined |
| Incomplete history: residency settled in the estimate | no |
| Incomplete history: low end of the range (nonresident reading) | -$1,540 |
| Incomplete history: high end of the range (resident reading) | $1,925 |
| Incomplete history: return in the roadmap | includes "Undetermined: Form 1040 (resident alien) or Form 1040-NR (nonresident alien)" |

The last step gives `residency` day counts for 2023 and 2024 that no visa period covers. It refuses them instead of
guessing a status for those years:

> no status period covering 2024

### `investor`: W-2 plus a brokerage account, Nevada

Quinn Example, single, in Nevada, with a W-2 from Example Widgets LLC and a 2025 Form 1099 from Example Brokerage
Co.: bank interest, fund dividends and five stock sales, one with a wash-sale adjustment and one whose basis the
broker did not report to the IRS.
`calc` routes each sale to its Form 8949 box (or straight to Schedule D), computes Schedule D and Schedule B, and the
results are carried into the estimate and the qualified dividend and capital gain tax worksheet.

| Expected outcome | Value |
|---|---|
| Sales reported directly on Schedule D (Exception 1) | B1, B2, B4 |
| Schedule D line 7 (net short-term) | $500 |
| Schedule D line 15 (net long-term) | $4,600 |
| Schedule D line 16 | $5,100 |
| Taxable interest (Schedule B) | $640 |
| Ordinary dividends (Schedule B) | $2,350 |
| Qualified dividends | $1,900 |
| Capital gain in the estimate | $5,100 |
| Taxable income | $77,340 |
| Tax with the preferential rates (calc) | $11,471 |
| Tax if every dollar were ordinary income | $11,926 |
| Tax in the estimate | $11,471 |
| Estimated bottom line | -$271 |
| Filing summary headline | Federal 2025: you owe $271 |
| Mail the return to | Internal Revenue Service, P.O. Box 931000, Louisville, KY 40293-1000 |

### `married`: married filing jointly, two W-2s, Illinois

Taylor and Jamie Example, married, both working (Example Widgets LLC and Example Services LLC), living in Illinois
all year. The spouse's W-2 goes under `income.spouse`; `compare_scenarios` runs the same household as a joint
return and as two separate returns.

| Expected outcome | Value |
|---|---|
| Intake complete (ready to fill) | yes |
| Illinois filing role | resident |
| Illinois return | includes Form IL-1040 |
| Filing status used | married_filing_jointly |
| Adjusted gross income | $126,000 |
| Deduction in the estimate (joint standard deduction) | -$31,500 |
| Taxable income | $94,500 |
| Tax (calc) | $10,866 |
| Estimated federal refund | $134 |
| Better of joint and separate | married filing jointly |
| Separate returns, both spouses together | -$650 |
| Illinois base after two exemptions | $120,300 |
| Illinois tax (calc) | $5,955 |
| Federal headline | starts with "Federal 2025: refund $134" |
| Illinois headline | IL 2025: refund $282 |
| Mail the federal return to | Department of the Treasury, Internal Revenue Service, Kansas City, MO 64999-0002 |
| Signing | includes "BOTH spouses must sign" |
| Mail the Illinois return to | ILLINOIS DEPARTMENT OF REVENUE, PO BOX 19041, SPRINGFIELD IL 62794-9041 (if no payment is enclosed) |

The Illinois bottom line in the filing summary is the couple's Illinois withholding from W-2 box 17
($3,564 + $2,673 = $6,237) less the $5,955 Illinois tax `calc` returns: a $282 refund. The scenario writes that
figure into the summary itself (the demo has no Illinois estimate step), the way an agent would after the user
confirms it.

### `amendment`: an amended return after a missed Form 1099-INT, Tennessee

Drew Example, single, living and working in Tennessee all year with one W-2 from Example Widgets LLC. The original
2025 Form 1040 claimed a refund, and the refund arrived. Then a Form 1099-INT from Example Bank turned up: $1,800 of
interest the original return left out. The demo estimates the original and the corrected return, then gives both
returns' Form 1040 lines and the refund already received to `calc` op `form_1040x`, which works Form 1040-X
(Rev. December 2025) columns A, B and C and lines 16-23. The op's `manifest_item`, with the state and Schedule B
added, goes to `filing_summary` and `file_and_pay`.

Only the W-2 and Form 1099-INT amounts are typed into the scenario. Every Form 1040 line the tools compute (total
income, adjusted gross income, the deduction, taxable income, the tax, and the original return's overpayment and
refund) is taken from the `estimate_refund` and `calc` results, and the refund received is the original estimate's
refund.

The corrected return on its own shows a $1,869 refund, but that is not what the amendment pays out. The original
$2,245 refund was already paid, so Form 1040-X line 18 subtracts it from the payments on line 17, and line 20 is
the $376 owed: here, the same as the increase in total tax on line 11, because nothing else changed.

| Expected outcome | Value |
|---|---|
| Original return: refund claimed, and received | $2,245 |
| Corrected return: adjusted gross income | $65,800 |
| Corrected return: tax | $5,931 |
| Corrected return: schedule to add | includes "Schedule B" |
| Corrected return on its own: refund (not the amended bottom line) | $1,869 |
| 1040-X line 1, adjusted gross income: column B (net change) | $1,800 |
| 1040-X line 11, total tax: column A (original) | $5,555 |
| 1040-X line 11, total tax: column B (net change) | $376 |
| 1040-X line 11, total tax: column C (correct) | $5,931 |
| 1040-X line 17, total payments | $7,800 |
| 1040-X line 18, overpayment on the original return | $2,245 |
| 1040-X line 19 | $5,555 |
| 1040-X line 20, amount you owe | $376 |
| Manifest item bottom line | -$376 |
| Filing summary headline | Federal 2025, amended (Form 1040-X): you owe $376 more |
| Mail the Form 1040-X to | Department of the Treasury, Internal Revenue Service, Kansas City, MO 64999-0052 |
| Signing | includes "Form 1040-X isn't considered a valid return unless you sign it" |
| Verify gate passes (cached blank only) | yes |
| Lines recomputed independently (cached blank only) | 26 |

The two verify rows need the 2025 Form 1040-X blank in your cache: then the demo fills a draft Form 1040-X in the
temporary folder from the op's `lines` and runs `verify_form` on it, with the op's `independent` figures as the
recompute check. Without the blank, both steps are skipped and the summary says so.

A second variant keeps the original return as filed but changes the withholding: the employer issued a Form W-2c
raising box 2 from $7,800 to $8,400. The tax does not change, line 18 still counts the $2,245 already refunded, and
the amendment ends on line 21 (overpaid) and line 22 (refunded) instead of line 20:

| Expected outcome | Value |
|---|---|
| W-2c variant: 1040-X line 12, withholding: column B (net change) | $600 |
| W-2c variant: 1040-X line 18 | $2,245 |
| W-2c variant: 1040-X line 19 | $6,155 |
| W-2c variant: 1040-X line 21, overpaid | $600 |
| W-2c variant: 1040-X line 22, refunded to you | $600 |
| W-2c variant: filing summary headline | starts with "Federal 2025, amended (Form 1040-X): a further refund of $600" |

### `first-year-choice`: First-Year Choice and a dual-status return, Texas

Kai Example, single, an F-1 student since August 2021 who worked on OPT for Example Widgets LLC and changed to H-1B
with the same employer on October 1, 2025. Kai was present all of 2025 and all of 2026. Without the choice, 2025 is a
nonresident year (only the 92 H-1B days count toward the substantial presence test): the residency tool answers
Form 1040-NR and reports the First-Year Choice as open, without making it. `calc` op `first_year_choice` works Pub.
519 (2025) pp. 10-11:

* in March 2026 the 2026 substantial presence test is not met yet, so the choice is **pending**: the op projects the
  earliest date it can be met (June 2, 2026, if Kai stays) and says to file Form 4868 by April 15 and wait;
* with 2026 recorded, every condition holds: 31 days in a row from October 1, and every day of the 92-day window to
  December 31 present (75% needs 69). The op still does not elect: the statement is a draft until `elect` is true;
* the control, STEM OPT for the rest of 2025 (F-1 all year), has no counted day, so the choice is not available.

Once Kai elects, `calc` op `dual_status_return` prepares the paper return: a Form 1040 marked "Dual Status Return"
(line 12c checked, no standard deduction) with an unsigned Form 1040-NR "Dual Status Stmt" for January 1 - September
30. The tax is figured on both periods' wages together, and both periods' withholding counts. The `file_and_pay`
checklist attaches the signed choice statement, leads its deadlines with Pub. 519's wait for the 2026 test ("You
cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence test for 2026") and mails
to the dual-status address of the Instructions for Form 1040-NR (2025) p. 13 (with a payment: P.O. Box 1303,
Charlotte), not the Form 1040 address for Texas.

| Expected outcome | Value |
|---|---|
| Residency tool: days counted in 2025 | 92 |
| Residency tool: 2025 return | 1040-NR |
| Residency tool: First-Year Choice open | yes |
| March 2026: status | pending_next_year_spt |
| March 2026: projected earliest date the 2026 test can be met | 2026-06-02 |
| March 2026: what to do by the due date | includes "file Form 4868 by 2026-04-15" |
| With 2026 recorded: status | available |
| Residency starting date under the choice | 2025-10-01 |
| Qualifying window (October 1 - December 31), days | 92 |
| Elected without the user's decision | no |
| Return without the choice | 1040-NR |
| STEM OPT control: status | not_available |
| Elected after elect=true | yes |
| Return | 1040 |
| Return label | Dual Status Return |
| Statement | 1040-NR |
| Statement label | Dual Status Stmt |
| Statement signed | no |
| Taxable income (no standard deduction) | $96,000 |
| Tax | $16,040 |
| Withholding, both periods | $10,800 |
| Bottom line | -$5,240 |
| Verified filing | yes |
| Checklist | includes "PREPARED by calc op dual_status_return" |
| Checklist: the signed choice statement | includes "ATTACH THE SIGNED FIRST-YEAR CHOICE STATEMENT" |
| Checklist: the wait for the 2026 test | includes "You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence test for 2026" |
| Mail the return to | includes "P.O. Box 1303, Charlotte, NC 28201-1303" |

The verify row needs the 2025 Form 1040 and Form 1040-NR blanks in your cache. Without them, the fill and verify steps
are skipped and the summary says so.

### `amend-1040nr`: wrong form, a Form 1040 switched to Form 1040-NR, Texas

Mina Example, single, an F-1 student since August 2023, filed a 2025 Form 1040 with the standard deduction on $40,000
of W-2 wages from Example Labs Inc ($3,000 withheld) and received the $325 refund. The residency tool settles 2025 as
a nonresident year (an exempt student inside the 5-year limit), so `calc` op `amend_1040nr` works the paper procedure
of the Instructions for Form 1040-X (Rev. December 2025) p. 2 and Pub. 519 (2025) p. 51:

* the Form 1040-X carries only the name, address, SSN/ITIN and Part II's explanation: no amounts, no Part I;
* the corrected Form 1040-NR is attached behind it, "Other" checked and "Amended" written on the entry line. It has no
  standard deduction, so its own bottom line is $1,565 owed;
* the original-vs-corrected comparison and the payment reconciliation are review-only: the $325 already refunded
  comes back, so $1,890 is due with the 1040-X.

A corrected Form 1040-NR that keeps the standard deduction is refused:

> a nonresident itemizes on Schedule A (Form 1040-NR)

| Expected outcome | Value |
|---|---|
| Residency answer | 1040-NR |
| Switch | 1040_to_1040nr |
| Corrected return marked | Amended |
| Corrected return's own amount owed (line 37) | $1,565 |
| Review only: original overpayment already refunded | $325 |
| Review only: tax to pay with the 1040-X | $1,890 |
| Bottom line | -$1,890 |
| Mail the 1040-X to | includes "Austin, TX 73301-0215" |
| Verified filing | yes |

The verify row needs the 2025 Form 1040-X and Form 1040-NR blanks in your cache.
