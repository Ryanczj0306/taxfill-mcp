"""Document extraction — dev plan section 2 ("extract & confirm"), section 8 tool.

The agent reads a tax document (W-2, 1099, 1098-T, 1042-S, …) with its own vision
and passes the box→value reading here. This module does NOT do OCR; it is the
*structuring + validation* half of "extract & confirm":

* it knows the official box layout of each supported document (cited to the form
  on irs.gov), so it can label, type-check, and order the agent's reading;
* it attaches per-field **provenance** (the source file + page) to every value;
* it never invents a value — a box the agent did not read stays ``None`` and is
  reported as a gap; a value that fails its type is surfaced as ``invalid``, not
  silently dropped;
* it returns a confirm-table the user reviews before any figure is used.

The hard rule from section 2 is preserved end to end: *missing means blank, never
guessed.* The box layouts encoded here are the documented structure of the
official forms (not dollar amounts) and each spec cites its irs.gov form page.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.distribution_codes import Box7Interpretation, Finding, interpret, parse_box7, validate

from taxfill_core.schemas.profile import Provenance

__all__ = [
    "FieldType",
    "BoxSpec",
    "DocSpec",
    "DOC_SPECS",
    "ExtractedField",
    "ExtractedDocument",
    "check_boxes",
    "extract_document",
    "list_document_kinds",
    "printed_number",
]

# "number" is a price per share or a count of shares: any number of decimals, and no amount of dollars.
FieldType = Literal["money", "number", "int", "text", "code", "ein", "ssn", "tin", "state", "checkbox"]


class BoxSpec(BaseModel):
    """One documented box on an official form."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(description="Stable box identifier, e.g. '1' or '12a' or 'employee_ssn'.")
    label: str = Field(description="Human label as printed on the form; its numbers by year are read by printed_number.")
    type: FieldType = "text"
    required: bool = Field(default=False, description="True for the boxes a return almost always needs from this doc.")
    aliases: list[str] = Field(
        default_factory=list,
        description=(
            "The same box's label on another year's layout (the 2026 Form 1099-R prints box 7 as '7a'): "
            "a reading passed under an alias fills this box and is not 'unexpected'."
        ),
    )


class DocSpec(BaseModel):
    """A supported document type: its title, its citation, and its box layout."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    title: str
    source_url: str = Field(description="Official .gov page documenting this form's layout.")
    boxes: list[BoxSpec]
    status_note: str | None = Field(
        default=None,
        description=(
            "A trap the RECIPIENT'S STATUS springs on this document — appended to every "
            "extraction's caveat, because the box values alone cannot carry it."
        ),
    )
    more_boxes: bool = Field(
        default=False,
        description="The paper has boxes with amounts that the list leaves out. The web page says so; no tool answer has it.",
    )


def _b(
    key: str, label: str, type_: FieldType = "text", required: bool = False, aliases: tuple[str, ...] = (),
) -> BoxSpec:
    return BoxSpec(key=key, label=label, type=type_, required=required, aliases=list(aliases))


# ── Box numbers by year ──────────────────────────────────────────────────────
# Forms renumber their boxes. A label says so once, in one of these wordings, and everything that needs the number of a
# year reads it from there: this function, and kindForYear in packages/web/frontend/src/lib/paper.ts.
#   "Box 12 (before 2022: box 11) — ..."     another number on the older paper
#   "Box 7 (before 2025: no number) — ..."   on the older paper too, without a number
#   "Box 1b (2026 onward) — ..."             a new box
#   "Box 16 (through 2020) — ..."            a box that is gone
_NUMBERED = re.compile(
    r"Box (?P<now>\w+)(?: \((?:before (?P<before>\d{4}): (?:box (?P<old>\w+)|no number)"
    r"|(?P<first>\d{4}) onward|through (?P<last>\d{4}))\))?(?!\w)"
)


def printed_number(label: str, year: int) -> str | None:
    """The number that the paper of ``year`` prints for the box with this label: "" for a box printed without a number,
    None when that paper has no such box."""
    rule = _NUMBERED.match(label)
    if rule is None:
        return ""
    if rule["before"] and year < int(rule["before"]):
        return rule["old"] or ""
    if rule["first"] and year < int(rule["first"]) or rule["last"] and year > int(rule["last"]):
        return None
    return rule["now"]


# ── Supported documents (box layout cited to the official irs.gov form page) ──
# Only the broadly-needed boxes are modelled; the agent may still pass others
# (they surface under `unexpected`), and more docs can be added the same way.
_SPECS: list[DocSpec] = [
    DocSpec(
        kind="W-2",
        title="Wage and Tax Statement",
        source_url="https://www.irs.gov/forms-pubs/about-form-w-2",
        boxes=[
            _b("employee_ssn", "Box a — Employee's SSN", "ssn", required=True),
            _b("employer_ein", "Box b — Employer EIN", "ein", required=True),
            _b("employer_name", "Box c — Employer name/address", "text"),
            _b("employee_name", "Box e — Employee name", "text"),
            _b("1", "Box 1 — Wages, tips, other compensation", "money", required=True),
            _b("2", "Box 2 — Federal income tax withheld", "money", required=True),
            _b("3", "Box 3 — Social Security wages", "money"),
            _b("4", "Box 4 — Social Security tax withheld", "money"),
            _b("5", "Box 5 — Medicare wages and tips", "money"),
            _b("6", "Box 6 — Medicare tax withheld", "money"),
            _b("7", "Box 7 — Social Security tips", "money"),
            _b("8", "Box 8 — Allocated tips (not in box 1)", "money"),
            _b("10", "Box 10 — Dependent care benefits", "money"),
            _b("11", "Box 11 — Nonqualified plans", "money"),
            _b("12a", "Box 12a — Code/amount", "code"),
            _b("12b", "Box 12b — Code/amount", "code"),
            _b("12c", "Box 12c — Code/amount", "code"),
            _b("12d", "Box 12d — Code/amount", "code"),
            _b("13_statutory", "Box 13 — Statutory employee", "checkbox"),
            _b("13_retirement", "Box 13 — Retirement plan", "checkbox"),
            _b("13_sick_pay", "Box 13 — Third-party sick pay", "checkbox"),
            _b("14a", "Box 14a (before 2026: box 14) — Other", "text", aliases=("14",)),
            _b("14b", "Box 14b (2026 onward) — Treasury Tipped Occupation Code(s)", "text"),
            _b("15_state", "Box 15 — State", "state"),
            _b("16", "Box 16 — State wages, tips, etc.", "money"),
            _b("17", "Box 17 — State income tax", "money"),
            _b("18", "Box 18 — Local wages, tips, etc.", "money"),
            _b("19", "Box 19 — Local income tax", "money"),
            _b("20", "Box 20 — Locality name", "text"),
        ],
    ),
    DocSpec(
        kind="1099-NEC",
        more_boxes=True,
        title="Nonemployee Compensation",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-nec",
        status_note=(
            "On the 2026 form box 1a is the whole nonemployee compensation. Of box 1b (cash tips) and box 1d (overtime "
            "compensation) the form says \"This amount has been included in the amount reported in box 1a\": never add "
            "them to it. They are for the tips and overtime deductions, Parts II and III of Schedule 1-A (Form 1040); "
            "when 000 is the only code in box 1c, \"your cash tips are not qualified tips\". There is no Form 1099-NEC "
            "for 2019: nonemployee compensation of that year is box 7 of Form 1099-MISC; record it here as box 1."
        ),
        boxes=[
            _b("payer_tin", "Payer's TIN", "tin"),
            _b("recipient_tin", "Recipient's TIN", "tin", required=True),
            _b("payer_name", "Payer's name/address", "text"),
            _b("1", "Box 1a (before 2026: box 1) — Nonemployee compensation", "money", required=True, aliases=("1a",)),
            _b("1b", "Box 1b (2026 onward) — Cash tips", "money"),
            _b("1c", "Box 1c (2026 onward) — TTOC (Treasury Tipped Occupation Code(s))", "text"),
            _b("1d", "Box 1d (2026 onward) — Overtime compensation", "money"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("5", "Box 5 — State tax withheld", "money"),
            _b("6", "Box 6 — State/Payer's state no.", "text"),
            _b("7", "Box 7 — State income", "money"),
        ],
    ),
    DocSpec(
        kind="1099-INT",
        more_boxes=True,
        title="Interest Income",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-int",
        # N-8: the bank sends this form regardless of the payee's status, but
        # whether box 1 is INCOME AT ALL depends on that status. The estimator
        # models the exclusion only for the CHARACTERIZED subset, so the note
        # names the field that carries the character (P-013).
        status_note=(
            "STATUS decides whether box 1 is income: US bank-deposit interest paid to a NONRESIDENT "
            "alien is generally NOT taxable (the deposit-interest exclusion, IRC 871(i)(2)(A)) and does "
            "not go on Form 1040-NR — and it BECOMES taxable the moment a §6013(g)/(h) election makes "
            "the payee a resident (the election, not the marriage, ends the exclusion). Confirm the "
            "payee's residency result before carrying box 1 to any return. For estimate_refund, box 1 "
            "goes in IncomeSnapshot.interest and its DEPOSIT portion (a bank, credit union, savings "
            "institution or insurance-company deposit, not part of a US trade or business) ALSO in "
            "IncomeSnapshot.bank_deposit_interest, a subset of interest: only that characterized "
            "amount is excluded for a nonresident, and box 1 left without it is taxed and disclosed. "
            "In a DUAL-STATUS year only the deposit interest received before the residency starting date "
            "is excluded (Treas. Reg. 1.871-13(a)(1)) — box 1 is a whole-year total, so that part comes "
            "from the account statements, never a proration, into "
            "IncomeSnapshot.bank_deposit_interest_nonresident_period (a subset of bank_deposit_interest). "
            "Box 3 (US Savings Bond / Treasury interest, which the payer keeps OUT of box 1) is "
            "interest too but never a deposit — it can go in interest, never in bank_deposit_interest."
        ),
        boxes=[
            _b("payer_name", "Payer's name", "text"),
            _b("recipient_tin", "Recipient's TIN", "tin"),
            _b("1", "Box 1 — Interest income", "money", required=True),
            _b("2", "Box 2 — Early withdrawal penalty", "money"),
            _b("3", "Box 3 — Interest on U.S. Savings Bonds and Treasury obligations", "money"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("6", "Box 6 — Foreign tax paid", "money"),
            _b("8", "Box 8 — Tax-exempt interest", "money"),
        ],
    ),
    DocSpec(
        kind="1099-DIV",
        more_boxes=True,
        title="Dividends and Distributions",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-div",
        # JF2.3 (LD-15; Pub 550 (2025), the Instructions for Form 1099-DIV, the 1099-DIV
        # recipient text and IRC 871(k), read 2026-09-27).
        status_note=(
            "A money market fund pays DIVIDENDS, not interest — Pub 550: \"Generally, amounts you receive "
            "from money market funds should be reported as dividends, not as interest\", and the payer's "
            "instructions put \"dividends from money market funds\" in box 1a. So box 1a goes in "
            "estimate_refund's `dividends` (box 1b in `qualified_dividends`), never in `interest` or "
            "`bank_deposit_interest`: the IRC 871(i)(2)(A) exclusion is \"interest on deposits\" only. For a "
            "NONRESIDENT alien a regulated investment company's interest-related dividend is exempt from "
            "the 30% tax instead — IRC 871(k)(1)(A): \"no tax shall be imposed under paragraph (1)(A) of "
            "subsection (a) on any interest-related dividend received from a regulated investment company\" "
            "— and it is \"any dividend, or part thereof, which is reported by the company as an interest "
            "related dividend in written statements furnished to its shareholders\" (871(k)(1)(C)(i)): "
            "whether a fund reports one is the fund's own statement, a caller fact no box here carries. "
            "Box 5 (section 199A dividends) is part of box 1a; box 12 \"Shows exempt-interest dividends from "
            "a mutual fund or other RIC\" — tax-exempt interest, not in box 1a. On the forms for 2019 to 2021 that is "
            "box 11, and their box 12 is \"Specified private activity bond interest dividends\", a part of box 11 "
            "(\"This amount is included in box 11\"; from 2022 it is box 13). Pass tax_year and use the numbers on "
            "the paper."
        ),
        boxes=[
            _b("payer_name", "Payer's name", "text"),
            _b("recipient_tin", "Recipient's TIN", "tin"),
            _b("1a", "Box 1a — Total ordinary dividends", "money", required=True),
            _b("1b", "Box 1b — Qualified dividends", "money"),
            _b("2a", "Box 2a — Total capital gain distr.", "money"),
            _b("3", "Box 3 — Nondividend distributions", "money"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("5", "Box 5 — Section 199A dividends", "money"),
            _b("7", "Box 7 — Foreign tax paid", "money"),
            # No alias "11": from 2022 box 11 is "FATCA filing requirement".
            _b("12", "Box 12 (before 2022: box 11) — Exempt-interest dividends", "money"),
        ],
    ),
    DocSpec(
        kind="1099-G",
        more_boxes=True,
        title="Certain Government Payments",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-g",
        status_note=(
            "Box 10, new on the 2026 form, \"Shows the amount paid to you from a governmental paid family leave "
            "program\". It is not unemployment compensation (box 1) and not part of it. Such benefits \"are included in "
            "the Federal gross income of the employee\" and \"are not wages for Federal employment tax purposes\" (Rev. "
            "Rul. 2025-4, holding 3); federal tax withheld from them is in box 4."
        ),
        boxes=[
            _b("payer_name", "Payer's name", "text"),
            _b("1", "Box 1 — Unemployment compensation", "money"),
            _b("2", "Box 2 — State or local income tax refunds/credits/offsets", "money"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("10", "Box 10 (2026 onward) — Family leave benefits", "money"),
            _b("11", "Box 12 (before 2026: box 11) — State income tax withheld", "money", aliases=("12",)),
        ],
    ),
    DocSpec(
        kind="1099-MISC",
        more_boxes=True,
        title="Miscellaneous Information",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-misc",
        status_note=(
            "Of boxes 13a (cash tips) and 14 (overtime compensation), new on the 2026 form, the form says \"This amount "
            "has been included in the amount reported in box 3\": never add them to it. They are for the tips and "
            "overtime deductions, Parts II and III of Schedule 1-A (Form 1040); when 000 is the only code in box 13b, "
            "\"your cash tips are not qualified tips\". FOR 2019, box 7 of this form is nonemployee compensation: record "
            "it as kind 1099-NEC, box 1 (from 2020 box 7 is a check box for direct sales)."
        ),
        boxes=[
            _b("payer_name", "Payer's name", "text"),
            _b("recipient_tin", "Recipient's TIN", "tin"),
            _b("1", "Box 1 — Rents", "money"),
            _b("2", "Box 2 — Royalties", "money"),
            _b("3", "Box 3 — Other income", "money"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("13a", "Box 13a (2026 onward) — Cash tips", "money"),
            _b("13b", "Box 13b (2026 onward) — TTOC (Treasury Tipped Occupation Code(s))", "text"),
            _b("14", "Box 14 (2026 onward) — Overtime compensation", "money"),
        ],
    ),
    DocSpec(
        kind="1098-T",
        more_boxes=True,
        title="Tuition Statement",
        source_url="https://www.irs.gov/forms-pubs/about-form-1098-t",
        boxes=[
            _b("filer_name", "Filer's name (school)", "text"),
            _b("student_tin", "Student's TIN", "tin"),
            _b("1", "Box 1 — Payments received for qualified tuition and related expenses", "money", required=True),
            _b("4", "Box 4 — Adjustments made for a prior year", "money"),
            _b("5", "Box 5 — Scholarships or grants", "money"),
            _b("7", "Box 7 — Checkbox: amounts for an academic period beginning Jan–Mar next year", "checkbox"),
        ],
    ),
    DocSpec(
        kind="1098-E",
        title="Student Loan Interest Statement",
        source_url="https://www.irs.gov/forms-pubs/about-form-1098-e",
        boxes=[
            _b("lender_name", "Lender's name", "text"),
            _b("borrower_tin", "Borrower's TIN", "tin"),
            _b("1", "Box 1 — Student loan interest received by lender", "money", required=True),
        ],
    ),
    DocSpec(
        kind="1098-VLI",
        title="Vehicle Loan Interest Statement (Rev. December 2026)",
        source_url="https://www.irs.gov/pub/irs-pdf/f1098vli.pdf",  # the About page and irs.gov/Form1098VLI 404 (2026-09-27)
        status_note=(
            "Box 1 is the interest the LENDER received; Copy B cautions \"The amount shown may not be fully deductible "
            "by you. Limits based on the amount of interest paid, your income, and the passenger vehicle may apply.\" "
            "It feeds calc op schedule_1a_deductions (car_loan_interest), net of any amount deducted on Schedule C, E or "
            "F (Schedule 1-A column (ii)); the op applies the $10,000 cap and the MAGI phase-out. The boxes carry three "
            "of IRC 163(h)(4)'s conditions: box 6 = \"the original use of which commences with the taxpayer\" "
            "(163(h)(4)(D)(i)); box 7 = final assembly in the United States (163(h)(4)(D): the term \"shall not include "
            "any vehicle the final assembly of which did not occur within the United States\"); box 3a = \"indebtedness "
            "incurred by the taxpayer after December 31, 2024\" (163(h)(4)(B)(i)). Box 2d is the VIN the return must "
            "carry (163(h)(4)(B)(iii)). Box 5 is a refund of prior-year interest: \"Do not deduct this amount\" "
            "(Instructions for Payer of Record). Personal use, a first lien, and the exceptions (fleet, commercial, "
            "lease, salvage title, scrap) stay the filer's judgment."
        ),
        boxes=[
            _b("lender_name", "RECIPIENT'S/LENDER'S name", "text"),
            _b("lender_tin", "RECIPIENT'S/LENDER'S TIN", "tin"),
            _b("payer_tin", "PAYER OF RECORD'S TIN (may show only the last 4 digits)", "tin"),
            _b("1", "Box 1 — Vehicle loan interest received by lender", "money", required=True),
            _b("2a", "Box 2a — Year (of the vehicle)", "int"),
            _b("2b", "Box 2b — Make", "text"),
            _b("2c", "Box 2c — Model", "text"),
            _b("2d", "Box 2d — VIN", "text", required=True),
            _b("3a", "Box 3a — Loan origination date (YYYY-MM-DD)", "text"),
            _b("3b", "Box 3b — Loan acquisition date (YYYY-MM-DD)", "text"),
            _b("4", "Box 4 — Outstanding principal", "money"),
            _b("5", "Box 5 — Refund of overpaid interest", "money"),
            _b("6", "Box 6 — Check if original use of the vehicle began with the payer of record", "checkbox"),
            _b("7", "Box 7 — Check if final assembly of the vehicle occurred within the United States", "checkbox"),
            _b("account_number", "Account number", "text"),
        ],
    ),
    DocSpec(
        # NRA-critical: how treaty-exempt income and its withholding are reported.
        kind="1042-S",
        more_boxes=True,
        title="Foreign Person's U.S. Source Income Subject to Withholding",
        source_url="https://www.irs.gov/forms-pubs/about-form-1042-s",
        status_note=(
            "Form 1040-NR line 25g takes box 10, \"Total withholding credit (combine boxes 7a, 8, and 9)\", not box 7a: \"The "
            "withholding credit should be shown in box 10 of your Form(s) 1042-S\" (Instructions for Form 1040-NR (2025)). Box "
            "10 is not in this list. It is another amount than box 7a when box 8 (tax withheld by other agents) or box 9 "
            "(overwithheld tax repaid) is filled in: then use box 10, and say so."
        ),
        boxes=[
            _b("1", "Box 1 — Income code", "code", required=True),
            _b("2", "Box 2 — Gross income", "money", required=True),
            _b("3a", "Box 3a — Exemption code (chapter 3)", "code"),
            _b("3b", "Box 3b — Tax rate (chapter 3)", "text"),
            _b("4a", "Box 4a — Exemption code (chapter 4)", "code"),
            _b("7a", "Box 7a — Federal tax withheld", "money"),
            _b("12a", "Box 12a — Withholding agent's EIN", "ein"),
            _b("13b", "Box 13b — Recipient's country code", "text"),
            # No alias "13i": on the forms through 2025 that box is the foreign tax identification number.
            _b("13e", "Box 13i (before 2026: box 13e) — Recipient's U.S. TIN", "tin"),
        ],
    ),
    DocSpec(
        kind="SSA-1099",
        title="Social Security Benefit Statement",
        source_url="https://www.ssa.gov/manage-benefits/get-tax-form-10991042s",
        status_note=(
            "Look at the form's number: a nonresident gets Form SSA-1042S, whose title is the same, \"Social Security "
            "Benefit Statement\". Boxes 3 to 5 agree, but there box 6 is the rate of tax, box 7 the amount of tax "
            "withheld, box 8 the amount of tax refunded and box 9 the net tax withheld (Pub. 915). This kind is not for "
            "it: its box 6 read here would file a percentage as tax withheld."
        ),
        boxes=[
            _b("2", "Box 2 — Beneficiary's Social Security number", "ssn", required=True),
            _b("3", "Box 3 — Benefits paid in the year", "money"),
            _b("4", "Box 4 — Benefits repaid to SSA in the year", "money"),
            _b("5", "Box 5 — Net benefits (box 3 minus box 4)", "money", required=True),
            _b("6", "Box 6 — Voluntary federal income tax withheld", "money"),
        ],
    ),
    DocSpec(
        kind="1099-R",
        more_boxes=True,
        title="Distributions From Pensions, Annuities, Retirement or Profit-Sharing Plans, IRAs, etc.",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-r",
        # Read 2026-09-25 in the Instructions for Forms 1099-R and 5498 (2026):
        # "Traditional IRA", "Roth IRA conversions", "Reporting a direct rollover",
        # the qualified-rollover-contribution rule, "Designated Roth accounts" (code H
        # -0-; the in-plan Roth rollover and designated Roth employer contributions carry
        # the taxable amount in box 2a with code G) and "IRA recharacterizations".
        status_note=(
            "Box 2a is not always the taxable amount. For a traditional-IRA distribution the payer is "
            "told to \"report the total amount distributed from a traditional IRA in box 2a. This will "
            "be the same amount reported in box 1. Check the 'Taxable amount not determined' box in box "
            "2b\", and a Roth conversion's box 2a is likewise \"the total amount converted\" — so with "
            "nondeductible basis the taxable share comes from Form 8606 (calc op ira_pro_rata), and "
            "estimate_refund's retirement_income_taxable takes THAT figure, not box 2a. Box 7 code N or R "
            "(a recharacterized IRA contribution — calc op ira_recharacterization: N when the transfer is in the "
            "contribution year, R when it is later) and code H (a designated Roth account rolled directly "
            "to a Roth IRA) carry -0- in box 2a; code G (a direct rollover) is -0- too, except where the "
            "payer enters the taxable amount in box 2a: a direct rollover from a pre-tax plan to a Roth IRA "
            "(calc op roth_conversion, source plan_to_roth_ira) or to a designated Roth account in the same "
            "plan (an in-plan Roth rollover), and designated Roth matching/nonelective contributions. "
            # JF2.2 (the 2026 face and its Instructions for Recipient, read 2026-09-27).
            "The 2026 form relabels box 7 as 7a (Dist. code(s)) and its checkbox as 7b (IRA/SEP/SIMPLE), "
            "adds 7c (Trump account) and 7d (Earnings on excess contrib.), and splits box 8 into 8a (Other) "
            "and 8b (Percentage of annuity contract): a reading under 7a, 7b or 8a fills box 7, "
            "7_ira_sep_simple or 8. The 2019 form prints 12 to 17 where later ones print 14 to 19 (State tax "
            "withheld to Local distribution) and gives FATCA filing requirement and Date of payment no number: with "
            "tax_year 2019 its own numbers are read. Box 2b, first box (Form 1099-R, Instructions for Recipient): \"If the "
            "first box is checked, the payer was unable to determine the taxable amount and box 2a should "
            "be blank, except for a traditional IRA or traditional SIMPLE IRA. It's your responsibility to "
            "determine the taxable amount.\""
        ),
        boxes=[
            _b("payer_name", "Payer's name", "text"),
            _b("payer_tin", "Payer's TIN", "tin"),
            _b("recipient_tin", "Recipient's TIN", "tin", required=True),
            _b("account_number", "Account number", "text"),
            _b("1", "Box 1 — Gross distribution", "money", required=True),
            _b("2a", "Box 2a — Taxable amount", "money"),
            _b("2b_not_determined", "Box 2b — Taxable amount not determined", "checkbox"),
            _b("2b_total_distribution", "Box 2b — Total distribution", "checkbox"),
            _b("3", "Box 3 — Capital gain (included in box 2a)", "money"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("5", "Box 5 — Employee contrib./desig. Roth contrib. or insurance premiums", "money"),
            _b("6", "Box 6 — NUA in employer's securities", "money"),
            _b("7", "Box 7a (before 2026: box 7) — Distribution code(s)", "code", required=True, aliases=("7a",)),
            _b("7_ira_sep_simple", "Box 7b (before 2026: box 7) — IRA/SEP/SIMPLE", "checkbox", aliases=("7b",)),
            _b("7c", "Box 7c (2026 onward) — Trump account", "checkbox"),
            _b("7d", "Box 7d (2026 onward) — Earnings on excess contrib.", "money"),
            _b("8", "Box 8a (before 2026: box 8) — Other", "money", aliases=("8a",)),
            _b("8b", "Box 8b (before 2026: box 8) — Percentage of annuity contract", "text"),
            _b("9a", "Box 9a — Percentage of total distribution", "text"),
            _b("9b", "Box 9b — Total employee contributions", "money"),
            _b("10", "Box 10 — Amount allocable to IRR within 5 years", "money"),
            _b("11", "Box 11 — 1st year of desig. Roth contrib.", "int"),
            _b("12", "Box 12 (before 2020: no number) — FATCA filing requirement", "checkbox"),
            _b("13", "Box 13 (before 2020: no number) — Date of payment", "text"),
            _b("14", "Box 14 (before 2020: box 12) — State tax withheld (first of two lines)", "money"),
            _b("15", "Box 15 (before 2020: box 13) — State/Payer's state no. (first of two lines)", "text"),
            _b("16", "Box 16 (before 2020: box 14) — State distribution (first of two lines)", "money"),
            _b("17", "Box 17 (before 2020: box 15) — Local tax withheld (first of two lines)", "money"),
            _b("18", "Box 18 (before 2020: box 16) — Name of locality (first of two lines)", "text"),
            _b("19", "Box 19 (before 2020: box 17) — Local distribution (first of two lines)", "money"),
        ],
    ),
    DocSpec(
        kind="1099-B",
        more_boxes=True,
        title="Proceeds From Broker and Barter Exchange Transactions",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-b",
        status_note=(
            "Boxes 8 to 11 are not in this list, but they belong on the return: the profit or loss on regulated futures, "
            "foreign currency and Section 1256 option contracts. Box 11 is the total: \"Include this amount on your ... "
            "Form 6781\" (Instructions for Recipient). No calc op computes Form 6781: say so when the paper has these "
            "boxes. Boxes 14 to 16, not in the list either: \"Show state(s)/local income tax information.\" State tax "
            "withheld is a payment on the state return. The code above box 1a is the broker's answer for Form 8949: A or "
            "D when the basis was reported to the IRS, B or E when it was not, X when it was not and the broker does not "
            "know how long the property was held."
        ),
        boxes=[
            _b("payer_tin", "Payer's TIN", "tin"),
            _b("recipient_tin", "Recipient's TIN", "tin", required=True),
            _b("applicable_8949_checkbox", "Applicable checkbox on Form 8949 (A, B, D, E, or X if the holding period is unknown)", "text"),
            _b("1a", "Box 1a — Description of property", "text"),
            _b("1b", "Box 1b — Date acquired", "text"),
            _b("1c", "Box 1c — Date sold or disposed", "text"),
            _b("1d", "Box 1d — Proceeds", "money", required=True),
            _b("1e", "Box 1e — Cost or other basis", "money"),
            _b("1f", "Box 1f — Accrued market discount", "money"),
            _b("1g", "Box 1g — Wash sale loss disallowed", "money"),
            _b("2_short_term", "Box 2 — Short-term gain or loss", "checkbox"),
            _b("2_long_term", "Box 2 — Long-term gain or loss", "checkbox"),
            _b("2_ordinary", "Box 2 — Ordinary", "checkbox"),
            _b("3_collectibles", "Box 3 — Proceeds from collectibles", "checkbox"),
            _b("3_qof", "Box 3 — Proceeds from a Qualified Opportunity Fund", "checkbox"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("5", "Box 5 — Noncovered security", "checkbox"),
            _b("6_gross_proceeds", "Box 6 — Reported to IRS: gross proceeds", "checkbox"),
            _b("6_net_proceeds", "Box 6 — Reported to IRS: net proceeds", "checkbox"),
            _b("7", "Box 7 — Loss not allowed based on amount in 1d", "checkbox"),
            _b("12", "Box 12 — Basis reported to IRS", "checkbox"),
            _b("13", "Box 13 — Bartering", "money"),
        ],
    ),
    DocSpec(
        # Phase I2. The two documents an HSA filing cannot be built without —
        # box layout transcribed from the real forms, read 2026-08-26:
        # f1099sa.pdf (Rev. April 2025) and f5498sa.pdf (Rev. December 2026).
        kind="1099-SA",
        title="Distributions From an HSA, Archer MSA, or Medicare Advantage MSA",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-sa",
        status_note=(
            "Box 1 is the Form 8889 LINE 14a figure, not taxable income: the trustee does not compute "
            "the taxable amount ('The payer isn't required to compute the taxable amount of any "
            "distribution'), so a distribution spent on qualified medical expenses is fully excluded "
            "while the same box 1 spent otherwise is income PLUS a 20% additional tax (IRC 223(f)(4)). "
            "Run calc op hsa_deduction with distributions_total / distributions_rolled_over / "
            "qualified_medical_expenses to split it. Receiving ANY distribution forces Form 8889 to be "
            "filed even when nothing is taxable. Box 3's code changes the reading: 1 normal, 2 excess "
            "contributions, 3 disability, 4 death (other than code 6), 5 prohibited transaction, 6 "
            "death distribution after the year of death to a nonspouse beneficiary. Box 2 earnings on "
            "a withdrawn excess are INCLUDED in box 1 and are 'Other income' in the year received even "
            "if spent on qualified care. Box 4 (FMV on the date of death) belongs to an inherited "
            "account: a NONSPOUSE beneficiary reports that FMV as income for the year the owner died."
        ),
        boxes=[
            _b("payer_tin", "PAYER'S TIN", "tin"),
            _b("recipient_tin", "RECIPIENT'S TIN", "tin", required=True),
            _b("payer_name", "TRUSTEE'S/PAYER'S name and address", "text"),
            _b("1", "Box 1 — Gross distribution", "money", required=True),
            _b("2", "Box 2 — Earnings on excess cont.", "money"),
            _b("3", "Box 3 — Distribution code", "code", required=True),
            _b("4", "Box 4 — FMV on date of death", "money"),
            _b("5_hsa", "Box 5 — HSA (account type checkbox)", "checkbox"),
            _b("5_archer_msa", "Box 5 — Archer MSA (account type checkbox)", "checkbox"),
            _b("5_ma_msa", "Box 5 — MA MSA (account type checkbox)", "checkbox"),
        ],
    ),
    DocSpec(
        kind="5498-SA",
        title="HSA, Archer MSA, or Medicare Advantage MSA Information",
        source_url="https://www.irs.gov/forms-pubs/about-form-5498-sa",
        status_note=(
            "BOX NUMBERS HERE ARE NOT WHAT THEY LOOK LIKE — read them off the paper. Box 1 is ARCHER "
            "MSA contributions only (Form 8853, not Form 8889); the HSA figure is BOX 2, 'Total "
            "contributions made in the calendar year', and box 2 sweeps in EVERYTHING paid in during that "
            "calendar year: your own direct contributions, your employer's, your cafeteria-plan payroll "
            "deferrals, qualified HSA funding distributions from an IRA, and what was paid in January to "
            "April FOR THE YEAR BEFORE ('Include any contribution made in the calendar year for the prior year', "
            "Instructions for Forms 1099-SA and 5498-SA (Rev. 12-2026)). Box 2 is therefore not Form 8889 line 2, which "
            "counts the money FOR the year whenever it was paid. Line 2 = box 2, MINUS the part of box 2 paid for the year before "
            "(this form does not show it apart: ask; it is box 3 of the Form 5498-SA for the year before), "
            "PLUS box 3, MINUS the employer's part for this year (Form 8889 line 9: W-2 box 12 code W, moved "
            "by the Employer Contribution Worksheet when the employer paid across a year end), MINUS any "
            "qualified HSA funding distribution (line 10). Box 2 straight on line 2 deducts the payroll money "
            "a second time. Box 3 runs FORWARD, not back: it is contributions made in the SUBSEQUENT year FOR "
            "this form's calendar year (January 1 to the April due date), so it belongs on this year's Form "
            "8889. Box 4 rollovers are NOT in boxes 1, 2 or 3 and are neither income nor deductible. Box 5 is "
            "the year-end fair market value — the figure the IRC 4973(a) cap on the 6% excess-contribution "
            "excise is measured against. The form is informational: 'Don't attach Form 5498-SA to your "
            "income tax return.'"
        ),
        boxes=[
            _b("trustee_tin", "TRUSTEE'S TIN", "tin"),
            _b("participant_tin", "PARTICIPANT'S TIN", "tin", required=True),
            _b("trustee_name", "TRUSTEE'S name and address", "text"),
            _b("1", "Box 1 — Employee's or self-employed person's Archer MSA contributions made in the calendar year and the subsequent year for the calendar year", "money"),
            _b("2", "Box 2 — Total contributions made in the calendar year", "money", required=True),
            _b("3", "Box 3 — Total HSA or Archer MSA contributions made in the subsequent year for the calendar year", "money"),
            _b("4", "Box 4 — Rollover contributions", "money"),
            _b("5", "Box 5 — Fair market value of HSA, Archer MSA, or MA MSA", "money"),
            _b("6_hsa", "Box 6 — HSA (account type checkbox)", "checkbox"),
            _b("6_archer_msa", "Box 6 — Archer MSA (account type checkbox)", "checkbox"),
            _b("6_ma_msa", "Box 6 — MA MSA (account type checkbox)", "checkbox"),
        ],
    ),
    DocSpec(
        # Phase I3. The two equity-compensation documents, box layout transcribed
        # from the real forms read 2026-08-26: f3922.pdf (Rev. April 2025) and
        # f3921.pdf (Rev. April 2025), plus their Instructions for Employee.
        kind="3922",
        title="Transfer of Stock Acquired Through an Employee Stock Purchase Plan Under Section 423(c)",
        source_url="https://www.irs.gov/forms-pubs/about-form-3922",
        status_note=(
            "NOTHING ON THIS FORM IS INCOME, AND NONE OF IT IS ON YOUR W-2 YET. 'No income is recognized "
            "when you exercise an option under an employee stock purchase plan' — the form exists so you "
            "can compute the SALE. Run calc op espp_disposition with box 1 (grant date), box 2 (exercise "
            "date), box 3 (grant-date FMV), box 4 (exercise-date FMV), box 5 (price paid), box 6 (shares) "
            "and box 8, plus the 1099-B sale date, price and box 1e. BOX 8 IS THE ONE PEOPLE MISS: it is "
            "the 'exercise price per share determined as if the option was exercised on the date shown in "
            "box 1', and it is filled in ONLY when the price was not fixed or determinable at grant, i.e. "
            "when the plan has a LOOKBACK. On a QUALIFYING disposition IRC 423(c)(2) measures the ordinary "
            "income against box 3 minus box 8, not box 3 minus box 5 — a different and usually larger "
            "number whenever the stock fell between grant and purchase. BOX 7 IS NOT THE SALE DATE: it is "
            "the date legal title was first transferred, which is what triggered this form; take the sale "
            "date from Form 1099-B box 1c. And the form's own reason for existing is a warning — the "
            "employer reports the discount here because the BROKER will not: the 1099-B basis is box 5 "
            "only, so filing it unadjusted taxes the discount twice."
        ),
        boxes=[
            _b("corporation_ein", "CORPORATION'S federal identification number", "ein"),
            _b("employee_tin", "EMPLOYEE'S identification number", "tin", required=True),
            _b("corporation_name", "CORPORATION'S name and address", "text"),
            _b("employee_name", "EMPLOYEE'S name", "text"),
            _b("account_number", "Account number (see instructions)", "text"),
            _b("1", "Box 1 — Date option granted", "text", required=True),
            _b("2", "Box 2 — Date option exercised", "text", required=True),
            _b("3", "Box 3 — Fair market value per share on grant date", "number", required=True),
            _b("4", "Box 4 — Fair market value per share on exercise date", "number", required=True),
            _b("5", "Box 5 — Exercise price paid per share", "number", required=True),
            # "number" rather than "int": an ESPP buys shares out of whole payroll
            # dollars, so box 6 is routinely fractional (Pub 525 Example 9 divides
            # $240 of deductions by a $20 price). "int" would reject that as a misread.
            _b("6", "Box 6 — No. of shares transferred", "number", required=True),
            _b("7", "Box 7 — Date legal title transferred", "text"),
            _b("8", "Box 8 — Exercise price per share determined as if the option was exercised on the date shown in box 1", "number"),
        ],
    ),
    DocSpec(
        kind="3921",
        title="Exercise of an Incentive Stock Option Under Section 422(b)",
        source_url="https://www.irs.gov/forms-pubs/about-form-3921",
        status_note=(
            "AN ISO IS NOT AN ESPP AND THE FORMULAS DO NOT TRANSFER. There is no built-in discount here — "
            "IRC 422(b)(4) requires the option price to be 'not less than the fair market value of the "
            "stock at the time such option is granted' — so box 3 vs box 4 is pure appreciation, not a "
            "bargain element. Two consequences the box values cannot carry. (1) AMT: 'When you exercise an "
            "ISO, you may have to include in alternative minimum taxable income a portion of the fair "
            "market value of the stock acquired through the exercise of the option' — (box 4 - box 3) x "
            "box 5 is a Form 6251 line 2i adjustment in the EXERCISE year even though nothing is on your "
            "W-2 and nothing was withheld, and your AMT basis then differs from your regular-tax basis "
            "forever after. No adjustment is required if you dispose of the stock in the same year you "
            "exercise (Pub 525). (2) On a disqualifying disposition the ordinary income is box 4 minus box "
            "3, but IRC 422(c)(2) CAPS it at the gain actually realised on a sale — a cap section 423 has "
            "no counterpart for, which is why calc op espp_disposition refuses to model ISOs. The regular "
            "tax basis is box 3 x box 5 plus any ordinary income recognised, and the 1099-B will report "
            "box 3 x box 5 alone."
        ),
        boxes=[
            _b("transferor_tin", "TRANSFEROR'S TIN", "tin"),
            _b("employee_tin", "EMPLOYEE'S TIN", "tin", required=True),
            _b("transferor_name", "TRANSFEROR'S name and address", "text"),
            _b("employee_name", "EMPLOYEE'S name", "text"),
            _b("account_number", "Account number (see instructions)", "text"),
            _b("1", "Box 1 — Date option granted", "text", required=True),
            _b("2", "Box 2 — Date option exercised", "text", required=True),
            _b("3", "Box 3 — Exercise price per share", "number", required=True),
            _b("4", "Box 4 — Fair market value per share on exercise date", "number", required=True),
            # "number" as in box 6 of Form 3922. Only in its file to the IRS does the company round: "Report whole numbers
            # only, using standard rounding rules as necessary" (Pub. 1220, Payee "B" Record for Form 3921).
            _b("5", "Box 5 — No. of shares transferred", "number", required=True),
            _b("6", "Box 6 — If other than TRANSFEROR, name, address, and TIN of corporation whose stock is being transferred", "text"),
        ],
    ),
    DocSpec(
        kind="1095-A",
        title="Health Insurance Marketplace Statement",
        source_url="https://www.irs.gov/forms-pubs/about-form-1095-a",
        status_note=(
            "Look at the two boxes at the top first. VOID checked: \"That Form 1095-A was sent in error\" — use neither "
            "this form nor the earlier one for that policy \"to figure your premium tax credit on Form 8962\". CORRECTED "
            "checked: use this form, not \"the original Form 1095-A you received for this policy\". Empty columns can be "
            "right. B (SLCSP): where no financial help was asked for and the Marketplace has a tool for the figure, it "
            "is told to \"leave column B blank\"; the figure then comes from that tool (Instructions for Form 8962), and "
            "a blank is never entered as 0. C (advance payments): it is empty when none were made. So 33B or 33C among "
            "the gaps may be the paper's own blank."
        ),
        boxes=[
            _b("void", "Header — VOID", "checkbox"),
            _b("corrected", "Header — CORRECTED", "checkbox"),
            # "text": "Enter the Marketplace state name or abbreviation" (Instructions for Form 1095-A, line 1).
            _b("marketplace_state", "Part I line 1 — Marketplace identifier (state name or abbreviation)", "text"),
            _b("policy_number", "Part I line 2 — Marketplace-assigned policy number", "text"),
            # Part III monthly rows (lines 21-32), columns A (premium) / B (SLCSP) / C (APTC).
            *[
                _b(f"{line}{col}", f"Part III line {line}{col.upper()} — {month} {label}", "money")
                for line, month in zip(
                    range(21, 33),
                    ("January", "February", "March", "April", "May", "June", "July",
                     "August", "September", "October", "November", "December"),
                )
                for col, label in (
                    ("a", "monthly enrollment premium"),
                    ("b", "SLCSP premium"),
                    ("c", "advance payment of PTC"),
                )
            ],
            _b("33a", "Line 33A — Annual premium total", "money", required=True),
            _b("33b", "Line 33B — Annual SLCSP premium total", "money", required=True),
            _b("33c", "Line 33C — Annual advance PTC total", "money", required=True),
        ],
    ),
    DocSpec(
        # The last common document extract_document did not support (ROADMAP
        # Phase B note). Part III layout transcribed from the 2025 Schedule K-1
        # (Form 1065), read page-by-page 2026-08-10.
        kind="K-1",
        more_boxes=True,
        title="Schedule K-1 (Form 1065) — Partner's Share of Income, Deductions, Credits, etc.",
        source_url="https://www.irs.gov/forms-pubs/about-schedule-k-1-form-1065",
        status_note=(
            "K-1 amounts can be LOSSES — enter them with a leading minus sign (a parenthesized "
            "reading is flagged invalid on purpose). Boxes 11, 13, 15 and 17 to 20 carry a code "
            "with its amount beside it: record both (\"A 500.00; C 1,200.00\"). An asterisk (*) or "
            "STMT says that the item is explained on an attached statement: read it too, never "
            "total the codes blind. Box 14 has codes as well: enter the amount beside code A, net "
            "earnings from self-employment, which drives SE tax (calc op se_tax); codes B and C are "
            "gross farming or fishing and gross nonfarm income for the optional methods — never add "
            "them and never pass them to se_tax. From 2021 a checked box 16 means a Schedule K-3 "
            "with international items is attached and must be read too. On the forms for 2019 and "
            "2020 box 16 is \"Foreign transactions\", codes with amounts (P foreign taxes paid, Q "
            "accrued), and box 21 is no tax. K-1s commonly arrive on extension (September): confirm the "
            "filing is not waiting on one before calling the document inventory complete."
        ),
        boxes=[
            _b("partnership_ein", "Part I item A — Partnership's employer identification number", "ein", required=True),
            _b("partnership_name", "Part I item B — Partnership's name, address, city, state, and ZIP code", "text"),
            _b("partner_tin", "Part II item E — Partner's SSN or TIN", "tin", required=True),
            _b("partner_name", "Part II item F — Name and address of partner", "text"),
            _b("foreign_partner", "Part II item H1 — Foreign partner (vs domestic)", "checkbox"),
            _b("1", "Box 1 — Ordinary business income (loss)", "money"),
            _b("2", "Box 2 — Net rental real estate income (loss)", "money"),
            _b("3", "Box 3 — Other net rental income (loss)", "money"),
            _b("4a", "Box 4a — Guaranteed payments for services", "money"),
            _b("4b", "Box 4b — Guaranteed payments for capital", "money"),
            _b("4c", "Box 4c — Total guaranteed payments", "money"),
            _b("5", "Box 5 — Interest income", "money"),
            _b("6a", "Box 6a — Ordinary dividends", "money"),
            _b("6b", "Box 6b — Qualified dividends", "money"),
            _b("6c", "Box 6c — Dividend equivalents", "money"),
            _b("7", "Box 7 — Royalties", "money"),
            _b("8", "Box 8 — Net short-term capital gain (loss)", "money"),
            _b("9a", "Box 9a — Net long-term capital gain (loss)", "money"),
            _b("9b", "Box 9b — Collectibles (28%) gain (loss)", "money"),
            _b("9c", "Box 9c — Unrecaptured section 1250 gain", "money"),
            _b("10", "Box 10 — Net section 1231 gain (loss)", "money"),
            _b("11", "Box 11 — Other income (loss) (code and amount; * or STMT: see the attached statement)", "text"),
            _b("12", "Box 12 — Section 179 deduction", "money"),
            _b("13", "Box 13 — Other deductions (code and amount; * or STMT: see the attached statement)", "text"),
            _b("14", "Box 14 — Self-employment earnings (loss), code A only", "money"),
            _b("15", "Box 15 — Credits (code and amount; * or STMT: see the attached statement)", "text"),
            _b("16", "Box 16 (2021 onward) — Schedule K-3 is attached if checked", "checkbox"),
            _b("16_foreign_transactions", "Box 16 (through 2020) — Foreign transactions (code and amount; P taxes paid, Q taxes accrued)", "text"),
            _b("17", "Box 17 — Alternative minimum tax (AMT) items (code and amount; * or STMT: see the attached statement)", "text"),
            _b("18", "Box 18 — Tax-exempt income and nondeductible expenses (code and amount; * or STMT: see the attached statement)", "text"),
            # "text": cash (code A) and property (code C) are two rows of one box.
            _b("19", "Box 19 — Distributions (code and amount; * or STMT: see the attached statement)", "text"),
            _b("20", "Box 20 — Other information (code and amount; * or STMT: see the attached statement)", "text"),
            # Through 2020 box 21 is "More than one activity for at-risk purposes", a check box.
            _b("21", "Box 21 (2021 onward) — Foreign taxes paid or accrued", "money"),
        ],
    ),
    # ── Phase I5. Document-extraction breadth (ROADMAP I5). Every box layout
    # below was read off the official form on irs.gov 2026-08-27, with the
    # form's own "Instructions for Payee/Recipient" and the filer instructions
    # read alongside it. Where a box's MEANING (not its dollar amount) moves
    # between revisions, the status_note says so, because a DocSpec carries one
    # layout and the filer's paper may be an older printing.
    DocSpec(
        # f1099k.pdf (Rev. December 2026) + i1099k.pdf (Rev. 12-2026), read
        # 2026-08-27, cross-checked against f1099k--2024.pdf (Rev. March 2024).
        kind="1099-K",
        more_boxes=True,
        title="Payment Card and Third Party Network Transactions",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-k",
        status_note=(
            "BOX 1a IS GROSS RECEIPTS, NOT INCOME, AND NOT EVEN NET RECEIPTS. The filer instructions "
            "define it as the total of reportable payment transactions 'without regard to any "
            "adjustments for credits, cash equivalents, discount amounts, fees, refunded amounts, "
            "shipping amounts, or any other amounts' — so a reseller's platform fees, refunds to "
            "buyers and shipping are all still inside box 1a and come off on Schedule C, and a "
            "personal-item resale at a LOSS still produces a box 1a. THE THRESHOLD IS A REPORTING "
            "RULE, NEVER A TAXABILITY RULE, and it has moved repeatedly — take it from the revision "
            "of the instructions that matches the filer's paper, never from memory. Instructions for "
            "Form 1099-K (Rev. 12-2026) state it as: a third party settlement organization must "
            "report only if, for the calendar year, 'the gross amount of total reportable payment "
            "transactions exceeds $20,000, and the total number of such transactions exceeds 200' "
            "(both conditions, AND). That de minimis binds TPSOs only — a merchant acquirer settling "
            "PAYMENT CARD transactions has no de minimis at all, so a card-accepting business gets a "
            "1099-K for any amount. Below the threshold NO form arrives and the income is still "
            "reportable: IRC 6050W displaces sections 6041/6041A for these payments and the de "
            "minimis threshold 'is disregarded' in deciding which section applies, so the payment "
            "does not fall back to a 1099-NEC or 1099-MISC either. Watch for DOUBLE COUNTING — the "
            "same gig receipts can appear on both a 1099-K and a 1099-NEC when more than one payer "
            "is involved; reconcile to the books, never add the forms. BOXES 6 AND 8 SWAPPED "
            "BETWEEN REVISIONS: on Rev. December 2026 (calendar year 2026) box 6 is 'State income tax "
            "withheld' and box 8 is 'State', while on every printing from 2019 to Rev. March 2024 (the "
            "years through 2025) box 6 is 'State' and box 8 is 'State income tax withheld'. Pass tax_year "
            "and the numbers on the paper: they are then read as that year prints them. The 2026 instructions to the "
            "filer still have the old order ('If you withheld state income tax on this payment, you may enter it in box "
            "8. In box 6, enter the abbreviated name of the state'), so a 2026 paper can have the state in box 6 and the "
            "tax in box 8: pass the amount as 6 and the state as 8, and say so. BOXES 1c AND 1d ARE NEW for "
            "calendar year 2026 (P.L. 119-21, section 70201) and are absent from every earlier "
            "printing: box 1c cash tips is a SUBSET of box 1a, not an addition to it, and feeds the "
            "qualified-tips deduction in Part II of Schedule 1-A (Form 1040) — but only if box 1d "
            "says so. A box 1d Treasury Tipped Occupation Code of 000 with no other code means the "
            "cash tips are NOT qualified tips: 'do not use the amount reported in box 1c for the "
            "deduction'. Which is why box 1d is a code, not a number — coerced to an integer, 000 "
            "would become 0 and the disqualifier would read as an unfilled box."
        ),
        boxes=[
            _b("filer_tin", "FILER'S TIN", "tin"),
            _b("payee_tin", "PAYEE'S TIN", "tin", required=True),
            _b("filer_name", "FILER'S name and address", "text"),
            _b("payee_name", "PAYEE'S name and address", "text"),
            _b("pse_name", "PSE'S name and telephone number", "text"),
            _b("account_number", "Account number (see instructions)", "text"),
            _b("filer_is_pse", "Check to indicate if FILER is a (an) — Payment settlement entity (PSE)", "checkbox"),
            _b("filer_is_epf", "Check to indicate if FILER is a (an) — Electronic payment facilitator (EPF)/Other third party", "checkbox"),
            # These two decide whether the de minimis in the status_note applies
            # at all: it binds third party network transactions, not payment card.
            _b("txn_payment_card", "Check to indicate transactions reported are — Payment card", "checkbox"),
            _b("txn_third_party_network", "Check to indicate transactions reported are — Third party network", "checkbox"),
            _b("1a", "Box 1a — Gross amount of payment card/third party network transactions", "money", required=True),
            _b("1b", "Box 1b — Card Not Present transactions", "money"),
            _b("1c", "Box 1c (2026 onward) — Cash tips", "money"),
            # "code", not "int": box 1d holds up to two Treasury Tipped Occupation
            # Codes and the code 000 is MEANINGFUL (it disqualifies box 1c from the
            # Schedule 1-A tips deduction). int coercion would turn "000" into 0.
            _b("1d_ttoc_1", "Box 1d (2026 onward) — TTOC (Treasury Tipped Occupation Code) 1", "code"),
            _b("1d_ttoc_2", "Box 1d (2026 onward) — TTOC (Treasury Tipped Occupation Code) 2", "code"),
            # Merchant category code: a 4-digit code, leading zeros load-bearing.
            _b("2", "Box 2 — Merchant category code", "code"),
            # "int": a count of transactions, so a fractional reading is a misread.
            _b("3", "Box 3 — Number of payment transactions", "int"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            *[
                _b(f"5{chr(ord('a') + i)}", f"Box 5{chr(ord('a') + i)} — {month}", "money")
                for i, month in enumerate(
                    ("January", "February", "March", "April", "May", "June", "July",
                     "August", "September", "October", "November", "December")
                )
            ],
            # Boxes 6-8 hold up to two states (two printed lines each); the first line is modelled, as on the W-2.
            # Without tax_year the types are the guardrail: dollars read into State, or a state read into the tax,
            # come back `invalid`.
            _b("6", "Box 6 (before 2026: box 8) — State income tax withheld (first of two state lines)", "money"),
            _b("7", "Box 7 — State identification no. (first of two state lines)", "text"),
            _b("8", "Box 8 (before 2026: box 6) — State (first of two state lines)", "state"),
        ],
    ),
    DocSpec(
        # f1099q.pdf (Rev. April 2025) + i1099q.pdf (Rev. 4-2025), read 2026-08-27,
        # with the form's own Instructions for Recipient.
        kind="1099-Q",
        title="Payments From Qualified Education Programs (Under Sections 529 and 530)",
        source_url="https://www.irs.gov/forms-pubs/about-form-1099-q",
        status_note=(
            "THE TRUSTEE DID NOT DECIDE WHETHER ANY OF THIS IS TAXABLE, AND MOST OF THE TIME IT IS "
            "NOT: 'Nontaxable distributions from CESAs and QTPs are not required to be reported on "
            "your income tax return. You must determine the taxability of any distribution.' A "
            "distribution spent on qualified education expenses appears on no line of the 1040 at "
            "all — so a box 1 that ties to tuition paid produces NO entry, and copying box 1 onto an "
            "income line is the error this form causes. ONLY BOX 2 CAN EVER BE INCOME. Box 1 is the "
            "gross distribution and 'is the total of the amounts shown in boxes 2 and 3' (box 3 = box "
            "1 - box 2), so box 3 basis is the beneficiary's own after-tax money and is never taxed. "
            "BLANK BOXES 2 AND 3 ARE CORRECT ON A COVERDELL, NOT A GAP: for CESA distributions the "
            "trustee is not required to figure earnings and basis — 'If earnings and basis are not "
            "reported for Coverdell ESA distributions, leave boxes 2 and 3 blank. Do not enter zero. "
            "Instead, you must report the fair market value (FMV) as of the end of the year in box 7' "
            "— and you then compute earnings yourself with the Coverdell ESA — Taxable Distributions "
            "and Basis worksheet in Pub. 970. A zero in box 2 on a Coverdell is therefore suspect, "
            "because the instruction is to leave it EMPTY. BOX 7 IS NOT A MONEY BOX: it carries the "
            "year-end FMV labelled 'FMV' and/or an OPTIONAL distribution code the trustee 'may, but "
            "[is] not required to' report and 'may abbreviate as needed' (e.g. 'distr. code 1'), so "
            "readings like 'FMV 12,345' and 'distr. code 2' are both correct and it is typed text. "
            "The codes: 1 distributions (including transfers), 2 excess contributions plus earnings "
            "taxable in the calendar year, 3 excess contributions plus earnings taxable in the prior "
            "calendar year, 4 disability, 5 death, 6 prohibited transaction. WHAT MAKES BOX 2 "
            "TAXABLE IS NOT ON THIS FORM. Under a QTP it is income if there was '(a) more than one "
            "transfer or rollover within any 12-month period with respect to the same beneficiary, or "
            "(b) a change in the designated beneficiary and the new designated beneficiary is not a "
            "family member'; under a CESA if the beneficiary changed to a non-family-member or one "
            "over age 30 (special-needs beneficiaries excepted). An additional 10% tax may apply — "
            "Form 5329. THE NUMBERS ARE THOSE OF REV. APRIL 2025 (tax year 2025 on). Rev. November 2019, the "
            "paper for 2019 to 2024, prints one box 4 (Trustee-to-trustee transfer), one box 5 with three "
            "check boxes, and the account value in a space without a number (pass it as 7). "
            "Box 4a (trustee-to-trustee: QTP to QTP, QTP to an ABLE account, CESA to CESA, "
            "CESA to QTP) and box 4b (QTP to a Roth IRA, new on this revision) "
            "mark moves that are generally NOT income, and 'in certain transfers from a CESA the box "
            "will be blank' — so an unchecked box 4a does not prove a distribution was spent. Boxes "
            "5a/5b/5c say which program it was and therefore WHICH RULEBOOK applies (private QTP, "
            "state QTP, Coverdell ESA). A checked box 6 means the RECIPIENT IS NOT THE DESIGNATED "
            "BENEFICIARY (IRC 529(e)(1)) — the taxable earnings then belong to the person named on "
            "this form, not to the student. THERE IS NO WITHHOLDING BOX ON THIS FORM: 'Earnings are "
            "not subject to backup withholding', so nothing here is a payment against the tax."
        ),
        boxes=[
            _b("payer_tin", "PAYER'S/TRUSTEE'S TIN", "tin"),
            _b("recipient_tin", "RECIPIENT'S TIN", "tin", required=True),
            _b("payer_name", "PAYER'S/TRUSTEE'S name and address", "text"),
            _b("recipient_name", "RECIPIENT'S name", "text"),
            _b("account_number", "Account number (see instructions)", "text"),
            _b("1", "Box 1 — Gross distribution", "money", required=True),
            # NOT required: on a Coverdell the trustee is instructed to leave
            # boxes 2 and 3 blank and report the FMV in box 7 instead.
            _b("2", "Box 2 — Earnings", "money"),
            _b("3", "Box 3 — Basis", "money"),
            _b("4a", "Box 4a (before 2025: box 4) — Type of transfer: Trustee-to-trustee", "checkbox", aliases=("4",)),
            _b("4b", "Box 4b (2025 onward) — Type of transfer: QTP to Roth IRA", "checkbox"),
            # No alias "5": the older paper has three check boxes under it.
            _b("5a", "Box 5a (before 2025: box 5) — Distribution is from: Private QTP", "checkbox"),
            _b("5b", "Box 5b (before 2025: box 5) — Distribution is from: State QTP", "checkbox"),
            _b("5c", "Box 5c (before 2025: box 5) — Distribution is from: Coverdell ESA", "checkbox"),
            _b("6", "Box 6 — Check if the recipient is not the designated beneficiary", "checkbox"),
            # "text", not "money": box 7 legitimately holds the year-end FMV
            # labelled "FMV" and/or an abbreviated distribution code, so a money
            # box would flag the trustee's own prescribed reading as invalid.
            _b("7", "Box 7 (before 2025: no number) — If the fair market value (FMV) is shown below, see Pub. 970, Tax Benefits for Education, for how to figure earnings (the trustee may also report a distribution code 1-6 in this box)", "text"),
        ],
    ),
    DocSpec(
        # fw2g.pdf (Rev. January 2026) + iw2g.pdf, Instructions for Forms W-2G and
        # 5754 (Rev. January 2026), read 2026-08-27; cross-checked against
        # fw2g--2021.pdf (Rev. 1-2021), and IRC 165(d) read at uscode.house.gov.
        kind="W-2G",
        title="Certain Gambling Winnings",
        source_url="https://www.irs.gov/forms-pubs/about-form-w-2-g",
        status_note=(
            "BOX 1 IS INCOME IN FULL AND THE LOSSES DO NOT COME OFF IT. Winnings go to the 'Other "
            "income' line of Schedule 1 (Form 1040) gross; gambling losses are a separate ITEMIZED "
            "deduction (Schedule A), so a filer taking the standard deduction reports every dollar of "
            "box 1 and deducts NOTHING. There is no netting on this form and no netting on the return "
            "— box 1 is per-payment gross winnings, and a losing year with one big hit still produces "
            "taxable income. THE LOSS PERCENTAGE CHANGED, so key it to the tax year, not to the "
            "form: IRC 165(d)(1) as rewritten by P.L. 119-21 §70114(a) allows a deduction that '(A) "
            "shall be equal to 90 percent of the amount of such losses during such taxable year, and "
            "(B) shall be allowed only to the extent of the gains from such transactions during such "
            "taxable year' — and §70114(b) applies that 'to taxable "
            "years beginning after December 31, 2025'. So TY2026 onward deducts 90% of losses capped "
            "at winnings (the Rev. January 2026 Instructions to Winner say '90% of your gambling "
            "losses'), while TY2025 and earlier take the pre-amendment rule, 'Losses from wagering "
            "transactions shall be allowed only to the extent of the gains from such transactions' — "
            "100%, same cap. 165(d)(2) sweeps 'any deduction otherwise allowable under this chapter "
            "incurred in carrying on any wagering transaction' into 'losses', which is what reaches a "
            "professional gambler's expenses. THE REPORTING THRESHOLD MOVES EVERY YEAR NOW AND IS "
            "NOT A TAXABILITY TEST: the Instructions for Forms W-2G and 5754 (Rev. 1-2026) state that "
            "'for calendar years after 2025, the minimum threshold amount for reporting certain "
            "payments and backup withholding on certain information returns, including the Form W-2G, "
            "will be adjusted yearly for inflation. The minimum threshold amount for payments made in "
            "calendar year 2026 is $2,000' — take later years from Pub. 1099, never from memory, and "
            "remember that winnings under the threshold arrive with NO W-2G and are income anyway. "
            "BOX 4 CAN BE ZERO ON A LARGE WIN: regular gambling withholding is 24% under IRC 3402(q) "
            "and applies only when the winnings minus the wager exceed $5,000 (and, for the "
            "300-times-the-wager games, that ratio too); below that the payer withholds nothing "
            "unless the winner gave no TIN, when IRC 3406 backup withholding applies at the same 24%. "
            "On a NONCASH prize the rate is 24% of FMV less the wager if the winner pays the "
            "withholding, but 31.58% if the PAYER pays it. Box 7 exists because 'identical wagers' "
            "are added together for reporting and withholding — the box 1 figure may already "
            "aggregate several tickets, and for bingo/keno/slots a payer may aggregate a whole gaming "
            "day onto one form. A NONRESIDENT ALIEN SHOULD NOT HAVE THIS FORM AT ALL: 'Use Form "
            "1042-S to report gambling winnings paid to nonresident aliens and foreign corporations' "
            "— a W-2G issued to an NRA signals the payer mis-classified the winner's status, and the "
            "1042-S route carries different (treaty-sensitive) withholding. Boxes 13-18 'are provided "
            "for your convenience only and need not be completed for the IRS', so blank state boxes "
            "prove nothing about a state filing duty."
        ),
        boxes=[
            _b("payer_tin", "PAYER'S TIN", "tin"),
            _b("payer_name", "PAYER'S name and address", "text"),
            _b("winner_name", "WINNER'S name", "text"),
            _b("1", "Box 1 — Reportable winnings", "money", required=True),
            # No "date" FieldType in this module (see Form 3921/3922 boxes 1-2):
            # dates stay text so an as-printed reading is never mangled.
            _b("2", "Box 2 — Date won", "text", required=True),
            _b("3", "Box 3 — Type of wager", "text"),
            _b("4", "Box 4 — Federal income tax withheld", "money"),
            _b("5", "Box 5 — Transaction", "text"),
            _b("6", "Box 6 — Race", "text"),
            _b("7", "Box 7 — Winnings from identical wagers", "money"),
            _b("8", "Box 8 — Cashier", "text"),
            # "This is required information" (Instructions for Forms W-2G and 5754).
            _b("9", "Box 9 — WINNER'S TIN", "tin", required=True),
            _b("10", "Box 10 — Window", "text"),
            _b("11", "Box 11 — First identification no.", "text"),
            _b("12", "Box 12 — Second identification no.", "text"),
            # "text", not "state": box 13 holds the state abbreviation AND the
            # payer's state id number in one box ("Enter the abbreviated name of
            # the state and your state identification number"), as on 1099-NEC box 6.
            _b("13", "Box 13 — State/Payer's state identification no.", "text"),
            _b("14", "Box 14 — State winnings", "money"),
            _b("15", "Box 15 — State income tax withheld", "money"),
            _b("16", "Box 16 — Local winnings", "money"),
            _b("17", "Box 17 — Local income tax withheld", "money"),
            _b("18", "Box 18 — Name of locality", "text"),
        ],
    ),
    DocSpec(
        # f1095b.pdf (2025) + its own Instructions for Recipient, read 2026-08-27.
        # 1095-B and 1095-C are DIFFERENT forms with different line numbering and
        # are kept as separate kinds for exactly that reason — see the 1095-C spec.
        kind="1095-B",
        title="Health Coverage",
        source_url="https://www.irs.gov/forms-pubs/about-form-1095-b",
        status_note=(
            "'DO NOT ATTACH TO YOUR TAX RETURN. KEEP FOR YOUR RECORDS.' — the form's own header. "
            "Nothing here is income, a deduction or a credit; it is proof of minimum essential "
            "coverage, and its whole value to a federal return is NEGATIVE: coverage reported here "
            "can make a household INELIGIBLE for the premium tax credit ('If individuals in your tax "
            "family are eligible for certain types of minimum essential coverage, you may not be "
            "eligible for the premium tax credit'), so reconcile it against any Form 1095-A before "
            "running the PTC. WHERE IT CAN CHANGE A NUMBER IS A STATE RETURN: the month checkboxes in "
            "Part IV column (e) are the per-person coverage evidence a state individual-mandate "
            "return needs, so read the grid per PERSON and per MONTH, not per household. Which "
            "states impose one, and what a gap month costs, is a STATE-LAW question this spec does "
            "not answer — check the year's state knowledge rather than assuming; the one regime the "
            "repo documents today is DC's Health Care Shared Responsibility payment (Schedule HSR), "
            "noted as not modelled in knowledge/states/dc. THE THREE FORMS ARE NOT INTERCHANGEABLE and the same coverage appears on "
            "exactly one of them: Marketplace coverage 'will generally be reported on a Form 1095-A "
            "rather than a Form 1095-B', and employer-sponsored coverage 'may be reported on a Form "
            "1095-C (Part III) rather than a Form 1095-B'. A 1095-B with a blank Part II is NORMAL, "
            "not incomplete: 'This part may also be left blank, even if you had employer-sponsored "
            "health coverage. If this part is blank, you do not need to fill in the information or "
            "return it to your employer or other coverage provider.' LINE 8 IS THE ONE CODE THAT MATTERS and 'only one letter "
            "will be entered': A SHOP, B employer-sponsored coverage, C government-sponsored program, "
            "D individual market insurance, E multiemployer plan, F other designated minimum "
            "essential coverage, G individual coverage HRA. Column (d) means 'covered for at least 1 "
            "day in EVERY month of the year' — one day of a month counts the whole month, so (d) and "
            "a full row of (e) checks are not the same claim, and a person covered only part of the "
            "year has (d) blank and column (e) filled instead. Column (c) date of birth 'will be "
            "entered ... only if the SSN or other TIN is not entered in column (b)', so a blank (c) "
            "is expected. Only ONE 1095-B is furnished for everyone on the policy, and it lists six "
            "covered individuals per page (lines 23-28) with a Part IV Continuation Sheet for more — "
            "a seven-person household's form is INCOMPLETE until the continuation sheet is read too. "
            "Line 9 is printed 'Reserved' and is deliberately not modelled here."
        ),
        boxes=[
            _b("1", "Line 1 — Name of responsible individual", "text"),
            _b("2", "Line 2 — Social security number (SSN) or other TIN", "tin", required=True),
            _b("3", "Line 3 — Date of birth (if SSN or other TIN is not available)", "text"),
            _b("4", "Line 4 — Street address (including apartment no.)", "text"),
            _b("5", "Line 5 — City or town", "text"),
            _b("6", "Line 6 — State or province", "text"),
            _b("7", "Line 7 — Country and ZIP or foreign postal code", "text"),
            # "code": a single letter A-G, never a number.
            _b("8", "Line 8 — Enter letter identifying Origin of the Health Coverage", "code", required=True),
            _b("10", "Line 10 — Part II Employer name", "text"),
            _b("11", "Line 11 — Part II Employer identification number (EIN)", "ein"),
            _b("16", "Line 16 — Part III Issuer or other coverage provider name", "text"),
            _b("17", "Line 17 — Part III Issuer employer identification number (EIN)", "ein"),
            _b("18", "Line 18 — Part III Contact telephone number", "text"),
            # Part IV, lines 23-28 (six covered individuals per page; a seventh
            # goes on the Continuation Sheet). Column (e) is a twelve-checkbox
            # month grid per person — the payload for a state-mandate return.
            *[
                box
                for line in range(23, 29)
                for box in (
                    _b(f"{line}a", f"Part IV line {line} col (a) — Name of covered individual", "text"),
                    _b(f"{line}b", f"Part IV line {line} col (b) — SSN or other TIN", "tin"),
                    _b(f"{line}c", f"Part IV line {line} col (c) — DOB (if SSN or other TIN is not available)", "text"),
                    _b(f"{line}d", f"Part IV line {line} col (d) — Covered all 12 months", "checkbox"),
                    *[
                        _b(f"{line}e_{m.lower()}", f"Part IV line {line} col (e) — Months of coverage: {m}", "checkbox")
                        for m in ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
                    ],
                )
            ],
        ],
    ),
    DocSpec(
        # f1095c.pdf (2025) + i109495c.pdf, Instructions for Forms 1094-C and
        # 1095-C (2025), read 2026-08-27. A SEPARATE kind from 1095-B: the line
        # numbers collide but mean different things (line 14 here is the offer
        # code; on the 1095-B there is no line 14 at all, and line 8 there has no
        # counterpart here), so one shared spec would mislabel both forms.
        kind="1095-C",
        title="Employer-Provided Health Insurance Offer and Coverage",
        source_url="https://www.irs.gov/forms-pubs/about-form-1095-c",
        status_note=(
            "'DO NOT ATTACH TO YOUR TAX RETURN. KEEP FOR YOUR RECORDS.' — and yet PART II DECIDES "
            "WHETHER A PREMIUM TAX CREDIT IS ALLOWED AT ALL, which is why these codes, not the "
            "dollars, are what has to be read. Line 14 'relates to eligibility for coverage subsidized "
            "by the premium tax credit', and an offer of affordable minimum-value coverage kills the "
            "PTC for the months offered even if the employee declined it and bought on the "
            "Marketplace instead — the classic false refund. LINE 14, CODE SERIES 1, ONE CODE PER "
            "MONTH: 1A qualifying offer, 1B self only, 1C employee + dependents (NOT spouse), 1D "
            "employee + spouse (NOT dependents), 1E employee + spouse + dependents, 1F coverage NOT "
            "providing minimum value, 1G not a full-time employee for any month but enrolled in "
            "self-insured coverage, 1H NO OFFER OF COVERAGE, 1J/1K conditional spouse offers, and "
            "1L-1U the individual coverage HRA codes (1L/1M/1N/1T priced off the employee's RESIDENCE "
            "ZIP, 1O/1P/1Q/1U off the PRIMARY EMPLOYMENT SITE ZIP; 1R an individual coverage HRA \"that is NOT "
            "affordable\"; 1S one \"offered to an individual who was not a full-time employee\"). 1I and 1V-1Z are "
            "'Reserved for future use'. Code 1G is entered in the All 12 Months box or in all twelve monthly boxes, "
            "never in some of them. LINE 16, CODE SERIES 2, 'only one code from Code Series 2 per "
            "calendar month': 2A employee not employed during the month, 2B not a full-time employee, "
            "2C ENROLLED in the coverage offered, 2D in a section 4980H(b) Limited Non-Assessment "
            "Period, 2E multiemployer interim rule relief, 2F Form W-2 affordability safe harbor, 2G "
            "federal poverty line safe harbor, 2H rate of pay safe harbor (2I reserved). ONLY 2C "
            "MATTERS TO THE FILER: 'Other than a code 2C, which reflects your enrollment in your "
            "employer's coverage, none of this information affects your eligibility for the premium "
            "tax credit' — line 16 is otherwise the employer's own 4980H defence, not the employee's "
            "tax fact. LINE 15 IS NOT WHAT THE EMPLOYEE PAID: it is 'the monthly cost to you for the "
            "lowest cost self-only minimum essential coverage providing minimum value that your "
            "employer offered you', so a family-coverage election makes the real payroll deduction "
            "much larger — and line 15 'will show an amount only if code 1B, 1C, 1D, 1E, 1J, 1K, 1L, "
            "1M, 1N, 1O, 1P, 1Q, 1T, or 1U is entered on line 14', so a BLANK line 15 next to a 1A or "
            "1H is correct. A LINE 15 OF 0.00 IS A REAL VALUE, NOT AN EMPTY BOX: 'If you were offered "
            "coverage but there is no cost to you for the coverage, this line will report \"0.00\"'. "
            "THE AFFORDABILITY PERCENTAGE IS INDEXED — never hardcode it: references to 9.5% 'are "
            "applied based on the percentage as indexed for purposes of applying the affordability "
            "thresholds under section 36B' and the instructions give it as '8.39% for plan years "
            "beginning in 2024, and 9.02% for plan years beginning in 2025'; take any other year from "
            "that year's instructions. PART III IS OFTEN LEGITIMATELY BLANK: 'Complete Part III ONLY "
            "if the ALE Member offers employer-sponsored, self-insured health coverage' — under an "
            "INSURED group plan the coverage months arrive on a Form 1095-B instead, so an empty Part "
            "III is not a missing roster. Column (d) means covered 'for at least one day in every "
            "month of the year'. MULTIPLE EMPLOYERS MEAN MULTIPLE FORMS, each covering only its own "
            "months — a job change produces two 1095-Cs and both must be read. Part III prints "
            "THIRTEEN rows (lines 18-30) and 'if there are more than 13 covered individuals, "
            "additional copies of page 3 ... may be used', so a larger household needs a second "
            "extract_document call for the extra page. THE FORM FOR 2019 HAS OTHER LINES. On the form for 2019 line 17 "
            "is the first covered individual, not a ZIP code: Part II ends with line 16 and asks for no age, and Part "
            "III has lines 17 to 22 on page 1 and 23 to 34 on its continuation sheet. Enter the person of line 17, and "
            "of lines 31 to 34, in a free row, and say so."
        ),
        boxes=[
            _b("1", "Line 1 — Name of employee", "text"),
            _b("2", "Line 2 — Social security number (SSN)", "ssn", required=True),
            _b("3", "Line 3 — Street address (including apartment no.)", "text"),
            _b("4", "Line 4 — City or town", "text"),
            _b("5", "Line 5 — State or province", "text"),
            _b("6", "Line 6 — Country and ZIP or foreign postal code", "text"),
            _b("7", "Line 7 — Name of employer (Applicable Large Employer Member)", "text"),
            _b("8", "Line 8 — Employer identification number (EIN)", "ein", required=True),
            _b("10", "Line 10 — Contact telephone number", "text"),
            # "int": an age in whole years.
            _b("employee_age_jan_1", "Part II (2020 onward) — Employee's Age on January 1", "int"),
            # "code", not "int": the form says "enter 2-digit number", so "01" must
            # survive as printed rather than being coerced to 1.
            _b("plan_start_month", "Part II — Plan Start Month (enter 2-digit number)", "code"),
            # Part II lines 14-17. Each line has an "All 12 Months" column PLUS a
            # box per month, and the two are alternatives, not duplicates: a code
            # in "All 12 Months" means the monthly boxes stay empty.
            *[
                _b(f"{line}_{col_key}", f"Part II line {line} ({line_label}) — {col_label}", type_)
                for line, line_label, type_ in (
                    ("14", "Offer of Coverage — enter required code", "code"),
                    ("15", "Employee Required Contribution", "money"),
                    ("16", "Section 4980H Safe Harbor and Other Relief — enter code, if applicable", "code"),
                    ("17", "ZIP Code; 2020 onward", "text"),
                )
                for col_key, col_label in (
                    ("all_12_months", "All 12 Months"),
                    *[(m.lower(), m) for m in ("Jan", "Feb", "Mar", "Apr", "May", "June",
                                               "July", "Aug", "Sept", "Oct", "Nov", "Dec")],
                )
            ],
            _b("part_iii_self_insured", "Part III — If employer-provided, self-insured coverage, check the box", "checkbox"),
            # Part III, lines 18-30 — THIRTEEN printed rows (the 1095-B prints six).
            *[
                box
                for line in range(18, 31)
                for box in (
                    _b(f"{line}a", f"Part III line {line} col (a) — Name of covered individual", "text"),
                    _b(f"{line}b", f"Part III line {line} col (b) — SSN or other TIN", "tin"),
                    _b(f"{line}c", f"Part III line {line} col (c) — DOB (if SSN or other TIN is not available)", "text"),
                    _b(f"{line}d", f"Part III line {line} col (d) — Covered all 12 months", "checkbox"),
                    *[
                        _b(f"{line}e_{m.lower()}", f"Part III line {line} col (e) — Months of coverage: {m}", "checkbox")
                        for m in ("Jan", "Feb", "Mar", "Apr", "May", "June",
                                  "July", "Aug", "Sept", "Oct", "Nov", "Dec")
                    ],
                )
            ],
        ],
    ),
    DocSpec(
        # f5498.pdf (2026) + i1099r.pdf, Instructions for Forms 1099-R and 5498
        # (2026), read 2026-08-27. DISTINCT KIND from the "5498-SA" spec above:
        # same number family, different form, different box meanings (box 5 here
        # is the IRA's Dec-31 FMV; box 5 there is the HSA/MSA FMV, and box 2
        # there is the HSA contribution total that has no counterpart here).
        kind="5498",
        title="IRA Contribution Information",
        source_url="https://www.irs.gov/forms-pubs/about-form-5498",
        status_note=(
            "THIS IS THE IRA FORM, NOT THE HSA ONE. If the paper says 'HSA, Archer MSA, or Medicare "
            "Advantage MSA Information' you want kind 5498-SA, whose boxes mean different things. A "
            "TRUMP ACCOUNT SPLITS ACROSS TWO FORMS and only one of them is this one: 'For a Trump "
            "account, Form 5498 is only used after the account beneficiary's growth period. Form "
            "5498-TA is used during the account beneficiary's growth period' — and Form 5498-TA is "
            "not modelled here. The form is "
            "informational and is not attached to a return ('keep for your records'), but TWO OF ITS "
            "BOXES DRIVE REAL CALCULATIONS. BOX 5 IS THE PRO-RATA DENOMINATOR: it is 'the FMV of the "
            "account on December 31', the figure Form 8606 line 6 wants, so run calc op ira_pro_rata "
            "with the box 5 totals of EVERY traditional/SEP/SIMPLE IRA the person owns — one "
            "account's box 5 is not the denominator, the sum is. AND BOX 5 IS NOT ALWAYS A DEC-31 "
            "VALUE: 'if a decedent's name is shown, the amount reported may be the FMV on the date of "
            "death', which silently corrupts the ratio if fed in as a year-end balance. BOX 3 IS THE "
            "CONVERSION: 'the amount converted from traditional IRAs to Roth IRAs' — the calc op "
            "roth_conversion / Form 8606 Part II figure. It is NOT in box 2: box 2 is rollovers "
            "'other than conversions done through a rollover contribution from a traditional IRA to a "
            "Roth IRA, which are reported in box 3'. THE YEAR CONVENTIONS OF THE CONTRIBUTION BOXES "
            "DISAGREE WITH EACH OTHER — this is the trap that makes people double-count. Box 1 is "
            "traditional IRA contributions FOR this year 'you made in [this year] and through April "
            "15' of the NEXT year, so the January-April window lands on THIS form; box 10 is Roth "
            "contributions on the same for-the-year basis ('Do not deduct on your income tax "
            "return'); but boxes 8 (SEP) and 9 (SIMPLE) run the OPPOSITE way, by deposit date — made "
            "in this year 'including contributions made in [this year] for [last year], but not "
            "including contributions made in [next year] for [this year]'. So a SEP contribution for "
            "this year deposited next March appears on NEXT year's Form 5498, and matching box 8 to a "
            "Schedule 1 deduction year by year fails. Box 1 EXCLUDES boxes 2-4, 8-10, 13a and 14a, so "
            "the boxes never sum to 'what I put in'. Box 6 is endowment contracts only and must be "
            "SUBTRACTED: 'Subtract this amount from your allowable IRA contribution included in box 1 "
            "to compute your IRA deduction.' Box 7 only 'MAY show the kind of IRA', so unchecked "
            "boxes prove nothing about the account type. BOX 11 IS ABOUT NEXT YEAR AND ITS SILENCE IS "
            "NOT SAFETY: it flags an RMD due for the FOLLOWING year, and 'an RMD may be required even "
            "if the box is not checked'. Box 13a is a late (over-60-day) rollover or a postponed "
            "contribution for a prior year and 'is not reported in box 1 or box 2'; box 13b is the "
            "year it was credited to (blank when box 13a is a late rollover, which is how a "
            "prior-year contribution gets mis-dated) and box 13c its code — FD federally designated "
            "disaster, PO qualified plan loan offset rollover, SC self-certified late rollover, plus "
            "the combat-zone codes EO13239, EO12744, PL115-97 and EO13119/PL106-21. Box 14a is a "
            "repayment of a qualified reservist, disaster, birth-or-adoption, first-time-home, "
            "emergency-personal-expense, domestic-abuse or terminally-ill distribution, coded in box "
            "14b as QR, DD, BA, HP, EP, DA or TI. Boxes 15a/15b flag hard-to-value holdings (A "
            "non-tradable stock, B non-traded debt, C LLC interest, D real estate, E partnership or "
            "trust interest, F non-exchange option, G other asset with no readily available FMV, H "
            "more than two of A-G) — their presence means the box 5 FMV is an ESTIMATE, and a "
            "conversion priced off an estimate is a return-level risk."
        ),
        boxes=[
            _b("trustee_tin", "TRUSTEE'S/ISSUER'S TIN", "tin"),
            _b("participant_tin", "PARTICIPANT'S TIN", "tin", required=True),
            _b("trustee_name", "TRUSTEE'S/ISSUER'S name and address", "text"),
            _b("participant_name", "PARTICIPANT'S name", "text"),
            _b("account_number", "Account number (see instructions)", "text"),
            _b("1", "Box 1 — IRA contributions (other than amounts in boxes 2-4, 8-10, 13a, and 14a)", "money"),
            _b("2", "Box 2 — Rollover contributions", "money"),
            _b("3", "Box 3 — Roth IRA conversion amount", "money"),
            _b("4", "Box 4 — Recharacterized contributions", "money"),
            # Required: the trustee must value every IRA annually and report the
            # Dec-31 FMV, and it is the figure Form 8606 line 6 / ira_pro_rata needs.
            _b("5", "Box 5 — FMV of account", "money", required=True),
            _b("6", "Box 6 — Life insurance cost included in box 1", "money"),
            # The box 7 account-type set, treated like Form 1099-SA box 5.
            _b("7_ira", "Box 7 — IRA (account type checkbox)", "checkbox"),
            _b("7_sep", "Box 7 — SEP (account type checkbox)", "checkbox"),
            _b("7_simple", "Box 7 — SIMPLE (account type checkbox)", "checkbox"),
            _b("7_roth_ira", "Box 7 — Roth IRA (account type checkbox)", "checkbox"),
            _b("8", "Box 8 — SEP contributions", "money"),
            _b("9", "Box 9 — SIMPLE contributions", "money"),
            _b("10", "Box 10 — Roth IRA contributions", "money"),
            _b("11", "Box 11 — Check if RMD for the following year (printed with that year's digits, e.g. \"Check if RMD for 2027\" on the 2026 form)", "checkbox"),
            _b("12a", "Box 12a — RMD date", "text"),
            _b("12b", "Box 12b — RMD amount", "money"),
            _b("13a", "Box 13a — Postponed/late contrib.", "money"),
            # "int": the year a postponed contribution was credited to.
            _b("13b", "Box 13b — Year", "int"),
            _b("13c", "Box 13c — Code", "code"),
            _b("14a", "Box 14a — Repayments", "money"),
            _b("14b", "Box 14b — Code", "code"),
            _b("15a", "Box 15a — FMV of certain specified assets", "money"),
            # "code", plural on the form ("Code(s)"): more than one letter can appear.
            _b("15b", "Box 15b — Code(s)", "code"),
        ],
    ),
    # JR2c: the custodian's OWN statements — not an IRS form, so the layout cites the
    # Instructions for Forms 1099-R and 5498 (2026), Specific Instructions for Form 5498 and
    # JP3a: the pay stub. Not an IRS form; the W-2 instructions set what it can prove ("Calendar year basis").
    DocSpec(
        kind="paystub",
        title="Pay stub (the employer's earnings statement)",
        source_url="https://www.irs.gov/pub/irs-pdf/iw2w3.pdf",
        status_note=(
            "Not an IRS form: the employer's own earnings statement. Its YTD figures are authoritative only THROUGH "
            "its pay date — \"The entries on Form W-2 must be based on wages paid during the calendar year\" and "
            "wages for late December \"paid on January 1, 2027\" belong on \"the 2027 Form W-2\" (Instructions "
            "for Forms W-2 and W-3 (2026), Calendar year basis). YTD gross is NOT box 1: box 1 must \"not include "
            "elective deferrals (such as employee contributions to a section 401(k) or 403(b) plan)\", and the "
            "cafeteria-plan, HSA, FSA and commuter reductions come out of boxes 1, 3 and 5. For the HSA that is so only "
            "THROUGH THE CAFETERIA PLAN: other employee contributions to an HSA \"are includible in income as wages and "
            "are subject to federal income tax withholding and social security and Medicare taxes\", so an after-tax "
            "HSA deduction does not go in hsa_ytd. A 403(b) has fields of its own: its pre-tax part is code E in box 12 "
            "and its Roth part code BB, not the 401(k)'s D and AA. Record the per-period "
            "deductions on Profile.employment; project the rest of the year by PAY date, never by annualizing a "
            "job that has ended."
        ),
        boxes=[
            _b("employer_name", "Employer", "text", required=True),
            _b("pay_date", "Pay date (YYYY-MM-DD)", "text", required=True),
            _b("period_start", "Pay period start (YYYY-MM-DD)", "text"),
            _b("period_end", "Pay period end (YYYY-MM-DD)", "text"),
            _b("gross_current", "Gross pay — this period", "money"),
            _b("gross_ytd", "Gross pay — year to date", "money", required=True),
            _b("federal_withholding_current", "Federal income tax — this period", "money"),
            _b("federal_withholding_ytd", "Federal income tax — year to date", "money"),
            _b("social_security_current", "Social security tax — this period", "money"),
            _b("social_security_ytd", "Social security tax — year to date", "money"),
            _b("medicare_current", "Medicare tax — this period", "money"),
            _b("medicare_ytd", "Medicare tax — year to date", "money"),
            _b("state_withholding_ytd", "State income tax — year to date", "money"),
            _b("pretax_401k_ytd", "401(k) pre-tax — year to date", "money"),
            _b("roth_401k_ytd", "401(k) Roth — year to date", "money"),
            _b("pretax_403b_ytd", "403(b) pre-tax — year to date", "money"),
            _b("roth_403b_ytd", "403(b) Roth — year to date", "money"),
            _b("section_125_ytd", "Cafeteria-plan (section 125) premiums — year to date", "money"),
            _b("hsa_ytd", "HSA through the cafeteria plan (pre-tax) — year to date", "money"),
            _b("health_fsa_ytd", "Health FSA — year to date", "money"),
            _b("dependent_care_fsa_ytd", "Dependent care FSA — year to date", "money"),
            _b("commuter_ytd", "Commuter (section 132(f)) — year to date", "money"),
            _b("net_pay_current", "Net pay — this period", "money"),
        ],
    ),
    # "Statements to participants" (read 2026-09-27), which set when each arrives.
    DocSpec(
        kind="IRA custodian statement",
        title="IRA custodian statement (a trade or transfer confirmation, or the year-end value statement)",
        source_url="https://www.irs.gov/instructions/i1099r",
        status_note=(
            "Not an IRS form: the custodian's own confirmation or year-end statement. FORM 5498 COMES AFTER THE DUE "
            "DATE: the custodian files it \"with the IRS by May 31, 2027\" (for 2026) and \"Contribution information "
            "for all other types of IRAs must be provided by May 31, 2027\", while \"you must provide a statement to "
            "each participant by February 1, 2027. The statement must show the value of the participant's account as "
            "of December 31, 2026\" (Instructions for Forms 1099-R and 5498 (2026)). So the YEAR-END statement "
            "(statement_type year_end_fmv) is the December 31 value Form 8606 line 6 needs before the 5498 exists: "
            "pass every traditional/SEP/SIMPLE IRA's statement to taxfill_core.extract."
            "dec31_total_value_from_statements, which sums them into dec31_total_value for calc ops ira_pro_rata and "
            "roth_conversion and keeps each statement's provenance. A CONFIRMATION (trade_confirmation or "
            "transfer_confirmation) dates a move: a recharacterization's transfer_date, and its amount as the "
            "'confirmation' reading calc op ira_recharacterization reconciles, before the 1099-R arrives."
        ),
        boxes=[
            _b("statement_type", "Statement type: trade_confirmation | transfer_confirmation | year_end_fmv", "code",
               required=True),
            _b("custodian", "Custodian (trustee) name", "text"),
            _b("account_type", "Account type: traditional | roth (also a Roth SEP or Roth SIMPLE IRA) | sep | simple", "code", required=True),
            _b("account_number", "Account number (last digits)", "text"),
            _b("transaction_date", "Trade or transfer date (YYYY-MM-DD)", "text"),
            _b("transaction_type",
               "Transaction: contribution | recharacterization | conversion | distribution | rollover | transfer", "code"),
            _b("amount", "Amount of the transaction", "money"),
            _b("from_account", "From account", "text"),
            _b("to_account", "To account", "text"),
            _b("contribution_year", "Tax year the contribution is for", "int"),
            _b("fmv_date", "Value as of (YYYY-MM-DD)", "text"),
            _b("fmv", "Account value (fair market value)", "money"),
        ],
    ),
    # ── The other two Schedule K-1s (ROADMAP I5: "only the 1065 layout ships, so
    # an S-corp or trust K-1 has no structured path").
    #
    # NAMING: the existing spec keeps the bare kind "K-1" and stays the Form 1065
    # (partnership) layout, untouched, because every caller of it passes that
    # exact string. The two new siblings are keyed with the entity in the name.
    # Renaming the 1065 one to "K-1 (1065)" for symmetry would have broken those
    # callers, so the asymmetry is deliberate and is pinned by a test.
    #
    # This is not cosmetic: the SAME BOX NUMBER means different things on the
    # three forms. Box 14 is self-employment earnings on the 1065 K-1 but
    # "Schedule K-3 is attached" on the 1120-S K-1; box 16 is "Schedule K-3 is
    # attached" on the 1065 K-1 but "Items affecting shareholder basis" on the
    # 1120-S K-1. One shared spec would mislabel both.
    DocSpec(
        # f1120ssk.pdf (Schedule K-1 (Form 1120-S) 2025) + i1120ssk.pdf,
        # Instructions for Schedule K-1 (Form 1120-S) (2025), read 2026-08-27.
        kind="K-1 (1120-S)",
        title="Schedule K-1 (Form 1120-S) — Shareholder's Share of Income, Deductions, Credits, etc.",
        source_url="https://www.irs.gov/forms-pubs/about-schedule-k-1-form-1120-s",
        status_note=(
            "THIS IS THE S-CORPORATION K-1 AND IT IS NOT THE PARTNERSHIP ONE — kind 'K-1' is the Form "
            "1065 layout and the box numbers DISAGREE. On this form box 14 is (from 2021) 'Schedule K-3 is "
            "attached if checked' (on the 1065 K-1 that is box 16), and box 16 is 'Items affecting "
            "shareholder basis' (on the 1065 K-1 that is box 19, Distributions). Reading an 1120-S "
            "K-1 against the 1065 layout therefore silently converts a K-3 flag into "
            "self-employment earnings. THERE IS NO SELF-EMPLOYMENT BOX HERE AT ALL, BY DESIGN: 'Your "
            "share of S corporation income isn't self-employment income and it isn't subject to "
            "self-employment tax.' Do NOT run calc op se_tax on box 1 — that is the single most "
            "expensive error available on this form, and it is what a partnership-trained reading "
            "produces. The shareholder's labour is paid as W-2 WAGES instead, so a shareholder-employee "
            "with box 1 income and no W-2 raises a reasonable-compensation question this form cannot "
            "answer. "
            "There are also no guaranteed-payment boxes (the 1065 K-1's boxes 4a-4c) for the same "
            "reason. LOSSES ARE OFTEN NOT DEDUCTIBLE IN THE YEAR SHOWN, and the form warns of it: 'The "
            "amount of loss and deduction you may claim on your tax return may be less than the "
            "amount reported on Schedule K-1. It is the shareholder's responsibility to consider and "
            "apply any applicable limitations.' Three gates run in order — the IRC 1366(d) basis limit "
            "(stock plus loans YOU made to the corporation; use Form 7203, S Corporation Shareholder "
            "Stock and Debt Basis Limitations; disallowed amounts carry forward indefinitely), then "
            "at-risk (Form 6198), then passive activity. Box 16 code D distributions REDUCE that "
            "basis, and a distribution beyond basis is gain, which is why item I (loans from "
            "shareholder) and box 16 have to be read together rather than skipped as boilerplate. "
            "Enter losses with a leading MINUS SIGN — a parenthesized reading is flagged invalid on "
            "purpose. Boxes 10, 12, 13 and 15 to 17 carry a code with its amount beside it: record both "
            "(\"A 500.00; D 1,200.00\"). An asterisk (*) or STMT says that the item is explained on an "
            "attached statement: read it too, never total the codes blind. From 2021 a checked box "
            "14 means a Schedule K-3 with international items is attached and must be read too; on the "
            "forms for 2019 and 2020 box 14 is \"Foreign transactions\", codes with amounts (P foreign "
            "taxes paid, Q accrued). The letters of Parts I and II changed with the years: each label "
            "says them, and the form for 2019 has no share counts and no loans. "
            "A checked box 18 ('More than one activity for at-risk purposes') or box 19 ('More than one "
            "activity for passive activity purposes') "
            "means the single figures on this face are AGGREGATES of separate activities that must be "
            "split per the attached statement before any limitation is applied. Gain or loss on "
            "selling the stock itself 'may be net investment income under section 1411' (Form 8960) "
            "and is not on this form. S-corp K-1s commonly arrive on extension (September): confirm "
            "the filing is not waiting on one before calling the document inventory complete."
        ),
        boxes=[
            _b("final_k1", "Header — Final K-1", "checkbox"),
            _b("amended_k1", "Header — Amended K-1", "checkbox"),
            _b("corporation_ein", "Part I item A — Corporation's employer identification number", "ein", required=True),
            _b("corporation_name", "Part I item B — Corporation's name, address, city, state, and ZIP code", "text"),
            _b("irs_center", "Part I item C — IRS Center where corporation filed return", "text"),
            # "number", not "int", for every share count on this form: fractional
            # shares are possible and an int box would reject a correct reading
            # (the Form 3922 box 6 precedent).
            _b("d_shares_beginning", "Part I item D (2021 onward) — Corporation's total number of shares, beginning of tax year", "number"),
            _b("d_shares_end", "Part I item D (2021 onward) — Corporation's total number of shares, end of tax year", "number"),
            _b("shareholder_tin", "Part II item E (2019-2020: item D) — Shareholder's identifying number", "tin", required=True),
            _b("shareholder_name", "Part II item F1 (2021-2023: item F; 2019-2020: item E) — Shareholder's name, address, city, state, and ZIP code", "text"),
            _b("f2_responsible_tin", "Part II item F2 (2024 onward) — If the shareholder is a disregarded entity, trust, estate, or nominee: TIN of the person responsible for reporting", "tin"),
            _b("f2_responsible_name", "Part II item F2 (2024 onward) — Name of the person responsible for reporting", "text"),
            _b("f3_entity_type", "Part II item F3 (2024 onward) — What type of entity is this shareholder?", "text"),
            # "text": a percentage, as with Form 1042-S box 3b (tax rate). The 2019 form calls it "Shareholder's
            # percentage of stock ownership for tax year".
            _b("g_allocation_percentage", "Part II item G (2019-2020: item F) — Current year allocation percentage", "text"),
            _b("h_shares_beginning", "Part II item H (2021 onward; 2020: item G) — Shareholder's number of shares, beginning of tax year", "number"),
            _b("h_shares_end", "Part II item H (2021 onward; 2020: item G) — Shareholder's number of shares, end of tax year", "number"),
            _b("i_loans_beginning", "Part II item I (2021 onward; 2020: item H) — Loans from shareholder, beginning of tax year", "money"),
            _b("i_loans_end", "Part II item I (2021 onward; 2020: item H) — Loans from shareholder, end of tax year", "money"),
            _b("1", "Box 1 — Ordinary business income (loss)", "money"),
            _b("2", "Box 2 — Net rental real estate income (loss)", "money"),
            _b("3", "Box 3 — Other net rental income (loss)", "money"),
            _b("4", "Box 4 — Interest income", "money"),
            _b("5a", "Box 5a — Ordinary dividends", "money"),
            _b("5b", "Box 5b — Qualified dividends", "money"),
            _b("6", "Box 6 — Royalties", "money"),
            _b("7", "Box 7 — Net short-term capital gain (loss)", "money"),
            _b("8a", "Box 8a — Net long-term capital gain (loss)", "money"),
            _b("8b", "Box 8b — Collectibles (28%) gain (loss)", "money"),
            _b("8c", "Box 8c — Unrecaptured section 1250 gain", "money"),
            _b("9", "Box 9 — Net section 1231 gain (loss)", "money"),
            _b("10", "Box 10 — Other income (loss) (code and amount; * or STMT: see the attached statement)", "text"),
            _b("11", "Box 11 — Section 179 deduction", "money"),
            _b("12", "Box 12 — Other deductions (code and amount; * or STMT: see the attached statement)", "text"),
            _b("13", "Box 13 — Credits (code and amount; * or STMT: see the attached statement)", "text"),
            _b("14", "Box 14 (2021 onward) — Schedule K-3 is attached if checked", "checkbox"),
            _b("14_foreign_transactions", "Box 14 (through 2020) — Foreign transactions (code and amount; P taxes paid, Q taxes accrued)", "text"),
            _b("15", "Box 15 — Alternative minimum tax (AMT) items (code and amount; * or STMT: see the attached statement)", "text"),
            _b("16", "Box 16 — Items affecting shareholder basis (code and amount; code D is distributions)", "text"),
            _b("17", "Box 17 — Other information (code and amount; * or STMT: see the attached statement)", "text"),
            _b("18", "Box 18 — More than one activity for at-risk purposes", "checkbox"),
            _b("19", "Box 19 — More than one activity for passive activity purposes", "checkbox"),
        ],
    ),
    DocSpec(
        # f1041sk1.pdf (Schedule K-1 (Form 1041) 2025), its own page-2 code map,
        # and i1041sk1.pdf (Instructions for Schedule K-1 (Form 1041) for a
        # Beneficiary Filing Form 1040 or 1040-SR), read 2026-08-27.
        kind="K-1 (1041)",
        title="Schedule K-1 (Form 1041) — Beneficiary's Share of Income, Deductions, Credits, etc.",
        source_url="https://www.irs.gov/instructions/i1041sk1",
        status_note=(
            "THIS IS THE ESTATE/TRUST K-1 AND ITS BOX NUMBERS SHARE ALMOST NOTHING WITH THE OTHER "
            "TWO — kind 'K-1' is the Form 1065 partnership layout and 'K-1 (1120-S)' the S "
            "corporation one. Here box 1 is INTEREST income (not ordinary business income, which is "
            "box 6), box 3/4a are the capital gains (boxes 8/9a on the 1065 K-1), and box 14 is "
            "'Other information' rather than self-employment earnings or a K-3 flag. THERE IS NO "
            "SCHEDULE K-3 CHECKBOX ON THIS FORM AT ALL: foreign taxes arrive as box 14 CODE B and go "
            "to Schedule 3 (Form 1040), line 1 or Schedule A, line 6 — this form is one of the payee "
            "statements that can qualify a filer for the IRC 904(j) de-minimis election, so run calc "
            "op foreign_tax_credit_election before starting Form 1116. USUALLY YOU DO NOT ATTACH IT, "
            "BUT SOMETIMES YOU MUST: 'Keep it for your records. Don't file it with your tax return, "
            "unless backup withholding was reported in box 13, code B' — and that code says 'attach a "
            "copy of Schedule K-1 (Form 1041) to your return'. TWO BOXES ARE PAYMENTS, NOT INCOME, "
            "and they are the ones most often missed because they sit inside a code box: box 13 code A "
            "'Credit for estimated taxes' goes on Form 1040 line 26 and code B 'Credit for backup "
            "withholding' on line 25c. Code A only exists because the fiduciary made an election — "
            "'Form 1041-T, Allocation of Estimated Tax Payments to Beneficiaries, must be timely "
            "filed by the fiduciary for the beneficiary to get the credit' — which is what item D "
            "records, so item D and box 13 must be read together. LOSSES GENERALLY DO NOT PASS "
            "THROUGH: read the printed captions, which say 'Net short-term capital gain' and 'Net "
            "long-term capital gain' with NO '(loss)' — unlike the 1065 and 1120-S K-1s. A trust's "
            "losses reach the beneficiary only on TERMINATION, through box 11, and only when item E "
            "('final Form 1041') is checked: 'Excess deductions on termination occur only during the "
            "last' tax year, and IRC 1212 lets 'the beneficiary succeeding to the property ... deduct "
            "any unused capital loss carryover'. Boxes 9 and 11 to 14 carry a code with its amount beside "
            "it: record both (\"A 500.00; C 1,200.00\"); an asterisk (*) or STMT says that the item is "
            "explained on an attached statement. The box 11 codes (2020 onward) are the whole payload of a "
            "final-year "
            "K-1: A excess deductions - section 67(e) expenses (Schedule 1 (Form 1040), line 24k), B "
            "excess deductions - non-miscellaneous itemized deductions, C short-term capital loss "
            "carryover (Schedule D line 5), D long-term capital loss carryover (Schedule D line 12), "
            "E net operating loss carryover - regular tax (Schedule 1 line 8a), F net operating loss "
            "carryover - minimum tax (Form 6251 line 2f). The form for 2019: A excess deductions, B "
            "short-term and C long-term capital loss carryover, D net operating loss carryover - regular "
            "tax, E net operating loss carryover - minimum tax. The line numbers in this note are those of "
            "the 2025 forms. Miss the codes and a terminating trust's "
            "deductions are lost for good. Other codes worth naming: box 9 directly apportioned "
            "deductions A depreciation, B depletion, C amortization; box 14 A tax-exempt interest "
            "(Form 1040 line 2a), E net investment income (Form 4952 line 4a), H adjustment for "
            "section 1411 net investment income (Form 8960 line 7), I section 199A information. Box "
            "10's estate tax deduction goes to Schedule A line 16 (line 17e from 2026), so it needs ITEMIZING to be worth "
            "anything. Boxes 5-8 land on Schedule E line 33 and the form itself warns that the face is "
            "not enough: 'A statement must be attached showing the beneficiary's share of income and "
            "directly apportioned deductions from each business, rental real estate, and other rental "
            "activity' — never total a code box blind. Item H distinguishes a DOMESTIC from a FOREIGN "
            "beneficiary, which changes the withholding and reporting regime entirely. Estate and "
            "trust K-1s are the latest-arriving documents in the calendar (a fiscal-year estate can "
            "issue one mid-year): confirm the filing is not waiting on one before calling the "
            "document inventory complete."
        ),
        boxes=[
            _b("final_k1", "Header — Final K-1", "checkbox"),
            _b("amended_k1", "Header — Amended K-1", "checkbox"),
            _b("estate_trust_ein", "Part I item A — Estate's or trust's employer identification number", "ein", required=True),
            _b("estate_trust_name", "Part I item B — Estate's or trust's name", "text"),
            _b("fiduciary_name", "Part I item C — Fiduciary's name, address, city, state, and ZIP code", "text"),
            _b("d_form_1041t_filed", "Part I item D — Check if Form 1041-T was filed", "checkbox"),
            _b("d_form_1041t_date", "Part I item D — Date Form 1041-T was filed", "text"),
            _b("e_final_form_1041", "Part I item E — Check if this is the final Form 1041 for the estate or trust", "checkbox"),
            _b("beneficiary_tin", "Part II item F — Beneficiary's identifying number", "tin", required=True),
            _b("beneficiary_name", "Part II item G — Beneficiary's name, address, city, state, and ZIP code", "text"),
            _b("h_domestic_beneficiary", "Part II item H — Domestic beneficiary", "checkbox"),
            _b("h_foreign_beneficiary", "Part II item H — Foreign beneficiary", "checkbox"),
            _b("1", "Box 1 — Interest income", "money"),
            _b("2a", "Box 2a — Ordinary dividends", "money"),
            _b("2b", "Box 2b — Qualified dividends", "money"),
            # The captions carry NO "(loss)" — that is the printed form, and the
            # reason is substantive (see status_note): losses pass through only on
            # termination, via box 11 codes C and D (B and C in 2019).
            _b("3", "Box 3 — Net short-term capital gain", "money"),
            _b("4a", "Box 4a — Net long-term capital gain", "money"),
            _b("4b", "Box 4b — 28% rate gain", "money"),
            _b("4c", "Box 4c — Unrecaptured section 1250 gain", "money"),
            _b("5", "Box 5 — Other portfolio and nonbusiness income", "money"),
            _b("6", "Box 6 — Ordinary business income", "money"),
            _b("7", "Box 7 — Net rental real estate income", "money"),
            _b("8", "Box 8 — Other rental income", "money"),
            _b("9", "Box 9 — Directly apportioned deductions (code and amount; A depreciation, B depletion, C amortization)", "text"),
            _b("10", "Box 10 — Estate tax deduction", "money"),
            _b("11", "Box 11 — Final year deductions (code and amount; * or STMT: see the attached statement)", "text"),
            _b("12", "Box 12 — Alternative minimum tax adjustment (code and amount; * or STMT: see the attached statement)", "text"),
            _b("13", "Box 13 — Credits and credit recapture (code and amount; A estimated taxes, B backup withholding)", "text"),
            _b("14", "Box 14 — Other information (code and amount; * or STMT: see the attached statement)", "text"),
        ],
    ),
]

DOC_SPECS: dict[str, DocSpec] = {s.kind: s for s in _SPECS}


class ExtractedField(BaseModel):
    """One box after structuring: typed value (or None), status, and provenance."""

    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    type: FieldType
    value: Any = Field(default=None, description="Coerced value, or None when the box was not read.")
    raw: Any = Field(default=None, description="The exact reading the agent passed, before coercion.")
    status: Literal["ok", "missing", "invalid"] = "ok"
    provenance: Provenance


class ExtractedDocument(BaseModel):
    """A structured, provenance-tagged document reading for the confirm step."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    file: str
    page: int | None = None
    title: str
    citation: dict[str, str]
    fields: list[ExtractedField]
    gaps: list[str] = Field(default_factory=list, description="Required boxes not read (or read as invalid).")
    unexpected: list[str] = Field(default_factory=list, description="Keys the agent passed that aren't on this form.")
    findings: list[Finding] = Field(
        default_factory=list,
        description="Semantic checks on the reading (JR1) — a flagged box keeps its 'ok' status: a payer error is a "
        "real reading, and the message says to request a CORRECTED form.",
    )
    interpretation: Box7Interpretation | None = Field(
        default=None, description="Form 1099-R: what the box 7 codes mean for tax_year (JR1)."
    )
    caveat: str


_MONEY_RE = re.compile(r"[,$\s]")
_NUMBER_RE = re.compile(r"\$?((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)")
_DIGITS_RE = re.compile(r"\D")


# No document box holds a quadrillion dollars. "NaN", "Infinity" and "1e999999999" parse as Decimals, and passing them
# as readings crashed the box 8 check (NaN cannot be compared) or hung on formatting and int() (Phase K JK5).
def _plausible_amount(dec: Decimal) -> bool:
    # adjusted(): the leading digit's exponent, overflow-free; no form prints an exponent ("1,234.5e3" read as 1.2345E+6)
    return dec.is_finite() and dec.adjusted() < 15 and dec.as_tuple().exponent >= -6 and "E" not in str(dec)


def _coerce(value: Any, type_: FieldType) -> tuple[Any, bool]:
    """Coerce a raw reading to its type. Returns (coerced, ok). Empty → (None, True)."""
    if value is None:
        return None, True
    if isinstance(value, str) and value.strip() == "":
        return None, True
    try:
        if type_ == "money":
            cleaned = _MONEY_RE.sub("", str(value))
            if cleaned in ("", "-", "+"):
                # A non-blank reading that is only currency punctuation ("-", "$", ",")
                # is a misread, not an empty box — flag invalid so it can't masquerade
                # as a confirmed blank and slip past the required-gap check.
                return value, False
            dec = Decimal(cleaned)
            if not _plausible_amount(dec):
                return value, False
            return str(dec), True
        if type_ == "number":
            # Forms 3921 and 3922 print "$" beside a price per share, so a reading may carry it; the value never does.
            text = format(Decimal(str(value)), "f") if isinstance(value, float) else str(value)  # 0.00001, not 1e-05
            typed = _NUMBER_RE.fullmatch(re.sub(r"\s", "", text))
            if typed is None or len(typed[1]) > 40:
                return value, False
            return format(Decimal(typed[1].replace(",", "")), "f"), True
        if type_ == "int":
            cleaned = _MONEY_RE.sub("", str(value))
            if cleaned in ("", "-", "+"):
                return value, False
            dec = Decimal(cleaned)
            if not _plausible_amount(dec):
                return value, False
            if dec != dec.to_integral_value():
                return value, False  # a fractional reading of an int box is a misread, not a truncation
            return int(dec), True
        if type_ in ("ein", "ssn", "tin"):
            digits = _DIGITS_RE.sub("", str(value))
            if type_ == "ssn" and len(digits) != 9:
                return str(value), False
            if type_ == "ein" and len(digits) != 9:
                return str(value), False
            if type_ == "tin" and len(digits) != 9:
                return str(value), False
            if type_ == "ein":
                return f"{digits[:2]}-{digits[2:]}", True
            return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}", True
        if type_ == "state":
            s = str(value).strip().upper()
            return s, len(s) == 2 and s.isalpha()
        if type_ == "checkbox":
            token = str(value).strip().lower()
            if token in ("x", "true", "yes", "y", "1", "checked", "on"):
                return True, True
            if token in ("false", "no", "n", "0", "off", "unchecked", "blank"):
                return False, True
            # An unrecognized reading is NOT silently treated as unchecked — that
            # would assert a value the agent never read. Surface it as invalid.
            return value, False
        return str(value), True
    except (InvalidOperation, ValueError):
        return value, False


def list_document_kinds() -> list[dict[str, Any]]:
    """The supported document kinds and their box layouts (for the agent to fill)."""
    return [
        {
            "kind": s.kind,
            "title": s.title,
            "source_url": s.source_url,
            "boxes": [
                {"key": b.key, "label": b.label, "type": b.type, "required": b.required,
                 **({"aliases": list(b.aliases)} if b.aliases else {})}
                for b in s.boxes
            ],
        }
        for s in _SPECS
    ]


def _money_of(fields: dict[str, ExtractedField], key: str) -> Decimal | None:
    f = fields.get(key)
    return Decimal(f.value) if f is not None and f.status == "ok" and f.value is not None else None


def _validate_1099r(fields: dict[str, ExtractedField], tax_year: int | None):
    """Form 1099-R semantic checks V1-V14 (JR1): box 7's code combinations for the tax year's revision
    of Table 1, and the box 1 / 2a / 2b / 7b / 7c / 7d rules of the Instructions for Forms 1099-R."""
    code_field = fields.get("7")
    raw = code_field.value if code_field is not None and code_field.status == "ok" else None
    codes = parse_box7(raw)
    if not codes:
        return [], None
    findings = validate(codes, tax_year)
    interp = interpret(raw, tax_year)
    rules = _box7_rules()
    q = rules["quotes"]
    rev = interp.revision
    cite = f"Instructions for Forms 1099-R and 5498 ({rev})"
    box1, box2a = _money_of(fields, "1"), _money_of(fields, "2a")
    ira = bool(fields.get("7_ira_sep_simple") and fields["7_ira_sep_simple"].value is True)
    not_determined = bool(fields.get("2b_not_determined") and fields["2b_not_determined"].value is True)
    have = set(codes)
    corrected = "misread OR payer error: request a CORRECTED Form 1099-R from the payer"

    def add(severity, rule_id, boxes, message):
        findings.append(Finding(severity=severity, rule_id=rule_id, boxes=boxes, message=message, citation=cite))

    if have & {"N", "R"} and box2a not in (None, Decimal(0)):
        add("error", "V6", ["7", "2a"], f"a recharacterization (code N or R) reports -0- in box 2a: \"{q['recharacterization']}\" "
            f"— {corrected}.")
    if ira and have & {"N", "R"}:
        add("error", "V7", ["7", "7_ira_sep_simple"], f"the IRA/SEP/SIMPLE box is checked on a recharacterization: "
            f"\"{q['ira_box'] if rev >= 2025 else q['ira_box_until_2024']}\" — {corrected}.")
    elif ira and have & {"J", "Q", "T"}:
        if rev >= 2025:
            add("warning", "V7", ["7", "7_ira_sep_simple"], f"the IRA/SEP/SIMPLE box is checked on a Roth IRA code — "
                f"right only for a Roth SIMPLE IRA: \"{q['ira_box']}\" Otherwise, {corrected}.")
        else:
            add("error", "V7", ["7", "7_ira_sep_simple"], f"the IRA/SEP/SIMPLE box is checked on a Roth IRA code: "
                f"\"{q['ira_box_until_2024']}\" — {corrected}.")
    if not_determined and box2a not in (None, Decimal(0)) and not ira:
        add("warning", "V8", ["2a", "2b_not_determined"], f"box 2b 'taxable amount not determined' is checked with an "
            f"amount in box 2a on a non-IRA distribution: \"{q['box_2b']}\" — confirm the reading.")
    if ira and not_determined and have & {"1", "2", "7"}:
        add("info", "V9", ["2a", "2b_not_determined"], "a traditional-IRA distribution with the taxable amount not "
            "determined: the taxable share comes from Form 8606 when there is basis — run calc op ira_pro_rata, and "
            "enter ITS figure (never box 2a) in estimate_refund's retirement_income_taxable.")
    if "H" in have and box2a not in (None, Decimal(0)):
        add("error", "V10", ["7", "2a"], f"code H (a designated Roth account rolled directly to a Roth IRA) with a box 2a "
            f"amount: \"{q['direct_rollover']}\" — {corrected}.")
    elif "G" in have and box2a not in (None, Decimal(0)):
        add("warning", "V10", ["7", "2a"], f"code G (a direct rollover) with a box 2a amount: \"{q['direct_rollover']}\" "
            "The amount is right only for a direct rollover to a Roth IRA (a qualified rollover contribution) or an "
            "in-plan Roth rollover — confirm which.")
    if "P" in have:
        add("info", "V11", ["7"], f"code P: {interp_title(interp, 'P')} — the recipient may need to AMEND that earlier "
            "year's return rather than report it this year.")
    for c in sorted(have & {"1", "J", "S"}):
        add("info", "V12", ["7"], f"code {c}: {interp_effect(interp, c)}")
    if box1 is not None and box2a is not None and box2a > box1:
        add("error", "V13", ["1", "2a"], f"box 2a (taxable amount {box2a}) exceeds box 1 (gross distribution {box1}) — "
            f"{corrected}.")
    box7d = _money_of(fields, "7d")
    trump = bool(fields.get("7c") and fields["7c"].value is True)
    if box7d not in (None, Decimal(0)) and not trump:
        add("error", "V14", ["7c", "7d"], f"box 7d without the Trump account box 7c: \"{q['box_7d']}\" — {corrected}.")
    return findings, interp


def interp_title(interp: Box7Interpretation, code: str) -> str:
    return next((m.title for m in interp.meanings if m.code == code), code)


def interp_effect(interp: Box7Interpretation, code: str) -> str:
    m = next((m for m in interp.meanings if m.code == code), None)
    return (m.return_effect or m.title) if m is not None else code


def _f8995_reit_line(tax_year: int | None) -> str | None:
    """'Form 8995 line <n>' read off the year's face (form_lines f8995.reit_ptp) when the year's federal knowledge
    pack carries the Form 8995 block (tax.qbi_deduction: the year whose Form 8995 and instructions were read, and the
    only year calc op qbi_deduction computes); None otherwise, so no line number is guessed (P-015)."""
    from taxfill_core.knowledge import FormLineError, form_line, load_knowledge  # noqa: PLC0415

    if tax_year is None:
        return None
    try:
        if load_knowledge("federal", tax_year).tax.qbi_deduction is None:
            return None
        return f"Form 8995 line {form_line(tax_year, 'f8995.reit_ptp')}"
    except (FormLineError, FileNotFoundError, ValueError):
        return None


def _validate_1099div(fields: dict[str, ExtractedField], tax_year: int | None):
    """Form 1099-DIV box 5 (Phase K JW2d, walkthrough finding P1-01): section 199A dividends are qualified REIT
    dividends for the QBI deduction, a Form 8995 the filer otherwise never hears of; the holding period is the
    filer's to confirm. The Form 8995 line, the 2025 instructions' sentence and the calc op are named only for a year
    whose Form 8995 was read (see _f8995_reit_line); any other year gets the 1099-DIV's own text."""
    box5 = _money_of(fields, "5")
    if box5 is None or box5 <= 0:
        return [], None
    line = _f8995_reit_line(tax_year)
    if line is not None:
        where = (
            f"They are qualified REIT dividends for {line} — the Instructions for Form 8995 (2025): qualified REIT "
            "dividends include \"your qualified REIT dividends received from a regulated investment company (RIC). "
            "This amount is reported to you on Form 1099-DIV, line 5.\" calc op qbi_deduction computes Form 8995 "
            "(qualified_reit_dividends = the total of every box 5); above the year's taxable-income threshold the "
            "filer needs Form 8995-A, which taxfill neither computes nor maps. "
        )
        cite_8995 = "; Instructions for Form 8995 (2025), Determining Your Qualified REIT Dividends"
    else:
        where = (
            "They are qualified REIT dividends for the QBI deduction (Form 8995 or 8995-A); taxfill maps Form 8995 "
            "and computes it (calc op qbi_deduction) only for a tax year whose Form 8995 it has read ("
            + ("no tax_year was given" if tax_year is None else f"{tax_year} is not one")
            + "): read that year's Form 8995 instructions. "
        )
        cite_8995 = ""
    return [Finding(
        severity="info", rule_id="V31", boxes=["5"],
        citation=("Form 1099-DIV (Rev. January 2024), Instructions for Recipient, Box 5; Instructions for Form "
                  "1099-DIV (Rev. January 2024), Qualified REIT dividends, Section 199A dividends and Box 5"
                  + cite_8995),
        message=(
            f"box 5 shows {box5} of section 199A dividends — \"Shows the portion of the amount in box 1a that may be "
            "eligible for the 20% qualified business income deduction under section 199A. See the instructions for "
            "Form 8995 and Form 8995-A\" (it stays in box 1a: \"This amount is included in the amount reported in "
            f"box 1a\"). {where}CONFIRM the holding period first: the Instructions for Form 1099-DIV say \"a "
            "qualified REIT dividend does not include any REIT dividend received with respect to any share of REIT "
            "stock that is held for 45 days or less during the 91-day period beginning on the date that is 45 days "
            "before the date on which such share became ex-dividend with respect to the dividend\", a fund's section "
            "199A dividends go to \"certain shareholders of the RIC that meet holding period requirements\" "
            "(Regulations section 1.199A-3(d)), and box 5 may include REIT dividends \"for which it is impractical "
            "for the REIT to determine whether the recipient has met the holding period requirement\"."
        ),
    )], None


def _validate_5498(fields: dict[str, ExtractedField], tax_year: int | None):
    """Form 5498 box 4 (JR1, RC-13): a recharacterized contribution is the SAME dollars another box (or the
    first trustee's form) already reports, so it is counted once."""
    box4 = _money_of(fields, "4")
    if box4 in (None, Decimal(0)):
        return [], None
    return [Finding(
        severity="info", rule_id="V15", boxes=["4"], citation="Instructions for Forms 1099-R and 5498, Box 4",
        message=(
            f"box 4 shows {box4} of RECHARACTERIZED contributions — \"Enter any amounts recharacterized plus earnings from "
            "one type of IRA to another.\" The first IRA's trustee reported the original contribution (box 1 or box "
            "10) and this trustee reports it again here, so count the contribution ONCE, as the type it was "
            "recharacterized to — never the two figures added together. calc op ira_recharacterization lists the "
            "box 4 figure it expects and reconciles it to the dollar."
        ),
    )], None


def _box7_rules() -> dict:
    from taxfill_core.distribution_codes import _rules  # noqa: PLC0415
    return _rules(None)


_CUSTODIAN_TYPES = ("trade_confirmation", "transfer_confirmation", "year_end_fmv")
_CUSTODIAN_ACCOUNTS = ("traditional", "roth", "sep", "simple")


def _code_of(fields: dict[str, ExtractedField], key: str) -> str:
    f = fields.get(key)
    return str(f.value).strip().lower() if f is not None and f.status == "ok" and f.value is not None else ""


def _iso_or_none(fields: dict[str, ExtractedField], key: str):
    from datetime import date  # noqa: PLC0415

    f = fields.get(key)
    if f is None or f.status != "ok" or f.value is None:
        return None
    try:
        return date.fromisoformat(str(f.value).strip())
    except ValueError:
        return "invalid"


def _validate_custodian_statement(fields: dict[str, ExtractedField], tax_year: int | None):
    """IRA custodian statements (JR2c): the statement type decides which fields must be read."""
    found: list[Finding] = []
    cite = "Instructions for Forms 1099-R and 5498 (2026), Statements to participants"

    def add(severity, rule_id, boxes, message):
        found.append(Finding(severity=severity, rule_id=rule_id, boxes=boxes, message=message, citation=cite))

    kind = _code_of(fields, "statement_type")
    acct = _code_of(fields, "account_type")
    if kind and kind not in _CUSTODIAN_TYPES:
        add("error", "V16", ["statement_type"], f"statement_type {kind!r} is not one of {list(_CUSTODIAN_TYPES)}.")
    if acct and acct not in _CUSTODIAN_ACCOUNTS:
        add("error", "V16", ["account_type"], f"account_type {acct!r} is not one of {list(_CUSTODIAN_ACCOUNTS)}. A Roth SEP "
            "or Roth SIMPLE IRA is \"roth\": \"The term 'Roth IRA' includes Roth SEP IRAs and Roth SIMPLE IRAs\" "
            "(Instructions for Form 8606 (2025)), and Form 8606 line 6 asks for the value of traditional IRAs only.")
    if kind == "year_end_fmv":
        as_of = _iso_or_none(fields, "fmv_date")
        if _money_of(fields, "fmv") is None or as_of is None:
            add("error", "V17", ["fmv", "fmv_date"], "a year-end statement needs the account value and its as-of date.")
        elif as_of == "invalid" or (as_of.month, as_of.day) != (12, 31):
            add("warning", "V17", ["fmv_date"], f"the value is as of {fields['fmv_date'].value}, not December 31: Form "
                "8606 line 6 is the value \"as of December 31\" — ask the custodian for the year-end figure.")
    elif kind in ("trade_confirmation", "transfer_confirmation"):
        when = _iso_or_none(fields, "transaction_date")
        if _money_of(fields, "amount") is None or when in (None, "invalid"):
            add("error", "V18", ["amount", "transaction_date"],
                "a confirmation needs the amount and an ISO transaction date (YYYY-MM-DD).")
    return found, None


def _validate_1098vli(fields: dict[str, ExtractedField], tax_year: int | None):
    """Form 1098-VLI (JF8): the VIN the return must carry, and the IRC 163(h)(4) conditions boxes 3a, 6 and 7 show."""
    import re as _re  # noqa: PLC0415

    found: list[Finding] = []

    def add(severity, rule_id, boxes, message, cite):
        found.append(Finding(severity=severity, rule_id=rule_id, boxes=boxes, message=message, citation=cite))

    vin_field = fields.get("2d")
    vin = str(vin_field.value).strip().upper() if vin_field is not None and vin_field.value is not None else ""
    if vin and not _re.fullmatch(r"[A-Z0-9]{17}", vin):
        add("error", "V19", ["2d"], f"box 2d reads {vin!r}: a VIN is 17 letters and digits, and Schedule 1-A prints a "
            "17-cell VIN box (Part IV, column (i)) — re-read the statement.",
            "IRC 163(h)(4)(B)(iii); Schedule 1-A Part IV")
    for box, what, cite in (("6", "the original use of the vehicle began with you", "IRC 163(h)(4)(D)(i)"),
                            ("7", "the vehicle's final assembly occurred within the United States",
                             "IRC 163(h)(4)(D), flush language")):
        f = fields.get(box)
        if f is not None and f.status == "ok" and f.value is False:
            add("warning", "V20", [box], f"box {box} is not checked, so the statement does not show that {what}: "
                "without it the interest is not qualified passenger vehicle loan interest — confirm before claiming it "
                "on Schedule 1-A.", cite)
    origin = _iso_or_none(fields, "3a")
    if origin == "invalid":
        add("error", "V21", ["3a"], "box 3a is not an ISO date (YYYY-MM-DD).", "IRC 163(h)(4)(B)(i)")
    elif origin is not None and origin.isoformat() <= "2024-12-31":
        add("warning", "V21", ["3a"], f"box 3a dates the loan {origin.isoformat()}: only \"indebtedness incurred by the "
            "taxpayer after December 31, 2024\" qualifies.", "IRC 163(h)(4)(B)(i)")
    return found, None


def _validate_w2(fields: dict[str, ExtractedField], tax_year: int | None):
    """Form W-2 checks V22-V25 (JT4a): each box 12 code against the tax year's code table, box 14b's pairing
    with code TP, and where each coded amount goes on the return (info findings)."""
    from taxfill_core import w2_codes  # noqa: PLC0415

    found: list[Finding] = []
    cite = "Instructions for Forms W-2 and W-3 (2026), Box 12—Codes and Box 14b"
    # A pre-2026 W-2's codes are read against its own year's instructions; box 14b starts with 2026's (Phase K JK5: a
    # 2025 W-2's code findings cited the 2026 instructions).
    codes_cite = f"Instructions for Forms W-2 and W-3 ({tax_year}), Box 12—Codes" if tax_year and tax_year < 2026 else cite
    allowed = w2_codes.codes_for(tax_year)
    seen: dict[str, str | None] = {}

    def add(severity, rule_id, boxes, message, citation=cite):
        found.append(Finding(severity=severity, rule_id=rule_id, boxes=boxes, message=message, citation=citation))

    for key in ("12a", "12b", "12c", "12d"):
        f = fields.get(key)
        if f is None or f.value in (None, ""):
            continue
        parsed = w2_codes.parse_box12(f.value)
        if parsed is None:
            add("error", "V22", [key], f"box {key} reads {f.value!r} — a box 12 entry is a code and an amount "
                "(\"D 5300.00\"): misread OR employer error, request a CORRECTED Form W-2 (W-2c).", codes_cite)
            continue
        code, amount = parsed
        entry = w2_codes.code_entry(code, tax_year=tax_year)
        if entry is None or code not in allowed:
            when = f" (it starts with the {entry['since']} W-2)" if entry is not None else ""
            add("error", "V22", [key], f"box {key} code {code!r} is not a {tax_year or ''} box 12 code{when} — "
                "misread OR employer error, request a CORRECTED Form W-2 (W-2c).", codes_cite)
            continue
        seen[code] = amount
        route = entry["route"]
        if route != "info":
            # The title the W-2's own year prints (Phase K JK28, 2026-10-16: every year read the 2026 titles, so a
            # 2019-2024 W-2's code F or S showed the Roth SEP / Roth SIMPLE words the 2025 edition added, beside its own
            # year's citation). The 2019-2024 indexes close code M's entry with a period, which the colon replaces.
            title = entry["title"].rstrip(".")
            add("info", "V25", [key], f"box {key} code {code} — {title}: {_W2_ROUTE_NOTES[route]}", codes_cite)
    box14b = fields.get("14b")
    has_14b = box14b is not None and box14b.value not in (None, "")
    if has_14b and tax_year is not None and tax_year < 2026:
        add("warning", "V23", ["14b"], f"box 14b exists from the 2026 W-2; a {tax_year} W-2 has one box 14 — read it "
            "as box 14a.")
    if has_14b and "TP" not in seen:
        add("warning", "V24", ["14b"], "box 14b carries Treasury Tipped Occupation Code(s) but no box 12 code TP: "
            "\"Use this box to report the Treasury Tipped Occupation Code(s) if cash tips are reported in box 12 with "
            "code TP\" — misread OR employer error.")
    if "TP" in seen and not has_14b and (tax_year or 2026) >= 2026:
        add("warning", "V24", ["12", "14b"], "code TP reports cash tips but box 14b is blank: the qualified-tips "
            "deduction needs the Treasury Tipped Occupation Code — request a CORRECTED Form W-2 (W-2c).")
    if has_14b and "000" in str(box14b.value):
        add("warning", "V24", ["14b"], "box 14b includes \"000\": some tips were received in a nonqualifying "
            "occupation, so not all of code TP is qualified tips — only the tips from the listed occupation count.")
    allocated = fields.get("8")
    if allocated is not None and allocated.status == "ok" and allocated.value not in (None, ""):
        amount = Decimal(str(allocated.value))
        # The Form 1040 instructions print these words for line 1c from 2022 (the year line 1c began) to 2025, the
        # newest edition read; another year's W-2 is told it is the 2025 edition that speaks (Phase K JK5: box 8 was
        # not read at all).
        year = tax_year if tax_year is not None and 2022 <= tax_year <= 2025 else 2025
        if amount > 0:
            add("info", "V30", ["8"], f"box 8 allocated tips of ${amount:,.2f} are not in box 1. The {year} Form 1040 "
                "instructions (line 1c) count \"any allocated tips shown in box 8 on your Form(s) W-2 unless you can "
                "prove that your unreported tips are less than the amount in box 8. Allocated tips aren't included as "
                "income in box 1\" and add \"You may owe social security and Medicare or railroad retirement (RRTA) "
                "tax on unreported tips\" (Schedule 2, line 5, with Form 4137). estimate_refund reads box 1, not box "
                "8, so its estimate leaves these tips and that tax out.",
                f"Instructions for Forms W-2 and W-3 ({year}), Box 8—Allocated tips; Instructions for Form 1040 "
                f"({year}), Line 1c")
    return found, None


_W2_ROUTE_NOTES = {
    "elective_deferral_402g": "counts toward the ONE per-person IRC 402(g) limit across every employer "
                              "(calc op elective_deferral_room).",
    "deferral_457b": "a 457(b) deferral, under its own IRC 457(e)(15) limit (not the 402(g) one).",
    "hsa_employer": "Form 8889 employer contributions — already out of box 1, NEVER a second deduction "
                    "(calc op hsa_deduction, employer_contributions).",
    "archer_msa_employer": "Form 8853 employer contributions to an Archer MSA.",
    "schedule_1a_tips": "the cash tips for Schedule 1-A Part II (qualified tips, with the box 14b occupation code).",
    "schedule_1a_overtime": "the FLSA premium half for Schedule 1-A Part III (qualified overtime compensation).",
    "trump_account_employer": "an IRC 128 employer contribution to a Trump account — excluded from income.",
    "uncollected_tax": "uncollected social security / Medicare tax — reported on Schedule 2.",
    "golden_parachute_excise": "the 20% excise on excess golden parachute payments — Schedule 2.",
    "nontaxable_combat_pay": "nontaxable combat pay — may be elected into earned income for the EIC.",
    "adoption_benefits": "employer adoption benefits — Form 8839 Part III.",
}


def _validate_1099b(fields: dict[str, ExtractedField], tax_year: int | None):
    """Form 1099-B routing (JT4b): box 12 and box 2 decide the Form 8949 box — A/D when basis was reported to the
    IRS, B/E when it was not — or the Schedule D direct entry of Exception 1 (V26, an info finding); V27 flags
    readings the form's own text rules out. Code X is box B or E, by a holding period the broker does not know."""
    found: list[Finding] = []
    cite = ("Form 1099-B (2026) Instructions for Recipient, Box 12; Instructions for Form 8949 (2025), Box A, Box B, "
            "Box D, Box E and Exception 1")

    def on(key):
        f = fields.get(key)
        return bool(f is not None and f.value is True)

    def money(key):
        f = fields.get(key)
        return Decimal(str(f.value)) if f is not None and f.value not in (None, "") and f.status == "ok" else None

    def add(severity, rule_id, boxes, message):
        found.append(Finding(severity=severity, rule_id=rule_id, boxes=boxes, message=message, citation=cite))

    short, long_, ordinary = on("2_short_term"), on("2_long_term"), on("2_ordinary")
    reported, noncovered = on("12"), on("5")
    if short and long_:
        add("error", "V27", ["2"], "box 2 has both short-term and long-term checked — misread OR broker error.")
        return found, None
    if reported and noncovered:
        add("warning", "V27", ["12", "5"], "box 12 (basis reported to the IRS) and box 5 (noncovered security) are both "
            "checked — box 5 means \"boxes 1b, 1e, 1f, 1g, and 2 may be blank\"; confirm the reading.")
    if reported and not (short or long_):
        add("warning", "V27", ["12", "2"], "box 12 is checked but neither term box in box 2 is: \"If checked, the basis "
            "in box 1e has been reported to the IRS and either the short-term or the long-term gain or loss box in box 2 "
            "will be checked\" — misread OR broker error.")
    if on("7"):
        add("warning", "V27", ["7"], "box 7 is checked: \"you cannot take a loss on your tax return based on gross "
            "proceeds from a reportable change in control or capital structure reported in box 1d\" — use the broker's "
            "separate statement.")
    printed = fields.get("applicable_8949_checkbox")
    letter = str(printed.value).strip().upper() if printed is not None and printed.value not in (None, "") else ""
    if not (short or long_):
        if letter == "X" and reported:
            add("warning", "V27", ["applicable_8949_checkbox"], "code X stands for box B or box E of Form 8949, basis "
                "NOT reported to the IRS, but box 12 says that it was — confirm the reading or ask the broker.")
        elif letter == "X":
            add("info", "V26", ["applicable_8949_checkbox"], "code X: the basis was NOT reported to the IRS, and the "
                "broker \"cannot determine whether the recipient should check box B or box E on Form 8949 because the "
                "holding period is unknown\" (Instructions for Form 1099-B, Applicable Checkbox on Form 8949). The dates "
                "in the owner's own records decide: held one year or less, Form 8949 Part I with box B checked; held "
                "more than one year, Part II with box E.")
        return found, None
    term, part = ("short-term", "Part I") if short else ("long-term", "Part II")
    box = ("A" if short else "D") if reported else ("B" if short else "E")
    adjusted = any(money(k) not in (None, Decimal(0)) for k in ("1f", "1g"))
    direct = reported and not adjusted and not ordinary and not on("3_collectibles") and not on("3_qof")
    if direct:
        line = "1a" if short else "8a"
        add("info", "V26", ["12", "2"], f"{term}, basis reported to the IRS (box 12), no box 1f/1g adjustment: Exception "
            f"1 lets the totals go directly on Schedule D line {line} (\"line 1a (for short-term transactions) or line "
            f"8a (for long-term transactions)\") unless another adjustment applies; otherwise Form 8949 {part} with box "
            f"{box} checked.")
    else:
        why = ("an adjustment in box 1f or 1g" if adjusted else "the Ordinary box in box 2" if ordinary
               else "a collectibles or QOF sale (box 3)" if on("3_collectibles") or on("3_qof")
               else "basis NOT reported to the IRS (box 12 unchecked)")
        add("info", "V26", ["12", "2"], f"{term}: Form 8949 {part} with box {box} checked — {why} rules out the "
            f"Schedule D direct entry.")
    # Code X only says that the holding period was unknown to the broker: with the term known, it is box B or E.
    if letter and letter != box and not (letter == "X" and not reported):
        add("warning", "V27", ["applicable_8949_checkbox"], f"the broker's applicable Form 8949 checkbox reads "
            f"{letter!r} but boxes 2 and 12 point to box {box} — confirm the reading or ask the broker.")
    return found, None


def _validate_1095a(fields: dict[str, ExtractedField], tax_year: int | None):
    """Form 1095-A, the two boxes at its top (V34): a VOID form is not used at all, a CORRECTED one replaces the first."""
    def on(key):
        return fields[key].value is True

    def found(severity, key, message):
        return [Finding(severity=severity, rule_id="V34", boxes=[key], message=message,
                        citation="Form 1095-A, Instructions for Recipient, VOID box and CORRECTED box")], None

    if on("void"):
        return found("error", "void", "the VOID box is checked: the Form 1095-A for this policy \"was sent in error\". "
                     "\"Don't use the information on this or the previously received Form 1095-A to figure your premium "
                     "tax credit on Form 8962.\"")
    if on("corrected"):
        return found("info", "corrected", "the CORRECTED box is checked: use the figures of this form. \"Don't use the "
                     "information on the original Form 1095-A you received for this policy.\"")
    return [], None


def _validate_paystub(fields: dict[str, ExtractedField], tax_year: int | None):
    """Pay stub checks (JP3a): V28 a year-to-date figure below its own current-period figure (a misread or a stub
    from another year), V29 a pay date outside the tax year — the W-2 counts wages by the date PAID."""
    found: list[Finding] = []
    cite = "Instructions for Forms W-2 and W-3 (2026), Calendar year basis"

    def money(key):
        f = fields.get(key)
        return Decimal(str(f.value)) if f is not None and f.value not in (None, "") and f.status == "ok" else None

    for current, ytd, what in (("gross_current", "gross_ytd", "gross pay"),
                               ("federal_withholding_current", "federal_withholding_ytd", "federal income tax"),
                               ("social_security_current", "social_security_ytd", "social security tax"),
                               ("medicare_current", "medicare_ytd", "Medicare tax")):
        c, y = money(current), money(ytd)
        if c is not None and y is not None and y < c:
            found.append(Finding(severity="error", rule_id="V28", boxes=[current, ytd], citation=cite,
                                 message=f"{what}: year to date {y} is below this period's {c} — a misread, or a stub "
                                         f"from a different year."))
    paid = _iso_or_none(fields, "pay_date")
    if paid == "invalid":
        found.append(Finding(severity="error", rule_id="V29", boxes=["pay_date"], citation=cite,
                             message="pay_date is not an ISO date (YYYY-MM-DD)."))
    elif paid is not None and tax_year is not None and paid.year != tax_year:
        found.append(Finding(severity="warning", rule_id="V29", boxes=["pay_date"], citation=cite,
                             message=f"pay date {paid.isoformat()} is in {paid.year}, not {tax_year}: \"The entries on "
                                     f"Form W-2 must be based on wages paid during the calendar year\" — this stub's "
                                     f"figures belong to the {paid.year} W-2 even if the work was done earlier."))
    return found, None


_VALIDATORS = {"W-2": _validate_w2, "paystub": _validate_paystub, "1099-B": _validate_1099b, "1099-R": _validate_1099r, "5498": _validate_5498,
               "1099-DIV": _validate_1099div, "1095-A": _validate_1095a,
               "IRA custodian statement": _validate_custodian_statement, "1098-VLI": _validate_1098vli}


class Dec31Value(BaseModel):
    """``dec31_total_value`` for ira_pro_rata / roth_conversion, summed from the year-end statements (JR2c)."""

    model_config = ConfigDict(extra="forbid")

    tax_year: int
    dec31_total_value: Decimal = Field(description="Form 8606 line 6 before outstanding rollovers and recharacterizations.")
    accounts: list[dict[str, Any]] = Field(description="Each counted statement: account type, value and provenance.")
    excluded: list[dict[str, Any]] = Field(description="Each statement left out, with the reason.")
    note: str


def dec31_total_value_from_statements(documents: list[ExtractedDocument], tax_year: int) -> Dec31Value:
    """Sum the December 31 values of every traditional, SEP and SIMPLE IRA from the custodians' year-end
    statements, keeping each one's document provenance (JR2c). A Roth IRA, a value not as of December 31 of
    ``tax_year``, a confirmation and any other document kind are excluded, each with its reason."""
    from datetime import date  # noqa: PLC0415

    total = Decimal(0)
    accounts: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for doc in documents:
        f = {x.key: x for x in doc.fields}
        where = {"file": doc.file, "page": doc.page}
        if doc.kind != "IRA custodian statement":
            excluded.append({**where, "reason": f"a {doc.kind}, not an IRA custodian statement"})
            continue
        if _code_of(f, "statement_type") != "year_end_fmv":
            excluded.append({**where, "reason": "a confirmation, not a year-end value"})
            continue
        acct, fmv, as_of = _code_of(f, "account_type"), _money_of(f, "fmv"), _iso_or_none(f, "fmv_date")
        if acct not in ("traditional", "sep", "simple"):
            excluded.append({**where, "reason": f"a {acct} IRA: IRC 408(d)(2) pools traditional, SEP and SIMPLE IRAs only"})
            continue
        if fmv is None or as_of != date(tax_year, 12, 31):
            excluded.append({**where, "reason": f"no value as of December 31, {tax_year}"})
            continue
        total += fmv
        accounts.append({**where, "account_type": acct, "custodian": f["custodian"].value if "custodian" in f else None, "fmv": fmv,
                         "provenance": f["fmv"].provenance.model_dump()})
    note = (f"Form 8606 line 6 for {tax_year}: the December 31 value of every traditional, SEP and SIMPLE IRA "
            f"({len(accounts)} counted). Add any outstanding rollover, and adjust for a recharacterization made after "
            f"December 31 (calc op ira_recharacterization, line_6_adjustment). The custodian's Form 5498 box 5 (filed "
            f"by May 31) should show the same values.")
    return Dec31Value(tax_year=tax_year, dec31_total_value=total, accounts=accounts, excluded=excluded, note=note)


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _numbers(label: str) -> set[str]:
    """Every number a label gives its box, on any year's paper."""
    rule = _NUMBERED.match(label)
    return {rule["now"], rule["old"]} - {None} if rule else set()


def _shared_numbers(spec: DocSpec) -> set[str]:
    """The numbers that stand on one box in some years and on another, or on none, in others: 11 and 12 of Form 1099-DIV.
    A letter added to the same number (7, from 2026 7a) never stood on anything else."""
    shared = set()
    for rule in (_NUMBERED.match(b.label) for b in spec.boxes):
        if rule and rule["old"] and rule["old"] != rule["now"].rstrip("abcdefghijklm"):
            shared |= {rule["old"], rule["now"]}
        elif rule and (rule["first"] or rule["last"]) and rule["now"].isdigit():
            shared.add(rule["now"])
    return shared


def _by_box(
    spec: DocSpec, fields: dict[str, Any], year: int | None,
) -> tuple[dict[str, dict[str, Any]], list[str], list[Finding]]:
    """The reading under the keys of the list, each with the names it was passed under; the names that are no box of the
    list; and what to say about numbers that depend on the year. With the year, a number that changed boxes is read as
    that year's paper prints it."""
    boxes = {b.key: b for b in spec.boxes}
    names = {name: b.key for b in spec.boxes for name in (b.key, *b.aliases)}
    shared = _shared_numbers(spec)
    readings: dict[str, dict[str, Any]] = {}
    unexpected: list[str] = []
    undated: list[str] = []
    renumbered: dict[str, str] = {}
    found: list[Finding] = []

    def add(severity: str, where: list[str], message: str) -> None:
        found.append(Finding(severity=severity, rule_id="V32", boxes=where, message=message, citation=(
            f"{spec.title}: the printed form of each tax year (www.irs.gov/prior-year-forms-and-instructions)")))

    def said(box: BoxSpec) -> str:
        place, caption = box.label.split(" — ", 1)
        return f"\"{caption}\" ({place})"

    for name, value in fields.items():
        ours = [b for b in spec.boxes if name in _numbers(b.label)]
        key = names.get(name)
        if name in shared and year is not None:
            key = next((b.key for b in ours if printed_number(b.label, year) == name), None)
        if key is None:
            unexpected.append(name)
        else:
            readings.setdefault(key, {})[name] = value
        if _blank(value):
            continue  # nothing was read there, so there is nothing to say
        if name in shared and year is None:
            undated.append(name)
        elif name in shared and key is None:
            there = printed_number(ours[0].label, year)
            add("warning", [name, there] if there else [name], (
                f"box {name} of the {year} {spec.kind} is not {said(ours[0])}: "
                + (f"that is box {there} there" if there else "the paper of that year has no box for it")
                + f". The reading was not used; it is in `unexpected`. If the paper prints {name} beside it, that is right: "
                  "this list leaves that box out. If not, pass it under the number that the paper prints."))
        elif name in shared:
            if names.get(name) != key:
                renumbered[name] = key
        elif key is None and ours:
            add("warning", [name], f"box {name} has {len(ours)} fields here, so the reading was not used; pass each under "
                f"its key: " + "; ".join(f"{b.key} = {said(b)}" for b in ours) + ".")
        elif key is not None and year is not None and printed_number(boxes[key].label, year) is None and key != "14b":
            # Box 14b of the W-2 has its own rule, V23.
            add("warning", [name], f"the {year} {spec.kind} has no box for {said(boxes[key])}: check the year and the "
                f"number printed beside the value.")
    if undated:
        moved = "; ".join(b.label for b in spec.boxes if _numbers(b.label) & {*undated})
        add("warning", sorted(undated, key=lambda n: (len(n), n)), (
            f"pass tax_year, the year this {spec.kind} is for: these numbers stand on other boxes in other years "
            f"({moved}). Without the year the reading was taken as on the current form."))
    if renumbered:
        add("info", list(renumbered), f"read by the numbers of the {year} form: " + "; ".join(
            f"box {name} is {said(boxes[key])}, key {key} here" for name, key in renumbered.items()) + ".")
    return readings, sorted(unexpected), found


# Whose number may never be cut: the filer's own, on any form (26 CFR 301.6109-4(b)(2)(iv)), and the winner's on Form W-2G
# ("The payee's TIN may not be truncated on Form W2-G", Pub. 1099 (2026)).
_NEVER_CUT = frozenset({
    ("W-2", "employer_ein"), ("W-2G", "payer_tin"), ("W-2G", "9"), ("1042-S", "12a"), ("1095-B", "17"), ("1095-C", "8"),
    ("1098-VLI", "lender_tin"), ("1099-B", "payer_tin"), ("1099-K", "filer_tin"), ("1099-NEC", "payer_tin"),
    ("1099-Q", "payer_tin"), ("1099-R", "payer_tin"), ("1099-SA", "payer_tin"), ("3921", "transferor_tin"),
    ("3922", "corporation_ein"), ("5498", "trustee_tin"), ("5498-SA", "trustee_tin"), ("K-1", "partnership_ein"),
    ("K-1 (1041)", "estate_trust_ein"), ("K-1 (1120-S)", "corporation_ein"),
})
_CUT_ID = re.compile(r"[Xx*]{5}([0-9]{4})")


def _cut_id(kind: str, box: BoxSpec, raw: Any) -> str | None:
    """"XXX-XX-1234" or "XX-XXX1234" for a tax ID that the paper shows with its last four digits only, where the law
    allows that; None for every other reading."""
    if box.type not in ("ssn", "tin", "ein") or (kind, box.key) in _NEVER_CUT or not isinstance(raw, str):
        return None
    cut = _CUT_ID.fullmatch(re.sub(r"[\s-]", "", raw))
    if cut is None:
        return None
    as_ein = box.type == "ein" or box.type == "tin" and re.match(r"\s*[Xx*]{2}[\s-]", raw)
    return f"XX-XXX{cut[1]}" if as_ein else f"XXX-XX-{cut[1]}"


def _cut_ids(spec: DocSpec, fields: list[ExtractedField]) -> list[Finding]:
    """What to say about such numbers: they were read rightly, and the whole number is found elsewhere (V33)."""
    cut = [f.key for f, box in zip(fields, spec.boxes, strict=True) if f.status == "ok" and _cut_id(spec.kind, box, f.raw)]
    if not cut:
        return []
    since = " (on Form W-2 from the 2020 form on)" if spec.kind == "W-2" else ""
    return [Finding(
        severity="info", rule_id="V33", boxes=cut,
        citation="26 CFR 301.6109-4; Pub. 1099 (2026), General Instructions, part J, Truncating payee's TIN on payee statements",
        message=(
            f"only the last four digits are on this copy: a right reading, not a misread, and no reason to ask for another "
            f"form. On a copy for the person it names, the first five digits may be \"replaced with Xs or asterisks\"{since}; "
            "what the payer files has all nine. A return needs all nine too: take them from the person's Social Security "
            "card, the IRS letter that gave the ITIN or EIN, or an earlier return, never by guessing."
        ),
    )]


def _typed(spec: DocSpec, readings: dict[str, dict[str, Any]], provenance: Provenance) -> list[ExtractedField]:
    out = []
    for box in spec.boxes:
        # A box read under its own key or under another year's label (BoxSpec.aliases, JF2.2).
        given = readings.get(box.key, {})
        read = {name: value for name, value in given.items() if not _blank(value)}
        conflict = len({str(v).strip() for v in read.values()}) > 1
        raw = read if conflict else next(iter(read.values()), given.get(box.key))
        cut = None if conflict else _cut_id(spec.kind, box, raw)
        coerced, ok = (cut, True) if cut else (raw, False) if conflict else _coerce(raw, box.type)
        if coerced is None and _blank(raw):
            status = "missing"
        elif not ok:
            status = "invalid"  # includes two different readings of one box under two labels
        else:
            status = "ok"
        out.append(
            ExtractedField(key=box.key, label=box.label, type=box.type, value=coerced, raw=raw, status=status, provenance=provenance)
        )
    return out


def check_boxes(kind: str, boxes: dict[str, Any], tax_year: int) -> list[Finding]:
    """The checks of a paper whose values are filed under the keys of the list, not under the numbers of its year: the
    web app's typed-in papers, whose page prints each year's numbers itself."""
    validator = _VALIDATORS.get(kind)
    if validator is None:
        return []
    read = _typed(DOC_SPECS[kind], {k: {k: v} for k, v in boxes.items()}, Provenance.document(file="entered"))
    return validator({f.key: f for f in read}, tax_year)[0]


def extract_document(
    path: str,
    kind: str,
    fields: dict[str, Any],
    page: int | None = None,
    tax_year: int | None = None,
    echo_all: bool = True,
) -> ExtractedDocument:
    """Structure + validate an agent's reading of one tax document.

    Args:
        path: workspace-relative path to the source document (becomes provenance).
        kind: one of :data:`DOC_SPECS` (e.g. ``"W-2"``, ``"1099-INT"``, ``"1042-S"``).
        fields: the agent's box→reading map (box key → value); omit / None = not read.
        page: 1-based page of the document the reading came from, when known.

    Returns:
        An :class:`ExtractedDocument`: every documented box, typed and tagged with
        ``document`` provenance, plus the gaps (required boxes not read) and any
        unexpected keys. Nothing is inferred — unread boxes are ``None``.

    ``tax_year`` (JR1) is the year the form reports: Form 1099-R box 7 codes are read against that
    year's revision of the distribution-code table, and the semantic checks become ``findings``. A box number is read
    as that year's paper prints it: "11" on a 2021 Form 1099-DIV is exempt-interest dividends, which the list keeps under
    "12", and "12" there is another box and comes back in ``unexpected`` with a finding (V32). Without the year, a number
    that changed boxes is taken as on the current form, and a finding asks for the year.

    ``echo_all=False`` (Phase K JK32, the MCP tool's default) keeps in ``fields`` only the boxes the caller
    passed (under the box's key or an alias, blank included) and the required boxes in ``gaps``; the
    validators still see every box first, and ``gaps``/``unexpected``/``findings`` do not change.

    Raises:
        ValueError: if ``kind`` is not a supported document type.
    """
    spec = DOC_SPECS.get(kind)
    if spec is None:
        raise ValueError(
            f"unsupported document kind {kind!r}; supported: {sorted(DOC_SPECS)}. "
            "list_document_kinds(kind=...) gives a form's box layout."
        )
    if page is not None and page < 1:
        raise ValueError("page must be a 1-based page number (>= 1), or None when unknown")
    readings, unexpected, findings = _by_box(spec, fields or {}, tax_year)
    out_fields = _typed(spec, readings, Provenance.document(file=path, page=page))
    findings += _cut_ids(spec, out_fields)
    gaps = [f.key for f, box in zip(out_fields, spec.boxes, strict=True) if box.required and f.status != "ok"]
    caveat = (
        "Extraction structures what was read from the document — confirm every value against the "
        "paper form before it is used. Boxes not read are blank (None), never inferred; a value shown "
        "as 'invalid' did not match the expected type and must be corrected; required boxes that are "
        "blank are listed in 'gaps'."
    )
    if spec.status_note:
        caveat = f"{caveat} {spec.status_note}"
    interpretation = None
    validator = _VALIDATORS.get(spec.kind)
    if validator is not None:
        checked, interpretation = validator({f.key: f for f in out_fields}, tax_year)
        findings += checked
    if findings:
        errors = sum(1 for x in findings if x.severity == "error")
        caveat = f"{caveat} {len(findings)} findings ({errors} errors): see findings."
    if not echo_all:
        out_fields = [f for f in out_fields if f.key in readings or f.key in gaps]
    return ExtractedDocument(
        kind=spec.kind,
        file=path,
        page=page,
        title=spec.title,
        citation={"source": spec.title + " (box layout)", "url": spec.source_url},
        fields=out_fields,
        gaps=gaps,
        unexpected=unexpected,
        findings=findings,
        interpretation=interpretation,
        caveat=caveat,
    )
