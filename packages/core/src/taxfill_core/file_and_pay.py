"""The last mile — dev plan section 9 (file & pay, first-class).

``file_and_pay(manifest)`` turns the final set of returns into a personalized,
human-readable checklist: how to pay, what to sign, how to assemble, where to
mail, what to keep, and the deadlines (due dates incl. the abroad automatic
2-month extension and Form 4868, plus the refund statute of limitations — the
later of 3 years from filing or 2 years from payment). Every jurisdiction/
payment fact comes from the cited knowledge pack (mailing addresses, payment
options, deadlines) — never invented.

A state item (``jurisdiction='states/<xx>'``) gets its checklist from that state's
knowledge pack, with a confirm-at-the-DOR note on its logistics figures; a state
with no knowledge pack for the year gets a note to confirm where and how to file
(or, with no income tax, that there is no return to file), rather than a guess.

Special federal items with their own paths: a standalone Form 8843 (information
return, fixed Austin address), a return filed WITH Form W-7 (the Austin ITIN
Operation), and — Phase G item G6 — a Form 843 FICA withheld-in-error claim
(form '843' with attached_forms ['8316']): a separate mailing to the Ogden
service center per the current Pub 519 ch. 8, never attached to the 1040-NR.

Form 4868 and Form 1040-ES are no returns: each has its own checklist and its own
where-to-file table (``mailing_tables``, read from the form of each year). A form
name on no list (``form_names``) gets no address and a sentence that says so,
never the answer of Form 1040 or of a state's resident return.

Amended returns (Phase K JK27) have their own model, because nothing about the
original return's mailing carries over: a Form 1040-X follows the CURRENT Form
1040-X instructions (a continuous-use form) for its address, payment, attachments
and timing, whatever year it amends; a state amended return follows the state
pack's ``amended_return`` block, and a state pack without one gets a pointer to
the DOR instead of the original return's address and due date.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from taxfill_core.first_year_choice import NO_REVOKE as _FYC_NO_REVOKE
from taxfill_core.first_year_choice import WAIT_FOR_SPT as _FYC_WAIT_FOR_SPT
from taxfill_core.form_names import DASHES as _DASHES
from taxfill_core.form_names import STATE_RETURNS, OtherReturn, federal_form, named_years, state_form
from taxfill_core.knowledge import (
    Citation,
    MailingAddresses,
    StateMailingGroup,
    load_knowledge,
    load_state_knowledge,
    state_planning_note,
)
from taxfill_core.mailing_tables import (
    ES_FORMS,
    ES_NR_FORMS,
    F4868_FORMS,
    GUAM_ES,
    VIRGIN_ISLANDS_ES,
    place,
)

__all__ = ["FilingManifestItem", "ReturnInstructions", "FilingInstructions", "file_and_pay"]

# USPS two-letter codes -> full names (50 states + DC). The where-to-file tables
# in the knowledge packs key on full names, but the rest of the product (profile,
# state_scope) standardizes on two-letter codes — accept both.
_STATE_NAMES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def _expand_state(state: str) -> str:
    """Map a USPS two-letter code to the full name the where-to-file table uses;
    anything else passes through unchanged (full names already match)."""
    return _STATE_NAMES.get(state.strip().upper(), state)


def _is_nr_form(form: str) -> bool:
    """True for a Form 1040-NR item ('1040-NR', 'Form 1040-NR', '1040NR', or the pack key 'f1040nr')."""
    return federal_form(form) == "1040-NR"


def _is_w7(name: str) -> bool:
    """True for Form W-7 in any spelling ('W-7', 'W7', or the pack key 'fw7')."""
    return federal_form(name) == "W-7"


def _filing_includes_w7(item: "FilingManifestItem") -> bool:
    """Form W-7 anywhere in the package: attached to the return, or as the item itself."""
    return _is_w7(item.form) or any(_is_w7(f) for f in item.attached_forms)


def _is_standalone_8843(item: "FilingManifestItem") -> bool:
    """A Form 8843 filed by ITSELF (information only — no return, no tax bottom line)."""
    return federal_form(item.form) == "8843" and not item.bottom_line


def _is_8938(name: str) -> bool:
    """True for a Form 8938 attachment, however the caller spelled it."""
    return "8938" in re.sub(r"[^0-9A-Za-z]", "", name)


def _is_843(form: str) -> bool:
    """True for Form 843 in any spelling ('843', 'f843', 'Form 843')."""
    return federal_form(form) == "843"


def _is_8316(name: str) -> bool:
    """True for Form 8316 in any spelling ('8316', 'f8316', 'Form 8316')."""
    return name.upper().replace(" ", "").replace("-", "") in ("8316", "F8316", "FORM8316")


# Words a caller may put before the form number: "Form 1040-X", "IRS 1040-X", "Federal Form 1040-X", "U.S. 1040-X".
_NAME_PREFIXES = frozenset({"form", "irs", "federal", "us", "state"})
_STATE_CODES = frozenset(code.lower() for code in _STATE_NAMES)


def _form_number(name: str) -> str:
    """The form-number part of a form name: the text before the first comma, without the leading words above or a
    leading two-letter state code ('Form 1040-X, Amended ...' -> '1040-X'; 'IA 1040X' -> '1040X')."""
    head = name.translate(_DASHES).split(",", 1)[0]
    tokens = [t.strip(".;:()") for t in head.split()]
    while tokens and re.sub(r"[^a-z]", "", tokens[0].lower()) in _NAME_PREFIXES:
        tokens = tokens[1:]
    if len(tokens) > 1 and tokens[0].lower() in _STATE_CODES:
        tokens = tokens[1:]
    return " ".join(tokens)


def _form_token(name: str) -> str:
    """The first token of the form number: 'Form 1040-NR, U.S. ...' -> '1040-NR'."""
    number = _form_number(name)
    return number.split()[0] if number else ""


def _norm_form(name: str) -> str:
    """'Form 1040-X' / 'f1040x' / '1040 X' / 'IRS 1040-X' -> '1040x': the form number, lower-case letters and digits,
    a leading pack-key 'f' dropped."""
    f = re.sub(r"[^0-9a-z]", "", _form_number(name).lower())
    if f.startswith("f") and f[1:2].isdigit():
        return f[1:]
    return f


def _is_1040x(name: str) -> bool:
    """True for Form 1040-X in any spelling ('1040-X', '1040X', 'f1040x', 'Form 1040-X', 'IRS 1040 X')."""
    return federal_form(name) == "1040-X"


def _is_individual_return(name: str) -> bool:
    """True for the return a Form 1040-X corrects: Form 1040, 1040-SR, 1040-NR or 1040-NR-EZ, in any spelling."""
    return federal_form(name) in ("1040", "1040-SR", "1040-NR")


# An amended form number: digits (or a letter word and a hyphen) right before an X, then at most a revision suffix:
# '1040-X', '1040 X', '500X', 'IT-201-X', 'M1X', 'MI-1040X-12', 'PIT-X', Nebraska's '1040XN', 'RI-1040X-R'. A letter between the digits and the X does
# not count ('511-TX' is Oklahoma's credit for tax paid to another state). The whole number part is read, never the
# descriptive words after a comma: "Form M1, Individual Income Tax" ends in an x too, and the first cut of this rule
# (2026-10-16) read every Minnesota return as amended until the JK21 golden caught it; the final JK27 review then
# found names the first-token rule missed ('MI-1040X-12', 'IA 1040X', 'DR 0104X', '1040 X').
_AMENDED_NUMBER = re.compile(r"(?i)(?:^|[\s-])(?:[a-z]*-?\d+\s?-?x|[a-z]{2,}-x)(?:-\d{1,2}|n|-r|-nr)?$")


def _is_amended(item: "FilingManifestItem") -> bool:
    """An amended return: the manifest says so, or (when it is silent) the form number ends in X ('1040-X', '500X').

    Pass ``amended: true`` for every amended item: a state amended on its original form with a box, or a name this
    rule does not read, is otherwise checked as an original return.
    """
    if item.amended is not None:
        return item.amended
    if item.jurisdiction == "federal" and _is_1040x(item.form):
        return True  # '1040-X (2024)': the words after the number do not hide it
    return bool(_AMENDED_NUMBER.search(_form_number(item.form)))


def _pack_address_entry(pack, key: str) -> tuple[str | None, Citation | None]:
    """Read a fixed-address extra entry ({address, citation}) from the pack's
    mailing_addresses block. These entries (ITIN Operation, standalone 8843) are
    open extras on the schema, so they arrive as raw dicts — validate the citation
    here and degrade to None rather than crash on a malformed pack."""
    if pack is None or pack.mailing_addresses is None:
        return None, None
    entry = getattr(pack.mailing_addresses, key, None)
    if not isinstance(entry, dict) or not entry.get("address"):
        return None, None
    citation = None
    raw = entry.get("citation")
    if isinstance(raw, dict):
        try:
            citation = Citation(**raw)
        except ValidationError:
            citation = None
    return str(entry["address"]), citation


def _deadline_citation(d, is_nr: bool) -> Citation:
    """Deadlines citation for the item's form family: the pack's primary citation
    (the year's Form 1040 instructions) for a plain 1040; the 1040-NR instructions
    (``citation_1040nr``, an open extra on the deadlines block) for 1040-NR items.
    Falls back to the primary citation when a pack has no NR-specific one."""
    if is_nr:
        raw = getattr(d, "citation_1040nr", None)
        if isinstance(raw, dict):
            try:
                return Citation(**raw)
            except ValidationError:
                pass
    return d.citation


def _unpublished_address_note(item: "FilingManifestItem", form: str, enclosing_check: bool) -> str:
    """JT2b: a planning year whose FINAL instructions have not printed this address yet — say so, never guess.

    2026-12-21 review: the year's DRAFT instructions may be posted (the 2026 i1040gi and i1040nr drafts are), so the
    note names the final; no address is ever taken from a draft (the 2026 Form 1040-V draft's addresses changed
    before the final)."""
    kind = "with-payment" if enclosing_check else "no-payment (refund / no check enclosed)"
    return (
        f"The {kind} {form} mailing address for {item.tax_year} is not published yet — it prints in the final "
        f"{item.tax_year} {form} instructions, which are not posted (a draft may be, but no address is taken from a "
        f"draft: a draft's addresses can change before the final). It is never carried from another year (the 2025 "
        f"table moved every domestic box), so read it off the final instructions before mailing."
    )


def _dual_status_row(ma: MailingAddresses) -> StateMailingGroup | None:
    """The year's where-to-file row for a dual-status alien (its label names one), or None (2026-12-21 review)."""
    for group in ma.f1040_groups:
        if any("dual-status" in label.casefold() for label in group.states):
            return group
    return None


def _dual_status_row_note(item: "FilingManifestItem", ma: MailingAddresses, row: StateMailingGroup, address: str,
                          enclosing_check: bool) -> str:
    """Where a dual-status return's address came from: the row's printed words when the pack holds them (the 2026
    pack quotes the final Form 1040-V), else the pack's label for the row."""
    printed = getattr(row, "printed", None)
    words = (f'prints "{" ".join(str(printed).split())}"' if printed
             else f'has a row for a dual-status alien (this pack\'s label: "{row.states[0]}")')
    kind = "with-payment" if enclosing_check else "no-payment"
    return (
        f"A dual-status return mails to the dual-status row of the {item.tax_year} where-to-file table, not the row "
        f"for your state: the table this pack cites ({ma.citation.url}) {words}, whose {kind} address is {address}."
    )


def _form_aware_memo(memo: str, item: "FilingManifestItem") -> str:
    """The pack's check memo quotes the plain-1040 wording (e.g. 'Write "2023 Form
    1040" (or "2023 Form 1040-SR")'). A 1040-NR filer must write "<year> Form
    1040-NR" on the payment (Form 1040-V instructions) — substitute the actual
    form; if a pack's phrasing is unrecognized, append an explicit correction
    rather than silently keeping the wrong form name."""
    if not _is_nr_form(item.form):
        return memo
    y = item.tax_year
    target = f'"{y} Form 1040-NR"'
    for pattern in (
        f'"{y} Form 1040" (or "{y} Form 1040-SR")',
        f'"{y} Form 1040" or "{y} Form 1040-SR"',
        f'"{y} Form 1040"',
    ):
        if pattern in memo:
            return memo.replace(pattern, target)
    return memo + f" You are filing Form 1040-NR — write {target} on the payment, not \"Form 1040\"."


# The §6013(g)/(h) election last mile. The page is the IRS's own "how to make the
# choice" instruction set (verified live before pinning); it is cited inline in the
# checklist string too, since text-only guidance must remain followable on its own.
_SECTION_6013_URL = "https://www.irs.gov/individuals/international-taxpayers/nonresident-spouse"
_SECTION_6013_CITATION = Citation(
    source="IRS — Nonresident spouse (how to make the §6013(g)/(h) election, 'Attach a statement')",
    url=_SECTION_6013_URL,
)

_PUB_519_CITATION = Citation(
    source=(
        "IRS Publication 519, ch. 1, 'Amended return' — the §6013(g)/(h) choice made on a joint amended return "
        "(Form 1040-X): attach Form 1040 or 1040-SR, enter 'Amended' across the top, amend any later returns; "
        "file within 3 years of the original or 2 years of payment (read 2026-10-16)"
    ),
    url="https://www.irs.gov/publications/p519",
)

# The FICA-withheld-in-error claim last mile (G6, Forms 843 + 8316). The address
# was VERIFIED LIVE against the current Pub 519 (2025 edition, HTTP 200, text
# extracted) before pinning: chapter 8, "Refund of Taxes Withheld in Error",
# prints an unconditional "Send Form 843 (with attachments) to:" followed by the
# Ogden service center — the older where-you-filed-the-return rule is GONE from
# the current edition, so the address is a fixed value, not a conditional one.
# Refund claims follow the CURRENT procedures regardless of the tax period
# claimed; the checklist still tells the filer to re-confirm in Pub 519 ch. 8
# because the IRS revises the publication annually.
_FICA_CLAIM_ADDRESS = "Department of the Treasury, Internal Revenue Service Center, Ogden, UT 84201-0038"
_FICA_CLAIM_CITATION = Citation(
    source=(
        "IRS Publication 519 (2025), ch. 8, 'Refund of Taxes Withheld in Error' — send Form 843 with "
        "attachments to the Ogden service center; attachment list (W-2 copy, visa, I-94, I-20/DS-2019, "
        "employer statement or Form 8316) from the same section (verified live before pinning)"
    ),
    url="https://www.irs.gov/pub/irs-pdf/p519.pdf",
)

# The dual-status last mile (G5). The page is the IRS's own dual-status filing
# instruction set — the "Dual-Status Return"/"Dual-Status Statement" annotations,
# the no-standard-deduction rule, and the sign-the-return rule (verified live,
# HTTP 200, before pinning); cited inline in the checklist strings too.
_DUAL_STATUS_URL = "https://www.irs.gov/individuals/international-taxpayers/taxation-of-dual-status-individuals"
# JR1 (P-043): a dual-status return taxfill did not prepare (residency.DUAL_STATUS_UNSUPPORTED) gets a checklist that
# is a hand-off, never a sign that the figures behind it were computed. P-045 audit (2026-12-21): the one dual-status
# return taxfill prepares is calc op dual_status_return's (TY2025, wage-only; its manifest_item sets
# dual_status_prepared_by), and every banner says so — the bounded truth, not a blanket "taxfill does not prepare". Pub 519 (2025) p. 48, read 2026-12-19
# (irs.gov/pub/irs-pdf/p519.pdf): "Check the “Other” checkbox on top of the return and write “Dual Status Return”
# on the entry line." / "be sure to check the “Other” checkbox on top of that return and write “Dual Status Stmt”
# on the entry line." / "Note: For 2025, the “Other” checkbox was added on Forms 1040, 1040-SR, and 1040-NR." /
# "Caution: Dual-status taxpayers cannot e-file their U.S. income tax return for tax year 2025." The 2025
# Instructions for Form 1040-NR (What and Where To File for a Dual-Status Year) still say "Enter “Dual-Status
# Return” across the top", so both markings are named for 2025.
_DUAL_STATUS_UNSUPPORTED_BANNER = (
    "UNSUPPORTED — this dual-status return was not prepared by taxfill: the only dual-status return taxfill prepares "
    "is calc op dual_status_return's (TY2025, wage-only: U.S.-source W-2 wages split by period, single or married "
    "filing separately, itemized deductions only, no credits — its manifest_item sets dual_status_prepared_by). For "
    "this one taxfill computed no split-year figures and assembled neither the return nor its statement (Pub 519 "
    "(2025) ch. 6: \"different rules apply for the part of the year you are a resident of the United States and the "
    "part of the year you are a nonresident.\"). This checklist is the HAND-OFF for a return prepared by a paid "
    "preparer or by hand from Pub 519 ch. 6 — it is not a sign the figures were checked. Pub 519 (2025) p. 48: "
    "\"Dual-status taxpayers cannot e-file their U.S. income tax return for tax year 2025.\""
)
# P-045 audit: amending a dual-status return is outside every op (form_1040x and amend_1040nr refuse it).
_DUAL_STATUS_AMENDED_BANNER = (
    "UNSUPPORTED — taxfill does not prepare the amendment of a dual-status return: calc ops form_1040x and "
    "amend_1040nr refuse it (it corrects the return AND its statement, Pub 519 (2025) ch. 6). This checklist is the "
    "HAND-OFF for an amendment prepared by a paid preparer or by hand — it is not a sign the figures were checked."
)
_DUAL_STATUS_PREPARED_NOTE = (
    "PREPARED by calc op dual_status_return inside its TY2025 wage-only scope (U.S.-source W-2 wages split by period, "
    "itemized deductions only, no credits): its return_document and statement_document were filled and verified. "
    "Anything outside that scope is not on this return. Pub 519 (2025) p. 48: \"Dual-status taxpayers cannot e-file "
    "their U.S. income tax return for tax year 2025.\" Paper only, to the dual-status address below (Instructions "
    "for Form 1040-NR (2025) p. 13, What and Where To File for a Dual-Status Year)."
)
# Instructions for Form 1040-NR (2025) p. 13, What and Where To File for a Dual-Status Year (re-read 2026-12-21 on
# i1040nr--2025.pdf): BOTH the arrival return (Form 1040) and the departure return (Form 1040-NR) mail to "Department
# of the Treasury, Internal Revenue Service, Austin, TX 73301-0215, USA" without a payment and to "Internal Revenue
# Service, P.O. Box 1303, Charlotte, NC 28201-1303, USA" with one — the knowledge pack's Form 1040-NR pair for 2025.
_DUAL_STATUS_WHERE = (
    "A dual-status return mails to the dual-status address, not the Form 1040 table for your state: Instructions "
    "for Form 1040-NR (2025) p. 13, \"If you aren’t enclosing a payment, mail your return and statement to: "
    "Department of the Treasury, Internal Revenue Service, Austin, TX 73301-0215, USA\"; \"If enclosing a payment, "
    "mail your return to: Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303, USA\"."
)
_I1040NR_2025_P13 = Citation(
    source="Instructions for Form 1040-NR (2025), What and Where To File for a Dual-Status Year (p. 13)",
    url="https://www.irs.gov/pub/irs-prior/i1040nr--2025.pdf",
)
# Pub 519 (2025) pp. 10-11, First-Year Choice (re-read 2026-12-21): the statement and the wait for the 2026 test.
_FYC_STATEMENT_STEP = (
    "ATTACH THE SIGNED FIRST-YEAR CHOICE STATEMENT (calc op first_year_choice's statement_draft, completed with your "
    "name and address): Pub. 519 (2025) p. 11, \"You must attach a statement to Form 1040 or 1040-SR to make the "
    "first-year choice for 2025.\" " + _FYC_NO_REVOKE
)
_FYC_WAIT = "First-Year Choice timing — " + _FYC_WAIT_FOR_SPT
_PUB_519_2025_P48 = Citation(
    source=(
        "IRS Pub 519 (2025), U.S. Tax Guide for Aliens, p. 48 — dual-status returns: check the “Other” checkbox and "
        "write “Dual Status Return” / “Dual Status Stmt” on the entry line; no e-file for tax year 2025"
    ),
    url="https://www.irs.gov/pub/irs-pdf/p519.pdf",
)
# Form 8843 filed late: the consequence is the IRS's Substantial Presence Test page (read 2026-12-19; page last
# reviewed 14-Mar-2026), not the Form 8843 instructions, whose "Penalty for Not Filing" names only the professional
# athlete and the medical-condition days.
_SPT_PAGE_URL = "https://www.irs.gov/individuals/international-taxpayers/substantial-presence-test"
_FORM_8843_LATE = (
    "IRS, Substantial Presence Test: \"If you do not timely file Form 8843, you cannot exclude the days you were "
    "present in the U.S. as an exempt individual or because of a medical condition that arose while you were in the "
    "U.S. This does not apply if you can show, by clear and convincing evidence that you took reasonable actions to "
    "become aware of the filing requirements and significant steps to comply with those requirements.\""
)


def _dual_status_marking(form: str, tax_year: int) -> str:
    """How the dual-status RETURN is marked: Pub 519 (2025) p. 48's 'Other' checkbox for 2025 on, with the
    'across the top' wording the instructions (and earlier years) use."""
    if tax_year >= 2025:
        return (
            f'Check the "Other" checkbox on top of the Form {form} and write "Dual Status Return" on its entry line '
            f'(Pub 519 (2025) p. 48 — the "Other" checkbox is new for {tax_year}); the 2025 Form 1040-NR instructions '
            f'still say to enter "Dual-Status Return" across the top'
        )
    return f'Write "Dual-Status Return" across the top of the Form {form}'


def _dual_status_statement_marking(tax_year: int) -> str:
    if tax_year >= 2025:
        return (
            'check its "Other" checkbox and write "Dual Status Stmt" on the entry line (Pub 519 (2025) p. 48; the '
            'instructions\' wording: "Dual-Status Statement" across the top)'
        )
    return 'with "Dual-Status Statement" written across its top'

_DUAL_STATUS_CITATION = Citation(
    source=(
        "IRS — Taxation of dual-status individuals (write 'Dual-Status Return' across the top, attach "
        "the statement marked 'Dual-Status Statement', no standard deduction)"
    ),
    url=_DUAL_STATUS_URL,
)


# The paper-refund-check phase-out (TY26-15). Read live 2026-09-25 at
# https://www.irs.gov/ModernPayments (it resolves to the newsroom page "Modernizing
# payments to and from America's bank account"): "In accordance with Executive Order
# 14247 ... This policy shift includes phase out of paper tax refund checks beginning
# Sept. 30, 2025, to the extent permitted by law." The FAQ that page links, FS-2026-02
# (Jan. 2026), Topic A: Q1 — "the IRS generally stopped issuing paper refund checks for
# individual taxpayers after Sept. 30, 2025" — keys the phase-out on when a refund is
# ISSUED, not on the tax year, so a back-filed earlier year gets the note too; Q5 says
# what happens instead (a CP53E notice, a slower refund, a paper check after six weeks
# with no response). A checklist that promises a paper check is wrong words for every
# return it is written for today.
_MODERN_PAYMENTS_URL = "https://www.irs.gov/ModernPayments"
_MODERN_PAYMENTS_CITATION = Citation(
    source=(
        "IRS — Modernizing payments to and from America's bank account (irs.gov/ModernPayments): under "
        "Executive Order 14247, the \"phase out of paper tax refund checks beginning Sept. 30, 2025, to "
        "the extent permitted by law\" (read 2026-09-25)"
    ),
    url=_MODERN_PAYMENTS_URL,
)
_FS_2026_02_URL = "https://www.irs.gov/pub/taxpros/fs-2026-02.pdf"
_FS_2026_02_CITATION = Citation(
    source=(
        "IRS FS-2026-02 (Jan. 2026), Questions and answers about Executive Order 14247, Topic A Q1 and Q5: "
        "paper refund checks generally stopped after Sept. 30, 2025; a refund filed without banking "
        "information gets a CP53E notice and \"could take longer to process\" (read 2026-09-25)"
    ),
    url=_FS_2026_02_URL,
)


_W7_PACKAGE_NOTE = (
    "Form W-7 is filed with this return, so mail the WHOLE package — return, Form W-7, and the "
    "applicant's original (or certified) identity documents — to the IRS ITIN Operation in Austin. "
    "Returns with a W-7 attached go there regardless of your state and whether a payment is enclosed "
    "(Form W-7 instructions); do NOT use the normal where-to-file address."
)
_W7_NO_ADDRESS_NOTE = (
    "This filing includes Form W-7: mail it to the IRS ITIN Operation in Austin, NOT the normal "
    "where-to-file address — the ITIN Operation address is not in this year's knowledge pack, so "
    "confirm it in the Form W-7 instructions (https://www.irs.gov/instructions/iw7) before mailing."
)


def _w7_sign_line(attached: str) -> str:
    """Form W-7 is the exception among attachments: its own 'Sign Here' block MUST be signed by the ITIN applicant
    even when the W-7 rides attached to the return (an unsigned W-7 is rejected by the ITIN unit, which holds up the
    whole return)."""
    return (
        f"Form {attached} IS signed separately even though it is attached: the ITIN applicant must sign "
        f"and date the W-7's own 'Sign Here' block in ink (and include a daytime phone number) — an "
        f"unsigned W-7 is rejected by the ITIN unit and holds up the whole return."
    )


def _w7_mailing(item: "FilingManifestItem", pack, citations: list[Citation], notes: list[str]) -> str | None:
    """A return filed WITH a Form W-7 overrides the whole where-to-file table: the package (return + W-7 + the
    applicant's identity documents) goes to the Austin ITIN Operation, regardless of the filer's state and of payment
    (Form W-7 instructions). Shared by the Form 1040 and the Form 1040-X checklists."""
    itin_address, itin_citation = _pack_address_entry(pack, "itin_w7_with_return")
    if itin_address:
        if itin_citation:
            citations.append(itin_citation)
        notes.append(_W7_PACKAGE_NOTE)
        return itin_address
    notes.append(_W7_NO_ADDRESS_NOTE)
    return None


_SECTION_6013_STATEMENT_STEP = (
    "ATTACH THE §6013(g)/(h) ELECTION STATEMENT — required on the first joint return under the "
    "election: a statement, SIGNED BY BOTH SPOUSES, declaring that on the last day of the tax year "
    "one spouse was a nonresident alien and the other a U.S. citizen or resident, and that both "
    "choose to be treated as U.S. residents for the entire tax year, with each spouse's full name, "
    f"address, and SSN/ITIN ({_SECTION_6013_URL}). A joint return with a nonresident-alien spouse "
    "is NOT a valid joint return without this statement. That is the IRC 6013(g) declaration; for "
    "the IRC 6013(h) choice (both spouses U.S. citizens or residents on the last day of the year, one "
    "a nonresident alien on the first — a dual-status year) the statement instead declares \"that you "
    "both qualify to make the choice and that you choose to be treated as U.S. residents for the "
    "entire tax year\", and the Filing Status entry names the dual-status spouse(s) (Pub 519 ch. 1, "
    "Choosing Resident Alien Status). In a LATER year of an IRC 6013(g) election still in effect no new "
    "statement is attached: \"check the box and enter their name if you and your nonresident spouse made "
    "the choice to be treated as residents in a prior year and the choice remains in effect\" (Pub 519 "
    "ch. 1)."
)
_SECTION_6013_SIGN_LINE = (
    "The §6013(g)/(h) election statement is signed by BOTH spouses too — sign it in ink along with "
    "the return itself."
)


def _paper_refund_note(item: "FilingManifestItem") -> str:
    """The refund-without-direct-deposit note: no paper-check promise, and what happens instead (TY26-15)."""
    return (
        f"No direct deposit is requested for this {_money(item.bottom_line)} refund. The IRS announces "
        f"(irs.gov/ModernPayments, under Executive Order 14247) the \"phase out of paper tax refund checks "
        f"beginning Sept. 30, 2025, to the extent permitted by law\", and its FAQ says the IRS \"generally "
        f"stopped issuing paper refund checks for individual taxpayers after Sept. 30, 2025\" (FS-2026-02, "
        f"Topic A Q1) — that turns on when the refund is issued, so it covers this {item.tax_year} return "
        f"whatever its tax year. What happens instead (FS-2026-02, Q5): \"If taxpayers do not provide this "
        f"information and no exception applies, their refunds could take longer to process\"; the filer "
        f"gets \"a CP53E notice in the mail requesting a response within 30 days, either to provide banking "
        f"information or to explain why such information cannot be provided\", and \"If there is no "
        f"response to the notice and there are no other issues with the tax return, the refund will be "
        f"released as a paper check after six weeks.\" To avoid that delay, before mailing enter the routing "
        f"and account numbers in the return's refund (direct deposit) section — a bank or credit-union "
        f"account, or a mobile app or prepaid debit card that has a routing and account number — and set "
        f"direct_deposit true in the file_and_pay manifest. ModernPayments: \"Taxpayers who file returns "
        f"with valid bank account information will continue to receive direct deposits as the fastest and "
        f"most secure refund method.\" With no account: \"Taxpayers without access to digital payment "
        f"options may be eligible for Treasury-sponsored alternatives that ensure reliable electronic "
        f"delivery. Additional details on these alternatives will be provided as implementation "
        f"progresses.\" (same page).{_international_refund_note(item)} Sources: {_MODERN_PAYMENTS_URL}; "
        f"{_FS_2026_02_URL}"
    )


def _international_refund_note(item: "FilingManifestItem") -> str:
    """A Form 1040-NR filer may have no U.S. account: FS-2026-02 Topic D Q1 is the answer for them."""
    if not _is_nr_form(item.form):
        return ""
    return (
        " For a filer abroad without a U.S. bank account, FS-2026-02 Topic D Q1: \"International taxpayers "
        "should continue to use existing options to file returns, make payments and receive refunds. The IRS "
        "is developing secure alternatives, such as partnerships with international payment providers, to "
        "ensure timely access to refunds abroad.\""
    )


def _dedupe_citations(citations: list[Citation]) -> list[Citation]:
    seen, uniq = set(), []
    for c in citations:
        key = (c.source, c.url)
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq


class FilingManifestItem(BaseModel):
    """One finished return in the filing."""

    model_config = ConfigDict(extra="forbid")

    form: str = Field(description="Form name, e.g. '1040', '1040-NR'.")
    tax_year: int
    jurisdiction: str = Field(default="federal", description="'federal' or 'states/<xx>'.")
    bottom_line: int = Field(description="Signed: positive = refund, negative = amount owed, 0 = balanced.")
    taxpayer: str | None = Field(
        default=None,
        description=(
            "Whose return this is, for the HOUSEHOLD roll-up (H2/N-2): an unmarried household is "
            "two separate taxpayers — label each person's returns (e.g. 'me', 'Partner P') and "
            "filing_summary adds per-person subtotals + the household net. None = single-taxpayer "
            "filing, no roll-up."
        ),
    )
    paid_online: bool = Field(default=False, description="True if an owed balance was already paid electronically.")
    state: str | None = Field(default=None, description="Taxpayer's state — two-letter USPS code ('CA') or full name ('California'); resolves the 1040 where-to-file address.")
    filing_jointly: bool = Field(default=False, description="MFJ — both spouses must sign.")
    direct_deposit: bool = Field(default=False, description="Refund requested by direct deposit.")
    attached_forms: list[str] = Field(default_factory=list, description="Forms attached to this return (e.g. ['8843', 'W-7']; ['8316'] on a Form 843 FICA claim). Most attachments are not separately signed; Form W-7 IS — the applicant signs its own Sign Here block — and so is Form 8316 (its own page-1 signature area).")
    attached_statements: list[str] = Field(
        default_factory=list,
        description=(
            "Explanatory statements the instructions require with this return (JR2c), e.g. 'recharacterization "
            "statement' (calc op ira_recharacterization's `statement`), 'returned contribution statement', "
            "'line 4b statement' (taxfill_core.statements). The checklist names each one to attach; none is signed "
            "separately."
        ),
    )
    section_6013_election: bool = Field(
        default=False,
        description=(
            "True when this joint return carries a §6013(g)/(h) election (a nonresident-alien spouse treated "
            "as a U.S. resident): the FIRST joint return under the election must have the election statement "
            "— signed by BOTH spouses, with each spouse's name, address, and SSN/ITIN — attached."
        ),
    )
    amended: bool | None = Field(
        default=None,
        description=(
            "True for an AMENDED return: Form 1040-X, a state's amended form, or a state form filed with its "
            "amended-return box checked. Left unset, a form name ending in X ('1040-X', '500X', 'IT-201-X') counts "
            "as amended; set it for a state whose amended return is the original form with a box (and false for "
            "the rare original form whose name ends in X). The checklist then follows the amended-return rules "
            "(its own address, payment, attachments and timing), never the original return's address or due "
            "date. A federal amended item gets the Form 1040-X checklist; list the corrected return that goes "
            "behind it ('1040', '1040-SR' or '1040-NR') in attached_forms."
        ),
    )
    applied_to_estimated_tax: int = Field(
        default=0,
        ge=0,
        description=(
            "Form 1040-X line 23 (JX1): the part of the overpayment applied to next year's estimated tax, as calc "
            "op form_1040x's manifest_item gives it. bottom_line stays line 22 (the refund) or minus line 20 (owed); "
            "no interest is paid on the amount applied and the election can't be changed."
        ),
    )
    dual_status: bool = Field(
        default=False,
        description=(
            "True when this is a DUAL-STATUS return (a split residency year): the assembly checklist then "
            "leads with writing 'Dual-Status Return' across the top of the return, attaching the other-status "
            "return (1040-NR for a 1040 return, 1040 for a 1040-NR return) marked 'Dual-Status Statement', "
            "the no-standard-deduction reminder, and the sign-the-RETURN-not-the-statement rule. "
            "MUTUALLY EXCLUSIVE with section_6013_election (the election makes the couple full-year "
            "residents — an ordinary joint 1040; a dual-status return cannot be joint)."
        ),
    )

    @model_validator(mode="after")
    def _a_federal_1040x_is_amended(self) -> "FilingManifestItem":
        # JX1 (R8): amended=False on a Form 1040-X routed it to the ORIGINAL return's checklist (its address, its due
        # date and late-filing penalties). A Form 1040-X is an amended return by definition.
        federal_x = self.jurisdiction == "federal" and _is_1040x(self.form)
        if federal_x and self.amended is False:
            raise ValueError(
                f"form '{self.form}' is Form 1040-X, the amended return itself, but amended is false — a 1040-X "
                f"follows the amended-return rules (its own address, payment and timing), never the original "
                f"return's: drop amended (or set it true) and list the corrected return in attached_forms"
            )
        if self.applied_to_estimated_tax and not (self.jurisdiction == "federal" and _is_amended(self)):
            raise ValueError(
                f"applied_to_estimated_tax is Form 1040-X line 23; form '{self.form}' is not a federal amended "
                f"return — for an original return the overpayment applied to next year is outside bottom_line "
                f"(leave it out)"
            )
        if self.applied_to_estimated_tax and self.bottom_line < 0:
            raise ValueError(
                f"applied_to_estimated_tax {self.applied_to_estimated_tax} with bottom_line {self.bottom_line} (owed): "
                f"Form 1040-X line 23 is part of an overpayment (line 21), and a 1040-X that owes has none — pass "
                f"calc op form_1040x's manifest_item as it is"
            )
        return self

    dual_status_prepared_by: Literal["dual_status_return"] | None = Field(
        default=None,
        description=(
            "'dual_status_return' when calc op dual_status_return figured this TY2025 dual-status return (its "
            "wage-only scope; its manifest_item sets it): the checklist then states that scope instead of the "
            "UNSUPPORTED hand-off banner. Only with dual_status true, tax_year 2025 and an original return."
        ),
    )

    @model_validator(mode="after")
    def _prepared_dual_status_is_scoped(self) -> "FilingManifestItem":
        if self.dual_status_prepared_by is not None and not (
                self.dual_status and self.tax_year == 2025 and not self.amended and not _is_1040x(self.form)):
            raise ValueError(
                "dual_status_prepared_by is set only on an original TY2025 dual-status return that calc op "
                "dual_status_return figured (dual_status true, tax_year 2025, not amended)"
            )
        return self

    first_year_choice: bool = Field(
        default=False,
        description=(
            "P-045 audit: true when this TY2025 dual-status Form 1040 rests on an ELECTED First-Year Choice (calc op "
            "dual_status_return's manifest_item sets it for residency_basis 'first_year_choice'): the checklist then "
            "attaches the signed choice statement and leads its deadlines with Pub 519's wait for the 2026 "
            "substantial presence test. Never set by taxfill without the user's elect=true."
        ),
    )
    original_form: Literal["1040", "1040-SR", "1040-NR"] | None = Field(
        default=None,
        description=(
            "P-045 audit: for a federal Form 1040-X, the form of the return it amends (calc op amend_1040nr sets it). "
            "An original Form 1040-NR makes the checklist follow the paper procedure for \"Form 1040-NR, or to file "
            "the correct return\" even when the corrected return is a Form 1040 (a switch)."
        ),
    )

    @model_validator(mode="after")
    def _p045_flags_are_scoped(self) -> "FilingManifestItem":
        if self.first_year_choice and not (
                self.dual_status and self.tax_year == 2025 and not _is_amended(self) and not _is_1040x(self.form)
                and _is_individual_return(self.form) and not _is_nr_form(self.form)):
            raise ValueError(
                "first_year_choice is set only on an original TY2025 dual-status Form 1040 (an arrival year: the "
                "choice makes the taxpayer a resident on December 31) — dual_status true, tax_year 2025, not amended"
            )
        if self.original_form is not None and not (self.jurisdiction == "federal" and _is_amended(self)):
            raise ValueError(
                "original_form names the return a federal Form 1040-X amends; this item is not a federal amended return"
            )
        return self

    @model_validator(mode="after")
    def _dual_status_and_6013_are_alternatives(self) -> "FilingManifestItem":
        if self.dual_status and self.section_6013_election:
            raise ValueError(
                "dual_status and section_6013_election cannot both be set on one return: the "
                "§6013(g)/(h) election treats BOTH spouses as U.S. residents for the ENTIRE year, "
                "so the return is an ordinary full-year joint Form 1040 (drop dual_status and keep "
                "the election), while a true dual-status year cannot be a joint return at all "
                "(Pub 519 ch. 6 restrictions) — pick the one that matches the recorded position"
            )
        return self


class ReturnInstructions(BaseModel):
    """The checklist for one return."""

    model_config = ConfigDict(extra="forbid")

    form: str
    jurisdiction: str
    tax_year: int
    bottom_line: str
    payment: list[str] = Field(default_factory=list)
    mailing_address: str | None = None
    sign: list[str] = Field(default_factory=list)
    assemble: list[str] = Field(default_factory=list)
    mail: list[str] = Field(default_factory=list)
    records: list[str] = Field(default_factory=list)
    deadlines: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class FilingInstructions(BaseModel):
    """The whole filing's last-mile checklist."""

    model_config = ConfigDict(extra="forbid")

    returns: list[ReturnInstructions] = Field(default_factory=list)
    overall_notes: list[str] = Field(default_factory=list)


def _plus_years(iso: str, years: int) -> str:
    d = date.fromisoformat(iso)
    try:
        return d.replace(year=d.year + years).isoformat()
    except ValueError:  # Feb 29 -> Feb 28
        return d.replace(year=d.year + years, day=28).isoformat()


def _money(amount: int) -> str:
    return f"${abs(amount):,}"


def _federal_return(item: FilingManifestItem, knowledge_dir, today: date | None = None) -> ReturnInstructions:
    known = federal_form(item.form)
    if known is None:
        return _unknown_federal_form(item)
    if known == "4868":
        return _form_4868_checklist(item, knowledge_dir)
    if known in ("1040-ES", "1040-ES (NR)"):
        return _form_1040es_checklist(item, known, today or date.today())
    # Degrade gracefully for years whose knowledge pack isn't shipped (e.g. a
    # back-filed year older than the oldest shipped pack): the generic sign/assemble/
    # mail/records steps still apply; only address/payment/deadlines need the pack.
    try:
        pack = load_knowledge("federal", item.tax_year, knowledge_dir)
    except FileNotFoundError:
        pack = None
    citations: list[Citation] = []
    notes: list[str] = []
    if pack is None:
        notes.append(
            f"No federal knowledge pack for {item.tax_year} yet — the exact mailing address, payment wording, and "
            f"deadlines below could not be auto-resolved; confirm them on irs.gov (prior-year instructions at "
            f"https://www.irs.gov/pub/irs-prior/) before mailing."
        )
    if any(_is_8938(a) for a in item.attached_forms):
        # THE ENVELOPE TRAP. A filer who has just attached Form 8938 believes the
        # foreign-account job is finished, and it may not be: the FBAR is a
        # different filing, to a different agency, on a different threshold, and
        # it does NOT travel in this envelope. "The Form 8938 filing requirement
        # does not replace or otherwise affect a taxpayer's obligation to file
        # FinCEN Form 114 ... Unlike Form 8938, the FBAR (FinCEN Form 114) is not
        # filed with the IRS" (IRS, Comparison of Form 8938 and FBAR
        # requirements), and irs.gov's FBAR page: "You don't file the FBAR with
        # your federal tax return."
        notes.append(
            f"Form 8938 is attached to this return — but the FBAR is NOT, and CANNOT BE, in this "
            f"envelope. FinCEN Form 114 is a SEPARATE filing to FinCEN (not the IRS), e-file ONLY "
            f"through the BSA E-Filing System at https://bsaefiling.fincen.treas.gov/main.html; a "
            f"printed Form 114 is not accepted. Filing Form 8938 does not satisfy it: the FBAR is "
            f"required once the AGGREGATE maximum value of ALL foreign financial accounts exceeds "
            f"$10,000 at ANY TIME in the CALENDAR year — a much lower bar than Form 8938's, and one "
            f"that filing status does not move — and it reaches accounts you only have SIGNATURE "
            f"AUTHORITY over, which Form 8938 generally does not. It is due April "
            f"15, {item.tax_year + 1} with an AUTOMATIC extension to October 15, {item.tax_year + 1} "
            f"that needs no request (P.L. 114-41 sec. 2006(b)(11)). Check the duty with calc op "
            f"foreign_asset_reporting and gather the values with hand_fill_worksheet('fincen114', "
            f"{item.tax_year}, 'federal'). Non-willful FBAR penalties run to $10,000 per report "
            f"(inflation-adjusted to $16,536 for penalties assessed on or after 2025-01-17; 31 CFR "
            f"1010.821), so do not mail this return believing the foreign-account job is done."
        )
    if known == "8843":
        # With a bottom line it got the Form 1040 address until 2026-12-23: the form goes to Austin all the same.
        if item.bottom_line:
            notes.append(f"The manifest gives Form 8843 a bottom line of {item.bottom_line}, but the form carries no tax "
                         f"and no refund: check whether a return (Form 1040-NR) was meant.")
        return _standalone_8843_return(item, pack, notes)
    if _is_843(item.form):
        return _form_843_return(item, pack, notes)
    if _is_amended(item) and (_is_1040x(item.form) or _is_individual_return(item.form)):
        return _form_1040x_return(item, pack, notes, today or date.today())
    is_nr = _is_nr_form(item.form)
    owes = item.bottom_line < 0
    refund = item.bottom_line > 0
    enclosing_check = owes and not item.paid_online

    # Bottom line (plain language). A refund with no direct deposit never promises a
    # paper check: the IRS is phasing them out (irs.gov/ModernPayments; TY26-15).
    if refund:
        if item.direct_deposit:
            bottom = f"Refund of {_money(item.bottom_line)} by direct deposit."
        else:
            bottom = (
                f"Refund of {_money(item.bottom_line)} — no direct deposit requested, and the IRS is phasing out "
                f"paper refund checks: expect a CP53E notice asking for an account, and a slower refund (see "
                f"the note)."
            )
            notes.append(_paper_refund_note(item))
            citations.extend((_MODERN_PAYMENTS_CITATION, _FS_2026_02_CITATION))
    elif owes:
        bottom = f"You owe {_money(item.bottom_line)}." + (" Already paid online." if item.paid_online else "")
    else:
        bottom = "Balanced — no refund and nothing owed."

    # Payment.
    payment: list[str] = []
    if owes and item.paid_online:
        payment.append("Balance already paid electronically — keep the confirmation number; do NOT enclose a check.")
    elif owes and pack is not None and pack.payment_options is not None:
        po = pack.payment_options
        citations.append(po.citation)
        free = [p.name for p in po.electronic if not p.fee]
        paid = [p.name for p in po.electronic if p.fee]
        if free:
            payment.append(f"Fastest/free: pay online via {', '.join(free)} (no processing fee).")
        if paid:
            payment.append(f"Card/digital wallet ({', '.join(paid)}) works but the processor charges a fee.")
        payment.append(
            f"By check or money order: make it payable to \"{po.check.payee}\". {_form_aware_memo(po.check.memo, item)}"
        )
        payment.append("Verify before sending: the tax year, the amount, and your SSN on the payment.")
    elif refund and item.direct_deposit:
        payment.append("Refund by direct deposit — double-check the routing and account numbers before filing; a wrong digit misroutes the refund.")
    elif owes and pack is not None and pack.payment_options is None:
        # Pack loaded but the payment-options block is absent (a partial pack):
        # don't silently emit empty payment guidance — point to irs.gov.
        notes.append(
            f"The federal payment options (check payee wording and online-payment details) for {item.tax_year} are not "
            f"in the knowledge pack — confirm them on irs.gov (prior-year instructions at "
            f"https://www.irs.gov/pub/irs-prior/) before paying."
        )

    # Mailing address (resolved from knowledge). A return filed WITH a Form W-7
    # overrides the whole table: the package (return + W-7 + the applicant's
    # identity documents) goes to the Austin ITIN Operation, regardless of the
    # filer's state and regardless of payment (Form W-7 instructions).
    mailing_address = None
    if _filing_includes_w7(item):
        mailing_address = _w7_mailing(item, pack, citations, notes)
    elif pack is not None and pack.mailing_addresses is not None:
        ma = pack.mailing_addresses
        citations.append(ma.citation)
        dual_2025 = item.dual_status and item.tax_year == 2025
        # 2026-12-21 review: any other dual-status year whose where-to-file table has a dual-status row (the final
        # 2026 Form 1040-V: "... or are a dual-status alien ..." -> P.O. Box 1303, Charlotte) takes the address from
        # that row, never the filer's state row; a row address not printed yet (the 2026 no-payment one) stays None.
        dual_row = _dual_status_row(ma) if item.dual_status and not dual_2025 else None
        if is_nr or dual_2025:
            # P-045 audit: a TY2025 dual-status return — arrival (Form 1040) or departure (Form 1040-NR) — mails to the
            # dual-status address, which i1040nr (2025) p. 13 prints and the pack's Form 1040-NR pair holds.
            mailing_address = ma.f1040nr.with_payment if enclosing_check else ma.f1040nr.no_payment
            row_address = None if dual_row is None else dual_row.with_payment if enclosing_check \
                else dual_row.no_payment
            if mailing_address is None and row_address is not None:
                mailing_address = row_address
                notes.append(_dual_status_row_note(item, ma, dual_row, row_address, enclosing_check))
            elif mailing_address is None:
                notes.append(_unpublished_address_note(item, "Form 1040-NR", enclosing_check))
            if dual_2025:
                notes.append(_DUAL_STATUS_WHERE)
                citations.append(_I1040NR_2025_P13)
        elif dual_row is not None:
            mailing_address = dual_row.with_payment if enclosing_check else dual_row.no_payment
            if mailing_address is None:
                notes.append(_unpublished_address_note(item, "Form 1040", enclosing_check))
            else:
                notes.append(_dual_status_row_note(item, ma, dual_row, mailing_address, enclosing_check))
        elif item.state:
            try:
                pair = ma.f1040_for_state(_expand_state(item.state))
                mailing_address = pair.with_payment if enclosing_check else pair.no_payment
                if mailing_address is None:
                    notes.append(_unpublished_address_note(item, "Form 1040", enclosing_check))
            except KeyError:
                notes.append(
                    f"State {item.state!r} not found in the where-to-file table — pass the two-letter USPS code "
                    f"(e.g. 'CA') or the full state name (e.g. 'California'); for a foreign address, U.S. "
                    f"territory, or APO/FPO use the foreign/territory row, or confirm the address on irs.gov."
                )
        else:
            notes.append("No state given — the 1040 mailing address depends on your state; provide it to resolve the exact address.")
        if item.dual_status and not dual_2025:
            # A planning year's Form 1040-NR instructions are not final yet (2026: only the draft is posted).
            when = (f"its final {item.tax_year} edition is not posted yet; when it is, confirm the address there before "
                    f"mailing" if pack.provisional is not None else "confirm it there before mailing")
            notes.append(
                f"A dual-status return has its own address in the Instructions for Form 1040-NR ({item.tax_year}), "
                f"What and Where To File for a Dual-Status Year — {when} (taxfill reads the 2025 edition only)."
            )
    elif pack is not None and pack.mailing_addresses is None:
        # Pack loaded but the where-to-file block is absent (a partial pack):
        # don't silently return mailing_address=None with no explanation.
        notes.append(
            f"The where-to-file mailing address for {item.tax_year} is not in the knowledge pack — confirm it on "
            f"irs.gov (prior-year instructions at https://www.irs.gov/pub/irs-prior/) before mailing."
        )

    # Sign.
    sign = ["Print the form pages and sign and date the return in ink."]
    if item.filing_jointly:
        sign.append("This is a joint return — BOTH spouses must sign and date it; a missing signature voids the filing.")
    for attached in item.attached_forms:
        if _is_w7(attached):
            # Form W-7 is the exception among attachments: its own 'Sign Here'
            # block MUST be signed by the ITIN applicant even when the W-7 rides
            # attached to the return (an unsigned W-7 is rejected by the ITIN
            # unit, which holds up the whole return).
            sign.append(_w7_sign_line(attached))
        else:
            sign.append(f"Form {attached} is attached to this return — do NOT sign it separately.")
    for statement in item.attached_statements:
        sign.append(f"The {statement} is attached to this return — do NOT sign it separately.")

    # Assemble.
    attach_docs = (
        "Attach a copy of every Form W-2, 1042-S, and any 1099s that show federal withholding to the front — "
        "the 1040-NR requires the 1042-S copies attached (they also substantiate any treaty claim)."
        if is_nr
        else "Attach your W-2 and any 1099s that show federal withholding to the front."
    )
    assemble = [
        "Print only the form pages (not the instruction pages), single-sided.",
        attach_docs,
        "Order attachments by their 'Attachment Sequence No.' (top-right of each schedule).",
        "Do NOT staple; use a single paper clip if needed.",
    ]
    if enclosing_check:
        assemble.append("Put Form 1040-V and the check on top — do not attach the payment to the return.")
    for statement in item.attached_statements:
        assemble.append(
            f"ATTACH THE {statement.upper()} after the forms — the instructions require the explanation with the "
            f"return (for a recharacterization: \"attach a statement to your return explaining the "
            f"recharacterization\", Instructions for Form 8606).")

    # §6013(g)/(h) election statement — the compliance item that makes the joint
    # election valid at all: a joint return with a nonresident-alien spouse mailed
    # WITHOUT the signed statement is not a valid joint return, so it leads the
    # assembly checklist rather than hiding among the generic steps.
    if item.section_6013_election:
        assemble.insert(0, _SECTION_6013_STATEMENT_STEP)
        sign.append(
            _SECTION_6013_SIGN_LINE
        )
        citations.append(_SECTION_6013_CITATION)

    # Dual-status year (G5): the split-year annotations LEAD the assembly checklist —
    # a dual-status package without them is processed as an ordinary return, which is
    # exactly the error the annotations exist to prevent. The statement is the
    # OTHER-status return: 1040-NR statement on a 1040 return (arrival year), 1040
    # statement on a 1040-NR return (departure year).
    if item.dual_status:
        statement_form = "Form 1040" if is_nr else "Form 1040-NR"
        statement_part = "resident" if is_nr else "nonresident"
        assemble[0:0] = [
            f"{_dual_status_marking(item.form, item.tax_year)} — it marks the split "
            f"residency year for IRS processing ({_DUAL_STATUS_URL}).",
            f"Attach {statement_form} as the DUAL-STATUS STATEMENT for the {statement_part} part of the "
            f"year: {_dual_status_statement_marking(item.tax_year)}.",
            "Reminder: NO standard deduction on a dual-status return — deductions must be itemized; "
            "double-check the deduction line before printing (Pub 519 ch. 6).",
        ]
        if item.first_year_choice:
            assemble.insert(2, _FYC_STATEMENT_STEP)
        # JR1 (P-043): the UNSUPPORTED banner leads the return's notes — a hand-off, never a hard refusal — unless
        # calc op dual_status_return (P-045, DS1) figured it inside its wage-only TY2025 scope.
        notes.insert(0, _DUAL_STATUS_PREPARED_NOTE if item.dual_status_prepared_by else _DUAL_STATUS_UNSUPPORTED_BANNER)
        citations.append(_PUB_519_2025_P48)
        sign.append(
            f'Sign the Form {item.form} (the dual-status RETURN) only — the attached {statement_form} '
            f'marked "Dual-Status Statement" is NOT signed separately; your signature on the return '
            f"covers the whole filing."
        )
        citations.append(_DUAL_STATUS_CITATION)

    # Mail.
    mail = [
        "Use one envelope per return (don't combine multiple years).",
        "Send by USPS Certified Mail with Return Receipt (PS Form 3800) and ask for a postmark — that receipt is your proof of timely filing; the IRS won't otherwise confirm receipt.",
    ]
    if mailing_address and mailing_address.strip().lower().find("p.o. box") != -1:
        mail.append("This is a P.O. Box address — it must go by USPS (private couriers like FedEx/UPS can't deliver to a PO box).")

    # Records.
    records = [
        "Photograph every signed page before mailing.",
        "Keep the certified-mail receipt and tracking number, plus any payment confirmation.",
        "Keep a copy of the return and your RECONCILIATION.md (your audit trail) for at least 3 years.",
    ]

    # Deadlines + refund statute of limitations.
    deadlines: list[str] = []
    if pack is not None and pack.deadlines is not None:
        d = pack.deadlines
        citations.append(_deadline_citation(d, is_nr))
        deadlines.append(f"Original due date for tax year {item.tax_year}: {d.filing_due_date}.")
        # A 1040-NR filer with no US-withholding wages is due the 15th day of the
        # 6th month (data-driven; the manifest may not flag "no US wages", so
        # frame it conditionally). Guarded by getattr — older packs may omit it.
        if is_nr:
            nonwage_due = getattr(d, "nonwage_1040nr_due_date", None)
            if nonwage_due:
                deadlines.append(
                    f"If you are a 1040-NR filer with no US-withholding wages, the return is due the 15th day of the "
                    f"6th month instead — for {item.tax_year} that is {nonwage_due}."
                )
        # Taxpayers abroad on the regular due date get an automatic 2-month
        # extension to file (interest still accrues from the April due date).
        abroad_date = getattr(d, "abroad_automatic_extension_date", None)
        if abroad_date:
            deadlines.append(
                f"If you are a taxpayer living/working abroad on the regular due date, you get an automatic 2-month "
                f"extension to file — to {abroad_date}; interest still accrues from the {d.filing_due_date} due date."
            )
        # Form 4868 extends the time to FILE, not the time to PAY.
        deadlines.append(
            "Need more time to file? Form 4868 (Application for Automatic Extension of Time To File) extends the time "
            "to FILE, NOT the time to PAY — pay any estimated balance by the original due date to avoid interest."
        )
        sol = d.refund_statute_of_limitations
        if refund:
            # TY2025 audit (docs/dev/TY2025_AUDIT.md F1): anchor the window the same way the Form 1040-X path does —
            # an early or on-time original "is considered filed on the due date (generally April 15)" (Form 1040-X
            # instructions, When To File). A weekend/holiday-shifted due date (TY2021/TY2022: April 18) does not move
            # the anchor: TY2022 ends on 2026-04-15, not 2026-04-18.
            expiry = _refund_window_expiry(item.tax_year, d.filing_due_date, sol.years_from_filing)
            years_from_payment = getattr(sol, "years_from_payment", None)
            later_of = (
                f"the later of {sol.years_from_filing} years from filing or {years_from_payment} years from payment"
                if years_from_payment is not None
                else f"{sol.years_from_filing} years from filing"
            )
            postponed = _was_postponed(item.tax_year, d.filing_due_date)
            line = f"Refund statute of limitations ({sol.authority}): claim within {later_of}. " + (
                f"The {expiry} expiry shown is {sol.years_from_filing} years after the postponed due date "
                f"{d.filing_due_date}: a claim by then still reaches the tax withheld (Notice 2023-21). A return filed by "
                f"April 15, {item.tax_year + 1} counts from April 15 all the same (IRC 6513(a)), so its own window ended on "
                f"{_refund_window_expiry(item.tax_year, None, sol.years_from_filing)}." if postponed else
                f"The {expiry} expiry shown assumes on-time filing — a return filed early or on time is treated as filed on April 15 (IRC 6513(a): the "
                f"last day prescribed, which a weekend or holiday shift of the due date does not move), and an expiry on a "
                f"weekend or legal holiday moves to the next business day (IRC 7503). File before then or the refund is "
                f"forfeited."
            )
            june = _june_window_expiry(item.tax_year, d, sol.years_from_filing) if _is_nr_form(item.form) else None
            if june:
                line += (f" With no wages subject to U.S. withholding the return is due on June 15 instead, and the window "
                         f"runs to {june}.")
            note = getattr(sol, "note", None)
            if note:
                line += f" Note: {note}"
            deadlines.append(line)
        elif owes:
            # Scope the penalty warning to a balance owed (it is over-broad on a
            # balanced/on-time return). No invented dollar amounts.
            deadlines.append(
                "Filed late or paying late? Late-filing and late-payment penalties plus interest accrue from the due "
                "date; the IRS will bill these separately — expect that letter, it is not a scam."
            )
    elif pack is not None and pack.deadlines is None:
        # Pack loaded but the deadlines block is absent (a partial pack): don't
        # silently return an empty deadlines list with no due date or SOL window.
        notes.append(
            f"The filing due date, abroad extension, and refund statute-of-limitations window for {item.tax_year} are "
            f"not in the knowledge pack — confirm them on irs.gov (prior-year instructions at "
            f"https://www.irs.gov/pub/irs-prior/) before filing."
        )
    if item.first_year_choice:
        # P-045 audit: the choice's own timing leads — the due date below does not let the return go out earlier.
        deadlines.insert(0, _FYC_WAIT)

    return ReturnInstructions(
        form=item.form, jurisdiction="federal", tax_year=item.tax_year, bottom_line=bottom,
        payment=payment, mailing_address=mailing_address, sign=sign, assemble=assemble, mail=mail,
        records=records, deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
    )


# ── Forms that are no returns: Form 4868, Form 1040-ES, and names on no list ──
# Until 2026-12-23 each of these got the Form 1040 checklist: for a Form 4868 from Texas with $500 the Form 1040 box
# (P.O. Box 1214, Charlotte) instead of the form's own (P.O. Box 1302), "Attach your W-2" and "sign and date the return",
# though the form has no signature line and asks for no W-2.
_USPS_CERTIFIED = (
    "Send by USPS Certified Mail with Return Receipt (PS Form 3800) and ask for a postmark — that receipt is your proof "
    "of timely mailing; the IRS won't otherwise confirm receipt.")
_USPS_PO_BOX = ("This is a P.O. Box address — it must go by USPS (private couriers like FedEx/UPS can't deliver to a PO "
                "box).")


def _unknown_federal_form(item: FilingManifestItem) -> ReturnInstructions:
    """A federal form name on no list of ``form_names``: no address, signature line, attachment or payment memo."""
    return ReturnInstructions(
        form=item.form, jurisdiction="federal", tax_year=item.tax_year,
        bottom_line=f"No checklist: '{item.form}' is not a form this checklist knows.",
        notes=[
            f"This checklist covers returns only (Forms 1040, 1040-SR, 1040-NR and 1040-X), and beside them Forms 843, 8843, "
            f"W-7, 4868 and 1040-ES, so it gives no mailing address, signature, attachment or payment line for '{item.form}': "
            f"read them in that form's own instructions (https://www.irs.gov/forms-instructions), never from the "
            f"Form 1040 address. If this is one of the forms named here, pass its number alone, for example '1040-X'."
        ],
    )


def _year_conflict(item: FilingManifestItem) -> str | None:
    """'1040-ES (2026)' with tax_year 2025: the tables differ by year, so the item must say which one it means."""
    years = set(named_years(item.form))
    if not years or years == {item.tax_year}:
        return None
    return (f"The form name '{item.form}' and tax_year {item.tax_year} name different years, and the addresses and dates "
            f"differ from year to year: no address is given. Pass the year printed on the form as tax_year.")


def _return_year_conflict(item: FilingManifestItem) -> str | None:
    """The same for a return ('Form 1040 2024' with tax_year 2025), federal or of a state. Forms 1040-X, 843 and W-7 are printed for
    several years, so a year in their name is the form's edition; Forms 4868 and 1040-ES have their own checklist."""
    if item.jurisdiction == "federal" and federal_form(item.form) in (
            None, "1040-X", "843", "W-7", "4868", "1040-ES", "1040-ES (NR)"):
        return None
    return _year_conflict(item)


def _edition_note(item: FilingManifestItem) -> list[str]:
    """'1040-X (2024)' with tax_year 2022: the form carries a revision date, and the person enters the year of the return on it
    ("This return is for calendar year (enter year)", Form 1040-X (Rev. December 2025), p. 1)."""
    if item.jurisdiction != "federal" or not _is_1040x(item.form) or _year_conflict(item) is None:
        return []
    return [f"Form 1040-X is not printed for one year, so the year in '{item.form}' is read as the edition of the form. Everything "
            f"here is for an amended {item.tax_year} return. If you amend the return of another year, pass that year as tax_year."]


def _two_years_checklist(item: FilingManifestItem, conflict: str) -> ReturnInstructions:
    return ReturnInstructions(
        form=item.form, jurisdiction=item.jurisdiction, tax_year=item.tax_year,
        bottom_line=f"No checklist: '{item.form}' and tax_year {item.tax_year} are two years.", notes=[conflict])


def _state_row(states: dict, state: str):
    """The table's (state name, entry) for a state code or name, or None."""
    wanted = " ".join(_expand_state(state).split()).casefold()
    return next(((name, entry) for name, entry in states.items() if name.casefold() == wanted), None)


# The conditions of the foreign row, as Form 4868 (2023-2026, p. 4) and Form 1040-ES print them with small differences.
_FOREIGN_ROW_WORDS = (
    "a foreign country, American Samoa, or Puerto Rico; income excluded under Internal Revenue Code section 933; an APO "
    "or FPO address; Form 2555 or 4563; a dual-status alien; a nonpermanent resident of Guam or the U.S. Virgin Islands")


def _in_foreign_row(item: FilingManifestItem) -> bool:
    """The filer is in the foreign row whatever the state: a dual-status alien, or Form 2555 or 4563."""
    return item.dual_status or any(_norm_form(a) in ("2555", "4563") for a in item.attached_forms)


def _form_4868_checklist(item: FilingManifestItem, knowledge_dir) -> ReturnInstructions:
    """Form 4868, application for the automatic extension: its own table, dates and payment lines, by the form's year.

    Every quotation was read on 2026-12-23 in the 2023, 2024, 2025 and 2026 forms (irs-prior), on the page named. The
    return being extended can stand in ``attached_forms`` or in the name ('4868 (1040-NR)', '4868 (1040-SS)'): the table
    has a row for Forms 1040-NR and 1040-SS.
    """
    y = item.tax_year
    url = f"https://www.irs.gov/pub/irs-prior/f4868--{y}.pdf"
    amount = -item.bottom_line if item.bottom_line < 0 else 0
    enclosing_check = bool(amount) and not item.paid_online
    if amount:
        bottom = f"Form 4868 for {y}: a payment of {_money(amount)} toward the {y} tax." + (
            " Already paid online." if item.paid_online else "")
    else:
        bottom = f"Form 4868 for {y}: no payment with it."
    bottom += " It extends the time to file, not the time to pay."
    form = F4868_FORMS.get(y)
    notes: list[str] = []
    citations: list[Citation] = []
    conflict = _year_conflict(item)

    behind = [_norm_form(a) for a in item.attached_forms]
    bare_name = re.sub(r"[^0-9a-z]", "", item.form.translate(_DASHES).lower())
    extends_nr = "1040nr" in bare_name or any(_is_nr_form(a) for a in item.attached_forms)
    extends_ss = "1040ss" in bare_name or "1040ss" in behind

    # Address.
    mailing_address = None
    if conflict:
        notes.append(conflict)
        form = None
    elif form is None:
        notes.append(
            f"taxfill has not read the {y} Form 4868, so no address is given: the form prints its own table, \"Where To "
            f"File a Paper Form 4868\" (page 4 in 2023 to 2026; {url}). The Form 1040 address is another one, and the "
            f"table of another year may be too."
        )
    else:
        citations.append(Citation(
            source=(f"Form 4868 ({y}): Pay Electronically and General Instructions (p. 1); When To File, Total Time "
                    f"Allowed and Filing Your Tax Return (p. 2); How To Make a Payment (p. 3); Where To File a Paper Form "
                    f"4868 (p. 4) (read 2026-12-23)"),
            url=url,
        ))
        pair, row = None, ""
        where = place(item.state) if item.state else ""
        if _in_foreign_row(item) or (where == "foreign" and not (extends_nr or extends_ss)):
            pair, row = form.foreign, f"its row for {_FOREIGN_ROW_WORDS}"
        elif extends_nr or extends_ss:
            # Before the place: the row says "All other", and nearly every Form 1040-SS comes from a place the foreign
            # row names too (Puerto Rico). In 2023 the two rows print different addresses.
            pair, row = form.nr, "its row \"All other Form 1040-NR and 1040-SS filers\", whatever your state or country"
        elif item.state and where == "state":
            found = _state_row(form.states, item.state)
            if found:
                pair, row = found[1], f"its row for {found[0]}"
        if pair is not None:
            mailing_address = pair.with_payment if enclosing_check else pair.no_payment
            other = (f"If you enclose no payment, the address is {pair.no_payment}." if enclosing_check else
                     f"If you enclose a check or money order, the address is {pair.with_payment}.")
            notes.append(f"Address: Form 4868 ({y}) p. 4, {row}. {other} It is never the Form 1040 address.")
            if pair is form.nr and extends_nr:
                notes.append(
                    f"A foreign estate or trust that files Form 1040-NR has its own row: {form.estate_nr.with_payment} "
                    f"with a payment, {form.estate_nr.no_payment} without one.")
            elif row.startswith("its row for ") and pair is not form.foreign:
                notes.append(
                    f"Other rows of that table come before the state when they fit you. For {_FOREIGN_ROW_WORDS}: "
                    f"{form.foreign.with_payment} with a payment, {form.foreign.no_payment} without one. For Form "
                    f"1040-NR: {form.nr.with_payment} with a payment, {form.nr.no_payment} without one (list '1040-NR' "
                    f"in attached_forms).")
        elif where == "guam_vi":
            notes.append(
                f"No address is given for {item.state}: the table names only a \"nonpermanent resident of Guam or the "
                f"U.S. Virgin Islands\" ({form.foreign.with_payment} with a payment, {form.foreign.no_payment} without "
                f"one). For a bona fide resident see Pub. 570.")
        elif item.state:
            notes.append(
                f"{item.state!r} is not one of the 50 states or DC in the Form 4868 table; pass a two-letter code or the "
                f"full name. For {_FOREIGN_ROW_WORDS}, the table gives {form.foreign.with_payment} with a payment and "
                f"{form.foreign.no_payment} without one.")
        else:
            notes.append("No state given — the Form 4868 address depends on where you live (p. 4); provide it to resolve "
                         "the exact address.")

    # Payment. The electronic sentences stand on page 3 of all four forms.
    payment: list[str] = []
    online = (
        "Paying online can replace the form: \"If you use an electronic payment method and indicate the payment is for an "
        "extension, you don't have to file Form 4868.\"")
    if item.paid_online:
        payment.append(
            f"{online} If your payment was marked as an extension payment, do not mail Form 4868: keep the confirmation "
            f"number. If it was marked as anything else, the form is still needed, without a check.")
    else:
        payment.append(
            f"{online} \"Your extension will be automatically processed when you pay part or all of your estimated income "
            f"tax electronically\" (www.irs.gov/Payments).")
    if enclosing_check and form is not None and form.checks_printed:
        payment.append(
            f"By check or money order: \"Make your check or money order payable to 'United States Treasury.' Don't send "
            f"cash.\" \"Write your SSN, daytime phone number, and '{y} Form 4868' on your check or money order.\" \"Don't "
            f"staple or attach your payment to Form 4868\" (p. 3).")
        if amount >= 100_000_000:
            payment.append("\"No checks of $100 million or more accepted\" (p. 3): pay electronically, or with two or more "
                           "smaller checks.")
    elif enclosing_check:
        said = f"The {y} form prints no payee; the" if form is not None else "The"
        payment.append(
            f"By check or money order: {said} IRS page \"Pay by check or money order\" says to make it payable to \"U.S. "
            f"Treasury\" and to put on it your name, address and phone number, the form (\"Form 4868\"), the tax year "
            f"({y}) and your SSN. \"Don't use staples or paper clips to attach the check\"; \"Don't mail cash.\"")
        citations.append(_PAY_PAGE_CITATION)
    payment.append(
        "\"Form 4868 doesn't extend the time to pay taxes\": what is not paid by the due date bears interest and may bring "
        "a late payment penalty. But \"If you find you can't pay the amount shown on line 6, you can still get the "
        "extension\"; pay as much as you can.")

    # Deadlines.
    deadlines: list[str] = []
    if form is not None:
        deadlines = [
            f"File Form 4868 by the due date of the return: {form.due} (p. 2).",
            f"Out of the country on the due date and a U.S. citizen or resident: you have 2 extra months without asking, "
            f"and can file the return or this form by {form.june}; \"be sure to check the box on line 8 if you need an "
            f"additional 4 months\". Interest still runs from the original due date (p. 2).",
            f"Form 1040-NR and no wages as an employee subject to U.S. income tax withholding: your return, and so this "
            f"form, is due {form.june}; check the box on line 9 (p. 2).",
            f"With the extension the return is due {form.october}, for most calendar-year taxpayers: \"Generally, we "
            f"can't extend the due date of your return for more than 6 months\" (p. 2).",
        ]
    elif not conflict:
        try:
            dl = load_knowledge("federal", y, knowledge_dir).deadlines
        except FileNotFoundError:
            dl = None
        deadlines.append("Form 4868 is due by the due date of the return" + (
            f" ({dl.filing_due_date} for {y})." if dl is not None else f"; confirm that date for {y} on irs.gov."))
        if dl is not None:
            citations.append(dl.citation)
    deadlines.append("Form 4868 extends the time to FILE, NOT the time to PAY.")

    assemble = [
        "Mail the form itself: the part below \"DETACH HERE\" on page 1, with name, address, SSN and lines 4 to 7 filled in"
        + (" (a joint return: both names, and both SSNs on lines 2 and 3)." if item.filing_jointly else "."),
        "Attach nothing: the form asks for no Form W-2, 1099 or other document, and no reason for the extension.",
        "Do not send the return with it, and later \"Don't attach a copy of Form 4868 to your return\" (p. 2).",
    ]
    if enclosing_check:
        assemble.append("Put the check or money order loose in the envelope — enclosed, not stapled or clipped.")
    if _filing_includes_w7(item):
        assemble.append(
            "Do not send Form W-7 with it: \"Don't file Form W-7 with the forms or voucher\" (Instructions for Form W-7 "
            "(Rev. 12-2024), p. 2). Without an ITIN, enter \"ITIN TO BE REQUESTED\" where the SSN goes; the Form W-7 goes "
            "with the return.")
    mail = [_USPS_CERTIFIED, "Use its own envelope, not one with a return or another form."]
    if mailing_address and "p.o. box" in mailing_address.lower():
        mail.append(_USPS_PO_BOX)
    elif mailing_address:
        mail.append("A private delivery service needs the street address at www.irs.gov/PDSStreetAddresses, not the "
                    "address above (p. 4).")
    return ReturnInstructions(
        form=item.form, jurisdiction="federal", tax_year=y, bottom_line=bottom, payment=payment,
        mailing_address=mailing_address,
        sign=["Form 4868 has no signature line: nothing to sign."],
        assemble=assemble, mail=mail,
        records=[
            "Keep a copy of the form, the mailing receipt and any payment confirmation.",
            "Report any amount you paid with it on the return" + (
                "." if form is None else
                ": the line of Form 1040-SS that page 2 of Form 4868 names." if extends_ss else
                ": Schedule 3 (Form 1040), line 10 (p. 2)."),
            "\"We'll contact you only if your request is denied\".",
        ],
        deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
    )


def _long_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


def _form_1040es_checklist(item: FilingManifestItem, known: str, today: date) -> ReturnInstructions:
    """The payment vouchers of Form 1040-ES, or of Form 1040-ES (NR), by the year printed on the voucher.

    Read on 2026-12-23 in the 2023, 2024, 2025 and 2026 forms (irs-prior f1040es--<year>.pdf and f1040esn--<year>.pdf).
    ``tax_year`` is the year the tax is for: the fourth 2026 voucher is due in January 2027.
    """
    y = item.tax_year
    nr = known == "1040-ES (NR)"
    name = f"Form {known}"
    url = f"https://www.irs.gov/pub/irs-prior/f1040es{'n' if nr else ''}--{y}.pdf"
    form = (ES_NR_FORMS if nr else ES_FORMS).get(y)
    amount = -item.bottom_line if item.bottom_line < 0 else 0
    if amount:
        bottom = f"{name} ({y}): an estimated tax payment of {_money(amount)}." + (
            " Already paid online." if item.paid_online else "")
    else:
        bottom = f"{name} ({y}): a voucher for an estimated tax payment (no amount to pay in the manifest)."
    notes: list[str] = []
    citations: list[Citation] = []
    conflict = _year_conflict(item)
    mailing_address = None
    if conflict:
        notes.append(conflict)
        form = None
    elif form is None:
        notes.append(
            f"taxfill has not read the {y} {name}, so no address and no due dates are given: the form prints them "
            f"({url}). The Form 1040 address is another one, and the table of another year may be too."
        )
    else:
        citations.append(Citation(
            source=(f"{name} ({y}): Payment Due Dates ({form.dates_page}); How To Pay Estimated Tax, by check or money "
                    f"order ({form.how_page}); where to mail the voucher ({form.address_page}); the vouchers "
                    f"({form.voucher_pages}) (read 2026-12-23)"),
            url=url,
        ))
        address, row = None, ""
        where = place(item.state) if item.state else ""
        if nr:
            address, row = form.foreign, "the one address the form prints, whatever your state or country"
        elif _in_foreign_row(item) or where == "foreign":
            address, row = form.foreign, f"its row for {_FOREIGN_ROW_WORDS}"
        elif item.state and where == "state":
            found = _state_row(form.states, item.state)
            if found:
                address, row = found[1], f"its row for {found[0]}"
        if item.paid_online:
            notes.append("Paid online: there is no voucher to mail. \"File only if you are making a payment of estimated "
                         "tax by check or money order.\"")
        elif address:
            mailing_address = address
            notes.append(f"Address: {name} ({y}) {form.address_page}, {row}."
                         + ("" if nr else " \"Do not mail your tax return to this address\", and \"do not mail your "
                                          "estimated tax payments to the address shown in the Form 1040 instructions.\""))
            if address != form.foreign:
                notes.append(f"Another row comes before the state when it fits you. For {_FOREIGN_ROW_WORDS}: "
                             f"{form.foreign}.")
        elif where == "guam_vi":
            notes.append(
                f"No address is given for {item.state}, because it depends on bona fide residence. Bona fide residents of "
                f"Guam: {GUAM_ES}. Bona fide residents of the U.S. Virgin Islands: {VIRGIN_ISLANDS_ES}. Nonpermanent "
                f"residents: {form.foreign}. \"Bona fide residents must prepare separate vouchers for estimated income tax "
                f"and self-employment tax payments\": the self-employment tax vouchers go to the address for non-bona "
                f"fide residents ({form.address_page}).")
        elif item.state:
            notes.append(
                f"{item.state!r} is not one of the 50 states or DC in the Form 1040-ES table; pass a two-letter code or "
                f"the full name. For {_FOREIGN_ROW_WORDS}, the table gives {form.foreign}.")
        else:
            notes.append(f"No state given — the Form 1040-ES address depends on where you live ({form.address_page}); "
                         f"provide it to resolve the exact address.")
        if y == 2026 and not nr:
            notes.append(
                "The IRS corrected this table in February 2026: a Form 1040-ES downloaded or printed before February 13, "
                "2026 may print another address (irs.gov, Correction to the mailing addresses in the 2026 Form 1040-ES). "
                "The address here is the corrected one.")
            citations.append(Citation(
                source="IRS — Correction to the mailing addresses in the 2026 Form 1040-ES (read 2026-12-23)",
                url=_ES_2026_CORRECTION_URL))
    if not nr:
        notes.append("A nonresident alien uses Form 1040-ES (NR) instead, which has its own address: pass form "
                     "'1040-ES (NR)'.")

    payment: list[str] = []
    if item.paid_online:
        payment.append("Paid electronically — keep the confirmation number; mail no voucher and no check.")
    else:
        payment.append("Fastest: pay online (www.irs.gov/Payments); then no voucher is mailed.")
        if form is not None:
            number = "your identifying number (SSN, ITIN, or EIN)" if nr else "your SSN"
            payment.append(
                f"By check or money order: make it payable to \"United States Treasury\" and enter \"{y} {name}\" and "
                f"{number} on it. \"Don't send cash.\" \"Enclose, but don't staple or attach, your payment with the "
                f"estimated tax payment voucher\" ({form.how_page}).")
            if amount >= 100_000_000:
                payment.append(f"\"No checks of $100 million or more accepted\" ({form.how_page}): pay electronically, or "
                               f"with two or more smaller checks.")

    deadlines: list[str] = []
    if form is not None:
        d1, d2, d3, d4 = map(_long_date, form.due)
        if nr:
            deadlines.append(
                f"With wages subject to U.S. income tax withholding: all by {d1}, or four equal payments due {d1}, {d2}, "
                f"{d3} and {d4} (vouchers 1 to 4).")
            deadlines.append(
                f"Without such wages: all by {d2}, or three payments: 1/2 by {d2}, 1/4 by {d3} and 1/4 by {d4} "
                f"({form.dates_page}).")
        else:
            deadlines.append(f"All of the {y} estimated tax by {d1}, or four equal payments due {d1}, {d2}, {d3} and {d4} "
                             f"(vouchers 1 to 4; {form.dates_page}).")
        ahead = [(n, iso) for n, iso in enumerate(form.due, 1) if iso >= today.isoformat()]
        deadlines.append(
            f"The next due date from today ({today.isoformat()}) is {_long_date(ahead[0][1])}: voucher {ahead[0][0]}."
            if ahead else
            f"All four {y} due dates have passed: if tax is still owed, it is paid with the {y} return.")
        deadlines.append(
            f"The {d4} payment is not needed if you file the {y} return by {form.file_by} and pay the entire balance due "
            f"with it.")
        deadlines.append(
            f"Farmers and fishers (at least two-thirds of gross income): all by {d4}, or no estimated tax if the {y} "
            f"return is filed by {form.farm_file_by} and all tax is paid.")
        deadlines.append(
            "A mailed payment counts as paid on the date of the U.S. postmark. \"If your payments are late or you didn't "
            "pay enough, you may be charged a penalty for underpaying your tax.\""
            + (" The 2026 form warns that the postmark is the date the mail is processed at a facility, which may not be "
               "the day you drop it off: mail early, or ask for a postmark at the counter." if y == 2026 and not nr
               else ""))

    mail = []
    if not item.paid_online:
        mail = ["One voucher with its own check for each due date.",
                "Ask for a postmark at the post office and keep the receipt: the postmark is the date of payment."]
        if mailing_address:
            mail.append(_USPS_PO_BOX)
    return ReturnInstructions(
        form=item.form, jurisdiction="federal", tax_year=y, bottom_line=bottom, payment=payment,
        mailing_address=mailing_address,
        sign=[] if item.paid_online else ["The voucher has no signature line: nothing to sign."],
        assemble=[] if item.paid_online else [
            f"Mail only the voucher whose due date you are paying: check that it says {y}, the year the tax is for.",
            "Enter on the voucher only the amount of this check"
            + (", and on a joint voucher first the name and SSN that stand first on the joint return."
               if item.filing_jointly and not nr else "."),
            "No Form 1040 with it, no Form W-2 and no other form: only the voucher and the check, not stapled.",
            *(["Do not send Form W-7 with it (\"Don't file Form W-7 with the forms or voucher\", Instructions for Form W-7 "
               "(Rev. 12-2024), p. 2): enter \"ITIN TO BE REQUESTED\" where the number goes."]
              if _filing_includes_w7(item) else []),
        ],
        mail=mail,
        records=["Write the date, the amount and the check or confirmation number in the form's \"Record of Estimated Tax "
                 "Payments\": the return reports the total."],
        deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
    )


def _standalone_8843_return(item: FilingManifestItem, pack, notes: list[str]) -> ReturnInstructions:
    """Form 8843 filed by ITSELF (no income-tax return required): an information
    return. Nothing is due and nothing is refunded, the mailing address is the
    fixed Austin service center (never state-dependent), the form IS signed when
    filed standalone, and late filing carries no monetary penalty — the risk is
    losing the exempt-individual day exclusion the form documents."""
    citations: list[Citation] = []
    bottom = "Form 8843 is an information return — no tax due and no refund; it documents your exempt-individual days."

    mailing_address, addr_citation = _pack_address_entry(pack, "f8843_standalone")
    if mailing_address:
        if addr_citation:
            citations.append(addr_citation)
        notes.append(
            "A standalone Form 8843 always mails to the Austin service center — the address does not depend on "
            "your state (Form 8843 instructions, 'When and Where To File')."
        )
    elif pack is not None:
        notes.append(
            f"The standalone Form 8843 mailing address for {item.tax_year} is not in the knowledge pack — confirm "
            f"it in the Form 8843 instructions (https://www.irs.gov/forms-pubs/about-form-8843) before mailing."
        )

    sign = [
        "Print Form 8843 and sign and date it in ink at the bottom of page 2 — the signature IS required when the "
        "8843 is filed by itself (it is only skipped when the 8843 rides attached to a Form 1040-NR)."
    ]
    assemble = [
        "Print only the form pages (not the instruction pages), single-sided.",
        "Nothing else goes in the envelope — a standalone Form 8843 has no payment and no income documents to attach.",
    ]
    mail = [
        "Use one envelope per return (don't combine multiple years).",
        "Send by USPS Certified Mail with Return Receipt (PS Form 3800) and ask for a postmark — that receipt is "
        "your proof of timely filing; the IRS won't otherwise confirm receipt.",
    ]
    records = [
        "Photograph every signed page before mailing.",
        "Keep the certified-mail receipt and tracking number.",
        "Keep a copy of the form and your RECONCILIATION.md (your audit trail) for at least 3 years.",
    ]

    deadlines: list[str] = []
    if pack is not None and pack.deadlines is not None:
        d = pack.deadlines
        citations.append(_deadline_citation(d, is_nr=True))
        due_line = f"File by the Form 1040-NR due date for tax year {item.tax_year}: {d.filing_due_date}"
        nonwage_due = getattr(d, "nonwage_1040nr_due_date", None)
        if nonwage_due:
            due_line += f" — or {nonwage_due} if you had no US-withholding wages (the usual case for a standalone 8843)"
        deadlines.append(due_line + ".")
        deadlines.append(
            "No tax is due with Form 8843, so filing late brings no late-payment penalty or interest — but it can "
            f"cost you the exempt-individual day exclusion the form claims ({_FORM_8843_LATE} — {_SPT_PAGE_URL}), "
            "so file it even if the due date has passed."
        )
    elif pack is not None:
        notes.append(
            f"The filing due date for {item.tax_year} is not in the knowledge pack — a standalone Form 8843 "
            f"follows the Form 1040-NR due date; confirm it on irs.gov before filing."
        )

    return ReturnInstructions(
        form=item.form, jurisdiction="federal", tax_year=item.tax_year, bottom_line=bottom,
        payment=[], mailing_address=mailing_address, sign=sign, assemble=assemble, mail=mail,
        records=records, deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
    )


def _form_843_return(item: FilingManifestItem, pack, notes: list[str]) -> ReturnInstructions:
    """Form 843 claim — the FICA-withheld-in-error refund path (G6).

    An exempt F/J/M nonresident whose employer withheld Social Security/Medicare
    in error and will not refund it claims the money back on Form 843, with
    Form 8316 serving as the employer-refusal statement (Pub 519 ch. 8, 'Refund
    of Taxes Withheld in Error'). The claim is a SEPARATE filing: its own
    envelope, its own fixed address (the Ogden service center per the current
    Pub 519 — verified live before pinning), never attached to the 1040-NR.
    Both forms are signed (Form 843 on page 2 of the Rev. 12-2024 revision;
    Form 8316 in its own signature area at the bottom of page 1) — per the
    shipped f843/f8316 pack signature blocks.
    """
    citations: list[Citation] = [_FICA_CLAIM_CITATION]
    has_8316 = any(_is_8316(f) for f in item.attached_forms)

    claim = f" of {_money(item.bottom_line)}" if item.bottom_line > 0 else ""
    bottom = (
        f"Form 843 claim{claim} — refund of Social Security/Medicare (FICA) tax withheld in error"
        + (" (Form 8316 attached as the employer-refusal statement)." if has_8316 else ".")
    )
    if item.bottom_line <= 0:
        notes.append(
            "No claim amount in the manifest — Form 843 line 2 carries the amount to be refunded: "
            "W-2 box 4 (Social Security) + box 6 (Medicare) from each affected W-2, less anything "
            "the employer already repaid."
        )

    if has_8316:
        mailing_address = _FICA_CLAIM_ADDRESS
        notes.append(
            "A FICA withheld-in-error claim mails to the Ogden service center — the CURRENT Pub 519 "
            "(2025 edition), ch. 8 'Refund of Taxes Withheld in Error', prints this address "
            "unconditionally ('Send Form 843 (with attachments) to: ... Ogden, UT 84201-0038'); "
            "refund claims follow the current procedures regardless of the tax year claimed. The IRS "
            "revises Pub 519 annually — re-confirm the address in the current edition's ch. 8 before "
            "mailing (https://www.irs.gov/pub/irs-pdf/p519.pdf)."
        )
    else:
        mailing_address = None
        notes.append(
            "Where to file Form 843 depends on the CLAIM TYPE (Form 843 instructions, 'Where To "
            "File') — no address was resolved because this item does not carry Form 8316. For the "
            "FICA withheld-in-error employee claim, the current Pub 519 ch. 8 says the Ogden service "
            f"center ({_FICA_CLAIM_ADDRESS}), and an F/J/M visa holder attaches Form 8316 as the "
            "employer-refusal statement (add '8316' to attached_forms). For any OTHER Form 843 claim "
            "type, determine the address from the Form 843 instructions for that claim — never guess."
        )

    sign = [
        "Print Form 843 and sign and date it in ink on PAGE 2 (the Rev. 12-2024 revision's signature "
        "block; joint-return claims need BOTH spouses' signatures).",
    ]
    for attached in item.attached_forms:
        if _is_8316(attached):
            sign.append(
                "Form 8316 IS signed separately even though it rides in the same envelope: sign and "
                "date its own signature area at the bottom of page 1 in ink."
            )
        else:
            sign.append(f"Form {attached} is attached to this claim — do NOT sign it separately.")

    assemble = [
        "DO NOT attach this claim to your Form 1040-NR (or any income-tax return) — it is a SEPARATE "
        "claim, mailed in its own envelope to its own address.",
        "Check the Form 843 reason box for 'Refund to employee of social security, Medicare, or RRTA "
        "tax withheld in error ... employer will not adjust' (the pack line "
        "reason.ss_medicare_rrta_in_error), type of tax 'Employment' (line 4a), the tax period on "
        "line 1, the claimed amount (box 4 + box 6) on line 2, and explain the FICA exemption + the "
        "computation on line 8.",
        "Attach a copy of each Form W-2 showing the Social Security/Medicare tax withheld in error "
        "(it proves the amounts claimed).",
        "Attach a copy of your visa, and Form I-94 (or other documentation of your arrival/departure "
        "dates).",
        "F-1 or M-1 visa: attach a complete copy of Form I-20; J-1 visa: attach a copy of Form "
        "DS-2019; on OPT (optional practical training): attach Form I-766.",
        "Attach the employer's statement of any reimbursement paid and any credit/refund claimed or "
        "authorized — if you cannot get that statement, Form 8316 (or your own statement explaining "
        "why) serves in its place, saying the employer will not issue the refund.",
        "If you were FICA-exempt for only part of the year, attach pay statements covering the "
        "exempt period.",
    ]
    mail = [
        "Use its own envelope — never in the same envelope as a tax return (and one envelope per "
        "claim: prepare a separate Form 843 for each tax period).",
        "Send by USPS Certified Mail with Return Receipt (PS Form 3800) and ask for a postmark — "
        "that receipt is your proof of timely filing; the IRS won't otherwise confirm receipt.",
    ]
    records = [
        "Photograph every signed page (Form 843 AND Form 8316) before mailing.",
        "Keep copies of the whole claim package — the forms, the W-2s, and the visa/I-94/I-20 "
        "attachments — plus the certified-mail receipt and tracking number.",
        "Keep a copy with your RECONCILIATION.md (your audit trail) for at least 3 years.",
    ]

    deadlines: list[str] = []
    sol = pack.deadlines.refund_statute_of_limitations if pack is not None and pack.deadlines is not None else None
    if sol is not None:
        citations.append(pack.deadlines.citation)
        deadlines.append(
            f"Refund claim statute of limitations ({sol.authority}): file the claim within the later "
            f"of {sol.years_from_filing} years from when the related return was filed or "
            f"{getattr(sol, 'years_from_payment', 2)} years from when the tax was paid — after that "
            f"the refund is forfeited."
        )
    else:
        notes.append(
            f"The refund statute-of-limitations parameters for {item.tax_year} are not in the "
            f"knowledge pack — confirm the IRC 6511 claim window on irs.gov before assuming the "
            f"claim is still timely."
        )
    deadlines.append(
        "Do NOT use Form 843 for Additional Medicare Tax withheld in error — that is recovered on "
        "the income-tax return via Form 8959 (or an amended return), per Pub 519 ch. 8."
    )

    return ReturnInstructions(
        form=item.form, jurisdiction="federal", tax_year=item.tax_year, bottom_line=bottom,
        payment=[], mailing_address=mailing_address, sign=sign, assemble=assemble, mail=mail,
        records=records, deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
    )


# ── Amended returns: Form 1040-X (Phase K JK27) ────────────────────────────────
# Form 1040-X is a continuous-use form ("converted from an annual revision to continuous use in tax year 2021"), so an
# amendment filed today follows the CURRENT instructions whatever year it amends; the instructions' own example of a
# return being amended is a "2024 Form 1040" (p. 2). Everything below is read off the Instructions for Form 1040-X
# (Rev. December 2025), irs.gov/pub/irs-pdf/i1040x.pdf, two downloads digest eed8685fbdbfe362 (read 2026-10-16):
# What's New (p. 1), Which Revision To Use / Interest and Penalties / When To File (p. 3), Tracking Your Amended Return
# (p. 5), Line 20 and Line 22 (p. 10), Sign Your Return and Assembling Your Return (p. 11), Where To File (p. 12).
# A new revision can move any of it (the December 2025 one added the attached-return requirement): re-read the
# instructions when irs.gov/Form1040X posts one, and update this table with them.
_F1040X_INSTRUCTIONS_URL = "https://www.irs.gov/pub/irs-pdf/i1040x.pdf"
_F1040X_CITATION = Citation(
    source=(
        "Instructions for Form 1040-X (Rev. December 2025): What's New, the new attachment requirement (p. 1); "
        "Interest and Penalties and When To File (p. 3); Tracking Your Amended Return (p. 5); Line 20 and Line 22 "
        "(p. 10); Sign Your Return and Assembling Your Return (p. 11); Where To File (p. 12)"
    ),
    url=_F1040X_INSTRUCTIONS_URL,
)
_PAY_BY_CHECK_URL = "https://www.irs.gov/payments/pay-by-check-or-money-order"
_PAY_BY_CHECK_CITATION = Citation(
    source=(
        "IRS — Pay by check or money order: payable to \"U.S. Treasury\"; the check includes your name, address "
        "and phone number, the tax form or notice number, the tax year and your SSN (read 2026-10-16)"
    ),
    url=_PAY_BY_CHECK_URL,
)
_PAY_PAGE_CITATION = Citation(
    source=("IRS — Pay by check or money order: payable to \"U.S. Treasury\"; name, address, phone number, form, tax year "
            "and SSN on the check; no staples or paper clips, no cash (page last reviewed 22-Sep-2026, read 2026-12-23)"),
    url=_PAY_BY_CHECK_URL,
)
_ES_2026_CORRECTION_URL = "https://www.irs.gov/forms-pubs/correction-to-the-mailing-addresses-in-the-2026-form-1040-es"
_AMENDED_FAQ_URL = "https://www.irs.gov/filing/amended-return-frequently-asked-questions"
_AMENDED_FAQ_CITATION = Citation(
    source=(
        "IRS — Amended return frequently asked questions: Forms 1040, 1040-SR and 1040-NR for the current or two "
        "prior tax periods can be amended electronically; direct deposit only on an electronically filed amended "
        "return (read 2026-10-16)"
    ),
    url=_AMENDED_FAQ_URL,
)
_F1040X_AUSTIN = "Department of the Treasury, Internal Revenue Service, Austin, TX 73301-0052"
_F1040X_OGDEN = "Department of the Treasury, Internal Revenue Service, Ogden, UT 84201-0052"
_F1040X_KANSAS_CITY = "Department of the Treasury, Internal Revenue Service, Kansas City, MO 64999-0052"
# "A foreign country, U.S. territory; or use an APO or FPO address, or file Form 2555 or 4563, or are a dual-status
# alien", and "with Form 1040-NR or 1040-NR-EZ".
_F1040X_AUSTIN_INTERNATIONAL = "Department of the Treasury, Internal Revenue Service, Austin, TX 73301-0215"
_F1040X_BY_STATE: dict[str, str] = {
    **dict.fromkeys(
        ("Alabama", "Arkansas", "Florida", "Georgia", "Louisiana", "Mississippi", "Oklahoma", "Texas"),
        _F1040X_AUSTIN,
    ),
    **dict.fromkeys(
        ("Alaska", "Arizona", "California", "Colorado", "Hawaii", "Idaho", "Iowa", "Kansas", "Michigan", "Montana",
         "Nebraska", "Nevada", "New Mexico", "North Dakota", "Ohio", "Oregon", "South Dakota", "Utah", "Washington",
         "Wyoming"),
        _F1040X_OGDEN,
    ),
    **dict.fromkeys(
        ("Connecticut", "Delaware", "District of Columbia", "Illinois", "Indiana", "Kentucky", "Maine", "Maryland",
         "Massachusetts", "Minnesota", "Missouri", "New Hampshire", "New Jersey", "New York", "North Carolina",
         "Pennsylvania", "Rhode Island", "South Carolina", "Tennessee", "Vermont", "Virginia", "West Virginia",
         "Wisconsin"),
        _F1040X_KANSAS_CITY,
    ),
}


def _refund_window_anchor(year: int, due: str | None) -> str:
    """When an early or on-time original "is considered filed" (Form 1040-X instructions, When To File: "on the due
    date (generally April 15)"). A weekend or holiday moves the due date a day or three, not the anchor.

    A postponement (TY2019 to 2020-07-15, TY2020 to 2021-05-17) moves how far a claim reaches back for the tax withheld:
    Notice 2023-21. It does not move the day an early return counts as filed, which stays April 15 (IRC 6513(a), 26 CFR
    301.7508A-1(b)(4)); for that day pass no ``due``."""
    april_15 = date(year + 1, 4, 15)
    if due and date.fromisoformat(due) > date(year + 1, 4, 18):
        return due
    return april_15.isoformat()


def _refund_window_expiry(year: int, due: str | None, years: int) -> str:
    """The last day to claim a refund for an original filed early or on time: ``years`` after the deemed filing date
    (``_refund_window_anchor``), rolled by IRC 7503 when it falls on a Saturday, Sunday or legal holiday ("the
    performance of such act shall be considered timely if it is performed on the next succeeding day which is not a
    Saturday, Sunday, or a legal holiday"). TY2025: 2029-04-15 is a Sunday and 2029-04-16 DC Emancipation Day, so
    the window runs to 2029-04-17."""
    from taxfill_core.calc import _roll_7503  # local: calc is the heavy module, file_and_pay stays light to import

    return _roll_7503(date.fromisoformat(_plus_years(_refund_window_anchor(year, due), years))).isoformat()


def _was_postponed(year: int, due: str | None) -> bool:
    return _refund_window_anchor(year, due) != f"{year + 1}-04-15"


def _june_window_expiry(year: int, deadlines, years: int) -> str | None:
    """The same day for a Form 1040-NR without wages subject to withholding: due, and counted as filed, on June 15 (IRC
    6072(c)). None where the pack has no such date."""
    from taxfill_core.calc import _roll_7503  # local, as above

    if not getattr(deadlines, "nonwage_1040nr_due_date", None):
        return None
    return _roll_7503(date(year + 1 + years, 6, 15)).isoformat()


def _amended_window(year: int, deadlines, corrected: str | None) -> tuple[str, str, str]:
    """For a Form 1040-X that claims a refund: the last day for an original filed by April 15, the last day there is for
    any original filed by its due date, and the words for what lies between the two.

    ``corrected`` is the return behind the Form 1040-X. June 15 is only for a nonresident without wages subject to
    withholding (IRC 6072(c)): a corrected Form 1040 never gets it, and without a name it is only the exception."""
    due = deadlines.filing_due_date if deadlines is not None else None
    first = _refund_window_expiry(year, None, 3)
    june = _june_window_expiry(year, deadlines, 3) if corrected is None or _is_nr_form(corrected) else None
    last, more = first, ""
    if _was_postponed(year, due):
        last = _refund_window_expiry(year, due, 3)
        more += (f" An original filed after April 15 and by the postponed due date {due} counts from the day it was filed: "
                 f"to {last} at the latest.")
    if june:
        last = max(last, june)
        more += (f" For a Form 1040-NR with no wages subject to U.S. withholding, which was due on June 15, the 3 years run "
                 f"to {june}.")
    return first, last, more


def _form_name(name: str) -> str:
    """'Schedule 1' / 'Form 2555' stay as given; a bare number reads 'Form 2555'."""
    return name if re.match(r"(?i)(form|schedule)\b", name.strip()) else f"Form {name}"


def _form_1040x_return(item: FilingManifestItem, pack, notes: list[str], today: date) -> ReturnInstructions:
    """Form 1040-X — an amended federal return, under the CURRENT Form 1040-X instructions (Phase K JK27).

    Before JK27 a 1040-X item fell through to the Form 1040 checklist: the 1040 address (Charlotte, NC for a
    Georgia balance due, where the 1040-X table says Austin), a "Form 1040" check memo, the Form 1040-V voucher, and
    the original return's due date as the deadline. What the Form 1040 checklist does for a Form W-7, a §6013(g)/(h)
    election or a dual-status year carries over here, aimed at the updated return behind the Form 1040-X.
    """
    y = item.tax_year
    citations: list[Citation] = [_F1040X_CITATION]
    corrected = next((a for a in item.attached_forms if _is_individual_return(a)), None)
    if not _is_1040x(item.form):
        if corrected is None and _is_individual_return(item.form):
            corrected = item.form
        notes.append(
            f"A federal return is amended on Form 1040-X, not on another Form {item.form}: \"After the due date for "
            f"an original return has passed, don't file any additional original returns for the same year\" (Form "
            f"1040-X instructions, p. 3). File Form 1040-X with the completed, updated Form {item.form} behind it; "
            f"this checklist is for that Form 1040-X."
        )
    amends_nr = corrected is not None and _is_nr_form(corrected)
    # P-045 audit: a 1040-NR original corrected on a Form 1040 (a switch) follows the same paper procedure
    # ("to amend Form 1040-NR, or to file the correct return"), though the corrected return is not a 1040-NR.
    nr_switch = not amends_nr and item.original_form is not None and _is_nr_form(item.original_form)
    owes, refund = item.bottom_line < 0, item.bottom_line > 0
    enclosing_check = owes and not item.paid_online
    due = pack.deadlines.filing_due_date if pack is not None and pack.deadlines is not None else None
    # "If you filed your original return early (for example, March 1 for a calendar year return), your return is
    # considered filed on the due date (generally April 15)" (When To File, p. 3): the claim window runs from April 15
    # even in a year whose due date a weekend moved.
    # "the current or two prior tax periods" (IRS amended-return FAQ): in processing year P, tax years P-1 .. P-3.
    efile_ok = y >= today.year - 3

    applied = item.applied_to_estimated_tax
    applied_text = (f" {_money(applied)} more is applied to next year's estimated tax (line 23): no interest is paid "
                    f"on it and the election can't be changed." if applied else "")
    if refund:
        bottom = f"Amended {y} return (Form 1040-X): a further refund of {_money(item.bottom_line)}.{applied_text}"
    elif applied:
        bottom = f"Amended {y} return (Form 1040-X): no further refund.{applied_text}"
    elif owes:
        bottom = f"Amended {y} return (Form 1040-X): you owe {_money(item.bottom_line)} more." + (
            " Already paid online." if item.paid_online else "")
    else:
        bottom = f"Amended {y} return (Form 1040-X): no change in the amount you owe or are refunded."

    payment: list[str] = []
    if owes and item.paid_online:
        payment.append("Balance already paid electronically — keep the confirmation number; do NOT enclose a check.")
    elif owes:
        payment.append(
            "\"The IRS recommends paying the amount due on line 20 electronically whenever possible\": \"Online using "
            "Direct Pay, cash, or your IRS online account; or Online or by phone using the Electronic Federal Tax "
            "Payment System (EFTPS), a debit card, a credit card, or a digital wallet\" (Form 1040-X instructions, "
            "Line 20, p. 10)."
        )
        payment.append(
            f"By check or money order: make it payable to \"U.S. Treasury\" and write on it your name, address and "
            f"phone number, your SSN, the tax year ({y}) and the form (\"{y} Form 1040-X\") (IRS, Pay by check or "
            f"money order). \"If you owe tax and you don't want to pay electronically, enclose (don't attach) your "
            f"check or money order in the envelope with your amended return\" (p. 12). The Form 1040-X instructions "
            f"name no payment voucher: enclose the check by itself."
        )
        citations.append(_PAY_BY_CHECK_CITATION)
    if owes:
        since = f" from the {y} return's original due date ({due})" if due else " from the original due date"
        until = "until it was paid (you paid online)" if item.paid_online else (
            "until it is paid, so pay with the amended return or sooner")
        payment.append(
            f"Interest: \"The IRS will charge you interest on taxes not paid by their due date, even if you had an "
            f"extension of time to file\" (Interest and Penalties, p. 3) — on this additional tax it runs{since} "
            f"{until}."
        )
        if not item.paid_online:
            payment.append(
                "Penalty for late payment of tax: \"If you don't pay the additional tax due on Form 1040-X within 21 "
                "calendar days from the date of notice and demand for payment (10 business days from that date if the "
                "amount of tax is $100,000 or more), the penalty is usually 1/2 of 1% of the unpaid amount for each "
                "month or part of a month the tax isn't paid. The penalty can be as much as 25% of the unpaid amount "
                "and applies to any unpaid tax on the return.\" (Interest and Penalties, p. 3)"
            )
    if refund:
        payment.append(
            "The refund comes by check: \"You will receive a check for any refund due to you. A refund on a "
            "paper-filed amended return can't be deposited directly to your bank account\"; \"We will figure any "
            "interest and include it in your refund\" (Line 22, p. 10). Only a Form 1040-X filed electronically can "
            "ask for direct deposit (IRS amended-return FAQ)."
        )
        citations.append(_AMENDED_FAQ_CITATION)
    if applied:
        payment.append(
            f"Line 23, {_money(applied)} applied to next year's estimated tax: \"No interest will be paid on this "
            f"amount.\" \"You can't change your election to apply part or all of the overpayment on line 21 to next "
            f"year's estimated tax.\" (Line 23, p. 10)"
        )
    if refund:
        if item.direct_deposit:
            notes.append(
                "direct_deposit is set, but a paper Form 1040-X cannot request it — e-file the amended return through "
                "tax software (outside TaxFill, which prepares paper returns only) if you want the refund deposited."
                if efile_ok else
                f"direct_deposit is set, but a paper Form 1040-X cannot request it, and a {y} amendment can no longer "
                f"be filed electronically, so the refund comes by check."
            )

    mailing_address = None
    if _filing_includes_w7(item):
        # The W-7 package goes to the ITIN Operation whatever the return (Form W-7 instructions: "don't use the
        # mailing address in the instructions for your tax return"); it names an amended joint return among its cases.
        mailing_address = _w7_mailing(item, pack, citations, notes)
    elif amends_nr:
        mailing_address = _F1040X_AUSTIN_INTERNATIONAL
        notes.append("This Form 1040-X amends a Form 1040-NR: the Form 1040-X table sends it, \"with Form 1040-NR\", "
                     "to Austin, TX 73301-0215, whatever your state.")
    elif item.dual_status or any(_norm_form(a) in ("2555", "4563") for a in item.attached_forms):
        mailing_address = _F1040X_AUSTIN_INTERNATIONAL
        notes.append("A dual-status alien, or a filer of Form 2555 or 4563, mails Form 1040-X to Austin, TX "
                     "73301-0215 (the Form 1040-X Where To File table).")
    elif item.state:
        wanted = _expand_state(item.state).strip().casefold()
        mailing_address = next((a for st, a in _F1040X_BY_STATE.items() if st.casefold() == wanted), None)
        if mailing_address is None:
            notes.append(
                f"{item.state!r} is not one of the 50 states or DC in the Form 1040-X table. For \"A foreign country, "
                f"U.S. territory; or use an APO or FPO address\" the table gives {_F1040X_AUSTIN_INTERNATIONAL} "
                f"(residents of American Samoa, Puerto Rico, Guam, the U.S. Virgin Islands or the Northern Mariana "
                f"Islands: see Pub. 570); for a state, pass its two-letter code or full name."
            )
    else:
        notes.append("No state given — the Form 1040-X address depends on where you live (Where To File, p. 12); "
                     "provide it to resolve the exact address.")
    notes.append(
        "Filing Form 1040-X in response to a notice you received from the IRS? Mail it to the address shown in the "
        "notice instead (Where To File, p. 12)."
    )
    if efile_ok:
        notes.append(
            "E-file alternative: Forms 1040, 1040-SR and 1040-NR \"for the current or two prior tax periods\" can be "
            "amended electronically with tax software (outside TaxFill, which prepares paper returns only); but \"If "
            "amending a prior year return originally filed on paper "
            "during the current processing year, then the amended return must also be filed on paper\" (IRS "
            "amended-return FAQ)."
        )
    else:
        notes.append(
            f"A {y} amendment must be filed on paper: \"Amended returns for those earlier tax years must be filed by "
            f"paper\" — only Forms 1040, 1040-SR and 1040-NR \"for the current or two prior tax periods\" can be "
            f"amended electronically (IRS amended-return FAQ)."
        )
    citations.append(_AMENDED_FAQ_CITATION)

    sign = [
        "Sign and date Form 1040-X in ink and enter your occupation(s): \"Form 1040-X isn't considered a valid return "
        "unless you sign it\", and \"You must handwrite your signature on your return if you file it on paper. "
        "Digital, electronic, or typed-font signatures are not valid signatures for Forms 1040-X filed on paper\" "
        "(Sign Your Return, p. 11).",
    ]
    if item.filing_jointly:
        sign.append("Amended joint return: \"your spouse must also sign\" (p. 11).")
    for attached in item.attached_forms:
        if _is_individual_return(attached):
            continue
        if _is_w7(attached):
            sign.append(_w7_sign_line(attached))
        else:
            sign.append(f"{_form_name(attached)} is attached to this amended return — do NOT sign it separately.")

    behind = f"Form {corrected}" if corrected else "Form 1040, 1040-SR, or 1040-NR"
    assemble = [
        "Print Form 1040-X and complete Part II, Explanation of Changes — the form's own header: \"Attach any "
        "supporting documents and new or changed forms and schedules and complete Part II\".",
        f"Behind the Form 1040-X put a completed and updated {behind} for {y} with your changes — new in the "
        f"December 2025 revision: \"You must place behind your completed paper-filed Form 1040-X a completed and "
        f"updated Form 1040, 1040-SR, or 1040-NR with the changes you are submitting\" (Assembling Your Return, "
        f"p. 11).",
        "Behind that return, \"any new or changed schedules and forms ... in the order of the 'Attachment Sequence "
        "No.'\"; supporting statements last, in the order of the forms they support. \"Don't attach a copy of your "
        "original return, correspondence, or other items unless required to do so.\"",
        "Attach to the FRONT of Form 1040-X a copy of any Form W-2, W-2c or 2439 that supports a change; Form W-2G "
        "or 1099-R only if tax was withheld; any Form 1042-S, SSA-1042S, RRB-1042S or 8288-A that supports a change. "
        "Attach any supporting Form 8805 to the BACK (p. 11-12).",
    ]
    if nr_switch:
        notes.append(
            "Switching from Form 1040-NR to Form 1040: the corrected return is a Form 1040, so the Form 1040-X goes to "
            "the Where To File chart for where you live now (taxfill's reading: the \"with Form 1040-NR\" row names a "
            "Form 1040-NR filed with the 1040-X); an IRS notice's own address takes precedence."
        )
    if amends_nr or nr_switch:
        # Resident and nonresident aliens, p. 2: the paper procedure for a Form 1040-NR (and for switching between
        # Form 1040 and Form 1040-NR) replaces the column model.
        assemble.insert(0, (
            "Paper Form 1040-X amending a Form 1040-NR (Form 1040-X instructions, p. 2, \"Resident and nonresident "
            "aliens\"): \"Enter your name, current address, and social security number (SSN) or individual taxpayer "
            "identification number (ITIN) on the front of Form 1040-X\"; \"Don't enter any other information on "
            "page 1. Also don't complete Part I on page 2 of Form 1040-X\"; \"Enter in Part II—Explanation of "
            "Changes the reason you are filing Form 1040-X\"; \"Complete a new or corrected return\"; \"Across the "
            "top of the new or corrected return, write 'Amended.'\"; \"Attach the new or corrected return to the "
            "back of Form 1040-X.\" These steps are for paper filing only: an e-filed Form 1040-X that amends a "
            "Form 1040-NR is completed \"in its entirety\"."
        ))
    else:
        notes.append(
            "Switching between Form 1040 and Form 1040-NR (\"Use Form 1040-X if you should have filed Form 1040 "
            "instead of Form 1040-NR, or vice versa\")? Follow the paper steps under \"Resident and nonresident "
            "aliens\" (Form 1040-X instructions, p. 2) instead of the column model."
        )
    if corrected is None:
        notes.append(
            "attached_forms names no corrected return: list '1040', '1040-SR' or '1040-NR' there — a paper Form "
            "1040-X now needs the completed, updated return behind it."
        )
    if enclosing_check:
        assemble.append("Put the check or money order loose in the envelope — enclosed, not attached.")
    for statement in item.attached_statements:
        assemble.append(f"Attach the {statement} after the forms (supporting statements go last).")

    deadlines: list[str] = []
    if item.section_6013_election:
        # Pub 519 ch. 1, "Amended return": the choice can be made on a joint amended return.
        assemble.insert(0, _SECTION_6013_STATEMENT_STEP)
        assemble.insert(1, (
            "Making the §6013(g)/(h) choice on an amended return (Pub 519 ch. 1, Amended return): \"you can also make "
            "the choice by filing a joint amended return on Form 1040-X. Attach Form 1040 or 1040-SR and enter "
            "'Amended' across the top of the corrected return. If you make the choice with an amended return, you "
            "and your spouse must also amend any returns that you may have filed after the year for which you made "
            "the choice.\""
        ))
        sign.append(_SECTION_6013_SIGN_LINE)
        deadlines.append(
            "\"You must generally file the amended joint return within 3 years from the date you filed your original "
            "U.S. income tax return or 2 years from the date you paid your income tax for that year, whichever is "
            "later\" (Pub 519 ch. 1, Amended return)."
        )
        citations.append(_SECTION_6013_CITATION)
        citations.append(_PUB_519_CITATION)
    if item.dual_status:
        nr_return = corrected is not None and _is_nr_form(corrected)
        statement_form = "Form 1040" if nr_return else "Form 1040-NR"
        statement_part = "resident" if nr_return else "nonresident"
        return_form = f"Form {corrected}" if corrected else "updated return"
        marking = (
            'check its "Other" checkbox and write "Dual Status Return" on the entry line (Pub 519 (2025) p. 48; the '
            'instructions\' wording: write "Dual-Status Return" across its top)'
            if item.tax_year >= 2025 else 'write "Dual-Status Return" across its top'
        )
        assemble.insert(0, (
            f"The updated {return_form} behind the Form 1040-X is a dual-status return: {marking}, attach "
            f"{statement_form} as the DUAL-STATUS STATEMENT for the {statement_part} part of the year "
            f"{_dual_status_statement_marking(item.tax_year)}, and remember that a dual-status return "
            f"takes NO standard deduction (Pub 519 ch. 6; {_DUAL_STATUS_URL})."
        ))
        notes.insert(0, _DUAL_STATUS_AMENDED_BANNER)
        citations.append(_PUB_519_2025_P48)
        sign.append(
            f'The {statement_form} marked "Dual-Status Statement" is NOT signed separately; your signature covers the '
            f"whole filing."
        )
        citations.append(_DUAL_STATUS_CITATION)

    mail = [
        "\"File a separate Form 1040-X for each year you are amending\" (p. 2) — one envelope per year, never with "
        "another year's return.",
        "Send by USPS Certified Mail with Return Receipt (PS Form 3800) and ask for a postmark — that receipt is your "
        "proof of timely filing; the IRS won't otherwise confirm receipt.",
        "A private delivery service needs the street address at IRS.gov/PDSStreetAddresses, not the address above "
        "(Where To File, p. 12).",
    ]
    if mailing_address and "p.o. box" in mailing_address.lower():
        mail[2] = ("This is a P.O. Box address — it must go by USPS (private couriers like FedEx/UPS can't deliver to "
                   "a PO box); the Form W-7 instructions give the ITIN Operation's own street address for a private "
                   "delivery service.")
    records = [
        "Photograph every signed page before mailing.",
        "Keep the certified-mail receipt and tracking number, plus any payment confirmation.",
        "Keep a copy of the Form 1040-X, the updated return behind it and your RECONCILIATION.md for at least 3 years.",
        "Track it with Where's My Amended Return on IRS.gov: \"It can take up to 3 weeks from the date you mail it to "
        "show up in our system\"; \"allow 8 to 12 weeks for Form 1040-X to be processed. However, in some cases, "
        "processing could take up to 16 weeks\" (Tracking Your Amended Return, p. 5).",
    ]

    if refund:
        first, last, more = _amended_window(y, pack.deadlines if pack is not None else None, corrected)
        passed = ""
        if first < today.isoformat():
            passed = (f" That date ({first}) has passed: outside what is just named, the refund survives only if the "
                      "original was filed later or tax was paid within the last 2 years." if last >= today.isoformat() else
                      " That date has passed" + (", and so has the later one" if more else "") + ": the refund survives "
                      "only if the original was filed later or tax was paid within the last 2 years.")
        deadlines.append(
            "Refund claim window: \"Generally, for a credit or refund, you must file Form 1040-X within 3 years "
            "(including extensions) after the date you filed your original return or within 2 years after the date "
            "you paid the tax, whichever is later\" (When To File, p. 3). An original filed early or on time \"is "
            f"considered filed on the due date (generally April 15)\", so for it the 3 years run to "
            f"{first} (IRC 7503 moves a weekend or holiday end to the next business day); "
            f"an original filed later, or tax paid later, moves the date later." + more + passed
        )
        deadlines.append(
            "Filing limits due to lookback period: \"The amount of a credit or refund on your amended return is "
            "limited to the amount of tax paid within a specified period immediately preceding the filing of the "
            "claim for credit or refund.\" \"When a taxpayer files a claim within 3 years of filing the taxpayer's "
            "return, the lookback period is equal to 3 years plus the period of any 'extension' of time for filing "
            "the return. Otherwise, the lookback period is the 2 years immediately preceding the filing of the claim "
            "for credit or refund. Income tax withheld and estimated tax are considered paid on the due date of the "
            "return (generally April 15th for calendar-year taxpayers).\" (When To File, p. 3) For a claim filed after "
            "December 26, 2025, a postponement of the due date because of a federally declared disaster (or a qualified "
            "State-declared disaster, a significant fire, or terroristic or military action) counts as such an extension: "
            "\"the lookback period is equal to 3 years plus the period of that postponement\" (the same page)."
        )
    elif owes:
        deadlines.append(
            "The Form 1040-X When To File limit (3 years from filing, or 2 from paying) is for \"a credit or "
            "refund\"; on an amendment that adds tax, interest grows until the tax is paid, so file and pay soon."
        )
    if due and owes:
        citations.append(pack.deadlines.citation)

    return ReturnInstructions(
        form=item.form, jurisdiction="federal", tax_year=y, bottom_line=bottom, payment=payment,
        mailing_address=mailing_address, sign=sign, assemble=assemble, mail=mail, records=records,
        deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
    )


# A pack's check_payee is the payee as printed, often followed by the state's own words, in parentheses, on
# what to write on the check and what to enclose (Phase K JK5: the whole string used to land inside the quotes).
_PAYEE_THEN_DETAILS = re.compile(r"(?P<payee>[^()]{2,60}?) (?P<details>\(.*)", re.S)


# A sentence break, not an abbreviation such as "Dept. of", "N.C." or "R.I.".
_SENTENCE_BREAK = re.compile(r"[;:] |[a-z]{2}\. [A-Z]")
# An instruction, not a payee: "Make checks payable to the Comptroller", "Check payments are made through ...",
# "Pay by check to ..." (but "Mail Processing Unit" or "Paymaster" would still be names).
_NOT_A_PAYEE = re.compile(r"\bpayable\b|^(?:make|send|mail|pay)\s+(?:your\s+|the\s+|a\s+|all\s+)?(?:checks?|payments?|"
                          r"it|money)\b|^pay\s+by\b|^check\s+payments\b", re.I)
# The state's own words already say what to write on the check.
_MEMO_GUIDANCE = re.compile(r"\bwrite\b|\bmemo\b|notation|social security|\bSSN|\bI?TIN\b|identification number|"
                            r"account id|phone|on the check|on your check|on the payment", re.I)
# Several states ask for only the last four digits of the SSN (OH, OR, PA, ND, MD 2025 among them), so the fallback
# leaves room for that (Phase K JK5).
_GENERIC_MEMO = ("write the tax year, the form and your SSN on the check (only its last four digits where the state's "
                 "instructions ask for that)")


def _check_payment_line(check_payee: str, note: str | None = None) -> str:
    """The "By check" sentence for a state return: the payee alone in quotes, then the state's own details.

    When the state's words say nothing about what to write on the check, the generic memo line follows them.
    """
    text = " ".join(str(check_payee).split())
    memo = "" if _MEMO_GUIDANCE.search(f"{text} {note or ''}") else f" {_GENERIC_MEMO[0].upper()}{_GENERIC_MEMO[1:]}."
    m = _PAYEE_THEN_DETAILS.fullmatch(text)
    if m and not _SENTENCE_BREAK.search(m["payee"]) and not _NOT_A_PAYEE.search(m["payee"]):
        return _end(f"By check: make it payable to \"{m['payee']}\" {m['details']}") + memo
    if "(" not in text and len(text) <= 60 and not _SENTENCE_BREAK.search(text) and not _NOT_A_PAYEE.search(text):
        if note:  # WV: the booklet prints no payee line; the note quotes what it does say
            return _end(f"By check: make it payable to \"{text}\". {' '.join(str(note).split())}") + memo
        return f"By check: make it payable to \"{text}\"; {_GENERIC_MEMO}."
    # no payee to quote (MN prints none — the Payment Voucher System supplies it): the state's own words
    return _end(f"By check: {text}") + memo


def _end(sentence: str) -> str:
    """End a sentence with a period, unless it ends one already (also inside a closing parenthesis or quote)."""
    return sentence if sentence.endswith((".", ".)", ".'", '."', ".\u201d", ".\u2019", ".')")) else sentence + "."


# The assembly line a state return gets when its pack carries no ``assembly`` block.
_GENERIC_STATE_ASSEMBLE = "Print only the form pages (not instructions), single-sided; attach state copies of W-2/1099."


def _schedule_letter(name: str) -> str | None:
    """'Schedule A (Form 1040)', 'Sch. B', 'sched_b' -> 'A' / 'B'; 'Schedule 1-A' -> '1A'; not a schedule -> None.

    The whole designator is kept, so 'Schedule 1-A' and 'sched_a_nr' never read as Schedule A.
    """
    bare = re.sub(r"\(\s*form\s+1040[^)]*\)", "", name.translate(_DASHES), flags=re.IGNORECASE)
    head = re.sub(r"\s+form\s+1040(?:-[a-z]{2})?$", "", _form_number(bare), flags=re.IGNORECASE).strip()
    m = re.fullmatch(r"(?:schedule|sched|sch)\.?[\s_-]*([0-9a-z][0-9a-z_ -]*)", head, flags=re.IGNORECASE)
    return re.sub(r"[\s_-]", "", m[1]).upper() if m else None


def _federal_pack_keys(name: str) -> list[str]:
    """The federal form-pack keys an attached form's name could have ('8995' -> ['f8995', 'sched_8995'],
    'Schedule D' -> ['sched_d']), or [] when the name has neither shape (then nothing is said about a pack for it).

    A bare number is tried both ways because some schedules carry only a number ('8812' is Schedule 8812,
    pack ``sched_8812``): a form is called pack-less only when no candidate ships.
    """
    from taxfill_core.datadir import formpacks_dir

    raw = name.strip()
    federal = formpacks_dir() / "federal"
    if re.fullmatch(r"[a-z][a-z0-9_]*", raw) and federal.is_dir() and any(
        (year_dir / raw).is_dir() for year_dir in federal.iterdir()
    ):
        return [raw]  # already a pack key ('sched_a_nr', 'fw7')
    letter = _schedule_letter(name)
    if letter is not None:
        return [f"sched_{letter.lower()}"] if re.fullmatch(r"[0-9A-Z]{1,4}", letter) else []
    head = _form_number(name).replace(" ", "")
    m = re.fullmatch(r"[fF]?(\d{3,4}(?:-?[A-Za-z]{1,2})?)", head)
    if not m:
        return []
    number = m[1].replace("-", "").lower()
    return [f"f{number}", f"sched_{number}"]


def _unmapped_attachments(forms: list[str], year: int) -> list[str]:
    """The attached federal forms no federal form pack ships for in ``year``: fill_form can only have drafted them
    with form='unmapped', whose output is stamped and is not a filing copy."""
    from taxfill_core.datadir import formpacks_dir

    base = formpacks_dir() / "federal" / str(year)
    if not base.is_dir():
        return []
    out = []
    for name in forms:
        keys = _federal_pack_keys(name)
        if keys and not any((base / key / "pack.yaml").is_file() for key in keys):
            out.append(name)
    return out


def _federal_copy_lines(rule, item: FilingManifestItem, manifest: list[FilingManifestItem], code: str) -> list[str]:
    """The state's federal-copy question, answered from the federal return(s) of the same manifest (JW2b, P1-03).

    The federal item is matched on tax year and taxpayer, original returns only, of a form the rule names (CA: Form
    1040 or 1040-SR). Its attached forms, less those the question excepts, decide the answer; when it says Yes, the
    federal item's own attachment list is what goes behind the state return. No such item, or one listing no attached
    forms (the field is optional, so an empty list proves nothing): the question is printed for the filer to answer.
    """
    feds = [
        m for m in manifest
        if m.jurisdiction == "federal" and m.tax_year == item.tax_year and m.taxpayer == item.taxpayer
        and not _is_amended(m) and federal_form(m.form) in rule.federal_forms
    ]
    returns = " or ".join(f"Form {f}" for f in rule.federal_forms)
    notice = f'Form {item.form} itself says: "{rule.notice}" ' if rule.notice else ""
    asks = f'{notice}The {code} booklet asks: "{rule.question}"'
    if not feds:
        return [
            f"Federal return copy: {asks} No federal {returns} for {item.tax_year} is in this manifest, so this "
            f'checklist cannot answer it; answer it from your federal return. "{rule.if_no}" "{rule.if_yes}" '
            f"({rule.pinpoint})"
        ]
    excepted = {_schedule_letter(n) for n in rule.not_counted} - {None}
    attached = list(dict.fromkeys(f for fed in feds for f in fed.attached_forms))
    counted = [f for f in attached if _schedule_letter(f) not in excepted]
    federal = " and ".join(dict.fromkeys(_form_name(fed.form) for fed in feds))
    if not attached:
        # attached_forms is optional and defaults to []: an empty list is not a statement that nothing is attached
        # (JW2b fix round), so the question stays with the filer.
        return [
            f"Federal return copy: {asks} Your federal {federal} in this manifest lists no attached forms, so this "
            f"checklist cannot answer it; list them in its attached_forms, or answer it from your federal return. "
            f'"{rule.if_no}" "{rule.if_yes}" ({rule.pinpoint})'
        ]
    if not counted:
        return [
            f"Federal return copy: No. {asks} Your federal {federal} in this manifest lists only "
            f'{", ".join(map(_form_name, attached))}, so: "{rule.if_no}" ({rule.pinpoint})'
        ]
    lines = [
        f"Federal return copy: Yes. {asks} Your federal {federal} in this manifest lists "
        f'{", ".join(map(_form_name, counted))}, so: "{rule.if_yes}" Put behind your {code} schedules: {federal}, '
        f'{", ".join(map(_form_name, attached))}. ({rule.pinpoint})'
    ]
    drafts = _unmapped_attachments(attached, item.tax_year)
    if drafts:
        from taxfill_core.filler import UNMAPPED_STAMP

        lines.append(
            f"{', '.join(map(_form_name, drafts))}: no TaxFill form pack ships for {'it' if len(drafts) == 1 else 'them'} in "
            f'{item.tax_year}, so a copy drafted with form="unmapped" is stamped "{UNMAPPED_STAMP}" and is not '
            f"a filing copy: copy its values onto the official blank before attaching it, here and to the federal "
            f"return."
        )
    return lines


def _state_assembly(
    asm, item: FilingManifestItem, manifest: list[FilingManifestItem], code: str
) -> tuple[list[str], list[Citation]]:
    """The assemble list from a pack's cited ``assembly`` block (JW2b, P1-03), with the block's citations."""
    lines = ["Print only the form pages (not instructions), single-sided.", *asm.lines]
    if asm.federal_copy is not None:
        lines.extend(_federal_copy_lines(asm.federal_copy, item, manifest, code))
        if asm.federal_copy.exception:
            lines.append(f"Whether this applies is not in the manifest: {asm.federal_copy.exception}")
    return lines, [asm.citation, *asm.citations]


def _other_state_form(
    item: FilingManifestItem, code: str, kind: str, other: OtherReturn | None, ma: dict, enclosing_check: bool
) -> tuple[str | None, str, list[Citation]]:
    """(address, the sentence about it, citations) for a state form that is not the resident return.

    The knowledge pack holds one address, the resident return's. Another return of the state gets it only when that
    return's own paper for the year was read and prints the same one (``form_names.STATE_RETURNS``); its own address
    when the paper prints another (New Jersey's NJ-1040NR, D.C.'s D-40B, Kentucky's 740-NP-R); else none.
    """
    y = item.tax_year
    known = STATE_RETURNS.get(code)
    resident = f"{code} {known.label}" if known else f"the {code} resident return"
    site = _STATE_REVENUE_SITES.get(code)
    where = f" ({site})" if site else ""
    pack_address = ma.get("with_payment") if enclosing_check else ma.get("refund_or_no_payment")
    if kind == "unknown":
        return None, (
            f"No mailing address, signature or payment line is given for '{item.form}': it is not a {code} income tax "
            f"return this checklist knows, and the address on file is that of {resident}, which other {code} forms do "
            f"not share. Read the address on the form itself or in its instructions{where}. If it is that return, pass "
            f"its number alone."), []
    if kind == "unnumbered" or other is None:
        names = ", ".join(o.label for o in known.others) if known else ""
        return None, (
            f"'{item.form}' does not say which form it is, and a {code} nonresident or part-year resident may have to file "
            f"another form than {resident}: no mailing address is given. Pass the form's number ({names})."), []
    if other.last is not None and y > other.last:
        return None, (
            f"{code} {other.label} was last issued for {other.last}: no mailing address is given for {y}. Check on the "
            f"{code} revenue department's site{where} which return replaces it."), []
    paper = other.read.get(y)
    if paper is None:
        shown = (f" The address of {resident} is: {pack_address} — do not use it before you find it in the "
                 f"instructions of {other.label} too." if pack_address else "")
        return None, (
            f"No mailing address is given for {code} {other.label} ({y}): its own instructions were not read, and a "
            f"state's returns do not always share an address. Read it there{where}.{shown}"), []
    citation = Citation(source=f"{paper[0]} (read {paper[2] if len(paper) > 2 else '2026-12-23'})", url=paper[1])
    if other.address:
        return other.address, (
            f"Address: {code} {other.label} has its own, as {paper[0]} prints it; it is not the address of "
            f"{resident}."), [citation]
    if not pack_address:
        return None, f"The mailing address of {code} {other.label} is printed in {paper[0]}: {paper[1]}", [citation]
    return pack_address, (
        f"Address: {paper[0]} prints for {code} {other.label} the same address as {resident}."), [citation]


def _state_return(
    item: FilingManifestItem, knowledge_dir, manifest: list[FilingManifestItem] | None = None
) -> ReturnInstructions:
    """Last-mile checklist for a state return, from the state knowledge pack.

    Logistics figures carry the pack's verification caveat (some state data could
    not be independently re-confirmed); they are surfaced with a 'confirm at the
    DOR' note rather than presented as fully verified. A return of the form a
    pack's ``assembly`` block names (JW2b: California Form 540) gets its cited
    assembly steps, with the federal-copy rule answered from the federal item of
    ``manifest``; any other return (Form 540NR included) keeps the generic line.

    The pack's address is the resident return's. Which form the item is decides
    whether it is printed (``form_names.state_form``, ``_other_state_form``); a
    form that is no return of the state keeps only the due date and extension
    sentences.
    """
    state = item.jurisdiction.split("/", 1)[1] if "/" in item.jurisdiction else item.jurisdiction
    refund, owes = item.bottom_line > 0, item.bottom_line < 0
    bottom = (f"Refund of {_money(item.bottom_line)}" if refund
              else (f"You owe {_money(item.bottom_line)}." + (" Already paid." if item.paid_online else "")) if owes
              else "Balanced.")
    try:
        sk = load_state_knowledge(state, item.tax_year, knowledge_dir)
    except FileNotFoundError:
        from taxfill_core.statescope import _load_no_income_tax

        no_tax, _ = _load_no_income_tax(knowledge_dir)
        if state.upper() in no_tax:
            return ReturnInstructions(
                form=item.form, jurisdiction=item.jurisdiction, tax_year=item.tax_year, bottom_line=bottom,
                notes=[f"{state.upper()} levies no personal income tax — there is no state return to file or mail."],
            )
        return ReturnInstructions(
            form=item.form, jurisdiction=item.jurisdiction, tax_year=item.tax_year, bottom_line=bottom,
            notes=[f"No '{item.jurisdiction}' knowledge pack for {item.tax_year} yet — confirm where/how to "
                   f"file and the deadline at the state DOR (state support grows per dev plan section 6)."],
        )

    planning = state_planning_note(item.tax_year, knowledge_dir)
    if _is_amended(item):
        amended = _amended_state_return(item, sk, state)
        if planning:
            amended.notes.insert(0, planning)
        return amended
    enclosing_check = owes and not item.paid_online
    citations: list[Citation] = []
    payment, mailing_address, deadlines, notes = [], None, [], [planning] if planning else []
    code = state.upper()
    # Until 2026-12-23 every name got the resident return's checklist: Virginia's extension voucher 760IP, New Jersey's
    # NJ-630 and the nonresident NJ-1040NR, whose instructions print another box, among them.
    kind, other = state_form(code, item.form, getattr(sk, "forms", None))
    is_return = kind != "unknown"
    # A claim that only asks for a refund (D-40B, 740-NP-R) prints no due date and takes no payment.
    refund_only = other is not None and other.refund_only

    pay = getattr(sk, "payment", None) or {}
    if owes and item.paid_online:
        payment.append("Balance already paid — keep the confirmation; do not enclose a check.")
    elif owes and refund_only:
        notes.append(f"{code} {other.label} only claims a refund: it cannot carry the {_money(item.bottom_line)} owed in "
                     f"the manifest. Check which return this is.")
    elif owes and pay and is_return:
        if pay.get("web_pay_url"):
            payment.append(f"Pay online via {state.upper()} Web Pay: {pay['web_pay_url']} (no processor fee).")
        if pay.get("check_payee"):
            payment.append(_check_payment_line(pay["check_payee"], pay.get("check_payee_note")))

    ma = getattr(sk, "mailing_addresses", None) or {}
    if ma:
        mailing_address = ma.get("with_payment") if enclosing_check else ma.get("refund_or_no_payment")
    if kind != "resident":
        mailing_address, sentence, cites = _other_state_form(item, code, kind, other, ma, enclosing_check)
        notes.append(sentence)
        citations.extend(cites)
        if is_return and payment and not item.paid_online:
            notes.append(f"The payment lines are those of the {code} resident return's instructions: the voucher this form "
                         f"uses may have another name. Check it in this form's own instructions.")
    if ma and (kind == "resident" or (mailing_address and not other.address)):
        if ma.get("verification"):
            notes.append(f"Mailing address: {ma['verification']}")
        if ma.get("citation"):
            citations.append(Citation(**ma["citation"]))

    dl = getattr(sk, "deadlines", None) or {}
    if dl and refund_only:
        notes.append(f"{code} {other.label} prints no due date; the time limit for a refund claim is in the state's own "
                     f"rules.")
    elif dl:
        if dl.get("filing_due_date"):
            deadlines.append(f"Due {dl['filing_due_date']}." if is_return else
                             f"The {code} income tax return is due {dl['filing_due_date']}; an extension or payment form "
                             f"prints its own date.")
        if dl.get("automatic_extension"):
            deadlines.append(dl["automatic_extension"])
        if dl.get("verification"):
            notes.append(f"Deadlines: {dl['verification']}")
        if dl.get("citation"):
            citations.append(Citation(**dl["citation"]))

    if is_return and not sk.conforms_to_federal_treaties:
        # Conditional wording (the manifest doesn't carry treaty status, unlike
        # state_scope which gates this on the profile) — true and useful whether
        # or not this filer actually has a treaty position.
        notes.append(f"If any of your income was exempt from federal tax under a treaty: {state.upper()} does not "
                     f"conform to federal tax treaties, so that income is still taxable to {state.upper()} — do not "
                     f"carry the federal exclusion onto the state return.")

    if not is_return:
        return ReturnInstructions(
            form=item.form, jurisdiction=item.jurisdiction, tax_year=item.tax_year, bottom_line=bottom, payment=payment,
            deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
        )

    assemble = [_GENERIC_STATE_ASSEMBLE]
    # The block is one return's (CA: Form 540): another return of the state (540NR, 540 2EZ) keeps the generic line
    # until its own instructions are read. Form 540NR prints the opposite federal-copy rule (JW2b fix round).
    if sk.assembly is not None and kind == "resident" and state_form(code, sk.assembly.form)[0] == "resident":
        assemble, assembly_cites = _state_assembly(sk.assembly, item, manifest or [item], state.upper())
        citations.extend(assembly_cites)

    sign = ["Print the form pages, sign and date the return in ink."]
    if item.filing_jointly:
        sign.append("Joint return — BOTH spouses must sign.")
    return ReturnInstructions(
        form=item.form, jurisdiction=item.jurisdiction, tax_year=item.tax_year, bottom_line=bottom,
        payment=payment, mailing_address=mailing_address, sign=sign,
        assemble=assemble,
        mail=["Use a separate envelope from the federal return.",
              "Certified Mail with Return Receipt gives you proof of timely filing."],
        records=["Photograph the signed pages; keep a copy and the mailing receipt."],
        deadlines=deadlines, citations=citations, notes=notes,
    )


_IRS_STATE_SITES_CITATION = Citation(
    source="IRS — State government websites: every state's tax agency, the way to its amended-return instructions",
    url="https://www.irs.gov/businesses/small-businesses-self-employed/state-government-websites",
)


# Each income-tax jurisdiction's revenue department home page, for the pointer an amended state return gets when its pack
# carries no amended-return rules. Read 2026-10-16: each answered HTTP 200 with the department's name in its title, except
# tax.colorado.gov, www.mass.gov and tax.ri.gov, which refuse scripted requests and are the hosts their own packs cite.
# (A first cut took the host of the pack's primary citation, which for many states is a file CDN or a general portal;
# Ohio's resolved to a non-government site. Found by the JK27 re-verification.)
_STATE_REVENUE_SITES: dict[str, str] = {
    "AL": "https://www.revenue.alabama.gov/", "AZ": "https://azdor.gov/", "AR": "https://www.dfa.arkansas.gov/",
    "CA": "https://www.ftb.ca.gov/", "CO": "https://tax.colorado.gov/", "CT": "https://portal.ct.gov/drs",
    "DE": "https://revenue.delaware.gov/", "DC": "https://otr.cfo.dc.gov/", "GA": "https://dor.georgia.gov/",
    "HI": "https://tax.hawaii.gov/", "ID": "https://tax.idaho.gov/", "IL": "https://tax.illinois.gov/",
    "IN": "https://www.in.gov/dor/", "IA": "https://revenue.iowa.gov/", "KS": "https://www.ksrevenue.gov/",
    "KY": "https://revenue.ky.gov/", "LA": "https://revenue.louisiana.gov/", "ME": "https://www.maine.gov/revenue/",
    "MD": "https://www.marylandcomptroller.gov/",
    "MA": "https://www.mass.gov/orgs/massachusetts-department-of-revenue",
    "MI": "https://www.michigan.gov/treasury", "MN": "https://www.revenue.state.mn.us/", "MS": "https://www.dor.ms.gov/",
    "MO": "https://dor.mo.gov/", "MT": "https://revenue.mt.gov/", "NE": "https://revenue.nebraska.gov/",
    "NJ": "https://www.nj.gov/treasury/taxation/", "NM": "https://www.tax.newmexico.gov/", "NY": "https://www.tax.ny.gov/",
    "NC": "https://www.ncdor.gov/", "ND": "https://www.tax.nd.gov/", "OH": "https://tax.ohio.gov/",
    "OK": "https://oklahoma.gov/tax.html", "OR": "https://www.oregon.gov/dor/", "PA": "https://www.pa.gov/agencies/revenue",
    "RI": "https://tax.ri.gov/", "SC": "https://dor.sc.gov/", "UT": "https://tax.utah.gov/",
    "VT": "https://tax.vermont.gov/", "VA": "https://www.tax.virginia.gov/", "WV": "https://tax.wv.gov/",
    "WI": "https://www.revenue.wi.gov/",
}


def _amended_pointer_citations(code: str) -> list[Citation]:
    """Where to read a state's amended-return rules when its pack has none: its revenue department, and the IRS list
    of every state tax agency."""
    cites = []
    site = _STATE_REVENUE_SITES.get(code)
    if site:
        cites.append(Citation(source=f"{code} revenue department home page (read 2026-10-16)", url=site))
    cites.append(_IRS_STATE_SITES_CITATION)
    return cites


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(v) for v in value]


def _amended_state_return(item: FilingManifestItem, sk, state: str) -> ReturnInstructions:
    """A state AMENDED return (Phase K JK27): the pack's ``amended_return`` block, or a pointer to the DOR.

    The block (an open extra on the state pack) carries ``form``, the address (``mailing_address``, or
    ``with_payment`` / ``refund_or_no_payment`` where the state splits them), and lists ``payment``, ``assemble``,
    ``timing``, ``mail`` and ``notes``, each quoting its source, plus ``citation`` / ``citations``. Before JK27 a
    Georgia Form 500X balance due got the Form 500 payment address (PO Box 740399), the original return's due date
    and the Form 525-TV voucher, with the 500X box (PO Box 740318) only inside that address string.
    """
    code = state.upper()
    y = item.tax_year
    owes, refund = item.bottom_line < 0, item.bottom_line > 0
    enclosing_check = owes and not item.paid_online
    am = getattr(sk, "amended_return", None) or {}
    form = am.get("form") or _form_name(item.form)
    if refund:
        bottom = f"Amended {code} {y} return ({form}): a further refund of {_money(item.bottom_line)}."
    elif owes:
        bottom = f"Amended {code} {y} return ({form}): you owe {_money(item.bottom_line)} more." + (
            " Already paid." if item.paid_online else "")
    else:
        bottom = f"Amended {code} {y} return ({form}): no change in the amount owed or refunded."

    citations: list[Citation] = []
    payment: list[str] = []
    deadlines: list[str] = []
    notes: list[str] = []
    assemble: list[str] = []
    mailing_address = None
    mail = ["Use a separate envelope from the federal return.",
            "Certified Mail with Return Receipt gives you proof of timely filing."]
    if am:
        mailing_address = (am.get("with_payment") if enclosing_check else am.get("refund_or_no_payment")) or am.get(
            "mailing_address")
        if owes and item.paid_online:
            payment.append("Balance already paid — keep the confirmation; do not enclose a check.")
        elif owes:
            payment.extend(_as_list(am.get("payment")))
        assemble.extend(_as_list(am.get("assemble")))
        deadlines.extend(_as_list(am.get("timing")))
        if am.get("mail"):
            # The state's own mailing advice replaces the generic certified-mail line (Georgia: certified mail "may
            # delay processing your return").
            mail = ["Use a separate envelope from the federal return.", *_as_list(am.get("mail"))]
        notes.extend(_as_list(am.get("notes")))
        for raw in [am.get("citation"), *(am.get("citations") or [])]:
            if isinstance(raw, dict):
                citations.append(Citation(**raw))
    else:
        site = _STATE_REVENUE_SITES.get(code)
        where = f" on the {code} revenue department's site ({site})" if site else ""
        notes.append(
            f"This is an amended {code} return, and the {code} {y} knowledge pack carries no amended-return rules, so "
            f"this checklist gives no mailing address, payment method or deadline. Read them in the {code} "
            f"instructions for amended returns{where} before mailing; do not reuse the original return's address, "
            f"voucher or due date without checking them there."
        )
        citations.extend(_amended_pointer_citations(code))
    if not assemble:
        assemble.append("Print only the form pages (not instructions), single-sided, with the schedules and "
                        "documents the amended form asks for.")

    sign = ["Print the form pages, sign and date the amended return in ink."]
    if item.filing_jointly:
        sign.append("Joint return — BOTH spouses must sign.")
    return ReturnInstructions(
        form=item.form, jurisdiction=item.jurisdiction, tax_year=y, bottom_line=bottom, payment=payment,
        mailing_address=mailing_address, sign=sign, assemble=assemble, mail=mail,
        records=["Photograph the signed pages; keep a copy and the mailing receipt."],
        deadlines=deadlines, citations=_dedupe_citations(citations), notes=notes,
    )


# The disclaimer every filer-facing output carries — file_and_pay here, filing_summary's label and the
# fill_form tool (Phase K JK5): docs/dev/ACCEPTANCE.md checks all three parts — a review draft, not tax
# advice, paper filing only.
DRAFT_NOTICE = (
    "This is a review draft, not tax advice — you are the filer: review every number, then sign and mail "
    "it yourself. TaxFill prepares returns for paper filing only; it does not e-file."
)


def file_and_pay(
    manifest: list[FilingManifestItem],
    *,
    knowledge_dir: str | Path | None = None,
    today: date | None = None,
) -> FilingInstructions:
    """Build the per-return last-mile checklist for a finished filing.

    Args:
        manifest: one :class:`FilingManifestItem` per finished return.
        knowledge_dir: override the knowledge directory (installed-wheel use).
        today: the date the checklist is for (default: today). It decides whether an amended year can still be
            e-filed and whether a refund-claim window has passed (Phase K JK27).

    Returns:
        :class:`FilingInstructions` with a :class:`ReturnInstructions` per item.
        Federal and supported-state items are resolved from the cited knowledge
        pack (state logistics carry a 'confirm at the DOR' caveat where the data
        could not be independently re-verified); an unsupported state returns a
        note to confirm at the state DOR.

    Raises:
        ValueError: an empty manifest.
    """
    if not manifest:
        raise ValueError("file_and_pay needs at least one return in the manifest")

    returns: list[ReturnInstructions] = []
    for item in manifest:
        conflict = _return_year_conflict(item)
        if conflict:
            returns.append(_two_years_checklist(item, conflict))
        elif item.jurisdiction == "federal":
            made = _federal_return(item, knowledge_dir, today)
            returns.append(made.model_copy(update={"notes": [*_edition_note(item), *made.notes]}))
        else:
            returns.append(_state_return(item, knowledge_dir, manifest))

    overall: list[str] = [DRAFT_NOTICE]
    if len(manifest) > 1:
        overall.append("Mail each return in its OWN envelope, even if they go to the same address.")
    return FilingInstructions(returns=returns, overall_notes=overall)
