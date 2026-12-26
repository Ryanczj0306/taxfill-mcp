"""A wage-only TY2025 dual-status return and its statement — calc op ``dual_status_return`` (P-045, DS1).

Supported scope (everything else is REFUSED with the reason, never approximated):

* TY2025; one change of status in the year — ``arrival`` (a nonresident who becomes a resident, resident on December
  31: the return is Form 1040, the statement Form 1040-NR) or ``departure`` (a resident under the substantial
  presence test who leaves with an earlier residency termination date: the return is Form 1040-NR, the statement
  Form 1040);
* income: U.S.-source wages on Forms W-2 (each split between the two periods by pay date) and foreign-source wages
  received while a nonresident (not taxable: listed, never added); filing status single or married filing separately;
* deductions: itemized amounts the caller figured for each period (Schedule A (Form 1040) for the resident period,
  Schedule A (Form 1040-NR) for the nonresident period) — never the standard deduction;
* payments: Form W-2 withholding, estimated tax, and (departure) tax paid with Form 1040-C.

Sources, read 2026-12-20: IRS Pub. 519 (2025) ch. 6 (pp. 45-48) and the Instructions for Form 1040-NR (2025),
Dual-Status Taxpayers (pp. 13-15); Instructions for Form 1040 (2025), Line 12c; Pub. 519 (2025) ch. 1, Last Year of
Residency (p. 12). Quoted in the result:

* Income: "All income for your period of residence and all income that is effectively connected with a trade or
  business in the United States for your period of nonresidence, after allowable deductions, are added and taxed at
  the rates that apply to U.S. citizens and residents." For the nonresident part, "you are taxed on income from U.S.
  sources and on certain foreign source income treated as effectively connected"; "income you received from sources
  outside the United States while a nonresident alien isn't taxable in most cases". Only U.S.-source wages are
  effectively connected wages (i1040nr Line 1a: "Only U.S. source income is included on line 1a as effectively
  connected wages").
* Restrictions: "You can't take the standard deduction even for the part of the year you were a resident alien";
  "You can't use the Head of household Tax Table column"; "You can't file a joint return unless you elect to be
  taxed as a resident alien"; married: "you must use the Married filing separately column"; "You can't take the
  earned income credit, the credit for the elderly or disabled, or any education credit". Form 1040 line 12c: "If
  you were a dual-status alien, check the box on line 12c" and then "your standard deduction is zero".
* Forms: resident at year end — "file Form 1040 or 1040-SR. Enter “Dual-Status Return” across the top and attach a
  statement showing your income for the part of the year you were a nonresident. You can use Form 1040-NR as the
  statement; enter “Dual-Status Statement” across the top. Don't sign the Form 1040-NR."; nonresident at year end —
  the mirror image with Form 1040-NR as the return and Form 1040 as the (unsigned) statement. Pub. 519 (2025) p. 48:
  "Check the “Other” checkbox on top of the return and write “Dual Status Return” on the entry line" / "“Dual Status
  Stmt”" ("For 2025, the “Other” checkbox was added on Forms 1040, 1040-SR, and 1040-NR."). Paper only: "Dual-status
  taxpayers cannot e-file their U.S. income tax return for tax year 2025." Mail: Austin, TX 73301-0215 (no payment) /
  P.O. Box 1303, Charlotte, NC 28201-1303 (with a payment), i1040nr p. 13.
* Withholding: "When filing Form 1040 ... show the total tax withheld on Form 1040 ... line 25d. Enter amounts from
  the attached statement (Form 1040-NR, lines 25d through 25g) in the space to the right of line 25d"; the mirror
  for Form 1040-NR. Tax paid with Form 1040-C goes on Form 1040-NR line 29.

taxfill's reading where the 2025 texts give no line-by-line layout (labelled so in the result): the RETURN carries
the combined figures the tax is figured on (both periods' taxable wages, the allowable deductions, the tax on the
total, every W-2's withholding on lines 25a / 25d), so its own arithmetic and the pack relations hold; the STATEMENT
shows the other period's income, its own itemized deductions, that period's taxable income and that period's
withholding on line 25d, which the return's line 25d includes and identifies to its right (as the Form 1040-NR
instructions say); the statement's tax, payment-total and refund lines stay blank.

:func:`work_dual_status` is the working part, without the words around the figures. It also takes 2026, for
``taxfill_core/compute`` only: the op refuses that year, because its instructions are drafts. The draft Instructions for
Form 1040-NR (2026) (Dec 10, 2026), pp. 14-16, read 2026-12-23, print the same rules, labels and addresses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.compute.lines import printed
from taxfill_core.knowledge import Citation

OP = "dual_status_return"
YEAR = 2025
RETURN_LABEL = "Dual Status Return"
STATEMENT_LABEL = "Dual Status Stmt"
_P519_URL = "https://www.irs.gov/pub/irs-pdf/p519.pdf"
_I1040NR_URL = "https://www.irs.gov/pub/irs-pdf/i1040nr.pdf"
_I1040_URL = "https://www.irs.gov/pub/irs-pdf/i1040gi.pdf"
# Additional Medicare Tax thresholds, IRC 3101(b)(2) / 1401(b)(2) (not indexed): wages above these are out of scope.
_ADDL_MEDICARE = {"single": 200_000, "married_filing_separately": 125_000}
_STATUS_KEY = {"f1040": {"single": "filing_status.single", "married_filing_separately": "filing_status.mfs"},
               "f1040nr": {"single": "filing_status.single",
                           "married_filing_separately": "filing_status.married_filing_separately"}}
MAILING = ("Paper only. Without a payment: Department of the Treasury, Internal Revenue Service, Austin, TX "
           "73301-0215, USA. With a payment: Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303, USA "
           "(Instructions for Form 1040-NR (2025), What and Where To File for a Dual-Status Year, p. 13).")
RESTRICTIONS = [
    "Instructions for Form 1040-NR (2025) p. 14: \"Standard deduction. You can't take the standard deduction even for "
    "the part of the year you were a resident alien.\" (Form 1040 line 12c: \"If you checked the box on line 12c, "
    "your standard deduction is zero\")",
    "\"Head of household. You can't use the Head of household Tax Table column or Section D of the Tax Computation "
    "Worksheet\"",
    "\"Joint return. You can't file a joint return unless you elect to be taxed as a resident alien\"",
    "\"Tax rates. If you were married and a nonresident of the United States for all or part of the tax year and you "
    "don't make the election ... you must use the Married filing separately column in the Tax Table\"",
    "\"Tax credits. You can't take the earned income credit, the credit for the elderly or disabled, or any education "
    "credit unless you elect to be taxed as a resident alien\"",
]
_P519_CITATION = Citation(
    source="IRS Pub. 519 (2025), ch. 6 Dual-Status Tax Year: Income Subject to Tax, Restrictions, How To "
           "Figure Your Tax, Credits, Payments, Forms To File (pp. 45-48)", url=_P519_URL)
# For a single line of the two returns, with the page. There is no Pub. 519 (2026) yet.
_P519_2025 = "https://www.irs.gov/pub/irs-prior/p519--2025.pdf"
BY_PERIOD = Citation(source="IRS Pub. 519 (2025), ch. 6, Income Subject to Tax, pp. 45-46", url=_P519_2025)
NO_STANDARD_DEDUCTION = Citation(
    source='IRS Pub. 519 (2025), ch. 6, Restrictions for Dual-Status Taxpayers, p. 46: "You cannot use the standard deduction"',
    url=_P519_2025)
# By year, as far as the year's instructions were read. There is no Pub. 519 (2026) yet.
_CITATIONS = {
    2025: [
        _P519_CITATION,
        Citation(source="Instructions for Form 1040-NR (2025), Dual-Status Taxpayers (pp. 13-15); Line 1a (p. 17)",
                 url=_I1040NR_URL),
        Citation(source="Instructions for Form 1040 (2025), Line 12c and Exception 3—Dual-status alien", url=_I1040_URL),
    ],
    2026: [
        _P519_CITATION,
        Citation(source="DRAFT Instructions for Form 1040-NR (2026), Dec 10, 2026, Dual-Status Taxpayers (pp. 14-16); "
                        "Line 1a (p. 19)", url="https://www.irs.gov/pub/irs-dft/i1040nr--dft.pdf"),
        Citation(source="DRAFT Instructions for Form 1040 (2026), Nov 24, 2026, Line 12c (p. 37)",
                 url="https://www.irs.gov/pub/irs-dft/i1040gi--dft.pdf"),
    ],
}
_DEPARTURE_CITATION = Citation(source="IRS Pub. 519 (2025), ch. 1, Last Year of Residency (pp. 12-13)",
                               url=_P519_URL)

Direction = Literal["arrival", "departure"]


def _refuse(text: str) -> ValueError:
    return ValueError(f"{OP} REFUSED: {text} No number is given here.")


# ── The bounded support, said the same way on every surface (residency, intake, estimate, file_and_pay, docs) ─────
# P-045 audit (2026-12-21): the older surfaces called EVERY dual-status year "NOT SUPPORTED" although this op prepares
# the TY2025 wage-only case. SCOPE names the bounds this op enforces (dual_status_return below refuses anything else);
# HANDOFF is what is left outside them; PAPER_ONLY quotes Pub. 519 (2025) p. 48 ("Forms To File", Caution).
SCOPE = (
    "calc op dual_status_return prepares a dual-status year ONLY inside these bounds: TY2025; one change of status "
    "(an arrival — a resident on December 31 under the substantial presence test, the green card test or an elected "
    "First-Year Choice — or a departure under a residency termination date); filing status single or married filing "
    "separately; income = U.S.-source Form W-2 wages split by pay date between the two periods (foreign-source wages "
    "received while a nonresident are listed, not taxed); itemized deductions only (no standard deduction); no "
    "credits, no dependents, no other income, no adjustments, no treaty-exempt wages; Medicare wages at most $200,000 "
    "(single) / $125,000 (married filing separately)"
)
HANDOFF = ("Outside those bounds taxfill does not prepare the dual-status return: use a paid preparer, or follow Pub. "
           "519 ch. 6 by hand.")
PAPER_ONLY = ("Pub. 519 (2025) p. 48: \"Dual-status taxpayers cannot e-file their U.S. income tax return for tax year "
              "2025.\"")
# Profile document kinds inside the wage-only scope: the W-2s (W-2c included), and the paystub that splits each W-2 by
# pay date. A Form 1098 (mortgage interest) only feeds the itemized deductions the op takes per period. Review fix
# (2026-12-21): read with intake's token matchers (intake._mentions_w2 / intake._kind_token), so every spelling intake
# accepts — "W2 (Example Systems)", "Paystub (Sep 26)", "1098 (mortgage)" — is in scope; never an exact-string match.
# A kind that also names another information return (a 1099, a 1042-S, a W-2G) is other income however it starts.
_OTHER_FORM_TOKENS = ("1099", "1042", "W2G")
_PAYSTUB_TOKENS = ("PAYSTUB", "PAYSLIP", "PAYCHECKSTUB", "EARNINGSSTATEMENT")
# Form 1098 is the mortgage interest statement; 1098-C (vehicle donation), 1098-E (student loan interest), 1098-F
# (fines and penalties), 1098-MA (mortgage assistance), 1098-Q (longevity annuity) and 1098-T (tuition) are other
# forms — named by a suffix ("1098-T", "1098 E", "1098T") or by their subject ("1098 (tuition)"). Never loose digits:
# "acct 10984" is no Form 1098.
_1098 = re.compile(r"(?<!\d)1098(?!\d)")
_1098_SUFFIX = re.compile(r"(?<!\d)1098(?:[A-Z]|\s*-\s*[A-Z]|\s+(?:MA|C|E|F|Q|T)(?![A-Z]))")
_NOT_MORTGAGE_1098 = ("TUITION", "STUDENT", "EDUCATION", "SCHOLARSHIP", "DONAT", "VEHICLE", "ANNUIT", "PENALT",
                      "ASSISTANCE")
_NO_W2_WAGES = ("no Form W-2 wages (every Form W-2 recorded is 'not_applicable'): calc op dual_status_return "
                "prepares only a year with U.S.-source Form W-2 wages")
_OUT_OF_SCOPE_STATUSES = {"married_filing_jointly": (
    "filing status married_filing_jointly: \"You can't file a joint return unless you elect to be taxed as a resident "
    "alien\" (Instructions for Form 1040-NR (2025) p. 14) — that IRC 6013(g)/(h) election makes the year a full "
    "resident year, not a dual-status one"),
    "head_of_household": ("filing status head_of_household: \"You can't use the Head of household Tax Table column\" "
                          "(Instructions for Form 1040-NR (2025) p. 14)"),
    "qualifying_surviving_spouse": "filing status qualifying_surviving_spouse: not worked by calc op dual_status_return",
}


class ScopeCheck(BaseModel):
    """Whether a dual-status year's RECORDED facts fall inside calc op dual_status_return's bounds (P-045 audit)."""

    model_config = ConfigDict(extra="forbid")

    year: int
    failed: list[str] = Field(description="Each bound the recorded facts break, with the rule: non-empty = NOT "
                                          "SUPPORTED (hand off).")
    pending: list[str] = Field(description="Inputs the op needs that are not recorded yet (ask; never assume).")
    confirm: list[str] = Field(default_factory=list, description="Facts the op takes on the user's word: confirm.")

    @property
    def in_scope(self) -> bool:
        return not self.failed


def _token(kind: str) -> str:
    from taxfill_core.intake import _kind_token  # noqa: PLC0415 - intake imports this module

    return _kind_token(str(kind))


def _kind_class(kind: str, foreign: frozenset[str] | set[str] = frozenset()) -> Literal[
        "w2", "paystub", "1098", "foreign", "other"]:
    """A profile document kind read the way intake reads it: a Form W-2 (W-2c included) by intake._mentions_w2, a
    paystub or a mortgage Form 1098 by a token test, a foreign-account record when its token is in ``foreign``;
    anything else — or a kind that also names a 1099, a 1042-S or a W-2G — 'other' (income or a credit outside the
    wage-only scope)."""
    from taxfill_core.intake import _mentions_w2  # noqa: PLC0415 - intake imports this module

    token = _token(kind)
    if any(t in token for t in _OTHER_FORM_TOKENS):
        return "other"
    if token in foreign:
        return "foreign"
    if any(t in token for t in _PAYSTUB_TOKENS):
        return "paystub"
    if _mentions_w2(str(kind)):
        return "w2"
    if _is_mortgage_1098(kind, token):
        return "1098"
    return "other"


def _is_mortgage_1098(kind: str, token: str) -> bool:
    """Form 1098, the mortgage interest statement ("1098", "Form 1098 (Example Bank)", "1098 (mortgage)") — never
    another 1098 form ("1098-T", "1098 E", "1098-MA (mortgage assistance)", "1098 (tuition)")."""
    upper = str(kind).upper()
    if not _1098.search(upper) or any(word in token for word in _NOT_MORTGAGE_1098):
        return False
    return "MORTGAGE" in token or not _1098_SUFFIX.search(upper)


def scope_check(year: int, *, filing_status: str | None, documents: list[tuple[str, str]] = (), dependents: int = 0,
                foreign_account_kinds: list[str] = (), other_income: list[str] = (),
                married: bool = False, unanswered: list[str] = ()) -> ScopeCheck:
    """The bounds of :func:`dual_status_return` against the facts a profile (or an estimate's income) records.

    ``documents`` are the TAXPAYER's (kind, status) pairs, each kind read with intake's matchers (:func:`_kind_class`);
    a status 'not_applicable' is an answer (no such document) — every Form W-2 answered so is a failed bound (no W-2
    wages), never a request for one. A W-2 is asked only while none is recorded, or one is still 'missing'.
    ``foreign_account_kinds`` are document kinds that record a foreign account (reporting, not income by itself: a
    confirm note). ``other_income`` names income or adjustments the caller already knows are recorded; ``unanswered``
    names inventory questions still open whose answer could put the year outside the bounds (asked, never assumed
    "no"). Nothing here
    elects anything or infers residency: the caller passes a year the residency engine already called dual-status."""
    failed: list[str] = []
    pending: list[str] = []
    confirm: list[str] = []
    if year != YEAR:
        failed.append(f"TY{year}: calc op dual_status_return works TY2025 only (the 2025 Forms 1040 and 1040-NR carry "
                      f"the 'Other' box and line 12c it fills)")
    if filing_status in _OUT_OF_SCOPE_STATUSES:
        failed.append(_OUT_OF_SCOPE_STATUSES[filing_status])
    elif filing_status == "single" and married:
        failed.append("filing status single while married: a married dual-status filer \"must use the Married filing "
                      "separately column\" (Instructions for Form 1040-NR (2025) p. 14); the single-rate exception "
                      "(certain married residents of Canada, Mexico or South Korea, or married U.S. nationals) is not "
                      "worked")
    elif filing_status is None:
        pending.append("household.filing_status — single, or married filing separately (\"you must use the Married "
                       "filing separately column\" when married, Instructions for Form 1040-NR (2025) p. 14)")
    if dependents:
        failed.append(f"{dependents} dependent(s): the child tax credit / credit for other dependents and the "
                      f"dependent care credit for a dual-status year (Pub. 519 (2025) ch. 6) are not worked")
    foreign = {_token(k) for k in foreign_account_kinds}
    docs = [(kind, status, _kind_class(kind, foreign)) for kind, status in documents]
    others = sorted({kind for kind, status, cls in docs if status in ("have", "missing") and cls == "other"})
    if others or other_income:
        failed.append(f"income or credit documents beyond W-2 wages ({', '.join([*others, *other_income])}): other "
                      f"income, Schedule 1 items, credits and treaty exemptions are outside the wage-only scope")
    w2 = [status for _, status, cls in docs if cls == "w2"]
    if w2 and all(status == "not_applicable" for status in w2):
        failed.append(_NO_W2_WAGES)
    elif not any(status == "have" for status in w2):
        pending.append("the Form W-2(s) (income_documents, kind 'W-2', status 'have') — the op is the wage-only return")
    elif "missing" in w2:
        pending.append("every Form W-2 recorded as 'missing' (income_documents)")
    stubs = [status for _, status, cls in docs if cls == "paystub"]
    if not any(status in ("have", "not_applicable") for status in stubs):
        pending.append("the paystub nearest before the change date for each W-2 (income_documents, kind 'paystub', "
                       "status 'have'; 'not_applicable' when every wage was paid in one period) — each W-2's boxes 1 "
                       "and 2 are split by PAY date between the nonresident and resident periods, and the two parts "
                       "must add to the W-2")
    pending.extend(unanswered)
    if any(status in ("have", "missing") for _, status, cls in docs if cls == "foreign"):
        confirm.append("a foreign account is recorded: confirm it paid no income in the resident period (worldwide "
                       "income then is taxable and outside the wage-only scope); FBAR / Form 8938 reporting is separate")
    confirm.append("every W-2 is for work done in the United States (U.S.-source) and no wage is treaty-exempt (Form "
                   "1040-NR line 1k): the op refuses treaty_exempt_wages")
    return ScopeCheck(year=year, failed=failed, pending=pending, confirm=confirm)


def _start_is_the_green_card(profile: Any, year: int, residency: Any) -> bool:
    """True only when the residency starting date IS the green card's start (identity.lpr_start inside ``year``).

    Pub. 519 (2025) p. 10: "If you meet both the substantial presence test and the green card test, your residency
    starting date is the earlier of the first day during the year you are present in the United States under the
    substantial presence test or as a lawful permanent resident." When the substantial presence test starts residency
    earlier, that start is the first day present (p. 9) — a green card later in the year does not settle it.
    ``residency`` is the residency engine's result for ``year``; None reads it from the profile with the call intake
    and the estimate make (residency_profile.classify_person, through intake._residency_view)."""
    ident = getattr(profile, "identity", None)
    lpr = getattr(getattr(ident, "lpr_start", None), "value", None)
    if not (isinstance(lpr, date) and lpr.year == year):
        return False
    if residency is None:
        from taxfill_core.intake import _residency_view  # noqa: PLC0415 - intake imports this module

        residency = _residency_view(profile, year)[1]
    start = getattr(residency, "residency_starting_date", None)
    return start is not None and str(start) == lpr.isoformat()


def profile_scope(profile: Any, year: int, *, other_income: list[str] = (), residency: Any = None) -> ScopeCheck:
    """:func:`scope_check` on a profile — the one reading intake and the estimate share: the TAXPAYER's income
    documents, the confirmed filing status, the dependents, the marriage, and the inventory questions still open
    (the Form 1095-A and the foreign-account answers, and the first day present unless the residency starting date is
    the green card's start). ``other_income``: income the caller's snapshot records. ``residency``: the residency
    engine's result for ``year`` when the caller has it (None: read from the profile)."""
    from taxfill_core.intake import (  # noqa: PLC0415 - intake imports this module
        _confirmed_status,
        _married_for_year,
        _mentions_1095a,
        _mentions_foreign_account,
    )

    docs = list(getattr(profile, "income_documents", None) or [])
    hh = getattr(profile, "household", None)
    # The change date is a recorded fact, never the visa timeline's period start (P-043): under the substantial
    # presence test the residency starting date is the first day present in the year (Pub. 519 (2025) p. 9). Review
    # fix (2026-12-21): a green card starting inside the year settles it only when the engine's starting date IS
    # identity.lpr_start — with the substantial presence test met earlier, the start is "the earlier of" the two
    # (p. 10), so the first day present is still asked.
    facts = getattr(profile, "residency_facts", None)
    first_day = (facts.first_day_present.get(year) if facts is not None else None)
    first_day_open = (getattr(first_day, "value", None) is None
                      and not _start_is_the_green_card(profile, year, residency))
    return scope_check(
        year, filing_status=_confirmed_status(profile),
        documents=[(d.kind, d.status) for d in docs if d.owner != "spouse"],
        dependents=len(hh.dependents) if hh is not None else 0,
        foreign_account_kinds=[d.kind for d in docs if _mentions_foreign_account(d.kind)],
        other_income=list(other_income), married=_married_for_year(profile, year),
        unanswered=[
            *([] if any(_mentions_1095a(d.kind) for d in docs) else [
                "the Marketplace coverage answer (income_documents.marketplace_coverage): a Form 1095-A brings the "
                "premium tax credit, outside the wage-only scope"]),
            *([] if any(_mentions_foreign_account(d.kind) for d in docs) else [
                "the foreign-account answer (income_documents.foreign_accounts): income from it while a resident is "
                "worldwide income, outside the wage-only scope"]),
            *([f"the first day you were present in the United States in {year} (residency_facts.first_day_present."
               f"{year}, from the I-94 travel history): the residency starting date and the op's change_date — the "
               f"visa timeline gives only the earliest it can be"] if first_day_open else []),
        ],
    )


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["return", "statement"]
    form: Literal["1040", "1040-NR"]
    pack: Literal["f1040", "f1040nr"]
    label: str = Field(description="Written on the 'Other' entry line (the 'Other' box checked).")
    sign: bool = Field(description="The return is signed; the statement is NOT (i1040nr p. 13: \"Don't sign\").")
    shows: str
    values: dict[str, int | str | bool] = Field(
        description="fill_form values keyed by this pack's lines (labels, filing status, 12c, money lines). Add the "
                    "name, address and identifying number from the profile (and the spouse's name for MFS).")
    hand_write: list[str] = Field(default_factory=list, description="Written by hand after the fill (no field).")
    independent: dict[str, int] = Field(description="The money lines: verify_form's `independent` for this pack.")


class PeriodIncome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: Literal["nonresident", "resident"]
    start: str
    end: str
    us_source_wages: int
    foreign_source_wages: int
    taxable_wages: int
    excluded_wages: int = Field(description="Foreign-source wages received while a nonresident: not taxable.")
    withholding: int
    itemized_deductions: int
    taxable_income: int


class DualStatusResult(BaseModel):
    """A wage-only dual-status year: the return, the statement, the tax and the payments reconciled."""

    model_config = ConfigDict(extra="forbid")

    year: int
    direction: Direction
    residency_basis: str
    residency_starting_date: str | None
    residency_termination_date: str | None
    filing_status: str
    periods: list[PeriodIncome]
    return_document: Document
    statement_document: Document
    combined: dict[str, int] = Field(description="taxable wages, itemized deductions, taxable income, tax, credits, "
                                                 "total tax (the return's own lines).")
    reconciliation: dict[str, int] = Field(description="total tax vs withholding (both periods) + estimated tax + "
                                                       "Form 1040-C payments -> refund or amount owed.")
    bottom_line: int = Field(description="+refund / -amount owed.")
    restrictions: list[str]
    disallowed_credits: list[str]
    labels: dict[str, str]
    mailing: str
    e_file: bool = Field(default=False, description="Always False: \"Dual-status taxpayers cannot e-file\" for 2025.")
    attachments: list[str]
    reading: str = Field(description="taxfill's reading where the IRS texts give no line-by-line layout.")
    checks: list[str] = Field(description="The engine's own checks, all passed (a failure refuses).")
    manifest_item: dict[str, Any]
    confirm: list[str]
    inputs: dict[str, Any]
    work: str
    citations: list[Citation]


@dataclass(frozen=True)
class DualStatusYear:
    """The figures of a wage-only dual-status year. ``*_values`` are keyed by the lines of the year's form pack."""

    change: date
    nonresident: PeriodIncome
    resident: PeriodIncome
    return_pack: Literal["f1040", "f1040nr"]
    statement_pack: Literal["f1040", "f1040nr"]
    return_values: dict[str, int | str | bool]
    statement_values: dict[str, int | str | bool]
    tax: Any  # calc.TaxResult, on ``taxable`` of both periods
    wages: int
    deduction: int
    taxable: int
    withholding: int
    estimated: int
    form_1040c: int
    payments: int
    refund: int
    owed: int
    checks: list[str]
    confirm: list[str]
    citations: list[Citation]


def _whole(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _refuse(f"{name} must be a whole-dollar integer, got {value!r}.")
    if value < 0:
        raise _refuse(f"{name} must not be negative, got {value!r}.")
    return value


def _date(value: Any, name: str) -> date:
    if not isinstance(value, str):
        raise _refuse(f"{name} must be an ISO date YYYY-MM-DD, got {value!r}.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise _refuse(f"{name} must be an ISO date YYYY-MM-DD, got {value!r}.") from None


def _pack(year: int, form_key: str) -> Any:
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    return load_pack(formpacks_dir() / "federal" / str(year) / form_key / "pack.yaml")


def _check_relations(year: int, form_key: str, values: Mapping[str, Any], label: str, statement: bool = False) -> str:
    from taxfill_core.verify import relations  # noqa: PLC0415

    pack = _pack(year, form_key)
    known = {f.line for f in pack.fields}
    unknown = sorted(set(values) - known)
    if unknown:
        raise _refuse(f"internal: {label} values name lines the {form_key} {year} pack lacks: {unknown}.")
    money = {k: v for k, v in values.items() if isinstance(v, int) and not isinstance(v, bool)}
    failed = [c for c in relations(pack, money) if c.status != "PASS"
              and not (statement and c.relation.split("==")[0].strip() in ("33", "34", "35a", "37"))]
    if failed:
        raise _refuse(f"internal: the {label} fails its own form's arithmetic: "
                      f"{'; '.join(c.relation for c in failed)}.")
    return f"{label} ({form_key}): every printed relation holds ({len(pack.relations)} checked)"


def _evidence(year: int, direction: Direction, basis: Any, change: date, residency: Any, first_year_choice: Any,
              next_year_resident: Any, closer_connection_statement: Any) -> list[str]:
    """The residency facts the change date rests on — never a visa label. Returns confirm notes; refuses gaps."""
    notes: list[str] = []
    if direction == "arrival":
        if basis == "first_year_choice":
            fyc = first_year_choice if isinstance(first_year_choice, Mapping) else None
            if fyc is None or fyc.get("year") != year or fyc.get("elected") is not True:
                raise _refuse("residency_basis 'first_year_choice' needs first_year_choice = the result of calc op "
                              f"first_year_choice for {year} with elected true (the user's decision, passed as "
                              "elect=true). taxfill never makes the choice on its own.")
            from taxfill_core.first_year_choice import first_year_choice as _fyc  # noqa: PLC0415

            replay_inputs = fyc.get("inputs")
            try:
                replay = _fyc(**replay_inputs) if isinstance(replay_inputs, Mapping) else None
            except (TypeError, ValueError) as exc:
                raise _refuse(f"the first_year_choice result does not replay from its own inputs ({exc}): pass the "
                              f"op's result unchanged.") from exc
            if replay is None or replay.elected is not True or \
                    replay.residency_starting_date != fyc.get("residency_starting_date"):
                raise _refuse("first_year_choice is not an elected result of calc op first_year_choice: replayed from "
                              "its `inputs` it does not elect with that residency starting date. Pass the op's result "
                              "unchanged (run it with elect=true on an available result).")
            if fyc.get("residency_starting_date") != change.isoformat():
                raise _refuse(f"change_date {change} is not the First-Year Choice residency starting date "
                              f"{fyc.get('residency_starting_date')}: the choice starts residency on the first day of "
                              f"the qualifying 31-day period (Pub. 519 (2025) p. 10).")
            notes.append("Attach the signed First-Year Choice statement (first_year_choice.statement_draft) and file "
                         f"only after the {year + 1} substantial presence test is met (Pub. 519 (2025) p. 11).")
            return notes
        if basis not in ("substantial_presence_test", "green_card"):
            raise _refuse(f"residency_basis for an arrival must be 'substantial_presence_test', 'green_card' or "
                          f"'first_year_choice', got {basis!r}.")
        res = residency if isinstance(residency, Mapping) else None
        if res is None:
            raise _refuse(f"residency = the residency tool's result for {year} is required: the change date must come "
                          "from the day counts and the visa / green-card timeline, never from a visa label.")
        if res.get("target_year") != year or res.get("return_form") != "dual_status" or res.get("definitive") is not True:
            raise _refuse(f"the residency result does not settle a {year} dual-status year (target_year "
                          f"{res.get('target_year')!r}, return_form {res.get('return_form')!r}, definitive "
                          f"{res.get('definitive')!r}); settle its open_questions first.")
        if res.get("section_6013_election"):
            raise _refuse("the §6013(g)/(h) election makes the year a full resident year: \"the special instructions "
                          "and restrictions for dual-status taxpayers in chapter 6 do not apply\" (Pub. 519).")
        start = res.get("residency_starting_date")
        if start != change.isoformat():
            raise _refuse(f"change_date {change} differs from the residency engine's starting date {start!r}. A later "
                          f"date needs the up-to-10-day closer-connection exclusion and its signed statement (Pub. 519 "
                          f"pp. 9-10), which this op does not work.")
        notes.append(f"The residency starting date {change} comes from the residency engine ({basis}); confirm the "
                     f"first day present from the I-94 travel history.")
        return notes
    if basis != "termination":
        raise _refuse(f"residency_basis for a departure must be 'termination' (a resident under the substantial "
                      f"presence test with an earlier residency termination date), got {basis!r}. A green-card "
                      f"holder's departure (Form 8854, the expatriation rules) is not worked.")
    res = residency if isinstance(residency, Mapping) else None
    if res is None or res.get("target_year") != year or not (res.get("spt") or {}).get("meets_spt"):
        raise _refuse(f"residency = the residency tool's {year} result showing the substantial presence test met is "
                      "required for a departure year.")
    start = res.get("residency_starting_date")
    if start not in (None, f"{year}-01-01"):
        raise _refuse(f"the residency engine starts residency on {start}: with a termination date in {year} too, the "
                      f"year has two changes of status (nonresident - resident - nonresident), which this op does not "
                      f"work. Use a paid preparer.")
    if res.get("is_lawful_permanent_resident"):
        raise _refuse("a green-card holder's departure year (abandonment, Form 8854) is not worked.")
    if next_year_resident is not False:
        raise _refuse("next_year_resident must be false (confirmed): Pub. 519 (2025) p. 12, \"If you are a U.S. "
                      "resident during any part of 2026 and you are a resident during any part of 2025, you will be "
                      "treated as a resident through the end of 2025\" — then the year is not dual-status.")
    if closer_connection_statement is not True:
        raise _refuse("closer_connection_statement must be true: the earlier termination date applies \"only if, "
                      "for the remainder of 2025, your tax home was in a foreign country and you had a closer "
                      "connection to that foreign country\", and \"You must file a statement with the IRS to establish "
                      "your residency termination date\" (Pub. 519 (2025) pp. 12-13).")
    notes.append("Attach the signed residency-termination statement (Pub. 519 (2025) p. 13: name, address, TIN, visa "
                 "number, passport number and country, the tax year, the last day present, the facts of the foreign "
                 "tax home and closer connection).")
    return notes


def dual_status_return(
    year: int,
    direction: str,
    change_date: str,
    residency_basis: str,
    filing_status: str,
    wages: list[Any],
    itemized_deductions: Mapping[str, Any] | None = None,
    estimated_payments: int = 0,
    form_1040c_payments: int = 0,
    residency: Mapping[str, Any] | None = None,
    first_year_choice: Mapping[str, Any] | None = None,
    next_year_resident: bool | None = None,
    closer_connection_statement: bool | None = None,
    other_income: Any = None,
    adjustments: Any = None,
    treaty_exempt_wages: Any = None,
    dependents: int = 0,
    knowledge_dir: Any = None,
) -> DualStatusResult:
    """A wage-only TY2025 dual-status return and statement. See the module docstring for the scope and sources.

    Args:
        direction: 'arrival' (resident on December 31) or 'departure' (nonresident on December 31).
        change_date: arrival — the residency starting date (the first resident day); departure — the residency
            termination date (the last resident day).
        residency_basis: arrival — 'substantial_presence_test' / 'green_card' (with ``residency`` = the residency
            tool's result, return_form 'dual_status', definitive, the same starting date) or 'first_year_choice'
            (with ``first_year_choice`` = calc op first_year_choice's result, elected); departure — 'termination'
            (with ``residency``, next_year_resident false and closer_connection_statement true).
        filing_status: 'single' or 'married_filing_separately'.
        wages: [{label, source?: 'us' (default) | 'foreign', box1, box2?, medicare_wages?, nonresident_period:
            {wages, withholding?}, resident_period: {wages, withholding?}}] — a U.S. W-2's periods add to its boxes
            1 and 2 (split by pay date); a foreign wage item has no boxes and only nonresident-period wages.
        itemized_deductions: {nonresident_period?, resident_period?} — figured under each period's Schedule A.
        estimated_payments / form_1040c_payments: payments (1040-C only on a departure return).
        other_income / adjustments / treaty_exempt_wages / dependents: outside the wage-only scope — REFUSED when given.
    """
    if isinstance(year, bool) or year != YEAR:
        raise _refuse(f"the dual-status workflow is worked for TY2025 only (the 2025 forms carry the 'Other' box "
                      f"and line 12c it fills); got {year!r}.")
    done = work_dual_status(
        year, direction, change_date, residency_basis, filing_status, wages, itemized_deductions=itemized_deductions,
        estimated_payments=estimated_payments, form_1040c_payments=form_1040c_payments, residency=residency,
        first_year_choice=first_year_choice, next_year_resident=next_year_resident,
        closer_connection_statement=closer_connection_statement, other_income=other_income, adjustments=adjustments,
        treaty_exempt_wages=treaty_exempt_wages, dependents=dependents, knowledge_dir=knowledge_dir)
    nr, r, tax = done.nonresident, done.resident, done.tax
    ret_key, stmt_key, stmt_period = done.return_pack, done.statement_pack, nr if direction == "arrival" else r
    checks = [
        *done.checks,
        f"combined taxable wages {done.wages:,} = nonresident-period U.S.-source {nr.taxable_wages:,} + "
        f"resident-period {r.taxable_wages:,}; withholding {done.withholding:,} = {nr.withholding:,} + "
        f"{r.withholding:,}",
        "no standard deduction (12c / 1040-NR line 12 itemized only); HOH and joint refused; EIC, "
        "education and elderly credits not claimed",
    ]

    def independent(values: dict[str, Any]) -> dict[str, int]:
        return {k: v for k, v in values.items() if isinstance(v, int) and not isinstance(v, bool)}

    form_of = {"f1040": "1040", "f1040nr": "1040-NR"}
    other_form = form_of[stmt_key]
    return_doc = Document(role="return", form=form_of[ret_key], pack=ret_key, label=RETURN_LABEL, sign=True,
                          shows=("the year's combined figures: both periods' taxable wages, the allowable itemized "
                                 "deductions, the tax on the total, every W-2's withholding, the refund or amount "
                                 "owed"), values=done.return_values, independent=independent(done.return_values),
                          hand_write=([f"In the space to the right of line 25d write \"Stmt {stmt_period.withholding:,}\" "
                                       f"(the statement's line 25d, already included in this line 25d) — Instructions "
                                       f"for Form 1040-NR (2025), Tax withheld"] if stmt_period.withholding else []))
    stmt_doc = Document(role="statement", form=other_form, pack=stmt_key, label=STATEMENT_LABEL, sign=False,
                        shows=(f"the income for the part of the year you were a {stmt_period.period} "
                               f"({stmt_period.start} to {stmt_period.end}), its itemized deductions and taxable "
                               f"income, and that period's withholding on line 25d (the return totals it); tax, payment-total and "
                               f"refund lines blank"), values=done.statement_values,
                        independent=independent(done.statement_values))
    disallowed = ["earned income credit", "credit for the elderly or disabled", "education credits (AOTC / LLC)"]
    attachments = [f"Form {other_form} marked \"{STATEMENT_LABEL}\" (unsigned)", "Forms W-2 (copy B) for every wage item"]
    if direction == "arrival" and residency_basis == "first_year_choice":
        attachments.append("the signed First-Year Choice statement")
    if direction == "departure":
        attachments.append("the signed residency-termination statement")
    if any(rec.get("exempt") for rec in ((residency or {}).get("exempt_years") or {}).get("records", [])
           if isinstance(rec, Mapping) and rec.get("year") == YEAR):
        attachments.append("Form 8843 for the exempt-individual days (Pub. 519 (2025) ch. 1: \"Attach Form 8843 to "
                           "your 2025 income tax return\")")
    confirm = [
        *done.confirm,
        "Split each W-2 between the periods by pay date from the paystubs; the two periods must add to boxes 1 and 2.",
        "Wages for work done in the United States are U.S.-source; only foreign-source wages received while a "
        "nonresident are left out.",
        "Wages earned as an F/J/M/Q exempt individual in the nonresident period are exempt from social security and "
        "Medicare (Pub. 519 ch. 8); FICA withheld in error is recovered from the employer or with Forms 843 / 8316, "
        "never on this return (calc op employee_fica).",
        "State: a state return follows its own residency rules (Texas has no individual income tax).",
    ]
    bottom = done.refund if done.refund else -done.owed
    labels = {"return": f"Form {form_of[ret_key]}: check 'Other', write \"{RETURN_LABEL}\"",
              "statement": f"Form {other_form}: check 'Other', write \"{STATEMENT_LABEL}\"; do not sign it",
              "source": "Pub. 519 (2025) p. 48 (the 2025 'Other' checkbox); i1040nr p. 13 says \"Dual-Status Return\" "
                        "/ \"Dual-Status Statement\" across the top — the same labels"}
    work = (f"Periods: nonresident {nr.start}..{nr.end}, resident {r.start}..{r.end}. Taxable wages {done.wages:,} "
            f"(nonresident-period U.S.-source {nr.taxable_wages:,}, foreign-source {nr.foreign_source_wages:,} excluded; "
            f"resident-period {r.taxable_wages:,}) - itemized {done.deduction:,} (standard deduction 0) = taxable "
            f"{done.taxable:,}. Tax ({filing_status} rates, {tax.method}): {tax.tax:,}. Payments: withholding "
            f"{done.withholding:,} + estimated {done.estimated:,} + Form 1040-C {done.form_1040c:,} = {done.payments:,}. "
            f"{'Refund' if done.refund else 'Owed'} {done.refund or done.owed:,}.")
    return DualStatusResult(
        year=YEAR, direction=direction, residency_basis=residency_basis,
        residency_starting_date=done.change.isoformat() if direction == "arrival" else None,
        residency_termination_date=done.change.isoformat() if direction == "departure" else None,
        filing_status=filing_status, periods=[nr, r] if direction == "arrival" else [r, nr],
        return_document=return_doc, statement_document=stmt_doc,
        combined={"taxable_wages": done.wages, "itemized_deductions": done.deduction, "standard_deduction": 0,
                  "taxable_income": done.taxable, "tax": tax.tax, "credits": 0, "total_tax": tax.tax},
        reconciliation={"total_tax": tax.tax, "withholding_nonresident_period": nr.withholding,
                        "withholding_resident_period": r.withholding, "withholding_total": done.withholding,
                        "estimated_payments": done.estimated, "form_1040c_payments": done.form_1040c,
                        "total_payments": done.payments, "refund": done.refund, "amount_owed": done.owed},
        bottom_line=bottom, restrictions=RESTRICTIONS, disallowed_credits=disallowed, labels=labels, mailing=MAILING,
        attachments=attachments,
        reading=("taxfill's reading where the 2025 texts give no line-by-line layout: the return carries the "
                 "combined figures the tax is figured on (so its own arithmetic and the form's relations hold, and "
                 "every W-2's withholding is totalled on line 25d, the statement's amount identified to its "
                 "right as the Form 1040-NR instructions say); the statement shows the other period's income, "
                 "deductions, taxable income and withholding with its tax, payment-total and refund lines blank. "
                 "Confirm with a preparer if the IRS asks for another layout."),
        checks=checks,
        manifest_item={"form": form_of[ret_key], "tax_year": YEAR, "bottom_line": bottom, "dual_status": True,
                       "dual_status_prepared_by": OP,
                       "attached_forms": [other_form],
                       # P-045 audit: file_and_pay attaches the signed choice statement and leads with the 2026 wait.
                       **({"first_year_choice": True} if residency_basis == "first_year_choice" else {})},
        confirm=confirm,
        inputs={"year": year, "direction": direction, "change_date": change_date, "residency_basis": residency_basis,
                "filing_status": filing_status, "wages": wages, "itemized_deductions": dict(itemized_deductions or {}),
                "estimated_payments": done.estimated, "form_1040c_payments": done.form_1040c,
                "next_year_resident": next_year_resident, "closer_connection_statement": closer_connection_statement},
        work=work,
        citations=done.citations,
    )


def work_dual_status(
    year: int,
    direction: str,
    change_date: str,
    residency_basis: str,
    filing_status: str,
    wages: list[Any],
    *,
    itemized_deductions: Mapping[str, Any] | None = None,
    estimated_payments: int = 0,
    form_1040c_payments: int = 0,
    residency: Mapping[str, Any] | None = None,
    first_year_choice: Mapping[str, Any] | None = None,
    next_year_resident: bool | None = None,
    closer_connection_statement: bool | None = None,
    other_income: Any = None,
    adjustments: Any = None,
    treaty_exempt_wages: Any = None,
    dependents: int = 0,
    knowledge_dir: Any = None,
) -> DualStatusYear:
    """The working behind :func:`dual_status_return`, for every year whose instructions were read (``_CITATIONS``). Its
    refusals and arguments are those of the op."""
    from taxfill_core.calc import tax_from_taxable_income  # noqa: PLC0415

    if direction not in ("arrival", "departure"):
        raise _refuse(f"direction must be 'arrival' or 'departure', got {direction!r}.")
    for given, what in ((other_income, "other_income"), (adjustments, "adjustments"),
                        (treaty_exempt_wages, "treaty_exempt_wages")):
        if given not in (None, 0, {}, []):
            raise _refuse(f"{what} is outside the wage-only scope: income not effectively connected (the flat 30% "
                          f"tax, Form 1040 Schedule 2 line 17o / Form 1040-NR line 23a), Schedule 1 items, treaty "
                          f"exemptions (Form 1040-NR line 1k, Schedule OI item L) and their period rules are not "
                          f"worked. Prepare the year by hand (Pub. 519 ch. 6) or with a paid preparer.")
    if isinstance(dependents, bool) or not isinstance(dependents, int) or dependents < 0:
        raise _refuse(f"dependents must be a whole number, got {dependents!r}.")
    if dependents:
        raise _refuse("dependents: the child tax credit / credit for other dependents and the dependent care credit "
                      "for a dual-status year (Pub. 519 ch. 6, Credits) are not worked.")
    if filing_status == "married_filing_jointly":
        raise _refuse("a joint return is not a dual-status return: \"You can't file a joint return unless you elect "
                      "to be taxed as a resident alien\" — that election (IRC 6013(g)/(h)) makes the year a full "
                      "resident year on an ordinary Form 1040 (residency tool, section_6013_election).")
    if filing_status == "head_of_household":
        raise _refuse("\"Head of household. You can't use the Head of household Tax Table column\" (Instructions for "
                      "Form 1040-NR (2025) p. 14).")
    if filing_status not in ("single", "married_filing_separately"):
        raise _refuse(f"filing_status must be 'single' or 'married_filing_separately' for a dual-status year here, "
                      f"got {filing_status!r} (qualifying surviving spouse and the single-rate exception for certain "
                      f"married residents of Canada, Mexico or South Korea are not worked).")
    change = _date(change_date, "change_date")
    if change.year != year:
        raise _refuse(f"change_date {change} is not in {year}.")
    jan1, dec31 = date(year, 1, 1), date(year, 12, 31)
    if direction == "arrival":
        if change == jan1:
            raise _refuse("a residency starting date of January 1 is a full resident year, not a dual-status year.")
        nr_span, r_span = (jan1, change - timedelta(days=1)), (change, dec31)
    else:
        if change == dec31:
            raise _refuse("a residency termination date of December 31 is a full resident year (Pub. 519 p. 12).")
        r_span, nr_span = (jan1, change), (change + timedelta(days=1), dec31)
    confirm = _evidence(year, direction, residency_basis, change, residency, first_year_choice, next_year_resident,
                        closer_connection_statement)

    if not isinstance(wages, list) or not wages:
        raise _refuse("wages must list at least one wage item: this op is the wage-only dual-status return.")
    totals = {"nr_us": 0, "nr_foreign": 0, "r_us": 0, "r_foreign": 0, "nr_wh": 0, "r_wh": 0, "medicare": 0}
    checks: list[str] = []
    for i, item in enumerate(wages):
        if not isinstance(item, Mapping):
            raise _refuse(f"wages[{i}] must be an object, got {item!r}.")
        extra = set(item) - {"label", "source", "box1", "box2", "medicare_wages", "nonresident_period",
                             "resident_period"}
        if extra:
            raise _refuse(f"wages[{i}] has keys this op does not read: {sorted(extra)}.")
        label = str(item.get("label") or f"wages[{i}]")
        source = item.get("source", "us")
        parts = {}
        for period in ("nonresident_period", "resident_period"):
            raw = item.get(period) or {}
            if not isinstance(raw, Mapping) or set(raw) - {"wages", "withholding"}:
                raise _refuse(f"wages[{i}].{period} must be {{wages, withholding?}}, got {raw!r}.")
            parts[period] = (_whole(raw.get("wages", 0), f"wages[{i}].{period}.wages"),
                             _whole(raw.get("withholding", 0), f"wages[{i}].{period}.withholding"))
        (nw, nwh), (rw, rwh) = parts["nonresident_period"], parts["resident_period"]
        if source == "foreign":
            if {"box1", "box2", "medicare_wages"} & set(item):
                raise _refuse(f"wages[{i}] ({label}) is foreign-source: it has no Form W-2 boxes.")
            if rw or rwh or nwh:
                raise _refuse(f"wages[{i}] ({label}): foreign-source wages received while a RESIDENT are taxable "
                              f"(Pub. 519 ch. 6) and bring the foreign tax credit / exclusion rules, which this op does "
                              f"not work; foreign withholding is not a U.S. payment.")
            totals["nr_foreign"] += nw
            checks.append(f"{label}: {nw:,} foreign-source wages received while a nonresident — not taxable (Pub. "
                          f"519 ch. 6), not added")
            continue
        if source != "us":
            raise _refuse(f"wages[{i}].source must be 'us' or 'foreign', got {source!r}.")
        box1 = _whole(item.get("box1"), f"wages[{i}].box1")
        box2 = _whole(item.get("box2", 0), f"wages[{i}].box2")
        if nw + rw != box1:
            raise _refuse(f"wages[{i}] ({label}): the periods' wages {nw:,} + {rw:,} = {nw + rw:,} are not its box 1 "
                          f"{box1:,} — split the W-2 by pay date (paystubs) so the two periods add to the W-2.")
        if nwh + rwh != box2:
            raise _refuse(f"wages[{i}] ({label}): the periods' withholding {nwh:,} + {rwh:,} is not its box 2 "
                          f"{box2:,}.")
        totals["nr_us"] += nw
        totals["r_us"] += rw
        totals["nr_wh"] += nwh
        totals["r_wh"] += rwh
        totals["medicare"] += _whole(item.get("medicare_wages", box1), f"wages[{i}].medicare_wages")
        checks.append(f"{label}: box 1 {box1:,} = nonresident {nw:,} + resident {rw:,}; box 2 {box2:,} = {nwh:,} + "
                      f"{rwh:,}")
    if totals["medicare"] > _ADDL_MEDICARE[filing_status]:
        raise _refuse(f"Medicare wages {totals['medicare']:,} exceed {_ADDL_MEDICARE[filing_status]:,}: the "
                      f"Additional Medicare Tax (Form 8959) for a dual-status year is not worked here.")
    itemized = itemized_deductions or {}
    if not isinstance(itemized, Mapping) or set(itemized) - {"nonresident_period", "resident_period"}:
        raise _refuse(f"itemized_deductions must be {{nonresident_period?, resident_period?}}, got {itemized!r}.")
    nr_item = _whole(itemized.get("nonresident_period", 0), "itemized_deductions.nonresident_period")
    r_item = _whole(itemized.get("resident_period", 0), "itemized_deductions.resident_period")
    est = _whole(estimated_payments, "estimated_payments")
    c1040 = _whole(form_1040c_payments, "form_1040c_payments")
    if c1040 and direction == "arrival":
        raise _refuse("form_1040c_payments on an arrival return: Form 1040 puts them in line 33's total with a note "
                      "to the left (i1040nr p. 15), which this op does not place.")

    wages_total = totals["nr_us"] + totals["r_us"]
    deduction = nr_item + r_item
    taxable = max(0, wages_total - deduction)
    tax = tax_from_taxable_income(taxable, filing_status, year, knowledge_dir=knowledge_dir)
    withholding = totals["nr_wh"] + totals["r_wh"]
    payments = withholding + est + c1040
    refund, owed = max(0, payments - tax.tax), max(0, tax.tax - payments)

    def period(kind: str, span: tuple[date, date], us: int, foreign: int, wh: int, item_ded: int) -> PeriodIncome:
        taxable_w = us
        return PeriodIncome(period=kind, start=span[0].isoformat(), end=span[1].isoformat(), us_source_wages=us,
                            foreign_source_wages=foreign, taxable_wages=taxable_w,
                            excluded_wages=foreign if kind == "nonresident" else 0, withholding=wh,
                            itemized_deductions=item_ded, taxable_income=max(0, taxable_w - item_ded))

    nr = period("nonresident", nr_span, totals["nr_us"], totals["nr_foreign"], totals["nr_wh"], nr_item)
    r = period("resident", r_span, totals["r_us"], 0, totals["r_wh"], r_item)

    ret_key, stmt_key = ("f1040", "f1040nr") if direction == "arrival" else ("f1040nr", "f1040")
    stmt_period = nr if direction == "arrival" else r

    def filled(form: str, values: dict[str, Any]) -> dict[str, Any]:
        """By the numbers of the year's form, without a line it does not have and without zeros."""
        return {number: v for name, v in values.items() if (number := printed(form, name, year)) is not None
                and not (isinstance(v, int) and not isinstance(v, bool) and v == 0)}

    ret_values: dict[str, Any] = {"special_processing.other": True, "special_processing.other_text": RETURN_LABEL,
                                  _STATUS_KEY[ret_key][filing_status]: True,
                                  "1a": wages_total, "1z": wages_total, "9": wages_total, "11a": wages_total,
                                  "11b": wages_total, "14": deduction, "15": taxable, "16": tax.tax, "18": tax.tax,
                                  "22": tax.tax, "total_tax": tax.tax, "tax_with_land_sale": tax.tax,
                                  "25a": withholding, "25d": withholding, "26": est,
                                  "33": payments, "34": refund, "35a": refund, "37": owed}
    if ret_key == "f1040":
        ret_values.update({"12c": True, "12e": deduction})
    else:
        ret_values.update({"deduction": deduction, "29": c1040, "credits": c1040, "credits_paid": c1040})
    stmt_values: dict[str, Any] = {"special_processing.other": True, "special_processing.other_text": STATEMENT_LABEL,
                                   _STATUS_KEY[stmt_key][filing_status]: True,
                                   "1a": stmt_period.taxable_wages, "1z": stmt_period.taxable_wages,
                                   "9": stmt_period.taxable_wages, "11a": stmt_period.taxable_wages,
                                   "11b": stmt_period.taxable_wages, "14": stmt_period.itemized_deductions,
                                   "15": stmt_period.taxable_income, "25a": stmt_period.withholding,
                                   "25d": stmt_period.withholding}
    if stmt_key == "f1040":
        stmt_values.update({"12c": True, "12e": stmt_period.itemized_deductions})
    else:
        stmt_values["deduction"] = stmt_period.itemized_deductions
    ret_values, stmt_values = filled(ret_key, ret_values), filled(stmt_key, stmt_values)
    checks.append(_check_relations(year, ret_key, ret_values, "the return"))
    checks.append(_check_relations(year, stmt_key, stmt_values, "the statement", statement=True)
                  + " (its payment total is the return's: verify_filing skips it on a \"Dual Status Stmt\")")
    return DualStatusYear(
        change=change, nonresident=nr, resident=r, return_pack=ret_key, statement_pack=stmt_key, return_values=ret_values,
        statement_values=stmt_values, tax=tax, wages=wages_total, deduction=deduction, taxable=taxable,
        withholding=withholding, estimated=est, form_1040c=c1040, payments=payments, refund=refund, owed=owed,
        checks=checks, confirm=confirm,
        citations=[*_CITATIONS[year], tax.citation, *([_DEPARTURE_CITATION] if direction == "departure" else [])])
