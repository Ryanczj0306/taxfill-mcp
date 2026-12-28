"""file_and_pay tests (dev plan section 9). Offline; uses the shipped 2023 pack."""

import pytest

from taxfill_core.file_and_pay import FilingManifestItem, _plus_years, file_and_pay


def _only(manifest):
    return file_and_pay(manifest).returns[0]


def test_refund_with_direct_deposit_uses_no_payment_address():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=1600, state="California", direct_deposit=True)])
    assert "Refund of $1,600" in r.bottom_line
    assert "Ogden, UT 84201-0002" in r.mailing_address  # CA no-payment (refund)
    assert any("routing and account" in p for p in r.payment)
    assert any("statute of limitations" in d.lower() for d in r.deadlines)


def test_balance_due_by_check_resolves_payee_address_and_1040v():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state="California")])
    assert "You owe $800" in r.bottom_line
    assert any('"United States Treasury"' in p for p in r.payment)
    assert "Cincinnati, OH 45280-2501" in r.mailing_address  # CA with-payment
    assert any("1040-V" in a for a in r.assemble)
    assert any("penalt" in d.lower() for d in r.deadlines)  # late-pay warning announced in advance


def test_paid_online_does_not_enclose_a_check():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state="California", paid_online=True)])
    assert any("already paid" in p.lower() for p in r.payment)
    assert not any('"United States Treasury"' in p for p in r.payment)
    # Paid online -> mail to the no-payment (refund/no-check) address.
    assert "Ogden, UT 84201-0002" in r.mailing_address


def test_1040nr_uses_fixed_addresses_and_attached_form_not_signed():
    r = _only([FilingManifestItem(form="1040-NR", tax_year=2023, bottom_line=-200, attached_forms=["8843"])])
    assert "Charlotte, NC 28201-1303" in r.mailing_address  # NR with-payment
    assert any("8843" in s and "not" in s.lower() for s in r.sign)


def test_1040nr_refund_uses_austin_no_payment():
    r = _only([FilingManifestItem(form="1040-NR", tax_year=2023, bottom_line=300)])
    assert "Austin, TX 73301-0215" in r.mailing_address


def test_joint_return_requires_both_signatures():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=500, state="Texas", filing_jointly=True)])
    assert any("BOTH" in s for s in r.sign)


def test_refund_sol_expiry_is_three_years_after_due_date():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=1000, state="Texas")])
    # 2023 return due 2024-04-15 -> refund claim window closes ~2027-04-15.
    assert any("2027-04-15" in d for d in r.deadlines)


def test_citations_are_gov():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state="California")])
    assert r.citations and all(c.url.startswith("https://") and ".gov" in c.url for c in r.citations)


def test_supported_state_uses_the_pack():
    r = file_and_pay([FilingManifestItem(
        form="540", tax_year=2023, jurisdiction="states/ca", bottom_line=-100, state="California")]).returns[0]
    assert "You owe $100" in r.bottom_line
    assert any('"Franchise Tax Board"' in p for p in r.payment)
    assert r.mailing_address and "Franchise Tax Board" in r.mailing_address and "94267" in r.mailing_address  # with-payment
    assert any("does not conform to federal tax treaties" in n.lower() for n in r.notes)
    assert any("ftb.ca.gov" in c.url for c in r.citations)


def test_unsupported_state_points_to_dor():
    r = file_and_pay([FilingManifestItem(form="IT-201", tax_year=2023, jurisdiction="states/ny", bottom_line=-100)]).returns[0]
    assert any("dor" in n.lower() for n in r.notes)


def test_no_income_tax_state_in_manifest_says_nothing_to_file():
    r = file_and_pay([FilingManifestItem(form="N/A", tax_year=2023, jurisdiction="states/tx", bottom_line=0)]).returns[0]
    assert any("no personal income tax" in n.lower() for n in r.notes)
    assert not any("knowledge pack" in n.lower() for n in r.notes)


def test_supported_state_refund_uses_no_payment_address():
    r = file_and_pay([FilingManifestItem(
        form="540", tax_year=2023, jurisdiction="states/ca", bottom_line=500, direct_deposit=True)]).returns[0]
    assert "94240" in r.mailing_address  # CA refund / no-payment PO box
    assert not any('"Franchise Tax Board"' in p for p in r.payment)  # no check payee for a refund


def test_supported_state_paid_online_does_not_enclose_check():
    r = file_and_pay([FilingManifestItem(
        form="540", tax_year=2023, jurisdiction="states/ca", bottom_line=-100, paid_online=True)]).returns[0]
    assert any("already paid" in p.lower() for p in r.payment)
    assert "94240" in r.mailing_address  # paid online -> no check enclosed -> no-payment address


def test_multiple_returns_get_separate_envelopes_note():
    out = file_and_pay([
        FilingManifestItem(form="1040", tax_year=2022, bottom_line=-100, state="Texas"),
        FilingManifestItem(form="1040", tax_year=2023, bottom_line=200, state="Texas"),
    ])
    assert len(out.returns) == 2
    assert any("own envelope" in n.lower() or "separate" in n.lower() for n in out.overall_notes)
    assert any("one envelope per return" in m.lower() for m in out.returns[0].mail)


def test_empty_manifest_rejected():
    with pytest.raises(ValueError, match="at least one"):
        file_and_pay([])


# ── FIX 1: abroad automatic extension, Form 4868, 1040-NR nonwage due date ──


def test_abroad_extension_and_form_4868_surfaced():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state="California")])
    # Abroad automatic 2-month extension date from the pack, with the interest caveat.
    # Jun 15 2024 is a Saturday, so IRC 7503 shifts the deadline to 2024-06-17.
    assert any("abroad" in d.lower() and "2024-06-17" in d for d in r.deadlines)
    assert any("interest still accrues" in d.lower() for d in r.deadlines)
    # Form 4868 names that it extends time to file, not to pay.
    assert any("4868" in d and "NOT the time to PAY" in d for d in r.deadlines)


def test_1040nr_nonwage_due_date_framed_conditionally():
    r = _only([FilingManifestItem(form="1040-NR", tax_year=2023, bottom_line=-200)])
    # 1040-NR with no US-withholding wages: 15th day of the 6th month, from the pack.
    assert any("no US-withholding wages" in d and "2024-06-17" in d for d in r.deadlines)


def test_1040_does_not_get_nonwage_1040nr_line():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=1000, state="Texas")])
    # The 1040-NR nonwage line must not appear on a plain 1040. (Key on the
    # nonwage phrasing, not the bare date: 2024-06-17 is now also the abroad
    # automatic-extension date after the IRC 7503 weekend shift, and that line
    # DOES legitimately appear on a 1040.)
    assert not any("no US-withholding wages" in d for d in r.deadlines)


# ── FIX 2: refund statute-of-limitations "later of" rule ──


def test_refund_sol_states_later_of_rule_and_note():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=1000, state="Texas")])
    sol_line = next(d for d in r.deadlines if "statute of limitations" in d.lower())
    # "later of 3 years from filing or 2 years from payment" — both numbers from the pack.
    assert "later of 3 years from filing or 2 years from payment" in sol_line
    # On-time-filing caveat is stated.
    assert "assumes on-time filing" in sol_line
    assert "treated as filed on the due date" in sol_line
    # The pack's note is surfaced.
    assert "Note:" in sol_line


def test_balanced_return_does_not_get_penalty_warning():
    # A balanced, on-time return should NOT trigger the over-broad late-penalty line.
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=0, state="Texas")])
    assert not any("penalt" in d.lower() for d in r.deadlines)


def test_balance_due_still_gets_penalty_warning():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state="California")])
    assert any("penalt" in d.lower() for d in r.deadlines)


# ── FIX 3: degraded no-pack path and _plus_years Feb-29 boundary ──


def test_degraded_path_when_no_knowledge_pack(tmp_path):
    # Point load_knowledge at an empty dir so the pack is guaranteed absent
    # regardless of which year packs ship — forces the FileNotFoundError path.
    (tmp_path / "federal").mkdir()
    out = file_and_pay(
        [FilingManifestItem(form="1040", tax_year=2023, bottom_line=500, state="Texas", filing_jointly=True)],
        knowledge_dir=tmp_path,
    )
    r = out.returns[0]
    # Degraded note appears.
    assert any("no federal knowledge pack" in n.lower() for n in r.notes)
    # MFJ both-spouses-sign still fires (it's pack-independent).
    assert any("BOTH" in s for s in r.sign)
    # No pack -> no resolved mailing address.
    assert r.mailing_address is None


def test_partial_pack_warns_per_missing_block_not_silent_empty(tmp_path):
    # A loaded-but-PARTIAL pack (tax block present, but the payment/mailing/
    # deadlines logistics blocks absent) for a balance-due 1040 must produce
    # explicit warning notes for each missing block — never a silent empty
    # deliverable (mailing_address=None, payment=[], deadlines=[], notes=[]).
    # Synthesize a partial pack so this stays valid now that every shipped year
    # is complete: take the real 2023 pack and strip its three logistics blocks.
    import yaml
    from pathlib import Path

    real = Path(__file__).resolve().parents[3] / "knowledge" / "federal" / "2023.yaml"
    raw = yaml.safe_load(real.read_text())
    for block in ("payment_options", "mailing_addresses", "deadlines"):
        raw.pop(block, None)
    fed = tmp_path / "federal"
    fed.mkdir()
    (fed / "2023.yaml").write_text(yaml.dump(raw, sort_keys=False))

    r = file_and_pay(
        [FilingManifestItem(form="1040", tax_year=2023, bottom_line=-500, state="California")],
        knowledge_dir=str(tmp_path),
    ).returns[0]
    # Pack loaded -> the FileNotFoundError "no federal knowledge pack" note must NOT fire.
    assert not any("no federal knowledge pack" in n.lower() for n in r.notes)
    # Explicit per-block warnings instead of silent empties.
    assert any("where-to-file" in n.lower() and "2023" in n and "irs.gov" in n.lower() for n in r.notes)
    assert any("payment options" in n.lower() and "2023" in n and "irs.gov" in n.lower() for n in r.notes)
    assert any("statute-of-limitations" in n.lower() and "2023" in n and "irs.gov" in n.lower() for n in r.notes)
    # No invented data leaked through.
    assert r.mailing_address is None
    assert r.payment == []
    assert r.deadlines == []


def test_plus_years_feb_29_boundary():
    # Feb 29 in a leap year + 3 years lands on a non-leap year -> clamps to Feb 28.
    assert _plus_years("2024-02-29", 3) == "2027-02-28"


ALL_PACK_YEARS = (2019, 2020, 2021, 2022, 2023, 2024)


# ── FIX: a return filed with Form W-7 goes to the Austin ITIN Operation ──


def test_w7_attached_overrides_mailing_address_to_itin_operation():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-1721, state="Texas",
                                  filing_jointly=True, attached_forms=["W-7"])])
    assert "ITIN Operation" in r.mailing_address
    assert "P.O. Box 149342" in r.mailing_address and "78714-9342" in r.mailing_address
    # NOT the normal Texas with-payment (Charlotte) address.
    assert "Charlotte" not in r.mailing_address
    # The override is explained (why it ignores state/payment) and cited to the W-7 instructions.
    assert any("ITIN Operation" in n and "regardless" in n for n in r.notes)
    assert any("instructions/iw7" in c.url for c in r.citations)
    # It's a PO box -> the USPS-only guidance fires.
    assert any("P.O. Box" in m for m in r.mail)


def test_w7_override_applies_without_payment_and_for_the_fw7_pack_key():
    # Refund case (no check enclosed) + the 'fw7' form-key spelling: still Austin ITIN.
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=900, state="California",
                                  direct_deposit=True, attached_forms=["fw7"])])
    assert "ITIN Operation" in r.mailing_address and "78714-9342" in r.mailing_address


def test_w7_as_its_own_manifest_item_also_goes_to_itin_operation():
    r = _only([FilingManifestItem(form="W-7", tax_year=2023, bottom_line=0)])
    assert r.mailing_address and "ITIN Operation" in r.mailing_address


@pytest.mark.parametrize("year", ALL_PACK_YEARS)
def test_w7_itin_address_ships_for_every_pack_year(year):
    r = _only([FilingManifestItem(form="1040", tax_year=year, bottom_line=-100, state="Texas",
                                  attached_forms=["W-7"])])
    assert r.mailing_address and "78714-9342" in r.mailing_address


# ── FIX: the W-7 applicant MUST sign the attached W-7 (unlike 8843-style attachments) ──


def test_attached_w7_sign_line_says_applicant_signs_it():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-100, state="Texas",
                                  attached_forms=["W-7", "8843"])])
    w7_lines = [s for s in r.sign if "W-7" in s]
    assert w7_lines, "expected a W-7 sign line"
    assert all("do NOT sign it separately" not in s for s in w7_lines)
    assert any("Sign Here" in s and "applicant" in s for s in w7_lines)
    # The 8843-style rule is unchanged: attached 8843 is NOT separately signed.
    assert any("8843" in s and "do NOT sign it separately" in s for s in r.sign)


# ── FIX: standalone 8843 (information return) last mile ──


def test_standalone_8843_gets_the_fixed_austin_address_and_no_return_boilerplate():
    r = _only([FilingManifestItem(form="8843", tax_year=2023, bottom_line=0)])
    assert r.mailing_address == "Department of the Treasury, Internal Revenue Service Center, Austin, TX 73301-0215"
    # No payment guidance, no W-2/1099/1040-V assembly boilerplate, no state demanded.
    assert r.payment == []
    assert not any("W-2" in a or "1099" in a or "1040-V" in a for a in r.assemble)
    assert not any("mailing address depends on your state" in n for n in r.notes)
    assert "information return" in r.bottom_line and "no tax due" in r.bottom_line
    # Signed standalone (page 2), unlike when attached to a 1040-NR.
    assert any("page 2" in s and "sign" in s.lower() for s in r.sign)
    # Cited to the Form 8843 instructions.
    assert any("about-form-8843" in c.url for c in r.citations)


def test_standalone_8843_deadlines_have_no_monetary_penalty_threat():
    r = _only([FilingManifestItem(form="8843", tax_year=2023, bottom_line=0)])
    # Due by the 1040-NR due date; the no-wage June date is surfaced from the pack.
    assert any("2024-06-17" in d for d in r.deadlines)
    # The stake is the exempt-individual day exclusion — never monetary penalties.
    assert any("exempt-individual" in d for d in r.deadlines)
    for d in r.deadlines:
        if "penalt" in d.lower():
            assert "no late-payment penalty" in d
    assert not any("4868" in d for d in r.deadlines)


def test_standalone_8843_ignores_state_for_the_address():
    r = _only([FilingManifestItem(form="8843", tax_year=2023, bottom_line=0, state="California")])
    assert "73301-0215" in r.mailing_address and "Ogden" not in r.mailing_address


# ── FIX: two-letter state codes resolve like full names ──


@pytest.mark.parametrize("state", ["CA", "ca", "California"])
def test_state_codes_and_full_names_both_resolve(state):
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state=state)])
    assert "Cincinnati, OH 45280-2501" in r.mailing_address


def test_dc_code_resolves():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=500, state="DC")])
    assert "Kansas City, MO 64999-0002" in r.mailing_address


def test_unknown_state_note_is_prescriptive():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state="Californai")])
    assert r.mailing_address is None
    note = next(n for n in r.notes if "where-to-file" in n)
    # The note tells the agent exactly what formats work.
    assert "two-letter USPS code" in note and "'California'" in note


# ── FIX: 1040-NR check memo and attachments are form-aware ──


@pytest.mark.parametrize("year", ALL_PACK_YEARS)
def test_1040nr_check_memo_names_1040nr_every_pack_year(year):
    r = _only([FilingManifestItem(form="1040-NR", tax_year=year, bottom_line=-465)])
    memo = next(p for p in r.payment if "payable" in p)
    assert f'"{year} Form 1040-NR"' in memo
    assert f'"{year} Form 1040" (or' not in memo and f'"{year} Form 1040" or' not in memo


def test_1040nr_assemble_names_1042s():
    r = _only([FilingManifestItem(form="1040-NR", tax_year=2023, bottom_line=-465)])
    assert any("1042-S" in a for a in r.assemble)


def test_plain_1040_memo_and_assemble_unchanged():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-800, state="Texas")])
    memo = next(p for p in r.payment if "payable" in p)
    assert '"2023 Form 1040"' in memo and "1040-NR" not in memo
    assert not any("1042-S" in a for a in r.assemble)


# ── FIX: deadline citation follows the form family (1040 vs 1040-NR booklet) ──


@pytest.mark.parametrize("year", ALL_PACK_YEARS)
def test_plain_1040_never_cites_the_1040nr_booklet(year):
    r = _only([FilingManifestItem(form="1040", tax_year=year, bottom_line=-100, state="Texas")])
    assert r.citations
    assert not any("i1040nr" in c.url for c in r.citations)


@pytest.mark.parametrize("year", ALL_PACK_YEARS)
def test_1040nr_deadline_cites_the_nr_instructions(year):
    r = _only([FilingManifestItem(form="1040-NR", tax_year=year, bottom_line=-100)])
    assert any("i1040nr" in c.url for c in r.citations)


# ── Tier-2: the §6013(g)/(h) election statement reaches the assembly checklist ──


def test_section_6013_election_statement_leads_the_assembly_checklist():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-500, state="Texas",
                                  filing_jointly=True, section_6013_election=True)])
    statement = r.assemble[0]  # prominent: it LEADS the checklist, before the generic steps
    assert "§6013(g)/(h)" in statement and "SIGNED BY BOTH SPOUSES" in statement
    assert "first joint return" in statement
    assert "nonresident alien" in statement and "U.S. citizen or resident" in statement
    assert "name" in statement and "address" in statement and "SSN/ITIN" in statement
    # Cited inline (a stable irs.gov page — verified 200 before pinning) AND as a citation.
    assert "https://www.irs.gov/individuals/international-taxpayers/nonresident-spouse" in statement
    assert any(c.url.endswith("/nonresident-spouse") for c in r.citations)
    # The statement itself is signed by both spouses (sign checklist).
    assert any("election statement" in s and "BOTH" in s for s in r.sign)


def test_no_election_flag_no_statement_item():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-500, state="Texas",
                                  filing_jointly=True)])
    assert not any("6013" in a for a in r.assemble)
    assert not any("6013" in s for s in r.sign)
    assert not any("nonresident-spouse" in c.url for c in r.citations)


# ── G5: the dual-status manifest flag leads the assembly checklist ──


def test_dual_status_flag_leads_assembly_with_annotations():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-500, state="Texas",
                                  dual_status=True)])
    # The annotations LEAD the checklist, before the generic print/attach steps.
    assert '"Dual-Status Return"' in r.assemble[0] and "across the top" in r.assemble[0]
    assert "taxation-of-dual-status-individuals" in r.assemble[0]  # cited inline (irs.gov)
    # Arrival year: the 1040 is the return, so the 1040-NR rides as the statement.
    assert "Form 1040-NR" in r.assemble[1] and '"Dual-Status Statement"' in r.assemble[1]
    assert "nonresident part" in r.assemble[1]
    # The no-standard-deduction reminder is an assembly item too.
    assert "NO standard deduction" in r.assemble[2] and "itemized" in r.assemble[2]
    # The signature applies to the RETURN, never the statement.
    sign_line = next(s for s in r.sign if "Dual-Status Statement" in s)
    assert "RETURN" in sign_line and "NOT signed separately" in sign_line
    assert any(c.url.endswith("taxation-of-dual-status-individuals") for c in r.citations)


def test_dual_status_departure_year_reverses_return_and_statement_roles():
    # Departure year: the 1040-NR is the RETURN, so the Form 1040 is the statement
    # for the RESIDENT part of the year.
    r = _only([FilingManifestItem(form="1040-NR", tax_year=2023, bottom_line=300, dual_status=True)])
    assert '"Dual-Status Return"' in r.assemble[0] and "1040-NR" in r.assemble[0]
    assert "Form 1040" in r.assemble[1] and '"Dual-Status Statement"' in r.assemble[1]
    assert "resident part" in r.assemble[1] and "nonresident part" not in r.assemble[1]
    assert any("Form 1040-NR" in s and "RETURN" in s for s in r.sign)


def test_dual_status_and_6013_election_are_mutually_exclusive():
    # Final-review fix: the §6013(g)/(h) election makes the couple FULL-YEAR residents
    # (an ordinary joint 1040), while a dual-status return cannot be joint — both flags
    # on one item would emit a legally self-contradictory checklist, so it must raise.
    import pytest as _pytest
    from pydantic import ValidationError as _VE

    with _pytest.raises(_VE, match="cannot both be set"):
        FilingManifestItem(form="1040", tax_year=2023, bottom_line=-500, state="Texas",
                           filing_jointly=True, section_6013_election=True, dual_status=True)


def test_no_dual_status_flag_no_annotations():
    r = _only([FilingManifestItem(form="1040", tax_year=2023, bottom_line=-500, state="Texas")])
    assert not any("Dual-Status" in a for a in r.assemble)
    assert not any("Dual-Status" in s for s in r.sign)
    assert not any("taxation-of-dual-status-individuals" in c.url for c in r.citations)


# ── G6: the Form 843 + 8316 FICA withheld-in-error claim path ──────────────────


def _fica_claim(**overrides):
    base = dict(form="843", tax_year=2023, bottom_line=3_060, attached_forms=["8316"])
    base.update(overrides)
    return _only([FilingManifestItem(**base)])


def test_fica_claim_mails_to_ogden_per_current_pub_519():
    r = _fica_claim()
    # The CURRENT Pub 519 (ch. 8, 'Refund of Taxes Withheld in Error') prints an
    # unconditional Ogden address — verified live before pinning.
    assert r.mailing_address == "Department of the Treasury, Internal Revenue Service Center, Ogden, UT 84201-0038"
    note = next(n for n in r.notes if "Ogden" in n)
    assert "Pub 519" in note and "Refund of Taxes Withheld in Error" in note
    # Prescriptive re-confirm instruction (the IRS revises Pub 519 annually).
    assert "re-confirm" in note and "p519.pdf" in note
    assert any(c.url == "https://www.irs.gov/pub/irs-pdf/p519.pdf" for c in r.citations)
    assert "claim of $3,060" in r.bottom_line and "withheld in error" in r.bottom_line


def test_fica_claim_checklist_carries_the_pub_519_attachments():
    r = _fica_claim()
    joined = " ".join(r.assemble)
    assert "W-2" in joined                      # proof of the withheld amounts
    assert "visa" in joined and "I-94" in joined
    assert "I-20" in joined and "DS-2019" in joined and "I-766" in joined
    # Form 8316 serves as the employer-refusal statement.
    assert "Form 8316" in joined and "employer will not issue the refund" in joined
    # The reason box / tax type / line 2 / line 8 fill guidance names the pack line.
    assert "reason.ss_medicare_rrta_in_error" in joined
    assert "line 4a" in joined.lower() or "4a" in joined
    assert "box 4 + box 6" in joined
    # Keep copies.
    assert any("Keep copies" in rec or "copies" in rec for rec in r.records)
    assert any("Form 843 AND Form 8316" in rec for rec in r.records)


def test_fica_claim_is_never_attached_to_the_1040nr():
    r = _fica_claim()
    assert r.assemble[0].startswith("DO NOT attach this claim to your Form 1040-NR")
    assert "SEPARATE" in r.assemble[0]
    assert any("own envelope" in m for m in r.mail)
    assert any("separate Form 843 for each tax period" in m for m in r.mail)


def test_fica_claim_signatures_follow_the_packs():
    # Per the shipped packs: f843 signs on PAGE 2 (Rev. 12-2024 revision;
    # signature: {page: 2}), and f8316 IS signed too — its own page-1 area.
    r = _fica_claim()
    f843_line = next(s for s in r.sign if "Form 843" in s)
    assert "PAGE 2" in f843_line and "BOTH spouses" in f843_line
    f8316_line = next(s for s in r.sign if "8316" in s)
    assert "IS signed separately" in f8316_line and "page 1" in f8316_line
    assert "do NOT sign" not in f8316_line


def test_fica_claim_deadlines_cover_the_refund_sol_and_the_8959_caution():
    r = _fica_claim()
    sol = next(d for d in r.deadlines if "statute of limitations" in d.lower())
    assert "3 years" in sol and "2 years" in sol  # IRC 6511, from the pack
    # Pub 519's caution: Additional Medicare Tax never goes on Form 843.
    assert any("Additional Medicare Tax" in d and "8959" in d for d in r.deadlines)
    assert r.payment == []  # a refund claim owes nothing


def test_843_without_8316_gets_prescriptive_address_guidance_not_a_guess():
    r = _fica_claim(attached_forms=[], bottom_line=0)
    assert r.mailing_address is None
    note = next(n for n in r.notes if "CLAIM TYPE" in n)
    # Prescriptive: how to determine the address, and the FICA path's fix.
    assert "Form 843 instructions" in note
    assert "Ogden" in note and "8316" in note
    assert "never guess" in note
    # The empty claim amount is flagged with the box 4 + box 6 rule.
    assert any("line 2" in n and "box 4" in n for n in r.notes)


def test_f843_form_key_spelling_also_routes_the_claim_path():
    r = _fica_claim(form="f843")
    assert r.mailing_address and "Ogden, UT 84201-0038" in r.mailing_address


# ── TY26-15 (Phase J JF1a item 5): no paper-check promise on a refund ─────────


_MODERN_PAYMENTS_QUOTE = "phase out of paper tax refund checks beginning Sept. 30, 2025, to the extent permitted by law"


def test_ty2025_refund_without_direct_deposit_carries_the_modern_payments_note():
    r = _only([FilingManifestItem(form="1040", tax_year=2025, bottom_line=1250, state="California")])
    assert "paper check." not in r.bottom_line and "phasing out paper refund checks" in r.bottom_line
    note = next(n for n in r.notes if "ModernPayments" in n)
    assert _MODERN_PAYMENTS_QUOTE in note and "Executive Order 14247" in note
    assert "routing and account numbers" in note and "Treasury-sponsored alternatives" in note
    assert any(c.url == "https://www.irs.gov/ModernPayments" for c in r.citations)
    # What happens instead (FS-2026-02 Topic A Q5): a delay and a CP53E notice, not a lost refund.
    assert "their refunds could take longer to process" in note and "CP53E notice" in note
    assert "within 30 days" in note and "released as a paper check after six weeks" in note
    assert "CP53E" in r.bottom_line
    assert any(c.url == "https://www.irs.gov/pub/taxpros/fs-2026-02.pdf" for c in r.citations)


def test_a_back_filed_refund_is_paid_after_the_phase_out_too():
    # FS-2026-02 Q1 keys the phase-out on when a refund is ISSUED — "the IRS generally
    # stopped issuing paper refund checks for individual taxpayers after Sept. 30,
    # 2025" — so a back-filed earlier year gets the same note.
    r = _only([FilingManifestItem(form="1040-NR", tax_year=2023, bottom_line=640)])
    note = next(n for n in r.notes if "ModernPayments" in n)
    assert "generally stopped issuing paper refund checks for individual taxpayers after Sept. 30, 2025" in note
    assert "covers this 2023 return whatever its tax year" in note
    # A 1040-NR filer may be abroad with no U.S. account: FS-2026-02 Topic D Q1.
    assert "International taxpayers should continue to use existing options" in note
    assert "partnerships with international payment providers" in note


def test_a_form_1040_refund_note_has_no_international_sentence():
    r = _only([FilingManifestItem(form="1040", tax_year=2025, bottom_line=1250, state="California")])
    note = next(n for n in r.notes if "ModernPayments" in n)
    assert "International taxpayers" not in note


def test_direct_deposit_or_a_balance_due_gets_no_paper_check_note():
    for item in (
        FilingManifestItem(form="1040", tax_year=2025, bottom_line=1250, state="California", direct_deposit=True),
        FilingManifestItem(form="1040", tax_year=2025, bottom_line=-300, state="California"),
        FilingManifestItem(form="1040", tax_year=2025, bottom_line=0, state="California"),
    ):
        r = _only([item])
        assert not any("ModernPayments" in n for n in r.notes)
        assert all(c.url != "https://www.irs.gov/ModernPayments" for c in r.citations)
        assert all(c.url != "https://www.irs.gov/pub/taxpros/fs-2026-02.pdf" for c in r.citations)


def test_p018_the_election_statement_names_the_6013h_declaration_too():
    # P-018. Pub 519 ch. 1, Choosing Resident Alien Status — the dual-status year's statement
    # declares "that you both qualify to make the choice ...", not the 6013(g) last-day one.
    r = _only([FilingManifestItem(form="1040", tax_year=2025, bottom_line=-500, state="Texas",
                                  filing_jointly=True, section_6013_election=True)])
    statement = r.assemble[0]
    assert "IRC 6013(g) declaration" in statement and "IRC 6013(h)" in statement
    assert "that you both qualify to make the choice" in statement and "dual-status spouse(s)" in statement


# ── Phase J JT2b: TY2026 from Form 4868 and Form 1040-V (first read on their drafts, both final now) ──

def test_jt2b_a_2026_balance_due_gets_the_due_date_and_the_payment_address():
    r = _only([FilingManifestItem(form="1040", tax_year=2026, bottom_line=-800, state="California")])
    assert "Louisville, KY 40293-1000" in r.mailing_address          # Form 1040-V (2026)
    assert any("2027-04-15" in d for d in r.deadlines)
    assert any("2027-06-15" in d for d in r.deadlines)                # abroad: Form 4868 (2026), page 2
    assert any('"United States Treasury"' in p and '"2026 Form 1040"' in p for p in r.payment)
    texas = _only([FilingManifestItem(form="1040", tax_year=2026, bottom_line=-50, state="TX")])
    assert "P.O. Box 1214, Charlotte, NC 28201-1214" in texas.mailing_address


def test_jt2b_an_unpublished_2026_address_is_said_never_guessed():
    refund = _only([FilingManifestItem(form="1040", tax_year=2026, bottom_line=900, state="Texas")])
    assert refund.mailing_address is None
    assert any("no-payment" in n and "not published yet" in n for n in refund.notes)
    assert any("2030-04-15" in d for d in refund.deadlines)          # the refund window: 3 years from 2027-04-15
    nr = _only([FilingManifestItem(form="1040-NR", tax_year=2026, bottom_line=-100)])
    assert nr.mailing_address is None and any("Form 1040-NR" in n and "not published" in n for n in nr.notes)
    assert any("2027-06-15" in d for d in nr.deadlines)


def test_jt2b_only_a_planning_pack_may_leave_an_address_unstated():
    import yaml  # noqa: PLC0415
    from pydantic import ValidationError  # noqa: PLC0415

    from taxfill_core.datadir import knowledge_dir  # noqa: PLC0415
    from taxfill_core.knowledge import KnowledgePack  # noqa: PLC0415

    data = yaml.safe_load((knowledge_dir() / "federal" / "2026.yaml").read_text(encoding="utf-8"))
    KnowledgePack.model_validate(data)
    data.pop("provisional")
    for entry in (data.get("form_lines") or {}).values():      # a filing-grade pack's lines are finals
        entry.update(line_source="final", url="https://www.irs.gov/pub/irs-prior/f1040--2026.pdf")
    with pytest.raises(ValidationError, match="leaves addresses unstated"):
        KnowledgePack.model_validate(data)


# ── Phase K JK5: the "By check" sentence quotes the payee, not the whole note ─


def test_the_check_sentence_quotes_only_the_payee():
    # the release-candidate walkthrough read: make it payable to "Franchise Tax Board (check or money order payable to
    # the "Franchise Tax Board" in U.S. dollars ...)"; write the tax year, form, and your SSN on it.
    r = file_and_pay([FilingManifestItem(form="540", tax_year=2025, jurisdiction="states/ca", bottom_line=-100)]).returns[0]
    check = [p for p in r.payment if p.startswith("By check")]
    assert len(check) == 1
    assert check[0].startswith('By check: make it payable to "Franchise Tax Board" (check or money order payable to')
    assert check[0].endswith(".") and "your SSN on it." not in check[0]  # the state's own memo words, not ours


def test_indiana_pays_the_payee_its_it40_prints():
    # Phase K JK5: the payee read "DOR", from the booklet's in-person paragraph; IT-40 line 26 prints the payee.
    for year in (2023, 2024, 2025):
        r = file_and_pay([FilingManifestItem(form="IT-40", tax_year=year, jurisdiction="states/in",
                                             bottom_line=-50)]).returns[0]
        check = next(p for p in r.payment if p.startswith("By check"))
        assert check.startswith('By check: make it payable to "Indiana Department of Revenue"'), check


# the generic memo: several states want only the SSN's last four digits (OH, OR, PA, ND, MD 2025)
_MEMO = "the tax year, the form and your SSN on the check (only its last four digits where the state's instructions " \
        "ask for that)."


@pytest.mark.parametrize(("payee", "note", "expected"), [
    ("Wisconsin Department of Revenue", None,
     'By check: make it payable to "Wisconsin Department of Revenue"; write ' + _MEMO),
    ("Dept. of Finance and Administration (attach Form AR1000V)", None,
     'By check: make it payable to "Dept. of Finance and Administration" (attach Form AR1000V). Write ' + _MEMO),
    ("R.I. Division of Taxation (do not send cash.)", None,
     'By check: make it payable to "R.I. Division of Taxation" (do not send cash.) Write ' + _MEMO),
    ("SCDOR (South Carolina Department of Revenue). Pay electronically if you owe $15,000 or more", None,
     'By check: make it payable to "SCDOR" (South Carolina Department of Revenue). Pay electronically if you owe '
     "$15,000 or more. Write " + _MEMO),
    ("SCDOR (x). The voucher says 'Make your check payable to SCDOR.'", None,  # a quote ends the sentence
     "By check: make it payable to \"SCDOR\" (x). The voucher says 'Make your check payable to SCDOR.' Write " + _MEMO),
    ("Check payments are made through the MN DOR Payment Voucher System (create a voucher)", None,
     "By check: Check payments are made through the MN DOR Payment Voucher System (create a voucher). Write " + _MEMO),
    ("Make checks payable to the Comptroller (write your SSN on it)", None,  # an instruction, not a payee
     "By check: Make checks payable to the Comptroller (write your SSN on it)."),
    ("Pay by check to the Treasurer (write your SSN on it)", None,  # an instruction, not a payee
     "By check: Pay by check to the Treasurer (write your SSN on it)."),
    ("Mail Processing Unit (write your SSN on it)", None,  # a name that starts with "Mail" is still a payee
     'By check: make it payable to "Mail Processing Unit" (write your SSN on it).'),
    ("Idaho State Tax Commission (write your Social Security number on the check)", None,
     'By check: make it payable to "Idaho State Tax Commission" (write your Social Security number on the check).'),
    ("WV Tax Division", "The booklet prints no separate payee line.",
     'By check: make it payable to "WV Tax Division". The booklet prints no separate payee line. Write ' + _MEMO),
    ("WV Tax Division", "Line 24 says 'write your social security number and \"2025 Form IT 140\" on it'.",
     'By check: make it payable to "WV Tax Division". Line 24 says \'write your social security number and "2025 Form '
     'IT 140" on it\'.'),
])
def test_check_sentence_shapes(payee, note, expected):
    from taxfill_core.file_and_pay import _check_payment_line

    assert _check_payment_line(payee, note) == expected


def test_every_state_pack_check_sentence_quotes_a_bare_payee():
    """Sweep every state knowledge pack: what lands in quotes is a payee, and no research note reaches the user."""
    import re

    import yaml

    from taxfill_core.datadir import data_root
    from taxfill_core.file_and_pay import _check_payment_line

    seen = 0
    for path in sorted((data_root() / "knowledge" / "states").glob("*/[0-9][0-9][0-9][0-9].yaml")):
        pay = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("payment") or {}
        if not pay.get("check_payee"):
            continue
        seen += 1
        where = f"{path.parent.name}/{path.name}"
        line = _check_payment_line(pay["check_payee"], pay.get("check_payee_note"))
        quoted = re.match(r'By check: make it payable to "([^"]*)"', line)
        if quoted:
            assert len(quoted[1]) <= 60 and "(" not in quoted[1], (where, quoted[1])
        assert not re.search(r"see unverified|in this pass|re-verified|capture|mailing_addresses|check_payee|"
                             r"web_pay_url", line, re.I), (where, line)
        if re.search(r"last (?:four|4) digits", pay["check_payee"] + str(pay.get("check_payee_note") or ""), re.I):
            assert "only its last four digits" not in line, (where, line)  # the state's own memo rule, not ours
    assert seen >= 120  # 42 jurisdictions x 3 years, less the packs with no check payee


@pytest.mark.parametrize(("state", "form", "year"), [
    ("oh", "IT 1040", 2025), ("or", "OR-40", 2025), ("pa", "PA-40", 2024), ("pa", "PA-40", 2025),
    ("nd", "ND-1", 2023), ("md", "502", 2025),
])
def test_a_last_four_digits_state_gets_its_own_memo_rule(state, form, year):
    # Phase K JK5 re-verify: these packs' words named no memo rule, so the generic "your SSN" line was added, though
    # each state's own instructions ask for only the last four digits.
    r = file_and_pay([FilingManifestItem(form=form, tax_year=year, jurisdiction=f"states/{state}",
                                         bottom_line=-50)]).returns[0]
    check = next(p for p in r.payment if p.startswith("By check"))
    assert "last four digits" in check and "only its last four digits where" not in check, check


@pytest.mark.parametrize("form", ["502", "505", "515"])
@pytest.mark.parametrize("year", [2024, 2025])
def test_marylands_voucher_goes_on_top_of_the_return_that_is_sent(form, year):
    """"Place Form PV with attached check/money order on TOP of Form 505", and the same of Form 515 (their instructions of 2024 and
    2025). The words about Form 502 are the resident booklet's."""
    paid = _only([FilingManifestItem(jurisdiction="states/md", form=form, tax_year=year, bottom_line=-250)])
    line, = [text for text in paid.payment if text.startswith("By check")]
    assert 'payable to "Comptroller of Maryland" (the resident booklet says for Form 502 ' in line
    assert "on top of Form 502'; with any other Maryland return, such as Form 505 or Form 515, Form PV goes on top of that return" in line
