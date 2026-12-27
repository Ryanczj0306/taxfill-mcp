"""A form of one year never answers for another: the year in a form's name, and the folder a form key names."""
from __future__ import annotations

from datetime import date

import pytest

from taxfill_core.discovery import get_form_map, load_form_pack
from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.filing_summary import filing_summary
from taxfill_core.handfill import load_hand_fill_pack_for
from taxfill_core.service import load_any_pack


def _item(form: str, year: int = 2025, jurisdiction: str = "federal") -> FilingManifestItem:
    return FilingManifestItem(form=form, jurisdiction=jurisdiction, tax_year=year, bottom_line=-500, state="TX")


@pytest.mark.parametrize("form,jurisdiction", [
    ("Form 1040 2024", "federal"), ("1040-SR (2024)", "federal"), ("1040-NR 2024", "federal"),
    ("8843 (2024)", "federal"), ("NJ-1040 2024", "states/nj")])
def test_a_return_named_with_another_year_gets_no_address_and_no_date(form, jurisdiction):
    item = _item(form, 2025, jurisdiction)
    r = file_and_pay([item]).returns[0]
    assert r.mailing_address is None and not r.deadlines and not r.payment
    assert "name different years" in " ".join(r.notes)
    s = filing_summary([item], today=date(2026, 3, 1)).items[0]
    assert "name different years" in " ".join(s.notes) and s.owed == 500
    assert "2026-04-15" not in s.deadline_status


@pytest.mark.parametrize("named,plain,jurisdiction", [
    ("Form 1040 2025", "Form 1040", "federal"), ("1040-X (Rev. December 2024)", "1040-X", "federal"),
    ("843 (2024)", "843", "federal"), ("W-7 (2024)", "W-7", "federal"), ("NJ-1040 2025", "NJ-1040", "states/nj")])
def test_the_year_of_the_return_or_of_an_edition_changes_nothing(named, plain, jurisdiction):
    a, b = (file_and_pay([_item(f, 2025, jurisdiction)]).returns[0].model_dump(exclude={"form", "notes", "bottom_line"})
            for f in (named, plain))
    assert a["mailing_address"] == b["mailing_address"] and a["deadlines"] == b["deadlines"]


@pytest.mark.parametrize("form", ["1040-X (2024)", "Form 1040X 2025"])
def test_a_year_in_the_name_of_form_1040x_is_its_edition(form):
    """Form 1040-X (Rev. December 2025), p. 1: "This return is for calendar year (enter year)". The person enters the year."""
    r, plain = (file_and_pay([_item(f, 2022)]).returns[0] for f in (form, "1040-X"))
    assert "Austin" in r.mailing_address and r.mailing_address == plain.mailing_address
    assert (r.deadlines, r.payment) == (plain.deadlines, plain.payment)
    assert r.notes[1:] == plain.notes and "edition of the form" in r.notes[0] and "amended 2022 return" in r.notes[0]
    s, plain = (filing_summary([_item(f, 2022)], today=date(2026, 3, 1)).items[0] for f in (form, "1040-X"))
    assert s.deadline_status == plain.deadline_status and s.notes[1:] == plain.notes and "edition of the form" in s.notes[0]


@pytest.mark.parametrize("form", ["../2024/f1040", "Form 1040 2024", "f1040_2024", "..", "f1040/"])
def test_a_form_key_never_leads_to_another_year(form):
    for load in (load_form_pack, get_form_map):
        with pytest.raises(FileNotFoundError, match="no form pack"):
            load(form, 2025)
    with pytest.raises(FileNotFoundError):
        load_any_pack(form, 2025, "federal")


def test_a_worksheet_key_never_leads_to_another_year():
    assert load_hand_fill_pack_for("n11", 2025, "states/hi").tax_year == 2025
    with pytest.raises(FileNotFoundError, match="no hand-fill pack"):
        load_hand_fill_pack_for("../2024/n11", 2025, "states/hi")
