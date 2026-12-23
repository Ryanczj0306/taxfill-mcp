"""Amending a TY2025 Form 1040-NR, or switching between Form 1040 and Form 1040-NR, on paper — calc op
``amend_1040nr`` (P-045, NX1).

calc op ``form_1040x`` figures the three-column Form 1040-X for a resident's Form 1040; it REFUSES a Form 1040-NR on
either side, because the paper procedure for one gives the 1040-X no amounts at all. This op works that procedure.

Sources, read 2026-12-20: Instructions for Form 1040-X (Rev. December 2025), irs.gov/pub/irs-pdf/i1040x.pdf, p. 2,
Resident and nonresident aliens (quoted below), Line 22 (p. 10: "A refund on a paper-filed amended return can't be
deposited directly to your bank account"), Assembling Your Return and Where To File (p. 11: "with Form 1040-NR or
1040-NR-EZ ... Department of the Treasury, Internal Revenue Service, Austin, TX 73301-0215"); IRS Pub. 519 (2025)
ch. 7, Amended Returns and Claims for Refund (p. 51: "If you amend Form 1040-NR or file the correct return, check the
“Other” checkbox on top of the corrected return and write “Amended” on the entry line, and attach the corrected return
(Form 1040, 1040-SR, or 1040-NR) to Form 1040-X. Ordinarily, an amended return claiming a refund must be filed within 3
years from the date your return was filed or within 2 years from the time the tax was paid, whichever is later.");
Instructions for Form 1040-NR (2025), Line 12 (the standard deduction only for "certain residents of India" under
Article 21(2) of the treaty), Dual-Status Taxpayers (no dual-status amendment here) and Schedule OI ("include that
schedule with your Form 1040-NR").

What is PRINTED and what is REVIEW-ONLY are kept apart:

* ``printable_1040x``: the 1040-X takes the name, current address and SSN/ITIN (from the profile; not inputs here) and
  Part II's explanation — nothing else ("Don't enter any other information on page 1. Also don't complete Part I").
* ``printable_corrected``: the corrected Form 1040-NR (or Form 1040) as it should have been filed, with its "Other" box
  checked and "Amended" on the entry line, keyed by its 2025 pack — fill_form / verify_form values.
* ``review_only``: the original-vs-corrected comparison by meaning (AGI, deductions, taxable income, tax, the 30% tax
  on income not effectively connected, total tax, withholding, payments) across the two forms' different line numbers,
  and the payment reconciliation the paper 1040-X does not carry (the 1040-X lines 16-22 logic: corrected payments +
  tax paid with or after the original - the original overpayment, against the corrected total tax). NEVER printed.

The corrected 1040-NR is checked as a NONRESIDENT's return, not with resident arithmetic: its filing status is one the
1040-NR offers (single, married filing separately, qualifying surviving spouse), its deduction line is not the
standard deduction unless the India Article 21(2) exception is claimed, and its own printed relations hold. A switch of
form needs the residency engine's settled answer for the year (never a visa label).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation

OP = "amend_1040nr"
YEAR = 2025
_NR, _R = "1040-NR", "1040"
_PACK = {_NR: "f1040nr", _R: "f1040"}
_I1040X_URL = "https://www.irs.gov/pub/irs-pdf/i1040x.pdf"
_P519_URL = "https://www.irs.gov/pub/irs-pdf/p519.pdf"
_I1040NR_URL = "https://www.irs.gov/pub/irs-pdf/i1040nr.pdf"
PAPER_PROCEDURE = (
    "Instructions for Form 1040-X (Rev. December 2025) p. 2: \"If you are filing Form 1040-X on paper to amend Form "
    "1040-NR, or to file the correct return, do the following. • Enter your name, current address, and social security "
    "number (SSN) or individual taxpayer identification number (ITIN) on the front of Form 1040-X. • Don't enter any "
    "other information on page 1. Also don't complete Part I on page 2 of Form 1040-X. • Enter in Part II—Explanation "
    "of Changes the reason you are filing Form 1040-X. • Complete a new or corrected return (Form 1040, 1040-SR, "
    "1040-NR, etc.). • Across the top of the new or corrected return, write “Amended.” • Attach the new or corrected "
    "return to the back of Form 1040-X.\""
)
AMENDED_LABEL = ("Pub. 519 (2025) p. 51: \"check the “Other” checkbox on top of the corrected return and write "
                 "“Amended” on the entry line\" (the 2025 forms' 'Other' box carries i1040x's \"Amended\" across the "
                 "top)")
_STATUS_KEYS = {
    _NR: {"single": "filing_status.single", "married_filing_separately": "filing_status.married_filing_separately",
          "qualifying_surviving_spouse": "filing_status.qualifying_surviving_spouse"},
    _R: {"single": "filing_status.single", "married_filing_jointly": "filing_status.mfj",
         "married_filing_separately": "filing_status.mfs", "head_of_household": "filing_status.hoh",
         "qualifying_surviving_spouse": "filing_status.qss"},
}
# Review rows: (role, label, {form: line expression (sum of lines)}).
_ROLES: tuple[tuple[str, str, dict[str, tuple[str, ...]]], ...] = (
    ("agi", "Adjusted gross income", {_R: ("11a",), _NR: ("11a",)}),
    ("deductions", "Total deductions (line 14)", {_R: ("14",), _NR: ("14",)}),
    ("taxable_income", "Taxable income", {_R: ("15",), _NR: ("15",)}),
    ("tax", "Tax (line 16)", {_R: ("16",), _NR: ("16",)}),
    ("credits", "Nonrefundable credits (line 21)", {_R: ("21",), _NR: ("21",)}),
    ("nec_tax", "30% tax on income not effectively connected (1040-NR 23a)", {_R: (), _NR: ("23a",)}),
    ("other_taxes", "Other taxes (1040 line 23 / 1040-NR 23b + 23c)", {_R: ("23",), _NR: ("23b", "23c")}),
    ("total_tax", "Total tax (line 24)", {_R: ("24",), _NR: ("24",)}),
    ("withholding", "Federal income tax withheld (1040 25d / 1040-NR 25d-25g)",
     {_R: ("25d",), _NR: ("25d", "25e", "25f", "25g")}),
    ("estimated", "Estimated tax payments (line 26)", {_R: ("26",), _NR: ("26",)}),
    ("refundable_credits", "Other payments and refundable credits (line 32)", {_R: ("32",), _NR: ("32",)}),
    ("total_payments", "Total payments (line 33)", {_R: ("33",), _NR: ("33",)}),
    ("overpaid", "Overpaid (line 34)", {_R: ("34",), _NR: ("34",)}),
    ("owed", "Amount you owe (line 37)", {_R: ("37",), _NR: ("37",)}),
)
_DIRECT_DEPOSIT = ("35a.form_8888", "35b", "35c.checking", "35c.savings", "35d", "35e")


def _refuse(text: str) -> ValueError:
    return ValueError(f"{OP} REFUSED: {text} No number is given here.")


class CorrectedReturn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    form: Literal["1040", "1040-NR"]
    pack: Literal["f1040", "f1040nr"]
    values: dict[str, int | str | bool] = Field(description="fill_form values: the corrected lines, the filing-status "
                                                            "box, the 'Other' box and \"Amended\". Add name, address "
                                                            "and identifying number from the profile.")
    independent: dict[str, int] = Field(description="verify_form's `independent` (the money lines).")


class ReviewRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    label: str
    original: int | None
    corrected: int | None
    change: int | None
    original_lines: str
    corrected_lines: str


class AmendNRResult(BaseModel):
    """A paper Form 1040-X for a Form 1040-NR (or a switch of form): printable fields apart from the review."""

    model_config = ConfigDict(extra="forbid")

    year: int
    switch: Literal["none", "1040_to_1040nr", "1040nr_to_1040"]
    procedure: str
    printable_1040x: dict[str, str] = Field(description="f1040x fill values: only Part II's explanation here; add "
                                                        "name, current address and SSN/ITIN. Nothing else on page "
                                                        "1, Part I blank (verify_filing checks it).")
    printable_corrected: CorrectedReturn
    review_only: dict[str, Any] = Field(description="NOT PRINTED: the comparison rows and the payment reconciliation.")
    explanation_points: list[str]
    bottom_line: int = Field(description="+ the further refund expected / - the tax to pay with the 1040-X (review).")
    manifest_item: dict[str, Any]
    mailing: str
    checks: list[str]
    confirm: list[str]
    inputs: dict[str, Any]
    work: str
    citations: list[Citation]


def _pack(form_key: str) -> Any:
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    return load_pack(formpacks_dir() / "federal" / str(YEAR) / form_key / "pack.yaml")


def _whole(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _refuse(f"{name} must be a whole-dollar integer, got {value!r}.")
    return value


def _parse(raw: Any, name: str) -> dict[str, Any]:
    if not isinstance(raw, Mapping) or set(raw) - {"form", "filing_status", "dual_status", "lines", "source"}:
        raise _refuse(f"{name} must be {{form, filing_status, dual_status, lines, source?}}, got {raw!r}.")
    form = raw.get("form")
    if form == "1040-SR":
        raise _refuse(f"{name}.form '1040-SR' is not worked by this op (its 2025 pack is not mapped); use the "
                      f"Form 1040 lines only if the return was a Form 1040.")
    if form not in (_R, _NR):
        raise _refuse(f"{name}.form must be '1040' or '1040-NR', got {form!r}.")
    if not isinstance(raw.get("dual_status"), bool):
        raise _refuse(f"{name}.dual_status is required (true/false), got {raw.get('dual_status')!r}.")
    if raw["dual_status"]:
        raise _refuse(f"{name} is a dual-status return: amending one means correcting the return AND its statement "
                      f"(Pub. 519 ch. 6), which this op does not work. Use a paid preparer.")
    status = raw.get("filing_status")
    if status not in _STATUS_KEYS[form]:
        raise _refuse(f"{name}.filing_status {status!r} is not a Form {form} status ({', '.join(_STATUS_KEYS[form])})"
                      + (" — Form 1040-NR has no joint or head-of-household status (a nonresident alien cannot use "
                         "them, Instructions for Form 1040-NR (2025), Filing Status)" if form == _NR else "") + ".")
    lines = raw.get("lines")
    if not isinstance(lines, Mapping) or not lines:
        raise _refuse(f"{name}.lines must map the {YEAR} Form {form} pack's money lines to whole dollars.")
    pack = _pack(_PACK[form])
    money = {f.line for f in pack.fields if f.type == "money"}
    bad = sorted(k for k in lines if k not in money)
    if bad:
        raise _refuse(f"{name}.lines has keys that are not money lines of the {YEAR} Form {form}: {bad}"
                      + (" (Form 1040-NR has no EIC line, no American opportunity credit line and no standard "
                         "deduction line 12e: those are resident-only)" if form == _NR else "") + ".")
    vals = {k: _whole(v, f"{name}.lines['{k}']") for k, v in lines.items()}
    for k, v in vals.items():
        if v < 0 and k not in ("7a",):
            raise _refuse(f"{name}.lines['{k}'] = {v} is negative; only a capital loss (7a) may be.")
    return {"form": form, "filing_status": status, "lines": vals, "pack": pack, "source": raw.get("source")}


def _sum(ret: dict[str, Any], lines: tuple[str, ...]) -> int | None:
    return sum(ret["lines"].get(k, 0) for k in lines) if lines else None


def _relations(ret: dict[str, Any]) -> list[str]:
    from taxfill_core.verify import relations  # noqa: PLC0415

    return [c.relation for c in relations(ret["pack"], ret["lines"]) if c.status != "PASS"]


def amend_1040nr(
    year: int,
    original: Mapping[str, Any],
    corrected: Mapping[str, Any],
    payments: Mapping[str, Any] | None = None,
    explanation: str | None = None,
    residency: Mapping[str, Any] | None = None,
    india_treaty_standard_deduction: bool = False,
    efile: bool = False,
    previously_amended: bool = False,
    irs_adjusted: bool = False,
    original_filed_date: str | None = None,
    as_of: str | None = None,
) -> AmendNRResult:
    """Paper Form 1040-X for a TY2025 Form 1040-NR, or a 1040 <-> 1040-NR switch. See the module docstring.

    Args:
        original / corrected: {form: '1040' | '1040-NR', filing_status, dual_status (false), lines: the 2025 pack's
            money lines, whole dollars}. At least one side is a Form 1040-NR.
        payments: {paid_with_original? (TAX paid with the original, no penalty or interest; required when the original
            showed an amount owed), paid_after_filing?, refund_received? (required when the original claimed a refund),
            refund_difference? ('treasury_offset' | 'not_yet_issued' when refund_received differs)}.
        explanation: Part II's text; when omitted a draft is built from the changes (confirm it).
        residency: the residency tool's result for 2025 — REQUIRED for a switch of form; its return_form must be the
            corrected form and it must be definitive.
        india_treaty_standard_deduction: the corrected 1040-NR takes the standard deduction under Article 21(2) of the
            U.S.-India treaty (students and business apprentices).
        efile / previously_amended / irs_adjusted: REFUSED when true (e-file completes the whole 1040-X; an earlier
            amendment or IRS change makes column A the adjusted figures, which are not inputs).
        original_filed_date / as_of: ISO dates for the refund-claim time limit note.
    """
    if isinstance(year, bool) or year != YEAR:
        raise _refuse(f"amending a Form 1040-NR is worked for TY2025 only (the 2025 forms carry the 'Other' box); got "
                      f"{year!r}. Earlier years: follow the paper procedure by hand ({PAPER_PROCEDURE}).")
    if efile is not False:
        raise _refuse("an e-filed 1040-X for a Form 1040-NR: \"If you are electronically filing Form 1040-X to amend "
                      "Form 1040-NR, you must complete the Form 1040-X in its entirety\" (i1040x p. 2) — not worked "
                      "here; this op prepares the paper procedure only.")
    if previously_amended is not False or irs_adjusted is not False:
        raise _refuse("the return was amended before or changed by the IRS: the comparison must start from the "
                      "adjusted figures (i1040x p. 7, Column A), which this op does not take.")
    orig = _parse(original, "original")
    corr = _parse(corrected, "corrected")
    if _NR not in (orig["form"], corr["form"]):
        raise _refuse("neither return is a Form 1040-NR: amend a Form 1040 with calc op form_1040x.")
    switch = ("none" if orig["form"] == corr["form"] else
              "1040_to_1040nr" if corr["form"] == _NR else "1040nr_to_1040")
    checks: list[str] = []
    confirm: list[str] = []

    # The corrected return is filed as it stands: its own arithmetic must hold.
    failed = _relations(corr)
    if failed:
        raise _refuse(f"the corrected Form {corr['form']} fails its own printed arithmetic: {'; '.join(failed)}.")
    checks.append(f"the corrected Form {corr['form']}: every printed relation holds")
    orig_failed = _relations(orig)
    if orig_failed:
        confirm.append(f"The original as given fails its own arithmetic ({'; '.join(orig_failed)}): check it was "
                       f"transcribed as filed; the review compares it as given.")
    deposit = [k for k in _DIRECT_DEPOSIT if k in corr["lines"]]
    if deposit:
        raise _refuse(f"direct-deposit lines {deposit} on the corrected return: \"A refund on a paper-filed amended "
                      f"return can't be deposited directly to your bank account\" (i1040x p. 10). Leave them blank.")
    if corr["lines"].get("36", 0) != orig["lines"].get("36", 0):
        raise _refuse("line 36 (applied to 2026 estimated tax) differs from the original: \"If you elected to apply "
                      "any part of an overpayment on your original return to your next year's estimated tax, you can't "
                      "reverse that election on your amended return\" (i1040x p. 10); an increase is not worked.")

    # Nonresident rules on a corrected 1040-NR — never resident arithmetic.
    if corr["form"] == _NR:
        from taxfill_core.calc import standard_deduction  # noqa: PLC0415

        status = corr["filing_status"]
        std = standard_deduction("married_filing_jointly" if status == "qualifying_surviving_spouse" else status,
                                 YEAR).amount
        line12 = corr["lines"].get("12", 0)
        if india_treaty_standard_deduction:
            if line12 != std:
                raise _refuse(f"india_treaty_standard_deduction: line 12 must be the Form 1040 standard deduction for "
                              f"the status, {std:,}, got {line12:,} (Instructions for Form 1040-NR (2025), Line 12).")
            confirm.append("Article 21(2) of the U.S.-India treaty (students and business apprentices): confirm "
                           "eligibility; report the treaty position as the 1040-NR instructions say.")
        elif line12 and line12 == std:
            raise _refuse(f"line 12 of the corrected Form 1040-NR is {line12:,}, the 2025 standard deduction: a "
                          f"nonresident itemizes on Schedule A (Form 1040-NR); the standard deduction is only for "
                          f"\"certain residents of India\" under Article 21(2) (Instructions for Form 1040-NR (2025), "
                          f"Line 12) — pass india_treaty_standard_deduction if that applies.")
        checks.append("the corrected Form 1040-NR uses a nonresident filing status and no standard deduction "
                      "(unless the India Article 21(2) exception is claimed)")
        confirm.append("Attach Schedule OI (Form 1040-NR) — \"include that schedule with your Form 1040-NR\" — and "
                       "Schedule A (Form 1040-NR) for any line 12 amount.")
    elif india_treaty_standard_deduction:
        raise _refuse("india_treaty_standard_deduction applies only to a corrected Form 1040-NR.")

    # A switch of form rests on the residency engine's settled answer.
    if switch != "none":
        res = residency if isinstance(residency, Mapping) else None
        if res is None:
            raise _refuse(f"a switch from Form {orig['form']} to Form {corr['form']} needs residency = the residency "
                          f"tool's 2025 result: the right form follows the substantial presence test, the exempt "
                          f"years and the green card test, never a visa label.")
        if res.get("target_year") != YEAR or res.get("definitive") is not True or res.get("return_form") != corr["form"]:
            raise _refuse(f"the residency result does not settle a Form {corr['form']} year (target_year "
                          f"{res.get('target_year')!r}, return_form {res.get('return_form')!r}, definitive "
                          f"{res.get('definitive')!r}): a dual_status / undetermined answer is not a switch this op "
                          f"works; settle its open_questions first.")
        checks.append(f"the residency engine's settled 2025 answer is Form {corr['form']}")
        if switch == "1040_to_1040nr":
            confirm += [
                "The 1040-NR has no standard deduction (except India Article 21(2)), no EIC and no education credits: "
                "the corrected tax is usually higher than the 1040's.",
                "Attach Form 8843 for days excluded as an exempt individual (Pub. 519 (2025) ch. 1).",
                "Social security and Medicare tax withheld from an exempt F/J/M/Q nonresident's wages is not refunded "
                "on this return: ask the employer, then Forms 843 and 8316 (calc op employee_fica).",
            ]
        else:
            confirm += [
                "A resident reports worldwide income on Form 1040 and may take the standard deduction; check every "
                "foreign-source item the 1040-NR left out.",
                "Mail per the Form 1040-X Where To File chart for where you live now (file_and_pay with this "
                "manifest_item and your state).",
            ]
    elif orig["filing_status"] != corr["filing_status"]:
        confirm.append(f"Filing status changes from {orig['filing_status']} to {corr['filing_status']}: explain why "
                       f"in Part II.")

    # Review-only comparison, by meaning.
    rows: list[ReviewRow] = []
    for role, label, by_form in _ROLES:
        o_lines, c_lines = by_form[orig["form"]], by_form[corr["form"]]
        o, c = _sum(orig, o_lines), _sum(corr, c_lines)
        rows.append(ReviewRow(role=role, label=label, original=o, corrected=c,
                              change=None if o is None or c is None else c - o,
                              original_lines=" + ".join(o_lines) or "n/a", corrected_lines=" + ".join(c_lines) or "n/a"))
    by_role = {r.role: r for r in rows}

    # Payment reconciliation (the 1040-X lines 16-22 logic; review only on paper).
    pay = dict(payments or {})
    extra = set(pay) - {"paid_with_original", "paid_after_filing", "refund_received", "refund_difference"}
    if extra:
        raise _refuse(f"payments has keys this op does not read: {sorted(extra)}.")
    o_overpaid, o_owed = orig["lines"].get("34", 0), orig["lines"].get("37", 0)
    o_penalty, o_refund = orig["lines"].get("38", 0), orig["lines"].get("35a", 0)
    paid_with = pay.get("paid_with_original")
    if o_owed and paid_with is None:
        raise _refuse(f"the original showed {o_owed:,} owed: payments.paid_with_original (the TAX paid with it, not "
                      f"the penalty or interest) is required — asked, never assumed.")
    paid_with = _whole(paid_with or 0, "payments.paid_with_original")
    if paid_with > max(0, o_owed - o_penalty) and paid_with:
        raise _refuse(f"paid_with_original {paid_with:,} is more than the tax the original showed owed "
                      f"({o_owed - o_penalty:,} after the {o_penalty:,} estimated tax penalty): record a later payment "
                      f"as paid_after_filing and leave out penalties and interest.")
    paid_after = _whole(pay.get("paid_after_filing", 0), "payments.paid_after_filing")
    if o_refund:
        received = pay.get("refund_received")
        if received is None:
            raise _refuse(f"the original claimed a {o_refund:,} refund: payments.refund_received is required.")
        received = _whole(received, "payments.refund_received")
        if received != o_refund and pay.get("refund_difference") not in ("treasury_offset", "not_yet_issued"):
            raise _refuse(f"refund_received {received:,} is not the {o_refund:,} claimed: pass refund_difference "
                          f"'treasury_offset' or 'not_yet_issued' (an IRS change to the refund is not worked).")
        if received != o_refund:
            confirm.append(f"Refund received {received:,} vs claimed {o_refund:,} ({pay['refund_difference']}): the "
                           f"original overpayment still counts in full (i1040x Line 18).")
    c_tax = by_role["total_tax"].corrected or 0
    c_payments = by_role["total_payments"].corrected or 0
    total_paid = c_payments + paid_with + paid_after
    net = total_paid - o_overpaid
    owe_now, refund_now = max(0, c_tax - net), max(0, net - c_tax)
    reconciliation = {
        "corrected_total_payments": c_payments, "paid_with_original": paid_with, "paid_after_filing": paid_after,
        "total_paid": total_paid, "original_overpayment": o_overpaid, "net_payments_kept": net,
        "corrected_total_tax": c_tax, "further_refund": refund_now, "tax_to_pay_now": owe_now,
        "work": (f"({c_payments:,} corrected payments + {paid_with:,} paid with the original + {paid_after:,} paid "
                 f"after) - {o_overpaid:,} original overpayment = {net:,} kept; against the corrected total tax "
                 f"{c_tax:,}: {'further refund ' + format(refund_now, ',') if refund_now else 'pay ' + format(owe_now, ',')}"
                 f" (the 1040-X lines 16-22 logic, i1040x pp. 9-10)."),
    }
    c_refund_line = corr["lines"].get("34", 0)
    if c_refund_line != refund_now or corr["lines"].get("37", 0) != owe_now:
        confirm.append(f"The corrected return's own refund / amount-owed lines (34: {c_refund_line:,}, 37: "
                       f"{corr['lines'].get('37', 0):,}) show the return as it should have been filed; what changes "
                       f"hands NOW is the reconciliation: {'a further refund of ' + format(refund_now, ',') if refund_now else 'pay ' + format(owe_now, ',') + ' with the 1040-X' if owe_now else 'nothing'}"
                       f" (\"Any additional refund you are entitled to on Form 1040-X will be sent separately\", "
                       f"i1040x Line 18). Interest on tax paid late is billed by the IRS; leave it out.")

    # Part II.
    points = []
    if switch == "1040_to_1040nr":
        points.append("Form 1040-NR attached, in place of the original Form 1040: I was a nonresident alien for 2025.")
    elif switch == "1040nr_to_1040":
        points.append("Form 1040 attached, in place of the original Form 1040-NR: I was a resident alien for all of 2025.")
    else:
        points.append("Amending Form 1040-NR: the corrected Form 1040-NR is attached.")
    for r in rows:
        if r.change:
            points.append(f"{r.label}: {r.original:,} -> {r.corrected:,} ({'+' if r.change > 0 else ''}{r.change:,}).")
    # The front of the paper form has no amounts and the corrected return shows its own, so nothing else on paper says what
    # changes hands: "the reason you are filing Form 1040-X" (i1040x p. 2) is that too.
    before = [text for amount, text in (
        (o_overpaid, f"the overpayment of {o_overpaid:,} on the original return"),
        (paid_with + paid_after, f"the {paid_with + paid_after:,} of tax I already paid")) if amount]
    if before and (corr["lines"].get("34", 0), corr["lines"].get("37", 0)) != (refund_now, owe_now):
        points.append(f"Counting {' and '.join(before)}, " + (
            f"I owe {owe_now:,} with this amended return." if owe_now else
            f"I claim a refund of {refund_now:,}." if refund_now else "nothing is owed or refunded now."))
    text = explanation.strip() if isinstance(explanation, str) and explanation.strip() else " ".join(points)
    if explanation is None:
        confirm.append("Part II's explanation is a DRAFT built from the changes: say WHY each changed (e.g. a "
                       "missed Form 1042-S, a treaty article) before printing.")

    values: dict[str, Any] = {"special_processing.other": True, "special_processing.other_text": "Amended",
                              _STATUS_KEYS[corr["form"]][corr["filing_status"]]: True, **corr["lines"]}
    corrected_doc = CorrectedReturn(form=corr["form"], pack=_PACK[corr["form"]], values=values,
                                    independent=dict(corr["lines"]))
    def _iso(value: Any, name: str) -> date | None:
        if value is None:
            return None
        try:
            return date.fromisoformat(value) if isinstance(value, str) else None
        except ValueError:
            pass
        raise _refuse(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}.")

    filed, today = _iso(original_filed_date, "original_filed_date"), _iso(as_of, "as_of")
    if (original_filed_date is not None and filed is None) or (as_of is not None and today is None):
        raise _refuse("original_filed_date and as_of must be ISO date strings (YYYY-MM-DD).")
    if filed and today:
        # A 1040-NR filer without wages subject to withholding is due June 15 (Instructions for Form 1040-NR (2025),
        # When To File); everyone else April 15. An early return counts as filed on the due date (IRC 6513(a)).
        no_wage_withholding = orig["form"] == _NR and not orig["lines"].get("25a") and not orig["lines"].get("1a")
        due = date(YEAR + 1, 6, 15) if no_wage_withholding else date(YEAR + 1, 4, 15)
        start = max(filed, due)
        limit = date(start.year + 3, start.month, 28 if (start.month, start.day) == (2, 29) else start.day)
        if today > limit and refund_now:
            confirm.append(f"Time limit: a refund claim is due within 3 years of filing ({limit}, an early return "
                           f"counting as filed on the due date) or 2 years of paying the tax — {limit} has passed "
                           f"(Pub. 519 (2025) p. 51); only tax paid in the last 2 years can come back.")
        else:
            checks.append(f"refund-claim time limit: 3 years from {start} ({limit}) or 2 years from payment")
        if no_wage_withholding:
            confirm.append("Due date read as June 15, 2026 (no wages subject to withholding on the original "
                           "1040-NR); confirm.")
    mailing = ("Department of the Treasury, Internal Revenue Service, Austin, TX 73301-0215 (Instructions for Form "
               "1040-X, Where To File: \"with Form 1040-NR\"; an IRS notice's own address takes precedence)"
               if corr["form"] == _NR or orig["form"] == _NR and switch == "none" else
               "the Form 1040-X Where To File chart for where you live now (file_and_pay with this manifest_item and "
               "state); an IRS notice's own address takes precedence")
    bottom = refund_now if refund_now else -owe_now
    work = (f"Paper procedure ({switch}): the 1040-X carries only identity and Part II; the corrected Form "
            f"{corr['form']} is attached marked \"Amended\". Review: total tax {by_role['total_tax'].original:,} -> "
            f"{c_tax:,}. {reconciliation['work']}")
    return AmendNRResult(
        year=YEAR, switch=switch, procedure=PAPER_PROCEDURE + " " + AMENDED_LABEL,
        printable_1040x={"explanation": text}, printable_corrected=corrected_doc,
        review_only={"NOT_PRINTED": "Review only — never written on the paper 1040-X (page 1 carries no amounts "
                                    "beside a Form 1040-NR).",
                     "comparison": [r.model_dump() for r in rows], "reconciliation": reconciliation},
        explanation_points=points, bottom_line=bottom,
        manifest_item={"form": "1040-X", "tax_year": YEAR, "bottom_line": bottom, "amended": True,
                       "attached_forms": [corr["form"]],
                       # P-045 audit: file_and_pay follows the paper procedure for a 1040-NR original (a switch too).
                       "original_form": orig["form"]},
        mailing=mailing, checks=checks, confirm=confirm,
        inputs={"year": year, "original": {k: orig[k] for k in ("form", "filing_status", "lines", "source")} | {
            "dual_status": False}, "corrected": {k: corr[k] for k in ("form", "filing_status", "lines", "source")} | {
            "dual_status": False}, "payments": pay, "explanation": explanation,
                "india_treaty_standard_deduction": india_treaty_standard_deduction,
                "original_filed_date": original_filed_date, "as_of": as_of},
        work=work,
        citations=[
            Citation(source="Instructions for Form 1040-X (Rev. December 2025): Resident and nonresident aliens (p. 2); "
                            "Columns A Through C (p. 7); Lines 16-22 (pp. 9-10); Assembling Your Return and Where To "
                            "File (p. 11)", url=_I1040X_URL),
            Citation(source="IRS Pub. 519 (2025), ch. 7, Amended Returns and Claims for Refund (p. 51)", url=_P519_URL),
            Citation(source="Instructions for Form 1040-NR (2025): Line 12 (India Article 21(2)); Schedule OI",
                     url=_I1040NR_URL),
        ],
    )
