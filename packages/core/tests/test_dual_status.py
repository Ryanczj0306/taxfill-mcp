"""calc op dual_status_return (P-045, DS1): a wage-only TY2025 dual-status return and its statement.

Sources: Pub. 519 (2025) ch. 6 and p. 48; Instructions for Form 1040-NR (2025) pp. 13-15; Instructions for Form 1040
(2025) line 12c. Every name, employer and amount is synthetic. The 2025 Tax Table rows are reproduced by calc's tax
(midpoint rule): single 78,000 -> 12,080; MFS 78,000 -> 12,080 (the single and MFS columns agree below 197,300).
"""

from __future__ import annotations

import pytest

from taxfill_core.dual_status import RETURN_LABEL, STATEMENT_LABEL, dual_status_return
from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.first_year_choice import first_year_choice
from taxfill_core.residency import classify
from taxfill_core.schemas.formpack import MONEY_PARENTHESES
from taxfill_core.verify import FilingItem, qualified_field_name, render_money, verify_filing

F1_THEN_H1B = [{"status": "F-1", "start": "2021-08-10", "end": "2025-09-30"},
               {"status": "H-1B", "start": "2025-10-01", "end": None}]
DAYS = {2021: 144, 2022: 365, 2023: 365, 2024: 366, 2025: 365}
OPT_W2 = {"label": "OPT employer (Austin TX)", "box1": 48_000, "box2": 4_100,
          "nonresident_period": {"wages": 48_000, "withholding": 4_100}}
H1B_W2 = {"label": "H-1B employer (Houston TX)", "box1": 30_000, "box2": 4_200,
          "resident_period": {"wages": 30_000, "withholding": 4_200}}


def _fyc(elect: bool = True) -> dict:
    return first_year_choice(2025, F1_THEN_H1B, DAYS, presence=[{"arrive": "2025-01-01", "depart": None}],
                             following_year_days=365, prior_year_resident=False, prior_year_choice=False,
                             elect=elect).model_dump()


def _arrival_residency() -> dict:
    return classify([{"status": "H-1B", "start": "2025-06-01", "end": None}], {2025: 214}, 2025,
                    first_us_entry="2025-06-01", first_day_present="2025-06-01",
                    prior_year_resident=False).model_dump()


def _departure_residency() -> dict:
    return classify([{"status": "H-1B", "start": "2022-01-01", "end": "2025-06-30"}],
                    {2022: 365, 2023: 365, 2024: 366, 2025: 181}, 2025, first_us_entry="2022-01-01",
                    prior_year_resident=True).model_dump()


def test_texas_first_year_choice_arrival_return_and_statement():
    r = dual_status_return(2025, "arrival", "2025-10-01", "first_year_choice", "single", [OPT_W2, H1B_W2],
                           first_year_choice=_fyc())
    ret, stmt = r.return_document, r.statement_document
    assert (ret.form, ret.label, ret.sign) == ("1040", RETURN_LABEL, True)
    assert (stmt.form, stmt.label, stmt.sign) == ("1040-NR", STATEMENT_LABEL, False)
    assert ret.values["special_processing.other"] is True and ret.values["12c"] is True
    assert "12e" not in ret.values                                  # no standard deduction: 0, left blank
    assert (ret.values["1a"], ret.values["15"], ret.values["16"], ret.values["24"]) == (78_000, 78_000, 12_080, 12_080)
    assert (ret.values["25a"], ret.values["33"], ret.values["37"]) == (8_300, 8_300, 3_780)
    assert (stmt.values["1a"], stmt.values["11a"], stmt.values["15"]) == (48_000, 48_000, 48_000)
    # The statement shows its period's withholding (i1040nr (2025), Tax withheld); the return totals it on 25d and
    # identifies it to the right of line 25d. The statement's tax, payment-total and refund lines stay blank.
    assert (stmt.values["25a"], stmt.values["25d"]) == (4_100, 4_100)
    assert not {"16", "24", "33", "34", "37"} & set(stmt.values)
    assert ret.values["25d"] == 8_300 and ret.hand_write == [
        'In the space to the right of line 25d write "Stmt 4,100" (the statement\'s line 25d, already included in '
        'this line 25d) — Instructions for Form 1040-NR (2025), Tax withheld']
    assert r.reconciliation == {"total_tax": 12_080, "withholding_nonresident_period": 4_100,
                                "withholding_resident_period": 4_200, "withholding_total": 8_300,
                                "estimated_payments": 0, "form_1040c_payments": 0, "total_payments": 8_300,
                                "refund": 0, "amount_owed": 3_780}
    assert r.bottom_line == -3_780 and r.e_file is False and "Austin, TX 73301-0215" in r.mailing
    assert [p.period for p in r.periods] == ["nonresident", "resident"]
    assert r.periods[0].end == "2025-09-30" and r.periods[1].start == "2025-10-01"
    assert any("every printed relation holds" in c for c in r.checks)
    assert "the signed First-Year Choice statement" in r.attachments
    assert r.manifest_item["dual_status_prepared_by"] == "dual_status_return"


def test_the_checklist_states_the_prepared_scope_not_the_hand_off():
    r = dual_status_return(2025, "arrival", "2025-10-01", "first_year_choice", "single", [OPT_W2, H1B_W2],
                           first_year_choice=_fyc())
    out = file_and_pay([FilingManifestItem(**r.manifest_item, state="TX")]).model_dump()
    notes = out["returns"][0]["notes"]
    assert notes[0].startswith("PREPARED by calc op dual_status_return")
    with pytest.raises(ValueError, match="dual_status_prepared_by"):
        FilingManifestItem(form="1040", tax_year=2024, bottom_line=0, dual_status=True,
                           dual_status_prepared_by="dual_status_return")


def test_spt_arrival_married_filing_separately_with_itemized_and_foreign_wages():
    foreign = {"label": "home-country salary (Jan-May)", "source": "foreign",
               "nonresident_period": {"wages": 20_000}}
    w2 = {"label": "H-1B employer", "box1": 90_000, "box2": 11_000,
          "resident_period": {"wages": 90_000, "withholding": 11_000}}
    r = dual_status_return(2025, "arrival", "2025-06-01", "substantial_presence_test", "married_filing_separately",
                           [foreign, w2], itemized_deductions={"resident_period": 6_000},
                           residency=_arrival_residency())
    assert r.return_document.values["filing_status.mfs"] is True
    assert r.periods[0].excluded_wages == 20_000 and r.combined["taxable_wages"] == 90_000
    assert r.combined["taxable_income"] == 84_000 and r.return_document.values["12e"] == 6_000
    assert r.statement_document.values.get("1a") is None        # nothing effectively connected while a nonresident
    assert r.statement_document.values["filing_status.married_filing_separately"] is True


def test_departure_return_is_the_1040nr_and_the_statement_the_1040():
    w2 = {"label": "H-1B employer", "box1": 60_000, "box2": 7_000,
          "resident_period": {"wages": 60_000, "withholding": 7_000}}
    r = dual_status_return(2025, "departure", "2025-06-30", "termination", "single", [w2],
                           form_1040c_payments=500, residency=_departure_residency(), next_year_resident=False,
                           closer_connection_statement=True)
    ret, stmt = r.return_document, r.statement_document
    assert (ret.form, stmt.form) == ("1040-NR", "1040") and r.residency_termination_date == "2025-06-30"
    assert ret.values["29"] == 500 and ret.values["32"] == 500 and ret.values["33"] == 7_500
    assert stmt.values["12c"] is True and stmt.values["1a"] == 60_000 and stmt.sign is False
    assert [p.period for p in r.periods] == ["resident", "nonresident"] and r.periods[1].start == "2025-07-01"
    assert "the signed residency-termination statement" in r.attachments


def _dump(pack, values: dict) -> dict[str, str]:
    by_line = {f.line: f for f in pack.fields}
    out: dict[str, str] = {}
    for line, value in values.items():
        field = by_line[line]
        name = qualified_field_name(pack, field)
        if field.type == "checkbox":
            out[name] = (field.on_state or "/1") if value else "/Off"
        elif field.type == "money":
            out[name] = render_money(value, parentheses=field.format == MONEY_PARENTHESES)
        else:
            out[name] = str(value)
    return out


def _items(r, ret_values=None, stmt_values=None):
    from taxfill_core.datadir import formpacks_dir
    from taxfill_core.schemas.formpack import load_pack

    ident = {"name.first": "Alex", "name.last": "Sample", "identifying_number": "000-00-0000",
             "mailing_address.street": "1 Example Rd", "mailing_address.city": "Austin",
             "mailing_address.state": "TX", "mailing_address.zip": "73301", "digital_assets.no": True}
    out = []
    for doc, override in ((r.return_document, ret_values), (r.statement_document, stmt_values)):
        pack = load_pack(formpacks_dir() / "federal" / "2025" / doc.pack / "pack.yaml")
        out.append(FilingItem(form_key=doc.pack, pack=pack, fields=_dump(pack, {**ident, **(override or doc.values)})))
    return out


def test_verify_filing_passes_the_pair_and_fails_missing_labels_or_12c():
    r = dual_status_return(2025, "arrival", "2025-10-01", "first_year_choice", "single", [OPT_W2, H1B_W2],
                           first_year_choice=_fyc())
    report = verify_filing(_items(r))
    (pair,) = [c for c in report.cross_form if "dual-status return + statement" in c.relation]
    assert pair.status == "PASS", pair.detail
    assert all(c.status != "FAIL" for c in report.relations), [c for c in report.relations if c.status == "FAIL"]
    swapped = {**r.statement_document.values, "special_processing.other_text": RETURN_LABEL}
    bad = verify_filing(_items(r, stmt_values=swapped))
    assert any(c.status == "FAIL" and "Dual Status Stmt" in c.detail for c in bad.cross_form)
    no_12c = {k: v for k, v in r.return_document.values.items() if k != "12c"}
    bad = verify_filing(_items(r, ret_values=no_12c))
    assert any(c.status == "FAIL" and "line 12c" in c.detail for c in bad.cross_form)


@pytest.mark.parametrize(("kwargs", "match"), [
    ({"filing_status": "married_filing_jointly"}, "joint return is not a dual-status return"),
    ({"filing_status": "head_of_household"}, "Head of household"),
    ({"year": 2024}, "TY2025 only"),
    ({"other_income": {"interest": 50}}, "outside the wage-only scope"),
    ({"treaty_exempt_wages": 5_000}, "outside the wage-only scope"),
    ({"dependents": 1}, "not worked"),
    ({"wages": [{**OPT_W2, "box1": 47_000}]}, "not its box 1"),
    ({"wages": [{"label": "abroad", "source": "foreign", "resident_period": {"wages": 1}}]}, "foreign-source"),
    ({"wages": [{**H1B_W2, "box1": 210_000, "resident_period": {"wages": 210_000, "withholding": 4_200}}]},
     "Additional Medicare"),
    ({"change_date": "2025-09-15"}, "not the First-Year Choice residency starting date"),
])
def test_refusals(kwargs, match):
    args = {"year": 2025, "direction": "arrival", "change_date": "2025-10-01", "residency_basis": "first_year_choice",
            "filing_status": "single", "wages": [OPT_W2, H1B_W2], "first_year_choice": _fyc()}
    with pytest.raises(ValueError, match=match):
        dual_status_return(**{**args, **kwargs})


def test_never_elects_and_never_reads_residency_from_a_visa():
    with pytest.raises(ValueError, match="never makes the choice"):
        dual_status_return(2025, "arrival", "2025-10-01", "first_year_choice", "single", [OPT_W2, H1B_W2],
                           first_year_choice=_fyc(elect=False))
    with pytest.raises(ValueError, match="never from a visa label"):
        dual_status_return(2025, "arrival", "2025-10-01", "substantial_presence_test", "single", [OPT_W2, H1B_W2])
    with pytest.raises(ValueError, match="next_year_resident must be false"):
        dual_status_return(2025, "departure", "2025-06-30", "termination", "single", [H1B_W2],
                           residency=_departure_residency(), closer_connection_statement=True)
    with pytest.raises(ValueError, match="differs from the residency engine"):
        dual_status_return(2025, "arrival", "2025-06-10", "substantial_presence_test", "single", [H1B_W2],
                           residency=_arrival_residency())


def test_review_fixes_handmade_choice_two_changes_and_a_lone_return():
    """Review (P-045): a hand-made First-Year Choice dict is not an election; a departure year whose residency also
    started in 2025 is refused; a labelled return verified without its statement is SKIPPED, not FAILed."""
    with pytest.raises(ValueError, match="not an elected result"):
        dual_status_return(2025, "arrival", "2025-10-01", "first_year_choice", "single", [OPT_W2, H1B_W2],
                           first_year_choice={"year": 2025, "elected": True, "residency_starting_date": "2025-10-01"})
    forged = {**_fyc(elect=False), "elected": True}
    with pytest.raises(ValueError, match="not an elected result"):
        dual_status_return(2025, "arrival", "2025-10-01", "first_year_choice", "single", [OPT_W2, H1B_W2],
                           first_year_choice=forged)
    both = classify([{"status": "H-1B", "start": "2025-02-01", "end": "2025-11-30"}], {2025: 303}, 2025,
                    first_us_entry="2025-02-01", prior_year_resident=False).model_dump()
    assert both["residency_starting_date"] == "2025-02-01"
    with pytest.raises(ValueError, match="two changes of status"):
        dual_status_return(2025, "departure", "2025-11-30", "termination", "single", [H1B_W2], residency=both,
                           next_year_resident=False, closer_connection_statement=True)
    r = dual_status_return(2025, "arrival", "2025-10-01", "first_year_choice", "single", [OPT_W2, H1B_W2],
                           first_year_choice=_fyc())
    alone = verify_filing(_items(r)[:1])
    (pair,) = [c for c in alone.cross_form if "dual-status return + statement" in c.relation]
    assert pair.status == "SKIPPED" and "You can use Form 1040-NR as the statement" in pair.detail
    stmt_report = verify_filing(_items(r))
    skipped = [c for c in stmt_report.relations if c.status == "SKIPPED" and "dual-status STATEMENT" in c.detail]
    assert skipped and all(c.relation.startswith("f1040nr: 33 ==") for c in skipped)
