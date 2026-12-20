"""calc op amend_1040nr (P-045, NX1): the paper Form 1040-X procedure for a TY2025 Form 1040-NR and the 1040 <->
1040-NR switches. Instructions for Form 1040-X (Rev. December 2025) p. 2; Pub. 519 (2025) p. 51. All facts synthetic.

2025 Tax Table (single, calc's tax): 24,250 -> 2,675; 40,000 -> 4,565; 45,250 -> 5,195; 61,000 -> 8,340;
62,000 -> 8,560.
"""

from __future__ import annotations

import pytest

from taxfill_core.form_1040x import form_1040x
from taxfill_core.form_1040x_nr import amend_1040nr
from taxfill_core.residency import classify


def _income(form: str, wages: int, deduction: int, tax: int, withheld: int) -> dict:
    taxable = max(0, wages - deduction)
    lines = {"1a": wages, "1z": wages, "9": wages, "11a": wages, "11b": wages, "15": taxable, "16": tax, "18": tax,
             "22": tax, "24": tax, "25a": withheld, "25d": withheld, "33": withheld}
    if deduction:
        lines.update({"12e" if form == "1040" else "12": deduction, "14": deduction})
    if withheld > tax:
        lines.update({"34": withheld - tax, "35a": withheld - tax})
    elif tax > withheld:
        lines["37"] = tax - withheld
    return {"form": form, "filing_status": "single", "dual_status": False, "lines": lines}


NR_STUDENT = classify([{"status": "F-1", "start": "2023-08-15", "end": None}], {2023: 139, 2024: 366, 2025: 365},
                      2025, first_us_entry="2023-08-15", prior_year_resident=False).model_dump()
RESIDENT = classify([{"status": "H-1B", "start": "2022-01-01", "end": None}],
                    {2022: 365, 2023: 365, 2024: 366, 2025: 365}, 2025, first_us_entry="2022-01-01",
                    prior_year_resident=True).model_dump()


def test_f1_student_who_filed_a_1040_switches_to_the_1040nr():
    original = _income("1040", 40_000, 15_750, 2_675, 3_000)                 # refund 325, received
    corrected = _income("1040-NR", 40_000, 0, 4_565, 3_000)                 # no standard deduction: owes 1,565
    r = amend_1040nr(2025, original, corrected, payments={"refund_received": 325}, residency=NR_STUDENT)
    assert r.switch == "1040_to_1040nr"
    assert r.printable_1040x.keys() == {"explanation"}                       # page 1 carries no amounts
    assert "Form 1040-NR attached" in r.printable_1040x["explanation"]
    v = r.printable_corrected.values
    assert (r.printable_corrected.pack, v["special_processing.other"], v["special_processing.other_text"]) == (
        "f1040nr", True, "Amended")
    assert v["filing_status.single"] is True and v["37"] == 1_565
    rec = r.review_only["reconciliation"]
    # (3,000 + 0 + 0) - 325 original overpayment = 2,675 kept; 4,565 - 2,675 = 1,890 to pay (1,565 + the 325 back).
    assert (rec["net_payments_kept"], rec["tax_to_pay_now"], rec["further_refund"]) == (2_675, 1_890, 0)
    assert r.bottom_line == -1_890 and r.manifest_item["attached_forms"] == ["1040-NR"]
    rows = {row["role"]: row for row in r.review_only["comparison"]}
    assert rows["deductions"]["original"] == 15_750 and rows["deductions"]["corrected"] == 0
    assert rows["nec_tax"]["original"] is None and rows["nec_tax"]["original_lines"] == "n/a"
    assert "Austin, TX 73301-0215" in r.mailing
    assert any("Form 8843" in c for c in r.confirm) and any("Forms 843 and 8316" in c for c in r.confirm)
    assert any("show the return as it should have been filed" in c for c in r.confirm)


def test_a_1040nr_corrected_for_a_missed_w2():
    original = _income("1040-NR", 61_000, 0, 8_340, 9_000)                 # refund 660
    corrected = _income("1040-NR", 62_000, 0, 8_560, 9_150)                # refund 590
    r = amend_1040nr(2025, original, corrected, payments={"refund_received": 660})
    assert r.switch == "none" and r.bottom_line == -70                     # 9,150 - 660 = 8,490; 8,560 - 8,490
    assert "Amending Form 1040-NR" in r.explanation_points[0]
    assert any(p.startswith("Total tax (line 24): 8,340 -> 8,560 (+220)") for p in r.explanation_points)
    assert r.review_only["NOT_PRINTED"].startswith("Review only")


def test_an_h1b_resident_who_filed_a_1040nr_switches_to_the_1040():
    original = _income("1040-NR", 61_000, 0, 8_340, 9_000)                 # refund 660
    corrected = _income("1040", 61_000, 15_750, 5_195, 9_000)              # refund 3,805
    r = amend_1040nr(2025, original, corrected, payments={"refund_received": 660}, residency=RESIDENT)
    assert r.switch == "1040nr_to_1040" and r.printable_corrected.pack == "f1040"
    assert r.bottom_line == 3_145                                          # 3,805 - 660 already refunded
    assert "Where To File chart" in r.mailing


def test_tax_owed_on_the_original_needs_what_was_paid():
    original = _income("1040-NR", 40_000, 0, 4_565, 3_000)                 # owed 1,565
    corrected = _income("1040-NR", 40_000, 2_000, 4_325, 3_000)            # itemized 2,000 -> 38,000
    corrected["lines"]["16"] = corrected["lines"]["18"] = corrected["lines"]["22"] = corrected["lines"]["24"] = 4_325
    with pytest.raises(ValueError, match="paid_with_original"):
        amend_1040nr(2025, original, corrected)
    r = amend_1040nr(2025, original, corrected, payments={"paid_with_original": 1_565})
    assert r.bottom_line == 240                                            # 3,000 + 1,565 - 4,325


@pytest.mark.parametrize(("change", "match"), [
    (lambda o, c: c.update(filing_status="married_filing_jointly"), "no joint or head-of-household"),
    (lambda o, c: c["lines"].update({"12": 15_750, "14": 15_750, "15": 46_250}), "standard deduction"),
    (lambda o, c: c["lines"].update({"27a": 100}), "resident-only"),
    (lambda o, c: c["lines"].update({"35b": 1}), "not money lines|deposited directly"),
    (lambda o, c: c.update(dual_status=True), "dual-status"),
    (lambda o, c: c["lines"].update({"24": 1}), "fails its own printed arithmetic"),
    (lambda o, c: (o.update(form="1040"), c.update(form="1040")), "form_1040x"),
])
def test_guards(change, match):
    original = _income("1040-NR", 61_000, 0, 8_340, 9_000)
    corrected = _income("1040-NR", 62_000, 0, 8_560, 9_150)
    change(original, corrected)
    with pytest.raises(ValueError, match=match):
        amend_1040nr(2025, original, corrected, payments={"refund_received": 660})


def test_the_india_article_21_2_standard_deduction_is_allowed_only_when_claimed():
    original = _income("1040-NR", 40_000, 0, 4_565, 3_000)
    corrected = _income("1040-NR", 40_000, 15_750, 2_675, 3_000)
    r = amend_1040nr(2025, original, corrected, payments={"paid_with_original": 1_565},
                     india_treaty_standard_deduction=True)
    assert r.bottom_line == 1_890 and any("Article 21(2)" in c for c in r.confirm)


def test_switches_need_the_settled_residency_answer_and_other_cases_are_refused():
    original = _income("1040", 40_000, 15_750, 2_675, 3_000)
    corrected = _income("1040-NR", 40_000, 0, 4_565, 3_000)
    pay = {"refund_received": 325}
    with pytest.raises(ValueError, match="never a visa label"):
        amend_1040nr(2025, original, corrected, payments=pay)
    with pytest.raises(ValueError, match="does not settle a Form 1040-NR year"):
        amend_1040nr(2025, original, corrected, payments=pay, residency=RESIDENT)
    with pytest.raises(ValueError, match="in its entirety"):
        amend_1040nr(2025, original, corrected, payments=pay, residency=NR_STUDENT, efile=True)
    with pytest.raises(ValueError, match="adjusted figures"):
        amend_1040nr(2025, original, corrected, payments=pay, residency=NR_STUDENT, previously_amended=True)
    with pytest.raises(ValueError, match="TY2025 only"):
        amend_1040nr(2024, original, corrected, payments=pay, residency=NR_STUDENT)
    with pytest.raises(ValueError, match="refund_difference"):
        amend_1040nr(2025, original, corrected, payments={"refund_received": 300}, residency=NR_STUDENT)


def test_form_1040x_still_refuses_a_1040nr_and_points_to_this_op():
    original = _income("1040-NR", 61_000, 0, 8_340, 9_000)
    corrected = _income("1040-NR", 62_000, 0, 8_560, 9_150)
    for ret in (original, corrected):          # form_1040x reads Form 1040 keys (12e) before it refuses the form
        ret["lines"]["12e"] = 0
    with pytest.raises(ValueError, match="calc op amend_1040nr"):
        form_1040x(2025, original, corrected, payments={"refund_received": 660})


def test_review_fixes_the_switch_to_1040_verifies_and_dates_are_checked():
    """Review (P-045): the 1040-NR -> 1040 paper switch verifies (its corrected Form 1040 is marked "Amended");
    the time-limit dates are validated (Feb 29 does not crash) and a no-wage 1040-NR is due June 15."""
    from taxfill_core.datadir import formpacks_dir
    from taxfill_core.schemas.formpack import load_pack
    from taxfill_core.verify import FilingItem, verify_filing

    from test_dual_status import _dump

    original = _income("1040-NR", 61_000, 0, 8_340, 9_000)
    corrected = _income("1040", 61_000, 15_750, 5_195, 9_000)
    r = amend_1040nr(2025, original, corrected, payments={"refund_received": 660}, residency=RESIDENT)
    ident = {"name.first": "Alex", "name.last": "Sample", "identifying_number": "000000000"}
    x_pack = load_pack(formpacks_dir() / "federal" / "2025" / "f1040x" / "pack.yaml")
    r_pack = load_pack(formpacks_dir() / "federal" / "2025" / "f1040" / "pack.yaml")

    def report(values):
        return verify_filing([
            FilingItem(form_key="f1040x", pack=x_pack, fields=_dump(x_pack, {**ident, **r.printable_1040x})),
            FilingItem(form_key="f1040", pack=r_pack, fields=_dump(r_pack, {**ident, "digital_assets.no": True,
                                                                            **values}))])

    ok = report(r.printable_corrected.values)
    assert ok.ok, [c for c in [*ok.cross_form, *ok.relations, *ok.checkboxes] if c.status == "FAIL"]
    assert any(c.status == "PASS" and 'corrected Form 1040 marked "Amended"' in c.relation for c in ok.cross_form)
    unmarked = {k: v for k, v in r.printable_corrected.values.items() if not k.startswith("special_processing")}
    assert not report(unmarked).ok

    nr_args = (2025, _income("1040-NR", 61_000, 0, 8_340, 9_000), _income("1040-NR", 62_000, 0, 8_560, 9_150))
    with pytest.raises(ValueError, match="ISO date"):
        amend_1040nr(*nr_args, payments={"refund_received": 660}, original_filed_date="04/15/2026",
                     as_of="2026-12-01")
    leap = amend_1040nr(*nr_args, payments={"refund_received": 660}, original_filed_date="2028-02-29",
                        as_of="2029-01-01")
    assert any("2031-02-28" in c for c in leap.checks)
    interest_only = {"form": "1040-NR", "filing_status": "single", "dual_status": False,
                     "lines": {"23a": 300, "23d": 300, "24": 300, "33": 300, "25g": 300}}
    fixed = {"form": "1040-NR", "filing_status": "single", "dual_status": False,
             "lines": {"23a": 150, "23d": 150, "24": 150, "25g": 300, "33": 300, "34": 150, "35a": 150}}
    late = amend_1040nr(2025, interest_only, fixed, as_of="2029-05-01", original_filed_date="2026-03-01")
    assert any("2029-06-15" in c for c in late.checks) and any("June 15, 2026" in c for c in late.confirm)
