"""Which form a name in a filing manifest stands for.

``file_and_pay`` and ``filing_summary`` give each form its own address, dates and words, so both must know which form an
item is. They read its name here, against explicit lists. A name on no list is an unknown form: it gets no address and a
sentence that says so, never the answer of another form.

Until 2026-12-23 the federal branch treated every name it did not know as a Form 1040 ('4868', '1040-ES', '2350' and
even 'Hello' got the Form 1040 address of the state), and the state branch gave every name the address of the state's
resident return ('760IP' in Virginia, 'NJ-630' and 'NJ-1040NR' in New Jersey, whose own papers print other addresses).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Literal, NamedTuple

__all__ = ["DASHES", "OtherReturn", "STATE_RETURNS", "StateReturns", "federal_form", "named_years", "state_form"]

# Unicode hyphens and dashes a pasted form name may carry ("1040‑X", "1040–X").
DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-")
_YEAR = re.compile(r"(?<![0-9a-z])(?:ty)?((?:19|20)\d\d)(?![0-9a-z])")


def _plain(name: str) -> str:
    """The name in lower case with plain hyphens, without a revision date ('(Rev. December 2025)') or a '.pdf'."""
    text = unicodedata.normalize("NFKC", str(name)).translate(DASHES).casefold()
    text = re.sub(r"\(\s*rev\b[^)]*\)|\.pdf\b", " ", text)
    return re.sub(r"\bu\.\s?s\.", " us ", text)


def named_years(name: str) -> tuple[int, ...]:
    """The years a form name carries: '1040-ES (2026)' -> (2026,)."""
    return tuple(int(y) for y in _YEAR.findall(_plain(name)))


def _words(name: str) -> list[str]:
    """The words of a form name, without years: 'Form 1040-NR (2025)' -> ['form', '1040nr']. A hyphen joins ('part-year'
    -> 'partyear'), and the 'form' or 'f' glued to a number goes ('f1040nr', 'form540' -> '1040nr', '540')."""
    raw = re.split(r"[\s,;:/()\[\]_+&\"'#]+", _YEAR.sub(" ", _plain(name)))
    words = [w.replace("-", "").strip(".") for w in raw]
    return [re.sub(r"^(?:form|f)(?=\d|w7$)", "", w) for w in words if w]


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


# ── Federal forms ─────────────────────────────────────────────────────────────


class _FederalForm(NamedTuple):
    form: str
    # What is left of the name without the words below.
    keys: frozenset[str]
    # The words that may stand beside the number: the form's printed title and what a filer adds to it. Any other word
    # makes the name unknown ('1040 extension', '1040 Schedule C', '1040 nonresident').
    words: frozenset[str]


_ANY_WORDS = _set("form forms irs federal us usa the tax year number no for")
_RETURN_WORDS = _ANY_WORDS | _set(
    "individual income return returns original annual joint jointly single married filing separately separate head of "
    "household mfj mfs hoh qss and or with schedules attachments")
_VOUCHER_WORDS = _ANY_WORDS | _set(
    "estimated individual individuals income payment payments voucher vouchers quarter quarterly quarters of with and "
    "q1 q2 q3 q4 1 2 3 4 1st 2nd 3rd 4th first second third fourth january april june september jan apr jun sept sep")
_FEDERAL_FORMS = (
    _FederalForm("1040", _set("1040 10401040sr 1040sr1040"), _RETURN_WORDS | _set("resident alien aliens citizen")),
    _FederalForm("1040-SR", _set("1040sr"), _RETURN_WORDS | _set("senior seniors")),
    _FederalForm("1040-NR", _set("1040nr 1040nrez"),
                 _RETURN_WORDS | _set("nonresident alien aliens certain dependents")),
    _FederalForm("1040-X", _set("1040x"), _RETURN_WORDS | _set("amended amendment")),
    _FederalForm("843", _set("843"), _ANY_WORDS | _set("claim refund and request abatement of fica")),
    _FederalForm("8843", _set("8843"), _ANY_WORDS | _set(
        "statement exempt individual individuals and with a medical condition standalone")),
    _FederalForm("W-7", _set("w7"), _ANY_WORDS | _set("application individual taxpayer identification itin")),
    # With the return it extends behind it: '4868 (1040-NR)'. A return named first ('1040-NR, 4868') may be a second form
    # of the same item, so that name is unknown.
    _FederalForm("4868", _set("4868 48681040 48681040sr 48681040nr 48681040ss"), _ANY_WORDS | _set(
        "application automatic extension of time to file individual income return request 6 6month six sixmonth "
        "month months")),
    _FederalForm("1040-ES", _set("1040es"), _VOUCHER_WORDS),
    # The IRS file is f1040esn.pdf.
    _FederalForm("1040-ES (NR)", _set("1040esnr 1040esn"), _VOUCHER_WORDS | _set("nonresident alien aliens")),
)


def federal_form(name: str) -> str | None:
    """The federal form a name stands for, as the IRS writes its number, or None for a name on no list.

    'form 1040 ', 'F1040', '1040 (2025)', '1040SR', 'U.S. 1040-X', 'f1040es', 'W7' are known; '1040-V', '1040-SS',
    '1040 Schedule C', '2350' and 'Hello' are not. Form 1040-NR-EZ (last issued for 2019) counts as Form 1040-NR.
    """
    words = _words(name)
    for known in _FEDERAL_FORMS:
        if "".join(w for w in words if w not in known.words) in known.keys:
            return known.form
    return None


# ── State returns ─────────────────────────────────────────────────────────────
# A state's knowledge pack holds one mailing address, that of its resident return. This table says which names stand
# for that return, which other returns the state has, and what their own papers print. Every address on a cited page was
# read on the day its entry has. Where the papers print another address than the resident return's, that address is here; where no
# paper could be read for a year, `read` has no entry and the checklist says so.


class OtherReturn(NamedTuple):
    """A return of a state beside its resident return."""

    label: str
    keys: frozenset[str]
    # tax year -> (the paper and page that print its address, link, and the day it was read when not 2026-12-23)
    read: dict[int, tuple[str, str] | tuple[str, str, str]] = {}
    address: str | None = None             # its own address; None: the papers read print the resident return's
    refund_only: bool = False              # it only asks for a refund, and prints no due date
    last: int | None = None                # the last tax year it was issued for


class StateReturns(NamedTuple):
    state: str
    label: str                  # the resident return, whose address the knowledge pack holds
    keys: frozenset[str]        # without the state's code in front ('il1040' and 'IL-1040' are read as '1040')
    one_form: bool = False      # nonresidents and part-year residents file the same form
    others: tuple[OtherReturn, ...] = ()


def _by_year(paper: str, links: dict[int, str]) -> dict[int, tuple[str, str]]:
    return {year: (paper.format(year=year), link) for year, link in links.items()}


_LATER = "2026-12-27"
_IN = "https://forms.in.gov/Download.aspx?id="
_MD_2024 = "https://www.marylandcomptroller.gov/content/dam/mdcomp/tax/forms/2024/"
_RI = "https://tax.ri.gov/sites/g/files/xkgbur541/files/"
_AZ = "https://azdor.gov/sites/default/files/document/FORMS_INDIVIDUAL_"
_AZ_2023 = "https://azdor.gov/sites/default/files/2023-12/FORMS_INDIVIDUAL_2023_"
_VA = "https://www.tax.virginia.gov/sites/default/files/vatax-pdf/"
_MO_INSTRUCTIONS = "https://dor.mo.gov/forms/MO-1040A%20Instructions_"
_OK = "https://oklahoma.gov/content/dam/ok/en/tax/documents/forms/individuals/past-year/"
_OR = "https://www.oregon.gov/dor/forms/FormsPubs/form-or-40-n_or-40-p-inst_101-048-1_"
_GA_ADDRESSES = "https://dor.georgia.gov/mailing-address-individualfiduciary-income-tax"
_OREGON_READ = {
    2023: ("2023 Form OR-40-N and Form OR-40-P Instructions, p. 33", _OR + "2023.pdf"),
    2024: ("2024 Form OR-40-N and Form OR-40-P Instructions, p. 31", _OR + "2024.pdf"),
    2025: ("2025 Form OR-40-N and Form OR-40-P Instructions, p. 35", _OR + "2025.pdf"),
}

STATE_RETURNS: dict[str, StateReturns] = {
    "AL": StateReturns("Alabama", "Form 40", _set("40"), others=(
        OtherReturn("Form 40NR", _set("40nr"), _by_year("{year} Form 40NR booklet, p. 11", {
            2023: "https://www.revenue.alabama.gov/wp-content/uploads/2024/04/23f40nrbk.pdf",
            2024: "https://www.revenue.alabama.gov/wp-content/uploads/2025/01/24f40nrbk.pdf",
            2025: "https://www.revenue.alabama.gov/wp-content/uploads/2026/01/25f40nrbk.pdf"})),
        OtherReturn("Form 40A", _set("40a"), _by_year("{year} Form 40A booklet, p. 10", {
            2023: "https://www.revenue.alabama.gov/wp-content/uploads/2024/01/23f40abk.pdf",
            2024: "https://www.revenue.alabama.gov/wp-content/uploads/2025/01/24f40abk.pdf",
            2025: "https://www.revenue.alabama.gov/wp-content/uploads/2026/01/25f40abk.pdf"})),
    )),
    "AR": StateReturns("Arkansas", "Form AR1000F", _set("1000f"), others=(
        OtherReturn("Form AR1000NR", _set("1000nr"), _by_year("{year} AR1000F and AR1000NR Instructions, p. 4", {
            y: f"https://www.dfa.arkansas.gov/wp-content/uploads/{y}_AR1000F_and_AR1000NR_Instructions.pdf"
            for y in (2023, 2024, 2025)})),
    )),
    "AZ": StateReturns("Arizona", "Form 140", _set("140"), others=(
        OtherReturn("Form 140NR", _set("140nr"), {
            2023: ("2023 Form 140NR, p. 2", _AZ_2023 + "140NR_f.pdf"),
            2024: ("2024 Form 140NR instructions, p. 27", _AZ + "2024_140NRi.pdf"),
            2025: ("2025 Form 140NR instructions, p. 27", _AZ + "2025_140NRi.pdf"),
            2026: ("2026 Form 140NR instructions, p. 27", _AZ + "2026_140NR_i.pdf")}),
        OtherReturn("Form 140PY", _set("140py"), {
            2023: ("2023 Form 140PY, p. 2", _AZ_2023 + "140PY_f.pdf"),
            2024: ("2024 Form 140PY instructions, p. 33", _AZ + "2024_140PYi.pdf"),
            2025: ("2025 Form 140PY instructions, p. 33", _AZ + "2025_140PYi.pdf"),
            2026: ("2026 Form 140PY instructions, p. 33", _AZ + "2026_140PY_i.pdf")}),
        OtherReturn("Form 140A", _set("140a"), {
            2023: ("2023 Form 140A, p. 2", _AZ_2023 + "140A_f.pdf"),
            2024: ("2024 Form 140A instructions, p. 14", _AZ + "2024_140Ai.pdf"),
            2025: ("2025 Form 140A instructions, p. 14", _AZ + "2025_140Ai.pdf")}),
        OtherReturn("Form 140EZ", _set("140ez"), {
            2023: ("2023 Form 140EZ, p. 1", _AZ_2023 + "140EZ_f.pdf"),
            2024: ("2024 Form 140EZ instructions, p. 8", _AZ + "2024_140EZi.pdf"),
            2025: ("2025 Form 140EZ instructions, p. 8", _AZ + "2025_140EZi.pdf")}),
    )),
    "CA": StateReturns("California", "Form 540", _set("540"), others=(
        OtherReturn("Form 540NR", _set("540nr"), {
            2023: ("2023 Form 540NR, Side 5", "https://www.ftb.ca.gov/forms/2023/2023-540nr.pdf"),
            2024: ("2024 Form 540NR, Side 5", "https://www.ftb.ca.gov/forms/2024/2024-540nr.pdf"),
            2025: ("2025 Form 540NR booklet, p. 22", "https://www.ftb.ca.gov/forms/2025/2025-540nr-booklet.pdf")}),
        OtherReturn("Form 540 2EZ", _set("5402ez"), _by_year("{year} Form 540 2EZ booklet, p. 12", {
            y: f"https://www.ftb.ca.gov/forms/{y}/{y}-540-2ez-booklet.pdf" for y in (2023, 2024, 2025)})),
    )),
    # The DR 0104EZ is on tax.colorado.gov, which refuses scripted requests.
    "CO": StateReturns("Colorado", "Form DR 0104", _set("dr0104 0104 dr104 104"), one_form=True, others=(
        OtherReturn("Form DR 0104EZ", _set("dr0104ez 0104ez dr104ez 104ez")),
    )),
    "CT": StateReturns("Connecticut", "Form CT-1040", _set("1040"), others=(
        OtherReturn("Form CT-1040NR/PY", _set("1040nrpy 1040nr"), _by_year("{year} Form CT-1040NR/PY, p. 4", {
            y: f"https://portal.ct.gov/-/media/drs/forms/{y}/income/ct-1040nrpy_12{y % 100}.pdf"
            for y in (2023, 2024, 2025)})),
    )),
    "DC": StateReturns("the District of Columbia", "Form D-40", _set("d40"), others=(
        OtherReturn("Form D-40B", _set("d40b"), _by_year("{year} Form D-40B, p. 2, \"Where to send a Form D-40B?\"", {
            y: f"https://otr.cfo.dc.gov/sites/default/files/dc/sites/otr/publication/attachments/{name}.pdf"
            for y, name in ((2023, "2023_D40B_0002_012324"), (2024, "2024_D40B_121824"), (2025, "2025_D40B_Form_012026"))
        }), address="Office of Tax and Revenue, PO Box 96147, Washington, DC 20090-6147", refund_only=True),
    )),
    # revenuefiles.delaware.gov refused the 2024 and 2025 PIT-NON.
    "DE": StateReturns("Delaware", "Form PIT-RES", _set("pitres 20001"), others=(
        OtherReturn("Form PIT-NON", _set("pitnon 20002"), {
            2023: ("2023 Form PIT-NON, p. 1",
                   "https://revenuefiles.delaware.gov/2023/PIT-NON_2023-01_PaperInteractive.pdf")}),
    )),
    "GA": StateReturns("Georgia", "Form 500", _set("500"), one_form=True, others=(
        OtherReturn("Form 500-EZ", _set("500ez"), dict.fromkeys(
            (2023, 2024), ("Georgia Department of Revenue, Mailing Address, \"500 and 500 EZ\"", _GA_ADDRESSES)),
            last=2024),
    )),
    "HI": StateReturns("Hawaii", "Form N-11", _set("n11"), others=(
        OtherReturn("Form N-15", _set("n15"), _by_year("{year} Form N-15 instructions, p. 6", {
            y: f"https://files.hawaii.gov/tax/forms/{y}/n15ins.pdf" for y in (2023, 2024, 2025)})),
    )),
    "IA": StateReturns("Iowa", "Form IA 1040", _set("1040"), one_form=True),
    "ID": StateReturns("Idaho", "Form 40", _set("40"), others=(
        OtherReturn("Form 43", _set("43"), {
            2023: ("2023 Idaho individual income tax instructions, pp. 3 and 4",
                   "https://tax.idaho.gov/wp-content/uploads/forms/EIN00046/EIN00046_11-06-2023.pdf", _LATER),
            2024: ("2024 Idaho individual income tax instructions, p. 5",
                   "https://tax.idaho.gov/wp-content/uploads/forms/EIN00046/EIN00046_10-23-2024.pdf"),
            2025: ("2025 Idaho individual income tax instructions, p. 5",
                   "https://tax.idaho.gov/wp-content/uploads/forms/EIN00046/EIN00046_03-02-2026.pdf")}),
    )),
    "IL": StateReturns("Illinois", "Form IL-1040", _set("1040"), one_form=True),
    "IN": StateReturns("Indiana", "Form IT-40", _set("it40"), others=(
        OtherReturn("Form IT-40PNR", _set("it40pnr"), {
            2023: ("2023 Form IT-40PNR booklet, p. 13", _IN + "15796", _LATER),
            2024: ("2024 Form IT-40PNR booklet, p. 13", _IN + "16380", _LATER),
            2025: ("2025 Form IT-40PNR booklet, p. 13", "https://forms.in.gov/Download.aspx?id=16921")}),
        OtherReturn("Form IT-40RNR", _set("it40rnr"), {
            2023: ("2023 Form IT-40RNR, p. 2", _IN + "15800", _LATER),
            2024: ("2024 Form IT-40RNR, p. 2", _IN + "16348", _LATER),
            2025: ("2025 Form IT-40RNR, p. 2", "https://forms.in.gov/Download.aspx?id=16925")}),
    )),
    "KS": StateReturns("Kansas", "Form K-40", _set("k40"), one_form=True),
    "KY": StateReturns("Kentucky", "Form 740", _set("740"), others=(
        OtherReturn("Form 740-NP", _set("740np"), _by_year("{year} Form 740-NP, p. 3", {
            2023: "https://revenue.ky.gov/Forms/Form%20740-NP%202023.pdf",
            2024: "https://revenue.ky.gov/Forms/740-NP%20(2024).pdf",
            2025: "https://revenue.ky.gov/Forms/25_42A740-NP.pdf"})),
        OtherReturn("Form 740-NP-R", _set("740npr"), {
            2023: ("2023 Form 740-NP-R, p. 1", "https://revenue.ky.gov/Forms/Form%20740-NPR%202023.pdf", _LATER),
            **_by_year("{year} Form 740-NP-R, p. 1", {
                y: f"https://revenue.ky.gov/Forms/740-NP-R%20({y}).pdf" for y in (2024, 2025)})},
            address="Kentucky Department of Revenue, Frankfort, KY 40620-0012", refund_only=True),
        # "2018 Kentucky Income Tax Changes" (Department of Revenue, November 13, 2018): forms changes: "Eliminated Form 740-EZ".
        OtherReturn("Form 740-EZ", _set("740ez"), last=2017),
    )),
    "LA": StateReturns("Louisiana", "Form IT-540", _set("it540"), others=(
        OtherReturn("Form IT-540B", _set("it540b"), {
            2023: ("2023 Form IT-540B instructions, p. 3",
                   "https://dam.ldr.la.gov/taxforms/IT540Bi(2023).pdf", _LATER),
            2024: ("2024 Form IT-540B instructions, p. 3",
                   "https://dam.ldr.la.gov/taxforms/IT540Bi-2024-D10.pdf", _LATER),
            2025: ("2025 Form IT-540B instructions, p. 3",
                   "https://dam.ldr.la.gov/taxforms/IT540Bi-2025-Revised-7-26.pdf")}),
    )),
    # www.mass.gov refuses scripted requests.
    "MA": StateReturns("Massachusetts", "Form 1", _set("1"), others=(
        OtherReturn("Form 1-NR/PY", _set("1nrpy 1nr")),
    )),
    "MD": StateReturns("Maryland", "Form 502", _set("502"), others=(
        OtherReturn("Form 505", _set("505"), {
            2023: ("2023 Form 505, p. 4", "https://www.marylandtaxes.gov/forms/23_forms/505.pdf"),
            2024: ("2024 Form 505, p. 4", _MD_2024 + "505.pdf", _LATER),
            2025: ("2025 Maryland nonresident tax booklet, p. 15",
                   "https://www.marylandcomptroller.gov/content/dam/mdcomp/tax/instructions/2025/"
                   "nonresident-booklet.pdf")}),
        OtherReturn("Form 515", _set("515"), {
            2023: ("2023 Form 515 and instructions, PDF page 13",
                   "https://www.marylandtaxes.gov/forms/23_forms/515.pdf"),
            2024: ("2024 Form 515 and instructions, PDF page 13", _MD_2024 + "515.pdf", _LATER),
            2025: ("2025 Form 515 and instructions, PDF page 14",
                   "https://www.marylandcomptroller.gov/content/dam/mdcomp/tax/forms/2025/515.pdf")}),
    )),
    "ME": StateReturns("Maine", "Form 1040ME", _set("1040me 1040"), one_form=True),
    "MI": StateReturns("Michigan", "Form MI-1040", _set("1040"), one_form=True),
    "MN": StateReturns("Minnesota", "Form M1", _set("m1"), one_form=True),
    "MO": StateReturns("Missouri", "Form MO-1040", _set("1040"), one_form=True, others=(
        OtherReturn("Form MO-1040A", _set("1040a"), _by_year("{year} Form MO-1040A instructions, p. 4", {
            y: f"{_MO_INSTRUCTIONS}{y}.pdf" for y in (2023, 2024, 2025)})),
    )),
    "MS": StateReturns("Mississippi", "Form 80-105", _set("80105"), others=(
        OtherReturn("Form 80-205", _set("80205"), _by_year("{year} Form 80-205, p. 3", {
            2023: "https://www.dor.ms.gov/sites/default/files/tax-forms/individual/80205238.pdf",
            2024: "https://www.dor.ms.gov/sites/default/files/tax-forms/individual/80205248.pdf",
            2025: "https://www.dor.ms.gov/sites/default/files/tax-forms/individual/80205258%201.pdf"})),
    )),
    "MT": StateReturns("Montana", "Form 2", _set("2"), one_form=True),
    "NC": StateReturns("North Carolina", "Form D-400", _set("d400"), one_form=True),
    "ND": StateReturns("North Dakota", "Form ND-1", _set("1"), one_form=True, others=(
        OtherReturn("Form ND-EZ", _set("ez"), {
            2023: ("2023 Form ND-EZ, p. 1", "https://www.tax.nd.gov/sites/www/files/documents/forms/individual/"
                                            "2023-iit/form-nd-ez-2023.pdf")}),
    )),
    "NE": StateReturns("Nebraska", "Form 1040N", _set("1040n 1040"), one_form=True),
    "NJ": StateReturns("New Jersey", "Form NJ-1040", _set("1040"), others=(
        OtherReturn("Form NJ-1040NR", _set("1040nr"), {
            2023: ("2023 Form NJ-1040NR instructions, p. 31",
                   "https://www.nj.gov/treasury/taxation/pdf/other_forms/tgi-ee/2023/1040nri.pdf"),
            2024: ("2024 Form NJ-1040NR instructions, p. 31",
                   "https://www.nj.gov/treasury/taxation/pdf/other_forms/tgi-ee/2024/1040nri.pdf"),
            2025: ("2025 Form NJ-1040NR instructions, p. 32",
                   "https://www.nj.gov/treasury/taxation/pdf/other_forms/tgi-ee/2025/1040nri.pdf"),
            2026: ("2026 Form NJ-1040NR instructions, p. 32",
                   "https://www.nj.gov/treasury/taxation/pdf/current/1040nri.pdf"),
        }, address="State of New Jersey, Division of Taxation, Revenue Processing Center, PO Box 244, "
                   "Trenton NJ 08646-0244"),
    )),
    "NM": StateReturns("New Mexico", "Form PIT-1", _set("pit1"), one_form=True),
    "NY": StateReturns("New York", "Form IT-201", _set("it201"), others=(
        OtherReturn("Form IT-203", _set("it203"), {
            2023: ("2023 Form IT-203 instructions, \"Where to file\"",
                   "https://www.tax.ny.gov/forms/html-instructions/2023/it/it203i-2023.htm"),
            2024: ("2024 Form IT-203 instructions, p. 31", "https://www.tax.ny.gov/pdf/2024/inc/it203i_2024.pdf"),
            2025: ("2025 Form IT-203 instructions, p. 31", "https://www.tax.ny.gov/pdf/2025/inc/it203i_2025.pdf")}),
    )),
    "OH": StateReturns("Ohio", "Form IT 1040", _set("it1040 1040"), one_form=True),
    "OK": StateReturns("Oklahoma", "Form 511", _set("511"), others=(
        OtherReturn("Form 511-NR", _set("511nr"), _by_year("{year} Form 511-NR packet, p. 29", {
            y: f"{_OK}{y}/511-NR-Pkt-{y}.pdf" for y in (2023, 2024, 2025)})),
    )),
    "OR": StateReturns("Oregon", "Form OR-40", _set("40"), others=(
        OtherReturn("Form OR-40-N", _set("40n"), _OREGON_READ),
        OtherReturn("Form OR-40-P", _set("40p"), _OREGON_READ),
    )),
    "PA": StateReturns("Pennsylvania", "Form PA-40", _set("40"), one_form=True),
    "RI": StateReturns("Rhode Island", "Form RI-1040", _set("1040"), others=(
        OtherReturn("Form RI-1040NR", _set("1040nr"), {
            2023: ("2023 Form RI-1040NR instructions, p. I-2", _RI + "2023-12/2023%20NR%20Instructions.pdf", _LATER),
            2024: ("2024 Form RI-1040NR instructions, p. I-2",
                   _RI + "2024-12/2024%20NR%20Instructions%20-%20Updated%2012092024.pdf", _LATER),
            2025: ("2025 Form RI-1040NR instructions, p. I-2",
                   "https://tax.ri.gov/sites/g/files/xkgbur541/files/2025-12/"
                   "2025%201040NR%20Instructions%20122025.pdf")}),
    )),
    "SC": StateReturns("South Carolina", "Form SC1040", _set("1040"), one_form=True),
    "UT": StateReturns("Utah", "Form TC-40", _set("tc40"), one_form=True),
    "VA": StateReturns("Virginia", "Form 760", _set("760"), others=(
        OtherReturn("Form 763", _set("763"), {
            2023: ("2023 Form 763 instructions, PDF pages 51 and 52", _VA + "2023-763-instructions.pdf"),
            2024: ("2024 Form 763 instructions, PDF pages 51 and 52", _VA + "2024-763-instructions.pdf"),
            2025: ("2025 Form 763 instructions, PDF pages 43 and 44", _VA + "2025-763-instructions.pdf"),
            2026: ("2026 Form 763 instructions, PDF pages 45 and 46", _VA + "2026-763-instructions.pdf")}),
        OtherReturn("Form 760PY", _set("760py"), {
            2023: ("2023 Form 760PY instructions, PDF pages 55 and 56",
                   "https://www.tax.virginia.gov/sites/default/files/taxforms/individual-income-tax/2023/"
                   "760py-instructions-2023.pdf"),
            2024: ("2024 Form 760PY instructions, PDF pages 55 and 56", _VA + "2024-760py-instructions.pdf"),
            2025: ("2025 Form 760PY instructions, PDF pages 47 and 48", _VA + "2025-760py-instructions.pdf"),
            2026: ("2026 Form 760PY instructions, PDF pages 49 and 50", _VA + "2026-760py-instructions.pdf")}),
    )),
    "VT": StateReturns("Vermont", "Form IN-111", _set("in111"), one_form=True),
    "WI": StateReturns("Wisconsin", "Form 1", _set("1"), others=(
        OtherReturn("Form 1NPR", _set("1npr"), _by_year("{year} Form 1NPR instructions, p. 7", {
            y: f"https://www.revenue.wi.gov/TaxForms{y}/{y}-Form1NPR-Inst.pdf" for y in (2023, 2024, 2025)})),
    )),
    "WV": StateReturns("West Virginia", "Form IT-140", _set("it140"), one_form=True),
}

_STATE_WORDS = _set(
    "form forms state the individual individuals income tax taxes return returns personal resident residents original "
    "annual full year fullyear long short of for and or only with schedules attachments joint jointly single married "
    "filing separately separate mfj mfs hoh qss head household number")
_NONRESIDENT_WORDS = _set("nonresident nonresidents non")
_PART_YEAR_WORDS = _set("part partyear partial partialyear")


def state_form(code: str, name: str, forms: dict | None = None) -> tuple[
        Literal["resident", "other", "unnumbered", "unknown"], OtherReturn | None]:
    """Which return of a state a name stands for: ``("resident", None)``, ``("other", the return)``, or neither.

    'unnumbered' is a nonresident or part-year return named without its own number, in a state where those filers use
    another form ('nonresident return', '540 nonresident'); 'unknown' is everything else ('760IP', 'NJ-630', a
    schedule). ``forms`` is the knowledge pack's own ``forms`` block: its text for the resident return stands for that
    return, whatever words it uses.
    """
    if not set(_words(name)) - {"form", "forms"}:
        return "unknown", None  # an empty name, or the word alone: no form is named
    known = STATE_RETURNS.get(code)
    texts = ["resident", "part_year_or_nonresident"] if known is not None and known.one_form else ["resident"]
    if name.strip() and name.strip() in [str((forms or {}).get(t) or "").strip() for t in texts]:
        return "resident", None
    if known is None:
        return "unknown", None
    drop = _STATE_WORDS | _set(f"{code} {known.state}".casefold()) | (_set("ftb") if code == "CA" else frozenset())
    words = [w for w in _words(name) if w not in drop]
    nonresident = any(w in _NONRESIDENT_WORDS for w in words) and not known.one_form
    part_year = any(w in _PART_YEAR_WORDS for w in words) and not known.one_form
    key = "".join(w for w in words if w not in _NONRESIDENT_WORDS | _PART_YEAR_WORDS)
    # The state's code may be glued to the number ('IL-1040', 'az140'); 'pit_non' holds a word that is a number's part.
    keys = {k.removeprefix(glued) for k in (key, "".join(words)) for glued in ("", code.casefold())}
    for other in known.others:
        if keys & other.keys:
            return "other", other
    if keys & known.keys:
        return ("unnumbered" if nonresident else "resident"), None
    if not key:
        return ("unnumbered" if nonresident or part_year else "resident"), None
    return "unknown", None
