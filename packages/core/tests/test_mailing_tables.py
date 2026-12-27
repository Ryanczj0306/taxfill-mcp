"""Mailing addresses of the forms that are not returns, and of names no list knows (2026-12-23).

``file_and_pay`` gave every federal form it did not know the Form 1040 address, a signature line and "attach your W-2":
Form 4868, Form 1040-ES and a misspelt name alike; a state form got the resident return's address. The expected tables
below are typed from the printed forms (irs-prior: Form 4868 p. 4; Form 1040-ES p. 5, 2026 p. 7; Form 1040-ES (NR) p. 3,
2026 p. 5), row by row in the forms' own order, not taken from ``mailing_tables``.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml

from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.filing_summary import filing_summary
from taxfill_core.form_names import STATE_RETURNS, federal_form, state_form
from taxfill_core.mailing_tables import ES_FORMS, ES_NR_FORMS, F4868_FORMS

TODAY = date(2026, 12, 23)
REPO = Path(__file__).resolve().parents[3]
STATES = sorted(set(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR "
    "PA RI SC SD TN TX UT VT VA WA WV WI WY".split()))

CHARLOTTE = "Internal Revenue Service, P.O. Box 1302, Charlotte, NC 28201-1302"
LOUISVILLE = "Internal Revenue Service, P.O. Box 931300, Louisville, KY 40293-1300"
CINCINNATI = "Internal Revenue Service, P.O. Box 802503, Cincinnati, OH 45280-2503"
INTERNATIONAL = "Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303"
CENTER = "Department of the Treasury, Internal Revenue Service Center, "
AUSTIN, KANSAS_CITY, OGDEN = (CENTER + c for c in (
    "Austin, TX 73301-0045", "Kansas City, MO 64999-0045", "Ogden, UT 84201-0045"))
AUSTIN_0215 = CENTER + "Austin, TX 73301-0215"

NORTHEAST = "CT DE DC IL IN IA KY ME MD MA MN MO NH NJ NY RI VT VA WV WI"
WEST = "AK CA CO HI ID KS MI MT NE NV ND OH OR SD UT WA WY"
SOUTH = "AL FL GA LA MS NC SC TN TX"
ROWS_4868_OLD = [
    (SOUTH, CHARLOTTE, AUSTIN), ("AZ NM", CINCINNATI, AUSTIN), (NORTHEAST, LOUISVILLE, KANSAS_CITY),
    (WEST, CINCINNATI, OGDEN), ("AR OK", LOUISVILLE, AUSTIN), ("PA", CINCINNATI, KANSAS_CITY)]
ROWS_4868_NEW = [
    (SOUTH, CHARLOTTE, AUSTIN), ("AZ AR NM OK", LOUISVILLE, AUSTIN), (NORTHEAST + " PA", LOUISVILLE, KANSAS_CITY),
    (WEST, LOUISVILLE, OGDEN)]
ROWS_4868 = {2023: ROWS_4868_OLD, 2024: ROWS_4868_OLD, 2025: ROWS_4868_NEW, 2026: ROWS_4868_NEW}

ES_CHARLOTTE = "Internal Revenue Service, P.O. Box 1300, Charlotte, NC 28201-1300"
ES_LOUISVILLE = "Internal Revenue Service, P.O. Box 931100, Louisville, KY 40293-1100"
ES_CINCINNATI = "Internal Revenue Service, P.O. Box 802502, Cincinnati, OH 45280-2502"
ROWS_ES_OLD = [(SOUTH + " AZ NM", ES_CHARLOTTE), (NORTHEAST + " AR OK", ES_LOUISVILLE), (WEST + " PA", ES_CINCINNATI)]
ROWS_ES = {2023: ROWS_ES_OLD, 2024: ROWS_ES_OLD, 2025: ROWS_ES_OLD,
           2026: [(SOUTH + " AZ NM " + WEST + " PA", ES_CHARLOTTE), (NORTHEAST + " AR OK", ES_LOUISVILLE)]}


def _one(form: str, year: int = 2025, bottom_line: int = -500, **more):
    item = FilingManifestItem(form=form, tax_year=year, bottom_line=bottom_line, **more)
    return file_and_pay([item], today=TODAY).returns[0]


def _summary(form: str, year: int = 2025, bottom_line: int = -500, **more):
    item = FilingManifestItem(form=form, tax_year=year, bottom_line=bottom_line, **more)
    return filing_summary([item], today=TODAY).items[0]


def _words(r) -> str:
    return " ".join([*r.payment, *r.sign, *r.assemble, *r.mail, *r.records, *r.deadlines, *r.notes])


# ── Form 4868 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("year,row", [(y, i) for y, rows in ROWS_4868.items() for i in range(len(rows))])
def test_every_row_of_the_form_4868_table_with_and_without_a_payment(year, row):
    states, paid, unpaid = ROWS_4868[year][row]
    for state in states.split():
        assert _one("4868", year, -500, state=state).mailing_address == paid, state
        assert _one("4868", year, 0, state=state).mailing_address == unpaid, state
        # Paid online: no check travels, so the address without a payment.
        assert _one("4868", year, -500, state=state, paid_online=True).mailing_address == unpaid, state


@pytest.mark.parametrize("year", sorted(ROWS_4868))
def test_the_form_4868_rows_that_are_no_state(year):
    usa = "" if year == 2023 else " USA"
    foreign = (INTERNATIONAL + usa, AUSTIN_0215 + usa)
    nr = (CHARLOTTE + " USA", AUSTIN + " USA") if year == 2023 else foreign
    cases = [
        (foreign, {"state": "Puerto Rico"}), (foreign, {"state": "American Samoa"}), (foreign, {"state": "APO"}),
        (foreign, {"state": "a foreign country"}), (foreign, {"state": "TX", "attached_forms": ["2555"]}),
        (foreign, {"state": "TX", "attached_forms": ["Form 4563"]}), (foreign, {"state": "TX", "dual_status": True}),
        (nr, {"state": "TX", "attached_forms": ["1040-NR"]}), (nr, {"attached_forms": ["1040-SS"]}),
        # "All other Form 1040-NR and 1040-SS filers": from Puerto Rico and from abroad too (in 2023 another address).
        (nr, {"state": "PR", "attached_forms": ["1040-SS"]}), (nr, {"state": "foreign", "attached_forms": ["1040-NR"]}),
    ]
    for (paid, unpaid), more in cases:
        assert _one("4868", year, -500, **more).mailing_address == paid, more
        assert _one("4868", year, 0, **more).mailing_address == unpaid, more
    # A dual-status alien with a Form 1040-NR: the row that names the person comes before "All other Form 1040-NR ... filers".
    for more in ({"attached_forms": ["1040-NR"]}, {"attached_forms": ["1040", "1040-NR"], "state": "TX"}):
        assert _one("4868", year, -500, dual_status=True, **more).mailing_address == foreign[0]
        assert _one("4868", year, 0, dual_status=True, **more).mailing_address == foreign[1]
    assert _one("4868 (1040-NR)", year, 0, state="TX").mailing_address == nr[1]
    ss = _one("4868 (1040-SS)", year, 0, state="PR")
    assert ss.mailing_address == nr[1] and not any("Schedule 3" in line for line in ss.records)
    estate = " ".join(_one("4868 (1040-NR)", year, 0).notes)
    assert f"{INTERNATIONAL} USA with a payment, {KANSAS_CITY} USA without one" in estate


@pytest.mark.parametrize("year", [2023, 2024, 2025, 2026])
def test_a_table_covers_the_50_states_and_dc_once(year):
    for rows in (ROWS_4868[year], ROWS_ES[year]):
        assert sorted(s for row in rows for s in row[0].split()) == STATES
    assert len(F4868_FORMS[year].states) == len(ES_FORMS[year].states) == 51
    assert ES_NR_FORMS[year].states == {}


def test_form_4868_is_not_a_return_and_says_so():
    r = _one("4868", 2025, -500, state="TX")
    assert r.sign == ["Form 4868 has no signature line: nothing to sign."]
    assert any(line.startswith("Attach nothing") for line in r.assemble)
    assert "you don't have to file Form 4868" in r.payment[0]
    assert "April 15, 2026" in r.deadlines[0] and "June 15, 2026" in r.deadlines[1]
    assert any("October 15, 2026" in d for d in r.deadlines)
    assert r.deadlines[-1] == "Form 4868 extends the time to FILE, NOT the time to PAY."
    assert r.citations[0].url.endswith("/f4868--2025.pdf") and "p. 4" in r.citations[0].source
    assert not any(c.url.endswith("i1040gi--2025.pdf") for c in r.citations)


@pytest.mark.parametrize("year,due,june,october", [
    (2023, "April 15, 2024 (April 17, 2024, if you live in Maine or Massachusetts)", "June 17, 2024", "October 15, 2024"),
    (2024, "April 15, 2025", "June 16, 2025", "October 15, 2025"),
    (2025, "April 15, 2026", "June 15, 2026", "October 15, 2026"),
    (2026, "April 15, 2027", "June 15, 2027", "October 15, 2027")])
def test_form_4868_dates_and_check_words_of_each_year(year, due, june, october):
    r = _one("4868", year, -500, state="OH")
    assert due in r.deadlines[0] and june in r.deadlines[1] and june in r.deadlines[2] and october in r.deadlines[3]
    check = next(p for p in r.payment if p.startswith("By check"))
    # Only the 2023 and 2024 forms print how to write the check; later ones send the filer online.
    assert (f"'{year} Form 4868'" in check) == (year < 2025)
    assert any(c.url.endswith("/pay-by-check-or-money-order") for c in r.citations) == (year >= 2025)


# ── Forms 1040-ES and 1040-ES (NR) ───────────────────────────────────────────


@pytest.mark.parametrize("year,row", [(y, i) for y, rows in ROWS_ES.items() for i in range(len(rows))])
def test_every_row_of_the_form_1040es_table(year, row):
    states, address = ROWS_ES[year][row]
    for state in states.split():
        assert _one("1040-ES", year, -900, state=state).mailing_address == address, state
        # A voucher is only for a check; paid online, nothing is mailed.
        paid = _one("1040-ES", year, -900, state=state, paid_online=True)
        assert paid.mailing_address is None and not paid.mail and not paid.assemble, state


@pytest.mark.parametrize("year", [2023, 2024, 2025, 2026])
def test_the_form_1040es_rows_that_are_no_state(year):
    for more in ({"state": "PR"}, {"state": "foreign"}, {"state": "TX", "attached_forms": ["2555"]},
                 {"state": "TX", "dual_status": True}):
        assert _one("1040-ES", year, -900, **more).mailing_address == INTERNATIONAL, more
    guam = _one("1040-ES", year, -900, state="Guam")
    assert guam.mailing_address is None and "GMF, GU 96921" in " ".join(guam.notes)
    nr = _one("1040-ES (NR)", year, -900, state="TX")
    assert nr.mailing_address == INTERNATIONAL + (" USA" if year == 2026 else " U.S.A.")
    assert nr.citations[0].url.endswith(f"/f1040esn--{year}.pdf")


@pytest.mark.parametrize("year,dates", [
    (2023, "April 18, 2023, June 15, 2023, September 15, 2023 and January 16, 2024"),
    (2024, "April 15, 2024, June 17, 2024, September 16, 2024 and January 15, 2025"),
    (2025, "April 15, 2025, June 16, 2025, September 15, 2025 and January 15, 2026"),
    (2026, "April 15, 2026, June 15, 2026, September 15, 2026 and January 15, 2027")])
def test_the_four_due_dates_of_each_year(year, dates):
    for form in ("1040-ES", "1040-ES (NR)"):
        assert dates in _one(form, year, -900, state="CA").deadlines[0], form


def test_the_last_2026_voucher():
    r = _one("1040-ES", 2026, -900, state="CA")
    assert r.mailing_address == ES_CHARLOTTE                # the Cincinnati box of 2025 is gone
    assert any("January 15, 2027: voucher 4" in d for d in r.deadlines)
    assert any("February 1, 2027" in d for d in r.deadlines)
    assert any('"2026 Form 1040-ES"' in p and "United States Treasury" in p for p in r.payment)
    assert any("before February 13, 2026" in n for n in r.notes)
    assert "W-2" not in " ".join(r.assemble).replace("no Form W-2", "")
    s = _summary("1040-ES", 2026, -900, state="CA")
    assert s.owed == 900 and "January 15, 2027" in s.deadline_status and "withholding" not in s.plain_explanation


# ── What was not read, or is not clear, gets no address ──────────────────────


@pytest.mark.parametrize("form,year", [("4868", 2022), ("1040-ES", 2022), ("1040-ES (NR)", 2027), ("4868", 2027)])
def test_a_year_that_was_not_read_gets_no_address(form, year):
    r = _one(form, year, -500, state="TX")
    assert r.mailing_address is None and "taxfill has not read" in " ".join(r.notes)
    assert "irs.gov/pub/irs-prior/" in " ".join(r.notes)


@pytest.mark.parametrize("form", ["1040-ES (2026)", "4868 (2026)"])
def test_a_year_in_the_name_must_be_the_tax_year(form):
    assert _one(form, 2026, -500, state="TX").mailing_address
    r = _one(form, 2025, -500, state="TX")
    assert r.mailing_address is None and "name different years" in " ".join(r.notes)
    assert "name different years" in " ".join(_summary(form, 2025, -500, state="TX").notes)


@pytest.mark.parametrize("form", ["4868", "1040-ES"])
def test_no_state_or_an_unknown_state_gets_no_address(form):
    for more in ({}, {"state": "Texass"}, {"state": "Guam"}):
        r = _one(form, 2025, -500, **more)
        assert r.mailing_address is None and any("ddress" in n or "row" in n or "table" in n for n in r.notes), more


@pytest.mark.parametrize("name", [
    "Hello", "2350", "1040-V", "1040-SS", "1040 Schedule C", "941", "941-X", "709", "8379", "14039", "1041", "W-4",
    "10400", "1040-NR, 4868", "8822", "1099-NEC", "FinCEN 114", "unmapped", ""])
@pytest.mark.parametrize("bottom_line", [-500, 0, 500])
def test_a_federal_name_on_no_list_gets_no_address(name, bottom_line):
    assert federal_form(name) is None
    r = _one(name, 2025, bottom_line, state="TX", attached_forms=["8843"])
    assert r.mailing_address is None and len(r.notes) == 1 and f"'{name}'" in r.notes[0]
    assert not (r.payment or r.sign or r.assemble or r.mail or r.records or r.deadlines or r.citations)
    s = _summary(name, 2025, bottom_line, state="TX")
    assert "withholding" not in s.plain_explanation and "not a form" in s.headline and s.refund == 0


@pytest.mark.parametrize("known,names", [
    ("1040", ["1040", "Form 1040", "form 1040 ", "f1040", "F1040", "U.S. 1040", "IRS Form 1040", "1040 (2025)",
              "Form 1040 (joint)"]),
    ("1040-SR", ["1040-SR", "1040SR", "Form 1040 SR", "f1040sr"]),
    ("1040-NR", ["1040-NR", "1040NR", "f1040nr", "Form 1040 NR", "1040‑NR", "1040-nr"]),
    ("1040-X", ["1040-X", "1040X", "f1040x", "Form 1040 X"]),
    ("843", ["843", "Form 843", "f843"]),
    ("8843", ["8843", "Form 8843", "f8843"]),
    ("W-7", ["W-7", "W7", "fw7", "Form W-7"]),
    ("4868", ["4868", "Form 4868", "f4868", "4868 (1040-NR)", "Form 4868 extension"]),
    ("1040-ES", ["1040-ES", "1040ES", "f1040es", "Form 1040-ES voucher 4"]),
    ("1040-ES (NR)", ["1040-ES (NR)", "1040-ES(NR)", "1040ES-NR", "f1040esn"]),
])
def test_known_spellings_keep_their_checklist(known, names):
    for name in names:
        assert federal_form(name) == known, name
        got, plain = (_one(n, 2025, -500, state="TX") for n in (name, known))
        if "NR" in name and known == "4868":
            continue
        assert (got.mailing_address, got.sign, got.deadlines) == (plain.mailing_address, plain.sign, plain.deadlines), name


# ── State forms ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code,name", [
    ("va", "760IP"), ("nj", "NJ-630"), ("ca", "3519"), ("ca", "540-ES"), ("ny", "IT-370"), ("ny", "Hello"),
    ("ca", "sched_ca_540"), ("il", "IL-505-I"), ("va", ""), ("ca", "Form")])
def test_a_state_form_that_is_no_return_gets_no_address(code, name):
    r = _one(name, 2025, -500, jurisdiction=f"states/{code}")
    assert r.mailing_address is None and f"'{name}'" in " ".join(r.notes)
    assert not (r.payment or r.sign or r.assemble or r.mail)
    assert r.deadlines[0].startswith(f"The {code.upper()} income tax return is due")
    s = _summary(name, 2025, -500, jurisdiction=f"states/{code}")
    assert "a payment of $500" in s.headline and "is not a" in " ".join(s.notes)


@pytest.mark.parametrize("code,names", [
    ("ca", ["540", "Form 540", "CA 540", "ca540", "540NR", "Form 540NR", "540 2EZ"]),
    ("ny", ["IT-201", "IT-203", "Form IT-203", "it203"]), ("az", ["140", "az140", "140PY", "140NR"]),
    ("va", ["760", "va760", "763", "760PY"]), ("il", ["IL-1040", "il1040", "Form IL-1040"]),
    ("nj", ["NJ-1040", "nj1040"]), ("ga", ["500", "Form 500"]), ("pa", ["PA-40"])])
def test_the_returns_of_a_state_keep_the_address(code, names):
    pack = yaml.safe_load((REPO / f"knowledge/states/{code}/2025.yaml").read_text(encoding="utf-8"))["mailing_addresses"]
    for name in names:
        for bottom_line, key in ((-500, "with_payment"), (0, "refund_or_no_payment")):
            r = _one(name, 2025, bottom_line, jurisdiction=f"states/{code}")
            assert r.mailing_address == pack[key], (name, key)
            assert r.sign and r.assemble, name


def test_returns_with_an_address_of_their_own():
    nj = _one("NJ-1040NR", 2025, -500, jurisdiction="states/nj")
    assert nj.mailing_address.endswith("PO Box 244, Trenton NJ 08646-0244")
    assert nj.mailing_address != _one("NJ-1040", 2025, -500, jurisdiction="states/nj").mailing_address
    dc = _one("D-40B", 2025, 300, jurisdiction="states/dc")
    assert dc.mailing_address == "Office of Tax and Revenue, PO Box 96147, Washington, DC 20090-6147"
    assert not dc.deadlines and "only claims a refund" in " ".join(
        _one("D-40B", 2025, -300, jurisdiction="states/dc").notes)


def test_a_return_whose_paper_was_not_read_gets_a_warning_and_no_address():
    r = _one("1-NR/PY", 2025, 0, jurisdiction="states/ma")
    assert r.mailing_address is None and "do not use it before you find it" in " ".join(r.notes)
    r = _one("nonresident return", 2025, 0, jurisdiction="states/ny")
    assert r.mailing_address is None and "Form IT-203" in " ".join(r.notes)


@pytest.mark.parametrize("code,name,year,paid,unpaid", [
    ("id", "43", 2023, "PO Box 83784, Boise ID 83707-3784", "PO Box 56, Boise ID 83756-0056"),
    *[("in", form, y, "P.O. Box 7224, Indianapolis, IN 46207-7224", "P.O. Box 40, Indianapolis, IN 46206-0040")
      for form in ("IT-40PNR", "IT-40RNR") for y in (2023, 2024)],
    *[("la", "IT-540B", y, "P.O. Box 3550, Baton Rouge, LA 70821-3550", "P.O. Box 3440, Baton Rouge, LA 70821-3440")
      for y in (2023, 2024)],
    *[("md", form, 2024, "PO Box 8888, Annapolis, MD 21401-8888", "110 Carroll Street, Annapolis, MD 21411-0001")
      for form in ("505", "515")],
    *[("ri", "RI-1040NR", y, "Providence, RI 02908-5807", "Providence, RI 02908-5806") for y in (2023, 2024)],
])
def test_nonresident_returns_of_earlier_years(code, name, year, paid, unpaid):
    """Typed from each form's own paper of that year, which the checklist cites."""
    for bottom_line, address in ((-500, paid), (0, unpaid)):
        r = _one(name, year, bottom_line, jurisdiction=f"states/{code}")
        assert address in r.mailing_address
        assert any(c.source.endswith("(read 2026-12-27)") and str(year) in c.source for c in r.citations)


def test_kentucky_740_np_r_of_2023_and_the_740_ez_that_is_gone():
    r = _one("740-NP-R", 2023, 300, jurisdiction="states/ky")
    assert r.mailing_address == "Kentucky Department of Revenue, Frankfort, KY 40620-0012"
    for year in (2023, 2024, 2025):
        r = _one("740-EZ", year, 300, jurisdiction="states/ky")
        assert r.mailing_address is None and "last issued for 2017" in " ".join(r.notes)


def test_every_states_own_name_for_the_resident_return_is_known():
    """The knowledge packs' own text, and every state form pack's key, must not fall to 'unknown' (schedules aside)."""
    for path in sorted((REPO / "knowledge/states").glob("*/20*.yaml")):
        forms = yaml.safe_load(path.read_text(encoding="utf-8")).get("forms") or {}
        code = path.parent.name.upper()
        assert code in STATE_RETURNS, code
        assert state_form(code, str(forms.get("resident") or code), forms)[0] == "resident", path
    unknown = {p.parent.name for p in (REPO / "formpacks/states").glob("*/20*/*/pack.yaml")
               if state_form(p.parts[-4].upper(), p.parent.name)[0] not in ("resident", "other")}
    assert all(n.startswith(("sched_", "dr0104pn")) for n in unknown), unknown


def test_an_8843_with_an_amount_still_goes_to_austin():
    r = _one("8843", 2025, -100, state="TX")
    assert "Austin" in r.mailing_address and "Charlotte" not in r.mailing_address
    assert any("carries no tax" in n for n in r.notes)
